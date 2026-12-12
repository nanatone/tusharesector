import unittest

from scripts import analytics_extra


def margin_row(day, exchange, balance_yi):
    balance = balance_yi * 1e8
    return {
        "trade_date": day,
        "exchange_id": exchange,
        "rzye": balance,
        "rzmre": 2e8,
        "rzche": 1e8,
        "rqye": 0.1e8,
        "rzrqye": balance + 0.1e8,
    }


class MarginCoverageTests(unittest.TestCase):
    def test_partial_latest_exchange_day_is_excluded_and_reported(self):
        rows = []
        for day in ("20261208", "20261209", "20261210"):
            rows.extend(margin_row(day, exchange, 100) for exchange in ("SSE", "SZSE", "BSE"))
        rows.append(margin_row("20261211", "SSE", 105))

        result = analytics_extra.build_margin_analysis(
            margin_rows=rows,
            margin_detail_by_day={},
            margin_days_20=["20261208", "20261209", "20261210", "20261211"],
            daily_ohlc_by_day={},
            daily_basic_latest={},
            stock_basic_map={},
            hs300_series=[],
        )

        summary = result["summary"]
        self.assertEqual(summary["margin_date"], "2026-12-10")
        self.assertEqual(summary["latest_source_date"], "2026-12-11")
        self.assertEqual(summary["coverage_status"], "degraded")
        self.assertEqual(summary["missing_exchanges"], ["BSE", "SZSE"])
        self.assertIn("回退至最后完整日 2026-12-10", summary["coverage_note"])
        self.assertEqual(result["series"][-1]["date"], "2026-12-10")
        self.assertAlmostEqual(summary["rzye_yi"], 300.0)

    def test_margin_detail_days_never_run_later_than_complete_market_day(self):
        rows = []
        for day in ("20261209", "20261210"):
            rows.extend(margin_row(day, exchange, 100) for exchange in ("SSE", "SZSE", "BSE"))
        rows.append(margin_row("20261211", "SSE", 105))
        details = {
            "20261210": {"000001.SZ": [1e8, 2e7, 1e7, 0, 0, 0, 0, 1e8]},
            "20261211": {"000001.SZ": [1e8, 9e7, 1e7, 0, 0, 0, 0, 1e8]},
        }

        result = analytics_extra.build_margin_analysis(
            margin_rows=rows,
            margin_detail_by_day=details,
            margin_days_20=["20261209", "20261210", "20261211"],
            daily_ohlc_by_day={},
            daily_basic_latest={},
            stock_basic_map={"000001.SZ": {"name": "平安银行"}},
            hs300_series=[],
        )

        summary = result["summary"]
        self.assertEqual(summary["margin_date"], "2026-12-10")
        self.assertEqual(summary["margin_detail_date"], "2026-12-10")
        self.assertTrue(summary["same_day_comparable"])


if __name__ == "__main__":
    unittest.main()
