import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from sec_edgar import contact, Transport, Blocked, submissions, locked, collect
from reference_store import open_private, observed_snapshot
from quantrade.capabilities.sec_valuation_inputs import build_handoff, MAP

CIK="0000000001"
ACC="0000000001-26-000001"
F={"form":"10-K","filed":"2026-03-01","period":"2025-12-31",
   "accepted":"2026-03-01T15:00:00+00:00","doc":"a.htm"}
CAPTURE="2026-03-02T00:00:00+00:00"

class SecTests(unittest.TestCase):
    def test_missing_and_injection(self):
        for v in ("", "x@y.com\nInjected: 1", "abc"):
            with patch.dict(os.environ, {"QT_SEC_CONTACT_EMAIL":v}):
                with self.assertRaises(Blocked): Transport()

    def test_no_redirect_no_retry_and_spacing(self):
        with patch.dict(os.environ, {"QT_SEC_CONTACT_EMAIL":"fixture@example.invalid"}):
            t=Transport()
            t.opener=MagicMock()
            response=t.opener.open.return_value.__enter__.return_value
            response.status=200
            response.read.return_value=b"{}"
            url="https://data.sec.gov/submissions/CIK"+CIK+".json"
            with patch("sec_edgar.time.sleep") as sleep:
                for _ in range(3): self.assertEqual(t.get(url), b"{}")
                with self.assertRaises(Blocked): t.get(url)
                self.assertEqual([c.args for c in sleep.call_args_list], [(0.55,)]*3)
            self.assertEqual(t.opener.open.call_count,3)
            self.assertIn("fixture@example.invalid",t.opener.open.call_args.args[0].get_header("User-agent"))
            with self.assertRaises(Blocked): Transport().get("https://example.invalid/")

    def test_http_failure_sanitized(self):
        with patch.dict(os.environ, {"QT_SEC_CONTACT_EMAIL":"fixture@example.invalid"}):
            t=Transport()
            t.opener=MagicMock()
            t.opener.open.side_effect=OSError("fixture@example.invalid")
            with patch("sec_edgar.time.sleep"):
                with self.assertRaisesRegex(Blocked,"^SEC_HTTP_STOP$") as cm:
                    t.get("https://data.sec.gov/submissions/CIK"+CIK+".json")
            self.assertTrue(cm.exception.__suppress_context__)
            self.assertEqual(t.calls,1)

    def test_lock_exclusive(self):
        with tempfile.TemporaryDirectory() as d:
            fd=locked(Path(d))
            try:
                with self.assertRaises(BlockingIOError): locked(Path(d))
            finally: os.close(fd)

    def test_submissions(self):
        recent=dict(accessionNumber=[ACC],form=["10-K"],filingDate=[F["filed"]],
                    reportDate=[F["period"]],acceptanceDateTime=[F["accepted"]],primaryDocument=["a.htm"])
        data={"cik":1,"filings":{"recent":recent}}
        self.assertEqual(submissions(data,CIK)[ACC],F)
        recent["primaryDocument"]=["../a.htm"]
        with self.assertRaises(Blocked):submissions(data,CIK)

    def rows(self):
        return [(json.dumps([k,"" if i<3 else "2025-01-01",ACC,"10-K"]),
                 F["period"],str(v),"USD",F["filed"])
                for i,(k,v) in enumerate(zip(MAP,[300,100,200,150,20,30]))]

    def test_handoff(self):
        r=build_handoff(CIK,ACC,F,self.rows(),CAPTURE,"a"*64,"b"*64)
        self.assertEqual(len(r["observations"]),6)
        self.assertTrue(r["simple_balance_identity_pass"])
        self.assertFalse(r["pit_verified"])
        self.assertFalse(r["valuation_authorized"])
        self.assertEqual(r["state"],"BLOCKED_LIVE_VALUATION")
        self.assertEqual(len(r["method_applicability"]),4)
        self.assertTrue(all(g["status"]=="NOT_APPLICABLE" for g in r["method_applicability"]))

    def test_wrong_filing_and_ambiguity(self):
        rows=self.rows()
        bad=list(rows[0]);bad[-1]="2026-02-28"
        for data in ([tuple(bad)]+rows[1:], rows+[rows[0]]):
            with self.assertRaises(ValueError):
                build_handoff(CIK,ACC,F,data,CAPTURE,"a"*64,"b"*64)

    def test_missing_never_zero(self):
        r=build_handoff(CIK,ACC,F,self.rows()[:-1],CAPTURE,"a"*64,"b"*64)
        self.assertEqual(r["missing_facts"],["NetCashProvidedByUsedInOperatingActivities"])
        self.assertFalse(r["trade_authorized"])

    def test_full_vault_capture_fixture(self):
        recent=dict(accessionNumber=[ACC],form=["10-K"],filingDate=[F["filed"]],
                    reportDate=[F["period"]],acceptanceDateTime=[F["accepted"]],primaryDocument=["a.htm"])
        su=json.dumps({"cik":1,"filings":{"recent":recent}}).encode()
        tags={}
        for identity,end,value,unit,filed in self.rows():
            tag,start,acc,form=json.loads(identity)
            row=dict(end=end,val=int(value),accn=acc,form=form,filed=filed)
            if start:row["start"]=start
            tags[tag]={"units":{"USD":[row]}}
        cf=json.dumps({"cik":1,"facts":{"us-gaap":tags}}).encode()
        doc=b"<html><body>synthetic test only</body></html>"
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.dict(os.environ, {"QT_SEC_CONTACT_EMAIL":"fixture@example.invalid"}), \
                 patch("sec_edgar.ROOT",root), patch("sec_edgar.Transport") as factory:
                t=factory.return_value
                t.get.side_effect=[su,cf,doc]
                t.calls=3
                digest=collect(CIK,ACC,"fixture-only")
            manifest=json.loads((root/(digest+".json")).read_bytes())
            self.assertEqual(manifest["state"],"BLOCKED_LIVE_VALUATION")
            self.assertEqual(len(manifest["observations"]),6)
            self.assertEqual((root/(manifest["filing_sha256"]+".filing")).read_bytes(),doc)
            db=open_private(root/"reference.sqlite")
            try:
                self.assertEqual(observed_snapshot(db,"SEC",CIK,manifest["as_of"])["digest"],manifest["companyfacts_sha256"])
                self.assertEqual(observed_snapshot(db,"SEC_SUBMISSIONS",CIK,manifest["as_of"])["digest"],manifest["submissions_sha256"])
            finally:db.close()

    def test_missing_contact_never_opens_transport(self):
        with patch.dict(os.environ, {"QT_SEC_CONTACT_EMAIL":""}), patch("sec_edgar.Transport") as t:
            with self.assertRaises(Blocked):collect(CIK,ACC,"fixture-only")
            t.assert_not_called()

    def test_approval_is_consumed_even_on_failure(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.dict(os.environ, {"QT_SEC_CONTACT_EMAIL":"fixture@example.invalid"}), \
                 patch("sec_edgar.ROOT",Path(d)), patch("sec_edgar.Transport") as factory:
                factory.return_value.get.side_effect=Blocked("SEC_HTTP_STOP")
                with self.assertRaisesRegex(Blocked,"SEC_HTTP_STOP"):
                    collect(CIK,ACC,"fixture-once")
                with self.assertRaisesRegex(Blocked,"SEC_APPROVAL_ALREADY_ATTEMPTED"):
                    collect(CIK,ACC,"fixture-once")
                self.assertEqual(factory.call_count,1)
                self.assertEqual(factory.return_value.get.call_count,1)
