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
  const sina=val("sina","新浪·亿",x=>signed(x,""));
  const industry=val("industry","行业",esc,true), pct=pc("pct","今日"), ret5=pc("ret5","近5日",true);
  const vol=val("volume","量倍数",multiple), flow=val("flow","东财·亿",x=>signed(x,"")), amt=num("amount","成交·亿",true);
  const insight=$("insight");
  $("dismiss").onclick=()=>insight.close();
  function openInsight(title,html){
    $("insight-title").textContent=title;
    $("insight-body").innerHTML=html;
    if(!insight.open) insight.showModal();
    insight.scrollTop=0;
    $("dismiss").focus();
  }
  const rate=(n,d)=>d?100*n/d:null;
  const studyLink=(text,tab,term="")=>b.history?'<button class="jump" data-study="'+tab+'" data-term="'+esc(term)+'">'+text+'</button>':"";
  const oneDay=["一日游率",r=>{
    const z=b.history?.boards[r.code];
    return z?.obs?studyLink(percent(rate(z.down,z.obs))+(z.obs<10?"*":""),"boards",r.name):"—";
  }];
  const related=["关联题材",r=>r.related?.length?'<button class="jump tag" data-tags="'+esc(r.ts_code)+'">'+esc(r.related[0])+
    (r.related.length>1?" +"+(r.related.length-1):"")+'</button>':"—",true];
  const chartName=["名称 · 图",r=>r.plot?'<button class="jump" data-plot="'+esc(r.ts_code)+'">'+esc(r.name)+'</button><small>'+esc(r.ts_code.slice(0,6))+'</small>':name[1](r)];
  const metric=(m,h)=>{
    const v=m[h]||{}, n=v.n||0;
    return {n,win:rate(v.wins,n),odds:v.wins&&v.losses?(v.profit/v.wins)/(v.loss/v.losses):null,
      mean:n?(v.profit-v.loss)/n:null,pending:m.total-(v.due||0),excluded:(v.due||0)-n};
  };
  function study(tab,term=""){
    const data=b.history,board=tab==="boards";
    const date=d=>d.slice(0,4)+"-"+d.slice(4,6)+"-"+d.slice(6);
    const hintLine=board?"板块等权涨幅 ≥2%，跑赢市场 ≥1 个百分点，上涨占比 ≥60%。按当日成分固定跟踪，至少 5 股且覆盖 ≥80%。一日游率为首次转强后次日等权收跌次数 ÷ 次日可比次数。":
      "同股同模型连续出现只计首日。价跌净流入与净额排名采用东方财富。风险观察组也按做多计算。";
    const options=board?'<option value="flash">一日游率从高到低</option>':"";
    openInsight("历史胜率、赔率与一日游率",div("study-bar",
      '<button data-study="models" aria-pressed="'+!board+'">选股模型</button><button data-study="boards" aria-pressed="'+board+'">题材板块</button>'+
      '<select id="horizon" aria-label="退出日">'+[2,3,5].map(h=>'<option value="'+h+'">T+'+h+' 收盘</option>').join("")+'</select>'+
      '<select id="sort-by" aria-label="排序">'+options+'<option value="mean">平均收益从高到低</option><option value="win">胜率从高到低</option><option value="odds">赔率从高到低</option><option value="n">样本从多到少</option></select>'+
      '<select id="min-n" aria-label="最少可比样本"><option value="-1">优先 ≥10 次</option><option value="0">全部样本</option>'+[5,10,30,100].map(n=>'<option value="'+n+'">至少 '+n+' 次</option>').join("")+'</select>'+
      '<input id="study-find" type="search" placeholder="搜索'+(board?"题材或代码":"选股模型")+'" aria-label="搜索历史统计">')+
      div("note",date(data.start)+" 至 "+date(data.asof)+" · 全市场 · "+hintLine)+
      '<div id="study-count" aria-live="polite"></div><div id="study-table"></div>'+
      note("T 日收盘确认，T+1 开盘起算。开盘涨停、缺有效报价或涨停价无法核实的样本剔除。胜率为正收益占可比样本的比例，赔率为平均盈利 ÷ 平均亏损绝对值，缺一侧时留空。浅色标记样本少于 10 次。未扣费和滑点。")+
      (board?note("板块收益对符合开盘条件的成分等权，参与比例不足 80% 或持有期行情不齐则剔除。次日收跌与持有收益分别计算，样本数可能不同。"):""));
    $("study-find").value=term;
    const entries=Object.entries(data[tab]);
    function render(){
      const h=$("horizon").value, sort=$("sort-by").value, q=$("study-find").value.trim().toLowerCase(), min=+$("min-n").value;
      const sampleCount=r=>sort==="flash"?r.obs:r.n;
      const list=entries.map(([key,r])=>({name:r.name||key,key,...r,...metric(r,h),flash:rate(r.down,r.obs)}))
        .filter(r=>(r.name+" "+r.key).toLowerCase().includes(q) && sampleCount(r)>=min)
        .sort((x,y)=>(min<0?Number(sampleCount(x)<10)-Number(sampleCount(y)<10):0)||(y[sort]??-Infinity)-(x[sort]??-Infinity)||y.n-x.n||x.name.localeCompare(y.name,"zh"));
      const sample=n=>n<10?'<span class="thin">'+n+'</span>':n;
      const columns=[name, val("total","触发"),...(board?[["次日跌 / 可比",r=>r.down+" / "+sample(r.obs)],val("flash","一日游率",percent)]:[]),
        val("n","可比",sample),val("win","胜率",percent),val("odds","赔率",multiple),pc("mean","平均收益"),
        val("pending","未到期"),val("excluded","已剔除")];
      const total=field=>list.reduce((s,r)=>s+(r[field]||0),0);
      $("study-count").textContent=list.length+" / "+entries.length+(board?" 个题材":" 组模型")+"　T+"+h+" 可比 "+fmt(total("n"),0)+" 次"+
        (board?"　次日收跌 "+fmt(total("down"),0)+" / "+fmt(total("obs"),0)+"　"+percent(rate(total("down"),total("obs"))):"");
      $("study-table").innerHTML=table(columns,list,false,true);
      $("study-table").scrollTop=0;
    }
    for(const id of ["horizon","study-find","sort-by","min-n"]) $(id).oninput=render;
    render();
  }
  function historyPlot(dates,lines,markers=[]){
    const all=lines.flatMap(l=>l[1]), low=Math.min(...all), high=Math.max(...all), span=high-low||1;
    const x=i=>52+692*i/Math.max(1,dates.length-1), y=v=>28+(high-v)/span*190;
    let svg='<svg class="study-plot" role="img" aria-label="'+esc(lines.map(l=>l[0]).join("、"))+'" viewBox="0 0 800 255">';
    for(let i=0;i<=4;i++){
      const v=high-span*i/4;
      svg+='<path stroke="#dbe3ef" d="M52 '+y(v)+'H744"/><text x="45" y="'+(y(v)+5)+'" text-anchor="end">'+fmt(v,lines.length===1?0:2)+'</text>';
    }
    for(const i of new Set([0,Math.floor(dates.length/2),dates.length-1])){
      svg+='<text x="'+x(i)+'" y="242" text-anchor="middle">'+md(dates[i])+'</text>';
    }
    for(const [label,values,color] of lines){
      svg+='<polyline fill="none" stroke="'+color+'" stroke-width="2.6" points="'+values.map((v,i)=>x(i)+","+y(v)).join(" ")+'"/>';
    }
    for(const [d,label] of markers){
      const i=dates.indexOf(d);
      if(i<0) continue;
      const cy=y(lines[0][1][i]);
      svg+='<path stroke="#56718b" stroke-dasharray="3 4" d="M'+x(i)+' 25V220"/><circle r="4.5" fill="#143d72" cx="'+x(i)+'" cy="'+cy+'"/>'+
        '<text x="'+x(i)+'" y="'+(cy-11)+'" text-anchor="middle">'+esc(label)+'</text>';
    }
    return div("plot-key",lines.map(([label,,color])=>'<b style="color:'+color+'">━ '+label+'</b>').join("　"))+svg+'</svg>';
  }
  function plotStock(r){
    const p=r.plot, check=v=>v==null?"待核实":v?"守住":"盘中跌破";
    const lines=[["收盘",p.price,"#184d8e"],["MA60",p.ma,"#b56310"],["最低",p.low,"#759ab0"]];
    const signals=r.cross_date?[[r.cross_date,"上穿"],[r.peak_date,"高点"],[b.date,"再起"]]:[[b.date,"上穿"]];
    const dates=p.dates.map((date,i)=>({date,price:p.price[i],low:p.low[i],ma:p.ma[i]})).reverse();
    openInsight(r.name+" · "+r.ts_code+"　60 日均线",historyPlot(p.dates,lines,signals)+
      div("blurb",signals.map(([date,label])=>md(date)+" "+label).join("　")+"　收盘 "+fmt(r.close)+"，均线 "+fmt(r.ma,3)+"，量倍数 "+multiple(r.volume))+
      note("昨日至今日的最低价与各自均线比较，昨日"+check(p.prior_held)+"，今日"+check(p.today_held)+"。"+
        (r.cross_date?"上穿以来"+(p.held_low?"盘中也未跌破。":"曾出现盘中跌破，回踩信号按收盘守线判定。"):"")+"历史价格复权至报告日。")+
      note("关联题材　"+esc(r.related?.join("、")||"当日无匹配"))+
      hint("展开逐日价格",table([val("date","日期",md),num("price","收盘"),num("low","最低"),val("ma","MA60",x=>fmt(x,3))],dates)));
  }
  document.addEventListener("click",event=>{
    const btn=event.target.closest("[data-study],[data-tags],[data-plot],#mood");
    if(!btn) return;
    if(btn.dataset.study) return study(btn.dataset.study,btn.dataset.term);
    if(btn.id==="mood"){
      const items=b.sentiment.trend.filter(r=>Number.isFinite(r.score));
      return openInsight("近 "+items.length+" 个交易日 · 市场情绪",
        historyPlot(items.map(r=>r.date),[["情绪分",items.map(r=>r.score),"#184d8e"]],[[b.date,String(b.sentiment.score)]])+
        note("上涨占比占 65%，平滑后的涨停与跌停家数比重占 35%。情绪分与看板风控评分分开计算。")+
        table([val("date","交易日",md),val("score","当日情绪分"),val("diff","变化",x=>signed(x," 分",0))],
          items.map((r,i)=>({...r,diff:i?r.score-items[i-1].score:null})).reverse()));
    }
    const id=btn.dataset.plot||btn.dataset.tags;
    const r=["cross","bounce","steady","breakout","failed","volume","highs"].flatMap(rows).find(r=>r.ts_code===id);
    if(!r) return;
    if(btn.dataset.plot) return plotStock(r);
    openInsight(r.name+" · 当日关联题材",note("按当日概念综合得分排序。关联表示属于该题材，只有当日综合前五计入命中主线。")+
      div("tag-set",r.related.map(label=>"<span>"+esc(label)+"</span>").join("")));
  });
  const theme=["主线 / 行业",r=>esc(r.theme || r.industry),true];
  const steadyCols=[name,theme,related,["上涨天数",r=>r.up_days+"/"+r.days],pc("pct","今日",true),pc("return_pct","累计"),
    pc("drawdown_pct","回撤",true),val("excess_pct","超额·点",x=>signed(x,"")),["走势",r=>spark(r.spark,"#bb3c31"),true]];
  const pressureCols=[name,theme,related,pc("pct","今日",true),["试压",r=>r.trials.length+"次",true],num("level","压力位"),
    num("high","最高",true),num("close","收盘"),pc("distance_pct","距线"),val("volume_ratio","量倍数",multiple,true)];
  const capital=[name,industry,pct,flow,sina,vol,amt,["方向",r=>r.sina*r.flow<0?"分歧":r.sina*r.flow>0?"一致":"—"]], sector=[name,pct,vol,flow,sina,val("size","家数",esc,true)];
  const riskCols=[name,industry,pc("high_pct","最高涨幅"),pct,pc("retreat","高点回落"),vol,flow,sina,val("risk","风险类型",esc,true)];
  const specs={
    topics:["主线综合排名",[name,num("score","得分"),val("size","成分",esc,true),pct,val("boards","涨停"),val("leaders","成交额前三",esc,true),ret5,vol,oneDay]],
    strongest:["涨幅领先的概念",[name,pct,ret5,val("breadth","上涨占比",percent),val("boards","涨停",esc,true),vol,flow,sina,val("leader","领涨股",esc,true),oneDay]],
    weakest:["涨幅靠后的概念",[name,pct,val("breadth","上涨占比",percent),flow,sina,vol,ret5,amt,val("busiest","成交最大",esc,true),oneDay]],
    steady:["持续上涨未涨停",steadyCols],aligned:["稳涨且命中主线",steadyCols],streak:["至少连续 5 日收涨",steadyCols],
    highs:["未封板创 20 日收盘新高",[name,pct,pc("ret5","近5日"),industry,related,vol]],
    divergence:["价跌净流入 · 东财",capital],divergence_sina:["价跌净流入 · 新浪",capital],
    cross:["收盘上穿 60 日均线",[chartName,related,pct,num("yesterday","昨收",true),val("prev_ma","昨日均线",x=>fmt(x,3),true),
      num("close","收盘"),val("ma","均线",x=>fmt(x,3)),pc("distance","距线",true),vol]],
    bounce:["回踩 60 日均线后放量再起",[chartName,related,val("cross_date","上穿日",md),pc("lift","拉升",true),pc("drawdown","回撤",true),
      pc("gap","昨距线"),pct,val("volume1","较昨量",multiple,true),vol]],
    breakout:["收盘确认突破",pressureCols], failed:["盘中越线，收盘未站上",pressureCols],
    volume:["快速放量个股",[name,industry,related,vol,pct,ret5,amt,flow,sina]],
    industry_volume:["行业放量",[name,vol,pct,flow,sina,val("size","家数",esc,true)]],
    stock_in:["个股净流入",capital],stock_out:["个股净流出",capital],
    industry_in:["行业净流入",sector],industry_out:["行业净流出",sector],
    stock_in_sina:["个股净流入 · 新浪",capital],stock_out_sina:["个股净流出 · 新浪",capital],
    industry_in_sina:["行业净流入 · 新浪",sector],industry_out_sina:["行业净流出 · 新浪",sector],
    combined:["放量冲高回落",riskCols],reversal:["冲高回落",riskCols],selloff:["放量下跌",riskCols],
    sealed:["涨停梯队",[name,industry,val("boards","连板"),val("first","首封",x=>esc(x||"—")),["开板",r=>esc(r.opens)+(r.opens!=null?"<small>"+(r.east_opens!=null?"东财":"同花顺")+"</small>":"")],pct,flow,sina,
      val("ths_opens","同花顺开板",esc,true)]],
    broken:["触及涨停后未封住",[name,industry,pct,val("previous","昨日板数"),vol,amt,flow,sina]],
    down:["收盘跌停",[name,industry,pct,val("previous","昨日板数"),flow,sina]],
    previous:["昨日涨停股今日表现",[name,industry,val("previous","昨日板数"),val("boards","今日板数"),pct,flow,sina]]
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
    const missing=key.endsWith("_sina")&&!b.stats.sina;
    return section(title||label, t[key]&&!missing?table(preview||cols,list.slice(0,n),true):note("当日数据暂缺。"),
      "<small>"+(t[key]&&!missing?fmt(count(key),0)+" 项":"暂缺")+"</small>"+more(key,n,suffix));
  }
  function refreshList(){
    const q=$("find").value.toLowerCase().trim();
    const matches=detailRows.filter(r=>[r.name,r.ts_code,r.industry,r.theme,r.leaders,r.related].some(v=>String(v||"").toLowerCase().includes(q)));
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
  function sourceLink(label,url){
    return /^https:\/\//.test(url||"")?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>':esc(label);
  }
  function marketView(detail=false){
    const items=f.foreign||[];
    if(!items.length) return note("报告日跨市场报价暂缺。");
    const link=["来源",r=>sourceLink(r.source,r.href)];
    const identity=["市场",r=>esc(r.name)+(r.contract?"<small>"+esc(r.contract)+"</small>":"")];
    const status=val("status","状态");
    const cols=[identity,num("price","点位"),pct,pc("after","15点后"),val("at","北京",clock),status];
    const noPrices=items.every(r=>!Number.isFinite(r.price));
    const details=[identity,num("price","点位"),pc("pct","涨跌幅"),pc("after","15:00 后"),
      ["北京时间",r=>r.at?md(b.date)+" "+clock(r.at):"—"],status,link];
    const base=note("港股指数取收盘值。恒指夜市涨跌以同合约日市收盘为基准。美股期指取北京时间 17:00 至 17:30 间可用的最后一根 5 分钟线开盘价，较同合约上一交易日收盘计算。分时行情有延迟。");
    return (detail?table(details,items):div("market-box",table(noPrices?[identity,status,link]:cols,items,true)))+
      (detail?base:"")+note("15 点后按同日 15:00 至报价时刻计算。缺少基准时留空。"+
        (items.some(r=>r.status==="现货休市")?"美股现货休市，观察时段内未取得对应期指报价。":""));
  }
  function maturityCell(rate,scale){
    if(!Number.isFinite(rate)) return "—";
    const width=Math.abs(rate)*50/scale;
    return signed(rate)+'<span class="curve-bar" aria-hidden="true"><i style="left:'+(rate<0?50-width:50)+'%;width:'+width+'%;background:var(--'+(rate<0?"teal":"red")+')"></i></span>';
  }
  function sources(){
    const links=[
      ["日线","https://tushare.pro/document/2?doc_id=27"],["每日指标","https://tushare.pro/document/2?doc_id=32"],
      ["股票资料","https://tushare.pro/document/2?doc_id=25"],["东方财富概念","https://quote.eastmoney.com/center/boardlist.html#concept_board"],
      ["东方财富涨停池","https://data.eastmoney.com/ztpool/"],["东方财富资金","https://data.eastmoney.com/zjlx/"],
      ["新浪资金流向","https://vip.stock.finance.sina.com.cn/moneyflow/"],["腾讯分时","https://gu.qq.com/"],
      ["经济通恒指期货","https://www.etnet.com.hk/www/tc/futures/index.php"],["海外期指","https://finance.yahoo.com/markets/commodities/"],
      ["中金所","https://www.cffex.com.cn/"],["东方财富资讯精华","https://finance.eastmoney.com/a/cywjh.html"],
      ["新浪财经","https://finance.sina.com.cn/"]];
    return div("source-list",links.map(([name,url])=>sourceLink(name,url)).join(""))+
      note("日线、期指期权和指标由 Tushare 提供。分时与新闻以各行标注为准。链接打开来源网站，当前行情可能已变化。");
  }
  function headlineList(){
    const east=f.east_news||[], lead=east.length?east:f.news;
    const rest=lead.length>8?hint("展开其余 "+(lead.length-8)+" 条",news(50,8,false,lead)):"";
    const sina=east.length&&f.news.length?hint("新浪财经 · "+f.news.length+" 条",news(50)):"";
    return news(8,0,false,lead)+rest+sina+note((east.length?"东方财富优先展示收盘、宏观和产业要闻，并单列政策消息。":"东方财富当日要闻暂缺，显示新浪财经。")+
      "按报告日北京时间筛选，点击标题查看原文。新闻和涨跌之间未必存在因果关系。");
  }
  function news(n, start=0, brief=false, items=f.news){
    const topics=rows("topics").slice(0,5).map(r=>r.name);
    const source=brief && f.east_news?.length?f.east_news:items;
    const related=source.filter(r=>/沪指|全市场|上证|收盘|复盘|超\d+家|创业板指|三大指数|央行|国务院|财政部/.test(r.name)||topics.some(k=>r.name.includes(k)));
    const list=(brief&&related.length?related:source).slice(start,n);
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
    const stats=tiles([["市场情绪 · "+z.sentiment,'<button id="mood" class="jump" aria-label="查看近20日情绪">'+z.score+' <small>'+signed(z.change,"",0)+'</small></button>'],["成交额 · 亿",fmt(m.turnover_yi,0)],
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
    specs.focus_rotation=["持续强势与新转强",specs.rotation[1]];
    specs.rising=["新转强",specs.rotation[1]];
    const focus=rows("topics").slice(0,5);
    const data=["5 日均线","10 日均线","20 日均线","20 日新高","20 日新低"].map((name,i)=>({name,
      value:b.today.values[i],sample:b.today.samples[i],change:b.today.values[i]-b.prior.values[i],i}));
    const w=table([name,["今日",r=>r.i<3?fmt(r.value,1)+"%":fmt(r.value,0)+" 只"],
      ["较前日",r=>signed(r.change,r.i<3?" 点":" 只",r.i<3?1:0)],val("sample","样本")],data);
    const foreign=marketView();
    return intro("02　市场宽度与风险","哪些题材连续跑赢市场",
        "每格表示板块当日等权涨幅减去全市场等权涨幅，单位为百分点。红色跑赢，蓝色跑输。")+
      section("五大主线近 5 日",table(specs.rotation[1],focus,true),more("focus_rotation",0,"强势与新转强")+more("rising",0,"转强榜"))+
      block("rotation",5,"持续跑赢榜")+note("按报告日成分回算，先看近 5 日跑赢天数，再按当日超额排序。名次变化为当日等权涨幅排名较前日上升的位数。")+
      hint("状态如何区分","强势与新转强展示持续强势中今日超额前两名，以及新转强中近 5 日跑赢至少 3 日且涨幅排名上升最多的前四名。当日跑输或持平标为回落。当天跑赢且近 5 日至少 4 日跑赢标为持续强势，其余由昨日不占优转为今日跑赢的标为新转强。标签按本页定义，不能据此推断明日涨跌。")+
      grid(section("市场宽度",w+note("均线为收盘站上均线的比例。新高、新低与此前 20 个收盘比较，使用每日涨跌幅连乘后的价格路径。")),
        section("A 股收盘后",foreign,'<button class="more" id="cross-detail">行情与来源</button>'))+
      block("reversal",4)+block("selloff",4)+note(more("combined",0,"同时命中 "+count("combined")+" 只")+"　冲高回落要求盘中至少上涨 5% 且从最高价回落至少 5%。放量下跌要求成交量达到前 5 日均量的 2 倍且收跌至少 2%。");
  }
  function themes(){
    const lead=rows("topics")[0],n=b.stats,tracked=snap.daily_leaders?.tracking||[];
    return intro("03　主线与概念",lead?esc(lead.name)+"综合得分居首":"当日主线暂缺",
      lead?"前五主线有 "+n.appearances+" 条成分记录，去重后 "+n.unique+" 只。"+n.limit_appearances+" 次涨停记录对应 "+n.limit_unique+" 只股票，避免重复计算。":"当日成分数据未通过核验。")+
      block("topics",5,"今日主线")+note("当日 "+(n.themes||0)+" 个概念，"+(n.ranked||0)+" 个有可比行情。按当日等权涨幅、上涨占比、近 5 日累计涨幅均值、成交量倍数、涨停数分别取百分位，权重为 30%、20%、20%、15%、15%。每个概念至少 5 只成分有行情，且当日收涨、上涨占比不低于一半。")+
      section("前期主线跟踪",table([name,val("status","状态"),pct,num("score","得分"),pc("return5","近5日",true),val("limit_count","涨停"),oneDay],tracked,true),'<a href="index.html#daily-leaders">看板明细 ↗</a>')+
      block("strongest",6)+block("weakest",5)+note("以当日东方财富概念成分计算，已排除交易筛选类标签。资金按股票汇总，覆盖不足 80% 留空，不同概念之间不可直接相加。一日游率后 * 表示次日可比样本不足 10 次，点击比例查看分母。");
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
      grid(block("highs",5,null,[name,pct,pc("ret5","近5日")]),block("divergence",5,null,[name,pct,flow,sina]))+
      note((b.stats.sina?more("divergence_sina",0,"新浪价跌净流入 "+count("divergence_sina")+" 只"):"新浪数据暂缺")+"　收盘新高采用日涨跌幅连乘，超过此前 20 个交易日的最高收盘，前 5 日日均成交额 ≥5,000 万元。价跌净流入组当日成交额 ≥1 亿元，东财和新浪分别排名。两组均剔除 ST 与退市整理股。");
  }
  function ma(){
    const n=b.stats,r=rows("bounce")[0];
    return intro("05　盲点雷达","60 日均线上穿与回踩","点击股票名查看收盘、盘中最低价和均线，点击关联题材看完整归属。")+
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
  let source="";
  function money(){
    const n=b.stats;
    return intro("07　成交与资金","放量方向与资金流向","主力净额（亿元）按来源分别排名。东方财富 "+n.flows+" 只，新浪 "+(n.sina?n.sina+" 只":"暂缺")+"。两组估算不相加。")+
      block("volume",7)+note("成交额 ≥1 亿元，成交量相对前 5 日均量的倍数取两位小数后 ≥2.00，剔除 ST 与退市整理股。")+
      block("industry_volume",5)+
      grid(...["stock_in","stock_out"].map(k=>block(k+source,5,specs[k][0],[name,pct,flow,sina])))+
      grid(...["industry_in","industry_out"].map(k=>block(k+source,5,specs[k][0],[name,pct,flow,sina])))+
      note("板块量倍数使用连续有行情的成分股合计量。按来源分别汇总，行业资金覆盖低于 80% 时不参与排名。新浪取主力净额 r0_net，东方财富取主力净额。数据商口径不同可能导致净额差异，估算值无法证明机构真实买卖。")+
      section("ETF 份额验证",table([name,pc("pct_chg","今日"),pc("share_1d_pct","份额日变动"),pc("share_5d_pct","份额5日变动"),val("share_date","份额日期")],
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
      "昨日涨停股中，今天有 "+prev.count+" 只可比，"+prev.up+" 只收涨，平均 "+signed(prev.mean)+"。总体晋级 "+z.promoted+" / "+z.eligible+"（"+percent(z.promotion)+"）。")+
      tiles([["涨停",count("sealed")],["炸板",count("broken")],["封板率",percent(z.seal_rate)],...z.promotions.map(([a,c],i)=>[(i+1)+" 进 "+(i+2),c?a+" / "+c:"—"])])+
      block("sealed",10)+note("含 ST，按逐日实际收盘价与交易所涨停价核算，停牌不跨日累计。晋级只比较昨日同一批股票。首封和开板次数优先东方财富，缺失时采用同花顺。两者记录可能有差异。原看板情绪区继续剔除 ST。")+
      block("previous",6)+grid(block("broken",6,null,[name,pct,vol,amt]),block("down",6,null,[name,pct,flow,sina]))+
      note("盘中触及涨停、收盘低于涨停价计入炸板。跌停按实际收盘等于当日跌停价统计。");
  }

  function derivatives(){
    const basis=f.basis, months=[...new Set(basis.map(x=>x.name.slice(2)))].sort();
    const front=basis.filter((r,i)=>basis.findIndex(v=>v.index===r.index)===i);
    const scale=Math.max(5,...basis.map(r=>Math.ceil(Math.abs(r.pct))));
    const curve=front.map(r=>({name:r.index,rows:basis.filter(v=>v.index===r.index)}));
    return intro("10　股指期货与期权","股指期货升贴水与期权波动",
      f.summary||(front.length?"基差和波动率均按当日收盘计算。":"当日中金所数据暂缺。"))+
      section("近月期货",table([["标的与合约",r=>esc(r.index)+"<small>"+esc(r.name)+"</small>"],num("spot","现货"),num("close","期货"),val("basis","基差",x=>signed(x,"")),pc("pct","升贴水率"),val("change","基差变化",x=>signed(x,"")),pc("annual","年化"),val("days","余天"),val("oi","持仓",x=>fmt(x,0)),val("oi_change","日增减",x=>signed(x,"",0))],front,true))+
      note("基差为期货减现货。年化升贴水率按 365 天折算，剩余不足 7 日不计算。基差变化按同一合约对比上一交易日。")+
      section("各到期月升贴水率",table([name,...months.map(m=>["20"+m.slice(0,2)+"."+m.slice(2),r=>maturityCell(r.rows.find(v=>v.name.endsWith(m))?.pct,scale)])],curve,true),"<small>中线为平价 · 左贴水 / 右升水 · ±"+scale+"%</small>")+
      section("期权隐含波动率",table([["标的与合约",r=>esc(({IO:"沪深300",HO:"上证50",MO:"中证1000"})[r.name.slice(0,2)])+"<small>"+esc(r.name)+"</small>"],val("days","余天"),val("strike","行权价"),val("iv","平值 IV",percent),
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
      section("政策与市场事件",headlineList(),"<small>北京时间 · 截至 17:30</small>")+
      section("数据来源",sources());
  }
  const pages={today:["速读",today],risk:["轮动风险",risk],themes:["主线",themes],steady:["稳步上涨",steady],
    ma:["60日均线",ma],pressure:["压力突破",pressure],money:["量价资金",money],review:["昨日回看",review],
    ladder:["涨停梯队",ladder],derivatives:["期指期权",derivatives],style:["风格要闻",style]};
  function show(){
    if(!b) return;
    const id=Object.hasOwn(pages,location.hash.slice(1))?location.hash.slice(1):"today";
    dialog.close();
    insight.close();
    $("page").innerHTML=pages[id][1]();
    const head=$("page").querySelector(".kicker");
    if(id==="money"){
      head.insertAdjacentHTML("afterbegin",'<button class="jump" id="source">'+(source?"新浪排名 · 切换东财":"东财排名 · 切换新浪")+'</button>');
      $("source").onclick=()=>{source=source?"":"_sina";show();$("source").focus({preventScroll:true})};
    }else if(["review","themes","risk","ladder","steady","ma","pressure"].includes(id)){
      const boards=["themes","risk"].includes(id);
      const label=boards?"历史一日游率":"历史胜率 · 赔率"+(id==="review"?" · 一日游率":"");
      head.insertAdjacentHTML("afterbegin",studyLink(label,boards?"boards":"models"));
    }
    document.title=pages[id][0]+" · 每日收盘速读 "+snap.trade_date;
    for(const a of nav.children){
      if(a.hash==="#"+id){
        a.setAttribute("aria-current","page");
        nav.scrollLeft=a.offsetLeft-nav.offsetLeft-(nav.clientWidth-a.clientWidth)/2;
      }else a.removeAttribute("aria-current");
    }
    if($("cross-detail")) $("cross-detail").onclick=()=>openInsight("港股指数与港美股指期货 · "+snap.trade_date,marketView(true));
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
    $("stamp").textContent="行情日期 "+snap.trade_date+"　生成于 "+new Date(snap.generated_at).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false})+"（北京时间）　Tushare · 东方财富 · 新浪 · 同花顺";
    $("sources").onclick=()=>openInsight("数据来源",sources());
    document.querySelector("footer").hidden=false;
    show();
  }
  window.addEventListener("hashchange",show);
  window.addEventListener("resize",plot);
  load().catch(error=>{console.error(error);$("notice").textContent="该版本的速读数据未通过核对。请刷新或返回原看板。"});
})();
