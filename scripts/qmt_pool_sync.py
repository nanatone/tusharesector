"""Local-only QMT R10_5 pool blindspot analyzer & incremental snippet generator (never uploads private pools)."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

try:
    from scripts import cache_store, main_theme_radar
except ImportError:
    import cache_store
    import main_theme_radar

ROOT = Path(__file__).resolve().parents[1]
CODE_RE = re.compile(r"[0-9]{6}\.(?:SH|SZ|BJ)")


def parse_qmt_r105_config(path: Path) -> tuple[set[str], dict[str, list[str]]]:
    """Read a QMT R10_5 publish script (GBK/GB18030/UTF-8) and return (pool_codes, sector_map)."""
    raw = path.read_bytes()
    text = None
    for enc in ("gb18030", "gbk", "utf-8-sig", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError(f"无法解码 QMT 配置文件：{path}")

    pool_match = re.search(r"EMBEDDED_STOCK_POOL_TEXT\s*=\s*r?'''(.*?)'''", text, re.S)
    pool_src = pool_match.group(1) if pool_match else text
    pool_codes = {
        c.upper()
        for c in CODE_RE.findall(pool_src)
        if c.upper() not in {"000001.SH", "399006.SZ", "399001.SZ", "000688.SH"}
    }

    sectors: dict[str, list[str]] = {}
    sec_match = re.search(r"EMBEDDED_SECTOR_MAP_TEXT\s*=\s*r?'''(.*?)'''", text, re.S)
    if sec_match:
        for line in sec_match.group(1).splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "|" not in s:
                continue
            name, members = s.split("|", 1)
            codes = list(dict.fromkeys(c.upper() for c in CODE_RE.findall(members)))
            if codes:
                sectors[name.strip()] = codes
    return pool_codes, sectors


def format_r105_pool_snippet(codes: list[str]) -> str:
    """Format codes matching R10_5 EMBEDDED_STOCK_POOL_TEXT: non-ChiNext + ChiNext, 10 codes per line."""
    uniq = list(dict.fromkeys(c.upper() for c in codes if CODE_RE.fullmatch(c.upper())))
    non_cyb = [c for c in uniq if not c.startswith("30")]
    cyb = [c for c in uniq if c.startswith("30")]

    def _chunks(items: list[str]) -> list[str]:
        return [" ".join(items[i:i + 10]) for i in range(0, len(items), 10)]

    lines: list[str] = []
    if non_cyb:
        lines.append(f"# 新增非创业板A股（{len(non_cyb)}个）")
        lines.extend(_chunks(non_cyb))
    if cyb:
        if lines:
            lines.append("")
        lines.append(f"# 新增创业板A股（{len(cyb)}个）")
        lines.extend(_chunks(cyb))
    return "\n".join(lines)


def format_r105_sector_snippet(
    rows: list[dict],
    existing_sectors: dict[str, list[str]] | None = None,
) -> tuple[str, list[str]]:
    """Group blindspot stocks by industry into R10_5 '板块|代码1,代码2,...' lines and flag <5 constraints."""
    existing = existing_sectors or {}
    by_ind: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        ind = str(r.get("industry") or "未分类").strip() or "未分类"
        code = str(r.get("ts_code") or "").upper()
        if CODE_RE.fullmatch(code) and code not in by_ind[ind]:
            by_ind[ind].append(code)

    lines: list[str] = []
    notes: list[str] = []
    aliases = {
        "家用电器": ("家电",),
        "食品": ("白酒", "新零售"),
        "化学制药": ("创新药", "CXO", "制药"),
        "中成药": ("创新药", "制药"),
        "化工原料": ("化工", "煤化工", "大炼化"),
        "软件服务": ("基础软件", "AI应用"),
        "通信设备": ("通信", "CPO", "光纤"),
        "汽车配件": ("乘用车", "智能驾驶"),
        "火力发电": ("电力行业", "燃气发电"),
    }
    for ind, codes in sorted(by_ind.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        keys = (ind, *aliases.get(ind, ()))
        matched = [
            sec_name for sec_name in existing
            if ind != "未分类" and any(k in sec_name for k in keys)
        ]
        if matched:
            notes.append(f"  - 行业[{ind}] ({len(codes)}只) 可优先并入已有 QMT 板块：{', '.join(matched[:3])}")
        elif len(codes) < 5:
            notes.append(f"  - 行业[{ind}] 当前仅 {len(codes)} 只（R10_5 要求单板块 >= 5 只，建议合并相近消费/周期大类或补充同行业龙头凑满 5 只）")
        tag = "" if len(codes) >= 5 else f"  # [不足5只，当前{len(codes)}只，需并入已有板块或补足5只]"
        lines.append(f"{ind}|{','.join(codes)}{tag}")
    return "\n".join(lines), notes


def build_blindspot_report(
    snapshot: dict,
    qmt_codes: set[str],
    qmt_sectors: dict[str, list[str]],
    *,
    include_candidates: bool = False,
    include_four_red: bool = True,
    min_mv_yi: float = 0.0,
) -> dict:
    """Compare snapshot trend_breakout & four_red (and optional A/B candidates) against local QMT pool."""
    tb_items = (snapshot.get("trend_breakout") or {}).get("items") or []
    fr_items = (snapshot.get("four_red") or {}).get("items") or []
    blindspots: list[dict] = []
    seen: set[str] = set()

    for r in tb_items:
        code = str(r.get("ts_code") or "").upper()
        if not code or code in qmt_codes or code in seen:
            continue
        mv = r.get("circ_mv_yi")
        if min_mv_yi > 0 and (mv is None or mv < min_mv_yi):
            continue
        seen.add(code)
        blindspots.append({
            "source": "趋势突破雷达",
            "signal": r.get("signal"),
            "score": r.get("score"),
            "ts_code": code,
            "name": r.get("name"),
            "industry": r.get("industry"),
            "circ_mv_yi": mv,
            "pct_chg": r.get("pct_chg"),
            "ret20": r.get("ret20"),
            "rs60_hs300": r.get("rs60_hs300"),
            "d5_inflow_yi": r.get("d5_inflow_yi"),
            "exec_action": r.get("exec_action"),
        })

    if include_four_red:
        for r in fr_items:
            code = str(r.get("ts_code") or "").upper()
            if not code or code in qmt_codes or code in seen:
                continue
            mv = r.get("circ_mv_yi")
            if min_mv_yi > 0 and (mv is None or mv < min_mv_yi):
                continue
            seen.add(code)
            blindspots.append({
                "source": "四红首日(4RED)",
                "signal": r.get("tier"),
                "score": r.get("score"),
                "ts_code": code,
                "name": r.get("name"),
                "industry": r.get("industry"),
                "circ_mv_yi": mv,
                "pct_chg": r.get("pct_chg"),
                "ret20": None,
                "rs60_hs300": None,
                "d5_inflow_yi": r.get("d5_inflow_yi"),
                "exec_action": r.get("exec_action"),
            })

    if include_candidates:
        for r in (snapshot.get("candidates") or {}).get("items") or []:
            tier = str(r.get("tier") or "")
            if not (tier.startswith("A-") or tier.startswith("B-")):
                continue
            code = str(r.get("ts_code") or "").upper()
            if not code or code in qmt_codes or code in seen:
                continue
            mv = r.get("circ_mv_yi")
            if min_mv_yi > 0 and (mv is None or mv < min_mv_yi):
                continue
            seen.add(code)
            blindspots.append({
                "source": "隔日候选A/B",
                "signal": tier,
                "score": r.get("score"),
                "ts_code": code,
                "name": r.get("name"),
                "industry": r.get("industry"),
                "circ_mv_yi": mv,
                "pct_chg": r.get("pct_chg"),
                "ret20": None,
                "rs60_hs300": None,
                "d5_inflow_yi": r.get("d5_inflow_yi"),
                "exec_action": r.get("exec_action"),
            })

    pool_snippet = format_r105_pool_snippet([r["ts_code"] for r in blindspots])
    sector_snippet, sector_notes = format_r105_sector_snippet(blindspots, qmt_sectors)
    return {
        "trade_date": snapshot.get("trade_date"),
        "qmt_pool_size": len(qmt_codes),
        "qmt_sector_count": len(qmt_sectors),
        "total_breakouts": len(tb_items),
        "blindspot_count": len(blindspots),
        "blindspots": blindspots,
        "pool_snippet": pool_snippet,
        "sector_snippet": sector_snippet,
        "sector_notes": sector_notes,
    }


def _load_local_recent_daily(cache_dir: Path, limit_days: int = 25) -> tuple[list[str], dict[str, dict[str, list[float]]]]:
    folder = cache_dir / "daily"
    if not folder.exists():
        return [], {}
    days = sorted(p.name.removesuffix(".json.gz") for p in folder.glob("*.json.gz"))[-limit_days:]
    out: dict[str, dict[str, list[float]]] = {}
    for d in days:
        rec = cache_store.load_daily_day(d, cache_dir=cache_dir)
        if rec:
            out[d] = rec
    return sorted(out.keys()), out


def build_radar_pool_suggestions(
    snapshot: dict,
    qmt_codes: set[str],
    qmt_sectors: dict[str, list[str]],
    *,
    cache_dir: Path = cache_store.DEFAULT_CACHE_DIR,
    top_boards: int = 12,
    max_stocks_per_board: int = 15,
    min_stocks_per_board: int = 5,
    min_atr_pct: float = main_theme_radar.MIN_ATR_PCT,
    min_amt20_yi: float = main_theme_radar.MIN_AMT20_YI,
) -> dict:
    """Compare main_theme_radar Top high-elasticity boards against local QMT C11 pool & build clean 8~15 stock snippets."""
    mtr = snapshot.get("main_theme_radar") or {}
    items = mtr.get("items") or []
    regime = mtr.get("regime") or {}
    trade_day = str(snapshot.get("trade_date") or "").replace("-", "")
    if not items:
        return {"regime": regime, "boards": [], "new_codes": [], "pool_snippet": "", "sector_snippet": ""}

    # Pick top active-regime high-elasticity boards (excluding overheat & bleeding)
    a4_weak = bool(regime.get("a4_weak", True))
    cands = [
        r for r in items
        if r.get("high_elasticity")
        and int(r.get("qmt_eligible_count") or 0) >= min_stocks_per_board
        and not r.get("is_overheat")
        and not r.get("is_bleeding")
        and (
            (a4_weak and (r.get("is_bear_resilience") or r.get("is_wave2_golden")))
            or ((not a4_weak) and (r.get("is_bull_sharpe") or r.get("is_wave2_golden")))
        )
    ]
    if a4_weak:
        cands.sort(key=lambda r: (
            0 if (r.get("is_bear_resilience") and r.get("is_wave2_golden")) else (1 if r.get("is_bear_resilience") else 2),
            -(r.get("down_ex20") if r.get("down_ex20") is not None else -1e9),
            r.get("ts_code") or "",
        ))
    else:
        cands.sort(key=lambda r: (
            -(r.get("sharpe20") if r.get("sharpe20") is not None else -1e9),
            r.get("ts_code") or "",
        ))
    picked = cands[:top_boards]

    # Load local cached dc_member + recent 25D daily OHLCV for exact 8~15 core-stock selection (0 API calls!)
    mem_payload = (
        cache_store.load_dc_member_day(trade_day, cache_dir=cache_dir)
        or cache_store.load_latest_dc_member(cache_dir=cache_dir)
        or {}
    )
    board_members = mem_payload.get("members") or {}
    cached_member_names = mem_payload.get("names") or {}
    days_local, ohlc_local = _load_local_recent_daily(cache_dir, limit_days=25)
    # Build stock_basic_map from cached dc_member names + snapshot items + core_stocks
    stock_names: dict[str, dict] = {}
    for c, nm in cached_member_names.items():
        if nm:
            stock_names[c] = {"name": str(nm), "industry": ""}
    for r in items:
        for cs in r.get("core_stocks") or []:
            stock_names.setdefault(cs["ts_code"], {"name": cs["name"], "industry": r.get("name", "")})
    for sec_key in ("candidates", "resilience", "trend_breakout", "four_red"):
        for r in (snapshot.get(sec_key) or {}).get("items") or []:
            c = str(r.get("ts_code") or "").upper()
            if c and r.get("name"):
                stock_names.setdefault(c, {"name": r["name"], "industry": str(r.get("industry") or "")})
    # Only fall back to code-as-name if cache lacks names (legacy format)
    if ohlc_local and days_local and not cached_member_names:
        for mlist in board_members.values():
            for c in mlist:
                stock_names.setdefault(c, {"name": c, "industry": ""})
    stock_stats = main_theme_radar.compute_stock_elasticity_map(days_local, ohlc_local, stock_names) if days_local else {}

    board_reports: list[dict] = []
    all_new_codes: list[str] = []
    sector_lines: list[str] = []
    for b in picked:
        bcode = b["ts_code"]
        bname = b["name"]
        members = board_members.get(bcode) or []
        if members and stock_stats:
            cores, qmt_cnt, med_atr, _mc = main_theme_radar.select_board_core_stocks(
                members, stock_stats, min_atr_pct=min_atr_pct, min_amt20_yi=min_amt20_yi, limit=max_stocks_per_board,
            )
            core_codes = [c["ts_code"] for c in cores if c.get("qmt_ok")]
        else:
            cores = b.get("core_stocks") or []
            core_codes = [c["ts_code"] for c in cores if c.get("qmt_ok")]
            qmt_cnt = b.get("qmt_eligible_count") or len(core_codes)
            med_atr = b.get("median_atr_pct")

        if len(core_codes) < min_stocks_per_board:
            continue
        core_set = set(core_codes)
        in_pool = [c for c in core_codes if c in qmt_codes]
        missing_codes = [c for c in core_codes if c not in qmt_codes]
        cov_pct = round(100.0 * len(in_pool) / len(core_codes), 1) if core_codes else 0.0

        # Find best overlapping existing QMT sector
        best_sec, best_ov = "", 0
        for sname, scodes in qmt_sectors.items():
            ov = len(core_set & set(scodes))
            if ov > best_ov:
                best_ov = ov
                best_sec = sname

        is_blindspot = cov_pct < 50.0
        for c in missing_codes:
            if c not in all_new_codes:
                all_new_codes.append(c)
        tag = f"  # [覆盖{cov_pct:.0f}% · 近似已有:{best_sec}({best_ov}只)]" if best_sec else f"  # [全盲区新主线 · 覆盖{cov_pct:.0f}%]"
        sector_lines.append(f"{bname}|{','.join(core_codes)}{tag}")
        board_reports.append({
            "ts_code": bcode,
            "name": bname,
            "kind": b.get("kind"),
            "radar_tags": b.get("radar_tags") or [],
            "down_ex20": b.get("down_ex20"),
            "sharpe20": b.get("sharpe20"),
            "dist_ma20": b.get("dist_ma20"),
            "share_5_60": b.get("share_5_60"),
            "median_atr_pct": med_atr,
            "qmt_eligible_count": qmt_cnt,
            "selected_count": len(core_codes),
            "coverage_pct": cov_pct,
            "is_blindspot": is_blindspot,
            "closest_qmt_sector": best_sec,
            "closest_overlap": best_ov,
            "missing_codes": missing_codes,
            "core_codes": core_codes,
        })

    return {
        "regime": regime,
        "boards": board_reports,
        "new_codes": all_new_codes,
        "pool_snippet": format_r105_pool_snippet(all_new_codes),
        "sector_snippet": "\n".join(sector_lines),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="本地比对 QMT R10_5 股票池盲区并生成增量扩池片段（纯本地，不上传）")
    parser.add_argument("--qmt-config", type=Path, required=True, help="QMT R10_5 配置发布脚本路径（GBK/UTF-8）")
    parser.add_argument("--snapshot", type=Path, default=ROOT / "site" / "data" / "snapshot.json")
    parser.add_argument("--include-candidates", action="store_true", help="同时纳入隔日候选 A/B 档盲区")
    parser.add_argument("--include-radar", action="store_true", help="同时纳入真主线双雷达 Top 板块精纯扩池建议(8~15只/板)")
    parser.add_argument("--min-mv", type=float, default=0.0, help="最低流通市值（亿元）")
    parser.add_argument("--out", type=Path, help="可选：保存增量扩池报告（GBK编码，默认输出到 .cache/qmt_sync/）")
    args = parser.parse_args()

    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    qmt_codes, qmt_sectors = parse_qmt_r105_config(args.qmt_config)
    rep = build_blindspot_report(
        snap, qmt_codes, qmt_sectors,
        include_candidates=args.include_candidates,
        min_mv_yi=args.min_mv,
    )

    lines = [
        f"# QMT R10_5 盲区增量扩池建议 | 交易日 {rep['trade_date']}",
        f"# 当前 QMT 股票池: {rep['qmt_pool_size']} 只 / {rep['qmt_sector_count']} 板块 | "
        f"全市场趋势突破 {rep['total_breakouts']} 只 | 池外盲区 {rep['blindspot_count']} 只",
        "",
        "=== 一、池外盲区明细 ===",
    ]
    for i, r in enumerate(rep["blindspots"], 1):
        mv = f"{r['circ_mv_yi']:.0f}亿" if r["circ_mv_yi"] is not None else "—"
        r20 = f"{r['ret20']:+.1f}%" if r["ret20"] is not None else "—"
        rs60 = f"{r['rs60_hs300']:+.1f}pp" if r["rs60_hs300"] is not None else "—"
        lines.append(
            f"{i:2d}. {r['ts_code']} {r['name']} [{r['industry']}] | {r['signal']} (分{r['score']}) | "
            f"流值{mv} | 20日{r20} | 60日RS {rs60} | {r['exec_action']}"
        )

    lines.extend([
        "",
        "=== 二、EMBEDDED_STOCK_POOL_TEXT 增量代码段（直接粘贴至 R10_5 对应区域）===",
        rep["pool_snippet"] or "# 今日无池外盲区标的",
        "",
        "=== 三、EMBEDDED_SECTOR_MAP_TEXT 板块归属参考（R10_5 要求单板块 >= 5 只）===",
        rep["sector_snippet"] or "# 无",
    ])
    if rep["sector_notes"]:
        lines.extend(["", "=== 四、板块归并提示 ===", *rep["sector_notes"]])

    if args.include_radar:
        rad = build_radar_pool_suggestions(snap, qmt_codes, qmt_sectors)
        reg = rad.get("regime") or {}
        lines.extend([
            "",
            "=== 五、真主线双雷达 · 精纯板块动态扩池建议（额≥5亿·ATR13%≥4.5%·每板8~15只）===",
            f"# 当前雷达模式：{reg.get('mode', 'NA')} | {reg.get('label', '')}",
        ])
        for i, b in enumerate(rad["boards"], 1):
            dn = f"{b['down_ex20']:+.2f}%" if b["down_ex20"] is not None else "—"
            sh = f"{b['sharpe20']:.2f}" if b["sharpe20"] is not None else "—"
            fl = f"{b['share_5_60']:.2f}x" if b["share_5_60"] is not None else "—"
            flag = "[★盲区新主线]" if b["is_blindspot"] else f"[已有覆盖{b['coverage_pct']:.0f}%:{b['closest_qmt_sector']}]"
            lines.append(
                f"{i:2d}. [{b['kind']}]{b['name']}({b['ts_code']}) {'/'.join(b['radar_tags'])} | "
                f"跌日超额{dn} · 夏普{sh} · 资金{fl} · 精选{b['selected_count']}只(缺{len(b['missing_codes'])}只) {flag}"
            )
        lines.extend([
            "",
            "# [雷达新增股票代码片段 — 请先确保全A补数已覆盖以下新票，再粘贴进 R10_5]",
            rad["pool_snippet"] or "# 雷达精选龙头已全部在现有 QMT 池内",
            "",
            "# [雷达精纯板块映射片段 — 单板块严格>=5只，且避免删除当前实盘持仓股]",
            rad["sector_snippet"] or "# 无满足条件的新增主线板块",
        ])

    report_text = "\n".join(lines) + "\n"
    out_path = args.out or (ROOT / ".cache" / "qmt_sync" / f"qmt_blindspot_{str(rep['trade_date']).replace('-', '')}.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report_text, encoding="gb18030", errors="replace")
    print(report_text)
    print(f"已写入本地报告（受 .gitignore 保护）：{out_path}")


if __name__ == "__main__":
    main()
