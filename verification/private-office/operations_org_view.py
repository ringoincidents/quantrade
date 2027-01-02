"""Authenticated office UI: signed local reference receipts, not live execution."""
from html import escape
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import sop_status_transport as telemetry
from urllib.parse import quote
from operations_graph_candidate import graph, GROUPS
from operations_board_candidate import ROLES, LABELS

NOW='2026-12-02T11:34:00Z'
CHAIN=('DATA','TECH','PORT','IC','DEC','EXEC')
TASKS={'DATA':'필수 가격 자료 검증','TECH':'기술 분석','PORT':'자산배분 검토','IC':'투자 심의','DEC':'계획 확정','EXEC':'집행 검토'}
PATH='/operations'
PATHS={PATH,PATH+'/scenario'}|{PATH+'/'+m+'/'+r for m in ('live','scenario') for r in ROLES}
E=lambda x:escape(str(x),quote=True)
def view(mode):
    if mode=='live':return graph(None,NOW,'LIVE')
    works=[{'id':'EX-'+r,'role':r,'state':'BLOCKED' if r=='DATA' else 'WAITING_DEPENDENCY' if r in CHAIN else 'RUNNING','title':TASKS.get(r,'독립 또는 별도 업무'),'updated_at':NOW,'environment':'SCENARIO','acceptance':'PENDING'} for r in ROLES]
    s={'environment':'SCENARIO','as_of':NOW,'covered_roles':list(ROLES),'works':works}
    d={'environment':'SCENARIO','as_of':NOW,'edges':[{'from':'EX-'+a,'to':'EX-'+b} for a,b in zip(CHAIN,CHAIN[1:])]}
    return graph(s,NOW,'SCENARIO',d)
def link(path,label,style=''):
    return '<a href="/workspace/detail?path='+quote(path,safe='')+'" style="'+E(style)+'">'+E(label)+'</a>'
LIVE_LABELS={"PARTIAL_REFERENCE":("참고 분석 기록","#92641d"),"BLOCKED":("차단 기록","#a43737"),"UNAVAILABLE":("미확인","#777")}
def receipt(body,now):
    """Validate both generation freshness and report freshness independently."""
    if body is None:return None
    try:return telemetry.validate(body,now)
    except (ValueError,TypeError,KeyError):return None
def report_label(body,now):
    if body is None:return "실제 원장 미연결 또는 검증 실패"
    at=body["report_at"]
    if at is None:return "실제 보고서 기록 없음"
    stamp=datetime.fromtimestamp(at,timezone.utc).astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST")
    return stamp+(" · 이전 기록 (24시간 초과)" if now-at>86400 else " · 최근 참고분석 기록")
def receipt_fragment(body,now):
    p=receipt(body,now)
    return ('<section class="block"><h2>실제 업무 결과 수신 상태</h2>'
            '<p data-qt-receipt="1">'+E(report_label(p,now))+'</p>'
            '<p data-qt-counts="1">'+E("참고 "+str(p["reference_cells"])+"/"+str(p["required_cells"])+" · 누적 시도 "+str(p["attempt_count"])+" · 정식 인수 0건" if p else "검증된 결과 수치 없음")+'</p>'
            '<p>로컬 참고분석 기록이며 현재 실행 중인 업무, 보고서 본문 전달, Founder 수신 확인 또는 투자 승인 증거가 아닙니다.</p></section>')
def activity_slot(role):
    return '<small data-qt-last="'+E(role)+'" style="display:block;color:#536168">활동 미연결</small>'

def hierarchy(p=None, *, primary=False):
    def card(role, subtitle=""):
        state = p["roles"][role] if p and p["report_at"] is not None else "UNAVAILABLE"
        text,color=LIVE_LABELS[state]
        ident=' id="qt-role-'+role+'"' if primary else ''
        target=quote(PATH+'/live/'+role,safe='')
        return ('<a class="qt-unit" data-office="'+role+'" href="/workspace/detail?path='+target+'">'
                '<b>'+E(ROLES[role])+'</b><em>'+role+'</em>'+
                ('<span>'+E(subtitle)+'</span>' if subtitle else '')+
                '<small'+ident+' data-qt-live-role="'+role+'" style="color:'+color+'">'+E(text)+'</small>'+
                activity_slot(role)+'</a>')
    groups=[]
    for name,roles in GROUPS.items():
        groups.append('<section><h3>'+E(name)+'</h3>'+''.join(card(r,'독립 거부권 · Founder 직보' if r=='RISK' else '') for r in roles)+'</section>')
    return ('<div class="qt-tree"><div class="qt-chief">Founder<small>최종 의사결정</small></div>'
            '<div class="qt-leads">'+card("AUD","독립 직보")+card("HQ","업무 조율")+card("IC","투자 심의")+'</div>'
            '<div class="qt-branches">'+''.join(groups)+'</div>'
            '<p class="muted">부서를 선택하면 업무 기록을 볼 수 있습니다. 연결선은 조직 편제를 나타냅니다.</p></div>'
            '<section class="qt-edges" data-qt-requests><h3>부서 간 업무 요청</h3><p>요청 기록 미연결</p></section>')

def render(mode='live',role=None,local_status=None,now=None):
    now=int(datetime.now(timezone.utc).timestamp()) if now is None else now
    p=receipt(local_status,now) if mode=="live" else None
    v=view(mode); rows={r['role']:r for r in v['rows']}
    def status(r):
        if mode=='live':return LIVE_LABELS[p['roles'][r]] if p and p['report_at'] is not None else LIVE_LABELS['UNAVAILABLE']
        if r=='DATA':return '직접 차단','#a43737'
        if 'EX-'+r in v['impacts']:return '후속 영향','#92641d'
        return '수행 예시','#3c7657'
    def node(r):
        s,c=status(r)
        return '<a href="/workspace/detail?path='+quote(PATH+'/'+mode+'/'+r,safe='')+'" style="display:block;text-decoration:none;border:1px solid #c9c9c9;padding:7px 5px;margin:3px 0;min-width:0;overflow-wrap:anywhere;font-size:12px"><span '+('data-qt-dot="'+E(r)+'" ' if mode=='live' else '')+'style="color:'+c+'">●</span> '+E(ROLES[r])+'<small '+('data-qt-live-role="'+E(r)+'" ' if mode=='live' else '')+'style="color:'+c+'">'+E(s)+'</small>'+(activity_slot(r) if mode=='live' else '')+'</a>'
    header='<p class="notice">'+('실제 운영 · 최근 참고분석 기록 · 현재 실행 여부는 미확인' if mode=='live' else '훈련 예시 · SCENARIO · 실제 사건/실제 업무 아님')+'</p><p>'+link(PATH,'실제 운영')+'　'+link(PATH+'/scenario','장애 훈련 예시')+'</p>'
    if mode=='live':header+=receipt_fragment(p,now)
    if role:
        s,c=status(role); row=rows[role]
        body=header+'<h2>'+E(ROLES[role])+'</h2><p '+('data-qt-live-role="'+E(role)+'" ' if mode=='live' else '')+'style="color:'+c+'">'+E(s)+'</p>'
        if mode=='live':
            return (body+'<section data-qt-history="'+E(role)+'" style="overflow-wrap:anywhere">검증된 활동 기록 미수신</section>'
                    '<p class="muted">시도와 실행은 별도 기록입니다. 표시용 번호는 같은 업무의 재시도에도 유지됩니다. 발송·인수는 별도 증거가 필요합니다.</p>')
        for w in row['works']:body+='<p>'+E(w['id'])+' · '+E(w['title'])+'<small>인수 '+E(w['acceptance'])+'</small></p>'
        imp=v['impacts'].get('EX-'+role,{})
        if imp:body+='<p>최초 장애 업무: '+E(', '.join(imp['blocked_by']))+'</p><p>선행 인수 대기: '+E(', '.join(imp['waiting_for']))+'</p>'
        downstream=[x['role'] for x in v['impacts'].values() if 'EX-'+role in x['blocked_by'] or 'EX-'+role in x['waiting_for']]
        if downstream:body+='<p>후속 영향: '+E(' · '.join(ROLES[r] for r in downstream))+'</p>'
        return body
    if mode=='live':return header+hierarchy(p)
    body=header
    if mode=='scenario':body+='<p style="color:#a43737;font-weight:600">정보수집부 자료 검증 실패 · 후속 영향 '+str(len(v['impacts']))+'개 업무</p>'
    body+='<div style="text-align:center"><div style="border:1px solid #888;padding:8px;max-width:180px;margin:auto">Founder<small>최고 의사결정권자</small></div><div aria-hidden="true" style="height:18px;border-left:1px solid #999;width:1px;margin:auto"></div></div>'
    body+='<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;text-align:center;border-top:1px solid #aaa">'+node('AUD')+node('HQ')+node('IC')+'</div><p class="muted" style="text-align:center">감사 독립 직보 · HQ 업무 조율 · IC 투자 심의</p>'
    body+='<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;border-top:1px solid #aaa;padding-top:7px">'
    for name,rs in GROUPS.items():
        body+='<section style="border:1px solid #aaa;padding:6px;min-width:0"><strong style="font-size:12px">'+E(name)+'</strong>'+''.join(node(r) for r in rs)
        if 'RISK' in rs:body+='<small>RISK 독립 거부권 · Founder 직보</small>'
        body+='</section>'
    body+='</div><p class="muted">회색 미확인 · 빨강 차단 · 황색 참고 분석/후속 영향 · 녹색 수행 예시(훈련만)</p>'
    if mode=='scenario':
        body+='<h2>업무 의존 경로</h2><p class="muted">특정 합성 투자안건 · 다른 독립 업무는 계속 가능</p>'
        for i,r in enumerate(CHAIN):
            body+=node(r)
            if i<len(CHAIN)-1:body+='<div aria-hidden="true" style="text-align:center;color:#92641d">↓</div>'
        body+='<p>독립감사부 및 위험관리부의 별도 업무는 이 예시의 차단 경로에 포함되지 않음.</p>'
    else:body+='<p class="muted">실제 업무 의존 관계·사건 타임라인은 검증된 원장 연결 후에만 표시.</p>'
    return body
def fragment(path,local_status=None,now=None):
    if path not in PATHS:raise ValueError('PATH')
    parts=path.split('/')
    if path==PATH:return '지휘통제 상황판',render(local_status=local_status,now=now)
    if path==PATH+'/scenario':return '지휘통제 상황판 · 훈련',render('scenario')
    return '부서 상세',render(parts[2],parts[3],local_status=local_status,now=now)
