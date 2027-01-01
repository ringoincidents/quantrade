"""F08. Three single-symbol test runs through persistence, replay and owner sheet."""
from datetime import datetime
from decimal import Decimal
import sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import entry_report as sheet
import ui_authenticated as ui
import manual_portfolio as store
import test_manual_portfolio as fixtures
import portfolio_projection as portfolio
from quantrade.workbench import entry_review as intake, local_report as local

def one(t):
    d=local.demo()
    return dict(d,as_of=t,quotes=[],enabled=d["enabled"][:1],targets=d["targets"][:1],approvals=d["approvals"][:1])

def response(day):
    return {"payload":{"symbol":"DEMO_A","status":"OK","from":day,"close":"80"},
        "adjusted":False,"revision":1,"retrieved_at":datetime.fromisoformat("2026-11-27T13:10:00-05:00")}

def series(root):
    rows=[]
    reads=[]
    for n,day in enumerate(["2026-11-27","2026-11-26",None]):
        t="2026-11-28T0"+str(n+6)+":00:00+09:00"
        doc=one(t)
        def reader(symbol,session):
            reads.append((symbol,session.isoformat()))
            if day is None:raise TimeoutError("sensitive")
            return response(day)
        with patch.object(local,"utcnow",return_value=t):
            first=intake.run_fixture_once(root,doc,reader)
            second=intake.run_fixture_once(root,doc,reader)
        db=root/"runs.sqlite3"
        checked=intake.read_latest(db)
        if first!=second or first!=checked:raise AssertionError("readback")
        html=sheet.panel(root/"manual.sqlite",local.instant(t).timestamp())
        with sqlite3.connect(db) as c:
            count=c.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        row=checked["rows"][0]
        rows.append({"run":checked["run_id"],"verified":first==checked,"at":t,"requested":row["session_date"],
                     "observed":row["provider_session"],"finality":row["close_state"],
                     "status":row["status"],"reason":row["reason"],"price":row["price"],
                     "calls":len(reads),"stored":count,"panel":html})
    return rows

class Chain(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)

    def test_three_runs_with_two_dispatches_each(self):
        rows=series(self.root)
        self.assertEqual([r["status"] for r in rows],["REVIEW","BLOCKED","BLOCKED"])
        self.assertEqual([r["reason"] for r in rows[1:]],["CLOSE_RESPONSE_INVALID","CLOSE_SOURCE_UNAVAILABLE"])
        self.assertEqual([r["price"] for r in rows],["80",None,None])
        self.assertEqual([r["observed"] for r in rows],["2026-11-27","2026-11-26",None])
        self.assertEqual([(r["calls"],r["stored"]) for r in rows],[(1,1),(2,2),(3,3)])
        self.assertEqual(len(set(r["run"] for r in rows)),3)
        for r in rows:
            self.assertIn("요청일 2026-11-27",r["panel"])
            self.assertIn("공급일 "+(r["observed"] or "—"),r["panel"])
            self.assertNotIn("sensitive",r["panel"])
        self.assertIn("합성 확정",rows[0]["panel"])
        for r in rows[1:]:
            self.assertIn("이전 검증 입력 수신 2026-11-27T13:10:00-05:00",r["panel"])
            self.assertIn("종가 —",r["panel"])
            self.assertNotIn("종가 80",r["panel"])
        self.assertIn("수신하지 못했습니다",rows[-1]["panel"])

    def test_only_bound_observation_dates(self):
        d=one("2026-11-28T06:00:00+09:00")
        for raw in ["2026-02-31","<token>","20261201",None]:
            with tempfile.TemporaryDirectory() as td:
                row=intake.run(Path(td),d,lambda *_:response(raw))["rows"][0]
                self.assertIsNone(row["provider_session"])
                self.assertIsNone(row["price"])
        q=response("2026-11-22")
        q["payload"]["symbol"]="WRONG"
        self.assertIsNone(intake.run(self.root,d,lambda *_:q)["rows"][0]["provider_session"])
        self.assertEqual(intake.provider_session("KRX:000001",{"OutBlock_1":[{"ISU_CD":"000001","BAS_DD":"20261125"}]}),"2026-11-25")

    def test_replay_mismatch_and_corrupt_export_never_read(self):
        t="2026-11-28T06:00:00+09:00"
        d=one(t)
        def deny(*_):self.fail("unexpected read")
        with self.assertRaises(ValueError):intake.run_fixture_once(self.root,dict(d,mode="MANUAL"),deny)
        intake.run_fixture_once(self.root,d,lambda *_:response("2026-11-27"))
        with self.assertRaises(ValueError):intake.run_fixture_once(self.root,dict(d,approvals=[]),deny)
        with sqlite3.connect(self.root/"runs.sqlite3") as c:c.execute("UPDATE runs SET report='{}'")
        with self.assertRaises((ValueError,KeyError)):intake.run_fixture_once(self.root,d,deny)

    def test_lock_and_older_dispatch_do_not_request_quotes(self):
        t="2026-11-28T07:00:00+09:00"
        def deny(*_):self.fail("unexpected quote fetch")
        intake.run_fixture_once(self.root,one(t),lambda *_:response("2026-11-27"))
        with self.assertRaisesRegex(ValueError,"OLDER_FIXTURE"):
            intake.run_fixture_once(self.root,one("2026-11-28T06:00:00+09:00"),deny)
        lock=self.root/".fixture-dispatch.lock"
        lock.mkdir()
        with self.assertRaises(FileExistsError):intake.run_fixture_once(self.root,one(t),deny)
        self.assertTrue(lock.exists())

    def test_altered_prior_quote_blocks_history(self):
        rows=series(self.root)
        with sqlite3.connect(self.root/"runs.sqlite3") as c:
            c.execute("UPDATE inputs SET hash='corrupt' WHERE kind='quote'")
        html=sheet.panel(self.root/"manual.sqlite",local.instant(rows[-1]["at"]).timestamp())
        self.assertIn("무결성",html)
        self.assertNotIn("DEMO_A",html)

    def test_assets_only_from_valid_owned_snapshot(self):
        p=self.root/"manual.sqlite"
        self.assertIn("미입력",ui.asset_summary(p,False))
        store.append(p,fixtures.sample())
        self.assertIn("29000 KRW",ui.asset_summary(p,False))
        self.assertNotIn("29000",ui.asset_summary(p,True))
        self.assertIn("미설정",ui.asset_summary(None,False))
        with patch.object(ui.manual_office,"read_current",side_effect=ValueError("sensitive")):
            self.assertEqual(ui.asset_summary(p,False),"개인 저장소 접근 또는 검증 실패")

    def test_cash_not_buying_power(self):
        self.assertEqual(portfolio.money({"amount":"20.50","currency":"USD"},"USD"),Decimal("20.50"))
        for data in ({"amount":"3","currency":"KRW"},{"amount":"-1"},{"cashBuyingPower":"999"},{"amount":True}):
            with self.assertRaises(portfolio.Blocked):portfolio.money(data,"USD")
