"""FOREIGN HL7: messages written by other systems (WEBCIMS, ...) whose layout is not ours.

How it works
  1. The sender is recognised from MSH-3 / MSH-4 (or the profile named in Settings).
  2. The profile (design/foreign_profiles.json) lists, for every piece of information we need, the places to look
     ("PID-3", "PID-2", "OBR-4.2" ...). The first place with a value wins.
  3. The result is the SAME dictionary the standard reader returns, so the rest of the app does not care where an
     order came from.
Edit design/foreign_profiles.json to teach the app a new system - no code change needed.
"""
import json
import re

from . import hl7_standard as S
from .config import DESIGN_DIR

_cache = {"mtime": 0, "data": None}


def profiles():
    p = DESIGN_DIR / "foreign_profiles.json"
    try:
        mt = p.stat().st_mtime
        if _cache["data"] is None or mt != _cache["mtime"]:
            _cache["data"], _cache["mtime"] = json.loads(p.read_text(encoding="utf-8")), mt
    except (OSError, ValueError):
        _cache["data"] = _cache["data"] or {"GENERIC": {"match": [], "fields": {}}}
    return {k: v for k, v in _cache["data"].items() if isinstance(v, dict)}


def pick_profile(msg, wanted="AUTO"):
    P = profiles()
    if wanted and wanted.upper() != "AUTO" and wanted in P:
        return wanted, P[wanted]
    ident = (msg.sender + " " + msg.facility).upper()
    for name, prof in P.items():
        if any(k.upper() in ident for k in prof.get("match", [])):
            return name, prof
    return "GENERIC", P.get("GENERIC", {"fields": {}})


def _get(msg, ref, current_obr=None):
    """ref like 'PID-5', 'OBR-4.2', 'OBR-4.1.1' -> text"""
    m = re.fullmatch(r"([A-Z0-9]{3})-(\d+)(?:\.(\d+))?(?:\.(\d+))?", ref.strip())
    if not m:
        return ""
    seg, n, c, s = m.group(1), int(m.group(2)), int(m.group(3) or 0), int(m.group(4) or 0)
    f = current_obr if (seg == "OBR" and current_obr is not None) else msg.first(seg)
    return msg.fld(f, n, c, s) if f else ""


def _first(msg, refs, obr=None):
    if isinstance(refs, str):
        refs = [refs]
    for r in refs or []:
        v = _get(msg, r, obr)
        if v:
            return v
    return ""


def split_name(value, order="AUTO"):
    """'DELA CRUZ, MARIA S' | 'DELA CRUZ^MARIA^S' | 'MARIA S DELA CRUZ' -> (last, first, middle, suffix)"""
    v = (value or "").strip()
    suffix = ""
    if v.startswith("^") and "," in v:               # family part empty, whole name sits in the 2nd component
        v = v.lstrip("^").replace("^", " ").strip()
    if "^" in v:
        p = [x.strip() for x in v.split("^")] + ["", "", "", ""]
        last, first, mid, suffix = p[0], p[1], p[2], p[3] if len(p) > 3 else ""
        if order == "GIVEN_FIRST":
            last, first = first, last
        return last, first, mid, suffix
    if "," in v:
        last, rest = [x.strip() for x in v.split(",", 1)]
        parts = rest.split()
        sfx = [w for w in parts if w.upper().strip(".") in ("JR", "SR", "II", "III", "IV")]
        parts = [w for w in parts if w not in sfx]
        return last, parts[0] if parts else "", " ".join(parts[1:]), " ".join(sfx)
    parts = v.split()
    if len(parts) == 1:
        return parts[0], "", "", ""
    sfx = [w for w in parts if w.upper().strip(".") in ("JR", "SR", "II", "III", "IV")]
    parts = [w for w in parts if w not in sfx]
    if order == "LAST_FIRST":
        return parts[0], " ".join(parts[1:2]), " ".join(parts[2:]), " ".join(sfx)
    return parts[-1], parts[0], " ".join(parts[1:-1]), " ".join(sfx)


def _patient(msg, F):
    last, first, mid, sfx = split_name(_first(msg, F.get("name", ["PID-5"])), F.get("name_order", "AUTO"))
    mob = ""
    for ref in F.get("mobile", ["PID-13", "PID-14"]):
        for rep in (msg.first(ref[:3]) or [""] * 20)[int(ref.split("-")[1]):int(ref.split("-")[1]) + 1]:
            for part in re.split(r"[\^~]", rep):
                mob = mob or S.norm_mobile(part)
    em = ""
    blob = " ".join(" ".join(f) for n, f in msg.segs if n == "PID")
    mm = re.search(r"[^\s@^|~]+@[^\s@^|~]+\.[^\s@^|~]+", blob)
    if mm:
        em = mm.group(0)
    return {"id": _first(msg, F.get("patient_id", ["PID-3.1", "PID-2.1", "PID-4.1"])),
            "last": last, "first": first, "middle": mid, "suffix": sfx,
            "birth": S.hl7_date(_first(msg, F.get("birth", ["PID-7"]))),
            "sex": S.norm_sex(_first(msg, F.get("sex", ["PID-8"]))), "mobile": mob, "email": em,
            "address": _first(msg, F.get("address", ["PID-11.1"]))}


def parse(text, services=None, wanted="AUTO"):
    """Foreign order or result -> same shape as hl7_standard.parse_order / parse_result, plus 'profile'."""
    msg = S.Msg(text)
    pname, prof = pick_profile(msg, wanted)
    F = prof.get("fields", {})
    typ = msg.type
    pat = _patient(msg, F)
    if typ.startswith("ORU"):
        r = S.parse_result(text)
        r["patient"] = pat if pat.get("id") or pat.get("last") else r["patient"]
        r["profile"], r["foreign"] = pname, True
        return r
    obr_segs = msg.all("OBR")
    orders = []
    orc_list = msg.all("ORC")
    for i, f in enumerate(obr_segs):
        tests = []
        for ref in F.get("test", ["OBR-4"]):
            seg = ref[:3]
            if seg == "OBR":
                tests = S._tests(msg, f) if ref == "OBR-4" else [(_get(msg, ref, f), _get(msg, ref, f))]
            else:
                vals = [msg.fld(x, int(ref.split("-")[1].split(".")[0]), int(ref.split(".")[1]) if "." in ref else 0)
                        for x in msg.all(seg)]
                tests = [(v, v) for v in vals if v]
            tests = [t for t in tests if t[0] or t[1]]
            if tests:
                break
        code = tests[0][0] if tests else ""
        name = ", ".join(t[1] for t in tests) or code
        orc = orc_list[i] if i < len(orc_list) else (orc_list[0] if orc_list else None)
        ext = _first(msg, F.get("obr", ["OBR-2.1", "OBR-3.1"]), f) or (msg.fld(orc, 2, 1) if orc else "") or (msg.fld(orc, 3, 1) if orc else "")
        hint = _first(msg, F.get("dept", ["OBR-24", "FT1-13"]), f)
        pri = (_first(msg, F.get("priority", ["OBR-5", "OBR-27.6"]), f)).upper()
        doc = _first(msg, F.get("doctor", ["OBR-16.3", "PV1-7.3"]), f)
        doc2 = _first(msg, F.get("doctor_first", ["OBR-16.2", "PV1-7.2"]), f)
        full = _first(msg, F.get("doctor_full", []), f)      # sender puts the whole name in one component
        if full:
            doc, doc2 = "", full
        price = None
        try:
            price = float(_first(msg, F.get("price", ["FT1-11.1"])) or 0) or None
        except ValueError:
            pass
        orders.append({"placer": ext, "filler": "", "code": code, "name": name, "tests": [t[1] for t in tests],
                       "dept": S.guess_dept(code, name, hint, services),
                       "priority": "STAT" if ("STAT" in pri or pri == "S") else "Routine",
                       "doctor": (doc2 + " " + doc).strip(), "when": _first(msg, F.get("when", ["OBR-7", "OBR-6"]), f),
                       "price": price})
    if not orders:                                   # some systems send only FT1 / ORC lines
        for f in msg.all("FT1"):
            code, name = msg.fld(f, 7, 1), msg.fld(f, 7, 2) or msg.fld(f, 7, 1)
            if code or name:
                orders.append({"placer": msg.fld(f, 2), "filler": "", "code": code, "name": name, "tests": [name],
                               "dept": S.guess_dept(code, name, msg.fld(f, 13), services), "priority": "Routine",
                               "doctor": "", "when": msg.fld(f, 4), "price": None})
    if not orders:
        raise ValueError("foreign message has no test (no OBR / FT1) we can use")
    return {"kind": "ORDER", "control_id": msg.control_id, "sender": msg.sender, "facility": msg.facility,
            "patient": pat, "orders": orders, "profile": pname, "foreign": True}
