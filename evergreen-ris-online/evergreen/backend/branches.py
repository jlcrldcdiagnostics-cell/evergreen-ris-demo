"""Branches (LDC CALAMBA CITY = CALA ...).

The list lives in Settings > Branches.  Whoever signs in picks the branch they work for; that branch decides
  * the patient number      CALA 261121 0007   (code + yymmdd + daily counter)  = PID-3 of every HL7 message
  * the charge number       CALA2611210013     = name of the HL7 order file, and  CALA-261121-0013 on the charge slip
  * the 2-digit id in front of every OBR number (its place in the list, 01, 02 ...) so two branches never clash
  * the name printed on the charge slip, the result sheets and the SMS
"""
import re

DEFAULT_BRANCHES = [
    {"name": "LDC CALAMBA CITY", "code": "CALA"},
    {"name": "LDC INFANTA", "code": "INFA"},
    {"name": "LDC JP CALAMBA BRANCH", "code": "JP"},
    {"name": "LDC LOS BAÑOS", "code": "LOSB"},
    {"name": "LDC NAGCARLAN", "code": "NAGC"},
    {"name": "LDC PASIG CITY", "code": "PASI"},
    {"name": "LDC SINILOAN", "code": "SINI"},
    {"name": "LDC STA CRUZ", "code": "STAC"},
    {"name": "LDC STA ROSA (TAGAPO)", "code": "STAR"},
    {"name": "LDC STA ROSA (DILA)", "code": "DILA"},
    {"name": "LDC TANAUAN CITY", "code": "TANA"},
]


def clean_code(c):
    return re.sub(r"[^A-Z0-9]", "", str(c or "").upper())[:6]


def listing(cfg):
    """[{id, name, code}] - id is the 2-digit place in the list, kept stable because new branches are added at the END"""
    out, seen = [], set()
    for i, b in enumerate(cfg.get("branches", []) or DEFAULT_BRANCHES):
        code = clean_code(b.get("code"))
        if not code or code in seen or not str(b.get("name", "")).strip():
            continue
        seen.add(code)
        out.append({"id": "%02d" % (i + 1), "name": str(b["name"]).strip(), "code": code})
    return out


def default_code(cfg):
    c = clean_code(cfg.get("branch.code", ""))
    lst = listing(cfg)
    return c if any(b["code"] == c for b in lst) else (lst[0]["code"] if lst else "")


def resolve(cfg, code=None):
    """the branch a signed-in person works for; falls back to this PC's own branch (Settings > Branches)"""
    lst = listing(cfg)
    code = clean_code(code) or default_code(cfg)
    for b in lst:
        if b["code"] == code:
            return b
    return {"id": str(cfg.get("branch.id", "01")), "name": cfg.get("branch.name", ""), "code": clean_code(cfg.get("branch.code", ""))}


def by_id(cfg, bid):
    for b in listing(cfg):
        if b["id"] == str(bid):
            return b
    return None
