import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from scripts import update, analytics, analytics_extra

class DataRepairs(unittest.TestCase):
    def test_page_until_empty_including_partial_pages(self):
        rows = [{"a": str(i)} for i in range(5)]
        def mock(token, ep, fields, **p):
            return rows[p["offset"]:p["offset"]+2]
        with patch.object(update, "query", side_effect=mock):
            self.assertEqual(update.query_all_pages("x", "cashflow_vip", "a", period="20251231"), rows)

    def test_missing_intermediate_share_day_never_becomes_one_day(self):
        code = analytics.CORE_ETFS[0][0]
        days = [f"202612{i:02}" for i in range(1,8)]
        shares = {days[1]:{code:100}, days[6]:{code:105}}
        values, date = update._compute_etf_share_changes(shares, days)
        self.assertEqual(date, days[6])
        self.assertIsNone(values[code]["share_1d_pct"])
        self.assertAlmostEqual(values[code]["share_5d_pct"], 5)
        shares = {days[0]:{code:102}, days[4]:{code:103}, days[5]:{code:104}}
        values,date=update._compute_etf_share_changes(shares, days)
        self.assertEqual(date,days[5])
        self.assertAlmostEqual(values[code]["share_1d_pct"],(104/103-1)*100)

    def test_short_history_requires_contiguous_return_window(self):
        latest={"x":{"name":"新题材","pct_change":5,"lead_stock":"甲"}}
        daily=[latest,{},latest,latest]
        result=update.short_history(["20261201","20261202","20261203","20261204"],daily,{},True)
        self.assertEqual(result[0]["available_days"],3)
        self.assertIsNone(result[0]["return3"])

    def test_style_gate_constrains_open_global_actions(self):
        candidate={"style":"科技","tier":"B-候选","exec_action":"纳入次日候选"}
        etf={"style":"科技","status":"强趋势缩量回踩","action":"小仓低吸","position":"轻仓"}
        analytics.apply_style_gates({"entry_allowed":True},{"科技":{"entry_allowed":False,"regime_label":"防守"}},[etf],[candidate])
        self.assertIn("禁开",etf["action"])
        self.assertIn("禁开",candidate["exec_action"])

    def test_load_tushare_token_prefers_env_and_falls_back_to_dotenv(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            (root / ".env").write_text("# comment\nexport TUSHARE_TOKEN='from-dotenv-123'\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(update.load_tushare_token(root), "from-dotenv-123")
            with patch.dict(os.environ, {"TUSHARE_TOKEN": "from-env-456"}, clear=True):
                self.assertEqual(update.load_tushare_token(root), "from-env-456")

    def test_resilience_pool_caps_items_while_preserving_total(self):
        days = ["20261201", "20261202"]
        idx = {
            "000001.SH": [{"trade_date": days[0], "pct_chg": -1.0}, {"trade_date": days[1], "pct_chg": 1.0}],
            "000688.SH": [{"trade_date": days[0], "pct_chg": -1.5}, {"trade_date": days[1], "pct_chg": 1.5}],
        }
        codes = [f"{i:06d}.SZ" for i in range(1, 11)]
        ohlc = {
            days[0]: {c: [10, 10.5, 9.9, 10.2, 10.0, 2.0, 50000] for c in codes},
            days[1]: {c: [10.2, 10.8, 10.1, 10.6, 10.2, 4.0, 60000] for c in codes},
        }
        sb = {c: {"name": f"股{i}", "industry": "通信"} for i, c in enumerate(codes)}
        res = analytics_extra.build_resilience_pool(
            days=days, index_series=idx, daily_ohlc_by_day=ohlc, stock_basic_map=sb,
            daily_basic_latest={}, moneyflow_dc_latest={}, moneyflow_ths_latest={},
            theme_cons_map={}, top_themes_meta={}, limit_pools={}, max_items=4,
        )
        self.assertEqual(res["summary"]["total"], 10)
        self.assertEqual(res["summary"]["shown"], 4)
        self.assertEqual(len(res["items"]), 4)

    def test_workflow_stages_all_release_artifacts(self):
        wf = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "update-pages.yml").read_text(encoding="utf-8")
        for rel in (
            "site/data/snapshot.json",
            "site/data/daily_report.xlsx",
            "site/data/latest.json",
            "site/data/offline.js",
            "history/review_history.json.gz",
        ):
            self.assertIn(rel, wf)
        self.assertIn("tests/freshness.test.cjs", wf)
