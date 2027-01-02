import sqlite3,unittest
import watchdog_reference as w
class Watchdog(unittest.TestCase):
    def test_outage_dedupe_uncertain_retry_and_recovery(self):
        db=sqlite3.connect(":memory:");self.addCleanup(db.close);w.init(db)
        t="2026-11-29T03:30:00Z";sig={"server":"2026-11-29T03:00:00Z"}
        ident=w.check(db,sig,t,environment="SCENARIO")
        self.assertIsNotNone(ident)
        self.assertIsNone(w.check(db,sig,"2026-11-29T03:31:00Z",environment="SCENARIO"))
        received={}
        def lost(i,body):
            received[i]=body;raise TimeoutError()
        self.assertEqual(w.dispatch_fixture(db,ident,t,lost)["state"],"DELIVERY_UNKNOWN")
        with self.assertRaises(ValueError):w.dispatch_fixture(db,ident,t,lost)
        def replay(i,body):
            self.assertEqual(received[i],body)
            return {"alert_id":i,"state":"FIXTURE_DURABLY_RECEIVED"}
        self.assertEqual(w.dispatch_fixture(db,ident,t,replay,idempotent_receiver=True)["state"],"FIXTURE_RECEIVED")
        self.assertEqual(db.execute("SELECT count(*) FROM monitor_reference_attempts").fetchone()[0],2)
        with self.assertRaises(ValueError):w.dispatch_fixture(db,ident,t,replay,idempotent_receiver=True)
