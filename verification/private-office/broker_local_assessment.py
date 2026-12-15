"""Local read-only portfolio diagnostics from verified broker archive.
Never interpret buying power as cash or securities-only weights as NAV weights.
No network, no orders, no external output of private facts.
"""
import os,sys,json,hashlib
from datetime import datetime,timezone
from decimal import Decimal,localcontext,Context
from pathlib import Path
import broker_archive as a
from portfolio_projection import number
from ips_diagnostic import load,stress_bucket_returns

def assess(s,p):
    with localcontext(Context(prec=80)):
        d=lambda v:number(v,nonnegative=True)
        fx=None if s["fx_usd_krw"] is None else d(s["fx_usd_krw"])
        totals={"KRW":Decimal(0),"USD":Decimal(0)}
        grouped={}
        for acc in s["accounts"]:
            for h in acc["holdings"]:
                key=(h["currency"],h["symbol"])
                if key[0] not in totals:raise ValueError("CURRENCY")
                v=d(h["market_value"]);totals[key[0]]+=v
                r=grouped.setdefault(key,{"currency":key[0],"symbol":key[1],"value_native":Decimal(0),"quantity":Decimal(0)})
                r["value_native"]+=v;r["quantity"]+=d(h["quantity"])
        if any(totals[k]!=d(s["securities_native"][k]) for k in totals):raise ValueError("TOTAL_MISMATCH")
        total=totals["KRW"]+totals["USD"]*fx if fx is not None else totals["KRW"] if totals["USD"]==0 else None
        if (total is None)!=(s["securities_value_krw"] is None):raise ValueError("TOTAL_MISMATCH")
        if total is not None and total!=Decimal(s["securities_value_krw"]):raise ValueError("TOTAL_MISMATCH")
        rows=[]
        for r in grouped.values():
            v=r["value_native"] if r["currency"]=="KRW" else r["value_native"]*fx if fx is not None else None
            w=v/total if v is not None and total is not None and total>0 else None
            rows.append({**{k:str(v) for k,v in r.items()},"value_krw":None if v is None else str(v),"securities_weight_fraction":None if w is None else str(w)})
        rows.sort(key=lambda x:Decimal(x["securities_weight_fraction"] or "0"),reverse=True)
        weights=[Decimal(x["securities_weight_fraction"]) for x in rows if x["securities_weight_fraction"] is not None]
        return {"schema":"QT-LOCAL-PORTFOLIO-REFERENCE-v1","source":"TOSS_REST","as_of":s["finished_at"],"positions":rows,
          "securities_value_krw":None if total is None else str(total),"top3_securities_weight_fraction":str(sum(weights[:3])) if total and len(weights)==len(rows) else None,
          "hhi_securities":str(sum(w*w for w in weights)) if total and len(weights)==len(rows) else None,
          "policy_target_bps":p["allocation_bps"],"policy_mode":"INACTIVE_REFERENCE",
          "hypothetical_target_stress":stress_bucket_returns({k:0 if k=="cash" else -2000 for k in p["allocation_bps"]}),
          "cash_balance":None,"nav":None,"actual_drawdown":None,"rebalance":None,
          "blocked":["CASH_BALANCE_UNRECONCILED","OPEN_ORDERS_UNVERIFIED","ASSET_CLASSIFICATION_UNVERIFIED","LOOKTHROUGH_UNVERIFIED","INDEPENDENT_REVIEW_PENDING"],
          "decision_authorized":False,"order_authorized":False}

def main():
    os.umask(0o077)
    a.check()
    day=datetime.now(a.KST).date().isoformat()
    src=a.ROOT/(day+".json")
    a.verify(src)
    obj=json.loads(a.private_file(src).read_bytes())
    result=assess(obj["observation"],load())
    result["source_sha256"]=obj["sha256"]
    raw=a.canon(result)
    envelope=a.canon({"sha256":hashlib.sha256(raw).hexdigest(),"report":result})
    dst=a.ROOT/("portfolio-"+day+".json")
    if dst.exists():
        if a.private_file(dst).read_bytes()!=envelope:raise ValueError("REPORT_CONFLICT")
    else:a.atomic(dst,envelope)
    if a.private_file(dst).read_bytes()!=envelope:raise ValueError("READBACK")
    print("QT_PORTFOLIO_REFERENCE_ARCHIVED INTEGRITY_PASS order_authorized=false",flush=True)

def selftest():
    s={"finished_at":"2026-12-08T10:00:00+00:00","fx_usd_krw":"1400.12","accounts":[{"holdings":[{"currency":"KRW","symbol":"FIXTURE_KR","market_value":"1000","quantity":"1"},{"currency":"USD","symbol":"FIXTURE_US","market_value":"2.5","quantity":"1"}]}],"securities_native":{"KRW":"1000","USD":"2.5"},"securities_value_krw":"4500.300"}
    r=assess(s,load())
    assert Decimal(r["securities_value_krw"])==Decimal("4500.300")
    assert r["nav"] is None and r["rebalance"] is None and not r["order_authorized"]
    assert abs(Decimal(r["top3_securities_weight_fraction"])-1)<Decimal("1e-25")
    print("QT_PORTFOLIO_REFERENCE_SELFTEST_PASS")
if __name__=="__main__":
    try:
        if sys.argv[1:]==["--test"]:selftest()
        elif not sys.argv[1:]:main()
        else:raise ValueError("MODE")
    except Exception:
        print("QT_PORTFOLIO_REFERENCE_BLOCKED",flush=True);sys.exit(2)
