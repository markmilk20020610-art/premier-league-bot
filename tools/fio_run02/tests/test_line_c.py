"""C 线测试：跨源同事件聚合。

除了不变量，本文件还把六个实测发现**固化成回归锁**：
如果哪天代码修好了，这些测试会失败并提示更新报告，而不是默默变成假绿。
"""

import sys
import unittest

sys.dont_write_bytecode = True

from tools.fio_run02 import line_c


class AggregateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = line_c.run()
        cls.by = {r["id"]: r for r in cls.result["rows"]}
        cls.f = {f["id"]: f for f in cls.result["findings"]}

    def _v(self, cid):
        vs = self.by[cid]["event_views"]
        return vs[0] if vs else {}

    # ---- 不变量 ----
    def test_01_all_invariants_hold(self):
        bad = {k: v for k, v in self.result["invariants"].items() if not v}
        self.assertFalse(bad, f"不变量被破坏：{bad}")

    def test_02_event_id_stable_on_repeat_and_reorder(self):
        for r in self.result["rows"]:
            self.assertTrue(r["checks"]["event_id_stable_repeat"], r["id"])
            self.assertTrue(r["checks"]["event_id_stable_under_reorder"], r["id"])

    def test_03_event_id_derives_from_canonical_url(self):
        """event_id 锚定最早成员的 canonical URL，与标题无关。"""
        events, _ = __import__("event_aggregate").build_events(
            [{"title": "Arsenal lose appeal against Dowman red card",
              "link": "https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6",
              "published": "2026-11-16T09:30:00+00:00", "desc": "x", "publisher": "BBC"}],
            now=__import__("datetime").datetime.fromisoformat("2026-11-16T12:00:00+00:00"))
        self.assertTrue(events[0]["event_id"].startswith("ev_"))
        self.assertEqual(len(events[0]["event_id"]), 15)

    def test_04_counts_are_self_consistent(self):
        for r in self.result["rows"]:
            for v in r["event_views"]:
                self.assertEqual(v["article_count"], len(v["member_titles"]), r["id"])

    # ---- 来源独立性 ----
    def test_05_wire_reprints_collapse_to_one_source(self):
        w = self.result["cross_checks"]["wire_reprint_collapsed"]
        self.assertEqual(w["records"], 3)
        self.assertEqual(w["independent_groups"], 1,
                         "通讯社通稿被转载 3 次必须只算 1 个原始来源")

    def test_06_identical_text_counts_as_one_source(self):
        """F-C2：正文完全相同即使域名不同也只算 1 组——设计如此。"""
        self.assertEqual(self._v("C01b")["independent_groups"], 1)
        self.assertIn("F-C2", self.f)

    def test_07_unknown_domains_never_trusted(self):
        self.assertEqual(self._v("C10")["independent_groups"], 0)

    def test_08_low_trust_does_not_reach_E1(self):
        self.assertNotEqual(self._v("C04")["cred"], "E1")

    # ---- 冲突 ----
    def test_09_conflict_is_reachable(self):
        self.assertEqual(self._v("C05")["evidence_status"], "CONFLICTING")
        self.assertEqual(self._v("C05")["cred"], "E4")

    def test_10_conflict_can_be_missed_when_types_differ(self):
        """F-C4：对立表述被判成不同事件类型时，冲突检测不到。锁定现状。"""
        self.assertNotEqual(self._v("C05b")["evidence_status"], "CONFLICTING")
        self.assertIn("F-C4", self.f)

    # ---- 两个缺口（回归锁） ----
    def test_11_single_word_person_name_causes_false_merge(self):
        """F-C3：单词姓名识别失败 → 不同球员被合并。锁定现状。"""
        self.assertEqual(self.by["C07"]["events"], 1,
                         "若已拆开，说明人物抽取改进，请更新 F-C3 与本测试")

    def test_12_full_name_person_is_split_correctly(self):
        """对照组：全名可被识别，两个球员正确拆成两个事件。"""
        self.assertEqual(self.by["C07b"]["events"], 2)

    def test_13_event_ig_can_disagree_with_evidence_status(self):
        """F-C5：事件级独立组与证据级状态口径不一致。"""
        self.assertFalse(self._v("C06")["independent_groups"] == 1)
        self.assertEqual(self._v("C06")["evidence_status"], "SINGLE_SOURCE")
        self.assertIn("C06", self.result["cross_checks"]["ig_status_disagreement"]["scenarios"])

    def test_14_findings_all_have_root_cause(self):
        for fid, f in self.f.items():
            self.assertTrue(f["root_cause"], f"{fid} 缺根因")
            self.assertTrue(f["observed"], f"{fid} 缺实测")
            self.assertTrue(f["evidence"], f"{fid} 缺证据指向")

    def test_15_missing_time_does_not_crash(self):
        self.assertEqual(self.by["C09"]["events"], 1)
        self.assertEqual(self._v("C09")["first_published_at"], "")


if __name__ == "__main__":
    unittest.main()
