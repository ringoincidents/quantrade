"""Read bounded, public-only duty projection. File owner is a deployment boundary,
not an independent source verification or authority. No private data or raw errors.
"""
import hashlib,json,os,re,stat
from pathlib import Path
from datetime import datetime,timezone,date
from portfolio_projection import require,number
SERIES={"UST_PAR":("UST_PAR_2Y","UST_PAR_10Y"),"BLS_V1":("CUSR0000SA0","CUSR0000SA0L1E","CES0000000001","LNS14000000")}
STATES={"COLLECTED","BLOCKED","MISSED","READY","RUNNING","NOT_RUN","CORRUPT"}
MAX=32768
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(x):return hashlib.sha256(canonical(x)).hexdigest()
def validate(p,now):
    require(set(p)-{"research"}=={"schema","environment","generated_at","jobs","periods","hq_unknown","trade_authorized"} and p["schema"]=="QT_PUBLIC_OFFICE_PROJECTION_V1" and p["trade_authorized"] is False,"PROJECTION_SCHEMA")
    require(p["environment"] in ("SCENARIO","PUBLIC_REFERENCE"),"ENVIRONMENT")
    at=p["generated_at"];require(type(at) is int and 0<=at<=now,"PROJECTION_TIME")
    require(p["hq_unknown"] is None or type(p["hq_unknown"]) is int and 0<=p["hq_unknown"]<=100000,"HQ_COUNT")
    require(set(p["jobs"])==set(SERIES),"JOB_SET")
    for sop,x in p["jobs"].items():
        require(set(x)=={"state","due","archive","observed_at","source_sha","values"} and x["state"] in STATES and x["archive"] in ("VERIFIED_LOCAL_READBACK","NOT_VERIFIED"),"JOB_SCHEMA")
        require(x["due"] is None or type(x["due"]) is int and 0<=x["due"]<=at,"DUE")
        require(isinstance(x["values"],dict),"VALUES")
        if x["values"]:
            require(x["state"]=="COLLECTED" and x["archive"]=="VERIFIED_LOCAL_READBACK" and set(x["values"])==set(SERIES[sop]),"ARCHIVE_GATE")
            require(isinstance(x["source_sha"],str) and re.fullmatch(r"[a-f0-9]{64}",x["source_sha"]),"SOURCE_SHA")
            obs=datetime.fromisoformat(x["observed_at"])
            require(obs.utcoffset() is not None and x["due"]<=int(obs.timestamp())<=at,"OBSERVED_TIME")
            for v in x["values"].values():
                require(set(v)=={"date","value"} and date.fromisoformat(v["date"])<=obs.date(),"OBSERVATION")
                n=number(v["value"]);require(abs(n)<=1000000000,"RANGE")
        else:require(x["observed_at"] is None and x["source_sha"] is None,"EMPTY_VALUES")
    require(set(p["periods"])<={"DAILY","WEEKLY","MONTHLY","QUARTERLY","ANNUAL"},"PERIOD_SET")
    for x in p["periods"].values():
        require(set(x)=={"end","coverage_complete","all_completed"} and type(x["end"]) is int and 0<=x["end"]<=at and type(x["coverage_complete"]) is bool and type(x["all_completed"]) is bool,"PERIOD")
        require(not x["all_completed"] or x["coverage_complete"],"FALSE_COMPLETION")
    if "research" in p:
        require(p["environment"]=="SCENARIO" and isinstance(p["research"],list) and len(p["research"])<=100,"RESEARCH_SCOPE")
        seen=set()
        for x in p["research"]:
            require(set(x)=={"id","state","deadline","trials","derivative_count","adopted"} and re.fullmatch(r"[A-Za-z0-9_-]{1,64}",x["id"]) and x["id"] not in seen and x["adopted"] is False,"RESEARCH_ROW")
            seen.add(x["id"]);require(x["state"] in ("ACTIVE","BLOCKED","REVIEW_REQUIRED","EVALUATOR_REVIEW_REQUIRED","REVIEW_PENDING","RETROSPECTIVE_CONTAMINATION_UNRESOLVED","DEFERRED_UNDERPOWERED","BLOCKED_COMPLEXITY"),"RESEARCH_STATE")
            require(datetime.fromisoformat(x["deadline"]).utcoffset() is not None,"DEADLINE")
            require(set(x["trials"])<={"RESERVED","FAILED","ABORTED","COMPLETED"} and all(type(n) is int and 0<=n<=100000 for n in x["trials"].values()) and type(x["derivative_count"]) is int and 0<=x["derivative_count"]<=10,"RESEARCH_COUNTS")
    return p
def read(path,expected_uid,now=None):
    now=int(datetime.now(timezone.utc).timestamp()) if now is None else now
    path=Path(path)
    require(path.is_absolute() and path==path.resolve() and type(expected_uid) is int and expected_uid>=0,"PROJECTION_PATH")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd);require(stat.S_ISREG(st.st_mode) and st.st_uid==expected_uid and st.st_nlink==1 and stat.S_IMODE(st.st_mode) in (0o600,0o640) and st.st_size<=MAX,"PROJECTION_FILE")
        with os.fdopen(fd,"rb",closefd=False) as f:raw=f.read(MAX+1)
    finally:os.close(fd)
    require(len(raw)<=MAX,"PROJECTION_SIZE")
    obj=json.loads(raw)
    require(set(obj)=={"body","sha256"} and canonical(obj)==raw and digest(obj["body"])==obj["sha256"],"PROJECTION_HASH")
    body=validate(obj["body"],now)
    return {**body,"projection_age_seconds":now-body["generated_at"],"freshness_state":"STALE" if now-body["generated_at"]>3600 else "RECENT_PROJECTION","independent_source_verified":False}
