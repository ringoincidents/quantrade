import json, os, shutil, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import industrial_vault_export as e
import industrial_vault_pack as p
from test_industrial_vault_export import workbook

class PackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.wb=workbook()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.addCleanup(self.tmp.cleanup)
        self.pin=patch.object(e,"PIN",e.sha(self.wb));self.pin.start();self.addCleanup(self.pin.stop)
        self.intake=self.root/"intake";self.intake.mkdir(mode=0o700)
        entries=[]
        for j,(id,(provider,fmt,vintage,unit,limit)) in enumerate(e.DEFS.items()):
            b=self.wb if id==e.WSTS else ("observation_date,"+id+"_20261124\n"+"".join(f"{n//12:04d}-{n%12+1:02d}-01,{100+j+(n-2001*12)*(j+1)}\n" for n in range(2001*12,2026*12+9))).encode()
            p.write_new(self.intake/(id+"."+fmt.lower()),b)
            entries.append(dict(id=id,provider=provider,format=fmt,vintage=vintage,unit=unit,availability_basis="REVISED_SNAPSHOT_NOT_PIT",captured_at="2026-11-29T00:00:00Z",sha256=e.sha(b),bytes=len(b),retention_allowed=True,backup_allowed=True,rights_evidence_sha256="a"*64))
        self.review=dict(schema="qt-industrial-intake-review-v1",rights_attested=True,independent_rights_verified=False,review_ref="SYNTHETIC_ONLY",entries=entries)
        self.write_review()
        self.dest=self.root/"archive"
    def write_review(self):
        b=p.encode(self.review);f=self.intake/"review.json";f.write_bytes(b);f.chmod(0o600);self.pin_review=e.sha(b)
    def pack(self):return p.pack(self.intake,self.pin_review,self.dest)
    def test_loss_and_restore_parity(self):
        with patch("urllib.request.build_opener",side_effect=AssertionError("network forbidden")):
            packed=self.pack();h=packed["manifest_sha256"];before=e.run(self.dest,h)
            backup=self.root/"backup";p.copy(self.dest,h,backup,rights_confirmed=True)
            # Only delete test-created temporary paths.
            shutil.rmtree(self.dest);shutil.rmtree(self.intake)
            restored=p.copy(backup,h,self.dest,rights_confirmed=True,mode="RESTORED")
            self.assertEqual(restored["state"],"RESTORED")
            self.assertEqual(before,e.run(self.dest,h));self.assertEqual(len(before["results"]),7)
            self.assertEqual(p.verify(self.dest,h)["network_requests"],0)
            self.assertEqual(before["results"]["IPG3344S"]["growth"]["full"]["n"],276)
            self.assertEqual({f.name:f.read_bytes() for f in backup.iterdir()},{f.name:f.read_bytes() for f in self.dest.iterdir()})
    def test_bad_review_pin(self):
        with self.assertRaisesRegex(ValueError,"REVIEW_HASH_MISMATCH"):p.pack(self.intake,"0"*64,self.dest)
        self.assertFalse(self.dest.exists())
    def test_review_bound_to_bytes(self):
        f=self.intake/"IPG3344S.csv";f.write_bytes(f.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError,"REVIEW_RAW_MISMATCH"):self.pack()
        self.assertFalse(self.dest.exists())
    def test_retention_denied(self):
        self.review["entries"][0]["retention_allowed"]=False;self.write_review()
        with self.assertRaisesRegex(ValueError,"RETENTION_OR_BACKUP_UNCONFIRMED"):self.pack()
    def test_backup_denied(self):
        self.review["entries"][0]["backup_allowed"]=False;self.write_review()
        with self.assertRaisesRegex(ValueError,"RETENTION_OR_BACKUP_UNCONFIRMED"):self.pack()
    def test_no_unreviewed_evidence(self):
        self.review["entries"][0]["rights_evidence_sha256"]="";self.write_review()
        with self.assertRaisesRegex(ValueError,"RIGHTS_EVIDENCE_REQUIRED"):self.pack()
    def test_no_overwrite(self):
        r=self.pack();h=r["manifest_sha256"];old=(self.dest/"manifest.json").read_bytes()
        with self.assertRaisesRegex(ValueError,"NEW_DESTINATION_REQUIRED"):self.pack()
        with self.assertRaisesRegex(ValueError,"NEW_DESTINATION_REQUIRED"):p.copy(self.dest,h,self.dest,rights_confirmed=True)
        self.assertEqual(old,(self.dest/"manifest.json").read_bytes())
    def test_corrupt_backup(self):
        h=self.pack()["manifest_sha256"];b=self.root/"backup";p.copy(self.dest,h,b,rights_confirmed=True)
        f=next(b.glob("*.csv"));f.write_bytes(f.read_bytes()+b"x")
        with self.assertRaisesRegex(ValueError,"PAYLOAD_MISMATCH"):p.copy(b,h,self.root/"restored",rights_confirmed=True)
        self.assertFalse((self.root/"restored").exists())
    def test_missing_file(self):
        h=self.pack()["manifest_sha256"];next(self.dest.glob("*.csv")).unlink()
        with self.assertRaisesRegex(ValueError,"FILE_UNAVAILABLE"):p.verify(self.dest,h)
    def test_copy_rights_required(self):
        h=self.pack()["manifest_sha256"]
        with self.assertRaisesRegex(ValueError,"COPY_RIGHTS_UNCONFIRMED"):p.copy(self.dest,h,self.root/"backup")
    def test_wrong_basis(self):
        self.review["entries"][1]["availability_basis"]="VERIFIED_PIT";self.write_review()
        with self.assertRaisesRegex(ValueError,"AVAILABILITY_BASIS_MISMATCH"):self.pack()
    def test_bad_content_even_with_matching_review(self):
        f=self.intake/"IPG3344S.csv";b=f.read_bytes().replace(b"20261124",b"20261125");f.write_bytes(b)
        entry=next(x for x in self.review["entries"] if x["id"]=="IPG3344S");entry.update(sha256=e.sha(b),bytes=len(b));self.write_review()
        with self.assertRaisesRegex(ValueError,"vintage header"):self.pack()
        self.assertFalse(self.dest.exists())
    def test_no_git_destination(self):
        g=self.root/"git";g.mkdir(mode=0o700);(g/".git").mkdir();(g/".git"/"HEAD").write_text("ref: refs/heads/main\n")
        with self.assertRaisesRegex(ValueError,"REPOSITORY_PATH_FORBIDDEN"):p.pack(self.intake,self.pin_review,g/"archive")
if __name__=="__main__":unittest.main(verbosity=2)
