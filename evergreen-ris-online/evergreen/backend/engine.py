"""The engine: ONE charge -> orders for every department, HL7 in / out, results -> PDF named by OBR.

  charge()            cashier charges once; every test becomes an order with its own unique OBR number
  process_file()      read a HL7 file (standard / FOREIGN / result), then move it to its archive (or error) folder
  ingest_order()      HL7 order from outside -> charge + orders (the same thing the cashier makes)
  ingest_result()     HL7 result (from HCLAB / Sysmex / other) -> match by OBR -> PDF
"""
import json
import os
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

from . import branches as BR, hl7_foreign, hl7_standard as S, lab_pdf, obr as OBR, outputs
from .config import IMAGING
from .pdf_result import jpeg_info, make_result_pdf, safe_name

DEPTS = ("LAB", "XRAY", "US", "ECG", "ECHO", "OTHER")
DN = {"LAB": "Laboratory", "XRAY": "X-ray", "US": "Ultrasound", "ECG": "ECG", "ECHO": "2D Echo", "OTHER": "Other"}
PAPER_KEY = {"LAB": "lab", "XRAY": "xray", "US": "us", "ECG": "ecg", "ECHO": "ecg", "OTHER": "lab"}
STATUSES = ("Pending", "Sent", "In progress", "Resulted", "Cancelled")


def _today():
    return datetime.now().strftime("%Y-%m-%d")


class Engine:
    def __init__(self, db, settings):
        self.db, self.cfg = db, settings
        self.lock = threading.RLock()
        self.hooks = []            # functions called with (event, order dict) - machines, sms, ...

    # ------------------------------------------------------------ small helpers
    @property
    def branch(self):
        return str(self.cfg.get("branch.id", "01"))

    def emit(self, event, order):
        for h in list(self.hooks):
            try:
                h(event, order)
            except Exception as e:                 # a broken hook must never stop the charge
                self.db.hl7_log("-", "HOOK", event, "ERROR", e)

    def depts_on(self):
        """The departments of this edition: X-ray and ultrasound in the RIS edition, all of them in the full one."""
        return IMAGING if self.cfg.is_ris() else DEPTS

    def services(self, active_only=True):
        where = ["active=1"] if active_only else []
        if self.cfg.is_ris():
            where.append("dept IN (%s)" % ",".join("'%s'" % d for d in IMAGING))
        q = "SELECT code,name,dept,price,active,template FROM services" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY dept,name"
        return self.db.all(q)

    def service_save(self, s):
        code = re.sub(r"[^A-Za-z0-9._-]", "", str(s.get("code", "")).strip().upper())
        if not code or not str(s.get("name", "")).strip():
            raise ValueError("Service code and name are required.")
        dept = s.get("dept", "LAB") if s.get("dept") in DEPTS else "LAB"
        if self.cfg.is_ris() and dept not in IMAGING:
            raise ValueError("This is the RIS edition: add X-ray or Ultrasound tests only.")
        self.db.run("INSERT INTO services(code,name,dept,price,active,updated,template) VALUES(?,?,?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET "
                    "name=excluded.name,dept=excluded.dept,price=excluded.price,active=excluded.active,updated=excluded.updated,template=excluded.template",
                    (code, s["name"].strip(), dept, float(s.get("price") or 0), 1 if s.get("active", 1) else 0, time.time(), s.get("template") or ""))
        return code

    def service_delete(self, code):
        self.db.run("UPDATE services SET active=0, updated=? WHERE code=?", (time.time(), code))

    def _dept_map(self):
        return {r["code"]: r["dept"] for r in self.services(False)}

    def pdf_dir(self):
        return self.cfg.folder("pdf")

    # ------------------------------------------------------------ patients (rows of the Patient screen)
    def new_pid(self, rows, code=""):
        """CALA2611210007 = branch code + date + that day's counter (seen in the HCLAB / WEBCIMS files); PT100000001 when no branch code"""
        code = BR.clean_code(code)
        if not code:
            n = max([int(m.group(1)) for r in rows for m in [re.fullmatch(r"PT(\d+)", r["id"])] if m] + [100000000]) + 1
            return "PT%d" % n
        head = code + datetime.now().strftime("%y%m%d")
        n = max([int(r["id"][len(head):]) for r in rows if re.fullmatch(re.escape(head) + r"\d{4,}", str(r["id"]))] + [0]) + 1
        return "%s%04d" % (head, n)

    def patient_upsert(self, p, br=None):
        """Make sure the patient exists in the Patient screen. Returns the patient id used."""
        db = self.db
        rows = [json.loads(r["data"]) for r in db.all("SELECT data FROM records WHERE coll='eg-patients' AND deleted=0")]
        pid = (p.get("id") or "").strip()
        full = lambda x: (x.get("lastname", "").lower(), x.get("firstname", "").lower())
        hit = next((r for r in rows if pid and r["id"] == pid), None)
        if hit and p.get("last") and full(hit) != (p["last"].lower(), p.get("first", "").lower()) and hit.get("birth_year"):
            hit = None                                   # same number, different person -> new id below
            pid = ""
        if not hit and p.get("birth") and p.get("last"):
            by, bm, bd = int(p["birth"][:4]), int(p["birth"][4:6]), int(p["birth"][6:8])
            hit = next((r for r in rows if full(r) == (p["last"].lower(), p.get("first", "").lower()) and r.get("birth_year") == by
                        and r.get("birth_month") == bm and r.get("birth_day") == bd), None)
        if hit:
            return hit["id"]
        if not pid or any(r["id"] == pid for r in rows):
            pid = self.new_pid(rows, (br or {}).get("code", ""))
        now = datetime.now().isoformat()
        b = p.get("birth", "")
        by, bm, bd = (int(b[:4]), int(b[4:6]), int(b[6:8])) if len(b) == 8 else (None, None, None)
        age = 0
        if by:
            t = datetime.now()
            age = t.year - by - ((t.month, t.day) < (bm, bd))
        mob = re.sub(r"\D", "", p.get("mobile", ""))
        mob = mob[1:] if mob.startswith("0") else mob
        sfx = p.get("suffix", "")
        rec = {"id": pid, "name": " ".join(x for x in (p.get("first", ""), p.get("middle", ""), p.get("last", ""), sfx) if x),
               "lastname": p.get("last", ""), "firstname": p.get("first", ""), "middlename": p.get("middle", ""), "suffix": sfx,
               "age": age, "sex": {"M": "Male", "F": "Female"}.get(p.get("sex", ""), "Male"), "civil_status": "Single",
               "birth_month": bm, "birth_day": bd, "birth_year": by, "photo": "", "admitted": _today(), "discharged": _today(),
               "diagnosis": "Outpatient (RIS)", "department": "Imaging", "status": "Discharged", "room": "Outpatient",
               "email": p.get("email", ""), "mobile": mob, "telephone": "", "senior_id": "", "pwd_id": "", "pagibig_id": "",
               "phil_membership": "", "street": p.get("address", ""), "province": "", "city": "", "barangay": "",
               "created_at": now, "updated_at": now}
        o = db.one("SELECT COALESCE(MAX(ord),0)+1 AS n FROM records WHERE coll='eg-patients'")["n"]
        db.run("INSERT OR REPLACE INTO records VALUES('eg-patients',?,?,?,?,?,0)", (pid, (br or {}).get("id") or self.branch, o, json.dumps(rec, ensure_ascii=False), time.time()))
        db.run("INSERT INTO kv VALUES('_rev',?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
               (str(time.time()), time.time()))
        return pid

    # ------------------------------------------------------------ ONE charge for everything
    def packages(self, active_only=True):
        rows = self.db.all("SELECT code,name,description,price,active FROM packages" + (" WHERE active=1" if active_only else "") + " ORDER BY name")
        sv = {x["code"]: x for x in self.services(False)}
        if self.cfg.is_ris():                          # a package that holds a laboratory test is not part of the RIS
            allp = {}
            for r in self.db.all("SELECT package_code,service_code FROM package_items"):
                allp.setdefault(r["package_code"], []).append(r["service_code"])
            rows = [p for p in rows if allp.get(p["code"]) and all(c in sv for c in allp[p["code"]])]
        for p in rows:
            codes = [r["service_code"] for r in self.db.all("SELECT service_code FROM package_items WHERE package_code=? ORDER BY service_code", (p["code"],))]
            p["items"] = [{"code": c, "name": sv[c]["name"], "dept": sv[c]["dept"], "price": sv[c]["price"]} for c in codes if c in sv]
            p["list_total"] = round(sum(i["price"] for i in p["items"]), 2)
        return rows

    def package_save(self, p):
        code = re.sub(r"[^A-Za-z0-9._-]", "", str(p.get("code", "")).strip().upper())
        if not code or not str(p.get("name", "")).strip():
            raise ValueError("Package code and name are required.")
        items = [c for c in dict.fromkeys(p.get("items") or []) if c]
        if not items:
            raise ValueError("Choose at least one test for the package.")
        known = {x["code"] for x in self.services(False)}
        if [c for c in items if c not in known]:
            raise ValueError("The package has a test that does not exist.")
        now = time.time()
        with self.db.tx():
            self.db.con.execute("INSERT INTO packages(code,name,description,price,active,updated) VALUES(?,?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET "
                                "name=excluded.name,description=excluded.description,price=excluded.price,active=excluded.active,updated=excluded.updated",
                                (code, p["name"].strip(), p.get("description", ""), float(p.get("price") or 0), 1 if p.get("active", 1) else 0, now))
            self.db.con.execute("DELETE FROM package_items WHERE package_code=?", (code,))
            for c in items:
                self.db.con.execute("INSERT INTO package_items VALUES(?,?)", (code, c))
        return code

    def package_delete(self, code):
        self.db.run("UPDATE packages SET active=0, updated=? WHERE code=?", (time.time(), code))

    def discount_rule(self, name):
        """-> (percent, ID number needed, minimum age).  'Senior Citizen' means 60 and up even if the list says nothing."""
        for x in self.cfg.get("charging.discounts", []) or []:
            if x.get("name") == name:
                age = int(x.get("min_age") or 0)
                if not age and "senior" in str(name).lower():
                    age = 60
                return float(x.get("pct") or 0), bool(x.get("id_required")), age
        return 0.0, False, 0

    @staticmethod
    def age_years(birth, on=None):
        b = re.sub(r"\D", "", str(birth or ""))[:8]
        try:
            d = datetime.strptime(b, "%Y%m%d").date()
        except ValueError:
            return None
        t = (on or datetime.now()).date()
        return t.year - d.year - ((t.month, t.day) < (d.month, d.day))

    def charge_preview(self, d):
        """the total of a charge, without saving anything"""
        sv = {s["code"]: s for s in self.services()}
        pk = {p["code"]: p for p in self.packages()}
        sub = sum(float(sv[c]["price"]) for c in d.get("items", []) if c in sv) + sum(float(pk[c]["price"]) for c in d.get("packages", []) if c in pk)
        pct = self.discount_rule(d.get("discount_type") or "")[0]
        return {"subtotal": round(sub, 2), "total": round(sub - round(sub * pct / 100.0, 2), 2)}

    def check_discount(self, dtype, pat, discount_id=""):
        """the discount must fit the patient: ID number when the list says so, and the age (Senior Citizen = 60 and up)"""
        if not dtype:
            return 0.0
        pct, need_id, min_age = self.discount_rule(dtype)
        if not any(x.get("name") == dtype for x in self.cfg.get("charging.discounts", []) or []):
            raise ValueError("Unknown discount type: %s." % dtype)
        if min_age:
            age = self.age_years(pat.get("birth"))
            if age is None:
                raise ValueError("The %s discount is for age %d and up. This patient has no birth date: add it in Patient first." % (dtype, min_age))
            if age < min_age:
                raise ValueError("The %s discount is for age %d and up. This patient is %d year(s) old, so the discount is not allowed." % (dtype, min_age, age))
        if need_id and not str(discount_id or "").strip():
            raise ValueError("Enter the %s ID number for the discount." % dtype)
        return pct

    def charge(self, d, user=None, cashier=None):
        """ONE charge for everything: single tests and packages together."""
        cashier_name = (user or {}).get("name") or cashier or "cashier"
        pat = d.get("patient") or {}
        if not (pat.get("last") or pat.get("first")):
            raise ValueError("Choose a patient first.")
        codes = [c for c in d.get("items", []) if c]
        pcodes = [c for c in d.get("packages", []) if c]
        if not codes and not pcodes:
            raise ValueError("Add at least one test or package to charge.")
        sv = {s["code"]: s for s in self.services()}
        pk = {p["code"]: p for p in self.packages()}
        miss = [c for c in codes if c not in sv] + [c for c in pcodes if c not in pk]
        if miss:
            raise ValueError("Unknown test or package: " + ", ".join(miss))
        specs, lines = [], []
        for c in codes:
            s = sv[c]
            specs.append({"code": c, "name": s["name"], "dept": s["dept"], "price": float(s["price"]), "pkg": None})
            lines.append(("service", c, s["name"], float(s["price"]), ""))
        for pc in pcodes:
            p = pk[pc]
            if not p["items"]:
                raise ValueError("Package %s has no tests." % p["name"])
            tot, left = p["list_total"] or 1.0, float(p["price"])
            for i, it in enumerate(p["items"]):
                share = round(float(p["price"]) * it["price"] / tot, 2) if i < len(p["items"]) - 1 else round(left, 2)
                left -= share
                specs.append({"code": it["code"], "name": it["name"], "dept": it["dept"], "price": share, "pkg": p})
            lines.append(("package", pc, p["name"], float(p["price"]), json.dumps([{"code": i["code"], "name": i["name"], "dept": i["dept"]} for i in p["items"]])))
        subtotal = round(sum(l[3] for l in lines), 2)
        dtype = d.get("discount_type") or ""
        pct = self.check_discount(dtype, pat, d.get("discount_id", ""))
        discount = round(subtotal * pct / 100.0, 2)
        total = round(subtotal - discount, 2)
        received = float(d.get("received") or 0)
        guarantor = str(d.get("guarantor") or "").strip()
        method = str(d.get("method") or "").strip()
        methods = self.cfg.get("charging.methods", ["Cash", "GCash", "Bank"]) or ["Cash"]
        if received > 0 and not method:
            method = methods[0]                                   # older callers (importers, tests) pay in cash
        if received > 0 and method not in methods:
            raise ValueError("Unknown payment method. Choose: " + ", ".join(methods) + ".")
        if received <= 0:
            method = ""
        paid = received + 0.005 >= total
        status = "Paid" if paid else ("Guarantor" if guarantor else "Unpaid")
        br = (user or {}).get("branch") or {"id": self.branch, "name": self.cfg.get("branch.name", ""), "code": BR.clean_code(self.cfg.get("branch.code", ""))}
        bid, code = br.get("id") or self.branch, br.get("code", "")
        pat["id"] = pat.get("id") or self.patient_upsert(pat, br)
        now = time.time()
        day = datetime.now().strftime("%y%m%d")
        key = "CH" + code + day
        with self.db.tx():
            r = self.db.con.execute("SELECT last FROM obr_seq WHERE day=?", (key,)).fetchone()
            n = (r["last"] if r else 0) + 1
            self.db.con.execute("INSERT INTO obr_seq VALUES(?,?) ON CONFLICT(day) DO UPDATE SET last=excluded.last", (key, n))
        if code:
            number, cid = "%s-%s-%04d" % (code, day, n), "%s%s%04d" % (code, day, n)       # CALA-261121-0013  /  CALA2611210013 (the HL7 file name)
        else:
            number, cid = "INV-%s-%04d" % (day, n), "CH-%s-%s-%04d" % (bid, day, n)
        pregnant, pre_emp = 1 if d.get("pregnant") else 0, 1 if d.get("pre_emp") else 0
        orders = []
        for sp in specs:
            net = round(sp["price"] * (100 - pct) / 100.0, 2)
            o = self._new_order(cid, pat, sp["code"], sp["name"], sp["dept"], sp["price"], d.get("priority", "Routine"), d.get("doctor", ""),
                                "LOCAL", "", package=sp["pkg"], net=net, bid=bid)
            if pregnant or pre_emp:
                self.db.run("UPDATE orders SET pregnant=?, pre_emp=? WHERE obr=?", (pregnant, pre_emp, o["obr"]))
                o = self.order(o["obr"])
            orders.append(o)
        self.db.run("INSERT INTO charges(id,number,patient_id,patient_name,patient,doctor,priority,subtotal,discount_type,discount_id,discount,total,received,"
                    "status,source,cashier,created,updated,branch,cashier_id,method,reference,guarantor,hmo,pre_emp,pregnant,branch_code) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, number, pat["id"], self._pname(pat), json.dumps(pat), d.get("doctor", ""), d.get("priority", "Routine"),
                     subtotal, dtype, d.get("discount_id", ""), discount, total, received, status, "LOCAL", cashier_name, now, now, bid,
                     (user or {}).get("id"), method, str(d.get("reference") or "").strip(), guarantor, str(d.get("hmo") or "").strip(), pre_emp, pregnant, code))
        for k, c, nm, pr, det in lines:
            self.db.run("INSERT INTO charge_lines(charge_id,kind,code,name,price,detail) VALUES(?,?,?,?,?,?)", (cid, k, c, nm, pr, det))
        if received > 0:
            self.db.run("INSERT INTO payments(charge_id,created,amount,method,reference,cashier,cashier_id,branch_code) VALUES(?,?,?,?,?,?,?,?)",
                        (cid, now, min(received, total), method, str(d.get("reference") or "").strip(), cashier_name, (user or {}).get("id"), code))
        self._write_orders(pat, orders, cid, br=br)
        self._announce(pat, orders, cid)
        for o in orders:
            self.emit("order", o)
        return {"id": cid, "number": number, "status": status, "subtotal": subtotal, "discount": discount, "total": total, "cashier": cashier_name,
                "branch": br, "method": method, "guarantor": guarantor, "hmo": str(d.get("hmo") or ""), "reference": str(d.get("reference") or ""), "received": received,
                "doctor": d.get("doctor", ""), "pregnant": bool(pregnant), "pre_emp": bool(pre_emp), "discount_type": dtype,
                "change": round(max(0, received - total), 2), "patient": pat, "orders": orders, "lines": [{"kind": l[0], "code": l[1], "name": l[2], "price": l[3]} for l in lines]}

    # ------------------------------------------------------------ collecting the rest of a payment later
    def _methods(self):
        return self.cfg.get("charging.methods", ["Cash", "GCash", "Bank"]) or ["Cash"]

    def balances(self, q="", branch_code=""):
        """charges that still have something to collect (patient pays later, or a guarantor owes it)"""
        sql = ("SELECT c.*, COALESCE((SELECT SUM(amount) FROM payments p WHERE p.charge_id=c.id),0) paid FROM charges c WHERE c.status IN ('Unpaid','Guarantor')")
        a = []
        if q:
            sql += " AND (c.number LIKE ? OR c.patient_name LIKE ? OR c.patient_id LIKE ?)"
            a += ["%%%s%%" % q] * 3
        if branch_code:
            sql += " AND COALESCE(c.branch_code,'')=?"
            a.append(branch_code)
        out = []
        for r in self.db.all(sql + " ORDER BY c.created DESC LIMIT 300", a):
            bal = round(float(r["total"] or 0) - float(r["paid"] or 0), 2)
            if bal > 0.004:
                out.append({"id": r["id"], "number": r["number"], "patient_id": r["patient_id"], "patient_name": r["patient_name"], "created": r["created"], "total": r["total"],
                            "paid": round(float(r["paid"]), 2), "balance": bal, "status": r["status"], "guarantor": r["guarantor"] or "", "hmo": r["hmo"] or ""})
        return out

    def pay_balance(self, cid, amount, method="", reference="", user=None, note=""):
        r = self.db.one("SELECT * FROM charges WHERE id=? AND status IN ('Unpaid','Guarantor')", (cid,))
        if not r:
            raise ValueError("This charge has nothing left to pay.")
        amount = float(amount or 0)
        if amount <= 0:
            raise ValueError("Enter the amount received.")
        methods = self._methods()
        method = method or methods[0]
        if method not in methods:
            raise ValueError("Unknown payment method. Choose: " + ", ".join(methods) + ".")
        paid = float(self.db.one("SELECT COALESCE(SUM(amount),0) s FROM payments WHERE charge_id=?", (cid,))["s"])
        bal = round(float(r["total"] or 0) - paid, 2)
        applied = round(min(amount, bal), 2)
        now = time.time()
        self.db.run("INSERT INTO payments(charge_id,created,amount,method,reference,cashier,cashier_id,branch_code,note) VALUES(?,?,?,?,?,?,?,?,?)",
                    (cid, now, applied, method, str(reference or "").strip(), (user or {}).get("name", ""), (user or {}).get("id"), r["branch_code"] or "", note))
        left = round(bal - applied, 2)
        status = "Paid" if left <= 0.004 else r["status"]
        self.db.run("UPDATE charges SET received=?, status=?, updated=? WHERE id=?", (round(paid + applied, 2), status, now, cid))
        return {"id": cid, "number": r["number"], "paid_now": applied, "balance": max(0.0, left), "change": round(max(0.0, amount - bal), 2), "status": status}

    # ------------------------------------------------------------ expenses (money that went out of the cashier)
    def expense_add(self, d, user=None):
        amount = round(float(d.get("amount") or 0), 2)
        if amount <= 0:
            raise ValueError("Enter the amount spent.")
        desc = str(d.get("description") or "").strip()
        if not desc:
            raise ValueError("Write what the money was spent for.")
        cats = self.cfg.get("charging.expense_categories", []) or []
        cat = str(d.get("category") or "").strip() or "Other"
        if cats and cat not in cats:
            raise ValueError("Choose the kind of expense from the list.")
        methods = self._methods()
        method = str(d.get("method") or "").strip() or methods[0]
        if method not in methods:
            raise ValueError("Unknown payment method. Choose: " + ", ".join(methods) + ".")
        today = datetime.now().strftime("%Y-%m-%d")
        day = str(d.get("date") or today)
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Choose a real date.")
        if day > today:
            raise ValueError("The date cannot be in the future.")
        br = (user or {}).get("branch") or {}
        cur = self.db.run("INSERT INTO expenses(created,day,category,description,amount,method,reference,cashier,cashier_id,branch_code) VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (time.time(), day, cat, desc[:200], amount, method, str(d.get("reference") or "").strip()[:60], (user or {}).get("name", ""), (user or {}).get("id"),
                           br.get("code", BR.clean_code(self.cfg.get("branch.code", "")))))
        return self.db.one("SELECT * FROM expenses WHERE id=?", (cur.lastrowid,))

    def expense_void(self, eid, user):
        r = self.db.one("SELECT * FROM expenses WHERE id=?", (eid,))
        if not r:
            raise LookupError("expense")
        if user["role"] != "admin" and (r["cashier_id"] != user["id"] or r["day"] != datetime.now().strftime("%Y-%m-%d")):
            raise PermissionError("You can remove only your own expenses of today. Ask the admin.")
        self.db.run("UPDATE expenses SET voided=1, void_by=? WHERE id=?", (user["name"], eid))
        return {"ok": True}

    def expenses(self, d1, d2=None, cashier="", branch_code=""):
        sql = "SELECT * FROM expenses WHERE voided=0 AND day BETWEEN ? AND ?"
        a = [d1, d2 or d1]
        if cashier:
            sql += " AND cashier=?"
            a.append(cashier)
        if branch_code:
            sql += " AND COALESCE(branch_code,'')=?"
            a.append(branch_code)
        return self.db.all(sql + " ORDER BY created", a)

    # ------------------------------------------------------------ the cashier's day: earnings, discounts, cash / GCash / bank, expenses
    def cashier_day(self, d1, d2=None, cashier="", branch_code=""):
        """What happened between two dates (default one day).  Charges = what was sold; collections = money received on those days
        (also for older charges that were paid later); expenses = money paid out."""
        d2 = d2 or d1
        day = "date(%s,'unixepoch','localtime') BETWEEN ? AND ?"
        a = [d1, d2]
        sql = "SELECT * FROM charges WHERE " + (day % "created") + " AND status<>'Cancelled'"
        if cashier:
            sql += " AND cashier=?"
            a.append(cashier)
        if branch_code:
            sql += " AND COALESCE(branch_code,'')=?"
            a.append(branch_code)
        rows = self.db.all(sql + " ORDER BY created", a)
        ids = {r["id"] for r in rows}
        psql, pa = "SELECT p.*, c.number, c.patient_name, c.patient_id FROM payments p LEFT JOIN charges c ON c.id=p.charge_id WHERE " + (day % "p.created"), [d1, d2]
        if cashier:
            psql += " AND p.cashier=?"
            pa.append(cashier)
        if branch_code:
            psql += " AND COALESCE(p.branch_code,'')=?"
            pa.append(branch_code)
        pays = self.db.all(psql + " ORDER BY p.created", pa)
        meth = {m: {"count": 0, "amount": 0.0} for m in self._methods()}
        tot = {"count": len(rows), "gross": 0.0, "discount": 0.0, "net": 0.0, "collected": 0.0, "collected_earlier": 0.0, "guarantor": 0.0, "unpaid": 0.0,
               "expenses": 0.0, "net_after_expenses": 0.0, "cash_in_drawer": 0.0}
        disc, guar, cash_by, lines, earlier = {}, {}, {}, [], []
        for p in pays:
            amt = float(p["amount"] or 0)
            tot["collected"] += amt
            m = meth.setdefault(p["method"] or "Cash", {"count": 0, "amount": 0.0})
            m["count"] += 1
            m["amount"] += amt
            c = cash_by.setdefault(p["cashier"] or "", {"count": 0, "amount": 0.0})
            c["count"] += 1
            c["amount"] += amt
            if p["charge_id"] not in ids:
                tot["collected_earlier"] += amt
                earlier.append({"time": p["created"], "number": p["number"] or "", "patient": p["patient_name"] or "", "amount": round(amt, 2), "method": p["method"] or "",
                                "reference": p["reference"] or "", "cashier": p["cashier"] or ""})
        for r in rows:
            sub, dis, net = float(r["subtotal"] or 0), float(r["discount"] or 0), float(r["total"] or 0)
            paid = float(self.db.one("SELECT COALESCE(SUM(amount),0) s FROM payments WHERE charge_id=?", (r["id"],))["s"])
            tot["gross"] += sub
            tot["discount"] += dis
            tot["net"] += net
            left = round(net - paid, 2)
            if left > 0.004:
                if r["guarantor"]:
                    tot["guarantor"] += left
                    g = guar.setdefault(r["guarantor"], {"count": 0, "amount": 0.0})
                    g["count"] += 1
                    g["amount"] += left
                else:
                    tot["unpaid"] += left
            if r["discount_type"]:
                x = disc.setdefault(r["discount_type"], {"count": 0, "amount": 0.0})
                x["count"] += 1
                x["amount"] += dis
            lines.append({"number": r["number"], "time": r["created"], "patient": r["patient_name"], "patient_id": r["patient_id"], "subtotal": sub, "discount": dis,
                          "discount_type": r["discount_type"] or "", "total": net, "received": round(paid, 2), "method": r["method"] or "", "reference": r["reference"] or "",
                          "guarantor": r["guarantor"] or "", "hmo": r["hmo"] or "", "doctor": r["doctor"] or "", "cashier": r["cashier"] or "", "status": r["status"],
                          "balance": max(0.0, left), "pre_emp": bool(r["pre_emp"]), "pregnant": bool(r["pregnant"])})
        ex = self.expenses(d1, d2, cashier, branch_code)
        ex_cat, ex_method = {}, {}
        for x in ex:
            tot["expenses"] += float(x["amount"])
            c = ex_cat.setdefault(x["category"] or "Other", {"count": 0, "amount": 0.0})
            c["count"] += 1
            c["amount"] += float(x["amount"])
            ex_method[x["method"] or "Cash"] = ex_method.get(x["method"] or "Cash", 0.0) + float(x["amount"])
        tot["net_after_expenses"] = tot["collected"] - tot["expenses"]
        tot["cash_in_drawer"] = meth.get("Cash", {"amount": 0.0})["amount"] - ex_method.get("Cash", 0.0)
        rnd = lambda x: {k: (round(v, 2) if isinstance(v, float) else v) for k, v in x.items()}
        return {"from": d1, "to": d2, "totals": rnd(tot), "methods": {k: rnd(v) for k, v in meth.items()}, "discounts": {k: rnd(v) for k, v in disc.items()},
                "guarantors": {k: rnd(v) for k, v in guar.items()}, "cashiers": {k: rnd(v) for k, v in cash_by.items()}, "lines": lines, "earlier": earlier,
                "expenses": [{"id": x["id"], "time": x["created"], "day": x["day"], "category": x["category"], "description": x["description"], "amount": x["amount"],
                              "method": x["method"], "reference": x["reference"] or "", "cashier": x["cashier"] or ""} for x in ex],
                "expense_categories": {k: rnd(v) for k, v in ex_cat.items()}, "expense_methods": {k: round(v, 2) for k, v in ex_method.items()},
                "branch": BR.resolve(self.cfg, branch_code) if branch_code else None}

    # ------------------------------------------------------------ notifications (Inbox)
    def notify(self, kind, dept, title, body, obr="", patient_name="", charge_id="", branch=""):
        """branch = a branch code: only people working for that branch (and the admin) see the notice; empty = everybody of the department"""
        self.db.run("INSERT INTO notifications(ts,kind,dept,title,body,obr,patient_name,charge_id,branch) VALUES(?,?,?,?,?,?,?,?,?)",
                    (time.time(), kind, dept, title, body, obr, patient_name, charge_id, branch))

    def _announce(self, pat, orders, cid):
        """One notice per department: 'new patient / new tests' - only that department (and admin) will see it."""
        by = {}
        for o in orders:
            by.setdefault(o["dept"], []).append(o)
        for dept, os_ in by.items():
            self.notify("new_order", dept, "New %s test" % DN.get(dept, dept), "%s: %s" % (self._pname(pat), ", ".join(o["name"] for o in os_)),
                        os_[0]["obr"], self._pname(pat), cid)

    @staticmethod
    def _pname(p):
        return " ".join(x for x in (p.get("first", ""), p.get("middle", ""), p.get("last", ""), p.get("suffix", "")) if x)

    def _new_order(self, cid, pat, code, name, dept, price, priority, doctor, source, ext, obr=None, package=None, net=None, bid=None):
        bid = bid or self.branch
        obr = obr or OBR.new_obr(self.db, bid, int(self.cfg.get("obr.digits", 4)), source)
        now = time.time()
        self.db.run("INSERT INTO orders(obr,charge_id,patient_id,patient,code,name,dept,price,priority,doctor,status,source,external_ref,"
                    "created,updated,branch,package_code,package_name,package_ref,net) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (obr, cid, pat.get("id", ""), json.dumps(pat), code, name, dept, price, priority, doctor, "Pending", source, ext, now, now, bid,
                     (package or {}).get("code", ""), (package or {}).get("name", ""), ("%s:%s" % (cid, package["code"])) if package else "",
                     price if net is None else net))
        return self.order(obr)

    def _write_orders(self, pat, orders, cid, prefix="", archive=True, br=None):
        """The ORM files: ALL tests in one file into the archive folder (what the SMS sender reads) and one file per
        department into HL7_OUT (what a machine / HCLAB that works with files picks up)."""
        cfgd = self.cfg.data
        if br and br.get("name"):                       # the branch that charged is the sending facility: LDC CALAMBA CITY
            cfgd = dict(cfgd, hl7=dict(cfgd.get("hl7", {}), sending_facility=br["name"]), branch=dict(cfgd.get("branch", {}), **{k: br[k] for k in ("id", "name", "code") if k in br}))
        try:
            allmsg = S.build_orm(pat, orders, cfgd)
            name = "%s%s.hl7" % (prefix, cid)
            if archive and self.cfg.get("hl7.archive_standard_orders", True):
                self._write(self.cfg.folder("hl7_archive") / name, allmsg)
            if self.cfg.get("hl7.write_out_orders", True):
                for dept in sorted({o["dept"] for o in orders}):
                    part = [o for o in orders if o["dept"] == dept]
                    recv = ("HCLAB", "SYSMEX") if dept == "LAB" else ("RIS", dept)
                    if dept == "LAB" and self.cfg.get("hl7.hclab_style", "webcims") == "webcims":
                        text = S.build_orm_hclab(pat, part, cfgd)       # HCLAB only understands the WEBCIMS layout
                        for _sc, _sn, grp in S.hclab_groups(part, cfgd.get("hl7", {})):      # HCLAB names ONE PDF for all the tests of a section: remember which
                            for o in grp:
                                self.db.run("UPDATE orders SET lab_group=? WHERE obr=?", (grp[0]["obr"], o["obr"]))
                    else:
                        text = S.build_orm(pat, part, cfgd, *recv)
                    self._write(self.cfg.folder("hl7_out") / ("%s%s_%s.hl7" % (prefix, cid, dept)), text)
                    self._mirror("hl7", "%s%s_%s.hl7" % (prefix, cid, dept), dept, text=text)
            self.db.hl7_log("OUT", "ORM", name, "OK", "%d order(s)" % len(orders))
        except OSError as e:
            self.db.hl7_log("OUT", "ORM", cid, "ERROR", e)

    def _mirror(self, kind, fname, dept="", text=None, src=None):
        """ALSO put this file in every extra path (Settings > HL7 & PDF folders). The main folders and the file format are not touched."""
        for e in outputs.entries(self.cfg, kind, dept):
            try:
                folder = Path(e["path"])
                folder.mkdir(parents=True, exist_ok=True)
                tmp = folder / (fname + ".part")
                if text is not None:
                    tmp.write_text(text, encoding="utf-8", newline="")
                else:
                    shutil.copyfile(str(src), str(tmp))
                os.replace(tmp, folder / fname)
            except OSError as ex:
                self.db.hl7_log("OUT", "COPY", fname, "ERROR", "%s (%s): %s" % (e["name"], e["path"], ex))

    @staticmethod
    def _write(path, text):
        tmp = str(path) + ".part"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)

    # ------------------------------------------------------------ reading orders
    def order(self, obr):
        r = self.db.one("SELECT * FROM orders WHERE obr=?", (obr,))
        return self._row(r) if r else None

    @staticmethod
    def _row(r):
        r["patient"] = json.loads(r["patient"] or "{}")
        r["result"] = json.loads(r["result"]) if r.get("result") else None
        return r

    def orders(self, dept="", status="", q="", limit=200, day="", depts=None):
        sql, a = "SELECT * FROM orders WHERE 1=1", []
        if depts is not None:                      # the departments this person may see
            if not depts:
                return []
            sql += " AND dept IN (%s)" % ",".join("?" * len(depts))
            a += list(depts)
        if dept:
            sql += " AND dept=?"
            a.append(dept)
        if status:
            sql += " AND status=?"
            a.append(status)
        if day:
            sql += " AND date(created,'unixepoch','localtime')=?"
            a.append(day)
        if q:
            sql += " AND (obr LIKE ? OR patient LIKE ? OR name LIKE ? OR external_ref LIKE ? OR patient_id LIKE ?)"
            a += ["%" + q + "%"] * 5
        sql += " ORDER BY id DESC LIMIT ?"
        a.append(limit)
        return [self._row(r) for r in self.db.all(sql, a)]

    def set_status(self, obr, status):
        if status not in STATUSES:
            raise ValueError("bad status")
        self.db.run("UPDATE orders SET status=?, updated=? WHERE obr=?", (status, time.time(), obr))
        return self.order(obr)

    # ------------------------------------------------------------ results -> PDF named by OBR
    # ------------------------------------------------------------ pictures (X-ray / ultrasound images, logos, e-signatures)
    def asset_save(self, data, by=""):
        if len(data) > 8 * 1024 * 1024:
            raise ValueError("The picture is too big (8 MB at most).")
        try:
            jpeg_info(data)
        except ValueError:
            raise ValueError("Only JPEG pictures can be stored (the screen converts them for you).")
        import hashlib
        aid = hashlib.sha1(data).hexdigest()[:16]
        self.db.run("INSERT OR IGNORE INTO assets(id,kind,mime,data,created) VALUES(?,?,?,?,?)", (aid, "jpeg", "image/jpeg", data, time.time()))
        return aid

    def asset_get(self, aid):
        r = self.db.one("SELECT data FROM assets WHERE id=?", (aid,)) if aid else None
        return bytes(r["data"]) if r else None

    def paper_for(self, dept, user=None, branch_id=None):
        kind = PAPER_KEY.get(dept, "lab")
        paper = json.loads(json.dumps(self.cfg.get("paper", {}).get(kind, {})))
        paper.setdefault("header", {}).setdefault("title", self.cfg.get("branch.name", ""))
        b = BR.by_id(self.cfg, branch_id) if branch_id else None
        paper["result_prefix"] = (b or {}).get("code") or (self.cfg.get("branch.code", "") or "").strip() or str(self.cfg.get("branch.id", ""))
        if b and not paper["header"].get("title_set"):
            paper["header"]["title"] = paper["header"].get("title") or b["name"]
        if user and user.get("sig_asset") and paper.get("layout") != "imaging":      # the signer's own e-signature
            paper.setdefault("signature", {})["asset"] = user["sig_asset"]
        return paper

    def patient_photo(self, pid):
        """the photo kept on the Patient screen (a data URL) -> stored as a picture we can print"""
        import base64
        r = self.db.one("SELECT data FROM records WHERE coll='eg-patients' AND id=? AND deleted=0", (pid,)) if pid else None
        try:
            url = (json.loads(r["data"]).get("photo") or "") if r else ""
            if url.startswith("data:image") and "," in url:
                return self.asset_save(base64.b64decode(url.split(",", 1)[1]))
        except (ValueError, KeyError, TypeError):
            pass
        return ""

    def preview_pdf(self, dept, paper, user=None):
        """A sample result with the paper design being edited (not saved yet) - bytes of a PDF."""
        import tempfile
        order = {"obr": "012611190001", "name": {"LAB": "Complete Blood Count", "XRAY": "Chest PA", "US": "Whole Abdomen Ultrasound"}.get(dept, "12-Lead ECG"),
                 "dept": dept, "doctor": "Dr. Sample Doctor", "priority": "Routine", "created": time.time()}
        patient = {"first": "Juan", "middle": "S", "last": "Dela Cruz", "id": "PT100000001", "birth": "19800512", "sex": "M", "mobile": "09171234567", "address": "Sample street, Sample City"}
        if dept == "LAB":
            res = {"kind": "lab", "obs": [{"name": "WBC", "value": "6.5", "unit": "10^3/uL", "range": "4.0-10.0", "flag": ""}, {"name": "HGB", "value": "17.2", "unit": "g/dL", "range": "12-16", "flag": "H"},
                                           {"name": "PLT", "value": "250", "unit": "10^3/uL", "range": "150-450", "flag": ""}]}
        else:
            res = {"kind": "report", "html": "<div><b>FINDINGS:</b></div><div>The lungs are clear. The heart is not enlarged. No mass or fluid is seen.</div><div><b>IMPRESSION:</b></div><ul><li>Normal study.</li></ul>"}
        res["by"] = (user or {}).get("name") or "Sample Signer"
        res["verified_by"] = {"name": res["by"], "title": (user or {}).get("position") or "Radiologic Technologist", "license": (user or {}).get("license") or "0000000"}
        res["paper"] = {"photo": {"show": True, "force": True}} if dept in ("XRAY",) else {}
        paper = json.loads(json.dumps(paper or {}))
        paper.setdefault("header", {}).setdefault("title", self.cfg.get("branch.name", ""))
        paper["result_prefix"] = (self.cfg.get("branch.code", "") or "").strip() or str(self.cfg.get("branch.id", ""))
        if user and user.get("sig_asset") and not paper.get("signature", {}).get("asset") and paper.get("layout") != "imaging":
            paper.setdefault("signature", {})["asset"] = user["sig_asset"]
        fd, path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            make_result_pdf(path, order, patient, res, paper, self.cfg.get("branch.name", ""), self.asset_get, DN.get(dept, dept))
            return Path(path).read_bytes()
        finally:
            os.unlink(path)

    # ------------------------------------------------------------ results -> PDF named by OBR
    def save_result(self, obr, result, by="", user=None):
        o = self.order(obr)
        if not o:
            raise ValueError("No order with OBR " + obr)
        if o["status"] == "Cancelled":
            raise ValueError("This order was cancelled.")
        result = dict(result or {})
        result.setdefault("kind", "lab" if o["dept"] == "LAB" else "report")
        if user:
            result["by"] = result.get("by") or user["name"]
            result["role"] = result.get("role") or user.get("position", "")
        elif by:
            result.setdefault("by", by)
        paper = self.paper_for(o["dept"], user, o.get("branch"))
        if paper.get("layout") == "imaging":
            if user:                                   # the person saving the report = "Verified by"; the radiologist is chosen in the report window
                result.setdefault("verified_by", {"name": user["name"], "title": user.get("position", ""), "license": user.get("license", "")})
            if not result.get("photo") and (paper.get("photo") or {}).get("show"):
                result["photo"] = self.patient_photo(o.get("patient_id") or o["patient"].get("id"))
        elif user and (user.get("position") or user.get("license")):
            paper["signer"] = {"name": result.get("by", ""), "title": user.get("position", ""), "license": user.get("license", "")}
        path = self.pdf_dir() / safe_name(obr)
        make_result_pdf(str(path), o, o["patient"], result, paper, self.cfg.get("branch.name", ""), self.asset_get, DN.get(o["dept"], o["dept"]))
        self._mirror("pdf", path.name, o["dept"], src=path)
        self.db.run("UPDATE orders SET result=?, pdf_file=?, status='Resulted', updated=? WHERE obr=?",
                    (json.dumps(result, ensure_ascii=False), str(path), time.time(), obr))
        self.db.hl7_log("-", "PDF", path.name, "OK", o["name"])
        o = self.order(obr)
        self.notify("result", o["dept"], "Result ready", "%s: %s" % (self._pname(o["patient"]), o["name"]), obr, self._pname(o["patient"]), o["charge_id"])
        self.emit("result", o)
        return o

    def attach_pdf(self, obr, src):
        """A machine (ECG, ...) produced its own PDF: copy it in as <OBR>.pdf"""
        o = self.order(obr)
        if not o:
            raise ValueError("No order with OBR " + obr)
        dest = self.pdf_dir() / safe_name(obr)
        tmp = str(dest) + ".part"
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
        self._mirror("pdf", dest.name, o["dept"], src=dest)
        self.db.run("UPDATE orders SET pdf_file=?, status='Resulted', updated=? WHERE obr=?", (str(dest), time.time(), obr))
        self.db.hl7_log("IN", "PDF", Path(src).name, "OK", obr)
        o = self.order(obr)
        self.notify("result", o["dept"], "Result ready", "%s: %s" % (self._pname(o["patient"]), o["name"]), obr, self._pname(o["patient"]), o["charge_id"])
        self.emit("result", o)
        return o

    # ------------------------------------------------------------ HCLAB's own PDFs (one per OBR)
    @staticmethod
    def _lab_keys(o):
        r = o.get("result") or {}
        return [o["obr"], o.get("lab_group"), o.get("external_ref"), r.get("placer"), r.get("filler")]

    def _attach_lab_pdf(self, o, src):
        """copy HCLAB's PDF in as <OBR>.pdf and remember where it came from (the result values stay as they are)"""
        dest = self.pdf_dir() / safe_name(o["obr"])
        if str(src) == str(dest):
            return False
        tmp = str(dest) + ".part"
        shutil.copyfile(str(src), tmp)
        os.replace(tmp, dest)
        self._mirror("pdf", dest.name, o["dept"], src=dest)
        res = o.get("result") or {}
        res["src_pdf"] = str(src)
        was = o["status"]
        self.db.run("UPDATE orders SET pdf_file=?, result=?, status='Resulted', updated=? WHERE obr=?",
                    (str(dest), json.dumps(res, ensure_ascii=False), time.time(), o["obr"]))
        self.db.hl7_log("IN", "PDF", Path(src).name, "OK", "HCLAB PDF for " + o["obr"])
        if was != "Resulted":
            o = self.order(o["obr"])
            self.notify("result", o["dept"], "Result ready", "%s: %s" % (self._pname(o["patient"]), o["name"]), o["obr"], self._pname(o["patient"]), o["charge_id"])
            self.emit("result", o)
        return True

    def collect_lab_pdfs(self, patient_id="", charge_id="", days=3, link="", idx=None):
        """Attach HCLAB's PDF to EVERY lab order of the patient / charge (or of the last few days). -> {'found': n, 'missing': [obr...]}"""
        idx = idx if idx is not None else lab_pdf.index(self.cfg)
        sql, a = "SELECT obr FROM orders WHERE dept='LAB' AND status!='Cancelled'", []
        if charge_id:
            sql += " AND charge_id=?"
            a.append(charge_id)
        elif patient_id:
            sql += " AND patient_id=? AND created>?"
            a += [patient_id, time.time() - days * 86400]
        else:
            sql += " AND created>?"
            a.append(time.time() - days * 86400)
        found, missing = 0, []
        for r in self.db.all(sql + " ORDER BY id", a):
            o = self.order(r["obr"])
            src = lab_pdf.find(self._lab_keys(o), idx, link)
            if not src:
                missing.append(o["obr"])
                continue
            have = (o.get("result") or {}).get("src_pdf")
            if have == str(src) and o.get("pdf_file") and os.path.exists(o["pdf_file"]):
                found += 1
                continue
            try:
                if self._attach_lab_pdf(o, src):
                    found += 1
            except OSError as e:
                self.db.hl7_log("IN", "PDF", str(src), "ERROR", e)
                missing.append(o["obr"])
        return {"found": found, "missing": missing, "folders": lab_pdf.folders(self.cfg)}

    def poll_lab_pdfs(self):
        if not lab_pdf.folders(self.cfg) or not self.cfg.get("lab.use_source_pdf", True):
            return 0
        waiting = self.db.all("SELECT obr FROM orders WHERE dept='LAB' AND status!='Cancelled' AND created>? AND (pdf_file IS NULL OR pdf_file='' OR result NOT LIKE '%src_pdf%') LIMIT 300",
                              (time.time() - 3 * 86400,))
        if not waiting:
            return 0
        return self.collect_lab_pdfs(days=3)["found"]

    def lab_pdf_files(self, q="", limit=300):
        """The PDFs lying in the HCLAB paths, newest first, with the patient / OBR / test they belong to (or 'not matched')."""
        idx = lab_pdf.index_full(self.cfg)

        def mt(kv):
            try:
                return kv[1][0].stat().st_mtime
            except OSError:
                return 0
        items = sorted(idx.items(), key=mt, reverse=True)[:max(limit * 2, 400)]
        rows = self.db.all("SELECT obr,charge_id,lab_group,external_ref,patient_id,patient,name,status,result FROM orders WHERE dept='LAB' AND status!='Cancelled' AND created>?", (time.time() - 60 * 86400,))
        bykey = {}
        for r in rows:
            res = json.loads(r["result"]) if r["result"] else {}
            for k in {r["obr"], r["lab_group"], r["external_ref"], res.get("placer"), res.get("filler")}:
                if k:
                    bykey.setdefault(str(k), []).append(r)
        out, ql = [], (q or "").strip().lower()
        for stem, (path, label) in items:
            ms = bykey.get(stem) or next((v for k, v in bykey.items() if len(k) >= 8 and k in stem), [])
            try:
                st = path.stat()
            except OSError:
                continue
            matched = [{"obr": r["obr"], "charge_id": r["charge_id"], "patient_id": r["patient_id"], "patient_name": self._pname(json.loads(r["patient"] or "{}")), "test": r["name"], "status": r["status"]} for r in ms]
            row = {"file": path.name, "stem": stem, "folder": label, "mtime": st.st_mtime, "size": st.st_size, "matched": matched}
            if ql and ql not in (stem + " " + " ".join(m["patient_name"] + " " + m["patient_id"] + " " + m["test"] + " " + m["obr"] for m in matched)).lower():
                continue
            out.append(row)
            if len(out) >= limit:
                break
        return out

    def lab_pdf_path(self, stem):
        """the real file of a stem found in the HCLAB paths (never a path typed by the browser)"""
        hit = lab_pdf.index_full(self.cfg).get(str(stem))
        return hit[0] if hit else None

    def patient_pdfs(self, charge_id="", patient_id="", day=""):
        """every result PDF (all departments) of one charge, or of one patient on one day -> [(obr, Path)]"""
        sql, a = "SELECT obr,pdf_file,result FROM orders WHERE status='Resulted' AND pdf_file IS NOT NULL AND pdf_file!=''", []
        if charge_id:
            sql += " AND charge_id=?"
            a.append(charge_id)
        elif patient_id:
            sql += " AND patient_id=?"
            a.append(patient_id)
            if day:
                sql += " AND date(created,'unixepoch','localtime')=?"
                a.append(day)
        else:
            return []
        out, seen = [], set()
        for r in self.db.all(sql + " ORDER BY dept, id", a):
            if not os.path.exists(r["pdf_file"]):
                continue
            try:
                src = (json.loads(r["result"]) if r["result"] else {}).get("src_pdf") or ""
            except ValueError:
                src = ""
            if src and src in seen:                      # the tests of one lab section share ONE HCLAB PDF: print it once
                continue
            seen.add(src)
            out.append((r["obr"], Path(r["pdf_file"])))
        return out

    def cancel(self, obr):
        o = self.order(obr)
        if not o or o["status"] == "Resulted":
            raise ValueError("Only an order without a result can be cancelled.")
        so = self.db.one("SELECT s.batch_no FROM sendout_items i JOIN sendouts s ON s.id=i.batch_id WHERE i.src_obr=? AND i.status<>'Cancelled' AND s.status IN ('Draft','Sent')", (obr,))
        if so:
            raise ValueError("This test is in send out batch %s. Cancel the batch (Send Out) first." % so["batch_no"])
        done = self.set_status(obr, "Cancelled")
        self.emit("cancel", o)                              # the supplies used for this test go back to the stock
        return done

    # ------------------------------------------------------------ HL7 from outside
    def _find_dup(self, ext, pid, code, source_tag):
        if not ext:
            return None
        return self.db.one("SELECT obr FROM orders WHERE (external_ref=? OR obr=?) AND patient_id=? AND code=?", (ext, ext, pid, code))

    def ingest_order(self, parsed, source, filename="", raw=""):
        """parsed: result of parse_order() / hl7_foreign.parse().  Returns list of order dicts (new ones)."""
        if self.cfg.is_ris():                          # the RIS edition takes only X-ray / ultrasound orders; laboratory, ECG ... are left out
            keep = [o for o in parsed["orders"] if o["dept"] in IMAGING]
            if len(keep) != len(parsed["orders"]):
                self.db.hl7_log("IN", "HL7", filename, "SKIPPED", "%d order(s) of other departments are not part of the RIS" % (len(parsed["orders"]) - len(keep)))
            if not keep:
                return [], 0, False
            parsed = dict(parsed, orders=keep)
        pat = dict(parsed["patient"])
        foreign = bool(parsed.get("foreign"))
        tag = ("FOREIGN:" + parsed.get("profile", "")) if foreign else source
        pat["id"] = self.patient_upsert(pat)
        sv = {s["code"]: s for s in self.services()}
        created, dups, renum = [], 0, False
        cid = "CH-%s-%s-%s" % (self.branch, datetime.now().strftime("%y%m%d"), datetime.now().strftime("%H%M%S%f")[:9])
        for od in parsed["orders"]:
            ext = od.get("placer") or od.get("filler") or ""
            if self._find_dup(ext, pat["id"], od["code"], tag):
                dups += 1
                continue
            price = od.get("price") or (sv.get(od["code"]) or {}).get("price") or 0
            use = None
            if not foreign and ext and OBR.claim(self.db, ext, "HL7"):
                use = ext                       # the sender's own OBR number is free: keep it
            created.append(self._new_order(cid, pat, od["code"], od["name"], od["dept"], price, od["priority"], od["doctor"],
                                           tag, ext if (ext and ext != use) or foreign else "", use))
            if use is None and ext:
                if foreign:
                    self.db.hl7_log("IN", "OBR", filename, "ASSIGNED", "their number %s kept as reference -> OBR %s" % (ext, created[-1]["obr"]))
                else:
                    renum = True
                    self.db.hl7_log("IN", "OBR", filename, "RENUMBERED", "%s was already used -> %s" % (ext, created[-1]["obr"]))
        if created:
            subtotal = sum(o["price"] or 0 for o in created)
            now = time.time()
            self.db.run("INSERT INTO charges(id,number,patient_id,patient_name,patient,doctor,priority,subtotal,discount_type,discount_id,discount,total,received,status,source,cashier,created,updated,branch) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (cid, "EXT-" + cid[-9:], pat["id"], self._pname(pat), json.dumps(pat), created[0]["doctor"], created[0]["priority"],
                         subtotal, "", "", 0, subtotal, subtotal, "Paid", tag, tag, now, now, self.branch))
            # the backup folder must only hold files whose OBR numbers are the real ones (the SMS sender reads it):
            #  - foreign file  -> a standard HL7 copy with OUR numbers is written there
            #  - standard file with a renumbered OBR -> a corrected copy is written there
            #  - standard file kept as it is -> the original is moved there, nothing extra
            for o in created:
                self.db.run("INSERT INTO charge_lines(charge_id,kind,code,name,price,detail) VALUES(?,?,?,?,?,?)", (cid, "service", o["code"], o["name"], o["price"] or 0, ""))
            self._write_orders(pat, created, cid, prefix=("FOREIGN_" if foreign else "IMPORT_"), archive=(foreign or renum))
            self._announce(pat, created, cid)
            for o in created:
                self.emit("order", o)
        return created, dups, renum

    def ingest_result(self, parsed, filename=""):
        matched, missed = [], []
        pid = parsed.get("patient", {}).get("id", "")
        for r in parsed["results"]:
            o = None
            for key in (r.get("placer"), r.get("filler")):
                if key:
                    o = self.order(key) or (self._row(self.db.one("SELECT * FROM orders WHERE external_ref=? ORDER BY id DESC", (key,)))
                                            if self.db.one("SELECT 1 FROM orders WHERE external_ref=?", (key,)) else None)
                    if o:
                        break
            if not o and pid and r.get("code"):
                row = self.db.one("SELECT obr FROM orders WHERE patient_id=? AND code=? AND status IN ('Pending','Sent','In progress') "
                                  "ORDER BY id DESC", (pid, r["code"]))
                o = self.order(row["obr"]) if row else None
            if not o:
                missed.append(r.get("placer") or r.get("name") or "?")
                continue
            res = {"kind": "lab" if o["dept"] == "LAB" or r["obs"] else "report", "obs": r["obs"], "text": r.get("text", ""),
                   "findings": r.get("text", "") if not r["obs"] else "", "impression": "", "by": parsed.get("sender", ""),
                   "placer": r.get("placer", ""), "filler": r.get("filler", "")}
            done = self.save_result(o["obr"], res)
            if o["dept"] == "LAB" and self.cfg.get("lab.use_source_pdf", True):
                src = lab_pdf.find(self._lab_keys(done), lab_pdf.index(self.cfg), parsed.get("pdf_link", ""))
                if src:
                    try:
                        self._attach_lab_pdf(self.order(o["obr"]), src)
                        done = self.order(o["obr"])
                    except OSError as ex:
                        self.db.hl7_log("IN", "PDF", str(src), "ERROR", ex)
            matched.append(done)
        return matched, missed

    # ------------------------------------------------------------ files and folders
    @staticmethod
    def _read(path):
        b = Path(path).read_bytes()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return b.decode(enc)
            except UnicodeDecodeError:
                continue
        return b.decode("latin-1", "replace")

    @staticmethod
    def _move(src, dest_dir, suffix_note=""):
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / Path(src).name
        if dest.exists():
            dest = dest_dir / (dest.stem + "_" + datetime.now().strftime("%H%M%S%f") + dest.suffix)
        shutil.move(str(src), str(dest))
        if suffix_note:
            try:
                (dest.parent / (dest.name + ".reason.txt")).write_text(suffix_note, encoding="utf-8")
            except OSError:
                pass
        return dest

    def process_text(self, text, kind, name="message"):
        """kind: 'standard' | 'foreign' | 'result'.  Returns a short summary; raises ValueError for unusable input."""
        summary, n_msgs, renum_any = [], 0, False
        for part in S.split_batch(text):
            if not part.strip():
                continue
            n_msgs += 1
            m = S.Msg(part)
            t = m.type
            dm = self._dept_map()
            if t.startswith("ORU"):
                parsed = hl7_foreign.parse(part, dm, self.cfg.get("hl7.foreign_default_profile", "AUTO")) if kind == "foreign" else S.parse_result(part)
                got, missed = self.ingest_result(parsed, name)
                if missed and not got:
                    raise ValueError("result for OBR %s: no matching order" % ", ".join(missed))
                summary.append("%d result(s) -> PDF" % len(got))
            elif t.startswith(("ORM", "OML", "OMG", "OMI")):
                if kind == "foreign":
                    parsed = hl7_foreign.parse(part, dm, self.cfg.get("hl7.foreign_default_profile", "AUTO"))
                else:
                    parsed = S.parse_order(part, dm)
                made, dups, rn = self.ingest_order(parsed, "HL7", name, part)
                renum_any = renum_any or rn
                summary.append("%d order(s)%s" % (len(made), (", %d duplicate(s) skipped" % dups) if dups else ""))
            else:
                raise ValueError("message type %s is not an order or a result" % (t or "?"))
        if not n_msgs:
            raise ValueError("file is empty")
        return "; ".join(summary), renum_any

    def process_file(self, path, kind):
        """Read one file. Success -> archive folder.  Failure -> error folder (with a .reason.txt)."""
        name = Path(path).name
        arch = {"standard": "hl7_archive", "foreign": "foreign_archive", "result": "results_archive"}[kind]
        err = {"standard": "hl7_error", "foreign": "foreign_error", "result": "hl7_error"}[kind]
        try:
            text = self._read(path)
            detail, renum = self.process_text(text, kind, name)
        except Exception as e:                                          # noqa: BLE001 - any failure goes to the error folder
            self.db.hl7_log("IN", kind.upper(), name, "ERROR", e)
            try:
                self._move(path, self.cfg.folder(err), str(e))
            except OSError:
                pass
            return False, str(e)
        try:
            dest = self.cfg.folder(arch)
            if renum:
                dest = dest / "original_numbers"          # the sender's old OBR numbers: kept, but out of the way
            self._move(path, dest)
        except OSError as e:
            self.db.hl7_log("IN", kind.upper(), name, "WARN", "processed but not moved: %s" % e)
        self.db.hl7_log("IN", kind.upper(), name, "OK", detail)
        return True, detail

    def scan(self, kinds=("standard", "foreign", "result")):
        """One pass over the input folders. Files younger than settle_seconds are left alone (still being copied)."""
        settle = float(self.cfg.get("hl7.settle_seconds", 2))
        total = {"ok": 0, "error": 0}
        for kind, key in (("standard", "hl7_in"), ("foreign", "foreign_in"), ("result", "results_in")):
            if kind not in kinds:
                continue
            folder = self.cfg.folder(key)
            try:
                files = sorted((p for p in folder.iterdir() if p.is_file() and not p.name.endswith((".part", ".tmp", ".txt.reason", ".reason.txt"))),
                               key=lambda p: p.stat().st_mtime)
            except OSError:
                continue
            for p in files:
                try:
                    if time.time() - p.stat().st_mtime < settle:
                        continue
                except OSError:
                    continue
                ok, _ = self.process_file(p, kind)
                total["ok" if ok else "error"] += 1
        return total

    # ------------------------------------------------------------ department dashboard (live, one day)
    def dept_stats(self, dept, day="", depts=None):
        day = day or _today()
        if depts is not None and dept not in depts:
            raise PermissionError("You cannot open this department.")
        base = "FROM orders WHERE dept=? AND date(created,'unixepoch','localtime')=?"
        r = self.db.one("SELECT COUNT(DISTINCT patient_id) patients, COUNT(*) tests, "
                        "SUM(status='Pending') pending, SUM(status IN ('Sent','In progress')) running, SUM(status='Resulted') done, "
                        "SUM(status='Cancelled') cancelled, SUM(priority='STAT' AND status IN ('Pending','Sent','In progress')) stat " + base, (dept, day))
        out = {k: (v or 0) for k, v in r.items()}
        out["day"] = day
        out["by_test"] = self.db.all("SELECT name, COUNT(*) n " + base + " AND status<>'Cancelled' GROUP BY name ORDER BY n DESC LIMIT 6", (dept, day))
        return out

    # ------------------------------------------------------------ money
    def _range(self, a, b, branches=None):
        """the date range of a charge (alias c); branches = a list of branch ids -> only the charges that those branches made"""
        cond, args = "date(c.created,'unixepoch','localtime') BETWEEN ? AND ?", [a, b]
        if branches:
            cond += " AND COALESCE(c.branch,'') IN (%s)" % ",".join("?" * len(branches))
            args += [str(x) for x in branches]
        return cond, args

    def _codes(self, branches):
        """branch ids -> branch codes (expenses are tagged with the CODE of the branch)"""
        m = {x["id"]: x["code"] for x in BR.listing(self.cfg)}
        return [m.get(str(x), str(x)) for x in (branches or [])]

    def _expenses_sum(self, x, y, branches=None):
        codes = self._codes(branches)
        r = self.db.one("SELECT COALESCE(SUM(amount),0) s FROM expenses WHERE voided=0 AND day BETWEEN ? AND ?"
                        + ((" AND COALESCE(branch_code,'') IN (%s)" % ",".join("?" * len(codes))) if codes else ""), [x, y] + codes)
        return round(r["s"], 2)

    def finance(self, a, b, branches=None):
        from datetime import date, timedelta
        da, db_ = date.fromisoformat(a), date.fromisoformat(b)
        days = (db_ - da).days + 1
        pa, pb = da - timedelta(days=days), da - timedelta(days=1)
        cond, args = self._range(a, b, branches)

        def totals(x, y):
            c, ar = self._range(x, y, branches)
            r = self.db.one("SELECT COUNT(*) charges, COALESCE(SUM(subtotal),0) gross, COALESCE(SUM(discount),0) discount, "
                            "COALESCE(SUM(CASE WHEN status='Paid' THEN total END),0) earned, COALESCE(SUM(CASE WHEN status<>'Paid' THEN total END),0) unpaid, "
                            "COUNT(DISTINCT patient_id) patients FROM charges c WHERE " + c, ar)
            out = {k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()}
            out["expenses"] = self._expenses_sum(x, y, branches)             # money paid out (Charging > Expenses), not voided
            out["net"] = round(out["earned"] - out["expenses"], 2)
            return out

        def daily(x, y):
            c, ar = self._range(x, y, branches)
            m = {r["day"]: r for r in self.db.all("SELECT date(c.created,'unixepoch','localtime') day, COALESCE(SUM(CASE WHEN status='Paid' THEN total END),0) earned, "
                                                  "COUNT(*) charges FROM charges c WHERE " + c + " GROUP BY day", ar)}
            out, cur = [], date.fromisoformat(x)
            while cur <= date.fromisoformat(y):
                k = cur.isoformat()
                out.append({"day": k, "earned": round(m[k]["earned"], 2) if k in m else 0, "charges": m[k]["charges"] if k in m else 0})
                cur += timedelta(days=1)
            return out

        oj = "FROM orders o JOIN charges c ON c.id=o.charge_id WHERE o.status<>'Cancelled' AND c.status='Paid' AND " + cond
        year = db_.year
        monthly = {r["m"]: r["earned"] for r in self.db.all(
            "SELECT strftime('%m', c.created,'unixepoch','localtime') m, SUM(total) earned FROM charges c WHERE status='Paid' AND strftime('%Y', c.created,'unixepoch','localtime')=?"
            + (" AND COALESCE(c.branch,'') IN (%s)" % ",".join("?" * len(branches)) if branches else "") + " GROUP BY m", [str(year)] + ([str(x) for x in branches] if branches else []))}
        pk = []
        for r in self.db.all("SELECT l.code, l.name, COUNT(*) n, SUM(l.price) earned, MAX(l.detail) detail FROM charge_lines l JOIN charges c ON c.id=l.charge_id "
                             "WHERE l.kind='package' AND " + cond + " GROUP BY l.code, l.name ORDER BY n DESC", args):
            try:
                items = json.loads(r["detail"] or "[]")
            except ValueError:
                items = []
            pk.append({"code": r["code"], "name": r["name"], "count": r["n"], "earned": round(r["earned"] or 0, 2), "items": items})
        return {
            "from": a, "to": b, "days": days, "totals": totals(a, b), "previous": totals(pa.isoformat(), pb.isoformat()),
            "previous_range": [pa.isoformat(), pb.isoformat()], "daily": daily(a, b), "previous_daily": daily(pa.isoformat(), pb.isoformat()),
            "monthly": [round(monthly.get("%02d" % m, 0), 2) for m in range(1, 13)], "year": year,
            "by_dept": [dict(r, name=DN.get(r["dept"], r["dept"])) for r in self.db.all("SELECT o.dept dept, COUNT(*) tests, ROUND(SUM(o.net),2) earned " + oj + " GROUP BY o.dept ORDER BY earned DESC", args)],
            "by_cashier": self.db.all("SELECT c.cashier cashier, COUNT(*) charges, ROUND(SUM(CASE WHEN status='Paid' THEN total ELSE 0 END),2) earned FROM charges c WHERE " + cond + " GROUP BY c.cashier ORDER BY earned DESC", args),
            "tests": [dict(r, dept_name=DN.get(r["dept"], r["dept"])) for r in self.db.all(
                "SELECT o.code code, o.name name, o.dept dept, COUNT(*) count, SUM(o.package_code<>'' AND o.package_code IS NOT NULL) in_package, ROUND(SUM(o.net),2) earned "
                "FROM orders o JOIN charges c ON c.id=o.charge_id WHERE o.status<>'Cancelled' AND " + cond + " GROUP BY o.code, o.name, o.dept ORDER BY count DESC", args)],
            "packages": pk,
        }

    # ------------------------------------------------------------ REPORT: every test counted, per day / month / year, per branch
    def report(self, a, b, group="day", branches=None):
        """All tests and how many times each was done between a and b, plus the charging that made them.
        branches = list of branch ids, or None for ALL branches (admin).  Per branch columns + the total of the branches shown.
        Tests are counted on the branch that CHARGED them; a test another branch sent here (Send Out) is not counted twice."""
        from datetime import date, timedelta
        da, db_ = date.fromisoformat(a), date.fromisoformat(b)
        if db_ < da:
            raise ValueError("The end date is before the start date.")
        days = (db_ - da).days + 1
        if days > 3700:
            raise ValueError("Choose a period of 10 years or less.")
        group = group if group in ("day", "month", "year") else "day"
        if group == "day" and days > 400:
            group = "month"
        if group == "month" and days > 366 * 6:
            group = "year"
        bl = [str(x) for x in branches] if branches else []
        ob = (" AND COALESCE(o.branch,'') IN (%s)" % ",".join("?" * len(bl))) if bl else ""
        dt = lambda col: "date(%s,'unixepoch','localtime') BETWEEN ? AND ?" % col                                   # noqa: E731
        fmt = {"day": "date(%s,'unixepoch','localtime')", "month": "strftime('%%Y-%%m',%s,'unixepoch','localtime')", "year": "strftime('%%Y',%s,'unixepoch','localtime')"}[group]
        ocond = "o.status<>'Cancelled' AND COALESCE(o.source,'')<>'SENDOUT' AND " + dt("o.created") + ob
        oargs = [a, b] + bl
        ccond, cargs = self._range(a, b, bl)
        ccond += " AND COALESCE(c.status,'')<>'Send-out'"

        known = BR.listing(self.cfg)
        seen = {x["id"]: x for x in known}
        tests = {}
        for r in self.db.all("SELECT COALESCE(o.branch,'') br, o.code code, MAX(o.name) name, o.dept dept, COUNT(*) n FROM orders o WHERE " + ocond + " GROUP BY br, o.code, o.dept", oargs):
            t = tests.setdefault((r["code"], r["dept"]), {"code": r["code"], "name": r["name"], "dept": r["dept"], "dept_name": DN.get(r["dept"], r["dept"]), "total": 0, "by_branch": {}})
            t["by_branch"][r["br"]] = t["by_branch"].get(r["br"], 0) + r["n"]
            t["total"] += r["n"]
        per = {}                                            # period key -> branch -> numbers
        for r in self.db.all("SELECT %s k, COALESCE(o.branch,'') br, COUNT(*) n FROM orders o WHERE %s GROUP BY k, br" % (fmt % "o.created", ocond), oargs):
            per.setdefault(r["k"], {}).setdefault(r["br"], {})["tests"] = r["n"]
        money = {}
        for r in self.db.all("SELECT %s k, COALESCE(c.branch,'') br, COUNT(*) charges, COUNT(DISTINCT c.patient_id) patients, COALESCE(SUM(c.subtotal),0) gross, COALESCE(SUM(c.discount),0) discount, "
                             "COALESCE(SUM(CASE WHEN c.status='Paid' THEN c.total END),0) earned, COALESCE(SUM(CASE WHEN c.status<>'Paid' THEN c.total END),0) unpaid "
                             "FROM charges c WHERE %s GROUP BY k, br" % (fmt % "c.created", ccond), cargs):
            per.setdefault(r["k"], {}).setdefault(r["br"], {}).update({x: r[x] for x in ("charges", "patients", "gross", "discount", "earned", "unpaid")})
        codes = self._codes(bl)
        efmt = {"day": "day", "month": "substr(day,1,7)", "year": "substr(day,1,4)"}[group]
        id_of = {k["code"]: k["id"] for k in BR.listing(self.cfg)}
        for r in self.db.all("SELECT %s k, COALESCE(branch_code,'') bc, COALESCE(SUM(amount),0) s FROM expenses WHERE voided=0 AND day BETWEEN ? AND ?%s GROUP BY k, bc"
                             % (efmt, (" AND COALESCE(branch_code,'') IN (%s)" % ",".join("?" * len(codes))) if codes else ""), [a, b] + codes):
            per.setdefault(r["k"], {}).setdefault(id_of.get(r["bc"], r["bc"]), {})["expenses"] = r["s"]
        pats = {r["br"]: r["n"] for r in self.db.all("SELECT COALESCE(c.branch,'') br, COUNT(DISTINCT c.patient_id) n FROM charges c WHERE " + ccond + " GROUP BY br", cargs)}
        all_pats = (self.db.one("SELECT COUNT(DISTINCT c.patient_id) n FROM charges c WHERE " + ccond, cargs) or {"n": 0})["n"]

        for br in {x for t in tests.values() for x in t["by_branch"]} | {x for p in per.values() for x in p} | set(pats) | set(bl):
            if br not in seen:
                seen[br] = {"id": br, "name": ("Branch " + br) if br else "No branch", "code": br}
        shown = [seen[x] for x in ([k["id"] for k in known] + [x for x in seen if x not in {k["id"] for k in known}]) if (not bl or x in bl)]
        if not bl:                                          # all branches: hide a branch that has nothing at all in this period only if it is unknown to the list
            used = {x for t in tests.values() for x in t["by_branch"]} | {x for p in per.values() for x in p}
            shown = [x for x in shown if x["id"] in {k["id"] for k in known} or x["id"] in used]
        Z = lambda: {"tests": 0, "charges": 0, "patients": 0, "gross": 0.0, "discount": 0.0, "earned": 0.0, "unpaid": 0.0, "expenses": 0.0, "net": 0.0}      # noqa: E731
        by_branch = {x["id"]: Z() for x in shown}
        total = Z()
        for k, bm in per.items():
            for br, m in bm.items():
                for f in ("tests", "charges", "gross", "discount", "earned", "unpaid", "expenses"):
                    if br in by_branch:
                        by_branch[br][f] += m.get(f, 0)
                    total[f] += m.get(f, 0)
        for br, n in pats.items():
            if br in by_branch:
                by_branch[br]["patients"] = n
        total["patients"] = all_pats
        for d in list(by_branch.values()) + [total]:
            for f in ("gross", "discount", "earned", "unpaid", "expenses"):
                d[f] = round(d[f], 2)
            d["net"] = round(d["earned"] - d["expenses"], 2)

        keys, cur = [], da
        if group == "day":
            while cur <= db_:
                keys.append(cur.isoformat())
                cur += timedelta(days=1)
        elif group == "month":
            y, m = da.year, da.month
            while (y, m) <= (db_.year, db_.month):
                keys.append("%04d-%02d" % (y, m))
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        else:
            keys = [str(y) for y in range(da.year, db_.year + 1)]
        periods = []
        for k in keys:
            bm = per.get(k, {})
            row = {"key": k, "tests": 0, "charges": 0, "patients": 0, "earned": 0.0, "unpaid": 0.0, "expenses": 0.0, "by_branch": {}}
            for br, m in bm.items():
                row["tests"] += m.get("tests", 0)
                row["charges"] += m.get("charges", 0)
                row["patients"] += m.get("patients", 0)
                row["earned"] += m.get("earned", 0)
                row["unpaid"] += m.get("unpaid", 0)
                row["expenses"] += m.get("expenses", 0)
                row["by_branch"][br] = {"tests": m.get("tests", 0), "charges": m.get("charges", 0), "earned": round(m.get("earned", 0), 2), "expenses": round(m.get("expenses", 0), 2)}
            row["earned"], row["unpaid"], row["expenses"] = round(row["earned"], 2), round(row["unpaid"], 2), round(row["expenses"], 2)
            row["net"] = round(row["earned"] - row["expenses"], 2)
            periods.append(row)

        dept = {}
        for t in tests.values():
            d = dept.setdefault(t["dept"], {"dept": t["dept"], "name": t["dept_name"], "tests": 0, "by_branch": {}})
            d["tests"] += t["total"]
            for br, n in t["by_branch"].items():
                d["by_branch"][br] = d["by_branch"].get(br, 0) + n
        order = list(DN)                                    # categories in the program's own order (Laboratory, X-ray, Ultrasound, ...), unknown ones last
        groups = []
        for d in sorted(dept.values(), key=lambda d: (order.index(d["dept"]) if d["dept"] in order else 99, d["name"] or "")):
            rows = sorted([t for t in tests.values() if t["dept"] == d["dept"]], key=lambda t: (-t["total"], t["name"] or ""))
            groups.append({"dept": d["dept"], "name": d["name"], "total": d["tests"], "by_branch": d["by_branch"], "tests": rows})
        lim = 1500
        charges = self.db.all("SELECT c.id,c.number,c.created,COALESCE(c.branch,'') branch,c.patient_id,c.patient_name,c.subtotal,c.discount,c.total,c.status,c.cashier,c.method,"
                              "(SELECT GROUP_CONCAT(o.name, ', ') FROM orders o WHERE o.charge_id=c.id AND o.status<>'Cancelled') tests "
                              "FROM charges c WHERE " + ccond + " ORDER BY c.created DESC LIMIT ?", cargs + [lim + 1])
        return {"from": a, "to": b, "days": days, "group": group, "branches": shown, "by_branch": by_branch, "total": total, "periods": periods,
                "tests": [t for g in groups for t in g["tests"]], "groups": groups, "by_dept": sorted(dept.values(), key=lambda d: -d["tests"]),
                "charges": charges[:lim], "charges_cut": len(charges) > lim}

    def history(self, a, b, q="", cashier="", limit=300, branches=None):
        cond, args = self._range(a, b, branches)
        sql = "SELECT c.id,c.number,c.patient_id,c.patient_name,c.subtotal,c.discount,c.total,c.received,c.status,c.source,c.cashier,c.created FROM charges c WHERE c.status<>'Send-out' AND " + cond
        if cashier:
            sql += " AND c.cashier=?"
            args.append(cashier)
        if q:
            sql += " AND (c.number LIKE ? OR c.patient_name LIKE ? OR c.patient_id LIKE ? OR c.id IN (SELECT charge_id FROM orders WHERE obr LIKE ?))"
            args += ["%" + q + "%"] * 4
        sql += " ORDER BY c.created DESC LIMIT ?"
        args.append(limit)
        rows = self.db.all(sql, args)
        for r in rows:
            r["lines"] = self.db.all("SELECT kind,code,name,price,detail FROM charge_lines WHERE charge_id=?", (r["id"],))
            r["orders"] = self.db.all("SELECT obr,name,dept,status FROM orders WHERE charge_id=?", (r["id"],))
        return rows

    def folder_counts(self):
        out = {}
        for k, p in self.cfg.all_folders().items():
            try:
                out[k] = {"path": p, "files": sum(1 for x in Path(p).iterdir() if x.is_file() and not x.name.endswith(".reason.txt"))}
            except OSError:
                out[k] = {"path": p, "files": 0}
        return out
