"""Owner-local F08 attempt budget, separate from the investment report schema.

Explicit one-time initialization only. A lost ledger is not automatically
recreated. Reserve and commit before transport; never retry an uncertain call.
No raw payloads, credentials, or external calls. Operator must verify the
existing private encrypted mount and preserve the ledger through rollback.
"""
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
import os
import sqlite3
import stat
from zoneinfo import ZoneInfo

from .local_report import market

NAME="reference-attempts.sqlite3"
VERSION=1
DAILY_LIMIT=3
KST=ZoneInfo("Asia/Seoul")


def private_root(directory):
    p=Path(directory).absolute()
    s=p.lstat()
    if (p.resolve()!=p or not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid()
        or stat.S_IMODE(s.st_mode)!=0o700):
        raise ValueError("ATTEMPT_STORE_UNSAFE")
    return p


def private_file(p):
    s=p.lstat()
    if (not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_nlink!=1
        or stat.S_IMODE(s.st_mode)!=0o600 or s.st_dev!=p.parent.stat().st_dev):
        raise ValueError("ATTEMPT_STORE_UNSAFE")
    return s.st_dev, s.st_ino


def durable_connection(con):
    # DELETE journal commit is durable only with EXTRA directory sync.
    # Do not silently migrate an existing WAL/other-mode ledger.
    if con.execute("PRAGMA journal_mode").fetchone()!=("delete",):
        raise ValueError("ATTEMPT_JOURNAL_MODE")
    con.execute("PRAGMA synchronous=EXTRA")
    if con.execute("PRAGMA synchronous").fetchone()!=(3,):
        raise ValueError("ATTEMPT_SYNC_MODE")


def initialize(directory):
    """Explicit operator setup. Never invoke from the scheduler or on failure."""
    p=private_root(directory)/NAME
    fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_WRONLY,0o600)
    os.close(fd)
    with closing(sqlite3.connect(p.as_uri()+"?mode=rw",uri=True)) as con:
        durable_connection(con)
        with con:
            con.execute("""CREATE TABLE attempts(
                provider TEXT NOT NULL,symbol TEXT NOT NULL,session TEXT NOT NULL,
                day TEXT NOT NULL,started TEXT NOT NULL,
                PRIMARY KEY(provider,symbol,session)) WITHOUT ROWID""")
            con.execute("PRAGMA user_version=1")
    fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
    return AttemptBudget(directory)


class AttemptBudget:
    def __init__(self,directory):
        self.path=private_root(directory)/NAME
        self.identity=private_file(self.path)

    def check_identity(self):
        """Refuse an observable ledger replacement within this adapter's lifetime."""
        private_root(self.path.parent)
        if private_file(self.path)!=self.identity:
            raise ValueError("ATTEMPT_STORE_CHANGED")

    def reserve(self,instrument,session,at):
        venue=market(instrument)
        if (not isinstance(session,date) or isinstance(session,datetime)
            or not isinstance(at,datetime) or at.utcoffset() is None):
            raise ValueError("ATTEMPT_TIME")
        provider="KRX" if venue=="KRX" else "MASSIVE"
        symbol=instrument.split(":",1)[1]
        day=at.astimezone(KST).date().isoformat()
        stamp=at.astimezone(timezone.utc).isoformat(timespec="microseconds")
        self.check_identity()
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=rw",uri=True,timeout=2)) as con:
            con.execute("PRAGMA trusted_schema=OFF")
            durable_connection(con)
            con.execute("BEGIN IMMEDIATE")
            self.check_identity()
            if con.execute("PRAGMA journal_mode").fetchone()!=("delete",):
                raise ValueError("ATTEMPT_JOURNAL_MODE")
            if con.execute("PRAGMA user_version").fetchone()!=(VERSION,):
                raise ValueError("ATTEMPT_STORE_VERSION")
            # No inferred reset after a clock regression.
            latest=con.execute("SELECT max(started) FROM attempts").fetchone()[0]
            if latest is not None and stamp<latest:
                raise ValueError("ATTEMPT_CLOCK_REGRESSION")
            if con.execute("SELECT 1 FROM attempts WHERE provider=? AND symbol=? AND session=?",
                           (provider,symbol,session.isoformat())).fetchone():
                raise ValueError("REFERENCE_ATTEMPT_LIMIT")
            if con.execute("SELECT count(*) FROM attempts WHERE day=?",(day,)).fetchone()[0]>=DAILY_LIMIT:
                raise ValueError("REFERENCE_ATTEMPT_LIMIT")
            con.execute("INSERT INTO attempts VALUES (?,?,?,?,?)",
                        (provider,symbol,session.isoformat(),day,stamp))
            con.commit()
        self.check_identity()
