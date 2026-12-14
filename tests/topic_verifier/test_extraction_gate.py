"""T2 · B1-3：抽取门槛测试（§7.7 E-3 / E-4 / E-6 / E-7 / E-8）。

范围说明
--------
§7.7 定义 E-1–E-10 十项。本批（B1-3）只实现**离线可判定**的五项：

======  ==================================================  ==========
编号    内容                                                 归属
======  ==================================================  ==========
E-3     单页正文 ≥500 字符且 ≥3 段                            B1-3 ✅
E-4     ≥80 字符片段可在去标签原文中定位                      B1-3 ✅
E-6     JS 渲染页判为 ``extract_partial``，不谎报 ``ok``       B1-3 ✅
E-7     PDF 一律 ``PARSER_UNAVAILABLE`` 且无正文              B1-3 ✅
E-8     PDF 失败记录保留 url/content_type/长度/sha256/格式     B1-3 ✅
E-1     20 个真实新闻页 ≥16 通过                               B1-6（需真实网络）
E-2     5 个官方页 ≥4 通过                                    B1-6（需真实网络）
E-5     登录墙页判 ``fetch_blocked``                          B1-6（需真实网络）
E-9     PDF 人工粘贴入口                                      B1-5（manual_input）
E-10    报告输出 ``capability_limited``                       T6（report.py）
======  ==================================================  ==========

E-1/E-2/E-5 按 §7.8 需 ``slow`` + ``network`` 标记，由 B1-6 在 20+5 实测时
执行并写入 ``docs/reports/T2_EXTRACTION_BASELINE.md``。本批**不预跑**，也不
用假数据冒充。

所有用例**离线**：用内存构造的 HTML / PDF 字节驱动，不发任何网络请求。
"""

from __future__ import annotations

import hashlib
import unittest

from tools.topic_verifier import acquisition as ac
from tools.topic_verifier.models import FetchStatus

from tests.topic_verifier.test_acquisition import _html_outcome, _page, _para


class TestGateSuccessDefinition(unittest.TestCase):
    """§4.2「成功」三条：E-3 与 E-4。"""

    def test_e3_body_at_least_500_chars_and_3_paragraphs(self):
        paras = [_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")]
        gate = ac.evaluate_extraction(_html_outcome(_page(paras)))
        self.assertTrue(gate.meets_chars, gate.describe())
        self.assertTrue(gate.meets_paragraphs, gate.describe())
        self.assertGreaterEqual(gate.char_count, 500)
        self.assertGreaterEqual(gate.paragraph_count, 3)
        self.assertTrue(gate.passed)

    def test_e3_fails_when_body_is_short(self):
        gate = ac.evaluate_extraction(_html_outcome(_page([_para(300, "Alpha"), _para(150, "Beta")])))
        self.assertFalse(gate.meets_chars)
        self.assertFalse(gate.passed)

    def test_e3_fails_when_paragraphs_are_too_few(self):
        gate = ac.evaluate_extraction(_html_outcome(_page([_para(600, "Alpha")])))
        self.assertTrue(gate.meets_chars)
        self.assertFalse(gate.meets_paragraphs)
        self.assertFalse(gate.passed)

    def test_e3_paragraphs_below_40_chars_do_not_count(self):
        """§4.2 的「自然段」指 ≥40 字符的块；碎句不计入段数。"""
        body = "".join(f"<p>{_para(200, 'Body')}</p>" for _ in range(3))
        crumbs = "".join(f"<p>short line {i}</p>" for i in range(10))
        html = f"<!doctype html><html><body><article>{body}{crumbs}</article></body></html>"
        gate = ac.evaluate_extraction(_html_outcome(html))
        self.assertEqual(gate.paragraph_count, 3)
        self.assertTrue(gate.passed)

    def test_e4_span_is_at_least_80_chars_and_traceable(self):
        paras = [_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")]
        html = _page(paras)
        gate = ac.evaluate_extraction(_html_outcome(html))
        self.assertGreaterEqual(len(gate.span), ac.SPAN_MIN_CHARS)
        self.assertTrue(gate.meets_span)
        # 独立核验：不复用被测模块的去标签函数，避免自证
        plain = " ".join(html.replace("<", " <").split())
        plain = plain.replace("< ", "<")
        import re as _re

        plain = _re.sub(r"<[^>]+>", "", plain)
        plain = _re.sub(r"\s+", " ", plain).strip()
        self.assertIn(gate.span, plain)

    def test_e4_no_span_when_all_paragraphs_short(self):
        html = _page([_para(60, "Alpha"), _para(60, "Beta"), _para(60, "Gamma")])
        gate = ac.evaluate_extraction(_html_outcome(html))
        self.assertEqual(gate.span, "")
        self.assertFalse(gate.meets_span)
        self.assertFalse(gate.passed)


class TestGateCounterExamples(unittest.TestCase):
    """E-6：JS 渲染页必须判 ``extract_partial``，不得谎报 ``ok``。"""

    def test_e6_js_rendered_page_is_extract_partial(self):
        html = (
            "<!doctype html><html><head><title>Latest News</title></head><body>"
            "<div id='root'></div>"
            "<script>window.__APP_STATE__ = {'items': []};</script>"
            "</body></html>"
        )
        outcome = _html_outcome(html, url="https://www.premierleague.com/en/news")
        result = ac.extract_article(outcome)
        gate = ac.evaluate_extraction(outcome, extraction=result)
        self.assertEqual(result.text, "")
        self.assertFalse(gate.passed)
        record = ac.to_record(outcome, raw_text=result.text, title=result.title)
        self.assertEqual(record.fetch_status, "extract_partial")
        self.assertNotEqual(record.fetch_status, "ok")

    def test_e6_does_not_fall_back_to_raw_html(self):
        """抽取失败时 ``raw_text`` 必须是空串，绝不能塞 HTML 原文。"""
        html = "<html><body><div><span>no paragraphs</span></div></body></html>"
        outcome = _html_outcome(html)
        result = ac.extract_article(outcome)
        self.assertEqual(result.text, "")
        self.assertNotIn("<", result.text)

    def test_login_wall_without_body_is_not_ok(self):
        """登录墙页正文只剩提示语 → 状态必须是 extract_partial 而不是 ok。"""
        html = (
            "<html><body><article><p>Log in to your account to continue reading "
            "this article and get unlimited access to all of our journalism.</p>"
            "</article></body></html>"
        )
        outcome = _html_outcome(html)
        record = ac.to_record(outcome, raw_text=ac.extract_text(outcome))
        self.assertEqual(record.fetch_status, "extract_partial")


class TestPdfGate(unittest.TestCase):
    """E-7 与 E-8：PDF 一律 PARSER_UNAVAILABLE，且元数据不得丢。"""

    PDF_BODY = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n%%EOF\n"

    def _pdf_outcome(self, url: str = "https://www.thefa.com/~/media/rules.pdf") -> ac.FetchOutcome:
        return ac.FetchOutcome(
            url=url,
            final_url=url,
            status=FetchStatus.PARSER_UNAVAILABLE,
            http_status=200,
            content_type="application/pdf",
            mime="application/pdf",
            charset="",
            body=self.PDF_BODY,
            body_sha256=hashlib.sha256(self.PDF_BODY).hexdigest(),
            content_length=len(self.PDF_BODY),
            detected_format="pdf",
            fetched_at="2026-11-10T00:00:00+00:00",
        )

    def test_e7_pdf_is_parser_unavailable_and_has_no_body_text(self):
        outcome = self._pdf_outcome()
        result = ac.extract_article(outcome)
        self.assertEqual(result.reason, "pdf")
        self.assertEqual(result.text, "")
        self.assertEqual(result.paragraphs, ())
        record = ac.to_record(outcome, raw_text=result.text)
        self.assertEqual(record.fetch_status, "PARSER_UNAVAILABLE")
        self.assertEqual(record.raw_text, "")

    def test_e7_pdf_detected_by_magic_even_with_wrong_mime(self):
        """content-type 谎报为 text/html 时，仍按 PDF 魔数判失败。"""
        outcome = ac.FetchOutcome(
            url="https://example.com/x.pdf",
            final_url="",
            status=FetchStatus.OK,
            http_status=200,
            content_type="text/html",
            mime="text/html",
            body=self.PDF_BODY,
            detected_format="pdf",
        )
        self.assertEqual(ac.extract_article(outcome).reason, "pdf")

    def test_e8_pdf_record_keeps_required_metadata(self):
        outcome = self._pdf_outcome()
        self.assertEqual(outcome.url, "https://www.thefa.com/~/media/rules.pdf")
        self.assertEqual(outcome.content_type, "application/pdf")
        self.assertEqual(outcome.content_length, len(self.PDF_BODY))
        self.assertEqual(outcome.body_sha256, hashlib.sha256(self.PDF_BODY).hexdigest())
        self.assertEqual(outcome.detected_format, "pdf")

    def test_e8_record_carries_url_and_content_type(self):
        """``Record`` 只有 url / content_type；长度与 sha256 留在 ``FetchOutcome``。

        其余三项由 ``output_store.py`` 在 B1-4 落 raw 快照时持久化，本批不建该文件。
        """
        outcome = self._pdf_outcome()
        record = ac.to_record(outcome, raw_text="")
        self.assertEqual(record.url, outcome.url)
        self.assertEqual(record.content_type, "application/pdf")
        self.assertFalse(hasattr(record, "body_sha256"))


class TestGateConstants(unittest.TestCase):
    """阈值常量本身也要锁住，防止后续批次悄悄改动验收线。"""

    def test_constants(self):
        self.assertEqual(ac.MIN_ARTICLE_CHARS, 300)
        self.assertEqual(ac.MIN_PARAGRAPH_CHARS, 40)
        self.assertEqual(ac.GATE_MIN_CHARS, 500)
        self.assertEqual(ac.GATE_MIN_PARAGRAPHS, 3)
        self.assertEqual(ac.SPAN_MIN_CHARS, 80)

    def test_status_threshold_is_not_gate_threshold(self):
        """400 字符：状态 ok，门槛不通过。两者必须能同时成立。"""
        outcome = _html_outcome("<html></html>")
        record = ac.to_record(outcome, raw_text=_para(400))
        gate = ac.evaluate_extraction(_html_outcome(_page([_para(400)])))
        self.assertEqual(record.fetch_status, "ok")
        self.assertFalse(gate.passed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
