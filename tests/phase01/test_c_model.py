"""FIO-PHASE-01 · C 线测试：对象盘点、关联完整性、Schema 校验。"""

import json
import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase01 import c_model, common   # noqa: E402


class InventoryTest(unittest.TestCase):
    def test_01_all_objects_declared(self):
        names = [i["object"] for i in c_model.INVENTORY]
        for n in ("Source", "Raw Item", "Claim", "Evidence", "Source Cluster",
                  "Entity", "Relationship", "Event", "Signal", "Prediction", "Outcome"):
            self.assertIn(n, names)

    def test_02_status_values_legal(self):
        legal = {"IMPLEMENTED", "PARTIALLY_IMPLEMENTED", "DESIGN_ONLY", "NOT_FOUND"}
        for i in c_model.INVENTORY:
            self.assertIn(i["status"], legal)
            self.assertTrue(i["where"])

    def test_03_signal_is_not_claimed_implemented(self):
        sig = next(i for i in c_model.INVENTORY if i["object"] == "Signal")
        self.assertEqual(sig["status"], "NOT_FOUND")

    def test_04_event_is_implemented(self):
        ev = next(i for i in c_model.INVENTORY if i["object"] == "Event")
        self.assertEqual(ev["status"], "IMPLEMENTED")


class ModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = common.read_json(common.EVIDENCE / "C_model.json")
        cls.o = cls.d["objects"]

    def test_05_claim_evidence_pairs_ge_10(self):
        self.assertGreaterEqual(self.d["counts"]["claim_evidence_pairs"], 10)

    def test_06_events_ge_5(self):
        self.assertGreaterEqual(self.d["counts"]["events"], 5)

    def test_07_conflicting_ge_2(self):
        self.assertGreaterEqual(self.d["counts"]["conflicting_events"], 2)

    def test_08_single_source_event_exists(self):
        self.assertGreaterEqual(self.d["counts"]["single_source_events"], 1)

    def test_09_reprint_insufficient_event_exists(self):
        self.assertGreaterEqual(self.d["counts"]["reprint_insufficient_events"], 1)

    def test_10_every_evidence_links_to_existing_objects(self):
        claims = {c["claim_id"] for c in self.o["claims"]}
        raws = {r["raw_item_id"] for r in self.o["raw_items"]}
        sources = {s["source_id"] for s in self.o["sources"]}
        for e in self.o["evidence"]:
            self.assertIn(e["claim_id"], claims)
            self.assertIn(e["raw_item_id"], raws)
            self.assertIn(e["source_id"], sources)

    def test_11_every_event_has_full_links(self):
        for e in self.o["events"]:
            self.assertTrue(e["raw_item_ids"], e["event_id"])
            self.assertTrue(e["claim_ids"], e["event_id"])
            self.assertTrue(e["evidence_ids"], e["event_id"])
            self.assertTrue(e["source_ids"], e["event_id"])

    def test_12_conflicting_event_has_contradicts_stance(self):
        conflicting = [e for e in self.o["events"] if e["evidence_status"] == "CONFLICTING"]
        self.assertTrue(conflicting)
        for e in conflicting:
            stances = {r["stance"] for r in self.o["evidence"] if r["event_id"] == e["event_id"]}
            self.assertIn("CONTRADICTS", stances)

    def test_13_claim_type_in_enum(self):
        for c in self.o["claims"]:
            self.assertIn(c["claim_type"], c_model.CLAIM_TYPES)

    def test_14_no_speculation_written_as_fact(self):
        for c in self.o["claims"]:
            if c["claim_type"] == "SPECULATION":
                self.assertNotEqual(c["claim_status"], "SUPPORTED")

    def test_15_schema_validation_clean(self):
        self.assertTrue(self.d["validation"]["passed"], self.d["validation"]["problems"])

    def test_16_schema_validation_catches_missing_field(self):
        bad = {"claim_id": "x"}
        errs = c_model.validate(bad, "claim")
        self.assertTrue(any("缺失" in e for e in errs))

    def test_17_schema_validation_catches_bad_enum(self):
        bad = {k: "x" for k in c_model.SCHEMAS["evidence"]["required"]}
        bad["stance"] = "MAYBE"
        errs = c_model.validate(bad, "evidence")
        self.assertTrue(any("不在允许值" in e for e in errs))

    def test_18_schema_files_written(self):
        for s in self.d["validation"]["schema_files"]:
            self.assertTrue(pathlib.Path(s["path"]).exists())

    def test_19_jsonl_matches_object_count(self):
        path = common.EVIDENCE / "C_model.jsonl"
        lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
        total = sum(len(self.o[k]) for k in
                    ("sources", "raw_items", "claims", "evidence", "clusters", "events"))
        self.assertEqual(len(lines), total)

    def test_20_anomaly_inputs_excluded_with_reason(self):
        self.assertGreater(self.d["counts"]["excluded"], 0)
        for x in self.d["excluded_inputs"]:
            self.assertTrue(x["reason"], x)

    def test_21_cluster_types_and_single_unit_rule(self):
        types = {c["cluster_type"] for c in self.o["clusters"]}
        self.assertTrue(types)
        for c in self.o["clusters"]:
            self.assertIn(c["cluster_type"],
                          ("WIRE_REPRINT", "SINGLE_REPORT",
                           "SAME_PUBLISHER_MULTI", "CROSS_DOMAIN_REPRINT"))
            self.assertTrue(c["counts_as_one_independent_evidence"])

    def test_23_reprint_not_counted_as_two_independent(self):
        """N03(bbc) 与 N17(mirror) 正文完全一致，必须折成 1 个独立单元。"""
        rows = [c for c in self.o["clusters"] if c["claim_key"] == "arsenal#TRANSFER"]
        self.assertEqual(len(rows), 1, rows)
        c = rows[0]
        self.assertEqual(sorted(c["member_fixture_ids"]), ["N03", "N17"])
        self.assertEqual(c["distinct_domain_count"], 2)
        self.assertEqual(c["cluster_type"], "CROSS_DOMAIN_REPRINT")
        self.assertEqual(c["independent_units_for_claim"], 1)

    def test_24_conflicting_claim_has_two_units_with_opposite_stance(self):
        rows = [c for c in self.o["clusters"] if c["claim_key"] == "chelsea#APPOINTMENT"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["independent_units_for_claim"], 2)
        fids = sorted(f for c in rows for f in c["member_fixture_ids"])
        self.assertEqual(fids, ["N18", "N19", "N20"])
        stances = {r["fixture_id"]: r["stance"] for r in self.o["evidence"]}
        self.assertEqual(stances["N19"], "CONTRADICTS")

    def test_25_cluster_members_never_mix_unrelated_stories(self):
        """一簇里的 url 必须属于同一条 claim，不能把同域的不同稿件并进来。"""
        claim_of = {c["claim_id"]: c["claim_key"] for c in self.o["claims"]}
        ev_claim = {e["evidence_id"]: e["claim_id"] for e in self.o["evidence"]}
        for c in self.o["clusters"]:
            for eid in c["member_evidence_ids"]:
                self.assertEqual(ev_claim[eid], c["claim_id"])
            self.assertIn(claim_of[c["claim_id"]], (c["claim_key"],))


if __name__ == "__main__":
    unittest.main(verbosity=2)
