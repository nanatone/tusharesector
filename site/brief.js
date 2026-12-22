"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const nav = document.querySelector("nav"), dialog = document.querySelector("dialog");
  const esc = s => String(s ?? "—").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const fmt = (x, n=2) => Number.isFinite(x) ? x.toLocaleString("zh-CN", {minimumFractionDigits:n,maximumFractionDigits:n}) : "—";
  const md = d => d ? d.slice(4,6)+"/"+d.slice(6) : "—";
  const clock = t => t ? t.slice(0,2)+":"+t.slice(2,4) : "—";
  const tone = n => n>0 ? "up" : n<0 ? "down" : "";
  const signed = (n, unit="%", digits=2) => Number.isFinite(n) ? '<span class="'+tone(n)+'">'+(n>0?"+":"")+fmt(n,digits)+unit+'</span>' : "—";
  const percent = x => Number.isFinite(x) ? fmt(x)+"%" : "—";
  const multiple = x => Number.isFinite(x) ? fmt(x)+"×" : "—";
  const div = (cl,html) => '<div class="'+cl+'">'+html+'</div>';
  const note = t => div("note",t);
  const intro = (code,title,desc) => div("kicker",code)+'<h1>'+title+'</h1>'+div("lead",desc);
  const tiles = rows => div("tiles",rows.map(([l,v])=>'<div><small>'+l+'</small><b>'+v+'</b></div>').join(""));
  const section = (title,html,action="") => '<section>'+div("line","<h2>"+title+"</h2>"+action)+html+'</section>';
  const grid = (l,r) => div("grid",l+r);
  const hint = (title,txt) => '<details><summary>'+title+'</summary>'+note(txt)+'</details>';
  function spark(values,color="#1e559e") {
    if (!values?.length) return "—";
    const lo=Math.min(...values),range=Math.max(...values)-lo;
    const points=values.map((v,i)=>(1+i*98/Math.max(1,values.length-1)).toFixed(1)+","+(range?22-(v-lo)*20/range:12).toFixed(1));
    return '<svg class="spark" viewBox="0 0 100 25" role="img" aria-label="从 '+fmt(values[0])+' 至 '+fmt(values.at(-1))+'"><polyline fill="none" stroke="'+color+'" stroke-width="1.6" points="'+points.join(" ")+'"/></svg>';
  }
  let snap,b,t,f,order=[],detailRows=[],detailPage=0,selected=null;
  const rows=k=>t[k]?.rows || [], count=k=>t[k]?.count ?? 0;
  const val=(key,label,fn=esc,optional=false)=>[label,r=>fn(r[key]),optional];
  const pc=(key,label,optional)=>val(key,label,x=>signed(x),optional);
  const num=(key,label,optional)=>val(key,label,x=>fmt(x),optional);
  const name=["名称",r=>esc(r.name)+(r.ts_code?'<small>'+esc(r.ts_code.slice(0,6))+'</small>':"")];
  const industry=val("industry","行业",esc,true), pct=pc("pct","今日"), ret5=pc("ret5","近5日",true);
  const vol=val("volume","量倍数",multiple), flow=val("flow","净额·亿",x=>signed(x,"")), amt=num("amount","成交·亿",true);
  const theme=["主线 / 行业",r=>esc(r.theme || r.industry),true];
  const steadyCols=[name,theme,["上涨天数",r=>r.up_days+"/"+r.days],pc("pct","今日",true),pc("return_pct","累计"),
    pc("drawdown_pct","回撤",true),val("excess_pct","超额·点",x=>signed(x,"")),["走势",r=>spark(r.spark,"#bb3c31"),true]];
  const pressureCols=[name,theme,pc("pct","今日",true),["试压",r=>r.trials.length+"次",true],num("level","压力位"),
    num("high","最高",true),num("close","收盘"),pc("distance_pct","距线"),val("volume_ratio","量倍数",multiple,true)];
  const capital=[name,industry,pct,flow,vol,amt], sector=[name,pct,vol,flow,val("size","家数",esc,true)];
  const riskCols=[name,industry,pc("high_pct","最高涨幅"),pct,pc("retreat","高点回落"),vol,flow];
  const specs={
    topics:["主线综合排名",[name,num("score","得分"),val("size","成分",esc,true),pct,val("boards","涨停"),val("leaders","成交额前三",esc,true),ret5,vol]],
    strongest:["涨幅领先的概念",[name,pct,ret5,val("breadth","上涨占比",percent),val("boards","涨停",esc,true),vol,flow,val("leader","领涨股",esc,true)]],
    weakest:["涨幅靠后的概念",[name,pct,val("breadth","上涨占比",percent),flow,vol,ret5]],
    steady:["持续上涨未涨停",steadyCols],aligned:["稳涨且命中主线",steadyCols],streak:["至少连续 5 日收涨",steadyCols],
    highs:["未封板创 20 日收盘新高",[name,pct,pc("ret5","近5日"),industry,vol]],
    divergence:["股价下跌、资金净流入",capital],
    cross:["收盘上穿 60 日均线",[name,industry,pct,num("yesterday","昨收",true),val("prev_ma","昨日均线",x=>fmt(x,3),true),
      num("close","收盘"),val("ma","均线",x=>fmt(x,3)),pc("distance","距线",true),vol]],
    bounce:["回踩 60 日均线后放量再起",[name,val("cross_date","上穿日",md),pc("lift","拉升",true),pc("drawdown","回撤",true),
      pc("gap","昨距线"),pct,val("volume1","较昨量",multiple,true),vol]],
    breakout:["收盘确认突破",pressureCols], failed:["盘中越线，收盘未站上",pressureCols],
    volume:["快速放量个股",[name,industry,vol,pct,ret5,amt,flow]],
    industry_volume:["行业放量",[name,vol,pct,flow,val("size","家数",esc,true)]],
    stock_in:["个股净流入",capital],stock_out:["个股净流出",capital],
    industry_in:["行业净流入",sector],industry_out:["行业净流出",sector],
    reversal:["冲高回落",riskCols],selloff:["放量下跌",riskCols],
    sealed:["涨停梯队",[name,industry,val("boards","连板"),val("first","首封",x=>esc(x||"—")),val("opens","开板"),pct,flow]],
    broken:["触及涨停后未封住",[name,industry,pct,val("previous","昨日板数"),flow]],
    down:["收盘跌停",[name,industry,pct,val("previous","昨日板数"),flow]],
    previous:["昨日涨停股今日表现",[name,industry,val("previous","昨日板数"),val("boards","今日板数"),pct,flow]]
  };
  function table(cols,items,compact=false,full=false){
    if (!items.length) return note("本期无符合条件的记录。");
    const cells=cols.map(([label,fn,optional])=>[label,fn,optional&&!full?' class="optional"':""]);
    const head=cells.map(([label,fn,attr])=>"<th"+attr+">"+label+"</th>").join("");
    const body=items.map(r=>"<tr>"+cells.map(([,fn,attr])=>"<td"+attr+">"+fn(r)+"</td>").join("")+"</tr>").join("");
    const html='<table'+(compact?' class="tight"':"")+'><thead><tr>'+head+'</tr></thead><tbody>'+body+'</tbody></table>';
    return full?html:div("wrap",html);
  }
  function more(key,limit,label){
    const n=rows(key).length;
    if(!n) return "";
    return '<button class="more" data-list="'+key+'">'+(label || (n>limit?(n>=50?"查看前 50":"查看全部 "+n):"查看明细"))+'</button>';
  }
  function block(key,n=5,title,preview){
    const [label,cols]=specs[key], list=rows(key);
    const suffix=count(key)>50 && list.length>50?"查看全部 "+count(key):null;
    return section(title||label, t[key]?table(preview||cols,list.slice(0,n),true):note("当日数据暂缺。"),
      "<small>"+(t[key]?fmt(count(key),0)+" 项":"暂缺")+"</small>"+more(key,n,suffix));
  }
  function refreshList(){
    const q=$("find").value.toLowerCase().trim();
    const matches=detailRows.filter(r=>[r.name,r.ts_code,r.industry,r.theme,r.leaders].some(v=>String(v||"").toLowerCase().includes(q)));
    const pages=Math.max(1,Math.ceil(matches.length/50));
    detailPage=Math.min(detailPage,pages-1);
    $("detail").innerHTML=table(specs[selected][1],matches.slice(detailPage*50,detailPage*50+50),false,true);
    $("found").textContent=(q?"匹配 "+matches.length+" 项 · ":"")+"已载入 "+detailRows.length+" / "+count(selected)+" 项";
    $("paging").innerHTML=pages>1?'<button id="prev" '+(detailPage===0?'disabled':'')+'>上一页</button>'+(detailPage+1)+' / '+pages+'<button id="next" '+(detailPage===pages-1?'disabled':'')+'>下一页</button>':"";
    $("detail").scrollTo(0,0);
  }
  $("page").addEventListener("click",event=>{
    const button=event.target.closest("[data-list]");
    if (!button) return;
    selected=button.dataset.list;detailRows=rows(selected);detailPage=0;
    $("dialog-title").textContent=specs[selected][0]+(count(selected)>detailRows.length?" · 前 "+detailRows.length:"");
    $("find").value="";refreshList();dialog.showModal();$("close").focus();
  });
  $("find").addEventListener("input",()=>{detailPage=0;refreshList()});
  dialog.addEventListener("keydown",e=>{if(e.key==="Escape"){e.preventDefault();dialog.close()}});
  $("close").onclick=()=>dialog.close();
  $("paging").onclick=e=>{if(e.target.id==="prev"||e.target.id==="next"){detailPage+=e.target.id==="next"?1:-1;refreshList()}};
  dialog.onclick=e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close()}};
  function news(n, start=0, brief=false){
    const topics=rows("topics").slice(0,5).map(r=>r.name);
    const related=f.news.filter(r=>/沪指|全市场|上证|收盘|复盘|超\d+家|创业板指|三大指数|央行|国务院|财政部/.test(r.name)||topics.some(k=>r.name.includes(k)));
    const list=(brief?related:f.news).slice(start,n);
    return list.length?div("news",list.map(r=>'<a target="_blank" rel="noopener noreferrer" href="'+esc(r.href)+'"><small>'+esc(r.time)+'　'+esc(r.tag)+'</small><span>'+esc(r.name)+'</span><small>'+esc(r.source)+' ↗</small></a>').join("")):note("该交易日暂无匹配要闻。");
  }

  function today(){
    const m=snap.market.at(-1),y=snap.market.at(-2), total=m.up+m.down+m.flat;
    const z=b.sentiment,lead=rows("strongest")[0],sh=f.indices.find(r=>r.name==="上证指数"),idx=sh?.minute;
    const factor=b.factors.slice().sort((a,b)=>Math.abs(b.diff)-Math.abs(a.diff))[0];
    const aligned=rows("aligned")[0],industry=rows("industry_volume")[0];
    const price=m.up/total>.7?"普涨":m.down/total>.7?"普跌":m.up>m.down?"上涨家数占优":"下跌家数占优";
    const strength=lead && lead.pct>0?"，"+esc(lead.name)+"领涨概念板块":"";
    const strip=(link,key,txt)=>div("strip",'<a href="#'+link+'">'+key+'</a><span>'+txt+'</span>');
    const main=lead?esc(lead.name)+"等权 "+signed(lead.pct)+"，"+lead.boards+" 只涨停。前五主线合计 "+b.stats.limit_appearances+" 次涨停记录，去重后 "+b.stats.limit_unique+" 只。":"主线数据待补齐。";
    const delta=m.turnover_yi-y.turnover_yi;
    const headline=intro("01　市场概览",price+strength,
      "上涨 "+fmt(m.up,0)+" 家，下跌 "+fmt(m.down,0)+" 家。成交额较前日"+(delta>=0?"增加 ":"减少 ")+fmt(Math.abs(delta),0)+" 亿元。");
    const stats=tiles([["市场情绪",z.score+' <small style="display:inline">'+z.sentiment+'</small>'],["成交额 · 亿",fmt(m.turnover_yi,0)],
      ["涨停 · 含 ST",'<span class="up">'+count("sealed")+'</span>'],["跌停",'<span class="down">'+count("down")+'</span>'],
      ["最高连板",z.height+" 板"],["封板率",percent(z.seal_rate)]]);
    const summary=strip("risk","盘中",idx?"上证 "+clock(idx.low[0])+" 见低点 "+fmt(idx.low[1])+"，"+clock(idx.high[0])+" 见高点 "+fmt(idx.high[1])+"。尾盘 30 分钟 "+signed(idx.last30)+"。":"当日分时暂缺。收盘站上 20 日均线的个股占 "+percent(b.today.values[2])+"。")+
      strip("themes","主线",main)+strip("money","量能",(industry?esc(industry.name)+"成交量为前五日均量的 "+multiple(industry.volume)+"。":"")+"全市场有 "+count("volume")+" 只活跃股量能达到 2 倍。")+
      strip("style","风格",factor?esc(factor.name)+"因子分化最大，"+esc(factor.diff>0?factor.left:factor.right)+"组领先 "+fmt(Math.abs(factor.diff))+" 个百分点。":"因子样本不足。")+
      strip("steady","盲点","稳步上涨 "+count("steady")+" 只，命中主线 "+count("aligned")+" 只。"+(aligned?esc(aligned.name)+"近 "+aligned.days+" 日中有 "+aligned.up_days+" 天上涨，累计 "+signed(aligned.return_pct)+"。":""))+
      strip("pressure","突破",count("breakout")+" 只收盘站上长期压力位，另有 "+count("failed")+" 只盘中越线后回落。");
    const indices=table([name,num("close","收盘"),pct,ret5,pc("ret20","近20日",true),
      ["今日分时",r=>spark(r.minute?.prices,"#263d56")],["近22日",r=>spark(r.spark),true],
      ["尾盘30分",r=>signed(r.minute?.last30),true]],f.indices,true);
    return headline+stats+div("breadth",[m.up,m.flat,m.down].map(v=>'<i style="flex:'+v+'"></i>').join(""))+
      div("wide",'<small class="up">上涨 '+m.up+'</small><small>平盘 '+m.flat+'</small><small class="down">下跌 '+m.down+'</small>')+
      section("收盘速读",summary,"<small>点击栏目名查看明细</small>")+
      section("主要指数",indices,"<small>腾讯分时 · Tushare 日线</small>")+
      section("当日要闻",news(3,0,true),'<a href="#style">更多事件 ↗</a>')+
      hint("情绪分怎样计算","上涨家数占全市场比例占 65%，（涨停数＋5）÷（涨停数＋跌停数＋10）占 35%。25、42、58、75 分为分界。这一项描述当日市场情绪，和原看板的风控评分分别计算。");
  }
  function risk(){
    const cols=b.dates.slice(-5).map((d,i)=>[md(d),r=>{
      const x=r.excess[i],rgb=x>0?"199,66,36":"19,91,171";
      return '<div class="heat" style="margin:-4px -4px;padding:4px;background:rgba('+rgb+','+Math.min(.28,.025+Math.abs(x)*.039)+')">'+signed(x,"")+'</div>';
    }]);
    specs.rotation=["主题轮动",[name,...cols,["跑赢",r=>r.wins+"/5"],val("shift","涨幅名次变化",x=>signed(x,"",0),true),val("state","状态",esc,true)]];
    const focus=rows("topics").slice(0,5);
    const data=["5 日均线","10 日均线","20 日均线","20 日新高","20 日新低"].map((name,i)=>({name,
      value:b.today.values[i],sample:b.today.samples[i],change:b.today.values[i]-b.prior.values[i],i}));
    const w=table([name,["今日",r=>r.i<3?fmt(r.value,1)+"%":fmt(r.value,0)+" 只"],
      ["较前日",r=>signed(r.change,r.i<3?" 点":" 只",r.i<3?1:0)],val("sample","样本")],data);
    const foreign=table([name,num("price","报价"),pc("after","15时后"),val("at","北京时间",clock)],f.foreign);
    return intro("02　市场宽度与风险","哪些题材连续跑赢市场",
        "每格表示板块当日等权涨幅减去全市场等权涨幅，单位为百分点。红色跑赢，蓝色跑输。")+
      section("五大主线近 5 日",table(specs.rotation[1],focus,true),"<small>按今日主线评分排序</small>")+
      block("rotation",5,"持续跑赢榜")+note("按报告日成分回算，先看近 5 日跑赢天数，再按当日超额排序。名次变化为当日等权涨幅排名较前日上升的位数。")+
      hint("状态如何区分","当日跑输或持平标为回落。当天跑赢且近 5 日至少 4 日跑赢标为持续强势，其余由昨日不占优转为今日跑赢的标为新转强。标签按本页定义，不能据此推断明日涨跌。")+
      grid(section("市场宽度",w+note("均线为收盘站上均线的比例。新高、新低与此前 20 个收盘比较，使用每日涨跌幅连乘后的价格路径。")),
        section("A 股收盘后",foreign+note("港股取腾讯行情，海外期指取 Yahoo Finance 同日 5 分钟报价，与北京时间 15:00 相比。缺少同日基准则略去。")))+
      block("reversal",4)+block("selloff",4)+note("冲高回落要求盘中至少上涨 5% 且从最高价回落至少 5%。放量下跌要求成交量达到前 5 日均量的 2 倍且收跌至少 2%。");
  }
  function themes(){
    const lead=rows("topics")[0],n=b.stats,tracked=snap.daily_leaders?.tracking||[];
    return intro("03　主线与概念",lead?esc(lead.name)+"综合得分居首":"当日主线暂缺",
      lead?"前五主线有 "+n.appearances+" 条成分记录，去重后 "+n.unique+" 只。"+n.limit_appearances+" 次涨停记录对应 "+n.limit_unique+" 只股票，避免重复计算。":"当日成分数据未通过核验。")+
      block("topics",5,"今日主线")+note("当日等权涨幅、上涨占比、近 5 日累计涨幅均值、成交量倍数、涨停数分别取百分位，权重为 30%、20%、20%、15%、15%。每个概念至少 5 只成分有行情，且当日收涨、上涨占比不低于一半。")+
      section("前期主线跟踪",table([name,val("status","状态"),pct,num("score","得分"),ret5,val("limit_count","涨停")],tracked,true),'<a href="index.html#daily-leaders">看板明细 ↗</a>')+
      block("strongest",6)+block("weakest",5)+note("以当日东方财富概念成分计算，已排除交易筛选类标签。资金按股票汇总，覆盖不足 80% 留空，不同概念之间不可直接相加。");
  }
  function steady(){
    const r=rows("aligned")[0]||rows("steady")[0];
    const review=b.review.find(r=>r.name==="稳步上涨"&&r.horizon===1);
    return intro("04　盲点雷达","没有涨停，也在稳步走强","优先列出命中今日主线且最近连续 5 日上涨的股票。")+
      tiles([["稳步上涨",count("steady")],["命中主线",count("aligned")],["其中连涨 5 日",b.stats.both],["未封板创新高",count("highs")]])+
      (r?div("blurb","<b>"+esc(r.name)+"</b>　"+r.up_days+" / "+r.days+" 日上涨，累计 "+signed(r.return_pct)+"，最大回撤 "+percent(r.drawdown_pct)+"，超过全市场中位数 "+fmt(r.excess_pct)+" 个百分点。"):"")+
      block("steady",10)+div("wide",more("aligned",0,"主线交集 "+count("aligned")+" 只")+more("streak",0,"至少连续 5 日上涨 "+count("streak")+" 只"))+
      note("近 5 日至少涨 4 天、累计 ≥3%，或近 10 日至少涨 7 天、累计 ≥6%。入选窗口无收盘涨停，单日涨幅 ≤5%，收盘最大回撤 ≤2.5%。前 5 日均额 ≥5,000 万元。剔除 ST 和退市整理股。两组均符合时展示 10 日，连涨天数最多统计 10 天。")+
      (review?.count?div("blurb",'<a href="#review">昨日回看 ↗</a>　'+review.count+' 只可比，'+review.up+' 只收涨，平均 '+signed(review.mean)+'，中位数 '+signed(review.median)+'，市场等权 '+signed(review.benchmark)+'。'):"")+
      grid(block("highs",5,null,[name,pct,pc("ret5","近5日")]),block("divergence",5,null,[name,pct,flow]))+
      note("收盘新高采用日涨跌幅连乘，超过此前 20 个交易日的最高收盘，前 5 日日均成交额 ≥5,000 万元。价跌净流入组当日成交额 ≥1 亿元，资金为东方财富估算。两组均剔除 ST 与退市整理股。");
  }
  function ma(){
    const n=b.stats,r=rows("bounce")[0];
    return intro("05　盲点雷达","60 日均线上穿与回踩","检查收盘是否跨过均线，同时寻找上穿后拉升、回撤守线、再度放量上涨的股票。")+
      tiles([["当日上穿",count("cross")],["上穿且收涨",n.cross_up],["上穿量 ≥1.5 倍",n.cross_vol],["回踩再起",count("bounce")]])+
      block("bounce",5)+(r?div("blurb",esc(r.name)+" 于 "+md(r.cross_date)+" 上穿，"+md(r.peak_date)+" 见收盘高点，至昨日回撤 "+percent(r.drawdown)+"，昨收高于均线 "+percent(r.gap)+"。"):"")+
      note("过去 40 日上穿后收盘守线。至少再涨 2 天，峰值较上穿日高 ≥5% 且较当时均线高 ≥8%。随后至少跌 2 天，至昨回撤 ≥5%。确认日收涨 ≥5%，量高于昨日及此前 5 日均量。")+
      hint("回踩位置与样本","昨收在均线上方 3% 内，或昨收在上方 6% 内且确认日最低价不高于当日均线的 103%。使用连续 101 个交易日行情，可判定 "+n.bounce_sample+" 只。")+
      block("cross",10)+note("前收盘不高于当时 60 日均线，今日收盘高于今日 60 日均线。连续 61 日可判定 "+n.cross_sample+" 只，按成交量相对于前 5 日均量的倍数排序。");
  }

  function pressure(){
    order=[...rows("breakout"),...rows("failed")];
    const chooser='<select id="pick" aria-label="切换个股压力位图">'+order.map((r,i)=>'<option value="'+i+'">'+esc(r.name)+' · '+(r.status==="close"?"收盘突破":"盘中越线")+'</option>').join("")+'</select>';
    return intro("06　盲点雷达","突破长期压力线","此前 90 个交易日，至少 3 次独立试压。收盘严格高于压力位才算突破，不设放量门槛。")+
      (order.length?section("试压与收盘位置",'<div id="chart" aria-live="polite"></div>',chooser):"")+
      block("breakout",6)+block("failed",4)+
      note("每个波峰高于前后各两日，保留距最高波峰 3% 内的高点。相邻试压至少间隔 5 个交易日，期间收盘较两峰较低者回落 ≥3%。首末试压相隔 ≥20 个交易日。从首次试压到昨天收盘均未站上试压高点均价。")+
      hint("样本与原看板的区别","本页按全市场连续 91 日行情核算，可判定 "+b.stats.pressure_sample+" 只。原看板保留非 ST 筛选。图中历史价格按逐日前收盘参考价复权至当日，量倍数为当日成交量相对此前 5 日均量。");
  }
  function plot(){
    const box=$("chart");
    if (!box) return;
    const r=order[Number($("pick").value)], prices=r.line;
    const w=Math.max(270,box.clientWidth), h=w<480?245:310, left=46, right=w-12,bottom=h-88;
    const x=i=>left+(right-left)*i/(prices.length-1);
    const lo=Math.min(...prices),hi=Math.max(...prices,r.high,...r.trials.map(p=>p[1]));
    const y=p=>17+(hi-p)*(bottom-17)/(hi-lo||1);
    let svg='<svg role="img" aria-label="前复权收盘、试压高点和成交量" viewBox="0 0 '+w+' '+h+'">';
    const line=(a,b,c,d,color,dash="")=>'<line x1="'+a+'" y1="'+b+'" x2="'+c+'" y2="'+d+'" stroke="'+color+'" stroke-dasharray="'+dash+'"/>';
    const text=(a,b,s,anchor="end")=>'<text x="'+a+'" y="'+b+'" text-anchor="'+anchor+'">'+esc(s)+'</text>';
    const dot=(a,b,color)=>'<circle cx="'+a+'" cy="'+b+'" r="4.1" fill="'+color+'" stroke="white"/>';
    for(let i=0;i<=4;i++){
      const p=lo+i*(hi-lo)/4;
      if(Math.abs(y(p)-y(r.level))<17) continue;
      svg+=line(left,y(p),right,y(p),"#d5dfeb","3 3")+text(left-6,y(p)+4,fmt(p));
    }
    const ticks=w<480?[0,30,60,90]:[0,22,45,67,90];
    ticks.forEach(i=>{svg+=text(x(i),h-5,md(b.dates[i]),i===90?"end":i===0?"start":"middle")});
    svg+='<polyline fill="none" stroke="#15477c" stroke-width="1.7" stroke-linejoin="round" points="'+prices.map((v,i)=>x(i)+","+y(v)).join(" ")+'"/>';
    svg+=line(left,y(r.level),right,y(r.level),"#bd790c")+text(left-6,y(r.level)+4,fmt(r.level));
    for(const [d,p] of r.trials){
      const i=b.dates.indexOf(d);
      svg+=line(x(i),y(p),x(i),y(prices[i]),"#bc7908","3 2")+dot(x(i),y(p),"#bf7604");
    }
    svg+=line(right,y(r.high),right,y(r.close),"#263d55")+dot(right,y(r.close),r.status==="close"?"#bc3b2a":"#126c87");
    const bottomV=h-28,peak=Math.max(...r.vols,1);
    svg+=line(left,bottom+10,right,bottom+10,"#d4dfec")+text(left-7,bottomV-12,"量");
    r.vols.forEach((v,i)=>{
      const j=prices.length-r.vols.length+i,height=v/peak*44;
      svg+='<rect x="'+(x(j)-(right-left)/246)+'" y="'+(bottomV-height)+'" width="'+((right-left)/123)+'" height="'+height+'" fill="'+(j>0 && prices[j]>=prices[j-1]?"#de7664":"#799cca")+'"/>';
    });
    svg+="</svg>";
    box.innerHTML=div("legend","<b>"+esc(r.name)+" "+esc(r.ts_code.slice(0,6))+"</b><span>压力 <b class=\"gold\">"+fmt(r.level)+"</b>　最高 "+fmt(r.high)+"　收盘 "+fmt(r.close)+"</span><span>收盘距线 "+signed(r.distance_pct)+"　量倍数 "+multiple(r.volume_ratio)+"</span>")+
      svg+div("caption","蓝线为收盘价，金点为试压高点，金线为均价。下方为近 "+r.vols.length+" 个交易日成交量。")+
      div("blurb","<b>"+r.trials.length+" 次试压，首末相隔 "+r.span+" 个交易日。</b> "+r.trials.map(([d,p])=>md(d)+" 为 "+fmt(p)+" 元").join("，")+"。");
  }
  function money(){
    const n=b.stats;
    return intro("07　成交与资金","放量方向与资金流向","个股主力净额采用东方财富估算，单位为亿元，已覆盖 "+n.flows+" 只。行业按证券行业分类汇总。")+
      block("volume",7)+note("成交额 ≥1 亿元，成交量相对前 5 日均量的倍数取两位小数后 ≥2.00，剔除 ST 与退市整理股。")+
      block("industry_volume",5)+
      grid(block("stock_in",5,null,[name,pct,flow]),block("stock_out",5,null,[name,pct,flow]))+
      grid(block("industry_in",5,null,[name,pct,flow]),block("industry_out",5,null,[name,pct,flow]))+
      note("板块量倍数使用连续有行情的成分股合计量。行业资金覆盖低于 80% 时不参与排名。数据商口径不同可能导致净额差异，估算值无法证明机构真实买卖。")+
      section("ETF 份额验证",table([name,pct,pc("share_1d_pct","份额日变动"),pc("share_5d_pct","份额5日变动"),val("share_date","份额日期")],
        snap.etf.items.filter(r=>!r.stale && Number.isFinite(r.share_1d_pct)).sort((a,b)=>Math.abs(b.share_1d_pct)-Math.abs(a.share_1d_pct)).slice(0,6),true),
        '<a href="index.html#sec-etf">完整 ETF 看板 ↗</a>')+note("按份额日变化幅度排序，份额日期与行情可能不同。份额变化不能识别申购方。");
  }
  function review(){
    const first=b.review[0], track=b.followups;
    t.followups={count:track.length,rows:track};
    specs.followups=["历史主线超额",[name,val("date","入榜日",md),...["1","3","5"].map(n=>val("day"+n,n+"日超额",x=>signed(x," 点")))]];
    return intro("08　筛选回看","此前入选的股票，今天表现如何",
      first.count?md(first.date)+" 稳步上涨股中 "+first.up+" / "+first.count+" 只上涨，等权平均 "+signed(first.mean)+"，相对全市场 "+signed(first.excess," 个百分点")+"。":"暂无可比稳涨股。")+
      section("收盘到收盘",table([["筛选",r=>esc(r.name)],val("date","入选日",md),["间隔",r=>r.horizon+" 日"],
        ["上涨 / 可比",r=>r.up+" / "+r.count],pc("mean","均值"),pc("median","中位数"),pc("benchmark","市场"),
        val("excess","超额·点",x=>signed(x,"")),num("payoff","盈亏比"),["来源",r=>r.name==="涨停"?"日线":r.archived?"当日归档":"历史回算"]],b.review,true))+
      note("各组截止同一报告日，入选日不同。使用完整区间的可比样本，市场为同期可比 A 股等权收益。盈亏比为盈利股平均涨幅除以亏损股平均跌幅绝对值。无历史归档时使用报告日股票资料回算并标注。")+
      section("次日开盘起算",table([name,val("date","入选日",md),val("horizon","交易日"),val("tradable","可比数"),pc("open_mean","开盘至今均值")],b.review,true))+
      note("剔除次日无有效开盘价、开盘已封涨停或涨停价无法核查的股票。未考虑费用、滑点、排队及 T+1 卖出限制，不等于可执行回报。")+
      section("历次主线入榜后",track.length?table(specs.followups[1],track.slice(0,10),true):note("已开始按交易日保存主线成分，下一完整交易日开始显示首批结果。"),track.length>10?more("followups",10,"查看全部 "+track.length):"")+
      note("按入榜日成分跟踪相对全市场的等权超额，保留近 20 个交易日。未走满的窗口留空。");
  }
  function ladder(){
    const z=b.sentiment,prev=b.review.find(r=>r.name==="涨停"&&r.horizon===1);
    return intro("09　涨停梯队","最高 "+z.height+" 板，"+z.first+" 只首板，"+(count("sealed")-z.first)+" 只连板",
      "昨日涨停股中，今天有 "+prev.count+" 只可比，"+prev.up+" 只收涨，平均 "+signed(prev.mean)+"。")+
      tiles([["涨停",count("sealed")],["炸板",count("broken")],["封板率",percent(z.seal_rate)],...z.promotions.map(([a,c],i)=>[(i+1)+" 进 "+(i+2),c?a+" / "+c:"—"])])+
      block("sealed",10)+note("含 ST，按逐日实际收盘价与交易所涨停价核算，停牌不跨日累计。晋级只比较昨日同一批股票。首封和开板次数由同花顺补充。原看板情绪区继续剔除 ST。")+
      block("previous",6)+grid(block("broken",6),block("down",6))+
      note("盘中触及涨停、收盘低于涨停价计入炸板。跌停按实际收盘等于当日跌停价统计。");
  }

  function derivatives(){
    const basis=f.basis, months=[...new Set(basis.map(x=>x.name.slice(2)))].sort();
    const front=basis.filter((r,i)=>basis.findIndex(v=>v.index===r.index)===i);
    const curve=front.map(r=>({name:r.index,rows:basis.filter(v=>v.index===r.index)}));
    return intro("10　股指期货与期权","股指期货升贴水与期权波动",
      front.length?front.length+" 个近月合约中有 "+front.filter(r=>r.basis<0).length+" 个贴水。基差和波动率均按当日收盘计算。":"当日中金所数据暂缺。")+
      section("近月期货",table([name,num("spot","现货"),num("close","期货"),val("basis","基差",x=>signed(x,"")),pc("pct","升贴水率"),val("change","基差变化",x=>signed(x,"")),pc("annual","年化"),val("days","余天"),val("oi","持仓",x=>fmt(x,0)),val("oi_change","日增减",x=>signed(x,"",0))],front,true))+
      note("基差为期货减现货。年化升贴水率按 365 天折算，剩余不足 7 日不计算。基差变化按同一合约对比上一交易日。")+
      section("各到期月升贴水率",table([name,...months.map(m=>["20"+m.slice(0,2)+"."+m.slice(2),r=>signed(r.rows.find(v=>v.name.endsWith(m))?.pct)])],curve,true))+
      section("期权隐含波动率",table([name,val("days","余天"),val("strike","行权价"),val("iv","平值 IV",percent),
        val("change","IV 变化",x=>signed(x,"")),val("rv","RV20",percent),val("gap","IV−RV",x=>signed(x,"")),
        val("skew","偏度",x=>signed(x,"")),num("vol_pcr","成交 PCR"),num("oi_pcr","持仓 PCR")],f.options,true))+
      note("按 Tushare 中金所日线，取剩余至少 7 天的最近两期。IV 为按期权平价关系估算远期后，以 Black-76 模型、假设年利率 1.5% 反推的平值看涨和看跌隐含波动率均值。RV20 为指数 20 日对数收益年化波动率。")+
      hint("偏度与 PCR","偏度为接近远期价格下方 5% 的看跌 IV 与上方 5% 的看涨 IV 之差。IV 变化、IV−RV 和偏度均为百分点。PCR 为同月份看跌与看涨的成交量或持仓量之比。隐含波动率不指示方向。");
  }
  function style(){
    return intro("11　风格与事件","八类风格因子与当日要闻","按上一交易日可见的特征排序，比较两端各 20% 股票在报告日的等权涨幅。")+
      section("核心因子",table([name,val("left","左组"),pc("a","今日"),val("right","右组"),pc("b","今日"),
        val("diff","左减右·点",x=>signed(x,"")),val("size","每组样本")],b.factors,true))+
      note("依次使用昨日总市值、正 PE（TTM）、正 PB、前 5 日涨幅、前 5 日日均成交额、前 20 日涨幅、前 20 日日收益标准差、前 5 日均量除以此前 15 日均量。剔除 ST 与退市整理股，缺数个股不参与相应因子。")+
      section("政策与市场事件",news(7)+(f.news.length>7?hint("展开其余 "+(f.news.length-7)+" 条",news(50,7)):""),"<small>北京时间 · 截至 17:30</small>")+
      note("新浪财经要闻按标题关键词筛选，点击查看原文。新闻按发布时间排列，不表示股价波动的原因。");
  }
  const pages={today:["速读",today],risk:["轮动风险",risk],themes:["主线",themes],steady:["稳步上涨",steady],
    ma:["60日均线",ma],pressure:["压力突破",pressure],money:["量价资金",money],review:["昨日回看",review],
    ladder:["涨停梯队",ladder],derivatives:["期指期权",derivatives],style:["风格要闻",style]};
  function show(){
    if(!b) return;
    const id=Object.hasOwn(pages,location.hash.slice(1))?location.hash.slice(1):"today";
    dialog.close();
    $("page").innerHTML=pages[id][1]();
    document.title=pages[id][0]+" · 每日收盘速读 "+snap.trade_date;
    for(const a of nav.children){
      if(a.hash==="#"+id){
        a.setAttribute("aria-current","page");
        nav.scrollLeft=a.offsetLeft-nav.offsetLeft-(nav.clientWidth-a.clientWidth)/2;
      }else a.removeAttribute("aria-current");
    }
    if($("pick")){$("pick").onchange=plot;plot()}
    window.scrollTo(0,0);
  }
  async function load(){
    let data,manifest;
    if(location.protocol==="file:"){
      const script=document.createElement("script");script.src="data/offline.js";
      await new Promise((ok,fail)=>{script.onload=ok;script.onerror=fail;document.head.append(script)});
      const bundle=window.sectorOffline;manifest=bundle.manifest;
      const compressed=Uint8Array.from(atob(bundle.gzip),c=>c.charCodeAt(0));
      data=await new Response(new Blob([compressed]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
      delete window.sectorOffline;
    }else{
      manifest=await (await fetch("data/latest.json",{cache:"no-store"})).json();
      const res=await fetch("data/snapshot.json?v="+encodeURIComponent(manifest.snapshot_sha256),{cache:"no-store"});
      if(!res.ok) throw Error("snapshot");
      data=await res.arrayBuffer();
    }
    if(globalThis.crypto?.subtle){
      const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),v=>v.toString(16).padStart(2,"0")).join("");
      if(hash!==manifest.snapshot_sha256) throw Error("hash");
    }
    snap=JSON.parse(new TextDecoder().decode(data));
    if(!snap.closing || snap.closing.date!==snap.trade_date.replaceAll("-","") || manifest.trade_date!==snap.trade_date ||
       manifest.generated_at!==snap.generated_at) throw Error("date");
    b=snap.closing;t=b.tables;f=b.feeds;
    nav.innerHTML=Object.entries(pages).map(([key,[label]])=>'<a href="#'+key+'">'+label+'</a>').join("");
    $("date").textContent=snap.trade_date;
    const freshness=sectorDates.assessDate(snap);
    $("notice").textContent=freshness.status==="current"?(freshness.preparing?"今日收盘数据准备中，当前为上一期。":""):
      "正在查看 "+snap.trade_date+" 的历史复盘。"+(freshness.target?"应到交易日 "+freshness.target+"。":"交易日历待核实。");
    $("stamp").textContent="行情日期 "+snap.trade_date+"　生成于 "+new Date(snap.generated_at).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false})+"（北京时间）　Tushare · 东方财富 · 同花顺";
    document.querySelector("footer").hidden=false;
    show();
  }
  window.addEventListener("hashchange",show);
  window.addEventListener("resize",plot);
  load().catch(error=>{console.error(error);$("notice").textContent="该版本的速读数据未通过核对。请刷新或返回原看板。"});
})();
