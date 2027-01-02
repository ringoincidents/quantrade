"""Use existing Reference Vault for public BLS observations, not historical vintages."""
import argparse
import hashlib
import json
import sqlite3
import tempfile
from datetime import datetime,timezone
from pathlib import Path
import os
import bls_direct
from reference_store import open_private, ingest, observed_snapshot
from manual_portfolio import private_path

PROVIDER="BLS"
SERIES="US_MACRO_4"
RIGHTS="https://www.bls.gov/opub/copyright-information.htm"

def validate(raw,at):
    rows=bls_direct.parse(raw,at)
    if len(rows)!=4 or any(x["value"] is None or not x["observation_date"] for x in rows):
        raise ValueError("BLS_PARTIAL")
    return rows

def capture(path,loader=bls_direct.fetch,now=None):
    p=private_path(path)
    started=now or datetime.now(timezone.utc)
    raw=loader(started)
    at=now or datetime.now(timezone.utc)
    validate(raw,at)
    sha=hashlib.sha256(raw).hexdigest()
    db=open_private(p)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            existing=db.execute("SELECT captured_at,rights_ref FROM reference_captures WHERE provider=? AND series=? AND digest=? ORDER BY captured_at",(PROVIDER,SERIES,sha)).fetchone()
            if existing:
                if existing[1]!=RIGHTS:raise ValueError("RIGHTS_REFERENCE_MISMATCH")
                captured=existing[0]
            else:captured=at.isoformat()
            # Existing ingest validates the raw payload and its indexed rows.
            ingest(db,PROVIDER,SERIES,raw,captured_at=captured,rights_ref=RIGHTS,rights_confirmed=True)
        return {"state":"UNCHANGED" if existing else "CAPTURED","raw_sha256":sha}
    finally:db.close()

def read(path,now=None):
    p=private_path(path);at=now or datetime.now(timezone.utc)
    if not p.exists():raise ValueError("BLS_ARCHIVE_MISSING")
    db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
        s=observed_snapshot(db,PROVIDER,SERIES,at.isoformat())
        if s["state"]!="OBSERVED_ONLY":raise ValueError("BLS_ARCHIVE_MISSING")
        raw,rights=db.execute("SELECT raw,rights_ref FROM reference_captures WHERE provider=? AND series=? AND captured_at=? AND digest=?",(PROVIDER,SERIES,s["captured_at"],s["digest"])).fetchone()
        if rights!=RIGHTS:raise ValueError("RIGHTS_REFERENCE_MISMATCH")
        rows=validate(raw,datetime.fromisoformat(s["captured_at"]))
        for x in rows:
            x["age_calendar_days"]=(at.astimezone(bls_direct.ET).date()-datetime.fromisoformat(x["observation_date"]).date()).days
        return {"state":"ARCHIVE_VERIFIED","mode":"BLS_PERSISTED_REFERENCE","rows":rows,"group":"M",
                "checked_at":s["captured_at"],"raw_sha256":s["digest"],"indexed_rows":len(s["rows"]),
                "historical_only":True,"original_publication_time_verified":False,
                "decision_authorized":False,"order_authorized":False}
    finally:db.close()

class Cache:
    def __init__(self,path):self.path=path
    def get(self):
        try:return read(self.path)
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):
            return {"state":"ARCHIVE_UNAVAILABLE","mode":"BLS_PERSISTED_REFERENCE","rows":[],"checked_at":None,
                    "raw_sha256":None,"historical_only":True,"decision_authorized":False,"order_authorized":False}

def prove(path):
    p=private_path(path)
    if p.exists():raise ValueError("PROOF_REQUIRES_NEW_DB")
    captured=[]
    def load(now):
        raw=bls_direct.fetch(now);captured.append(raw);return raw
    c=capture(p,loader=load)
    first=read(p)
    if capture(p,loader=lambda _:captured[0])["state"]!="UNCHANGED":raise ValueError("DEDUP_FAILED")
    with tempfile.TemporaryDirectory() as t:
        target=Path(t)/"restored.sqlite"
        fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
        src=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True);dst=sqlite3.connect(target)
        try:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()!=("ok",) or dst.execute("PRAGMA foreign_key_check").fetchall():raise ValueError("RESTORE_INTEGRITY")
        finally:src.close();dst.close()
        restored=read(target)
        if restored!=first:raise ValueError("RESTORE_MISMATCH")
    return {"state":"BLS_PUBLIC_CAPTURE_REOPEN_RESTORE_PASS","source":bls_direct.URL,"rights":RIGHTS,
            "captured_at":first["checked_at"],"sha256":c["raw_sha256"],"indexed_rows":first["indexed_rows"],
            "series_count":len(first["rows"]),"original_publication_time_verified":False,"decision_authorized":False}

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("action",choices=("capture","show","prove"));ap.add_argument("--db",required=True)
    args=ap.parse_args();print(json.dumps({"capture":capture,"show":read,"prove":prove}[args.action](args.db),allow_nan=False))
