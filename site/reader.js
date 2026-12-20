"use strict";
(() => {
  const fileMode = location.protocol === "file:";
  const pages = "https://nanatone.github.io/tusharesector/data/";
  const raw = "https://raw.githubusercontent.com/nanatone/tusharesector/main/site/data/";
  const dataBase = new URL("data/", document.currentScript.src).href;
  const inDesk = window.parent !== window && location.pathname === "/desk/sector/index.html";
  const primary = fileMode || inDesk ? pages : dataBase;
  const id = name => document.getElementById(name);
  let selected = null, historyOpen = false, busy = false, lastCheck = 0, onlineOK = false;
  let statusMessage = "";

  async function request(url, timeout = 15000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeout);
    try {
      const response = await fetch(url, {cache:"no-store", signal:controller.signal});
      if (!response.ok) throw Error("HTTP " + response.status);
      return await response.arrayBuffer();
    } finally { clearTimeout(timer); }
  }
  async function verify(bytes, hash) {
    if (!globalThis.crypto?.subtle) return;
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    if (Array.from(digest, x => x.toString(16).padStart(2,"0")).join("") !== hash) throw Error("数据版本正在切换");
  }
  function validManifest(m) {
    return m?.schema_version === 6 && /^\d{4}-\d\d-\d\d$/.test(m.trade_date) &&
      Number.isFinite(Date.parse(m.generated_at)) && [m.snapshot_sha256,m.excel_sha256].every(h=>/^[a-f0-9]{64}$/.test(h));
  }
  // The original reader still owns verification, freshness and the history gate.
  const joined = new URLSearchParams(location.search).get("view") === "market";
  if (joined) {
    const style = document.createElement("link"), script = document.createElement("script");
    style.rel = "stylesheet";
    style.href = new URL("../market.css?v=20261220a", dataBase);
    script.src = new URL("../market.js?v=20261220a", dataBase);
    script.onload = () => { if (selected) draw(); };
    script.onerror = () => { id("open-market").textContent = "重试 ETF＋A股"; };
    document.head.append(style,script);
  }
  function use(bytes, m, base, source) {
    const next = JSON.parse(new TextDecoder().decode(bytes));
    if (next.trade_date !== m.trade_date || next.generated_at !== m.generated_at ||
        next.market?.at(-1)?.date !== next.trade_date || !next.control || !next.trading_calendar) throw Error("快照校验失败");
    if (selected && !sectorDates.newer(m, selected.manifest)) return;
    selected = {manifest:m, base, source};
    snapshot = next;
    historyOpen = false;
    render();
    draw();
  }
  function draw() {
    if (!selected) return;
    const m = selected.manifest, state = sectorDates.assessDate(snapshot);
    const current = state.status === "current";
    id("fresh-panel").dataset.state = current ? (onlineOK ? "ok" : "local") : "warning";
    let title = current ? (onlineOK ? "已核对发布源" : "已读取随附快照") : "数据待更新";
    if (state.status === "unknown") title = "交易日历待核实";
    if (state.preparing) title += " · 今日收盘数据准备中";
    id("fresh-title").textContent = title;
    const stamp = new Date(m.generated_at).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false});
    id("fresh-detail").textContent = "实际数据 " + m.trade_date + "　应到交易日 " + (state.target || "待核实") + "　生成于 " + stamp + "（北京时间）";
    const message = current ? (onlineOK ? "来源：" + selected.source : "当前使用可读版本，联网后会复核同日晚版。") :
      "已收起历史动作，将自动检查新版本。";
    id("fresh-note").textContent = message + (statusMessage ? " " + statusMessage : "");
    id("show-history").hidden = current;
    id("show-history").textContent = historyOpen ? "收起历史复盘" : "查看 " + m.trade_date + " 历史复盘";
    id("dashboard").hidden = !current && !historyOpen;
    const link = id("download-excel");
    link.hidden = !current && !historyOpen;
    link.href = selected.base + "daily_report.xlsx" + (selected.base.startsWith("file:") ? "" : "?v=" + m.excel_sha256);
    link.download = "A股盘后汇总_" + m.trade_date.replaceAll("-","") + ".xlsx";
    id("load-error").hidden = true;
    if (joined) document.dispatchEvent(new CustomEvent("sector:draw", {
      detail:{data:snapshot, visible:current || historyOpen, current}
    }));
  }
  async function offline() {
    const bundle = await new Promise((resolve,reject)=>{
      const script = document.createElement("script");
      script.src = new URL("offline.js?v=" + Date.now(), dataBase);
      script.onload = () => {const b=window.sectorOffline;delete window.sectorOffline;script.remove(); resolve(b);};
      script.onerror = () => {script.remove(); reject(Error("随附快照不可读"));};
      document.head.append(script);
    });
    if (!validManifest(bundle?.manifest)) throw Error("随附快照不完整");
    if (selected && !sectorDates.newer(bundle.manifest,selected.manifest)) return;
    const zipped = Uint8Array.from(atob(bundle.gzip), c => c.charCodeAt(0));
    const stream = new Blob([zipped]).stream().pipeThrough(new DecompressionStream("gzip"));
    const bytes = await new Response(stream).arrayBuffer();
    await verify(bytes,bundle.manifest.snapshot_sha256);
    use(bytes,bundle.manifest,dataBase,"本机随附快照");
  }
  async function refresh() {
    if (busy) return;
    if (joined) document.dispatchEvent(new Event("sector:refresh"));
    busy = true; lastCheck = Date.now(); statusMessage = ""; onlineOK = false;
    id("refresh").disabled = true; id("refresh-status").textContent = "正在核对";
    try {
      const sources = [...new Set([primary, raw])];
      const manifests = Promise.allSettled(sources.map(async base=>{
        const m = JSON.parse(new TextDecoder().decode(await request(base+"latest.json?v="+Date.now(),8000)));
        if (!validManifest(m)) throw Error("发布清单不可用");
        return {m,base};
      }));
      if (fileMode) {try {await offline();} catch {}}
      const responses = (await manifests).filter(x=>x.status==="fulfilled").map(x=>x.value);
      responses.sort((a,b)=>sectorDates.newer(a.m,b.m)?-1:sectorDates.newer(b.m,a.m)?1:0);
      for (const {m,base} of responses) {
        try {
          if (!selected || sectorDates.newer(m,selected.manifest)) {
            const bytes = await request(base+"snapshot.json?v="+m.snapshot_sha256,45000);
            await verify(bytes,m.snapshot_sha256);
            use(bytes,m,base,base===raw?"仓库发布源":"看板发布源");
          }
          onlineOK = true;
          if (selected?.manifest.snapshot_sha256 === m.snapshot_sha256 && selected.base.startsWith("file:")) {
            selected.onlineBase = base;
          }
          if (selected && sectorDates.newer(selected.manifest,m)) statusMessage="本机或已载入版本更新。";
          break;
        } catch { statusMessage="有发布源暂时不可用。"; }
      }
      if (!selected && !fileMode) {try {await offline();} catch {}}
      if (!onlineOK) statusMessage="联网核验未完成，恢复连接后会自动重试。";
      if (selected) draw();
      else {id("load-error").hidden=false;id("fresh-title").textContent="暂未取得可校验的数据";}
    } finally {
      busy = false; id("refresh").disabled=false;
      id("refresh-status").textContent = onlineOK ? "已联网核对" : "发布源待核对";
    }
  }
  id("show-history").addEventListener("click",()=>{historyOpen=!historyOpen;draw();});
  id("refresh").addEventListener("click",refresh);
  id("download-excel").addEventListener("click",async e=>{
    const ref=selected;
    if (!ref) {e.preventDefault();return;}
    const base = ref.onlineBase || ref.base;
    if (base.startsWith("file:")) return;
    e.preventDefault();
    try {
      const bytes=await request(base+"daily_report.xlsx?v="+ref.manifest.excel_sha256,45000);
      await verify(bytes,ref.manifest.excel_sha256);
      const temp=document.createElement("a");
      temp.href=URL.createObjectURL(new Blob([bytes],{type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}));
      temp.download="A股盘后汇总_"+ref.manifest.trade_date.replaceAll("-","")+".xlsx";
      temp.click(); setTimeout(()=>URL.revokeObjectURL(temp.href),30000);
    } catch {
      if (ref.base.startsWith("file:") && ref.onlineBase) {
        const a=document.createElement("a");a.href=ref.base+"daily_report.xlsx";a.download=id("download-excel").download;a.click();
      } else {statusMessage="Excel 下载或版本校验失败，请刷新后重试。"; draw();}
    }
  });
  window.addEventListener("online",refresh);
  window.addEventListener("pageshow",()=>{if (Date.now()-lastCheck>15000) refresh();});
  document.addEventListener("visibilitychange",()=>{if (!document.hidden && Date.now()-lastCheck>15000) refresh();});
  setInterval(()=>{if (!document.hidden) refresh();},90000);
  refresh();
})();
