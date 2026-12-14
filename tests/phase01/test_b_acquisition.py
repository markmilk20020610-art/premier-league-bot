"""FIO-PHASE-01 · B 线测试：采集 / 抽取 / 规范化 / 状态。"""

import json
import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase01 import b_acquisition as B, common   # noqa: E402


class FixtureTest(unittest.TestCase):
    def setUp(self):
        self.m = common.read_json(B.MANIFEST)

    def test_01_news_fixtures_at_least_15(self):
        self.assertGreaterEqual(len(self.m["news"]), 15)

    def test_02_eight_categories_each_twice(self):
        cats = {}
        for n in self.m["news"]:
            cats[n["category"]] = cats.get(n["category"], 0) + 1
        base = {"official", "transfer", "commercial", "finance", "referee",
                "injury", "match", "non_football"}
        for c in base:
            self.assertGreaterEqual(cats.get(c, 0), 2, c)

    def test_03_ten_anomaly_kinds(self):
        kinds = {a["kind"] for a in self.m["anomaly"]}
        self.assertEqual(len(kinds), 10)

    def test_04_fixtures_are_real_files_with_hash(self):
        for n in self.m["news"] + self.m["anomaly"]:
            p = B.PKG / n["path"]
            self.assertTrue(p.exists())
            self.assertEqual(common.sha256_file(p), n["sha256"])


class ExtractionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = common.read_json(B.MANIFEST)
        cls.by_id = {x["fixture_id"]: x for x in cls.m["news"] + cls.m["anomaly"]}

    def _run(self, fid):
        raw = B.ingest(self.by_id[fid])
        ext = B.extract(raw)
        return raw, ext, B.normalize(raw, ext), B.judge(raw, ext, B.normalize(raw, ext))

    def test_05_normal_article_extracts(self):
        _raw, ext, _n, q = self._run("N01")
        self.assertEqual(ext["extraction_status"], "EXTRACTION_SUCCESS")
        self.assertGreaterEqual(ext["paragraph_count"], 3)
        self.assertGreaterEqual(ext["char_count"], 500)
        self.assertTrue(ext["gate"]["passed"])

    def test_06_empty_body_fails_not_blank_success(self):
        _raw, ext, _n, q = self._run("X01")
        self.assertEqual(ext["extraction_status"], "EXTRACTION_FAILED")
        self.assertEqual(ext["reason"], "no_container")
        self.assertIn("EXTRACTION_FAILED", q["reason_codes"])

    def test_07_nav_ads_only_fails(self):
        _raw, ext, _n, _q = self._run("X02")
        self.assertEqual(ext["extraction_status"], "EXTRACTION_FAILED")

    def test_08_pdf_is_not_extracted(self):
        _raw, ext, _n, _q = self._run("X10")
        self.assertEqual(ext["reason"], "pdf")

    def test_09_short_body_fails_char_gate(self):
        _raw, ext, _n, _q = self._run("X06")
        self.assertFalse(ext["gate"]["meets_chars"])
        self.assertEqual(ext["extraction_status"], "EXTRACTION_PARTIAL")

    def test_10_duplicate_paragraphs_are_measured(self):
        _raw, ext, _n, q = self._run("X03")
        self.assertGreaterEqual(ext["duplicate_paragraph_ratio"], 0.5)
        self.assertIn("DUPLICATE_PARAGRAPHS", q["reason_codes"])

    def test_11_missing_title_flagged(self):
        _raw, ext, n, q = self._run("X07")
        self.assertEqual(n["title_normalized"], "")
        self.assertIn("TITLE_MISSING", q["reason_codes"])

    def test_12_missing_time_flagged(self):
        _raw, ext, n, q = self._run("X08")
        self.assertIsNone(n["published_at"])
        self.assertIn("PUBLISHED_MISSING", q["reason_codes"])

    def test_13_extraction_uses_real_acquisition_function(self):
        # reason 只能是 acquisition 内部产生的取值，说明没有另写解析器
        allowed = {"", "no_container", "pdf", "empty_body", "non_html",
                   "parse_error", "not_an_outcome"}
        for fid in ("N01", "X01", "X10"):
            _raw, ext, _n, _q = self._run(fid)
            self.assertIn(ext["reason"], allowed)


class NormalizeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        m = common.read_json(B.MANIFEST)
        spec = next(x for x in m["news"] if x["fixture_id"] == "N03")
        cls.raw = B.ingest(spec)
        cls.ext = B.extract(cls.raw)
        cls.norm = B.normalize(cls.raw, cls.ext)

    def test_14_url_canonicalized(self):
        self.assertTrue(self.norm["canonical_url"].startswith("http"))

    def test_15_time_normalized_to_utc(self):
        self.assertTrue(self.norm["published_at"].endswith("+00:00"))
        self.assertEqual(self.norm["published_tz"], "UTC")

    def test_16_language_detected(self):
        self.assertEqual(self.norm["language"], "en")

    def test_17_entities_extracted(self):
        ent = self.norm["entities"]
        for k in ("persons", "clubs", "subjects", "event_type", "content_type", "sport"):
            self.assertIn(k, ent)
        self.assertEqual(ent["sport"], "Football")

    def test_18_raw_not_overwritten(self):
        again = B.ingest(next(x for x in common.read_json(B.MANIFEST)["news"]
                              if x["fixture_id"] == "N03"))
        self.assertEqual(again["content_hash"], self.raw["content_hash"])
        self.assertTrue(self.norm["raw_preserved"])

    def test_19_author_is_declared_missing(self):
        self.assertEqual(self.ext["author"], "")
        self.assertEqual(self.ext["author_status"], "NOT_IMPLEMENTED")


class StatusVocabularyTest(unittest.TestCase):
    def test_20_required_status_words_declared(self):
        names = {s["name"] for s in B.STATUS_WORDS}
        for n in ("FETCH_SUCCESS", "FETCH_FAILED", "EXTRACTION_SUCCESS",
                  "EXTRACTION_PARTIAL", "EXTRACTION_FAILED", "QUALITY_REJECTED",
                  "DUPLICATE_CANDIDATE"):
            self.assertIn(n, names)

    def test_21_collision_with_existing_enum_declared(self):
        coll = {s["name"]: s["collision"] for s in B.STATUS_WORDS}
        self.assertEqual(coll["EXTRACTION_PARTIAL"], "同名")

    def test_22_duplicate_candidate_detected_in_batch(self):
        payload = common.read_json(common.EVIDENCE / "B_acquisition.json")
        pairs = {(p["a"], p["b"]) for p in payload["duplicates"]}
        self.assertIn(("N03", "N17"), pairs)


class TitleBodyConsistencyTest(unittest.TestCase):
    """X09 专项：标题与正文不匹配必须检出，正常报道不得误杀。"""

    @classmethod
    def setUpClass(cls):
        cls.payload = common.read_json(common.EVIDENCE / "B_acquisition.json")
        cls.by_id = {r["raw_item"]["fixture_id"]: r for r in cls.payload["items"]}

    def _tb(self, fid):
        return self.by_id[fid]["normalized"]["title_body"]

    def test_23_x09_flagged_as_mismatch(self):
        tb = self._tb("X09")
        self.assertEqual(tb["verdict"], "MISMATCH")
        self.assertTrue(tb["applicable"])
        self.assertEqual(tb["entities_in_body"], [])
        self.assertIn("arsenal", tb["missing_entities"])

    def test_24_x09_status_downgraded_to_quality_rejected(self):
        self.assertEqual(self.by_id["X09"]["quality"]["status"], "QUALITY_REJECTED")
        self.assertIn("TITLE_BODY_MISMATCH", self.by_id["X09"]["quality"]["reason_codes"])

    def test_25_no_false_positive_on_normal_articles(self):
        """正常报道里实体至少有一个落地，一个都不能被判 MISMATCH。"""
        news = [r for r in self.payload["items"] if r["raw_item"]["kind"] == "news"]
        bad = [r["raw_item"]["fixture_id"] for r in news
               if r["normalized"]["title_body"]["verdict"] == "MISMATCH"]
        self.assertEqual(bad, [])

    def test_26_applicable_coverage_is_declared(self):
        """覆盖不到的要如实记 NOT_APPLICABLE，不能静默当成通过。"""
        tbc = self.payload["counts"]["title_body"]
        self.assertEqual(tbc["applicable"] + tbc["NOT_APPLICABLE"], self.payload["counts"]["items"])
        self.assertEqual(tbc["CONSISTENT"] + tbc["MISMATCH"], tbc["applicable"])
        self.assertEqual(tbc["MISMATCH"], 1)
        self.assertGreater(tbc["NOT_APPLICABLE"], 0)

    def test_27_token_recall_not_used_as_verdict(self):
        """X09 的 recall=0.20 与正常文 N13 的 0.29 重叠，故 recall 不参与判定。"""
        x09 = self._tb("X09")
        n13 = self._tb("N13")
        self.assertFalse(x09["token_recall_used_for_verdict"])
        self.assertLess(x09["title_token_recall"], n13["title_token_recall"])
        self.assertEqual(n13["verdict"], "CONSISTENT")

    def test_28_reason_code_vocabulary_declared(self):
        codes = {c["code"] for c in B.REASON_CODES}
        for c in ("TITLE_BODY_MISMATCH", "BODY_TOO_SHORT", "TITLE_MISSING",
                  "PUBLISHED_MISSING", "DUPLICATE_CANDIDATE", "EXTRACTION_FAILED"):
            self.assertIn(c, codes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
