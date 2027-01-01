"""Synthetic transport and real-reference capture contract; never use network."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantrade.workbench import entry_review as work, local_report as local
from quantrade.workbench.reference_close import ReferenceClose
from quantrade.workbench.reference_attempts import initialize, AttemptBudget, durable_connection


AT=datetime(2026,12,13,2,0,tzinfo=timezone.utc)
DAY=date(2026,12,11)


class ReferenceTransport(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.budget=initialize(td.name)

    def test_rotate_before_dispatch(self):
        self._rotate_store(3, 0)

    def test_rotate_before_acceptance(self):
        self._rotate_store(4, 1)

    def _rotate_store(self, tick, expected):
        ticks, calls = [], []
        original = self.budget.path.with_suffix(".prior")
        def clock():
            ticks.append(1)
            if len(ticks) == tick:
                self.budget.path.rename(original)
                initialize(str(original.parent))
            return AT
        def request(*args):
            calls.append(1)
            return "HTTP_200", {"close": 1}
        reader = ReferenceClose({"XNYS:AAPL":"MASSIVE"}, massive_key="fixture",
                                reference_confirmed=True, budget=self.budget,
                                clock=clock, request=request)
        with self.assertRaisesRegex(ValueError, "^ATTEMPT_STORE_CHANGED$"):
            reader("XNYS:AAPL", DAY, dispatch_check=lambda: True)
        self.assertEqual(len(calls), expected)
        self.assertTrue(original.is_file())

    def test_session_mismatch_stage_with_no_raw_request_data(self):
        before = datetime(2026, 12, 15, 4, 59, 59, tzinfo=timezone.utc)
        after = before + timedelta(seconds=2)
        for label, day, ticks, count in (
            ("BEFORE_RESERVE", DAY - timedelta(days=1), (AT,), 0),
            ("BEFORE_DISPATCH", DAY, (before, before, after), 0),
            ("AFTER_RESPONSE", DAY, (before, before, before, after), 1),
        ):
            with self.subTest(stage=label), tempfile.TemporaryDirectory() as td:
                calls = []
                def request(*args):
                    calls.append(1)
                    return "HTTP_200", {"close": 1}
                reader = ReferenceClose({"XNYS:AAPL": "MASSIVE"}, massive_key="fixture-secret",
                                        reference_confirmed=True, budget=initialize(td),
                                        clock=iter(ticks).__next__, request=request)
                with self.assertLogs("quantrade.workbench.reference_close", level="WARNING") as logs:
                    with self.assertRaisesRegex(ValueError, "^REFERENCE_SESSION_MISMATCH$"):
                        reader("XNYS:AAPL", day, dispatch_check=lambda: True)
                self.assertEqual(calls, [1] * count)
                self.assertEqual([r.getMessage() for r in logs.records],
                                 ["F08_REFERENCE_SESSION_MISMATCH stage=" + label])
                if label != "BEFORE_RESERVE":
                    with self.assertRaisesRegex(ValueError, "REFERENCE_ATTEMPT_LIMIT"):
                        AttemptBudget(td).reserve("XNYS:AAPL", DAY, before)

    def test_fixed_routes_attempts_and_exact_decimal(self):
        calls=[]
        def request(url, header, key):
            calls.append((url,header,key))
            return "HTTP_200", {"close":Decimal("83.25")}
        routes={"KRX:000001":"stk_bydd_trd","XNYS:AAPL":"MASSIVE"}
        a=ReferenceClose(routes,krx_key="fixture-kr",massive_key="fixture-us",
                         reference_confirmed=True,budget=self.budget,request=request,clock=lambda:AT)
        self.assertEqual(calls,[])
        with self.assertRaisesRegex(ValueError,"REFERENCE_SESSION_MISMATCH"):
            a("KRX:000001",DAY-timedelta(days=1))
        with self.assertRaisesRegex(ValueError,"REFERENCE_SCOPE"):
            a("XNYS:IBM",DAY)
        self.assertEqual(calls,[])
        self.assertEqual(a("KRX:000001",DAY,dispatch_check=lambda:True)["endpoint"],"stk_bydd_trd")
        result=a("XNYS:AAPL",DAY,dispatch_check=lambda:True)
        self.assertIs(result["adjusted"],False)
        self.assertEqual(result["payload"]["close"],Decimal("83.25"))
        self.assertEqual(result["retrieved_at"],AT)
        with self.assertRaisesRegex(ValueError,"REFERENCE_ATTEMPT_LIMIT"):
            a("XNYS:AAPL",DAY,dispatch_check=lambda:True)
        self.assertEqual(calls,[
            ("https://data-dbg.krx.co.kr/svc/apis/sto/stk_bydd_trd?basDd=20261211","AUTH_KEY","fixture-kr"),
            ("https://api.massive.com/v1/open-close/AAPL/2026-12-11?adjusted=false","Authorization","Bearer fixture-us")])

    def test_changed_ledger_after_reservation_prevents_dispatch(self):
        calls=[]
        reader=ReferenceClose({"XNYS:AAPL":"MASSIVE"},massive_key="fixture",
                              reference_confirmed=True,budget=self.budget,clock=lambda:AT,
                              request=lambda *args:calls.append(args))
        def replace():
            self.budget.path.rename(self.budget.path.with_name("saved.sqlite3"))
            initialize(self.budget.path.parent)
            return True
        with self.assertRaisesRegex(ValueError,"ATTEMPT_STORE_CHANGED"):
            reader("XNYS:AAPL",DAY,dispatch_check=replace)
        self.assertEqual(calls,[])
        with self.assertRaisesRegex(ValueError,"ATTEMPT_STORE_CHANGED"):
            self.budget.reserve("XNYS:IBM",DAY,AT)

    def test_response_clock_and_session_must_still_match_dispatch(self):
        # New York midnight changes the candidate on a KST workday.
        before=datetime(2026,12,15,4,59,59,tzinfo=timezone.utc)
        for start,end,error in (
                (AT,AT+timedelta(seconds=1),"REFERENCE_CLOCK_REGRESSION"),
                (AT,AT.replace(tzinfo=None),"INVALID_AS_OF"),
                (AT,AT+timedelta(hours=14),"REFERENCE_SESSION_MISMATCH"),
                (before-timedelta(seconds=2),before+timedelta(seconds=1),"REFERENCE_SESSION_MISMATCH")):
            with self.subTest(end=end),tempfile.TemporaryDirectory() as td:
                ticks=iter((start,start,start+timedelta(seconds=2),end))
                calls=[]
                def request(*args):
                    calls.append(1)
                    return "HTTP_200",{"close":1}
                reader=ReferenceClose({"XNYS:AAPL":"MASSIVE"},massive_key="fixture",
                                      reference_confirmed=True,budget=initialize(td),
                                      clock=lambda:next(ticks),request=request)
                with self.assertRaisesRegex(ValueError,error):
                    reader("XNYS:AAPL",DAY,dispatch_check=lambda:True)
                self.assertEqual(calls,[1])
                with self.assertRaisesRegex(ValueError,"REFERENCE_ATTEMPT_LIMIT"):
                    AttemptBudget(td).reserve("XNYS:AAPL",DAY,start)

    def test_confirmation_route_and_failure(self):
        with self.assertRaisesRegex(ValueError,"REFERENCE_CONFIRMATION_REQUIRED"):
            ReferenceClose({"XNYS:AAPL":"MASSIVE"})
        with self.assertRaisesRegex(ValueError,"REFERENCE_ROUTE"):
            ReferenceClose({"KRX:000001":"arbitrary"},reference_confirmed=True)
        calls=[]
        def request(*args):
            calls.append(args)
            return "HTTP_429",None
        a=ReferenceClose({"XNYS:AAPL":"MASSIVE"},massive_key="fixture",
                         reference_confirmed=True,budget=self.budget,request=request,clock=lambda:AT)
        with self.assertRaises(OSError):
            a("XNYS:AAPL",DAY,dispatch_check=lambda:True)
        with self.assertRaisesRegex(ValueError,"REFERENCE_ATTEMPT_LIMIT"):
            a("XNYS:AAPL",DAY,dispatch_check=lambda:True)
        self.assertEqual(len(calls),1)


class ReferenceCapture(unittest.TestCase):
    def test_pre_dispatch_failure_preserves_legacy_row_and_emits_stage(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = local.demo()
            target = dict(doc["targets"][0], instrument="KRX:000001", currency="KRW")
            approval = dict(doc["approvals"][0], operator="owner-fixture", target_hash=local.digest(target))
            doc.update(mode="MANUAL", targets=[target], approvals=[approval],
                       enabled=["KRX:000001"], quotes=[],
                       expected_sessions={"KRX": {"session_date": DAY.isoformat(),
                                                  "close_at": "2026-12-11T15:30:00+09:00"}})
            at = datetime.fromisoformat("2026-12-11T19:45:00+09:00")
            calls = []
            source = ReferenceClose({"KRX:000001": "stk_bydd_trd"}, krx_key="fixture-secret",
                                    reference_confirmed=True, budget=initialize(root),
                                    clock=lambda: at, request=lambda *a: calls.append(1))
            with patch.object(local, "utcnow", side_effect=lambda: at.isoformat()):
                local.record_local_approval(root, target, approval["operator"])
                at += timedelta(seconds=1)
                with self.assertLogs("quantrade.workbench.reference_close", level="WARNING") as logs:
                    result = work.run(root, doc, source, reference_confirmed=True, capture_reference=True)
            self.assertEqual(calls, [])
            self.assertEqual([r.getMessage() for r in logs.records],
                             ["F08_REFERENCE_SESSION_MISMATCH stage=BEFORE_RESERVE"])
            self.assertEqual(work.read_latest(root / "runs.sqlite3"), result)
            row = result["rows"][0]
            self.assertEqual((row["status"], row["reason"]), ("BLOCKED", "CLOSE_RESPONSE_INVALID"))

    def test_approval_before_request_and_observed_as_of_after_request(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            doc=local.demo()
            target=dict(doc["targets"][0],instrument="KRX:000001",currency="KRW")
            approval=dict(doc["approvals"][0],operator="owner-fixture",target_hash=local.digest(target))
            doc.update(mode="MANUAL",targets=[target],approvals=[approval],
                       enabled=["KRX:000001"],quotes=[],
                       expected_sessions={"KRX":{"session_date":DAY.isoformat(),
                                                  "close_at":"2026-12-11T15:30:00+09:00"}})
            now=[AT]
            calls=[]
            def request(*args):
                calls.append(args)
                now[0]+=timedelta(seconds=2)
                return "HTTP_200",{"OutBlock_1":[{"ISU_CD":"000001","BAS_DD":"20261211",
                                                "TDD_CLSPRC":"80"}]}
            adapter=ReferenceClose({"KRX:000001":"stk_bydd_trd"},krx_key="fixture-kr",
                                   reference_confirmed=True,budget=initialize(root),request=request,clock=lambda:now[0])
            with patch.object(local,"utcnow",side_effect=lambda:now[0].isoformat()):
                missing=work.run(root,doc,adapter,reference_confirmed=True,capture_reference=True)
                self.assertEqual(missing["rows"][0]["reason"],"LOCAL_RECORD_NOT_FOUND")
                self.assertEqual(calls,[])
                local.record_local_approval(root,target,approval["operator"])
                now[0]+=timedelta(seconds=1)
                result=work.run(root,doc,adapter,reference_confirmed=True,capture_reference=True)
            self.assertEqual(len(calls),1)
            self.assertEqual(result["as_of"],(AT+timedelta(seconds=3)).isoformat())
            row=result["rows"][0]
            self.assertEqual((row["status"],row["reason"],row["reference_price"]),
                             ("BLOCKED","QUOTE_NOT_FINAL","80"))
            self.assertEqual(work.read_latest(root/"runs.sqlite3"),result)
            self.assertNotIn("fixture-kr",(root/"runs.sqlite3").read_bytes().decode("latin1"))

    def test_expiry_or_scheduled_revocation_between_reads(self):
        for change in ("expiry","revocation"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as td:
                root=Path(td)
                doc=local.demo()
                now=[AT]
                boundary=(AT+timedelta(seconds=1)).isoformat()
                targets=[]
                approvals=[]
                for i, original in enumerate(doc["targets"][:2],1):
                    target=dict(original,instrument="KRX:"+str(i).zfill(6),currency="KRW")
                    if change=="expiry":
                        target["expires_at"]=boundary
                    targets.append(target)
                    approvals.append(dict(ref=target["approval_ref"],operator="owner-fixture",
                                          target_hash=local.digest(target),approved_at=target["approved_at"]))
                doc.update(mode="MANUAL",targets=targets,approvals=approvals,
                           enabled=[x["instrument"] for x in targets],quotes=[],
                           expected_sessions={"KRX":{"session_date":DAY.isoformat(),
                                                       "close_at":"2026-12-11T15:30:00+09:00"}})
                if change=="revocation":
                    doc["revocations"]=[dict(ref="scheduled-revocation",operator="owner-fixture",
                        target_hash=local.digest(targets[1]),revoked_at=boundary)]
                calls=[]
                def read(instrument,session):
                    calls.append(instrument)
                    now[0]+=timedelta(seconds=2)
                    return dict(payload={"OutBlock_1":[{"ISU_CD":instrument.split(":")[1],
                                "BAS_DD":"20261211","TDD_CLSPRC":"80"}]},
                                endpoint="stk_bydd_trd",revision=1,retrieved_at=now[0])
                with patch.object(local,"utcnow",side_effect=lambda:now[0].isoformat()):
                    for target in targets:
                        local.record_local_approval(root,target,"owner-fixture")
                    result=work.run(root,doc,read,reference_confirmed=True,capture_reference=True)
                self.assertEqual(calls,["KRX:000001"])
                rows={r["instrument"]:r for r in result["rows"]}
                self.assertEqual(rows["KRX:000002"]["reason"],"TARGET_NOT_CURRENT")
                self.assertTrue(all(r["status"]=="BLOCKED" for r in rows.values()))
                self.assertEqual(work.read_latest(root/"runs.sqlite3"),result)


class DurableAttempts(unittest.TestCase):
    def test_restart_and_uncertain_failure_consume_slot(self):
        with tempfile.TemporaryDirectory() as td:
            budget=initialize(td)
            calls=[]
            def request(*args):
                calls.append(args)
                raise TimeoutError("uncertain")
            def adapter(symbol):
                return ReferenceClose({symbol:"MASSIVE"},massive_key="fixture",
                                      reference_confirmed=True,budget=AttemptBudget(td),
                                      request=request,clock=lambda:AT)
            with self.assertRaises(TimeoutError):
                adapter("XNYS:AAPL")("XNYS:AAPL",DAY,dispatch_check=lambda:True)
            for symbol in ("XNYS:AAPL","XNAS:AAPL"):
                with self.assertRaisesRegex(ValueError,"REFERENCE_ATTEMPT_LIMIT"):
                    adapter(symbol)(symbol,DAY,dispatch_check=lambda:True)
            self.assertEqual(len(calls),1)
            with self.assertRaises(FileExistsError):
                initialize(td)
            budget.reserve("KRX:000001",DAY,AT)
            budget.reserve("XNYS:IBM",DAY,AT)
            with self.assertRaisesRegex(ValueError,"REFERENCE_ATTEMPT_LIMIT"):
                budget.reserve("XNYS:SPY",DAY,AT)
            with self.assertRaisesRegex(ValueError,"ATTEMPT_CLOCK_REGRESSION"):
                budget.reserve("XNYS:SPY",DAY,AT-timedelta(seconds=1))

    def test_competing_reservations(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        with tempfile.TemporaryDirectory() as td:
            initialize(td)
            barrier=Barrier(2)
            def reserve():
                budget=AttemptBudget(td)
                barrier.wait(timeout=5)
                try:
                    budget.reserve("XNYS:IBM",DAY,AT)
                    return "reserved"
                except ValueError as e:
                    return str(e)
            with ThreadPoolExecutor(max_workers=2) as pool:
                tasks=[pool.submit(reserve) for _ in range(2)]
                self.assertCountEqual([x.result(timeout=5) for x in tasks],
                                      ["reserved","REFERENCE_ATTEMPT_LIMIT"])

    def test_missing_store_never_recreated(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                AttemptBudget(td)
            self.assertEqual(list(Path(td).iterdir()),[])
            with self.assertRaisesRegex(ValueError,"DURABLE_ATTEMPT_BUDGET_REQUIRED"):
                ReferenceClose({"XNYS:AAPL":"MASSIVE"},reference_confirmed=True)


    def test_delete_extra_durability_and_wrong_journal_rejected(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as td:
            budget=initialize(td)
            with closing(sqlite3.connect(budget.path)) as con:
                durable_connection(con)
                self.assertEqual(con.execute("PRAGMA journal_mode").fetchone(),("delete",))
                self.assertEqual(con.execute("PRAGMA synchronous").fetchone(),(3,))
                self.assertEqual(con.execute("PRAGMA journal_mode=WAL").fetchone(),("wal",))
            calls=[]
            a=ReferenceClose({"XNYS:AAPL":"MASSIVE"},massive_key="fixture",
                             reference_confirmed=True,budget=budget,clock=lambda:AT,
                             request=lambda *args:calls.append(args))
            with self.assertRaisesRegex(ValueError,"ATTEMPT_JOURNAL_MODE"):
                a("XNYS:AAPL",DAY,dispatch_check=lambda:True)
            self.assertEqual(calls,[])

    def test_expiry_or_revocation_during_reservation_consumes_without_dispatch(self):
        for change in ("expiry","revocation"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as td:
                root=Path(td)
                doc=local.demo()
                now=[AT]
                boundary=(AT+timedelta(seconds=1)).isoformat()
                target=dict(doc["targets"][0],instrument="KRX:000001",currency="KRW")
                if change=="expiry":
                    target["expires_at"]=boundary
                approval=dict(ref=target["approval_ref"],operator="owner-fixture",
                              target_hash=local.digest(target),approved_at=target["approved_at"])
                doc.update(mode="MANUAL",targets=[target],approvals=[approval],
                           enabled=[target["instrument"]],quotes=[],
                           expected_sessions={"KRX":{"session_date":DAY.isoformat(),
                                                      "close_at":"2026-12-11T15:30:00+09:00"}})
                if change=="revocation":
                    doc["revocations"]=[dict(ref="scheduled-revocation",operator="owner-fixture",
                        target_hash=local.digest(target),revoked_at=boundary)]
                budget=initialize(root)
                reserve=budget.reserve
                def delayed(*args):
                    reserve(*args)
                    now[0]+=timedelta(seconds=2)
                calls=[]
                adapter=ReferenceClose({"KRX:000001":"stk_bydd_trd"},krx_key="fixture",
                    reference_confirmed=True,budget=budget,clock=lambda:now[0],
                    request=lambda *args:calls.append(args))
                with patch.object(local,"utcnow",side_effect=lambda:now[0].isoformat()):
                    local.record_local_approval(root,target,"owner-fixture")
                    with patch.object(budget,"reserve",side_effect=delayed):
                        result=work.run(root,doc,adapter,reference_confirmed=True,capture_reference=True)
                self.assertEqual(calls,[])
                self.assertEqual(result["rows"][0]["reason"],"TARGET_NOT_CURRENT")
                with self.assertRaisesRegex(ValueError,"REFERENCE_ATTEMPT_LIMIT"):
                    AttemptBudget(root).reserve(target["instrument"],DAY,now[0])
                self.assertEqual(work.read_latest(root/"runs.sqlite3"),result)

    def test_dispatch_guard_required(self):
        with tempfile.TemporaryDirectory() as td:
            budget=initialize(td)
            calls=[]
            adapter=ReferenceClose({"XNYS:AAPL":"MASSIVE"},massive_key="fixture",
                reference_confirmed=True,budget=budget,clock=lambda:AT,
                request=lambda *args:calls.append(args))
            with self.assertRaisesRegex(ValueError,"REFERENCE_DISPATCH_CHECK_REQUIRED"):
                adapter("XNYS:AAPL",DAY)
            self.assertEqual(calls,[])
            budget.reserve("XNYS:AAPL",DAY,AT)
