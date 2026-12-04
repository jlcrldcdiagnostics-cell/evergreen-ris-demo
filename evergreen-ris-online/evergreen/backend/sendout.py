"""SEND OUT - one branch's laboratory sends patient tests to another branch's laboratory (machine broken / test not available).

How it flows
  1. SENDER   Send Out > New batch.  The sending branch is the branch you signed in with.  Pick the receiving branch,
              pick the day, tick the patients / tests (paid lab orders of that day) and press Submit.
              The tests become "Sent" in the sender's Laboratory and the batch files (.hl7 + .csv) are written.
  2. RECEIVER The batch reaches the receiving branch (same PC, or through Settings > Branches sync).  Its laboratory gets a notice
              (Inbox) and - when sendout.auto_receive is on - every test becomes an order of THAT branch (its own OBR number,
              source SENDOUT, price 0, no SMS) and the HL7 order file goes to HCLAB exactly like a normal order.
  3. RESULT   When HCLAB sends the result back, the receiving branch copies result + PDF into the batch.  The sender's own
              order receives the result (PDF named <its OBR>.pdf, SMS to the patient as usual) and the sender gets a notice.

Who writes what (so two PCs never fight over one row):
  sender    batch rows, item rows until Submit, the sender's own orders
  receiver  item status / dest_obr / result / pdf after Submit, the receiver's own new orders
"""
import base64
import csv
import io
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from . import branches as BR, hl7_standard as S

GROUPS = [      # lab section shown in the list when the test is not in a HCLAB section list (matched on the test name)
    ("CLINICAL MICROSCOPY", ("URINE", "URINALYSIS", "STOOL", "FECAL", "FECALYSIS", "OCCULT", "PREGNANCY", "SEMEN", "SPERM", "URIC ACID URINE")),
    ("SEROLOGY / IMMUNOLOGY", ("HBSAG", "HIV", "VDRL", "RPR", "DENGUE", "TYPHI", "ANTI-", "HEPATITIS", "IMMUN", "SEROLO", "WIDAL")),
    ("BLOOD BANK", ("BLOOD TYP", "ABO", "CROSSMATCH")),
    ("HEMATOLOGY", ("CBC", "BLOOD COUNT", "PLATELET", "HEMOGLOBIN", "HEMATOCRIT", "ESR", "SEDIMENTATION", "CLOTTING", "BLEEDING")),
    ("CLINICAL CHEMISTRY", ("CREATININE", "URIC ACID", "SUGAR", "GLUCOSE", "CHOLESTEROL", "TRIGLYCERIDE", "BUN", "UREA", "SGOT", "SGPT", "ELECTROLYTE", "HBA1C", "LIPID")),
]
MAX_PDF = 4 * 1024 * 1024


def _json(v, default):
    try:
        return json.loads(v) if v else default
    except (TypeError, ValueError):
        return default


class SendOut:
    def __init__(self, engine, cfg, db):
        self.E, self.cfg, self.db = engine, cfg, db
        self.lock = threading.RLock()

    # ------------------------------------------------------------------ branches
    def branches(self):
        return BR.listing(self.cfg)

    def _br(self, code):
        code = BR.clean_code(code)
        return next((b for b in self.branches() if b["code"] == code), None)

    def mine(self, user, override=""):
        """the branch code this person works for (an admin may look at another one)"""
        if override and user.get("role") == "admin":
            return BR.clean_code(override)
        return BR.clean_code((user.get("branch") or {}).get("code")) or BR.default_code(self.cfg)

    def served(self):
        """The branches this PC handles by itself.  A standalone or central PC handles them all; a branch PC only its own."""
        if self.cfg.get("branch.role", "standalone") in ("standalone", "central"):
            return {b["code"] for b in self.branches()}
        return {BR.default_code(self.cfg)}

    def group_of(self, code, name):
        sections = self.cfg.get("hl7.hclab_sections") or S.HCLAB_SECTIONS
        c = (code or "").upper()
        for sec in sections:
            if c in [t.upper() for t in sec.get("tests", [])]:
                return sec["name"]
        n = (name or "").upper()
        for g, words in GROUPS:
            if any(w in n for w in words):
                return g
        for sec in sections:
            if sec["name"].upper() in n:
                return sec["name"]
        return "LABORATORY"

    # ------------------------------------------------------------------ the "Add patient" list
    def candidates(self, user, day="", q="", branch=""):
        """Lab tests of this branch on one day that can still be sent out.  Already-sent ones are listed too, with the batch they are in."""
        frm = self._br(self.mine(user, branch))
        if not frm:
            raise ValueError("Your account has no branch.")
        day = day or datetime.now().strftime("%Y-%m-%d")
        sql = ("SELECT o.obr,o.patient_id,o.patient,o.code,o.name,o.priority,o.doctor,o.status,o.created,c.status AS cstatus,c.number AS cnumber "
               "FROM orders o LEFT JOIN charges c ON c.id=o.charge_id WHERE o.dept='LAB' AND o.branch=? AND o.status IN ('Pending','Sent') "
               "AND COALESCE(o.source,'')<>'SENDOUT' AND date(o.created,'unixepoch','localtime')=?")
        args = [frm["id"], day]
        if q:
            sql += " AND (o.obr LIKE ? OR o.patient LIKE ? OR o.patient_id LIKE ? OR o.name LIKE ?)"
            args += ["%" + q + "%"] * 4
        sql += " ORDER BY o.id DESC LIMIT 1500"
        rows = self.db.all(sql, args)
        busy = {r["src_obr"]: r for r in self.db.all(
            "SELECT i.src_obr, s.batch_no, s.status FROM sendout_items i JOIN sendouts s ON s.id=i.batch_id "
            "WHERE i.status<>'Cancelled' AND s.status IN ('Draft','Sent')")}
        paid_only = self.cfg.get("sendout.paid_only", True)
        out = []
        for r in rows:
            if paid_only and r["cstatus"] not in ("Paid", "Guarantor"):
                continue
            p = _json(r["patient"], {})
            b = busy.get(r["obr"])
            out.append({"obr": r["obr"], "patient_id": r["patient_id"], "name": self._pname(p), "birth": p.get("birth", ""), "sex": p.get("sex", ""),
                        "code": r["code"], "test": r["name"], "group": self.group_of(r["code"], r["name"]), "priority": r["priority"],
                        "time": r["created"], "charge": r["cnumber"] or "", "in_batch": b["batch_no"] if b else "",
                        "in_batch_status": b["status"] if b else "", "ok": r["status"] == "Pending" and not b})
        return out

    @staticmethod
    def _pname(p):
        last = (p.get("last") or "").strip()
        rest = " ".join(x for x in (p.get("first", ""), p.get("middle", ""), p.get("suffix", "")) if x).strip()
        return (last + ", " + rest).strip(", ") or "—"

    # ------------------------------------------------------------------ batches
    def _new_no(self, code):
        day = datetime.now().strftime("%y%m%d")
        key = "SO" + code + day
        with self.db.tx():
            r = self.db.con.execute("SELECT last FROM obr_seq WHERE day=?", (key,)).fetchone()
            n = (r["last"] if r else 0) + 1
            self.db.con.execute("INSERT INTO obr_seq VALUES(?,?) ON CONFLICT(day) DO UPDATE SET last=excluded.last", (key, n))
        return "SO-%s-%s-%03d" % (code, day, n)

    def _batch(self, bid):
        return self.db.one("SELECT * FROM sendouts WHERE id=?", (bid,))

    def _items(self, bid, full=False):
        rows = self.db.all("SELECT * FROM sendout_items WHERE batch_id=? ORDER BY rowid", (bid,))
        for r in rows:
            r["patient"] = _json(r["patient"], {})
            r["result"] = _json(r["result"], None)
            r["has_pdf"] = bool(r.get("pdf_b64"))
            if not full:
                r.pop("pdf_b64", None)
        return rows

    @staticmethod
    def state(b, items):
        """what the person sees: Draft / Cancelled / Sent / Received / In progress / Done"""
        if b["status"] in ("Draft", "Cancelled"):
            return b["status"]
        live = [i for i in items if i["status"] != "Cancelled"]
        if live and all(i["status"] == "Resulted" for i in live):
            return "Done"
        if any(i["status"] == "Resulted" for i in live):
            return "In progress"
        if any(i["status"] == "Received" for i in live):
            return "Received"
        return "Sent"

    def _card(self, b, items=None):
        items = self._items(b["id"]) if items is None else items
        live = [i for i in items if i["status"] != "Cancelled"]
        d = dict(b)
        d["state"] = self.state(b, items)
        d["tests"] = len(live)
        d["patients"] = len({i["patient_id"] for i in live})
        d["received_n"] = sum(1 for i in live if i["status"] in ("Received", "Resulted"))
        d["resulted_n"] = sum(1 for i in live if i["status"] == "Resulted")
        return d

    def get(self, user, bid):
        b = self._batch(bid)
        me = self.mine(user)
        if not b or (user.get("role") != "admin" and me not in (b["from_code"], b["to_code"])):
            raise ValueError("No such batch.")
        if b["status"] == "Draft" and b["from_code"] != me and user.get("role") != "admin":
            raise ValueError("No such batch.")
        items = self._items(bid)
        out = self._card(b, items)
        out["items"] = items
        return out

    def list(self, user, scope="out", day="", q="", branch=""):
        me = self.mine(user, branch)
        col = "to_code" if scope == "in" else "from_code"
        sql, args = "SELECT * FROM sendouts WHERE %s=?" % col, [me]
        if scope == "in":
            sql += " AND status<>'Draft' AND status<>'Cancelled'"
        if day:
            sql += " AND date(created,'unixepoch','localtime')=?"
            args.append(day)
        if q:
            sql += " AND (batch_no LIKE ? OR id IN (SELECT batch_id FROM sendout_items WHERE patient LIKE ? OR patient_id LIKE ? OR src_obr LIKE ? OR dest_obr LIKE ?))"
            args += ["%" + q + "%"] * 5
        sql += " ORDER BY created DESC LIMIT 300"
        return [self._card(b) for b in self.db.all(sql, args)]

    def default_receiver(self, user):
        me = self.mine(user)
        pref = BR.clean_code(self.cfg.get("sendout.default_receiver", ""))
        if pref and pref != me and self._br(pref):
            return pref
        last = self.db.one("SELECT to_code FROM sendouts WHERE from_code=? ORDER BY created DESC LIMIT 1", (me,))
        return last["to_code"] if last else ""

    def info(self, user):
        me = self.mine(user)
        frm = self._br(me) or {"code": me, "name": me, "id": ""}
        return {"from": frm, "branches": [b for b in self.branches()], "default_receiver": self.default_receiver(user),
                "local_path": self.cfg.get("sendout.local_path", ""), "auto_receive": bool(self.cfg.get("sendout.auto_receive", True))}

    # ---- create / change a draft
    def save(self, user, body):
        me = self.mine(user)
        frm = self._br(me)
        if not frm:
            raise ValueError("Your account has no branch.")
        to = self._br(body.get("to_code"))
        if not to:
            raise ValueError("Choose the receiving branch.")
        if to["code"] == frm["code"]:
            raise ValueError("The receiving branch must be a different branch from the sending branch.")
        obrs = list(dict.fromkeys(str(x) for x in (body.get("obrs") or [])))
        now = time.time()
        with self.lock:
            bid = body.get("id")
            if bid:
                b = self._batch(bid)
                if not b or (b["from_code"] != frm["code"] and user.get("role") != "admin"):
                    raise ValueError("No such batch.")
                if b["status"] != "Draft":
                    raise ValueError("This batch was already submitted, it cannot be changed. Cancel it and make a new one.")
                self.db.run("UPDATE sendouts SET to_code=?,to_name=?,note=?,local_path=?,updated=? WHERE id=?",
                            (to["code"], to["name"], str(body.get("note", ""))[:300], str(body.get("local_path", "")).strip(), now, bid))
            else:
                bid = self._new_no(frm["code"])
                self.db.run("INSERT INTO sendouts(id,batch_no,from_code,from_name,to_code,to_name,status,note,local_path,created_by,created,updated,branch) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (bid, bid, frm["code"], frm["name"], to["code"], to["name"], "Draft", str(body.get("note", ""))[:300],
                             str(body.get("local_path", "")).strip(), user.get("name", ""), now, now, frm["id"]))
            have = {r["src_obr"] for r in self.db.all("SELECT src_obr FROM sendout_items WHERE batch_id=?", (bid,))}
            for obr in obrs:
                if obr not in have:
                    self._add_item(bid, frm, obr, now)
            for obr in have - set(obrs):
                self.db.run("DELETE FROM sendout_items WHERE id=?", (bid + ":" + obr,))
        return self.get(user, bid)

    def _add_item(self, bid, frm, obr, now):
        o = self.E.order(obr)
        if not o or o["dept"] != "LAB":
            raise ValueError("%s is not a laboratory order." % obr)
        if o["status"] != "Pending":
            raise ValueError("%s (%s) is already %s; only tests that are still pending can be sent out." % (obr, o["name"], o["status"].lower()))
        if str(o.get("branch")) != str(frm["id"]):
            raise ValueError("%s belongs to another branch." % obr)
        ch = self.db.one("SELECT status FROM charges WHERE id=?", (o["charge_id"],)) or {}
        if self.cfg.get("sendout.paid_only", True) and ch.get("status") not in ("Paid", "Guarantor"):
            raise ValueError("%s (%s) is not paid yet." % (obr, o["name"]))
        other = self.db.one("SELECT s.batch_no FROM sendout_items i JOIN sendouts s ON s.id=i.batch_id WHERE i.src_obr=? AND i.status<>'Cancelled' "
                            "AND s.status IN ('Draft','Sent') AND s.id<>?", (obr, bid))
        if other:
            raise ValueError("%s (%s) is already in batch %s." % (obr, o["name"], other["batch_no"]))
        self.db.run("INSERT OR REPLACE INTO sendout_items(id,batch_id,src_obr,patient_id,patient,code,name,grp,priority,doctor,status,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (bid + ":" + obr, bid, obr, o["patient_id"], json.dumps(o["patient"], ensure_ascii=False), o["code"], o["name"],
                     self.group_of(o["code"], o["name"]), o.get("priority", ""), o.get("doctor", ""), "Pending", now))

    def _own(self, user, bid):
        b = self._batch(bid)
        if not b or (b["from_code"] != self.mine(user) and user.get("role") != "admin"):
            raise ValueError("No such batch.")
        return b

    # ---- submit / cancel (sender)
    def submit(self, user, bid):
        with self.lock:
            b = self._own(user, bid)
            if b["status"] != "Draft":
                raise ValueError("This batch was already submitted.")
            frm = self._br(b["from_code"]) or {"id": b["branch"]}
            items = self._items(bid)
            if not items:
                raise ValueError("Add at least one patient test first.")
            for i in items:                                           # still pending? (someone may have started it meanwhile)
                o = self.E.order(i["src_obr"])
                if not o or o["status"] != "Pending":
                    raise ValueError("%s (%s) is no longer pending. Remove it from the batch." % (i["src_obr"], i["name"]))
            now = time.time()
            with self.db.tx():
                self.db.run("UPDATE sendouts SET status='Sent', submitted=?, updated=? WHERE id=?", (now, now, bid))
                self.db.run("UPDATE sendout_items SET updated=? WHERE batch_id=?", (now, bid))
                for i in items:
                    self.db.run("UPDATE orders SET status='Sent', sent_machine=?, updated=? WHERE obr=?", ("SEND OUT > " + b["to_name"], now, i["src_obr"]))
            for i in items:                                           # their reagent is not used here: the other lab uses it
                self.E.emit("sendout", self.E.order(i["src_obr"]))
            self.db.hl7_log("OUT", "SENDOUT", bid, "OK", "%d test(s) to %s" % (len(items), b["to_name"]))
            b = self._batch(bid)
            files = self.write_files(b, self._items(bid))
        self.tick()
        out = self.get(user, bid)
        out["files"] = files
        return out

    def cancel(self, user, bid):
        with self.lock:
            b = self._own(user, bid)
            items = self._items(bid)
            if b["status"] == "Cancelled":
                return self.get(user, bid)
            if b["status"] == "Sent" and any(i["status"] != "Pending" for i in items):
                raise ValueError("The other laboratory already received this batch. Ask them to stop, or wait for the results.")
            now = time.time()
            with self.db.tx():
                self.db.run("UPDATE sendouts SET status='Cancelled', updated=? WHERE id=?", (now, bid))
                self.db.run("UPDATE sendout_items SET status='Cancelled', updated=? WHERE batch_id=?", (now, bid))
                if b["status"] == "Sent":
                    for i in items:
                        self.db.run("UPDATE orders SET status='Pending', sent_machine='', updated=? WHERE obr=? AND status='Sent'", (now, i["src_obr"]))
            if b["status"] == "Sent":
                for i in items:
                    self.E.emit("sendout_cancel", self.E.order(i["src_obr"]))
            self.db.hl7_log("OUT", "SENDOUT", bid, "CANCELLED", "")
        return self.get(user, bid)

    # ---- the files of a batch: HL7 (one ORM per patient) + CSV (opens in Excel)
    def csv_text(self, b, items):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["Batch No", "Sending Branch", "Receiving Branch", "Order No", "Patient No", "Patient Name", "Birthdate", "Gender", "Group", "Examination", "Status"])
        for i in items:
            p = i["patient"]
            b8 = re.sub(r"\D", "", p.get("birth", ""))[:8]
            w.writerow([b["batch_no"], b["from_name"], b["to_name"], i["src_obr"], i["patient_id"], self._pname(p),
                        "%s-%s-%s" % (b8[4:6], b8[6:8], b8[:4]) if len(b8) == 8 else "", {"M": "MALE", "F": "FEMALE"}.get(p.get("sex"), ""), i["grp"], i["name"], i["status"]])
        return "\ufeff" + out.getvalue()

    def hl7_text(self, b, items):
        by = {}
        for i in items:
            by.setdefault(i["patient_id"], []).append(i)
        cfgd = dict(self.cfg.data, branch=dict(self.cfg.data.get("branch", {}), name=b["from_name"], code=b["from_code"]))
        msgs = []
        for pid, group in by.items():
            orders = [{"obr": i["src_obr"], "code": i["code"], "name": i["name"], "dept": "LAB", "priority": i["priority"], "doctor": i["doctor"]} for i in group]
            msgs.append(S.build_orm(group[0]["patient"], orders, cfgd, "HCLAB", b["to_name"]))
        return "".join(msgs)

    def write_files(self, b, items):
        written, items = [], [i for i in items if i["status"] != "Cancelled"]
        folders = [self.cfg.folder("SENDOUT")]
        extra = (b.get("local_path") or self.cfg.get("sendout.local_path", "") or "").strip().strip('"')
        if extra:
            folders.append(Path(extra))
        for f in folders:
            try:
                f.mkdir(parents=True, exist_ok=True)
                for ext, text in (("hl7", self.hl7_text(b, items)), ("csv", self.csv_text(b, items))):
                    tmp = f / (b["batch_no"] + "." + ext + ".part")
                    tmp.write_text(text, encoding="utf-8", newline="")
                    tmp.replace(f / (b["batch_no"] + "." + ext))
                written.append(str(f))
            except OSError as e:
                self.db.hl7_log("OUT", "SENDOUT", b["batch_no"], "ERROR", "cannot write to %s: %s" % (f, e))
        return written

    # ------------------------------------------------------------------ receiver
    def receive(self, user, bid):
        """The receiving laboratory accepts the batch: one order per test (its own OBR), HL7 to HCLAB."""
        b = self._batch(bid)
        if not b or b["status"] != "Sent":
            raise ValueError("No such batch.")
        if user is not None and user.get("role") != "admin" and self.mine(user) != b["to_code"]:
            raise PermissionError("This batch is for another branch.")
        n = self._receive(b)
        return {"received": n, "batch": self.get(user, bid) if user else None}

    def _receive(self, b):
        to, frm = self._br(b["to_code"]), self._br(b["from_code"]) or {"id": b["branch"], "name": b["from_name"], "code": b["from_code"]}
        if not to:
            return 0
        with self.lock:
            items = [i for i in self._items(b["id"]) if i["status"] == "Pending"]
            by = {}
            for i in items:
                by.setdefault(i["patient_id"], []).append(i)
            now, made = time.time(), 0
            for k, (pid, group) in enumerate(by.items(), 1):
                pat = dict(group[0]["patient"])
                pat["id"] = self.E.patient_upsert(pat, to)
                cid = "SO-%s-%02d" % (b["batch_no"][3:], k)
                orders = []
                for i in group:
                    o = self.E._new_order(cid, pat, i["code"], i["name"], "LAB", 0, i["priority"] or "Routine", i["doctor"] or "", "SENDOUT", i["src_obr"], bid=to["id"], net=0)
                    self.db.run("UPDATE orders SET sms_state='SENDOUT' WHERE obr=?", (o["obr"],))      # the patient is texted by the branch that charged
                    self.db.run("UPDATE sendout_items SET status='Received', dest_obr=?, received=?, updated=? WHERE id=?", (o["obr"], now, now, i["id"]))
                    orders.append(self.E.order(o["obr"]))
                    made += 1
                if not self.db.one("SELECT 1 FROM charges WHERE id=?", (cid,)):
                    self.db.run("INSERT INTO charges(id,number,patient_id,patient_name,patient,doctor,priority,subtotal,discount_type,discount_id,discount,total,received,status,source,cashier,created,updated,branch,branch_code) "
                                "VALUES(?,?,?,?,?,?,?,0,'','',0,0,0,'Send-out','SENDOUT',?,?,?,?,?)",
                                (cid, cid, pat["id"], self.E._pname(pat), json.dumps(pat), group[0]["doctor"] or "", group[0]["priority"] or "Routine",
                                 "Send out from " + b["from_name"], now, now, to["id"], to["code"]))
                self.E._write_orders(pat, orders, cid, prefix="SENDOUT_", archive=False, br=frm)
                for o in orders:
                    self.E.emit("order", o)
            if made:
                self.db.hl7_log("IN", "SENDOUT", b["batch_no"], "OK", "%d test(s) from %s put into HCLAB" % (made, b["from_name"]))
            return made

    def _notice_once(self, key, *a, **k):
        if self.db.one("SELECT 1 FROM kv WHERE key=?", (key,)):
            return False
        self.db.run("INSERT INTO kv VALUES(?,?,?)", (key, "1", time.time()))
        self.E.notify(*a, **k)
        return True

    # ------------------------------------------------------------------ the background step (every few seconds, see app.py)
    def tick(self):
        did = 0
        with self.lock:
            served = self.served()
            # 1. receiving branch: new batch -> notice (+ HCLAB)
            for b in self.db.all("SELECT * FROM sendouts WHERE status='Sent'"):
                if b["to_code"] in served:
                    items = self._items(b["id"])
                    n = len([i for i in items if i["status"] != "Cancelled"])
                    if self._notice_once("_so.in:" + b["id"], "sendout_in", "LAB", "Send out from %s" % b["from_name"],
                                         "Batch %s: %d test(s) of %d patient(s)" % (b["batch_no"], n, len({i["patient_id"] for i in items})), branch=b["to_code"]):
                        did += 1
                    if self.cfg.get("sendout.auto_receive", True) and any(i["status"] == "Pending" for i in items):
                        did += self._receive(b)
            # 2. receiving branch: HCLAB finished a test -> copy result into the batch
            for i in self.db.all("SELECT i.*, s.to_code, s.batch_no FROM sendout_items i JOIN sendouts s ON s.id=i.batch_id WHERE i.status='Received' AND s.status='Sent'"):
                if i["to_code"] in served and self._capture(i):
                    did += 1
            # 3. sending branch: the result is in -> into our own order, then tell the lab
            for i in self.db.all("SELECT i.*, s.from_code, s.from_name, s.to_name, s.batch_no FROM sendout_items i JOIN sendouts s ON s.id=i.batch_id WHERE i.status='Resulted' AND s.status='Sent'"):
                if i["from_code"] in served and self._apply(i):
                    did += 1
            for b in self.db.all("SELECT * FROM sendouts WHERE status='Sent'"):
                if b["from_code"] in served and self.state(b, self._items(b["id"])) == "Done":
                    if self._notice_once("_so.done:" + b["id"], "sendout_done", "LAB", "Send out finished", "Batch %s: all results from %s are in." % (b["batch_no"], b["to_name"]), branch=b["from_code"]):
                        did += 1
        return did

    def _capture(self, i):
        o = self.E.order(i["dest_obr"])
        if not o or o["status"] != "Resulted":
            return False
        res = o.get("result") or {}
        if self.cfg.get("lab.use_source_pdf", True) and not res.get("src_pdf") and time.time() - (o["updated"] or 0) < 45:
            return False                                  # give HCLAB a moment to leave its own PDF, it is the one the sender should print
        pdf = ""
        try:
            f = Path(o.get("pdf_file") or "")
            if f.is_file() and f.stat().st_size <= MAX_PDF:
                pdf = base64.b64encode(f.read_bytes()).decode()
        except OSError:
            pdf = ""
        now = time.time()
        self.db.run("UPDATE sendout_items SET status='Resulted', result=?, pdf_b64=?, resulted=?, updated=? WHERE id=?",
                    (json.dumps(res, ensure_ascii=False), pdf, now, now, i["id"]))
        self.db.hl7_log("-", "SENDOUT", i["batch_no"], "OK", "result of %s (%s) ready" % (i["name"], i["dest_obr"]))
        return True

    def _apply(self, i):
        src = self.E.order(i["src_obr"])
        if not src or src["status"] in ("Resulted", "Cancelled"):
            return False
        res = dict(_json(i["result"], {}))
        res.pop("src_pdf", None)
        res.update({"kind": "lab", "by": res.get("by") or i["to_name"], "sendout": {"batch": i["batch_no"], "lab": i["to_name"], "obr": i["dest_obr"]}})
        try:
            self.E.save_result(src["obr"], res)
            if i.get("pdf_b64"):
                folder = self.cfg.folder("SENDOUT_RESULTS")
                f = folder / (i["dest_obr"] + ".pdf")
                f.write_bytes(base64.b64decode(i["pdf_b64"]))
                self.E._attach_lab_pdf(self.E.order(src["obr"]), f)
        except Exception as e:                            # noqa: BLE001 - one bad result must not stop the others
            self.db.hl7_log("-", "SENDOUT", i["batch_no"], "ERROR", "%s: %s" % (i["src_obr"], e))
            return False
        return True

    # ------------------------------------------------------------------ the Results tab
    def results(self, user, day="", q="", branch=""):
        me = self.mine(user, branch)
        sql = ("SELECT i.*, s.batch_no, s.to_name, s.to_code FROM sendout_items i JOIN sendouts s ON s.id=i.batch_id "
               "WHERE s.from_code=? AND s.status='Sent' AND i.status='Resulted'")
        args = [me]
        if day:
            sql += " AND date(i.resulted,'unixepoch','localtime')=?"
            args.append(day)
        if q:
            sql += " AND (i.patient LIKE ? OR i.patient_id LIKE ? OR i.src_obr LIKE ? OR i.name LIKE ? OR s.batch_no LIKE ?)"
            args += ["%" + q + "%"] * 5
        sql += " ORDER BY i.resulted DESC LIMIT 400"
        out = []
        for r in self.db.all(sql, args):
            src = self.E.order(r["src_obr"]) or {}
            p = _json(r["patient"], {})
            out.append({"id": r["id"], "batch_no": r["batch_no"], "lab": r["to_name"], "patient_id": r["patient_id"], "name": self._pname(p), "test": r["name"], "group": r["grp"],
                        "src_obr": r["src_obr"], "dest_obr": r["dest_obr"], "resulted": r["resulted"], "applied": src.get("status") == "Resulted",
                        "has_pdf": bool(src.get("pdf_file")), "obs": (_json(r["result"], {}) or {}).get("obs") or []})
        return out

    def pending_counts(self, user):
        me = self.mine(user)
        inc = self.db.one("SELECT COUNT(DISTINCT s.id) n FROM sendouts s JOIN sendout_items i ON i.batch_id=s.id WHERE s.to_code=? AND s.status='Sent' AND i.status IN ('Pending','Received')", (me,))
        out = self.db.one("SELECT COUNT(DISTINCT s.id) n FROM sendouts s JOIN sendout_items i ON i.batch_id=s.id WHERE s.from_code=? AND s.status='Sent' AND i.status IN ('Pending','Received')", (me,))
        return {"incoming": inc["n"], "waiting": out["n"]}
