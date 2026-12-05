import tempfile,unittest,json
from pathlib import Path
from datetime import datetime,timezone
import official_reference as o
import official_archive as a
RAW=b"<h2>Historical Rates for the South Korean Won</h2><p>(Rates in South Korean won per U.S. dollar)</p><p>Release Date: Monday, November 23, 2026</p><table><tr><td>20-NOV-26</td><td>1400.00</td></tr><tr><td>19-NOV-26</td><td>ND</td></tr></table>"
NOW=datetime(2026,11,29,tzinfo=timezone.utc)
class Official(unittest.TestCase):
    def test_fx_archive(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"ref.sqlite"
            self.assertEqual(a.capture(p,"FED_H10","KRW_USD",loader=lambda *_:RAW,now=NOW)["state"],"CAPTURED")
            self.assertEqual(a.capture(p,"FED_H10","KRW_USD",loader=lambda *_:RAW,now=NOW)["state"],"UNCHANGED")
            v=a.read(p,"FED_H10","KRW_USD",NOW)
            self.assertEqual(v["latest_value"],"1400.00")
            self.assertFalse(v["decision_authorized"])
    def test_sec_identity_and_contact(self):
        raw={"cik":320193,"facts":{"us-gaap":{"Assets":{"units":{"USD":[{"end":"2025-09-27","val":100,"accn":"0000320193-25-000001","filed":"2025-10-30","form":"10-K"}]}}}}}
        self.assertEqual(o.sec(raw,"0000320193")[0][2],"100")
        with self.assertRaises(ValueError):o.sec(raw,"0000000001")
        with self.assertRaises(ValueError):a.contract("SEC","0000320193")
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"sec.sqlite"
            # Fixture contact not used for HTTP.
            a.capture(p,"SEC","0000320193",contact="fixture@example.invalid",loader=lambda *_:json.dumps(raw).encode(),now=NOW)
            self.assertEqual(a.read(p,"SEC","0000320193",NOW)["rows"],1)
