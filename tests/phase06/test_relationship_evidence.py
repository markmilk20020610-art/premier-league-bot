"""FIO-PHASE-06 B 线｜关系证据完整性与实体关联（FIO-P6-B-RELATIONSHIP-EVIDENCE-01）。

四段：
  EvidenceRefTest      01–07  证据引用层：空 / 不存在 / 错 claim / 错 event / 两端实体
  DirectionUpdateTest  08–13  方向、重复写入、证据增加、状态更新语义
  RealDeriveTest       14–18  走**真实** derive_relationships 的端到端核对（P5-07 真身）
  ClassifyTest         19–24  分级规则（_relclass）的完备性与保守性

本线不改任何既有源码与 Schema；所有结论都在隔离临时库上得出。
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _support as P
import _relclass as RC
import entities as E
import intel_store as S


class RelFixture(P.TempCase):
    """一条事件 + 一条主张 + 可指定数量的证据 + 可解析的两端实体。"""

    TEXT = "Chelsea appoint Enzo Maresca as head coach"
    PRED = "APPOINTMENT"

    def seed_claim(self, *, text=None, predicate=None, evidence=1,
                   stance="SUPPORTS", event_id="evt_r", claim_key="ck_r",
                   groups=None):
        self.store.upsert_event(event_id=event_id, title="Chelsea appoint coach",
                                event_type="APPOINTMENT",
                                evidence_status="MULTIPLE_INDEPENDENT_SOURCES")
        cid = self.store.upsert_claim(
            claim_key=claim_key, claim_text=text or self.TEXT,
            claim_type="EVENT_FACT",
            predicate=predicate or self.PRED, event_id=event_id)
        groups = groups or ["bbc.co.uk", "skysports.com", "theguardian.com"]
        for i in range(evidence):
            self.store.add_evidence(
                cid, stance=stance, raw_id="raw_%d" % i,
                independence_group=groups[i % len(groups)],
                quote="quote %d" % i)
        return cid

    def rel_rows(self):
        return self.all("SELECT * FROM relationships")


class EvidenceRefTest(RelFixture):
    """01–07：证据引用层的真实约束力。"""

    def test_01_无证据引用被store拒绝(self):
        """upsert_relationship 的第一道闸：空列表写不进去。"""
        with self.assertRaises(S.StoreConflict):
            self.store.upsert_relationship("ent_a", "HEAD_COACH_OF", "ent_b",
                                           evidence_refs=[])
        self.assertEqual(self.count("relationships"), 0)

    def test_02_空evidence_ids的结构性引用被接受(self):
        """P5-07 的最小复现：refs 列表非空、里面一条真证据都没有。"""
        rid = self.store.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b",
            evidence_refs=[{"claim_id": "ck_r", "evidence_ids": [], "raw_ids": []}])
        row = self.one("SELECT * FROM relationships WHERE relationship_id=?", (rid,))
        refs = json.loads(row["evidence_refs"])
        self.assertEqual(len(refs), 1)                       # 结构非空
        self.assertEqual(refs[0]["evidence_ids"], [])        # 语义为空
        # 既有完整性检查查的是 evidence_refs IN ('','[]') —— 这条能通过
        self.assertNotIn(row["evidence_refs"], ("", "[]"))

    def test_03_不存在的evidence_id被接受(self):
        rid = self.store.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b",
            evidence_refs=[{"claim_id": "ck_r", "evidence_ids": ["evd_nonexistent"]}])
        self.assertTrue(rid)
        audit = self.rel_evidence_audit()
        self.assertEqual(len(audit), 1)
        self.assertFalse(audit[0]["ok"])
        self.assertIn("EVIDENCE_MISSING:1", audit[0]["problems"])

    def test_04_证据对应错误claim被抓出(self):
        cid_a = self.seed_claim(claim_key="ck_a")
        cid_b = self.seed_claim(claim_key="ck_b", event_id="evt_r2")
        ev_of_b = [r["evidence_id"] for r in self.store.evidence_for_claim(cid_b)]
        # 关系声称这条证据属于 cid_a，实际属于 cid_b
        self.store.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b",
            evidence_refs=[{"claim_id": cid_a, "evidence_ids": ev_of_b}])
        audit = self.rel_evidence_audit()[0]
        self.assertFalse(audit["ok"])
        self.assertTrue(any(p.startswith("EVIDENCE_WRONG_CLAIM") for p in audit["problems"]),
                        audit["problems"])

    def test_05_claim指向不存在事件被抓出(self):
        cid = self.seed_claim()
        ev = [r["evidence_id"] for r in self.store.evidence_for_claim(cid)]
        # 把 claim 的事件改成一个不存在的事件 ID（库里无外键，改得动）
        self.store._conn.execute("UPDATE claims SET event_id='evt_ghost' WHERE claim_id=?",
                                 (cid,))
        self.store._conn.commit()
        self.store.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b",
            evidence_refs=[{"claim_id": cid, "evidence_ids": ev}])
        audit = self.rel_evidence_audit()[0]
        self.assertIn("CLAIM_EVENT_MISSING:%s" % cid, audit["problems"])

    def test_06_主体实体不存在仍写入成功(self):
        cid = self.seed_claim()
        ev = [r["evidence_id"] for r in self.store.evidence_for_claim(cid)]
        self.store.upsert_relationship(
            "ent_ghost_subject", "HEAD_COACH_OF", "ent_b",
            evidence_refs=[{"claim_id": cid, "evidence_ids": ev}])
        self.assertEqual(self.count("relationships"), 1)     # 无外键，写得进去
        audit = self.rel_evidence_audit()[0]
        self.assertTrue(any(p.startswith("ENTITY_MISSING:") for p in audit["problems"]))
        self.assertEqual(self.dangling()["relationships.subject_id"], 1)

    def test_07_客体实体不存在仍写入成功(self):
        cid = self.seed_claim()
        ev = [r["evidence_id"] for r in self.store.evidence_for_claim(cid)]
        self.store.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_ghost_object",
            evidence_refs=[{"claim_id": cid, "evidence_ids": ev}])
        self.assertEqual(self.dangling()["relationships.object_id"], 1)
        audit = self.rel_evidence_audit()[0]
        self.assertFalse(audit["ok"])


class DirectionUpdateTest(RelFixture):
    """08–13：方向、幂等、覆盖语义。"""

    def _write(self, subj, obj, *, evidence, claim_id=None, status="REPORTED"):
        return self.store.upsert_relationship(
            subj, "HEAD_COACH_OF", obj,
            evidence_refs=[{"claim_id": claim_id or "ck_r",
                            "evidence_ids": list(evidence)}],
            verification_status=status, confidence=0.5)

    def test_08_方向颠倒产生两条独立边(self):
        """库内没有方向校验：A->B 与 B->A 是两个主键，各自成立。

        这条**不是**断言「应该允许」，而是留证：schema 层挡不住方向错误，
        只能靠 PREDICATE_TYPES 在写入前拦（见 test_18）。
        """
        self._write("ent_a", "ent_b", evidence=["evd_1"])
        self._write("ent_b", "ent_a", evidence=["evd_1"])
        self.assertEqual(self.count("relationships"), 2)
        rows = {r["subject_id"] + "->" + r["object_id"] for r in self.rel_rows()}
        self.assertEqual(rows, {"ent_a->ent_b", "ent_b->ent_a"})

    def test_09_同一关系重复写入不新增行(self):
        rid1 = self._write("ent_a", "ent_b", evidence=["evd_1"])
        rid2 = self._write("ent_a", "ent_b", evidence=["evd_1"])
        self.assertEqual(rid1, rid2)
        self.assertEqual(self.count("relationships"), 1)

    def test_10_重复写入保留历史证据(self):
        """P6-02 已修（PHASE-07 授权应用）。

        PHASE-06 时这里断言的是缺陷：`ON CONFLICT ... evidence_refs=excluded.evidence_refs`
        整体覆盖，第二次只带 1 条，第一次的 2 条就消失。
        P6-02 改为按 claim 合并后，证据只增不减 —— 这也意味着
        **「撤回某条证据」不能靠少传实现**，必须走 verification_status=DISPUTED。
        这是补丁的已知边界，记在这里，避免后来者误以为少传等于删除。
        """
        self._write("ent_a", "ent_b", evidence=["evd_1", "evd_2"])
        first = json.loads(self.one("SELECT evidence_refs FROM relationships")["evidence_refs"])
        self.assertEqual(sorted(first[0]["evidence_ids"]), ["evd_1", "evd_2"])
        self._write("ent_a", "ent_b", evidence=["evd_3"])
        second = json.loads(self.one("SELECT evidence_refs FROM relationships")["evidence_refs"])
        self.assertEqual(sorted(second[0]["evidence_ids"]), ["evd_1", "evd_2", "evd_3"],
                         "第二次写入不得抹掉第一次的证据")
        self.assertEqual(self.count("relationships"), 1, "仍然是同一行")
        # 顺序稳定：先出现者在前，重跑结果可复现
        self.assertEqual(second[0]["evidence_ids"], ["evd_1", "evd_2", "evd_3"])

    def test_11_证据增加时旧证据合并(self):
        """「关系证据增加」场景：并集，不是替换。"""
        self._write("ent_a", "ent_b", evidence=["evd_1"])
        self._write("ent_a", "ent_b", evidence=["evd_1", "evd_2"])
        refs = json.loads(self.one("SELECT evidence_refs FROM relationships")["evidence_refs"])
        self.assertEqual(refs[0]["evidence_ids"], ["evd_1", "evd_2"])
        # 再写一次「只有 evd_1」——合并生效，evd_2 不会被抹掉
        self._write("ent_a", "ent_b", evidence=["evd_1"])
        refs = json.loads(self.one("SELECT evidence_refs FROM relationships")["evidence_refs"])
        self.assertEqual(refs[0]["evidence_ids"], ["evd_1", "evd_2"],
                         "少传不等于删除；撤证据要走 DISPUTED")
        # 同一 Evidence 不因重复传入而重复出现
        self._write("ent_a", "ent_b", evidence=["evd_1", "evd_2", "evd_1"])
        refs = json.loads(self.one("SELECT evidence_refs FROM relationships")["evidence_refs"])
        self.assertEqual(refs[0]["evidence_ids"], ["evd_1", "evd_2"], "去重")

    def test_12_验证状态可被覆盖且无历史(self):
        self._write("ent_a", "ent_b", evidence=["evd_1"], status="UNVERIFIED")
        self.assertEqual(self.one("SELECT verification_status FROM relationships")
                         ["verification_status"], "UNVERIFIED")
        self._write("ent_a", "ent_b", evidence=["evd_1"], status="DISPUTED")
        self.assertEqual(self.one("SELECT verification_status FROM relationships")
                         ["verification_status"], "DISPUTED")
        # 库内没有 relationship_history / revisions 之类的表
        tables = {r["name"] for r in self.all(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertFalse([t for t in tables if "relationship" in t and "history" in t])

    def test_13_更新时created_at保留updated_at变化(self):
        self._write("ent_a", "ent_b", evidence=["evd_1"])
        first = self.one("SELECT created_at, updated_at FROM relationships")
        self._write("ent_a", "ent_b", evidence=["evd_1", "evd_2"], status="DISPUTED")
        second = self.one("SELECT created_at, updated_at FROM relationships")
        self.assertEqual(first["created_at"], second["created_at"])
        self.assertGreaterEqual(second["updated_at"], first["updated_at"])


class RealDeriveTest(RelFixture):
    """14–18：走真实 entities.derive_relationships 的端到端核对。"""

    def _derive(self, cid):
        claim = self.store.get_claim(cid)
        return E.derive_relationships(self.store, [claim])

    def test_14_真实推导写入的证据可解析(self):
        cid = self.seed_claim(evidence=2)
        rels, skipped = self._derive(cid)
        self.assertEqual(len(rels), 1)
        self.assertEqual(skipped, {})
        refs = rels[0]["evidence_refs"]
        self.assertEqual(len(refs), 1)
        self.assertEqual(len(refs[0]["evidence_ids"]), 2)
        audit = self.rel_evidence_audit()[0]
        self.assertEqual(audit["declared"], 2)
        self.assertEqual(audit["found"], 2)

    def test_15_无证据claim不再写出空证据边(self):
        """P5-07 的真身，已修（PHASE-09 B2）。

        PHASE-06 时的行为：claim 一条证据都没有，仍然写出一条
        `evidence_refs=[{claim_id, evidence_ids: []}]` 的边 —— 形式上有引用
        结构，语义上什么都没支撑，而且能骗过「非空即合规」的检查。
        当时的用例是**留证**，断言这条坏边存在。

        PHASE-09：`derive_relationships` 在写边之前先过证据准入，
        没有可用证据就不建边，并把原因记成 EVIDENCE_ABSENT。
        用例随之翻面：断言不再有边、原因可见、库里没有空心行。
        """
        cid = self.seed_claim(evidence=0)
        rels, skipped = self._derive(cid)
        self.assertEqual(len(rels), 0, "无证据不得再产出关系")
        self.assertIn("EVIDENCE_ABSENT", skipped, skipped)
        self.assertEqual(self.count("relationships"), 0)

    def test_16_无证据claim不写关系也不改状态(self):
        """PHASE-06 时这条是「代码其实知道没证据，却写了一条很像事实的边」。

        PHASE-09 之后连边都没有了：`relationships` 表保持空，
        也就没有「一条 UNVERIFIED 但长得像事实」的行可担心。
        """
        cid = self.seed_claim(evidence=0)
        rels, skipped = self._derive(cid)
        self.assertEqual(rels, [])
        self.assertIn("EVIDENCE_ABSENT", skipped, skipped)
        self.assertEqual(self.count("relationships"), 0)

    def test_17_真实推导不留悬挂实体(self):
        cid = self.seed_claim(evidence=2)
        self._derive(cid)
        self.assertEqual(self.dangling()["relationships.subject_id"], 0)
        self.assertEqual(self.dangling()["relationships.object_id"], 0)
        names = {r["canonical_name"] for r in self.all("SELECT canonical_name FROM entities")}
        self.assertIn("Chelsea", names)
        self.assertTrue(any("Maresca" in n for n in names), names)

    def test_18_两端实体类型符合谓词声明(self):
        cid = self.seed_claim(evidence=2)
        self._derive(cid)
        rel = self.one("SELECT * FROM relationships")
        subj = self.store.get_entity(rel["subject_id"])
        obj = self.store.get_entity(rel["object_id"])
        self.assertEqual((subj["entity_type"], obj["entity_type"]), ("PERSON", "CLUB"))


class ClassifyTest(RelFixture):
    """19–24：分级规则的完备性与保守性。"""

    def test_19_分级函数对任意输入都返回三层之一(self):
        import itertools
        for decl, found, groups, status, sup, con in itertools.product(
                (0, 1, 2), (0, 1, 2), (0, 1, 2),
                ("SUPPORTED", "CONFLICTING", "UNVERIFIED", "REFUTED"),
                (True, False), (True, False)):
            lv = RC.classify(evidence_declared=decl, evidence_found=found,
                             independent_groups=groups, claim_status=status,
                             has_support=sup, has_contradict=con)
            self.assertIn(lv, RC.LEVELS)

    def test_20_无证据永不升级为事实(self):
        import itertools
        for groups, status, sup in itertools.product(
                (0, 1, 2, 3), ("SUPPORTED", "CONFLICTING", "UNVERIFIED"),
                (True, False)):
            lv = RC.classify(evidence_declared=0, evidence_found=0,
                             independent_groups=groups, claim_status=status,
                             has_support=sup, has_contradict=False)
            self.assertNotEqual(lv, "VERIFIED_RELATIONSHIP",
                                "无证据组合被判成了事实：%s/%s/%s" % (groups, status, sup))

    def test_21_被否证的关系判为rejected(self):
        self.assertEqual(RC.classify(evidence_declared=0, evidence_found=0,
                                     independent_groups=0, claim_status="REFUTED",
                                     has_support=False, has_contradict=True),
                         "REJECTED_RELATIONSHIP")
        self.assertEqual(RC.classify(evidence_declared=1, evidence_found=1,
                                     independent_groups=3, claim_status="REFUTED",
                                     has_support=False, has_contradict=True),
                         "REJECTED_RELATIONSHIP")

    def test_22_单一来源即使支持也只算候选(self):
        self.assertEqual(RC.classify(evidence_declared=1, evidence_found=1,
                                     independent_groups=1, claim_status="SUPPORTED",
                                     has_support=True, has_contradict=False),
                         "CANDIDATE_RELATIONSHIP")

    def test_23_双独立组支持才判事实(self):
        self.assertEqual(RC.classify(evidence_declared=2, evidence_found=2,
                                     independent_groups=2, claim_status="SUPPORTED",
                                     has_support=True, has_contradict=False),
                         "VERIFIED_RELATIONSHIP")
        # 有反驳证据时，即使多组支持也退回候选
        self.assertEqual(RC.classify(evidence_declared=3, evidence_found=3,
                                     independent_groups=3, claim_status="CONFLICTING",
                                     has_support=True, has_contradict=True),
                         "CANDIDATE_RELATIONSHIP")

    def test_24_映射只产出库内既有取值(self):
        for lv in RC.LEVELS:
            for st in ("SUPPORTED", "CONFLICTING", "UNVERIFIED", "REFUTED"):
                self.assertIn(RC.to_verification_status(lv, st), RC.EXISTING_STATUS)
        self.assertTrue(RC.is_fact("VERIFIED_RELATIONSHIP"))
        self.assertFalse(RC.is_fact("CANDIDATE_RELATIONSHIP"))
        self.assertFalse(RC.is_fact("REJECTED_RELATIONSHIP"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
