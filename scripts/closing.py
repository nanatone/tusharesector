"""Daily closing brief. Only dated, completed trading sessions enter the screens."""
from collections import defaultdict
from math import prod
from statistics import fmean, median, stdev

try:
    from scripts import price_signals as ps, daily_leaders, brief_stats
except ImportError:
    import price_signals as ps
    import daily_leaders
    import brief_stats


def rnd(value):
    return round(value, 2) if value is not None else None


def net_flow(codes, flows):
    known = [flows[k] for k in codes if flows.get(k) is not None]
    return rnd(sum(known)) if known and len(known) >= .8 * len(codes) else None


def path(days, quotes, code):
    values = [1.]
    for d in days:
        if code not in quotes[d]:
            return []
        values.append(values[-1] * (1 + quotes[d][code]["pct_chg"] / 100))
    return values


def breadth(days, quotes):
    counts, above = [0] * 5, [0] * 5
    for k in quotes[days[-1]]:
        for j, n in enumerate((5, 10, 20, 21)):
            window = days[-n:]
            if k not in quotes[window[0]]:
                continue
            curve = path(window[1:], quotes, k)
            if not curve:
                continue
            counts[j] += 1
            if n == 21:
                counts[4] += 1
                above[3] += curve[-1] > max(curve[:-1])
                above[4] += curve[-1] < min(curve[:-1])
            else:
                above[j] += curve[-1] > fmean(curve)
    return {"samples": counts, "values": [rnd(100 * a / n) if i < 3 and n else a
                                           for i, (a, n) in enumerate(zip(above, counts))]}


def pullback(days, closes, low, pct, volume5, volume1):
    if pct < 5 or not volume5 or volume5 <= 1 or not volume1 or volume1 <= 1:
        return
    ma = [fmean(closes[i-59:i+1]) for i in range(59, len(closes))]
    c = closes[59:]
    cross = next((i for i in range(len(c)-2, 0, -1) if c[i] > ma[i] and c[i-1] <= ma[i-1]), None)
    if cross is None or c[cross] <= c[cross-1] or any(c[i] < ma[i] for i in range(cross, len(c)-1)):
        return
    peak = max(range(cross, len(c)-1), key=c.__getitem__)
    if sum(c[i] > c[i-1] for i in range(cross+1, peak+1)) < 2 or sum(
            c[i] < c[i-1] for i in range(peak+1, len(c)-1)) < 2:
        return
    if c[peak] < max(1.05 * c[cross], 1.08 * ma[peak]) or c[-2] > .95 * c[peak]:
        return
    gap = c[-2] / ma[-2] - 1
    if gap > .03 and (gap > .06 or low > ma[-1] * 1.03):
        return
    return dict(cross_date=days[59+cross], peak_date=days[59+peak], lift=rnd(100*(c[peak]/c[cross]-1)),
                drawdown=rnd(100*(c[-2]/c[peak]-1)), gap=rnd(100*gap), volume1=rnd(volume1))


def ma_path(days, closes, candles, cross):
    """One consistent basis for the chart and intraday tests, including ex-right days."""
    start = max(59, len(closes)-42)
    lows = [q[2]*price/q[3] for q, price in zip(candles, closes)]
    line = [fmean(closes[i-59:i+1]) for i in range(start, len(closes))]
    offset = days.index(cross) - start
    return dict(dates=days[start:], price=[round(p, 3) for p in closes[start:]],
                ma=[round(p, 3) for p in line], low=[round(p, 3) for p in lows[start:]],
                held_low=all(lo >= avg-1e-8 for lo, avg in zip(lows[start+offset:], line[offset:])),
                prior_held=lows[-2] >= line[-2]-1e-8 if len(line) > 1 else None,
                today_held=lows[-1] >= line[-1]-1e-8)


def tag_stocks(tables, concepts, order):
    """Keep full dated membership separate from membership of the top five."""
    by_name = {c["name"]: c["members"] for c in concepts.values()}
    tags = defaultdict(list)
    for name in order:
        for k in by_name.get(name, {}):
            tags[k].append(name)
    for key in ("steady", "cross", "bounce", "breakout", "failed", "highs", "volume"):
        for r in tables.get(key, []):
            r["related"] = tags[r["ts_code"]]


def screens(days, ohlc, quotes, stocks, upper, flows, sina=None):
    sina = sina or {}
    day = days[-1]
    rows = defaultdict(list)
    totals = dict(cross_sample=0, bounce_sample=0, cross_up=0, cross_vol=0)
    industries = defaultdict(list)
    amounts = {}
    for k, cur in quotes[day].items():
        industry = stocks.get(k, {}).get("industry") or "未分类"
        name = stocks.get(k, {}).get("name") or k
        industries[industry].append(k)
        pct, close = cur["pct_chg"], cur["close"]
        q = ohlc[day][k]
        prior = [quotes[d][k] for d in days[-6:-1] if k in quotes[d]]
        v = cur["vol"]
        base = fmean(p["vol"] for p in prior) if len(prior) == 5 else None
        ratio = v / base if base else None
        if base:
            amounts[k] = (v, base)
        ratio1 = v / prior[-1]["vol"] if prior and prior[-1]["vol"] else None
        r5 = (prod(1+p["pct_chg"]/100 for p in prior[-4:] + [cur])-1)*100 if len(prior)>=4 else None
        item = dict(name=name, ts_code=k, industry=industry, pct=rnd(pct), ret5=rnd(r5),
                    volume=rnd(ratio), amount=rnd(cur["amount"]/100000), flow=rnd(flows.get(k)), sina=rnd(sina.get(k)))
        rows["stocks"].append(item)
        high = (q[1]/q[4]-1)*100 if q[4] else 0
        retreat = (close/q[1]-1)*100 if q[1] else 0
        reversal = high >= 5-1e-8 and retreat <= -5+1e-8
        selloff = ratio and ratio >= 2 and pct <= -2
        if reversal or selloff:
            risk = "放量冲高回落" if reversal and selloff else "冲高回落" if reversal else "放量下跌"
            hit = dict(item, high_pct=rnd(high), retreat=rnd(retreat), risk=risk)
            if reversal:
                rows["reversal"].append(hit)
            if selloff:
                rows["selloff"].append(hit)
            if reversal and selloff:
                rows["combined"].append(hit)
        if ps._equity(k, stocks):
            if cur["amount"] >= 100000:
                if ratio and rnd(ratio) >= 2:
                    rows["volume"].append(item)
                if pct < 0 and (flows.get(k) or 0) > 0:
                    rows["divergence"].append(item)
                if pct < 0 and (sina.get(k) or 0) > 0:
                    rows["divergence_sina"].append(item)
            if (len(prior) == 5 and fmean(r["amount"] for r in prior) >= 50000
                    and upper[day].get(k) and close < upper[day][k]):
                prices = path(days[-20:], quotes, k)
                if prices and k in quotes[days[-21]] and prices[-1] > max(prices[:-1]):
                    rows["highs"].append(item)
        hist = [ohlc[d].get(k) for d in days[-101:]]
        if not all(x and x[3] > 0 and x[4] > 0 for x in hist[-61:]):
            continue
        totals["cross_sample"] += 1
        full = all(x and x[3] > 0 and x[4] > 0 for x in hist)
        totals["bounce_sample"] += full
        closes, _ = ps._adjusted_path(hist if full else hist[-61:])
        old, ma = fmean(closes[-61:-1]), fmean(closes[-60:])
        level = dict(item, yesterday=rnd(closes[-2]), prev_ma=round(old, 3), close=close,
                     ma=round(ma, 3), distance=rnd(100*(close/ma-1)))
        if closes[-2] <= old+1e-8 and close > ma+1e-8:
            totals["cross_up"] += pct > 0
            totals["cross_vol"] += (ratio or 0) >= 1.5
            rows["cross"].append(dict(level, plot=ma_path(days[-len(closes):], closes, hist[-len(closes):], day)))
        if full:
            bounce = pullback(days[-101:], closes, q[2], pct, ratio, ratio1)
            if bounce:
                rows["bounce"].append(dict(level, **bounce,
                    plot=ma_path(days[-101:], closes, hist, bounce["cross_date"])))
    groups = []
    for name, codes in industries.items():
        if name == "未分类":
            continue
        pairs = [amounts[k] for k in codes if k in amounts]
        multiple = sum(v for v, b in pairs)/sum(b for v, b in pairs) if pairs else None
        groups.append(dict(name=name, size=len(codes), volume=rnd(multiple),
                           pct=rnd(fmean(quotes[day][k]["pct_chg"] for k in codes)), flow=net_flow(codes, flows),
                           sina=net_flow(codes, sina)))
    rows["industry_volume"] = groups
    for group, total in (("stock", rows.pop("stocks")), ("industry", groups)):
        for label, sign in (("in", 1), ("out", -1)):
            rows[group+"_"+label] = [r for r in total if (r["flow"] or 0)*sign > 0]
            rows[group+"_"+label+"_sina"] = sorted(
                (r for r in total if (r["sina"] or 0)*sign > 0),
                key=lambda r: (-sign*r["sina"], r.get("ts_code", r["name"])))
    for key, field in dict(cross="volume", bounce="volume", highs="ret5", reversal="retreat",
                           combined="retreat", divergence_sina="sina",
                           selloff="volume", divergence="flow", volume="volume", industry_volume="volume",
                           stock_in="flow", stock_out="flow", industry_in="flow", industry_out="flow").items():
        sign = 1 if key in ("reversal", "combined", "industry_out", "stock_out") else -1
        rows[key].sort(key=lambda r: (r[field] is None, sign*(r[field] or 0), r.get("ts_code", r["name"])))
    totals["sina"] = sum(k in sina for k in quotes[day])
    totals["flows"] = sum(k in flows and flows[k] is not None for k in quotes[day])
    return rows, totals


def factors(days, prices, stocks, basics):
    labels = [("规模", "小市值", "大市值"), ("估值", "低市盈率", "高市盈率"),
              ("净资产", "低市净率", "高市净率"), ("反转", "前期弱势", "前期强势"),
              ("流动性", "低成交", "高成交"), ("动量", "低动量", "高动量"),
              ("波动", "低波动", "高波动"), ("量能", "缩量", "放量")]
    bins = [[] for _ in labels]
    for k, q in prices[days[-1]].items():
        if not ps._equity(k, stocks):
            continue
        basic = basics.get(k, {})
        values = [basic.get(key) for key in ("total_mv", "pe_ttm", "pb")]
        prev = [prices[d].get(k) for d in days[-21:-1]]
        if all(prev[-5:]):
            values += [prod(1+p["pct_chg"]/100 for p in prev[-5:]), fmean(p["amount"] for p in prev[-5:])]
        if all(prev):
            vol = fmean(p["vol"] for p in prev[:-5])
            values += [prod(1+p["pct_chg"]/100 for p in prev), stdev(p["pct_chg"] for p in prev),
                       fmean(p["vol"] for p in prev[-5:])/vol if vol else None]
        for i, value in enumerate(values):
            if value is not None and (i >= 3 or value > 0):
                bins[i].append((value, k, q["pct_chg"]))
    result = []
    for label, sample in zip(labels, bins):
        sample.sort()
        n = len(sample)//5
        if n:
            left, right = [fmean(v[2] for v in group) for group in (sample[:n], sample[-n:])]
            result.append(dict(name=label[0], left=label[1], right=label[2], size=n, a=rnd(left),
                               b=rnd(right), diff=rnd(left-right)))
    return result

def sectors(days, quotes, concepts, upper, flows, sina=None):
    if not concepts:
        return {}, {}
    day = days[-1]
    ranked, _ = daily_leaders._rank(days, quotes, concepts, upper[day])
    means = {d: fmean(q["pct_chg"] for q in quotes[d].values()) for d in days[-5:]}
    rows = []
    for r in ranked.values():
        codes = r["stocks"]
        pct = []
        for d in days[-5:]:
            moves = [quotes[d][k]["pct_chg"] for k in codes if k in quotes[d]]
            pct.append(fmean(moves) if moves else None)
        if None in pct:
            continue
        excess = [p-b for p, b in zip(pct, means.values())]
        members = sorted(codes, key=lambda k: -quotes[day][k]["amount"])
        names = concepts[r["code"]]["members"]
        rows.append(dict(name=r["name"], code=r["code"], size=len(codes), pct=pct[-1], prev=pct[-2],
                         score=rnd(r["score"]), breadth=rnd(r["up_pct"]), ret5=rnd(r["return5"]),
                         volume=rnd(r["volume_ratio"]), boards=r["limit_count"], flow=net_flow(codes, flows),
                         sina=net_flow(codes, sina or {}), amount=rnd(sum(quotes[day][k]["amount"] for k in codes)/100000),
                         busiest=names[members[0]], leaders="、".join(names[k] for k in members[:3]),
                         leader=names[max(codes, key=lambda k: quotes[day][k]["pct_chg"])],
                         excess=list(map(rnd, excess)), wins=sum(v > 0 for v in excess)))
    for key in ("prev", "pct"):
        for i, r in enumerate(sorted(rows, key=lambda x: -x[key]), 1):
            r["shift"] = i if key == "prev" else r["shift"] - i
    for r in rows:
        del r["prev"]
        r["pct"] = rnd(r["pct"])
        r["state"] = ("持续强势" if r["wins"] >= 4 else "新转强" if r["excess"][-2] <= 0 else "延续")
        if r["excess"][-1] <= 0:
            r["state"] = "回落"
    strong = [r for r in rows if r["pct"] > 0 and r["breadth"] >= 50]
    ordered = sorted(rows, key=lambda r: -r["pct"])
    rotation = sorted(ordered, key=lambda r: (-r["wins"], -r["excess"][-1]))
    persistent = sorted((r for r in rotation if r["state"] == "持续强势"),
                        key=lambda r: -r["excess"][-1])
    rising = sorted((r for r in rotation if r["state"] == "新转强" and r["shift"] > 0 and r["wins"] >= 3),
                    key=lambda r: (-r["shift"], -r["excess"][-1]))
    top = {r["name"]: ranked[r["code"]]["stocks"] for r in strong[:5]}
    return dict(topics=strong, strongest=ordered, weakest=ordered[::-1], rotation=rotation,
                focus_rotation=persistent[:2]+rising[:4], rising=rising), top


def market_return(horizon, ohlc):
    return fmean((prod(ohlc[t][k][3]/ohlc[t][k][4] for t in horizon)-1)*100
                 for k in ohlc[horizon[-1]] if all(k in ohlc[t] and ohlc[t][k][4] for t in horizon))


def outcome(codes, horizon, ohlc, upper, market=None):
    def change(k):
        quotes = [ohlc[d].get(k) for d in horizon]
        if all(q and q[4] and q[3] for q in quotes):
            return 100 * (prod(q[3]/q[4] for q in quotes)-1)
    if market is None:
        market = market_return(horizon, ohlc)
    returns, opened = [], []
    first = horizon[0]
    for k in codes:
        value = change(k)
        if value is None:
            continue
        returns.append(value)
        q = ohlc[first][k]
        if upper[first].get(k) and 0 < q[0] < upper[first][k]:
            opened.append(((1+value/100)*q[4]/q[0]-1)*100)
    gains, losses = [v for v in returns if v > 1e-8], [-v for v in returns if v < -1e-8]
    return dict(count=len(returns), up=len(gains), mean=rnd(fmean(returns)) if returns else None,
                median=rnd(median(returns)) if returns else None, benchmark=rnd(market),
                excess=rnd(fmean(returns)-market) if returns else None, tradable=len(opened),
                open_mean=rnd(fmean(opened)) if opened else None,
                payoff=rnd(fmean(gains)/fmean(losses)) if gains and losses else None)


def reviews(days, ohlc, volumes, upper, stocks, runs, ps_today, top, history):
    def ids(signals):
        return {"稳步上涨": [r["ts_code"] for r in signals["steady"]["items"]],
                "收盘突破": [r["ts_code"] for r in signals["resistance"]["items"] if r["status"] == "close"]}
    archive = {d: history[d] for d in days[-20:-1] if history and d in history}
    archive[days[-1]] = {"groups": ids(ps_today), "topics": top}
    review, rotation = [], []
    for n in (1, 3, 5):
        d, after = days[-n-1], days[-n:]
        market = market_return(after, ohlc)
        stored = archive.get(d, {}).get("groups")
        groups = stored or ids(ps.build(days[:-n], ohlc, volumes, upper, stocks))
        for label, codes in {**groups, "涨停": list(runs[d])}.items():
            review.append(dict(name=label, date=d, horizon=n, archived=bool(stored) or label == "涨停",
                               **outcome(codes, after, ohlc, upper, market)))
    # Past memberships are frozen as observed. Do not project today's themes onto those dates.
    for i, d in enumerate(days[-20:-1]):
        past = archive.get(d)
        if not past or not past.get("topics"):
            continue
        tail = days[-20:][i+1:]
        benchmarks = {n: market_return(tail[:n], ohlc) for n in (1, 3, 5) if len(tail) >= n}
        for name, codes in past["topics"].items():
            info = dict(name=name, date=d)
            for n in (1, 3, 5):
                if len(tail) >= n:
                    info["day"+str(n)] = outcome(codes, tail[:n], ohlc, upper, benchmarks[n])["excess"]
            rotation.append(info)
    return archive, review, sorted(rotation, key=lambda r: r["date"], reverse=True)


def ladder(days, ohlc, quotes, stocks, runs, upper, lower, pools, flows, *, sina=None, east=None, lower_history=None):
    day, prev = days[-1], days[-2]
    market = ohlc[day]
    seals = runs[day]
    events = {r["ts_code"]: r for r in pools["涨停池"] if r["trade_date"] == day}
    def row(k):
        st = stocks.get(k, {})
        r = events.get(k, {})
        source = (east or {}).get(k, {})
        ths_first = (r.get("first_lu_time") or "")[-8:-3]
        vols = [quotes[d][k]["vol"] for d in days[-6:-1] if k in quotes[d]]
        base = fmean(vols) if len(vols) == 5 else None
        return dict(ts_code=k, name=st.get("name") or k, industry=st.get("industry"),
                    pct=rnd(quotes[day][k]["pct_chg"]), boards=seals.get(k, 0),
                    first=source.get("first") or ths_first, opens=source.get("opens", r.get("open_num")),
                    east_opens=source.get("opens"), ths_opens=r.get("open_num"), ths_first=ths_first,
                    amount=rnd(quotes[day][k]["amount"]/100000),
                    volume=rnd(quotes[day][k]["vol"]/base) if base else None,
                    previous=runs[prev].get(k, 0), flow=rnd(flows.get(k)), sina=rnd((sina or {}).get(k)))
    ups = sorted((row(k) for k in seals), key=lambda r: (-r["boards"], r["first"] or "99", r["ts_code"]))
    broken, downs = [], []
    for k, q in market.items():
        if upper[day].get(k) and q[1] >= upper[day][k] > q[3]:
            broken.append(row(k))
        if lower.get(k) and q[3] == lower[k]:
            downs.append(row(k))
    yesterday = [row(k) for k in runs[prev] if k in market]
    promotions = []
    for h in (1, 2, 3):
        group = [r for r in yesterday if r["previous"] == h]
        promotions.append([sum(r["boards"] == h+1 for r in group), len(group)])
    def score_for(d):
        floor = lower if d == day else (lower_history or {}).get(d)
        if not floor or d not in runs:
            return None
        board = ohlc[d]
        n = len(runs[d])
        n_down = sum(q[3] == floor.get(k) for k, q in board.items())
        return round(65*sum(q[3] > q[4] for q in board.values())/len(board) +
                     35*(n+5)/(n+n_down+10))
    trend = [dict(date=d, score=score_for(d)) for d in days[-20:]]
    score, before = trend[-1]["score"], trend[-2]["score"]
    promoted = sum(r["boards"] > 1 for r in yesterday)
    stats = dict(score=score, first=sum(r["boards"] == 1 for r in ups), height=max(seals.values(), default=0),
                 sentiment=["低迷", "偏冷", "分化", "偏暖", "活跃"][sum(score >= t for t in (25, 42, 58, 75))],
                 seal_rate=rnd(100*len(ups)/(len(ups)+len(broken))) if ups or broken else None,
                 promotions=promotions, trend=trend, change=score-before if before is not None else None,
                 promoted=promoted, eligible=len(yesterday),
                 promotion=rnd(100*promoted/len(yesterday)) if yesterday else None)
    return dict(sealed=ups, broken=sorted(broken, key=lambda r: -r["pct"]),
                down=sorted(downs, key=lambda r: r["pct"]),
                previous=sorted(yesterday, key=lambda r: (-r["previous"], -r["pct"]))), stats


def build(days, ohlc, quotes, stocks, upper, lower, runs, pools, money, concepts, signals, feeds, history, *,
          sina=None, east=None, lower_history=None):
    day = days[-1]
    flows = {k: v["net_amount"]/10000 for k, v in money.items() if v.get("net_amount") is not None}
    tables, counts = screens(days, ohlc, quotes, stocks, upper, flows, sina)
    sector_rows, top = sectors(days, quotes, concepts, upper, flows, sina)
    tables.update(sector_rows)
    event_rows, sentiment = ladder(days, ohlc, quotes, stocks, runs, upper, lower, pools, flows,
                                   sina=sina, east=east, lower_history=lower_history)
    tables.update(event_rows)
    all_codes = [k for codes in top.values() for k in codes]
    counts.update(themes=len(concepts), ranked=len(tables.get("strongest", [])), unique=len(set(all_codes)), appearances=len(all_codes), limit_unique=len(set(all_codes) & runs[day].keys()),
                  limit_appearances=sum(k in runs[day] for k in all_codes))
    volumes = {d: {k: q["vol"] for k, q in quotes[d].items()} for d in days[-11:]}
    archive, review, rotation = reviews(days, ohlc, volumes, upper, stocks, runs, signals, top, history)
    tags = defaultdict(list)
    for name, codes in top.items():
        for k in codes:
            tags[k].append(name)
    steady = []
    for item in signals["steady"]["items"]:
        k = item["ts_code"]
        win = max(item["windows"], key=lambda w: w["days"])
        prices = path(days[-win["days"]:], quotes, k)
        steady.append(dict(ts_code=k, name=item["name"], pct=item["pct_today"], streak=item["streak"],
                           theme="、".join(tags[k]), industry=item["industry"], **win,
                           spark=[rnd((p-1)*100) for p in prices]))
    steady.sort(key=lambda r: (not r["theme"], r["streak"] < 5,
                               -r["up_days"] if r["theme"] else -r["streak"], -r["return_pct"]))
    tables.update(steady=steady, aligned=[r for r in steady if r["theme"]],
                  streak=[r for r in steady if r["streak"] >= 5])
    counts["both"] = sum(r["streak"] >= 5 for r in tables["aligned"])
    dates = days[-91:]
    full = ps._resistance(days, ohlc, volumes, stocks, include_st=True)
    counts["pressure_sample"] = full["scanned"]
    tables["breakout"], tables["failed"] = [], []
    for item in full["items"]:
        k = item["ts_code"]
        group = tables["breakout" if item["status"] == "close" else "failed"]
        row = dict(item, pct=item["pct_today"], theme="、".join(tags[k]))
        if len(group) < 50:
            row["line"] = [rnd(p) for p in ps._adjusted_path([ohlc[d][k] for d in dates])[0]]
            row["vols"] = [round(quotes[d][k]["vol"]) for d in days[-20:]]
        group.append(row)
    order = [r["name"] for r in sorted(tables.get("strongest", []), key=lambda r: -r["score"])]
    order.extend(sorted({v["name"] for v in concepts.values()} - set(order)))
    tag_stocks(tables, concepts, order)
    factors_today = factors(days, quotes, stocks, feeds.pop("basics", {}))
    return dict(date=day, dates=dates, stats=counts, sentiment=sentiment, today=breadth(days, quotes),
                prior=breadth(days[:-1], quotes), factors=factors_today, feeds=feeds,
                review=review, followups=rotation, archive=archive,
                tables={k: dict(count=len(v), rows=v if k in ("sealed", "broken", "down", "previous", "cross", "bounce")
                                else v[:50]) for k, v in tables.items()})
