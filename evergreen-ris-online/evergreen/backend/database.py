"""SQLite storage.  One file (evergreen.db) holds everything.

records   the screens of the design (patients, doctors, appointments, ...) - one row per item, so branches can sync row by row
orders    every charged test: one row = one OBR number (UNIQUE)
obr_registry  every OBR number ever issued or seen - the guarantee that no two orders share a number
"""
import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS records(coll TEXT, id TEXT, branch TEXT, ord INTEGER, data TEXT, updated REAL, deleted INTEGER DEFAULT 0, PRIMARY KEY(coll,id));
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS obr_registry(obr TEXT PRIMARY KEY, source TEXT, created REAL);
CREATE TABLE IF NOT EXISTS obr_seq(day TEXT PRIMARY KEY, last INTEGER);
CREATE TABLE IF NOT EXISTS services(code TEXT PRIMARY KEY, name TEXT, dept TEXT, price REAL, active INTEGER DEFAULT 1, updated REAL);
CREATE TABLE IF NOT EXISTS charges(id TEXT PRIMARY KEY, number TEXT, patient_id TEXT, patient_name TEXT, patient TEXT, doctor TEXT,
  priority TEXT, subtotal REAL, discount_type TEXT, discount_id TEXT, discount REAL, total REAL, received REAL, status TEXT,
  source TEXT, cashier TEXT, created REAL, updated REAL, branch TEXT);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, obr TEXT UNIQUE NOT NULL, charge_id TEXT, patient_id TEXT,
  patient TEXT, code TEXT, name TEXT, dept TEXT, price REAL, priority TEXT, doctor TEXT, status TEXT, source TEXT, external_ref TEXT,
  hl7_file TEXT, pdf_file TEXT, result TEXT, sent_machine TEXT, sms_state TEXT, created REAL, updated REAL, branch TEXT);
CREATE INDEX IF NOT EXISTS ix_orders_dept ON orders(dept, status);
CREATE INDEX IF NOT EXISTS ix_orders_charge ON orders(charge_id);
CREATE TABLE IF NOT EXISTS hl7_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, direction TEXT, kind TEXT, name TEXT, status TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS sms_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, obr TEXT, name TEXT, phone TEXT, text TEXT, status TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS sync_state(peer TEXT PRIMARY KEY, last_pull REAL, last_push REAL);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, name TEXT, role TEXT, pw_hash TEXT, salt TEXT,
  perms TEXT, location TEXT, active INTEGER DEFAULT 1, must_change INTEGER DEFAULT 0, created REAL, last_login REAL);
CREATE TABLE IF NOT EXISTS packages(code TEXT PRIMARY KEY, name TEXT, description TEXT, price REAL, active INTEGER DEFAULT 1, updated REAL);
CREATE TABLE IF NOT EXISTS package_items(package_code TEXT, service_code TEXT, PRIMARY KEY(package_code, service_code));
CREATE TABLE IF NOT EXISTS charge_lines(id INTEGER PRIMARY KEY AUTOINCREMENT, charge_id TEXT, kind TEXT, code TEXT, name TEXT, price REAL, detail TEXT);
CREATE INDEX IF NOT EXISTS ix_lines_charge ON charge_lines(charge_id);
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, kind TEXT, mime TEXT, data BLOB, created REAL);
CREATE TABLE IF NOT EXISTS supply_items(code TEXT PRIMARY KEY, name TEXT, unit TEXT, category TEXT, reorder REAL DEFAULT 0, cost REAL DEFAULT 0, active INTEGER DEFAULT 1, updated REAL);
CREATE TABLE IF NOT EXISTS supply_stock(loc TEXT, code TEXT, qty REAL DEFAULT 0, PRIMARY KEY(loc, code));
CREATE TABLE IF NOT EXISTS supply_locations(code TEXT PRIMARY KEY, name TEXT, kind TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS supply_requests(id TEXT PRIMARY KEY, loc TEXT, requested_by TEXT, status TEXT, note TEXT, decided_by TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS supply_req_lines(req_id TEXT, code TEXT, qty_req REAL, qty_sent REAL DEFAULT 0, PRIMARY KEY(req_id, code));
CREATE TABLE IF NOT EXISTS supply_moves(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, loc TEXT, code TEXT, qty REAL, kind TEXT, ref TEXT, user TEXT, note TEXT);
CREATE INDEX IF NOT EXISTS ix_moves_loc ON supply_moves(loc, ts);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, channel TEXT, from_id INTEGER, from_name TEXT, text TEXT);
CREATE INDEX IF NOT EXISTS ix_msg_ch ON messages(channel, id);
CREATE TABLE IF NOT EXISTS msg_reads(user_id INTEGER, channel TEXT, last_id INTEGER DEFAULT 0, PRIMARY KEY(user_id, channel));
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, dept TEXT, title TEXT, body TEXT, obr TEXT, patient_name TEXT, charge_id TEXT);
CREATE TABLE IF NOT EXISTS notif_reads(user_id INTEGER, notif_id INTEGER, PRIMARY KEY(user_id, notif_id));
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, charge_id TEXT, created REAL, amount REAL, method TEXT, reference TEXT, cashier TEXT, cashier_id INTEGER, branch_code TEXT, note TEXT);
CREATE INDEX IF NOT EXISTS ix_pay_created ON payments(created);
CREATE INDEX IF NOT EXISTS ix_pay_charge ON payments(charge_id);
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, created REAL, day TEXT, category TEXT, description TEXT, amount REAL, method TEXT, reference TEXT, cashier TEXT, cashier_id INTEGER, branch_code TEXT, voided INTEGER DEFAULT 0, void_by TEXT);
CREATE INDEX IF NOT EXISTS ix_exp_day ON expenses(day);
CREATE TABLE IF NOT EXISTS mail_log(id INTEGER PRIMARY KEY, ts REAL, kind TEXT, target TEXT, ok INTEGER, detail TEXT);
CREATE TABLE IF NOT EXISTS sendouts(id TEXT PRIMARY KEY, batch_no TEXT, from_code TEXT, from_name TEXT, to_code TEXT, to_name TEXT, status TEXT, note TEXT,
  local_path TEXT, created_by TEXT, created REAL, submitted REAL, updated REAL, branch TEXT);
CREATE INDEX IF NOT EXISTS ix_so_from ON sendouts(from_code, created);
CREATE INDEX IF NOT EXISTS ix_so_to ON sendouts(to_code, status);
CREATE TABLE IF NOT EXISTS sendout_items(id TEXT PRIMARY KEY, batch_id TEXT, src_obr TEXT, patient_id TEXT, patient TEXT, code TEXT, name TEXT, grp TEXT,
  priority TEXT, doctor TEXT, status TEXT, dest_obr TEXT, result TEXT, pdf_b64 TEXT, received REAL, resulted REAL, updated REAL);
CREATE INDEX IF NOT EXISTS ix_soi_batch ON sendout_items(batch_id);
CREATE INDEX IF NOT EXISTS ix_soi_src ON sendout_items(src_obr);
CREATE TABLE IF NOT EXISTS service_supplies(service_code TEXT, item_code TEXT, qty REAL, kind TEXT DEFAULT 'reagent', PRIMARY KEY(service_code, item_code));
CREATE TABLE IF NOT EXISTS sessions(sid_hash TEXT PRIMARY KEY, uid INTEGER, branch TEXT, created REAL, expires REAL);
CREATE TABLE IF NOT EXISTS pw_resets(username TEXT PRIMARY KEY, code_hash TEXT, salt TEXT, expires REAL, tries INTEGER DEFAULT 0, via TEXT, created REAL);
"""

MIGRATE = {"orders": {"package_code": "TEXT", "package_name": "TEXT", "package_ref": "TEXT", "net": "REAL", "pregnant": "INTEGER DEFAULT 0", "pre_emp": "INTEGER DEFAULT 0", "lab_group": "TEXT"},
           "services": {"template": "TEXT"},
           "charges": {"cashier_id": "INTEGER", "method": "TEXT", "reference": "TEXT", "guarantor": "TEXT", "hmo": "TEXT", "pre_emp": "INTEGER DEFAULT 0",
                       "pregnant": "INTEGER DEFAULT 0", "branch_code": "TEXT"},
           "users": {"last_seen": "REAL DEFAULT 0", "position": "TEXT", "license": "TEXT", "sig_asset": "TEXT", "phone": "TEXT", "email": "TEXT",
                     "birthday": "TEXT", "branches": "TEXT", "photo": "TEXT"},
           "messages": {"image": "TEXT"},
           "notifications": {"branch": "TEXT"},
           "supply_items": {"pack_unit": "TEXT", "pack_qty": "REAL DEFAULT 0", "is_reagent": "INTEGER DEFAULT 0"}}

# default price list (editable in Settings > Price list)
SEED_SERVICES = [
    ("CBC", "Complete Blood Count", "LAB", 250), ("FBS", "Fasting Blood Sugar", "LAB", 120),
    ("BUN", "Blood Urea Nitrogen", "LAB", 150), ("CREA", "Creatinine", "LAB", 150),
    ("CHOL", "Cholesterol", "LAB", 200), ("HBA1C", "HbA1c", "LAB", 650),
    ("UA", "Urinalysis", "LAB", 80), ("CHEM10", "Chem 10", "LAB", 1200),
    ("CXR-PA", "Chest PA", "XRAY", 400), ("XR-LS", "Lumbosacral AP/Lat", "XRAY", 700),
    ("XR-KNEE", "Knee AP/Lat", "XRAY", 600),
    ("US-WA", "Whole Abdomen Ultrasound", "US", 900), ("US-PEL", "Pelvic Ultrasound", "US", 700),
    ("US-OB", "OB Ultrasound", "US", 800), ("US-THY", "Thyroid Ultrasound", "US", 800),
    ("ECG12", "12-Lead ECG", "ECG", 350), ("ECHO2D", "2D Echo", "ECHO", 2500),
]
DEPT_NAMES = {"LAB": "Laboratory", "XRAY": "X-ray", "US": "Ultrasound", "ECG": "ECG", "ECHO": "2D Echo", "OTHER": "Other"}


class DB:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.con = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=30)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA synchronous=NORMAL")
        self.con.executescript(SCHEMA)
        for table, cols in MIGRATE.items():                      # upgrade an older database without losing data
            have = {r["name"] for r in self.con.execute("PRAGMA table_info(%s)" % table).fetchall()}
            for c, t in cols.items():
                if c not in have:
                    self.con.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, c, t))
        # every payment taken before this version becomes a payment row, so the day report can add up what came in on each day
        self.con.execute("INSERT INTO payments(charge_id,created,amount,method,reference,cashier,cashier_id,branch_code) "
                         "SELECT id, created, MIN(received,total), COALESCE(NULLIF(method,''),'Cash'), reference, cashier, cashier_id, branch_code "
                         "FROM charges WHERE received>0 AND status<>'Cancelled' AND id NOT IN (SELECT charge_id FROM payments)")
        self.con.execute("UPDATE services SET dept='ECHO' WHERE code='ECHO2D' AND dept='ECG'")
        self.con.execute("UPDATE orders SET dept='ECHO' WHERE code='ECHO2D' AND dept='ECG'")
        self._seed()
        if not self.one("SELECT 1 FROM services LIMIT 1"):
            now = time.time()
            for c, n, d, p in SEED_SERVICES:
                self.run("INSERT OR IGNORE INTO services(code,name,dept,price,active,updated) VALUES(?,?,?,?,1,?)", (c, n, d, p, now))

    def _seed(self):
        now = time.time()
        self.run("INSERT OR IGNORE INTO supply_locations VALUES('ADMIN','Admin Supply','admin',1)")
        for c, n in (("LAB", "Laboratory"), ("XRAY", "X-ray"), ("US", "Ultrasound"), ("ECG", "ECG"), ("ECHO", "2D Echo"), ("FRONT", "Front Desk / Cashier")):
            self.run("INSERT OR IGNORE INTO supply_locations VALUES(?,?,'department',1)", (c, n))
        if not self.one("SELECT 1 FROM packages LIMIT 1"):
            self.run("INSERT INTO packages(code,name,description,price,active,updated) VALUES('PKG-BASIC','Basic Check-up','CBC, urinalysis, blood sugar, chest X-ray, ECG',1200,1,?)", (now,))
            for sc in ("CBC", "UA", "FBS", "CXR-PA", "ECG12"):
                self.run("INSERT OR IGNORE INTO package_items VALUES('PKG-BASIC',?)", (sc,))
        self.run("UPDATE orders SET net=price WHERE net IS NULL")

    # ---- basic helpers
    def run(self, sql, args=()):
        with self.lock:
            return self.con.execute(sql, args)

    def all(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        with self.lock:
            r = self.con.execute(sql, args).fetchone()
            return dict(r) if r else None

    def tx(self):
        return _Tx(self)

    # ---- browser storage (the design saves arrays like patients/doctors under "eg-*" keys)
    @staticmethod
    def _split(value):
        """list -> {'': list};  dict of lists (inventory) -> {'#items': list, '#tx': list};  anything else -> None (stored whole)."""
        if isinstance(value, list) and all(isinstance(x, dict) for x in value):
            return {"": value}
        if isinstance(value, dict) and value and all(isinstance(v, list) and all(isinstance(x, dict) for x in v) for v in value.values()):
            return {"#" + k: v for k, v in value.items()}
        return None

    @staticmethod
    def _rid(item, i):
        for k in ("id", "bc"):
            if item.get(k) not in (None, ""):
                return str(item[k])
        return "~%d" % i

    def bump(self, client=""):
        t = time.time()
        self.run("INSERT INTO kv VALUES('_rev',?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated", ("%.6f:%s" % (t, client), t))

    def kv_patch(self, key, sub, upsert, delete, branch="01", client=""):
        """Apply row changes (by id) to one stored list - safe when two computers edit different rows at once."""
        coll = key + ("#" + sub if sub else "")
        now = time.time()
        with self.lock:
            self.run("BEGIN")
            try:
                nxt = (self.one("SELECT COALESCE(MAX(ord),-1)+1 AS n FROM records WHERE coll=?", (coll,)) or {"n": 0})["n"]
                for it in upsert:
                    rid = self._rid(it, nxt)
                    data = json.dumps(it, separators=(",", ":"), ensure_ascii=False)
                    old = self.one("SELECT data,deleted FROM records WHERE coll=? AND id=?", (coll, rid))
                    if old is None:
                        self.run("INSERT INTO records VALUES(?,?,?,?,?,?,0)", (coll, rid, branch, nxt, data, now))
                        nxt += 1
                    elif old["data"] != data or old["deleted"]:
                        self.run("UPDATE records SET data=?, deleted=0, updated=? WHERE coll=? AND id=?", (data, now, coll, rid))
                for rid in delete:
                    self.run("UPDATE records SET deleted=1, updated=? WHERE coll=? AND id=?", (now, coll, str(rid)))
                self.run("DELETE FROM kv WHERE key=?", (coll + "#empty",))
                if sub:
                    shp = self.one("SELECT value FROM kv WHERE key=?", (key + "#shape",))
                    names = json.loads(shp["value"]) if shp else []
                    if "#" + sub not in names:
                        self.run("INSERT OR REPLACE INTO kv VALUES(?,?,?)", (key + "#shape", json.dumps(names + ["#" + sub]), now))
                self.run("COMMIT")
            except Exception:
                self.run("ROLLBACK")
                raise
        self.bump(client)
        return True

    def kv_set(self, key, text, branch="01", client=""):
        try:
            value = json.loads(text)
        except ValueError:
            return False
        parts = self._split(value)
        now = time.time()
        with self.lock:
            self.run("BEGIN")
            try:
                if parts is None:
                    self.run("INSERT INTO kv VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated", (key, text, now))
                else:
                    self.run("DELETE FROM kv WHERE key=?", (key,))
                    for suffix, items in parts.items():
                        coll = key + suffix
                        seen = set()
                        old = {r["id"]: r for r in self.all("SELECT id,data,deleted,ord FROM records WHERE coll=?", (coll,))}
                        for i, it in enumerate(items):
                            rid = self._rid(it, i)
                            seen.add(rid)
                            data = json.dumps(it, separators=(",", ":"), ensure_ascii=False)
                            o = old.get(rid)
                            if o is None:
                                self.run("INSERT INTO records VALUES(?,?,?,?,?,?,0)", (coll, rid, branch, i, data, now))
                            elif o["data"] != data or o["deleted"] or o["ord"] != i:
                                changed = o["data"] != data or o["deleted"]
                                self.run("UPDATE records SET data=?, ord=?, deleted=0, updated=COALESCE(?, updated) WHERE coll=? AND id=?",
                                         (data, i, now if changed else None, coll, rid))
                        for rid, o in old.items():
                            if rid not in seen and not o["deleted"]:
                                self.run("UPDATE records SET deleted=1, updated=? WHERE coll=? AND id=?", (now, coll, rid))
                        if not items:
                            self.run("INSERT OR IGNORE INTO kv VALUES(?,?,?)", (coll + "#empty", "1", now))
                    if isinstance(value, dict):                       # remember which sub-collections a dict had
                        self.run("INSERT OR REPLACE INTO kv VALUES(?,?,?)", (key + "#shape", json.dumps(list(parts)), now))
                self.run("COMMIT")
            except Exception:
                self.run("ROLLBACK")
                raise
        self.bump(client)
        return True

    def kv_all(self):
        """{key: json text} - same shape the browser had in localStorage."""
        out = {}
        for r in self.all("SELECT key,value FROM kv WHERE key NOT LIKE '%#%'"):
            out[r["key"]] = r["value"]
        colls = {}
        for r in self.all("SELECT coll,data FROM records WHERE deleted=0 ORDER BY coll, ord"):
            colls.setdefault(r["coll"], []).append(json.loads(r["data"]))
        shapes = {r["key"][:-6]: json.loads(r["value"]) for r in self.all("SELECT key,value FROM kv WHERE key LIKE '%#shape'")}
        for coll, items in colls.items():
            if "#" in coll:
                base, sub = coll.split("#", 1)
                out.setdefault(base, {})
                if isinstance(out[base], dict):
                    out[base][sub] = items
            else:
                out[coll] = items
        for base, subs in shapes.items():              # dict-of-lists whose lists are empty
            d = out.get(base) if isinstance(out.get(base), dict) else {}
            for s in subs:
                d.setdefault(s[1:], [])
            out[base] = d
        for r in self.all("SELECT key FROM kv WHERE key LIKE '%#empty'"):
            base = r["key"][:-6]
            if "#" not in base and base not in out:
                out[base] = []
        return {k: (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) for k, v in out.items()}

    def kv_delete(self, key):
        self.run("DELETE FROM kv WHERE key=? OR key LIKE ?", (key, key + "#%"))
        self.run("UPDATE records SET deleted=1, updated=? WHERE coll=? OR coll LIKE ?", (time.time(), key, key + "#%"))

    # ---- logs
    def hl7_log(self, direction, kind, name, status, detail=""):
        self.run("INSERT INTO hl7_log(ts,direction,kind,name,status,detail) VALUES(?,?,?,?,?,?)",
                 (time.time(), direction, kind, name, status, str(detail)[:500]))

    def sms_log(self, obr, name, phone, text, status, detail=""):
        self.run("INSERT INTO sms_log(ts,obr,name,phone,text,status,detail) VALUES(?,?,?,?,?,?,?)",
                 (time.time(), obr, name, phone, text, status, str(detail)[:300]))


class _Tx:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.lock.acquire()
        self.db.con.execute("BEGIN IMMEDIATE")
        return self.db

    def __exit__(self, et, ev, tb):
        try:
            self.db.con.execute("ROLLBACK" if et else "COMMIT")
        finally:
            self.db.lock.release()
        return False
