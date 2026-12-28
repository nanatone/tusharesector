"use strict";

const byId = (id) => document.getElementById(id);
const fmt1 = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const fmt2 = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtInt = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });

const breadthPct = (row) => {
  const total = row.up + row.down + row.flat;
  return total > 0 ? (100 * row.up) / total : 0;
};
const signedPct = (v, digits = 2) => {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const fmt = digits === 1 ? fmt1 : fmt2;
  return `${v > 0 ? "+" : ""}${fmt.format(v)}%`;
};
const signedNum = (v, digits = 2, suffix = "") => {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const fmt = digits === 0 ? fmtInt : (digits === 1 ? fmt1 : fmt2);
  return `${v > 0 ? "+" : ""}${fmt.format(v)}${suffix}`;
};
const changeClass = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");
const numOrNegInf = (v) => (v === null || v === undefined || Number.isNaN(v) ? -1e12 : v);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function setPressed(buttons, selected) {
  buttons.forEach((btn) => btn.setAttribute("aria-pressed", String(btn === selected)));
}

function fillDate(id, value) {
  const node = byId(id);
  if (!node) return;
  node.dateTime = value || "";
  node.textContent = value || "—";
}

function regimeTone(regime) {
  if (regime === "STRONG") return "tone-up";
  if (regime === "MODERATE") return "tone-info";
  if (regime === "NEUTRAL") return "tone-warn";
  return "tone-down";
}

function predictionTone(label) {
  if (label === "主升延续") return "tone-up";
  if (label === "低位启动" || label === "启动观察") return "tone-info";
  if (label === "轮动强化") return "tone-warn";
  if (label === "高位分歧") return "tone-down";
  return "tone-neutral";
}

function candTierTone(tier) {
  if (tier === "A-重点观察") return "tone-up";
  if (tier === "B-候选") return "tone-info";
  if (tier === "C-跟踪") return "tone-warn";
  return "tone-neutral";
}

function etfStatusTone(status) {
  if (status === "主升延续") return "tone-up";
  if (status === "强趋势缩量回踩" || status === "分歧低吸观察") return "tone-info";
  if (status === "高潮减仓" || status === "停牌/数据滞后") return "tone-warn";
  if (status === "放量破位退潮") return "tone-down";
  return "tone-neutral";
}

function shareSignalTone(sig) {
  if (sig === "逆势申购承接" || sig === "顺势申购流入") return "tone-up";
  if (sig === "拉高赎回流出" || sig === "顺势赎回撤退") return "tone-down";
  return "tone-neutral";
}

function compFundTone(sig) {
  if (sig === "主动流入" || sig === "分歧承接") return "tone-up";
  if (sig === "拉高流出" || sig === "资金撤退") return "tone-down";
  return "tone-neutral";
}

function feedbackTone(text) {
  if (!text || text === "-") return "tone-neutral";
  if (text.includes("昨龙掉队") || text.includes("炸板") || text.includes("跌停")) return "tone-warn";
  if (text.includes("一字") || text.includes("缩量封板")) return "tone-up";
  return "tone-neutral";
}

function leaderFateTone(fate) {
  if (!fate) return "tone-neutral";
  if (fate.startsWith("晋级")) return "tone-up";
  if (fate === "跌停" || fate === "炸板" || fate === "大面") return "tone-warn";
  if (fate === "断板走弱") return "tone-down";
  return "tone-neutral";
}

function indexStateClass(state) {
  if (!state) return "below";
  if (state.startsWith("强于MA20")) return "strong";
  if (state.startsWith("站上MA20")) return "above";
  if (state.startsWith("弱于MA20")) return "weak";
  return "below";
}

function renderTableFooter(containerId, shown, matched, total, unitLabel, isExpanded, isSearching, onToggle, defaultLimit) {
  const box = byId(containerId);
  if (!box) return;
  const info = isSearching
    ? `全样本检索命中 ${matched} / 共 ${total} ${unitLabel}（当前显示 ${shown} 条）`
    : `当前显示 ${shown} / 符合条件 ${matched} / 全样本 ${total} ${unitLabel}`;
  const nodes = [el("span", "", info)];
  if (!isSearching && matched > defaultLimit) {
    const btn = el("button", "expand-btn", isExpanded ? `收起至前 ${defaultLimit} 条` : `展开全部 ${matched} 条`);
    btn.type = "button";
    btn.addEventListener("click", onToggle);
    nodes.push(btn);
  }
  box.replaceChildren(...nodes);
}

// UI State
const state = {
  metric: "breadth",
  mtrTab: "auto",
  mtrKind: "all",
  mtrHighElOnly: false,
  mtrNoBleed: false,
  mtrQuery: "",
  mtrShowAll: false,
  boardCategory: "行业",
  boardSort: "byScore",
  boardStarOnly: false,
  boardQuery: "",
  boardShowAll: false,
  themeTier: "all",
  themeSort: "pred",
  themeAxis: "all",
  themeQuery: "",
  themeShowAll: false,
  candTier: "all",
  candSort: "score",
  candLhbOnly: false,
  candGoldmanOnly: false,
  candQuery: "",
  candShowAll: false,
  etfStyle: "all",
  etfSort: "default",
  etfStatus: "all",
  etfQuery: "",
  ladderStrictOnly: false,
  bmMetric: "nhnl250",
  marginTab: "risk",
  marginLevel: "all",
  marginQuery: "",
  marginShowAll: false,
  valLevel: "L1",
  valZone: "all",
  valSort: "combo",
  valQuery: "",
  valShowAll: false,
  earnTab: "strategy",
  earnFilter: "all",
  earnNetCashOnly: false,
  earnQuery: "",
  earnShowAll: false,
  resFlow: "all",
  resSort: "default",
  resQuery: "",
  resShowAll: false,
  tbSignal: "all",
  tbMv: "all",
  tbSort: "default",
  tbQuery: "",
  tbShowAll: false,
  tbBlindspotOnly: false,
  frTier: "all",
  frMv: "all",
  frSort: "default",
  frQuery: "",
  frShowAll: false,
  frBlindspotOnly: false,
  cfSecTier: "tier4",
  cfSecHighEl: false,
  cfSecLowVol: false,
  cfSecQuery: "",
  cfSecShowAll: false,
  cfStkTier: "inst",
  cfNoMarginRisk: true,
  cfNoFadeRisk: true,
  cfStkQuery: "",
  cfStkShowAll: false,
  cfBlindspotOnly: false,
};

const QMT_POOL_STORAGE_KEY = "tusharesector_local_qmt_pool_v1";
let localQmtPool = null; // { name, codes: Set<string>, updatedAt }
try {
  const savedQmt = JSON.parse(localStorage.getItem(QMT_POOL_STORAGE_KEY) || "null");
  if (savedQmt && Array.isArray(savedQmt.codes) && savedQmt.codes.length) {
    localQmtPool = { name: savedQmt.name || "本地QMT池", codes: new Set(savedQmt.codes), updatedAt: savedQmt.updatedAt || "" };
  }
} catch {}
let lastFilteredBreakouts = [];
let lastFilteredFourRed = [];
let lastFilteredConfluence = [];

let snapshot = null;

// ── 1. Control Panel ──────────────────────────────────────────────────────────

const leaderLabels = new Map();

function leaderNote(code) {
  const labels = leaderLabels.get(code);
  if (!labels) return "";
  return [labels.today.length && "今日主线 · " + labels.today.join("、"),
          labels.prior.length && "前期主线 · " + labels.prior.join("、")].filter(Boolean).join("　");
}

function appendLeaderNote(cell, code) {
  const note = leaderNote(code);
  if (note) cell.append(el("span", "cell-sub wrap", note));
}

function showLeader(row, ranks, dates) {
  const dialog = byId("leader-dialog");
  const search = byId("leader-search");
  const picks = new Map(snapshot.candidates.items.map(r => [r.ts_code, r]));
  byId("leader-title").textContent = row.name + " · " + row.status;
  byId("leader-metrics").replaceChildren(
    el("div", "", `今日 ${signedPct(row.pct)}　上涨 ${fmt1.format(row.up_pct)}%　近5日 ${signedPct(row.return5)}`),
    el("div", "", `强度 ${fmt2.format(row.score)}　量倍数 ${fmt2.format(row.volume_ratio)}×　涨停 ${row.limit_count} 只`),
    el("div", "muted", `综合排名　${dates}`),
    el("strong", "", ranks),
  );
  function renderMembers() {
    const q = search.value.trim().toLowerCase();
    const members = row.members.filter(s => (s.code + " " + s.name).toLowerCase().includes(q));
    byId("leader-count").textContent = `成交额排序 · ${members.length} / ${row.members.length} 只`;
    byId("leader-stocks").replaceChildren(...members.map(s => {
      const tr = el("tr");
      const pick = picks.get(s.code);
      const name = tr.insertCell();
      name.append(el("strong", "", s.name), el("span", "cell-sub", s.code));
      tr.append(el("td", changeClass(s.pct), signedPct(s.pct)), el("td", "", fmt2.format(s.amount_yi)));
      if (s.limit_up) tr.cells[1].append(el("span", "cell-sub", "涨停"));
      const tier = tr.insertCell();
      tier.textContent = pick?.tier || "未入候选";
      if (pick) tier.append(el("span", "cell-sub wrap", pick.exec_action));
      return tr;
    }));
  }
  search.value = "";
  search.oninput = renderMembers;
  renderMembers();
  byId("leader-close").onclick = () => dialog.close();
  dialog.showModal();
  dialog.querySelector(".table-wrap").scrollTop = 0;
}

function renderDailyLeaders() {
  const data = snapshot.daily_leaders;
  leaderLabels.clear();
  byId("leader-dialog").close();
  byId("leader-content").hidden = !data;
  if (!data) {
    byId("leader-scope").textContent = "本期缺少可核验的主线数据";
    return;
  }
  const days = Object.keys(data.history).sort();
  const dates = days.map(d => d.slice(4, 6) + "/" + d.slice(6)).join(" → ");
  const latest = data.history[days.at(-1)];
  byId("leader-scope").textContent = `${snapshot.trade_date} · ${data.ranked_count} 个概念参与评分 · 仅作盘后观察`;
  byId("leader-dates").textContent = "排名　" + dates;
  byId("leader-dates").title = "近三个交易日的全样本综合排名";
  const ranks = row => [...row.prior_ranks, latest.ranks[row.code]].map(n => n ?? "—").join(" → ");
  function topicButton(row, key) {
    const btn = el("button", "", row.name);
    btn.type = "button";
    btn.title = row.status + " · 近三日排名 " + ranks(row) + " · 查看成分";
    btn.onclick = () => showLeader(row, ranks(row), dates);
    for (const s of row.members) {
      if (!leaderLabels.has(s.code)) leaderLabels.set(s.code, {today: [], prior: []});
      leaderLabels.get(s.code)[key].push(row.name);
    }
    return btn;
  }
  const rows = data.top.map((r, i) => {
    const tr = el("tr");
    tr.insertCell().append(el("span", "muted", `${i + 1}　`), topicButton(r, "today"));
    tr.insertCell().append(el("strong", "", fmt2.format(r.score)));
    tr.append(
      el("td", changeClass(r.pct), signedPct(r.pct)), el("td", "", fmt1.format(r.up_pct) + "%"),
      el("td", changeClass(r.return5), signedPct(r.return5)), el("td", "", fmt2.format(r.volume_ratio) + "×"),
      el("td", "", `${r.limit_count} / ${r.members.length}`),
      el("td", "", r.members.slice(0, 3).map(s => s.name).join("、")), el("td", "", ranks(r)),
    );
    tr.insertCell().append(el("span", "badge " + (r.status === "新上榜" ? "tone-neutral" : "tone-info"), r.status));
    return tr;
  });
  if (!rows.length) {
    const tr = el("tr");
    tr.insertCell().colSpan = 10;
    tr.cells[0].textContent = "今日没有同时收涨且至少半数成分上涨的概念";
    rows.push(tr);
  }
  // The dashboard is hidden until the first snapshot has been rendered.
  if (location.hash === "#daily-leaders" && !byId("leader-rows").childElementCount) {
    requestAnimationFrame(() => byId("daily-leaders").scrollIntoView({behavior: "instant"}));
  }
  byId("leader-rows").replaceChildren(...rows);
  const track = byId("leader-track");
  track.replaceChildren();
  const pending = new Map(data.tracking.map(r => [r.code, r]));
  for (const day of days.slice(0, -1).reverse()) {
    const line = el("div", "watch-list");
    line.append(el("span", "muted", day.slice(4, 6) + "/" + day.slice(6)));
    for (const {code} of data.history[day].top) {
      const r = pending.get(code);
      if (!r) continue;
      pending.delete(code);
      if (!r.members.length) {
        line.append(el("span", "muted", r.name + " · 数据不足"));
        continue;
      }
      const btn = topicButton(r, "prior");
      btn.append(el("span", changeClass(r.pct), " " + signedPct(r.pct)));
      line.append(btn);
    }
    if (line.childElementCount > 1) track.append(line);
  }
  if (!track.childElementCount) track.append(el("span", "muted", "近两日没有退出项"));
}

function renderControl() {
  const ctrl = snapshot.control;
  if (!ctrl) return;

  const reg = byId("ctrl-regime");
  reg.textContent = ctrl.regime_label;
  reg.className = `badge badge-lg ${regimeTone(ctrl.regime)}`;

  const entry = byId("ctrl-entry");
  entry.textContent = ctrl.entry_allowed ? "允许开仓" : "禁止开新仓";
  entry.className = `badge ${ctrl.entry_allowed ? "tone-up" : "tone-down"}`;

  byId("ctrl-score").textContent = `${ctrl.market_score > 0 ? "+" : ""}${ctrl.market_score}`;
  byId("ctrl-exposure").textContent = `${ctrl.max_exposure_pct}%`;
  byId("ctrl-action").textContent = ctrl.action;

  const factorLabels = { breadth: "广度", risk_appetite: "涨跌停", liquidity: "量能", ladder: "梯队", rhythm: "节奏" };
  const pills = Object.entries(factorLabels).map(([key, name]) => {
    const val = ctrl.component_scores?.[key] ?? 0;
    const tone = val > 0 ? "tone-up" : val < 0 ? "tone-down" : "tone-neutral";
    return el("span", `badge ${tone}`, `${name} ${val > 0 ? "+1" : val}`);
  });
  byId("ctrl-factors").replaceChildren(...pills);

  byId("ctrl-reasons").replaceChildren(...(ctrl.reasons || []).map((r) => el("li", "", r)));

  // Layer 1 & Layer 2
  const phaseClass = (label) => (/修复|高潮/.test(label || "") ? "up" : /分歧|冰点/.test(label || "") ? "down" : "");
  const l1 = ctrl.layer1;
  byId("l1-label").textContent = l1.label;
  byId("l1-label").className = phaseClass(l1.label);
  byId("l1-score").textContent = `分 ${signedNum(l1.score, 1)}`;
  byId("l1-trend").textContent = l1.trend;
  byId("l1-combo").textContent = l1.combo === "-" ? "常规切换" : `${l1.combo}类组合`;
  byId("l1-outlook").textContent = `隔日观察：${l1.outlook_mark}（${l1.outlook_pred} · 规则信心分 ${l1.outlook_conf}/100）${l1.outlook_notes ? ` · ${l1.outlook_notes}` : ""}`;

  const l2 = ctrl.layer2;
  byId("l2-label").textContent = l2.label;
  byId("l2-label").className = phaseClass(l2.label);
  byId("l2-score").textContent = `总分 ${signedNum(l2.total_score, 1)}`;
  byId("l2-strength").textContent = `强度 ${l2.strength !== null ? fmt2.format(l2.strength) : "—"}`;
  const fbText = l2.core_feedback && l2.core_feedback !== "-" ? l2.core_feedback : "龙头平稳";
  const fbNode = byId("l2-feedback");
  fbNode.textContent = fbText;
  fbNode.className = `badge ${feedbackTone(fbText)}`;
  byId("l2-outlook").textContent = `隔日观察：${l2.outlook_mark}（${l2.outlook_pred} · 规则信心分 ${l2.outlook_conf}/100）${l2.outlook_notes ? ` · ${l2.outlook_notes}` : ""}`;

  // Dual-track leader inline pills
  const leaderNodes = [];
  (l2.prev_leaders || []).slice(0, 3).forEach((p) => {
    const pctStr = p.today_pct !== null && p.today_pct !== undefined ? ` ${signedPct(p.today_pct, 1)}` : "";
    leaderNodes.push(el("span", `badge ${leaderFateTone(p.fate)}`, `昨${p.prev_boards}板 ${p.name}→${p.fate}${pctStr}`));
  });
  (l2.today_leaders || []).slice(0, 2).forEach((t) => {
    leaderNodes.push(el("span", "chip", `今${t.boards}板 ${t.name}(${t.status})`));
  });
  const l2LeadersBox = byId("l2-leaders");
  l2LeadersBox.hidden = leaderNodes.length === 0;
  l2LeadersBox.replaceChildren(...leaderNodes);

  const warnBadges = (l2.warnings || []).map((w) => {
    const isPos = w.includes("共振") || w.includes("转强") || w.includes("封板");
    const isNeg = w.includes("分歧") || w.includes("衰竭") || w.includes("虚高") || w.includes("滞涨") || w.includes("转弱") || w.includes("散乱") || w.includes("炸板") || w.includes("掉队");
    return el("span", `badge ${isPos ? "tone-up" : isNeg ? "tone-warn" : "tone-neutral"}`, w);
  });
  byId("l2-warnings").replaceChildren(...warnBadges);

  // Mainline & Watch themes
  const mainBox = byId("ctrl-main-theme");
  const mt = ctrl.main_theme;
  if (mt) {
    const head = el("div", "main-theme-head");
    head.append(
      el("strong", "", mt.name),
      el("span", `badge ${predictionTone(mt.prediction)}`, mt.prediction),
      el("span", "chip", mt.axis),
      el("span", "chip", `${mt.stage}期`),
    );
    const meta = el(
      "div",
      "muted",
      `得分 ${fmt2.format(mt.score)} · 5日 ${signedPct(mt.return5)} · 主力 ${signedNum(mt.inflow_yi, 2, "亿")}` +
      (mt.lead_stock ? ` · 龙头 ${mt.lead_stock}(${signedPct(mt.lead_stock_pct, 1)})` : "") +
      (mt.risk && mt.risk !== "—" ? ` · 风险：${mt.risk}` : ""),
    );
    mainBox.replaceChildren(head, meta);
  } else {
    mainBox.replaceChildren(el("span", "muted", "暂无明确重点题材"));
  }

  const watches = (ctrl.watch_themes || []).map((w) => {
    const box = el("span", "watch-item");
    box.append(el("strong", "", w.name), ` · ${w.prediction} (加速 ${signedNum(w.accel, 1)})`);
    return box;
  });
  byId("ctrl-watch-themes").replaceChildren(...(watches.length ? watches : [el("span", "muted", "暂无低位加速题材")]));

  const axes = (ctrl.resonance_axes || []).map((a) => {
    const box = el("span", "axis-item");
    box.title = `代表题材：${(a.top_themes || []).join("、")}`;
    box.append(el("strong", "", a.axis), ` ${a.count}个 · 5日 ${signedPct(a.avg_ret5, 1)}`);
    return box;
  });
  byId("ctrl-axes").replaceChildren(...(axes.length ? axes : [el("span", "muted", "题材分散，无显著共振轴")]));

  // Risk banner
  const riskBanner = byId("ctrl-risks");
  const risks = ctrl.risks || [];
  if (risks.length) {
    riskBanner.hidden = false;
    riskBanner.className = `risk-banner${(ctrl.hard_blocks || []).length ? " severe" : ""}`;
    byId("ctrl-risk-items").replaceChildren(...risks.map((r) => el("span", "", `• ${r}`)));
  } else {
    riskBanner.hidden = true;
  }
}

// ── 2. Indices, Market Cards & 20-day Interactive Chart ───────────────────────

function renderIndices() {
  const cards = (snapshot.indices || []).map((idx) => {
    const card = el("div", "index-card");
    const head = el("div", "index-head");
    head.append(
      el("span", "index-name", idx.name),
      el("span", `badge ${idx.above_ma20 ? "tone-up" : "tone-down"}`, idx.trend_state),
    );

    const mid = el("div", "index-head");
    mid.append(
      el("span", `index-close ${changeClass(idx.pct_chg)}`, fmt2.format(idx.close)),
      el("strong", changeClass(idx.pct_chg), signedPct(idx.pct_chg)),
    );

    const meta = el("div", "index-meta");
    meta.append(
      el("span", "", `5日 ${signedPct(idx.return5)}`),
      el("span", "", `距MA20 ${signedPct(idx.ma20_diff_pct)}`),
      el("span", "", `量比 ${idx.amount_ratio5 !== null ? `${fmt2.format(idx.amount_ratio5)}x` : "—"}`),
    );

    const dots = el("div", "state-dots");
    (idx.recent_5d || []).forEach((d) => {
      const shortDate = d.date.slice(5);
      const shortState = d.state.split("·")[0].replace("MA20", "");
      const dot = el("span", `state-dot ${indexStateClass(d.state)}`);
      dot.append(el("span", "state-dot-date", shortDate), el("span", "state-dot-lbl", shortState));
      dot.title = `${d.date} · ${d.state} (${signedPct(d.pct_chg)})`;
      dots.append(dot);
    });

    card.append(head, mid, meta, dots);
    return card;
  });
  byId("indices-grid").replaceChildren(...cards);
}

function renderMarketCards() {
  const latest = snapshot.market.at(-1);
  byId("market-share").textContent = `${fmt1.format(breadthPct(latest))}%`;
  byId("market-up").textContent = fmtInt.format(latest.up);
  byId("market-down").textContent = fmtInt.format(latest.down);
  byId("market-flat").textContent = fmtInt.format(latest.flat);

  byId("market-turnover").textContent = `${fmtInt.format(latest.turnover_yi)} 亿`;
  const tr = latest.turnover_ratio5;
  byId("market-turnover-ratio").textContent = tr !== null && tr !== undefined
    ? `较前5日均额 ${fmt2.format(tr)}x（${tr >= 1.05 ? "放量" : tr <= 0.97 ? "缩量" : "平量"}）`
    : "沪深北合计成交额";

  byId("market-zt").textContent = fmtInt.format(latest.limit_up ?? 0);
  byId("market-dt").textContent = fmtInt.format(latest.limit_down ?? 0);
  byId("market-zb").textContent = fmtInt.format(latest.zhaban ?? 0);
  byId("market-seal-rate").textContent = `封板率 ${latest.seal_rate !== null ? `${fmt1.format(latest.seal_rate)}%` : "—"} · 连板高度 ${latest.lb_height ?? 0} 板`;

  const inflow = latest.net_inflow_yi;
  const infEl = byId("market-inflow");
  infEl.textContent = inflow !== null && inflow !== undefined ? signedNum(inflow, 1, " 亿") : "—";
  infEl.className = changeClass(inflow || 0);
  byId("market-inflow-detail").textContent = inflow !== null && inflow !== undefined
    ? `占比 ${signedPct(latest.net_inflow_rate)} · 超大单 ${signedNum(latest.elg_inflow_yi, 1, "亿")}`
    : "暂无大盘资金流";
}

function formatDayReadout(row) {
  const parts = [
    row.date,
    `上涨占比 ${fmt1.format(breadthPct(row))}% (${row.up}/${row.down})`,
    `成交额 ${fmtInt.format(row.turnover_yi)}亿`,
    `涨/跌停 ${row.limit_up ?? 0}/${row.limit_down ?? 0}`,
  ];
  if (row.net_inflow_yi !== null && row.net_inflow_yi !== undefined) {
    parts.push(`主力 ${signedNum(row.net_inflow_yi, 1, "亿")}`);
  }
  if (row.l1_label) parts.push(`L1:${row.l1_label}(${signedNum(row.l1_score, 1)})`);
  if (row.l2_label) parts.push(`L2:${row.l2_label}`);
  if (row.core_feedback && row.core_feedback !== "-") parts.push(`龙头:${row.core_feedback}`);
  return parts.join(" · ");
}

function renderMarketChart() {
  const rows = snapshot.market;
  const m = state.metric;
  const container = byId("chart-points");
  const diverging = m === "limits" || m === "inflow" || m === "l1";
  container.classList.toggle("diverging", diverging);

  fillDate("first-date", rows[0].date);
  fillDate("last-date", rows.at(-1).date);

  let maxVal = 100;
  if (m === "breadth") {
    byId("scale-max").textContent = "100%";
    byId("scale-mid").textContent = "50%";
    byId("scale-min").textContent = "0";
  } else if (m === "turnover") {
    maxVal = Math.max(2000, 2000 * Math.ceil(Math.max(...rows.map((r) => r.turnover_yi)) / 2000));
    byId("scale-max").textContent = `${fmtInt.format(maxVal)}亿`;
    byId("scale-mid").textContent = `${fmtInt.format(maxVal / 2)}亿`;
    byId("scale-min").textContent = "0";
  } else if (m === "limits") {
    maxVal = Math.max(20, 20 * Math.ceil(Math.max(...rows.map((r) => Math.max(r.limit_up || 0, r.limit_down || 0))) / 20));
    byId("scale-max").textContent = `涨停 ${maxVal}`;
    byId("scale-mid").textContent = "0";
    byId("scale-min").textContent = `跌停 ${maxVal}`;
  } else if (m === "inflow") {
    const absMax = Math.max(100, ...rows.map((r) => Math.abs(r.net_inflow_yi || 0)));
    maxVal = 100 * Math.ceil(absMax / 100);
    byId("scale-max").textContent = `+${maxVal}亿`;
    byId("scale-mid").textContent = "0";
    byId("scale-min").textContent = `-${maxVal}亿`;
  } else {
    maxVal = 8;
    byId("scale-max").textContent = "+8";
    byId("scale-mid").textContent = "0";
    byId("scale-min").textContent = "-8";
  }

  const points = rows.map((row) => {
    const label = formatDayReadout(row);
    const point = el("button", "chart-point");
    point.type = "button";
    point.setAttribute("aria-label", label);

    if (m === "breadth" || m === "turnover") {
      const val = m === "breadth" ? breadthPct(row) : row.turnover_yi;
      const bar = el("span", "bar-single");
      bar.style.setProperty("--h", `${Math.max(1, (val / maxVal) * 100)}%`);
      point.append(bar);
    } else if (m === "limits") {
      if (row.limit_up > 0) {
        const upBar = el("span", "bar-pos");
        upBar.style.setProperty("--h", `${Math.min(50, Math.max(1, (row.limit_up / maxVal) * 50))}%`);
        point.append(upBar);
      }
      if (row.limit_down > 0) {
        const dnBar = el("span", "bar-neg");
        dnBar.style.setProperty("--h", `${Math.min(50, Math.max(1, (row.limit_down / maxVal) * 50))}%`);
        point.append(dnBar);
      }
    } else {
      const val = m === "inflow" ? (row.net_inflow_yi || 0) : (row.l1_score || 0);
      if (val >= 0) {
        const bar = el("span", "bar-pos");
        bar.style.setProperty("--h", `${Math.min(50, Math.max(1, (val / maxVal) * 50))}%`);
        point.append(bar);
      } else {
        const bar = el("span", "bar-neg");
        bar.style.setProperty("--h", `${Math.min(50, Math.max(1, (Math.abs(val) / maxVal) * 50))}%`);
        point.append(bar);
      }
    }

    const show = () => { byId("chart-readout").textContent = label; };
    point.addEventListener("pointerenter", show);
    point.addEventListener("focus", show);
    point.addEventListener("click", show);
    return point;
  });

  container.replaceChildren(...points);
  byId("chart-readout").textContent = formatDayReadout(rows.at(-1));
}

// ── 3. Emotion & Ladder ───────────────────────────────────────────────────────

function renderEmotion() {
  const emo = snapshot.emotion;
  if (!emo) return;
  const e = emo.latest;

  const kpis = [
    ["连板家数 / 高度", `${e.lb_count ?? 0} 家 · ${e.lb_height ?? 0} 板`],
    ["情绪强度指数", e.emotion_strength !== null ? fmt2.format(e.emotion_strength) : "—"],
    ["1进2 晋级率", e.rate_1to2 !== null ? `${fmt1.format(e.rate_1to2)}%` : "—"],
    ["2进3 晋级率", e.rate_2to3 !== null ? `${fmt1.format(e.rate_2to3)}%` : "—"],
    ["3进4 / 3板+封板", `${e.rate_3to4 !== null ? `${fmt1.format(e.rate_3to4)}%` : "—"} / ${e.seal_rate_3p !== null ? `${fmt1.format(e.seal_rate_3p)}%` : "—"}`],
    ["炸板率", e.zhaban_rate !== null ? `${fmt1.format(e.zhaban_rate)}%` : "—"],
  ];
  byId("emotion-kpis").replaceChildren(...kpis.map(([label, val]) => {
    const box = el("div", "kpi-mini");
    box.append(el("span", "", label), el("strong", "", val));
    return box;
  }));

  // Dual-track leader strip
  const prevCol = el("div", "leader-col");
  prevCol.append(el("span", "leader-col-title", "昨日最高板去向："));
  const prevList = e.prev_leaders || [];
  if (prevList.length) {
    prevList.forEach((p) => {
      const pct = p.today_pct !== null && p.today_pct !== undefined ? ` (${signedPct(p.today_pct, 1)})` : "";
      prevCol.append(el("span", `badge ${leaderFateTone(p.fate)}`, `昨${p.prev_boards}板 ${p.name} → ${p.fate}${pct}`));
    });
  } else {
    prevCol.append(el("span", "muted", "昨日无 2 板及以上高标"));
  }

  const todayCol = el("div", "leader-col");
  todayCol.append(el("span", "leader-col-title", "今日最高板表现："));
  const todayList = e.today_leaders || [];
  if (todayList.length) {
    todayList.forEach((t) => {
      const openTxt = t.open_num > 0 ? `·开${t.open_num}` : "";
      todayCol.append(el("span", "badge tone-up", `今${t.boards}板 ${t.name} (${t.status}${openTxt})`));
    });
    if (e.today_leader_hint && e.today_leader_hint !== "-") {
      todayCol.append(el("span", "chip", e.today_leader_hint));
    }
  } else {
    todayCol.append(el("span", "muted", "当日无严格连板"));
  }
  byId("emotion-leaders").replaceChildren(prevCol, todayCol);

  const themes = (emo.hot_limit_themes || []).map((t) => {
    const row = el("div", "hot-theme-row");
    const top = el("div", "hot-theme-top");
    top.append(el("strong", "", t.name), el("span", "badge tone-up", `${t.count} 家涨停`));
    row.append(top, el("div", "hot-theme-stocks", (t.stocks || []).join("、")));
    return row;
  });
  byId("hot-limit-themes").replaceChildren(...(themes.length ? themes : [el("p", "muted", "当日无集中涨停题材")]));

  const ladder = (emo.ladder || []).filter((r) => !state.ladderStrictOnly || r.strict);
  if (!ladder.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "当日无符合条件的连板个股");
    td.colSpan = 6;
    tr.append(td);
    byId("ladder-rows").replaceChildren(tr);
    return;
  }
  const rows = ladder.map((r) => {
    const tr = el("tr");
    const tagTd = tr.insertCell();
    tagTd.className = "left";
    tagTd.append(el("span", `badge ${r.strict ? "tone-up" : "tone-warn"}`, r.tag));

    const stockTd = tr.insertCell();
    stockTd.className = "left";
    stockTd.append(el("strong", "", r.name), el("span", "cell-sub", r.ts_code));

    const stTd = tr.insertCell();
    stTd.textContent = r.open_num > 0 ? `${r.status}(开${r.open_num})` : r.status;

    tr.insertCell().textContent = r.turnover_rate !== null ? `${fmt1.format(r.turnover_rate)}%` : "—";
    tr.insertCell().textContent = r.limit_amount_yi !== null ? fmt2.format(r.limit_amount_yi) : "—";

    const descTd = tr.insertCell();
    descTd.className = "wrap-col";
    descTd.textContent = r.lu_desc;
    return tr;
  });
  byId("ladder-rows").replaceChildren(...rows);
}

// ── 3b. Dual-Regime Main-Theme Radar (东财全市场真主线双雷达) ────────────────

function mtrTagTone(tag) {
  if (tag === "跌日抗跌") return "tone-up";
  if (tag === "二波黄金区") return "tone-info";
  if (tag === "20D夏普强") return "tone-up";
  if (tag === "短线过热") return "tone-down";
  if (tag === "资金失血") return "tone-warn";
  return "tone-neutral";
}

function renderMainThemeRadar() {
  const sec = byId("sec-main-radar");
  const data = snapshot.main_theme_radar;
  if (!sec) return;
  if (!data || !Array.isArray(data.items) || !data.items.length) {
    sec.hidden = true;
    return;
  }
  sec.hidden = false;

  const reg = data.regime || {};
  const s = data.summary || {};
  const activeTab = state.mtrTab === "auto" ? (reg.recommended_tab || "bear_resilience") : state.mtrTab;
  if (state.mtrTab === "auto") {
    state.mtrTab = activeTab;
    const btns = [...document.querySelectorAll("[data-mtr-tab]")];
    const matchBtn = btns.find((b) => b.dataset.mtrTab === activeTab);
    if (matchBtn) setPressed(btns, matchBtn);
  }

  byId("mtr-summary").textContent =
    `全样本 ${s.total ?? data.items.length}（行业 ${s.industry_count ?? 0} / 概念 ${s.concept_count ?? 0} · ${s.history_days ?? 0}日）· 跌日抗跌 ${s.bear_resilience_count ?? 0} · 二波黄金区 ${s.wave2_golden_count ?? 0} · 20D夏普强 ${s.bull_sharpe_count ?? 0} · 过热预警 ${s.overheat_count ?? 0}`;

  const regBar = byId("mtr-regime-bar");
  const isBearChop = reg.mode === "BEAR_CHOP";
  const badge = el("span", `badge badge-lg ${isBearChop ? "tone-warn" : "tone-up"}`, isBearChop ? "熊/震荡抗跌模式" : "牛市动量模式");
  const sh = reg.sh || {};
  const cyb = reg.cyb || {};
  const idxInfo = el(
    "span",
    "mtr-regime-detail",
    `上证 MA20/60: ${sh.ma20 ?? "—"} / ${sh.ma60 ?? "—"} · 创指 MA20/60: ${cyb.ma20 ?? "—"} / ${cyb.ma60 ?? "—"} · 近20日大盘跌日 ${reg.down_days_20 ?? 0} 天 · ${reg.label || ""}`,
  );
  regBar.replaceChildren(badge, idxInfo);

  const source = data.items;
  const query = state.mtrQuery.trim().toLowerCase();
  const filtered = source.filter((r) => {
    if (state.mtrKind !== "all" && r.kind !== state.mtrKind) return false;
    if (state.mtrHighElOnly && !r.high_elasticity) return false;
    if (state.mtrNoBleed && r.is_bleeding) return false;
    if (activeTab === "bear_resilience" && !r.is_bear_resilience) return false;
    if (activeTab === "wave2_golden" && !r.is_wave2_golden) return false;
    if (activeTab === "bull_sharpe" && !r.is_bull_sharpe) return false;
    if (activeTab === "overheat_warn" && !r.is_overheat) return false;
    if (query) {
      const coreText = (r.core_stocks || []).map((c) => `${c.name} ${c.ts_code}`).join(" ");
      const hay = `${r.name} ${r.ts_code || ""} ${r.leading || ""} ${(r.radar_tags || []).join(" ")} ${coreText}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    if (activeTab === "bear_resilience") {
      return numOrNegInf(b.down_ex20) - numOrNegInf(a.down_ex20) || numOrNegInf(b.sharpe20) - numOrNegInf(a.sharpe20);
    }
    if (activeTab === "wave2_golden") {
      const sa = Math.max(numOrNegInf(a.ret60), numOrNegInf(a.ret40));
      const sb = Math.max(numOrNegInf(b.ret60), numOrNegInf(b.ret40));
      return sb - sa || numOrNegInf(b.share_5_60) - numOrNegInf(a.share_5_60);
    }
    if (activeTab === "bull_sharpe") {
      return numOrNegInf(b.sharpe20) - numOrNegInf(a.sharpe20) || numOrNegInf(b.ret20) - numOrNegInf(a.ret20);
    }
    if (activeTab === "overheat_warn") {
      return numOrNegInf(b.dist_ma20) - numOrNegInf(a.dist_ma20) || numOrNegInf(b.ret20) - numOrNegInf(a.ret20);
    }
    return isBearChop
      ? numOrNegInf(b.down_ex20) - numOrNegInf(a.down_ex20)
      : numOrNegInf(b.sharpe20) - numOrNegInf(a.sharpe20);
  });

  const defaultLimit = 25;
  const visible = query || state.mtrShowAll ? sorted : sorted.slice(0, defaultLimit);

  renderTableFooter(
    "mtr-footer",
    visible.length,
    sorted.length,
    source.length,
    "个东财板块",
    state.mtrShowAll,
    Boolean(query),
    () => {
      state.mtrShowAll = !state.mtrShowAll;
      renderMainThemeRadar();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", `当前视角下在 ${source.length} 个东财板块中无匹配项`);
    td.colSpan = 11;
    tr.append(td);
    byId("mtr-rows").replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");

    // 1) Board name + kind + radar tags
    const nameTd = tr.insertCell();
    nameTd.className = "left";
    const headLine = el("div", "mtr-name-row");
    headLine.append(el("span", `badge ${r.kind === "行业" ? "tone-info" : "tone-neutral"}`, r.kind));
    headLine.append(el("strong", "", r.name));
    nameTd.append(headLine);
    if (r.radar_tags && r.radar_tags.length) {
      const tRow = el("div", "tag-row");
      r.radar_tags.forEach((tg) => tRow.append(el("span", `badge ${mtrTagTone(tg)}`, tg)));
      nameTd.append(tRow);
    }

    // 2) Elasticity tag + median ATR + QMT count
    const elTd = tr.insertCell();
    elTd.className = "left";
    const elTone = r.high_elasticity ? "tone-up" : (r.member_count > 0 ? "tone-neutral" : "tone-warn");
    elTd.append(el("span", `badge ${elTone}`, r.elasticity_tag || "—"));
    const atrTxt = r.median_atr_pct !== null && r.median_atr_pct !== undefined ? `中位${fmt1.format(r.median_atr_pct)}%` : "—";
    elTd.append(el("span", "cell-sub", `${atrTxt} · 达标${r.qmt_eligible_count ?? 0}只`));

    // 3) Down-day excess + rank
    const dnTd = tr.insertCell();
    dnTd.className = changeClass(r.down_ex20 || 0);
    dnTd.append(el("strong", "", signedPct(r.down_ex20, 2)));
    if (r.down_ex20_rank) dnTd.append(el("span", "cell-sub", `#${r.down_ex20_rank}`));

    // 4) 20D Sharpe + rank
    const shTd = tr.insertCell();
    shTd.className = changeClass(r.sharpe20 || 0);
    shTd.append(el("strong", "", r.sharpe20 !== null && r.sharpe20 !== undefined ? fmt2.format(r.sharpe20) : "—"));
    if (r.sharpe20_rank) shTd.append(el("span", "cell-sub", `#${r.sharpe20_rank}`));

    // 5) Capital share 5/60
    const flTd = tr.insertCell();
    const s560 = r.share_5_60;
    if (s560 !== null && s560 !== undefined) {
      flTd.className = s560 >= 1.2 ? "up" : (s560 < 0.9 ? "down" : "");
      flTd.textContent = `${fmt2.format(s560)}x`;
    } else {
      flTd.textContent = "—";
    }

    // 6) Dist MA20
    const dmTd = tr.insertCell();
    dmTd.className = r.dist_ma20 > 6 ? "down" : (r.dist_ma20 >= 0 ? "up" : "");
    dmTd.append(el("span", "", signedPct(r.dist_ma20, 1)));
    dmTd.append(el("span", "cell-sub", r.ma20_gt_ma60 ? "M20>60" : "M20≤60"));

    // 7-9) Today / 20D / 60D
    for (const val of [r.pct_today, r.ret20, r.ret60]) {
      const td = tr.insertCell();
      td.className = changeClass(val || 0);
      td.textContent = signedPct(val, 1);
    }

    // 10) 5D Net Inflow
    const mfTd = tr.insertCell();
    mfTd.className = changeClass(r.inflow5_yi || 0);
    mfTd.textContent = signedNum(r.inflow5_yi, 1);

    // 11) Core QMT-grade stocks
    const coreTd = tr.insertCell();
    coreTd.className = "left mtr-core-cell";
    const cores = r.core_stocks || [];
    if (cores.length) {
      cores.slice(0, 4).forEach((cs) => {
        const chip = el(
          "span",
          `chip ${cs.qmt_ok ? "tone-info" : "tone-neutral"}`,
          `${cs.name} 20日${signedPct(cs.ret20, 1)}·ATR${fmt1.format(cs.atr13_pct)}%`,
        );
        chip.title = `${cs.ts_code} ${cs.name} | 当日 ${signedPct(cs.pct_chg, 1)} | 20日 ${signedPct(cs.ret20, 1)} | ATR13% ${fmt2.format(cs.atr13_pct)}% | 20日均额 ${fmt1.format(cs.amt20_yi)}亿`;
        coreTd.append(chip);
      });
    } else if (r.leading) {
      coreTd.append(r.leading, " ", el("span", changeClass(r.leading_pct || 0), signedPct(r.leading_pct, 1)));
    } else {
      coreTd.textContent = "—";
    }
    return tr;
  });
  byId("mtr-rows").replaceChildren(...rows);
}

// ── 4. DC Boards (行业 / 概念 — Full-Sample Client-Side Search & Sort) ────────

function renderBoards() {
  const bucket = snapshot.sectors?.[state.boardCategory];
  if (!bucket) return;
  const s = bucket.summary || {};
  const source = bucket.items || bucket[state.boardSort] || [];
  byId("board-summary").textContent =
    `全样本 ${s.total ?? source.length} · ★ 趋势确认 ${s.star_count ?? 0} · △ 观察 ${s.watch_count ?? 0} · 主力净流入 ${s.inflow_pos_count ?? 0}`;

  const query = state.boardQuery.trim().toLowerCase();
  const filtered = source.filter((r) => {
    if (state.boardStarOnly && r.mark !== "★") return false;
    if (query) {
      const hay = `${r.name} ${r.ts_code || ""} ${r.leading || ""}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    if (state.boardSort === "by20") return numOrNegInf(b.return20) - numOrNegInf(a.return20) || a.name.localeCompare(b.name, "zh-CN");
    if (state.boardSort === "by5") return numOrNegInf(b.return5) - numOrNegInf(a.return5) || a.name.localeCompare(b.name, "zh-CN");
    if (state.boardSort === "byInflow") return numOrNegInf(b.inflow_yi) - numOrNegInf(a.inflow_yi) || numOrNegInf(b.pct_today) - numOrNegInf(a.pct_today);
    if (state.boardSort === "byInflow5") return numOrNegInf(b.inflow5_yi) - numOrNegInf(a.inflow5_yi) || numOrNegInf(b.return5) - numOrNegInf(a.return5);
    return (
      numOrNegInf(b.trend_score) - numOrNegInf(a.trend_score)
      || numOrNegInf(b.accel) - numOrNegInf(a.accel)
      || numOrNegInf(b.inflow_yi) - numOrNegInf(a.inflow_yi)
      || numOrNegInf(b.return20) - numOrNegInf(a.return20)
    );
  });

  const defaultLimit = 30;
  const visible = query || state.boardShowAll ? sorted : sorted.slice(0, defaultLimit);

  renderTableFooter(
    "board-footer",
    visible.length,
    sorted.length,
    source.length,
    `个${state.boardCategory}板块`,
    state.boardShowAll,
    Boolean(query),
    () => {
      state.boardShowAll = !state.boardShowAll;
      renderBoards();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", `在全部 ${source.length} 个${state.boardCategory}板块中无匹配项`);
    td.colSpan = 12;
    tr.append(td);
    byId("board-rows").replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");
    const nameTd = tr.insertCell();
    if (r.mark === "★") nameTd.append(el("span", "mark-star", "★"));
    else if (r.mark === "△") nameTd.append(el("span", "mark-watch", "△"));
    nameTd.append(el("strong", "", r.name));

    const scTd = tr.insertCell();
    scTd.append(el("strong", "", fmt2.format(r.trend_score)));
    scTd.append(el("span", "cell-sub", `${r.best_window}d窗`));

    const sigTd = tr.insertCell();
    const sigRow = el("span", "sig-row");
    [
      ["占", r.ratio_up],
      ["OBV", r.obv_up],
      ["量", r.amount_up],
      ["资", r.mf_confirm],
    ].forEach(([lbl, on]) => sigRow.append(el("span", `sig-dot${on ? " on" : ""}`, lbl)));
    sigTd.append(sigRow);

    for (const val of [r.pct_today, r.return5, r.return20]) {
      const td = tr.insertCell();
      td.className = changeClass(val);
      td.textContent = signedPct(val);
    }
    tr.insertCell().textContent = `${r.up_days}/20`;
    tr.insertCell().textContent = r.up_ratio_pct !== null && r.up_ratio_pct !== undefined ? `${fmt1.format(r.up_ratio_pct)}%` : "—";
    tr.insertCell().textContent = r.amount_ratio_pct !== null && r.amount_ratio_pct !== undefined ? `${fmt2.format(r.amount_ratio_pct)}%` : "—";

    const mfTd = tr.insertCell();
    mfTd.className = changeClass(r.inflow_yi || 0);
    mfTd.textContent = signedNum(r.inflow_yi, 2);

    const mf5Td = tr.insertCell();
    mf5Td.className = changeClass(r.inflow5_yi || 0);
    mf5Td.textContent = signedNum(r.inflow5_yi, 2);

    const leadTd = tr.insertCell();
    if (r.leading) {
      leadTd.append(r.leading, " ", el("span", changeClass(r.leading_pct || 0), signedPct(r.leading_pct, 1)));
    } else {
      leadTd.textContent = "—";
    }
    return tr;
  });
  byId("board-rows").replaceChildren(...rows);
}

// ── 5. DC Themes (题材预判 — Full-Sample Search & Expand) ─────────────────────

function populateThemeAxes() {
  const select = byId("theme-axis-filter");
  const items = snapshot.sectors?.["题材"]?.items || [];
  const axes = [...new Set(items.map((r) => r.axis).filter(Boolean))];
  const current = state.themeAxis;
  const opts = [new Option("全部共振轴", "all"), ...axes.map((a) => new Option(a, a))];
  select.replaceChildren(...opts);
  select.value = axes.includes(current) ? current : "all";
  state.themeAxis = select.value;
}

function renderThemes() {
  const bucket = snapshot.sectors?.["题材"];
  if (!bucket) return;
  const source = bucket.items || [];
  const s = bucket.summary || {};
  byId("theme-summary").textContent =
    `全样本 ${s.total ?? source.length} · 延续池 ${s.continue_count ?? 0} · 强势池 ${s.strong_count ?? 0} · 观察池 ${s.watch_count ?? 0}`;

  const query = state.themeQuery.trim().toLowerCase();
  const filtered = source.filter((r) => {
    if (state.themeTier !== "all" && r.watch_level !== state.themeTier) return false;
    if (state.themeAxis !== "all" && r.axis !== state.themeAxis) return false;
    if (query) {
      const hay = `${r.name} ${r.lead_stock || ""} ${r.axis || ""}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    if (state.themeSort === "accel") return b.accel - a.accel || b.trend_score - a.trend_score;
    if (state.themeSort === "inflow") return b.inflow_yi - a.inflow_yi || b.pct_today - a.pct_today;
    if (state.themeSort === "return20") return b.return20 - a.return20;
    if (state.themeSort === "return5") return b.return5 - a.return5;
    return a.pred_order - b.pred_order || b.trend_score - a.trend_score || b.accel - a.accel;
  });

  const defaultLimit = 35;
  const visible = query || state.themeShowAll ? sorted : sorted.slice(0, defaultLimit);

  renderTableFooter(
    "theme-footer",
    visible.length,
    sorted.length,
    source.length,
    "个题材",
    state.themeShowAll,
    Boolean(query),
    () => {
      state.themeShowAll = !state.themeShowAll;
      renderThemes();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", `在全部 ${source.length} 个题材中无匹配项`);
    td.colSpan = 13;
    tr.append(td);
    byId("theme-rows").replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");
    const nameTd = tr.insertCell();
    if (r.mark === "★") nameTd.append(el("span", "mark-star", "★"));
    else if (r.mark === "△") nameTd.append(el("span", "mark-watch", "△"));
    nameTd.append(el("strong", "", r.name), el("span", "cell-sub", `${r.axis} · ${r.stage}期`));

    const predTd = tr.insertCell();
    predTd.className = "left";
    predTd.append(el("span", `badge ${predictionTone(r.prediction)}`, r.prediction));
    if (r.watch_level) predTd.append(el("span", "cell-sub", r.watch_level));

    const riskTd = tr.insertCell();
    riskTd.className = "left";
    if (r.risk && r.risk !== "—") {
      riskTd.append(el("span", "badge tone-warn", r.risk));
    } else {
      riskTd.append(el("span", "muted", "—"));
    }

    const scTd = tr.insertCell();
    scTd.append(el("strong", "", fmt2.format(r.trend_score)), el("span", "cell-sub", `${fmt1.format(r.score10)}/${fmt1.format(r.score20)}`));

    const accTd = tr.insertCell();
    accTd.className = changeClass(r.accel);
    accTd.textContent = signedNum(r.accel, 2);

    for (const val of [r.pct_today, r.return5, r.return20]) {
      const td = tr.insertCell();
      td.className = changeClass(val);
      td.textContent = signedPct(val);
    }

    tr.insertCell().textContent = `${r.limit_up}`;

    const mfTd = tr.insertCell();
    mfTd.className = changeClass(r.inflow_yi);
    mfTd.textContent = signedNum(r.inflow_yi, 2);

    const mf5Td = tr.insertCell();
    mf5Td.className = changeClass(r.inflow5_yi);
    mf5Td.textContent = signedNum(r.inflow5_yi, 2);

    tr.insertCell().textContent = `#${r.rank}${r.rank_up ? "↑" : ""}`;

    const leadTd = tr.insertCell();
    if (r.lead_stock) {
      leadTd.append(r.lead_stock, " ", el("span", changeClass(r.lead_stock_pct || 0), signedPct(r.lead_stock_pct, 1)));
    } else {
      leadTd.textContent = "—";
    }
    return tr;
  });
  byId("theme-rows").replaceChildren(...rows);
}

// ── 6. Next-Day Stock Candidates (next_day_buy_candidates) ────────────────────

function renderCandidates() {
  const sec = byId("sec-candidates");
  const cand = snapshot.candidates;
  if (!cand) {
    sec.hidden = true;
    return;
  }
  sec.hidden = false;

  const s = cand.summary || {};
  const tc = s.tier_counts || {};
  const source = cand.items || [];
  byId("cand-summary").textContent =
    `全池评分 ${s.total ?? source.length} 只（可检索 ${source.length} 只）· A 档 ${tc["A-重点观察"] ?? 0} · B 档 ${tc["B-候选"] ?? 0} · 龙虎命中 ${s.lhb_hits ?? 0}`;

  // Market-gate banner
  const ctrl = snapshot.control;
  const gateBox = byId("cand-gate-notice");
  if (ctrl && !ctrl.entry_allowed) {
    gateBox.hidden = false;
    gateBox.className = "gate-notice";
    gateBox.textContent = `总控闸门生效：当前为「${ctrl.regime_label} · 禁止开新仓」，以下保留个股客观评分与档位，执行动作已统一覆写为仅观察/禁开新仓。A/B 仍只是观察优先级。`;
  } else if (ctrl && ctrl.regime === "NEUTRAL") {
    gateBox.hidden = false;
    gateBox.className = "gate-notice soft";
    gateBox.textContent = `总控控仓提示：当前为「${ctrl.regime_label}」，A 档降级为小仓试错，B 档建议等待次日确认。带“涨停后接力”的标的还要核对可成交性。`;
  } else {
    gateBox.hidden = false;
    gateBox.className = "gate-notice soft";
    gateBox.textContent = "A/B 档只表示观察优先级。带“涨停后接力”的标的还需等次日可成交、板块承接与资金持续性确认。";
  }

  const kpis = [
    ["A-重点观察", `${tc["A-重点观察"] ?? 0} 只`],
    ["B-候选", `${tc["B-候选"] ?? 0} 只`],
    ["C-跟踪", `${tc["C-跟踪"] ?? 0} 只`],
    ["3日龙虎榜命中", `${s.lhb_hits ?? 0} 只`],
    ["高盛席位命中", `${s.goldman_hits ?? 0} 只`],
  ];
  byId("cand-kpis").replaceChildren(...kpis.map(([label, val]) => {
    const box = el("div", "kpi-mini");
    box.append(el("span", "", label), el("strong", "", val));
    return box;
  }));

  const query = state.candQuery.trim().toLowerCase();
  const filtered = source.filter((r) => {
    if (state.candTier !== "all" && r.tier !== state.candTier) return false;
    if (state.candLhbOnly && !r.seat_structure) return false;
    if (state.candGoldmanOnly && !r.goldman_hit) return false;
    if (query) {
      const hay = `${r.name} ${r.ts_code} ${r.industry || ""} ${(r.themes || []).join(" ")} ${leaderNote(r.ts_code)} ${r.sources || ""} ${(r.hm_names || []).join(" ")}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    if (state.candSort === "inflow_turn") return numOrNegInf(b.inflow_turn_pct) - numOrNegInf(a.inflow_turn_pct) || b.score - a.score;
    if (state.candSort === "d5_mv") return numOrNegInf(b.d5_mv_pct) - numOrNegInf(a.d5_mv_pct) || b.score - a.score;
    if (state.candSort === "pct") return numOrNegInf(b.pct_today) - numOrNegInf(a.pct_today) || b.score - a.score;
    return b.score - a.score || numOrNegInf(b.inflow_turn_pct) - numOrNegInf(a.inflow_turn_pct);
  });

  const defaultLimit = 30;
  const visible = query || state.candShowAll ? sorted : sorted.slice(0, defaultLimit);

  renderTableFooter(
    "cand-footer",
    visible.length,
    sorted.length,
    source.length,
    "只候选股",
    state.candShowAll,
    Boolean(query),
    () => {
      state.candShowAll = !state.candShowAll;
      renderCandidates();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "无符合筛选条件的隔日候选股");
    td.colSpan = 10;
    tr.append(td);
    byId("cand-rows").replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");

    // 1. 股票 / 行业
    const nameTd = tr.insertCell();
    nameTd.append(el("strong", "", r.name));
    if (r.goldman_hit) {
      nameTd.append(" ", el("span", "badge tone-info", "高盛"));
    }
    const mvTxt = r.circ_mv_yi !== null && r.circ_mv_yi !== undefined ? ` · 流值${fmt1.format(r.circ_mv_yi)}亿` : "";
    nameTd.append(el("span", "cell-sub", `${r.ts_code}${r.industry ? ` · ${r.industry}` : ""}${mvTxt}`));

    // 2. 档位 / 综合分
    const tierTd = tr.insertCell();
    tierTd.className = "left";
    tierTd.append(el("span", `badge ${candTierTone(r.tier)}`, r.tier), el("span", "cell-sub", `综合分 ${fmt2.format(r.score)}`));

    // 3. 统一执行动作
    const actTd = tr.insertCell();
    actTd.className = "left";
    const execText = r.exec_action || r.native_action || "—";
    if (r.gate_override) {
      actTd.append(el("span", "badge tone-warn", execText));
      if (r.native_action) actTd.append(el("span", "cell-sub", `原评分建议：${r.native_action}`));
    } else {
      actTd.append(el("span", "", execText));
    }

    // 4. 来源 / 题材
    const srcTd = tr.insertCell();
    srcTd.className = "left";
    srcTd.append(r.sources || "—");
    if (r.themes && r.themes.length) {
      srcTd.append(el("span", "cell-sub wrap", r.themes.join("、")));
    }
    appendLeaderNote(srcTd, r.ts_code);

    // 5. 当日 / 5日
    const pctTd = tr.insertCell();
    pctTd.append(el("strong", changeClass(r.pct_today), signedPct(r.pct_today)));
    const r5Txt = `5日 ${signedPct(r.return5, 1)}${r.outperform_kcb ? " · 赢科创" : ""}`;
    pctTd.append(el("span", "cell-sub", r5Txt));

    // 6. 成交 / 量比
    const amtTd = tr.insertCell();
    amtTd.textContent = r.amount_yi !== null && r.amount_yi !== undefined ? `${fmt2.format(r.amount_yi)}亿` : "—";
    const vr = r.vol_ratio5 !== null && r.vol_ratio5 !== undefined ? `量比 ${fmt2.format(r.vol_ratio5)}x` : "量比 —";
    const tf = r.turnover_f !== null && r.turnover_f !== undefined ? ` · 换手 ${fmt1.format(r.turnover_f)}%` : "";
    amtTd.append(el("span", "cell-sub", `${vr}${tf}`));

    // 7. 当日净流
    const mfTd = tr.insertCell();
    mfTd.append(el("span", changeClass(r.inflow_yi || 0), signedNum(r.inflow_yi, 2, "亿")));
    mfTd.append(el("span", "cell-sub", `占成交 ${signedPct(r.inflow_turn_pct, 1)}`));

    // 8. 5日净流
    const mf5Td = tr.insertCell();
    mf5Td.append(el("span", changeClass(r.d5_inflow_yi || 0), signedNum(r.d5_inflow_yi, 2, "亿")));
    mf5Td.append(el("span", "cell-sub", `占流值 ${signedPct(r.d5_mv_pct, 2)}`));

    // 9. 龙虎席位 / 游资
    const lhbTd = tr.insertCell();
    lhbTd.className = "left";
    if (r.seat_structure) {
      const netStr = r.lhb_net_yi !== null && r.lhb_net_yi !== undefined ? ` (${signedNum(r.lhb_net_yi, 2, "亿")})` : "";
      lhbTd.append(el("span", changeClass(r.lhb_net_yi || 0), `${r.seat_structure}${netStr}`));
      if (r.hm_names && r.hm_names.length) {
        lhbTd.append(el("span", "cell-sub wrap", r.hm_names.join("、")));
      }
    } else if (r.hm_names && r.hm_names.length) {
      lhbTd.append(r.hm_names.join("、"));
    } else {
      lhbTd.append(el("span", "muted", "—"));
    }

    // 10. 风险标签
    const riskTd = tr.insertCell();
    riskTd.className = "wrap-col";
    if (r.risk_flags && r.risk_flags !== "—") {
      riskTd.append(el("span", "badge tone-warn", r.risk_flags));
    } else {
      riskTd.append(el("span", "muted", "—"));
    }
    return tr;
  });
  byId("cand-rows").replaceChildren(...rows);
}

// ── 7. Core ETF Thermometer ───────────────────────────────────────────────────

function renderEtf() {
  const etf = snapshot.etf;
  if (!etf) return;

  const es = etf.summary || {};
  const shareDateTxt = es.share_date ? ` · 份额日 ${es.share_date}` : "";
  byId("etf-summary").textContent =
    `${es.total ?? 0} 只核心 ETF · 当日同步 ${es.fresh_count ?? es.total ?? 0}/${es.total ?? 0}${shareDateTxt}`;

  // Market-gate banner for ETFs
  const ctrl = snapshot.control;
  const gateBox = byId("etf-gate-notice");
  if (ctrl && !ctrl.entry_allowed) {
    gateBox.hidden = false;
    gateBox.className = "gate-notice";
    gateBox.textContent = `总控闸门生效：当前为「${ctrl.regime_label} · 禁止开新仓」，ETF 保留独立技术状态，但“今日动作”已统一服从总控要求。缩量回踩仍只是观察线索。`;
  } else if (ctrl && ctrl.regime === "NEUTRAL") {
    gateBox.hidden = false;
    gateBox.className = "gate-notice soft";
    gateBox.textContent = `总控控仓提示：当前为「${ctrl.regime_label}」，强趋势回踩类 ETF 已降级为控仓轻试。缩量回踩本身不保证反弹。`;
  } else {
    gateBox.hidden = false;
    gateBox.className = "gate-notice soft";
    gateBox.textContent = "ETF 趋势和缩量回踩属于观察线索，仍需份额、重仓股与风格闸门确认，不代表必然反弹。";
  }

  // Style comparison cards
  const styles = es.styles || {};
  const styleNodes = ["科技", "非科技"].filter((k) => styles[k]).map((k) => {
    const s = styles[k];
    const box = el("div", "style-box");
    box.append(el("strong", "", `${k}方向 ETF (${s.count}只)`));
    const metrics = el("div", "style-metrics");
    const addMetric = (label, value, cls = "") => {
      const span = el("span");
      span.append(`${label} `, el("b", cls, value));
      metrics.append(span);
    };
    addMetric("均涨跌", signedPct(s.avg_pct), changeClass(s.avg_pct));
    addMetric("5日均涨", signedPct(s.avg_ret5), changeClass(s.avg_ret5));
    addMetric("站MA20", `${s.above_ma20}/${s.count}`);
    addMetric("强势/防守", `${s.supportive}/${s.defensive}`);
    box.append(metrics);
    return box;
  });
  byId("etf-style-compare").replaceChildren(...styleNodes);

  // Status filter pills
  const counts = es.counts || {};
  const statusOrder = ["all", "主升延续", "强趋势缩量回踩", "分歧低吸观察", "高潮减仓", "放量破位退潮", "轮动观察", "特殊ETF观察", "停牌/数据滞后"];
  const pills = statusOrder.filter((st) => st === "all" || counts[st]).map((st) => {
    const label = st === "all" ? `全部 (${es.total})` : `${st} (${counts[st]})`;
    const btn = el("button", "status-filter", label);
    btn.type = "button";
    btn.setAttribute("aria-pressed", String(state.etfStatus === st));
    btn.addEventListener("click", () => {
      state.etfStatus = st;
      renderEtf();
    });
    return btn;
  });
  byId("etf-status-pills").replaceChildren(...pills);

  const query = state.etfQuery.trim().toLowerCase();
  let list = (etf.items || []).filter((r) => {
    if (state.etfStyle !== "all" && r.style !== state.etfStyle) return false;
    if (state.etfStatus !== "all" && r.status !== state.etfStatus) return false;
    if (query) {
      const hay = `${r.name} ${r.direction} ${r.ts_code} ${(r.core_top3 || []).map((c) => c.name).join(" ")}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  if (state.etfSort !== "default") {
    list = [...list].sort((a, b) => {
      if (state.etfSort === "pct") return numOrNegInf(b.pct_chg) - numOrNegInf(a.pct_chg);
      if (state.etfSort === "ret5") return numOrNegInf(b.ret5) - numOrNegInf(a.ret5);
      if (state.etfSort === "share5") return numOrNegInf(b.share_5d_pct) - numOrNegInf(a.share_5d_pct);
      return numOrNegInf(b.excess5) - numOrNegInf(a.excess5);
    });
  }

  if (!list.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "无匹配 ETF");
    td.colSpan = 9;
    tr.append(td);
    byId("etf-rows").replaceChildren(tr);
    return;
  }

  const rows = list.map((r) => {
    const tr = el("tr");

    // 1. ETF / 方向
    const nameTd = tr.insertCell();
    nameTd.append(el("strong", "", r.name), el("span", "cell-sub", `${r.ts_code} · ${r.direction} · ${r.role}`));

    // 2. 技术状态
    const stTd = tr.insertCell();
    stTd.className = "left";
    stTd.append(el("span", `badge ${etfStatusTone(r.status)}`, r.status));

    // 3. 今日动作（总控统一）
    const actTd = tr.insertCell();
    actTd.className = "left";
    if (r.gate_override) {
      actTd.append(el("span", "badge tone-warn", r.action));
      const nativeTxt = r.native_action ? `原技术动作：${r.native_action}` : r.position;
      actTd.append(el("span", "cell-sub", nativeTxt));
    } else {
      actTd.append(r.action, el("span", "cell-sub", r.position));
    }

    // 4. 当日 / 3日
    const pctTd = tr.insertCell();
    pctTd.append(el("strong", changeClass(r.pct_chg || 0), signedPct(r.pct_chg)));
    pctTd.append(el("span", "cell-sub", `3日 ${signedPct(r.ret3, 1)}`));

    // 5. 5日 / 超额
    const r5Td = tr.insertCell();
    r5Td.append(el("span", changeClass(r.ret5 || 0), signedPct(r.ret5)));
    const streakTxt = r.outperform_streak > 0 ? ` · 连赢${r.outperform_streak}天` : "";
    r5Td.append(el("span", "cell-sub", `超额 ${signedPct(r.excess5, 1)}${streakTxt}`));

    // 6. 均线 / 量比
    const maTd = tr.insertCell();
    const maLine = el("span", `badge ${r.ma_pattern === "多头" ? "tone-up" : r.ma_pattern === "空头" ? "tone-down" : "tone-neutral"}`, r.ma_pattern);
    maTd.append(maLine);
    const vrTxt = r.amount_ratio5 !== null && r.amount_ratio5 !== undefined ? `量比 ${fmt2.format(r.amount_ratio5)}x` : "量比 —";
    maTd.append(el("span", "cell-sub", `${r.above_ma20 ? "站" : "破"}MA20 · ${vrTxt}`));

    // 7. RSI6 / MACD
    const indTd = tr.insertCell();
    const macdCls = r.macd_state === "金叉" || r.macd_state === "多头" ? "up" : (r.macd_state === "死叉" || r.macd_state === "空头" ? "down" : "");
    indTd.append(
      `RSI ${r.rsi6 !== null && r.rsi6 !== undefined ? fmt1.format(r.rsi6) : "—"} `,
      el("strong", macdCls, r.macd_state || "—"),
    );
    indTd.append(el("span", "cell-sub", `${r.rsi_state && r.rsi_state !== "—" ? r.rsi_state : "中性"} · 距MA5 ${signedPct(r.dist_ma5_pct, 1)}`));

    // 8. 份额5日 / 信号
    const shTd = tr.insertCell();
    shTd.append(el("span", changeClass(r.share_5d_pct), signedPct(r.share_5d_pct, 2)));
    if (r.share_signal && r.share_signal !== "—") {
      shTd.append(" ", el("span", `badge ${shareSignalTone(r.share_signal)}`, r.share_signal));
    }
    shTd.append(el("span", "cell-sub", `1日份额 ${signedPct(r.share_1d_pct, 2)}`));
    shTd.append(el("span", "cell-sub", `份额日 ${r.share_date || "暂无"}`));
    shTd.title = `1日基期 ${r.share_prev1_date || "缺数"} · 5日基期 ${r.share_prev5_date || "缺数"}`;

    // 9. 重仓确认（Top10）
    const compTd = tr.insertCell();
    compTd.className = "left";
    if (r.comp_up_ratio !== null && r.comp_up_ratio !== undefined) {
      const flowTxt = r.comp_inflow_yi !== null && r.comp_inflow_yi !== undefined ? ` · 主力 ${signedNum(r.comp_inflow_yi, 1, "亿")}` : "";
      compTd.append(el("span", "", `涨比 ${fmt1.format(r.comp_up_ratio)}%${flowTxt}`));
      if (r.comp_fund_state && r.comp_fund_state !== "—") {
        compTd.append(" ", el("span", `badge ${compFundTone(r.comp_fund_state)}`, r.comp_fund_state));
      }
      if (r.core_top3 && r.core_top3.length) {
        const top3Text = r.core_top3.map((c) => `${c.name}${signedPct(c.pct_chg, 1)}`).join("、");
        compTd.append(el("span", "cell-sub wrap", `${r.core_stronger ? "★核心更强 · " : ""}${top3Text}`));
      }
    } else {
      compTd.append(el("span", "muted", "跨境/商品或暂无重仓"));
    }

    return tr;
  });
  byId("etf-rows").replaceChildren(...rows);
}

// ── 8. NHNL (250d) & Margin Balance Risk ─────────────────────────────────────

function marginRiskTone(level) {
  if (level === "高风险") return "tone-up";
  if (level === "中高风险") return "tone-warn";
  if (level === "中风险") return "tone-info";
  if (level === "低风险" || level === "暂无明显风险") return "tone-down";
  return "tone-neutral";
}

function nhnlStateTone(lbl) {
  if (lbl === "强势扩张" || lbl === "温和偏多") return "tone-up";
  if (lbl === "冰点杀跌" || lbl === "弱势收缩") return "tone-down";
  return "tone-neutral";
}

function renderBmChart() {
  const nhSeries = snapshot.nhnl?.series || [];
  const mgSeries = snapshot.margin?.series || [];
  const m = state.bmMetric;
  const isMargin = m === "rzye" || m === "rz_net";
  const rows = isMargin ? mgSeries : nhSeries;
  const container = byId("bm-chart-points");
  if (!rows.length || !container) return;

  const diverging = m === "nhnl250" || m === "nhnl250_hl" || m === "nhnl65" || m === "nhnl20" || m === "rz_net";
  container.classList.toggle("diverging", diverging);
  fillDate("bm-first-date", rows[0].date);
  fillDate("bm-last-date", rows.at(-1).date);

  const fmtReadout = (r) => {
    if (isMargin) {
      return `${r.date} · 融资余额 ${fmtInt.format(r.rzye_yi)}亿 (250日分位 ${r.rzye_250d_pct ?? "—"}%) · 当日净流 ${signedNum(r.rz_net_yi, 1, "亿")} · 5日净流 ${signedNum(r.rz_net_5d_yi, 1, "亿")}`;
    }
    return `${r.date} · 250日新高 ${r.nh_250} / 新低 ${r.nl_250} (NHNL ${signedNum(r.nhnl_250, 0)}) · 65日 ${signedNum(r.nhnl_65, 0)} · 20日 ${signedNum(r.nhnl_20, 0)}`;
  };

  let maxVal = 100;
  let minVal = 0;
  if (m === "rzye") {
    const vals = rows.map((r) => r.rzye_yi || 0);
    minVal = Math.floor(Math.min(...vals) * 0.96 / 500) * 500;
    maxVal = Math.ceil(Math.max(...vals) * 1.01 / 500) * 500;
    if (maxVal <= minVal) maxVal = minVal + 1000;
    byId("bm-scale-max").textContent = `${fmtInt.format(maxVal)}亿`;
    byId("bm-scale-mid").textContent = `${fmtInt.format((maxVal + minVal) / 2)}亿`;
    byId("bm-scale-min").textContent = `${fmtInt.format(minVal)}亿`;
  } else if (m === "rz_net") {
    const absM = Math.max(50, ...rows.map((r) => Math.abs(r.rz_net_yi || 0)));
    maxVal = Math.ceil(absM / 50) * 50;
    byId("bm-scale-max").textContent = `+${maxVal}亿`;
    byId("bm-scale-mid").textContent = "0";
    byId("bm-scale-min").textContent = `-${maxVal}亿`;
  } else if (m === "nhnl250_hl") {
    maxVal = Math.max(20, Math.ceil(Math.max(...rows.map((r) => Math.max(r.nh_250 || 0, r.nl_250 || 0))) / 20) * 20);
    byId("bm-scale-max").textContent = `新高 ${maxVal}`;
    byId("bm-scale-mid").textContent = "0";
    byId("bm-scale-min").textContent = `新低 ${maxVal}`;
  } else {
    const field = m === "nhnl65" ? "nhnl_65" : (m === "nhnl20" ? "nhnl_20" : "nhnl_250");
    const absM = Math.max(20, ...rows.map((r) => Math.abs(r[field] || 0)));
    maxVal = Math.ceil(absM / 20) * 20;
    byId("bm-scale-max").textContent = `+${maxVal}`;
    byId("bm-scale-mid").textContent = "0";
    byId("bm-scale-min").textContent = `-${maxVal}`;
  }

  const pts = rows.map((row) => {
    const label = fmtReadout(row);
    const point = el("button", "chart-point");
    point.type = "button";
    point.setAttribute("aria-label", label);
    if (m === "rzye") {
      const bar = el("span", "bar-single");
      const h = ((row.rzye_yi - minVal) / (maxVal - minVal)) * 100;
      bar.style.setProperty("--h", `${Math.max(4, Math.min(100, h))}%`);
      point.append(bar);
    } else if (m === "nhnl250_hl") {
      if (row.nh_250 > 0) {
        const upBar = el("span", "bar-pos");
        upBar.style.setProperty("--h", `${Math.min(50, Math.max(1, (row.nh_250 / maxVal) * 50))}%`);
        point.append(upBar);
      }
      if (row.nl_250 > 0) {
        const dnBar = el("span", "bar-neg");
        dnBar.style.setProperty("--h", `${Math.min(50, Math.max(1, (row.nl_250 / maxVal) * 50))}%`);
        point.append(dnBar);
      }
    } else {
      const val = m === "rz_net" ? (row.rz_net_yi || 0) : (m === "nhnl65" ? row.nhnl_65 : (m === "nhnl20" ? row.nhnl_20 : row.nhnl_250));
      if (val >= 0) {
        const bar = el("span", "bar-pos");
        bar.style.setProperty("--h", `${Math.min(50, Math.max(1, (val / maxVal) * 50))}%`);
        point.append(bar);
      } else {
        const bar = el("span", "bar-neg");
        bar.style.setProperty("--h", `${Math.min(50, Math.max(1, (Math.abs(val) / maxVal) * 50))}%`);
        point.append(bar);
      }
    }
    const show = () => { byId("bm-chart-readout").textContent = label; };
    point.addEventListener("pointerenter", show);
    point.addEventListener("focus", show);
    point.addEventListener("click", show);
    return point;
  });
  container.replaceChildren(...pts);
  byId("bm-chart-readout").textContent = fmtReadout(rows.at(-1));
}

function renderMarginTable() {
  const mg = snapshot.margin;
  if (!mg) return;
  const isRisk = state.marginTab === "risk";
  const source = isRisk ? (mg.high_risk_stocks || []) : (mg.inflow_stocks || []);
  const lvlSel = byId("margin-level-filter");
  lvlSel.hidden = !isRisk;

  const query = state.marginQuery.trim().toLowerCase();
  const filtered = source.filter((r) => {
    if (isRisk && state.marginLevel !== "all" && r.risk_level !== state.marginLevel) return false;
    if (query) {
      const hay = `${r.name} ${r.ts_code} ${r.industry || ""} ${r.risk_tag || ""} ${r.outflow_status || ""}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  const defaultLimit = 20;
  const visible = query || state.marginShowAll ? filtered : filtered.slice(0, defaultLimit);
  renderTableFooter(
    "margin-footer",
    visible.length,
    filtered.length,
    source.length,
    "只两融标的",
    state.marginShowAll,
    Boolean(query),
    () => {
      state.marginShowAll = !state.marginShowAll;
      renderMarginTable();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "无符合条件的两融标的");
    td.colSpan = 9;
    tr.append(td);
    byId("margin-rows").replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");
    const nameTd = tr.insertCell();
    nameTd.append(el("strong", "", r.name), el("span", "cell-sub", `${r.ts_code}${r.industry ? ` · ${r.industry}` : ""}`));

    const lvTd = tr.insertCell();
    lvTd.className = "left";
    lvTd.append(el("span", `badge ${marginRiskTone(r.risk_level)}`, r.risk_level), el("span", "cell-sub", `风险分 ${fmt1.format(r.risk_score)}`));

    const stTd = tr.insertCell();
    stTd.className = "left";
    stTd.append(r.outflow_status || "—", el("span", "cell-sub", r.price_flow_signal || "—"));

    const balTd = tr.insertCell();
    balTd.textContent = `${fmt2.format(r.rzye_yi)}亿`;
    balTd.append(el("span", "cell-sub", r.rzye_mv_pct !== null && r.rzye_mv_pct !== undefined ? `占流值 ${fmt1.format(r.rzye_mv_pct)}%` : "—"));

    const f5Td = tr.insertCell();
    f5Td.append(el("span", changeClass(r.rz_net_5d_yi), signedNum(r.rz_net_5d_yi, 2, "亿")));
    f5Td.append(el("span", "cell-sub", `当日 ${signedNum(r.rz_net_1d_yi, 2, "亿")}`));

    const f20Td = tr.insertCell();
    f20Td.append(el("strong", changeClass(r.rz_net_20d_yi), signedNum(r.rz_net_20d_yi, 2, "亿")));
    f20Td.append(el("span", "cell-sub", `流出占成交 ${fmt2.format(r.outflow_amt_ratio_20_pct || 0)}%`));

    const chgTd = tr.insertCell();
    chgTd.append(el("span", changeClass(r.rzye_chg_20d_pct || 0), signedPct(r.rzye_chg_20d_pct, 1)));
    chgTd.append(el("span", "cell-sub", `20日流出 ${r.neg_days_20} 天`));

    const retTd = tr.insertCell();
    retTd.append(el("span", changeClass(r.ret_20d_pct || 0), signedPct(r.ret_20d_pct, 1)));
    retTd.append(el("span", "cell-sub", `5日 ${signedPct(r.ret_5d_pct, 1)}`));

    const rsnTd = tr.insertCell();
    rsnTd.className = "left";
    if (r.risk_tag && r.risk_tag !== "—") {
      rsnTd.append(el("span", "badge tone-warn", r.risk_tag), " ");
    }
    rsnTd.append(el("span", "cell-sub wrap", r.risk_reason));
    return tr;
  });
  byId("margin-rows").replaceChildren(...rows);
}

function renderBreadthMargin() {
  const sec = byId("sec-breadth-margin");
  const nh = snapshot.nhnl;
  const mg = snapshot.margin;
  if (!nh && !mg) {
    sec.hidden = true;
    return;
  }
  sec.hidden = false;

  const nl = nh?.latest || {};
  const ms = mg?.summary || {};
  byId("bm-summary").textContent =
    `250日新高 ${nl.nh_250 ?? "—"} / 新低 ${nl.nl_250 ?? "—"} · 两融日 ${ms.margin_date || "—"} · 融资余额 ${ms.rzye_yi ? `${fmtInt.format(ms.rzye_yi)}亿` : "—"}`;

  const nhSt = byId("nhnl-state");
  nhSt.textContent = nl.state_label || "—";
  nhSt.className = `badge ${nhnlStateTone(nl.state_label)}`;

  const nhKpis = [
    ["250日(1年) NHNL", signedNum(nl.nhnl_250, 0), `高 ${nl.nh_250 ?? 0} (${nl.nh_ratio_250 ?? 0}%) / 低 ${nl.nl_250 ?? 0} (${nl.nl_ratio_250 ?? 0}%)`],
    ["65日(季度) NHNL", signedNum(nl.nhnl_65, 0), `新高 ${nl.nh_65 ?? 0} / 新低 ${nl.nl_65 ?? 0}`],
    ["20日(短期) NHNL", signedNum(nl.nhnl_20, 0), `新高 ${nl.nh_20 ?? 0} / 新低 ${nl.nl_20 ?? 0}`],
  ];
  byId("nhnl-kpis").replaceChildren(...nhKpis.map(([lbl, v, sub]) => {
    const box = el("div", "kpi-mini");
    box.append(el("span", "", lbl), el("strong", changeClass(Number(String(v).replace(/,/g, "")) || 0), v), el("span", "", sub));
    return box;
  }));

  const topNh = (nh?.top_nh250_stocks || []).slice(0, 12).map((s) => {
    const chip = el("span", "watch-item");
    chip.title = `${s.ts_code} · ${s.industry || "—"} · 成交 ${fmt1.format(s.amount_yi)}亿`;
    chip.append(el("strong", "", s.name), " ", el("span", changeClass(s.pct_chg), signedPct(s.pct_chg, 1)));
    return chip;
  });
  byId("nhnl-top-stocks").replaceChildren(...(topNh.length ? topNh : [el("span", "muted", "当日无非 ST 股票创 250 日新高")]));

  if (ms.margin_date) {
    const lv = byId("margin-level");
    lv.textContent = ms.market_risk_level;
    lv.className = `badge ${marginRiskTone(ms.market_risk_level)}`;
    byId("margin-score").textContent = `风险分 ${fmt1.format(ms.market_risk_score)}/100`;
    byId("margin-trend").textContent = ms.risk_trend;

    const concBox = byId("margin-conclusion");
    const coverageText = ms.coverage_note || "";
    const detailText = ms.same_day_comparable === false
      ? `个股明细日 ${ms.margin_detail_date || "缺失"} 与总量日不同，个股风险表仅供降级参考。`
      : "";
    concBox.replaceChildren(
      el("div", "", ms.market_conclusion),
      el("div", "muted", `提示：${ms.market_action}`),
      ...(coverageText ? [el("div", ms.coverage_status === "degraded" ? "gate-notice soft" : "muted", coverageText)] : []),
      ...(detailText ? [el("div", "gate-notice", detailText)] : []),
    );

    const mgKpis = [
      ["两融 / 融资余额", `${fmtInt.format(ms.rzye_yi)} 亿`, `250日分位 ${ms.rzye_250d_pct ?? "—"}% · 20日变化 ${signedPct(ms.rzye_chg_20d_pct, 2)}`],
      ["5日 / 20日融资净流", `${signedNum(ms.rz_net_5d_yi, 1)} / ${signedNum(ms.rz_net_20d_yi, 1)} 亿`, `当日 ${signedNum(ms.rz_net_1d_yi, 1, "亿")} · 20日流出 ${ms.neg_days_20} 天`],
      ["持续净流出广度", `${fmt1.format(ms.persistent_outflow_ratio_pct)}%`, `5日&20日双流出 ${ms.persistent_outflow_count} 只 · 加速 ${ms.accelerating_outflow_count} 只`],
      ["高风险 / 中高风险股", `${ms.high_risk_count} / ${ms.medium_high_risk_count} 只`, `流出且下跌 ${ms.flow_down_count} 只 · 前10集中度 ${fmt1.format(ms.top10_outflow_conc_pct)}%`],
    ];
    byId("margin-kpis").replaceChildren(...mgKpis.map(([lbl, v, sub]) => {
      const box = el("div", "kpi-mini");
      box.append(el("span", "", lbl), el("strong", "", v), el("span", "", sub));
      return box;
    }));

    const comps = ms.components || {};
    byId("margin-factors").replaceChildren(...Object.entries(comps).map(([k, v]) => {
      const tone = v >= 12 ? "tone-up" : (v >= 6 ? "tone-warn" : "tone-neutral");
      return el("span", `badge ${tone}`, `${k} ${fmt1.format(v)}`);
    }));
  }

  renderBmChart();
  renderMarginTable();
}

// ── 9. Shenwan SW2021 L1/L2/L3 PE/PB 10-Year Valuation ───────────────────────

function valZoneTone(zone) {
  if (zone === "极低估" || zone === "低估") return "tone-down";
  if (zone === "高估" || zone === "极高估") return "tone-up";
  return "tone-neutral";
}

function makePctBar(pct) {
  const wrap = el("span", "pct-bar-wrap");
  if (pct === null || pct === undefined) {
    wrap.textContent = "—";
    return wrap;
  }
  const bar = el("span", "pct-bar");
  const fill = el("i", pct < 30 ? "low" : (pct >= 70 ? "high" : "mid"));
  fill.style.width = `${Math.max(2, Math.min(100, pct))}%`;
  bar.append(fill);
  wrap.append(el("strong", "", `${fmt1.format(pct)}%`), bar);
  return wrap;
}

function renderValuation() {
  const sec = byId("sec-valuation");
  const val = snapshot.valuation;
  if (!val) {
    sec.hidden = true;
    return;
  }
  sec.hidden = false;

  const s = val.summary || {};
  const lvl = state.valLevel;
  const source = val.levels?.[lvl] || [];
  const zones = s.zones?.[lvl] || {};
  const lowCnt = (zones["极低估"] || 0) + (zones["低估"] || 0);
  const highCnt = (zones["高估"] || 0) + (zones["极高估"] || 0);
  byId("val-summary").textContent =
    `截至 ${s.trade_date || "—"} · 一级 ${s.counts?.L1 ?? 0} / 二级 ${s.counts?.L2 ?? 0} / 三级 ${s.counts?.L3 ?? 0} 个申万行业`;

  const kpis = [
    ["当前层级样本", `${lvl} · ${source.length} 个`],
    ["PE&PB 双低机会", `${s.double_low?.[lvl] ?? 0} 个`],
    ["极低估 / 低估(<30%)", `${lowCnt} 个`],
    ["合理区间(30~70%)", `${(zones["合理偏低"] || 0) + (zones["合理偏高"] || 0)} 个`],
    ["高估 / 极高估(≥70%)", `${highCnt} 个`],
  ];
  byId("val-kpis").replaceChildren(...kpis.map(([lbl, v]) => {
    const box = el("div", "kpi-mini");
    box.append(el("span", "", lbl), el("strong", "", v));
    return box;
  }));

  const query = state.valQuery.trim().toLowerCase();
  const filtered = source.filter((r) => {
    if (state.valZone === "double_low" && !r.double_low) return false;
    if (state.valZone === "low" && !(r.zone === "极低估" || r.zone === "低估")) return false;
    if (state.valZone === "mid" && !(r.zone === "合理偏低" || r.zone === "合理偏高")) return false;
    if (state.valZone === "high" && !(r.zone === "高估" || r.zone === "极高估")) return false;
    if (query) {
      const hay = `${r.name} ${r.ts_code} ${r.parent_name || ""}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    if (state.valSort === "pb") return (a.pb_pct_10y ?? 999) - (b.pb_pct_10y ?? 999);
    if (state.valSort === "pe") return (a.pe_pct_10y ?? 999) - (b.pe_pct_10y ?? 999);
    if (state.valSort === "ret20") return numOrNegInf(b.ret20) - numOrNegInf(a.ret20);
    if (state.valSort === "mv") return numOrNegInf(b.total_mv_yi) - numOrNegInf(a.total_mv_yi);
    return (a.combo_pct ?? 999) - (b.combo_pct ?? 999);
  });

  const defaultLimit = 35;
  const visible = query || state.valShowAll ? sorted : sorted.slice(0, defaultLimit);
  renderTableFooter(
    "val-footer",
    visible.length,
    sorted.length,
    source.length,
    `个申万${lvl}行业`,
    state.valShowAll,
    Boolean(query),
    () => {
      state.valShowAll = !state.valShowAll;
      renderValuation();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "无匹配的申万行业");
    td.colSpan = 9;
    tr.append(td);
    byId("val-rows").replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");
    const nameTd = tr.insertCell();
    nameTd.append(el("strong", "", r.name));
    if (r.double_low) nameTd.append(" ", el("span", "badge tone-down", "双低"));
    const subParts = [r.ts_code];
    if (r.parent_name) subParts.push(r.parent_name);
    if (r.total_mv_yi) subParts.push(`市值${fmtInt.format(r.total_mv_yi)}亿`);
    nameTd.append(el("span", "cell-sub", subParts.join(" · ")));

    const zTd = tr.insertCell();
    zTd.className = "left";
    zTd.append(el("span", `badge ${valZoneTone(r.zone)}`, r.zone));

    const cTd = tr.insertCell();
    cTd.append(makePctBar(r.combo_pct));

    const peTd = tr.insertCell();
    peTd.append(el("strong", "", r.pe !== null ? fmt1.format(r.pe) : "—"));
    peTd.append(el("span", "cell-sub", `中位 ${r.pe_med_10y !== null ? fmt1.format(r.pe_med_10y) : "—"}`));

    const pePctTd = tr.insertCell();
    pePctTd.append(makePctBar(r.pe_pct_10y));
    pePctTd.append(el("span", "cell-sub", `5年分位 ${r.pe_pct_5y !== null ? `${fmt1.format(r.pe_pct_5y)}%` : "—"}`));

    const peRngTd = tr.insertCell();
    peRngTd.textContent = r.pe_min_10y !== null && r.pe_max_10y !== null ? `${fmt1.format(r.pe_min_10y)} ~ ${fmt1.format(r.pe_max_10y)}` : "—";
    if (r.pe_max_date) peRngTd.append(el("span", "cell-sub", `高点 ${r.pe_max_date}`));

    const pbTd = tr.insertCell();
    pbTd.append(el("strong", "", r.pb !== null ? fmt2.format(r.pb) : "—"));
    pbTd.append(el("span", "cell-sub", `中位 ${r.pb_med_10y !== null ? fmt2.format(r.pb_med_10y) : "—"}`));

    const pbPctTd = tr.insertCell();
    pbPctTd.append(makePctBar(r.pb_pct_10y));
    pbPctTd.append(el("span", "cell-sub", `5年分位 ${r.pb_pct_5y !== null ? `${fmt1.format(r.pb_pct_5y)}%` : "—"}`));

    const retTd = tr.insertCell();
    retTd.append(el("span", changeClass(r.pct_chg || 0), signedPct(r.pct_chg, 2)));
    retTd.append(el("span", "cell-sub", `20日 ${signedPct(r.ret20, 1)}`));
    return tr;
  });
  byId("val-rows").replaceChildren(...rows);
}

// ── 10. Net-Income Gap Pipeline & Cash-Rich Companies ────────────────────────

function earnSignalTone(sig) {
  if (!sig) return "tone-neutral";
  if (sig.startsWith("重点候选")) return "tone-up";
  if (sig.startsWith("候选")) return "tone-info";
  return "tone-neutral";
}

function renderEarnings() {
  const sec = byId("sec-earnings");
  const earn = snapshot.earnings;
  if (!earn) {
    sec.hidden = true;
    return;
  }
  sec.hidden = false;

  const s = earn.summary || {};
  byId("earn-summary").textContent =
    `最新正式期 ${s.latest_formal || "—"} · 预告下期 ${s.upcoming_period || "—"} · 近 ${s.recent_days ?? 92} 天公告窗口`;

  const kpis = [
    ["断层重点候选 / 高开匹配", `${s.focus_count ?? 0} / ${s.gap_match_count ?? 0} 只`],
    ["主筛选1（正式报告+高开）", `${s.dual1_count ?? 0} 只`],
    ["主筛选2（业绩预告高增）", `${s.dual2_count ?? 0} 只`],
    ["近3月预告≥50% / 快报", `${s.forecast_count ?? 0} / ${s.express_count ?? 0} 条`],
    ["现金流富裕（净现金>0）", `${s.cash_rich_total ?? 0}（${s.net_cash_pos_count ?? 0}）家`],
  ];
  byId("earn-kpis").replaceChildren(...kpis.map(([lbl, v]) => {
    const box = el("div", "kpi-mini");
    box.append(el("span", "", lbl), el("strong", "", v));
    return box;
  }));

  const tab = state.earnTab;
  byId("earn-strat-filters").hidden = tab !== "strategy";
  byId("earn-netcash-wrap").hidden = tab !== "cash_rich";

  const query = state.earnQuery.trim().toLowerCase();
  const thead = byId("earn-head");
  const tbody = byId("earn-rows");

  const setHead = (cols) => {
    const tr = el("tr");
    cols.forEach((c) => {
      const th = el("th", "", c);
      th.scope = "col";
      tr.append(th);
    });
    thead.replaceChildren(tr);
  };

  let source = [];
  let filtered = [];
  let colCount = 9;
  const defaultLimit = 30;

  if (tab === "strategy") {
    source = earn.strategy || [];
    colCount = 10;
    setHead(["股票 / 行业", "策略信号 / 双策略", "公告 / 报告期", "单季同比 / 环比", "扣非LTM / 市值", "扣非PE / 最优PEG", "次日高开 / 建议区间", "前1周 / price-in", "净现金 / 林奇FCF", "信号依据"]);
    filtered = source.filter((r) => {
      if (state.earnFilter === "focus" && !r.signal.startsWith("重点候选")) return false;
      if (state.earnFilter === "gap_match" && !r.signal.includes("高开匹配")) return false;
      if (state.earnFilter === "dual" && !r.dual_tag) return false;
      if (state.earnFilter === "no_price_in" && r.price_in) return false;
      if (query) {
        const hay = `${r.name} ${r.ts_code} ${r.industry || ""} ${r.end_iso || ""} ${r.event_type || ""} ${r.dual_tag || ""}`.toLowerCase();
        if (!hay.includes(query)) return false;
      }
      return true;
    });
  } else if (tab === "forecasts") {
    source = earn.forecasts || [];
    colCount = 7;
    setHead(["股票 / 行业", "公告日期", "报告期", "预告类型", "业绩变动幅度%", "预计净利润(亿)", "业绩变动摘要"]);
    filtered = source.filter((r) => {
      if (!query) return true;
      return `${r.name} ${r.ts_code} ${r.industry || ""} ${r.type || ""} ${r.end_iso || ""}`.toLowerCase().includes(query);
    });
  } else if (tab === "express") {
    source = earn.express || [];
    colCount = 7;
    setHead(["股票 / 行业", "公告日期", "报告期", "净利润(亿)", "净利同比%", "营业收入(亿)", "摊薄ROE%"]);
    filtered = source.filter((r) => {
      if (!query) return true;
      return `${r.name} ${r.ts_code} ${r.industry || ""} ${r.end_iso || ""}`.toLowerCase().includes(query);
    });
  } else {
    source = earn.cash_rich || [];
    colCount = 9;
    setHead(["股票 / 行业", "报告期 / 市值", "现金头寸(亿)", "净现金头寸(亿)", "经营现金流(亿)", "资本开支(亿)", "彼得林奇FCF(亿)", "企业FCF(亿)", "净利 / 现金流同比"]);
    filtered = source.filter((r) => {
      if (state.earnNetCashOnly && !(r.net_cash_yi > 0)) return false;
      if (!query) return true;
      return `${r.name} ${r.ts_code} ${r.industry || ""}`.toLowerCase().includes(query);
    });
  }

  const visible = query || state.earnShowAll ? filtered : filtered.slice(0, defaultLimit);
  renderTableFooter(
    "earn-footer",
    visible.length,
    filtered.length,
    source.length,
    "条记录",
    state.earnShowAll,
    Boolean(query),
    () => {
      state.earnShowAll = !state.earnShowAll;
      renderEarnings();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "当前条件下无匹配记录");
    td.colSpan = colCount;
    tr.append(td);
    tbody.replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");
    const nameTd = tr.insertCell();
    nameTd.append(el("strong", "", r.name), el("span", "cell-sub", `${r.ts_code}${r.industry ? ` · ${r.industry}` : ""}`));

    if (tab === "strategy") {
      const sigTd = tr.insertCell();
      sigTd.className = "left";
      sigTd.append(el("span", `badge ${earnSignalTone(r.signal)}`, r.signal));
      if (r.dual_tag) sigTd.append(el("span", "cell-sub", r.dual_tag));

      const dtTd = tr.insertCell();
      dtTd.textContent = r.ann_iso;
      dtTd.append(el("span", "cell-sub", `${r.event_type} · ${r.end_iso}`));

      const gTd = tr.insertCell();
      gTd.append(el("strong", changeClass(r.yoy_pct || 0), signedPct(r.yoy_pct, 1)));
      gTd.append(el("span", "cell-sub", `环比 ${signedPct(r.qoq_pct, 1)}`));

      const ltmTd = tr.insertCell();
      ltmTd.textContent = r.ltm_yi !== null ? `${fmt2.format(r.ltm_yi)}亿` : "—";
      ltmTd.append(el("span", "cell-sub", r.total_mv_yi !== null ? `市值 ${fmtInt.format(r.total_mv_yi)}亿` : "—"));

      const pegTd = tr.insertCell();
      pegTd.append(el("strong", "", r.best_peg !== null ? `PEG ${fmt2.format(r.best_peg)}` : "—"));
      pegTd.append(el("span", "cell-sub", `扣非PE ${r.pe_dedt !== null ? fmt1.format(r.pe_dedt) : "—"}`));

      const gapTd = tr.insertCell();
      gapTd.append(el("strong", changeClass(r.gap_pct || 0), signedPct(r.gap_pct, 2)));
      gapTd.append(el("span", "cell-sub", `建议 ${r.suggest_gap}`));

      const piTd = tr.insertCell();
      piTd.append(el("span", changeClass(r.ret_1w || 0), signedPct(r.ret_1w, 1)));
      piTd.append(el("span", "cell-sub", r.price_in ? "⚠ price-in异常" : "正常"));

      const cfTd = tr.insertCell();
      cfTd.textContent = r.net_cash_yi !== null ? `${fmt1.format(r.net_cash_yi)}亿` : "—";
      cfTd.append(el("span", "cell-sub", r.lynch_fcf_yi !== null ? `FCF ${fmt1.format(r.lynch_fcf_yi)}亿` : "—"));

      const rsnTd = tr.insertCell();
      rsnTd.className = "left";
      rsnTd.append(el("span", "cell-sub wrap", r.reason));
    } else if (tab === "forecasts") {
      tr.insertCell().textContent = r.ann_iso;
      tr.insertCell().textContent = r.end_iso;
      const tTd = tr.insertCell();
      tTd.className = "left";
      tTd.append(el("span", "badge tone-up", r.type || "预增"));
      const aTd = tr.insertCell();
      aTd.className = "up";
      aTd.textContent = signedPct(r.p_change_mid, 1);
      tr.insertCell().textContent = r.pred_np_yi !== null ? `${fmt2.format(r.pred_np_yi)}亿` : "—";
      const sumTd = tr.insertCell();
      sumTd.className = "wrap-col";
      sumTd.textContent = r.summary || "—";
    } else if (tab === "express") {
      tr.insertCell().textContent = r.ann_iso;
      tr.insertCell().textContent = r.end_iso;
      tr.insertCell().textContent = r.n_income_yi !== null ? `${fmt2.format(r.n_income_yi)}亿` : "—";
      const yTd = tr.insertCell();
      yTd.className = changeClass(r.yoy_net_profit || 0);
      yTd.textContent = signedPct(r.yoy_net_profit, 1);
      tr.insertCell().textContent = r.revenue_yi !== null ? `${fmt2.format(r.revenue_yi)}亿` : "—";
      tr.insertCell().textContent = r.diluted_roe !== null ? `${fmt2.format(r.diluted_roe)}%` : "—";
    } else {
      const pTd = tr.insertCell();
      pTd.textContent = r.end_iso;
      pTd.append(el("span", "cell-sub", r.total_mv_yi !== null ? `市值 ${fmtInt.format(r.total_mv_yi)}亿` : "—"));
      tr.insertCell().textContent = `${fmt2.format(r.cash_pos_yi)}亿`;
      const ncTd = tr.insertCell();
      ncTd.className = changeClass(r.net_cash_yi);
      ncTd.textContent = `${fmt2.format(r.net_cash_yi)}亿`;
      tr.insertCell().textContent = `${fmt2.format(r.ocf_yi)}亿`;
      tr.insertCell().textContent = `${fmt2.format(r.capex_yi)}亿`;
      const lfTd = tr.insertCell();
      lfTd.append(el("strong", "up", `${fmt2.format(r.lynch_fcf_yi)}亿`));
      tr.insertCell().textContent = r.fcff_yi !== null ? `${fmt2.format(r.fcff_yi)}亿` : "—";
      const gTd = tr.insertCell();
      gTd.append(el("span", "up", `净利 ${signedPct(r.np_yoy, 1)}`), el("span", "cell-sub", `现金流 ${signedPct(r.ocf_yoy, 1)}`));
    }
    return tr;
  });
  tbody.replaceChildren(...rows);
}

// ── 11. Tech vs Non-Tech Style Radar & Index Resilience Pool ──────────────────

function renderStyleRadar() {
  const panel = byId("style-radar-panel");
  const sr = snapshot.style_radar;
  if (!sr) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;

  const j = sr.judgement || "—";
  const jNode = byId("sr-judgement");
  jNode.textContent = j;
  jNode.className = `badge ${j.includes("科技相对占优") ? "tone-up" : (j.includes("非科技") ? "tone-info" : "tone-warn")}`;
  byId("sr-universe").textContent = `活跃样本 ${sr.stock_universe_count ?? 0} 只 + 核心 ETF 32 只 · 非全市场风格胜率`;
  byId("sr-conclusion").textContent = sr.conclusion || "";

  const stockByStyle = Object.fromEntries((sr.stock_rows || []).map((r) => [r.style, r]));
  const etfByStyle = Object.fromEntries((sr.etf_rows || []).map((r) => [r.style, r]));
  const gates = sr.gates || {};

  const cards = ["科技", "非科技"].map((st) => {
    const g = gates[st] || {};
    const sRow = stockByStyle[st] || {};
    const eRow = etfByStyle[st] || {};
    const card = el("div", "sr-card");

    const head = el("div", "sr-head");
    const left = el("div");
    left.append(
      el("strong", "", `${st}方向`),
      el("span", `badge ${regimeTone(g.regime)}`, `${g.regime_label || "—"} (${g.score > 0 ? "+" : ""}${g.score ?? 0})`),
      el("span", `badge ${g.entry_allowed ? "tone-up" : "tone-warn"}`, g.action || "—"),
    );
    const right = el("div");
    right.append(el("span", "mono-pill", `仓位上限 ${g.max_exposure_pct ?? 0}%`));
    head.append(left, right);

    const pills = el("div", "factor-pills");
    Object.entries(g.component_scores || {}).forEach(([k, v]) => {
      const tone = v > 0 ? "tone-up" : (v < 0 ? "tone-down" : "tone-neutral");
      pills.append(el("span", `badge ${tone}`, `${k} ${v > 0 ? "+1" : v}`));
    });

    const wrap = el("div", "table-wrap");
    const tbl = el("table", "sr-table");
    const thead = tbl.createTHead();
    const htr = thead.insertRow();
    ["维度", "均涨跌", "涨比", "高开回落", "冲高回落", "收盘近高", "量价配合", "量价风险"].forEach((c) => {
      const th = el("th", "", c);
      htr.append(th);
    });
    const tb = tbl.createTBody();
    [["活跃个股", sRow], ["核心ETF", eRow]].forEach(([lbl, r]) => {
      const tr = tb.insertRow();
      tr.insertCell().textContent = `${lbl}(${r.valid_count ?? 0})`;
      const pTd = tr.insertCell();
      pTd.className = changeClass(r.avg_pct_chg || 0);
      pTd.textContent = signedPct(r.avg_pct_chg, 2);
      tr.insertCell().textContent = r.up_ratio_pct !== null && r.up_ratio_pct !== undefined ? `${fmt1.format(r.up_ratio_pct)}%` : "—";
      tr.insertCell().textContent = r.gap_fade_rate_pct !== null && r.gap_fade_rate_pct !== undefined ? `${fmt1.format(r.gap_fade_rate_pct)}%` : "—";
      tr.insertCell().textContent = r.spike_fade_rate_pct !== null && r.spike_fade_rate_pct !== undefined ? `${fmt1.format(r.spike_fade_rate_pct)}%` : "—";
      tr.insertCell().textContent = r.close_near_high_rate_pct !== null && r.close_near_high_rate_pct !== undefined ? `${fmt1.format(r.close_near_high_rate_pct)}%` : "—";
      tr.insertCell().textContent = r.volume_price_confirm_rate_pct !== null && r.volume_price_confirm_rate_pct !== undefined ? `${fmt1.format(r.volume_price_confirm_rate_pct)}%` : "—";
      tr.insertCell().textContent = r.volume_price_risk_rate_pct !== null && r.volume_price_risk_rate_pct !== undefined ? `${fmt1.format(r.volume_price_risk_rate_pct)}%` : "—";
    });
    wrap.append(tbl);

    card.append(head, pills, wrap);
    return card;
  });
  byId("sr-cards").replaceChildren(...cards);
}

function renderResilience() {
  const sec = byId("sec-resilience");
  const res = snapshot.resilience;
  if (!res) {
    sec.hidden = true;
    return;
  }
  sec.hidden = false;

  const s = res.summary || {};
  const source = res.items || [];
  byId("res-summary").textContent =
    `${s.start_date || "—"} ~ ${s.end_date || "—"}（走弱 ${s.down_days ?? 0} 日 / 走强 ${s.up_days ?? 0} 日）· 双命中 ${s.total ?? 0} 只（可检索 ${source.length} 只）`;

  const topThemes = (s.top_themes || []).map((t) => {
    const chip = el("span", "watch-item");
    chip.append(el("strong", "", t.name), ` ${t.count}只`);
    return chip;
  });
  const thBox = byId("res-top-themes");
  thBox.hidden = topThemes.length === 0;
  thBox.replaceChildren(el("span", "muted", "排序前120只的集中方向："), ...topThemes);

  const query = state.resQuery.trim().toLowerCase();
  const filtered = source.filter((r) => {
    if (state.resFlow === "inflow1" && !(r.inflow_yi > 0)) return false;
    if (state.resFlow === "inflow5" && !(r.d5_inflow_yi > 0)) return false;
    if (query) {
      const hay = `${r.name} ${r.ts_code} ${r.industry || ""} ${(r.themes || []).join(" ")} ${leaderNote(r.ts_code)}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    if (state.resSort === "down") return b.down_hits - a.down_hits || b.up_hits - a.up_hits || numOrNegInf(b.period_ret) - numOrNegInf(a.period_ret);
    if (state.resSort === "up") return b.up_hits - a.up_hits || b.down_hits - a.down_hits || numOrNegInf(b.period_ret) - numOrNegInf(a.period_ret);
    if (state.resSort === "ret") return numOrNegInf(b.period_ret) - numOrNegInf(a.period_ret);
    if (state.resSort === "excess") return b.avg_excess - a.avg_excess;
    return b.down_hits - a.down_hits || b.up_hits - a.up_hits || numOrNegInf(b.period_ret) - numOrNegInf(a.period_ret) || b.avg_excess - a.avg_excess;
  });

  const defaultLimit = 25;
  const visible = query || state.resShowAll ? sorted : sorted.slice(0, defaultLimit);
  renderTableFooter(
    "res-footer",
    visible.length,
    sorted.length,
    source.length,
    "只韧性股",
    state.resShowAll,
    Boolean(query),
    () => {
      state.resShowAll = !state.resShowAll;
      renderResilience();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "无符合条件的韧性标的");
    td.colSpan = 8;
    tr.append(td);
    byId("res-rows").replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");
    const nameTd = tr.insertCell();
    nameTd.append(el("strong", "", r.name));
    const mv = r.circ_mv_yi !== null && r.circ_mv_yi !== undefined ? ` · 流值${fmt1.format(r.circ_mv_yi)}亿` : "";
    nameTd.append(el("span", "cell-sub", `${r.ts_code}${r.industry ? ` · ${r.industry}` : ""}${mv}`));

    const hitTd = tr.insertCell();
    hitTd.className = "left";
    hitTd.append(
      el("span", "badge tone-info", `抗跌×${r.down_hits}`),
      " ",
      el("span", "badge tone-up", `快涨×${r.up_hits}`),
      el("span", "cell-sub", `胜率 ${fmt1.format(r.hit_ratio_pct)}% (${r.total_hits}/${s.window_days ?? 20})`),
    );

    const retTd = tr.insertCell();
    retTd.append(el("strong", changeClass(r.period_ret || 0), signedPct(r.period_ret, 1)));
    retTd.append(el("span", "cell-sub", `当日 ${signedPct(r.pct_today, 2)}`));

    const exTd = tr.insertCell();
    exTd.className = "up";
    exTd.textContent = `+${fmt2.format(r.avg_excess)}pp`;

    const thTd = tr.insertCell();
    thTd.className = "left";
    thTd.append(el("span", "cell-sub wrap", (r.themes || []).join("、") || r.industry || "—"));
    appendLeaderNote(thTd, r.ts_code);

    const mfTd = tr.insertCell();
    mfTd.append(el("span", changeClass(r.inflow_yi || 0), signedNum(r.inflow_yi, 2, "亿")));
    mfTd.append(el("span", "cell-sub", `占成交 ${signedPct(r.inflow_turn_pct, 1)}`));

    const mf5Td = tr.insertCell();
    mf5Td.append(el("span", changeClass(r.d5_inflow_yi || 0), signedNum(r.d5_inflow_yi, 2, "亿")));
    mf5Td.append(el("span", "cell-sub", `占流值 ${signedPct(r.d5_mv_pct, 2)}`));

    const trTd = tr.insertCell();
    trTd.className = "left";
    trTd.append(el("span", "cell-sub wrap", r.recent_trail || "—"));
    return tr;
  });
  byId("res-rows").replaceChildren(...rows);
}

// ── 12. Full-Market Institutional Trend Breakout Radar & Local QMT Blindspot ──

function breakoutSignalTone(sig) {
  if (sig === "首次120日突破" || sig === "250日新高趋势") return "tone-up";
  if (sig === "首次60日突破" || sig === "平台蓄势起爆") return "tone-info";
  if (sig === "多头缩量回踩") return "tone-warn";
  return "tone-neutral";
}

function parseLocalQmtPoolText(text) {
  const blockMatch = text.match(/EMBEDDED_STOCK_POOL_TEXT\s*=\s*r?'''([\s\S]*?)'''/);
  const src = blockMatch ? blockMatch[1] : text;
  const ignore = new Set(["000001.SH", "399006.SZ", "399001.SZ", "000688.SH"]);
  const found = (src.match(/[0-9]{6}\.(?:SH|SZ|BJ)/gi) || [])
    .map((c) => c.toUpperCase())
    .filter((c) => !ignore.has(c));
  return [...new Set(found)];
}

function formatR105PoolText(items) {
  const uniq = [...new Set(items.map((r) => String(r.ts_code || "").toUpperCase()).filter((c) => /^[0-9]{6}\.(SH|SZ|BJ)$/.test(c)))];
  const nonCyb = uniq.filter((c) => !c.startsWith("30"));
  const cyb = uniq.filter((c) => c.startsWith("30"));
  const chunk10 = (arr) => {
    const out = [];
    for (let i = 0; i < arr.length; i += 10) out.push(arr.slice(i, i + 10).join(" "));
    return out;
  };
  const lines = [];
  if (nonCyb.length) {
    lines.push(`# 新增非创业板A股（${nonCyb.length}个）`, ...chunk10(nonCyb));
  }
  if (cyb.length) {
    if (lines.length) lines.push("");
    lines.push(`# 新增创业板A股（${cyb.length}个）`, ...chunk10(cyb));
  }
  return lines.join("\n");
}

function formatR105SectorText(items) {
  const byInd = new Map();
  items.forEach((r) => {
    const ind = (r.industry || "未分类").trim() || "未分类";
    const code = String(r.ts_code || "").toUpperCase();
    if (!/^[0-9]{6}\.(SH|SZ|BJ)$/.test(code)) return;
    if (!byInd.has(ind)) byInd.set(ind, []);
    const list = byInd.get(ind);
    if (!list.includes(code)) list.push(code);
  });
  return [...byInd.entries()]
    .sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0], "zh-CN"))
    .map(([ind, codes]) => `${ind}|${codes.join(",")}${codes.length < 5 ? `  # [不足5只，当前${codes.length}只，需并入已有板块或补足5只]` : ""}`)
    .join("\n");
}

async function copyBreakoutText(text, label, statusId = "tb-copy-status") {
  const status = byId(statusId);
  if (!text) {
    status.textContent = "当前筛选结果为空";
    return;
  }
  try {
    await navigator.clipboard.writeText(text);
    status.textContent = `已复制：${label}`;
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.append(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    status.textContent = `已复制：${label}`;
  }
  setTimeout(() => {
    if (status.textContent === `已复制：${label}`) status.textContent = "";
  }, 4000);
}

const priceScanDialog = byId("price-scan-dialog");
const priceScanFilter = byId("price-scan-filter");
const priceScanSearch = byId("price-scan-search");
const priceScanModes = {
  steady: {
    title: "持续上涨未涨停",
    columns: ["股票 / 行业", "近5日", "近10日", "今日 / 前5日均额"],
    options: [["all", "全部持续上涨"], ["streak", "至少连续5日收涨"], ["mainline", "命中今日主线"]],
    method: "近5日中至少4日上涨且累计涨幅≥3%，或近10日中至少7日上涨且累计涨幅≥6%。窗口内无收盘涨停，单日涨幅≤5%，收盘最大回撤≤2.5%。此前5个交易日平均成交额至少5000万元。超额以同期全市场累计收益中位数为基准，连涨天数在近10个交易日内统计。剔除 ST 和退市整理股。",
  },
  resistance: {
    title: "长期压力突破",
    columns: ["股票 / 行业", "压力位 / 收盘", "日内最高 / 量倍数", "独立试压"],
    options: [["close", "收盘确认突破"], ["intraday", "盘中越线，收盘未站上"]],
    method: "剔除 ST 和退市整理股，要求连续 91 个交易日有行情。用此前 90 日前复权高点找出严格高于前后各两日、距最高波峰 3% 以内的波峰。至少 3 次独立试压，相邻试压间隔至少 5 日，期间收盘较两峰中较低者回落至少 3%，首末试压间隔至少 20 日。压力位取各次试压高点的均价，首次试压至昨日的收盘价均须在压力位或以下。今日收盘高于压力位才计为确认突破。量倍数为当日成交量除以前 5 日均量。",
  },
};

function steadyCell(tr, row, n) {
  const cell = tr.insertCell();
  const w = row.windows.find(x => x.days === n);
  if (!w) {
    cell.textContent = "—";
    return;
  }
  cell.append(`${w.up_days}/${n}　`, el("strong", changeClass(w.return_pct), signedPct(w.return_pct)),
    el("span", "cell-sub", "回撤 " + signedPct(w.drawdown_pct)),
    el("span", "cell-sub", "超额 " + signedNum(w.excess_pct, 2, "点")));
}

function renderPriceScan() {
  const key = priceScanDialog.dataset.mode;
  const scan = snapshot.price_signals[key];
  const q = priceScanSearch.value.trim().toLowerCase();
  const filter = priceScanFilter.value;
  const isSteady = key === "steady";
  const rows = scan.items.filter(r => {
    if (isSteady && filter === "streak" && r.streak < 5) return false;
    if (isSteady && filter === "mainline" && !leaderLabels.get(r.ts_code)?.today.length) return false;
    if (!isSteady && r.status !== filter) return false;
    return [r.name, r.ts_code, r.industry, leaderNote(r.ts_code)].join(" ").toLowerCase().includes(q);
  });
  byId("price-scan-date").textContent = snapshot.trade_date +
    (isSteady ? "" : " · " + fmtInt.format(scan.scanned) + " 只非 ST 股票参与扫描");
  byId("price-scan-count").textContent = fmtInt.format(rows.length) + " 只";
  const coverage = byId("price-scan-coverage");
  const missingDays = isSteady ? scan.missing_limit_days.length : 0;
  coverage.hidden = !isSteady || (!missingDays && !scan.unchecked_count);
  coverage.textContent = missingDays ? `近 10 日有 ${missingDays} 日涨停价缺失，相关窗口未计入` :
    (coverage.hidden ? "" : `另有 ${scan.unchecked_count} 只的涨停价核验不足`);
  const body = byId("price-scan-rows");
  body.replaceChildren(...rows.map(r => {
    const tr = el("tr");
    const stock = tr.insertCell();
    stock.className = "left";
    stock.append(el("strong", "", r.name),
      el("span", "cell-sub", r.ts_code + (r.industry ? " · " + r.industry : "")));
    appendLeaderNote(stock, r.ts_code);
    if (isSteady) {
      if (r.streak >= 5) stock.append(el("span", "cell-sub", `连续 ${r.streak} 日收涨`));
      steadyCell(tr, r, 5);
      steadyCell(tr, r, 10);
      tr.insertCell().append(el("strong", changeClass(r.pct_today), signedPct(r.pct_today)),
        el("span", "cell-sub", fmt2.format(r.avg_amount_yi) + " 亿"));
    } else {
      tr.insertCell().append(
        el("strong", "", fmt2.format(r.level)),
        el("span", "cell-sub", "收 " + fmt2.format(r.close)),
        el("span", "cell-sub " + changeClass(r.distance_pct), signedPct(r.distance_pct)));
      tr.insertCell().append(
        el("strong", "", fmt2.format(r.high)),
        el("span", "cell-sub " + changeClass(r.pct_today), signedPct(r.pct_today)),
        el("span", "cell-sub", r.volume_ratio === null ? "量倍数 —" : fmt2.format(r.volume_ratio) + "×"));
      const trials = el("details", "price-scan-trials");
      trials.append(el("summary", "", `${r.trials.length} 次 / ${r.span} 日`),
        ...r.trials.map(([day, price]) =>
          el("span", "cell-sub", day.slice(4, 6) + "/" + day.slice(6) + "　" + fmt2.format(price))));
      tr.insertCell().append(trials);
    }
    return tr;
  }));
  if (!rows.length) {
    const row = body.insertRow();
    const cell = row.insertCell();
    cell.colSpan = 4;
    cell.textContent = "没有匹配的记录";
  }
}

document.querySelectorAll("[data-price-scan]").forEach(btn => btn.addEventListener("click", () => {
  const mode = btn.dataset.priceScan;
  const view = priceScanModes[mode];
  priceScanDialog.dataset.mode = mode;
  byId("price-scan-title").textContent = view.title;
  byId("price-scan-method").textContent = view.method;
  byId("price-scan-head").replaceChildren(...view.columns.map(title => el("th", "", title)));
  priceScanFilter.replaceChildren(...view.options.map(([value, label]) => new Option(label, value)));
  priceScanSearch.value = "";
  renderPriceScan();
  priceScanDialog.showModal();
  priceScanDialog.querySelector(".table-wrap").scrollTop = 0;
}));
byId("price-scan-close").onclick = () => priceScanDialog.close();
priceScanSearch.addEventListener("input", renderPriceScan);
priceScanFilter.addEventListener("change", renderPriceScan);

function refreshPriceScan() {
  const actions = byId("price-scan-actions");
  const first = actions.hidden;
  actions.hidden = !snapshot.price_signals;
  if (actions.hidden) {
    priceScanDialog.close();
    return;
  }
  if (first && location.hash === "#sec-breakout") {
    requestAnimationFrame(() => byId("sec-breakout").scrollIntoView({behavior: "instant"}));
  }
  if (priceScanDialog.open) renderPriceScan();
}

function renderTrendBreakout() {
  const sec = byId("sec-breakout");
  const tb = snapshot.trend_breakout;
  if (!tb || !sec) {
    if (sec) sec.hidden = true;
    return;
  }
  sec.hidden = false;

  const s = tb.summary || {};
  const source = tb.items || [];
  const hasPool = Boolean(localQmtPool && localQmtPool.codes.size > 0);
  const blindspotTotal = hasPool ? source.filter((r) => !localQmtPool.codes.has(r.ts_code)).length : 0;

  byId("tb-summary").textContent =
    `日成交≥${s.min_amount_yi ?? 2}亿样本 ${fmtInt.format(s.scanned_liquid ?? 0)} 只 · 命中 ${s.total ?? source.length} 只` +
    (hasPool ? ` · QMT 池外盲区 ${blindspotTotal} 只` : "");

  const poolStatus = byId("qmt-pool-status");
  const blindWrap = byId("qmt-blindspot-wrap");
  const clearBtn = byId("qmt-clear-btn");
  if (hasPool) {
    poolStatus.textContent = `已载入本机池（${localQmtPool.codes.size} 只）· 命中池外盲区 ${blindspotTotal} / ${source.length} 只`;
    blindWrap.hidden = false;
    clearBtn.hidden = false;
  } else {
    poolStatus.textContent = "未导入 QMT 池（纯本机解析，绝不上传）";
    blindWrap.hidden = true;
    clearBtn.hidden = true;
    state.tbBlindspotOnly = false;
    byId("qmt-blindspot-only").checked = false;
  }

  const sc = s.signal_counts || {};
  const kpiDefs = [
    ["首次120日突破", sc["首次120日突破"] ?? 0],
    ["250日新高趋势", sc["250日新高趋势"] ?? 0],
    ["首次60日突破", sc["首次60日突破"] ?? 0],
    ["平台蓄势起爆", sc["平台蓄势起爆"] ?? 0],
    ["多头缩量回踩", sc["多头缩量回踩"] ?? 0],
    ["多头主升延续", sc["多头主升延续"] ?? 0],
  ];
  byId("tb-kpis").replaceChildren(...kpiDefs.map(([lbl, val]) => {
    const box = el("div", "kpi-mini");
    box.append(el("span", "", lbl), el("strong", val > 0 ? "up" : "", fmtInt.format(val)));
    return box;
  }));

  const topInds = (s.top_industries || []).map((t) => {
    const chip = el("span", "watch-item");
    chip.append(el("strong", "", t.name), ` ${t.count}只`);
    return chip;
  });
  const indBox = byId("tb-top-industries");
  indBox.hidden = topInds.length === 0;
  indBox.replaceChildren(el("span", "muted", "突破集中行业："), ...topInds);

  const query = state.tbQuery.trim().toLowerCase();
  const filtered = source.filter((r) => {
    if (state.tbSignal === "fresh" && !(r.signal_rank <= 5)) return false;
    if (state.tbSignal !== "all" && state.tbSignal !== "fresh" && r.signal !== state.tbSignal) return false;
    if (state.tbMv !== "all" && r.mv_tier !== state.tbMv) return false;
    if (hasPool && state.tbBlindspotOnly && localQmtPool.codes.has(r.ts_code)) return false;
    if (query) {
      const hay = `${r.name} ${r.ts_code} ${r.industry || ""} ${r.signal || ""} ${(r.themes || []).join(" ")} ${leaderNote(r.ts_code)} ${(r.fund_tags || []).join(" ")} ${(r.nh_flags || []).join(" ")}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    if (state.tbSort === "score") return (b.score || 0) - (a.score || 0) || (a.signal_rank || 9) - (b.signal_rank || 9);
    if (state.tbSort === "rs60") return numOrNegInf(b.rs60_hs300) - numOrNegInf(a.rs60_hs300);
    if (state.tbSort === "vr20") return (b.vr20 || 0) - (a.vr20 || 0);
    if (state.tbSort === "tight") return (a.base_amp_60d ?? 999) - (b.base_amp_60d ?? 999);
    if (state.tbSort === "mv") return numOrNegInf(b.circ_mv_yi) - numOrNegInf(a.circ_mv_yi);
    return (a.signal_rank <= 5 ? 0 : 1) - (b.signal_rank <= 5 ? 0 : 1) || (b.score || 0) - (a.score || 0) || (a.signal_rank || 9) - (b.signal_rank || 9);
  });

  lastFilteredBreakouts = sorted;

  const defaultLimit = 30;
  const visible = query || state.tbShowAll ? sorted : sorted.slice(0, defaultLimit);
  renderTableFooter(
    "tb-footer",
    visible.length,
    sorted.length,
    source.length,
    "只趋势突破股",
    state.tbShowAll,
    Boolean(query),
    () => {
      state.tbShowAll = !state.tbShowAll;
      renderTrendBreakout();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "当前筛选条件下无符合的趋势突破标的");
    td.colSpan = 8;
    tr.append(td);
    byId("tb-rows").replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");

    // 1. 股票 / 行业 / 市值 + QMT 池外盲区标记
    const nameTd = tr.insertCell();
    nameTd.append(el("strong", "", r.name));
    if (hasPool) {
      const inPool = localQmtPool.codes.has(r.ts_code);
      nameTd.append(" ", el("span", `badge ${inPool ? "tone-neutral" : "tone-warn"}`, inPool ? "已在QMT" : "池外盲区"));
    }
    const mvTxt = r.circ_mv_yi !== null && r.circ_mv_yi !== undefined ? ` · 流值${fmtInt.format(r.circ_mv_yi)}亿` : "";
    nameTd.append(el("span", "cell-sub", `${r.ts_code}${r.industry ? ` · ${r.industry}` : ""} (${r.style || "—"})${mvTxt}`));
    appendLeaderNote(nameTd, r.ts_code);

    // 2. 突破信号 / 趋势分
    const sigTd = tr.insertCell();
    sigTd.className = "left";
    sigTd.append(
      el("span", `badge ${breakoutSignalTone(r.signal)}`, r.signal),
      " ",
      el("strong", "", `${fmt1.format(r.score || 0)}分`),
    );
    if (r.four_red_tier) {
      sigTd.append(" ", el("span", "badge tone-up", "四红首日"));
    }
    if (r.nh_flags && r.nh_flags.length) {
      sigTd.append(el("span", "cell-sub", r.nh_flags.join(" · ")));
    }

    // 3. 统一执行动作
    const actTd = tr.insertCell();
    actTd.className = "left";
    actTd.append(el("span", r.gate_override ? "badge tone-warn" : "", r.exec_action || "—"));
    if (r.gate_override && r.native_action) {
      actTd.append(el("span", "cell-sub", `原技术: ${r.native_action}`));
    }

    // 4. 价格 / 当日 / 成交
    const pxTd = tr.insertCell();
    pxTd.append(
      el("strong", changeClass(r.pct_chg || 0), `${fmt2.format(r.close)} (${signedPct(r.pct_chg)})`),
      el("span", "cell-sub", `成交 ${fmt1.format(r.amount_yi)}亿 · 量比 ${fmt2.format(r.vr20)}x`),
    );

    // 5. 均线结构 / 平台
    const maTd = tr.insertCell();
    maTd.append(
      el("span", "", `距MA20 ${signedPct(r.dist_ma20_pct, 1)}`),
      el("span", "cell-sub", `前60日振幅 ${fmt1.format(r.base_amp_60d)}% · 均线差 ${fmt1.format(r.ma_spread_pct)}%`),
    );

    // 6. 20日 / 60日 & RS
    const rsTd = tr.insertCell();
    rsTd.append(
      el("span", changeClass(r.ret20 || 0), `20日 ${signedPct(r.ret20, 1)}`),
      el("span", "cell-sub", `60日 ${signedPct(r.ret60, 1)} · RS ${signedNum(r.rs60_hs300, 1, "pp")}`),
    );

    // 7. 当日 / 5日主力
    const mfTd = tr.insertCell();
    mfTd.append(
      el("span", changeClass(r.inflow_yi || 0), signedNum(r.inflow_yi, 2, "亿")),
      el("span", "cell-sub", `5日 ${signedNum(r.d5_inflow_yi, 2, "亿")}`),
    );

    // 8. 基本面与风险
    const tagTd = tr.insertCell();
    tagTd.className = "left";
    if (r.fund_tags && r.fund_tags.length) {
      r.fund_tags.forEach((t, idx) => {
        if (idx > 0) tagTd.append(" ");
        tagTd.append(el("span", "badge tone-info", t));
      });
    } else {
      tagTd.append(el("span", "muted", "—"));
    }
    if (r.risk_flags && r.risk_flags !== "—") {
      tagTd.append(el("span", "cell-sub down", `风险: ${r.risk_flags}`));
    }
    return tr;
  });
  byId("tb-rows").replaceChildren(...rows);
}

// ── 13. Daily Four-Red First-Day Scanner (4RED / hc4_P1) ──────────────────────

function fourRedTierTone(tier) {
  if (tier === "四红首日·P0通过") return "tone-up";
  if (tier === "四红首日·放量待核") return "tone-warn";
  return "tone-info";
}

function renderFourRed() {
  const sec = byId("sec-four-red");
  const fr = snapshot.four_red;
  if (!fr || !sec) {
    if (sec) sec.hidden = true;
    return;
  }
  sec.hidden = false;

  const s = fr.summary || {};
  const source = fr.items || [];
  const hasPool = Boolean(localQmtPool && localQmtPool.codes.size > 0);
  const blindspotTotal = hasPool ? source.filter((r) => !localQmtPool.codes.has(r.ts_code)).length : 0;

  byId("fr-summary").textContent =
    `日成交≥${s.min_amount_yi ?? 2}亿样本 ${fmtInt.format(s.scanned_liquid ?? 0)} 只 · 当日四红 ${fmtInt.format(s.all4_count ?? 0)} 只 · 四红首日 ${fmtInt.format(s.first_day_count ?? source.length)} 只` +
    (hasPool ? ` · QMT 池外盲区 ${blindspotTotal} 只` : "");

  const frQmtStatus = byId("fr-qmt-status");
  const frBlindWrap = byId("fr-blindspot-wrap");
  if (hasPool) {
    frQmtStatus.textContent = `已载入本机池（${localQmtPool.codes.size} 只）· 四红首日池外盲区 ${blindspotTotal} / ${source.length} 只`;
    frBlindWrap.hidden = false;
  } else {
    frQmtStatus.textContent = "未导入 QMT 池（纯本机解析，绝不上传）";
    frBlindWrap.hidden = true;
    state.frBlindspotOnly = false;
    byId("fr-blindspot-only").checked = false;
  }

  const kpiDefs = [
    ["全市场当日四红", s.all4_count ?? 0, false],
    ["四红首日总数", s.first_day_count ?? source.length, false],
    ["放量达标(VR5≥1.5)", s.v15_count ?? 0, true],
    ["日线P0通过(终选)", s.p0_pass_count ?? 0, true],
  ];
  byId("fr-kpis").replaceChildren(...kpiDefs.map(([lbl, val, hi]) => {
    const box = el("div", "kpi-mini");
    box.append(el("span", "", lbl), el("strong", hi && val > 0 ? "up" : "", fmtInt.format(val)));
    return box;
  }));

  const topInds = (s.top_industries || []).map((t) => {
    const chip = el("span", "watch-item");
    chip.append(el("strong", "", t.name), ` ${t.count}只`);
    return chip;
  });
  const indBox = byId("fr-top-industries");
  indBox.hidden = topInds.length === 0;
  indBox.replaceChildren(el("span", "muted", "四红首日集中行业："), ...topInds);

  const query = state.frQuery.trim().toLowerCase();
  const filtered = source.filter((r) => {
    if (state.frTier === "p0" && r.tier !== "四红首日·P0通过") return false;
    if (state.frTier === "v15" && !r.vol_ok) return false;
    if (state.frTier === "lowvol" && r.vol_ok) return false;
    if (state.frMv !== "all" && r.mv_tier !== state.frMv) return false;
    if (hasPool && state.frBlindspotOnly && localQmtPool.codes.has(r.ts_code)) return false;
    if (query) {
      const hay = `${r.name} ${r.ts_code} ${r.industry || ""} ${r.tier || ""} ${r.p0_reasons || ""} ${leaderNote(r.ts_code)} ${(r.fund_tags || []).join(" ")}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    if (state.frSort === "vr5") return numOrNegInf(b.vr5) - numOrNegInf(a.vr5);
    if (state.frSort === "brk") return numOrNegInf(b.break_pct) - numOrNegInf(a.break_pct);
    if (state.frSort === "atr") return (a.d_atr_pos ?? 99) - (b.d_atr_pos ?? 99);
    if (state.frSort === "mv") return numOrNegInf(b.circ_mv_yi) - numOrNegInf(a.circ_mv_yi);
    return (a.tier_rank || 9) - (b.tier_rank || 9) || (b.score || 0) - (a.score || 0) || numOrNegInf(b.vr5) - numOrNegInf(a.vr5);
  });

  lastFilteredFourRed = sorted;

  const defaultLimit = 30;
  const visible = query || state.frShowAll ? sorted : sorted.slice(0, defaultLimit);
  renderTableFooter(
    "fr-footer",
    visible.length,
    sorted.length,
    source.length,
    "只四红首日股",
    state.frShowAll,
    Boolean(query),
    () => {
      state.frShowAll = !state.frShowAll;
      renderFourRed();
    },
    defaultLimit,
  );

  if (!visible.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "当前筛选条件下无符合的四红首日标的");
    td.colSpan = 8;
    tr.append(td);
    byId("fr-rows").replaceChildren(tr);
    return;
  }

  const rows = visible.map((r) => {
    const tr = el("tr");

    // 1. 股票 / 行业 / 市值 + QMT 池外盲区
    const nameTd = tr.insertCell();
    nameTd.append(el("strong", "", r.name));
    if (hasPool) {
      const inPool = localQmtPool.codes.has(r.ts_code);
      nameTd.append(" ", el("span", `badge ${inPool ? "tone-neutral" : "tone-warn"}`, inPool ? "已在QMT" : "池外盲区"));
    }
    const mvTxt = r.circ_mv_yi !== null && r.circ_mv_yi !== undefined ? ` · 流值${fmtInt.format(r.circ_mv_yi)}亿` : "";
    nameTd.append(el("span", "cell-sub", `${r.ts_code}${r.industry ? ` · ${r.industry}` : ""} (${r.style || "—"})${mvTxt}`));
    appendLeaderNote(nameTd, r.ts_code);

    // 2. 四红状态 / 评分
    const tierTd = tr.insertCell();
    tierTd.className = "left";
    tierTd.append(
      el("span", `badge ${fourRedTierTone(r.tier)}`, r.tier),
      " ",
      el("strong", "", `${fmt1.format(r.score || 0)}分`),
    );
    if (r.tq_cross) {
      tierTd.append(el("span", "cell-sub", "★ 企业套保同日翻红"));
    }

    // 3. 统一执行动作
    const actTd = tr.insertCell();
    actTd.className = "left";
    actTd.append(el("span", r.gate_override ? "badge tone-warn" : "", r.exec_action || "—"));
    if (r.gate_override && r.native_action) {
      actTd.append(el("span", "cell-sub", `原技术: ${r.native_action}`));
    }

    // 4. 价格 / 当日 / 跳空
    const pxTd = tr.insertCell();
    pxTd.append(
      el("strong", changeClass(r.pct_chg || 0), `${fmt2.format(r.close)} (${signedPct(r.pct_chg)})`),
      el("span", "cell-sub", `高开 ${signedPct(r.d_gap_open, 1)} · 上影 ${fmt1.format(r.upper_shadow ?? 0)}%`),
    );

    // 5. 5日量比 / 成交
    const vrTd = tr.insertCell();
    vrTd.append(
      el("strong", r.vol_ok ? "up" : "", r.vr5 !== null && r.vr5 !== undefined ? `${fmt2.format(r.vr5)}x` : "—"),
      el("span", "cell-sub", `成交 ${fmt1.format(r.amount_yi)}亿`),
    );

    // 6. 破台幅度 / 动量
    const brkTd = tr.insertCell();
    brkTd.append(
      el("span", changeClass(r.break_pct || 0), signedPct(r.break_pct, 2)),
      el("span", "cell-sub", `平台 ${r.tq_hh ?? "—"} · 动量 ${fmt1.format(r.mom ?? 0)}`),
    );

    // 7. 日线ATR13 / 开盘ATR
    const atrTd = tr.insertCell();
    atrTd.append(
      el("span", (r.d_atr_pos ?? 0) > 2.2 ? "down" : "", r.d_atr_pos !== null && r.d_atr_pos !== undefined ? `${fmt2.format(r.d_atr_pos)} ATR` : "—"),
      el("span", "cell-sub", `开盘 ${r.open_atr_pos !== null && r.open_atr_pos !== undefined ? fmt2.format(r.open_atr_pos) : "—"} ATR`),
    );

    // 8. 日线P0诊断 & 主力
    const p0Td = tr.insertCell();
    p0Td.className = "left";
    p0Td.append(el("span", `badge ${r.p0_pass ? "tone-down" : "tone-warn"}`, r.p0_reasons || "—"));
    if (r.fund_tags && r.fund_tags.length) {
      r.fund_tags.forEach((t) => {
        if (t !== "套保首翻红") p0Td.append(" ", el("span", "badge tone-info", t));
      });
    }
    p0Td.append(el("span", "cell-sub", `当日主力 ${signedNum(r.inflow_yi, 2, "亿")} · 5日 ${signedNum(r.d5_inflow_yi, 2, "亿")}`));
    return tr;
  });
  byId("fr-rows").replaceChildren(...rows);
}

// ── Master Render & Data Fetch ────────────────────────────────────────────────

function renderPeerLookup() {
  if (!snapshot) return;
  const rows = snapshot.peer_review;
  const target = byId("peer-answer");
  const query = byId("peer-query").value.trim().toUpperCase();
  target.replaceChildren();
  if (!rows) {
    target.textContent = "此快照缺少同行数据，请刷新后重试。";
    return;
  }
  if (!query) {
    target.textContent = "可查 " + fmtInt.format(Object.keys(rows).length) + " 只。按 Tushare 基础行业统计，剔除自身、ST 和无有效成交的股票。";
    return;
  }
  const matches = Object.entries(rows).filter(([code, r]) =>
    code.startsWith(query) || r.name.toUpperCase().includes(query));
  if (!matches.length) {
    target.textContent = "该快照没有匹配项。请检查代码、名称和交易状态，缺数据不能当作零上涨。";
    return;
  }
  for (const [code, r] of matches.slice(0, 5)) {
    const item = el("div", "peer-item");
    item.append(el("strong", "", r.name + " · " + code.slice(0, 6)));
    const breadth = r.peers >= 4 ? fmt1.format(100 * r.peer_up / r.peers) + "%" : "样本不足 4 只";
    item.append(el("span", "", (r.industry || "行业未标注") + "　其他 " + r.peers + " 只中 " + r.peer_up + " 只上涨 · " + breadth));
    const pick = snapshot.candidates?.items?.find(c => c.ts_code === code);
    const details = pick ? [pick.tier, pick.exec_action, pick.risk_flags].filter(x => x && x !== "—").join(" · ") : "未列入本日候选";
    item.append(el("span", "peer-note", details));
    appendLeaderNote(item, code);
    target.append(item);
  }
  if (matches.length > 5) target.append(el("div", "", "另有 " + (matches.length-5) + " 只，请继续输入。"));
}

byId("peer-query").addEventListener("input", renderPeerLookup);

function renderConfluence() {
  const sec = byId("sec-confluence");
  const cf = snapshot.confluence;
  if (!cf || !sec) {
    if (sec) sec.hidden = true;
    return;
  }
  sec.hidden = false;

  const mkt = cf.market || {};
  const secData = cf.sectors || {};
  const stkData = cf.stocks || {};
  const secSum = secData.summary || {};
  const stkSum = stkData.summary || {};

  byId("cf-summary").textContent =
    `市场 ${mkt.label || "—"} (${signedNum(mkt.score, 0)}) · 行业4柱满贯 ${secSum.tier4_count ?? 0} 个 · ` +
    `个股5柱满贯 ${stkSum.tier5_count ?? 0} 只 / 回踩共振 ${stkSum.pullback_count ?? 0} 只（≥${stkSum.inst_liq_threshold_yi ?? 5}亿）`;

  // ── Block 1: Market 3-Dimension Confluence ──
  const mBadge = byId("cf-mkt-badge");
  mBadge.textContent = mkt.label || "—";
  mBadge.className = `badge badge-lg tone-${mkt.tone || "neutral"}`;
  byId("cf-mkt-score").textContent = `三方一致分 ${signedNum(mkt.score, 0)} / ±3`;
  const mMode = byId("cf-mkt-mode");
  mMode.textContent = mkt.a4_label || "—";
  mMode.className = `badge ${mkt.a4_weak ? "tone-warn" : "tone-up"}`;
  byId("cf-mkt-action").textContent = mkt.action || "—";
  byId("cf-mkt-evidence").textContent = mkt.evidence || "";
  const guideEl = byId("cf-pool-guide");
  if (guideEl) {
    if (mkt.pool_guide) {
      guideEl.textContent = mkt.pool_guide;
      guideEl.className = `cf-pool-guide ${mkt.hard_gate_blocked ? "tone-block" : ""}`;
      guideEl.hidden = false;
    } else {
      guideEl.hidden = true;
    }
  }

  const dimCards = (mkt.dimensions || []).map((d) => {
    const card = el("div", "cf-dim-card");
    const top = el("div", "cf-dim-top");
    const voteTone = d.vote > 0 ? "tone-up" : (d.vote < 0 ? "tone-down" : "tone-warn");
    top.append(
      el("span", "", d.name || ""),
      el("span", `badge ${voteTone}`, `${d.state || "—"} (${d.vote > 0 ? "+1" : d.vote})`),
    );
    const link = el("a", "cf-dim-link", "去看板核对 ↓");
    link.href = d.link || "#sec-control";
    card.append(top, el("div", "cf-dim-detail", d.detail || "—"), link);
    return card;
  });
  byId("cf-mkt-dims").replaceChildren(...dimCards);

  const ctx = mkt.context || {};
  const ctxPills = [
    `全A站MA20: ${ctx.stock_above_ma20_pct !== null && ctx.stock_above_ma20_pct !== undefined ? `${fmt1.format(ctx.stock_above_ma20_pct)}%` : "—"}`,
    `NHNL250: ${ctx.nhnl_state || "—"} (${ctx.nhnl_250 !== null && ctx.nhnl_250 !== undefined ? signedNum(ctx.nhnl_250, 0) : "—"})`,
    `总控: ${ctx.control_regime || "—"} (分 ${ctx.control_score ?? "—"} · 仓限 ${ctx.max_exposure_pct ?? "—"}%)`,
    `风格雷达: ${ctx.style_judgement || "—"}`,
    `两融高危: ${ctx.margin_risk_count ?? "—"} 只`,
  ];
  byId("cf-mkt-context").replaceChildren(...ctxPills.map((t) => el("span", "cf-context-pill", t)));

  // ── Block 2: Industry 4-Pillar Confluence ──
  const allSectors = secData.items || [];
  // Auto-fallback to 3~4 pillars if 4/4 is empty on initial default
  if (state.cfSecTier === "tier4" && (secSum.tier4_count ?? 0) === 0 && (secSum.tier3_count ?? 0) > 0) {
    state.cfSecTier = "tier34";
    const btns = [...document.querySelectorAll("[data-cf-sec-tier]")];
    const targetBtn = btns.find((b) => b.dataset.cfSecTier === "tier34");
    if (targetBtn) setPressed(btns, targetBtn);
  }
  byId("cf-sec-summary").textContent =
    `有效东财行业(≥5股) ${secSum.total_industries ?? 0} 个 · 4柱满贯 ${secSum.tier4_count ?? 0} · 3柱准一致 ${secSum.tier3_count ?? 0}`;

  const secQ = state.cfSecQuery.trim().toLowerCase();
  const filtSecs = allSectors.filter((r) => {
    if (state.cfSecTier === "tier4" && r.score !== 4) return false;
    if (state.cfSecTier === "tier34" && !(r.score >= 3 && r.pillars?.p3_not_hot)) return false;
    if (state.cfSecHighEl && !r.high_elasticity) return false;
    if (state.cfSecLowVol && r.high_elasticity) return false;
    if (secQ) {
      const cores = (r.core_stocks || []).map((s) => `${s.name} ${s.ts_code}`).join(" ");
      const hay = `${r.name} ${r.ts_code} ${r.tier} ${r.val_tag || ""} ${r.elasticity_tag || ""} ${cores}`.toLowerCase();
      if (!hay.includes(secQ)) return false;
    }
    return true;
  });

  const secLimit = 15;
  const visSecs = secQ || state.cfSecShowAll ? filtSecs : filtSecs.slice(0, secLimit);
  renderTableFooter(
    "cf-sec-footer",
    visSecs.length,
    filtSecs.length,
    allSectors.length,
    "个一致行业",
    state.cfSecShowAll,
    Boolean(secQ),
    () => {
      state.cfSecShowAll = !state.cfSecShowAll;
      renderConfluence();
    },
    secLimit,
  );

  if (!visSecs.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "当前筛选条件下暂无符合的 4 维一致行业（可切换至「3~4柱一致」或取消高弹性勾选）");
    td.colSpan = 7;
    tr.append(td);
    byId("cf-sec-rows").replaceChildren(tr);
  } else {
    const secTrs = visSecs.map((r) => {
      const tr = el("tr");
      const nameTd = tr.insertCell();
      nameTd.append(el("strong", "", r.name));
      if (r.val_tag) {
        nameTd.append(" ", el("span", `badge tone-${r.val_tone || "neutral"}`, r.val_tag));
      }
      nameTd.append(el("span", "cell-sub", `${r.ts_code} · 今日 ${signedPct(r.pct_today)} · 20日 ${signedPct(r.ret20, 1)}`));

      const pilTd = tr.insertCell();
      pilTd.className = "left";
      const tierTone = r.score === 4 ? "tone-up" : (r.pillars?.p3_not_hot ? "tone-info" : "tone-warn");
      pilTd.append(el("span", `badge ${tierTone}`, r.tier), " ");
      const pWrap = el("span", "cf-pillars");
      const pDefs = [
        ["p1_mom", "动", mkt.a4_weak ? "跌日抗跌超额前25%" : "20D夏普前15%"],
        ["p2_vol_trend", "稳", mkt.a4_weak ? "20日波动率低35%分位" : "MA20≥MA60且资金不失血"],
        ["p3_not_hot", "非热", mkt.a4_weak ? "距MA20≤2.5%防追高" : "距MA20≤6%未过热"],
        ["p4_bottom_up", "底", "自下而上多头成分占比前25%"],
      ];
      pDefs.forEach(([k, lbl, tip]) => {
        const ok = Boolean(r.pillars?.[k]);
        const cls = ok ? "cf-p on" : (k === "p3_not_hot" ? "cf-p hot-fail" : "cf-p");
        const pill = el("span", cls, lbl);
        pill.title = `${tip}: ${ok ? "通过" : "未通过"}`;
        pWrap.append(pill);
      });
      pilTd.append(pWrap);

      const momTd = tr.insertCell();
      momTd.append(
        el("strong", changeClass(r.down_ex20 || 0), `跌超 ${signedPct(r.down_ex20)}`),
        el("span", "cell-sub", `夏普 ${r.sharpe20 !== null && r.sharpe20 !== undefined ? fmt2.format(r.sharpe20) : "—"}`),
      );

      const volTd = tr.insertCell();
      volTd.append(
        el("span", "", `波动 ${r.std20 !== null && r.std20 !== undefined ? `${fmt2.format(r.std20)}%` : "—"}`),
        el("span", "cell-sub", `距MA20 ${signedPct(r.dist_ma20, 1)}`),
      );

      const buTd = tr.insertCell();
      buTd.append(
        el("strong", (r.bull_breadth_pct || 0) >= 10 ? "up" : "", r.bull_breadth_pct !== null && r.bull_breadth_pct !== undefined ? `${fmt1.format(r.bull_breadth_pct)}%` : "—"),
        el("span", "cell-sub", `多头 ${r.bull_count ?? 0} / ${r.member_count ?? 0} 股`),
      );

      const elTd = tr.insertCell();
      elTd.append(
        el("span", `badge ${r.high_elasticity ? "tone-info" : "tone-neutral"}`, r.elasticity_tag || "—"),
        el("span", "cell-sub", `份额5/60 ${r.share_5_60 !== null && r.share_5_60 !== undefined ? `${fmt2.format(r.share_5_60)}x` : "—"}`),
      );

      const coreTd = tr.insertCell();
      coreTd.className = "left";
      const cores = (r.core_stocks || []).slice(0, 3);
      if (cores.length) {
        cores.forEach((cs) => {
          const chip = el("span", `chip ${cs.qmt_ok ? "tone-info" : "tone-neutral"}`, `${cs.name} 20日${signedPct(cs.ret20, 1)}`);
          chip.title = `${cs.ts_code} ${cs.name} | 当日 ${signedPct(cs.pct_chg, 2)} | 20日累计 ${signedPct(cs.ret20, 2)} | ATR13% ${fmt2.format(cs.atr13_pct)}% | 20日均额 ${fmt1.format(cs.amt20_yi)}亿`;
          coreTd.append(chip, " ");
        });
      } else {
        coreTd.append(el("span", "muted", "—"));
      }
      return tr;
    });
    byId("cf-sec-rows").replaceChildren(...secTrs);
  }

  // ── Block 2b: Consensus Avoid (Blackhole + Overheat/Crowded boards) ──
  const avoidData = cf.avoid || {};
  const bhList = avoidData.blackhole || [];
  const ohList = avoidData.overheat || [];
  const avoidWrap = byId("cf-avoid-wrap");
  if (avoidWrap) {
    if (bhList.length || ohList.length) {
      avoidWrap.hidden = false;
      const bhEl = byId("cf-avoid-blackhole");
      if (bhList.length) {
        bhEl.replaceChildren(...bhList.map((b) => {
          const pill = el("span", "cf-avoid-pill danger");
          const stageTxt = b.theme_stage ? `·${b.theme_stage}` : "";
          const buTxt = b.member_count ? ` · 多头${b.bull_count}/${b.member_count}` : "";
          pill.textContent = `[${b.kind}]${b.name} 20日${signedPct(b.ret20, 1)} · 资金${fmt2.format(b.share_5_60)}x${stageTxt}`;
          pill.title = `${b.ts_code} ${b.name} | 5日 ${signedPct(b.ret5, 1)} | 20日 ${signedPct(b.ret20, 1)} | 跌日超额 ${signedPct(b.down_ex20, 2)} | 资金5/60 ${fmt2.format(b.share_5_60)}x${buTxt}`;
          return pill;
        }));
      } else {
        bhEl.replaceChildren(el("span", "muted", "当前无满足全条件失血黑洞板块"));
      }
      const ohEl = byId("cf-avoid-overheat");
      if (ohList.length) {
        ohEl.replaceChildren(...ohList.map((b) => {
          const pill = el("span", "cf-avoid-pill warn");
          pill.textContent = `[${b.kind}]${b.name} 20日${signedPct(b.ret20, 1)} · 乖离${signedPct(b.dist_ma20, 1)} (${b.risk_note})`;
          pill.title = `${b.ts_code} ${b.name} | 20日 ${signedPct(b.ret20, 1)} | 距MA20 ${signedPct(b.dist_ma20, 1)} | 资金5/60 ${b.share_5_60 !== null && b.share_5_60 !== undefined ? `${fmt2.format(b.share_5_60)}x` : "—"}`;
          return pill;
        }));
      } else {
        ohEl.replaceChildren(el("span", "muted", "当前无明显过热/拥挤追高板块"));
      }
    } else {
      avoidWrap.hidden = true;
    }
  }

  // ── Block 3: Stock 5-Pillar Pure-Daily Confluence ──
  const allStocks = stkData.items || [];
  const hasPool = Boolean(localQmtPool && localQmtPool.codes.size > 0);
  const instStocks = allStocks.filter((r) => r.inst_liq);
  const blindspotTotal = hasPool ? instStocks.filter((r) => !localQmtPool.codes.has(r.ts_code)).length : 0;

  byId("cf-stk-summary").textContent =
    `日成交≥2亿扫描 ${fmtInt.format(stkSum.scanned_liquid ?? 0)} 股 · 精选 ${stkSum.total ?? allStocks.length} 只` +
    (hasPool ? ` · 高流动QMT池外盲区 ${blindspotTotal} / ${instStocks.length} 只` : "");

  const qStatus = byId("cf-qmt-status");
  const blindWrap = byId("cf-blindspot-wrap");
  if (hasPool) {
    qStatus.textContent = `已载入本机池（${localQmtPool.codes.size} 只）· 高流动一致盲区 ${blindspotTotal} / ${instStocks.length} 只`;
    blindWrap.hidden = false;
  } else {
    qStatus.textContent = "未导入 QMT 池（纯本机解析，绝不上传）";
    blindWrap.hidden = true;
    state.cfBlindspotOnly = false;
    const cb = byId("cf-blindspot-only");
    if (cb) cb.checked = false;
  }

  const stkKpiDefs = [
    ["5柱满贯 (≥5亿)", stkSum.tier5_count ?? 0, true],
    ["4~5柱回踩/蓄势 (≥5亿)", stkSum.pullback_count ?? 0, true],
    ["4柱强一致 (≥5亿)", stkSum.tier4_count ?? 0, false],
    ["中小盘一致 (2~5亿)", stkSum.small_liq_count ?? 0, false],
  ];
  byId("cf-stk-kpis").replaceChildren(...stkKpiDefs.map(([lbl, val, hi]) => {
    const box = el("div", "kpi-mini");
    box.append(el("span", "", lbl), el("strong", hi && val > 0 ? "up" : "", fmtInt.format(val)));
    return box;
  }));

  const topInds = (stkSum.top_industries || []).map((t) => {
    const chip = el("span", "watch-item");
    chip.append(el("strong", "", t.name), ` ${t.count}只`);
    return chip;
  });
  const indBox = byId("cf-top-industries");
  indBox.hidden = topInds.length === 0;
  indBox.replaceChildren(el("span", "muted", "高流动一致股集中行业："), ...topInds);

  const stkQ = state.cfStkQuery.trim().toLowerCase();
  const filtStocks = allStocks.filter((r) => {
    if (state.cfStkTier === "inst" && !r.inst_liq) return false;
    if (state.cfStkTier === "tier5" && r.tier !== "5柱满贯") return false;
    if (state.cfStkTier === "pullback" && !(r.inst_liq && (r.pb18 || r.plat18))) return false;
    if (state.cfNoMarginRisk && r.margin_risk) return false;
    if (state.cfNoFadeRisk && r.fade_risk) return false;
    if (hasPool && state.cfBlindspotOnly && localQmtPool.codes.has(r.ts_code)) return false;
    if (stkQ) {
      const hay = `${r.name} ${r.ts_code} ${r.industry || ""} ${r.tier} ${(r.tags || []).join(" ")} ${r.margin_risk || ""} ${leaderNote(r.ts_code)}`.toLowerCase();
      if (!hay.includes(stkQ)) return false;
    }
    return true;
  });

  lastFilteredConfluence = filtStocks;

  const stkLimit = 25;
  const visStocks = stkQ || state.cfStkShowAll ? filtStocks : filtStocks.slice(0, stkLimit);
  renderTableFooter(
    "cf-stk-footer",
    visStocks.length,
    filtStocks.length,
    allStocks.length,
    "只多方一致股",
    state.cfStkShowAll,
    Boolean(stkQ),
    () => {
      state.cfStkShowAll = !state.cfStkShowAll;
      renderConfluence();
    },
    stkLimit,
  );

  if (!visStocks.length) {
    const tr = el("tr");
    const td = el("td", "left muted", "当前筛选条件下暂无符合的多方一致标的（可切换分档或取消池外盲区勾选）");
    td.colSpan = 7;
    tr.append(td);
    byId("cf-stk-rows").replaceChildren(tr);
  } else {
    const stkTrs = visStocks.map((r) => {
      const tr = el("tr");

      // 1. Stock + QMT blindspot badge + industry
      const nameTd = tr.insertCell();
      nameTd.append(el("strong", "", r.name));
      if (hasPool) {
        const inPool = localQmtPool.codes.has(r.ts_code);
        nameTd.append(" ", el("span", `badge ${inPool ? "tone-neutral" : "tone-warn"}`, inPool ? "已在QMT" : "池外盲区"));
      }
      nameTd.append(el("span", "cell-sub", `${r.ts_code}${r.industry ? ` · ${r.industry}` : ""}`));
      appendLeaderNote(nameTd, r.ts_code);

      // 2. Tier + 5 pillar badges
      const tierTd = tr.insertCell();
      tierTd.className = "left";
      const tTone = r.tier === "5柱满贯" ? "tone-up" : (r.tier === "4~5柱回踩" ? "tone-info" : (r.tier === "4柱强一致" ? "tone-warn" : "tone-neutral"));
      tierTd.append(el("span", `badge ${tTone}`, r.tier), " ");
      const pWrap = el("span", "cf-pillars");
      const pDefs = [
        ["p1_sector", "行", "所属行业通过牛熊一致筛选"],
        ["p2_structure", "构", "前复权MA20>60>120上行且非过热"],
        ["p3_resil", "韧", "近20日双抗跌>=5次 或 RS60>=+15pp"],
        ["p4_ma_nest", "均", "MA5>=MA10>MA20>MA60多周期嵌套"],
        ["p5_vol_fit", "波", mkt.a4_weak ? "熊低波(ATR低45%分位且振幅收敛)" : "牛高波(ATR高55%分位且阳阴量比>=1)"],
      ];
      pDefs.forEach(([k, lbl, tip]) => {
        const ok = Boolean(r.pillars?.[k]);
        const pill = el("span", ok ? "cf-p on" : "cf-p", lbl);
        pill.title = `${tip}: ${ok ? "通过" : "未通过"}`;
        pWrap.append(pill);
      });
      tierTd.append(pWrap);

      // 3. Price / Pct / Amt20 (+ intraday fade warning if >=2.5%)
      const pxTd = tr.insertCell();
      pxTd.append(
        el("strong", changeClass(r.pct_chg || 0), `${fmt2.format(r.close)} (${signedPct(r.pct_chg)})`),
        el(
          "span",
          "cell-sub",
          `20日均额 ${fmt1.format(r.amt20_yi)}亿 · 今日 ${fmt1.format(r.amount_yi)}亿` +
          (r.fade_1d_pct >= 2.5 ? ` · 回落${fmt1.format(r.fade_1d_pct)}%` : ""),
        ),
      );

      // 4. Dist MA20 / VR20
      const maTd = tr.insertCell();
      maTd.append(
        el("span", "", `距MA20 ${signedPct(r.dist_ma20, 1)}`),
        el("span", "cell-sub", `量比 ${r.vr20 !== null && r.vr20 !== undefined ? `${fmt2.format(r.vr20)}x` : "—"} · 距MA5 ${signedPct(r.dist_ma5, 1)}`),
      );

      // 5. Resilience / RS60 / ATR13%
      const rsTd = tr.insertCell();
      rsTd.append(
        el("span", "", `抗跌 ${r.dn_hits ?? 0}次 · RS60 ${signedNum(r.rs60, 1, "pp")}`),
        el("span", "cell-sub", `ATR13 ${fmt2.format(r.atr13_pct)}% (分位${fmtInt.format(r.atr_pct_rank ?? 0)}%)`),
      );

      // 6. Cross-module intersection tags
      const tagTd = tr.insertCell();
      tagTd.className = "left";
      if (r.margin_risk) {
        tagTd.append(el("span", "badge tone-down", `两融${r.margin_risk}`), " ");
      }
      const tags = r.tags || [];
      if (tags.length) {
        tags.forEach((tg) => {
          const tt = tg.includes("高估") ? "tone-warn" : (tg.includes("回踩") || tg.includes("四红") || tg.includes("双低") || tg.includes("FCF") ? "tone-up" : "tone-info");
          tagTd.append(el("span", `badge ${tt}`, tg), " ");
        });
      } else if (!r.margin_risk) {
        tagTd.append(el("span", "muted", "—"));
      }

      // 7. Execution hint
      const exTd = tr.insertCell();
      exTd.className = "left";
      exTd.append(el("span", (r.margin_risk || r.fade_risk) ? "badge tone-warn" : "cell-sub", r.exec_note || "—"));

      return tr;
    });
    byId("cf-stk-rows").replaceChildren(...stkTrs);
  }

  // Hot stock anti-chasing trap strip
  const traps = avoidData.hot_stock_traps || [];
  const trapWrap = byId("cf-hot-traps-wrap");
  if (trapWrap) {
    if (traps.length) {
      trapWrap.hidden = false;
      byId("cf-hot-traps").replaceChildren(...traps.map((t) => {
        const pill = el("span", "cf-avoid-pill warn");
        pill.textContent = `${t.name}(${t.ts_code.slice(0, 6)}) 20日${signedPct(t.ret20, 0)} · 乖离${signedPct(t.dist_ma20, 1)} · 回落${fmt1.format(t.fade_1d_pct)}% [${t.trap_label}]`;
        pill.title = `${t.ts_code} ${t.name} (${t.industry || "—"}) | 来源: ${(t.sources || []).join("、")} | ATR13% ${fmt1.format(t.atr13_pct)}%`;
        return pill;
      }));
    } else {
      trapWrap.hidden = true;
    }
  }

  // Methodology honest notes
  const meth = cf.methodology || {};
  const mList = [meth.market_6y, meth.sector_4p, meth.stock_5p, meth.avoid_fade].filter(Boolean);
  byId("cf-method-list").replaceChildren(...mList.map((txt) => el("li", "", txt)));
}

function render() {
  fillDate("top-date", snapshot.trade_date);
  fillDate("market-date", snapshot.trade_date);
  const dl = byId("download-excel");
  if (dl && snapshot.trade_date) {
    dl.download = `A股盘后汇总_${snapshot.trade_date.replaceAll("-", "")}.xlsx`;
  }
  renderDailyLeaders();
  renderControl();
  renderConfluence();
  renderPeerLookup();
  renderStyleRadar();
  renderIndices();
  renderMarketCards();
  renderMarketChart();
  renderBreadthMargin();
  renderEmotion();
  renderMainThemeRadar();
  renderBoards();
  populateThemeAxes();
  renderThemes();
  renderCandidates();
  renderResilience();
  renderTrendBreakout();
  refreshPriceScan();
  renderFourRed();
  renderEtf();
  renderValuation();
  renderEarnings();
  window.renderReviewTables(snapshot);
}

// Wire controls
const metricBtns = [...document.querySelectorAll("[data-metric]")];
metricBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.metric = btn.dataset.metric;
  setPressed(metricBtns, btn);
  if (snapshot) renderMarketChart();
}));

const mtrTabBtns = [...document.querySelectorAll("[data-mtr-tab]")];
mtrTabBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.mtrTab = btn.dataset.mtrTab;
  state.mtrShowAll = false;
  setPressed(mtrTabBtns, btn);
  if (snapshot) renderMainThemeRadar();
}));

const mtrKindBtns = [...document.querySelectorAll("[data-mtr-kind]")];
mtrKindBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.mtrKind = btn.dataset.mtrKind;
  state.mtrShowAll = false;
  setPressed(mtrKindBtns, btn);
  if (snapshot) renderMainThemeRadar();
}));

byId("mtr-high-el-only")?.addEventListener("change", (e) => {
  state.mtrHighElOnly = e.target.checked;
  state.mtrShowAll = false;
  if (snapshot) renderMainThemeRadar();
});
byId("mtr-no-bleed")?.addEventListener("change", (e) => {
  state.mtrNoBleed = e.target.checked;
  state.mtrShowAll = false;
  if (snapshot) renderMainThemeRadar();
});
byId("mtr-search")?.addEventListener("input", (e) => {
  state.mtrQuery = e.target.value;
  if (snapshot) renderMainThemeRadar();
});

const catBtns = [...document.querySelectorAll("[data-category]")];
catBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.boardCategory = btn.dataset.category;
  state.boardShowAll = false;
  setPressed(catBtns, btn);
  if (snapshot) renderBoards();
}));

const boardSortBtns = [...document.querySelectorAll("[data-board-sort]")];
boardSortBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.boardSort = btn.dataset.boardSort;
  setPressed(boardSortBtns, btn);
  if (snapshot) renderBoards();
}));

byId("board-star-only").addEventListener("change", (e) => {
  state.boardStarOnly = e.target.checked;
  if (snapshot) renderBoards();
});
byId("board-search").addEventListener("input", (e) => {
  state.boardQuery = e.target.value;
  if (snapshot) renderBoards();
});

const themeTierBtns = [...document.querySelectorAll("[data-theme-tier]")];
themeTierBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.themeTier = btn.dataset.themeTier;
  state.themeShowAll = false;
  setPressed(themeTierBtns, btn);
  if (snapshot) renderThemes();
}));

const themeSortBtns = [...document.querySelectorAll("[data-theme-sort]")];
themeSortBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.themeSort = btn.dataset.themeSort;
  setPressed(themeSortBtns, btn);
  if (snapshot) renderThemes();
}));

byId("theme-axis-filter").addEventListener("change", (e) => {
  state.themeAxis = e.target.value;
  if (snapshot) renderThemes();
});
byId("theme-search").addEventListener("input", (e) => {
  state.themeQuery = e.target.value;
  if (snapshot) renderThemes();
});

const candTierBtns = [...document.querySelectorAll("[data-cand-tier]")];
candTierBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.candTier = btn.dataset.candTier;
  state.candShowAll = false;
  setPressed(candTierBtns, btn);
  if (snapshot) renderCandidates();
}));

const candSortBtns = [...document.querySelectorAll("[data-cand-sort]")];
candSortBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.candSort = btn.dataset.candSort;
  setPressed(candSortBtns, btn);
  if (snapshot) renderCandidates();
}));

byId("cand-lhb-only").addEventListener("change", (e) => {
  state.candLhbOnly = e.target.checked;
  if (snapshot) renderCandidates();
});
byId("cand-goldman-only").addEventListener("change", (e) => {
  state.candGoldmanOnly = e.target.checked;
  if (snapshot) renderCandidates();
});
byId("cand-search").addEventListener("input", (e) => {
  state.candQuery = e.target.value;
  if (snapshot) renderCandidates();
});

const etfStyleBtns = [...document.querySelectorAll("[data-etf-style]")];
etfStyleBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.etfStyle = btn.dataset.etfStyle;
  setPressed(etfStyleBtns, btn);
  if (snapshot) renderEtf();
}));

const etfSortBtns = [...document.querySelectorAll("[data-etf-sort]")];
etfSortBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.etfSort = btn.dataset.etfSort;
  setPressed(etfSortBtns, btn);
  if (snapshot) renderEtf();
}));

byId("etf-search").addEventListener("input", (e) => {
  state.etfQuery = e.target.value;
  if (snapshot) renderEtf();
});

byId("ladder-strict-only").addEventListener("change", (e) => {
  state.ladderStrictOnly = e.target.checked;
  if (snapshot) renderEmotion();
});

const bmMetricBtns = [...document.querySelectorAll("[data-bm-metric]")];
bmMetricBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.bmMetric = btn.dataset.bmMetric;
  setPressed(bmMetricBtns, btn);
  if (snapshot) renderBmChart();
}));

const marginTabBtns = [...document.querySelectorAll("[data-margin-tab]")];
marginTabBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.marginTab = btn.dataset.marginTab;
  state.marginShowAll = false;
  setPressed(marginTabBtns, btn);
  if (snapshot) renderMarginTable();
}));

byId("margin-level-filter").addEventListener("change", (e) => {
  state.marginLevel = e.target.value;
  if (snapshot) renderMarginTable();
});
byId("margin-search").addEventListener("input", (e) => {
  state.marginQuery = e.target.value;
  if (snapshot) renderMarginTable();
});

const valLevelBtns = [...document.querySelectorAll("[data-val-level]")];
valLevelBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.valLevel = btn.dataset.valLevel;
  state.valShowAll = false;
  setPressed(valLevelBtns, btn);
  if (snapshot) renderValuation();
}));

const valZoneBtns = [...document.querySelectorAll("[data-val-zone]")];
valZoneBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.valZone = btn.dataset.valZone;
  state.valShowAll = false;
  setPressed(valZoneBtns, btn);
  if (snapshot) renderValuation();
}));

const valSortBtns = [...document.querySelectorAll("[data-val-sort]")];
valSortBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.valSort = btn.dataset.valSort;
  setPressed(valSortBtns, btn);
  if (snapshot) renderValuation();
}));

byId("val-search").addEventListener("input", (e) => {
  state.valQuery = e.target.value;
  if (snapshot) renderValuation();
});

const earnTabBtns = [...document.querySelectorAll("[data-earn-tab]")];
earnTabBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.earnTab = btn.dataset.earnTab;
  state.earnShowAll = false;
  setPressed(earnTabBtns, btn);
  if (snapshot) renderEarnings();
}));

const earnFilterBtns = [...document.querySelectorAll("[data-earn-filter]")];
earnFilterBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.earnFilter = btn.dataset.earnFilter;
  state.earnShowAll = false;
  setPressed(earnFilterBtns, btn);
  if (snapshot) renderEarnings();
}));

byId("earn-netcash-only").addEventListener("change", (e) => {
  state.earnNetCashOnly = e.target.checked;
  if (snapshot) renderEarnings();
});
byId("earn-search").addEventListener("input", (e) => {
  state.earnQuery = e.target.value;
  if (snapshot) renderEarnings();
});

const resFlowBtns = [...document.querySelectorAll("[data-res-flow]")];
resFlowBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.resFlow = btn.dataset.resFlow;
  state.resShowAll = false;
  setPressed(resFlowBtns, btn);
  if (snapshot) renderResilience();
}));

const resSortBtns = [...document.querySelectorAll("[data-res-sort]")];
resSortBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.resSort = btn.dataset.resSort;
  setPressed(resSortBtns, btn);
  if (snapshot) renderResilience();
}));

byId("res-search").addEventListener("input", (e) => {
  state.resQuery = e.target.value;
  if (snapshot) renderResilience();
});

const tbSigBtns = [...document.querySelectorAll("[data-tb-sig]")];
tbSigBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.tbSignal = btn.dataset.tbSig;
  state.tbShowAll = false;
  setPressed(tbSigBtns, btn);
  if (snapshot) renderTrendBreakout();
}));

const tbMvBtns = [...document.querySelectorAll("[data-tb-mv]")];
tbMvBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.tbMv = btn.dataset.tbMv;
  state.tbShowAll = false;
  setPressed(tbMvBtns, btn);
  if (snapshot) renderTrendBreakout();
}));

const tbSortBtns = [...document.querySelectorAll("[data-tb-sort]")];
tbSortBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.tbSort = btn.dataset.tbSort;
  setPressed(tbSortBtns, btn);
  if (snapshot) renderTrendBreakout();
}));

byId("tb-search").addEventListener("input", (e) => {
  state.tbQuery = e.target.value;
  if (snapshot) renderTrendBreakout();
});

byId("qmt-import-btn").addEventListener("click", () => byId("qmt-pool-file").click());
byId("qmt-pool-file").addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  try {
    const buf = await file.arrayBuffer();
    let text = "";
    try {
      text = new TextDecoder("utf-8", { fatal: true }).decode(buf);
    } catch {
      text = new TextDecoder("gb18030").decode(buf);
    }
    const codes = parseLocalQmtPoolText(text);
    if (!codes.length) {
      byId("qmt-pool-status").textContent = "未识别到 000001.SZ / 600887.SH 格式代码";
      return;
    }
    localQmtPool = { name: file.name, codes: new Set(codes), updatedAt: new Date().toISOString() };
    try {
      localStorage.setItem(QMT_POOL_STORAGE_KEY, JSON.stringify({ name: file.name, codes, updatedAt: localQmtPool.updatedAt }));
    } catch {}
    if (snapshot) {
      renderConfluence();
      renderTrendBreakout();
      renderFourRed();
    }
  } finally {
    e.target.value = "";
  }
});

byId("qmt-blindspot-only").addEventListener("change", (e) => {
  state.tbBlindspotOnly = e.target.checked;
  state.tbShowAll = false;
  if (snapshot) renderTrendBreakout();
});

byId("qmt-clear-btn").addEventListener("click", () => {
  localQmtPool = null;
  state.tbBlindspotOnly = false;
  state.frBlindspotOnly = false;
  state.cfBlindspotOnly = false;
  try { localStorage.removeItem(QMT_POOL_STORAGE_KEY); } catch {}
  if (snapshot) {
    renderConfluence();
    renderTrendBreakout();
    renderFourRed();
  }
});

byId("tb-copy-r105-pool").addEventListener("click", () => {
  copyBreakoutText(formatR105PoolText(lastFilteredBreakouts), `R10_5 股票池段 (${lastFilteredBreakouts.length} 只)`);
});

byId("tb-copy-r105-sector").addEventListener("click", () => {
  copyBreakoutText(formatR105SectorText(lastFilteredBreakouts), `R10_5 板块归属行 (${lastFilteredBreakouts.length} 只)`);
});

byId("tb-copy-bare").addEventListener("click", () => {
  const codes = [...new Set(lastFilteredBreakouts.map((r) => String(r.ts_code || "").slice(0, 6)).filter((c) => /^[0-9]{6}$/.test(c)))];
  copyBreakoutText(codes.join("\n"), `纯6位代码 (${codes.length} 只)`);
});

const frTierBtns = [...document.querySelectorAll("[data-fr-tier]")];
frTierBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.frTier = btn.dataset.frTier;
  state.frShowAll = false;
  setPressed(frTierBtns, btn);
  if (snapshot) renderFourRed();
}));

const frMvBtns = [...document.querySelectorAll("[data-fr-mv]")];
frMvBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.frMv = btn.dataset.frMv;
  state.frShowAll = false;
  setPressed(frMvBtns, btn);
  if (snapshot) renderFourRed();
}));

const frSortBtns = [...document.querySelectorAll("[data-fr-sort]")];
frSortBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.frSort = btn.dataset.frSort;
  setPressed(frSortBtns, btn);
  if (snapshot) renderFourRed();
}));

byId("fr-search").addEventListener("input", (e) => {
  state.frQuery = e.target.value;
  if (snapshot) renderFourRed();
});

byId("fr-qmt-import-btn").addEventListener("click", () => byId("qmt-pool-file").click());

byId("fr-blindspot-only").addEventListener("change", (e) => {
  state.frBlindspotOnly = e.target.checked;
  state.frShowAll = false;
  if (snapshot) renderFourRed();
});

byId("fr-copy-r105-pool").addEventListener("click", () => {
  copyBreakoutText(formatR105PoolText(lastFilteredFourRed), `R10_5 股票池段 (${lastFilteredFourRed.length} 只)`, "fr-copy-status");
});

byId("fr-copy-r105-sector").addEventListener("click", () => {
  copyBreakoutText(formatR105SectorText(lastFilteredFourRed), `R10_5 板块归属行 (${lastFilteredFourRed.length} 只)`, "fr-copy-status");
});

byId("fr-copy-bare").addEventListener("click", () => {
  const codes = [...new Set(lastFilteredFourRed.map((r) => String(r.ts_code || "").slice(0, 6)).filter((c) => /^[0-9]{6}$/.test(c)))];
  copyBreakoutText(codes.join("\n"), `纯6位代码 (${codes.length} 只)`, "fr-copy-status");
});

// Wire Multi-Source Confluence controls
const cfSecTierBtns = [...document.querySelectorAll("[data-cf-sec-tier]")];
cfSecTierBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.cfSecTier = btn.dataset.cfSecTier;
  state.cfSecShowAll = false;
  setPressed(cfSecTierBtns, btn);
  if (snapshot) renderConfluence();
}));

byId("cf-sec-high-el")?.addEventListener("change", (e) => {
  state.cfSecHighEl = e.target.checked;
  if (state.cfSecHighEl && state.cfSecLowVol) {
    state.cfSecLowVol = false;
    const lv = byId("cf-sec-low-vol");
    if (lv) lv.checked = false;
  }
  state.cfSecShowAll = false;
  if (snapshot) renderConfluence();
});

byId("cf-sec-low-vol")?.addEventListener("change", (e) => {
  state.cfSecLowVol = e.target.checked;
  if (state.cfSecLowVol && state.cfSecHighEl) {
    state.cfSecHighEl = false;
    const he = byId("cf-sec-high-el");
    if (he) he.checked = false;
  }
  state.cfSecShowAll = false;
  if (snapshot) renderConfluence();
});

byId("cf-sec-search")?.addEventListener("input", (e) => {
  state.cfSecQuery = e.target.value;
  if (snapshot) renderConfluence();
});

const cfStkTierBtns = [...document.querySelectorAll("[data-cf-stk-tier]")];
cfStkTierBtns.forEach((btn) => btn.addEventListener("click", () => {
  state.cfStkTier = btn.dataset.cfStkTier;
  state.cfStkShowAll = false;
  setPressed(cfStkTierBtns, btn);
  if (snapshot) renderConfluence();
}));

byId("cf-no-margin-risk")?.addEventListener("change", (e) => {
  state.cfNoMarginRisk = e.target.checked;
  state.cfStkShowAll = false;
  if (snapshot) renderConfluence();
});

byId("cf-no-fade-risk")?.addEventListener("change", (e) => {
  state.cfNoFadeRisk = e.target.checked;
  state.cfStkShowAll = false;
  if (snapshot) renderConfluence();
});

byId("cf-stk-search")?.addEventListener("input", (e) => {
  state.cfStkQuery = e.target.value;
  if (snapshot) renderConfluence();
});

byId("cf-qmt-import-btn")?.addEventListener("click", () => byId("qmt-pool-file").click());

byId("cf-blindspot-only")?.addEventListener("change", (e) => {
  state.cfBlindspotOnly = e.target.checked;
  state.cfStkShowAll = false;
  if (snapshot) renderConfluence();
});

byId("cf-copy-r105-pool")?.addEventListener("click", () => {
  copyBreakoutText(formatR105PoolText(lastFilteredConfluence), `R10_5 股票池段 (${lastFilteredConfluence.length} 只)`, "cf-copy-status");
});

byId("cf-copy-r105-sector")?.addEventListener("click", () => {
  copyBreakoutText(formatR105SectorText(lastFilteredConfluence), `R10_5 板块归属行 (${lastFilteredConfluence.length} 只)`, "cf-copy-status");
});

byId("cf-copy-bare")?.addEventListener("click", () => {
  const codes = [...new Set(lastFilteredConfluence.map((r) => String(r.ts_code || "").slice(0, 6)).filter((c) => /^[0-9]{6}$/.test(c)))];
  copyBreakoutText(codes.join("\n"), `纯6位代码 (${codes.length} 只)`, "cf-copy-status");
});
