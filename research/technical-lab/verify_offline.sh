#!/usr/bin/env bash
# Run from any directory. Requires Node, Python and openpyxl already installed.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

run() {
    printf '\n%q ' "$@"
    printf '\n'
    "$@"
    printf 'Exit 0\n'
}

run node --version
run python --version
for file in *.mjs; do run node --check "$file"; done
for tool in run batch run_events audit_universe calendar_event_audit; do
    run node "$tool.mjs" --self-test
done
for file in test_*.mjs; do run node "$file"; done
run python -m unittest discover -p 'test_*.py'
run node audit_semi_monthly.mjs semi_monthly_run_46142381437.json "$scratch/semi.json"
run node transfer_diagnostics.mjs transfer_batch1.json transfer_batch2.json transfer_batch3.json "$scratch/transfer.json"
sha() { sha256sum "$1" | cut -d' ' -f1; }
annual=annual_filing_pilot_nvda_amd.json
facts=multicycle_filing_facts.json
run python annual_filing_compare.py "$annual" "$(sha "$annual")" "$scratch/annual.json"
for tool in balance_quality earnings_bridge segment_bridge; do
    primary=$annual
    if [[ $tool == segment_bridge ]]; then primary=$facts; fi
    pilot=${tool}_pilot.json
    run python "$tool.py" "$primary" "$(sha "$primary")" "$pilot" "$(sha "$pilot")" "$scratch/$tool.json"
done

run python - "$scratch" <<'PY'
import json
import sys
from pathlib import Path

scratch = Path(sys.argv[1])
comparisons = {
    "semi": "semi_monthly_audit_46142642117",
    "transfer": "transfer_diagnostics_report",
    "annual": "annual_filing_run_46207618654",
    "balance_quality": "balance_quality_run_46208236349",
    "earnings_bridge": "earnings_bridge_run_46211327693",
    "segment_bridge": "segment_bridge_run_46213089179",
}
for name, archive in comparisons.items():
    actual = json.loads((scratch / f"{name}.json").read_bytes())
    expected = json.loads(Path(f"{archive}.json").read_bytes())
    expected.pop("runId", None)
    if name == "transfer":
        actual, expected = actual["results"], expected["results"]
    assert actual == expected, name
    print(f"{name}: matches archived result")

from multicycle_earnings import calc, PIN

archive = json.loads(Path("multicycle_run_46211767712.json").read_bytes())
facts = json.loads(Path("multicycle_filing_facts.json").read_bytes())
assert archive["wsts_sha256"] == PIN
# This verifies downstream arithmetic on the saved aggregate, without reproducing workbook extraction.
annual_billings = {int(year): amount for year, amount in archive["annual_billings_usd_bn"].items()}
result = calc(facts, annual_billings)
assert all(archive[key] == value for key, value in result.items())
print("multicycle: matches archived calculation from saved annual aggregate")
PY
