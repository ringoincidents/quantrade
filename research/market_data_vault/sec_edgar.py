"""Bounded, approval-gated SEC research pilot. No scheduler or trading authority."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import stat
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

from official_reference import SEC_RIGHTS, sec
from reference_store import open_private, ingest, observed_snapshot, MAX_BODY
from private_backup import private_dir, write_new, sync_dir
from quantrade.capabilities.sec_valuation_inputs import build_handoff

ROOT = Path("/srv/qt-stage-a-verification/sec-edgar")
CONTACT = "QT_SEC_CONTACT_EMAIL"
FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A"}
ACCESSION = r"[0-9]{10}-[0-9]{2}-[0-9]{6}"
DOC = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}"

class Blocked(ValueError):
    pass

def require(ok, code):
    if not ok:
        raise Blocked(code)

def contact():
    value = os.environ.get(CONTACT, "")
    require(len(value) <= 254 and re.fullmatch(
        r"[A-Za-z0-9.!#$%&'*+/=?^_\x60{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", value),
        "SEC_CONTACT_MISSING_OR_INVALID")
    return value

def utc(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(dt.tzinfo is not None, "SEC_TIMEZONE_REQUIRED")
    return dt.astimezone(timezone.utc)

def submissions(data, cik):
    require(re.fullmatch(r"[0-9]{10}", cik) and str(data["cik"]).zfill(10) == cik, "SEC_CIK")
    recent = data["filings"]["recent"]
    keys = ("accessionNumber", "form", "filingDate", "reportDate", "acceptanceDateTime", "primaryDocument")
    require(all(isinstance(recent[k], list) for k in keys), "SEC_SUBMISSION_SHAPE")
    require(len({len(recent[k]) for k in keys}) == 1 and len(recent[keys[0]]) <= 10000, "SEC_SUBMISSION_SHAPE")
    records = {}
    for acc, form, filed, period, accepted, doc in zip(*(recent[k] for k in keys)):
        if form not in FORMS:
            continue
        require(re.fullmatch(ACCESSION, acc) and re.fullmatch(DOC, doc) and ".." not in doc, "SEC_SUBMISSION_ID")
        require(date.fromisoformat(period) <= date.fromisoformat(filed), "SEC_SUBMISSION_PERIOD")
        accepted = utc(accepted).isoformat()
        require(acc not in records, "SEC_DUPLICATE_ACCESSION")
        records[acc] = dict(form=form, filed=filed, period=period, accepted=accepted, doc=doc)
    require(records, "SEC_SUBMISSIONS_EMPTY")
    return records

def normalize_submissions(data, cik):
    return [(json.dumps([acc, row["form"], row["doc"], row["filed"]], separators=(",", ":")),
             row["period"], row["accepted"], "UTC_TIMESTAMP", acc)
            for acc, row in submissions(data, cik).items()]

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class Transport:
    """One host, one fixed lock for the whole pilot; no retries or redirects."""
    def __init__(self):
        contact()
        self.calls = 0
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def get(self, url):
        require(self.calls < 3, "SEC_REQUEST_BUDGET")
        require(re.fullmatch(
            r"https://(?:data\.sec\.gov/(?:submissions/CIK[0-9]{10}\.json|api/xbrl/companyfacts/CIK[0-9]{10}\.json)|www\.sec\.gov/Archives/edgar/data/[0-9]+/[0-9]{18}/[A-Za-z0-9][A-Za-z0-9_.-]{0,199})",
            url) and ".." not in url, "SEC_URL_BLOCKED")
        # Wait before every request, including the first after a process crash.
        # Caller holds the same host-wide lock throughout. No burst capacity.
        time.sleep(0.55)
        self.calls += 1
        try:
            req = Request(url, headers={"User-Agent": "QuanTrade research " + contact(),
                       "Accept-Encoding": "identity", "Accept": "application/json, text/html, application/xhtml+xml"})
            with self.opener.open(req, timeout=15) as response:
                require(response.status == 200, "SEC_HTTP_STATUS")
                raw = response.read(MAX_BODY + 1)
        except Exception:
            # Do not emit URL, request headers, exception text or traceback.
            raise Blocked("SEC_HTTP_STOP") from None
        require(0 < len(raw) <= MAX_BODY, "SEC_BODY_LIMIT")
        return raw

def locked(root):
    root = private_dir(root)
    require(root.stat().st_uid == os.geteuid(), "SEC_ROOT_OWNER")
    fd = os.open(root / "requests.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.geteuid() and not st.st_mode & 0o077, "SEC_LOCK_PERMISSIONS")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd)
        raise

def collect(cik, acc, approval_ref):
    contact()
    require(re.fullmatch(r"[0-9]{10}", cik) and re.fullmatch(ACCESSION, acc), "SEC_INPUT")
    require(re.fullmatch(r"[A-Za-z0-9._:-]{1,100}", approval_ref), "SEC_APPROVAL_REF_REQUIRED")
    fd = locked(ROOT)
    try:
        # Consume the approval once, before the first request. Failure/crash remains
        # an attempt; no automatic repeat. All references share the same host lock.
        attempt = ROOT / ("attempt-" + hashlib.sha256(approval_ref.encode()).hexdigest() + ".json")
        try:
            write_new(attempt, json.dumps({"cik":cik,"accession":acc,
                "state":"ATTEMPT_RESERVED","reserved_at":datetime.now(timezone.utc).isoformat()},
                sort_keys=True, separators=(",", ":")).encode())
            sync_dir(ROOT)
        except FileExistsError:
            raise Blocked("SEC_APPROVAL_ALREADY_ATTEMPTED") from None
        transport = Transport()
        su = transport.get("https://data.sec.gov/submissions/CIK" + cik + ".json")
        st = datetime.now(timezone.utc).isoformat()
        filing = submissions(json.loads(su), cik).get(acc)
        require(filing is not None and filing["form"] in ("10-K", "10-K/A"), "SEC_ANNUAL_ACCESSION_REQUIRED")
        cf = transport.get("https://data.sec.gov/api/xbrl/companyfacts/CIK" + cik + ".json")
        ct = datetime.now(timezone.utc).isoformat()
        rows = sec(json.loads(cf, parse_float=Decimal), cik)
        url = "https://www.sec.gov/Archives/edgar/data/" + str(int(cik)) + "/" + acc.replace("-", "") + "/" + filing["doc"]
        document = transport.get(url)
        dt = datetime.now(timezone.utc).isoformat()
        require(b"<html" in document.lower()[:65536], "SEC_PRIMARY_DOCUMENT_FORMAT")
        digest = hashlib.sha256(document).hexdigest()
        report = build_handoff(cik, acc, filing, rows, ct, hashlib.sha256(cf).hexdigest(), digest)
        # Preserve exact bytes; a filing artifact is untrusted HTML, never rendered.
        path = ROOT / (digest + ".filing")
        if not path.exists():
            write_new(path, document)
        else:
            require(path.is_file() and not path.is_symlink() and path.stat().st_size == len(document)
                    and hashlib.sha256(path.read_bytes()).hexdigest() == digest, "SEC_FILING_HASH_CONFLICT")
        db = open_private(ROOT / "reference.sqlite")
        try:
            s = ingest(db, "SEC_SUBMISSIONS", cik, su, captured_at=st, rights_ref=SEC_RIGHTS, rights_confirmed=True)
            c = ingest(db, "SEC", cik, cf, captured_at=ct, rights_ref=SEC_RIGHTS, rights_confirmed=True)
            snapshot = observed_snapshot(db, "SEC", cik, ct)
            require(snapshot["digest"] == c and snapshot["state"] == "OBSERVED_ONLY", "SEC_VAULT_REPLAY")
        finally:
            db.close()
        manifest = dict(report, submissions_sha256=s, companyfacts_sha256=c, filing_sha256=digest,
                        filing_url=url, submissions_captured_at=st, filing_captured_at=dt,
                        approval_ref=approval_ref, requests=transport.calls, rights_ref=SEC_RIGHTS)
        raw = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        m = hashlib.sha256(raw).hexdigest()
        write_new(ROOT / (m + ".json"), raw)
        sync_dir(ROOT)
        return m
    finally:
        os.close(fd)

def main():
    p = argparse.ArgumentParser(description="SEC isolated one-shot; no operational DB")
    p.add_argument("--collect", action="store_true")
    p.add_argument("--cik", required=True)
    p.add_argument("--accession", required=True)
    p.add_argument("--approval-ref", required=True)
    args = p.parse_args()
    try:
        require(args.collect, "SEC_COLLECTION_NOT_ENABLED")
        manifest = collect(args.cik, args.accession, args.approval_ref)
        print("SEC_CAPTURE_REVIEW_REQUIRED " + manifest)
    except Exception:
        print("SEC_COLLECTION_BLOCKED")
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
