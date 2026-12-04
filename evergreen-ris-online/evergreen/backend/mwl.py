"""The link to the MWL server (the program the X-ray / ultrasound machines ask for their patient list).

  RIS  --charge-->  push the exam to the MWL server (HTTP)  -->  machine asks the MWL server (DICOM C-FIND)
  RIS  <--MPPS--    the MWL server tells us: exam started / done  <--  machine

Every minute all open exams of the last days are sent again, so nothing is missing after the MWL server was off.
Nothing here can stop a charge: errors are written in the HL7 monitor and shown in Settings > MWL server.
"""
import json
import threading
import time
import urllib.error
import urllib.request

from .config import IMAGING

MODALITY = {"XRAY": "DX", "US": "US"}
OPEN = ("Pending", "Sent", "In progress")


def _ts(t):
    return time.strftime("%Y%m%d", time.localtime(t or time.time())), time.strftime("%H%M%S", time.localtime(t or time.time()))


class MwlLink:
    def __init__(self, engine, cfg, db):
        self.E, self.cfg, self.db = engine, cfg, db
        self.lock = threading.Lock()
        self.last_ok = 0.0
        self.last_error = ""
        self.last_sync = 0.0
        self.pushed = 0
        self.wake = threading.Event()
        engine.hooks.append(self._on_event)

    # ------------------------------------------------------------------ settings
    @property
    def enabled(self):
        return bool(self.cfg.get("mwl.enabled")) and bool((self.cfg.get("mwl.url") or "").strip())

    def _headers(self):
        return {"Content-Type": "application/json", "X-MWL-Token": self.cfg.get("mwl.token", "") or ""}

    def _call(self, path, body=None, method=None):
        url = (self.cfg.get("mwl.url") or "").strip().rstrip("/") + path
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method or ("POST" if body is not None else "GET"), headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=float(self.cfg.get("mwl.timeout", 5))) as r:
                return json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error", "")
            except (ValueError, OSError):
                msg = ""
            raise RuntimeError(("The MWL server refused it: %s" % msg) if msg else "The MWL server answered error %s." % e.code)
        except (urllib.error.URLError, OSError) as e:
            raise RuntimeError("Cannot reach the MWL server at %s (%s)." % ((self.cfg.get("mwl.url") or "").strip(), getattr(e, "reason", e)))

    # ------------------------------------------------------------------ order -> MWL entry
    def entry(self, o):
        p = o.get("patient") or {}
        d, t = _ts(o.get("created"))
        status = {"Pending": "SCHEDULED", "Sent": "SCHEDULED", "In progress": "IN PROGRESS", "Resulted": "COMPLETED", "Cancelled": "CANCELLED"}.get(o.get("status"), "SCHEDULED")
        return {"accession": o["obr"], "patient_id": p.get("id", ""), "last": p.get("last", ""), "first": p.get("first", ""),
                "middle": p.get("middle", ""), "suffix": p.get("suffix", ""), "birth_date": p.get("birth", ""), "sex": p.get("sex", ""),
                "modality": MODALITY.get(o["dept"], "OT"), "procedure_code": o.get("code", ""), "procedure_description": o.get("name", ""),
                "referring_physician": o.get("doctor", ""), "scheduled_date": d, "scheduled_time": t,
                "priority": "STAT" if o.get("priority") == "STAT" else "ROUTINE", "status": status,
                "pregnant": "yes" if str(p.get("pregnant", "")).lower() in ("1", "true", "yes") else "",
                "comments": ""}

    # ------------------------------------------------------------------ sending
    def _note(self, ok, err=""):
        if ok:
            self.last_ok, self.last_error = time.time(), ""
        else:
            self.last_error = err

    def push_many(self, orders):
        if not orders:
            return {"new": 0, "updated": 0}
        res = self._call("/api/orders", {"source": "evergreen-ris", "orders": [self.entry(o) for o in orders]})
        self.pushed += len(orders)
        return res

    def push_now(self, order):
        """For the send icon on the worklist: send this exam and say what happened."""
        if not self.enabled:
            return "The MWL server is not switched on (Settings > MWL server)."
        try:
            self.push_many([order])
            self._note(True)
            if order["status"] == "Pending":
                self.E.set_status(order["obr"], "Sent")
            self.db.hl7_log("OUT", "MWL", order["obr"], "OK", "exam given to the MWL server")
            return "Sent to the MWL server: the machine will see it in its worklist."
        except RuntimeError as e:
            self._note(False, str(e))
            self.db.hl7_log("OUT", "MWL", order["obr"], "ERROR", e)
            return str(e)

    def _on_event(self, event, order):
        if order.get("dept") not in IMAGING or not self.enabled:
            return
        if event in ("order", "cancel", "result"):
            threading.Thread(target=self._event, args=(event, order["obr"]), daemon=True).start()

    def _event(self, event, obr):
        o = self.E.order(obr)
        if not o:
            return
        try:
            self.push_many([o])
            self._note(True)
            if event == "order" and o["status"] == "Pending":
                self.E.set_status(obr, "Sent")
            self.db.hl7_log("OUT", "MWL", obr, "OK", {"order": "exam given to the MWL server", "cancel": "cancel sent to the MWL server", "result": "finished sent to the MWL server"}[event])
        except RuntimeError as e:
            self._note(False, str(e))
            self.db.hl7_log("OUT", "MWL", obr, "ERROR", "%s (it is sent again by itself)" % e)

    def sync(self, days=None, everything=False):
        """Send the open exams (and, with everything=True, also the finished / cancelled ones) of the last days."""
        days = int(days or self.cfg.get("mwl.sync_days", 3))
        marks = ",".join("'%s'" % d for d in IMAGING)
        sts = "" if everything else " AND status IN ('Pending','Sent','In progress')"
        rows = self.db.all("SELECT obr FROM orders WHERE dept IN (%s)%s AND created>=? ORDER BY id" % (marks, sts), (time.time() - 86400 * days,))
        orders = [o for o in (self.E.order(r["obr"]) for r in rows) if o]
        orders = [o for o in orders if not str(o.get("sent_machine") or "").startswith("SEND OUT")]
        total = {"new": 0, "updated": 0}
        for i in range(0, len(orders), 100):
            r = self.push_many(orders[i:i + 100])
            total["new"] += r.get("new", 0)
            total["updated"] += r.get("updated", 0)
        for o in orders:
            if o["status"] == "Pending":
                self.E.set_status(o["obr"], "Sent")
        self._note(True)
        self.last_sync = time.time()
        total["orders"] = len(orders)
        return total

    def tick(self):
        if not self.enabled:
            return
        if time.time() - self.last_sync < 60 and not self.wake.is_set():
            return
        self.wake.clear()
        try:
            self.sync()
        except RuntimeError as e:
            self.last_sync = time.time()
            self._note(False, str(e))

    # ------------------------------------------------------------------ tests / status for the screen
    def test(self):
        if not (self.cfg.get("mwl.url") or "").strip():
            return False, "Type the MWL server address first (for example http://127.0.0.1:8770)."
        try:
            j = self._call("/api/health")
            d = j.get("dicom", {})
            self._note(True)
            return True, "Connected to the MWL server %s. DICOM worklist: AE title %s, port %s, %s." % (
                j.get("version", ""), d.get("ae_title", "?"), d.get("port", "?"), "listening" if d.get("listening") else "NOT listening")
        except RuntimeError as e:
            self._note(False, str(e))
            return False, str(e)

    def status(self):
        return {"enabled": self.enabled, "url": self.cfg.get("mwl.url", ""), "last_ok": self.last_ok, "last_error": self.last_error,
                "last_sync": self.last_sync, "pushed": self.pushed}

    # ------------------------------------------------------------------ the machine reports (MPPS) through the MWL server
    def callback(self, body):
        acc = str(body.get("accession", "")).strip()
        ev = str(body.get("event", "")).strip().lower()
        o = self.E.order(acc)
        if not o or o["dept"] not in IMAGING:
            self.db.hl7_log("IN", "MWL", acc, "UNMATCHED", "exam %s reported by the MWL server, no such order here" % ev)
            return {"ok": False, "message": "No such order"}
        if ev == "started" and o["status"] in ("Pending", "Sent"):
            self.E.set_status(acc, "In progress")
        elif ev == "discontinued" and o["status"] == "In progress":
            self.E.set_status(acc, "Sent")
        # "completed" = the pictures were taken; the order is Resulted only when the report is saved
        self.db.hl7_log("IN", "MWL", acc, "OK", "machine %s: exam %s" % (body.get("machine_ae", ""), ev))
        return {"ok": True}
