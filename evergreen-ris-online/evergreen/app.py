"""Evergreen launcher:  python -m evergreen   (the Desktop shortcut runs this).

Starts, in this order: settings -> database -> engine -> machine listeners -> SMS -> branch sync -> folder watcher -> web server,
then opens the window. Close the window and the program keeps running in the background (tray-less); run the shortcut again to
open the window, or "Stop-Evergreen.bat" to stop it.
"""
import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

from .backend import server
from .backend.config import APP_DIR, DESIGN_DIR, VERSION, Settings, data_dir
from .backend.database import DB
from .backend.engine import Engine
from .backend.machines.manager import Machines
from .backend.mwl import MwlLink
from .backend.sms import SmsAutomation
from .backend.supply import Supply
from .backend.sync import SyncWorker


def build(settings_path=None, db_path=None):
    cfg = Settings(settings_path)
    cfg.all_folders()
    db = DB(db_path or data_dir() / "evergreen.db")
    eng = Engine(db, cfg)
    mac = Machines(eng, cfg, db)
    sms = SmsAutomation(eng, cfg, db)
    syn = SyncWorker(db, cfg)
    eng.hooks.append(lambda ev, o: sms.tick() if ev == "result" else None)
    sup = Supply(db, cfg)                                    # supplies used by a test are taken out of the stock by themselves
    eng.hooks.append(sup.on_event)
    first = not db.one("SELECT 1 FROM kv WHERE key='eg-patients#empty'") and not db.one("SELECT 1 FROM records WHERE coll='eg-patients'")
    if first and not os.environ.get("EVERGREEN_DEMO"):
        # a clean start: empty lists (the design would otherwise fill itself with sample patients)
        for k, v in (("eg-patients", "[]"), ("eg-doctors", "[]"), ("eg-appointments", "[]"), ("eg-schedule", "[]"),
                     ("eg-reports", "[]"), ("eg-inventory", '{"items":[],"tx":[]}')):
            db.kv_set(k, v, str(cfg.get("branch.id")))
    if not db.one("SELECT 1 FROM kv WHERE key='eg-brand'"):
        try:                                                 # first start: colours / name come from design/design.json
            brand = json.loads((DESIGN_DIR / "design.json").read_text(encoding="utf-8"))["brand"]
            db.kv_set("eg-brand", json.dumps(brand), str(cfg.get("branch.id")))
        except (OSError, ValueError, KeyError):
            pass
    app = AppRuntime(cfg, db, eng, mac, sms, syn)
    link = MwlLink(eng, cfg, db)                             # the worklist server for the X-ray / ultrasound machines
    app.mwl = mac.mwl = app.rt.mwl = link
    return app


class Runtime:
    def __init__(self, cfg, db, eng, mac, sms, syn):
        self.cfg, self.db, self.eng, self.mac, self.sms, self.syn = cfg, db, eng, mac, sms, syn
        self.stop = threading.Event()

    def loop(self):
        last_sms = 0
        last_pdf = 0
        last_bday = 0
        last_so = 0
        while not self.stop.is_set():
            try:
                self.eng.scan()
                self.mac.poll_folders()
                self.mwl.tick()
                if time.time() - last_bday > 600:
                    last_bday = time.time()
                    self.birthday_tick()
                if not self.cfg.is_ris() and time.time() - last_pdf > float(self.cfg.get("lab.poll_seconds", 6)):
                    last_pdf = time.time()
                    self.eng.poll_lab_pdfs()
                if not self.cfg.is_ris() and time.time() - last_so > 4:
                    last_so = time.time()
                    self.sendout.tick()
                if time.time() - last_sms > 10:
                    last_sms = time.time()
                    self.sms.tick()
            except Exception as e:                           # noqa: BLE001 - the watcher must never die
                logging.exception("watcher: %s", e)
            self.stop.wait(max(1, float(self.cfg.get("hl7.poll_seconds", 3))))


class AppRuntime(server.App):
    def __init__(self, cfg, db, eng, mac, sms, syn):
        super().__init__(cfg, db, eng, mac, sms, syn)
        self.rt = Runtime(cfg, db, eng, mac, sms, syn)
        self.rt.sendout = self.sendout


def find_browser():
    cands = []
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LocalAppData", "")):
            cands += [os.path.join(base, p) for p in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")]
    else:
        cands = [shutil.which(x) or "" for x in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")]
    return next((c for c in cands if c and os.path.exists(c)), "")


def open_window(url):
    try:
        import webview                                       # optional: pip install pywebview
        webview.create_window("Evergreen Hospital", url, width=1360, height=860)
        try:                                                 # keep the cookies between runs: closing the window must not sign anybody out
            webview.start(private_mode=False, storage_path=str(data_dir() / "webview_profile"))
        except TypeError:                                    # an older pywebview without these options
            webview.start()
        return True
    except Exception:                                        # noqa: BLE001
        pass
    b = find_browser()
    if b:
        prof = str(data_dir() / "window_profile")
        subprocess.Popen([b, "--app=" + url, "--user-data-dir=" + prof, "--window-size=1360,860", "--no-first-run"])
        return False
    webbrowser.open(url)
    return False


def _port_free(host, port):
    import socket
    s = socket.socket()
    try:
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-window", action="store_true")
    ap.add_argument("--port", type=int)
    ap.add_argument("--stop", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(filename=str(data_dir() / "evergreen.log"), level=logging.INFO, format="%(asctime)s %(message)s")
    cfg0 = Settings()
    port = a.port or int(cfg0.get("server.port", 8765))
    url = "http://127.0.0.1:%d/" % port
    try:                                                     # already running? just open the window
        with urllib.request.urlopen(url + "api/ping", timeout=2) as r:
            if b"Evergreen" in r.read():
                if a.stop:
                    urllib.request.urlopen(urllib.request.Request(url + "api/shutdown", data=b"{}", method="POST"), timeout=3)
                    print("Evergreen stopped.")
                    return
                if not a.no_window:
                    open_window(url)
                return
    except OSError:
        if a.stop:
            return
    app = build()
    cfg = app.cfg
    host = "0.0.0.0" if cfg.get("server.lan") else "127.0.0.1"
    try:
        srv = server.serve(app, host, port)
    except OSError as e:                                     # another program (for example the LDC SMS Sender) already uses this port
        free = next((q for q in range(port + 1, port + 40) if _port_free(host, q)), None)
        if free is None:
            logging.error("Port %s is used by another program and no free port was found: %s", port, e)
            print("Port %s is used by another program. Close it, or set server.port in settings.json." % port)
            return
        logging.warning("Port %s is used by another program; Evergreen uses port %s instead and remembers it.", port, free)
        print("Port %s is used by another program. Evergreen uses port %s instead (saved in settings)." % (port, free))
        cfg.update({"server": {"port": free}})
        port = free
        url = "http://127.0.0.1:%d/" % port
        srv = server.serve(app, host, port)
    app.M.start()
    app.sync.start()
    threading.Thread(target=app.rt.loop, daemon=True).start()
    logging.info("Evergreen %s running on %s:%s", VERSION, host, port)
    print("Evergreen %s is running at %s  (Ctrl+C to stop)" % (VERSION, url))
    block = False
    if not a.no_window:
        block = open_window(url)
    try:
        while not block:                 # pywebview blocks until its window closes; otherwise keep running
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    app.M.stop()
    app.rt.stop.set()
