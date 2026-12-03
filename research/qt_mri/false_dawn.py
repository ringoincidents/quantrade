"""QT-MRI FALSE DAWN: synthetic, descriptive, no signal or trade authority."""
from datetime import datetime, timedelta
from hashlib import sha256
import json

# +1 means the named condition is observed, -1 its explicit opposite.
# TTLs are exploratory clock-hour bounds, not validated market calendars.
FEATURES = {"trend_weak": 96, "rebound": 96, "breadth_weak": 96,
            "retail_reentry": 168, "leverage_rising": 168,
            "defensive_rotation": 168, "credit_stress": 168,
            "earnings_weak": 336}
RULES = {
    "FALSE_DAWN": {"trend_weak": 1, "rebound": 1, "breadth_weak": 1,
                   "retail_reentry": 1, "leverage_rising": 1,
                   "defensive_rotation": 1, "credit_stress": 1, "earnings_weak": 1},
    "RECOVERY": {"trend_weak": -1, "rebound": 1, "breadth_weak": -1,
                 "credit_stress": -1, "earnings_weak": -1},
    "RANGE": {"rebound": 1, "trend_weak": 0, "breadth_weak": 0,
              "credit_stress": 0, "earnings_weak": 0},
}


def stamp(value):
    t = datetime.fromisoformat(value)
    if t.utcoffset() is None:
        raise ValueError("TIMEZONE_REQUIRED")
    return t


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()


def analyze(asset, cutoff, rows, *, mode):
    if mode != "SYNTHETIC":
        raise ValueError("SYNTHETIC_ONLY")
    t = stamp(cutoff)
    seen = {}
    rejected = {}
    for row in rows:
        name = row["feature"]
        if name not in FEATURES or name in seen or name in rejected:
            raise ValueError("UNKNOWN_OR_DUPLICATE_FEATURE")
        if row["asset"] != asset or row["kind"] != "SYNTHETIC":
            raise ValueError("IDENTITY_OR_MODE")
        if type(row["value"]) is not int or row["value"] not in (-1, 0, 1):
            raise ValueError("FEATURE_VALUE")
        if not isinstance(row["ref"], str) or not row["ref"].startswith("fixture:"):
            raise ValueError("EVIDENCE_REF")
        observed, available, first_seen = map(stamp, (row["observed"], row["available"], row["first_seen"]))
        if not observed <= available <= first_seen <= t:
            rejected[name] = "NOT_ASOF"
        elif t - observed > timedelta(hours=FEATURES[name]):
            rejected[name] = "STALE"
        else:
            seen[name] = row
    cases = {}
    for hypothesis, conditions in RULES.items():
        support, counter, unknown = [], [], []
        for name, direction in conditions.items():
            if name not in seen:
                unknown.append(name)
            elif seen[name]["value"] == direction:
                support.append(name)
            else:
                counter.append(name)
        cases[hypothesis] = {"support": support, "counter": counter, "unknown": unknown}
    return {"asset": asset, "cutoff": cutoff, "mode": mode,
            "input_sha": digest(sorted(rows, key=lambda x: x["feature"])),
            "cases": cases, "rejected": rejected,
            "missing": sorted(set(FEATURES) - set(seen)),
            "state": "BLOCKED_INPUT" if len(seen) != len(FEATURES) else "DESCRIPTIVE_ONLY",
            "forecast_probability": None, "trade_authorized": False,
            "production_authorized": False}
