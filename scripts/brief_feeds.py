"""Date-matched supporting markets for the closing brief. All secondary feeds are optional."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import json
from math import erf, exp, isfinite, log, sqrt
import re
from statistics import fmean, stdev
from urllib.request import Request, urlopen

CN = timezone(timedelta(hours=8))
INDEX = {"000001.SH": "上证指数", "399001.SZ": "深证成指", "399006.SZ": "创业板指",
         "000300.SH": "沪深300", "000852.SH": "中证1000", "000688.SH": "科创50",
         "000905.SH": "中证500", "899050.BJ": "北证50", "000016.SH": "上证50"}
UNDERLYING = {"IF": "000300.SH", "IH": "000016.SH", "IC": "000905.SH", "IM": "000852.SH"}
OPTIONS = {"IO": "IF", "HO": "IH", "MO": "IM"}


def optional(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except (KeyError, ValueError, TypeError, IndexError, ArithmeticError, OSError) as error:
        print(f"速读补充数据暂缺 {fn.__name__} {type(error).__name__}", flush=True)


def minute_json(url):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=9) as response:
        return json.load(response)


def minutes(rows, day):
    source = next((r for r in rows if r["date"] == day), None)
    if not source:
        return
    line = {t: float(p) for t, p, *_ in (s.split() for s in source["data"]) if float(p) > 0}
    if not line or "1500" not in line:
        return
    end = max(line)
    last = line[end]
    low, high = min(line, key=line.get), max(line, key=line.get)
    return dict(prices=[round(line[t], 3) for t in sorted(line)], low=[low, line[low]], high=[high, line[high]],
                last30=round(100*(line["1500"]/line["1430"]-1), 2) if "1430" in line else None,
                after=round(100*(last/line["1500"]-1), 2) if end > "1500" else None,
                at=end, price=last, pct=round(100*(last/float(source["prec"])-1), 2) if source.get("prec") else None)


def intraday(symbol, day):
    payload = minute_json("https://web.ifzq.gtimg.cn/appstock/app/day/query?code=" + symbol)
    return minutes(payload["data"][symbol]["data"], day)


def foreign_future(symbol, name, day):
    result = minute_json("https://query1.finance.yahoo.com/v8/finance/chart/" + symbol + "%3DF?interval=5m&range=5d")
    bars = result["chart"]["result"][0]
    times = [datetime.fromtimestamp(t, CN).strftime("%Y%m%d%H%M") for t in bars["timestamp"]]
    line = {t[-4:]: v for t, v in zip(times, bars["indicators"]["quote"][0]["open"])
            if t[:8] == day and "1500" <= t[-4:] <= "1730" and v and v > 0}
    if "1500" in line and max(line) >= "1700":
        end = max(line)
        return dict(name=name, at=end, price=round(line[end], 2), pct=None,
                    after=round(100*(line[end]/line["1500"]-1), 2), source="Yahoo Finance")


def option_price(forward, strike, term, sigma, cp):
    s = sigma * sqrt(term)
    d = log(forward/strike)/s + s/2
    def normal(x):
        return (1+erf(x/sqrt(2)))/2
    return exp(-.015*term) * cp * (forward*normal(cp*d) - strike*normal(cp*(d-s)))


def implied(price, forward, strike, term, cp):
    if not price or price <= 0 or min(forward, strike, term) <= 0:
        return
    lo, hi = .00001, 5.
    if not option_price(forward, strike, term, lo, cp) < price < option_price(forward, strike, term, hi, cp):
        return
    for _ in range(45):
        mid = (lo+hi)/2
        if option_price(forward, strike, term, mid, cp) < price:
            lo = mid
        else:
            hi = mid
    return 100*(lo+hi)/2


def option_months(rows, futures, dates, today):
    chains = {}
    for r in rows:
        match = re.fullmatch(r"(IO|HO|MO)(\d{4})-([CP])-(\d+(?:\.\d+)?)\.CFX", r["ts_code"])
        if not match:
            continue
        kind, month, side, strike = match.groups()
        chains.setdefault(kind+month, {}).setdefault(float(strike), {})[side] = r
    result = {}
    for contract, book in chains.items():
        fut = OPTIONS[contract[:2]] + contract[2:]
        if fut not in futures or fut not in dates:
            continue
        days = (dates[fut]-today).days
        if days < 7:
            continue
        t = days/365
        pairs = {k: (s["C"]["close"], s["P"]["close"]) for k, s in book.items()
                 if all(s.get(side, {}).get("close") for side in ("C", "P"))}
        if not pairs:
            continue
        strike = min(pairs, key=lambda k: abs(pairs[k][0]-pairs[k][1]))
        call, put = pairs[strike]
        forward = strike + exp(.015*t)*(call-put)
        def iv(cp, ratio):
            k = min(pairs, key=lambda x: abs(x-forward*ratio))
            return implied(pairs[k][0 if cp == 1 else 1], forward, k, t, cp)
        atm = [iv(1, 1), iv(-1, 1)]
        if None in atm:
            continue
        low, high = iv(-1, .95), iv(1, 1.05)
        def pcr(field):
            calls, puts = [sum(s.get(side, {}).get(field) or 0 for s in book.values()) for side in ("C", "P")]
            return round(puts/calls, 2) if calls else None
        result[contract] = dict(name=contract, days=days, strike=min(pairs, key=lambda k: abs(k-forward)),
                                iv=fmean(atm), skew=round(low-high, 2) if low and high else None,
                                vol_pcr=pcr("vol"), oi_pcr=pcr("oi"))
    return result


def derivatives(series, day, previous, basic, futures, options, yesterday):
    date = lambda s: datetime.strptime(s, "%Y%m%d").date()
    dates = {r["ts_code"].split(".")[0]: date(r["delist_date"]) for r in basic if r.get("delist_date")}
    contracts = {r["ts_code"].split(".")[0]: r for r in futures if r["trade_date"] == day and r["close"]
                 and re.fullmatch(r"(IF|IC|IH|IM)\d{4}\.CFX", r["ts_code"])}
    basis, opts = [], []
    for kind, code in UNDERLYING.items():
        index = series.get(code)
        if not index or index[-1]["trade_date"] != day or len(index)<2:
            continue
        spot = index[-1]["close"]
        for name, r in sorted(contracts.items()):
            if not name.startswith(kind) or name not in dates:
                continue
            days = (dates[name]-date(day)).days
            if days < 0:
                continue
            diff = r["close"]-spot
            pct = diff/spot*100
            change = diff - (r["pre_close"]-index[-2]["close"]) if r.get("pre_close") and index[-2]["trade_date"] == previous else None
            basis.append(dict(name=name, index=INDEX[code], spot=round(spot, 2), close=r["close"],
                              basis=round(diff, 2), pct=round(pct, 2), days=days,
                              change=round(change, 2) if change is not None else None,
                              annual=round(pct*365/days, 2) if days>=7 else None,
                              oi=r["oi"], oi_change=r["oi_chg"]))
    now = option_months(options, contracts, dates, date(day))
    prev = option_months(yesterday, contracts, dates, date(previous))
    for kind, fut in OPTIONS.items():
        index = series.get(UNDERLYING[fut], [])
        if not index or index[-1]["trade_date"] != day or len(index)<21:
            continue
        prices = [r["close"] for r in index[-21:]]
        rv = stdev(log(b/a) for a, b in zip(prices, prices[1:]))*sqrt(252)*100
        for name in sorted(k for k in now if k.startswith(kind))[:2]:
            row = now[name]
            opts.append(dict(row, iv=round(row["iv"], 2), rv=round(rv, 2), gap=round(row["iv"]-rv, 2),
                             change=round(row["iv"]-prev[name]["iv"], 2) if name in prev else None))
    return basis, opts

def pressure_volumes(read, token, brief):
    """Request the older volume bars only for charted stocks. Keep recent bars on feed failure."""
    dates = brief["dates"]
    def history(row):
        series = optional(read, token, "daily", "ts_code,trade_date,vol", ts_code=row["ts_code"],
                          start_date=dates[0], end_date=dates[-1]) or []
        volumes = {x["trade_date"]: x["vol"] for x in series if x["ts_code"] == row["ts_code"]}
        if all(volumes.get(d) is not None for d in dates):
            row["vols"] = [round(volumes[d]) for d in dates]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(history, [r for k in ("breakout", "failed") for r in brief["tables"][k]["rows"]]))


def fetch(read, token, days, existing):
    day, previous = days[-1], days[-2]
    iso = datetime.strptime(day, "%Y%m%d").date().isoformat()
    def query(ep, fields, **kw):
        return optional(read, token, ep, fields, **kw) or []
    def stock_index(code):
        data = existing.get(code) or query("index_daily", "ts_code,trade_date,close,pct_chg",
                                           ts_code=code, start_date=days[-32], end_date=day)
        series = sorted((q for q in data if q["close"] and q["trade_date"] <= day), key=lambda q: q["trade_date"])
        if len(series)<22 or [q["trade_date"] for q in series[-22:]] != days[-22:]:
            return [], None
        symbol = code[-2:].lower()+code[:6]
        minute = optional(intraday, symbol, day)
        last = series[-1]
        if minute and abs(minute["price"]-last["close"])>.05:
            minute = None
        return series, dict(name=INDEX[code], close=round(last["close"], 2), pct=round(last["pct_chg"], 2),
                            ret5=round(100*(last["close"]/series[-6]["close"]-1), 2),
                            ret20=round(100*(last["close"]/series[-21]["close"]-1), 2),
                            spark=[round(r["close"], 2) for r in series[-22:]], minute=minute)
    def cross(pair):
        code, name = pair
        if code.startswith("hk"):
            data = optional(intraday, code, day)
            if data and data["at"] >= "1600":
                return dict(name=name, source="腾讯", **{k: data[k] for k in ("at", "price", "after", "pct")})
        else:
            return optional(foreign_future, code, name, day)
    overseas = [("hkHSI", "恒生指数"), ("hkHSTECH", "恒生科技"), ("hkHSCEI", "国企指数"),
                ("ES", "标普500期货"), ("NQ", "纳指100期货"), ("YM", "道指期货")]
    with ThreadPoolExecutor(max_workers=4) as pool:
        indexes = dict(zip(INDEX, pool.map(stock_index, INDEX)))
        foreign = [r for r in pool.map(cross, overseas) if r]
    series = {k: v[0] for k, v in indexes.items()}
    basics = query("daily_basic", "ts_code,trade_date,pe_ttm,pb,total_mv", trade_date=previous)
    basic = query("fut_basic", "ts_code,delist_date", exchange="CFFEX", fut_type="1")
    futures = query("fut_daily", "ts_code,trade_date,close,oi,pre_close,oi_chg", trade_date=day, exchange="CFFEX")
    chains = [[r for r in query("opt_daily", "ts_code,trade_date,close,vol,oi", trade_date=d, exchange="CFFEX")
               if r["trade_date"] == d] for d in (day, previous)]
    basis, options = optional(derivatives, series, day, previous, basic, futures, *chains) or ([], [])
    articles = query("major_news", "pub_time,title,src,url", src="新浪财经",
                     start_date=iso+" 00:00:00", end_date=iso+" 17:30:00")
    news = []
    for r in articles:
        title = r.get("title") or ""
        if (not (r.get("pub_time") or "").startswith(iso) or not (r.get("url") or "").startswith("https://")
                or not re.search(r"央行|证监会|国务院|财政部|发改委|工信部|商务部|政策|产业|A股|沪指|涨停|收盘|科创板|ETF|港股|交易所", title)):
            continue
        tag = "政策" if re.search(r"央行|证监会|国务院|财政部|发改委|工信部|商务部|政策", title) else "市场"
        news.append(dict(name=title, time=r["pub_time"][11:16], source=r["src"], href=r["url"], tag=tag))
    return dict(indices=[v[1] for v in indexes.values() if v[1]], foreign=foreign, basis=basis,
                options=options, news=sorted(news, key=lambda r: r["time"], reverse=True)[:50],
                basics={r["ts_code"]: r for r in basics if r["trade_date"] == previous})


def sina_values(rows, quotes, *, tolerance=0):
    """Instantaneous feeds have no date. Validate closes before taking r0_net, in yuan."""
    values = {}
    for row in rows:
        symbol = str(row.get("symbol", ""))
        code = symbol[2:] + "." + symbol[:2].upper()
        if code not in quotes:
            continue
        try:
            amount = float(row["r0_net"])
            price = float(row["trade"])
        except (TypeError, KeyError, ValueError):
            continue
        if isfinite(amount) and abs(price - quotes[code]["close"]) <= max(.005, tolerance*quotes[code]["close"]):
            values[code] = amount / 1e8
    return values


def sina_daily(day, quotes):
    # Hold back the entire undated list if the index stamp or broad price match fails.
    ref = "https://vip.stock.finance.sina.com.cn/moneyflow/"
    base = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow."
    def get(url):
        req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": ref})
        try:
            with urlopen(req, timeout=15) as response:
                return response.read()
        except TimeoutError:
            with urlopen(req, timeout=15) as response:
                return response.read()
    iso = datetime.strptime(day, "%Y%m%d").date().isoformat()
    stamp = get("https://hq.sinajs.cn/list=sh000001,sz399001").decode("gb18030")
    if len(re.findall(r"," + iso + r",(?:1[5-9]|2[0-3]):\d\d:\d\d,", stamp)) < 2:
        return {}
    count = int(json.loads(get(base + "ssc_bkzj_ssggzj?bankuai=&shichang=")))
    if not (len(quotes)*.8 <= count <= 20000):
        return {}
    def fetch(page):
        url = base + "ssl_bkzj_ssggzj?page=%d&num=1000&sort=symbol&asc=1&bankuai=&shichang=" % page
        return json.loads(get(url))
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = [r for batch in pool.map(fetch, range(1, (count+999)//1000 + 1)) for r in batch]
    # The indicative price can predate the closing auction. Require a broad match
    # as well as exact prices across a large subset before tolerating small gaps.
    matched = sina_values(rows, quotes, tolerance=.01)
    if len(matched) < .9 * len(quotes) or len(sina_values(rows, quotes)) < .4 * len(quotes):
        return {}
    return matched


def east_seals(pool, quotes, sealed):
    # qdate may be the current server day even for a dated past query.
    by_number = {k[:6]: k for k in sealed}
    result = {}
    for item in pool:
        k = by_number.get(item.get("c"))
        if not k or not item.get("p") or abs(item["p"]/1000-quotes[k]["close"]) > .005:
            continue
        first = str(item.get("fbt") or "").zfill(6)
        n = item.get("zbc")
        if len(first) == 6 and first.isdigit() and "092500" <= first <= "150000" and isinstance(n, int) and n >= 0:
            result[k] = dict(first=first[:2]+":"+first[2:4], opens=n)
    return result


def east_pool(day, quotes, sealed):
    url = ("https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989"
           "&dpt=wz.ztzt&Pageindex=0&pagesize=1000&sort=fbt%3Aasc&date=" + day)
    req = Request(url, headers={"Referer": "https://data.eastmoney.com/", "User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=14) as response:
        rows = json.load(response)["data"]["pool"]
    matched = east_seals(rows, quotes, sealed)
    return matched if rows and len(matched) >= .9*len(rows) else {}
