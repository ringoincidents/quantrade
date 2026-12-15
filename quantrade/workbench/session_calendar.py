"""Bounded, source-reviewed calendar reference. No production authorization.

This module separates scheduled regular close, plan eligibility and observed
provider availability. It does NOT attest exceptional closures, provider
finality, data rights or an authenticated approval.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

VERSION = "2026-12-04-reference-v2"
US_ZONE = ZoneInfo("America/New_York")
KR_ZONE = ZoneInfo("Asia/Seoul")
NY_SOURCE = "https://www.nyse.com/trade/hours-calendars"
NASDAQ_SOURCE = "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule"
KR_SOURCE = "https://global.krx.co.kr/contents/GLB/06/0602/0602010201/GLB0602010201T1.jsp"
MASSIVE_SOURCE = "https://massive.com/knowledge-base/article/on-the-free-basic-plan-when-can-i-pull-the-previous-trading-days-data"

# Deliberately bounded reference through year end; not actual session evidence.
# KRX December uses published regular-session/holiday rules, not a live calendar.
# Ordinary weekdays are reference schedules, not actual-exchange close evidence.
START = date(2026,11,23)
END = date(2026,12,31)
HOLIDAYS = frozenset({date(2026,11,26),date(2026,12,25)})
EARLY_CLOSE = {date(2026,11,27):time(13),date(2026,12,24):time(13)}
KR_START = date(2026,12,1)
KR_HOLIDAYS = frozenset({date(2026,12,25),date(2026,12,31)})

@dataclass(frozen=True)
class Session:
    market: str
    session_date: date
    close_at: datetime
    source: str
    version: str = VERSION

def require_aware(value):
    if not isinstance(value,datetime) or value.utcoffset() is None:
        raise ValueError("INVALID_AS_OF")

def us_scheduled_session(market, day):
    if market not in ("XNYS","XNAS"):
        raise ValueError("CALENDAR_MARKET_UNVERIFIED")
    if not START <= day <= END:
        raise ValueError("CALENDAR_OUTSIDE_COVERAGE")
    if day.weekday() >= 5 or day in HOLIDAYS:
        return None
    return Session(market,day,datetime.combine(day,EARLY_CLOSE.get(day,time(16)),US_ZONE),
                   NY_SOURCE if market=="XNYS" else NASDAQ_SOURCE)

def kr_scheduled_session(day):
    if not KR_START <= day <= END:
        raise ValueError("CALENDAR_OUTSIDE_COVERAGE")
    if day.weekday() >= 5 or day in KR_HOLIDAYS:
        return None
    return Session("KRX",day,datetime.combine(day,time(15,30),KR_ZONE),KR_SOURCE)

def latest_scheduled_close(market, as_of):
    require_aware(as_of)
    if market not in ("XNYS","XNAS","KRX"):
        raise ValueError("CALENDAR_MARKET_UNVERIFIED")
    zone,start=(KR_ZONE,KR_START) if market=="KRX" else (US_ZONE,START)
    day=as_of.astimezone(zone).date()
    if not start <= day <= END:
        raise ValueError("CALENDAR_OUTSIDE_COVERAGE")
    while day >= start:
        session=kr_scheduled_session(day) if market=="KRX" else us_scheduled_session(market,day)
        if session is not None and session.close_at <= as_of:
            return session
        day-=timedelta(days=1)
    raise ValueError("NO_COMPLETED_SESSION_IN_COVERAGE")

def massive_basic_eligible_at(session):
    if session.market not in ("XNYS","XNAS"):
        raise ValueError("PROVIDER_MARKET_MISMATCH")
    # Plan's date boundary, not a guarantee of actual publication/finality.
    return datetime.combine(session.session_date+timedelta(days=1),time(0),US_ZONE)

def assess(market, as_of, *, declared_session=None):
    """Reference assessment, never an executable trade/entry signal."""
    try:
        expected=latest_scheduled_close(market,as_of)
    except ValueError as e:
        return {"state":"BLOCKED","reason":str(e),"calendar_version":VERSION,
                "decision_authorized":False}
    eligible=None if market=="KRX" else massive_basic_eligible_at(expected)
    state=("PROVIDER_PUBLICATION_UNVERIFIED" if eligible is None else
           "PLAN_ELIGIBLE_UNVERIFIED" if as_of>=eligible else "PUBLICATION_WINDOW_PENDING")
    if declared_session is not None and declared_session!=expected.session_date.isoformat():
        state="SESSION_MISMATCH"
    return {"state":state,"reason":"REFERENCE_ONLY_NO_ACTUAL_CLOSE_ATTESTATION",
            "market":market,"session_date":expected.session_date.isoformat(),
            "scheduled_close":expected.close_at.isoformat(),
            "plan_eligible_at":eligible.isoformat() if eligible else None,"calendar_version":VERSION,
            "calendar_source":expected.source,"provider_source":None if market=="KRX" else MASSIVE_SOURCE,
            "actual_finality_verified":False,"decision_authorized":False}
