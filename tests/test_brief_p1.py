"""Checks for dated cross-market quotes and the public brief."""
from pathlib import Path
import unittest
from scripts import brief_feeds as f


class NavigationTests(unittest.TestCase):
    def test_brief_is_visible_even_before_snapshot_load(self):
        page = (Path(__file__).parents[1] / "site/index.html").read_text(encoding="utf8")
        header, rest = page.split("</header>", 1)
        self.assertIn('id="open-brief" href="brief.html"', header)
        self.assertLess(header.index('id="open-market"'), header.index('id="open-brief"'))
        self.assertLess(header.index('id="open-brief"'), header.index('href="guide.html"'))
        self.assertIn('class="brief-link"', rest)


class ReportTests(unittest.TestCase):
    def test_us_daily_basis_is_separate_from_after_three(self):
        def series(quoted, field):
            stamps = [int(f.datetime.strptime(k,"%Y%m%d%H%M").replace(tzinfo=f.CN).timestamp()) for k in quoted]
            return {"timestamp": stamps, "indicators":{"quote":[{field:list(quoted.values())}]}}
        ticks = series({"202612211500":110, "202612211725":121, "202612211735":200, "202612221725":220},"open")
        daily = series({"202612181300":100, "202612211300":120}, "close")
        r = f.us_quote(ticks, daily, "20261221")
        self.assertEqual((r["pct"],r["after"],r["at"]),(21.,10.,"1725"))
        self.assertIsNone(f.us_quote(ticks, {}, "20261221")["pct"])
        self.assertIsNone(f.us_quote(ticks, daily, "20261225"))
        self.assertIsNone(f.us_quote(series({"202612211725":121},"open"),daily,"20261221")["after"])

    def test_night_session_needs_the_same_date_and_day_close(self):
        html = """恒生指數期貨(12/2026) 22,200 +100
        恒生指數期貨(12/2026) 夜市 22,422 +222 (+1.00%) 前收市: 22,200
        期貨之報價為即時更新： 21/12/2026 17:25"""
        r = f.hsi_night(html, "20261221")
        self.assertEqual((r["contract"],r["at"],r["pct"]),("HSI2612","1725",1.0))
        self.assertIsNone(r["after"])
        self.assertIsNone(f.hsi_night(html,"20261222"))
        self.assertIsNone(f.hsi_night(html.replace("前收市: 22,200","前收市: 22,100"),"20261221"))
        self.assertIsNone(f.hsi_night(html.replace("17:25","16:30"),"20261221"))

    def test_eastmoney_uses_publication_time_deduplicates_and_rejects_bad_urls(self):
        a = dict(title="央行开展公开市场操作", showTime="2026-12-21 15:10:00",
                 uniqueUrl="https://finance.eastmoney.com/a/20261220123.html")
        rows=[a,a,dict(a, title="A股收盘", showTime="2026-12-21 17:30:01"),
              dict(a, title="收盘新闻", showTime="2026-12-20 10:00:00"),
              dict(a, title="市场行情",uniqueUrl="https://finance.eastmoney.com.invalid/foo")]
        out=f.east_news(rows, "20261221")
        self.assertEqual(len(out),1)
        self.assertEqual((out[0]["time"],out[0]["tag"],out[0]["source"]),("15:10","政策","东方财富"))

    def test_basis_changes_and_near_month_iv_do_not_conflate_contracts(self):
        basis=[dict(index="沪深300",name="IF2701",basis=-5,change=3),
               dict(index="中证500",name="IC2701",basis=-1,change=-4),
               dict(index="中证1000",name="IM2701",basis=2,change=None)]
        opts=[dict(name="MO2702",change=2.3),dict(name="IO2701",change=-.1),
              dict(name="MO2701",change=-1.2),dict(name="HO2701",change=None)]
        s=f.derivative_summary(basis,opts)
        self.assertIn("沪深300贴水收窄",s)
        self.assertIn("中证500由升水转贴水",s)
        self.assertIn("MO2701",s)
        self.assertNotIn("MO2702",s)
        self.assertNotIn("三类",s)
        self.assertNotIn("均回落",s)

    def test_same_day_retry_cannot_erase_quotes_or_carry_over_yesterday(self):
        old = {"date":"20261221","feeds":{"foreign":[dict(name="恒指期货",price=22243.)],
                                          "east_news":[dict(name="原文")]}}
        def blank(day):
            return {"date":day,"feeds":{"foreign":[dict(name="恒指期货",price=None)],"east_news":[]}}
        today, tomorrow = blank("20261221"), blank("20261222")
        f.keep_same_day(today,old)
        f.keep_same_day(tomorrow,old)
        self.assertEqual(today,old)
        self.assertEqual(tomorrow,blank("20261222"))

    def test_exchange_closures_do_not_turn_into_flat_prices(self):
        from unittest.mock import patch
        def calendar(api, fields, **kwargs):
            return [dict(cal_date="20261225",is_open=0)]
        with patch.object(f, "foreign_future", return_value=None), patch.object(f, "night_session") as night:
            r=f.cross_markets("20261225",calendar)
            night.assert_not_called()
        self.assertEqual(len(r),7)
        self.assertEqual([x["status"] for x in r],["休市"]*4+["现货休市"]*3)
        self.assertTrue(all(x["price"] is None and x["pct"] is None and x["after"] is None for x in r))
