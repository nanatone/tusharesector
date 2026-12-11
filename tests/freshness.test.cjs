const test = require("node:test");
const assert = require("node:assert/strict");
const { assessDate, newer } = require("../site/freshness.js");
const cal = {from:"2026-12-09",through:"2026-12-16",open_days:["2026-12-09","2026-12-10","2026-12-11","2026-12-15","2026-12-16"]};
const snap = {trade_date:"2026-12-10",trading_calendar:cal};
test("Shanghai close cutoff and holidays",()=>{
  assert.equal(assessDate(snap,new Date("2026-12-11T01:00:00Z")).status,"current");
  assert.equal(assessDate(snap,new Date("2026-12-11T09:30:00Z")).preparing,true);
  assert.equal(assessDate(snap,new Date("2026-12-11T10:30:00Z")).status,"stale");
  assert.equal(assessDate({...snap,trade_date:"2026-12-11"},new Date("2026-12-14T12:00:00Z")).status,"current");
  assert.equal(assessDate(snap,new Date("2026-12-17T02:00:00Z")).status,"unknown");
});
test("prefer the latest revision without rolling back the trade date",()=>{
  const a={trade_date:"2026-12-10",generated_at:"2026-12-10T19:00:00+08:00"};
  assert.equal(newer({...a,generated_at:"2026-12-10T22:00:00+08:00"},a),true);
  assert.equal(newer({...a,trade_date:"2026-12-09"},a),false);
});
