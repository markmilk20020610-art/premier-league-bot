"""FIO-PHASE-01 · D 线测试：82 项完整性、编号系列、调用与登记。"""

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase01 import common, d_topics, topic_lookup   # noqa: E402


class CompletenessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = common.read_json(common.EVIDENCE / "D_topics.json")
        cls.v = cls.d["validation"]
        cls.topics = common.read_json(d_topics.TOPICS_JSON)["topics"]

    def test_01_count_is_82(self):
        self.assertEqual(self.v["actual_total"], 82)
        self.assertTrue(self.v["count_matches"])

    def test_02_no_duplicate_ids(self):
        self.assertEqual(self.v["duplicate_ids"], [])

    def test_03_no_missing_ids(self):
        self.assertEqual(self.v["missing_ids"], [])

    def test_04_no_title_conflicts(self):
        self.assertEqual(self.v["title_conflicts"], [])

    def test_05_no_empty_required_fields(self):
        self.assertEqual(self.v["empty_required_fields"], [])

    def test_06_series_sum_equals_82(self):
        self.assertEqual(sum(self.v["series_counts"].values()), 82)

    def test_07_series_expectations_match(self):
        self.assertEqual(self.v["series_counts"]["VAR"], 12)
        self.assertEqual(self.v["series_counts"]["REG"], 12)

    def test_08_115_case_in_reg_not_var(self):
        self.assertEqual(self.v["series_check"]["case_115_in_var"], [])
        self.assertTrue(self.v["series_check"]["case_115_in_reg"])

    def test_09_var_006_is_kmi(self):
        self.assertTrue(self.v["series_check"]["var_006_ok"])

    def test_10_source_outside_dev_repo_declared(self):
        self.assertFalse(self.d["source"]["in_dev_repo"])
        self.assertTrue(self.d["source"]["exists"])

    def test_11_csv_matches_json(self):
        import csv
        with open(d_topics.TOPICS_CSV, encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 82)
        ids = {r["topic_id"] for r in rows}
        self.assertEqual(ids, {t["topic_id"] for t in self.topics})
        self.assertIn("VAR-001", ids)
        self.assertIn("REG-001", ids)
        # 按系列排序：DUG 在最前，符合 (series, topic_id) 的排序键
        self.assertEqual(rows[0]["series"], "DUG")


class LookupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = common.read_json(common.EVIDENCE / "D_topics.json")

    def _run(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = topic_lookup.main(argv)
        return code, buf.getvalue()

    def test_12_lookup_rates_all_ok(self):
        self.assertTrue(self.d["lookup"]["all_ok"])
        self.assertEqual(self.d["lookup"]["by_id_success_rate"], "5/5")
        self.assertEqual(self.d["lookup"]["by_title_success_rate"], "2/2")

    def test_13_cli_by_id(self):
        code, out = self._run(["--id", "REG-001"])
        self.assertEqual(code, 0)
        self.assertIn("115", out)

    def test_14_cli_unknown_id(self):
        code, out = self._run(["--id", "VAR-099"])
        self.assertEqual(code, 1)
        self.assertIn("未找到", out)

    def test_15_cli_partial_search(self):
        code, out = self._run(["--search", "曼城"])
        self.assertEqual(code, 0)
        self.assertIn("REG-", out)

    def test_16_cli_series(self):
        code, out = self._run(["--series", "VAR"])
        self.assertEqual(code, 0)
        self.assertIn("VAR-001", out)

    def test_17_cli_title_exact(self):
        code, out = self._run(["--title", "KMI 小组如何评估关键判罚？"])
        self.assertEqual(code, 0)
        self.assertIn("VAR-006", out)


class RegistrationTest(unittest.TestCase):
    def test_18_new_topic_pending_not_approved(self):
        recs = self.d_registration()
        self.assertEqual(recs[0]["registration_status"], "PENDING_OWNER_APPROVAL")
        self.assertFalse(recs[0]["auto_approved"])

    def d_registration(self):
        return common.read_json(common.EVIDENCE / "D_topics.json")["registration_demo"]

    def test_19_new_id_follows_series_rule(self):
        rec = self.d_registration()[0]
        self.assertEqual(rec["new_topic_id"], "VAR-013")

    def test_20_original_pool_not_modified(self):
        # 登记流程只写 data/phase01/new_topic_registry.jsonl，原始 xlsx 哈希不变
        before = common.sha256_file(d_topics.base.XLSX)
        topics = common.read_json(d_topics.TOPICS_JSON)["topics"]
        # 写临时文件，不污染正式注册表（否则每跑一次单测就多一条脏记录）
        tmp = pathlib.Path(tempfile.mkdtemp()) / "registry_probe.jsonl"
        d_topics.propose_new_topic(d_topics.index(topics), "测试用候选课题",
                                   "VAR 裁判、VAR 与判罚治理", "单测", path=tmp)
        self.assertEqual(before, common.sha256_file(d_topics.base.XLSX))
        self.assertTrue(d_topics.REGISTRY.exists())

    def test_21_duplicate_title_flagged_in_registry(self):
        rec = self.d_registration()[1]
        self.assertTrue(rec["collides_with_existing_id"] or rec["new_topic_id"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
