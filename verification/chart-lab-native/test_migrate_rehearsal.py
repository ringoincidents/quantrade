import tempfile,unittest,os,sqlite3
from pathlib import Path
from engine import Store
from migrate_rehearsal import rehearse,load_legacy,inspect
class MigrationTests(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name);self.src=self.root/"source";self.archive=self.root/"archive";self.target=self.root/"target";self.store=Store(self.src);self.sid=self.store.create()
  self.old=load_legacy(os.environ["QT_LEGACY_ENGINE"])
  d=self.store.read(self.sid);self.store.apply(self.sid,{"op":"select","args":{"range":[100,120]},"rev":0,"snapshot":d["snapshot"]["id"]})
 def go(self,gate=lambda x:True):return rehearse(self.src,self.archive,self.target,self.old,gate)
 def test_copy_replay_and_rollback_independence(self):
  before=inspect(self.src);r=self.go();self.assertEqual(r["state"],"COPY_AND_REPLAY_PASS");self.assertFalse(r["service_switched"])
  self.assertEqual(inspect(self.archive),before);self.assertEqual(inspect(self.target),before)
  d=Store(self.target).read(self.sid);Store(self.target).apply(self.sid,{"op":"study_add","args":{"id":"r","spec":{"name":"RSI","label":"RSI","period":14,"expression":None}},"rev":1,"snapshot":d["snapshot"]["id"]})
  self.assertEqual(inspect(self.src),before);self.assertEqual(inspect(self.archive),before)
  self.assertIn("r",Store(self.target).read(self.sid)["studies"])
 def test_fail_closed_and_no_overwrite(self):
  with self.assertRaisesRegex(ValueError,"GATE"):self.go(lambda p:False)
  self.assertFalse(self.archive.exists());self.archive.write_bytes(b"keep")
  with self.assertRaisesRegex(ValueError,"TARGET_EXISTS"):self.go()
  self.assertEqual(self.archive.read_bytes(),b"keep");self.assertFalse(self.target.exists())
