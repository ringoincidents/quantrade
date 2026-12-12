"""Read-only ordinary order list reference from documented Toss API.
Source: https://openapi.tossinvest.com/openapi-docs/latest/openapi.json
Does not submit, modify or cancel orders. Not cash/settlement reconciliation.
"""
from datetime import datetime,timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
import hashlib,re
from portfolio_projection import number,require
OPEN={"PENDING","PARTIAL_FILLED","PENDING_CANCEL","PENDING_REPLACE"}
CLOSED={"FILLED","CANCELED","REJECTED","REPLACED","CANCEL_REJECTED","REPLACE_REJECTED","PARTIAL_FILLED"}
KST=ZoneInfo("Asia/Seoul")
def parse_page(body,group,now):
    require(group in ("OPEN","CLOSED") and isinstance(body,dict) and isinstance(body.get("orders"),list),"ORDER_SCHEMA")
    rows=body["orders"];more=body.get("hasNext");cursor=body.get("nextCursor")
    require(len(rows)<= (1000 if group=="OPEN" else 100) and type(more) is bool,"ORDER_PAGE")
    require((more and isinstance(cursor,str) and 0<len(cursor)<=4096) or (not more and cursor is None),"ORDER_CURSOR")
    require(group!="OPEN" or not more,"OPEN_NOT_COMPLETE")
    out=[];seen=set()
    for r in rows:
        ident=r["orderId"]
        require(isinstance(ident,str) and 0<len(ident)<=256 and ident not in seen,"ORDER_ID")
        seen.add(ident)
        require(r["status"] in (OPEN if group=="OPEN" else CLOSED),"ORDER_STATE")
        require(r["currency"] in ("KRW","USD") and r["side"] in ("BUY","SELL"),"ORDER_SCOPE")
        t=datetime.fromisoformat(r["orderedAt"])
        require(t.utcoffset() is not None and t<=now,"ORDER_TIME")
        symbol=r["symbol"]
        require(isinstance(symbol,str) and re.fullmatch(r"[A-Za-z0-9.-]{1,40}",symbol),"ORDER_SYMBOL")
        def nullable(x):return None if x is None else str(number(x,nonnegative=True))
        e=r["execution"];require(isinstance(e,dict),"EXECUTION_SCHEMA")
        q=nullable(r.get("quantity"));filled=nullable(e.get("filledQuantity"))
        require(filled is not None,"FILLED_QUANTITY_MISSING")
        if q is not None:require(Decimal(filled)<=Decimal(q),"FILLED_QUANTITY")
        f=e.get("filledAt")
        if f is not None:
            ft=datetime.fromisoformat(f)
            require(ft.utcoffset() is not None and t<=ft<=now,"FILL_TIME")
        out.append({"order_sha256":hashlib.sha256(ident.encode()).hexdigest(),
                    "symbol":symbol,"status":r["status"],"side":r["side"],"currency":r["currency"],
                    "ordered_at":t.isoformat(),"quantity":q,"filled_quantity":filled,
                    "limit_price":nullable(r.get("price")),"order_amount":nullable(r.get("orderAmount")),
                    "filled_amount":nullable(e.get("filledAmount")),"commission":nullable(e.get("commission")),
                    "tax":nullable(e.get("tax")),"filled_at":f})
    return out,cursor
def collect(reader,account_ids,*,now,sleep,max_calls=12):
    require(0<len(account_ids)<=10 and len(set(account_ids))==len(account_ids),"ACCOUNT_SCOPE")
    require(type(max_calls) is int and 1<=max_calls<=12,"CALL_CAP")
    calls=0;accounts=[];stopped=False
    day=now.astimezone(KST).date()
    for idx,account in enumerate(account_ids,1):
        record={"snapshot_account_index":idx,"OPEN":{"state":"NOT_RUN","orders":[]},"CLOSED":{"state":"NOT_RUN","orders":[]}}
        accounts.append(record)
        for group in ("OPEN","CLOSED"):
            if stopped or calls>=max_calls or reader.clock()+8>=reader.deadline:continue
            dst=record[group];cursor=None;seen=set()
            try:
                for _ in range(1 if group=="OPEN" else 2):
                    if calls>=max_calls or reader.clock()+8>=reader.deadline:break
                    if calls:sleep(1)
                    calls+=1
                    params={"status":group}
                    if group=="CLOSED":
                        params.update({"from":(day-timedelta(days=7)).isoformat(),"to":day.isoformat(),"limit":100})
                        if cursor is not None:params["cursor"]=cursor
                    rows,nxt=parse_page(reader._read("/api/v1/orders",account=account,params=params),group,now)
                    for row in rows:
                        require(row["order_sha256"] not in seen,"ORDER_DUPLICATE")
                        seen.add(row["order_sha256"])
                    dst["orders"].extend(rows)
                    dst["state"]="COMPLETE_QUERY" if nxt is None else "PARTIAL_PAGE"
                    if nxt is None:break
                    require(nxt!=cursor,"ORDER_CURSOR_REPEAT");cursor=nxt
            except Exception:
                dst["state"]="BLOCKED";stopped=True
    return {"schema":"QT-ORDINARY-ORDER-OBSERVATION-v1","observed_at":now.isoformat(),"calls":calls,
        "accounts":accounts,"ordinary_open_scope_complete":all(a["OPEN"]["state"]=="COMPLETE_QUERY" for a in accounts),
        "closed_window_complete":all(a["CLOSED"]["state"]=="COMPLETE_QUERY" for a in accounts),
        "closed_window_basis":"orderedAt KST","closed_from":(day-timedelta(days=7)).isoformat(),"closed_to":day.isoformat(),
        "conditional_orders_verified":False,"cash_reconciled":False,"decision_authorized":False,"order_authorized":False}
