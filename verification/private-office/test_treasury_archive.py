import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timezone
import treasury_archive as a
import treasury_pilot as v

NOW=datetime(2026,11,28,12,tzinfo=timezone.utc)
RAW=b"""<feed><entry><properties><NEW_DATE>2026-11-27</NEW_DATE><BC_2YEAR>4.69</BC_2YEAR><BC_10YEAR>4.94</BC_10YEAR></properties></entry></feed>"""

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)
    def load(self,year):return RAW,v.official_url(year)
    def test_capture_reopen_dedup(self):
        first=a.capture(self.p,now=NOW,loader=self.load)
        self.assertEqual(first["status"],"archived")
        self.assertEqual(a.capture(self.p,now=NOW,loader=self.load)["status"],"unchanged")
        r=a.read(self.p,now=NOW)
        self.assertEqual(r["data"]["spread_10y_2y_bp"],25)
        self.assertEqual(r["raw_sha256"],hashlib.sha256(RAW).hexdigest())
        self.assertTrue(r["historical_only"])
        self.assertFalse(r["data"]["original_publication_time_verified"])
        self.assertFalse(r["decision_authorized"])
    def test_db_and_raw_tamper_block(self):
        a.capture(self.p,now=NOW,loader=self.load)
        with sqlite3.connect(self.p/"treasury_yields.sqlite") as db:
            db.execute("UPDATE yield_versions SET value_percent=9")
        with self.assertRaisesRegex(ValueError,"INDEX_RAW_MISMATCH"):
            a.read(self.p,now=NOW)
        self.assertEqual(a.ArchiveCache(self.p).get()["state"],"ARCHIVE_UNAVAILABLE")
    def test_wrong_source_and_missing(self):
        with self.assertRaises(ValueError):
            a.capture(self.p,now=NOW,loader=lambda year:(RAW,"https://example.com"))
        self.assertEqual(a.ArchiveCache(self.p).get()["state"],"ARCHIVE_UNAVAILABLE")
