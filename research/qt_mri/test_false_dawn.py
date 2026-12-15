import unittest
from false_dawn import analyze, FEATURES

T = '2026-12-02T10:00:00+00:00'

def fixture(value=1):
    return [dict(feature=f, asset='KOSPI', kind='SYNTHETIC', value=value,
                 ref='fixture:'+f, observed=T, available=T, first_seen=T) for f in FEATURES]

def run(rows):
    return analyze('KOSPI', T, rows, mode='SYNTHETIC')

class FalseDawn(unittest.TestCase):
    def test_bear(self):
        r=run(fixture()); self.assertEqual(len(r['cases']['FALSE_DAWN']['support']),8)
        self.assertEqual(len(r['cases']['RECOVERY']['counter']),4)
    def test_recovery(self):
        a=fixture(-1); a[1]['value']=1; r=run(a)
        self.assertEqual(len(r['cases']['RECOVERY']['support']),5)
    def test_range(self):
        a=fixture(0); a[1]['value']=1
        self.assertEqual(len(run(a)['cases']['RANGE']['support']),5)
    def test_missing(self):
        r=run(fixture()[:-1]); self.assertEqual(r['state'],'BLOCKED_INPUT')
        self.assertIn('earnings_weak',r['cases']['FALSE_DAWN']['unknown'])
    def test_future(self):
        a=fixture(); a[0]['first_seen']='2026-12-02T10:01:00+00:00'
        self.assertEqual(run(a)['rejected']['trend_weak'],'NOT_ASOF')
    def test_stale(self):
        a=fixture(); a[0]['observed']='2026-11-01T10:00:00+00:00'
        self.assertEqual(run(a)['rejected']['trend_weak'],'STALE')
    def test_duplicate(self):
        a=fixture(); self.assertRaises(ValueError,run,a+[a[0]])
    def test_asset(self):
        a=fixture(); a[0]['asset']='QQQ'; self.assertRaises(ValueError,run,a)
    def test_mode(self):
        self.assertRaises(ValueError,analyze,'KOSPI',T,fixture(),mode='LIVE')
    def test_value(self):
        a=fixture(); a[0]['value']=True; self.assertRaises(ValueError,run,a)
    def test_ref(self):
        a=fixture(); a[0]['ref']='unknown'; self.assertRaises(ValueError,run,a)
    def test_naive_time(self):
        a=fixture(); a[0]['observed']='2026-12-02T10:00:00'; self.assertRaises(ValueError,run,a)
    def test_no_authority(self):
        r=run(fixture()); self.assertIsNone(r['forecast_probability'])
        self.assertFalse(r['trade_authorized']); self.assertFalse(r['production_authorized'])
    def test_hash(self):
        a=fixture(); self.assertEqual(run(a)['input_sha'],run(a[::-1])['input_sha'])
        old=run(a)['input_sha']; a[0]['value']=0; self.assertNotEqual(old,run(a)['input_sha'])

if __name__ == '__main__': unittest.main()
