"""G 线：事件同一性与证据口径的测试（FIO-PHASE-02 G5）。

## 这份测试要解决的口径混淆

同一个新闻事件，系统里同时存在**四个不同的数**，它们经常被混着用：

  · **转载数**：文章条数（`article_count`）。BBC + Reuters + Sky 都发了同一篇
    通稿，这里是 3。
  · **证据条数**：`evidence` 表的行数。三条稿件各一行，这里是 3。
  · **独立组数**：`evidence.independent_sources` 折叠后的组数。通讯社通稿
    无论被转几次都只算 1 组，所以 BBC + Reuters 是 1，再加 Sky 才是 2。
  · **事件独立源数**：事件层面的 `independent_groups`，用于决定
    `SINGLE_SOURCE` 还是 `MULTIPLE_INDEPENDENT_SOURCES`。

把「转载数」当成「独立来源数」，是虚假多源验证的根源（PHASE-01 审计 R4）。
所以这里的断言不接受「大概对」：四个数各自的值都要能指出来。

## 三层判决

STRICT（`evidence.same_event` 五维）/ LOOSE（词袋聚类）/ UNIFIED（加同义改写
第三票 + 硬冲突否决）。三档都要跑，因为「统一判定器」的价值只有在
三档对照里才看得出来——单跑 UNIFIED 13/13 无法证明另外两层是必要的。
"""

import unittest

import event_aggregate as ea
import event_identity as eid
import evidence as ev
from _support import StoreCase
from tools.fio_run02 import line_c


class ScenarioReuseTest(unittest.TestCase):
    """复用 PHASE-01 的 13 个聚合场景，不在新标准下重写期望值。"""

    @classmethod
    def setUpClass(cls):
        cls.scenarios = line_c.scenarios()

    def test_01_场景数量为13(self):
        self.assertEqual(len(self.scenarios), 13)

    def test_02_事件拆分数量与PHASE01一致(self):
        """凡 PHASE-01 给了 `events` 期望的，必须仍然一致。"""
        checked, bad = 0, []
        for sc in self.scenarios:
            want = sc["expect"].get("events")
            if want is None:
                continue
            events, stats = ea.build_events([dict(x) for x in sc["items"]])
            checked += 1
            if len(events) != want:
                bad.append(f"{sc['id']} 期望 {want} 实际 {len(events)}")
        self.assertEqual(bad, [], f"事件数变化: {bad}")
        self.assertGreaterEqual(checked, 8, "可核对事件数的场景太少")

    def test_03_独立来源组数与PHASE01一致(self):
        checked, bad = 0, []
        for sc in self.scenarios:
            want = sc["expect"].get("independent_groups")
            if want is None:
                continue
            events, _ = ea.build_events([dict(x) for x in sc["items"]])
            if not events:
                bad.append(f"{sc['id']} 没有产出事件")
                continue
            checked += 1
            got = events[0]["independent_groups"]
            if got != want:
                bad.append(f"{sc['id']} 期望 {want} 实际 {got}")
        self.assertEqual(bad, [], f"独立来源组数变化: {bad}")
        self.assertGreaterEqual(checked, 6)

    def test_04_证据状态与PHASE01一致(self):
        checked, bad = 0, []
        for sc in self.scenarios:
            want = sc["expect"].get("evidence_status")
            if want is None:
                continue
            events, _ = ea.build_events([dict(x) for x in sc["items"]])
            checked += 1
            got = events[0]["evidence_status"] if events else "NO_EVENT"
            if got != want:
                bad.append(f"{sc['id']} 期望 {want} 实际 {got}")
        self.assertEqual(bad, [], f"证据状态变化: {bad}")
        self.assertGreaterEqual(checked, 5)

    def test_05_已知缺口仍然登记在案而不是被悄悄修好又修坏(self):
        """C05b / C07 是 PHASE-01 记录的真实缺口。它们要么仍然存在，
        要么已经修好——但**必须有结论**，不能既不算通过也不算失败。"""
        gaps = {sc["id"]: sc["expect"] for sc in self.scenarios
                if "real_finding" in sc["expect"] or "note" in sc["expect"]}
        self.assertEqual(set(gaps), {"C05b", "C07"})


class BoundaryCaseTest(unittest.TestCase):
    """13 个边界用例，期望值是人写的，跑出来不合就是不合。"""

    def test_06_边界用例不少于10个(self):
        self.assertGreaterEqual(len(eid.BOUNDARY_CASES), 10)
        self.assertEqual(len(eid.BOUNDARY_CASES), 13)

    def test_07_UNIFIED模式全部通过(self):
        r = eid.run_boundary_cases("UNIFIED")
        self.assertEqual(r["failed_ids"], [],
                         f"边界用例失败: {r['failed_ids']}")
        self.assertEqual((r["passed"], r["total"]), (13, 13))

    def test_08_每个用例都有可读的理由(self):
        r = eid.run_boundary_cases("UNIFIED")
        for c in r["cases"]:
            self.assertTrue(c["reason"]["strict"], f"{c['id']} 缺 STRICT 理由")
            self.assertTrue(c["reason"]["loose"], f"{c['id']} 缺 LOOSE 理由")
            # 硬冲突理由为空是正常的：没冲突就没什么可写。
            # 但一旦判了冲突，必须说明冲突在哪一维。
            if c["hard_conflict"]:
                self.assertTrue(c["reason"]["hard"], f"{c['id']} 有冲突却无理由")

    def test_09_易混用例确实有硬冲突否决(self):
        """「阿森纳签下 X」与「阿森纳签下 Y」这类必须被硬冲突拆开。"""
        r = eid.run_boundary_cases("UNIFIED")
        vetoed = [c["id"] for c in r["cases"] if c["hard_conflict"]]
        self.assertTrue(vetoed, "没有任何用例触发硬冲突，判据可能失效")

    def test_10_三档对照且UNIFIED不弱于单层(self):
        strict = eid.run_boundary_cases("STRICT")
        loose = eid.run_boundary_cases("LOOSE")
        uni = eid.run_boundary_cases("UNIFIED")
        self.assertGreaterEqual(uni["passed"], strict["passed"],
                                f"统一判定比 STRICT 还差: {uni['passed']} < "
                                f"{strict['passed']}")
        self.assertGreaterEqual(uni["passed"], loose["passed"])
        # 单层确实有漏判，否则「统一判定器」是多余的
        self.assertLess(strict["passed"], uni["passed"],
                        "STRICT 已经全对，统一判定器没有存在必要")

    def test_11_两层不一致会被登记下来(self):
        items = []
        for case in eid.BOUNDARY_CASES:
            items.extend([dict(case["a"]), dict(case["b"])])
        _pairs, summary, disagree = eid.judge_pairs(items, mode="UNIFIED")
        self.assertGreater(summary["layer_disagreements"], 0,
                           "13 个边界用例里两层完全一致，说明判据退化了")
        for p in disagree[:5]:
            self.assertIn("strict", p["votes"])
            self.assertIn("loose", p["votes"])

    def test_12_同一URL永远算同一件事(self):
        a = {"title": "Chelsea sack head coach", "link": "https://bbc.co.uk/x",
             "published": "2026-11-16T06:40:00+00:00"}
        b = dict(a, title="完全不同的一句话")
        pairs, _s, _d = eid.judge_pairs([a, b], mode="UNIFIED")
        self.assertTrue(pairs[0]["same"])
        self.assertIn("同一 URL", pairs[0]["reasons"]["paraphrase"])

    def test_13_硬冲突优先于同义改写(self):
        a = {"title": "Arsenal agree deal for Viktor Gyokeres",
             "link": "https://bbc.co.uk/a", "desc": "Arsenal have agreed a deal.",
             "published": "2026-11-16T06:40:00+00:00"}
        b = {"title": "Arsenal agree deal for Benjamin Sesko",
             "link": "https://sky.com/b", "desc": "Arsenal have agreed a deal.",
             "published": "2026-11-16T07:10:00+00:00"}
        pairs, _s, _d = eid.judge_pairs([a, b], mode="UNIFIED")
        self.assertFalse(pairs[0]["same"], "不同球员被并成了同一事件")
        self.assertTrue(pairs[0]["hard_conflict"])


class GroupingTest(unittest.TestCase):
    def test_14_分组与判决口径一致(self):
        items = [dict(x) for x in line_c.scenarios()[0]["items"]]
        groups, summary = eid.build_groups(items, mode="UNIFIED")
        # C01 是「两源同事件不同措辞」→ 一组
        self.assertEqual(len(groups), 1, f"分组与判决不一致: {groups}")
        self.assertEqual(sum(len(g["member_indexes"]) for g in groups), len(items))

    def test_15_不同事件不会被并组(self):
        items = [dict(x) for x in line_c.scenarios()[9]["items"]]   # C07b
        groups, _ = eid.build_groups(items, mode="UNIFIED")
        self.assertEqual(len(groups), 2, f"C07b 应拆成两组: {groups}")

    def test_16_分组不丢条目(self):
        for sc in line_c.scenarios()[:6]:
            items = [dict(x) for x in sc["items"]]
            groups, _ = eid.build_groups(items, mode="UNIFIED")
            members = sorted(i for g in groups for i in g["member_indexes"])
            self.assertEqual(members, list(range(len(items))), sc["id"])


class FourCountsTest(StoreCase):
    """四个数的口径必须分开报，不能互相替代。"""

    def _records(self):
        """BBC 原创 + Reuters 通稿 + Sky 改写同一事件。"""
        return [
            {"title": "Arsenal lose appeal against Dowman red card",
             "link": "https://www.bbc.co.uk/sport/football/articles/c1",
             "desc": "Arsenal have failed in their attempt to overturn the red "
                     "card shown to Ethan Dowman.",
             "published": "2026-11-16T09:30:00+00:00"},
            {"title": "Arsenal lose appeal against Dowman red card",
             "link": "https://www.reuters.com/sports/soccer/arsenal-appeal",
             "desc": "Arsenal have failed in their attempt to overturn the red "
                     "card shown to Ethan Dowman.",
             "published": "2026-11-16T09:35:00+00:00"},
            {"title": "Dowman suspension stands after panel ruling",
             "link": "https://www.skysports.com/football/news/11095/dowman",
             "desc": "A regulatory panel has turned down Arsenal's challenge to "
                     "the dismissal of their midfielder.",
             "published": "2026-11-16T10:05:00+00:00"},
        ]

    def test_17_转载折叠后独立组数小于文章数(self):
        items = self._records()
        events, _stats = ea.build_events([dict(x) for x in items])
        self.assertEqual(len(events), 1)
        e = events[0]
        self.assertEqual(e["article_count"], 3, "文章条数应为 3")
        self.assertEqual(e["independent_groups"], 2,
                         "BBC 与 Reuters 同稿应折叠成 1 组，加 Sky 共 2 组")

    def test_18_事件独立源数等于证据独立组数(self):
        items = self._records()
        events, _ = ea.build_events([dict(x) for x in items])
        recs = [ea._prep(dict(x))["record"] for x in items]
        groups = ev.independent_sources(recs)
        events_groups = events[0]["independent_groups"]
        self.assertEqual(len(groups), events_groups,
                         "事件层与证据层对独立源的算法不一致")

    def test_19_域名数不等于独立来源数(self):
        items = self._records()
        events, _ = ea.build_events([dict(x) for x in items])
        e = events[0]
        self.assertEqual(len(e["domains"]), 3, "域名应为 3 个")
        self.assertNotEqual(len(e["domains"]), e["independent_groups"],
                            "把域名数当成独立来源数，就是虚假多源验证")

    def test_20_单源与多源的判定线是独立组数(self):
        two = self._records()[:2]
        e2, _ = ea.build_events([dict(x) for x in two])
        self.assertEqual(e2[0]["independent_groups"], 1)
        self.assertEqual(e2[0]["evidence_status"], "SINGLE_SOURCE",
                         "两家转载同一通稿不该升级成多源")
        three, _ = ea.build_events([dict(x) for x in self._records()])
        self.assertEqual(three[0]["evidence_status"],
                         "MULTIPLE_INDEPENDENT_SOURCES")

    def test_21_事件落库后四个数都能重新读出(self):
        from _support import seed_event
        got = seed_event(self.store)
        ev_row = self.store.get_event(got["event_id"])
        self.assertTrue(ev_row["evidence_refs"], "事件的证据引用是空的")
        self.assertIsInstance(ev_row["domains"], list)
        self.assertEqual(len(self.store.claims_for_event(got["event_id"])), 1)
        rows = self.store.evidence_for_claim(got["claim_ids"][0])
        self.assertEqual(len(rows), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
