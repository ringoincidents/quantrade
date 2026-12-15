import os,hashlib,subprocess,tempfile,unittest
from pathlib import Path
import encrypted_backup as b
import manual_portfolio as s
class EncryptedBackup(unittest.TestCase):
    def test_recipient_encryption_restore_tamper_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ("owner","cipher","key"):(root/name).mkdir(mode=0o700)
            cert=root/"key/cert.pem";key=root/"key/key.pem"
            subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=qt-fixture","-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
            key.chmod(0o600);sha=hashlib.sha256(cert.read_bytes()).hexdigest()
            src=root/"owner/manual.sqlite";dst=root/"cipher/backup.cms";restored=root/"owner/restored.sqlite"
            s.append(src,{"as_of":"2026-01-01T00:00:00Z","cash":{"KRW":"1000","USD":"0"},"positions":[],"fx_usd_krw":None})
            with self.assertRaises(ValueError):b.encrypt(src,dst,cert,sha)
            b.encrypt(src,dst,cert,sha,fixture=True)
            self.assertNotIn(b"SQLite format",dst.read_bytes())
            self.assertFalse(b.restore(dst,restored,cert,sha,key,fixture=True)["production_replaced"])
            self.assertEqual(s.latest_record(src),s.latest_record(restored))
            with self.assertRaises(ValueError):b.restore(dst,restored,cert,sha,key,fixture=True)
            data=bytearray(dst.read_bytes());data[-1]^=1;dst.write_bytes(data)
            fail=root/"owner/bad.sqlite"
            with self.assertRaises(subprocess.CalledProcessError):b.restore(dst,fail,cert,sha,key,fixture=True)
            self.assertFalse(fail.exists())
