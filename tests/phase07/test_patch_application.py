"""FIO-PHASE-07 C 线｜P6-01 / P6-02 实际应用验收（FIO-P7-C-PATCH-APPLICATION-01）。

与 PHASE-06 的区别：PHASE-06 断言的是「补丁能编译、在副本上语义正确」，
本文件断言的是**开发仓里的真实源码**在打上补丁之后的行为。

因此每个用例先 require() 自证补丁在位。若有人回滚了源码，这些用例会
在 setUp 阶段就红，而不是悄悄退化成「验证旧行为」。

分段：
  P601SignalTest     01–11  Signal 部分失败：逐条成败、统计口径、幂等
  P602RelationshipTest 12–20 关系证据：合并、去重、跨 claim、回滚
  JointRegressionTest 21–26  两个补丁的联合影响：事件/实体/悬挂/审核
"""

import json
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _support as P
import intel_store as S
import signals as SIG


# ======================================================================
# P6-01：Signal 部分失败
# ======================================================================
class P601SignalTest(P.PatchAppliedCase):

    def setUp(self):
        super().setUp()
        self.require("P6-01")

    def test_01_补丁在位且行数符合审查记录(self):
        # PHASE-09 更新：PHASE-07 记录的是 473+8=481。P9（NEW_CLAIM 补证据引用、
        # NEW_EVENT 标注证据状态）又追加 19 行 → 500。行数只是「文件确实被改过」
        # 的旁证，真正的判据是下面那两条 marker / 反查断言，它们没有放宽。
        self.assertEqual(self.state["sig_lines"], 500, "signals.py 应为 481+19 行")
        self.assertEqual(self.state["markers"]["P6-01"],
                         dict.fromkeys(self.state["markers"]["P6-01"], True))
        # 反向：原文那 8 行裸调用不能再存在
        src = P.read_src("signals.py")
        bare = ("        self.stats[\"attempted\"] += 1\n"
                "        sid, created = self.store.emit_signal(")
        self.assertNotIn(bare, src, "仍然是没有 try 的裸调用，补丁未生效")

    def test_02_第一个信号成功写入且出现在返回值(self):
        cid = P.seed_claim_with_conflict(self.store)
        eng = SIG.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)) as st:
            out = eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(st["raised"], [2])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["signal_type"], "NEW_EVIDENCE")
        self.assertTrue(out[0]["created"])
        row = self.one("SELECT * FROM signals")
        self.assertEqual(row["signal_id"], out[0]["signal_id"])
        self.assertEqual(row["signal_type"], "NEW_EVIDENCE")

    def test_03_第二个信号失败不写库且不冒充成功(self):
        cid = P.seed_claim_with_conflict(self.store)
        eng = SIG.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        types = P.signal_types(self.store)
        self.assertEqual(types, ["NEW_EVIDENCE"], "失败的那条不该入库")
        self.assertNotIn("EVIDENCE_CONTRADICTS", types)
        self.assertEqual(eng.stats["failed"], 1)
        self.assertEqual(eng.stats["created"], 1)

    def test_04_第三个信号继续执行(self):
        """引擎单批次最多产 2 条；「第三条继续」只能在 _new 层验证。

        这不是取巧：`_new` 才是被补丁改动的边界，
        在它上面验证「失败一条不阻断后续」才是对补丁本身的检验；
        在 handler 层造三条信号反而要改业务代码。
        """
        eng = SIG.SignalEngine(self.store)
        cid = P.seed_claim_with_conflict(self.store)
        calls = {"n": 0}
        orig = self.store.emit_signal

        def flaky(*a, **k):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("injected #2")
            return orig(*a, **k)

        self.store.emit_signal = flaky
        refs = [{"claim_id": "c", "evidence_ids": ["e"], "raw_ids": []}]
        r1 = eng._new("NEW_EVIDENCE", cid, {"i": 1}, "t1", evidence_refs=refs)
        r2 = eng._new("NEW_EVIDENCE", cid, {"i": 2}, "t2", evidence_refs=refs)
        r3 = eng._new("NEW_EVIDENCE", cid, {"i": 3}, "t3", evidence_refs=refs)
        r4 = eng._new("NEW_EVIDENCE", cid, {"i": 4}, "t4", evidence_refs=refs)
        self.assertIsNotNone(r1)
        self.assertIsNone(r2, "失败必须返回 None，而不是抛出")
        self.assertIsNotNone(r3, "第三条必须继续执行")
        self.assertIsNotNone(r4)
        self.assertEqual(self.count("signals"), 3)
        self.assertEqual(eng.stats["attempted"], 4)
        self.assertEqual(eng.stats["created"], 3)
        self.assertEqual(eng.stats["failed"], 1)

    def test_05_统计三口径自洽(self):
        cid = P.seed_claim_with_conflict(self.store)
        eng = SIG.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        s = eng.stats
        self.assertEqual(s["attempted"], s["created"] + s["deduplicated"] + s["failed"],
                         "attempted = created + deduped + failed")
        self.assertEqual(s["attempted"], 2, "本批次确实尝试了两条")
        self.assertEqual(self.count("signals"), s["created"])

    def test_06_库行数与返回结果一致(self):
        cid = P.seed_claim_with_conflict(self.store)
        eng = SIG.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            out = eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(len(out), self.count("signals"))
        db_ids = {r["signal_id"] for r in
                  self.all("SELECT signal_id FROM signals")}
        self.assertEqual({x["signal_id"] for x in out}, db_ids)

    def test_07_handled记录与返回值一致(self):
        cid = P.seed_claim_with_conflict(self.store)
        eng = SIG.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            out = eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        rec = eng.handled[-1]
        self.assertEqual(len(rec["signals"]), len(out))
        self.assertEqual([x["signal_id"] for x in rec["signals"]],
                         [x["signal_id"] for x in out])
        self.assertEqual(eng.summary()["signals_produced"], len(out))

    def test_08_失败项有据可查(self):
        cid = P.seed_claim_with_conflict(self.store)
        eng = SIG.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,),
                            exc=RuntimeError("injected #2")):
            eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(len(eng.errors), 1)
        e = eng.errors[0]
        self.assertEqual(e["stage"], "EMIT")
        self.assertEqual(e["signal_type"], "EVIDENCE_CONTRADICTS")
        self.assertEqual(e["subject"], cid)
        self.assertIn("injected #2", e["error"])
        self.assertIn("RuntimeError", e["error"])

    def test_09_异常类型不限一律吸收(self):
        """补丁捕的是 Exception，不是某个特定异常 —— 否则又是一次「只挡住已知故障」。

        fail_on=(1,) 时第 2 条（EVIDENCE_CONTRADICTS）反而成功：
        这正是「逐条成败」的意思 —— 谁失败只损失谁，不影响兄弟。
        """
        cid = P.seed_claim_with_conflict(self.store)
        for exc in (KeyError("k"), ValueError("v"), sqlite3.OperationalError("db locked")):
            eng = SIG.SignalEngine(self.store)
            with P.break_method(self.store, "emit_signal", fail_on=(1,), exc=exc):
                out = eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
            self.assertEqual([x["signal_type"] for x in out], ["EVIDENCE_CONTRADICTS"],
                             "%s 应只打掉第 1 条" % type(exc).__name__)
            self.assertEqual(eng.stats["failed"], 1, "%s" % type(exc).__name__)
            self.assertEqual(eng.errors[0]["stage"], "EMIT")
            # 清场，避免下一轮幂等键相同导致 created=0
            self.store._conn.execute("DELETE FROM signals")
            self.store._conn.commit()

    def test_10_重试不重复创建已成功信号(self):
        cid = P.seed_claim_with_conflict(self.store)
        eng = SIG.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(self.count("signals"), 1)
        eng2 = SIG.SignalEngine(self.store)
        out = eng2.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(len(out), 2)
        self.assertFalse(out[0]["created"], "已成功的信号重跑必须命中幂等键")
        self.assertTrue(out[1]["created"], "上次失败的那条这次应当补上")
        self.assertEqual(self.count("signals"), 2)
        self.assertEqual(eng2.stats["deduplicated"], 1)

    def test_11_重试多轮后库内不多不少(self):
        cid = P.seed_claim_with_conflict(self.store)
        for _ in range(3):
            eng = SIG.SignalEngine(self.store)
            with P.break_method(self.store, "emit_signal", fail_on=(2,)):
                eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(self.count("signals"), 1)
        self.assertEqual(P.signal_types(self.store), ["NEW_EVIDENCE"])
        ids = [r["signal_id"] for r in self.all("SELECT signal_id FROM signals")]
        self.assertEqual(len(ids), len(set(ids)), "信号 ID 不得重复")


# ======================================================================
# P6-02：Relationship 证据合并
# ======================================================================
class P602RelationshipTest(P.PatchAppliedCase):

    def setUp(self):
        super().setUp()
        self.require("P6-02")

    def _write(self, subj, obj, evidence, status="UNVERIFIED",
               predicate="HEAD_COACH_OF"):
        return self.store.upsert_relationship(
            subj, predicate, obj, confidence=0.7,
            verification_status=status,
            evidence_refs=[{"claim_id": "c1", "evidence_ids": evidence,
                            "raw_ids": []}]) if evidence is not None else \
            self.store.upsert_relationship(
                subj, predicate, obj, confidence=0.7,
                verification_status=status, evidence_refs=[])

    def _refs(self):
        return P.rel_refs(self.store)

    def test_12_补丁在位且行数符合审查记录(self):
        # PHASE-09 更新：PHASE-07 记录 1366+28=1394。P9 加了 `_dedupe_rel_refs`
        # 与 `close_relationships`（+62 行）→ 1456。下面两条内容断言未改。
        # PHASE-12 更新：P0 候选隔离在 store 侧加了类型前缀常量、`is_candidate_type`
        # 与三处候选闸门（link_event_entity / upsert_relationship / entities()）
        # → 1456+55=1511。本条断言的意图是「PHASE-06 的合并逻辑仍在位」，
        # 由下面两条**内容**断言保证；行数只是同一份审查记录的版本标记。
        # PHASE-13 更新：P13-02 给 `upsert_event(entity_links=...)` 补了候选闸门
        # （11 行，含注释）→ 1511+11=1522。再强调一次：本条断言的意图是
        # 「PHASE-06 的合并逻辑仍在位」，由下面两条**内容**断言保证；
        # 行数只是同一份审查记录的版本标记，不是一个独立的质量指标。
        # PHASE-13 再次更新：P13-07 让 `_merge_rel_refs` 保留 ref 上的
        # `time_basis`（+18 行）→ 1522+18=1540。
        # 这条断言已经连续三个批次因为「行数变了」而失败，而它想守的东西
        # （PHASE-06 的合并逻辑）从来没坏过 —— 记入下一批待改（P13-BL-01）：
        # 应改为对合并函数的**结构断言**，而不是整个文件的行数。
        #
        # ---- PHASE-13 P13-BL-01：已改为结构断言 ----
        # 原断言 `assertEqual(self.state["store_lines"], 1540)` 删除，
        # 原始断言原文与原始失败结果分别留档在
        #   deliverables/FIO-PHASE-13-EXECUTION-01/src_before/tests_phase07/
        #       P13_BL01_original_assert.txt
        #   deliverables/FIO-PHASE-13-EXECUTION-01/logs/phase07_66_before.log
        # 改动理由：行数不是质量指标。它把「有人加了几行注释」和
        # 「合并逻辑被删了」判成同一件事，前者天天发生、后者一次都不该发生。
        # 现在断言的是合并逻辑本身的三条结构事实：
        #   1. 合并函数存在且唯一（重复定义会让先定义的静默失效）；
        #   2. ref 不是「重建为三键」，而是带说明性字段一起搬运
        #      （P13-07 的 time_basis 就靠这条活着）；
        #   3. 落库走合并结果 `_json(merged)`，不再直接写原始 evidence_refs。
        # 行数仍被记录（`self.state["store_lines"]`），只作为审查记录的版本
        # 标记出现在报告里，不再决定本条用例的红绿。
        src = P.read_src("intel_store.py")
        self.assertEqual(src.count("def _merge_rel_refs("), 1,
                         "合并函数必须存在且只有一处定义")
        body = src.split("def _merge_rel_refs(", 1)[1].split("\ndef ", 1)[0]
        self.assertIn('("claim_id", "evidence_ids", "raw_ids")', body,
                      "ref 必须按「三键之外原样搬运」处理，而不是重建为三键")
        self.assertIn("for key, val in ref.items()", body,
                      "说明性字段（time_basis 等）的搬运循环不能丢")
        self.assertIn("_json(merged)", src)
        self.assertEqual(src.count("_json(evidence_refs)"), 0,
                         "仍有地方直接写原始 evidence_refs，覆盖风险未消除")

    def test_13_同一关系多次写入只有一行(self):
        rid1 = self._write("ent_a", "ent_b", ["evd_1"])
        rid2 = self._write("ent_a", "ent_b", ["evd_1"])
        self.assertEqual(rid1, rid2)
        self.assertEqual(self.count("relationships"), 1)

    def test_14_证据按claim合并而非覆盖(self):
        self._write("ent_a", "ent_b", ["evd_1", "evd_2"])
        self._write("ent_a", "ent_b", ["evd_3"])
        self.assertEqual(self._refs()[0]["evidence_ids"], ["evd_1", "evd_2", "evd_3"])

    def test_15_历史证据不丢失(self):
        for batch in (["evd_1"], ["evd_2"], ["evd_3"], ["evd_4"]):
            self._write("ent_a", "ent_b", batch)
        got = self._refs()[0]["evidence_ids"]
        self.assertEqual(got, ["evd_1", "evd_2", "evd_3", "evd_4"],
                         "四次写入的证据必须全部留存")
        self.assertEqual(self.count("relationships"), 1)

    def test_16_跨批次同一证据不重复(self):
        """第二次起走合并路径 → 去重生效。"""
        self._write("ent_a", "ent_b", ["evd_1", "evd_2"])
        self._write("ent_a", "ent_b", ["evd_1"])
        self.assertEqual(self._refs()[0]["evidence_ids"], ["evd_1", "evd_2"])

    def test_16b_同批次重复证据已去重(self):
        """缺陷已修（P7-NEW-01 → PHASE-09）。

        PHASE-07 时首写分支是 `merged = list(evidence_refs or [])`，只有
        「已有行」才走 `_merge_rel_refs`，于是 upsert 一次传
        ["evd_1","evd_1"] 会原样存两条 —— 不影响正确性，但让「几条证据
        支持这条关系」的计数虚高，而那正是 P5-07 之后最该守住的指标。

        PHASE-09：先 `_dedupe_rel_refs` 再做跨批次并集，两步都在。
        """
        self._write("ent_a", "ent_b", ["evd_1", "evd_1"])
        self.assertEqual(self._refs()[0]["evidence_ids"], ["evd_1"],
                         "同批次重复必须在首写就去掉")
        self._write("ent_a", "ent_b", ["evd_1"])
        self.assertEqual(self._refs()[0]["evidence_ids"], ["evd_1"],
                         "重复写不得把计数抬高")
        # 反向守卫：不同证据不能被「去重」误删
        self._write("ent_a", "ent_b", ["evd_1", "evd_2"])
        self.assertEqual(self._refs()[0]["evidence_ids"], ["evd_1", "evd_2"],
                         "去重只许去重复值，不许吃掉不同证据")

    def test_17_不同claim不错误合并(self):
        self.store.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b", confidence=0.7,
            verification_status="UNVERIFIED",
            evidence_refs=[{"claim_id": "c1", "evidence_ids": ["e1"], "raw_ids": ["r1"]}])
        self.store.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b", confidence=0.7,
            verification_status="UNVERIFIED",
            evidence_refs=[{"claim_id": "c2", "evidence_ids": ["e2"], "raw_ids": ["r2"]}])
        refs = self._refs()
        self.assertEqual([r["claim_id"] for r in refs], ["c1", "c2"],
                         "两个 claim 必须各占一组，不能互相吞并")
        self.assertEqual(refs[0]["evidence_ids"], ["e1"])
        self.assertEqual(refs[1]["evidence_ids"], ["e2"])

    def test_18_同claim不同批次取并集(self):
        self.store.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b", confidence=0.7,
            verification_status="UNVERIFIED",
            evidence_refs=[{"claim_id": "c1", "evidence_ids": ["e1"], "raw_ids": ["r1"]}])
        self.store.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b", confidence=0.7,
            verification_status="UNVERIFIED",
            evidence_refs=[{"claim_id": "c1", "evidence_ids": ["e2"], "raw_ids": ["r2"]}])
        refs = self._refs()
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["evidence_ids"], ["e1", "e2"])
        self.assertEqual(refs[0]["raw_ids"], ["r1", "r2"])

    def test_19_写入失败时旧证据原样保留(self):
        """更新失败 → tx 回滚 → 库里仍是上一版证据，不是半新半旧。

        注入点用 SQLite 触发器而不是 monkeypatch：`sqlite3.Connection.execute`
        是只读属性（C 实现，不能赋值），而触发器是在**真正的写路径上**报错，
        更接近「磁盘满 / 锁表 / 约束冲突」这类真实故障。
        """
        self._write("ent_a", "ent_b", ["evd_1", "evd_2"])
        before = self._refs()
        self.store._conn.execute(
            "CREATE TRIGGER p7_block BEFORE UPDATE ON relationships "
            "BEGIN SELECT RAISE(ABORT, 'injected write failure'); END")
        self.store._conn.commit()
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                self._write("ent_a", "ent_b", ["evd_3"])
        finally:
            self.store._conn.execute("DROP TRIGGER p7_block")
            self.store._conn.commit()
        self.assertEqual(self._refs(), before, "失败后旧证据必须一字不差")
        self.assertEqual(self.count("relationships"), 1)

    def test_20_合并顺序稳定可复现(self):
        """同输入不同批次顺序，结果必须一样 —— 否则重跑会静默改数据。"""
        a = self.store
        self._write("ent_a", "ent_b", ["evd_1"])
        self._write("ent_a", "ent_b", ["evd_2"])
        self._write("ent_a", "ent_b", ["evd_3"])
        first = json.dumps(self._refs(), sort_keys=True)

        # 换一个库，用另一种批次顺序得到同样集合
        tmp = self._sqlite_copy()
        st2 = S.open_store(tmp)
        try:
            st2.upsert_relationship(
                "ent_a", "HEAD_COACH_OF", "ent_b", confidence=0.7,
                verification_status="UNVERIFIED",
                evidence_refs=[{"claim_id": "c1",
                                "evidence_ids": ["evd_1", "evd_2", "evd_3"],
                                "raw_ids": []}])
            second = json.dumps(P.rel_refs(st2), sort_keys=True)
        finally:
            st2.close()
        self.assertEqual(first, second, "先发者在前，与写入顺序无关")

    def _sqlite_copy(self):
        path = os.path.join(self.tmp, "copy.db")
        dst = sqlite3.connect(path)
        self.store._conn.backup(dst)
        dst.close()
        # 清掉关系行，只留 schema
        st = S.open_store(path)
        st._conn.execute("DELETE FROM relationships")
        st._conn.commit()
        st.close()
        return path


# ======================================================================
# 联合回归
# ======================================================================
class JointRegressionTest(P.PatchAppliedCase):

    def test_21_两个补丁同时在位(self):
        self.assertTrue(self.state["P6-01"])
        self.assertTrue(self.state["P6-02"])

    def test_22_事件写入不受影响(self):
        rid = self.store.upsert_event(event_id="ev_j", title="Joint event",
                                      evidence_status="REPORTED",
                                      evidence_refs=[{"url": "u1"}])
        self.assertEqual(rid, "ev_j")
        row = self.one("SELECT * FROM events WHERE event_id='ev_j'")
        self.assertEqual(row["title"], "Joint event")
        self.assertEqual(json.loads(row["evidence_refs"]), [{"url": "u1"}])

    def test_23_实体关联与关系写入不受影响(self):
        self.store.upsert_event(event_id="ev_j", title="Joint event",
                                evidence_status="REPORTED")
        subj = self.store.upsert_entity(entity_type="PERSON",
                                       canonical_name="Enzo Maresca")
        obj = self.store.upsert_entity(entity_type="CLUB",
                                       canonical_name="Chelsea")
        self.store.link_event_entity("ev_j", subj, role="coach")
        rid = self.store.upsert_relationship(
            subj, "HEAD_COACH_OF", obj, confidence=0.9,
            verification_status="VERIFIED",
            evidence_refs=[{"claim_id": "c1", "evidence_ids": ["e1"], "raw_ids": []}])
        self.assertTrue(rid.startswith("rel_"))
        self.assertEqual(self.count("entities"), 2)
        self.assertEqual(self.count("event_entities"), 1)
        self.assertEqual(self.dangling_total(), 0, "不得产生悬挂引用")

    def test_24_补丁不引入悬挂关系(self):
        subj = "ent_missing_a"
        obj = "ent_missing_b"
        self.store.upsert_relationship(
            subj, "HEAD_COACH_OF", obj, confidence=0.5,
            verification_status="UNVERIFIED",
            evidence_refs=[{"claim_id": "c", "evidence_ids": ["e"], "raw_ids": []}])
        # 表本身无外键，悬挂是既有事实；补丁不该让这个数字变大或变小
        d = self.dangling()
        self.assertEqual(d["relationships.subject_id"], 1)
        self.assertEqual(d["relationships.object_id"], 1)
        self.assertEqual(self.count("relationships"), 1)

    def test_25_信号幂等在补丁后仍然成立(self):
        cid = P.seed_claim_with_conflict(self.store)
        for _ in range(2):
            SIG.SignalEngine(self.store).handle(
                SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        rows = self.all("SELECT signal_type, COUNT(*) n FROM signals "
                        "GROUP BY signal_type ORDER BY signal_type")
        self.assertEqual({r["signal_type"]: r["n"] for r in rows},
                         {"EVIDENCE_CONTRADICTS": 1, "NEW_EVIDENCE": 1})
        self.assertEqual(self.count("signals"), 2)

    def test_26_审核与投递决策不受影响(self):
        """两个补丁都在 intel store 层，不该改动 state_store 的事件状态机。"""
        import state_store
        st = state_store.ensure_shape({})
        ev = state_store.record_event(st, "https://bbc.co.uk/p7", "T",
                                      "REPORTED")
        self.assertEqual(ev["delivery_status"], state_store.DISCOVERED)
        state_store.transition(ev, state_store.VERIFIED)
        self.assertEqual(st["events"][ev["event_id"]]["delivery_status"],
                         state_store.VERIFIED)
        # 非法迁移仍然抛错——补丁没有悄悄放宽状态机
        with self.assertRaises(state_store.StateError):
            state_store.transition(ev, state_store.COMMITTED)


if __name__ == "__main__":
    unittest.main()
