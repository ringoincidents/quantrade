import json,tempfile,unittest
from pathlib import Path
from gated_macro import contract
from reference_store import open_private,ingest,observed_snapshot
class Gated(unittest.TestCase):
    def test_rights_fail_before_url(self):
        with self.assertRaisesRegex(ValueError,"RIGHTS"):contract("ECOS","722Y001:0101000:D:PERCENT","fixturekey",start="2026-01-01",end="2026-02-01")
    def test_vintage_rows_and_rights(self):
        data={"count":2,"offset":0,"observations":[{"date":"2026-01-01","realtime_start":"2026-01-02","realtime_end":"2026-01-03","value":"3.0"},{"date":"2026-01-01","realtime_start":"2026-01-04","realtime_end":"2026-01-05","value":"3.1"}]}
        raw=json.dumps(data).encode()
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"db";db=open_private(p)
            try:
                with self.assertRaisesRegex(ValueError,"RIGHTS"):ingest(db,"ALFRED","DGS10",raw,captured_at="2026-01-06T00:00:00Z")
                ingest(db,"ALFRED","DGS10",raw,captured_at="2026-01-06T00:00:00Z",rights_ref="fixture",rights_confirmed=True)
                v=observed_snapshot(db,"ALFRED","DGS10","2026-01-07T00:00:00Z")
                self.assertEqual(len(v["rows"]),2);self.assertFalse(v["pit_verified"])
            finally:db.close()
    def test_ecos_bea_schemas(self):
        from gated_macro import normalize
        row={"STAT_CODE":"722Y001","ITEM_CODE1":"0101000","UNIT_NAME":"%","TIME":"20260102","DATA_VALUE":"2.5"}
        self.assertEqual(normalize("ECOS","722Y001:0101000:D:PERCENT",{"StatisticSearch":{"list_total_count":1,"row":[row]}})[0][2],"2.5")
        row={"LineNumber":"1","TableName":"T10101","CL_UNIT":"Percent","UNIT_MULT":"0","TimePeriod":"2026Q1","DataValue":"2.1"}
        self.assertEqual(normalize("BEA","T10101:1:Q",{"BEAAPI":{"Results":{"Data":[row]}}})[0][1],"2026-01-01")
