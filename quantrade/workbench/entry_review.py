"""F08 close intake for the existing private workbench. No provider calls here.

The caller supplies an approved read-only response adapter. Only synthetic
fixtures can exercise REVIEW/WAIT until real session and approval gates pass.
No caller-supplied "verified" boolean can unlock a reference observation.
"""
import hashlib
from copy import deepcopy
from datetime import date
import json
import sqlite3
from contextlib import closing

from . import close_parity as parity
from . import local_report as report


def dispatch_eligible(directory, doc, row, started):
    """Check the exact target and stored declaration at the dispatch boundary."""
    check=dict(doc,quotes=[],as_of=report.utcnow())
    report.require(report.instant(check["as_of"])>=report.instant(started),
                   "REFERENCE_CLOCK_REGRESSION")
    current=report.evaluate(check,manual_confirmed=True)
    instrument=row["instrument"]
    fresh=next(x for x in current["rows"] if x["instrument"]==instrument)
    if fresh["reason"]!="MISSING_QUOTE" or fresh["target_ref"]!=row["target_ref"]:
        return False
    qualification=report.preflight_intake(directory,check,current,started)
    if qualification[instrument]!="LOCAL_DECLARATION_RECORDED_UNAUTHENTICATED":
        return False
    check["as_of"]=report.utcnow()
    report.require(report.instant(check["as_of"])>=report.instant(started),
                   "REFERENCE_CLOCK_REGRESSION")
    fresh=next(x for x in report.evaluate(check,manual_confirmed=True)["rows"]
               if x["instrument"]==instrument)
    return fresh["reason"]=="MISSING_QUOTE" and fresh["target_ref"]==row["target_ref"]


def provider_session(instrument, payload):
    """Display-only date for a uniquely identified symbol, including a stale response."""
    if not isinstance(payload, dict):
        return None
    symbol = instrument.split(":")[1]
    krx = report.market(instrument) == "KRX"
    if krx:
        rows = payload.get("OutBlock_1")
        if not isinstance(rows, list):
            return None
        matches = [r.get("BAS_DD") for r in rows if isinstance(r, dict) and r.get("ISU_CD") == symbol]
        raw = matches[0] if len(matches) == 1 else None
    else:
        raw = payload.get("from") if payload.get("symbol") == symbol and payload.get("status") == "OK" else None
    if type(raw) is not str or len(raw) != (8 if krx else 10):
        return None
    try:
        stamp = date.fromisoformat(raw).isoformat()
    except ValueError:
        return None
    return stamp if raw == (stamp.replace("-", "") if krx else stamp) else None


def run_fixture_once(directory, watchlist, read_close):
    """Serial replay for an isolated synthetic schedule. Same as_of binds the request.

    One store per schedule. No use for live providers, recovery or stale fallbacks.
    A crashed .lock requires review. Never clear a previous writer's lock.
    """
    from .reference_close import ReferenceClose
    doc = deepcopy(watchlist)
    report.require(doc["mode"] == "SYNTHETIC" and not isinstance(read_close, ReferenceClose)
                   and not doc.get("quotes") and "close_intake" not in doc, "FIXTURE_ONLY")
    doc["quotes"] = []
    report.evaluate(doc)
    folder = report.private_dir(directory)
    lock = folder / ".fixture-dispatch.lock"
    lock.mkdir(mode=0o700)
    try:
        db = folder / "runs.sqlite3"
        if db.exists():
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
                latest = read_latest_connection(con)
                report.require(latest["mode"] == "SYNTHETIC", "MIXED_STORE")
                prior = report.instant(latest["as_of"])
                requested = report.instant(doc["as_of"])
                report.require(prior <= requested, "OLDER_FIXTURE")
                if prior == requested:
                    raw = con.execute("SELECT input FROM runs WHERE id=?", (latest["run_id"],)).fetchone()[0]
                    saved = json.loads(raw)
                    report.require(saved.pop("close_intake", {}).get("scope") == "SYNTHETIC",
                                   "OTHER_FIXTURE_SOURCE")
                    saved["quotes"] = []
                    report.require(report.digest(saved) == report.digest(doc), "FIXTURE_REQUEST_CHANGED")
                    return latest
        return run(folder, doc, read_close)
    finally:
        lock.rmdir()


def run(directory, watchlist, read_close, *, reference_confirmed=False, capture_reference=False):
    """Read once per eligible target. Never persist raw responses or exceptions.

    read_close(instrument, session_date) returns payload, retrieved_at (aware
    datetime), revision, plus endpoint for KRX or adjusted for Massive.
    """
    started = report.utcnow()
    doc = deepcopy(watchlist)
    report.require(not doc.get("quotes"), "MIXED_QUOTES")
    doc["quotes"] = []
    synthetic = doc["mode"] == "SYNTHETIC"
    if capture_reference:
        report.require(not synthetic and reference_confirmed is True and 1<=len(doc["enabled"])<=3, "REFERENCE_SCOPE")
        doc["as_of"]=started
    initial = report.evaluate(doc, manual_confirmed=reference_confirmed is True)
    qualification = report.preflight_intake(directory, doc, initial, started)
    failures = {}
    sessions = {}
    for row in initial["rows"]:
        if row["reason"] != "MISSING_QUOTE":
            continue
        instrument = row["instrument"]
        # A local declaration scopes reference reads only. Provider permission
        # remains with the operator and the supplied read-only adapter.
        if not synthetic and qualification[instrument] != "LOCAL_DECLARATION_RECORDED_UNAUTHENTICATED":
            failures[instrument] = qualification[instrument]
            continue
        if capture_reference:
            # Revalidate the exact target and stored local declaration before
            # each callback. Never carry start-of-batch eligibility forward.
            # No DB transaction is held over external I/O.
            check = dict(doc, quotes=[], as_of=report.utcnow())
            report.require(report.instant(check["as_of"])>=report.instant(started),
                           "REFERENCE_CLOCK_REGRESSION")
            fresh = report.evaluate(check, manual_confirmed=True)
            current = next(x for x in fresh["rows"] if x["instrument"]==instrument)
            if current["reason"]!="MISSING_QUOTE" or current["target_ref"]!=row["target_ref"]:
                failures[instrument]="REFERENCE_APPROVAL_CHANGED"
                continue
            current_qualification = report.preflight_intake(directory, check, fresh, started)
            if current_qualification[instrument]!="LOCAL_DECLARATION_RECORDED_UNAUTHENTICATED":
                failures[instrument]=current_qualification[instrument]
                continue
            # Re-evaluate again after DB I/O, at the dispatch boundary.
            check["as_of"]=report.utcnow()
            report.require(report.instant(check["as_of"])>=report.instant(started),
                           "REFERENCE_CLOCK_REGRESSION")
            current=next(x for x in report.evaluate(check, manual_confirmed=True)["rows"]
                         if x["instrument"]==instrument)
            if current["reason"]!="MISSING_QUOTE" or current["target_ref"]!=row["target_ref"]:
                failures[instrument]="REFERENCE_APPROVAL_CHANGED"
                continue
        session = date.fromisoformat(row["session_date"])
        try:
            from .reference_close import ReferenceClose
            if isinstance(read_close,ReferenceClose):
                report.require(capture_reference and not synthetic,
                               "REFERENCE_CAPTURE_REQUIRED")
                raw=read_close(instrument,session,dispatch_check=lambda:
                               dispatch_eligible(directory,doc,row,started))
            else:
                raw=read_close(instrument,session)
            observed = provider_session(instrument, raw["payload"])
            if observed is not None:
                sessions[instrument] = observed
            params = dict(instrument=instrument, session=session, retrieved_at=raw["retrieved_at"])
            venue = report.market(instrument)
            if venue == "KRX":
                obs = parity.parse_krx_daily(raw["payload"], endpoint=raw["endpoint"], **params)
            else:
                obs = parity.parse_massive_daily(raw["payload"], adjusted=raw["adjusted"], **params)
            sessions[instrument] = obs.session.isoformat()
            close = report.instant(doc["expected_sessions"][venue]["close_at"])
            upper=report.instant(report.utcnow() if capture_reference else doc["as_of"])
            lower=max(close,report.instant(started)) if capture_reference else close
            report.require(lower <= obs.retrieved_at <= upper, "RETRIEVAL_TIME")
            report.require(type(raw["revision"]) is int and raw["revision"] >= 1, "REVISION")
            doc["quotes"].append(dict(
                instrument=instrument, session_date=session.isoformat(), currency=obs.currency,
                price=format(obs.price, "f"), source=("SYNTHETIC/" if synthetic else "") + obs.provider,
                source_ref=obs.source_ref, price_basis=obs.basis, observed_at=close.isoformat(),
                retrieved_at=obs.retrieved_at.isoformat(), available_at=obs.retrieved_at.isoformat(),
                revision=raw["revision"], finality="FINAL" if synthetic else "UNVERIFIED",
                corporate_action_status="CLEAR" if synthetic else "UNVERIFIED"))
        except OSError:
            failures[instrument] = "CLOSE_SOURCE_UNAVAILABLE"
        except ValueError as exc:
            failures[instrument] = ("REFERENCE_APPROVAL_CHANGED" if str(exc)=="REFERENCE_APPROVAL_CHANGED"
                                    else "CLOSE_RESPONSE_INVALID")
        except (KeyError, TypeError, OverflowError, AttributeError):
            failures[instrument] = "CLOSE_RESPONSE_INVALID"
    if capture_reference:
        finished=report.utcnow()
        report.require(report.instant(finished)>=report.instant(started) and all(
            report.instant(q["retrieved_at"])<=report.instant(finished) for q in doc["quotes"]), "REFERENCE_CLOCK_REGRESSION")
        doc["as_of"]=finished
    doc["close_intake"] = {"failures": failures, "provider_sessions": sessions, "scope": "SYNTHETIC" if synthetic else "REFERENCE"}
    result = evaluate(doc)
    report.save_run(directory, doc, result, started)
    report.publish_run(directory, result["run_id"])
    return result


def evaluate(doc):
    result = report.evaluate(doc, manual_confirmed=True)
    intake = doc.get("close_intake", {})
    for row in result["rows"]:
        instrument = row["instrument"]
        # Absence of this key denotes a legacy report. Preserve its digest contract.
        if "provider_sessions" in intake:
            stamp = intake["provider_sessions"].get(instrument)
            report.require(stamp is None or date.fromisoformat(stamp).isoformat() == stamp,
                           "INVALID_PROVIDER_SESSION")
            row["provider_session"] = stamp
            row["close_state"] = ("SYNTHETIC_FINAL" if doc["mode"] == "SYNTHETIC"
                                  and row["status"] in ("REVIEW", "WAIT") else "UNVERIFIED")
        failure = intake.get("failures", {}).get(instrument)
        if row["reason"] == "MISSING_QUOTE" and failure in (
                "CLOSE_SOURCE_UNAVAILABLE", "CLOSE_RESPONSE_INVALID", "LOCAL_RECORD_NOT_FOUND",
                "LOCAL_RECORD_MISMATCH", "LOCAL_RECORD_AFTER_AS_OF", "REFERENCE_APPROVAL_CHANGED"):
            row["reason"] = failure
        if row["reason"] == "QUOTE_NOT_FINAL" and intake.get("scope") == "REFERENCE":
            quotes = [q for q in doc["quotes"] if q["instrument"] == instrument]
            if len(quotes) == 1 and quotes[0]["source"] in ("KRX", "MASSIVE"):
                row["source"] = quotes[0]["source"]
                row["reference_price"] = str(report.decimal(quotes[0]["price"]))
    return result


def read_latest(db):
    """Read a single immutable publication. Never fall back past a failed run."""
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        return read_latest_connection(con)


def read_latest_connection(con, *, display_history=False):
    """Validate publication on the caller's private, fresh connection."""
    con.execute("PRAGMA query_only=ON")
    con.execute("PRAGMA trusted_schema=OFF")
    con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4_000_000)
    con.execute("BEGIN")
    report.check_store_version(con)
    result = con.execute("""SELECT r.id,r.input,r.report,r.finished,e.state,e.manifest
        FROM runs r LEFT JOIN exports e ON e.run_id=r.id
        ORDER BY r.finished DESC,r.rowid DESC LIMIT 1""").fetchone()
    report.require(result is not None, "NO_REPORT")
    run_id, raw, stored, finished, state, manifest = result
    report.require(state == "PUBLISHED", "PUBLICATION_PENDING")
    report.require(not con.execute("SELECT 1 FROM rejected_runs WHERE recorded_at>=? LIMIT 1",
                                   (finished,)).fetchone(), "NEWER_RUN_REJECTED")
    doc, saved, proof = json.loads(raw), json.loads(stored), json.loads(manifest)
    report.require(report.digest(doc) == run_id == saved["run_id"] == proof["run_id"], "IDENTITY")
    encoded = json.dumps(saved, ensure_ascii=False, indent=2).encode()
    report.require(proof["format"] == "f08-bundle-v1" and
                   hashlib.sha256(encoded).hexdigest() == proof["sha256"]["report.json"], "DIGEST")
    # Historical annotations have their own provenance. Only show recomputed
    # fields here and never render stored HTML or operator names.
    current = evaluate(doc)
    report.require(len(saved["rows"]) == len(current["rows"]), "ROW_COUNT")
    for row, old in zip(current["rows"], saved["rows"]):
        report.require(all(old[k] == value for k, value in row.items()), "ROW_MISMATCH")
        if display_history and row["status"] == "BLOCKED" and old.get("last_validated_quote"):
            # Use the timestamp only. Verify the frozen annotation against the input
            # identified by mode, symbol, session and revision, never reuse its price.
            prior = old["last_validated_quote"]
            key = report.canonical([doc["mode"], row["instrument"], prior["session_date"], prior["revision"]])
            record = con.execute("SELECT body,hash FROM inputs WHERE kind='quote' AND identity=?", (key,)).fetchone()
            report.require(record is not None, "HISTORY_MISSING")
            quote = json.loads(record[0])
            report.require(report.digest(quote) == record[1] and quote["instrument"] == row["instrument"]
                           and all(quote[k] == prior[k] for k in ("session_date", "revision", "retrieved_at"))
                           and report.instant(quote["observed_at"]) <= report.instant(quote["retrieved_at"])
                           <= report.instant(doc["as_of"]), "HISTORY_MISMATCH")
            row["prior_received_at"] = quote["retrieved_at"]
    return current
