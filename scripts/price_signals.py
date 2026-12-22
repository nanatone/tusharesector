"""Closing-price research signals for steady advances and repeated resistance tests."""

from math import prod
from statistics import mean, median

try:
    from scripts import analytics
except ImportError:
    import analytics


def _return_pct(quote):
    return (quote[3] / quote[4] - 1) * 100


def _max_drawdown(changes):
    value = peak = 1.0
    drawdown = 0.0
    for pct in changes:
        value *= 1 + pct / 100
        peak = max(peak, value)
        drawdown = min(drawdown, 100 * (value / peak - 1))
    return drawdown


def _equity(code, stocks):
    stock = stocks.get(code, {})
    name = stock.get("name")
    if not name or analytics.is_st_name(name) or name.startswith("退市") or name.endswith("退"):
        return None
    return {"ts_code": code, "name": name, "industry": stock.get("industry")}


def _steady(days, ohlc, limits, stocks):
    dates = days[-10:]
    markets = [ohlc.get(d, {}) for d in dates]
    upper = [limits.get(d, {}) for d in dates]
    benchmark = {5: [], 10: []}
    items = []
    unchecked_count = 0
    for code in markets[-1]:
        quotes = [m.get(code) for m in markets]
        changes = [_return_pct(q) if q and q[3] > 0 and q[4] > 0 else None for q in quotes]
        equity = _equity(code, stocks)
        prior5 = quotes[-6:-1]
        avg_amount = mean(q[6] for q in prior5) if len(prior5) == 5 and all(prior5) else 0
        windows = []
        unverified = False
        for n, min_up, min_return in ((5, 4, 3), (10, 7, 6)):
            moves = changes[-n:]
            if len(moves) < n or None in moves:
                continue
            result = (prod(1 + pct / 100 for pct in moves) - 1) * 100
            benchmark[n].append(result)
            if not equity or avg_amount < 50_000 or max(moves) > 5 + 1e-9:
                continue
            up = sum(pct > 0 for pct in moves)
            if up < min_up or result < min_return - 1e-9:
                continue
            drawdown = _max_drawdown(moves)
            if drawdown < -2.5 - 1e-9:
                continue
            prices = [m.get(code) for m in upper[-n:]]
            if any(p and q[3] >= p for p, q in zip(prices, quotes[-n:])):
                continue
            if not all(prices):
                unverified = True
                continue
            windows.append({"days": n, "up_days": up, "return_pct": result,
                            "drawdown_pct": round(drawdown, 2)})
        if not windows:
            unchecked_count += unverified
            continue
        streak = next((i for i, pct in enumerate(reversed(changes)) if pct is None or pct <= 0), len(changes))
        items.append({**equity, "pct_today": round(changes[-1], 2), "streak": streak,
                      "avg_amount_yi": round(avg_amount / 100_000, 2), "windows": windows})

    medians = {n: median(values) for n, values in benchmark.items() if values}
    for row in items:
        for w in row["windows"]:
            w["excess_pct"] = round(w["return_pct"] - medians[w["days"]], 2)
            w["return_pct"] = round(w["return_pct"], 2)
    items.sort(key=lambda r: (-r["streak"], -max(w["excess_pct"] for w in r["windows"]), r["ts_code"]))
    return {"items": items, "unchecked_count": unchecked_count,
            "missing_limit_days": [d for d, m in zip(dates, upper) if not m]}


def _adjusted_path(quotes):
    # Carry historical prices into today's price units using the next day's ex-right reference.
    closes, highs = [0.0] * len(quotes), [0.0] * len(quotes)
    factor = 1.0
    for i in range(len(quotes) - 1, -1, -1):
        if i < len(quotes) - 1:
            factor *= quotes[i + 1][4] / quotes[i][3]
        closes[i] = quotes[i][3] * factor
        highs[i] = quotes[i][1] * factor
    return closes, highs


def _tested_level(closes, highs):
    prior = highs[:-1]
    # Strict 2-day pivots, confirmed before the signal session. Tied highs are not pivots.
    peaks = [i for i in range(2, len(prior) - 2)
             if prior[i] > max(prior[i - 2:i] + prior[i + 1:i + 3]) + 1e-9]
    if not peaks:
        return None
    band = max(prior[i] for i in peaks) * .97
    if highs[-1] <= band:
        return None
    trials = []
    for i in peaks:
        if prior[i] < band:
            continue
        if not trials:
            trials.append(i)
            continue
        last = trials[-1]
        if i - last >= 5 and min(closes[last + 1:i]) <= min(prior[i], prior[last]) * .97 + 1e-9:
            trials.append(i)
        elif prior[i] > prior[last]:
            trials[-1] = i
    if len(trials) < 3 or trials[-1] - trials[0] < 20:
        return None
    level = mean(prior[i] for i in trials)
    if max(closes[trials[0]:-1]) > level + 1e-9 or highs[-1] <= level + 1e-9:
        return None
    return level, trials


def _resistance(days, ohlc, volumes, stocks, *, include_st=False):
    dates = days[-91:]
    markets = [ohlc.get(d, {}) for d in dates]
    vol_days = [volumes.get(d, {}) for d in dates[-6:]]
    items = []
    scanned = 0
    if len(dates) < 91:
        return {"items": items, "scanned": scanned}
    for code in markets[-1]:
        equity = _equity(code, stocks)
        if not equity and include_st:
            stock = stocks.get(code, {})
            equity = {"ts_code": code, "name": stock.get("name") or code, "industry": stock.get("industry")}
        if not equity:
            continue
        quotes = [m.get(code) for m in markets]
        if not all(q and q[1] > 0 and q[3] > 0 and q[4] > 0 for q in quotes):
            continue
        scanned += 1
        closes, highs = _adjusted_path(quotes)
        tested = _tested_level(closes, highs)
        if tested is None:
            continue
        level, trials = tested
        vols = [m.get(code) for m in vol_days]
        ratio = vols[-1] / mean(vols[:-1]) if all(v is not None and v > 0 for v in vols) else None
        items.append({
            **equity, "status": "close" if closes[-1] > level + 1e-9 else "intraday",
            "pct_today": round(_return_pct(quotes[-1]), 2), "level": round(level, 3),
            "close": closes[-1], "high": highs[-1],
            "distance_pct": round(100 * (closes[-1] / level - 1), 2),
            "volume_ratio": round(ratio, 2) if ratio is not None else None,
            "span": trials[-1] - trials[0],
            "trials": [[dates[i], round(highs[i], 3)] for i in trials],
        })
    items.sort(key=lambda r: (r["status"], r["volume_ratio"] is None, -(r["volume_ratio"] or 0), r["ts_code"]))
    return {"items": items, "scanned": scanned}


def build(days, ohlc, volumes, limits, stocks):
    """Scan from dated quotes through the target session, keeping both signals separate."""
    return {
        "steady": _steady(days, ohlc, limits, stocks),
        "resistance": _resistance(days, ohlc, volumes, stocks),
    }
