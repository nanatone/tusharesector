"use strict";

const byId = (id) => document.getElementById(id);
const percent = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 1, maximumFractionDigits: 2 });
const units = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 1 });
const breadth = (row) => 100 * row.up / (row.up + row.down + row.flat);
const marketButtons = [...document.querySelectorAll("[data-metric]")];
const categoryButtons = [...document.querySelectorAll("[data-category]")];
const windowButtons = [...document.querySelectorAll("[data-window]")];
let metric = "breadth";
let category = "行业";
let windowSize = "20";
let snapshot;
let snapshotText;

function fillDate(id, date) {
  const field = byId(id);
  field.dateTime = date;
  field.textContent = date;
}

function setPressed(buttons, selected) {
  buttons.forEach((button) => button.setAttribute("aria-pressed", String(button === selected)));
}

function renderMarketChart() {
  const rows = snapshot.market;
  const isBreadth = metric === "breadth";
  const maximum = isBreadth ? 100 : 2000 * Math.ceil(Math.max(...rows.map((row) => row.turnover_yi)) / 2000);
  byId("scale-max").textContent = isBreadth ? "100%" : units.format(maximum);
  byId("scale-mid").textContent = isBreadth ? "50%" : units.format(maximum / 2);
  fillDate("first-date", rows[0].date);
  fillDate("last-date", rows.at(-1).date);

  const points = rows.map((row) => {
    const value = isBreadth ? breadth(row) : row.turnover_yi;
    const detail = isBreadth ? `上涨占比 ${percent.format(value)}%` : `成交额 ${units.format(value)} 亿元`;
    const label = `${row.date} · ${detail}`;
    const point = document.createElement("button");
    point.className = "chart-point";
    point.type = "button";
    point.setAttribute("aria-label", label);
    const bar = document.createElement("span");
    bar.style.setProperty("--height", `${Math.max(0.5, value / maximum * 100)}%`);
    point.append(bar);
    const show = () => { byId("chart-readout").textContent = label; };
    point.addEventListener("pointerenter", show);
    point.addEventListener("focus", show);
    point.addEventListener("click", show);
    return point;
  });
  byId("chart-points").replaceChildren(...points);
  byId("chart-readout").textContent = points.at(-1).getAttribute("aria-label");
}

function renderBoards() {
  const rows = snapshot.sectors[category][`by${windowSize}`];
  const records = rows.map((value) => {
    const row = document.createElement("tr");
    row.insertCell().textContent = value.name;
    for (const change of [value.return20, value.return5]) {
      const cell = row.insertCell();
      cell.className = change > 0 ? "up" : change < 0 ? "down" : "";
      cell.textContent = `${change > 0 ? "+" : ""}${percent.format(change)}%`;
    }
    row.insertCell().textContent = `${value.up_days} / 20`;
    return row;
  });
  byId("board-rows").replaceChildren(...records);
}

function render() {
  const latest = snapshot.market.at(-1);
  fillDate("market-date", latest.date);
  fillDate("board-date", snapshot.trade_date);
  byId("market-share").textContent = `${percent.format(breadth(latest))}%`;
  byId("market-up").textContent = units.format(latest.up);
  byId("market-down").textContent = units.format(latest.down);
  byId("market-flat").textContent = units.format(latest.flat);
  byId("market-turnover").textContent = units.format(latest.turnover_yi);
  renderMarketChart();
  renderBoards();
}

async function refresh() {
  const button = byId("refresh");
  if (button.disabled) return;
  button.disabled = true;
  try {
    const response = await fetch(`data/snapshot.json?v=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const updated = await response.text();
    if (snapshotText !== updated) {
      const next = JSON.parse(updated);
      if (!next.trade_date || next.market?.length !== 20 || !next.sectors) throw new Error("快照不完整");
      if (!snapshot || next.trade_date >= snapshot.trade_date) {
        snapshot = next;
        render();
        snapshotText = updated;
      }
    }
    byId("dashboard").hidden = false;
    byId("load-error").hidden = true;
    const checked = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai" }).format(new Date());
    byId("refresh-status").textContent = `${checked} 已检查`;
  } catch {
    byId("load-error").hidden = Boolean(snapshotText);
    byId("refresh-status").textContent = "更新检查失败";
  } finally {
    button.disabled = false;
  }
}

marketButtons.forEach((button) => button.addEventListener("click", () => {
  metric = button.dataset.metric;
  setPressed(marketButtons, button);
  renderMarketChart();
}));
categoryButtons.forEach((button) => button.addEventListener("click", () => {
  category = button.dataset.category;
  setPressed(categoryButtons, button);
  renderBoards();
}));
windowButtons.forEach((button) => button.addEventListener("click", () => {
  windowSize = button.dataset.window;
  setPressed(windowButtons, button);
  renderBoards();
}));
byId("refresh").addEventListener("click", refresh);
refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 120_000);
