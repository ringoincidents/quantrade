"""F-08 offline/manual workbench. No network, scheduler, broker or AI."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import shutil
import tempfile
from datetime import date, datetime, timedelta, timezone
from decimal import Context, Decimal, InvalidOperation, localcontext
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

from .entry_monitor import Quote, Target, check_entry, entry_price

SCHEMA = "entry-monitor-v1"
MARKETS = {"KRX": ("Asia/Seoul", "KRW"), "XNYS": ("America/New_York", "USD"),
           "XNAS": ("America/New_York", "USD")}
BASIS = "RAW_PER_SHARE"
ROOT = Path(__file__).resolve().parents[2]

def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()

def utcnow():
    return datetime.now(timezone.utc).isoformat()

def instant(s):
    if not isinstance(s, str):
        raise ValueError("INVALID_TIME")
    d = datetime.fromisoformat(s)
    if d.utcoffset() is None:
        raise ValueError("INVALID_TIME")
    return d

def decimal(s):
    if not isinstance(s, str) or not re.fullmatch(r"-?\d{1,24}(\.\d{1,12})?", s):
        raise ValueError("INVALID_DECIMAL")
    return Decimal(s)

def text(s):
    if not isinstance(s, str) or not s.strip():
        raise ValueError("MISSING_PROVENANCE")
    return s

def market(instrument):
    m = re.fullmatch(r"(KRX|XNYS|XNAS):[A-Z0-9._-]{1,24}", instrument)
    if not m:
        raise ValueError("UNKNOWN_INSTRUMENT")
    return m[1]

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def current_quote(instrument, observations, *, as_of, max_age):
    """Read a supplied quote snapshot. Never use a close, local clock or zero as fallback."""
    from .entry_monitor import bounded_decimal
    require(isinstance(instrument, str), "UNKNOWN_INSTRUMENT")
    currency = MARKETS[market(instrument)][1]
    require(isinstance(observations, (list, tuple)) and all(isinstance(x, Quote) for x in observations),
            "INVALID_QUOTE_SNAPSHOT")
    matches = [x for x in observations if x.instrument == instrument]
    require(len(matches) == 1, "MISSING_OR_AMBIGUOUS_QUOTE")
    q = matches[0]
    require(q.currency == currency, "IDENTITY_OR_CURRENCY_MISMATCH")
    text(q.source)
    require(bounded_decimal(q.price) and q.price > 0, "INVALID_NUMBER")
    require(all(isinstance(t, datetime) and t.utcoffset() is not None for t in (as_of,q.observed_at)),
            "INVALID_TIME")
    require(isinstance(max_age, timedelta) and max_age > timedelta(0), "INVALID_FRESHNESS_POLICY")
    elapsed = as_of.astimezone(timezone.utc) - q.observed_at.astimezone(timezone.utc)
    require(timedelta(0) <= elapsed <= max_age, "QUOTE_NOT_CURRENT")
    return q


def select_quote(doc, instrument, now):
    """Validate the selected revision independently of target eligibility.

    A declared session is not a trusted calendar; this is input validation only.
    Never fall back to a lower revision if the latest submitted revision is bad.
    """
    mode = doc["mode"]
    zone, currency = MARKETS[market(instrument)]
    session = doc["expected_sessions"][market(instrument)]
    close = instant(session["close_at"])
    session_date = date.fromisoformat(session["session_date"])
    require(close.astimezone(ZoneInfo(zone)).date() == session_date and close <= now,
            "INVALID_EXPECTED_SESSION")
    allq = [q for q in doc["quotes"] if q.get("instrument") == instrument]
    require(allq, "MISSING_QUOTE")
    current = [q for q in allq if q.get("session_date") == session_date.isoformat()]
    require(current, "SESSION_MISMATCH")
    require(all(type(q.get("revision")) is int and q["revision"] >= 1 for q in current),
            "INVALID_REVISION")
    require(all(instant(q["retrieved_at"]) <= now for q in current), "FUTURE_QUOTE_REVISION")
    latest = max(q["revision"] for q in current)
    qs = [q for q in current if q["revision"] == latest]
    require(len(qs) == 1, "AMBIGUOUS_QUOTE")
    q = qs[0]
    text(q["source"])
    text(q["source_ref"])
    require(mode != "MANUAL" or q["source"] != "SYNTHETIC", "SYNTHETIC_QUOTE_IN_MANUAL_RUN")
    require(q["currency"] == currency, "CURRENCY_MISMATCH")
    require(q["price_basis"] == BASIS, "PRICE_BASIS_MISMATCH")
    require(q["finality"] == "FINAL", "QUOTE_NOT_FINAL")
    require(q["corporate_action_status"] == "CLEAR", "CORPORATE_ACTION_UNVERIFIED")
    require(instant(q["observed_at"]) == close, "CLOSE_TIME_MISMATCH")
    require(close <= instant(q["available_at"]) <= instant(q["retrieved_at"]) <= now,
            "INVALID_AVAILABILITY")
    price = decimal(q["price"])
    require(price > 0, "INVALID_PRICE")
    return q, price

def validated_quotes(doc):
    """Only the selected, structurally valid input enters revision history."""
    result = []
    now = instant(doc["as_of"])
    for instrument in doc["enabled"]:
        try:
            quote, _ = select_quote(doc, instrument, now)
            result.append(quote)
        except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError):
            pass
    return result

STORE_VERSION = 4

def check_store_version(con, *, initialize=False):
    version = con.execute("PRAGMA user_version").fetchone()[0]
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required = {"inputs", "runs", "rejected_runs"}
    if version == STORE_VERSION:
        require(required | {"exports", "local_approval_events"} <= tables, "STORE_SCHEMA_INVALID")
        return
    if version == 3 and initialize:
        require(required | {"exports"} <= tables and "local_approval_events" not in tables, "STORE_SCHEMA_INVALID")
    elif version == 2 and initialize:
        require(required <= tables and not ({"exports","local_approval_events"} & tables), "STORE_SCHEMA_INVALID")
    elif version == 0 and initialize and not tables:
        con.execute("CREATE TABLE inputs (kind TEXT, identity TEXT, hash TEXT, body TEXT, PRIMARY KEY(kind,identity))")
        con.execute("CREATE TABLE runs (id TEXT PRIMARY KEY, input TEXT, report TEXT, started TEXT, finished TEXT)")
        con.execute("CREATE TABLE rejected_runs (id INTEGER PRIMARY KEY, run_id TEXT, input TEXT, reason TEXT, recorded_at TEXT)")
    else:
        raise ValueError("LEGACY_STORE_QUARANTINED")
    if version != 3:
        con.execute("CREATE TABLE exports (run_id TEXT PRIMARY KEY, state TEXT NOT NULL CHECK(state IN ('PENDING','PUBLISHED')), manifest TEXT, updated TEXT NOT NULL)")
        con.execute("INSERT INTO exports SELECT id,'PENDING',NULL,? FROM runs", (utcnow(),))
    # Do not backfill old approval declarations as authenticated evidence.
    con.execute("CREATE TABLE local_approval_events (ref TEXT PRIMARY KEY, body TEXT NOT NULL, target TEXT NOT NULL, recorded_at TEXT NOT NULL, local_uid TEXT)")
    con.execute("PRAGMA user_version=4")

def evaluate(doc, *, manual_confirmed=False):
    require(isinstance(doc,dict), "INVALID_DOCUMENT")
    require(doc["schema"] == SCHEMA, "UNKNOWN_SCHEMA")
    mode = doc["mode"]
    require(mode in ("SYNTHETIC", "MANUAL"), "UNSUPPORTED_MODE")
    require(mode != "MANUAL" or manual_confirmed, "MANUAL_CONFIRMATION_REQUIRED")
    now = instant(doc["as_of"])
    if mode == "MANUAL":
        require(now <= datetime.now(timezone.utc), "FUTURE_MANUAL_RUN")
    enabled = doc["enabled"]
    require(isinstance(enabled, list) and 0 < len(enabled) <= 100 and
            all(isinstance(i, str) for i in enabled) and len(set(enabled)) == len(enabled),
            "INVALID_ENABLED_LIST")
    for i in enabled:
        market(i)
    require(isinstance(doc["expected_sessions"],dict),"INVALID_SESSION_MAP")
    require(all(isinstance(doc["expected_sessions"].get(market(i)), dict) for i in enabled),
            "INVALID_SESSION_MAP")
    require(all(isinstance(doc[k], list) and all(isinstance(v, dict) for v in doc[k])
                for k in ("targets", "quotes", "approvals")), "INVALID_COLLECTION")
    revocations = doc.get("revocations", [])
    require(isinstance(revocations,list) and all(isinstance(r,dict) for r in revocations),"INVALID_REVOCATIONS")
    for r in revocations:
        text(r["ref"]); text(r["operator"]); text(r["target_hash"]); instant(r["revoked_at"])
    rows = []
    for instrument in enabled:
        row = dict(instrument=instrument, status="BLOCKED", reason=None, price=None,
                   currency=MARKETS[market(instrument)][1], entry_price=None,
                   gap=None, safety_margin=None, session_date=None, source=None,
                   target_version=None, expires_at=None, target_ref=None, quote_ref=None)
        try:
            m = market(instrument)
            zone, currency = MARKETS[m]
            session = doc["expected_sessions"][m]
            close = instant(session["close_at"])
            session_date = date.fromisoformat(session["session_date"])
            row["session_date"] = session_date.isoformat()
            require(close.astimezone(ZoneInfo(zone)).date() == session_date and close <= now,
                    "INVALID_EXPECTED_SESSION")
            candidates = [t for t in doc["targets"] if t.get("instrument") == instrument]
            require(candidates, "MISSING_TARGET")
            active = []
            for t in candidates:
                approved, expires = instant(t["approved_at"]), instant(t["expires_at"])
                require(approved < expires, "INVALID_TARGET_INTERVAL")
                invalid = instant(t["invalidated_at"]) if t.get("invalidated_at") is not None else None
                require(t["state"] in ("APPROVED", "REVOKED"), "INVALID_TARGET_STATE")
                revoked = any(r["target_hash"] == digest(t) and instant(r["revoked_at"]) <= now for r in revocations)
                if not revoked and t["state"] == "APPROVED" and approved <= now < expires and (invalid is None or invalid > now):
                    active.append(t)
            require(len(active) == 1, "DUPLICATE_APPROVAL" if active else "TARGET_NOT_CURRENT")
            t = active[0]
            row.update(target_version=text(t["version"]), expires_at=t["expires_at"], target_ref=digest(t))
            a = [a for a in doc["approvals"] if a.get("ref") == t["approval_ref"]]
            require(len(a) == 1 and a[0].get("target_hash") == digest(t)
                    and instant(a[0]["approved_at"]) == instant(t["approved_at"])
                    and bool(text(a[0]["operator"])), "APPROVAL_MISMATCH")
            require(mode != "MANUAL" or a[0]["operator"] != "SYNTHETIC","SYNTHETIC_APPROVAL_IN_MANUAL_RUN")
            require(t["currency"] == currency, "CURRENCY_MISMATCH")
            require(t["price_basis"] == BASIS, "PRICE_BASIS_MISMATCH")
            v, margin = decimal(t["value"]), decimal(t["margin"])
            require(v > 0 and 0 <= margin < 1, "INVALID_TARGET_VALUE")
            text(t["evidence"])
            row["entry_price"] = str(entry_price(v, margin))
            q, price = select_quote(doc, instrument, now)
            row.update(quote_ref=digest(q), source=q["source"], price=str(price))
            # A caller-declared session is not independent evidence of latest close.
            require(mode == "SYNTHETIC", "SESSION_FRESHNESS_UNVERIFIED")
            # Synthetic-only comparison against the declared fixture session.
            with localcontext(Context(prec=80)):
                r = check_entry(Quote(instrument, price, currency, close, q["source"]),
                                Target(instrument, v, margin, currency, t["version"],
                                       t["evidence"], instant(t["approved_at"]), instant(t["expires_at"])),
                                as_of=now, max_age=now-close+timedelta(seconds=1))
                row.update({k: str(x) if isinstance(x, Decimal) else x for k, x in r.items()})
                if r["entry_price"] is not None:
                    row["gap"] = str((price-r["entry_price"])/r["entry_price"])
        except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError) as e:
            reason = str(e)
            row["reason"] = reason if re.fullmatch(r"[A-Z][A-Z_]+", reason) else "INVALID_INPUT"
        rows.append(row)
    rank = {"REVIEW":0, "BLOCKED":1, "WAIT":2}
    rows.sort(key=lambda r: (rank[r["status"]], Decimal(r["gap"] or "0"), r["instrument"]))
    return dict(schema=SCHEMA, run_id=digest(doc), mode=mode, as_of=doc["as_of"],
                expected_sessions=doc["expected_sessions"], rows=rows,
                session_verification="SYNTHETIC_DECLARATION" if mode=="SYNTHETIC" else "UNVERIFIED_MANUAL",
                data_health="INCOMPLETE" if any(r["status"]=="BLOCKED" for r in rows) else "DECLARED_COMPLETE",
                job_state="OFFLINE_COMPLETE")

def demo():
    session = {"session_date":"2026-11-27", "close_at":"2026-11-27T13:00:00-05:00"}
    d = dict(schema=SCHEMA, mode="SYNTHETIC", as_of="2026-11-28T08:00:00+09:00",
             expected_sessions={"XNYS":session}, enabled=[], targets=[], approvals=[], quotes=[], revocations=[])
    for symbol, price in (("DEMO_A","80"), ("DEMO_B","83.25"), ("DEMO_C",None)):
        i = "XNYS:"+symbol
        t = dict(instrument=i,currency="USD",value="100",margin="0.20",version="v1",
                 evidence="fictitious",approval_ref="approval-"+symbol,
                 approved_at="2026-11-26T12:00:00-05:00",expires_at="2026-12-31T00:00:00-05:00",
                 invalidated_at=None,price_basis=BASIS,state="APPROVED")
        d["enabled"].append(i)
        d["targets"].append(t)
        d["approvals"].append(dict(ref=t["approval_ref"],target_hash=digest(t),
                                   operator="SYNTHETIC",approved_at=t["approved_at"]))
        if price is not None:
            d["quotes"].append(dict(instrument=i,currency="USD",price=price,source="SYNTHETIC",
                source_ref="fixture",session_date=session["session_date"],observed_at=session["close_at"],
                retrieved_at="2026-11-27T13:10:00-05:00",available_at="2026-11-27T13:05:00-05:00",
                finality="FINAL",price_basis=BASIS,revision=1,corporate_action_status="CLEAR"))
    return d

def private_dir(path):
    p = Path(path).expanduser().resolve()
    require(p != ROOT and ROOT not in p.parents, "STORE_INSIDE_REPOSITORY")
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        require(p.stat().st_mode & 0o077 == 0, "STORE_NOT_PRIVATE")
    return p

def record_local_approval(directory, target, operator):
    """Persist a local declaration. This is not remote authentication."""
    ref = text(target["approval_ref"])
    require(operator != "SYNTHETIC", "INVALID_APPROVAL_OPERATOR")
    operator = text(operator)
    require(target["state"] == "APPROVED", "INVALID_APPROVAL")
    m = market(target["instrument"])
    require(target["currency"] == MARKETS[m][1] and target["price_basis"] == BASIS, "INVALID_TARGET")
    require(decimal(target["value"]) > 0 and 0 <= decimal(target["margin"]) < 1, "INVALID_TARGET_VALUE")
    text(target["version"]); text(target["evidence"])
    effective = instant(target["approved_at"])
    expiry = instant(target["expires_at"])
    require(effective < expiry, "INVALID_TARGET_INTERVAL")
    invalidated = target.get("invalidated_at")
    require(invalidated is None, "INVALID_APPROVAL")
    approval = dict(ref=ref,target_hash=digest(target),operator=operator,approved_at=target["approved_at"])
    p = private_dir(directory)
    db = p/"runs.sqlite3"
    require(not db.is_symlink(), "UNSAFE_STORE")
    if db.exists() and os.name == "posix":
        require(db.stat().st_mode & 0o077 == 0, "STORE_NOT_PRIVATE")
    fd = os.open(db, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    with sqlite3.connect(db) as con:
        con.execute("BEGIN IMMEDIATE")
        check_store_version(con, initialize=True)
        recorded = utcnow()
        require(effective <= instant(recorded) < expiry, "INVALID_APPROVAL_INTERVAL")
        old = con.execute("SELECT body,target FROM local_approval_events WHERE ref=?", (ref,)).fetchone()
        require(old is None or old == (canonical(approval),canonical(target)), "LOCAL_APPROVAL_CONFLICT")
        con.execute("INSERT OR IGNORE INTO local_approval_events VALUES (?,?,?,?,?)",
                    (ref,canonical(approval),canonical(target),recorded,
                     str(os.getuid()) if hasattr(os,"getuid") else None))
    return approval

def approval_context(con, doc, report):
    """Evidence only: effective time vs locally observed recording time."""
    for row in report["rows"]:
        if doc["mode"] != "MANUAL":
            row["approval_evidence"] = {"qualification":"SYNTHETIC_ONLY"}
            continue
        evidence = {"qualification":"LOCAL_RECORD_NOT_FOUND","recorded_at":None,
                    "effective_at":None,"authenticated":False}
        t = next((x for x in doc["targets"] if digest(x)==row.get("target_ref")),None)
        if t is not None:
            evidence["effective_at"] = t.get("approved_at")
            a = [x for x in doc["approvals"] if x.get("ref")==t.get("approval_ref")]
            rec = con.execute("SELECT body,target,recorded_at FROM local_approval_events WHERE ref=?",(t.get("approval_ref"),)).fetchone()
            if rec is not None:
                if len(a)!=1 or rec[0]!=canonical(a[0]) or rec[1]!=canonical(t):
                    evidence["qualification"]="LOCAL_RECORD_MISMATCH"
                else:
                    evidence["recorded_at"]=rec[2]
                    evidence["qualification"]=("LOCAL_RECORD_AFTER_AS_OF" if instant(rec[2])>instant(doc["as_of"])
                                               else "LOCAL_DECLARATION_RECORDED_UNAUTHENTICATED")
        row["approval_evidence"]=evidence
    return report

def save_run(directory, doc, report, started):
    return _stage_run(directory, doc, report, started, preflight=False)

def preflight_intake(directory, doc, report, started):
    """Check the same history before a callback as at publication.

    Release the lock before the read. Reject conflicts durably, but never
    publish a provisional report or hold a transaction over external I/O.
    """
    require(not doc["quotes"], "MIXED_QUOTES")
    return _stage_run(directory, doc, report, started, preflight=True)

def _stage_run(directory, doc, report, started, *, preflight):
    p = private_dir(directory)
    db = p/"runs.sqlite3"
    require(not db.is_symlink(), "UNSAFE_STORE")
    if db.exists() and os.name == "posix":
        require(db.stat().st_mode & 0o077 == 0, "STORE_NOT_PRIVATE")
    fd = os.open(db, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    with sqlite3.connect(db) as con:
        con.execute("BEGIN IMMEDIATE")
        check_store_version(con, initialize=True)
        con.commit()
        con.execute("BEGIN IMMEDIATE")
        try:
            persist_validated(con, doc, report, started)
            if preflight:
                qualification = approval_context(con, doc, json.loads(canonical(report)))
                con.rollback()
                return {r["instrument"]:r["approval_evidence"]["qualification"]
                        for r in qualification["rows"]}
        except ValueError as error:
            con.rollback()
            # Record rejected raw input separately; never promote its revisions.
            reason = str(error)
            require(re.fullmatch(r"[A-Z][A-Z_]+", reason) is not None, "INVALID_INPUT")
            con.execute("INSERT INTO rejected_runs(run_id,input,reason,recorded_at) VALUES (?,?,?,?)",
                        (digest(doc),canonical(doc),reason,utcnow()))
            con.commit()
            raise
    return p

def attach_historical_quotes(con, doc, report):
    """Prior committed validated input, display only. Not provider-verified."""
    as_of = instant(doc["as_of"])
    for row in report["rows"]:
        row["last_validated_quote"] = None
        if row["status"] != "BLOCKED":
            continue
        options = []
        for identity, body in con.execute("SELECT identity,body FROM inputs WHERE kind='quote'"):
            mode, instrument, _, _ = json.loads(identity)
            if mode != doc["mode"] or instrument != row["instrument"]:
                continue
            q = json.loads(body)
            if instant(q["observed_at"]) <= instant(q["retrieved_at"]) <= as_of:
                options.append(q)
        if options:
            q = max(options, key=lambda q: (instant(q["observed_at"]), q["revision"], instant(q["retrieved_at"])))
            row["last_validated_quote"] = dict(
                price=q["price"], currency=q["currency"], session_date=q["session_date"],
                observed_at=q["observed_at"], retrieved_at=q["retrieved_at"],
                source=q["source"], source_ref=q["source_ref"], revision=q["revision"],
                age_seconds=int((as_of-instant(q["observed_at"])).total_seconds()),
                qualification="HISTORICAL_INPUT_ONLY_NOT_VERIFIED_MARKET_DATA")
    return report

def persist_validated(con, doc, report, started):
        require(report["run_id"] == digest(doc), "REPORT_INPUT_MISMATCH")
        selected = validated_quotes(doc)
        # A previously observed revocation must never be silently omitted.
        current_revocations = {digest(r) for r in doc.get("revocations", [])}
        target_hashes = {digest(t) for t in doc["targets"]}
        for identity, body, h in con.execute("SELECT identity,body,hash FROM inputs WHERE kind=?",("revocation",)):
            if json.loads(identity)[0] != doc["mode"]:
                continue
            r = json.loads(body)
            if r["target_hash"] in target_hashes:
                require(h in current_revocations,"MISSING_PRIOR_REVOCATION")
        # Do not silently omit a still-current approved target previously recorded.
        now = instant(doc["as_of"])
        for identity, body in con.execute("SELECT identity,body FROM inputs WHERE kind=?",("target",)):
            if json.loads(identity)[0] != doc["mode"]:
                continue
            t = json.loads(body)
            if t.get("instrument") not in doc["enabled"] or t.get("state") != "APPROVED":
                continue
            try:
                active = instant(t["approved_at"]) <= now < instant(t["expires_at"])
                invalid = t.get("invalidated_at")
                active = active and (invalid is None or instant(invalid) > now)
            except (KeyError, ValueError, TypeError):
                continue
            revoked = any(r["target_hash"] == digest(t) and instant(r["revoked_at"]) <= now for r in doc.get("revocations",[]))
            if active and not revoked:
                require(digest(t) in target_hashes,"MISSING_PRIOR_ACTIVE_TARGET")
        # Never roll back an accepted selected revision. Rejected input does not
        # participate in this index. Missing/invalid quotes remain blocked in runs.
        for q in selected:
            for identity, body in con.execute("SELECT identity,body FROM inputs WHERE kind='quote'"):
                mode, instrument, session, revision = json.loads(identity)
                if (mode, instrument, session) != (doc["mode"], q["instrument"], q["session_date"]):
                    continue
                prior = json.loads(body)
                if instant(prior["retrieved_at"]) <= now:
                    require(q["revision"] >= revision, "MISSING_PRIOR_QUOTE_REVISION")
        # An accepted revision is immutable even if a later run also supplies
        # a higher revision. Check supplied versions, not merely the selected one.
        for q in doc["quotes"]:
            if not all(k in q for k in ("instrument","session_date","revision")):
                continue
            identity = canonical([doc["mode"],q["instrument"],q["session_date"],q["revision"]])
            old = con.execute("SELECT hash FROM inputs WHERE kind='quote' AND identity=?", (identity,)).fetchone()
            require(old is None or old[0] == digest(q), "IMMUTABLE_INPUT_CONFLICT")
        # Freeze historical context before inserting any quotes from this run.
        if con.execute("SELECT 1 FROM runs WHERE id=?", (report["run_id"],)).fetchone() is None:
            report = approval_context(con, doc, attach_historical_quotes(con, doc, json.loads(canonical(report))))
        # Store distinct versions, reject attempts to mutate a previously recorded input.
        for kind, records, keys in (("target",doc["targets"],("instrument","version")),
                                    ("quote",selected,("instrument","session_date","revision")),
                                    ("approval",doc["approvals"],("ref",)),
                                    ("revocation",doc.get("revocations",[]),("ref",))):
            for item in records:
                if any(k not in item for k in keys):
                    continue
                identity = canonical([doc["mode"]]+[item[k] for k in keys])
                h = digest(item)
                old = con.execute("SELECT hash FROM inputs WHERE kind=? AND identity=?",(kind,identity)).fetchone()
                require(old is None or old[0] == h,"IMMUTABLE_INPUT_CONFLICT")
                con.execute("INSERT OR IGNORE INTO inputs VALUES (?,?,?,?)",(kind,identity,h,canonical(item)))
        con.execute("INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?)",
                    (report["run_id"],canonical(doc),canonical(report),started,utcnow()))
        con.execute("INSERT OR IGNORE INTO exports VALUES (?,'PENDING',NULL,?)", (report["run_id"],utcnow()))

def atomic_write(path, contents):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            f.write(contents)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def sync_directory(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

def read_bundle(path, expected):
    require(path.is_dir() and not path.is_symlink(), "EXPORT_BUNDLE_INVALID")
    require({x.name for x in path.iterdir()} == set(expected), "EXPORT_BUNDLE_INVALID")
    for name, data in expected.items():
        file = path/name
        require(file.is_file() and not file.is_symlink() and file.read_bytes() == data.encode("utf-8"),
                "EXPORT_BUNDLE_INVALID")

def publish_run(directory, run_id):
    """Publish a complete directory; reconcile a crash after rename via show."""
    require(re.fullmatch(r"[0-9a-f]{64}", run_id) is not None, "INVALID_RUN_ID")
    p = private_dir(directory)
    db = p/"runs.sqlite3"
    require(db.is_file() and not db.is_symlink(), "UNKNOWN_RUN")
    if os.name == "posix":
        require(db.stat().st_mode & 0o077 == 0, "STORE_NOT_PRIVATE")
    with sqlite3.connect(db) as con:
        con.execute("BEGIN IMMEDIATE")
        check_store_version(con, initialize=True)
        con.commit()
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT report FROM runs WHERE id=?", (run_id,)).fetchone()
        require(row is not None, "UNKNOWN_RUN")
        record = con.execute("SELECT state,manifest FROM exports WHERE run_id=?", (run_id,)).fetchone()
        require(record is not None, "EXPORT_STATE_MISSING")
        report = json.loads(row[0])
        require(report["run_id"] == run_id, "REPORT_INPUT_MISMATCH")
        contents = {"report.json": json.dumps(report,ensure_ascii=False,indent=2),
                    "report.html": render(report)}
        manifest = canonical({"run_id":run_id,"format":"f08-bundle-v1",
                              "sha256":{name:hashlib.sha256(data.encode("utf-8")).hexdigest()
                                        for name,data in contents.items()}})
        contents["manifest.json"] = manifest
        bundle = p/("report-"+run_id)
        if record[0] == "PUBLISHED":
            require(record[1] == manifest, "EXPORT_MANIFEST_MISMATCH")
            read_bundle(bundle, contents)
        else:
            if bundle.exists() or bundle.is_symlink():
                read_bundle(bundle, contents)
            else:
                stage = Path(tempfile.mkdtemp(dir=p,prefix=".bundle-"))
                try:
                    for name,data in contents.items():
                        atomic_write(stage/name, data)
                    sync_directory(stage)
                    os.rename(stage,bundle)
                    sync_directory(p)
                finally:
                    if stage.exists():
                        shutil.rmtree(stage)
            con.execute("UPDATE exports SET state='PUBLISHED',manifest=?,updated=? WHERE run_id=?",
                        (manifest,utcnow(),run_id))
    return bundle/"report.html"

def render(report):
    def e(v): return escape(str(v)) if v is not None else "—"
    def pct(v): return e(format(Decimal(v)*100,"+.2f")+"%") if v is not None else "—"
    labels = {"REVIEW":"검토","WAIT":"대기","BLOCKED":"보류"}
    out = []
    for r in report["rows"]:
        status = r["status"]
        out.append('<tr><th scope="row">'+e(r["instrument"])+'</th><td>'+e(r["price"])+' '+e(r["currency"])+'</td><td>'+e(r["entry_price"])+'</td><td>'+pct(r["gap"])+'</td><td class="'+status+'">'+labels[status]+'</td></tr>')
        historical = r.get("last_validated_quote")
        history_html = ""
        if historical:
            history_html = "<br>이전 검증 입력 (참고 전용·시장 검증 아님): "+e(historical["price"])+" "+e(historical["currency"])+" · "+e(historical["session_date"])+" · "+e(historical["source"])+" · 경과 "+e(historical["age_seconds"])+"초"
        approval = r.get("approval_evidence", {})
        if report["mode"] == "MANUAL" and approval:
            history_html += "<br>승인 선언: "+e(approval.get("qualification"))+" · 효력 시각 "+e(approval.get("effective_at"))+" · 로컬 기록 "+e(approval.get("recorded_at"))+" (인증 아님)"
        out.append('<tr class="details"><td colspan="5"><details><summary>근거 · '+e(r["session_date"])+'</summary><p>사유: '+e(r["reason"])+'<br>출처: '+e(r["source"])+'<br>평가 버전: '+e(r["target_version"])+'<br>유효기간: '+e(r["expires_at"])+history_html+'</p></details></td></tr>')
    mode = "합성 데이터" if report["mode"]=="SYNTHETIC" else "수동 입력 · 최신 세션 미검증 · 신호 차단"
    health = "일부 보류" if report["data_health"]=="INCOMPLETE" else "입력 검사 완료"
    return """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>QuanTrade — Field</title><style>
body{font:14px system-ui,sans-serif;background:#fafafa;color:#222;margin:0 auto;max-width:760px;padding:18px}header{display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid #bbb;padding-bottom:12px}h1{font-size:20px;margin:0}h2{font-size:16px;margin:20px 0 8px}p,summary{font-size:12px;color:#555}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:right;padding:9px 3px;border-bottom:1px solid #ddd}th:first-child,td:first-child{text-align:left}thead th{font-size:11px;color:#555}tbody th{font-size:12px;overflow-wrap:anywhere}.REVIEW{font-weight:700;color:#176748}.BLOCKED{color:#a05c00}.WAIT{color:#555}.details td{padding:3px 3px 9px;text-align:left}summary{cursor:pointer}.scroll{overflow-x:auto}@media(max-width:400px){body{padding:12px}th,td{font-size:11px}}</style><header><h1>QuanTrade / Field</h1><span>오프라인</span></header><h2>투자 기회 감시</h2><p>"""+e(mode)+" · "+e(health)+" · 스냅샷 "+e(report["as_of"])+"""</p><div class="scroll"><table><thead><tr><th>종목</th><th>종가</th><th>검토가</th><th>괴리율</th><th>상태</th></tr></thead><tbody>"""+''.join(out)+"""</tbody></table></div><p>괴리율 = (종가 − 검토가) / 검토가. 검토는 매수 권고가 아님.</p></html>"""

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",default="~/.quantrade-f08")
    sub = p.add_subparsers(dest="command",required=True)
    sub.add_parser("demo")
    init = sub.add_parser("template")
    run = sub.add_parser("run")
    run.add_argument("input")
    run.add_argument("--confirm-manual",action="store_true")
    approve = sub.add_parser("approve")
    approve.add_argument("input")
    approve.add_argument("instrument")
    approve.add_argument("version")
    approve.add_argument("--operator",required=True)
    approve.add_argument("--confirm-manual",action="store_true")
    view = sub.add_parser("show")
    view.add_argument("run_id")
    args = p.parse_args(argv)
    try:
        directory = private_dir(args.store)
        if args.command == "template":
            atomic_write(directory/"template.json",json.dumps(demo(),ensure_ascii=False,indent=2))
            print(directory/"template.json")
            return 0
        if args.command == "approve":
            require(args.confirm_manual,"MANUAL_CONFIRMATION_REQUIRED")
            doc = json.loads(Path(args.input).read_text(encoding="utf-8"))
            require(doc["schema"] == SCHEMA and doc["mode"] == "MANUAL","MANUAL_INPUT_REQUIRED")
            targets = [t for t in doc["targets"] if t["instrument"]==args.instrument and t["version"]==args.version]
            require(len(targets)==1,"AMBIGUOUS_TARGET")
            t = targets[0]
            require(t["state"]=="APPROVED" and instant(t["approved_at"]) <= datetime.now(timezone.utc),"INVALID_APPROVAL")
            ref = text(t["approval_ref"])
            require(not any(a.get("ref")==ref for a in doc["approvals"]),"APPROVAL_ALREADY_EXISTS")
            doc["approvals"].append(record_local_approval(directory,t,args.operator))
            name = "approved-"+digest(doc)+".json"
            atomic_write(directory/name,json.dumps(doc,ensure_ascii=False,indent=2))
            print(directory/name)
            return 0
        if args.command == "show":
            run_id = args.run_id
        else:
            started = utcnow()
            doc = demo() if args.command=="demo" else json.loads(Path(args.input).read_text(encoding="utf-8"))
            report = evaluate(doc,manual_confirmed=getattr(args,"confirm_manual",False))
            save_run(directory,doc,report,started)
            run_id = report["run_id"]
        print(publish_run(directory,run_id))
        return 0
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation, OverflowError, sqlite3.Error) as e:
        # Do not print private input content.
        reason = str(e) if re.fullmatch(r"[A-Z][A-Z_]+",str(e)) else type(e).__name__
        print("BLOCKED: "+reason)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
