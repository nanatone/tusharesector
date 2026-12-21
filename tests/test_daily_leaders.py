import unittest

from scripts import daily_leaders


DAYS = ["20261210", "20261211", "20261214", "20261215", "20261216", "20261217",
        "20261218", "20261221"]


def fixtures():
    concepts = {}
    prices = {day: {} for day in DAYS}
    limits = {}
    for board in "ABCDEFG":
        members = {board + str(i): board + str(i) for i in range(5)}
        concepts[board] = {"name": "概念" + board, "members": members}
        for i, code in enumerate(members):
            limits[code] = 11
            for day in DAYS:
                prices[day][code] = dict(pct_chg=0, close=10, vol=100, amount=100 + i)
    return concepts, prices, limits


class DailyLeadersTests(unittest.TestCase):
    def test_weighted_percentiles_and_amount_order(self):
        concepts, prices, limits = fixtures()
        for i in range(5):
            prices[DAYS[-2]]["A" + str(i)]["pct_chg"] = 10
            prices[DAYS[-1]]["A" + str(i)].update(pct_chg=2, vol=50)
            prices[DAYS[-1]]["B" + str(i)].update(pct_chg=1, vol=150)
        prices[DAYS[-1]]["A0"].update(pct_chg=10, close=11)
        # A wins day, 5d and limits, ties breadth (75th pct), loses volume (50th).
        data = daily_leaders.build(DAYS, prices, lambda d: ({"A": concepts["A"], "B": concepts["B"]}, limits))
        a, b = data["top"]
        self.assertEqual((a["code"], a["score"], b["score"]), ("A", 87.5, 62.5))
        self.assertEqual((a["pct"], a["return5"], a["up_pct"], a["volume_ratio"], a["limit_count"]),
                         (3.6, 13.96, 100, 0.5, 1))
        self.assertEqual([r["code"] for r in a["members"][:3]], ["A4", "A3", "A2"])

    def test_minimum_size_breadth_and_positive_move(self):
        concepts, prices, limits = fixtures()
        for k in "ABCD":
            for i, pct in enumerate(dict(A=[10, 10, -1, -1, -1], B=[1, 1, 1, -2, -2],
                                         C=[1, 1, 1, 1, 1], D=[1, 1, 1, 0, 0])[k]):
                prices[DAYS[-1]][k + str(i)]["pct_chg"] = pct
        del prices[DAYS[-1]]["C4"]
        data = daily_leaders.build(DAYS, prices, lambda d: (concepts, limits))
        self.assertEqual([r["code"] for r in data["top"]], ["D"])
        self.assertEqual(data["ranked_count"], 6)

    def test_two_sessions_reentry_exit_and_repeat_refresh(self):
        concepts, prices, limits = fixtures()
        for day, strong in zip(DAYS[-3:], ("ABCDEF", "BCDEF", "ACDEG")):
            for code, quote in prices[day].items():
                quote["pct_chg"] = 10 - (ord(code[0]) - ord("A")) if code[0] in strong else -1
        data = daily_leaders.build(DAYS, prices, lambda d: (concepts, limits))
        self.assertEqual(len(data["top"]), 5)
        by_code = {r["code"]: r for r in data["top"] + data["tracking"]}
        self.assertEqual(by_code["A"]["status"], "重回前五")
        self.assertEqual(by_code["C"]["status"], "连续上榜")
        self.assertEqual(by_code["G"]["status"], "新上榜")
        self.assertEqual(by_code["B"]["pct"], -1)
        self.assertEqual(by_code["B"]["prior_ranks"], [2, 1])
        self.assertEqual({r["code"] for r in data["tracking"]}, {"B", "F"})
        # Same-day refresh must reuse just the two previous sessions.
        updated = daily_leaders.build(DAYS, prices, {DAYS[-1]: (concepts, limits)}.__getitem__, data["history"])
        self.assertEqual(updated, data)

    def test_no_future_or_stale_members_when_prior_leader_disappears(self):
        concepts, prices, limits = fixtures()
        for row in prices[DAYS[5]].values():
            row["pct_chg"] = 1
        def inputs(day):
            return ({"A": concepts["A"]} if day == DAYS[5] else {"B": concepts["B"]}, limits)
        data = daily_leaders.build(DAYS, prices, inputs, {"20261216": [], "20261222": []})
        self.assertEqual(data["top"], [])
        self.assertEqual(list(data["history"]), DAYS[-3:])
        self.assertEqual(data["tracking"][0]["status"], "数据不足")
        self.assertEqual(data["tracking"][0]["members"], [])

    def test_prior_positions_include_near_misses_and_exclude_technical_lists(self):
        concepts, prices, limits = fixtures()
        concepts["G"]["name"] = "最近多板"
        for day in DAYS[-3:]:
            for s, q in prices[day].items():
                q["pct_chg"] = (ord(s[0]) - 64) if day == DAYS[-1] else (71 - ord(s[0]))
        data = daily_leaders.build(DAYS, prices, lambda d: (concepts, limits))
        self.assertEqual(data["ranked_count"], 6)
        self.assertEqual(data["top"][0]["code"], "F")
        self.assertEqual(data["top"][0]["prior_ranks"], [6, 6])
        self.assertEqual(data["top"][0]["status"], "新上榜")

    def test_member_pages_are_deduplicated_and_incomplete_boards_reloaded(self):
        from scripts.update import load_leader_inputs
        day = DAYS[-1]
        boards = [dict(ts_code=k, name="概念" + k, idx_type="概念板块", up_num=4, down_num=1) for k in "AB"]
        def read(token, endpoint, fields, **params):
            if endpoint == "stk_limit":
                return [dict(ts_code=s, trade_date=day, up_limit=11) for s in "01234"]
            if endpoint == "dc_member":
                board = params.get("ts_code")
                sample = [(board, s) for s in "01234"] if board else [(k, s) for k in "AB" for s in "012340"]
                return [dict(ts_code=k, trade_date=day, con_code=s, name="股" + s)
                        for k, s in sample if board or (k, s) != ("B", "4")]
            self.fail(endpoint)
        concepts, limits = load_leader_inputs("", day, boards, read)
        self.assertEqual(concepts["A"]["members"], concepts["B"]["members"])
        self.assertEqual(concepts["B"]["members"]["4"], "股4")
        self.assertEqual(limits["4"], 11)

    def test_missing_limit_feed_is_not_zero_limit_ups(self):
        concepts, prices, _ = fixtures()
        with self.assertRaisesRegex(ValueError, "涨停价"):
            daily_leaders.build(DAYS, prices, lambda d: (concepts, {}))
