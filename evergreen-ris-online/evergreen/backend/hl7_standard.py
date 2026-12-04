"""Standard HL7 v2.x: read orders (ORM/OML/OMG) and results (ORU), build orders (ORM) and replies (ACK).

Written to be tolerant: any line ending, MLLP wrapping, other delimiters (taken from MSH-1/2), missing segments.
"""
import re
from datetime import datetime


class Msg:
    def __init__(self, text):
        text = (text or "").replace("\x0b", "").replace("\x1c", "").lstrip("\ufeff \t\r\n")
        i = text.find("MSH")
        if i < 0:
            raise ValueError("not an HL7 message: no MSH segment")
        text = text[i:]
        self.fs = text[3] if len(text) > 3 else "|"
        enc = text[4:text.find(self.fs, 4)] if self.fs in text[4:] else "^~\\&"
        enc = (enc + "^~\\&")[:4] if len(enc) < 4 else enc
        self.cs, self.rs, self.es, self.ss = enc[0], enc[1], enc[2], enc[3]
        self.segs = []
        for line in re.split(r"[\r\n]+", text):
            line = line.strip()
            if len(line) < 3:
                continue
            f = line.split(self.fs)
            if not re.fullmatch(r"[A-Z][A-Z0-9]{2}", f[0]):
                continue
            if f[0] == "MSH":
                f.insert(1, self.fs)          # so MSH-9 is f[9] like every other segment
            self.segs.append((f[0], f))
        if not self.segs or self.segs[0][0] != "MSH":
            raise ValueError("not an HL7 message: MSH must be the first segment")

    def all(self, name):
        return [f for n, f in self.segs if n == name]

    def first(self, name):
        for n, f in self.segs:
            if n == name:
                return f
        return None

    def fld(self, f, n, comp=0, sub=0, rep=0):
        """Field n (1-based like the HL7 spec) of segment fields f; comp/sub are 1-based, 0 = whole field."""
        if not f or len(f) <= n:
            return ""
        reps = f[n].split(self.rs)
        v = reps[rep] if len(reps) > rep else ""
        if comp:
            parts = v.split(self.cs)
            v = parts[comp - 1] if len(parts) >= comp else ""
            if sub:
                s = v.split(self.ss)
                v = s[sub - 1] if len(s) >= sub else ""
        return self.unescape(v.strip())

    def reps(self, f, n):
        if not f or len(f) <= n:
            return []
        return [r for r in f[n].split(self.rs)]

    def unescape(self, v):
        if self.es not in v:
            return v
        m = {"F": self.fs, "S": self.cs, "T": self.ss, "R": self.rs, "E": self.es, ".br": "\n"}
        return re.sub(re.escape(self.es) + r"([^" + re.escape(self.es) + r"]*)" + re.escape(self.es),
                      lambda x: m.get(x.group(1), x.group(0)), v)

    @property
    def msh(self):
        return self.segs[0][1]

    @property
    def type(self):
        return self.fld(self.msh, 9, 1).upper()

    @property
    def event(self):
        return self.fld(self.msh, 9, 2).upper()

    @property
    def control_id(self):
        return self.fld(self.msh, 10)

    @property
    def sender(self):
        return self.fld(self.msh, 3).upper()

    @property
    def facility(self):
        return self.fld(self.msh, 4).upper()


def split_batch(text):
    """A file may hold several messages (or a FHS/BHS batch)."""
    t = (text or "").replace("\x0b", "").replace("\x1c", "")
    idx = [m.start() for m in re.finditer(r"(?:^|[\r\n])MSH[^\r\n]", t)]
    if len(idx) <= 1:
        return [t]
    out = []
    for a, b in zip(idx, idx[1:] + [len(t)]):
        out.append(t[a:b].lstrip("\r\n"))
    return out


# ------------------------------------------------------------------ helpers
def hl7_date(v):
    """20261118 / 202611181030 / 20261118103000 / 2026-11-18 / 11/18/2026  ->  YYYYMMDD ('' if unknown)."""
    v = (v or "").strip()
    if not v:
        return ""
    d = re.sub(r"\D", "", v)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", v) or re.fullmatch(r"\d{8,14}", d) and not re.search(r"[/.]", v):
        return d[:8] if len(d) >= 8 else ""
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}).*", v)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), m.group(3)
        mo, da = (a, b) if a <= 12 else (b, a)
        return "%s%02d%02d" % (y, mo, da)
    return d[:8] if len(d) >= 8 else ""


def norm_sex(v):
    v = (v or "").strip().upper()[:1]
    return {"M": "M", "F": "F", "1": "M", "2": "F"}.get(v, "O")


def norm_mobile(v):
    d = re.sub(r"\D", "", v or "")
    if d.startswith("63") and len(d) == 12:
        d = "0" + d[2:]
    elif len(d) == 10 and d.startswith("9"):
        d = "0" + d
    return d if re.fullmatch(r"09\d{9}", d) else ""


def guess_dept(code="", name="", hint="", services=None):
    h = (hint or "").upper().strip()
    if h in ("LAB", "LABORATORY", "HM", "CH", "BLB", "SER", "MB") or h.startswith("LAB"):
        return "LAB"
    if h in ("US", "UTZ", "SONO", "ULTRASOUND") or h.startswith("ULTRA"):
        return "US"
    if h in ("ECHO", "2DECHO", "ECHOCARDIOGRAPHY"):
        return "ECHO"
    if h in ("ECG", "EKG", "EC", "CARD", "CARDIO"):
        return "ECG"
    if h in ("XRAY", "X-RAY", "CR", "DX", "DR", "XR", "RAD", "RADIOLOGY", "CT", "MR"):
        return "XRAY"
    if services and code and code in services:
        return services[code]
    s = (code + " " + name).lower()
    if re.search(r"ultra|sono|\butz\b|\bus[- ]", s):
        return "US"
    if re.search(r"echo", s):
        return "ECHO"
    if re.search(r"\becg\b|\bekg\b|electrocardio", s):
        return "ECG"
    if re.search(r"x-?ray|chest|\bcxr\b|spine|knee|skull|pelvis|abdomen ap|lumbo|ankle|wrist|\bpa\b|\bap/lat", s):
        return "XRAY"
    return "LAB"


def _tests(msg, obr):
    """OBR-4 may carry many tests separated by ~  ->  [(code, name)]"""
    out = []
    for rep in msg.reps(obr, 4):
        c = rep.split(msg.cs)
        code = c[0].strip()
        name = (c[1].strip() if len(c) > 1 else "") or code
        if code or name:
            out.append((code, name))
    return out


def patient_from(msg, pid):
    name = msg.fld(pid, 5, 1), msg.fld(pid, 5, 2), msg.fld(pid, 5, 3), msg.fld(pid, 5, 4)
    phone = email = ""
    for n in (13, 14):
        for rep in msg.reps(pid, n):
            parts = rep.split(msg.cs)
            blob = " ".join(parts)
            m = re.search(r"[^\s@^]+@[^\s@^]+\.[^\s@^]+", blob)
            if m and not email:
                email = m.group(0)
            elif not phone:
                phone = norm_mobile(parts[0]) or norm_mobile(parts[0].replace("-", ""))
    return {
        "id": msg.fld(pid, 3, 1) or msg.fld(pid, 2, 1) or msg.fld(pid, 4, 1),
        "last": name[0], "first": name[1], "middle": name[2], "suffix": name[3],
        "birth": hl7_date(msg.fld(pid, 7)), "sex": norm_sex(msg.fld(pid, 8)),
        "mobile": phone, "email": email, "address": msg.fld(pid, 11, 1),
    }


def parse_order(text, services=None):
    """ORM / OML / OMG  ->  {'patient':..., 'orders':[{placer, filler, code, name, tests, dept, priority, doctor, when}], ...}"""
    m = Msg(text)
    if not m.type.startswith(("ORM", "OML", "OMG", "OMI")):
        return None
    pid = m.first("PID")
    if not pid:
        raise ValueError("order has no PID segment")
    pat = patient_from(m, pid)
    orders, orc = [], None
    for name, f in m.segs:
        if name == "ORC":
            orc = f
        elif name == "OBR":
            tests = _tests(m, f)
            code = tests[0][0] if tests else ""
            nm = ", ".join(t[1] for t in tests) or code
            doc = " ".join(x for x in (m.fld(f, 16, 3), m.fld(f, 16, 2)) if x) or (m.fld(orc, 12, 3) if orc else "")
            pri = (m.fld(f, 5) + " " + m.fld(f, 27, 6) + " " + m.fld(f, 27, 1)).upper()
            orders.append({
                "placer": m.fld(f, 2, 1) or (m.fld(orc, 2, 1) if orc else ""),
                "filler": m.fld(f, 3, 1) or (m.fld(orc, 3, 1) if orc else ""),
                "code": code, "name": nm, "tests": [t[1] for t in tests],
                "dept": guess_dept(code, nm, m.fld(f, 24), services),
                "priority": "STAT" if ("STAT" in pri or pri.strip() == "S") else "Routine",
                "doctor": doc, "when": m.fld(f, 7) or m.fld(f, 6), "price": None,
            })
        elif name == "FT1" and orders:
            try:
                orders[-1]["price"] = float(m.fld(f, 11, 1) or 0) or None
            except ValueError:
                pass
    if not orders:
        raise ValueError("order has no OBR segment")
    return {"kind": "ORDER", "control_id": m.control_id, "sender": m.sender, "facility": m.facility,
            "patient": pat, "orders": orders}


def parse_result(text):
    """ORU^R01  ->  {'patient':..., 'results':[{obr, placer, filler, name, obs:[{code,name,value,unit,range,flag,status}], text}]}"""
    m = Msg(text)
    if not m.type.startswith("ORU"):
        return None
    pid = m.first("PID")
    pat = patient_from(m, pid) if pid else {}
    res, cur = [], None
    for name, f in m.segs:
        if name == "OBR":
            tests = _tests(m, f)
            cur = {"placer": m.fld(f, 2, 1), "filler": m.fld(f, 3, 1),
                   "name": ", ".join(t[1] for t in tests), "code": tests[0][0] if tests else "",
                   "obs": [], "text": "", "when": m.fld(f, 22) or m.fld(f, 7)}
            res.append(cur)
        elif name == "OBX":
            if cur is None:
                cur = {"placer": "", "filler": "", "name": "", "code": "", "obs": [], "text": "", "when": ""}
                res.append(cur)
            vtype = m.fld(f, 2)
            val = " ".join(m.unescape(r.replace(m.cs, " ")).strip() for r in m.reps(f, 5)) if vtype in ("TX", "FT") \
                else m.fld(f, 5)
            if vtype in ("ED", "RP") and len(val) > 200:
                continue                              # embedded images / pointers are not printed
            code, nm = m.fld(f, 3, 1), m.fld(f, 3, 2)
            if vtype in ("TX", "FT") and not m.fld(f, 6):
                cur["text"] += (("\n" if cur["text"] else "") + val)
                continue
            cur["obs"].append({"code": code, "name": nm or code, "value": val, "unit": m.fld(f, 6, 1),
                               "range": m.fld(f, 7), "flag": m.fld(f, 8), "status": m.fld(f, 11)})
        elif name == "NTE" and cur is not None:
            c = m.fld(f, 3)
            if c:
                cur["text"] += (("\n" if cur["text"] else "") + c)
    link = ""
    if pid:
        v = m.fld(pid, 9)
        if v and (v.lower().startswith("file:") or v.lower().endswith(".pdf")):
            link = v
    return {"kind": "RESULT", "control_id": m.control_id, "sender": m.sender, "facility": m.facility,
            "patient": pat, "results": res, "pdf_link": link}


# ------------------------------------------------------------------ building
def esc(v):
    return str(v or "").replace("\\", "\\E\\").replace("|", "\\F\\").replace("^", "\\S\\").replace("~", "\\R\\").replace("&", "\\T\\")


def now_ts():
    return datetime.now().strftime("%Y%m%d%H%M%S")


def _name_field(p):
    return "^".join([esc(p.get("last", "")), esc(p.get("first", "")), esc(p.get("middle", "")), "", esc(p.get("suffix", ""))]).rstrip("^")


def build_orm(patient, orders, cfg, receiver_app="HCLAB", receiver_fac="SYSMEX", msg_id=None):
    """One ORM^O01: PID + (ORC + OBR) for every ordered test. OBR-2 and OBR-3 both carry the unique OBR number
    (the LDC SMS Sender reads OBR-2); OBR-24 carries the department (LAB / CR / US / ECG)."""
    ts = now_ts()
    h = cfg.get("hl7", {})
    msg_id = msg_id or ("EG" + ts + str(abs(hash(orders[0]["obr"])) % 1000).zfill(3))
    seg = ["MSH|^~\\&|%s|%s|%s|%s|%s||ORM^O01|%s|P|%s" % (
        h.get("sending_app", "EVERGREEN"), esc(cfg.get("branch", {}).get("name", "")), receiver_app, receiver_fac, ts, msg_id,
        h.get("version", "2.5"))]
    phone = patient.get("mobile", "")
    pid5 = _name_field(patient)
    seg.append("PID|1||%s||%s||%s|%s|||%s||%s||%s" % (
        esc(patient.get("id", "")), pid5, patient.get("birth", ""), patient.get("sex", "O"),
        esc(patient.get("address", "")), (phone + "^PRN^CP^" + patient.get("email", "")) if (phone or patient.get("email")) else "", ""))
    seg.append("PV1|1|O")
    dept_code = {"LAB": "LAB", "XRAY": "CR", "US": "US", "ECG": "ECG", "ECHO": "ECHO", "OTHER": "OTH"}
    for i, o in enumerate(orders, 1):
        seg.append("ORC|NW|%s|%s||||||%s" % (o["obr"], o["obr"], ts))
        seg.append("OBR|%d|%s|%s|%s^%s||%s|%s|||||||||^%s||||||||%s|||%s" % (
            i, o["obr"], o["obr"], esc(o["code"]), esc(o["name"]), ts, ts, esc(o.get("doctor", "")),
            dept_code.get(o["dept"], "OTH"), "^^^^^" + ("S" if o.get("priority") == "STAT" else "R")))
    return "\r".join(seg) + "\r"


HCLAB_SECTIONS = [      # lab section code^name that HCLAB expects in OBR-3 (taken from WEBCIMS files). Edit in config: hl7.hclab_sections
    {"code": "1000", "name": "CLINICAL CHEMISTRY",
     "tests": ["BUN", "CHOL", "CREA", "FBS", "RBS", "HDL", "LDL", "TRIG", "BUA", "VLDL", "SGOT", "SGPT", "AST", "ALT", "ALP", "HBA1C"]},
    {"code": "1003", "name": "HEMATOLOGY", "tests": ["CBC", "PLT", "ESR", "PT", "APTT", "BT", "CT"]},
    {"code": "1006", "name": "THYROID FUNCTION TEST", "tests": ["TSH", "FT3", "FT4", "T3", "T4"]},
]


def _hclab_section(code, name, sections):
    c = (code or "").upper()
    for sec in sections:
        if c in [t.upper() for t in sec.get("tests", [])]:
            return sec["code"], sec["name"]
    n = (name or "").upper()
    for sec in sections:                                   # fall back on the section words in the test name
        if sec["name"].upper() in n:
            return sec["code"], sec["name"]
    return sections[0]["code"], sections[0]["name"]


def hclab_groups(orders, h):
    """[(section code, section name, [orders])] - the tests of one lab section share ONE OBR (OBR-2 = the first order's OBR) in the HCLAB file"""
    sections = h.get("hclab_sections") or HCLAB_SECTIONS
    group = h.get("hclab_group_tests", True)
    groups = []
    for o in orders:
        sc, sn = _hclab_section(o.get("code"), o.get("name"), sections)
        if group:
            for g in groups:
                if g[0] == sc:
                    g[2].append(o)
                    break
            else:
                groups.append((sc, sn, [o]))
        else:
            groups.append((sc, sn, [o]))
    return groups


def build_orm_hclab(patient, orders, cfg):
    """ORM^O01 laid out EXACTLY like the WEBCIMS files HCLAB already accepts (version 2.3, full-length PID / PV1 / ORC,
    tests of one lab section joined with ~ in ONE OBR, 12-digit times, sex 1/2).  Our own layout makes the HCLAB
    converter stop with 'Index was outside the bounds of the array'."""
    h = cfg.get("hl7", {})
    ts = now_ts()[:12]
    sections = h.get("hclab_sections") or HCLAB_SECTIONS
    sexmap = h.get("hclab_sex") or {"M": "1", "F": "2"}
    group = h.get("hclab_group_tests", True)
    seg = ["MSH|^~\\&|%s||||%s||ORM^O01||P|2.3|||" % (h.get("hclab_sending_app", "WEBCIMS"), ts)]
    ph = re.sub(r"\D", "", patient.get("mobile", "") or "")
    ph = ph[2:] if ph.startswith("63") and len(ph) == 12 else ph.lstrip("0")
    contact = ph + "^^^^" + esc(patient.get("email", "")) if (ph or patient.get("email")) else ""
    seg.append("PID|1||%s||%s^%s^%s||%s|%s|||||%s|||||||" % (
        esc(patient.get("id", "")), esc(patient.get("last", "")), esc(patient.get("first", "")),
        esc(patient.get("middle", "")), (patient.get("birth", "") or "")[:8], sexmap.get(patient.get("sex", ""), ""), contact))
    seg.append("PV1||OP|^99^|||^99^|^^||||||||||||")
    seg.append("ORC|NW" + "|" * 16)
    groups = hclab_groups(orders, h)
    for i, (sc, sn, os_) in enumerate(groups, 1):
        tests = "~".join("%s^%s" % (esc(o["code"]), esc(o["name"])) for o in os_)
        stat = any(o.get("priority") == "STAT" for o in os_)
        doc = os_[0].get("doctor", "")
        seg.append("OBR|%d|%s|%s^%s|%s|%s|%s|||||||||%s" % (
            i, os_[0]["obr"], sc, sn, tests, "S" if stat else "R", ts, ("0^" + esc(doc)) if doc else "0^N/A"))
    return "\r".join(seg) + "\r"


def build_ack(text, code="AA", note=""):
    try:
        m = Msg(text)
        sa, sf, ra, rf, cid = m.fld(m.msh, 5), m.fld(m.msh, 6), m.fld(m.msh, 3), m.fld(m.msh, 4), m.control_id
    except ValueError:
        sa = sf = ra = rf = cid = ""
    msh = "MSH|^~\\&|EVERGREEN||%s|%s|%s||ACK|A%s|P|2.5" % (sa, sf, now_ts(), cid or now_ts())
    return msh + "\rMSA|%s|%s|%s\r" % (code, cid, esc(note)[:80])


def mllp(text):
    return b"\x0b" + text.replace("\n", "\r").encode("utf-8", "replace") + b"\x1c\x0d"
