"""User accounts. The admin creates accounts and ticks which sections each person may open.

  role 'admin'  sees everything, including Settings (machines, HL7, SMS, users, prices ...)
  role 'user'   sees only the pages ticked in `perms`  (page names, plus 'dept:<CODE>' for a department worklist)
  role 'supply_admin'  "Admin supply": opens ONLY Supply Inventory and runs the whole store (items, stock in, requests, locations)
  role 'supply'        "Supply": opens ONLY Supply Inventory for its own location (use stock, request, receive)
"""
ROLES = ("admin", "user", "supply_admin", "supply")
SUPPLY_ROLES = ("supply_admin", "supply")
import hashlib
import hmac
import json
import re
from datetime import date, datetime
import secrets
import time

FIXED_PAGES = ["Home", "Inbox", "Doctor", "Patient", "Departments", "Appointment", "Report", "Human Resources", "Payment",
               "Supply Inventory", "Charging", "Send Out", "Widgets", "Appearance", "Help"]
# who may READ / WRITE each stored list of the design.  '*' = everybody signed in.
KEY_READ = {"eg-patients": ["Patient", "Charging", "Appointment", "Home", "Payment"], "eg-doctors": ["Doctor", "Appointment", "Charging", "Home", "Departments", "Human Resources"],
            "eg-appointments": ["Appointment", "Home"], "eg-schedule": ["Appointment", "Home"], "eg-departments": ["*"],
            "eg-employees": ["Human Resources"], "eg-attendance": ["Human Resources"], "eg-reports": ["Report", "Home"], "eg-brand": ["*"],
            "eg-inventory": ["Supply Inventory"]}
KEY_WRITE = {"eg-patients": ["Patient", "Charging"], "eg-doctors": ["Doctor"], "eg-appointments": ["Appointment"], "eg-schedule": ["Appointment"],
             "eg-departments": ["Departments"], "eg-employees": ["Human Resources"], "eg-attendance": ["Human Resources"],
             "eg-reports": ["Report"], "eg-brand": ["Appearance"], "eg-inventory": ["Supply Inventory"]}


SESSION_DAYS = 30                                # how long a sign-in is remembered on this PC (counted from the last use)


def hash_pw(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()


class Users:
    def __init__(self, db):
        self.db = db
        self.sessions = {}                         # sid hash -> (user id, expires, branch): a copy of the sessions table (they survive a restart)

    # ---- accounts
    def ensure_admin(self):
        if not self.db.one("SELECT 1 FROM users LIMIT 1"):
            self.create({"username": "admin", "name": "Administrator", "role": "admin", "password": "evergreen", "location": "ADMIN"}, must_change=True)

    @staticmethod
    def public(u):
        if not u:
            return None
        return {"id": u["id"], "username": u["username"], "name": u["name"], "role": u["role"], "perms": json.loads(u["perms"] or "[]"),
                "location": u["location"] or "", "active": bool(u["active"]), "must_change": bool(u["must_change"]), "last_login": u["last_login"],
                "position": u.get("position") or "", "license": u.get("license") or "", "sig_asset": u.get("sig_asset") or "",
                "phone": u.get("phone") or "", "email": u.get("email") or "", "birthday": u.get("birthday") or "", "photo": u.get("photo") or "",
                "branches": json.loads(u.get("branches") or "[]")}

    def list(self):
        return [self.public(u) for u in self.db.all("SELECT * FROM users ORDER BY role, name")]

    def get(self, uid):
        return self.db.one("SELECT * FROM users WHERE id=?", (uid,))

    def _clean(self, d, new):
        un = str(d.get("username", "")).strip().lower()
        if not un or not un.replace("_", "").replace(".", "").replace("-", "").isalnum():
            raise ValueError("Username: letters and numbers only (no spaces).")
        if not str(d.get("name", "")).strip():
            raise ValueError("Enter the person's full name.")
        role = d.get("role", "user")
        if role not in ROLES:
            raise ValueError("Unknown account type.")
        if role == "supply" and not str(d.get("location", "")).strip():
            raise ValueError("Choose the location (department) of this Supply account.")
        if new and len(str(d.get("password", ""))) < 6:
            raise ValueError("The password must be at least 6 characters.")
        return un, role

    @staticmethod
    def _contact(d):
        """phone / e-mail / birthday typed by the person or the admin -> cleaned, or an error to show"""
        out = {}
        if "phone" in d and d["phone"] is not None:
            ph = re.sub(r"[\s\-()]", "", str(d["phone"]))
            if ph.startswith("+63"):
                ph = "0" + ph[3:]
            elif ph.startswith("63") and len(ph) == 12:
                ph = "0" + ph[2:]
            elif re.fullmatch(r"9\d{9}", ph):
                ph = "0" + ph
            if ph and not re.fullmatch(r"09\d{9}", ph):
                raise ValueError("Mobile number: 11 digits, for example 09171234567.")
            out["phone"] = ph
        if "email" in d and d["email"] is not None:
            em = str(d["email"]).strip().lower()
            if em and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", em):
                raise ValueError("That e-mail address does not look right.")
            out["email"] = em
        if "birthday" in d and d["birthday"] is not None:
            b = str(d["birthday"]).strip()
            if b:
                try:
                    if datetime.strptime(b, "%Y-%m-%d").date() > date.today():
                        raise ValueError("The birthday cannot be in the future.")
                except ValueError as e:
                    raise ValueError(str(e) if "future" in str(e) else "Birthday: choose a real date.")
            out["birthday"] = b
        return out

    @staticmethod
    def _perms(role, d):
        return ["Supply Inventory"] if role in SUPPLY_ROLES else (d.get("perms") or [])

    def create(self, d, must_change=False):
        un, role = self._clean(d, True)
        ct = self._contact(d)
        if self.db.one("SELECT 1 FROM users WHERE username=?", (un,)):
            raise ValueError("This username is already used.")
        salt = secrets.token_hex(16)
        self.db.run("INSERT INTO users(username,name,role,pw_hash,salt,perms,location,active,must_change,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (un, d["name"].strip(), role, hash_pw(d["password"], salt), salt, json.dumps(self._perms(role, d)), d.get("location", ""),
                     1 if d.get("active", True) else 0, 1 if (must_change or d.get("must_change")) else 0, time.time()))
        uid = self.db.one("SELECT id FROM users WHERE username=?", (un,))["id"]
        self.set_profile(uid, dict(ct, branches=d.get("branches", [])))
        return self.public(self.get(uid))

    def set_profile(self, uid, d):
        """name / position / license / e-signature / phone / e-mail / birthday / photo / branches - the person themselves or the admin.
        Only the keys that are present are changed ('' clears one)."""
        d = dict(d, **self._contact(d))
        cols = {}
        for k in ("position", "license", "sig_asset", "phone", "email", "birthday", "photo"):
            if d.get(k) is not None:
                cols[k] = str(d[k]).strip() if k != "sig_asset" and k != "photo" else str(d[k])
        if d.get("name") is not None:
            if not str(d["name"]).strip():
                raise ValueError("Enter your name.")
            cols["name"] = str(d["name"]).strip()
        if isinstance(d.get("branches"), list):
            cols["branches"] = json.dumps([str(x).upper() for x in d["branches"] if x])
        if cols:
            self.db.run("UPDATE users SET " + ",".join("%s=?" % k for k in cols) + " WHERE id=?", list(cols.values()) + [uid])
        return self.public(self.get(uid))

    def update(self, uid, d, me_id=None):
        u = self.get(uid)
        if not u:
            raise ValueError("User not found.")
        d = dict(d, username=u["username"])
        un, role = self._clean(d, False)
        ct = self._contact(d)
        active = 1 if d.get("active", True) else 0
        if u["role"] == "admin" and (role != "admin" or not active) and self.db.one("SELECT COUNT(*) n FROM users WHERE role='admin' AND active=1")["n"] <= 1:
            raise ValueError("There must be at least one active admin.")
        if uid == me_id and not active:
            raise ValueError("You cannot switch off your own account.")
        self.db.run("UPDATE users SET name=?, role=?, perms=?, location=?, active=? WHERE id=?",
                    (d["name"].strip(), role, json.dumps(self._perms(role, d)), d.get("location", ""), active, uid))
        self.set_profile(uid, dict(ct, position=d.get("position"), license=d.get("license"), branches=d.get("branches", [])))
        if d.get("password"):
            self.set_password(uid, d["password"], must_change=True)
        if not active:
            self.drop_sessions(uid)
        return self.public(self.get(uid))

    def delete(self, uid, me_id=None):
        u = self.get(uid)
        if not u:
            raise ValueError("User not found.")
        if uid == me_id:
            raise ValueError("You cannot delete your own account.")
        if u["role"] == "admin" and self.db.one("SELECT COUNT(*) n FROM users WHERE role='admin' AND active=1")["n"] <= 1:
            raise ValueError("There must be at least one active admin.")
        self.db.run("DELETE FROM users WHERE id=?", (uid,))
        self.drop_sessions(uid)

    def set_password(self, uid, new, must_change=False):
        if len(new) < 6:
            raise ValueError("The password must be at least 6 characters.")
        salt = secrets.token_hex(16)
        self.db.run("UPDATE users SET pw_hash=?, salt=?, must_change=? WHERE id=?", (hash_pw(new, salt), salt, 1 if must_change else 0, uid))

    # ---- login / sessions
    def login(self, username, pw, branch=""):
        u = self.db.one("SELECT * FROM users WHERE username=? AND active=1", (str(username).strip().lower(),))
        ok = bool(u) and hmac.compare_digest(hash_pw(pw, u["salt"]), u["pw_hash"])
        if not ok:
            raise ValueError("Wrong username or password.")
        allowed = json.loads(u.get("branches") or "[]")
        if branch and allowed and branch not in allowed:
            raise ValueError("This account cannot work in the branch you chose. Allowed: " + ", ".join(allowed) + ".")
        self.db.run("UPDATE users SET last_login=? WHERE id=?", (time.time(), u["id"]))
        sid = secrets.token_hex(24)
        now = time.time()
        self.db.run("DELETE FROM sessions WHERE expires<?", (now,))
        self.db.run("INSERT INTO sessions(sid_hash,uid,branch,created,expires) VALUES(?,?,?,?,?)", (self._h(sid), u["id"], branch or "", now, now + SESSION_DAYS * 86400))
        self.sessions[self._h(sid)] = (u["id"], now + SESSION_DAYS * 86400, branch or "")
        return sid, self.public(self.get(u["id"]))

    @staticmethod
    def _h(sid):
        return hashlib.sha256(("eg-session:" + str(sid or "")).encode()).hexdigest()

    def by_session(self, sid):
        """Signed in = a cookie that matches a row of the sessions table. Closing the window or restarting the program keeps you
        signed in; every use pushes the end date out again (30 days from the LAST use). Log Out deletes the row."""
        if not sid:
            return None
        k, now = self._h(sid), time.time()
        s = self.sessions.get(k)
        if not s:
            r = self.db.one("SELECT uid,branch,expires FROM sessions WHERE sid_hash=?", (k,))
            if not r:
                return None
            s = self.sessions[k] = (r["uid"], r["expires"], r["branch"] or "")
        if s[1] < now:
            self.sessions.pop(k, None)
            self.db.run("DELETE FROM sessions WHERE sid_hash=?", (k,))
            return None
        u = self.get(s[0])
        if not (u and u["active"]):
            return None
        if s[1] - now < (SESSION_DAYS - 1) * 86400:            # slide the end date (at most once a day: no database write on every click)
            exp = now + SESSION_DAYS * 86400
            self.sessions[k] = (s[0], exp, s[2])
            self.db.run("UPDATE sessions SET expires=? WHERE sid_hash=?", (exp, k))
        out = self.public(u)
        out["branch_code"] = s[2] if len(s) > 2 else ""
        return out

    # ---- forgot password: a 6-digit code by SMS or e-mail, valid 10 minutes, 5 tries
    def reset_start(self, username):
        """-> (user row or None, code or None). One code per minute per username."""
        un = str(username or "").strip().lower()
        u = self.db.one("SELECT * FROM users WHERE username=? AND active=1", (un,))
        if not u or not (u.get("phone") or u.get("email")):
            return None, None
        old = self.db.one("SELECT created FROM pw_resets WHERE username=?", (un,))
        if old and time.time() - (old["created"] or 0) < 60:
            raise ValueError("A code was just sent. Wait one minute before asking again.")
        code = "%06d" % secrets.randbelow(1000000)
        salt = secrets.token_hex(8)
        self.db.run("INSERT OR REPLACE INTO pw_resets VALUES(?,?,?,?,0,'',?)", (un, hash_pw(code, salt)[:40], salt, time.time() + 600, time.time()))
        return u, code

    def reset_finish(self, username, code, new):
        un = str(username or "").strip().lower()
        r = self.db.one("SELECT * FROM pw_resets WHERE username=?", (un,))
        if not r or r["expires"] < time.time():
            raise ValueError("The code is wrong or has expired. Ask for a new one.")
        if r["tries"] >= 5:
            self.db.run("DELETE FROM pw_resets WHERE username=?", (un,))
            raise ValueError("Too many wrong tries. Ask for a new code.")
        if not hmac.compare_digest(hash_pw(str(code).strip(), r["salt"])[:40], r["code_hash"]):
            self.db.run("UPDATE pw_resets SET tries=tries+1 WHERE username=?", (un,))
            raise ValueError("The code is wrong or has expired. Ask for a new one.")
        u = self.db.one("SELECT id FROM users WHERE username=? AND active=1", (un,))
        if not u:
            raise ValueError("The code is wrong or has expired. Ask for a new one.")
        self.set_password(u["id"], new)
        self.db.run("DELETE FROM pw_resets WHERE username=?", (un,))
        self.drop_sessions(u["id"])

    # ---- birthdays
    @staticmethod
    def _next_birthday(b, today):
        try:
            d = datetime.strptime(b, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return None
        for yr in (today.year, today.year + 1):
            try:
                n = date(yr, d.month, d.day)
            except ValueError:                       # 29 February in a normal year
                n = date(yr, 2, 28)
            if n >= today:
                return n, d
        return None

    def birthdays(self, days=14, today=None):
        today = today or date.today()
        out = []
        for u in self.db.all("SELECT id,name,position,birthday,photo FROM users WHERE active=1 AND COALESCE(birthday,'')<>''"):
            nb = self._next_birthday(u["birthday"], today)
            if not nb or (nb[0] - today).days > days:
                continue
            out.append({"id": u["id"], "name": u["name"], "position": u["position"] or "", "photo": u["photo"] or "", "date": nb[0].isoformat(),
                        "in_days": (nb[0] - today).days, "turns": nb[0].year - nb[1].year})
        return sorted(out, key=lambda x: (x["in_days"], x["name"]))

    def logout(self, sid):
        k = self._h(sid)
        self.sessions.pop(k, None)
        self.db.run("DELETE FROM sessions WHERE sid_hash=?", (k,))

    def drop_sessions(self, uid):
        for k in [k for k, v in self.sessions.items() if v[0] == uid]:
            del self.sessions[k]
        self.db.run("DELETE FROM sessions WHERE uid=?", (uid,))

    # ---- permission checks
    @staticmethod
    def can(user, perm):
        return bool(user) and (user["role"] == "admin" or perm in user["perms"])

    @classmethod
    def can_any(cls, user, perms):
        return "*" in perms or any(cls.can(user, p) for p in perms)

    @classmethod
    def can_read_key(cls, user, key):
        return cls.can_any(user, KEY_READ.get(key, ["*"]))

    @classmethod
    def can_write_key(cls, user, key):
        return cls.can_any(user, KEY_WRITE.get(key, ["*"]))
