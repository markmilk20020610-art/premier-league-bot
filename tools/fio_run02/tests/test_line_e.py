"""E 线测试：原因码清单与触发器。

只断言"确实拿到了这个码"，不对未触发的码下任何结论。
"""

import sys
import unittest

sys.dont_write_bytecode = True

from tools.fio_run02 import line_e


class ReasonCodeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = line_e.run()
        cls.tested = {r["code"]: r for r in cls.result["tested"]}
        cls.not_tested = {r["code"]: r for r in cls.result["not_tested"]}

    def test_01_eight_codes_are_really_triggered(self):
        self.assertEqual(len(self.tested), 8, f"实际触发 {len(self.tested)} 个")
        for name, r in self.tested.items():
            self.assertEqual(r["status"], "TESTED", f"{name} 未按预期触发：{r['observed']}")

    def test_02_no_mismatch(self):
        self.assertEqual(self.result["counts"]["mismatch"], 0)

    def test_03_gate_codes_come_from_real_bot_functions(self):
        self.assertIn("bot._sport_check", self.tested["OUT_OF_SCOPE_SPORT"]["expression"])
        self.assertIn("bot._evidence_gates", self.tested["EVIDENCE_NOT_PUSHABLE"]["expression"])
        self.assertIn("bot._red_line_gate",
                      self.tested["BLACK_LABEL_EVIDENCE_INSUFFICIENT"]["expression"])

    def test_04_five_evidence_statuses_all_reachable(self):
        for code in ("OFFICIAL_CONFIRMED", "MULTIPLE_INDEPENDENT_SOURCES",
                     "SINGLE_SOURCE", "UNVERIFIED", "CONFLICTING"):
            self.assertIn(code, self.tested, f"{code} 未触发")
            self.assertEqual(self.tested[code]["status"], "TESTED")

    def test_05_untested_codes_must_have_dependency(self):
        for name, r in self.not_tested.items():
            self.assertEqual(r["status"], "NOT_TESTED")
            self.assertTrue(r.get("dependency"), f"{name} 缺依赖说明")

    def test_06_config_keys_are_not_counted_as_reason_codes(self):
        excluded = self.result["excluded_list"]
        for k in ("TELEGRAM_BOT_TOKEN", "DEEPSEEK_API_KEY"):
            self.assertIn(k, excluded)
        for k in excluded:
            self.assertNotIn(k, self.tested)
            self.assertNotIn(k, self.not_tested)

    def test_07_url_deduped_is_classified_as_reason(self):
        """自查：早先用子串 'URL' 过滤会把它误伤，这里是防回归。"""
        cats = self.result["vocabulary"]
        self.assertIn("URL_DEDUPED", cats["reason"])

    def test_08_every_code_has_file_and_line(self):
        for group in (self.tested, self.not_tested):
            for name, r in group.items():
                self.assertTrue(r["file"].endswith(".py"), name)
                self.assertGreater(r["line"], 0, name)

    def test_09_run01_labels_are_classified_as_runner_labels(self):
        cc = self.result["run01_crosscheck"]
        if not cc.get("available"):
            self.skipTest("RUN-01 产物不可用")
        cls = cc["classification"]
        self.assertEqual(cls["OUT_OF_SCOPE_SPORT"], "business_code")
        for lab in ("TITLE_DUPLICATE", "LINK_DUPLICATE", "UNKNOWN_TIME"):
            self.assertEqual(cls[lab], "runner_label",
                             f"{lab} 不应被当成业务原因码")

    def test_10_no_fabricated_codes(self):
        """清单里的每个码都必须能在源码里找到原字面量。"""
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[3]
        for name, r in list(self.tested.items()) + list(self.not_tested.items()):
            src = (root / r["file"]).read_text(encoding="utf-8")
            self.assertIn(f'"{name}"', src, f"{name} 在 {r['file']} 中找不到原字面量")


if __name__ == "__main__":
    unittest.main()
