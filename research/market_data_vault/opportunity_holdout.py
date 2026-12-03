"""Frozen OC event replay accounting; not a data collector or strategy approval.
Inputs must originate from independently admitted PIT datasets. This module
never asserts data rights, calendar completeness, fills, or G0 approval.
"""
from math import isfinite
from statistics import mean
from feature_bridge import instant, need

VERSION="OC-HOLDOUT-20261203-v1"
HORIZONS=(3,5,20,60)
RULES=("TRS","APS","MGE","FTD","CIS","OC01","OC02","OC03","OC04","OC05","OC06","OC07","OC08")

def evaluate(rows, *, horizon, start, end, roundtrip_cost):
    """Each row = one eligible asset/session decision incl. non-signals.
    entry/exit and benchmark returns must be supplied by separate execution
    and corporate-action-aware replay; missing outcomes are censored, not zero.
    """
    need(horizon in HORIZONS,"INVALID_HORIZON")
    lo,hi=instant(start),instant(end)
    need(lo<hi and type(roundtrip_cost) in (int,float) and isfinite(roundtrip_cost)
         and 0<=roundtrip_cost<1,"INVALID_PROTOCOL")
    seen=set()
    groups={k:{"selected":[],"control":[],"censored":0,"unknown":0} for k in RULES}
    for r in rows:
        t=instant(r["decision_at"])
        need(lo<=t<hi,"OUTSIDE_FROZEN_WINDOW")
        need(r.get("horizon")==horizon and isinstance(r.get("asset"),str)
             and r["asset"].strip(),"INVALID_ROW")
        key=(r["asset"],t)
        need(key not in seen,"DUPLICATE_DECISION")
        seen.add(key)
        need(instant(r["features_available_at"])<=t,"FUTURE_FEATURE")
        signals=r["signals"]
        need(set(signals)==set(RULES) and all(s is None or type(s) is bool for s in signals.values()),"INVALID_SIGNALS")
        val=None
        if r.get("outcome") is not None:
            o=r["outcome"]
            need(t<instant(o["entry_at"])<=instant(o["exit_at"])<hi,"NONEXECUTABLE_OR_CROSSES_SPLIT")
            need(all(type(o.get(k)) in (int,float) and isfinite(o[k]) for k in ("total_return","benchmark_return","mae")),"INVALID_OUTCOME")
            need(o["total_return"]>=-1 and o["benchmark_return"]>=-1 and -1<=o["mae"]<=0,"INVALID_RETURN")
            net=o["total_return"]-roundtrip_cost
            val=(net,net-o["benchmark_return"],o["mae"])
        for rule,s in signals.items():
            g=groups[rule]
            if s is None:g["unknown"]+=1
            elif val is None:g["censored"]+=1
            else:g["selected" if s else "control"].append(val)
    out={}
    for k,g in groups.items():
        def stats(a):
            return {"n":len(a),"net_mean":mean(x[0] for x in a) if a else None,
                    "excess_mean":mean(x[1] for x in a) if a else None,
                    "positive_fraction":mean(x[0]>0 for x in a) if a else None,
                    "worst_mae":min(x[2] for x in a) if a else None}
        out[k]={"selected":stats(g["selected"]),"control":stats(g["control"]),
                "unknown":g["unknown"],"censored":g["censored"]}
    return {"protocol":VERSION,"horizon":horizon,"eligible_rows":len(seen),
            "results":out,"g0_approved":False,"adopted":False,
            "limitations":["overlapping events","not portfolio returns","no statistical inference",
                           "caller outcome and universe attestation required"]}
