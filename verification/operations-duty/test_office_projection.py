import tempfile,unittest,os
from pathlib import Path
import public_duty as pub
import duty as core
import office_projection as o
from test_handoff import fixture
from test_public_duty import at
class Projection(unittest.TestCase):
    def test_scheduled_source_to_archive_gated_office(self):
        db=core.open_db(":memory:");self.addCleanup(db.close);pub.init(db)
        def archived(sop,now):
            p=fixture(sop,now);p["archive"]={"state":"ARCHIVE_VERIFIED","raw_sha256":p["source_sha256"]};return p
        now=at(7,10);pub.tick(db,now,archived)
        p=o.project(db,now,"SCENARIO");self.assertEqual(p["jobs"]["UST_PAR"]["values"]["UST_PAR_2Y"]["value"],"4.69")
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"duty.json";o.write(path,p,now)
            self.assertEqual(o.contract.read(path,os.getuid(),now)["environment"],"SCENARIO")
            self.assertEqual(o.contract.read(path,os.getuid(),now+3601)["freshness_state"],"STALE")
            with self.assertRaises(ValueError):o.contract.read(path,os.getuid()+1,now)
        db.execute("UPDATE public_jobs SET digest='bad' WHERE sop='UST_PAR'");db.commit()
        v=o.project(db,now,"SCENARIO");self.assertEqual(v["jobs"]["UST_PAR"]["state"],"CORRUPT");self.assertEqual(v["jobs"]["UST_PAR"]["values"],{})
