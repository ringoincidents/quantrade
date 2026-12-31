import unittest
from wsts_history import START,END,REGIONS,summarize,label
class TestHistory(unittest.TestCase):
    def fixture(self):
        raw={(n,r):(1000+n-START)*(4 if r=="Worldwide" else 1) for n in range(START,END+1) for r in REGIONS}
        ma={(n,r):sum(raw[max(START,n-i),r] for i in range(3))/3 for n in range(START,END+1) for r in REGIONS}
        return raw,ma
    def test_coverage(self):
        r=summarize(*self.fixture())
        self.assertEqual(r["coverage"]["months"],489)
        self.assertEqual(r["reconciliation"]["movingAverageExceptions"],0)
        self.assertEqual(sum(r["phaseCounts"].values()),474)
    def test_bad_world_average(self):
        raw,ma=self.fixture();ma[END,"Worldwide"]+=100
        with self.assertRaises(ValueError): summarize(raw,ma)
    def test_region_mismatch_visible(self):
        raw,ma=self.fixture();raw[START,"Europe"]+=100
        self.assertGreater(summarize(raw,ma)["reconciliation"]["regionalSumExceptions"],0)
    def test_labels(self):
        self.assertEqual(label(START),"1986-01");self.assertEqual(label(END),"2026-09")
if __name__=="__main__": unittest.main()
