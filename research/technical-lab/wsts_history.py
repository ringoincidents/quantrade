# Descriptive revised WSTS history, NOT historical-vintage backtesting.
import hashlib, io, json, math, calendar
from collections import Counter
from openpyxl import load_workbook
from wsts_probe import acquire
PIN="369cde4bf7a96cebfebed7a061990603aa5d172d2abede08d0f17e8f54258a42"
REGIONS=("Americas","Europe","Japan","Asia Pacific","Worldwide")
START=1986*12
END=2026*12+8
def label(n): return f"{n//12:04d}-{n%12+1:02d}"
def parse(s):
    if "1000 US$" not in str(s["A3"].value): raise ValueError("unit")
    if tuple(s.cell(4,i).value for i in range(2,14))!=tuple(calendar.month_name[1:]): raise ValueError("month header")
    rows={}; year=None
    for r in s.iter_rows(min_row=5,max_col=13,values_only=True):
        name=r[0]
        if isinstance(name,(int,str)) and str(name).isdigit() and 1986<=int(name)<=2026:
            year=int(name); continue
        if name not in REGIONS: continue
        if year is None: raise ValueError("no year")
        for m,v in enumerate(r[1:]):
            n=year*12+m
            if n>END:
                if v not in (None,"",0): raise ValueError("future data")
                continue
            if not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or v<=0: raise ValueError(f"invalid {year} {m+1} {name}")
            key=(n,name)
            if key in rows: raise ValueError("duplicate")
            rows[key]=v
    if set(rows)!={(n,r) for n in range(START,END+1) for r in REGIONS}: raise ValueError("missing coverage")
    return rows
def summarize(raw,ma):
    region_errors=[]; ma_errors=[]
    for n in range(START,END+1):
        for data,kind in ((raw,"monthly"),(ma,"3mma")):
            diff=abs(sum(data[n,r] for r in REGIONS[:-1])-data[n,"Worldwide"])
            if diff>4: region_errors.append((label(n),kind,round(diff,4)))
        if n>=START+2:
            for r in REGIONS:
                diff=abs(sum(raw[n-i,r] for i in range(3))/3-ma[n,r])
                if diff>2: ma_errors.append((label(n),r,round(diff,4)))
    # Report rather than silently repair. No phase output when worldwide series fails reconciliation.
    if any(r=="Worldwide" for _,r,_ in ma_errors): raise ValueError("worldwide 3MMA mismatch "+str(ma_errors[:5]))
    g={n:100*(ma[n,"Worldwide"]/ma[n-12,"Worldwide"]-1) for n in range(START+12,END+1)}
    phases={};runs=[]
    for n in range(START+15,END+1):
        y,a=g[n],g[n]-g[n-3]
        p="EXPANSION" if y>0 and a>0 else "SLOWDOWN" if y>0 and a<0 else "RECOVERY" if y<0 and a>0 else "CONTRACTION" if y<0 and a<0 else "FLAT"
        phases[n]=p
        if not runs or runs[-1]["phase"]!=p:runs.append({"phase":p,"start":label(n),"end":label(n),"months":1})
        else:runs[-1]["end"]=label(n);runs[-1]["months"]+=1
    annual=[]
    for y in range(1986,2026):
        value=sum(raw[y*12+m,"Worldwide"] for m in range(12))
        annual.append({"year":y,"billingsUsdBn":value/1e6})
    # All output aggregates, not raw source rows.
    latest=[{"region":r,"monthlyUsdBn":raw[END,r]/1e6,"threeMonthAverageUsdBn":ma[END,r]/1e6,"threeMonthYoY":100*(ma[END,r]/ma[END-12,r]-1)} for r in REGIONS]
    troughs=sorted(g,key=g.get)[:5]; peaks=sorted(g,key=g.get,reverse=True)[:5]
    return {"status":"REVISED_HISTORY_DESCRIPTIVE_ONLY","coverage":{"first":label(START),"last":label(END),"months":END-START+1,"regionsIncludingWorld":len(REGIONS)},"reconciliation":{"regionalSumExceptions":len(region_errors),"movingAverageExceptions":len(ma_errors),"regionalExamples":region_errors[:5],"movingAverageExamples":ma_errors[:5]},"phaseCounts":dict(Counter(phases.values())),"latest":{"phase":phases[END],"growth":g[END],"acceleration":g[END]-g[END-3],"regions":latest},"annualSelected":[x for x in annual if x["year"] in (1986,1990,1995,2000,2001,2005,2009,2010,2015,2018,2019,2020,2021,2022,2023,2024,2025)],"recentPhases":[x for x in runs if x["end"]>="2022-01"],"lowestGrowthMonths":[{"month":label(n),"yoy":g[n]} for n in troughs],"highestGrowthMonths":[{"month":label(n),"yoy":g[n]} for n in peaks],"limitations":["Current revised nominal sales, not historical release vintages; no predictive claims.","Phase is single-series descriptive growth and three-month acceleration, not prior two-indicator US production model.","Geographic sales regions do not identify producer nationality; prices and product mix confound volumes."]}
def run(b):
    if hashlib.sha256(b).hexdigest()!=PIN: raise ValueError("workbook changed")
    wb=load_workbook(io.BytesIO(b),read_only=True,data_only=True,keep_links=False)
    try:
        if set(wb.sheetnames)!={"Monthly Data","3MMA"}:raise ValueError("sheet schema")
        result=summarize(parse(wb["Monthly Data"]),parse(wb["3MMA"]))
    finally: wb.close()
    return {"sourceSha256":PIN,**result}
if __name__=="__main__": print(json.dumps(run(acquire()),ensure_ascii=False))
