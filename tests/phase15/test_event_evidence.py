"""LINE B / Evidence-Event 直连关联测试（PHASE-15）。"""

import os
import shutil
import tempfile
import unittest

import contracts as C
import event_evidence as EE
import fact_models as M
import fact_store as FS


class _Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_ee_")
        self.fs = FS.open_with_facts(os.path.join(self.dir, "t.db"))
        EE.ensure_schema(self.fs)
        self.S = self.fs.intel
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

    def _evidence(self, cid, dom="bbc.co.uk"):
        self._n += 1
        sid = self.S.upsert_source(dom)
        raw = self.S.upsert_raw_item(
            sid, url=f"https://{dom}/x{self._n}", title=f"title {self._n}",
            published_at="2026-11-18T10:00:00Z", content_hash=f"h{self._n}")
        return self.S.add_evidence(cid, stance="SUPPORTS", source_id=sid,
                                   raw_id=raw, independence_group=dom, quote="")

    def _event(self, eid=None):
        eid = eid or f"evt_{abs(hash(self._n + 1)) % 10**11:011x}"
        self.S.upsert_event(event_id=eid, title="Test event")
        return eid

    def _fact(self, suffix):
        f, _ = self.fs.create_fact(
            subject_key="leicester", predicate="OTHER",
            fact_text=f"fact {suffix}", basis="t",
            fact_key=f"leicester#OTHER@{suffix}")
        return f


class T1_Link(_Base):
    def test_link_creates_active_with_basis(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        got = EE.link(self.fs, ev, eid, basis=EE.B_DIRECT, linked_by="ops")
        self.assertTrue(got["created"])
        self.assertEqual(got["status"], EE.ST_ACTIVE)
        self.assertEqual(got["basis"], EE.B_DIRECT)
        self.assertTrue(got["linked_at"].endswith("Z"))
        C.validate_id(got["link_id"], "eel", strict=True)

    def test_link_is_idempotent(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        a = EE.link(self.fs, ev, eid)
        b = EE.link(self.fs, ev, eid)
        self.assertTrue(a["created"])
        self.assertFalse(b["created"])
        self.assertEqual(a["link_id"], b["link_id"])
        self.assertEqual(len(EE.evidence_for_event(self.fs, ev)), 1)

    def test_one_evidence_many_events(self):
        """DEV-EXT LINE B 要求 2：一条证据关联多个事件必须成立。"""
        cid = self._claim()
        eid = self._evidence(cid)
        events = [self._event() for _ in range(3)]
        # 保证 event_id 互不相同
        events = []
        for i in range(3):
            self._n += 1
            events.append(self._event(f"evt_{i:011x}"))
        for ev in events:
            EE.link(self.fs, ev, eid)
        self.assertEqual(len(EE.events_for_evidence(self.fs, eid)), 3)
        self.assertEqual(EE.stats(self.fs)["multi_event_evidence"], 1)

    def test_one_event_many_evidence(self):
        cid = self._claim()
        ev = self._event()
        ids = [self._evidence(cid, d) for d in
               ("bbc.co.uk", "theguardian.com", "skysports.com")]
        for eid in ids:
            EE.link(self.fs, ev, eid)
        self.assertEqual(len(EE.evidence_for_event(self.fs, ev)), 3)

    def test_link_carries_fact_id(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        f = self._fact("a")
        got = EE.link(self.fs, ev, eid, fact_id=f.fact_id)
        self.assertEqual(got["fact_id"], f.fact_id)

    def test_rejects_bad_basis_and_bad_id(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        with self.assertRaises(EE.EventEvidenceError):
            EE.link(self.fs, ev, eid, basis="WHATEVER")
        with self.assertRaises(ValueError):
            EE.link(self.fs, "not_an_event", eid)


class T2_Revoke(_Base):
    def test_revoke_hides_from_active_but_keeps_row(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        link = EE.link(self.fs, ev, eid)
        got = EE.revoke(self.fs, link["link_id"], reason="证据其实不支持",
                        actor="reviewer")
        self.assertTrue(got["changed"])
        self.assertEqual(got["status"], EE.ST_REVOKED)
        self.assertEqual(len(EE.evidence_for_event(self.fs, ev)), 0)
        self.assertEqual(len(EE.evidence_for_event(self.fs, ev,
                                                  include_revoked=True)), 1,
                         "撤销不得删除行")

    def test_revoke_records_reason_and_actor(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        link = EE.link(self.fs, ev, eid)
        EE.revoke(self.fs, link["link_id"], reason="不相关", actor="bob")
        row = EE.evidence_for_event(self.fs, ev, include_revoked=True)[0]
        self.assertEqual(row["revoke_reason"], "不相关")
        self.assertEqual(row["revoke_actor"], "bob")
        self.assertTrue(row["revoked_at"].endswith("Z"))
        acts = [h["action"] for h in EE.history_for(self.fs, link["link_id"])]
        self.assertEqual(acts, [EE.A_LINK, EE.A_REVOKE])

    def test_revoke_requires_reason_and_actor(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        link = EE.link(self.fs, ev, eid)
        with self.assertRaises(EE.EventEvidenceError):
            EE.revoke(self.fs, link["link_id"], reason="", actor="x")
        with self.assertRaises(EE.EventEvidenceError):
            EE.revoke(self.fs, link["link_id"], reason="r", actor="")

    def test_revoke_is_idempotent(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        link = EE.link(self.fs, ev, eid)
        EE.revoke(self.fs, link["link_id"], reason="r", actor="a")
        again = EE.revoke(self.fs, link["link_id"], reason="r", actor="a")
        self.assertFalse(again["changed"])
        self.assertEqual(len(EE.history_for(self.fs, link["link_id"])), 2)

    def test_can_relink_after_revoke_with_new_link_id(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        first = EE.link(self.fs, ev, eid)
        EE.revoke(self.fs, first["link_id"], reason="误撤", actor="a")
        second = EE.link(self.fs, ev, eid)
        self.assertTrue(second["created"])
        self.assertNotEqual(first["link_id"], second["link_id"],
                            "重新关联必须是新 link，旧撤销记录不得被覆盖")
        rows = EE.evidence_for_event(self.fs, ev, include_revoked=True)
        self.assertEqual(len(rows), 2)
        self.assertEqual(sorted(r["status"] for r in rows),
                         [EE.ST_ACTIVE, EE.ST_REVOKED])


class T3_Verify(_Base):
    def test_verify_clean(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        EE.link(self.fs, ev, eid)
        rep = EE.verify(self.fs)
        self.assertTrue(rep["ok"], rep["problems"])

    def test_verify_detects_missing_history(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        EE.link(self.fs, ev, eid)
        self.fs.conn.execute("DELETE FROM event_evidence_history")
        self.fs.conn.commit()
        rep = EE.verify(self.fs)
        self.assertFalse(rep["ok"])
        self.assertTrue(any("无历史记录" in p for p in rep["problems"]))

    def test_verify_detects_revoked_without_audit(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        link = EE.link(self.fs, ev, eid)
        self.fs.conn.execute(
            "UPDATE event_evidence SET status='REVOKED' WHERE link_id=?",
            (link["link_id"],))
        self.fs.conn.commit()
        rep = EE.verify(self.fs)
        self.assertFalse(rep["ok"])

    def test_verify_detects_dangling_evidence(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        EE.link(self.fs, ev, eid)
        self.fs.conn.execute("DELETE FROM evidence WHERE evidence_id=?", (eid,))
        self.fs.conn.commit()
        rep = EE.verify(self.fs)
        self.assertFalse(rep["ok"])
        self.assertTrue(any("悬空" in p for p in rep["problems"]))


class T4_FromClaims(_Base):
    def test_link_from_claims_backfills(self):
        cid = self._claim()
        ev = self._event()
        ids = [self._evidence(cid, d) for d in ("bbc.co.uk", "theguardian.com")]
        self.fs.conn.execute(
            "INSERT INTO event_claims (event_id,claim_id) VALUES (?,?)",
            (ev, cid))
        self.fs.conn.commit()
        rep = EE.link_from_claims(self.fs, ev)
        self.assertEqual(rep["added"], 2)
        self.assertEqual(len(EE.evidence_for_event(self.fs, ev)), 2)

    def test_link_from_claims_does_not_override_direct(self):
        cid = self._claim()
        ev = self._event()
        eid = self._evidence(cid)
        direct = EE.link(self.fs, ev, eid, basis=EE.B_DIRECT, linked_by="human")
        self.fs.conn.execute(
            "INSERT INTO event_claims (event_id,claim_id) VALUES (?,?)",
            (ev, cid))
        self.fs.conn.commit()
        EE.link_from_claims(self.fs, ev)
        rows = EE.evidence_for_event(self.fs, ev)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["basis"], EE.B_DIRECT,
                         "既有直连带人工依据，不能被推导结果冲掉")
        self.assertEqual(rows[0]["link_id"], direct["link_id"])


class T5_Stats(_Base):
    def test_stats_shape(self):
        cid = self._claim()
        eid = self._evidence(cid)
        ev = self._event()
        EE.link(self.fs, ev, eid)
        st = EE.stats(self.fs)
        for k in ("links", "active", "revoked", "history", "events_covered",
                  "evidence_covered", "multi_event_evidence"):
            self.assertIn(k, st)
        self.assertEqual(st["active"], 1)
        self.assertEqual(st["history"], 1)


if __name__ == "__main__":
    unittest.main()
