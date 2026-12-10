"""Read-only, one-shot integration of the existing #119 DART provider.
No real data persistence, no external model, no valuation/trading authority.
"""
import json, os, unittest
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from quantrade.capabilities.dart_fundamental_provider import DartFundamentalObservationProvider, DartProviderConfig, DartProviderError
from quantrade.capabilities.fundamental_evidence import FundamentalQuery

KEYS={
 "assets":"TOTAL_ASSETS:BS:CURRENT_PERIOD",
 "liabilities":"TOTAL_LIABILITIES:BS:CURRENT_PERIOD",
 "equity":"TOTAL_EQUITY:BS:CURRENT_PERIOD",
 "revenue":"REVENUE:IS:CURRENT_PERIOD",
 "operating_income":"OPERATING_INCOME:IS:CURRENT_PERIOD",
 "net_income":"NET_INCOME:IS:CURRENT_PERIOD",
}
# Exact standardized DART account IDs; no fuzzy label or absolute-value fallback.
# Optional rows from the same annual consolidated filing, no additional requests.
CASH_KEYS={
 "operating_cash_flow":"DART_ACCOUNT:ifrs-full_CashFlowsFromUsedInOperatingActivities:CF:CURRENT_PERIOD",
 "ppe_cash_purchase":"DART_ACCOUNT:ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities:CF:CURRENT_PERIOD",
}
def cash_flow_reference(rows,receipt,published):
    selected={}
    for name,key in CASH_KEYS.items():
        matches=[r for r in rows if r["metric_key"]==key]
        if len(matches)!=1:return None
        r=matches[0]
        if (r["asset_id"],r["currency"],r["fiscal_period_end"],r["source_document_id"],r["published_at"])!=("KRX:005930","KRW","2025-12-31",receipt,published):return None
        try:v=Decimal(str(r["value"]))
        except Exception:return None
        if not v.is_finite() or abs(v)>Decimal("1e24"):return None
        selected[name]=v
    # IFRS purchase element is a positive cash outflow amount. Unknown sign
    # conventions are blocked rather than silently corrected.
    if selected["ppe_cash_purchase"]<0:return None
    return {"basis":"CFS_ANNUAL_EXACT_CFO_PPE_ONLY","metric_unit":"KRW_TRILLION",
        "filing_ref":receipt,"period":"2025-12-31",
        "metrics":{k:str((v/Decimal(10**12)).quantize(Decimal("0.001"))) for k,v in selected.items()},
        "full_fcf_verified":False,"owner_cash_flow_verified":False,"valuation_authorized":False}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class Transport:
    def __init__(self):
        self.calls=0
        self.cache={}
        self.cache_only=False
        self.opener=build_opener(ProxyHandler({}),NoRedirect())
    def get_json(self,endpoint,params):
        if endpoint not in ("list.json","fnlttSinglAcntAll.json"):raise ValueError("REQUEST_LIMIT")
        # Cache only public response data in process memory; omit key from cache identity.
        cache_key=(endpoint,tuple(sorted((k,str(v)) for k,v in params.items() if k!="crtfc_key")))
        if cache_key in self.cache:
            import copy
            return copy.deepcopy(self.cache[cache_key])
        if self.cache_only or self.calls>=6:raise ValueError("REQUEST_LIMIT")
        self.calls+=1
        url="https://opendart.fss.or.kr/api/"+endpoint+"?"+urlencode(params)
        with self.opener.open(Request(url,headers={"Accept":"application/json"}),timeout=15) as res:
            if res.status!=200:raise ValueError("HTTP_STATUS")
            b=res.read(4*1024*1024+1)
        if len(b)>4*1024*1024:raise ValueError("BODY_LIMIT")
        data=json.loads(b)
        if not isinstance(data,dict):raise ValueError("INVALID_ROOT")
        self.cache[cache_key]=data
        import copy
        return copy.deepcopy(data)
    def get_bytes(self,*args):
        raise ValueError("ARCHIVE_NOT_ALLOWED")

def query_report(provider,transport,now):
    base=dict(asset_id="KRX:005930",as_of=now.isoformat(),
        fiscal_period_end_from="2025-12-31",fiscal_period_end_to="2025-12-31")
    try:
        result=provider.query(FundamentalQuery(**base,metric_keys=tuple(KEYS.values())+tuple(CASH_KEYS.values())))
    except DartProviderError:
        # A malformed/ambiguous optional metric must not erase the existing
        # six-metric report. Fallback is cache-only; never add a provider call.
        transport.cache_only=True
        result=provider.query(FundamentalQuery(**base,metric_keys=tuple(KEYS.values())))
    return analyze(result.observations)

def analyze(rows):
    found={}
    for name,key in KEYS.items():
        matches=[r for r in rows if r["metric_key"]==key]
        if len(matches)!=1:
            return {"state":"BLOCKED_METRIC","metric":name,"matches":len(matches)}
        row=matches[0]
        if row["asset_id"]!="KRX:005930" or row["currency"]!="KRW" or row["fiscal_period_end"]!="2025-12-31":
            return {"state":"BLOCKED_IDENTITY"}
        found[name]=row
    receipts={r["source_document_id"] for r in found.values()}
    if len(receipts)!=1:return {"state":"BLOCKED_RECEIPT_MISMATCH"}
    receipt=next(iter(receipts))
    if not isinstance(receipt,str) or len(receipt)!=14 or not receipt.isascii() or not receipt.isdigit():
        return {"state":"BLOCKED_RECEIPT"}
    with localcontext() as ctx:
        ctx.prec=40
        a={k:Decimal(str(r["value"])) for k,r in found.items()}
        if not all(v.is_finite() for v in a.values()) or min(a["assets"],a["equity"],a["revenue"])<=0 or a["liabilities"]<0:
            return {"state":"BLOCKED_VALUE"}
        # Float conversion in existing provider means tolerance is explicitly bounded.
        gap=abs(a["assets"]-a["liabilities"]-a["equity"])
        if gap>Decimal("1000"):return {"state":"BLOCKED_ACCOUNTING_IDENTITY"}
        ratios={"operating_margin_pct":a["operating_income"]/a["revenue"]*100,
                "net_margin_pct":a["net_income"]/a["revenue"]*100,
                "liabilities_to_equity_pct":a["liabilities"]/a["equity"]*100}
        result={"state":"REPORT_READY","asset_id":"KRX:005930","period":"2025-12-31",
                "filing_ref":receipt,"publication_date_eod":found["assets"]["published_at"],
                "metrics":{k:str((v/Decimal(10**12)).quantize(Decimal("0.001"))) for k,v in a.items()},
                "metric_unit":"KRW_TRILLION","ratios":{k:str(v.quantize(Decimal("0.01"))) for k,v in ratios.items()},
                "accounting_identity_check":"PASS_WITHIN_1000_KRW","independent_review":"PENDING",
                "valuation_authority":False,"portfolio_authority":False,"trade_authority":False}
        cash=cash_flow_reference(rows,receipt,result["publication_date_eod"])
        if cash is not None:result["cash_flow_reference"]=cash
        return result

class Tests(unittest.TestCase):
    def fixture(self):
        vals=[300,100,200,150,30,15]
        return [dict(metric_key=k,value=v*10**12,asset_id="KRX:005930",currency="KRW",fiscal_period_end="2025-12-31",source_document_id="20260301000001",published_at="2026-03-01T23:59:59+09:00") for k,v in zip(KEYS.values(),vals)]
    def test_report(self):
        r=analyze(self.fixture())
        self.assertEqual(r["ratios"]["operating_margin_pct"],"20.00")
        self.assertEqual(r["ratios"]["liabilities_to_equity_pct"],"50.00")
        self.assertFalse(r["trade_authority"])
    def test_optional_cash_flow(self):
        rows=self.fixture()
        for key,value in zip(CASH_KEYS.values(),(50,20)):
            rows.append({**rows[0],"metric_key":key,"value":value*10**12})
        cash=analyze(rows)["cash_flow_reference"]
        self.assertEqual(cash["metrics"],{"operating_cash_flow":"50.000","ppe_cash_purchase":"20.000"})
        self.assertFalse(cash["full_fcf_verified"])
        rows[-1]["value"]=-20*10**12
        self.assertNotIn("cash_flow_reference",analyze(rows))
        self.assertEqual(analyze(rows)["state"],"REPORT_READY")
    def test_optional_query_fallback_cache_only(self):
        from types import SimpleNamespace
        rows=self.fixture()
        class P:
            def query(self,request):
                if len(request.metric_keys)>6:raise DartProviderError("ambiguous optional row")
                self.assert_cache()
                return SimpleNamespace(observations=rows)
        t=Transport();p=P();p.assert_cache=lambda:self.assertTrue(t.cache_only)
        self.assertEqual(query_report(p,t,datetime.now(timezone.utc))["state"],"REPORT_READY")
        self.assertEqual(t.calls,0)
    def test_missing(self):self.assertEqual(analyze(self.fixture()[:-1])["state"],"BLOCKED_METRIC")
    def test_duplicate(self):
        r=self.fixture()
        self.assertEqual(analyze(r+[r[0]])["state"],"BLOCKED_METRIC")
    def test_balance(self):
        r=self.fixture();r[0]["value"]+=10000
        self.assertEqual(analyze(r)["state"],"BLOCKED_ACCOUNTING_IDENTITY")
    def test_receipt(self):
        r=self.fixture();r[0]["source_document_id"]="20260302000001"
        self.assertEqual(analyze(r)["state"],"BLOCKED_RECEIPT_MISMATCH")
    def test_scope(self):
        r=self.fixture();r[0]["currency"]="USD"
        self.assertEqual(analyze(r)["state"],"BLOCKED_IDENTITY")

def main():
    print("FUNDAMENTAL_CASE start fixed annual report",flush=True)
    key=os.getenv("DART_API_KEY")
    if not key:
        print("CASE_BLOCKED MISSING_KEY",flush=True);return
    transport=Transport()
    # One common clock for query and provider. Existing provider checks receipt/date.
    now=datetime.now(timezone.utc)
    try:
        p=DartFundamentalObservationProvider(api_key=key,transport=transport,
            config=DartProviderConfig(statement_scope="CFS",allow_ofs_fallback=False,max_list_pages=4,report_codes=("11011",)),
            now=lambda:now,corp_code_overrides={"005930":"00126380"})
        report=query_report(p,transport,now)
        # No raw response, URLs containing secrets, or exception text. Compact public filing facts only.
        print("CASE_REPORT "+json.dumps(report,sort_keys=True),flush=True)
    except Exception as e:
        print("CASE_BLOCKED "+type(e).__name__,flush=True)
    print("FINISHED requests "+str(transport.calls),flush=True)
if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--test"]:unittest.main(argv=[sys.argv[0]])
    elif not sys.argv[1:]:main()
    else:raise SystemExit(2)
