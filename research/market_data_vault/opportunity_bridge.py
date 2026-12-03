"""QT-OC v0.2 research adapter. No production signals or authority."""
from statistics import mean
from math import log1p, isfinite
from feature_bridge import select_bars, digest, need, instant
from indicators import sma, atr_wilder, price_geometry, volume_ratio, ma_geometry
VERSION = "QT-OC-v0.2-wilder"

def measures(bars):
    need(bool(bars), "EMPTY_BARS")
    o,h,l,c,v=([b[k] for b in bars] for k in ("open","high","low","close","volume"))
    n=len(c)
    atr=atr_wilder(h,l,c,14)[-1]
    a=sma(c,5)
    pg=price_geometry(o,h,l,c,5)
    vr=volume_ratio(v,5)[-1]
    wick=pg["lower_wick_fraction"][-1]
    g=ma_geometry(c,(5,10,20),3)
    trs=None
    if n>=15 and atr is not None and atr>0:
        trs={"breakout_atr":(c[-1]-max(h[-6:-1]))/atr,
             "slope_atr":(a[-1]-a[-4])/atr}
    aps=None
    if n>=6 and wick is not None and vr is not None:
        aps={"wick":wick,"volume_ratio":vr,"new_low":l[-1]<min(l[-6:-1]),
             "absorption":wick*log1p(vr)}
    mge=None
    if n>=23:
        lines=[sma(c,k)[-1] for k in (5,10,20)]
        mge={"width":g["width"][-1],"delta3":g["width_change"][-1],
             "ordered":lines[0]>lines[1]>lines[2]}
    return {"TRS":trs,"APS":aps,"MGE":mge}

def fundamental_features(asset, as_of, bars, observations):
    """Caller supplies authenticated, point-in-time evidence; not attestation."""
    cutoff=instant(as_of)
    eligible=[]
    for e in observations:
        if e.get("asset")!=asset:continue
        need(all(isinstance(e.get(k),str) and e[k].strip() for k in
                 ("metric","period","currency","basis","source","available_at")), "INVALID_EVIDENCE")
        if instant(e["available_at"])>cutoff:continue
        need(type(e.get("value")) in (int,float) and isfinite(e["value"]), "INVALID_VALUE")
        eligible.append(e)
    def latest(kind):
        rows=[e for e in eligible if e.get("kind")==kind]
        return max(rows,key=lambda e:instant(e["available_at"])) if rows else None
    f=latest("growth")
    ftd=None
    if f is not None and len(bars)>=21 and f["basis"]=="YOY_FRACTION":
        r=bars[-1]["close"]/bars[-21]["close"]-1
        ftd={"growth":f["value"],"price_return20":r,"divergence":f["value"]-r,
             "evidence":f["source"]}
    e=latest("forecast")
    cis=None
    if e is not None:
        key=lambda x:tuple(x[k] for k in ("metric","period","currency","basis"))
        prior=[p for p in eligible if p.get("kind")=="forecast" and key(p)==key(e)
               and instant(p["available_at"])<instant(e["available_at"])]
        if prior:
            p=max(prior,key=lambda x:instant(x["available_at"]))
            if p["value"]!=0:
                cis={"revision":(e["value"]-p["value"])/abs(p["value"]),
                     "evidence":[p["source"],e["source"]]}
    return {"FTD":ftd,"CIS":cis}

def build_oc_bundle(db,dataset_id,as_of,plan,*,mode="SYNTHETIC",observations=()):
    meta,now,bars=select_bars(db,dataset_id,as_of,plan,mode=mode)
    features=measures(bars)
    features.update(fundamental_features(meta[0],as_of,bars,observations))
    return {"schema":VERSION,"dataset_id":dataset_id,"as_of":now.isoformat(),
            "mode":mode,"input_count":len(bars),"features":features,
            "snapshot_sha256":digest({"meta":list(meta),"plan":plan,"bars":bars,
                                      "as_of":now.isoformat(),"features":features}),
            "g0_approved":False,"decision_authorized":False,"order_authorized":False}

def review_candidates(features):
    t,a,m=(features.get(k) for k in ("TRS","APS","MGE"))
    return {"TRS":None if t is None else t["breakout_atr"]>0 and t["slope_atr"]>0,
            "APS":None if a is None else a["new_low"] and a["wick"]>=.5 and a["volume_ratio"]>=2,
            "MGE":None if m is None else m["ordered"] and m["delta3"]>0}
