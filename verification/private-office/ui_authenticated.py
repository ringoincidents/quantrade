"""Same-origin, authenticated three-space UI over the existing verification office.
No new data acquisition, authorization, trading or storage capabilities.
"""
import os,json,re
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs,quote
import server as legacy
import ui_functional_preview as ui
import manual_office
import manual_journal_office
import treasury_archive
import manual_accounting_office
import bls_archive
import storage_layout
import official_archive
import public_duty_projection
import stage_a_transport
import stage_a_pull
import operations_org_view as ops
import sop_clock
import sop_status_transport as sop_status
from datetime import datetime, timezone

PROTECTED={"/","/assets","/cases","/risk","/market","/market/bls","/market/macro/D","/market/macro/M","/market/rates","/market/sources","/inbox","/inbox/live","/reports","/reports/fundamental/live/005930","/records"}
PATHS=ui.ALLOWED|PROTECTED|ops.PATHS
def detail(path,label,small=""):
    return '<a class="item" href="/workspace/detail?path='+quote(path,safe="")+'"><span>'+ui.E(label)+('<small>'+ui.E(small)+'</small>' if small else '')+'</span><span aria-hidden="true">›</span></a>'
def private(path,label):
    return detail(path,label)
ui.private=private

def render_duty(v,space):
    e=ui.E
    if not v:return '<p class="notice">공개 업무 원장 미설정 또는 검증 실패</p>'
    mode="합성 검증" if v["environment"]=="SCENARIO" else "공개 참조 원장 · 독립 출처 검증 아님"
    at=__import__("datetime").datetime.fromtimestamp(v["generated_at"],__import__("datetime").timezone.utc).isoformat()
    out='<p class="muted">'+e(mode+" · "+at+" · "+v["freshness_state"])+'</p>'
    def row(k,x):return '<div class="row"><span>'+e(k)+'</span><strong>'+e(x)+'</strong></div>'
    if "cycle_state" in v:out+=row("검증 수집기",v["cycle_state"])
    if "audit" in v:out+=row("운영 감사",str(v["audit"]["state"])+" / "+str(v["audit"]["at"]))
    if "hourly" in v:out+=row("시간대 운영 보고",v["hourly"]["state"]+" / "+str(v["hourly"]["hour"]))
    if space=="field":
        names={"UST_PAR_2Y":"미국 2년 국채 (%)","UST_PAR_10Y":"미국 10년 국채 (%)","CUSR0000SA0":"미 CPI 지수","CUSR0000SA0L1E":"미 근원 CPI 지수","CES0000000001":"미 비농업 고용 (천 명)","LNS14000000":"미 실업률 (%)"}
        for sop,x in v["jobs"].items():
            out+=row("국채" if sop=="UST_PAR" else "미국 물가·고용",x["state"]+" / "+x["archive"])
            if v["freshness_state"]=="STALE":out+='<p class="notice">오래된 업무 원장 · 최신 시장 판단 불가</p>'
            for k,value in x["values"].items():out+=row(names[k]+" · "+value["date"],value["value"])
        rates=v["jobs"]["UST_PAR"]["values"]
        if len(rates)==2:
            from decimal import Decimal
            spread=(Decimal(rates["UST_PAR_10Y"]["value"])-Decimal(rates["UST_PAR_2Y"]["value"]))*100
            out+=row("10년-2년 국채 스프레드 (bp)",str(spread))
        if "calendar" in v:
            c=v["calendar"];out+=row("BLS 공식 일정",c["state"]+" / "+str(c["checked_at"]))
            if c["checked_at"] is not None and v["generated_at"]-c["checked_at"]>86400:out+='<p class="notice">일정 갱신 지연</p>'
            for event in c["events"]:out+=row(event["at_kst"],event["summary"])
            if c["truncated"]:out+='<p class="notice">일부 일정만 표시</p>'
    else:
        out+=row("HQ 전달 불확실 (공개 원장)",v["hq_unknown"] if v["hq_unknown"] is not None else "미확인")
        for k,p in v["periods"].items():
            out+=row(k,"전체 수행 기록" if p["all_completed"] else "일부 또는 미확인")
        out+='<p class="notice">Holdings 실제 인수 및 독립 감사와 별도입니다.</p>'
    return out

ORG_MAP=[["HQ","총괄본부","업무 배정과 누락 대조","기관별 결과 → 인수 대장","sop_schedule.py · reconcile_schedule","배정·인수 분리","수신 확인과 독립 검토"],["CLI","고객정보","계좌 스냅샷과 목표 현금 대조","잔고·약정 → 운용 여력","broker_archive.py · pc_founder.plan","원장 대조 · 현금흐름 추정","PC 목표와 서버 계좌의 연결"],["DATA","정보수집","한국·미국 거래일과 가격 검증","KRX · Massive → 일봉","price_reference.collect · price_packet.validate","휴장일 계산 · 이전 거래일 구분","두 시장 요청 거래일 일치"],["MACRO","거시경제","금리차·환율 변화 추적","FRED · 국채 → 거시 지표","macro_reference.collect","시계열 대조 · 결측 검출","현재 시점 자료·업종 자금 흐름"],["FUND","기업가치","공시와 가치 가정 검토","DART → 재무 지표","case_pilot.analyze · reference_assessment.py","결산기 검증 · 회계식 대조","최근 공시와 평가 가정 승인"],["TECH","기술분석","가격과 거래량 변화 계산","조정 일봉 → 추세·변동성","price_reference.us_report · indicators.py","SMA · RSI · MACD · ATR","가격 이력 길이와 기준일"],["STR","투자전략","추세·반등·현금 대안 비교","종목군 → 후보 순위","sector_rotation.analyze · pc_founder.research","업종 확산 · 시점별 순위","모집단·대안 전략 검증"],["CTR","반증연구","투자 가설의 무효 조건 검토","가설 → 반대 근거","local_department_review.py · pc_gate.review","독립 재계산 · 거부 조건","사건별 독립 반론"],["PORT","포트폴리오","보유 비중과 재원 확인","보유 원장 → 집중도·배분안","broker_local_assessment.py · pc_founder.portfolio","HHI · 비용 · 상관 한도","현금 포함 순자산·계좌 화면 연결"],["RISK","위험관리","충격 손실과 한도 위반 검토","노출 → 한도 판정","local_department_review.py · pc_gate.py","복합 충격 · 잔여 현금","전체 노출과 미체결 주문 검토"],["IC","투자위원회","위험과 반론을 한 사건에 대조","사건·반론 → 심의안","pc_investment_cycle.committee","모의 심의 · 거부권 검사","독립 위험 의견과 반론"],["DEC","결정관리","결정 버전과 유효기간 추적","심의 → 결정 이력","pc_receipts.basis · effective","이력 검증 · 취소·재심","선행 심의와 사전 기록"],["EXEC","집행관리","체결·보류를 구분해 재현","결정·한도 → 모의 수량","pc_research_input.outcome","가격 한도 · 미체결 분리","실주문 차단 유지"],["PERF","성과회계","평가손익과 실제 성과 구분","보유·현금흐름 → 기간 성과","broker_daily_work.py · pc_learning.posterior","입출금 보정 · 20/60일 평가","배당·세금·체결·비교지수"],["AUD","독립감사","누락과 인수 증거 추적","업무 대장 → 예외 목록","operations_audit.audit · pc_watch.py","연속성 검증 · 복구 시험","기존 예외 검토와 독립 인수"]]

def queue_view(now):
    from quantrade.institutional import sop_schedule as s
    from datetime import timedelta
    from collections import Counter
    from html import escape
    day=now.astimezone(s.KST).date()
    labels={"PRECHECK":"시장 사전 점검","FINAL_PRECHECK":"위험 최종 점검","OPEN":"개장 관측","FIRST_REVIEW":"편입 검토","INTRADAY":"장중 점검","SECOND_REVIEW":"결정 재검토","RECONCILE":"체결 대조","NO_NEW_ORDER":"신규 주문 차단 점검","CLOSE":"마감 관측","CLOSE_DATA":"종가 확인","CLOSE_PERF":"성과 대조","CLOSE_PORT":"배분 검토","CLOSE_RISK":"위험 재심","MORNING_KR":"한국 아침 보고","EVENING":"저녁 보고","RELEASE":"공시 확인","MONTHLY":"월간 검토","WEEKLY":"주간 검토","QUARTERLY":"분기 검토","ANNUAL_TOPIC":"연간 주제"}
    try:items=s.due_inventory(day-timedelta(days=1),day,now)
    except (KeyError,ValueError,OverflowError):return "일정 검증 보류",{}
    counts=Counter(x["schedule_state"] for x in items)
    tags={"DUE":"검토 시간","FUTURE":"예정","AWAIT_EVENT_OR_CALENDAR":"사건 대기","WINDOW_ELAPSED":"기간 종료"}
    by_role={}
    for row in sorted(items,key=lambda x:(list(tags).index(x["schedule_state"]),x["window_start"] or "")):
        role=row["owner"]
        name=labels.get(row["sop"],labels.get(row["scope"],row["sop"]))
        window=" → ".join(datetime.fromisoformat(x).astimezone(s.KST).strftime("%m/%d %H:%M") for x in (row["window_start"],row["window_end"]) if x)
        by_role.setdefault(role,[]).append('<p style="border-top:1px solid #dce4e9;padding-top:7px"><b>'+tags[row["schedule_state"]]+' · '+escape(name)+'</b><br>'+escape(window or "시각 미정")+' · 인계 '+escape(row["receiver"])+'</p>')
    return " · ".join(v+" "+str(counts[k]) for k,v in tags.items()),by_role


def anatomy():
    from html import escape
    h="""<section class="block" id="qt-anatomy" style="overflow-wrap:anywhere;text-align:left">
<style>
#qt-anatomy{--ink:#172e39;--quiet:#475e69;color:var(--ink);background:#f6f8f9;border:1px solid #d6e1e5;padding:16px;border-radius:18px;margin:14px 0}
#qt-anatomy *{box-sizing:border-box}
#qt-anatomy h2{font-size:21px;margin:4px 0 8px;color:var(--ink)}
#qt-anatomy p{font-size:13px;line-height:1.6;margin:6px 0;color:var(--quiet)}
#qt-anatomy .anTop{background:#113441;border-radius:12px;padding:14px;color:white}
#qt-anatomy .anTop p{color:#d4e4ea}
#qt-anatomy .anTop b{display:block;color:white;font-size:16px}
#qt-anatomy .rail{height:7px;display:flex;background:#71858e;border-radius:6px;overflow:hidden;margin:12px 0}
#qt-anatomy .rail i{background:#56dbb0;width:0}
#qt-anatomy .rail i+i{background:#ffb465}
#qt-anatomy .anGrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:8px;align-items:start}
#qt-anatomy details{background:white;border:1px solid #dae2e6;border-radius:11px;margin:0;padding:11px;min-width:0}
#qt-anatomy summary{cursor:pointer;display:block;color:var(--ink);padding:0;font-size:15px;font-weight:700}
#qt-anatomy summary::after{content:'＋';float:right}
#qt-anatomy details[open]>summary::after{content:'−'}
#qt-anatomy em{font:600 11px monospace;color:#356789;margin-right:7px}
#qt-anatomy small{display:inline-block;background:#edf1f3;color:#465866;font-size:11px;border-radius:5px;padding:3px 6px;margin:5px 0;font-weight:600}
#qt-anatomy [data-state=PARTIAL_REFERENCE]{background:#d7f5e9;color:#126144}
#qt-anatomy [data-state=BLOCKED]{background:#ffeed9;color:#8d4400}
#qt-anatomy h3{margin:16px 0 7px;font-size:14px;letter-spacing:.02em;color:#2a5368}
#qt-anatomy code{font:12px/1.6 monospace;color:#254865;white-space:normal}
#qt-anatomy .filters{display:flex;gap:5px;flex-wrap:wrap;margin:10px 0}
#qt-anatomy button{font-size:12px;border-radius:20px;background:#fff;color:#244a60;border:1px solid #bed0db;padding:7px 12px;width:auto;min-height:32px;cursor:pointer}
#qt-anatomy button[aria-pressed=true]{background:#164659;color:white}
#qt-anatomy [hidden]{display:none!important}
</style>
<h2>기관 해부도</h2>
<div class="anTop"><b id="an-count">15개 기관 · 기록 확인 중</b>
<div class="rail"><i id="an-ok"></i><i id="an-hold"></i></div>
<p id="an-time">최근 분석과 현재 실행을 구분합니다.</p>
<p id="an-portfolio">계좌 요약 대기 · 잔고 금액은 서버에 보관</p></div>
<p id="an-quote">시세 연결 확인 중</p>
<p>기관을 펼쳐 입력·산출물, 실행 코드와 남은 조건을 확인하세요. pc_ 모듈은 4060 PC에 설치된 기능입니다.</p>
<div class="filters"><button type="button" data-filter="ALL" aria-pressed="true">전체</button><button type="button" data-filter="PARTIAL_REFERENCE">참고 분석</button><button type="button" data-filter="BLOCKED">차단</button><button type="button" data-filter="UNAVAILABLE">미확인</button></div>"""
    now=datetime.now(timezone.utc)
    from zoneinfo import ZoneInfo
    summary,queue=queue_view(now)
    h+='<p><b>어제와 오늘의 일정</b> · '+now.astimezone(ZoneInfo("Asia/Seoul")).strftime("%m/%d %H:%M KST")+'<br>'+summary+'<br>열람 시 계산한 예정표입니다. 실행 기록은 위에서 별도로 확인합니다.</p>'
    for start,end,group in [(0,2,"01　총괄 · 고객"),(2,8,"02　수집 → 분석 → 반증"),(8,12,"03　배분 → 위험 → 심의 → 결정"),(12,15,"04　집행 → 성과 → 감사")]:
        h+='<div class="anGroup"><h3>'+group+'</h3><div class="anGrid">'
        for code,name,task,flow,tool,skill,gate in ORG_MAP[start:end]:
            work="".join(queue.get(code,["<p>해당 기간에 배정된 정기 일정 없음</p>"]))
            h+=f'<details data-role="{code}" data-level="UNAVAILABLE"><summary><em>{code}</em>{name}<br><small id="an-{code}">미확인</small></summary><p>{task}</p><p>{flow}</p><code>{escape(tool)}</code><p><b>기술</b>　{skill}</p><p><b>확인 조건</b>　{gate}</p><p id="trace-{code}">실행 중인 작업을 확인할 기록 없음</p>{work}</details>'
        h+='</div></div>'
    return h+"""<p id="an-empty" hidden>이 상태의 기관이 없습니다.</p>
<details style="margin-top:12px"><summary>상시 서버 점검 기록 · 2026.12.28 KST</summary>
<p>12월 27일 19:35 계좌 보관 → 19:45 시세·공시 → 19:50 포트폴리오 보관. 계좌와 포트폴리오 무결성 검사 통과. 대시보드에는 요약만 전달됩니다.</p>
<p>02:55 기관 작업 35건 중 예정 19건과 사건 대기 9건은 미등록. 기한 도래 5건과 기간 종료 2건은 참고 등록 후 차단. 새 시도 0건 · 저녁 분석 대기. 이 수치는 기관 수와 다릅니다.</p>
<p>02:49 감사 예외 22건 · 국채 원천 5 · 후속 단계 15 · 본부 수신 미확인 1 · 검토 대기 1. 과거 예외를 현재 장애와 구분해 검토해야 합니다.</p></details></section>"""

def quoted_pair():
    from link_transport import market_prices
    from decimal import Decimal
    r=legacy.research_report()
    p=r.get("price_reference") or {}
    rows=p.get("rows",{})
    kr=rows.get("KRX_KOSPI",{})
    us=rows.get("MASSIVE_AAPL",{})
    daily={}
    if kr.get("state")=="PRIOR_KRX_CLOSE":
        daily["005930"]=(kr["day"],kr["close"])
    elif kr.get("target_quote"):
        daily["005930"]=(p["sessions"]["KRX"],kr["target_quote"]["close"])
    if us.get("state")=="OBSERVED_FEATURES":
        daily["AAPL"]=(us["last"],us["features"]["close"])
    response=market_prices(os.environ.get("OFFICE_BROKER_LINK_KEY",""))
    now=datetime.now(timezone.utc)
    output={}
    for symbol,exchange,currency in (("005930","KRX","KRW"),("AAPL","US","USD")):
        line="일봉 대기"
        if symbol in daily:
            day,value=daily[symbol]
            label="이전 거래일" if day!=p["sessions"][exchange] else "요청 거래일"
            amount=f"{value:,.0f}원" if currency=="KRW" else f"{value:,.4f} USD"
            line=amount+" · "+day+" · "+label
        tick="현재가 미수신"
        for row in response.get("rows",[]):
            if row.get("symbol")!=symbol or row.get("currency")!=currency:continue
            at=datetime.fromisoformat(row["timestamp"])
            age=(now-at).total_seconds()
            amount=Decimal(row["price"])
            if -1<=age<=604800 and 0<amount<=10**10:
                tick=f"{amount:,} {currency} · "+at.isoformat()+(" · 최근 체결" if age<=30 else " · 지연 또는 장외")
        output[symbol]=dict(daily=line,tick=tick)
    return dict(quotes=output,asof=now.isoformat(),status=response.get("status","UNAVAILABLE"),order_authorized=False)


def home(space,manual_db=None,fx_db=None,private_locked=False,duty_view=None,stage_pull=False):
    h=ui.home(space).replace('href="/?space=', 'href="/workspace?space=').replace('href="/view?path=', 'href="/workspace/detail?path=').replace('src="/ui.js"', 'src="/workspace.js"').replace('공개·합성 검토','인증 업무실')
    h=h.replace('<h1 class="title">',sop_clock.render(datetime.now(timezone.utc),duty_view)+'<h1 class="title">',1)
    if not stage_pull:
        quotes='<section id="qt-pair" style="overflow-wrap:anywhere"><h2>삼성전자와 Apple</h2><p class="muted" id="pair-status">시세 확인 중</p>'
        for code,label in (("005930","삼성전자 · 005930"),("AAPL","Apple · AAPL")):
            quotes+=f'<div class="item"><span><strong>{label}</strong><br><span id="tick-{code}">현재가 확인 중</span><br><small id="daily-{code}">일봉 대기</small></span></div>'
        quotes+='<p class="muted">15초마다 조회 · 미국 일봉은 수정주가 · 주문 비활성</p></section>'
        h=h.replace('<h1 class="title">',quotes+'<h1 class="title">',1)
    # Keep provenance adjacent to the relevant data; only relocate generic settings.
    if space=="field":
        v="미확보"
        if fx_db:
            try:
                fx=official_archive.read(fx_db,"FED_H10","KRW_USD");v=fx["latest_value"]+" · "+fx["latest_observation"]+" (주간 공개 참고값)"
            except Exception:v="자료 검증 실패"
        h=h.replace("<h2>거시경제</h2>","<h2>거시경제</h2><p>원/달러 "+ui.E(v)+"</p>")
        h=h.replace('<p class="muted">실시간 가격 및 위험 모델 미연결</p>', '<p class="muted">실시간 가격 및 위험 모델 미연결</p>'+detail("/market","시장 상황실 · 전체 지표"))
    if stage_pull and space=="office":
        import performance_view as perf
        from decimal import Decimal
        marks=perf.fixture()
        for m in marks:
            for k in ("nav_before_flow","external_flow","nav_after_flow"):m[k]=str(Decimal(m[k])*5)
        v=perf.evaluate(marks,currency="KRW",scope="FULL_NAV",flow_coverage_confirmed=True)
        start=h.index("<h2>자산 현황</h2>");end=h.index("</section>",start)
        content='<h2>자산 현황 · 합성 전용</h2><p class="notice">기초 5,000,000원 · 기존 합성 표본을 5배 환산 · 실제 계좌 아님</p><div class="metric">'+ui.E(ui.amount(v["closing_nav"]))+'</div><p>투자 손익 '+ui.E(ui.amount(v["investment_pnl"]))+'</p>'+ui.asset_chart(v)+'<p>TWR '+ui.E(ui.pct(v["twr_fraction"]))+' · 표본 MDD '+ui.E(ui.pct(v["sampled_max_drawdown_fraction"]))+'</p>'+detail("/performance","기존 별도 합성 성과 표본")
        h=h[:start]+content+h[end:]
    if space=="office" and not stage_pull:
        # Do not lead with synthetic NAV in authenticated office.
        start=h.index('<h2>자산 현황</h2>')+len('<h2>자산 현황</h2>')
        end=h.index('</section>',start)
        content='<p class="muted">개인 저장소 미설정 · 실제 자산 미확인</p>'
        if private_locked:content='<p class="notice">개인 암호화 저장소 잠김 또는 미검증 · 공개 업무 이용 가능</p>'
        if manual_db and not private_locked:
            try:
                _,s=manual_office.read_current(manual_db)
                content='<p class="muted">수동 스냅샷 미입력</p>' if s is None else '<p class="muted">소유자 수동 입력 · '+ui.E(s["as_of"])+'</p><div class="metric">'+ui.E(s["nav_krw"] if s["nav_krw"] is not None else "미확정")+' KRW</div>'
            except Exception:content='<p class="notice">개인 저장소 접근 또는 검증 실패</p>'
        content+='<p id="qt-actual-scope" class="muted">실제 계좌 기반 연구 상태 조회 중 · 자산 금액은 미연결</p>'
        content+='<a class="item" href="/assets/manual">수동 포트폴리오 ›</a><a class="item" href="/assets/manual/transactions">거래 원장 ›</a><a class="item" href="/assets/manual/performance">성과 대조 ›</a>'+detail("/performance","성과 실험","합성 검증")
        h=h[:start]+content+h[end:]
        h=h.replace('<h2>기관 운영</h2>','<h2>기관 운영</h2>'+detail("/","투자 업무 대장")+'<a class="item" href="/assets/manual"><span>수동 포트폴리오</span><span>›</span></a>')
    if space=="office" and not stage_pull:
        h=h.replace('<h1 class="title">',anatomy()+'<h1 class="title">',1)
        rows="".join('<div class="row"><span>'+r+'</span><strong id="qt-role-'+r+'">미확인</strong></div>' for r in sop_status.ROLES)
        h=h.replace("</main>",ui.section("실제 기관 연구 원장",'<p id="qt-actual-report" class="muted">서버 기록 확인 중</p>'+rows)+"</main>",1)
    if stage_pull and space=="field":
        h=h.replace("<h2>경제 일정</h2>","<h2>경제 일정 (기존 참고 스냅샷)</h2><p class=\"notice\">실제 갱신 상태는 아래 공개 업무 원장 참조</p>")
    if duty_view is not None and space=="lab":
        rows=duty_view.get("research")
        content='<p class="notice">실제 연구 원장 미연결 · 운영 승격 미승인</p>' if rows is None else '<p class="muted">합성 연구 원장 · '+ui.E(duty_view["freshness_state"])+'</p>'
        if stage_pull and duty_view.get("research_status"):
            rs=duty_view["research_status"];content+='<p class="notice">공개 연구 PR 상태 · '+ui.E(rs["state"])+' · 전략 실증률 또는 승격 아님</p>'
            for x in rs["prs"]:content+='<div class="row"><span>PR #'+ui.E(x["number"])+'<small>'+ui.E(x["updated_at"])+'</small></span><strong>'+ui.E(x["state"])+'</strong></div>'
        if rows is not None:
            for x in rows:
                content+='<div class="row"><span>'+ui.E(x["id"])+'<small>'+ui.E(x["deadline"])+'</small></span><strong>'+ui.E(x["state"])+'</strong></div><p>실험 '+ui.E(str(x["trials"]))+' · 파생 '+ui.E(x["derivative_count"])+' · 승격 미승인</p>'
        h=h.replace("</main>",ui.section("연구 업무 원장",content)+"</main>")
    if duty_view is not None and space in ("field","office"):
        h=h.replace("</main>",ui.section("공개 업무 원장",render_duty(duty_view,space))+"</main>")
    h=h.replace('</main>', '<section class="block"><details><summary>설정</summary><p class="notice">인증 세션 30분 · 주문 비활성 · 실계좌 금액 미연결</p><p><a href="/legacy">기존 업무실 보기</a></p><form method="post" action="/logout"><button>잠금 / 로그아웃</button></form></details></section></main>')
    return h

def fragment(path):
    if path in ops.PATHS:return ops.fragment(path)
    if path in PROTECTED:
        page=legacy.page(path).decode()
        title=re.search(r'<h1 class="title">(.*?)</h1>',page)
        start='<div class="rule"></div>';end='<p class="notice">개인 인증 검증용 화면.'
        if not title or page.count(start)!=1 or page.count(end)!=1:
            raise RuntimeError("UPSTREAM_MARKUP_CHANGED")
        return title.group(1),page.split(start,1)[1].split(end,1)[0]
    return ui.fragment(path)

JS=r"""
const d=document.getElementById('sheet'),body=document.getElementById('sheet-body'),title=document.getElementById('sheet-title');let opener=null,scroll=0,serial=0;
const known=new Set(['/', '/assets','/cases','/risk','/market','/market/bls','/market/macro/D','/market/macro/M','/market/rates','/market/sources','/inbox','/inbox/live','/reports','/reports/fundamental/live/005930','/reports/fundamental/005930','/records','/lab','/strategies','/performance']);
function safePath(p){return known.has(p)||/^\/(?:lab\/[DWMY]|(?:assets|cases|risk|reports|market)\/demo\/[a-z0-9_-]+)$/.test(p)}
function link(p){return '/workspace/detail?path='+encodeURIComponent(p)}
async function show(path,a){const current=++serial;if(!d.open){opener=a;scroll=window.scrollY;document.body.classList.add('modal');d.showModal();d.querySelector('.close').focus()}title.textContent='상세';body.textContent='불러오는 중';
try{const r=await fetch(link(path),{cache:'no-store',credentials:'same-origin'});if(current!==serial||!d.open)return;if(r.status===401){title.textContent='세션 만료';body.textContent='다시 로그인하세요.';const a=document.createElement('a');a.href='/login';a.textContent='로그인';body.append(a);return}if(!r.ok)throw Error();const v=await r.json();if(current!==serial||!d.open)return;
title.textContent=v.title;const parsed=new DOMParser().parseFromString(v.html,'text/html');parsed.querySelectorAll('script,style,form,iframe,object,embed,link,meta,base,input,button,foreignObject').forEach(n=>n.remove());
for(const el of parsed.body.querySelectorAll('*')){for(const at of [...el.attributes])if(/^on/i.test(at.name)||['src','srcset','action','formaction','xlink:href'].includes(at.name.toLowerCase()))el.removeAttribute(at.name);if(el.tagName==='A'){const raw=el.getAttribute('href')||'';if(raw.startsWith('/workspace/detail?path=')){}else if(raw.startsWith('/view?path='))el.href=link(new URL(raw,location.origin).searchParams.get('path'));else if(safePath(raw))el.href=link(raw);else if(raw.startsWith('/')&&!raw.startsWith('//')&&!raw.includes('\\')){}else if(!raw.startsWith('https://'))el.removeAttribute('href');el.rel='noreferrer'}}
body.replaceChildren(...parsed.body.childNodes);d.scrollTop=0;}catch{if(current===serial&&d.open)body.textContent='상세 정보를 불러올 수 없습니다.'}}
document.addEventListener('click',e=>{const a=e.target.closest('a');if(!a)return;const u=new URL(a.href,location.href);if(u.origin===location.origin&&u.pathname==='/workspace/detail'){e.preventDefault();show(u.searchParams.get('path'),a)}});
d.querySelector('.close').onclick=()=>d.close();d.addEventListener('click',e=>{if(e.target===d)d.close()});d.addEventListener('close',()=>{serial++;document.body.classList.remove('modal');body.replaceChildren();opener?.focus({preventScroll:true});window.scrollTo(0,scroll)});

function filterRoles(value){
 const a=document.querySelector('#qt-anatomy');if(!a)return;
 a.querySelectorAll('[data-filter]').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.filter===value)));
 a.querySelectorAll('[data-role]').forEach(x=>x.hidden=value!=='ALL'&&x.dataset.level!==value);
 a.querySelectorAll('.anGroup').forEach(x=>x.hidden=!x.querySelector('[data-role]:not([hidden])'));
 a.querySelector('#an-empty').hidden=!!a.querySelector('[data-role]:not([hidden])');
}
document.querySelectorAll('#qt-anatomy [data-filter]').forEach(x=>x.addEventListener('click',()=>filterRoles(x.dataset.filter)));
function showRoles(p){
 const a=document.querySelector('#qt-anatomy');if(!a)return;
 const cards=a.querySelectorAll('[data-role]'), report=p&&p.report_at;
 const date=report?new Date(report*1000).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'}):'';
 const old=report&&Date.now()/1000-report>86400;
 let ok=0,hold=0;
 for(const card of cards){
  const code=card.dataset.role;
  const state=report?p.roles[code]:'UNAVAILABLE';
  const tag=a.querySelector('#an-'+code);
  card.dataset.level=tag.dataset.state=state;
  if(state==='PARTIAL_REFERENCE')ok++;if(state==='BLOCKED')hold++;
  tag.textContent=(old?'이전 · ':'')+({PARTIAL_REFERENCE:'참고 분석',BLOCKED:'차단',UNAVAILABLE:'미확인'}[state]||'미확인');
  a.querySelector('#trace-'+code).textContent=(report?'보고서 '+date+' KST':'보고서 미수신')+' · 현재 작업 ID 미전송';
 }
 a.querySelector('#an-count').textContent='참고 분석 '+ok+'　차단 '+hold+'　미확인 '+(cards.length-ok-hold);
 a.querySelector('#an-ok').style.width=100*ok/cards.length+'%';
 a.querySelector('#an-hold').style.width=100*hold/cards.length+'%';
 a.querySelector('#an-time').textContent=report?date+' KST · 누적 '+p.attempt_count+'회 · 자료 '+p.reference_cells+'/'+p.required_cells+(old?' · 24시간 경과':''):'최근 서명 보고서 미확인 · 정지 여부 불명';
 a.querySelector('#an-portfolio').textContent=(report?'계좌 기반 분석 '+p.issuer_count+'개사':'계좌 요약 미수신')+' · 보유 금액 미전송';
 filterRoles(a.querySelector('[aria-pressed=true]')?.dataset.filter||'ALL');
}
const sopClock=document.getElementById('qt-sop-clock');
if(sopClock){
let sopBusy=false;
let qtQuoteBusy=false;
async function checkPair(){
 const panel=document.getElementById('qt-pair');
 if(!panel||document.hidden||qtQuoteBusy)return;
 qtQuoteBusy=true;
 try{
  const r=await fetch('/workspace/quotes',{cache:'no-store',credentials:'same-origin'});
  if(!r.ok)throw Error();
  const v=await r.json();
  for(const k of ["005930","AAPL"]){
   const item=v.quotes[k];
   document.getElementById("daily-"+k).textContent=item.daily;
   document.getElementById("tick-"+k).textContent=item.tick;
  }
  const note=document.getElementById('an-quote');
  if(note)note.textContent=(v.status==='OBSERVED'?'현재가 응답 수신':v.status.startsWith('PROXY_TLS')?'토스 프록시 TLS 연결 실패 · 일봉만 사용':'현재가 미확인 · '+v.status)+' · 주문 차단';
  document.getElementById("pair-status").textContent='조회 '+new Date(v.asof).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})+' KST · '+v.status;
 }catch{
  document.getElementById("pair-status").textContent="조회 실패 · 이전 일봉 표시";
  for(const k of ["005930","AAPL"])document.getElementById("tick-"+k).textContent="현재가 확인 불가";
 }finally{qtQuoteBusy=false}
}
checkPair();setInterval(checkPair,15000);document.addEventListener("visibilitychange",checkPair);
async function refreshSopClock(){
 if(document.hidden||sopBusy)return;
 sopBusy=true;
 try{
 const r=await fetch('/workspace/sop-clock',{cache:'no-store',credentials:'same-origin'});
 if(r.status===401){document.getElementById('qt-sop-status').textContent='세션 만료 · 다시 로그인';return}
 if(!r.ok)throw Error();
 const v=await r.json();
 document.getElementById('qt-sop-at').textContent=v.as_of;
 document.getElementById('qt-sop-current').textContent=v.current;
 document.getElementById('qt-sop-next').textContent=v.next;
 document.getElementById('qt-sop-status').textContent=v.execution_text;
 const scope=document.getElementById('qt-actual-scope'), report=document.getElementById('qt-actual-report');
 const p=v.local_status;showRoles(p);
 if(scope)scope.textContent=p?'실제 보유종목 '+p.issuer_count+'개 · 참고 '+p.reference_cells+'/'+p.required_cells+'개 항목 · 금액 미연결':'실제 연구 상태 미확인';
 if(report)report.textContent=p?'분석 기록 '+(p.report_at?new Date(p.report_at*1000).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'}):'없음')+' KST · 누적 참고 업무 시도 '+p.attempt_count+'건 · 정식 인수 0건':'실제 원장 미연결 또는 기록 지연';
 const labels={PARTIAL_REFERENCE:'참고 분석',BLOCKED:'차단',UNAVAILABLE:'미확인'};
 for(const r of ['HQ','CLI','STR','DATA','MACRO','FUND','TECH','CTR','PORT','RISK','IC','DEC','EXEC','PERF','AUD']){
 const el=document.getElementById('qt-role-'+r);if(el)el.textContent=p?(labels[p.roles[r]]||'미확인'):'미확인';
 }
 }catch{showRoles(null);document.getElementById('qt-sop-status').textContent='일과 갱신 실패 · 마지막 표시 참고'}
 finally{sopBusy=false}
}
refreshSopClock();
setInterval(refreshSopClock,60000);
document.addEventListener('visibilitychange',refreshSopClock);
}
"""
class Handler(legacy.Handler):
    def workspace_send(self,status,body,kind):
        raw=body.encode("utf-8")
        self.send_response(status)
        for k,v in (("Content-Type",kind),("Content-Length",str(len(raw))),("Cache-Control","no-store, private"),("Pragma","no-cache"),("Vary","Cookie"),("X-Content-Type-Options","nosniff"),("X-Frame-Options","DENY"),("Referrer-Policy","same-origin"),("Strict-Transport-Security","max-age=31536000"),("Content-Security-Policy","default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")):
            self.send_header(k,v)
        self.end_headers()
        if raw:self.wfile.write(raw)
    def do_POST(self):
        if self.server.stage_source and self.path not in ("/login","/logout"):return self.send(503,b"STAGE_A_ROUTE_DISABLED","text/plain")
        if self.path in (stage_a_transport.PATH,stage_a_transport.HEALTH_PATH):
            if not self.preflight():return
            if not self.server.stage_receiver:return self.send(503,b'{"state":"DISABLED"}',"application/json")
            try:
                if self.headers.get("Content-Type")!="application/json" or self.headers.get("Transfer-Encoding"):raise ValueError("CONTENT")
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=stage_a_transport.MAX:raise ValueError("SIZE")
                self.connection.settimeout(8);raw=self.rfile.read(size);obj=json.loads(raw)
                if len(raw)!=size or public_duty_projection.canonical(obj)!=raw:raise ValueError("BODY")
                now=int(__import__('time').time())
                receipt=self.server.stage_receiver.receive(obj,now) if self.path==stage_a_transport.PATH else stage_a_transport.health_response(self.server.stage_receiver,obj,now)
                return self.send(200,public_duty_projection.canonical(receipt),"application/json")
            except (ValueError,KeyError,TypeError,OSError,ArithmeticError,__import__('sqlite3').Error):return self.send(400,b'{"state":"REJECTED"}',"application/json")
        if self.path.startswith("/chart-lab/"):
            import chart_lab_frontend
            return chart_lab_frontend.handle(self,"POST")
        if self.path == "/assets/manual/transactions":
            return manual_journal_office.post(self)
        if self.path == "/assets/manual":
            return manual_office.post(self)
        return super().do_POST()
    def do_GET(self):
        from daily_pull import PATH as PULL_PATH, PATH_V2, canonical, envelope, mac, reply_message, MAX
        if self.path in (PULL_PATH,PATH_V2):
            version=2 if self.path==PATH_V2 else 1
            if self.server.stage_source:return self.send(503,b"STAGE_A_ROUTE_DISABLED","text/plain")
            if not self.preflight():
                print("QT_DAILY_PULL_REJECT PREFLIGHT",flush=True)
                return
            verifier=getattr(self.server,"daily_pull_verifier",None)
            def single(name):
                v=self.headers.get_all(name) or []
                return v[0] if len(v)==1 else ""
            stamp,nonce,sig=(single(k) for k in ("X-QT-Time","X-QT-Nonce","X-QT-Signature"))
            result=verifier.check(stamp,nonce,sig,version=version) if verifier is not None else "NOT_CONFIGURED"
            if result!="PASS":
                print("QT_DAILY_PULL_REJECT",result,flush=True)
                return self.send(403,b"Forbidden","text/plain")
            try:
                report=legacy.research_report()
                # Cold-start worker may have accepted the request but not yet
                # finished the bounded daily job. At most one follow-up GET.
                if not report.get("price_reference"):
                    import time
                    time.sleep(2)
                    refreshed=legacy.research_report()
                    if refreshed.get("price_reference") or refreshed.get("state")=="REPORT_READY":
                        report=refreshed
                from daily_pull import legacy_archive_report
                if version==1:report=legacy_archive_report(report)
                packet=envelope(report)
                # Preserve existing on-host client's top-level schema. The
                # nested assessment is derived only after authenticated intake.
                if version==2:
                    packet=dict(packet,schema="QT-DAILY-REFERENCE-TRANSFER-v2",price_partial_reference=None)
                elif packet["price_reference"]:
                    from reference_assessment import assessment
                    a=assessment(report)
                    packet["price_reference"]={**packet["price_reference"],
                        "assessment":a}
                raw=canonical(packet)
                if len(raw)>MAX:raise ValueError("SIZE")
                self.send_response(200)
                self.send_header("Content-Type","application/json")
                self.send_header("Cache-Control","no-store, private")
                self.send_header("X-QT-Response-Signature",mac(verifier.key,reply_message(stamp,nonce,raw,version=version)))
                self.send_header("Content-Length",str(len(raw)))
                self.end_headers();self.wfile.write(raw)
                print("QT_DAILY_PULL_SERVED",packet["status"],
                      "filing",bool(packet["fundamental"]),
                      "price_sources",sum(r["state"].startswith("OBSERVED_") for r in (packet["price_reference"] or {}).get("rows",{}).values()),
                      "macro_sources",sum(r["state"]=="OBSERVED" for r in (packet["price_reference"] or {}).get("macro",{}).values()),
                      "reference_cells",(packet["price_reference"] or {}).get("assessment",{}).get("reference_cells",0),flush=True)
                return
            except (ValueError,TypeError,KeyError):
                return self.send(503,b"Unavailable","text/plain")
        u=urlsplit(self.path)
        if self.server.stage_source and u.path not in ("/","/workspace","/workspace/detail","/workspace.js","/workspace/sop-clock","/login","/health"):
            return self.send(503,b"STAGE_A_ROUTE_DISABLED","text/plain")
        if u.path=="/chart-lab" or u.path.startswith("/chart-lab/"):
            import chart_lab_frontend
            return chart_lab_frontend.handle(self,"GET")
        if u.path == "/assets/manual/performance" and not u.query:
            return manual_accounting_office.get(self)
        if u.path == "/assets/manual/transactions" and not u.query:
            return manual_journal_office.get(self)
        if u.path == "/assets/manual" and not u.query:
            return manual_office.get(self)
        if u.path not in ("/","/workspace","/workspace/detail","/workspace.js","/workspace/sop-clock","/workspace/quotes","/legacy"):
            return super().do_GET()
        if not self.preflight():return
        if not self.auth.active(self.session()):
            if u.path in ("/workspace/detail","/workspace.js","/workspace/sop-clock","/workspace/quotes"):
                return self.send(401,b'{"error":"UNAUTHORIZED"}',"application/json")
            return self.send(303,location="/login")
        q=parse_qs(u.query)
        try:
            if u.path=="/legacy":return self.send(200,legacy.page("/"))
            if u.path=="/workspace.js":return self.workspace_send(200,JS,"application/javascript")
            if u.path=="/workspace/quotes":
                return self.workspace_send(200,json.dumps(quoted_pair(),ensure_ascii=False),"application/json")
            if u.path=="/workspace/sop-clock":
                now=datetime.now(timezone.utc)
                v=sop_clock.project(now)
                body={"as_of":v["as_of"],"current":sop_clock.line(v),"next":sop_clock.next_line(v),"actual_execution":v["actual_execution"],"execution_text":sop_clock.execution_line(self.server.duty_view(),now)}
                body["local_status"]=None
                if self.server.chart_lab and not self.server.stage_source:
                    try:
                        p=sop_status.fetch(self.server.chart_lab)
                        body["local_status"]=p
                        body["actual_execution"]="LOCAL_REFERENCE_RECEIPT"
                        body["execution_text"]=sop_status.summary(p)
                    except (ValueError,TypeError,KeyError,OSError):pass
                return self.workspace_send(200,json.dumps(body,ensure_ascii=False),"application/json")
            if u.path in ("/","/workspace"):
                space=q.get("space",["field"])[0]
                if space not in {"field","lab","office"}:raise ValueError()
                html=home(space,self.server.available_manual_db(),self.server.fx_db,self.server.private_locked(),self.server.duty_view(),bool(self.server.stage_source))
                if space=="lab" and self.server.chart_lab and not self.server.stage_source:
                    html=html.replace("</main>",'<section class="block"><a class="item" href="/chart-lab">공동 차트 연구실 · 합성 검증</a></section></main>',1)
                if space=="office" and not self.server.stage_source:
                    html=html.replace('<h2>기관 운영</h2>','<h2>기관 운영</h2>'+ops.render(),1)
                return self.workspace_send(200,html,"text/html; charset=utf-8")
            path=q.get("path",[""])[0]
            if path not in PATHS and not path.startswith(("date:","research:")):raise ValueError()
            if self.server.stage_source and path in PROTECTED:
                t,h="공개 업무 원장",render_duty(self.server.duty_view(),"field" if path.startswith("/market") else "office")
            else:t,h=fragment(path)
            return self.workspace_send(200,json.dumps({"title":t,"html":h},ensure_ascii=False),"application/json")
        except (ValueError,KeyError):self.send(404,b"Not found","text/plain")
        except Exception:self.send(503,b"Preview unavailable","text/plain")

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,auth,manual_db=None,fx_db=None,*,private_gate=None,require_encrypted=False,projection_file=None,projection_uid=None,stage_receiver=None,stage_source=None):
        super().__init__(address,Handler);self.auth=auth;self.manual_db=manual_db;self.fx_db=fx_db
        self.private_gate=private_gate;self.require_encrypted=require_encrypted
        self.projection_file=projection_file;self.projection_uid=projection_uid;self.stage_receiver=stage_receiver
        self.stage_source=stage_source
        self.chart_lab=None
        if stage_source and (stage_receiver or manual_db or fx_db or projection_file):raise ValueError("STAGE_A_SOURCE_SCOPE")
        if stage_receiver and manual_db:raise ValueError('STAGE_A_PRIVATE_DATA_PROHIBITED')
    def duty_view(self):
        if self.stage_source:
            try:return self.stage_source.view(int(__import__("time").time()))
            except (ValueError,OSError,KeyError,TypeError,ArithmeticError,__import__("sqlite3").Error):return {}
        if self.stage_receiver:
            try:return self.stage_receiver.view(int(__import__('time').time()))
            except (ValueError,OSError,KeyError,TypeError,ArithmeticError,__import__('sqlite3').Error):return {}
        if not self.projection_file:return None
        try:return public_duty_projection.read(self.projection_file,self.projection_uid)
        except (ValueError,OSError,KeyError,TypeError,ArithmeticError):return {}
    def available_manual_db(self):
        if not self.manual_db:return None
        if not self.require_encrypted:return self.manual_db # in-process synthetic fixture only
        if self.private_gate and self.private_gate.check(self.manual_db)["private_access"]:return self.manual_db
        return None
    def private_locked(self):return bool(self.manual_db and not self.available_manual_db())
if __name__=="__main__":
    auth=legacy.Auth(os.environ.get("OFFICE_ACCESS_TOKEN",""),os.environ.get("OFFICE_ORIGIN",""))
    print(json.dumps({"mode":"AUTH_PILOT_UI","configuration":"READY" if auth.ready else "LOCKED","configuration_reason":auth.configuration_reason,"private_data":"DISCONNECTED"}),flush=True)
    pull_enabled=os.environ.get("QT_STAGE_A_PULL_ENABLED")=="1"
    if pull_enabled and (not auth.ready or os.environ.get("QT_MANUAL_PORTFOLIO_ENABLED")!="0" or any(os.environ.get(k) for k in ("OFFICE_BROKER_LINK_KEY","QT_MANUAL_PORTFOLIO_DB","QT_PRIVATE_STORAGE_ACCEPTED","QT_STAGE_A_RECEIVER_ENABLED","QT_TREASURY_ARCHIVE_DIR","QT_BLS_REFERENCE_DB","QT_FX_REFERENCE_DB","QT_PUBLIC_OFFICE_PROJECTION_FILE"))):raise ValueError("STAGE_A_CONFIGURATION")
    if auth.ready and not pull_enabled:
        result=legacy.check_link(os.environ.get("OFFICE_BROKER_LINK_KEY",""))
        print(json.dumps({"internal_link":result["state"],"real_data":False}),flush=True)
        research=legacy.research_report()
        from reference_assessment import assessment
        assessed=assessment(research)
        print(json.dumps({"event":"QT_REFERENCE_ASSESSMENT",
             "slot_types":assessed["slot_types"],"required_cells":assessed["required_cells"],
             "reference_cells":assessed["reference_cells"],"verified_daily_cells":0,
             "issuer_facts":sum(not k.startswith("MARKET:") for k in assessed["facts"]),"market_facts":sum(k.startswith("MARKET:") for k in assessed["facts"]),"decision_authorized":False}),flush=True)
        print(json.dumps({"research_link":research["state"],
             "price_reference_link":"SIGNED_VALIDATED" if "price_reference" in research else "NOT_AVAILABLE",
             "price_sources":sum(r["state"].startswith("OBSERVED_") for r in research.get("price_reference",{}).get("rows",{}).values()),
             "order_authorized":False}),flush=True)
    archive_dir=os.environ.get("QT_TREASURY_ARCHIVE_DIR")
    if archive_dir:legacy.TREASURY_CACHE=treasury_archive.ArchiveCache(archive_dir)
    manual_db=os.environ.get("QT_MANUAL_PORTFOLIO_DB") if os.environ.get("QT_MANUAL_PORTFOLIO_ENABLED")=="1" else None
    bls_db=os.environ.get("QT_BLS_REFERENCE_DB")
    # Never create the private directory or fall back to root disk when locked.
    private_gate=storage_layout.runtime_gate(os.environ,manual_db)
    available=manual_db if private_gate and private_gate.check(manual_db)["private_access"] else None
    if available or bls_db or archive_dir:
        storage_layout.validate(available,bls_db,archive_dir)
    if bls_db:legacy.BLS_DATA_CACHE=bls_archive.Cache(bls_db)
    fx_db=os.environ.get("QT_FX_REFERENCE_DB")
    if fx_db:storage_layout.validate(available,fx_db,None)
    projection=os.environ.get("QT_PUBLIC_OFFICE_PROJECTION_FILE")
    try:uid=int(os.environ.get("QT_PUBLIC_OFFICE_PROJECTION_UID","-1"))
    except ValueError:uid=-1
    receiver=None
    if os.environ.get("QT_STAGE_A_RECEIVER_ENABLED")=="1":
        if manual_db or not auth.ready:raise ValueError("STAGE_A_CONFIGURATION")
        receiver=stage_a_transport.Receiver(os.environ["QT_STAGE_A_RECEIPT_DB"],stage_a_transport.read_key(os.environ["QT_STAGE_A_REQUEST_KEY_FILE"]),stage_a_transport.read_key(os.environ["QT_STAGE_A_RECEIPT_KEY_FILE"]),os.environ["QT_STAGE_A_ENV"])
    source=None
    if pull_enabled:
        from functools import partial
        call=partial(stage_a_pull.https_call,client_cert=os.environ["QT_STAGE_A_CLIENT_CERT"],client_key=os.environ["QT_STAGE_A_CLIENT_KEY"])
        source=stage_a_pull.Client(os.environ["QT_STAGE_A_SOURCE_URL"],os.environ["QT_STAGE_A_SOURCE_CA"],os.environ["QT_STAGE_A_PULL_REQUEST_KEY"].encode("ascii"),os.environ["QT_STAGE_A_PULL_RECEIPT_KEY"].encode("ascii"),os.environ["QT_STAGE_A_ENV"],call=call)
    service=Server((os.environ.get("QT_OFFICE_BIND","0.0.0.0"),int(os.environ.get("PORT","8080"))),auth,manual_db,fx_db,private_gate=private_gate,require_encrypted=True,projection_file=projection,projection_uid=uid,stage_receiver=receiver,stage_source=source)
    if auth.ready and not pull_enabled and os.environ.get("QT_DAILY_PULL_KEY"):
        from daily_pull import Verifier
        try:
            service.daily_pull_verifier=Verifier(os.environ["QT_DAILY_PULL_KEY"])
            print("QT_DAILY_PULL_CONFIGURED",flush=True)
        except ValueError:print("QT_DAILY_PULL_LOCKED",flush=True)
    if not pull_enabled and os.environ.get("QT_CHART_LAB_REMOTE_ENABLED")=="1":
        try:
            import chart_lab_frontend
            if not auth.ready:raise ValueError("OFFICE_AUTH_LOCKED")
            service.chart_lab=chart_lab_frontend.configure(os.environ["QT_CHART_LAB_REMOTE_CONFIG"])
            print("CHART_LAB_REMOTE_CONFIGURED",flush=True)
        except Exception:
            print("CHART_LAB_REMOTE_LOCKED",flush=True)
    service.serve_forever()
