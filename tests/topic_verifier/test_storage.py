"""T1-D：存储层测试。

覆盖用户验收清单第 16–20 项，并补充追加式触发器与版本链。
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest

from tests.topic_verifier import fixtures
from tools.topic_verifier.manual_input import load_manual_bundle
from tools.topic_verifier.models import ClaimEvidenceLink, ConflictRecord, ReviewRecord
from tools.topic_verifier.storage import StorageError, Store

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = os.path.join(self._tmp.name, "tv.sqlite3")
        self.bundle = fixtures.load_bundle()
        self.store = Store(self.db_path)
        self.addCleanup(self.store.close)


class TestAppendSemantics(StoreTestCase):
    """16. 追加写入后旧记录仍然存在。"""

    def test_append_keeps_existing_records(self):
        first = self.store.append_graph(self.bundle.graph)
        self.assertGreater(first["records"], 0)
        before = self.store.counts()

        second_graph = fixtures.build_graph()
        second = self.store.append_graph(second_graph)
        after = self.store.counts()

        # 同一内容重复追加：幂等，不新增
        self.assertEqual(sum(second.values()), 0)
        self.assertEqual(before, after)

    def test_append_new_record_keeps_old(self):
        self.store.append_graph(self.bundle.graph)
        payload = fixtures.payload_copy()
        payload["sources"].append(
            {
                "record_id": "r3",
                "url": "https://www.skysports.com/story/1",
                "raw_text": "Sky Sports understands City will contest the charges.",
            }
        )
        extra = load_manual_bundle(payload).graph
        self.store.append_graph(extra)

        graph = self.store.load_graph()
        self.assertIn("r1", graph.records)
        self.assertIn("r3", graph.records)

    def test_conflicting_payload_refused(self):
        self.store.append_graph(self.bundle.graph)
        payload = fixtures.payload_copy()
        payload["sources"][0]["raw_text"] = "完全不同的原文内容"
        altered = load_manual_bundle(payload).graph
        with self.assertRaises(StorageError):
            self.store.append_graph(altered)

    def test_append_only_trigger_blocks_update(self):
        self.store.append_graph(self.bundle.graph)
        with self.assertRaises(sqlite3.Error) as ctx:
            with self.store._conn:
                self.store._conn.execute("UPDATE records SET payload = '{}' WHERE record_id = 'r1'")
        self.assertIn("追加式", str(ctx.exception))

    def test_append_only_trigger_blocks_delete(self):
        self.store.append_graph(self.bundle.graph)
        with self.assertRaises(sqlite3.Error):
            with self.store._conn:
                self.store._conn.execute("DELETE FROM records WHERE record_id = 'r1'")

    def test_superseded_column_update_allowed(self):
        """E-4 后：新版本必须先存在，才能被标记为旧版本的继承者。"""
        payload = fixtures.payload_copy()
        rel2 = dict(payload["relations"][0])
        rel2["relation_id"] = "rel2"
        rel2["element_ids"] = ["e2"]
        payload["relations"].append(rel2)
        self.store.append_graph(load_manual_bundle(payload).graph)
        self.store.mark_superseded("relations", "rel1", "rel2")
        graph = self.store.load_graph()
        self.assertEqual(graph.relations["rel1"].superseded_by, "rel2")
        # 同一目标重复标记 → 幂等
        self.store.mark_superseded("relations", "rel1", "rel2")
        self.assertEqual(
            self.store.load_graph().relations["rel1"].superseded_by, "rel2"
        )

    def test_supersede_not_allowed_on_records(self):
        self.store.append_graph(self.bundle.graph)
        with self.assertRaises(StorageError):
            self.store.mark_superseded("records", "r1", "r2")


class TestAtomicity(StoreTestCase):
    """17. 原子写入失败不能破坏旧记录。"""

    def test_failed_batch_rolls_back_entirely(self):
        self.store.append_graph(self.bundle.graph)
        before = self.store.counts()

        # 新图：新增 r3，同时篡改 c1 文本 → 在 claims 阶段冲突
        payload = fixtures.payload_copy()
        payload["sources"].append(
            {
                "record_id": "r3",
                "url": "https://www.skysports.com/story/1",
                "raw_text": "Sky Sports understands City will contest the charges.",
            }
        )
        payload["claims"][0]["claim_text"] = "被篡改的主张文本"
        broken = load_manual_bundle(payload).graph

        with self.assertRaises(StorageError):
            self.store.append_graph(broken)

        after = self.store.counts()
        self.assertEqual(before, after, "失败的事务必须整体回滚")
        graph = self.store.load_graph()
        self.assertNotIn("r3", graph.records)
        self.assertEqual(graph.claims["c1"].claim_text, "曼城被英超指控 115 项财务违规")

    def test_reopen_after_failure_still_readable(self):
        self.store.append_graph(self.bundle.graph)
        payload = fixtures.payload_copy()
        payload["claims"][0]["claim_text"] = "篡改"
        with self.assertRaises(StorageError):
            self.store.append_graph(load_manual_bundle(payload).graph)

        reopened = Store(self.db_path)
        try:
            graph = reopened.load_graph()
            self.assertEqual(len(graph.records), 2)
        finally:
            reopened.close()


class TestRoundTrip(StoreTestCase):
    """18. 同一输入重新读取后结构一致。"""

    def test_graph_roundtrip(self):
        self.store.append_graph(self.bundle.graph)
        loaded = self.store.load_graph()
        self.assertEqual(loaded.to_dict(), self.bundle.graph.to_dict())
        loaded.validate()

    def test_topic_roundtrip(self):
        self.store.append_topic(self.bundle.topic)
        loaded = self.store.load_topic(self.bundle.topic.topic_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.to_dict(), self.bundle.topic.to_dict())

    def test_reopen_file_persists(self):
        self.store.append_graph(self.bundle.graph)
        self.store.close()
        reopened = Store(self.db_path)
        try:
            self.assertEqual(len(reopened.load_graph().records), 2)
        finally:
            reopened.close()

    def test_many_to_many_edges_persisted(self):
        self.store.append_graph(self.bundle.graph)
        edges = self.store.edge_counts()
        self.assertEqual(edges["record_origin"], 3)  # (r1,o1)(r2,o1)(r2,o2)
        self.assertEqual(edges["record_evidence"], 3)  # (r1,u1)(r2,u1)(r2,u2)
        self.assertEqual(edges["origin_evidence"], 3)  # (o1,u1)(o2,u1)(o2,u2)


class TestReviewHistory(StoreTestCase):
    """19. 审核历史追加而非覆盖。"""

    def test_reviews_appended_from_graph(self):
        self.store.append_graph(self.bundle.graph)
        reviews = self.store.load_reviews()
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0].conclusion, "same_root_confirmed")

    def test_two_reviews_both_kept(self):
        self.store.append_graph(self.bundle.graph)
        first = self.store.load_reviews()[0]
        second = ReviewRecord(
            reviewer="第二审核人",
            reviewed_at="2026-11-09T11:00:00+08:00",
            reason="复核原始材料",
            materials=("https://www.bbc.co.uk/sport/football/1",),
            claim_ids=("c1",),
            conclusion="same_root_confirmed",
        )
        self.assertTrue(self.store.append_review("proof", "pf1", second))
        reviews = self.store.load_reviews("proof", "pf1")
        self.assertEqual(len(reviews), 2)
        self.assertEqual(reviews[0], first)

    def test_duplicate_review_not_duplicated(self):
        self.store.append_graph(self.bundle.graph)
        first = self.store.load_reviews()[0]
        self.assertFalse(self.store.append_review("proof", "pf1", first))
        self.assertEqual(len(self.store.load_reviews()), 1)

    def test_incomplete_review_refused(self):
        with self.assertRaises(StorageError):
            self.store.append_review(
                "proof",
                "pf1",
                ReviewRecord(reviewer="x", reviewed_at="", reason="", conclusion=""),
            )

    def test_review_table_append_only(self):
        self.store.append_graph(self.bundle.graph)
        with self.assertRaises(sqlite3.Error):
            with self.store._conn:
                self.store._conn.execute("UPDATE review_records SET payload = '{}'")


class TestIsolation(StoreTestCase):
    """20. 测试失败不污染真实目录。"""

    def test_db_is_under_temp_dir(self):
        self.assertTrue(self.db_path.startswith(tempfile.gettempdir()))

    def test_state_json_path_refused(self):
        with self.assertRaises(StorageError):
            Store(os.path.join(self._tmp.name, "state.json"))

    def test_json_path_refused(self):
        with self.assertRaises(StorageError):
            Store(os.path.join(self._tmp.name, "graph.json"))

    def test_repo_state_json_untouched(self):
        state_path = os.path.join(REPO_ROOT, "state.json")
        if not os.path.exists(state_path):
            self.skipTest("仓库没有 state.json")
        before = (os.path.getmtime(state_path), os.path.getsize(state_path))
        self.store.append_graph(self.bundle.graph)
        after = (os.path.getmtime(state_path), os.path.getsize(state_path))
        self.assertEqual(before, after)

    def test_store_creates_only_its_own_file(self):
        self.store.append_graph(self.bundle.graph)
        files = sorted(os.listdir(self._tmp.name))
        self.assertIn("tv.sqlite3", files)
        self.assertEqual(len(files), 1, f"临时目录出现了意外文件：{files}")


class TestEdgeIntegrity(StoreTestCase):
    """F-3：三张边表受保护，且边表不一致必须能被发现。"""

    EDGE_TABLES = ("record_origin", "record_evidence", "origin_evidence")

    def test_edge_triggers_exist(self):
        """F-3：三张边表都必须有 UPDATE / DELETE 触发器。"""
        rows = self.store._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        ).fetchall()
        names = {r[0] for r in rows}
        for table in self.EDGE_TABLES:
            self.assertIn(f"{table}_no_update", names, f"{table} 缺 UPDATE 触发器")
            self.assertIn(f"{table}_no_delete", names, f"{table} 缺 DELETE 触发器")

    def test_edge_delete_blocked(self):
        """F-3：边记录不得被删除。"""
        self.store.append_graph(self.bundle.graph)
        for table in self.EDGE_TABLES:
            with self.assertRaises(sqlite3.Error, msg=f"{table} 允许 DELETE"):
                self.store._conn.execute(f"DELETE FROM {table}")
        # 事务仍可用，边数量未变
        self.assertEqual(
            self.store.edge_counts(),
            {"record_origin": 3, "record_evidence": 3, "origin_evidence": 3},
        )

    def test_edge_update_blocked(self):
        """F-3：边记录不得被 UPDATE 改写。"""
        self.store.append_graph(self.bundle.graph)
        cases = [
            ("record_origin", "origin_id", "ghost"),
            ("record_evidence", "ue_id", "ghost"),
            ("origin_evidence", "ue_id", "ghost"),
        ]
        for table, column, value in cases:
            with self.assertRaises(sqlite3.Error, msg=f"{table} 允许 UPDATE"):
                self.store._conn.execute(
                    f"UPDATE {table} SET {column} = ?", (value,)
                )

    def test_clean_db_passes_integrity_check(self):
        """F-3：正常保存后完整性校验通过，且与 edge_counts 一致。"""
        self.store.append_graph(self.bundle.graph)
        self.store.verify_edge_integrity()
        graph = self.store.load_graph()
        counts = self.store.edge_counts()
        self.assertEqual(counts["record_origin"], len(
            {(rid, oid) for oid, o in graph.origins.items() for rid in o.record_ids}
        ))
        self.assertEqual(counts["record_evidence"], len(
            {(rid, uid) for uid, ue in graph.underlying_evidences.items() for rid in ue.record_ids}
        ))
        self.assertEqual(counts["origin_evidence"], len(
            {(oid, uid) for oid, o in graph.origins.items() for uid in o.underlying_evidence_ids}
        ))

    def test_missing_edge_detected(self):
        """F-3：边表被破坏（触发器缺失后删除）时，load_graph 必须报错。"""
        self.store.append_graph(self.bundle.graph)
        # 模拟保护机制缺失：先摘掉触发器再删边
        self.store._conn.execute("DROP TRIGGER record_origin_no_delete")
        self.store._conn.execute("DELETE FROM record_origin")
        self.store._conn.commit()

        with self.assertRaises(StorageError) as ctx:
            self.store.load_graph()
        self.assertIn("record_origin", str(ctx.exception))

        # 完整性校验同样必须报错，且不能靠关闭校验来「通过」
        with self.assertRaises(StorageError):
            self.store.verify_edge_integrity()

    def test_extra_edge_detected(self):
        """F-3：边表出现冗余记录同样必须被发现。"""
        self.store.append_graph(self.bundle.graph)
        self.store._conn.execute("DROP TRIGGER record_origin_no_update")
        self.store._conn.execute(
            "INSERT INTO record_origin (record_id, origin_id) VALUES ('r1','o2')"
        )
        self.store._conn.commit()
        with self.assertRaises(StorageError) as ctx:
            self.store.load_graph()
        self.assertIn("冗余", str(ctx.exception))

    def test_rollback_keeps_edges_consistent(self):
        """F-3：事务回滚后主记录与边记录必须一起归零。"""
        original = Store._insert_entity
        calls = {"n": 0}

        def flaky(self, table, entity_id, payload, created_at=None):
            calls["n"] += 1
            if calls["n"] == 9:
                raise RuntimeError("模拟中途失败")
            return original(self, table, entity_id, payload, created_at)

        Store._insert_entity = flaky
        try:
            with self.assertRaises(RuntimeError):
                self.store.append_graph(self.bundle.graph)
        finally:
            Store._insert_entity = original

        self.assertEqual(self.store.counts()["records"], 0)
        self.assertEqual(
            self.store.edge_counts(),
            {"record_origin": 0, "record_evidence": 0, "origin_evidence": 0},
        )
        self.store.verify_edge_integrity()  # 空库也是一致的


class TestV6FallbackPersistence(StoreTestCase):
    """F-1：回退后的图必须可保存、重新读取、序列化并校验。"""

    def test_fallback_graph_roundtrip(self):
        payload = fixtures.payload_copy()
        del payload["independence_proofs"][0]["review"]
        bundle = load_manual_bundle(payload)
        self.assertEqual(bundle.graph.proofs["pf1"].status, "UNVERIFIED")

        self.store.append_graph(bundle.graph)
        reopened = Store(self.db_path)
        try:
            loaded = reopened.load_graph()
            self.assertIn("pf1", loaded.proofs)
            self.assertEqual(loaded.proofs["pf1"].status, "UNVERIFIED")
            for rel in loaded.relations.values():
                for pid in rel.evidence.proof_ids:
                    self.assertIn(pid, loaded.proofs)
            loaded.validate()
            self.assertEqual(loaded.to_dict(), bundle.graph.to_dict())
            reopened.verify_edge_integrity(loaded)
        finally:
            reopened.close()


class TestGraphValidationGate(StoreTestCase):
    """G-2：写入前与回读后都必须过模型校验。"""

    FAKE = "City have been acquitted of all charges"

    def _tamper_link(self, graph):
        """绕过 add_link 直接改字典，模拟旁路写入。"""
        lid = next(iter(graph.links))
        old = graph.links[lid]
        graph.links[lid] = ClaimEvidenceLink(
            link_id=lid,
            claim_id=old.claim_id,
            element_id=old.element_id,
            ue_id=old.ue_id,
            record_id=old.record_id,
            supporting_evidence_span=self.FAKE,
            verification_status="HUMAN_VERIFIED",
        )
        return lid

    def test_append_rejects_invalid_graph_without_partial_write(self):
        """场景 1：伪造 span 的图不得写入任何记录（含边表）。"""
        graph = self.bundle.graph
        self._tamper_link(graph)
        with self.assertRaises(StorageError):
            self.store.append_graph(graph)
        self.assertEqual(sum(self.store.counts().values()), 0, self.store.counts())
        self.assertEqual(sum(self.store.edge_counts().values()), 0, self.store.edge_counts())
        self.store.verify_edge_integrity()  # 空库仍然自洽

    def test_append_valid_graph_still_works(self):
        inserted = self.store.append_graph(self.bundle.graph)
        self.assertGreater(sum(inserted.values()), 0)
        self.assertGreater(sum(self.store.edge_counts().values()), 0)

    def test_load_rejects_tampered_payload_span(self):
        """场景 2：绕过触发器改写 payload 后，默认 load_graph() 必须拒绝。"""
        self.store.append_graph(self.bundle.graph)
        lid = next(iter(self.bundle.graph.links))
        row = self.store._conn.execute(
            "SELECT payload FROM claim_evidence_links WHERE link_id = ?", (lid,)
        ).fetchone()
        data = json.loads(row["payload"])
        data["supporting_evidence_span"] = self.FAKE
        data["verification_status"] = "HUMAN_VERIFIED"
        blob = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with self.store._conn:
            self.store._conn.execute("DROP TRIGGER claim_evidence_links_no_update")
            self.store._conn.execute(
                "UPDATE claim_evidence_links SET payload = ? WHERE link_id = ?",
                (blob, lid),
            )
        with self.assertRaises(StorageError):
            self.store.load_graph()
        # verify_edges=False 只能跳过边表校验，不能跳过图模型校验
        with self.assertRaises(StorageError):
            self.store.load_graph(verify_edges=False)

    def test_load_clean_db_still_passes(self):
        self.store.append_graph(self.bundle.graph)
        loaded = self.store.load_graph()
        self.assertEqual(loaded.to_dict(), self.bundle.graph.to_dict())


class TestSupersedeIntegrity(StoreTestCase):
    """E-4：superseded_by 不得悬空，事务语义必须完整。"""

    def _with_two_relations(self):
        payload = fixtures.payload_copy()
        rel2 = dict(payload["relations"][0])
        rel2["relation_id"] = "rel2"
        rel2["element_ids"] = ["e2"]
        payload["relations"].append(rel2)
        self.store.append_graph(load_manual_bundle(payload).graph)

    def test_both_exist_succeeds(self):
        self._with_two_relations()
        self.store.mark_superseded("relations", "rel1", "rel2")
        self.assertEqual(
            self.store.load_graph().relations["rel1"].superseded_by, "rel2"
        )

    def test_old_missing_rejected(self):
        self._with_two_relations()
        with self.assertRaises(StorageError):
            self.store.mark_superseded("relations", "rel_missing", "rel2")

    def test_new_missing_rejected(self):
        self._with_two_relations()
        with self.assertRaises(StorageError):
            self.store.mark_superseded("relations", "rel1", "rel_missing")

    def test_new_missing_leaves_no_dangling(self):
        self._with_two_relations()
        with self.assertRaises(StorageError):
            self.store.mark_superseded("relations", "rel1", "rel_ghost")
        row = self.store._conn.execute(
            "SELECT superseded_by FROM relations WHERE relation_id = 'rel1'"
        ).fetchone()
        self.assertIsNone(row["superseded_by"])

    def test_self_reference_rejected(self):
        self._with_two_relations()
        with self.assertRaises(StorageError):
            self.store.mark_superseded("relations", "rel1", "rel1")

    def test_unknown_table_rejected(self):
        with self.assertRaises(StorageError):
            self.store.mark_superseded("not_a_table", "a", "b")

    def test_append_and_supersede_success(self):
        self._with_two_relations()
        payload = dict(self.store.load_graph().relations["rel1"].to_dict())
        payload["relation_id"] = "rel3"
        payload.pop("superseded_by", None)
        self.store.append_and_supersede("relations", "rel3", payload, "rel1")
        graph = self.store.load_graph()
        self.assertEqual(graph.relations["rel1"].superseded_by, "rel3")
        self.assertIn("rel3", graph.relations)

    def test_append_and_supersede_rollback_when_old_missing(self):
        self._with_two_relations()
        payload = dict(self.store.load_graph().relations["rel1"].to_dict())
        payload["relation_id"] = "rel3"
        payload.pop("superseded_by", None)
        with self.assertRaises(StorageError):
            self.store.append_and_supersede(
                "relations", "rel3", payload, "rel_missing"
            )
        self.assertNotIn("rel3", self.store.load_graph().relations)

    def test_append_and_supersede_rollback_when_new_conflicts(self):
        """新版本写入失败 → 旧记录不得被标记（整体回滚）。"""
        self._with_two_relations()
        conflicting = dict(self.store.load_graph().relations["rel2"].to_dict())
        conflicting["element_ids"] = ["e1"]  # 与库中 rel2 内容不同
        conflicting.pop("superseded_by", None)
        with self.assertRaises(StorageError):
            self.store.append_and_supersede(
                "relations", "rel2", conflicting, "rel1"
            )
        graph = self.store.load_graph()
        self.assertIsNone(graph.relations["rel1"].superseded_by)
        self.assertEqual(graph.relations["rel2"].element_ids, ("e2",))

    def test_payload_id_mismatch_rejected(self):
        """E-4：payload 主键与 new_id 不一致时不得写入（防止键与对象 ID 分离）。"""
        self._with_two_relations()
        payload = dict(self.store.load_graph().relations["rel1"].to_dict())
        payload["relation_id"] = "rel_other"  # 与 new_id 不一致
        payload.pop("superseded_by", None)
        with self.assertRaises(StorageError):
            self.store.append_and_supersede("relations", "rel3", payload, "rel1")
        graph = self.store.load_graph()
        self.assertNotIn("rel3", graph.relations)
        self.assertIsNone(graph.relations["rel1"].superseded_by)

    def test_payload_id_injected_when_missing(self):
        """E-4：payload 省略主键时自动补写，回读不会缺主键。"""
        self._with_two_relations()
        payload = dict(self.store.load_graph().relations["rel1"].to_dict())
        payload.pop("relation_id", None)
        payload.pop("superseded_by", None)
        self.store.append_and_supersede("relations", "rel3", payload, "rel1")
        graph = self.store.load_graph()
        self.assertEqual(graph.relations["rel1"].superseded_by, "rel3")
        self.assertEqual(graph.relations["rel3"].relation_id, "rel3")


class TestProofIdempotencyPersistence(StoreTestCase):
    """E-1：内存与 SQLite 对「同一 Proof」的判定必须一致。"""

    def test_append_twice_keeps_first_created_at(self):
        payload = fixtures.payload_copy()
        payload["relations"] = []
        payload["independence_proofs"] = [
            {
                "object_type": "UNDERLYING_EVIDENCE",
                "subject_id": "u1",
                "material_url": "https://example.com/a",
                "detail": "说明",
                "status": "UNVERIFIED",
            }
        ]
        first = load_manual_bundle(payload)
        pid = next(iter(first.graph.proofs))
        self.store.append_graph(first.graph)
        first_created = self.store.load_graph().proofs[pid].created_at

        second = load_manual_bundle(payload)
        inserted = self.store.append_graph(second.graph)
        self.assertEqual(inserted["independence_proofs"], 0)
        self.assertEqual(self.store.load_graph().proofs[pid].created_at, first_created)

        # 内存层同样幂等：合并两份独立导入不抛错
        first.graph.add_proof(next(iter(second.graph.proofs.values())))
        self.assertEqual(len(first.graph.proofs), 1)


class _VersionedStoreCase(StoreTestCase):
    """预置一条版本链：``rel1`` 已被 ``rel2`` 取代。"""

    def seed_versioned(self):
        payload = fixtures.payload_copy()
        rel2 = dict(payload["relations"][0])
        rel2["relation_id"] = "rel2"
        rel2["element_ids"] = ["e2"]
        payload["relations"].append(rel2)
        self.store.append_graph(load_manual_bundle(payload).graph)
        self.store.mark_superseded("relations", "rel1", "rel2")


class TestVersionChainRoundtrip(_VersionedStoreCase):
    """P-3：读出来的必须能写回去，且不丢失版本关系。"""

    def test_read_keeps_version_link(self):
        self.seed_versioned()
        self.assertEqual(
            self.store.load_graph().relations["rel1"].superseded_by, "rel2"
        )

    def test_append_graph_of_loaded_graph_does_not_fail(self):
        self.seed_versioned()
        loaded = self.store.load_graph()
        inserted = self.store.append_graph(loaded)
        self.assertEqual(sum(inserted.values()), 0, inserted)

    def test_second_read_is_identical(self):
        self.seed_versioned()
        first = self.store.load_graph()
        self.store.append_graph(first)
        second = self.store.load_graph()
        self.assertEqual(second.to_dict(), first.to_dict())

    def test_graph_without_version_chain_still_idempotent(self):
        self.store.append_graph(fixtures.load_bundle().graph)
        inserted = self.store.append_graph(fixtures.build_graph())
        self.assertEqual(sum(inserted.values()), 0, inserted)
        self.store.append_graph(self.store.load_graph())
        self.assertEqual(len(self.store.load_graph().relations), 1)

    def test_version_chain_survives_reopen(self):
        self.seed_versioned()
        self.store.close()
        reopened = Store(self.db_path)
        try:
            self.assertEqual(
                reopened.load_graph().relations["rel1"].superseded_by, "rel2"
            )
        finally:
            reopened.close()

    def test_contradictory_superseded_by_rejected(self):
        """P-3：payload 与列真正矛盾时必须报错，不得静默取其一。"""
        self.seed_versioned()
        payload = dict(self.store.load_graph().relations["rel1"].to_dict())
        payload["superseded_by"] = "rel_other"
        with self.assertRaises(StorageError):
            self.store._insert_entity("relations", "rel1", payload)

    def test_write_versioned_graph_into_empty_db(self):
        """P-4：新行的 superseded_by 目标先写，链尾优先。"""
        self.seed_versioned()
        snapshot = self.store.load_graph()
        other_path = os.path.join(self._tmp.name, "copy.sqlite3")
        other = Store(other_path)
        try:
            other.append_graph(snapshot)
            self.assertEqual(
                other.load_graph().relations["rel1"].superseded_by, "rel2"
            )
        finally:
            other.close()


class TestVersionChainDbGuards(_VersionedStoreCase):
    """P-4：版本链保护必须下沉到 SQLite，而不是只靠 Python API。"""

    def _raw(self, sql, params=()):
        with self.store._conn:
            self.store._conn.execute(sql, params)

    def test_guard_triggers_exist(self):
        names = {
            r[0]
            for r in self.store._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            )
        }
        for table in (
            "origins",
            "underlying_evidences",
            "claims",
            "relations",
            "independence_proofs",
        ):
            self.assertIn(f"{table}_sb_insert_guard", names)
            self.assertIn(f"{table}_sb_update_guard", names)

    def test_sql_update_to_dangling_blocked(self):
        self.seed_versioned()
        with self.assertRaises(sqlite3.Error):
            self._raw(
                "UPDATE relations SET superseded_by = 'ghost' WHERE relation_id = 'rel2'"
            )

    def test_sql_update_to_self_blocked(self):
        self.seed_versioned()
        with self.assertRaises(sqlite3.Error):
            self._raw(
                "UPDATE relations SET superseded_by = 'rel2' WHERE relation_id = 'rel2'"
            )

    def test_sql_insert_with_dangling_target_blocked(self):
        self.seed_versioned()
        with self.assertRaises(sqlite3.Error):
            self._raw(
                "INSERT INTO relations (relation_id, payload, created_at, superseded_by)"
                " VALUES ('relx', '{}', '2026-11-09T00:00:00+08:00', 'ghost')"
            )

    def test_legal_append_and_supersede_not_blocked(self):
        self.seed_versioned()
        payload = dict(self.store.load_graph().relations["rel2"].to_dict())
        payload["relation_id"] = "rel3"
        payload.pop("superseded_by", None)
        self.store.append_and_supersede("relations", "rel3", payload, "rel2")
        self.assertEqual(
            self.store.load_graph().relations["rel2"].superseded_by, "rel3"
        )

    def test_failed_transaction_rolls_back(self):
        self.seed_versioned()
        before = self.store.counts()
        payload = dict(self.store.load_graph().relations["rel2"].to_dict())
        payload["element_ids"] = ["e1"]  # 与库中 rel2 冲突
        payload.pop("superseded_by", None)
        with self.assertRaises(StorageError):
            self.store.append_and_supersede("relations", "rel2", payload, "rel1")
        self.assertEqual(self.store.counts(), before)

    def test_load_graph_detects_historical_dangling(self):
        self.seed_versioned()
        self.store._conn.execute("DROP TRIGGER relations_sb_update_guard")
        self._raw(
            "UPDATE relations SET superseded_by = 'ghost' WHERE relation_id = 'rel2'"
        )
        with self.assertRaises(StorageError) as ctx:
            self.store.load_graph()
        self.assertIn("版本链", str(ctx.exception))

    def test_load_graph_detects_self_reference(self):
        self.seed_versioned()
        self.store._conn.execute("DROP TRIGGER relations_sb_update_guard")
        self._raw(
            "UPDATE relations SET superseded_by = 'rel2' WHERE relation_id = 'rel2'"
        )
        with self.assertRaises(StorageError) as ctx:
            self.store.load_graph()
        self.assertIn("自身", str(ctx.exception))


class TestConflictNotVersioned(_VersionedStoreCase):
    """P-3b：Conflict 不参与 superseded_by 版本链。"""

    def test_mark_superseded_rejected(self):
        self.seed_versioned()
        with self.assertRaises(StorageError) as ctx:
            self.store.mark_superseded("conflicts", "cf1", "cf2")
        self.assertIn("不支持版本链", str(ctx.exception))

    def test_append_and_supersede_rejected(self):
        self.seed_versioned()
        with self.assertRaises(StorageError) as ctx:
            self.store.append_and_supersede(
                "conflicts", "cf2", {"conflict_id": "cf2"}, "cf1"
            )
        self.assertIn("不支持版本链", str(ctx.exception))

    def test_conflict_has_only_insert_sb_guard(self):
        """KL-5：conflicts 只有「拒绝写入非空 sb」的守卫，没有可更新路径。

        旧断言是「不存在任何 ``conflicts_sb_*`` 触发器」——那时冲突表在写入期
        完全没有 sb 保护，越界只能等 ``load_graph`` 回读才发现。KL-5 之后改为
        更强的性质：INSERT 一侧显式拒绝，UPDATE 一侧由整表 ``no_update`` 兜住，
        因此**不存在** ``conflicts_sb_update_guard``（那意味着 sb 可被更新）。
        """
        names = {
            r[0]
            for r in self.store._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            )
        }
        self.assertIn("conflicts_sb_insert_guard", names)
        self.assertNotIn("conflicts_sb_update_guard", names)
        self.assertIn("conflicts_no_update", names)

    def test_conflict_table_is_fully_immutable(self):
        payload = fixtures.payload_copy()
        payload["conflicts"] = [
            {"conflict_id": "cf1", "claim_id": "c1", "element_ids": ["e1"]}
        ]
        self.store.append_graph(load_manual_bundle(payload).graph)
        with self.assertRaises(sqlite3.Error):
            self._raw_update()

    def _raw_update(self):
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE conflicts SET superseded_by = 'cf2' WHERE conflict_id = 'cf1'"
            )

    def test_legacy_conflict_version_link_reported(self):
        """P-3b：旧库中 conflict 带 superseded_by 时明确报错，不静默丢弃。"""
        payload = fixtures.payload_copy()
        payload["conflicts"] = [
            {"conflict_id": "cf1", "claim_id": "c1", "element_ids": ["e1"]},
            {"conflict_id": "cf2", "claim_id": "c1", "element_ids": ["e2"]},
        ]
        self.store.append_graph(load_manual_bundle(payload).graph)
        self.store._conn.execute("DROP TRIGGER conflicts_no_update")
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE conflicts SET superseded_by = 'cf2' WHERE conflict_id = 'cf1'"
            )
        with self.assertRaises(StorageError) as ctx:
            self.store.load_graph()
        self.assertIn("不支持 superseded_by 版本链", str(ctx.exception))
        # 原数据必须保留
        row = self.store._conn.execute(
            "SELECT superseded_by FROM conflicts WHERE conflict_id = 'cf1'"
        ).fetchone()
        self.assertEqual(row["superseded_by"], "cf2")


class TestLegacyVersionMetadata(StoreTestCase):
    """P-3：旧版「payload 有、列没有」的版本关系必须可无损迁移。"""

    def _make_legacy(self):
        payload = fixtures.payload_copy()
        rel2 = dict(payload["relations"][0])
        rel2["relation_id"] = "rel2"
        rel2["element_ids"] = ["e2"]
        payload["relations"].append(rel2)
        self.store.append_graph(load_manual_bundle(payload).graph)

        row = self.store._conn.execute(
            "SELECT payload FROM relations WHERE relation_id = 'rel1'"
        ).fetchone()
        data = json.loads(row["payload"])
        data["superseded_by"] = "rel2"
        blob = json.dumps(
            data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        self.store._conn.execute("DROP TRIGGER relations_guard_payload")
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE relations SET payload = ? WHERE relation_id = 'rel1'", (blob,)
            )

    def test_load_refuses_to_drop_legacy_link(self):
        self._make_legacy()
        with self.assertRaises(StorageError) as ctx:
            self.store.load_graph()
        self.assertIn("repair_version_metadata", str(ctx.exception))

    def test_repair_migrates_losslessly(self):
        self._make_legacy()
        migrated = self.store.repair_version_metadata()
        self.assertEqual(migrated.get("relations"), 1)
        graph = self.store.load_graph()
        self.assertEqual(graph.relations["rel1"].superseded_by, "rel2")

    def test_after_repair_rewrite_is_idempotent(self):
        self._make_legacy()
        self.store.repair_version_metadata()
        graph = self.store.load_graph()
        self.assertEqual(sum(self.store.append_graph(graph).values()), 0)

    def test_clean_db_repair_is_noop(self):
        self.store.append_graph(fixtures.load_bundle().graph)
        self.assertEqual(self.store.repair_version_metadata(), {})


class TestReviewIntegrityGate(StoreTestCase):
    """P-6：公开接口与批量写入共用同一完整性闸门。"""

    @staticmethod
    def _with_incomplete_proof(payload):
        payload["independence_proofs"].append(
            {
                "proof_id": "pf2",
                "object_type": "UNDERLYING_EVIDENCE",
                "subject_id": "u2",
                "status": "HUMAN_VERIFIED",
                "material_url": "https://example.com/b",
                "review": {
                    "reviewer": "运营负责人",
                    "reviewed_at": "2026-11-09T10:00:00+08:00",
                },
            }
        )
        return payload

    def test_incomplete_review_never_enters_review_records(self):
        payload = self._with_incomplete_proof(fixtures.payload_copy())
        self.store.append_graph(load_manual_bundle(payload).graph)
        self.assertEqual(self.store.counts()["review_records"], 1)  # 只有 pf1

    def test_skip_is_traceable(self):
        payload = self._with_incomplete_proof(fixtures.payload_copy())
        self.store.append_graph(load_manual_bundle(payload).graph)
        self.assertTrue(
            any("pf2" in w and "不完整" in w for w in self.store.last_warnings),
            self.store.last_warnings,
        )

    def test_entity_itself_is_still_saved(self):
        payload = self._with_incomplete_proof(fixtures.payload_copy())
        self.store.append_graph(load_manual_bundle(payload).graph)
        graph = self.store.load_graph()
        self.assertIn("pf2", graph.proofs)
        self.assertEqual(graph.proofs["pf2"].status, "UNVERIFIED")

    def test_one_incomplete_review_does_not_block_others(self):
        payload = self._with_incomplete_proof(fixtures.payload_copy())
        self.store.append_graph(load_manual_bundle(payload).graph)
        reviews = self.store.load_reviews()
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0].conclusion, "same_root_confirmed")

    def test_public_api_still_rejects(self):
        self.store.append_graph(self.bundle.graph)
        incomplete = ReviewRecord(
            reviewer="x", reviewed_at="2026-11-09T10:00:00+08:00", reason="", conclusion=""
        )
        before = self.store.counts()["review_records"]
        with self.assertRaises(StorageError) as ctx:
            self.store.append_review("proof", "pf1", incomplete)
        self.assertIn("不完整", str(ctx.exception))
        self.assertEqual(self.store.counts()["review_records"], before)

    def test_complete_review_has_no_warning(self):
        self.store.append_graph(self.bundle.graph)
        self.assertEqual(self.store.last_warnings, [])


class TestVersionChainCycle(_VersionedStoreCase):
    """P-4 补充：``superseded_by`` 链必须无环。

    环一旦成立就没有任何记录是「当前版本」，下游沿链找最新版本会死循环或
    取不到唯一值。因此写入期拒绝（``_would_create_cycle``）+ 回读期兜底
    （``verify_version_chain``）两层都要覆盖。
    """

    def _seed_three(self):
        """三条互不相关的 relation：rel1 / rel2 / rel3。"""
        payload = fixtures.payload_copy()
        rel1 = payload["relations"][0]
        rel2 = dict(rel1)
        rel2["relation_id"] = "rel2"
        rel2["element_ids"] = ["e2"]
        rel3 = dict(rel1)
        rel3["relation_id"] = "rel3"
        rel3["element_ids"] = []
        payload["relations"] = [rel1, rel2, rel3]
        self.store.append_graph(load_manual_bundle(payload).graph)

    def _sb(self, relation_id):
        row = self.store._conn.execute(
            "SELECT superseded_by FROM relations WHERE relation_id = ?", (relation_id,)
        ).fetchone()
        return row["superseded_by"]

    # -- 写入期：直接环 -------------------------------------------------
    def test_mark_superseded_direct_cycle_rejected(self):
        """A -> B -> A：反向标记必须被拒绝。"""
        self.seed_versioned()
        with self.assertRaises(StorageError) as ctx:
            self.store.mark_superseded("relations", "rel2", "rel1")
        self.assertIn("不得成环", str(ctx.exception))
        self.assertIn("rel1 -> rel2 -> rel1", str(ctx.exception))
        # 原链保持不变
        self.assertEqual(self._sb("rel1"), "rel2")
        self.assertIsNone(self._sb("rel2"))

    def test_mark_superseded_multi_node_cycle_rejected(self):
        """A -> B -> C -> A：三节点环也必须被拒绝。"""
        self._seed_three()
        self.store.mark_superseded("relations", "rel1", "rel2")
        self.store.mark_superseded("relations", "rel2", "rel3")
        with self.assertRaises(StorageError) as ctx:
            self.store.mark_superseded("relations", "rel3", "rel1")
        self.assertIn("不得成环", str(ctx.exception))
        self.assertIn("rel1 -> rel2 -> rel3 -> rel1", str(ctx.exception))
        self.assertIsNone(self._sb("rel3"))

    # -- 写入期：append_and_supersede -----------------------------------
    def test_append_and_supersede_cycle_via_existing_id_rejected(self):
        """目标已存在时 ``_insert_entity`` 返回 False，仍必须做环检查。"""
        self.seed_versioned()
        payload = dict(self.store.load_graph().relations["rel1"].to_dict())
        payload.pop("superseded_by", None)
        before = self.store.counts()
        with self.assertRaises(StorageError) as ctx:
            self.store.append_and_supersede("relations", "rel1", payload, "rel2")
        self.assertIn("不得成环", str(ctx.exception))
        # 幂等插入没有新增行，标记也必须没有发生
        self.assertEqual(self.store.counts(), before)
        self.assertEqual(self._sb("rel1"), "rel2")
        self.assertIsNone(self._sb("rel2"))

    def test_append_and_supersede_normal_chain_still_passes(self):
        """E-4 合法用法不受影响：新 ID 追加到链尾。"""
        self._seed_three()
        payload = dict(self.store.load_graph().relations["rel1"].to_dict())
        payload["relation_id"] = "rel_new"
        payload.pop("superseded_by", None)
        self.store.append_and_supersede("relations", "rel_new", payload, "rel1")
        self.assertEqual(self._sb("rel1"), "rel_new")
        self.assertIn("rel_new", self.store.load_graph().relations)
        self.store.verify_version_chain()

    # -- 幂等不受影响 ---------------------------------------------------
    def test_repeat_mark_same_target_is_idempotent(self):
        """同一目标重复标记仍按幂等处理，不得被环检查误伤。"""
        self.seed_versioned()
        self.store.mark_superseded("relations", "rel1", "rel2")
        self.assertEqual(self._sb("rel1"), "rel2")

    def test_mark_other_target_after_chain_still_rejected(self):
        """已被标记的记录改写目标仍然报错（原有语义不变）。"""
        self._seed_three()
        self.store.mark_superseded("relations", "rel1", "rel2")
        with self.assertRaises(StorageError) as ctx:
            self.store.mark_superseded("relations", "rel1", "rel3")
        self.assertIn("拒绝改写", str(ctx.exception))

    # -- 回读期：历史环 ------------------------------------------------
    def _inject_cycle_by_sql(self):
        """模拟历史数据：直接用 SQL 造环（触发器只查存在性，不查环）。"""
        self._seed_three()
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE relations SET superseded_by = 'rel2' WHERE relation_id = 'rel1'"
            )
            self.store._conn.execute(
                "UPDATE relations SET superseded_by = 'rel3' WHERE relation_id = 'rel2'"
            )
            self.store._conn.execute(
                "UPDATE relations SET superseded_by = 'rel1' WHERE relation_id = 'rel3'"
            )

    def test_load_graph_rejects_historical_cycle(self):
        self._inject_cycle_by_sql()
        with self.assertRaises(StorageError) as ctx:
            self.store.load_graph()
        self.assertIn("存在环", str(ctx.exception))
        self.assertIn("rel1", str(ctx.exception))

    def test_verify_version_chain_reports_historical_cycle(self):
        self._inject_cycle_by_sql()
        with self.assertRaises(StorageError) as ctx:
            self.store.verify_version_chain()
        self.assertIn("存在环", str(ctx.exception))

    def test_cycle_message_is_not_duplicated(self):
        """同一个环被多个起点走到时只报一次。"""
        self._inject_cycle_by_sql()
        with self.assertRaises(StorageError) as ctx:
            self.store.verify_version_chain()
        self.assertEqual(str(ctx.exception).count("版本链存在环"), 1)

    def test_historical_data_preserved_when_cycle_reported(self):
        """报错不得顺手改数据。"""
        self._inject_cycle_by_sql()
        with self.assertRaises(StorageError):
            self.store.load_graph()
        self.assertEqual(self._sb("rel1"), "rel2")
        self.assertEqual(self._sb("rel2"), "rel3")
        self.assertEqual(self._sb("rel3"), "rel1")


class TestNonVersionedSupersedeGuard(StoreTestCase):
    """KL-5：``allow_supersede=False`` 的表在**写入期**拒绝非空 sb。"""

    NON_VERSIONED = (
        ("records", "record_id"),
        ("elements", "element_id"),
        ("claim_evidence_links", "link_id"),
        ("conflicts", "conflict_id"),
        ("topic_inputs", "topic_id"),
    )

    def _raw_insert(self, table, pk, entity_id, sb):
        with self.store._conn:
            self.store._conn.execute(
                f"INSERT INTO {table} ({pk}, payload, created_at, superseded_by)"
                " VALUES (?, ?, ?, ?)",
                (entity_id, "{}", "2026-11-09T10:00:00+08:00", sb),
            )

    def test_insert_with_superseded_by_rejected_for_all_non_versioned(self):
        self.store.append_graph(self.bundle.graph)
        for table, pk in self.NON_VERSIONED:
            with self.subTest(table=table):
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    self._raw_insert(table, pk, "x_probe", "x_target")
                self.assertIn("不支持 superseded_by 版本链", str(ctx.exception))

    def test_insert_with_null_superseded_by_still_allowed(self):
        """守卫只拦非空值，正常追加不受影响。"""
        self.store.append_graph(self.bundle.graph)
        with self.store._conn:
            self.store._conn.execute(
                "INSERT INTO topic_inputs (topic_id, payload, created_at, superseded_by)"
                " VALUES ('t_probe', '{}', '2026-11-09T10:00:00+08:00', NULL)"
            )
        row = self.store._conn.execute(
            "SELECT superseded_by FROM topic_inputs WHERE topic_id = 't_probe'"
        ).fetchone()
        self.assertIsNone(row["superseded_by"])

    def test_conflicts_update_with_superseded_by_rejected(self):
        """UPDATE 一侧由整表 ``no_update`` 兜住，sb 永远无法被写入。"""
        payload = fixtures.payload_copy()
        payload["conflicts"] = [
            {"conflict_id": "cf1", "claim_id": "c1", "element_ids": ["e1"]}
        ]
        self.store.append_graph(load_manual_bundle(payload).graph)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store._conn:
                self.store._conn.execute(
                    "UPDATE conflicts SET superseded_by = 'cf1' WHERE conflict_id = 'cf1'"
                )

    def test_conflict_history_and_status_unaffected(self):
        """守卫只约束 sb 列，conflict_history / conflict_status 照常写入。"""
        graph = fixtures.build_graph()
        graph.add_conflict(
            ConflictRecord(
                conflict_id="cf1",
                claim_id="c1",
                element_ids=("e1",),
                conflict_status="RESOLVED",
                conflict_history=(
                    {"status": "UNRESOLVED", "at": "2026-11-09T10:00:00+08:00"},
                    {"status": "RESOLVED", "at": "2026-11-09T11:00:00+08:00"},
                ),
            )
        )
        self.store.append_graph(graph)
        loaded = self.store.load_graph()
        self.assertEqual(loaded.conflicts["cf1"].conflict_status, "RESOLVED")
        self.assertEqual(len(loaded.conflicts["cf1"].conflict_history), 2)

    def test_versioned_tables_keep_legal_behaviour(self):
        """五张允许版本化的表不受影响。"""
        payload = fixtures.payload_copy()
        rel2 = dict(payload["relations"][0])
        rel2["relation_id"] = "rel2"
        rel2["element_ids"] = ["e2"]
        payload["relations"].append(rel2)
        self.store.append_graph(load_manual_bundle(payload).graph)
        self.store.mark_superseded("relations", "rel1", "rel2")
        self.assertEqual(
            self.store.load_graph().relations["rel1"].superseded_by, "rel2"
        )

    def test_legacy_conflict_link_still_reported_on_load(self):
        """KL-5.5：写入期被挡住后，回读期的历史数据检查必须保留。"""
        payload = fixtures.payload_copy()
        payload["conflicts"] = [
            {"conflict_id": "cf1", "claim_id": "c1", "element_ids": ["e1"]},
            {"conflict_id": "cf2", "claim_id": "c1", "element_ids": ["e2"]},
        ]
        self.store.append_graph(load_manual_bundle(payload).graph)
        # 模拟旧库：先摘掉新守卫，再写入越界列
        self.store._conn.execute("DROP TRIGGER conflicts_sb_insert_guard")
        with self.store._conn:
            self.store._conn.execute(
                "INSERT INTO conflicts (conflict_id, payload, created_at, superseded_by)"
                " VALUES ('cf3', ?, '2026-11-09T10:00:00+08:00', 'cf1')",
                (json.dumps({"conflict_id": "cf3", "claim_id": "c1", "element_ids": ["e1"]}),),
            )
        with self.assertRaises(StorageError) as ctx:
            self.store.load_graph()
        self.assertIn("不支持 superseded_by 版本链", str(ctx.exception))


class TestRepairConflictReport(StoreTestCase):
    """KL-2：payload 与列都有值且不同 → 报错并列出实体 ID，不猜值、不改数据。"""

    def _seed_three_relations(self):
        payload = fixtures.payload_copy()
        rel1 = payload["relations"][0]
        rel2 = dict(rel1)
        rel2["relation_id"] = "rel2"
        rel2["element_ids"] = ["e2"]
        rel3 = dict(rel1)
        rel3["relation_id"] = "rel3"
        rel3["element_ids"] = []
        payload["relations"] = [rel1, rel2, rel3]
        self.store.append_graph(load_manual_bundle(payload).graph)

    def _set_payload_sb(self, entity_id, value):
        """直接改写 payload 中的 superseded_by（模拟旧版写入）。"""
        self.store._conn.execute("DROP TRIGGER IF EXISTS relations_guard_payload")
        row = self.store._conn.execute(
            "SELECT payload FROM relations WHERE relation_id = ?", (entity_id,)
        ).fetchone()
        data = json.loads(row["payload"])
        data["superseded_by"] = value
        blob = json.dumps(
            data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE relations SET payload = ? WHERE relation_id = ?", (blob, entity_id)
            )

    def _make_conflict(self, entity_id="rel1", column="rel2", declared="rel3"):
        """制造「列与 payload 都有值且不同」的行。"""
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE relations SET superseded_by = ? WHERE relation_id = ?",
                (column, entity_id),
            )
        self._set_payload_sb(entity_id, declared)

    def _column(self, entity_id):
        row = self.store._conn.execute(
            "SELECT superseded_by FROM relations WHERE relation_id = ?", (entity_id,)
        ).fetchone()
        return row["superseded_by"]

    def _payload_sb(self, entity_id):
        row = self.store._conn.execute(
            "SELECT payload FROM relations WHERE relation_id = ?", (entity_id,)
        ).fetchone()
        return json.loads(row["payload"])["superseded_by"]

    def test_conflict_is_reported_with_entity_id(self):
        self._seed_three_relations()
        self._make_conflict()
        with self.assertRaises(StorageError) as ctx:
            self.store.repair_version_metadata()
        message = str(ctx.exception)
        self.assertIn("rel1", message)
        self.assertIn("rel2", message)  # 列值
        self.assertIn("rel3", message)  # payload 值
        self.assertIn("冲突", message)

    def test_conflict_row_is_not_modified(self):
        self._seed_three_relations()
        self._make_conflict()
        with self.assertRaises(StorageError):
            self.store.repair_version_metadata()
        self.assertEqual(self._column("rel1"), "rel2")
        self.assertEqual(self._payload_sb("rel1"), "rel3")

    def test_repair_rolls_back_migratable_rows(self):
        """一个可迁移行 + 一个冲突行 → 整体回滚，可迁移行保持 NULL。"""
        self._seed_three_relations()
        self._make_conflict()
        # rel2 是「payload 有、列没有」的合法遗留
        self._set_payload_sb("rel2", "rel3")
        with self.assertRaises(StorageError):
            self.store.repair_version_metadata()
        self.assertIsNone(self._column("rel2"))

    def test_legal_migration_still_lossless(self):
        """KL-2.7：合法旧数据的无损迁移不变。"""
        self._seed_three_relations()
        self._set_payload_sb("rel1", "rel2")
        migrated = self.store.repair_version_metadata()
        self.assertEqual(migrated.get("relations"), 1)
        self.assertEqual(self._column("rel1"), "rel2")
        self.assertEqual(
            self.store.load_graph().relations["rel1"].superseded_by, "rel2"
        )

    def test_repair_is_idempotent_after_success(self):
        self._seed_three_relations()
        self._set_payload_sb("rel1", "rel2")
        self.assertEqual(self.store.repair_version_metadata().get("relations"), 1)
        self.assertEqual(self.store.repair_version_metadata(), {})

    def test_consistent_rows_untouched(self):
        """列与 payload 一致的行不报错、不改写。"""
        self._seed_three_relations()
        self.store.mark_superseded("relations", "rel1", "rel2")
        before = self._column("rel1")
        self.assertEqual(self.store.repair_version_metadata(), {})
        self.assertEqual(self._column("rel1"), before)


class TestBrokenTargetChain(_VersionedStoreCase):
    """NEW-1：目标链**本身已经含环**时，必须拒绝继续追加版本关系。

    与 ``TestVersionChainCycle`` 的区别：那组用例检验「本次写入会新造环」，
    这组检验「环早就存在、本次写入只是往坏链上再挂一个版本」。后者的旧实现
    在 ``_would_create_cycle`` 撞上已访问节点时直接 ``return None`` 放行。
    """

    def _seed_four(self):
        """四条互不相关的 relation：rel1 / rel2 / rel3 / rel4。"""
        payload = fixtures.payload_copy()
        base = payload["relations"][0]
        relations = [base]
        for rid, elements in (("rel2", ["e2"]), ("rel3", []), ("rel4", [])):
            item = dict(base)
            item["relation_id"] = rid
            item["element_ids"] = elements
            relations.append(item)
        payload["relations"] = relations
        self.store.append_graph(load_manual_bundle(payload).graph)

    def _sb(self, relation_id):
        row = self.store._conn.execute(
            "SELECT superseded_by FROM relations WHERE relation_id = ?", (relation_id,)
        ).fetchone()
        return row["superseded_by"]

    def _inject_cycle(self, *pairs):
        """直接用 SQL 造环，模拟历史坏数据（写入期检查挡不住裸 SQL）。"""
        with self.store._conn:
            for src, dst in pairs:
                self.store._conn.execute(
                    "UPDATE relations SET superseded_by = ? WHERE relation_id = ?",
                    (dst, src),
                )

    def _all_sb(self):
        return {
            row["relation_id"]: row["superseded_by"]
            for row in self.store._conn.execute(
                "SELECT relation_id, superseded_by FROM relations"
            )
        }

    def _payload_of(self, relation_id):
        """直接读 payload。

        库里已有环时 ``load_graph`` 会拒绝读取（这正是回读兜底的预期行为），
        所以准备新版本 payload 时必须绕开它。
        """
        row = self.store._conn.execute(
            "SELECT payload FROM relations WHERE relation_id = ?", (relation_id,)
        ).fetchone()
        payload = json.loads(row["payload"])
        payload.pop("superseded_by", None)
        return payload

    # -- 场景 C / D：目标链已含环 ---------------------------------------
    def test_write_into_existing_cycle_rejected(self):
        """B -> C、C -> B 已存在，尝试 A -> B 必须被拒绝。"""
        self._seed_four()
        self._inject_cycle(("rel2", "rel3"), ("rel3", "rel2"))
        before = self._all_sb()
        with self.assertRaises(StorageError) as ctx:
            self.store.mark_superseded("relations", "rel1", "rel2")
        message = str(ctx.exception)
        self.assertIn("版本链已损坏", message)
        self.assertIn("rel2 -> rel3 -> rel2", message)
        # 拒绝之后一个字节都没变
        self.assertEqual(self._all_sb(), before)
        self.assertIsNone(self._sb("rel1"))

    def test_existing_cycle_not_containing_old_id_still_rejected(self):
        """环里没有 old_id 也必须拒绝——不能因为「没遇到 old_id」就放行。"""
        self._seed_four()
        self._inject_cycle(("rel3", "rel4"), ("rel4", "rel3"))
        before = self._all_sb()
        with self.assertRaises(StorageError) as ctx:
            self.store.mark_superseded("relations", "rel2", "rel3")
        message = str(ctx.exception)
        self.assertIn("版本链已损坏", message)
        self.assertIn("rel3 -> rel4 -> rel3", message)
        self.assertNotIn("rel2", message)  # old_id 不在环里，不应被当成环成员
        self.assertEqual(self._all_sb(), before)

    def test_message_reports_actual_cycle_not_the_walk_path(self):
        """by_id 在环外时，报出的必须是真正的环体，而不是整条行走路径。"""
        self._seed_four()
        # rel1 -> rel2，环是 rel2 <-> rel3
        self.store.mark_superseded("relations", "rel1", "rel2")
        self._inject_cycle(("rel2", "rel3"), ("rel3", "rel2"))
        with self.assertRaises(StorageError) as ctx:
            self.store.mark_superseded("relations", "rel4", "rel1")
        message = str(ctx.exception)
        self.assertIn("rel2 -> rel3 -> rel2", message)
        self.assertNotIn("rel1 -> rel2", message)

    def test_new_cycle_and_broken_chain_are_distinguished(self):
        """新造环报「不得成环」，坏链报「已损坏」，两种原因不得混用。"""
        self._seed_four()
        self.store.mark_superseded("relations", "rel1", "rel2")
        with self.assertRaises(StorageError) as ctx:
            self.store.mark_superseded("relations", "rel2", "rel1")
        self.assertIn("不得成环", str(ctx.exception))
        self.assertNotIn("已损坏", str(ctx.exception))

        self._inject_cycle(("rel2", "rel3"), ("rel3", "rel2"))
        with self.assertRaises(StorageError) as ctx2:
            self.store.mark_superseded("relations", "rel4", "rel2")
        self.assertIn("已损坏", str(ctx2.exception))
        self.assertNotIn("不得成环", str(ctx2.exception))

    # -- 场景 E：append_and_supersede -----------------------------------
    def test_append_and_supersede_into_broken_chain_rejected(self):
        """插入幂等返回 False 时，环检查仍必须执行。"""
        self._seed_four()
        self.store.mark_superseded("relations", "rel1", "rel2")
        self._inject_cycle(("rel2", "rel3"), ("rel3", "rel2"))
        payload = self._payload_of("rel2")
        before = self._all_sb()
        counts = self.store.counts()
        with self.assertRaises(StorageError) as ctx:
            self.store.append_and_supersede("relations", "rel2", payload, "rel1")
        self.assertIn("版本链已损坏", str(ctx.exception))
        self.assertEqual(self._all_sb(), before)
        self.assertEqual(self.store.counts(), counts)

    def test_append_and_supersede_rollback_leaves_no_partial_state(self):
        """拒绝后不得留下「新版本已写入」的中间态（E-4 原子性不变）。"""
        self._seed_four()
        self._inject_cycle(("rel2", "rel3"), ("rel3", "rel2"))
        payload = self._payload_of("rel1")
        payload["relation_id"] = "rel_brand_new"
        counts = self.store.counts()
        with self.assertRaises(StorageError):
            self.store.append_and_supersede(
                "relations", "rel_brand_new", payload, "rel2"
            )
        self.assertEqual(self.store.counts(), counts)
        row = self.store._conn.execute(
            "SELECT 1 FROM relations WHERE relation_id = 'rel_brand_new'"
        ).fetchone()
        self.assertIsNone(row)

    # -- 场景 G：正常路径不受影响 ---------------------------------------
    def test_clean_chain_still_loads_and_appends(self):
        self._seed_four()
        self.store.mark_superseded("relations", "rel1", "rel2")
        self.store.mark_superseded("relations", "rel2", "rel3")
        graph = self.store.load_graph()
        self.assertEqual(graph.relations["rel1"].superseded_by, "rel2")
        self.assertEqual(graph.relations["rel2"].superseded_by, "rel3")
        payload = dict(graph.relations["rel3"].to_dict())
        payload["relation_id"] = "rel_tail"
        payload.pop("superseded_by", None)
        self.store.append_and_supersede("relations", "rel_tail", payload, "rel3")
        self.assertEqual(self._sb("rel3"), "rel_tail")
        self.store.verify_version_chain()

    def test_repeat_mark_into_clean_chain_is_idempotent(self):
        self._seed_four()
        self.store.mark_superseded("relations", "rel1", "rel2")
        self.store.mark_superseded("relations", "rel1", "rel2")
        self.assertEqual(self._sb("rel1"), "rel2")


class TestOverwriteGuard(StoreTestCase):
    """NEW-2：``INSERT OR REPLACE`` 不得绕过 F-3 追加式不可变。

    全部用例在 ``PRAGMA recursive_triggers = OFF``（SQLite 默认值）下执行，
    并直接发 SQL，不经过任何 Python API。
    """

    PK = {
        "records": "record_id",
        "origins": "origin_id",
        "underlying_evidences": "ue_id",
        "claims": "claim_id",
        "elements": "element_id",
        "claim_evidence_links": "link_id",
        "relations": "relation_id",
        "independence_proofs": "proof_id",
        "conflicts": "conflict_id",
        "topic_inputs": "topic_id",
    }

    EDGES = (
        ("record_origin", "record_id", "origin_id"),
        ("record_evidence", "record_id", "ue_id"),
        ("origin_evidence", "origin_id", "ue_id"),
    )

    def setUp(self):
        super().setUp()
        payload = fixtures.payload_copy()
        payload["conflicts"] = [
            {"conflict_id": "cf1", "claim_id": "c1", "element_ids": ["e1"]}
        ]
        self.store.append_graph(load_manual_bundle(payload).graph)
        self.store.append_topic(self.bundle.topic)
        # 攻击前提：SQLite 默认 recursive_triggers=OFF
        self.store._conn.execute("PRAGMA recursive_triggers = OFF")

    def _row(self, table, pk):
        return self.store._conn.execute(
            f"SELECT {pk} AS id, payload, created_at FROM {table} LIMIT 1"
        ).fetchone()

    def _replace(self, sql, params=()):
        """执行一条 REPLACE，断言被 SQLite 拒绝。"""
        with self.assertRaises(sqlite3.Error):
            with self.store._conn:
                self.store._conn.execute(sql, params)

    def _dumps(self, value):
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )

    # -- 前提 ------------------------------------------------------------
    def test_recursive_triggers_is_off(self):
        """确认攻击前提成立：REPLACE 不会激活 DELETE 触发器。"""
        value = self.store._conn.execute("PRAGMA recursive_triggers").fetchone()[0]
        self.assertEqual(value, 0)

    def test_every_append_only_table_has_guard(self):
        names = {
            row[0]
            for row in self.store._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            )
        }
        expected = list(self.PK) + [t for t, _, _ in self.EDGES] + ["review_records"]
        for table in expected:
            self.assertIn(f"{table}_no_overwrite", names, f"{table} 缺覆盖守卫")

    # -- 攻击 1 / 2 / 3：实体表 -----------------------------------------
    def test_replace_payload_blocked_for_every_entity(self):
        for table, pk in self.PK.items():
            with self.subTest(table=table):
                row = self._row(table, pk)
                self.assertIsNotNone(row, f"{table} 应有数据")
                before = (row["payload"], row["created_at"])
                tampered = json.loads(row["payload"])
                tampered["__tampered__"] = True
                self._replace(
                    f"INSERT OR REPLACE INTO {table}"
                    f" ({pk}, payload, created_at, superseded_by)"
                    " VALUES (?, ?, ?, NULL)",
                    (row["id"], self._dumps(tampered), row["created_at"]),
                )
                after = self._row(table, pk)
                self.assertEqual(
                    (after["payload"], after["created_at"]), before, table
                )

    def test_replace_created_at_blocked(self):
        row = self._row("records", "record_id")
        self._replace(
            "INSERT OR REPLACE INTO records"
            " (record_id, payload, created_at, superseded_by) VALUES (?, ?, ?, NULL)",
            (row["id"], row["payload"], "1999-01-01T00:00:00+08:00"),
        )
        self.assertEqual(self._row("records", "record_id")["created_at"], row["created_at"])

    def test_replace_business_field_blocked(self):
        """业务字段（title）被改写必须失败，且原值可回读。"""
        row = self._row("records", "record_id")
        original = json.loads(row["payload"])
        self.assertIn("title", original)
        tampered = dict(original)
        tampered["title"] = "TAMPERED BY REPLACE"
        self._replace(
            "INSERT OR REPLACE INTO records"
            " (record_id, payload, created_at, superseded_by) VALUES (?, ?, ?, NULL)",
            (row["id"], self._dumps(tampered), row["created_at"]),
        )
        reloaded = self.store.load_graph()
        self.assertEqual(reloaded.records[row["id"]].title, original["title"])

    # -- 攻击 4：复合主键 -----------------------------------------------
    def test_composite_primary_key_replace_blocked(self):
        for table, left, right in self.EDGES:
            with self.subTest(table=table):
                row = self.store._conn.execute(
                    f"SELECT {left}, {right} FROM {table} LIMIT 1"
                ).fetchone()
                self.assertIsNotNone(row, f"{table} 应有边")
                before = self.store.edge_counts()[table]
                self._replace(
                    f"INSERT OR REPLACE INTO {table} ({left}, {right}) VALUES (?, ?)",
                    (row[left], row[right]),
                )
                self.assertEqual(self.store.edge_counts()[table], before, table)

    # -- 攻击 5 / 6：UNIQUE 二级索引与主键 ---------------------------------
    def test_unique_index_replace_blocked(self):
        rev = self.store._conn.execute(
            "SELECT seq, subject_type, subject_id, natural_key, payload, created_at"
            " FROM review_records LIMIT 1"
        ).fetchone()
        self.assertIsNotNone(rev, "review_records 应有数据")
        # 走 UNIQUE(subject_type, subject_id, natural_key) 冲突
        self._replace(
            "INSERT OR REPLACE INTO review_records"
            " (subject_type, subject_id, natural_key, payload, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                rev["subject_type"],
                rev["subject_id"],
                rev["natural_key"],
                '{"tampered":true}',
                rev["created_at"],
            ),
        )
        # 走主键 seq 冲突
        self._replace(
            "INSERT OR REPLACE INTO review_records"
            " (seq, subject_type, subject_id, natural_key, payload, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                rev["seq"],
                rev["subject_type"],
                rev["subject_id"],
                rev["natural_key"] + "|other",
                '{"tampered":true}',
                rev["created_at"],
            ),
        )
        after = self.store._conn.execute(
            "SELECT payload, natural_key FROM review_records WHERE seq = ?",
            (rev["seq"],),
        ).fetchone()
        self.assertEqual(after["payload"], rev["payload"])
        self.assertEqual(after["natural_key"], rev["natural_key"])

    def test_all_attacks_leave_database_readable(self):
        """全部攻击失败后，回读仍然完整（没有部分替换、没有丢行）。"""
        before_counts = self.store.counts()
        before_edges = self.store.edge_counts()
        row = self._row("records", "record_id")
        for _ in range(2):
            self._replace(
                "INSERT OR REPLACE INTO records"
                " (record_id, payload, created_at, superseded_by) VALUES (?, ?, ?, NULL)",
                (row["id"], '{"tampered":true}', row["created_at"]),
            )
        self.assertEqual(self.store.counts(), before_counts)
        self.assertEqual(self.store.edge_counts(), before_edges)
        graph = self.store.load_graph()
        self.assertEqual(len(graph.records), before_counts["records"])
        self.assertNotEqual(graph.records[row["id"]].to_dict().get("__tampered__"), True)

    # -- 正常路径不受影响 ------------------------------------------------
    def test_new_id_insert_still_allowed(self):
        self.assertTrue(
            self.store._insert_entity(
                "records", "r_new", {"record_id": "r_new", "title": "新增"}
            )
        )
        self.assertIsNotNone(self._row("records", "record_id"))

    def test_append_graph_stays_idempotent(self):
        inserted = self.store.append_graph(self.store.load_graph())
        self.assertEqual(sum(inserted.values()), 0, inserted)

    def test_append_and_supersede_still_works(self):
        payload = dict(
            self.store.load_graph(verify_edges=False).relations["rel1"].to_dict()
        )
        payload["relation_id"] = "rel_new"
        payload.pop("superseded_by", None)
        self.store.append_and_supersede("relations", "rel_new", payload, "rel1")
        row = self.store._conn.execute(
            "SELECT superseded_by FROM relations WHERE relation_id = 'rel1'"
        ).fetchone()
        self.assertEqual(row["superseded_by"], "rel_new")

    def test_legal_superseded_update_still_works(self):
        payload = fixtures.payload_copy()
        rel2 = dict(payload["relations"][0])
        rel2["relation_id"] = "rel2"
        rel2["element_ids"] = ["e2"]
        payload["relations"].append(rel2)
        self.store.append_graph(load_manual_bundle(payload).graph)
        self.store.mark_superseded("relations", "rel1", "rel2")
        row = self.store._conn.execute(
            "SELECT superseded_by FROM relations WHERE relation_id = 'rel1'"
        ).fetchone()
        self.assertEqual(row["superseded_by"], "rel2")

    def test_conflict_extra_row_still_insertable(self):
        """conflicts 的 history / status 随整行追加，不影响新行写入。"""
        payload = fixtures.payload_copy()
        payload["conflicts"] = [
            {"conflict_id": "cf9", "claim_id": "c1", "element_ids": ["e2"]}
        ]
        self.store.append_graph(load_manual_bundle(payload).graph)
        self.assertEqual(
            self.store._conn.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0], 2
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
