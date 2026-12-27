"""Date-matched supporting markets for the closing brief. All secondary feeds are optional."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from html import unescape
from http.client import HTTPException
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
    except (KeyError, ValueError, TypeError, IndexError, ArithmeticError, OSError, HTTPException) as error:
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


def us_quote(ticks, daily, day):
    """A Beijing afternoon snapshot. Do not use the latest quote for a different day."""
    def bars(data, field):
        if not data:
            return {}
        values = data["indicators"]["quote"][0][field]
        return {datetime.fromtimestamp(t, CN).strftime("%Y%m%d%H%M"): v
                for t, v in zip(data["timestamp"], values) if v and v > 0}

    line = {t[8:]: v for t, v in bars(ticks, "open").items() if t[:8] == day and "1500" <= t[8:] <= "1730"}
    if not line or max(line) < "1700":
        return
    end = max(line)
    price = line[end]
    # Contract-specific daily close. Continuous futures can change contracts over a weekend.
    prev = max(((t, v) for t, v in bars(daily, "close").items() if t[:8] < day), default=None)
    return dict(at=end, price=round(price, 2),
                after=round(100*(price/line["1500"]-1), 2) if "1500" in line else None,
                pct=round(100*(price/prev[1]-1), 2) if prev else None,
                ref_date=prev[0][:8] if prev else None)


def foreign_future(symbol, day):
    def chart(code, period):
        url = "https://query1.finance.yahoo.com/v8/finance/chart/"+code+"?interval="+period
        return minute_json(url)["chart"]["result"][0]
    active = chart(symbol+"%3DF", "5m&range=5d")
    month = re.search(r"\b(Mar|Jun|Sep|Dec) (\d\d)$", active["meta"].get("shortName", ""))
    if not month:
        return
    letter = {"Mar":"H", "Jun":"M", "Sep":"U", "Dec":"Z"}[month[1]]
    contract = symbol+letter+month[2]
    code = contract+(".CBT" if symbol == "YM" else ".CME")
    ticks = chart(code, "5m&range=5d")
    daily = optional(chart, code, "1d&range=1mo") or {}
    if ticks["meta"]["symbol"] != code or (daily and daily["meta"]["symbol"] != code):
        return
    row = us_quote(ticks, daily, day)
    if row:
        return dict(row, contract=contract, status="延时行情", source="Yahoo Finance",
                    href="https://finance.yahoo.com/quote/"+code+"/")


ETNET = "https://www.etnet.com.hk/www/tc/futures/index.php"


def hsi_night(html, day):
    # The night card may still show the previous session even though the page has refreshed.
    text = " ".join(unescape(re.sub("<[^>]*>", " ", html)).replace(",", "").split())
    stamp = re.search(r"期貨之報價為即時更新[：:]\s*(\d{2}/\d{2}/\d{4}) (\d\d):(\d\d)", text)
    if not stamp or datetime.strptime(stamp[1], "%d/%m/%Y").strftime("%Y%m%d") != day or stamp[2] < "17":
        return
    m = re.search(r"恒生指數期貨\((\d\d)/(\d{4})\)\s+夜市\s+([\d.]+).{0,220}?前收市[:：]\s*([\d.]+)", text)
    if not m:
        return
    regular = re.search(r"恒生指數期貨\("+m[1]+"/"+m[2]+r"\)\s+(?:日市\s+)?([\d.]+)", text[:m.start()])
    price, ref = float(m[3]), float(m[4])
    if not regular or ref <= 0 or price <= 0 or float(regular[1]) != ref:
        return
    return dict(contract="HSI"+m[2][-2:]+m[1], at=stamp[2]+stamp[3], price=price,
                pct=round(100*(price/ref-1), 2), after=None, status="夜市", source="经济通", href=ETNET)


def night_session(day):
    req = Request(ETNET, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=12) as response:
        return hsi_night(response.read().decode("utf8"), day)


def cross_markets(day, query):
    def closed(api):
        cal = query(api, "cal_date,is_open", start_date=day, end_date=day)
        return any(r.get("cal_date") == day and str(r.get("is_open")) == "0" for r in cal)
    hk_closed, us_closed = closed("hk_tradecal"), closed("us_tradecal")
    markets = [("hkHSI", "恒生指数"), ("hkHSTECH", "恒生科技"), ("hkHSCEI", "国企指数"),
               ("HSI", "恒指期货"), ("ES", "标普500期货"), ("NQ", "纳指100期货"), ("YM", "道指期货")]

    def read(pair):
        code, name = pair
        if code.startswith("hk"):
            source, href = "腾讯", "https://gu.qq.com/"+code
            data = None if hk_closed else optional(intraday, code, day)
            if data and data["at"] >= "1600":
                return dict(name=name, source=source, href=href, status="已收盘",
                            **{k:data[k] for k in ("at","price","after","pct")})
            status = "休市" if hk_closed else "报价暂缺"
        elif code == "HSI":
            source, href = "经济通", ETNET
            data = None if hk_closed else optional(night_session, day)
            if data:
                return dict(name=name, **data)
            status = "休市" if hk_closed else "夜市暂缺"
        else:
            source, href = "Yahoo Finance", "https://finance.yahoo.com/quote/"+code+"%3DF/"
            data = optional(foreign_future, code, day)
            if data:
                return dict(name=name, **data)
            # The US equity calendar alone cannot establish the futures trading schedule.
            status = "现货休市" if us_closed else "报价暂缺"
        return dict(name=name, status=status, source=source, href=href, price=None, at=None, pct=None, after=None)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(read, markets))


def keep_same_day(new, old):
    """A delayed retry can run after the night session has disappeared from the source."""
    if not new.get("date") or new["date"] != old.get("date"):
        return
    feeds, previous = new["feeds"], old.get("feeds", {})
    known = {r["name"]: r for r in previous.get("foreign", []) if r.get("price") is not None}
    for i, row in enumerate(feeds["foreign"]):
        past = known.get(row["name"])
        if past and row.get("price") is None and row.get("status") != "休市":
            feeds["foreign"][i] = past
    if not feeds["east_news"] and previous.get("east_news"):
        feeds["east_news"] = previous["east_news"]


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

def derivative_summary(basis, options):
    """Compare like contracts, distinguishing a narrower discount from a sign reversal."""
    def first(rows):
        groups = {}
        for row in sorted(rows, key=lambda r: r["name"][2:]):
            groups.setdefault(row["name"][:2], row)
        return list(groups.values())

    front = first(basis)
    summary, moves = [], {}
    if front:
        n = sum(r["basis"] < 0 for r in front)
        summary.append(f"{len(front)}个近月期指均贴水。" if n == len(front) and n > 1
                       else f"{len(front)}个近月期指中有{n}个贴水。")
    for r in front:
        new, change = r["basis"], r.get("change")
        if change is None:
            continue
        old = round(new-change, 2)
        state = lambda x: "升水" if x > 0 else "贴水" if x < 0 else "平价"
        if state(old) != state(new):
            text = "由"+state(old)+"转"+state(new)
        elif not change:
            text = "基差不变"
        else:
            text = state(new)+("收窄" if abs(new) < abs(old) else "扩大")
        moves.setdefault(text, []).append(r["index"])
    if moves:
        summary.append("，".join("、".join(labels)+key for key, labels in moves.items())+"。")
    iv = [r for r in first(options) if r.get("change") is not None]
    if iv:
        up, down = [sum(sign*r["change"] > 0 for r in iv) for sign in (1,-1)]
        if len(iv) == 3 and 3 in (up, down):
            summary.append("三类近月平值 IV 均"+("回落" if down else "上升")+"。")
        else:
            parts = [f"{n}类{label}" for n, label in ((up, "上升"), (down, "回落"), (len(iv)-up-down, "持平")) if n]
            summary.append("近月平值 IV "+"、".join(parts)+"。")
        largest = max(abs(r["change"]) for r in iv)
        if largest:
            winners = "、".join(f"{r['name']} {'上升' if r['change']>0 else '下降'} {largest:.2f} 个波动率点"
                               for r in iv if abs(r["change"]) == largest)
            summary.append(winners+("，变化最大。" if len(iv)>1 else "。"))
    return "".join(summary) or "当日可比数据暂缺。"


def east_news(rows, day):
    """Filter by published time, not the date embedded in a URL or the time of scraping."""
    iso = datetime.strptime(day, "%Y%m%d").date().isoformat()
    policy = re.compile(r"国务院|证监会|央行|人民银行|财政|国资委|发改委|工信部|商务部|外交部|政策|立法|制裁|监管|出口管制|税率|货币政策")
    close = re.compile(r"涨停复盘|A股三大指数|A股收评|A股收盘|收盘综述|沪指收")
    macro = re.compile(r"全球央行|利率|加息|降息|降准|货币政策|流动性|稳市|平准基金|宏观")
    sector = re.compile(r"半导体|芯片|算力|人工智能|机器人|航天|光伏|存储|消费|能源|电池|有色|地产|英伟达|ETF|科创|新股|港股|投资额|产业|产能|订单|股票|股市|指数|涨停|A股|沪指|创业板|AI|DRAM|GPU")
    groups = {"市场":[], "政策":[]}
    seen = set()
    for r in sorted(rows, key=lambda x:x.get("showTime") or "", reverse=True):
        stamp = r.get("showTime") or ""
        title = " ".join(unescape(r.get("title") or "").split())
        href = r.get("uniqueUrl") or ""
        if not (iso+" 00:00:00" <= stamp <= iso+" 17:30:00" and
                re.fullmatch(r"https://[a-z0-9-]+\.eastmoney\.com/a/\d+\.html", href)):
            continue
        if not title or href in seen or title in seen or re.search(r"广告|推广|抽奖|直播预告", title):
            continue
        tag = "政策" if policy.search(title) and not re.search("全球央行|海外央行", title) else "市场"
        priority = 1 if sector.search(title) else 0
        if macro.search(title):
            priority = 2
        if (sector.search(title) and re.search("投资额|投产|扩产|布局|签约|研发中心|获批收购", title)
                and not re.search("机构调研|龙虎榜|概念股", title)):
            priority = 3
        if re.search("全球央行|利率决议|降准|货币政策", title):
            priority = 4
        if close.search(title):
            priority = 5
        if not priority and tag == "市场":
            continue
        seen.update((title, href))
        groups[tag].append((priority if tag=="市场" else int(bool(re.search("财政|国常会|商务部|立法|制裁|央行|国务院|证监会发布",title))),
                            dict(name=title, time=stamp[11:16], tag=tag, source="东方财富", href=href)))
    def ranked(tag):
        return [item for _,item in sorted(groups[tag], key=lambda x:-x[0])]
    # Reserve room for industry developments even on days full of monetary policy stories.
    market, rules = ranked("市场"), ranked("政策")
    featured = [r for r in market if close.search(r["name"])][:2]
    featured += [r for r in market if macro.search(r["name"]) and r not in featured][:1]
    featured += [r for r in market if not macro.search(r["name"]) and r not in featured][:5-len(featured)]
    lead = featured+rules[:3]
    return (lead+[r for r in market+rules if r not in lead])[:50]


def east_headlines(day):
    url = ("https://np-listapi.eastmoney.com/comm/web/getNewsByColumns?client=web&biz=web_news_col"
           "&column=345&order=1&needInteractData=0&page_index={}&page_size=200&req_trace=finance"
           "&fields=code,showTime,title,uniqueUrl,url&types=1,20")
    iso = datetime.strptime(day, "%Y%m%d").date().isoformat()
    rows = []
    for i in range(1, 7):
        result = optional(minute_json, url.format(i)) or {}
        batch = (result.get("data") or {}).get("list") or []
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < 200 or all((r.get("showTime") or "")[:10] < iso for r in batch[-10:]):
            break
    return east_news(rows, day)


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
    with ThreadPoolExecutor(max_workers=4) as pool:
        indexes = dict(zip(INDEX, pool.map(stock_index, INDEX)))
    foreign = cross_markets(day, query)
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
                options=options, summary=derivative_summary(basis, options), east_news=east_headlines(day),
                news=sorted(news, key=lambda r: r["time"], reverse=True)[:50],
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
