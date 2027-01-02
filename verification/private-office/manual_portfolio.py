"""Owner-local manual portfolio snapshots. Never a broker or trade authority."""
from datetime import datetime, timezone
from decimal import Context, Decimal, localcontext
from pathlib import Path
import argparse
import hashlib
import json
import os
import sqlite3
import stat

from portfolio_projection import number, text, require, instant, MAX_HOLDINGS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] if HERE.name == 'private-office' and HERE.parent.name == 'verification' else HERE
SCHEMA = "manual-portfolio-v1"

def timestamp(value):
    require(isinstance(value, str), "INVALID_TIME")
    return instant(datetime.fromisoformat(value))

def normalize(document):
    require(isinstance(document, dict), "INVALID_DOCUMENT")
    require(set(document) <= {"as_of", "positions", "cash", "fx_usd_krw"}, "UNKNOWN_FIELD")
    as_of = timestamp(document.get("as_of"))
    require(as_of <= datetime.now(timezone.utc), "FUTURE_SNAPSHOT")
    rows = document.get("positions")
    require(isinstance(rows, list) and len(rows) <= MAX_HOLDINGS, "INVALID_POSITIONS")
    cash = document.get("cash")
    require(isinstance(cash, dict) and set(cash) <= {"KRW", "USD"}, "INVALID_CASH")
    fx_raw = document.get("fx_usd_krw")
    fx = None if fx_raw is None else number(fx_raw, nonnegative=True)
    require(fx is None or fx > 0, "INVALID_FX")
    result = []
    seen = set()
    with localcontext(Context(prec=80)):
        totals = {"KRW": Decimal(0), "USD": Decimal(0)}
        cash_values = {k: None if cash.get(k) is None else number(cash[k], nonnegative=True)
                       for k in totals}
        for row in rows:
            require(isinstance(row, dict) and set(row) <= {"symbol","currency","quantity","average_price","mark"}, "INVALID_POSITION")
            symbol = text(row.get("symbol"), 40)
            currency = row.get("currency")
            require(currency in totals, "CURRENCY_UNSUPPORTED")
            key = (symbol, currency)
            require(key not in seen, "DUPLICATE_POSITION")
            seen.add(key)
            quantity = number(row.get("quantity"), nonnegative=True)
            require(quantity > 0, "ZERO_QUANTITY")
            average = None if row.get("average_price") is None else number(row["average_price"], nonnegative=True)
            mark = number(row.get("mark"), nonnegative=True)
            require(mark > 0, "INVALID_MARK")
            value = quantity * mark
            totals[currency] += value
            result.append({"symbol":symbol,"currency":currency,"quantity":str(quantity),
                           "average_price":None if average is None else str(average),
                           "mark":str(mark),"market_value":str(value),
                           "unrealized_pnl":None if average is None else str(quantity*(mark-average))})
        securities = totals["KRW"] + totals["USD"] * fx if fx is not None else totals["KRW"] if totals["USD"] == 0 else None
        nav = None
        if all(v is not None for v in cash_values.values()) and securities is not None:
            if fx is not None or cash_values["USD"] == 0:
                nav = securities + cash_values["KRW"] + (cash_values["USD"] * fx if fx is not None else 0)
        for row in result:
            value = Decimal(row["market_value"])
            converted = value if row["currency"] == "KRW" else value * fx if fx is not None else None
            row["nav_weight_fraction"] = str(converted / nav) if nav is not None and nav > 0 and converted is not None else None
    return {"schema":SCHEMA,"source":"MANUAL","qualification":"OWNER_REPORTED_UNVERIFIED",
            "as_of":as_of.isoformat(),"positions":sorted(result,key=lambda x:(x["currency"],x["symbol"])),
            "cash":{k:None if v is None else str(v) for k,v in cash_values.items()},
            "securities_native":{k:str(v) for k,v in totals.items()},
            "fx_usd_krw":None if fx is None else str(fx),
            "securities_value_krw":None if securities is None else str(securities),
            "nav_krw":None if nav is None else str(nav),
            "total_return":None,"decision_authorized":False,"order_authorized":False}

def private_path(path):
    require(os.name == "posix", "POSIX_PRIVATE_STORAGE_REQUIRED")
    path = Path(path).expanduser().absolute()
    require(path == path.resolve(), "SYMLINK_REJECTED")
    require(not any((a/".git").exists() for a in (path,*path.parents)), "REPOSITORY_STORAGE_PROHIBITED")
    require(not path.is_relative_to(ROOT), "REPOSITORY_STORAGE_PROHIBITED")
    parent = path.parent
    require(parent.is_dir() and parent.stat().st_uid == os.getuid() and
            stat.S_IMODE(parent.stat().st_mode) == 0o700, "PRIVATE_DIRECTORY_REQUIRED")
    if path.exists():
        s = path.stat()
        require(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and
                stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1, "PRIVATE_FILE_REQUIRED")
    return path

def connect(path):
    path = private_path(path)
    if not path.exists():
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        os.close(fd)
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=DELETE")
    db.execute("CREATE TABLE IF NOT EXISTS snapshots (digest TEXT PRIMARY KEY, as_of TEXT NOT NULL, payload TEXT NOT NULL)")
    return db

def append(path, document, *, expected_digest=None):
    normalized = normalize(document)
    payload = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",",":"))
    digest = hashlib.sha256(payload.encode()).hexdigest()
    db = connect(path)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT digest,as_of FROM snapshots ORDER BY as_of DESC,rowid DESC LIMIT 1").fetchone()
            if expected_digest is not None:
                require(expected_digest == (current[0] if current else ""), "REVISION_CONFLICT")
                require(current is None or normalized["as_of"] >= current[1], "OLDER_SNAPSHOT")
            db.execute("INSERT OR IGNORE INTO snapshots VALUES (?, ?, ?)", (digest, normalized["as_of"], payload))
        return digest
    finally:
        db.close()

def latest_record(path):
    require(private_path(path).exists(), "NO_SNAPSHOT")
    db = sqlite3.connect(private_path(path).as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        row = db.execute("SELECT digest,payload FROM snapshots ORDER BY as_of DESC,rowid DESC LIMIT 1").fetchone()
        require(row is not None, "NO_SNAPSHOT")
        require(hashlib.sha256(row[1].encode()).hexdigest() == row[0], "SNAPSHOT_HASH_MISMATCH")
        return row[0], json.loads(row[1])
    finally:
        db.close()

def latest(path):
    return latest_record(path)[1]

def backup(source, destination):
    """Consistent SQLite copy, no overwrite; verify every snapshot before return."""
    require(private_path(source).exists(), "NO_SNAPSHOT")
    target = private_path(destination)
    require(not target.exists(), "BACKUP_EXISTS")
    src = sqlite3.connect(private_path(source).as_uri()+"?mode=ro",uri=True)
    src.execute("PRAGMA query_only=ON")
    dst = None
    created = False
    try:
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        created = True
        os.close(fd)
        dst = sqlite3.connect(target)
        src.backup(dst)
        require(dst.execute("PRAGMA integrity_check").fetchone() == ("ok",), "BACKUP_INTEGRITY")
        for digest, payload in dst.execute("SELECT digest,payload FROM snapshots"):
            require(hashlib.sha256(payload.encode()).hexdigest() == digest, "SNAPSHOT_HASH_MISMATCH")
        if dst.execute("SELECT 1 FROM sqlite_master WHERE type=\x27table\x27 AND name=\x27manual_events\x27").fetchone():
            from manual_journal import verified
            verified(dst)
        if dst.execute("SELECT 1 FROM sqlite_master WHERE type=\x27table\x27 AND name=\x27manual_cost_events\x27").fetchone():
            from operating_cost import verified
            verified(dst)
        dst.close()
        dst = None
        return target
    except Exception:
        if dst is not None:
            dst.close()
        if created:
            target.unlink(missing_ok=True)
        raise
    finally:
        src.close()

def main():
    parser = argparse.ArgumentParser(description="Owner-local manual portfolio; no live data or order authority")
    parser.add_argument("--db", required=True)
    parser.add_argument("command", choices=("import","show","backup"))
    parser.add_argument("--input")
    args = parser.parse_args()
    if args.command == "import":
        require(args.input is not None, "INPUT_REQUIRED")
        source = private_path(args.input)
        require(source.stat().st_size <= 2_000_000, "INPUT_TOO_LARGE")
        print(append(args.db, json.loads(source.read_text(encoding="utf-8"))))
    elif args.command == "backup":
        require(args.input is not None, "BACKUP_TARGET_REQUIRED")
        backup(args.db, args.input)
        print("BACKUP_VERIFIED")
    else:
        require(args.input is None, "UNEXPECTED_INPUT")
        print(json.dumps(latest(args.db), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
