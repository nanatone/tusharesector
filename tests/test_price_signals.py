import unittest
from datetime import date, timedelta

from scripts import price_signals


DAYS = [(date(2026, 4, 6) + timedelta(days=i)).strftime("%Y%m%d") for i in range(91)]


def quote(close=10, prev=10, *, high=None, amount=150_000):
    return [close, close if high is None else high, min(close, prev), close, prev,
            (close / prev - 1) * 100, amount]


def fixtures():
    stocks = {code: {"name": code, "industry": "测试行业"} for code in
              ["连涨", "已涨停", "缺涨停价", "停牌", "五日达标", "十日达标", "ST股票"]}
    by_day = {d: {c: quote() for c in stocks} for d in DAYS}
    limits = {d: {c: 99 for c in stocks} for d in DAYS[-10:]}
    return by_day, limits, stocks


def rises(series, code, changes):
    close = 10
    for d, change in zip(DAYS[-len(changes):], changes):
        prev, close = close, close * (1 + change / 100)
        series[d][code] = quote(close, prev)


class PriceSignalsTests(unittest.TestCase):
    def test_daily_limits_calendar_and_both_momentum_windows(self):
        by_day, limits, stocks = fixtures()
        for code in ["连涨", "已涨停", "缺涨停价", "停牌", "ST股票"]:
            rises(by_day, code, [1, 1, 1, 1, 1])
        limits[DAYS[-3]]["已涨停"] = by_day[DAYS[-3]]["已涨停"][3]
        del limits[DAYS[-2]]["缺涨停价"]
        del by_day[DAYS[-2]]["停牌"]
        rises(by_day, "五日达标", [1, 1, -0.5, 1, 1])
        rises(by_day, "十日达标", [2, 2, 2, 2, 1, -0.3, 1, -0.3, 1, -0.3])
        data = price_signals.build(DAYS, by_day, {}, limits, stocks)["steady"]
        by_stock = {r["ts_code"]: r for r in data["items"]}
        self.assertEqual(set(by_stock), {"连涨", "五日达标", "十日达标"})
        self.assertEqual(by_stock["连涨"]["streak"], 5)
        self.assertEqual([p["days"] for p in by_stock["五日达标"]["windows"]], [5])
        self.assertEqual([p["days"] for p in by_stock["十日达标"]["windows"]], [10])
        self.assertEqual(data["unchecked_count"], 1)

    def test_momentum_limits_peak_to_close_drawdown_and_previous_liquidity(self):
        by_day, limits, stocks = fixtures()
        rises(by_day, "连涨", [5.01, 1, 1, 1, 1])
        rises(by_day, "五日达标", [2, 2, -2.6, 2, 2])
        rises(by_day, "十日达标", [1, 1, 1, 1, 1])
        for day in DAYS[-6:-1]:
            by_day[day]["十日达标"][6] = 49_999
        data = price_signals.build(DAYS, by_day, {}, limits, stocks)["steady"]
        self.assertEqual(data["items"], [])

    def test_pressure_needs_three_independent_trials_and_separates_intraday_high(self):
        by_day, _, _ = fixtures()
        names = {c: {"name": c} for c in ["收盘突破", "盘中越线", "已经突破", "两次", "并列高点", "无回落"]}
        for d in DAYS:
            by_day[d] = {c: quote(9, 9, high=9.1) for c in names}
        for i, high in [(10, 10.0), (28, 10.2), (61, 10.1)]:
            for r in by_day[DAYS[i]].values():
                r[1] = high
        by_day[DAYS[61]]["两次"][1] = 9.1
        by_day[DAYS[62]]["并列高点"][1] = 10.1
        by_day[DAYS[47]]["已经突破"] = quote(10.11, 9, high=10.11)
        by_day[DAYS[48]]["已经突破"][4] = 10.11
        for i in range(11, 28):
            by_day[DAYS[i]]["无回落"] = quote(9.8, 9.8, high=9.9)
        by_day[DAYS[11]]["无回落"][4] = 9
        by_day[DAYS[28]]["无回落"][4] = 9.8
        for c in names:
            by_day[DAYS[-1]][c] = quote(10.3 if c != "盘中越线" else 10.0, 9, high=10.4)
        vols = {d: {c: 500 if d == DAYS[-1] else 200 for c in names} for d in DAYS[-6:]}
        data = price_signals.build(DAYS, by_day, vols, {}, names)["resistance"]
        rows = {r["ts_code"]: r for r in data["items"]}
        self.assertEqual(set(rows), {"收盘突破", "盘中越线"})
        self.assertEqual(rows["收盘突破"]["status"], "close")
        self.assertEqual(rows["盘中越线"]["status"], "intraday")
        self.assertEqual(rows["收盘突破"]["level"], 10.10)
        self.assertEqual(rows["收盘突破"]["volume_ratio"], 2.5)
        self.assertEqual(rows["收盘突破"]["trials"], [[DAYS[i], round(by_day[DAYS[i]]["收盘突破"][1], 3)] for i in (10, 28, 61)])

    def test_ex_right_reference_puts_old_peaks_in_current_price_units(self):
        by_day = {}
        for i, d in enumerate(DAYS):
            close = 18 if i < 40 else 9
            high = {10: 20, 28: 20.4, 61: 10.1}.get(i, close)
            by_day[d] = {"000001.SZ": quote(close, close, high=high)}
        by_day[DAYS[-1]]["000001.SZ"] = quote(10.3, 9, high=10.4)
        data = price_signals.build(DAYS, by_day, {}, {}, {"000001.SZ": {"name": "除权样例"}})
        row, = data["resistance"]["items"]
        self.assertEqual((row["level"], row["distance_pct"]), (10.1, 1.98))
        self.assertEqual([t[1] for t in row["trials"]], [10.0, 10.2, 10.1])
