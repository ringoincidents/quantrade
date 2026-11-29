"""Existing manual office subpage: owner-only event entry and revision history."""
import csv
import sqlite3
import re
from datetime import datetime,timezone
from urllib.parse import parse_qs
import manual_office as base
import manual_journal as journal
import manual_portfolio as store
from portfolio_projection import Blocked

PATH="/assets/manual/transactions"
def page(state, message=""):
    esc=base.esc
    rows=[]
    for item in state.get("records",[]):
        e=item["event"]
        rows.append("<tr>"+"".join("<td>"+esc(x)+"</td>" for x in (e["id"],e["kind"],e["at"],e["currency"],e["symbol"],e["cash_delta"]))+"</tr><tr><td colspan='6'><small>수정 기준: "+esc(item["digest"])+"</small></td></tr>")
    totals="".join("<p>"+esc(c)+" · 순외부 입출금 "+esc(x["external_flow"])+" / 배당 "+esc(x["dividend"])+" / 비용 "+esc(x["cost"])+"</p>" for c,x in state.get("totals",{}).items())
    h='<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>거래 원장</title><style>body{font:15px system-ui;background:#f7f7f5;color:#222}main{max-width:720px;margin:auto;padding:16px}a{color:inherit}label{display:block;margin-top:12px}input,select,button{box-sizing:border-box;width:100%;padding:10px;font:inherit;border:1px solid #aaa}table{width:100%;border-collapse:collapse;font-size:12px}td,th{padding:6px;border-bottom:1px solid #ddd}small{overflow-wrap:anywhere}button{margin-top:16px;background:#222;color:#fff}</style><main><a href="/assets/manual">‹ 수동 포트폴리오</a><h1>거래 원장</h1><p>수동 기록 · 계좌·자산 스냅샷과 미대조 · 주문 아님</p><p>'+esc(message)+'</p>'+totals+'<p>실현손익·TWR·MWR은 거래와 자산 경계 대조 전까지 계산하지 않습니다.</p><div style="overflow-x:auto"><table><tr><th>ID</th><th>종류</th><th>시각</th><th>통화</th><th>종목</th><th>현금 변화</th></tr>'+''.join(rows)+'</table></div>'
    h+='<form method="post" action="'+PATH+'">'
    for name,label,value in (("id","거래 ID (새 기록은 고유 ID)",""),("prior","수정 시 기존 기준 해시 (신규는 공란)",""),("at","거래 시각 (ISO 8601)",datetime.now(timezone.utc).isoformat())):
        h+='<label>'+esc(label)+'<input name="'+name+'" value="'+esc(value)+'"></label>'
    h+='<label>종류<select name="kind">'+''.join('<option>'+x+'</option>' for x in journal.KINDS)+'</select></label><label>통화<select name="currency"><option>KRW</option><option>USD</option></select></label>'
    for n,label in (("symbol","종목"),("quantity","수량 / FX 수취액 / 분할 분자"),("price","단가 / FX 수취통화÷원통화 / 분할 분모"),("fee","수수료 (원통화, 없으면 0)"),("amount","입출금·배당·세금 / FX 원통화 원금"),("note","메모 (취소 VOID는 사유 필수)")):
        h+='<label>'+esc(label)+'<input name="'+n+'"></label>'
    h+='<p>FX: 통화는 출금 통화, 금액은 원금, 수량은 반대 통화 수취액, 단가는 수취/출금 환율. SPLIT: 종목과 분자·분모만 입력. TAX_ESTIMATE는 현금에 반영되지 않으며 근거 메모 필수. 새 거래는 고유 ID를 사용합니다. 기존 ID의 수정·취소는 해당 기록의 기준 해시와 함께 입력합니다. 삭제 대신 VOID를 기록합니다.</p><button>기록 저장</button></form></main></html>'
    return h.encode()

def get(handler):
    if not base.gate(handler):return
    try:
        p=store.private_path(handler.server.manual_db)
        state=journal.read(p) if p.exists() else {}
        handler.send(200,page(state))
    except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):handler.send(503,page({},"개인 원장 접근 또는 검증 실패"))

def post(handler):
    if not base.gate(handler):return
    if handler.headers.get_all("Origin")!=[handler.auth.origin]:
        return handler.send(403,b"Forbidden","text/plain")
    try:
        lengths=handler.headers.get_all("Content-Length") or []
        if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,5}",lengths[0]) or handler.headers.get_all("Transfer-Encoding"):
            raise ValueError()
        size=int(lengths[0])
        if not 1<=size<=16000 or handler.headers.get_content_type()!="application/x-www-form-urlencoded":raise ValueError()
        raw=handler.rfile.read(size)
        if len(raw)!=size:raise ValueError()
        fields=parse_qs(raw.decode("ascii"),strict_parsing=True,keep_blank_values=True,max_num_fields=11,encoding="utf-8",errors="strict")
        if set(fields)!={"prior","id","kind","at","currency","symbol","quantity","price","fee","amount","note"} or any(len(v)!=1 for v in fields.values()):raise ValueError()
        f={k:v[0].strip() for k,v in fields.items()}
        prior=f.pop("prior")
        for k in ("symbol","quantity","price","fee","amount","note"):f[k]=f[k] or None
        journal.append(handler.server.manual_db,f,prior)
    except Blocked as e:
        if str(e)=="REVISION_CONFLICT":return handler.send(409,b"Event conflict; reload.","text/plain")
        return handler.send(400,b"Invalid event or storage configuration.","text/plain")
    except (ValueError,UnicodeError,KeyError,TypeError):return handler.send(400,b"Invalid event.","text/plain")
    except (OSError,sqlite3.Error):return handler.send(503,b"Private storage unavailable.","text/plain")
    return handler.send(303,location=PATH)
