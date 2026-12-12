"""Offline Samsung case. Optional pinned raw downloads are supplied by the researcher."""
import argparse
from decimal import Decimal
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "verification/private-office")]
from class_earnings import period_shares, reconcile_eps
from normalized_earnings import _date, _money
from earnings_methods import benchmarks
from equity_cash_scenario import equity_scenarios

CYCLE_HASH = "f151c8bc67dafdb5a39d85b2d313fab809e59d3143776c6573cbf1a68800c1f2"


class TableRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cells = []
        self.fragments = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cells = []
        if tag == "td":
            self.fragments = []

    def handle_data(self, data):
        if self.fragments is not None:
            self.fragments.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.fragments is not None:
            self.cells.append(" ".join("".join(self.fragments).split()))
            self.fragments = None
        if tag == "tr":
            self.rows.append(self.cells)


def compare_eps_note(raw, periods):
    parser = TableRows()
    parser.feed(raw)
    fields = [
        ("basic_allocated_profit", "지배회사지분 당기순이익"),
        ("weighted_average_basic_shares", "가중평균유통{}주식수(단위: 주)"),
        ("basic_reported_eps", "기본주당이익, {}(단위: 원)"),
        ("diluted_allocated_profit", "희석효과를 포함한 {}에 귀속되는 당기순이익"),
        ("weighted_average_diluted_shares", "가중평균희석유통{}주식수(단위: 주)"),
        ("diluted_reported_eps", "희석주당이익, {}(단위: 원)")]
    for index, name in enumerate(("보통주", "우선주")):
        for key, label in fields:
            # Korean filing spells the denominator as 보통주식수 / 우선주식수.
            actual_label = label.format(name[:-1] if "주식수" in label else name)
            rows = [r for r in parser.rows if actual_label in r]
            actual = [r[-2 + index].replace(",", "") for r in rows]
            expected = [str(p["classes"][index][key]) for p in reversed(periods)]
            if actual != expected:
                raise ValueError("DART_CELL_MISMATCH: " + actual_label)


def check_sources(directory, case):
    for ref, document in case["documents"].items():
        path = directory / (ref + (".pdf" if ref.isdigit() else ".html"))
        if sha256(path.read_bytes()).hexdigest() != document["sha256"]:
            raise ValueError("SOURCE_HASH_MISMATCH: " + ref)
        if ref == "eps":
            compare_eps_note(path.read_text(), case["eps"])
        if ref.isdigit():
            raw = subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True)
            match = re.search(r"(?:Profit attributable to owners of the|Owners of the (?:parent company|Company))"
                              r"\s+([\d,]+)\s+([\d,]+)", raw, re.IGNORECASE)
            expected = [r["profit"] for r in reversed(case["annual"]) if r["filing_ref"] == ref]
            if not match or [x.replace(",", "") for x in match.groups()] != expected:
                raise ValueError("IR_INCOME_STATEMENT_MISMATCH: " + ref)


def cycle_diagnostic(path, as_of):
    data = json.loads(path.read_text())["report"]
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    if sha256(encoded).hexdigest() != CYCLE_HASH or as_of <= "2026-11-29":
        raise ValueError("CYCLE_VINTAGE_OR_DIGEST")
    study = data["historical_diagnostics"]["annual"]["report"]
    return {"sha256": CYCLE_HASH, "historical_operating_margin_pct": study["historical_margin_pct"],
            "historical_forecast_mae_pp": study["mae_pp"], "peer_quarter_margin_pct": data["peer_quarter_margin_pct"],
            "peak_verified": study["current_cycle_peak_verified"], "adopted_method": study["model_selected"]}


def replay(case, *, as_of, sources=None, cycle_report=None):
    cutoff = _date(as_of)
    if case["issuer"] != "Samsung Electronics" or case["currency"] != "KRW":
        raise ValueError("SAMSUNG_PILOT_SCOPE")
    for row in case["annual"] + case["eps"]:
        if not _date(case["documents"][row["filing_ref"]]["known_by"]) <= _date(row["available_date"]) < cutoff:
            raise ValueError("UNSUPPORTED_AVAILABILITY")
    if not _date(case["documents"]["charter"]["known_by"]) < cutoff:
        raise ValueError("CHARTER_NOT_AVAILABLE")
    if [r["period_end"] for r in case["annual"]] != [f"{y}-12-31" for y in range(2016, 2026)]:
        raise ValueError("SAMSUNG_ANNUAL_PERIOD_COVERAGE")
    if [r["period_end"] for r in case["eps"]] != ["2024-12-31", "2025-12-31"]:
        raise ValueError("SAMSUNG_EPS_PERIOD_COVERAGE")
    annual = {r["period_end"]: r for r in case["annual"]}
    for row in case["eps"]:
        if (row["filing_ref"] != "eps" or row["amount_unit"] != annual[row["period_end"]]["unit"]
                or _money(row["parent_profit"]) != _money(annual[row["period_end"]]["profit"])):
            raise ValueError("EPS_ANNUAL_PROFIT_PARITY")
        if [c["class_id"] for c in row["classes"]] != ["ordinary", "preference"]:
            raise ValueError("SAMSUNG_EPS_CLASS_COVERAGE")
    if set(case["year_end_2025"]) != {"ordinary", "preference"}:
        raise ValueError("SAMSUNG_YEAR_END_CLASS_COVERAGE")
    if sources is not None:
        check_sources(sources, case)
    context = dict(issuer=case["issuer"], currency=case["currency"], as_of=as_of)
    periods = case["eps"]
    if len({r["period_end"] for r in periods}) != len(periods):
        raise ValueError("DUPLICATE_FILING_PERIOD")
    eps = [reconcile_eps(row, **context) for row in periods]
    shares = {}
    for name, row in case["year_end_2025"].items():
        events = [dict(kind=kind, shares=row[key], event_ref=key) for kind, key in
                  (("BUYBACK", "purchased"), ("RETIRE_TREASURY", "retired"), ("RELEASE_TREASURY", "released"))
                  if row[key]]
        counts = period_shares(row["opening_issued"], row["opening_treasury"], events)
        if counts["issued"] != row["issued"] or counts["outstanding"] != row["outstanding"]:
            raise ValueError("FILED_SHARE_ROLLFORWARD_MISMATCH")
        shares[name] = counts
    history = benchmarks(case["annual"], unit="MILLION_MAJOR", **context)
    five = Decimal(history["windows"]["5"]["median"])
    valuation = equity_scenarios(dict(scope="PUBLIC_FILINGS"), as_of=as_of)
    valuation["reasons"] += ["UNREVIEWED_AFTER_TAX_NONRECURRING_HISTORY", "FUTURE_CLASS_RIGHTS_AND_RESIDUAL",
                             "MAINTENANCE_AND_REINVESTMENT_RANGE", "DATED_CLASS_QUOTES_AND_COST_OF_EQUITY"]
    source_checks = {
        "document_sha256": "MATCHED" if sources is not None else "NOT_RECHECKED",
        "eps_note_cells": "MATCHED" if sources is not None else "NOT_RECHECKED",
        "annual_parent_profit_cells": "MATCHED" if sources is not None else "NOT_RECHECKED",
        "year_end_share_movement_cells": "NOT_RECHECKED",
        "charter_rights_text": "NOT_RECHECKED",
        "independent_source_acceptance": False,
    }
    return {"as_of": as_of, "source_checks": source_checks, "reported_eps": eps,
            "year_end_shares": shares, "rights": case["rights"], "earnings": history,
            "five_year_median_vs_latest_same_multiple_pct": str((five / Decimal(history["latest"]) - 1) * 100),
            "cycle": None if cycle_report is None else cycle_diagnostic(cycle_report, as_of), "valuation": valuation}






def source_review_reference(data, *, as_of):
    """Reconcile dated public observations without promoting quotes or shares.

    Snapshot changes need not equal trade-date transactions (settlement, other
    events or source basis). The residual remains open; no invented event.
    """
    from normalized_earnings import _ref
    from class_earnings import count
    cutoff = _date(as_of)
    known = _date(data["known_by"])
    session = _date(data["session_date"])
    if (data["issuer"] != "Samsung Electronics" or data["currency"] != "KRW"
            or data["scope"] != "PUBLIC_REFERENCE_ONLY" or not session <= known < cutoff
            or data["quote_source_status"] != "PRIMARY_ROW_NOT_OBTAINED"
            or data["primary_yield_status"] != "ROW_NOT_ACCESSIBLE"
            or data["full_actions_through_quote_verified"] is not False
            or data["independent_review"] is not False):
        raise ValueError("SOURCE_REVIEW_SCOPE")
    for key in ("primary_quote_ref","primary_yield_ref","october_buyback_source_ref"):
        _ref(data[key])
    quotes = {}
    for row in data["quote_candidates"]:
        klass = row["class_id"]
        if (klass not in {"ordinary","preference"}
                or row["symbol"] != {"ordinary":"005930","preference":"005935"}[klass]
                or row["session"] not in {"REGULAR_CANDIDATE","AFTER_HOURS_REPORTED","UNRESOLVED_SESSION_OR_SOURCE"}
                or _money(row["price"]) <= 0):
            raise ValueError("QUOTE_REFERENCE_DOMAIN")
        _ref(row["source_ref"])
        quotes.setdefault(klass, []).append(row)
    if set(quotes) != {"ordinary","preference"} or any(
            sum(r["session"]=="REGULAR_CANDIDATE" for r in rows)!=1 for rows in quotes.values()):
        raise ValueError("QUOTE_REFERENCE_COVERAGE")
    snaps = data["snapshots"]
    if [x["date"] for x in snaps] != ["2026-09-30","2026-10-12","2026-11-04"]:
        raise ValueError("SHARE_SNAPSHOT_COVERAGE")
    for row in snaps:
        if not _date(row["date"]) <= known:
            raise ValueError("SHARE_SNAPSHOT_VINTAGE")
        _ref(row["source_ref"])
        for key in ("treasury_ordinary","treasury_preference"):
            count(row[key])
    first, middle, last = snaps
    issued = {k:count(first["issued_"+k]) for k in ("ordinary","preference")}
    for row in (middle,last):
        if row["issued_ordinary"] is not None or row["issued_preference"] is not None:
            raise ValueError("ISSUED_COUNT_NOT_RECHECKED")
    for row in snaps:
        if any(row["treasury_"+k] > issued[k] for k in issued):
            raise ValueError("TREASURY_EXCEEDS_ISSUED")
    trades = data["october_buyback_trades"]
    dates = [_date(t["date"]) for t in trades]
    if (len(trades)!=3 or dates != sorted(set(dates))
            or any(not _date(first["date"]) < d <= _date(middle["date"]) for d in dates)):
        raise ValueError("TRADE_DATE_COVERAGE")
    bought = sum(count(t["shares"]) for t in trades)
    costs = [_money(t["cost_krw"]) for t in trades]
    if any(t["shares"]<=0 for t in trades) or min(costs)<=0:
        raise ValueError("TRADE_DOMAIN")
    disposed = data["october_disposal"]
    _ref(disposed["source_ref"])
    if not _date(middle["date"]) < _date(disposed["date"]) <= _date(last["date"]):
        raise ValueError("DISPOSAL_DATE")
    sold = count(disposed["shares"])
    change = middle["treasury_ordinary"]-first["treasury_ordinary"]
    gap = change-bought
    disposal_reconciles = middle["treasury_ordinary"]-sold==last["treasury_ordinary"]
    rights=data["rights"]
    _ref(rights["source_ref"])
    _ref(rights["locator"])
    if (rights["legacy_non_cumulative"] is not True or rights["legacy_nonvoting"] is not True
            or _money(rights["annual_extra_pct_of_par"])!=1
            or rights["conditional_on_common_dividend"] is not True
            or rights["current_dart_charter_verified"] is not False
            or rights["future_profit_participation"] is not None
            or rights["liquidation_waterfall"] is not None):
        raise ValueError("CLASS_RIGHTS_NOT_ACCEPTED")
    return {"state":"PARTIAL_SOURCE_REVIEW_ONLY",
        "quote_candidates":quotes,"approved_quotes":None,"approved_10y":None,
        "share_snapshots":snaps,
        "september_outstanding":{k:issued[k]-first["treasury_"+k] for k in issued},
        "october_treasury_snapshot_change":change,"october_reported_trade_shares":bought,
        "october_reported_trade_cost_krw":str(sum(costs)),
        "unreconciled_snapshot_minus_trade_shares":gap,
        "settlement_basis_verified":False,"disposal_snapshot_reconciles":disposal_reconciles,
        "november_outstanding_if_issued_unchanged":{k:issued[k]-last["treasury_"+k] for k in issued},
        "current_outstanding":None,"current_diluted_shares":None,
        "rights_reference":rights,"independent_review":False,"valuation_authorized":False}


def integrated_dossier(*, as_of, sources=None, cycle_report=None):
    """Replay every existing pilot diagnostic; never promote reference arithmetic.

    The exclusive date is a replay cutoff, not a valuation date or historical
    availability certification. Source fingerprints identify fixture bytes only.
    """
    from owner_cash import capex_diagnostics
    from earnings_methods import (reinvestment_diagnostics, operating_capital_scenarios,
        economic_profit_scenarios, long_horizon_capital_diagnostics)
    from segment_valuation import segment_diagnostics
    from quantrade.capabilities.valuation_method_applicability import (
        DomainCheck, ValuationMethodApplicabilityInput, evaluate_method_applicability)
    from dataclasses import asdict

    cutoff = _date(as_of)
    names = ("samsung", "samsung_cash", "samsung_operating", "samsung_balance",
             "samsung_rd", "samsung_capital_2019_2021", "samsung_segments", "samsung_market_reference", "samsung_source_review")
    inputs, fingerprints = {}, {}
    for name in names:
        raw = (HERE / (name + ".json")).read_bytes()
        inputs[name] = json.loads(raw)
        fingerprints[name + ".json"] = sha256(raw).hexdigest()

    def exact_periods(rows, first, last):
        if [r["period_end"] for r in rows] != [f"{y}-12-31" for y in range(first,last+1)]:
            raise ValueError("DOSSIER_PERIOD_COVERAGE")

    case = inputs["samsung"]
    cash, op, bal, rd, segments = (inputs[name] for name in
        ("samsung_cash","samsung_operating","samsung_balance","samsung_rd","samsung_segments"))
    extra = inputs["samsung_capital_2019_2021"]
    for rows, first, last in ((cash,2020,2025),(op,2020,2025),(bal,2022,2025),
                             (rd,2020,2025),(segments,2022,2025),(extra["balance"],2019,2021)):
        exact_periods(rows,first,last)
    exact_periods([extra["operating_2019"]],2019,2019)
    kw = dict(issuer=case["issuer"],currency=case["currency"],as_of=as_of)
    industrial = dict(kw,industry="SEMICONDUCTOR")
    reports = {
        "earnings_and_share_classes": replay(case,as_of=as_of,sources=sources,cycle_report=cycle_report),
        "cash": capex_diagnostics(cash,**kw),
        "reinvestment": reinvestment_diagnostics(op,cash,**kw),
        "book_capital": operating_capital_scenarios(bal,op[-4:],**industrial),
        "economic_profit": economic_profit_scenarios(bal,op[-4:],rd,**industrial),
        "long_horizon_capital": long_horizon_capital_diagnostics(extra["balance"]+bal,
            [extra["operating_2019"]]+op,**industrial),
        "segments": segment_diagnostics(segments,op[-4:],cash[-4:],as_of=as_of),
    }
    market = inputs["samsung_market_reference"]
    if (market["issuer"] != case["issuer"] or market["currency"] != case["currency"]
            or not _date(market["session_date"]) <= _date(market["known_by"]) < cutoff
            or market["evidence_status"] != "SECONDARY_REPORT_ONLY"
            or market["primary_row_verified"] is not False
            or not 0 < _money(market["sovereign_10y_pct"]) <= 30):
        raise ValueError("MARKET_REFERENCE_SCOPE")
    if any(market[k] is not None for k in ("quote_ordinary","quote_preference","ordinary_beta",
            "preference_beta","equity_risk_premium_pct","marginal_debt_cost_pct",
            "target_capital_structure","actual_wacc_pct")):
        raise ValueError("UNAPPROVED_MARKET_INPUT")
    from normalized_earnings import _ref
    _ref(market["primary_source_ref"])
    if len(market["source_refs"]) < 2:
        raise ValueError("MARKET_REFERENCE_SOURCES")
    for ref in market["source_refs"]:
        _ref(ref)

    source_review = source_review_reference(inputs["samsung_source_review"],as_of=as_of)

    # One explicit dependency map rather than a new price-producing model.
    # These are still missing even if optional raw checks match limited cells.
    blockers = {
        "SOURCE_ACCEPTANCE": "Independent exact-cell and vintage review of all used filings, rights and movements.",
        "CLASS_RIGHTS": "Current diluted/outstanding share bridges and future distribution/liquidation economics per class.",
        "SAME_SESSION_QUOTES": "Official KRX final regular close for both classes, same session and action basis.",
        "KRW_10Y_PRIMARY": "Primary KOFIA/ECOS 10-year sovereign yield row; secondary report not approval.",
        "CLASS_BETA_ERP": "KRW matched total-return beta by class and documented ERP/vintage.",
        "DEBT_COST_STRUCTURE": "Marginal issuer borrowing cost, market-value claim structure and lease/NCI policy.",
        "NORMAL_EARNINGS": "Reviewed after-tax parent nonrecurring and full-cycle/structural normalization.",
        "NORMAL_CASH_REINVESTMENT": "Normal operating WC, tax, lease, SBC, maintenance/growth and cash entitlement bridge.",
        "CAPITAL_GROWTH": "Comparable operating capital, normalized incremental return and sustainable reinvestment.",
        "ENTERPRISE_EQUITY_BRIDGE": "Dated excess cash/nonoperating assets, gross debt, other claims and NCI without overlap.",
        "SEGMENT_ECONOMICS": "Segment cash/investment, other/central scope, peer/discount assumptions.",
        "RESIDUAL_INCOME_BASIS": "Reviewed opening book capital and future economic profit path, cost and residual value.",
        "PEER_MULTIPLES": "Comparable period, class and accounting-basis multiples, independently reviewed.",
        "FORWARD_RETURN": "Exit price and distributions with explicit horizon and probabilities, not intrinsic-value gap.",
    }
    common = ("SOURCE_ACCEPTANCE","CLASS_RIGHTS","SAME_SESSION_QUOTES")
    discount = ("KRW_10Y_PRIMARY","CLASS_BETA_ERP")
    deps = {
        "FCFE_DCF":common+discount+("NORMAL_EARNINGS","NORMAL_CASH_REINVESTMENT","CAPITAL_GROWTH"),
        "FCFF_DCF":common+discount+("DEBT_COST_STRUCTURE","NORMAL_CASH_REINVESTMENT","CAPITAL_GROWTH","ENTERPRISE_EQUITY_BRIDGE"),
        "NORMALIZED_PE":common+("NORMAL_EARNINGS","PEER_MULTIPLES"),
        "EVA_RESIDUAL_INCOME":common+discount+("DEBT_COST_STRUCTURE","RESIDUAL_INCOME_BASIS","CAPITAL_GROWTH","ENTERPRISE_EQUITY_BRIDGE"),
        "SOTP":common+discount+("DEBT_COST_STRUCTURE","SEGMENT_ECONOMICS","ENTERPRISE_EQUITY_BRIDGE"),
        "EV_EBITDA":common+("NORMAL_EARNINGS","PEER_MULTIPLES","ENTERPRISE_EQUITY_BRIDGE"),
    }
    methods = {}
    for method, needed in deps.items():
        gate = evaluate_method_applicability(ValuationMethodApplicabilityInput(
            case_id="SAMSUNG_INTEGRATED_PILOT",method_id=method,semantic_status="MISSING",
            semantic_artifact_ref="QT05:integrated_dossier",
            domain_checks=tuple(DomainCheck(k,False,k,("QT05:unresolved_inputs",)) for k in needed)))
        methods[method] = {"gate":asdict(gate),"missing_inputs":list(needed),
            "fair_value_by_class":None}
    return {"schema":"QT-VALUATION-DOSSIER-v1","state":"COMPLETE_WITH_BLOCKERS",
            "exclusive_replay_cutoff":as_of,"valuation_date":None,
            "fixture_sha256":fingerprints,"fixture_hashes_are_source_acceptance":False,
            "reports":reports,"market_reference":market,"source_review":source_review,"unresolved_inputs":blockers,
            "methods":methods,"cross_method_comparison":{"state":"BLOCKED","reason":"NO_ACCEPTED_COMPARABLE_METHODS",
            "eligible_method_count":0,"fair_value":None},
            "expected_total_return_pct":None,"margin_of_safety":None,
            "independent_review":False,"valuation_authorized":False,
            "decision_authorized":False,"order_authorized":False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="Directory of pinned official PDFs and DART HTML")
    parser.add_argument("--cycle-report", type=Path, help="JSON output of the pinned Issue 171 reproduce.py")
    parser.add_argument("--as-of", default="2026-12-12", help="Exclusive UTC date cutoff")
    parser.add_argument("--dossier", action="store_true", help="Replay all pilot modules and method blockers")
    args = parser.parse_args()
    result = (integrated_dossier(as_of=args.as_of,sources=args.sources,cycle_report=args.cycle_report)
              if args.dossier else replay(json.loads((HERE / "samsung.json").read_text()), as_of=args.as_of,
                            sources=args.sources, cycle_report=args.cycle_report))
    print(json.dumps(result, indent=2))
