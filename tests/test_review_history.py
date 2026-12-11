from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import export_excel, review_history


def candidate(code: str, tier: str, score: float = 70.0) -> dict:
    return {"ts_code": code, "name": f"股票{code[:2]}", "industry": "测试行业", "tier": tier,
            "score": score, "sources": "测试池", "themes": ["测试题材"], "exec_action": "观察", "risk_flags": "—"}


def snapshot(day: str, rows: list[dict], total: int | None = None) -> dict:
    return {"trade_date": f"{day[:4]}-{day[4:6]}-{day[6:]}", "schema_version": 6,
            "control": {"regime": "MODERATE", "regime_label": "偏强", "entry_allowed": True},
            "candidates": {"summary": {"total": len(rows) if total is None else total}, "items": rows}}


def quote(close: float, pre_close: float, pct: float) -> list[float]:
    return [pre_close, close, close, close, pre_close, pct, 1000.0]


class ReviewHistoryTests(unittest.TestCase):
    def test_legacy_truncated_snapshot_migrates_only_proven_ab_rows(self):
        with TemporaryDirectory() as raw:
            cache = Path(raw); days = ["20260105", "20260106"]
            old = snapshot("20260105", [candidate("000001.SZ", "B-候选"), candidate("000009.SZ", "D-剔除")], total=450)
            old["candidates"]["summary"]["tier_counts"] = {"A-重点观察": 0, "B-候选": 1, "C-跟踪": 36, "D-剔除": 413}
            current = snapshot("20260106", [candidate("000001.SZ", "B-候选"), candidate("000002.SZ", "B-候选"),
                                           candidate("000003.SZ", "C-跟踪")])
            daily = {day: {code: quote(10, 10, 0) for code in ("000001.SZ", "000002.SZ", "000003.SZ", "000009.SZ")}
                     for day in days}
            result = review_history.update_review_history(current, days, daily, cache_dir=cache, previous_snapshot=old)
            self.assertEqual(result["compare_status"], "ok")
            self.assertEqual(result["comparison_scope"], "旧版A/B观察档")
            self.assertEqual(result["summary"]["new"], 1)
            self.assertEqual(result["summary"]["continued"], 1)
            self.assertEqual(result["summary"]["exited"], 0)
            self.assertEqual(next(r for r in result["current_watchlist"] if r["ts_code"] == "000003.SZ")["change_state"], "无可比")

    def test_corrupt_archive_stops_without_overwriting(self):
        with TemporaryDirectory() as raw:
            cache = Path(raw)
            path = cache / "review_history.json.gz"
            path.write_bytes(b"not-gzip")
            with self.assertRaisesRegex(ValueError, "损坏"):
                review_history.load_archive(cache)
            self.assertEqual(path.read_bytes(), b"not-gzip")

    def test_excel_review_sheets_keep_fixed_names_and_followup_fields(self):
        payload = {
            "sectors": {
                "题材": {"new_items": [{"code": "TH1.DC", "name": "抗量子密码", "first_date": "2026-01-02",
                                        "available_days": 5, "pct_today": 3.5, "return3": 6.2, "return5": 9.1,
                                        "limit_up": 4, "leading": "测试股", "leading_pct": 10.0}]},
                "概念": {"new_items": [{"code": "BK1.DC", "name": "新概念A", "first_date": "2026-01-04",
                                        "available_days": 3, "pct_today": 2.1, "return3": 4.0, "return5": None,
                                        "limit_up": None, "leading": "概念股", "leading_pct": 5.2}]},
            },
            "review_history": {
                "trade_date": "2026-01-06", "previous_trade_date": "2026-01-05",
                "short_history": [{"date": "2026-01-06", "regime_label": "偏强", "entry_allowed": True,
                                   "pool_total": 2, "watched": 1, "new": 1, "continued": 0, "exited": 0,
                                   "compare_status": "ok", "scope_label": "A/B/C观察档", "rule_version": "v1"}],
                "current_watchlist": [{"ts_code": "000001.SZ", "name": "测试", "tier": "B-候选",
                                       "score": 70, "change_state": "新增", "streak_days": 1,
                                       "exec_action": "观察", "industry": "测试", "themes": ["题材"]}],
                "exited": [], "recent_followups": [],
            }
        }
        boards = export_excel._short_history_boards_sheet(payload)
        track = export_excel._candidate_tracking_sheet(payload)
        log = export_excel._short_review_sheet(payload)
        self.assertEqual(boards[0], "15_短历史板块")
        self.assertEqual(len(boards[2]), 2)
        self.assertEqual(boards[2][0][0], "新题材")
        self.assertEqual(boards[2][0][2], "抗量子密码")
        self.assertEqual(boards[2][1][0], "新概念")
        self.assertEqual(track[0], "16_候选跟踪")
        self.assertEqual(track[2][0][7], "000001.SZ")
        self.assertEqual(log[0], "17_候选观察日志")
        self.assertEqual(log[2][0][0], "2026-01-06")

    def test_first_day_and_incomplete_pool_never_claim_cross_day_changes(self):
        with TemporaryDirectory() as raw:
            result = review_history.update_review_history(snapshot("20260105", [candidate("000001.SZ", "B-候选")], total=5),
                ["20260105"], {"20260105": {"000001.SZ": quote(10, 9.5, 5.26)}}, cache_dir=Path(raw))
            self.assertEqual(result["compare_status"], "incomplete_current")
            self.assertIsNone(result["summary"]["new"])
            self.assertFalse(result["archive_complete"])

    def test_new_continued_exited_and_same_day_rerun_are_idempotent(self):
        with TemporaryDirectory() as raw:
            cache = Path(raw); days = ["20260105", "20260106"]
            daily = {"20260105": {"000001.SZ": quote(10, 9.5, 5.26), "000002.SZ": quote(20, 20, 0)},
                     "20260106": {"000001.SZ": quote(11, 10, 10), "000003.SZ": quote(30, 30, 0)}}
            review_history.update_review_history(snapshot("20260105", [candidate("000001.SZ", "B-候选"), candidate("000002.SZ", "C-跟踪")]), days, daily, cache_dir=cache)
            current = snapshot("20260106", [candidate("000001.SZ", "B-候选"), candidate("000003.SZ", "C-跟踪")])
            result = review_history.update_review_history(current, days, daily, cache_dir=cache)
            self.assertEqual(result["compare_status"], "ok")
            self.assertEqual(result["summary"], {"watched": 2, "new": 1, "continued": 1, "exited": 1})
            states = {r["ts_code"]: (r["change_state"], r["streak_days"]) for r in result["current_watchlist"]}
            self.assertEqual(states["000001.SZ"], ("连续", 2)); self.assertEqual(states["000003.SZ"], ("新增", 1))
            self.assertEqual(result["exited"][0]["ts_code"], "000002.SZ")
            rerun = review_history.update_review_history(current, days, daily, cache_dir=cache)
            self.assertEqual(rerun["summary"], result["summary"])
            self.assertEqual(list(review_history.load_archive(cache)["dates"]), ["20260105", "20260106"])

    def test_t_plus_returns_use_trading_days_and_chain_pct_across_ex_right_gap(self):
        with TemporaryDirectory() as raw:
            cache = Path(raw); days = ["20260105", "20260106", "20260107", "20260108"]
            daily = {"20260105": {"000001.SZ": quote(100, 99, 1.01), "000002.SZ": quote(20, 20, 0)},
                     "20260106": {"000001.SZ": quote(51, 50, 2.0)}, "20260107": {"000001.SZ": quote(52.02, 51, 2.0)},
                     "20260108": {"000001.SZ": quote(53.0604, 52.02, 2.0)}}
            review_history.update_review_history(snapshot("20260105", [candidate("000001.SZ", "B-候选"), candidate("000002.SZ", "C-跟踪")]), days, daily, cache_dir=cache)
            result = review_history.update_review_history(snapshot("20260108", [candidate("000001.SZ", "B-候选")]), days, daily, cache_dir=cache)
            old = next(r for r in result["recent_followups"] if r["signal_date"] == "2026-01-05" and r["ts_code"] == "000001.SZ")
            self.assertEqual(old["t1_date"], "2026-01-06"); self.assertAlmostEqual(old["t1_return_pct"], 2.0)
            self.assertEqual(old["t3_date"], "2026-01-08"); self.assertAlmostEqual(old["t3_return_pct"], 6.12)
            self.assertIn("链式", old["return_note"])
            suspended = next(r for r in result["recent_followups"] if r["signal_date"] == "2026-01-05" and r["ts_code"] == "000002.SZ")
            self.assertIsNone(suspended["t1_return_pct"]); self.assertEqual(suspended["t1_status"], "停牌或缺行情")

    def test_gap_does_not_compare_with_non_adjacent_archive(self):
        with TemporaryDirectory() as raw:
            cache = Path(raw); days = ["20260105", "20260106", "20260107"]
            daily = {d: {"000001.SZ": quote(10, 10, 0)} for d in days}
            review_history.update_review_history(snapshot("20260105", [candidate("000001.SZ", "B-候选")]), days, daily, cache_dir=cache)
            result = review_history.update_review_history(snapshot("20260107", [candidate("000001.SZ", "B-候选")]), days, daily, cache_dir=cache)
            self.assertEqual(result["compare_status"], "gap"); self.assertIsNone(result["summary"]["continued"])


if __name__ == "__main__": unittest.main()
