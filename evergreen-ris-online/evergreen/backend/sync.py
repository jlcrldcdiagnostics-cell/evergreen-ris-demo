"""Branch sync - ready for the day more branches are connected (Tailscale / VPN / LAN).

  role standalone   nothing leaves this PC (default)
  role branch       this PC pushes its changes to the central PC and pulls the others
  role central      this PC accepts branches (it also works as a normal branch)

Rows travel as JSON over HTTP with a shared token. Last change wins per row. Orders are keyed by OBR number;
OBR numbers start with the branch id, so two branches never create the same number. If an OBR from another branch
is already used here for a different order, it is NOT overwritten - it is logged as CONFLICT.
"""
import json
import threading
import time
import urllib.error
import urllib.request

TABLES = {
    "records": ("coll,id", "coll,id,branch,ord,data,updated,deleted"),
    "orders": ("obr", "obr,charge_id,patient_id,patient,code,name,dept,price,priority,doctor,status,source,external_ref,hl7_file,pdf_file,result,sent_machine,sms_state,created,updated,branch"),
    "charges": ("id", "id,number,patient_id,patient_name,patient,doctor,priority,subtotal,discount_type,discount_id,discount,total,received,status,source,cashier,created,updated,branch"),
    "services": ("code", "code,name,dept,price,active,updated"),
    "sendouts": ("id", "id,batch_no,from_code,from_name,to_code,to_name,status,note,local_path,created_by,created,submitted,updated,branch"),
    "sendout_items": ("id", "id,batch_id,src_obr,patient_id,patient,code,name,grp,priority,doctor,status,dest_obr,result,pdf_b64,received,resulted,updated"),
}


def export_changes(db, since):
    out = {}
    for t, (_, cols) in TABLES.items():
        out[t] = db.all("SELECT %s FROM %s WHERE updated>?" % (cols, t), (since,))
    return {"now": time.time(), "rows": out}


def apply_changes(db, payload, log=None):
    n = {"applied": 0, "conflict": 0}
    for t, rows in payload.get("rows", {}).items():
        if t not in TABLES:
            continue
        keys, cols = TABLES[t]
        kl, cl = keys.split(","), cols.split(",")
        for r in rows:
            where = " AND ".join(k + "=?" for k in kl)
            cur = db.one("SELECT updated%s FROM %s WHERE %s" % (",patient_id,code" if t == "orders" else "", t, where), [r[k] for k in kl])
            if cur and t == "orders" and (cur["patient_id"], cur["code"]) != (r["patient_id"], r["code"]):
                n["conflict"] += 1
                if log:
                    log("SYNC", r["obr"], "CONFLICT", "OBR already used here for another order")
                continue
            if cur and (cur["updated"] or 0) >= (r["updated"] or 0):
                continue
            vals = [r.get(c) for c in cl]
            db.run("INSERT OR REPLACE INTO %s(%s) VALUES(%s)" % (t, cols, ",".join("?" * len(cl))), vals)
            if t == "orders":
                db.run("INSERT OR IGNORE INTO obr_registry VALUES(?,?,?)", (r["obr"], "SYNC", time.time()))
            n["applied"] += 1
    if n["applied"]:
        db.run("INSERT INTO kv VALUES('_rev',?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
               (str(time.time()), time.time()))
    return n


def _call(url, token, path, body=None, timeout=20):
    req = urllib.request.Request(url.rstrip("/") + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-Token": token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


class SyncWorker(threading.Thread):
    def __init__(self, db, cfg):
        super().__init__(daemon=True)
        self.db, self.cfg = db, cfg
        self.status = {"last": 0, "ok": None, "message": "Not started", "applied": 0}
        self.wake = threading.Event()
        self.stop_flag = False

    def peers(self):
        b = self.cfg.get("branch", {})
        urls = [b["central_url"]] if b.get("central_url") else []
        return [(u, b.get("token", "")) for u in urls]

    def run(self):
        while not self.stop_flag:
            self.wake.wait(max(30, float(self.cfg.get("branch.sync_minutes", 2)) * 60))
            self.wake.clear()
            if self.cfg.get("branch.sync_enabled") and self.cfg.get("branch.role") != "standalone":
                self.sync_now()

    def sync_now(self):
        applied = 0
        try:
            for url, token in self.peers():
                st = self.db.one("SELECT * FROM sync_state WHERE peer=?", (url,)) or {"last_pull": 0, "last_push": 0}
                pulled = _call(url, token, "/api/sync/changes?since=%s&branch=%s" % (st["last_pull"], self.cfg.get("branch.id")))
                applied += apply_changes(self.db, pulled, lambda *a: self.db.hl7_log("-", *a))["applied"]
                mine = export_changes(self.db, st["last_push"])
                res = _call(url, token, "/api/sync/apply", mine)
                self.db.run("INSERT OR REPLACE INTO sync_state VALUES(?,?,?)", (url, pulled["now"], mine["now"]))
                applied += res.get("applied", 0)
            self.status = {"last": time.time(), "ok": True, "applied": applied,
                           "message": "Synced. %d change(s) exchanged." % applied if self.peers() else "No central address set."}
        except (urllib.error.URLError, OSError, ValueError) as e:
            self.status = {"last": time.time(), "ok": False, "applied": applied, "message": "Could not sync: %s" % e}
        return self.status
