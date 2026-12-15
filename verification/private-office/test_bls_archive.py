import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from test_bls_direct import fixture,NOW
import bls_archive as a

class ArchiveBLS(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/"reference.sqlite"
    def test_capture_dedup_read_and_corruption(self):
        raw=json.dumps(fixture()).encode()
        self.assertEqual(a.capture(self.path,loader=lambda _:raw,now=NOW)["state"],"CAPTURED")
        self.assertEqual(a.capture(self.path,loader=lambda _:raw,now=NOW)["state"],"UNCHANGED")
        s=a.read(self.path,now=NOW)
        self.assertEqual(s["indexed_rows"],12)
        self.assertFalse(s["original_publication_time_verified"])
        self.assertEqual(len(s["rows"]),4)
        with sqlite3.connect(self.path) as db:db.execute("UPDATE reference_rows SET value='999'")
        self.assertEqual(a.Cache(self.path).get()["state"],"ARCHIVE_UNAVAILABLE")
    def test_missing_and_bad_source(self):
        self.assertEqual(a.Cache(self.path).get()["state"],"ARCHIVE_UNAVAILABLE")
        with self.assertRaises(ValueError):a.capture(self.path,loader=lambda _:b"{}",now=NOW)
