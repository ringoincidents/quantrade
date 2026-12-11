"""Shared bounded private observed-data packet; no canonical daily authority."""
import math
from datetime import datetime, timezone, date, timedelta
from zoneinfo import ZoneInfo
KST=ZoneInfo("Asia/Seoul")
ET=ZoneInfo("America/New_York")
from quantrade.workbench.session_calendar import price_reference_candidates as candidates
def allowed_us_last(target,last):
    # Latest requested session remains the target. Accept only up to two
    # prior scheduled US sessions as explicitly dated historical references.
    # Never substitute the target date for the provider's actual last bar.
    from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED,US_2027_CLOSED
    t=date.fromisoformat(target);d=date.fromisoformat(last)
    if not 0<=(t-d).days<=7 or d.weekday()>=5 or d in ANNUAL_US_CLOSED|US_2027_CLOSED:return False
    if d.year not in (2026,2027) or t.year not in (2026,2027):return False
    sessions=sum((d+timedelta(days=i)).weekday()<5 and (d+timedelta(days=i)) not in ANNUAL_US_CLOSED|US_2027_CLOSED for i in range(1,(t-d).days+1))
    return sessions<=2

def start_for(day):return (date.fromisoformat(day)-timedelta(days=364)).isoformat()
LABELS=("KRX_KOSPI","KRX_KOSDAQ","MASSIVE_AAPL","MASSIVE_IBM","MASSIVE_SPY")
MACRO=("DGS2","DGS10","DEXKOUS")
FEATURES={*(f"sma{n}" for n in (5,10,20,60,120,200)),
 "rsi14","macd","macd_signal","atr14","ma_width","ma_width_change","volume_ratio20",
 "close","return20","return60","volatility20","drawdown60","sma200_slope5"}
FAILURES={"KEY_MISSING","HTTP_200_NO_EXPECTED_SCHEMA","HTTP_200_EMPTY",
 "HTTP_200_SCHEMA_OR_SYMBOL_MISMATCH","HTTP_200_PROVIDER_ERROR","HTTP_200",
 "RESPONSE_TOO_LARGE","INVALID_SCHEMA","TRANSPORT_OR_PARSE_ERROR","VALIDATION_BLOCKED"}
def require(v):
    if not v:raise ValueError("PRICE_PACKET")
def validate(p,now=None):
    now=datetime.now(timezone.utc) if now is None else now
    require(isinstance(p,dict) and set(p)=={"schema","session","sessions","captured_at","rows","macro",
        "persistent","finality_verified","decision_authorized","order_authorized"})
    require(p["schema"]=="QT-OBSERVED-PRICE-v4")
    require(all(p[k] is False for k in ("persistent","finality_verified","decision_authorized","order_authorized")))
    at=datetime.fromisoformat(p["captured_at"])
    require(at.tzinfo is not None and 0<=(now-at).total_seconds()<=86400)
    require(p["sessions"]==candidates(at) and p["sessions"]==candidates(now))
    require(p["session"]=="KRX "+p["sessions"]["KRX"]+" / US "+p["sessions"]["US"])
    macro=p["macro"];require(isinstance(macro,dict) and set(macro)==set(MACRO))
    for series,m in macro.items():
        require(isinstance(m,dict))
        if m.get("state")=="UNAVAILABLE":require(set(m)=={"state"});continue
        require(set(m)=={"state","date","value"} and m["state"]=="OBSERVED")
        lag=(date.fromisoformat(p["sessions"]["US"])-date.fromisoformat(m["date"])).days
        require(0<=lag<=7 and type(m["value"]) in (int,float) and math.isfinite(m["value"]))
        if series=="DEXKOUS":require(m["value"]>0)
    rows=p["rows"];require(isinstance(rows,dict) and set(rows)==set(LABELS))
    for label,row in rows.items():
        require(isinstance(row,dict));state=row["state"]
        if state not in ("OBSERVED_BREADTH","OBSERVED_FEATURES"):
            require(set(row)=={"state"} and isinstance(state,str) and
                (state in FAILURES or state.startswith("HTTP_") and state[5:].isdigit() and len(state)==8))
            continue
        if label.startswith("KRX"):
            require(state=="OBSERVED_BREADTH" and set(row)=={"state","rows","eligible","excluded","up","down","flat","target_present","breadth_fraction","target_quote"})
            require(all(type(row[k]) is int and 0<=row[k]<=10000 for k in ("rows","eligible","excluded","up","down","flat")))
            require(row["eligible"]>0 and row["eligible"]+row["excluded"]==row["rows"] and sum(row[k] for k in ("up","down","flat"))==row["eligible"])
            require(type(row["target_present"]) is bool and (label!="KRX_KOSPI" or row["target_present"]))
            q=row["target_quote"]
            if label=="KRX_KOSPI":
                require(isinstance(q,dict) and set(q)=={"asset_id","close","change_pct","currency"} and q["asset_id"]=="KRX:005930" and q["currency"]=="KRW")
                require(all(type(q[k]) in (int,float) and math.isfinite(q[k]) for k in ("close","change_pct")) and q["close"]>0)
            else:require(q is None)
            require(type(row["breadth_fraction"]) is float and abs(row["breadth_fraction"]-row["up"]/row["eligible"])<1e-12)
        else:
            require(state=="OBSERVED_FEATURES" and set(row)=={"state","bars","first","last","features"})
            require(type(row["bars"]) is int and 205<=row["bars"]<=370 and allowed_us_last(p["sessions"]["US"],row["last"]) and start_for(p["sessions"]["US"])<=row["first"]<row["last"])
            f=row["features"];require(isinstance(f,dict) and set(f)==FEATURES and all(type(v) in (int,float) and math.isfinite(v) for v in f.values()))
            require(f["close"]>0 and f["return20"]>-1 and f["return60"]>-1 and f["volatility20"]>=0 and -1<f["drawdown60"]<=0 and f["sma200_slope5"]>-1)
            require(0<=f["rsi14"]<=100 and f["atr14"]>=0 and f["volume_ratio20"]>=0 and f["ma_width"]>=0 and all(f[f"sma{n}"]>0 for n in (5,10,20,60,120,200)))
    return p
SHORT_FEATURES={"close","return20","return60","volatility20","drawdown60"}
SHORT_BLOCKERS={"LONG_SESSION_COVERAGE","LONG_CALENDAR_UNAVAILABLE"}
def validate_short(extension,core):
    """Validate an optional signed short-window reference bound to v4.

    Call only with a validated, current core packet. It does not attest the
    provider, actual sessions, finality, price adjustments or independent review.
    """
    require(isinstance(extension,dict) and set(extension)=={"schema","captured_at","rows","finality_verified","decision_authorized","order_authorized"})
    require(extension["schema"]=="QT-SHORT-PRICE-REFERENCE-v1" and extension["captured_at"]==core["captured_at"])
    require(all(extension[k] is False for k in ("finality_verified","decision_authorized","order_authorized")))
    rows=extension["rows"]
    require(isinstance(rows,dict) and 1<=len(rows)<=3)
    target=core["sessions"]["US"]
    from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED,US_2027_CLOSED
    for label,row in rows.items():
        require(label in {"MASSIVE_AAPL","MASSIVE_IBM","MASSIVE_SPY"} and core["rows"][label]=={"state":"VALIDATION_BLOCKED"})
        require(isinstance(row,dict) and set(row)=={"state","bars","first","last","features","long_blocker"})
        require(row["state"]=="OBSERVED_SHORT_FEATURES" and type(row["bars"]) is int and row["bars"]==61 and row["long_blocker"] in SHORT_BLOCKERS)
        require(allowed_us_last(target,row["last"]))
        d=date.fromisoformat(row["last"]);count=0
        while True:
            require(d.year in (2026,2027))
            if d.weekday()<5 and d not in ANNUAL_US_CLOSED|US_2027_CLOSED:count+=1
            if count==61:break
            d-=timedelta(days=1)
        require(row["first"]==d.isoformat() and start_for(target)<=row["first"])
        f=row["features"]
        require(isinstance(f,dict) and set(f)==SHORT_FEATURES and all(type(v) in (int,float) and math.isfinite(v) for v in f.values()))
        require(f["close"]>0 and f["return20"]>-1 and f["return60"]>-1 and f["volatility20"]>=0 and -1<f["drawdown60"]<=0)
    return extension

def pack_short(rows,core):
    return validate_short({"schema":"QT-SHORT-PRICE-REFERENCE-v1","captured_at":core["captured_at"],"rows":rows,
        "finality_verified":False,"decision_authorized":False,"order_authorized":False},core)

def pack(rows,at,macro=None):
    sessions=candidates(at)
    return validate({"schema":"QT-OBSERVED-PRICE-v4","session":"KRX "+sessions["KRX"]+" / US "+sessions["US"],"sessions":sessions,"captured_at":at.isoformat(),
        "rows":rows,"macro":macro if macro is not None else {k:{"state":"UNAVAILABLE"} for k in MACRO},"persistent":False,"finality_verified":False,"decision_authorized":False,"order_authorized":False},at)
def selftest():
    import copy
    at=datetime(2026,12,7,10,30,tzinfo=timezone.utc)
    assert candidates(at)=={"KRX":"2026-12-04","US":"2026-12-04"}
    assert candidates(datetime(2026,12,28,10,30,tzinfo=timezone.utc))=={"KRX":"2026-12-24","US":"2026-12-24"}
    assert candidates(datetime(2027,1,4,10,30,tzinfo=timezone.utc))=={"KRX":"2026-12-30","US":"2026-12-31"}
    assert candidates(datetime(2027,3,29,10,30,tzinfo=timezone.utc))["US"]=="2027-03-25"
    assert candidates(datetime(2027,12,27,10,30,tzinfo=timezone.utc))["US"]=="2027-12-23"
    try:candidates(datetime(2028,1,3,10,30,tzinfo=timezone.utc));raise AssertionError("unreviewed year")
    except ValueError:pass
    p=pack({k:{"state":"KEY_MISSING"} for k in LABELS},at)
    assert validate(p,at)==p
    for key,value in (("order_authorized",True),("session","2026-12-07"),("captured_at","2000-01-01T00:00:00+00:00")):
        q=copy.deepcopy(p);q[key]=value
        try:validate(q,at)
        except ValueError:continue
        raise AssertionError(key)
    # Falling 200-day mean is valid. Exercise complete positive observations.
    f={k:1.0 for k in FEATURES}
    f.update(rsi14=35.0,return20=-.1,return60=-.2,drawdown60=-.3,sma200_slope5=-.02)
    q={"asset_id":"KRX:005930","close":100.0,"change_pct":-1.0,"currency":"KRW"}
    def breadth(q):return dict(state="OBSERVED_BREADTH",rows=2,eligible=2,excluded=0,up=1,down=1,flat=0,target_present=q is not None,breadth_fraction=.5,target_quote=q)
    p=pack({"KRX_KOSPI":breadth(q),"KRX_KOSDAQ":breadth(None),
        **{"MASSIVE_"+k:dict(state="OBSERVED_FEATURES",bars=251,first="2025-12-05",last="2026-12-04",features=f.copy()) for k in ("AAPL","IBM","SPY")}},at)
    assert validate(p,at)==p
    q=copy.deepcopy(p);q["rows"]["MASSIVE_AAPL"]["last"]="2026-12-03"
    assert validate(q,at)==q
    for last in ("2026-12-05","2026-12-01","2026-11-27"):
        q=copy.deepcopy(p);q["rows"]["MASSIVE_AAPL"]["last"]=last
        try:validate(q,at)
        except ValueError:continue
        raise AssertionError("unsupported session accepted")
    # Derive the start independently from the existing calendar.
    from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED
    days=[date(2026,12,4)-timedelta(days=i) for i in range(100)]
    first=[d for d in days if d.weekday()<5 and d not in ANNUAL_US_CLOSED][60].isoformat()
    blocked=pack({k:{"state":"VALIDATION_BLOCKED"} for k in LABELS},at)
    sf={k:f[k] for k in SHORT_FEATURES}
    sr={"state":"OBSERVED_SHORT_FEATURES","bars":61,"first":first,"last":"2026-12-04","features":sf,"long_blocker":"LONG_SESSION_COVERAGE"}
    ext=pack_short({"MASSIVE_SPY":sr},blocked)
    assert validate_short(ext,blocked)==ext
    for change in ({"captured_at":"2000-01-01T00:00:00+00:00"},{"order_authorized":True}):
        try:validate_short({**ext,**change},blocked)
        except ValueError:pass
        else:raise AssertionError("bad short extension accepted")
    for change in ({"first":"2026-01-01"},{"features":{**sf,"sma200":1}},{"bars":60},{"last":"2026-12-05"}):
        try:pack_short({"MASSIVE_SPY":{**sr,**change}},blocked)
        except ValueError:pass
        else:raise AssertionError("bad short row accepted")
    try:pack_short({"MASSIVE_SPY":sr},p)
    except ValueError:pass
    else:raise AssertionError("short overrides full row")
    print("QT_PRICE_PACKET_OFFLINE_PASS",flush=True)
if __name__=="__main__":selftest()
