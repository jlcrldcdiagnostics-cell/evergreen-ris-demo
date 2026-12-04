"""Excel files with NOTHING to install: write_xlsx() makes a real .xlsx (bold header, widths, frozen first row) and
read_table() reads the first sheet of an .xlsx (or a .csv) back into rows.  Only the Python standard library."""
import csv
import io
import re
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _col(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _sheet_xml(rows, bold_rows, widths):
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">']
    out.append('<sheetViews><sheetView workbookViewId="0"><pane ySplit="%d" topLeftCell="A%d" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>' % (bold_rows, bold_rows + 1) if bold_rows else "<sheetViews><sheetView workbookViewId=\"0\"/></sheetViews>")
    n = max([len(r) for r in rows] + [1])
    out.append("<cols>" + "".join('<col min="%d" max="%d" width="%s" customWidth="1"/>' % (i + 1, i + 1, (widths[i] if i < len(widths) else 14)) for i in range(n)) + "</cols>")
    out.append("<sheetData>")
    for ri, row in enumerate(rows):
        out.append('<row r="%d">' % (ri + 1))
        for ci, v in enumerate(row):
            ref, st = "%s%d" % (_col(ci), ri + 1), (' s="1"' if ri < bold_rows else "")
            if v is None or v == "":
                if st:
                    out.append('<c r="%s"%s/>' % (ref, st))
            elif isinstance(v, bool):
                out.append('<c r="%s"%s t="inlineStr"><is><t>%s</t></is></c>' % (ref, st, "Yes" if v else "No"))
            elif isinstance(v, (int, float)):
                out.append('<c r="%s"%s><v>%s</v></c>' % (ref, st, repr(float(v)) if isinstance(v, float) else v))
            else:
                out.append('<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, st, escape(_BAD.sub("", str(v)))))
        out.append("</row>")
    out.append("</sheetData></worksheet>")
    return "".join(out)


def write_xlsx(sheets):
    """sheets = [{"name": "Stock", "rows": [[...], ...], "header_rows": 1, "widths": [12, 30, ...]}]  ->  bytes of the .xlsx"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1) for i in range(len(sheets)))
                   + "</Types>")
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        names, used = [], set()
        for i, sh in enumerate(sheets):
            nm = re.sub(r"[\[\]\*\?/\\:]", " ", str(sh.get("name") or "Sheet%d" % (i + 1)))[:31].strip() or "Sheet%d" % (i + 1)
            while nm.lower() in used:
                nm = (nm[:28] + " %d" % (i + 1))[:31]
            used.add(nm.lower())
            names.append(nm)
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(n, {'"': "&quot;"}), i + 1, i + 1) for i, n in enumerate(names)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1) for i in range(len(sheets)))
                   + '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' % (len(sheets) + 1))
        z.writestr("xl/styles.xml", '<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                   '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
                   '<fill><patternFill patternType="solid"><fgColor rgb="FFDDEFEC"/></patternFill></fill></fills>'
                   '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
                   '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                   '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>'
                   '</styleSheet>')
        for i, sh in enumerate(sheets):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), _sheet_xml(sh.get("rows") or [], int(sh.get("header_rows", 1)), sh.get("widths") or []))
    return buf.getvalue()


def _cell_index(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref or "A").group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _read_xlsx(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(NS + "si"):
            shared.append("".join(t.text or "" for t in si.iter(NS + "t")))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    first = next(iter(wb.iter(NS + "sheet")))
    rid = first.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    target = (rels.get(rid) or "worksheets/sheet1.xml").lstrip("/")
    path = target if target.startswith("xl/") else "xl/" + target
    rows = []
    for row in ET.fromstring(z.read(path)).iter(NS + "row"):
        cells = {}
        for c in row.iter(NS + "c"):
            t, v = c.get("t"), c.find(NS + "v")
            if t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(NS + "t"))
            elif v is None or v.text is None:
                val = ""
            elif t == "s":
                val = shared[int(v.text)] if int(v.text) < len(shared) else ""
            elif t in ("str", "e"):
                val = v.text
            elif t == "b":
                val = "TRUE" if v.text == "1" else "FALSE"
            else:
                try:
                    f = float(v.text)
                    val = int(f) if f == int(f) and abs(f) < 1e15 else f
                except ValueError:
                    val = v.text
            cells[_cell_index(c.get("r"))] = val
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
        else:
            rows.append([])
    return rows


def read_table(data, filename=""):
    """first sheet of an .xlsx, or a .csv (comma / semicolon / tab), as a list of rows (a list of values)"""
    if data[:2] == b"PK":
        try:
            return _read_xlsx(data)
        except (KeyError, ET.ParseError, zipfile.BadZipFile) as e:
            raise ValueError("This Excel file could not be read (%s). Save it again as .xlsx or .csv." % e)
    if data[:4] == b"\xd0\xcf\x11\xe0":
        raise ValueError("This is an old .xls file. In Excel choose Save As > Excel Workbook (.xlsx) or CSV, then import that file.")
    txt = data.decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(txt[:4000], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [r for r in csv.reader(io.StringIO(txt), dialect)]
