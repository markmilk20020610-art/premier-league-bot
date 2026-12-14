"""LINE A / Fact 历史、拆分合并与 ID 映射测试（PHASE-15）。

这一组测试的核心命题只有一句：**历史不可静默改写**。
因此每个用例都在验证"改动被记录下来了"，而不是"改动成功了"。
"""

import os
import shutil
import tempfile
import unittest

import contracts as C
import fact_history as FH
import fact_models as M
import fact_store as FS


class _Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_fh_")
        self.fs = FS.open_with_facts(os.path.join(self.dir, "t.db"))
        self.S = self.fs.intel

    def tearDown(self):
        try:
            self.fs.close()
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)

    def _fact(self, suffix, text=None, pred="OTHER", subject="leicester"):
        f, _ = self.fs.create_fact(
            subject_key=subject, predicate=pred,
            fact_text=text or f"Leicester fact {suffix}", basis="test",
            published_at="2026-11-18T10:00:00Z",
            fact_key=f"{subject}#{pred}@{suffix}")
        return f

    def _claim(self, key="leicester#OTHER"):
        return self.S.upsert_claim(claim_key=key, claim_text="t",
                                   predicate="OTHER", subject_key="leicester")

    def _evidence(self, cid, dom="bbc.co.uk"):
        sid = self.S.upsert_source(dom)
        raw = self.S.upsert_raw_item(sid, url=f"https://{dom}/{abs(hash(dom))}",
                                     title="t", published_at="2026-11-18T10:00:00Z")
        return self.S.add_evidence(cid, stance="SUPPORTS", source_id=sid,
                                   raw_id=raw, independence_group=dom, quote="")


class T1_HashChain(_Base):
    def test_append_creates_hash(self):
        f = self._fact("a")
        evs = FH.chain(self.fs, f.fact_id)
        self.assertGreaterEqual(len(evs), 1, "创建即应有 CREATE 记录")
        self.assertTrue(evs[0].record_hash)
        self.assertEqual(evs[0].prev_hash, "", "链头 prev_hash 必须为空")

    def test_each_record_links_to_previous(self):
        f = self._fact("a")
        FH.append(self.fs, f.fact_id, M.A_CORRECT, actor="tester", reason="r1")
        FH.append(self.fs, f.fact_id, M.A_CORRECT, actor="tester", reason="r2")
        evs = FH.chain(self.fs, f.fact_id)
        self.assertEqual(len(evs), 3)
        for prev, cur in zip(evs, evs[1:]):
            self.assertEqual(cur.prev_hash, prev.record_hash,
                             f"{cur.history_id} 未链接到上一条")

    def test_verify_passes_on_clean_chain(self):
        f = self._fact("a")
        FH.append(self.fs, f.fact_id, M.A_CORRECT, actor="x", reason="ok")
        rep = FH.verify(self.fs, f.fact_id)
        self.assertTrue(rep["ok"], rep["reasons"])
        self.assertEqual(rep["broken_at"], "")

    def test_verify_detects_tampered_hash(self):
        f = self._fact("a")
        FH.append(self.fs, f.fact_id, M.A_CORRECT, actor="x", reason="ok")
        self.fs.conn.execute(
            "UPDATE fact_history SET record_hash='deadbeefdead' "
            "WHERE fact_id=? AND action=?", (f.fact_id, M.A_CORRECT))
        self.fs.conn.commit()
        rep = FH.verify(self.fs, f.fact_id)
        self.assertFalse(rep["ok"])
        self.assertTrue(rep["broken_at"])
        self.assertTrue(any("复算不符" in r for r in rep["reasons"]))

    def test_verify_detects_deleted_middle(self):
        f = self._fact("a")
        FH.append(self.fs, f.fact_id, M.A_CORRECT, actor="x", reason="r1")
        FH.append(self.fs, f.fact_id, M.A_CORRECT, actor="x", reason="r2")
        evs = FH.chain(self.fs, f.fact_id)
        self.assertEqual(len(evs), 3, "CREATE + 两条纠错")
        # 删**中间**那条：链尾的 prev_hash 会指向不存在的记录 → 断链可检出。
        # 删链尾则整条链仍然自洽，那是另一种情况（尾部被截断），靠 seq 连续性发现。
        self.fs.conn.execute("DELETE FROM fact_history WHERE history_id=?",
                             (evs[1].history_id,))
        self.fs.conn.commit()
        rep = FH.verify(self.fs, f.fact_id)
        self.assertFalse(rep["ok"], "中间记录被删必须检出")
        self.assertTrue(any("断链" in r for r in rep["reasons"]))

    def test_append_is_idempotent(self):
        f = self._fact("a")
        at = "2026-11-18T12:00:00Z"
        a = FH.append(self.fs, f.fact_id, M.A_CORRECT, actor="x",
                      reason="same", at=at, payload={"k": 1})
        b = FH.append(self.fs, f.fact_id, M.A_CORRECT, actor="x",
                      reason="same", at=at, payload={"k": 1})
        self.assertEqual(a.history_id, b.history_id,
                         "完全相同的记录不得重复追加")
        self.assertEqual(len([e for e in FH.chain(self.fs, f.fact_id)
                              if e.reason == "same"]), 1)


class T2_IdMapping(_Base):
    def test_single_hop(self):
        a, b = self._fact("a"), self._fact("b")
        FH.map_id(self.fs, a.fact_id, b.fact_id, reason="merge")
        got = FH.resolve(self.fs, a.fact_id)
        self.assertEqual(got["fact_id"], b.fact_id)
        self.assertEqual(got["hops"], 1)
        self.assertTrue(got["resolved"])

    def test_multi_hop(self):
        a, b, c = self._fact("a"), self._fact("b"), self._fact("c")
        FH.map_id(self.fs, a.fact_id, b.fact_id, reason="m1")
        FH.map_id(self.fs, b.fact_id, c.fact_id, reason="m2")
        got = FH.resolve(self.fs, a.fact_id)
        self.assertEqual(got["fact_id"], c.fact_id, "必须走到链终点，不能停在半路")
        self.assertEqual(got["path"], [a.fact_id, b.fact_id, c.fact_id])

    def test_refuses_to_rewrite_existing_mapping(self):
        a, b, c = self._fact("a"), self._fact("b"), self._fact("c")
        FH.map_id(self.fs, a.fact_id, b.fact_id, reason="m1")
        with self.assertRaises(M.FactError):
            FH.map_id(self.fs, a.fact_id, c.fact_id, reason="改指")
        self.assertEqual(FH.resolve(self.fs, a.fact_id)["fact_id"], b.fact_id)

    def test_cycle_is_reported_not_looped(self):
        a, b = self._fact("a"), self._fact("b")
        self.fs.conn.execute(
            "INSERT INTO fact_id_map (old_fact_id,current_fact_id,reason,mapped_at)"
            " VALUES (?,?,?,?)", (a.fact_id, b.fact_id, "x", C.now_iso()))
        self.fs.conn.execute(
            "INSERT INTO fact_id_map (old_fact_id,current_fact_id,reason,mapped_at)"
            " VALUES (?,?,?,?)", (b.fact_id, a.fact_id, "x", C.now_iso()))
        self.fs.conn.commit()
        got = FH.resolve(self.fs, a.fact_id)
        self.assertFalse(got["resolved"], "环必须报未解析，不能无限跳")

    def test_unmapped_missing_fact_is_unresolved(self):
        got = FH.resolve(self.fs, "fct_ffffffffffff")
        self.assertFalse(got["resolved"])
        self.assertEqual(got["hops"], 0)


class T3_Split(_Base):
    def test_split_marks_parent_and_records_children(self):
        parent = self._fact("p")
        c1, c2 = self._fact("c1"), self._fact("c2")
        rep = FH.audit_split(self.fs, parent.fact_id, [c1.fact_id, c2.fact_id],
                             actor="ops", reason="混了三件事")
        self.assertEqual(self.fs.get_fact(parent.fact_id).status, M.SPLIT)
        edges = [dict(r) for r in self.fs.conn.execute(
            "SELECT * FROM fact_edges WHERE parent_fact_id=?", (parent.fact_id,))]
        self.assertEqual(len(edges), 2)
        self.assertTrue(all(e["relation"] == "SPLIT_INTO" for e in edges))
        ev = [e for e in FH.chain(self.fs, parent.fact_id) if e.action == M.A_SPLIT][0]
        self.assertEqual(ev.payload["children"], [c1.fact_id, c2.fact_id])
        self.assertEqual(ev.history_id, rep["history_id"])

    def test_split_keeps_parent_resolvable(self):
        """父拆三份时 `parent → ?` 没有唯一答案，不能指向某一个子。"""
        parent = self._fact("p")
        kids = [self._fact(f"k{i}") for i in range(3)]
        FH.audit_split(self.fs, parent.fact_id, [k.fact_id for k in kids],
                       actor="ops", reason="r")
        got = FH.resolve(self.fs, parent.fact_id)
        self.assertEqual(got["fact_id"], parent.fact_id)
        self.assertTrue(got["resolved"], "父本身仍在库中，应可解析")
        self.assertEqual(len(self.fs.conflicts(parent.fact_id)), 0)

    def test_split_refuses_retracted_parent(self):
        parent = self._fact("p")
        kid = self._fact("k")
        self.fs.set_fact_status(parent.fact_id, M.RETRACTED, reason="x")
        with self.assertRaises(M.FactError):
            FH.audit_split(self.fs, parent.fact_id, [kid.fact_id],
                           actor="ops", reason="r")

    def test_split_refuses_self_as_child(self):
        parent = self._fact("p")
        with self.assertRaises(M.FactError):
            FH.audit_split(self.fs, parent.fact_id, [parent.fact_id],
                           actor="ops", reason="r")

    def test_split_is_atomic(self):
        """子事实不存在时必须整体回滚，父不能留在 SPLIT。"""
        parent = self._fact("p")
        good = self._fact("g")
        with self.assertRaises(M.FactError):
            FH.audit_split(self.fs, parent.fact_id,
                           [good.fact_id, "fct_000000000000"],
                           actor="ops", reason="r")
        self.assertEqual(self.fs.get_fact(parent.fact_id).status, M.ACTIVE,
                         "失败的拆分不得留下 SPLIT 状态")
        n = self.fs.conn.execute("SELECT COUNT(*) FROM fact_edges").fetchone()[0]
        self.assertEqual(n, 0, "失败的拆分不得留下边")


class T4_Merge(_Base):
    def test_merge_moves_refs_and_maps_ids(self):
        target, src = self._fact("t"), self._fact("s")
        cid = self._claim()
        eid = self._evidence(cid)
        self.fs.link_evidence(src.fact_id, eid)
        self.fs.link_claim(src.fact_id, cid)
        rep = FH.audit_merge(self.fs, target.fact_id, [src.fact_id],
                             actor="ops", reason="其实是同一件事")
        self.assertEqual(rep["evidence_moved"], 1)
        self.assertEqual(rep["claims_moved"], 1)
        self.assertEqual(self.fs.get_fact(src.fact_id).status, M.MERGED)
        self.assertEqual(len(self.fs.evidence_for_fact(target.fact_id)), 1)
        self.assertEqual(FH.resolve(self.fs, src.fact_id)["fact_id"], target.fact_id)
        self.assertEqual(self.fs.get_fact(target.fact_id).revision, 2)

    def test_merge_refuses_retracted_source(self):
        target, src = self._fact("t"), self._fact("s")
        self.fs.set_fact_status(src.fact_id, M.RETRACTED, reason="被证伪")
        with self.assertRaises(M.FactError):
            FH.audit_merge(self.fs, target.fact_id, [src.fact_id],
                           actor="ops", reason="r")
        self.assertEqual(self.fs.get_fact(src.fact_id).status, M.RETRACTED)

    def test_merge_dedupes_shared_evidence(self):
        target, src = self._fact("t"), self._fact("s")
        cid = self._claim()
        eid = self._evidence(cid)
        self.fs.link_evidence(target.fact_id, eid)
        self.fs.link_evidence(src.fact_id, eid)
        rep = FH.audit_merge(self.fs, target.fact_id, [src.fact_id],
                             actor="ops", reason="r")
        self.assertEqual(rep["evidence_moved"], 0, "已在目标上的证据不应重复搬运")
        self.assertEqual(len(self.fs.evidence_for_fact(target.fact_id)), 1)

    def test_merge_is_atomic_on_bad_source(self):
        target = self._fact("t")
        with self.assertRaises(M.FactError):
            FH.audit_merge(self.fs, target.fact_id, ["fct_000000000000"],
                           actor="ops", reason="r")
        self.assertEqual(self.fs.get_fact(target.fact_id).revision, 1,
                         "失败的合并不得改目标版本")


class T5_Correct(_Base):
    def test_correct_keeps_old_value_in_history(self):
        f = self._fact("a", text="Leicester sign defender for 30 million")
        FH.audit_correct(self.fs, f.fact_id, field_name="fact_text",
                         old=None, new="Leicester sign defender for 40 million",
                         actor="ops", reason="原稿数字打错")
        ev = [e for e in FH.chain(self.fs, f.fact_id) if e.action == M.A_CORRECT][0]
        self.assertEqual(ev.payload["old"], "Leicester sign defender for 30 million")
        self.assertEqual(ev.payload["new"], "Leicester sign defender for 40 million")
        self.assertEqual(self.fs.get_fact(f.fact_id).revision, 2)

    def test_correct_refuses_unknown_field(self):
        f = self._fact("a")
        with self.assertRaises(M.FactError):
            FH.audit_correct(self.fs, f.fact_id, field_name="status",
                             old=None, new="RETRACTED", actor="ops", reason="x")

    def test_correct_noop_does_not_bump_revision(self):
        f = self._fact("a", text="same text")
        got = FH.audit_correct(self.fs, f.fact_id, field_name="fact_text",
                               old=None, new="same text", actor="ops", reason="x")
        self.assertFalse(got["changed"])
        self.assertEqual(self.fs.get_fact(f.fact_id).revision, 1)


class T6_WholeChain(_Base):
    def test_verify_still_ok_after_split_merge_correct(self):
        parent = self._fact("p")
        child = self._fact("c")
        FH.audit_split(self.fs, parent.fact_id, [child.fact_id],
                       actor="ops", reason="拆分")
        FH.audit_correct(self.fs, child.fact_id, field_name="fact_text",
                         old=None, new="改过的文本", actor="ops", reason="纠错")
        other = self._fact("o")
        FH.audit_merge(self.fs, other.fact_id, [child.fact_id],
                       actor="ops", reason="合并")
        rep = FH.verify(self.fs)
        self.assertTrue(rep["ok"], rep["reasons"])
        self.assertGreaterEqual(rep["checked"], 5)

    def test_history_is_append_only_no_update_path(self):
        """历史表只应有 INSERT：源码里不得出现 UPDATE/DELETE fact_history。"""
        here = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        for mod in ("fact_history.py", "fact_store.py"):
            with open(os.path.join(here, mod), encoding="utf-8") as fh:
                src = fh.read()
            body = "\n".join(l for l in src.splitlines()
                             if not l.strip().startswith("#"))
            self.assertNotIn("UPDATE fact_history", body)
            self.assertNotIn("DELETE FROM fact_history", body)


if __name__ == "__main__":
    unittest.main()
