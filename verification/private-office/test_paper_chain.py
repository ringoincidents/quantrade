"""Offline, single-case evaluation. All observations, capital and costs are synthetic."""
import json,sqlite3,tempfile,unittest
from contextlib import closing
from dataclasses import asdict
from decimal import Decimal as D
from pathlib import Path
import benchmark_reference as benchmark
import ips_diagnostic as ips
import manual_accounting as accounts
import research_ledger as ledger
from quantrade.institutional import trading_lab as lab
from quantrade.institutional.investment_office_learning_bridge import case_learning_to_strategy_performance_state as trigger
from quantrade.capabilities import thesis_contract as thesis,case_learning as cl,investment_case as cases

START="2025-01-01T00:00:00+00:00"
OPEN="2025-01-01T00:00:01+00:00"
CLOSE="2025-12-31T23:59:59+00:00"
END="2026-01-01T00:00:00+00:00"
NOW="2026-01-02T01:00:00+00:00"
CASE="FIXTURE-USD-01"
PLAN="ROUNDTRIP-01"
SYMBOL="SYNTH_USD"
sha=ledger.core.digest

def inputs():
    policy={"environment":"SCENARIO","policy_sha":ips.POLICY_BLOB,"base_currency":"KRW",
        "rebalance":"EACH_DECLARED_PERIOD_START","registered_at":"2024-12-31T00:00:00Z",
        "sleeves":[dict(id=k,sleeve=k,index="fixture:"+k,market="TEST",currency="KRW",
            hedge="NONE",weight_bps=w) for k,w in ips.load()["allocation_bps"].items()]}
    econ=cases.evaluate_investment_case(cases.InvestmentCaseInput(
        CASE,SYMBOL,START,100.0,"USD",365,10.0,
        tuple(cases.ScenarioAssumption(k,k,p,v) for k,p,v in
              (("bear",.25,60.),("base",.5,125.),("bull",.25,170.)))))
    contract=asdict(thesis.compile_thesis_contract(thesis.ThesisContractInput(
        CASE,START,observations=(thesis.Observation("OBS","Synthetic price 100","fixture://in",
        thesis.SourceKind.EXTERNAL_EVIDENCE.value,START),),
        thesis_claims=(thesis.ThesisClaim("TH","Positive synthetic return",("OBS",)),),
        falsification_conditions=(thesis.FalsificationCondition("FAL","TH","Close below 100","price","one_year"),))))
    plan=dict(level="R1",registered_at=NOW,max_trials=1,max_seconds=10,max_derivatives=0,min_samples=20,
        max_complexity=1,question="Does one synthetic episode reconcile?",hypothesis="Close above entry",
        universe=SYMBOL,rights_ref="fixture",pit_ref="fixture",baseline=benchmark.fingerprint(policy),
        mechanism="fixed pair",metric="net TWR",criteria="exact ledger equality",evaluator_sha="fixture-v1",
        holdout_ref="none-used",case_sha=sha([asdict(econ),contract]),case_id=CASE)
    return plan,policy,econ,contract

def simulate(exit_price=110):
    state=lab.new_paper_state(starting_capital_usd=1010,benchmark_seed_price=100,benchmark_seed_at=START)
    for sig,price,t,src in [("LONG",100,OPEN,"fixture://in"),("CASH",exit_price,CLOSE,"fixture://out")]:
        obs=lab.MarketObservation("SYNTHETIC",SYMBOL,price,t,src)
        state,_=lab.advance_paper_state(state,observation=obs,signal=sig,strategy_id=CASE,fee_rate=.01,slippage_bps=0)
    return state

def evaluate(state,frozen,deposit="50"):
    plan,policy,econ,contract=frozen
    pnl=accounts.reconcile_paper(state,case_id=CASE,asset_id=SYMBOL,end=END,deposit_usd=deposit,
                                 usd_krw="1000",environment="SCENARIO")
    episode=state["closed_episodes"][0]
    if (sha([asdict(econ),contract])!=plan["case_sha"] or econ.case["as_of"]!=pnl["opening_at"]
            or episode["entry_decision_price"]!=econ.case["current_price"]):
        raise ValueError("CASE_BINDING")
    row={"environment":"SCENARIO","start":pnl["opening_at"],"end":pnl["closing_at"],
         "total_returns":{x["id"]:dict(index=x["index"],currency="KRW",kind="TOTAL_RETURN",
            return_fraction="0" if x["sleeve"]=="cash" else "0.10") for x in policy["sleeves"]}}
    perf=pnl["performance"]
    twr=D(perf["twr_fraction"]).quantize(D("1e-12"))
    compared=benchmark.compare(policy,[row],{"environment":"SCENARIO","periods":[
        dict(start=row["start"],end=row["end"],return_fraction=str(twr))]},expected_plan_sha=plan["baseline"])
    price=episode["exit_decision_price"]
    refs=("fixture://episode/"+sha(episode),)
    lesson=cl.evaluate_case_learning(cl.CaseLearningInput(econ,contract,
        cl.OutcomeSnapshot(CASE,END,price,float(D(compared["benchmark_return_fraction"])*100),refs),
        (cl.FalsificationResult("FAL","TRIGGERED" if price<100 else "NOT_TRIGGERED",CLOSE,refs),)))
    action=trigger(lesson)
    return dict(environment="SCENARIO",case_id=CASE,plan_sha=ledger.admission.freeze(plan),
        episode_sha=sha(episode),accounting_sha=sha(pnl),benchmark_sha=sha(compared),learning_sha=sha(asdict(lesson)),
        investment_pnl_krw=perf["investment_pnl"],net_flows_krw=perf["net_external_flows"],
        fees_usd=pnl["fees_native"]["USD"],net_return_fraction=str(twr),
        benchmark_return_fraction=compared["benchmark_return_fraction"],
        excess_fraction=compared["arithmetic_excess_fraction"],
        price_forecast_error_pp=action["return_forecast_error_pct_points"],
        execution_authorized=action["execution_authority"],decision_authorized=action["investment_decision_authority"])

def complete(path):
    frozen=inputs()
    with closing(sqlite3.connect(path)) as db:
        ledger.init(db)
        ledger.register(db,PLAN,frozen[0],"small",environment="SCENARIO")
        ledger.reserve(db,PLAN,CASE,5,NOW)
        report=evaluate(simulate(),frozen)
        ledger.finish(db,PLAN,CASE,"COMPLETED",1,sha(report))
        receipt=ledger.record_scenario_review(db,PLAN,CASE,report)
    with closing(sqlite3.connect(path)) as db:
        fresh=evaluate(simulate(),inputs())
        if fresh!=report or ledger.record_scenario_review(db,PLAN,CASE,fresh)!=receipt:
            raise AssertionError("restart divergence")
        entries=db.execute("SELECT body,digest FROM research_reference_events WHERE event='SCENARIO_REVIEW'").fetchall()
        if len(entries)!=1 or sha(json.loads(entries[0][0]))!=receipt or receipt!=entries[0][1]:
            raise AssertionError("receipt divergence")
    return {"report":report,"receipt":receipt,"replays":1,"records":len(entries)}

class RoundTrip(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"research.sqlite"

    def test_roundtrip_one_durable_review(self):
        x=complete(self.path)
        r=x["report"]
        self.assertEqual(x["records"],1)
        self.assertEqual(D(r["investment_pnl_krw"]),79000)
        self.assertEqual(D(r["fees_usd"]),21)
        self.assertEqual(D(r["net_flows_krw"]),50000)
        self.assertEqual(D(r["net_return_fraction"]),D("0.078217821782"))
        self.assertEqual(D(r["benchmark_return_fraction"]),D("0.08"))
        self.assertEqual(D(r["excess_fraction"]),D("-0.001782178218"))
        self.assertAlmostEqual(r["price_forecast_error_pp"],-10)
        self.assertFalse(r["execution_authorized"] or r["decision_authorized"])

    def test_changed_input_or_tampered_ledger_never_duplicates(self):
        r=complete(self.path)["report"]
        with closing(sqlite3.connect(self.path)) as db:
            for change in [dict(environment="LIVE"),dict(execution_authorized=True),dict(case_id="other"),
                           dict(investment_pnl_krw="99999")]:
                with self.assertRaises(ValueError):ledger.record_scenario_review(db,PLAN,CASE,dict(r,**change))
            with db:db.execute("UPDATE research_reference_events SET digest='broken' WHERE event='SCENARIO_REVIEW'")
            with self.assertRaises(ValueError):ledger.record_scenario_review(db,PLAN,CASE,r)
            self.assertEqual(db.execute("SELECT count(*) FROM research_reference_events WHERE event='SCENARIO_REVIEW'").fetchone()[0],1)

    def test_cash_fee_scope_or_benchmark_mismatch(self):
        for field,bad in (("cash_usd",2000),("realized_pnl_usd",55)):
            with self.assertRaises(ValueError):evaluate(dict(simulate(),**{field:bad}),inputs())
        for k,v in [("entry_fee_usd",0),("symbol","OTHER"),("mode","LIVE"),("strategy_id","OTHER")]:
            state=simulate()
            state["closed_episodes"][0][k]=v
            with self.assertRaises(ValueError):evaluate(state,inputs())
        frozen=inputs()
        frozen[1]["sleeves"][0]["weight_bps"]=100
        with self.assertRaises(ValueError):evaluate(simulate(),frozen)

    def test_unfinished_failed_and_overbudget_trials_cannot_get_a_receipt(self):
        frozen=inputs()
        r=evaluate(simulate(),frozen)
        with closing(sqlite3.connect(self.path)) as db:
            ledger.init(db)
            ledger.register(db,PLAN,frozen[0],"small",environment="SCENARIO")
            ledger.reserve(db,PLAN,CASE,1,NOW)
            with self.assertRaises(ValueError):ledger.record_scenario_review(db,PLAN,CASE,r)
            ledger.finish(db,PLAN,CASE,"COMPLETED",2,sha(r))
            with self.assertRaises(ValueError):ledger.record_scenario_review(db,PLAN,CASE,r)
            self.assertEqual(db.execute("SELECT count(*) FROM research_reference_events WHERE event='SCENARIO_REVIEW'").fetchone()[0],0)

    def test_loss_and_no_deposit(self):
        r=evaluate(simulate(90),inputs(),deposit="0")
        self.assertEqual(D(r["investment_pnl_krw"]),-119000)
        self.assertEqual(D(r["net_flows_krw"]),0)
