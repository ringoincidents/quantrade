"""Samsung segment research, no actual valuation authority."""
from decimal import Decimal, localcontext
from dataclasses import asdict
from normalized_earnings import _date, _money, _ref
from quantrade.capabilities.valuation_method_applicability import (
    DomainCheck, ValuationMethodApplicabilityInput, evaluate_method_applicability,
)

SEGMENTS = ("DX", "DS", "SDC", "HARMAN")
METRICS = ("revenue", "operating_profit", "depreciation", "amortization")


def segment_diagnostics(rows, operating_rows, cash_rows, *, as_of):
    """Preserve omitted other segment residuals; never infer segment capital."""
    if not 2 <= len(rows) <= 10 or len(rows) != len(operating_rows) or len(rows) != len(cash_rows):
        raise ValueError("SEGMENT_HISTORY_COVERAGE")
    cutoff = _date(as_of)
    output, prior = [], None
    with localcontext() as ctx:
        ctx.prec = 50
        for row, op, cash in zip(rows, operating_rows, cash_rows):
            end = _date(row["period_end"])
            for item in (row, op, cash):
                if (item["issuer"] != "Samsung Electronics" or item["currency"] != "KRW"
                        or item["unit"] != "MILLION_MAJOR" or _date(item["period_end"]) != end
                        or not end < _date(item["available_date"]) < cutoff):
                    raise ValueError("SEGMENT_SCOPE_DATE_OR_UNIT")
                _ref(item["source_ref"])
            if (row["basis"] != "REPORTED_SEGMENTS_WITH_INTERCOMPANY_RECONCILIATION"
                    or op["basis"] != "CONSOLIDATED_AS_REPORTED" or cash["basis"] != "CONSOLIDATED_AS_REPORTED"
                    or (end.month,end.day)!=(12,31) or (prior is not None and end.year!=prior+1)):
                raise ValueError("SEGMENT_PERIOD_OR_BASIS")
            prior=end.year
            if (type(row["printed_page"]) is not int or row["printed_page"]<=0
                    or row["other_segments_separately_disclosed"] is not False
                    or row["segment_assets_liabilities_disclosed"] is not False):
                raise ValueError("SEGMENT_DISCLOSURE_CONTRACT")
            if [s["segment"] for s in row["segments"]]!=list(SEGMENTS):
                raise ValueError("SEGMENT_COVERAGE")
            total={k:_money(row["consolidated"][k]) for k in METRICS}
            expected={"revenue":_money(op["revenue"]),"operating_profit":_money(op["operating_profit"]),
                      "depreciation":_money(cash["ppe_depreciation_including_rou"]),
                      "amortization":_money(cash["intangible_amortization"])}
            if total!=expected or total["revenue"]<=0:
                raise ValueError("CONSOLIDATED_PARITY")
            elim=_money(row["reported_intercompany_revenue"])
            if elim>0:
                raise ValueError("REVENUE_ELIMINATION_SIGN")
            sums={k:Decimal(0) for k in METRICS}
            parts={}
            for s in row["segments"]:
                v={k:_money(s[k]) for k in METRICS}
                if v["revenue"]<=0 or min(v["depreciation"],v["amortization"])<0:
                    raise ValueError("SEGMENT_METRIC_DOMAIN")
                for k in METRICS:
                    sums[k]+=v[k]
                parts[s["segment"]]={**{k:str(x) for k,x in v.items()},
                    "reported_margin_pct":str(v["operating_profit"]/v["revenue"]*100),
                    "ebit_plus_reported_da":str(v["operating_profit"]+v["depreciation"]+v["amortization"]),
                    "roic":None,"fcff":None}
            residual={k:total[k]-sums[k]-(elim if k=="revenue" else 0) for k in METRICS}
            output.append(dict(period_end=end.isoformat(),source_ref=row["source_ref"],
                printed_page=row["printed_page"],segments=parts,reported_intercompany_revenue=str(elim),
                unallocated_residual_after_reported_reconciliation={k:str(v) for k,v in residual.items()},
                consolidated={k:str(v) for k,v in total.items()}))
    gate=evaluate_method_applicability(ValuationMethodApplicabilityInput(
        case_id="SAMSUNG_SEGMENTS",method_id="SOTP",semantic_status="MISSING",
        semantic_artifact_ref="QT04H:segment_note",
        domain_checks=tuple(DomainCheck(k,False,k,(rows[-1]["source_ref"],)) for k in (
            "SEGMENT_CAPITAL_AND_CASH_FLOW_MISSING","OTHER_AND_CORPORATE_SCOPE_UNRESOLVED",
            "NORMALIZED_EBIT_AND_MULTIPLES_UNVERIFIED","PARENT_EQUITY_BRIDGE_AND_CLASS_RIGHTS_UNVERIFIED"))))
    return dict(state="SEGMENT_REFERENCE_ONLY",unit="MILLION_MAJOR",currency="KRW",years=output,
        sotp_gate=asdict(gate),enterprise_value=None,parent_equity_value=None,fair_value_by_class=None,
        valuation_authorized=False,decision_authorized=False,order_authorized=False)


def synthetic_sotp(case):
    """Synthetic enterprise sum and nonoverlapping gross-debt/asset bridge."""
    if case["scope"]!="SYNTHETIC_ONLY" or case["unit"]!="MAJOR" or case["currency"] not in {"KRW","USD"}:
        raise ValueError("SOTP_SYNTHETIC_SCOPE")
    date=_date(case["valuation_date"])
    parts=case["parts"]
    required=set(SEGMENTS)|{"OTHER"}
    if len(parts)!=len(required) or {p["id"] for p in parts}!=required:
        raise ValueError("SOTP_PART_COVERAGE")
    with localcontext() as ctx:
        ctx.prec=50
        def value(item):
            if (item["currency"]!=case["currency"] or item["unit"]!=case["unit"]
                    or _date(item["valuation_date"])!=date):
                raise ValueError("SOTP_BASIS_MISMATCH")
            _ref(item["source_ref"])
            return _money(item["value"])
        for p in parts:
            if p["basis"]!="ENTERPRISE_VALUE_EX_CORPORATE_BRIDGE":
                raise ValueError("SOTP_ENTERPRISE_BASIS")
        ev=sum(value(p) for p in parts)
        bridge=case["bridge"]
        keys={"corporate_and_elimination_pv","excess_cash","nonoperating_investments",
              "gross_financial_debt_including_leases","other_debtlike_claims","nci_value"}
        if set(bridge)!=keys or case["bridge_basis"]!="NONOVERLAPPING_GROSS_DEBT_AND_ASSETS":
            raise ValueError("SOTP_BRIDGE_COVERAGE")
        _ref(case["nonoverlap_ref"])
        v={k:value(x) for k,x in bridge.items()}
        if any(v[k]<0 for k in keys-{"corporate_and_elimination_pv"}):
            raise ValueError("SOTP_BRIDGE_SIGN")
        enterprise=ev+v["corporate_and_elimination_pv"]
        equity=enterprise+v["excess_cash"]+v["nonoperating_investments"]-v["gross_financial_debt_including_leases"]-v["other_debtlike_claims"]-v["nci_value"]
    return dict(state="SYNTHETIC_ARITHMETIC_ONLY",enterprise_value=str(enterprise),
        parent_equity_value=str(equity),fair_value_by_class=None,valuation_authorized=False,
        decision_authorized=False,order_authorized=False)
