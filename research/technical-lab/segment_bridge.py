"""Separate reportable segments and revenue-only market dimensions.
Historical manual filing facts; no allocation, forecasts or valuation.
"""
from datetime import timedelta
from annual_filing_compare import require,day
from decimal import Decimal
import json,hashlib
from pathlib import Path
SCHEMA="qt-segment-bridge-v1"
LAYOUTS={
 "0001045810":("NVDA_FY2026_REPORT",("Compute & Networking","Graphics"),("Data Center","Gaming","Professional Visualization","Automotive","OEM and Other"),("END_MARKET","Data Center",("Compute","Networking"))),
 "0000002488":("AMD_FY2025_RECAST",("Data Center","Client and Gaming","Embedded"),None,("SEGMENT","Client and Gaming",("Client","Gaming")))
}
def integer(v,positive=False):
    require(type(v) is int and abs(v)<10**12 and (not positive or v>0),"INVALID_AMOUNT")
    return v
def items(rows,field,expected=None,positive=False):
    require(isinstance(rows,list) and len(rows)>0,"EMPTY_DIMENSION")
    out={}
    for r in rows:
        k=r.get("id");require(isinstance(k,str) and k.strip() and k not in out,"DUPLICATE_DIMENSION")
        out[k]=integer(r[field],positive)
    if expected is not None:require(set(out)==set(expected),"DIMENSION_SET_MISMATCH")
    return out
def pct(n,d):return float(Decimal(n)/Decimal(d)*100) if d>0 else None
def growth(n,d):return pct(n-d,d)
def calculate(bundle,annual):
    require(bundle.get("schema")==SCHEMA and annual.get("schema")=="qt-multicycle-original-facts-v1" and bundle.get("as_of")==annual.get("as_of"),"BUNDLE_MISMATCH")
    cutoff=day(bundle["as_of"]);groups={};seen=set();blocked=[]
    originals={(r["cik"],r["end"]):r for r in annual["rows"]}
    for r in bundle["rows"]:
        cik=r["cik"];require(cik in LAYOUTS,"UNKNOWN_ISSUER")
        layout,seg_ids,market_ids,subspec=LAYOUTS[cik]
        require(r["layout"]==layout and r["currency"]=="USD" and r["scale"]=="1000000","LAYOUT_OR_UNIT")
        end,filed=day(r["period_end"]),day(r["filed"])
        key=(cik,r["period_end"]);require(key not in seen,"DUPLICATE_PERIOD");seen.add(key)
        require(end<filed,"INVALID_FILED_DATE")
        if filed+timedelta(days=2)>cutoff:
            blocked.append({"cik":cik,"period_end":r["period_end"],"reason":"FILING_NOT_AVAILABLE"});continue
        # Bind all comparative columns to the same most recent source filing.
        own=originals.get(key);require(own is not None,"ORIGINAL_ANNUAL_MISSING")
        anchor=max((x for x in annual["rows"] if x["cik"]==cik),key=lambda x:x["end"])
        require(all(r[k]==anchor[k] for k in ("accession","source","filed")),"FILING_BINDING_MISMATCH")
        rev=integer(r["consolidated_revenue"],True);ebit=integer(r["consolidated_ebit"])
        require(rev==int(own["revenue"]) and ebit==int(own["ebit"]),"ORIGINAL_TOTAL_MISMATCH")
        srev=items(r["segments"],"revenue",seg_ids,True);sop=items(r["segments"],"ebit",seg_ids)
        costs=items(r["unallocated_costs"],"amount")
        require(sum(srev.values())==rev,"SEGMENT_REVENUE_MISMATCH")
        require(sum(sop.values())-sum(costs.values())==ebit,"EBIT_BRIDGE_MISMATCH")
        if market_ids is None:
            require(r["end_markets"] is None,"UNSUPPORTED_MARKET_DIMENSION");markets=None
        else:
            markets=items(r["end_markets"],"revenue",market_ids,True)
            require(sum(markets.values())==rev,"MARKET_REVENUE_MISMATCH")
        require(len(r["submarkets"])==1,"SUBMARKET_SET_MISMATCH")
        sub=r["submarkets"][0];dim,parent,children=subspec
        require(sub["dimension"]==dim and sub["parent"]==parent,"SUBMARKET_PARENT_MISMATCH")
        ch=items(sub["children"],"revenue",children,True)
        require(sum(ch.values())==(markets if dim=="END_MARKET" else srev)[parent],"SUBMARKET_SUM_MISMATCH")
        require(isinstance(r.get("notes"),str) and r["notes"].strip(),"NOTES_REQUIRED")
        groups.setdefault(cik,[]).append({"period_end":r["period_end"],"accession":r["accession"],"source":r["source"],"available_date_bound":(filed+timedelta(days=2)).isoformat(),"layout":layout,"consolidated_revenue":rev,"consolidated_ebit":ebit,"segment_ebit_total":sum(sop.values()),"unallocated_cost_total":sum(costs.values()),"unallocated_costs":costs,"unallocated_cost_revenue_pct":pct(sum(costs.values()),rev),"consolidated_margin_pct":pct(ebit,rev),"segment_margin_before_unallocated_pct":pct(sum(sop.values()),rev),"segments":[{"id":k,"revenue":v,"ebit":sop[k],"revenue_share_pct":pct(v,rev),"margin_pct":pct(sop[k],v)} for k,v in srev.items()],"end_markets":None if markets is None else [{"id":k,"revenue":v,"revenue_share_pct":pct(v,rev),"ebit":None} for k,v in markets.items()],"submarket":{"dimension":dim,"parent":parent,"children":[{"id":k,"revenue":v,"parent_share_pct":pct(v,sum(ch.values())),"ebit":None} for k,v in ch.items()]},"notes":r["notes"]})
    out=[]
    for cik,rows in sorted(groups.items()):
        rows.sort(key=lambda r:r["period_end"]);prev=None
        for row in rows:
            if prev:
                consecutive=350<=(day(row["period_end"])-day(prev["period_end"])).days<=380
                if consecutive:
                    delta=row["consolidated_revenue"]-prev["consolidated_revenue"]
                    prevs={x["id"]:x for x in prev["segments"]}
                    for x in row["segments"]:
                        p=prevs[x["id"]];x["revenue_yoy_pct"]=growth(x["revenue"],p["revenue"]);x["ebit_yoy_pct"]=growth(x["ebit"],p["ebit"]);x["revenue_change"]=x["revenue"]-p["revenue"];x["revenue_change_contribution_pct"]=pct(x["revenue_change"],delta);x["margin_change_pp"]=x["margin_pct"]-p["margin_pct"]
                    if row["end_markets"]:
                        pm={x["id"]:x for x in prev["end_markets"]}
                        for x in row["end_markets"]:
                            x["revenue_yoy_pct"]=growth(x["revenue"],pm[x["id"]]["revenue"])
                    pc={x["id"]:x for x in prev["submarket"]["children"]}
                    for x in row["submarket"]["children"]:x["revenue_yoy_pct"]=growth(x["revenue"],pc[x["id"]]["revenue"])
                    row["ebit_change_reconciliation"]={"segment_ebit_change":row["segment_ebit_total"]-prev["segment_ebit_total"],"unallocated_cost_change":row["unallocated_cost_total"]-prev["unallocated_cost_total"],"consolidated_ebit_change":row["consolidated_ebit"]-prev["consolidated_ebit"]}
            prev=row
        out.append({"cik":cik,"rows":rows,"valuation_status":"BLOCKED_NO_SEGMENT_CASH_FLOW_OR_VALUATION_ASSUMPTIONS","sotp_value":None})
    return {"status":"HISTORICAL_SEGMENT_BRIDGE_ONLY","as_of":bundle["as_of"],"unit":"USD_MILLIONS","companies":out,"blocked":blocked,"limitations":["All comparative columns available only from selected latest historical filing; not original historical segment availability.","Market categories and operating segments are distinct; child categories have revenue only, no allocated EBIT.","Shared costs include real recurring expenses and net credits; retained in consolidated reconciliation. No segment FCF, assets, normalized margins, SOTP or peer ranking. Manual source transcription, no raw payload hash or independent source audit."]}
if __name__=="__main__":
    import sys
    require(len(sys.argv)==6,"usage: segment_bridge.py annual.json annual-sha segment.json segment-sha output.json")
    a=Path(sys.argv[1]).read_bytes();b=Path(sys.argv[3]).read_bytes()
    require(hashlib.sha256(a).hexdigest()==sys.argv[2] and hashlib.sha256(b).hexdigest()==sys.argv[4],"INPUT_HASH_MISMATCH")
    result=calculate(json.loads(b),json.loads(a));result["input_hashes"]=[sys.argv[2],sys.argv[4]];result["code_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    with open(sys.argv[5],"x") as f:json.dump(result,f,indent=2,allow_nan=False);f.write("\n")
    print(json.dumps(result,allow_nan=False))
