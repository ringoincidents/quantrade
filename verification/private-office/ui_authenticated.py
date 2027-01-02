"""Same-origin, authenticated three-space UI over the existing verification office.
No new data acquisition, authorization, trading or storage capabilities.
"""
import os,json,re,sqlite3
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

OWNER_CSS = """
:root{--ink:#171717;--hair:#d9d9d7;--fog:#f4f4f2}
body{color:var(--ink);background:#d7d7d5;word-break:keep-all;overflow-wrap:anywhere}
.shell{max-width:1040px}.paper{padding:26px clamp(18px,4vw,52px) 36px}
.rail{width:62px;padding-top:52px;top:0}.rail a{font-weight:550;border:0!important;color:#444;padding:17px 0}
.rail a[aria-current=page]{box-shadow:inset 3px 0 #161616;color:#000}
.mast{align-items:center;letter-spacing:.02em}.mast span:first-child{letter-spacing:.16em;font-weight:750;color:#141414}
.title{font-size:29px;font-weight:650;margin:14px 0;letter-spacing:-.05em}
.qt-summary{padding:14px 0;border-top:2px solid var(--ink);border-bottom:1px solid var(--ink)}
.qt-head,.qt-totals{display:flex;align-items:center;justify-content:space-between;gap:6px}
.qt-head h2{font-size:14px;margin:0}.qt-head span{font-size:12px;font-weight:600}
.qt-head span:before{content:'';display:inline-block;width:7px;height:7px;border:1px solid;border-radius:50%;margin-right:5px}
.qt-head [data-verified="true"]:before{background:#161616}
.qt-totals{margin:15px 0 11px}.qt-totals>div{flex:1;padding-left:14px;border-left:1px solid var(--hair)}
.qt-totals>div:first-child{padding-left:0;border:none}.qt-totals b{font-size:25px;font-weight:550;line-height:1.15}
.qt-totals small,.qt-time,.qt-caption{font-size:12px;color:#555}
.qt-time{margin:2px 0}.qt-caption{margin:14px 0 6px}
.qt-work{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:0 0 16px}
.qt-work>a{display:flex;align-items:center;justify-content:space-between;gap:6px;min-height:65px;text-decoration:none;
 padding:13px 15px;border:1px solid #bcbcb9;background:var(--fog);font-size:15px;font-weight:600;letter-spacing:-.025em}
.qt-work>a:first-child{background:#191919;color:white;border-color:#191919}.qt-work small{font-weight:400;margin-top:3px}
.qt-work>a:first-child small{color:#ddd}.qt-work>a:hover,.qt-fold>summary:hover{box-shadow:inset 0 0 0 1px var(--ink)}
.qt-work>a:after{content:'';border:solid currentColor;border-width:1px 1px 0 0;width:6px;height:6px;transform:rotate(45deg);flex:none}
.qt-fold{border-top:1px solid var(--hair)}.qt-fold:last-child{border-bottom:1px solid var(--hair)}
.qt-fold>summary{display:flex;align-items:center;justify-content:space-between;list-style:none;cursor:pointer;
 min-height:48px;padding:11px 3px;font-weight:550}.qt-fold>summary::-webkit-details-marker{display:none}
.qt-fold>summary:after{content:"+";font-size:18px;line-height:1;font-weight:400}
.qt-fold[open]>summary:after{content:"−"}.qt-fold[open]>summary{border-bottom:1px solid var(--hair)}
.qt-fold>summary:focus-visible{outline:2px solid #111;outline-offset:2px}.qt-fold>div{padding:6px 3px 16px}
.qt-fold .item:last-child{border-bottom:0}.qt-fold button{min-height:44px;padding:8px 14px}
.qt-fold .row b{font-weight:500}.qt-fold .row small{display:inline;margin-left:5px}
.qt-org{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 30px}
.qt-org h3{font-size:12px;color:#666;margin-bottom:0}.qt-org a{text-decoration:none;font-size:13px}
.qt-org strong{font-size:12px}.qt-time time{white-space:nowrap}
.sheethead{position:sticky;top:-22px;background:white;z-index:2;padding-top:12px}.sheethead h2{min-width:0}
.sheetbody table{table-layout:fixed;word-break:normal}.sheetbody .row{flex-wrap:wrap}.close{width:44px;height:44px}
@media(min-width:800px){.qt-work{grid-template-columns:repeat(auto-fit,minmax(160px,1fr))}.qt-work>a{min-height:80px}
 .qt-summary{display:grid;grid-template-columns:1fr 1fr;gap:4px 32px;align-items:center}.qt-totals{grid-area:1/2/4/3;margin:0}
 .qt-head{justify-content:flex-start;gap:18px}.qt-time{grid-column:1}.qt-fold>summary{min-height:51px}}
@media(max-width:540px){.rail{width:44px;padding-top:41px}.paper{padding:16px 14px 28px}.title{font-size:25px;margin:11px 0}
 .qt-work>a{padding:11px;font-size:14px}.qt-work small{font-size:11px}.qt-org{grid-template-columns:1fr}
 .qt-totals>div{padding-left:10px}.qt-totals small{font-size:11px}.qt-head h2{font-size:13px}
 dialog{padding:14px}.sheethead{top:-14px}.sheethead h2{font-size:18px}.sheetbody{word-break:normal}}
@media(max-width:360px){.qt-work>a{padding:10px 8px;font-size:13px}.qt-work>a:after{display:none}
 .qt-totals>div{padding-left:6px}.qt-head{flex-wrap:wrap}.qt-work small{letter-spacing:-.045em}}
.qt-edges{margin:16px 0;overflow-wrap:anywhere}
.qt-edges ol{list-style:none;margin:8px 0;padding:0}
.qt-edges li{padding:10px 0;border-top:1px solid #d7e2df}
.qt-edges strong{display:block;font-size:14px;color:#174943}
.qt-edges a{display:inline-block;padding:8px 2px;text-decoration:underline;text-underline-offset:3px}
.qt-edges code{display:block;font-size:12px;line-height:1.7;color:#405b59}
.qt-tree{--line:#a8bbb9;--deep:#143f40;container-type:inline-size;color:#193435;padding:12px 0}
.qt-tree *{box-sizing:border-box;min-width:0}
.qt-chief{margin:auto;width:47%;max-width:220px;background:var(--deep);color:white;text-align:center;padding:10px;border-radius:6px;font-size:17px;font-weight:650}
.qt-tree small,.qt-tree span{display:block;font-size:11px;line-height:1.45;font-weight:400}
.qt-tree span{color:#406562}.qt-chief small{color:#c1e7df}
.qt-leads,.qt-branches{display:grid;position:relative;grid-template-columns:repeat(3,minmax(0,1fr));padding-top:30px}
.qt-branches{grid-template-columns:repeat(4,minmax(0,1fr))}
.qt-leads:before,.qt-branches:before{content:"";position:absolute;top:0;left:50%;height:15px;border-left:1px solid var(--line)}
.qt-leads:after,.qt-branches:after{content:"";position:absolute;top:15px;left:16.6667%;right:16.6667%;border-top:1px solid var(--line)}
.qt-branches:after{left:12.5%;right:12.5%}
.qt-leads>.qt-unit:before,.qt-branches>section:before{content:"";position:absolute;height:15px;top:-15px;left:50%;border-left:1px solid var(--line)}
.qt-unit,.qt-branches>section{position:relative;margin:0 4px}
.qt-tree .qt-unit{display:block;text-decoration:none;background:#fff;color:#183736;border:1px solid #c2ceca;border-radius:5px;padding:9px;overflow-wrap:anywhere}
.qt-tree .qt-unit:hover,.qt-tree .qt-unit:focus-visible{border-color:#00796c;background:#f2fbf8}
.qt-unit b{font-size:13px}.qt-unit em{font:10px monospace;color:#527372;margin-left:5px}
.qt-unit small[data-qt-live-role]{margin-top:5px;font-weight:600}
.qt-leads .qt-unit{text-align:center;padding:9px 3px}
.qt-leads [data-office=HQ]{background:#e0f4ed;border-color:#538c80}
.qt-branches>section{padding:0;border:0}
.qt-branches h3{margin:0;background:#234f50;padding:8px 2px;text-align:center;border-radius:4px;color:white;font-size:13px}
.qt-branches .qt-unit{margin:7px 0 0 10px}
.qt-branches .qt-unit:before{content:"";position:absolute;left:-8px;top:50%;width:8px;border-top:1px solid var(--line)}
.qt-branches>section:after{content:"";position:absolute;left:3px;top:35px;bottom:0;border-left:1px solid var(--line)}
[data-qt-history] ol{padding:0;list-style:none}
[data-qt-history] li{padding:10px 0;border-top:1px solid #d7e1df;font-size:13px}
[data-qt-history] dl{margin:10px 0 0;padding:10px;background:#f1f6f5;border-radius:6px;display:grid;grid-template-columns:62px 1fr;gap:6px;font-size:12px}
[data-qt-history] dt{color:#486561}[data-qt-history] dd{margin:0}
@container(max-width:620px){
 .qt-branches{grid-template-columns:repeat(2,minmax(0,1fr));row-gap:22px}
 .qt-branches:after{left:25%;right:25%}
 .qt-branches>section:nth-child(n+3):before{top:-12px;height:12px;width:54%;border-top:1px solid var(--line)}
 .qt-branches>section:nth-child(4):before{left:auto;right:50%;border-left:0;border-right:1px solid var(--line)}
 .qt-branches{background:linear-gradient(var(--line),var(--line)) center 15px/1px calc(100% - 40px) no-repeat}
 .qt-leads em{display:block;margin:2px 0}.qt-tree .qt-unit{margin-left:3px;margin-right:3px}
 .qt-branches .qt-unit{margin-left:10px;padding:7px 5px}.qt-unit b{font-size:12px}
}
"""


def group(label, body):
    return '<details class="qt-fold"><summary>'+ui.E(label)+'</summary><div>'+body+'</div></details>'


def action(path, label, hint):
    href = path if path in ("/assets/manual", "/chart-lab") else "/workspace/detail?path="+quote(path,safe="")
    return '<a href="'+href+'"><span>'+ui.E(label)+'<small>'+ui.E(hint)+'</small></span></a>'


def overview():
    return """<section class="qt-summary" aria-label="실제 기관 연구 원장">
<div class="qt-head"><h2>기관 원장 · 15개 부서</h2><span id="qt-connected" role="status">조회 중</span></div>
<div class="qt-totals">
<div><small>참고 분석</small><b id="qt-partial">—</b></div>
<div><small>차단</small><b id="qt-blocked">—</b></div>
<div><small>미확인</small><b id="qt-unknown">15</b></div></div>
<p class="qt-time" id="qt-generation">서명된 원장 수신 대기</p>
<p class="qt-time" id="qt-actual-report">보고서 시각 미확인</p></section>"""


def organization():
    return ops.hierarchy(primary=True)


def asset_summary(manual_db, private_locked):
    if private_locked:
        return "개인 암호화 저장소 잠김 또는 미검증"
    if not manual_db:
        return "개인 저장소 미설정 · 실제 자산 미확인"
    try:
        _, snapshot = manual_office.read_current(manual_db)
        if snapshot is None:
            return "수동 스냅샷 미입력"
        nav = snapshot["nav_krw"]
        return "수동 입력 · "+str(snapshot["as_of"])+" · "+("미확정" if nav is None else str(nav)+" KRW")
    except (ValueError, OSError, TypeError, KeyError, ArithmeticError, sqlite3.Error):
        return "개인 저장소 접근 또는 검증 실패"


def owner_content(space, manual_db, private_locked, duty_view, chart, entry, fx):
    sections = []
    if space=="field":
        tasks = (action("/market","시장 상황실","지표와 거래 일정")+
                 action("/market/sources","데이터 출처","수집 상태 확인")+
                 action("/market/rates","미 국채 금리","만기별 수익률")+
                 action("/market/bls","미국 물가·고용","발표 자료"))
        market = ui.market_room.snapshot()
        note = "시장 국면 미판정 · 실시간 가격 및 위험 모델 미연결"
        macro = "".join('<div class="row"><span>'+ui.E(x["label"])+'<small>'+ui.E(x["period"])+' · '+
                         ui.E(x["release_date"])+' 발표</small></span><strong>'+ui.E(x["value"])+'</strong></div>'
                         for x in market["macro"])
        sections.append(group("경제 일정 · "+market["calendar"]["month"], ui.calendar_html(market)))
        sections.append(group("거시경제",'<p>원/달러 '+ui.E(fx)+'</p>'+macro+
                              detail("/market/macro/D","일별 거시 지표")+detail("/market/macro/M","월별 거시 지표")))
        sections.append(group("합성 검증 · 시장과 운용",detail("/market/demo/baseline","시장 국면 실험")+
                              detail("/reports/demo/baseline","안전마진 감시")+detail("/cases/demo/baseline","기업 가치·운용 기준")+
                              detail("/risk/demo/baseline","포트폴리오 위험")))
    elif space=="lab":
        tasks = (action("/reports/fundamental/live/005930","자동 연구 보고서","연결 상태 확인")+
                 action("/reports/fundamental/005930","삼성전자 공시","2025년 · 검토 대기"))
        if chart:
            tasks += action("/chart-lab","공동 차트 연구실","합성 검증")
        tasks += action("/lab","기술적 분석 실험","합성 차트")
        note = "연구 전용 · 주문 비활성" if chart else "공동 차트 미연결 · 합성 실험만 가능"
        sections.append(group("연구 계획",ui.projects()))
        sections.append(group("합성 실험",detail("/strategies","전략 비교 실험","실제 백테스트 아님")))
    else:
        tasks = (action(ops.PATH,"기관 상황판","조직과 업무 상태")+
                 action("/reports","종가 검토 보고서" if entry else "투자 보고서","기준 가격과 사유" if entry else "자료와 검토 결과")+
                 action("/inbox","검토함","안건과 업무 지시")+
                 action("/assets/manual","수동 포트폴리오","자산 입력과 조회"))
        note = asset_summary(manual_db,private_locked)
        sections.append(group("조직도 · 부서별 상태",organization()))
        sections.append(group("실제 업무 활동 기록",
            '<p id="qt-actual-scope">실제 연구 상태 미확인</p><p id="qt-execution-state">실행 기록 미확인</p>'
            '<ol id="qt-execution-list"></ol><p id="qt-attempt-state">업무 기록 미확인</p><ol id="qt-attempt-list"></ol>'
            '<p class="muted">최근 20건의 분석 시도 · 실행, 인수, 투자 승인은 별도 확인</p>'+
            detail("/","투자 업무 대장")+detail("/inbox/live","공개 업무 원장 조회")+detail("/records","운영 기록")))
        sections.append(group("자산 관리 및 성과",detail("/assets","실계좌 연결 상태")+
            '<a class="item" href="/assets/manual/transactions">거래 원장 ›</a>'+
            '<a class="item" href="/assets/manual/performance">성과 대조 ›</a>'))
        sections.append(group("합성 실험",detail("/performance","성과 실험","합성 검증")+
                              detail("/assets/demo/initial","보유증권 원장","합성 사례")))
    if duty_view is not None and space in ("field","office"):
        sections.append(group("공개 업무 원장",render_duty(duty_view,space)))
    return (overview()+'<p class="qt-caption">'+ui.E(note)+'</p><nav class="qt-work" aria-label="주요 업무">'+
            tasks+'</nav>'+"".join(sections))


def home(space,manual_db=None,fx_db=None,private_locked=False,duty_view=None,stage_pull=False,*,chart=False,entry=False):
    fx="미확보"
    if space=="field" and fx_db:
        try:
            latest=official_archive.read(fx_db,"FED_H10","KRW_USD")
            fx=latest["latest_value"]+" · "+latest["latest_observation"]+" (주간 공개 참고값)"
        except Exception:fx="자료 검증 실패"
    content=None if stage_pull else owner_content(space,manual_db,private_locked,duty_view,chart,entry,fx)
    h=ui.home(space, content=content).replace('href="/?space=', 'href="/workspace?space=').replace('href="/view?path=', 'href="/workspace/detail?path=').replace('src="/ui.js"', 'src="/workspace.js"').replace('공개·합성 검토','인증 업무실')
    clock=sop_clock.render(datetime.now(timezone.utc),duty_view)
    if stage_pull:
        h=h.replace('<h1 class="title">',clock+'<h1 class="title">',1)
        if space=="field":
            h=h.replace("<h2>거시경제</h2>","<h2>거시경제</h2><p>원/달러 "+ui.E(fx)+"</p>")
            marker='<p class="muted">실시간 가격 및 위험 모델 미연결</p>'
            h=h.replace(marker,marker+detail("/market","시장 상황실 · 전체 지표"))
    else:
        h=h.replace("</style>",OWNER_CSS+"</style>",1)
        h=h.replace("</main>",group("일과표와 원장 진단",clock)+"</main>",1)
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
        section=ui.section if stage_pull else group
        h=h.replace("</main>",section("연구 업무 원장",content)+"</main>")
    if stage_pull and duty_view is not None and space in ("field","office"):
        h=h.replace("</main>",ui.section("공개 업무 원장",render_duty(duty_view,space))+"</main>")
    settings=('<p class="notice">인증 세션 30분 · 주문 비활성 · 실계좌 금액 미연결</p>'+
              ('' if stage_pull else '<p><a href="/legacy">기존 업무실 보기</a></p>')+
              '<form method="post" action="/logout"><button>잠금 / 로그아웃</button></form>')
    h=h.replace("</main>",group("설정 및 로그아웃",settings)+"</main>")
    return h

def report_panel(report,now):
    e=ui.E
    if report is None:return '<section class="block"><h2>실제 일일 업무보고</h2><p>검증된 보고 요약 미수신 · 원문은 로컬 보관</p></section>'
    def stamp(at):return datetime.fromtimestamp(at,timezone.utc).astimezone(__import__("zoneinfo").ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST")
    def missing(x):return ", ".join(x["codes"])+(" · 기타 "+str(x["other_count"])+"건" if x["other_count"] else "")
    out='<section class="block"><h2>실제 일일 업무보고 · 제한 요약</h2><p>'+e(report["date"]+" · "+stamp(report["report_at"])+(" · 이전 기록" if now-report["report_at"]>86400 else ""))+'</p>'
    out+='<p>'+e("계좌 관측 기록 "+stamp(report["broker_observation_at"])+" · 시장 아카이브 "+("참조 있음" if report["market_archive_present"] else "없음"))+'</p>'
    out+='<p>투자 결정 차단 · 현재 연결이나 최신 시세 확인과 별개</p><p>'+e(missing(report["blockers"]))+'</p>'
    for role in sop_status.ROLES:
        row=report["departments"][role]
        out+='<div class="row"><span>'+e(ops.ROLES[role])+'<small>'+e(missing(row["missing"]))+'</small></span><strong>'+e(ops.LIVE_LABELS[row["state"]][0])+'</strong></div>'
    return out+'<p class="notice">원문·보유종목·금액은 로컬 보관. 화면 제공은 Founder 열람 확인 또는 승인과 별개.</p></section>'
def fragment(path,local_status=None,now=None,report=None):
    if path in ops.PATHS:return ops.fragment(path,local_status,now)
    if path in PROTECTED:
        page=legacy.page(path).decode()
        title=re.search(r'<h1 class="title">(.*?)</h1>',page)
        start='<div class="rule"></div>';end='<p class="notice">개인 인증 검증용 화면.'
        if not title or page.count(start)!=1 or page.count(end)!=1:
            raise RuntimeError("UPSTREAM_MARKUP_CHANGED")
        content=page.split(start,1)[1].split(end,1)[0]
        if path in ("/inbox","/inbox/live","/reports","/records","/assets") and now is not None:
            content=ops.receipt_fragment(local_status,now)+content
            if path in ("/inbox","/reports"):content=report_panel(report,now)+content
        return title.group(1),content
    return ui.fragment(path)

JS=r"""
const d=document.getElementById('sheet'),body=document.getElementById('sheet-body'),title=document.getElementById('sheet-title');let opener=null,scroll=0,serial=0;
const known=new Set(['/', '/assets','/cases','/risk','/market','/market/bls','/market/macro/D','/market/macro/M','/market/rates','/market/sources','/inbox','/inbox/live','/reports','/reports/fundamental/live/005930','/reports/fundamental/005930','/records','/lab','/strategies','/performance']);
function safePath(p){return known.has(p)||/^\/(?:lab\/[DWMY]|(?:assets|cases|risk|reports|market)\/demo\/[a-z0-9_-]+)$/.test(p)}
function link(p){return '/workspace/detail?path='+encodeURIComponent(p)}
async function show(path,a){const current=++serial;if(!d.open){opener=a;scroll=window.scrollY;history.pushState({qtSheet:true},"");document.body.classList.add('modal');d.showModal();d.querySelector('.close').focus()}title.textContent='상세';body.textContent='불러오는 중';
try{const r=await fetch(link(path),{cache:'no-store',credentials:'same-origin'});if(current!==serial||!d.open)return;if(r.status===401){window.dispatchEvent(new Event('qt-expired'));title.textContent='세션 만료';body.textContent='다시 로그인하세요.';const a=document.createElement('a');a.href='/login';a.textContent='로그인';body.append(a);return}if(!r.ok)throw Error();const v=await r.json();if(current!==serial||!d.open)return;
title.textContent=v.title;const parsed=new DOMParser().parseFromString(v.html,'text/html');parsed.querySelectorAll('script,style,form,iframe,object,embed,link,meta,base,input,button,foreignObject').forEach(n=>n.remove());
for(const el of parsed.body.querySelectorAll('*')){for(const at of [...el.attributes])if(/^on/i.test(at.name)||['src','srcset','action','formaction','xlink:href'].includes(at.name.toLowerCase()))el.removeAttribute(at.name);if(el.tagName==='A'){const raw=el.getAttribute('href')||'';if(raw.startsWith('/workspace/detail?path=')){}else if(raw.startsWith('/view?path='))el.href=link(new URL(raw,location.origin).searchParams.get('path'));else if(safePath(raw))el.href=link(raw);else if(raw.startsWith('/')&&!raw.startsWith('//')&&!raw.includes('\\')){}else if(!raw.startsWith('https://'))el.removeAttribute('href');el.rel='noreferrer'}}
body.replaceChildren(...parsed.body.childNodes);repaintDepartment();d.scrollTop=0;}catch{if(current===serial&&d.open)body.textContent='상세 정보를 불러올 수 없습니다.'}}
document.addEventListener('click',e=>{const a=e.target.closest('a');if(!a)return;const u=new URL(a.href,location.href);if(u.origin===location.origin&&u.pathname==='/workspace/detail'){e.preventDefault();show(u.searchParams.get('path'),a)}});
window.addEventListener('popstate',()=>{if(d.open)d.close()});
let closing=false;
function dismiss(){
 if(!d.open||closing)return;
 if(history.state?.qtSheet){closing=true;history.back()}else d.close();
}
d.addEventListener('cancel',e=>{e.preventDefault();dismiss()});
d.querySelector('.close').onclick=dismiss;
d.addEventListener('click',e=>{if(e.target===d)dismiss()});
d.addEventListener('close',()=>{closing=false;serial++;document.body.classList.remove('modal');body.replaceChildren();opener?.focus({preventScroll:true});window.scrollTo(0,scroll)});

let repaintDepartment=()=>{};
const sopClock=document.getElementById('qt-sop-clock');
if(sopClock){
let inFlight=null,expiry=null,snapshot=null;
repaintDepartment=paintDepartment;
function clearReceipt(reason){
 clearTimeout(expiry);
 snapshot=null;paintDepartment();
 paintReceipt(null);paintAttempts(null);paintExecution(null);
 document.getElementById('qt-sop-status').textContent=reason;
 const el=document.getElementById('qt-generation');
 if(el)el.textContent=reason;
}
function paintReceipt(p){
 const labels={PARTIAL_REFERENCE:['참고 분석 기록','#92641d'],BLOCKED:['차단 기록','#a43737'],UNAVAILABLE:['미확인','#777']};
 const age=p&&p.report_at!==null?Date.now()/1000-p.report_at:null;
 for(const el of document.querySelectorAll('[data-qt-live-role],[data-qt-dot]')){
 const role=el.dataset.qtLiveRole||el.dataset.qtDot;
 const label=labels[p&&p.report_at!==null?p.roles[role]:'UNAVAILABLE']||labels.UNAVAILABLE;
 if(el.dataset.qtLiveRole)el.textContent=label[0];
 el.style.color=label[1];
 }
 const stamp=p&&p.report_at!==null?new Date(p.report_at*1000).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})+' KST':null;
 for(const el of document.querySelectorAll('[data-qt-receipt]'))el.textContent=stamp?stamp+(age>86400?' · 이전 기록 (24시간 초과)':' · 최근 참고분석 기록'):p?'실제 보고서 기록 없음':'실제 원장 미연결 또는 검증 실패';
 for(const el of document.querySelectorAll('[data-qt-counts]'))el.textContent=p?'참고 '+p.reference_cells+'/'+p.required_cells+' · 누적 시도 '+p.attempt_count+' · 정식 인수 0건':'검증된 결과 수치 없음';
 const scope=document.getElementById('qt-actual-scope'), report=document.getElementById('qt-actual-report');
 if(scope)scope.textContent=stamp?'실제 보유종목 '+p.issuer_count+'개 · 참고 '+p.reference_cells+'/'+p.required_cells+'개 항목 · 금액 미연결':'실제 연구 상태 미확인';
 const connection=document.getElementById('qt-connected');
 if(connection){
  connection.dataset.verified=String(Boolean(p));
  connection.textContent=p?'서명 확인':'수신 미확인';
  const values=p&&stamp?Object.values(p.roles):[];
  const partial=values.filter(x=>x==='PARTIAL_REFERENCE').length;
  const blocked=values.filter(x=>x==='BLOCKED').length;
  document.getElementById('qt-partial').textContent=values.length?partial:'—';
  document.getElementById('qt-blocked').textContent=values.length?blocked:'—';
  document.getElementById('qt-unknown').textContent=15-partial-blocked;
  const generated=p?new Date(p.generated_at*1000).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'}):null;
  document.getElementById('qt-generation').textContent=p?'원장 생성 · '+generated+' KST':'원장 시각 미확인 · 일과표에서 진단 확인';
  report.textContent=stamp?'보고서 · '+stamp+(age>86400?' · 24시간 초과':''):p?'실제 보고서 기록 없음':'실제 업무 실행 미확인';
 }
 for(const role of ['HQ','CLI','STR','DATA','MACRO','FUND','TECH','CTR','PORT','RISK','IC','DEC','EXEC','PERF','AUD']){
 const el=document.getElementById('qt-role-'+role);if(el)el.textContent=(labels[p&&p.report_at!==null?p.roles[role]:'UNAVAILABLE']||labels.UNAVAILABLE)[0];
 }
}
const execNames={START_ONLY:'종료 미확인',END_UNCONFIRMED_STALE:'장기 종료 미확인 · 감사 필요',FAILED:'실행 실패',PARTIAL_REFERENCE:'참고 결과 기록',BLOCKED:'차단 결과 기록'};
const tryNames={PARTIAL_REFERENCE:'참고 분석',BLOCKED:'차단',MISSED_WINDOW:'업무시간 경과'};
const kst=at=>new Date(at*1000).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})+' KST';
function executionText(x){
 return kst(x.started_at)+' · '+x.role+' · '+execNames[x.state]+(x.ended_at===null?' · 실행 중 여부 미확인':' · 종료 '+kst(x.ended_at)+' · '+(x.ended_at-x.started_at)+'초(초 단위)');
}
function attemptText(x){return kst(x.checked_at)+' · '+x.role+' · '+tryNames[x.state]}
const evidenceLabels={calendar:'거래 달력',event_calendar:'경제 일정',market_reference:'시장 참고가',current_holdings:'보유 자산',cash:'현금',open_orders:'미체결 주문',risk_policy:'위험 정책',current_quotes:'현재가',intraday:'장중 시세',research_case:'연구 안건',committee_decision:'위원회 결정',risk_opinion:'위험 의견',broker_orders:'주문 내역',fills:'체결 내역',close_finality:'종가 확정',department_receipts:'부서 수신증',coverage:'자료 범위',blockers:'차단 내역',period_evidence:'기간별 자료',actual_last_sessions:'최종 거래일',reconciliation:'대사 결과',quarter_evidence:'분기 자료',mandate:'운용 지침',reconciled_nav:'대사된 순자산',policy:'투자 정책',alternatives:'대안',independent_risk:'독립 위험 검토',annual_evidence:'연간 자료'};
function describeTrace(li,x){
 const t=x.trace;
 if(!t){li.append(document.createTextNode(' · 업무별 근거 미수신'));return}
 const dl=document.createElement('dl');
 function pair(key,value){
  const k=document.createElement('dt'),v=document.createElement('dd');
  k.textContent=key;
  if(key==='보고 대상'&&value!=='FOUNDER'){
   const a=document.createElement('a');a.href=link('/operations/live/'+value);
   a.textContent=value+' · 부서 보기 ›';v.append(a);
  }else v.textContent=value;
  dl.append(k);dl.append(v);
 }
 const names=items=>items.map(code=>evidenceLabels[code]||code).join(' · ');
 const recorded=['PARTIAL_REFERENCE','BLOCKED'].includes(x.state);
 pair('업무 ID','W-'+t.work);
 pair('선행 자료',names(t.requires)||'미확인');
 pair('사유',({INPUT:'입력 자료 불러오기 실패',PROCESS:'업무 처리 중 오류',UNKNOWN:'세부 사유 미확인',UNCONFIRMED:'종료 기록 미확인',GAPS:'미충족 · '+names(t.missing)})[t.cause]);
 pair('보고 대상',t.receiver);
 pair('결과 기록',recorded?'로컬 결과 기록 확인':'미확인');
 pair('전달 · 인수',recorded?'전달 미확인 · 기록 당시 미인수':'미확인');
 li.append(dl);
}
function paintRequests(box,role){
 box.replaceChildren();
 const requests=snapshot?.requests;
 function put(root,tag,text){const x=document.createElement(tag);x.textContent=text;root.append(x);return x}
 put(box,'h3',role?'보낸 요청과 받은 요청':'부서 간 업무 요청');
 if(!requests){put(box,'p','요청 기록 미연결');return}
 put(box,'small','전체 최근 요청 6건 이내 · '+kst(snapshot.local_status.generated_at)+' 기준');
 if(requests.rejected)put(box,'p','연결 검증 실패 '+requests.rejected+'건 제외 · 전체 기준');
 const rows=requests.rows.filter(x=>!role||x.sender===role||x.receiver===role);
 if(!rows.length){put(box,'p','이 범위에 표시할 요청 없음');return}
 put(box,'p','화살표는 요청 방향입니다. 산출물 전달과 최종 인수 여부는 확인되지 않았습니다.');
 const list=put(box,'ol','');
 for(const x of rows){
  const li=put(list,'li','');
  const direction=!role?'':x.sender===x.receiver?'내부 · ':x.sender===role?'보냄 · ':'받음 · ';
  put(li,'strong',direction+({OPEN:'배정 대기',ASSIGNED:'하위 업무 배정',COMPLETED:'하위 업무 종료'})[x.state]+
      (x.artifact?' · 산출물 등록 확인':x.child?' · 산출물 미확인':''));
  function office(code){
   if(code===role||!snapshot.local_status.roles||!Object.hasOwn(snapshot.local_status.roles,code)){
    put(li,'span',code==='OTHER'?'기타 부서':code);return
   }
   put(li,'a',code).href=link('/operations/live/'+code);
  }
  office(x.sender);put(li,'span',' → ');office(x.receiver);
  put(li,'code','상위 W-'+x.parent);
  if(x.child)put(li,'code','↳ 하위 W-'+x.child);
 }
}
function paintDepartment(){
 for(const box of document.querySelectorAll('[data-qt-requests]'))paintRequests(box,null);
 const runs=snapshot?.execution??null, attempts=snapshot?.attempts??null;
 const quality=snapshot?.quality;
 for(const el of document.querySelectorAll('[data-qt-last]')){
  const role=el.dataset.qtLast;
  const run=runs?.find(x=>x.role===role), attempt=attempts?.find(x=>x.role===role);
  el.textContent=run?'최근 시작 · '+execNames[run.state]:attempt?'분석 시도 · '+tryNames[attempt.state]:
   runs===null&&attempts===null?'활동 미연결':'최근 내역 없음';
 }
 for(const panel of document.querySelectorAll('[data-qt-history]')){
  panel.replaceChildren();
  const role=panel.dataset.qtHistory;
  function add(tag,text){const el=document.createElement(tag);el.textContent=text;panel.append(el);return el}
  if(!snapshot){add('p','검증된 활동 기록 미수신');continue}
  add('small','원장 생성 · '+kst(snapshot.local_status.generated_at));
  if(quality?.execution_rejected||quality?.attempts_rejected)add('p','검증에 실패한 일부 기록은 제외했습니다.');
  function section(title,rows,format,empty){
   add('h3',title);
   if(rows===null){add('p',empty);return}
   const selected=rows.filter(x=>x.role===role);
   if(!selected.length){add('p','최근 '+rows.length+'건 중 이 부서 기록 없음');return}
   const list=add('ol','');
   for(const x of selected){const li=document.createElement('li');li.textContent=format(x);if(format===executionText)describeTrace(li,x);list.append(li)}
  }
  const edges=add('section','');edges.className='qt-edges';paintRequests(edges,role);
  section('실행 기록 · 전체 최근 10건 기준',runs,executionText,snapshot.execution_projection==='DISABLED'?'실행 기록 표시 비활성':'실행 구간 미연결');
  const incoming=(runs||[]).filter(x=>x.trace?.receiver===role);
  if(incoming.length){
   add('h3','이 부서로 보고 예정인 업무');
   add('small','보고 대상 기준 · 실제 수신 여부 미확인');
   const list=add('ol','');
   for(const x of incoming){
    const li=document.createElement('li'),a=document.createElement('a');
    a.href=link('/operations/live/'+x.role);
    a.textContent=x.role+' → '+role+' · W-'+x.trace.work+' · '+execNames[x.state]+' ›';
    li.append(a);list.append(li);
   }
  }
  section('분석 시도 · 전체 최근 20건 기준',attempts,attemptText,'분석 시도 미연결');
 }
}
function paintExecution(rows){
 const status=document.getElementById('qt-execution-state'),list=document.getElementById('qt-execution-list');
 if(!status||!list)return;
 list.replaceChildren();
 status.textContent=rows===null?'실행 구간 미연결':rows.length?'최근 실제 실행 구간 '+rows.length+'건':'기록된 실행 구간 없음';
 for(const x of rows||[]){
 const li=document.createElement('li');
 li.textContent=executionText(x);
 list.append(li);
 }
}
function paintAttempts(rows){
 const status=document.getElementById('qt-attempt-state'), list=document.getElementById('qt-attempt-list');
 if(!status||!list)return;
 list.replaceChildren();
 status.textContent=rows===null?'실제 업무 활동 기록 미연결':rows.length?'최근 업무 시도 기록 '+rows.length+'건':'기록 없음';
 for(const x of rows||[]){
 const li=document.createElement('li');
 li.textContent=attemptText(x);
 list.append(li);
 }
}
async function refreshSopClock(){
 if(document.hidden||inFlight)return;
 const request=new AbortController();
 inFlight=request;
 const timeout=setTimeout(()=>request.abort(),15000);
 try{
 const r=await fetch('/workspace/sop-clock',{cache:'no-store',credentials:'same-origin',signal:request.signal});
 if(inFlight!==request||document.hidden)return;
 if(r.status===401){clearReceipt('세션 만료 · 다시 로그인');return}
 if(!r.ok)throw Error();
 const v=await r.json();
 if(inFlight!==request||document.hidden)return;
 document.getElementById('qt-sop-at').textContent=v.as_of;
 document.getElementById('qt-sop-current').textContent=v.current;
 document.getElementById('qt-sop-next').textContent=v.next;
 document.getElementById('qt-sop-status').textContent=v.execution_text;
 clearTimeout(expiry);
 snapshot=v.local_status?v:null;
 paintReceipt(v.local_status);paintAttempts(snapshot?.attempts??null);paintExecution(snapshot?.execution??null);
 paintDepartment();
 if(v.local_status){
  const left=900000-(Date.now()-v.local_status.generated_at*1000);
  if(left<=0)clearReceipt('원장 유효시간 경과 · 재확인 필요');
  else expiry=setTimeout(()=>clearReceipt('원장 갱신 지연 · 재확인 필요'),Math.min(75000,left));
 }
 }catch{if(inFlight===request)clearReceipt('일과 갱신 실패 · 실제 기록 미확인')}
 finally{clearTimeout(timeout);if(inFlight===request)inFlight=null}
}
function invalidateReceipt(reason){
 inFlight?.abort();
 inFlight=null;
 clearReceipt(reason);
}
window.addEventListener('qt-expired',()=>invalidateReceipt('세션 만료 · 다시 로그인'));
refreshSopClock();
setInterval(refreshSopClock,60000);
document.addEventListener('visibilitychange',()=>{if(document.hidden)invalidateReceipt('원장 재확인 대기');else refreshSopClock()});
window.addEventListener('pageshow',e=>{if(e.persisted){clearReceipt('원장 재확인 대기');refreshSopClock()}});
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
        from daily_pull import PATH as PULL_PATH, PATH_V2, canonical, envelope, envelope_v2, mac, reply_message, MAX, v2_enabled
        if self.path in (PULL_PATH,PATH_V2):
            version=2 if self.path==PATH_V2 else 1
            if version==2 and not v2_enabled():return self.send(404,b"Not Found","text/plain")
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
                packet=envelope(report) if version==1 else envelope_v2(report,datetime.now(timezone.utc))
                # Preserve existing on-host client's top-level schema. The
                # nested assessment is derived only after authenticated intake.
                if version==1 and packet["price_reference"]:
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
        if u.path not in ("/","/workspace","/workspace/detail","/workspace.js","/workspace/sop-clock","/legacy"):
            return super().do_GET()
        if not self.preflight():return
        if not self.auth.active(self.session()):
            if u.path in ("/workspace/detail","/workspace.js","/workspace/sop-clock"):
                return self.send(401,b'{"error":"UNAUTHORIZED"}',"application/json")
            return self.send(303,location="/login")
        q=parse_qs(u.query)
        try:
            if u.path=="/legacy":return self.send(200,legacy.page("/"))
            if u.path=="/workspace.js":return self.workspace_send(200,JS,"application/javascript")
            if u.path=="/workspace/sop-clock":
                now=datetime.now(timezone.utc)
                v=sop_clock.project(now)
                body={"as_of":v["as_of"],"current":sop_clock.line(v),"next":sop_clock.next_line(v),"actual_execution":v["actual_execution"],"execution_text":sop_clock.execution_line(self.server.duty_view(),now)}
                v2_enabled=os.environ.get("QT_SOP_STATUS_V2_ENABLED")=="1"
                activity=self.server.local_activity() if v2_enabled else None
                p,diagnostic=(activity["base"],"VERIFIED") if activity is not None else self.server.local_status_result()
                if p is None:
                    body["execution_text"]+=" · 원장 조회 "+diagnostic
                if v2_enabled:
                    body["attempts"]=activity["attempts"] if activity is not None else None
                    body["execution"]=activity.get("execution") if activity is not None and os.environ.get("QT_SOP_EXECUTION_ENABLED")=="1" else None
                    if (body["execution"] is not None and os.getenv("QT_SOP_WORK_TRACE_ENABLED")=="1"
                            and os.getenv("QT_SOP_REQUESTS_ENABLED")=="1" and "requests" in activity):
                        body["requests"]=activity["requests"]
                    if body["execution"] is not None and os.getenv("QT_SOP_WORK_TRACE_ENABLED")!="1":
                        body["execution"]=[{k:v for k,v in x.items() if k!="trace"} for x in body["execution"]]
                    body["quality"]=activity.get("quality") if activity is not None else None
                    body["activity_transport"]="V2_AVAILABLE" if activity is not None else "V2_UNAVAILABLE_V1_FALLBACK" if p is not None else "V2_UNAVAILABLE"
                    body["execution_projection"]="DISABLED" if os.environ.get("QT_SOP_EXECUTION_ENABLED")!="1" else "AVAILABLE" if body["execution"] is not None else "UNAVAILABLE"
                body["local_status"]=p
                if p is not None:
                    body["actual_execution"]="LOCAL_REFERENCE_RECEIPT"
                    body["execution_text"]=sop_status.summary(p)
                if v2_enabled and activity is None:body["execution_text"]+=" · v2 상태 전달 실패"+(" · v1 참고 기록만 표시" if p is not None else "")
                if activity is not None and any(activity.get("quality",{}).values()):
                    q=activity["quality"];body["execution_text"]+=f" · 일부 기록 검증 실패: 시도 {q['attempts_rejected']}건, 실행 {q['execution_rejected']}건"+(" · 보고 요약 제외" if q["report_rejected"] else "")
                return self.workspace_send(200,json.dumps(body,ensure_ascii=False),"application/json")
            if u.path in ("/","/workspace"):
                space=q.get("space",["field"])[0]
                if space not in {"field","lab","office"}:raise ValueError()
                html=home(space,self.server.available_manual_db(),self.server.fx_db,self.server.private_locked(),
                          self.server.duty_view(),bool(self.server.stage_source),chart=bool(self.server.chart_lab),
                          entry=os.environ.get("QT_ENTRY_REPORT_ENABLED")=="1" and not self.server.stage_receiver)
                return self.workspace_send(200,html,"text/html; charset=utf-8")
            path=q.get("path",[""])[0]
            if path not in PATHS and not path.startswith(("date:","research:")):raise ValueError()
            if self.server.stage_source and path in PROTECTED:
                t,h="공개 업무 원장",render_duty(self.server.duty_view(),"field" if path.startswith("/market") else "office")
            else:
                now=int(datetime.now(timezone.utc).timestamp())
                activity=self.server.local_activity() if path in ("/inbox","/reports") and os.environ.get("QT_SOP_REPORT_SUMMARY_ENABLED")=="1" else None
                p=activity["base"] if activity is not None else self.server.local_status() if path in ops.PATHS or path in ("/inbox","/inbox/live","/reports","/records","/assets") else None
                t,h=fragment(path,p,now,activity.get("report") if activity is not None else None)
                if path=="/reports" and not self.server.stage_receiver and os.environ.get("QT_ENTRY_REPORT_ENABLED")=="1":
                    from entry_report import panel
                    h=panel(self.server.available_manual_db(),now,private_gate=self.server.private_gate)+h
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
        self.chart_configuration_failed=False
        if stage_source and (stage_receiver or manual_db or fx_db or projection_file):raise ValueError("STAGE_A_SOURCE_SCOPE")
        if stage_receiver and manual_db:raise ValueError('STAGE_A_PRIVATE_DATA_PROHIBITED')
    def local_activity(self):
        if not self.chart_lab or self.stage_source or os.environ.get("QT_SOP_STATUS_V2_ENABLED")!="1":return None
        try:return sop_status.validate_v2(sop_status.fetch_v2(self.chart_lab),int(__import__("time").time()))
        except sop_status.FETCH_ERRORS:return None
    def local_status_result(self):
        """Per-request diagnostic, never expose exceptions, endpoints or keys."""
        if self.stage_source:return None,"STAGE_SOURCE"
        if not self.chart_lab:return None,("CONFIG_REJECTED" if self.chart_configuration_failed else "NOT_CONFIGURED")
        from urllib.error import HTTPError, URLError
        import ssl
        try:
            p=sop_status.fetch(self.chart_lab)
            receipt=ops.receipt(p,int(__import__("time").time()))
            return (receipt,"VERIFIED") if receipt is not None else (None,"RECEIPT_REJECTED")
        except sop_status.StatusFailure as exc:
            return None,(exc.code if exc.code in sop_status.StatusFailure.CODES else "CONTRACT_REJECTED")
        except HTTPError as exc:
            if exc.code in (301,302,303,307,308,404,405):return None,"ROUTE_REJECTED"
            return None,("REMOTE_UNAVAILABLE" if exc.code==503 else "HTTP_REJECTED")
        except URLError as exc:
            if isinstance(exc.reason,ssl.SSLError):return None,"TLS_REJECTED"
            if isinstance(exc.reason,TimeoutError):return None,"TIMEOUT"
            return None,"TRANSPORT_UNAVAILABLE"
        except ssl.SSLError:return None,"TLS_REJECTED"
        except TimeoutError:return None,"TIMEOUT"
        except OSError:return None,"TRANSPORT_UNAVAILABLE"
        except sop_status.FETCH_ERRORS:return None,"CONTRACT_REJECTED"
    def local_status(self):
        return self.local_status_result()[0]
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
            service.chart_configuration_failed=True
            print("CHART_LAB_REMOTE_LOCKED",flush=True)
    service.serve_forever()
