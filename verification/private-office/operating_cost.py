"""Owner-local expense journal in existing personal SQLite; no provider calls."""
import argparse,hashlib,json,re,sqlite3
from datetime import datetime,timezone
from decimal import Decimal,Context,localcontext
from pathlib import Path
from manual_portfolio import connect,private_path,timestamp
from portfolio_projection import require,number,text
from benchmark_reference import economic_result

def encode(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(x):return hashlib.sha256(encode(x).encode()).hexdigest()
def normalize(x):
    fields={"id","expense_ref","at","environment","category","kind","basis","currency","amount","fx_krw","included_in_nav","evidence_sha","void"}
    require(isinstance(x,dict) and set(x)==fields,"COST_FIELDS")
    for k in ("id","expense_ref"):require(re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}",x[k] or ""),"COST_ID")
    require(re.fullmatch(r"[0-9a-f]{64}",x["evidence_sha"] or ""),"COST_EVIDENCE")
    at=timestamp(x["at"]);require(at<=datetime.now(timezone.utc),"FUTURE_COST")
    require(x["environment"] in ("MANUAL","SCENARIO") and x["category"] in ("OPERATING","RD") and x["kind"] in ("SUBSCRIPTION","HOSTING","DATA","API","OTHER"),"COST_SCOPE")
    require(x["basis"] in ("CASH_PAID","ALLOCATED","NONCASH_ESTIMATE") and x["currency"] in ("KRW","USD"),"COST_BASIS")
    require(type(x["included_in_nav"]) is bool and type(x["void"]) is bool,"COST_FLAGS")
    amount=number(x["amount"],nonnegative=True);fx=number(x["fx_krw"],nonnegative=True) if x["fx_krw"] is not None else None
    require((x["currency"]=="KRW" and fx==1) or (x["currency"]=="USD" and (fx is None or fx>0)),"COST_FX")
    require(amount>0 or x["void"],"COST_AMOUNT")
    return {**x,"at":at.isoformat(),"amount":str(amount),"fx_krw":None if fx is None else str(fx)}
SCHEMA="""CREATE TABLE IF NOT EXISTS manual_cost_events(
 seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT NOT NULL,
 digest TEXT UNIQUE NOT NULL,prior TEXT,body TEXT NOT NULL);"""
def verified(db):
    active={};refs={}
    for ident,sha,prior,body in db.execute("SELECT id,digest,prior,body FROM manual_cost_events ORDER BY seq"):
        x=json.loads(body);require(normalize(x)==x and x["id"]==ident and digest({"prior":prior,"body":x})==sha,"COST_INTEGRITY")
        old=active.get(ident)
        require((old["digest"] if old else None)==prior,"COST_REVISION_CHAIN")
        if old:
            require(all(x[k]==old["body"][k] for k in ("environment","expense_ref")),"COST_IDENTITY_CHANGED")
        key=(x["environment"],x["expense_ref"])
        require(refs.get(key,ident)==ident,"DUPLICATE_EXPENSE")
        refs[key]=ident;active[ident]={"digest":sha,"body":x}
    return active
def append(path,document,prior=None):
    x=normalize(document);db=connect(path)
    try:
        db.execute(SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE");active=verified(db);old=active.get(x["id"])
            sha=digest({"prior":prior,"body":x})
            if old and old["digest"]==sha:return sha
            require((old["digest"] if old else None)==prior,"COST_REVISION_CONFLICT")
            if old:require(all(x[k]==old["body"][k] for k in ("environment","expense_ref")),"COST_IDENTITY_CHANGED")
            require(not any(y["body"]["environment"]==x["environment"] and y["body"]["expense_ref"]==x["expense_ref"] and k!=x["id"] for k,y in active.items()),"DUPLICATE_EXPENSE")
            db.execute("INSERT INTO manual_cost_events(id,digest,prior,body) VALUES(?,?,?,?)",(x["id"],sha,prior,encode(x)))
        return sha
    finally:db.close()
def report(path,start,end,environment="MANUAL",investment_pnl=None,coverage_confirmed=False):
    require(environment in ("MANUAL","SCENARIO"),"ENVIRONMENT")
    start,end=timestamp(start),timestamp(end);require(start<end,"PERIOD")
    p=private_path(path);active={}
    if p.exists():
        db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)
        try:
            db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='manual_cost_events'").fetchone():active=verified(db)
        finally:db.close()
    rows=[];unknown=0
    with localcontext(Context(prec=80)):
        totals={k:Decimal(0) for k in ("CASH_PAID","ALLOCATED","NONCASH_ESTIMATE")}
        for row in active.values():
            x=row["body"]
            if x["environment"]!=environment or x["void"] or not start<timestamp(x["at"])<=end:continue
            if x["fx_krw"] is None:unknown+=1;continue
            amount=number(x["amount"])*number(x["fx_krw"]);totals[x["basis"]]+=amount
            rows.append({"id":x["id"],"environment":environment,"currency":"KRW","category":x["category"],"basis":x["basis"],"amount":str(amount),"included_in_nav":x["included_in_nav"]})
        out={"state":"OWNER_REPORTED_COSTS","count":len(rows),"missing_fx":unknown,"totals_krw":{k:str(v) for k,v in totals.items()},"economic":None,"coverage_independently_verified":False}
        if coverage_confirmed is True and unknown==0 and investment_pnl is not None:
            out["economic"]=economic_result(investment_pnl,rows,environment=environment)
        return out
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--db",required=True);p.add_argument("--input",required=True);p.add_argument("--prior")
    a=p.parse_args();src=private_path(a.input)
    require(src.is_file() and src.stat().st_size<=8192,"INPUT")
    print(append(a.db,json.loads(src.read_text()),a.prior))

def allocate_reference(path,plan,expected_sha):
    """Reconcile existing CASH_PAID journal rows, never append duplicate expenses.
    Explicit weights only; unresolved FX, omitted invoice or stale revision blocks.
    """
    require(isinstance(plan,dict) and set(plan)=={"environment","start","end","weights","cost_revision_sha"} and digest(plan)==expected_sha,"ALLOCATION_PLAN")
    require(plan["environment"] in ("SCENARIO","MANUAL"),"ENVIRONMENT")
    start,end=timestamp(plan["start"]),timestamp(plan["end"]);require(start<end,"PERIOD")
    p=private_path(path);require(p.exists(),"COST_LEDGER_MISSING")
    db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON");db.execute("BEGIN");active=verified(db)
    finally:db.close()
    eligible={k:v for k,v in active.items() if not v["body"]["void"] and v["body"]["environment"]==plan["environment"] and v["body"]["basis"]=="CASH_PAID" and start<timestamp(v["body"]["at"])<=end}
    require(eligible and digest({k:v["digest"] for k,v in eligible.items()})==plan["cost_revision_sha"],"COST_VERSION_CHANGED")
    require(set(plan["weights"])==set(eligible),"ALLOCATION_COVERAGE")
    with localcontext(Context(prec=80)):
        totals={};total=Decimal(0)
        for k,v in eligible.items():
            x=v["body"];require(x["fx_krw"] is not None,"FX_MISSING")
            amount=number(x["amount"])*number(x["fx_krw"]);total+=amount
            w=plan["weights"][k];require(isinstance(w,dict) and w and all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}",n) and type(b) is int and 0<b<=10000 for n,b in w.items()) and sum(w.values())==10000,"WEIGHTS")
            for name,b in w.items():totals[name]=totals.get(name,Decimal(0))+amount*Decimal(b)/10000
        require(sum(totals.values())==total,"ALLOCATION_RECONCILIATION")
        return {"state":"REFERENCE_ALLOCATED","environment":plan["environment"],"total_cash_paid_krw":str(total),"allocation_krw":{k:str(v) for k,v in sorted(totals.items())},"additional_expense_created":False,"approved_method":False,"actual_cost_coverage_verified":False}
