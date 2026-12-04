"""HCLAB result PDFs.

HCLAB (through the Rhumba HL7 middleware) leaves ONE PDF per OBR in a folder, named by the OBR number, e.g. 80005506.pdf.
The result HL7 also carries the path in PID-9:  file:////192.168.0.120/hcini/pdf/80005506.pdf

This module finds those files (Settings > HL7 & PDF folders > "HCLAB result PDF folders"), so Evergreen can
  * attach HCLAB's own PDF to every lab order of the patient (not only to one),
  * print / open all the PDFs of one patient or one charge together (merged into one file).
"""
import re
from pathlib import Path


DEFAULT_PATHS = [r"C:\hcini\PDF"]           # where HCLAB / hcini leaves the PDFs on the HCLAB PC


def entries(cfg):
    """[{name, path, enabled}] - the paths in Settings. Strings (older versions) are accepted. With nothing set, C:\\hcini\\PDF is used if it exists."""
    raw = cfg.get("lab.pdf_folders", []) or []
    if isinstance(raw, str):
        raw = raw.splitlines()
    out = []
    for x in raw:
        if isinstance(x, dict):
            path, name, on = str(x.get("path", "")).strip().strip('"'), str(x.get("name", "")).strip(), x.get("enabled", True) is not False
        else:
            path, name, on = str(x).strip().strip('"'), "", True
        if path and all(path.lower() != e["path"].lower() for e in out):
            out.append({"name": name or path, "path": path, "enabled": on})
    if not out:
        for d in DEFAULT_PATHS:
            try:
                if Path(d).is_dir():
                    out.append({"name": "HCLAB (this PC)", "path": d, "enabled": True})
            except OSError:
                pass
    return out


def folders(cfg):
    return [e["path"] for e in entries(cfg) if e["enabled"]]


def check(path):
    """is this path reachable, and how many PDFs are in it?  (a Tailscale path such as \\\\100.64.0.5\\hcini\\PDF is just as good)"""
    try:
        p = Path(str(path).strip().strip('"'))
        if not p.is_dir():
            return {"ok": False, "count": 0, "error": "This folder cannot be reached from this PC. Check the path, the sharing and (for another branch) that Tailscale is connected."}
        n = sum(1 for f in p.iterdir() if f.is_file() and f.suffix.lower() == ".pdf")
        return {"ok": True, "count": n, "error": ""}
    except OSError as e:
        return {"ok": False, "count": 0, "error": str(e)}


def link_to_paths(link):
    """file:////192.168.0.120/hcini/pdf/80005506.pdf  ->  [\\\\192.168.0.120\\hcini\\pdf\\80005506.pdf, //192.168.0.120/hcini/pdf/80005506.pdf]"""
    if not link:
        return []
    t = re.sub(r"^file:/*", "", link.strip(), flags=re.I).replace("%20", " ")
    if re.match(r"^[A-Za-z]:", t):                 # file:///C:/folder/x.pdf
        return [t]
    return ["\\\\" + t.replace("/", "\\"), "//" + t]


def _scan(folder, idx, label, depth=1):
    try:
        for p in Path(folder).iterdir():
            if p.is_file() and p.suffix.lower() == ".pdf":
                old = idx.get(p.stem)
                if old is None or p.stat().st_mtime >= old[0].stat().st_mtime:
                    idx[p.stem] = (p, label)
            elif p.is_dir() and depth > 0:
                _scan(p, idx, label, depth - 1)
    except OSError:
        pass


def index_full(cfg):
    """{stem: (Path, folder name)} of every PDF in the enabled folders and their sub-folders (newest wins)"""
    idx = {}
    for e in entries(cfg):
        if e["enabled"]:
            _scan(e["path"], idx, e["name"])
    return idx


def index(cfg):
    """{stem: Path}"""
    return {k: v[0] for k, v in index_full(cfg).items()}


def find(keys, idx, link=""):
    """the PDF of one order: by any of its numbers, else by the path HCLAB wrote in PID-9"""
    keys = [str(k or "").strip() for k in keys if str(k or "").strip()]
    for k in keys:
        if k in idx:
            return idx[k]
    for k in keys:                                  # '012611220001_CBC.pdf', 'PADILLA 012611220001.pdf' ...
        if len(k) >= 8:
            for stem, p in idx.items():
                if k in stem:
                    return p
    for cand in link_to_paths(link):
        try:
            p = Path(cand)
            if p.is_file():
                return p
        except OSError:
            pass
    stem = Path(re.sub(r"[\\/]+$", "", (link or "").replace("\\", "/"))).stem
    return idx.get(stem) if stem else None


def merge(paths):
    """several PDFs -> one (bytes).  Needs the 'pypdf' package (installed by INSTALL.bat / UPDATE.bat)."""
    try:
        from pypdf import PdfWriter                           # noqa: PLC0415
    except ImportError:
        raise ValueError("To print all the PDFs together the program 'pypdf' must be installed. Run UPDATE.bat once more "
                         "(needs internet), or print the PDFs one by one.")
    import io
    w = PdfWriter()
    n = 0
    for p in paths:
        try:
            w.append(str(p))
            n += 1
        except Exception:                                      # noqa: BLE001 - one broken file must not stop the others
            continue
    if not n:
        raise ValueError("No readable PDF found.")
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()
