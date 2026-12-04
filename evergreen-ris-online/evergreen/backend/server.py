"""The web server: serves the design (ui/) and a JSON API for it. Only the Python standard library.
Everybody signs in with their own account. The admin chooses, per person, which sections they may open;
the server enforces it (a hidden menu is not the only protection)."""
import base64
import hmac
import json
import mimetypes
import os
import re
import secrets
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import branches as BR, hl7_standard as S, sms as SMS, sync as SYNC
from .chat import Chat
from .config import BUILD, DESIGN_DIR, IMAGING, UI_DIR, VERSION
from .engine import DN
from .machines import dicom
from .sendout import SendOut
from .supply import Supply
from . import xlsx_io
from .users import FIXED_PAGES, Users

SAMPLE_STD = ("MSH|^~\\&|CASHIER|{b}|EVERGREEN|{b}|{ts}||ORM^O01|T{ts}|P|2.3\rPID|1||{pid}||TEST^STANDARD^A||19800101|F|||||09170000001\r"
              "ORC|NW|{n1}\rOBR|1|{n1}|LAB|CBC^COMPLETE BLOOD COUNT\rOBR|2|{n2}|CR|CXRPA^CHEST PA||||||||||||||||||CR\r")
SAMPLE_FOREIGN = ("MSH|^~\\&|WEBCIMS|BRANCH2|EVERGREEN|{b}|{ts}||ORM^O01|W{ts}|P|2.3\nPID|1|W{ts}|W{ts}||DELA CRUZ, MARIA S||11/05/1990|F|||||+63 917 555 1212\n"
                  "ORC|NW|{n1}\nOBR|1|{n1}||FBS^FASTING BLOOD SUGAR\nOBR|2|{n2}||ECG12^12 LEAD ECG\n")
CLOUD = bool(os.environ.get("EVERGREEN_CLOUD"))
DEMO_INFO = {"accounts": [{"username": "admin", "password": os.environ.get("DEMO_ADMIN_PASSWORD", "demo1234"), "note": "everything"},
                          {"username": "xray", "password": "demo1234", "note": "X-ray only"},
                          {"username": "cashier", "password": "demo1234", "note": "Charging + Patient"}]}
# Public online demo: nothing that touches the server's disk, network ports, machines or SMS modem may be used from the internet.
CLOUD_BLOCKED = ("/api/open-folder", "/api/folders", "/api/machines", "/api/hl7/", "/api/sms/", "/api/mwl/", "/api/sync/", "/api/profiles", "/api/outputs", "/api/shutdown")
ADMIN_ONLY = ("/api/mwl/", "/api/outputs", "/api/users", "/api/hl7/", "/api/sms/", "/api/machines", "/api/folders", "/api/open-folder", "/api/profiles", "/api/sync/status", "/api/sync/now", "/api/pages")


class App:
    def __init__(self, cfg, db, engine, machines, sms, syncer):
        self.cfg, self.db, self.E, self.M, self.sms, self.sync = cfg, db, engine, machines, sms, syncer
        self.users = Users(db)
        self.users.ensure_admin()
        self.dn = {k: v for k, v in DN.items() if k in IMAGING} if cfg.is_ris() else dict(DN)       # the departments of this edition
        self.mwl = None                                    # set by app.build(): the link to the MWL server
        self.chat = Chat(db, self.dn)
        self.supply = Supply(db, cfg)
        self.sendout = SendOut(engine, cfg, db)
        self.started = time.time()

    # ---- permission helpers
    @staticmethod
    def admin(user):
        if user["role"] != "admin":
            raise PermissionError("Only the admin can do this.")

    @staticmethod
    def supply_admin(user):
        if user["role"] not in ("admin", "supply_admin"):
            raise PermissionError("Only the admin or the Admin supply account can do this.")

    def branch_scope(self, user, want=""):
        """Which branches a person may see in reports.  The admin: all (None) or the ones asked for.  Everybody else: ONLY the branch they work for."""
        if user["role"] == "admin":
            lst = BR.listing(self.cfg)
            by_code = {b["code"].upper(): b["id"] for b in lst}
            ids = [by_code.get(x.strip().upper(), x.strip()) for x in str(want or "").split(",") if x.strip() and x.strip().upper() != "ALL"]     # an id OR a code
            return ids or None
        return [str((user.get("branch") or BR.resolve(self.cfg)).get("id"))]

    def report_xlsx(self, r, user):
        """the report as an Excel file: Summary (each branch + total), Tests (a column per branch), Per period, Charging"""
        pesos = lambda v: round(float(v or 0), 2)                                                                  # noqa: E731
        bs, tot = r["branches"], r["total"]
        title = "TEST AND CHARGING REPORT  %s%s" % (r["from"], "" if r["from"] == r["to"] else " to " + r["to"])
        who = "All branches" if user["role"] == "admin" and len(bs) > 1 else ", ".join(b["name"] for b in bs)
        multi = len(bs) > 1
        sm = [["Branch", "Code", "Tests done", "Charges", "Patients", "Gross", "Discounts", "Earned (paid)", "Expenses", "Net (earned - expenses)"]]
        for b in bs:
            d = r["by_branch"][b["id"]]
            sm.append([b["name"], b["code"], d["tests"], d["charges"], d["patients"], pesos(d["gross"]), pesos(d["discount"]), pesos(d["earned"]), pesos(d["expenses"]), pesos(d["net"])])
        sm.append(["TOTAL " + ("ALL BRANCHES" if multi else ""), "", tot["tests"], tot["charges"], tot["patients"], pesos(tot["gross"]), pesos(tot["discount"]), pesos(tot["earned"]), pesos(tot["expenses"]), pesos(tot["net"])])
        sm += [[], [title], ["Shown: " + who], ["Printed by " + user["name"] + " " + datetime.now().strftime("%Y-%m-%d %H:%M")]]
        # Tests: one block per category (Laboratory, X-ray, Ultrasound, ...) with its own subtotal, then the grand total
        ts = [["Category", "Examination"] + ([b["name"] for b in bs] if multi else []) + ["Total" if multi else "No. of tests"]]
        for g in r["groups"]:
            for t in g["tests"]:
                ts.append([g["name"], t["name"]] + ([t["by_branch"].get(b["id"], 0) for b in bs] if multi else []) + [t["total"]])
            ts.append([g["name"].upper() + " - SUBTOTAL", ""] + ([g["by_branch"].get(b["id"], 0) for b in bs] if multi else []) + [g["total"]])
        ts.append(["GRAND TOTAL", ""] + ([sum(g["by_branch"].get(b["id"], 0) for g in r["groups"]) for b in bs] if multi else []) + [sum(g["total"] for g in r["groups"])])
        lab = {"day": "Day", "month": "Month", "year": "Year"}[r["group"]]
        ph = [lab, "Tests", "Charges", "Earned (paid)", "Expenses", "Net"] + ([b["name"] + " (tests)" for b in bs] if multi else [])
        ps = [ph] + [[p["key"], p["tests"], p["charges"], pesos(p["earned"]), pesos(p["expenses"]), pesos(p["net"])] + ([p["by_branch"].get(b["id"], {}).get("tests", 0) for b in bs] if multi else []) for p in r["periods"]]
        ps.append(["TOTAL", tot["tests"], tot["charges"], pesos(tot["earned"]), pesos(tot["expenses"]), pesos(tot["net"])])
        bn = {b["id"]: b["name"] for b in bs}
        ch = [["Charge no.", "Date", "Branch", "Patient no.", "Patient", "Tests", "Gross", "Discount", "Total", "Status", "Paid by", "Charged by"]]
        for c in r["charges"]:
            ch.append([c["number"], datetime.fromtimestamp(c["created"] or 0).strftime("%Y-%m-%d %H:%M"), bn.get(c["branch"], c["branch"]), c["patient_id"], c["patient_name"], c["tests"] or "",
                       pesos(c["subtotal"]), pesos(c["discount"]), pesos(c["total"]), c["status"], c["method"] or "", c["cashier"] or ""])
        sheets = [{"name": "Summary", "rows": sm, "widths": [30, 10, 12, 10, 10, 14, 12, 14, 14, 18]},
                  {"name": "Tests", "rows": ts, "widths": [24, 34] + [16] * (len(bs) if multi else 0) + [12]},
                  {"name": "Per " + lab.lower(), "rows": ps, "widths": [14, 10, 10, 14, 14, 14] + [16] * len(bs)},
                  {"name": "Charging", "rows": ch, "widths": [18, 17, 24, 16, 28, 50, 12, 10, 12, 10, 10, 18]}]
        return xlsx_io.write_xlsx(sheets)

    RIS_HIDDEN = ("Departments", "Human Resources", "Supply Inventory", "Send Out")

    def pages(self):
        return [p for p in FIXED_PAGES if not (self.cfg.is_ris() and p in self.RIS_HIDDEN)]

    def need(self, user, *pages):
        if not (user["role"] == "admin" or any(p in user["perms"] for p in pages)):
            raise PermissionError("Your account cannot open this section.")

    def depts(self, user):
        return self.chat.depts_of(user)

    def order_for(self, user, obr):
        o = self.E.order(obr)
        if not o:
            raise ValueError("No order " + obr)
        if o["dept"] not in self.depts(user):
            raise PermissionError("This order belongs to another department.")
        return o

    def _need_token(self, token):
        want = self.cfg.get("branch.token", "")
        if not want or not hmac.compare_digest(want, token or ""):
            raise PermissionError("Wrong or missing branch token.")

    # ---- the API
    def api(self, method, path, q, body, ip, token, user, client=""):
        E, db, cfg = self.E, self.db, self.cfg
        P = lambda k, d="": (q.get(k) or [d])[0]
        if path == "/api/ping":
            return {"app": "Evergreen", "version": VERSION}
        if CLOUD and any(path.startswith(b) for b in CLOUD_BLOCKED):
            raise PermissionError("Not available in the online demo (it would touch the server, machines or SMS).")
        if path == "/api/shutdown" and method == "POST":
            if ip not in ("127.0.0.1", "::1"):
                raise PermissionError("Only this computer can stop the program.")
            threading.Timer(0.5, lambda: os._exit(0)).start()
            return {"ok": True}
        if path == "/api/sync/changes":
            self._need_token(token)
            return SYNC.export_changes(db, float(P("since", "0")))
        if path == "/api/sync/apply" and method == "POST":
            self._need_token(token)
            return SYNC.apply_changes(db, body, lambda *a: db.hl7_log("-", *a))
        if path == "/api/mwl-callback" and method == "POST":      # the MWL server tells us: exam started / done (token, no sign-in)
            want = cfg.get("mwl.token", "")
            if not want or not hmac.compare_digest(want, token or ""):
                raise PermissionError("Wrong or missing MWL token.")
            return self.mwl.callback(body) if self.mwl else {"ok": False}
        if path == "/api/branches":                        # the drop-down on the sign-in screen
            lst = BR.listing(cfg)
            return {"branches": [{"id": b["id"], "name": b["name"], "code": b["code"]} for b in lst], "default": BR.default_code(cfg), "build": BUILD, "demo": DEMO_INFO if CLOUD else None}
        if path == "/api/auth/forgot" and method == "POST":
            return self._forgot(body.get("username", ""))
        if path == "/api/auth/reset" and method == "POST":
            self.users.reset_finish(body.get("username", ""), body.get("code", ""), body.get("new", ""))
            return {"ok": True}
        if path == "/api/me":
            if not user:
                return {"user": None}
            return {"user": user, "unread": self.chat.unread_counts(user), "depts": {c: DN[c] for c in self.depts(user) if c in self.dn}, "edition": cfg.edition(), "mwl": bool(cfg.get("mwl.enabled")), "branch": (user.get("branch") or {}).get("name") or cfg.get("branch.name"),
                    "branch_info": user.get("branch") or BR.resolve(cfg), "birthdays": [b for b in self.users.birthdays(0) if b["id"] != user["id"]]}
        if not user:
            raise PermissionError("Sign in first.")
        if any(path.startswith(p) for p in ADMIN_ONLY) and user["role"] != "admin":
            raise PermissionError("Only the admin can open this.")

        if cfg.is_ris() and (path.startswith(("/api/lab/", "/api/sendout/", "/api/supply", "/api/pickup"))):
            raise PermissionError("This is the RIS edition (X-ray and ultrasound). Laboratory, send out and supply are not part of it.")

        # --- stored lists of the design
        if path == "/api/kv" and method == "GET":
            return {k: v for k, v in db.kv_all().items() if not k.startswith("_") and Users.can_read_key(user, k)}
        if path == "/api/kv" and method == "POST":
            if not Users.can_write_key(user, body["key"]):
                raise PermissionError("Your account cannot change this.")
            return {"ok": db.kv_set(body["key"], body["value"], str(cfg.get("branch.id")), client)}
        if path == "/api/kv/patch" and method == "POST":
            if not Users.can_write_key(user, body["key"]):
                raise PermissionError("Your account cannot change this.")
            return {"ok": db.kv_patch(body["key"], body.get("sub", ""), body.get("upsert", []), body.get("delete", []), str(cfg.get("branch.id")), client)}
        if path == "/api/kv" and method == "DELETE":
            self.admin(user)
            db.kv_delete(body["key"])
            return {"ok": True}
        if path == "/api/rev":
            r = db.one("SELECT value FROM kv WHERE key='_rev'")
            return {"rev": r["value"] if r else "0", "unread": self.chat.unread_counts(user)}

        # --- accounts (admin) and own profile
        if path == "/api/pages":
            return {"pages": self.pages() + ["Settings"], "depts": self.dn, "places": self.supply.locations(), "branches": BR.listing(cfg)}
        if path == "/api/users":
            if method == "POST":
                return self.users.create(body)
            return self.users.list()
        m = re.fullmatch(r"/api/users/(\d+)", path)
        if m:
            if method == "DELETE":
                self.users.delete(int(m.group(1)), user["id"])
                return {"ok": True}
            return self.users.update(int(m.group(1)), body, user["id"])
        if path == "/api/email/test" and method == "POST":
            self.admin(user)
            to = str(body.get("to") or user.get("email") or "").strip()
            if not to:
                raise ValueError("Type the e-mail address to send the test to.")
            try:
                self._email(to, "Evergreen test", "This is a test message from Evergreen. E-mail works.")
            except RuntimeError as e:
                self._mail_log("test", to, False, e)
                raise ValueError(str(e))
            self._mail_log("test", to, True, "Test e-mail sent")
            return {"ok": True}
        if path == "/api/email/log":
            self.admin(user)
            return self.db.all("SELECT ts,kind,target,ok,detail FROM mail_log ORDER BY id DESC LIMIT 20")
        if path == "/api/me/profile" and method == "POST":
            return self.users.set_profile(user["id"], {k: body.get(k) for k in ("name", "position", "license", "sig_asset", "phone", "email", "birthday", "photo")})
        if path == "/api/birthdays":
            return self.users.birthdays(int(P("days", "14")))
        if path == "/api/auth/password" and method == "POST":
            from .users import hash_pw
            row = self.users.get(user["id"])
            if hash_pw(body.get("current", ""), row["salt"]) != row["pw_hash"]:
                raise ValueError("The current password is not right.")
            self.users.set_password(user["id"], body.get("new", ""))
            return {"ok": True}

        # --- settings
        if path == "/api/settings":
            if method == "POST":
                self.admin(user)
                if isinstance(body.get("branches"), list):
                    seen, clean = set(), []
                    for b in body["branches"]:
                        c = BR.clean_code(b.get("code"))
                        if c and c not in seen and str(b.get("name", "")).strip():
                            seen.add(c)
                            clean.append({"name": str(b["name"]).strip(), "code": c})
                    if not clean:
                        raise ValueError("Keep at least one branch.")
                    body = dict(body, branches=clean)
                cfg.update(body)
                if "sms" in body:
                    self.sms.reset_modem()
                if any(k in body for k in ("machines", "listener", "dicom", "folders", "mwl")):
                    self.M.start()
                if "mwl" in body and self.mwl:
                    self.mwl.wake.set()
                if "branch" in body or "server" in body:
                    self.sync.wake.set()
            return cfg.public() if user["role"] == "admin" else cfg.limited()
        if path == "/api/outputs/test" and method == "POST":
            from . import outputs as OUT                      # noqa: PLC0415
            return OUT.check(body.get("path", ""))
        if path == "/api/folders":
            return E.folder_counts()
        if path == "/api/open-folder" and method == "POST":
            p = cfg.all_folders().get(body.get("key"))
            if p and os.name == "nt":
                os.startfile(p)                           # noqa: S606 - opens Explorer on the folder
            return {"path": p}
        if path == "/api/dashboard":
            rows = db.all("SELECT dept,status,COUNT(*) n FROM orders WHERE date(created,'unixepoch','localtime')=date('now','localtime') GROUP BY dept,status")
            return {"rows": rows, "total_today": sum(r["n"] for r in rows)}

        # --- pictures
        if path == "/api/paper/preview" and method == "POST":
            self.admin(user)
            return {"pdf": base64.b64encode(E.preview_pdf(body.get("dept", "LAB"), body.get("paper", {}), self.users.public(self.users.get(user["id"])))).decode()}
        if path == "/api/asset" and method == "POST":
            return {"id": E.asset_save(base64.b64decode(body["data"].split(",")[-1]), user["username"])}

        # --- tests and packages
        if path == "/api/services":
            if method in ("POST", "DELETE"):
                self.admin(user)
                if method == "POST":
                    return {"code": E.service_save(body)}
                E.service_delete(body["code"])
                return {"ok": True}
            return E.services(P("all") != "1")
        if path == "/api/packages":
            if method in ("POST", "DELETE"):
                self.admin(user)
                if method == "POST":
                    return {"code": E.package_save(body)}
                E.package_delete(body["code"])
                return {"ok": True}
            return E.packages(P("all") != "1")

        # --- ONE charge
        if path == "/api/charge" and method == "POST":
            self.need(user, "Charging")
            rec, g = float(body.get("received") or 0), str(body.get("guarantor") or "").strip()
            later = bool(body.get("pay_later")) and cfg.get("charging.allow_pay_later", True)
            if g and (cfg.get("charging.guarantors") or []) and g not in cfg.get("charging.guarantors"):
                raise ValueError("Choose the guarantor from the list.")
            if not g and not later:                              # a guarantor or 'pay later' may leave a balance; nobody else may be charged for free
                if not (rec > 0):
                    raise ValueError("Enter the amount received first. Nothing is charged without payment (or choose a guarantor).")
                res = E.charge_preview(body)
                if rec + 0.005 < res["total"]:
                    raise ValueError("The amount received (%.2f) is less than the total (%.2f)." % (rec, res["total"]))
            return E.charge(body, user=user)
        if path == "/api/cashier/balances":
            self.need(user, "Charging")
            return E.balances(P("q"), (user.get("branch") or {}).get("code", "") if user["role"] != "admin" else P("branch"))
        if path == "/api/cashier/pay" and method == "POST":
            self.need(user, "Charging")
            return E.pay_balance(body.get("id", ""), body.get("amount"), body.get("method", ""), body.get("reference", ""), user, body.get("note", ""))
        if path == "/api/expenses":
            self.need(user, "Charging")
            if method == "POST":
                return E.expense_add(body, user)
            if method == "DELETE":
                return E.expense_void(int(body.get("id") or 0), user)
            day = P("date", datetime.now().strftime("%Y-%m-%d"))
            return {"items": E.expenses(P("from", day), P("to", P("from", day)), "" if user["role"] == "admin" else user["name"]), "categories": cfg.get("charging.expense_categories", []), "methods": cfg.get("charging.methods", [])}
        if path == "/api/cashier/day":
            if not (user["role"] == "admin" or self.users.can(user, "Charging") or self.users.can(user, "Report") or self.users.can(user, "Payment")):
                raise PermissionError("You cannot open the cashier report.")
            wide = user["role"] == "admin" or self.users.can(user, "Report") or self.users.can(user, "Payment")
            who = P("cashier") if wide else user["name"]
            day = P("date", datetime.now().strftime("%Y-%m-%d"))
            return E.cashier_day(P("from", day), P("to", P("from", day)), who, P("branch") if wide else (user.get("branch") or {}).get("code", ""))
        if path == "/api/finance":
            self.need(user, "Report", "Payment")
            return E.finance(P("from", datetime.now().strftime("%Y-%m-%d")), P("to", datetime.now().strftime("%Y-%m-%d")), self.branch_scope(user, P("branch")))
        if path in ("/api/report", "/api/report/export"):            # tests counted per day / month / year, per branch; the admin sees every branch + the total
            self.need(user, "Report")
            t = datetime.now().strftime("%Y-%m-%d")
            r = E.report(P("from", t), P("to", t), P("group", "day"), self.branch_scope(user, P("branch")))
            if path == "/api/report":
                return r
            nm = "report-%s%s.xlsx" % (r["from"], "" if r["from"] == r["to"] else "_to_" + r["to"])
            return {"filename": nm, "b64": base64.b64encode(self.report_xlsx(r, user)).decode()}
        if path == "/api/history":
            self.need(user, "Payment", "Report")
            t = datetime.now().strftime("%Y-%m-%d")
            return E.history(P("from", t), P("to", t), P("q"), P("cashier"), branches=self.branch_scope(user, P("branch")))

        # --- departments: orders, dashboards, results
        allowed = self.depts(user)
        if path == "/api/orders":
            d = P("dept")
            if d and d not in allowed:
                raise PermissionError("You cannot open this department.")
            return E.orders(d, P("status"), P("q"), int(P("limit", "300")), P("day"), depts=allowed)
        if path == "/api/dept/stats":
            return E.dept_stats(P("dept"), P("day"), depts=allowed)
        if path == "/api/results":
            d = P("dept")
            if d and d not in allowed:
                raise PermissionError("You cannot open this department.")
            return E.orders(d, "Resulted", P("q"), 300, P("day"), depts=allowed)
        if path == "/api/lab/collect" and method == "POST":
            if "LAB" not in allowed:
                raise PermissionError("You cannot open the Laboratory.")
            return E.collect_lab_pdfs(patient_id=body.get("patient_id", ""), charge_id=body.get("charge_id", ""), days=int(body.get("days") or 3))
        if path == "/api/lab/pdfs":
            if "LAB" not in allowed:
                raise PermissionError("You cannot open the Laboratory.")
            return E.lab_pdf_files(P("q"), int(P("limit", "300")))
        if path == "/api/lab/paths":
            if "LAB" not in allowed:
                raise PermissionError("You cannot open the Laboratory.")
            if method == "POST":                                  # the HCLAB result PDF paths (this PC, other branches over Tailscale ...)
                self.admin(user)
                keep = []
                for x in body.get("paths", []):
                    pth = str(x.get("path", "")).strip().strip('"')
                    if pth:
                        keep.append({"name": str(x.get("name", "")).strip()[:40] or pth, "path": pth, "enabled": x.get("enabled", True) is not False})
                cfg.update({"lab": {"pdf_folders": keep}})
            from . import lab_pdf as LP                           # noqa: PLC0415
            return [dict(e, **LP.check(e["path"])) for e in LP.entries(cfg)]
        if path == "/api/lab/paths/test" and method == "POST":
            from . import lab_pdf as LP                           # noqa: PLC0415
            return LP.check(body.get("path", ""))
        if path.startswith("/api/sendout/"):                 # Send Out: tests of one branch are run by the laboratory of another branch
            return self._sendout(method, path, q, body, user)
        if path == "/api/templates":
            return self._templates(method, q, body, user, allowed)
        if path == "/api/pickup" and method == "POST":           # ECG / 2D Echo: take the PDFs from the folder now
            if not ({"ECG", "ECHO"} & set(allowed)):
                raise PermissionError("You cannot open ECG / 2D Echo.")
            return {"taken": self.M.poll_folders()}
        m = re.fullmatch(r"/api/order/([^/]+)(?:/(\w+))?", path)
        if m:
            obr, act = m.group(1), m.group(2)
            o = self.order_for(user, obr)
            if not act:
                return o
            if act == "result":
                return E.save_result(obr, body.get("result", {}), body.get("by", ""), user=self.users.public(self.users.get(user["id"])))
            if act == "status":
                return E.set_status(obr, body["status"])
            if act == "cancel":
                return E.cancel(obr)
            if act == "send":
                if str(o.get("sent_machine") or "").startswith("SEND OUT"):
                    raise ValueError("This test was sent to another branch (Send Out). Its result comes back from there.")
                return {"message": self.M.send_order(o, force=True)}
            if act == "resend-sms":
                self.admin(user)
                self.sms.resend(obr)
                return {"ok": True}

        # --- supply
        if path.startswith("/api/supply"):
            return self._supply(method, path, q, body, user)

        # --- chat / inbox
        if path == "/api/chat/online":
            return self.chat.online()
        if path == "/api/chat/threads":
            return self.chat.threads(user)
        if path == "/api/chat/messages":
            return self.chat.messages(user, P("channel"), int(P("after", "0")))
        if path == "/api/chat/send" and method == "POST":
            return {"id": self.chat.send(user, body.get("channel", ""), body.get("text", ""), body.get("image", ""))}
        if path == "/api/chat/seen":
            return self.chat.seen(user, P("channel"))
        if path == "/api/notifications":
            return self.chat.notifications(user, int(P("after", "0")), 80, P("unread") == "1")
        if path == "/api/notifications/read" and method == "POST":
            return {"n": self.chat.notif_read(user, None if body.get("all") else body.get("ids", []))}
        if path == "/api/unread":
            return self.chat.unread_counts(user)

        # --- HL7 / machines / SMS / branches (admin only: checked above)
        if path == "/api/hl7/log":
            return db.all("SELECT * FROM hl7_log ORDER BY id DESC LIMIT ?", (int(P("limit", "100")),))
        if path == "/api/hl7/scan" and method == "POST":
            return E.scan()
        if path == "/api/hl7/sample" and method == "POST":
            kind = body.get("kind", "standard")
            ts, n = datetime.now().strftime("%Y%m%d%H%M%S"), int(time.time()) % 100000000
            tpl = SAMPLE_FOREIGN if kind == "foreign" else SAMPLE_STD
            txt = tpl.format(b=cfg.get("branch.name"), ts=ts, pid="PT%s" % ts[-6:], n1=n, n2=n + 1)
            folder = cfg.folder("foreign_in" if kind == "foreign" else "hl7_in")
            (folder / ("sample_%s_%s.hl7" % (kind, ts))).write_text(txt, encoding="utf-8", newline="")
            return {"folder": str(folder)}
        if path == "/api/hl7/import" and method == "POST":
            kind = body.get("kind", "standard")
            detail, _ = E.process_text(body["text"], kind, "pasted.hl7")
            db.hl7_log("IN", kind.upper(), "pasted.hl7", "OK", detail)
            return {"message": detail}
        if path == "/api/profiles":
            p = DESIGN_DIR / "foreign_profiles.json"
            if method == "POST":
                json.loads(body["text"])
                p.write_text(body["text"], encoding="utf-8")
                return {"ok": True}
            return {"text": p.read_text(encoding="utf-8")}
        if path == "/api/mwl/status":
            return dict(self.mwl.status() if self.mwl else {"enabled": False}, token_set=bool(cfg.get("mwl.token")))
        if path == "/api/mwl/test" and method == "POST":
            ok, msg = self.mwl.test()
            return {"ok": ok, "message": msg}
        if path == "/api/mwl/sync" and method == "POST":
            try:
                r = self.mwl.sync(days=int(body.get("days") or 7), everything=bool(body.get("everything")))
            except RuntimeError as e:
                self.mwl._note(False, str(e))
                raise ValueError(str(e))
            return {"ok": True, "message": "%d exam(s) sent to the MWL server (%d new, %d updated)." % (r["orders"], r["new"], r["updated"])}
        if path == "/api/machines":
            return {"status": self.M.status(), "dicom": dicom.available(), "ports": [list(x) for x in SMS.ports()]}
        if path == "/api/machines/test" and method == "POST":
            ok, msg = self.M.test(body)
            return {"ok": ok, "message": msg}
        if path == "/api/machines/send-all" and method == "POST":
            pend = E.orders(status="Pending", dept=body.get("dept", ""))
            return {"message": "; ".join(sorted({self.M.send_order(o, force=True) for o in pend})) or "Nothing pending."}
        if path == "/api/sms/status":
            return self.sms.status()
        if path == "/api/sms/log":
            return db.all("SELECT * FROM sms_log ORDER BY id DESC LIMIT 100")
        if path == "/api/sms/test" and method == "POST":
            return {"message": self.sms.test_send(body.get("number", ""), body.get("text", "Evergreen SMS test."))}
        if path == "/api/sms/run" and method == "POST":
            return {"sent": self.sms.tick()}
        if path == "/api/sync/status":
            st = dict(self.sync.status)
            st["peers"] = db.all("SELECT * FROM sync_state")
            return st
        if path == "/api/sync/now" and method == "POST":
            return self.sync.sync_now()
        raise LookupError(path)

    # ---- send out
    def _sendout(self, method, path, q, body, user):
        self.need(user, "Send Out", "dept:LAB")
        SO, P = self.sendout, (lambda k, d="": (q.get(k) or [d])[0])
        br = P("branch")
        if path == "/api/sendout/info":
            return dict(SO.info(user), counts=SO.pending_counts(user))
        if path == "/api/sendout/candidates":
            return SO.candidates(user, P("day"), P("q"), br)
        if path == "/api/sendout/batches":
            return SO.list(user, P("scope", "out"), P("day"), P("q"), br)
        if path == "/api/sendout/results":
            return SO.results(user, P("day"), P("q"), br)
        m = re.fullmatch(r"/api/sendout/batch/([A-Za-z0-9\-]+)", path)
        if m:
            return SO.get(user, m.group(1))
        m = re.fullmatch(r"/api/sendout/csv/([A-Za-z0-9\-]+)", path)
        if m:
            b = SO.get(user, m.group(1))
            return {"filename": b["batch_no"] + ".csv", "text": SO.csv_text(b, b["items"])}
        if method == "POST":
            if path == "/api/sendout/save":
                return SO.save(user, body)
            if path == "/api/sendout/submit":
                return SO.submit(user, body.get("id", ""))
            if path == "/api/sendout/cancel":
                return SO.cancel(user, body.get("id", ""))
            if path == "/api/sendout/receive":
                return SO.receive(user, body.get("id", ""))
        raise LookupError(path)

    # ---- supply
    def _templates(self, method, q, body, user, allowed):
        """Ready-made report texts (design/us_templates.json, design/xray_templates.json) + the ones saved from the report window."""
        dept = ((q.get("dept") or [""])[0] or body.get("dept", "")).upper()
        if dept not in ("US", "XRAY") or dept not in allowed:
            raise PermissionError("No templates for this department.")
        f = DESIGN_DIR / ("us_templates.json" if dept == "US" else "xray_templates.json")
        try:
            built = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            built = []
        mine = list(self.cfg.get("templates.%s" % dept, []) or [])
        if method == "GET":
            return [dict(t, builtin=True) for t in built] + [dict(t, builtin=False) for t in mine]
        if method == "POST":
            name, html_ = str(body.get("name", "")).strip(), str(body.get("html", ""))
            if not name or not re.sub(r"<[^>]*>|\s|&nbsp;", "", html_):
                raise ValueError("Give the template a name and some text.")
            tid = body.get("id") if any(t["id"] == body.get("id") for t in mine) else "c-" + secrets.token_hex(4)
            mine = [t for t in mine if t["id"] != tid] + [{"id": tid, "name": name, "html": html_}]
            self.cfg.update({"templates": {dept: mine}})
            return {"id": tid}
        if method == "DELETE":
            self.cfg.update({"templates": {dept: [t for t in mine if t["id"] != body.get("id")]}})
            return {"ok": True}
        raise LookupError("templates")

    def _forgot(self, username):
        """A code by SMS (mobile number + SMS really on) and/or e-mail (address + Settings > E-mail). The answer is always the same,
        so nobody can find out which usernames exist; what really happened is written in Settings > E-mail > recent messages."""
        generic = {"ok": True, "message": "If this username has a mobile number or e-mail, a 6-digit code was sent. It works for 10 minutes."}
        try:
            u, code = self.users.reset_start(username)
        except ValueError:                                  # asked again within the minute: say nothing different
            return generic
        if not u:
            return generic
        text = "Your Evergreen code is %s. It works for 10 minutes. Do not share it." % code
        sent = 0
        sm = self.cfg.get("sms", {})
        if u.get("phone") and sm.get("enabled") and not sm.get("demo"):
            try:
                self.sms.test_send(u["phone"], text)
                sent += 1
                self._mail_log("reset-sms", u["phone"], True, "SMS sent")
            except Exception as e:                          # noqa: BLE001 - the e-mail may still work
                self._mail_log("reset-sms", u["phone"], False, str(e))
        elif u.get("phone"):
            self._mail_log("reset-sms", u["phone"], False, "SMS is off or in Demo mode (Settings > SMS), so no SMS was sent.")
        if u.get("email"):
            try:
                self._email(u["email"], "Evergreen password code", text)
                sent += 1
                self._mail_log("reset-email", u["email"], True, "E-mail sent")
            except Exception as e:                          # noqa: BLE001
                self._mail_log("reset-email", u["email"], False, str(e))
        if not sent:
            self.db.hl7_log("-", "RESET", u["username"], "ERROR", "The code could not be sent. See Settings > E-mail.")
        return generic

    def _mail_log(self, kind, target, ok, detail):
        self.db.run("INSERT INTO mail_log(ts,kind,target,ok,detail) VALUES(?,?,?,?,?)", (time.time(), kind, target, 1 if ok else 0, str(detail)[:300]))

    def _email(self, to, subject, text):
        """Plain, works with Gmail / Outlook / Yahoo / any SMTP.  Port 465 = SSL, 587 = STARTTLS, 25 = none.  Errors are explained in words."""
        import smtplib
        import socket
        import ssl
        from email.message import EmailMessage
        c = self.cfg.get("smtp", {})
        host, port = str(c.get("host", "")).strip(), int(c.get("port") or 587)
        if not host:
            raise RuntimeError("E-mail is not set up yet: type the SMTP server in Settings > E-mail.")
        sec = str(c.get("security") or ("starttls" if c.get("tls", True) else "none")).lower()
        if sec == "auto":
            sec = "ssl" if port == 465 else ("none" if port == 25 else "starttls")
        user = str(c.get("user", "")).strip()
        ctx = ssl.create_default_context() if c.get("verify", True) else ssl._create_unverified_context()      # noqa: SLF001
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = (str(c.get("from", "")).strip() or user or "evergreen@localhost"), to, subject
        m.set_content(text)
        try:
            sm = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx) if sec == "ssl" else smtplib.SMTP(host, port, timeout=20)
            with sm:
                sm.ehlo()
                if sec == "starttls":
                    sm.starttls(context=ctx)
                    sm.ehlo()
                if user:
                    sm.login(user, c.get("password", ""))
                sm.send_message(m)
        except smtplib.SMTPAuthenticationError:
            raise RuntimeError("The user name or password was refused. Gmail / Outlook / Yahoo need an APP PASSWORD (made in the account's security page), not the normal password.")
        except (smtplib.SMTPSenderRefused, smtplib.SMTPRecipientsRefused) as e:
            raise RuntimeError("The mail server refused the address (%s). 'Send from' should be the same address as the user name." % e)
        except ssl.SSLError as e:
            raise RuntimeError("The secure connection failed (%s). Use port 587 with STARTTLS, or port 465 with SSL; if the server has its own certificate untick 'Check the certificate'." % e)
        except (socket.gaierror, ConnectionRefusedError, socket.timeout, TimeoutError, smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, OSError) as e:
            raise RuntimeError("Cannot reach the mail server %s:%d (%s). Check the server name, the port and that this PC has internet." % (host, port, e))

    def birthday_tick(self):
        """Once a day per person: a notice for everybody 'X has a birthday today - send a greeting'."""
        today = datetime.now().strftime("%Y-%m-%d")
        n = 0
        for b in self.users.birthdays(0):
            ref = "bday:%d:%s" % (b["id"], today)
            if self.db.one("SELECT 1 FROM notifications WHERE kind='birthday' AND obr=?", (ref,)):
                continue
            first = b["name"].split()[0] if b["name"] else ""
            self.E.notify("birthday", "", "Birthday today", "%s%s has a birthday today. Send a greeting!" % (b["name"], (" (" + b["position"] + ")") if b["position"] else ""), ref, first)
            n += 1
        return n

    def with_branch(self, u):
        if u:
            u["branch"] = BR.resolve(self.cfg, u.pop("branch_code", ""))
        return u

    def _supply(self, method, path, q, body, user):
        S_, adm = self.supply, user["role"] == "admin"
        self.need(user, "Supply Inventory")
        loc = user.get("location") or S_.auto_place(user)      # no place set: the department the person works in
        if path == "/api/supply/overview":
            ov = S_.overview(None if adm else loc)
            if not adm:                                   # a department sees only its own stock
                for it in ov["items"]:
                    it["by_loc"], it["total"] = {loc: it["qty"]}, it["qty"]
                ov["locations"] = [l for l in ov["locations"] if l["code"] == loc]
            ov["my_loc"] = loc
            return ov
        if path == "/api/supply/use" and method == "POST":
            where = body.get("loc") if adm and body.get("loc") else loc
            S_.use(where, body.get("code", ""), S_.base(body.get("code", ""), body.get("qty", 0), body.get("unit")), user["name"], body.get("ref", ""), body.get("note", ""))
            return {"ok": True}
        if path == "/api/supply/request" and method == "POST":
            lines = [dict(l, qty=S_.base(l.get("code", ""), l.get("qty", 0), l.get("unit"))) for l in body.get("lines", [])]       # boxes -> pieces
            return {"id": S_.request_create(loc, user["name"], lines, body.get("note", ""))}
        if path == "/api/supply/requests":
            return S_.requests(None if adm else loc, (q.get("status") or [""])[0])
        m = re.fullmatch(r"/api/supply/request/([^/]+)/(\w+)", path)
        if m and method == "POST":
            rid, act = m.groups()
            if act == "receive":
                S_.request_receive(rid, None if adm else loc)
            else:
                self.supply_admin(user)
                if act == "send":
                    S_.request_send(rid, body.get("sent", {}), user["name"])
                elif act == "reject":
                    S_.request_reject(rid, user["name"], body.get("note", ""))
                else:
                    raise LookupError(path)
            return {"ok": True}
        if path == "/api/supply/moves":
            return S_.moves(None if adm else loc)
        if path == "/api/supply/export":                    # the stock as an Excel file (admin: every place; a department: its own stock)
            kind = (q.get("kind") or ["all"])[0]
            rows = S_.export_rows(adm or user["role"] == "supply_admin", loc, kind if kind in ("all", "reagent", "other") else "all")
            data = xlsx_io.write_xlsx([{"name": "Stock", "rows": rows, "widths": [16, 34, 18, 14, 14, 14, 12, 10, 12] + [16] * (len(rows[0]) - 9)}])
            return {"filename": "stock-%s-%s.xlsx" % (kind, datetime.now().strftime("%Y-%m-%d")), "b64": base64.b64encode(data).decode(), "count": len(rows) - 1}
        self.supply_admin(user)
        if path == "/api/supply/import" and method == "POST":
            try:
                raw = base64.b64decode(body.get("data", ""))
            except ValueError:
                raise ValueError("The file could not be read.")
            if not raw or len(raw) > 15_000_000:
                raise ValueError("Choose an Excel (.xlsx) or CSV file smaller than 15 MB.")
            return S_.import_rows(xlsx_io.read_table(raw, body.get("filename", "")), user["name"], body.get("set_stock", True) is not False)
        if path == "/api/supply/item":
            if method == "DELETE":
                S_.item_delete(body["code"])
                return {"ok": True}
            return {"code": S_.item_save(body)}
        if path == "/api/supply/in" and method == "POST":
            S_.stock_in(body.get("code", ""), S_.base(body.get("code", ""), body.get("qty", 0), body.get("unit")), user["name"], body.get("note", ""))
            return {"ok": True}
        if path == "/api/supply/adjust" and method == "POST":
            S_.adjust(body.get("loc", "ADMIN"), body.get("code", ""), body.get("qty", 0), user["name"], body.get("note", ""))
            return {"ok": True}
        if path == "/api/supply/recipe":                    # the supplies one test uses up (Settings > Tests)
            if method == "POST":
                return {"lines": S_.recipe_set(body.get("service", ""), body.get("lines", []))}
            return S_.recipe_get((q.get("service") or [""])[0])
        if path == "/api/supply/location":
            if method == "DELETE":
                S_.location_delete(body["code"])
                return {"ok": True}
            return {"code": S_.location_save(body)}
        raise LookupError(path)


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        server_version = "Evergreen/" + VERSION

        def log_message(self, *a):
            pass

        def _send(self, code, data, ctype="application/json", extra=None):
            b = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") or ctype == "application/json" else ""))
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(b)

        def _sid(self):
            m = re.search(r"eg_session=([0-9a-f]+)", self.headers.get("Cookie", ""))
            return m.group(1) if m else ""

        def _user(self):
            u = app.users.by_session(self._sid())
            if u:
                app.chat.touch(u["id"])
                app.with_branch(u)
            return u

        def _do(self, method):
            u = urlparse(self.path)
            path, q = unquote(u.path), parse_qs(u.query)
            body = {}
            if method in ("POST", "DELETE"):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                try:
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                except ValueError:
                    return self._send(400, {"error": "bad json"})
            if path.startswith("/api/"):
                if path == "/api/auth/login" and method == "POST":
                    try:
                        br = BR.clean_code(body.get("branch", ""))
                        if br and not any(b["code"] == br for b in BR.listing(app.cfg)):
                            br = ""
                        sid, user = app.users.login(body.get("username", ""), body.get("password", ""), br or BR.default_code(app.cfg))
                    except ValueError as e:
                        return self._send(401, {"error": str(e)})
                    user["branch"] = BR.resolve(app.cfg, br or None)
                    return self._send(200, {"ok": True, "user": user}, extra={"Set-Cookie": "eg_session=%s; Path=/; HttpOnly; SameSite=Lax%s; Max-Age=315360000" % (sid, "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else "")})
                if path == "/api/auth/logout":
                    app.users.logout(self._sid())
                    return self._send(200, {"ok": True}, extra={"Set-Cookie": "eg_session=; Path=/; Max-Age=0"})
                user = self._user()
                try:
                    return self._send(200, app.api(method, path, q, body, self.client_address[0], self.headers.get("X-Token", ""), user, self.headers.get("X-Client", "")))
                except PermissionError as e:
                    return self._send(401 if not user else 403, {"error": str(e)})
                except LookupError:
                    return self._send(404, {"error": "unknown call"})
                except (ValueError, KeyError) as e:
                    return self._send(400, {"error": str(e) if not isinstance(e, KeyError) else "missing field " + str(e)})
                except Exception as e:                       # noqa: BLE001
                    app.db.hl7_log("-", "API", path, "ERROR", e)
                    return self._send(500, {"error": "Something went wrong: %s" % e})
            if path == "/pdf-all":
                user = self._user()
                if not user:
                    return self._send(401, b"sign in", "text/plain")
                try:
                    items = [(o, f) for o, f in app.E.patient_pdfs(q.get("charge", [""])[0], q.get("patient", [""])[0], q.get("day", [""])[0])
                             if (app.E.order(o) or {}).get("dept") in app.depts(user)]
                    if not items:
                        return self._send(404, b"no pdf yet", "text/plain")
                    from .lab_pdf import merge                          # noqa: PLC0415
                    return self._send(200, merge([f for _, f in items]), "application/pdf", {"Content-Disposition": 'inline; filename="results.pdf"'})
                except ValueError as e:
                    return self._send(409, str(e).encode("utf-8"), "text/plain")
            if path == "/pdf-src":                                 # a PDF that lies in the HCLAB paths (found by its name, not by a typed path)
                user = self._user()
                if not user or "LAB" not in app.depts(user):
                    return self._send(401, b"sign in", "text/plain")
                f = app.E.lab_pdf_path(q.get("stem", [""])[0])
                if not f:
                    return self._send(404, b"not found", "text/plain")
                try:
                    return self._send(200, f.read_bytes(), "application/pdf", {"Content-Disposition": 'inline; filename="%s"' % f.name.replace('"', "")})
                except OSError as e:
                    return self._send(404, str(e).encode("utf-8"), "text/plain")
            if path.startswith("/pdf/") or path.startswith("/asset/"):
                user = self._user()
                if not user:
                    return self._send(401, b"sign in", "text/plain")
                if path.startswith("/asset/"):
                    data = app.E.asset_get(path[7:].split(".")[0])
                    return self._send(200, data, "image/jpeg") if data else self._send(404, b"none", "text/plain")
                o = app.E.order(re.sub(r"\.pdf$", "", path[5:]))
                if o and o["dept"] not in app.depts(user):
                    return self._send(403, b"not your department", "text/plain")
                f = o and o.get("pdf_file")
                if f and os.path.exists(f):
                    return self._send(200, Path(f).read_bytes(), "application/pdf", {"Content-Disposition": 'inline; filename="%s.pdf"' % o["obr"]})
                return self._send(404, b"no pdf yet", "text/plain")
            if path.startswith("/design/"):
                f, root = (DESIGN_DIR / path[8:]).resolve(), DESIGN_DIR.resolve()
            else:
                f, root = (UI_DIR / (path.lstrip("/") or "index.html")).resolve(), UI_DIR.resolve()
            if root in f.parents and f.is_file():
                return self._send(200, f.read_bytes(), mimetypes.guess_type(str(f))[0] or "application/octet-stream")
            self._send(404, b"not found", "text/plain")

        do_GET = lambda self: self._do("GET")
        do_POST = lambda self: self._do("POST")
        do_DELETE = lambda self: self._do("DELETE")

    return H


def serve(app, host, port):
    srv = ThreadingHTTPServer((host, int(port)), make_handler(app))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True).start()
    return srv
