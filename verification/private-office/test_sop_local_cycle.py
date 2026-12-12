import unittest,tempfile
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import Mock
from quantrade.institutional.service import InstitutionalKernel
from quantrade.institutional.organization import OrganizationRuntime
import sop_local_cycle as c
import broker_daily_work as daily
from price_packet import pack,LABELS

class LocalCycleTest(unittest.TestCase):
    def test_actual_reference_projection_uses_transferred_price(self):
        at=datetime.fromisoformat("2026-12-08T10:30:00+00:00")
        price=pack({k:{"state":"KEY_MISSING"} for k in LABELS},at,
            {"DGS2":{"state":"OBSERVED","date":"2026-12-07","value":4.0},
             "DGS10":{"state":"OBSERVED","date":"2026-12-07","value":4.5},
             "DEXKOUS":{"state":"UNAVAILABLE"}})
        envelope={"schema":"QT-DAILY-REFERENCE-TRANSFER-v1","fundamental":None,
            "price_reference":price,"decision_authorized":False,"order_authorized":False}
        a=daily.market_assessment((1,"a"*64,envelope))
        self.assertEqual(a["facts"]["MARKET:US"]["yield_10y_2y_bp"],50)
        self.assertEqual(a["verified_daily_cells"],0)
        self.assertFalse(a["decision_authorized"])
    def test_v2_archive_partial_recomputes_reference_only(self):
        import os,json
        from datetime import date,timedelta
        from unittest.mock import patch
        from daily_pull import archive,archive_root,canonical,envelope_v2,validate_v2,legacy_archive_report,envelope
        from price_packet import pack_short
        from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED
        at=datetime(2026,12,7,10,30,tzinfo=timezone.utc)
        core=pack({k:{"state":"VALIDATION_BLOCKED"} for k in LABELS},at)
        dates=[date(2026,12,4)-timedelta(days=i) for i in range(100)]
        first=[x for x in dates if x.weekday()<5 and x not in ANNUAL_US_CLOSED][60].isoformat()
        sf={"close":100.,"return20":.1,"return60":.2,"volatility20":.3,"drawdown60":-.1}
        row={"state":"OBSERVED_SHORT_FEATURES","bars":61,"first":first,"last":"2026-12-04","features":sf,"long_blocker":"LONG_SESSION_COVERAGE"}
        partial=pack_short({"MASSIVE_SPY":row,"MASSIVE_AAPL":{**row,"features":{**sf,"return20":.21}}},core)
        report={"price_reference":core,"price_partial_reference":partial}
        obj=envelope_v2(report,at)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"legacy";root.mkdir(mode=0o700)
            v2=archive_root(root,2);v2.mkdir(mode=0o700)
            raw=canonical(obj);sha,status=archive(v2,raw)
            self.assertEqual(status,"ARCHIVED")
            self.assertEqual(archive(v2,raw),(sha,"ALREADY_PRESENT"))
            self.assertEqual(list(root.glob("*.json")),[])
            p=v2/(sha+".json");os.utime(p,(at.timestamp(),at.timestamp()))
            r=daily.market_assessment((int(at.timestamp()*1e9),sha,json.loads(p.read_bytes())))
            self.assertEqual(r["reference_cells"],4)
            self.assertEqual(r["verified_daily_cells"],0)
            self.assertAlmostEqual(r["facts"]["US:AAPL"]["relative_spy20_pct"],10)
            self.assertFalse(r["order_authorized"])
            self.assertNotIn("above_sma200",r["facts"]["US:AAPL"])
            with patch.object(daily,"PUBLIC",root),patch.dict(os.environ,{"QT_DAILY_REFERENCE_V2_ENABLED":"0"}):
                self.assertEqual(daily.public_root(),root)
                self.assertIsNone(daily.public_today("2026-12-07"))
            with patch.object(daily,"PUBLIC",root),patch.dict(os.environ,{"QT_DAILY_REFERENCE_V2_ENABLED":"1"}):
                self.assertEqual(daily.public_root(),v2)
                if os.getuid()==0:self.assertEqual(daily.public_today("2026-12-07")[1],sha)
        legacy=envelope(legacy_archive_report(report))
        self.assertNotIn("price_partial_reference",legacy)
        for change in ({"order_authorized":True},{"price_reference":None},{"price_partial_reference":{**partial,"captured_at":"invalid"}}):
            with self.assertRaises(ValueError):validate_v2({**obj,**change},at)
    def test_historical_market_lookup_cross_version_without_active_fallback(self):
        import os
        from datetime import timedelta
        from unittest.mock import patch
        from daily_pull import archive,archive_root,canonical,envelope,envelope_v2
        from test_daily_reference_v2_client import fixture,AT
        if os.getuid()!=0:self.skipTest("production reader requires root-owned archives")
        report=fixture()
        at=AT
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"legacy";root.mkdir(mode=0o700)
            v2=archive_root(root,2);v2.mkdir(mode=0o700)
            old=canonical(envelope({"price_reference":report["price_reference"]}))
            new=canonical(envelope_v2(report,at))
            hashes=[]
            for folder,raw in ((root,old),(v2,new)):
                sha,_=archive(folder,raw);hashes.append(sha)
                os.utime(folder/(sha+".json"),(at.timestamp(),at.timestamp()))
            a,b=hashes
            with patch.object(daily,"PUBLIC",root):
                for flag,active in (("0",a),("1",b)):
                    with patch.dict(os.environ,{"QT_DAILY_REFERENCE_V2_ENABLED":flag}):
                        self.assertEqual(daily.public_today("2026-12-07")[1],active)
                        for sha in hashes:
                            self.assertEqual(daily.historical_public_reference(sha,"2026-12-07",at)[1],sha)
                        for sha,day,cutoff in (("0"*64,"2026-12-07",at),(a,"2026-12-06",at),
                            (b,"2026-12-07",at-timedelta(seconds=1)),("../bad","2026-12-07",at)):
                            with self.assertRaises(ValueError):daily.historical_public_reference(sha,day,cutoff)
                # Misplaced bytes in the wrong version root never constitute fallback.
                wrong=root/(b+".json");wrong.write_bytes(new);wrong.chmod(0o600)
                os.utime(wrong,(at.timestamp(),at.timestamp()))
                with self.assertRaises(ValueError):daily.historical_public_reference(b,"2026-12-07",at)
                wrong.unlink();wrong.symlink_to(v2/(b+".json"))
                with self.assertRaises(OSError):daily.historical_public_reference(b,"2026-12-07",at)
                wrong.unlink()
                # Mode/contents drift on the exact stored record must fail closed.
                p=v2/(b+".json");p.chmod(0o644)
                with self.assertRaises(ValueError):daily.historical_public_reference(b,"2026-12-07",at)
                p.chmod(0o600);p.write_bytes(new+b" ")
                with self.assertRaises(ValueError):daily.historical_public_reference(b,"2026-12-07",at)
    def test_local_cycle_never_invents_account_or_market(self):
        now=datetime.fromisoformat("2026-12-08T19:55:00+09:00")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            k=InstitutionalKernel()
            try:
                org=OrganizationRuntime(k);run=Mock();attach=Mock();market=Mock(return_value=None)
                a=c.cycle(org,now,run_daily=run,archive_dir=root,attach=attach,market_today=market,clock=lambda:now)
                self.assertEqual(a["reference_analysis"],"AWAIT_ACTUAL_ACCOUNT_AND_PORTFOLIO")
                run.assert_not_called();attach.assert_not_called()
                for name in ("2026-12-08.json","portfolio-2026-12-08.json"):(root/name).touch()
                a=c.cycle(org,now,run_daily=run,archive_dir=root,attach=attach,market_today=market,clock=lambda:now)
                self.assertEqual(a["reference_analysis"],"AWAIT_PUBLIC_ARCHIVE")
                run.assert_not_called()
                market.return_value=(1,"a"*64,{})
                a=c.cycle(org,now,run_daily=run,archive_dir=root,attach=attach,market_today=market,clock=lambda:now)
                run.assert_called_once()
                self.assertEqual(a["reference_analysis"],"LOCAL_REFERENCE_ANALYZED")
                self.assertEqual(a["verified_completed"],0)
                self.assertFalse(a["order_authorized"])
                self.assertTrue(k.verify_ledger_chain())
            finally:k.close()

    def test_scope_uses_holdings_not_fixed_sample_and_stress_is_securities_only(self):
        from reference_assessment import assessment
        from local_department_review import build
        a=assessment({},held_issuers=["US:NEW","KRX:123456","US:NEW"])
        self.assertEqual(a["required_cells"],99)
        self.assertEqual(a["issuer_count"],2)
        self.assertEqual(a["reference_cells"],0)
        self.assertEqual({x["subject"] for x in a["cells"] if x["scope"]=="ISSUER"},{"US:NEW","KRX:123456"})
        broker={"finished_at":"2026-12-08T10:35:00+00:00","qualification":"SEQUENTIAL_NOT_ATOMIC",
                "accounts":[{"holdings":[{"currency":"USD","quantity":"2","market_value":"100","unrealized_pnl":"10"}]}]}
        port={"securities_value_krw":None,"top3_securities_weight_fraction":None,"hhi_securities":None}
        r=build(broker,port,a,[],{}, {})
        self.assertEqual(len(r),15)
        self.assertEqual(r["RISK"]["facts"]["securities_stress_native"]["USD"]["20"],"-20")
        self.assertIsNone(r["RISK"]["facts"]["actual_nav_stress"])
        self.assertEqual(r["PERF"]["facts"]["unrealized_pnl_native"]["USD"],"10")
        self.assertEqual(r["IC"]["state"],"BLOCKED")
        self.assertTrue(all(not x["accepted"] and not x["order_authorized"] for x in r.values()))

    def test_inventory_movement_not_performance(self):
        from local_department_review import compare_observed_securities
        from decimal import Decimal
        def snap(at,positions):
            return {"finished_at":at,"source":"TOSS_REST","accounts":[{"holdings":[
                {"currency":"USD","symbol":symbol,"quantity":q,"market_value":v}
                for symbol,q,v in positions]}]}
        p=snap("2026-12-08T10:35:00+00:00",[("A","2","100"),("B","1","20")])
        n=snap("2026-12-09T10:35:00+00:00",[("A","3","180"),("C","1","40")])
        r=compare_observed_securities(p,n);rows={x["symbol"]:x for x in r["positions"]}
        self.assertEqual(Decimal(rows["A"]["mark_effect_native"]),Decimal(20))
        self.assertEqual(Decimal(rows["A"]["quantity_effect_native"]),Decimal(60))
        self.assertIsNone(rows["B"]["mark_effect_native"])
        self.assertIsNone(rows["C"]["quantity_effect_native"])
        self.assertIsNone(r["total_return"])
        self.assertFalse(r["account_scope_reconciled"])
        with self.assertRaises(ValueError):compare_observed_securities(n,p)

    def test_due_runner_executes_reference_not_backdated_or_accepted(self):
        from sop_due_runner import run
        from quantrade.institutional.sop_schedule import KST
        import json
        now=datetime.fromisoformat("2026-12-08T21:31:00+09:00")
        k=InstitutionalKernel()
        try:
            org=OrganizationRuntime(k)
            loader=Mock(return_value=(None,None))
            r=run(org,now,input_loader=loader)
            loader.assert_called_once_with(now)
            self.assertGreater(r["new_attempts"],0)
            self.assertGreater(r["missed_window"],0)
            self.assertEqual(r["accepted"],0)
            rows=[json.loads(x[0]) for x in k.conn.execute("SELECT metadata_json FROM artifacts WHERE artifact_type='SOP_REFERENCE_ATTEMPT'")]
            us=next(x for x in rows if x["sop_key"]=="SOP04:PRECHECK:XNYS:2026-12-08")
            self.assertEqual(us["state"],"BLOCKED")
            self.assertIn("event_calendar",us["missing"])
            self.assertEqual(us["checked_at"],now.isoformat())
            self.assertTrue(all(not x["decision_authorized"] and not x["handoff_accepted"] for x in rows))
            self.assertTrue(all(not x["facts"] for x in rows if x["state"]=="MISSED_WINDOW"))
            self.assertEqual(run(org,now,input_loader=loader)["new_attempts"],0)
            self.assertTrue(k.verify_ledger_chain())
        finally:k.close()

    def test_due_runner_uses_dated_actual_market_reference(self):
        from sop_due_runner import run
        import json
        now=datetime.fromisoformat("2026-12-08T21:31:00+09:00")
        at=datetime.fromisoformat("2026-12-08T10:30:00+00:00")
        price=pack({k:{"state":"KEY_MISSING"} for k in LABELS},at,
            {"DGS2":{"state":"OBSERVED","date":"2026-12-07","value":4.0},
             "DGS10":{"state":"OBSERVED","date":"2026-12-07","value":4.5},
             "DEXKOUS":{"state":"UNAVAILABLE"}})
        envelope={"schema":"QT-DAILY-REFERENCE-TRANSFER-v1","fundamental":None,
            "price_reference":price,"decision_authorized":False,"order_authorized":False}
        k=InstitutionalKernel()
        try:
            org=OrganizationRuntime(k)
            run(org,now,input_loader=lambda _: (None,(int(at.timestamp()*1e9),"a"*64,envelope)))
            rows=[json.loads(x[0]) for x in k.conn.execute("SELECT metadata_json FROM artifacts WHERE artifact_type='SOP_REFERENCE_ATTEMPT'")]
            us=next(x for x in rows if x["sop_key"]=="SOP04:PRECHECK:XNYS:2026-12-08")
            self.assertEqual(us["state"],"PARTIAL_REFERENCE")
            self.assertEqual(us["facts"]["reference_output"]["market_facts"]["MARKET:US"]["yield_10y_2y_bp"],50)
            self.assertEqual(us["evidence"]["market"],"a"*64)
            self.assertIn("event_calendar",us["missing"])
            self.assertFalse(us["handoff_accepted"])
        finally:k.close()

    def test_archive_written_after_as_of(self):
        # Same snapshot and bar timestamps can predate the actual local receipt.
        from unittest.mock import patch
        import os
        cutoff = datetime(2026, 1, 2, tzinfo=timezone.utc)
        packet = dict(rows=[], observed_at=cutoff.isoformat(), schema="QT-HELD-CANDLES-v1",
                      broker_sha256="fixture", order_authorized=False, decision_authorized=False,
                      finality_verified=False)
        broker = {"sha256":"fixture","observation":{"finished_at":cutoff.isoformat(),"accounts":[]}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily.a, "ROOT", Path(tmp)), \
             patch.object(daily, "read_private", return_value={"candles":packet,"sha256":"fixture"}):
            path = Path(tmp)/"held-candles-2026-01-02.json"
            path.touch()
            os.utime(path, (cutoff.timestamp()+1, cutoff.timestamp()+1))
            with self.assertRaises(ValueError):
                daily.read_extensions("2026-01-02",broker,as_of=cutoff)
            result = daily.read_extensions("2026-01-02",broker,as_of=cutoff.replace(second=1))
            self.assertEqual(result["candles"]["reference"]["rows"], [])

    def test_order_quantity_reference_reaches_departments_and_blocks_without_opening(self):
        from test_ordinary_quantity_review import snapshot, stamp
        current = {"observation":snapshot(11,"3","5"), "sha256":"fixture"}
        previous = {"observation":snapshot(10,"3","5"), "sha256":"opening"}
        report = {"read_extensions":{}, "departmental_outputs":{r:{"facts":{}} for r in ("EXEC","PERF","RISK")}}
        as_of = datetime.fromisoformat(stamp(11,"10"))
        daily.attach_quantity_review(report,None,current,as_of=as_of)
        for dept in report["departmental_outputs"].values():
            self.assertEqual(dept["facts"]["quantity_comparison"]["reason"],"OPENING_SNAPSHOT_MISSING")
        daily.attach_quantity_review(report,previous,current,as_of=as_of)
        self.assertIsNotNone(report["inventory_movement"])
        self.assertEqual(report["departmental_outputs"]["PERF"]["facts"]["quantity_comparison"]["reason"],
                         "ORDER_ARCHIVE_MISSING")
        with self.assertRaises(ValueError):
            daily.attach_quantity_review(report,previous,current,as_of=datetime.fromisoformat(stamp(11,"00")))

    def test_quantity_review_from_local_order_archive_at_receipt(self):
        import os
        from hashlib import sha256
        from unittest.mock import patch
        from test_ordinary_quantity_review import snapshot, stamp
        previous = {"sha256":"previous", "observation":snapshot(10,"0","7")}
        current = {"sha256":"current", "observation":snapshot(11,"3","7")}
        at = datetime.fromisoformat(stamp(11,"05"))
        row = {"order_sha256":"a"*64, "status":"FILLED", "quantity":"3", "filled_quantity":"3",
               "currency":"USD", "side":"BUY", "symbol":"TEST",
               "ordered_at":stamp(10,"30"), "filled_at":stamp(10,"31")}
        account = {"snapshot_account_index":1, "OPEN":{"state":"COMPLETE_QUERY","orders":[]},
                   "CLOSED":{"state":"COMPLETE_QUERY","orders":[row]}}
        packet = {"schema":"QT-ORDINARY-ORDER-OBSERVATION-v1","broker_sha256":"current",
                  "observed_at":at.isoformat(), "accounts":[account],
                  "ordinary_open_scope_complete":True,"closed_window_complete":True,
                  "closed_window_basis":"orderedAt KST","closed_from":"2026-12-04","closed_to":"2026-12-11",
                  "conditional_orders_verified":False,"cash_reconciled":False,
                  "decision_authorized":False,"order_authorized":False}
        digest = sha256(daily.a.canon(packet)).hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily.a,"ROOT",Path(tmp)), \
             patch.object(daily.a,"private_file",side_effect=lambda path:path):
            path = Path(tmp)/"ordinary-orders-2026-12-11.json"
            path.write_bytes(daily.a.canon({"orders":packet, "sha256":digest}))
            os.utime(path, (at.timestamp()+1,at.timestamp()+1))
            with self.assertRaises(ValueError):
                daily.read_extensions("2026-12-11",current,as_of=at)
            receipt = at.replace(second=1)
            extensions = daily.read_extensions("2026-12-11",current,as_of=receipt)
            report = {"read_extensions":extensions, "departmental_outputs":{r:{"facts":{}} for r in ("EXEC","PERF","RISK")}}
            daily.attach_quantity_review(report,previous,current,as_of=receipt)
            for role in ("EXEC","PERF","RISK"):
                comparison = report["departmental_outputs"][role]["facts"]["quantity_comparison"]
                self.assertEqual(comparison["state"],"QUANTITY_REFERENCE_ONLY")
                self.assertIsNone(comparison["realized_pnl"])
            self.assertEqual(report["departmental_outputs"]["EXEC"]["facts"]["quantity_comparison"]["orders_sha256"],digest)
            path.write_bytes(daily.a.canon({"orders":packet, "sha256":"0"*64}))
            with self.assertRaises(ValueError):
                daily.read_extensions("2026-12-11",current,as_of=receipt)

    def test_read_only_extensions_provider_contract(self):
        from held_candles import parse_page,features
        from ordinary_order_read import parse_page as order_page
        now=datetime.fromisoformat("2026-12-08T10:35:00+00:00")
        data={"candles":[{"timestamp":"2026-12-08T00:00:00+09:00","currency":"USD",
                         "openPrice":"100","highPrice":"102","lowPrice":"99","closePrice":"101","volume":"1000"}],
              "nextBefore":None}
        rows,cursor=parse_page(data,"USD",now)
        self.assertEqual(rows[0]["close"],"101");self.assertIsNone(cursor)
        result=features({"observed_at":now.isoformat(),"rows":[{"currency":"USD","symbol":"AAPL","daily":rows,"minute":[],"state":"OBSERVED_REFERENCE"}]})
        self.assertEqual(result["rows"][0]["frames"]["daily"]["close"],101)
        self.assertIsNone(result["rows"][0]["frames"]["daily"]["sma"]["200"])
        with self.assertRaises(ValueError):parse_page(data,"KRW",now)
        order={"orderId":"fixture-order","symbol":"AAPL","side":"BUY","status":"PARTIAL_FILLED",
               "currency":"USD","quantity":"10","price":"100","orderAmount":None,
               "orderedAt":"2026-12-08T08:00:00+09:00",
               "execution":{"filledQuantity":"2","filledAmount":"200","commission":"1","tax":"0","filledAt":"2026-12-08T08:01:00+09:00"}}
        p,cursor=order_page({"orders":[order],"hasNext":False,"nextCursor":None},"OPEN",now)
        self.assertEqual(p[0]["filled_quantity"],"2")
        self.assertNotIn("orderId",p[0]);self.assertNotIn("fixture-order",str(p))
        with self.assertRaises(ValueError):order_page({"orders":[order],"hasNext":True,"nextCursor":"x"},"OPEN",now)


    def test_status_v2_projects_only_bound_attempt_metadata(self):
        from sop_due_runner import run
        from sop_status_publish import attempts
        import json
        now=datetime.fromisoformat("2026-12-08T21:31:00+09:00")
        k=InstitutionalKernel()
        try:
            run(OrganizationRuntime(k),now,input_loader=Mock(return_value=(None,None)))
            projected=attempts(k.conn,int(now.timestamp()))
            self.assertGreater(len(projected),0)
            self.assertLessEqual(len(projected),20)
            self.assertTrue(all(set(x)=={"role","state","checked_at"} for x in projected))
            self.assertTrue(all(x["state"] in {"BLOCKED","MISSED_WINDOW"} for x in projected))
            with k.conn:
                k.conn.execute("UPDATE artifacts SET metadata_json=json_set(metadata_json,'$.state','PARTIAL_REFERENCE') WHERE artifact_type='SOP_REFERENCE_ATTEMPT'")
            with self.assertRaises(ValueError):
                attempts(k.conn,int(now.timestamp()))
        finally:k.close()


    def test_report_summary_redacts_private_fields_and_rejects_authority(self):
        from sop_status_publish import report_summary
        import sop_status_transport as s
        at=datetime.fromisoformat("2026-12-11T19:55:00+09:00")
        now=int(at.timestamp())
        base={"schema":s.SCHEMA,"generated_at":now,"report_at":now,"issuer_count":1,"reference_cells":0,"required_cells":1,
              "roles":{r:"BLOCKED" for r in s.ROLES},"attempt_count":0,"accepted":0,"order_authorized":False}
        row=lambda:{"state":"BLOCKED","facts":{"snapshot_at":at.isoformat(),"secret":"PRIVATE_HOLDING"},"missing":["CASH","PRIVATE_CODE",{"subject":"PRIVATE_SYMBOL"}],
                    "accepted":False,"independent_review":False,"decision_authorized":False,"order_authorized":False}
        report={"schema":"QT-LOCAL-DAILY-WORK-v1","date":"2026-12-11","state":"REFERENCE_ONLY_BLOCKED_DECISION",
                "market_sha256":"a"*64,"positions":[{"symbol":"PRIVATE_SYMBOL","value":"98765"}],"blockers":["CASH_NAV_UNRECONCILED"],
                "departmental_outputs":{r:row() for r in s.ROLES},"decision_authorized":False,"order_authorized":False}
        summary=report_summary(report,base)
        self.assertEqual(summary["departments"]["CLI"]["missing"],{"codes":["CASH"],"other_count":2})
        self.assertNotIn("PRIVATE",str(summary))
        self.assertNotIn("98765",str(summary))
        report["departmental_outputs"]["IC"]["accepted"]=True
        with self.assertRaises(ValueError):report_summary(report,base)


    def test_execution_records_real_ledger_boundaries_and_failures(self):
        from sop_due_runner import run
        from sop_status_publish import execution_rows
        import time
        now=datetime.fromisoformat("2026-12-08T21:31:00+09:00")
        for fails in (False,True):
            k=InstitutionalKernel()
            try:
                org=OrganizationRuntime(k)
                loader=Mock(side_effect=ValueError("private error")) if fails else Mock(return_value=(None,None))
                if fails:
                    result=run(org,now,input_loader=loader,track_execution=True)
                    self.assertTrue(result["input_failed"])
                    self.assertGreater(result["deferred_input_failure"],0)
                    self.assertGreater(result["missed_window"],0)
                    loader.assert_called_once_with(now)
                else:run(org,now,input_loader=loader,track_execution=True)
                rows=execution_rows(k.conn,int(time.time()))
                self.assertGreater(len(rows),0)
                self.assertTrue(all(x["state"]==("FAILED" if fails else "BLOCKED") for x in rows))
                self.assertTrue(all(x["ended_at"]>=x["started_at"] for x in rows))
                self.assertTrue(all(set(x)=={"role","state","started_at","ended_at"} for x in rows))
                self.assertTrue(k.verify_ledger_chain())
            finally:k.close()


    def test_projection_rejects_one_poison_row_without_hiding_gap(self):
        from sop_due_runner import run
        from sop_status_publish import attempts,execution_rows,verify_projection_ledger
        import time
        now=datetime.fromisoformat("2026-12-08T21:31:00+09:00")
        k=InstitutionalKernel()
        try:
            run(OrganizationRuntime(k),now,input_loader=Mock(return_value=(None,None)),track_execution=True)
            before=attempts(k.conn,int(now.timestamp()))
            before_exec=execution_rows(k.conn,int(time.time()))
            self.assertGreater(len(before_exec),0)
            self.assertGreater(len(before),1)
            with k.conn:
                k.conn.execute("UPDATE artifacts SET metadata_json='{}' WHERE artifact_id=(SELECT artifact_id FROM artifacts WHERE artifact_type='SOP_REFERENCE_ATTEMPT' ORDER BY created_at DESC,artifact_id DESC LIMIT 1)")
            gaps=[]
            rows=attempts(k.conn,int(now.timestamp()),rejected=gaps)
            self.assertEqual(len(gaps),1)
            self.assertEqual(len(rows)+len(gaps),len(before))
            with self.assertRaises((ValueError,KeyError)):attempts(k.conn,int(now.timestamp()))
            # A malformed execution start is isolated, without claiming terminal success.
            with k.conn:
                k.conn.execute("UPDATE ledger_events SET payload='{}' WHERE ledger_id=(SELECT ledger_id FROM ledger_events WHERE event_type='SOP_EXECUTION_STARTED' ORDER BY ledger_id DESC LIMIT 1)")
            gaps=[]
            rows=execution_rows(k.conn,int(time.time()),rejected=gaps)
            self.assertGreaterEqual(len(gaps),1)
            self.assertLessEqual(len(rows)+len(gaps),10)
            self.assertFalse(k.verify_ledger_chain())
            with self.assertRaises(ValueError):verify_projection_ledger(k.conn)
        finally:k.close()
