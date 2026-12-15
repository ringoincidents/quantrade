import tempfile
import unittest
from pathlib import Path

import server
from release_case_intake import record_blocked
from quantrade.institutional.service import InstitutionalKernel,InvalidTransition
from quantrade.capabilities.research_preflight import DependencyCheck, ResearchPreflightInput, evaluate_research_preflight

class ReleaseE2E(unittest.TestCase):
    def test_dated_real_samsung_preflight_persists_and_blocks(self):
        with tempfile.TemporaryDirectory() as t:
            path=str(Path(t)/"case.sqlite")
            k=InstitutionalKernel(path)
            when="2026-11-29T12:59:00+09:00"
            try:
                s=record_blocked(k,"QT-E2E-001",server.FUNDAMENTAL_REPORT,checked_at=when)
                self.assertEqual(s["status"],"OPEN")
                self.assertFalse(s["committee_ready"])
                self.assertFalse(s["founder_pending"])
                self.assertTrue(s["ledger_valid"])
                self.assertIn("latest_close",[x["dependency_id"] for x in s["blocked"]])
                self.assertEqual(k.conn.execute("SELECT count(*) FROM evidence").fetchone()[0],0)
                with self.assertRaises(InvalidTransition):k.enter_committee(s["case_id"])
                # Direct legacy state transitions cannot promote this blocked intake.
                for target in ("RESEARCH","PORTFOLIO_REVIEW","RISK_REVIEW","ADVERSARIAL_REVIEW"):
                    k.transition(s["case_id"],target)
                with self.assertRaisesRegex(InvalidTransition,"RELEASE_PREFLIGHT_BLOCKED"):
                    k.transition(s["case_id"],"COMMITTEE")
                with self.assertRaises(InvalidTransition):
                    k.decide(s["case_id"],"APPROVE","must fail")
                self.assertNotIn(s["case_id"],k.founder_desk())
                self.assertEqual(k.conn.execute("SELECT count(*) FROM decisions").fetchone()[0],0)
            finally:k.close()
            k=InstitutionalKernel(path)
            try:
                self.assertTrue(k.verify_ledger_chain())
                self.assertEqual(k.conn.execute("SELECT count(*) FROM cases").fetchone()[0],1)
            finally:k.close()
    def test_alteogen_and_us_no_fake_valuation(self):
        k=InstitutionalKernel()
        try:
            for case in ("QT-E2E-002","QT-E2E-003"):
                s=record_blocked(k,case)
                self.assertFalse(s["committee_ready"])
                self.assertFalse(s["decision_authorized"])
                self.assertEqual(s["status"],"OPEN")
        finally:k.close()
    def test_provider_failures_are_not_retry_or_decision_authority(self):
        for status in ("MISSING","NETWORK_UNAVAILABLE","RATE_LIMITED","INVALID_RESPONSE","ACCESS_DENIED"):
            r=evaluate_research_preflight(ResearchPreflightInput("QT-E2E-005",(
              DependencyCheck("market_data","SOURCE",True,status,"synthetic failure","fixture","2026-11-29T12:00:00+09:00"),)))
            self.assertEqual(r.status,"BLOCKED")
            self.assertFalse(r.execute_allowed)
            self.assertFalse(r.validation["generic_retry_authorized"])
            self.assertFalse(r.authority["execution_authorized"])
