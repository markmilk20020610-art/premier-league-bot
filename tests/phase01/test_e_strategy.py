"""FIO-PHASE-01 · E 线测试：支柱、重要性、关系、信号、预测闭环。"""

import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase01 import common, e_strategy   # noqa: E402


class PillarTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = common.read_json(common.EVIDENCE / "E_strategy.json")

    def test_01_four_pillars_declared(self):
        codes = [p["code"] for p in self.d["pillars"]["pillars"]]
        self.assertEqual(codes, ["A", "B", "C", "D"])

    def test_02_pillar_status_legal(self):
        legal = {"IMPLEMENTED", "PARTIALLY_IMPLEMENTED", "DESIGN_ONLY", "NOT_FOUND"}
        for p in self.d["pillars"]["pillars"]:
            self.assertIn(p["status"], legal)

    def test_03_v2_strategy_absence_reported(self):
        sc = self.d["pillars"]["source_check"]
        self.assertFalse(sc["v2_exists"])
        self.assertIn("不将其升级为正式战略定义", sc["v2_note"])

    def test_04_supporting_docs_read(self):
        docs = self.d["pillars"]["source_check"]["supporting_docs"]
        self.assertTrue(all(x["exists"] for x in docs))


class ImportanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.i = common.read_json(common.EVIDENCE / "E_strategy.json")["importance"]

    def test_05_at_least_three_analyses(self):
        self.assertGreaterEqual(len(self.i["analyses"]), 3)

    def test_06_every_analysis_has_rule_and_explain(self):
        for a in self.i["analyses"]:
            self.assertTrue(a["rule_id"])
            self.assertTrue(a["explain"])
            self.assertIn(a["importance"], ("S", "A", "B", "C"))

    def test_07_media_count_does_not_raise_importance(self):
        exp = {e["id"]: e for e in self.i["counterfactual"]["experiments"]}
        self.assertFalse(exp["CF-A"]["changed"])

    def test_08_evidence_reach_only_matters_in_s_rules(self):
        exp = {e["id"]: e for e in self.i["counterfactual"]["experiments"]}
        self.assertFalse(exp["CF-B"]["changed"])
        self.assertTrue(exp["CF-C"]["changed"])

    def test_09_importance_and_credibility_separate(self):
        for a in self.i["analyses"]:
            self.assertIn("evidence_status", a)
            self.assertTrue(a["separates_importance_from_credibility"])


class RelationshipTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = common.read_json(common.EVIDENCE / "E_strategy.json")["relationships"]

    def test_10_at_least_two_samples(self):
        self.assertGreaterEqual(len(self.r["samples"]), 2)

    def test_11_status_in_vocabulary(self):
        for s in self.r["samples"]:
            self.assertIn(s["status"], self.r["status_vocabulary"])

    def test_12_speculation_not_confirmed(self):
        for s in self.r["samples"]:
            if s["status"] == "CONFIRMED":
                self.assertEqual(s["speculation_markers"], [])

    def test_13_each_has_evidence_refs_or_reason(self):
        for s in self.r["samples"]:
            self.assertTrue(s["status_reason"])

    def test_25_employ_relation_evidence_predicate_restricted(self):
        """雇佣关系的证据只能是 APPOINTMENT/CONTRACT/DISCIPLINE，战报不算。"""
        for s in self.r["samples"]:
            if s["predicate"] not in ("EMPLOYS", "APPOINTING"):
                continue
            for ref in s["evidence_refs"]:
                self.assertIn(ref["predicate"], e_strategy.EMPLOY_PREDICATES, (s["relationship_id"], ref))


class SignalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = common.read_json(common.EVIDENCE / "E_strategy.json")["signals"]

    def test_14_at_least_two_signals(self):
        self.assertGreaterEqual(len(self.s["signals"]), 2)

    def test_15_signal_fields_complete(self):
        need = ("signal_id", "signal_type", "trigger_reason", "related_events",
                "evidence_refs", "confidence", "created_at", "status")
        for s in self.s["signals"]:
            for k in need:
                self.assertIn(k, s)
            self.assertIn(s["signal_type"], self.s["signal_types_supported"])

    def test_16_conflict_produces_signal(self):
        types = {s["signal_type"] for s in self.s["signals"]}
        self.assertIn("NEW_EVIDENCE_CONTRADICTS", types)
        self.assertIn("OFFICIAL_ANNOUNCEMENT", types)


class PredictionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = common.read_json(common.EVIDENCE / "E_strategy.json")["prediction"]

    def test_17_loop_closed(self):
        self.assertTrue(self.p["loop_closed"])
        self.assertEqual(self.p["prediction"]["evaluation_status"], "EVALUATED")

    def test_18_outcome_is_hit_or_miss(self):
        self.assertIn(self.p["prediction"]["outcome"], ("HIT", "MISS"))

    def test_19_snapshot_immutable(self):
        self.assertTrue(self.p["prediction"]["snapshot_immutable_check"])

    def test_20_labeled_as_backtest(self):
        self.assertEqual(self.p["prediction"]["data_kind"], "LOCAL_FIXTURE_BACKTEST")
        self.assertTrue(self.p["prediction"]["not_a_real_forecast"])

    def test_21_snapshot_has_evidence(self):
        snap = self.p["prediction"]["evidence_snapshot"]
        self.assertIn("claims", snap)
        self.assertGreaterEqual(snap["corpus_size"], 1)

    def test_22_snapshot_excludes_later_denial(self):
        """快照里不能出现后来的否认稿，否则闭环是假闭合。"""
        snap = self.p["prediction"]["evidence_snapshot"]
        self.assertEqual(snap["evidence_fixture_ids"], ["N18"])
        self.assertEqual(snap["independent_groups_at_that_time"], ["domain:bbc.co.uk"])
        self.assertNotIn("N19", snap["evidence_fixture_ids"])

    def test_23_evaluation_grew_independent_groups(self):
        """评估说明必须写出「源组变多 + 出现相反表述」这两个事实。"""
        d = self.p["prediction"]["outcome_detail"]
        self.assertIn("快照时独立源组 1", d)
        self.assertIn("CONTRADICTS 1 条（N19）", d)

    def test_24_slice_rule_declared(self):
        """三条 fixture 时间戳相同，切片规则必须写出来，不能装作是真实时序。"""
        rule = self.p["prediction"]["evidence_snapshot"]["slice_rule"]
        self.assertIn("发布时间相同", rule)
        self.assertIn("构造性质", rule)


if __name__ == "__main__":
    unittest.main(verbosity=2)
