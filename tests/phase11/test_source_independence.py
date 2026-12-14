"""PHASE-11 LINE A 测试：来源独立性工具单元测试。

覆盖：URL 标准化、标题/正文相似度、通讯社识别、组关系判定、
SAME_PUBLISHER/SYNDICATED/SHARED_PRESS_RELEASE/INDEPENDENT/UNKNOWN 五类。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from tools.phase11 import phase11_source_independence as SI  # noqa: E402


class TestNormalizeUrl(unittest.TestCase):
    def test_strip_query_and_fragment(self):
        self.assertEqual(
            SI.normalize_url("https://www.bbc.co.uk/a/b?at_medium=RSS#frag"),
            "bbc.co.uk/a/b")

    def test_trailing_slash(self):
        self.assertEqual(
            SI.normalize_url("https://www.bbc.co.uk/sport/"),
            "bbc.co.uk/sport")

    def test_empty(self):
        self.assertEqual(SI.normalize_url(""), "")


class TestSimilarity(unittest.TestCase):
    def test_identical_title(self):
        self.assertGreaterEqual(SI.title_similarity("Chelsea sack manager", "Chelsea sack manager"), 0.99)

    def test_unrelated_title(self):
        self.assertLess(SI.title_similarity("Chelsea sack manager", "Arsenal sign striker"), 0.3)

    def test_body_similarity_low_for_independent(self):
        a = "Blackburn Rovers have confirmed Tony Mowbray has stepped down due to health issues, the club announced on Monday."
        b = "Tony Mowbray, the Blackburn head coach, is to leave his role on health grounds, with the club thanking him for his service."
        # 不同措辞的同事件报道，正文相似度应显著低于转载阈值
        self.assertLess(SI.body_similarity(a, b), 0.8)


class TestWireService(unittest.TestCase):
    def test_reuters_domain(self):
        r = {"url": "https://www.reuters.com/sports/x", "title": "foo"}
        self.assertEqual(SI.wire_service(r), "reuters.com")

    def test_wire_marker_in_title(self):
        r = {"url": "https://www.bbc.co.uk/x", "title": "AFP reports: manager sacked"}
        self.assertEqual(SI.wire_service(r), "afp")

    def test_no_wire(self):
        r = {"url": "https://www.bbc.co.uk/x", "title": "manager sacked"}
        self.assertEqual(SI.wire_service(r), "")


class TestClassifyPair(unittest.TestCase):
    def _rep(self, url, title, desc=""):
        return SI.Report(url=url, title=title, desc=desc, source="",
                         norm_url=SI.normalize_url(url), domain=SI.domain_of(url),
                         wire=SI.wire_service({"url": url, "title": title}))

    def test_same_url_is_same_publisher(self):
        a = self._rep("https://www.bbc.co.uk/a/1", "x")
        b = self._rep("https://www.bbc.co.uk/a/1", "x")
        self.assertEqual(SI._classify_pair(a, b), "SAME_PUBLISHER")

    def test_same_domain_is_same_publisher(self):
        a = self._rep("https://www.bbc.co.uk/a/1", "x")
        b = self._rep("https://www.bbc.co.uk/a/2", "x")
        self.assertEqual(SI._classify_pair(a, b), "SAME_PUBLISHER")

    def test_syndicated(self):
        a = self._rep("https://www.bbc.co.uk/a/1", "x")
        b = self._rep("https://www.reuters.com/a/1", "x")
        self.assertEqual(SI._classify_pair(a, b), "SYNDICATED")

    def test_shared_press_release_via_title(self):
        a = self._rep("https://www.bbc.co.uk/a/1", "Chelsea appoint Smith as new head coach")
        b = self._rep("https://www.skysports.com/a/2", "Chelsea appoint Smith as new head coach")
        self.assertEqual(SI._classify_pair(a, b), "SHARED_PRESS_RELEASE")

    def test_independent_reporting(self):
        a = self._rep("https://www.bbc.co.uk/a/1", "Mowbray steps back over health issues")
        b = self._rep("https://www.skysports.com/a/2", "Mowbray steps down from Blackburn due to health")
        self.assertEqual(SI._classify_pair(a, b), "INDEPENDENT_REPORTING")


class TestAnalyzeGroup(unittest.TestCase):
    def test_independent_group(self):
        reps = [
            SI.Report(url="https://www.bbc.co.uk/a/1", title="Mowbray steps back over health",
                      desc="", source="BBC", norm_url="www.bbc.co.uk/a/1",
                      domain="www.bbc.co.uk", wire=""),
            SI.Report(url="https://www.skysports.com/a/2", title="Mowbray steps down from Blackburn",
                      desc="", source="Sky", norm_url="www.skysports.com/a/2",
                      domain="www.skysports.com", wire=""),
        ]
        v = SI.analyze_group(reps, "t")
        self.assertEqual(v.relation, "INDEPENDENT_REPORTING")
        self.assertEqual(len(v.independent_domains), 2)

    def test_same_publisher_group(self):
        reps = [
            SI.Report(url="https://www.skysports.com/a/1", title="x", desc="", source="",
                      norm_url="www.skysports.com/a/1", domain="www.skysports.com", wire=""),
            SI.Report(url="https://www.skysports.com/a/1", title="x", desc="", source="",
                      norm_url="www.skysports.com/a/1", domain="www.skysports.com", wire=""),
        ]
        v = SI.analyze_group(reps, "t")
        self.assertEqual(v.relation, "SAME_PUBLISHER")

    def test_single_report_is_unknown(self):
        reps = [SI.Report(url="https://www.bbc.co.uk/a/1", title="x", desc="", source="",
                          norm_url="www.bbc.co.uk/a/1", domain="www.bbc.co.uk", wire="")]
        v = SI.analyze_group(reps, "t")
        self.assertEqual(v.relation, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
