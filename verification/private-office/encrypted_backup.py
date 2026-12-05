"""Recipient-encrypted SQLite backup candidate (OpenSSL CMS AES-256-GCM).
Actual commands require independently accepted LUKS2 mount. The recipient
certificate is public; private key is only used for offline restore. Fixture
mode is an in-process test helper, never a CLI flag.
"""
import argparse,hashlib,os,sqlite3,subprocess,tempfile
from pathlib import Path
from portfolio_projection import require
from manual_portfolio import backup,private_path
from storage_layout import runtime_gate
def accepted(path,gate,fixture):
    p=private_path(path)
    require(fixture or (gate is not None and gate.check(p)["private_access"]),"ENCRYPTED_STORAGE_REQUIRED")
    return p
def certificate(cert,expected):
    cert=Path(cert).absolute()
    require(cert==cert.resolve() and cert.is_file() and cert.stat().st_size<=65536,"CERTIFICATE_PATH")
    require(hashlib.sha256(cert.read_bytes()).hexdigest()==expected,"RECIPIENT_CERTIFICATE_CHANGED")
    return cert
def command(args):
    # No passphrase in arguments/environment. OpenSSL prompts locally for an
    # encrypted offline key; no subprocess output or private paths are logged.
    subprocess.run(["openssl","cms",*map(str,args)],check=True,timeout=120)
def publish(src,dst):
    # Atomic no-overwrite on same filesystem. Only final destination survives.
    with src.open("rb") as f:os.fsync(f.fileno())
    os.link(src,dst,follow_symlinks=False)
    src.unlink()
    fd=os.open(dst.parent,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def encrypt(source,destination,cert,cert_sha,*,gate=None,fixture=False):
    src=accepted(source,gate,fixture);dst=private_path(destination);cert=certificate(cert,cert_sha)
    require(src.exists() and not dst.exists() and src.parent!=dst.parent and not dst.is_relative_to(src.parent),"SEPARATE_BACKUP_PATH")
    with tempfile.TemporaryDirectory(dir=src.parent,prefix=".qt-plain-") as plain, tempfile.TemporaryDirectory(dir=dst.parent,prefix=".qt-cipher-") as encrypted:
        copy=Path(plain)/"copy.sqlite";output=Path(encrypted)/"backup.cms"
        backup(src,copy)
        accepted(src,gate,fixture)
        fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
        command(["-encrypt","-binary","-aes-256-gcm","-in",copy,"-outform","DER","-out",output,cert])
        require(output.stat().st_size>0,"EMPTY_CIPHERTEXT")
        publish(output,dst)
    return {"state":"ENCRYPTED_BACKUP_CREATED","restore_verified":False,"offhost_verified":False}
def restore(source,destination,cert,cert_sha,key,*,gate=None,fixture=False):
    src=private_path(source);dst=accepted(destination,gate,fixture);cert=certificate(cert,cert_sha)
    key=private_path(key)
    require(src.exists() and key.exists() and not dst.exists() and src.parent!=dst.parent and key.parent!=src.parent and key.parent!=dst.parent,"SEPARATE_RESTORE_PATH")
    with tempfile.TemporaryDirectory(dir=dst.parent,prefix=".qt-restore-") as tmp:
        p=Path(tmp)/"decrypted.sqlite"
        fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        command(["-decrypt","-binary","-inform","DER","-in",src,"-recip",cert,"-inkey",key,"-out",p])
        # Reuse existing consistent backup and ledger validation, never publish
        # a decrypted database until integrity and ledger hashes pass.
        verified=Path(tmp)/"verified.sqlite";backup(p,verified)
        accepted(dst,gate,fixture)
        publish(verified,dst)
    return {"state":"RESTORED_NEW_DATABASE","independent_recovery_verified":False,"production_replaced":False}
def main():
    p=argparse.ArgumentParser();p.add_argument("action",choices=("encrypt","restore"));p.add_argument("--source",required=True);p.add_argument("--destination",required=True);p.add_argument("--cert",required=True);p.add_argument("--cert-sha",required=True);p.add_argument("--key")
    a=p.parse_args();os.umask(0o077)
    require(os.environ.get("QT_PRIVATE_BACKUP_ENABLED")=="1","BACKUP_NOT_APPROVED")
    personal=a.source if a.action=="encrypt" else a.destination;gate=runtime_gate(os.environ,personal)
    if a.action=="encrypt":
        require(a.key is None,"PRIVATE_KEY_NOT_ALLOWED_FOR_BACKUP")
        result=encrypt(a.source,a.destination,a.cert,a.cert_sha,gate=gate)
    else:
        require(a.key is not None,"OFFLINE_RESTORE_KEY_REQUIRED")
        result=restore(a.source,a.destination,a.cert,a.cert_sha,a.key,gate=gate)
    print(result["state"])
if __name__=="__main__":main()
