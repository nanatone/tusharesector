from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import analytics_extra, export_excel, qmt_pool_sync


def _days(count: int, start: date = date(2026, 1, 2)) -> list[str]:
    return [(start + timedelta(days=i)).strftime("%Y%m%d") for i in range(count)]


class TrendBreakoutAndQmtSyncTests(unittest.TestCase):
    def test_detects_fresh_120d_breakout_and_respects_gates_and_liquidity(self):
        days = _days(140)
        ohlc: dict[str, dict[str, list[float]]] = {d: {} for d in days}
        hs300 = [{"trade_date": d, "close": 4000.0} for d in days]
        for i, d in enumerate(days):
            # 600887.SH: slow steady grind 26.0 -> 28.0 then fresh 120d breakout on last day with 1.8x volume
            if i < 139:
                c = 26.0 + (i / 139.0) * 1.9
                h = c + 0.12 if i != 100 else 28.15  # 120d prior resistance at 28.15
                l = c - 0.12
                amt = 1_200_000.0  # 12 亿 (千元)
                pct = 0.05
            else:
                c = 28.60
                h = 28.70
                l = 28.10
                amt = 2_200_000.0  # 22 亿 -> vr20 ~ 1.83x
                pct = 2.5
            ohlc[d]["600887.SH"] = [c - 0.05, h, l, c, c - 0.05, pct, amt]

            # 000999.SZ: identical chart but illiquid (< 2亿 -> 5000万) -> must be excluded
            ohlc[d]["000999.SZ"] = [c - 0.05, h, l, c, c - 0.05, pct, 50_000.0]

            # 688001.SH: tight box + volume ignition hovering 1% below 120d resistance -> 平台蓄势起爆
            if i < 139:
                c2 = 20.0 + (i / 139.0) * 1.2
                h2 = 21.65 if i == 90 else c2 + 0.1
                l2 = c2 - 0.1
                amt2 = 600_000.0
                pct2 = 0.04
            else:
                c2 = 21.45  # -0.9% below h120=21.65
                h2 = 21.55
                l2 = 21.05
                amt2 = 1_100_000.0  # vr20 ~ 1.83x
                pct2 = 1.6
            ohlc[d]["688001.SH"] = [21.1, h2, l2, c2, 21.11, pct2, amt2]

        sb = {
            "600887.SH": {"name": "伊利股份", "industry": "乳制品"},
            "000999.SZ": {"name": "小成交股", "industry": "乳制品"},
            "688001.SH": {"name": "芯片蓄势", "industry": "半导体"},
        }
        res = analytics_extra.build_trend_breakout_radar(
            all_days=days,
            daily_ohlc_by_day=ohlc,
            stock_basic_map=sb,
            daily_basic_latest={"600887.SH": {"circ_mv": 20_000_000.0}, "688001.SH": {"circ_mv": 500_000.0}},
            moneyflow_dc_latest={"600887.SH": {"net_amount": 25000.0}},
            moneyflow_ths_latest={"600887.SH": {"net_d5_amount": 80000.0}},
            hs300_series=hs300,
            control={"entry_allowed": True},
            style_gates={"科技": {"entry_allowed": False}, "非科技": {"entry_allowed": True}},
            valuation_data={"levels": {"L3": [{"name": "乳制品", "zone": "低估", "double_low": False}]}},
        )
        by_code = {r["ts_code"]: r for r in res["items"]}
        self.assertNotIn("000999.SZ", by_code)
        self.assertIn("600887.SH", by_code)
        self.assertEqual(by_code["600887.SH"]["signal"], "首次120日突破")
        self.assertEqual(by_code["600887.SH"]["mv_tier"], "大盘白马≥100亿")
        self.assertIn("行业低估", by_code["600887.SH"]["fund_tags"])
        self.assertFalse(by_code["600887.SH"]["gate_override"])

        self.assertIn("688001.SH", by_code)
        self.assertEqual(by_code["688001.SH"]["signal"], "平台蓄势起爆")
        # Tech style gate is closed -> action must be tightened!
        self.assertTrue(by_code["688001.SH"]["gate_override"])
        self.assertIn("科技风格禁开", by_code["688001.SH"]["exec_action"])

        # Excel sheet 18 exports cleanly
        sheet_name, headers, rows = export_excel._trend_breakout_sheet({"trend_breakout": res})
        self.assertEqual(sheet_name, "18_全市场趋势突破")
        self.assertEqual(len(headers), 25)
        self.assertEqual(len(rows), 2)

    def test_qmt_r105_gbk_parse_and_blindspot_snippet_formatting(self):
        sample = (
            "# -*- coding: gbk -*-\n"
            "EMBEDDED_STOCK_POOL_TEXT = r'''\n"
            "# 非创业板A股\n"
            "688041.SH 000001.SH 600519.SH\n"
            "# 创业板A股\n"
            "300308.SZ 399006.SZ\n"
            "'''\n"
            "EMBEDDED_SECTOR_MAP_TEXT = r'''\n"
            "1.算力芯片|688041.SH,688256.SH,688981.SH,688347.SH,688018.SH\n"
            "'''\n"
        )
        with TemporaryDirectory() as raw:
            cfg = Path(raw) / "r105_gbk.txt"
            cfg.write_bytes(sample.encode("gb18030"))
            codes, sectors = qmt_pool_sync.parse_qmt_r105_config(cfg)
            self.assertEqual(codes, {"688041.SH", "600519.SH", "300308.SZ"})
            self.assertIn("1.算力芯片", sectors)

        snap = {
            "trade_date": "2026-12-11",
            "trend_breakout": {
                "items": [
                    {"ts_code": "688041.SH", "name": "海光信息", "industry": "半导体", "signal": "首次120日突破", "score": 80, "circ_mv_yi": 2000, "pct_chg": 2.0, "ret20": 10.0, "rs60_hs300": 15.0, "d5_inflow_yi": 5.0, "exec_action": "突破启动"},
                    {"ts_code": "600887.SH", "name": "伊利股份", "industry": "乳制品", "signal": "首次120日突破", "score": 82, "circ_mv_yi": 2184, "pct_chg": 1.45, "ret20": 9.3, "rs60_hs300": 18.0, "d5_inflow_yi": 3.5, "exec_action": "突破启动"},
                    {"ts_code": "300750.SZ", "name": "宁德时代", "industry": "电池", "signal": "250日新高趋势", "score": 78, "circ_mv_yi": 9000, "pct_chg": 3.1, "ret20": 14.0, "rs60_hs300": 22.0, "d5_inflow_yi": 9.0, "exec_action": "新高趋势"},
                ]
            },
        }
        rep = qmt_pool_sync.build_blindspot_report(snap, codes, sectors)
        self.assertEqual(rep["blindspot_count"], 2)
        self.assertIn("600887.SH", rep["pool_snippet"])
        self.assertIn("# 新增非创业板A股（1个）", rep["pool_snippet"])
        self.assertIn("# 新增创业板A股（1个）", rep["pool_snippet"])
        self.assertIn("300750.SZ", rep["pool_snippet"])
        self.assertNotIn("688041.SH", rep["pool_snippet"])
        self.assertIn("乳制品|600887.SH", rep["sector_snippet"])
        self.assertIn("不足5只", rep["sector_snippet"])

    def test_four_red_scanner_detects_first_day_p0_pass_and_p0_blocks(self):
        days = _days(80)
        ohlc: dict[str, dict[str, list[float]]] = {d: {} for d in days}
        for i, d in enumerate(days):
            if i < 79:
                # 79 days tight flat consolidation at 10.00 -> establishes stable hh_plat=10.00
                o, h, l, c, pc, pct, amt = 10.0, 10.05, 9.95, 10.0, 10.0, 0.0, 400_000.0
            else:
                # Day 80: clean +4.0% breakout above 10.00*1.03=10.30, vr5=2.0x, tight shadow, mainboard <=6.5%
                o, h, l, c, pc, pct, amt = 10.10, 10.45, 10.08, 10.40, 10.0, 4.0, 800_000.0
            ohlc[d]["600100.SH"] = [o, h, l, c, pc, pct, amt]

            # 600101.SH: same breakout but surges +8.0% (> 6.5% mainboard cap) -> 放量待核 with 涨幅>6.5%
            if i == 79:
                ohlc[d]["600101.SH"] = [10.10, 10.85, 10.08, 10.80, 10.0, 8.0, 800_000.0]
            else:
                ohlc[d]["600101.SH"] = [10.0, 10.05, 9.95, 10.0, 10.0, 0.0, 400_000.0]

            # 600102.SH: same +4.0% breakout but low volume (vr5=1.1x < 1.5x) -> 量比不足
            if i == 79:
                ohlc[d]["600102.SH"] = [10.10, 10.45, 10.08, 10.40, 10.0, 4.0, 440_000.0]
            else:
                ohlc[d]["600102.SH"] = [10.0, 10.05, 9.95, 10.0, 10.0, 0.0, 400_000.0]

        sb = {
            "600100.SH": {"name": "四红达标股", "industry": "乳制品"},
            "600101.SH": {"name": "四红追高股", "industry": "乳制品"},
            "600102.SH": {"name": "四红缩量股", "industry": "乳制品"},
        }
        res = analytics_extra.build_four_red_scanner(
            all_days=days,
            daily_ohlc_by_day=ohlc,
            stock_basic_map=sb,
            daily_basic_latest={"600100.SH": {"circ_mv": 1_500_000.0}},
            moneyflow_dc_latest={"600100.SH": {"net_amount": 5000.0}},
            moneyflow_ths_latest={"600100.SH": {"net_d5_amount": 12000.0}},
            control={"entry_allowed": True},
            style_gates={"非科技": {"entry_allowed": True}},
        )
        by_code = {r["ts_code"]: r for r in res["items"]}
        self.assertEqual(res["summary"]["first_day_count"], 3)
        self.assertEqual(res["summary"]["v15_count"], 2)
        self.assertEqual(by_code["600100.SH"]["vol_ok"], True)
        self.assertEqual(by_code["600100.SH"]["tq_cross"], True)
        self.assertEqual(by_code["600101.SH"]["tier"], "四红首日·放量待核")
        self.assertIn("涨幅>6.5%", by_code["600101.SH"]["p0_reasons"])
        self.assertEqual(by_code["600102.SH"]["tier"], "四红首日·量比不足")

        sheet_name, headers, rows = export_excel._four_red_sheet({"four_red": res})
        self.assertEqual(sheet_name, "19_四红首日_4RED")
        self.assertEqual(len(headers), 26)
        self.assertEqual(len(rows), 3)


if __name__ == "__main__":
    unittest.main()
