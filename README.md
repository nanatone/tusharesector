# A 股盘后看板

查看最近 20 个 A 股交易日的涨跌家数、上涨占比和成交额，以及东方财富行业、概念和题材的 5 日、20 日累计涨幅榜。

## 数据口径

- 开市日取 Tushare 交易日历。市场统计取当日有日线报价的 A 股，成交额从千元换算为亿元。
- 行业和概念取最新交易日的东方财富分类 `dc_index`，涨跌幅取 `dc_daily`，题材数据取 `dc_concept`。每组展示前 15 个板块，两个周期均使用有完整 20 日行情的板块，区间涨幅按日复合。
- `scripts/update.py` 通过 HTTPS 取数，在内存中汇总，再替换 `site/data/snapshot.json`。网页只读取这一份汇总快照，计算和发布无需本地服务。

## 本地运行

使用 Python 3.10 或更新版本并在环境里设置 `TUSHARE_TOKEN`。项目使用 Python 标准库。

```powershell
python -m unittest discover -s tests -v
python scripts/update.py
python -m http.server 8000 --directory site
```

浏览器打开 [本地看板](http://localhost:8000)。要重取同一个交易日，运行 `python scripts/update.py --force`。

## GitHub 发布

仓库的 Pages 发布源选择 GitHub Actions，仓库 Secret 保存 `TUSHARE_TOKEN`。北京时间周一至周五 18:47 检查更新，21:13 重取一次以纳入晚到或修订的数据。交易日历负责确定最近已收盘的交易日。手动运行 Actions 也可重取该交易日。

只有通过日期和覆盖核对的快照才会替换线上版本。页面显示数据交易日，打开时及每两分钟检查是否有新快照。调度和发布状态可在 Actions 中查看。
