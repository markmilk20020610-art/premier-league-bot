"""The Sun 专项观察测试。

锁定的是一条**观察结论**，不是修复结果：
来源登记为 football_only → 采集层不逐条检查 → 非足球条目进入事件输出，
但推送前闸门会拒绝。且明确：没有发生真实误推。
"""

import sys
import unittest

sys.dont_write_bytecode = True

from tools.fio_run02 import scope_sun


class SunScopeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = scope_sun.run()

    def test_01_fixture_and_entry_available(self):
        self.assertEqual(self.r["status"], "OK", self.r.get("reason"))

    def test_02_registry_says_football_only(self):
        se = self.r["source_entry"]
        self.assertEqual(se["source_scope"], "football_only")
        self.assertFalse(se["requires_item_check"])
        self.assertEqual(se["domain"], "thesun.co.uk")
        self.assertEqual(se["publisher"], "The Sun")

    def test_03_three_items_one_non_football(self):
        self.assertEqual(self.r["items_total"], 3)
        self.assertEqual(self.r["items_nonfootball"], 1)

    def test_04_non_football_passes_collection_layer(self):
        nf = [x for x in self.r["per_item"] if not x["is_football"]]
        self.assertTrue(nf)
        for x in nf:
            self.assertTrue(x["collection_kept_under_current_scope"],
                            "football_only 源在采集层不做逐条分类，应放行")
            self.assertEqual(x["sport_category"], "Formula 1")

    def test_05_same_item_would_be_dropped_under_mixed_sport(self):
        """分析用：若按 mixed_sport 处理，该条会被剔除（证明修法有效，但未落地）。"""
        nf = [x for x in self.r["per_item"] if not x["is_football"]]
        for x in nf:
            self.assertFalse(x["collection_kept_if_mixed_sport"])

    def test_06_prepush_gate_rejects_it(self):
        nf = [x for x in self.r["per_item"] if not x["is_football"]]
        for x in nf:
            self.assertFalse(x["prepush_gate_allowed"])
            self.assertEqual(x["prepush_gate_code"], "OUT_OF_SCOPE_SPORT")

    def test_07_distinguishes_not_selected_from_domain_rejection(self):
        rr = self.r["run01_reconciliation"]
        if not rr["available"]:
            self.skipTest("RUN-01 产物不可用")
        f1 = [m for m in rr["matched"] if m["run01_sport_category"] == "Formula 1"]
        self.assertTrue(f1)
        self.assertTrue(f1[0]["in_run01_events"], "该条确实进入了结构化输出")
        self.assertEqual(f1[0]["run01_outcome"], "NOT_SELECTED")
        self.assertNotEqual(f1[0]["run01_outcome"], "REJECTED")

    def test_08_no_accident_claim(self):
        """红线：不得把尚未发生的 Telegram 误推写成已发生。"""
        s = self.r["accident_statement"]
        self.assertIn("未发生", s)
        self.assertNotIn("已误推", s)
        self.assertNotIn("造成误推", s)

    def test_09_three_fix_options_with_real_tradeoff(self):
        opts = {o["id"]: o for o in self.r["options"]}
        self.assertEqual(set(opts), {"OPT-1", "OPT-2", "OPT-3"})
        for o in opts.values():
            self.assertTrue(o["pros"] and o["cons"] and o["risk"])
        self.assertFalse(opts["OPT-3"]["needs_existing_file_change"])
        self.assertTrue(opts["OPT-1"]["needs_existing_file_change"])


if __name__ == "__main__":
    unittest.main()
