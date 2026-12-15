import unittest
from operations_board_candidate import project, render
N='2026-12-02T11:34:00+00:00'
W={'id':'fixture','role':'DATA','state':'RUNNING','title':'<script>test</script>','updated_at':N,'environment':'SCENARIO','acceptance':'PENDING'}
S={'environment':'SCENARIO','as_of':N,'covered_roles':['DATA','HQ'],'works':[W]}
class Board(unittest.TestCase):
    def test_missing(self):self.assertTrue(all(x['state']=='UNKNOWN' for x in project(None,N,'LIVE')['rows']))
    def test_scope(self):self.assertEqual(project(S,N,'LIVE')['source_state'],'INVALID')
    def test_partial(self):
        r=project(S,N,'SCENARIO');d={x['role']:x for x in r['rows']};self.assertEqual(d['DATA']['state'],'RUNNING');self.assertEqual(d['HQ']['state'],'NO_OPEN_WORK');self.assertEqual(d['IC']['state'],'UNKNOWN');self.assertFalse(r['source_verified']);self.assertFalse(r['trade_authorized'])
    def test_stale(self):self.assertEqual(project(S,'2026-12-02T11:39:01Z','SCENARIO')['source_state'],'STALE')
    def test_boundary(self):self.assertEqual(project(S,'2026-12-02T11:39:00Z','SCENARIO')['source_state'],'INPUT_ONLY')
    def test_future(self):self.assertEqual(project(S,'2026-12-02T11:33:59Z','SCENARIO')['source_state'],'INVALID')
    def test_dup(self):self.assertEqual(project({**S,'works':[W,W]},N,'SCENARIO')['source_state'],'INVALID')
    def test_mixed(self):self.assertEqual(project({**S,'works':[{**W,'environment':'LIVE'}]},N,'SCENARIO')['source_state'],'INVALID')
    def test_escape(self):self.assertNotIn('<script>',render(project(S,N,'SCENARIO')))
    def test_acceptance(self):self.assertEqual(project({**S,'works':[{**W,'acceptance':'YES'}]},N,'SCENARIO')['source_state'],'INVALID')
    def test_completed(self):
        d=project({**S,'works':[{**W,'state':'COMPLETED'}]},N,'SCENARIO');w=next(x for x in d['rows'] if x['role']=='DATA')['works'][0];self.assertEqual(w['acceptance'],'PENDING');self.assertEqual(next(x for x in d['rows'] if x['role']=='DATA')['state'],'COMPLETED')
if __name__=='__main__':unittest.main()
