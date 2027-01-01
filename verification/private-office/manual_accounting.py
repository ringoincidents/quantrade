"""Read-only reconciliation of existing owner snapshots and journal.
Analytical moving-average basis incl buy fees, not broker/tax cost basis.
No guessed prices, FX, cash flow timestamps, or approval authority.
"""
import hashlib
import json
import math
import sqlite3
from decimal import Decimal, Context, localcontext
from datetime import datetime
from manual_portfolio import private_path, normalize, timestamp
from manual_journal import verified, normalize as normalize_event
from portfolio_projection import require
import performance_view

ZERO=Decimal(0)
CCY=("KRW","USD")
METHOD="MOVING_WEIGHTED_AVERAGE_INCLUDING_BUY_FEES"

def d(x):return Decimal(x)
def fmt(x):return format(x,"f")
def status(reason):
    return {"state":"BLOCKED","reason":reason,"source":"MANUAL",
            "broker_confirmed":False,"decision_authorized":False,"order_authorized":False,
            "performance":None,"realized_native":None}

def read(path):
    p=private_path(path)
    if not p.exists():return status("NO_SNAPSHOT")
    db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        rows=db.execute("SELECT digest,as_of,payload FROM snapshots ORDER BY as_of,rowid LIMIT 10001").fetchall()
        require(len(rows)<=10000,"SNAPSHOT_LIMIT")
        snaps={}
        for sha,at,body in rows:
            require(hashlib.sha256(body.encode()).hexdigest()==sha,"SNAPSHOT_HASH_MISMATCH")
            s=json.loads(body)
            require(s["as_of"]==at,"SNAPSHOT_TIME_MISMATCH")
            original={"as_of":at,"cash":s["cash"],"fx_usd_krw":s["fx_usd_krw"],
                "positions":[{k:r[k] for k in ("symbol","currency","quantity","average_price","mark")} for r in s["positions"]]}
            require(normalize(original)==s,"SNAPSHOT_RECOMPUTE_MISMATCH")
            snaps[at]=(sha,s) # same-timestamp append supersedes prior snapshot
        events=verified(db) if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='manual_events'").fetchone() else {}
        for item in events.values():
            e=item["event"]
            original={k:e[k] for k in ("id","kind","at","currency","symbol","quantity","price","amount","fee","note")}
            require(normalize_event(original)==e,"EVENT_RECOMPUTE_MISMATCH")
        return reconcile(list(snaps.values()),list(events.values()))
    finally:db.close()

def irr(marks):
    """Annualized XIRR, ACT/365; only a single sign change is admitted."""
    start=timestamp(marks[0]["at"])
    flows=[(0.,-float(marks[0]["nav_after_flow"]))]
    for row in marks[1:]:
        t=(timestamp(row["at"])-start).total_seconds()/31536000
        f=-float(row["external_flow"])
        if f:flows.append((t,f))
    duration=(timestamp(marks[-1]["at"])-start).total_seconds()/31536000
    flows.append((duration,float(marks[-1]["nav_after_flow"])))
    merged={}
    for t,f in flows:merged[t]=merged.get(t,0.)+f
    flows=[(t,f) for t,f in sorted(merged.items()) if f]
    if duration<=0 or len(flows)<2 or sum(a[1]*b[1]<0 for a,b in zip(flows,flows[1:]))!=1:
        return {"state":"BLOCKED","reason":"XIRR_NON_UNIQUE_OR_UNDEFINED"}
    scale=max(abs(f) for _,f in flows)
    def npv(logr):
        # Shift exponent by largest exponent to avoid overflow without changing sign.
        exp=[-t*logr for t,_ in flows];shift=max(exp)
        return math.fsum(f/scale*math.exp(x-shift) for x,(_,f) in zip(exp,flows))
    lo,hi=-30.,30.;a,b=npv(lo),npv(hi)
    if not (a==0 or b==0 or a*b<0):return {"state":"BLOCKED","reason":"XIRR_OUTSIDE_BOUNDS"}
    for _ in range(160):
        mid=(lo+hi)/2;c=npv(mid)
        if abs(c)<1e-14:lo=hi=mid;break
        if a*c>0:lo=mid;a=c
        else:hi=mid
    root=(lo+hi)/2
    if abs(npv(root))>1e-10:return {"state":"BLOCKED","reason":"XIRR_RESIDUAL"}
    return {"state":"COMPUTED","method":"XIRR_ACT_365_SINGLE_SIGN_CHANGE",
            "annualized_fraction":math.expm1(root),"period_fraction":math.expm1(root*duration)}

def reconcile(snapshots,records):
    with localcontext(Context(prec=80)):
        if len(snapshots)<2:return status("OPENING_AND_CLOSING_SNAPSHOTS_REQUIRED")
        opening=snapshots[0][1]
        if any(p["average_price"] is None for p in opening["positions"]):return status("OPENING_COST_BASIS_REQUIRED")
        if any(opening["cash"][c] is None for c in CCY):return status("OPENING_CASH_REQUIRED")
        cash={c:d(opening["cash"][c]) for c in CCY}
        lots={(p["currency"],p["symbol"]):(d(p["quantity"]),d(p["quantity"])*d(p["average_price"])) for p in opening["positions"]}
        realized={c:ZERO for c in CCY};dividends=realized.copy();fees=realized.copy()
        tax_paid={c:ZERO for c in CCY};tax_estimate=tax_paid.copy();fx_fees=tax_paid.copy()
        trade_notional={c:{"BUY":ZERO,"SELL":ZERO} for c in CCY}
        by_asset={};events=[x["event"] for x in records if x["event"]["kind"]!="VOID"]
        events.sort(key=lambda e:(timestamp(e["at"]),e["id"]))
        # ID is not a broker execution sequence; never infer ambiguous trade order.
        grouped={}
        for e in events:
            for c in CCY if e["kind"]=="FX" else (e["currency"],):
                grouped.setdefault((e["at"],c),[]).append(e["kind"])
        if any(len(kinds)>1 and any(k in ("BUY","SELL","FX","SPLIT") for k in kinds) for kinds in grouped.values()):return status("AMBIGUOUS_EVENT_ORDER")
        if any(timestamp(e["at"])<=timestamp(opening["as_of"]) for e in events):
            return status("EVENT_AT_OR_BEFORE_OPENING")
        if any(timestamp(e["at"])>timestamp(snapshots[-1][1]["as_of"]) for e in events):
            return status("EVENT_AFTER_CLOSING")
        idx=0;marks=[];flow_gap=False;fx_gap=False;prior=None;fx_pnl=ZERO;fx_decomp=True;prior_usd=None;prior_fx=None
        for sha,s in snapshots:
            at=timestamp(s["as_of"]);flow=ZERO;flow_events=[]
            usd_nav=d(s["securities_native"]["USD"])+(d(s["cash"]["USD"]) if s["cash"]["USD"] is not None else ZERO)
            fx=d(s["fx_usd_krw"]) if s["fx_usd_krw"] is not None else None
            if prior_usd is not None and prior_usd!=0:
                if fx is None or prior_fx is None:fx_decomp=False
                else:fx_pnl+=prior_usd*(fx-prior_fx)
            prior_usd,prior_fx=usd_nav,fx
            while idx<len(events) and timestamp(events[idx]["at"])<=at:
                e=events[idx];idx+=1;c=e["currency"];kind=e["kind"];key=(c,e["symbol"])
                cash[c]+=d(e["cash_delta"]);fees[c]+=d(e["cost"]);dividends[c]+=d(e["dividend"])
                if cash[c]<0:return status("NEGATIVE_CASH_OR_MISSING_EVENT")
                if kind=="FX":
                    cash[e["target_currency"]]+=d(e["target_cash_delta"]);fx_fees[c]+=d(e["fee"])
                elif kind=="SPLIT":
                    if key not in lots:return status("SPLIT_WITHOUT_POSITION")
                    held,basis=lots[key];new=held*d(e["quantity"])/d(e["price"])
                    if new.as_tuple().exponent < -12:return status("FRACTIONAL_SPLIT_REQUIRES_EXPLICIT_CASH_EVENT")
                    lots[key]=(new,basis)
                elif kind=="TAX_PAID":tax_paid[c]+=d(e["amount"])
                elif kind=="TAX_ESTIMATE":tax_estimate[c]+=d(e["amount"])
                if kind in ("BUY","SELL"):
                    q,p,f=map(d,(e["quantity"],e["price"],e["fee"]))
                    trade_notional[c][kind]+=q*p
                    held,basis=lots.get(key,(ZERO,ZERO))
                    if kind=="BUY":lots[key]=(held+q,basis+q*p+f)
                    else:
                        if q>held:return status("OVERSELL_OR_MISSING_EVENT")
                        cost=basis if q==held else basis*q/held
                        pnl=q*p-f-cost
                        realized[c]+=pnl;by_asset[key]=by_asset.get(key,ZERO)+pnl
                        if q==held:lots.pop(key,None)
                        else:lots[key]=(held-q,basis-cost)
                if kind in ("DEPOSIT","WITHDRAWAL"):
                    flow_events.append(e)
                    if timestamp(e["at"])!=at:flow_gap=True
                    rate=Decimal(1) if c=="KRW" else (d(s["fx_usd_krw"]) if s["fx_usd_krw"] is not None else None)
                    if rate is None:fx_gap=True
                    else:flow+=d(e["external_flow"])*rate
            if any(s["cash"][c] is None or d(s["cash"][c])!=cash[c] for c in CCY):return status("CASH_MISMATCH")
            actual={(p["currency"],p["symbol"]):d(p["quantity"]) for p in s["positions"]}
            if actual!={k:v[0] for k,v in lots.items()}:return status("QUANTITY_MISMATCH")
            # Same timestamp external flows + other events have unknown ordering.
            if flow_events and any(e["kind"] not in ("DEPOSIT","WITHDRAWAL") and timestamp(e["at"])==at for e in events):flow_gap=True
            if s["nav_krw"] is None:fx_gap=True
            else:
                nav=d(s["nav_krw"])
                if nav<=0 or nav-flow<=0:flow_gap=True
                marks.append({"at":s["as_of"],"currency":"KRW","nav_before_flow":fmt(nav-flow),
                  "nav_after_flow":fmt(nav),"external_flow":fmt(flow),"evidence_ref":sha,
                  "valuation_state":"RECONCILED_FULL_NAV"})
            prior=s
        unrealized={c:ZERO for c in CCY}
        for row in prior["positions"]:
            key=(row["currency"],row["symbol"]);q,basis=lots[key]
            unrealized[key[0]]+=q*d(row["mark"])-basis
        turnover={"state":"BLOCKED","method":"HALF_GROSS_NOTIONAL_OVER_MEAN_ENDPOINT_NAV","fraction":None,"reason":"TRADE_FX_OR_NAV_MISSING","annualized":False,"policy_approved":False,"native_notional":{c:{k:fmt(v) for k,v in m.items()} for c,m in trade_notional.items()}}
        if not flow_gap and not fx_gap and all(v==0 for v in trade_notional["USD"].values()) and opening["nav_krw"] is not None and prior["nav_krw"] is not None:
            mean=(d(opening["nav_krw"])+d(prior["nav_krw"]))/2
            if mean>0:turnover.update(state="OWNER_REPORTED_REFERENCE",fraction=fmt(sum(trade_notional["KRW"].values())/2/mean),reason=None)
        result={"state":"OWNER_LEDGER_RECONCILED","turnover_reference":turnover,"source":"MANUAL","method":METHOD,
                "qualification":"INTERNAL_RECONCILIATION_ONLY_NOT_BROKER_OR_TAX",
                "opening_at":opening["as_of"],"closing_at":prior["as_of"],"event_count":len(events),
                "opening_cost_basis":"OWNER_REPORTED_AVERAGE_UNVERIFIED" if opening["positions"] else "EMPTY_OPENING",
                "fx_attribution":None,
                "realized_native":{c:fmt(realized[c]) for c in CCY},"unrealized_native":{c:fmt(unrealized[c]) for c in CCY},
                "dividends_native":{c:fmt(dividends[c]) for c in CCY},"fees_native":{c:fmt(fees[c]) for c in CCY},
                "tax_paid_native":{c:fmt(tax_paid[c]) for c in CCY},"tax_estimate_native":{c:fmt(tax_estimate[c]) for c in CCY},
                "fx_fees_native":{c:fmt(fx_fees[c]) for c in CCY},
                "asset_realized":[{"currency":c,"symbol":s,"pnl":fmt(v)} for (c,s),v in sorted(by_asset.items())],
                "performance":None,"performance_blocker":None,"broker_confirmed":False,
                "flow_coverage_independently_verified":False,"decision_authorized":False,"order_authorized":False}
        if flow_gap or fx_gap:
            result["performance_blocker"]="FLOW_BOUNDARY_OR_FX_MISSING"
        else:
            try:
                perf=performance_view.evaluate(marks,currency="KRW",scope="FULL_NAV",flow_coverage_confirmed=True)
                perf["mwr"]=irr(marks)
                result["performance"]=perf
                if fx_decomp:
                    result["fx_attribution"]={"method":"PRIOR_USD_NAV_TIMES_FX_CHANGE_AT_MARKS",
                         "fx_carry_krw":fmt(fx_pnl),"local_asset_and_income_krw":fmt(d(perf["investment_pnl"])-fx_pnl),
                         "intraperiod_trade_fx_verified":False}
            except ValueError:
                result["performance_blocker"]="BOUNDARY_PRECISION_OR_NAV_INVALID"
        return result

def reconcile_paper(state, *, case_id, asset_id, end, deposit_usd, usd_krw, environment):
    """One closed USD episode, fixed FX, optional terminal deposit, no portfolio DB.

    Only exact journal-compatible amounts are admitted. Do not guess rounding for
    fractional fills, intraperiod flows, additional positions or changing FX.
    """
    from portfolio_projection import number
    require(environment == "SCENARIO" and state.get("schema") == "quantrade_paper_state_v1"
            and state.get("position") is None and len(state["closed_episodes"]) == 1, "SCENARIO_ONLY")
    e = state["closed_episodes"][0]
    require(e["mode"] == "PAPER" and e["side"] == "LONG" and e["strategy_id"] == case_id
            and e["symbol"] == asset_id and all(e["provenance"].get(k) for k in ("entry_source", "exit_source")),
            "PAPER_BINDING")
    start = state["benchmark_seed_at"]
    require(timestamp(start) < timestamp(e["opened_at"]) < timestamp(e["closed_at"]) < timestamp(end)
            and timestamp(state["updated_at"]) == timestamp(e["closed_at"]), "EPISODE_TIME")
    flow = number(deposit_usd, nonnegative=True)
    fx = number(usd_krw, nonnegative=True)
    require(fx > 0, "FX_REQUIRED")

    def amount(x):
        return number(str(x))

    def mark(at, cash):
        snap = normalize(dict(as_of=at, cash={"KRW":"0", "USD":fmt(cash)}, fx_usd_krw=fmt(fx), positions=[]))
        body = json.dumps(snap, sort_keys=True, separators=(",",":"), allow_nan=False).encode()
        return hashlib.sha256(body).hexdigest(), snap

    events = []
    for side, kind, at in (("entry", "BUY", "opened_at"), ("exit", "SELL", "closed_at")):
        event = normalize_event(dict(id=side, kind=kind, at=e[at], currency="USD", symbol=asset_id,
            quantity=fmt(amount(e["quantity"])), price=fmt(amount(e[side+"_fill_price"])),
            fee=fmt(amount(e[side+"_fee_usd"])), amount=None, note=None))
        events.append({"event":event})
    if flow:
        events.append({"event":normalize_event(dict(id="deposit", kind="DEPOSIT", at=end, currency="USD",
            symbol=None, amount=fmt(flow), quantity=None, price=None, fee=None, note=None))})
    with localcontext(Context(prec=80)):
        initial = amount(state["starting_capital_usd"])
        final = amount(state["cash_usd"])
        require(initial > 0 and initial + d(events[0]["event"]["cash_delta"]) >= 0, "PAPER_CASH")
        r = reconcile([mark(start, initial), mark(end, final + flow)], events)
        require(r["state"] == "OWNER_LEDGER_RECONCILED" and r["performance"], "PAPER_RECONCILIATION")
        net = d(r["realized_native"]["USD"])
        require(net == amount(e["net_pnl_usd"]) == amount(state["realized_pnl_usd"]) == final - initial
                and net + d(r["fees_native"]["USD"]) == amount(e["gross_pnl_usd"])
                and d(r["performance"]["investment_pnl"]) == net * fx, "PAPER_PNL_MISMATCH")
        return dict(r, source="SCENARIO", state="PAPER_RECONCILED", qualification="SYNTHETIC_ONLY",
                    case_id=case_id, episode_id=e["episode_id"])
