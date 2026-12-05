import os
import tempfile
import unittest
import json
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
import archive_dispatch as a
import public_duty as pub
NOW=datetime(2026,11,28,12,tzinfo=timezone.utc)
class ArchiveDispatch(unittest.TestCase):
    def test_disabled_by_default(self):
        with patch.dict(os.environ,{"QT_PUBLIC_ARCHIVE_ENABLED":"0"}):
            self.assertIsNone(a.configured())
    def test_bls_and_treasury_single_source_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/"treasury").mkdir(mode=0o700);(p/"bls").mkdir(mode=0o700)
            with patch.dict(os.environ,{"QT_PUBLIC_ARCHIVE_ENABLED":"1","QT_PUBLIC_ARCHIVE_ROOT":tmp}):
                config=a.configured()
                b,t=a.modules()
                from test_bls_direct import fixture
                raw=json.dumps(fixture()).encode()
                v=a.persist(config,"BLS_V1",raw,b.bls_direct.URL,NOW)
                self.assertEqual(v["state"],"ARCHIVE_VERIFIED")
                xml=b"<feed><entry><properties><NEW_DATE>2026-11-27</NEW_DATE><BC_2YEAR>4.69</BC_2YEAR><BC_10YEAR>4.94</BC_10YEAR></properties></entry></feed>"
                url=t.vault.official_url(2026)
                v=a.persist(config,"UST_PAR",xml,url,NOW)
                self.assertEqual(v["state"],"ARCHIVE_VERIFIED")
                self.assertFalse(v["original_publication_time_verified"])
                with self.assertRaises(ValueError):a.persist(config,"BLS_V1",raw,"https://example.com",NOW)
    def test_existing_collector_calls_archive_only_when_enabled(self):
        with patch("archive_dispatch.configured",return_value={"bls":"fixture"}),patch("archive_dispatch.persist",return_value={"state":"ARCHIVE_VERIFIED"}) as persist:
            from archive_dispatch import modules
            modules()
            from test_bls_direct import fixture
            raw=json.dumps(fixture()).encode()
            with patch.object(pub.bls,"fetch",return_value=raw) as fetch:
                v=pub.collect("BLS_V1",int(NOW.timestamp()))
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(persist.call_count,1)
            self.assertEqual(v["archive"]["state"],"ARCHIVE_VERIFIED")
