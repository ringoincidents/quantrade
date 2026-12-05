import unittest,tempfile,copy,sqlite3,concurrent.futures
from contextlib import closing
from engine import *
class Test(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.path=self.tmp.name+'/session.db';self.store=Store(self.path);self.sid=self.store.create();self.d=self.store.read(self.sid)
 def tearDown(self):self.tmp.cleanup()
 def cmd(self,op,args,actor='founder_fixture'):
  self.d=self.store.apply(self.sid,{'op':op,'args':args,'rev':self.d['state']['revision'],'snapshot':self.d['snapshot']['id']},actor);return self.d
 def select(self):self.cmd('select',{'range':[1100,1150]})
 def pipeline(self):
  self.select();self.cmd('draw',{'id':'h','range':[1100,1150]});self.cmd('analyze',{'id':'e','skill':'ma_geometry'});self.cmd('interpret',{'id':'a','evidence':'e'},'mock_ai');self.cmd('revise',{'id':'a','text':'반론'});self.cmd('hypothesis',{'id':'g','object':'a','text':'검증 필요'})
 def test_pipeline_restart(self):
  self.pipeline();self.assertEqual(self.d,Store(self.path).read(self.sid));self.assertEqual(self.d['state']['revision'],6);self.assertEqual(self.d['state']['hypotheses']['g']['status'],'UNVALIDATED')
 def test_history(self):
  self.pipeline();self.cmd('revise',{'id':'a','text':'두 번째'});h=self.d['state']['objects']['a']['history'];self.assertEqual(h[-1]['actor'],'founder_fixture');self.assertEqual(h[-1]['text'],'반론')
 def test_future_mutation(self):
  r=fixture();t=r[500]['available'];a=snapshot(r,t);r[501]['close']=999999;self.assertEqual(a,snapshot(r,t));self.assertEqual(series(a,[20]),series(snapshot(r,t),[20]))
 def test_prefix_no_repaint(self):
  r=fixture();a=snapshot(r,r[500]['available']);b=snapshot(r,r[800]['available']);self.assertEqual(series(a,[20])['20'],series(b,[20])['20'][:501]);self.assertEqual(ma_geometry([v['close'] for v in a['bars']])['width'],ma_geometry([v['close'] for v in b['bars']])['width'][:501])
 def test_warmup(self):self.assertEqual(self.d['series']['200'][:199],[None]*199)
 def test_sma_oracle(self):
  p=[b['close'] for b in self.d['snapshot']['bars']];self.assertAlmostEqual(self.d['series']['20'][-1],sum(p[-20:])/20,places=10)
 def test_incomplete(self):
  r=fixture();r[500]['complete']=False
  with self.assertRaisesRegex(ValueError,'MISSING'):snapshot(r,r[500]['available'])
 def test_not_yet_published(self):
  r=fixture();self.assertEqual(len(snapshot(r,r[500]['time'])['bars']),500)
 def test_missing(self):
  r=fixture();del r[99]
  with self.assertRaisesRegex(ValueError,'MISSING'):snapshot(r,r[-1]['available'])
 def test_no_adjustment(self):
  r=fixture()
  with self.assertRaisesRegex(ValueError,'BASIS'):snapshot(r,r[-1]['available'],basis='ADJUSTED')
 def test_closed_frames(self):
  r=fixture();t=r[500]['available'];s=snapshot(r,t,'M');self.assertTrue(all(dt(v['available'])<=dt(t) for v in s['bars']));self.assertEqual(s['bars'][-1]['time'][:7],'2023-04')
 def test_stale(self):
  c={'op':'select','args':{'range':[1,2]},'rev':0,'snapshot':self.d['snapshot']['id']};self.store.apply(self.sid,c)
  with self.assertRaisesRegex(ValueError,'STALE'):self.store.apply(self.sid,c)
 def test_concurrent(self):
  c={'op':'select','args':{'range':[1,2]},'rev':0,'snapshot':self.d['snapshot']['id']}
  def f(_):
   try:self.store.apply(self.sid,c);return 'OK'
   except ValueError as e:return str(e)
  with concurrent.futures.ThreadPoolExecutor(2) as e:self.assertCountEqual(list(e.map(f,[1,2])),['OK','STALE'])
 def test_wrong_snapshot(self):
  with self.assertRaisesRegex(ValueError,'STALE'):self.store.apply(self.sid,{'op':'select','args':{'range':[1,2]},'rev':0,'snapshot':'bad'})
 def test_ai_permission(self):
  with self.assertRaisesRegex(ValueError,'AI_SCOPE'):self.cmd('select',{'range':[1,2]},'mock_ai')
 def test_order_denied(self):
  with self.assertRaisesRegex(ValueError,'OP_DENIED'):self.cmd('buy',{})
 def test_schema(self):
  with self.assertRaisesRegex(ValueError,'ARG_SCHEMA'):self.cmd('indicator',{'period':20,'add':True,'code':'exec'})
 def test_out_of_range(self):
  with self.assertRaisesRegex(ValueError,'BAD_RANGE'):self.cmd('select',{'range':[0,1201]})
 def test_frame_switch(self):
  self.select();self.cmd('frame',{'frame':'W'});self.assertIsNone(self.d['state']['selection']);self.assertEqual(self.d['snapshot']['frame'],'W')
 def test_indicator(self):self.cmd('indicator',{'period':25,'add':True});self.assertIn('25',self.d['series']);self.cmd('indicator',{'period':25,'add':False});self.assertNotIn('25',self.d['series'])
 def test_similarity(self):
  self.select();self.cmd('analyze',{'id':'e','skill':'similarity'});m=self.d['state']['evidence']['e']['result']['matches'];self.assertTrue(m and all(x['time']<self.d['snapshot']['bars'][1130]['time'] for x in m))
 def test_multi_cutoff(self):
  self.select();self.cmd('analyze',{'id':'e','skill':'multiframe'});r=self.d['state']['evidence']['e']['result'];self.assertEqual(r['D']['count'],1151);self.assertEqual(r['D']['asof'],self.d['snapshot']['bars'][1150]['available'])
 def test_mock_absent(self):
  self.select();self.cmd('analyze',{'id':'e','skill':'ma_geometry'});self.assertEqual(self.d['state']['revision'],2);self.assertTrue(self.d['state']['evidence']);self.assertFalse(self.d['state']['hypotheses'])
 def test_tamper(self):
  self.select();
  with closing(sqlite3.connect(self.path)) as db:
   with db:db.execute("UPDATE events SET hash='bad'")
  with self.assertRaisesRegex(ValueError,'EVENT_TAMPER'):self.store.read(self.sid)
 def test_route(self):
  self.assertEqual(route('이평선 밀집도 분석')['route'],'SKILL');self.assertEqual(route('20일 이동평균선 표시')['route'],'RULE');self.assertEqual(route('매수 주문')['route'],'BLOCK');self.assertEqual(route('어떤 기업이 좋아?')['route'],'REVIEW_REQUIRED')
 def test_legacy_engine_rejected(self):
  with closing(sqlite3.connect(self.path)) as db:
   with db:
    snaps=json.loads(db.execute('SELECT snapshots FROM sessions WHERE id=?',(self.sid,)).fetchone()[0]);snap=snaps['D'];snap['engine']='legacy';snap['id']=sha({k:v for k,v in snap.items() if k!='id'});db.execute('UPDATE sessions SET snapshots=? WHERE id=?',(canon(snaps),self.sid))
  with self.assertRaisesRegex(ValueError,'LEGACY_SESSION'):self.store.read(self.sid)
 def test_native_spec(self):
  self.assertEqual(self.d['chart']['renderer_contract'],'quantrade_chart_v1');self.assertEqual(self.d['chart']['overlays'],self.d['series']);self.assertEqual(self.d['snapshot']['engine'],LIBRARY_VERSION);self.assertFalse(self.d['external_ai_authorized'])
if __name__=='__main__':unittest.main(verbosity=2)
