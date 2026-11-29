"""Market discount-rate research diagnostics. Offline synthetic inputs only.
Returns are total-return indices in the same currency with matched sessions.
Source authenticity, economic suitability and target leverage remain unverified.
"""
from dataclasses import dataclass,asdict,replace
from datetime import date
from decimal import Decimal,localcontext
from method_gate import require,time,digest,nonempty
from fcff_wacc import d,out,calc_wacc,Scenario

@dataclass(frozen=True)
class Point:
    session:str
    level:float
    available_at:str
@dataclass(frozen=True)
class Series:
    asset_id:str
    currency:str
    source_ref:str
    calendar_ref:str
    basis:str
    points:tuple[Point,...]
@dataclass(frozen=True)
class Rate:
    value:float
    kind:str
    currency:str
    observed_at:str
    available_at:str
    source_ref:str
@dataclass(frozen=True)
class Inputs:
    asset_id:str
    benchmark_id:str
    currency:str
    as_of:str
    sessions:tuple[str,...]
    equity:Series
    market:Series
    risk_free:Rate
    erp:Rate
    debt_cost:Rate
    tax:Rate
    market_equity:Rate
    market_debt:Rate
    target_debt_weight:Rate
    preferred_capital:Rate
    noncontrolling_capital:Rate

def source(x):
    require(nonempty(x) and x.startswith("synthetic:"),"SYNTHETIC_SOURCE")
def values(series,sessions,cutoff,currency,asset):
    require(isinstance(series,Series) and series.asset_id==asset and series.currency==currency,"SERIES_IDENTITY")
    require(series.basis=="TOTAL_RETURN_INDEX","RETURN_BASIS")
    source(series.source_ref);source(series.calendar_ref)
    require(isinstance(series.points,tuple) and all(isinstance(p,Point) for p in series.points),"POINT_SCHEMA")
    require(tuple(p.session for p in series.points)==sessions,"SESSION_COVERAGE")
    vals=[]
    for p in series.points:
        av=time(p.available_at)
        require(date.fromisoformat(p.session)<=av.date() and av<=cutoff,"POINT_AVAILABILITY")
        x=d(p.level);require(x>0,"INDEX_LEVEL")
        vals.append(x)
    return [b/a-1 for a,b in zip(vals,vals[1:])]
def regress(y,x):
    n=len(x)
    require(len(y)==n and n>=60,"SAMPLE_MINIMUM")
    mx=sum(x)/n;my=sum(y)/n
    xx=sum((a-mx)**2 for a in x);yy=sum((b-my)**2 for b in y)
    require(xx>Decimal("0.000000000001"),"MARKET_VARIANCE")
    require(yy>0,"ASSET_VARIANCE")
    xy=sum((a-mx)*(b-my) for a,b in zip(x,y))
    beta=xy/xx;alpha=my-beta*mx
    residual=sum((b-alpha-beta*a)**2 for a,b in zip(x,y))
    se=(residual/(n-2)/xx).sqrt()
    return {"beta":beta,"alpha_per_session":alpha,"r_squared":max(Decimal(0),min(Decimal(1),1-residual/yy)),"beta_standard_error_iid":se,"n":n}
def beta_diagnostic(r):
    cutoff=time(r.as_of)
    require(r.asset_id!=r.benchmark_id and r.currency in ("KRW","USD"),"CONTEXT")
    require(isinstance(r.sessions,tuple) and 61<=len(r.sessions)<=253,"SESSION_COUNT")
    parsed=[date.fromisoformat(s) for s in r.sessions]
    require(all(a<b for a,b in zip(parsed,parsed[1:])),"SESSION_ORDER")
    require(r.equity.calendar_ref==r.market.calendar_ref,"CALENDAR_MISMATCH")
    y=values(r.equity,r.sessions,cutoff,r.currency,r.asset_id)
    x=values(r.market,r.sessions,cutoff,r.currency,r.benchmark_id)
    result=regress(y,x)
    recent=regress(y[-60:],x[-60:])
    return result,recent
def read(rate,kind,currency,cutoff,lo,hi,max_age):
    require(isinstance(rate,Rate) and rate.kind==kind and rate.currency==currency,"RATE_IDENTITY:"+kind)
    source(rate.source_ref)
    obs=time(rate.observed_at);avail=time(rate.available_at)
    require(obs<=avail<=cutoff,"RATE_AVAILABILITY:"+kind)
    require((cutoff-obs).total_seconds()<=max_age*86400,"STALE:"+kind)
    v=d(rate.value);require(lo<=v<=hi,"RATE_BOUND:"+kind)
    return v
def evaluate(r,*,scope):
    require(scope=="SYNTHETIC_ONLY","LIVE_SCOPE_BLOCKED")
    require(isinstance(r,Inputs),"INPUT_SCHEMA")
    with localcontext() as ctx:
        ctx.prec=60
        cutoff=time(r.as_of);c=r.currency
        full,recent=beta_diagnostic(r)
        beta=full["beta"];require(0<=beta<=5,"BETA_DOMAIN")
        rf=read(r.risk_free,"SOVEREIGN_NOMINAL_10Y",c,cutoff,0,30,10)
        erp=read(r.erp,"FORWARD_EQUITY_RISK_PREMIUM",c,cutoff,0,30,90)
        kd=read(r.debt_cost,"MARGINAL_PRETAX_DEBT_COST",c,cutoff,0,50,30)
        tax=read(r.tax,"MARGINAL_TAX_PERCENT",c,cutoff,0,60,365)/100
        e=read(r.market_equity,"COMMON_MARKET_EQUITY",c,cutoff,1,10**18,10)
        debt=read(r.market_debt,"MARKET_DEBT_INCLUDING_LEASES",c,cutoff,0,10**18,90)
        pref=read(r.preferred_capital,"PREFERRED_MARKET_CAPITAL",c,cutoff,0,10**18,90)
        nci=read(r.noncontrolling_capital,"NONCONTROLLING_MARKET_CAPITAL",c,cutoff,0,10**18,90)
        require(pref==0 and nci==0,"MULTI_CLASS_CAPITAL_REVIEW_REQUIRED")
        target=read(r.target_debt_weight,"TARGET_DEBT_WEIGHT_PERCENT",c,cutoff,0,95,365)/100
        # Hamada approximation: zero debt beta and stable tax shield assumptions.
        unlevered=beta/(1+(1-tax)*debt/e)
        target_beta=unlevered*(1+(1-tax)*target/(1-target))
        require(0<=target_beta<=5,"TARGET_BETA_DOMAIN")
        ke=rf+target_beta*erp
        after_tax=kd*(1-tax)
        wacc=(1-target)*ke+target*after_tax
        require(0<ke<=80 and 0<wacc<=80,"DISCOUNT_DOMAIN")
        def row(r):return {k:out(v) if isinstance(v,Decimal) else v for k,v in r.items()}
        body={"schema":"qt_market_discount_research_v1","input_sha256":digest(asdict(r)),"asset_id":r.asset_id,"currency":c,"as_of":r.as_of,"beta_full":row(full),"beta_recent_60":row(recent),"beta_instability_warning":abs(beta-recent["beta"])>Decimal(".5"),"unlevered_beta":out(unlevered),"target_levered_beta":out(target_beta),"current_debt_weight_pct":out(debt/(e+debt)*100),"target_debt_weight_pct":out(target*100),"cost_of_equity_pct":out(ke),"after_tax_debt_cost_pct":out(after_tax),"wacc_pct":out(wacc),"assumptions":["HAMADA_ZERO_DEBT_BETA","STABLE_TAX_SHIELD","MARGINAL_DEBT_COST_HELD_FIXED","CALLER_DECLARED_TOTAL_RETURN_AND_CALENDAR"],"state":"REVIEW_REQUIRED","source_verified":False,"calendar_completeness_verified":False,"corporate_actions_verified":False,"benchmark_suitability_verified":False,"economic_assumptions_validated":False,"discount_approved":False,"trade_authorized":False}
        return {"report":body,"sha256":digest(body)}

def bind_synthetic_scenario(r,s,*,scope):
    """Recompute rather than trust a caller-provided report, then check legacy arithmetic."""
    require(isinstance(s,Scenario),"SCENARIO")
    report=evaluate(r,scope=scope)["report"]
    # Recompute the underlying unrounded beta for the downstream engine.
    with localcontext() as ctx:
        ctx.prec=60
        beta=beta_diagnostic(r)[0]["beta"];tax=d(r.tax.value)/100
        e=d(r.market_equity.value);debt=d(r.market_debt.value);target=d(r.target_debt_weight.value)/100
        beta=beta/(1+(1-tax)*debt/e)*(1+(1-tax)*target/(1-target))
        updated=replace(s,risk_free_pct=r.risk_free.value,beta=float(beta),equity_risk_premium_pct=r.erp.value,pretax_debt_cost_pct=r.debt_cost.value,marginal_tax_pct=r.tax.value,target_debt_weight_pct=r.target_debt_weight.value,assumption_refs=tuple(sorted(set(s.assumption_refs+("synthetic:discount:"+report["input_sha256"],)))))
        ke,_,w,_=calc_wacc(updated)
        require(abs(ke*100-Decimal(report["cost_of_equity_pct"]))<=Decimal(".000001") and abs(w*100-Decimal(report["wacc_pct"]))<=Decimal(".000001"),"LEGACY_CROSSCHECK")
        return updated

def readiness(*,asset_id,currency):
    require(nonempty(asset_id) and currency in ("KRW","USD"),"CONTEXT")
    return {"asset_id":asset_id,"currency":currency,"state":"BLOCKED_REAL_DISCOUNT","missing":["VERIFIED_PAIRED_TOTAL_RETURN_SERIES_AND_CALENDAR","VERIFIED_CURRENCY_MATCHED_SOVEREIGN_CURVE","VERIFIED_FORWARD_EQUITY_RISK_PREMIUM","VERIFIED_MARGINAL_DEBT_COST","VERIFIED_TAX_AND_MARKET_CAPITAL_STRUCTURE","APPROVED_TARGET_LEVERAGE","SHARE_CLASS_AND_NCI_CAPITAL_TREATMENT"],"wacc_pct":None,"discount_approved":False,"trade_authorized":False}
