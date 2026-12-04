"""Supply inventory.  ADMIN supply holds all the stock.  Departments and branches REQUEST, the admin SENDS (stock moves from the
admin supply to that place), and the place records every USE (stock goes down).  The admin sees every place's stock."""
import time
from datetime import datetime

from . import branches as BR

KINDS = ("sample", "reagent")      # sample = collection supplies (cotton, alcohol, syringe) / reagent = what the machine uses up


def _yes(v):
    return str(v if v is not None else "").strip().lower() in ("1", "y", "yes", "true", "reagent", "x", "oo")


def _num(v, default=0.0):
    try:
        return float(str(v).replace(",", "").strip()) if str(v).strip() != "" else default
    except ValueError:
        raise ValueError("'%s' is not a number" % v)


# header names understood by the import (lower case); the exported file uses the first name of each
HEAD = {"code": ("code", "item code", "barcode", "code / barcode"), "name": ("item", "item name", "name", "description"), "category": ("category", "group", "type"),
        "reagent": ("reagent", "is reagent", "reagent?", "reagent (yes/no)"), "unit": ("unit", "unit (smallest)", "uom"),
        "pack_qty": ("pieces per box", "pieces in one box", "pack qty", "box qty", "pcs per box"), "pack_unit": ("box name", "pack name", "pack unit", "pack"),
        "reorder": ("warn at", "reorder", "reorder level", "warn when stock is at or below", "min"), "cost": ("cost", "cost per unit", "unit cost", "price"),
        "stock": ("admin stock", "admin stock (pieces)", "stock", "quantity", "qty", "on hand", "counted quantity")}


class Supply:
    def __init__(self, db, cfg=None):
        self.db, self.cfg = db, cfg

    # ---- catalogue
    def item_save(self, d):
        """Stock is always counted in the smallest unit (pieces).  An item can ALSO be bought by the box: pack_unit 'box', pack_qty = pieces in one box."""
        code = str(d.get("code", "")).strip().upper().replace(" ", "")
        if not code or not str(d.get("name", "")).strip():
            raise ValueError("Item code (barcode) and name are required.")
        pq = float(d.get("pack_qty") or 0)
        if pq < 0:
            raise ValueError("Pieces per box cannot be negative.")
        pu = (str(d.get("pack_unit") or "box").strip() or "box") if pq > 0 else ""
        rg = 1 if _yes(d.get("reagent", d.get("is_reagent"))) else 0
        self.db.run("INSERT INTO supply_items(code,name,unit,category,reorder,cost,active,updated,pack_unit,pack_qty,is_reagent) VALUES(?,?,?,?,?,?,1,?,?,?,?) ON CONFLICT(code) DO UPDATE SET "
                    "name=excluded.name,unit=excluded.unit,category=excluded.category,reorder=excluded.reorder,cost=excluded.cost,active=1,updated=excluded.updated,"
                    "pack_unit=excluded.pack_unit,pack_qty=excluded.pack_qty,is_reagent=excluded.is_reagent",
                    (code, d["name"].strip(), d.get("unit") or "pc", d.get("category", ""), float(d.get("reorder") or 0), float(d.get("cost") or 0), time.time(), pu, pq, rg))
        return code

    def base(self, code, qty, unit="pc"):
        """a quantity typed as boxes or pieces -> pieces"""
        qty = float(qty or 0)
        if str(unit or "").lower() in ("box", "pack"):
            it = self.db.one("SELECT pack_qty FROM supply_items WHERE code=?", (code,))
            if not it or not (it["pack_qty"] or 0) > 0:
                raise ValueError("%s has no pieces-per-box set. Edit the item first." % code)
            return qty * it["pack_qty"]
        return qty

    def item_delete(self, code):
        self.db.run("UPDATE supply_items SET active=0, updated=? WHERE code=?", (time.time(), code))

    def locations(self):
        return self.db.all("SELECT code,name,kind,active FROM supply_locations WHERE active=1 ORDER BY kind<>'admin', kind, name")

    def location_save(self, d):
        code = str(d.get("code", "")).strip().upper().replace(" ", "")
        if not code or not str(d.get("name", "")).strip():
            raise ValueError("Location code and name are required.")
        if code == "ADMIN":
            raise ValueError("ADMIN is the main supply and cannot be changed.")
        kind = d.get("kind") if d.get("kind") in ("department", "branch") else "department"
        self.db.run("INSERT INTO supply_locations VALUES(?,?,?,1) ON CONFLICT(code) DO UPDATE SET name=excluded.name, kind=excluded.kind, active=1", (code, d["name"].strip(), kind))
        return code

    def location_delete(self, code):
        if code == "ADMIN":
            raise ValueError("The admin supply cannot be removed.")
        if self.db.one("SELECT 1 FROM supply_stock WHERE loc=? AND qty>0", (code,)):
            raise ValueError("This place still has stock. Use or return it first.")
        self.db.run("UPDATE supply_locations SET active=0 WHERE code=?", (code,))

    # ---- stock
    def qty(self, loc, code):
        r = self.db.one("SELECT qty FROM supply_stock WHERE loc=? AND code=?", (loc, code))
        return r["qty"] if r else 0.0

    def _add(self, loc, code, delta, kind, user, ref="", note=""):
        if not self.db.one("SELECT 1 FROM supply_items WHERE code=? AND active=1", (code,)):
            raise ValueError("Unknown supply item " + code)
        if not self.db.one("SELECT 1 FROM supply_locations WHERE code=? AND active=1", (loc,)):
            raise ValueError("Unknown place " + loc)
        new = self.qty(loc, code) + delta
        if new < -1e-9:
            raise ValueError("Not enough stock of %s at %s (have %g)." % (code, loc, self.qty(loc, code)))
        self.db.run("INSERT INTO supply_stock VALUES(?,?,?) ON CONFLICT(loc,code) DO UPDATE SET qty=excluded.qty", (loc, code, round(new, 4)))
        self.db.run("INSERT INTO supply_moves(ts,loc,code,qty,kind,ref,user,note) VALUES(?,?,?,?,?,?,?,?)", (time.time(), loc, code, delta, kind, ref, user, note))

    def stock_in(self, code, qty, user, note=""):
        qty = float(qty)
        if qty <= 0:
            raise ValueError("Enter a quantity above zero.")
        self._add("ADMIN", code, qty, "in", user, "", note)

    def adjust(self, loc, code, new_qty, user, note=""):
        new_qty = float(new_qty)
        if new_qty < 0:
            raise ValueError("Quantity cannot be negative.")
        self._add(loc, code, new_qty - self.qty(loc, code), "adjust", user, "", note)

    def use(self, loc, code, qty, user, ref="", note=""):
        qty = float(qty)
        if qty <= 0:
            raise ValueError("Enter a quantity above zero.")
        if not loc:
            raise ValueError("Your account has no supply place yet. Ask the admin to set it.")
        self._add(loc, code, -qty, "use", user, ref, note)

    def overview(self, loc=None):
        """Every item with its quantity per place (loc=None: admin view) or only at one place."""
        items = self.db.all("SELECT code,name,unit,category,reorder,cost,pack_unit,pack_qty,COALESCE(is_reagent,0) reagent FROM supply_items WHERE active=1 ORDER BY name")
        locs = [l["code"] for l in self.locations()]
        stock = {}
        for r in self.db.all("SELECT loc,code,qty FROM supply_stock"):
            stock.setdefault(r["code"], {})[r["loc"]] = r["qty"]
        out = []
        for it in items:
            q = stock.get(it["code"], {})
            it["reagent"] = bool(it["reagent"])
            it["by_loc"] = {l: q.get(l, 0) for l in locs}
            it["total"] = round(sum(it["by_loc"].values()), 4)
            it["qty"] = round(q.get(loc or "ADMIN", 0), 4)
            it["status"] = "Out of Stock" if it["qty"] <= 0 else ("Low" if it["reorder"] and it["qty"] <= it["reorder"] else "In Stock")
            out.append(it)
        return {"items": out, "locations": self.locations()}

    # ---- Excel / CSV: export the stock, import a stock list
    def export_rows(self, admin, loc, kind="all"):
        """kind: all / reagent / other.  Admin gets one column per place and a total; a department gets only its own stock."""
        ov = self.overview(None if admin else loc)
        items = [i for i in ov["items"] if kind == "all" or (kind == "reagent") == i["reagent"]]
        places = [l for l in ov["locations"] if l["code"] != "ADMIN"] if admin else []
        head = ["Code", "Item", "Category", "Reagent (Yes/No)", "Unit (smallest)", "Pieces per box", "Box name", "Warn at", "Cost per unit",
                "Admin stock (pieces)" if admin else "My stock (pieces)"] + [p["name"] + " (pieces)" for p in places] + (["Total (pieces)"] if admin else []) + (["Status"])
        rows = [head]
        for i in items:
            rows.append([i["code"], i["name"], i["category"] or "", "Yes" if i["reagent"] else "No", i["unit"] or "pc", i["pack_qty"] or "", i["pack_unit"] or "", i["reorder"] or 0, i["cost"] or 0,
                         i["qty"]] + [i["by_loc"].get(p["code"], 0) for p in places] + ([i["total"]] if admin else []) + [i["status"]])
        return rows

    def import_rows(self, rows, user, set_stock=True):
        """Rows of a stock list.  New codes are added, known codes are updated (only the columns that are in the file).
        'Admin stock' (pieces) sets the counted quantity of the admin supply when set_stock is on.  Returns what happened."""
        hi = next((i for i, r in enumerate(rows[:30]) if any(str(c).strip().lower() in HEAD["code"] for c in r)), None)
        if hi is None:
            raise ValueError("No header row found. The first row needs a 'Code' column (use the file from Export stock as the template).")
        col = {}
        for ci, c in enumerate(rows[hi]):
            nm = str(c).strip().lower()
            for key, names in HEAD.items():
                if nm in names and key not in col:
                    col[key] = ci
        if "name" not in col:
            raise ValueError("The file needs an 'Item' column with the item name.")
        res = {"added": 0, "updated": 0, "stock_set": 0, "skipped": 0, "errors": []}
        get = lambda r, k: (r[col[k]] if k in col and col[k] < len(r) else None)         # noqa: E731
        for n, r in enumerate(rows[hi + 1:], start=hi + 2):
            code = str(get(r, "code") or "").strip().upper().replace(" ", "")
            if not code:
                if any(str(c).strip() for c in r):
                    res["skipped"] += 1
                continue
            try:
                old = self.db.one("SELECT * FROM supply_items WHERE code=?", (code,))
                d = {"code": code, "name": (str(get(r, "name") or "").strip() or (old or {}).get("name", "")),
                     "unit": (str(get(r, "unit") or "").strip() or (old or {}).get("unit") or "pc"),
                     "category": str(get(r, "category")).strip() if get(r, "category") is not None else ((old or {}).get("category") or ""),
                     "reorder": _num(get(r, "reorder"), (old or {}).get("reorder") or 0) if str(get(r, "reorder") or "").strip() != "" else ((old or {}).get("reorder") or 0),
                     "cost": _num(get(r, "cost"), (old or {}).get("cost") or 0) if str(get(r, "cost") or "").strip() != "" else ((old or {}).get("cost") or 0),
                     "pack_qty": _num(get(r, "pack_qty"), (old or {}).get("pack_qty") or 0) if str(get(r, "pack_qty") or "").strip() != "" else ((old or {}).get("pack_qty") or 0),
                     "pack_unit": (str(get(r, "pack_unit") or "").strip() or (old or {}).get("pack_unit") or "box"),
                     "reagent": _yes(get(r, "reagent")) if "reagent" in col and str(get(r, "reagent") or "").strip() != "" else bool((old or {}).get("is_reagent"))}
                if not d["name"]:
                    raise ValueError("no item name")
                self.item_save(d)
                res["updated" if old and old.get("active") else "added"] += 1
                q = get(r, "stock")
                if set_stock and "stock" in col and str(q if q is not None else "").strip() != "":
                    qty = _num(q)
                    if qty < 0:
                        raise ValueError("stock cannot be negative")
                    if abs(self.qty("ADMIN", code) - qty) > 1e-9:
                        self.adjust("ADMIN", code, qty, user, "Imported from Excel")
                        res["stock_set"] += 1
            except ValueError as e:
                res["errors"].append("Row %d (%s): %s" % (n, code, e))
        return res

    # ---- requests
    def request_create(self, loc, user, lines, note=""):
        lines = [(str(l["code"]), float(l["qty"])) for l in lines if l.get("code") and float(l.get("qty") or 0) > 0]
        if not lines:
            raise ValueError("Add at least one item with a quantity.")
        if not loc or loc == "ADMIN":
            raise ValueError("Requests are made by a department or branch, not by the admin supply.")
        for c, _ in lines:
            if not self.db.one("SELECT 1 FROM supply_items WHERE code=? AND active=1", (c,)):
                raise ValueError("Unknown supply item " + c)
        n = self.db.one("SELECT COUNT(*) n FROM supply_requests WHERE id LIKE ?", ("REQ-" + datetime.now().strftime("%y%m%d") + "%",))["n"] + 1
        rid = "REQ-%s-%03d" % (datetime.now().strftime("%y%m%d"), n)
        now = time.time()
        self.db.run("INSERT INTO supply_requests(id,loc,requested_by,status,note,decided_by,created,updated) VALUES(?,?,?,?,?,?,?,?)", (rid, loc, user, "Pending", note, "", now, now))
        for c, q in lines:
            self.db.run("INSERT OR REPLACE INTO supply_req_lines(req_id,code,qty_req,qty_sent) VALUES(?,?,?,0)", (rid, c, q))
        return rid

    def requests(self, loc=None, status=""):
        sql, a = "SELECT * FROM supply_requests WHERE 1=1", []
        if loc:
            sql += " AND loc=?"
            a.append(loc)
        if status:
            sql += " AND status=?"
            a.append(status)
        rows = self.db.all(sql + " ORDER BY created DESC LIMIT 200", a)
        for r in rows:
            r["lines"] = self.db.all("SELECT l.code, i.name, i.unit, i.pack_unit, i.pack_qty, l.qty_req, l.qty_sent FROM supply_req_lines l LEFT JOIN supply_items i ON i.code=l.code WHERE l.req_id=?", (r["id"],))
        return rows

    def request_send(self, rid, sent, admin):
        """sent: {code: qty}. Moves stock admin supply -> the requesting place."""
        r = self.db.one("SELECT * FROM supply_requests WHERE id=?", (rid,))
        if not r or r["status"] != "Pending":
            raise ValueError("Only a pending request can be sent.")
        total = 0
        with self.db.lock:
            for l in self.db.all("SELECT code,qty_req FROM supply_req_lines WHERE req_id=?", (rid,)):
                q = float(sent.get(l["code"], l["qty_req"]) or 0)
                if q < 0:
                    raise ValueError("Quantity cannot be negative.")
                if q > self.qty("ADMIN", l["code"]) + 1e-9:
                    raise ValueError("Admin supply has only %g of %s." % (self.qty("ADMIN", l["code"]), l["code"]))
            for l in self.db.all("SELECT code,qty_req FROM supply_req_lines WHERE req_id=?", (rid,)):
                q = float(sent.get(l["code"], l["qty_req"]) or 0)
                if q > 0:
                    self._add("ADMIN", l["code"], -q, "send", admin, rid, "to " + r["loc"])
                    self._add(r["loc"], l["code"], q, "receive", admin, rid, "from admin supply")
                    total += q
                self.db.run("UPDATE supply_req_lines SET qty_sent=? WHERE req_id=? AND code=?", (q, rid, l["code"]))
        if total <= 0:
            raise ValueError("Nothing was sent. Reject the request instead.")
        self.db.run("UPDATE supply_requests SET status='Sent', decided_by=?, updated=? WHERE id=?", (admin, time.time(), rid))

    def request_reject(self, rid, admin, note=""):
        r = self.db.one("SELECT status FROM supply_requests WHERE id=?", (rid,))
        if not r or r["status"] != "Pending":
            raise ValueError("Only a pending request can be rejected.")
        self.db.run("UPDATE supply_requests SET status='Rejected', decided_by=?, note=COALESCE(note,'')||?, updated=? WHERE id=?", (admin, (" | " + note) if note else "", time.time(), rid))

    def request_receive(self, rid, loc):
        r = self.db.one("SELECT loc,status FROM supply_requests WHERE id=?", (rid,))
        if not r or r["status"] != "Sent" or (loc and r["loc"] != loc):
            raise ValueError("This request cannot be marked received.")
        self.db.run("UPDATE supply_requests SET status='Received', updated=? WHERE id=?", (time.time(), rid))

    def moves(self, loc=None, limit=200):
        sql, a = "SELECT m.*, i.name FROM supply_moves m LEFT JOIN supply_items i ON i.code=m.code", []
        if loc:
            sql += " WHERE m.loc=?"
            a.append(loc)
        return self.db.all(sql + " ORDER BY m.id DESC LIMIT ?", a + [limit])

    # ---- what each test uses up (Settings > Tests > Supplies used)
    def recipe_get(self, service):
        return self.db.all("SELECT s.item_code code, i.name, i.unit, i.pack_unit, i.pack_qty, s.qty, s.kind FROM service_supplies s "
                           "LEFT JOIN supply_items i ON i.code=s.item_code WHERE s.service_code=? ORDER BY s.kind DESC, i.name", (service,))

    def recipe_set(self, service, lines):
        clean = {}
        for l in lines or []:
            code, q = str(l.get("code", "")).strip().upper(), float(l.get("qty") or 0)
            if not code or q <= 0:
                continue
            if not self.db.one("SELECT 1 FROM supply_items WHERE code=? AND active=1", (code,)):
                raise ValueError("Unknown supply item " + code)
            clean[code] = (q, l.get("kind") if l.get("kind") in KINDS else "reagent")
        with self.db.lock:
            self.db.run("DELETE FROM service_supplies WHERE service_code=?", (service,))
            for code, (q, k) in clean.items():
                self.db.run("INSERT INTO service_supplies VALUES(?,?,?,?)", (service, code, q, k))
        return len(clean)

    def auto_place(self, user):
        """The supply place of a person who has none set: the department they work in (at their branch when that branch has its own place)."""
        depts = [p[5:] for p in (user.get("perms") or []) if str(p).startswith("dept:")]
        code = ((user.get("branch") or {}).get("code") or "") if self.cfg is not None else ""
        for d in depts:
            for c in ([code + "-" + d] if code else []) + [d]:
                if self.db.one("SELECT 1 FROM supply_locations WHERE code=? AND active=1", (c,)):
                    return c
        return ""

    def _loc_for(self, o):
        dept, code = o.get("dept") or "", ""
        if self.cfg is not None:
            b = BR.by_id(self.cfg, o.get("branch"))
            code = b["code"] if b else ""
        for c in ([code + "-" + dept] if code else []) + [dept]:
            if self.db.one("SELECT 1 FROM supply_locations WHERE code=? AND active=1", (c,)):
                return c
        return ""

    def _flag(self, key, value=None):
        if value is None:
            r = self.db.one("SELECT value FROM kv WHERE key=?", (key,))
            return r["value"] if r else ""
        self.db.run("INSERT INTO kv VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated", (key, value, time.time()))

    def _take(self, loc, code, qty, kind, ref, note):
        """Use up stock.  Never blocks the charge: when the shelf has less than needed it takes what is there and says so in the history."""
        have = self.qty(loc, code)
        take = min(have, qty)
        if take > 0:
            self.db.run("INSERT INTO supply_stock VALUES(?,?,?) ON CONFLICT(loc,code) DO UPDATE SET qty=excluded.qty", (loc, code, round(have - take, 4)))
        if qty - take > 1e-9:
            note += " (SHORT by %g: not enough stock)" % (qty - take)
        self.db.run("INSERT INTO supply_moves(ts,loc,code,qty,kind,ref,user,note) VALUES(?,?,?,?,?,?,?,?)", (time.time(), loc, code, -take, kind, ref, "auto", note))

    def auto_use(self, o, kinds=None):
        """A test was charged: take its supplies out of the stock of the department that runs it.  Done once per order and kind."""
        rows = self.db.all("SELECT s.item_code, s.qty, s.kind FROM service_supplies s JOIN supply_items i ON i.code=s.item_code AND i.active=1 WHERE s.service_code=?", (o.get("code"),))
        loc = self._loc_for(o) if rows else ""
        if not rows or not loc:
            return 0
        kinds = kinds or (("reagent",) if o.get("source") == "SENDOUT" else KINDS)       # a test sent here by another branch: only the reagent is ours
        n = 0
        with self.db.lock:
            for kind in kinds:
                key = "_sup:%s:%s" % (o["obr"], kind)
                if self._flag(key) == "used":
                    continue
                part = [r for r in rows if r["kind"] == kind]
                for r in part:
                    self._take(loc, r["item_code"], r["qty"], "auto_" + kind, o["obr"], o.get("name", ""))
                if part:
                    self._flag(key, "used")
                    n += len(part)
        return n

    def undo(self, o, kinds=KINDS):
        """Put the supplies of this order back (order cancelled / the test went to another branch)."""
        n = 0
        with self.db.lock:
            for kind in kinds:
                key = "_sup:%s:%s" % (o["obr"], kind)
                if self._flag(key) != "used":
                    continue
                for m in self.db.all("SELECT loc,code,qty FROM supply_moves WHERE ref=? AND kind=?", (o["obr"], "auto_" + kind)):
                    if m["qty"] < 0:
                        cur = self.qty(m["loc"], m["code"])
                        self.db.run("INSERT INTO supply_stock VALUES(?,?,?) ON CONFLICT(loc,code) DO UPDATE SET qty=excluded.qty", (m["loc"], m["code"], round(cur - m["qty"], 4)))
                        self.db.run("INSERT INTO supply_moves(ts,loc,code,qty,kind,ref,user,note) VALUES(?,?,?,?,?,?,?,?)",
                                    (time.time(), m["loc"], m["code"], -m["qty"], "ret_" + kind, o["obr"], "auto", o.get("name", "")))
                        n += 1
                self._flag(key, "returned")
        return n

    def on_event(self, ev, o):
        if ev == "order":
            self.auto_use(o)
        elif ev == "cancel":
            self.undo(o)
        elif ev == "sendout":                    # the test goes to another branch: its reagent is not used here
            self.undo(o, ("reagent",))
        elif ev == "sendout_cancel":
            self.auto_use(o, ("reagent",))
