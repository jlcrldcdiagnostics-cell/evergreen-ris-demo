"""Evergreen RIS - ONLINE DEMO launcher (for free hosts: Render, Hugging Face Spaces, Railway, Fly, any Docker host).

    python cloud.py            # listens on 0.0.0.0:$PORT (default 7860)

What is different from the Windows install:
  * no machine ports, no SMS modem, no folder watching, no branch sync, no window - just the web server
  * the database lives in $EVERGREEN_HOME (default ./demo_data) and is RESET with fresh sample data every
    DEMO_RESET_HOURS hours (default 12), so visitors can't leave a mess for the next person
  * three demo accounts are created (shown on the sign-in screen)
  * everything in the demo is FAKE. Never put real patient data on a public demo.
"""
import logging
import os
import random
import shutil
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("EVERGREEN_CLOUD", "1")
os.environ.setdefault("EVERGREEN_HOME", str(HERE / "demo_data"))
sys.path.insert(0, str(HERE))

PORT = int(os.environ.get("PORT", "7860"))
RESET_HOURS = float(os.environ.get("DEMO_RESET_HOURS", "12"))
ADMIN_PW = os.environ.get("DEMO_ADMIN_PASSWORD", "demo1234")
DATA = Path(os.environ["EVERGREEN_HOME"])

PEOPLE = [  # (last, first, middle, sex, birth yyyymmdd, mobile)
    ("DELA CRUZ", "MARIA", "S", "F", "19900511", "09170000001"), ("SANTOS", "JUAN", "R", "M", "19750302", "09170000002"),
    ("REYES", "ANA", "L", "F", "19881120", "09170000003"), ("GARCIA", "PEDRO", "M", "M", "19570814", "09170000004"),
    ("BAUTISTA", "LUZ", "T", "F", "19620225", "09170000005"), ("MENDOZA", "CARLO", "D", "M", "20010930", "09170000006"),
    ("TORRES", "ELENA", "V", "F", "19930617", "09170000007"), ("RAMOS", "JOSE", "A", "M", "19480109", "09170000008"),
]


def _fresh():
    """build the app on a clean database and fill it with fake data"""
    if DATA.exists():
        shutil.rmtree(DATA, ignore_errors=True)
    DATA.mkdir(parents=True, exist_ok=True)
    from evergreen.app import build
    app = build()
    cfg, db, eng = app.cfg, app.db, app.E
    cfg.update({"charging": {"allow_pay_later": True}})
    admin = app.users.get(db.one("SELECT id FROM users WHERE username='admin'")["id"])
    db.run("UPDATE users SET must_change=0 WHERE username='admin'")
    app.users.set_password(admin["id"], ADMIN_PW, must_change=False)
    for u in ({"username": "xray", "name": "Xray Demo", "role": "user", "password": "demo1234", "perms": ["Home", "Inbox", "Patient", "dept:XRAY"], "location": "XRAY"},
              {"username": "cashier", "name": "Cashier Demo", "role": "user", "password": "demo1234", "perms": ["Home", "Patient", "Charging", "Payment"], "location": "CASHIER"}):
        try:
            app.users.create(u, must_change=False)
        except Exception as e:                                   # noqa: BLE001 - a permission name may differ; the demo must still start
            logging.warning("demo user %s: %s", u["username"], e)
    # a week of fake charges so Report / Payment / department dashboards are not empty
    svc = [s["code"] for s in eng.services()]
    pub = app.users.public(admin)
    pub["branch"] = {"id": cfg.get("branch.id"), "name": cfg.get("branch.name"), "code": cfg.get("branch.code")}
    rnd = random.Random(7)
    for i, (last, first, mid, sex, birth, mob) in enumerate(PEOPLE * 2):
        try:
            tests = rnd.sample(svc, k=min(len(svc), rnd.choice((1, 1, 2))))
            price = eng.charge_preview({"items": tests})["total"]
            eng.charge({"patient": {"last": last, "first": first, "middle": mid, "sex": sex, "birth": birth, "mobile": mob},
                        "items": tests, "priority": rnd.choice(("Routine", "Routine", "Urgent")), "doctor": "DR. DEMO",
                        "received": price if i % 4 else 0, "method": "Cash"}, user=pub)
        except Exception as e:                                   # noqa: BLE001
            logging.warning("demo charge %s: %s", last, e)
    return app


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    from evergreen.backend import server
    state = {"app": _fresh(), "srv": None}

    def start():
        # one server object serves whatever app is in state; swapping the app is how the reset works
        class Proxy:
            def __getattr__(self, k):
                return getattr(state["app"], k)
        state["srv"] = server.serve(Proxy(), "0.0.0.0", PORT)

    start()
    logging.info("Evergreen RIS demo listening on 0.0.0.0:%s (resets every %sh)", PORT, RESET_HOURS)
    last = time.time()
    while True:
        time.sleep(5)
        if RESET_HOURS > 0 and time.time() - last > RESET_HOURS * 3600:
            logging.info("scheduled demo reset")
            try:
                state["app"] = _fresh()
            except Exception:                                   # noqa: BLE001
                logging.exception("reset failed; keeping the old data")
            last = time.time()


if __name__ == "__main__":
    main()
