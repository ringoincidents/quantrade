"""Fixed multicycle protocol. Revised WSTS context is not historically available.
Original annual manual transcription; no normalized earnings or valuation.
"""
from annual_filing_compare import require,day,money
from datetime import timedelta,date
from statistics import median
from collections import Counter
from decimal import Decimal,localcontext
import hashlib,io,json,re
from pathlib import Path
from openpyxl import load_workbook
from wsts_probe import acquire
from wsts_history import PIN,parse,summarize
SCHEMA="qt-multicycle-original-facts-v1"
ISSUERS={"0001045810":range(2016,2027),"0000002488":range(2016,2026)}
def majority_year(start,end):
    years=Counter((start+timedelta(days=i)).year for i in range((end-start).days+1))
    y,n=years.most_common(1)[0]
    return y if n*2>sum(years.values()) else None
def stats(rows):
    vals=[r["margin_pct"] for r in rows]
    growth=[r["revenue_yoy_pct"] for r in rows if r["revenue_yoy_pct"] is not None]
    return {"n":len(vals),"median_margin_pct":median(vals) if vals else None,"min_margin_pct":min(vals) if vals else None,"max_margin_pct":max(vals) if vals else None,"median_revenue_yoy_pct":median(growth) if growth else None,"revenue_growth_n":len(growth)}
def calc(bundle,annual):
    require(bundle.get("schema")==SCHEMA,"SCHEMA")
    cutoff=day(bundle["as_of"]);groups={k:[] for k in ISSUERS};seen=set();blocked=[]
    with localcontext() as ctx:
        ctx.prec=40
        for r in bundle["rows"]:
            cik=r["cik"];require(cik in ISSUERS,"UNKNOWN_ISSUER")
            start,end,filed=map(day,(r["start"],r["end"],r["filed"]))
            require(end.year in ISSUERS[cik] and 350<=(end-start).days+1<=380 and end<filed,"INVALID_ANNUAL_PERIOD")
            key=(cik,end.year);require(key not in seen,"DUPLICATE_YEAR");seen.add(key)
            require(r["form"]=="10-K" and r["basis"]=="ORIGINAL_OWN_YEAR_US_GAAP" and r["currency"]=="USD" and r["scale"]=="1000000","BASIS")
            require(r["scope"] in ("AS_ORIGINALLY_REPORTED_CONSOLIDATED","CONTINUING_OPERATIONS"),"SCOPE")
            acc=r["accession"];require(re.fullmatch(r"\d{10}-\d{2}-\d{6}",acc),"ACCESSION")
            base=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/"
            require(r["source"].startswith(base) and r["index"]==base+acc+"-index.htm","SOURCE_BINDING")
            require(isinstance(r["locator"],str) and r["locator"].strip() and isinstance(r["notes"],str) and r["notes"].strip() and type(r["growth_comparable_to_prior"]) is bool,"EVIDENCE_REQUIRED")
            if filed+timedelta(days=2)>cutoff:blocked.append({"cik":cik,"year":end.year,"reason":"NOT_AVAILABLE"});continue
            rev,op=money(r["revenue"]),money(r["ebit"]);require(rev>0,"REVENUE")
            yr=majority_year(start,end);g=None
            if yr in annual and yr-1 in annual:
                require(annual[yr]>0 and annual[yr-1]>0,"INDUSTRY_VALUE")
                g=float((Decimal(str(annual[yr]))/Decimal(str(annual[yr-1]))-1)*100)
            groups[cik].append({**r,"fiscal_year":end.year,"industry_calendar_year":yr,"industry_growth_pct":g,"industry_group":"UNKNOWN" if g is None else "POSITIVE" if g>0 else "NEGATIVE" if g<0 else "FLAT","margin_pct":float(op/rev*100),"revenue_yoy_pct":None})
        out=[]
        for cik,rows in groups.items():
            rows.sort(key=lambda r:r["end"]);prev=None;streak=0;longest=0
            for r in rows:
                if prev is not None:
                    require(day(r["start"])>day(prev["end"]),"OVERLAPPING_YEARS")
                    consecutive=day(r["start"])==day(prev["end"])+timedelta(days=1) and r["fiscal_year"]==prev["fiscal_year"]+1
                    if consecutive and r["growth_comparable_to_prior"] and r["scope"]==prev["scope"]:
                        r["revenue_yoy_pct"]=float((money(r["revenue"])/money(prev["revenue"])-1)*100)
                    streak=streak+1 if consecutive else 1
                else:streak=1
                longest=max(longest,streak);prev=r
            signs={s:stats([r for r in rows if r["industry_group"]==s]) for s in ("POSITIVE","NEGATIVE","FLAT","UNKNOWN")}
            gate=longest>=8 and signs["POSITIVE"]["n"]>=3 and signs["NEGATIVE"]["n"]>=3
            out.append({"cik":cik,"missing_years":sorted(set(ISSUERS[cik])-{r["fiscal_year"] for r in rows}),"longest_consecutive":longest,"all":stats(rows),"by_industry_growth":signs,"latest_margin_pct":rows[-1]["margin_pct"] if rows else None,"sample_gate":"REVIEW_ELIGIBLE_NOT_APPROVED" if gate else "BLOCKED_INSUFFICIENT_SAMPLE","normalized_margin_pct":None,"rows":rows})
    return {"status":"DESCRIPTIVE_ONLY","financial_as_of":bundle["as_of"],"industry_basis":"WSTS_SEP2026_REVISED_NOT_PIT","companies":out,"blocked":blocked,"limitations":["Original annual manual transcription, no independent audit or complete amendment review.","WSTS calendar-year growth is revised and only matched by majority of fiscal days, not contemporary information, not same business mix.","Growth blocked at known comparability breaks; other changes may remain. Sample gate is necessary only, never a normalized margin or DCF approval."]}
def wsts_annual(b):
    require(hashlib.sha256(b).hexdigest()==PIN,"WSTS_PIN")
    wb=load_workbook(io.BytesIO(b),read_only=True,data_only=True,keep_links=False)
    try:
        require(set(wb.sheetnames)=={"Monthly Data","3MMA"},"SHEET_SCHEMA")
        raw,ma=parse(wb["Monthly Data"]),parse(wb["3MMA"])
        check=summarize(raw,ma)["reconciliation"];require(not check["regionalSumExceptions"] and not check["movingAverageExceptions"],"RECONCILIATION")
        return {y:sum(raw[y*12+m,"Worldwide"] for m in range(12))/1e6 for y in range(2014,2026)}
    finally:wb.close()
if __name__=="__main__":
    import sys
    require(len(sys.argv)==4,"usage: multicycle_earnings.py facts.json expected-facts-sha output.json")
    b=Path(sys.argv[1]).read_bytes();require(hashlib.sha256(b).hexdigest()==sys.argv[2],"FACTS_HASH")
    annual=wsts_annual(acquire())
    result=calc(json.loads(b),annual);result.update(wsts_sha256=PIN,annual_billings_usd_bn=annual,facts_sha256=sys.argv[2],code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    with open(sys.argv[3],"x") as f:json.dump(result,f,indent=2,allow_nan=False);f.write("\n")
    print(json.dumps(result,allow_nan=False))
