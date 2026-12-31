"""Recompute Issue 171 diagnostics and retain method-specific null gates."""
import json
from decimal import Decimal, localcontext

import dram_price_lag
import ds_quarterly_cycle
import memory_peer_evidence
import micron_capacity_pipeline
import public_readiness
import samsung_cycle
from method_gate import digest

AS_OF = "2026-11-29T11:24:28+09:00"  # Issue opened; evidence retrieved later that day.
CONTEXT = {"as_of": AS_OF, "scope": "DATED_PUBLIC_REFERENCE_AUDIT"}


def report():
    flows = public_readiness.flow_reference()
    ttm = public_readiness.ttm(flows, as_of=AS_OF)
    annual = samsung_cycle.evaluate(**CONTEXT)
    revenue = Decimal(ttm["revenue"]) / 1_000_000
    ebit = Decimal(ttm["operating_income"]) / 1_000_000
    # Note 24 comparative actuals, same consolidated accounting scope as CFS.
    da = 43_605_740 + 3_320_852 - 32_248_891 - 2_445_669 + 35_482_069 + 2_654_854
    with localcontext() as ctx:
        ctx.prec = 50
        margin_points = annual["report"]["historical_margin_pct"]
        sensitivity = {}
        for key in ("p25", "median", "p75"):
            margin = Decimal(margin_points[key])
            conditional_ebit = revenue * margin / 100
            sensitivity[key] = {
                "margin_pct": str(margin),
                "ebit_krw_trillion": str(round(conditional_ebit, 4)),
                "fcff_krw_trillion_tax_25_reinvestment_pct_sales": {
                    str(pct): str(round(conditional_ebit * Decimal(".75") - revenue * pct / 100, 4))
                    for pct in (0, 5, 10)
                },
            }
        body = {
            "as_of": AS_OF,
            "status": "COMPLETE_WITH_BLOCKERS",
            "ttm_krw_million": ttm,
            "ttm_operating_margin_pct": str(round(100 * ebit / revenue, 6)),
            "historical_da_krw_million": da,
            "historical_ebit_plus_da_krw_million": ttm["operating_income"] + da,
            "memory_package_output_thousand_1gb_equivalent": {
                "2025_9m": 1_638_875_991,
                "2026_9m": 2_000_437_183,
                "yoy_pct": str(round((Decimal(2_000_437_183) / 1_638_875_991 - 1) * 100, 6)),
            },
            "conditional_grid_no_forecast": sensitivity,
            "historical_diagnostics": {
                "annual": annual,
                "ds": ds_quarterly_cycle.evaluate(**CONTEXT),
                "dram": dram_price_lag.evaluate(**CONTEXT),
                "micron": micron_capacity_pipeline.evaluate(**CONTEXT),
            },
            "peer_quarter_margin_pct": {
                "Samsung_DS": str(round(100 * Decimal(106_536_477) / 147_104_100, 6)),
                "SK_hynix_CFS": str(round(100 * Decimal(83_333_818) / 104_615_483, 6)),
                "Micron_CFS": str(round(100 * Decimal(43_751) / 54_229, 6)),
            },
            "valuation": dict.fromkeys(("FCFF", "FCFE", "REVERSE_DCF", "PER", "EV_EBITDA")),
            "accepted_market_inputs": dict.fromkeys(("close_005930", "close_005935", "risk_free_10y", "market_wacc")),
        }
    return {"report": body, "sha256": digest(body)}


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, ensure_ascii=False))
