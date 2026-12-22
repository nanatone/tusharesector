"""Extend the public, aggregate-only study. Keep dated signal sets in the private build cache."""
from copy import deepcopy
from math import prod
from statistics import fmean

try:
    from scripts import analytics_extra as extra, cache_store, daily_leaders, price_signals
except ImportError:
    import analytics_extra as extra
    import cache_store
    import daily_leaders
    import price_signals


def add(row, value):
    if value is None:
        return
    for key in ("n", "wins", "losses", "profit", "loss"):
        row.setdefault(key, 0)
    row["n"] += 1
    if value > 1e-8:
        row["wins"] += 1
        row["profit"] += value
    elif value < -1e-8:
        row["losses"] += 1
        row["loss"] -= value


def can_enter(k, day, ohlc, upper):
    q = ohlc[day].get(k)
    cap = upper[day].get(k)
    return bool(q and q[3] and q[4] and cap and 0 < q[0] < cap)


def trade(k, after, ohlc, upper):
    if not can_enter(k, after[0], ohlc, upper):
        return None
    buy = ohlc[after[0]][k]
    tail = [ohlc[d].get(k) for d in after[1:]]
    if all(q and q[3] and q[4] for q in tail):
        return (buy[3]/buy[0] * prod(q[3]/q[4] for q in tail) - 1)*100


def advance(base, days, sessions, ohlc, upper):
    """Count each observation once on its outcome date, never on a still-open horizon."""
    result = deepcopy(base)
    for i in range(days.index(base["asof"])+1, len(days)):
        for h in (0, 1, 2, 3, 5):
            j = i-h
            if j < 1:
                continue
            cur, prev = sessions[days[j]], sessions[days[j-1]]
            after = days[j+1:i+1]
            if h != 1:
                for name, model in result["models"].items():
                    ids = set(cur["groups"][name]) - set(prev["groups"][name])
                    if not h:
                        model["total"] += len(ids)
                        continue
                    row = model.setdefault(str(h), {})
                    row["due"] = row.get("due", 0) + len(ids)
                    for k in ids:
                        add(row, trade(k, after, ohlc, upper))
            for key in cur["hot"].keys() - prev["hot"].keys():
                signal = cur["hot"][key]
                row = result["boards"].setdefault(key, dict(total=0, due=0, obs=0, down=0))
                row["name"] = signal["name"]
                ids, minimum = signal["members"], signal["size"]*.8
                if not h:
                    row["total"] += 1
                elif h == 1:
                    row["due"] += 1
                    market = ohlc[days[i]]
                    moves = [market[k][3]/market[k][4]-1 for k in ids if k in market and market[k][4]]
                    if len(moves) >= minimum:
                        row["obs"] += 1
                        row["down"] += fmean(moves) < -1e-10
                else:
                    stat = row.setdefault(str(h), {})
                    stat["due"] = stat.get("due", 0)+1
                    held = [k for k in ids if can_enter(k, after[0], ohlc, upper)]
                    values = [trade(k, after, ohlc, upper) for k in held]
                    if len(values) >= minimum and None not in values:
                        add(stat, fmean(values))
        result["asof"] = days[i]
    return result


def hot_boards(days, ohlc, quotes, upper, lower, concepts):
    day = days[-1]
    eligible = {}
    for k, q in ohlc[day].items():
        floor = lower[day].get(k)
        if not (q[3] and q[4] and quotes[day][k]["vol"] and floor and (upper[day].get(k) or 0) > floor):
            continue
        if sum(k in ohlc[d] for d in days[-21:]) < 21 and sum(k in ohlc[d] for d in days) < 21:
            continue
        eligible[k] = q[3]/q[4]-1
    market = fmean(eligible.values())
    out = {}
    for code, info in concepts.items():
        size = len(info["members"])
        ids = sorted(eligible.keys() & info["members"].keys())
        if len(ids) < max(5, size*.8):
            continue
        avg = fmean(eligible[k] for k in ids)
        if avg >= .02-1e-12 and avg-market >= .01-1e-12 and sum(eligible[k] > 0 for k in ids) >= .6*len(ids):
            out[code] = dict(name=info["name"], size=size, members=ids)
    return out


def session(days, ohlc, quotes, upper, lower, stocks, concepts, flows, indices):
    # Use full scans as of the signal day. The brief only renders the first page of most lists.
    try:
        from scripts import closing
    except ImportError:
        import closing
    day = days[-1]
    rows, _ = closing.screens(days, ohlc, quotes, stocks, upper, flows)
    names = dict(bounce="MA60回踩放量再起", cross="上穿MA60", volume="快速放量", highs="未封板创20日新高",
                 divergence="价跌资金净流入", reversal="冲高回落", selloff="放量下跌",
                 stock_in="个股净流入前50", stock_out="个股净流出前50")
    groups = {name: [r["ts_code"] for r in (rows[k][:50] if k.startswith("stock_") else rows[k])]
              for k, name in names.items()}
    vol = {d: {k: q["vol"] for k,q in quotes[d].items()} for d in days[-6:]}
    groups["上穿MA60且放量"] = [k for k in groups["上穿MA60"] if all(k in m for m in vol.values())
                           and vol[day][k] >= 1.5*fmean(vol[d][k] for d in days[-6:-1])]
    ranked, top = daily_leaders._rank(days, quotes, concepts, upper[day])
    active = {k for r in top["top"] for k in ranked[r["code"]]["stocks"]}
    steady = price_signals._steady(days, ohlc, upper, stocks)
    if steady["missing_limit_days"] or steady["unchecked_count"]:
        raise ValueError("历史涨停价不全")
    groups["稳步上涨"] = [r["ts_code"] for r in steady["items"]]
    groups["稳涨且连涨5日"] = [r["ts_code"] for r in steady["items"] if r["streak"] >= 5]
    groups["稳涨且命中主线"] = sorted(active.intersection(groups["稳步上涨"]))
    groups["主线稳涨且连涨5日"] = sorted(active.intersection(groups["稳涨且连涨5日"]))
    pressure = price_signals._resistance(days, ohlc, vol, stocks, include_st=True)
    for kind, label in (("close","收盘突破长期压力"), ("intraday","盘中突破收盘回落")):
        groups[label] = [r["ts_code"] for r in pressure["items"] if r["status"] == kind]
    def seals(d):
        return {k for k,q in ohlc[d].items() if q[3] == upper[d].get(k)}
    now, last = seals(day), seals(days[-2])
    groups.update(涨停=sorted(now), 连板=sorted(now & last), 首板=sorted(now-last))
    groups["炸板"] = [k for k,q in ohlc[day].items() if (upper[day].get(k) or 0) > q[3] and q[1] >= upper[day][k]]
    idx = {k:[r for r in v if r["trade_date"] <= day] for k,v in indices.items()}
    trend = extra.build_trend_breakout_radar(days, ohlc, stocks, {}, {}, {}, idx["000300.SH"], max_items=0)
    for label in extra.BREAKOUT_SIGNAL_ORDER:
        groups[label] = [r["ts_code"] for r in trend["items"] if r["signal"] == label]
    red = extra.build_four_red_scanner(days, ohlc, stocks, {}, {}, {}, max_items=0)
    groups["四红首日"] = [r["ts_code"] for r in red["items"]]
    groups["四红首日·放量"] = [r["ts_code"] for r in red["items"] if r["tier_rank"] <= 2]
    groups["四红首日·P0通过"] = [r["ts_code"] for r in red["items"] if r["tier_rank"] == 1]
    res = extra.build_resilience_pool(days[-20:], idx, ohlc, stocks, {}, {}, {}, {}, {}, {}, max_items=50)
    groups["双基准韧性前50"] = [r["ts_code"] for r in res["items"]]
    return dict(groups=groups, hot=hot_boards(days, ohlc, quotes, upper, lower, concepts))


def refresh(base, days, ohlc, quotes, upper, lower, stocks, indices, load_inputs, get_quotes, get_flows):
    if not base or base["asof"] >= days[-1]:
        return base
    start = days.index(base["asof"])-5
    if start < 250 or days[start-9] not in upper:
        raise ValueError("历史检验缺少连续行情，请先补齐")
    sessions = {}
    for i in range(start, len(days)):
        d = days[i]
        path = cache_store.DEFAULT_CACHE_DIR / "brief" / (d+".json.gz")
        data = cache_store._read_gz(path)
        if not data:
            for dt in days[i-20:i+1]:
                if dt not in quotes:
                    quotes[dt] = get_quotes(dt)
            concepts, flows = load_inputs(d), get_flows(d)
            if not concepts or len(flows) < .8*len(quotes[d]):
                raise ValueError(f"{d} 题材或资金数据覆盖不足")
            data = session(days[:i+1], ohlc, quotes, upper, lower, stocks, concepts, flows, indices)
            cache_store._atomic_write_gz(path, data)
        sessions[d] = data
    return advance(base, days, sessions, ohlc, upper)
