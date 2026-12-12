"""Read-only old hash-chain verifier on new synthetic events.
No production DB, no old kernel initialization on a new DB, no authority.
Git objects fetched by the existing CI step; no network during test.
"""
import hashlib
import io
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantrade.institutional.service import InstitutionalKernel
PINS=("471b2597f29b321469ff86c540012dbb33923976","04f26fb6868f6200531d64c312188f3cef5b916e","cf477961bf59717964234d486b466ad6b773f8fc","4f19b711e24077b2cf1306a46be9c04577424eac")
BLOB="2f89c5717d3d49454b4aa2232e13c8c8931c9d68"
PROBE="""
import sqlite3,sys
from pathlib import Path
from types import SimpleNamespace
from quantrade.institutional.service import InstitutionalKernel
db=sqlite3.connect(Path(sys.argv[1]).as_uri()+'?mode=ro',uri=True)
db.row_factory=sqlite3.Row
db.execute('PRAGMA query_only=ON')
try:
    assert db.execute('SELECT count(*) FROM ledger_events').fetchone()[0]==5
    assert InstitutionalKernel.verify_ledger_chain(SimpleNamespace(conn=db)) is (sys.argv[2]=='valid')
finally:db.close()
"""
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    with tempfile.TemporaryDirectory(prefix="qt-ledger-compat-") as td:
        root=Path(td);db=root/"new.sqlite"
        k=InstitutionalKernel(str(db))
        try:
            k.record_activity("WorkOrder","fixture","SOP_REFERENCE_ATTEMPT_RECORDED",{"state":"BLOCKED","handoff_accepted":False})
            k.record_activity("SOPExecution","one","SOP_EXECUTION_STARTED",{"work_order_id":"fixture","role":"DATA"})
            k.record_activity("SOPExecution","one","SOP_EXECUTION_RECORDED",{"work_order_id":"fixture","role":"DATA","artifact_id":"fixture-artifact","state":"BLOCKED"})
            k.record_activity("SOPExecution","two","SOP_EXECUTION_STARTED",{"work_order_id":"fixture","role":"RISK"})
            k.record_activity("SOPExecution","two","SOP_EXECUTION_FAILED",{"work_order_id":"fixture","role":"RISK"})
            assert k.verify_ledger_chain()
            bad=root/"tampered.sqlite"
            with sqlite3.connect(bad) as dst:k.conn.backup(dst)
        finally:k.close()
        with sqlite3.connect(bad) as c:c.execute("UPDATE ledger_events SET payload='{}' WHERE ledger_id=(SELECT max(ledger_id) FROM ledger_events)")
        before={p:digest(p) for p in (db,bad)}
        for pin in PINS:
            assert subprocess.check_output(["git","rev-parse",pin+":quantrade/institutional/service.py"],cwd=ROOT,text=True).strip()==BLOB
            staged=root/pin;staged.mkdir()
            raw=subprocess.check_output(["git","archive",pin,"quantrade"],cwd=ROOT)
            with tarfile.open(fileobj=io.BytesIO(raw)) as t:t.extractall(staged,filter="data")
            env={"PATH":os.defpath,"PYTHONPATH":str(staged),"PYTHONDONTWRITEBYTECODE":"1","HOME":td,"TZ":"UTC"}
            for file,expected in ((db,"valid"),(bad,"invalid")):
                subprocess.run([sys.executable,"-B","-c",PROBE,str(file),expected],cwd=staged,env=env,check=True,timeout=30)
                assert digest(file)==before[file]
            print("QT_LEDGER_CROSS_PIN_PASS",pin,BLOB,flush=True)
if __name__=="__main__":main()
