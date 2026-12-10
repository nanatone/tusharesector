# A 股盘后总控与板块趋势看板

无 MongoDB、无外部 Python 依赖、无 Excel 模板依赖的 A 股盘后复盘静态看板与多表自动导出系统。基于原本地 Tushare/MongoDB 量化体系重构为纯 Python 标准库 + `.cache/` 增量缓存 + GitHub Actions 自动发布架构。

## 核心模块与原系统对应

| 原本地核心脚本 / 报表 | 本项目模块 / 输出 | 核心能力 |
|---|---|---|
| **市场环境监控表** | 盘后总控台 + 宽基指数 + 情绪连板 + Sheet `00`~`02` | 环境五因子评分与开仓闸门（跌停≥50/普跌<20%硬闸门）、Layer 1/2 情绪与隔日预期、双轨龙头跟踪（昨龙去向+今龙质量）、宽基 MA20 点阵与连板梯队 |
| **`NHNL_Python_MongoDB_方案.py`** | NHNL 250 日新高新低监控 + Sheet `08` | 基于 270 日增量 OHLCV 缓存计算 20 日 / 65 日 / 250 日（1 年）盘中 High/Low 突破新高/新低与 NHNL 净值，附当日 250 日新高活跃股 |
| **`analyze_margin_trends.py`** | 两融余额与净流出风险仪表盘 + Sheet `08`~`09` | 融资余额 MA20/MA60 与 250 日分位、市场融资净流出风险分（0~100 七因子）、持续净流出广度、个股流出高风险 Top60 与净流入强势 Top40 |
| **`dc_board_trend_analysis`** | 东财板块趋势引擎 + 题材预判观察池 + Sheet `03`~`05` | 行业(496)/概念(554)双窗口趋势得分、题材(671)七因子预判/加速度/风险/共振轴，前端全样本检索排序 |
| **`next_day_buy_candidates`** | 隔日个股买点候选 + Sheet `06` | 主线题材成分股 + 东财强净流入 + 3 日龙虎榜/游资池 15 项正向分位打分、规范化席位分类（机构/股通/量化/纯游资）、高盛标记与总控闸门约束 |
| **核心 ETF 决策表** | 核心 ETF 温度计 + Sheet `07` | 32 只核心 ETF 量价/均线/RSI6/MACD/相对上证超额、场内份额 1日/5日变化与申赎信号、前十大重仓股确认，动作严格服从总控台开仓闸门 |
| **`ValuationPEPB_L1_utils` / `generate_l2l3_valuation.py`** | 申万行业 PE/PB 十年历史分位 + Sheet `10` | 基于官方 `sw_daily` 滚动 10 年历史计算申万 SW2021 一级(31)/二级(124)/三级(259) PE/PB 十年与五年分位、中位数、极值及 PE&PB 双低机会 |
| **`run_net_income_duanceng_pipeline.py`** | 净利润断层策略与现金流富裕筛选 + Sheet `11`~`12` | 动态跟踪近 92 天业绩预告（≥50%）、业绩快报与最新正式期扣非高增长报告，计算单季扣非/LTM/PE/PDF保守PEG/次日跳空高开%/市值修正建议高开区间/price-in 异常、双策略主筛选与彼得林奇 FCF 现金流富裕公司筛选 |
| **`signal_system/style_summary.py`** | 科技 vs 非科技市场风格雷达 + Sheet `13` | 统计活跃个股与 32 只核心 ETF 的科技/非科技均涨跌、高开回落率、冲高回落率、收盘近高率、量价配合/风险率，输出四因子风格闸门、双线仓位上限（受全局总控约束）与风格占优判断 |
| **`generate_index_resilience_pool.py`** | 指数抗跌/快涨韧性股池 + Sheet `14` | 以「上证指数」与「科创50」为双基准，筛选近 20 日同时具备“指数走弱日抗跌”与“指数走强日快涨”的非 ST 强势标的，汇总命中次数、平均超额、主力资金流与集中题材 |

## 数据口径、缓存与风控（Fail-Closed）

- 全部通过 Tushare Pro HTTPS 接口直连拉取，零第三方包依赖，原子写入 `site/data/snapshot.json` 与 15-Sheet 汇总工作簿 `site/data/daily_report.xlsx`。
- 历史长窗口（270 日全市场 OHLCV、20 日两融明细、10 年申万估值日线、历史已定稿 VIP 财报季）按日/按季压缩缓存在 gitignore 的 `.cache/` 目录（GitHub Actions 通过 `actions/cache@v4` 持久化）：冷启自动补齐，日常更新仅增量拉取最新交易日，零 Git 体积膨胀。
- **总控统一闸门**：ETF 与隔日候选股保留各自独立的技术状态/档位，但最终执行动作严格服从总控台 `entry_allowed`。
- **缺数闭环失败**：若涨停池空表/覆盖不足、核心 ETF 当日同步不足 80%（≥26/32 只）或关键行情/资金流覆盖不足，任务直接报错终止。

## 本地运行与 Excel 导出

使用 Python 3.10+ 并配置环境变量 `TUSHARE_TOKEN`（纯标准库，无需 `pip install`）：

```powershell
python -m unittest discover -s tests -v
python scripts/update.py
python -m http.server 8000 --directory site
```

- 顶栏点击「汇总 Excel」即可下载 `site/data/daily_report.xlsx`（含 15 张完整复盘工作表）。
- 额外导出分表工作簿（市场环境 / 板块趋势 / 隔日候选 / 核心ETF / NHNL两融 / 申万PEPB / 净利润断层与现金富裕）：

```powershell
python scripts/update.py --force --split-excel-dir exports
# 或离线从已有 snapshot.json 导出：
python scripts/export_excel.py --snapshot site/data/snapshot.json --output site/data/daily_report.xlsx --split-dir exports
```

## GitHub 发布

仓库 Pages 发布源选择 GitHub Actions，Secret 保存 `TUSHARE_TOKEN`。北京时间周一至周五 18:47 自动检查更新，21:13 强制重取一次以纳入晚到两融/份额数据，也可手动触发。
