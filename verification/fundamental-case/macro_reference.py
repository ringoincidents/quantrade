"""Bounded FRED public reference observations; no historical vintage claims."""
import math,os,json
from datetime import date,timedelta
from urllib.parse import urlencode
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
SERIES={"DGS2":"pct","DGS10":"pct","DEXKOUS":"KRW_per_USD"}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def parse(obj,day):
    end=date.fromisoformat(day)
    rows=obj["observations"]
    if not isinstance(rows,list) or len(rows)>10:raise ValueError("FRED_ROWS")
    prev=None
    for r in rows:
        d=date.fromisoformat(r["date"])
        if d>end or (prev is not None and d>=prev):raise ValueError("FRED_DATE")
        prev=d
        if r["value"]==".":continue
        value=float(r["value"])
        if not math.isfinite(value) or (end-d).days>7:raise ValueError("FRED_VALUE")
        return {"state":"OBSERVED","date":d.isoformat(),"value":value}
    return {"state":"UNAVAILABLE"}
def collect(day):
    out={};key=os.getenv("FRED_API_KEY","")
    for s in SERIES:
        out[s]={"state":"UNAVAILABLE"}
        if not key:continue
        try:
            params=urlencode({"series_id":s,"api_key":key,"file_type":"json","observation_end":day,
                "observation_start":(date.fromisoformat(day)-timedelta(days=10)).isoformat(),"sort_order":"desc","limit":10})
            req=Request("https://api.stlouisfed.org/fred/series/observations?"+params,headers={"Accept":"application/json"})
            with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=5) as r:
                if r.status!=200:continue
                raw=r.read(65537)
            if len(raw)>65536:continue
            out[s]=parse(json.loads(raw),day)
        except Exception:pass
    print("QT_FRED_REFERENCE",sum(r["state"]=="OBSERVED" for r in out.values()),"/3",flush=True)
    return out
def selftest():
    assert parse({"observations":[{"date":"2026-12-04","value":"."},{"date":"2026-12-03","value":"4.0"}]},"2026-12-04")=={"state":"OBSERVED","date":"2026-12-03","value":4.0}
    try:parse({"observations":[{"date":"2026-12-05","value":"4.0"}]},"2026-12-04");raise AssertionError("future")
    except ValueError:pass
    print("QT_FRED_OFFLINE_PASS",flush=True)
if __name__=="__main__":selftest()
