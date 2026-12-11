"use strict";
(() => {
  function assessDate(snap, now = new Date()) {
    const sh = new Date(now.getTime() + 8 * 3600000).toISOString();
    const day = sh.slice(0, 10), time = sh.slice(11, 16);
    const cal = snap.trading_calendar;
    if (!cal || day < cal.from || day > cal.through || !Array.isArray(cal.open_days)) {
      return { status: "unknown", target: "", preparing: false };
    }
    const open = cal.open_days.includes(day);
    const todayReady = open && snap.trade_date === day && time >= "15:00";
    const dueToday = open && (todayReady || time >= "18:30");
    const target = cal.open_days.filter(d => d < day || (d === day && dueToday)).at(-1);
    const preparing = open && !todayReady && time >= "15:00" && time < "18:30";
    if (!target || snap.trade_date > target) return { status:"unknown", target:target || "", preparing };
    return {status: snap.trade_date === target ? "current" : "stale", target, preparing};
  }

  function newer(a, b) {
    if (!b || a.trade_date !== b.trade_date) return !b || a.trade_date > b.trade_date;
    return Date.parse(a.generated_at) > Date.parse(b.generated_at);
  }
  if (typeof module !== "undefined") {module.exports = { assessDate, newer }; return;}
  window.sectorDates = { assessDate, newer };
})();
