"use strict";
(() => {
  const num = Number.isFinite;
  const iso = value => /^\d{8}$/.test(value) ? value.replace(/(\d{4})(\d{2})(\d{2})/, "$1-$2-$3") : "";
  const breadth = m => {
    if (!m || ![m.up,m.down,m.flat].every(num)) return null;
    const total = m.up + m.down + m.flat;
    return total ? 100 * m.up / total : null;
  };

  function readEtf(feed, key = feed?.latest_date) {
    const snap = feed?.snapshots_by_date?.[key], d = snap?.data_dates;
    const date = iso(d?.daily_dt), share = iso(d?.share_dt);
    if (!date || date !== iso(key) || snap.trade_date !== key ||
        !Array.isArray(snap.broad?.signals) || !Array.isArray(snap.regime?.sector_items)) {
      throw Error("ETF 快照不完整");
    }
    return {snap,date,share,ready:date === share && !d.share_pending};
  }

  // Use full exchange-qualified IDs. A-share holdings are a sample, not a second flow estimate.
  function pairedRows(stocks, etf) {
    if (!etf?.ready || stocks?.trade_date !== etf.date) return [];
    const lookup = new Map();
    for (const x of stocks.etf?.items || []) {
      if (x.ts_code && !x.stale && !lookup.has(x.ts_code)) lookup.set(x.ts_code,x);
    }
    const rows = [];
    for (const fund of [...etf.snap.broad.signals, ...etf.snap.regime.sector_items]) {
      const stock = lookup.get(fund.ts_code);
      if (stock) {
        rows.push({fund,stock});
        lookup.delete(fund.ts_code);
      }
    }
    return rows;
  }

  function distribution(values) {
    const valid = values.filter(num), n = valid.length;
    const wins = valid.filter(x=>x>0), losses = valid.filter(x=>x<0);
    const avg = xs => xs.reduce((sum,v)=>sum+v,0)/xs.length;
    return {n, losses:losses.length, win:n ? wins.length*100/n : null, mean:n ? avg(valid) : null,
      ratio:wins.length && losses.length ? avg(wins)/-avg(losses) : null};
  }

  // A broken historical entry must not prevent using the latest release.
  function onDate(feed, date) {
    try { return readEtf(feed,date.replaceAll("-","")); } catch { return null; }
  }
  function commonDays(stocks, feed) {
    const days = [];
    for (const m of stocks?.market || []) {
      const etf = onDate(feed,m.date);
      const flow = etf?.snap.broad.total_net_inflow_yi;
      const pct = breadth(m);
      if (etf?.ready && num(flow) && num(pct)) days.push({date:m.date,flow,breadth:pct,sh:m.sh_pct});
    }
    return days;
  }

  // Price-only study. Never bridge a missing session or assume a first day at the left edge.
  function reversals(stocks, feed) {
    const days = (stocks?.market || []).map(m=>{
      const list = onDate(feed,m.date)?.snap.regime.sector_items || [];
      return {...m, funds:new Map(list.map(x=>[x.ts_code,x]))};
    });
    const results = new Map();
    const strong = (pct,sh) => pct >= 2 && pct >= 1 + sh;
    for (let i=1;i<days.length-1;i++) {
      const prev=days[i-1], cur=days[i], next=days[i+1];
      for (const [code,x] of cur.funds) {
        const before=prev.funds.get(code)?.pct_chg, after=next.funds.get(code)?.pct_chg;
        if (!code || ![prev.sh_pct,cur.sh_pct,before,x.pct_chg,after].every(num) ||
            !strong(x.pct_chg,cur.sh_pct) || strong(before,prev.sh_pct)) continue;
        if (!results.has(code)) results.set(code,{code,name:x.name,events:[]});
        results.get(code).events.push({date:cur.date,pct:x.pct_chg,after});
      }
    }
    return [...results.values()].map(x=>({...x,...distribution(x.events.map(y=>y.after))}))
      .sort((a,b)=>b.n-a.n || b.losses-a.losses || a.mean-b.mean);
  }

  if (typeof module !== "undefined") {
    module.exports = {readEtf,pairedRows,distribution,commonDays,reversals};
    return;
  }

  const root = "https://nanatone.github.io/national-team-etf-monitor/";
  const get = id => document.getElementById(id);
  const esc = x => String(x ?? "—").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;")
    .replaceAll('"',"&quot;").replaceAll("'","&#39;");
  const format = (x,n=2,signed=false) => num(x) ? (signed && x>0 ? "+" : "") +
    x.toLocaleString("zh-CN",{minimumFractionDigits:n,maximumFractionDigits:n}) : "—";
  const fmt = (x,u="",n=2) => num(x) ? format(x,n)+u : "—";
  const delta = (x,u="",n=2) => num(x) ?
    `<span class="${x>0?"up":x<0?"down":""}">${format(x,n,true)}${u}</span>` : "—";
  const sub = text => `<span class="cell-sub">${esc(text)}</span>`;
  const note = text => `<p class="mk-note">${esc(text)}</p>`;
  const box = (title,desc,body) => `<section class="mk-box"><div class="mk-caption"><h2>${esc(title)}</h2><span>${esc(desc)}</span></div>${body}</section>`;
  const fundName = fund => `<strong>${esc(fund.name)}</strong>${sub(fund.ts_code)}`;
  const table = (label,cols,rows) => rows.length ?
    `<div class="mk-table" tabindex="0"><table aria-label="${esc(label)}"><thead><tr>${cols.map(c=>`<th scope="col">${esc(c)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(r=>`<tr>${r.map(cell=>`<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` :
    note("本期暂无可用记录。");
  const tabs = [
    ["市场总控", [["overview","联合概览"],["control","环境与风格","sec-control"],["indices","指数资金","sec-market"],["mood","情绪连板","sec-emotion"]]],
    ["资金面", [["funds","ETF 申赎"],["tail","尾盘成交"],["margin","两融与广度","sec-breadth-margin"],["holders","机构持仓"],["premium","跨境溢价"]]],
    ["板块轮动", [["rotation","行业与概念","sec-boards"],["themes","题材与持续性","sec-themes"],["pairs","申赎与重仓股"],["thermometer","ETF 温度计","sec-etf"],["recent","新板块","new-listings-panel"],["reversal","一日游"]]],
    ["基本面", [["earnings","业绩与现金流","sec-earnings"],["valuation","申万估值","sec-valuation"]]],
    ["个股研究", [["stocks","隔日候选","sec-candidates"],["resilience","抗跌股","sec-resilience"],["breakout","趋势突破","sec-breakout"],["four-red","四红首日","sec-four-red"]]],
    ["自动复盘", [["review","候选表现","review-watchlist-panel"],["history","资金与广度"],["events","一日游明细"]]]
  ];
  const anchor = (key,label) => `<a href="#${key}">${label}</a>`;
  document.title = "ETF ＋ A股 · 盘后研究";
  document.body.classList.add("mk");
  const brand = document.querySelector(".brand");
  brand.innerHTML = '<span class="mk-sign" aria-hidden="true"><i></i><i></i><i></i></span>ETF ＋ A股';
  brand.href = "#overview";
  const top = document.querySelector(".topnav");
  top.setAttribute("aria-label","研究栏目");
  top.innerHTML = tabs.map(([label,items])=>anchor(items[0][0],label)).join("");
  get("open-market").outerHTML = `<a href="${root}">ETF 原站</a><a href="./index.html">A股原站</a><a href="https://nanatone.github.io/macro-capex-terminal/">宏观</a>`;
  get("download-excel").textContent = "A股 Excel";
  get("fresh-panel").append(get("download-excel"));
  get("fresh-panel").insertAdjacentHTML("beforeend",'<span id="mk-source" role="status">正在读取 ETF 数据</span>');
  get("fresh-panel").insertAdjacentHTML("beforebegin",'<nav id="mk-nav" aria-label="栏目明细"></nav>');
  get("dashboard").insertAdjacentHTML("beforebegin",'<div id="mk-content"></div>');
  const area = get("mk-content");
  let section, page, stock, current, feed, latest, selectedDate="", error="", busy=false;
  const aligned = () => !error && stock && latest?.date === stock.trade_date && latest.ready && current;
  const etfError = () => note(error || "正在读取 ETF 数据…");
  const dateHint = () => {
    if (!stock) return "A 股快照尚未就绪。数据核对通过后可查看同日对照。";
    if (!current) return "当前查看 A 股历史快照，已暂停与最新 ETF 的对照。";
    if (error || !latest) return error || "正在读取 ETF 数据…";
    if (!latest.ready) return "ETF 当日份额待更新，暂不计算同日申赎。";
    if (!aligned()) return "A 股与 ETF 行情日期不同，暂不进行同日对照。";
    return "";
  };
  function navigate() {
    const key = location.hash.slice(1);
    const group = tabs.find(([,items])=>items.some(([k])=>k===key)) || tabs[0];
    const items = group[1];
    [page,,section] = items.find(([k])=>k===key) || items[0];
    for (const a of top.children) {
      if (a.hash === "#"+items[0][0]) a.setAttribute("aria-current","page");
      else a.removeAttribute("aria-current");
    }
    get("mk-nav").innerHTML = items.map(([k,label])=>anchor(k,label)).join("");
    get("mk-nav").querySelector(`a[href="#${page}"]`).setAttribute("aria-current","page");
    for (const child of get("dashboard").children) {
      child.classList.toggle("mk-off",!(section && (child.id === section || child.tagName === "FOOTER")));
    }
    renderPage();
    window.scrollTo({top:0,behavior:"instant"});
  }

  function pairTable() {
    const hint = dateHint();
    if (hint) return box("申赎与重仓股","等待同日数据",note(hint));
    const rows = pairedRows(stock,latest);
    const body = table("同代码 ETF 与重仓股对照", ["ETF / 代码","方向","估算净申购 · 亿","ETF 涨跌","重仓股上涨占比","涨幅中位数","重仓股净流入 · 亿","查看"],rows.map(({fund:f,stock:s})=>[
      fundName(f),esc(s.direction),delta(f.est_net_inflow_yi),delta(f.pct_chg,"%"),fmt(s.comp_up_ratio,"%",1),
      delta(s.comp_median_pct,"%"),delta(s.comp_inflow_yi),`<button type="button" data-fund="${esc(f.ts_code)}">明细 →</button>`
    ]));
    return box("申赎与重仓股",`${latest.date}  ·  两站共同跟踪 ${rows.length} 只`,
      body + note("按完整代码匹配，每只只列一次。重仓股取 A 股站前十大持仓中有行情的样本。股票资金流和 ETF 估算申赎分别展示，不能相加。"));
  }

  function chart(rows) {
    if (!rows.length) return note("暂无同日且份额已更新的交易日。");
    const scale = Math.max(1,...rows.map(x=>Math.abs(x.flow)));
    return `<div class="mk-chart" role="group" aria-label="按日期对照宽基估算净申购和 A 股上涨占比">${rows.map(r=>{
      const label = `${r.date}　宽基 ${format(r.flow,2,true)} 亿元　上涨 ${fmt(r.breadth,"%",1)}`;
      return `<button type="button" title="${esc(label)}" aria-label="${esc(label)}" data-day="${esc(label)}">
        <span class="mk-bar"><i style="height:${Math.abs(r.flow)/scale*49}%;${r.flow>=0?"bottom:50%;background:var(--up)":"top:50%;background:var(--down)"}"></i></span>
        <span class="mk-dot"><i style="bottom:${r.breadth}%"></i></span><small>${esc(r.date.slice(5).replace("-","/"))}</small></button>`;
    }).join("")}</div><div id="mk-readout" aria-live="polite">${esc(rows.at(-1).date)}　宽基 ${format(rows.at(-1).flow,2,true)} 亿元　上涨 ${fmt(rows.at(-1).breadth,"%",1)}</div>`;
  }
  const stat = (label,value,detail,target) =>
    `<a class="mk-stat" href="#${target}"><span>${label} <b>↗</b></span><strong>${value}</strong><small>${detail}</small></a>`;
  function overview() {
    const m = stock?.market.at(-1), pct = breadth(m), b = latest?.snap.broad, r = latest?.snap.regime;
    const total = latest?.ready ? b.total_net_inflow_yi : null;
    const sector = latest?.ready ? r.total_sector_net_inflow_yi : null;
    const title = !aligned() || !num(total) || !num(pct) ? "宽基申赎与市场广度" :
      `宽基估算${total>0?"净申购":total<0?"净赎回":"申赎持平"}，${pct>50?"过半个股上涨":pct<50?"上涨个股不足一半":"半数个股上涨"}`;
    let hint = dateHint() || `同日对照 · ${stock.trade_date}　行情和份额均已更新`;
    const info = b?.signals.filter(x=>num(x.est_net_inflow_yi)).sort((x,y)=>Math.abs(y.est_net_inflow_yi)-Math.abs(x.est_net_inflow_yi))[0];
    if (aligned() && info && num(total) && b.signals.length>1 && b.signals.every(x=>num(x.est_net_inflow_yi))) {
      hint = `${stock.trade_date}　${info.name}（${info.ts_code.slice(0,6)}）估算净申购 ${format(info.est_net_inflow_yi,2,true)} 亿元，其余 ${b.signals.length-1} 只宽基合计 ${format(total-info.est_net_inflow_yi,2,true)} 亿元。`;
    }
    const detail = latest?.ready && info ? `${b.signals.length} 只宽基 ETF · 查看明细` : "等待份额数据";
    const cards = stat("宽基估算净申购",delta(total," 亿"),detail,"funds") +
      stat("行业估算净申购",delta(sector," 亿"),r ? `${r.sector_items.length} 只行业 ETF · 查看明细` : "等待 ETF 数据","funds") +
      stat("A 股上涨占比",fmt(pct,"%",1),m ? `上涨 ${format(m.up,0)}　下跌 ${format(m.down,0)}` : "等待 A 股数据","indices") +
      stat("A 股成交额",fmt(m?.turnover_yi," 亿",0),m ? `相对 5 日均额 ${fmt(m.turnover_ratio5," 倍")}` : "等待 A 股数据","indices");
    let body = `<section class="mk-hero"><div><h1>${title}</h1><p>${esc(hint)}</p></div>${anchor("history","查看历史对照 →")}</section>
      <div class="mk-stats">${cards}</div>`;
    const rows = commonDays(stock,feed);
    const graph = box("宽基申赎与市场广度",`同日样本 ${rows.length} 天`,
      '<div class="mk-key"><span>估算净申购 · 亿元</span><span>上涨占比 · 虚线为 50%</span></div>'+chart(rows));
    const indices = (stock?.indices || []).map(x=>`<div><span>${esc(x.name)}</span><b>${fmt(x.close)}</b>${delta(x.pct_chg,"%")}</div>`).join("");
    const facts = box("指数与风格",stock?.trade_date || "待核对",
      m ? `<div class="mk-indices">${indices}</div><div class="mk-style">${esc(stock.control.regime_label)}　·　${esc(stock.style_radar?.judgement)}　${anchor("control","查看依据 →")}</div>` : note("A 股数据就绪后显示指数与市场环境。"));
    body += `<div class="mk-split">${graph}${facts}</div>`;
    return body + pairTable();
  }

  function fundsPage() {
    if (!feed) return etfError();
    const e = selectedDate ? onDate(feed,selectedDate) || latest : latest;
    const {snap:s,ready} = e, b = s.broad, r = s.regime;
    const days = Object.keys(feed.snapshots_by_date).filter(k=>iso(k) && k < feed.latest_date && onDate(feed,k)).sort().reverse();
    const pick = `<div class="mk-pick"><label>ETF 快照 <select id="mk-date"><option value="">最新 · ${latest.date}</option>${days.map(k=>
      `<option value="${k}"${iso(k)===e.date?" selected":""}>${iso(k)}</option>`).join("")}</select></label>
      <span>${e===latest?"":"历史快照 · 仅切换 ETF　"}行情 ${e.date}　份额 ${e.share || "缺失"}${ready?"":" · 待更新，已隐藏申赎"}</span></div>`;
    if (page==="tail") {
      const list = [...b.signals].sort((a,c)=>(c.tail_share_pct??-1)-(a.tail_share_pct??-1));
      return pick + box("宽基尾盘成交",iso(s.data_dates.intraday_dt) || "分时日期待核实",
        table("宽基尾盘成交",["ETF / 代码","全天成交 · 亿","尾盘成交 · 亿","尾盘占比","尾盘量比","尾盘涨跌","分时数据"],
          list.map(x=>[fundName(x),fmt(x.amount_yi),fmt(x.tail_amount_yi),fmt(x.tail_share_pct,"%",1),fmt(x.tail_volume_ratio," 倍"),
            delta(x.tail_price_chg_pct,"%"),x.is_intraday_synthesized?"合成估算":x.is_intraday_synthesized===false && num(x.tail_share_pct)?"分时统计":"—"])) +
        note("成交额记录双边交易，无法单独确认净申购金额或交易主体。"));
    }
    if (page==="premium") return pick + box("跨境 ETF 溢价",e.date,
      table("跨境 ETF",["ETF / 代码","类别","当日涨跌","当前溢价","10 日平均溢价","净值滞后"],(r.cross_border_items||[]).map(x=>
        [fundName(x),esc(x.category),delta(x.pct_chg,"%"),delta(x.premium_pct,"%"),delta(x.avg_10d_premium_pct,"%"),fmt(x.nav_lag_days," 天",0)])));
    const flows = (label,list,total) => box(label,`${list.length} 只 · 估算净申购 ${ready&&num(total)?format(total,2,true)+" 亿元":"待更新"}`,
      table(label,["ETF / 代码","类别","当日涨跌","成交额 · 亿","份额变化","估算净申购 · 亿","近 5 日 · 亿","近 20 日 · 亿"],
        [...list].sort((a,c)=>ready?(c.est_net_inflow_yi??-Infinity)-(a.est_net_inflow_yi??-Infinity):0).map(x=>[
          fundName(x),esc(x.category),delta(x.pct_chg,"%"),fmt(x.amount_yi),ready?delta(x.share_change_pct,"%"):"—",
          ready?delta(x.est_net_inflow_yi):"—",ready?delta(x.inflow_5d_yi):"—",ready?delta(x.inflow_20d_yi):"—"
        ])));
    return pick + flows("核心宽基",b.signals,b.total_net_inflow_yi) +
      flows("行业 ETF",r.sector_items,r.total_sector_net_inflow_yi) +
      note("申赎金额沿用 ETF 原站的份额变化估算。正数为净申购，负数为净赎回。成交额另列，申赎数据无法识别具体买卖方。");
  }

  function holdings() {
    if (!latest) return etfError();
    const block = (key,title) => {
      const h = latest.snap[key] || feed.shared?.[key];
      return box(title,`报告期 ${iso(h?.latest_period)||"待核对"} · 对比 ${iso(h?.prev_period)||"—"}`,
        table(title,["标的","披露持有人","变动","数量变化比例","持有占比","市值 · 亿"],(h?.changes||[]).map(x=>[
          esc(x.target_name)+sub(x.ts_code),esc(x.holder_name),esc(x.action),delta(x.delta_pct,"%"),fmt(x.hold_ratio,"%"),fmt(x.mkv_yi)
        ])));
    };
    const structure = latest.snap.etf_structure || feed.shared?.etf_structure;
    return note("持仓按各自报告期披露，只说明报告期末的情况，不能据此认定当日申购人。") +
      block("etf_top10","ETF 前十大持有人跟踪") + block("holdings","股票持仓变动") +
      box("ETF 持有人结构",iso(structure?.latest_period)||"报告期待核对",
        table("持有人结构",["ETF / 代码","机构","个人","内部","机构占比变动"],(structure?.items||[]).map(x=>[
          fundName(x),fmt(x.inst_pct,"%"),fmt(x.retail_pct,"%"),fmt(x.internal_pct,"%"),delta(x.delta_inst_pct," 个百分点")
        ])));
  }

  function reversalPage() {
    if (!stock || !feed) return note(dateHint());
    const list = reversals(stock,feed);
    const summary = table("行业 ETF 次日表现",["行业 ETF","到期次数","次日收跌","一日游比例","次日胜率","次日均涨跌","盈亏比"],
      list.map(x=>[esc(x.name)+sub(x.code),x.n,x.losses,fmt(100*x.losses/x.n,"%",1),fmt(x.win,"%",1),delta(x.mean,"%"),fmt(x.ratio)]));
    const details = list.flatMap(x=>x.events.map(y=>({...y,name:x.name}))).sort((a,b)=>b.date.localeCompare(a.date));
    return box("行业 ETF 一日游",`公开行情 · ${details.length} 次已到期事件`,
      note("当日涨幅至少 2%，且领先上证指数至少 1 个百分点，连续达标只记首日。下一交易日收跌记作一日游。前日或次日行情缺失均剔除。") +
      summary + note("样本只含两站日期可对齐的行业 ETF。按样本数排序，小样本只供逐次核查。盈亏比为平均涨幅除以平均跌幅绝对值，任一侧缺失显示 —。") +
      table("逐次事件",["触发日","ETF","首日涨跌","次日涨跌","结果"],details.map(x=>[
        esc(x.date),esc(x.name),delta(x.pct,"%"),delta(x.after,"%"),x.after<0?"一日游":x.after>0?"次日上涨":"持平"
      ])));
  }

  function review() {
    if (!stock) return "";
    const items = stock.review_history?.recent_followups || [];
    const stats = (rows,period) => distribution(rows.filter(x=>x[period+"_status"]==="已观察").map(x=>x[period+"_return_pct"]));
    const line = (tag,rows,period) => {
      const x = stats(rows,period);
      return [esc(tag),x.n,x.losses,fmt(x.win,"%",1),delta(x.mean,"%"),fmt(x.ratio)];
    };
    const tiers = [...new Set(items.map(x=>x.tier))].sort();
    const rows = ["t1","t3"].flatMap((period,i)=>{
      const label = i ? "T+3" : "T+1";
      return [line(label+" · 全部",items,period), ...tiers.map(t=>line(label+" · "+t,items.filter(x=>x.tier===t),period))];
    });
    const flags = new Map();
    for (const x of items) {
      if (x.t1_status!=="已观察" || !num(x.t1_return_pct) || x.t1_return_pct>=0) continue;
      for (const flag of new Set((x.risk_flags||"").split(/[；;]/))) {
        if (flag && flag!=="—") flags.set(flag,(flags.get(flag)||0)+1);
      }
    }
    const risks = [...flags].sort((a,b)=>b[1]-a[1]).slice(0,4).map(([flag,n])=>flag+" "+n+" 次");
    return box("候选股跟踪结果",`截至 ${stock.trade_date}  ·  快照内 ${items.length} 条记录`,
      table("候选股复盘",["观察期 / 分层","已观察","收跌次数","胜率","平均涨跌","盈亏比"],rows) +
      (risks.length ? note("次日收跌样本常见的原始风险标记　"+risks.join("　·　")+"。同一条记录可有多个标记，不能据此推断因果。") : "") +
      note("按信号日收盘后累计涨跌统计，只纳入已观察记录。胜率按正收益次数除以已观察数，盈亏比按平均涨幅除以平均跌幅绝对值。重复入选分别计数，不代表实盘收益。"));
  }

  function history() {
    const rows = commonDays(stock,feed);
    return box("宽基与 A 股逐日对照",`${rows.length} 个共同交易日`,chart(rows) +
      table("宽基申赎与广度",["交易日","宽基估算净申购 · 亿","A 股上涨占比","上证涨跌"],rows.reverse().map(x=>[
        esc(x.date),delta(x.flow),fmt(x.breadth,"%",1),delta(x.sh,"%")
      ])) + note("仅保留份额、ETF 行情和 A 股行情均为同日的样本。上涨占比以当日上涨、下跌及平盘家数之和为分母。"));
  }

  const views = {overview,funds:fundsPage,tail:fundsPage,premium:fundsPage,holders:holdings,pairs:pairTable,
    review,history,reversal:reversalPage,events:reversalPage};
  function renderPage() {
    const info = latest ? `ETF 最新行情 ${latest.date}　份额 ${latest.share || "缺失"}${latest.ready?"":" · 当日待更新"}` : "";
    get("mk-source").textContent = [info,error || (busy?"正在核对 ETF":"")].filter(Boolean).join("　");
    get("mk-source").classList.toggle("mk-warn",!!error || !!(latest && (!latest.ready || (stock && stock.trade_date!==latest.date))));
    let html = views[page]?.() || "";
    if (section && stock && get(section).hidden) html += note("当前快照没有这一栏的可用数据。");
    area.innerHTML = html;
  }
  async function refreshEtf() {
    if (busy) return;
    busy = true;
    const request = new AbortController();
    const timer = setTimeout(()=>request.abort(),20000);
    try {
      const response = await fetch(root+"data/dashboard_data.json",{signal:request.signal,cache:"no-store"});
      if (!response.ok) throw Error("ETF 发布源暂不可用");
      const next = await response.json(), last = readEtf(next);
      if (latest && (last.date < latest.date || (last.date===latest.date && latest.snap.generated_at &&
          last.snap.generated_at < latest.snap.generated_at))) throw Error("旧版本");
      const changed = !latest || latest.date!==last.date || latest.snap.generated_at!==last.snap.generated_at ||
        latest.ready!==last.ready || latest.share!==last.share || error;
      feed = next; latest = last; error = "";
      if (selectedDate && !feed.snapshots_by_date[selectedDate]) selectedDate = "";
      if (!changed) return;
    } catch {
      error = latest ? "ETF 未能重新核对，保留上次快照" : "ETF 暂不可用，可点刷新重试";

    } finally {
      busy = false;
      clearTimeout(timer);
    }
    renderPage();
  }
  document.addEventListener("sector:draw",({detail:d})=>{
    const visible = d.visible ? d.data : null;
    if (stock===visible && current===d.current) return;
    stock = visible;
    current = d.current;
    renderPage();
  });
  document.addEventListener("sector:refresh",refreshEtf);
  area.addEventListener("change",e=>{
    if (e.target.id!=="mk-date") return;
    selectedDate = e.target.value;
    renderPage();
    get("mk-date").focus({preventScroll:true});
  });
  area.addEventListener("click",e=>{
    const btn = e.target.closest("[data-fund]");
    if (!btn) return;
    document.querySelector('[data-etf-style="all"]').click();
    get("etf-status-pills").querySelector("button")?.click();
    const search = get("etf-search");
    search.value = btn.dataset.fund;
    search.dispatchEvent(new Event("input"));
    location.hash = "thermometer";
  });
  function readDay(e) {
    const btn = e.target.closest("[data-day]");
    if (btn) get("mk-readout").textContent = btn.dataset.day;
  }
  for (const event of ["pointerover","focusin","click"]) area.addEventListener(event,readDay);
  window.addEventListener("hashchange",navigate);
  navigate();
  refreshEtf();
})();
