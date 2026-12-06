"""Shared bounded private observed-data packet; no canonical daily authority."""
import math
from datetime import datetime, timezone
DAY="2026-12-04"
LABELS=("KRX_KOSPI","KRX_KOSDAQ","MASSIVE_AAPL","MASSIVE_IBM")
FEATURES={*(f"sma{n}" for n in (5,10,20,60,120,200)),
 "rsi14","macd","macd_signal","atr14","ma_width","ma_width_change","volume_ratio20"}
FAILURES={"KEY_MISSING","HTTP_200_NO_EXPECTED_SCHEMA","HTTP_200_EMPTY",
 "HTTP_200_SCHEMA_OR_SYMBOL_MISMATCH","HTTP_200_PROVIDER_ERROR","HTTP_200",
 "RESPONSE_TOO_LARGE","INVALID_SCHEMA","TRANSPORT_OR_PARSE_ERROR","VALIDATION_BLOCKED"}
def require(v):
    if not v:raise ValueError("PRICE_PACKET")
def validate(p,now=None):
    now=datetime.now(timezone.utc) if now is None else now
    require(isinstance(p,dict) and set(p)=={"schema","session","captured_at","rows",
        "persistent","finality_verified","decision_authorized","order_authorized"})
    require(p["schema"]=="QT-OBSERVED-PRICE-v1" and p["session"]==DAY)
    require(all(p[k] is False for k in ("persistent","finality_verified","decision_authorized","order_authorized")))
    at=datetime.fromisoformat(p["captured_at"])
    require(at.tzinfo is not None and 0<=(now-at).total_seconds()<=86400)
    rows=p["rows"];require(isinstance(rows,dict) and set(rows)==set(LABELS))
    for label,row in rows.items():
        require(isinstance(row,dict));state=row["state"]
        if state not in ("OBSERVED_BREADTH","OBSERVED_FEATURES"):
            require(set(row)=={"state"} and isinstance(state,str) and
                (state in FAILURES or state.startswith("HTTP_") and state[5:].isdigit() and len(state)==8))
            continue
        if label.startswith("KRX"):
            require(state=="OBSERVED_BREADTH" and set(row)=={"state","rows","eligible","excluded","up","down","flat","target_present","breadth_fraction"})
            require(all(type(row[k]) is int and 0<=row[k]<=10000 for k in ("rows","eligible","excluded","up","down","flat")))
            require(row["eligible"]>0 and row["eligible"]+row["excluded"]==row["rows"] and sum(row[k] for k in ("up","down","flat"))==row["eligible"])
            require(type(row["target_present"]) is bool and (label!="KRX_KOSPI" or row["target_present"]))
            require(type(row["breadth_fraction"]) is float and abs(row["breadth_fraction"]-row["up"]/row["eligible"])<1e-12)
        else:
            require(state=="OBSERVED_FEATURES" and set(row)=={"state","bars","first","last","features"})
            require(type(row["bars"]) is int and 205<=row["bars"]<=370 and row["last"]==DAY and "2025-12-05"<=row["first"]<DAY)
            f=row["features"];require(isinstance(f,dict) and set(f)==FEATURES and all(type(v) in (int,float) and math.isfinite(v) for v in f.values()))
            require(0<=f["rsi14"]<=100 and f["atr14"]>=0 and f["volume_ratio20"]>=0 and f["ma_width"]>=0 and all(f[k]>0 for k in f if k.startswith("sma")))
    return p
def pack(rows):
    return validate({"schema":"QT-OBSERVED-PRICE-v1","session":DAY,"captured_at":datetime.now(timezone.utc).isoformat(),
        "rows":rows,"persistent":False,"finality_verified":False,"decision_authorized":False,"order_authorized":False})
def selftest():
    import copy
    p=pack({k:{"state":"KEY_MISSING"} for k in LABELS})
    assert validate(p)==p
    for key,value in (("order_authorized",True),("session","2026-12-07"),("captured_at","2000-01-01T00:00:00+00:00")):
        q=copy.deepcopy(p);q[key]=value
        try:validate(q)
        except ValueError:continue
        raise AssertionError(key)
    print("QT_PRICE_PACKET_OFFLINE_PASS",flush=True)
if __name__=="__main__":selftest()
