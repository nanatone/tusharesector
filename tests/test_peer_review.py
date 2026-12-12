import unittest

from scripts import analytics


class PeerReviewTest(unittest.TestCase):
    def test_excludes_itself_suspensions_and_risk_warnings(self):
        basic = {c: dict(name=c, industry="同行") for c in ("甲", "乙", "丙", "停", "*ST丁")}
        basic["戊"] = {"name":"戊", "industry":""}
        prices = {c: dict(pct_chg=p, amount=a) for c,p,a in
                  [("甲",9,1),("乙",-1,1),("丙",0,1),("停",0,0),("*ST丁",5,1),("戊",1,1)]}
        peers = analytics.peer_review(basic, prices)
        self.assertEqual(set(peers), {"甲","乙","丙","戊"})
        self.assertEqual(peers["甲"]["peers"], 2)
        self.assertEqual(peers["甲"]["peer_up"], 0)
        self.assertEqual(peers["乙"]["peer_up"], 1)
        self.assertEqual(peers["戊"]["peers"], 0)
        self.assertFalse(peers["丙"]["up"])

    def test_rally_is_not_limit_without_pool_confirmation(self):
        self.assertNotIn("涨停后接力", analytics.rally_flags(10.5, False))
        self.assertIn("涨停后接力", analytics.rally_flags(9.65, True))
        self.assertIn("高波动", " ".join(analytics.rally_flags(19.99, True)))
