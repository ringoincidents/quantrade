"""Fixed FY2025 Samsung DART row mapping, verification only.

Candidate IFRS account IDs must be confirmed against real response rows.
No network by default, no current valuation or policy promotion.
"""
import re
from decimal import Decimal,localcontext,ROUND_HALF_UP
from datetime import datetime
from method_gate import require,time,digest
from public_input_audit import ASSET,PERIOD,RECEIPT,AVAILABLE,FACTS,BASE,DART,MISSING
from quantrade.capabilities.dart_fundamental_provider import DartFundamentalObservationProvider,DartProviderConfig
from quantrade.capabilities.fundamental_evidence import FundamentalQuery

# Each row: exact account ID, permitted statement divisions, provider base key.
# No Korean account-name guessing, dimension aggregation, or synonym fallback.
SPECS={
 "assets":("ifrs-full_Assets",("BS",),"TOTAL_ASSETS"),
 "liabilities":("ifrs-full_Liabilities",("BS",),"TOTAL_LIABILITIES"),
 "equity":("ifrs-full_Equity",("BS",),"TOTAL_EQUITY"),
 "revenue":("ifrs-full_Revenue",("IS","CIS"),"REVENUE"),
 "operating_income":("dart_OperatingIncomeLoss",("IS","CIS"),"OPERATING_INCOME"),
 "net_income":("ifrs-full_ProfitLoss",("IS","CIS"),"NET_INCOME"),
 "parent_income":("ifrs-full_ProfitLossAttributableToOwnersOfParent",("IS","CIS"),None),
 "nci_income":("ifrs-full_ProfitLossAttributableToNoncontrollingInterests",("IS","CIS"),None),
 "operating_cash_flow":("ifrs-full_CashFlowsFromUsedInOperatingActivities",("CF",),None),
 "ppe_acquisition_outflow":("ifrs-full_PurchaseOfPropertyPlantAndEquipment",("CF",),None),
 "intangible_acquisition_outflow":("ifrs-full_PurchaseOfIntangibleAssets",("CF",),None),
 "cash_equivalents":("ifrs-full_CashAndCashEquivalents",("BS",),None),
}
def key(account,division,base):
    return (base or "DART_ACCOUNT:"+account)+":"+division+":CURRENT_PERIOD"
KEYS=tuple(key(a,d,b) for a,ds,b in SPECS.values() for d in ds)
def integer_amount(x):
    require(isinstance(x,str) and len(x)<=40,"RAW_AMOUNT_TYPE")
    require(re.fullmatch(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)",x) is not None,"RAW_AMOUNT_FORMAT")
    n=int(x.replace(",",""))
    require(abs(n)<=10**18,"RAW_AMOUNT_BOUND")
    return n

class Capture:
    """Wrap injected transport, no extra requests, selected raw values in memory only."""
    def __init__(self,transport):
        self.transport=transport;self.rows=None;self.calls=0
    def get_bytes(self,*args,**kwargs):raise ValueError("ARCHIVE_BLOCKED")
    def get_json(self,endpoint,params):
        require(endpoint in ("list.json","fnlttSinglAcntAll.json") and self.calls<6,"REQUEST_BOUND")
        self.calls+=1
        require(params.get("corp_code")=="00126380","CORP_CODE")
        result=self.transport.get_json(endpoint,params)
        if endpoint=="fnlttSinglAcntAll.json":
            require(self.rows is None,"SECOND_FINANCIAL_REQUEST")
            require(str(params.get("bsns_year"))=="2025" and str(params.get("reprt_code"))=="11011" and params.get("fs_div")=="CFS","REQUEST_SCOPE")
            rows=result.get("list",[])
            require(isinstance(rows,list) and len(rows)<=2000 and all(isinstance(x,dict) for x in rows),"ROWS_SCHEMA")
            self.rows=[]
            for row in rows:
                require(row.get("corp_code")=="00126380" and str(row.get("bsns_year"))=="2025" and str(row.get("reprt_code"))=="11011" and row.get("rcept_no")==RECEIPT,"ROW_IDENTITY")
                require(row.get("fs_div","CFS")=="CFS","ROW_SCOPE")
                for name,(a,ds,b) in SPECS.items():
                    if row.get("account_id")==a and row.get("sj_div") in ds and row.get("account_detail","") in ("","-"):
                        self.rows.append((name,key(a,row["sj_div"],b),row.get("thstrm_amount"),row.get("currency"),"fs_div" in row))
        return result

def evaluate(transport,*,api_key,as_of,retrieved_at,scope):
    require(scope=="FIXED_FILING_MAPPING_VERIFICATION","SCOPE")
    require(time(AVAILABLE)<=time(as_of)<=time(retrieved_at),"TIME_BOUND")
    capture=Capture(transport)
    p=DartFundamentalObservationProvider(api_key=api_key,transport=capture,config=DartProviderConfig(statement_scope="CFS",allow_ofs_fallback=False,max_list_pages=4,report_codes=("11011",)),now=lambda:datetime.fromisoformat(retrieved_at.replace("Z","+00:00")),corp_code_overrides={"005930":"00126380"})
    result=p.query(FundamentalQuery(ASSET,as_of,KEYS,PERIOD,PERIOD))
    require(result.provider["provider_id"]=="OPEN_DART" and result.provider["corp_code"]=="00126380","PROVIDER")
    require(capture.rows is not None,"NO_FINANCIAL_RESPONSE")
    require(all(x["source_document_id"]==RECEIPT and x["asset_id"]==ASSET and x["fiscal_period_end"]==PERIOD and time(x["published_at"])==time(AVAILABLE) and x["source_ref"]==DART and x["normalization_method"].startswith("DART:CFS:") and x["point_in_time_selected"] is True and x["investment_authority"] is False for x in result.observations),"OBSERVATION_IDENTITY")
    rows=[];values={}
    with localcontext() as ctx:
        ctx.prec=50
        for name,(a,ds,b) in SPECS.items():
            selected=[x for x in capture.rows if x[0]==name and x[2] not in (None,"","-","N/A")]
            if not selected:
                rows.append({"metric":name,"state":"MISSING_EXACT_ACCOUNT"});continue
            if len(selected)!=1:
                rows.append({"metric":name,"state":"AMBIGUOUS_ACCOUNT"});continue
            _,k,raw,currency,explicit_scope=selected[0]
            require(currency=="KRW","ROW_CURRENCY")
            n=integer_amount(raw)
            matches=[x for x in result.observations if x["metric_key"]==k]
            require(len(matches)==1,"PROVIDER_ROW_BINDING")
            obs=matches[0]
            require(obs["currency"]=="KRW" and obs["unit"]=="KRW" and Decimal(str(obs["value"]))==Decimal(n),"PROVIDER_PRECISION_OR_UNIT")
            if name in ("assets","liabilities","equity","revenue","cash_equivalents","ppe_acquisition_outflow","intangible_acquisition_outflow"):
                require(n>=0,"SIGN_CONVENTION")
            rounded=int((Decimal(n)/10**6).quantize(Decimal(1),rounding=ROUND_HALF_UP))
            match=rounded==FACTS[name][0]
            rows.append({"metric":name,"state":"MATCH_AT_IR_MILLION_PRECISION" if match else "REFERENCE_MISMATCH","amount_krw":str(n),"ir_krw_million":FACTS[name][0],"observation_id":obs["observation_id"],"source_ref":obs["source_ref"],"evidence_ref":obs["evidence_ref"],"scope_explicit_in_row":explicit_scope})
            if match:values[name]=n
        diagnostics={}
        if all(k in values for k in ("assets","liabilities","equity")):
            require(values["assets"]==values["liabilities"]+values["equity"],"ACCOUNTING_IDENTITY")
        if all(k in values for k in ("net_income","parent_income","nci_income")):
            require(values["net_income"]==values["parent_income"]+values["nci_income"],"PROFIT_ATTRIBUTION")
        if all(k in values for k in ("operating_cash_flow","ppe_acquisition_outflow","intangible_acquisition_outflow")):
            diagnostics["cfo_less_cash_acquisition_capex_krw"]=str(values["operating_cash_flow"]-values["ppe_acquisition_outflow"]-values["intangible_acquisition_outflow"])
        body={"schema":"qt_dart_valuation_mapping_verification_v1","asset_id":ASSET,"period":PERIOD,"receipt":RECEIPT,"as_of":as_of,"retrieved_at":retrieved_at,"rows":rows,"matched_count":len(values),"requested_count":len(SPECS),"diagnostics":diagnostics,"not_mapped":["ordinary_diluted_income","preference_diluted_income","weighted_diluted_ordinary_shares","reported_diluted_ordinary_eps","depreciation","amortization","market_debt","current_share_count"],"methods":[{"method":m,"state":"BLOCKED","missing":list(v)} for m,v in MISSING.items()],"state":"BLOCKED_REAL_VALUATION","transport_authenticity_verified_by_code":False,"raw_rows_persisted":False,"source_rights_verified":False,"valuation_target_approved":False,"portfolio_authorized":False,"trade_authorized":False,"request_count":capture.calls}
        return {"report":body,"sha256":digest(body)}
