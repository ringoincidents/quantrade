"""Single-vintage descriptive DRAM export price vs DS margin diagnostic.

Source: Federal Reserve accessible Figure 3, published 2026-07-17, citing BOK.
This is not historical first-release data. Never use it as a PIT backtest.
"""
from decimal import Decimal,localcontext
from method_gate import require,time,digest
from ds_quarterly_cycle import reference as ds_reference

SOURCE="https://www.federalreserve.gov/econres/notes/feds-notes/the-ai-buildout-and-the-economy-publicly-available-data-to-assess-ais-impact-accessible-20260717.htm"
VINTAGE="2026-07-17T23:59:59-04:00"
# January 2021–May 2026, consecutive months, as displayed in Figure 3.
LEVELS=(
 "86.81","86.82","86.82","89.12","89.12","89.12","90.1","90.1","90.1","89.19","89.19","89.19",
 "87.54","87.54","87.54","87.45","87.37","87.31","85.86","85.82","85.49","83.4","83.4","83.29",
 "82.09","81.93","81.88","80.67","80.66","80.55","80.48","80.48","80.48","81.01","81.1","81.24",
 "82.3","82.41","82.49","83.59","83.6","83.64","84.21","84.19","84.03","83.85","83.69","83.69",
 "83.53","83.26","83.35","83.47","83.77","83.78","84.58","84.6","84.89","86.74","88.28","88.56",
 "93.3","94.64","98.51","104.61","106.89",
)
RULES=("PRICE_LAG_0","PRICE_LAG_1","PRICE_LAG_2","ALWAYS_UP","MARGIN_PERSISTENCE")
def fmt(v):return str(v.quantize(Decimal(".000001")))
def direction(x):return 1 if x>0 else -1 if x<0 else 0
def pearson(x,y):
    require(len(x)==len(y) and len(x)>=3,"CORRELATION_SAMPLE")
    a=sum(x)/len(x);b=sum(y)/len(y)
    xx=sum((v-a)**2 for v in x);yy=sum((v-b)**2 for v in y)
    return sum((u-a)*(v-b) for u,v in zip(x,y))/(xx*yy).sqrt() if xx and yy else None

def monthly():
    return tuple({"month":f"{2021+i//12}-{i%12+1:02d}","level":v} for i,v in enumerate(LEVELS))
def evaluate(*,as_of,scope):
    require(scope=="DATED_PUBLIC_REFERENCE_AUDIT","SCOPE")
    cutoff=time(as_of)
    require(cutoff>=time("2026-11-29T00:00:00+09:00") and cutoff>=time(VINTAGE),"VINTAGE_UNAVAILABLE")
    with localcontext() as ctx:
        ctx.prec=50
        vals=list(map(Decimal,LEVELS))
        require(len(vals)==65 and all(v.is_finite() and v>0 for v in vals),"PRICE_REFERENCE")
        q={f"{2021+i//12}Q{(i%12)//3+1}":sum(vals[i:i+3])/3 for i in range(0,len(vals)-2,3)}
        ds=ds_reference()[:13]
        names=[f"{r.year}Q{r.quarter}" for r in ds]
        require(all(n in q for n in names),"QUARTER_COVERAGE")
        require(all(time(r.published+"T23:59:59+09:00")<=cutoff for r in ds),"DS_PUBLICATION")
        price=[q[n] for n in names]
        margin=[Decimal(r.ebit)/Decimal(r.revenue)*100 for r in ds]
        p=[None]+[(b/a-1)*100 for a,b in zip(price,price[1:])]
        y=[None]+[b-a for a,b in zip(margin,margin[1:])]
        rows=[];actual=[];pred={k:[] for k in RULES};continuous={k:[] for k in RULES[:3]}
        for i in range(3,len(ds)):
            target=y[i];actual.append(target)
            inputs={f"PRICE_LAG_{lag}":p[i-lag] for lag in range(3)}
            signals={k:direction(v) for k,v in inputs.items()}
            signals.update(ALWAYS_UP=1,MARGIN_PERSISTENCE=direction(y[i-1]))
            for k in RULES:pred[k].append(signals[k])
            for k,v in inputs.items():continuous[k].append(v)
            rows.append({"target":names[i],"actual_margin_change_pp":fmt(target),"price_change_qoq_pct":{k:fmt(v) for k,v in inputs.items()},"signals":signals})
        stats={}
        for k in RULES:
            hits=sum(a==direction(b) for a,b in zip(pred[k],actual))
            r=pearson(continuous[k],actual) if k in continuous else None
            stats[k]={"n":len(actual),"hits":hits,"accuracy_pct":fmt(Decimal(hits)*100/len(actual)),"pearson_r":fmt(r) if r is not None else None}
        body={"schema":"qt_dram_price_lag_diagnostic_v1","as_of":as_of,"source":SOURCE,"source_vintage_eod":VINTAGE,"source_attribution":"Bank of Korea via Federal Reserve Figure 3","monthly_count":len(vals),"monthly_input_sha256":digest(monthly()),"quarterly_means":{k:fmt(v) for k,v in q.items()},"incomplete_quarter_excluded":"2026Q2","target_range":["2023Q4","2026Q1"],"actual_direction_counts":{"up":sum(v>0 for v in actual),"down":sum(v<0 for v in actual),"tie":sum(v==0 for v in actual)},"observations":rows,"metrics":stats,"state":"DESCRIPTIVE_ONLY_NO_PIT_VALIDATION","first_release_vintages_verified":False,"point_in_time_backtest":False,"rules_blind_preregistered":False,"source_rights_verified":False,"prospective_validation_completed":False,"minimum_future_targets":24,"minimum_future_up_and_down_each":6,"blocked_tests":["NAND_PRICE_LAG","PHYSICAL_INVENTORY_LAG","BIT_SHIPMENT_LAG","CAPEX_TO_CAPACITY_LAG"],"selected_signal":None,"valuation_target_approved":False,"trade_authorized":False}
        return {"report":body,"sha256":digest(body)}
