"""Prototype of Vault producer/export and backup/restore, NOT a second database.
No network, no permanent hosting. Trusted exclusive POSIX filesystem only.
"""
import json, os, tempfile
from pathlib import Path
from datetime import datetime, timezone
import industrial_vault_export as consumer

def sync_dir(p):
    fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def write_new(p,b):
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(b);f.flush();os.fsync(f.fileno())

def encode(obj):
    return (json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()

def destination(path):
    p=Path(path).absolute()
    consumer.private_root(p.parent)
    consumer.need(p==p.resolve() and not p.exists() and not p.is_symlink(),"NEW_DESTINATION_REQUIRED")
    return p

def publish(dest,files,manifest,digest):
    # Manifest is last, completion requires independent verify, not just existence.
    dest.mkdir(mode=0o700)
    sync_dir(dest.parent)
    for filename,b in sorted(files.items()):write_new(dest/filename,b)
    write_new(dest/"manifest.json",manifest)
    sync_dir(dest);sync_dir(dest.parent)
    report=consumer.run(dest,digest)
    return {"state":"VERIFIED","manifest_sha256":digest,"sources":len(report["sources"]),"network_requests":0}

def pack(intake,review_sha,dest):
    """Input: private directory of six source-id named raw files + pinned review.json.
    Review binds source identities, exact raw hashes and explicit rights. Attestation only.
    """
    intake=consumer.private_root(intake);dest=destination(dest)
    consumer.need(isinstance(review_sha,str) and consumer.HASH.fullmatch(review_sha),"REVIEW_PIN_REQUIRED")
    raw_review=consumer.read_private(intake/"review.json",65536)
    consumer.need(consumer.sha(raw_review)==review_sha,"REVIEW_HASH_MISMATCH")
    r=json.loads(raw_review)
    consumer.need(isinstance(r,dict) and r.get("schema")=="qt-industrial-intake-review-v1" and r.get("rights_attested") is True and r.get("independent_rights_verified") is False,"REVIEW_REQUIRED")
    consumer.need(isinstance(r.get("review_ref"),str) and bool(r["review_ref"].strip()),"REVIEW_REFERENCE_REQUIRED")
    entries=r.get("entries")
    consumer.need(isinstance(entries,list) and len(entries)==len(consumer.DEFS),"DATASET_SET_MISMATCH")
    files={};manifest_entries=[];ids=set();names={"review.json"}
    for e in entries:
        consumer.need(isinstance(e,dict),"INVALID_REVIEW_ENTRY")
        id=e.get("id")
        consumer.need(id in consumer.DEFS and id not in ids,"DATASET_SET_MISMATCH");ids.add(id)
        provider,fmt,vintage,unit,limit=consumer.DEFS[id]
        consumer.need((e.get("provider"),e.get("format"),e.get("vintage"),e.get("unit"))==(provider,fmt,vintage,unit),"SERIES_IDENTITY_MISMATCH")
        consumer.need(e.get("availability_basis")=="REVISED_SNAPSHOT_NOT_PIT","AVAILABILITY_BASIS_MISMATCH")
        consumer.need(e.get("retention_allowed") is True and e.get("backup_allowed") is True,"RETENTION_OR_BACKUP_UNCONFIRMED")
        consumer.need(isinstance(e.get("rights_evidence_sha256"),str) and consumer.HASH.fullmatch(e["rights_evidence_sha256"]),"RIGHTS_EVIDENCE_REQUIRED")
        consumer.need(consumer.timestamp(e.get("captured_at"))>=datetime(2026,11,24,tzinfo=timezone.utc),"CAPTURE_TOO_EARLY")
        name=id+"."+fmt.lower();names.add(name)
        b=consumer.read_private(intake/name,limit);digest=consumer.sha(b)
        consumer.need(e.get("sha256")==digest and e.get("bytes")==len(b),"REVIEW_RAW_MISMATCH")
        filename=digest+"."+fmt.lower()
        consumer.need(filename not in files,"DUPLICATE_PAYLOAD")
        files[filename]=b
        manifest_entries.append({k:e[k] for k in ("id","provider","format","vintage","unit","availability_basis","captured_at","sha256","bytes","rights_evidence_sha256","retention_allowed","backup_allowed")} | {"filename":filename})
    consumer.need(ids==set(consumer.DEFS) and {p.name for p in intake.iterdir()}==names,"INTAKE_FILE_SET_MISMATCH")
    manifest=encode({"schema":consumer.SCHEMA,"purpose":"REVISED_HISTORY_DESCRIPTIVE_ONLY","rights_attested":True,"independent_rights_verified":False,"review_ref":r["review_ref"],"review_sha256":review_sha,"entries":sorted(manifest_entries,key=lambda e:e["id"])})
    digest=consumer.sha(manifest)
    # Preflight on a temporary private directory, using exactly the bytes to publish.
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        trial=Path(tmp)
        for name,b in files.items():write_new(trial/name,b)
        write_new(trial/"manifest.json",manifest)
        consumer.run(trial,digest)
    return {**publish(dest,files,manifest,digest),"state":"PACKED"}

def verify(root,digest):
    root=consumer.private_root(root)
    report=consumer.run(root,digest)
    m=json.loads(consumer.read_private(root/"manifest.json",65536))
    consumer.need(isinstance(m.get("review_sha256"),str) and consumer.HASH.fullmatch(m["review_sha256"]),"REVIEW_PIN_REQUIRED")
    for e in m["entries"]:
        consumer.need(e.get("retention_allowed") is True and e.get("backup_allowed") is True and isinstance(e.get("rights_evidence_sha256"),str) and consumer.HASH.fullmatch(e["rights_evidence_sha256"]),"BACKUP_RIGHTS_UNCONFIRMED")
    return {"state":"VERIFIED","manifest_sha256":digest,"sources":len(report["sources"]),"network_requests":0}

def copy(root,digest,dest,*,rights_confirmed=False,mode="BACKED_UP"):
    consumer.need(rights_confirmed is True,"COPY_RIGHTS_UNCONFIRMED")
    root=consumer.private_root(root);dest=destination(dest)
    verify(root,digest)
    data,meta=consumer.load_bundle(root,digest)
    manifest=consumer.read_private(root/"manifest.json",65536)
    consumer.need(consumer.sha(manifest)==digest,"MANIFEST_HASH_MISMATCH")
    m=json.loads(manifest)
    files={e["filename"]:data[e["id"]] for e in m["entries"]}
    result=publish(dest,files,manifest,digest)
    return {**result,"state":mode}

def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    a=sub.add_parser("pack");a.add_argument("intake");a.add_argument("review_sha");a.add_argument("destination")
    a=sub.add_parser("verify");a.add_argument("source");a.add_argument("manifest_sha")
    for action in ("backup","restore"):
        a=sub.add_parser(action);a.add_argument("source");a.add_argument("manifest_sha");a.add_argument("destination");a.add_argument("--rights-confirmed",action="store_true")
    a=p.parse_args()
    if a.action=="pack":result=pack(a.intake,a.review_sha,a.destination)
    elif a.action=="verify":result=verify(a.source,a.manifest_sha)
    else:result=copy(a.source,a.manifest_sha,a.destination,rights_confirmed=a.rights_confirmed,mode="RESTORED" if a.action=="restore" else "BACKED_UP")
    print(json.dumps(result))
if __name__=="__main__":main()
