"""Fetch recent A-share market, emotion, sector, theme, stock candidate & Core ETF data and publish static artifacts."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
import shutil
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    from scripts import analytics, analytics_extra, brief_feeds, cache_store, closing, confluence, daily_leaders, export_excel, main_theme_radar, price_signals, publication, review_history
except ImportError:
    import analytics
    import analytics_extra
    import brief_feeds
    import closing
    import cache_store
    import confluence
    import daily_leaders
    import export_excel
    import main_theme_radar
    import price_signals
    import publication
    import review_history


API_URL = "https://api.tushare.pro"
SHANGHAI = timezone(timedelta(hours=8))
WINDOW = 20
INDEX_LOOKBACK = 65
DC_RADAR_LOOKBACK = 65
NHNL_LOOKBACK = 270  # 250-day NHNL window + 20 display sessions
SCHEMA_VERSION = 6
OUTPUT = Path(__file__).resolve().parents[1] / "site" / "data" / "snapshot.json"
EXCEL_OUTPUT = Path(__file__).resolve().parents[1] / "site" / "data" / "daily_report.xlsx"
BOARD_KINDS = ("行业", "概念")
LIMIT_TYPES = ("涨停池", "跌停池", "炸板池", "冲刺涨停")


def query(token: str, endpoint: str, fields: str, **params) -> list[dict]:
    body = json.dumps({"api_name": endpoint, "token": token, "params": params, "fields": fields}).encode()
    request = Request(API_URL, body, {"Content-Type": "application/json"})
    reply = None
    for attempt in range(4):
        try:
            with urlopen(request, timeout=30) as response:
                reply = json.load(response)
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            if isinstance(error, HTTPError) and error.code not in (408, 429, 500, 502, 503, 504):
                raise ValueError(f"{endpoint} HTTP {error.code}") from error
            if attempt == 3:
                raise ValueError(f"{endpoint} 请求失败：{error}") from error
            sleep(2 ** attempt)
            continue

        if reply.get("code") == 0:
            break
        msg = str(reply.get("msg") or "").replace(token, "[已隐藏]")
        is_rate_limit = any(k in msg for k in ("每分钟", "频率", "频次", "limit", "too many"))
        if is_rate_limit and attempt < 3:
            sleep(8 * (attempt + 1))
            continue
        raise ValueError(f"{endpoint} 返回错误 {reply.get('code')}：{msg}")

    table = (reply or {}).get("data") or {}
    headers = table.get("fields", [])
    items = table.get("items") or []
    if items and fields and not set(fields.split(",")).issubset(headers):
        raise ValueError(f"{endpoint} 缺少请求字段")
    return [dict(zip(headers, values, strict=True)) for values in items]


def query_range_chunked(
    token: str,
    endpoint: str,
    fields: str,
    days_list: list[str],
    row_limit: int,
    **extra_params,
) -> list[dict]:
    """Query a date range, recursively splitting in half if rows approach the Tushare row cap."""
    if not days_list:
        return []
    start_date, end_date = days_list[0], days_list[-1]
    rows = query(token, endpoint, fields, start_date=start_date, end_date=end_date, **extra_params)
    if len(rows) >= row_limit and len(days_list) > 1:
        mid = len(days_list) // 2
        return (
            query_range_chunked(token, endpoint, fields, days_list[:mid], row_limit, **extra_params)
            + query_range_chunked(token, endpoint, fields, days_list[mid:], row_limit, **extra_params)
        )
    return rows


def recent_trade_days(calendar: list[dict], end: date, count: int = WINDOW) -> list[str]:
    cutoff = end.strftime("%Y%m%d")
    days = sorted({
        str(row["cal_date"])
        for row in calendar
        if str(row["is_open"]) == "1" and str(row["cal_date"]) <= cutoff
    })[-count:]
    if len(days) != count:
        raise ValueError(f"截至 {end} 只找到 {len(days)} 个开市日，需要 {count} 个")
    return days


def require_day(rows: list[dict], endpoint: str, day: str, code_field: str) -> None:
    codes = {row[code_field] for row in rows}
    if (
        not rows
        or {str(row["trade_date"]) for row in rows} != {day}
        or not all(codes)
        or len(codes) != len(rows)
    ):
        raise ValueError(f"{endpoint} {day} 返回空值、日期不符或代码重复")


def market_summary(day: str, rows: list[dict]) -> dict:
    changes = [float(row["pct_chg"]) for row in rows]
    turnover = sum(float(row["amount"]) for row in rows) / 100_000  # 千元 → 亿元
    if not all(map(math.isfinite, changes)) or not math.isfinite(turnover) or turnover <= 0:
        raise ValueError(f"daily {day} 行情金额或涨跌幅无效")
    return {
        "date": analytics.iso_date(day),
        "up": sum(value > 0 for value in changes),
        "down": sum(value < 0 for value in changes),
        "flat": sum(value == 0 for value in changes),
        "turnover_yi": round(turnover, 2),
    }


def board_daily_day(rows: list[dict], names: dict[str, str]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for row in rows:
        code = row["ts_code"]
        if code not in names:
            continue
        change = analytics.opt_float(row.get("pct_change"))
        close = analytics.opt_float(row.get("close"))
        vol = analytics.opt_float(row.get("vol"))
        amount = analytics.opt_float(row.get("amount"))
        if change is None or change < -100 or close is None or vol is None or amount is None:
            continue
        result[code] = {
            "name": names[code],
            "pct_change": change,
            "close": close,
            "vol": vol,
            "amount": amount,
            "turnover_rate": analytics.opt_float(row.get("turnover_rate")),
        }
    return result


def theme_day(rows: list[dict]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for row in rows:
        code = str(row.get("theme_code") or "").strip()
        name = str(row.get("name") or "").strip()
        change = analytics.opt_float(row.get("pct_change"))
        if not code or not name or change is None or change < -100:
            continue
        main_change = analytics.opt_float(row.get("main_change"))
        result[code] = {
            "name": name,
            "pct_change": change,
            "hot": analytics.opt_float(row.get("hot")) or 0.0,
            "sort": analytics.opt_float(row.get("sort")) or 999.0,
            "strength": analytics.opt_float(row.get("strength")) or 0.0,
            "z_t_num": analytics.opt_float(row.get("z_t_num")) or 0.0,
            "main_change_yi": (main_change / 1e8) if main_change is not None else 0.0,
            "lead_stock": str(row.get("lead_stock") or "").strip(),
            "lead_stock_pct": analytics.opt_float(row.get("lead_stock_pct_change")),
        }
    return result


def query_all_pages(token: str, endpoint: str, fields: str, **params) -> list[dict]:
    """Some VIP endpoints cap a response below the requested limit."""
    rows = []
    seen = set()
    offset = 0
    while True:
        page = query(token, endpoint, fields, limit=4000, offset=offset, **params)
        if not page:
            return rows
        previous_count = len(rows)
        for row in page:
            key = tuple(row.get(field) for field in fields.split(","))
            if key not in seen:
                seen.add(key)
                rows.append(row)
        if len(rows) == previous_count:
            raise ValueError(f"{endpoint} 分页未前进（offset={offset}），请核查接口返回")
        offset += len(page)


def short_history(days: list[str], daily: list[dict], meta: dict, is_theme: bool) -> list[dict]:
    result = []
    for code, latest in daily[-1].items():
        name = latest["name"]
        if is_theme and analytics.is_excluded_dc_theme(name):
            continue
        available = [i for i, day in enumerate(daily) if code in day]
        if len(available) == len(days):
            continue
        def recent_return(n):
            if len(days) < n or any(code not in day for day in daily[-n:]):
                return None
            return analytics.cumulative_return([day[code]["pct_change"] for day in daily[-n:]])
        info = meta.get(code, {})
        result.append({
            "code": code, "name": name, "first_date": analytics.iso_date(days[available[0]]),
            "available_days": len(available), "pct_today": latest["pct_change"],
            "return3": recent_return(3), "return5": recent_return(5),
            "limit_up": latest.get("z_t_num"), "leading": latest.get("lead_stock") or info.get("leading"),
            "leading_pct": latest.get("lead_stock_pct") if is_theme else info.get("leading_pct"),
        })
    return sorted(result, key=lambda row: (-row["pct_today"], row["name"]))


def _compute_etf_share_changes(
    share_by_day: dict[str, dict[str, float]],
    target_days: list[str],
) -> tuple[dict[str, dict], str]:
    """Compute 1-day and 5-day ETF share changes from exchange snapshots."""
    out: dict[str, dict] = {}
    dates = []
    for code, *_ in analytics.CORE_ETFS:
        available = [d for d in target_days[-2:] if share_by_day.get(d, {}).get(code, 0) > 0]
        if not available:
            continue
        latest_d = available[-1]
        dates.append(latest_d)
        i = target_days.index(latest_d)
        prev1_d = target_days[i - 1] if i >= 1 else ""
        prev5_d = target_days[i - 5] if i >= 5 else ""
        cur = share_by_day[latest_d][code]
        p1 = share_by_day.get(prev1_d, {}).get(code)
        p5 = share_by_day.get(prev5_d, {}).get(code)
        # Filter out obvious split/reverse-split discontinuities (>80% single-day jump)
        chg1 = ((cur / p1 - 1.0) * 100.0) if (p1 and p1 > 0 and 0.2 <= cur / p1 <= 5.0) else None
        chg5 = ((cur / p5 - 1.0) * 100.0) if (p5 and p5 > 0 and 0.2 <= cur / p5 <= 5.0) else None
        out[code] = {"share_1d_pct": chg1, "share_5d_pct": chg5, "share_date": analytics.iso_date(latest_d),
                     "share_prev1_date": analytics.iso_date(prev1_d) if p1 else None,
                     "share_prev5_date": analytics.iso_date(prev5_d) if p5 else None}
    return out, max(dates, default="")


def build_snapshot(
    days: list[str],
    market_by_day: dict[str, dict],
    boards_by_day: dict[str, dict[str, dict[str, dict]]],
    themes_by_day: dict[str, dict[str, dict]],
    index_meta: dict[str, dict],
    index_series: dict[str, list[dict]],
    limit_pools: dict[str, list[dict]],
    limit_days: list[str],
    mkt_moneyflow: dict[str, dict],
    ind_moneyflow_latest: dict[str, dict[str, dict]],
    ind_moneyflow_5d: dict[str, dict[str, float]],
    etf_series: dict[str, list[dict]],
    *,
    daily_stock_history: dict[str, dict[str, dict]] | None = None,
    stock_basic_map: dict[str, dict] | None = None,
    daily_basic_latest: dict[str, dict] | None = None,
    moneyflow_dc_latest: dict[str, dict] | None = None,
    moneyflow_ths_latest: dict[str, dict] | None = None,
    top_inst_latest: list[dict] | None = None,
    top_inst_prev2d: list[dict] | None = None,
    hm_detail_latest: list[dict] | None = None,
    hm_list_rows: list[dict] | None = None,
    theme_cons_map: dict[str, list[dict]] | None = None,
    etf_shares: dict[str, dict] | None = None,
    etf_share_date: str = "",
    etf_holdings: dict[str, list[dict]] | None = None,
    theme_analysis_precomputed: dict | None = None,
    nhnl_data: dict | None = None,
    margin_data: dict | None = None,
    valuation_data: dict | None = None,
    earnings_data: dict | None = None,
    style_radar_data: dict | None = None,
    resilience_data: dict | None = None,
) -> dict:
    """Validate coverage across all feeds and assemble the complete unified dashboard snapshot."""
    latest_day = days[-1]
    stock_hist = daily_stock_history or {}

    # 1. Broad-market benchmark indices (fail closed if latest_day missing)
    indices = analytics.build_index_snapshots(index_series, latest_day)
    sh_pct_by_day = {
        str(r["trade_date"]): float(r["pct_chg"])
        for r in index_series.get("000001.SH", [])
        if analytics.opt_float(r.get("pct_chg")) is not None
    }
    kcb50_pct_today = next((idx["pct_chg"] for idx in indices if idx["ts_code"] == "000688.SH"), None)

    # 2. Limit-pool fail-closed validation + dual-track leader feedback + Layer 1 / Layer 2
    analytics.validate_limit_pools(days, limit_pools)
    daily_stock_pct = {
        td: {code: rec["pct_chg"] for code, rec in stocks.items()}
        for td, stocks in stock_hist.items()
    }
    limit_by_day, ladder, hot_limit_themes = analytics.compute_limit_metrics(
        limit_days, limit_pools, daily_stock_pct=daily_stock_pct
    )
    l1_by_day = analytics.compute_layer1_series(days, market_by_day, sh_pct_by_day, limit_by_day)
    l2_by_day = analytics.compute_layer2_series(days, market_by_day, limit_by_day, l1_by_day)

    # 3. Enrich daily market time series
    market_rows: list[dict] = []
    market_amount_yuan: dict[str, float] = {}
    for i, day in enumerate(days):
        base = dict(market_by_day[day])
        market_amount_yuan[day] = base["turnover_yi"] * 1e8
        prior5 = [market_by_day[d]["turnover_yi"] for d in days[max(0, i - 5): i]]
        turn_ratio5 = round(base["turnover_yi"] / (sum(prior5) / len(prior5)), 2) if len(prior5) == 5 else None

        lim = limit_by_day[day]
        mf = mkt_moneyflow.get(day, {})
        l1 = l1_by_day[day]
        l2 = l2_by_day[day]

        base.update({
            "turnover_ratio5": turn_ratio5,
            "sh_pct": analytics.round_opt(sh_pct_by_day.get(day), 2),
            "limit_up": lim["limit_up"],
            "limit_down": lim["limit_down"],
            "zhaban": lim["zhaban"],
            "seal_rate": analytics.round_opt(lim["seal_rate"] * 100.0, 1) if lim["seal_rate"] is not None else None,
            "zhaban_rate": analytics.round_opt(lim["zhaban_rate"] * 100.0, 1) if lim["zhaban_rate"] is not None else None,
            "lb_count": lim["lb_count"],
            "lb_height": lim["lb_height"],
            "rate_1to2": analytics.round_opt(lim["rate_1to2"] * 100.0, 1) if lim["rate_1to2"] is not None else None,
            "rate_2to3": analytics.round_opt(lim["rate_2to3"] * 100.0, 1) if lim["rate_2to3"] is not None else None,
            "rate_3to4": analytics.round_opt(lim["rate_3to4"] * 100.0, 1) if lim["rate_3to4"] is not None else None,
            "seal_rate_3p": analytics.round_opt(lim["seal_rate_3p"] * 100.0, 1) if lim["seal_rate_3p"] is not None else None,
            "emotion_strength": l2["strength"],
            "net_inflow_yi": mf.get("net_amount_yi"),
            "net_inflow_rate": mf.get("net_amount_rate"),
            "elg_inflow_yi": mf.get("elg_amount_yi"),
            "lg_inflow_yi": mf.get("lg_amount_yi"),
            "l1_score": l1["score"],
            "l1_label": l1["label"],
            "l1_trend": l1["trend"],
            "l1_combo": l1["combo"],
            "l2_score": l2["total_score"],
            "l2_label": l2["label"],
            "core_feedback": l2["core_feedback"],
        })
        market_rows.append(base)

    # 4. Eastmoney 行业 / 概念 full-sample dual-window trend scoring
    sectors: dict[str, dict] = {}
    for kind in BOARD_KINDS:
        daily = [boards_by_day[day][kind] for day in days]
        coverage = median(map(len, daily))
        if not coverage or any(len(rows) < coverage * 0.8 for rows in daily):
            raise ValueError(f"{kind}板块的近 {len(days)} 个交易日数据覆盖不足")
        common_codes = set(daily[0]).intersection(*daily[1:])
        if len(common_codes) < coverage * 0.8:
            raise ValueError(f"{kind}近 {len(days)} 日可比板块覆盖不足，完整序列仅 {len(common_codes)} 个")
        series_by_code = {code: [on_day[code] for on_day in daily] for code in common_codes}
        sectors[kind] = analytics.build_board_rankings(
            days=days,
            series_by_code=series_by_code,
            index_meta=index_meta,
            market_amount_yuan=market_amount_yuan,
            moneyflow_latest=ind_moneyflow_latest.get(kind, {}),
            moneyflow_5d_yi=ind_moneyflow_5d.get(kind, {}),
        )

    # 5. Eastmoney 题材 full-sample prediction, risks & resonance axes
    if theme_analysis_precomputed is not None:
        theme_analysis = theme_analysis_precomputed
    else:
        theme_daily = [themes_by_day[day] for day in days]
        theme_cov = median(map(len, theme_daily))
        if not theme_cov or any(len(rows) < theme_cov * 0.8 for rows in theme_daily):
            raise ValueError(f"题材板块的近 {len(days)} 个交易日数据覆盖不足")
        common_themes = set(theme_daily[0]).intersection(*theme_daily[1:])
        if len(common_themes) < theme_cov * 0.8:
            raise ValueError(f"题材近 {len(days)} 日可比板块覆盖不足，完整序列仅 {len(common_themes)} 个")
        theme_series = {code: [on_day[code] for on_day in theme_daily] for code in common_themes}
        theme_analysis = analytics.build_theme_analysis(days, theme_series)
    sectors["题材"] = {
        "summary": theme_analysis["summary"],
        "items": theme_analysis["items"],
        "by20": theme_analysis["by20"],
        "by5": theme_analysis["by5"],
    }

    concepts = [boards_by_day[day]["概念"] for day in days]
    sectors["概念"]["new_items"] = short_history(days, concepts, index_meta, False)
    sectors["题材"]["new_items"] = short_history(days, [themes_by_day[day] for day in days], {}, True)

    # 6. Next-day stock candidates (next_day_buy_candidates)
    zt_codes_latest = {
        str(r.get("ts_code") or "").strip()
        for r in limit_pools.get("涨停池", [])
        if str(r.get("trade_date") or "").strip() == latest_day and not analytics.is_st_name(r.get("name"))
    }
    top_themes_meta = {t["theme_code"]: t for t in theme_analysis["items"]}
    candidates_data = analytics.build_next_day_candidates(
        days=days,
        stock_basic_map=stock_basic_map or {},
        daily_stock_history=stock_hist,
        daily_basic_latest=daily_basic_latest or {},
        moneyflow_dc_latest=moneyflow_dc_latest or {},
        moneyflow_ths_latest=moneyflow_ths_latest or {},
        top_inst_latest=top_inst_latest or [],
        top_inst_prev2d=top_inst_prev2d or [],
        hm_detail_latest=hm_detail_latest or [],
        hm_list_rows=hm_list_rows or [],
        theme_cons_map=theme_cons_map or {},
        top_themes_meta=top_themes_meta,
        zt_codes_latest=zt_codes_latest,
        kcb50_pct_today=kcb50_pct_today,
    )

    # 7. Core ETF thermometer (fail closed if < 80% have same-day quotes)
    etf_data = analytics.build_etf_thermometer(
        etf_series=etf_series,
        sh_series=index_series.get("000001.SH", []),
        target_day=latest_day,
        etf_shares=etf_shares,
        etf_holdings=etf_holdings,
        daily_stock_latest=stock_hist.get(latest_day),
        moneyflow_dc_latest=moneyflow_dc_latest,
        stock_basic_map=stock_basic_map,
    )
    if etf_share_date:
        etf_data["summary"]["share_date"] = analytics.iso_date(etf_share_date)

    # 8. Total control panel + unified control-gate enforcement across ETFs & stock candidates
    latest_market = market_rows[-1]
    control = analytics.build_control_panel(
        latest_market=latest_market,
        indices=indices,
        latest_l1=l1_by_day[latest_day],
        latest_l2=l2_by_day[latest_day],
        theme_result=theme_analysis,
    )
    analytics.apply_control_gates(control, etf_data, candidates_data)

    return {
        "schema_version": SCHEMA_VERSION,
        "trade_date": latest_market["date"],
        "generated_at": datetime.now(SHANGHAI).isoformat(timespec="seconds"),
        "control": control,
        "indices": indices,
        "market": market_rows,
        "emotion": {
            "latest": {
                "date": latest_market["date"],
                "limit_up": latest_market["limit_up"],
                "limit_down": latest_market["limit_down"],
                "zhaban": latest_market["zhaban"],
                "seal_rate": latest_market["seal_rate"],
                "zhaban_rate": latest_market["zhaban_rate"],
                "lb_count": latest_market["lb_count"],
                "lb_height": latest_market["lb_height"],
                "rate_1to2": latest_market["rate_1to2"],
                "rate_2to3": latest_market["rate_2to3"],
                "rate_3to4": latest_market["rate_3to4"],
                "seal_rate_3p": latest_market["seal_rate_3p"],
                "emotion_strength": latest_market["emotion_strength"],
                "core_feedback": l2_by_day[latest_day]["core_feedback"],
                "today_leader_hint": l2_by_day[latest_day]["today_leader_hint"],
                "prev_leaders": l2_by_day[latest_day]["prev_leaders"],
                "today_leaders": l2_by_day[latest_day]["today_leaders"],
                "mainline_themes": l2_by_day[latest_day]["mainline_themes"],
            },
            "ladder": ladder[:40],
            "hot_limit_themes": hot_limit_themes,
        },
        "sectors": sectors,
        "peer_review": analytics.peer_review(stock_basic_map or {}, stock_hist.get(latest_day, {})),
        "candidates": candidates_data,
        "etf": etf_data,
        "nhnl": nhnl_data,
        "margin": margin_data,
        "valuation": valuation_data,
        "earnings": earnings_data,
        "style_radar": style_radar_data,
        "resilience": resilience_data,
    }


def _pack_daily_ohlc(stocks: list[dict]) -> dict[str, list[float]]:
    """Pack daily rows as {ts_code: [o, h, l, c, pc, pct, amt, vol]} (8 floats; backward-compatible with >=7)."""
    out: dict[str, list[float]] = {}
    for r in stocks:
        code = str(r.get("ts_code") or "").strip()
        if not code:
            continue
        o = analytics.opt_float(r.get("open")) or 0.0
        h = analytics.opt_float(r.get("high")) or 0.0
        lo = analytics.opt_float(r.get("low")) or 0.0
        c = analytics.opt_float(r.get("close")) or 0.0
        pc = analytics.opt_float(r.get("pre_close")) or 0.0
        pct = analytics.opt_float(r.get("pct_chg")) or 0.0
        amt = analytics.opt_float(r.get("amount")) or 0.0
        vol = analytics.opt_float(r.get("vol")) or 0.0
        out[code] = [round(o, 3), round(h, 3), round(lo, 3), round(c, 3), round(pc, 3), round(pct, 2), round(amt, 2), round(vol, 2)]
    return out


def _market_summary_from_packed(day: str, packed: dict[str, list[float]]) -> dict:
    changes = [float(v[5]) for v in packed.values()]
    turnover = sum(float(v[6]) for v in packed.values()) / 100_000
    if not changes or not all(map(math.isfinite, changes)) or not math.isfinite(turnover) or turnover <= 0:
        raise ValueError(f"daily {day} 缓存行情金额或涨跌幅无效")
    return {
        "date": analytics.iso_date(day),
        "up": sum(value > 0 for value in changes),
        "down": sum(value < 0 for value in changes),
        "flat": sum(value == 0 for value in changes),
        "turnover_yi": round(turnover, 2),
    }


def _board_daily_from_packed(packed: dict[str, list[float]], names: dict[str, str]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for code, vals in packed.items():
        if code not in names or len(vals) < 5:
            continue
        close, change, amount, tr, vol = float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3]), float(vals[4])
        if change < -100 or close <= 0:
            continue
        result[code] = {
            "name": names[code],
            "pct_change": change,
            "close": close,
            "vol": vol,
            "amount": amount,
            "turnover_rate": tr,
        }
    return result


def _pack_margin_detail(rows: list[dict]) -> dict[str, list[float | None]]:
    out: dict[str, list[float | None]] = {}
    for r in rows:
        code = str(r.get("ts_code") or "").strip()
        if not code:
            continue
        out[code] = [
            analytics.opt_float(r.get("rzye")),
            analytics.opt_float(r.get("rzmre")),
            analytics.opt_float(r.get("rzche")),
            analytics.opt_float(r.get("rqye")),
            analytics.opt_float(r.get("rqyl")),
            analytics.opt_float(r.get("rqchl")),
            analytics.opt_float(r.get("rqmcl")),
            analytics.opt_float(r.get("rzrqye")),
        ]
    return out


def _pack_dc_daily(quotes: list[dict]) -> dict[str, list[float]]:
    """Pack dc_daily rows as {ts_code: [close, pct_change, amount, turnover_rate, vol]} (5 floats; backward-compatible)."""
    out: dict[str, list[float]] = {}
    for r in quotes:
        code = str(r.get("ts_code") or "").strip()
        c = analytics.opt_float(r.get("close"))
        if not code or c is None or c <= 0.0:
            continue
        pct = analytics.opt_float(r.get("pct_change")) or 0.0
        amt = analytics.opt_float(r.get("amount")) or 0.0
        tr = analytics.opt_float(r.get("turnover_rate")) or 0.0
        vol = analytics.opt_float(r.get("vol")) or 0.0
        out[code] = [round(c, 3), round(pct, 2), round(amt, 2), round(tr, 2), round(vol, 2)]
    return out


def _collect_dc_daily_65(
    token: str,
    radar_days: list[str],
    recent_dc_by_day: dict[str, dict[str, list[float]]],
) -> dict[str, dict[str, list[float]]]:
    """Assemble 65 trading days of Eastmoney dc_daily using incremental per-day gzip cache."""
    dc_by_day: dict[str, dict[str, list[float]]] = dict(recent_dc_by_day)
    for d, packed in recent_dc_by_day.items():
        cache_store.save_dc_daily_day(d, packed)

    missing: list[str] = []
    for d in radar_days:
        if d in dc_by_day:
            continue
        cached = cache_store.load_dc_daily_day(d)
        if cached:
            dc_by_day[d] = cached
        else:
            missing.append(d)

    if missing:
        print(f"真主线双雷达 dc_daily 历史补拉：缺失 {len(missing)}/{len(radar_days)} 个交易日…", flush=True)
        fields = "ts_code,trade_date,close,vol,amount,pct_change,turnover_rate"

        def _fetch_dc_day(day: str) -> tuple[str, dict[str, list[float]]]:
            rows = query(token, "dc_daily", fields, trade_date=day)
            require_day(rows, "dc_daily", day, "ts_code")
            packed = _pack_dc_daily(rows)
            cache_store.save_dc_daily_day(day, packed)
            return day, packed

        with ThreadPoolExecutor(max_workers=3) as pool:
            done_n = 0
            for d, packed in pool.map(_fetch_dc_day, missing):
                dc_by_day[d] = packed
                done_n += 1
                if done_n % 20 == 0 or done_n == len(missing):
                    print(f"  dc_daily 历史进度：{done_n}/{len(missing)}", flush=True)
    else:
        print(f"真主线双雷达 dc_daily 命中缓存：{len(radar_days)}/{len(radar_days)} 日", flush=True)

    cache_store.prune_dc_daily_days(set(radar_days))
    return dc_by_day


def _collect_daily_270(
    token: str,
    nhnl_days: list[str],
    recent_ohlc_by_day: dict[str, dict[str, list[float]]],
) -> dict[str, dict[str, list[float]]]:
    """Assemble 270 trading days of A-share OHLCV using incremental per-day gzip cache."""
    ohlc_by_day: dict[str, dict[str, list[float]]] = dict(recent_ohlc_by_day)
    for d, packed in recent_ohlc_by_day.items():
        cache_store.save_daily_day(d, packed)

    missing: list[str] = []
    for d in nhnl_days:
        if d in ohlc_by_day:
            continue
        cached = cache_store.load_daily_day(d)
        if cached:
            ohlc_by_day[d] = cached
        else:
            missing.append(d)

    if missing:
        print(f"NHNL 历史日线冷启补拉：缺失 {len(missing)}/{len(nhnl_days)} 个交易日…", flush=True)
        fields = "ts_code,trade_date,open,high,low,close,pre_close,pct_chg,amount,vol"

        def _fetch_hist_day(day: str) -> tuple[str, dict[str, list[float]]]:
            rows = query(token, "daily", fields, trade_date=day)
            require_day(rows, "daily", day, "ts_code")
            packed = _pack_daily_ohlc(rows)
            cache_store.save_daily_day(day, packed)
            return day, packed

        with ThreadPoolExecutor(max_workers=4) as pool:
            done_n = 0
            for d, packed in pool.map(_fetch_hist_day, missing):
                ohlc_by_day[d] = packed
                done_n += 1
                if done_n % 50 == 0 or done_n == len(missing):
                    print(f"  NHNL 历史日线进度：{done_n}/{len(missing)}", flush=True)
    else:
        print(f"NHNL 历史日线命中缓存：{len(nhnl_days)}/{len(nhnl_days)} 日", flush=True)

    cache_store.prune_daily_days(set(nhnl_days))
    return ohlc_by_day


def _collect_sw_valuation_history(
    token: str,
    sw_classify_rows: list[dict],
    nhnl_days: list[str],
    latest_day: str,
) -> dict[str, list[list]]:
    """Maintain rolling 10-year SW2021 L1/L2/L3 PE/PB history with daily 1-call updates."""
    fields = "ts_code,trade_date,pe,pb,close,pct_change,total_mv"
    today_rows = query(token, "sw_daily", fields, trade_date=latest_day)
    if not today_rows:
        raise ValueError(f"sw_daily 缺少 {latest_day} 数据")

    valid_sw_codes = {
        str(r["index_code"])
        for r in sw_classify_rows
        if str(r.get("level") or "") in {"L1", "L2", "L3"}
    }
    active_today_codes = sorted(
        str(r["ts_code"]) for r in today_rows if str(r.get("ts_code") or "") in valid_sw_codes
    )

    sw_cache = cache_store.load_sw_history()
    series_map: dict[str, list[list]] = sw_cache.get("series", {})
    max_cached_day = str(sw_cache.get("max_date") or "")
    start_10y = (datetime.strptime(latest_day, "%Y%m%d") - timedelta(days=3660)).strftime("%Y%m%d")

    missing_codes = [c for c in active_today_codes if len(series_map.get(c, [])) < 30]
    if missing_codes:
        print(f"申万行业 10 年估值冷启补拉：{len(missing_codes)} 个行业…", flush=True)

        def _fetch_sw_code(code: str) -> tuple[str, list[list]]:
            rows = query(token, "sw_daily", fields, ts_code=code, start_date=start_10y, end_date=latest_day)
            packed = [
                [
                    str(r["trade_date"]),
                    analytics.round_opt(analytics.opt_float(r.get("pe")), 2),
                    analytics.round_opt(analytics.opt_float(r.get("pb")), 2),
                    analytics.round_opt(analytics.opt_float(r.get("close")), 2),
                    analytics.round_opt(analytics.opt_float(r.get("pct_change")), 2),
                    analytics.round_opt(analytics.opt_float(r.get("total_mv")), 1),
                ]
                for r in rows
                if r.get("trade_date")
            ]
            packed.sort(key=lambda x: x[0])
            return code, packed

        with ThreadPoolExecutor(max_workers=4) as pool:
            done_n = 0
            for code, packed in pool.map(_fetch_sw_code, missing_codes):
                series_map[code] = packed
                done_n += 1
                if done_n % 60 == 0 or done_n == len(missing_codes):
                    print(f"  申万估值进度：{done_n}/{len(missing_codes)}", flush=True)

    # Incremental daily catch-up for any dates between max_cached_day and latest_day
    def _merge_sw_day_rows(day_rows: list[dict]) -> None:
        for r in day_rows:
            code = str(r.get("ts_code") or "")
            td = str(r.get("trade_date") or "")
            if code not in valid_sw_codes or not td:
                continue
            entry = [
                td,
                analytics.round_opt(analytics.opt_float(r.get("pe")), 2),
                analytics.round_opt(analytics.opt_float(r.get("pb")), 2),
                analytics.round_opt(analytics.opt_float(r.get("close")), 2),
                analytics.round_opt(analytics.opt_float(r.get("pct_change")), 2),
                analytics.round_opt(analytics.opt_float(r.get("total_mv")), 1),
            ]
            arr = series_map.setdefault(code, [])
            if arr and arr[-1][0] == td:
                arr[-1] = entry
            elif not arr or td > arr[-1][0]:
                arr.append(entry)
            else:
                # Replace or insert in chronological order
                by_d = {row[0]: row for row in arr}
                by_d[td] = entry
                series_map[code] = [by_d[k] for k in sorted(by_d)]

    if max_cached_day and max_cached_day < latest_day and not missing_codes:
        catchup_days = [d for d in nhnl_days if max_cached_day < d < latest_day]
        for d in catchup_days:
            d_rows = query(token, "sw_daily", fields, trade_date=d)
            _merge_sw_day_rows(d_rows)
    _merge_sw_day_rows(today_rows)

    # Trim older than 10y + 30d to keep cache compact
    for code in list(series_map.keys()):
        if code not in valid_sw_codes:
            del series_map[code]
            continue
        series_map[code] = [row for row in series_map[code] if row[0] >= start_10y]

    cache_store.save_sw_history({"max_date": latest_day, "series": series_map})
    print(f"申万行业 PE/PB 历史已同步：{len(active_today_codes)} 个行业（最新日 {latest_day}）", flush=True)
    return series_map


def load_up_limits(token, day, read=query):
    rows = read(token, "stk_limit", "ts_code,trade_date,up_limit", trade_date=day)
    require_day(rows, "stk_limit", day, "ts_code")
    return {r["ts_code"]: analytics.opt_float(r["up_limit"]) for r in rows}


def load_leader_inputs(token, day, index_rows, read=query, *, upper_limits=None, all_board_members=None):
    """Combine dated DC membership pages, then refill missing or truncated concepts by code."""
    boards = {r["ts_code"]: r for r in index_rows
              if r["idx_type"] == "概念板块" and daily_leaders.is_topic(r["name"])}
    if not boards:
        raise ValueError(f"dc_index {day} 无概念")
    all_boards_meta = {
        r["ts_code"]: r for r in index_rows
        if r.get("idx_type") == "行业板块"
        or (r.get("idx_type") == "概念板块" and daily_leaders.is_topic(str(r.get("name") or "")))
    } if all_board_members is not None else {}
    all_seen: dict[str, dict[str, str]] = {k: {} for k in all_boards_meta}
    limits = load_up_limits(token, day, read) if upper_limits is None else upper_limits
    concepts = {k: {"name": r["name"], "members": {}} for k, r in boards.items()}

    def fetch(**params):
        rows = read(token, "dc_member", "trade_date,ts_code,con_code,name", trade_date=day, limit=8000, **params)
        if any(r["trade_date"] != day or not r["con_code"] for r in rows):
            raise ValueError(f"dc_member {day} 日期或代码异常")
        return rows

    # Tushare allows offsets through 100000. The last overlapping page is deduplicated by code.
    last = None
    for offset in [*range(0, 100000, 8000), 100000]:
        page = fetch(offset=offset)
        if not page and not offset:
            raise ValueError(f"dc_member {day} 无成分")
        for r in page:
            tc = r["ts_code"]
            if tc in concepts:
                concepts[tc]["members"][r["con_code"]] = r["name"]
            if tc in all_seen:
                all_seen[tc][r["con_code"]] = r["name"]
        if len(page) < 8000:
            last = None
            break
        last = page[-1]["ts_code"]

    def incomplete(code):
        board = boards[code]
        minimum = (board["up_num"] or 0) + (board["down_num"] or 0)
        return len(concepts[code]["members"]) < max(1, minimum)

    def refill(code):
        rows = fetch(ts_code=code)
        concepts[code]["members"] = {r["con_code"]: r["name"] for r in rows if r["ts_code"] == code}
        if code in all_seen:
            all_seen[code] = dict(concepts[code]["members"])
        if incomplete(code):
            raise ValueError(f"dc_member {day} {code} 成分不足")

    missing = [code for code in boards if code == last or incomplete(code)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(refill, missing))

    if all_board_members is not None:
        # Zero extra API calls here: harvest every 行业/概念 board already captured in the sweep & concept refills.
        # Any unmapped active radar 行业 boards are selectively filled & cached in step 14.
        for code, mmap in all_seen.items():
            if mmap:
                all_board_members[code] = sorted(mmap.keys())
    return concepts, limits


def closing_limits(token, nhnl_days, days, ohlc, *, lower_history=None):
    """Warm up until the longest streak at the start of the display window is resolved."""
    def get(day):
        rows = query(token, "stk_limit", "ts_code,trade_date,up_limit,down_limit", trade_date=day)
        require_day(rows, "stk_limit", day, "ts_code")
        upper = {r["ts_code"]: analytics.opt_float(r["up_limit"]) for r in rows}
        lower = {r["ts_code"]: analytics.opt_float(r["down_limit"]) for r in rows}
        if ohlc[day].keys() - upper.keys():
            raise ValueError(f"{day} 涨跌停价未覆盖当日行情，无法核实连板")
        return upper, lower

    with ThreadPoolExecutor(max_workers=3) as pool:
        bounds = dict(zip(days, pool.map(get, days)))
    start = nhnl_days.index(days[0])
    possible = set(ohlc[days[0]])
    while start:
        day = nhnl_days[start]
        possible = {c for c in possible if c in ohlc[day] and ohlc[day][c][3] == bounds[day][0].get(c)}
        if not possible:
            break
        start -= 1
        day = nhnl_days[start]
        bounds[day] = get(day)
    upper = {d: b[0] for d, b in bounds.items()}
    runs = analytics.closing_boards(nhnl_days[start:], ohlc, upper)
    if lower_history is not None:
        lower_history.update({d: b[1] for d,b in bounds.items()})
    return upper, bounds[days[-1]][1], runs


def collect(token: str, nhnl_days: list[str], leader_history=None, brief_history=None, study=None) -> dict:
    ext_days = nhnl_days[-INDEX_LOOKBACK:]
    days = nhnl_days[-WINDOW:]
    limit_days = nhnl_days[-(WINDOW + 1):]
    latest_day = days[-1]

    # 1. Eastmoney board classification + latest snapshot metadata
    dc_index_fields = "ts_code,trade_date,name,idx_type,leading,leading_code,leading_pct,pct_change,turnover_rate,up_num,down_num,total_mv"
    index_rows = query(token, "dc_index", dc_index_fields, trade_date=latest_day)
    require_day(index_rows, "dc_index", latest_day, "ts_code")
    index_meta = {row["ts_code"]: row for row in index_rows}
    board_names = {
        kind: {row["ts_code"]: row["name"] for row in index_rows if row["idx_type"] == f"{kind}板块"}
        for kind in BOARD_KINDS
    }

    # 2. Broad-market benchmark indices (45 trading days)
    index_series: dict[str, list[dict]] = {}
    for code, _name in analytics.INDEX_BENCHMARKS:
        index_series[code] = query(
            token, "index_daily", "ts_code,trade_date,close,pct_chg,vol,amount",
            ts_code=code, start_date=ext_days[0], end_date=latest_day,
        )
    print(f"宽基指数已拉取：{', '.join(f'{n}({len(index_series[c])}日)' for c, n in analytics.INDEX_BENCHMARKS)}", flush=True)

    # 3. THS limit-up / down / zhaban / sprint pools (21 trading days)
    limit_fields = "trade_date,ts_code,name,pct_chg,open_num,lu_desc,limit_type,tag,status,limit_amount,turnover_rate,first_lu_time"
    limit_pools = {
        lt: query_range_chunked(token, "limit_list_ths", limit_fields, limit_days, row_limit=3800, limit_type=lt)
        for lt in LIMIT_TYPES
    }
    analytics.validate_limit_pools(days, limit_pools)
    print(f"涨跌停池已拉取：{', '.join(f'{lt}{len(limit_pools[lt])}条' for lt in LIMIT_TYPES)}", flush=True)

    # 4. Eastmoney market & sector moneyflow
    mkt_mf_rows = query(
        token, "moneyflow_mkt_dc", "trade_date,net_amount,net_amount_rate,buy_elg_amount,buy_lg_amount",
        start_date=days[0], end_date=latest_day,
    )
    mkt_moneyflow: dict[str, dict] = {}
    for row in mkt_mf_rows:
        td = str(row["trade_date"])
        net_amt = analytics.opt_float(row.get("net_amount"))
        elg_amt = analytics.opt_float(row.get("buy_elg_amount"))
        lg_amt = analytics.opt_float(row.get("buy_lg_amount"))
        mkt_moneyflow[td] = {
            "net_amount_yi": round(net_amt / 1e8, 2) if net_amt is not None else None,
            "net_amount_rate": analytics.round_opt(analytics.opt_float(row.get("net_amount_rate")), 2),
            "elg_amount_yi": round(elg_amt / 1e8, 2) if elg_amt is not None else None,
            "lg_amount_yi": round(lg_amt / 1e8, 2) if lg_amt is not None else None,
        }
    if len(mkt_moneyflow) < int(WINDOW * 0.8) or latest_day not in mkt_moneyflow:
        raise ValueError(f"moneyflow_mkt_dc 覆盖不足（仅 {len(mkt_moneyflow)}/{WINDOW} 日，最新日={latest_day in mkt_moneyflow}）")

    ind_mf_latest: dict[str, dict[str, dict]] = {}
    ind_mf_5d: dict[str, dict[str, float]] = {}
    days5 = days[-5:]
    for kind in BOARD_KINDS:
        rows = query_range_chunked(
            token, "moneyflow_ind_dc", "trade_date,ts_code,net_amount,net_amount_rate",
            days5, row_limit=4800, content_type=kind,
        )
        latest_map: dict[str, dict] = {}
        sum5_map: dict[str, float] = {}
        seen_dc: set[tuple[str, str]] = set()
        for row in rows:
            td, code = str(row["trade_date"]), str(row["ts_code"])
            if (td, code) in seen_dc:
                continue
            seen_dc.add((td, code))
            net_amt = analytics.opt_float(row.get("net_amount"))
            if net_amt is None:
                continue
            net_yi = net_amt / 1e8
            sum5_map[code] = sum5_map.get(code, 0.0) + net_yi
            if td == latest_day:
                latest_map[code] = {
                    "net_amount_yi": round(net_yi, 2),
                    "net_amount_rate": analytics.round_opt(analytics.opt_float(row.get("net_amount_rate")), 2),
                }
        if not latest_map:
            raise ValueError(f"moneyflow_ind_dc({kind}) 缺少 {latest_day} 数据")
        ind_mf_latest[kind] = latest_map
        ind_mf_5d[kind] = {k: round(v, 2) for k, v in sum5_map.items()}
    print(f"资金流已拉取：大盘 {len(mkt_moneyflow)} 日 · 行业 {len(ind_mf_latest['行业'])} · 概念 {len(ind_mf_latest['概念'])}", flush=True)

    # 5. Daily A-share market + DC board daily + DC concept themes (20 trading days; reuse cache for completed prior days!)
    dc_daily_fields = "ts_code,trade_date,close,vol,amount,pct_change,turnover_rate"
    dc_concept_fields = "theme_code,trade_date,name,pct_change,hot,sort,strength,z_t_num,main_change,lead_stock,lead_stock_pct_change"

    def _fetch_one_day(day: str):
        is_latest = (day == latest_day)
        hit_parts = 0

        # 5a. A-share daily OHLCV (reuse .cache/daily if completed prior day has full 8-float [o,h,l,c,pc,pct,amt,vol])
        cached_ohlc = None if is_latest else cache_store.load_daily_day(day)
        if cached_ohlc and len(cached_ohlc) >= 3000 and all(len(v) >= 8 for v in cached_ohlc.values()):
            packed_ohlc = cached_ohlc
            m_sum = _market_summary_from_packed(day, packed_ohlc)
            stock_map = {
                code: {"pct_chg": float(v[5]), "amount": float(v[6]), "close": float(v[3]), "vol": float(v[7])}
                for code, v in packed_ohlc.items()
            }
            stock_n = len(packed_ohlc)
            hit_parts += 1
        else:
            stocks = query(token, "daily", "ts_code,trade_date,open,high,low,close,pre_close,pct_chg,amount,vol", trade_date=day)
            require_day(stocks, "daily", day, "ts_code")
            if len(stocks) >= 6000:
                raise ValueError(f"daily {day} 可能已达到单次返回上限，无法确认全市场覆盖")
            stock_map = {
                r["ts_code"]: {"pct_chg": float(r["pct_chg"]), "amount": float(r["amount"]),
                               "close": float(r["close"]), "vol": float(r["vol"])}
                for r in stocks
            }
            packed_ohlc = _pack_daily_ohlc(stocks)
            m_sum = market_summary(day, stocks)
            stock_n = len(stocks)
            cache_store.save_daily_day(day, packed_ohlc)

        # 5b. Eastmoney dc_daily (reuse .cache/dc_daily if completed prior day has full 5-float [c,pct,amt,tr,vol])
        cached_dc = None if is_latest else cache_store.load_dc_daily_day(day)
        if cached_dc and len(cached_dc) >= 500 and all(len(v) >= 5 for v in cached_dc.values()):
            packed_dc = cached_dc
            boards_day = {kind: _board_daily_from_packed(packed_dc, names) for kind, names in board_names.items()}
            hit_parts += 1
        else:
            quotes = query(token, "dc_daily", dc_daily_fields, trade_date=day)
            require_day(quotes, "dc_daily", day, "ts_code")
            if len(quotes) >= 1950:
                raise ValueError(f"dc_daily {day} 接近单次 2000 条上限，请拆分类别查询")
            boards_day = {kind: board_daily_day(quotes, names) for kind, names in board_names.items()}
            packed_dc = _pack_dc_daily(quotes)
            cache_store.save_dc_daily_day(day, packed_dc)

        # 5c. Eastmoney dc_concept themes (reuse .cache/dc_concept for completed prior days)
        cached_thm = None if is_latest else cache_store.load_dc_concept_day(day)
        if cached_thm and len(cached_thm) >= 200:
            t_day = cached_thm
            hit_parts += 1
        else:
            themes = query(token, "dc_concept", dc_concept_fields, trade_date=day)
            require_day(themes, "dc_concept", day, "theme_code")
            t_day = theme_day(themes)
            cache_store.save_dc_concept_day(day, t_day)

        return day, m_sum, stock_map, packed_ohlc, boards_day, packed_dc, t_day, stock_n, (hit_parts == 3)

    market_by_day: dict[str, dict] = {}
    daily_stock_history: dict[str, dict[str, dict]] = {}
    recent_ohlc_by_day: dict[str, dict[str, list[float]]] = {}
    boards_by_day: dict[str, dict[str, dict[str, dict]]] = {}
    recent_dc_by_day: dict[str, dict[str, list[float]]] = {}
    themes_by_day: dict[str, dict[str, dict]] = {}
    cached_full_days = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for day, m_sum, s_map, packed_ohlc, b_day, p_dc, t_day, stock_n, full_cached in pool.map(_fetch_one_day, days):
            market_by_day[day] = m_sum
            daily_stock_history[day] = s_map
            recent_ohlc_by_day[day] = packed_ohlc
            boards_by_day[day] = b_day
            recent_dc_by_day[day] = p_dc
            themes_by_day[day] = t_day
            if full_cached:
                cached_full_days += 1
            else:
                print(
                    f"{day} 实时拉取：市场 {stock_n} 只 · 行业 {len(b_day['行业'])} · "
                    f"概念 {len(b_day['概念'])} · 题材 {len(t_day)}",
                    flush=True,
                )
    if cached_full_days:
        print(f"近 {len(days)} 日行情/板块/题材已就绪：历史缓存秒读 {cached_full_days}/{len(days)} 日，仅实时拉取 {len(days) - cached_full_days} 日", flush=True)
    cache_store.prune_dc_concept_days(set(days))

    stock_counts = [s["up"] + s["down"] + s["flat"] for s in market_by_day.values()]
    if min(stock_counts) < median(stock_counts) * 0.8:
        raise ValueError("近 20 个交易日的个股行情覆盖不足")

    # Pre-compute theme analysis so we know the top 15 active themes for dc_concept_cons
    theme_daily = [themes_by_day[day] for day in days]
    theme_cov = median(map(len, theme_daily))
    if not theme_cov or any(len(rows) < theme_cov * 0.8 for rows in theme_daily):
        raise ValueError(f"题材板块的近 {len(days)} 个交易日数据覆盖不足")
    common_themes = set(theme_daily[0]).intersection(*theme_daily[1:])
    if len(common_themes) < theme_cov * 0.8:
        raise ValueError(f"题材近 {len(days)} 日可比板块覆盖不足，完整序列仅 {len(common_themes)} 个")
    theme_series = {code: [on_day[code] for on_day in theme_daily] for code in common_themes}
    theme_analysis = analytics.build_theme_analysis(days, theme_series)

    # 6. Stock metadata, daily_basic, individual moneyflow (DC & THS), LHB & hot money (3 days)
    sb_rows = query(token, "stock_basic", "ts_code,name,industry,market", list_status="L")
    stock_basic_map = {r["ts_code"]: r for r in sb_rows}

    db_rows = query(token, "daily_basic", "ts_code,trade_date,turnover_rate,turnover_rate_f,volume_ratio,circ_mv,total_mv", trade_date=latest_day)
    require_day(db_rows, "daily_basic", latest_day, "ts_code")
    daily_basic_latest = {
        r["ts_code"]: {
            "turnover_rate": analytics.opt_float(r.get("turnover_rate")),
            "turnover_rate_f": analytics.opt_float(r.get("turnover_rate_f")),
            "volume_ratio": analytics.opt_float(r.get("volume_ratio")),
            "circ_mv": analytics.opt_float(r.get("circ_mv")),
            "total_mv": analytics.opt_float(r.get("total_mv")),
        }
        for r in db_rows
    }

    mf_dc_rows = query(
        token, "moneyflow_dc", "trade_date,ts_code,name,pct_change,net_amount,net_amount_rate,buy_elg_amount,buy_lg_amount",
        trade_date=latest_day,
    )
    moneyflow_dc_latest = {
        r["ts_code"]: {
            "name": str(r.get("name") or "").strip(),
            "net_amount": analytics.opt_float(r.get("net_amount")),
            "net_amount_rate": analytics.opt_float(r.get("net_amount_rate")),
            "buy_elg_amount": analytics.opt_float(r.get("buy_elg_amount")),
            "buy_lg_amount": analytics.opt_float(r.get("buy_lg_amount")),
        }
        for r in mf_dc_rows
        if str(r.get("trade_date") or "") == latest_day
    }
    if len(moneyflow_dc_latest) < 3000:
        raise ValueError(f"moneyflow_dc {latest_day} 覆盖不足（仅 {len(moneyflow_dc_latest)} 只）")

    mf_ths_rows = query(
        token, "moneyflow_ths", "trade_date,ts_code,name,pct_change,net_amount,net_d5_amount,buy_lg_amount",
        trade_date=latest_day,
    )
    moneyflow_ths_latest = {
        r["ts_code"]: {
            "name": str(r.get("name") or "").strip(),
            "net_amount": analytics.opt_float(r.get("net_amount")),
            "net_d5_amount": analytics.opt_float(r.get("net_d5_amount")),
            "buy_lg_amount": analytics.opt_float(r.get("buy_lg_amount")),
        }
        for r in mf_ths_rows
        if str(r.get("trade_date") or "") == latest_day
    }

    top_inst_fields = "trade_date,ts_code,exalter,side,buy,sell,net_buy,reason"
    top_inst_latest = query(token, "top_inst", top_inst_fields, trade_date=days[-1])
    top_inst_prev2d = (
        query(token, "top_inst", top_inst_fields, trade_date=days[-2])
        + query(token, "top_inst", top_inst_fields, trade_date=days[-3])
    )
    hm_detail_latest = query(
        token, "hm_detail", "trade_date,ts_code,ts_name,buy_amount,sell_amount,net_amount,hm_name,hm_orgs",
        trade_date=latest_day,
    )
    hm_list_rows = query(token, "hm_list", "name,desc,orgs")
    print(
        f"个股候选底座已拉取：DC资金 {len(moneyflow_dc_latest)} · THS资金 {len(moneyflow_ths_latest)} · "
        f"当日龙虎 {len(top_inst_latest)} · 游资 {len(hm_detail_latest)}",
        flush=True,
    )

    # 7. Constituents for top 15 active DC themes (tolerates individual themes missing snapshots)
    top_theme_codes = [
        t["theme_code"]
        for t in theme_analysis["items"]
        if t["watch_level"] in {"延续池", "强势池"}
    ][:15]

    def _fetch_theme_cons(tcode: str) -> tuple[str, list[dict]]:
        rows = query(token, "dc_concept_cons", "ts_code,trade_date,name,theme_code,hot_num", trade_date=latest_day, theme_code=tcode)
        return tcode, rows

    with ThreadPoolExecutor(max_workers=3) as pool:
        theme_cons_map = dict(pool.map(_fetch_theme_cons, top_theme_codes))
    print(f"重点题材成分已拉取：{sum(1 for v in theme_cons_map.values() if v)}/{len(top_theme_codes)} 个", flush=True)

    # 8. Core ETF daily (32 ETFs × 45 days), fund_share (T, T-1, T-5) & Top-10 fund_portfolio
    def _fetch_one_etf(etf_tuple: tuple) -> tuple[str, list[dict]]:
        code = etf_tuple[0]
        rows = query(
            token, "fund_daily", "ts_code,trade_date,open,high,low,close,pre_close,pct_chg,vol,amount",
            ts_code=code, start_date=ext_days[0], end_date=latest_day,
        )
        return code, rows

    with ThreadPoolExecutor(max_workers=3) as pool:
        etf_series = dict(pool.map(_fetch_one_etf, analytics.CORE_ETFS))

    # Fund share changes (check T, T-1, T-5; if T not yet published by exchange, also include T-2/T-6)
    share_check_days = days[-7:]
    share_by_day: dict[str, dict[str, float]] = {}
    for sd in share_check_days:
        day_shares: dict[str, float] = {}
        for market in ("SH", "SZ"):
            rows = query(token, "fund_share", "ts_code,trade_date,fd_share", trade_date=sd, market=market)
            for r in rows:
                val = analytics.opt_float(r.get("fd_share"))
                if val and val > 0:
                    day_shares[str(r["ts_code"])] = val
        if day_shares:
            share_by_day[sd] = day_shares
    etf_shares, etf_share_date = _compute_etf_share_changes(share_by_day, share_check_days)

    # Top-10 public holdings for the A-share equity ETFs
    equity_etf_codes = [c for c, _n, _st, _d, etype, _r in analytics.CORE_ETFS if etype == "A股股票ETF"]

    def _fetch_etf_portfolio(code: str) -> tuple[str, list[dict]]:
        rows = query(token, "fund_portfolio", "ts_code,end_date,symbol,stk_mkv_ratio", ts_code=code)
        if not rows:
            return code, []
        latest_end = max(str(r.get("end_date") or "") for r in rows)
        latest_rows = [r for r in rows if str(r.get("end_date") or "") == latest_end]
        latest_rows.sort(key=lambda r: -(analytics.opt_float(r.get("stk_mkv_ratio")) or 0.0))
        return code, latest_rows[:10]

    with ThreadPoolExecutor(max_workers=3) as pool:
        etf_holdings = dict(pool.map(_fetch_etf_portfolio, equity_etf_codes))
    print(
        f"核心 ETF 已拉取：{sum(1 for v in etf_series.values() if v)}/{len(analytics.CORE_ETFS)} 只 · "
        f"份额日期 {etf_share_date or '无'} · 重仓持仓 {sum(1 for v in etf_holdings.values() if v)}/{len(equity_etf_codes)} 只",
        flush=True,
    )

    # 9. Shared 270-day A-share OHLCV cache -> NHNL (20 / 65 / 250d)
    daily_ohlc_270 = _collect_daily_270(token, nhnl_days, recent_ohlc_by_day)
    nhnl_data = analytics_extra.build_nhnl_analysis(
        display_days=days,
        all_days=nhnl_days,
        daily_ohlc_by_day=daily_ohlc_270,
        stock_basic_map=stock_basic_map,
    )
    nh_lat = nhnl_data["latest"]
    print(
        f"NHNL 已计算：250日新高 {nh_lat.get('nh_250')} / 新低 {nh_lat.get('nl_250')} / 净值 {nh_lat.get('nhnl_250')} ({nh_lat.get('state_label')})",
        flush=True,
    )

    # 10. Margin balance & stock-level net-outflow risk (margin + 20d cached margin_detail + HS300)
    margin_start = (datetime.strptime(latest_day, "%Y%m%d") - timedelta(days=420)).strftime("%Y%m%d")
    margin_rows = query(
        token, "margin", "trade_date,exchange_id,rzye,rzmre,rzche,rqye,rqmcl,rzrqye",
        start_date=margin_start, end_date=latest_day,
    )
    hs300_start = (datetime.strptime(latest_day, "%Y%m%d") - timedelta(days=200)).strftime("%Y%m%d")
    hs300_series = query(
        token, "index_daily", "ts_code,trade_date,close,pct_chg,amount",
        ts_code="000300.SH", start_date=hs300_start, end_date=latest_day,
    )
    margin_coverage = analytics_extra.assess_margin_coverage(margin_rows)
    margin_dates_avail = margin_coverage["complete_dates"]
    margin_days_20 = margin_dates_avail[-20:]
    margin_detail_by_day: dict[str, dict[str, list[float | None]]] = {}
    md_missing: list[str] = []
    for d in margin_days_20:
        cached_md = cache_store.load_margin_detail_day(d)
        if cached_md:
            margin_detail_by_day[d] = cached_md
        else:
            md_missing.append(d)
    if md_missing:
        md_fields = "trade_date,ts_code,rzye,rzmre,rzche,rqye,rqyl,rqchl,rqmcl,rzrqye"

        def _fetch_md_day(day: str) -> tuple[str, dict[str, list[float | None]]]:
            rows = query(token, "margin_detail", md_fields, trade_date=day)
            packed = _pack_margin_detail(rows)
            if packed:
                cache_store.save_margin_detail_day(day, packed)
            return day, packed

        with ThreadPoolExecutor(max_workers=3) as pool:
            for d, packed in pool.map(_fetch_md_day, md_missing):
                if packed:
                    margin_detail_by_day[d] = packed
    cache_store.prune_margin_detail_days(set(margin_days_20))
    margin_data = analytics_extra.build_margin_analysis(
        margin_rows=margin_rows,
        margin_detail_by_day=margin_detail_by_day,
        margin_days_20=margin_days_20,
        daily_ohlc_by_day=daily_ohlc_270,
        daily_basic_latest=daily_basic_latest,
        stock_basic_map=stock_basic_map,
        hs300_series=hs300_series,
    )
    ms = margin_data.get("summary") or {}
    print(
        f"两融趋势已计算（两融日 {ms.get('margin_date')}）：余额 {ms.get('rzye_yi')} 亿 · "
        f"风险分 {ms.get('market_risk_score')} ({ms.get('market_risk_level')})",
        flush=True,
    )

    # 11. Shenwan SW2021 L1 / L2 / L3 10-year PE/PB valuation percentiles
    sw_classify_rows = query(token, "index_classify", "index_code,industry_name,parent_code,level,industry_code,src", src="SW2021")
    sw_series_map = _collect_sw_valuation_history(token, sw_classify_rows, nhnl_days, latest_day)
    valuation_data = analytics_extra.build_sw_valuation(sw_classify_rows, sw_series_map, latest_day)
    vs = valuation_data["summary"]
    print(
        f"申万 PE/PB 估值已计算：L1 {vs['counts']['L1']} · L2 {vs['counts']['L2']} · L3 {vs['counts']['L3']} "
        f"（双低机会 L1:{vs['double_low']['L1']} / L2:{vs['double_low']['L2']} / L3:{vs['double_low']['L3']}）",
        flush=True,
    )

    # 12. Net-income gap pipeline (VIP financials + forecasts + express + cash-rich screen)
    periods_info = analytics_extra.infer_active_periods(latest_day)
    fresh_quarters = set(periods_info["formal_periods"][-2:]) | set(periods_info["upcoming"])

    def _fetch_vip_cached(dataset: str, endpoint: str, fields: str, period: str, always_fresh: bool = False) -> list[dict]:
        if not always_fresh:
            cached = cache_store.load_vip_quarter(dataset, period)
            if cached is not None:
                return cached
        rows = query_all_pages(token, endpoint, fields, period=period)
        if not always_fresh and rows:
            cache_store.save_vip_quarter(dataset, period, rows)
        return rows

    fi_fields = "ts_code,ann_date,end_date,profit_dedt,ebit,fcff,netprofit_yoy,dt_netprofit_yoy,ocf_yoy,roe"
    fc_fields = "ts_code,ann_date,end_date,type,p_change_min,p_change_max,net_profit_min,net_profit_max,summary"
    ex_fields = "ts_code,ann_date,end_date,revenue,n_income,yoy_sales,yoy_net_profit,diluted_roe"
    bs_fields = "ts_code,ann_date,end_date,money_cap,trad_asset,total_ncl"
    cf_fields = "ts_code,ann_date,end_date,n_cashflow_act,c_pay_acq_const_fiolta"

    vip_tasks: list[tuple[str, str, str, str, bool]] = []
    for p in periods_info["formal_periods"]:
        vip_tasks.append(("fina", "fina_indicator_vip", fi_fields, p, p in fresh_quarters))
    for p in periods_info["forecast_periods"]:
        vip_tasks.append(("forecast", "forecast_vip", fc_fields, p, p in fresh_quarters))
        vip_tasks.append(("express", "express_vip", ex_fields, p, p in fresh_quarters))
    for p in periods_info["cash_periods"]:
        vip_tasks.append(("balance", "balancesheet_vip", bs_fields, p, p in fresh_quarters))
        vip_tasks.append(("cashflow", "cashflow_vip", cf_fields, p, p in fresh_quarters))

    fina_by_p: dict[str, list[dict]] = {}
    fc_by_p: dict[str, list[dict]] = {}
    ex_by_p: dict[str, list[dict]] = {}
    bs_by_p: dict[str, list[dict]] = {}
    cf_by_p: dict[str, list[dict]] = {}
    buckets = {"fina": fina_by_p, "forecast": fc_by_p, "express": ex_by_p, "balance": bs_by_p, "cashflow": cf_by_p}

    def _run_vip(item: tuple[str, str, str, str, bool]) -> tuple[str, str, list[dict]]:
        kind, ep, fl, p, af = item
        return kind, p, _fetch_vip_cached(kind, ep, fl, p, always_fresh=af)

    with ThreadPoolExecutor(max_workers=3) as pool:
        for kind, p, rows in pool.map(_run_vip, vip_tasks):
            buckets[kind][p] = rows

    earnings_data = analytics_extra.build_earnings_gap_analysis(
        latest_day=latest_day,
        periods_info=periods_info,
        fina_rows_by_period=fina_by_p,
        forecast_rows_by_period=fc_by_p,
        express_rows_by_period=ex_by_p,
        balance_rows_by_period=bs_by_p,
        cashflow_rows_by_period=cf_by_p,
        all_days=nhnl_days,
        daily_ohlc_by_day=daily_ohlc_270,
        daily_basic_latest=daily_basic_latest,
        stock_basic_map=stock_basic_map,
        bench_series=hs300_series,
    )
    es = earnings_data["summary"]
    print(
        f"净利润断层已计算（最新正式期 {es['latest_formal']}）：策略事件 {es['strategy_total']} 条 · "
        f"重点候选 {es['focus_count']} · 预告≥50% {es['forecast_count']} · 现金流富裕 {es['cash_rich_total']} 家",
        flush=True,
    )

    floors = {}
    upper_limits, lower_limits, runs = closing_limits(token, nhnl_days, limit_days, daily_ohlc_270,
                                                      lower_history=floors)
    limit_pools = analytics.verified_pools(limit_days, limit_pools, runs, stock_basic_map, daily_ohlc_270)
    snapshot = build_snapshot(
        days=days,
        market_by_day=market_by_day,
        boards_by_day=boards_by_day,
        themes_by_day=themes_by_day,
        index_meta=index_meta,
        index_series=index_series,
        limit_pools=limit_pools,
        limit_days=limit_days,
        mkt_moneyflow=mkt_moneyflow,
        ind_moneyflow_latest=ind_mf_latest,
        ind_moneyflow_5d=ind_mf_5d,
        etf_series=etf_series,
        daily_stock_history=daily_stock_history,
        stock_basic_map=stock_basic_map,
        daily_basic_latest=daily_basic_latest,
        moneyflow_dc_latest=moneyflow_dc_latest,
        moneyflow_ths_latest=moneyflow_ths_latest,
        top_inst_latest=top_inst_latest,
        top_inst_prev2d=top_inst_prev2d,
        hm_detail_latest=hm_detail_latest,
        hm_list_rows=hm_list_rows,
        theme_cons_map=theme_cons_map,
        etf_shares=etf_shares,
        etf_share_date=etf_share_date,
        etf_holdings=etf_holdings,
        theme_analysis_precomputed=theme_analysis,
        nhnl_data=nhnl_data,
        margin_data=margin_data,
        valuation_data=valuation_data,
        earnings_data=earnings_data,
    )

    # 13. Tech vs Non-Tech Style Radar + Index Resilience Pool (zero extra API calls!)
    zt_codes_latest = {
        str(r.get("ts_code") or "").strip()
        for r in limit_pools.get("涨停池", [])
        if str(r.get("trade_date") or "").strip() == latest_day and not analytics.is_st_name(r.get("name"))
    }
    top_themes_meta = {t["theme_code"]: t for t in theme_analysis["items"]}
    style_radar = analytics_extra.build_style_radar(
        days=days,
        control=snapshot["control"],
        candidates_data=snapshot["candidates"],
        etf_data=snapshot["etf"],
        etf_series=etf_series,
        etf_holdings=etf_holdings,
        daily_ohlc_by_day=daily_ohlc_270,
        stock_basic_map=stock_basic_map,
        theme_cons_map=theme_cons_map,
        top_themes_meta=top_themes_meta,
        zt_codes_latest=zt_codes_latest,
    )
    resilience = analytics_extra.build_resilience_pool(
        days=days,
        index_series=index_series,
        daily_ohlc_by_day=daily_ohlc_270,
        stock_basic_map=stock_basic_map,
        daily_basic_latest=daily_basic_latest,
        moneyflow_dc_latest=moneyflow_dc_latest,
        moneyflow_ths_latest=moneyflow_ths_latest,
        theme_cons_map=theme_cons_map,
        top_themes_meta=top_themes_meta,
        limit_pools=limit_pools,
    )
    analytics.apply_style_gates(snapshot["control"], style_radar["gates"], snapshot["etf"]["items"], snapshot["candidates"]["items"])
    trend_breakout = analytics_extra.build_trend_breakout_radar(
        all_days=nhnl_days,
        daily_ohlc_by_day=daily_ohlc_270,
        stock_basic_map=stock_basic_map,
        daily_basic_latest=daily_basic_latest,
        moneyflow_dc_latest=moneyflow_dc_latest,
        moneyflow_ths_latest=moneyflow_ths_latest,
        hs300_series=hs300_series,
        control=snapshot["control"],
        style_gates=style_radar["gates"],
        valuation_data=valuation_data,
        earnings_data=earnings_data,
        margin_data=margin_data,
        theme_cons_map=theme_cons_map,
        top_themes_meta=top_themes_meta,
    )
    four_red = analytics_extra.build_four_red_scanner(
        all_days=nhnl_days,
        daily_ohlc_by_day=daily_ohlc_270,
        stock_basic_map=stock_basic_map,
        daily_basic_latest=daily_basic_latest,
        moneyflow_dc_latest=moneyflow_dc_latest,
        moneyflow_ths_latest=moneyflow_ths_latest,
        control=snapshot["control"],
        style_gates=style_radar["gates"],
        valuation_data=valuation_data,
        earnings_data=earnings_data,
        margin_data=margin_data,
        theme_cons_map=theme_cons_map,
        top_themes_meta=top_themes_meta,
    )
    four_red_map = {r["ts_code"]: r["tier"] for r in four_red["items"]}
    for item in trend_breakout["items"]:
        if item["ts_code"] in four_red_map:
            item["four_red_tier"] = four_red_map[item["ts_code"]]
    snapshot["style_radar"] = style_radar
    snapshot["resilience"] = resilience
    snapshot["trend_breakout"] = trend_breakout
    snapshot["four_red"] = four_red
    rs = resilience["summary"]
    tb = trend_breakout["summary"]
    fr = four_red["summary"]
    print(
        f"风格雷达：{style_radar['judgement']}（样本 {style_radar['stock_universe_count']} 股 + 32 ETF）· "
        f"韧性股池：双命中 {rs['total']} 只（走弱 {rs['down_days']} 日 / 走强 {rs['up_days']} 日）· "
        f"趋势突破雷达：{tb['total']} 只（首次120日 {tb['signal_counts']['首次120日突破']} / 250日新高 {tb['signal_counts']['250日新高趋势']} / 回踩 {tb['signal_counts']['多头缩量回踩']}）· "
        f"四红首日：{fr['first_day_count']} 只（放量≥1.5x {fr['v15_count']} / P0通过 {fr['p0_pass_count']}）",
        flush=True,
    )
    volumes = {day: {code: q["vol"] for code, q in daily_stock_history[day].items()} for day in days[-6:]}
    snapshot["price_signals"] = price_signals.build(nhnl_days, daily_ohlc_270, volumes, upper_limits, stock_basic_map)
    ps = snapshot["price_signals"]
    print(f"个股形态扫描：未收盘涨停的持续上涨 {len(ps['steady']['items'])} 只 · "
          f"长期压力线收盘突破或盘中越线 {len(ps['resistance']['items'])} 只", flush=True)

    # Keep these descriptive associations out of candidate construction and style gates.
    concepts = {}
    latest_board_members: dict[str, list[str]] = {}
    def inputs(day):
        rows = index_rows if day == latest_day else query(token, "dc_index", dc_index_fields, trade_date=day)
        require_day(rows, "dc_index", day, "ts_code")
        result = load_leader_inputs(
            token, day, rows, upper_limits=upper_limits.get(day),
            all_board_members=(latest_board_members if day == latest_day else None),
        )
        if day == latest_day:
            concepts.update(result[0])
        return result

    try:
        snapshot["daily_leaders"] = daily_leaders.build(days, daily_stock_history, inputs, leader_history)
        print(f"当日主线已评分 {snapshot['daily_leaders']['ranked_count']} 个概念", flush=True)
    except ValueError as error:
        print(f"当日主线数据不足，保留其他看板模块：{error}", flush=True)

    # 14. Full-Market Eastmoney Dual-Regime Main-Theme Radar (65D cached dc_daily + latest dc_member + 270D OHLCV)
    prior_cached_m = cache_store.load_latest_dc_member()
    if prior_cached_m and prior_cached_m.get("members"):
        # Carry forward previously cached 行业/概念 memberships for boards beyond the 100k paginated sweep
        for bcode, mlist in prior_cached_m["members"].items():
            if bcode not in latest_board_members and mlist:
                latest_board_members[bcode] = mlist
    radar_days = nhnl_days[-DC_RADAR_LOOKBACK:]
    dc_daily_65 = _collect_dc_daily_65(token, radar_days, recent_dc_by_day)
    radar_payload = main_theme_radar.build_main_theme_radar(
        radar_days=radar_days,
        dc_daily_by_day=dc_daily_65,
        index_meta=index_meta,
        index_series=index_series,
        daily_ohlc_by_day=daily_ohlc_270,
        stock_basic_map=stock_basic_map,
        board_members_map=latest_board_members,
        moneyflow_latest=ind_mf_latest,
        moneyflow_5d_yi=ind_mf_5d,
        all_days_270=nhnl_days,
    )
    # Selectively fetch dc_member ONLY for active radar boards still lacking members (typically 0~30 boards on cold start, ~0/day warm)
    unmapped_active = [
        r["ts_code"] for r in radar_payload["items"]
        if r["member_count"] == 0 and (
            r["is_bear_resilience"] or r["is_wave2_golden"] or r["is_bull_sharpe"] or r["is_overheat"]
        )
    ]
    if unmapped_active:
        print(f"真主线双雷达按需补拉活跃板块成分：{len(unmapped_active)} 个…", flush=True)
        def _fetch_board_mem(bcode: str) -> tuple[str, list[str]]:
            try:
                rows = query(token, "dc_member", "trade_date,ts_code,con_code,name", trade_date=latest_day, ts_code=bcode, limit=2000)
                return bcode, sorted({str(r["con_code"]) for r in rows if r.get("con_code")})
            except ValueError:
                return bcode, []
        with ThreadPoolExecutor(max_workers=3) as pool:
            for bcode, mlist in pool.map(_fetch_board_mem, unmapped_active):
                if mlist:
                    latest_board_members[bcode] = mlist
        radar_payload = main_theme_radar.build_main_theme_radar(
            radar_days=radar_days,
            dc_daily_by_day=dc_daily_65,
            index_meta=index_meta,
            index_series=index_series,
            daily_ohlc_by_day=daily_ohlc_270,
            stock_basic_map=stock_basic_map,
            board_members_map=latest_board_members,
            moneyflow_latest=ind_mf_latest,
            moneyflow_5d_yi=ind_mf_5d,
            all_days_270=nhnl_days,
        )
    if latest_board_members:
        member_names = {
            c: str((stock_basic_map.get(c) or {}).get("name") or "").strip()
            for mlist in latest_board_members.values()
            for c in mlist
            if (stock_basic_map.get(c) or {}).get("name")
        }
        cache_store.save_dc_member_day(latest_day, latest_board_members, stock_names=member_names)
        cache_store.prune_dc_member_days({latest_day})
    snapshot["main_theme_radar"] = radar_payload
    mtr_s = snapshot["main_theme_radar"]["summary"]
    mtr_r = snapshot["main_theme_radar"]["regime"]
    print(
        f"真主线双雷达：{mtr_r['mode']} · 覆盖 {mtr_s['total']} 板块（行业 {mtr_s.get('industry_count', 0)} / 概念 {mtr_s.get('concept_count', 0)}，"
        f"历史 {mtr_s['history_days']} 日）· 跌日抗跌 {mtr_s.get('bear_resilience_count', 0)} · "
        f"二波黄金区 {mtr_s.get('wave2_golden_count', 0)} · 20D夏普强 {mtr_s.get('bull_sharpe_count', 0)} · 过热预警 {mtr_s.get('overheat_count', 0)}",
        flush=True,
    )
    snapshot["confluence"] = confluence.build_confluence(
        snapshot=snapshot,
        all_days=nhnl_days,
        daily_ohlc_by_day=daily_ohlc_270,
        dc_daily_by_day=dc_daily_65,
        board_members_map=latest_board_members,
        stock_basic_map=stock_basic_map,
        index_series={**index_series, "000300.SH": hs300_series},
    )
    cf_m = snapshot["confluence"]["market"]
    cf_sec = snapshot["confluence"]["sectors"]["summary"]
    cf_stk = snapshot["confluence"]["stocks"]["summary"]
    print(
        f"多方一致验证：{cf_m['label']}({cf_m['score']:+d}) · "
        f"行业 4柱满贯 {cf_sec['tier4_count']} / 3柱准一致 {cf_sec['tier3_count']} · "
        f"个股 5柱满贯 {cf_stk['tier5_count']} / 回踩共振 {cf_stk['pullback_count']} / 4柱强一致 {cf_stk['tier4_count']}（≥5亿）",
        flush=True,
    )
    brief_quotes = daily_stock_history.copy()
    def read_quotes(day):
        rows = query(token, "daily", "ts_code,trade_date,close,pct_chg,amount,vol", trade_date=day)
        require_day(rows, "daily", day, "ts_code")
        return {r["ts_code"]: r for r in rows}
    for day in nhnl_days[-22:-20]:
        brief_quotes[day] = read_quotes(day)
    def read_flows(day):
        rows = (mf_dc_rows if day == latest_day else
                query(token, "moneyflow_dc", "trade_date,ts_code,net_amount", trade_date=day))
        return {r["ts_code"]:r["net_amount"]/10000 for r in rows
                if r.get("net_amount") is not None and r.get("trade_date") == day}
    feeds = brief_feeds.fetch(query, token, nhnl_days, index_series)
    current = brief_quotes[latest_day]
    sina = brief_feeds.optional(brief_feeds.sina_daily, latest_day, current) or {}
    east = brief_feeds.optional(brief_feeds.east_pool, latest_day, current, runs[latest_day]) or {}
    snapshot["closing"] = closing.build(
        nhnl_days, daily_ohlc_270, brief_quotes, stock_basic_map, upper_limits, lower_limits,
        runs, limit_pools, moneyflow_dc_latest, concepts, ps, feeds, brief_history,
        sina=sina, east=east, lower_history=floors)
    if study:
        updated = brief_feeds.optional(
            closing.brief_stats.refresh, study, nhnl_days, daily_ohlc_270, brief_quotes, upper_limits,
            floors, stock_basic_map, {**index_series, "000300.SH": hs300_series},
            lambda d: concepts if d == latest_day else inputs(d)[0], read_quotes, read_flows)
        snapshot["closing"]["history"] = updated or study
        print("全市场历史检验截至", (updated or study)["asof"], flush=True)
    brief_feeds.pressure_volumes(query, token, snapshot["closing"])
    print(f"每日收盘速读已生成，共 {len(snapshot['closing']['tables'])} 组明细", flush=True)
    return snapshot


def load_tushare_token(root: Path | None = None) -> str:
    """Resolve TUSHARE_TOKEN from environment first, then project-root .env (gitignored)."""
    env_token = os.environ.get("TUSHARE_TOKEN", "").strip()
    if env_token:
        return env_token
    env_file = (root or Path(__file__).resolve().parents[1]) / ".env"
    if env_file.is_file():
        for raw_line in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() != "TUSHARE_TOKEN":
                continue
            cleaned = value.strip()
            if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
                cleaned = cleaned[1:-1].strip()
            if cleaned:
                return cleaned
    return ""


def main() -> None:
    parser = argparse.ArgumentParser(description="更新 A 股盘后看板、Excel 与候选跟踪")
    parser.add_argument("--as-of", type=date.fromisoformat, help="截止日（YYYY-MM-DD）")
    parser.add_argument("--force", action="store_true", help="重新核验并生成同日版本")
    parser.add_argument("--split-excel-dir", type=Path, help="额外导出分工作簿")
    args = parser.parse_args()
    token = load_tushare_token()
    if not token:
        raise ValueError("未找到 TUSHARE_TOKEN：请配置系统环境变量，或在项目根目录 .env 中写入 TUSHARE_TOKEN=你的token")
    now = datetime.now(SHANGHAI)
    cutoff = now.date() if now.hour >= 15 else now.date() - timedelta(days=1)
    end = min(args.as_of, cutoff) if args.as_of else cutoff
    calendar = query(token, "trade_cal", "cal_date,is_open", exchange="SSE",
                     start_date=(end - timedelta(days=440)).strftime("%Y%m%d"),
                     end_date=(end + timedelta(days=120)).strftime("%Y%m%d"))
    nhnl_days = recent_trade_days(calendar, end, count=NHNL_LOOKBACK)
    if nhnl_days[-1] == now.strftime("%Y%m%d") and now.strftime("%H:%M") < "18:30":
        for ep in ("daily", "daily_basic", "sw_daily", "moneyflow_mkt_dc", "moneyflow_dc", "limit_list_ths", "dc_index", "dc_daily", "dc_concept"):
            if not query(token, ep, "trade_date", trade_date=nhnl_days[-1]):
                print(f"当日 {ep} 尚未就绪，检查上一完整交易日", flush=True)
                nhnl_days = recent_trade_days(calendar, end - timedelta(days=1), count=NHNL_LOOKBACK)
                break
    latest = analytics.iso_date(nhnl_days[-1])
    trading_calendar = publication.calendar_window(calendar, end)
    existing = json.loads(OUTPUT.read_text(encoding="utf8")) if OUTPUT.is_file() else {}
    current = existing.get("trade_date", "")
    archive_dir = OUTPUT.parents[2] / "history"
    archive_name = "review_history.json.gz"
    if current > latest:
        print(f"保留较新交易日 {current}")
        return
    if (current == latest and existing.get("schema_version") == SCHEMA_VERSION and
            "trend_breakout" in existing and "four_red" in existing and "daily_leaders" in existing and
            "main_theme_radar" in existing and "confluence" in existing and "closing" in existing and
            "price_signals" in existing and not existing["price_signals"]["steady"]["missing_limit_days"] and
            (archive_dir / archive_name).is_file() and publication.complete(OUTPUT.parent, existing)):
        generated = datetime.fromisoformat(existing["generated_at"])
        late_cutoff = datetime.fromisoformat(latest + "T21:13:00+08:00")
        late_recheck = generated < late_cutoff <= now
        if not args.force and not late_recheck:
            if args.split_excel_dir:
                export_excel.export_four_workbooks(existing, args.split_excel_dir)
            print(f"已校验完整发布至 {current}")
            return
    snapshot = collect(token, nhnl_days, existing.get("daily_leaders", {}).get("history"),
                       existing.get("closing", {}).get("archive"), existing.get("closing", {}).get("history"))
    if current == latest and "daily_leaders" in existing and "daily_leaders" not in snapshot:
        raise ValueError("主线数据暂缺，保留同日完整快照")
    brief_feeds.keep_same_day(snapshot["closing"], existing.get("closing", {}))
    if current == latest and existing.get("closing", {}).get("stats", {}).get("sina") and not snapshot["closing"]["stats"]["sina"]:
        print("新浪资金暂缺，保留已核验的同日速读", flush=True)
        prior = existing["closing"]
        if snapshot["closing"].get("history"):
            prior["history"] = snapshot["closing"]["history"]
        for key in ("foreign", "east_news"):
            prior["feeds"][key] = snapshot["closing"]["feeds"][key]
        snapshot["closing"] = prior
    steady = snapshot["price_signals"]["steady"]
    previous_steady = existing.get("price_signals", {}).get("steady")
    if current == latest and previous_steady and not previous_steady["missing_limit_days"] and steady["missing_limit_days"]:
        snapshot["price_signals"]["steady"] = previous_steady
    snapshot["trading_calendar"] = trading_calendar
    quotes = {d: cache_store.load_daily_day(d) or {} for d in nhnl_days[-24:]}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    archive_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUTPUT.parent, prefix=".review-") as tmp:
        stage = Path(tmp)
        if (archive_dir / archive_name).is_file():
            shutil.copyfile(archive_dir / archive_name, stage / archive_name)
        snapshot["review_history"] = review_history.update_review_history(
            snapshot, nhnl_days, quotes, cache_dir=stage, previous_snapshot=existing)
        publication.publish(snapshot, OUTPUT.parent, staged_archive=stage / archive_name,
                            archive_destination=archive_dir / archive_name)
    if args.split_excel_dir:
        export_excel.export_four_workbooks(snapshot, args.split_excel_dir)
    print(f"发布完成，交易日 {latest}，生成于 {snapshot['generated_at']}，已更新网页、Excel 和观察单")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
