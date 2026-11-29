"""Owner-reported event journal. No order, broker reconciliation or inferred NAV."""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, Context, localcontext

from manual_portfolio import connect, timestamp, private_path
from portfolio_projection import require, number, text

KINDS=("BUY","SELL","DEPOSIT","WITHDRAWAL","DIVIDEND","FEE","VOID")
MAX_EVENTS=10000

def normalize(event):
    require(isinstance(event,dict) and set(event)=={"id","kind","at","currency","symbol","quantity","price","amount","fee","note"},"INVALID_EVENT")
    eid=event["id"];kind=event["kind"]
    require(isinstance(eid,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}",eid),"INVALID_EVENT_ID")
    require(kind in KINDS,"INVALID_KIND")
    at=timestamp(event["at"])
    require(at<=datetime.now(timezone.utc),"FUTURE_EVENT")
    currency=event["currency"]
    require(currency in ("KRW","USD"),"INVALID_CURRENCY")
    symbol=event["symbol"]
    if symbol is not None:text(symbol,40)
    note=event["note"]
    if note is not None:text(note,240)
    def numeric(k):
        return None if event[k] is None else number(event[k],nonnegative=True)
    q,p,amount,fee=(numeric(k) for k in ("quantity","price","amount","fee"))
    with localcontext(Context(prec=80)):
        external=Decimal(0); dividend=Decimal(0); costs=Decimal(0)
        if kind in ("BUY","SELL"):
            require(symbol is not None and q is not None and p is not None and min(q,p)>0 and fee is not None and amount is None,"TRADE_FIELDS_REQUIRED")
            notional=q*p
            costs=fee
            cash_delta=(-notional if kind=="BUY" else notional)-fee
        elif kind=="VOID":
            require(note and symbol is None and all(x is None for x in (q,p,amount,fee)),"VOID_FIELDS_INVALID")
            cash_delta=Decimal(0)
        else:
            require(q is None and p is None and fee is None and amount is not None and amount>0,"CASH_FIELDS_REQUIRED")
            require(symbol is None or kind=="DIVIDEND","SYMBOL_NOT_ALLOWED")
            cash_delta=amount if kind in ("DEPOSIT","DIVIDEND") else -amount
            external=cash_delta if kind in ("DEPOSIT","WITHDRAWAL") else Decimal(0)
            dividend=amount if kind=="DIVIDEND" else Decimal(0)
            costs=amount if kind=="FEE" else Decimal(0)
    def val(x):return None if x is None else str(x)
    return {"id":eid,"kind":kind,"at":at.isoformat(),"currency":currency,"symbol":symbol,
            "quantity":val(q),"price":val(p),"amount":val(amount),"fee":val(fee),"note":note,
            "cash_delta":str(cash_delta),"external_flow":str(external),"dividend":str(dividend),"cost":str(costs),
            "source":"MANUAL","broker_confirmed":False,"order_authorized":False}

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS manual_events(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL,
        digest TEXT UNIQUE NOT NULL, prior TEXT NOT NULL,
        recorded_at TEXT NOT NULL,payload TEXT NOT NULL)""")

def payload(event,prior):
    return json.dumps({"event":event,"prior":prior},ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)

def digest(s):return hashlib.sha256(s.encode()).hexdigest()

def append(path,event,prior=""):
    require(isinstance(prior,str) and (not prior or re.fullmatch(r"[a-f0-9]{64}",prior)),"INVALID_REVISION")
    clean=normalize(event)
    eid=clean["id"];body=payload(clean,prior);sha=digest(body)
    db=connect(path)
    try:
        init(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            rows=verified(db)
            current=rows.get(eid)
            if current and current["digest"]==sha:return sha
            require(prior==(current["digest"] if current else ""),"REVISION_CONFLICT")
            require(clean["kind"]!="VOID" or current is not None,"VOID_REQUIRES_EXISTING")
            require(db.execute("SELECT count(*) FROM manual_events").fetchone()[0]<MAX_EVENTS,"EVENT_LIMIT")
            db.execute("INSERT INTO manual_events(event_id,digest,prior,recorded_at,payload) VALUES(?,?,?,?,?)",
                       (eid,sha,prior,datetime.now(timezone.utc).isoformat(),body))
        return sha
    finally:db.close()

def verified(db):
    active={}
    rows=db.execute("SELECT event_id,digest,prior,recorded_at,payload FROM manual_events ORDER BY seq LIMIT ?",(MAX_EVENTS+1,)).fetchall()
    require(len(rows)<=MAX_EVENTS,"EVENT_LIMIT")
    for eid,sha,prior,recorded,body in rows:
        require(digest(body)==sha,"EVENT_HASH_MISMATCH")
        obj=json.loads(body);event=obj["event"]
        require(obj["prior"]==prior and event["id"]==eid,"EVENT_ID_MISMATCH")
        require(prior==(active[eid]["digest"] if eid in active else ""),"EVENT_CHAIN_MISMATCH")
        active[eid]={"digest":sha,"recorded_at":recorded,"event":event}
    return active

def read(path):
    p=private_path(path)
    records={}
    if p.exists():
        db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)
        try:
            db.execute("PRAGMA query_only=ON")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type=\x27table\x27 AND name=\x27manual_events\x27").fetchone():
                records=verified(db)
        finally:db.close()
    active=[x for x in records.values() if x["event"]["kind"]!="VOID"]
    totals={k:{"cash_delta":Decimal(0),"external_flow":Decimal(0),"dividend":Decimal(0),"cost":Decimal(0)} for k in ("KRW","USD")}
    with localcontext(Context(prec=80)):
        for item in active:
            e=item["event"]
            for k in totals[e["currency"]]:totals[e["currency"]][k]+=Decimal(e[k])
    return {"source":"MANUAL","qualification":"OWNER_REPORTED_NOT_RECONCILED",
            "records":sorted(records.values(),key=lambda x:(x["event"]["at"],x["event"]["id"]),reverse=True),
            "totals":{c:{k:str(v) for k,v in t.items()} for c,t in totals.items()},
            "realized_pnl":None,"twr":None,"mwr":None,"broker_confirmed":False,"order_authorized":False}
