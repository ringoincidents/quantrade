import copy
import unittest
from decimal import Decimal
from normalized_earnings import normalize


def fixture():
    rows = []
    for year, profit in zip(range(2021, 2026), ('1000', '2000', '3000', '4000', '5000')):
        rows.append(dict(asset_id='KRX:005930', currency='KRW', basis='PARENT_CONSOLIDATED_ANNUAL', period_end=f'{year}-12-31', available_date=f'{year+1}-03-20', filing_ref=str(year), parent_profit_krw=profit, after_tax_parent_nonrecurring_items=[], adjustment_review_ref='synthetic', owner_cash_bridge=dict(basis='PARENT_OWNER_CASH_BEFORE_DISTRIBUTIONS', source_ref='synthetic', consolidated_cfo_krw='4000', maintenance_tangible_capex_krw='1000', maintenance_intangible_capex_krw='300', nonparent_net_cash_krw='200', nonrecurring_cash_effect_krw='100')))
    shares = dict(asset_id='KRX:005930', date='2025-12-31', available_date='2026-03-20', source_ref='synthetic', basis='OUTSTANDING_EXCLUDING_TREASURY', common=90, preferred=10)
    rights = dict(asset_id='KRX:005930', effective_date='2021-01-01', available_date='2021-01-01', source_ref='synthetic', model='PARTICIPATING_EQUAL_RESIDUAL_FIXED_EXTRA', extra_annual_krw_per_preferred_share='10')
    return dict(asset_id='KRX:005930', as_of='2026-03-21', annual_rows=rows, share_reference=shares, rights=rights)


class TestNormalized(unittest.TestCase):
    def test_median_and_allocation(self):
        out = normalize(**fixture())
        self.assertEqual(out['normalized_parent_earnings_krw'], '3000')
        self.assertEqual(out['normalized_owner_cash_proxy_krw'], '2400')
        for key, total in [('normalized_earnings_per_reference_share', 3000), ('owner_cash_per_reference_share', 2400)]:
            c, p = (Decimal(out[key][k]) for k in ('common', 'preferred'))
            self.assertEqual(c*90+p*10, total)
            self.assertEqual(p-c, 10)
        for k in ('source_verified', 'cycle_coverage_verified', 'valuation_authorized', 'decision_authorized', 'order_authorized', 'independent_review'):
            self.assertFalse(out[k])
        self.assertIsNone(out['reported_eps'])
        self.assertIsNone(out['fair_value'])
    def test_signed_adjustments(self):
        f=fixture(); f['annual_rows'][2]['after_tax_parent_nonrecurring_items']=[dict(item_id='gain', source_ref='synthetic', basis='AFTER_TAX_PARENT_ATTRIBUTED', signed_effect_krw='500'),dict(item_id='loss', source_ref='synthetic', basis='AFTER_TAX_PARENT_ATTRIBUTED', signed_effect_krw='-100')]
        self.assertEqual(normalize(**f)['normalized_parent_earnings_krw'],'2600')
    def test_missing_cash(self):
        f=fixture(); del f['annual_rows'][0]['owner_cash_bridge']; o=normalize(**f); self.assertIsNone(o['owner_cash_per_reference_share']); self.assertIn('INCOMPLETE_OWNER_CASH_BRIDGE',o['blockers'])
    def test_missing_rights(self):
        f=fixture(); f['rights']=None; self.assertIsNone(normalize(**f)['normalized_earnings_per_reference_share'])
    def test_unsupported_rights(self):
        f=fixture(); f['rights']['model']='UNKNOWN'; self.assertIn('UNSUPPORTED_CLASS_RIGHTS',normalize(**f)['blockers'])
    def test_loss_no_priority(self):
        f=fixture(); f['rights']['extra_annual_krw_per_preferred_share']='0'
        for row in f['annual_rows']: row['parent_profit_krw']='-100'
        self.assertEqual(normalize(**f)['normalized_earnings_per_reference_share']['common'],'-1')
    def test_loss_with_priority(self):
        f=fixture()
        for row in f['annual_rows']: row['parent_profit_krw']='-100'
        o=normalize(**f); self.assertIsNone(o['normalized_earnings_per_reference_share']); self.assertIn('UNSUPPORTED_PRIORITY_WATERFALL',o['blockers'])
    def test_reject_invalid(self):
        cases=[('as_of','2026-03-20'),('asset_id','US:AAPL')]
        for k,v in cases:
            with self.subTest(k=k):
                f=fixture(); f[k]=v
                with self.assertRaises(ValueError): normalize(**f)
        for k,v in [('parent_profit_krw',True),('parent_profit_krw','NaN'),('currency','USD'),('period_end','2024-12-31'),('filing_ref','2021'),('basis','GROUP')]:
            with self.subTest(k=k,v=v):
                f=fixture(); f['annual_rows'][2][k]=v
                with self.assertRaises(ValueError): normalize(**f)
        for k,v in [('common',True),('preferred',0),('available_date','2026-03-21'),('date','2024-12-31')]:
            with self.subTest(k=k):
                f=fixture(); f['share_reference'][k]=v
                with self.assertRaises(ValueError): normalize(**f)
    def test_duplicate_adjustment(self):
        f=fixture(); a=dict(item_id='x',source_ref='synthetic',basis='AFTER_TAX_PARENT_ATTRIBUTED',signed_effect_krw='1'); f['annual_rows'][0]['after_tax_parent_nonrecurring_items']=[a,copy.deepcopy(a)]
        with self.assertRaises(ValueError): normalize(**f)
    def test_negative_capex(self):
        f=fixture(); f['annual_rows'][0]['owner_cash_bridge']['maintenance_intangible_capex_krw']='-1'
        with self.assertRaises(ValueError): normalize(**f)

if __name__ == '__main__': unittest.main()
