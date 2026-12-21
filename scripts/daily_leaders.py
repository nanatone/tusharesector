'''Daily concept strength, independent of candidate selection and trading gates.'''

from bisect import bisect_left, bisect_right
from math import prod
import re

try:
    from scripts import analytics
except ImportError:
    import analytics


WEIGHTS = {"pct": 30, "up_pct": 20, "return5": 20, "volume_ratio": 15, "limit_count": 15}


# Exclude trading screens, index membership and portfolio labels from industry narratives.
_SCREENS = re.compile(
    r"^昨日|^近期|^最近多板|^东方财富热股|^股东户数|^股权[分集]|^20\d\d.*报|"
    r"新高$|新低$|重仓$|新进$|风格$|市[盈净]率$|[增减]持计划$|^基金[增减]仓|"
    r"^[大中小微]盘(股|成长|价值|精选)$|^(上证|深证|深成|中证|央视|HS)\d|"
    r"^(趋势股|反转股|题材股|权重股|超跌股|破净股|破发股|百元股|低价股|高成长股|"
    r"红利股|微利股|周期股|价值股|ST股|AH股|AB股|B股|风险提示|密集调研|"
    r"券商金股|行业龙头|即将解禁|连续亏损|转债标的|富时罗素|MSCI中国|创业成份|创业板综)$"
)


def is_topic(name):
    return not analytics.is_excluded_dc_theme(name) and not _SCREENS.search(name)


def _rank(days, prices, concepts, limits):
    today = prices[days[-1]]
    if any(not limits.get(s) for s in today):
        raise ValueError(f"{days[-1]} 涨停价不完整")
    previous = [prices[d] for d in days[-6:-1]]
    returns = {}
    volumes = {}
    for code, quote in today.items():
        if all(code in day for day in previous[1:]):
            factor = prod(1 + day[code]["pct_chg"] / 100 for day in previous[1:] + [today])
            returns[code] = 100 * (factor - 1)
        volumes[code] = sum(day[code]["vol"] for day in previous if code in day) / 5

    rows = []
    for code, board in concepts.items():
        if not is_topic(board["name"]):
            continue
        stocks = sorted(board["members"].keys() & today.keys())
        changes = [today[s]["pct_chg"] for s in stocks]
        cumulative = [returns[s] for s in stocks if s in returns]
        base = sum(volumes[s] for s in stocks)
        if len(stocks) < 5 or not cumulative or not base:
            continue
        rows.append({
            "code": code, "name": board["name"], "stocks": stocks,
            "pct": sum(changes) / len(stocks),
            "up_pct": 100 * sum(x > 0 for x in changes) / len(stocks),
            "return5": sum(cumulative) / len(cumulative),
            "volume_ratio": sum(today[s]["vol"] for s in stocks) / base,
            "limit_count": sum(today[s]["close"] == limits.get(s) for s in stocks),
            "score": 0,
        })

    # Percentiles use all comparable concepts, including decliners. Ties share average rank.
    for field, weight in WEIGHTS.items():
        ordered = sorted(r[field] for r in rows)
        for row in rows:
            value = row[field]
            rank = (bisect_left(ordered, value) + 1 + bisect_right(ordered, value)) / 2
            row["score"] += weight * rank / len(rows)
    rows.sort(key=lambda r: (-r["score"], -r["pct"], r["code"]))
    top = [r for r in rows if r["pct"] > 0 and r["up_pct"] >= 50][:5]
    return {r["code"]: r for r in rows}, {
        "top": [{"code": r["code"], "name": r["name"]} for r in top],
        "ranks": {r["code"]: i for i, r in enumerate(rows, 1)},
    }


def build(days, prices, inputs, history=None):
    '''Use each session's own members. Only reuse completed prior trading sessions.'''
    history = history or {}
    recent = {}
    for day in days[-3:]:
        if day != days[-1] and day in history:
            recent[day] = history[day]
            continue
        concepts, limits = inputs(day)
        ranked, recent[day] = _rank(days[:days.index(day) + 1], prices, concepts, limits)

    today = prices[days[-1]]
    prior = [recent[d] for d in days[-3:-1]]
    prior_top = [{r["code"] for r in session["top"]} for session in prior]
    result = {"history": recent, "ranked_count": len(ranked), "top": [], "tracking": []}
    seen = set()
    for day in reversed(recent):
        for item in recent[day]["top"]:
            code = item["code"]
            if code in seen:
                continue
            seen.add(code)
            ranks = [session["ranks"].get(code) for session in prior]
            current = day == days[-1]
            row = ranked.get(code)
            if row is None:
                result["tracking"].append({**item, "status": "数据不足", "prior_ranks": ranks, "members": []})
                continue
            if current:
                status = "连续上榜" if code in prior_top[-1] else "重回前五" if code in prior_top[0] else "新上榜"
            else:
                status = "回落观察" if row["pct"] < 0 else "退出前五"
            stocks = sorted(row.pop("stocks"), key=lambda s: -today[s]["amount"])
            members = [{"code": s, "name": concepts[code]["members"][s],
                        "pct": round(today[s]["pct_chg"], 2),
                        "amount_yi": round(today[s]["amount"] / 100000, 2),
                        "limit_up": today[s]["close"] == limits.get(s)} for s in stocks]
            result["top" if current else "tracking"].append({
                **{k: round(v, 2) if isinstance(v, float) else v for k, v in row.items()},
                "prior_ranks": ranks, "status": status, "members": members,
            })
    return result
