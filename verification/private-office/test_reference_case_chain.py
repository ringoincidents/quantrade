import unittest
from copy import deepcopy
from reference_case_chain import build,verify

class ReferenceCaseChainTests(unittest.TestCase):
    def setup_inputs(self):
        report={"positions":[{"currency":"USD","symbol":"A","value":"100"}],"broker_sha256":"a"*64,"market_sha256":"b"*64,"decision_authorized":False,"order_authorized":False}
        fact={"session":"2026-12-08","relative_spy20_pct":3,"relative_spy60_pct":-2,"rsi14":75,"annualized_volatility20_pct":30,"distance_from_60bar_peak_pct":-12,"above_sma200":False}
        facts={"MARKET:US":{"spy_session":"2026-12-08"},"US:A":fact,"US:B":{**fact,"relative_spy20_pct":1},"US:C":{**fact,"session":"2026-12-07"}}
        return report,facts
    def test_full_reference_path(self):
        r,f=self.setup_inputs()
        c=build(r,f)
        self.assertTrue(verify(c))
        self.assertEqual(c["sample_count"],2)
        a=c["cases"][0]
        self.assertEqual(a["asset"],"US:A")
        self.assertEqual(len(a["stages"]),8)
        self.assertEqual(a["stages"][4]["facts"]["mechanical_challenge_flags"],["NEGATIVE_60BAR_RELATIVE_RETURN","BELOW_SMA200","RSI_GE_70"])
        self.assertEqual(a["stages"][-1]["facts"]["disposition"],"DEFER_INSUFFICIENT_EVIDENCE")
        self.assertEqual(c["independent_acceptance_count"],0)
        self.assertEqual(c,build(r,f))
    def test_observed_opportunity_comparison_does_not_imply_replacement(self):
        r,f=self.setup_inputs()
        r["positions"] += [{"currency":"USD","symbol":"MISSING","value":"50"},{"currency":"KRW","symbol":"123","value":"10000"}]
        f["US:B"].update(relative_spy20_pct=5,relative_spy60_pct=0,annualized_volatility20_pct=20,distance_from_60bar_peak_pct=-8)
        c=build(r,f)
        b=next(x for x in c["cases"] if x["asset"]=="US:B")
        port=next(x for x in b["stages"] if x["owner"]=="PORT")
        comp=port["facts"]["opportunity_comparison"]
        self.assertEqual(comp["comparable_count"],1)
        self.assertEqual(comp["other_venue_held_count"],1)
        self.assertTrue(comp["same_venue_held_comparisons"][0]["observed_dominance"])
        self.assertEqual(comp["same_venue_held_comparisons"][0]["relative_return20_spread_pp"],2)
        self.assertEqual(comp["same_venue_held_comparisons"][1]["state"],"MISSING_COMPARABLE_REFERENCE")
        self.assertIsNone(comp["expected_net_replacement_advantage_pct"])
        self.assertIsNone(comp["target_weight"])
        self.assertFalse(comp["decision_authorized"])
        self.assertEqual(port["state"],"BLOCKED")
        self.assertTrue(verify(c))
        f["US:A"]["session"]="2026-12-07"
        c=build(r,f)
        comp=next(x for x in c["cases"][0]["stages"] if x["owner"]=="PORT")["facts"]["opportunity_comparison"]
        self.assertEqual(comp["comparable_count"],0)
    def test_hq_readiness_and_structural_tamper(self):
        from reference_case_chain import digest,readiness_summary
        r,f=self.setup_inputs()
        c=build(r,f)
        h=c["hq_readiness"]
        self.assertEqual(h["case_count"],3)
        self.assertEqual(h["cases_with_missing_dependencies"],3)
        self.assertEqual(h["first_blocked_stage_counts"],{"FUND":2,"IC":1})
        self.assertEqual(h["independent_acceptance_count"],0)
        self.assertEqual(h,readiness_summary(c))
        bad=deepcopy(c);bad["hq_readiness"]["independent_acceptance_count"]=1
        with self.assertRaisesRegex(ValueError,"CHAIN_HQ_READINESS"):verify(bad)
        bad=deepcopy(c);bad["cases"][0]["asset"]="US:WRONG"
        with self.assertRaisesRegex(ValueError,"CHAIN_SOURCE_BINDING"):verify(bad)
        bad=deepcopy(c);bad["held_cases"][0]["stages"]=[]
        bad["held_cases"][0]["terminal_sha256"]=None
        with self.assertRaisesRegex(ValueError,"CHAIN_STAGE_PATH"):verify(bad)
        bad=deepcopy(c);bad["cases"][0]["stages"][0]["receiver"]="HQ"
        # Even a recomputed valid hash chain must obey the role route.
        prev=None
        for n in bad["cases"][0]["stages"]:
            n["predecessor_sha256"]=prev
            n["sha256"]=digest({k:v for k,v in n.items() if k!="sha256"})
            prev=n["sha256"]
        bad["cases"][0]["terminal_sha256"]=prev
        with self.assertRaisesRegex(ValueError,"CHAIN_STAGE_CONTRACT"):verify(bad)
    def test_held_review_without_market(self):
        r,_=self.setup_inputs()
        r["positions"] += [{"currency":"USD","symbol":"A","value":"50"},{"currency":"USD","symbol":"B","value":"50"},{"currency":"KRW","symbol":"123","value":"10000"}]
        c=build(r,{})
        self.assertTrue(verify(c))
        self.assertEqual(c["sample_count"],0)
        self.assertEqual(c["held_count"],3)
        a=next(x for x in c["held_cases"] if x["asset"]=="US:A")
        self.assertEqual(a["stages"][1]["facts"]["native_securities_share"],"0.75")
        self.assertEqual(float(a["stages"][2]["facts"]["hypothetical_down20_native"]),-30)
        self.assertFalse(a["stages"][-1]["handoff_accepted"])
    def test_digest_tamper_and_authority(self):
        r,f=self.setup_inputs();c=build(r,f)
        c["cases"][0]["stages"][1]["facts"]["relative_spy20_pct"]=200
        with self.assertRaises(ValueError):verify(c)
        r["order_authorized"]=True
        with self.assertRaises(ValueError):build(r,f)
    def test_missing_data_is_not_zero_or_candidate(self):
        r,f=self.setup_inputs()
        f["US:A"]["relative_spy20_pct"]=None
        self.assertEqual(build(r,f)["sample_count"],1)
        self.assertEqual(build(r,{})["sample_count"],0)
    def test_refresh_held_cases_preserves_external_and_binds_extensions(self):
        from reference_case_chain import refresh_held_cases
        r,f=self.setup_inputs()
        r["positions"].append({"currency":"USD","symbol":"B","value":"50"})
        r["reference_case_chain"]=build(r,f)
        original=deepcopy(r["reference_case_chain"])
        frames={"daily":{"bars":250,"rsi14":55,"research_features":{"ma_width":.1}}}
        r["departmental_outputs"]={"TECH":{"facts":{"held_chart_reference":{"rows":[
            {"currency":"USD","symbol":"A","frames":frames}]}}},
            "EXEC":{"facts":{"ordinary_open_query_complete":True,"closed_window_query_complete":True,"conditional_orders_verified":False}}}
        r["read_extensions"]={"candles":{"sha256":"c"*64},"orders":{"sha256":"d"*64}}
        c=refresh_held_cases(r)
        self.assertEqual(c["cases"],original["cases"])
        a,b=c["held_cases"]
        self.assertEqual([n["owner"] for n in a["stages"]],["DATA","TECH","PORT","RISK","CTR","IC"])
        self.assertEqual(a["stages"][0]["receiver"],"TECH")
        self.assertEqual(a["stages"][1]["facts"]["candle_sha256"],"c"*64)
        self.assertEqual(a["stages"][3]["facts"]["order_sha256"],"d"*64)
        self.assertFalse(a["stages"][3]["facts"]["ordinary_order_scope_reference"]["conditional_orders_verified"])
        self.assertEqual([n["owner"] for n in b["stages"]],["DATA","PORT","RISK","CTR","IC"])
        self.assertTrue(verify(c))
        self.assertEqual(c,refresh_held_cases(r))
        self.assertEqual(c["independent_acceptance_count"],0)
        self.assertFalse(c["order_authorized"])
    def test_held_reference_coverage(self):
        from reference_case_chain import reconcile_held_coverage
        cells=[{"scope":"ISSUER","subject":"US:A","slot":k,"owner":"TECH","state":"BLOCKED","source":None} for k in ("chart_daily","chart_weekly","ma_geometry","momentum","volume_liquidity")]
        cells.append({"scope":"ISSUER","subject":"US:B","slot":"chart_daily","owner":"TECH","state":"BLOCKED","source":None})
        report={"coverage_cells":cells,"coverage":{"reference_cells":0,"verified_daily_cells":0},"department_preflight":{"TECH":{"reference_cells":0}},"departmental_outputs":{"TECH":{"facts":{},"state":"BLOCKED"}}}
        c={"rows":[{"currency":"USD","symbol":"A","frames":{"daily":{"bars":250,"rsi14":55,"volume_ratio20":1.2,"research_features":{"ma_width":.1}}}}]}
        result=reconcile_held_coverage(report,c)
        self.assertEqual(result["coverage"]["reference_cells"],4)
        self.assertEqual(result["coverage"]["verified_daily_cells"],0)
        self.assertEqual(result["department_preflight"]["TECH"]["reference_cells"],4)
        self.assertEqual([x["slot"] for x in cells if x["state"]=="BLOCKED"],["chart_weekly","chart_daily"])

if __name__=="__main__":unittest.main()
