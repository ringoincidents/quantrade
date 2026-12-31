"""Micron fiscal-year capacity pipeline diagnostics; manual 10-K comparative facts.
Not historical point-in-time forecasts, no physical capacity or price series.
"""
from dataclasses import dataclass,asdict
from datetime import date
from decimal import Decimal,localcontext
from method_gate import require,time,digest
from dram_price_lag import pearson,direction
S22="https://www.sec.gov/Archives/edgar/data/723125/000072312522000048/mu-20220901.htm"
S24="https://www.sec.gov/Archives/edgar/data/723125/000072312524000027/mu-20240829.htm"
S25="https://www.sec.gov/Archives/edgar/data/723125/000072312525000028/mu-20250828.htm"
S26="https://www.sec.gov/Archives/edgar/data/723125/000072312526000023/mu-20260903.htm"
@dataclass(frozen=True)
class FY:
    year:int
    start_exclusive:str
    end:str
    revenue:int
    cogs:int
    ebit:int
    cash_ppe:int
    inventory:int
    construction:int
    equipment_not_in_service:int
    source:str
    equipment_precision:str="USD_10_MILLION"
def reference():
    return (
      FY(2021,"2020-09-03","2021-09-02",27705,17282,6283,10030,4487,1517,1990,S22),
      FY(2022,"2021-09-02","2022-09-01",30758,16860,9702,12067,6663,1897,3350,S22),
      FY(2023,"2022-09-01","2023-08-31",15540,16956,-5745,7676,8387,2464,2910,S24),
      FY(2024,"2023-08-31","2024-08-29",25111,19498,1304,8386,8875,3444,3100,S24),
      FY(2025,"2024-08-29","2025-08-28",37378,22505,9770,15857,8355,5518,4050,S25),
      FY(2026,"2025-08-28","2026-09-03",133188,25684,99340,30712,10372,11424,6120,S26),
    )
def fmt(x):return str(x.quantize(Decimal(".000001")))
def change(a,b):return (Decimal(a)/Decimal(b)-1)*100
def validate(rows):
    require(isinstance(rows,tuple) and len(rows)==6 and all(isinstance(x,FY) for x in rows),"ROWS")
    require([x.year for x in rows]==list(range(2021,2027)),"YEAR_COVERAGE")
    for i,r in enumerate(rows):
        days=(date.fromisoformat(r.end)-date.fromisoformat(r.start_exclusive)).days
        require(days in (364,371),"FY_LENGTH")
        require(i==0 or rows[i-1].end==r.start_exclusive,"PERIOD_GAP")
        require(r.source in (S22,S24,S25,S26),"SOURCE")
        require(all(type(getattr(r,k)) is int for k in ("revenue","cogs","ebit","cash_ppe","inventory","construction","equipment_not_in_service")),"AMOUNT_TYPE")
        require(min(r.revenue,r.cogs,r.cash_ppe,r.inventory,r.construction,r.equipment_not_in_service)>0,"AMOUNT_DOMAIN")
        require(r.ebit<=r.revenue-r.cogs,"EBIT_DOMAIN")
def evaluate(*,as_of,scope):
    require(scope=="DATED_PUBLIC_REFERENCE_AUDIT","SCOPE")
    require(time(as_of)>=time("2026-11-29T00:00:00+09:00"),"REFERENCE_OBSERVED_LATER")
    rows=reference();validate(rows)
    with localcontext() as ctx:
        ctx.prec=50
        days=[(date.fromisoformat(r.end)-date.fromisoformat(r.start_exclusive)).days for r in rows]
        dio=[Decimal(r.inventory)*n/r.cogs for r,n in zip(rows,days)]
        gm=[Decimal(r.revenue-r.cogs)/r.revenue*100 for r in rows]
        cap=[Decimal(r.cash_ppe)/n for r,n in zip(rows,days)]
        growth=[None]+[change(b,a) for a,b in zip(cap,cap[1:])]
        # Fixed one-year lag, four common targets. Retrospective descriptive only.
        samples=[]
        for i in range(2,len(rows)):
            samples.append({"target_fy":rows[i].year,"prior_fy_daily_capex_growth_pct":fmt(growth[i-1]),"inventory_days_proxy_change":fmt(dio[i]-dio[i-1]),"gross_margin_change_pp":fmt(gm[i]-gm[i-1])})
        x=[growth[i-1] for i in range(2,len(rows))]
        y=[dio[i]-dio[i-1] for i in range(2,len(rows))]
        z=[gm[i]-gm[i-1] for i in range(2,len(rows))]
        def result(a,expected):
            c=pearson(x,a)
            return {"n":len(a),"pearson_r":fmt(c) if c is not None else None,"hypothesized_direction_hits":sum(direction(u)*expected==direction(v) for u,v in zip(x,a))}
        body={"schema":"qt_micron_capacity_pipeline_v1","as_of":as_of,"input_sha256":digest([asdict(r) for r in rows]),"unit":"USD_MILLION_EXCEPT_RATIOS","annual":[dict(asdict(r),days=n,ending_inventory_days_proxy=fmt(dio[i]),gross_margin_pct=fmt(gm[i]),daily_capex_growth_pct=fmt(growth[i]) if i else None) for i,(r,n) in enumerate(zip(rows,days))],"one_year_lag_samples":samples,"lag_diagnostics":{"CAPEX_TO_INVENTORY_DAYS":result(y,1),"CAPEX_TO_GROSS_MARGIN":result(z,-1)},"latest_construction_growth_pct":fmt(change(rows[-1].construction,rows[-2].construction)),"latest_unplaced_equipment_growth_pct":fmt(change(rows[-1].equipment_not_in_service,rows[-2].equipment_not_in_service)),"accounting_flags":["2021_FIFO_CHANGE","2023_INVENTORY_NRV_WRITEDOWN_1831_USD_MILLION","2023_2024_LOWER_COGS_ON_SALE_OF_WRITTEN_DOWN_INVENTORY","2026_53_WEEK_YEAR","CONSTRUCTION_DEFINITION_MAY_CHANGE"],"inventory_days_basis":"ENDING_INVENTORY_OVER_ANNUAL_COGS_TIMES_ACTUAL_DAYS_NOT_AVERAGE_DIO","physical_capacity_observed":False,"price_series_fiscal_aligned":False,"capacity_activation_lag_identified":False,"source_rights_verified":False,"point_in_time_backtest":False,"causality_verified":False,"forecast_validated":False,"selected_signal":None,"trade_authorized":False,"state":"DESCRIPTIVE_ONLY_PHYSICAL_CAPACITY_REQUIRED"}
        return {"report":body,"sha256":digest(body)}
