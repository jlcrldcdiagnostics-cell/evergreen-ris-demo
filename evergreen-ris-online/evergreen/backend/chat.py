"""Chat (everyone / per department / person to person) and the Inbox notices.
A notice about a department's tests is seen only by that department's staff and the admin."""
import re
import time

ONLINE_SECONDS = 60


class Chat:
    def __init__(self, db, dept_names):
        self.db, self.dept_names = db, dept_names

    # ---- who may see what
    def depts_of(self, user):
        if user["role"] == "admin":
            return list(self.dept_names)
        return [p[5:] for p in user["perms"] if p.startswith("dept:")]

    def can_see(self, user, channel):
        if channel == "all":
            return True
        if channel.startswith("dept:"):
            return channel[5:] in self.depts_of(user)
        if channel.startswith("dm:"):
            try:
                a, b = channel[3:].split("-")
                return user["id"] in (int(a), int(b))
            except ValueError:
                return False
        return False

    @staticmethod
    def dm(a, b):
        return "dm:%d-%d" % (min(a, b), max(a, b))

    # ---- presence
    def touch(self, uid):
        self.db.run("UPDATE users SET last_seen=? WHERE id=? AND COALESCE(last_seen,0)<?", (time.time(), uid, time.time() - 8))

    def online(self):
        rows = self.db.all("SELECT id,name,role,position,perms,last_seen FROM users WHERE active=1 ORDER BY name")
        now = time.time()
        return [{"id": r["id"], "name": r["name"], "role": r["role"], "position": r["position"] or "", "online": (r["last_seen"] or 0) > now - ONLINE_SECONDS} for r in rows]

    # ---- messages
    def send(self, user, channel, text, image=""):
        text = (text or "").strip()
        image = (image or "").strip()
        if not text and not image:
            raise ValueError("Type a message first.")
        if image and not re.fullmatch(r"[0-9a-f]{8,64}", image):
            raise ValueError("That picture cannot be sent.")
        if not self.can_see(user, channel):
            raise PermissionError("You cannot write in this chat.")
        if len(text) > 2000:
            raise ValueError("The message is too long.")
        cur = self.db.run("INSERT INTO messages(ts,channel,from_id,from_name,text,image) VALUES(?,?,?,?,?,?)", (time.time(), channel, user["id"], user["name"], text, image))
        self.mark_read(user, channel, cur.lastrowid)
        return cur.lastrowid

    def seen(self, user, channel):
        """who has read up to which message: [{id, name, last_id}] (not me). 'Delivered' = saved on the server, 'Seen' = read by them."""
        if not self.can_see(user, channel):
            raise PermissionError("You cannot open this chat.")
        rows = self.db.all("SELECT r.user_id id, u.name name, r.last_id last_id FROM msg_reads r JOIN users u ON u.id=r.user_id WHERE r.channel=? AND r.user_id<>?", (channel, user["id"]))
        if channel.startswith("dm:"):
            a, b = channel[3:].split("-")
            other = int(b) if int(a) == user["id"] else int(a)
            rows = [r for r in rows if r["id"] == other]
        return rows

    def messages(self, user, channel, after=0, limit=120):
        if not self.can_see(user, channel):
            raise PermissionError("You cannot open this chat.")
        rows = self.db.all("SELECT * FROM (SELECT * FROM messages WHERE channel=? AND id>? ORDER BY id DESC LIMIT ?) ORDER BY id", (channel, after, limit))
        if rows:
            self.mark_read(user, channel, rows[-1]["id"])
        return rows

    def mark_read(self, user, channel, last_id):
        self.db.run("INSERT INTO msg_reads VALUES(?,?,?) ON CONFLICT(user_id,channel) DO UPDATE SET last_id=MAX(last_id,excluded.last_id)", (user["id"], channel, last_id))

    def threads(self, user):
        """Channels this person can use, with the last message and the number not read yet."""
        chans = ["all"] + ["dept:" + d for d in self.depts_of(user)]
        for r in self.db.all("SELECT DISTINCT channel FROM messages WHERE channel LIKE 'dm:%'"):
            if self.can_see(user, r["channel"]):
                chans.append(r["channel"])
        out = []
        for c in dict.fromkeys(chans):
            last = self.db.one("SELECT id,ts,from_name,text,image FROM messages WHERE channel=? ORDER BY id DESC LIMIT 1", (c,))
            seen = (self.db.one("SELECT last_id FROM msg_reads WHERE user_id=? AND channel=?", (user["id"], c)) or {"last_id": 0})["last_id"]
            unread = self.db.one("SELECT COUNT(*) n FROM messages WHERE channel=? AND id>? AND from_id<>?", (c, seen, user["id"]))["n"]
            out.append({"channel": c, "last": last, "unread": unread})
        return out

    # ---- notices
    def notifications(self, user, after=0, limit=80, unread_only=False):
        depts = self.depts_of(user)
        if user["role"] == "admin":
            where, a = "1=1", []
        else:
            where, a = "(dept IN (%s) OR dept='' OR dept IS NULL)" % ",".join("?" * len(depts) or "''"), list(depts)
        if not depts and user["role"] != "admin":
            where, a = "(dept='' OR dept IS NULL)", []
        bcode = (user.get("branch") or {}).get("code")
        if user["role"] != "admin" and bcode:                       # a notice for one branch (send-out) is seen only by that branch
            where += " AND (branch IS NULL OR branch='' OR branch=?)"
            a = a + [bcode]
        sql = ("SELECT n.*, (r.notif_id IS NOT NULL) AS read FROM notifications n LEFT JOIN notif_reads r ON r.notif_id=n.id AND r.user_id=? WHERE " + where + " AND n.id>?")
        args = [user["id"]] + a + [after]
        if unread_only:
            sql += " AND r.notif_id IS NULL"
        return self.db.all(sql + " ORDER BY n.id DESC LIMIT ?", args + [limit])

    def notif_read(self, user, ids=None):
        rows = [n["id"] for n in self.notifications(user, 0, 500, True)] if ids is None else [int(i) for i in ids]
        for i in rows:
            self.db.run("INSERT OR IGNORE INTO notif_reads VALUES(?,?)", (user["id"], i))
        return len(rows)

    def unread_counts(self, user):
        return {"notices": len(self.notifications(user, 0, 500, True)), "messages": sum(t["unread"] for t in self.threads(user))}
