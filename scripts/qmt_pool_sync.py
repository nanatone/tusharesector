"""Local-only QMT R10_5 pool blindspot analyzer & incremental snippet generator (never uploads private pools)."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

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


def main() -> None:
    parser = argparse.ArgumentParser(description="本地比对 QMT R10_5 股票池盲区并生成增量扩池片段（纯本地，不上传）")
    parser.add_argument("--qmt-config", type=Path, required=True, help="QMT R10_5 配置发布脚本路径（GBK/UTF-8）")
    parser.add_argument("--snapshot", type=Path, default=ROOT / "site" / "data" / "snapshot.json")
    parser.add_argument("--include-candidates", action="store_true", help="同时纳入隔日候选 A/B 档盲区")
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

    report_text = "\n".join(lines) + "\n"
    out_path = args.out or (ROOT / ".cache" / "qmt_sync" / f"qmt_blindspot_{str(rep['trade_date']).replace('-', '')}.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report_text, encoding="gb18030", errors="replace")
    print(report_text)
    print(f"已写入本地报告（受 .gitignore 保护）：{out_path}")


if __name__ == "__main__":
    main()
