# QT-CL-26-03 native integration seam (HOLD)

Base: 6f01366b8b6c06324b50a29fc03ffaffdcff1560 (draft #173). Source-only isolated candidate. The QT-CL-26-02 ZIP was not accessible; this is not a port of its UI/session implementation.

Uses the existing strict Vault selector, feature evidence, indicator catalog/functions and existing TechnicalEngine.chart_spec. No legacy calculation replaced. Synthetic daily data only; no automatic registration, provider access, account, paid model, orders or deployment.

Reproduce from repository root:
```sh
PYTHONPATH=.:research/market_data_vault python -m unittest discover -s research/market_data_vault -p test_chart_lab_bridge.py -v
```
Tests authored, not run in the current environment (direct repository clone DNS failed). Remaining gates: original ZIP integration; renderer acceptance; real data rights/PIT/calendar/action gates; authentication/session integration; full regression and independent review. No operational acceptance.
