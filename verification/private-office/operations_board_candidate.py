"""Read-only presentation candidate. No fetching, dispatch, trade or authority.
Input must be adapted from existing authenticated Work/Handoff projections.
A supplied source tag is not proof of authentication or independent acceptance.
"""
from datetime import datetime, timezone
from html import escape

ROLES = {'HQ':'총괄본부','CLI':'고객정보','STR':'투자전략','DATA':'정보수집','MACRO':'거시경제','FUND':'기업가치','TECH':'기술분석','CTR':'반증연구','PORT':'포트폴리오','RISK':'위험관리','IC':'투자위원회','DEC':'결정관리','EXEC':'집행관리','PERF':'성과회계','AUD':'독립감사'}
STATES = {'REQUESTED','ASSIGNED','RUNNING','SUBMITTED','VERIFIED','ACCEPTED','CLOSED','BLOCKED','FAILED','REJECTED','CANCELLED','WAITING_DEPENDENCY','OPEN','COMPLETED'}
LABELS = {'UNKNOWN':'미확인','STALE':'갱신 지연','NO_OPEN_WORK':'열린 업무 없음','REQUESTED':'요청','ASSIGNED':'배정','RUNNING':'수행 중','SUBMITTED':'제출','VERIFIED':'검증','ACCEPTED':'인수','CLOSED':'종결','BLOCKED':'차단','FAILED':'실패','REJECTED':'반려','CANCELLED':'취소','WAITING_DEPENDENCY':'선행 업무 대기','OPEN':'접수','COMPLETED':'프로그램 완료'}
ENVS = {'LIVE','MANUAL','PUBLIC_REFERENCE','SCENARIO','PAPER','BACKTEST'}

def stamp(value):
    d=datetime.fromisoformat(value)
    if d.utcoffset() is None: raise ValueError('TIMEZONE_REQUIRED')
    return d.astimezone(timezone.utc)

def project(snapshot, now, environment, *, max_age_s=300):
    if environment not in ENVS or type(max_age_s) is not int or not 0<max_age_s<=86400: raise ValueError('SCOPE')
    clock=stamp(now)
    out={'environment':environment,'source_verified':False,'source_state':'UNKNOWN','as_of':None,'rows':[{'role':k,'name':v,'state':'UNKNOWN','works':[]} for k,v in ROLES.items()], 'trade_authorized':False}
    if snapshot is None:return out
    try:
        if snapshot['environment']!=environment:raise ValueError('ENVIRONMENT_MISMATCH')
        age=(clock-stamp(snapshot['as_of'])).total_seconds()
        if age<0:raise ValueError('FUTURE_SOURCE')
        if not isinstance(snapshot['covered_roles'],list) or not set(snapshot['covered_roles'])<=set(ROLES):raise ValueError('COVERAGE')
        if not isinstance(snapshot['works'],list) or len(snapshot['works'])>1000:raise ValueError('WORKS')
        covered=set(snapshot['covered_roles']); seen=set(); work={k:[] for k in ROLES}
        for x in snapshot['works']:
            ident=x['id']; role=x['role']; state=x['state']; at=stamp(x['updated_at'])
            if not isinstance(ident,str) or not ident or ident in seen or role not in covered or state not in STATES or at>stamp(snapshot['as_of']):raise ValueError('INVALID_WORK')
            if x['environment']!=environment:raise ValueError('MIXED_WORK_ENVIRONMENT')
            if not isinstance(x['title'],str) or len(x['title'])>240:raise ValueError('TITLE')
            if x.get('acceptance') not in ('UNKNOWN','PENDING','ACCEPTED','REJECTED'):raise ValueError('ACCEPTANCE')
            seen.add(ident); work[role].append({k:x[k] for k in ('id','state','title','updated_at','acceptance')})
        out['as_of']=snapshot['as_of'];out['source_state']='STALE' if age>max_age_s else 'INPUT_ONLY'
        for row in out['rows']:
            role=row['role']; ws=work[role]
            if role not in covered:continue
            row['works']=ws
            active=[w for w in ws if w['state'] not in ('CLOSED','CANCELLED','REJECTED') and not (w['state']=='COMPLETED' and w['acceptance']=='ACCEPTED')]
            row['state']='STALE' if age>max_age_s else next((s for s in ('FAILED','BLOCKED','WAITING_DEPENDENCY','RUNNING','SUBMITTED','VERIFIED','ACCEPTED','COMPLETED','ASSIGNED','REQUESTED','OPEN') if any(w['state']==s for w in active)),'NO_OPEN_WORK')
    except (ValueError,TypeError,KeyError,AttributeError):
        out['source_state']='INVALID';out['as_of']=None
        for row in out['rows']:row.update(state='UNKNOWN',works=[])
    return out

def render(view):
    e=lambda x:escape(str(x),quote=True)
    h='<p class="notice">읽기 전용 검증 후보 · '+e(view['environment'])+' · '+e(view['source_state'])+' · 출처 인증 별도 필요</p>'
    for row in view['rows']:
        h+='<details class="block"><summary>'+e(row['role'])+' '+e(row['name'])+' · '+e(LABELS[row['state']])+'</summary>'
        for w in row['works']:
            h+='<p>'+e(w['title'])+' · '+e(LABELS[w['state']])+'<small>'+e(w['updated_at'])+' · 인수 '+e(w['acceptance'])+'</small></p>'
        h+='</details>'
    return h
