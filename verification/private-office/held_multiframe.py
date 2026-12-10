"""Local snapshot-time summaries of the bounded, provider-adjusted daily sample."""
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from itertools import groupby
from zoneinfo import ZoneInfo

from indicators import sma
from multiframe import bounds
from portfolio_projection import require

DAY = timedelta(days=1)
MARKET_ZONES = {"USD": "America/New_York", "KRW": "Asia/Seoul"}


def summarize_frame(sessions, today, frame):
    periods = []
    eligible_closes = []
    previous_end = None
    for (start, end), group in groupby(sessions, lambda item: bounds(item[0], frame)):
        rows = list(group)
        first, last = rows[0][0], rows[-1][0]
        elapsed = end < today
        gap_before = previous_end is not None and start > previous_end + DAY
        # Weekdays are diagnostic candidates only. Holidays and missing feed
        # observations cannot be distinguished without the venue calendar.
        through = min(end, today)
        weekdays = sum((start + i * DAY).weekday() < 5 for i in range((through - start).days + 1))
        unobserved = weekdays - sum(day.weekday() < 5 for day, _ in rows)
        if gap_before:
            eligible_closes = []
        if elapsed:
            # Never use a truncated edge, ambiguous missing weekday or the
            # latest (possibly partial) daily bar in the moving average.
            if unobserved or last == sessions[-1][0]:
                eligible_closes = []
            else:
                eligible_closes.append(float(rows[-1][1]["close"]))
        with localcontext() as context:
            context.prec = 50  # <=400 values of up to 24 integer and 12 fractional digits
            volume = sum(Decimal(bar["volume"]) for _, bar in rows)
        periods.append({
            "period_start": start.isoformat(), "period_end": end.isoformat(),
            "calendar_state": "ELAPSED" if elapsed else "IN_PROGRESS",
            "first_session": first.isoformat(), "last_session": last.isoformat(),
            "observed_days": len(rows), "unobserved_weekdays_through_cutoff": unobserved,
            "empty_periods_before": gap_before,
            "open": rows[0][1]["open"], "close": rows[-1][1]["close"],
            "high": max((bar["high"] for _, bar in rows), key=Decimal),
            "low": min((bar["low"] for _, bar in rows), key=Decimal),
            "volume": str(volume),
        })
        previous_end = end
    current_start, _ = bounds(today, frame)
    if previous_end is None or previous_end + DAY < current_start:
        eligible_closes = []
    avg = sma(eligible_closes, 5)[-1] if eligible_closes else None
    return {"periods": periods, "current_period_observed": bool(periods and previous_end >= today),
            "elapsed_sma5": avg, "sma5_state": "INSUFFICIENT_HISTORY" if avg is None else "REFERENCE_ONLY"}


def observed_multiframe(bars, currency, cutoff):
    require(currency in MARKET_ZONES and cutoff.utcoffset() is not None, "MULTIFRAME_SCOPE")
    require(0 < len(bars) <= 400, "MULTIFRAME_DAILY_LIMIT")
    zone = ZoneInfo(MARKET_ZONES[currency])
    sessions = []
    for bar in bars:
        timestamp = datetime.fromisoformat(bar["timestamp"])
        require(timestamp.utcoffset() is not None and timestamp <= cutoff, "RESEARCH_BAR_TIME")
        day = timestamp.astimezone(zone).date()
        require(not sessions or sessions[-1][0] < day, "MULTIFRAME_SESSION_ORDER")
        sessions.append((day, bar))
    today = cutoff.astimezone(zone).date()
    return {
        "observation_cutoff": cutoff.isoformat(), "timezone": zone.key, "basis": "PROVIDER_ADJUSTED_REQUEST",
        "state": "OBSERVED_REFERENCE", "calendar_verified": False, "corporate_actions_verified": False,
        "finality_verified": False, "rights_verified": False, "order_authorized": False,
        "decision_authorized": False,
        "frames": {frame: summarize_frame(sessions, today, frame) for frame in ("W", "M", "Y")},
    }
