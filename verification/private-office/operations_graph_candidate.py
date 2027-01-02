"""Read-only organization and explicit Work dependency projection. No authority.
Role grouping is reference SOP v0.4; edges are supplied work IDs, never inferred.
The caller must authenticate the snapshot and dependency source separately.
"""
from operations_board_candidate import project, ROLES

GROUPS = {'고객·전략본부':('CLI','STR'), '연구본부':('DATA','MACRO','FUND','TECH','CTR'),
          '투자관리본부':('PORT','DEC','EXEC'), '통제본부':('RISK','PERF')}
TERMINAL = {'CLOSED','CANCELLED','REJECTED'}
FAILURE = {'BLOCKED','FAILED','REJECTED','CANCELLED'}

def graph(snapshot, now, environment, dependencies=None):
    v=project(snapshot, now, environment)
    v.update(groups=GROUPS, dependency_state='UNKNOWN', edges=[], impacts={}, trade_authorized=False)
    if v['source_state']!='INPUT_ONLY' or dependencies is None:return v
    try:
        if not isinstance(dependencies,dict) or dependencies['environment']!=environment or dependencies['as_of']!=v['as_of']:
            raise ValueError('DEPENDENCY_SCOPE')
        rows=dependencies['edges']
        if not isinstance(rows,list) or len(rows)>2000:raise ValueError('EDGE_LIMIT')
        works={w['id']:{**w,'role':r['role']} for r in v['rows'] for w in r['works']}
        parents={k:[] for k in works}; children={k:[] for k in works}; seen=set()
        for e in rows:
            if not isinstance(e,dict):raise ValueError('EDGE')
            a,b=e['from'],e['to']
            if a==b or a not in works or b not in works or (a,b) in seen:raise ValueError('EDGE_REFERENCE')
            seen.add((a,b));parents[b].append(a);children[a].append(b)
        # Topological order: cycles invalidate the entire dependency overlay.
        indeg={k:len(p) for k,p in parents.items()};q=[k for k,n in indeg.items() if n==0];order=[]
        for k in q:
            order.append(k)
            for b in children[k]:
                indeg[b]-=1
                if indeg[b]==0:q.append(b)
        if len(order)!=len(works):raise ValueError('DEPENDENCY_CYCLE')
        roots={};waiting={}
        for k in order:
            w=works[k];roots[k]=set();waiting[k]=set()
            for a in parents[k]:
                p=works[a]
                if p['state'] in FAILURE or p['acceptance']=='REJECTED':roots[k].add(a)
                elif p['acceptance']!='ACCEPTED' or p['state'] not in {'VERIFIED','ACCEPTED','CLOSED','COMPLETED'}:waiting[k].add(a)
                roots[k].update(roots[a]);waiting[k].update(waiting[a])
            active=w['state'] not in TERMINAL and not (w['state']=='COMPLETED' and w['acceptance']=='ACCEPTED')
            if roots[k] or waiting[k]:
                v['impacts'][k]={'role':w['role'],'blocked_by':sorted(roots[k]),'waiting_for':sorted(waiting[k]),
                                 'state':('UPSTREAM_BLOCKED' if roots[k] else 'WAITING_ACCEPTANCE') if active else 'HISTORICAL_CONFLICT'}
        for a,b in sorted(seen):
            p=works[a]
            state='BLOCKED' if p['state'] in FAILURE or p['acceptance']=='REJECTED' or roots[a] else 'WAITING' if waiting[a] or p['acceptance']!='ACCEPTED' or p['state'] not in {'VERIFIED','ACCEPTED','CLOSED','COMPLETED'} else 'ACCEPTED'
            v['edges'].append({'from':a,'to':b,'from_role':p['role'],'to_role':works[b]['role'],'state':state})
        v['dependency_state']='INPUT_ONLY'
    except (ValueError,TypeError,KeyError,AttributeError):
        v.update(dependency_state='INVALID',edges=[],impacts={})
    return v
