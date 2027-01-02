import os,tempfile,unittest
from pathlib import Path
from storage_layout import EncryptedMountGate,runtime_gate
class MountGate(unittest.TestCase):
    def test_missing_wrong_device_and_exact_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);mount=root/"private";mount.mkdir();owner=mount/"owner";owner.mkdir(mode=0o700)
            db=owner/"manual.sqlite";mi=root/"mountinfo";sys=root/"sys";sys.mkdir()
            device=f"{os.major(mount.stat().st_dev)}:{os.minor(mount.stat().st_dev)}"
            path=sys/device/"dm";path.mkdir(parents=True);uuid="a"*32
            gate=EncryptedMountGate(mount,uuid,mountinfo=mi,sysdev=sys)
            mi.write_text("");self.assertFalse(gate.check(db)["private_access"])
            mi.write_text(f"10 9 {device} / {mount} rw - ext4 /dev/dm-9 rw\n")
            (path/"uuid").write_text("CRYPT-LUKS2-"+"b"*32+"-qt-private")
            self.assertFalse(gate.check(db)["private_access"])
            (path/"uuid").write_text("CRYPT-LUKS2-"+uuid+"-qt-private")
            self.assertTrue(gate.check(db)["private_access"])
            mi.write_text("");self.assertFalse(gate.check(db)["private_access"]);self.assertFalse(db.exists())
            self.assertIsNone(runtime_gate({},db))
