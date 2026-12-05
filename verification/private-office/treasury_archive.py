"""Read verified persisted official Treasury reference; no market or execution authority.

The existing Treasury adapter owns source parsing and the archive schema.
The existing office renderer owns descriptive rate calculations. One explicit
fetch only in capture/prove; office access never contacts the provider.
"""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import treasury_pilot as vault
import treasury_view as view
from manual_portfolio import private_path
from portfolio_projection import require

def directory(path):
    p=Path(path).expanduser().absolute()
    require(p==p.resolve() and p.is_dir(), "PRIVATE_DIRECTORY_REQUIRED")
    require(p.stat().st_uid==os.getuid() and stat.S_IMODE(p.stat().st_mode)==0o700,"PRIVATE_DIRECTORY_REQUIRED")
    private_path(p/"treasury_yields.sqlite")
    return p

def capture(path, *, now=None, loader=view.fetch):
    root=directory(path)
    requested=now or datetime.now(timezone.utc)
    year=requested.astimezone(view.ET).year
    raw,url=loader(year)
    now=now or datetime.now(timezone.utc)
    require(url==vault.official_url(year),"SOURCE_MISMATCH")
    require(b"<!DOCTYPE" not in raw.upper() and b"<!ENTITY" not in raw.upper(),"UNSAFE_XML")
    view.parse(raw,year,now)
    # Refuse to follow pre-existing archive links or unsafe private files.
    rawdir=root/"sha256"
    if rawdir.exists():
        directory(rawdir)
        digest=hashlib.sha256(raw).hexdigest()
        for suffix in (".xml",".json"):
            private_path(rawdir/(digest+suffix))
    old=os.umask(0o077)
    try:
        result=vault.archive_and_index(root,raw,year,url,now.isoformat())
    finally:
        os.umask(old)
    return result

def read(path, *, now=None):
    now=now or datetime.now(timezone.utc)
    root=directory(path)
    dbpath=private_path(root/"treasury_yields.sqlite")
    require(dbpath.exists(),"ARCHIVE_NOT_CAPTURED")
    db=sqlite3.connect(dbpath.as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        captures=db.execute("SELECT sha256,source_url,collector_seen_utc,source_year,byte_size FROM archive_batches ORDER BY collector_seen_utc DESC LIMIT 2").fetchall()
        require(bool(captures),"ARCHIVE_NOT_CAPTURED")
        require(len(captures)==1 or captures[0][2]!=captures[1][2],"AMBIGUOUS_CAPTURE")
        digest,url,seen,year,size=captures[0]
        require(len(digest)==64 and all(c in "0123456789abcdef" for c in digest),"INVALID_DIGEST")
        require(url==vault.official_url(year),"SOURCE_MISMATCH")
        seen_at=datetime.fromisoformat(seen)
        require(seen_at.utcoffset() is not None and seen_at<=now,"CAPTURE_TIME_INVALID")
        folder=directory(root/"sha256")
        rawpath=private_path(folder/(digest+".xml"))
        require(0<size<=vault.MAX_XML_BYTES and rawpath.stat().st_size==size,"RAW_SIZE_MISMATCH")
        raw=rawpath.read_bytes()
        require(hashlib.sha256(raw).hexdigest()==digest,"RAW_HASH_MISMATCH")
        require(b"<!DOCTYPE" not in raw.upper() and b"<!ENTITY" not in raw.upper(),"UNSAFE_XML")
        meta=private_path(folder/(digest+".json"))
        require(meta.stat().st_size<=4096,"INVALID_MANIFEST")
        manifest=json.loads(meta.read_text())
        require(manifest=={"sha256":digest,"source_url":url,"collector_seen_utc":seen,"source_year":year,"byte_size":size,"original_publication_time_verified":False},"MANIFEST_MISMATCH")
        expected=vault.parse_annual_xml(raw,year)
        rows=db.execute("SELECT source_series,observation_date,value_percent,originally_public_at_utc,collector_seen_utc FROM yield_versions WHERE batch_sha256=?",(digest,)).fetchall()
        want={(f"UST_PAR_{k}",d,v,None,seen) for k,values in expected.items() for d,v in values}
        require(len(rows)==len(want) and set(rows)==want,"INDEX_RAW_MISMATCH")
        a=dict(expected["2Y"]); b=dict(expected["10Y"])
        require(bool(a) and bool(b) and max(a)==max(b),"LATEST_PAIR_MISSING")
        # All measurements are capture-time observations, not point-in-time
        # historical vintages. Reuse office's exact descriptive calculations.
        data=view.summarize([(d,a[d],b[d]) for d in sorted(a.keys()&b.keys())],now)
        require(data["observation_date"]<=seen_at.astimezone(view.ET).date().isoformat(),"OBSERVATION_AFTER_CAPTURE")
        return {"state":"ARCHIVE_VERIFIED","mode":"PERSISTED_OFFICIAL_REFERENCE",
                "source":url,"checked_at":seen,"raw_sha256":digest,"data":data,
                "refresh_mode":"EXPLICIT_COLLECTOR_ONLY","historical_only":True,
                "decision_authorized":False,"order_authorized":False}
    finally:
        db.close()

class ArchiveCache:
    def __init__(self,path):self.path=path
    def get(self,refresh=False):
        try:return read(self.path)
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):
            return {"state":"ARCHIVE_UNAVAILABLE","mode":"PERSISTED_OFFICIAL_REFERENCE",
                    "historical_only":True,"data":None,"decision_authorized":False,"order_authorized":False}

def prove(path):
    # Bounded live smoke in disposable private directory, no raw upload.
    root=directory(path)
    require(not any(root.iterdir()),"PROOF_REQUIRES_EMPTY_DIRECTORY")
    result=capture(root)
    now=datetime.now(timezone.utc)
    first=read(root,now=now)
    require(capture(root,now=now,loader=lambda year:(
        (root/"sha256"/(result["sha256"]+".xml")).read_bytes(),vault.official_url(year)))["status"]=="unchanged","DEDUP_FAILED")
    with tempfile.TemporaryDirectory() as tmp:
        dest=Path(tmp)
        shutil.copytree(root/"sha256",dest/"sha256")
        old=os.umask(0o077)
        try:vault.restore_private_index(dest)
        finally:os.umask(old)
        restored=read(dest,now=now)
        require(restored==first,"RESTORE_MISMATCH")
    return {"state":"PUBLIC_SOURCE_CAPTURE_REOPEN_RESTORE_PASS","source":first["source"],
            "captured_at":first["checked_at"],"observation_date":first["data"]["observation_date"],
            "raw_sha256":first["raw_sha256"],"rows_by_series":result["rows_by_series"],
            "original_publication_time_verified":False,"actual_latest_session_verified":False,
            "decision_authorized":False,"order_authorized":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=("capture","show","prove"))
    p.add_argument("--dir",required=True)
    a=p.parse_args()
    result={"capture":capture,"show":read,"prove":prove}[a.command](a.dir)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))

if __name__=="__main__":main()
