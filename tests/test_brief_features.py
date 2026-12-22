"""Regression checks for the closing brief; fixtures describe exchange sessions, not fills."""
import unittest
from scripts import brief_feeds as feeds, closing


class FeedTests(unittest.TestCase):
    def test_sina_flow_is_r0_in_yi_and_requires_matching_close(self):
        rows = [dict(symbol="sz002045", trade="14.81", r0_net="1855848582.39", netamount="0"),
                dict(symbol="sh600101", trade="9.30", r0_net="0"),
                dict(symbol="bj920100", trade="11.00", r0_net="7000")]
        quotes = {"002045.SZ": {"close": 14.81}, "600101.SH": {"close": 9.3},
                  "920100.BJ": {"close": 10.}}
        fn = getattr(feeds, "sina_values", None)
        self.assertIsNotNone(fn)
        self.assertEqual(fn(rows, quotes), {"002045.SZ": 18.5584858239, "600101.SH": 0.})
        self.assertFalse(fn([{**rows[0], "r0_net": "NaN"}], quotes))

    def test_eastmoney_uses_real_zero_and_checks_actual_limit(self):
        pool = [{"c": "000001", "p": 11000, "fbt": 92500, "zbc": 0},
                {"c": "000002", "p": 10500, "fbt": 94331, "zbc": 5}]
        fn = getattr(feeds, "east_seals", None)
        self.assertIsNotNone(fn)
        quotes = {"000001.SZ": {"close": 11}, "000002.SZ": {"close": 11}}
        self.assertEqual(fn(pool, quotes, set(quotes)), {"000001.SZ": {"first": "09:25", "opens": 0}})


class ScreenTests(unittest.TestCase):
    def test_combo_risk_and_separate_money_rankings(self):
        days = list(map(str, range(101)))
        daily = {k: dict(close=10., pct_chg=0., amount=130000., vol=10.) for k in "AB"}
        q = {d: daily for d in days}
        q["100"] = {k: dict(daily[k], pct_chg=-3., close=9.7, vol=25.) for k in "AB"}
        candles = {d: {k: [10., 10., 10., 10., 10., 0., 130000.] for k in "AB"} for d in days}
        candles["100"]["A"] = [10., 10.6, 9.6, 9.7, 10., -3., 130000.]
        info = {k: dict(name=k, industry="软件") for k in "AB"}
        self.assertIn("sina", closing.screens.__code__.co_varnames)
        r, stats = closing.screens(days, candles, q, info, {d:{} for d in days},
                                   {"A": 1., "B": -2.}, sina={"A": -3., "B": 5.})
        self.assertEqual(r["stock_in"][0]["name"], "A")
        self.assertEqual(r["stock_in_sina"][0]["name"], "B")
        self.assertEqual(r["divergence_sina"][0]["ts_code"], "B")
        self.assertEqual(r["industry_in_sina"][0]["sina"], 2.)
        self.assertEqual(r["industry_out"][0]["flow"], -1.)
        self.assertEqual(r["reversal"][0]["risk"], "放量冲高回落")
        self.assertEqual(len(r["combined"]), 1)
        self.assertEqual(stats["sina"], 2)

    def test_chart_distinguishes_intraday_dip_from_close(self):
        fn = getattr(closing, "ma_path", None)
        self.assertIsNotNone(fn)
        days = list(map(str, range(101)))
        prices = [10.] * 101
        q = [[10, 11, 10, 10, 10, 0, 1] for d in days]
        q[-2][2] = 9.5
        plot = fn(days, prices, q, "98")
        self.assertFalse(plot["held_low"])
        self.assertEqual(plot["ma"][-1], 10)
        self.assertEqual(plot["dates"][-1], "100")
        self.assertEqual(len(plot["dates"]), len(plot["price"]))

    def test_ranking_clamps_no_fabricated_theme(self):
        fn = getattr(closing, "tag_stocks", None)
        self.assertIsNotNone(fn)
        rows = [dict(ts_code=c, industry="软件") for c in "ABC"]
        fn({"cross":rows}, {"x":dict(name="甲",members={"A":1}),
                            "y":dict(name="乙",members={"B":2, "A":2})}, ["乙","甲"])
        self.assertEqual(rows[0]["related"][0], "乙")
        self.assertEqual(rows[1]["related"], ["乙"])
        self.assertEqual(rows[2]["related"], [])

    def test_sentiment_change_and_all_promotion_denominators(self):
        days = ["1","2"]
        q = {"1":{"A":[10,11,10,11,10,10,2]}, "2":{"A":[11,12.1,11,12.1,11,10,9]}}
        prices={d:{"A":dict(close=11,pct_chg=10, amount=900000, vol=9)}for d in days}
        _, st = closing.ladder(days, q, prices, {}, {"1":{"A":1},"2":{"A":2}},
                               {"1":{"A":11},"2":{"A":12.1}}, {"A":9.9}, {"涨停池":[]}, {})
        self.assertEqual(st.get("promotion"), 100)
        self.assertEqual(len(st.get("trend",[])), 2)

    def test_aggregation_uses_average_win_over_average_loss(self):
        from scripts import closing
        self.assertTrue(hasattr(closing, "brief_stats"))
        def q(o,c,prev):
            return [o,c,o,c,prev,0,10]
        candles = {"a":{"x":q(10,10,10)}, "b":{"x":q(10,12,12)}, "c":{"x":q(10,9,10)}}
        up = {"b":{"x":11}}
        stats = closing.brief_stats
        self.assertAlmostEqual(stats.trade("x",["b","c"],candles,up), 8.)
        self.assertIsNone(stats.trade("x",["b","c"],candles,{"b":{"x":10}}))
        self.assertIsNone(stats.trade("x",["b","c"],candles,{"b":{}}))
        a={}
        for v in [5.,1.,-2.,0.,None]:
            stats.add(a,v)
        self.assertEqual((a["n"],a["wins"],a["losses"],a["profit"],a["loss"]), (4,2,1,6.,2.))

    def test_cumulative_first_hit_and_frozen_board(self):
        stats = closing.brief_stats
        days = list("0123")
        q = {d: {"A": [10, 12, 9, 9 if d=="2" else 12, 10, 0, 4]} for d in days}
        upper = {d: {"A": 11} for d in days}
        empty = {"groups": {"model":[]}, "hot":{}}
        hit = {"groups":{"model":["A"]}, "hot":{"X":{"name":"概念", "size":1, "members":["A"]}}}
        sessions = dict(zip(days, [empty, hit, hit, empty]))
        base = {"asof":"0", "models":{"model":{"total":0}}, "boards":{}}
        r = stats.advance(base, days, sessions, q, upper)
        self.assertEqual(r["models"]["model"]["total"], 1)
        self.assertEqual(r["models"]["model"]["2"]["wins"], 1)
        self.assertEqual(r["boards"]["X"]["down"], 1)
        self.assertEqual(r["boards"]["X"]["obs"], 1)
        self.assertEqual(r["boards"]["X"]["2"]["n"], 1)
        self.assertEqual(stats.advance(r, days, sessions, q, upper), r)
