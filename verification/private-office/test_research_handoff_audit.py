"""Offline deterministic checks for research input audit. No production claims."""
import unittest
from pathlib import Path
import research_handoff_audit as a

class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.m,self.digest=a.manifest(a.sop.ROOT)
        self.tasks={t["id"]:t for t in self.m["tasks"]}
    def test_manifest(self):
        self.assertEqual(len(self.tasks),21)
        self.assertEqual(len(self.digest),64)
    def test_no_data_no_promotion(self):
        for t in self.tasks.values():
            r=a.audit_task(t,None,None)
            self.assertEqual(r["state"],"BLOCKED")
            self.assertFalse(r["handoff_accepted"])
            self.assertFalse(r["order_authorized"])
    def test_coverage(self):
        r=a.audit_task(self.tasks["HO-11"],{"coverage":{"required_cells":359,"reference_cells":4,"verified_daily_cells":0,"issuer_count":12}},None)
        self.assertEqual(r["facts"]["missing_reference_cells"],355)
        self.assertEqual(r["state"],"PARTIAL_INPUT_AUDIT")
        self.assertFalse(r["independent_review"])
    def test_inconsistent_coverage_rejected(self):
        with self.assertRaises(ValueError):
            a.audit_task(self.tasks["HO-11"],{"coverage":{"required_cells":1,"reference_cells":2,"verified_daily_cells":0}},None)
    def test_no_generic_role_output_credit(self):
        r=a.audit_task(self.tasks["HO-03"],{"departmental_outputs":{"TECH":{"state":"PARTIAL_REFERENCE","facts":{"coverage":100}}}},None)
        self.assertEqual(r["state"],"BLOCKED")
    def test_incomplete_risk(self):
        r=a.audit_task(self.tasks["HO-20"],{"departmental_outputs":{"RISK":{"facts":{"securities_stress_native":{},"actual_nav_stress":None}}}},None)
        self.assertFalse(r["facts"]["nav_stress_available"])
        self.assertFalse(r["decision_authorized"])

if __name__=="__main__":
    unittest.main()
