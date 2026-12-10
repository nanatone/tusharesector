from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from scripts import analytics, analytics_extra, export_excel
from scripts.update import build_snapshot, market_summary, recent_trade_days, require_day


def _make_days(start: date, count: int) -> list[str]:
    return [(start + timedelta(days=i)).strftime("%Y%m%d") for i in range(count)]


def _make_valid_limit_pools(days: list[str]) -> dict[str, list[dict]]:
    return {
        "涨停池": [
            {"trade_date": d, "ts_code": "000001.SZ", "name": "示例股", "tag": "首板", "status": "换手板", "lu_desc": "半导体"}
            for d in days
        ],
        "跌停池": [],
        "炸板池": [],
        "冲刺涨停": [],
    }


class UpdateTests(unittest.TestCase):
    def test_calendar_keeps_the_last_n_open_days(self):
        all_days = _make_days(date(2026, 10, 1), 27)
        records = [{"cal_date": day, "is_open": int(i % 5 != 0)} for i, day in enumerate(all_days)]
        self.assertEqual(
            recent_trade_days(records, date(2026, 10, 27), count=20),
            [row["cal_date"] for row in records if row["is_open"]][-20:],
        )

    def test_market_uses_counts_and_converts_thousand_yuan_to_yi(self):
        rows = [
            {"pct_chg": 1, "amount": 120000},
            {"pct_chg": -2, "amount": 80000},
            {"pct_chg": 0, "amount": 30000},
        ]
        self.assertEqual(
            market_summary("20261209", rows),
            {"date": "2026-12-09", "up": 1, "down": 1, "flat": 1, "turnover_yi": 2.3},
        )

    def test_wrong_date_and_duplicate_records_fail(self):
        row = {"trade_date": "20261208", "ts_code": "000001.SZ"}
        with self.assertRaisesRegex(ValueError, "20261209"):
            require_day([row], "daily", "20261209", "ts_code")
        with self.assertRaisesRegex(ValueError, "daily"):
            require_day([row, row], "daily", "20261208", "ts_code")

    def test_index_snapshots_classify_ma20_and_recent_5d(self):
        days = _make_days(date(2026, 10, 1), 25)
        series = {
            code: [
                {"trade_date": d, "close": 3000.0 + i * 10.0, "pct_chg": 0.5, "amount": 1000.0 + i * 10}
                for i, d in enumerate(days)
            ]
            for code, _name in analytics.INDEX_BENCHMARKS
        }
        snaps = analytics.build_index_snapshots(series, days[-1])
        self.assertEqual(len(snaps), 4)
        self.assertTrue(snaps[0]["above_ma20"])
        self.assertEqual(snaps[0]["trend_state"], "强于MA20·强于MA10")

    def test_limit_metrics_catches_yesterday_leader_limit_down_even_when_other_seals(self):
        """Regression test for Audit Defect #2 (e.g. 2026-11-19 全筑股份 3连板 -> 11-20 跌停)."""
        days = ["20261119", "20261120"]
        pools = {
            "涨停池": [
                {"trade_date": "20261119", "ts_code": "603030.SH", "name": "全筑股份", "tag": "3天3板", "status": "换手板", "lu_desc": "建筑装饰"},
                {"trade_date": "20261119", "ts_code": "000001.SZ", "name": "甲股", "tag": "首板", "status": "换手板", "lu_desc": "半导体"},
                # Day 2: 甲股 promotes to 2-board (today's highest sealed), while 全筑股份 hits limit-down!
                {"trade_date": "20261120", "ts_code": "000001.SZ", "name": "甲股", "tag": "2天2板", "status": "换手板", "open_num": 2, "lu_desc": "半导体"},
            ],
            "跌停池": [
                {"trade_date": "20261120", "ts_code": "603030.SH", "name": "全筑股份"},
            ],
            "炸板池": [],
            "冲刺涨停": [],
        }
        daily_pct = {"20261120": {"603030.SH": -10.0, "000001.SZ": 10.0}}
        metrics, _, _ = analytics.compute_limit_metrics(days, pools, daily_stock_pct=daily_pct)
        d2 = metrics["20261120"]
        self.assertEqual(d2["core_factor"], -1)
        self.assertIn("全筑股份", d2["core_hint"])
        self.assertEqual(d2["today_leader_hint"], "龙头放量回封")
        self.assertEqual(d2["prev_leaders"][0]["fate"], "跌停")

    def test_empty_limit_pool_and_stale_etf_fail_closed(self):
        """Regression tests for Audit Defect #3 (empty limit pools & stale ETF quotes must fail closed)."""
        days = _make_days(date(2026, 11, 1), 20)
        empty_pools = {lt: [] for lt in ("涨停池", "跌停池", "炸板池", "冲刺涨停")}
        with self.assertRaisesRegex(ValueError, "limit_list_ths 数据缺失"):
            analytics.validate_limit_pools(days, empty_pools)

        ext_days = _make_days(date(2026, 10, 1), 40)
        sh_series = [{"trade_date": d, "close": 3000.0, "pct_chg": 0.0} for d in ext_days]
        # All 32 ETFs missing the latest day (ext_days[-1])!
        stale_etf_series = {
            code: [{"trade_date": d, "close": 1.0, "pct_chg": 0.1, "vol": 1e6, "amount": 5e5} for d in ext_days[:-1]]
            for code, *_ in analytics.CORE_ETFS
        }
        with self.assertRaisesRegex(ValueError, "当日行情"):
            analytics.build_etf_thermometer(stale_etf_series, sh_series, ext_days[-1])

    def test_control_gate_overrides_etf_and_candidate_entry_actions_when_forbidden(self):
        """Regression test for Audit Defect #1 (total control gate vs ETF & stock candidate actions)."""
        control = {
            "regime": "EXTREME_WEAK",
            "regime_label": "极弱环境",
            "entry_allowed": False,
            "max_exposure_pct": 10,
        }
        etf_data = {
            "items": [
                {"ts_code": "159516.SZ", "status": "强趋势缩量回踩", "native_action": "小仓低吸ETF/保留核心", "action": "小仓低吸ETF/保留核心", "position": "观察仓-轻仓", "gate_override": False},
                {"ts_code": "588200.SH", "status": "主升延续", "native_action": "持有；等下一次分歧再加", "action": "持有；等下一次分歧再加", "position": "主仓/持有", "gate_override": False},
                {"ts_code": "512200.SH", "status": "放量破位退潮", "native_action": "不买，反抽不过均线减", "action": "不买，反抽不过均线减", "position": "回避/减仓", "gate_override": False},
            ]
        }
        candidates_data = {
            "items": [
                {"ts_code": "688041.SH", "tier": "A-重点观察", "native_action": "重点跟踪买点", "exec_action": "", "gate_override": False},
            ]
        }
        analytics.apply_control_gates(control, etf_data, candidates_data)
        self.assertTrue(etf_data["items"][0]["gate_override"])
        self.assertIn("禁开新仓", etf_data["items"][0]["action"])
        self.assertEqual(etf_data["items"][0]["position"], "不开新仓")
        self.assertTrue(etf_data["items"][1]["gate_override"])
        self.assertIn("禁加仓", etf_data["items"][1]["action"])
        # Defensive ETF keeps defensive action without override
        self.assertFalse(etf_data["items"][2]["gate_override"])
        self.assertEqual(etf_data["items"][2]["action"], "不买，反抽不过均线减")
        # Stock candidate A-tier respects forbidden entry gate
        self.assertTrue(candidates_data["items"][0]["gate_override"])
        self.assertIn("禁开新仓", candidates_data["items"][0]["exec_action"])

    def test_next_day_candidates_scoring_and_lhb_classification(self):
        days = _make_days(date(2026, 11, 1), 20)
        latest = days[-1]
        stock_hist = {
            d: {
                "688041.SH": {"pct_chg": 2.0, "amount": 500000.0},
                "000066.SZ": {"pct_chg": 5.0, "amount": 400000.0},
                "300001.SZ": {"pct_chg": -4.0, "amount": 200000.0},
            }
            for d in days
        }
        res = analytics.build_next_day_candidates(
            days=days,
            stock_basic_map={
                "688041.SH": {"name": "海光信息", "industry": "半导体"},
                "000066.SZ": {"name": "中国长城", "industry": "计算机"},
                "300001.SZ": {"name": "弱势股", "industry": "电气"},
            },
            daily_stock_history=stock_hist,
            daily_basic_latest={
                "688041.SH": {"circ_mv": 5000000.0, "turnover_rate_f": 4.2},
                "000066.SZ": {"circ_mv": 3000000.0, "turnover_rate_f": 8.5},
                "300001.SZ": {"circ_mv": 1000000.0, "turnover_rate_f": 2.1},
            },
            moneyflow_dc_latest={
                "688041.SH": {"name": "海光信息", "net_amount": 100000.0, "net_amount_rate": 12.0, "buy_elg_amount": 60000.0},
                "000066.SZ": {"name": "中国长城", "net_amount": 50000.0, "net_amount_rate": 8.0, "buy_elg_amount": 20000.0},
                "300001.SZ": {"name": "弱势股", "net_amount": -15000.0, "net_amount_rate": -5.0, "buy_elg_amount": -8000.0},
            },
            moneyflow_ths_latest={
                "688041.SH": {"name": "海光信息", "net_amount": 90000.0, "net_d5_amount": 200000.0, "buy_lg_amount": 50000.0},
                "000066.SZ": {"name": "中国长城", "net_amount": 40000.0, "net_d5_amount": 80000.0, "buy_lg_amount": 20000.0},
                "300001.SZ": {"name": "弱势股", "net_amount": -12000.0, "net_d5_amount": -40000.0, "buy_lg_amount": -6000.0},
            },
            top_inst_latest=[
                {"trade_date": latest, "ts_code": "688041.SH", "exalter": "机构专用", "side": "0", "buy": 2e8, "sell": 0.0, "net_buy": 2e8},
                {"trade_date": latest, "ts_code": "688041.SH", "exalter": "高盛(中国)证券上海浦东营业部", "side": "0", "buy": 1e8, "sell": 0.0, "net_buy": 1e8},
                {"trade_date": latest, "ts_code": "300001.SZ", "exalter": "机构专用", "side": "1", "buy": 0.0, "sell": 1e8, "net_buy": -1e8},
            ],
            top_inst_prev2d=[],
            hm_detail_latest=[
                {"trade_date": latest, "ts_code": "688041.SH", "ts_name": "海光信息", "buy_amount": 8e7, "sell_amount": 0.0, "net_amount": 8e7, "hm_name": "游资甲"},
            ],
            hm_list_rows=[],
            theme_cons_map={"T1.DC": [{"ts_code": "688041.SH"}, {"ts_code": "000066.SZ"}]},
            top_themes_meta={"T1.DC": {"name": "算力芯片", "watch_level": "延续池"}},
            zt_codes_latest=set(),
            kcb50_pct_today=1.0,
        )
        self.assertGreaterEqual(len(res["items"]), 2)
        top = res["items"][0]
        self.assertEqual(top["ts_code"], "688041.SH")
        self.assertTrue(top["goldman_hit"])
        self.assertIn(top["tier"], {"A-重点观察", "B-候选"})
        by_code = {x["ts_code"]: x for x in res["items"]}
        self.assertIn("龙虎榜净卖出", by_code["300001.SZ"]["risk_flags"])

    def test_etf_thermometer_shares_components_and_states(self):
        ext_days = _make_days(date(2026, 10, 1), 40)
        sh_series = [{"trade_date": d, "close": 3000.0, "pct_chg": 0.0} for d in ext_days]
        etf_series = {}
        for code, *_rest in analytics.CORE_ETFS:
            if code == "159995.SZ":
                rows = [{"trade_date": d, "close": 1.0 + i * 0.01, "pct_chg": 0.8, "vol": 1e6, "amount": 5e5} for i, d in enumerate(ext_days)]
                rows[-1] = {"trade_date": ext_days[-1], "close": rows[-2]["close"] * 0.992, "pct_chg": -0.8, "vol": 6e5, "amount": 3e5}
            elif code == "588200.SH":
                rows = [{"trade_date": d, "close": 1.0 + i * 0.02, "pct_chg": 1.5, "vol": 1e6, "amount": 5e5} for i, d in enumerate(ext_days)]
                rows[-1] = {"trade_date": ext_days[-1], "close": rows[-2]["close"] * 1.045, "pct_chg": 4.5, "vol": 2e6, "amount": 1e6}
            elif code == "159516.SZ":
                rows = [{"trade_date": d, "close": 2.0 - i * 0.02, "pct_chg": -1.0, "vol": 1e6, "amount": 5e5} for i, d in enumerate(ext_days)]
                rows[-1] = {"trade_date": ext_days[-1], "close": rows[-2]["close"] * 0.96, "pct_chg": -4.0, "vol": 2e6, "amount": 9e5}
            else:
                price = 1.0
                rows = []
                for i, d in enumerate(ext_days):
                    step = -0.006 if i % 3 == 1 and i < len(ext_days) - 1 else 0.009
                    price = round(price * (1.0 + step), 4)
                    rows.append({"trade_date": d, "close": price, "pct_chg": round(step * 100, 2), "vol": 1e6, "amount": 5e5})
            etf_series[code] = rows

        res = analytics.build_etf_thermometer(
            etf_series, sh_series, ext_days[-1],
            etf_shares={"159995.SZ": {"share_1d_pct": 1.2, "share_5d_pct": 3.5}},
            etf_holdings={"159995.SZ": [{"symbol": "688256.SH"}, {"symbol": "002371.SZ"}]},
            daily_stock_latest={"688256.SH": {"pct_chg": 2.1, "amount": 5e5}, "002371.SZ": {"pct_chg": 1.5, "amount": 4e5}},
            moneyflow_dc_latest={"688256.SH": {"net_amount": 30000.0}, "002371.SZ": {"net_amount": 15000.0}},
            stock_basic_map={"688256.SH": {"name": "寒武纪"}, "002371.SZ": {"name": "北方华创"}},
        )
        by_code = {item["ts_code"]: item for item in res["items"]}
        self.assertEqual(by_code["159995.SZ"]["status"], "强趋势缩量回踩")
        self.assertEqual(by_code["159995.SZ"]["share_signal"], "顺势申购流入")
        self.assertEqual(by_code["159995.SZ"]["comp_up_ratio"], 100.0)
        self.assertEqual(by_code["159995.SZ"]["comp_fund_state"], "分歧承接")
        self.assertTrue(by_code["159995.SZ"]["core_stronger"])
        self.assertEqual(by_code["588200.SH"]["status"], "高潮减仓")
        self.assertEqual(by_code["159516.SZ"]["status"], "放量破位退潮")

    def test_build_snapshot_full_sample_boards_and_excel_export(self):
        """Regression test for Audit Defect #4 (all boards searchable) + Excel export validity."""
        ext_days = _make_days(date(2026, 10, 1), 40)
        days = ext_days[-20:]
        limit_days = ext_days[-21:]

        market_by_day = {
            d: {"date": analytics.iso_date(d), "up": 3200, "down": 1800, "flat": 100, "turnover_yi": 18000.0}
            for d in days
        }
        index_meta = {}
        boards_by_day = {d: {"行业": {}, "概念": {}} for d in days}
        for kind in ("行业", "概念"):
            for j in range(35):  # More than 25 to prove full-sample items (no 25-row truncation!)
                code = f"BK{kind[0]}{j}.DC"
                bname = "水产养殖" if (kind == "行业" and j == 34) else f"{kind}{j}"
                index_meta[code] = {
                    "ts_code": code, "name": bname, "idx_type": f"{kind}板块",
                    "leading": f"龙头{j}", "leading_pct": 9.9, "up_num": 20, "down_num": 5, "turnover_rate": 2.5,
                }
                for i, d in enumerate(days):
                    boards_by_day[d][kind][code] = {
                        "name": bname,
                        "pct_change": 1.0 if j == 0 else (-0.2 if j == 34 else 0.1),
                        "close": 1000.0 + i * (10.0 if j == 0 else -1.0 if j == 34 else 1.0),
                        "vol": 1_000_000.0 + i * (50_000.0 if j < 34 else -10_000.0),
                        "amount": 50_000_000_000.0 + i * (2_000_000_000.0 if j < 34 else -1_000_000_000.0),
                        "turnover_rate": 2.5,
                    }

        themes_by_day = {
            d: {
                f"TH{j}.DC": {
                    "name": f"半导体分支{j}", "pct_change": 1.0 if j == 0 else 0.2,
                    "hot": 700 + i * 10, "sort": 100 - i, "strength": 900 + i * 15,
                    "z_t_num": 2, "main_change_yi": 2.0 + i * 0.1, "lead_stock": "芯片龙", "lead_stock_pct": 10.0,
                }
                for j in range(6)
            }
            for i, d in enumerate(days)
        }
        index_series = {
            code: [{"trade_date": d, "close": 3000.0 + i * 5.0, "pct_chg": 0.4, "amount": 5e8} for i, d in enumerate(ext_days)]
            for code, _name in analytics.INDEX_BENCHMARKS
        }
        etf_series = {
            code: [{"trade_date": d, "close": 1.0 + i * 0.005, "pct_chg": 0.4, "vol": 1e6, "amount": 5e5} for i, d in enumerate(ext_days)]
            for code, *_rest in analytics.CORE_ETFS
        }
        limit_pools = _make_valid_limit_pools(limit_days)
        mkt_mf = {d: {"net_amount_yi": 50.0, "net_amount_rate": 0.3, "elg_amount_yi": 30.0, "lg_amount_yi": 20.0} for d in days}
        ind_mf_latest = {"行业": {"BK行0.DC": {"net_amount_yi": 12.5, "net_amount_rate": 2.4}}, "概念": {}}
        ind_mf_5d = {"行业": {"BK行0.DC": 35.0}, "概念": {}}

        snap = build_snapshot(
            days=days,
            market_by_day=market_by_day,
            boards_by_day=boards_by_day,
            themes_by_day=themes_by_day,
            index_meta=index_meta,
            index_series=index_series,
            limit_pools=limit_pools,
            limit_days=limit_days,
            mkt_moneyflow=mkt_mf,
            ind_moneyflow_latest=ind_mf_latest,
            ind_moneyflow_5d=ind_mf_5d,
            etf_series=etf_series,
        )
        self.assertEqual(snap["schema_version"], 5)
        # Full sample preserved: 35/35 including lowest-ranked "水产养殖"!
        self.assertEqual(len(snap["sectors"]["行业"]["items"]), 35)
        self.assertIn("水产养殖", [r["name"] for r in snap["sectors"]["行业"]["items"]])

        # Verify pure-stdlib Excel exporter generates valid OpenXML archives (combined + 4 split files)
        with TemporaryDirectory() as tmp:
            out_xlsx = Path(tmp) / "daily_report.xlsx"
            export_excel.export_combined_workbook(snap, out_xlsx)
            self.assertTrue(out_xlsx.is_file())
            with zipfile.ZipFile(out_xlsx) as zf:
                names = set(zf.namelist())
                self.assertIn("xl/workbook.xml", names)
                self.assertIn("xl/worksheets/sheet8.xml", names)
            split_paths = export_excel.export_four_workbooks(snap, Path(tmp))
            self.assertEqual(len(split_paths), 4)
            self.assertTrue(all(p.is_file() for p in split_paths))

    def test_nhnl_250d_identifies_new_high_and_new_low(self):
        all_days = _make_days(date(2025, 1, 1), 270)
        display_days = all_days[-20:]
        ohlc = {}
        for i, d in enumerate(all_days):
            # 000001.SZ steadily climbs -> 250d new high on latest day
            # 000002.SZ steadily falls -> 250d new low on latest day
            ohlc[d] = {
                "000001.SZ": [10.0 + i * 0.05, 10.2 + i * 0.05, 9.9 + i * 0.05, 10.1 + i * 0.05, 10.0 + (i - 1) * 0.05, 0.5, 50000.0],
                "000002.SZ": [50.0 - i * 0.1, 50.2 - i * 0.1, 49.8 - i * 0.1, 49.9 - i * 0.1, 50.0 - (i - 1) * 0.1, -0.5, 30000.0],
            }
        stock_basic = {
            "000001.SZ": {"name": "新高龙头", "industry": "半导体"},
            "000002.SZ": {"name": "新低样本", "industry": "地产"},
        }
        res = analytics_extra.build_nhnl_analysis(display_days, all_days, ohlc, stock_basic)
        self.assertEqual(len(res["series"]), 20)
        self.assertEqual(res["latest"]["nh_250"], 1)
        self.assertEqual(res["latest"]["nl_250"], 1)
        self.assertEqual(res["latest"]["nhnl_250"], 0)
        self.assertEqual(res["top_nh250_stocks"][0]["name"], "新高龙头")

    def test_margin_analysis_detects_persistent_outflow_risk(self):
        days = _make_days(date(2026, 11, 1), 25)
        days20 = days[-20:]
        margin_rows = []
        margin_detail = {}
        ohlc = {}
        hs300 = []
        for i, d in enumerate(days):
            # Market financing continuously outflows
            rzye = 1.8e12 - i * 8e9
            margin_rows.append({
                "trade_date": d, "exchange_id": "SSE",
                "rzye": rzye, "rzmre": 4.0e10, "rzche": 5.0e10, "rqye": 1e10, "rzrqye": rzye + 1e10,
            })
            hs300.append({"trade_date": d, "close": 4000.0 - i * 10.0})
            if d in days20:
                margin_detail[d] = {
                    "600001.SH": [5e8 - i * 5e6, 1e7, 2.5e7, 1e6, 0, 0, 0, 5e8],
                    "600002.SH": [5e8 + i * 5e6, 3e7, 1e7, 1e6, 0, 0, 0, 5e8],
                }
                ohlc[d] = {
                    "600001.SH": [10.0, 10.2, 9.5, 10.0 - i * 0.1, 10.0, -1.0, 200000.0],
                    "600002.SH": [10.0, 10.5, 9.9, 10.0 + i * 0.1, 10.0, 1.0, 200000.0],
                }
        res = analytics_extra.build_margin_analysis(
            margin_rows=margin_rows,
            margin_detail_by_day=margin_detail,
            margin_days_20=days20,
            daily_ohlc_by_day=ohlc,
            daily_basic_latest={"600001.SH": {"circ_mv": 400000.0}, "600002.SH": {"circ_mv": 400000.0}},
            stock_basic_map={"600001.SH": {"name": "流出风险股", "industry": "软件"}, "600002.SH": {"name": "流入强势股", "industry": "芯片"}},
            hs300_series=hs300,
        )
        self.assertGreater(res["summary"]["market_risk_score"], 40.0)
        self.assertEqual(res["high_risk_stocks"][0]["ts_code"], "600001.SH")
        self.assertEqual(res["high_risk_stocks"][0]["price_flow_signal"], "流出且下跌")
        self.assertEqual(res["inflow_stocks"][0]["ts_code"], "600002.SH")

    def test_sw_valuation_10y_percentiles_and_double_low(self):
        cls = [
            {"index_code": "801080.SI", "industry_name": "电子", "parent_code": "0", "level": "L1", "industry_code": "270000"},
            {"index_code": "801081.SI", "industry_name": "半导体", "parent_code": "270000", "level": "L2", "industry_code": "270100"},
        ]
        days = _make_days(date(2024, 1, 1), 100)
        latest = days[-1]
        # Latest PE & PB are near the bottom of history -> double_low=True, zone=极低估
        series_map = {
            "801080.SI": [[d, 50.0 - i * 0.35, 5.0 - i * 0.035, 3000.0 + i, 0.5, 5000000.0] for i, d in enumerate(days)],
            "801081.SI": [[d, 20.0 + i * 0.6, 2.0 + i * 0.05, 2000.0 + i, 1.0, 2000000.0] for i, d in enumerate(days)],
        }
        res = analytics_extra.build_sw_valuation(cls, series_map, latest)
        l1 = res["levels"]["L1"][0]
        l2 = res["levels"]["L2"][0]
        self.assertTrue(l1["double_low"])
        self.assertEqual(l1["zone"], "极低估")
        self.assertEqual(l2["parent_name"], "电子")
        self.assertEqual(l2["zone"], "极高估")

    def test_earnings_gap_and_cash_rich_pipeline(self):
        all_days = _make_days(date(2026, 9, 1), 100)
        latest = all_days[-1]
        ann_day = all_days[-10]
        next_day = all_days[-9]
        periods_info = analytics_extra.infer_active_periods(latest)
        lf = periods_info["latest_formal"][0]
        q_prev = analytics_extra.prev_quarter(lf)
        q_p2 = analytics_extra.prev_quarter(q_prev)
        q_p3 = analytics_extra.prev_quarter(q_p2)
        yoy_lf = f"{int(lf[:4]) - 1}{lf[4:]}"
        yoy_prev = analytics_extra.prev_quarter(yoy_lf)

        # Build cumulative dedt profits yielding strong single-quarter YoY (>100%) and QoQ (>0)
        fina_by_p = {
            yoy_prev: [{"ts_code": "000001.SZ", "ann_date": "20250820", "end_date": yoy_prev, "profit_dedt": 1.0e8, "ebit": 1.2e8, "fcff": 0.5e8, "netprofit_yoy": 20.0, "dt_netprofit_yoy": 20.0, "ocf_yoy": 15.0, "roe": 8.0}],
            yoy_lf: [{"ts_code": "000001.SZ", "ann_date": "20251020", "end_date": yoy_lf, "profit_dedt": 2.0e8, "ebit": 2.2e8, "fcff": None, "netprofit_yoy": 25.0, "dt_netprofit_yoy": 25.0, "ocf_yoy": 20.0, "roe": 12.0}],
            q_p3: [{"ts_code": "000001.SZ", "ann_date": "20260420", "end_date": q_p3, "profit_dedt": 3.5e8, "ebit": 4.0e8, "fcff": 1.0e8, "netprofit_yoy": 30.0, "dt_netprofit_yoy": 30.0, "ocf_yoy": 20.0, "roe": 14.0}],
            q_p2: [{"ts_code": "000001.SZ", "ann_date": "20260425", "end_date": q_p2, "profit_dedt": 1.5e8, "ebit": 1.8e8, "fcff": None, "netprofit_yoy": 40.0, "dt_netprofit_yoy": 40.0, "ocf_yoy": 25.0, "roe": 5.0}],
            q_prev: [{"ts_code": "000001.SZ", "ann_date": "20260820", "end_date": q_prev, "profit_dedt": 3.5e8, "ebit": 4.0e8, "fcff": 2.0e8, "netprofit_yoy": 60.0, "dt_netprofit_yoy": 60.0, "ocf_yoy": 35.0, "roe": 10.0}],
            lf: [{"ts_code": "000001.SZ", "ann_date": ann_day, "end_date": lf, "profit_dedt": 7.5e8, "ebit": 8.5e8, "fcff": None, "netprofit_yoy": 150.0, "dt_netprofit_yoy": 150.0, "ocf_yoy": 80.0, "roe": 18.0}],
        }
        bal_by_p = {lf: [{"ts_code": "000001.SZ", "ann_date": ann_day, "end_date": lf, "money_cap": 10e8, "trad_asset": 2e8, "total_ncl": 3e8}]}
        cf_by_p = {lf: [{"ts_code": "000001.SZ", "ann_date": ann_day, "end_date": lf, "n_cashflow_act": 6e8, "c_pay_acq_const_fiolta": 1e8}]}
        ohlc = {d: {"000001.SZ": [20.0, 20.5, 19.5, 20.0, 20.0, 0.0, 100000.0]} for d in all_days}
        # Next day after announcement gaps up +5.0%
        ohlc[next_day]["000001.SZ"] = [21.0, 22.0, 20.8, 21.8, 20.0, 9.0, 200000.0]
        bench = [{"trade_date": d, "close": 4000.0} for d in all_days]

        res = analytics_extra.build_earnings_gap_analysis(
            latest_day=latest,
            periods_info=periods_info,
            fina_rows_by_period=fina_by_p,
            forecast_rows_by_period={},
            express_rows_by_period={},
            balance_rows_by_period=bal_by_p,
            cashflow_rows_by_period=cf_by_p,
            all_days=all_days,
            daily_ohlc_by_day=ohlc,
            daily_basic_latest={"000001.SZ": {"total_mv": 1500000.0}},  # 150 亿
            stock_basic_map={"000001.SZ": {"name": "业绩断层股", "industry": "通信"}},
            bench_series=bench,
        )
        self.assertEqual(len(res["strategy"]), 1)
        row = res["strategy"][0]
        self.assertEqual(row["gap_pct"], 5.0)
        self.assertIn("重点候选", row["signal"])
        self.assertEqual(row["dual_tag"], "主筛选1·高优")
        self.assertEqual(len(res["cash_rich"]), 1)
        self.assertEqual(res["cash_rich"][0]["lynch_fcf_yi"], 5.0)
        self.assertEqual(res["cash_rich"][0]["net_cash_yi"], 9.0)

    def test_style_radar_intraday_structure_and_global_gate_constraint(self):
        days = _make_days(date(2026, 11, 20), 6)
        latest = days[-1]
        ohlc = {d: {} for d in days}
        for i, d in enumerate(days):
            amt = 100000.0 if i < 5 else 150000.0
            # Tech stock closes near high on rising volume
            ohlc[d]["688001.SH"] = [10.0, 10.6, 9.95, 10.55, 10.0, 5.5, amt]
            # Non-tech stock gaps up and fades hard on heavy volume
            ohlc[d]["600519.SH"] = [10.4, 10.5, 9.7, 9.8, 10.0, -2.0, amt]
        etf_items = [
            {"ts_code": "159995.SZ", "style": "科技", "status": "主升延续", "close": 1.5, "pct_chg": 2.2, "ret5": 5.0, "amount_ratio5": 1.3, "stale": False},
            {"ts_code": "512690.SH", "style": "非科技", "status": "放量破位退潮", "close": 1.0, "pct_chg": -1.8, "ret5": -4.0, "amount_ratio5": 1.4, "stale": False},
        ]
        etf_series = {
            "159995.SZ": [{"trade_date": latest, "open": 1.47, "high": 1.51, "low": 1.46, "close": 1.50, "pre_close": 1.468}],
            "512690.SH": [{"trade_date": latest, "open": 1.03, "high": 1.04, "low": 0.99, "close": 1.00, "pre_close": 1.018}],
        }
        control = {"regime": "EXTREME_WEAK", "regime_label": "极弱环境", "entry_allowed": False, "max_exposure_pct": 10}
        res = analytics_extra.build_style_radar(
            days=days,
            control=control,
            candidates_data={"items": [{"ts_code": "688001.SH", "name": "芯片测试", "themes": ["半导体"]}, {"ts_code": "600519.SH", "name": "白酒测试", "themes": ["白酒"]}]},
            etf_data={"items": etf_items},
            etf_series=etf_series,
            etf_holdings={},
            daily_ohlc_by_day=ohlc,
            stock_basic_map={"688001.SH": {"name": "芯片测试", "industry": "半导体"}, "600519.SH": {"name": "白酒测试", "industry": "白酒"}},
            theme_cons_map={},
            top_themes_meta={},
            zt_codes_latest=set(),
        )
        self.assertEqual(res["judgement"], "科技相对占优")
        self.assertGreater(res["gates"]["科技"]["score"], res["gates"]["非科技"]["score"])
        # Even though tech style itself is strong, global gate forbids new entries!
        self.assertFalse(res["gates"]["科技"]["entry_allowed"])
        self.assertLessEqual(res["gates"]["科技"]["max_exposure_pct"], 10.0)
        self.assertIn("不开新仓", res["gates"]["科技"]["action"])

    def test_resilience_pool_requires_both_weak_and_strong_outperformance(self):
        days = _make_days(date(2026, 12, 1), 4)
        idx_series = {
            "000001.SH": [
                {"trade_date": days[0], "pct_chg": -1.5},
                {"trade_date": days[1], "pct_chg": -0.8},
                {"trade_date": days[2], "pct_chg": 1.2},
                {"trade_date": days[3], "pct_chg": 0.9},
            ],
            "000688.SH": [
                {"trade_date": days[0], "pct_chg": -2.0},
                {"trade_date": days[1], "pct_chg": -1.0},
                {"trade_date": days[2], "pct_chg": 2.0},
                {"trade_date": days[3], "pct_chg": 1.5},
            ],
        }
        # 000001.SZ beats BOTH indices on every weak and strong day -> selected
        # 000002.SZ only beats on weak days, lags on strong days -> excluded
        ohlc = {
            days[0]: {"000001.SZ": [10, 10.2, 9.9, 10.1, 10.0, 1.0, 50000], "000002.SZ": [10, 10.1, 9.9, 10.0, 10.0, 0.0, 50000]},
            days[1]: {"000001.SZ": [10.1, 10.3, 10.0, 10.2, 10.1, 1.0, 50000], "000002.SZ": [10.0, 10.1, 9.9, 10.0, 10.0, 0.0, 50000]},
            days[2]: {"000001.SZ": [10.2, 10.8, 10.2, 10.7, 10.2, 4.9, 80000], "000002.SZ": [10.0, 10.1, 9.9, 10.05, 10.0, 0.5, 50000]},
            days[3]: {"000001.SZ": [10.7, 11.2, 10.6, 11.1, 10.7, 3.7, 90000], "000002.SZ": [10.05, 10.1, 9.9, 10.05, 10.05, 0.0, 50000]},
        }
        res = analytics_extra.build_resilience_pool(
            days=days,
            index_series=idx_series,
            daily_ohlc_by_day=ohlc,
            stock_basic_map={"000001.SZ": {"name": "韧性龙头", "industry": "通信"}, "000002.SZ": {"name": "仅抗跌股", "industry": "公用"}},
            daily_basic_latest={"000001.SZ": {"circ_mv": 500000.0}},
            moneyflow_dc_latest={"000001.SZ": {"net_amount": 3000.0, "net_amount_rate": 12.0}},
            moneyflow_ths_latest={"000001.SZ": {"net_d5_amount": 10000.0}},
            theme_cons_map={},
            top_themes_meta={},
            limit_pools={},
        )
        self.assertEqual(res["summary"]["total"], 1)
        self.assertEqual(res["items"][0]["name"], "韧性龙头")
        self.assertEqual(res["items"][0]["down_hits"], 2)
        self.assertEqual(res["items"][0]["up_hits"], 2)
