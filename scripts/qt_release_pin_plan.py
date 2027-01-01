"""Read-only release pin/rollback planner for the two reviewed Vultr drop-ins.

This does not install files, invoke systemctl, contact Railway, fetch secrets,
or authorize a deployment. Only exact previously reviewed release paths may
change. The caller must compare live hashes again before a separate cutover.
"""
import hashlib
import re
from pathlib import Path
import unittest

RELEASE_ROOT="/opt/quantrade-sop"
UNITS={"qt-broker-read":"broker_archive.py --run","qt-daily-work":"broker_daily_work.py"}
SUFFIXES=("","/verification/private-office","/research/market_data_vault","/research/qt_mri")
DROPIN="55-qt-reviewed-reference-release.conf"
SHA=re.compile(r"[0-9a-f]{40}")

def require(ok,reason):
    if not ok:raise ValueError(reason)

def sha256(body):return hashlib.sha256(body).hexdigest()

def render(unit,commit):
    require(unit in UNITS,"UNIT_SCOPE")
    require(isinstance(commit,str) and SHA.fullmatch(commit),"COMMIT_PIN")
    root=RELEASE_ROOT+"/"+commit
    return ("[Service]\nEnvironment=PYTHONPATH="+":".join(root+s for s in SUFFIXES)
        +"\nEnvironment=PYTHONDONTWRITEBYTECODE=1\nExecStart=\n"
        +"ExecStart=/opt/qt-broker-read/venv/bin/python -B "+root+"/verification/private-office/"+UNITS[unit]+"\n").encode("ascii")

def plan(current,old,new):
    """Return exact proposed and rollback bytes, never write anything."""
    require(old!=new,"SAME_RELEASE")
    require(isinstance(current,dict) and set(current)==set(UNITS),"UNIT_SCOPE")
    result={}
    for unit in sorted(UNITS):
        before=render(unit,old)
        require(current[unit]==before,"LIVE_DROPIN_DRIFT")
        after=render(unit,new)
        require(after.replace(new.encode(),old.encode())==before,"NON_PIN_CHANGE")
        result[unit]={"path":"/etc/systemd/system/"+unit+".service.d/"+DROPIN,
            "before_sha256":sha256(before),"after_sha256":sha256(after),
            "forward_bytes":after,"rollback_bytes":before}
    return result

def verify_rollback(current,planned):
    """Only allow restoration when both current bytes are expected new bytes."""
    require(set(current)==set(planned)==set(UNITS),"UNIT_SCOPE")
    for unit in UNITS:
        row=planned[unit]
        require(current[unit]==row["forward_bytes"] and sha256(current[unit])==row["after_sha256"],"ROLLBACK_DRIFT")
        require(sha256(row["rollback_bytes"])==row["before_sha256"],"ROLLBACK_INTEGRITY")
    return {unit:row["rollback_bytes"] for unit,row in planned.items()}

def receipt(planned):
    return {"schema":"QT-RELEASE-PIN-PLAN-v1","units":{unit:{k:row[k] for k in ("before_sha256","after_sha256")} for unit,row in planned.items()},
            "actual_install":False,"actual_rollback":False,"deployment_authorized":False}

def rehearse(current, old, new):
    """Exercise the reviewed byte plan in private scratch files. Never install."""
    from tempfile import TemporaryDirectory
    planned = plan(current, old, new)
    with TemporaryDirectory() as directory:
        files = {unit:Path(directory)/unit for unit in UNITS}
        def read_all():
            return {u:f.read_bytes() for u,f in files.items()}
        for unit, path in files.items():
            path.write_bytes(current[unit])
        require(read_all() == current, "STAGE_ORIGINAL")
        for unit, path in files.items():
            path.write_bytes(planned[unit]["forward_bytes"])
        restore = verify_rollback(read_all(), planned)
        for unit, path in files.items():
            path.write_bytes(restore[unit])
        restored = read_all()
        require(restored == current, "STAGE_RESTORE")
        return dict(receipt(planned), verified_in_temporary_files=True,
                    restored={unit:sha256(body) for unit,body in restored.items()})


class Tests(unittest.TestCase):
    def setUp(self):
        self.old="a"*40;self.new="b"*40
        self.current={u:render(u,self.old) for u in UNITS}
    def test_exact_reversible_pins(self):
        p=plan(self.current,self.old,self.new)
        self.assertEqual(verify_rollback({u:r["forward_bytes"] for u,r in p.items()},p),self.current)
        self.assertFalse(receipt(p)["deployment_authorized"])
        self.assertFalse(receipt(p)["actual_rollback"])
    def test_changed_setting_or_comment_blocks(self):
        for suffix in (b"Environment=EXTRA=1\n",b"# manual edit\n"):
            current=dict(self.current);current["qt-daily-work"]+=suffix
            with self.assertRaisesRegex(ValueError,"LIVE_DROPIN_DRIFT"):plan(current,self.old,self.new)
    def test_invalid_scope_and_pin(self):
        with self.assertRaisesRegex(ValueError,"UNIT_SCOPE"):plan({},self.old,self.new)
        for bad in ("main","../x","a"*39):
            with self.assertRaisesRegex(ValueError,"COMMIT_PIN"):plan(self.current,self.old,bad)
        with self.assertRaisesRegex(ValueError,"SAME_RELEASE"):plan(self.current,self.old,self.old)
    def test_rollback_requires_exact_current_and_original_hash(self):
        p=plan(self.current,self.old,self.new)
        live={u:r["forward_bytes"] for u,r in p.items()}
        live["qt-broker-read"]+=b"# drift\n"
        with self.assertRaisesRegex(ValueError,"ROLLBACK_DRIFT"):verify_rollback(live,p)
        live["qt-broker-read"]=p["qt-broker-read"]["forward_bytes"]
        p["qt-broker-read"]["rollback_bytes"]+=b"# drift\n"
        with self.assertRaisesRegex(ValueError,"ROLLBACK_INTEGRITY"):verify_rollback(live,p)

if __name__=="__main__":unittest.main()
