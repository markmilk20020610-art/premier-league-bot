"""LINE D / 兼容层与重复写入检测测试（PHASE-15）。"""

import json
import os
import shutil
import tempfile
import unittest

import compat_p14 as CP
import contracts as C
import event_evidence as EE
import event_support_store as ES
import fact_store as FS


class _Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_cp_")
        self.fs = FS.open_with_facts(os.path.join(self.dir, "t.db"))
        self.S = self.fs.intel
        EE.ensure_schema(self.fs)
        ES.ensure_schema(self.fs)
        self._n = 0

    def tearDown(self):
        try:
            self.fs.close()
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)

    def _claim(self, key="leicester#OTHER"):
        return self.S.upsert_claim(claim_key=key, claim_text="t",
                                   predicate="OTHER", subject_key="leicester")

    def _evidence(self, cid, dom="bbc.co.uk", title=None):
        self._n += 1
        sid = self.S.upsert_source(dom)
        raw = self.S.upsert_raw_item(
            sid, url=f"https://{dom}/c{self._n}",
            title=title or f"Leicester story {self._n}",
            published_at="2026-11-18T10:00:00Z", content_hash=f"c{self._n}")
        return self.S.add_evidence(cid, stance="SUPPORTS", source_id=sid,
                                   raw_id=raw, independence_group=dom, quote="")

    def _fact(self, suffix="a", text="Leicester part ways with BC Game"):
        f, _ = self.fs.create_fact(
            subject_key="leicester", predicate="OTHER", fact_text=text,
            basis="t", fact_key=f"leicester#OTHER@{suffix}")
        return f


class T1_UnifiedView(_Base):
    def test_consistent_when_p15_has_link(self):
        cid = self._claim()
        eid = self._evidence(cid)
        f = self._fact()
        self.fs.link_evidence(f.fact_id, eid)
        self.S.annotate_evidence(eid, fact_id="fct_000000000001")
        v = CP.unified_fact_view(self.fs, eid)
        self.assertTrue(v["consistent"])
        self.assertEqual(v["p15_facts"], [f.fact_id])
        self.assertEqual(v["p14_format"], "CANONICAL")

    def test_p14_only_is_reported(self):
        cid = self._claim()
        eid = self._evidence(cid)
        self.S.annotate_evidence(eid, fact_id="fct_000000000001")
        v = CP.unified_fact_view(self.fs, eid)
        self.assertFalse(v["consistent"], "P14 有派生事实但 P15 无关联，必须报")
        self.assertIn("未建立关联", v["note"])

    def test_one_evidence_many_facts_is_flagged(self):
        cid = self._claim()
        eid = self._evidence(cid)
        for s in ("a", "b"):
            self.fs.link_evidence(self._fact(s).fact_id, eid)
        v = CP.unified_fact_view(self.fs, eid)
        self.assertEqual(len(v["p15_facts"]), 2)
        self.assertFalse(v["consistent"])
        self.assertIn("一证多事", v["note"])

    def test_missing_evidence(self):
        v = CP.unified_fact_view(self.fs, "evd_000000000000")
        self.assertFalse(v["exists"])


class T2_SideBySide(_Base):
    def _setup_event(self):
        cid = self._claim()
        ev = "evt_00000000001"
        self.S.upsert_event(event_id=ev, title="E")
        self.fs.conn.execute(
            "INSERT INTO event_claims (event_id,claim_id) VALUES (?,?)", (ev, cid))
        f = self._fact()
        ids = []
        for dom in ("bbc.co.uk", "theguardian.com"):
            eid = self._evidence(cid, dom, title=f"Leicester {dom} report")
            self.fs.link_evidence(f.fact_id, eid)
            EE.link(self.fs, ev, eid, fact_id=f.fact_id, basis=EE.B_DIRECT)
            ids.append(eid)
        self.fs.conn.commit()
        return ev, ids

    def test_legacy_and_modern_both_run(self):
        ev, _ = self._setup_event()
        old = CP.legacy_query(self.fs, ev)
        new = CP.new_query(self.fs, ev)
        self.assertIn("org_count", old)
        self.assertGreaterEqual(old["evidence"], 2)
        self.assertEqual(new["event_publishers"], 2)
        self.assertEqual(new["evidence_count"], 2)

    def test_side_by_side_reports_diff(self):
        ev, _ = self._setup_event()
        rep = CP.side_by_side(self.fs, ev)
        self.assertIn("legacy", rep)
        self.assertIn("modern", rep)
        self.assertIsInstance(rep["same"], bool)
        self.assertEqual(rep["event_id"], ev)

    def test_side_by_side_can_write(self):
        ev, _ = self._setup_event()
        CP.side_by_side(self.fs, ev, write=True)
        self.assertIsNotNone(ES.read(self.fs, ev))

    def test_legacy_query_on_empty_event(self):
        self.S.upsert_event(event_id="evt_00000000099", title="empty")
        got = CP.legacy_query(self.fs, "evt_00000000099")
        self.assertEqual(got["evidence"], 0)


class T3_DuplicateDetection(_Base):
    def test_clean_db_has_no_problems(self):
        cid = self._claim()
        eid = self._evidence(cid)
        f = self._fact()
        self.fs.link_evidence(f.fact_id, eid)
        self.S.annotate_evidence(eid, fact_id="fct_000000000001")
        rep = CP.detect_duplicate_writes(self.fs)
        self.assertTrue(rep["ok"], rep["problems"])

    def test_detects_same_text_two_facts(self):
        self._fact("a", text="Leicester part ways with BC Game")
        self._fact("b", text="Leicester part ways with BC Game")
        rep = CP.detect_duplicate_writes(self.fs)
        kinds = [p["kind"] for p in rep["problems"]]
        self.assertIn("DUPLICATE_FACT_BY_TEXT", kinds,
                      "同内容的两个 ACTIVE 事实会让多源统计翻倍")

    def test_detects_evidence_counted_twice(self):
        cid = self._claim()
        eid = self._evidence(cid)
        a = self._fact("a", text="same content here")
        b = self._fact("b", text="same content here")
        self.fs.link_evidence(a.fact_id, eid)
        self.fs.link_evidence(b.fact_id, eid)
        rep = CP.detect_duplicate_writes(self.fs)
        kinds = [p["kind"] for p in rep["problems"]]
        self.assertIn("EVIDENCE_COUNTED_TWICE", kinds)

    def test_detects_p14_p15_divergence(self):
        cid = self._claim()
        eid = self._evidence(cid)
        self.S.annotate_evidence(eid, fact_id="fct_000000000001")
        rep = CP.detect_duplicate_writes(self.fs)
        self.assertGreaterEqual(rep["inconsistent"], 1)
        kinds = [p["kind"] for p in rep["problems"]]
        self.assertIn("P14_P15_DIVERGED", kinds)

    def test_event_evidence_unique_index_present(self):
        rep = CP.detect_duplicate_writes(self.fs)
        self.assertNotIn("MISSING_UNIQUE_INDEX", [p["kind"] for p in rep["problems"]])


class T4_IdAudit(_Base):
    def test_audit_reports_legacy_events(self):
        cid = self._claim()
        self._evidence(cid)
        self.S.upsert_event(event_id="evt_a03c5d4870e", title="legacy id")
        rep = CP.id_format_audit(self.fs._conn)
        self.assertIn("events", rep)
        self.assertEqual(rep["events"].get("LEGACY"), 1)
        self.assertEqual(rep["claims"].get("CANONICAL"), 1)

    def test_legacy_samples(self):
        self.S.upsert_event(event_id="evt_a03c5d4870e", title="x")
        got = CP.legacy_id_samples(self.fs._conn, "events", "event_id")
        self.assertEqual(got, ["evt_a03c5d4870e"])

    def test_audit_skips_non_id_domain_column(self):
        self.S.upsert_source("bbc.co.uk")
        rep = CP.id_format_audit(self.fs._conn)
        self.assertIn("note", rep["sources"])


if __name__ == "__main__":
    unittest.main()
