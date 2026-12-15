"""Fixed public H.10 and SEC adapter using existing Reference Vault."""
import argparse,hashlib,json,os,sqlite3,tempfile,re
from datetime import datetime,timezone,date
from pathlib import Path
from urllib.request import Request,build_opener,HTTPRedirectHandler
from official_reference import FX_URL,FX_RIGHTS,SEC_RIGHTS
from reference_store import open_private,ingest,observed_snapshot,normalize_raw,MAX_BODY
from manual_portfolio import private_path
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
def contract(provider,series,contact=None):
    if (provider,series)==("FED_H10","KRW_USD"):return FX_URL,FX_RIGHTS,"QuanTrade public reference verification"
    if provider=="SEC" and re.fullmatch(r"\d{10}",series):
        if not isinstance(contact,str) or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",contact):raise ValueError("SEC_CONTACT_REQUIRED")
        return "https://data.sec.gov/api/xbrl/companyfacts/CIK"+series+".json",SEC_RIGHTS,"QuanTrade "+contact
    raise ValueError("SOURCE_NOT_ALLOWED")
def fetch(url,agent):
    with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":agent}),timeout=20) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("SOURCE_RESPONSE")
        raw=r.read(MAX_BODY+1)
    if not 0<len(raw)<=MAX_BODY:raise ValueError("SOURCE_SIZE")
    return raw
def capture(path,provider,series,*,contact=None,loader=fetch,now=None):
    p=private_path(path)
    url,rights,agent=contract(provider,series,contact)
    raw=loader(url,agent);at=now or datetime.now(timezone.utc)
    rows=normalize_raw(provider,series,raw)
    if any(r[1]>at.date().isoformat() or (r[4] and r[4]>at.date().isoformat()) for r in rows):raise ValueError("FUTURE_REFERENCE")
    sha=hashlib.sha256(raw).hexdigest();db=open_private(p)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT captured_at,rights_ref FROM reference_captures WHERE provider=? AND series=? AND digest=? ORDER BY captured_at LIMIT 1",(provider,series,sha)).fetchone()
            if old and old[1]!=rights:raise ValueError("RIGHTS_DRIFT")
            ingest(db,provider,series,raw,captured_at=old[0] if old else at.isoformat(),rights_ref=rights,rights_confirmed=True)
        return {"state":"UNCHANGED" if old else "CAPTURED","sha256":sha}
    finally:db.close()
def read(path,provider,series,now=None):
    p=private_path(path);at=now or datetime.now(timezone.utc)
    db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
        s=observed_snapshot(db,provider,series,at.isoformat())
        if s["state"]!="OBSERVED_ONLY":raise ValueError("REFERENCE_MISSING")
        latest=max(s["rows"],key=lambda x:x[1])
        return {"state":"ARCHIVE_VERIFIED","source":provider,"series":series,"capture_at":s["captured_at"],
            "sha256":s["digest"],"rows":len(s["rows"]),"latest_observation":latest[1],
            "latest_value":latest[2] if provider=="FED_H10" else None,"release_date":latest[4] if provider=="FED_H10" else None,
            "age_days":(at.date()-date.fromisoformat(latest[1])).days,
            "original_publication_time_verified":False,"decision_authorized":False,"order_authorized":False}
    finally:db.close()
def prove(path):
    p=private_path(path)
    if p.exists():raise ValueError("FRESH_DB_REQUIRED")
    raw=[]
    def load(url,agent):
        raw.append(fetch(url,agent));return raw[0]
    capture(p,"FED_H10","KRW_USD",loader=load)
    first=read(p,"FED_H10","KRW_USD")
    if capture(p,"FED_H10","KRW_USD",loader=lambda *_:raw[0])["state"]!="UNCHANGED":raise ValueError("DEDUP")
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/"restored.sqlite"
        fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        src=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True);dst=sqlite3.connect(target)
        try:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()!=("ok",):raise ValueError("RESTORE")
        finally:src.close();dst.close()
        if read(target,"FED_H10","KRW_USD")!=first:raise ValueError("RESTORE_MISMATCH")
    return {**first,"state":"FX_PUBLIC_CAPTURE_REOPEN_RESTORE_PASS"}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--db",required=True);args=p.parse_args()
    print(json.dumps(prove(args.db)))
