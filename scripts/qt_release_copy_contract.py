"""Offline release COPY-contract verification for the two existing Railway images.

Not a Docker build: checks Python-stage local COPY payloads and selected
synthetic commands in an isolated temporary tree. Does not invoke image
builds, npm, deployment, private archives, provider APIs or secret variables.
"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
CHECKS={
    "worker":("verification/fundamental-case/Dockerfile",(
        ("case_pilot.py","--test"),
        ("-m","unittest","test_research_handoff"),
        ("price_reference.py","--test"),
        ("price_packet.py",),
        ("macro_reference.py",),
    )),
    "office":("verification/private-office/Dockerfile.ui-auth-chart-frontend",(
        ("price_packet.py",),
        ("daily_pull.py","--test"),
        ("reference_assessment.py",),
        ("sop_status_transport.py",),
        ("-m","unittest","test_entry_report"),
    )),
}
# Use the existing offline network guard without exposing repository imports
# to the staged application. Tests may access loopback only.
BOOTSTRAP="""
import sys,runpy
sys.path.insert(0,sys.argv.pop(1))
from qt_release_offline import restrict_network
sys.path.pop(0)
restrict_network()
args=sys.argv[1:]
if args[0]=='-m':
    sys.argv=args[1:]
    runpy.run_module(args[1],run_name='__main__')
else:
    sys.argv=args
    runpy.run_path(args[0],run_name='__main__')
"""

def copy_python_payload(dockerfile,app):
    active=False
    count=0
    for line in dockerfile.read_text().replace("\\\n"," ").splitlines():
        if line.startswith("FROM "):
            active="python:" in line
        if not active or not line.startswith("COPY ") or line.startswith("COPY --"):
            continue
        parts=shlex.split(line)[1:]
        dest=parts[-1]
        if dest.startswith("/app/"):
            target=app/dest[5:]
        elif dest in ("./","/app"):
            target=app
        else:
            raise ValueError("UNSUPPORTED_COPY_DESTINATION")
        if not target.resolve().is_relative_to(app.resolve()):
            raise ValueError("COPY_DESTINATION_ESCAPE")
        target.mkdir(parents=True,exist_ok=True)
        for src in parts[:-1]:
            p=ROOT/src
            if not p.resolve().is_relative_to(ROOT) or not p.exists():
                raise ValueError("COPY_SOURCE_MISSING_OR_ESCAPE")
            if p.is_dir():
                shutil.copytree(p,target,dirs_exist_ok=True)
            else:
                shutil.copy2(p,target/p.name)
            count+=1
    if not count:raise ValueError("EMPTY_COPY_CONTRACT")
    return count

def main():
    with tempfile.TemporaryDirectory(prefix="qt-release-copy-") as temp:
        for name,(dockerfile,commands) in CHECKS.items():
            app=Path(temp)/name
            app.mkdir()
            count=copy_python_payload(ROOT/dockerfile,app)
            # Explicit minimal environment; never inherit provider credentials.
            env={"PATH":os.defpath,"PYTHONPATH":str(app),
                 "PYTHONDONTWRITEBYTECODE":"1","PYTHONUNBUFFERED":"1",
                 "HOME":temp,"TMPDIR":temp,"TZ":"UTC"}
            for command in commands:
                subprocess.run([sys.executable,"-B","-c",BOOTSTRAP,str(ROOT/"scripts"),*command],
                    cwd=app,env=env,timeout=45,check=True)
            print("QT_RELEASE_COPY_CONTRACT_PASS",name,"copy_sources",count,"checks",len(commands),flush=True)
    print("QT_RELEASE_COPY_CONTRACT_COMPLETE actual_docker_build=false actual_deployment=false",flush=True)
if __name__=="__main__":main()
