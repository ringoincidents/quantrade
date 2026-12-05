import unittest,tempfile,sqlite3,copy
from engine import Store
class DrawingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=self.tmp.name+'/db';self.store=Store(self.path);self.sid=self.store.create();self.d=self.store.read(self.sid)
 def cmd(self,op,args,actor='founder_fixture'):
  d=self.d;self.d=self.store.apply(self.sid,{'op':op,'args':args,'rev':d['state']['revision'],'snapshot':d['snapshot']['id']},actor);return self.d
 def point(self,i,p=125):return {'time':self.d['snapshot']['bars'][i]['time'],'price':p}
 def create(self,tool='trend',id='t'):
  pts={'trend':[self.point(1100),self.point(1150,130)],'horizontal':[self.point(1100)],'channel':[self.point(1100),self.point(1150,130),self.point(1130,140)]}[tool]
  return self.cmd('object_create',{'id':id,'tool':tool,'points':pts,'style':{'color':'blue','width':2,'dash':False},'label':'연구'})
 def test_create_update_delete_undo_redo_restart(self):
  self.create();o=copy.deepcopy(self.d['state']['objects']['t']);a={'id':'t','points':[self.point(1101),self.point(1151,135)],'style':{'color':'red','width':3,'dash':True},'label':'수정'}
  self.cmd('object_update',a);edited=copy.deepcopy(self.d['state']['objects']['t']);self.assertEqual(edited['points'],a['points'])
  self.cmd('object_delete',{'id':'t'});self.assertNotIn('t',self.d['state']['objects'])
  self.cmd('object_undo',{});self.assertEqual(self.d['state']['objects']['t'],edited)
  self.cmd('object_undo',{});self.assertEqual(self.d['state']['objects']['t'],o)
  self.cmd('object_redo',{});self.assertEqual(self.d['state']['objects']['t'],edited)
  self.assertEqual(Store(self.path).read(self.sid),self.d)
  self.assertEqual(self.d['state']['revision'],6)
 def test_scope_and_legacy(self):
  self.cmd('select',{'range':[100,101]});self.cmd('draw',{'id':'legacy','range':[100,101]})
  with self.assertRaisesRegex(ValueError,'DRAWING_SCOPE'):self.cmd('object_delete',{'id':'legacy'})
  self.create('channel');self.cmd('frame',{'frame':'W'})
  with self.assertRaisesRegex(ValueError,'DRAWING_SCOPE'):self.cmd('object_delete',{'id':'t'})
  with self.assertRaisesRegex(ValueError,'HISTORY_EMPTY'):self.cmd('object_undo',{})
  self.cmd('frame',{'frame':'D'});self.cmd('object_undo',{});self.assertNotIn('t',self.d['state']['objects']);self.assertIn('legacy',self.d['state']['objects'])
 def test_validation_and_ai(self):
  self.create('horizontal')
  a={'id':'t','points':[{'time':'future','price':1}],'style':{'color':'blue','width':1,'dash':False},'label':''}
  with self.assertRaisesRegex(ValueError,'DRAWING_ANCHOR'):self.cmd('object_update',a)
  with self.assertRaisesRegex(ValueError,'AI_SCOPE'):self.cmd('object_delete',{'id':'t'},'mock_ai')
  with self.assertRaisesRegex(ValueError,'BAD_REVISION'):self.cmd('revise',{'id':'t','text':'wrong path'})
  self.assertEqual(self.d['state']['revision'],1)
 def test_redo_branch(self):
  self.create();self.cmd('object_undo',{});self.create('horizontal','other')
  with self.assertRaisesRegex(ValueError,'HISTORY_EMPTY'):self.cmd('object_redo',{})
  self.assertFalse(self.d['order_authorized']);self.assertFalse(self.d['external_ai_authorized'])
 def test_legacy_replay(self):
  self.cmd('indicator',{'period':25,'add':True});self.cmd('select',{'range':[100,110]});self.assertEqual(Store(self.path).read(self.sid),self.d)
  self.assertNotIn('drawing_history',self.d['state'])
  self.assertEqual(self.d['editor']['schema'],'qt.semantic-drawing.v1')
