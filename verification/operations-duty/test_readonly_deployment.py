import os
import tempfile
import unittest
from pathlib import Path
import duty as core
import public_duty as public
import operations_audit as audit
from test_handoff import fixture
from test_public_duty import at

class ReadonlyDeployment(unittest.TestCase):
    def test_existing_wal_migration_preserves_records_and_allows_readonly_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);path=folder/"spool.sqlite"
            db=core.open_db(path)
            try:
                public.init(db);public.tick(db,at(7,10),fixture)
                self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0],"wal")
            finally:db.close()
            db=core.open_db(path,journal_mode="DELETE")
            try:
                public.init(db);public.tick(db,at(7,15),fixture)
                self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0],"delete")
                self.assertEqual(db.execute("SELECT count(*) FROM public_jobs").fetchone()[0],2)
            finally:db.close()
            self.assertFalse(Path(str(path)+"-wal").exists())
            self.assertFalse(Path(str(path)+"-shm").exists())
            folder.chmod(0o500);path.chmod(0o400)
            try:
                reader=audit.open_readonly(path)
                try:
                    reader.execute("BEGIN")
                    self.assertEqual(audit.audit(reader,at(7,16))["state"],"PASS")
                finally:reader.close()
            finally:
                folder.chmod(0o700);path.chmod(0o600)
if __name__=="__main__":unittest.main()
