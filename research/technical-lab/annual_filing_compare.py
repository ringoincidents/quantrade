"""Research-only annual filing comparison. Manual mapped facts, no automated XBRL extraction.
Does not certify source facts, predict, value or authorize trades.
"""
from datetime import date,timedelta
from decimal import Decimal,localcontext
import re
SCHEMA="qt-annual-filing-comparison-v1"
FIELDS=("revenue","gross_profit","operating_income","cfo","capex")
def require(ok,msg):
    if not ok:raise ValueError(msg)
def day(s):
    require(isinstance(s,str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",s),"INVALID_DATE")
    return date.fromisoformat(s)
def money(x):
    require(isinstance(x,str) and re.fullmatch(r"-?\d{1,18}(\.\d{1,6})?",x),"INVALID_DECIMAL")
    return Decimal(x)
def ratio(a,b):
    return None if a is None or b is None or b<=0 else float(a/b*100)
def normalize(row,cutoff):
    require(row.get("scope") in ("CONSOLIDATED_CONTINUING","CONSOLIDATED_NO_DISCONTINUED") and row.get("accounting")=="US_GAAP","SCOPE_OR_ACCOUNTING_UNSUPPORTED")
    require(row.get("currency")=="USD" and row.get("scale") in ("1","1000","1000000"),"UNIT_UNSUPPORTED")
    require(row.get("capex_basis") in ("PPE_ONLY","PPE_AND_INTANGIBLES"),"CAPEX_BASIS_UNSUPPORTED")
    require(row.get("cfo_scope")==row["scope"] and row.get("capex_scope")==row["scope"],"CASH_FLOW_SCOPE_MISMATCH")
    start,end,filed=map(day,(row["start"],row["end"],row["filed"]))
    require(350<=(end-start).days+1<=380 and end<filed,"INVALID_ANNUAL_PERIOD")
    require(row.get("form")=="10-K" and re.fullmatch(r"\d{10}-\d{2}-\d{6}",row.get("accession","")),"ORIGINAL_10K_REQUIRED")
    require(re.fullmatch(r"\d{10}",row.get("cik","")) and row["accession"][:10]==row["cik"],"ISSUER_ID_MISMATCH")
    require(row.get("source","").startswith("https://www.sec.gov/Archives/edgar/data/") and row["accession"].replace("-","") in row["source"],"SOURCE_BINDING_REQUIRED")
    require(row.get("basis")=="MANUAL_ORIGINAL_FILING_TRANSCRIPTION" and isinstance(row.get("notes"),str) and row["notes"].strip(),"MAPPING_EVIDENCE_REQUIRED")
    require(set(row.get("facts",{}))==set(FIELDS),"FIELD_SET_MISMATCH")
    known=filed+timedelta(days=2)
    if known>cutoff:return None
    values={};refs={}
    for k,v in row["facts"].items():
        if v is None:values[k]=None;refs[k]=None;continue
        require(isinstance(v,dict) and isinstance(v.get("locator"),str) and v["locator"].strip(),"FACT_LOCATOR_REQUIRED")
        values[k]=money(v["value"])*Decimal(row["scale"]);refs[k]=v["locator"]
    require(values["revenue"] is None or values["revenue"]>0,"INVALID_REVENUE")
    require(values["capex"] is None or values["capex"]>=0,"CAPEX_MUST_BE_POSITIVE_OUTFLOW")
    require(values["gross_profit"] is None or values["revenue"] is None or values["gross_profit"]<=values["revenue"],"GROSS_PROFIT_EXCEEDS_REVENUE")
    return {**{k:row[k] for k in ("cik","start","end","filed","accession","source","scope","capex_basis","notes")},"available_date_bound":known.isoformat(),"values":values,"locators":refs}
def describe(r):
    v=r["values"];rev=v["revenue"];fcf=None if v["cfo"] is None or v["capex"] is None else v["cfo"]-v["capex"]
    return {"gross_margin_pct":ratio(v["gross_profit"],rev),"operating_margin_pct":ratio(v["operating_income"],rev),"cfo_margin_pct":ratio(v["cfo"],rev),"capex_margin_pct":ratio(v["capex"],rev),"simple_fcf_usd":None if fcf is None else str(fcf),"simple_fcf_margin_pct":ratio(fcf,rev)}
def growth(a,b):
    return None if a is None or b is None or b<=0 else float((a/b-1)*100)
def compare(bundle):
    require(bundle.get("schema")==SCHEMA and isinstance(bundle.get("rows"),list),"INVALID_BUNDLE")
    cutoff=day(bundle["as_of"]);groups={};blocked=[]
    with localcontext() as c:
        c.prec=40
        for row in bundle["rows"]:
            r=normalize(row,cutoff)
            if r is None:blocked.append({"cik":row["cik"],"end":row["end"],"reason":"NOT_AVAILABLE_AT_CUTOFF"});continue
            groups.setdefault(r["cik"],[]).append(r)
        out=[]
        for cik,rows in sorted(groups.items()):
            rows.sort(key=lambda r:r["end"])
            require(len({r["end"] for r in rows})==len(rows),"DUPLICATE_OR_REVISED_PERIOD_UNRESOLVED")
            current=rows[-1];prior=rows[-2] if len(rows)>1 else None
            v=current["values"];m=describe(current)
            comparable=prior is not None and day(current["start"])==day(prior["end"])+timedelta(days=1) and current["accession"]==prior["accession"] and current["scope"]==prior["scope"] and current["capex_basis"]==prior["capex_basis"]
            if comparable:
                pv=prior["values"];pm=describe(prior)
                m["revenue_yoy_pct"]=growth(v["revenue"],pv["revenue"])
                m["operating_income_yoy_pct"]=growth(v["operating_income"],pv["operating_income"])
                m["cfo_yoy_pct"]=growth(v["cfo"],pv["cfo"])
                m["simple_fcf_yoy_pct"]=growth(Decimal(m["simple_fcf_usd"]) if m["simple_fcf_usd"] is not None else None,Decimal(pm["simple_fcf_usd"]) if pm["simple_fcf_usd"] is not None else None)
            else:m.update({k:None for k in ("revenue_yoy_pct","operating_income_yoy_pct","cfo_yoy_pct","simple_fcf_yoy_pct")})
            out.append({"cik":cik,"period_end":current["end"],"period_start":current["start"],"accession":current["accession"],"source":current["source"],"available_date_bound":current["available_date_bound"],"scope":current["scope"],"capex_basis":current["capex_basis"],"values_usd":{k:None if x is None else str(x) for k,x in v.items()},"locators":current["locators"],"metrics":m,"prior_same_filing_comparable":comparable,"prior_period_end":prior["end"] if prior else None,"notes":current["notes"]})
    pairwise=[]
    for i,a in enumerate(out):
        for b in out[i+1:]:
            close=abs((day(a["period_end"])-day(b["period_end"])).days)<=45 and abs((day(a["period_start"])-day(b["period_start"])).days)<=45
            pairwise.append({"issuers":[a["cik"],b["cik"]],"periods_near":close,"operating_comparison":"DESCRIPTIVE_ONLY" if close else "BLOCKED_PERIOD_MISMATCH","fcf_comparison":"DESCRIPTIVE_ONLY" if close and a["capex_basis"]==b["capex_basis"] else "BLOCKED_CAPEX_OR_PERIOD_MISMATCH"})
    return {"status":"MANUAL_FILING_RESEARCH_ONLY","as_of":bundle["as_of"],"companies":out,"blocked":blocked,"pairwise":pairwise,"limitations":["Manual original-filing transcription, not verified XBRL parser or complete amendment search.","Conservative filed date +2 calendar days, not verified intraday publication or full point-in-time coverage.","FCF is CFO minus reported cash capex only; not normalized FCFF or FCFE; excludes financing principal, acquisitions and other cash obligations.","US GAAP annual non-financial operating companies only; no valuation, forecast, ranking or order authority."]}
if __name__=="__main__":
    import sys,json,hashlib
    from pathlib import Path
    require(len(sys.argv)==4,"usage: annual_filing_compare.py input.json expected-sha256 output.json")
    b=Path(sys.argv[1]).read_bytes();h=hashlib.sha256(b).hexdigest();require(h==sys.argv[2],"INPUT_HASH_MISMATCH")
    out=compare(json.loads(b));out["input_sha256"]=h;out["code_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    with open(sys.argv[3],"x") as f:json.dump(out,f,indent=2,allow_nan=False);f.write("\n")
    print(json.dumps(out,allow_nan=False))
