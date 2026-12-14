"""PHASE-11 LINE B 测试：实体候选发现 + 消歧归一。

覆盖：全名识别、职务+姓氏、同姓消歧、同名消歧、噪声拒绝、
三步骤契约（候选≠正式实体）。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from tools.phase11 import phase11_entity_candidate as EC  # noqa: E402
from tools.phase11 import phase11_entity_resolver as ER  # noqa: E402


class TestCandidateDiscovery(unittest.TestCase):
    def _names(self, title, body=""):
        return [c.canonical_name for c in EC.discover_candidates(title, body)]

    def test_full_name(self):
        self.assertIn("Enzo Maresca", self._names("Chelsea appoint Enzo Maresca as head coach"))

    def test_role_plus_surname(self):
        self.assertIn("Mowbray", self._names("Blackburn boss Mowbray steps back over health issues"))

    def test_comma_separated_role_surname(self):
        self.assertIn("Smith", self._names("the manager, Smith, has been sacked"))

    def test_appoint_verb_plus_surname(self):
        self.assertIn("Howe", self._names("Newcastle appoint Howe as head coach"))

    def test_club_name_not_mistaken_as_person(self):
        names = self._names("Chelsea appoint Enzo Maresca as head coach")
        # 不应把 "Chelsea Enzo" 当全名
        self.assertNotIn("Chelsea Enzo", names)

    def test_club_plus_surname_not_full_name(self):
        names = self._names("Newcastle appoint Howe as head coach")
        self.assertNotIn("Newcastle Howe", names)

    def test_role_surname_is_needs_disambiguation(self):
        cands = EC.discover_candidates("Blackburn boss Mowbray steps back")
        mow = [c for c in cands if c.canonical_name == "Mowbray"]
        self.assertTrue(mow)
        self.assertEqual(mow[0].resolution_status, "NEEDS_DISAMBIGUATION")


class TestResolver(unittest.TestCase):
    def test_unique_surname_resolves(self):
        r = ER.resolve("Maresca", "Enzo Maresca leaves Chelsea")
        self.assertEqual(r.status, "ENTITY_RESOLVED")
        self.assertEqual(r.canonical_name, "Enzo Maresca")

    def test_same_surname_disambiguated_by_context(self):
        # 同姓 Martinez，靠俱乐部上下文区分
        r1 = ER.resolve("Martinez", "Lisandro Martinez injured for Man Utd")
        r2 = ER.resolve("Martinez", "Emiliano Martinez saves for Aston Villa")
        self.assertEqual(r1.canonical_name, "Lisandro Martínez")
        self.assertEqual(r2.canonical_name, "Emiliano Martínez")
        self.assertNotEqual(r1.canonical_name, r2.canonical_name)

    def test_unknown_name_stays_candidate(self):
        # 未命中种子的新人物 → CANDIDATE，不自动建正式实体
        r = ER.resolve("Smith", "the manager, Smith, has been sacked")
        self.assertEqual(r.status, "CANDIDATE")
        self.assertEqual(r.resolved_entity_id, "")

    def test_noise_word_rejected(self):
        r = ER.resolve("How", "How Frank can restore Crystal Palace")
        self.assertEqual(r.status, "REJECTED")

    def test_accent_normalization(self):
        # Martínez → martinez 归一
        r = ER.resolve("Martínez", "Emiliano Martínez saves for Aston Villa")
        self.assertEqual(r.canonical_name, "Emiliano Martínez")

    def test_ambiguous_no_context_needs_disambiguation(self):
        # 只有 "Martinez" 无上下文 → 需消歧，不自动归一
        r = ER.resolve("Martinez", "")
        self.assertEqual(r.status, "NEEDS_DISAMBIGUATION")
        self.assertTrue(len(r.candidates) >= 2)


class TestContract(unittest.TestCase):
    def test_candidate_has_all_contract_fields(self):
        c = EC.discover_candidates("Chelsea appoint Enzo Maresca")[0]
        for f in ["candidate_id", "canonical_name", "observed_name", "entity_type",
                  "aliases", "candidate_sources", "evidence_refs", "first_seen_at",
                  "last_seen_at", "resolution_status", "confidence",
                  "ambiguity_reason", "resolved_entity_id"]:
            self.assertTrue(hasattr(c, f), f"缺少契约字段 {f}")

    def test_three_step_contract(self):
        # 候选发现 → 归一，两步分离；候选不自动成为正式实体
        cands = EC.discover_candidates("Blackburn boss Mowbray steps back")
        mow = [c for c in cands if c.canonical_name == "Mowbray"][0]
        # 候选阶段：candidate_id 是 cand_ 前缀，不是正式实体 ID
        self.assertTrue(mow.candidate_id.startswith("cand_"))
        self.assertEqual(mow.resolved_entity_id, "")
        # 归一阶段才产出 resolved_entity_id
        r = ER.resolve(mow.observed_name, "Blackburn boss Mowbray steps back")
        self.assertEqual(r.status, "ENTITY_RESOLVED")


if __name__ == "__main__":
    unittest.main()
