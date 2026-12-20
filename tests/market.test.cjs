"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {pageFor} = require("../site/market.js");

test("合并入口只切换两个原站，默认显示国家队 ETF",()=>{
  assert.equal(pageFor(""),"etf");
  assert.equal(pageFor("#etf"),"etf");
  assert.equal(pageFor("#ashares"),"ashares");
  assert.equal(pageFor("#unknown"),"etf");
});

test("已分享的分栏链接打开对应原站",()=>{
  for (const tab of ["overview","funds","tail","holders","premium"]) assert.equal(pageFor("#"+tab),"etf");
  for (const tab of ["indices","rotation","themes","earnings","stocks","review"]) assert.equal(pageFor("#"+tab),"ashares");
});
