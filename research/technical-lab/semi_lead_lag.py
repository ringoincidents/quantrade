# Revised-history associations only. No PIT decision reconstruction.
import csv, hashlib, io, json, math, statistics, urllib.request, urllib.parse
from datetime import date
from openpyxl import load_workbook
from wsts_probe import acquire,NoRedirect
from wsts_history import PIN,parse,summarize,label
IDS=("IPG3344S","CAPUTLG3344S","A34HNO","A34HTI","A34HVS")
VINTAGE="2026-11-24"
FIRST=2001*12
LAST=2026*12+8
LAGS=(-6,-3,0,3,6)
TARGETS=range(2003*12,2026*12)
def parse_csv(b,id):
    reader=csv.reader(io.StringIO(b.decode("utf-8-sig"),newline=""))
    head=next(reader)
    if len(head)!=2 or head[0] not in ("observation_date","DATE") or head[1]!=id+"_20261124":raise ValueError("vintage header")
    out={}; missing=0; previous=-1
    for row in reader:
        if len(row)!=2:raise ValueError("row shape")
        d=date.fromisoformat(row[0]); n=d.year*12+d.month-1
        if d.day!=1 or not FIRST<=n<=LAST or n<=previous:raise ValueError("date order or scope")
        previous=n
        if row[1] in ("","."):missing+=1;continue
        v=float(row[1])
        if not math.isfinite(v) or v<=0:raise ValueError("invalid value")
        out[n]=v
    if not out:raise ValueError("empty")
    return out,missing
def fetch(id):
    if id not in IDS:raise ValueError("series allowlist")
    url="https://alfred.stlouisfed.org/graph/alfredgraph.csv?"+urllib.parse.urlencode(dict(id=id,vintage_date=VINTAGE,revision_date=VINTAGE,cosd="2001-01-01",coed="2026-09-01"))
    req=urllib.request.Request(url,headers={"User-Agent":"QuanTrade-research-source-probe/0.1","Accept":"text/csv"})
    with urllib.request.build_opener(NoRedirect).open(req,timeout=20) as r:
        if r.status!=200 or r.headers.get_content_type() not in ("text/csv","text/plain","application/csv","application/octet-stream"):raise ValueError("response")
        b=r.read(262145)
    if len(b)>262144:raise ValueError("size")
    data,missing=parse_csv(b,id)
    return data,dict(id=id,sha256=hashlib.sha256(b).hexdigest(),rows=len(data),missing=missing,first=label(min(data)),last=label(max(data)))
def smooth(x):
    return {n:sum(x[n-j] for j in range(3))/3 for n in x if all(n-j in x for j in range(3))}
def yoy(x,absolute=False):
    return {n:(v-x[n-12] if absolute else 100*(v/x[n-12]-1)) for n,v in x.items() if n-12 in x and x[n-12]>0}
def ratio(a,b):
    return {n:a[n]/b[n] for n in a.keys()&b.keys() if b[n]>0}
def diff(x):
    return {n:v-x[n-1] for n,v in x.items() if n-1 in x}
def corr(x,y):
    if len(x)<24 or max(x)==min(x) or max(y)==min(y):return None
    return statistics.correlation(x,y)
def table(x,y,targets):
    valid=[t for t in targets if t in y and all(t-l in x for l in LAGS)]
    return {"n":len(valid),"requested":len(targets),"missing":len(targets)-len(valid),"first":label(valid[0]) if valid else None,"last":label(valid[-1]) if valid else None,"correlations":{str(l):corr([x[t-l] for t in valid],[y[t] for t in valid]) for l in LAGS}}
def analyze(data,ma):
    s={id:smooth(data[id]) for id in IDS}
    features={id:yoy(s[id],id=="CAPUTLG3344S") for id in IDS}
    features["INVENTORY_SHIPMENTS"]=yoy(ratio(s["A34HTI"],s["A34HVS"]),True)
    features["ORDERS_SHIPMENTS"]=yoy(ratio(s["A34HNO"],s["A34HVS"]),True)
    target=yoy({n:v for (n,r),v in ma.items() if r=="Worldwide"})
    periods={"full":list(TARGETS),"early":[t for t in TARGETS if t<2016*12],"late":[t for t in TARGETS if t>=2016*12],"ex2020_21":[t for t in TARGETS if not 2020*12<=t<2022*12]}
    return {id:{"growth":{p:table(x,target,ts) for p,ts in periods.items()},"difference":{p:table(diff(x),diff(target),ts) for p,ts in periods.items()}} for id,x in features.items()}
def run():
    b=acquire()
    if hashlib.sha256(b).hexdigest()!=PIN:raise ValueError("WSTS workbook changed")
    wb=load_workbook(io.BytesIO(b),read_only=True,data_only=True,keep_links=False)
    try:
        if set(wb.sheetnames)!={"Monthly Data","3MMA"}:raise ValueError("sheet schema")
        raw,ma=parse(wb["Monthly Data"]),parse(wb["3MMA"])
        check=summarize(raw,ma)["reconciliation"]
        if check["regionalSumExceptions"] or check["movingAverageExceptions"]:raise ValueError("reconciliation")
    finally:wb.close()
    data={};sources=[]
    for id in IDS:
        data[id],meta=fetch(id);sources.append(meta)
    return {"status":"REVISED_HISTORY_DESCRIPTIVE_ONLY","wstsSha256":PIN,"alfredVintage":VINTAGE,"sources":sources,"lagConvention":"positive means input reference period leads WSTS reference period; not release-date lead","results":analyze(data,ma),"limitations":["Single later revised vintage; no contemporaneous WSTS release records.","Overlapping growth measures and correlated series, no significance or forecast claims.","US other electronic components orders are not semiconductor orders; US production is not global sales."]}
if __name__=="__main__":print(json.dumps(run(),allow_nan=False))
