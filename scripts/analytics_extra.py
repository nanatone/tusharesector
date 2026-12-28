"""Extended v4 analytical engines (pure Python stdlib, zero external dependencies).

Ports four modules from the original local Tushare quant repository:
1. NHNL 20 / 65 / 250-day New High - New Low breadth indicator (`NHNL_Python_MongoDB_方案.py`)
2. Margin balance & net-outflow risk monitor (`analyze_margin_trends.py`)
3. Shenwan L1 / L2 / L3 10-year PE/PB valuation percentiles (`ValuationPEPB_L1_utils` / `generate_l2l3_valuation.py`)
4. Net-income gap pipeline (`run_net_income_duanceng_pipeline.py` = `net_income_workbook` +
   `filter_net_income_dual_strategies` + `screen_cash_rich_companies`)
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import math
import re

try:
    from scripts import analytics
except ImportError:
    import analytics


NHNL_PERIODS = (20, 65, 250)


def _clip(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _safe_div(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or abs(den) < 1e-12:
        return None
    return num / den


def _median_sorted(vals: list[float]) -> float | None:
    if not vals:
        return None
    n = len(vals)
    mid = n // 2
    return vals[mid] if n % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def _percentile_le(vals: list[float], cur: float) -> float | None:
    if not vals:
        return None
    le = sum(1 for x in vals if x <= cur)
    return round(le / len(vals) * 100.0, 1)


def _date_add_days(day_str: str, delta: int) -> str:
    dt = datetime.strptime(day_str, "%Y%m%d") + timedelta(days=delta)
    return dt.strftime("%Y%m%d")


# ── 1. NHNL 20 / 65 / 250-Day New High - New Low ─────────────────────────────

def build_nhnl_analysis(
    display_days: list[str],
    all_days: list[str],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    stock_basic_map: dict[str, dict] | None = None,
) -> dict:
    """Compute 20d / 65d / 250d intraday high_low NHNL over the 20 display days.

    `daily_ohlc_by_day[day][ts_code] = [open, high, low, close, pre_close, pct_chg, amount]`.
    """
    names_map = stock_basic_map or {}
    display_set = set(display_days)
    latest_day = display_days[-1]

    # Build per-stock chronological arrays once for fast slicing
    per_stock_dates: dict[str, list[str]] = defaultdict(list)
    per_stock_highs: dict[str, list[float]] = defaultdict(list)
    per_stock_lows: dict[str, list[float]] = defaultdict(list)
    per_stock_close: dict[str, list[float]] = defaultdict(list)
    per_stock_pct: dict[str, list[float]] = defaultdict(list)
    per_stock_amt: dict[str, list[float]] = defaultdict(list)

    for td in all_days:
        day_map = daily_ohlc_by_day.get(td)
        if not day_map:
            continue
        for code, rec in day_map.items():
            # rec: [o, h, l, c, pc, pct, amt]
            if len(rec) < 7:
                continue
            hi, lo = rec[1], rec[2]
            if hi is None or lo is None or hi <= 0 or lo <= 0:
                continue
            per_stock_dates[code].append(td)
            per_stock_highs[code].append(float(hi))
            per_stock_lows[code].append(float(lo))
            per_stock_close[code].append(float(rec[3]))
            per_stock_pct[code].append(float(rec[5]))
            per_stock_amt[code].append(float(rec[6]))

    stats: dict[str, dict[int, list[int]]] = {
        td: {p: [0, 0, 0] for p in NHNL_PERIODS}  # [nh, nl, valid]
        for td in display_days
    }
    nh250_stocks_latest: list[dict] = []

    for code, dates in per_stock_dates.items():
        highs = per_stock_highs[code]
        lows = per_stock_lows[code]
        n = len(dates)
        # Only inspect tail indices that fall in display_set
        start_scan = max(0, n - len(display_days) - 5)
        for idx in range(start_scan, n):
            td = dates[idx]
            if td not in display_set:
                continue
            cur_h = highs[idx]
            cur_l = lows[idx]
            day_stat = stats[td]
            for p in NHNL_PERIODS:
                avail = min(idx, p)
                min_req = max(10, int(p * 0.5))
                if avail < min_req:
                    continue
                st = day_stat[p]
                st[2] += 1
                win_start = idx - avail
                prev_max_h = max(highs[win_start:idx])
                prev_min_l = min(lows[win_start:idx])
                is_nh = cur_h >= prev_max_h
                is_nl = cur_l <= prev_min_l
                if is_nh:
                    st[0] += 1
                    if p == 250 and td == latest_day:
                        sb = names_map.get(code, {})
                        sname = str(sb.get("name") or code)
                        if not analytics.is_st_name(sname):
                            nh250_stocks_latest.append({
                                "ts_code": code,
                                "name": sname,
                                "industry": str(sb.get("industry") or ""),
                                "close": round(per_stock_close[code][idx], 2),
                                "pct_chg": round(per_stock_pct[code][idx], 2),
                                "amount_yi": round(per_stock_amt[code][idx] / 100_000.0, 2),
                            })
                if is_nl:
                    st[1] += 1

    series: list[dict] = []
    for td in display_days:
        row: dict = {"date": analytics.iso_date(td)}
        for p in NHNL_PERIODS:
            nh, nl, valid = stats[td][p]
            row[f"nh_{p}"] = nh
            row[f"nl_{p}"] = nl
            row[f"nhnl_{p}"] = nh - nl
            row[f"valid_{p}"] = valid
            row[f"nh_ratio_{p}"] = round(nh / valid * 100.0, 2) if valid else 0.0
            row[f"nl_ratio_{p}"] = round(nl / valid * 100.0, 2) if valid else 0.0
        series.append(row)

    latest = dict(series[-1]) if series else {}
    nhnl250 = latest.get("nhnl_250", 0)
    nhr250 = latest.get("nh_ratio_250", 0.0)
    nlr250 = latest.get("nl_ratio_250", 0.0)
    if nhnl250 >= 150 or (nhr250 >= 3.0 and nhr250 > nlr250 * 2.5):
        state_label = "强势扩张"
    elif nhnl250 >= 30 and nhr250 >= nlr250:
        state_label = "温和偏多"
    elif nhnl250 <= -150 or (nlr250 >= 3.0 and nlr250 > nhr250 * 2.5):
        state_label = "冰点杀跌"
    elif nhnl250 <= -30 and nlr250 > nhr250:
        state_label = "弱势收缩"
    else:
        state_label = "中性震荡"
    latest["state_label"] = state_label

    nh250_stocks_latest.sort(key=lambda r: (-r["pct_chg"], -r["amount_yi"], r["ts_code"]))
    return {
        "latest": latest,
        "series": series,
        "top_nh250_stocks": nh250_stocks_latest[:30],
    }


# ── 2. Margin Balance & Net-Outflow Risk Analysis (analyze_margin_trends.py) ─

MARGIN_REQUIRED_EXCHANGES = frozenset({"SSE", "SZSE", "BSE"})


def assess_margin_coverage(margin_rows: list[dict]) -> dict:
    """Identify dates with a comparable full-market exchange set."""
    exchanges_by_day: dict[str, set[str]] = defaultdict(set)
    for row in margin_rows:
        day = str(row.get("trade_date") or "").strip()
        exchange = str(row.get("exchange_id") or "").strip()
        if day and exchange:
            exchanges_by_day[day].add(exchange)

    source_dates = sorted(exchanges_by_day)
    if any(MARGIN_REQUIRED_EXCHANGES.issubset(exchanges_by_day[day]) for day in source_dates):
        expected_exchanges = MARGIN_REQUIRED_EXCHANGES
    else:
        recent_sets = [frozenset(exchanges_by_day[day]) for day in source_dates[-20:]]
        expected_exchanges = (
            max(Counter(recent_sets), key=lambda item: (Counter(recent_sets)[item], len(item)))
            if recent_sets else frozenset()
        )
    complete_dates = [
        day for day in source_dates
        if expected_exchanges.issubset(exchanges_by_day[day])
    ]
    latest_source_day = source_dates[-1] if source_dates else ""
    latest_complete_day = complete_dates[-1] if complete_dates else ""
    latest_exchanges = exchanges_by_day.get(latest_source_day, set())
    missing = sorted(expected_exchanges - latest_exchanges)
    degraded = bool(latest_source_day and latest_source_day != latest_complete_day)

    if degraded and latest_complete_day:
        note = (
            f"两融总量最新源数据 {analytics.iso_date(latest_source_day)} "
            f"仅覆盖 {'、'.join(sorted(latest_exchanges)) or '无'}，"
            f"缺少 {'、'.join(missing)}，"
            f"回退至最后完整日 {analytics.iso_date(latest_complete_day)}"
            f"（{'/'.join(sorted(expected_exchanges))}）。"
        )
    elif latest_complete_day:
        note = (
            f"两融总量已覆盖 {'/'.join(sorted(expected_exchanges))}，"
            f"完整日 {analytics.iso_date(latest_complete_day)}。"
        )
    else:
        note = "两融总量没有可比交易日。"

    return {
        "complete_dates": complete_dates,
        "latest_source_day": latest_source_day,
        "latest_complete_day": latest_complete_day,
        "latest_exchanges": sorted(latest_exchanges),
        "expected_exchanges": sorted(expected_exchanges),
        "missing_exchanges": missing,
        "coverage_status": "degraded" if degraded else ("complete" if latest_complete_day else "unavailable"),
        "coverage_note": note,
    }


def build_margin_analysis(
    margin_rows: list[dict],
    margin_detail_by_day: dict[str, dict[str, list[float | None]]],
    margin_days_20: list[str],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    daily_basic_latest: dict[str, dict],
    stock_basic_map: dict[str, dict],
    hs300_series: list[dict],
) -> dict:
    """Compute market margin balance trend, 250d percentile, 0-100 risk score & stock risk table."""
    # 1. Aggregate market margin by trade_date across exchanges (SSE + SZSE + BSE)
    coverage = assess_margin_coverage(margin_rows)
    complete_dates = set(coverage["complete_dates"])
    agg: dict[str, list[float]] = {}
    seen_ex: set[tuple[str, str]] = set()
    for r in margin_rows:
        td = str(r.get("trade_date") or "").strip()
        ex = str(r.get("exchange_id") or "").strip()
        if td not in complete_dates or ex not in coverage["expected_exchanges"] or (td, ex) in seen_ex:
            continue
        seen_ex.add((td, ex))
        bucket = agg.setdefault(td, [0.0, 0.0, 0.0, 0.0, 0.0])  # rzye, rzmre, rzche, rqye, rzrqye
        bucket[0] += analytics.opt_float(r.get("rzye")) or 0.0
        bucket[1] += analytics.opt_float(r.get("rzmre")) or 0.0
        bucket[2] += analytics.opt_float(r.get("rzche")) or 0.0
        bucket[3] += analytics.opt_float(r.get("rqye")) or 0.0
        bucket[4] += analytics.opt_float(r.get("rzrqye")) or 0.0

    mkt_dates = sorted(agg.keys())
    if not mkt_dates:
        return {"summary": None, "series": [], "high_risk_stocks": [], "inflow_stocks": []}

    mkt_rows: list[dict] = []
    rzyes: list[float] = []
    rz_nets: list[float] = []
    for i, td in enumerate(mkt_dates):
        rzye, rzmre, rzche, rqye, rzrqye = agg[td]
        rz_net = rzmre - rzche
        rzyes.append(rzye)
        rz_nets.append(rz_net)

        ma20 = sum(rzyes[max(0, i - 19): i + 1]) / min(20, i + 1)
        ma60 = sum(rzyes[max(0, i - 59): i + 1]) / min(60, i + 1)
        net_5d = sum(rz_nets[max(0, i - 4): i + 1]) if i >= 4 else sum(rz_nets[: i + 1])
        net_20d = sum(rz_nets[max(0, i - 19): i + 1]) if i >= 19 else sum(rz_nets[: i + 1])
        chg_5d = (rzye / rzyes[i - 5] - 1.0) if i >= 5 and rzyes[i - 5] > 0 else None
        chg_20d = (rzye / rzyes[i - 20] - 1.0) if i >= 20 and rzyes[i - 20] > 0 else None
        neg_days_20 = sum(1 for v in rz_nets[max(0, i - 19): i + 1] if v < 0)
        # Positive accel means recent 5d daily net flow worsened vs prior 15d daily average
        if i >= 19:
            rec5_avg = net_5d / 5.0
            prev15_avg = (net_20d - net_5d) / 15.0
            accel_5d = prev15_avg - rec5_avg
        else:
            accel_5d = 0.0

        win250 = rzyes[max(0, i - 249): i + 1]
        pct_250 = _percentile_le(win250, rzye)

        mkt_rows.append({
            "trade_date": td,
            "date": analytics.iso_date(td),
            "rzye": rzye,
            "rzye_yi": round(rzye / 1e8, 2),
            "rqye_yi": round(rqye / 1e8, 2),
            "rzrqye_yi": round(rzrqye / 1e8, 2),
            "rzmre_yi": round(rzmre / 1e8, 2),
            "rzche_yi": round(rzche / 1e8, 2),
            "rz_net": rz_net,
            "rz_net_yi": round(rz_net / 1e8, 2),
            "rz_net_5d": net_5d,
            "rz_net_5d_yi": round(net_5d / 1e8, 2),
            "rz_net_20d": net_20d,
            "rz_net_20d_yi": round(net_20d / 1e8, 2),
            "rzye_ma20_yi": round(ma20 / 1e8, 2),
            "rzye_ma60_yi": round(ma60 / 1e8, 2),
            "rzye_chg_5d": round(chg_5d * 100.0, 2) if chg_5d is not None else None,
            "rzye_chg_20d": round(chg_20d * 100.0, 2) if chg_20d is not None else None,
            "rzye_chg_20d_dec": chg_20d,
            "rzye_250d_pct": pct_250,
            "neg_days_20": neg_days_20,
            "outflow_accel_5d": accel_5d,
        })

    latest_mkt = mkt_rows[-1]
    latest_margin_day = latest_mkt["trade_date"]

    # 2. Stock-level margin outflow risk over latest 20 margin_detail days
    valid_md_days = [
        d for d in sorted(margin_days_20)
        if d in margin_detail_by_day and d in complete_dates and d <= latest_margin_day
    ]
    days5_md = valid_md_days[-5:]
    days20_md = valid_md_days[-20:]
    latest_md_day = valid_md_days[-1] if valid_md_days else ""

    # Gather per-stock histories across valid_md_days
    stock_md: dict[str, list[tuple[str, float, float, float, float]]] = defaultdict(list)
    for d in days20_md:
        day_map = margin_detail_by_day.get(d, {})
        for code, rec in day_map.items():
            # rec: [rzye, rzmre, rzche, rqye, rqyl, rqchl, rqmcl, rzrqye]
            rzye_s = float(rec[0] or 0.0)
            rzmre_s = float(rec[1] or 0.0)
            rzche_s = float(rec[2] or 0.0)
            rqye_s = float(rec[3] or 0.0)
            stock_md[code].append((d, rzye_s, rzmre_s, rzche_s, rqye_s))

    days5_set = set(days5_md)
    raw_stocks: list[dict] = []
    outflow_latest_cnt = inflow_latest_cnt = 0
    latest_outflow_sum = latest_inflow_sum = 0.0

    for code, hist in stock_md.items():
        if not hist:
            continue
        sb = stock_basic_map.get(code)
        if not sb:
            # Skip ETFs/funds in stock margin risk table (stock_basic only has A-shares)
            continue
        sname = str(sb.get("name") or code)
        if analytics.is_st_name(sname):
            continue

        last_d, rzye_lat, rzmre_lat, rzche_lat, rqye_lat = hist[-1]
        rz_net_lat = rzmre_lat - rzche_lat
        if last_d == latest_md_day:
            if rz_net_lat < 0:
                outflow_latest_cnt += 1
                latest_outflow_sum += -rz_net_lat
            elif rz_net_lat > 0:
                inflow_latest_cnt += 1
                latest_inflow_sum += rz_net_lat

        nets_20 = [m - c for _, _, m, c, _ in hist]
        nets_5 = [m - c for d, _, m, c, _ in hist if d in days5_set]
        if len(nets_20) < 5:
            continue

        rz_net_20d = sum(nets_20)
        rz_net_5d = sum(nets_5) if nets_5 else 0.0
        neg_days_5 = sum(1 for v in nets_5 if v < 0)
        neg_days_20 = sum(1 for v in nets_20 if v < 0)
        neg_ratio_20 = neg_days_20 / len(nets_20)

        first_rzye = hist[0][1]
        rzye_chg_20d = (rzye_lat / first_rzye - 1.0) if first_rzye > 0 else None
        h5_first = next((r for d, r, _, _, _ in hist if d in days5_set), None)
        rzye_chg_5d = (rzye_lat / h5_first - 1.0) if (h5_first and h5_first > 0) else None

        rec5_daily = rz_net_5d / len(nets_5) if nets_5 else 0.0
        prev_cnt = len(nets_20) - len(nets_5)
        prev_daily = (rz_net_20d - rz_net_5d) / prev_cnt if prev_cnt > 0 else rec5_daily
        accel_5d = prev_daily - rec5_daily

        # Price & amount over the same 20d / 5d days from daily_ohlc_by_day
        amt_20_yuan = 0.0
        amt_5_yuan = 0.0
        closes_20: list[float] = []
        closes_5: list[float] = []
        pct_lat = None
        for d in days20_md:
            ohlc = daily_ohlc_by_day.get(d, {}).get(code)
            if not ohlc:
                continue
            c_px, amt_qian = float(ohlc[3]), float(ohlc[6])
            amt_20_yuan += amt_qian * 1000.0
            closes_20.append(c_px)
            if d in days5_set:
                amt_5_yuan += amt_qian * 1000.0
                closes_5.append(c_px)
            pct_lat = float(ohlc[5])

        ret_20d = (closes_20[-1] / closes_20[0] - 1.0) if len(closes_20) >= 2 and closes_20[0] > 0 else None
        ret_5d = (closes_5[-1] / closes_5[0] - 1.0) if len(closes_5) >= 2 and closes_5[0] > 0 else None
        rz_outflow_20d = max(-rz_net_20d, 0.0)
        rz_outflow_5d = max(-rz_net_5d, 0.0)
        outflow_amt_ratio_20 = (rz_outflow_20d / amt_20_yuan) if amt_20_yuan > 0 else 0.0
        net_amt_ratio_20 = (rz_net_20d / amt_20_yuan) if amt_20_yuan > 0 else None

        db = daily_basic_latest.get(code, {})
        circ_mv_wan = db.get("circ_mv")
        rzye_mv_ratio = (rzye_lat / (circ_mv_wan * 10000.0)) if (circ_mv_wan and circ_mv_wan > 0) else None
        rqye_mv_ratio = (rqye_lat / (circ_mv_wan * 10000.0)) if (circ_mv_wan and circ_mv_wan > 0) else None

        raw_stocks.append({
            "ts_code": code,
            "name": sname,
            "industry": str(sb.get("industry") or ""),
            "rzye_yi": round(rzye_lat / 1e8, 2),
            "rz_net_1d_yi": round(rz_net_lat / 1e8, 2),
            "rz_net_5d": rz_net_5d,
            "rz_net_5d_yi": round(rz_net_5d / 1e8, 2),
            "rz_net_20d": rz_net_20d,
            "rz_net_20d_yi": round(rz_net_20d / 1e8, 2),
            "rz_outflow_5d": rz_outflow_5d,
            "rz_outflow_20d": rz_outflow_20d,
            "outflow_amt_ratio_20": outflow_amt_ratio_20,
            "net_amt_ratio_20_pct": round(net_amt_ratio_20 * 100.0, 2) if net_amt_ratio_20 is not None else None,
            "rzye_chg_5d_pct": round(rzye_chg_5d * 100.0, 2) if rzye_chg_5d is not None else None,
            "rzye_chg_20d": rzye_chg_20d,
            "rzye_chg_20d_pct": round(rzye_chg_20d * 100.0, 2) if rzye_chg_20d is not None else None,
            "neg_days_5": neg_days_5,
            "neg_days_20": neg_days_20,
            "neg_ratio_20": neg_ratio_20,
            "accel_5d": accel_5d,
            "ret_5d_pct": round(ret_5d * 100.0, 2) if ret_5d is not None else None,
            "ret_20d": ret_20d,
            "ret_20d_pct": round(ret_20d * 100.0, 2) if ret_20d is not None else None,
            "pct_today": round(pct_lat, 2) if pct_lat is not None else None,
            "rzye_mv_pct": round(rzye_mv_ratio * 100.0, 2) if rzye_mv_ratio is not None else None,
            "rqye_mv_ratio": rqye_mv_ratio,
        })

    # Compute percentile ranks matching analyze_margin_trends.py lines 790-798
    r_out20 = analytics.positive_percentile_ranks([s["rz_outflow_20d"] for s in raw_stocks])
    r_out5 = analytics.positive_percentile_ranks([s["rz_outflow_5d"] for s in raw_stocks])
    r_int20 = analytics.positive_percentile_ranks([s["outflow_amt_ratio_20"] for s in raw_stocks])
    r_bal = analytics.positive_percentile_ranks([max(-(s["rzye_chg_20d"] or 0.0), 0.0) for s in raw_stocks])
    r_acc = analytics.positive_percentile_ranks([max(s["accel_5d"], 0.0) for s in raw_stocks])
    r_px = analytics.positive_percentile_ranks([max(-(s["ret_20d"] or 0.0), 0.0) for s in raw_stocks])

    scored_stocks: list[dict] = []
    outflow_5d_cnt = outflow_20d_cnt = persistent_cnt = accel_cnt = flow_down_cnt = 0
    high_risk_cnt = med_high_cnt = 0
    total_outflow_20d = 0.0
    outflow_20d_list: list[float] = []

    for i, s in enumerate(raw_stocks):
        sc = round(
            20.0 * r_out20[i]
            + 10.0 * r_out5[i]
            + 20.0 * r_int20[i]
            + 15.0 * r_bal[i]
            + 15.0 * _clip(s["neg_ratio_20"], 0.0, 1.0)
            + 10.0 * r_acc[i]
            + 10.0 * r_px[i],
            2,
        )
        n5, n20, acc, chg20 = s["rz_net_5d"], s["rz_net_20d"], s["accel_5d"], s["rzye_chg_20d"]
        if n5 < 0 and n20 < 0:
            status = "持续且加速流出" if acc > 0 else "持续净流出"
        elif n5 < 0:
            status = "短期转弱"
        elif n20 < 0:
            status = "中期流出、短期缓和"
        elif chg20 is not None and chg20 <= -0.03:
            status = "融资余额明显下降"
        else:
            status = "无明显净流出"

        if sc >= 75:
            level = "高风险"
            high_risk_cnt += 1
        elif sc >= 60:
            level = "中高风险"
            med_high_cnt += 1
        elif sc >= 40:
            level = "中风险"
        elif status != "无明显净流出":
            level = "低风险"
        else:
            level = "暂无明显风险"

        r20 = s["ret_20d"]
        if r20 is None:
            pf_sig = "数据不足"
        elif n20 < 0 and r20 < 0:
            pf_sig = "流出且下跌"
        elif n20 < 0:
            pf_sig = "流出但上涨"
        elif r20 < 0:
            pf_sig = "流入但下跌"
        else:
            pf_sig = "流入且上涨"

        reasons: list[str] = []
        if s["rz_outflow_20d"] > 0:
            reasons.append(f"20日净流出{s['rz_outflow_20d'] / 1e8:.2f}亿")
        if s["outflow_amt_ratio_20"] > 0:
            reasons.append(f"占成交{s['outflow_amt_ratio_20'] * 100:.1f}%")
        if s["neg_days_20"] >= 10:
            reasons.append(f"20日流出{s['neg_days_20']}天")
        if chg20 is not None and chg20 < 0:
            reasons.append(f"余额降{abs(chg20) * 100:.1f}%")
        if acc > 0:
            reasons.append(f"近5日加速流出")
        if r20 is not None and r20 < 0:
            reasons.append(f"同期跌{abs(r20) * 100:.1f}%")

        tags: list[str] = []
        if (s["rzye_mv_pct"] or 0) >= 8.0:
            tags.append("融资拥挤")
        if r20 is not None and chg20 is not None and r20 < -0.03 and chg20 > 0.08:
            tags.append("下跌硬扛")
        if r20 is not None and chg20 is not None and r20 > 0.25 and chg20 > 0.18:
            tags.append("短线过热")
        if (s["rqye_mv_ratio"] or 0) >= 0.01:
            tags.append("融券压力")

        if n5 < 0:
            outflow_5d_cnt += 1
        if n20 < 0:
            outflow_20d_cnt += 1
            total_outflow_20d += s["rz_outflow_20d"]
            outflow_20d_list.append(s["rz_outflow_20d"])
            if r20 is not None and r20 < 0:
                flow_down_cnt += 1
        if n5 < 0 and n20 < 0:
            persistent_cnt += 1
        if n5 < 0 and acc > 0:
            accel_cnt += 1

        scored_stocks.append({
            "ts_code": s["ts_code"],
            "name": s["name"],
            "industry": s["industry"],
            "risk_score": sc,
            "risk_level": level,
            "outflow_status": status,
            "price_flow_signal": pf_sig,
            "risk_reason": "；".join(reasons[:5]) or "未见明显融资净流出",
            "risk_tag": "、".join(tags) if tags else "—",
            "rzye_yi": s["rzye_yi"],
            "rz_net_1d_yi": s["rz_net_1d_yi"],
            "rz_net_5d_yi": s["rz_net_5d_yi"],
            "rz_net_20d_yi": s["rz_net_20d_yi"],
            "rzye_chg_20d_pct": s["rzye_chg_20d_pct"],
            "outflow_amt_ratio_20_pct": round(s["outflow_amt_ratio_20"] * 100.0, 2),
            "neg_days_20": s["neg_days_20"],
            "ret_5d_pct": s["ret_5d_pct"],
            "ret_20d_pct": s["ret_20d_pct"],
            "rzye_mv_pct": s["rzye_mv_pct"],
        })

    stock_cnt = len(scored_stocks)
    persistent_ratio = (persistent_cnt / stock_cnt) if stock_cnt else 0.0
    outflow_5d_ratio = (outflow_5d_cnt / stock_cnt) if stock_cnt else 0.0
    outflow_20d_ratio = (outflow_20d_cnt / stock_cnt) if stock_cnt else 0.0
    top10_conc = (
        sum(sorted(outflow_20d_list, reverse=True)[:10]) / total_outflow_20d
        if total_outflow_20d > 0
        else 0.0
    )

    # 3. Market margin outflow risk score (0-100) matching analyze_margin_trends.py lines 512-567
    hs_sorted = sorted(
        (r for r in hs300_series if str(r.get("trade_date", "")) <= latest_margin_day and analytics.opt_float(r.get("close"))),
        key=lambda r: str(r["trade_date"]),
    )
    index_ret_20d = None
    if len(hs_sorted) >= 2:
        c_end = float(hs_sorted[-1]["close"])
        c_base = float(hs_sorted[-21]["close"]) if len(hs_sorted) >= 21 else float(hs_sorted[0]["close"])
        if c_base > 0:
            index_ret_20d = c_end / c_base - 1.0

    rzye_lat_m = latest_mkt["rzye"]
    rz_net_5d_m = latest_mkt["rz_net_5d"]
    rz_net_20d_m = latest_mkt["rz_net_20d"]
    chg_20d_m = latest_mkt["rzye_chg_20d_dec"]
    neg_days_20_m = latest_mkt["neg_days_20"]
    accel_5d_m = latest_mkt["outflow_accel_5d"]

    net_out_r5 = max(-rz_net_5d_m / rzye_lat_m, 0.0) if rzye_lat_m > 0 else 0.0
    net_out_r20 = max(-rz_net_20d_m / rzye_lat_m, 0.0) if rzye_lat_m > 0 else 0.0
    bal_drop = max(-(chg_20d_m or 0.0), 0.0)
    pers_comp = _clip((neg_days_20_m - 8.0) / 12.0, 0.0, 1.0)
    breadth_comp = _clip((persistent_ratio - 0.25) / 0.50, 0.0, 1.0)
    acc_ratio = max(accel_5d_m * 5.0 / rzye_lat_m, 0.0) if rzye_lat_m > 0 else 0.0
    px_drop = max(-(index_ret_20d or 0.0), 0.0)

    components = {
        "20日净流出": round(20.0 * _clip(net_out_r20 / 0.08, 0.0, 1.0), 1),
        "5日净流出": round(15.0 * _clip(net_out_r5 / 0.04, 0.0, 1.0), 1),
        "余额下降": round(15.0 * _clip(bal_drop / 0.06, 0.0, 1.0), 1),
        "持续流出": round(10.0 * pers_comp, 1),
        "流出广度": round(20.0 * breadth_comp, 1),
        "5日加速": round(10.0 * _clip(acc_ratio / 0.03, 0.0, 1.0), 1),
        "指数确认": round(10.0 * _clip(px_drop / 0.10, 0.0, 1.0), 1),
    }
    mkt_score = round(_clip(sum(components.values()), 0.0, 100.0), 1)
    if mkt_score >= 70:
        mkt_level, mkt_action = "高风险", "研究信号偏防守：优先压缩高风险、持续且加速流出、流出且下跌三类仓位暴露。"
    elif mkt_score >= 50:
        mkt_level, mkt_action = "中高风险", "仓位管理宜谨慎：先核查融资资金持续撤离且价格同步走弱的标的。"
    elif mkt_score >= 30:
        mkt_level, mkt_action = "中风险", "总量风险中等但结构分化：重点跟踪短期转弱和流出加速标的。"
    else:
        mkt_level, mkt_action = "低风险", "尚无明显系统性融资退潮信号，继续观察 5 日净流量和净流出广度是否同步恶化。"

    if rz_net_5d_m < 0 and accel_5d_m > 0:
        trend = "净流出加速"
    elif rz_net_20d_m < 0 and rz_net_5d_m >= 0:
        trend = "短期改善"
    elif rz_net_20d_m < 0:
        trend = "仍在流出但边际改善"
    elif rz_net_5d_m < 0:
        trend = "短期转弱"
    else:
        trend = "未见系统性净流出"

    def _ft(v_yi: float) -> str:
        return f"{'净流入' if v_yi >= 0 else '净流出'}{abs(v_yi):,.1f}亿"

    conclusion = (
        f"市场融资净流出风险为{mkt_level}（{mkt_score:.0f}/100），当前呈现“{trend}”。"
        f"近5日{_ft(latest_mkt['rz_net_5d_yi'])}，近20日{_ft(latest_mkt['rz_net_20d_yi'])}；"
        f"{persistent_ratio * 100:.1f}% 的可比两融标的在 5 日与 20 日窗口均呈净流出。"
    )

    cov_lat = outflow_latest_cnt + inflow_latest_cnt
    tot_lat_flow = latest_outflow_sum + latest_inflow_sum
    series_20 = [
        {
            "date": r["date"],
            "rzye_yi": r["rzye_yi"],
            "rqye_yi": r["rqye_yi"],
            "rz_net_yi": r["rz_net_yi"],
            "rz_net_5d_yi": r["rz_net_5d_yi"],
            "rzye_ma20_yi": r["rzye_ma20_yi"],
            "rzye_250d_pct": r["rzye_250d_pct"],
        }
        for r in mkt_rows[-20:]
    ]

    high_risk_stocks = sorted(
        scored_stocks,
        key=lambda x: (-x["risk_score"], x["rz_net_20d_yi"], x["ts_code"]),
    )[:60]
    inflow_stocks = sorted(
        (x for x in scored_stocks if x["rz_net_20d_yi"] > 0),
        key=lambda x: (-x["rz_net_20d_yi"], -x["rz_net_5d_yi"], x["ts_code"]),
    )[:40]

    return {
        "summary": {
            "margin_date": latest_mkt["date"],
            "latest_source_date": analytics.iso_date(coverage["latest_source_day"]) if coverage["latest_source_day"] else None,
            "latest_source_exchanges": coverage["latest_exchanges"],
            "expected_exchanges": coverage["expected_exchanges"],
            "missing_exchanges": coverage["missing_exchanges"],
            "coverage_status": coverage["coverage_status"],
            "coverage_note": coverage["coverage_note"],
            "margin_detail_date": analytics.iso_date(latest_md_day) if latest_md_day else None,
            "same_day_comparable": latest_md_day == latest_margin_day,
            "rzye_yi": latest_mkt["rzye_yi"],
            "rqye_yi": latest_mkt["rqye_yi"],
            "rzrqye_yi": latest_mkt["rzrqye_yi"],
            "rz_net_1d_yi": latest_mkt["rz_net_yi"],
            "rz_net_5d_yi": latest_mkt["rz_net_5d_yi"],
            "rz_net_20d_yi": latest_mkt["rz_net_20d_yi"],
            "rzye_ma20_yi": latest_mkt["rzye_ma20_yi"],
            "rzye_ma60_yi": latest_mkt["rzye_ma60_yi"],
            "rzye_chg_5d_pct": latest_mkt["rzye_chg_5d"],
            "rzye_chg_20d_pct": latest_mkt["rzye_chg_20d"],
            "rzye_250d_pct": latest_mkt["rzye_250d_pct"],
            "neg_days_20": neg_days_20_m,
            "market_risk_score": mkt_score,
            "market_risk_level": mkt_level,
            "risk_trend": trend,
            "market_action": mkt_action,
            "market_conclusion": conclusion,
            "stock_count": stock_cnt,
            "outflow_5d_ratio_pct": round(outflow_5d_ratio * 100.0, 1),
            "outflow_20d_ratio_pct": round(outflow_20d_ratio * 100.0, 1),
            "persistent_outflow_count": persistent_cnt,
            "persistent_outflow_ratio_pct": round(persistent_ratio * 100.0, 1),
            "accelerating_outflow_count": accel_cnt,
            "flow_down_count": flow_down_cnt,
            "high_risk_count": high_risk_cnt,
            "medium_high_risk_count": med_high_cnt,
            "top10_outflow_conc_pct": round(top10_conc * 100.0, 1),
            "latest_outflow_stock_pct": round(outflow_latest_cnt / cov_lat * 100.0, 1) if cov_lat else None,
            "latest_outflow_amt_share_pct": round(latest_outflow_sum / tot_lat_flow * 100.0, 1) if tot_lat_flow > 0 else None,
            "hs300_ret_20d_pct": round(index_ret_20d * 100.0, 2) if index_ret_20d is not None else None,
            "components": components,
        },
        "series": series_20,
        "high_risk_stocks": high_risk_stocks,
        "inflow_stocks": inflow_stocks,
    }


# ── 3. Shenwan L1 / L2 / L3 10-Year PE/PB Valuation Percentiles ──────────────

def _valuation_zone(pct: float | None) -> str:
    if pct is None:
        return "—"
    if pct < 10.0:
        return "极低估"
    if pct < 30.0:
        return "低估"
    if pct < 50.0:
        return "合理偏低"
    if pct < 70.0:
        return "合理偏高"
    if pct < 90.0:
        return "高估"
    return "极高估"


def build_sw_valuation(
    sw_classify_rows: list[dict],
    sw_series_map: dict[str, list[list]],
    latest_day: str,
) -> dict:
    """Compute 10-year and 5-year PE/PB valuation percentiles for SW2021 L1 / L2 / L3 industries.

    `sw_series_map[ts_code]` holds sorted entries `[trade_date, pe, pb, close, pct_change, total_mv]`.
    """
    code_by_ind: dict[str, dict] = {}
    meta_by_ts: dict[str, dict] = {}
    for r in sw_classify_rows:
        idx_code = str(r.get("index_code") or "").strip()
        ind_code = str(r.get("industry_code") or "").strip()
        if idx_code:
            meta_by_ts[idx_code] = r
        if ind_code:
            code_by_ind[ind_code] = r

    cutoff_5y = _date_add_days(latest_day, -365 * 5)
    cutoff_10y = _date_add_days(latest_day, -365 * 10)

    levels: dict[str, list[dict]] = {"L1": [], "L2": [], "L3": []}
    zone_counts: dict[str, Counter] = {"L1": Counter(), "L2": Counter(), "L3": Counter()}
    double_low_counts = Counter()

    for ts_code, rows in sw_series_map.items():
        meta = meta_by_ts.get(ts_code)
        if not meta:
            continue
        lvl = str(meta.get("level") or "")
        if lvl not in levels:
            continue
        valid_rows = [r for r in rows if r and str(r[0]) <= latest_day and str(r[0]) >= cutoff_10y]
        if not valid_rows:
            continue
        valid_rows.sort(key=lambda r: str(r[0]))
        latest = valid_rows[-1]
        if str(latest[0]) < _date_add_days(latest_day, -15):
            # Retired/inactive SW code
            continue

        cur_pe = analytics.opt_float(latest[1])
        cur_pb = analytics.opt_float(latest[2])
        cur_close = analytics.opt_float(latest[3])
        cur_pct = analytics.opt_float(latest[4])
        cur_mv_wan = analytics.opt_float(latest[5])
        if (cur_pe is None or cur_pe <= 0) and (cur_pb is None or cur_pb <= 0):
            continue

        pe_10y = [(str(r[0]), float(r[1])) for r in valid_rows if r[1] is not None and float(r[1]) > 0]
        pb_10y = [(str(r[0]), float(r[2])) for r in valid_rows if r[2] is not None and float(r[2]) > 0]
        pe_5y = [v for d, v in pe_10y if d >= cutoff_5y]
        pb_5y = [v for d, v in pb_10y if d >= cutoff_5y]
        pe_vals_10y = sorted(v for _, v in pe_10y)
        pb_vals_10y = sorted(v for _, v in pb_10y)

        pe_pct_10y = _percentile_le(pe_vals_10y, cur_pe) if (cur_pe and cur_pe > 0 and pe_vals_10y) else None
        pb_pct_10y = _percentile_le(pb_vals_10y, cur_pb) if (cur_pb and cur_pb > 0 and pb_vals_10y) else None
        pe_pct_5y = _percentile_le(pe_5y, cur_pe) if (cur_pe and cur_pe > 0 and pe_5y) else None
        pb_pct_5y = _percentile_le(pb_5y, cur_pb) if (cur_pb and cur_pb > 0 and pb_5y) else None

        pe_max_pair = max(pe_10y, key=lambda t: t[1]) if pe_10y else (None, None)
        pb_max_pair = max(pb_10y, key=lambda t: t[1]) if pb_10y else (None, None)

        pcts_avail = [x for x in (pe_pct_10y, pb_pct_10y) if x is not None]
        combo_pct = round(sum(pcts_avail) / len(pcts_avail), 1) if pcts_avail else None
        zone = _valuation_zone(combo_pct)
        double_low = bool(pe_pct_10y is not None and pb_pct_10y is not None and pe_pct_10y < 30.0 and pb_pct_10y < 30.0)
        zone_counts[lvl][zone] += 1
        if double_low:
            double_low_counts[lvl] += 1

        ret20 = None
        if len(valid_rows) >= 21 and cur_close and valid_rows[-21][3] and float(valid_rows[-21][3]) > 0:
            ret20 = round((cur_close / float(valid_rows[-21][3]) - 1.0) * 100.0, 2)

        parent_code = str(meta.get("parent_code") or "").strip()
        parent_name = str((code_by_ind.get(parent_code) or {}).get("industry_name") or "")

        levels[lvl].append({
            "ts_code": ts_code,
            "name": str(meta.get("industry_name") or ts_code),
            "level": lvl,
            "parent_name": parent_name,
            "trade_date": analytics.iso_date(str(latest[0])),
            "pct_chg": round(cur_pct, 2) if cur_pct is not None else None,
            "ret20": ret20,
            "total_mv_yi": round(cur_mv_wan / 10000.0, 1) if cur_mv_wan else None,
            "pe": round(cur_pe, 2) if (cur_pe and cur_pe > 0) else None,
            "pe_pct_10y": pe_pct_10y,
            "pe_pct_5y": pe_pct_5y,
            "pe_med_10y": round(_median_sorted(pe_vals_10y), 2) if pe_vals_10y else None,
            "pe_min_10y": round(pe_vals_10y[0], 2) if pe_vals_10y else None,
            "pe_max_10y": round(pe_max_pair[1], 2) if pe_max_pair[1] is not None else None,
            "pe_max_date": analytics.iso_date(pe_max_pair[0]) if pe_max_pair[0] else "",
            "pb": round(cur_pb, 2) if (cur_pb and cur_pb > 0) else None,
            "pb_pct_10y": pb_pct_10y,
            "pb_pct_5y": pb_pct_5y,
            "pb_med_10y": round(_median_sorted(pb_vals_10y), 2) if pb_vals_10y else None,
            "pb_min_10y": round(pb_vals_10y[0], 2) if pb_vals_10y else None,
            "pb_max_10y": round(pb_max_pair[1], 2) if pb_max_pair[1] is not None else None,
            "pb_max_date": analytics.iso_date(pb_max_pair[0]) if pb_max_pair[0] else "",
            "combo_pct": combo_pct,
            "zone": zone,
            "double_low": double_low,
            "samples": len(valid_rows),
        })

    for lvl in levels:
        levels[lvl].sort(
            key=lambda r: (
                r["combo_pct"] if r["combo_pct"] is not None else 999.0,
                r["pb_pct_10y"] if r["pb_pct_10y"] is not None else 999.0,
                r["name"],
            )
        )

    return {
        "summary": {
            "trade_date": analytics.iso_date(latest_day),
            "counts": {k: len(v) for k, v in levels.items()},
            "zones": {k: dict(zone_counts[k]) for k in levels},
            "double_low": {k: double_low_counts.get(k, 0) for k in levels},
        },
        "levels": levels,
    }


# ── 4. Net-Income Gap Pipeline (run_net_income_duanceng_pipeline.py) ──────────

def prev_quarter(period: str) -> str:
    y, md = int(period[:4]), period[4:]
    if md == "0331":
        return f"{y - 1}1231"
    if md == "0630":
        return f"{y}0331"
    if md == "0930":
        return f"{y}0630"
    if md == "1231":
        return f"{y}0930"
    raise ValueError(f"非法报告期: {period}")


def next_quarter(period: str) -> str:
    y, md = int(period[:4]), period[4:]
    if md == "0331":
        return f"{y}0630"
    if md == "0630":
        return f"{y}0930"
    if md == "0930":
        return f"{y}1231"
    if md == "1231":
        return f"{y + 1}0331"
    raise ValueError(f"非法报告期: {period}")


def infer_active_periods(latest_day: str) -> dict[str, list[str]]:
    """Dynamically infer formal, forecast/express, and cash-rich reporting quarters."""
    dt = datetime.strptime(latest_day, "%Y%m%d")
    y, m = dt.year, dt.month
    if m <= 4:
        latest_formal = f"{y - 1}1231"
    elif m <= 8:
        latest_formal = f"{y}0331"
    elif m <= 10:
        latest_formal = f"{y}0630"
    else:
        latest_formal = f"{y}0930"

    # Build 8 quarters ending at latest_formal (covers 4 quarters LTM + 4 prior-year YoY)
    formal: list[str] = [latest_formal]
    for _ in range(7):
        formal.append(prev_quarter(formal[-1]))
    formal.reverse()

    upcoming = next_quarter(latest_formal)
    forecast_periods = [prev_quarter(latest_formal), latest_formal, upcoming]
    # Include latest annual for fcff fallback (since Tushare fcff is populated mainly on H1/Annual)
    last_annual = f"{y - 1}1231" if latest_formal[4:] != "1231" else latest_formal
    cash_periods = list(dict.fromkeys([latest_formal, prev_quarter(latest_formal), last_annual]))

    return {
        "latest_formal": [latest_formal],
        "upcoming": [upcoming],
        "formal_periods": formal,
        "forecast_periods": forecast_periods,
        "cash_periods": cash_periods,
    }


def _select_peg_pdf_rule(
    yoy_peg: float | None,
    qoq_peg: float | None,
    cum_peg: float | None,
    qoq_growth: float | None,
) -> tuple[str, float | None, str]:
    """Exact conservative PDF rule from net_income_workbook.py."""
    if qoq_growth is not None and qoq_growth > 0:
        group = [("同比PEG", yoy_peg), ("环比PEG", qoq_peg)]
        rule = "同比/环比取保守值"
    else:
        group = [("同比PEG", yoy_peg), ("累计PEG", cum_peg)]
        rule = "同比/累计取保守值"
    valid = [(k, v) for k, v in group if v is not None and v > 0]
    if valid:
        valid.sort(key=lambda t: t[1], reverse=True)
        return valid[0][0], valid[0][1], rule
    fallback = [(k, v) for k, v in (("同比PEG", yoy_peg), ("环比PEG", qoq_peg), ("累计PEG", cum_peg)) if v is not None and v > 0]
    if fallback:
        fallback.sort(key=lambda t: t[1], reverse=True)
        return fallback[0][0], fallback[0][1], "回退全量保守值"
    return "", None, "PEG缺失"


def _suggest_gap_range(
    best_peg: float | None,
    total_mv_yi: float | None,
    price_in_flag: bool,
) -> tuple[str, float | None, float | None]:
    if best_peg is None:
        return "—", None, None
    if best_peg <= 0.15:
        lo, hi = 8.0, 10.0
    elif best_peg <= 0.30:
        lo, hi = 5.0, 7.0
    elif best_peg <= 0.50:
        lo, hi = 4.0, 6.0
    elif best_peg <= 0.80:
        lo, hi = 3.0, 5.0
    elif best_peg <= 1.20:
        lo, hi = 2.0, 4.0
    elif best_peg <= 2.00:
        lo, hi = 1.0, 3.0
    elif best_peg <= 3.00:
        lo, hi = 0.0, 2.0
    elif best_peg <= 5.00:
        lo, hi = -1.0, 1.0
    elif best_peg <= 8.00:
        lo, hi = -2.0, 0.0
    else:
        lo, hi = -3.0, -1.0

    shift = 0.0
    if total_mv_yi is not None:
        if total_mv_yi >= 2000:
            shift -= 3.0
        elif total_mv_yi >= 1000:
            shift -= 2.0
        elif total_mv_yi >= 500:
            shift -= 1.0
    if price_in_flag:
        shift -= 2.0
    lo += shift
    hi += shift
    return f"{lo:.1f}~{hi:.1f}%", lo, hi


def _build_single_quarters(cum_map: dict[str, float]) -> dict[str, float]:
    out: dict[str, float] = {}
    for rp, val in cum_map.items():
        if len(rp) != 8:
            continue
        md = rp[4:]
        if md == "0331":
            out[rp] = val
        elif md in {"0630", "0930", "1231"}:
            pq = prev_quarter(rp)
            if pq in cum_map:
                out[rp] = val - cum_map[pq]
    return out


def _estimate_ltm_yuan(report_period: str, single_map: dict[str, float]) -> float | None:
    if report_period in single_map:
        q0 = report_period
        q1 = prev_quarter(q0)
        q2 = prev_quarter(q1)
        q3 = prev_quarter(q2)
        if all(q in single_map for q in (q0, q1, q2, q3)):
            return single_map[q0] + single_map[q1] + single_map[q2] + single_map[q3]
    avail = sorted(q for q in single_map if q <= report_period)
    if len(avail) >= 4:
        return sum(single_map[q] for q in avail[-4:])
    return None


def _compute_stock_event_price_metrics(
    code: str,
    ann_date: str,
    all_days: list[str],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    bench_closes: list[tuple[str, float]],
) -> tuple[float | None, dict[str, float | None], bool, list[str]]:
    """Compute next-day gap (%), pre-event 1D/1W/1M/1Q returns, and price-in anomaly."""
    # Find stock dates around ann_date using bisect on all_days
    idx_after = bisect_right(all_days, ann_date)
    # Next trading day gap-up: open / pre_close - 1
    gap_pct = None
    for j in range(idx_after, min(len(all_days), idx_after + 6)):
        rec = daily_ohlc_by_day.get(all_days[j], {}).get(code)
        if rec and rec[0] > 0 and rec[4] > 0:
            gap_pct = round((rec[0] / rec[4] - 1.0) * 100.0, 2)
            break

    # Anchor close on or before ann_date
    anchor_idx = -1
    anchor_close = None
    for j in range(idx_after - 1, max(-1, idx_after - 10), -1):
        rec = daily_ohlc_by_day.get(all_days[j], {}).get(code)
        if rec and rec[3] > 0:
            anchor_idx = j
            anchor_close = float(rec[3])
            break

    def _ret_from_date(target_d: str, is_1d: bool = False) -> float | None:
        if anchor_close is None or anchor_idx < 0:
            return None
        if is_1d:
            for k in range(anchor_idx - 1, max(-1, anchor_idx - 6), -1):
                rec = daily_ohlc_by_day.get(all_days[k], {}).get(code)
                if rec and rec[3] > 0:
                    return round((anchor_close / float(rec[3]) - 1.0) * 100.0, 2)
            return None
        base_pos = bisect_right(all_days, target_d) - 1
        for k in range(base_pos, max(-1, base_pos - 8), -1):
            rec = daily_ohlc_by_day.get(all_days[k], {}).get(code)
            if rec and rec[3] > 0:
                return round((anchor_close / float(rec[3]) - 1.0) * 100.0, 2)
        return None

    stock_ret = {
        "1d": _ret_from_date("", is_1d=True),
        "1w": _ret_from_date(_date_add_days(ann_date, -7)),
        "1m": _ret_from_date(_date_add_days(ann_date, -30)),
        "1q": _ret_from_date(_date_add_days(ann_date, -90)),
    }

    # Benchmark returns from SH/HS300 series
    bench_dates = [d for d, _ in bench_closes]
    b_idx = bisect_right(bench_dates, ann_date) - 1
    bench_ret: dict[str, float | None] = {"1d": None, "1w": None, "1m": None, "1q": None}
    if b_idx >= 0 and bench_closes[b_idx][1] > 0:
        bc = bench_closes[b_idx][1]
        if b_idx - 1 >= 0 and bench_closes[b_idx - 1][1] > 0:
            bench_ret["1d"] = (bc / bench_closes[b_idx - 1][1] - 1.0) * 100.0
        for key, nd in (("1w", 7), ("1m", 30), ("1q", 90)):
            pos = bisect_right(bench_dates, _date_add_days(ann_date, -nd)) - 1
            if pos >= 0 and bench_closes[pos][1] > 0:
                bench_ret[key] = (bc / bench_closes[pos][1] - 1.0) * 100.0

    # Price-in detection matching net_income_workbook.py lines 1914-1933
    price_in_wins: list[str] = []
    for key, label in (("1d", "1D"), ("1w", "1W"), ("1m", "1M"), ("1q", "1Q")):
        sr = stock_ret.get(key)
        if sr is None:
            continue
        br = bench_ret.get(key)
        if br is not None:
            thresh = 3.0 if key in ("1d", "1w") else 8.0
            if sr - br >= thresh:
                price_in_wins.append(label)
        else:
            thresh = 5.0 if key in ("1d", "1w") else 12.0
            if sr >= thresh:
                price_in_wins.append(label)

    return gap_pct, stock_ret, bool(price_in_wins), price_in_wins


def build_earnings_gap_analysis(
    latest_day: str,
    periods_info: dict[str, list[str]],
    fina_rows_by_period: dict[str, list[dict]],
    forecast_rows_by_period: dict[str, list[dict]],
    express_rows_by_period: dict[str, list[dict]],
    balance_rows_by_period: dict[str, list[dict]],
    cashflow_rows_by_period: dict[str, list[dict]],
    all_days: list[str],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    daily_basic_latest: dict[str, dict],
    stock_basic_map: dict[str, dict],
    bench_series: list[dict],
    recent_days: int = 92,
    growth_threshold: float = 50.0,
) -> dict:
    """Build complete net-income gap, dual-strategy filter & cash-rich company analysis."""
    start_window = _date_add_days(latest_day, -recent_days)
    latest_formal = periods_info["latest_formal"][0]
    upcoming_q = periods_info["upcoming"][0]

    # 1. Dedupe financial indicator by (ts_code, end_date), keeping latest ann_date <= latest_day
    fin_cum_dedt: dict[str, dict[str, float]] = defaultdict(dict)
    fin_meta: dict[tuple[str, str], dict] = {}
    for period, rows in fina_rows_by_period.items():
        for r in rows:
            code = str(r.get("ts_code") or "").strip()
            rp = str(r.get("end_date") or period).strip()
            ann = str(r.get("ann_date") or "").strip()
            if not code or not rp or (ann and ann > latest_day):
                continue
            old = fin_meta.get((code, rp))
            if old is None or ann >= old["ann_date"]:
                dedt = analytics.opt_float(r.get("profit_dedt"))
                fin_meta[(code, rp)] = {
                    "ann_date": ann,
                    "end_date": rp,
                    "profit_dedt": dedt,
                    "ebit": analytics.opt_float(r.get("ebit")),
                    "fcff": analytics.opt_float(r.get("fcff")),
                    "netprofit_yoy": analytics.opt_float(r.get("netprofit_yoy")),
                    "dt_netprofit_yoy": analytics.opt_float(r.get("dt_netprofit_yoy")),
                    "ocf_yoy": analytics.opt_float(r.get("ocf_yoy")),
                    "roe": analytics.opt_float(r.get("roe")),
                }
                if dedt is not None:
                    fin_cum_dedt[code][rp] = dedt

    # 2. Dedupe balance & cashflow per ts_code across cash_periods (latest non-null quarter)
    bal_by_code: dict[str, dict] = {}
    cf_by_code: dict[str, dict] = {}
    for period in sorted(balance_rows_by_period.keys()):
        for r in balance_rows_by_period[period]:
            code = str(r.get("ts_code") or "").strip()
            ann = str(r.get("ann_date") or "").strip()
            rp = str(r.get("end_date") or period).strip()
            if not code or (ann and ann > latest_day):
                continue
            prev = bal_by_code.get(code)
            if prev is None or (rp, ann) >= (prev["end_date"], prev["ann_date"]):
                mc = analytics.opt_float(r.get("money_cap")) or 0.0
                ta = analytics.opt_float(r.get("trad_asset")) or 0.0
                ncl = analytics.opt_float(r.get("total_ncl")) or 0.0
                bal_by_code[code] = {
                    "end_date": rp,
                    "ann_date": ann,
                    "money_cap": mc,
                    "trad_asset": ta,
                    "total_ncl": ncl,
                    "cash_pos": mc + ta,
                    "net_cash": mc + ta - ncl,
                }
    for period in sorted(cashflow_rows_by_period.keys()):
        for r in cashflow_rows_by_period[period]:
            code = str(r.get("ts_code") or "").strip()
            ann = str(r.get("ann_date") or "").strip()
            rp = str(r.get("end_date") or period).strip()
            if not code or (ann and ann > latest_day):
                continue
            ocf = analytics.opt_float(r.get("n_cashflow_act"))
            if ocf is None:
                continue
            prev = cf_by_code.get(code)
            if prev is None or (rp, ann) >= (prev["end_date"], prev["ann_date"]):
                capex = analytics.opt_float(r.get("c_pay_acq_const_fiolta")) or 0.0
                cf_by_code[code] = {
                    "end_date": rp,
                    "ann_date": ann,
                    "ocf": ocf,
                    "capex": capex,
                    "lynch_fcf": ocf - capex,
                }

    # Pick latest indicator & latest non-null fcff per stock (H1/Annual fallback when Q3 fcff is None)
    latest_indi_by_code: dict[str, dict] = {}
    latest_fcff_by_code: dict[str, float] = {}
    for (code, rp), rec in sorted(fin_meta.items(), key=lambda kv: (kv[0][1], kv[1]["ann_date"])):
        if rp in set(periods_info["cash_periods"]):
            latest_indi_by_code[code] = rec
            if rec["fcff"] is not None:
                latest_fcff_by_code[code] = rec["fcff"]

    # 3. Sheet 1: Recent 92d forecasts (p_change_mid >= 50%) & forecast lookup for surprise calc
    forecast_events: list[dict] = []
    forecast_high_growth: list[dict] = []
    forecast_mid_lookup: dict[tuple[str, str], float] = {}
    seen_fc: dict[tuple[str, str], dict] = {}

    for period, rows in forecast_rows_by_period.items():
        for r in rows:
            code = str(r.get("ts_code") or "").strip()
            ann = str(r.get("ann_date") or "").strip()
            rp = str(r.get("end_date") or period).strip()
            if not code or not ann or ann > latest_day:
                continue
            sb = stock_basic_map.get(code, {})
            sname = str(sb.get("name") or code)
            if analytics.is_st_name(sname):
                continue
            pmin = analytics.opt_float(r.get("p_change_min"))
            pmax = analytics.opt_float(r.get("p_change_max"))
            nmin = analytics.opt_float(r.get("net_profit_min"))  # 万元
            nmax = analytics.opt_float(r.get("net_profit_max"))  # 万元
            pmid = (pmin + pmax) / 2.0 if (pmin is not None and pmax is not None) else (pmin if pmin is not None else pmax)
            nmid_wan = (nmin + nmax) / 2.0 if (nmin is not None and nmax is not None) else (nmin if nmin is not None else nmax)
            if nmid_wan is not None:
                forecast_mid_lookup[(code, rp)] = nmid_wan * 10000.0  # 元

            if ann < start_window:
                continue
            prev = seen_fc.get((code, rp))
            if prev and prev["ann_date"] > ann:
                continue
            rec = {
                "ts_code": code,
                "name": sname,
                "industry": str(sb.get("industry") or ""),
                "ann_date": ann,
                "ann_iso": analytics.iso_date(ann),
                "end_date": rp,
                "end_iso": analytics.iso_date(rp),
                "type": str(r.get("type") or ""),
                "p_change_min": analytics.round_opt(pmin, 1),
                "p_change_max": analytics.round_opt(pmax, 1),
                "p_change_mid": analytics.round_opt(pmid, 1),
                "pred_np_yi": round(nmid_wan / 10000.0, 2) if nmid_wan is not None else None,
                "pred_yuan": nmid_wan * 10000.0 if nmid_wan is not None else None,
                "summary": str(r.get("summary") or "").strip()[:100],
            }
            seen_fc[(code, rp)] = rec

    for rec in seen_fc.values():
        forecast_events.append(rec)
        if rec["p_change_mid"] is not None and rec["p_change_mid"] >= growth_threshold:
            forecast_high_growth.append({
                k: v for k, v in rec.items() if k != "pred_yuan"
            })
    forecast_high_growth.sort(key=lambda r: (r["ann_date"], r["p_change_mid"] or -999, r["ts_code"]), reverse=True)

    # 4. Sheet 1b: Recent 92d express announcements
    express_rows_out: list[dict] = []
    seen_ex: dict[tuple[str, str], dict] = {}
    for period, rows in express_rows_by_period.items():
        for r in rows:
            code = str(r.get("ts_code") or "").strip()
            ann = str(r.get("ann_date") or "").strip()
            rp = str(r.get("end_date") or period).strip()
            if not code or not ann or ann > latest_day or ann < start_window:
                continue
            sb = stock_basic_map.get(code, {})
            sname = str(sb.get("name") or code)
            if analytics.is_st_name(sname):
                continue
            prev = seen_ex.get((code, rp))
            if prev and prev["ann_date"] > ann:
                continue
            ni = analytics.opt_float(r.get("n_income"))  # 元
            rev = analytics.opt_float(r.get("revenue"))  # 元
            # Note: express_vip.yoy_net_profit in Tushare can be % OR raw last-year amount on some rows; guard cleanly
            yoy_raw = analytics.opt_float(r.get("yoy_net_profit"))
            yoy_pct = yoy_raw if (yoy_raw is not None and abs(yoy_raw) <= 5000.0) else None
            seen_ex[(code, rp)] = {
                "ts_code": code,
                "name": sname,
                "industry": str(sb.get("industry") or ""),
                "ann_date": ann,
                "ann_iso": analytics.iso_date(ann),
                "end_date": rp,
                "end_iso": analytics.iso_date(rp),
                "n_income_yi": round(ni / 1e8, 2) if ni is not None else None,
                "n_income_yuan": ni,
                "revenue_yi": round(rev / 1e8, 2) if rev is not None else None,
                "yoy_net_profit": analytics.round_opt(yoy_pct, 1),
                "diluted_roe": analytics.round_opt(analytics.opt_float(r.get("diluted_roe")), 2),
            }
    express_rows_out = sorted(
        ({k: v for k, v in r.items() if k != "n_income_yuan"} for r in seen_ex.values()),
        key=lambda r: (r["ann_date"], r["yoy_net_profit"] or -999, r["ts_code"]),
        reverse=True,
    )

    # 5. Sheet 3: Net-income gap strategy events (forecast + express + latest formal high-growth reports)
    bench_closes = sorted(
        (str(r["trade_date"]), float(r["close"]))
        for r in bench_series
        if analytics.opt_float(r.get("close")) is not None
    )

    # Candidate events: (1) all recent forecasts with p_change_mid >= 30% or 扭亏, (2) all recent express,
    # (3) recent formal reports in latest_formal with single-quarter or cum dedt YoY >= 50% (and positive dedt)
    raw_events: list[dict] = []
    for rec in forecast_events:
        if (rec["p_change_mid"] is not None and rec["p_change_mid"] >= 30.0) or "扭亏" in rec["type"]:
            raw_events.append({
                "ts_code": rec["ts_code"],
                "name": rec["name"],
                "industry": rec["industry"],
                "ann_date": rec["ann_date"],
                "end_date": rec["end_date"],
                "event_type": "业绩预告",
                "forecast_type": rec["type"],
                "amp_pct": rec["p_change_mid"],
                "pred_yuan": rec["pred_yuan"],
            })
    for rec in seen_ex.values():
        raw_events.append({
            "ts_code": rec["ts_code"],
            "name": rec["name"],
            "industry": rec["industry"],
            "ann_date": rec["ann_date"],
            "end_date": rec["end_date"],
            "event_type": "业绩快报",
            "forecast_type": "快报",
            "amp_pct": rec["yoy_net_profit"],
            "pred_yuan": rec["n_income_yuan"],
        })

    # Formal report events for latest_formal announced within recent_days
    for (code, rp), meta in fin_meta.items():
        if rp != latest_formal:
            continue
        ann = meta["ann_date"]
        if not ann or ann < start_window or ann > latest_day:
            continue
        sb = stock_basic_map.get(code, {})
        sname = str(sb.get("name") or code)
        if analytics.is_st_name(sname):
            continue
        dedt = meta["profit_dedt"]
        if dedt is None or dedt <= 0:
            continue
        dt_yoy = meta["dt_netprofit_yoy"]
        np_yoy = meta["netprofit_yoy"]
        best_yoy = dt_yoy if dt_yoy is not None else np_yoy
        if best_yoy is None or best_yoy < growth_threshold:
            continue
        raw_events.append({
            "ts_code": code,
            "name": sname,
            "industry": str(sb.get("industry") or ""),
            "ann_date": ann,
            "end_date": rp,
            "event_type": "正式报告",
            "forecast_type": "财报",
            "amp_pct": analytics.round_opt(best_yoy, 1),
            "pred_yuan": dedt,
        })

    strategy_rows: list[dict] = []
    dual1_cnt = dual2_cnt = focus_cnt = gap_match_cnt = 0

    for ev in raw_events:
        code = ev["ts_code"]
        rp = ev["end_date"]
        ann = ev["ann_date"]
        cum_map = dict(fin_cum_dedt.get(code, {}))
        if ev["event_type"] == "业绩预告" and ev["pred_yuan"] is not None and rp not in cum_map:
            cum_map[rp] = ev["pred_yuan"]
        elif ev["event_type"] == "业绩快报" and ev["pred_yuan"] is not None and rp not in cum_map:
            cum_map[rp] = ev["pred_yuan"]

        single_map = _build_single_quarters(cum_map)
        cur_q = single_map.get(rp)
        yoy_rp = f"{int(rp[:4]) - 1}{rp[4:]}"
        prev_q_rp = prev_quarter(rp)

        yoy_pct = None
        if cur_q is not None and yoy_rp in single_map and single_map[yoy_rp] > 0:
            yoy_pct = (cur_q / single_map[yoy_rp] - 1.0) * 100.0
        elif ev["amp_pct"] is not None:
            yoy_pct = ev["amp_pct"]

        qoq_pct = None
        if cur_q is not None and prev_q_rp in single_map and single_map[prev_q_rp] > 0:
            qoq_pct = (cur_q / single_map[prev_q_rp] - 1.0) * 100.0

        cum_pct = None
        if rp in cum_map and yoy_rp in cum_map and cum_map[yoy_rp] > 0:
            cum_pct = (cum_map[rp] / cum_map[yoy_rp] - 1.0) * 100.0

        ltm_yuan = _estimate_ltm_yuan(rp, single_map)
        ltm_yi = round(ltm_yuan / 1e8, 2) if ltm_yuan is not None else None
        db = daily_basic_latest.get(code, {})
        total_mv_wan = db.get("total_mv")
        total_mv_yi = round(total_mv_wan / 10000.0, 1) if total_mv_wan else None

        pe = (total_mv_yi / (ltm_yuan / 1e8)) if (total_mv_yi and ltm_yuan and ltm_yuan > 0) else None
        yoy_peg = _safe_div(pe, yoy_pct) if (pe is not None and yoy_pct is not None and yoy_pct > 0) else None
        qoq_peg = _safe_div(pe, qoq_pct) if (pe is not None and qoq_pct is not None and qoq_pct > 0) else None
        cum_peg = _safe_div(pe, cum_pct) if (pe is not None and cum_pct is not None and cum_pct > 0) else None
        best_peg_lbl, best_peg, peg_rule = _select_peg_pdf_rule(yoy_peg, qoq_peg, cum_peg, qoq_pct)

        gap_pct, stock_ret, price_in_flag, price_in_wins = _compute_stock_event_price_metrics(
            code, ann, all_days, daily_ohlc_by_day, bench_closes
        )
        suggest_range, lo, hi = _suggest_gap_range(best_peg, total_mv_yi, price_in_flag)

        if best_peg is None:
            base_sig = "观察"
        elif best_peg < 0.5:
            base_sig = "重点候选"
        elif best_peg < 1.0:
            base_sig = "候选"
        else:
            base_sig = "观察"

        signal = "观察" if price_in_flag else base_sig
        gap_matched = bool(
            signal in {"候选", "重点候选"}
            and gap_pct is not None
            and lo is not None
            and hi is not None
            and lo <= gap_pct <= hi
        )
        if gap_matched:
            signal = f"{signal}(高开匹配)"
            gap_match_cnt += 1
        if signal.startswith("重点候选"):
            focus_cnt += 1

        # Dual-strategy filter tags (dynamically anchored to latest_formal & upcoming/latest_formal forecasts)
        dual_tag = ""
        is_gap_up = gap_pct is not None and gap_pct > 0
        if ev["event_type"] == "正式报告" and rp == latest_formal and is_gap_up:
            if (yoy_pct or 0) > 100.0 and (qoq_pct or 0) > 0:
                dual_tag = "主筛选1·高优"
            else:
                dual_tag = "主筛选1·标准"
            dual1_cnt += 1
        elif ev["event_type"] == "业绩预告" and rp in {latest_formal, upcoming_q} and (is_gap_up or (yoy_pct or 0) > 100.0):
            if is_gap_up and (yoy_pct or 0) > 100.0:
                dual_tag = "主筛选2·高优"
            else:
                dual_tag = "主筛选2·标准"
            dual2_cnt += 1

        bal = bal_by_code.get(code, {})
        cf = cf_by_code.get(code, {})
        fcff_yuan = latest_fcff_by_code.get(code)
        reason_parts = []
        if best_peg is not None:
            reason_parts.append(f"{best_peg_lbl}={best_peg:.2f}({peg_rule})")
        if price_in_wins:
            reason_parts.append(f"price-in({','.join(price_in_wins)})")
        if gap_matched:
            reason_parts.append(f"高开{gap_pct:.1f}%匹配区间")

        sig_rank = (
            0 if signal == "重点候选(高开匹配)"
            else 1 if signal == "重点候选"
            else 2 if signal == "候选(高开匹配)"
            else 3 if signal == "候选"
            else 4
        )
        strategy_rows.append({
            "ts_code": code,
            "name": ev["name"],
            "industry": ev["industry"],
            "ann_date": ann,
            "ann_iso": analytics.iso_date(ann),
            "end_date": rp,
            "end_iso": analytics.iso_date(rp),
            "event_type": ev["event_type"],
            "forecast_type": ev["forecast_type"],
            "signal": signal,
            "sig_rank": sig_rank,
            "dual_tag": dual_tag,
            "amp_pct": analytics.round_opt(ev["amp_pct"], 1),
            "yoy_pct": analytics.round_opt(yoy_pct, 1),
            "qoq_pct": analytics.round_opt(qoq_pct, 1),
            "ltm_yi": ltm_yi,
            "total_mv_yi": total_mv_yi,
            "pe_dedt": analytics.round_opt(pe, 1),
            "best_peg": analytics.round_opt(best_peg, 2),
            "best_peg_label": best_peg_lbl or "—",
            "gap_pct": gap_pct,
            "suggest_gap": suggest_range,
            "price_in": price_in_flag,
            "ret_1w": stock_ret.get("1w"),
            "ret_1m": stock_ret.get("1m"),
            "cash_pos_yi": round(bal["cash_pos"] / 1e8, 2) if bal else None,
            "net_cash_yi": round(bal["net_cash"] / 1e8, 2) if bal else None,
            "lynch_fcf_yi": round(cf["lynch_fcf"] / 1e8, 2) if cf else None,
            "fcff_yi": round(fcff_yuan / 1e8, 2) if fcff_yuan is not None else None,
            "reason": "；".join(reason_parts) or "综合观察",
        })

    strategy_rows.sort(
        key=lambda r: (
            r["sig_rank"],
            0 if "高优" in r["dual_tag"] else (1 if r["dual_tag"] else 2),
            r["best_peg"] if r["best_peg"] is not None else 999.0,
            -(r["gap_pct"] if r["gap_pct"] is not None else -999.0),
            r["ts_code"],
        )
    )

    # 6. Cash-rich companies screen (screen_cash_rich_companies.py)
    cash_rich: list[dict] = []
    net_cash_pos_cnt = 0
    for code, bal in bal_by_code.items():
        cf = cf_by_code.get(code)
        indi = latest_indi_by_code.get(code)
        if not cf or not indi:
            continue
        sb = stock_basic_map.get(code, {})
        sname = str(sb.get("name") or code)
        if analytics.is_st_name(sname):
            continue
        fcff_yuan = latest_fcff_by_code.get(code)
        ebit = indi.get("ebit")
        np_yoy = indi.get("netprofit_yoy")
        ocf_yoy = indi.get("ocf_yoy")
        if not (
            bal["cash_pos"] > 0
            and cf["ocf"] > 0
            and cf["lynch_fcf"] > 0
            and (fcff_yuan is None or fcff_yuan > 0)
            and ebit is not None and ebit > 0
            and np_yoy is not None and np_yoy > 0
            and ocf_yoy is not None and ocf_yoy > 0
        ):
            continue
        if bal["net_cash"] > 0:
            net_cash_pos_cnt += 1
        db = daily_basic_latest.get(code, {})
        mv_yi = round(db["total_mv"] / 10000.0, 1) if db.get("total_mv") else None
        cash_rich.append({
            "ts_code": code,
            "name": sname,
            "industry": str(sb.get("industry") or ""),
            "end_iso": analytics.iso_date(cf["end_date"]),
            "total_mv_yi": mv_yi,
            "cash_pos_yi": round(bal["cash_pos"] / 1e8, 2),
            "net_cash_yi": round(bal["net_cash"] / 1e8, 2),
            "ocf_yi": round(cf["ocf"] / 1e8, 2),
            "capex_yi": round(cf["capex"] / 1e8, 2),
            "lynch_fcf_yi": round(cf["lynch_fcf"] / 1e8, 2),
            "fcff_yi": round(fcff_yuan / 1e8, 2) if fcff_yuan is not None else None,
            "np_yoy": analytics.round_opt(np_yoy, 1),
            "ocf_yoy": analytics.round_opt(ocf_yoy, 1),
            "roe": analytics.round_opt(indi.get("roe"), 1),
        })

    cash_rich.sort(
        key=lambda r: (-r["lynch_fcf_yi"], -r["net_cash_yi"], -r["cash_pos_yi"], r["ts_code"])
    )

    return {
        "summary": {
            "latest_formal": analytics.iso_date(latest_formal),
            "upcoming_period": analytics.iso_date(upcoming_q),
            "recent_days": recent_days,
            "forecast_count": len(forecast_high_growth),
            "express_count": len(express_rows_out),
            "strategy_total": len(strategy_rows),
            "focus_count": focus_cnt,
            "gap_match_count": gap_match_cnt,
            "dual1_count": dual1_cnt,
            "dual2_count": dual2_cnt,
            "cash_rich_total": len(cash_rich),
            "net_cash_pos_count": net_cash_pos_cnt,
        },
        "strategy": strategy_rows,
        "forecasts": forecast_high_growth,
        "express": express_rows_out,
        "cash_rich": cash_rich,
    }


# ── 5. Tech vs Non-Tech Market Style Radar (signal_system/style_summary.py) ───

TECH_ETF_CODES = frozenset({
    "159995.SZ", "588200.SH", "159516.SZ", "588170.SH", "513310.SH",
    "515880.SH", "515050.SH", "159732.SZ", "159770.SZ", "159819.SZ",
})

TECH_KEYWORDS = (
    "半导体", "芯片", "集成电路", "光刻", "先进封装", "存储", "hbm", "chiplet",
    "cpo", "光模块", "光通信", "光芯片", "人工智能", "算力", "数据中心", "云计算",
    "大数据", "软件", "计算机", "信创", "数字经济", "数字化", "互联网", "物联网",
    "通信", "5g", "6g", "消费电子", "电子元件", "pcb", "机器人", "自动驾驶",
    "智能驾驶", "机器视觉", "元宇宙", "web3", "云游戏", "网络安全", "数据要素",
    "量子", "卫星互联网", "电子", "光学光电", "元件", "通信设备", "自动化设备",
)

STYLE_REGIME_LABELS = {
    "STRONG": "进攻",
    "MODERATE": "偏强",
    "NEUTRAL": "混沌",
    "WEAK": "偏弱",
    "EXTREME_WEAK": "极弱",
}

STYLE_CAP_DEFAULTS = {
    "STRONG": 60.0,
    "MODERATE": 40.0,
    "NEUTRAL": 20.0,
    "WEAK": 10.0,
    "EXTREME_WEAK": 0.0,
}


def _contains_tech_keyword(text: str) -> bool:
    low = (text or "").lower()
    if not low:
        return False
    if re.search(r"(?<![a-z])ai(?![a-z])", low):
        return True
    return any(kw in low for kw in TECH_KEYWORDS)


def _intraday_context(
    o: float | None,
    h: float | None,
    lo: float | None,
    c: float | None,
    pc: float | None,
    pct: float | None,
    amt_ratio5: float | None,
) -> dict | None:
    if c is None or c <= 0:
        return None
    if pc is None or pc <= 0:
        if pct is not None and (1.0 + pct / 100.0) > 0:
            pc = c / (1.0 + pct / 100.0)
        else:
            pc = c
    if pct is None:
        pct = (c / pc - 1.0) * 100.0 if pc > 0 else 0.0
    high_pct = ((h / pc - 1.0) * 100.0) if (h and h > 0 and pc > 0) else None
    low_pct = ((lo / pc - 1.0) * 100.0) if (lo and lo > 0 and pc > 0) else None
    gap_open_pct = ((o / pc - 1.0) * 100.0) if (o and o > 0 and pc > 0) else None
    intraday_ret = ((c / o - 1.0) * 100.0) if (o and o > 0) else None
    amp_pct = (((h - lo) / pc) * 100.0) if (h and lo and h >= lo and pc > 0) else None
    if h and lo and h > lo:
        close_pos = _clip((c - lo) / (h - lo) * 100.0, 0.0, 100.0)
    elif h and lo and h == lo:
        close_pos = 100.0 if pct >= 0 else 0.0
    else:
        close_pos = None
    return {
        "pct_chg": pct,
        "high_pct": high_pct,
        "low_pct": low_pct,
        "gap_open_pct": gap_open_pct,
        "intraday_return_pct": intraday_ret,
        "amplitude_pct": amp_pct,
        "close_position_pct": close_pos,
        "amount_ratio_5d": amt_ratio5,
    }


def _aggregate_style_structure(style: str, contexts: list[dict | None]) -> dict:
    valid = [c for c in contexts if c is not None]
    pcts = [c["pct_chg"] for c in valid if c["pct_chg"] is not None]
    highs = [c["high_pct"] for c in valid if c["high_pct"] is not None]
    lows = [c["low_pct"] for c in valid if c["low_pct"] is not None]
    amps = [c["amplitude_pct"] for c in valid if c["amplitude_pct"] is not None]
    ratios = [c["amount_ratio_5d"] for c in valid if c["amount_ratio_5d"] is not None]

    gap_base = gap_fade = spike_base = spike_fade = near_base = near_cnt = 0
    vol_base = vol_exp = vp_base = vp_conf = vp_risk = 0
    for c in valid:
        pct, hi, gap, intr, cpos, ar = (
            c["pct_chg"], c["high_pct"], c["gap_open_pct"],
            c["intraday_return_pct"], c["close_position_pct"], c["amount_ratio_5d"],
        )
        if gap is not None and intr is not None:
            gap_base += 1
            if gap > 0 and intr < 0:
                gap_fade += 1
        if hi is not None and pct is not None and cpos is not None:
            spike_base += 1
            if hi - pct >= 1.0 and cpos < 50.0:
                spike_fade += 1
        if cpos is not None:
            near_base += 1
            if cpos >= 70.0:
                near_cnt += 1
        if ar is not None:
            vol_base += 1
            if ar >= 1.2:
                vol_exp += 1
        if pct is not None and ar is not None and abs(pct) >= 0.01:
            vp_base += 1
            if (pct > 0 and ar >= 1.0) or (pct < 0 and ar < 1.0):
                vp_conf += 1
            if (pct > 0 and ar <= 0.8) or (pct < 0 and ar >= 1.2):
                vp_risk += 1

    up_cnt = sum(v > 0.01 for v in pcts)
    dn_cnt = sum(v < -0.01 for v in pcts)
    fl_cnt = sum(abs(v) <= 0.01 for v in pcts)
    tot_dir = up_cnt + dn_cnt + fl_cnt

    def _avg(arr: list[float]) -> float | None:
        return round(sum(arr) / len(arr), 2) if arr else None

    def _rate(cnt: int, base: int) -> float | None:
        return round(cnt / base * 100.0, 1) if base > 0 else None

    return {
        "style": style,
        "universe_count": len(contexts),
        "valid_count": len(valid),
        "up_count": up_cnt,
        "down_count": dn_cnt,
        "flat_count": fl_cnt,
        "up_ratio_pct": _rate(up_cnt, tot_dir),
        "avg_pct_chg": _avg(pcts),
        "median_pct_chg": round(_median_sorted(sorted(pcts)), 2) if pcts else None,
        "avg_high_pct": _avg(highs),
        "avg_low_pct": _avg(lows),
        "avg_amplitude_pct": _avg(amps),
        "gap_fade_rate_pct": _rate(gap_fade, gap_base),
        "spike_fade_rate_pct": _rate(spike_fade, spike_base),
        "close_near_high_rate_pct": _rate(near_cnt, near_base),
        "avg_amount_ratio_5d": _avg(ratios),
        "volume_expand_rate_pct": _rate(vol_exp, vol_base),
        "volume_price_confirm_rate_pct": _rate(vp_conf, vp_base),
        "volume_price_risk_rate_pct": _rate(vp_risk, vp_base),
    }


def build_style_radar(
    days: list[str],
    control: dict,
    candidates_data: dict,
    etf_data: dict,
    etf_series: dict[str, list[dict]],
    etf_holdings: dict[str, list[dict]],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    stock_basic_map: dict[str, dict],
    theme_cons_map: dict[str, list[dict]],
    top_themes_meta: dict[str, dict],
    zt_codes_latest: set[str],
) -> dict:
    """Build Tech vs Non-Tech intraday structure summary and dual-line style gates."""
    latest_day = days[-1]
    prior5_days = days[-6:-1]

    # Map ETF holdings -> whether stock belongs to a Tech ETF
    stock_in_tech_etf: set[str] = set()
    all_etf_comp_codes: set[str] = set()
    for etf_code, holdings in (etf_holdings or {}).items():
        is_tech_e = etf_code in TECH_ETF_CODES
        for h in holdings:
            sym = str(h.get("symbol") or "").strip()
            if not sym:
                continue
            all_etf_comp_codes.add(sym)
            if is_tech_e:
                stock_in_tech_etf.add(sym)

    # Map stock -> theme names from top active DC themes
    stock_themes: dict[str, list[str]] = defaultdict(list)
    for tcode, cons_rows in (theme_cons_map or {}).items():
        tname = str((top_themes_meta.get(tcode) or {}).get("name") or "").strip()
        if not tname:
            continue
        for crow in cons_rows:
            sc = str(crow.get("ts_code") or "").strip()
            if sc:
                stock_themes[sc].append(tname)

    # Active stock universe: candidates + Core ETF Top-10 components + limit-ups
    candidates = candidates_data.get("items") or []
    cand_by_code = {c["ts_code"]: c for c in candidates}

    def stock_style(code):
        sb = stock_basic_map.get(code, {})
        row = cand_by_code.get(code, {})
        text = " ".join([str(sb.get("name") or row.get("name") or ""), str(sb.get("industry") or ""),
                         " ".join(row.get("themes") or []), " ".join(stock_themes.get(code, []))])
        return "科技" if code in stock_in_tech_etf or _contains_tech_keyword(text) else "非科技"

    for candidate in candidates:
        candidate["style"] = stock_style(candidate["ts_code"])
    universe_codes = sorted({row["ts_code"] for row in candidates[:120]} | all_etf_comp_codes | set(zt_codes_latest))

    stock_ctx_by_style: dict[str, list[dict | None]] = {"科技": [], "非科技": []}
    for code in universe_codes:
        ohlc = daily_ohlc_by_day.get(latest_day, {}).get(code)
        if not ohlc:
            continue
        sb = stock_basic_map.get(code, {})
        sname = str(sb.get("name") or (cand_by_code.get(code) or {}).get("name") or code)
        if analytics.is_st_name(sname):
            continue

        style = stock_style(code)

        prior_amts = [
            float(daily_ohlc_by_day[d][code][6])
            for d in prior5_days
            if code in daily_ohlc_by_day.get(d, {}) and float(daily_ohlc_by_day[d][code][6]) > 0
        ]
        amt_today = float(ohlc[6])
        ar5 = (amt_today / (sum(prior_amts) / len(prior_amts))) if (amt_today > 0 and prior_amts) else None
        ctx = _intraday_context(
            o=float(ohlc[0]) if ohlc[0] else None,
            h=float(ohlc[1]) if ohlc[1] else None,
            lo=float(ohlc[2]) if ohlc[2] else None,
            c=float(ohlc[3]) if ohlc[3] else None,
            pc=float(ohlc[4]) if ohlc[4] else None,
            pct=float(ohlc[5]),
            amt_ratio5=ar5,
        )
        stock_ctx_by_style[style].append(ctx)

    # ETF intraday structure contexts (using fund_daily open/high/low/close/pre_close)
    etf_ctx_by_style: dict[str, list[dict | None]] = {"科技": [], "非科技": []}
    etf_items_by_style: dict[str, list[dict]] = {"科技": [], "非科技": []}
    for item in etf_data.get("items") or []:
        if item.get("stale"):
            continue
        st = item["style"]
        etf_items_by_style[st].append(item)
        code = item["ts_code"]
        rows = [r for r in etf_series.get(code, []) if str(r.get("trade_date") or "") == latest_day]
        r = rows[-1] if rows else {}
        ctx = _intraday_context(
            o=analytics.opt_float(r.get("open")),
            h=analytics.opt_float(r.get("high")),
            lo=analytics.opt_float(r.get("low")),
            c=analytics.opt_float(r.get("close")) or item.get("close"),
            pc=analytics.opt_float(r.get("pre_close")),
            pct=item.get("pct_chg"),
            amt_ratio5=item.get("amount_ratio5"),
        )
        etf_ctx_by_style[st].append(ctx)

    stock_rows = {st: _aggregate_style_structure(st, stock_ctx_by_style[st]) for st in ("科技", "非科技")}
    etf_rows = {}
    for st in ("科技", "非科技"):
        agg = _aggregate_style_structure(st, etf_ctx_by_style[st])
        grp = etf_items_by_style[st]
        tot = len(grp)
        supp = sum(x["status"] in {"主升延续", "强趋势缩量回踩", "分歧低吸观察"} for x in grp)
        defn = sum(x["status"] in {"放量破位退潮", "高潮减仓"} for x in grp)
        r5s = [x["ret5"] for x in grp if x.get("ret5") is not None]
        agg["supportive_count"] = supp
        agg["defensive_count"] = defn
        agg["supportive_ratio_pct"] = round(supp / tot * 100.0, 1) if tot else 0.0
        agg["defensive_ratio_pct"] = round(defn / tot * 100.0, 1) if tot else 0.0
        agg["avg_ret5"] = round(sum(r5s) / len(r5s), 2) if r5s else None
        etf_rows[st] = agg

    # 4-factor Style Gates matching signal_system/style_summary.py lines 597-716
    global_entry = bool(control.get("entry_allowed"))
    global_cap = float(control.get("max_exposure_pct") or 0.0)
    global_regime_lbl = str(control.get("regime_label") or "")

    gates: dict[str, dict] = {}
    for st in ("科技", "非科技"):
        sr = stock_rows[st]
        er = etf_rows[st]
        avg_p = sr["avg_pct_chg"] or 0.0
        up_r = (sr["up_ratio_pct"] or 0.0) / 100.0
        breadth_sc = 1 if (avg_p >= 1.0 and up_r >= 0.55) else (-1 if (avg_p <= -1.0 or up_r <= 0.40) else 0)

        near = sr["close_near_high_rate_pct"] or 0.0
        gfade = sr["gap_fade_rate_pct"] or 0.0
        sfade = sr["spike_fade_rate_pct"] or 0.0
        struct_sc = 1 if (near >= 45.0 and gfade <= 30.0 and sfade <= 35.0) else (-1 if (gfade >= 40.0 or sfade >= 50.0) else 0)

        vconf = sr["volume_price_confirm_rate_pct"] or 0.0
        vrisk = sr["volume_price_risk_rate_pct"] or 0.0
        vol_sc = 1 if (vconf >= 55.0 and vrisk <= 20.0) else (-1 if (vconf <= 40.0 or vrisk >= 35.0) else 0)

        supp_r = (er["supportive_ratio_pct"] or 0.0) / 100.0
        defn_r = (er["defensive_ratio_pct"] or 0.0) / 100.0
        e_avg = er["avg_pct_chg"] or 0.0
        etf_sc = 1 if (supp_r >= 0.50 and defn_r <= 0.25 and e_avg >= 0.0) else (-1 if (defn_r >= 0.50 or e_avg <= -1.0) else 0)

        comps = {
            "个股广度": breadth_sc,
            "日内结构": struct_sc,
            "量价配合": vol_sc,
            "ETF确认": etf_sc,
        }
        sc = sum(comps.values())
        regime = "STRONG" if sc >= 2 else ("MODERATE" if sc >= 1 else ("NEUTRAL" if sc == 0 else ("WEAK" if sc >= -2 else "EXTREME_WEAK")))
        style_entry = regime in {"STRONG", "MODERATE"}
        entry_ok = global_entry and style_entry
        cap = min(global_cap, STYLE_CAP_DEFAULTS[regime])

        if not global_entry:
            act = f"不开新仓（全局{global_regime_lbl}）"
        elif entry_ok and regime == "STRONG":
            act = "风格进攻"
        elif entry_ok:
            act = "风格试错"
        elif regime == "NEUTRAL":
            act = "持仓观察，不开新仓"
        elif regime == "WEAK":
            act = "减仓防守"
        else:
            act = "空仓观察"

        reasons = [
            f"个股均涨 {avg_p:+.2f}% / 上涨占比 {sr['up_ratio_pct'] or 0:.1f}%",
            f"收盘近高 {near:.1f}% / 高开回落 {gfade:.1f}% / 冲高回落 {sfade:.1f}%",
            f"量价配合 {vconf:.1f}% / 量价风险 {vrisk:.1f}%",
            f"ETF支持 {er['supportive_ratio_pct']:.1f}% / 减退 {er['defensive_ratio_pct']:.1f}% / 均涨 {e_avg:+.2f}%",
        ]
        gates[st] = {
            "style": st,
            "regime": regime,
            "regime_label": STYLE_REGIME_LABELS[regime],
            "score": sc,
            "component_scores": comps,
            "style_entry_allowed": style_entry,
            "entry_allowed": entry_ok,
            "max_exposure_pct": round(cap, 0),
            "action": act,
            "reasons": reasons,
        }

    # Overall style judgement
    cmps = []
    for a, b in (
        (stock_rows["科技"]["avg_pct_chg"], stock_rows["非科技"]["avg_pct_chg"]),
        (etf_rows["科技"]["avg_pct_chg"], etf_rows["非科技"]["avg_pct_chg"]),
    ):
        if a is not None and b is not None:
            cmps.append(1 if a > b else (-1 if a < b else 0))
    if cmps and all(v >= 0 for v in cmps) and any(v > 0 for v in cmps):
        judgement = "科技相对占优"
    elif cmps and all(v <= 0 for v in cmps) and any(v < 0 for v in cmps):
        judgement = "非科技相对占优"
    elif cmps:
        judgement = "个股与ETF风格信号分化"
    else:
        judgement = "有效样本不足"

    ts, ns = stock_rows["科技"], stock_rows["非科技"]
    te, ne = etf_rows["科技"], etf_rows["非科技"]
    conclusion = (
        f"{judgement}：科技股均涨 {ts['avg_pct_chg'] or 0:+.2f}%（高开回落 {ts['gap_fade_rate_pct'] or 0:.1f}% · 量价配合 {ts['volume_price_confirm_rate_pct'] or 0:.1f}%），"
        f"非科技股均涨 {ns['avg_pct_chg'] or 0:+.2f}%（高开回落 {ns['gap_fade_rate_pct'] or 0:.1f}% · 量价配合 {ns['volume_price_confirm_rate_pct'] or 0:.1f}%）；"
        f"ETF 均涨：科技 {te['avg_pct_chg'] or 0:+.2f}% vs 非科技 {ne['avg_pct_chg'] or 0:+.2f}%。"
    )

    return {
        "trade_date": analytics.iso_date(latest_day),
        "judgement": judgement,
        "conclusion": conclusion,
        "stock_universe_count": len(stock_ctx_by_style["科技"]) + len(stock_ctx_by_style["非科技"]),
        "stock_rows": [stock_rows["科技"], stock_rows["非科技"]],
        "etf_rows": [etf_rows["科技"], etf_rows["非科技"]],
        "gates": gates,
    }


# ── 6. Index Resilience Pool (generate_index_resilience_pool.py) ──────────────

def build_resilience_pool(
    days: list[str],
    index_series: dict[str, list[dict]],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    stock_basic_map: dict[str, dict],
    daily_basic_latest: dict[str, dict],
    moneyflow_dc_latest: dict[str, dict],
    moneyflow_ths_latest: dict[str, dict],
    theme_cons_map: dict[str, list[dict]],
    top_themes_meta: dict[str, dict],
    limit_pools: dict[str, list[dict]],
    max_items: int = 300,
) -> dict:
    """Screen stocks that beat BOTH SH (000001.SH) and KCB50 (000688.SH) on weak AND strong days."""
    sh_pct = {
        str(r["trade_date"]): float(r["pct_chg"])
        for r in index_series.get("000001.SH", [])
        if analytics.opt_float(r.get("pct_chg")) is not None
    }
    kc_pct = {
        str(r["trade_date"]): float(r["pct_chg"])
        for r in index_series.get("000688.SH", [])
        if analytics.opt_float(r.get("pct_chg")) is not None
    }

    valid_days = [d for d in days if d in sh_pct and d in kc_pct and d in daily_ohlc_by_day]
    if not valid_days:
        return {"summary": {"total": 0, "down_days": 0, "up_days": 0, "top_themes": []}, "items": []}

    down_days = [d for d in valid_days if max(sh_pct[d], kc_pct[d]) <= 0.0]
    up_days = [d for d in valid_days if max(sh_pct[d], kc_pct[d]) > 0.0]
    require_both = bool(down_days and up_days)

    hits: dict[str, list[dict]] = defaultdict(list)
    for d in valid_days:
        sp, kp = sh_pct[d], kc_pct[d]
        best_idx = max(sp, kp)
        is_up_day = best_idx > 0.0
        for code, ohlc in daily_ohlc_by_day[d].items():
            pct = float(ohlc[5])
            if pct > sp and pct > kp:
                hits[code].append({
                    "date": d,
                    "pct": pct,
                    "excess": pct - best_idx,
                    "is_up": is_up_day,
                })

    # Theme lookup: DC active themes + 20-day limit-up lu_desc
    stock_themes: dict[str, list[str]] = defaultdict(list)
    for tcode, cons_rows in (theme_cons_map or {}).items():
        tname = str((top_themes_meta.get(tcode) or {}).get("name") or "").strip()
        if not tname:
            continue
        for crow in cons_rows:
            sc = str(crow.get("ts_code") or "").strip()
            if sc and tname not in stock_themes[sc]:
                stock_themes[sc].append(tname)

    limit_theme_cnt: dict[str, Counter] = defaultdict(Counter)
    valid_day_set = set(valid_days)
    for r in (limit_pools or {}).get("涨停池", []):
        if str(r.get("trade_date") or "") not in valid_day_set:
            continue
        sc = str(r.get("ts_code") or "").strip()
        if not sc:
            continue
        for c in analytics.extract_concepts(r.get("lu_desc")):
            if not analytics.is_ignored_mainline_theme(c):
                limit_theme_cnt[sc][c] += 1

    start_day, end_day = valid_days[0], valid_days[-1]
    start_map = daily_ohlc_by_day.get(start_day, {})
    end_map = daily_ohlc_by_day.get(end_day, {})

    all_rows: list[dict] = []
    theme_counter = Counter()

    for code, recs in hits.items():
        sb = stock_basic_map.get(code)
        if not sb:
            continue
        sname = str(sb.get("name") or code)
        if analytics.is_st_name(sname):
            continue
        down_recs = [r for r in recs if not r["is_up"]]
        up_recs = [r for r in recs if r["is_up"]]
        if require_both and (not down_recs or not up_recs):
            continue
        end_ohlc = end_map.get(code)
        if not end_ohlc or float(end_ohlc[6]) <= 0:
            continue
        start_ohlc = start_map.get(code)
        # Period return over the 20-day window
        if start_ohlc and float(start_ohlc[4]) > 0:
            period_ret = round((float(end_ohlc[3]) / float(start_ohlc[4]) - 1.0) * 100.0, 2)
        elif start_ohlc and float(start_ohlc[3]) > 0:
            period_ret = round((float(end_ohlc[3]) / float(start_ohlc[3]) - 1.0) * 100.0, 2)
        else:
            period_ret = None

        avg_excess = round(sum(r["excess"] for r in recs) / len(recs), 2)
        pct_today = round(float(end_ohlc[5]), 2)
        amt_qian = float(end_ohlc[6])

        dc_mf = moneyflow_dc_latest.get(code, {})
        ths_mf = moneyflow_ths_latest.get(code, {})
        db = daily_basic_latest.get(code, {})
        day_flow_wan = dc_mf.get("net_amount") if dc_mf.get("net_amount") is not None else ths_mf.get("net_amount")
        inflow_turn = dc_mf.get("net_amount_rate")
        if inflow_turn is None and day_flow_wan is not None and amt_qian > 0:
            inflow_turn = (day_flow_wan * 10.0) / amt_qian * 100.0
        d5_wan = ths_mf.get("net_d5_amount")
        circ_mv_wan = db.get("circ_mv")
        d5_mv_pct = (d5_wan / circ_mv_wan * 100.0) if (d5_wan is not None and circ_mv_wan and circ_mv_wan > 0) else None

        themes = list(stock_themes.get(code, []))
        for t, _ in limit_theme_cnt.get(code, Counter()).most_common(3):
            if t not in themes:
                themes.append(t)
        themes = themes[:3]

        trail = [
            f"{r['date'][4:6]}-{r['date'][6:8]}{'快' if r['is_up'] else '抗'}({r['excess']:+.1f})"
            for r in recs[-4:]
        ]
        all_rows.append({
            "ts_code": code,
            "name": sname,
            "industry": str(sb.get("industry") or ""),
            "themes": themes,
            "down_hits": len(down_recs),
            "up_hits": len(up_recs),
            "total_hits": len(recs),
            "hit_ratio_pct": round(len(recs) / len(valid_days) * 100.0, 1),
            "period_ret": period_ret,
            "pct_today": pct_today,
            "avg_excess": avg_excess,
            "inflow_yi": round(day_flow_wan / 10000.0, 2) if day_flow_wan is not None else None,
            "inflow_turn_pct": analytics.round_opt(inflow_turn, 2),
            "d5_inflow_yi": round(d5_wan / 10000.0, 2) if d5_wan is not None else None,
            "d5_mv_pct": analytics.round_opt(d5_mv_pct, 2),
            "circ_mv_yi": round(circ_mv_wan / 10000.0, 1) if circ_mv_wan else None,
            "recent_trail": " · ".join(trail),
        })

    all_rows.sort(
        key=lambda r: (
            -r["down_hits"],
            -r["up_hits"],
            -(r["period_ret"] if r["period_ret"] is not None else -9999.0),
            -r["avg_excess"],
            r["ts_code"],
        )
    )

    kept_items = all_rows[:max_items] if max_items and max_items > 0 else all_rows
    for r in all_rows[:120]:
        for t in r["themes"]:
            theme_counter[t] += 1
        if not r["themes"] and r["industry"]:
            theme_counter[r["industry"]] += 1

    return {
        "summary": {
            "start_date": analytics.iso_date(start_day),
            "end_date": analytics.iso_date(end_day),
            "window_days": len(valid_days),
            "down_days": len(down_days),
            "up_days": len(up_days),
            "total": len(all_rows),
            "shown": len(kept_items),
            "top_themes": [{"name": k, "count": v} for k, v in theme_counter.most_common(8)],
        },
        "items": kept_items,
    }


# ── 7. Full-Market Institutional Trend Breakout Radar (Zero Extra API Calls) ─

BREAKOUT_SIGNAL_ORDER = (
    "首次120日突破",
    "250日新高趋势",
    "首次60日突破",
    "平台蓄势起爆",
    "多头缩量回踩",
    "多头主升延续",
)
BREAKOUT_SIGNAL_RANK = {name: i + 1 for i, name in enumerate(BREAKOUT_SIGNAL_ORDER)}
BREAKOUT_BASE_SCORES = {
    "首次120日突破": 46.0,
    "250日新高趋势": 44.0,
    "平台蓄势起爆": 42.0,
    "首次60日突破": 39.0,
    "多头缩量回踩": 38.0,
    "多头主升延续": 34.0,
}


def build_trend_breakout_radar(
    all_days: list[str],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    stock_basic_map: dict[str, dict],
    daily_basic_latest: dict[str, dict],
    moneyflow_dc_latest: dict[str, dict],
    moneyflow_ths_latest: dict[str, dict],
    hs300_series: list[dict],
    *,
    control: dict | None = None,
    style_gates: dict | None = None,
    valuation_data: dict | None = None,
    earnings_data: dict | None = None,
    margin_data: dict | None = None,
    theme_cons_map: dict[str, list[dict]] | None = None,
    top_themes_meta: dict[str, dict] | None = None,
    min_amount_yi: float = 2.0,
    max_items: int = 200,
) -> dict:
    """Scan all 5,500+ A-shares for institutional MA-aligned breakouts & pullbacks (zero extra API calls)."""
    valid_days = [d for d in all_days if d in daily_ohlc_by_day]
    if not valid_days:
        return {
            "summary": {
                "trade_date": "",
                "min_amount_yi": min_amount_yi,
                "scanned_liquid": 0,
                "total": 0,
                "shown": 0,
                "signal_counts": {k: 0 for k in BREAKOUT_SIGNAL_ORDER},
                "mv_counts": {},
                "top_industries": [],
            },
            "items": [],
        }

    latest_day = valid_days[-1]
    window_days = valid_days[-261:]
    min_amt_qian = min_amount_yi * 100_000.0

    # Benchmark HS300 20d / 60d returns for Relative Strength (RS)
    hs_sorted = sorted(
        (r for r in (hs300_series or []) if str(r.get("trade_date", "")) <= latest_day and analytics.opt_float(r.get("close"))),
        key=lambda r: str(r["trade_date"]),
    )
    hs_ret20 = None
    hs_ret60 = None
    if len(hs_sorted) >= 21:
        c_end = float(hs_sorted[-1]["close"])
        c20 = float(hs_sorted[-21]["close"])
        if c20 > 0:
            hs_ret20 = (c_end / c20 - 1.0) * 100.0
    if len(hs_sorted) >= 61:
        c_end = float(hs_sorted[-1]["close"])
        c60 = float(hs_sorted[-61]["close"])
        if c60 > 0:
            hs_ret60 = (c_end / c60 - 1.0) * 100.0

    # Cross-table enrichment lookups
    low_val_names: dict[str, str] = {}
    for lv_rows in ((valuation_data or {}).get("levels") or {}).values():
        for row in lv_rows or []:
            nm = str(row.get("name") or "").strip()
            if not nm:
                continue
            if row.get("double_low"):
                low_val_names[nm] = "行业双低"
            elif row.get("zone") in {"极低估", "低估"} and nm not in low_val_names:
                low_val_names[nm] = f"行业{row['zone']}"

    cash_rich_codes = {str(r.get("ts_code") or "") for r in ((earnings_data or {}).get("cash_rich") or [])}
    gap_focus_codes = {
        str(r.get("ts_code") or "")
        for r in ((earnings_data or {}).get("strategy") or [])
        if any(k in str(r.get("signal") or "") for k in ("重点", "关注"))
    }
    margin_risk_map = {
        str(r.get("ts_code") or ""): str(r.get("risk_level") or "")
        for r in ((margin_data or {}).get("high_risk_stocks") or [])
        if r.get("risk_level") in {"高风险", "中高风险"}
    }

    stock_themes: dict[str, list[str]] = defaultdict(list)
    for tcode, cons_rows in (theme_cons_map or {}).items():
        tname = str(((top_themes_meta or {}).get(tcode) or {}).get("name") or "").strip()
        if not tname:
            continue
        for crow in cons_rows:
            sc = str(crow.get("ts_code") or "").strip()
            if sc and tname not in stock_themes[sc]:
                stock_themes[sc].append(tname)

    def _match_val_tag(industry: str) -> str:
        if not industry:
            return ""
        if industry in low_val_names:
            return low_val_names[industry]
        for nm, tag in low_val_names.items():
            if len(nm) >= 2 and (nm in industry or industry in nm):
                return tag
        return ""

    latest_map = daily_ohlc_by_day.get(latest_day, {})
    liquid_codes = [
        code for code, rec in latest_map.items()
        if rec and float(rec[6]) >= min_amt_qian and float(rec[3]) > 0
    ]

    # Pre-collect series only for liquid stocks active today (fast: ~1500 stocks x 260 days)
    liquid_set = set(liquid_codes)
    per_code: dict[str, list[list[float]]] = {c: [] for c in liquid_codes}
    for d in window_days:
        day_map = daily_ohlc_by_day.get(d)
        if not day_map:
            continue
        for c in liquid_set:
            rec = day_map.get(c)
            if rec is not None and rec[3] > 0:
                per_code[c].append(rec)

    global_entry_allowed = True if control is None else bool(control.get("entry_allowed", True))
    gates_map = style_gates or {}

    rows: list[dict] = []
    signal_counts: dict[str, int] = {k: 0 for k in BREAKOUT_SIGNAL_ORDER}
    mv_counts: Counter = Counter()
    ind_counts: Counter = Counter()

    for code, series in per_code.items():
        if len(series) < 126:
            continue
        sb = stock_basic_map.get(code) or {}
        name = str(sb.get("name") or code)
        if analytics.is_st_name(name):
            continue

        closes = [float(r[3]) for r in series]
        highs = [float(r[1]) for r in series]
        lows = [float(r[2]) for r in series]
        amts = [float(r[6]) for r in series]
        o, h, l, c, pc, pct, amt_qian = (float(x) for x in series[-1][:7])

        ma20 = sum(closes[-20:]) / 20.0
        ma60 = sum(closes[-60:]) / 60.0
        ma120 = sum(closes[-120:]) / 120.0
        ma20_p5 = sum(closes[-25:-5]) / 20.0
        ma60_p5 = sum(closes[-65:-5]) / 60.0
        if not (c > ma20 > ma60 > ma120 and ma20 > ma20_p5 and ma60 >= ma60_p5):
            continue

        avg_amt20 = sum(amts[-21:-1]) / 20.0
        if avg_amt20 <= 0:
            continue
        vr20 = amt_qian / avg_amt20
        amt_yi = amt_qian / 100_000.0
        avg_amt5_yi = (sum(amts[-5:]) / 5.0) / 100_000.0
        dist_ma20 = (c / ma20 - 1.0) * 100.0
        ma_spread = (ma20 / ma120 - 1.0) * 100.0
        close_pos = (c - l) / (h - l) if h > l else 1.0

        h60 = max(highs[-61:-1])
        h120 = max(highs[-121:-1])
        has_250 = len(highs) >= 200
        h250 = max(highs[-251:-1]) if len(highs) >= 251 else max(highs[:-1])

        prev5_120 = any(closes[-k] > max(highs[-120 - k:-k]) for k in range(2, 7) if len(highs) > 120 + k)
        prev5_60 = any(closes[-k] > max(highs[-60 - k:-k]) for k in range(2, 7) if len(highs) > 60 + k)
        base_high = max(highs[-65:-5])
        base_low = min(lows[-65:-5])
        base_amp = ((base_high / base_low) - 1.0) * 100.0 if base_low > 0 else 999.0

        broke60_ago = next(
            (k - 1 for k in range(2, 21) if len(highs) > 60 + k and closes[-k] > max(highs[-60 - k:-k])),
            None,
        )
        broke120_ago = next(
            (k - 1 for k in range(2, 12) if len(highs) > 120 + k and closes[-k] > max(highs[-120 - k:-k])),
            None,
        )

        dist_h60 = (c / h60 - 1.0) * 100.0 if h60 > 0 else -99.0
        dist_h120 = (c / h120 - 1.0) * 100.0 if h120 > 0 else -99.0

        signal = None
        breakout_days_ago = 0
        if c > h120 and not prev5_120 and vr20 >= 1.2 and dist_ma20 <= 12.0 and pct > 0:
            signal = "首次120日突破"
            breakout_days_ago = 0
        elif has_250 and c > h250 and dist_ma20 <= 15.0 and vr20 >= 0.9 and pct > 0 and close_pos >= 0.45:
            signal = "250日新高趋势"
            breakout_days_ago = 0
        elif c > h60 and not prev5_60 and vr20 >= 1.2 and dist_ma20 <= 10.0 and pct > 0:
            signal = "首次60日突破"
            breakout_days_ago = 0
        elif (
            base_amp <= 25.0 and vr20 >= 1.45 and pct >= 0.8 and dist_ma20 <= 5.5
            and close_pos >= 0.55 and (-4.0 <= dist_h120 <= 0.0 or -3.0 <= dist_h60 <= 0.0)
        ):
            signal = "平台蓄势起爆"
            breakout_days_ago = 0
        elif broke60_ago is not None and 0.0 <= dist_ma20 <= 3.5 and l <= ma20 * 1.02 and vr20 <= 0.95 and pct >= -2.5:
            signal = "多头缩量回踩"
            breakout_days_ago = broke60_ago
        elif broke120_ago is not None and avg_amt5_yi >= 3.0 and 0.0 < dist_ma20 <= 8.0 and pct >= -3.0:
            signal = "多头主升延续"
            breakout_days_ago = broke120_ago

        if not signal:
            continue

        industry = str(sb.get("industry") or "")
        themes = stock_themes.get(code, [])[:3]
        style = "科技" if _contains_tech_keyword(" ".join([name, industry, *themes])) else "非科技"

        ret20 = round((c / closes[-21] - 1.0) * 100.0, 2) if closes[-21] > 0 else None
        ret60 = round((c / closes[-61] - 1.0) * 100.0, 2) if closes[-61] > 0 else None
        rs20 = round(ret20 - hs_ret20, 2) if (ret20 is not None and hs_ret20 is not None) else None
        rs60 = round(ret60 - hs_ret60, 2) if (ret60 is not None and hs_ret60 is not None) else None

        dc_mf = moneyflow_dc_latest.get(code, {})
        ths_mf = moneyflow_ths_latest.get(code, {})
        db = daily_basic_latest.get(code, {})
        day_flow_wan = dc_mf.get("net_amount") if dc_mf.get("net_amount") is not None else ths_mf.get("net_amount")
        d5_wan = ths_mf.get("net_d5_amount")
        inflow_yi = round(day_flow_wan / 10000.0, 2) if day_flow_wan is not None else None
        d5_inflow_yi = round(d5_wan / 10000.0, 2) if d5_wan is not None else None
        circ_mv_wan = db.get("circ_mv")
        circ_mv_yi = round(circ_mv_wan / 10000.0, 1) if circ_mv_wan else None
        if circ_mv_yi is None:
            mv_tier = "未分类"
        elif circ_mv_yi >= 100.0:
            mv_tier = "大盘白马≥100亿"
        elif circ_mv_yi >= 20.0:
            mv_tier = "中盘20-100亿"
        else:
            mv_tier = "中小盘<20亿"

        nh_flags: list[str] = []
        if has_250 and c > h250:
            nh_flags.append("250日新高")
        if c > h120:
            nh_flags.append("120日新高")
        elif c > h60:
            nh_flags.append("60日新高")
        elif signal == "平台蓄势起爆":
            nh_flags.append("紧贴平台高点")
        elif breakout_days_ago > 0:
            nh_flags.append(f"{breakout_days_ago}日前破高")

        val_tag = _match_val_tag(industry)
        fund_tags: list[str] = []
        if val_tag:
            fund_tags.append(val_tag)
        if code in cash_rich_codes:
            fund_tags.append("现金流富裕")
        if code in gap_focus_codes:
            fund_tags.append("业绩断层")

        risk_flags: list[str] = []
        if code in margin_risk_map:
            risk_flags.append(f"两融{margin_risk_map[code]}")
        if dist_ma20 > 10.0:
            risk_flags.append("乖离偏大")
        if vr20 >= 2.2 and close_pos < 0.4:
            risk_flags.append("放量上影")

        # Institutional quality score (0-100)
        score = BREAKOUT_BASE_SCORES[signal]
        if base_amp <= 18.0:
            score += 14.0
        elif base_amp <= 25.0:
            score += 10.0
        elif base_amp <= 35.0:
            score += 5.0

        if signal == "多头缩量回踩":
            score += 10.0 if vr20 <= 0.85 else 6.0
        elif vr20 >= 1.6:
            score += 12.0
        elif vr20 >= 1.2:
            score += 8.0
        elif vr20 >= 1.0:
            score += 4.0

        if rs60 is not None:
            score += _clip(rs60 * 0.35, -4.0, 9.0)
        if rs20 is not None:
            score += _clip(rs20 * 0.35, -3.0, 5.0)
        if d5_inflow_yi is not None and d5_inflow_yi > 0:
            score += 6.0
        if inflow_yi is not None and inflow_yi > 0:
            score += 4.0
        if val_tag:
            score += 4.0
        if code in cash_rich_codes:
            score += 4.0
        if code in gap_focus_codes:
            score += 4.0
        if code in margin_risk_map:
            score -= 8.0
        if dist_ma20 > 10.0:
            score -= 6.0
        score = round(_clip(score, 0.0, 100.0), 1)

        if signal in {"首次120日突破", "首次60日突破", "平台蓄势起爆"}:
            native_action = "突破启动·重点跟踪"
        elif signal == "250日新高趋势":
            native_action = "强势主升·不追高" if dist_ma20 > 8.0 else "新高趋势·逢分歧跟踪"
        elif signal == "多头缩量回踩":
            native_action = "贴线低吸·观察承接"
        else:
            native_action = "趋势持有·等回踩MA20"

        exec_action = native_action
        gate_override = False
        if not global_entry_allowed:
            exec_action = "仅入观察池·总控禁开新仓"
            gate_override = True
        else:
            sg = gates_map.get(style)
            if sg is not None and not sg.get("entry_allowed", True):
                exec_action = f"仅入观察池·{style}风格禁开"
                gate_override = True

        signal_counts[signal] += 1
        mv_counts[mv_tier] += 1
        if industry:
            ind_counts[industry] += 1

        rows.append({
            "ts_code": code,
            "name": name,
            "industry": industry,
            "style": style,
            "themes": themes,
            "signal": signal,
            "signal_rank": BREAKOUT_SIGNAL_RANK[signal],
            "score": score,
            "close": round(c, 2),
            "pct_chg": round(pct, 2),
            "amount_yi": round(amt_yi, 2),
            "vr20": round(vr20, 2),
            "circ_mv_yi": circ_mv_yi,
            "mv_tier": mv_tier,
            "dist_ma20_pct": round(dist_ma20, 2),
            "base_amp_60d": round(base_amp, 1),
            "ma_spread_pct": round(ma_spread, 1),
            "ret20": ret20,
            "ret60": ret60,
            "rs20_hs300": rs20,
            "rs60_hs300": rs60,
            "inflow_yi": inflow_yi,
            "d5_inflow_yi": d5_inflow_yi,
            "breakout_days_ago": breakout_days_ago,
            "nh_flags": nh_flags,
            "fund_tags": fund_tags,
            "risk_flags": "、".join(risk_flags) if risk_flags else "—",
            "native_action": native_action,
            "exec_action": exec_action,
            "gate_override": gate_override,
        })

    rows.sort(
        key=lambda r: (
            0 if r["signal_rank"] <= 5 else 1,
            -r["score"],
            r["signal_rank"],
            -r["amount_yi"],
            r["ts_code"],
        )
    )
    kept = rows[:max_items] if max_items and max_items > 0 else rows
    return {
        "summary": {
            "trade_date": analytics.iso_date(latest_day),
            "min_amount_yi": min_amount_yi,
            "scanned_liquid": len(liquid_codes),
            "total": len(rows),
            "shown": len(kept),
            "signal_counts": signal_counts,
            "mv_counts": dict(mv_counts),
            "top_industries": [{"name": k, "count": v} for k, v in ind_counts.most_common(8)],
        },
        "items": kept,
    }


# ── 8. Daily Four-Red First-Day Scanner (4RED / hc4_P1, Zero Extra API Calls) ─

FOUR_RED_UP_BREAK_PCT = 0.03
FOUR_RED_DOWN_BREAK_PCT = 0.003
FOUR_RED_VOL_RATIO_MIN = 1.50
FOUR_RED_MAX_D_OPEN_ATR = 2.00
FOUR_RED_MAX_D_ATR_POS = 2.20
FOUR_RED_MAX_D_RET_LIMIT_RATIO = 0.65
FOUR_RED_MAX_D_RET_ABS_CAP = 18.0
FOUR_RED_MAX_GAP_LIMIT_RATIO = 0.30
FOUR_RED_MAX_UPPER_SHADOW_PCT = 35.0


def _four_red_board_limit_pct(ts_code: str) -> float:
    code = str(ts_code or "").upper()
    if code.endswith(".BJ"):
        return 30.0
    if code.startswith(("688", "300", "301")):
        return 20.0
    return 10.0


def _ema_series(values: list[float], span: int) -> list[float]:
    if not values:
        return []
    alpha = 2.0 / (span + 1.0)
    out = [float(values[0])]
    for v in values[1:]:
        out.append(alpha * float(v) + (1.0 - alpha) * out[-1])
    return out


def _atr_series(highs: list[float], lows: list[float], closes: list[float], period: int = 13) -> list[float | None]:
    n = len(closes)
    if n == 0:
        return []
    trs: list[float] = [abs(highs[0] - lows[0])]
    for i in range(1, n):
        pc = closes[i - 1]
        trs.append(max(abs(highs[i] - lows[i]), abs(highs[i] - pc), abs(lows[i] - pc)))
    out: list[float | None] = [None] * n
    run_sum = 0.0
    for i, tr in enumerate(trs):
        run_sum += tr
        if i >= period:
            run_sum -= trs[i - period]
        if i >= period - 1:
            out[i] = run_sum / period
    return out


def evaluate_four_red_series(ohlc_series: list[list[float]]) -> dict | None:
    """Evaluate the 4 daily sub-indicators (价值合金钢/决胜趋势王/投资定价线/企业套期保值) on OHLC series."""
    n = len(ohlc_series)
    if n < 65:
        return None
    opens = [float(r[0]) for r in ohlc_series]
    highs = [float(r[1]) for r in ohlc_series]
    lows = [float(r[2]) for r in ohlc_series]
    closes = [float(r[3]) for r in ohlc_series]
    amts = [float(r[6]) for r in ohlc_series]
    if any(c <= 0 or h <= 0 or l <= 0 for h, l, c in zip(highs[-45:], lows[-45:], closes[-45:])):
        return None

    yys = [(h + l + c) / 3.0 for h, l, c in zip(highs, lows, closes)]

    # 1) 价值合金钢 (20/40d high-low midlines)
    aa20: list[float | None] = [None] * n
    ay40: list[float | None] = [None] * n
    for i in range(19, n):
        aa20[i] = 0.5 * (max(highs[i - 19:i + 1]) + min(lows[i - 19:i + 1]))
    for i in range(39, n):
        ay40[i] = 0.5 * (max(highs[i - 39:i + 1]) + min(lows[i - 39:i + 1]))

    # 2) 决胜趋势王 (20/32d asymmetric slow KDJ with TDX recursive SMA alpha=0.25 / alpha=1/12)
    va4: list[float | None] = [None] * n
    a55: list[float | None] = [None] * n
    v_prev: float | None = None
    a_prev: float | None = None
    for i in range(31, n):
        ll20 = min(lows[i - 19:i + 1])
        hh32 = max(highs[i - 31:i + 1])
        if hh32 > ll20:
            zzc = ((closes[i] - ll20) / (hh32 - ll20)) * 100.0
            v_prev = zzc if v_prev is None else (0.25 * zzc + 0.75 * v_prev)
        va4[i] = v_prev
        if v_prev is not None:
            a_prev = v_prev if a_prev is None else ((1.0 / 12.0) * v_prev + (11.0 / 12.0) * a_prev)
        a55[i] = a_prev

    # 3) 投资定价线 (VA4 > A55 & 20d close high barslast < 20d close low barslast)
    hh1_c20: list[float] = [math.inf] * n
    ll1_c20: list[float] = [math.inf] * n
    prev_hc: float | None = None
    prev_lc: float | None = None
    hc_bars = math.inf
    lc_bars = math.inf
    for i in range(19, n):
        hc = max(closes[i - 19:i + 1])
        lc = min(closes[i - 19:i + 1])
        hc_bars = 0.0 if (prev_hc is not None and hc > prev_hc) else (hc_bars + 1.0)
        lc_bars = 0.0 if (prev_lc is not None and lc < prev_lc) else (lc_bars + 1.0)
        hh1_c20[i] = hc_bars
        ll1_c20[i] = lc_bars
        prev_hc, prev_lc = hc, lc

    # 4) 企业套期保值 (34~40d confirmed platform, +3% breakout red / -0.3% breakdown green)
    tya: list[float | None] = [None] * n
    for i in range(2, n):
        tya[i] = (yys[i] + yys[i - 1] + yys[i - 2]) / 3.0
    max34: list[float | None] = [None] * n
    min34: list[float | None] = [None] * n
    for i in range(35, n):
        win = tya[i - 33:i + 1]
        max34[i] = max(win)  # type: ignore[type-var]
        min34[i] = min(win)  # type: ignore[type-var]
    hda: list[float | None] = [None] * n
    lda: list[float | None] = [None] * n
    for i in range(39, n):
        hda[i] = sum(max34[i - 4:i + 1]) / 5.0  # type: ignore[arg-type]
        lda[i] = sum(min34[i - 4:i + 1]) / 5.0  # type: ignore[arg-type]
    hhv40: list[float | None] = [None] * n
    llv40: list[float | None] = [None] * n
    for i in range(41, n):
        win40 = tya[i - 39:i + 1]
        hhv40[i] = max(win40)  # type: ignore[type-var]
        llv40[i] = min(win40)  # type: ignore[type-var]

    hh_plat: list[float | None] = [None] * n
    ll_plat: list[float | None] = [None] * n
    hp: float | None = None
    lp: float | None = None
    for i in range(41, n):
        if hda[i - 1] is not None and hhv40[i] is not None and math.isclose(hda[i - 1], hhv40[i], rel_tol=1e-9, abs_tol=1e-8):
            hp = hda[i]
        if lda[i - 1] is not None and llv40[i] is not None and math.isclose(lda[i - 1], llv40[i], rel_tol=1e-9, abs_tol=1e-8):
            lp = lda[i]
        hh_plat[i] = hp
        ll_plat[i] = lp

    ub = math.inf
    db = math.inf
    prev_tq_red = False
    prev_all4 = False
    last_state: dict | None = None
    for i in range(42, n):
        up_brk = hh_plat[i - 1] is not None and closes[i] > hh_plat[i - 1] * (1.0 + FOUR_RED_UP_BREAK_PCT)
        dn_brk = ll_plat[i - 1] is not None and closes[i] < ll_plat[i - 1] * (1.0 - FOUR_RED_DOWN_BREAK_PCT)
        ub = 0.0 if up_brk else (ub + 1.0)
        db = 0.0 if dn_brk else (db + 1.0)
        tq_red = ub < db
        tq_cross = tq_red and (not prev_tq_red)

        aa_cur = aa20[i]
        ay_cur = ay40[i]
        aa_prev = aa20[i - 1]
        if aa_cur is None or ay_cur is None or aa_prev is None or va4[i] is None or a55[i] is None:
            prev_tq_red = tq_red
            prev_all4 = False
            continue
        yy_cur = yys[i]
        hjg_yel = ((yy_cur > aa_cur) and (yy_cur < ay_cur)) or ((yy_cur < aa_cur) and (yy_cur > ay_cur))
        hjg_red = bool((yy_cur > aa_prev) and (not hjg_yel))
        qsw_red = bool(va4[i] > a55[i])
        djx_red = bool(qsw_red and (hh1_c20[i] < ll1_c20[i]))
        all4 = bool(hjg_red and qsw_red and djx_red and tq_red)
        all4_first = bool(all4 and (not prev_all4))

        if i == n - 1:
            tq_hh = hh_plat[i - 1]
            break_pct = ((closes[i] / tq_hh - 1.0) * 100.0) if (tq_hh is not None and tq_hh > 0) else None
            mom = float(va4[i] - a55[i])
            avg_amt5 = sum(amts[i - 5:i]) / 5.0 if i >= 5 else 0.0
            vr5 = (amts[i] / avg_amt5) if avg_amt5 > 0 else None

            mid_series = _ema_series(closes, 26)
            atr_series = _atr_series(highs, lows, closes, 13)
            prev_close = closes[i - 1]
            prev_mid = mid_series[i - 1]
            rt_mid = mid_series[i]
            prev_atr = atr_series[i - 1]
            rt_atr = atr_series[i]
            day_open = opens[i] if opens[i] > 0 else closes[i]
            day_high = highs[i]
            day_low = lows[i]
            day_close = closes[i]

            open_atr_pos = ((day_open - prev_mid) / prev_atr) if (prev_atr and prev_atr > 0) else None
            d_atr_pos = ((day_close - rt_mid) / rt_atr) if (rt_atr and rt_atr > 0) else None
            d_ret_today = ((day_close / prev_close - 1.0) * 100.0) if prev_close > 0 else None
            d_gap_open = ((day_open / prev_close - 1.0) * 100.0) if prev_close > 0 else None
            upper_shadow = (
                ((day_high - max(day_close, day_open)) / (day_high - day_low)) * 100.0
                if day_high > day_low
                else 0.0
            )
            last_state = {
                "hjg_red": hjg_red,
                "qsw_red": qsw_red,
                "djx_red": djx_red,
                "tq_red": tq_red,
                "tq_cross": tq_cross,
                "all4_now": all4,
                "all4_first": all4_first,
                "tq_hh": round(tq_hh, 2) if tq_hh is not None else None,
                "break_pct": round(break_pct, 2) if break_pct is not None else None,
                "mom": round(mom, 2),
                "vr5": round(vr5, 2) if vr5 is not None else None,
                "open_atr_pos": round(open_atr_pos, 2) if open_atr_pos is not None else None,
                "d_atr_pos": round(d_atr_pos, 2) if d_atr_pos is not None else None,
                "d_ret_today": round(d_ret_today, 2) if d_ret_today is not None else None,
                "d_gap_open": round(d_gap_open, 2) if d_gap_open is not None else None,
                "upper_shadow": round(upper_shadow, 1),
            }
        prev_tq_red = tq_red
        prev_all4 = all4
    return last_state


def build_four_red_scanner(
    all_days: list[str],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    stock_basic_map: dict[str, dict],
    daily_basic_latest: dict[str, dict],
    moneyflow_dc_latest: dict[str, dict],
    moneyflow_ths_latest: dict[str, dict],
    *,
    control: dict | None = None,
    style_gates: dict | None = None,
    valuation_data: dict | None = None,
    earnings_data: dict | None = None,
    margin_data: dict | None = None,
    theme_cons_map: dict[str, list[dict]] | None = None,
    top_themes_meta: dict[str, dict] | None = None,
    min_amount_yi: float = 2.0,
    max_items: int = 200,
) -> dict:
    """Scan all 5,500+ A-shares for daily Four-Red First-Day (4RED / hc4_P1) + daily P0 checks."""
    valid_days = [d for d in all_days if d in daily_ohlc_by_day]
    if not valid_days:
        return {
            "summary": {
                "trade_date": "",
                "min_amount_yi": min_amount_yi,
                "scanned_liquid": 0,
                "all4_count": 0,
                "first_day_count": 0,
                "v15_count": 0,
                "p0_pass_count": 0,
                "top_industries": [],
            },
            "items": [],
        }

    latest_day = valid_days[-1]
    window_days = valid_days[-130:]
    min_amt_qian = min_amount_yi * 100_000.0

    low_val_names: dict[str, str] = {}
    for lv_rows in ((valuation_data or {}).get("levels") or {}).values():
        for row in lv_rows or []:
            nm = str(row.get("name") or "").strip()
            if not nm:
                continue
            if row.get("double_low"):
                low_val_names[nm] = "行业双低"
            elif row.get("zone") in {"极低估", "低估"} and nm not in low_val_names:
                low_val_names[nm] = f"行业{row['zone']}"

    cash_rich_codes = {str(r.get("ts_code") or "") for r in ((earnings_data or {}).get("cash_rich") or [])}
    gap_focus_codes = {
        str(r.get("ts_code") or "")
        for r in ((earnings_data or {}).get("strategy") or [])
        if any(k in str(r.get("signal") or "") for k in ("重点", "关注"))
    }
    margin_risk_map = {
        str(r.get("ts_code") or ""): str(r.get("risk_level") or "")
        for r in ((margin_data or {}).get("high_risk_stocks") or [])
        if r.get("risk_level") in {"高风险", "中高风险"}
    }
    stock_themes: dict[str, list[str]] = defaultdict(list)
    for tcode, cons_rows in (theme_cons_map or {}).items():
        tname = str(((top_themes_meta or {}).get(tcode) or {}).get("name") or "").strip()
        if not tname:
            continue
        for crow in cons_rows:
            sc = str(crow.get("ts_code") or "").strip()
            if sc and tname not in stock_themes[sc]:
                stock_themes[sc].append(tname)

    def _match_val_tag(industry: str) -> str:
        if not industry:
            return ""
        if industry in low_val_names:
            return low_val_names[industry]
        for nm, tag in low_val_names.items():
            if len(nm) >= 2 and (nm in industry or industry in nm):
                return tag
        return ""

    latest_map = daily_ohlc_by_day.get(latest_day, {})
    liquid_codes = [
        code for code, rec in latest_map.items()
        if rec and float(rec[6]) >= min_amt_qian and float(rec[3]) > 0
    ]
    liquid_set = set(liquid_codes)
    per_code: dict[str, list[list[float]]] = {c: [] for c in liquid_codes}
    for d in window_days:
        day_map = daily_ohlc_by_day.get(d)
        if not day_map:
            continue
        for c in liquid_set:
            rec = day_map.get(c)
            if rec is not None and rec[3] > 0:
                per_code[c].append(rec)

    global_entry_allowed = True if control is None else bool(control.get("entry_allowed", True))
    gates_map = style_gates or {}

    all4_count = 0
    v15_count = 0
    p0_pass_count = 0
    ind_counts: Counter = Counter()
    rows: list[dict] = []

    for code, series in per_code.items():
        if len(series) < 65:
            continue
        sb = stock_basic_map.get(code) or {}
        name = str(sb.get("name") or code)
        if analytics.is_st_name(name):
            continue
        st = evaluate_four_red_series(series)
        if not st:
            continue
        if st["all4_now"]:
            all4_count += 1
        if not st["all4_first"]:
            continue

        vr5 = st["vr5"]
        vol_ok = bool(vr5 is not None and vr5 >= FOUR_RED_VOL_RATIO_MIN)
        if vol_ok:
            v15_count += 1

        # Exact hc63 daily P0 5-rule guard (board-limit aware)
        limit_pct = _four_red_board_limit_pct(code)
        dret_cap = min(limit_pct * FOUR_RED_MAX_D_RET_LIMIT_RATIO, FOUR_RED_MAX_D_RET_ABS_CAP)
        gap_cap = limit_pct * FOUR_RED_MAX_GAP_LIMIT_RATIO

        p0_reasons: list[str] = []
        if st["open_atr_pos"] is None or st["open_atr_pos"] >= FOUR_RED_MAX_D_OPEN_ATR:
            p0_reasons.append(f"开盘ATR≥{FOUR_RED_MAX_D_OPEN_ATR:.1f}")
        if st["d_atr_pos"] is None or st["d_atr_pos"] > FOUR_RED_MAX_D_ATR_POS:
            p0_reasons.append(f"日线ATR>{FOUR_RED_MAX_D_ATR_POS:.1f}")
        if st["d_ret_today"] is None or st["d_ret_today"] > dret_cap:
            p0_reasons.append(f"涨幅>{dret_cap:.1f}%")
        if st["d_gap_open"] is None or st["d_gap_open"] > gap_cap:
            p0_reasons.append(f"高开>{gap_cap:.1f}%")
        if st["upper_shadow"] > FOUR_RED_MAX_UPPER_SHADOW_PCT:
            p0_reasons.append(f"上影>{FOUR_RED_MAX_UPPER_SHADOW_PCT:.0f}%")
        p0_pass = len(p0_reasons) == 0

        if vol_ok and p0_pass:
            tier = "四红首日·P0通过"
            tier_rank = 1
            p0_pass_count += 1
        elif vol_ok:
            tier = "四红首日·放量待核"
            tier_rank = 2
        else:
            tier = "四红首日·量比不足"
            tier_rank = 3

        # Score aligned with hc63's healthy-breakout preference (no chasing penalty!)
        brk = st["break_pct"]
        if brk is None:
            brk_term = 0.0
        elif brk < 0.0:
            brk_term = -10.0
        elif brk <= 5.0:
            brk_term = 5.0 + brk
        else:
            brk_term = max(-10.0, 10.0 - (brk - 5.0) * 3.0)

        d_atr = st["d_atr_pos"]
        atr_term = _clip(15.0 - max(0.0, (d_atr or 0.0) - 1.5) * 15.0, -15.0, 15.0) if d_atr is not None else 0.0
        cross_term = 5.0 if st["tq_cross"] else 0.0
        mom_term = _clip(st["mom"], 0.0, 40.0) * 0.25
        vr_term = _clip((vr5 or 0.0) - FOUR_RED_VOL_RATIO_MIN, 0.0, 2.5) * 4.0 if vol_ok else -6.0

        industry = str(sb.get("industry") or "")
        themes = stock_themes.get(code, [])[:3]
        style = "科技" if _contains_tech_keyword(" ".join([name, industry, *themes])) else "非科技"

        dc_mf = moneyflow_dc_latest.get(code, {})
        ths_mf = moneyflow_ths_latest.get(code, {})
        db = daily_basic_latest.get(code, {})
        day_flow_wan = dc_mf.get("net_amount") if dc_mf.get("net_amount") is not None else ths_mf.get("net_amount")
        d5_wan = ths_mf.get("net_d5_amount")
        inflow_yi = round(day_flow_wan / 10000.0, 2) if day_flow_wan is not None else None
        d5_inflow_yi = round(d5_wan / 10000.0, 2) if d5_wan is not None else None
        circ_mv_wan = db.get("circ_mv")
        circ_mv_yi = round(circ_mv_wan / 10000.0, 1) if circ_mv_wan else None
        if circ_mv_yi is None:
            mv_tier = "未分类"
        elif circ_mv_yi >= 100.0:
            mv_tier = "大盘白马≥100亿"
        elif circ_mv_yi >= 20.0:
            mv_tier = "中盘20-100亿"
        else:
            mv_tier = "中小盘<20亿"

        val_tag = _match_val_tag(industry)
        fund_tags: list[str] = []
        if st["tq_cross"]:
            fund_tags.append("套保首翻红")
        if val_tag:
            fund_tags.append(val_tag)
        if code in cash_rich_codes:
            fund_tags.append("现金流富裕")
        if code in gap_focus_codes:
            fund_tags.append("业绩断层")

        risk_flags: list[str] = list(p0_reasons)
        if code in margin_risk_map:
            risk_flags.append(f"两融{margin_risk_map[code]}")

        base_tier_score = 55.0 if tier_rank == 1 else (42.0 if tier_rank == 2 else 36.0)
        flow_term = (4.0 if (d5_inflow_yi or 0) > 0 else 0.0) + (3.0 if (inflow_yi or 0) > 0 else 0.0)
        bonus_term = (3.0 if val_tag else 0.0) + (3.0 if code in cash_rich_codes else 0.0) + (3.0 if code in gap_focus_codes else 0.0)
        risk_pen = 8.0 if code in margin_risk_map else 0.0
        score = round(_clip(base_tier_score + brk_term + atr_term + cross_term + mom_term + vr_term + flow_term + bonus_term - risk_pen, 0.0, 100.0), 1)

        if tier_rank == 1:
            native_action = "四红首日达标·待盘中60m/板块终审"
        elif tier_rank == 2:
            native_action = "放量四红·命中P0仅观察"
        else:
            native_action = "四红首日·待量比补足(≥1.5x)"

        exec_action = native_action
        gate_override = False
        if not global_entry_allowed:
            exec_action = "仅入观察池·总控禁开新仓"
            gate_override = True
        else:
            sg = gates_map.get(style)
            if sg is not None and not sg.get("entry_allowed", True):
                exec_action = f"仅入观察池·{style}风格禁开"
                gate_override = True

        if industry:
            ind_counts[industry] += 1

        last_rec = series[-1]
        rows.append({
            "ts_code": code,
            "name": name,
            "industry": industry,
            "style": style,
            "themes": themes,
            "tier": tier,
            "tier_rank": tier_rank,
            "score": score,
            "vol_ok": vol_ok,
            "p0_pass": p0_pass,
            "p0_reasons": "、".join(p0_reasons) if p0_reasons else "P0全通过",
            "close": round(float(last_rec[3]), 2),
            "pct_chg": round(float(last_rec[5]), 2),
            "amount_yi": round(float(last_rec[6]) / 100_000.0, 2),
            "vr5": vr5,
            "circ_mv_yi": circ_mv_yi,
            "mv_tier": mv_tier,
            "tq_hh": st["tq_hh"],
            "break_pct": st["break_pct"],
            "tq_cross": st["tq_cross"],
            "mom": st["mom"],
            "d_atr_pos": st["d_atr_pos"],
            "open_atr_pos": st["open_atr_pos"],
            "d_gap_open": st["d_gap_open"],
            "upper_shadow": st["upper_shadow"],
            "inflow_yi": inflow_yi,
            "d5_inflow_yi": d5_inflow_yi,
            "fund_tags": fund_tags,
            "risk_flags": "、".join(risk_flags) if risk_flags else "—",
            "native_action": native_action,
            "exec_action": exec_action,
            "gate_override": gate_override,
        })

    rows.sort(key=lambda r: (r["tier_rank"], -r["score"], -(r["vr5"] or 0.0), -r["amount_yi"], r["ts_code"]))
    kept = rows[:max_items] if max_items and max_items > 0 else rows
    return {
        "summary": {
            "trade_date": analytics.iso_date(latest_day),
            "min_amount_yi": min_amount_yi,
            "scanned_liquid": len(liquid_codes),
            "all4_count": all4_count,
            "first_day_count": len(rows),
            "v15_count": v15_count,
            "p0_pass_count": p0_pass_count,
            "shown": len(kept),
            "top_industries": [{"name": k, "count": v} for k, v in ind_counts.most_common(8)],
        },
        "items": kept,
    }
