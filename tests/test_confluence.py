"""Unit tests for Multi-Source Confluence Verification Engine (scripts/confluence.py) & Excel sheet."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from scripts import confluence, export_excel


def _make_days(n: int = 135) -> list[str]:
    out = []
    cur = date(2026, 6, 1)
    while len(out) < n:
        if cur.weekday() < 5:
            out.append(cur.strftime("%Y%m%d"))
        cur += timedelta(days=1)
    return out


class ConfluenceTests(unittest.TestCase):
    def _build_fixture(self, *, a4_weak: bool = True, conflict: bool = False):
        days = _make_days(135)
        latest = days[-1]

        # Build benchmark index series (SH, CYB, HS300)
        sh_rows, cyb_rows, hs_rows = [], [], []
        hs_c = 4000.0
        for i, d in enumerate(days):
            sp = -0.60 if (a4_weak and i >= 115 and i % 2 == 0) else 0.25
            cp = -0.90 if (a4_weak and i >= 115 and i % 2 == 0) else 0.30
            hp = 0.05 if a4_weak else 0.20
            hs_c *= (1.0 + hp / 100.0)
            sh_rows.append({"ts_code": "000001.SH", "trade_date": d, "close": 3500.0, "pct_chg": sp})
            cyb_rows.append({"ts_code": "399006.SZ", "trade_date": d, "close": 2200.0, "pct_chg": cp})
            hs_rows.append({"ts_code": "000300.SH", "trade_date": d, "close": round(hs_c, 2), "pct_chg": hp})
        index_series = {"000001.SH": sh_rows, "399006.SZ": cyb_rows, "000300.SH": hs_rows}

        # Build 10 Eastmoney industries (>=5 stocks each) plus 1 tiny 2-stock industry (must be excluded)
        mtr_items = []
        board_members = {}
        stock_basic = {}
        ohlc = {d: {} for d in days}

        # Ind 0: strong 4-pillar industry in Bear (low std, high down_ex, dist_ma20=1.2%, high bull breadth)
        # Ind 1: strong 4-pillar industry in Bull (high sharpe, MA20>MA60, share>=1.0, dist_ma20=2.5%)
        # Ind 2..9: weaker / high-vol / overheated industries
        for b_idx in range(10):
            bcode = f"BK00{b_idx:02d}.DC"
            bname = f"测试行业{b_idx}"
            is_best = (b_idx == 0) if a4_weak else (b_idx == 1)
            mtr_items.append({
                "ts_code": bcode,
                "name": bname,
                "kind": "行业",
                "pct_today": 0.8 if is_best else -0.5,
                "ret20": 6.0 if is_best else (-2.0 if b_idx < 8 else 18.0),
                "ret60": 15.0 if is_best else -5.0,
                "dist_ma20": 1.2 if is_best else (8.5 if b_idx == 9 else (1.5 if (not a4_weak or conflict) else -2.0)),
                "ma20_gt_ma60": bool(is_best or b_idx == 1),
                "std20": 0.65 if is_best else 2.40 + b_idx * 0.1,
                "sharpe20": 1.85 if is_best else 0.10,
                "down_ex20": 1.90 if is_best else (-0.40 + b_idx * 0.05),
                "share_5_60": 1.15 if is_best else 0.85,
                "inflow5_yi": 12.0 if is_best else -3.0,
                "elasticity_tag": "高弹性(适QMT)" if b_idx == 1 else "低波防空洞",
                "high_elasticity": (b_idx == 1),
                "is_overheat": (b_idx == 9),
                "core_stocks": [],
            })
            board_members[bcode] = []
            for s_idx in range(6):
                code = f"60{b_idx:02d}0{s_idx}.SH"
                stock_basic[code] = {"ts_code": code, "name": f"标的{b_idx}_{s_idx}", "industry": bname}
                board_members[bcode].append(code)
                # Generate 135-day OHLCV:
                # Best industry stocks: steady uptrend (C > MA5 >= MA10 > MA20 > MA60 > MA120),
                # with a real 2-for-1 split at day 70 on s_idx==0 to test backward ex-right adjustment!
                px = 10.0
                for i, d in enumerate(days):
                    if is_best:
                        # Bull-aligned trend with low volatility in Bear, higher volatility + up-volume in Bull
                        pct = 0.25 if a4_weak else (1.80 if i % 2 == 0 else -0.80)
                        if i == len(days) - 1:
                            pct = 0.50 if a4_weak else 2.20
                        amp = 0.008 if a4_weak else 0.035
                        amt_qian = (800_000.0 if s_idx < 4 else 300_000.0)
                        if not a4_weak and pct < 0:
                            amt_qian *= 0.65  # up-day volume > down-day volume in Bull!
                    else:
                        pct = -0.15 if i > 80 else 0.05
                        amp = 0.028 if a4_weak else 0.009
                        amt_qian = 600_000.0
                    # Overextended chaser on b_idx==0, s_idx==5 in Bear to test hard dist_ma20 guard
                    if is_best and a4_weak and s_idx == 5 and i >= len(days) - 5:
                        pct = 2.8
                    prev_c = px
                    # Simulate 2-for-1 stock split on day 70 for s_idx==0
                    pc = prev_c / 2.0 if (is_best and s_idx == 0 and i == 70) else prev_c
                    c = pc * (1.0 + pct / 100.0)
                    h = c * (1.0 + amp)
                    lo = c * (1.0 - amp)
                    ohlc[d][code] = [round(pc, 4), round(h, 4), round(lo, 4), round(c, 4), round(pc, 4), round(pct, 2), amt_qian]
                    px = c

        # Tiny 2-stock industry (must NOT enter verified sector list!)
        mtr_items.append({
            "ts_code": "BK9999.DC", "name": "微型行业", "kind": "行业",
            "pct_today": 1.0, "ret20": 5.0, "ret60": 10.0, "dist_ma20": 0.5,
            "ma20_gt_ma60": True, "std20": 0.4, "sharpe20": 2.5, "down_ex20": 2.5,
            "share_5_60": 1.2, "is_overheat": False, "core_stocks": [],
        })
        board_members["BK9999.DC"] = ["600000.SH", "600001.SH"]

        # ETFs: all weak in Bear, all strong in Bull, or strong in conflict!
        etf_above = (not a4_weak) or conflict
        etf_items = [{"ts_code": f"5100{i:02d}.SH", "above_ma20": etf_above} for i in range(10)]

        snapshot = {
            "trade_date": f"{latest[:4]}-{latest[4:6]}-{latest[6:]}",
            "control": {"regime_label": "偏弱" if a4_weak else "偏强", "market_score": -2 if a4_weak else 3, "max_exposure_pct": 20 if a4_weak else 70, "entry_allowed": not a4_weak},
            "indices": [
                {"ts_code": "000001.SH", "pct_chg": -0.6 if a4_weak else 0.3, "above_ma20": not a4_weak},
                {"ts_code": "399006.SZ", "pct_chg": -0.9 if a4_weak else 0.4, "above_ma20": not a4_weak},
                {"ts_code": "000300.SH", "pct_chg": -0.4 if a4_weak else 0.3, "above_ma20": not a4_weak},
            ],
            "nhnl": {"latest": {"state_label": "冰点杀跌" if a4_weak else "多头扩张", "nhnl_250": -200 if a4_weak else 180}},
            "etf": {"items": etf_items},
            "style_radar": {"judgement": "非科技占优" if a4_weak else "科技相对占优"},
            "margin": {"summary": {"high_risk_count": 1}, "high_risk_stocks": [{"ts_code": "600001.SH", "risk_level": "高风险"}]},
            "valuation": {"levels": {"L1": [{"name": "测试行业0", "zone": "低估", "double_low": True, "combo_pct": 14.5}]}},
            "earnings": {"cash_rich": [{"ts_code": "600000.SH"}], "strategy": []},
            "resilience": {"items": [{"ts_code": "600000.SH"}]},
            "trend_breakout": {"items": []},
            "four_red": {"items": []},
            "main_theme_radar": {
                "regime": {
                    "a4_weak": a4_weak,
                    "sh": {"ma20_lt_ma60": a4_weak},
                    "cyb": {"ma20_lt_ma60": a4_weak},
                },
                "items": mtr_items,
            },
        }
        return days, snapshot, ohlc, board_members, stock_basic, index_series

    def test_bear_confluence_split_adjustment_tiny_board_filter_and_excel(self):
        days, snapshot, ohlc, board_members, stock_basic, index_series = self._build_fixture(a4_weak=True, conflict=False)
        res = confluence.build_confluence(
            snapshot=snapshot,
            all_days=days,
            daily_ohlc_by_day=ohlc,
            board_members_map=board_members,
            stock_basic_map=stock_basic,
            index_series=index_series,
        )
        # 1. Market: aligned weak (-3) must include honest anti-forecast caveat
        self.assertEqual(res["market"]["state_code"], "ALIGNED_WEAK")
        self.assertEqual(res["market"]["score"], -3)
        self.assertEqual(res["market"]["context"]["control_score"], -2)
        self.assertIn("证伪", res["market"]["evidence"])

        # 2. Sectors: BK9999.DC (<5 stocks) excluded; BK0000.DC passes 4/4 with SW valuation tag
        sec_codes = {r["ts_code"] for r in res["sectors"]["items"]}
        self.assertNotIn("BK9999.DC", sec_codes)
        top_sec = res["sectors"]["items"][0]
        self.assertEqual(top_sec["ts_code"], "BK0000.DC")
        self.assertEqual(top_sec["score"], 4)
        self.assertEqual(top_sec["tier"], "4柱满贯")
        self.assertEqual(top_sec["val_tag"], "申万双低")

        # 3. Stocks: split-adjusted 600000.SH passes 5/5 (proves 2-for-1 split did NOT break MA120!),
        #    overextended chaser 600005.SH blocked by hard dist_ma20 guard, 600001.SH carries margin_risk flag
        stk_by_code = {r["ts_code"]: r for r in res["stocks"]["items"]}
        self.assertIn("600000.SH", stk_by_code)
        s0 = stk_by_code["600000.SH"]
        self.assertEqual(s0["score"], 5)
        self.assertEqual(s0["tier"], "5柱满贯")
        self.assertTrue(s0["cash_rich"])
        self.assertTrue(s0["resilience_hit"])
        self.assertIn("FCF富裕", s0["tags"])
        self.assertNotIn("600005.SH", stk_by_code)  # blocked by Bear dist_ma20 > 7% guard
        if "600001.SH" in stk_by_code:
            self.assertEqual(stk_by_code["600001.SH"]["margin_risk"], "高风险")

        # 4. Avoid & fade risk: verify pool_guide, hard_gate_blocked, and avoid structure exist
        self.assertTrue(res["market"]["hard_gate_blocked"])
        self.assertIn("总控硬闸门", res["market"]["action"])
        self.assertIn("30秒双池指引", res["market"]["pool_guide"])
        self.assertIn("avoid", res)
        self.assertIn("blackhole", res["avoid"])
        self.assertIn("overheat", res["avoid"])
        self.assertIn("hot_stock_traps", res["avoid"])
        # BK0009.DC had is_overheat=True so it must appear in avoid.overheat
        self.assertTrue(any(b["ts_code"] == "BK0009.DC" for b in res["avoid"]["overheat"]))

        # 5. Excel sheet builds cleanly
        name, headers, rows = export_excel._confluence_sheet({"confluence": res})
        self.assertEqual(name, "21_多方一致验证")
        self.assertIn("当日回落%", headers)
        self.assertGreaterEqual(len(rows), 3)
        with TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / "cf.xlsx"
            export_excel.write_xlsx(xlsx, [(name, headers, rows)])
            with zipfile.ZipFile(xlsx) as zf:
                self.assertIn("xl/worksheets/sheet1.xml", zf.namelist())

    def test_bull_and_conflict_market_states(self):
        # Bull aligned (+3)
        days, snap_b, ohlc_b, bm_b, sb_b, idx_b = self._build_fixture(a4_weak=False, conflict=False)
        res_b = confluence.build_confluence(
            snapshot=snap_b, all_days=days, daily_ohlc_by_day=ohlc_b,
            board_members_map=bm_b, stock_basic_map=sb_b, index_series=idx_b,
        )
        self.assertEqual(res_b["market"]["state_code"], "ALIGNED_BULL")
        self.assertEqual(res_b["market"]["score"], 3)
        self.assertEqual(res_b["sectors"]["items"][0]["ts_code"], "BK0001.DC")
        self.assertEqual(res_b["sectors"]["items"][0]["score"], 4)

        # Conflict state (trend weak -1, ETF/sector breadth strong +1 -> CONFLICT_CHOP!)
        days, snap_c, ohlc_c, bm_c, sb_c, idx_c = self._build_fixture(a4_weak=True, conflict=True)
        res_c = confluence.build_confluence(
            snapshot=snap_c, all_days=days, daily_ohlc_by_day=ohlc_c,
            board_members_map=bm_c, stock_basic_map=sb_c, index_series=idx_c,
        )
        self.assertEqual(res_c["market"]["state_code"], "CONFLICT_CHOP")
        self.assertTrue(res_c["market"]["has_conflict"])


if __name__ == "__main__":
    unittest.main()
