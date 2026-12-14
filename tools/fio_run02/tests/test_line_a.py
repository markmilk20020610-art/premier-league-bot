"""A 线测试：正文抽取离线验证。

断言的是**实测到的真实行为**，包括两处已确认的缺口（重复段不去重、异常 HTML
导致标题污染）。缺口用"锁定现状 + 标注"的方式写，不写成"通过"。
"""

import sys
import unittest

sys.dont_write_bytecode = True

from tools.fio_run02 import line_a
from tools.topic_verifier import acquisition as acq


class ExtractionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = line_a.run()
        cls.by = {r["fixture"]: r for r in cls.result["rows"]}

    # ---- 接口层 ----
    def test_01_interface_requires_outcome_not_html(self):
        """抽取入口收的是 FetchOutcome；传裸字符串不会抛异常，而是返回带 reason
        的空结果（源码里是 isinstance 守卫 + _empty_extraction("not_an_outcome")）。"""
        result = acq.extract_article("<html><body><p>x</p></body></html>")
        self.assertEqual(result.reason, "not_an_outcome")
        self.assertEqual(result.paragraph_count, 0)

    def test_02_local_outcome_has_no_network_dependency(self):
        """本地构造的 FetchOutcome 能直接抽取，说明抽取层不触网。"""
        html = "<html><body><article><p>" + "A" * 60 + "</p></article></body></html>"
        from tools.fio_run02.support import make_outcome
        outcome = make_outcome(html)
        ext = acq.extract_article(outcome)
        self.assertTrue(ext.paragraph_count >= 1)

    # ---- 六种页面 ----
    def test_03_normal_article_extracted_and_passes_gate(self):
        r = self.by["01_normal_article.html"]
        self.assertEqual(r["layer2_extract"]["reason"], "")
        self.assertGreaterEqual(r["layer2_extract"]["paragraph_count"], 3)
        self.assertEqual(r["layer2_extract"]["container_tag"], "article")
        self.assertTrue(r["layer4_gate"]["passed"])
        self.assertGreaterEqual(r["layer4_gate"]["span_chars"], acq.SPAN_MIN_CHARS)

    def test_04_empty_body_yields_no_container(self):
        r = self.by["02_empty_body.html"]
        self.assertEqual(r["layer2_extract"]["paragraph_count"], 0)
        self.assertEqual(r["layer2_extract"]["reason"], "no_container")
        self.assertFalse(r["layer4_gate"]["passed"])

    def test_05_nav_ads_only_not_extracted(self):
        r = self.by["03_nav_ads_only.html"]
        self.assertEqual(r["layer2_extract"]["paragraph_count"], 0)
        self.assertEqual(r["layer2_extract"]["reason"], "no_container")

    def test_06_duplicate_paragraphs_are_not_deduped(self):
        """已知缺口：抽取层不去重，同一段重复 3 次会被算作 3 个有效段落。

        这条不是"通过"，是**锁定现状**。它意味着「3 段门槛」可以被重复内容满足。
        """
        r = self.by["04_duplicate_paragraphs.html"]
        self.assertFalse(r["layer3_clean"]["paragraphs_deduped"],
                         "如果这里变成 True，说明去重能力被加上了，需要更新本测试与本报告")
        self.assertEqual(r["layer2_extract"]["paragraph_count"], 4)

    def test_07_malformed_html_does_not_crash_but_title_is_polluted(self):
        """已知缺口：结构异常时不崩溃（好），但未闭合 <title> 会把整段 HTML 灌进标题。"""
        r = self.by["05_malformed.html"]
        self.assertEqual(r["layer2_extract"]["paragraph_count"], 0)
        self.assertEqual(r["layer2_extract"]["reason"], "no_container")
        self.assertIn("<body>", r["meta"]["title"],
                      "若标题已不再被污染，说明健壮性改进，请更新本测试")

    def test_08_non_article_page_blocked_by_char_gate(self):
        """列表页会被抽出少量文字，但过不了 500 字符门槛——门槛有效。"""
        r = self.by["06_non_article_page.html"]
        self.assertGreater(r["layer2_extract"]["paragraph_count"], 0)
        self.assertLess(r["layer2_extract"]["char_count"], acq.GATE_MIN_CHARS)
        self.assertFalse(r["layer4_gate"]["passed"])

    # ---- 五层能力归属 ----
    def test_09_layer_status_is_declared_honestly(self):
        layers = self.result["layers"]
        self.assertIn("已实现", layers["1_html_load"])
        self.assertIn("已实现", layers["2_extract"])
        self.assertIn("已实现", layers["3_clean"])
        self.assertIn("已实现", layers["4_quality"])
        self.assertIn("未接入", layers["5_wire_into_bot"])

    def test_10_text_never_contains_raw_html(self):
        for r in self.result["rows"]:
            self.assertFalse(r["layer3_clean"]["text_has_tag"],
                             f"{r['fixture']} 的正文里残留标签")

    def test_11_status_is_marked_as_inference(self):
        """status_if_wired 是推演值，必须自带标记，防止被当成实测结果引用。"""
        for r in self.result["rows"]:
            self.assertTrue(r["status_if_wired_is_inference"])


if __name__ == "__main__":
    unittest.main()
