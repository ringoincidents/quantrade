"""Owner-confirmed private price pilot; no public prices, no order authority.

Bounded rolling candidate sessions, not exchange finality. The US history is
split-adjusted provider bars, not verified regular-close or total returns.
All data and calculated indicators stay in this process; logs are status only.
"""
import math
import statistics
import os
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from quantrade.workbench.provider_probe import request_json
from indicators import sma, rsi_wilder, macd, atr_wilder, ma_geometry, volume_ratio

from price_packet import candidates, start_for, allowed_us_last
from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED, US_2027_CLOSED
DAY="2026-12-04" # offline fixture only
START="2025-12-05" # offline fixture only
ET=ZoneInfo("America/New_York")
def num(value):
    if isinstance(value,bool):raise ValueError("BAD_NUMBER")
    n=Decimal(str(value).replace(",",""))
    if not n.is_finite():raise ValueError("BAD_NUMBER")
    return n

def krx_report(data, symbol=None, *, day=DAY):
    rows=data["OutBlock_1"]
    if not isinstance(rows,list) or not rows:raise ValueError("EMPTY")
    seen=set();valid=[];excluded=0;target=False;quote=None
    for r in rows:
        if r["BAS_DD"]!=day.replace("-",""):raise ValueError("WRONG_SESSION")
        code=r["ISU_CD"]
        if not isinstance(code,str) or not code or code in seen:raise ValueError("DUPLICATE")
        seen.add(code)
        try:
            c=num(r["TDD_CLSPRC"]);change=num(r["FLUC_RT"])
            if c<=0:raise ValueError("NO_CLOSE")
        except (ValueError,ArithmeticError,KeyError,TypeError):
            excluded+=1;continue
        valid.append(change)
        if code==symbol:
            target=True
            quote={"asset_id":"KRX:005930","close":float(c),"change_pct":float(change),"currency":"KRW"}
    if not valid or (symbol and not target):raise ValueError("COVERAGE")
    return {"rows":len(rows),"eligible":len(valid),"excluded":excluded,"target_quote":quote,
            "up":sum(x>0 for x in valid),"down":sum(x<0 for x in valid),
            "flat":sum(x==0 for x in valid),"target_present":target,
            "breadth_fraction":sum(x>0 for x in valid)/len(valid)}

def scheduled_reference(day):
    """Weekdays excluding known US scheduled closures; not actual finality."""
    return day.weekday()<5 and day not in ANNUAL_US_CLOSED|US_2027_CLOSED

def window_status(dates, count):
    """Check a trailing window against the existing scheduled reference.

    A passing window is not an attestation of actual exchange finality,
    historical adjustments, publication timing or provider parity.
    """
    if count not in (21,61,200,205):raise ValueError("UNSUPPORTED_WINDOW")
    if len(dates)<count:return "INSUFFICIENT_BARS"
    d=date.fromisoformat(dates[-1])
    expected=[]
    while len(expected)<count:
        if d.year not in (2026,2027):return "CALENDAR_UNAVAILABLE"
        if scheduled_reference(d):expected.append(d.isoformat())
        d-=timedelta(days=1)
    return "SCHEDULED_REFERENCE_MATCH" if dates[-count:]==expected[::-1] else "SESSION_GAP"

def require_recent_sessions(dates):
    state=window_status(dates,61)
    if state=="CALENDAR_UNAVAILABLE":raise ValueError("RECENT_CALENDAR_UNAVAILABLE")
    if state!="SCHEDULED_REFERENCE_MATCH":raise ValueError("RECENT_SESSION_COVERAGE")

def require_long_sessions(dates):
    # SMA200 needs 200 closes; its five-bar slope and MA width change
    # require up to 205. The existing v4 wire schema requires ALL metrics,
    # so a long-window failure blocks the entire row, not just long metrics.
    state=window_status(dates,205)
    if state=="CALENDAR_UNAVAILABLE":raise ValueError("LONG_CALENDAR_UNAVAILABLE")
    if state!="SCHEDULED_REFERENCE_MATCH":raise ValueError("LONG_SESSION_COVERAGE")

def short_metrics(c):
    return {"close":c[-1],"return20":c[-1]/c[-21]-1,"return60":c[-1]/c[-61]-1,
        "volatility20":statistics.stdev([math.log(c[j]/c[j-1]) for j in range(len(c)-20,len(c))])*math.sqrt(252),
        "drawdown60":c[-1]/max(c[-60:])-1}

def us_report(data,symbol,*,day=DAY,start=START,allow_lag=False,allow_short=False):
    # The provider documents DELAYED as a successful REST aggregate status.
    # This function only returns dated historical references, never live quotes.
    if data.get("status") not in {"OK","DELAYED"}:raise ValueError("AGGREGATE_STATUS")
    if data.get("ticker")!=symbol:raise ValueError("AGGREGATE_SYMBOL")
    if data.get("adjusted") is not True:raise ValueError("AGGREGATE_ADJUSTMENT")
    if data.get("next_url"):raise ValueError("AGGREGATE_PAGE_INCOMPLETE")
    rows=data["results"]
    if not isinstance(rows,list) or not (61 if allow_short else 205)<=len(rows)<=370:raise ValueError("HISTORY_COVERAGE")
    dates=[];o=[];h=[];l=[];c=[];v=[]
    for r in rows:
        t=r["t"]
        if type(t) is not int:raise ValueError("BAD_TIMESTAMP")
        d=datetime.fromtimestamp(t/1000,ET).date().isoformat()
        if not start<=d<=day or (dates and d<=dates[-1]):raise ValueError("BAD_SESSION_ORDER")
        if not scheduled_reference(date.fromisoformat(d)):raise ValueError("UNSCHEDULED_BAR")
        a,b,x,z,q=map(lambda k:float(num(r[k])),("o","h","l","c","v"))
        if not all(math.isfinite(n) for n in (a,b,x,z,q)) or not 0<x<=min(a,z)<=max(a,z)<=b or q<0:
            raise ValueError("BAD_OHLCV")
        dates.append(d);o.append(a);h.append(b);l.append(x);c.append(z);v.append(q)
    if not allowed_us_last(day,dates[-1]) or (dates[-1]!=day and not allow_lag):raise ValueError("LAST_BAR_MISSING")
    require_recent_sessions(dates)
    try:require_long_sessions(dates)
    except ValueError as exc:
        if not allow_short or str(exc) not in {"LONG_SESSION_COVERAGE","LONG_CALENDAR_UNAVAILABLE"}:raise
        metrics=short_metrics(c)
        if not all(math.isfinite(x) for x in metrics.values()):raise ValueError("FEATURE_INCOMPLETE")
        return {"short_reference":{"state":"OBSERVED_SHORT_FEATURES","bars":61,"first":dates[-61],"last":dates[-1],
            "features":metrics,"long_blocker":str(exc)}}
    m=macd(c);g=ma_geometry(c,(5,20,60,120,200))
    metrics={**{f"sma{n}":sma(c,n)[-1] for n in (5,10,20,60,120,200)},
             "rsi14":rsi_wilder(c)[-1],"macd":m["line"][-1],"macd_signal":m["signal"][-1],
             "atr14":atr_wilder(h,l,c)[-1],"ma_width":g["width"][-1],
             "ma_width_change":g["width_change"][-1],"volume_ratio20":volume_ratio(v)[-1]}
    metrics.update(short_metrics(c),sma200_slope5=g["slopes"][200][-1])
    if any(x is None or not math.isfinite(x) for x in metrics.values()):raise ValueError("FEATURE_INCOMPLETE")
    return {"bars":len(c),"first":dates[0],"last":dates[-1],"features":metrics}

def collect(at,*,short_rows=None):
    sessions=candidates(at)
    kr_day=sessions["KRX"];us_day=sessions["US"];start=start_for(us_day)
    out={}
    kr=os.getenv("KRX_API_KEY","");us=os.getenv("MASSIVE_API_KEY","")
    for label,endpoint,symbol in (("KRX_KOSPI","stk_bydd_trd","005930"),("KRX_KOSDAQ","ksq_bydd_trd",None)):
        try:
            status,data=request_json("https://data-dbg.krx.co.kr/svc/apis/sto/"+endpoint+"?basDd="+kr_day.replace("-",""),"AUTH_KEY",kr)
            if data is None:out[label]={"state":status};continue
            out[label]={"state":"OBSERVED_BREADTH",**krx_report(data,symbol,day=kr_day)}
        except Exception:out[label]={"state":"VALIDATION_BLOCKED"}
    # Prioritize the shared benchmark under the same three-request budget.
    # This may displace an individual issuer when provider throttling occurs.
    for symbol in ("SPY","AAPL","IBM"):
        label="MASSIVE_"+symbol
        try:
            status,data=request_json("https://api.massive.com/v2/aggs/ticker/"+symbol+"/range/1/day/"+start+"/"+us_day+"?adjusted=true&sort=asc&limit=500","Authorization","Bearer "+us if us else "")
            if data is None:out[label]={"state":status};continue
            report=us_report(data,symbol,day=us_day,start=start,allow_lag=True,allow_short=short_rows is not None)
            if "short_reference" in report:
                short_rows[label]=report["short_reference"]
                out[label]={"state":"VALIDATION_BLOCKED"}
                print("QT_PRICE_WINDOW",label,"SHORT_REFERENCE_ONLY",short_rows[label]["long_blocker"],flush=True)
            else:
                out[label]={"state":"OBSERVED_FEATURES",**report}
                print("QT_PRICE_PROVIDER_QUALIFICATION",label,data["status"],"HISTORICAL_REFERENCE_ONLY","target",us_day,"observed",out[label]["last"],flush=True)
        except Exception as exc:
            allowed={"AGGREGATE_STATUS","AGGREGATE_SYMBOL","AGGREGATE_ADJUSTMENT","AGGREGATE_PAGE_INCOMPLETE","HISTORY_COVERAGE","BAD_TIMESTAMP","BAD_SESSION_ORDER","BAD_OHLCV","LAST_BAR_MISSING","FEATURE_INCOMPLETE","BAD_NUMBER","UNSCHEDULED_BAR","RECENT_SESSION_COVERAGE","RECENT_CALENDAR_UNAVAILABLE","LONG_SESSION_COVERAGE","LONG_CALENDAR_UNAVAILABLE"}
            reason=str(exc) if isinstance(exc,ValueError) and str(exc) in allowed else type(exc).__name__
            if reason in {"LONG_SESSION_COVERAGE","LONG_CALENDAR_UNAVAILABLE"}:
                print("QT_PRICE_WINDOW",label,"RETURN60_SCHEDULED_REFERENCE_MATCH","LONG_WINDOW_BLOCKED",reason,"ROW_BLOCKED_V4",flush=True)
            print("QT_PRICE_VALIDATION",label,reason,flush=True)
            out[label]={"state":"VALIDATION_BLOCKED"}
    for label,row in out.items():
        print("QT_PRICE_REFERENCE",label,row["state"],"bars",row.get("bars",0),
              "features",len(row.get("features",{})),flush=True)
    print("QT_PRICE_REFERENCE_END",sum(r["state"].startswith("OBSERVED_") for r in out.values()),
          "/5", "PERSISTENT=false FINALITY_VERIFIED=false ORDER_AUTHORIZED=false",flush=True)
    return out

def allowed(now):
    # One attempt per KST date per process, in caller's lock. Restart can repeat.
    from price_packet import KST
    try:candidates(now)
    except ValueError:return False
    return os.getenv("QT_PRICE_DAILY_REFERENCE")=="1" and now.astimezone(KST).hour>=18

def selftest():
    from datetime import timedelta
    r={"BAS_DD":"20261204","ISU_CD":"005930","TDD_CLSPRC":"100","FLUC_RT":"-1.2"}
    assert krx_report({"OutBlock_1":[r]},"005930")["down"]==1
    try:krx_report({"OutBlock_1":[r,r]});raise AssertionError("duplicate accepted")
    except ValueError:pass
    rows=[]
    d=datetime(2025,12,5,tzinfo=ET);end=datetime(2026,12,4,tzinfo=ET)
    while d<=end:
        if scheduled_reference(d.date()):
            c=100+len(rows)*.1
            rows.append(dict(t=int(d.timestamp()*1000),o=c,h=c+1,l=c-1,c=c,v=1000))
        d+=timedelta(days=1)
    report=us_report(dict(status="OK",ticker="AAPL",adjusted=True,results=rows),"AAPL")
    assert len(report["features"])==19 and report["last"]==DAY
    assert us_report(dict(status="DELAYED",ticker="AAPL",adjusted=True,results=rows),"AAPL")==report
    for patch in ({"status":"NOT_AUTHORIZED"},{"ticker":"IBM"},{"adjusted":False},{"next_url":"https://example.invalid"}):
        try:us_report({**dict(status="OK",ticker="AAPL",adjusted=True,results=rows),**patch},"AAPL")
        except ValueError:continue
        raise AssertionError("invalid aggregate accepted")
    lagged=dict(status="DELAYED",ticker="AAPL",adjusted=True,results=rows[:-1])
    assert us_report(lagged,"AAPL",allow_lag=True)["last"]=="2026-12-03"
    try:us_report(lagged,"AAPL");raise AssertionError("strict last accepted")
    except ValueError:pass
    base=dict(status="OK",ticker="AAPL",adjusted=True,results=rows)
    for bad,reason in (
        (rows[:-15]+rows[-14:],"RECENT_SESSION_COVERAGE"),
        (rows[:-1]+[dict(rows[-1],t=int(datetime(2026,12,5,tzinfo=ET).timestamp()*1000))],"BAD_SESSION_ORDER"),
    ):
        try:us_report({**base,"results":bad},"AAPL")
        except ValueError as exc:assert str(exc)==reason
        else:raise AssertionError("invalid session accepted")
    # A gap beyond the short window cannot be treated as a valid SMA200.
    old_gap=rows[:-150]+rows[-149:]
    def dates_of(bars):
        return [datetime.fromtimestamp(b["t"]/1000,ET).date().isoformat() for b in bars]
    assert window_status(dates_of(old_gap),21)=="SCHEDULED_REFERENCE_MATCH"
    assert window_status(dates_of(old_gap),61)=="SCHEDULED_REFERENCE_MATCH"
    assert window_status(dates_of(old_gap),200)=="SESSION_GAP"
    assert window_status(dates_of(old_gap),205)=="SESSION_GAP"
    try:us_report({**base,"results":old_gap},"AAPL")
    except ValueError as exc:assert str(exc)=="LONG_SESSION_COVERAGE"
    else:raise AssertionError("long history gap accepted")
    slope_gap=rows[:-203]+rows[-202:]
    assert window_status(dates_of(slope_gap),200)=="SCHEDULED_REFERENCE_MATCH"
    assert window_status(dates_of(slope_gap),205)=="SESSION_GAP"
    try:us_report({**base,"results":slope_gap},"AAPL")
    except ValueError as exc:assert str(exc)=="LONG_SESSION_COVERAGE"
    else:raise AssertionError("long slope history gap accepted")
    for sample in (old_gap,slope_gap,rows[-61:]):
        short=us_report({**base,"results":sample},"AAPL",allow_short=True)["short_reference"]
        assert short["bars"]==61 and short["last"]==DAY
        assert short["features"]==short_metrics([b["c"] for b in sample])
        assert "sma200" not in short["features"]
    try:us_report({**base,"results":rows[:-15]+rows[-14:]},"AAPL",allow_short=True)
    except ValueError as exc:assert str(exc)=="RECENT_SESSION_COVERAGE"
    else:raise AssertionError("short gap accepted")
    assert window_status(dates_of(rows[-20:]),21)=="INSUFFICIENT_BARS"
    assert window_status(dates_of(rows[:205]),205)=="CALENDAR_UNAVAILABLE"
    for n in (21,61,200,205):
        assert window_status(dates_of(rows),n)=="SCHEDULED_REFERENCE_MATCH"
    # A known holiday inside an otherwise ordered sample is not a session.
    holiday=dict(rows[-1],t=int(datetime(2026,11,26,tzinfo=ET).timestamp()*1000))
    inserted=sorted(rows+[holiday],key=lambda row:row["t"])
    try:us_report({**base,"results":inserted},"AAPL")
    except ValueError as exc:assert str(exc)=="UNSCHEDULED_BAR"
    else:raise AssertionError("holiday accepted")
    from unittest.mock import patch
    from contextlib import redirect_stdout
    from io import StringIO
    calls=[]
    def mock_request(url,*args):
        calls.append(url)
        return "HTTP_429",None
    with patch(__name__+".request_json",side_effect=mock_request),redirect_stdout(StringIO()):
        observed=collect(datetime(2026,12,7,10,30,tzinfo=timezone.utc))
    assert len(calls)==5 and "/ticker/SPY/" in calls[2]
    assert "/ticker/AAPL/" in calls[3] and "/ticker/IBM/" in calls[4]
    assert all(row=={"state":"HTTP_429"} for row in observed.values())
    def mock_short(url,*args):
        if "/ticker/" not in url:return "HTTP_429",None
        symbol=url.split("/ticker/")[1].split("/")[0]
        return "HTTP_200",{**base,"ticker":symbol,"results":rows[-61:]}
    short_rows={}
    with patch(__name__+".request_json",side_effect=mock_short),redirect_stdout(StringIO()):
        observed=collect(datetime(2026,12,7,10,30,tzinfo=timezone.utc),short_rows=short_rows)
    assert len(short_rows)==3 and all(observed[k]=={"state":"VALIDATION_BLOCKED"} for k in short_rows)
    print("QT_PRICE_REFERENCE_OFFLINE_PASS",flush=True)

if __name__=="__main__":
    if sys.argv[1:]!=["--test"]:raise SystemExit("test only")
    selftest()
