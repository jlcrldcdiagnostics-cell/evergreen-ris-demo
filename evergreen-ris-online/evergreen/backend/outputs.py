"""EXTRA output paths.  The normal folders (Settings > HL7 & PDF folders) stay exactly as they are and the HL7 files keep the same format.
On top of them you can add as many extra places as you want; every order HL7 file and / or every result PDF is ALSO copied there:
    outputs.hl7_paths   [{name, path, enabled, depts}]   a copy of every order file written to HL7_OUT   (depts '' = all, 'LAB' = laboratory only)
    outputs.pdf_paths   [{name, path, enabled, depts}]   a copy of every result PDF  (<OBR>.pdf)
A path that cannot be written never stops the charge: the error is written to the HL7 monitor and the other paths still get their copy."""
import os
import time
from pathlib import Path


def entries(cfg, kind, dept=""):
    out = []
    for e in (cfg.get("outputs.%s_paths" % kind, []) or []):
        p = str(e.get("path", "")).strip().strip('"')
        if not p or e.get("enabled", True) is False:
            continue
        d = str(e.get("depts", "") or "").strip().upper()
        if d and dept and d != dept:
            continue
        out.append({"name": str(e.get("name", "")).strip() or p, "path": p})
    return out


def check(path):
    """Can this PC create the folder and write into it?"""
    raw = str(path or "").strip().strip('"')
    if not raw:
        return {"ok": False, "error": "Type a path first."}
    p = Path(raw)
    try:
        p.mkdir(parents=True, exist_ok=True)
        t = p / (".evergreen_test_%d.tmp" % int(time.time() * 1000))
        t.write_text("ok", encoding="utf-8")
        os.remove(t)
        return {"ok": True}
    except OSError as e:
        return {"ok": False, "error": "Cannot write to this path: %s" % e}
