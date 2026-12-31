"""Dated Samsung public-source readiness, offline manual references only.

Small selected factual observations, not a raw price history or live data feed.
No rights grant, no latest quote selection, no valuation or capital authority.
"""
from dataclasses import dataclass,asdict
from datetime import date
from decimal import Decimal,localcontext
from method_gate import require,time,digest
from public_input_audit import FACTS,IR,MISSING

Q3="https://images.samsung.com/kdp/ir/business-report/2026_3Q_Interim_Business_Report_kr.pdf"
SHARES="https://www.samsung.com/sec/ir/stock-information/listing-info/"
DISPOSAL="https://www.samsung.com/sec/ir/reports-disclosures/public-disclosure/4096/"
BOK="https://www.bok.or.kr/portal/bbs/P0002018/view.do?menuNo=200366&nttId=11067075"
YIELD="https://www.yna.co.kr/view/AKR20261125149100008"
AVAILABLE="2026-11-16T23:59:59+09:00"
OBSERVED="2026-11-29"
KEYS=("revenue","operating_income","net_income","parent_income","nci_income","operating_cash_flow","ppe_acquisition_outflow","intangible_acquisition_outflow")
@dataclass(frozen=True)
class Flow:
    period_start:str
    period_end:str
    available_at:str
    scope:str
    unit:str
    source_ref:str
    values:tuple[int,...]

def flow_reference():
    return (
        Flow("2025-01-01","2025-12-31","2026-03-10T23:59:59+09:00","CFS","KRW_MILLION",IR,tuple(FACTS[k][0] for k in KEYS)),
        Flow("2025-01-01","2025-09-30",AVAILABLE,"CFS","KRW_MILLION",Q3,(239768567,23527391,25565060,24968902,596158,56515496,37640726,3420768)),
        Flow("2026-01-01","2026-09-30",AVAILABLE,"CFS","KRW_MILLION",Q3,(500626123,254165691,193985871,193578792,407079,243942116,58153127,2474519)),
    )
def ttm(flows,*,as_of):
    require(isinstance(flows,tuple) and len(flows)==3 and all(isinstance(f,Flow) for f in flows),"FLOW_SCHEMA")
    cutoff=time(as_of)
    expected=(("2025-01-01","2025-12-31"),("2025-01-01","2025-09-30"),("2026-01-01","2026-09-30"))
    for f,period in zip(flows,expected):
        require((f.period_start,f.period_end)==period,"PERIOD_ALIGNMENT")
        require(f.scope=="CFS" and f.unit=="KRW_MILLION","SCOPE_OR_UNIT")
        require(date.fromisoformat(f.period_end)<=time(f.available_at).date() and time(f.available_at)<=cutoff,"PUBLICATION_TIME")
        require(f.source_ref in (IR,Q3),"SOURCE")
        require(len(f.values)==len(KEYS) and all(type(x) is int and abs(x)<=10**15 for x in f.values),"FLOW_VALUES")
        m=dict(zip(KEYS,f.values))
        require(m["net_income"]==m["parent_income"]+m["nci_income"],"PROFIT_ATTRIBUTION")
        require(m["revenue"]>0 and min(m["ppe_acquisition_outflow"],m["intangible_acquisition_outflow"])>=0,"FLOW_SIGN")
    annual,previous,current=(dict(zip(KEYS,f.values)) for f in flows)
    # Only additive flows: never add quarterly EPS or balance sheet stocks.
    result={k:annual[k]-previous[k]+current[k] for k in KEYS}
    require(result["revenue"]>0 and min(result["ppe_acquisition_outflow"],result["intangible_acquisition_outflow"])>=0,"TTM_FLOW_SIGN")
    result["cash_acquisition_capex"]=result["ppe_acquisition_outflow"]+result["intangible_acquisition_outflow"]
    result["cfo_less_cash_acquisition_capex"]=result["operating_cash_flow"]-result["cash_acquisition_capex"]
    return result

def run(*,scope,as_of):
    require(scope=="DATED_PUBLIC_REFERENCE_AUDIT","SCOPE")
    require(time(as_of)>=time("2026-11-29T00:00:00+09:00"),"REFERENCE_OBSERVED_LATER")
    flows=flow_reference();v=ttm(flows,as_of=as_of)
    # Page 49 and pp.51-55 in issuer report. Balance values are point-in-time.
    assets,liabilities,equity=791841881,177730304,614111577
    require(assets==liabilities+equity,"BALANCE")
    issued_common,issued_pref,treasury_common,treasury_pref=5846278608,802371203,127670794,0
    require(issued_common+issued_pref==6648649811,"ISSUED_TOTAL")
    ordinary=issued_common-treasury_common;pref=issued_pref-treasury_pref
    # The issuer disclosed further treasury transactions after quarter end.
    # No claim of complete event coverage, no rolling forward partial events.
    sources={"annual":IR,"interim":Q3,"share_counts":SHARES,"disposal":DISPOSAL,"official_3y_yield":BOK,"secondary_10y_yield":YIELD,
        "common_quote_a":"https://kr.investing.com/equities/samsung-electronics-co-ltd-historical-data",
        "common_quote_b":"https://alphasquare.co.kr/home/stock-information?code=005930&issue-type=report",
        "preferred_quote":"https://kr.investing.com/equities/samsung-electronics-co-pref-historical-data"}
    with localcontext() as ctx:
        ctx.prec=50
        body={"schema":"qt_public_valuation_readiness_v1","asset_id":"KRX:005930","as_of":as_of,"manual_reference_observed_date":OBSERVED,"sources":sources,"ttm_input_sha256":digest([asdict(f) for f in flows]),"ttm_period":["2025-10-01","2026-09-30"],"ttm_krw_million":v,"ttm_operating_margin_pct":str((Decimal(v["operating_income"])/v["revenue"]*100).quantize(Decimal(".01"))),
        "balance_2026_09_30_krw_million":{"assets":assets,"liabilities":liabilities,"equity":equity,"cash_equivalents":90800375,"short_term_financial_products":123973901},
        "shares_2026_09_30":{"issued_common":issued_common,"issued_preferred":issued_pref,"treasury_common":treasury_common,"treasury_preferred":treasury_pref,"common_excluding_treasury":ordinary,"preferred_excluding_treasury":pref,"current_diluted_share_count":None,"state":"DATED_ONLY_POST_PERIOD_EVENTS_UNRECONCILED","known_events":[{"kind":"TREASURY_ACQUISITION","common_shares":9056305,"source":"interim note 29","event_coverage_complete":False},{"kind":"TREASURY_DISPOSAL","common_shares":4690,"event_date":"2026-10-30","disclosed_date":"2026-11-04","event_coverage_complete":False}]},
        "quotes":{"session":"2026-11-25","common_candidates_krw":[{"source":"common_quote_a","value":170700},{"source":"common_quote_b","value":166900}],"preferred_candidate_krw":134800,"selected_common":None,"selected_preferred":None,"state":"BLOCKED_CONFLICT_AND_NO_OFFICIAL_CLOSE"},
        "risk_free":{"session":"2026-11-25","official_3y_pct":"3.583","secondary_10y_candidate_pct":"3.761","selected_10y_pct":None,"state":"BLOCKED_OFFICIAL_10Y_NOT_VERIFIED"},
        "source_acceptance":[{"input":k,"state":s,"next":n} for k,s,n in (
         ("TTM_REPORTED_FLOWS","MANUAL_DATED_REFERENCE","Automated receipt-specific annual/YTD extraction and revision audit"),
         ("DART_EXACT_ACCOUNT_MAPPING","MOCK_ONLY","Coordinated authenticated one-shot; verify IDs and signs"),
         ("CURRENT_SHARE_CLASSES","DATED_ONLY","Official all-event treasury/issuance rollforward and dilution"),
         ("CURRENT_CLOSE","CONFLICT","Reconcile official KRX close for both classes"),
         ("SOVEREIGN_10Y_KRW","SECONDARY_ONLY","Official KOFIA/ECOS matched date"),
         ("PAIRED_TOTAL_RETURNS","MISSING","Verified stock and benchmark total returns and calendar"),
         ("ERP_AND_DEBT_COST","MISSING","Currency-matched forward ERP and issuer marginal debt cost"),
         ("ROIC_AND_CAPITAL_COSTS","MISSING","Economic operating classification and class-specific market costs"),
         ("PEER_UNIVERSE","MISSING","Point-in-time comparable universe and normalized earnings"),
         ("FORECAST_AND_REVIEW","MISSING","Economic scenarios and independent challenge"))],
        "methods":[{"method":k,"state":"BLOCKED","missing":list(m)} for k,m in MISSING.items()],"state":"BLOCKED_REAL_VALUATION","ttm_is_normalized_earnings":False,"cfo_less_capex_is_fcff":False,"market_cap_krw":None,"wacc_pct":None,"fair_value_krw":None,"source_rights_verified":False,"live_collection_performed_by_code":False,"valuation_target_approved":False,"trade_authorized":False}
        return {"report":body,"sha256":digest(body)}
