"""Dated Samsung consolidated margin study; not an industry cycle classifier.
Public issuer press-release rounded figures, selected manually on 2026-11-29.
All candidate rules evaluated on the same retrospective years. No model adopted.
"""
from dataclasses import dataclass,asdict
from decimal import Decimal,localcontext
from method_gate import require,time,digest
from public_readiness import flow_reference,ttm

@dataclass(frozen=True)
class Annual:
    year:int
    revenue_trillion:str
    ebit_trillion:str
    published_date:str
    source_ref:str

def reference():
    rows=((2016,"201.87","29.24","2017-01-24"),(2017,"239.58","53.65","2018-01-31"),(2018,"243.77","58.89","2019-01-31"),(2019,"230.40","27.77","2020-01-30"),(2020,"236.81","35.99","2021-01-28"),(2021,"279.60","51.63","2022-01-27"),(2022,"302.23","43.38","2023-01-31"),(2023,"258.94","6.57","2024-01-31"),(2024,"300.9","32.7","2025-01-31"),(2025,"333.6","43.6","2026-01-29"))
    return tuple(Annual(*r,"https://news.samsung.com/global/samsung-electronics-announces-fourth-quarter-and-fy-"+str(r[0])+"-results") for r in rows)
def fmt(x):return str(x.quantize(Decimal(".000001")))
def quantile(xs,p):
    ys=sorted(xs);z=Decimal(len(ys)-1)*p;i=int(z)
    return ys[i]+(ys[min(i+1,len(ys)-1)]-ys[i])*(z-i)
def margin(r):return Decimal(r.ebit_trillion)/Decimal(r.revenue_trillion)*100
def evaluate(*,as_of,scope):
    require(scope=="DATED_PUBLIC_REFERENCE_AUDIT","SCOPE")
    require(time(as_of)>=time("2026-11-29T00:00:00+09:00"),"REFERENCE_OBSERVED_LATER")
    rows=reference()
    with localcontext() as ctx:
        ctx.prec=50
        m=[margin(r) for r in rows]
        # Fixed, illustrative rule set; evaluation after seeing history is
        # retrospective, NOT preregistered out-of-sample validation.
        records=[]
        for i in range(5,len(rows)):
            actual=m[i]
            forecasts={"LAST_YEAR":m[i-1],"MEDIAN_3":quantile(m[i-3:i],Decimal(".5")),"MEDIAN_5":quantile(m[i-5:i],Decimal(".5"))}
            records.append({"target_year":rows[i].year,"information_cutoff_eod_kst":rows[i-1].published_date+"T23:59:59+09:00","actual_margin_pct":fmt(actual),"predictions":{k:fmt(v) for k,v in forecasts.items()},"absolute_errors_pp":{k:fmt(abs(v-actual)) for k,v in forecasts.items()}})
        scores={k:fmt(sum(Decimal(r["absolute_errors_pp"][k]) for r in records)/len(records)) for k in ("LAST_YEAR","MEDIAN_3","MEDIAN_5")}
        qs={k:quantile(m,p) for k,p in (("p25",Decimal(".25")),("median",Decimal(".5")),("p75",Decimal(".75")))}
        flows=ttm(flow_reference(),as_of=as_of)
        rev=Decimal(flows["revenue"])/10**6;ebit=Decimal(flows["operating_income"])/10**6
        body={"schema":"qt_samsung_cycle_research_v1","as_of":as_of,"asset_id":"KRX:005930","annual_scope":"CONSOLIDATED","source_precision":"AS_PUBLISHED_ROUNDED_TRILLION_KRW","annual":[dict(asdict(r),margin_pct=fmt(v)) for r,v in zip(rows,m)],"historical_margin_pct":{"min":fmt(min(m)),"max":fmt(max(m)),**{k:fmt(v) for k,v in qs.items()},"revenue_weighted":fmt(sum(Decimal(r.ebit_trillion) for r in rows)/sum(Decimal(r.revenue_trillion) for r in rows)*100)},"ttm_through":"2026-09-30","ttm_revenue_trillion":fmt(rev),"ttm_ebit_trillion":fmt(ebit),"ttm_margin_pct":fmt(ebit/rev*100),"ttm_above_historical_max":ebit/rev*100>max(m),"constant_ttm_revenue_sensitivity_ebit_trillion":{k:fmt(rev*v/100) for k,v in qs.items()},"retrospective_annual_margin_diagnostic":records,"mae_pp":scores,"evaluation_years":len(records),"rules_preregistered":False,"holdout_validated":False,"model_selected":None,"segment_history_available":False,"current_cycle_peak_verified":False,"sensitivity_is_forecast":False,"normalized_ebit_approved":None,"valuation_target_approved":False,"trade_authorized":False,"state":"RESEARCH_ONLY_STRUCTURAL_BREAK_REVIEW_REQUIRED"}
        return {"report":body,"sha256":digest(body)}
