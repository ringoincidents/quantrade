"""Owner-only reconciled report, rendered using existing manual office gate."""
import sqlite3
from manual_office import gate, esc
import manual_accounting
import operating_cost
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
        for k,label in (("realized_native","실현손익"),("unrealized_native","미실현손익"),("dividends_native","배당"),("fees_native","수수료 (중복 차감 금지)"),("fx_fees_native","환전 수수료 (수수료에 포함)"),("tax_paid_native","실납부 세금"),("tax_estimate_native","추정 세금 (현금 미반영)")):
            html+="<tr><td>"+label+"</td>"+"".join("<td>"+e(r[k][c])+"</td>" for c in ("KRW","USD"))+"</tr>"
        html+="</table>"
        if r.get("opening_cost_basis")=="OWNER_REPORTED_AVERAGE_UNVERIFIED":html+="<p>기초 원가: 소유자 입력 평균가 · 기존 수수료 반영 여부 미검증</p>"
        try:
            cost=operating_cost.report(handler.server.manual_db,r["opening_at"],r["closing_at"])
            html+="<p>기록된 운영·연구비: "+e(cost["count"])+"건 · 원화 환산 불가 "+e(cost["missing_fx"])+"건</p>"
            for k,label in (("CASH_PAID","실지급"),("ALLOCATED","배정"),("NONCASH_ESTIMATE","비현금 추정")):
                html+="<p>"+label+": "+e(cost["totals_krw"][k])+" KRW</p>"
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):html+="<p>비용 원장 검증 실패</p>"
        tr=r.get("turnover_reference")
        if tr:
            html+="<p>거래 회전율 (기간, 양방향 거래대금 ÷ 2 ÷ 기초·기말 평균 NAV, 후보 방식): "+(e(round(float(tr["fraction"])*100,4))+"%" if tr["fraction"] is not None else e(tr["reason"]))+"</p>"
            html+="<p>거래대금: "+e(tr["native_notional"]["KRW"]["BUY"])+" / "+e(tr["native_notional"]["KRW"]["SELL"])+" KRW (매수 / 매도)</p>"
        p=r["performance"]
        if p:
            html+="<p>투자 손익(KRW): "+e(p["investment_pnl"])+"</p><p>TWR: "+e(round(float(p["twr_fraction"])*100,4))+"%</p><p>현재 낙폭: "+e(round(float(p["current_drawdown_fraction"])*100,4))+"% / 표본 최대 낙폭: "+e(round(float(p["sampled_max_drawdown_fraction"])*100,4))+"%</p>"
            fx=r.get("fx_attribution")
            if fx:html+="<p>평가 시점 기준 환율 기여(KRW): "+e(fx["fx_carry_krw"])+" / 현지 자산·소득 효과: "+e(fx["local_asset_and_income_krw"])+"</p><p>거래 순간의 환율 손익을 검증한 값은 아닙니다.</p>"
            m=p["mwr"]
            html+="<p>MWR (연율 XIRR): "+(e(round(m["annualized_fraction"]*100,4))+"%" if m["state"]=="COMPUTED" else e(m["reason"]))+"</p>"
        else:html+="<p>수익률 미산출: "+e(r["performance_blocker"])+"</p>"
    html+="<p>정책 벤치마크: 승인된 지수·비중·환헤지 정의 미확정. 운영비 차감 후 이익: 비용 원장 미대조.</p><p>최초 스냅샷의 기존 보유종목에는 소유자 입력 원가 필요. 이후 전체 거래·현금 기록과 종료 스냅샷 필요. 모든 입출금 시각의 평가 스냅샷 필요. 누락 거래, 환전 및 단순 분할 기록 지원. 현금 대체 지급·합병 등 복합 기업행위, 시세/환율 자동 검증 및 독립 증빙은 미지원입니다.</p></main></html>"
    handler.send(200,html.encode())
