"""Optional archive handoff for existing public duty slots.
No additional provider calls. Disabled unless explicitly configured after review.
Never opens a personal portfolio database.
"""
import os
import sys
from pathlib import Path
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parents[2]
def modules():
    for folder in (ROOT/"verification/private-office",ROOT/"research/market_data_vault"):
        if str(folder) not in sys.path:sys.path.append(str(folder))
    import bls_archive,treasury_archive
    return bls_archive,treasury_archive

def configured():
    if os.environ.get("QT_PUBLIC_ARCHIVE_ENABLED")!="1":return None
    root=os.environ.get("QT_PUBLIC_ARCHIVE_ROOT")
    if not root:raise ValueError("PUBLIC_ARCHIVE_ROOT_REQUIRED")
    p=Path(root).absolute()
    if not p.is_dir() or p!=p.resolve():raise ValueError("PUBLIC_ARCHIVE_ROOT_INVALID")
    b,t=modules()
    t.directory(p/"treasury")
    b.private_path(p/"bls"/"reference.sqlite")
    # Archive root is market-only. The owner portfolio is never configured here.
    return {"treasury":p/"treasury","bls":p/"bls"/"reference.sqlite"}

def persist(config,sop,raw,url,now=None):
    if config is None:return None
    b,t=modules();at=now or datetime.now(timezone.utc)
    if sop=="UST_PAR":
        captured=t.capture(config["treasury"],now=at,loader=lambda _:(raw,url))
        result=t.read(config["treasury"],now=at)
        sha=captured["sha256"]
        if result["raw_sha256"]!=sha:raise ValueError("TREASURY_ARCHIVE_READBACK")
    elif sop=="BLS_V1":
        if url!=b.bls_direct.URL:raise ValueError("BLS_SOURCE")
        captured=b.capture(config["bls"],now=at,loader=lambda _:raw)
        result=b.read(config["bls"],now=at)
        sha=captured["raw_sha256"]
        if result["raw_sha256"]!=sha:raise ValueError("BLS_ARCHIVE_READBACK")
    else:raise ValueError("ARCHIVE_SOP")
    return {"state":"ARCHIVE_VERIFIED","raw_sha256":sha,"original_publication_time_verified":False}
