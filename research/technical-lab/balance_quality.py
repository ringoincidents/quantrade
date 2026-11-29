"""Historical balance-sheet quality metrics, research-only. No valuation or ranking."""
from decimal import Decimal,localcontext
from datetime import timedelta
from annual_filing_compare import compare,require,day,money
import hashlib,json
from pathlib import Path
SCHEMA="qt-balance-quality-v1"
FIELDS=("assets","liabilities","equity","current_assets","current_liabilities","cash","short_investments","receivables","inventory","payables","short_debt","long_debt","goodwill","intangibles")
FLOW=("net_income_total","cost_of_sales","rd","pretax_income","tax_expense")
def readfacts(obj,fields,scale):
    require(set(obj)==set(fields),"FIELD_SET_MISMATCH")
    out={}
    for k,v in obj.items():
        if v is None:out[k]=None;continue
        require(isinstance(v,dict) and isinstance(v.get("locator"),str) and v["locator"].strip(),"LOCATOR_REQUIRED")
        out[k]=money(v["value"])*scale
    return out
def add(*xs):return None if any(x is None for x in xs) else sum(xs)
def sub(a,b):return None if a is None or b is None else a-b
def mean(a,b):return None if a is None or b is None else (a+b)/2
def div(a,b,m=1):return None if a is None or b is None or b<=0 else float(a/b*m)
def grow(a,b):return None if a is None or b is None or b<=0 else float((a/b-1)*100)
def describe(annual,bundle):
    require(bundle.get("schema")==SCHEMA and bundle.get("as_of")==annual.get("as_of"),"BUNDLE_MISMATCH")
    require(bundle.get("tax_scenario")=="0.21","FIXED_TAX_SCENARIO_REQUIRED")
    base=compare(annual);out=[];seen=set();blocked=[]
    with localcontext() as ctx:
        ctx.prec=40
        for r in bundle["rows"]:
            cik=r["cik"];require(cik not in seen,"DUPLICATE_ISSUER");seen.add(cik)
            a=next((x for x in base["companies"] if x["cik"]==cik),None)
            if a is None:blocked.append({"cik":cik,"reason":"ANNUAL_NOT_AVAILABLE"});continue
            require(all(r[k]==a[k] for k in ("accession","source","period_end","period_start")),"FILING_BINDING_MISMATCH")
            require(r["accounting"]=="US_GAAP" and r["currency"]=="USD" and r["scale"] in ("1","1000","1000000"),"UNIT_UNSUPPORTED")
            require(r["balance_scope"]=="TOTAL_CONSOLIDATED" and r["income_scope"]=="TOTAL_CONSOLIDATED" and r["operating_scope"]==a["scope"],"SCOPE_MISMATCH")
            require(day(r["opening_date"])==day(a["period_start"])-timedelta(days=1),"OPENING_DATE_MISMATCH")
            require(r.get("equity_basis")=="PARENT_COMMON_NO_NCI_OR_PREFERRED" and r.get("debt_basis")=="REPORTED_DEBT_CARRYING_EXCLUDES_OPERATING_LEASES","BASIS_MISMATCH")
            require(isinstance(r.get("notes"),str) and r["notes"].strip(),"MAPPING_NOTES_REQUIRED")
            sc=Decimal(r["scale"]);o=readfacts(r["opening"],FIELDS,sc);c=readfacts(r["closing"],FIELDS,sc);f=readfacts(r["flow"],FLOW,sc)
            for s in (o,c):
                require(all(x is None or x>=0 or k=="equity" for k,x in s.items()),"NEGATIVE_BALANCE")
                if all(s[k] is not None for k in ("assets","liabilities","equity")):
                    require(s["assets"]==s["liabilities"]+s["equity"],"BALANCE_EQUATION_MISMATCH")
                for k,limit in (("current_assets","assets"),("current_liabilities","liabilities"),("inventory","current_assets"),("cash","current_assets"),("receivables","current_assets")):
                    require(s[k] is None or s[limit] is None or s[k]<=s[limit],"BALANCE_SUBTOTAL_MISMATCH")
                liquid=add(s["cash"],s["short_investments"])
                require(liquid is None or s["current_assets"] is None or liquid<=s["current_assets"],"LIQUID_ASSET_MISMATCH")
            av={k:None if v is None else Decimal(v) for k,v in a["values_usd"].items()}
            rev=av["revenue"];op=av["operating_income"];cost=f["cost_of_sales"]
            require(cost is None or cost>=0,"NEGATIVE_COST")
            require(cost is None or rev is None or av["gross_profit"] is None or rev-cost==av["gross_profit"],"GROSS_PROFIT_RECONCILIATION")
            debt=lambda s:add(s["short_debt"],s["long_debt"])
            liquidity=lambda s:add(s["cash"],s["short_investments"])
            capital=lambda s:sub(add(s["equity"],debt(s)),liquidity(s))
            equity=mean(o["equity"],c["equity"]);ic0=capital(o);ic1=capital(c)
            ic=mean(ic0,ic1) if ic0 is not None and ic1 is not None and ic0>0 and ic1>0 else None
            days=(day(a["period_end"])-day(a["period_start"])).days+1
            inv=mean(o["inventory"],c["inventory"]);ar=mean(o["receivables"],c["receivables"]);ap=mean(o["payables"],c["payables"])
            dio=div(inv,cost,days);dso=div(ar,rev,days);dpo=div(ap,cost,days)
            m={"roe_total_pct":div(f["net_income_total"],equity,100) if o["equity"] is not None and c["equity"] is not None and min(o["equity"],c["equity"])>0 else None,
               "roa_total_pct":div(f["net_income_total"],mean(o["assets"],c["assets"]),100),
               "reported_effective_tax_pct":div(f["tax_expense"],f["pretax_income"],100),
               "roic_scenario_proxy_pct":div(op*Decimal("0.79") if op is not None else None,ic,100),
               "current_ratio":div(c["current_assets"],c["current_liabilities"]),
               "quick_ratio":div(add(c["cash"],c["short_investments"],c["receivables"]),c["current_liabilities"]),
               "liabilities_equity_pct":div(c["liabilities"],c["equity"],100),
               "debt_equity_pct":div(debt(c),c["equity"],100),
               "inventory_turns":div(cost,inv),"inventory_days":dio,"receivable_days":dso,"payable_days_proxy":dpo,
               "cash_conversion_days_proxy":None if None in (dio,dso,dpo) else dio+dso-dpo,
               "inventory_yoy_pct":grow(c["inventory"],o["inventory"]),"receivables_yoy_pct":grow(c["receivables"],o["receivables"]),
               "rd_revenue_pct":div(f["rd"],rev,100),"goodwill_intangibles_assets_pct":div(add(c["goodwill"],c["intangibles"]),c["assets"],100)}
            # Continuing operations flows versus total balance stocks can mismatch during disposals.
            # Preserve reported-company total returns; block operating-capital ratios absent same-scope verification.
            scope_ok=a["scope"]=="CONSOLIDATED_NO_DISCONTINUED"
            if not scope_ok:
                for k in ("roic_scenario_proxy_pct","inventory_turns","inventory_days","receivable_days","payable_days_proxy","cash_conversion_days_proxy"):m[k]=None
            values={"cash_and_short_investments":liquidity(c),"reported_debt_ex_operating_leases":debt(c),"net_liquid_financial_assets_proxy":sub(liquidity(c),debt(c)),"invested_capital_proxy_open":ic0,"invested_capital_proxy_close":ic1}
            out.append({"cik":cik,"period_end":a["period_end"],"accession":a["accession"],"source":a["source"],"available_date_bound":a["available_date_bound"],"metrics":m,"amounts_usd":{k:None if v is None else str(v) for k,v in values.items()},"operating_balance_scope_matched":scope_ok,"notes":r["notes"],"blocked_reason":None if scope_ok else "CONTINUING_FLOW_VS_TOTAL_BALANCE_SCOPE"})
    return {"status":"MANUAL_FILING_RESEARCH_ONLY","as_of":annual["as_of"],"tax_scenario_pct":21,"companies":out,"blocked":blocked,"limitations":["Total net income includes discontinued operations; ROE/ROA use average opening and closing reported balances, not time-weighted capital.","ROIC proxy: EBIT*(1-21%)/average(equity+reported debt-cash-short investments); not canonical ROIC; excludes operating lease debt, retains goodwill and other investments; all cash treated as nonoperating, tax rate scenario not normalized estimate.","Inventory and cash cycle use reported cost of sales, not actual purchases; receivables use total revenue, not credit sales. Acquisitions and impairments can distort averages.","Manually transcribed historical filings, not automated source verification or live data. No ranking, valuation or trade."]}
if __name__=="__main__":
    import sys
    require(len(sys.argv)==6,"usage: balance_quality.py annual.json annual-sha256 balance.json balance-sha256 output.json")
    a=Path(sys.argv[1]).read_bytes();b=Path(sys.argv[3]).read_bytes()
    require(hashlib.sha256(a).hexdigest()==sys.argv[2] and hashlib.sha256(b).hexdigest()==sys.argv[4],"INPUT_HASH_MISMATCH")
    result=describe(json.loads(a),json.loads(b));result["input_hashes"]=[sys.argv[2],sys.argv[4]]
    result["code_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    with open(sys.argv[5],"x") as f:json.dump(result,f,indent=2,allow_nan=False);f.write("\n")
    print(json.dumps(result,allow_nan=False))
