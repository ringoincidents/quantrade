"""Deterministic departmental outputs from existing actual-account reference.
No trade proposal, no independent opinion, no fictitious data or staff.
All detailed output stays in the encrypted local work archive.
"""
from decimal import Decimal,Context,localcontext

def build(broker,portfolio,coverage,positions,market_facts,source_states):
    with localcontext(Context(prec=80)):
        s=broker
        holdings=[h for acc in s["accounts"] for h in acc["holdings"] if Decimal(h["quantity"])>0]
        native={k:Decimal(0) for k in ("KRW","USD")}
        pnl={k:Decimal(0) for k in native};missing={k:0 for k in native}
        for h in holdings:
            k=h["currency"];native[k]+=Decimal(h["market_value"])
            if h["unrealized_pnl"] is None:missing[k]+=1
            else:pnl[k]+=Decimal(h["unrealized_pnl"])
        # Reference stress on the observed securities, excluding unknown cash.
        # Not IPS position sizing, NAV loss, forecast, or independent risk.
        stress={k:{str(n):str(-v*Decimal(n)/100) for n in (10,20,30)} for k,v in native.items()}
        cells=coverage["cells"]
        def scope(owner):
            rows=[c for c in cells if c["owner"]==owner]
            return {"reference":sum(c["state"]=="REFERENCE_ONLY" for c in rows),
                    "required":len(rows),"missing":[{"subject":c["subject"],"slot":c["slot"]} for c in rows if c["state"]!="REFERENCE_ONLY"]}
        def out(state,facts,missing):
            return {"state":state,"facts":facts,"missing":missing,"accepted":False,
                    "independent_review":False,"decision_authorized":False,"order_authorized":False}
        rows={}
        rows["CLI"]=out("PARTIAL_REFERENCE",{"snapshot_at":s["finished_at"],"accounts":len(s["accounts"]),"holdings":len(holdings),"qualification":s["qualification"]},["CASH","INVESTABLE_NAV","COMMITTED_LIQUIDITY"])
        rows["DATA"]=out("PARTIAL_REFERENCE",{"sources":source_states,"coverage":scope("DATA")},["SOURCE_PARITY","COMPLETE_MARKET_SCOPE"])
        rows["MACRO"]=out("PARTIAL_REFERENCE" if any(k.startswith("MARKET:") for k in market_facts) else "BLOCKED",{"facts":{k:v for k,v in market_facts.items() if k.startswith("MARKET:")},"coverage":scope("MACRO")},["CURRENT_VINTAGES","SECTOR_FLOW"])
        rows["FUND"]=out("PARTIAL_REFERENCE" if scope("FUND")["reference"] else "BLOCKED",{"coverage":scope("FUND")},["CURRENT_FILINGS","VALUATION_ASSUMPTIONS"])
        rows["TECH"]=out("PARTIAL_REFERENCE" if scope("TECH")["reference"] else "BLOCKED",{"coverage":scope("TECH"),"matched_position_references":sum(p["research_state"]=="REFERENCE_ONLY" for p in positions)},["INTRADAY","FULL_HISTORY","CORPORATE_ACTION_PARITY"])
        rows["PORT"]=out("PARTIAL_REFERENCE",{"securities_value_krw":portfolio["securities_value_krw"],"top3_securities_weight_fraction":portfolio["top3_securities_weight_fraction"],"hhi_securities":portfolio["hhi_securities"],"coverage":scope("PORT")},["CASH_NAV","LOOKTHROUGH","ALTERNATIVES","COSTS"])
        rows["RISK"]=out("PARTIAL_REFERENCE",{"securities_stress_native":stress,"actual_nav_stress":None,"coverage":scope("RISK")},["FULL_EXPOSURE","CORRELATION","DRAWDOWN","PENDING_ORDERS","INDEPENDENT_OPINION"])
        rows["PERF"]=out("PARTIAL_REFERENCE",{"unrealized_pnl_native":{k:str(pnl[k]) if missing[k]==0 else None for k in native},"missing_pnl_positions":missing,"total_return":None},["CASH_FLOWS","FILLS","DIVIDENDS","TAX","BENCHMARK"])
        rows["STR"]=out("BLOCKED",{"coverage":scope("STR")},["VALIDATED_STRATEGY","UNIVERSE","ALTERNATIVES"])
        rows["CTR"]=out("BLOCKED",{"coverage":scope("CTR")},["EXACT_CASE","INDEPENDENT_CHALLENGE"])
        rows["IC"]=out("BLOCKED",{"coverage":scope("IC")},["INDEPENDENT_RISK","COUNTER_REVIEW","CASE"])
        rows["DEC"]=out("BLOCKED",{},["ACCEPTED_IC_DIRECTION","EXACT_PLAN_RISK"])
        rows["EXEC"]=out("BLOCKED",{},["ACTUAL_ORDER_STATUS","FILLS","FOUNDER_MANUAL_EXECUTION"])
        rows["AUD"]=out("BLOCKED",{},["INDEPENDENT_AUDIT","RECOVERY_TEST"])
        rows["HQ"]=out("PARTIAL_REFERENCE",{"partial_roles":sorted(k for k,v in rows.items() if v["state"]=="PARTIAL_REFERENCE"),"blocked_roles":sorted(k for k,v in rows.items() if v["state"]=="BLOCKED")},["RECEIVER_ACCEPTANCE","FULL_SOP_ACTIVATION"])
        return rows
