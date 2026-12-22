import unittest
from scripts import closing as c


class BriefTests(unittest.TestCase):
    def test_pullback_needs_a_held_line_and_both_volume_tests(self):
        prices = [10.] * 94 + [10.6, 11, 12, 11.1, 10.6, 10.25, 10.9]
        days = [str(j) for j in range(101)]
        hit = c.pullback(days, prices, 10.2, 6.34, 1.1, 1.3)
        self.assertEqual(hit['cross_date'], '94')
        self.assertIsNone(c.pullback(days, prices, 10.2, 6.34, .9, 1.3))
        self.assertIsNone(c.pullback(days, prices, 10.2, 6.34, 1.1, .9))
        prices[-2] = 9.8
        self.assertIsNone(c.pullback(days, prices, 10.2, 6.34, 1.1, 1.3))

    def test_group_coverage_excludes_missing_flow_not_zero(self):
        self.assertIsNone(c.net_flow('ABCDE', dict(A=1, B=1, C=1)))
        self.assertEqual(c.net_flow('ABCDE', dict(A=1, B=1, C=1, E=0)), 3.)

    def test_review_freezes_constituents_and_keeps_unavailable_opens_out(self):
        q = {'a': [10, 11, 10, 11, 10, 10, 100], 'b': [11, 11, 11, 11, 10, 10, 200]}
        r = c.outcome(['a', 'b', 'c'], ['2'], {'2': q}, {'2': {'a': 11, 'b': 11}})
        self.assertEqual((r['count'], r['up'], r['mean'], r['tradable']), (2, 2, 10., 1))
        self.assertEqual(r['open_mean'], 10)
        self.assertEqual(r['excess'], 0)

    def test_quote_times_are_bound_to_signal_day(self):
        from scripts.brief_feeds import minutes
        days = [{'date':'20261222','data':['0930 56.2']},
                {'date':'20261221','data':['0930 56.1','1430 59','1500 60']}]
        self.assertEqual(minutes(days, '20261221')['last30'], 1.69)
        self.assertIsNone(minutes(days, '20261218'))

    def test_option_reprices_call_and_put(self):
        from scripts.brief_feeds import option_price, implied
        for cp in (1, -1):
            p = option_price(3969, 3950, 25/365, .16, cp)
            self.assertAlmostEqual(implied(p, 3969, 3950, 25/365, cp), 16., places=4)
            self.assertIsNone(implied(0, 3969, 3950, 25/365, cp))
