"""Result PDF without any extra package (plain PDF 1.4).  Name of the file = <OBR>.pdf, written to a temporary name and
renamed when complete, so the SMS sender never sees a half-written file.

The look comes from the department's PAPER settings (Settings > Result paper): page size, header with logo (movable /
resizable), background watermark, doctor e-signature (movable), footer.  Images (X-ray / ultrasound pictures) are JPEG.
"""
import os
import re
import struct
import time
from datetime import datetime

from .richtext import html_to_blocks

W = {32: 278, 33: 278, 34: 355, 35: 556, 36: 556, 37: 889, 38: 667, 39: 191, 40: 333, 41: 333, 42: 389, 43: 584, 44: 278,
     45: 333, 46: 278, 47: 278, 58: 278, 59: 278, 60: 584, 61: 584, 62: 584, 63: 556, 64: 1015, 91: 278, 92: 278, 93: 278,
     94: 469, 95: 556, 96: 333, 123: 334, 124: 260, 125: 334, 126: 584}
for c in range(48, 58):
    W[c] = 556
for c, w in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]):
    W[ord(c)] = w
for c, w in zip("abcdefghijklmnopqrstuvwxyz", [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]):
    W[ord(c)] = w

SIZES = {"A4": (595, 842), "Letter": (612, 792), "Legal": (612, 1008), "A5": (420, 595), "Half Letter": (396, 612)}
PAPER_DEFAULT = {
    "size": "A4", "margin": 40, "body_size": 10, "image_cols": 2, "image_height": 190, "repeat_header": False,
    "header": {"show": True, "title": "", "subtitle": "", "lines": [], "title_size": 18, "height": 84, "show_line": True,
               "logo": {"asset": "", "x": 40, "y": 18, "w": 56}, "title_pos": {"x": 104, "y": 26}, "right_lines": []},
    "background": {"asset": "", "opacity": 0.10, "x": 97, "y": 271, "w": 400},
    "signature": {"asset": "", "x": 390, "y": 700, "w": 140}, "signer": {"name": "", "title": "", "license": ""},
    "footer": "", "show_patient_block": True,
    "layout": "classic",                 # 'classic' (lab-style) | 'imaging' (X-ray / ultrasound sheet: patient table, photo, verified-by, radiologist)
    "doc_title": "DIAGNOSTIC IMAGING RESULT", "body_indent": 26, "result_prefix": "",
    "photo": {"show": False, "w": 98, "h": 80},
    "certify": "I certify that I am the person medically examined whose name and picture appear on this result",
    "verified_label": "Verified By:", "show_footer_disclaimer": False, "disclaimer": "",
}


def merge_paper(base, extra):
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge_paper(out[k], v)
        else:
            out[k] = v
    return out


def tw(text, size, bold=False):
    return sum(W.get(ord(c), 556) for c in text) * size / 1000.0 * (1.06 if bold else 1)


def clean(t):
    t = str(t if t is not None else "").replace("\t", "    ")
    t = t.translate({0x2013: "-", 0x2014: "-", 0x2018: "'", 0x2019: "'", 0x201c: '"', 0x201d: '"', 0x2022: "*", 0x2026: "..."})
    return t.encode("cp1252", "replace").decode("cp1252")


def _esc(t):
    return clean(t).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def wrap(text, width, size, bold=False):
    out = []
    for para in clean(text).split("\n"):
        line = ""
        for word in para.split(" "):
            t = (line + " " + word) if line else word
            if tw(t, size, bold) <= width or not line:
                line = t
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


def jpeg_info(b):
    """(width, height, components) of a JPEG, or raise ValueError."""
    if b[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    i = 2
    while i < len(b) - 9:
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", b[i + 5:i + 9])
            return w, h, b[i + 9]
        if m == 0xD8 or 0xD0 <= m <= 0xD7 or m == 0x01:
            i += 2
            continue
        i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    raise ValueError("JPEG size not found")


class Doc:
    def __init__(self, paper):
        self.paper = paper
        self.PW, self.PH = SIZES.get(paper.get("size"), SIZES["A4"])
        self.M = float(paper.get("margin", 40))
        self.pages, self.images, self.gs = [], [], {}
        self.top = self.M
        self.on_new_page = None
        self.new_page()

    # ---- page / drawing primitives. y values are measured from the TOP of the page.
    def new_page(self):
        self.pages.append([])
        self.y = self.top
        if self.on_new_page:
            self.on_new_page(self)

    @property
    def ops(self):
        return self.pages[-1]

    def text(self, x, y, s, size=10, bold=False, gray=0.0, ital=False, rgb=None):
        f = "F4" if bold and ital else "F2" if bold else "F3" if ital else "F1"
        col = ("%.2f %.2f %.2f rg" % rgb) if rgb else ("%.2f g" % gray)
        self.ops.append("BT /%s %.1f Tf %s %.1f %.1f Td (%s) Tj ET" % (f, size, col, x, self.PH - y, _esc(s)))

    def poly(self, pts, gray=0.0):
        """filled polygon, points are (x, y from the top)"""
        path = " ".join("%.1f %.1f %s" % (x, self.PH - y, "m" if i == 0 else "l") for i, (x, y) in enumerate(pts))
        self.ops.append("%.2f g %s f 0 g" % (gray, path))

    def box(self, x, y, w, h, gray=0.55, lw=0.8):
        self.ops.append("%.2f G %.1f w %.1f %.1f %.1f %.1f re S" % (gray, lw, x, self.PH - y - h, w, h))

    def row(self, cells, size=10, indent=0):
        """one table row: cells = list of runs lists. Column widths follow the text length."""
        width = self.PW - 2 * self.M - indent
        texts = ["".join(t for t, _, _ in c).strip() for c in cells]
        nat = [max(22.0, tw(clean(t), size, False) + 12) for t in texts]
        tot = sum(nat)
        if tot <= width:
            w = [n + (width - tot) * n / tot for n in nat]
        else:
            w = [max(24.0, n * width / tot) for n in nat]
            k = width / sum(w)
            w = [x * k for x in w]
        cols = []
        for c, wi in zip(cells, w):
            words = []
            for text, bold, ital in c:
                for wd in re.split(r"(?<=\s)", clean(text)):
                    if wd:
                        words.append((wd, bold, ital))
            lines, cur, cw = [], [], 0.0
            for wd, bd, it in words:
                wl = tw(wd, size, bd)
                if cur and cw + tw(wd.rstrip(), size, bd) > wi - 8:
                    lines.append(cur)
                    cur, cw = [], 0.0
                cur.append((wd, bd, it, wl))
                cw += wl
            lines.append(cur)
            cols.append(lines)
        nl = max(len(c) for c in cols)
        for k in range(nl):
            self.need(size + 4)
            self.y += size + 3.4
            x = self.M + indent
            for c, wi in zip(cols, w):
                if k < len(c):
                    x0 = x + 2
                    for wd, bd, it, wl in c[k]:
                        self.text(x0, self.y, wd.rstrip(), size, bd, ital=it)
                        x0 += wl
                x += wi
        self.y += 1.5

    def line(self, x1, y1, x2, y2, w=0.6, gray=0.7):
        self.ops.append("%.2f G %.1f w %.1f %.1f m %.1f %.1f l S" % (gray, w, x1, self.PH - y1, x2, self.PH - y2))

    def rect(self, x, y, w, h, gray=0.93):
        self.ops.append("%.2f g %.1f %.1f %.1f %.1f re f 0 g" % (gray, x, self.PH - y - h, w, h))

    def image(self, data, x, y, w, h=None, opacity=1.0, max_h=None):
        """Draw a JPEG with its top-left at (x, y), width w (height keeps the shape). Returns the height used."""
        try:
            iw, ih, comp = jpeg_info(data)
        except ValueError:
            return 0
        if comp not in (1, 3):
            return 0
        h = h or w * ih / float(iw)
        if max_h and h > max_h:
            w, h = w * max_h / h, max_h
        idx = len(self.images) + 1
        self.images.append((data, iw, ih, comp))
        gs = ""
        if opacity < 0.999:
            key = round(opacity, 2)
            self.gs.setdefault(key, "GS%d" % (len(self.gs) + 1))
            gs = "/%s gs " % self.gs[key]
        self.ops.append("q %s%.1f 0 0 %.1f %.1f %.1f cm /Im%d Do Q" % (gs, w, h, x, self.PH - y - h, idx))
        return h

    def need(self, h):
        if self.y + h > self.PH - self.M - 24:
            self.new_page()

    def para(self, s, size=10, bold=False, indent=0, gap=3, ital=False):
        for ln in wrap(s, self.PW - 2 * self.M - indent, size, bold):
            self.need(size + gap)
            self.y += size + gap
            self.text(self.M + indent, self.y, ln, size, bold, ital=ital)

    def rich(self, blocks, size=10, indent0=0):
        width = self.PW - 2 * self.M - indent0
        for b in blocks:
            if b["kind"] == "row":
                self.row(b["cells"], size, indent0)
                continue
            sz = size + (3 if b["kind"] == "h" else 0)
            ind = 16 if b["kind"] == "li" else 0
            words = []
            for text, bold, ital in b["runs"]:
                for w in re.split(r"(?<=\s)", clean(text)):
                    if w:
                        words.append((w, bold or b["kind"] == "h", ital))
            if not words:
                self.y += size * 0.9
                continue
            lines, cur, cw = [], [], 0.0
            for w, bd, it in words:
                wl = tw(w, sz, bd)
                if cur and cw + tw(w.rstrip(), sz, bd) > width - ind:
                    lines.append(cur)
                    cur, cw = [], 0.0
                cur.append((w, bd, it, wl))
                cw += wl
            lines.append(cur)
            for k, ln in enumerate(lines):
                self.need(sz + 4)
                self.y += sz + 3.2
                used = sum(x[3] for x in ln) - (tw(" ", sz) if ln and ln[-1][0].endswith(" ") else 0)
                x0 = self.M + indent0 + ind + {"center": (width - ind - used) / 2, "right": width - ind - used}.get(b["align"], 0)
                if k == 0 and b["kind"] == "li":
                    if b["num"]:
                        self.text(self.M + indent0 + 2, self.y, "%d." % b["num"], sz)
                    else:                                    # solid arrow like the printed result sheets
                        yy, xx = self.y - sz * 0.72, self.M + indent0 + 2
                        self.poly([(xx, yy), (xx, yy + sz * 0.62), (xx + sz * 0.62, yy + sz * 0.31)])
                for w, bd, it, wl in ln:
                    self.text(x0, self.y, w.rstrip(), sz, bd, ital=it)
                    x0 += wl
            self.y += 2

    # ---- file
    def save(self, path, footer="", get_asset=None):
        n = len(self.pages)
        imaging = bool(getattr(self, "imaging_footer", None))
        fonts = ["Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique"]
        objs = ["<< /Type /Catalog /Pages 2 0 R >>", None]
        objs += ["<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % f for f in fonts]      # 3..6
        img_ids = {}
        for i, (data, iw, ih, comp) in enumerate(self.images, 1):
            img_ids[i] = len(objs) + 1
            objs.append(("<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>"
                         % (iw, ih, "DeviceRGB" if comp == 3 else "DeviceGray", len(data)), data))
        gs_ids = {}
        for op, name in self.gs.items():
            gs_ids[name] = len(objs) + 1
            objs.append("<< /Type /ExtGState /ca %.2f /CA %.2f >>" % (op, op))
        res = "<< /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R /F4 6 0 R >> /XObject << %s >> /ExtGState << %s >> >>" % (
            " ".join("/Im%d %d 0 R" % (i, o) for i, o in img_ids.items()), " ".join("/%s %d 0 R" % (k, v) for k, v in gs_ids.items()))
        first_page = len(objs) + 1
        kids = " ".join("%d 0 R" % (first_page + 2 * i) for i in range(n))
        objs[1] = "<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, n)
        for i, ops in enumerate(self.pages):
            body = list(ops)
            if imaging:
                body.append("BT /F1 6.5 Tf 0.2 g %.1f 20 Td (%s) Tj ET" % (self.M - 28 if self.M > 30 else self.M, _esc("Page %d of %d" % (i + 1, n))))
                body.append("BT /F1 6.5 Tf 0.2 g %.1f 20 Td (%s) Tj ET" % (self.PW / 2 + 40, _esc(self.imaging_footer)))
                if footer:
                    body.append("BT /F1 6.5 Tf 0.45 g %.1f 32 Td (%s) Tj ET" % (self.M, _esc(footer)))
            else:
                body.append("BT /F1 8 Tf 0.45 g %.1f 24 Td (%s) Tj ET" % (self.M, _esc("%s   Page %d of %d" % (footer, i + 1, n))))
            stream = "\n".join(body).encode("cp1252", "replace")
            objs.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources %s /Contents %d 0 R >>" % (self.PW, self.PH, res, first_page + 2 * i + 1))
            objs.append(("<< /Length %d >>" % len(stream), stream))
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offs = []
        for i, o in enumerate(objs, 1):
            offs.append(len(out))
            out += ("%d 0 obj\n" % i).encode()
            if isinstance(o, tuple):
                out += o[0].encode() + b"\nstream\n" + o[1] + b"\nendstream"
            else:
                out += o.encode("cp1252", "replace")
            out += b"\nendobj\n"
        x = len(out)
        out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode()
        for o in offs:
            out += ("%010d 00000 n \n" % o).encode()
        out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)).encode()
        tmp = path + ".part"
        with open(tmp, "wb") as f:
            f.write(out)
        os.replace(tmp, path)


def _age(birth):
    try:
        b = datetime.strptime(birth[:8], "%Y%m%d").date()
        t = datetime.now().date()
        return str(t.year - b.year - ((t.month, t.day) < (b.month, b.day)))
    except ValueError:
        return ""


def make_result_pdf(path, order, patient, result, paper=None, branch_name="", get_asset=None, dept_name=""):
    """order: orders row; patient: dict; result: {'kind':'lab','obs':[...]} or {'kind':'report','html':..., 'images':[{'id','caption'}]}
    paper: the department's paper settings; get_asset(id) -> JPEG bytes or None."""
    P = merge_paper(PAPER_DEFAULT, paper or {})
    if isinstance(result.get("paper"), dict) and result["paper"]:        # header / background moved or switched off for THIS report only
        P = merge_paper(P, result["paper"])
    get_asset = get_asset or (lambda _i: None)
    if P.get("layout") == "imaging" and result.get("kind") != "lab":
        return _make_imaging_pdf(path, order, patient, result, P, branch_name, get_asset, dept_name)
    H, bg, sg = P["header"], P["background"], P["signature"]
    d = Doc(P)
    d.top = d.M

    def decorate(doc, first=True):
        if bg.get("asset"):
            data = get_asset(bg["asset"])
            if data:
                doc.image(data, bg["x"], bg["y"], bg["w"], opacity=float(bg.get("opacity", 0.1)))
        if H.get("show") and (first or P.get("repeat_header")):
            lg = H.get("logo", {})
            if lg.get("asset"):
                data = get_asset(lg["asset"])
                if data:
                    doc.image(data, lg["x"], lg["y"], lg["w"])
            tp = H.get("title_pos", {"x": 104, "y": 26})
            title = H.get("title") or branch_name or "Hospital"
            doc.text(tp["x"], tp["y"] + H.get("title_size", 18), title, H.get("title_size", 18), True)
            yy = tp["y"] + H.get("title_size", 18) + 14
            for ln in [H.get("subtitle", "")] + list(H.get("lines", [])):
                if ln:
                    doc.text(tp["x"], yy, ln, 9, False, 0.35)
                    yy += 11
            doc.text(doc.PW - doc.M - 120, 28, "OBR No.", 8, False, 0.4)
            doc.text(doc.PW - doc.M - 120, 46, order["obr"], 14, True)
            if H.get("show_line", True):
                doc.line(doc.M, H["height"], doc.PW - doc.M, H["height"], 0.8, 0.55)
            doc.y = max(doc.M, float(H["height"])) + 4
        else:
            doc.y = doc.M
            if not first:
                doc.text(doc.M, doc.M + 6, "OBR No. " + order["obr"], 8, False, 0.4)
                doc.y = doc.M + 14

    state = {"first": True}

    def on_new(doc):
        decorate(doc, state["first"])
        state["first"] = False

    d.on_new_page = on_new
    on_new(d)                                    # the first page was created before the hook existed
    d.pages[0] = d.pages[0][:0]
    state["first"] = True
    d.pages[0] = []
    on_new(d)

    name = " ".join(x for x in (patient.get("first", ""), patient.get("middle", ""), patient.get("last", ""), patient.get("suffix", "")) if x)
    when = datetime.fromtimestamp(order.get("created") or time.time()).strftime("%Y-%m-%d %H:%M")
    age = _age(patient.get("birth", ""))
    if P.get("show_patient_block", True):
        rows = [("Patient", name or "-", "Patient ID", patient.get("id", "-")),
                ("Age / Sex", ((age + " yrs / ") if age else "") + (patient.get("sex", "") or "-"), "Date ordered", when),
                ("Test", order.get("name", ""), "Department", dept_name or order.get("dept", "")),
                ("Requested by", order.get("doctor") or "-", "Priority", order.get("priority", "Routine"))]
        for a, b, c, e in rows:
            d.y += 15
            d.text(d.M, d.y, a, 8, False, 0.45)
            d.text(d.M + 62, d.y, clean(b)[:44], 10, True)
            d.text(d.M + 300, d.y, c, 8, False, 0.45)
            d.text(d.M + 370, d.y, clean(e)[:30], 10, True)
        d.y += 8
        d.line(d.M, d.y, d.PW - d.M, d.y)
        d.y += 4
    bsz = float(P.get("body_size", 10))
    if result.get("kind") == "lab":
        cols = [(d.M, "TEST"), (d.M + 190, "RESULT"), (d.M + 270, "FLAG"), (d.M + 310, "UNIT"), (d.M + 400, "REFERENCE RANGE")]
        d.need(30)
        d.y += 14
        d.rect(d.M - 4, d.y - 11, d.PW - 2 * d.M + 8, 16, 0.9)
        for x, h in cols:
            d.text(x, d.y, h, 8, True, 0.3)
        d.y += 4
        for ob in result.get("obs", []):
            d.need(16)
            d.y += 15
            flag = (ob.get("flag") or "").upper()
            d.text(cols[0][0], d.y, (ob.get("name") or ob.get("code") or "")[:34], bsz)
            d.text(cols[1][0], d.y, str(ob.get("value", ""))[:14], bsz, True)
            d.text(cols[2][0], d.y, "" if flag in ("", "N") else flag, bsz, True)
            d.text(cols[3][0], d.y, (ob.get("unit") or "")[:16], 9, False, 0.3)
            d.text(cols[4][0], d.y, (ob.get("range") or "")[:24], 9, False, 0.3)
            d.line(d.M, d.y + 4, d.PW - d.M, d.y + 4, 0.3, 0.88)
        if result.get("text"):
            d.y += 6
            d.para("Remarks: " + result["text"], 9)
    else:
        blocks = html_to_blocks(result.get("html", ""))
        if not blocks:                                       # older results: findings / impression text
            for title, key in (("FINDINGS", "findings"), ("IMPRESSION", "impression")):
                if (result.get(key) or "").strip():
                    blocks.append({"kind": "p", "runs": [(title, True, False)], "align": "left", "num": None})
                    blocks += html_to_blocks(result[key])
            if not blocks and result.get("text"):
                blocks = html_to_blocks(result["text"])
        d.y += 6
        d.rich(blocks, bsz)
        imgs = [i for i in result.get("images", []) if i.get("id")]
        if imgs:
            cols = max(1, min(4, int(result.get("cols") or P.get("image_cols", 2))))
            gap = 10.0
            cw = (d.PW - 2 * d.M - gap * (cols - 1)) / cols
            ch = float(P.get("image_height", 190))
            d.y += 10
            for k in range(0, len(imgs), cols):
                row = imgs[k:k + cols]
                d.need(ch + 22)
                top, used = d.y, 0
                for j, im in enumerate(row):
                    data = get_asset(im["id"])
                    if data:
                        h = d.image(data, d.M + j * (cw + gap), top, cw, max_h=ch)
                        used = max(used, h)
                        if im.get("caption"):
                            d.text(d.M + j * (cw + gap), top + h + 10, clean(im["caption"])[:60], 8, False, 0.35)
                d.y = top + used + (16 if any(i.get("caption") for i in row) else 8)
    # ---- signature (e-sign) at the position set on the paper; moves below the text if the text reached it
    signer = dict(P.get("signer", {}))
    if result.get("by"):
        signer["name"] = result["by"]
    if result.get("role"):
        signer["title"] = result["role"]
    sig = get_asset(sg["asset"]) if sg.get("asset") else None
    if sig or signer.get("name"):
        sw = float(sg.get("w", 140))
        try:
            iw, ih, _ = jpeg_info(sig) if sig else (1, 1, 3)
        except ValueError:
            sig, iw, ih = None, 1, 1
        sh = sw * ih / iw if sig else 0
        need = sh + 36
        sy, last = float(sg.get("y", 700)), True
        if d.y + 6 > sy or sy + need > d.PH - 30:
            sy = d.y + 10
            if sy + need > d.PH - d.M - 10:
                d.new_page()
                sy = d.y + 10
        sx = min(float(sg.get("x", 390)), d.PW - d.M - sw)
        if sig:
            d.image(sig, sx, sy, sw)
        d.line(sx, sy + sh + 4, sx + sw, sy + sh + 4, 0.6, 0.3)
        d.text(sx, sy + sh + 16, signer.get("name") or "Verified by", 9, True)
        sub = " ".join(x for x in (signer.get("title", ""), ("Lic. " + signer["license"]) if signer.get("license") else "") if x)
        if sub:
            d.text(sx, sy + sh + 27, sub, 8, False, 0.35)
    d.text(d.PW - d.M - 130, d.PH - 40, "Printed " + datetime.now().strftime("%Y-%m-%d %H:%M"), 7, False, 0.5)
    d.save(path, P.get("footer", ""), get_asset)
    return path


def _age_ymd(birth, at=None):
    """30Y5M2D"""
    try:
        b = datetime.strptime(str(birth)[:8], "%Y%m%d").date()
    except ValueError:
        return ""
    t = (at or datetime.now()).date()
    y, m, dd = t.year - b.year, t.month - b.month, t.day - b.day
    if dd < 0:
        m -= 1
        pm = t.month - 1 or 12
        py = t.year if t.month > 1 else t.year - 1
        dd += [31, 29 if py % 4 == 0 and (py % 100 or py % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][pm - 1]
    if m < 0:
        y -= 1
        m += 12
    return "%dY%dM%dD" % (y, m, dd)


def _ampm(dt):
    return "%d:%s%s" % (dt.hour % 12 or 12, dt.strftime("%M:%S"), dt.strftime("%p"))


def result_no(order, prefix=""):
    """CALA-261121-000013  (prefix - date - counter), made from the OBR number 01 261121 0013"""
    o = re.sub(r"\D", "", str(order.get("obr", "")))
    if len(o) >= 10:
        return "%s-%s-%s" % (prefix or o[:2], o[2:8], o[8:].zfill(6))
    return str(order.get("obr", ""))


def _make_imaging_pdf(path, order, patient, result, P, branch_name, get_asset, dept_name):
    """X-ray / ultrasound result sheet: letterhead, patient table, 'DIAGNOSTIC IMAGING RESULT', the typed report (with tables),
    patient photo + certification, 'Verified by' (technologist) and the radiologist's e-signature.  Everything movable /
    switchable in Settings > Result paper, or for one report only from the report window."""
    H, bg, sg = P["header"], P["background"], P["signature"]
    d = Doc(P)
    d.top = d.M
    d.imaging_footer = datetime.now().strftime("%m/%d/%Y") + "     " + _ampm(datetime.now())
    state = {"first": True}

    def decorate(doc, first=True):
        if bg.get("asset"):
            data = get_asset(bg["asset"])
            if data:
                doc.image(data, bg["x"], bg["y"], bg["w"], opacity=float(bg.get("opacity", 0.1)))
        if H.get("show") and (first or P.get("repeat_header")):
            lg = H.get("logo", {})
            if lg.get("asset"):
                data = get_asset(lg["asset"])
                if data:
                    doc.image(data, lg["x"], lg["y"], lg["w"])
            tp = H.get("title_pos", {"x": 104, "y": 26})
            right = [x for x in H.get("right_lines", []) if str(x).strip()]
            avail = (doc.PW - doc.M - 182 if right else doc.PW - doc.M) - tp["x"]
            title = H.get("title") or branch_name or "Hospital"
            size = float(H.get("title_size", 18))
            while size > 8 and tw(clean(title), size, True) > avail:
                size -= 0.5
            doc.text(tp["x"], tp["y"] + size, title, size, True)
            yy = tp["y"] + size + 13
            for k, ln in enumerate([H.get("subtitle", "")] + list(H.get("lines", []))):
                if ln:
                    doc.text(tp["x"], yy, ln, 9 if k == 0 else 8, k > 1, 0.3, ital=k > 0)
                    yy += 11
            if right:
                bx, bw = doc.PW - doc.M - 176, 176.0
                doc.rect(bx, 14, bw, 10 + 9.5 * (1 + sum(len(wrap(clean(x), bw - 10, 6.8)) for x in right[1:])) + 4, 0.93)
                yy = 14 + 12
                doc.text(bx + 6, yy, clean(right[0]), 8.5, True)
                for ln in right[1:]:
                    for part in wrap(clean(ln), bw - 10, 6.8):
                        yy += 9.5
                        doc.text(bx + 6, yy, part, 6.8, False, 0.25)
            if H.get("show_line", True):
                doc.line(doc.M, H["height"], doc.PW - doc.M, H["height"], 0.8, 0.55)
            doc.y = max(doc.M, float(H["height"])) + 4
        else:
            doc.y = doc.M
            if not first:
                doc.text(doc.M, doc.M + 6, "Result No. " + result_no(order, P.get("result_prefix", "")), 8, False, 0.4)
                doc.y = doc.M + 14

    def on_new(doc):
        decorate(doc, state["first"])
        state["first"] = False

    d.on_new_page = on_new
    d.pages[0] = []
    state["first"] = True
    on_new(d)

    # ---- patient table (like the printed sheet)
    last, first, mid = patient.get("last", ""), patient.get("first", ""), patient.get("middle", "")
    pname = (last + ", " + " ".join(x for x in (first, mid) if x) + ((" " + patient["suffix"]) if patient.get("suffix") else "")).strip(", ").upper()
    try:
        b = datetime.strptime(str(patient.get("birth", ""))[:8], "%Y%m%d")
        dob = b.strftime("%m/%d/%Y")
    except ValueError:
        dob = ""
    sex = {"M": "Male", "F": "Female"}.get(str(patient.get("sex", "")).upper()[:1], patient.get("sex", ""))
    t_exam = datetime.fromtimestamp(order.get("created") or time.time())
    t_rep = datetime.now()
    M = d.M
    lab, val = (7.4, 0.35), 8.6
    if P.get("show_patient_block", True):
        y = d.y + 14
        d.text(M, y, "Patient No.:", lab[0], False, lab[1])
        d.text(M + 96, y, "Patient Name", lab[0], False, lab[1])
        d.text(M + 330, y, "Result No:", lab[0], False, lab[1])
        d.text(M + 380, y, result_no(order, P.get("result_prefix", "")), val, True)
        y += 11
        d.text(M, y, clean(patient.get("id", "")), val)
        d.text(M + 96, y, clean(pname)[:46], val)
        d.text(M + 330, y, "TE :", lab[0], False, lab[1])
        d.text(M + 380, y, _ampm(t_exam), val)
        y += 11
        d.text(M + 330, y, "TR :", lab[0], False, lab[1])
        d.text(M + 380, y, _ampm(t_rep), val)
        y += 4
        age = _age_ymd(patient.get("birth", ""), t_exam)
        d.text(M, y + 10, "Age:", lab[0], False, lab[1])
        d.text(M + 22, y + 10, age, val)
        d.text(M + 96, y + 10, "Sex:", lab[0], False, lab[1])
        d.text(M + 117, y + 10, sex, val)
        d.text(M + 188, y + 10, "Date of birth:", lab[0], False, lab[1])
        d.text(M + 238, y + 10, dob, val)
        d.text(M + 330, y + 10, "Contact No.:", lab[0], False, lab[1])
        d.text(M + 380, y + 10, clean(patient.get("mobile", "")), val)
        y += 22
        d.text(M, y, "Address:", lab[0], False, lab[1])
        d.text(M + 40, y, clean(patient.get("address", ""))[:70], val)
        d.text(M + 330, y, "Date:", lab[0], False, lab[1])
        d.text(M + 380, y, t_exam.strftime("%m/%d/%Y ") + _ampm(t_exam), val)
        y += 12
        d.text(M, y, "Requesting Physician:", lab[0], False, lab[1])
        d.text(M + 82, y, clean(order.get("doctor") or ""), val)
        d.y = y + 14
    # ---- title
    title = P.get("doc_title") or "DIAGNOSTIC IMAGING RESULT"
    d.y += 14
    d.text((d.PW - tw(clean(title), 9.5, True)) / 2, d.y + 8, title, 9.5, True)
    d.y += 18

    # ---- the typed report
    blocks = html_to_blocks(result.get("html", ""))
    if not blocks:
        for t_, key in (("FINDINGS:", "findings"), ("IMPRESSION:", "impression")):
            if (result.get(key) or "").strip():
                blocks.append({"kind": "p", "runs": [(t_, True, False)], "align": "left", "num": None})
                blocks += html_to_blocks(result[key])
    bsz = float(P.get("body_size", 10))
    d.rich(blocks, bsz, float(P.get("body_indent", 26)))

    imgs = [i for i in result.get("images", []) if i.get("id")]
    if imgs:
        cols = max(1, min(4, int(result.get("cols") or P.get("image_cols", 2))))
        gap = 10.0
        cw = (d.PW - 2 * d.M - gap * (cols - 1)) / cols
        ch = float(P.get("image_height", 190))
        d.y += 10
        for k in range(0, len(imgs), cols):
            row = imgs[k:k + cols]
            d.need(ch + 22)
            top, used = d.y, 0
            for j, im in enumerate(row):
                data = get_asset(im["id"])
                if data:
                    h = d.image(data, d.M + j * (cw + gap), top, cw, max_h=ch)
                    used = max(used, h)
                    if im.get("caption"):
                        d.text(d.M + j * (cw + gap), top + h + 10, clean(im["caption"])[:60], 8, False, 0.35)
            d.y = top + used + (16 if any(i.get("caption") for i in row) else 8)

    # ---- bottom zone: photo + certification, signature line, verified by, radiologist
    ph = P.get("photo", {})
    show_photo = bool(ph.get("show")) and bool(result.get("photo") or ph.get("force"))
    zone = 300 if show_photo else 118
    if d.y + 14 + zone > d.PH - 24:
        d.new_page()
    z = max(d.y + 14, d.PH - zone - 24)
    x0 = d.M + 28
    if show_photo:
        pw_, phh = float(ph.get("w", 98)), float(ph.get("h", 80))
        d.box(x0, z, pw_ + 6, phh + 6, 0.2, 1.0)
        data = get_asset(result["photo"]) if result.get("photo") else None
        if data:
            d.image(data, x0 + 3, z + 3, pw_, max_h=phh)
        cy = z + phh + 6 + 14
        for part in wrap(clean(P.get("certify", "")), 230, 6.4):
            d.text(x0 - 6, cy, '"' + part if part == wrap(clean(P.get("certify", "")), 230, 6.4)[0] else part, 6.4, False, ital=True, rgb=(0.1, 0.2, 0.55))
            cy += 8
        sy = cy + 28
        d.line(x0 - 6, sy, x0 + 205, sy, 0.8, 0.0)
        d.text(x0 + 70, sy + 11, "Signature", 7.5, False, 0.1)
        z2 = sy + 22
    else:
        z2 = z
    ver = dict(result.get("verified_by") or {})
    if not ver.get("name") and result.get("by"):
        ver = {"name": result["by"], "title": result.get("role", ""), "license": ""}
    yy = max(z2 + 6, d.PH - 118)
    if ver.get("name"):
        d.text(d.M, yy, clean(P.get("verified_label", "Verified By:")), 7.5, False, 0.15)
        d.text(d.M, yy + 22, clean(ver["name"]).upper(), 8, False)
        if ver.get("license"):
            d.text(d.M, yy + 31, "Lic. No.:" + clean(ver["license"]), 7, False, 0.2)
        if ver.get("title"):
            d.text(d.M + 6, yy + 40, clean(ver["title"]), 7, False, 0.2)
    rd = dict(P.get("signer", {}))
    rd.update({k: v for k, v in (result.get("reader") or {}).items() if v})
    sig_id = (result.get("reader") or {}).get("sig_asset") or sg.get("asset")
    sig = get_asset(sig_id) if sig_id else None
    if rd.get("name") or sig:
        bw = 235.0
        sx = min(float(sg.get("x", 330)), d.PW - d.M - bw)
        sw = float(sg.get("w", 140))
        top = yy - 6
        if sig:
            try:
                iw, ih, _ = jpeg_info(sig)
                sh = sw * ih / iw
            except ValueError:
                sh = 0
            top = max(z2 - 4, yy + 26 - sh - 4)
            d.image(sig, sx + (bw - sw) / 2, top, sw)
            nm_y = top + sh + 12
        else:
            nm_y = yy + 30
        nm = clean(rd.get("name", "")).upper()
        d.text(sx + (bw - tw(nm, 10, True)) / 2, nm_y, nm, 10, True)
        sub = clean(rd.get("title", ""))
        if sub:
            d.text(sx + (bw - tw(sub, 7.5)) / 2, nm_y + 10, sub, 7.5, False, 0.15)
        if rd.get("license"):
            lic = "Lic. No. " + clean(rd["license"])
            d.text(sx + (bw - tw(lic, 7)) / 2, nm_y + 19, lic, 7, False, 0.3)
    if P.get("show_footer_disclaimer") and P.get("disclaimer"):
        for k, part in enumerate(wrap(clean(P["disclaimer"]), d.PW - 2 * d.M, 6)):
            d.text(d.M, d.PH - 40 + k * 7, part, 6, False, 0.4, ital=True)
    d.save(path, P.get("footer", ""), get_asset)
    return path


def safe_name(obr):
    return re.sub(r"[^A-Za-z0-9._-]", "_", obr) + ".pdf"
