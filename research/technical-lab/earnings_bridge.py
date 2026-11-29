"""Explicit historical earnings bridges. No automatic normalization or valuation."""
from decimal import Decimal,localcontext
from annual_filing_compare import compare,require,money
import json,hashlib
from pathlib import Path
SCHEMA="qt-earnings-bridge-v1"
FIELDS=("sbc_cfo_addback","basic_shares","diluted_shares","prior_basic_shares","prior_diluted_shares","depreciation_amortization","acquisition_intangible_amortization")
def val(v):
    if v is None:return None
    require(isinstance(v,dict) and isinstance(v.get("locator"),str) and v["locator"].strip(),"FACT_LOCATOR_REQUIRED")
    return money(v["value"])*Decimal(1000000)
def pct(a,b):return None if a is None or b is None or b<=0 else float(a/b*100)
def amount(a):return None if a is None else str(a)
def run(annual,b):
    require(b.get("schema")==SCHEMA and b.get("as_of")==annual.get("as_of"),"BUNDLE_MISMATCH")
    base=compare(annual);out=[];blocked=[];seen=set()
    with localcontext() as ctx:
        ctx.prec=40
        for r in b["rows"]:
            cik=r["cik"];require(cik not in seen,"DUPLICATE_ISSUER");seen.add(cik)
            a=next((x for x in base["companies"] if x["cik"]==cik),None)
            if a is None:blocked.append({"cik":cik,"reason":"ANNUAL_NOT_AVAILABLE"});continue
            require(all(r[k]==a[k] for k in ("accession","source","period_end","period_start")),"FILING_BINDING_MISMATCH")
            require(r.get("cash_flow_scope")==a["scope"] and r.get("share_basis")=="SAME_FILING_WEIGHTED_AVERAGE_SPLIT_ADJUSTED" and r.get("currency")=="USD" and r.get("scale")=="1000000","SCOPE_OR_UNIT_MISMATCH")
            require(set(r["facts"])==set(FIELDS),"FIELD_SET_MISMATCH")
            v={k:val(x) for k,x in r["facts"].items()}
            require(all(x is None or x>=0 for x in v.values()),"NEGATIVE_FACT")
            for k in ("basic_shares","diluted_shares","prior_basic_shares","prior_diluted_shares"):
                require(v[k] is None or v[k]>0,"INVALID_SHARES")
            for pre in ("","prior_"):
                x,y=v[pre+"basic_shares"],v[pre+"diluted_shares"]
                require(x is None or y is None or y>=x,"DILUTED_BELOW_BASIC")
            av={k:None if x is None else Decimal(x) for k,x in a["values_usd"].items()}
            rev,op,cfo,capex=map(av.get,("revenue","operating_income","cfo","capex"))
            sbc=v["sbc_cfo_addback"];fcf=None if cfo is None or capex is None else cfo-capex
            econ=None if fcf is None or sbc is None else fcf-sbc
            # Accounting SBC is only a replacement-cost proxy, not actual cash outflow.
            # Keep per-share analysis separate: do not combine SBC subtraction and a second dilution deduction.
            sh=v["basic_shares"];ds=v["diluted_shares"];ps=v["prior_basic_shares"];pds=v["prior_diluted_shares"]
            events=[];ids=set()
            for ev in r["events"]:
                require(isinstance(ev.get("id"),str) and ev["id"] and ev["id"] not in ids,"DUPLICATE_EVENT");ids.add(ev["id"])
                require(ev.get("kind") in ("EXPORT_CONTROL","ACQUISITION_AMORTIZATION","ACQUISITION_OTHER"),"EVENT_KIND")
                require(ev.get("treatment")=="RETAIN_REPORTED_BASE","NO_AUTO_ADDBACK")
                require(ev.get("basis") in ("ANNUAL_NET_CHARGE","GROSS_EVENT_CHARGE_NOT_ANNUAL_NET","RECURRING_ACCOUNTING_EXPENSE"),"EVENT_BASIS")
                x=val(ev["fact"]);require(x is not None and x>=0,"EVENT_AMOUNT")
                # One event at a time only. No summing potentially overlapping events.
                scenario=op+x if ev["basis"]=="ANNUAL_NET_CHARGE" and ev["kind"]=="EXPORT_CONTROL" and op is not None else None
                events.append({"id":ev["id"],"kind":ev["kind"],"basis":ev["basis"],"amount_usd":amount(x),"base_treatment":"RETAIN","isolated_ebit_ex_charge_sensitivity_usd":amount(scenario),"isolated_margin_pct":pct(scenario,rev),"locator":ev["fact"]["locator"],"reason":"Hypothetical removal of one net annual charge; not recurring-risk estimate" if scenario is not None else "No annual net charge sensitivity or recurring cost retained"})
            out.append({"cik":cik,"period_end":a["period_end"],"accession":a["accession"],"source":a["source"],"reported_ebit_usd":amount(op),"reported_simple_fcf_usd":amount(fcf),"sbc_cfo_addback_usd":amount(sbc),"sbc_revenue_pct":pct(sbc,rev),"sbc_simple_fcf_pct":pct(sbc,fcf),"fcf_less_sbc_cost_proxy_usd":amount(econ),"fcf_less_sbc_cost_proxy_margin_pct":pct(econ,rev),"weighted_average_basic_shares":amount(sh),"weighted_average_diluted_shares":amount(ds),"dilutive_award_gap_pct":pct(ds-sh,sh) if ds is not None and sh is not None else None,"basic_share_yoy_pct":pct(sh-ps,ps) if sh is not None and ps is not None else None,"diluted_share_yoy_pct":pct(ds-pds,pds) if ds is not None and pds is not None else None,"reported_simple_fcf_per_diluted_share":float(fcf/ds) if fcf is not None and ds is not None else None,"depreciation_amortization_usd":amount(v["depreciation_amortization"]),"acquisition_intangible_amortization_usd":amount(v["acquisition_intangible_amortization"]),"maintenance_capex_usd":None,"normalized_ebit_usd":None,"normalized_fcf_usd":None,"events":events,"notes":r["notes"]})
    return {"status":"HISTORICAL_BRIDGE_NOT_NORMALIZED","as_of":annual["as_of"],"companies":out,"blocked":blocked,"limitations":["Manual mapping; no independent source audit or current financials.","SBC subtraction from CFO-based simple FCF is an illustrative accounting-cost proxy, not a cash payment or exact dilution cost; no extra EPS dilution deduction combined with it.","No blanket addbacks: export risks can recur; gross charges are not annual net effects. No maintenance/growth allocation from depreciation alone. No normalized earnings, valuation or trade authority."]}
if __name__=="__main__":
    import sys
    require(len(sys.argv)==6,"usage: earnings_bridge.py annual.json annual-sha256 bridge.json bridge-sha256 output.json")
    a=Path(sys.argv[1]).read_bytes();b=Path(sys.argv[3]).read_bytes()
    require(hashlib.sha256(a).hexdigest()==sys.argv[2] and hashlib.sha256(b).hexdigest()==sys.argv[4],"INPUT_HASH_MISMATCH")
    result=run(json.loads(a),json.loads(b));result["input_hashes"]=[sys.argv[2],sys.argv[4]];result["code_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    with open(sys.argv[5],"x") as f:json.dump(result,f,indent=2,allow_nan=False);f.write("\n")
    print(json.dumps(result,allow_nan=False))
