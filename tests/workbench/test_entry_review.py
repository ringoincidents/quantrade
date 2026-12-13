import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime
from pathlib import Path

from quantrade.workbench import entry_review as work, local_report as local


def adapter(instrument, session):
    symbol = instrument.split(":")[1]
    if symbol == "DEMO_C":
        raise TimeoutError("redact fixture details")
    return dict(payload={"status": "OK", "symbol": symbol, "from": session.isoformat(),
                         "close": "80" if symbol == "DEMO_A" else "83.25"},
                adjusted=False, revision=1, retrieved_at=datetime.fromisoformat("2026-11-27T13:10:00-05:00"))


class Intake(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.doc = dict(local.demo(), quotes=[])
        self.db = self.root / "runs.sqlite3"

    def test_publish_reopen_repeat_and_corruption(self):
        for _ in range(2):
            expected = work.run(self.root, self.doc, adapter)
            self.assertEqual(work.read_latest(self.db), expected)
        self.assertEqual([x["status"] for x in expected["rows"]], ["REVIEW", "BLOCKED", "WAIT"])
        self.assertEqual(expected["rows"][1]["reason"], "CLOSE_SOURCE_UNAVAILABLE")
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT count(*) FROM runs").fetchone()[0], 1)
            self.assertNotIn("redact", con.execute("SELECT input FROM runs").fetchone()[0])
            con.execute("UPDATE runs SET report=replace(report,'WAIT','REVIEW')")
        with self.assertRaisesRegex(ValueError, "DIGEST"):
            work.read_latest(self.db)

    def test_invalid_or_revoked_approval_prevents_read(self):
        self.doc["approvals"] = []
        result = work.run(self.root, self.doc, lambda *_: self.fail("not approved"))
        self.assertEqual({r["reason"] for r in result["rows"]}, {"APPROVAL_MISMATCH"})

    def test_stored_revocation_checked_before_reader_and_rejection_persisted(self):
        revoked = dict(self.doc, revocations=[dict(ref="withdrawn", operator="fixture",
                       target_hash=local.digest(self.doc["targets"][0]), revoked_at=self.doc["as_of"])])
        work.run(self.root, revoked, adapter)
        with self.assertRaisesRegex(ValueError, "MISSING_PRIOR_REVOCATION"):
            work.run(self.root, self.doc, lambda *_: self.fail("prior revocation ignored"))
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT reason FROM rejected_runs").fetchall(), [("MISSING_PRIOR_REVOCATION",)])
        with self.assertRaisesRegex(ValueError, "NEWER_RUN_REJECTED"):
            work.read_latest(self.db)

    def test_wrong_session_or_adjustment(self):
        def wrong(i, d):
            if i.endswith("_A"):
                return dict(adapter(i, d), adjusted=True)
            result = adapter(i, d)
            result["payload"]["from"] = "2026-11-25"
            return result
        rows = work.run(self.root, self.doc, wrong)["rows"]
        self.assertEqual(sum(r["reason"] == "CLOSE_RESPONSE_INVALID" for r in rows), 2)
        self.assertTrue(all(r["status"] == "BLOCKED" for r in rows))

    def test_krx_reference_cannot_declare_finality(self):
        doc = self.doc
        target = dict(doc["targets"][0], instrument="KRX:000001", currency="KRW")
        approval = dict(doc["approvals"][0], operator="owner-fixture", target_hash=local.digest(target))
        doc.update(mode="MANUAL", targets=[target], approvals=[approval], enabled=["KRX:000001"],
                   expected_sessions={"KRX": {"session_date":"2026-11-27", "close_at":"2026-11-27T15:30:00+09:00"}})
        def read(*_):
            return dict(payload={"OutBlock_1":[{"ISU_CD":"000001", "BAS_DD":"20261127", "TDD_CLSPRC":"80"}]},
                        endpoint="stk_bydd_trd", revision=1, finality="FINAL",
                        retrieved_at=datetime.fromisoformat("2026-11-27T16:00:00+09:00"))
        with self.assertRaisesRegex(ValueError, "MANUAL_CONFIRMATION"):
            work.run(self.root, doc, read)
        def no_read(*_):
            self.fail("no matching declaration at the report date")
        missing = work.run(self.root, doc, no_read, reference_confirmed=True)
        self.assertEqual(missing["rows"][0]["reason"], "LOCAL_RECORD_NOT_FOUND")
        self.assertEqual(work.read_latest(self.db), missing)
        with patch.object(local, "utcnow", return_value="2026-11-27T12:00:00+09:00"):
            local.record_local_approval(self.root, target, approval["operator"])
        earlier = dict(doc, as_of="2026-11-27T11:00:00+09:00",
                       expected_sessions={"KRX": {"session_date":"2026-11-26", "close_at":"2026-11-26T15:30:00+09:00"}})
        # Use a valid active interval and a completed session before the declaration.
        after = work.run(self.root, earlier, no_read, reference_confirmed=True)
        self.assertEqual(after["rows"][0]["reason"], "LOCAL_RECORD_AFTER_AS_OF")
        result = work.run(self.root, doc, read, reference_confirmed=True)
        self.assertEqual(work.read_latest(self.db), result)
        row = result["rows"][0]
        self.assertEqual((row["status"], row["source"], row["reference_price"]), ("BLOCKED","KRX","80"))
        self.assertEqual(row["reason"], "QUOTE_NOT_FINAL")
