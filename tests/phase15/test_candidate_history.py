"""LINE C / 候选历史追加式审计测试（PHASE-15）。

出发点是一个已复现的缺陷（DEF-06）：`entities.attributes.history` 被
`history[-20:]` 截断，第 21 条发现产生时第 1 条从未进库。本文件既验证
"不再丢"，也验证"没把旧契约改坏"。
"""

import json
import os
import shutil
import tempfile
import unittest

import candidate_history as CH
import contracts as C
import entities as E
import intel_store as S


class _Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_ch_")
        self.st = S.open_store(os.path.join(self.dir, "t.db"))
        self.led = E.CandidateLedger(self.st)

    def tearDown(self):
        try:
            self.st.close()
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)

    def _propose(self, n=1, surface="zz person", **kw):
        for i in range(n):
            self.led.propose(surface, "PERSON", method=kw.pop("method",
                                                              f"M{i}"),
                             confidence=kw.pop("confidence", 0.1))
        return self._cid(surface)

    def _cid(self, surface="zz person"):
        return [c for c in self.led.list_candidates(limit=200)
                if c.get("surface") == surface][0]["candidate_id"]


class T1_NoLoss(_Base):
    def test_sink_keeps_all_discoveries(self):
        CH.install(self.st)
        cid = self._propose(25)
        self.assertEqual(len(CH.records(self.st, cid)), 25,
                         "25 次可区分的发现必须全部入库")
        self.assertEqual(CH.stats(self.st)["discovered"], 25)

    def test_without_sink_behaviour_is_unchanged(self):
        """不装 sink 时必须与旧实现逐字节等价（生产库不受影响）。"""
        cid = self._propose(25)
        row = self.st.get_entity(cid)
        hist = json.loads(row["attributes"])["history"]
        self.assertEqual(len(hist), 20, "上限 20 未被改动")
        self.assertEqual(CH.stats(self.st)["records"], 0,
                         "未安装 sink 时不得写入审计表")

    def test_completeness_has_no_missing(self):
        CH.install(self.st)
        cid = self._propose(25)
        rep = CH.completeness(self.st, cid)
        self.assertEqual(rep["missing_in_audit"], 0, rep["missing_detail"])
        self.assertEqual(rep["entities_history"], 20)
        self.assertEqual(rep["audit_records"], 25)
        self.assertTrue(rep["ok"])

    def test_approval_rows_enter_audit_not_pushed_out(self):
        CH.install(self.st)
        cid = self._propose(25)
        self.led.approve(cid, actor="alice", note="确认是同一人")
        recs = CH.records(self.st, cid)
        self.assertEqual(len(recs), 26, "25 条发现 + 1 条审批")
        self.assertEqual(CH.stats(self.st)["approvals"], 1,
                         "审批行必须独立留在审计表里，不能被 20 条上限挤掉")
        det = [r for r in recs if r["action"] == CH.A_APPROVED]
        self.assertEqual(len(det), 1)
        self.assertEqual(det[0]["actor"], "alice")

    def test_sink_is_idempotent_for_identical_discovery(self):
        """同秒同原因的重复发现被合并成 1 条 —— 这是幂等，不是丢失。"""
        CH.install(self.st)
        for _ in range(5):
            self.led.propose("zz same", "PERSON", method="SAME",
                             confidence=0.1)
        cid = self._cid("zz same")
        self.assertEqual(len(CH.records(self.st, cid)), 1)


class T2_Separation(_Base):
    def test_state_and_history_are_separate(self):
        CH.install(self.st)
        cid = self._propose(3)
        self.assertEqual(self.st.get_entity(cid)["verification_status"], "CANDIDATE")
        self.led.approve(cid, actor="bob", note="ok")
        self.assertEqual(self.st.get_entity(cid)["verification_status"], "APPROVED")
        acts = [r["action"] for r in CH.records(self.st, cid)]
        self.assertEqual(acts.count(CH.A_DISCOVERED), 3)
        self.assertEqual(acts.count(CH.A_APPROVED), 1)

    def test_approval_history_excludes_discoveries(self):
        CH.install(self.st)
        cid = self._propose(5)
        self.led.approve(cid, actor="bob", note="ok")
        appr = CH.approval_history(self.st, cid)
        self.assertEqual(len(appr), 1)
        self.assertEqual(appr[0]["action"], CH.A_APPROVED)

    def test_later_transition_does_not_overwrite_earlier(self):
        CH.install(self.st)
        cid = self._propose(2)
        self.led.approve(cid, actor="a1", note="第一次")
        # 已 APPROVED，再次 approve 应幂等或报错，但历史不得被改写
        try:
            self.led.approve(cid, actor="a2", note="第二次")
        except Exception:
            pass
        recs = [r for r in CH.records(self.st, cid) if r["action"] == CH.A_APPROVED]
        self.assertGreaterEqual(len(recs), 1)
        self.assertEqual(recs[0]["actor"], "a1", "首条审批的 actor 不得被覆盖")

    def test_records_sorted_by_seq(self):
        CH.install(self.st)
        cid = self._propose(6)
        recs = CH.records(self.st, cid)
        self.assertEqual([r["seq"] for r in recs], list(range(1, 7)))


class T3_Verify(_Base):
    def test_verify_clean(self):
        CH.install(self.st)
        cid = self._propose(4)
        self.led.approve(cid, actor="x", note="ok")
        rep = CH.verify(self.st, cid)
        self.assertTrue(rep["ok"], rep["problems"])
        self.assertEqual(rep["checked"], 5)

    def test_verify_detects_tampering(self):
        CH.install(self.st)
        cid = self._propose(3)
        recs = CH.records(self.st, cid)
        self.st._conn.execute(
            "UPDATE candidate_history SET actor='ghost' WHERE record_id=?",
            (recs[1]["record_id"],))
        self.st._conn.commit()
        rep = CH.verify(self.st, cid)
        self.assertFalse(rep["ok"])
        self.assertTrue(any("哈希复算不符" in p for p in rep["problems"]))

    def test_verify_detects_deleted_middle(self):
        CH.install(self.st)
        cid = self._propose(4)
        recs = CH.records(self.st, cid)
        self.st._conn.execute(
            "DELETE FROM candidate_history WHERE record_id=?",
            (recs[1]["record_id"],))
        self.st._conn.commit()
        rep = CH.verify(self.st, cid)
        self.assertFalse(rep["ok"])
        self.assertTrue(any("断链" in p or "不连续" in p for p in rep["problems"]))

    def test_completeness_detects_missing(self):
        CH.install(self.st)
        cid = self._propose(5)
        recs = CH.records(self.st, cid)
        self.st._conn.execute(
            "DELETE FROM candidate_history WHERE record_id=?",
            (recs[0]["record_id"],))
        self.st._conn.commit()
        rep = CH.completeness(self.st, cid)
        self.assertGreater(rep["missing_in_audit"], 0,
                           "entities 里有的条目在审计表缺失必须报出来")
        self.assertFalse(rep["ok"])


class T4_Revoke(_Base):
    def test_revoke_appends_without_deleting(self):
        CH.install(self.st)
        cid = self._propose(2)
        self.led.approve(cid, actor="alice", note="批了")
        appr = [r for r in CH.records(self.st, cid) if r["action"] == CH.A_APPROVED][0]
        got = CH.revoke_approval(self.st, appr["record_id"],
                                 reason="证据不足", actor="supervisor")
        self.assertTrue(got["created"])
        recs = CH.records(self.st, cid)
        self.assertEqual(len(recs), 4, "原 3 条 + 撤销 1 条")
        kept = [r for r in recs if r["action"] == CH.A_APPROVED][0]
        self.assertEqual(kept["actor"], "alice", "原审批行不得被改")
        self.assertEqual(kept["reason"], "批了")
        rev = [r for r in recs if r["action"] == CH.A_REVOKED][0]
        self.assertEqual(rev["reason"], "证据不足")
        self.assertEqual(CH._payload(rev)["revoked_record_id"], appr["record_id"])

    def test_revoke_requires_reason_and_actor(self):
        CH.install(self.st)
        cid = self._propose(1)
        self.led.approve(cid, actor="a", note="x")
        appr = [r for r in CH.records(self.st, cid) if r["action"] == CH.A_APPROVED][0]
        with self.assertRaises(CH.CandidateHistoryError):
            CH.revoke_approval(self.st, appr["record_id"], reason="", actor="b")
        with self.assertRaises(CH.CandidateHistoryError):
            CH.revoke_approval(self.st, appr["record_id"], reason="r", actor="")

    def test_revoke_is_idempotent(self):
        CH.install(self.st)
        cid = self._propose(1)
        self.led.approve(cid, actor="a", note="x")
        appr = [r for r in CH.records(self.st, cid) if r["action"] == CH.A_APPROVED][0]
        CH.revoke_approval(self.st, appr["record_id"], reason="r", actor="b")
        again = CH.revoke_approval(self.st, appr["record_id"], reason="r", actor="b")
        self.assertFalse(again["created"])
        self.assertEqual(len([r for r in CH.records(self.st, cid)
                              if r["action"] == CH.A_REVOKED]), 1)

    def test_revoke_missing_record(self):
        CH.ensure_schema(self.st)
        with self.assertRaises(CH.CandidateHistoryError):
            CH.revoke_approval(self.st, "aud_000000000000",
                               reason="r", actor="b")


class T5_Ingest(_Base):
    def test_ingest_is_idempotent(self):
        CH.ensure_schema(self.st)
        cid = self._propose(3)
        hist = json.loads(self.st.get_entity(cid)["attributes"])["history"]
        a = CH.ingest(self.st, cid, hist, source=CH.SOURCE_MIGRATED)
        b = CH.ingest(self.st, cid, hist, source=CH.SOURCE_MIGRATED)
        self.assertGreaterEqual(a["added"], 1)
        self.assertEqual(b["added"], 0)
        self.assertEqual(b["existed"], len(hist))

    def test_record_id_is_deterministic(self):
        core = {"candidate_id": "ent_x", "action": "APPROVED",
                "actor": "a", "action_at": "2026-11-19T10:00:00Z",
                "previous_status": "", "new_status": "APPROVED",
                "reason": "r", "target_entity_id": "", "payload": {"k": 1}}
        self.assertEqual(CH.record_id_of(core), CH.record_id_of(dict(core)))
        C.validate_id(CH.record_id_of(core), "aud", strict=True)

    def test_stats_shape(self):
        CH.install(self.st)
        cid = self._propose(3)
        self.led.approve(cid, actor="a", note="x")
        st = CH.stats(self.st)
        for k in ("records", "candidates", "discovered", "approvals",
                  "revokes", "max_rows_per_candidate"):
            self.assertIn(k, st)
        self.assertEqual(st["discovered"], 3)
        self.assertEqual(st["approvals"], 1)


if __name__ == "__main__":
    unittest.main()
