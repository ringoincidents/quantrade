"""Package the existing F08 engine and generate a synthetic offline preview.
No providers, production state, credentials, account data or trading.
This is not a live product or S1.2/S1.3 acceptance.
"""
import hashlib,json,os,shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SOURCE_PIN="fe7236cac3743dd321ac03537140d41b5ffd5177"
SOURCES={
"quantrade/workbench/entry_monitor.py":"98e476d24cf8e73ea4184e7e9e03724cfd527ad8",
"quantrade/workbench/local_report.py":"5d81e88b763847fcd90c95c25fefc6dc93269dee",
"tests/workbench/test_entry_monitor.py":"6aefd26bccb84b318bbd0aac1aa599d9dc28ab4a",
"tests/workbench/test_local_report.py":"ba4b89c2c7968fa56c5c2b03b955c6b407631adb",
}
GUARD="""import sys,runpy
sys.path.insert(0,sys.argv.pop(1))
from qt_release_offline import restrict_network
sys.path.pop(0)
restrict_network()
sys.argv=sys.argv[1:]
runpy.run_module(sys.argv[0],run_name='__main__')
"""
README="""# QuanTrade Field — 오프라인 사용 시험판
기존 F08 프로그램 그대로 사용. 실시간 데이터나 실제 계좌에 연결되지 않습니다.
1. report.html을 브라우저로 열면 기존 엔진이 계산한 합성 보고서를 볼 수 있습니다.
2. PC에서 Python 3.12 이상을 준비한 뒤 이 폴더에서 실행:
   python -m quantrade.workbench.local_report demo
3. 같은 엔진이 로컬 SQLite에 합성 입력을 기록하고 HTML/JSON/manifest 묶음을 내보냅니다.
   콘솔에 표시되는 report.html 경로를 열면 됩니다.
4. 실제 수동 데이터 입력은 기존 Runbook을 참고하세요. 검증되지 않은 실제 종가/세션은 BLOCKED입니다.
   증권사 연결, 실시간 갱신, 자동매매, 인증 서버, #142 정식 인수 완료가 아닙니다.
소스 핀: fe7236cac3743dd321ac03537140d41b5ffd5177
"""
def git_blob(b):return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
def main():
    out=ROOT/"dist"/"QuanTrade-Field"
    out.mkdir(parents=True,exist_ok=False)
    for name,expected in SOURCES.items():
        raw=(ROOT/name).read_bytes()
        if git_blob(raw)!=expected:raise ValueError("SOURCE_DRIFT")
        dst=out/name;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(raw)
    shutil.copy2(ROOT/"architecture/F08_ENTRY_MONITOR_S1_1_RUNBOOK.md",out/"RUNBOOK.md")
    (out/"README.md").write_text(README,encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="qt-field-package-") as td:
        env={"PATH":os.defpath,"HOME":td,"PYTHONPATH":str(out),"PYTHONDONTWRITEBYTECODE":"1","PYTHONUNBUFFERED":"1","TZ":"UTC"}
        def run(module,*args):
            return subprocess.run([sys.executable,"-B","-c",GUARD,str(ROOT/"scripts"),module,*args],cwd=out,env=env,text=True,capture_output=True,timeout=45,check=True)
        result=run("unittest","discover","-s","tests/workbench","-p","test_*.py","-v")
        (out/"test_log.txt").write_text(result.stdout+result.stderr,encoding="utf-8")
        print(result.stdout+result.stderr)
        store=Path(td)/"state"
        a=run("quantrade.workbench.local_report","--store",str(store),"demo")
        html=Path(a.stdout.strip())
        report=json.loads((html.parent/"report.json").read_text())
        assert report["mode"]=="SYNTHETIC"
        assert {r["status"] for r in report["rows"]}=={"REVIEW","WAIT","BLOCKED"}
        b=run("quantrade.workbench.local_report","--store",str(store),"show",report["run_id"])
        assert Path(b.stdout.strip())==html
        for filename in ("report.html","report.json","manifest.json"):
            shutil.copy2(html.parent/filename,out/filename)
        print("QT_FIELD_PACKAGE_REPORT_PASS",len(report["rows"]),report["run_id"],flush=True)
    manifest={"source_pin":SOURCE_PIN,"scope":"SYNTHETIC_OFFLINE_PREVIEW_ONLY","production_deployed":False,"files":{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob("*")) if p.is_file()}}
    (out/"package_manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True),encoding="utf-8")
if __name__=="__main__":main()
