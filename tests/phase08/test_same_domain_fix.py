"""FIO-PHASE-08 B 线｜P8-01 SAME_DOMAIN 证据语义修复（FIO-P8-B-SAME-DOMAIN-FIX）。

本文件断言的是**开发仓里已应用的源码**（不是草案）。四段：

    TierRuleTest          01–08  分级纯函数：三个等级互斥、覆盖、边界
    IndependenceMapTest   09–17  独立性分组：转载/通讯社/同发布方/聚合器/对拍
    WritePathTest         18–27  真实写入路径：行落库、分级、独立来源数、统计自洽
    RegressionTest        28–35  不删除历史、不破坏关联、不改准入门槛、不改下游契约

为什么准入类断言要单独放在 RegressionTest：P8-01 只改「写进去之后算作什么」，
不改「能不能写进去」。任何让证据总数变少的改动都不是本补丁，必须红。
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _support as P
import evidence as EV
import intel_bridge as IB

T = IB._evidence_tier
SELF, CONTENT, CONTEXT = IB.TIER_SELF, IB.TIER_CONTENT, IB.TIER_CONTEXT


# ======================================================================
# 一、分级纯函数
# ======================================================================
class TierRuleTest(unittest.TestCase):

    def test_01_同域规则一律是上下文(self):
        # 同域规则的语义就是「文本没对上、只有域名对上」，与发布方是否相同无关
        self.assertEqual(T("SAME_DOMAIN", True), CONTEXT)
        self.assertEqual(T("SAME_DOMAIN", False), CONTEXT)

    def test_02_原文命中且同发布方是自证来源(self):
        self.assertEqual(T("ORIGIN_TEXT", True), SELF)

    def test_03_原文命中但异发布方是内容证据(self):
        self.assertEqual(T("ORIGIN_TEXT", False), CONTENT)

    def test_04_主体匹配同发布方仍是自证(self):
        self.assertEqual(T("SUBJECT_MATCH", True), SELF)

    def test_05_主体匹配异发布方是内容证据(self):
        self.assertEqual(T("SUBJECT_MATCH", False), CONTENT)

    def test_06_反极性主体匹配算内容证据(self):
        # 异源且明确反驳，是最有价值的一类，不能因为 polarity 不同就降级
        self.assertEqual(T("SUBJECT_OPPOSITE_POLARITY", False), CONTENT)
        self.assertEqual(T("SUBJECT_OPPOSITE_POLARITY", True), SELF)

    def test_07_未知依据类型默认按内容证据处理(self):
        # 保守方向：宁可多算一条内容证据（后面还有独立性规则兜底），
        # 也不要把一条真证据静默降级成上下文。
        self.assertEqual(T("SOMETHING_NEW", False), CONTENT)

    def test_08_三个等级互斥且穷尽(self):
        seen = {T(b, sp) for b in ("SAME_DOMAIN", "ORIGIN_TEXT", "SUBJECT_MATCH",
                                   "SUBJECT_OPPOSITE_POLARITY", "X")
                for sp in (True, False)}
        self.assertEqual(seen, {SELF, CONTENT, CONTEXT})


# ======================================================================
# 二、独立性分组
# ======================================================================
def rec(url, title, desc=""):
    return {"url": url, "title": title, "desc": desc}


class IndependenceMapTest(unittest.TestCase):

    def test_09_一字不差转载折叠成一组(self):
        m = IB._independence_map([
            rec("https://www.bbc.co.uk/a", "Chelsea sack Enzo Maresca as head coach",
                "Chelsea have sacked Enzo Maresca after a poor run."),
            rec("https://www.mirror.co.uk/b", "Chelsea sack Enzo Maresca as head coach",
                "Chelsea have sacked Enzo Maresca after a poor run."),
        ])
        labels = {v[0] for v in m.values()}
        self.assertEqual(len(labels), 1, "转载必须折叠：%r" % labels)
        self.assertIn("bbc.co.uk", next(iter(labels)))
        self.assertIn("mirror.co.uk", next(iter(labels)))

    def test_10_同一发布方两篇不同稿折叠成一组(self):
        m = IB._independence_map([
            rec("https://www.bbc.co.uk/a", "Chelsea sack Enzo Maresca as head coach"),
            rec("https://www.bbc.co.uk/b", "Arsenal go top after late winner at Everton"),
        ])
        self.assertEqual(len({v[0] for v in m.values()}), 1)

    def test_11_通讯社通稿按通讯社折叠(self):
        m = IB._independence_map([
            rec("https://www.reuters.com/a", "Chelsea sack Maresca"),
            rec("https://www.reuters.com/b", "Maresca leaves Chelsea: reaction"),
        ])
        labels = {v[0] for v in m.values()}
        self.assertEqual(labels, {"wire:reuters.com"})

    def test_12_聚合器不参与分组(self):
        m = IB._independence_map([
            rec("https://news.google.com/rss/articles/xyz", "Chelsea sack Maresca"),
        ])
        self.assertEqual(m, {}, "聚合器是入口不是来源，不能拿到组名")

    def test_13_未知域名组不可信(self):
        m = IB._independence_map([
            rec("https://some-random-blog-xyz.example/a", "Chelsea sack Maresca"),
        ])
        self.assertTrue(m)
        self.assertFalse(next(iter(m.values()))[1], "UNKNOWN 域名的组不能用于交叉印证")

    def test_14_异源同题是两个组(self):
        m = IB._independence_map([
            rec("https://www.bbc.co.uk/a", "Chelsea sack Enzo Maresca as head coach"),
            rec("https://www.skysports.com/c",
                "Maresca exit: Chelsea start search for a successor"),
        ])
        self.assertEqual(len({v[0] for v in m.values()}), 2)

    def test_15_分组数与权威规则逐个相等(self):
        pool = [rec(it["link"], it["title"], it["desc"]) for it in P.POOL]
        mine = IB._independence_map(pool)
        auth = EV.independent_sources(EV.build_records(pool))
        self.assertEqual(len({v[0] for v in mine.values()}), len(auth),
                         "组数必须与 evidence.independent_sources 一致：%r vs %r"
                         % (sorted({v[0] for v in mine.values()}),
                            [g["key"] for g in auth]))
        # trusted 要按**组**比，不能按记录比（同一组有多条记录）
        by_label = {}
        for label, trusted, _doms in mine.values():
            by_label[label] = trusted
        self.assertEqual(sorted(by_label.values()),
                         sorted(g["trusted"] for g in auth))

    def test_16_空输入返回空映射(self):
        self.assertEqual(IB._independence_map([]), {})
        self.assertEqual(IB._independence_map(None), {})
        self.assertEqual(IB._independence_map([{"title": "no url"}]), {})

    def test_17_组名带全部成员域名便于审计(self):
        m = IB._independence_map([
            rec("https://www.bbc.co.uk/a", "Chelsea sack Enzo Maresca as head coach"),
            rec("https://www.mirror.co.uk/b", "Chelsea sack Enzo Maresca as head coach"),
        ])
        _, trusted, doms = next(iter(m.values()))
        self.assertTrue(trusted)
        self.assertEqual(doms, frozenset({"bbc.co.uk", "mirror.co.uk"}))


# ======================================================================
# 三、真实写入路径
# ======================================================================
class WritePathTest(P.WriteCase):

    def setUp(self):
        super().setUp()
        self.cid = self.write_pool()[0]
        self.rows = self.by_url(self.cid)
        self.ind = IB.claim_independence(self.store, self.cid)

    def _one(self, key):
        hit = [e for u, e in self.rows.items() if key in u]
        self.assertEqual(len(hit), 1, "夹具里应有且只有一条 %s：%r"
                         % (key, list(self.rows)))
        return hit[0]

    def test_18_原发稿记成自证来源且不算独立(self):
        e = self._one("bbc.co.uk/sport/football/p8-a")
        self.assertEqual(e["payload"]["basis"], "ORIGIN_TEXT")
        self.assertEqual(e["payload"]["tier"], SELF)
        self.assertTrue(e["payload"]["is_origin_source"])
        self.assertFalse(e["payload"]["independent"])

    def test_19_同媒体无关稿保留为上下文且不算独立(self):
        e = self._one("bbc.co.uk/sport/football/p8-b")
        self.assertEqual(e["payload"]["basis"], "SAME_DOMAIN")
        self.assertEqual(e["payload"]["tier"], CONTEXT)
        self.assertFalse(e["payload"]["independent"])
        # 关键：仍然落库（不许靠删除掩盖）
        self.assertEqual(self.count("evidence"), self.ind["total"])

    def test_20_异源同题算独立来源(self):
        e = self._one("skysports.com/football/p8-d")
        self.assertEqual(e["payload"]["tier"], CONTENT)
        self.assertTrue(e["payload"]["independent"], "Sky 是真正的第二来源")

    def test_21_转载含原发媒体时不算独立(self):
        e = self._one("mirror.co.uk/sport/football/p8-c")
        self.assertEqual(e["payload"]["tier"], CONTENT, "文本确实谈到这条主张")
        self.assertFalse(e["payload"]["independent"],
                         "Mirror 与 BBC 在同一转载组，这组是原发不是旁证")
        self.assertIn("bbc.co.uk", e["payload"]["independence_key"])

    def test_22_完全无关的报道仍然不挂证据(self):
        self.assertNotIn("thesun.co.uk/sport/football/p8-e", self.rows)
        self.assertEqual(self.ind["total"], 5, "六条池子里只有五条有依据")

    def test_23_三个计数分开且自洽(self):
        self.assertEqual(self.ind["total"], 5)
        self.assertEqual(self.ind["self"], 1)
        self.assertEqual(self.ind["context"], 1)
        self.assertEqual(self.ind["content"], 3)
        self.assertEqual(self.ind["self"] + self.ind["content"] + self.ind["context"],
                         self.ind["total"])

    def test_24_独立来源数按组算不是按域名算(self):
        self.assertEqual(self.ind["independent_sources"], 2, "Sky + Guardian")
        self.assertEqual(self.ind["independent"], 2)

    def test_25_跨claim聚合的组数写进统计(self):
        st = self.stats()
        self.assertEqual(st["evidence_tier_self"], 1)
        self.assertEqual(st["evidence_tier_context"], 1)
        self.assertEqual(st["evidence_tier_content"], 3)
        self.assertEqual(st["evidence_independent"], 2)
        self.assertEqual(st["evidence_independent_sources"], 2)
        self.assertEqual(st["evidence_context_only"], st["evidence_tier_context"])

    def test_26_payload四件套齐全(self):
        for e in self.rows.values():
            for k in ("basis", "tier", "independent", "independence_key"):
                self.assertIn(k, e["payload"], "%s 缺 %s" % (e["payload"], k))
            self.assertIn(e["payload"]["tier"], (SELF, CONTENT, CONTEXT))

    def test_27_旧口径确实会虚高(self):
        # 这是本补丁存在的理由：域名字段把 bbc/mirror/sky/guardian 算成 4 个来源
        old = self.store._conn.execute(
            "SELECT COUNT(DISTINCT independence_group) FROM evidence WHERE claim_id=?",
            (self.cid,)).fetchone()[0]
        self.assertEqual(old, 4)
        self.assertLess(self.ind["independent_sources"], old)


# ======================================================================
# 四、回归：不许为了「看起来修好了」破坏别的东西
# ======================================================================
class RegressionTest(P.WriteCase):

    def test_28_重复写入不删除历史证据(self):
        cid = self.write_pool()[0]
        first = self.count("evidence")
        self.write_pool(event_id="ev_p8")           # 同一批再跑一次
        self.assertEqual(self.count("evidence"), first, "重放不得增减证据行")
        self.assertEqual(len(self.evidence(cid)), first)

    def test_29_少传一条报道不等于删除旧证据(self):
        cid = self.write_pool()[0]
        before = self.count("evidence")
        self.write_pool(pool=P.POOL[:2], event_id="ev_p8")   # 只传前两条
        self.assertEqual(self.count("evidence"), before,
                         "少传不得导致删行：撤证据要走 DISPUTED，不是消失")
        self.assertEqual(len(self.evidence(cid)), before)

    def test_30_claim与event关联不被破坏(self):
        self.write_pool()
        self.assertEqual(self.count("event_claims"), 1)
        self.assertEqual(self.count("claims"), 1)
        self.assertEqual(self.count("events"), 1)
        self.assertEqual(sum(self.dangling().values()), 0, self.dangling())

    def test_31_准入门槛没有变(self):
        # P8-01 不动 _evidence_basis：这些返回值必须与本批之前一致
        built = {"claim_text": "Chelsea sack Enzo Maresca as head coach",
                 "subject_key": "p:enzo-maresca", "domain": "bbc.co.uk",
                 "negated": False}
        # 原文命中且双方极性一致 → SUPPORTS。极性来自 claims.build 只读标题、
        # _is_negated 读 title+desc 的口径差异（P7-NEW-03），本补丁不碰它。
        self.assertEqual(IB._evidence_basis(built, {
            "url": "https://www.bbc.co.uk/x",
            "title": "Chelsea sack Enzo Maresca as head coach", "desc": ""}),
            ("ORIGIN_TEXT", "SUPPORTS"))
        self.assertEqual(IB._evidence_basis(built, {
            "url": "https://www.bbc.co.uk/y", "title": "Arsenal win", "desc": ""}),
            ("SAME_DOMAIN", "NEUTRAL"))
        self.assertIsNone(IB._evidence_basis(built, {
            "url": "https://www.thesun.co.uk/z", "title": "Strictly feud", "desc": ""}))

    def test_32_independence_group仍是域名(self):
        cid = self.write_pool()[0]
        for e in self.evidence(cid):
            self.assertNotIn("story:", e["independence_group"],
                             "字段语义没改：下游 editorial_queue/entities 还在读域名")
            self.assertIn(".", e["independence_group"])

    def test_33_一条证据都没少(self):
        # 与修复前同一夹具的对照结果：行数 5，一条都不能少
        self.write_pool()
        self.assertEqual(self.count("evidence"), 5)

    def test_34_无域名的主张不崩且同域规则不再命中(self):
        # 没有原发域名 → SAME_DOMAIN 无从判定，BBC 那篇无关稿自然不再挂证据。
        # 这是**既有行为**（修复前也一样），本补丁不改准入。
        cid = self.write_pool(claim_domain="")[0]
        ind = IB.claim_independence(self.store, cid)
        self.assertEqual(ind["self"], 0, "没有原发域名就无从判定自证")
        self.assertEqual(ind["context"], 0, "同域规则需要域名，缺域名就不该命中")
        self.assertEqual(ind["total"], 4)

    def test_35_解雇不再生成现任关系_走关闭路径(self):
        """P8 时这里断言的是**已知缺陷**（一条 sack 新闻写成 HEAD_COACH_OF）。
        PHASE-09 的 P9-01 修好后翻面：不再建边，走关闭路径。
        因为没有「在任关系」可关，结果是 0 条关系 + 一条 NO_OPEN_RELATIONSHIP。
        """
        self.write_pool()
        rels = self.all("SELECT * FROM relationships")
        self.assertEqual(len(rels), 0,
                         "解雇不得再生成 HEAD_COACH_OF：%r" % ([dict(r) for r in rels],))
        st = self.stats()
        self.assertEqual(st["relationships_written"], 0)
        self.assertEqual(st["relationships_attempted"], 1)
        details = " ".join(e.get("detail", "") for e in st.get("errors", []))
        self.assertIn("NO_OPEN_RELATIONSHIP", details,
                      "必须留下「没有在任关系可关」的原因，不能静默跳过")


if __name__ == "__main__":
    unittest.main()
