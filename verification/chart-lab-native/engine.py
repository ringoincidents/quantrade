"""Synthetic-only isolated Chart Lab adapter. No trade, model or provider access."""
import math, json, hashlib, sqlite3, re, time, uuid
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from indicators import sma, ma_geometry, LIBRARY_VERSION, INDICATOR_CATALOG
import study_catalog as studies
from quantrade.institutional.chart_workstation import TechnicalEngine
MAX_PROJECT_BYTES=1500000
MAX_SMA_PERIODS=24
VERSION='qt-cl-offline-v0.6-studies'; ENGINE=LIBRARY_VERSION; FRAMES=('D','W','M','Y')
def canon(o): return json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def sha(o): return hashlib.sha256(canon(o).encode()).hexdigest()
def now(): return datetime.now(timezone.utc).isoformat()
def dt(s):
 x=datetime.fromisoformat(s)
 if x.tzinfo is None: raise ValueError('TIMEZONE_REQUIRED')
 return x.astimezone(timezone.utc)
def require(v,err):
 if not v: raise ValueError(err)
def number(v): return type(v) in (int,float) and math.isfinite(v)
def fixture(n=1200):
 start=datetime(2022,1,1,tzinfo=timezone.utc)
 out=[]
 for i in range(n):
  t=start+timedelta(days=i); p=round(100+i*.025+4*math.sin(i/19)+2*math.sin(i/7),4)
  out.append(dict(time=t.isoformat(),available=(t+timedelta(minutes=1)).isoformat(),open=p-.3,high=p+1,low=p-1,close=p,volume=1000+i%53,complete=True))
 return out

def snapshot(rows,asof,frame='D',basis='SYNTHETIC_RAW'):
 require(frame in FRAMES and basis=='SYNTHETIC_RAW','UNSUPPORTED_FRAME_OR_BASIS'); t=dt(asof); bars=[];seen=set()
 for b in rows:
  a=dt(b['time']); av=dt(b['available'])
  if a>t or av>t or not b['complete']: continue
  require(av>=a and a not in seen,'BAD_OR_DUPLICATE_BAR'); seen.add(a)
  require(all(number(b[k]) for k in ('open','high','low','close','volume')) and b['low']>0 and b['low']<=min(b['open'],b['close'])<=max(b['open'],b['close'])<=b['high'] and b['volume']>=0,'BAD_OHLCV')
  bars.append(b.copy())
 bars.sort(key=lambda b:b['time']);require(bars,'EMPTY_DATA')
 # Synthetic fixture declares one complete daily bar every calendar day, no holidays/actions.
 require(all(dt(b['time'])-dt(a['time'])==timedelta(days=1) for a,b in zip(bars,bars[1:])),'MISSING_FIXTURE_DAY')
 require(dt(bars[0]['time'])==datetime(2022,1,1,tzinfo=timezone.utc),'MISSING_START')
 expected=t.replace(hour=0,minute=0,second=0,microsecond=0)
 if t<expected+timedelta(minutes=1):expected-=timedelta(days=1)
 require(dt(bars[-1]['time'])==expected,'MISSING_LAST_OR_INCOMPLETE')
 if frame!='D':
  from calendar import monthrange
  groups={}
  for b in bars:
   d=dt(b['time']); a=d-timedelta(days=d.weekday()) if frame=='W' else d.replace(day=1) if frame=='M' else d.replace(month=1,day=1)
   z=a+timedelta(days=7) if frame=='W' else a+timedelta(days=monthrange(a.year,a.month)[1]) if frame=='M' else a.replace(year=a.year+1)
   groups.setdefault((a,z),[]).append(b)
  bars=[dict(time=a.isoformat(),available=max(z,dt(g[-1]['available'])).isoformat(),open=g[0]['open'],high=max(b['high'] for b in g),low=min(b['low'] for b in g),close=g[-1]['close'],volume=sum(b['volume'] for b in g),complete=True) for (a,z),g in groups.items() if z<=t and len(g)==(z-a).days]
 body=dict(asset='FIXTURE',mode='SYNTHETIC',basis=basis,asof=t.isoformat(),frame=frame,bars=bars,engine=ENGINE);return {**body,'id':sha(body)}

def series(s,periods):
 p=[b['close'] for b in s['bars']];return {str(n):sma(p,n) for n in periods} if p else {}

def skill(s,kind,selection=None,frames=None):
 b=s['bars']; p=[x['close'] for x in b]; require(p,'EMPTY_DATA')
 if kind=='ma_geometry':
  g=ma_geometry(p,(5,20,60));i=len(p)-1 if selection is None else selection[1];return {'width':g['width'][i],'change':g['width_change'][i],'index':i,'meaning':'관측값; 방향 예측 아님'}
 if kind=='multiframe':
  cutoff=b[selection[1]]['available'] if selection else s['asof']; historical={f:snapshot(fixture(),cutoff,f) for f in FRAMES}; return {f:{'count':len(x['bars']),'sma5':series(x,[5]).get('5',[None])[-1],'asof':cutoff} for f,x in historical.items()}
 if kind=='similarity':
  # Prior windows only, no forward outcomes; compare descriptive MA width at selection end.
  g=ma_geometry(p,(5,20,60))['width']; i=selection[1] if selection else len(p)-1
  require(g[i] is not None,'WARMUP'); candidates=[(abs(x-g[i]),j) for j,x in enumerate(g[:max(0,i-20)]) if x is not None];return {'matches':[{'time':b[j]['time'],'distance':d} for d,j in sorted(candidates)[:5]],'meaning':'유사도만; 미래 수익률 없음'}
 raise ValueError('UNKNOWN_SKILL')

def route(text):
 if not isinstance(text,str) or len(text)>500:return {'route':'BLOCK'}
 t=' '.join(text.split());
 if re.search(r'매수|매도|주문|실거래|배포|유료|위험한도|실행 코드',t):return {'route':'BLOCK'}
 if t in ('이평선 밀집도 분석','이평선 밀집도 계산','선택 구간 분석'):return {'route':'SKILL','skill':'ma_geometry'}
 if t in ('다중 시간축 비교','다중 시간봉 비교'):return {'route':'SKILL','skill':'multiframe'}
 if t in ('과거 유사 사례 검색','유사 사례 검색'):return {'route':'SKILL','skill':'similarity'}
 m=re.fullmatch(r'([1-9][0-9]{0,2})일 이동평균선 (표시|삭제)',t)
 if m and int(m[1])<=400:return {'route':'RULE','op':'indicator','period':int(m[1]),'add':m[2]=='표시'}
 if t in ('차트 상태 조회','연구 저장','세션 복구'):return {'route':'RULE','op':t}
 return {'route':'REVIEW_REQUIRED','external_call':False}

class Store:
 def __init__(self,path):
  self.path=path
  with self.connect() as db:
   db.executescript('CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, snapshots TEXT NOT NULL);CREATE TABLE IF NOT EXISTS events(session TEXT NOT NULL, rev INTEGER NOT NULL, event TEXT NOT NULL, hash TEXT NOT NULL, PRIMARY KEY(session,rev));')
 @contextmanager
 def connect(self):
  db=sqlite3.connect(self.path,timeout=5)
  try:
   with db:yield db
  finally:db.close()
 def create(self):
  rows=fixture();asof=rows[-1]['available']; snaps={f:snapshot(rows,asof,f) for f in FRAMES};sid=uuid.uuid4().hex
  with self.connect() as db:db.execute('INSERT INTO sessions VALUES(?,?)',(sid,canon(snaps)))
  return sid
 def _read(self,db,sid):
  row=db.execute('SELECT snapshots FROM sessions WHERE id=?',(sid,)).fetchone();require(row,'UNKNOWN_SESSION'); snaps=json.loads(row[0]);
  for s in snaps.values():
   require(sha({k:v for k,v in s.items() if k!='id'})==s['id'],'SNAPSHOT_TAMPER')
   require(s.get('engine')==ENGINE,'LEGACY_SESSION_REQUIRES_EXPLICIT_MIGRATION')
  state={'revision':0,'frame':'D','periods':[5,20,60,200],'objects':{},'evidence':{},'hypotheses':{},'selection':None,'last_hash':sha(snaps)}
  for rev,raw,h in db.execute('SELECT rev,event,hash FROM events WHERE session=? ORDER BY rev',(sid,)):
   e=json.loads(raw);require(rev==state['revision']+1 and sha([state['last_hash'],e])==h,'EVENT_TAMPER');state=self.reduce(state,e,snaps);state['last_hash']=h
  return state,snaps
 def read(self,sid):
  with self.connect() as db:
   s,snaps=self._read(db,sid)
  return self.project(sid,s,snaps)
 def project(self,sid,s,snaps):
  snap=snaps[s['frame']];values=series(snap,s['periods'])
  bars=[{'timestamp':b['time'],**{k:b[k] for k in ('open','high','low','close','volume')}} for b in snap['bars']]
  spec=TechnicalEngine.chart_spec({'symbol':'FIXTURE','timeframe':snap['frame'],'bars':bars,'overlays':values,'annotations':list(s['objects'].values())})
  cache={}; computed={k:studies.compute(snap['bars'],v['spec'],cache) for k,v in s.get('studies',{}).items()}
  return {'studies':computed,'study_capability':studies.manifest(),'state':s,'snapshot':snap,'series':values,'session':sid,'chart':spec,'definition':{'id':'SMA:v1',**INDICATOR_CATALOG['SMA:v1']},'order_authorized':False,'external_ai_authorized':False,'editor':{'schema':'qt.semantic-drawing.v1','tools':['trend','horizontal','channel'],'undo_scope':'drawing_only'}}
 def reduce(self,s,e,snaps):
  s=json.loads(canon(s)); c=e['command'];op=c['op']; a=c['args']; snap=snaps[s['frame']]; actor=e['actor']; meta={'actor':actor,'created_at':e['at'],'snapshot':snap['id'],'asof':snap['asof'],'engine':ENGINE,'revision':s['revision']+1}
  require(c['snapshot']==snap['id'] and type(c['rev']) is int and c['rev']==s['revision'],'STALE'); require(actor in ('founder_fixture','mock_ai'),'ACTOR')
  require(op in ('frame','indicator','select','draw','analyze','interpret','revise','hypothesis','object_create','object_update','object_delete','object_undo','object_redo','study_add','study_remove'),'OP_DENIED')
  if actor=='mock_ai':require(op=='interpret','AI_SCOPE')
  def keys(*k):require(set(a)==set(k),'ARG_SCHEMA')
  def rng(v):require(isinstance(v,list) and len(v)==2 and all(type(i) is int for i in v) and 0<=v[0]<v[1]<len(snap['bars']),'BAD_RANGE')
  def ident(v):require(isinstance(v,str) and re.fullmatch('[a-zA-Z0-9_-]{1,50}',v),'BAD_ID')
  if op=='frame':keys('frame');require(a['frame'] in FRAMES and snaps[a['frame']]['bars'],'BAD_FRAME');s['frame']=a['frame'];s['selection']=None
  elif op=='indicator':
   keys('period','add');p=a['period'];require(type(p) is int and 1<=p<=400 and type(a['add']) is bool,'BAD_PERIOD');s['periods']=sorted(set(s['periods']+[p]) if a['add'] else set(s['periods'])-{p})
  elif op=='select':keys('range');rng(a['range']);s['selection']=a['range']
  elif op=='draw':
   keys('id','range');ident(a['id']);rng(a['range']);require(a['id'] not in s['objects'],'DUPLICATE');s['objects'][a['id']]={**meta,'range':a['range'],'kind':'selection','frame':s['frame'],'history':[]}
  elif op=='analyze':
   keys('id','skill');ident(a['id']);require(a['id'] not in s['evidence'],'DUPLICATE');require(s['selection'] is not None,'NO_SELECTION');result=skill(snap,a['skill'],s['selection'],snaps);s['evidence'][a['id']]={**meta,'result':result,'skill':a['skill'],'range':s['selection'],'frame':s['frame']}
  elif op=='interpret':
   keys('id','evidence');ident(a['id']);ev=s['evidence'].get(a['evidence']);require(ev and ev['snapshot']==snap['id'] and a['id'] not in s['objects'],'BAD_EVIDENCE');s['objects'][a['id']]={**meta,'kind':'analysis','frame':s['frame'],'range':ev['range'],'evidence':a['evidence'],'text':'모의 AI: 관측 결과를 기록. 방향 예측 및 매매 판단 없음.','history':[]}
  elif op in ('study_add','study_remove'):
   require(actor=='founder_fixture','STUDY_SCOPE');d=s.setdefault('studies',{})
   if op=='study_add':
    keys('id','spec');ident(a['id']);require(a['id'] not in d and len(d)<studies.MAX_STUDIES,'STUDY_LIMIT');studies.validate(a['spec']);d[a['id']]={**meta,'spec':a['spec']}
   else:
    keys('id');ident(a['id']);require(a['id'] in d,'UNKNOWN_STUDY');del d[a['id']]
  elif op.startswith('object_'):
   self.edit_object(s,op,a,snap,meta,keys,ident)
  elif op=='revise':
   keys('id','text');ob=s['objects'].get(a['id']);require(ob and ob.get('kind')!='drawing' and ob['snapshot']==snap['id'] and isinstance(a['text'],str) and 0<len(a['text'])<=500,'BAD_REVISION');ob['history'].append({'text':ob.get('text',''),'revision':ob['revision'],'actor':ob.get('last_editor',ob['actor']),'at':ob.get('last_edit_at',ob['created_at'])});ob.update(text=a['text'],revision=meta['revision'],last_editor=actor,last_edit_at=e['at'])
  elif op=='hypothesis':
   keys('id','object','text');ident(a['id']);ob=s['objects'].get(a['object']);require(ob and ob['snapshot']==snap['id'] and ob.get('evidence') in s['evidence'] and a['id'] not in s['hypotheses'] and isinstance(a['text'],str) and 0<len(a['text'])<=500,'BAD_HYPOTHESIS');s['hypotheses'][a['id']]={**meta,'object':a['object'],'evidence':ob['evidence'],'text':a['text'],'status':'UNVALIDATED'}
  s['revision']+=1;return s
 def edit_object(self,s,op,a,snap,meta,keys,ident):
  # Semantic drawing coordinates use exact snapshot times and finite prices.
  # History is a projection of append-only events, scoped to a snapshot.
  require(meta['actor']=='founder_fixture','EDITOR_SCOPE')
  history=s.setdefault('drawing_history',{}).setdefault(snap['id'],{'undo':[],'redo':[]})
  objects=s['objects']
  def target(k):
   ident(k);o=objects.get(k);require(o and o.get('kind')=='drawing' and o['snapshot']==snap['id'],'DRAWING_SCOPE');return o
  def geometry(tool,points,style,label):
   require(tool in ('trend','horizontal','channel'),'DRAWING_TOOL')
   count={'trend':2,'horizontal':1,'channel':3}[tool]
   require(isinstance(points,list) and len(points)==count,'DRAWING_POINTS')
   indexes={b['time']:i for i,b in enumerate(snap['bars'])}
   indices=[]
   for p in points:
    require(isinstance(p,dict) and set(p)=={'time','price'} and isinstance(p['time'],str) and p['time'] in indexes and number(p['price']) and 0<p['price']<=1e9,'DRAWING_ANCHOR')
    indices.append(indexes[p['time']])
   require(tool=='horizontal' or indices[0]!=indices[1],'DRAWING_DEGENERATE')
   require(isinstance(style,dict) and set(style)=={'color','width','dash'} and style['color'] in ('blue','gray','red','green') and type(style['width']) is int and style['width'] in (1,2,3) and type(style['dash']) is bool,'DRAWING_STYLE')
   require(isinstance(label,str) and len(label)<=120,'DRAWING_LABEL')
   return {'tool':tool,'points':points,'style':style,'label':label,'range':[min(indices),max(indices)]}
  def apply(k,v):
   if v is None:objects.pop(k,None)
   else:objects[k]=json.loads(canon(v))
  if op in ('object_undo','object_redo'):
   keys();src='undo' if op=='object_undo' else 'redo';dst='redo' if src=='undo' else 'undo'
   require(history[src],'HISTORY_EMPTY')
   item=history[src][-1];expected=item['after'] if src=='undo' else item['before']
   require(objects.get(item['id'])==expected,'HISTORY_CONFLICT')
   apply(item['id'],item['before'] if src=='undo' else item['after'])
   history[dst].append(history[src].pop());return
  if op=='object_create':
   keys('id','tool','points','style','label');k=a['id'];ident(k)
   require(k not in objects and sum(o.get('kind')=='drawing' for o in objects.values())<40,'DRAWING_LIMIT_OR_DUPLICATE')
   before=None;after={**meta,'kind':'drawing','frame':s['frame'],**geometry(a['tool'],a['points'],a['style'],a['label'])}
  elif op=='object_update':
   keys('id','points','style','label');k=a['id'];before=target(k)
   after={**before,**geometry(before['tool'],a['points'],a['style'],a['label']),'revision':meta['revision'],'last_editor':meta['actor'],'last_edit_at':meta['created_at']}
  elif op=='object_delete':
   keys('id');k=a['id'];before=target(k);after=None
  else:raise ValueError('EDITOR_OP')
  require(before!=after,'NO_CHANGE')
  apply(k,after);history['undo'].append({'id':k,'before':before,'after':after})
  history['undo']=history['undo'][-40:];history['redo']=[]
 def apply(self,sid,cmd,actor='founder_fixture'):
  require(isinstance(cmd,dict) and set(cmd)=={'op','args','rev','snapshot'} and isinstance(cmd['args'],dict),'SCHEMA');require(actor in ('founder_fixture','mock_ai'),'ACTOR')
  with self.connect() as db:
   db.execute('BEGIN IMMEDIATE');s,snaps=self._read(db,sid);e={'actor':actor,'at':now(),'command':cmd};n=self.reduce(s,e,snaps);h=sha([s['last_hash'],e]);n['last_hash']=h
   if cmd['op']=='indicator' and len(n['periods'])>len(s['periods']):require(len(n['periods'])<=MAX_SMA_PERIODS,'SMA_RESOURCE_LIMIT')
   projected=self.project(sid,n,snaps)
   require(len(json.dumps(projected,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode())<=MAX_PROJECT_BYTES,'RESPONSE_RESOURCE_LIMIT')
   db.execute('INSERT INTO events VALUES(?,?,?,?)',(sid,n['revision'],canon(e),h))
  return projected
