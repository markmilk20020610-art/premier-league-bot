"""FIO-PHASE-14 LINE D：候选审批事务完整性。

覆盖任务书点名的七种失败注入：
  正式Entity创建成功、别名迁移失败 / 状态更新成功、审计写入失败 /
  MERGED目标不存在 / 无actor / 同一候选重复审批 / 并发审批 / 审批中途异常退出

以及四条验收红线：
  失败后不留半完成状态 · 审计与业务状态一致 · 每次审批可追溯 ·
  被拒候选不得进入正式 Relationship / 不得绕过审批成为正式实体
"""

import hashlib
import os
import shutil
import sqlite3
import tempfile
import unittest

import entities as ent
import intel_store as S


class ApprovalTxTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="fio_p14_tx_")
        self.path = os.path.join(self.dir, "t.db")
        self.store = S.open_store(self.path)
        self.reg = ent.EntityRegistry(self.store)
        self.reg.seed()
        self.ledger = ent.CandidateLedger(self.store)
        # 第二个连接在 setUp 就打开：模拟"另一个进程"，也避免在已有读快照
        # 的情况下再开库（WAL 下会撞 database is locked）。
        self.store2 = S.open_store(self.path)

    def tearDown(self):
        self.store2.close()
        self.store.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---------- 辅助 ----------
    def _candidate(self, surface="zz test player", **kw):
        rec = self.ledger.propose(surface, "PERSON", method="TEST",
                                  confidence=0.9, **kw)
        # 初始态由 confidence 决定（0.9 → READY_FOR_REVIEW）。测试断言必须
        # 用**实际初始态**，不能假定它一定是 CANDIDATE——否则测的是假设。
        self._initial = rec["status"]
        return rec

    def _entity_count(self):
        return self.store._conn.execute(
            "SELECT COUNT(*) FROM entities WHERE entity_type NOT LIKE 'CANDIDATE_%'"
        ).fetchone()[0]

    def _audit(self, cid):
        row = self.store.get_entity(cid)
        import json
        attrs = json.loads(row["attributes"] or "{}")
        return attrs.get("audit") or []

    # ---------- 1. 正常路径 ----------
    def test_approve_creates_entity_and_audit(self):
        c = self._candidate("zz approve me")
        before = self._entity_count()
        eid = self.ledger.approve(c["candidate_id"], actor="tester",
                                  note="verified by test")
        self.assertTrue(eid)
        self.assertEqual(self._entity_count(), before + 1)
        rec = self.ledger.get(c["candidate_id"])
        self.assertEqual(rec["status"], "APPROVED")
        audit = self._audit(c["candidate_id"])
        self.assertEqual(len(audit), 1)
        for key in ("candidate_id", "actor", "action", "action_at", "reason",
                    "target_entity_id", "previous_status", "new_status",
                    "audit_record_id"):
            self.assertIn(key, audit[0], f"审计缺字段 {key}")
        # audit_record_id 可离线复算
        a = audit[0]
        want = "aud_" + hashlib.sha256(
            f"{a['candidate_id']}|{a['previous_status']}|{a['new_status']}|"
            f"{a['action_at']}|{a['actor']}".encode()).hexdigest()[:12]
        self.assertEqual(a["audit_record_id"], want)

    # ---------- 2. 建实体成功、状态迁移失败 → 整体回滚 ----------
    def test_rollback_when_transition_fails(self):
        c = self._candidate("zz rollback one")
        before = self._entity_count()
        original = self.ledger._transition

        def boom(*a, **kw):
            raise S.StoreError("注入失败：状态迁移写库失败")

        self.ledger._transition = boom
        try:
            with self.assertRaises(S.StoreError):
                self.ledger.approve(c["candidate_id"], actor="tester")
        finally:
            self.ledger._transition = original

        self.assertEqual(self._entity_count(), before,
                         "失败后不应留下孤儿正式实体")
        rec = self.ledger.get(c["candidate_id"])
        self.assertEqual(rec["status"], self._initial, "候选状态不应被改动")
        self.assertEqual(self._audit(c["candidate_id"]), [],
                         "审计行不应写入")
        # 再批一次应当能成功（说明没有残留占位）
        eid = self.ledger.approve(c["candidate_id"], actor="tester")
        self.assertTrue(eid)

    # ---------- 3. 别名冲突导致建实体失败 → 候选不受影响 ----------
    def test_register_conflict_leaves_candidate_intact(self):
        c1 = self._candidate("zz shared alias")
        self.ledger.approve(c1["candidate_id"], actor="tester")
        c2 = self._candidate("zz other person")
        before = self._entity_count()
        # 让第二个候选登记的别名已被第一个实体占用 → 建实体阶段就失败。
        # 注意不能用同一个 canonical_name：那样实体 ID 相同，会走幂等分支，
        # 根本不会触发冲突（第一版就踩了这个坑，测试假通过）。
        with self.assertRaises(S.StoreConflict):
            self.ledger.approve(c2["candidate_id"], actor="tester",
                                canonical_name="ZZ Different Person",
                                aliases=["zz shared alias"])
        self.assertEqual(self._entity_count(), before)
        self.assertEqual(self.ledger.get(c2["candidate_id"])["status"], self._initial)

    # ---------- 4. 重复审批 / 并发审批 ----------
    def test_duplicate_approve_is_idempotent(self):
        c = self._candidate("zz dup approve")
        eid1 = self.ledger.approve(c["candidate_id"], actor="a1")
        eid2 = self.ledger.approve(c["candidate_id"], actor="a2")
        self.assertEqual(eid1, eid2, "重复审批必须返回同一个正式实体")
        self.assertEqual(len(self._audit(c["candidate_id"])), 1,
                         "重复审批不得产生第二条审计")

    def test_concurrent_approve_two_threads_one_entity(self):
        """两个线程同时批同一条候选：最终只能有一个正式实体、一条审计。

        这不是真正的分布式并发，但覆盖了"第二次审批时第一条已落库"的竞态窗口
        —— 真实场景里两个操作员同时点确认就是这个形态。
        """
        import threading
        c = self._candidate("zz concurrent")
        before = self._entity_count()
        results, errors = [], []
        # 用**独立连接**模拟两个进程同时审批：同一个 sqlite 连接上的并发
        # savepoint 会互相踩（SQLite 连接不是线程安全的），那不是真实形态。
        ledger2 = ent.CandidateLedger(self.store2)

        def work(name, ledger):
            try:
                results.append(ledger.approve(c["candidate_id"], actor=name))
            except Exception as e:                 # noqa: BLE001
                errors.append(repr(e))

        ts = [threading.Thread(target=work, args=("op0", self.ledger)),
              threading.Thread(target=work, args=("op1", ledger2))]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(self._entity_count(), before + 1)
        self.assertEqual(len(set(results)), 1, f"结果不一致：{results} {errors}")
        self.assertEqual(len(self._audit(c["candidate_id"])), 1)

    # ---------- 5. 无 actor ----------
    def test_no_actor_blocked(self):
        c = self._candidate("zz no actor")
        for fn in (lambda: self.ledger.approve(c["candidate_id"], actor=""),
                   lambda: self.ledger.reject(c["candidate_id"], actor="   "),
                   lambda: self.ledger.merge(c["candidate_id"], "ent_x", actor="")):
            with self.assertRaises(ValueError):
                fn()
        self.assertEqual(self.ledger.get(c["candidate_id"])["status"], self._initial)
        self.assertEqual(self._audit(c["candidate_id"]), [])

    # ---------- 6. 状态机边界 ----------
    def test_reject_then_approve_blocked(self):
        c = self._candidate("zz rejected")
        self.ledger.reject(c["candidate_id"], actor="tester", reason="junk")
        with self.assertRaises(ValueError):
            self.ledger.approve(c["candidate_id"], actor="tester")

    def test_approved_then_reject_blocked(self):
        c = self._candidate("zz approved")
        self.ledger.approve(c["candidate_id"], actor="tester")
        with self.assertRaises(ValueError):
            self.ledger.reject(c["candidate_id"], actor="tester")

    # ---------- 7. MERGED 目标不存在 ----------
    def test_merge_missing_target(self):
        c = self._candidate("zz orphan merge")
        with self.assertRaises(ValueError):
            self.ledger.merge(c["candidate_id"], "ent_does_not_exist",
                              actor="tester")
        self.assertEqual(self.ledger.get(c["candidate_id"])["status"], self._initial)
        self.assertIsNone(self.store.resolve_alias("zz orphan merge"))

    # ---------- 8. MERGED 成功 + 引用解析 ----------
    def test_merge_success_and_alias_resolution(self):
        target = self.reg.register("PERSON", "ZZ Target Person",
                                   verification_status="APPROVED")
        c = self._candidate("zz alias form")
        self.ledger.merge(c["candidate_id"], target, actor="tester",
                          note="同一人短写法")
        self.assertEqual(self.ledger.get(c["candidate_id"])["status"], "MERGED")
        self.assertEqual(self.store.resolve_alias("zz alias form"), target)
        self.assertEqual(len(self._audit(c["candidate_id"])), 1)

    # ---------- 2b. 状态与审计已写入、随后失败 → 已写的那部分也必须回滚 ----------
    def test_rollback_covers_already_written_status(self):
        """注入点在第 2 步之后：状态迁移（含审计行）已经写进库，随后抛错。

        与 test 2 的区别：test 2 是"还没写就失败"，这里是"写完了才失败"。
        后者才是真正考验 SAVEPOINT 的场景——如果内层用的是独立事务，状态和
        审计会留在库里，候选变成"已批准但没实体"的半完成态。
        """
        c = self._candidate("zz write then fail")
        before = self._entity_count()
        original = self.ledger._transition

        def write_then_boom(*a, **kw):
            original(*a, **kw)                 # 状态 + 审计已落库
            raise S.StoreError("注入失败：审计写入后异常退出")

        self.ledger._transition = write_then_boom
        try:
            with self.assertRaises(S.StoreError):
                self.ledger.approve(c["candidate_id"], actor="tester")
        finally:
            self.ledger._transition = original

        rec = self.ledger.get(c["candidate_id"])
        self.assertEqual(rec["status"], self._initial,
                         "已写入的状态必须被回滚")
        self.assertEqual(self._audit(c["candidate_id"]), [],
                         "已写入的审计行必须被回滚")
        self.assertEqual(self._entity_count(), before,
                         "正式实体不得残留")
        # 之后重批仍应成功
        self.assertTrue(self.ledger.approve(c["candidate_id"], actor="tester"))

    # ---------- 9. MERGED 中途失败 → 别名不得残留 ----------
    def test_merge_rollback_removes_alias(self):
        target = self.reg.register("PERSON", "ZZ Target Two",
                                   verification_status="APPROVED")
        c = self._candidate("zz merge rollback")
        original = self.ledger._transition

        def boom(*a, **kw):
            raise S.StoreError("注入失败：状态迁移失败")

        self.ledger._transition = boom
        try:
            with self.assertRaises(S.StoreError):
                self.ledger.merge(c["candidate_id"], target, actor="tester")
        finally:
            self.ledger._transition = original
        self.assertIsNone(self.store.resolve_alias("zz merge rollback"),
                          "合并失败后别名不得残留")
        self.assertEqual(self.ledger.get(c["candidate_id"])["status"], self._initial)

    # ---------- 10. 被拒候选不得进入关系 / 事件 ----------
    def test_rejected_candidate_cannot_be_linked(self):
        c = self._candidate("zz rejected link")
        self.ledger.reject(c["candidate_id"], actor="tester", reason="not a person")
        cid = c["candidate_id"]
        # 事件挂载
        self.store.upsert_event(event_id="evt_t", title="t")
        with self.assertRaises(S.StoreConflict):
            self.store.link_event_entity("evt_t", cid, role="SUBJECT")
        # 关系端点
        formal = self.reg.register("CLUB", "ZZ Club", verification_status="APPROVED")
        with self.assertRaises(S.StoreConflict):
            self.store.upsert_relationship(formal, "HEAD_COACH_OF", cid)

    # ---------- 11. 候选不得绕过审批成为正式实体 ----------
    def test_candidate_not_counted_as_formal(self):
        self._candidate("zz invisible")
        names = [e["canonical_name"] for e in self.store.entities()]
        self.assertNotIn("zz invisible", names, "默认实体清单不得含候选")

    # ---------- 12. 审计与业务状态一致 ----------
    def test_audit_matches_status(self):
        c = self._candidate("zz consistency")
        self.ledger.approve(c["candidate_id"], actor="tester")
        rec = self.ledger.get(c["candidate_id"])
        a = self._audit(c["candidate_id"])[-1]
        self.assertEqual(a["new_status"], rec["status"])
        self.assertEqual(a["target_entity_id"], rec["promoted_entity_id"])
        self.assertTrue(self.store.get_entity(a["target_entity_id"]))

    # ---------- 13. history 增长边界（DEF-06：登记为 P2，本批不改） ----------
    def test_history_growth_is_linear_and_capped(self):
        """重复发现每次都留痕（phase-12 契约要求），本批不去重，只锁增长形态。

        `tests/phase12/test_p0_candidate.py::test_06_duplicate_candidate_is_idempotent`
        要求"每次发现都应留痕"（3 次 propose → ≥3 行），这与"history 去重"
        直接冲突。冲突不由本批裁决，故 DEF-06 记 OUT_OF_SCOPE（P2 Backlog）：
        现状是**每次发现 +1 行**，`history[-20:]` 截断。风险也在这里——
        discovery 行会把真正的状态迁移行挤出去，这一条留在 Backlog 里跟踪。
        """
        import json

        first = self.ledger.propose("zz repeat discovery", "PERSON",
                                    method="TEST", confidence=0.9)
        initial = first["status"]
        for _ in range(5):
            self.ledger.propose("zz repeat discovery", "PERSON",
                                method="TEST", confidence=0.9)
        cand = [x for x in self.ledger.list_candidates(limit=100)
                if x["surface"].lower() == "zz repeat discovery"][0]
        row = self.store.get_entity(cand["candidate_id"])
        hist = json.loads(row["attributes"])["history"]

        # phase-12 契约：重复发现必须留痕，不能被折叠
        self.assertEqual(len(hist), 6, f"每次发现应恰好一行，实际 {len(hist)}")
        self.assertTrue(all(h.get("actor") == "discovery" for h in hist))
        self.assertTrue(all(h.get("status") == initial for h in hist))
        # 有上限：不会无限膨胀（代价见 docstring，登记为 DEF-06 Backlog）
        self.assertLessEqual(len(hist), 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
