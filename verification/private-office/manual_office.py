"""Authenticated owner-manual snapshot editor. No broker, public projection or trading."""
import csv
import io
import re
import sqlite3
from datetime import datetime, timezone
from html import escape
from urllib.parse import parse_qs

import manual_portfolio as store
from portfolio_projection import Blocked

PATH = "/assets/manual"
MAX_BODY = 512_000
FIELDS = ("symbol","currency","quantity","average_price","mark")

def esc(value):
    return escape(str(value) if value is not None else "", quote=True)

def gate(handler):
    if not handler.preflight():
        return False
    if not handler.auth.active(handler.session()):
        handler.send(303, location="/login")
        return False
    if not handler.server.available_manual_db():
        handler.send(503, page(None, "", "개인 저장소 잠김 또는 승인·설정 필요"))
        return False
    return True

def read_current(path):
    p = store.private_path(path)
    if not p.exists():
        return "", None
    try:
        return store.latest_record(p)
    except Blocked as e:
        if str(e) == "NO_SNAPSHOT":
            return "", None
        raise

def page(snapshot, revision, message=""):
    s = snapshot or {}
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for row in s.get("positions", []):
        writer.writerow([row.get(k) if row.get(k) is not None else "" for k in FIELDS])
    cash = s.get("cash", {})
    rows = "".join("<tr>"+"".join("<td>"+esc(x)+"</td>" for x in
        (r["symbol"],r["currency"],r["quantity"],r["market_value"],r["unrealized_pnl"],
         r["nav_weight_fraction"]))+"</tr>" for r in s.get("positions", []))
    html = '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>수동 포트폴리오</title><style>body{font:15px system-ui;color:#222;background:#f7f7f5;margin:0}main{max-width:720px;margin:auto;padding:20px}a{color:inherit}label{display:block;margin:14px 0 4px}input,textarea,button{font:inherit;box-sizing:border-box;padding:10px;border:1px solid #aaa;border-radius:3px;background:white;width:100%}textarea{min-height:160px}table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:8px;border-bottom:1px solid #ddd;text-align:left}.scroll{overflow-x:auto}p{line-height:1.5}button{margin:14px 0;background:#252525;color:white}</style><main><a href="/workspace?space=office">‹ 오피스</a><h1>수동 포트폴리오</h1><p>소유자 입력 · 시장가격 자동 확인 아님 · 주문 및 승인 비활성</p><p><a href="/assets/manual/transactions">거래·입출금·배당 원장</a> · <a href="/assets/manual/performance">성과 대조</a></p>'
    html += "<p>"+esc(message)+"</p>"
    if s:
        html += "<p>기준: "+esc(s.get("as_of"))+"<br>총자산(KRW): "+esc(s.get("nav_krw") if s.get("nav_krw") is not None else "미확정")+"<br>미실현손익은 종목별 현지 통화 기준입니다.</p>"
        html += '<div class="scroll"><table><thead><tr><th>종목</th><th>통화</th><th>수량</th><th>평가액</th><th>미실현손익</th><th>NAV 비중(0~1)</th></tr></thead><tbody>'+rows+'</tbody></table></div>'
    html += '<form method="post" action="'+PATH+'"><input type="hidden" name="revision" value="'+esc(revision)+'">'
    for name,label,value in (
        ("as_of","기준 시각 (ISO 8601, 시간대 포함)",s.get("as_of") or datetime.now(timezone.utc).isoformat()),
        ("krw","원화 현금 (모르면 공란)",cash.get("KRW")),
        ("usd","달러 현금 (모르면 공란)",cash.get("USD")),
        ("fx","USD/KRW 환율 (모르면 공란)",s.get("fx_usd_krw"))):
        html += '<label for="'+name+'">'+esc(label)+'</label><input id="'+name+'" name="'+name+'" value="'+esc(value)+'" '+('required' if name=="as_of" else 'inputmode="decimal"')+'>'
    html += '<label for="positions">보유종목 (한 줄씩 추가·삭제, CSV)</label><p>종목,통화,수량,평균단가,평가단가 순서. 예: TEST,USD,2,9,10. 전부 삭제하면 빈 목록으로 저장합니다.</p><textarea id="positions" name="positions" spellcheck="false">'+esc(buf.getvalue())+'</textarea><p>저장하면 새 스냅샷이 기록됩니다. 실제 거래 내역이나 현금흐름을 추정하지 않습니다.</p><button>스냅샷 저장</button></form></main></html>'
    return html.encode("utf-8")

def get(handler):
    if not gate(handler):
        return
    try:
        revision,snapshot = read_current(handler.server.manual_db)
        handler.send(200,page(snapshot,revision))
    except (ValueError,OSError,sqlite3.Error):
        handler.send(503,page(None,"","개인 저장소 접근 불가"))

def parse_form(raw):
    fields = parse_qs(raw.decode("ascii"),strict_parsing=True,keep_blank_values=True,max_num_fields=6,encoding="utf-8",errors="strict")
    if set(fields)!={"revision","as_of","krw","usd","fx","positions"} or any(len(v)!=1 for v in fields.values()):
        raise ValueError("INVALID_FIELDS")
    f={k:v[0] for k,v in fields.items()}
    if f["revision"] and not re.fullmatch(r"[a-f0-9]{64}",f["revision"]):
        raise ValueError("INVALID_REVISION")
    positions=[]
    for row in csv.reader(io.StringIO(f["positions"]),strict=True):
        if not row or all(not x.strip() for x in row):
            continue
        if len(row)!=5 or len(positions)>=1000:
            raise ValueError("INVALID_ROW")
        row=[x.strip() for x in row]
        row[3]=row[3] or None
        positions.append(dict(zip(FIELDS,row)))
    return f["revision"], {"as_of":f["as_of"],"positions":positions,
        "cash":{"KRW":f["krw"].strip() or None,"USD":f["usd"].strip() or None},
        "fx_usd_krw":f["fx"].strip() or None}

def post(handler):
    if not gate(handler):
        return
    if handler.headers.get_all("Origin") != [handler.auth.origin]:
        return handler.send(403,b"Forbidden","text/plain")
    try:
        lengths=handler.headers.get_all("Content-Length") or []
        if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,6}",lengths[0]) or handler.headers.get_all("Transfer-Encoding"):
            raise ValueError("INVALID_LENGTH")
        size=int(lengths[0])
        if not 1<=size<=MAX_BODY or handler.headers.get_content_type()!="application/x-www-form-urlencoded":
            raise ValueError("INVALID_BODY")
        raw=handler.rfile.read(size)
        if len(raw)!=size:
            raise ValueError("TRUNCATED_BODY")
        revision,document=parse_form(raw)
        # Never log payload or user-provided exception text.
        store.append(handler.server.manual_db,document,expected_digest=revision)
    except Blocked as e:
        if str(e) in ("REVISION_CONFLICT","OLDER_SNAPSHOT"):
            return handler.send(409,b"Snapshot conflict; reload before retry.","text/plain")
        return handler.send(400,b"Invalid snapshot or storage configuration.","text/plain")
    except (ValueError,UnicodeError,csv.Error):
        return handler.send(400,b"Invalid snapshot.","text/plain")
    except (OSError,sqlite3.Error):
        return handler.send(503,b"Private storage unavailable.","text/plain")
    handler.send(303,location=PATH)
