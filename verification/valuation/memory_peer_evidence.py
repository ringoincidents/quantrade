"""Dated memory peer evidence, not a valuation peer universe or cycle forecast."""
from dataclasses import dataclass,asdict
from datetime import date
from decimal import Decimal,localcontext
from method_gate import require,time,digest
from ds_quarterly_cycle import reference as ds_reference

SK="https://www.sec.gov/Archives/edgar/data/2120882/000119312526461909/d166755d6k.htm"
MU="https://www.sec.gov/Archives/edgar/data/723125/000072312526000018/a2026q4ex991-pressrelease.htm"
SK_RELEASE="https://news.skhynix.com/en/q3-2026-business-results/"
@dataclass(frozen=True)
class Flow:
    issuer:str
    currency:str
    scope:str
    accounting:str
    start_exclusive:str
    end:str
    available_at:str
    revenue:int
    ebit:int
    cogs:int
    ppe_cash:int
    source:str
    # Currency millions; gross cash PP&E purchases only, not net capex.

def flows():
    return (
     Flow("SKHYNIX","KRW","CONSOLIDATED","K_IFRS","2024-12-31","2025-09-30","2026-11-16T23:59:59-05:00",64320022,28036745,28205607,15648350,SK),
     Flow("SKHYNIX","KRW","CONSOLIDATED","K_IFRS","2025-12-31","2026-09-30","2026-11-16T23:59:59-05:00",236510516,181486709,39186810,30998642,SK),
     Flow("MICRON","USD","CONSOLIDATED","US_GAAP","2024-08-29","2025-08-28","2026-09-30T23:59:59-06:00",37378,9770,22505,15857,MU),
     Flow("MICRON","USD","CONSOLIDATED","US_GAAP","2025-08-28","2026-09-03","2026-09-30T23:59:59-06:00",133188,99340,25684,30712,MU),
    )
def fmt(x):return str(x.quantize(Decimal(".000001")))
def pct(n,d):return Decimal(n)/Decimal(d)*100
def change(n,d):return pct(n-d,d)
def validate(f,cutoff):
    require(isinstance(f,Flow) and f.scope=="CONSOLIDATED","FLOW_SCOPE")
    require((f.issuer,f.currency,f.accounting,f.source) in (("SKHYNIX","KRW","K_IFRS",SK),("MICRON","USD","US_GAAP",MU)),"FLOW_IDENTITY")
    days=(date.fromisoformat(f.end)-date.fromisoformat(f.start_exclusive)).days
    require(260<=days<=380,"PERIOD_LENGTH")
    require(date.fromisoformat(f.end)<=time(f.available_at).date() and time(f.available_at)<=cutoff,"PUBLICATION_TIME")
    require(all(type(x) is int and abs(x)<=10**15 for x in (f.revenue,f.ebit,f.cogs,f.ppe_cash)),"NUMBERS")
    require(f.revenue>0 and f.cogs>0 and f.ppe_cash>=0 and f.ebit<=f.revenue-f.cogs,"FLOW_DOMAIN")
    return days
def pair(a,b,cutoff):
    da,db=validate(a,cutoff),validate(b,cutoff)
    require((a.issuer,a.currency,a.scope,a.accounting)==(b.issuer,b.currency,b.scope,b.accounting),"PAIR_IDENTITY")
    require(a.end==b.start_exclusive or (a.issuer=="SKHYNIX" and a.end=="2025-09-30" and b.start_exclusive=="2025-12-31"),"PAIR_PERIOD")
    require(abs(da-db)<=7,"PAIR_DURATION")
    return {"prior":dict(asdict(a),days=da,ppe_cash_to_revenue_pct=fmt(pct(a.ppe_cash,a.revenue))),"current":dict(asdict(b),days=db,ppe_cash_to_revenue_pct=fmt(pct(b.ppe_cash,b.revenue))),"ppe_cash_change_pct":fmt(change(b.ppe_cash,a.ppe_cash)),"revenue_change_pct":fmt(change(b.revenue,a.revenue)),"duration_adjusted_revenue_change_pct":fmt(change(Decimal(b.revenue)/db,Decimal(a.revenue)/da)),"same_issuer_only":True,"capacity_change_inferred":False}

def evaluate(*,as_of,scope):
    require(scope=="DATED_PUBLIC_REFERENCE_AUDIT","SCOPE")
    cutoff=time(as_of)
    require(cutoff>=time("2026-11-29T00:00:00+09:00"),"REFERENCE_OBSERVED_LATER")
    with localcontext() as ctx:
        ctx.prec=50
        a,b,c,d=flows()
        sk,mu=pair(a,b,cutoff),pair(c,d,cutoff)
        ds=ds_reference()[-1]
        require(time(ds.published+"T23:59:59+09:00")<=cutoff,"DS_PUBLICATION")
        # As-of aligned evidence, not identical fiscal periods or business mix.
        latest=[
          {"issuer":"SAMSUNG_DS","period_end":"2026-09-30","currency":"KRW","unit":"TRILLION","scope":"SEGMENT","revenue":ds.revenue,"ebit":ds.ebit,"margin_pct":fmt(pct(ds.ebit,ds.revenue)),"source":ds.source_ref},
          {"issuer":"SKHYNIX","period_end":"2026-09-30","currency":"KRW","unit":"MILLION","scope":"CONSOLIDATED","revenue":104615483,"ebit":83333818,"margin_pct":fmt(pct(83333818,104615483)),"source":SK},
          {"issuer":"MICRON","period_end":"2026-09-03","currency":"USD","unit":"MILLION","scope":"CONSOLIDATED","revenue":54229,"ebit":43751,"margin_pct":fmt(pct(43751,54229)),"source":MU},
        ]
        inventories=[
          {"issuer":"SKHYNIX","prior_end":"2025-12-31","current_end":"2026-09-30","prior_million":14289390,"current_million":19355772,"currency":"KRW","change_pct":fmt(change(19355772,14289390)),"prior_end_inventory_days_proxy":None,"current_end_inventory_days_proxy":fmt(Decimal(19355772)*sk["current"]["days"]/b.cogs),"source":SK,"period_comparison":"NINE_MONTH_BALANCE_CHANGE_NOT_YOY"},
          {"issuer":"MICRON","prior_end":"2025-08-28","current_end":"2026-09-03","prior_million":8355,"current_million":10372,"currency":"USD","change_pct":fmt(change(10372,8355)),"prior_end_inventory_days_proxy":fmt(Decimal(8355)*mu["prior"]["days"]/c.cogs),"current_end_inventory_days_proxy":fmt(Decimal(10372)*mu["current"]["days"]/d.cogs),"source":MU,"period_comparison":"FISCAL_YEAR_BALANCE_CHANGE"},
        ]
        guidance=[
          {"published":"2026-09-30","target":"2026Q4","product":"DRAM_CONVENTIONAL","kind":"THIRD_PARTY_FORECAST","qoq_pct_range":[10,15],"source":"https://www.trendforce.com/presscenter/news/20260930-13258.html"},
          {"published":"2026-09-30","target":"2026Q4","product":"NAND","kind":"THIRD_PARTY_FORECAST","qoq_pct_range":[15,20],"source":"https://www.trendforce.com/presscenter/news/20260930-13258.html"},
          {"published":"2026-11-19","target":"2027","product":"NAND","kind":"THIRD_PARTY_FORECAST","direction":"SUPPLY_DEMAND_REVERSAL_PRICE_DECLINE_RISK","source":"https://www.trendforce.com/presscenter/news/20261119-13314.html"},
          {"published":"2026-11-27","target":"2027H2_2028","product":"DRAM_CONVENTIONAL","kind":"THIRD_PARTY_BASE_CASE_FORECAST","direction":"2027_GAINS_MODERATE_POSSIBLE_H2_PLATEAU_2028_DECLINE","source":"https://www.trendforce.com/presscenter/news/20261127-13327.html"},
        ]
        for g in guidance:require(time(g["published"]+"T23:59:59+08:00")<=cutoff,"GUIDANCE_PUBLICATION")
        body={"schema":"qt_memory_peer_evidence_v1","as_of":as_of,"quarterly_profitability":latest,"within_issuer_capex":[sk,mu],"inventory":inventories,"external_forecasts":guidance,"observed_high_margin_across_three":all(Decimal(x["margin_pct"])>70 for x in latest),"high_margin_cutoff_pct":70,"high_margin_cutoff_validated":False,"inventory_days_basis":"ENDING_INVENTORY_DIVIDED_BY_PERIOD_COGS_TIMES_ACTUAL_DAYS_NOT_AVERAGE_DIO","missing":["INDEPENDENT_REALIZED_DRAM_NAND_PRICE_SERIES","PHYSICAL_BIT_SHIPMENTS_AND_INVENTORY","CAPACITY_ADDITIONS_AND_YIELD","COMPARABLE_HISTORICAL_PEER_CYCLES"],"cross_currency_totals_computed":False,"industry_peak_verified":False,"supply_capacity_verified":False,"forecast_validated":False,"valuation_peer_universe_approved":False,"trade_authorized":False,"state":"RESEARCH_ONLY_SUPPLY_RISK_REVIEW_REQUIRED"}
        return {"report":body,"sha256":digest(body)}
