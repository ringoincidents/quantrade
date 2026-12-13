import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantrade.workbench import local_report
import test_ui_authenticated


class ReportSheet(unittest.TestCase):
    def test_owner_only_private_report_and_storage_loss(self):
        office = test_ui_authenticated.AuthUI()
        office.setUp()
        self.addCleanup(office.tearDown)
        route = "/workspace/detail?path=%2Freports"
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, QT_ENTRY_REPORT_ENABLED="1"):
            folder = Path(directory)
            office.server.manual_db = folder / "manual.sqlite"
            doc = local_report.demo()
            doc["quotes"][0]["source"] = "<em>fixture</em>"
            result = local_report.evaluate(doc)
            local_report.save_run(folder, doc, result, local_report.utcnow())
            self.assertEqual(office.request(route)[0], 401)
            office.login()
            def sheet():
                status, headers, body = office.request(route)
                self.assertEqual(status, 200)
                self.assertIn("no-store", headers["Cache-Control"])
                return json.loads(body)["html"]
            self.assertIn("발행 상태", sheet())
            local_report.publish_run(folder, result["run_id"])
            html = sheet()
            for text in ("REVIEW", "WAIT", "BLOCKED", "합성 시험", "&lt;em&gt;fixture", "기준 80", "2026-11-27"):
                self.assertIn(text, html)
            self.assertNotIn("<em>fixture", html)
            self.assertIn("종가 검토 보고서", office.request("/workspace?space=office")[2])
            office.server.require_encrypted = True
            self.assertIn("암호화 확인", sheet())
            self.assertNotIn("DEMO_A", sheet())
            with patch.dict(os.environ, QT_ENTRY_REPORT_ENABLED="0"):
                self.assertNotIn("종가 검토 ·", sheet())
