import calendar, hashlib, io, json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from openpyxl import Workbook
import industrial_vault_export as e
from wsts_history import START,END,REGIONS
def workbook():
    wb=Workbook();wb.active.title="Monthly Data";wb.create_sheet("3MMA")
    for s in wb:
        s.cell(3,1,"All numbers are in 1000 US$")
        for m in range(1,13):s.cell(4,m+1,calendar.month_name[m])
        row=5
        for y in range(1986,2027):
            s.cell(row,1,y);row+=1
            for r in REGIONS:
                s.cell(row,1,r)
                for m in range(12):
                    n=y*12+m
                    if n>END:continue
                    value=lambda k:1000+max(0,k-START)
                    v=value(n) if s.title=="Monthly Data" else sum(value(n-j) for j in range(3))/3
                    s.cell(row,m+2,v*(4 if r=="Worldwide" else 1))
                row+=1
    out=io.BytesIO();wb.save(out);return out.getvalue()
class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.wb=workbook()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.addCleanup(self.tmp.cleanup)
        self.pin=patch.object(e,"PIN",e.sha(self.wb));self.pin.start();self.addCleanup(self.pin.stop)
        entries=[]
        for j,(id,(provider,fmt,vintage,unit,limit)) in enumerate(e.DEFS.items()):
            if id==e.WSTS:b=self.wb
            else:
                b=("observation_date,"+id+"_20261124\n"+"".join(f"{n//12:04d}-{n%12+1:02d}-01,{100+j+(n-2001*12)*(j+1)}\n" for n in range(2001*12,2026*12+9))).encode()
            digest=e.sha(b);name=digest+"."+fmt.lower()
            p=self.root/name;p.write_bytes(b);p.chmod(0o600)
            entries.append(dict(id=id,provider=provider,format=fmt,vintage=vintage,unit=unit,availability_basis="REVISED_SNAPSHOT_NOT_PIT",captured_at="2026-11-29T00:00:00Z",sha256=digest,filename=name,bytes=len(b)))
        self.m=dict(schema=e.SCHEMA,purpose="REVISED_HISTORY_DESCRIPTIVE_ONLY",rights_attested=True,independent_rights_verified=False,review_ref="SYNTHETIC_FIXTURE",entries=entries)
        self.write()
    def write(self):
        b=json.dumps(self.m,sort_keys=True).encode();p=self.root/"manifest.json";p.write_bytes(b);p.chmod(0o600);self.digest=e.sha(b)
    def load(self):return e.load_bundle(self.root,self.digest)
    def test_complete_offline_research(self):
        with patch("urllib.request.build_opener",side_effect=AssertionError("network forbidden")):
            r=e.run(self.root,self.digest)
        self.assertEqual(r["networkRequests"],0);self.assertEqual(len(r["sources"]),6);self.assertEqual(len(r["results"]),7);self.assertEqual(r["results"]["IPG3344S"]["growth"]["full"]["n"],276)
    def test_pin(self):
        with self.assertRaisesRegex(ValueError,"MANIFEST_HASH_MISMATCH"):e.load_bundle(self.root,"0"*64)
    def test_corruption(self):
        p=self.root/self.m["entries"][1]["filename"];p.write_bytes(p.read_bytes()+b"x")
        with self.assertRaisesRegex(ValueError,"PAYLOAD_MISMATCH"):self.load()
    def test_rights(self):
        self.m["rights_attested"]=False;self.write()
        with self.assertRaisesRegex(ValueError,"RIGHTS_ATTESTATION_REQUIRED"):self.load()
    def test_no_pit_elevation(self):
        self.m["entries"][1]["availability_basis"]="VERIFIED_PIT";self.write()
        with self.assertRaisesRegex(ValueError,"AVAILABILITY_BASIS_MISMATCH"):self.load()
    def test_vintage(self):
        self.m["entries"][1]["vintage"]="2026-11-25";self.write()
        with self.assertRaisesRegex(ValueError,"SERIES_IDENTITY_MISMATCH"):self.load()
    def test_units(self):
        self.m["entries"][1]["unit"]="USD";self.write()
        with self.assertRaisesRegex(ValueError,"SERIES_IDENTITY_MISMATCH"):self.load()
    def test_extra(self):
        (self.root/"extra").touch()
        with self.assertRaisesRegex(ValueError,"FILE_SET_MISMATCH"):self.load()
    def test_permissions(self):
        (self.root/self.m["entries"][1]["filename"]).chmod(0o644)
        with self.assertRaisesRegex(ValueError,"PRIVATE_FILE_REQUIRED"):self.load()
    def test_symlink(self):
        p=self.root/self.m["entries"][1]["filename"];q=self.root/"other";p.rename(q);p.symlink_to(q)
        with self.assertRaisesRegex(ValueError,"FILE_UNAVAILABLE"):self.load()
    def test_early_capture(self):
        self.m["entries"][1]["captured_at"]="2026-11-23T00:00:00Z";self.write()
        with self.assertRaisesRegex(ValueError,"CAPTURE_TOO_EARLY"):self.load()
    def test_wrong_workbook_pin(self):
        with patch.object(e,"PIN","0"*64):
            with self.assertRaisesRegex(ValueError,"WSTS_PIN_MISMATCH"):self.load()
if __name__=="__main__":unittest.main(verbosity=2)
