"""Synthetic contract exercises only; no licensed or real sector observations."""
import unittest
from copy import deepcopy
from test_sector_rotation import fixture,departments,handoff
from sector_panel_source import build_panel,market_facts_bridge
from sector_rotation import analyze

def source_fixture():
    p=fixture()
    p.update(schema="QT-SECTOR-SOURCE-v1",source_ref="fixture:bundle")
    for s in p["sectors"]:
        s["membership_source_ref"]="fixture:roster"
        s["member_trading_source_ref"]="fixture:daily"
        s["membership"]=[];s["member_trading"]=[]
        ids=[s["id"]+str(i) for i in range(4)]
        for r in s["rows"]:
            day=r["session"];at=r["available_at"]
            s["membership"].append({"session":day,"available_at":at,
                "effective_at":day+"T00:00:00Z","membership_known_at":day+"T00:00:00Z","member_ids":ids[:]})
            s["member_trading"].append({"session":day,"available_at":at,
                "members":[{"id":a,"currency":"USD","change_pct":1 if i<3 else -1,
                    "volume":r["volume"]/4,"traded_value":r["traded_value"]/4} for i,a in enumerate(ids)]})
    return p

class SourcePanelTests(unittest.TestCase):
    def setUp(self):
        self.src=source_fixture();self.at=self.src["available_at"]
    def blocked(self,src,reason):
        r=build_panel(src,as_of=self.at)
        self.assertEqual((r["state"],r["reason"],r["panel"]),("BLOCKED",reason,None))
    def test_bridge_synthetic_and_breadth(self):
        facts,r=market_facts_bridge({"MARKET:US":{}},self.src,as_of=self.at)
        self.assertEqual(r["state"],"PANEL_READY_REFERENCE")
        panel=facts["SECTOR_ROTATION_PANEL"]
        x=analyze(panel,self.at)
        self.assertEqual(x["state"],"SYNTHETIC_ONLY")
        self.assertEqual(x["sectors"]["A"]["advancing_fraction"],.75)
        self.assertEqual(x["sectors"]["A"]["volume_vs_prior20_mean_pct"],200)
        self.assertEqual(x["sectors"]["A"]["traded_value_vs_prior20_mean_pct"],50)
        self.assertEqual(x["sectors"]["A"]["20"]["relative_return_pct"],50)
        self.assertEqual(handoff(departments(facts,self.at))["state"],"BLOCKED")
        self.assertFalse(r["rights_independently_verified"])
    def test_missing_and_rights(self):
        self.blocked(None,"SECTOR_SOURCE_MISSING")
        self.src["mode"]="OBSERVED"
        self.blocked(self.src,"SOURCE_RIGHTS_UNCONFIRMED")
        self.src.update(rights_declared=True,rights_ref="fixture:declared-only")
        # Observed contract exercised on synthetic data, not real source proof.
        r=build_panel(self.src,as_of=self.at)
        self.assertEqual(r["state"],"PANEL_READY_REFERENCE")
        self.assertFalse(r["rights_independently_verified"])
    def test_coverage_and_identity(self):
        p=deepcopy(self.src);p["sectors"][0]["member_trading"][-1]["members"].pop()
        self.blocked(p,"MEMBER_COVERAGE")
        p=deepcopy(self.src);p["sectors"][0]["member_trading"][-1]["members"][1]["id"]=p["sectors"][0]["member_trading"][-1]["members"][0]["id"]
        self.blocked(p,"MEMBER_IDENTITY")
        p=deepcopy(self.src);p["sectors"][0]["member_trading"][-1]["members"][0]["currency"]="KRW"
        self.blocked(p,"MEMBER_CURRENCY")
    def test_membership_and_vintage(self):
        p=deepcopy(self.src);p["sectors"][0]["membership"][0]["membership_known_at"]=self.at
        self.blocked(p,"MEMBERSHIP_NOT_POINT_IN_TIME")
        p=deepcopy(self.src);p["sectors"][0]["member_trading"][0]["available_at"]=self.at
        self.blocked(p,"SOURCE_VINTAGE")
        p=deepcopy(self.src);s=p["sectors"][0];s["membership"][-1]["member_ids"][0]="NEW";s["member_trading"][-1]["members"][0]["id"]="NEW"
        self.blocked(p,"MEMBERSHIP_CHANGED")
    def test_existing_panel_not_overwritten(self):
        with self.assertRaisesRegex(ValueError,"SECTOR_PANEL_ALREADY_PRESENT"):
            market_facts_bridge({"SECTOR_ROTATION_PANEL":{}},self.src,as_of=self.at)

if __name__=="__main__":unittest.main()
