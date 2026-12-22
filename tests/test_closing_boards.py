import unittest

from scripts import analytics


class ClosingBoards(unittest.TestCase):
    def test_multi_day_tag_does_not_hide_a_real_promotion(self):
        days = ['20261215', '20261216', '20261217', '20261218', '20261221']
        a, b, c = '002045.SZ', '000586.SZ', 'A'
        ohlc, upper, rows = {}, {}, []
        for i, d in enumerate(days):
            ohlc[d] = {}
            upper[d] = {}
            for k, up in [(a, i >= 1), (b, 1 <= i <= 3), (c, i in (2, 4))]:
                upper[d][k] = 11
                ohlc[d][k] = [10, 11, 10, 11 if up else 10]
                rows.append(dict(ts_code=k, trade_date=d, tag='10天6板', name=k))
        runs = analytics.closing_boards(days, ohlc, upper)
        self.assertEqual(runs[days[-1]], {a: 4, c: 1})
        pools = analytics.verified_pools(days, {'涨停池': rows}, runs, {}, ohlc)
        metrics, ladder, _ = analytics.compute_limit_metrics(days, pools)
        last = metrics[days[-1]]
        self.assertEqual((last['lb_height'], last['lb_count'], last['limit_up']), (4, 1, 2))
        self.assertEqual(last['rate_3to4'], .5)
        self.assertEqual(last['today_leaders'][0]['ts_code'], a)
        self.assertEqual(len(last['prev_leaders']), 2)
        self.assertEqual(ladder[0]['boards'], 4)
        self.assertIn('10天6板', ladder[0]['tag'])
        self.assertTrue(ladder[0]['strict'])

    def test_missing_ths_entry_and_st_scope(self):
        days = ['1', '2']
        stocks = {'A': {'name': '甲'}, 'B': {'name': '*ST乙'}}
        q = {d: {k: [10, 11, 10, 11, 10, 10] for k in stocks} for d in days}
        runs = analytics.closing_boards(days, q, {d: {'A': 11, 'B': 11} for d in days})
        pools = analytics.verified_pools(days, {'涨停池': [], '炸板池': [dict(ts_code='A', trade_date='2')]}, runs, stocks, q)
        m, _, _ = analytics.compute_limit_metrics(days, pools)
        self.assertEqual(len(runs['2']), 2)
        self.assertEqual((m['2']['limit_up'], m['2']['zhaban'], m['2']['rate_1to2']), (1, 0, 1))
        self.assertEqual(m['2']['today_leaders'][0]['name'], '甲')
