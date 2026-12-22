"""Analytics engine ported from the local Tushare quant workflow (pure Python stdlib).

Implements:
- Broad-market benchmark MA10/MA20 trend states (上证/深成/创业板/科创50)
- THS limit-pool ladder, promotion rates, seal rates, mainline concentration & dual-track leader feedback
- Layer 1 full-market structure scoring, stage constraints, A/B/C/D combos & next-day outlook
- Layer 2 short-term emotion scoring, strength index, warnings & next-day outlook
- Market regime permission gate & Total Control Panel synthesis (governing ETF & stock actions)
- Eastmoney sector (行业/概念) full-sample dual-window trend scoring (ratio slope + OBV + amount + moneyflow)
- Eastmoney theme (题材) full-sample dual-window trend scoring, acceleration, prediction tags, risks & resonance axes
- Next-day individual stock candidates (隔日候选股评分: DC主线成分 + 净流入 + 近3日龙虎榜/游资/高盛席位 + 5日量价)
- Core ETF thermometer with fund-share flow, Top-10 component confirmation & control-gate unified actions
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
import json
import math
import re


# ── Benchmarks & Core ETF Universe ─────────────────────────────────────────────

INDEX_BENCHMARKS = (
    ("000001.SH", "上证指数"),
    ("399001.SZ", "深证成指"),
    ("399006.SZ", "创业板指"),
    ("000688.SH", "科创50"),
)

# 32 Core ETFs from 核心ETF极简决策模板_.xlsx
CORE_ETFS = (
    ("159995.SZ", "芯片ETF华夏", "科技", "芯片/半导体", "A股股票ETF", "科技第一温度计"),
    ("588200.SH", "科创芯片ETF嘉实", "科技", "芯片/半导体", "A股股票ETF", "科创弹性确认"),
    ("159516.SZ", "半导体设备ETF国泰", "科技", "半导体设备", "A股股票ETF", "设备/材料温度计"),
    ("588170.SH", "科创半导体ETF华夏", "科技", "芯片/半导体", "A股股票ETF", "科创弹性确认"),
    ("513310.SH", "中韩半导体ETF", "科技", "海外半导体/HBM", "跨境ETF", "海外链/HBM辅助"),
    ("515880.SH", "通信ETF国泰", "科技", "通信/CPO", "A股股票ETF", "通信/CPO温度计"),
    ("515050.SH", "通信ETF华夏", "科技", "通信/CPO", "A股股票ETF", "通信/CPO温度计"),
    ("159732.SZ", "消费电子ETF华夏", "科技", "消费电子", "A股股票ETF", "轮动观察"),
    ("159770.SZ", "机器人ETF天弘", "科技", "机器人", "A股股票ETF", "轮动观察"),
    ("159819.SZ", "人工智能ETF易方达", "科技", "人工智能", "A股股票ETF", "AI方向温度计"),
    ("159755.SZ", "电池ETF广发", "非科技", "电池/储能", "A股股票ETF", "轮动观察"),
    ("515030.SH", "新能源车ETF华夏", "非科技", "新能源车", "A股股票ETF", "轮动观察"),
    ("512400.SH", "有色金属ETF南方", "非科技", "有色金属", "A股股票ETF", "轮动观察"),
    ("159980.SZ", "有色ETF大成", "非科技", "有色金属", "A股股票ETF", "轮动观察"),
    ("159713.SZ", "稀土ETF富国", "非科技", "稀土", "A股股票ETF", "轮动观察"),
    ("518880.SH", "黄金ETF华安", "非科技", "黄金", "商品ETF", "防守观察"),
    ("159934.SZ", "黄金ETF易方达", "非科技", "黄金", "商品ETF", "防守观察"),
    ("516020.SH", "化工ETF华宝", "非科技", "化工", "A股股票ETF", "轮动观察"),
    ("512660.SH", "军工ETF国泰", "非科技", "军工", "A股股票ETF", "轮动观察"),
    ("512710.SH", "军工龙头ETF富国", "非科技", "军工", "A股股票ETF", "轮动观察"),
    ("159992.SZ", "创新药ETF银华", "非科技", "创新药", "A股股票ETF", "轮动观察"),
    ("512010.SH", "医药ETF易方达", "非科技", "医药", "A股股票ETF", "轮动观察"),
    ("159928.SZ", "消费ETF汇添富", "非科技", "消费/食品饮料", "A股股票ETF", "轮动观察"),
    ("515170.SH", "食品饮料ETF华夏", "非科技", "消费/食品饮料", "A股股票ETF", "轮动观察"),
    ("512200.SH", "房地产ETF南方", "非科技", "房地产", "A股股票ETF", "轮动观察"),
    ("516950.SH", "基建ETF银华", "非科技", "基建", "A股股票ETF", "轮动观察"),
    ("515220.SH", "煤炭ETF国泰", "非科技", "煤炭", "A股股票ETF", "防守观察"),
    ("159930.SZ", "能源ETF汇添富", "非科技", "能源", "A股股票ETF", "轮动观察"),
    ("159611.SZ", "电力ETF广发", "非科技", "电力", "A股股票ETF", "防守观察"),
    ("561560.SH", "电力ETF华泰柏瑞", "非科技", "电力", "A股股票ETF", "防守观察"),
    ("515900.SH", "央企创新ETF博时", "非科技", "央企创新", "A股股票ETF", "轮动观察"),
    ("159974.SZ", "央企创新ETF富国", "非科技", "央企创新", "A股股票ETF", "轮动观察"),
)

# ── Domain Constants & Filters ─────────────────────────────────────────────────

AXIS_KEYWORDS = (
    ("科技硬件", ("半导体", "芯片", "存储", "光刻", "光学", "光电子", "消费电子", "科特估", "5G", "CPO", "通信", "光纤", "PCB", "封装", "玻璃基板", "元件", "面板", "显示", "磷化铟", "MLCC", "硅光", "铜缆", "量子")),
    ("AI应用/网安", ("人工智能", "AIGC", "AI", "算力", "云计算", "数据中心", "液冷", "软件", "大模型", "智能体", "DeepSeek", "算电协同", "鸿蒙", "安防", "IT服务", "计算机", "网络安全", "数据安全", "VPN", "电子身份证", "信创", "数字货币", "稳定币", "跨境支付", "移动支付")),
    ("机器人/自动化", ("机器人", "人形机器人", "减速器", "自动化", "机器视觉", "智能物流", "丝杠", "灵巧手")),
    ("汽车链", ("汽车", "新能源车", "华为汽车", "小米汽车", "无人驾驶", "智能驾驶", "飞行汽车", "汽车热管理", "燃料电池", "特斯拉", "比亚迪")),
    ("能源装备/电力", ("储能", "核聚变", "人造太阳", "燃气轮机", "氢能源", "电池", "固态电池", "电网", "电力", "风电", "光伏", "通用设备", "专用设备", "特高压", "可控核聚变")),
    ("资源周期", ("有色", "稀土", "黄金", "小金属", "钨", "钴", "铜", "锂", "煤炭", "钢铁", "化工", "磷化工", "氟化工", "有机硅", "石油", "天然气", "燃气", "玻纤", "化肥")),
    ("军工航天", ("军工", "航天", "商业航天", "低空经济", "无人机", "卫星", "太空经济", "导弹", "航母", "大飞机")),
    ("金融地产", ("券商", "证券", "创投", "多元金融", "银行", "保险", "地产", "房地产", "物业", "城市更新", "化债", "并购重组")),
    ("消费医药", ("食品", "消费", "饮料", "白酒", "医药", "医疗", "创新药", "生物", "疫苗", "零售", "中药", "家电", "旅游", "影视")),
)

DC_THEME_EXACT_EXCLUDES = {
    "融资融券", "两融", "沪股通", "深股通", "北向资金", "南向资金",
    "并购重组", "科技重组预期", "分拆预期", "回购增持再贷款", "高送转",
    "SST概念", "参股恒大", "低市盈率", "白马股", "破净高股息", "国家大基金持股",
}
DC_THEME_KEYWORD_EXCLUDES = ("融资融券", "两融", "沪股通", "深股通", "北向", "南向")

_LIANBAN_TAG_RE = re.compile(r"^(\d+)天(\d+)板$")
_THEME_GENERIC_SUFFIX_RE = re.compile(r"(概念股|概念板块|题材|板块)$")
_THEME_GENERIC_NOISE_WORDS = {"概念", "题材", "板块", "概念股", "概念板块"}
_GENERIC_REPORT_THEME_KEYWORDS = ("报表", "业绩", "季报", "年报", "半年报", "财报")
_GENERIC_MAINLINE_THEME_EXACT = {"央企", "国企", "北京国资", "分红", "定增", "摘帽", "中报预增", "回购注销"}
_GENERIC_MAINLINE_THEME_KEYWORDS = ("国企", "国资", "央企", "分红", "定增", "摘帽", "涨价", "中报预增", "回购注销")
_THEME_CONCEPT_ALIAS_RULES = (
    ("光纤", "光纤概念"),
    ("培育钻石", "培育钻石"),
    ("钻石", "培育钻石"),
)

# Board scoring weights (from analyze_dc_board_trends.py)
SCORE_WEIGHT_RATIO = 2.0
SCORE_WEIGHT_AMOUNT = 0.5
SCORE_WEIGHT_OBV = 1.0
SCORE_WEIGHT_MONEYFLOW = 0.5
BOARD_MIN_SCORE = 2.5

# Theme scoring weights (dc_concept native 7-factor model)
THEME_W_HOT = 0.8
THEME_W_STRENGTH = 0.8
THEME_W_RANK = 0.7
THEME_W_LIMIT = 0.7
THEME_W_INFLOW_MEAN = 0.6
THEME_W_INFLOW_SLOPE = 0.9
THEME_W_PCT = 0.5
THEME_MIN_SCORE = 3.6  # out of 5.0 (requires >=5/7 factors confirming)
THEME_ACCEL_STRONG = 0.8
THEME_ACCEL_WEAK = -0.6
THEME_CROWD_RANK = 80.0
THEME_CROWD_HOT = 950.0
THEME_CROWD_STRENGTH = 1500.0

REGIME_META = {
    "STRONG": ("进攻环境", True, 80, "进攻"),
    "MODERATE": ("偏强环境", True, 50, "顺势试错"),
    "NEUTRAL": ("混沌环境", True, 30, "控仓博弈"),
    "WEAK": ("偏弱环境", False, 20, "防守减仓"),
    "EXTREME_WEAK": ("极弱环境", False, 10, "空仓观察"),
}


# ── Numeric & Text Helpers ─────────────────────────────────────────────────────

def iso_date(yyyymmdd: str) -> str:
    return datetime.strptime(str(yyyymmdd), "%Y%m%d").date().isoformat()


def opt_float(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        return v if math.isfinite(v) else None
    text = str(value).strip().replace(",", "").removesuffix("%")
    if not text or text in ("--", "-", "nan", "NaN", "None"):
        return None
    try:
        v = float(text)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def round_opt(value: float | None, digits: int = 2) -> float | None:
    return round(value, digits) if value is not None else None


def cumulative_return(changes: list[float]) -> float:
    return round((math.prod(1.0 + c / 100.0 for c in changes) - 1.0) * 100.0, 2)


def linear_slope(values: list[float]) -> float:
    """Ordinary least-squares slope over equally spaced points 0..n-1."""
    n = len(values)
    if n < 2:
        return 0.0
    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n
    num = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(values))
    den = sum((i - x_mean) ** 2 for i in range(n))
    return num / den if den > 0 else 0.0


def calc_obv(closes: list[float], vols: list[float]) -> list[float]:
    if not closes:
        return []
    obv = [0.0]
    for i in range(1, len(closes)):
        if closes[i] > closes[i - 1]:
            obv.append(obv[-1] + vols[i])
        elif closes[i] < closes[i - 1]:
            obv.append(obv[-1] - vols[i])
        else:
            obv.append(obv[-1])
    return obv


def moving_average(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def compute_rsi(closes: list[float], period: int) -> float | None:
    """Wilder's exponential moving average RSI matching pandas ewm(alpha=1/period, adjust=False)."""
    if len(closes) <= period:
        return None
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    alpha = 1.0 / period
    avg_gain = max(deltas[0], 0.0)
    avg_loss = max(-deltas[0], 0.0)
    for d in deltas[1:]:
        g = max(d, 0.0)
        l = max(-d, 0.0)
        avg_gain = alpha * g + (1.0 - alpha) * avg_gain
        avg_loss = alpha * l + (1.0 - alpha) * avg_loss
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def compute_macd_state(closes: list[float]) -> str | None:
    if len(closes) < 35:
        return None
    a12, a26, a9 = 2.0 / 13.0, 2.0 / 27.0, 2.0 / 10.0
    ema12 = ema26 = closes[0]
    difs = [0.0]
    for c in closes[1:]:
        ema12 = a12 * c + (1.0 - a12) * ema12
        ema26 = a26 * c + (1.0 - a26) * ema26
        difs.append(ema12 - ema26)
    dea = difs[0]
    deas = [dea]
    for d in difs[1:]:
        dea = a9 * d + (1.0 - a9) * dea
        deas.append(dea)
    if difs[-2] <= deas[-2] and difs[-1] > deas[-1]:
        return "金叉"
    if difs[-2] >= deas[-2] and difs[-1] < deas[-1]:
        return "死叉"
    return "多头" if difs[-1] >= deas[-1] else "空头"


def is_st_name(name) -> bool:
    s = str(name or "").strip().upper().replace(" ", "").replace("ＳＴ", "ST")
    return "ST" in s


def is_excluded_dc_theme(name: str | None) -> bool:
    s = re.sub(r"\s+", "", str(name or "").strip().replace("（", "(").replace("）", ")"))
    if not s:
        return True
    if s in DC_THEME_EXACT_EXCLUDES:
        return True
    return any(k in s for k in DC_THEME_KEYWORD_EXCLUDES)


def classify_resonance_axis(name: str) -> str:
    text = str(name or "").strip()
    up = text.upper()
    for axis, keywords in AXIS_KEYWORDS:
        for kw in keywords:
            if kw.upper() in up:
                return axis
    return "其他主线"


def parse_lianban_tag(tag) -> tuple[int, int] | None:
    s = str(tag or "").strip()
    m = _LIANBAN_TAG_RE.match(s)
    if not m:
        return None
    day_n, board_n = int(m.group(1)), int(m.group(2))
    return (day_n, board_n) if day_n > 0 and board_n > 0 else None


def normalize_theme_keyword(token: str) -> str:
    t = re.sub(r"\s+", "", str(token or "").strip().replace("（", "(").replace("）", ")"))
    if not t:
        return ""
    up = t.upper()
    compact_up = re.sub(r"[\s_\-]+", "", up)
    if compact_up.startswith("AIPC") or compact_up in {"AIPC", "AICOMPUTER", "AIPERSONALCOMPUTER"}:
        return "AIPC"
    if "AI电脑" in t or "AI笔电" in t:
        return "AIPC"
    if "CPO" in up or "共封装光学" in t:
        return "CPO"
    if "PCB" in up or "印制电路板" in t:
        return "PCB"
    for needle, normalized in _THEME_CONCEPT_ALIAS_RULES:
        if needle in t:
            return normalized
    if t in _THEME_GENERIC_NOISE_WORDS:
        return ""
    stripped = _THEME_GENERIC_SUFFIX_RE.sub("", t).strip()
    if stripped and stripped not in _THEME_GENERIC_NOISE_WORDS:
        return stripped
    return t


def extract_concepts(desc) -> list[str]:
    s = str(desc or "").strip()
    if not s:
        return []
    for ch in ("，", "、", "；", "｜", "+"):
        s = s.replace(ch, ",")
    s = re.sub(r"(?i)\bAI\s+PC\b", "AIPC", s)
    out, seen = [], set()
    for part in re.split(r"[,/;|\s]+", s):
        kw = normalize_theme_keyword(part)
        if kw and kw not in seen:
            seen.add(kw)
            out.append(kw)
    return out


def is_ignored_mainline_theme(name: str) -> bool:
    t = str(name or "").strip()
    if not t:
        return True
    return (
        t in _GENERIC_MAINLINE_THEME_EXACT
        or any(k in t for k in _GENERIC_MAINLINE_THEME_KEYWORDS)
        or any(k in t for k in _GENERIC_REPORT_THEME_KEYWORDS)
    )


def positive_percentile_ranks(values: list[float | None]) -> list[float]:
    """Match pandas `pos.rank(pct=True).fillna(0.0)` using average rank for ties."""
    pos_indices = [i for i, v in enumerate(values) if v is not None and v > 0]
    n = len(pos_indices)
    out = [0.0] * len(values)
    if n == 0:
        return out
    if n == 1:
        out[pos_indices[0]] = 1.0
        return out
    ordered = sorted(pos_indices, key=lambda i: float(values[i]))
    idx = 0
    while idx < n:
        end = idx
        val = float(values[ordered[idx]])
        while end + 1 < n and float(values[ordered[end + 1]]) == val:
            end += 1
        avg_rank = (idx + 1 + end + 1) / 2.0
        pct = avg_rank / n
        for k in range(idx, end + 1):
            out[ordered[k]] = pct
        idx = end + 1
    return out


# ── 1. Broad-Market Indices ────────────────────────────────────────────────────

def _index_trend_state(closes: list[float]) -> str:
    close = closes[-1]
    ma10 = moving_average(closes, 10)
    ma20 = moving_average(closes, 20)
    ma10_suffix = "·强于MA10" if ma10 is not None and close >= ma10 else ""
    if ma20 is None:
        return "MA20不足" + ma10_suffix
    ret5 = (close / closes[-6] - 1.0) * 100.0 if len(closes) >= 6 and closes[-6] else None
    if close >= ma20 and (ret5 is None or ret5 >= 0):
        return "强于MA20" + ma10_suffix
    if close >= ma20:
        return "站上MA20" + ma10_suffix
    if ret5 is not None and ret5 < 0:
        return "弱于MA20" + ma10_suffix
    return "跌破MA20" + ma10_suffix


def build_index_snapshots(index_series: dict[str, list[dict]], target_day: str) -> list[dict]:
    """Build benchmark cards (上证/深成/创业板/科创50) with MA10/MA20 & 5-day states."""
    snapshots = []
    for code, name in INDEX_BENCHMARKS:
        rows = sorted(
            (r for r in index_series.get(code, []) if str(r.get("trade_date", "")) <= target_day),
            key=lambda r: str(r["trade_date"]),
        )
        closes = [opt_float(r.get("close")) for r in rows]
        rows = [r for r, c in zip(rows, closes) if c is not None]
        if not rows:
            raise ValueError(f"指数 {code}({name}) 缺少截至 {target_day} 的日线数据")
        latest = rows[-1]
        if str(latest["trade_date"]) != target_day:
            raise ValueError(f"指数 {code}({name}) 最新日期 {latest['trade_date']} 不等于 {target_day}")
        close_vals = [float(r["close"]) for r in rows]
        close = close_vals[-1]
        pct_chg = opt_float(latest.get("pct_chg")) or 0.0
        ret5 = round((close / close_vals[-6] - 1.0) * 100.0, 2) if len(close_vals) >= 6 and close_vals[-6] else None
        ma10 = moving_average(close_vals, 10)
        ma20 = moving_average(close_vals, 20)
        ma20_diff = round((close / ma20 - 1.0) * 100.0, 2) if ma20 else None
        prior_amounts = [a for a in (opt_float(r.get("amount")) for r in rows[-6:-1]) if a and a > 0]
        latest_amt = opt_float(latest.get("amount"))
        amt_ratio5 = round(latest_amt / (sum(prior_amounts) / len(prior_amounts)), 2) if latest_amt and prior_amounts else None

        recent_5d = []
        start_idx = max(0, len(rows) - 5)
        for idx in range(start_idx, len(rows)):
            recent_5d.append({
                "date": iso_date(str(rows[idx]["trade_date"])),
                "state": _index_trend_state(close_vals[: idx + 1]),
                "pct_chg": round(opt_float(rows[idx].get("pct_chg")) or 0.0, 2),
            })

        snapshots.append({
            "ts_code": code,
            "name": name,
            "close": round(close, 2),
            "pct_chg": round(pct_chg, 2),
            "return5": ret5,
            "ma10": round_opt(ma10, 2),
            "ma20": round_opt(ma20, 2),
            "ma20_diff_pct": ma20_diff,
            "above_ma10": bool(ma10 is not None and close >= ma10),
            "above_ma20": bool(ma20 is not None and close >= ma20),
            "amount_ratio5": amt_ratio5,
            "trend_state": _index_trend_state(close_vals),
            "recent_5d": recent_5d,
        })
    return snapshots


# ── 2. Limit Pool & Short-Term Emotion Metrics (Dual-Track Leader Feedback) ───

def validate_limit_pools(display_days: list[str], pools_by_type: dict[str, list[dict]]) -> None:
    """Fail closed when THS limit-pool data is empty or missing for the latest day."""
    if not display_days:
        raise ValueError("limit_list_ths 缺少交易日序列")
    latest_day = display_days[-1]
    zt_days: set[str] = set()
    latest_total = 0
    for lt, rows in pools_by_type.items():
        for row in rows:
            td = str(row.get("trade_date") or "").strip()
            if td == latest_day:
                latest_total += 1
            if lt == "涨停池" and td in display_days:
                zt_days.add(td)
    min_required = max(1, int(len(display_days) * 0.8))
    if latest_total == 0 or len(zt_days) < min_required:
        raise ValueError(
            f"limit_list_ths 数据缺失：近 {len(display_days)} 日仅 {len(zt_days)} 日有涨停池记录，"
            f"最新日 {latest_day} 全部榜单合计 {latest_total} 条"
        )


def closing_boards(days, ohlc, upper):
    """Consecutive trading sessions ending at the exchange's daily ceiling, including ST."""
    runs, previous = {}, {}
    for day in days:
        limits = upper[day]
        previous = {code: previous.get(code, 0) + 1 for code, q in ohlc[day].items()
                    if limits.get(code) and q[3] > 0 and q[3] == limits[code]}
        runs[day] = previous
    return runs


def verified_pools(days, pools, runs, stocks, ohlc):
    """Use close-derived membership and heights. Preserve THS event details separately."""
    source = {(r["trade_date"], r["ts_code"]): r for r in pools["涨停池"]}
    sealed = []
    for day in days:
        for code, height in runs[day].items():
            row = source.get((day, code), {})
            q = ohlc[day][code]
            sealed.append({**row, "ts_code": code, "trade_date": day,
                           "name": row.get("name") or stocks.get(code, {}).get("name", code),
                           "pct_chg": q[5] if len(q) > 5 else row.get("pct_chg"),
                           "streak": height})
    return {**pools, "涨停池": sealed,
            "炸板池": [r for r in pools.get("炸板池", [])
                     if r["ts_code"] not in runs.get(r["trade_date"], {})]}


def compute_limit_metrics(
    all_days: list[str],
    pools_by_type: dict[str, list[dict]],
    daily_stock_pct: dict[str, dict[str, float]] | None = None,
    strict_caliber: bool = True,
) -> tuple[dict[str, dict], list[dict], list[dict]]:
    """Compute daily limit-up/down/zhaban/ladder/promotion/mainline & dual-track leader metrics.

    Tracks BOTH:
    1) Yesterday's highest-board leader(s) fate today (晋级 / 跌停 / 炸板 / 大面 / 断板)
    2) Today's highest-board sealed leader(s) quality (一字 / 缩量 / 放量回封 / 换手)
    """
    prev_map = {all_days[i]: (all_days[i - 1] if i > 0 else "") for i in range(len(all_days))}
    pct_by_day = daily_stock_pct or {}

    per_day_pool: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    per_day_board_strict: dict[str, dict[str, int]] = defaultdict(dict)
    per_day_board_relaxed: dict[str, dict[str, int]] = defaultdict(dict)
    per_day_first_board: dict[str, set[str]] = defaultdict(set)
    per_day_concepts: dict[str, Counter] = defaultdict(Counter)
    per_day_concept_stocks: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    per_day_status: dict[str, dict[str, str]] = defaultdict(dict)
    per_day_open_num: dict[str, dict[str, int]] = defaultdict(dict)
    per_day_turnover: dict[str, dict[str, float]] = defaultdict(dict)
    per_day_zt_rows: dict[str, list[dict]] = defaultdict(list)
    stock_names: dict[str, str] = {}

    for limit_type, rows in pools_by_type.items():
        for row in rows:
            td = str(row.get("trade_date") or "").strip()
            code = str(row.get("ts_code") or "").strip()
            name = str(row.get("name") or "").strip()
            if not td or not code or is_st_name(name):
                continue
            if name:
                stock_names[code] = name
            per_day_pool[td][limit_type].add(code)
            if limit_type != "涨停池":
                continue

            per_day_zt_rows[td].append(row)
            status = str(row.get("status") or "").strip()
            if status:
                per_day_status[td][code] = status
            onum = opt_float(row.get("open_num"))
            if onum is not None:
                per_day_open_num[td][code] = int(onum)
            tr = opt_float(row.get("turnover_rate"))
            if tr is not None:
                per_day_turnover[td][code] = tr

            concepts = extract_concepts(row.get("lu_desc"))
            for c in concepts:
                per_day_concepts[td][c] += 1
                if name and name not in per_day_concept_stocks[td][c]:
                    per_day_concept_stocks[td][c].append(name)

            tag = str(row.get("tag") or "").strip()
            if "streak" in row:
                if row["streak"] == 1:
                    per_day_first_board[td].add(code)
                else:
                    per_day_board_strict[td][code] = row["streak"]
                continue
            if tag == "首板":
                per_day_first_board[td].add(code)
                continue
            parsed = parse_lianban_tag(tag)
            if not parsed:
                continue
            day_n, board_n = parsed
            if board_n >= 2:
                if board_n > per_day_board_relaxed[td].get(code, 0):
                    per_day_board_relaxed[td][code] = board_n
                if (not strict_caliber or day_n == board_n) and board_n > per_day_board_strict[td].get(code, 0):
                    per_day_board_strict[td][code] = board_n

    metrics_by_day: dict[str, dict] = {}
    for td in all_days:
        prev_td = prev_map[td]
        zt_codes = per_day_pool[td].get("涨停池", set())
        dt_codes = per_day_pool[td].get("跌停池", set())
        zb_codes = per_day_pool[td].get("炸板池", set())
        cc_codes = per_day_pool[td].get("冲刺涨停", set())
        zt_cnt, dt_cnt, zb_cnt = len(zt_codes), len(dt_codes), len(zb_codes)

        today_boards = per_day_board_strict[td]
        prev_boards = per_day_board_strict[prev_td] if prev_td else {}
        today_cnt = Counter(today_boards.values())
        prev_cnt = Counter(prev_boards.values())
        def promotion(n):
            base = per_day_first_board[prev_td] if n == 1 else {k for k, h in prev_boards.items() if h == n}
            return sum(today_boards.get(k) == n + 1 for k in base) / len(base) if base else None

        r12, r23, r34 = (promotion(n) for n in (1, 2, 3))

        lb_count = sum(today_cnt.values())
        lb_height = max(today_cnt.keys()) if today_cnt else 0
        prev_height = max(prev_cnt.keys()) if prev_cnt else 0

        sealed_3p = {c for c, bn in today_boards.items() if bn >= 3}
        den_3p = set(sealed_3p)
        for c in (zb_codes | cc_codes):
            if prev_boards.get(c, 0) >= 2:
                den_3p.add(c)
        seal_3p = (len(sealed_3p) / len(den_3p)) if den_3p else None
        seal_rate = (zt_cnt / (zt_cnt + zb_cnt)) if (zt_cnt + zb_cnt) > 0 else None
        zhaban_rate = (zb_cnt / (zt_cnt + zb_cnt)) if (zt_cnt + zb_cnt) > 0 else None

        # Mainline concentration from non-generic lu_desc themes
        today_cc = Counter({k: v for k, v in per_day_concepts[td].items() if not is_ignored_mainline_theme(k)})
        prev_cc = Counter({k: v for k, v in per_day_concepts[prev_td].items() if not is_ignored_mainline_theme(k)}) if prev_td else Counter()
        top_today = today_cc.most_common(1)[0][1] if today_cc else 0
        top_prev = prev_cc.most_common(1)[0][1] if prev_cc else 0

        if top_today <= 1 and (not prev_td or top_prev <= 1):
            mainline_factor = -1
        elif top_today >= 2:
            mainline_factor = 1
        else:
            mainline_factor = 0

        mainline_themes = [
            k for k, _ in sorted(today_cc.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        ] if top_today >= 2 else []

        # ── Dual-track leader feedback ──
        # Track A: Yesterday's highest-board leader(s) fate today
        prev_leaders: list[dict] = []
        prev_leader_risks: list[str] = []
        prev_severe = False
        day_pcts = pct_by_day.get(td, {})
        if prev_td and prev_boards and prev_height >= 2:
            prev_high_codes = sorted(c for c, bn in prev_boards.items() if bn == prev_height)
            for c in prev_high_codes:
                nm = stock_names.get(c, c)
                t_pct = day_pcts.get(c)
                if c in dt_codes:
                    fate = "跌停"
                    prev_severe = True
                    prev_leader_risks.append(f"昨{prev_height}板{nm}跌停")
                elif c in zb_codes:
                    fate = "炸板"
                    prev_severe = True
                    prev_leader_risks.append(f"昨{prev_height}板{nm}炸板")
                elif c in today_boards or c in zt_codes:
                    fate = f"晋级{today_boards.get(c, prev_height + 1)}板"
                elif t_pct is not None and t_pct <= -7.0:
                    fate = "大面"
                    prev_severe = True
                    prev_leader_risks.append(f"昨{prev_height}板{nm}大面({t_pct:.1f}%)")
                elif t_pct is not None and t_pct <= -3.0:
                    fate = "断板走弱"
                else:
                    fate = "断板承接"
                prev_leaders.append({
                    "ts_code": c,
                    "name": nm,
                    "prev_boards": prev_height,
                    "today_pct": round_opt(t_pct, 2),
                    "fate": fate,
                })

        # Track B: Today's highest-board sealed leader(s) quality
        today_leaders: list[dict] = []
        today_hint = "-"
        today_factor = 0
        if today_boards:
            high_codes = sorted(c for c, bn in today_boards.items() if bn == lb_height)
            for c in high_codes:
                today_leaders.append({
                    "ts_code": c,
                    "name": stock_names.get(c, c),
                    "boards": lb_height,
                    "status": per_day_status[td].get(c, "封板"),
                    "open_num": per_day_open_num[td].get(c, 0),
                })
            if any(c in zb_codes or c in dt_codes for c in high_codes):
                today_factor, today_hint = -1, "龙头炸板/跌停"
            else:
                one_word = any("一字" in per_day_status[td].get(c, "") for c in high_codes)
                reclose = any(per_day_open_num[td].get(c, 0) >= 2 for c in high_codes)
                shrink = any(
                    (c in per_day_turnover[td])
                    and (c in per_day_turnover[prev_td])
                    and per_day_turnover[prev_td][c] > 0
                    and per_day_turnover[td][c] <= per_day_turnover[prev_td][c]
                    for c in high_codes
                ) if prev_td else False
                if one_word:
                    today_factor, today_hint = 1, "龙头一字封板"
                elif shrink:
                    today_factor, today_hint = 1, "龙头缩量封板"
                elif reclose:
                    today_factor, today_hint = 0, "龙头放量回封"
                else:
                    today_factor, today_hint = 0, "龙头换手封板"

        # Risk-first combination: yesterday's leader collapsing NEVER gets masked by a lower new seal
        if prev_severe:
            core_factor = -1
            core_hint = f"昨龙掉队({prev_leader_risks[0]})"
        else:
            core_factor = today_factor
            core_hint = today_hint

        metrics_by_day[td] = {
            "limit_up": zt_cnt,
            "limit_down": dt_cnt,
            "zhaban": zb_cnt,
            "seal_rate": seal_rate,
            "zhaban_rate": zhaban_rate,
            "lb_count": lb_count,
            "lb_height": lb_height,
            "rate_1to2": r12,
            "rate_2to3": r23,
            "rate_3to4": r34,
            "seal_rate_3p": seal_3p,
            "mainline_factor": mainline_factor,
            "mainline_themes": mainline_themes,
            "core_factor": core_factor,
            "core_hint": core_hint,
            "today_leader_hint": today_hint,
            "prev_leaders": prev_leaders,
            "today_leaders": today_leaders,
            "prev_leader_risks": prev_leader_risks,
        }

    # Build latest day's ladder table & hot limit themes
    latest_td = all_days[-1]
    seen_codes: set[str] = set()
    ladder: list[dict] = []
    for row in per_day_zt_rows.get(latest_td, []):
        code = str(row.get("ts_code") or "").strip()
        if not code or code in seen_codes:
            continue
        tag = str(row.get("tag") or "").strip()
        streak = row.get("streak", 0)
        parsed = (streak, streak) if streak >= 2 else parse_lianban_tag(tag)
        if streak >= 2:
            tag = f"{streak}连板" + (f" · {tag}" if tag and tag not in (f"{streak}天{streak}板", f"{streak}连板", "首板") else "")
        elif streak == 1 and parsed and parsed[0] == parsed[1]:
            continue
        if not parsed:
            continue
        day_n, board_n = parsed
        if board_n < 2:
            continue
        seen_codes.add(code)
        limit_amt = opt_float(row.get("limit_amount"))
        ladder.append({
            "ts_code": code,
            "name": str(row.get("name") or "").strip(),
            "boards": board_n,
            "days": day_n,
            "strict": day_n == board_n,
            "tag": tag,
            "status": str(row.get("status") or "").strip() or "—",
            "open_num": int(opt_float(row.get("open_num")) or 0),
            "pct_chg": round(opt_float(row.get("pct_chg")) or 0.0, 2),
            "turnover_rate": round_opt(opt_float(row.get("turnover_rate")), 1),
            "limit_amount_yi": round(limit_amt / 1e8, 2) if limit_amt is not None else None,
            "lu_desc": str(row.get("lu_desc") or "").strip() or "—",
        })
    ladder.sort(key=lambda r: (-int(r["strict"]), -r["boards"], r["days"], -(r["limit_amount_yi"] or 0.0), r["ts_code"]))

    latest_cc = Counter({k: v for k, v in per_day_concepts[latest_td].items() if not is_ignored_mainline_theme(k)})
    hot_themes = [
        {"name": theme, "count": cnt, "stocks": per_day_concept_stocks[latest_td][theme][:6]}
        for theme, cnt in sorted(latest_cc.items(), key=lambda kv: (-kv[1], kv[0]))[:12]
        if cnt >= 2
    ]

    return metrics_by_day, ladder, hot_themes


# ── 3. Layer 1 (Market Structure), Layer 2 (Short-Term Emotion) & Outlook ─────

def _l1_side(label: str) -> str:
    s = str(label or "").strip().removeprefix("情绪")
    if s in {"弱修复", "强修复", "弱修复延续", "强修复延续", "高潮", "强高潮", "弱高潮"}:
        return "repair"
    if s in {"弱分歧", "强分歧", "弱分歧延续", "强分歧延续", "冰点", "强冰点", "弱冰点"}:
        return "divergence"
    return "unknown"


def _is_strong_repair(label: str) -> bool:
    return str(label or "").removeprefix("情绪") in {"强修复", "强修复延续", "高潮", "强高潮"}


def _is_strong_div(label: str) -> bool:
    return str(label or "").removeprefix("情绪") in {"强分歧", "强分歧延续", "冰点", "强冰点"}


def _classify_abcd(prev_label: str, curr_label: str) -> str:
    p = str(prev_label or "").removeprefix("情绪")
    c = str(curr_label or "").removeprefix("情绪")
    if not p or not c:
        return "-"
    if (p == "强修复" and c == "强分歧") or (p == "强分歧" and c == "强修复"):
        return "D"
    if (p == "强分歧" and c in {"强分歧延续", "弱分歧延续"}) or (p == "强分歧" and c == "弱修复"):
        return "C"
    if (
        (p == "强修复" and c == "强修复延续")
        or (p == "强修复" and c == "弱分歧")
        or (p == "弱分歧" and c in {"强分歧延续", "弱分歧延续"})
    ):
        return "B"
    ps, cs = _l1_side(p), _l1_side(c)
    if ps in {"repair", "divergence"} and ps == cs:
        return "A"
    return "-"


def _forecast_next_phase(prev_label: str, curr_label: str, trend: str, combo: str, resonance_ok: bool, hist: list[str]) -> dict:
    p = str(prev_label or "").removeprefix("情绪")
    c = str(curr_label or "").removeprefix("情绪")
    side_c = _l1_side(c)
    notes: list[str] = []

    if combo == "-":
        return {"mark": "无方向", "pred": "无方向", "conf": 50, "notes": "非典型组合"}

    if not p:
        if side_c == "repair":
            pred, conf, notes = ("强修复延续" if _is_strong_repair(c) else "弱修复延续"), 0.56, ["首日顺延"]
        else:
            pred, conf, notes = ("强分歧延续" if _is_strong_div(c) else "弱分歧延续"), 0.56, ["首日顺延"]
    elif combo == "D":
        notes.append("D类冲突·强制降仓")
        pred, conf = ("弱修复" if side_c == "repair" else "弱分歧"), 0.44
    elif combo == "C":
        notes.append("C类负向组合")
        if p == "强分歧" and c == "弱修复":
            if resonance_ok:
                notes.append("缩量+晋级共振·轻仓试探")
                pred, conf = "弱修复", 0.62
            else:
                notes.append("共振不足·偏弱延续")
                pred, conf = "弱分歧", 0.56
        elif side_c == "divergence":
            pred, conf = ("强分歧延续" if _is_strong_div(c) else "弱分歧延续"), 0.68
        else:
            pred, conf = "弱分歧", 0.58
    elif combo == "B":
        notes.append("B类正向组合")
        if p == "强修复" and c == "强修复延续":
            pred, conf = "强修复延续", 0.74
        elif p == "强修复" and c == "弱分歧":
            if trend == "单边上涨":
                notes.append("正常回踩")
                pred, conf = "弱修复", 0.66
            elif trend == "横盘震荡":
                notes.append("横盘降级观察")
                pred, conf = "弱修复", 0.58
            else:
                notes.append("下跌中降级观察")
                pred, conf = "弱分歧", 0.52
        elif p == "弱分歧" and c in {"强分歧延续", "弱分歧延续"}:
            if trend in {"单边上涨", "横盘震荡"}:
                notes.append("分歧延续低吸窗口")
                pred, conf = "弱修复", 0.62
            else:
                notes.append("下跌中不可当买点")
                pred, conf = ("强分歧延续" if _is_strong_div(c) else "弱分歧延续"), 0.58
        elif side_c == "repair":
            pred, conf = ("强修复延续" if _is_strong_repair(c) else "弱修复延续"), 0.66
        else:
            pred, conf = ("强分歧延续" if _is_strong_div(c) else "弱分歧延续"), 0.60
    else:  # combo == "A"
        notes.append("A类同向延续")
        if side_c == "repair":
            pred, conf = ("强修复延续" if _is_strong_repair(c) else "弱修复延续"), 0.78
        else:
            pred, conf = ("强分歧延续" if _is_strong_div(c) else "弱分歧延续"), 0.78

    clean_hist = [str(x).removeprefix("情绪") for x in hist if x]
    if len(clean_hist) >= 3:
        last3 = clean_hist[-3:]
        sides = [_l1_side(x) for x in last3]
        if len(set(sides)) == 1 and sides[0] in {"repair", "divergence"}:
            conf -= 0.10
            notes.append("事不过三(E)")
        if all(_is_strong_repair(x) for x in last3) and pred == "高潮":
            pred = "强修复延续"
            conf -= 0.05
        if all(_is_strong_div(x) for x in last3) and pred == "冰点":
            pred = "强分歧延续"
            conf -= 0.05

    conf = max(0.35, min(0.90, conf))
    pred_side = _l1_side(pred)
    mark = "修复" if pred_side == "repair" else ("分歧" if pred_side == "divergence" else "无方向")
    return {"mark": mark, "pred": pred, "conf": int(round(conf * 100)), "notes": "、".join(dict.fromkeys(notes))}


def compute_layer1_series(days: list[str], market_by_day: dict[str, dict], sh_pct_by_day: dict[str, float], limit_by_day: dict[str, dict]) -> dict[str, dict]:
    """Compute Layer 1 full-market structure score, label, trend, combo & next-day outlook."""
    raw_scores: dict[str, float] = {}
    dir_consist: dict[str, bool] = {}
    high5: dict[str, bool] = {}
    shrink: dict[str, float | None] = {}

    for i, td in enumerate(days):
        prev_td = days[i - 1] if i > 0 else ""
        m = market_by_day[td]
        lim = limit_by_day[td]
        up_cnt, down_cnt = m["up"], m["down"]
        zt_cnt, dt_cnt = lim["limit_up"], lim["limit_down"]
        idx_pct = sh_pct_by_day.get(td)
        turn_cur = m["turnover_yi"]
        turn_prev = market_by_day[prev_td]["turnover_yi"] if prev_td else None

        seq5 = [market_by_day[k]["turnover_yi"] for k in days[max(0, i - 4): i + 1]]
        high5[td] = len(seq5) >= 5 and turn_cur >= max(seq5)
        shrink[td] = (turn_prev - turn_cur) / turn_prev if turn_prev and turn_prev > 0 else None

        idx_f = 1 if (idx_pct is not None and idx_pct >= 1.0) else (-1 if (idx_pct is not None and idx_pct <= -1.0) else 0)
        turn_f = 0
        cons = False
        if idx_pct is not None and turn_prev is not None:
            vol_chg = turn_cur - turn_prev
            cons = (idx_pct >= 0 and vol_chg >= 0) or (idx_pct < 0 and vol_chg <= 0)
            if vol_chg > 0 and idx_pct > 0:
                turn_f = 1
            elif idx_pct < 0:
                turn_f = -1
        dir_consist[td] = cons

        up_f = 1 if up_cnt >= 3500 else (-1 if up_cnt <= 2000 else 0)
        down_f = 1 if down_cnt <= 1500 else (-1 if down_cnt >= 3500 else 0)
        lim_f = 1 if (zt_cnt >= 60 and dt_cnt <= 10) else (-1 if dt_cnt >= 30 else 0)

        score = float(idx_f + turn_f + up_f + down_f + lim_f)
        if up_cnt > 4000:
            score += 1.2
            if zt_cnt >= 60 and dt_cnt <= 10:
                score += 0.3
            elif zt_cnt < 30:
                score -= 0.3
        diff = up_cnt - down_cnt
        if diff >= 1200:
            score += 0.5
        elif diff <= -1200:
            score -= 0.5
        if down_cnt > 4000:
            score -= 1.0
        if up_cnt > 3500 and zt_cnt < 30:
            score -= 0.5
        raw_scores[td] = score

    scores: dict[str, float] = {}
    deltas: dict[str, float | None] = {}
    trends: dict[str, str] = {}
    labels: dict[str, str] = {}

    for i, td in enumerate(days):
        raw = raw_scores[td]
        delta = None
        score_adj = inertia_adj = 0.0
        if i > 0:
            prev_raw = raw_scores[days[i - 1]]
            delta = raw - prev_raw
            if delta >= 4:
                score_adj = 1.0
            elif delta >= 2:
                score_adj = 0.5
            elif delta <= -4:
                score_adj = -1.0
            elif delta <= -2:
                score_adj = -0.5
            if prev_raw >= 3:
                inertia_adj = 0.5 if raw >= 0 else (-0.5 if raw <= -2 else 0.0)
            elif prev_raw <= -3:
                inertia_adj = -0.5 if raw <= 0 else (0.5 if raw >= 2 else 0.0)
        final = round(raw + score_adj + inertia_adj, 2)
        deltas[td] = delta
        scores[td] = final
        trends[td] = "单边上涨" if final >= 3 else ("单边下跌" if final <= -2 else "横盘震荡")

        hard_climax = final >= 4 and high5[td]
        hard_ice = final <= -4 and (shrink[td] is not None and shrink[td] >= 0.10) and market_by_day[td]["down"] > 4000
        idx_pct = sh_pct_by_day.get(td)

        if hard_ice:
            cand = "冰点"
        elif hard_climax:
            cand = "高潮"
        elif final >= 3:
            cand = "强修复" if dir_consist[td] else "弱修复"
        elif final >= 1:
            cand = "弱修复"
        elif final <= -3:
            cand = "强分歧" if (idx_pct is not None and idx_pct < 0) else "弱分歧"
        elif final <= -1.5:
            cand = "弱分歧"
        elif idx_pct is not None and idx_pct >= 0 and (dir_consist[td] or final >= -0.2):
            cand = "弱修复"
        elif idx_pct is not None and idx_pct < 0 and (not dir_consist[td] or final <= -0.2):
            cand = "弱分歧"
        else:
            cand = "弱修复" if final >= -0.1 else "弱分歧"

        if i == 0:
            labels[td] = cand
            continue

        prev_l = labels[days[i - 1]]
        ps, cs = _l1_side(prev_l), _l1_side(cand)
        direct_climax = hard_climax and final >= 5 and (delta is not None and delta >= 3)
        direct_ice = hard_ice and final <= -5 and (delta is not None and delta <= -3)

        if ps == "divergence" and cs == "repair":
            if cand in {"强修复延续", "弱修复延续", "高潮"} and not (cand == "高潮" and direct_climax):
                cand = "强修复" if final >= 3 else "弱修复"
        elif ps == "repair" and cs == "divergence":
            if cand in {"强分歧延续", "弱分歧延续", "冰点"} and not (cand == "冰点" and direct_ice):
                cand = "强分歧" if final <= -3 else "弱分歧"
        elif ps == "repair" and cs == "repair":
            rep_cont = "强修复延续" if final >= 3.5 else "弱修复延续"
            if prev_l in {"弱修复", "强修复"}:
                if cand == "高潮" and direct_climax:
                    pass
                elif final >= 2:
                    cand = rep_cont
            elif prev_l in {"强修复延续", "弱修复延续"}:
                cand = "高潮" if (cand == "高潮" and hard_climax) else rep_cont
            elif prev_l == "高潮" and cand != "高潮":
                cand = rep_cont
        elif ps == "divergence" and cs == "divergence":
            div_cont = "强分歧延续" if final <= -3.5 else "弱分歧延续"
            if prev_l in {"弱分歧", "强分歧"}:
                if cand == "冰点" and direct_ice:
                    pass
                elif final <= -2:
                    cand = div_cont
            elif prev_l in {"强分歧延续", "弱分歧延续"}:
                cand = "冰点" if (cand == "冰点" and hard_ice) else div_cont
            elif prev_l == "冰点" and cand != "冰点":
                cand = div_cont
        labels[td] = cand

    result: dict[str, dict] = {}
    for i, td in enumerate(days):
        prev_td = days[i - 1] if i > 0 else ""
        prev_l = labels[prev_td] if prev_td else ""
        combo = _classify_abcd(prev_l, labels[td])
        res_ok = False
        if prev_td:
            turn_ok = market_by_day[td]["turnover_yi"] <= market_by_day[prev_td]["turnover_yi"] * 1.03
            r12, pr12 = limit_by_day[td]["rate_1to2"], limit_by_day[prev_td]["rate_1to2"]
            r23, pr23 = limit_by_day[td]["rate_2to3"], limit_by_day[prev_td]["rate_2to3"]
            res_ok = bool(turn_ok and None not in (r12, pr12, r23, pr23) and (r12 - pr12 >= 0.02) and (r23 - pr23 >= 0.02))
        outlook = _forecast_next_phase(prev_l, labels[td], trends[td], combo, res_ok, [labels[k] for k in days[: i + 1]])
        result[td] = {
            "score": scores[td],
            "label": labels[td],
            "trend": trends[td],
            "combo": combo,
            "outlook_mark": outlook["mark"],
            "outlook_pred": outlook["pred"],
            "outlook_conf": outlook["conf"],
            "outlook_notes": outlook["notes"],
        }
    return result


def _downgrade_l2(label: str) -> str:
    order = [
        "情绪强高潮", "情绪弱高潮", "情绪强修复延续", "情绪弱修复延续",
        "情绪强修复", "情绪弱修复", "情绪弱分歧", "情绪强分歧",
        "情绪弱分歧延续", "情绪强分歧延续", "情绪弱冰点", "情绪强冰点",
    ]
    if label in order and order.index(label) < len(order) - 1:
        return order[order.index(label) + 1]
    return label


def compute_layer2_series(days: list[str], market_by_day: dict[str, dict], limit_by_day: dict[str, dict], l1_by_day: dict[str, dict]) -> dict[str, dict]:
    """Compute Layer 2 short-term emotion score, strength index, label, warnings & outlook."""
    raw_scores: dict[str, float] = {}
    total_scores: dict[str, float] = {}
    labels: dict[str, str] = {}
    result: dict[str, dict] = {}

    repair_set = {"情绪强修复", "情绪弱修复"}
    repair_cont_set = {"情绪强修复延续", "情绪弱修复延续"}
    climax_set = {"情绪强高潮", "情绪弱高潮"}
    div_set = {"情绪强分歧", "情绪弱分歧"}
    div_cont_set = {"情绪强分歧延续", "情绪弱分歧延续"}
    ice_set = {"情绪强冰点", "情绪弱冰点"}

    for i, td in enumerate(days):
        prev_td = days[i - 1] if i > 0 else ""
        m = market_by_day[td]
        lim = limit_by_day[td]
        up_cnt, down_cnt = m["up"], m["down"]
        zt_cnt, dt_cnt = lim["limit_up"], lim["limit_down"]
        lb_cnt, lb_h = lim["lb_count"], lim["lb_height"]
        r12, r23, r34 = lim["rate_1to2"], lim["rate_2to3"], lim["rate_3to4"]
        seal_3p, zb_rate = lim["seal_rate_3p"], lim["zhaban_rate"]

        f1 = 1.0 if up_cnt > 3500 else (-1.0 if down_cnt > 3500 else 0.0)
        f2 = 0.0
        if zt_cnt >= 80 and dt_cnt <= 10:
            f2 += 1.5
        elif zt_cnt >= 60 and dt_cnt <= 20:
            f2 += 1.0
        elif zt_cnt >= 40 and dt_cnt <= 15:
            f2 += 0.5
        if dt_cnt >= 60:
            f2 -= 2.0
        elif dt_cnt >= 40:
            f2 -= 1.5
        elif dt_cnt >= 30:
            f2 -= 1.0
        if zt_cnt >= 60 and dt_cnt >= 40:
            f2 -= 1.0

        f3 = 1.0 if (lb_cnt > 20 and lb_h >= 5) else (-1.0 if (lb_cnt < 10 or lb_h <= 2) else 0.0)
        f4 = 0.0
        if r12 is not None and r23 is not None:
            if r12 >= 0.40 and r23 >= 0.32:
                f4 += 1.5
            elif r12 >= 0.30 and r23 >= 0.22:
                f4 += 1.0
            elif r12 >= 0.22 and r23 >= 0.16:
                f4 += 0.5
            elif r12 < 0.12 and r23 < 0.12:
                f4 -= 1.5
            elif r12 < 0.15 or r23 < 0.15:
                f4 -= 0.5
        if r34 is not None:
            if r34 >= 0.35:
                f4 += 0.8
            elif r34 >= 0.20:
                f4 += 0.4
            elif r34 < 0.08:
                f4 -= 0.4
        if prev_td:
            pr12, pr23 = limit_by_day[prev_td]["rate_1to2"], limit_by_day[prev_td]["rate_2to3"]
            if r12 is not None and pr12 is not None:
                f4 += 0.3 if (r12 - pr12 >= 0.10) else (-0.3 if (r12 - pr12 <= -0.10) else 0.0)
            if r23 is not None and pr23 is not None:
                f4 += 0.3 if (r23 - pr23 >= 0.08) else (-0.3 if (r23 - pr23 <= -0.08) else 0.0)
        f4 = max(-1.5, min(1.5, f4))
        f5 = float(lim["mainline_factor"])
        f6 = float(lim["core_factor"])

        factors = [f1, f2, f3, f4, f5, f6]
        raw = sum(factors)
        raw_scores[td] = raw

        score_adj = inertia_adj = 0.0
        if prev_td:
            prev_raw = raw_scores[prev_td]
            delta = raw - prev_raw
            if delta >= 3:
                score_adj = 1.0
            elif delta >= 2:
                score_adj = 0.5
            elif delta <= -3:
                score_adj = -1.0
            elif delta <= -2:
                score_adj = -0.5
            if prev_raw >= 2.5 and raw >= 0:
                inertia_adj = 0.4
            elif prev_raw <= -2.5 and raw <= 0:
                inertia_adj = -0.4

        score = raw + score_adj + inertia_adj
        improve_cnt = sum(1 for x in factors if x > 0)
        weak_cnt = sum(1 for x in factors if x < 0)

        strength = (lb_h * seal_3p) if seal_3p is not None else None
        warnings: list[str] = []
        if r12 is not None and r23 is not None and seal_3p is not None and r12 > 0.35 and r23 > 0.30 and seal_3p >= 0.60:
            strength += 0.5
            warnings.append("晋级共振")
        if r12 is not None and r23 is not None and r12 < 0.15 and r23 < 0.15:
            if strength is not None:
                strength = max(0.0, strength - 0.5)
            warnings.append("衰竭加速")
        if r12 is not None and r23 is not None and r12 > 0.35 and r23 < 0.15:
            warnings.append("虚胖")
        if r12 is not None and r34 is not None and r12 < 0.15 and r34 >= 0.20:
            warnings.append("结构性")
        if lim["mainline_factor"] < 0:
            warnings.append("主线散乱")
        for pr in lim.get("prev_leader_risks", []):
            warnings.append(pr)
        if lim["core_hint"] != "-" and lim["core_hint"] not in warnings:
            warnings.append(lim["core_hint"])

        seq5 = [market_by_day[k]["turnover_yi"] for k in days[max(0, i - 4): i + 1]]
        prev_zt = limit_by_day[prev_td]["limit_up"] if prev_td else 0
        if len(seq5) >= 5 and m["turnover_yi"] >= max(seq5) and zt_cnt <= prev_zt:
            warnings.append("放量滞涨")

        total_score = score + (strength if strength is not None else 0.0)
        total_scores[td] = total_score
        if prev_td:
            dtot = total_score - total_scores[prev_td]
            if dtot >= 1.5:
                warnings.append("较昨转强")
            elif dtot <= -1.5:
                warnings.append("较昨转弱")

        polar_div = (down_cnt >= 4200) or (dt_cnt >= 50) or (zt_cnt >= 60 and dt_cnt >= 40 and up_cnt <= 2000)
        rep_confirm = (dt_cnt <= 15) and (down_cnt <= 3000) and (up_cnt >= 3000 or ((zt_cnt - dt_cnt) >= 50 and up_cnt >= 2500))
        prev_lb = limit_by_day[prev_td]["lb_count"] if prev_td else 0

        pick_rep = lambda sc: "情绪强修复" if sc >= 3 else "情绪弱修复"
        pick_div = lambda sc: "情绪强分歧" if sc <= -3 else "情绪弱分歧"
        pick_climax = lambda sc, st: "情绪强高潮" if (sc >= 5 or (st is not None and st >= 5.0)) else "情绪弱高潮"

        if polar_div:
            label = "情绪强分歧"
            warnings.append("极化分歧")
        elif strength is not None and total_score >= 8.0 and strength >= 4.0 and zt_cnt >= 90 and up_cnt >= 4000:
            label = pick_climax(total_score, strength)
        elif strength is not None and strength >= 4.0 and total_score >= 6.0 and lb_cnt >= max(10, int(prev_lb * 1.10)):
            label = pick_climax(total_score, strength)
        elif up_cnt > 4000 and zt_cnt < 40 and r12 is not None and r12 < 0.20:
            label = pick_rep(score)
            warnings.append("普涨无赚钱效应")
        elif weak_cnt >= 4 and zb_rate is not None and zb_rate > 0.50 and total_score <= 1.5:
            label = pick_div(score)
        elif improve_cnt >= 4 and strength is not None and strength >= 2.2:
            label = pick_rep(score)
        elif score >= 1.0 or (total_score >= 3.0 and up_cnt >= 3300 and zt_cnt >= 50):
            label = pick_rep(score)
        elif score <= -1.5 and total_score <= 1.5:
            label = pick_div(score)
        else:
            label = "情绪弱分歧"

        if (not polar_div) and rep_confirm:
            if total_score >= 7.0:
                label = "情绪强修复"
            elif label in div_set:
                label = pick_rep(score)

        prev_l = labels[prev_td] if prev_td else ""
        if label in repair_set and prev_l in (repair_set | repair_cont_set | climax_set):
            if (r12 is not None and r23 is not None and r12 > 0.30 and r23 > 0.20) or total_score >= 6.0:
                label = "情绪强修复延续" if score >= 3.5 else "情绪弱修复延续"
        if label in div_set and prev_l in (div_set | div_cont_set | ice_set):
            if (r12 is not None and r23 is not None and r12 < 0.15 and r23 < 0.20) or (score <= -2.0 and total_score <= 1.0):
                label = "情绪强分歧延续" if score <= -3.5 else "情绪弱分歧延续"
        if label in (div_set | div_cont_set | ice_set) and prev_l in (div_set | div_cont_set | ice_set) and lb_h <= 2 and dt_cnt > 30 and total_score <= 0.0:
            label = "情绪强冰点" if (score <= -5 or dt_cnt >= 50) else "情绪弱冰点"

        if lb_h >= 7 and r34 is not None and r34 < 0.20:
            warnings.append("高位衰竭")
            label = _downgrade_l2(label)
        if up_cnt > 4000 and lb_h <= 3:
            warnings.append("普涨虚高")
            label = _downgrade_l2(label)
        if i >= 2 and label == labels[days[i - 1]] == labels[days[i - 2]]:
            warnings.append("事不过三(E)")

        labels[td] = label
        disp_label = label.removeprefix("情绪")
        clean_warnings = list(dict.fromkeys(w for w in warnings if w))

        combo = _classify_abcd(prev_l, label)
        res_ok = False
        if prev_td:
            turn_ok = m["turnover_yi"] <= market_by_day[prev_td]["turnover_yi"] * 1.03
            pr12, pr23 = limit_by_day[prev_td]["rate_1to2"], limit_by_day[prev_td]["rate_2to3"]
            res_ok = bool(turn_ok and None not in (r12, pr12, r23, pr23) and (r12 - pr12 >= 0.02) and (r23 - pr23 >= 0.02))
        outlook = _forecast_next_phase(prev_l, label, l1_by_day[td]["trend"], combo, res_ok, [labels[k] for k in days[: i + 1]])
        if any(w in clean_warnings for w in ("极化分歧", "放量滞涨", "虚胖", "高位衰竭")) or lim.get("prev_leader_risks"):
            outlook["conf"] = max(35, outlook["conf"] - 5)

        result[td] = {
            "score": round(score, 2),
            "total_score": round(total_score, 2),
            "strength": round_opt(strength, 2),
            "label": disp_label,
            "warnings": clean_warnings,
            "mainline_themes": lim["mainline_themes"],
            "core_feedback": lim["core_hint"],
            "today_leader_hint": lim["today_leader_hint"],
            "prev_leaders": lim["prev_leaders"],
            "today_leaders": lim["today_leaders"],
            "prev_leader_risks": lim["prev_leader_risks"],
            "outlook_mark": outlook["mark"],
            "outlook_pred": outlook["pred"],
            "outlook_conf": outlook["conf"],
            "outlook_notes": outlook["notes"],
        }
    return result


# ── 4. DC Board (行业/概念) Full-Sample Dual-Window Trend Engine ───────────────

def _score_board_window(dates: list[str], closes: list[float], vols: list[float], amounts: list[float], market_amount_map: dict[str, float]) -> tuple[float, float, float, float | None]:
    if len(closes) < 5:
        return -1.0, 0.0, 0.0, None
    obv = calc_obv(closes, vols)
    avg_amt = sum(amounts) / len(amounts)
    avg_vol = sum(vols) / len(vols)
    sa = linear_slope(amounts) / avg_amt * 100.0 if avg_amt > 0 else 0.0
    so = linear_slope(obv) / avg_vol * 100.0 if avg_vol > 0 else 0.0

    ratios = [amt / market_amount_map[d] for d, amt in zip(dates, amounts) if market_amount_map.get(d, 0) > 0]
    sr = linear_slope(ratios) if len(ratios) >= max(3, len(dates) // 3) else None

    score = 0.0
    if sr is not None:
        score += SCORE_WEIGHT_RATIO if sr > 0 else 0.0
    else:
        score += SCORE_WEIGHT_RATIO * 0.5
    score += SCORE_WEIGHT_AMOUNT if sa > 0 else 0.0
    score += SCORE_WEIGHT_OBV if so > 0 else 0.0
    return score, sa, so, sr


def build_board_rankings(
    days: list[str],
    series_by_code: dict[str, list[dict]],
    index_meta: dict[str, dict],
    market_amount_yuan: dict[str, float],
    moneyflow_latest: dict[str, dict],
    moneyflow_5d_yi: dict[str, float],
) -> dict:
    """Compute dual-window trend score & moneyflow for ALL comparable 行业/概念 boards."""
    rows: list[dict] = []
    star_count = watch_count = inflow_pos_count = 0

    for code, daily_list in series_by_code.items():
        if len(daily_list) != len(days):
            continue
        meta = index_meta.get(code, {})
        name = str(meta.get("name") or daily_list[-1].get("name") or "").strip()
        if not name:
            continue

        changes = [r["pct_change"] for r in daily_list]
        closes = [r["close"] for r in daily_list]
        vols = [r["vol"] for r in daily_list]
        amounts = [r["amount"] for r in daily_list]

        sc20, sa20, so20, sr20 = _score_board_window(days, closes, vols, amounts, market_amount_yuan)
        sc10, sa10, so10, sr10 = _score_board_window(days[-10:], closes[-10:], vols[-10:], amounts[-10:], market_amount_yuan)
        if sc10 > sc20:
            best_sc, best_sa, best_so, best_sr, best_win = sc10, sa10, so10, sr10, 10
        else:
            best_sc, best_sa, best_so, best_sr, best_win = sc20, sa20, so20, sr20, 20

        mf = moneyflow_latest.get(code, {})
        inflow_yi = mf.get("net_amount_yi")
        inflow_rate = mf.get("net_amount_rate")
        inflow5_yi = moneyflow_5d_yi.get(code)
        latest_pct = changes[-1]

        mf_confirm = bool(inflow_yi is not None and inflow_yi > 0 and latest_pct > 0)
        if mf_confirm:
            best_sc += SCORE_WEIGHT_MONEYFLOW
        if inflow_yi is not None and inflow_yi > 0:
            inflow_pos_count += 1

        mark = "★" if best_sc >= BOARD_MIN_SCORE else ("△" if (best_sa > 0 or best_so > 0 or (best_sr is not None and best_sr > 0)) else "")
        if mark == "★":
            star_count += 1
        elif mark == "△":
            watch_count += 1

        mkt_latest = market_amount_yuan.get(days[-1], 0.0)
        amt_ratio_pct = round(amounts[-1] / mkt_latest * 100.0, 2) if mkt_latest > 0 and amounts[-1] > 0 else None
        up_num = opt_float(meta.get("up_num"))
        down_num = opt_float(meta.get("down_num"))
        up_ratio = round(up_num / (up_num + down_num) * 100.0, 1) if (up_num is not None and down_num is not None and (up_num + down_num) > 0) else None
        turnover_rate = opt_float(meta.get("turnover_rate")) or opt_float(daily_list[-1].get("turnover_rate"))

        rows.append({
            "ts_code": code,
            "name": name,
            "mark": mark,
            "trend_score": round(best_sc, 2),
            "score20": round(sc20, 2),
            "score10": round(sc10, 2),
            "accel": round(sc10 - sc20, 2),
            "best_window": best_win,
            "ratio_up": bool(best_sr is not None and best_sr > 0),
            "obv_up": bool(best_so > 0),
            "amount_up": bool(best_sa > 0),
            "mf_confirm": mf_confirm,
            "pct_today": round(latest_pct, 2),
            "return5": cumulative_return(changes[-5:]),
            "return20": cumulative_return(changes),
            "up_days": sum(c > 0 for c in changes),
            "amount_yi": round(amounts[-1] / 1e8, 1) if amounts[-1] > 0 else None,
            "amount_ratio_pct": amt_ratio_pct,
            "turnover_rate": round_opt(turnover_rate, 2),
            "up_ratio_pct": up_ratio,
            "inflow_yi": round_opt(inflow_yi, 2),
            "inflow_rate": round_opt(inflow_rate, 2),
            "inflow5_yi": round_opt(inflow5_yi, 2),
            "leading": str(meta.get("leading") or "").strip(),
            "leading_pct": round_opt(opt_float(meta.get("leading_pct")), 2),
        })

    items = sorted(rows, key=lambda r: (-r["trend_score"], -r["accel"], -(r["inflow_yi"] if r["inflow_yi"] is not None else -1e9), -r["return20"], r["name"]))
    by20 = sorted(rows, key=lambda r: (-r["return20"], r["name"]))[:15]
    by5 = sorted(rows, key=lambda r: (-r["return5"], r["name"]))[:15]

    return {
        "summary": {
            "total": len(items),
            "star_count": star_count,
            "watch_count": watch_count,
            "inflow_pos_count": inflow_pos_count,
        },
        "items": items,
        "by20": by20,
        "by5": by5,
    }


# ── 5. DC Theme (题材) Full-Sample Prediction, Risk & Resonance Engine ────────

def _score_theme_window(window_rows: list[dict]) -> tuple[float, float, float, float, float, float, float, float]:
    if len(window_rows) < 5:
        return -1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    hots = [r["hot"] for r in window_rows]
    strengths = [r["strength"] for r in window_rows]
    ranks = [r["sort"] for r in window_rows]
    limits = [r["z_t_num"] for r in window_rows]
    inflows = [r["main_change_yi"] for r in window_rows]
    pcts = [r["pct_change"] for r in window_rows]

    hot_mean = sum(hots) / len(hots)
    str_mean = sum(strengths) / len(strengths)
    lim_mean = sum(limits) / len(limits)
    inf_mean = sum(inflows) / len(inflows)
    pct_mean = sum(pcts) / len(pcts)

    hot_s = linear_slope(hots) / hot_mean * 100.0 if hot_mean > 0 else 0.0
    str_s = linear_slope(strengths) / str_mean * 100.0 if str_mean > 0 else 0.0
    rank_s = linear_slope(ranks)
    lim_s = linear_slope(limits) / max(lim_mean, 1.0) * 100.0
    inf_s = linear_slope(inflows)

    score = 0.0
    if hot_s > 0:
        score += THEME_W_HOT
    if str_s > 0:
        score += THEME_W_STRENGTH
    if rank_s < 0:
        score += THEME_W_RANK
    if lim_s > 0 or limits[-1] >= 1:
        score += THEME_W_LIMIT
    if inf_mean > 0:
        score += THEME_W_INFLOW_MEAN
    if inf_s > 0.02:
        score += THEME_W_INFLOW_SLOPE
    if pct_mean > 0:
        score += THEME_W_PCT

    return score, hot_s, str_s, rank_s, lim_s, inf_s, pct_mean, inf_mean


def build_theme_analysis(days: list[str], series_by_code: dict[str, list[dict]]) -> dict:
    """Compute dual-window theme scores, acceleration, prediction tags, risks & resonance axes for ALL valid themes."""
    all_rows: list[dict] = []
    tier_counts = Counter()

    for code, daily_list in series_by_code.items():
        if len(daily_list) != len(days):
            continue
        name = str(daily_list[-1]["name"]).strip()
        if is_excluded_dc_theme(name):
            continue

        sc20, hot20, str20, rank20, lim20, inf20, pctm20, infm20 = _score_theme_window(daily_list)
        sc10, hot10, str10, rank10, lim10, inf10, pctm10, infm10 = _score_theme_window(daily_list[-10:])
        if sc10 > sc20:
            best_sc, hot_s, str_s, rank_s, lim_s, inf_s = sc10, hot10, str10, rank10, lim10, inf10
        else:
            best_sc, hot_s, str_s, rank_s, lim_s, inf_s = sc20, hot20, str20, rank20, lim20, inf20

        latest = daily_list[-1]
        tail5 = daily_list[-5:]
        changes = [r["pct_change"] for r in daily_list]
        pct5_avg = sum(r["pct_change"] for r in tail5) / len(tail5)
        inf5_avg = sum(r["main_change_yi"] for r in tail5) / len(tail5)
        inf5_sum = sum(r["main_change_yi"] for r in tail5)
        lim5_avg = sum(r["z_t_num"] for r in tail5) / len(tail5)

        latest_inflow = latest["main_change_yi"]
        latest_pct = latest["pct_change"]
        latest_limit = latest["z_t_num"]
        latest_hot = latest["hot"]
        latest_str = latest["strength"]
        latest_rank = latest["sort"]

        mf_confirm = latest_inflow > 0 and latest_pct > 0
        final_sc = best_sc + (0.4 if mf_confirm else 0.0)
        accel = sc10 - sc20

        mark = "★" if final_sc >= THEME_MIN_SCORE else ("△" if (hot_s > 0 or str_s > 0 or rank_s < 0 or inf_s > 0) else "")
        heat_ok = hot_s > 0 or str_s > 0 or rank_s < 0
        fund_ok = inf5_avg > 0 or latest_inflow > 0
        trigger_ok = lim5_avg >= 0.6 or latest_limit >= 1 or mf_confirm

        crowding = latest_rank <= THEME_CROWD_RANK and latest_hot >= THEME_CROWD_HOT and latest_str >= THEME_CROWD_STRENGTH
        fading = (
            accel <= THEME_ACCEL_WEAK
            or (pct5_avg < 0 and latest_pct <= 0)
            or (inf5_avg < 0 and latest_inflow < 0)
        )
        long_strong = sc20 >= THEME_MIN_SCORE and sc10 >= THEME_MIN_SCORE - 0.3 and accel > THEME_ACCEL_WEAK
        short_breakout = sc10 >= THEME_MIN_SCORE and (sc20 < THEME_MIN_SCORE or accel >= THEME_ACCEL_STRONG)

        risks: list[str] = []
        if crowding:
            risks.append("高位拥挤")
        if inf5_avg < 0 and latest_inflow < 0:
            risks.append("资金转弱")
        if rank_s > 0:
            risks.append("排名走弱")
        if pct5_avg < 0 and latest_pct <= 0:
            risks.append("短线回撤")
        risk_text = " / ".join(risks[:2]) if risks else "—"

        if crowding and fading and mark == "★":
            prediction, pred_order = "高位分歧", 3
        elif long_strong and heat_ok and (fund_ok or trigger_ok):
            prediction, pred_order = "主升延续", 0
        elif short_breakout and heat_ok and (fund_ok or trigger_ok):
            prediction, pred_order = ("低位启动", 1) if mark == "★" else ("启动观察", 2)
        elif mark == "★":
            prediction, pred_order = "轮动强化", 2
        elif mark == "△" and heat_ok and (fund_ok or trigger_ok):
            prediction, pred_order = "启动观察", 2
        elif mark == "△":
            prediction, pred_order = "普通跟踪", 4
        else:
            prediction, pred_order = "普通跟踪", 5

        if prediction == "主升延续":
            watch_level = "延续池"
        elif mark == "★" and prediction in {"低位启动", "轮动强化", "高位分歧"}:
            watch_level = "强势池"
        elif prediction == "启动观察":
            watch_level = "观察池"
        else:
            watch_level = ""

        if watch_level:
            tier_counts[watch_level] += 1

        if final_sc >= 4.2 and latest_rank <= 100 and latest_limit >= 3 and latest_inflow > 0:
            stage = "高潮"
        elif accel >= 0.6 and 1 <= latest_limit <= 4 and not crowding and final_sc >= 2.8:
            stage = "发酵"
        elif accel >= 0.8 and final_sc >= 2.4 and latest_inflow > 0:
            stage = "衔接"
        elif final_sc < 2.5 and latest_inflow <= 0 and len(risks) >= 2:
            stage = "退潮"
        else:
            stage = "震荡"

        axis = classify_resonance_axis(name)
        all_rows.append({
            "theme_code": code,
            "name": name,
            "axis": axis,
            "mark": mark,
            "watch_level": watch_level,
            "prediction": prediction,
            "pred_order": pred_order,
            "stage": stage,
            "risk": risk_text,
            "risk_count": len(risks),
            "trend_score": round(final_sc, 2),
            "score20": round(sc20, 2),
            "score10": round(sc10, 2),
            "accel": round(accel, 2),
            "pct_today": round(latest_pct, 2),
            "return5": cumulative_return(changes[-5:]),
            "return20": cumulative_return(changes),
            "up_days": sum(c > 0 for c in changes),
            "limit_up": int(round(latest_limit)),
            "limit_up_5d": round(lim5_avg, 1),
            "inflow_yi": round(latest_inflow, 2),
            "inflow5_yi": round(inf5_sum, 2),
            "hot": round(latest_hot, 0),
            "rank": int(round(latest_rank)),
            "rank_up": rank_s < 0,
            "lead_stock": latest["lead_stock"],
            "lead_stock_pct": round_opt(latest["lead_stock_pct"], 2),
        })

    active = [r for r in all_rows if r["watch_level"] in {"延续池", "强势池"} and not ("高位拥挤" in r["risk"] and "排名走弱" in r["risk"])]
    if not active:
        active = sorted(all_rows, key=lambda r: (-r["trend_score"], -r["return20"]))[:20]

    axis_groups: dict[str, list[dict]] = defaultdict(list)
    for r in active:
        if r["axis"] != "其他主线":
            axis_groups[r["axis"]].append(r)

    resonance_axes = sorted(
        (
            {
                "axis": axis,
                "count": len(grp),
                "avg_score": round(sum(x["trend_score"] for x in grp) / len(grp), 2),
                "avg_ret5": round(sum(x["return5"] for x in grp) / len(grp), 2),
                "top_themes": [x["name"] for x in sorted(grp, key=lambda t: (t["pred_order"], -t["trend_score"], -t["inflow5_yi"]))[:4]],
            }
            for axis, grp in axis_groups.items()
        ),
        key=lambda a: (-a["count"], -a["avg_score"], -a["avg_ret5"]),
    )[:6]

    primary_axis = resonance_axes[0]["axis"] if resonance_axes else ""

    def _master_key(r: dict):
        axis_bonus = 0.5 if (primary_axis and r["axis"] == primary_axis) else 0.0
        return (
            -(r["trend_score"] + axis_bonus),
            r["pred_order"],
            -r["inflow5_yi"],
            -r["return5"],
            r["name"],
        )

    master_candidates = sorted(active, key=_master_key)
    main_theme = None
    if master_candidates:
        m = master_candidates[0]
        main_theme = {
            "name": m["name"],
            "axis": m["axis"],
            "stage": m["stage"],
            "prediction": m["prediction"],
            "risk": m["risk"],
            "score": m["trend_score"],
            "return5": m["return5"],
            "inflow_yi": m["inflow_yi"],
            "lead_stock": m["lead_stock"],
            "lead_stock_pct": m["lead_stock_pct"],
        }

    watch_pool = sorted(
        (
            r for r in all_rows
            if (not main_theme or r["name"] != main_theme["name"])
            and r["prediction"] in {"低位启动", "启动观察", "轮动强化"}
            and r["accel"] > 0
            and r["return5"] > 0
            and r["risk_count"] <= 1
        ),
        key=lambda r: (-r["accel"], -r["trend_score"], -r["inflow_yi"], r["name"]),
    )[:4]
    watch_themes = [
        {"name": w["name"], "axis": w["axis"], "prediction": w["prediction"], "accel": w["accel"], "risk": w["risk"], "return5": w["return5"]}
        for w in watch_pool
    ]

    items = sorted(all_rows, key=lambda r: (r["pred_order"], -r["trend_score"], -r["accel"], -r["inflow_yi"], r["name"]))
    by20 = sorted(all_rows, key=lambda r: (-r["return20"], r["name"]))[:15]
    by5 = sorted(all_rows, key=lambda r: (-r["return5"], r["name"]))[:15]

    return {
        "summary": {
            "total": len(items),
            "continue_count": tier_counts.get("延续池", 0),
            "strong_count": tier_counts.get("强势池", 0),
            "watch_count": tier_counts.get("观察池", 0),
        },
        "items": items,
        "by20": by20,
        "by5": by5,
        "main_theme": main_theme,
        "watch_themes": watch_themes,
        "resonance_axes": resonance_axes,
    }


# ── 6. Next-Day Stock Candidates (next_day_buy_candidates) ────────────────────

def _parse_hm_orgs(raw) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    s = str(raw).strip()
    if s.startswith("[") and s.endswith("]"):
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except json.JSONDecodeError:
            pass
    return [x.strip() for x in s.replace(",", "、").split("、") if x.strip()]


def _normalize_seat(text) -> str:
    s = re.sub(r"\s+", "", str(text or "").strip())
    for tok in ("股份有限公司", "有限责任公司", "证券营业部", "营业部"):
        s = s.replace(tok, "")
    return s


def _is_pure_hm(name: str) -> bool:
    return bool(name) and not any(k in name for k in ("机构", "股通", "专用", "量化"))


def _classify_seat(exalter: str, hm_names: list[str]) -> str:
    text = f"{exalter} {' '.join(hm_names)}"
    if "机构" in text:
        return "机构"
    if "股通" in text:
        return "股通"
    if "量化" in text:
        return "量化"
    if any(_is_pure_hm(n) for n in hm_names):
        return "纯游资"
    return "其他"


def _build_hm_lookup(hm_list_rows: list[dict]) -> dict[str, list[str]]:
    org_to_names: dict[str, list[str]] = defaultdict(list)
    for row in hm_list_rows:
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        for org in _parse_hm_orgs(row.get("orgs")):
            norm = _normalize_seat(org)
            if norm and name not in org_to_names[norm]:
                org_to_names[norm].append(name)
    return org_to_names


def _match_hm(exalter: str, org_to_names: dict[str, list[str]]) -> list[str]:
    seat = _normalize_seat(exalter)
    if not seat:
        return []
    if seat in org_to_names:
        return org_to_names[seat]
    out: list[str] = []
    for org, names in org_to_names.items():
        if len(org) >= 8 and (seat in org or org in seat):
            for n in names:
                if n not in out:
                    out.append(n)
    return out


def _aggregate_top_inst(rows: list[dict], org_to_names: dict[str, list[str]]) -> dict[str, dict]:
    """Aggregate top_inst rows per ts_code into seat categories & Goldman hits."""
    dedup: dict[tuple, dict] = {}
    for r in rows:
        code = str(r.get("ts_code") or "").strip()
        ex = str(r.get("exalter") or "").strip()
        if not code or not ex:
            continue
        key = (
            str(r.get("trade_date") or ""),
            code,
            ex,
            str(r.get("side") or ""),
            opt_float(r.get("buy")) or 0.0,
            opt_float(r.get("sell")) or 0.0,
            opt_float(r.get("net_buy")) or 0.0,
        )
        dedup[key] = r

    by_code: dict[str, list[dict]] = defaultdict(list)
    for r in dedup.values():
        by_code[str(r["ts_code"]).strip()].append(r)

    result: dict[str, dict] = {}
    for code, items in by_code.items():
        cat_net = Counter()
        cat_seats: dict[str, set[str]] = defaultdict(set)
        hm_set: set[str] = set()
        goldman_net = 0.0
        goldman_hit = False
        total_net = 0.0
        for r in items:
            ex = str(r.get("exalter") or "").strip()
            net = opt_float(r.get("net_buy")) or 0.0
            total_net += net
            matched = _match_hm(ex, org_to_names)
            cat = _classify_seat(ex, matched)
            cat_net[cat] += net
            cat_seats[cat].add(ex)
            for n in matched:
                if _is_pure_hm(n):
                    hm_set.add(n)
            if "高盛" in ex:
                goldman_hit = True
                goldman_net += net

        seat_parts = [
            f"{k}{len(cat_seats[k])}"
            for k in ("机构", "股通", "量化", "纯游资", "其他")
            if cat_seats[k]
        ]
        result[code] = {
            "lhb_net": total_net,
            "inst_net": cat_net["机构"],
            "connect_net": cat_net["股通"],
            "quant_net": cat_net["量化"],
            "hm_net": cat_net["纯游资"],
            "other_net": cat_net["其他"],
            "seat_count": sum(len(s) for s in cat_seats.values()),
            "seat_structure": "/".join(seat_parts),
            "hm_names": sorted(hm_set)[:4],
            "goldman_hit": goldman_hit,
            "goldman_net": goldman_net,
        }
    return result


def peer_review(basic: dict, latest: dict) -> dict:
    """Current active non-ST sample. Subtract the stock itself from its industry."""
    result = {}
    sizes, rising = Counter(), Counter()
    for code, row in latest.items():
        name = (basic.get(code) or {}).get("name")
        if not name or is_st_name(name) or not (row.get("amount") or 0) > 0 or row.get("pct_chg") is None:
            continue
        industry = (basic[code].get("industry") or "").strip()
        up = row["pct_chg"] > 0
        result[code] = dict(name=name, industry=industry, up=up)
        sizes[industry] += 1
        rising[industry] += up
    for row in result.values():
        industry = row["industry"]
        row["peers"] = sizes[industry]-1 if industry else 0
        row["peer_up"] = rising[industry]-row["up"] if industry else 0
    return result


def rally_flags(pct: float, limit_up: bool) -> list[str]:
    flags = ["涨停后接力"] if limit_up else []
    if pct >= 19.5:
        flags.append("高波动")
    elif pct >= 9.8 and not limit_up:
        flags.append("大幅上涨")
    return flags


def build_next_day_candidates(
    days: list[str],
    stock_basic_map: dict[str, dict],
    daily_stock_history: dict[str, dict[str, dict]],
    daily_basic_latest: dict[str, dict],
    moneyflow_dc_latest: dict[str, dict],
    moneyflow_ths_latest: dict[str, dict],
    top_inst_latest: list[dict],
    top_inst_prev2d: list[dict],
    hm_detail_latest: list[dict],
    hm_list_rows: list[dict],
    theme_cons_map: dict[str, list[dict]],
    top_themes_meta: dict[str, dict],
    zt_codes_latest: set[str],
    kcb50_pct_today: float | None = None,
    max_items: int | None = None,
) -> dict:
    """Build scored next_day_buy_candidates stock table faithfully matching analyze_next_day_buy_candidates.py."""
    latest_day = days[-1]
    days5 = days[-5:]
    org_to_names = _build_hm_lookup(hm_list_rows)
    lhb_cur = _aggregate_top_inst(top_inst_latest, org_to_names)
    lhb_prev = _aggregate_top_inst(top_inst_prev2d, org_to_names)

    hm_det_by_code: dict[str, dict] = {}
    for r in hm_detail_latest:
        code = str(r.get("ts_code") or "").strip()
        if not code:
            continue
        rec = hm_det_by_code.setdefault(code, {"net": 0.0, "buy": 0.0, "names": []})
        rec["net"] += opt_float(r.get("net_amount")) or 0.0
        rec["buy"] += opt_float(r.get("buy_amount")) or 0.0
        hn = str(r.get("hm_name") or "").strip()
        if hn and hn not in rec["names"]:
            rec["names"].append(hn)

    # Map stock -> active themes from dc_concept_cons of top active themes
    stock_themes: dict[str, list[tuple[str, str]]] = defaultdict(list)  # code -> [(theme_name, watch_level)]
    for tcode, cons_rows in theme_cons_map.items():
        tmeta = top_themes_meta.get(tcode, {})
        tname = str(tmeta.get("name") or "").strip()
        wlevel = str(tmeta.get("watch_level") or "")
        if not tname:
            continue
        for crow in cons_rows:
            scode = str(crow.get("ts_code") or "").strip()
            if scode:
                stock_themes[scode].append((tname, wlevel))

    latest_daily = daily_stock_history.get(latest_day, {})

    # Candidate universe: union of (1) main-theme constituents, (2) strong net-inflow stocks, (3) 3-day LHB/HM, (4) limit-ups
    dc_pool_codes: set[str] = set()
    for scode, tlist in stock_themes.items():
        if scode not in latest_daily:
            continue
        dc_mf = moneyflow_dc_latest.get(scode, {})
        ths_mf = moneyflow_ths_latest.get(scode, {})
        pct = latest_daily[scode]["pct_chg"]
        if (dc_mf.get("net_amount") or 0) > 0 or (ths_mf.get("net_amount") or 0) > 0 or pct >= 3.0 or scode in zt_codes_latest:
            dc_pool_codes.add(scode)
    dc_pool_codes.update(c for c in zt_codes_latest if c in latest_daily)

    # Net-inflow pool: net_amount_rate >= 3.0% and positive net_amount (top 180 by net_amount)
    inflow_ranked = [
        (code, mf["net_amount"], mf["net_amount_rate"])
        for code, mf in moneyflow_dc_latest.items()
        if code in latest_daily and (mf.get("net_amount") or 0) > 0 and (mf.get("net_amount_rate") or 0) >= 3.0
    ]
    inflow_ranked.sort(key=lambda x: (-x[1], -x[2]))
    net_inflow_codes = {code for code, _, _ in inflow_ranked[:180]}

    lhb_codes = {c for c in (set(lhb_cur) | set(lhb_prev) | set(hm_det_by_code)) if c in latest_daily}
    universe = dc_pool_codes | net_inflow_codes | lhb_codes

    raw_rows: list[dict] = []
    for code in sorted(universe):
        d_today = latest_daily.get(code)
        if not d_today or d_today["amount"] <= 0:
            continue
        sb = stock_basic_map.get(code, {})
        dc_mf = moneyflow_dc_latest.get(code, {})
        ths_mf = moneyflow_ths_latest.get(code, {})
        db = daily_basic_latest.get(code, {})
        name = str(sb.get("name") or dc_mf.get("name") or ths_mf.get("name") or "").strip() or code
        if is_st_name(name):
            continue

        pct_today = d_today["pct_chg"]
        amt_today_qian = d_today["amount"]  # 千元
        amt_yi = amt_today_qian / 100_000.0

        # 5-day return & volume ratio from already-fetched daily_stock_history
        pcts5 = [daily_stock_history[d][code]["pct_chg"] for d in days5 if code in daily_stock_history.get(d, {})]
        ret5 = cumulative_return(pcts5) if pcts5 else pct_today
        prior_amts = [daily_stock_history[d][code]["amount"] for d in days[-6:-1] if code in daily_stock_history.get(d, {}) and daily_stock_history[d][code]["amount"] > 0]
        vol_ratio5 = round(amt_today_qian / (sum(prior_amts) / len(prior_amts)), 2) if prior_amts else None

        # Moneyflow (both moneyflow_dc and moneyflow_ths are in 万元!)
        dc_net_wan = dc_mf.get("net_amount")
        dc_elg_wan = dc_mf.get("buy_elg_amount")
        dc_net_rate = dc_mf.get("net_amount_rate")
        ths_net_wan = ths_mf.get("net_amount")
        ths_d5_wan = ths_mf.get("net_d5_amount")
        ths_lg_wan = ths_mf.get("buy_lg_amount")

        day_flow_wan = dc_net_wan if dc_net_wan is not None else ths_net_wan
        # Net inflow / turnover (%)
        if dc_net_rate is not None:
            inflow_turn_pct = dc_net_rate
        elif day_flow_wan is not None and amt_today_qian > 0:
            inflow_turn_pct = (day_flow_wan * 10.0) / amt_today_qian * 100.0  # 万元 / (千元/10)
        else:
            inflow_turn_pct = None

        circ_mv_wan = db.get("circ_mv")  # 万元
        d5_mv_pct = (ths_d5_wan / circ_mv_wan * 100.0) if (ths_d5_wan is not None and circ_mv_wan and circ_mv_wan > 0) else None
        turnover_f = db.get("turnover_rate_f") or db.get("turnover_rate")

        lc = lhb_cur.get(code, {})
        lp = lhb_prev.get(code, {})
        hmd = hm_det_by_code.get(code, {})

        tlist = stock_themes.get(code, [])
        theme_names = list(dict.fromkeys(t for t, _ in tlist))[:3]
        has_mainline = any(wl == "延续池" for _, wl in tlist)
        has_strong = any(wl == "强势池" for _, wl in tlist)

        sources: list[str] = []
        if code in dc_pool_codes:
            if has_mainline:
                sources.append("主线题材")
            elif has_strong:
                sources.append("强势题材")
            elif code in zt_codes_latest:
                sources.append("涨停池")
            else:
                sources.append("题材池")
        if code in net_inflow_codes:
            sources.append("净流入")
        if lc:
            sources.append("当日龙虎")
        elif lp:
            sources.append("前2日龙虎")
        if hmd:
            sources.append("游资明细")

        raw_rows.append({
            "ts_code": code,
            "name": name,
            "industry": str(sb.get("industry") or "").strip(),
            "from_dc": 1 if code in dc_pool_codes else 0,
            "from_inflow": 1 if code in net_inflow_codes else 0,
            "has_mainline": has_mainline,
            "has_strong": has_strong,
            "sources": "/".join(sources),
            "themes": theme_names,
            "pct_today": round(pct_today, 2),
            "return5": ret5,
            "amount_yi": round(amt_yi, 2),
            "vol_ratio5": vol_ratio5,
            "turnover_f": round_opt(turnover_f, 1),
            "circ_mv_yi": round(circ_mv_wan / 10000.0, 1) if circ_mv_wan else None,
            "outperform_kcb": bool(kcb50_pct_today is not None and pct_today > kcb50_pct_today),
            "inflow_yi": round(day_flow_wan / 10000.0, 2) if day_flow_wan is not None else None,
            "inflow_turn_pct": round_opt(inflow_turn_pct, 2),
            "d5_inflow_yi": round(ths_d5_wan / 10000.0, 2) if ths_d5_wan is not None else None,
            "d5_mv_pct": round_opt(d5_mv_pct, 2),
            "ths_lg_wan": ths_lg_wan,
            "dc_elg_wan": dc_elg_wan,
            "lhb_net": lc.get("lhb_net", 0.0),
            "inst_net": lc.get("inst_net", 0.0),
            "connect_net": lc.get("connect_net", 0.0),
            "quant_net": lc.get("quant_net", 0.0),
            "hm_net": lc.get("hm_net", 0.0),
            "other_net": lc.get("other_net", 0.0),
            "prev_lhb_net": lp.get("lhb_net", 0.0),
            "prev_inst_net": lp.get("inst_net", 0.0),
            "prev_hm_net": lp.get("hm_net", 0.0),
            "hm_det_net": hmd.get("net", 0.0),
            "hm_det_buy": hmd.get("buy", 0.0),
            "seat_structure": lc.get("seat_structure") or (f"前2日:{lp['seat_structure']}" if lp.get("seat_structure") else ""),
            "hm_names": list(dict.fromkeys((lc.get("hm_names") or []) + (hmd.get("names") or [])))[:3],
            "goldman_hit": bool(lc.get("goldman_hit") or lp.get("goldman_hit")),
            "lhb_net_yi": round(lc["lhb_net"] / 1e8, 2) if lc else None,
        })

    if not raw_rows:
        return {"summary": {"total": 0, "tier_counts": {}, "lhb_hits": 0, "goldman_hits": 0}, "items": []}

    # Percentile ranks matching score_candidates() in analyze_next_day_buy_candidates.py
    rank_fields = [
        ("inflow_turn_pct", 14.0),
        ("d5_mv_pct", 8.0),
        ("ths_lg_wan", 4.0),
        ("dc_elg_wan", 4.0),
        ("inst_net", 12.0),
        ("connect_net", 4.0),
        ("quant_net", 3.0),
        ("hm_net", 8.0),
        ("other_net", 2.0),
        ("lhb_net", 6.0),
        ("prev_lhb_net", 2.0),
        ("prev_inst_net", 1.0),
        ("prev_hm_net", 1.0),
        ("hm_det_net", 1.5),
        ("hm_det_buy", 0.5),
    ]
    ranks_by_field = {
        field: positive_percentile_ranks([r[field] for r in raw_rows])
        for field, _ in rank_fields
    }

    scored: list[dict] = []
    tier_counts = Counter()
    lhb_hits = goldman_hits = 0

    for i, r in enumerate(raw_rows):
        sc = 5.0 + r["from_dc"] * 12.0 + r["from_inflow"] * 6.0
        if r["has_mainline"]:
            sc += 5.0
        if r["has_strong"]:
            sc += 4.0
        for field, weight in rank_fields:
            sc += ranks_by_field[field][i] * weight

        flags: list[str] = []
        if r["ts_code"].endswith(".BJ"):
            flags.append("北交所")
        flags.extend(rally_flags(r["pct_today"], r["ts_code"] in zt_codes_latest))
        if r["inflow_yi"] is not None and r["inflow_yi"] < 0:
            flags.append("当日净流出")
        if r["d5_mv_pct"] is not None and r["d5_mv_pct"] < 0:
            flags.append("5日净流出")
        if r["lhb_net"] < 0:
            flags.append("龙虎榜净卖出")
        if r["prev_lhb_net"] < 0:
            flags.append("前2日龙虎净卖")
        if r["hm_det_net"] < 0:
            flags.append("游资明细净卖出")

        penalties = {
            "北交所": 4.0, "当日净流出": 5.0, "5日净流出": 4.0,
            "龙虎榜净卖出": 6.0, "前2日龙虎净卖": 2.0, "游资明细净卖出": 5.0,
        }
        for fl in flags:
            sc -= penalties.get(fl, 0.0)
        sc = round(max(0.0, min(100.0, sc)), 2)

        hard_risk = any(fl in flags for fl in ("龙虎榜净卖出", "游资明细净卖出"))
        if sc >= 75 and not hard_risk:
            tier = "A-重点观察"
        elif sc >= 60 and not hard_risk:
            tier = "B-候选"
        elif sc >= 45:
            tier = "C-跟踪"
        else:
            tier = "D-剔除"

        reasons: list[str] = []
        if r["has_mainline"]:
            reasons.append("主线题材")
        elif r["has_strong"]:
            reasons.append("强势题材")
        if r["from_inflow"]:
            reasons.append("强净流入")
        if r["inst_net"] > 0:
            reasons.append("机构净买")
        if r["connect_net"] > 0:
            reasons.append("股通净买")
        if r["hm_net"] > 0 or r["hm_det_net"] > 0:
            reasons.append("游资净买")
        if r["quant_net"] > 0:
            reasons.append("量化净买")
        if r["goldman_hit"]:
            reasons.append("高盛席位")
            goldman_hits += 1
        if r["seat_structure"]:
            lhb_hits += 1

        tier_counts[tier] += 1
        scored.append({
            "ts_code": r["ts_code"],
            "name": r["name"],
            "industry": r["industry"],
            "tier": tier,
            "score": sc,
            "sources": r["sources"],
            "themes": r["themes"],
            "pct_today": r["pct_today"],
            "return5": r["return5"],
            "amount_yi": r["amount_yi"],
            "vol_ratio5": r["vol_ratio5"],
            "turnover_f": r["turnover_f"],
            "circ_mv_yi": r["circ_mv_yi"],
            "outperform_kcb": r["outperform_kcb"],
            "inflow_yi": r["inflow_yi"],
            "inflow_turn_pct": r["inflow_turn_pct"],
            "d5_inflow_yi": r["d5_inflow_yi"],
            "d5_mv_pct": r["d5_mv_pct"],
            "lhb_net_yi": r["lhb_net_yi"],
            "seat_structure": r["seat_structure"],
            "hm_names": r["hm_names"],
            "goldman_hit": r["goldman_hit"],
            "risk_flags": "；".join(flags) if flags else "—",
            "reason": " / ".join(reasons[:5]) or "综合跟踪",
            "native_action": "重点观察，等待验证" if tier == "A-重点观察" else ("纳入次日候选" if tier == "B-候选" else ("继续观察" if tier == "C-跟踪" else "回避")),
            "exec_action": "",
            "gate_override": False,
        })

    scored.sort(key=lambda x: (-x["score"], -(x["inflow_turn_pct"] or -999), -(x["inflow_yi"] or -999), x["ts_code"]))
    return {
        "summary": {
            "total": len(scored),
            "tier_counts": dict(tier_counts),
            "lhb_hits": lhb_hits,
            "goldman_hits": goldman_hits,
        },
        "items": scored[:max_items],
    }


# ── 7. Core ETF Thermometer (with Fund Share Flow & Top-10 Components) ────────

def _etf_action_for_status(status: str) -> tuple[str, str]:
    table = {
        "主升延续": ("持有；等下一次分歧再加", "主仓/持有"),
        "强趋势缩量回踩": ("小仓低吸ETF/保留核心", "观察仓-轻仓"),
        "分歧低吸观察": ("等分时/次日修复确认", "观察仓"),
        "高潮减仓": ("已有仓减，空仓不追", "降仓/留底仓"),
        "放量破位退潮": ("不买，反抽不过均线减", "回避/减仓"),
        "特殊ETF观察": ("跨境/商品按自身趋势跟踪", "辅助观察"),
        "轮动观察": ("信号不够清晰，观察为主", "观察/不操作"),
        "停牌/数据滞后": ("数据滞后·不参与决策", "—"),
    }
    return table.get(status, ("观察为主", "观察仓"))


def _classify_share_signal(share_5d_pct: float | None, ret5: float | None) -> str:
    if share_5d_pct is None:
        return "—"
    if share_5d_pct >= 1.0:
        return "逆势申购承接" if (ret5 is not None and ret5 < 0) else "顺势申购流入"
    if share_5d_pct <= -1.0:
        return "拉高赎回流出" if (ret5 is not None and ret5 > 0) else "顺势赎回撤退"
    return "份额平稳"


def _classify_comp_fund_state(etf_pct: float, comp_inflow_yi: float | None, pos_ratio: float | None) -> str:
    if comp_inflow_yi is None or pos_ratio is None:
        return "—"
    if comp_inflow_yi > 0 and pos_ratio >= 55.0:
        return "主动流入" if etf_pct >= 0 else "分歧承接"
    if comp_inflow_yi < 0 and pos_ratio <= 40.0:
        return "拉高流出" if etf_pct > 0 else "资金撤退"
    return "中性"


def build_etf_thermometer(
    etf_series: dict[str, list[dict]],
    sh_series: list[dict],
    target_day: str,
    etf_shares: dict[str, dict] | None = None,
    etf_holdings: dict[str, list[dict]] | None = None,
    daily_stock_latest: dict[str, dict] | None = None,
    moneyflow_dc_latest: dict[str, dict] | None = None,
    stock_basic_map: dict[str, dict] | None = None,
) -> dict:
    """Compute Core ETF continuity, MA/RSI/MACD, fund shares & Top-10 component confirmation.

    Fails closed if fewer than 80% of Core ETFs have same-day (`target_day`) quotes.
    """
    sh_by_day = {str(r["trade_date"]): r for r in sh_series if opt_float(r.get("close")) is not None}
    sh_days_sorted = sorted(d for d in sh_by_day if d <= target_day)
    sh_closes = {d: float(sh_by_day[d]["close"]) for d in sh_days_sorted}
    sh_pcts = {d: (opt_float(sh_by_day[d].get("pct_chg")) or 0.0) for d in sh_days_sorted}
    sh_ret5 = None
    if len(sh_days_sorted) >= 6 and sh_closes[sh_days_sorted[-6]] > 0:
        sh_ret5 = (sh_closes[sh_days_sorted[-1]] / sh_closes[sh_days_sorted[-6]] - 1.0) * 100.0

    shares_map = etf_shares or {}
    holdings_map = etf_holdings or {}
    stocks_today = daily_stock_latest or {}
    mf_today = moneyflow_dc_latest or {}
    names_map = stock_basic_map or {}

    items: list[dict] = []
    status_counts = Counter()
    fresh_count = 0

    for code, name, style, direction, etf_type, role in CORE_ETFS:
        rows = sorted(
            (r for r in etf_series.get(code, []) if str(r.get("trade_date", "")) <= target_day and opt_float(r.get("close")) is not None),
            key=lambda r: str(r["trade_date"]),
        )
        if not rows:
            continue
        latest = rows[-1]
        is_stale = str(latest["trade_date"]) != target_day
        if not is_stale:
            fresh_count += 1

        closes = [float(r["close"]) for r in rows]
        pcts = [opt_float(r.get("pct_chg")) or 0.0 for r in rows]
        amounts = [opt_float(r.get("amount")) or 0.0 for r in rows]

        close = closes[-1]
        pct_today = pcts[-1]
        ret3 = round((close / closes[-4] - 1.0) * 100.0, 2) if len(closes) >= 4 and closes[-4] else None
        ret5 = round((close / closes[-6] - 1.0) * 100.0, 2) if len(closes) >= 6 and closes[-6] else None
        ret10 = round((close / closes[-11] - 1.0) * 100.0, 2) if len(closes) >= 11 and closes[-11] else None

        ma5 = moving_average(closes, 5)
        ma10 = moving_average(closes, 10)
        ma20 = moving_average(closes, 20)
        above_ma5 = bool(ma5 is not None and close >= ma5)
        above_ma10 = bool(ma10 is not None and close >= ma10)
        above_ma20 = bool(ma20 is not None and close >= ma20)
        dist_ma5 = round((close / ma5 - 1.0) * 100.0, 2) if ma5 else None

        ma_pattern = "震荡"
        if ma5 and ma10 and ma20:
            vals = (ma5, ma10, ma20)
            if min(vals) > 0 and (max(vals) / min(vals) - 1.0) <= 0.015:
                ma_pattern = "粘合"
            elif ma5 > ma10 > ma20:
                ma_pattern = "多头"
            elif ma5 < ma10 < ma20:
                ma_pattern = "空头"

        prior5_amt = [a for a in amounts[-6:-1] if a > 0]
        amt_ratio5 = round(amounts[-1] / (sum(prior5_amt) / len(prior5_amt)), 2) if amounts[-1] > 0 and prior5_amt else None
        amount_yi = round(amounts[-1] / 100_000.0, 2) if amounts[-1] > 0 else 0.0

        rsi6 = compute_rsi(closes, 6)
        rsi12 = compute_rsi(closes, 12)
        if rsi6 is None or rsi12 is None:
            rsi_st = "—"
        elif rsi6 >= 80:
            rsi_st = "高位过热"
        elif rsi6 <= 40 and rsi6 < rsi12:
            rsi_st = "下破转弱"
        elif 45 <= rsi6 <= 75 and rsi6 >= rsi12:
            rsi_st = "回踩向上"
        else:
            rsi_st = "中性"

        macd_st = compute_macd_state(closes) or "—"
        excess5 = round(ret5 - sh_ret5, 2) if (ret5 is not None and sh_ret5 is not None) else None

        streak = 0
        for r in reversed(rows[-10:]):
            td = str(r["trade_date"])
            if td not in sh_pcts:
                break
            if (opt_float(r.get("pct_chg")) or 0.0) > sh_pcts[td]:
                streak += 1
            else:
                break

        # Fund share changes
        sh_info = shares_map.get(code, {})
        share_1d_pct = sh_info.get("share_1d_pct")
        share_5d_pct = sh_info.get("share_5d_pct")
        share_signal = _classify_share_signal(share_5d_pct, ret5)

        # Top-10 component confirmation (from latest public portfolio + daily + moneyflow_dc)
        comp_list = holdings_map.get(code, [])
        comp_pcts: list[float] = []
        comp_inflows_wan: list[float] = []
        core_top3: list[dict] = []
        for idx_h, h in enumerate(comp_list[:10]):
            sym = str(h.get("symbol") or "").strip()
            st_row = stocks_today.get(sym)
            if not st_row:
                continue
            p = st_row["pct_chg"]
            comp_pcts.append(p)
            mf_row = mf_today.get(sym)
            if mf_row and mf_row.get("net_amount") is not None:
                comp_inflows_wan.append(mf_row["net_amount"])
            if len(core_top3) < 3:
                cname = str((names_map.get(sym) or {}).get("name") or (mf_row or {}).get("name") or sym)
                core_top3.append({"name": cname, "pct_chg": round(p, 2)})

        comp_up_ratio = round(sum(p > 0 for p in comp_pcts) / len(comp_pcts) * 100.0, 1) if comp_pcts else None
        comp_median_pct = None
        if comp_pcts:
            s_p = sorted(comp_pcts)
            mid = len(s_p) // 2
            comp_median_pct = round((s_p[mid] if len(s_p) % 2 else (s_p[mid - 1] + s_p[mid]) / 2.0), 2)
        comp_inflow_yi = round(sum(comp_inflows_wan) / 10000.0, 2) if comp_inflows_wan else None
        comp_inflow_pos = round(sum(v > 0 for v in comp_inflows_wan) / len(comp_inflows_wan) * 100.0, 1) if comp_inflows_wan else None
        comp_fund_state = _classify_comp_fund_state(pct_today, comp_inflow_yi, comp_inflow_pos)
        core_avg = (sum(c["pct_chg"] for c in core_top3) / len(core_top3)) if core_top3 else None
        core_stronger = bool(core_avg is not None and core_avg > pct_today)

        shrink_down = bool(pct_today < 0 and amt_ratio5 is not None and amt_ratio5 < 1.0)
        volume_down = bool(pct_today < 0 and amt_ratio5 is not None and amt_ratio5 >= 1.2)
        strong_trend = bool(above_ma20 and (ma_pattern == "多头" or (ret10 is not None and ret10 > 0)))
        high_overheat = bool(
            pct_today >= 3.0
            or rsi_st == "高位过热"
            or (dist_ma5 is not None and dist_ma5 > 8.0)
            or (comp_up_ratio is not None and comp_up_ratio >= 75.0 and pct_today >= 1.5)
        )

        if is_stale:
            pullback_type, status = "停牌/数据滞后", "停牌/数据滞后"
        elif etf_type in {"跨境ETF", "商品ETF"}:
            pullback_type, status = "特殊ETF：看自身趋势", "特殊ETF观察"
        elif high_overheat and pct_today >= 0:
            pullback_type, status = "高潮/过热", "高潮减仓"
        elif volume_down and (not strong_trend or not above_ma20):
            pullback_type, status = "放量破位退潮", "放量破位退潮"
        elif volume_down:
            pullback_type, status = "放量危险回踩", "分歧低吸观察"
        elif shrink_down and strong_trend:
            pullback_type, status = "强趋势缩量回踩", "强趋势缩量回踩"
        elif pct_today < 0 and strong_trend:
            pullback_type, status = "趋势内分歧回踩", "分歧低吸观察"
        elif strong_trend and pct_today > 0:
            pullback_type, status = "主升延续", "主升延续"
        else:
            pullback_type = "趋势内分歧回踩" if pct_today < 0 else "轮动观察"
            status = "轮动观察"

        native_action, native_position = _etf_action_for_status(status)
        status_counts[status] += 1

        items.append({
            "ts_code": code,
            "name": name,
            "style": style,
            "direction": direction,
            "etf_type": etf_type,
            "role": role,
            "stale": is_stale,
            "close": round(close, 3),
            "pct_chg": round(pct_today, 2),
            "ret3": ret3,
            "ret5": ret5,
            "ret10": ret10,
            "excess5": excess5,
            "outperform_streak": streak,
            "amount_yi": amount_yi,
            "amount_ratio5": amt_ratio5,
            "above_ma5": above_ma5,
            "above_ma10": above_ma10,
            "above_ma20": above_ma20,
            "ma_pattern": ma_pattern,
            "dist_ma5_pct": dist_ma5,
            "rsi6": round_opt(rsi6, 1),
            "rsi_state": rsi_st,
            "macd_state": macd_st,
            "share_date": sh_info.get("share_date"),
            "share_prev1_date": sh_info.get("share_prev1_date"),
            "share_prev5_date": sh_info.get("share_prev5_date"),
            "share_1d_pct": round_opt(share_1d_pct, 2),
            "share_5d_pct": round_opt(share_5d_pct, 2),
            "share_signal": share_signal,
            "comp_up_ratio": comp_up_ratio,
            "comp_median_pct": comp_median_pct,
            "comp_inflow_yi": comp_inflow_yi,
            "comp_inflow_pos": comp_inflow_pos,
            "comp_fund_state": comp_fund_state,
            "core_top3": core_top3,
            "core_stronger": core_stronger,
            "strong_trend": strong_trend,
            "pullback_type": pullback_type,
            "status": status,
            "native_action": native_action,
            "native_position": native_position,
            "action": native_action,
            "position": native_position,
            "gate_override": False,
        })

    min_fresh = math.ceil(len(CORE_ETFS) * 0.8)
    if fresh_count < min_fresh:
        raise ValueError(
            f"核心 ETF 缺少 {target_day} 当日行情，仅 {fresh_count}/{len(CORE_ETFS)} 只同步（要求 ≥ {min_fresh} 只）"
        )

    styles = {}
    for st in ("科技", "非科技"):
        grp = [x for x in items if x["style"] == st and not x["stale"]]
        if not grp:
            continue
        r5s = [x["ret5"] for x in grp if x["ret5"] is not None]
        styles[st] = {
            "count": len(grp),
            "up": sum(x["pct_chg"] > 0 for x in grp),
            "avg_pct": round(sum(x["pct_chg"] for x in grp) / len(grp), 2),
            "avg_ret5": round(sum(r5s) / len(r5s), 2) if r5s else 0.0,
            "above_ma20": sum(x["above_ma20"] for x in grp),
            "supportive": sum(x["status"] in {"主升延续", "强趋势缩量回踩", "分歧低吸观察"} for x in grp),
            "defensive": sum(x["status"] in {"放量破位退潮", "高潮减仓"} for x in grp),
        }

    return {
        "summary": {
            "total": len(items),
            "fresh_count": fresh_count,
            "counts": dict(status_counts),
            "styles": styles,
        },
        "items": items,
    }


# ── 8. Total Control Panel & Unified Action Gate ──────────────────────────────

def build_control_panel(
    latest_market: dict,
    indices: list[dict],
    latest_l1: dict,
    latest_l2: dict,
    theme_result: dict,
) -> dict:
    """Synthesize unified market regime gate + total control panel decision summary."""
    total = latest_market["up"] + latest_market["down"] + latest_market["flat"]
    breadth = latest_market["up"] / total if total > 0 else 0.0
    zt = latest_market["limit_up"]
    dt = latest_market["limit_down"]
    turn_ratio = latest_market.get("turnover_ratio5")
    r12 = latest_market.get("rate_1to2")
    r23 = latest_market.get("rate_2to3")
    lb_cnt = latest_market["lb_count"]

    comp: dict[str, int] = {}
    reasons: list[str] = []

    comp["breadth"] = 1 if breadth >= 0.60 else (-1 if breadth < 0.45 else 0)
    reasons.append(f"上涨占比 {breadth * 100:.1f}%（{latest_market['up']}/{total}）")

    if zt >= 50 and dt <= 10 and (zt - dt) >= 30:
        comp["risk_appetite"] = 1
    elif dt > 20 or dt > zt:
        comp["risk_appetite"] = -1
    else:
        comp["risk_appetite"] = 0
    reasons.append(f"涨停/跌停 {zt}/{dt} 家")

    if turn_ratio is not None:
        comp["liquidity"] = 1 if turn_ratio >= 1.05 else (-1 if turn_ratio <= 0.97 else 0)
        reasons.append(f"成交额/5日均额 {turn_ratio:.2f}x")
    else:
        comp["liquidity"] = 0

    strong_ladder = (r12 is not None and r12 >= 35.0) or (r23 is not None and r23 >= 25.0)
    weak_ladder = ((r12 is not None and r12 < 20.0) and (r23 is not None and r23 < 15.0)) or lb_cnt < 5
    comp["ladder"] = 1 if strong_ladder else (-1 if weak_ladder else 0)

    rhythm_text = f"{latest_l1['label']}|{latest_l1['trend']}|{latest_l2['label']}"
    if any(k in rhythm_text for k in ("强分歧", "单边下跌", "退潮", "衰竭", "冰点", "弱分歧")):
        comp["rhythm"] = -1
    elif any(k in rhythm_text for k in ("强修复", "修复延续", "单边上涨", "主升", "高潮", "弱修复")):
        comp["rhythm"] = 1
    else:
        comp["rhythm"] = 0

    score = sum(comp.values())
    if score >= 3:
        regime = "STRONG"
    elif score >= 1:
        regime = "MODERATE"
    elif score == 0:
        regime = "NEUTRAL"
    elif score >= -2:
        regime = "WEAK"
    else:
        regime = "EXTREME_WEAK"

    hard_blocks: list[str] = []
    if dt >= 50:
        hard_blocks.append(f"跌停硬闸门：跌停 {dt} 家 ≥ 50")
    if breadth < 0.20:
        hard_blocks.append(f"普跌硬闸门：上涨占比 {breadth * 100:.1f}% < 20%")
    if hard_blocks:
        regime = "EXTREME_WEAK"

    regime_label, entry_allowed, max_exposure_pct, action = REGIME_META[regime]
    if hard_blocks:
        entry_allowed = False

    risks: list[str] = list(hard_blocks)
    for pr in latest_l2.get("prev_leader_risks", []):
        risks.append(f"昨日高标风险：{pr}")
    below_ma20 = [idx["name"] for idx in indices if not idx["above_ma20"]]
    if len(below_ma20) >= 3:
        risks.append(f"多宽基跌破MA20：{'、'.join(below_ma20)}")
    if latest_l1["combo"] == "D":
        risks.append("Layer1 出现 D 类高对抗冲突组合，建议强制降仓")
    for w in ("极化分歧", "放量滞涨", "高位衰竭", "虚胖", "普涨虚高", "龙头炸板/跌停", "主线散乱"):
        if w in latest_l2["warnings"]:
            risks.append(f"短线情绪警告：{w}")
    main_theme = theme_result.get("main_theme")
    if main_theme and "高位拥挤" in main_theme.get("risk", ""):
        risks.append(f"主线题材「{main_theme['name']}」高位拥挤，防追高后排")
    if dt > 20 and not hard_blocks:
        risks.append(f"跌停家数偏高（{dt} 家），注意亏钱效应扩散")

    return {
        "regime": regime,
        "regime_label": regime_label,
        "entry_allowed": entry_allowed,
        "max_exposure_pct": max_exposure_pct,
        "action": action,
        "market_score": score,
        "component_scores": comp,
        "hard_blocks": hard_blocks,
        "reasons": reasons,
        "risks": list(dict.fromkeys(risks))[:5],
        "layer1": latest_l1,
        "layer2": latest_l2,
        "main_theme": main_theme,
        "watch_themes": theme_result.get("watch_themes", []),
        "resonance_axes": theme_result.get("resonance_axes", []),
    }



def apply_style_gates(control: dict, gates: dict, etfs: list[dict], candidates: list[dict]) -> None:
    if not control.get("entry_allowed"):
        return
    for item in etfs:
        style = item.get("style")
        if (not gates.get(style, {}).get("entry_allowed") and
                item.get("status") in {"强趋势缩量回踩", "分歧低吸观察", "主升延续"}):
            item.update(action=f"观察·{style}风格禁开新仓", position="不开新仓", gate_override=True)
    for item in candidates:
        style = item.get("style")
        if not gates.get(style, {}).get("entry_allowed") and item.get("tier") in {"A-重点观察", "B-候选"}:
            item.update(exec_action=f"仅观察·{style}风格禁开新仓", gate_override=True)


def apply_control_gates(control: dict, etf_data: dict, candidates_data: dict) -> None:
    """Enforce market control-gate consistency across ETFs and next-day stock candidates.

    Preserves each item's independent technical judgment (`status` / `native_action` / `tier`)
    while overriding executable actions whenever the market gate forbids new entries.
    """
    entry_allowed = bool(control.get("entry_allowed"))
    regime = str(control.get("regime") or "")
    regime_label = str(control.get("regime_label") or "")

    for item in etf_data.get("items", []):
        st = item["status"]
        if st == "停牌/数据滞后":
            continue
        if not entry_allowed:
            if st in {"强趋势缩量回踩", "分歧低吸观察"}:
                item["action"] = f"观察等待（{regime_label}禁开新仓）"
                item["position"] = "不开新仓"
                item["gate_override"] = True
            elif st == "主升延续":
                item["action"] = f"持仓观察/禁加仓（{regime_label}）"
                item["position"] = "不加仓"
                item["gate_override"] = True
        elif regime == "NEUTRAL":
            if st in {"强趋势缩量回踩", "分歧低吸观察"}:
                item["action"] = "控仓轻试（混沌环境降仓）"
                item["position"] = "观察仓"
                item["gate_override"] = True

    for cand in candidates_data.get("items", []):
        tier = cand["tier"]
        if not entry_allowed:
            if tier in {"A-重点观察", "B-候选"}:
                cand["exec_action"] = f"仅观察·禁开新仓（{regime_label}）"
                cand["gate_override"] = True
            else:
                cand["exec_action"] = "回避/观察"
                cand["gate_override"] = False
        elif regime == "NEUTRAL":
            if tier == "A-重点观察":
                cand["exec_action"] = "小仓试错（混沌控仓）"
                cand["gate_override"] = True
            elif tier == "B-候选":
                cand["exec_action"] = "观察等待确认"
                cand["gate_override"] = True
            else:
                cand["exec_action"] = cand["native_action"]
        else:
            cand["exec_action"] = cand["native_action"]
