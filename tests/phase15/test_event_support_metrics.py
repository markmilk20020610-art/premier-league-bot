"""LINE B / 五个来源支持指标测试（PHASE-15）。

本文件的核心命题：**五个数不能相加**。
因此多数用例都在构造"相加会得出 3、正确答案是 1"的场景。
"""

import json
import os
import shutil
import tempfile
import unittest

import contracts as C
import event_evidence as EE
import event_support_store as ES
import fact_store as FS


BODY = ("Leicester City have ended their sponsorship agreement with BC Game "
        "after supporter complaints about the gambling operator, the club "
        "said in a statement on Tuesday, adding that the decision was taken "
        "jointly and would not affect the current season budget.")


class _Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_es_")
        self.fs = FS.open_with_facts(os.path.join(self.dir, "t.db"))
        EE.ensure_schema(self.fs)
        ES.ensure_schema(self.fs)
        self.S = self.fs.intel
        self._n = 0

    def tearDown(self):
        try:
            self.fs.close()
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---------- fixtures ----------

    def _claim(self, key="leicester#OTHER"):
        return self.S.upsert_claim(claim_key=key, claim_text="t",
                                   predicate="OTHER", subject_key="leicester")

    def _evidence(self, cid, dom, *, title=None, body=None, at="2026-11-18T10:00:00Z"):
        self._n += 1
        sid = self.S.upsert_source(dom)
        raw = self.S.upsert_raw_item(
            sid, url=f"https://{dom}/s{self._n}",
            title=title or f"Leicester sponsor story {self._n}",
            published_at=at, content_hash=f"h{self._n}")
        eid = self.S.add_evidence(cid, stance="SUPPORTS", source_id=sid,
                                  raw_id=raw, independence_group=dom, quote="")
        if body is not None:
            self.fs.conn.execute(
                "UPDATE evidence SET payload=? WHERE evidence_id=?",
                (json.dumps({"body": body}), eid))
            self.fs.conn.commit()
        return eid

    def _event(self, n=1):
        eid = f"evt_{n:011x}"
        self.S.upsert_event(event_id=eid, title=f"Event {n}")
        return eid

    def _fact(self, suffix):
        f, _ = self.fs.create_fact(
            subject_key="leicester", predicate="OTHER",
            fact_text=f"fact {suffix}", basis="t",
            fact_key=f"leicester#OTHER@{suffix}")
        return f

    def _wire(self, ev, eid, fid=""):
        return EE.link(self.fs, ev, eid, fact_id=fid, basis=EE.B_DIRECT)

    def _setup_multi(self):
        cid = self._claim()
        ev = self._event()
        f = self._fact("a")
        ids, titles = [], (
            "Leicester end BC Game sponsorship after fan complaints",
            "Leicester City terminate gambling sponsor deal",
        )
        for dom, title in zip(("bbc.co.uk", "theguardian.com"), titles):
            eid = self._evidence(cid, dom, title=title
                                 , at="2026-11-18T10:00:00Z")
            self.fs.link_evidence(f.fact_id, eid)
            self._wire(ev, eid, f.fact_id)
            ids.append(eid)
        return ev, ids


class T1_BasicMetrics(_Base):
    def test_single_source_event(self):
        cid = self._claim()
        ev = self._event()
        f = self._fact("a")
        eid = self._evidence(cid, "bbc.co.uk")
        self.fs.link_evidence(f.fact_id, eid)
        self._wire(ev, eid, f.fact_id)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.evidence_count, 1)
        self.assertEqual(m.fact_count, 1)
        self.assertEqual(m.single_fact_publishers, 1)
        self.assertEqual(m.event_publishers, 1)
        self.assertFalse(m.is_multi_source)

    def test_two_independent_publishers(self):
        cid = self._claim()
        ev = self._event()
        f = self._fact("a")
        for dom in ("bbc.co.uk", "theguardian.com"):
            eid = self._evidence(cid, dom)
            self.fs.link_evidence(f.fact_id, eid)
            self._wire(ev, eid, f.fact_id)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.event_publishers, 2)
        self.assertTrue(m.is_multi_source)
        self.assertEqual(m.single_fact_publishers, 2)

    def test_evidence_count_is_physical_rows(self):
        """同一个发布方报两次是 2 条证据，但只有 1 个来源。"""
        cid = self._claim()
        ev = self._event()
        f = self._fact("a")
        for _ in range(2):
            eid = self._evidence(cid, "bbc.co.uk")
            self.fs.link_evidence(f.fact_id, eid)
            self._wire(ev, eid, f.fact_id)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.evidence_count, 2)
        self.assertEqual(m.event_publishers, 1)


class T2_Folding(_Base):
    def test_same_group_two_domains_fold_to_one(self):
        """mirror.co.uk 与 express.co.uk 同属 Reach：域名 2 个，发布方 1 个。"""
        cid = self._claim()
        ev = self._event()
        f = self._fact("a")
        for dom in ("mirror.co.uk", "express.co.uk"):
            eid = self._evidence(cid, dom)
            self.fs.link_evidence(f.fact_id, eid)
            self._wire(ev, eid, f.fact_id)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.raw_domains, 2, "域名确实有 2 个")
        self.assertEqual(m.event_publishers, 1, "但发布方只有 1 个")
        self.assertEqual(m.domain_inflation(), 1)

    def test_reprint_folds_to_one(self):
        """正文完全相同的两篇 = 同一篇稿，只能算 1 个来源。"""
        cid = self._claim()
        ev = self._event()
        f = self._fact("a")
        for dom in ("bbc.co.uk", "theguardian.com"):
            eid = self._evidence(cid, dom, body=BODY)
            self.fs.link_evidence(f.fact_id, eid)
            self._wire(ev, eid, f.fact_id)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.evidence_count, 2)
        self.assertEqual(m.event_publishers, 1,
                         f"同篇稿必须折成 1 个来源，实际 {m.basis}")
        self.assertFalse(m.is_multi_source)

    def test_distinct_bodies_stay_independent(self):
        """标题与正文都不同 = 两家各自写的，必须保持 2 个来源。"""
        cid = self._claim()
        ev = self._event()
        f = self._fact("a")
        other = ("Manchester United have confirmed the appointment of a new "
                 "head of recruitment who will report directly to the board "
                 "and start work at the training ground next month.")
        a = self._evidence(cid, "bbc.co.uk", body=BODY,
                           title="Leicester end BC Game sponsorship after fan complaints")
        b = self._evidence(cid, "theguardian.com", body=other,
                           title="Leicester City terminate gambling sponsor deal")
        for eid in (a, b):
            self.fs.link_evidence(f.fact_id, eid)
            self._wire(ev, eid, f.fact_id)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.event_publishers, 2,
                         f"不同稿件应保持 2 个来源，实际 {m.basis}")

    def test_folded_not_below_event(self):
        cid = self._claim()
        ev = self._event()
        f = self._fact("a")
        eid = self._evidence(cid, "unknownblog.example")
        self.fs.link_evidence(f.fact_id, eid)
        self._wire(ev, eid, f.fact_id)
        m = ES.compute(self.fs, ev)
        self.assertGreaterEqual(m.folded_publishers, m.event_publishers)
        self.assertLessEqual(m.event_publishers, m.folded_publishers)
        self.assertLessEqual(m.folded_publishers, m.raw_domains + m.event_publishers)


class T3_NoSummation(_Base):
    def test_three_facts_one_publisher_each_is_not_three_sources(self):
        """**本文件最关键的一条**：3 件事各由 1 家报道 ≠ 3 家证实 1 件事。"""
        cid = self._claim()
        ev = self._event()
        combos = [("bbc.co.uk", "f1"), ("theguardian.com", "f2"),
                  ("skysports.com", "f3")]
        for dom, sfx in combos:
            f = self._fact(sfx)
            eid = self._evidence(cid, dom, title=f"story {sfx}")
            self.fs.link_evidence(f.fact_id, eid)
            self._wire(ev, eid, f.fact_id)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.fact_count, 3)
        self.assertEqual(m.union_publishers, 3, "并集确实是 3")
        self.assertEqual(m.event_publishers, 1,
                         "但没有任何一件事被多家证实，事件层只能是 1")
        self.assertFalse(m.is_multi_source)
        self.assertEqual(m.inflation(), 2, "按相加报会虚增 2")

    def test_best_fact_wins_not_sum(self):
        cid = self._claim()
        ev = self._event()
        fa, fb = self._fact("a"), self._fact("b")
        for dom in ("bbc.co.uk", "theguardian.com"):
            eid = self._evidence(cid, dom, title=f"shared {dom}")
            self.fs.link_evidence(fa.fact_id, eid)
            self._wire(ev, eid, fa.fact_id)
        e3 = self._evidence(cid, "skysports.com", title="another angle")
        self.fs.link_evidence(fb.fact_id, e3)
        self._wire(ev, e3, fb.fact_id)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.single_fact_publishers, 2)
        self.assertEqual(m.event_publishers, 2, "取单事实最大，不是 2+1=3")
        self.assertEqual(m.union_publishers, 3)

    def test_unassigned_evidence_is_counted_not_dropped(self):
        cid = self._claim()
        ev = self._event()
        eid = self._evidence(cid, "bbc.co.uk")
        self._wire(ev, eid, "")          # 不指定 fact，fact_evidence 也为空
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.evidence_count, 1)
        self.assertEqual(m.event_publishers, 1, "未归属事实的证据仍要计入")
        self.assertIn("未归属", m.basis)


class T4_WriteAndRevoke(_Base):
    def test_write_is_idempotent(self):
        ev, _ = self._setup_multi()
        a = ES.write(self.fs, ev)
        b = ES.write(self.fs, ev)
        for k in ("evidence_count", "fact_count", "event_publishers",
                  "folded_publishers", "union_publishers", "raw_domains"):
            self.assertEqual(a[k], b[k], f"{k} 两次写不一致")
        n = self.fs.conn.execute(
            "SELECT COUNT(*) FROM event_support WHERE event_id=?", (ev,)
        ).fetchone()[0]
        self.assertEqual(n, 1)

    def test_revoke_lowers_metric(self):
        ev, ids = self._setup_multi()
        ES.write(self.fs, ev)
        self.assertEqual(ES.read(self.fs, ev)["event_publishers"], 2)
        link = EE.evidence_for_event(self.fs, ev)
        target = [l for l in link if l["evidence_id"] == ids[1]][0]
        EE.revoke(self.fs, target["link_id"], reason="同一篇稿", actor="a")
        ES.write(self.fs, ev)
        self.assertEqual(ES.read(self.fs, ev)["event_publishers"], 1)

    def test_detail_rows_allow_recompute(self):
        ev, _ = self._setup_multi()
        ES.write(self.fs, ev)
        rows = [dict(r) for r in self.fs.conn.execute(
            "SELECT * FROM event_support_detail WHERE event_id=?", (ev,))]
        pubs = {r["publisher"] for r in rows if not r["is_unknown"]}
        self.assertEqual(pubs, {"bbc", "gmg"},
                         "明细里必须能看出是哪两个发布方")

    def test_summary_separates_calibers(self):
        ev, _ = self._setup_multi()
        ES.write(self.fs, ev)
        s = ES.summary(self.fs)
        self.assertEqual(s["events"], 1)
        self.assertEqual(s["multi_source_strict"], 1)
        self.assertEqual(s["sum_event_publishers"], 2)
        self.assertIn("distribution_by_publishers", s)
        for k in ("sum_union_publishers", "events_with_union_inflation",
                  "events_with_domain_inflation"):
            self.assertIn(k, s)


class T5_FallbackAndCompare(_Base):
    def test_falls_back_to_claim_chain(self):
        cid = self._claim()
        ev = self._event()
        eid = self._evidence(cid, "bbc.co.uk")
        self.fs.conn.execute(
            "INSERT INTO event_claims (event_id,claim_id) VALUES (?,?)", (ev, cid))
        self.fs.conn.commit()
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.evidence_count, 1)
        self.assertIn("FROM_CLAIM", m.basis)

    def test_empty_event(self):
        ev = self._event(9)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.evidence_count, 0)
        self.assertEqual(m.event_publishers, 0)
        self.assertFalse(m.is_multi_source)

    def test_compare_with_p14(self):
        ev, _ = self._setup_multi()
        ES.write(self.fs, ev)
        self.fs.conn.execute(
            "UPDATE events SET independent_groups=1 WHERE event_id=?", (ev,))
        self.fs.conn.commit()
        rep = ES.compare_with_p14(self.fs)
        self.assertEqual(rep["compared"], 1)
        self.assertEqual(rep["diff"], 1)
        self.assertEqual(rep["detail"][0]["p14"], 1)
        self.assertEqual(rep["detail"][0]["p15"], 2)


class T6_Contract(_Base):
    def test_metric_definitions_cover_all_fields(self):
        for f in ("evidence_count", "fact_count", "single_fact_publishers",
                  "event_publishers", "folded_publishers", "union_publishers",
                  "raw_domains"):
            self.assertIn(f, C.METRIC_DEFINITIONS)
            self.assertIn(f, C.IndependenceMetrics.__dataclass_fields__)

    def test_metrics_payload_passes_contract(self):
        m = C.IndependenceMetrics(event_id="evt_00000000001",
                                  evidence_count=1, fact_count=1,
                                  event_publishers=1)
        got = C.validate_payload("support.metrics", m.as_dict())
        self.assertEqual(got["event_id"], "evt_00000000001")


class T9_FactConflictIsReallyConflict(_Base):
    """`fact_conflict` 必须真的是"冲突"，不能拿"含多个事实"冒充。

    回归用例：旧实现写的是 `fact_conflict = len(by_fact) > 1`，
    于是"签约/体检/官宣三个事实"这种正常粒度区分也被标成冲突。
    真实库表现为 fact_conflict_events=7，而 fact_conflicts 表里只有 2 对。
    字段名与语义不符，下游按"冲突数"读会读出一个"事实数"。
    """

    def _multi_fact_event(self):
        """一个事件挂 2 个事实，每个事实 1 家来源，事实之间**不冲突**。"""
        cid = self._claim()
        ev = self._event()
        out = []
        for suffix, dom in (("a", "bbc.co.uk"), ("b", "theguardian.com")):
            f = self._fact(suffix)
            eid = self._evidence(cid, dom, title=f"distinct story {suffix}")
            self.fs.link_evidence(f.fact_id, eid)
            self._wire(ev, eid, f.fact_id)
            out.append(f)
        return ev, out

    def test_multi_fact_event_is_not_conflict(self):
        ev, facts = self._multi_fact_event()
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.fact_count, 2)          # 确实是多事实
        self.assertFalse(bool(m.fact_conflict))    # 但不是冲突

    def test_recorded_conflict_is_counted(self):
        ev, facts = self._multi_fact_event()
        got = self.fs.record_conflict(facts[0].fact_id, facts[1].fact_id,
                                      kind="NUMBER", detail="转会费 4500 vs 5200")
        self.assertIsNotNone(got)
        m = ES.compute(self.fs, ev)
        self.assertEqual(m.fact_conflict, 1)
        self.assertIn("互斥事实", m.basis)

    def test_single_fact_event_has_no_conflict(self):
        cid = self._claim()
        ev = self._event()
        f = self._fact("a")
        eid = self._evidence(cid, "bbc.co.uk")
        self.fs.link_evidence(f.fact_id, eid)
        self._wire(ev, eid, f.fact_id)
        self.assertFalse(bool(ES.compute(self.fs, ev).fact_conflict))


if __name__ == "__main__":
    unittest.main()
