"""Explicit, isolated host fixture launcher. No clone, install, live data or timers.

Only after Founder approval: an operator may run this on a root-managed
verification checkout with an existing dedicated qt-verify service account.
Default check is read-only. No systemd-run is executed by default.
"""
import argparse,json,os,pwd,re,stat,subprocess,sys
from pathlib import Path
import host_preflight as pre
TIMERS=("qt-public-duty.timer","qt-operations-audit.timer","qt-audit-hq-prepare.timer")
SERVICES=tuple(x.replace(".timer",".service") for x in TIMERS)
UNIT="qt-verification-fixture.service"
def cmd(args):
    return subprocess.run(args,check=True,text=True,capture_output=True,timeout=10).stdout.strip()
def active(unit):
    r=subprocess.run(["systemctl","is-active",unit],text=True,capture_output=True,timeout=5)
    return r.stdout.strip()
def build_command(checkout,python):
    return ["systemd-run","--wait","--collect","--unit="+UNIT,
        "--property=User=qt-verify","--property=MemoryMax=96M","--property=CPUQuota=20%",
        "--property=TasksMax=16","--property=RuntimeMaxSec=120","--property=NoNewPrivileges=yes",
        "--property=ProtectSystem=strict","--property=ProtectHome=yes","--property=PrivateTmp=yes",
        "--property=PrivateNetwork=yes","--property=RestrictAddressFamilies=AF_UNIX",
        "--property=UMask=0077","--working-directory="+str(checkout/"verification/operations-duty"),
        "/usr/bin/env","-i","PATH=/usr/bin:/bin","PYTHONDONTWRITEBYTECODE=1",python,"-B","-m","unittest",
        "-v","test_host_preflight","test_defect_reference","test_research_ledger","test_policy_audit"]
def check(checkout,sha):
    reasons=[]
    if not re.fullmatch(r"[a-f0-9]{40}",sha):raise ValueError("SHA")
    expected=Path("/opt/quantrade-verify-"+sha)
    if checkout!=expected or checkout.resolve()!=checkout:raise ValueError("CHECKOUT_PATH")
    if not checkout.is_dir():raise ValueError("CHECKOUT_MISSING")
    st=checkout.stat()
    if st.st_uid!=0 or st.st_mode&0o022:reasons.append("CHECKOUT_NOT_ROOT_MANAGED")
    if cmd(["git","-C",str(checkout),"rev-parse","HEAD"])!=sha:reasons.append("HEAD_MISMATCH")
    if cmd(["git","-C",str(checkout),"status","--porcelain","--untracked-files=all"]):reasons.append("DIRTY_CHECKOUT")
    # Reject symlinks or writable code and nested path components in target.
    for p in (checkout/"verification",checkout/"verification/operations-duty"):
        s=p.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid!=0 or s.st_mode&0o022:reasons.append("CODE_DIRECTORY_PERMISSIONS")
    for p in (checkout/"verification/operations-duty").rglob("*.py"):
        s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=0 or s.st_mode&0o022:reasons.append("CODE_FILE_PERMISSIONS");break
    try:
        uid=pwd.getpwnam("qt-verify").pw_uid
        if uid in (0,pwd.getpwnam("qt-duty").pw_uid):reasons.append("SERVICE_IDENTITY")
    except KeyError:reasons.append("DEDICATED_UID_MISSING")
    existing=all(active(u)=="active" for u in (*TIMERS,"squid.service"))
    caps=[]
    for u in SERVICES:
        value=cmd(["systemctl","show",u,"--property=MemoryMax","--value"])
        if value!="134217728":reasons.append("EXISTING_MEMORY_CAP_CHANGED")
        # systemd displays a timespan, e.g. 200ms for 20% quota.
        quota=cmd(["systemctl","show",u,"--property=CPUQuotaPerSecUSec","--value"])
        if quota not in ("200ms","200000us"):reasons.append("EXISTING_CPU_CAP_CHANGED")
    state=active(UNIT)
    obs=pre.observed(checkout)
    v=pre.evaluate(**obs,existing_active=existing,verify_active=False if state in ("inactive","failed","unknown") else None)
    reasons.extend(v["reasons"])
    return {"state":"BLOCKED" if reasons else "STAGED_FIXTURE_PREFLIGHT_PASS","reasons":sorted(set(reasons)),
        "observation":obs,"deployment_authorized":False,"private_data_authorized":False}
def main():
    p=argparse.ArgumentParser();p.add_argument("--checkout",required=True);p.add_argument("--sha",required=True)
    p.add_argument("--run-fixture",action="store_true");p.add_argument("--approval-ref")
    a=p.parse_args();path=Path(a.checkout).absolute()
    try:v=check(path,a.sha)
    except (OSError,ValueError,subprocess.SubprocessError,KeyError):v={"state":"BLOCKED","reasons":["PREFLIGHT_UNAVAILABLE"],"deployment_authorized":False}
    print(json.dumps(v,sort_keys=True),flush=True)
    if v["state"]!="STAGED_FIXTURE_PREFLIGHT_PASS":return 2
    if not a.run_fixture:return 0
    # This is an explicit operator switch, not a substitute for actual approval.
    if os.geteuid()!=0 or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}",a.approval_ref or ""):return 2
    return subprocess.run(build_command(path,sys.executable),check=False,timeout=150).returncode
if __name__=="__main__":raise SystemExit(main())
