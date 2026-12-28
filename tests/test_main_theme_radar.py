"""Unit tests for Dual-Regime Main-Theme Radar, dc_daily/dc_member cache, Excel sheet & QMT radar sync."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from scripts import cache_store, export_excel, main_theme_radar, qmt_pool_sync


def _make_days(n: int = 65) -> list[str]:
    out = []
    cur = date(2026, 9, 1)
    while len(out) < n:
        if cur.weekday() < 5:
            out.append(cur.strftime("%Y%m%d"))
        cur += timedelta(days=1)
    return out


class MainThemeRadarTests(unittest.TestCase):
    def _build_fixture(self, *, bull_macro: bool = False):
        days = _make_days(65)
        # Build SH & CYB index series (bear macro: CYB trending down so MA20 < MA60)
        sh_rows, cyb_rows = [], []
        sh_c, cyb_c = 3900.0, 3400.0
        for i, d in enumerate(days):
            if bull_macro:
                sp = 0.35 if i % 4 != 0 else -0.40
                cp = 0.45 if i % 4 != 0 else -0.50
            else:
                sp = 0.15 if i % 3 != 0 else -0.75
                cp = -0.35 if i >= 35 else 0.25
            sh_c *= (1.0 + sp / 100.0)
            cyb_c *= (1.0 + cp / 100.0)
            sh_rows.append({"ts_code": "000001.SH", "trade_date": d, "close": round(sh_c, 2), "pct_chg": round(sp, 2)})
            cyb_rows.append({"ts_code": "399006.SZ", "trade_date": d, "close": round(cyb_c, 2), "pct_chg": round(cp, 2)})
        index_series = {"000001.SH": sh_rows, "399006.SZ": cyb_rows}

        # 6 Eastmoney boards with distinct empirical profiles:
        # B1: Bear-resilient + high elasticity + wave2 golden (strong on down days, steady 60D, dist_MA20 ~ +2%, share 1.25x)
        # B2: Low-vol defensive shelter (strong on down days, low ATR 2.5% -> 低波防空洞)
        # B3: Overheated chaser (surged +18% in last 8 days -> dist_MA20 > +10% & 20D #1)
        # B4: Bleeding dead board (share_5_60 ~ 0.50x, falling)
        # B5: Mid-pack neutral board
        # B6: Excluded meta board ("昨日涨停" -> must be excluded!)
        index_meta = {
            "BK0001.DC": {"ts_code": "BK0001.DC", "name": "抗跌主线A", "idx_type": "行业板块", "leading": "龙头A1", "leading_pct": 5.2},
            "BK0002.DC": {"ts_code": "BK0002.DC", "name": "低波防御B", "idx_type": "行业板块", "leading": "稳健B1", "leading_pct": 0.9},
            "BK0003.DC": {"ts_code": "BK0003.DC", "name": "短热追高C", "idx_type": "概念板块", "leading": "妖股C1", "leading_pct": 9.8},
            "BK0004.DC": {"ts_code": "BK0004.DC", "name": "失血退潮D", "idx_type": "概念板块", "leading": "弱股D1", "leading_pct": -1.2},
            "BK0005.DC": {"ts_code": "BK0005.DC", "name": "平庸震荡E", "idx_type": "概念板块", "leading": "普通E1", "leading_pct": 0.4},
            "BK0006.DC": {"ts_code": "BK0006.DC", "name": "昨日涨停", "idx_type": "概念板块", "leading": "杂毛", "leading_pct": 1.0},
        }
        dc_daily = {d: {} for d in days}
        closes = {k: 1000.0 for k in index_meta}
        for i, d in enumerate(days):
            mkt_down = 0.5 * (sh_rows[i]["pct_chg"] + cyb_rows[i]["pct_chg"]) < -0.2
            b1_pct = (0.80 if mkt_down else -0.15) if i >= 55 else (1.40 if mkt_down else 0.35)
            specs = {
                "BK0001.DC": (b1_pct, 2200.0 if i >= 60 else 1800.0),
                "BK0002.DC": (1.20 if mkt_down else 0.10, 1500.0),
                "BK0003.DC": (3.20 if i >= 57 else -0.20, 3000.0 if i >= 57 else 1200.0),
                "BK0004.DC": (-0.60, 500.0 if i >= 60 else 1500.0),
                "BK0005.DC": (-0.10 if mkt_down else 0.20, 1200.0),
                "BK0006.DC": (0.50, 1000.0),
            }
            for code, (pct, amt) in specs.items():
                closes[code] *= (1.0 + pct / 100.0)
                dc_daily[d][code] = [round(closes[code], 3), round(pct, 2), amt, 2.5]

        # Build 25 days of stock OHLCV: 6 high-elasticity stocks for BK0001, 6 low-vol for BK0002, plus ST & BJ to verify exclusion
        stock_basic = {}
        board_members = {"BK0001.DC": [], "BK0002.DC": []}
        ohlc = {d: {} for d in days[-25:]}
        for k in range(6):
            c_hi = f"30010{k}.SZ"
            stock_basic[c_hi] = {"ts_code": c_hi, "name": f"高弹{k}", "industry": "抗跌主线A"}
            board_members["BK0001.DC"].append(c_hi)
            c_lo = f"60110{k}.SH"
            stock_basic[c_lo] = {"ts_code": c_lo, "name": f"低波{k}", "industry": "低波防御B"}
            board_members["BK0002.DC"].append(c_lo)
            px_h, px_l = 20.0, 10.0
            for d in days[-25:]:
                # High volatility ~6.5% daily TR, amount 8亿 (800,000 千元)
                ohlc[d][c_hi] = [px_h, px_h * 1.04, px_h * 0.975, px_h * 1.01, px_h, 1.0, 800000.0]
                px_h *= 1.01
                # Low volatility ~2.2% daily TR, amount 8亿
                ohlc[d][c_lo] = [px_l, px_l * 1.012, px_l * 0.99, px_l * 1.002, px_l, 0.2, 800000.0]
                px_l *= 1.002
        # Add ST & BJ stocks into BK0001 to ensure they are filtered out
        stock_basic["000999.SZ"] = {"ts_code": "000999.SZ", "name": "*ST杂毛", "industry": "抗跌主线A"}
        stock_basic["830001.BJ"] = {"ts_code": "830001.BJ", "name": "北交票", "industry": "抗跌主线A"}
        board_members["BK0001.DC"].extend(["000999.SZ", "830001.BJ"])
        for d in days[-25:]:
            ohlc[d]["000999.SZ"] = [5.0, 5.5, 4.8, 5.1, 5.0, 2.0, 900000.0]
            ohlc[d]["830001.BJ"] = [10.0, 11.0, 9.5, 10.2, 10.0, 2.0, 900000.0]

        return days, dc_daily, index_meta, index_series, ohlc, stock_basic, board_members

    def test_bear_and_bull_modes_tags_elasticity_and_exclusions(self):
        days, dc_daily, index_meta, index_series, ohlc, stock_basic, board_members = self._build_fixture(bull_macro=False)
        res = main_theme_radar.build_main_theme_radar(
            radar_days=days,
            dc_daily_by_day=dc_daily,
            index_meta=index_meta,
            index_series=index_series,
            daily_ohlc_by_day=ohlc,
            stock_basic_map=stock_basic,
            board_members_map=board_members,
            all_days_270=days,
        )
        self.assertEqual(res["regime"]["mode"], "BEAR_CHOP")
        self.assertEqual(res["regime"]["recommended_tab"], "bear_resilience")
        self.assertTrue(res["regime"]["a4_weak"])
        by_code = {r["ts_code"]: r for r in res["items"]}
        self.assertNotIn("BK0006.DC", by_code)  # 昨日涨停 excluded
        b1, b2, b3, b4 = by_code["BK0001.DC"], by_code["BK0002.DC"], by_code["BK0003.DC"], by_code["BK0004.DC"]
        self.assertTrue(b1["is_bear_resilience"])
        self.assertTrue(b1["is_wave2_golden"])
        self.assertTrue(b1["high_elasticity"])
        self.assertEqual(b1["elasticity_tag"], "高弹性(适QMT)")
        self.assertEqual(b1["qmt_eligible_count"], 6)
        core_codes = {s["ts_code"] for s in b1["core_stocks"]}
        self.assertNotIn("000999.SZ", core_codes)
        self.assertNotIn("830001.BJ", core_codes)

        self.assertTrue(b2["is_bear_resilience"])
        self.assertFalse(b2["high_elasticity"])
        self.assertEqual(b2["elasticity_tag"], "低波防空洞")

        self.assertTrue(b3["is_overheat"])
        self.assertTrue(b4["is_bleeding"])

        # Bull macro mode switches recommendation to bull_sharpe
        days_b, dc_b, meta_b, idx_b, ohlc_b, sb_b, bm_b = self._build_fixture(bull_macro=True)
        res_bull = main_theme_radar.build_main_theme_radar(
            radar_days=days_b, dc_daily_by_day=dc_b, index_meta=meta_b, index_series=idx_b,
            daily_ohlc_by_day=ohlc_b, stock_basic_map=sb_b, board_members_map=bm_b, all_days_270=days_b,
        )
        self.assertEqual(res_bull["regime"]["mode"], "BULL_MOMENTUM")
        self.assertEqual(res_bull["regime"]["recommended_tab"], "bull_sharpe")
        self.assertFalse(res_bull["regime"]["a4_weak"])

    def test_cache_excel_and_local_qmt_radar_sync(self):
        days, dc_daily, index_meta, index_series, ohlc, stock_basic, board_members = self._build_fixture(bull_macro=False)
        res = main_theme_radar.build_main_theme_radar(
            radar_days=days, dc_daily_by_day=dc_daily, index_meta=index_meta, index_series=index_series,
            daily_ohlc_by_day=ohlc, stock_basic_map=stock_basic, board_members_map=board_members, all_days_270=days,
        )
        with TemporaryDirectory() as tmp:
            cdir = Path(tmp)
            latest = days[-1]
            cache_store.save_dc_daily_day(latest, dc_daily[latest], cache_dir=cdir)
            self.assertEqual(cache_store.load_dc_daily_day(latest, cache_dir=cdir), dc_daily[latest])
            member_names = {c: info["name"] for c, info in stock_basic.items()}
            cache_store.save_dc_member_day(latest, board_members, stock_names=member_names, cache_dir=cdir)
            loaded_m = cache_store.load_dc_member_day(latest, cache_dir=cdir)
            self.assertEqual(loaded_m["members"], board_members)
            self.assertEqual(loaded_m["names"]["000999.SZ"], "*ST杂毛")
            for d, rec in ohlc.items():
                cache_store.save_daily_day(d, rec, cache_dir=cdir)

            # Verify Excel sheet builder
            name, headers, rows = export_excel._main_theme_radar_sheet({"main_theme_radar": res})
            self.assertEqual(name, "20_真主线双雷达")
            self.assertEqual(len(rows), len(res["items"]))
            xlsx = cdir / "test_mtr.xlsx"
            export_excel.write_xlsx(xlsx, [(name, headers, rows)])
            with zipfile.ZipFile(xlsx) as zf:
                self.assertIn("xl/worksheets/sheet1.xml", zf.namelist())

            # Verify local QMT radar pool blindspot sync (only 1 of 6 BK0001 stocks in existing pool -> flagged blindspot!)
            snap = {"trade_date": f"{latest[:4]}-{latest[4:6]}-{latest[6:]}", "main_theme_radar": res}
            rad = qmt_pool_sync.build_radar_pool_suggestions(
                snap,
                qmt_codes={"300100.SZ"},
                qmt_sectors={"1.旧板块": ["300100.SZ"]},
                cache_dir=cdir,
            )
            self.assertEqual(len(rad["boards"]), 1)
            b = rad["boards"][0]
            self.assertEqual(b["ts_code"], "BK0001.DC")
            self.assertTrue(b["is_blindspot"])
            self.assertEqual(b["selected_count"], 6)
            self.assertEqual(len(b["missing_codes"]), 5)
            self.assertIn("抗跌主线A|", rad["sector_snippet"])


if __name__ == "__main__":
    unittest.main()
