"""DICOM for X-ray and ultrasound machines (needs:  pip install pynetdicom).
  Worklist (C-FIND)  the machine asks for today's patients -> answered from our orders (accession = OBR number)
  Store (C-STORE)    the machine sends images -> saved in the DICOM_IN folder
  MPPS               the machine says exam started / done -> order status
  Echo (C-ECHO)      "Test connection" button
Without pynetdicom the rest of the app still works (use the folder / CSV way of the machine instead).
"""
import hashlib
import os
import re
import socket
from datetime import datetime
from pathlib import Path

MOD = {"XRAY": "DX", "US": "US", "ECG": "ECG"}


def available():
    try:
        import pynetdicom  # noqa: F401
        return True
    except ImportError:
        return False


def worklist_items(orders, modality="", patient_id=""):
    out, today = [], datetime.now().strftime("%Y%m%d")
    for o in orders:
        mod = MOD.get(o["dept"])
        if not mod or o["status"] not in ("Pending", "Sent", "In progress"):
            continue
        if modality and modality != "*" and modality not in (mod, "CR", "DR" if mod == "DX" else mod):
            continue
        p = o["patient"]
        if patient_id and patient_id != p.get("id"):
            continue
        name = "^".join([p.get("last", ""), p.get("first", ""), p.get("middle", ""), "", p.get("suffix", "")]).rstrip("^")
        out.append({"PatientName": name, "PatientID": p.get("id", ""), "PatientBirthDate": p.get("birth", ""),
                    "PatientSex": p.get("sex", "O"), "AccessionNumber": o["obr"], "RequestedProcedureID": o["obr"],
                    "RequestedProcedureDescription": o["name"], "ReferringPhysicianName": (o.get("doctor") or "").replace("Dr. ", ""),
                    "Modality": mod, "ScheduledProcedureStepID": o["obr"], "ScheduledProcedureStepDescription": o["name"],
                    "ScheduledProcedureStepStartDate": today, "ScheduledProcedureStepStartTime": "000000"})
    return out


def _dataset(it):
    from pydicom.dataset import Dataset
    ds = Dataset()
    for k in ("PatientName", "PatientID", "PatientBirthDate", "PatientSex", "AccessionNumber", "RequestedProcedureID",
              "RequestedProcedureDescription", "ReferringPhysicianName"):
        setattr(ds, k, it[k])
    ds.StudyInstanceUID = "2.25.%d" % int(hashlib.md5(it["AccessionNumber"].encode()).hexdigest(), 16)
    step = Dataset()
    for k in ("Modality", "ScheduledProcedureStepID", "ScheduledProcedureStepDescription", "ScheduledProcedureStepStartDate",
              "ScheduledProcedureStepStartTime"):
        setattr(step, k, it[k])
    step.ScheduledStationAETitle = ""
    ds.ScheduledProcedureStepSequence = [step]
    return ds


def _t(x):
    return x.decode("ascii", "replace").strip() if isinstance(x, bytes) else str(x).strip()


class DicomServer:
    def __init__(self, ae_title, port, get_orders, inbox, on_status, allowed=(), worklist=True):
        self.ae_title, self.port, self.get_orders, self.inbox, self.on_status = ae_title, int(port), get_orders, Path(inbox), on_status
        self.allowed, self.server, self.mpps, self.worklist = list(allowed), None, {}, worklist

    def start(self):
        from pynetdicom import AE, evt, StoragePresentationContexts, ALL_TRANSFER_SYNTAXES
        from pynetdicom.sop_class import Verification, ModalityWorklistInformationFind, ModalityPerformedProcedureStep
        ae = AE(ae_title=self.ae_title)
        if self.allowed:
            ae.require_calling_aet = self.allowed
        ae.add_supported_context(Verification)
        if self.worklist:                                  # with the MWL server in use these two belong to IT, not to us
            ae.add_supported_context(ModalityWorklistInformationFind)
            ae.add_supported_context(ModalityPerformedProcedureStep)
        for cx in StoragePresentationContexts:
            ae.add_supported_context(cx.abstract_syntax, ALL_TRANSFER_SYNTAXES)

        def on_find(event):
            ident, mod = event.identifier, ""
            try:
                mod = _t(ident.ScheduledProcedureStepSequence[0].Modality)
            except Exception:                      # noqa: BLE001
                pass
            for it in worklist_items(self.get_orders(), mod, _t(getattr(ident, "PatientID", ""))):
                if event.is_cancelled:
                    yield 0xFE00, None
                    return
                yield 0xFF00, _dataset(it)

        def on_store(event):
            ds = event.dataset
            ds.file_meta = event.file_meta
            self.inbox.mkdir(parents=True, exist_ok=True)
            acc = re.sub(r"[^A-Za-z0-9]", "", _t(getattr(ds, "AccessionNumber", ""))) or "noacc"
            uid = re.sub(r"[^0-9.]", "", _t(getattr(ds, "SOPInstanceUID", "")))[:64] or datetime.now().strftime("%H%M%S%f")
            path = self.inbox / ("%s_%s.dcm" % (acc, uid))
            tmp = str(path) + ".part"
            try:
                ds.save_as(tmp, enforce_file_format=True)
            except TypeError:
                ds.save_as(tmp, write_like_original=False)
            os.replace(tmp, path)
            self.on_status(_t(getattr(ds, "AccessionNumber", "")), "In progress")
            return 0x0000

        def on_n_create(event):
            attr, acc = event.attribute_list, ""
            try:
                acc = _t(attr.ScheduledStepAttributesSequence[0].AccessionNumber)
            except Exception:                      # noqa: BLE001
                pass
            self.mpps[_t(event.request.AffectedSOPInstanceUID)] = acc
            if acc:
                self.on_status(acc, "In progress")
            return 0x0000, attr

        def on_n_set(event):
            return 0x0000, event.modification_list

        self.server = ae.start_server(("0.0.0.0", self.port), block=False, evt_handlers=[
            (evt.EVT_C_ECHO, lambda e: 0x0000), (evt.EVT_C_STORE, on_store)] +
            ([(evt.EVT_C_FIND, on_find), (evt.EVT_N_CREATE, on_n_create), (evt.EVT_N_SET, on_n_set)] if self.worklist else []))

    def stop(self):
        if self.server:
            try:
                self.server.shutdown()
            finally:
                self.server = None


def echo(host, port, called_ae, calling_ae="EVERGREEN"):
    """(ok, message). Real DICOM echo with pynetdicom, plain TCP check without it."""
    if not available():
        return tcp_check(host, port, "DICOM (install pynetdicom for a full echo)")
    from pynetdicom import AE
    from pynetdicom.sop_class import Verification
    ae = AE(ae_title=calling_ae)
    ae.add_requested_context(Verification)
    assoc = ae.associate(host, int(port), ae_title=called_ae)
    if not assoc.is_established:
        return False, "Could not connect to %s:%s with AE Title %s. Check IP, port and AE Title on both sides." % (host, port, called_ae)
    st = assoc.send_c_echo()
    assoc.release()
    ok = bool(st) and st.Status == 0x0000
    return ok, "Connected, the machine answered." if ok else "Connected but the machine did not answer the test."


def tcp_check(host, port, label="machine"):
    try:
        with socket.create_connection((host, int(port)), timeout=4):
            return True, "Connected to %s at %s:%s." % (label, host, port)
    except (OSError, ValueError) as e:
        return False, "Cannot reach %s:%s (%s). Check the IP address, the port and the cable / network." % (host, port, e)
