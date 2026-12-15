"""SEC observed-only handoff to the existing fundamental evidence contract.

Not a live valuation adapter: keep the synthetic dossier/FCFF gate intact.
"""
from dataclasses import asdict
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from quantrade.capabilities.fundamental_evidence import (
    FundamentalObservation, FundamentalProviderMetadata, FundamentalQuery,
    StaticFundamentalObservationProvider,
)

from quantrade.capabilities.valuation_method_applicability import (
    DomainCheck, ValuationMethodApplicabilityInput, evaluate_method_applicability,
)

MAP = {
    "Assets": "TOTAL_ASSETS:BS:CURRENT_PERIOD",
    "Liabilities": "TOTAL_LIABILITIES:BS:CURRENT_PERIOD",
    "StockholdersEquity": "TOTAL_EQUITY:BS:CURRENT_PERIOD",
    "RevenueFromContractWithCustomerExcludingAssessedTax": "REVENUE:IS:CURRENT_PERIOD",
    "NetIncomeLoss": "NET_INCOME:IS:CURRENT_PERIOD",
    "NetCashProvidedByUsedInOperatingActivities": "OPERATING_CASH_FLOW:CF:CURRENT_PERIOD",
}
BALANCE = {"Assets", "Liabilities", "StockholdersEquity"}

def build_handoff(cik, acc, filing, rows, captured_at, facts_digest, filing_digest):
    """Require exact accession, period, form, filing day and annual duration."""
    found = {}
    for identity, end, value, unit, filed in rows:
        tag, start, accession, form = json.loads(identity)
        if accession != acc or end != filing["period"] or tag not in MAP:
            continue
        if form != filing["form"] or filed != filing["filed"] or unit != "USD":
            raise ValueError("SEC_FACT_FILING_MISMATCH")
        if tag in BALANCE:
            if start:
                continue
        elif not start or not 350 <= (date.fromisoformat(end)-date.fromisoformat(start)).days <= 380:
            continue
        if tag in found:
            raise ValueError("SEC_AMBIGUOUS_ANNUAL_FACT")
        found[tag] = Decimal(value)
    if datetime.fromisoformat(filing["accepted"]) > datetime.fromisoformat(captured_at):
        raise ValueError("SEC_FUTURE_FILING")
    observations = []
    for tag, value in sorted(found.items()):
        oid = hashlib.sha256((cik + acc + tag + filing["period"] + facts_digest).encode()).hexdigest()
        observations.append(FundamentalObservation(
            observation_id=oid, asset_id="SEC:CIK:" + cik, metric_key=MAP[tag],
            value=float(value), unit="USD", currency="USD",
            fiscal_period_end=filing["period"], published_at=filing["accepted"],
            retrieved_at=captured_at, source_provider="SEC_EDGAR_OBSERVED",
            source_document_id=acc, source_ref="https://data.sec.gov/api/xbrl/companyfacts/CIK" + cik + ".json",
            evidence_ref="vault:SEC:" + facts_digest + ":" + oid,
            normalization_method="ACCESSION_MATCHED_ANNUAL_US_GAAP",
            restated=filing["form"].endswith("/A"),
        ))
    provider = StaticFundamentalObservationProvider(observations, metadata=FundamentalProviderMetadata(
        provider_id="SEC_EDGAR_OBSERVED", provider_version="1", source_license="SEC_PUBLIC_FILING",
        network_required=False, model_required=False, point_in_time_capable=False))
    result = provider.query(FundamentalQuery(asset_id="SEC:CIK:" + cik, as_of=captured_at))
    # Do not pass the static provider's PIT selection label as verified evidence.
    output = []
    for row in result.observations:
        output.append(dict(row, point_in_time_selected=False, source_verified=False))
    missing = sorted(set(MAP)-set(found))
    balance_ok = (BALANCE <= set(found) and
                  found["Assets"] == found["Liabilities"] + found["StockholdersEquity"])
    # Real-source methods remain explicitly blocked by the EXISTING applicability gate.
    refs = ("vault:SEC:" + facts_digest, "vault:SEC_FILING:" + filing_digest)
    gates = [asdict(evaluate_method_applicability(ValuationMethodApplicabilityInput(
        case_id="SEC:" + cik + ":" + acc, method_id=method,
        semantic_status="MISSING", semantic_artifact_ref=refs[0],
        domain_checks=(
            DomainCheck("primary_document_review", False, "INDEPENDENT_REVIEW_PENDING", refs),
            DomainCheck("live_source_authority", False, "LIVE_VALUATION_SCOPE_BLOCKED", refs),
        ),
    ))) for method in ("FCFE_DCF", "FCFF_DCF", "PE", "EV_EBITDA")]
    return {"schema":"qt_sec_valuation_handoff_v1", "method_applicability":gates, "state":"BLOCKED_LIVE_VALUATION",
            "asset_id":"SEC:CIK:" + cik, "accession":acc, "as_of":captured_at,
            "fiscal_period_end":filing["period"], "observations":output,
            "exact_usd":{k:str(v) for k,v in found.items()},
            "missing_facts":missing, "simple_balance_identity_pass":balance_ok,
            "missing_valuation_inputs":["verified_ticker_mapping","primary_document_independent_review",
                "EBIT","tax_rate","depreciation","capex","operating_NWC_change",
                "market_debt","cash_and_claims","diluted_shares","price_and_quote_time",
                "WACC_assumptions","peer_comparables","FCFE_inputs"],
            "filing_sha256":filing_digest, "pit_verified":False, "independent_review":"PENDING",
            "valuation_authorized":False, "portfolio_authorized":False, "trade_authorized":False}
