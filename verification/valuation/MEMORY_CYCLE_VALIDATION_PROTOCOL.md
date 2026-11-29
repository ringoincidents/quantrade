# Memory-cycle signal validation protocol v1 — 2026-11-29

Status: research-only. Historical dataset and prior DS outcomes already known; this is not a blinded preregistration. This protocol is frozen before computing the new diagnostic. Any subsequent changes need a new version and separate evaluation.

## Retrospective diagnostic
- Predictor: quarterly mean of Bank of Korea DRAM export price index as reproduced in the Federal Reserve July 17, 2026 accessible data table (single published vintage). Use only complete quarters, no interpolation.
- Outcome: quarterly Samsung DS operating margin change, percentage points, from #167. Signal: sign of quarter-on-quarter percentage change in price index.
- Compare contemporaneous and one/two-quarter lag signs on exactly the same target quarters, 2023Q4–2026Q1. Include always-up and last-margin-change sign baselines. Ties are a distinct direction; no trimming or tuning. Report n, hits, accuracy, Pearson correlation of continuous changes, and actual up/down counts. These are descriptive, not point-in-time forecasts: the Fed vintage appeared in July 2026; historical release dates/revisions are unknown.
- No peak definition inferred from margins; no securities returns or tradability claim. Inventory, capex, physical volume and NAND lag tests remain blocked until matched observations exist.

## Prospective validation contract (not yet running)
- Origin: recorded first public release timestamp of verified source vintage, not period end; archive only within existing authorized storage policy. Forecast target: first full calendar quarter beginning strictly after origin; outcome DS margin change vs immediately preceding quarter. Require target baseline margin and outcome in original issuer releases, not restated figures. One forecast per target, earliest eligible origin; same origins for benchmarks.
- Predictors fixed initially: sign of QoQ DRAM export-price index change; separate NAND price, physical bit shipments, physical inventory and gross cash PP&E indicators only after their semantic definitions, release history and rights are documented. No forecasts treated as observed prices. No mixed fiscal period splicing. No composite weights until registered in a separate protocol.
- Baseline: always up and latest available DS margin-change direction at origin. Compare balanced accuracy and direction accuracy, coverage; report uncertainty with serial-dependence-aware method specified before evaluation. Require >=24 completed non-overlapping targets, >=6 observed up and >=6 down, independent review, no missing-outcome imputation. No automatic adoption, even if criteria met. Future holdout not yet available.
- Rights, first-vintage availability, source identity and segment comparability unresolved. No scheduled collection, no trading, no value estimates.
