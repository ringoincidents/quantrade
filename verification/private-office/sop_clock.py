"""Compact owner-facing SOP clock; schedule is not execution telemetry."""
from datetime import datetime,timedelta,timezone
from html import escape
from quantrade.institutional import sop_schedule as s

LABELS={"PRECHECK":"장 시작 전 검토","FINAL_PRECHECK":"최종 사전검토","OPEN":"개장 관측","FIRST_REVIEW":"1차 장중 검토",
"INTRADAY":"장중 종합 검토","SECOND_REVIEW":"2차 장중 검토","RECONCILE":"미체결 주문 대조","NO_NEW_ORDER":"신규 주문 제한 검토","CLOSE":"폐장 관측","EVENING":"Founder 종합보고"}
MARKET={"XKRX":"국장","XNYS":"미장","OFFICE":"HQ"}
def project(now):
    s.cal.require_aware(now)
    day=now.astimezone(s.KST).date()
    base={"as_of":now.astimezone(s.KST).strftime("%Y-%m-%d %H:%M KST"),"policy":"QT-REG/SOP v0.4",
          "actual_execution":"UNVERIFIED","authority":"REFERENCE_ONLY","current":[],"next":None}
    try:
        s.load_baseline()
        rows=s.due_inventory(day-timedelta(days=1),day+timedelta(days=1),now)
    except (ValueError,OSError,KeyError,TypeError):
        return {**base,"state":"CALENDAR_OR_POLICY_UNAVAILABLE"}
    candidates=[]
    for r in rows:
        if r["scope"] not in MARKET or r["sop"] not in LABELS or not r["window_start"]:continue
        start=datetime.fromisoformat(r["window_start"])
        end=datetime.fromisoformat(r["window_end"])
        # Point appointments are displayed for their minute only; this is not an SLA.
        point=start==end
        active=start<=now<(start+timedelta(minutes=1) if point else end)
        row={"name":MARKET[r["scope"]]+" · "+LABELS[r["sop"]],"owner":r["owner"],
             "start":start.astimezone(s.KST).strftime("%H:%M"),"day":start.astimezone(s.KST).date().isoformat(),
             "end":None if point else end.astimezone(s.KST).strftime("%H:%M"),"calendar_state":r["calendar_state"]}
        if active:base["current"].append(row)
        elif start>now:candidates.append((start,r["key"],row))
    if candidates:base["next"]=min(candidates,key=lambda x:(x[0],x[1]))[2]
    return {**base,"state":"SCHEDULE_REFERENCE"}

def line(v):
    if v["state"]!="SCHEDULE_REFERENCE":return "일과표 확인 불가"
    if v["current"]:
        return " · ".join(x["name"]+" ("+x["owner"]+")" for x in v["current"])
    return "현재 정규 일정 없음"

def next_line(v):
    x=v["next"]
    if not x:return "다음 일정 미확인"
    day="" if x["day"]==v["as_of"][:10] else x["day"][5:]+" "
    return "다음 "+day+x["start"]+" "+x["name"]+" · "+x["owner"]

def execution_line(duty_view,now):
    """Existing authenticated public duty projection is a scoped receipt,
    never proof of all departments or a private portfolio workflow."""
    if not isinstance(duty_view,dict) or duty_view.get("environment")!="PUBLIC_REFERENCE":
        return "실제 업무 실행 미확인 · SOP v0.4 참고"
    try:
        at=duty_view["generated_at"]
        age=now.timestamp()-at
        if not 0<=age<=300:
            return "실제 공개 업무 기록 지연 · 전체 SOP 미확인"
        jobs=duty_view["jobs"]
        running=[label for key,label in (("UST_PAR","국채"),("BLS_V1","물가·고용")) if jobs[key]["state"]=="RUNNING"]
        stamp=datetime.fromtimestamp(at,s.KST).strftime("%H:%M")
        if running:
            return "공개 업무 원장 "+stamp+" · "+", ".join(running)+" 실행 중 기록 · 전체 SOP 미확인"
        return "공개 업무 원장 "+stamp+" 확인 · 전체 SOP 실행 미확인"
    except (KeyError,TypeError,ValueError,OverflowError,OSError):
        return "실제 업무 실행 미확인 · SOP v0.4 참고"

def render(now,duty_view=None):
    v=project(now)
    e=lambda x:escape(str(x),quote=True)
    return ('<aside id="qt-sop-clock" aria-label="현재 일과" style="font-size:11px;line-height:1.5;border-bottom:1px solid #8885;padding:5px 0 7px;margin-bottom:9px;color:inherit">'
            '<div style="display:flex;justify-content:space-between;gap:8px"><span>일과표 · 예정</span><span id="qt-sop-at">'+e(v["as_of"])+'</span></div>'
            '<div id="qt-sop-current" aria-live="polite" style="font-weight:600">'+e(line(v))+'</div>'
            '<div id="qt-sop-next">'+e(next_line(v))+'</div>'
            '<div id="qt-sop-status">'+e(execution_line(duty_view,now))+'</div></aside>')
