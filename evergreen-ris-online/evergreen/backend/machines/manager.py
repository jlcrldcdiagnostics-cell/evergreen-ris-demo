"""Starts / stops everything that talks to machines, and sends orders to them.

Settings > Machines lists the devices. For each one:
  mode          what happens
  mllp_client   we SEND the order (HL7 over TCP) to host:port  (HCLAB, LIS)
  astm_server   the analyzer connects to US on `port` (Sysmex XN/XS over LAN); host query is answered with the order
  astm_serial   the analyzer is on a COM port (needs pyserial)
  dicom         X-ray / ultrasound: they ask us for the worklist (needs pynetdicom)
  folder        we write the order file into folder_out and read results / PDFs from folder_in
Results from any of them come back to engine.ingest_result() and end as <OBR>.pdf.
"""
import json
import re
import threading
import time
from pathlib import Path

from .. import hl7_foreign, hl7_standard as S
from . import astm, dicom, mllp


class Machines:
    def __init__(self, engine, cfg, db):
        self.E, self.cfg, self.db = engine, cfg, db
        self.mwl = None              # the MwlLink (set by app.build)
        self.listeners = {}          # key -> (label, object)
        self.errors = {}
        self.lock = threading.RLock()
        engine.hooks.append(self._on_event)

    # ------------------------------------------------------------ start / stop
    def start(self):
        with self.lock:
            self.stop()
            li = self.cfg.get("listener", {})
            if li.get("enabled"):
                self._try("mllp", "HL7 listener (MLLP) :%s" % li.get("port"),
                          lambda: mllp.MllpServer(li.get("host", "0.0.0.0"), li["port"], self._on_mllp))
            for m in self.cfg.get("machines", []):
                if not m.get("enabled"):
                    continue
                mid = m["id"]
                if m["mode"] == "astm_server" and m.get("port"):
                    self._try(mid, "%s ASTM :%s" % (m["name"], m["port"]),
                              lambda m=m: astm.AstmListener(m.get("host") or "0.0.0.0", m["port"], self._on_astm_results, self._on_astm_query))
                elif m["mode"] == "astm_serial" and m.get("com"):
                    self._try(mid, "%s ASTM %s" % (m["name"], m["com"]),
                              lambda m=m: astm.AstmSerial(m["com"], m.get("baud", 9600), self._on_astm_results, self._on_astm_query))
            d = self.cfg.get("dicom", {})
            if d.get("enabled"):
                if not dicom.available():
                    self.errors["dicom"] = "pynetdicom is not installed (pip install pynetdicom). Use the folder way meanwhile."
                else:
                    allowed = [m["ae_title"] for m in self.cfg.get("machines", []) if m.get("enabled") and m["mode"] == "dicom" and m.get("ae_title")]
                    self._try("dicom", "DICOM worklist :%s (AE %s)" % (d.get("port"), d.get("ae_title")), lambda: self._dicom(d, allowed))

    def _dicom(self, d, allowed):
        wl = not (self.mwl and self.mwl.enabled)          # the MWL server answers the worklist; we only keep receiving pictures
        s = dicom.DicomServer(d.get("ae_title", "EVERGREEN"), d.get("port", 11113),
                              lambda: self.E.orders(limit=500), self.cfg.folder("dicom_in") if "dicom_in" in self.cfg.data["folders"] else self.cfg.folder("results_in") / "DICOM",
                              lambda acc, st: self.E.set_status(acc, st) if self.E.order(acc) and self.E.order(acc)["status"] in ("Pending", "Sent") else None, allowed, worklist=wl)
        s.start()
        return s

    def _try(self, key, label, make):
        try:
            self.listeners[key] = (label, make())
            self.errors.pop(key, None)
        except Exception as e:                           # noqa: BLE001 - port busy, package missing ...
            self.errors[key] = "%s: %s" % (label, e)

    def stop(self):
        for _, (_, obj) in list(self.listeners.items()):
            try:
                obj.stop()
            except Exception:                            # noqa: BLE001
                pass
        self.listeners.clear()

    def status(self):
        out = [{"key": k, "label": l, "state": "listening"} for k, (l, _) in self.listeners.items()]
        out += [{"key": k, "label": v, "state": "error"} for k, v in self.errors.items()]
        return out

    # ------------------------------------------------------------ incoming
    def _kind_for(self, text):
        try:
            m = S.Msg(text)
            name, _ = hl7_foreign.pick_profile(m)
            return "foreign" if name != "GENERIC" and not m.sender.startswith("EVERGREEN") else "standard"
        except ValueError:
            return "standard"

    def _on_mllp(self, text, ip):
        """One message on the network port. Always keep a copy file (the archive) so nothing is lost."""
        kind = self._kind_for(text)
        arch = self.cfg.folder("foreign_archive" if kind == "foreign" else "results_archive")
        try:
            m = S.Msg(text)
            tag = re.sub(r"[^A-Za-z0-9]", "", m.control_id)[:20] or "msg"
            typ = m.type.replace("^", "_")
        except ValueError:
            tag, typ = "bad", "X"
        name = "MLLP_%s_%s_%s.hl7" % (time.strftime("%Y%m%d%H%M%S"), typ, tag)
        try:
            detail, renum = self.E.process_text(text, kind, name)
        except Exception as e:                           # noqa: BLE001
            self.db.hl7_log("IN", "MLLP", name, "ERROR", "%s from %s" % (e, ip))
            return False, str(e)
        try:
            (arch / name).write_text(text, encoding="utf-8")
        except OSError:
            pass
        self.db.hl7_log("IN", "MLLP", name, "OK", "%s (from %s)" % (detail, ip))
        return True, detail

    def _on_astm_results(self, data):
        got, missed = self.E.ingest_result(data, "ASTM")
        self.db.hl7_log("IN", "ASTM", data.get("sender", "analyzer"), "OK" if got else "UNMATCHED",
                        "%d result(s) -> PDF%s" % (len(got), ("; no order for " + ", ".join(missed)) if missed else ""))

    def _on_astm_query(self, sample_id):
        o = self.E.order(sample_id)
        if not o or o["status"] == "Cancelled":
            self.db.hl7_log("IN", "ASTM-Q", sample_id, "UNMATCHED", "analyzer asked for a sample with no order")
            return None
        tests = [t.strip() for t in re.split(r"[,;]", o["name"])] if o["dept"] == "LAB" else [o["code"]]
        if o["dept"] == "LAB" and o["code"]:
            tests = [o["code"]]
        self.E.set_status(sample_id, "Sent") if o["status"] == "Pending" else None
        self.db.hl7_log("OUT", "ASTM-Q", sample_id, "OK", "order sent to analyzer")
        return astm.order_records(sample_id, o["patient"], tests)

    # ------------------------------------------------------------ outgoing
    def _on_event(self, event, order):
        if event != "order":
            return
        threading.Thread(target=self.send_order, args=(order,), daemon=True).start()

    def machines_for(self, dept):
        return [m for m in self.cfg.get("machines", []) if m.get("enabled") and dept in m.get("depts", [])]

    def send_order(self, order, force=False, machine_id=""):
        """Give the order to the machine(s) of its department. Returns a message for the screen."""
        results = []
        if self.mwl and self.mwl.enabled and order["dept"] in ("XRAY", "US") and not machine_id:
            return self.mwl.push_now(order)              # X-ray / ultrasound get their worklist from the MWL server
        for m in self.machines_for(order["dept"]):
            if machine_id and m["id"] != machine_id:
                continue
            if not (m.get("auto_send") or force):
                continue
            orm = S.build_orm(order["patient"], [order], self.cfg.data, "HCLAB" if order["dept"] == "LAB" else "RIS", m.get("vendor") or "")
            try:
                if m["mode"] == "mllp_client":
                    ack = mllp.send_mllp(m["host"], m["port"], orm)
                    ok = mllp.ack_ok(ack) or not ack
                    results.append("%s: %s" % (m["name"], "sent" if ok else "refused: " + ack[:80]))
                elif m["mode"] == "folder" and m.get("folder_out"):
                    p = Path(m["folder_out"])
                    p.mkdir(parents=True, exist_ok=True)
                    self.E._write(p / (order["obr"] + ".hl7"), orm)
                    ok = True
                    results.append("%s: file written" % m["name"])
                else:
                    ok = True                            # astm / dicom machines ask for the order themselves
                    results.append("%s: waits for the machine to ask (worklist / host query)" % m["name"])
                if ok and order["status"] == "Pending":
                    self.E.set_status(order["obr"], "Sent")
                self.db.hl7_log("OUT", "ORM", order["obr"], "OK" if ok else "ERROR", results[-1])
            except Exception as e:                       # noqa: BLE001
                results.append("%s: %s" % (m["name"], e))
                self.db.hl7_log("OUT", "ORM", order["obr"], "ERROR", results[-1])
        return "; ".join(results) or "No enabled machine for this department (Settings > Machines)."

    # ------------------------------------------------------------ machine folders (ECG PDFs, result files)
    def poll_folders(self):
        settle = float(self.cfg.get("hl7.settle_seconds", 2))
        n = 0
        mlist = [dict(x) for x in self.cfg.get("machines", [])]
        for key, dept, nm in (("ecg.pdf_folder", "ECG", "ECG folder"), ("ecg.echo_pdf_folder", "ECHO", "2D Echo folder")):
            if (self.cfg.get(key, "") or "").strip():              # "pathing": the PDF folder set in Settings > HL7 & PDF folders
                mlist.append({"id": "path-" + dept, "name": nm, "enabled": True, "folder_in": self.cfg.get(key).strip(), "depts": [dept], "mode": "folder"})
        for m in mlist:
            if not (m.get("enabled") and m.get("folder_in")):
                continue
            fi = Path(m["folder_in"])
            if not fi.is_dir():
                continue
            for p in sorted(fi.iterdir()):
                try:
                    if not p.is_file() or time.time() - p.stat().st_mtime < settle:
                        continue
                except OSError:
                    continue
                n += self._take(m, p)
        return n

    def _take(self, m, p):
        done = p.parent / "done"
        try:
            low = p.suffix.lower()
            if low == ".pdf":
                obr = self._match_obr(p.stem, m)
                if not obr:
                    return 0
                self.E.attach_pdf(obr, p)
            elif low in (".hl7", ".txt", ".oru", ".msg"):
                ok, _ = self.E.process_file(p, "result")
                return 1 if ok else 0
            else:
                return 0
            self.E._move(p, done)
            return 1
        except Exception as e:                           # noqa: BLE001
            self.db.hl7_log("IN", "MACHINE", p.name, "ERROR", e)
            self.E._move(p, p.parent / "error", str(e))
            return 0

    def _match_obr(self, stem, m):
        """The file name holds the OBR number (best), or the patient id."""
        for tok in re.findall(r"[A-Za-z0-9]{6,}", stem):
            if self.E.order(tok):
                return tok
        depts = m.get("depts", ["ECG"])
        words = [w for w in re.findall(r"[a-z]{2,}", stem.lower()) if w not in ("pdf", "ecg", "echo", "ekg", "report", "result")]
        if len(words) >= 2:                                  # "DELA CRUZ JUAN.pdf"  /  "JUAN_DELA_CRUZ_ECG.pdf"
            rows = self.db.all("SELECT obr,patient FROM orders WHERE dept IN (%s) AND status IN ('Pending','Sent','In progress') ORDER BY id DESC" % ",".join("?" * len(depts)), tuple(depts))
            for r in rows:
                try:
                    pt = json.loads(r["patient"] or "{}")
                except ValueError:
                    continue
                have = set(re.findall(r"[a-z]{2,}", (" ".join(str(pt.get(k, "")) for k in ("last", "first", "middle"))).lower()))
                if have and set(words) >= {w for w in have if len(w) > 2}:
                    return r["obr"]
        for tok in re.findall(r"[A-Za-z0-9]{3,}", stem):
            r = self.db.one("SELECT obr FROM orders WHERE patient_id=? AND dept IN (%s) AND status IN ('Pending','Sent','In progress') "
                            "ORDER BY id DESC" % ",".join("?" * len(m.get("depts", ["ECG"]))), (tok, *m.get("depts", ["ECG"])))
            if r:
                return r["obr"]
        return ""

    # ------------------------------------------------------------ "Test connection"
    def test(self, m):
        mode = m.get("mode")
        try:
            if mode == "folder":
                bad = [k for k in ("folder_out", "folder_in") if m.get(k) and not Path(m[k]).is_dir()]
                if bad:
                    return False, "Folder not found: " + ", ".join(m[k] for k in bad)
                return True, "Folders are reachable." if (m.get("folder_in") or m.get("folder_out")) else "No folder is set yet."
            if mode in ("astm_serial",) or (mode == "serial"):
                import serial.tools.list_ports as lp          # noqa: PLC0415
                ports = [p.device for p in lp.comports()]
                if m.get("com") in ports:
                    return True, "%s is present on this computer." % m["com"]
                return False, "%s not found. Ports seen: %s" % (m.get("com") or "(none chosen)", ", ".join(ports) or "none")
            if mode == "dicom":
                return dicom.echo(m["host"], m["port"], m.get("ae_title", ""), self.cfg.get("dicom.ae_title", "EVERGREEN"))
            if mode == "astm_server":
                st = [s for s in self.status() if s["key"] == m["id"]]
                if st and st[0]["state"] == "listening":
                    return True, "Listening on port %s. Point the analyzer's host IP/port here." % m["port"]
                return False, "Not listening. Tick Enabled, save, and press Apply."
            return dicom.tcp_check(m["host"], m["port"], m.get("name", "machine"))
        except ImportError:
            return False, "pyserial is not installed (pip install pyserial)."
        except Exception as e:                                # noqa: BLE001
            return False, str(e)
