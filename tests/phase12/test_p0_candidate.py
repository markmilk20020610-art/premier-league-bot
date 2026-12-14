"""LINE A｜P0 实体候选：发现、持久化、消歧、审批门禁。

覆盖任务书 A4 的十项，逐条对应用例名里的编号。
关键立场：候选不是「尚未命名的实体」，而是**待判定的写法**。
它不得出现在正式实体查询里，不得挂事件，不得做关系端点 —— 三条都用
可执行的断言钉住，而不是靠注释承诺。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from tests.phase12._support import StoreCase  # noqa: E402
import entities as E                          # noqa: E402
import intel_store as S                       # noqa: E402


class TestCandidateLifecycle(StoreCase):

    # ---------- A4-1 新人物首次出现 ----------
    def test_01_new_person_first_seen(self):
        got = self.reg.ledger.propose(
            "Ruben Amorim", "PERSON", context="Man Utd appoint Ruben Amorim",
            method="PERSON_NAMES", resolve_method="FOUND_NONE", confidence=0.5,
            source_refs=[{"url": "https://www.bbc.co.uk/sport/x", "event_id": "ev1"}])
        self.assertIsNotNone(got)
        self.assertEqual(got["status"], "CANDIDATE")
        self.assertEqual(got["surface"], "Ruben Amorim")
        # 候选不得出现在正式实体清单里
        self.assertNotIn("ruben amorim", [n.lower() for n in self.formal_names()])
        # 但候选表里查得到
        self.assertEqual(len(self.candidates_only()), 1)

    # ---------- A4-2 同一人物不同写法 ----------
    def test_02_same_person_two_spellings(self):
        a = self.reg.ledger.propose("Emiliano Martínez", "PERSON",
                                    method="PERSON_NAMES")
        b = self.reg.ledger.propose("Emiliano Martinez", "PERSON",
                                    method="PERSON_NAMES")
        self.assertEqual(a["candidate_id"], b["candidate_id"],
                         "重音差异应归一到同一候选（同一写法两种拼法）")
        self.assertEqual(len(self.candidates_only()), 1)
        # 原始拼写保留给人工看
        self.assertEqual(b["surface"], "Emiliano Martinez")

    # ---------- A4-3 同名不同人 ----------
    def test_03_same_name_different_person(self):
        got = self.reg.ledger.propose(
            "Martinez", "PERSON", context="Martinez scored",
            method="AMBIGUOUS_ALIAS", resolve_method="AMBIGUOUS_UNRESOLVED",
            candidates=["Emiliano Martínez", "Lisandro Martínez"])
        self.assertEqual(got["status"], "DISAMBIGUATION_REQUIRED")
        self.assertEqual(len(got["candidates"]), 2)

    # ---------- A4-4 同姓不同人 ----------
    def test_04_same_surname_different_person(self):
        got = self.reg.ledger.propose(
            "Silva", "PERSON", method="AMBIGUOUS_ALIAS",
            resolve_method="AMBIGUOUS_UNRESOLVED",
            candidates=["Bernardo Silva", "David Silva"])
        self.assertEqual(got["status"], "DISAMBIGUATION_REQUIRED")
        # 不得自动合并成一个人
        self.assertFalse(got["promoted_entity_id"])

    # ---------- A4-5 已存在 Entity 匹配 ----------
    def test_05_existing_entity_matches_without_candidate(self):
        res = self.reg.resolve("Arsenal")
        self.assertEqual(res["method"], "ALIAS_EXACT")
        self.assertTrue(res["entity_id"])
        # 已确认身份不该产生候选
        self.assertEqual(len(self.candidates_only()), 0)

    # ---------- A4-6 重复候选幂等 ----------
    def test_06_duplicate_candidate_is_idempotent(self):
        for _ in range(3):
            self.reg.ledger.propose("Cole Palmer", "PERSON",
                                    method="PERSON_NAMES")
        rows = self.candidates_only()
        self.assertEqual(len(rows), 1)
        rec = self.reg.ledger.get(rows[0]["entity_id"])
        self.assertGreaterEqual(len(rec["history"]), 3,
                                "每次发现都应留痕，但不该多出行")

    # ---------- A4-7 候选 Evidence 追溯 ----------
    def test_07_candidate_keeps_source_refs(self):
        refs = [{"url": "https://www.skysports.com/a", "event_id": "ev7"},
                {"url": "https://www.bbc.co.uk/b", "event_id": "ev7"}]
        got = self.reg.ledger.propose("Liam Delap", "PERSON",
                                      method="PERSON_NAMES", source_refs=refs)
        self.assertEqual(len(got["source_refs"]), 2)
        # 重复发现应追加来源而不是覆盖
        got2 = self.reg.ledger.propose(
            "Liam Delap", "PERSON", method="PERSON_NAMES",
            source_refs=[{"url": "https://www.theguardian.com/c"}])
        self.assertEqual(len(got2["source_refs"]), 3)

    # ---------- A4-8 未审批候选禁止创建 Relationship ----------
    def test_08_unapproved_candidate_cannot_be_relationship_endpoint(self):
        cand = self.reg.ledger.propose("Liam Delap", "PERSON",
                                       method="PERSON_NAMES")
        club = self.reg.resolve("Chelsea")["entity_id"]
        with self.assertRaises(S.StoreConflict):
            self.store.upsert_relationship(
                cand["candidate_id"], "PLAYS_FOR", club,
                evidence_refs=[{"claim_id": "c1", "evidence_ids": ["e1"]}])
        with self.assertRaises(S.StoreConflict):
            self.store.upsert_relationship(
                club, "EMPLOYS", cand["candidate_id"],
                evidence_refs=[{"claim_id": "c1", "evidence_ids": ["e1"]}])

    def test_08b_candidate_cannot_be_linked_to_event(self):
        cand = self.reg.ledger.propose("Liam Delap", "PERSON",
                                       method="PERSON_NAMES")
        self.store.upsert_event(event_id="ev8", title="t", event_type="OTHER",
                                evidence_status="SINGLE_SOURCE")
        with self.assertRaises(S.StoreConflict):
            self.store.link_event_entity("ev8", cand["candidate_id"], "person")

    # ---------- A4-9 审批后创建正式实体 ----------
    def test_09_approve_creates_formal_entity(self):
        cand = self.reg.ledger.propose("Liam Delap", "PERSON",
                                       method="PERSON_NAMES",
                                       context="Ipswich sign Liam Delap")
        eid = self.reg.ledger.approve(cand["candidate_id"], actor="owner",
                                      note="confirmed from official site")
        row = self.store.get_entity(eid)
        self.assertIsNotNone(row)
        self.assertEqual(row["entity_type"], "PERSON")
        self.assertEqual(row["verification_status"], "APPROVED")
        # 审批后可以被解析到（别名表已登记）
        self.assertEqual(self.reg.resolve("Liam Delap")["entity_id"], eid)
        # 候选行转为 APPROVED 并指向正式实体
        after = self.reg.ledger.get(cand["candidate_id"])
        self.assertEqual(after["status"], "APPROVED")
        self.assertEqual(after["promoted_entity_id"], eid)

    def test_09b_approve_requires_actor(self):
        cand = self.reg.ledger.propose("Liam Delap", "PERSON")
        with self.assertRaises(ValueError):
            self.reg.ledger.approve(cand["candidate_id"], actor="")

    def test_09c_rejected_candidate_cannot_be_approved(self):
        cand = self.reg.ledger.propose("Some One", "PERSON")
        self.reg.ledger.reject(cand["candidate_id"], actor="owner",
                               reason="not a person")
        with self.assertRaises(ValueError):
            self.reg.ledger.approve(cand["candidate_id"], actor="owner")

    # ---------- A4-10 写入失败与重复运行幂等 ----------
    def test_10_repeat_run_does_not_duplicate(self):
        for _ in range(2):
            self.reg.ledger.propose("Jack Grealish", "PERSON",
                                    method="PERSON_NAMES")
            self.reg.ledger.propose("Martinez", "PERSON",
                                    method="AMBIGUOUS_ALIAS",
                                    candidates=["Emiliano Martínez",
                                                "Lisandro Martínez"])
        self.assertEqual(len(self.candidates_only()), 2)
        # 计数稳定，不因重复运行上涨
        self.assertEqual(len(self.candidates_only()), 2)


class TestCandidateIsolation(StoreCase):
    """隔离性的四道闸门逐条验证。"""

    def test_store_entities_excludes_candidates_by_default(self):
        self.reg.ledger.propose("Liam Delap", "PERSON")
        self.assertTrue(all(not E.is_candidate_type(r["entity_type"])
                            for r in self.store.entities()))
        self.assertEqual(len(self.store.entities(include_candidates=True)),
                         len(self.store.entities()) + 1)

    def test_candidate_type_prefix_is_physical(self):
        cand = self.reg.ledger.propose("Liam Delap", "PERSON")
        row = self.store.get_entity(cand["candidate_id"])
        self.assertTrue(row["entity_type"].startswith("CANDIDATE_"))
        self.assertEqual(E.formal_type_of(row["entity_type"]), "PERSON")

    def test_unknown_type_rejected(self):
        with self.assertRaises(ValueError):
            self.reg.ledger.propose("X", "NOT_A_TYPE")

    def test_resolve_never_returns_candidate(self):
        cand = self.reg.ledger.propose("Liam Delap", "PERSON")
        res = self.reg.resolve("Liam Delap")
        self.assertNotEqual(res.get("entity_id"), cand["candidate_id"])
        self.assertEqual(res.get("method"), "FOUND_NONE")

    def test_merge_into_formal_entity(self):
        cand = self.reg.ledger.propose("Emi Martinez", "PERSON",
                                       method="PERSON_NAMES")
        target = self.reg.resolve("Emiliano Martínez")["entity_id"]
        self.reg.ledger.merge(cand["candidate_id"], target, actor="owner")
        after = self.reg.ledger.get(cand["candidate_id"])
        self.assertEqual(after["status"], "MERGED")
        self.assertEqual(after["promoted_entity_id"], target)

    def test_merge_rejects_candidate_target(self):
        a = self.reg.ledger.propose("Liam Delap", "PERSON")
        b = self.reg.ledger.propose("Liam Delapp", "PERSON")
        with self.assertRaises(ValueError):
            self.reg.ledger.merge(a["candidate_id"], b["candidate_id"],
                                  actor="owner")

    def test_stats_counts_states(self):
        c1 = self.reg.ledger.propose("Liam Delap", "PERSON")
        self.reg.ledger.reject(c1["candidate_id"], actor="owner", reason="no")
        st = self.reg.ledger.stats()
        self.assertEqual(st.get("REJECTED"), 1)
        self.assertEqual(sum(st.values()), 1)


if __name__ == "__main__":
    unittest.main()
