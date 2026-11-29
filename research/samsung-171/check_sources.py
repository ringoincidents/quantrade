"""Check official receipt tables and the Fed figure against the offline inputs.

Pass a private scratch directory with the source files in source-catalog.json.
Uses externally retrieved HTML, with no authentication or network calls.
"""
import argparse
import json
import re
from calendar import month_name
from datetime import date
from decimal import Decimal
from pathlib import Path

from bs4 import BeautifulSoup
from dram_price_lag import monthly
from public_input_audit import FACTS
from public_readiness import flow_reference

INCOME_LABELS = {
    "revenue": "매출액",
    "operating_income": "영업이익",
    "net_income": "순이익",
    "parent_income": "지배기업 소유주지분",
    "nci_income": "비지배지분",
}
CASH_LABELS = {
    "operating_cash_flow": "영업활동현금흐름",
    "ppe_acquisition_outflow": "유형자산의 취득",
    "intangible_acquisition_outflow": "무형자산의 취득",
}
BALANCE_LABELS = {"assets": "자산총계", "liabilities": "부채총계", "equity": "자본총계"}


def tables(path):
    soup = BeautifulSoup(path.read_bytes(), "html.parser")
    return [
        [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"], recursive=False)]
        for row in soup.find_all("tr")
    ]


def verify_rows(rows, names, expectations, columns):
    for key, label in names.items():
        matched = []
        for line in rows:
            if not line or len(line) <= max(columns):
                continue
            normalized = re.sub(r"\s+\(주[\d, ]+\)$", "", line[0])
            if key == "net_income":
                normalized = re.sub(r"^(당기|분기)", "", normalized)
            if normalized == label and all(line[i] for i in columns):
                matched.append(tuple(int(line[i].replace(",", "").replace("(", "-").replace(")", "")) for i in columns))
        expected = expectations[key]
        if key in ("ppe_acquisition_outflow", "intangible_acquisition_outflow"):
            expected = tuple(-value for value in expected)
        if matched != [expected]:
            raise ValueError(f"{key}: expected one exact signed row {expected}, found {matched}")


def run(root):
    annual, prior, current = flow_reference()
    keys = tuple(INCOME_LABELS) + tuple(CASH_LABELS)
    annual_actual = {k: (v,) for k, v in zip(keys, annual.values)}
    annual_actual.update({k: (FACTS[k][0],) for k in BALANCE_LABELS})
    nine_month = {k: (new, old) for k, old, new in zip(keys, prior.values, current.values)}
    nine_month.update({"assets": (791841881,), "liabilities": (177730304,), "equity": (614111577,)})
    for label, fields, num in ((BALANCE_LABELS, "balance", 20), (INCOME_LABELS, "income", 21), (CASH_LABELS, "cash", 24)):
        verify_rows(tables(root / f"dart25-{num}"), label, annual_actual, (1,))
        cols = {"balance": (1,), "income": (2, 4), "cash": (1, 2)}[fields]
        verify_rows(tables(root / f"dart26-{num}"), label, nine_month, cols)
    observed = tables(root / "fed")
    anchor = observed.index(["Period", "Korean export price index: DRAM", "Korean export price index: semiconductors"])
    for row, expected in zip(observed[anchor + 1:anchor + 66], monthly(), strict=True):
        month, year = row[0].split()
        iso = date(int(year), list(month_name).index(month), 1).isoformat()[:7]
        if iso != expected["month"] or Decimal(row[1]) != Decimal(expected["level"]):
            raise ValueError(f"DRAM Figure 3 mismatch in {iso}")
    print(json.dumps({"dart_exact_cells": 30, "fed_monthly_rows": 65, "status": "MATCH"}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    run(parser.parse_args().sources)
