"""OBR numbers - one per ordered test, NEVER the same twice.

Format  BB YYMMDD NNNN   (branch, date, daily counter)   e.g. 012611180001
  * BB      = branch id from Settings > Branches, so two branches can never produce the same number
  * counter = taken inside one database transaction, and then written into obr_registry (PRIMARY KEY)
  * Every OBR number that arrives from outside (HL7 files, other systems) is registered as well, so a number
    that already exists is never used again - the new order gets a fresh number instead.
The PDF result is named <OBR>.pdf, which is what the LDC SMS Sender looks for.
"""
import re
import sqlite3
import time
from datetime import datetime


def _day():
    return datetime.now().strftime("%y%m%d")


def new_obr(db, branch_id="01", digits=4, source="LOCAL") -> str:
    branch = re.sub(r"\D", "", str(branch_id))[-2:].zfill(2)
    with db.tx():
        day = _day()
        while True:
            row = db.con.execute("SELECT last FROM obr_seq WHERE day=?", (day,)).fetchone()
            n = (row["last"] if row else 0) + 1
            db.con.execute("INSERT INTO obr_seq VALUES(?,?) ON CONFLICT(day) DO UPDATE SET last=excluded.last", (day, n))
            obr = "%s%s%s" % (branch, day, str(n).zfill(digits))
            try:
                db.con.execute("INSERT INTO obr_registry VALUES(?,?,?)", (obr, source, time.time()))
                return obr
            except sqlite3.IntegrityError:
                continue                       # taken (e.g. imported earlier): try the next number


def claim(db, obr, source="EXTERNAL") -> bool:
    """Register an OBR number that came from outside. False when the number is already used."""
    try:
        with db.tx():
            db.con.execute("INSERT INTO obr_registry VALUES(?,?,?)", (obr, source, time.time()))
        return True
    except sqlite3.IntegrityError:
        return False


def exists(db, obr) -> bool:
    return bool(db.one("SELECT 1 FROM obr_registry WHERE obr=?", (obr,)))
