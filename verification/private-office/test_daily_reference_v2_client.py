"""Synthetic client transport regression; no real endpoint or account access."""
import copy
import unittest
from datetime import date,datetime,timedelta,timezone
from unittest.mock import patch
import daily_pull as d
from price_packet import pack,pack_short,LABELS
from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED

AT=datetime(2026,12,7,10,30,tzinfo=timezone.utc)
KEY="a"*64

def fixture():
    core=pack({k:{"state":"VALIDATION_BLOCKED"} for k in LABELS},AT)
    days=[date(2026,12,4)-timedelta(days=i) for i in range(100)]
    first=[x for x in days if x.weekday()<5 and x not in ANNUAL_US_CLOSED][60].isoformat()
    row={"state":"OBSERVED_SHORT_FEATURES","bars":61,"first":first,"last":"2026-12-04",
        "features":{"close":100.0,"return20":.1,"return60":.2,"volatility20":.3,"drawdown60":-.1},
        "long_blocker":"LONG_SESSION_COVERAGE"}
    return {"price_reference":core,"price_partial_reference":pack_short({"MASSIVE_SPY":row},core)}

class Reply:
    status=200
    def __init__(self,url,body,sig):self.url=url;self.body=body;self.headers={"X-QT-Response-Signature":sig}
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def geturl(self):return self.url
    def read(self,n):return self.body[:n]

class Opener:
    def __init__(self,packet,*,sign_version=2,tamper=False):
        self.packet=packet;self.sign_version=sign_version;self.tamper=tamper;self.paths=[]
    def open(self,req,timeout):
        from urllib.parse import urlsplit
        self.paths.append(urlsplit(req.full_url).path)
        h={k.lower():v for k,v in req.header_items()}
        version=2 if self.paths[-1]==d.PATH_V2 else 1
        verifier=d.Verifier(KEY,clock=lambda:int(h["x-qt-time"]))
        assert verifier.check(h["x-qt-time"],h["x-qt-nonce"],h["x-qt-signature"],version=version)=="PASS"
        body=d.canonical(self.packet)
        sig=d.mac(d.key_bytes(KEY),d.reply_message(h["x-qt-time"],h["x-qt-nonce"],body,version=self.sign_version))
        return Reply(req.full_url,body+b" " if self.tamper else body,sig)

class DailyReferenceV2ClientTests(unittest.TestCase):
    def run_fetch(self,opener,version=2):
        with patch("daily_pull.build_opener",return_value=opener),patch("daily_pull.datetime") as clock:
            clock.now.return_value=AT
            return d.fetch_ready(KEY,reader=lambda key:d.fetch(key,version=version),sleep=lambda _:self.fail("unexpected retry"))
    def test_v1_withholds_prior_krx_row_without_relabelling_or_mutation(self):
        original = fixture()
        core = original["price_reference"]
        core["rows"]["KRX_KOSPI"] = dict(state="PRIOR_KRX_CLOSE", day="2026-12-03",
                                          asset_id="KRX:005930", currency="KRW", close=100)
        snapshot = copy.deepcopy(original)
        with self.assertRaises(ValueError):
            d.validate_v1_archive(d.envelope(original), AT)
        old = d.legacy_archive_report(original)
        self.assertEqual(original, snapshot)
        self.assertNotIn("price_partial_reference", old)
        self.assertEqual(old["price_reference"]["rows"]["KRX_KOSPI"],
                         {"state": "VALIDATION_BLOCKED"})
        packet = d.validate_v1_archive(d.envelope(old), AT)
        self.assertEqual(packet["status"], "PARTIAL")
        self.assertFalse(packet["price_reference"]["finality_verified"])
        self.assertFalse(packet["decision_authorized"] or packet["order_authorized"])

    def test_v1_unrelated_invalid_row_is_not_hidden_by_krx_filter(self):
        original = fixture()
        original["price_reference"]["rows"]["KRX_KOSDAQ"] = {"state": "PRIOR_KRX_CLOSE"}
        with self.assertRaises(ValueError):
            d.validate_v1_archive(d.envelope(d.legacy_archive_report(original)), AT)

    def test_owner_attribution_v2_and_assessment(self):
        from reference_assessment import assessment
        r={"state":"REPORT_READY","asset_id":"KRX:005930","period":"2025-12-31","metric_unit":"KRW_TRILLION",
            "independent_review":"PENDING","accounting_identity_check":"PASS_WITHIN_1000_KRW",
            "valuation_authority":False,"portfolio_authority":False,"trade_authority":False,
            "filing_ref":"20260310002820","publication_date_eod":"2026-03-10T23:59:59+09:00",
            "observed_at":AT.isoformat(),"metrics":{"assets":"300.000","liabilities":"100.000","equity":"200.000","revenue":"150.000","operating_income":"30.000","net_income":"15.000"},
            "ratios":{"operating_margin_pct":"20.00","net_margin_pct":"10.00","liabilities_to_equity_pct":"50.00"}}
        o={"basis":"CFS_ANNUAL_PARENT_ATTRIBUTION_EXACT_KRW","metric_unit":"KRW","filing_ref":r["filing_ref"],"period":r["period"],"available_at":r["publication_date_eod"],
            "metrics":{k:str(v*10**12) for k,v in {"equity":200,"parent_equity":190,"noncontrolling_equity":10,"net_income":15,"parent_profit":16,"noncontrolling_profit":-1}.items()},
            "share_class_verified":False,"owner_cash_flow_verified":False,"valuation_authorized":False}
        r["owner_attribution_reference"]=o
        sc={"basis":"DART_ANNUAL_SHARE_COUNTS_AS_REPORTED","filing_ref":r["filing_ref"],"period":r["period"],"available_at":r["publication_date_eod"],
            "classes":{label:dict(zip(("cumulative_issued","cumulative_reduced","issued","treasury","outstanding"),counts)) for label,counts in (("COMMON",(110,10,100,5,95)),("PREFERRED",(30,10,20,2,18)),("TOTAL",(140,20,120,7,113)))},
            "current_share_count_verified":False,"class_rights_verified":False,"eps_denominator_verified":False,"valuation_authorized":False}
        r["share_count_reference"]=sc
        self.assertNotIn("owner_attribution_reference",d.envelope(r)["fundamental"])
        p=d.envelope_v2(r,AT)
        _,out=self.run_fetch(Opener(p))
        self.assertEqual(out["fundamental"]["owner_attribution_reference"],o)
        self.assertEqual(out["fundamental"]["share_count_reference"],sc)
        self.assertNotIn("share_count_reference",d.envelope(r)["fundamental"])
        result=assessment({**out["fundamental"],"state":"REPORT_READY"})
        facts=result["facts"]["KRX:005930"]["owner_attribution_reference"]
        self.assertEqual(facts["parent_profit_to_year_end_parent_equity_pct"],"8.42")
        self.assertIsNone(facts["fair_value"])
        shares=result["facts"]["KRX:005930"]["share_count_reference"]
        self.assertEqual(shares["common_treasury_pct_of_issued"],"5.00")
        self.assertIsNone(shares["common_eps"])
        self.assertIsNone(shares["common_book_value_per_share"])
        self.assertFalse(result["order_authorized"])
    def test_v1_nested_extensions_not_forwarded_v2_retained(self):
        r={"state":"REPORT_READY","asset_id":"KRX:005930","period":"2025-12-31","metric_unit":"KRW_TRILLION",
            "independent_review":"PENDING","accounting_identity_check":"PASS_WITHIN_1000_KRW",
            "valuation_authority":False,"portfolio_authority":False,"trade_authority":False,
            "filing_ref":"20260310002820","publication_date_eod":"2026-03-10T23:59:59+09:00",
            "observed_at":AT.isoformat(),"metrics":{"assets":"300.000","liabilities":"100.000","equity":"200.000","revenue":"150.000","operating_income":"30.000","net_income":"15.000"},
            "ratios":{"operating_margin_pct":"20.00","net_margin_pct":"10.00","liabilities_to_equity_pct":"50.00"}}
        r["cash_flow_reference"]={"basis":"CFS_ANNUAL_EXACT_CFO_PPE_ONLY","metric_unit":"KRW_TRILLION","filing_ref":r["filing_ref"],"period":r["period"],"metrics":{"operating_cash_flow":"50.000","ppe_cash_purchase":"20.000"},"full_fcf_verified":False,"owner_cash_flow_verified":False,"valuation_authorized":False}
        r["comparative_reference"]={"basis":"CFS_PRIOR_ANNUAL_COMPARATIVE_AS_REPORTED","metric_unit":"KRW_TRILLION","filing_ref":r["filing_ref"],"period":r["period"],"prior_period":"2024-12-31","available_at":r["publication_date_eod"],"metrics":{"revenue":"125.000","operating_income":"10.000","net_income":"-5.000"},"historical_pit_verified":False,"industry_cycle_verified":False,"valuation_authorized":False}
        old=d.envelope(r);new=d.envelope_v2(r,AT)
        for key in ("cash_flow_reference","comparative_reference"):
            self.assertNotIn(key,old["fundamental"])
            self.assertIn(key,new["fundamental"])
        self.assertEqual(self.run_fetch(Opener(old,sign_version=1),version=1)[1],old)
        self.assertEqual(self.run_fetch(Opener(new))[1],new)

    def test_explicit_archive_provision_does_not_modify_legacy(self):
        import os,tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"daily-reference";root.mkdir(mode=0o700)
            owner=os.geteuid()
            dest=d.archive_root(root,2)
            with self.assertRaises(FileNotFoundError):d.check_v2_archive(dest,owner=owner)
            self.assertEqual(d.provision_v2_archive(root,owner=owner),dest)
            self.assertEqual(d.provision_v2_archive(root,owner=owner),dest)
            self.assertEqual(list(root.iterdir()),[])
            dest.chmod(0o755)
            with self.assertRaises(ValueError):d.provision_v2_archive(root,owner=owner)
            self.assertEqual(dest.stat().st_mode&0o777,0o755)
            dest.rmdir();dest.symlink_to(root,target_is_directory=True)
            with self.assertRaises(ValueError):d.provision_v2_archive(root,owner=owner)

    def test_v2_signed_intake(self):
        p=d.envelope_v2(fixture(),AT);o=Opener(p)
        body,out=self.run_fetch(o)
        self.assertEqual(out,p);self.assertEqual(body,d.canonical(p));self.assertEqual(o.paths,[d.PATH_V2])
    def test_wrong_version_signature_no_fallback(self):
        o=Opener(d.envelope_v2(fixture(),AT),sign_version=1)
        with self.assertRaisesRegex(ValueError,"RESPONSE_AUTH"):self.run_fetch(o)
        self.assertEqual(o.paths,[d.PATH_V2])
    def test_tamper_no_fallback(self):
        o=Opener(d.envelope_v2(fixture(),AT),tamper=True)
        with self.assertRaisesRegex(ValueError,"RESPONSE_AUTH"):self.run_fetch(o)
        self.assertEqual(o.paths,[d.PATH_V2])
    def test_signed_invalid_partial_binding(self):
        p=d.envelope_v2(fixture(),AT)
        p=copy.deepcopy(p);p["price_partial_reference"]["captured_at"]="wrong"
        o=Opener(p)
        with self.assertRaises(ValueError):self.run_fetch(o)
        self.assertEqual(o.paths,[d.PATH_V2])
    def test_legacy_reader_rejects_v2_schema_even_if_signed_v1(self):
        o=Opener(d.envelope_v2(fixture(),AT),sign_version=1)
        with self.assertRaisesRegex(ValueError,"REPORT_SCHEMA"):self.run_fetch(o,version=1)
        self.assertEqual(o.paths,[d.PATH])
    def test_explicit_legacy_path_still_works(self):
        p=d.envelope(d.legacy_archive_report(fixture()));o=Opener(p,sign_version=1)
        _,out=self.run_fetch(o,version=1)
        self.assertEqual(out,p);self.assertNotIn("price_partial_reference",out)
        self.assertEqual(o.paths,[d.PATH])

if __name__=="__main__":unittest.main()
