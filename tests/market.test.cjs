"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {readEtf, pairedRows, distribution, reversals, commonDays} = require("../site/market.js");

function day(n, pct = 0, flow = 1) {
  const d = "202612" + String(n).padStart(2, "0");
  return {trade_date:d, data_dates:{daily_dt:d, share_dt:d},
    broad:{signals:[], total_net_inflow_yi:flow},
    regime:{sector_items:[{ts_code:"123.SZ", name:"测试", pct_chg:pct, est_net_inflow_yi:flow}]}};
}
function feed(...snaps) {
  return {latest_date:snaps.at(-1).trade_date, snapshots_by_date:Object.fromEntries(snaps.map(d=>[d.trade_date,d]))};
}
const stocks = {
  trade_date:"2026-12-03",
  etf:{items:[{ts_code:"123.SH"}, {ts_code:"123.SZ",comp_up_ratio:40}, {ts_code:"123.SZ"}]},
  market:[1,2,3,4,5,6].map(i=>({date:"2026-12-0"+i,sh_pct:0,up:2,down:1,flat:1}))
};

test("按完整代码去重，不跨日、不把旧份额或无效数据当作当日申购",()=>{
  const s = day(3);
  const model = readEtf(feed(s));
  assert.equal(model.date,"2026-12-03");
  assert.equal(pairedRows(stocks,model).length,1);
  assert.equal(pairedRows(stocks,model)[0].stock.comp_up_ratio,40);
  assert.equal(pairedRows(stocks,readEtf(feed(day(2)))).length,0);
  assert.equal(pairedRows({...stocks,etf:{items:[{ts_code:"123.SZ",stale:true}]}},model).length,0);
  s.data_dates.share_dt = "20261202";
  assert.equal(readEtf(feed(s)).ready,false);
  assert.equal(pairedRows(stocks,readEtf(feed(s))).length,0);
  s.data_dates.share_dt = "20261203";
  s.data_dates.share_pending = true;
  assert.equal(readEtf(feed(s)).ready,false);
  delete s.data_dates.daily_dt;
  assert.throws(()=>readEtf(feed(s)));
  assert.throws(()=>readEtf({}));
});

test("只用已观察样本，胜率包含持平，盈亏比区分缺失、零及负值",()=>{
  const d = distribution([null,undefined,NaN,1,3,0,-1]);
  assert.deepEqual([d.n,d.win,d.mean,d.ratio],[4,50,.75,2]);
  assert.equal(distribution([1,2]).ratio,null);
  assert.equal(distribution([null]).win,null);
});

test("同日宽基序列以交易日连接，保留真实零，跳过待更新份额",()=>{
  const pending=day(2);pending.data_dates.share_pending=true;
  const rows=commonDays(stocks,feed(day(1,0,0),pending,day(3,0,-2)));
  assert.deepEqual(rows.map(x=>[x.date,x.flow,x.breadth]),[["2026-12-01",0,50],["2026-12-03",-2,50]]);
});

test("一日游使用行业 ETF 的连续交易日，剔除连续强势、缺日、窗口边缘与未到期",()=>{
  const stats = reversals(stocks,feed(day(1),day(2,2),day(3,-1),day(4,2.3),day(5,3),day(6,-3)));
  assert.deepEqual(stats.map(x=>[x.code,x.n,x.losses,x.mean]),[["123.SZ",2,1,1]]);
  assert.equal(reversals(stocks,feed(day(1,3),day(2,-2),day(3,3))).length,0);
  assert.equal(reversals(stocks,feed(day(1),day(2,2.5),day(4,-1))).length,0);
  const highIndex={...stocks,market:stocks.market.map(row=>({...row,sh_pct:1.1}))};
  assert.equal(reversals(highIndex,feed(day(1),day(2,2),day(3,-2))).length,0);
});
