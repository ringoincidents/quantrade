"""Synthetic operating-capital reconciliation and consolidated WACC diagnostics.

Book invested capital and market capitalization are deliberately separate.
No real-source ingestion, approved cost estimates or valuation promotion.
"""
from dataclasses import dataclass,asdict
from datetime import date
from decimal import Decimal,localcontext
from method_gate import require,nonempty,time,digest
from fcff_wacc import d,out
from market_discount import Rate,read,source

@dataclass(frozen=True)
class Balance:
    period_end:str
    available_at:str
    currency:str
    source_refs:tuple[str,...]
    operating_assets:float
    nonoperating_assets:float
    noninterest_operating_liabilities:float
    interest_bearing_debt_including_leases:float
    other_financing_liabilities:float
    total_equity_including_nci:float
    total_assets:float
    total_liabilities:float

@dataclass(frozen=True)
class OperatingYear:
    asset_id:str
    currency:str
    as_of:str
    period_start:str
    period_end:str
    available_at:str
    opening:Balance
    closing:Balance
    normalized_ebit:float
    operating_tax_pct:float
    depreciation:float
    capex:float
    increase_operating_nwc:float
    other_net_operating_investment:float
    source_refs:tuple[str,...]
    assumption_refs:tuple[str,...]
    basis:str="CONSOLIDATED_OPERATING_LEASES_AS_DEBT"

@dataclass(frozen=True)
class Capital:
    kind:str
    market_value:Rate
    pretax_required_return:Rate|None
    tax_deductible:bool

@dataclass(frozen=True)
class CapitalStructure:
    asset_id:str
    currency:str
    as_of:str
    capital_as_of:str
    claims:tuple[Capital,...]
    marginal_tax_pct:Rate
    basis:str="CONSOLIDATED_FCFF_CURRENT_MARKET_WEIGHTS"

KINDS=("COMMON","PREFERRED","DEBT","NCI")
def sources(xs):
    require(isinstance(xs,tuple) and 1<=len(xs)<=64 and len(set(xs))==len(xs),"SOURCE_REFS")
    for x in xs:source(x)
def context(asset,currency):
    require(nonempty(asset) and currency in ("KRW","USD"),"CONTEXT")
def balance(b,currency,cutoff):
    require(isinstance(b,Balance) and b.currency==currency,"BALANCE_CURRENCY")
    sources(b.source_refs)
    require(date.fromisoformat(b.period_end)<=time(b.available_at).date() and time(b.available_at)<=cutoff,"BALANCE_AVAILABILITY")
    oa,no,ol,debt,other,eq,assets,liab=(d(getattr(b,k)) for k in ("operating_assets","nonoperating_assets","noninterest_operating_liabilities","interest_bearing_debt_including_leases","other_financing_liabilities","total_equity_including_nci","total_assets","total_liabilities"))
    require(min(oa,no,ol,debt,other,assets,liab)>=0,"BALANCE_SIGN")
    require(oa+no==assets,"ASSET_CLASSIFICATION")
    require(ol+debt+other==liab,"LIABILITY_CLASSIFICATION")
    require(assets==liab+eq,"BALANCE_IDENTITY")
    operating=oa-ol
    financing=eq+debt+other-no
    require(operating==financing and operating>0,"INVESTED_CAPITAL")
    return operating

def roic(r,*,scope):
    require(scope=="SYNTHETIC_ONLY","LIVE_SCOPE_BLOCKED")
    require(isinstance(r,OperatingYear) and r.basis=="CONSOLIDATED_OPERATING_LEASES_AS_DEBT","OPERATING_BASIS")
    context(r.asset_id,r.currency)
    sources(r.source_refs);sources(r.assumption_refs)
    cutoff=time(r.as_of);start=date.fromisoformat(r.period_start);end=date.fromisoformat(r.period_end)
    require(350<=(end-start).days<=380,"ANNUAL_PERIOD")
    require((start-date.fromisoformat(r.opening.period_end)).days==1 and r.closing.period_end==r.period_end,"BALANCE_PERIOD_ALIGNMENT")
    require(end<=time(r.available_at).date() and time(r.available_at)<=cutoff,"OPERATING_AVAILABILITY")
    with localcontext() as ctx:
        ctx.prec=60
        opening=balance(r.opening,r.currency,cutoff);closing=balance(r.closing,r.currency,cutoff)
        avg=(opening+closing)/2
        ebit=d(r.normalized_ebit);tax=d(r.operating_tax_pct)/100
        require(0<=tax<=Decimal(".6"),"TAX_BOUND")
        # No immediate tax benefit assumed on operating losses.
        nopat=ebit-max(ebit,Decimal(0))*tax
        da,capex,nwc,other=map(d,(r.depreciation,r.capex,r.increase_operating_nwc,r.other_net_operating_investment))
        require(da>=0 and capex>=0,"INVESTMENT_SIGN")
        reinvest=capex-da+nwc+other
        rate=nopat/avg*100
        # A historical reinvestment/ROIC product is a diagnostic, not an observed
        # growth rate or a forecast. Do not extrapolate loss/disinvestment cases.
        reinvest_rate=reinvest/nopat if nopat>0 else None
        growth=rate*reinvest_rate if reinvest_rate is not None and 0<=reinvest_rate<=1 and rate>0 else None
        body={"schema":"qt_roic_research_v1","input_sha256":digest(asdict(r)),"asset_id":r.asset_id,"currency":r.currency,"as_of":r.as_of,"period_end":r.period_end,"opening_invested_capital":out(opening),"closing_invested_capital":out(closing),"average_invested_capital":out(avg),"nopat":out(nopat),"roic_pct":out(rate),"net_operating_reinvestment":out(reinvest),"capital_change_less_reinvestment":out(closing-opening-reinvest),"reinvestment_rate_pct":out(reinvest_rate*100) if reinvest_rate is not None else None,"conditional_growth_proxy_pct":out(growth) if growth is not None else None,"fcff_proxy":out(nopat-reinvest),"state":"REVIEW_REQUIRED","accounting_partition_verified_economically":False,"capital_rollforward_reconciled":False,"growth_forecast_validated":False,"source_verified":False,"trade_authorized":False}
        return {"report":body,"sha256":digest(body)}

def multi_wacc(r,*,scope):
    require(scope=="SYNTHETIC_ONLY","LIVE_SCOPE_BLOCKED")
    require(isinstance(r,CapitalStructure) and r.basis=="CONSOLIDATED_FCFF_CURRENT_MARKET_WEIGHTS","CAPITAL_BASIS")
    context(r.asset_id,r.currency)
    cutoff=time(r.as_of);capital_time=time(r.capital_as_of)
    require(capital_time<=cutoff,"CAPITAL_TIME")
    require(isinstance(r.claims,tuple) and len(r.claims)==4 and all(isinstance(c,Capital) for c in r.claims),"CLAIM_SCHEMA")
    require(set(c.kind for c in r.claims)==set(KINDS),"CLAIM_COVERAGE")
    with localcontext() as ctx:
        ctx.prec=60
        tax=read(r.marginal_tax_pct,"MARGINAL_TAX_PERCENT",r.currency,cutoff,0,60,365)/100
        components=[]
        for k in KINDS:
            c=next(c for c in r.claims if c.kind==k)
            require(type(c.tax_deductible) is bool and c.tax_deductible==(k=="DEBT"),"TAX_SHIELD_CLASS")
            v=read(c.market_value,k+"_MARKET_VALUE",r.currency,cutoff,0,10**18,10)
            require(time(c.market_value.observed_at)==capital_time,"CAPITAL_TIMESTAMP_MISMATCH")
            if v==0:
                require(c.pretax_required_return is None,"ZERO_CAPITAL_COST_MUST_BE_ABSENT")
                cost=Decimal(0)
            else:
                cost=read(c.pretax_required_return,k+"_REQUIRED_RETURN_PCT",r.currency,cutoff,0,80,30)
                require(cost>0,"POSITIVE_CLAIM_COST")
            if k=="COMMON":require(v>0,"COMMON_CAPITAL_REQUIRED")
            components.append((k,v,cost,cost*(1-tax) if k=="DEBT" else cost))
        total=sum(x[1] for x in components)
        wacc=sum(v/total*after for _,v,_,after in components)
        require(0<wacc<=80,"WACC_DOMAIN")
        rows=[{"kind":k,"market_value":out(v),"weight_pct":out(v/total*100),"required_return_pct":out(cost) if v else None,"after_tax_cost_pct":out(after) if v else None,"wacc_contribution_pp":out(v/total*after)} for k,v,cost,after in components]
        body={"schema":"qt_multiclass_wacc_research_v1","input_sha256":digest(asdict(r)),"asset_id":r.asset_id,"currency":r.currency,"as_of":r.as_of,"capital_as_of":r.capital_as_of,"total_market_capital":out(total),"capital_components":rows,"wacc_pct":out(wacc),"state":"REVIEW_REQUIRED","costs_are_supplied_not_estimated":True,"capital_classification_verified":False,"tax_shield_economics_verified":False,"target_leverage_optimized":False,"legacy_two_claim_engine_compatible":all(v==0 for k,v,_,_ in components if k in ("PREFERRED","NCI")),"source_verified":False,"discount_approved":False,"trade_authorized":False}
        return {"report":body,"sha256":digest(body)}

def diagnose(operating,capital,*,scope):
    require(scope=="SYNTHETIC_ONLY","LIVE_SCOPE_BLOCKED")
    require(isinstance(operating,OperatingYear) and isinstance(capital,CapitalStructure),"INPUT_SCHEMA")
    require(operating.asset_id==capital.asset_id and operating.currency==capital.currency and time(operating.as_of)==time(capital.as_of),"CASE_ALIGNMENT")
    a=roic(operating,scope=scope);b=multi_wacc(capital,scope=scope)
    with localcontext() as ctx:
        ctx.prec=60
        ar=a["report"];br=b["report"]
        # Only display precision is used in this diagnostic; it is not a forecast.
        spread=Decimal(ar["roic_pct"])-Decimal(br["wacc_pct"])
        eva=Decimal(ar["average_invested_capital"])*spread/100
        body={"schema":"qt_operating_capital_diagnostic_v1","roic":a,"wacc":b,"historical_roic_minus_current_wacc_pp":out(spread),"illustrative_economic_profit":out(eva),"comparison_is_historical_vs_current":True,"economic_profit_is_forecast":False,"state":"REVIEW_REQUIRED","source_verified":False,"valuation_target_approved":False,"trade_authorized":False}
        return {"report":body,"sha256":digest(body)}
