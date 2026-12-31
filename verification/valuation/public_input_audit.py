"""Fixed Samsung FY2025 public-filing input audit, not a live valuation adapter.

Accepts the existing six-metric DART case_pilot summary. The IR values are a
small manually transcribed public-filing reference, not raw vendor data.
No network, credentials, persistent collector, target or investment authority.
"""
from decimal import Decimal,localcontext,ROUND_HALF_UP
from method_gate import require,time,digest

ASSET="KRX:005930"
PERIOD="2025-12-31"
RECEIPT="20260310002820"
AVAILABLE="2026-03-10T23:59:59+09:00"
IR="https://images.samsung.com/is/content/samsung/assets/global/ir/docs/2025_con_quarter04_all.pdf"
DART="https://dart.fss.or.kr/dsaf001/main.do?rcpNo="+RECEIPT
# Official IR FY2025 audited CFS, page numbers as printed. Monetary amounts
# in KRW millions except shares (thousands) and published EPS (KRW/share).
FACTS={
 "assets":(566942110,"KRW_MILLION",8),
 "liabilities":(130621773,"KRW_MILLION",7),
 "equity":(436320337,"KRW_MILLION",8),
 "revenue":(333605938,"KRW_MILLION",9),
 "operating_income":(43601051,"KRW_MILLION",9),
 "net_income":(45206805,"KRW_MILLION",9),
 "parent_income":(44260956,"KRW_MILLION",9),
 "nci_income":(945849,"KRW_MILLION",9),
 "ordinary_diluted_income":(38903109,"KRW_MILLION",75),
 "preference_diluted_income":(5357847,"KRW_MILLION",75),
 "weighted_diluted_ordinary_shares":(5891373,"SHARES_THOUSAND",75),
 "reported_diluted_ordinary_eps":(6603,"KRW_PER_SHARE",75),
 "operating_cash_flow":(85315148,"KRW_MILLION",15),
 "ppe_acquisition_outflow":(47522179,"KRW_MILLION",15),
 "intangible_acquisition_outflow":(4630970,"KRW_MILLION",15),
 "depreciation":(43605740,"KRW_MILLION",76),
 "amortization":(3320852,"KRW_MILLION",76),
 "cash_equivalents":(57856378,"KRW_MILLION",16),
 "book_borrowings_and_debentures":(25239139,"KRW_MILLION",77),
 "book_nci":(12007082,"KRW_MILLION",8),
}
BASE=("assets","liabilities","equity","revenue","operating_income","net_income")
MISSING={
 "FCFE_DCF":["VERIFIED_NORMALIZED_FCFE_ORDINARY","CURRENT_DILUTED_ORDINARY_SHARE_COUNT","COST_OF_EQUITY","FORECAST_AND_SCENARIO_ASSUMPTIONS","CURRENT_QUOTE"],
 "FCFF_DCF":["NORMALIZED_OPERATING_TAX_AND_NWC","LEASE_CONSISTENT_CAPEX_AND_DEPRECIATION","MARKET_DEBT_AND_EQUITY","EXCESS_CASH_AND_NONOPERATING_ASSETS","MARKET_NCI_AND_PREFERENCE_CLAIM_TREATMENT","OTHER_DEBT_LIKE_CLAIMS","CURRENT_DILUTED_ORDINARY_SHARE_COUNT","WACC_AND_TERMINAL_ROIC","FORECAST_AND_SCENARIO_ASSUMPTIONS","CURRENT_QUOTE"],
 "PE":["NORMALIZED_ORDINARY_INCOME","CURRENT_DILUTED_ORDINARY_SHARE_COUNT","VERIFIED_COMPARABLE_UNIVERSE_AND_MULTIPLES","FORECAST_AND_SCENARIO_ASSUMPTIONS","CURRENT_QUOTE"],
 "EV_EBITDA":["NORMALIZED_EBITDA_AND_LEASE_BASIS","MARKET_DEBT_AND_EQUITY","EXCESS_CASH_AND_NONOPERATING_ASSETS","MARKET_NCI_AND_PREFERENCE_CLAIM_TREATMENT","OTHER_DEBT_LIKE_CLAIMS","CURRENT_DILUTED_ORDINARY_SHARE_COUNT","VERIFIED_COMPARABLE_UNIVERSE_AND_MULTIPLES","FORECAST_AND_SCENARIO_ASSUMPTIONS","CURRENT_QUOTE"],
}
def run(summary,*,as_of,scope):
    require(scope=="DATED_PUBLIC_FILING_AUDIT","SCOPE")
    require(time(as_of)>=time(AVAILABLE),"BEFORE_FILING_AVAILABLE")
    require(isinstance(summary,dict) and summary.get("state")=="REPORT_READY","DART_SUMMARY_NOT_READY")
    require(summary.get("asset_id")==ASSET and summary.get("period")==PERIOD and summary.get("filing_ref")==RECEIPT,"DART_IDENTITY")
    require(summary.get("metric_unit")=="KRW_TRILLION" and time(summary.get("publication_date_eod"))==time(AVAILABLE),"DART_UNIT_OR_DATE")
    require(summary.get("accounting_identity_check")=="PASS_WITHIN_1000_KRW","DART_ACCOUNTING_CHECK")
    require(all(summary.get(k) is False for k in ("valuation_authority","portfolio_authority","trade_authority")),"DART_AUTHORITY")
    metrics=summary.get("metrics")
    require(isinstance(metrics,dict) and set(metrics)==set(BASE),"DART_METRIC_COVERAGE")
    with localcontext() as ctx:
        ctx.prec=50
        def v(k):return Decimal(FACTS[k][0])
        def s(x):return str(x.quantize(Decimal(".000001"),rounding=ROUND_HALF_UP))
        comparison=[]
        for k in BASE:
            expected=str((v(k)/Decimal(10**6)).quantize(Decimal(".001"),rounding=ROUND_HALF_UP))
            require(isinstance(metrics[k],str) and metrics[k]==expected,"DART_IR_ROUNDING_MISMATCH:"+k)
            comparison.append({"metric":k,"dart_krw_trillion":metrics[k],"ir_krw_million":FACTS[k][0],"status":"MATCH_AT_DART_DISPLAY_PRECISION"})
        require(v("assets")==v("liabilities")+v("equity"),"IR_BALANCE")
        require(v("net_income")==v("parent_income")+v("nci_income"),"IR_NCI")
        require(v("parent_income")==v("ordinary_diluted_income")+v("preference_diluted_income"),"IR_SHARE_CLASS_ALLOCATION")
        eps=v("ordinary_diluted_income")*1000/v("weighted_diluted_ordinary_shares")
        require(eps.quantize(Decimal(1),rounding=ROUND_HALF_UP)==v("reported_diluted_ordinary_eps"),"IR_EPS")
        capex=v("ppe_acquisition_outflow")+v("intangible_acquisition_outflow")
        da=v("depreciation")+v("amortization")
        diagnostics={
            "historical_diluted_eps_recalculated_krw":s(eps),
            "historical_diluted_eps_reported_krw":int(v("reported_diluted_ordinary_eps")),
            "wrong_total_net_income_over_ordinary_shares_krw":s(v("net_income")*1000/v("weighted_diluted_ordinary_shares")),
            "da_krw_million":str(da),"cash_acquisition_capex_krw_million":str(capex),
            "cfo_less_cash_acquisition_capex_krw_million":str(v("operating_cash_flow")-capex),
            "ebit_plus_reported_da_krw_million":str(v("operating_income")+da),
        }
        report={"schema":"qt_dated_public_valuation_input_audit_v1","asset_id":ASSET,"period":PERIOD,"filing_ref":RECEIPT,"as_of":as_of,"sources":{"ir":IR,"dart":DART},"manual_ir_facts":{k:{"value":x[0],"unit":x[1],"printed_page":x[2]} for k,x in FACTS.items()},"dart_summary_sha256":digest(summary),"crosscheck":comparison,"diagnostics":diagnostics,
            "non_substitution_rules":["CFO_MINUS_CAPEX_IS_NOT_FCFE_OR_FCFF","BOOK_BORROWINGS_NOT_MARKET_DEBT","CASH_EQUIVALENTS_NOT_EXCESS_CASH","WEIGHTED_AVERAGE_DILUTED_SHARES_NOT_CURRENT_SHARES","REPORTED_EBIT_PLUS_DA_NOT_NORMALIZED_EBITDA","PARENT_PROFIT_NOT_ORDINARY_SHARE_PROFIT","PREFERENCE_SHARE_CAPITAL_NOT_MARKET_CLAIM"],
            "methods":[{"method":k,"state":"BLOCKED_MISSING_OR_UNVERIFIED_INPUTS","missing":list(vs)} for k,vs in MISSING.items()],
            "state":"BLOCKED_REAL_VALUATION","source_transcription":"MANUAL_OFFICIAL_IR_PAGE_CHECK","dart_check_precision":"KRW_TRILLION_3_DECIMALS","fresh_dart_request":False,"raw_source_verified_by_code":False,"latest_period_claimed":False,"valuation_target_approved":False,"portfolio_authorized":False,"trade_authorized":False}
        return {"report":report,"report_sha256":digest(report)}
