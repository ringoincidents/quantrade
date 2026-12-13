"""Read-only, one-shot integration of the existing #119 DART provider.
No real data persistence, no external model, no valuation/trading authority.
"""
import json, os, unittest, re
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
        if endpoint not in ("list.json","fnlttSinglAcntAll.json", "stockTotqySttus.json"):raise ValueError("REQUEST_LIMIT")
        if endpoint=="stockTotqySttus.json" and (os.getenv("QT_DART_SHARE_REFERENCE_ENABLED")!="1" or {k:v for k,v in params.items() if k!="crtfc_key"}!={"corp_code":"00126380","bsns_year":"2025","reprt_code":"11011"}):raise ValueError("SHARE_SCOPE")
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

def comparative_reference(transport,report):
    """Prior-year comparative AS REPORTED in current annual filing.
    Never treat restatable comparative figures as historical PIT observations.
    No extra calls; use only the already accepted consolidated response.
    """
    if report.get("state")!="REPORT_READY":return None
    params=tuple(sorted({"corp_code":"00126380","bsns_year":"2025","reprt_code":"11011","fs_div":"CFS"}.items()))
    payload=transport.cache.get(("fnlttSinglAcntAll.json",params),{})
    rows=payload.get("list")
    if payload.get("status")!="000" or not isinstance(rows,list):return None
    keys={"revenue":"ifrs-full_Revenue","operating_income":"dart_OperatingIncomeLoss","net_income":"ifrs-full_ProfitLoss"}
    out={}
    fiscal_ordinals=None
    inventory=None
    def amount(raw):
        if not isinstance(raw,str):raise ValueError("COMPARATIVE_AMOUNT")
        text=raw.strip()
        if not re.fullmatch(r"-?(?:[0-9]{1,24}|[0-9]{1,3}(?:,[0-9]{3}){1,7})(?:\.[0-9]{1,6})?",text):raise ValueError("COMPARATIVE_AMOUNT")
        return Decimal(text.replace(",",""))
    try:
        with localcontext() as ctx:
            ctx.prec=50
            for name,account in keys.items():
                matched=[r for r in rows if isinstance(r,dict) and r.get("account_id")==account and r.get("sj_div")=="IS" and str(r.get("account_detail","")).strip() in ("","-")]
                if len(matched)!=1:return None
                r=matched[0]
                if r.get("rcept_no")!=report["filing_ref"] or r.get("currency")!="KRW":return None
                if "bsns_year" in r and str(r["bsns_year"])!="2025":return None
                if "reprt_code" in r and str(r["reprt_code"])!="11011":return None
                if "fs_div" in r and r["fs_div"]!="CFS":return None
                # Annual comparative ordinal/label is provider metadata, not a publication date.
                current_label=r.get("thstrm_nm");prior_label=r.get("frmtrm_nm")
                if not all(isinstance(x,str) and 0<len(x.strip())<=80 for x in (current_label,prior_label)) or current_label==prior_label:return None
                # Require consecutive explicit fiscal ordinals, not arbitrary text.
                a=re.fullmatch(r"제\s*(\d{1,4})\s*기",current_label.strip())
                b=re.fullmatch(r"제\s*(\d{1,4})\s*기",prior_label.strip())
                if not a or not b or int(a[1])!=int(b[1])+1:return None
                ordinals=(int(a[1]),int(b[1]))
                if fiscal_ordinals is not None and ordinals!=fiscal_ordinals:return None
                fiscal_ordinals=ordinals
                current=amount(r.get("thstrm_amount"));prior=amount(r.get("frmtrm_amount"))
                unit=Decimal(10**12)
                if abs(current/unit-Decimal(report["metrics"][name]))>Decimal(".0005"):return None
                out[name]=str((prior/unit).quantize(Decimal(".001")))
            if Decimal(out["revenue"])<=0:return None
            # Optional exact consolidated inventory row from the same accepted filing.
            # Missing/ambiguous inventory must not erase the existing earnings comparison.
            try:
                inv=[r for r in rows if isinstance(r,dict) and r.get("account_id")=="ifrs-full_Inventories" and r.get("sj_div")=="BS" and str(r.get("account_detail","")).strip() in ("","-")]
                if len(inv)==1:
                    r=inv[0]
                    a=re.fullmatch(r"제\s*(\d{1,4})\s*기(?:말)?",str(r.get("thstrm_nm","")).strip())
                    b=re.fullmatch(r"제\s*(\d{1,4})\s*기(?:말)?",str(r.get("frmtrm_nm","")).strip())
                    identity=(r.get("rcept_no")==report["filing_ref"] and r.get("currency")=="KRW" and str(r.get("bsns_year","2025"))=="2025" and str(r.get("reprt_code","11011"))=="11011" and r.get("fs_div","CFS")=="CFS")
                    if identity and a and b and (int(a[1]),int(b[1]))==fiscal_ordinals:
                        current=amount(r.get("thstrm_amount"))/unit;prior=amount(r.get("frmtrm_amount"))/unit
                        if 0<=current<=Decimal(report["metrics"]["assets"])+Decimal(".0005") and prior>=0:
                            inventory={"current_year_end":str(current.quantize(Decimal(".001"))),"prior_year_end":str(prior.quantize(Decimal(".001")))}
            except (ValueError,ArithmeticError,KeyError,TypeError):pass
    except (ValueError,ArithmeticError,KeyError,TypeError):return None
    result={"basis":"CFS_PRIOR_ANNUAL_COMPARATIVE_AS_REPORTED","metric_unit":"KRW_TRILLION",
        "filing_ref":report["filing_ref"],"period":report["period"],"prior_period":"2024-12-31",
        "available_at":report["publication_date_eod"],"metrics":out,"historical_pit_verified":False,
        "industry_cycle_verified":False,"valuation_authorized":False}
    if inventory is not None:result["inventory_metrics"]=inventory
    return result

def owner_attribution_reference(transport,report):
    """Same cached annual filing: exact parent/noncontrolling reconciliation.
    No share denominator, class rights, owner cash flow or forecast inferred.
    """
    if report.get("state")!="REPORT_READY":return None
    params=tuple(sorted({"corp_code":"00126380","bsns_year":"2025","reprt_code":"11011","fs_div":"CFS"}.items()))
    payload=transport.cache.get(("fnlttSinglAcntAll.json",params),{})
    rows=payload.get("list")
    if payload.get("status")!="000" or not isinstance(rows,list):return None
    fields={
        "equity":("BS","ifrs-full_Equity"),
        "parent_equity":("BS","ifrs-full_EquityAttributableToOwnersOfParent"),
        "noncontrolling_equity":("BS","ifrs-full_NoncontrollingInterests"),
        "net_income":("IS","ifrs-full_ProfitLoss"),
        "parent_profit":("IS","ifrs-full_ProfitLossAttributableToOwnersOfParent"),
        "noncontrolling_profit":("IS","ifrs-full_ProfitLossAttributableToNoncontrollingInterests"),
    }
    try:
        with localcontext() as ctx:
            ctx.prec=50
            amounts={};ordinal=None
            for name,(statement,account) in fields.items():
                matches=[r for r in rows if isinstance(r,dict) and r.get("account_id")==account and r.get("sj_div")==statement and str(r.get("account_detail","")).strip() in ("","-")]
                if len(matches)!=1:return None
                r=matches[0]
                if r.get("rcept_no")!=report["filing_ref"] or r.get("currency")!="KRW" or str(r.get("bsns_year","2025"))!="2025" or str(r.get("reprt_code","11011"))!="11011" or r.get("fs_div","CFS")!="CFS":return None
                label=re.fullmatch(r"제\s*(\d{1,4})\s*기"+(r"(?:말)?" if statement=="BS" else ""),str(r.get("thstrm_nm","")).strip())
                if not label or (ordinal is not None and int(label[1])!=ordinal):return None
                ordinal=int(label[1])
                raw=r.get("thstrm_amount")
                if not isinstance(raw,str) or not re.fullmatch(r"-?(?:[0-9]{1,24}|[0-9]{1,3}(?:,[0-9]{3}){1,7})",raw.strip()):return None
                amounts[name]=Decimal(raw.strip().replace(",",""))
            if amounts["parent_equity"]<=0:return None
            for total,parent,minority in (("equity","parent_equity","noncontrolling_equity"),("net_income","parent_profit","noncontrolling_profit")):
                if amounts[total]!=amounts[parent]+amounts[minority]:return None
                if abs(amounts[total]/Decimal(10**12)-Decimal(report["metrics"][total]))>Decimal(".0005"):return None
            return {"basis":"CFS_ANNUAL_PARENT_ATTRIBUTION_EXACT_KRW","metric_unit":"KRW",
                "filing_ref":report["filing_ref"],"period":report["period"],"available_at":report["publication_date_eod"],
                "metrics":{k:str(v) for k,v in amounts.items()},"share_class_verified":False,
                "owner_cash_flow_verified":False,"valuation_authorized":False}
    except (ValueError,ArithmeticError,KeyError,TypeError):return None

SHARE_ENDPOINT="stockTotqySttus.json"
SHARE_PARAMS={"corp_code":"00126380","bsns_year":"2025","reprt_code":"11011"}

def share_count_reference(payload,report):
    """Exact filing-date share counts, not weighted-average EPS denominators."""
    if report.get("state")!="REPORT_READY" or report.get("asset_id")!="KRX:005930":return None
    if not isinstance(payload,dict) or payload.get("status")!="000":return None
    rows=payload.get("list")
    if not isinstance(rows,list) or len(rows)!=3:return None
    labels={"보통주":"COMMON","우선주":"PREFERRED","합계":"TOTAL"}
    fields={"cumulative_issued":"now_to_isu_stock_totqy","cumulative_reduced":"now_to_dcrs_stock_totqy",
        "issued":"istc_totqy","treasury":"tesstk_co","outstanding":"distb_stock_co"}
    try:
        result={}
        for row in rows:
            if row["corp_code"]!="00126380" or row["corp_cls"]!="Y" or row["rcept_no"]!=report["filing_ref"] or row["stlm_dt"]!=report["period"]:return None
            label=labels[row["se"].strip()]
            if label in result:return None
            counts={}
            for name,key in fields.items():
                raw=row[key]
                # Hyphens/blanks are ambiguous, not silently zero.
                if not isinstance(raw,str) or not re.fullmatch(r"(?:[0-9]{1,18}|[0-9]{1,3}(?:,[0-9]{3}){1,5})",raw.strip()):return None
                counts[name]=int(raw.replace(",",""))
            if counts["cumulative_issued"]-counts["cumulative_reduced"]!=counts["issued"] or counts["issued"]-counts["treasury"]!=counts["outstanding"]:return None
            result[label]=counts
        if set(result)!={"COMMON","PREFERRED","TOTAL"} or min(result[k]["outstanding"] for k in ("COMMON","PREFERRED"))<=0:return None
        if any(result["TOTAL"][k]!=result["COMMON"][k]+result["PREFERRED"][k] for k in fields):return None
        return {"basis":"DART_ANNUAL_SHARE_COUNTS_AS_REPORTED","filing_ref":report["filing_ref"],
            "period":report["period"],"available_at":report["publication_date_eod"],"classes":result,
            "current_share_count_verified":False,"class_rights_verified":False,"eps_denominator_verified":False,
            "valuation_authorized":False}
    except (KeyError,TypeError,ValueError,AttributeError):return None

def collect_share_count_reference(transport,report,key):
    """Explicit opt-in, at most one extra attempt within existing six-call cap."""
    if os.getenv("QT_DART_SHARE_REFERENCE_ENABLED")!="1" or report.get("state")!="REPORT_READY" or not key:return None
    if transport.cache_only or transport.calls>=6:return None
    try:
        return share_count_reference(transport.get_json(SHARE_ENDPOINT,{**SHARE_PARAMS,"crtfc_key":key}),report)
    except (OSError,ValueError,TypeError):return None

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
    report=analyze(result.observations)
    comparative=comparative_reference(transport,report)
    if comparative is not None:report['comparative_reference']=comparative
    attribution=owner_attribution_reference(transport,report)
    if attribution is not None:report['owner_attribution_reference']=attribution
    return report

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
    def test_share_count_reference_and_bounded_opt_in(self):
        from unittest.mock import patch,Mock
        from copy import deepcopy
        r=analyze(self.fixture())
        rows=[]
        for label,counts in (("보통주",(110,10,100,5,95)),("우선주",(30,10,20,2,18)),("합계",(140,20,120,7,113))):
            rows.append({"corp_code":"00126380","corp_cls":"Y","rcept_no":r["filing_ref"],"stlm_dt":r["period"],"se":label,
                **dict(zip(("now_to_isu_stock_totqy","now_to_dcrs_stock_totqy","istc_totqy","tesstk_co","distb_stock_co"),map(str,counts)))})
        payload={"status":"000","list":rows}
        result=share_count_reference(payload,r)
        self.assertEqual(result["classes"]["COMMON"]["outstanding"],95)
        self.assertEqual(result["classes"]["PREFERRED"]["outstanding"],18)
        self.assertFalse(result["eps_denominator_verified"])
        for field,value in (("rcept_no","20260301000002"),("stlm_dt","2024-12-31"),("se","다른종류"),("tesstk_co","-"),("distb_stock_co","96")):
            bad=deepcopy(payload);bad["list"][0][field]=value
            self.assertIsNone(share_count_reference(bad,r))
        bad=deepcopy(payload);bad["list"][2]["distb_stock_co"]="114"
        self.assertIsNone(share_count_reference(bad,r))
        t=Transport();t.get_json=Mock(return_value=payload)
        with patch.dict(os.environ,{"QT_DART_SHARE_REFERENCE_ENABLED":"0"}):
            self.assertIsNone(collect_share_count_reference(t,r,"fixture"))
        t.get_json.assert_not_called()
        with patch.dict(os.environ,{"QT_DART_SHARE_REFERENCE_ENABLED":"1"}):
            t.calls=6
            self.assertIsNone(collect_share_count_reference(t,r,"fixture"))
            t.get_json.assert_not_called()
            t.calls=5
            self.assertEqual(collect_share_count_reference(t,r,"fixture"),result)
            t.get_json.assert_called_once_with(SHARE_ENDPOINT,{**SHARE_PARAMS,"crtfc_key":"fixture"})
    def test_parent_attribution_exact_cached_totals(self):
        r=analyze(self.fixture());t=Transport()
        keys=tuple(sorted({"corp_code":"00126380","bsns_year":"2025","reprt_code":"11011","fs_div":"CFS"}.items()))
        data=[("BS","Equity",200),("BS","EquityAttributableToOwnersOfParent",190),
            ("BS","NoncontrollingInterests",10),("IS","ProfitLoss",15),
            ("IS","ProfitLossAttributableToOwnersOfParent",16),("IS","ProfitLossAttributableToNoncontrollingInterests",-1)]
        rows=[dict(account_id="ifrs-full_"+key,sj_div=kind,account_detail="-",rcept_no=r["filing_ref"],currency="KRW",
            thstrm_nm="제 57 기말" if kind=="BS" else "제 57 기",thstrm_amount=str(value*10**12))
            for kind,key,value in data]
        t.cache[("fnlttSinglAcntAll.json",keys)]={"status":"000","list":rows}
        o=owner_attribution_reference(t,r)
        self.assertEqual(o["metrics"]["parent_profit"],"16000000000000")
        self.assertFalse(o["owner_cash_flow_verified"])
        self.assertEqual(t.calls,0)
        rows[-1]["thstrm_amount"]="0"
        self.assertIsNone(owner_attribution_reference(t,r))
        rows[-1]["thstrm_amount"]="-1000000000000"
        rows[-1]["rcept_no"]="20260301000002"
        self.assertIsNone(owner_attribution_reference(t,r))
        rows[-1]["rcept_no"]=r["filing_ref"];rows.append(dict(rows[1]))
        self.assertIsNone(owner_attribution_reference(t,r))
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
    def test_same_filing_comparative_not_historical_pit(self):
        report=analyze(self.fixture())
        transport=Transport()
        keys=tuple(sorted({"corp_code":"00126380","bsns_year":"2025","reprt_code":"11011","fs_div":"CFS"}.items()))
        rows=[dict(account_id=k,sj_div="IS",account_detail="-",rcept_no=report["filing_ref"],currency="KRW",
            thstrm_nm="제 57 기",frmtrm_nm="제 56 기",thstrm_amount=str(c*10**12),frmtrm_amount=str(p*10**12))
            for k,c,p in zip(("ifrs-full_Revenue","dart_OperatingIncomeLoss","ifrs-full_ProfitLoss"),(150,30,15),(125,10,-5))]
        transport.cache[("fnlttSinglAcntAll.json",keys)]={"status":"000","list":rows}
        x=comparative_reference(transport,report)
        self.assertEqual(x["metrics"]["net_income"],"-5.000")
        self.assertEqual(x["available_at"],report["publication_date_eod"])
        self.assertFalse(x["historical_pit_verified"])
        self.assertEqual(transport.calls,0)
        rows[0]["frmtrm_nm"]="제 54 기"
        self.assertIsNone(comparative_reference(transport,report))
        rows[0]["frmtrm_nm"]="제 56 기";rows[0]["thstrm_amount"]="1"
        self.assertIsNone(comparative_reference(transport,report))
    def test_inventory_comparative_exact_receipt_and_optional(self):
        report=analyze(self.fixture());t=Transport()
        keys=tuple(sorted({"corp_code":"00126380","bsns_year":"2025","reprt_code":"11011","fs_div":"CFS"}.items()))
        rows=[dict(account_id=k,sj_div="IS",account_detail="-",rcept_no=report["filing_ref"],currency="KRW",
            thstrm_nm="제 57 기",frmtrm_nm="제 56 기",thstrm_amount=str(c*10**12),frmtrm_amount=str(p*10**12))
            for k,c,p in zip(("ifrs-full_Revenue","dart_OperatingIncomeLoss","ifrs-full_ProfitLoss"),(150,30,15),(125,10,-5))]
        inv={**rows[0],"account_id":"ifrs-full_Inventories","sj_div":"BS","thstrm_nm":"제 57 기말","frmtrm_nm":"제 56 기말","thstrm_amount":"20000000000000","frmtrm_amount":"25000000000000"}
        rows.append(inv)
        t.cache[("fnlttSinglAcntAll.json",keys)]={"status":"000","list":rows}
        self.assertEqual(comparative_reference(t,report)["inventory_metrics"],{"current_year_end":"20.000","prior_year_end":"25.000"})
        self.assertEqual(t.calls,0)
        inv["rcept_no"]="20260301000002"
        self.assertNotIn("inventory_metrics",comparative_reference(t,report))
        inv["rcept_no"]=report["filing_ref"];inv["thstrm_amount"]="301000000000000"
        self.assertNotIn("inventory_metrics",comparative_reference(t,report))
        inv["thstrm_amount"]="20000000000000";rows.append(dict(inv))
        self.assertNotIn("inventory_metrics",comparative_reference(t,report))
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
        shares=collect_share_count_reference(transport,report,key)
        if shares is not None:report["share_count_reference"]=shares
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
