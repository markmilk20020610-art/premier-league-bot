"""FIO-PHASE-01 · 整合测试：九段链路、可重复、断点声明。"""

import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase01 import common   # noqa: E402


class IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = common.read_json(common.EVIDENCE / "INTEGRATION.json")

    def test_01_nine_stages_all_ok(self):
        recs = self.d["stage_log"]["run1"]["records"]
        self.assertEqual(len(recs), 9)
        self.assertTrue(all(r["status"] == "OK" for r in recs))

    def test_02_stage_order_complete(self):
        names = [r["stage"] for r in self.d["stage_log"]["run1"]["records"]]
        self.assertEqual(names, ["1_采集", "2_抽取", "3_规范化", "4_领域过滤",
                                 "5_主张与证据", "6_事件", "7_重要性", "8_信号",
                                 "9_编辑候选"])

    def test_03_reproducible(self):
        self.assertTrue(self.d["reproducible"])
        self.assertEqual(self.d["fingerprint_run1"]["event_ids"],
                         self.d["fingerprint_run2"]["event_ids"])
        self.assertEqual(self.d["fingerprint_run1"]["draft_ids"],
                         self.d["fingerprint_run2"]["draft_ids"])

    def test_04_no_network_attempts(self):
        self.assertEqual(self.d["network"]["count"], 0)
        self.assertEqual(self.d["network"]["blocked_attempts"], [])

    def test_05_pipeline_produced_real_artifacts(self):
        c = self.d["counts"]
        self.assertGreater(c["raw_items"], 0)
        self.assertGreater(c["events"], 0)
        self.assertGreater(c["claim_evidence_pairs"], 0)
        self.assertGreater(c["drafts"], 0)

    def test_06_main_link_not_claimed_wired(self):
        self.assertFalse(self.d["main_link_wired"])
        self.assertEqual(len(self.d["main_link_breaks"]), 4)

    def test_07_each_break_has_minimum_fix(self):
        for b in self.d["main_link_breaks"]:
            for k in ("break_id", "stage", "current", "evidence", "impact", "minimum_fix"):
                self.assertTrue(b[k], k)

    def test_08_interfaces_doc_exists(self):
        p = common.DOCS / "INTERFACES.md"
        self.assertTrue(p.exists())
        text = p.read_text(encoding="utf-8")
        self.assertIn("断点", text)
        self.assertIn("event_id", text)

    def test_09_acceptance_all_pass(self):
        for k, v in self.d["acceptance"].items():
            self.assertTrue(v, k)

    def test_10_regression_criterion_is_measured_not_hardcoded(self):
        """「回归测试全绿」必须是真跑出来的，不能是代码里写死 True。"""
        s = common.read_json(common.EVIDENCE / "summary.json")
        t = s.get("tests") or {}
        self.assertTrue(t, "summary.json 必须记录 tests 段")
        self.assertGreater(t.get("tests_ran", 0), 0)
        self.assertEqual(t.get("returncode"), 0)
        log = pathlib.Path(t["log"])
        self.assertTrue(log.exists())
        text = log.read_text(encoding="utf-8", errors="replace")
        self.assertRegex(text, r"Ran \d+ tests")
        self.assertTrue(s["acceptance"]["工程_回归测试全绿"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
