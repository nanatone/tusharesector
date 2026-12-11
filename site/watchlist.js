(() => {
  "use strict";

  const text = (value) => (value === null || value === undefined || value === "" ? "—" : String(value));
  const signed = (value) => {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
    const number = Number(value);
    return `${number > 0 ? "+" : ""}${number.toFixed(2)}%`;
  };
  const make = (tag, className = "", content = "") => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (content !== "") node.textContent = content;
    return node;
  };
  const cell = (value, className = "") => {
    const node = make("td", className);
    node.textContent = text(value);
    return node;
  };

  function renderNewListings(snapshot) {
    const root = document.getElementById("new-listings-panel");
    if (!root) return;
    root.replaceChildren();
    const sections = [
      ["新概念", snapshot.sectors?.["概念"]?.new_items || []],
      ["新题材", snapshot.sectors?.["题材"]?.new_items || []],
    ];
    const total = sections.reduce((sum, section) => sum + section[1].length, 0);
    if (!total) {
      root.append(make("p", "method", "最近交易窗口内没有因历史不足 20 日而未进入成熟榜的新概念或新题材。"));
      return;
    }
    const note = make("p", "method",
      "这里单列历史不足 20 个交易日的新对象。先看是否持续升温，达到 20 日后会自动进入成熟趋势榜。");
    root.append(note);
    for (const [title, rows] of sections) {
      if (!rows.length) continue;
      root.append(make("h3", "review-subtitle", `${title} · ${rows.length} 个`));
      const wrap = make("div", "table-wrap");
      const table = make("table", "compact-table");
      const head = make("thead");
      const headRow = make("tr");
      ["名称", "首次出现", "已有日数", "当日", "3日", "5日", "涨停", "领涨股"].forEach((label) => headRow.append(make("th", "", label)));
      head.append(headRow);
      const body = make("tbody");
      rows.forEach((row) => {
        const tr = make("tr");
        const name = make("td", "left");
        name.append(make("strong", "", row.name), make("span", "cell-sub", text(row.code)));
        tr.append(name, cell(row.first_date), cell(row.available_days), cell(signed(row.pct_today)),
          cell(signed(row.return3)), cell(signed(row.return5)), cell(row.limit_up),
          cell(row.leading ? `${row.leading} ${signed(row.leading_pct)}` : "—", "left"));
        body.append(tr);
      });
      table.append(head, body);
      wrap.append(table);
      root.append(wrap);
    }
  }

  function renderReviewWatchlist(snapshot) {
    const root = document.getElementById("review-watchlist-panel");
    if (!root) return;
    root.replaceChildren();
    const review = snapshot.review_history;
    if (!review) {
      root.append(make("p", "method", "候选观察历史将在新版完成首次盘后归档后出现。旧版截断名单不会被当作完整历史。"));
      return;
    }
    const labels = {
      ok: "已与上一交易日比较", first: "首日归档，无前日可比", gap: "历史断档，不做比较",
      incomplete_current: "当日名单不完整，不做比较", incomplete_previous: "前日名单不完整，不做比较",
    };
    const summary = review.summary || {};
    const strip = make("div", "review-kpis");
    [["观察池", summary.watched], ["新增", summary.new], ["连续", summary.continued], ["退出", summary.exited]]
      .forEach(([label, value]) => {
        const box = make("div", "kpi-mini");
        box.append(make("span", "", label), make("strong", "", text(value)));
        strip.append(box);
      });
    root.append(strip, make("p", "method",
      `${labels[review.compare_status] || review.compare_status || "—"} · 比较范围 ${review.comparison_scope || "—"} · T+1/T+3按交易日收盘观察`));

    const current = [...(review.current_watchlist || []), ...(review.exited || [])];
    const controls = make("div", "controls-bar");
    const select = make("select", "select-input");
    [["all", "全部变化"], ["新增", "新增"], ["连续", "连续"], ["退出", "退出"], ["无可比", "无可比"]]
      .forEach(([value, label]) => {
        const option = make("option", "", label);
        option.value = value;
        select.append(option);
      });
    const search = make("input", "search-input");
    search.type = "search";
    search.placeholder = "搜索股票 / 行业 / 题材…";
    controls.append(select, search);
    root.append(controls);
    const wrap = make("div", "table-wrap");
    const table = make("table", "compact-table");
    const head = make("thead");
    const headRow = make("tr");
    ["变化", "股票", "档位 / 分数", "连续", "行业 / 题材", "最终动作"].forEach((label) => headRow.append(make("th", "", label)));
    head.append(headRow);
    const body = make("tbody");
    const redraw = () => {
      body.replaceChildren();
      const query = search.value.trim().toLowerCase();
      const state = select.value;
      current.filter((row) => {
        if (state !== "all" && row.change_state !== state) return false;
        const hay = `${row.name} ${row.ts_code} ${row.industry || ""} ${(row.themes || []).join(" ")}`.toLowerCase();
        return !query || hay.includes(query);
      }).forEach((row) => {
        const tr = make("tr");
        const stock = make("td", "left");
        stock.append(make("strong", "", row.name), make("span", "cell-sub", row.ts_code));
        tr.append(cell(row.change_state, "left"), stock, cell(`${row.tier || "—"} / ${text(row.score)}`),
          cell(row.streak_days), cell([row.industry, ...(row.themes || [])].filter(Boolean).join(" · "), "wrap-col"),
          cell(row.exec_action, "wrap-col"));
        body.append(tr);
      });
      if (!body.children.length) {
        const tr = make("tr");
        const td = cell("没有符合筛选条件的记录", "left");
        td.colSpan = 6;
        tr.append(td);
        body.append(tr);
      }
    };
    select.addEventListener("change", redraw);
    search.addEventListener("input", redraw);
    redraw();
    table.append(head, body);
    wrap.append(table);
    root.append(wrap);

    const followups = (review.recent_followups || []).filter((row) =>
      row.t1_status === "已观察" || row.t3_status === "已观察" || row.t1_status === "停牌或缺行情");
    if (followups.length) {
      root.append(make("h3", "review-subtitle", "近期到期复核"));
      const followWrap = make("div", "table-wrap review-followups");
      const followTable = make("table", "compact-table");
      const followHead = make("thead");
      const followHeadRow = make("tr");
      ["信号日", "股票", "信号档位", "T+1", "T+3", "口径"].forEach((label) => followHeadRow.append(make("th", "", label)));
      followHead.append(followHeadRow);
      const followBody = make("tbody");
      followups.slice(0, 120).forEach((row) => {
        const tr = make("tr");
        tr.append(cell(row.signal_date), cell(`${row.name} · ${row.ts_code}`, "left"), cell(row.tier),
          cell(row.t1_status === "已观察" ? signed(row.t1_return_pct) : row.t1_status),
          cell(row.t3_status === "已观察" ? signed(row.t3_return_pct) : row.t3_status),
          cell(row.return_note, "wrap-col"));
        followBody.append(tr);
      });
      followTable.append(followHead, followBody);
      followWrap.append(followTable);
      root.append(followWrap);
    }
  }

  window.renderReviewTables = (snapshot) => {
    renderNewListings(snapshot || {});
    renderReviewWatchlist(snapshot || {});
  };
})();
