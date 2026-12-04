"""Settings and folder layout.  All paths live here so nothing else hard-codes a folder.

settings.json (in the data folder) is merged over DEFAULTS, so a new version can add
keys without breaking an old install.
"""
import copy
import json
import os
import sys
import threading
from pathlib import Path

VERSION = "1.0.0"
BUILD = "3.9"          # the screen and the program must be the same build (the sign-in screen warns when they are not)
APP_DIR = Path(__file__).resolve().parent.parent          # .../evergreen
UI_DIR = APP_DIR / "ui"
DESIGN_DIR = APP_DIR / "design"
IS_WIN = os.name == "nt"


def data_dir() -> Path:
    env = os.environ.get("EVERGREEN_HOME")
    marker = APP_DIR / "data_path.txt"                    # written by the installer when the program is not in C:\Evergreen
    if not env and marker.exists():
        env = marker.read_text(encoding="utf-8").strip() or None
    if env:
        p = Path(env)
    elif IS_WIN:
        p = Path(os.environ.get("EVERGREEN_DATA", r"C:\Evergreen\data"))
    else:
        p = Path.home() / "EvergreenData"
    p.mkdir(parents=True, exist_ok=True)
    return p


def default_root() -> str:
    # The LDC SMS Sender watches C:\HL7SharedFolder\backup_orders by default, so we use the same place.
    return r"C:\HL7SharedFolder" if IS_WIN else str(data_dir() / "HL7SharedFolder")


IMAGING = ("XRAY", "US")        # the departments of the RIS edition (X-ray and ultrasound)

DEFAULTS = {
    "edition": "ris",                # "ris" = X-ray + ultrasound only (this package) | "full" = laboratory, ECG, echo, send out, HR, supply too
    "mwl": {                         # the MWL (modality worklist) server that the X-ray / ultrasound machines ask for their patients
        "enabled": False, "url": "http://127.0.0.1:8770", "token": "",
        "sync_days": 3,              # every minute all open exams of the last N days are sent again (a safety net)
        "timeout": 5,
    },
    "branch": {
        "id": "01",                  # 2 digits, goes in front of every OBR number: no clash between branches
        "name": "LDC CALAMBA CITY",  # the branch of THIS computer (people can pick another one when they sign in)
        "code": "CALA",              # short code: patient number CALA2611210007, charge slip CALA-261121-0013, result CALA-261121-000013
        "role": "standalone",        # standalone | branch (pushes to central) | central (accepts branches)
        "central_url": "",           # e.g. http://100.64.0.1:8765  (Tailscale / VPN / LAN)
        "token": "",                 # shared secret between branches
        "sync_minutes": 2,
        "sync_enabled": False,
    },
    "branches": [],                  # empty = the 11 LDC branches in branches.py; Settings > Branches edits this list
    "charging": {
        "discounts": [{"name": "Senior Citizen", "pct": 20, "id_required": True, "min_age": 60}, {"name": "PWD", "pct": 20, "id_required": True, "min_age": 0}],
        "hmo": [],                   # Hmo / Company drop-down
        "guarantors": [],            # Guarantor drop-down (who pays when the patient does not)
        "methods": ["Cash", "GCash", "Bank"],
        "expense_categories": ["Supplies", "Utilities", "Salary / allowance", "Transportation", "Meals", "Maintenance", "Send-out test fee", "Other"],
        "allow_pay_later": True,     # the cashier may tick "Pay later" and collect the balance afterwards (Charging > Unpaid)
    },
    "smtp": {"host": "", "port": 587, "user": "", "password": "", "from": "", "tls": True, "security": "starttls", "verify": True},     # e-mail for 'Forgot password'
    "server": {"host": "127.0.0.1", "port": 8765, "lan": False},
    "auth": {"require_login": False, "user": "Septiannisa", "password_hash": "", "salt": ""},
    "folders": {
        "root": default_root(),
        # Relative names are placed under root. Write a full path (C:\...) to put one anywhere else.
        "hl7_in": "HL7_IN",                         # 1. standard HL7 orders are READ here
        "hl7_archive": "backup_orders",             # 2. ...and moved here when done (the LDC SMS Sender reads this one)
        "hl7_error": "HL7_ERROR",
        "hl7_out": "HL7_OUT",                       # orders we write for machines / HCLAB that use files
        "foreign_in": "FOREIGN_HL7",                # 3. HL7 from other systems (WEBCIMS ...) is READ here
        "foreign_archive": "FOREIGN_HL7_ARCHIVE",   # ...and moved here when done
        "foreign_error": "FOREIGN_HL7_ERROR",
        "results_in": "RESULTS_IN",                 # HL7 / ASTM result files from machines
        "results_archive": "RESULTS_ARCHIVE",
        "pdf": "PDF_RESULTS",                       # 4. result PDFs, named <OBR>.pdf
    },
    "hl7": {
        "sending_app": "EVERGREEN",
        "sending_facility": "EVERGREEN",
        "version": "2.5",
        "poll_seconds": 3,
        "settle_seconds": 2,         # a file must be this old before we read it (still being copied otherwise)
        "write_out_orders": True,    # write an ORM file into HL7_OUT for every charge
        "archive_standard_orders": True,
        "foreign_default_profile": "AUTO",
        "hclab_style": "webcims",    # LAB files in HL7_OUT: 'webcims' = same layout as WEBCIMS (what HCLAB reads) | 'standard'
        "hclab_sending_app": "WEBCIMS",
        "hclab_group_tests": True,   # one OBR per lab section, tests joined with ~ (like WEBCIMS)
    },
    "lab": {
        # Where HCLAB / the Rhumba middleware leaves the result PDFs (one file per OBR, e.g. 80005506.pdf).  One folder per line.
        # A network path works too (for example \\\\192.168.0.120\\hcini\\pdf); this PC must be able to open it.
        "pdf_folders": [],           # [{name, path, enabled}] - edited in Laboratory > HCLAB PDFs > Paths. Empty = C:\\hcini\\PDF when it exists
        "use_source_pdf": True,      # print HCLAB's own PDF of every OBR instead of making a new one
        "poll_seconds": 6,
    },
    "outputs": {                     # EXTRA places that also get a copy (the normal folders stay as they are) - Settings > HL7 & PDF folders
        "hl7_paths": [],             # [{name, path, enabled, depts}]  copy of every order HL7 file (same format)
        "pdf_paths": [],             # [{name, path, enabled, depts}]  copy of every result PDF
    },
    "sendout": {
        "auto_receive": True,        # the receiving branch puts a new batch into HCLAB (HL7) by itself; False = the lab presses Receive
        "local_path": "",            # extra folder that gets the batch files (.hl7 + .csv) when a batch is submitted; empty = <HL7 root>\\SENDOUT only
        "default_receiver": "",      # branch code that is pre-selected as the receiving branch (empty = the one used last)
        "paid_only": True,           # only paid / guarantor charges can be sent out
    },
    "ecg": {"pdf_folder": "", "echo_pdf_folder": ""},
    "templates": {"US": [], "XRAY": []},     # report templates you saved yourself (the ready-made ones are in design/)
    "obr": {"digits": 4},            # width of the daily counter; widens by itself when a day passes 9999
    "pdf": {"title": "Evergreen Hospital", "subtitle": "Result Report", "footer": "Computer generated result."},
    "listener": {"enabled": True, "host": "0.0.0.0", "port": 2575},   # MLLP / ASTM listener for HCLAB and machines
    "machines": [
        {"id": "xray1", "name": "X-ray (DR)", "type": "X-ray", "vendor": "", "model": "",
         "mode": "dicom", "host": "192.168.1.50", "port": 104, "com": "", "baud": 9600,
         "ae_title": "XRAY1", "folder_out": "", "folder_in": "", "depts": ["XRAY"], "auto_send": False, "enabled": False},
        {"id": "us1", "name": "Ultrasound", "type": "Ultrasound", "vendor": "", "model": "",
         "mode": "dicom", "host": "192.168.1.51", "port": 104, "com": "", "baud": 9600,
         "ae_title": "US1", "folder_out": "", "folder_in": "", "depts": ["US"], "auto_send": False, "enabled": False},
    ],
    "dicom": {"enabled": False, "ae_title": "EVERGREEN", "port": 11113},      # pictures (C-STORE) only when the MWL server is used; port 11112 belongs to the MWL server
    "paper": {"lab": {}, "ecg": {},
              "xray": {"layout": "imaging", "doc_title": "DIAGNOSTIC IMAGING RESULT", "photo": {"show": True},
                       "header": {"title_size": 14, "lines": ["We Help Make Quality Healthcare More Affordable"], "right_lines": []}},
              "us": {"layout": "imaging", "doc_title": "DIAGNOSTIC IMAGING REPORT", "photo": {"show": False},
                     "header": {"title_size": 14, "lines": ["We Help Make Quality Healthcare More Affordable"], "right_lines": []}}},          # Settings > Result paper: one design per department (see pdf_result.PAPER_DEFAULT)
    "receipt": {"title": "", "lines": ["", ""], "footer": "Thank you! Keep the OBR numbers for your results.", "logo": "", "logo_w": 60, "width_mm": 80,
                "show_cashier": True, "show_obr": True, "show_package": True},
    "barcode": {"width_mm": 50, "height_mm": 25, "logo": "", "show_logo": True, "show_name": True, "show_code": True, "bar_height": 40, "title": ""},
    "sms": {
        "enabled": False,
        "demo": True,                # demo = nothing is sent, only logged (turn off once the modem works)
        "port": "", "baud": 9600, "pin": "", "delay_seconds": 5,
        "mode": 1,                   # 1 = one SMS when ALL tests of the charge are done, 2 = one SMS per test
        "wait_minutes": 0,
        "local_prefix": "09",
        "msg_all": ("Good day! Your results ({tests}) are ready. You may now claim them at "
                    "{branch}. Thank you! This is an auto-generated message. Please do not reply."),
        "msg_one": ("Good day! Your {test} result (No. {obr}) is ready. You may claim it at {branch}. "
                    "Thank you! This is an auto-generated message. Please do not reply."),
    },
}


def _merge(base, extra):
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


class Settings:
    def __init__(self, path=None):
        self.lock = threading.RLock()
        self.path = Path(path) if path else data_dir() / "settings.json"
        self.data = copy.deepcopy(DEFAULTS)
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                _merge(self.data, saved)
                if "edition" not in saved:               # an installation from before the RIS edition keeps every department
                    self.data["edition"] = "full"
                    self.save()
            except (OSError, ValueError):
                pass
        else:
            self.save()
        if os.environ.get("EVERGREEN_EDITION"):                # used by the tests (and by anybody who wants to try the full edition once)
            self.data["edition"] = os.environ["EVERGREEN_EDITION"]

    def save(self):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)

    def edition(self):
        return "full" if str(self.data.get("edition", "ris")).lower() == "full" else "ris"

    def is_ris(self):
        return self.edition() == "ris"

    def get(self, dotted, default=None):
        cur = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def update(self, patch: dict):
        with self.lock:
            old_pw = self.data.get("smtp", {}).get("password", "")
            old_mwl = self.data.get("mwl", {}).get("token", "")
            _merge(self.data, patch)
            for key in ("machines", "branches"):          # lists replace, not merge
                if key in patch:
                    self.data[key] = patch[key]
            mw = patch.get("mwl")
            if isinstance(mw, dict) and mw.get("token") == "••••":          # the screen never knew the token: keep it
                self.data["mwl"]["token"] = old_mwl
            sm = patch.get("smtp")
            if isinstance(sm, dict) and sm.get("password") == "••••":       # the browser never knew the password: keep it
                self.data["smtp"]["password"] = old_pw
            self.save()

    # ---- folders
    def folder(self, name: str, create=True) -> Path:
        f = self.data["folders"]
        raw = f.get(name, name)
        p = Path(raw)
        if not (p.is_absolute() or (IS_WIN and len(raw) > 1 and raw[1] == ":")):
            p = Path(f["root"]) / raw
        if create:
            try:
                p.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        return p

    def all_folders(self):
        return {k: str(self.folder(k)) for k in self.data["folders"] if k != "root"}

    def limited(self):
        """What a non-admin screen may know (receipt / paper designs / branch name)."""
        d = self.data
        return {"branch": {"id": d["branch"]["id"], "name": d["branch"]["name"], "code": d["branch"].get("code", "")}, "charging": d["charging"], "receipt": d["receipt"], "barcode": d["barcode"], "paper": d["paper"], "folders": {}}

    def public(self):
        """Settings for the browser: never sends the password hash or the branch token."""
        d = copy.deepcopy(self.data)
        d["auth"] = {"require_login": d["auth"]["require_login"], "user": d["auth"]["user"]}
        d["branch"]["token"] = "••••" if d["branch"].get("token") else ""
        d["smtp"]["password"] = "••••" if d["smtp"].get("password") else ""
        d["mwl"]["token"] = "••••" if d["mwl"].get("token") else ""
        from .branches import listing                      # noqa: PLC0415
        d["branches"] = listing(self)
        return d
