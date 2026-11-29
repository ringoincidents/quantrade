# Read-only consumer of a private Vault-exported snapshot bundle.
# Not a new store or independent source/rights verifier. POSIX trusted filesystem only.
import hashlib, io, json, os, re, stat
from pathlib import Path
from datetime import datetime, timezone
from openpyxl import load_workbook
from semi_lead_lag import IDS,VINTAGE,parse_csv,analyze
from wsts_history import PIN,parse,summarize
SCHEMA="qt-industrial-research-export-v1"
WSTS="WSTS_WORLD_BILLINGS_2026_09"
DEFS={WSTS:("WSTS","XLSX","2026-09","MONTHLY_NOMINAL_USD_THOUSANDS",2000000),
      **{i:("ALFRED","CSV",VINTAGE,"PERCENT_SA" if i=="CAPUTLG3344S" else "INDEX_SA" if i=="IPG3344S" else "NOMINAL_USD_MILLIONS_SA",262144) for i in IDS}}
HASH=re.compile(r"^[a-f0-9]{64}$")
def need(ok,msg):
    if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def timestamp(s):
    need(isinstance(s,str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z",s),"UTC_REQUIRED")
    return datetime.fromisoformat(s.replace("Z","+00:00"))
def has_git_metadata(directory):
    marker = directory / ".git"
    # Linked worktrees use a file. Managed sandboxes can mount empty marker directories.
    return marker.is_symlink() or marker.is_file() or (marker / "HEAD").exists()

def private_root(path):
    p=Path(path).absolute()
    need(p==p.resolve() and p.is_dir(),"PRIVATE_PATH_REQUIRED")
    need(not any(has_git_metadata(a) for a in (p,*p.parents)),"REPOSITORY_PATH_FORBIDDEN")
    need(p.stat().st_uid==os.getuid() and stat.S_IMODE(p.stat().st_mode)&0o077==0,"PRIVATE_DIRECTORY_REQUIRED")
    return p
def read_private(p,maxsize):
    need(p.is_file() and not p.is_symlink(),"FILE_UNAVAILABLE")
    st=p.stat()
    need(st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)&0o077==0,"PRIVATE_FILE_REQUIRED")
    need(st.st_size<=maxsize,"SIZE_LIMIT")
    with p.open("rb") as f:b=f.read(maxsize+1)
    need(len(b)<=maxsize,"SIZE_LIMIT")
    return b
def load_bundle(root,expected_manifest_sha):
    root=private_root(root)
    need(isinstance(expected_manifest_sha,str) and HASH.fullmatch(expected_manifest_sha),"PIN_REQUIRED")
    encoded=read_private(root/"manifest.json",65536)
    need(sha(encoded)==expected_manifest_sha,"MANIFEST_HASH_MISMATCH")
    m=json.loads(encoded)
    need(isinstance(m,dict) and m.get("schema")==SCHEMA and m.get("purpose")=="REVISED_HISTORY_DESCRIPTIVE_ONLY","INVALID_MANIFEST")
    need(m.get("rights_attested") is True and m.get("independent_rights_verified") is False,"RIGHTS_ATTESTATION_REQUIRED")
    need(isinstance(m.get("review_ref"),str) and bool(m["review_ref"].strip()),"REVIEW_REFERENCE_REQUIRED")
    entries=m.get("entries")
    need(isinstance(entries,list) and len(entries)==len(DEFS),"DATASET_SET_MISMATCH")
    data={}; meta=[]; names={"manifest.json"}
    for e in entries:
        id=e.get("id");need(id in DEFS and id not in data,"DATASET_SET_MISMATCH")
        provider,fmt,vintage,unit,limit=DEFS[id]
        need((e.get("provider"),e.get("format"),e.get("vintage"),e.get("unit"))==(provider,fmt,vintage,unit),"SERIES_IDENTITY_MISMATCH")
        need(e.get("availability_basis")=="REVISED_SNAPSHOT_NOT_PIT","AVAILABILITY_BASIS_MISMATCH")
        t=timestamp(e.get("captured_at"));need(t>=datetime(2026,11,24,tzinfo=timezone.utc),"CAPTURE_TOO_EARLY")
        digest=e.get("sha256");need(isinstance(digest,str) and HASH.fullmatch(digest),"PAYLOAD_HASH_REQUIRED")
        filename=digest+"."+fmt.lower()
        need(e.get("filename")==filename,"FILENAME_MISMATCH")
        need(filename not in names,"DUPLICATE_PAYLOAD")
        names.add(filename)
        b=read_private(root/filename,limit)
        need(sha(b)==digest and len(b)==e.get("bytes"),"PAYLOAD_MISMATCH")
        if id==WSTS:need(digest==PIN,"WSTS_PIN_MISMATCH")
        data[id]=b
        meta.append({k:e[k] for k in ("id","provider","vintage","unit","sha256","bytes","captured_at","availability_basis")})
    need(set(data)==set(DEFS) and {p.name for p in root.iterdir()}==names,"FILE_SET_MISMATCH")
    return data,meta
def run(root,expected_manifest_sha):
    data,meta=load_bundle(root,expected_manifest_sha)
    # Revalidate archive container bounds before opening; no network retrieval.
    import zipfile
    with zipfile.ZipFile(io.BytesIO(data[WSTS])) as z:
        need(len(z.infolist())<=100 and sum(x.file_size for x in z.infolist())<=20000000,"ZIP_LIMIT")
        need("xl/workbook.xml" in z.namelist(),"INVALID_XLSX")
    wb=load_workbook(io.BytesIO(data[WSTS]),read_only=True,data_only=True,keep_links=False)
    try:
        need(set(wb.sheetnames)=={"Monthly Data","3MMA"},"SHEET_SCHEMA")
        need(all(s.max_row<=2000 and s.max_column<=200 for s in wb),"SHEET_BOUNDS")
        raw,ma=parse(wb["Monthly Data"]),parse(wb["3MMA"])
        check=summarize(raw,ma)["reconciliation"]
        need(not check["regionalSumExceptions"] and not check["movingAverageExceptions"],"RECONCILIATION_FAILED")
    finally:wb.close()
    inputs={};coverage=[]
    for id in IDS:
        x,missing=parse_csv(data[id],id);inputs[id]=x;coverage.append({"id":id,"rows":len(x),"explicit_missing":missing})
    return {"status":"REVISED_HISTORY_DESCRIPTIVE_ONLY","manifestSha256":expected_manifest_sha,"sources":meta,"coverage":coverage,"results":analyze(inputs,ma),"networkRequests":0,"limitations":["Read-only research export; external rights declaration not independently authenticated.","Revised snapshots not contemporaneous PIT data; no predictions or orders."]}
if __name__=="__main__":
    import sys
    need(len(sys.argv)==4,"Usage: python industrial_vault_export.py private_dir expected_manifest_sha output.json")
    out=run(sys.argv[1],sys.argv[2])
    dest=Path(sys.argv[3]).absolute()
    private_root(dest.parent)
    fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:json.dump(out,f,allow_nan=False,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
    print(json.dumps({"status":out["status"],"networkRequests":0,"manifestSha256":out["manifestSha256"]}))
