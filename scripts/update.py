"""Fetch 20 A-share sessions and publish an aggregate snapshot for the website."""

import argparse
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API_URL = "https://api.tushare.pro"
SHANGHAI = timezone(timedelta(hours=8))
WINDOW = 20
OUTPUT = Path(__file__).resolve().parents[1] / "site" / "data" / "snapshot.json"
CATEGORIES = ("行业", "概念", "题材")


def query(token, endpoint, fields, **params):
    body = json.dumps({"api_name": endpoint, "token": token, "params": params, "fields": fields}).encode()
    request = Request(API_URL, body, {"Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=25) as response:
                reply = json.load(response)
            break
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            if isinstance(error, HTTPError) and error.code not in (408, 429, 500, 502, 503, 504):
                raise ValueError(f"{endpoint} HTTP {error.code}") from error
            if attempt == 2:
                raise ValueError(f"{endpoint} 请求失败：{error}") from error
            sleep(2 ** attempt)
    if reply.get("code") != 0:
        raise ValueError(f"{endpoint} 返回错误 {reply.get('code')}：{str(reply.get('msg') or '').replace(token, '[已隐藏]')}")
    table = reply.get("data") or {}
    headers = table.get("fields", [])
    items = table.get("items") or []
    if items and not set(fields.split(",")).issubset(headers):
        raise ValueError(f"{endpoint} 缺少请求字段")
    return [dict(zip(headers, values, strict=True)) for values in items]


def recent_trade_days(calendar, end):
    cutoff = end.strftime("%Y%m%d")
    days = sorted({str(row["cal_date"]) for row in calendar
                   if str(row["is_open"]) == "1" and str(row["cal_date"]) <= cutoff})[-WINDOW:]
    if len(days) != WINDOW:
        raise ValueError(f"截至 {end} 只找到 {len(days)} 个开市日，需要 {WINDOW} 个")
    return days


def require_day(rows, endpoint, day, code_field):
    codes = {row[code_field] for row in rows}
    if (not rows or {str(row["trade_date"]) for row in rows} != {day}
            or not all(codes) or len(codes) != len(rows)):
        raise ValueError(f"{endpoint} {day} 返回空值、日期不符或代码重复")


def market_summary(day, rows):
    changes = [float(row["pct_chg"]) for row in rows]
    turnover = sum(float(row["amount"]) for row in rows) / 100_000  # 千元 → 亿元
    if not all(map(math.isfinite, changes)) or not math.isfinite(turnover) or turnover <= 0:
        raise ValueError(f"daily {day} 行情金额或涨跌幅无效")
    return {"date": datetime.strptime(day, "%Y%m%d").date().isoformat(),
            "up": sum(value > 0 for value in changes), "down": sum(value < 0 for value in changes),
            "flat": sum(value == 0 for value in changes), "turnover_yi": round(turnover, 2)}


def board_day(rows, code_field):
    result = {}
    for row in rows:
        name = str(row["name"] or "").strip()
        raw_change = row["pct_change"]
        if not name or raw_change is None or str(raw_change).strip() in ("", "--", "-"):
            continue
        change = float(str(raw_change).strip().removesuffix("%"))
        if math.isfinite(change) and change >= -100:
            result[row[code_field]] = (name, change)
    return result


def cumulative_return(changes):
    return round((math.prod(1 + change / 100 for change in changes) - 1) * 100, 2)


def build_snapshot(days, history):
    market = [history[day][0] for day in days]
    sectors = {}
    for category in CATEGORIES:
        daily = [history[day][1][category] for day in days]
        coverage = median(map(len, daily))
        if not coverage or any(len(rows) < coverage * 0.8 for rows in daily):
            raise ValueError(f"{category}板块的近 {WINDOW} 个交易日数据覆盖不足")
        common_codes = set(daily[0]).intersection(*daily[1:])
        if len(common_codes) < coverage * 0.8:
            raise ValueError(f"{category}近 {WINDOW} 日可比板块覆盖不足，完整序列仅 {len(common_codes)} 个")
        rows = []
        for code in common_codes:
            name = daily[-1][code][0]
            changes = [on_day[code][1] for on_day in daily]
            rows.append({"name": name, "return20": cumulative_return(changes),
                         "return5": cumulative_return(changes[-5:]), "up_days": sum(value > 0 for value in changes)})
        sectors[category] = {f"by{window}": sorted(rows, key=lambda row: (-row[f"return{window}"], row["name"]))[:15]
                             for window in (20, 5)}
    return {"trade_date": market[-1]["date"], "market": market, "sectors": sectors}


def collect(token, days):
    latest_day = days[-1]
    index = query(token, "dc_index", "ts_code,trade_date,name,idx_type", trade_date=latest_day)
    require_day(index, "dc_index", latest_day, "ts_code")
    board_names = {kind: {row["ts_code"]: row["name"] for row in index if row["idx_type"] == f"{kind}板块"}
                   for kind in ("行业", "概念")}
    history = {}
    for day in days:
        stocks = query(token, "daily", "ts_code,trade_date,pct_chg,amount", trade_date=day)
        require_day(stocks, "daily", day, "ts_code")
        if len(stocks) >= 6000:
            raise ValueError(f"daily {day} 可能已达到单次返回上限，无法确认全市场覆盖")
        quotes = query(token, "dc_daily", "ts_code,trade_date,pct_change", trade_date=day)
        require_day(quotes, "dc_daily", day, "ts_code")
        groups = {}
        for kind, names in board_names.items():
            rows = [{**quote, "name": names[quote["ts_code"]]} for quote in quotes if quote["ts_code"] in names]
            groups[kind] = board_day(rows, "ts_code")
        themes = query(token, "dc_concept", "theme_code,trade_date,name,pct_change", trade_date=day)
        require_day(themes, "dc_concept", day, "theme_code")
        groups["题材"] = board_day(themes, "theme_code")
        history[day] = (market_summary(day, stocks), groups)
        print(f"{day} 市场 {len(stocks)} 只 · 行业 {len(groups['行业'])} · 概念 {len(groups['概念'])} · 题材 {len(groups['题材'])}", flush=True)
    stock_counts = [summary["up"] + summary["down"] + summary["flat"] for summary, _ in history.values()]
    if min(stock_counts) < median(stock_counts) * 0.8:
        raise ValueError("近 20 个交易日的个股行情覆盖不足")
    return build_snapshot(days, history)


def write_snapshot(snapshot):
    content = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=OUTPUT.parent, delete=False) as file:
        pending = Path(file.name)
        file.write(content)
    try:
        pending.replace(OUTPUT)
    finally:
        pending.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="更新最近 20 个交易日的 A 股盘后看板")
    parser.add_argument("--as-of", type=date.fromisoformat, help="覆盖交易日历的截止日（YYYY-MM-DD）")
    parser.add_argument("--force", action="store_true", help="重新拉取已发布交易日的数据")
    args = parser.parse_args()
    token = os.environ.get("TUSHARE_TOKEN", "").strip()
    if not token:
        raise ValueError("环境变量 TUSHARE_TOKEN 未配置")
    today = (datetime.now(SHANGHAI) - timedelta(hours=18, minutes=30)).date()
    end = min(args.as_of, today) if args.as_of else today
    calendar = query(token, "trade_cal", "cal_date,is_open", exchange="SSE", is_open="1",
                     start_date=(end - timedelta(days=65)).strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
    days = recent_trade_days(calendar, end)
    latest = datetime.strptime(days[-1], "%Y%m%d").date().isoformat()
    if OUTPUT.is_file():
        current = json.loads(OUTPUT.read_text(encoding="utf-8"))["trade_date"]
        if current > latest or (current == latest and not args.force):
            print(f"快照已覆盖至 {current}")
            return
    snapshot = collect(token, days)
    write_snapshot(snapshot)
    print(f"已更新 {snapshot['market'][0]['date']} 至 {snapshot['trade_date']} 共 {WINDOW} 个交易日")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
