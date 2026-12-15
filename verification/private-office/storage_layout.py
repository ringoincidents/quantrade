"""Startup path separation and verification-host preflight; no provisioning."""
from pathlib import Path
from manual_portfolio import private_path
from portfolio_projection import require

def validate(manual_db=None,bls_db=None,treasury_dir=None):
    personal=private_path(manual_db) if manual_db else None
    market=[]
    if bls_db:market.append(private_path(bls_db))
    if treasury_dir:market.append(private_path(Path(treasury_dir)/"treasury_yields.sqlite"))
    if personal:
        for path in market:
            require(personal.parent!=path.parent and not personal.parent.is_relative_to(path.parent)
                    and not path.parent.is_relative_to(personal.parent),"PERSONAL_MARKET_DIRECTORY_OVERLAP")
    return {"state":"PATH_POLICY_PASS","private_enabled":bool(personal),"market_sources":len(market),
            "persistent_mount_independently_verified":False,"encryption_independently_verified":False}


class EncryptedMountGate:
    """Runtime mount identity check. Not a proof of approved key custody/backup.
    Read kernel mountinfo and dm UUID, not caller-supplied 'encrypted=true'.
    The root-owned inaccessible underlay is a separate deployment requirement.
    """
    def __init__(self,mount,uuid,*,mountinfo="/proc/self/mountinfo",sysdev="/sys/dev/block"):
        import re
        self.mount=Path(mount)
        require(self.mount.is_absolute() and self.mount!=Path("/") and self.mount==self.mount.resolve(),"MOUNT_PATH")
        require(re.fullmatch(r"[0-9a-f]{32}",uuid or ""),"LUKS_UUID")
        self.uuid=uuid;self.mountinfo=Path(mountinfo);self.sysdev=Path(sysdev)
    def check(self,db):
        import os,re,stat
        try:
            p=Path(db)
            require(p.is_absolute() and p==p.resolve() and p.parent==self.mount/"owner","PRIVATE_DB_PATH")
            require(self.mount==self.mount.resolve(),"MOUNT_SYMLINK")
            # Stage mount deliberately uses a path without whitespace or escapes.
            require(re.fullmatch(r"/[A-Za-z0-9_./-]+",str(self.mount)),"MOUNT_PATH")
            entries=[]
            for line in self.mountinfo.read_text().splitlines():
                left,sep,right=line.partition(" - ")
                if not sep:continue
                f=left.split();g=right.split()
                if len(f)>=6 and f[4]==str(self.mount):entries.append((f,g))
            require(len(entries)==1,"MOUNT_LOCKED_OR_AMBIGUOUS")
            f,g=entries[0]
            require(f[3]=="/" and len(g)>=3 and g[0]=="ext4" and "rw" in f[5].split(","),"MOUNT_TYPE_OR_READONLY")
            dev=f[2];require(re.fullmatch(r"[0-9]+:[0-9]+",dev),"DEVICE")
            dm=(self.sysdev/dev/"dm/uuid").read_text().strip()
            require(dm.startswith("CRYPT-LUKS2-"+self.uuid+"-"),"MOUNT_NOT_EXPECTED_LUKS2")
            st=self.mount.stat()
            require(f"{os.major(st.st_dev)}:{os.minor(st.st_dev)}"==dev,"DEVICE_MISMATCH")
            owner=p.parent.stat()
            require(owner.st_dev==st.st_dev and owner.st_uid==os.getuid() and stat.S_IMODE(owner.st_mode)==0o700,"OWNER_DIR")
            if p.exists():require(p.stat().st_dev==st.st_dev,"PRIVATE_FILE_DEVICE")
            private_path(p)
            return {"state":"MOUNT_IDENTITY_CHECKED","private_access":True,"backup_verified":False}
        except (OSError,ValueError,TypeError,KeyError):return {"state":"PRIVATE_STORAGE_LOCKED_OR_UNVERIFIED","private_access":False,"backup_verified":False}

def runtime_gate(env,manual_db):
    if not manual_db or env.get("QT_PRIVATE_STORAGE_ACCEPTED")!="1":return None
    try:return EncryptedMountGate(env.get("QT_PRIVATE_LUKS_MOUNT",""),env.get("QT_PRIVATE_LUKS_UUID",""))
    except (ValueError,TypeError,OSError):return None
