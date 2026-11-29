"""Cross-repository contract probe. Run only in an isolated, offline environment
with both approved checkouts and already installed Holdings test dependencies.
Never connects to the canonical feed or production database.
"""
import os,sys,tempfile,subprocess
from pathlib import Path
QT=Path(__file__).resolve().parents[1]
HOLDINGS_REV="c63801e033af838718b3b43cbd05ace935a6d651"
def main():
    if len(sys.argv)!=2:raise SystemExit("usage: qt_holdings_contract_probe.py /path/to/approved/holdings-checkout")
    root=Path(sys.argv[1]).resolve(strict=True)
    rev=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    if rev!=HOLDINGS_REV:raise SystemExit("HOLDINGS_REV_MISMATCH")
    if subprocess.check_output(["git","-C",str(root),"status","--porcelain"],text=True).strip():raise SystemExit("HOLDINGS_DIRTY")
    with tempfile.TemporaryDirectory() as tmp:
        env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"HOME":tmp,"PYTHONPATH":str(root)+os.pathsep+str(QT),"PYTHONDONTWRITEBYTECODE":"1","DATABASE_URL":"sqlite://","LLM_HOLDINGS_ENABLE_RESEARCH_PROCESSES":"0"}
        # The child imports the actual Holdings runtime; neither repository is copied.
        subprocess.run([sys.executable,"-B",str(QT/"verification/holdings-integration/probe.py")],cwd=tmp,env=env,check=True,timeout=90)
if __name__=="__main__":main()
