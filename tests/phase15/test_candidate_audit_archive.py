"""LINE C / 候选审计归档测试（PHASE-15 / 要求 9、10）。

命题：归档是**搬家**，不是删除。搬完之后必须还能查、还能复算、还能搬回来。
"""

import json
import os
import shutil
import tempfile
import unittest

import candidate_audit_archive as CA
import candidate_history as CH
import entities as E
import intel_store as S


class _Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_ca_")
        self.st = S.open_store(os.path.join(self.dir, "t.db"))
        self.led = E.CandidateLedger(self.st)
        CH.install(self.st)
        CA.ensure_schema(self.st)

    def tearDown(self):
        try:
            self.st.close()
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)

    def _seed(self, n=12, surface="zz arch", approve=True):
        for i in range(n):
            self.led.propose(surface, "PERSON", method=f"M{i}", confidence=0.1)
        cid = [c for c in self.led.list_candidates(limit=200)
               if c.get("surface") == surface][0]["candidate_id"]
        if approve:
            self.led.approve(cid, actor="alice", note="确认")
        return cid


class T1_Archive(_Base):
    def test_requires_scope(self):
        with self.assertRaises(ValueError):
            CA.archive(self.st)

    def test_moves_records_and_keeps_total(self):
        cid = self._seed(12)
        before = CH.stats(self.st)["records"]
        rep = CA.archive(self.st, candidate_id=cid, keep_recent=4)
        self.assertEqual(rep["moved"], before - 4)
        st = CA.stats(self.st)
        self.assertEqual(st["online"], 4)
        self.assertEqual(st["archived"], before - 4)
        self.assertEqual(st["online"] + st["archived"], before,
                         "归档前后总数必须一致")

    def test_merged_query_still_complete(self):
        cid = self._seed(10)
        total = len(CH.records(self.st, cid))
        CA.archive(self.st, candidate_id=cid, keep_recent=3)
        got = CH.records(self.st, cid)
        self.assertEqual(len(got), total, "合并查询必须仍能看到全部记录")
        self.assertEqual([r["seq"] for r in got], list(range(1, total + 1)),
                         "合并视图的 seq 必须连续")
        self.assertTrue(any(r["_origin"] == "ARCHIVED" for r in got))

    def test_archive_does_not_rehash(self):
        cid = self._seed(8)
        before = {r["record_id"]: r["record_hash"]
                  for r in CH.records(self.st, cid)}
        CA.archive(self.st, candidate_id=cid, keep_recent=2)
        after = {r["record_id"]: r["record_hash"]
                 for r in CH.records(self.st, cid)}
        self.assertEqual(before, after, "归档不得重算哈希")

    def test_keep_recent_is_per_candidate(self):
        a = self._seed(6, surface="zz a")
        b = self._seed(6, surface="zz b")
        totals = {c: len(CH.records(self.st, c)) for c in (a, b)}
        CA.archive(self.st, keep_recent=2)
        for cid in (a, b):
            online = [r for r in CH.records(self.st, cid)
                      if r["_origin"] == "ONLINE"]
            arch = [r for r in CH.records(self.st, cid)
                    if r["_origin"] == "ARCHIVED"]
            self.assertEqual(len(online), 2, f"{cid} 应保留 2 条在线")
            self.assertEqual(len(arch), totals[cid] - 2,
                             f"{cid} 应归档其余 {totals[cid] - 2} 条")

    def test_before_seq_limits_move(self):
        cid = self._seed(10)
        rep = CA.archive(self.st, candidate_id=cid, before_seq=5)
        self.assertEqual(rep["moved"], 4, "seq<5 即 seq 1..4")

    def test_batches_recorded(self):
        cid = self._seed(9)
        total = len(CH.records(self.st, cid))
        rep = CA.archive(self.st, candidate_id=cid, keep_recent=2)
        bs = CA.batches(self.st)
        self.assertEqual(len(bs), 1)
        self.assertEqual(bs[0]["batch_id"], rep["batch_id"])
        self.assertEqual(bs[0]["moved"], total - 2)

    def test_archived_records_queryable(self):
        cid = self._seed(7)
        total = len(CH.records(self.st, cid))
        CA.archive(self.st, candidate_id=cid, keep_recent=2)
        rows = CA.archived_records(self.st, candidate_id=cid)
        self.assertEqual(len(rows), total - 2)
        self.assertTrue(all(r["candidate_id"] == cid for r in rows))
        self.assertTrue(all(r["batch_id"] for r in rows))


class T2_VerifyAfterArchive(_Base):
    def test_ok_before_and_after(self):
        cid = self._seed(9)
        self.assertTrue(CH.verify(self.st, cid)["ok"])
        CA.archive(self.st, candidate_id=cid, keep_recent=2)
        rep = CA.verify_after_archive(self.st, cid)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["online"] + rep["archived"], rep["total"])
        self.assertEqual(rep["archived"], rep["moved_by_batch"])

    def test_detects_query_gap(self):
        """人为让归档行"只在表里、查不出来"，验证检查能报。"""
        cid = self._seed(8)
        CA.archive(self.st, candidate_id=cid, keep_recent=2)
        self.st._conn.execute(
            "UPDATE candidate_audit_archive SET candidate_id='ent_ghost' "
            "WHERE candidate_id=?", (cid,))
        self.st._conn.commit()
        rep = CA.verify_after_archive(self.st, cid)
        self.assertFalse(rep["ok"])

    def test_detects_batch_mismatch(self):
        cid = self._seed(8)
        rep = CA.archive(self.st, candidate_id=cid, keep_recent=2)
        self.st._conn.execute(
            "UPDATE candidate_audit_archive_batch SET moved=999 WHERE batch_id=?",
            (rep["batch_id"],))
        self.st._conn.commit()
        self.assertFalse(CA.verify_after_archive(self.st, cid)["ok"])


class T3_Restore(_Base):
    def test_restore_brings_everything_back(self):
        cid = self._seed(10)
        total = len(CH.records(self.st, cid))
        rep = CA.archive(self.st, candidate_id=cid, keep_recent=2)
        got = CA.restore(self.st, rep["batch_id"])
        self.assertEqual(got["restored"], rep["moved"])
        st = CA.stats(self.st)
        self.assertEqual(st["archived"], 0)
        self.assertEqual(st["online"], total)
        self.assertEqual(len(CH.records(self.st, cid)), total)
        self.assertEqual(CA.batches(self.st), [])

    def test_restore_missing_batch(self):
        got = CA.restore(self.st, "aud_000000000000")
        self.assertEqual(got["restored"], 0)

    def test_verify_ok_after_restore(self):
        cid = self._seed(9)
        rep = CA.archive(self.st, candidate_id=cid, keep_recent=2)
        CA.restore(self.st, rep["batch_id"])
        self.assertTrue(CH.verify(self.st, cid)["ok"])
        self.assertTrue(CA.verify_after_archive(self.st, cid)["ok"])


class T4_ArchiveThenAppend(_Base):
    def test_new_records_can_still_be_appended(self):
        """归档后继续追加：seq 必须接在归档的后面，不能从 1 重来。

        这里**不审批**：候选一旦 APPROVED 就进终结态，`propose` 只追加
        来源引用、不再记发现行（这是既有契约，不是本批改的）。
        """
        cid = self._seed(8, approve=False)
        before_max = max(r["seq"] for r in CH.records(self.st, cid))
        CA.archive(self.st, candidate_id=cid, keep_recent=2)
        self.led.propose("zz arch", "PERSON", method="NEW", confidence=0.1)
        recs = CH.records(self.st, cid)
        self.assertEqual(len(recs), before_max + 1)
        self.assertEqual(recs[-1]["seq"], before_max + 1,
                         "新记录 seq 必须接续，不能与归档 seq 撞号")
        self.assertTrue(CH.verify(self.st, cid)["ok"])


if __name__ == "__main__":
    unittest.main()
