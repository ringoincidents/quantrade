import unittest, math
from semi_lead_lag import parse_csv,smooth,yoy,ratio,diff,table,LAGS,analyze,IDS
class LeadLagTests(unittest.TestCase):
    def test_lag_sign(self):
        x={n:math.sin(n*.47)+math.cos(n*.19) for n in range(400)}
        y={n:x[n-3] for n in range(3,400)}
        t=table(x,y,list(range(20,380)))
        self.assertAlmostEqual(t["correlations"]["3"],1)
        self.assertLess(t["correlations"]["-3"],.9)
    def test_common_sample(self):
        x={n:n*n for n in range(1000,1100)};y=x.copy();del x[1050]
        t=table(x,y,list(range(1010,1090)))
        self.assertEqual(t["missing"],len(LAGS))
        self.assertEqual(t["n"],75)
    def test_exact_periods(self):
        self.assertEqual(smooth({1:1,3:3,4:4,5:5}),{5:4})
        self.assertEqual(diff({1:1,3:3}),{})
        self.assertEqual(yoy({1:100,13:110},True),{13:10})
        self.assertAlmostEqual(yoy({1:100,13:110})[13],10)
    def test_ratio(self):
        self.assertEqual(ratio({1:2,2:4},{1:4,2:0,3:1}),{1:.5})
    def test_csv(self):
        b=b"observation_date,IPG3344S_20261124\n2001-01-01,10\n2001-02-01,.\n"
        data,missing=parse_csv(b,"IPG3344S");self.assertEqual(data,{2001*12:10});self.assertEqual(missing,1)
        with self.assertRaises(ValueError):parse_csv(b.replace(b"20261124",b"20261125"),"IPG3344S")
        with self.assertRaises(ValueError):parse_csv(b+b"2001-01-01,11\n","IPG3344S")
    def test_constant_and_small(self):
        t=table({n:1 for n in range(100)},{n:n for n in range(100)},list(range(10,90)))
        self.assertTrue(all(v is None for v in t["correlations"].values()))
    def test_analysis_shape(self):
        x={n:100+math.sin(n*.2)+n%7 for n in range(2001*12,2026*12+9)}
        r=analyze({i:x for i in IDS},{(n,"Worldwide"):v for n,v in x.items()})
        self.assertEqual(len(r),7)
        self.assertEqual(set(r["IPG3344S"]["growth"]),{"full","early","late","ex2020_21"})
if __name__=="__main__":unittest.main()
