"""Dated issuer DS segment research. Manual rounded press-release facts.
Not a semiconductor industry forecast or a validated trading signal.
"""
from dataclasses import dataclass,asdict
from datetime import date
from decimal import Decimal,localcontext
from method_gate import require,time,digest
@dataclass(frozen=True)
class Quarter:
    year:int
    quarter:int
    published:str
    revenue:str
    ebit:str
    source_ref:str
    scope:str="DS_EXCLUDING_SDC"
BASE="https://news.samsung.com/global/"
def reference():
    rows=(
     (2023,1,"2023-04-27","13.73","-4.58","samsung-electronics-announces-first-quarter-2023-results"),
     (2023,2,"2023-07-27","14.73","-4.36","samsung-electronics-announces-second-quarter-2023-results"),
     (2023,3,"2023-10-31","16.44","-3.75","samsung-electronics-announces-third-quarter-2023-results"),
     (2023,4,"2024-01-31","21.69","-2.18","samsung-electronics-announces-fourth-quarter-and-fy-2023-results"),
     (2024,1,"2024-04-30","23.14","1.91","samsung-electronics-announces-first-quarter-2024-results"),
     (2024,2,"2024-07-31","28.56","6.45","samsung-electronics-announces-results-for-second-quarter-of-2024"),
     (2024,3,"2024-10-31","29.27","3.86","samsung-electronics-announces-results-for-third-quarter-of-2024"),
     (2024,4,"2025-01-31","30.1","2.9","samsung-electronics-announces-fourth-quarter-and-fy-2024-results"),
     (2025,1,"2025-04-30","25.1","1.1","samsung-electronics-announces-first-quarter-2025-results"),
     (2025,2,"2025-07-31","27.9","0.4","samsung-electronics-announces-second-quarter-2025-results"),
     (2025,3,"2025-10-30","33.1","7.0","samsung-electronics-announces-third-quarter-2025-results"),
     (2025,4,"2026-01-29","44.0","16.4","samsung-electronics-announces-fourth-quarter-and-fy-2025-results"),
     (2026,1,"2026-04-30","81.7","53.7","https://news.samsung.com/kr/삼성전자-2026년-1분기-실적-발표"),
     (2026,2,"2026-07-30","127.5","89.2","samsung-electronics-announces-second-quarter-2026-results"),
     (2026,3,"2026-10-29","147.1","106.5","samsung-electronics-announces-third-quarter-2026-results"),
    )
    return tuple(Quarter(*r[:5],r[5] if r[5].startswith("https://") else BASE+r[5]) for r in rows)
def fmt(v):return str(v.quantize(Decimal(".000001")))
def aggregate(rows):
    rev=sum(Decimal(x.revenue) for x in rows);ebit=sum(Decimal(x.ebit) for x in rows)
    return {"revenue_trillion":fmt(rev),"ebit_trillion":fmt(ebit),"margin_pct":fmt(ebit/rev*100)}
def validate(rows,as_of):
    require(isinstance(rows,tuple) and len(rows)==15 and all(isinstance(r,Quarter) for r in rows),"HISTORY_SCHEMA")
    expected=[(2023+i//4,i%4+1) for i in range(15)]
    require([(r.year,r.quarter) for r in rows]==expected,"QUARTER_COVERAGE")
    for r in rows:
        require(r.scope=="DS_EXCLUDING_SDC","SEGMENT_SCOPE")
        require(r.source_ref.startswith("https://news.samsung.com/"),"SOURCE")
        end=date(r.year,r.quarter*3,(31,30,30,31)[r.quarter-1])
        require(end<date.fromisoformat(r.published) and time(r.published+"T23:59:59+09:00")<=time(as_of),"PUBLICATION_TIME")
        rev,ebit=Decimal(r.revenue),Decimal(r.ebit)
        require(rev.is_finite() and ebit.is_finite() and 0<rev<=1000 and abs(ebit)<=rev,"AMOUNT")
def evaluate(*,as_of,scope,rows=None):
    require(scope=="DATED_PUBLIC_REFERENCE_AUDIT","SCOPE")
    require(time(as_of)>=time("2026-11-29T00:00:00+09:00"),"REFERENCE_OBSERVED_LATER")
    rows=reference() if rows is None else rows
    # Fixed reference only; validation exposed separately for testing.
    require(rows==reference(),"REFERENCE_CHANGED")
    with localcontext() as ctx:
        ctx.prec=50
        validate(rows,as_of)
        windows=[{"end":f"{r.year}Q{r.quarter}","available_at":r.published+"T23:59:59+09:00",**aggregate(rows[i-3:i+1])} for i,r in enumerate(rows) if i>=3]
        prior=aggregate(rows[8:12]);latest=windows[-1]
        hist=[Decimal(x["margin_pct"]) for x in windows if x["end"]<="2025Q4"]
        # Selected management explanations, not independent measured industry signals.
        notes=[
          {"quarter":"2023Q4","observed_commentary":["DRAM price improvement","DRAM/NAND inventory reduction"],"source_ref":rows[3].source_ref},
          {"quarter":"2025Q2","observed_commentary":["inventory valuation adjustments","non-memory export restriction-related one-off costs"],"source_ref":rows[9].source_ref},
          {"quarter":"2025Q3","observed_commentary":["favorable pricing","lower one-off costs","HBM3E sales expansion"],"source_ref":rows[10].source_ref},
          {"quarter":"2026Q1","observed_commentary":["higher memory prices","supply constraints","AI product mix"],"source_ref":rows[12].source_ref},
          {"quarter":"2026Q3","observed_commentary":["capacity constraints","server demand and higher prices","HBM4 sales expansion"],"forward_guidance":["AI demand expected to exceed supply in 2027"],"source_ref":rows[14].source_ref},
        ]
        b={"schema":"qt_ds_quarterly_cycle_research_v1","as_of":as_of,"asset_id":"KRX:005930","input_sha256":digest([asdict(r) for r in rows]),"source_precision":"ROUNDED_ISSUER_PRESS_RELEASE_TRILLION_KRW","quarterly":[dict(asdict(r),**aggregate((r,))) for r in rows],"rolling_four_quarters":windows,"calendar_years":{str(y):aggregate(tuple(r for r in rows if r.year==y)) for y in (2023,2024,2025)},"latest_ttm":latest,"latest_quarter":aggregate(rows[-1:]),"pre_2026_rolling_margin_max_pct":fmt(max(hist)),"latest_ttm_margin_above_reference_range":Decimal(latest["margin_pct"])>max(hist),"management_commentary":notes,"missing_independent_series":["DRAM_CONTRACT_ASP","NAND_CONTRACT_ASP","DRAM_NAND_BIT_SHIPMENTS","MEMORY_INVENTORY_DAYS","HBM_CAPACITY_YIELD","PEER_CAPEX_AND_INVENTORY"],"scope_comparability_independently_verified":False,"intersegment_sales_eliminated":False,"independent_industry_cycle_verified":False,"structural_break_validated":False,"peak_timing_predicted":False,"normalized_ebit_approved":None,"valuation_target_approved":False,"trade_authorized":False,"state":"RESEARCH_ONLY_INDUSTRY_EVIDENCE_REQUIRED"}
        return {"report":b,"sha256":digest(b)}
