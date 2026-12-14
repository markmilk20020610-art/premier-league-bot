"""FIO-PHASE-14 LINE B：来源身份、发布方归属与传播链。

三类断言：
  1. 域名数 ≠ 独立来源数（同集团多域名、通稿多采用、转载）
  2. 文本相似度不单独决定转载（缺正文时不折叠）
  3. 未登记域名保留原因、不计入独立来源
"""

import json
import os
import unittest

import source_graph as sg

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REAL = os.path.join(os.path.dirname(ROOT), "英超", "deliverables",
                    "FIO-PHASE-14-EXECUTION-01", "golden", "real_source_sample.json")


def rec(domain, title, body="", at=""):
    return {"domain": domain, "title": title, "desc": "", "body": body,
            "published_at": at, "url": f"https://{domain}/x"}


class IdentityTest(unittest.TestCase):
    def test_same_group_two_domains(self):
        self.assertEqual(sg.identity("sky.com")["org"],
                         sg.identity("skysports.com")["org"],
                         "sky.com 与 skysports.com 同属 Sky UK")

    def test_reach_and_dmg_are_distinct(self):
        self.assertNotEqual(sg.identity("mirror.co.uk")["org"],
                            sg.identity("dailymail.com")["org"])

    def test_standard_is_verified_publisher(self):
        ident = sg.identity("www.standard.co.uk")
        self.assertTrue(ident["known"])
        self.assertEqual(ident["publisher"], "Evening Standard")
        self.assertTrue(ident["usable_as_independent"])

    def test_unknown_domain_keeps_reason(self):
        ident = sg.identity("some-unknown-site.example")
        self.assertFalse(ident["known"])
        self.assertFalse(ident["usable_as_independent"])
        self.assertIn("未登记", ident["reason"])
        self.assertEqual(ident["verification_status"], sg.UNVERIFIED)


class IndependenceCountTest(unittest.TestCase):
    def test_domain_count_is_not_source_count(self):
        recs = [
            rec("sky.com", "Leicester end BC Game deal"),
            rec("skysports.com", "Leicester end sponsorship with BC Game"),
            rec("bbc.co.uk", "Leicester City split with sponsor"),
        ]
        got = sg.independence_units(recs)
        self.assertEqual(got["count"], 2, "sky 两个域名只算 1 家")
        orgs = sorted(u["org"] for u in got["units"])
        self.assertEqual(orgs, ["bbc", "sky-uk"])

    def test_wire_copy_counts_once(self):
        body = ("Manchester United have appointed Mauricio Pochettino as their new "
                "head coach on a three-year contract, the club announced on Tuesday "
                "after weeks of negotiations with the United States national team.")
        recs = [
            rec("bbc.co.uk", "Pochettino appointed Manchester United head coach", body),
            rec("mirror.co.uk", "Manchester United confirm Pochettino appointment", body),
            rec("standard.co.uk", "Pochettino takes charge at Old Trafford", body),
        ]
        got = sg.independence_units(recs)
        self.assertEqual(got["count"], 1, "同一篇通稿被三家采用只算 1 个来源")

    def test_similar_titles_without_body_are_not_folded(self):
        recs = [
            rec("bbc.co.uk", "When is the Nations League quarter-final draw?"),
            rec("standard.co.uk", "When is the Nations League quarter-final draw?"),
        ]
        got = sg.independence_units(recs)
        self.assertEqual(got["count"], 2,
                         "标题一模一样但无正文可比时不得判转载")

    def test_unknown_domain_not_counted(self):
        recs = [rec("bbc.co.uk", "A story about a footballer"),
                rec("unregistered-news.example", "A different story")]
        got = sg.independence_units(recs)
        self.assertEqual(got["count"], 1)
        self.assertEqual(len(got["unknown"]), 1)
        self.assertIn("未登记", got["unknown"][0]["excluded_reason"])

    def test_aggregator_excluded(self):
        recs = [rec("news.google.com", "Aggregated headline"),
                rec("bbc.co.uk", "Original headline")]
        got = sg.independence_units(recs)
        self.assertEqual(got["count"], 1)
        self.assertIn("news.google.com", got["excluded_aggregators"])

    def test_reprint_chain_takes_earliest_origin(self):
        body = ("Leicester City have terminated their sponsorship agreement with "
                "BC Game after complaints about the gambling firm partnering with a "
                "pornographic actor, the club confirmed on Wednesday evening. ")
        recs = [
            rec("theguardian.com", "Leicester part ways with BC Game", body,
                "2026-11-18T19:01:00Z"),
            rec("mirror.co.uk", "Leicester end BC Game deal", body,
                "2026-11-18T19:40:00Z"),
        ]
        got = sg.independence_units(recs)
        self.assertEqual(got["count"], 1)
        self.assertEqual(got["units"][0]["origin_domain"], "theguardian.com",
                         "origin 必须是更早发布的那一条")


@unittest.skipUnless(os.path.exists(REAL), "没有真实样本集")
class RealCorpusTest(unittest.TestCase):
    """真实转载样本：2026-11-19 抓取，见 golden/real_source_sample.json。"""

    def setUp(self):
        with open(REAL, encoding="utf-8") as f:
            self.data = json.load(f)

    def test_real_reprints_are_detected(self):
        folded = [c for c in self.data["checked_pairs"] if c["decision"] == "REPRINT"]
        self.assertGreaterEqual(len(folded), 3,
                                "真实语料里至少应有 3 对正文大段重合的转载")
        for c in folded:
            self.assertEqual(c["independent_units"], 1,
                             f"{c['domain_a']} vs {c['domain_b']} 应折成 1 个来源")

    def test_real_independent_pairs_not_folded(self):
        # 标题相似度 ≥0.8 但正文不重合 → 必须保持 2 个来源
        strict = [c for c in self.data["checked_pairs"]
                  if c["title_similarity"] >= 0.8
                  and (c["body_8gram_shared"] or 0) == 0]
        self.assertTrue(strict, "样本里应有'高标题相似+正文不同'的对照")
        for c in strict:
            self.assertEqual(c["decision"], "ORIGINAL")
            self.assertEqual(c["independent_units"], 2)

    def test_body_similarity_beats_title_threshold(self):
        # 标题相似度 <0.8 但正文逐字重合 → 仍应判转载（改标题洗稿）
        low_title = [c for c in self.data["checked_pairs"]
                     if c["title_similarity"] < 0.8
                     and (c["body_8gram_shared"] or 0) >= 50]
        self.assertTrue(low_title, "样本里应有'标题不同但正文重合'的案例")
        for c in low_title:
            self.assertEqual(c["decision"], "REPRINT")


if __name__ == "__main__":
    unittest.main(verbosity=2)
