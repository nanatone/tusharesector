"""Pure-stdlib Dual-Regime Main-Theme Radar (真主线双雷达) on full-market Eastmoney boards.

Strictly causal (through latest completed trading day), empirically validated across 2026:
  - Macro Anchor (A4): SH (000001.SH) & CYB (399006.SZ) MA20 vs MA60
      * Both MA20 >= MA60 -> Bull Momentum Mode (prioritize 20D Sharpe + capital share inflow)
      * Either MA20 < MA60 -> Bear / Chop Resilience Mode (prioritize Down-Day Resilience + Wave-2 Golden Zone)
  - 4 Radar Lenses across all valid Eastmoney 行业 + 概念 boards:
      1) bear_resilience : Trailing 20D excess return on market-down days (H2 #1 proven alpha: +2.35% / 68.6% 20D win rate)
      2) wave2_golden    : Medium-term strong (40D/60D Top 30% or MA20 > MA60) + capital share 5/60 >= 0.90 + dist_MA20 <= +6%
      3) bull_sharpe     : 20D Sharpe (ret20 / vol20) + capital share inflow (H1 #1 proven alpha: +5.10% / 74.0% 5D win rate)
      4) overheat_warn   : Short-term overheated chasing trap (dist_MA20 > +6% & 20D Top 25%)
  - Elasticity & QMT Core Representatives (F5 aligned):
      * Uses 270-day A-share OHLCV cache to compute split-safe ATR13% & 20D avg amount (亿元) for every non-ST/non-BJ member
      * Tags each board as 高弹性(适QMT) (median ATR13% >= 4.5% or >= 5 QMT-eligible stocks) vs 低波防空洞
      * Surfaces top core leaders (non-ST/non-BJ, 20D avg amt >= 5亿, ATR13% >= 4.5%) per board.
"""

from __future__ import annotations

import math
from statistics import median

try:
    from scripts import analytics, daily_leaders
except ImportError:
    import analytics
    import daily_leaders


RADAR_LOOKBACK = 65
MIN_ATR_PCT = 4.5
MIN_AMT20_YI = 5.0
DOWN_DAY_THRESHOLD_PCT = -0.20


def _mean(vals: list[float]) -> float | None:
    return (sum(vals) / len(vals)) if vals else None


def _sample_std(vals: list[float]) -> float | None:
    n = len(vals)
    if n < 2:
        return None
    mu = sum(vals) / n
    var = sum((x - mu) ** 2 for x in vals) / (n - 1)
    return math.sqrt(var) if var > 0.0 else 0.0


def _round_opt(val: float | None, digits: int = 2) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(val, digits)


def _rank_desc(items: list[dict], key: str, out_rank_key: str, out_pct_key: str) -> None:
    valid = [(i, item[key]) for i, item in enumerate(items) if item.get(key) is not None and math.isfinite(item[key])]
    valid.sort(key=lambda pair: (-pair[1], items[pair[0]]["ts_code"]))
    total = len(valid)
    for pos, (idx, _v) in enumerate(valid, 1):
        items[idx][out_rank_key] = pos
        items[idx][out_pct_key] = round(pos / total, 4) if total else None
    for item in items:
        item.setdefault(out_rank_key, None)
        item.setdefault(out_pct_key, None)


def _eval_index_anchor(rows: list[dict], latest_day: str) -> dict:
    ordered = sorted(
        (r for r in rows if str(r.get("trade_date") or "") <= latest_day and analytics.opt_float(r.get("close")) is not None),
        key=lambda r: str(r["trade_date"]),
    )
    closes = [float(r["close"]) for r in ordered]
    if not closes:
        return {"valid": False}
    c = closes[-1]
    ma10 = _mean(closes[-10:]) if len(closes) >= 10 else None
    ma20 = _mean(closes[-20:]) if len(closes) >= 20 else None
    ma60 = _mean(closes[-60:]) if len(closes) >= 60 else None
    return {
        "valid": bool(ma20 is not None and ma60 is not None),
        "close": _round_opt(c, 2),
        "ma10": _round_opt(ma10, 2),
        "ma20": _round_opt(ma20, 2),
        "ma60": _round_opt(ma60, 2),
        "ma20_lt_ma60": bool(ma20 is not None and ma60 is not None and ma20 < ma60),
        "bull_align": bool(ma10 is not None and ma20 is not None and c > ma10 > ma20),
        "bear_align": bool(ma10 is not None and ma20 is not None and c < ma10 < ma20),
    }


def compute_stock_elasticity_map(
    all_days: list[str],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    stock_basic_map: dict[str, dict],
) -> dict[str, dict]:
    """Compute split-safe ATR13%, 20D avg amount (亿元), and 20D chained return per non-ST/non-BJ stock."""
    recent_days = [d for d in all_days[-25:] if d in daily_ohlc_by_day]
    if len(recent_days) < 14:
        return {}
    latest_day = recent_days[-1]
    latest_map = daily_ohlc_by_day.get(latest_day) or {}
    out: dict[str, dict] = {}
    for code, latest_bar in latest_map.items():
        if code.endswith(".BJ"):
            continue
        meta = stock_basic_map.get(code) or {}
        name = str(meta.get("name") or "").strip()
        if not name or analytics.is_st_name(name):
            continue
        tr_pcts: list[float] = []
        amts_yi: list[float] = []
        pcts: list[float] = []
        for d in recent_days:
            bar = daily_ohlc_by_day[d].get(code)
            if not bar or len(bar) < 7:
                continue
            h, lo, c, pc, pct, amt = float(bar[1]), float(bar[2]), float(bar[3]), float(bar[4]), float(bar[5]), float(bar[6])
            if c <= 0.0:
                continue
            ref = pc if pc > 0.0 else c
            tr = max(abs(h - lo), abs(h - ref), abs(lo - ref))
            tr_pcts.append(tr / ref * 100.0)
            amts_yi.append(max(0.0, amt) / 1e5)  # Tushare daily.amount is in 千元 -> /1e5 = 亿元
            pcts.append(pct)
        if len(tr_pcts) < 13:
            continue
        atr13_pct = sum(tr_pcts[-13:]) / 13.0
        w_amt = amts_yi[-20:]
        amt20_yi = sum(w_amt) / len(w_amt) if w_amt else 0.0
        chain = 1.0
        for p in pcts[-20:]:
            chain *= (1.0 + max(-22.0, min(22.0, p)) / 100.0)
        ret20 = (chain - 1.0) * 100.0
        out[code] = {
            "ts_code": code,
            "name": name,
            "industry": str(meta.get("industry") or "").strip(),
            "close": round(float(latest_bar[3]), 2),
            "pct_chg": round(float(latest_bar[5]), 2),
            "atr13_pct": round(atr13_pct, 2),
            "amt20_yi": round(amt20_yi, 2),
            "ret20": round(ret20, 2),
            "qmt_ok": bool(atr13_pct >= MIN_ATR_PCT and amt20_yi >= MIN_AMT20_YI),
        }
    return out


def select_board_core_stocks(
    member_codes: list[str],
    stock_stats: dict[str, dict],
    *,
    min_atr_pct: float = MIN_ATR_PCT,
    min_amt20_yi: float = MIN_AMT20_YI,
    limit: int = 5,
) -> tuple[list[dict], int, float | None, int]:
    """Return (top_core_stocks, qmt_eligible_count, median_atr13_pct, valid_member_count)."""
    valid_atrs: list[float] = []
    qmt_pool: list[dict] = []
    fallback_pool: list[dict] = []
    for code in dict.fromkeys(member_codes):
        st = stock_stats.get(code)
        if st is None:
            continue
        valid_atrs.append(st["atr13_pct"])
        if st["atr13_pct"] >= min_atr_pct and st["amt20_yi"] >= min_amt20_yi:
            qmt_pool.append(st)
        elif st["amt20_yi"] >= 3.0:
            fallback_pool.append(st)

    med_atr = round(float(median(valid_atrs)), 2) if valid_atrs else None
    # Rank core leaders by balanced momentum + liquidity (log-scaled amount avoids mega-cap dominance)
    def _rank_key(s: dict) -> tuple[float, float, str]:
        score = s["ret20"] + 0.35 * s["pct_chg"] + 3.0 * math.log10(max(1.0, s["amt20_yi"]))
        return (-score, -s["amt20_yi"], s["ts_code"])

    qmt_pool.sort(key=_rank_key)
    if qmt_pool:
        top = qmt_pool[:limit]
    else:
        fallback_pool.sort(key=_rank_key)
        top = fallback_pool[:min(3, limit)]
    compact = [
        {
            "ts_code": s["ts_code"],
            "name": s["name"],
            "pct_chg": s["pct_chg"],
            "ret20": s["ret20"],
            "atr13_pct": s["atr13_pct"],
            "amt20_yi": s["amt20_yi"],
            "qmt_ok": s["qmt_ok"],
        }
        for s in top
    ]
    return compact, len(qmt_pool), med_atr, len(valid_atrs)


def build_main_theme_radar(
    *,
    radar_days: list[str],
    dc_daily_by_day: dict[str, dict[str, list[float]]],
    index_meta: dict[str, dict],
    index_series: dict[str, list[dict]],
    daily_ohlc_by_day: dict[str, dict[str, list[float]]],
    stock_basic_map: dict[str, dict],
    board_members_map: dict[str, list[str]] | None = None,
    moneyflow_latest: dict[str, dict[str, dict]] | None = None,
    moneyflow_5d_yi: dict[str, dict[str, float]] | None = None,
    all_days_270: list[str] | None = None,
) -> dict:
    """Build full-market Eastmoney Dual-Regime Main-Theme Radar payload for snapshot.json & Excel."""
    valid_days = [d for d in sorted(radar_days) if d in dc_daily_by_day]
    if len(valid_days) < 20:
        return {
            "regime": {"mode": "UNKNOWN", "label": "板块历史天数不足", "recommended_tab": "bear_resilience"},
            "summary": {"total": 0, "history_days": len(valid_days)},
            "items": [],
        }

    latest_day = valid_days[-1]
    sh_state = _eval_index_anchor(index_series.get("000001.SH", []), latest_day)
    cyb_state = _eval_index_anchor(index_series.get("399006.SZ", []), latest_day)
    a4_weak = bool(sh_state.get("ma20_lt_ma60") or cyb_state.get("ma20_lt_ma60"))
    is_bull = bool(sh_state.get("bull_align") and cyb_state.get("bull_align"))
    is_bear = bool(sh_state.get("bear_align") and cyb_state.get("bear_align"))

    if a4_weak:
        mode = "BEAR_CHOP"
        mode_label = "熊/震荡抗跌模式（A4亮灯：任一指MA20<MA60 → 优先看跌日抗跌 + 二波黄金区，忌追近1月过热榜）"
        rec_tab = "bear_resilience"
    else:
        mode = "BULL_MOMENTUM"
        mode_label = "牛市动量模式（A4关闭：双指MA20≥MA60 → 优先看20D夏普主线 + 资金迁入，强者恒强）"
        rec_tab = "bull_sharpe"

    # Benchmark daily equal-weight return (SH + CYB) for down-day mask
    sh_pct_map = {
        str(r["trade_date"]): float(r["pct_chg"])
        for r in index_series.get("000001.SH", [])
        if analytics.opt_float(r.get("pct_chg")) is not None
    }
    cyb_pct_map = {
        str(r["trade_date"]): float(r["pct_chg"])
        for r in index_series.get("399006.SZ", [])
        if analytics.opt_float(r.get("pct_chg")) is not None
    }
    mkt_pct_by_day: dict[str, float] = {}
    for d in valid_days:
        sp = sh_pct_map.get(d)
        cp = cyb_pct_map.get(d)
        if sp is not None and cp is not None:
            mkt_pct_by_day[d] = 0.5 * (sp + cp)
        elif sp is not None:
            mkt_pct_by_day[d] = sp

    days20 = valid_days[-20:]
    down_days_20 = [d for d in days20 if mkt_pct_by_day.get(d, 0.0) < DOWN_DAY_THRESHOLD_PCT]
    if len(down_days_20) < 2:
        down_days_20 = [d for d in days20 if mkt_pct_by_day.get(d, 0.0) < 0.0]

    # Precompute market total board amount per day (separately by kind so 行业 and 概念 shares stay apples-to-apples!)
    kind_by_code: dict[str, str] = {}
    name_by_code: dict[str, str] = {}
    for ts_code, row in index_meta.items():
        itype = str(row.get("idx_type") or "")
        if itype not in ("行业板块", "概念板块"):
            continue
        bname = str(row.get("name") or "").strip()
        if not bname:
            continue
        if itype == "概念板块":
            if not daily_leaders.is_topic(bname):
                continue
        elif analytics.is_excluded_dc_theme(bname):
            continue
        kind_by_code[ts_code] = "行业" if itype == "行业板块" else "概念"
        name_by_code[ts_code] = bname

    tot_amt_by_kind_day: dict[str, dict[str, float]] = {"行业": {}, "概念": {}}
    for d in valid_days:
        day_map = dc_daily_by_day[d]
        for k in ("行业", "概念"):
            tot_amt_by_kind_day[k][d] = sum(
                max(0.0, float(bar[2]))
                for code, bar in day_map.items()
                if kind_by_code.get(code) == k and len(bar) >= 3
            )

    # Stock elasticity map (purely from existing 270D OHLCV cache!)
    stock_stats = compute_stock_elasticity_map(
        all_days_270 or valid_days,
        daily_ohlc_by_day,
        stock_basic_map,
    )
    members_map = board_members_map or {}
    mf_lat = moneyflow_latest or {}
    mf_5d = moneyflow_5d_yi or {}

    items: list[dict] = []
    for ts_code, kind in sorted(kind_by_code.items()):
        latest_bar = dc_daily_by_day[latest_day].get(ts_code)
        if not latest_bar or len(latest_bar) < 4 or float(latest_bar[0]) <= 0.0:
            continue
        series: list[tuple[str, float, float, float, float]] = []
        for d in valid_days:
            bar = dc_daily_by_day[d].get(ts_code)
            if bar and len(bar) >= 4 and float(bar[0]) > 0.0:
                series.append((d, float(bar[0]), float(bar[1]), max(0.0, float(bar[2])), float(bar[3])))
        if len(series) < 20:
            continue

        closes = [x[1] for x in series]
        pcts = [x[2] for x in series]
        c_now = closes[-1]
        pct_today = pcts[-1]

        def _ret_n(n: int) -> float | None:
            if len(closes) > n and closes[-(n + 1)] > 0.0:
                return (c_now / closes[-(n + 1)] - 1.0) * 100.0
            if len(closes) == n and closes[0] > 0.0:
                # Chain pct_change over available n days
                ch = 1.0
                for p in pcts[-n:]:
                    ch *= (1.0 + p / 100.0)
                return (ch - 1.0) * 100.0
            return None

        ret5 = _ret_n(5)
        ret10 = _ret_n(10)
        ret20 = _ret_n(20)
        ret40 = _ret_n(40)
        ret60 = _ret_n(60)

        ma20 = _mean(closes[-20:])
        ma60 = _mean(closes[-60:]) if len(closes) >= 60 else None
        dist_ma20 = ((c_now / ma20 - 1.0) * 100.0) if (ma20 and ma20 > 0.0) else None
        ma20_gt_ma60 = bool(ma20 is not None and ma60 is not None and ma20 > ma60)

        # 20D Sharpe = ret20 / (std(daily_pct[-20:]) * sqrt(20))
        std20 = _sample_std(pcts[-20:])
        vol20 = (std20 * math.sqrt(20.0)) if (std20 is not None and std20 > 1e-6) else None
        sharpe20 = (ret20 / vol20) if (ret20 is not None and vol20 and vol20 > 0.0) else None

        # Trailing 20D excess on market-down days (熊市抗跌核心指标!)
        by_day_pct = {x[0]: x[2] for x in series[-20:]}
        down_exs = [
            by_day_pct[d] - mkt_pct_by_day[d]
            for d in down_days_20
            if d in by_day_pct and d in mkt_pct_by_day
        ]
        down_ex20 = _mean(down_exs) if down_exs else None

        # Win days vs market in trailing 20D
        win_days_20 = sum(
            1 for d in days20
            if d in by_day_pct and d in mkt_pct_by_day and by_day_pct[d] > mkt_pct_by_day[d]
        )

        # Capital share ratio: avg 5D share / avg 60D (or available >= 20D) share
        shares: list[float] = []
        tot_map = tot_amt_by_kind_day[kind]
        for d, _c, _p, amt, _tr in series[-60:]:
            tot = tot_map.get(d, 0.0)
            if tot > 0.0:
                shares.append(amt / tot)
        sh5 = _mean(shares[-5:]) if len(shares) >= 5 else None
        sh60 = _mean(shares) if len(shares) >= 20 else None
        share_5_60 = (sh5 / sh60) if (sh5 is not None and sh60 and sh60 > 0.0) else None

        # Member elasticity & QMT core stocks
        m_codes = members_map.get(ts_code) or []
        core_stocks, qmt_cnt, med_atr, valid_mcnt = select_board_core_stocks(m_codes, stock_stats, limit=5)
        is_high_el = bool((med_atr is not None and med_atr >= MIN_ATR_PCT) or qmt_cnt >= 5)
        if not valid_mcnt:
            el_tag = "未映射"
        elif is_high_el:
            el_tag = "高弹性(适QMT)"
        else:
            el_tag = "低波防空洞"

        meta_row = index_meta.get(ts_code) or {}
        inflow_yi = (mf_lat.get(kind, {}).get(ts_code) or {}).get("net_amount_yi")
        inflow5_yi = mf_5d.get(kind, {}).get(ts_code)

        items.append({
            "ts_code": ts_code,
            "name": name_by_code[ts_code],
            "kind": kind,
            "history_len": len(series),
            "pct_today": _round_opt(pct_today, 2),
            "ret5": _round_opt(ret5, 2),
            "ret10": _round_opt(ret10, 2),
            "ret20": _round_opt(ret20, 2),
            "ret40": _round_opt(ret40, 2),
            "ret60": _round_opt(ret60, 2),
            "dist_ma20": _round_opt(dist_ma20, 2),
            "ma20_gt_ma60": ma20_gt_ma60,
            "std20": _round_opt(std20, 2),
            "sharpe20": _round_opt(sharpe20, 2),
            "down_ex20": _round_opt(down_ex20, 2),
            "win_days20": win_days_20,
            "share_5_60": _round_opt(share_5_60, 2),
            "inflow_yi": _round_opt(inflow_yi, 2),
            "inflow5_yi": _round_opt(inflow5_yi, 2),
            "leading": str(meta_row.get("leading") or "").strip(),
            "leading_pct": _round_opt(analytics.opt_float(meta_row.get("leading_pct")), 2),
            "member_count": valid_mcnt,
            "median_atr_pct": med_atr,
            "qmt_eligible_count": qmt_cnt,
            "high_elasticity": is_high_el,
            "elasticity_tag": el_tag,
            "core_stocks": core_stocks,
        })

    # Compute cross-sectional ranks across all valid boards
    _rank_desc(items, "ret20", "rank20", "rank20_pct")
    _rank_desc(items, "ret40", "rank40", "rank40_pct")
    _rank_desc(items, "ret60", "rank60", "rank60_pct")
    _rank_desc(items, "sharpe20", "sharpe20_rank", "sharpe20_pct")
    _rank_desc(items, "down_ex20", "down_ex20_rank", "down_ex20_pct")

    # Tag each board cleanly for the 4 proven radar lenses
    n_bear_res = 0
    n_wave2 = 0
    n_bull_sh = 0
    n_overheat = 0
    n_bleed = 0

    for r in items:
        r20_p = r.get("rank20_pct")
        r40_p = r.get("rank40_pct")
        r60_p = r.get("rank60_pct")
        sh_rk = r.get("sharpe20_rank")
        dn_rk = r.get("down_ex20_rank")
        d20 = r.get("dist_ma20")
        s560 = r.get("share_5_60")

        is_bear_res = bool(dn_rk is not None and dn_rk <= 40 and (r.get("down_ex20") or 0.0) > 0.0)
        is_mt_strong = bool(
            (r40_p is not None and r40_p <= 0.30)
            or (r60_p is not None and r60_p <= 0.30)
            or r.get("ma20_gt_ma60")
        )
        is_flow_ok = bool(s560 is not None and s560 >= 0.90)
        is_not_hot = bool(d20 is not None and d20 <= 6.0)
        is_wave2 = bool(is_mt_strong and is_flow_ok and is_not_hot and (r.get("ret20") is None or r["ret20"] > -10.0))
        is_bull_sh = bool(sh_rk is not None and sh_rk <= 40 and (r.get("sharpe20") or 0.0) > 0.0)
        is_overheat = bool(d20 is not None and d20 > 6.0 and r20_p is not None and r20_p <= 0.25)
        is_bleed = bool(s560 is not None and s560 < 0.90)

        tags: list[str] = []
        if is_bear_res:
            tags.append("跌日抗跌")
            n_bear_res += 1
        if is_wave2:
            tags.append("二波黄金区")
            n_wave2 += 1
        if is_bull_sh:
            tags.append("20D夏普强")
            n_bull_sh += 1
        if is_overheat:
            tags.append("短线过热")
            n_overheat += 1
        if is_bleed:
            tags.append("资金失血")
            n_bleed += 1

        r["is_bear_resilience"] = is_bear_res
        r["is_wave2_golden"] = is_wave2
        r["is_bull_sharpe"] = is_bull_sh
        r["is_overheat"] = is_overheat
        r["is_bleeding"] = is_bleed
        r["radar_tags"] = tags

    # Default sort order: match active regime!
    if a4_weak:
        items.sort(key=lambda r: (-(r["down_ex20"] if r["down_ex20"] is not None else -1e9), r["ts_code"]))
    else:
        items.sort(key=lambda r: (-(r["sharpe20"] if r["sharpe20"] is not None else -1e9), r["ts_code"]))

    return {
        "trade_date": analytics.iso_date(latest_day),
        "regime": {
            "mode": mode,
            "label": mode_label,
            "recommended_tab": rec_tab,
            "a4_weak": a4_weak,
            "is_bull": is_bull,
            "is_bear": is_bear,
            "sh": sh_state,
            "cyb": cyb_state,
            "down_days_20": len(down_days_20),
        },
        "summary": {
            "total": len(items),
            "industry_count": sum(1 for r in items if r["kind"] == "行业"),
            "concept_count": sum(1 for r in items if r["kind"] == "概念"),
            "history_days": len(valid_days),
            "bear_resilience_count": n_bear_res,
            "wave2_golden_count": n_wave2,
            "bull_sharpe_count": n_bull_sh,
            "overheat_count": n_overheat,
            "bleeding_count": n_bleed,
            "high_elasticity_count": sum(1 for r in items if r["high_elasticity"]),
            "mapped_boards_count": sum(1 for r in items if r["member_count"] > 0),
        },
        "items": items,
    }
