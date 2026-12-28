"""Pure Python stdlib OpenXML (.xlsx) exporter for the four core daily tables.

Generates:
1. A combined 8-sheet workbook (`site/data/daily_report.xlsx`) for direct web download.
2. Optional 4 standalone workbooks (`--split-dir`):
   - 市场环境监控表_YYYYMMDD.xlsx
   - dc_board_trend_analysis_YYYYMMDD.xlsx
   - next_day_buy_candidates_YYYYMMDD.xlsx
   - 核心ETF决策表_YYYYMMDD.xlsx
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from xml.sax.saxutils import escape
import zipfile


_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_BAD_SHEET_RE = re.compile(r"[:\\/?*\[\]]")

_CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
{sheet_overrides}
</Types>"""

_ROOT_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

_STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="2">
    <font><sz val="10"/><color rgb="FF132938"/><name val="Microsoft YaHei"/></font>
    <font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Microsoft YaHei"/></font>
  </fonts>
  <fills count="3">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF142F41"/><bgColor indexed="64"/></patternFill></fill>
  </fills>
  <borders count="2">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFDBE4EA"/></left>
      <right style="thin"><color rgb="FFDBE4EA"/></right>
      <top style="thin"><color rgb="FFDBE4EA"/></top>
      <bottom style="thin"><color rgb="FFDBE4EA"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="2">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1">
      <alignment vertical="center"/>
    </xf>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="center" vertical="center" wrapText="1"/>
    </xf>
  </cellXfs>
  <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def _col_letter(idx: int) -> str:
    out = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        out = chr(65 + rem) + out
    return out


def _clean_text(value) -> str:
    if value is None:
        return ""
    return _CTRL_RE.sub("", str(value))


def _display_width(value) -> float:
    text = _clean_text(value)
    return sum(1.8 if ord(ch) > 127 else 1.0 for ch in text)


def _sheet_xml(headers: list[str], rows: list[list]) -> str:
    all_rows = [headers, *rows]
    col_widths = [max(8.0, min(42.0, _display_width(h) + 3.0)) for h in headers]
    for row in rows[:200]:
        for c_idx, val in enumerate(row):
            if c_idx < len(col_widths):
                w = _display_width(val) + 2.5
                if w > col_widths[c_idx]:
                    col_widths[c_idx] = min(44.0, w)

    cols_xml = "".join(
        f'<col min="{i}" max="{i}" width="{w:.1f}" customWidth="1"/>'
        for i, w in enumerate(col_widths, 1)
    )

    row_xml_parts: list[str] = []
    for r_idx, row in enumerate(all_rows, 1):
        style_id = "1" if r_idx == 1 else "0"
        cells: list[str] = []
        for c_idx, val in enumerate(row, 1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if val is None or val == "":
                cells.append(f'<c r="{ref}" s="{style_id}"/>')
            elif isinstance(val, bool):
                txt = "是" if val else "否"
                cells.append(f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t>{txt}</t></is></c>')
            elif isinstance(val, (int, float)) and math.isfinite(val):
                cells.append(f'<c r="{ref}" s="{style_id}"><v>{val}</v></c>')
            else:
                txt = escape(_clean_text(val))
                cells.append(f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t>{txt}</t></is></c>')
        row_ht = ' ht="22" customHeight="1"' if r_idx == 1 else ""
        row_xml_parts.append(f'<row r="{r_idx}"{row_ht}>{"".join(cells)}</row>')

    last_ref = f"{_col_letter(max(1, len(headers)))}{max(1, len(all_rows))}"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        f'<cols>{cols_xml}</cols>'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
        f'<autoFilter ref="A1:{last_ref}"/>'
        '</worksheet>'
    )


def write_xlsx(path: Path, sheets: list[tuple[str, list[str], list[list]]]) -> None:
    """Atomically write an .xlsx workbook using only Python stdlib."""
    clean_sheets: list[tuple[str, list[str], list[list]]] = []
    used_names: set[str] = set()
    for raw_name, headers, rows in sheets:
        base = _BAD_SHEET_RE.sub("_", _clean_text(raw_name)).strip()[:31] or "Sheet"
        name = base
        suffix = 1
        while name in used_names:
            name = f"{base[:28]}_{suffix}"
            suffix += 1
        used_names.add(name)
        clean_sheets.append((name, headers, rows))

    sheet_overrides = "\n".join(
        f'  <Override PartName="/xl/worksheets/sheet{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, len(clean_sheets) + 1)
    )
    wb_sheets_xml = "".join(
        f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
        for i, (name, _, _) in enumerate(clean_sheets, 1)
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{wb_sheets_xml}</sheets></workbook>'
    )
    wb_rels_items = "".join(
        f'<Relationship Id="rId{i}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(clean_sheets) + 1)
    )
    style_rid = len(clean_sheets) + 1
    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{wb_rels_items}'
        f'<Relationship Id="rId{style_rid}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>'
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".xlsx", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", _CONTENT_TYPES_XML.format(sheet_overrides=sheet_overrides))
            zf.writestr("_rels/.rels", _ROOT_RELS_XML)
            zf.writestr("xl/workbook.xml", workbook_xml)
            zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
            zf.writestr("xl/styles.xml", _STYLES_XML)
            for i, (_name, headers, rows) in enumerate(clean_sheets, 1):
                zf.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(headers, rows))
        tmp_path.replace(path)
    finally:
        tmp_path.unlink(missing_ok=True)


# ── Sheet Builders from snapshot.json ─────────────────────────────────────────

def _control_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    ctrl = snapshot.get("control") or {}
    l1 = ctrl.get("layer1") or {}
    l2 = ctrl.get("layer2") or {}
    mt = ctrl.get("main_theme") or {}
    rows = [
        ["交易日", snapshot.get("trade_date"), "生成时间", snapshot.get("generated_at")],
        ["市场环境档位", ctrl.get("regime_label"), "环境得分", ctrl.get("market_score")],
        ["是否允许开仓", "允许开仓" if ctrl.get("entry_allowed") else "禁止开新仓", "建议仓位上限(%)", ctrl.get("max_exposure_pct")],
        ["今日动作", ctrl.get("action"), "风控预警", "；".join(ctrl.get("risks") or []) or "—"],
        ["Layer1 全市场结构", f"{l1.get('label')} ({l1.get('score')})", "趋势/组合", f"{l1.get('trend')} / {l1.get('combo')}"],
        ["Layer1 隔日预期", f"{l1.get('outlook_mark')} ({l1.get('outlook_pred')} {l1.get('outlook_conf')}%)", "说明", l1.get("outlook_notes")],
        ["Layer2 短线情绪", f"{l2.get('label')} (总分 {l2.get('total_score')})", "情绪强度/反馈", f"{l2.get('strength')} / {l2.get('core_feedback')}"],
        ["Layer2 隔日预期", f"{l2.get('outlook_mark')} ({l2.get('outlook_pred')} {l2.get('outlook_conf')}%)", "警示", "、".join(l2.get("warnings") or []) or "—"],
        ["主王者题材", mt.get("name") or "—", "共振轴/预判/阶段", f"{mt.get('axis', '—')} / {mt.get('prediction', '—')} / {mt.get('stage', '—')}"],
    ]
    for idx in snapshot.get("indices") or []:
        rows.append([
            f"宽基：{idx['name']}",
            f"{idx['close']} ({idx['pct_chg']:+.2f}%)",
            f"5日 {idx.get('return5')}% · 距MA20 {idx.get('ma20_diff_pct')}%",
            idx.get("trend_state"),
        ])
    return "00_总控面板", ["项目", "结论", "补充项", "详情"], rows


def _market_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "交易日", "上涨家数", "下跌家数", "平盘", "上涨占比%", "成交额(亿)", "成交额/5日均",
        "上证涨幅%", "涨停(非ST)", "跌停(非ST)", "炸板", "封板率%", "连板家数", "连板高度",
        "1进2%", "2进3%", "3进4%", "3板+封板%", "情绪强度", "主力净流(亿)", "主力占比%",
        "L1得分", "L1标签", "L1趋势", "L2总分", "L2标签", "龙头反馈",
    ]
    rows = []
    for m in reversed(snapshot.get("market") or []):
        tot = m["up"] + m["down"] + m["flat"]
        up_ratio = round(m["up"] / tot * 100.0, 1) if tot > 0 else 0.0
        rows.append([
            m["date"], m["up"], m["down"], m["flat"], up_ratio, m["turnover_yi"], m.get("turnover_ratio5"),
            m.get("sh_pct"), m.get("limit_up"), m.get("limit_down"), m.get("zhaban"), m.get("seal_rate"),
            m.get("lb_count"), m.get("lb_height"), m.get("rate_1to2"), m.get("rate_2to3"), m.get("rate_3to4"),
            m.get("seal_rate_3p"), m.get("emotion_strength"), m.get("net_inflow_yi"), m.get("net_inflow_rate"),
            m.get("l1_score"), m.get("l1_label"), m.get("l1_trend"), m.get("l2_score"), m.get("l2_label"),
            m.get("core_feedback"),
        ])
    return "01_市场环境监控表", headers, rows


def _ladder_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    emo = snapshot.get("emotion") or {}
    headers = ["板数标签", "严格连板", "股票代码", "股票名称", "封板形态", "开板次数", "涨跌幅%", "换手率%", "封单额(亿)", "涨停原因"]
    rows = [
        [r["tag"], r["strict"], r["ts_code"], r["name"], r["status"], r["open_num"], r["pct_chg"], r["turnover_rate"], r["limit_amount_yi"], r["lu_desc"]]
        for r in (emo.get("ladder") or [])
    ]
    return "02_连板梯队", headers, rows


def _board_sheet(snapshot: dict, kind: str, sheet_title: str) -> tuple[str, list[str], list[list]]:
    headers = [
        "入选", "代码", "板块名称", "趋势得分", "20日分", "10日分", "加速度", "窗口",
        "占比↑", "OBV↑", "量能↑", "资金确认", "当日%", "5日%", "20日%", "上涨天数",
        "板块上涨占比%", "成交额(亿)", "成交额占比%", "换手率%", "当日主力(亿)", "5日主力(亿)", "领涨股", "领涨股%",
    ]
    items = (snapshot.get("sectors") or {}).get(kind, {}).get("items") or []
    rows = [
        [
            r["mark"], r["ts_code"], r["name"], r["trend_score"], r["score20"], r["score10"], r["accel"], r["best_window"],
            r["ratio_up"], r["obv_up"], r["amount_up"], r["mf_confirm"], r["pct_today"], r["return5"], r["return20"],
            r["up_days"], r["up_ratio_pct"], r["amount_yi"], r["amount_ratio_pct"], r["turnover_rate"],
            r["inflow_yi"], r["inflow5_yi"], r["leading"], r["leading_pct"],
        ]
        for r in items
    ]
    return sheet_title, headers, rows


def _theme_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "入选", "代码", "题材名称", "共振轴", "关注层级", "预判标签", "阶段", "风险提示",
        "趋势得分", "10日分", "20日分", "加速度", "当日%", "5日%", "20日%", "涨停数",
        "当日主力(亿)", "5日主力(亿)", "热度", "排名", "龙头股", "龙头%",
    ]
    items = (snapshot.get("sectors") or {}).get("题材", {}).get("items") or []
    rows = [
        [
            r["mark"], r["theme_code"], r["name"], r["axis"], r["watch_level"], r["prediction"], r["stage"], r["risk"],
            r["trend_score"], r["score10"], r["score20"], r["accel"], r["pct_today"], r["return5"], r["return20"],
            r["limit_up"], r["inflow_yi"], r["inflow5_yi"], r["hot"], r["rank"], r["lead_stock"], r["lead_stock_pct"],
        ]
        for r in items
    ]
    return "05_东财题材预判", headers, rows


def _candidates_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "候选档位", "隔日候选分", "统一执行动作", "股票代码", "股票名称", "行业", "来源池子", "所属题材",
        "当日%", "5日%", "成交额(亿)", "5日量比", "自由换手%", "流通市值(亿)", "跑赢科创50",
        "当日净流(亿)", "净流占成交%", "5日净流(亿)", "5日净流占流值%", "当日龙虎净买(亿)",
        "席位结构", "命中游资", "高盛命中", "风险标签", "评分摘要", "行业同行数(剔除本股)", "同行上涨数",
    ]
    items = (snapshot.get("candidates") or {}).get("items") or []
    peers = snapshot.get("peer_review") or {}
    rows = [
        [
            r["tier"], r["score"], r["exec_action"], r["ts_code"], r["name"], r["industry"], r["sources"],
            "、".join(r.get("themes") or []), r["pct_today"], r["return5"], r["amount_yi"], r["vol_ratio5"],
            r["turnover_f"], r["circ_mv_yi"], r["outperform_kcb"], r["inflow_yi"], r["inflow_turn_pct"],
            r["d5_inflow_yi"], r["d5_mv_pct"], r["lhb_net_yi"], r["seat_structure"],
            "、".join(r.get("hm_names") or []), r["goldman_hit"], r["risk_flags"], r["reason"],
            peers.get(r["ts_code"], {}).get("peers"), peers.get(r["ts_code"], {}).get("peer_up"),
        ]
        for r in items
    ]
    return "06_隔日候选股", headers, rows


def _etf_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "ETF代码", "ETF名称", "风格", "细分方向", "观察角色", "技术状态标签", "统一执行动作", "建议仓位",
        "独立技术动作", "大盘闸门覆写", "收盘价", "当日%", "3日%", "5日%", "10日%", "5日超额%", "连赢天数",
        "均线排列", "站MA20", "距MA5%", "5日量比", "RSI6", "MACD",
        "份额数据日", "1日比较基期", "5日比较基期", "1日份额%", "5日份额%", "申赎资金信号",
        "重仓上涨占比%", "重仓主力(亿)", "重仓资金状态", "核心重仓Top3",
    ]
    items = (snapshot.get("etf") or {}).get("items") or []
    rows = [
        [
            r["ts_code"], r["name"], r["style"], r["direction"], r["role"], r["status"], r["action"], r["position"],
            r["native_action"], r["gate_override"], r["close"], r["pct_chg"], r["ret3"], r["ret5"], r["ret10"],
            r["excess5"], r["outperform_streak"], r["ma_pattern"], r["above_ma20"], r["dist_ma5_pct"],
            r["amount_ratio5"], r["rsi6"], r["macd_state"], r.get("share_date"), r.get("share_prev1_date"),
            r.get("share_prev5_date"), r.get("share_1d_pct"), r.get("share_5d_pct"),
            r.get("share_signal"), r.get("comp_up_ratio"), r.get("comp_inflow_yi"), r.get("comp_fund_state"),
            " / ".join(f"{c['name']}({c['pct_chg']:+.1f}%)" for c in (r.get("core_top3") or [])),
        ]
        for r in items
    ]
    return "07_核心ETF决策表", headers, rows


def _nhnl_margin_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "日期", "250日新高", "250日新低", "250日NHNL", "250日新高占比%", "250日新低占比%",
        "65日NHNL", "20日NHNL", "融资余额(亿)", "融券余额(亿)", "当日融资净流(亿)",
        "5日融资净流(亿)", "融资余额MA20(亿)", "融资余额250日分位%",
    ]
    nh_rows = {r["date"]: r for r in ((snapshot.get("nhnl") or {}).get("series") or [])}
    mg_rows = {r["date"]: r for r in ((snapshot.get("margin") or {}).get("series") or [])}
    dates = sorted(set(nh_rows) | set(mg_rows))
    rows = []
    for d in dates:
        nh = nh_rows.get(d, {})
        mg = mg_rows.get(d, {})
        rows.append([
            d, nh.get("nh_250"), nh.get("nl_250"), nh.get("nhnl_250"), nh.get("nh_ratio_250"), nh.get("nl_ratio_250"),
            nh.get("nhnl_65"), nh.get("nhnl_20"), mg.get("rzye_yi"), mg.get("rqye_yi"), mg.get("rz_net_yi"),
            mg.get("rz_net_5d_yi"), mg.get("rzye_ma20_yi"), mg.get("rzye_250d_pct"),
        ])
    return "08_NHNL与两融趋势", headers, rows


def _margin_risk_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "代码", "名称", "行业", "净流出风险分", "风险等级", "净流出状态", "价资关系", "辅助标签",
        "融资余额(亿)", "当日净流(亿)", "5日净流(亿)", "20日净流(亿)", "20日余额变化%",
        "20日流出占成交%", "20日流出天数", "5日涨跌%", "20日涨跌%", "融资占流值%", "风险依据",
    ]
    items = (snapshot.get("margin") or {}).get("high_risk_stocks") or []
    rows = [
        [
            r["ts_code"], r["name"], r["industry"], r["risk_score"], r["risk_level"], r["outflow_status"],
            r["price_flow_signal"], r["risk_tag"], r["rzye_yi"], r["rz_net_1d_yi"], r["rz_net_5d_yi"],
            r["rz_net_20d_yi"], r["rzye_chg_20d_pct"], r["outflow_amt_ratio_20_pct"], r["neg_days_20"],
            r["ret_5d_pct"], r["ret_20d_pct"], r["rzye_mv_pct"], r["risk_reason"],
        ]
        for r in items
    ]
    return "09_两融流出高风险股", headers, rows


def _sw_valuation_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "层级", "代码", "行业名称", "上级行业", "估值水位", "双低机会", "综合10年分位%",
        "PE", "PE_10年分位%", "PE_5年分位%", "PE_10年中位", "PE_10年最高", "PE最高日期",
        "PB", "PB_10年分位%", "PB_5年分位%", "PB_10年中位", "PB_10年最高", "PB最高日期",
        "当日%", "20日%", "总市值(亿)",
    ]
    lvls = (snapshot.get("valuation") or {}).get("levels") or {}
    rows = []
    for lvl in ("L1", "L2", "L3"):
        for r in lvls.get(lvl) or []:
            rows.append([
                lvl, r["ts_code"], r["name"], r["parent_name"], r["zone"], r["double_low"], r["combo_pct"],
                r["pe"], r["pe_pct_10y"], r["pe_pct_5y"], r["pe_med_10y"], r["pe_max_10y"], r["pe_max_date"],
                r["pb"], r["pb_pct_10y"], r["pb_pct_5y"], r["pb_med_10y"], r["pb_max_10y"], r["pb_max_date"],
                r["pct_chg"], r["ret20"], r["total_mv_yi"],
            ])
    return "10_申万行业PEPB估值", headers, rows


def _earnings_strategy_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "策略信号", "双策略命中", "代码", "名称", "行业", "公告日", "报告期", "公告类型", "预告类型",
        "业绩变动%", "单季同比%", "单季环比%", "扣非LTM(亿)", "总市值(亿)", "扣非PE", "最优PEG",
        "PEG口径", "次日跳空高开%", "建议高开区间", "price_in异常", "前1周%", "前1月%",
        "现金头寸(亿)", "净现金头寸(亿)", "林奇FCF(亿)", "企业FCF(亿)", "信号依据",
    ]
    earnings = snapshot.get("earnings") or {}
    items = earnings.get("strategy_full") or earnings.get("strategy") or []
    rows = [
        [
            r["signal"], r["dual_tag"], r["ts_code"], r["name"], r["industry"], r["ann_iso"], r["end_iso"],
            r["event_type"], r["forecast_type"], r["amp_pct"], r["yoy_pct"], r["qoq_pct"], r["ltm_yi"],
            r["total_mv_yi"], r["pe_dedt"], r["best_peg"], r["best_peg_label"], r["gap_pct"],
            r["suggest_gap"], r["price_in"], r["ret_1w"], r["ret_1m"], r["cash_pos_yi"],
            r["net_cash_yi"], r["lynch_fcf_yi"], r["fcff_yi"], r["reason"],
        ]
        for r in items
    ]
    return "11_净利润断层策略", headers, rows


def _cash_rich_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "代码", "名称", "行业", "报告期", "总市值(亿)", "现金头寸(亿)", "净现金头寸(亿)",
        "经营现金流(亿)", "资本开支(亿)", "彼得林奇FCF(亿)", "企业FCF(亿)", "净利润同比%", "现金流同比%", "ROE%",
    ]
    earnings = snapshot.get("earnings") or {}
    items = earnings.get("cash_rich_full") or earnings.get("cash_rich") or []
    rows = [
        [
            r["ts_code"], r["name"], r["industry"], r["end_iso"], r["total_mv_yi"], r["cash_pos_yi"],
            r["net_cash_yi"], r["ocf_yi"], r["capex_yi"], r["lynch_fcf_yi"], r["fcff_yi"],
            r["np_yoy"], r["ocf_yoy"], r["roe"],
        ]
        for r in items
    ]
    return "12_现金流富裕公司", headers, rows


def _style_radar_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    sr = snapshot.get("style_radar") or {}
    headers = [
        "维度", "风格", "样本数", "上涨/下跌", "上涨占比%", "均涨跌%", "中位数%",
        "日内均高%", "日内均低%", "高开回落率%", "冲高回落率%", "收盘近高率%",
        "放量占比%", "量价配合率%", "量价风险率%", "风格等级", "风格分", "仓位上限%", "可执行动作",
    ]
    gates = sr.get("gates") or {}
    rows: list[list] = []
    for dim, key in (("活跃个股", "stock_rows"), ("核心ETF", "etf_rows")):
        for r in sr.get(key) or []:
            g = gates.get(r["style"], {})
            rows.append([
                dim, r["style"], r["valid_count"], f"{r['up_count']}/{r['down_count']}",
                r["up_ratio_pct"], r["avg_pct_chg"], r["median_pct_chg"], r["avg_high_pct"], r["avg_low_pct"],
                r["gap_fade_rate_pct"], r["spike_fade_rate_pct"], r["close_near_high_rate_pct"],
                r["volume_expand_rate_pct"], r["volume_price_confirm_rate_pct"], r["volume_price_risk_rate_pct"],
                g.get("regime_label"), g.get("score"), g.get("max_exposure_pct"), g.get("action"),
            ])
    return "13_科技非科技风格雷达", headers, rows


def _resilience_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "代码", "名称", "行业", "所属题材", "抗跌次数", "快涨次数", "总命中", "胜率%",
        "20日区间涨幅%", "当日%", "平均超额(pp)", "当日净流(亿)", "净流占成交%",
        "5日净流(亿)", "5日净流占流值%", "流通市值(亿)", "近期命中轨迹",
    ]
    resilience = snapshot.get("resilience") or {}
    items = resilience.get("all_items") or resilience.get("items") or []
    rows = [
        [
            r["ts_code"], r["name"], r["industry"], "、".join(r.get("themes") or []),
            r["down_hits"], r["up_hits"], r["total_hits"], r["hit_ratio_pct"],
            r["period_ret"], r["pct_today"], r["avg_excess"], r["inflow_yi"], r["inflow_turn_pct"],
            r["d5_inflow_yi"], r["d5_mv_pct"], r["circ_mv_yi"], r["recent_trail"],
        ]
        for r in items
    ]
    return "14_指数抗跌快涨韧性池", headers, rows


def _short_history_boards_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "分类", "代码", "名称", "窗口首次", "已有交易日数",
        "当日%", "3日%", "5日%", "题材涨停", "领涨股", "领涨股%",
    ]
    sectors = snapshot.get("sectors") or {}
    rows: list[list] = []
    for label, kind in (("新题材", "题材"), ("新概念", "概念")):
        for item in (sectors.get(kind) or {}).get("new_items") or []:
            rows.append([
                label, item.get("code"), item.get("name"), item.get("first_date"),
                item.get("available_days"), item.get("pct_today"), item.get("return3"),
                item.get("return5"), item.get("limit_up"), item.get("leading"),
                item.get("leading_pct"),
            ])
    return "15_短历史板块", headers, rows


def _short_review_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "交易日", "环境档位", "是否允许开仓", "完整候选池", "观察池(A/B/C)",
        "新增", "连续", "退出", "比较状态", "比较范围", "规则版本",
    ]
    status_labels = {
        "ok": "已与上一交易日比较", "first": "首日，无前日可比", "gap": "历史断档，不比较",
        "incomplete_current": "当日候选池不完整", "incomplete_previous": "前日候选池不完整",
        "archived": "已归档",
    }
    review = snapshot.get("review_history") or {}
    rows = [
        [
            row.get("date"), row.get("regime_label"),
            "允许" if row.get("entry_allowed") else "禁止",
            row.get("pool_total"), row.get("watched"), row.get("new"), row.get("continued"), row.get("exited"),
            status_labels.get(row.get("compare_status"), row.get("compare_status")),
            row.get("scope_label"), row.get("rule_version"),
        ]
        for row in review.get("short_history") or []
    ]
    return "17_候选观察日志", headers, rows


def _candidate_tracking_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "记录类型", "信号日", "变化状态", "连续天数", "候选档位", "候选分", "最终动作",
        "股票代码", "股票名称", "行业", "所属题材", "T+1交易日", "T+1收盘观察%",
        "T+1状态", "T+3交易日", "T+3收盘观察%", "T+3状态", "收益口径说明", "风险标签",
    ]
    review = snapshot.get("review_history") or {}
    trade_date = review.get("trade_date") or snapshot.get("trade_date")
    combined: list[tuple[str, dict]] = []
    combined.extend(("当日观察", {**row, "signal_date": trade_date}) for row in review.get("current_watchlist") or [])
    combined.extend(("当日退出", {**row, "signal_date": row.get("signal_date") or review.get("previous_trade_date")})
                    for row in review.get("exited") or [])
    combined.extend(("到期复核", row) for row in review.get("recent_followups") or []
                    if row.get("signal_date") != trade_date)
    rows = [
        [
            record_type, row.get("signal_date"), row.get("change_state"), row.get("streak_days"),
            row.get("tier"), row.get("score"), row.get("exec_action"), row.get("ts_code"), row.get("name"),
            row.get("industry"), "、".join(row.get("themes") or []), row.get("t1_date"),
            row.get("t1_return_pct"), row.get("t1_status"), row.get("t3_date"), row.get("t3_return_pct"),
            row.get("t3_status"), row.get("return_note"), row.get("risk_flags"),
        ]
        for record_type, row in combined
    ]
    return "16_候选跟踪", headers, rows


def _trend_breakout_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "信号类型", "趋势分", "代码", "名称", "行业", "风格", "最终动作", "原技术建议",
        "收盘价", "当日%", "成交额(亿)", "20日量比", "流通市值(亿)", "市值档位",
        "距MA20%", "前60日振幅%", "20日%", "60日%", "20日RS(沪深300)", "60日RS(沪深300)",
        "当日净流(亿)", "5日净流(亿)", "新高/突破标注", "估值与基本面标签", "风险标签",
    ]
    tb = snapshot.get("trend_breakout") or {}
    rows = [
        [
            r.get("signal"), r.get("score"), r.get("ts_code"), r.get("name"),
            r.get("industry"), r.get("style"), r.get("exec_action"), r.get("native_action"),
            r.get("close"), r.get("pct_chg"), r.get("amount_yi"), r.get("vr20"),
            r.get("circ_mv_yi"), r.get("mv_tier"), r.get("dist_ma20_pct"), r.get("base_amp_60d"),
            r.get("ret20"), r.get("ret60"), r.get("rs20_hs300"), r.get("rs60_hs300"),
            r.get("inflow_yi"), r.get("d5_inflow_yi"), "、".join(r.get("nh_flags") or []),
            "、".join(r.get("fund_tags") or []) or "—", r.get("risk_flags"),
        ]
        for r in tb.get("items") or []
    ]
    return "18_全市场趋势突破", headers, rows


def _four_red_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "四红状态", "评分", "代码", "名称", "行业", "风格", "最终动作", "原技术建议",
        "收盘价", "当日%", "高开%", "上影%", "成交额(亿)", "5日量比", "流通市值(亿)",
        "套保平台价", "破台幅度%", "套保首翻红", "趋势动量(VA4-A55)", "日线ATR13位", "开盘ATR位",
        "日线P0诊断", "当日净流(亿)", "5日净流(亿)", "附加标签", "风险标签",
    ]
    fr = snapshot.get("four_red") or {}
    rows = [
        [
            r.get("tier"), r.get("score"), r.get("ts_code"), r.get("name"),
            r.get("industry"), r.get("style"), r.get("exec_action"), r.get("native_action"),
            r.get("close"), r.get("pct_chg"), r.get("d_gap_open"), r.get("upper_shadow"),
            r.get("amount_yi"), r.get("vr5"), r.get("circ_mv_yi"),
            r.get("tq_hh"), r.get("break_pct"), "是" if r.get("tq_cross") else "否",
            r.get("mom"), r.get("d_atr_pos"), r.get("open_atr_pos"),
            r.get("p0_reasons"), r.get("inflow_yi"), r.get("d5_inflow_yi"),
            "、".join(r.get("fund_tags") or []) or "—", r.get("risk_flags"),
        ]
        for r in fr.get("items") or []
    ]
    return "19_四红首日_4RED", headers, rows


def _main_theme_radar_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "类别", "代码", "板块名称", "雷达标签", "弹性定性", "成分中位ATR%", "QMT达标股数",
        "当日%", "5日%", "20日%", "40日%", "60日%", "距MA20%", "MA20>MA60",
        "跌日抗跌超额%", "抗跌排名", "20D夏普", "夏普排名", "资金份额5/60", "当日净流(亿)", "5日净流(亿)",
        "领涨股", "高弹性核心代表股(额≥5亿·ATR≥4.5%)",
    ]
    mtr = snapshot.get("main_theme_radar") or {}
    rows = []
    for r in mtr.get("items") or []:
        cores = " / ".join(
            f"{s['name']}({s['ts_code']} 20D{s['ret20']:+.0f}% ATR{s['atr13_pct']:.1f}%)"
            for s in (r.get("core_stocks") or [])[:4]
        ) or "—"
        rows.append([
            r.get("kind"), r.get("ts_code"), r.get("name"),
            "、".join(r.get("radar_tags") or []) or "—",
            r.get("elasticity_tag"), r.get("median_atr_pct"), r.get("qmt_eligible_count"),
            r.get("pct_today"), r.get("ret5"), r.get("ret20"), r.get("ret40"), r.get("ret60"),
            r.get("dist_ma20"), bool(r.get("ma20_gt_ma60")),
            r.get("down_ex20"), r.get("down_ex20_rank"), r.get("sharpe20"), r.get("sharpe20_rank"),
            r.get("share_5_60"), r.get("inflow_yi"), r.get("inflow5_yi"),
            r.get("leading") or "—", cores,
        ])
    return "20_真主线双雷达", headers, rows


def _confluence_sheet(snapshot: dict) -> tuple[str, list[str], list[list]]:
    headers = [
        "层级", "分档", "一致分", "代码", "名称", "所属行业", "20日均额(亿)",
        "收盘价", "当日%", "当日回落%", "距MA20%", "量比VR20", "跌日抗跌/命中", "RS60/夏普",
        "ATR13%/波动", "支柱详情", "多源交集标签", "风险/执行提示",
    ]
    cf = snapshot.get("confluence") or {}
    rows: list[list] = []
    mkt = cf.get("market") or {}
    if mkt:
        dims = " | ".join(f"{d.get('name')}:{d.get('state')}({d.get('vote'):+d})" for d in (mkt.get("dimensions") or []))
        rows.append([
            "市场环境", mkt.get("label"), mkt.get("score"), "MARKET", mkt.get("a4_label"), "全市场",
            None, None, None, None, None, None, None, None, None, dims,
            (mkt.get("context") or {}).get("nhnl_state") or "—",
            mkt.get("action") or "—",
        ])
    for r in (cf.get("sectors") or {}).get("items") or []:
        p = r.get("pillars") or {}
        ptxt = " ".join(
            f"{lbl}{'✓' if p.get(k) else '·'}"
            for k, lbl in (("p1_mom", "动"), ("p2_vol_trend", "稳"), ("p3_not_hot", "非热"), ("p4_bottom_up", "底"))
        )
        rows.append([
            "行业4维", r.get("tier"), f"{r.get('score')}/4", r.get("ts_code"), r.get("name"),
            f"多头{r.get('bull_count')}/{r.get('member_count')}({r.get('bull_breadth_pct')}%)",
            None, None, r.get("pct_today"), None, r.get("dist_ma20"), r.get("share_5_60"),
            r.get("down_ex20"), r.get("sharpe20"), r.get("std20"), ptxt,
            "、".join(x for x in (r.get("elasticity_tag"), r.get("val_tag")) if x) or "—",
            "强一致行业" if r.get("score") == 4 else "次选观察",
        ])
    for r in (cf.get("stocks") or {}).get("items") or []:
        p = r.get("pillars") or {}
        ptxt = " ".join(
            f"{lbl}{'✓' if p.get(k) else '·'}"
            for k, lbl in (("p1_sector", "行"), ("p2_structure", "构"), ("p3_resil", "韧"), ("p4_ma_nest", "均"), ("p5_vol_fit", "波"))
        )
        rows.append([
            "个股5柱", r.get("tier"), f"{r.get('score')}/5", r.get("ts_code"), r.get("name"), r.get("industry"),
            r.get("amt20_yi"), r.get("close"), r.get("pct_chg"), r.get("fade_1d_pct"), r.get("dist_ma20"), r.get("vr20"),
            r.get("dn_hits"), r.get("rs60"), r.get("atr13_pct"), ptxt,
            "、".join(r.get("tags") or []) or "—", r.get("exec_note") or "—",
        ])
    avoid = cf.get("avoid") or {}
    for b in (avoid.get("blackhole") or []):
        rows.append([
            "黑洞回避", "失血破位", "回避", b.get("ts_code"), b.get("name"), b.get("kind"),
            None, None, b.get("ret5"), None, b.get("ret20"), b.get("share_5_60"),
            b.get("down_ex20"), None, None, b.get("theme_stage") or "失血破位",
            f"多头{b.get('bull_count')}/{b.get('member_count')}" if b.get("member_count") else "—",
            "未来2周禁接飞刀",
        ])
    for t in (avoid.get("hot_stock_traps") or []):
        rows.append([
            "热门排雷", t.get("trap_label"), "禁追", t.get("ts_code"), t.get("name"), t.get("industry"),
            None, None, None, t.get("fade_1d_pct"), t.get("dist_ma20"), None,
            None, t.get("ret20"), t.get("atr13_pct"), "、".join(t.get("sources") or []),
            t.get("trap_label"), "看板热但过热/长上影，等回踩勿追高",
        ])
    return "21_多方一致验证", headers, rows


def export_combined_workbook(snapshot: dict, output_path: Path) -> Path:
    sheets = [
        _control_sheet(snapshot),
        _market_sheet(snapshot),
        _ladder_sheet(snapshot),
        _board_sheet(snapshot, "行业", "03_东财行业板块"),
        _board_sheet(snapshot, "概念", "04_东财概念板块"),
        _theme_sheet(snapshot),
        _candidates_sheet(snapshot),
        _etf_sheet(snapshot),
    ]
    if snapshot.get("nhnl") or snapshot.get("margin"):
        sheets.append(_nhnl_margin_sheet(snapshot))
    if snapshot.get("margin"):
        sheets.append(_margin_risk_sheet(snapshot))
    if snapshot.get("valuation"):
        sheets.append(_sw_valuation_sheet(snapshot))
    if snapshot.get("earnings"):
        sheets.append(_earnings_strategy_sheet(snapshot))
        sheets.append(_cash_rich_sheet(snapshot))
    if snapshot.get("style_radar"):
        sheets.append(_style_radar_sheet(snapshot))
    if snapshot.get("resilience"):
        sheets.append(_resilience_sheet(snapshot))
    sectors = snapshot.get("sectors") or {}
    if any((sectors.get(k) or {}).get("new_items") is not None for k in ("概念", "题材")):
        sheets.append(_short_history_boards_sheet(snapshot))
    if snapshot.get("review_history"):
        sheets.append(_candidate_tracking_sheet(snapshot))
        sheets.append(_short_review_sheet(snapshot))
    if snapshot.get("trend_breakout"):
        sheets.append(_trend_breakout_sheet(snapshot))
    if snapshot.get("four_red"):
        sheets.append(_four_red_sheet(snapshot))
    if snapshot.get("main_theme_radar"):
        sheets.append(_main_theme_radar_sheet(snapshot))
    if snapshot.get("confluence"):
        sheets.append(_confluence_sheet(snapshot))
    write_xlsx(output_path, sheets)
    return output_path


def export_four_workbooks(snapshot: dict, output_dir: Path) -> list[Path]:
    tag = str(snapshot.get("trade_date") or "").replace("-", "")
    board_sheets = [
        _board_sheet(snapshot, "行业", "行业板块"),
        _board_sheet(snapshot, "概念", "概念板块"),
        _theme_sheet(snapshot),
    ]
    if snapshot.get("main_theme_radar"):
        board_sheets.append(_main_theme_radar_sheet(snapshot))
    sectors = snapshot.get("sectors") or {}
    if any((sectors.get(k) or {}).get("new_items") is not None for k in ("概念", "题材")):
        board_sheets.append(_short_history_boards_sheet(snapshot))
    candidate_sheets = [_candidates_sheet(snapshot)]
    if snapshot.get("review_history"):
        candidate_sheets.append(_candidate_tracking_sheet(snapshot))
        candidate_sheets.append(_short_review_sheet(snapshot))
    files = [
        (output_dir / f"市场环境监控表_{tag}.xlsx", [_control_sheet(snapshot), _market_sheet(snapshot), _ladder_sheet(snapshot)]),
        (output_dir / f"dc_board_trend_analysis_{tag}.xlsx", board_sheets),
        (output_dir / f"next_day_buy_candidates_{tag}.xlsx", candidate_sheets),
        (output_dir / f"核心ETF决策表_{tag}.xlsx", [_control_sheet(snapshot), _etf_sheet(snapshot)]),
    ]
    if snapshot.get("nhnl") or snapshot.get("margin"):
        files.append((output_dir / f"NHNL与两融趋势_{tag}.xlsx", [_nhnl_margin_sheet(snapshot), _margin_risk_sheet(snapshot)]))
    if snapshot.get("valuation"):
        files.append((output_dir / f"申万行业PEPB估值_{tag}.xlsx", [_sw_valuation_sheet(snapshot)]))
    if snapshot.get("earnings"):
        files.append((output_dir / f"净利润断层与现金富裕_{tag}.xlsx", [_earnings_strategy_sheet(snapshot), _cash_rich_sheet(snapshot)]))
    if snapshot.get("style_radar") or snapshot.get("resilience") or snapshot.get("trend_breakout") or snapshot.get("four_red"):
        extra = []
        if snapshot.get("style_radar"):
            extra.append(_style_radar_sheet(snapshot))
        if snapshot.get("resilience"):
            extra.append(_resilience_sheet(snapshot))
        if snapshot.get("trend_breakout"):
            extra.append(_trend_breakout_sheet(snapshot))
        if snapshot.get("four_red"):
            extra.append(_four_red_sheet(snapshot))
        files.append((output_dir / f"风格雷达与韧性趋势池_{tag}.xlsx", extra))
    out: list[Path] = []
    for path, sheets in files:
        write_xlsx(path, sheets)
        out.append(path)
    return out


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="从 snapshot.json 导出盘后四表 Excel（纯标准库）")
    parser.add_argument("--snapshot", type=Path, default=root / "site" / "data" / "snapshot.json")
    parser.add_argument("--output", type=Path, default=root / "site" / "data" / "daily_report.xlsx")
    parser.add_argument("--split-dir", type=Path, help="可选：额外导出四张独立工作簿到指定目录")
    args = parser.parse_args()
    snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
    export_combined_workbook(snapshot, args.output)
    print(f"已导出汇总工作簿：{args.output}")
    if args.split_dir:
        paths = export_four_workbooks(snapshot, args.split_dir)
        for p in paths:
            print(f"已导出分表：{p}")


if __name__ == "__main__":
    main()
