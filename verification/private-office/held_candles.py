"""Bounded read-only Toss chart collection from the actual held universe.
Official documented contract: https://developers.tossinvest.com/docs/market-data
Daily and minute observations remain provider references; no finality or signal.
"""
from datetime import datetime,timezone,timedelta
from decimal import Decimal
import re
from portfolio_projection import number,require,Blocked

# Only predefined failure classifications; never persist raw exception messages.
FAILURE_CODES={"CANDLE_SCHEMA","CANDLE_TIME","CANDLE_CURRENCY","CANDLE_OHLC","CANDLE_CURSOR","CANDLE_CONFLICT","INVALID_NUMBER","NEGATIVE_NUMBER","BROKER_SCHEMA_INVALID","REFRESH_DEADLINE","TOKEN_EXPIRED","TRANSPORT_OR_PARSE_ERROR","RESPONSE_TOO_LARGE","UNEXPECTED_CONTENT_ENCODING","METHOD_NOT_ALLOWED"}
def failure_code(exc):
    if isinstance(exc,Blocked):
        code=str(exc)
        if code in FAILURE_CODES or re.fullmatch(r"BROKER_HTTP_[1-5][0-9]{2}",code):return code
    return "CANDLE_UNCLASSIFIED_FAILURE"

def parse_page(body,currency,now):
    require(isinstance(body,dict) and isinstance(body.get("candles"),list) and len(body["candles"])<=200,"CANDLE_SCHEMA")
    rows=[];prior=None
    for r in body["candles"]:
        t=datetime.fromisoformat(r["timestamp"])
        require(t.utcoffset() is not None and t<=now and (prior is None or t<prior),"CANDLE_TIME")
        require(r["currency"]==currency,"CANDLE_CURRENCY")
        o,h,l,c,v=(number(r[k],nonnegative=True) for k in ("openPrice","highPrice","lowPrice","closePrice","volume"))
        require(0<l<=min(o,c)<=max(o,c)<=h,"CANDLE_OHLC")
        rows.append({"timestamp":t.astimezone(timezone.utc).isoformat(),"open":str(o),"high":str(h),"low":str(l),"close":str(c),"volume":str(v)})
        prior=t
    nxt=body.get("nextBefore")
    if nxt is not None:
        t=datetime.fromisoformat(nxt)
        require(t.utcoffset() is not None and prior is not None and t<=prior,"CANDLE_CURSOR")
    return rows,nxt

def collect(reader,snapshot,*,now,sleep,limit=10):
    """No token issue, no retry, serialized requests under existing reader deadline.
    Ten calls per day maximum; rotate holdings deterministically across dates.
    """
    require(type(limit) is int and 1<=limit<=10,"CALL_LIMIT")
    universe=sorted({(h["currency"],h["symbol"]) for a in snapshot["accounts"] for h in a["holdings"] if Decimal(h["quantity"])>0})
    if universe:
        start=now.date().toordinal()%len(universe)
        universe=universe[start:]+universe[:start]
    calls=0;results=[];stopped=False
    for currency,symbol in universe:
        row={"currency":currency,"symbol":symbol,"daily":[],"minute":[],"state":"NOT_COLLECTED"}
        results.append(row)
        if stopped or calls>=limit or reader.clock()+8>=reader.deadline:continue
        if not re.fullmatch(r"[A-Za-z0-9.-]{1,40}",symbol):row["state"]="SYMBOL_UNSUPPORTED";continue
        try:
            for interval,count in (("1d",200),("1m",200)):
                cursor=None;bars={}
                for _ in range(2 if interval=="1d" else 1):
                    if calls>=limit or reader.clock()+8>=reader.deadline:break
                    if calls:sleep(1)
                    calls+=1
                    params={"symbol":symbol,"interval":interval,"count":count,"adjusted":"true"}
                    if cursor is not None:params["before"]=cursor
                    body=reader._read("/api/v1/candles",params=params)
                    page,nxt=parse_page(body,currency,now)
                    for b in page:
                        k=b["timestamp"]
                        require(k not in bars or bars[k]==b,"CANDLE_CONFLICT")
                        bars[k]=b
                    # Preserve already validated pages if a later page or frame fails.
                    row["daily" if interval=="1d" else "minute"]=sorted(bars.values(),key=lambda b:b["timestamp"])
                    if not page or not nxt or nxt==cursor:break
                    cursor=nxt
                row["daily" if interval=="1d" else "minute"]=sorted(bars.values(),key=lambda b:b["timestamp"])
            row["state"]="OBSERVED_REFERENCE" if row["daily"] or row["minute"] else "EMPTY"
        except Exception as exc:
            row["state"]="PARTIAL_ERROR" if row["daily"] or row["minute"] else "BLOCKED"
            row["failure_code"]=failure_code(exc)
            # No retry or further calls after any API/schema failure.
            stopped=True
    return {"schema":"QT-HELD-CANDLES-v1","observed_at":now.isoformat(),"calls":calls,
            "holdings_scope":len(universe),"rows":results,"finality_verified":False,
            "collection_stop_reason":next((r["failure_code"] for r in results if "failure_code" in r),"CALL_BUDGET" if calls>=limit else "DEADLINE_OR_SCOPE_COMPLETE"),
            "decision_authorized":False,"order_authorized":False}


def research_features(bars):
    """Reuse canonical indicator formulas for descriptive reference research.
    Drop the newest provider bar conservatively; no exchange finality claim.
    No strategy entry, backtest performance, or investment authority.
    """
    from indicators import sma,bollinger,ma_geometry,price_geometry,cmf
    if len(bars)<2:return None
    bars=bars[:-1]
    times=[datetime.fromisoformat(x["timestamp"]) for x in bars]
    require(all(t.utcoffset() is not None for t in times) and all(a<b for a,b in zip(times,times[1:])),"RESEARCH_BAR_ORDER")
    o,h,l,c,v=([float(b[k]) for b in bars] for k in ("open","high","low","close","volume"))
    bb=bollinger(c);g=ma_geometry(c,(5,20,25,60,120,200));pg=price_geometry(o,h,l,c)
    lo,hi=bb["lower"][-1],bb["upper"][-1]
    widths=[x for x in bb["width"][-121:-1] if x is not None]
    w=bb["width"][-1];avg25=sma(c,25)[-1]
    return {"bars_used":len(c),"last_used":bars[-1]["timestamp"],"newest_bar_excluded":True,
        "bollinger_mid20":bb["mid"][-1],"bollinger_upper20":hi,"bollinger_lower20":lo,
        "bollinger_percent_b":(c[-1]-lo)/(hi-lo) if lo is not None and hi>lo else None,
        "bollinger_width20":w,"width_percentile_prior120":sum(x<=w for x in widths)/120 if w is not None and len(widths)==120 else None,
        "ma25_deviation":c[-1]/avg25-1 if avg25 is not None else None,
        "ma_width":g["width"][-1],"ma_width_change5":g["width_change"][-1],
        "ma_slopes5":{str(n):x[-1] for n,x in g["slopes"].items()},
        "ma_pair_gaps":{n:x[-1] for n,x in g["pair_gaps"].items()},
        "prior20_high":pg["prior_high"][-1],"prior20_low":pg["prior_low"][-1],
        "distance_to_prior20_high":pg["distance_to_prior_high"][-1],
        "distance_to_prior20_low":pg["distance_to_prior_low"][-1],
        "cmf20":cmf(h,l,c,v)[-1],"finality_verified":False,"strategy_validated":False}

def features(packet):
    """Compute reproducible indicators on observed bars, not verified closes.
    Incomplete history stays null; minute bars are not relabeled as live."""
    from indicators import sma,rsi_wilder,macd,atr_wilder,volume_ratio
    from held_multiframe import observed_multiframe
    cutoff = datetime.fromisoformat(packet["observed_at"])
    results=[]
    for r in packet["rows"]:
        frames={}
        for label in ("daily","minute"):
            bars=r[label]
            if not bars:continue
            closes=[float(b["close"]) for b in bars];highs=[float(b["high"]) for b in bars];lows=[float(b["low"]) for b in bars];vol=[float(b["volume"]) for b in bars]
            m=macd(closes)
            frames[label]={"bars":len(bars),"first":bars[0]["timestamp"],"last":bars[-1]["timestamp"],
                "close":closes[-1],"sma":{str(n):sma(closes,n)[-1] for n in (5,20,60,120,200)},
                "rsi14":rsi_wilder(closes)[-1],"atr14":atr_wilder(highs,lows,closes)[-1],
                "macd":m["line"][-1],"macd_signal":m["signal"][-1],"volume_ratio20":volume_ratio(vol)[-1],
                "research_features":research_features(bars)}
        if r["daily"]:
            frames["daily"]["multiframe"] = observed_multiframe(r["daily"], r["currency"], cutoff)
        results.append({"currency":r["currency"],"symbol":r["symbol"],"frames":frames,
                        "multiframe_state":"OBSERVED_REFERENCE" if r["daily"] else "NO_DAILY_DATA","state":r["state"],"failure_code":r.get("failure_code")})
    return {"source":"TOSS_HELD_CANDLES","observed_at":packet["observed_at"],"rows":results,
            "finality_verified":False,"order_authorized":False}
