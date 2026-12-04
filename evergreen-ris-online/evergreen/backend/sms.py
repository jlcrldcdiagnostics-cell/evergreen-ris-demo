"""SMS to the patient when the result PDF is ready - same idea as the LDC SMS Sender, built in.

  * Watches the orders: a result is ready when the order is 'Resulted' AND <OBR>.pdf is complete in the PDF folder.
  * Mode 1: ONE SMS when ALL tests of the charge are ready.   Mode 2: one SMS for EACH test.
  * Uses a GSM modem on a COM port (SIM800C, Huawei, ...) in PDU mode, so long texts are sent in several parts.
  * 'Demo' mode only writes the log (nothing is sent) - use it until the modem is connected.
The separate LDC SMS Sender can still be used on the same folders (PDF_RESULTS + backup_orders).
"""
import os
import random
import re
import threading
import time

GSM_BASIC = ("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\x1bÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡"
             "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà")
GSM_EXT = {"\f": 0x0A, "^": 0x14, "{": 0x28, "}": 0x29, "\\": 0x2F, "[": 0x3C, "~": 0x3D, "]": 0x3E, "|": 0x40, "€": 0x65}
_FOLD = {"\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2026": "...", "\u00a0": " "}


def fold(text):
    return (text or "").translate({ord(k): v for k, v in _FOLD.items()})


def _units(text):
    out = []
    for ch in text:
        if ch in GSM_EXT:
            out.append([0x1B, GSM_EXT[ch]])
        elif ch != "\x1b" and ch in GSM_BASIC:
            out.append([GSM_BASIC.index(ch)])
        else:
            return None
    return out


def _pack7(sept, pad):
    val, nb = 0, pad
    for s in sept:
        val |= s << nb
        nb += 7
    return val.to_bytes((nb + 7) // 8, "little")


def build_pdus(number, text):
    """[(pdu_hex, tpdu_length)] - long texts become linked multi-part SMS."""
    units = _units(text)
    ucs2 = units is None
    items = [c.encode("utf-16-be") for c in text] if ucs2 else units
    single, multi = (140, 134) if ucs2 else (160, 153)
    if sum(len(i) for i in items) <= single:
        parts = [items]
    else:
        parts, cur, n = [], [], 0
        for it in items:
            if n + len(it) > multi:
                parts.append(cur)
                cur, n = [], 0
            cur.append(it)
            n += len(it)
        parts.append(cur)
    digits = re.sub(r"\D", "", number)
    d = digits + ("F" if len(digits) % 2 else "")
    da = "%02X%s%s" % (len(digits), "91" if number.startswith("+") else "81", "".join(d[i + 1] + d[i] for i in range(0, len(d), 2)))
    ref = random.randint(0, 255)
    res = []
    for idx, part in enumerate(parts, 1):
        multi_p = len(parts) > 1
        udh = bytes([5, 0, 3, ref, len(parts), idx]) if multi_p else b""
        if ucs2:
            ud, udl, dcs = udh + b"".join(part), len(udh) + sum(len(p) for p in part), "08"
        else:
            sept = [x for u in part for x in u]
            ud, udl, dcs = udh + _pack7(sept, 1 if multi_p else 0), (7 if multi_p else 0) + len(sept), "00"
        tpdu = "%02X00%s00%s%02X%s" % (0x41 if multi_p else 0x01, da, dcs, udl, ud.hex().upper())
        res.append(("00" + tpdu, len(tpdu) // 2))
    return res


def to_intl(number, prefix="09"):
    d = re.sub(r"\D", "", number or "")
    if d.startswith("63") and len(d) == 12:
        return "+" + d
    if d.startswith("09") and len(d) == 11:
        return "+63" + d[1:]
    if d.startswith("9") and len(d) == 10:
        return "+63" + d
    return ""


def ports():
    try:
        from serial.tools import list_ports
        return [(p.device, p.description or "") for p in list_ports.comports()]
    except ImportError:
        return []


class Modem:
    def __init__(self, port, baud=9600, pin=""):
        import serial                                   # optional package
        self.ser = serial.Serial(port, int(baud), timeout=1)
        self.pin = pin

    def _read(self, tokens, timeout):
        buf, end = "", time.time() + timeout
        while time.time() < end:
            buf += self.ser.read(self.ser.in_waiting or 1).decode("latin-1", "replace")
            if any(t in buf for t in tokens):
                break
        return buf

    def cmd(self, c, timeout=3, ok=("OK", "ERROR")):
        self.ser.reset_input_buffer()
        self.ser.write((c + "\r").encode())
        return self._read(ok, timeout)

    def init(self):
        self.cmd("AT", 2)
        self.cmd("ATE0")
        self.cmd("AT+CMEE=1")
        sim = self.cmd("AT+CPIN?")
        if "SIM PIN" in sim:
            if not self.pin:
                raise RuntimeError("The SIM needs a PIN. Type it in Settings > SMS.")
            self.cmd('AT+CPIN="%s"' % self.pin, 8)
            time.sleep(3)
        elif "READY" not in sim:
            raise RuntimeError("SIM not ready: " + sim.strip()[:60])
        self.cmd("AT+CMGF=0")
        for _ in range(10):
            if re.search(r"\+CREG:\s*\d,\s*[15]", self.cmd("AT+CREG?")):
                return
            time.sleep(2)
        raise RuntimeError("No network signal (check the SIM, load and antenna).")

    def send(self, number, text):
        for pdu, ln in build_pdus(number, text):
            r = self.cmd("AT+CMGS=%d" % ln, 5, (">", "ERROR"))
            if ">" not in r:
                raise RuntimeError("Modem refused the message: " + r.strip()[:80])
            self.ser.write(pdu.encode() + b"\x1a")
            r = self._read(("OK", "ERROR"), 40)
            if "ERROR" in r or "+CMGS" not in r and "OK" not in r:
                m = re.search(r"\+CMS ERROR:\s*(\d+)", r)
                raise RuntimeError("Not sent" + (" (CMS %s)" % m.group(1) if m else ": " + r.strip()[:60]))

    def close(self):
        try:
            self.ser.close()
        except Exception:                               # noqa: BLE001
            pass


class SmsAutomation:
    def __init__(self, engine, cfg, db):
        self.E, self.cfg, self.db = engine, cfg, db
        self.modem, self.last_error, self.last_run = None, "", 0
        self.lock = threading.RLock()
        self.tries = {}

    # ---- text
    def _fmt(self, tpl, o, tests="", pat=None):
        p = pat or o["patient"]
        return fold(tpl.format_map(_Safe({"name": p.get("first", ""), "first": p.get("first", ""), "last": p.get("last", ""),
                                           "tests": tests or o["name"], "test": o["name"], "obr": o["obr"],
                                           "branch": self.cfg.get("branch.name", "")})))

    def _pdf_ready(self, o):
        f = o.get("pdf_file")
        if not f or not os.path.exists(f):
            return False
        st = os.stat(f)
        return st.st_size > 0 and time.time() - st.st_mtime >= float(self.cfg.get("hl7.settle_seconds", 2))

    # ---- the work
    def tick(self):
        s = self.cfg.get("sms", {})
        if not s.get("enabled"):
            return 0
        sent = 0
        rows = self.E.db.all("SELECT obr FROM orders WHERE status='Resulted' AND (sms_state IS NULL OR sms_state='' OR sms_state='RETRY') ORDER BY id")
        orders = [self.E.order(r["obr"]) for r in rows]
        orders = [o for o in orders if o and self._pdf_ready(o)]
        wait = float(s.get("wait_minutes", 0)) * 60
        if int(s.get("mode", 1)) == 2:
            groups = [[o] for o in orders]
        else:
            by = {}
            for o in orders:
                by.setdefault(o["charge_id"], []).append(o)
            groups = []
            for cid, got in by.items():
                allo = [self.E._row(r) for r in self.E.db.all("SELECT * FROM orders WHERE charge_id=? AND status<>'Cancelled'", (cid,))]
                if all(a["status"] == "Resulted" and self._pdf_ready(a) for a in allo):
                    pending = [a for a in allo if a["sms_state"] in (None, "", "RETRY")]
                    if pending and time.time() - max(a["updated"] for a in allo) >= wait:
                        groups.append(pending)
        for g in groups:
            if self._send_group(g, s):
                sent += 1
                time.sleep(float(s.get("delay_seconds", 5)) if not s.get("demo") else 0)
        return sent

    def _send_group(self, g, s):
        o = g[0]
        phone = to_intl(o["patient"].get("mobile", ""), s.get("local_prefix", "09"))
        name = " ".join(x for x in (o["patient"].get("first"), o["patient"].get("last")) if x)
        if not phone:
            self._mark(g, "NOPHONE")
            self.db.sms_log(o["obr"], name, "", "", "NO PHONE", "No valid mobile number for this patient.")
            return False
        text = self._fmt(s["msg_all"] if int(s.get("mode", 1)) == 1 else s["msg_one"], o, ", ".join(x["name"] for x in g))
        label = ", ".join(x["obr"] for x in g)
        if s.get("demo"):
            self._mark(g, "DEMO")
            self.db.sms_log(label, name, phone, text, "DEMO", "Demo mode - nothing was sent.")
            return True
        try:
            with self.lock:
                if not self.modem:
                    self.modem = Modem(s["port"], s.get("baud", 9600), s.get("pin", ""))
                    self.modem.init()
                self.modem.send(phone, text)
            self._mark(g, "SENT")
            self.db.sms_log(label, name, phone, text, "SENT", "")
            self.last_error = ""
            return True
        except Exception as e:                          # noqa: BLE001
            self.last_error = str(e)
            if self.modem:
                self.modem.close()
                self.modem = None
            k = o["obr"]
            self.tries[k] = self.tries.get(k, 0) + 1
            final = self.tries[k] >= 3
            self._mark(g, "FAILED" if final else "RETRY")
            self.db.sms_log(label, name, phone, text, "FAILED" if final else "RETRY", e)
            return False

    def _mark(self, g, state):
        for o in g:
            self.db.run("UPDATE orders SET sms_state=? WHERE obr=?", (state, o["obr"]))

    def resend(self, obr):
        o = self.E.order(obr)
        if not o:
            raise ValueError("No order " + obr)
        ids = [x["obr"] for x in self.E.db.all("SELECT obr FROM orders WHERE charge_id=?", (o["charge_id"],))] if int(self.cfg.get("sms.mode", 1)) == 1 else [obr]
        for i in ids:
            self.db.run("UPDATE orders SET sms_state='' WHERE obr=?", (i,))
            self.tries.pop(i, None)

    def test_send(self, number, text):
        s = self.cfg.get("sms", {})
        phone = to_intl(number)
        if not phone:
            raise ValueError("Type the mobile number as 11 digits, for example 09171234567.")
        if s.get("demo"):
            self.db.sms_log("TEST", "", phone, text, "DEMO", "Demo mode - nothing was sent.")
            return "Demo mode is ON: nothing was sent (logged only). Untick Demo to really send."
        with self.lock:
            if not self.modem:
                self.modem = Modem(s["port"], s.get("baud", 9600), s.get("pin", ""))
                self.modem.init()
            self.modem.send(phone, fold(text))
        self.db.sms_log("TEST", "", phone, text, "SENT", "")
        return "Test SMS sent to " + phone

    def reset_modem(self):
        with self.lock:
            if self.modem:
                self.modem.close()
            self.modem = None

    def status(self):
        s = self.cfg.get("sms", {})
        c = lambda st: (self.db.one("SELECT COUNT(*) n FROM orders WHERE sms_state=?", (st,)) or {"n": 0})["n"]
        return {"enabled": s.get("enabled"), "demo": s.get("demo"), "port": s.get("port"), "mode": s.get("mode"),
                "connected": bool(self.modem), "last_error": self.last_error,
                "sent": c("SENT"), "demo_count": c("DEMO"), "failed": c("FAILED"), "nophone": c("NOPHONE"),
                "waiting": (self.db.one("SELECT COUNT(*) n FROM orders WHERE status='Resulted' AND (sms_state IS NULL OR sms_state='' OR sms_state='RETRY')") or {"n": 0})["n"]}


class _Safe(dict):
    def __missing__(self, k):
        return "{" + k + "}"
