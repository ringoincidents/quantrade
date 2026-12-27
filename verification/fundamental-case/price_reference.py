"""Owner-confirmed private price pilot; no public prices, no order authority.

Bounded rolling candidate sessions, not exchange finality. The US history is
split-adjusted provider bars, not verified regular-close or total returns.
All data and calculated indicators stay in this process; logs are status only.
"""
import math
import statistics
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from quantrade.workbench.provider_probe import request_json
from indicators import sma, rsi_wilder, macd, atr_wilder, ma_geometry, volume_ratio

from price_packet import candidates, start_for, allowed_us_last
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

def us_report(data,symbol,*,day=DAY,start=START,allow_lag=False):
    # The provider documents DELAYED as a successful REST aggregate status.
    # This function only returns dated historical references, never live quotes.
    if data.get("status") not in {"OK","DELAYED"}:raise ValueError("AGGREGATE_STATUS")
    if data.get("ticker")!=symbol:raise ValueError("AGGREGATE_SYMBOL")
    if data.get("adjusted") is not True:raise ValueError("AGGREGATE_ADJUSTMENT")
    if data.get("next_url"):raise ValueError("AGGREGATE_PAGE_INCOMPLETE")
    rows=data["results"]
    if not isinstance(rows,list) or not 205<=len(rows)<=370:raise ValueError("HISTORY_COVERAGE")
    dates=[];o=[];h=[];l=[];c=[];v=[]
    for r in rows:
        t=r["t"]
        if type(t) is not int:raise ValueError("BAD_TIMESTAMP")
        d=datetime.fromtimestamp(t/1000,ET).date().isoformat()
        if not start<=d<=day or (dates and d<=dates[-1]):raise ValueError("BAD_SESSION_ORDER")
        a,b,x,z,q=map(lambda k:float(num(r[k])),("o","h","l","c","v"))
        if not all(math.isfinite(n) for n in (a,b,x,z,q)) or not 0<x<=min(a,z)<=max(a,z)<=b or q<0:
            raise ValueError("BAD_OHLCV")
        dates.append(d);o.append(a);h.append(b);l.append(x);c.append(z);v.append(q)
    if dates[-1]!=day and (not allow_lag or not allowed_us_last(day,dates[-1])):raise ValueError("LAST_BAR_MISSING")
    m=macd(c);g=ma_geometry(c,(5,20,60,120,200))
    metrics={**{f"sma{n}":sma(c,n)[-1] for n in (5,10,20,60,120,200)},
             "rsi14":rsi_wilder(c)[-1],"macd":m["line"][-1],"macd_signal":m["signal"][-1],
             "atr14":atr_wilder(h,l,c)[-1],"ma_width":g["width"][-1],
             "ma_width_change":g["width_change"][-1],"volume_ratio20":volume_ratio(v)[-1]}
    metrics.update({"close":c[-1],"return20":c[-1]/c[-21]-1,"return60":c[-1]/c[-61]-1,
                    "volatility20":statistics.stdev([math.log(c[j]/c[j-1]) for j in range(len(c)-20,len(c))])*math.sqrt(252),
                    "drawdown60":c[-1]/max(c[-60:])-1,"sma200_slope5":g["slopes"][200][-1]})
    if any(x is None or not math.isfinite(x) for x in metrics.values()):raise ValueError("FEATURE_INCOMPLETE")
    return {"bars":len(c),"first":dates[0],"last":dates[-1],"features":metrics}

def collect(at):
    sessions=candidates(at)
    kr_day=sessions["KRX"];us_day=sessions["US"];start=start_for(us_day)
    out={}
    kr=os.getenv("KRX_API_KEY","");us=os.getenv("MASSIVE_API_KEY","")
    for label,endpoint,symbol in (("KRX_KOSPI","stk_bydd_trd","005930"),("KRX_KOSDAQ","ksq_bydd_trd",None)):
        try:
            status,data=request_json("https://data-dbg.krx.co.kr/svc/apis/sto/"+endpoint+"?basDd="+kr_day.replace("-",""),"AUTH_KEY",kr)
            if data is None:out[label]={"state":status};continue
            out[label]={"state":"OBSERVED_BREADTH",**krx_report(data,symbol,day=kr_day)}
        except Exception as exc:
            code=str(exc) if isinstance(exc,ValueError) and str(exc) in {"EMPTY","WRONG_SESSION","DUPLICATE","COVERAGE"} else type(exc).__name__
            print("QT_KRX_VALIDATION",label,kr_day,code,flush=True)
            out[label]={"state":"VALIDATION_BLOCKED"}
            if symbol=="005930" and code=="EMPTY":
                from price_packet import prior_krx
                prev=prior_krx(kr_day)
                try:
                    status,data=request_json("https://data-dbg.krx.co.kr/svc/apis/sto/stk_bydd_trd?basDd="+prev.replace("-",""),"AUTH_KEY",kr)
                    q=krx_report(data,symbol,day=prev)["target_quote"]
                    if q["close"].is_integer():
                        out[label]=dict(state="PRIOR_KRX_CLOSE",day=prev,asset_id=q["asset_id"],currency=q["currency"],close=int(q["close"]))
                except Exception as ex:
                    print("QT_KRX_PRIOR_UNAVAILABLE",prev,type(ex).__name__,flush=True)
    for symbol in ("AAPL","IBM","SPY"):
        label="MASSIVE_"+symbol
        try:
            status,data=request_json("https://api.massive.com/v2/aggs/ticker/"+symbol+"/range/1/day/"+start+"/"+us_day+"?adjusted=true&sort=asc&limit=500","Authorization","Bearer "+us if us else "")
            if data is None:out[label]={"state":status};continue
            out[label]={"state":"OBSERVED_FEATURES",**us_report(data,symbol,day=us_day,start=start,allow_lag=True)}
            if symbol=="AAPL" and out[label]["last"]!=us_day:
                try:
                    auth="Bearer "+us if us else ""
                    st,one=request_json("https://api.massive.com/v2/aggs/ticker/AAPL/range/1/day/"+us_day+"/"+us_day+"?adjusted=true&sort=asc&limit=1","Authorization",auth)
                    bars=(one or {}).get("results",[])
                    print("QT_AAPL_SINGLE_DAY",us_day,st,"bars",len(bars),flush=True)
                    if bars and len(bars)==1 and one.get("ticker")==symbol and one.get("adjusted") is True and one.get("status") in ("OK","DELAYED") and not one.get("next_url"):
                        d=datetime.fromtimestamp(bars[0]["t"]/1000,ET).date().isoformat()
                        print("QT_SINGLE_SESSION",d,"expected",us_day,flush=True)
                        if d==us_day:
                            merged=dict(data,results=data["results"]+bars)
                            candidate=us_report(merged,symbol,day=us_day,start=start,allow_lag=False)
                            out[label]={"state":"OBSERVED_FEATURES",**candidate}
                    st,tick=request_json("https://api.massive.com/v2/last/trade/AAPL","Authorization",auth)
                    print("QT_AAPL_LAST_TRADE_ACCESS",st,"row",isinstance((tick or {}).get("results"),dict),flush=True)
                except Exception as exc:print("QT_AAPL_SINGLE_DAY_BLOCKED",str(exc) if str(exc) in {"BAD_SESSION_ORDER","LAST_BAR_MISSING","BAD_OHLCV"} else type(exc).__name__,flush=True)
            print("QT_PRICE_PROVIDER_QUALIFICATION",label,data["status"],"HISTORICAL_REFERENCE_ONLY","target",us_day,"observed",out[label]["last"],flush=True)
        except Exception as exc:
            allowed={"AGGREGATE_STATUS","AGGREGATE_SYMBOL","AGGREGATE_ADJUSTMENT","AGGREGATE_PAGE_INCOMPLETE","HISTORY_COVERAGE","BAD_TIMESTAMP","BAD_SESSION_ORDER","BAD_OHLCV","LAST_BAR_MISSING","FEATURE_INCOMPLETE","BAD_NUMBER"}
            reason=str(exc) if isinstance(exc,ValueError) and str(exc) in allowed else type(exc).__name__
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
        if d.weekday()<5:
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
    print("QT_PRICE_REFERENCE_OFFLINE_PASS",flush=True)

if __name__=="__main__":
    if sys.argv[1:]!=["--test"]:raise SystemExit("test only")
    selftest()
