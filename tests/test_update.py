from datetime import date, timedelta
import unittest

from scripts.update import build_snapshot, market_summary, recent_trade_days, require_day


class UpdateTests(unittest.TestCase):
    def test_calendar_keeps_the_last_20_open_days(self):
        all_days = [(date(2026, 10, 1) + timedelta(days=i)).strftime("%Y%m%d") for i in range(27)]
        records = [{"cal_date": day, "is_open": int(i % 5 != 0)} for i, day in enumerate(all_days)]
        self.assertEqual(recent_trade_days(records, date(2026, 10, 27)),
                         [row["cal_date"] for row in records if row["is_open"]][-20:])

    def test_market_uses_counts_and_converts_thousand_yuan_to_yi(self):
        rows = [{"pct_chg": 1, "amount": 120000}, {"pct_chg": -2, "amount": 80000},
                {"pct_chg": 0, "amount": 30000}]
        self.assertEqual(market_summary("20261209", rows),
                         {"date": "2026-12-09", "up": 1, "down": 1, "flat": 1, "turnover_yi": 2.3})

    def test_wrong_date_and_duplicate_records_fail(self):
        row = {"trade_date": "20261208", "ts_code": "000001.SZ"}
        with self.assertRaisesRegex(ValueError, "20261209"):
            require_day([row], "daily", "20261209", "ts_code")
        with self.assertRaisesRegex(ValueError, "daily"):
            require_day([row, row], "daily", "20261208", "ts_code")

    def test_board_rankings_compound_returns_and_exclude_incomplete_series(self):
        days = [(date(2026, 11, 1) + timedelta(days=i)).strftime("%Y%m%d") for i in range(20)]
        history = {}
        for i, day in enumerate(days):
            daily = {"date": str(date(2026, 11, 1) + timedelta(days=i)), "up": 1, "down": 1,
                     "flat": 0, "turnover_yi": 1.0}
            series = {"稳定": ("稳定板块", 1), "近来": ("近期板块", -1 if i < 15 else 2)}
            series.update({str(j): (f"样本板块{j}", 0) for j in range(3)})
            if i:
                series["新"] = ("未满20日", 6)
            history[day] = (daily, {category: dict(series) for category in ("行业", "概念", "题材")})
        snapshot = build_snapshot(days, history)
        self.assertEqual(len(snapshot["market"]), 20)
        self.assertEqual(snapshot["trade_date"], "2026-11-20")
        top = snapshot["sectors"]["行业"]
        self.assertEqual(top["by20"][0], {"name": "稳定板块", "return20": 22.02, "return5": 5.1, "up_days": 20})
        self.assertEqual(top["by5"][0]["name"], "近期板块")
        self.assertNotIn("未满20日", [row["name"] for row in top["by5"]])
        history[days[0]][1]["行业"] = {}
        with self.assertRaisesRegex(ValueError, "覆盖不足"):
            build_snapshot(days, history)
        for day in days:
            rotating = {f"{day}-{j}": (f"轮换板块{j}", 2) for j in range(5)}
            history[day][1]["行业"] = {"稳定": ("稳定板块", 1), **rotating}
        with self.assertRaisesRegex(ValueError, "可比板块覆盖不足"):
            build_snapshot(days, history)
