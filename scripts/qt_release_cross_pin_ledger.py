"""Exercise old read-only ledger and schedule readers on a recovered SOP attempt.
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
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantrade.institutional.service import InstitutionalKernel
from quantrade.institutional.organization import OrganizationRuntime
from qt_release_offline import restrict_network
PINS=("471b2597f29b321469ff86c540012dbb33923976","04f26fb6868f6200531d64c312188f3cef5b916e","cf477961bf59717964234d486b466ad6b773f8fc","4f19b711e24077b2cf1306a46be9c04577424eac")
BLOB="2f89c5717d3d49454b4aa2232e13c8c8931c9d68"
PROBE="""
import sqlite3,sys
from datetime import datetime
from quantrade.institutional.sop_schedule import reconcile_schedule
from pathlib import Path
from types import SimpleNamespace
from quantrade.institutional.service import InstitutionalKernel
db=sqlite3.connect(Path(sys.argv[1]).as_uri()+'?mode=ro',uri=True)
db.row_factory=sqlite3.Row
db.execute('PRAGMA query_only=ON')
try:
    expected = sys.argv[2]=='valid'
    reader = SimpleNamespace(conn=db)
    assert InstitutionalKernel.verify_ledger_chain(reader) is expected
    if expected:
        events = [row[0] for row in db.execute("SELECT event_type FROM ledger_events WHERE aggregate_type='SOPExecution' ORDER BY ledger_id")]
        assert events == ['SOP_EXECUTION_STARTED', 'SOP_EXECUTION_RECONCILED',
                          'SOP_EXECUTION_STARTED', 'SOP_EXECUTION_FAILED',
                          'SOP_EXECUTION_STARTED', 'SOP_EXECUTION_RECORDED']
        at = datetime.fromisoformat(sys.argv[3])
        summary = reconcile_schedule(reader, at.date(), at.date(), at)
        assert summary['registration_counts']['REGISTERED_BLOCKED'] == 1
        assert summary['reference_attempt_count'] == 1 and summary['verified_completed'] == 0
        assert summary['runtime_activated'] is False and summary['order_authorized'] is False
        item = next(row for row in summary['work'] if row['key']==sys.argv[4])
        assert item['attempt_count']==1 and item['registration_state']=='REGISTERED_BLOCKED'
        assert item['last_attempt']['checked_at']==at.isoformat() and item['last_attempt']['state']=='BLOCKED'
finally:db.close()
"""
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
AT = datetime.fromisoformat("2026-12-08T21:31:00+09:00")
KEY = "SOP04:PRECHECK:XNYS:2026-12-08"


def recovered_fixture(kernel):
    # Use the production writer in a temporary directory, never the archive loader.
    for directory in ("verification/private-office", "research/market_data_vault", "research/qt_mri"):
        sys.path.insert(0, str(ROOT / directory))
    import sop_due_runner as runner
    org = OrganizationRuntime(kernel)
    row = next(r for r in runner.sop.due_inventory(AT.date(), AT.date(), AT) if r["key"] == KEY)
    wid = org.stage_sop_reference({k: v for k, v in row.items() if k != "schedule_state"})
    earlier = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    with patch("quantrade.institutional.service._now", return_value=earlier):
        kernel.record_activity("SOPExecution", "old", "SOP_EXECUTION_STARTED",
                               {"work_order_id": wid, "role": row["owner"]})

    def unavailable(_):
        raise ValueError("SYNTHETIC_INPUT_FAILURE")

    with patch.object(runner.sop, "due_inventory", return_value=[row]):
        failed = runner.run(org, AT, track_execution=True, input_loader=unavailable)
        assert failed["execution_recovery"]["no_linked_result"] == 1 and failed["input_failed"]
        assert runner.run(org, AT, track_execution=True, input_loader=lambda _: (None, None))["blocked"] == 1
        assert runner.run(org, AT, track_execution=False, input_loader=unavailable)["new_attempts"] == 0


def main():
    restrict_network()
    with tempfile.TemporaryDirectory(prefix="qt-ledger-compat-") as td:
        root=Path(td);db=root/"new.sqlite"
        k=InstitutionalKernel(str(db))
        try:
            recovered_fixture(k)
            assert k.verify_ledger_chain()
            bad=root/"tampered.sqlite"
            with sqlite3.connect(bad) as dst:k.conn.backup(dst)
        finally:k.close()
        with sqlite3.connect(bad) as c:c.execute("UPDATE ledger_events SET payload='{}' WHERE ledger_id=(SELECT max(ledger_id) FROM ledger_events)")
        before={p:digest(p) for p in (db,bad)}
        for pin in PINS:
            assert subprocess.check_output(["git","rev-parse",pin+":quantrade/institutional/service.py"],cwd=ROOT,text=True).strip()==BLOB
            staged=root/pin;staged.mkdir()
            raw=subprocess.check_output(["git","archive",pin,"quantrade","governance","QUANTRADE_CANONICAL_VISION.md"],cwd=ROOT)
            with tarfile.open(fileobj=io.BytesIO(raw)) as t:t.extractall(staged,filter="data")
            env={"PATH":os.defpath,"PYTHONPATH":str(staged),"PYTHONDONTWRITEBYTECODE":"1","HOME":td,"TZ":"UTC"}
            for file,expected in ((db,"valid"),(bad,"invalid")):
                subprocess.run([sys.executable,"-B","-c",PROBE,str(file),expected,AT.isoformat(),KEY],cwd=staged,env=env,check=True,timeout=30)
                assert digest(file)==before[file]
            print("QT_LEDGER_CROSS_PIN_PASS",pin,BLOB,flush=True)
if __name__=="__main__":main()
