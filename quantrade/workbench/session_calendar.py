"""Bounded, source-reviewed calendar reference. No production authorization.

This module separates scheduled regular close, plan eligibility and observed
provider availability. It does NOT attest exceptional closures, provider
finality, data rights or an authenticated approval.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

VERSION = "2026-11-28-reference-v1"
US_ZONE = ZoneInfo("America/New_York")
KR_ZONE = ZoneInfo("Asia/Seoul")
NY_SOURCE = "https://www.nyse.com/trade/hours-calendars"
NASDAQ_SOURCE = "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule"
KR_SOURCE = "https://global.krx.co.kr/contents/GLB/06/0602/0602010201/GLB0602010201T1.jsp"
MASSIVE_SOURCE = "https://massive.com/knowledge-base/article/on-the-free-basic-plan-when-can-i-pull-the-previous-trading-days-data"

# Deliberately bounded review window: Thanksgiving week and the next week.
# Ordinary weekdays are reference schedules, not actual-exchange close evidence.
START = date(2026,11,23)
END = date(2026,12,4)
HOLIDAYS = frozenset({date(2026,11,26)})
EARLY_CLOSE = {date(2026,11,27):time(13)}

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

def latest_scheduled_close(market, as_of):
    require_aware(as_of)
    if market not in ("XNYS","XNAS"):
        raise ValueError("CALENDAR_MARKET_UNVERIFIED")
    day=as_of.astimezone(US_ZONE).date()
    if not START <= day <= END:
        raise ValueError("CALENDAR_OUTSIDE_COVERAGE")
    while day >= START:
        session=us_scheduled_session(market,day)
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
    eligible=massive_basic_eligible_at(expected)
    state="PLAN_ELIGIBLE_UNVERIFIED" if as_of>=eligible else "PUBLICATION_WINDOW_PENDING"
    if declared_session is not None and declared_session!=expected.session_date.isoformat():
        state="SESSION_MISMATCH"
    return {"state":state,"reason":"REFERENCE_ONLY_NO_ACTUAL_CLOSE_ATTESTATION",
            "market":market,"session_date":expected.session_date.isoformat(),
            "scheduled_close":expected.close_at.isoformat(),
            "plan_eligible_at":eligible.isoformat(),"calendar_version":VERSION,
            "calendar_source":expected.source,"provider_source":MASSIVE_SOURCE,
            "actual_finality_verified":False,"decision_authorized":False}

def review_windows(market,day,*,official_session):
    """Explicit source-reviewed local session input. No extrapolated holidays.
    Candidate SOP timing only; no execution permission.
    """
    if market not in ("XKRX","XNYS","XNAS"):raise ValueError("UNSUPPORTED_MARKET")
    if not isinstance(official_session,dict) or official_session.get("session_date")!=day.isoformat() or not official_session.get("source") or not official_session.get("version"):
        raise ValueError("SESSION_EVIDENCE_REQUIRED")
    if official_session.get("market")!=market:raise ValueError("SESSION_MARKET_MISMATCH")
    if official_session.get("state")=="CLOSED":
        return {"state":"CLOSED_REFERENCE","windows":[],"order_authorized":False}
    if official_session.get("state")!="SCHEDULED":raise ValueError("SESSION_UNVERIFIED")
    zone=KR_ZONE if market=="XKRX" else US_ZONE
    o=datetime.fromisoformat(official_session["open_at"]);c=datetime.fromisoformat(official_session["close_at"])
    require_aware(o);require_aware(c)
    o=o.astimezone(zone);c=c.astimezone(zone)
    if o.date()!=day or c.date()!=day or c<=o:raise ValueError("SESSION_TIME_MISMATCH")
    mins=lambda n:timedelta(minutes=n)
    first=(o+mins(20 if market=="XKRX" else 30),o+mins(90))
    second=(c-mins(120),c-mins(60))
    windows=[]
    if first[0]<first[1]<=second[0]<second[1]<c:
        windows=[{"start":a.isoformat(),"end":b.isoformat()} for a,b in (first,second)]
    intraday=o+mins(180 if market=="XKRX" else 150)
    points={"precheck":o-mins(120),"final_precheck":o-mins(30),"open":o,
            "reconcile_open_orders":c-mins(60),"no_new_order_review":c-mins(30),"close":c}
    if intraday<c:points["intraday"]=intraday
    return {"state":"REFERENCE_WINDOWS" if windows else "DEFER_SHORT_OR_OVERLAPPING",
            "market":market,"session_id":day.isoformat(),"windows":windows,
            "points":{k:v.isoformat() for k,v in points.items()},
            "kst":{k:v.astimezone(KR_ZONE).isoformat() for k,v in points.items()},
            "source":official_session["source"],"version":official_session["version"],
            "actual_close_verified":False,"order_authorized":False}

def availability_diagnostic(availability,now,*,plan_expiry,broker_expiry_confirmed=False,explicit_approval=False):
    require_aware(now);require_aware(plan_expiry)
    out={"state":"DEFER","reason":"AVAILABILITY_UNKNOWN","existing_order_cancelled":False,
         "order_authorized":False,"auto_cancel_authorized":False}
    if not isinstance(availability,dict) or availability.get("state")!="AVAILABLE" or availability.get("explicit") is not True:return out
    try:
        at=datetime.fromisoformat(availability["at"]);require_aware(at)
        expiry=datetime.fromisoformat(availability["expiry"]) if availability.get("expiry") else at+timedelta(minutes=60)
        require_aware(expiry)
    except (ValueError,KeyError,TypeError):return out
    if not at<=now<expiry or plan_expiry<=now:return {**out,"reason":"AVAILABILITY_EXPIRED"}
    if not broker_expiry_confirmed or plan_expiry>expiry:return {**out,"reason":"UNSAFE_ORDER_VALIDITY"}
    if explicit_approval is not True:return {**out,"reason":"FOUNDER_APPROVAL_MISSING"}
    return {**out,"state":"REFERENCE_CONDITIONS_MET","reason":"NOT_EXECUTION_AUTHORITY"}

# Annual reference separate from the narrow F08 close-parity gate.
# Official NYSE and Nasdaq 2026 cash equity schedules reviewed 2026-11-29.
ANNUAL_VERSION="2026-11-29-us-annual-reference-v1"
ANNUAL_US_CLOSED=frozenset(date.fromisoformat(x) for x in (
    "2026-01-01","2026-01-19","2026-02-16","2026-04-03","2026-05-25",
    "2026-06-19","2026-07-03","2026-09-07","2026-11-26","2026-12-25"))
ANNUAL_US_EARLY=frozenset(date.fromisoformat(x) for x in ("2026-11-27","2026-12-24"))
KR_CLOSURE_NOTICE="https://kind.krx.co.kr/external/dst/notice/11637/%5B%ED%95%9C%EA%B5%AD%EA%B1%B0%EB%9E%98%EC%86%8C%5D%202026%EB%85%84%20%EC%98%AC%EB%B9%BC%EB%AF%B8%EA%B3%B5%EC%8B%9C%20%EC%95%88%EB%82%B4.pdf"
KR_NOTICE_CLOSED=frozenset(date.fromisoformat(x) for x in (
 "2026-02-16","2026-02-17","2026-02-18","2026-03-02","2026-05-01",
 "2026-05-25","2026-08-17","2026-09-24","2026-09-25","2026-10-05",
 "2026-10-09","2026-12-25","2026-12-31"))
def annual_reference(market,day):
    if not isinstance(day,date) or isinstance(day,datetime) or day.year!=2026:raise ValueError("ANNUAL_COVERAGE")
    if market not in ("XNYS","XNAS","XKRX"):raise ValueError("MARKET")
    kr=market=="XKRX"
    source=KR_CLOSURE_NOTICE if kr else NY_SOURCE if market=="XNYS" else NASDAQ_SOURCE
    out={"market":market,"session_date":day.isoformat(),"source":source,
         "version":"2026-11-29-kr-partial-notice-v1" if kr else ANNUAL_VERSION,
         "actual_close_verified":False,"special_closure_feed_verified":False,"order_authorized":False}
    if day.weekday()>=5 or day in (KR_NOTICE_CLOSED if kr else ANNUAL_US_CLOSED):
        return {**out,"state":"CLOSED","open_at":None,"close_at":None}
    if kr:return {**out,"state":"UNKNOWN","open_at":None,"close_at":None}
    return {**out,"state":"SCHEDULED","open_at":datetime.combine(day,time(9,30),US_ZONE).isoformat(),
            "close_at":datetime.combine(day,time(13 if day in ANNUAL_US_EARLY else 16),US_ZONE).isoformat()}
def scheduled_sessions_between(market,start_exclusive,end_inclusive):
    if start_exclusive>=end_inclusive or (end_inclusive-start_exclusive).days>366:raise ValueError("SESSION_RANGE")
    rows=[]
    for i in range(1,(end_inclusive-start_exclusive).days+1):
        ref=annual_reference(market,start_exclusive+timedelta(days=i))
        if ref["state"]=="UNKNOWN":raise ValueError("INCOMPLETE_SESSION_COVERAGE")
        if ref["state"]=="SCHEDULED":rows.append(ref)
    return rows


# Rolling public-reference collection calendar, NOT F08 close acceptance.
# US official 2027 NYSE/Nasdaq holiday calendar checked 2026-12-07.
# KR 2027 candidate holidays are provisional, not official session evidence.
PRICE_REFERENCE_VERSION="2026-12-07-reference-candidates-v2"
US_2027_CLOSED=frozenset(date.fromisoformat(x) for x in (
 "2027-01-01","2027-01-18","2027-02-15","2027-03-26","2027-05-31",
 "2027-06-18","2027-07-05","2027-09-06","2027-11-25","2027-12-24"))
US_2027_EARLY=frozenset({date(2027,11,26)})
KR_2027_PROVISIONAL=frozenset(date.fromisoformat(x) for x in (
 "2027-01-01","2027-02-08","2027-02-09","2027-03-01","2027-05-03",
 "2027-05-05","2027-05-13","2027-07-19","2027-08-16","2027-09-14",
 "2027-09-15","2027-09-16","2027-10-04","2027-10-11","2027-12-27","2027-12-31"))
PRICE_REFERENCE_SOURCES={
 "US_2027":["https://www.nyse.com/trade/hours-calendars","https://www.nasdaq.com/docs/2027-trading-calendar"],
 "KR_2027_PROVISIONAL":["https://global.krx.co.kr/contents/GLB/06/0602/0602010201/GLB0602010201T1.jsp","https://krxviz.com/calendar","https://atsview.com/calendar/2027"]}
def price_reference_candidates(now):
    require_aware(now)
    if not date(2026,12,7)<=now.astimezone(KR_ZONE).date()<=date(2027,12,31):
        raise ValueError("PRICE_REFERENCE_CALENDAR_EXPIRED")
    out={}
    for label,zone,closed in (("KRX",KR_ZONE,KR_NOTICE_CLOSED|KR_2027_PROVISIONAL),
                              ("US",US_ZONE,ANNUAL_US_CLOSED|US_2027_CLOSED)):
        d=now.astimezone(zone).date()-timedelta(days=1)
        while d.weekday()>=5 or d in closed:d-=timedelta(days=1)
        out[label]=d.isoformat()
    return out
