"""Owner-only F08 projection in the authenticated Office report sheet."""
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
from pathlib import Path
import sqlite3

from manual_portfolio import private_path
from quantrade.workbench.entry_review import read_latest
from quantrade.workbench.local_report import instant

REASONS = {
    "ENTRY_CONDITION_MET": "검토 기준에 도달했습니다. 매매 승인이 아닙니다.",
    "ABOVE_ENTRY": "종가가 검토 기준보다 높습니다.",
    "CLOSE_SOURCE_UNAVAILABLE": "종가를 수신하지 못했습니다.",
    "CLOSE_RESPONSE_INVALID": "종목·거래일·가격 검증에 실패했습니다.",
    "MISSING_QUOTE": "해당 거래일의 종가가 없습니다.",
    "QUOTE_NOT_FINAL": "종가 확정과 기업행사 조정 여부를 확인해야 합니다.",
    "SESSION_FRESHNESS_UNVERIFIED": "최근 정규장 종가인지 확인해야 합니다.",
    "LOCAL_RECORD_NOT_FOUND": "해당 검토 기준의 승인 기록이 없습니다. 종가를 요청하지 않았습니다.",
    "LOCAL_RECORD_MISMATCH": "저장된 승인 기록이 검토 기준과 일치하지 않습니다.",
    "LOCAL_RECORD_AFTER_AS_OF": "승인 기록이 보고서 기준 시각보다 늦습니다.",
    "APPROVAL_MISMATCH": "Founder 승인 기록과 평가 기준이 일치하지 않습니다.",
    "TARGET_NOT_CURRENT": "승인이 만료되었거나 철회되었습니다.",
    "MISSING_TARGET": "승인된 평가 기준이 없습니다.",
}


def panel(manual_db, now):
    def blocked(reason):
        return '<section class="block"><h2>종가 검토 · BLOCKED</h2><p>'+reason+'</p></section>'

    if not manual_db:
        return blocked("개인 저장소 연결 또는 암호화 확인이 필요합니다.")
    try:
        db = private_path(Path(manual_db).with_name("runs.sqlite3"))
        if db == Path(manual_db) or not db.is_file():
            return blocked("저장된 검토 보고서가 없습니다.")
        report = read_latest(db)
        age = now - instant(report["as_of"]).timestamp()
        if age < 0:
            return blocked("보고서 기준 시각이 현재보다 늦습니다.")
        scope = "합성 시험" if report["mode"] == "SYNTHETIC" else "참고 입력 · 실제 종가 미검증"
        stamp = datetime.fromtimestamp(now-age, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        html = ['<section class="block"><h2>종가 검토 · '+scope+'</h2>',
                '<p>'+stamp+' · '+str(int(age//3600))+'시간 전</p>',
                '<p class="notice">저장 시점의 결과입니다. 실시간 판단과 주문은 비활성 상태입니다.</p>']
        for row in report["rows"]:
            def field(key):
                return escape(str(row.get(key) if row.get(key) is not None else "—"))
            price = field("reference_price" if "reference_price" in row else "price")
            gap = "—" if row["gap"] is None else format(Decimal(row["gap"])*100, "+.2f")+"%"
            reason = escape(REASONS.get(row["reason"], row["reason"] or "검토 필요"))
            html.extend([
                '<div class="row"><span>'+field("instrument")+'</span><strong>'+field("status")+'</strong></div>',
                '<p>'+reason+'</p>',
                '<p>'+field("currency")+' · 종가 '+price+' · 기준 '+field("entry_price")+' · 차이 '+gap+'</p>',
                '<small>'+field("session_date")+' · '+field("source")+' · 평가 '+field("target_version")+
                ' · 만료 '+field("expires_at")+'</small>'])
        return "".join(html)+'</section>'
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
        return blocked("최신 보고서의 발행 상태와 무결성을 확인할 수 없습니다. 이전 결과는 표시하지 않습니다.")
