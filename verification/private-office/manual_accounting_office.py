"""Owner-only reconciled report, rendered using existing manual office gate."""
import sqlite3
from manual_office import gate, esc
import manual_accounting
PATH="/assets/manual/performance"

def get(handler):
    if not gate(handler):return
    try:
        r=manual_accounting.read(handler.server.manual_db)
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError, ArithmeticError):
        r=manual_accounting.status("INTEGRITY_OR_STORAGE_FAILURE")
    e=esc
    html='<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>성과 대조</title><style>body{font:15px system-ui;background:white;color:#222}main{max-width:720px;margin:auto;padding:16px}a{color:inherit}table{width:100%;border-collapse:collapse}td,th{text-align:right;border-bottom:1px solid #ccc;padding:8px;overflow-wrap:anywhere}</style><main><a href="/assets/manual">‹ 수동 포트폴리오</a><h1>성과 대조</h1><p>소유자 입력 내부 대조 · 증권사 확인 및 세무 계산 아님 · 주문 비활성</p>'
    if r["state"]=="BLOCKED":
        html+="<p>대조 불가: "+e(r["reason"])+"</p>"
    else:
        html+="<p>"+e(r["opening_at"])+" ~ "+e(r["closing_at"])+"</p><p>이동평균 원가 · 매수 수수료 포함, 매도 수수료 차감</p><table><tr><th>항목</th><th>KRW</th><th>USD</th></tr>"
        for k,label in (("realized_native","실현손익"),("unrealized_native","미실현손익"),("dividends_native","배당"),("fees_native","수수료 (중복 차감 금지)")):
            html+="<tr><td>"+label+"</td>"+"".join("<td>"+e(r[k][c])+"</td>" for c in ("KRW","USD"))+"</tr>"
        html+="</table>"
        p=r["performance"]
        if p:
            html+="<p>투자 손익(KRW): "+e(p["investment_pnl"])+"</p><p>TWR: "+e(round(float(p["twr_fraction"])*100,4))+"%</p>"
            m=p["mwr"]
            html+="<p>MWR (연율 XIRR): "+(e(round(m["annualized_fraction"]*100,4))+"%" if m["state"]=="COMPUTED" else e(m["reason"]))+"</p>"
        else:html+="<p>수익률 미산출: "+e(r["performance_blocker"])+"</p>"
    html+="<p>빈 보유종목으로 시작하는 최초 스냅샷, 이후 전체 거래 및 현금 기록, 종료 스냅샷 필요. 모든 입출금 시각의 평가 스냅샷 필요. 누락 거래, 환전·기업행위, 시세/환율 자동 검증 및 독립 증빙은 미지원입니다.</p></main></html>"
    handler.send(200,html.encode())
