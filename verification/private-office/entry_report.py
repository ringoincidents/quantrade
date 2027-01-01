"""Owner-only F08 projection in the authenticated Office report sheet."""
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
from pathlib import Path
import sqlite3
import os
import stat
from contextlib import closing

from manual_portfolio import private_path
from quantrade.workbench.entry_review import read_latest_connection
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
    "REFERENCE_APPROVAL_CHANGED": "요청 직전 승인 상태가 변경되어 종가를 요청하지 않았습니다.",
    "TARGET_NOT_CURRENT": "승인이 만료되었거나 철회되었습니다.",
    "MISSING_TARGET": "승인된 평가 기준이 없습니다.",
}


def report_db(manual_db, *, private_gate=None):
    """Resolve the sibling store, not just the separately gated portfolio DB."""
    if not manual_db:
        raise ValueError("PRIVATE_STORAGE_REQUIRED")
    manual = private_path(manual_db)
    db = private_path(manual.with_name("runs.sqlite3"))
    if db == manual:
        raise ValueError("REPORT_STORE_OVERLAP")
    if private_gate is not None:
        if not private_gate.check(manual)["private_access"] or not private_gate.check(db)["private_access"]:
            raise ValueError("REPORT_MOUNT_UNVERIFIED")
    return db


MAX_SNAPSHOT_BYTES = 32 * 1024 * 1024


def sidecars(db):
    return any(os.path.lexists(str(db)+suffix) for suffix in ("-wal","-shm","-journal"))


def file_stamp(st):
    return (st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_nlink,
            st.st_size,st.st_mtime_ns,st.st_ctime_ns)


def detached_report(db, *, display_history=False):
    """Copy a bounded rollback-mode observation to RAM; SQLite never opens
    the source path. Reject observable concurrent changes, not a writer-lock
    or a guarantee of future freshness. No temporary file on disk.
    """
    if sidecars(db):
        raise ValueError("STORE_BUSY_OR_WAL")
    fd=os.open(db,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid()
            or stat.S_IMODE(st.st_mode)!=0o600 or st.st_nlink!=1
            or st.st_dev!=db.parent.stat().st_dev or not 100<=st.st_size<=MAX_SNAPSHOT_BYTES):
            raise ValueError("STORE_FORMAT_UNVERIFIED")
        stamp=file_stamp(st)
        raw=f.read(MAX_SNAPSHOT_BYTES+1)
        if (len(raw)!=st.st_size or file_stamp(os.fstat(f.fileno()))!=stamp
            or file_stamp(db.lstat())!=stamp or sidecars(db)):
            raise ValueError("STORE_CHANGED")
        if raw[:16]!=b"SQLite format 3\x00" or raw[18:20]!=b"\x01\x01":
            raise ValueError("STORE_FORMAT_UNVERIFIED")
        with closing(sqlite3.connect(":memory:")) as con:
            con.deserialize(raw)
            con.execute("PRAGMA trusted_schema=OFF")
            con.execute("PRAGMA query_only=ON")
            con.execute("PRAGMA temp_store=MEMORY")
            if con.execute("PRAGMA quick_check(1)").fetchone()!=("ok",):
                raise ValueError("STORE_FORMAT_UNVERIFIED")
            result=(read_latest_connection(con, display_history=True) if display_history else read_latest_connection(con))
        if (file_stamp(os.fstat(f.fileno()))!=stamp
            or file_stamp(db.lstat())!=stamp or sidecars(db)):
            raise ValueError("STORE_CHANGED")
        return result


def preflight(env, now, *, current_day_only=False):
    """Owner-local read-only evidence; never print holdings, paths or report data.

    Run with the actual Office service identity and existing approved settings.
    This does not authorize storage, networking, deployment or trading.
    """
    from storage_layout import runtime_gate
    result = {"schema":"QT_F08_LOCAL_PREFLIGHT_V1","state":"BLOCKED",
              "storage_verified":False,"report_verified":False,
              "reference_only":True,"backup_verified":False,
              "deployment_authorized":False,"trade_authorized":False}
    try:
        if env.get("QT_MANUAL_PORTFOLIO_ENABLED")!="1" or env.get("QT_ENTRY_REPORT_ENABLED")!="1":
            result["state"]="FEATURE_DISABLED"
            return result
        if env.get("QT_STAGE_A_PULL_ENABLED")=="1" or env.get("QT_STAGE_A_RECEIVER_ENABLED")=="1":
            result["state"]="STAGE_A_PRIVATE_DATA_PROHIBITED"
            return result
        manual=env.get("QT_MANUAL_PORTFOLIO_DB")
        gate=runtime_gate(env,manual)
        if gate is None:
            result["state"]="MOUNT_GATE_UNAVAILABLE"
            return result
        db=report_db(manual,private_gate=gate)
        result["storage_verified"]=True
        if not db.is_file():
            result["state"]="NO_REPORT"
            return result
        try:
            report=detached_report(db)
        except ValueError as exc:
            if str(exc) in {"STORE_BUSY_OR_WAL","STORE_FORMAT_UNVERIFIED","STORE_CHANGED"}:
                result["state"]=str(exc)
                return result
            raise
        result["storage_verified"]=False
        if report_db(manual,private_gate=gate)!=db:
            return result
        result["storage_verified"]=True
        observed=instant(report["as_of"])
        if observed.timestamp()>now:
            result["state"]="FUTURE_REPORT"
            return result
        if current_day_only:
            from zoneinfo import ZoneInfo
            zone=ZoneInfo("Asia/Seoul")
            if report["mode"]!="MANUAL":
                result["state"]="SYNTHETIC_NOT_ADMITTED"
                return result
            if observed.astimezone(zone).date()!=datetime.fromtimestamp(now,zone).date():
                result["state"]="STALE_REPORT"
                return result
        result["report_verified"]=True
        result["state"]="SYNTHETIC_ONLY" if report["mode"]=="SYNTHETIC" else "REFERENCE_ONLY"
        return result
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
        return result


def sop_receipt(env, now):
    """Same-day owner-local evidence only, never a quote or finality receipt."""
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("REFERENCE_CLOCK")
    return preflight(env,now.timestamp(),current_day_only=True)


def panel(manual_db, now, *, private_gate=None):
    def blocked(reason):
        return '<section class="block"><h2>종가 검토 · BLOCKED</h2><p>'+reason+'</p></section>'

    if not manual_db:
        return blocked("개인 저장소 연결 또는 암호화 확인이 필요합니다.")
    try:
        db = report_db(manual_db, private_gate=private_gate)
        if not db.is_file():
            return blocked("저장된 검토 보고서가 없습니다.")
        report = detached_report(db, display_history=True)
        if report_db(manual_db,private_gate=private_gate)!=db:
            raise ValueError("REPORT_MOUNT_UNVERIFIED")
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
            final = "합성 확정" if row.get("close_state") == "SYNTHETIC_FINAL" else "확정 미검증"
            prior = ("<p>이전 검증 입력 수신 "+field("prior_received_at")+" · 과거 기록</p>"
                     if row.get("prior_received_at") else "")
            html.extend([
                '<div class="row"><span>'+field("instrument")+'</span><strong>'+field("status")+'</strong></div>',
                '<p>'+reason+'</p>',
                '<p>'+field("currency")+' · 종가 '+price+' · 기준 '+field("entry_price")+' · 차이 '+gap+'</p>',
                '<p>요청일 '+field("session_date")+' · 공급일 '+field("provider_session")+' · '+final+'</p>',
                prior,
                '<small>'+field("source")+' · 평가 '+field("target_version")+
                ' · 만료 '+field("expires_at")+'</small>'])
        return "".join(html)+'</section>'
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
        return blocked("최신 보고서의 발행 상태와 무결성을 확인할 수 없습니다. 이전 결과는 표시하지 않습니다.")


if __name__=="__main__":
    import json, os, sys, time
    if sys.argv[1:]!=["--preflight"]:
        raise SystemExit("usage: python -B entry_report.py --preflight")
    receipt=preflight(os.environ,int(time.time()))
    print(json.dumps(receipt,sort_keys=True),flush=True)
    raise SystemExit(0 if receipt["report_verified"] else 2)
