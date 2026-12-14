"""纠错与撤回日志单元测试（PHASE-17）。

验证只追加、哈希链、版本映射解析、模板不可省字段、历史汇聚幂等。
"""
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import correction_log as CL  # noqa: E402


class CorrectionLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = sqlite3.connect(os.path.join(self.tmp.name, "corr.db"))
        self.conn.row_factory = sqlite3.Row
        self.log = CL.CorrectionLog(self.conn)
        self.log.ensure_schema()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _propose(self, **kw):
        kw.setdefault("target_kind", CL.TARGET_FACT)
        kw.setdefault("target_id", "fct_000000000001")
        kw.setdefault("action", CL.A_CORRECT)
        kw.setdefault("reason", "新证据推翻")
        kw.setdefault("at", "2026-01-01T00:00:00Z")
        return self.log.propose(**kw)

    def _source(self, table, rows):
        p = os.path.join(self.tmp.name, "src.db")
        c = sqlite3.connect(p)
        if table == "fact_history":
            c.execute("CREATE TABLE fact_history (history_id TEXT,fact_id TEXT,"
                      "action TEXT,action_at TEXT,actor TEXT,reason TEXT,note TEXT,"
                      "payload TEXT,prev_hash TEXT,record_hash TEXT,seq INTEGER)")
            for i, (fid, action, payload) in enumerate(rows):
                c.execute("INSERT INTO fact_history VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (f"fhi_{i:012d}", fid, action,
                           "2026-01-02T00:00:00Z", "ops", "依据源记录", "",
                           payload, "", "", i + 1))
        else:
            c.execute("CREATE TABLE candidate_history (record_id TEXT,candidate_id TEXT,"
                      "seq INTEGER,action TEXT,actor TEXT,action_at TEXT,"
                      "reason TEXT,payload TEXT)")
            for i, (cid, action) in enumerate(rows):
                c.execute("INSERT INTO candidate_history VALUES (?,?,?,?,?,?,?,?)",
                          (f"rec_{i:012d}", cid, i + 1, action, "desk",
                           "2026-01-03T00:00:00Z", "撤回批准", "{}"))
        c.commit(); c.close()
        return p

    def test_01_propose_appends_proposed(self):
        r = self._propose()
        self.assertEqual(r["status"], CL.PROPOSED)
        self.assertEqual(r["seq"], 1)
        self.assertEqual(len(self.log.history(r["correction_id"])), 1)

    def test_02_propose_is_idempotent(self):
        a = self._propose()
        b = self._propose()
        self.assertEqual(a["correction_id"], b["correction_id"])
        self.assertEqual(self.log.stats()["records"], 1)

    def test_03_reason_is_required(self):
        with self.assertRaises(CL.CorrectionLogError):
            self.log.propose(CL.TARGET_FACT, "fct_000000000001", CL.A_CORRECT,
                             reason="")

    def test_04_target_and_action_vocabulary(self):
        with self.assertRaises(CL.CorrectionLogError):
            self.log.propose("ALIEN", "x", CL.A_CORRECT, reason="x")
        with self.assertRaises(CL.CorrectionLogError):
            self.log.propose(CL.TARGET_FACT, "x", "MAYBE", reason="x")

    def test_05_advance_appends_never_overwrites(self):
        p = self._propose()
        cid = p["correction_id"]
        self.log.advance(cid, CL.APPROVED, actor="editor")
        self.log.advance(cid, CL.APPLIED, reason="三端已更正", actor="editor")
        hs = self.log.history(cid)
        self.assertEqual([h["status"] for h in hs],
                         [CL.PROPOSED, CL.APPROVED, CL.APPLIED])
        self.assertEqual(hs[0]["status"], CL.PROPOSED)  # 原行未变
        self.assertEqual(self.log.current(cid)["status"], CL.APPLIED)

    def test_06_illegal_advance_rejected(self):
        cid = self._propose()["correction_id"]
        with self.assertRaises(CL.CorrectionLogError):
            self.log.advance(cid, CL.APPLIED)

    def test_07_terminal_is_final(self):
        cid = self._propose()["correction_id"]
        self.log.advance(cid, CL.REJECTED, reason="证据不足")
        with self.assertRaises(CL.CorrectionLogError):
            self.log.advance(cid, CL.APPROVED)

    def test_08_terminal_needs_reason(self):
        cid = self._propose()["correction_id"]
        self.log.advance(cid, CL.APPROVED)
        with self.assertRaises(CL.CorrectionLogError):
            self.log.advance(cid, CL.APPLIED, reason="")

    def test_09_hash_chain_verifies(self):
        cid = self._propose()["correction_id"]
        self.log.advance(cid, CL.APPROVED)
        self.log.advance(cid, CL.APPLIED, reason="ok")
        v = self.log.verify()
        self.assertTrue(v["ok"], v["problems"])

    def test_10_tamper_detected(self):
        cid = self._propose()["correction_id"]
        self.conn.execute("UPDATE correction_log SET reason='篡改' "
                          "WHERE correction_id=? AND seq=1", (cid,))
        v = self.log.verify()
        self.assertFalse(v["ok"])
        self.assertFalse(v["checks"]["hash_chain"])

    def test_11_version_mapping_multihop(self):
        cid = self._propose()["correction_id"]
        self.log.map_version("v1", "v2", cid)
        self.log.map_version("v2", "v3", cid)
        self.assertEqual(self.log.resolve("v1"), "v3")
        self.assertEqual(self.log.resolve("v3"), "v3")

    def test_12_version_cycle_detected(self):
        cid = self._propose()["correction_id"]
        self.log.map_version("v1", "v2", cid)
        self.log.map_version("v2", "v1", cid)
        with self.assertRaises(CL.CorrectionLogError):
            self.log.resolve("v1")
        self.assertFalse(self.log.verify()["checks"]["version_map_acyclic"])

    def test_13_version_map_cannot_point_to_self(self):
        cid = self._propose()["correction_id"]
        with self.assertRaises(CL.CorrectionLogError):
            self.log.map_version("v1", "v1", cid)

    def test_14_templates_and_render_guard(self):
        self.assertEqual(len(self.log.templates()), 6)
        self.assertEqual(len(self.log.templates("telegram")), 2)
        t = self.log.render(
            "tpl_tg_retract", subject="转会消息", reason="原报道被证伪",
            old_ref="https://example.com/a", at="2026-01-01T00:00:00Z",
            actor="desk")
        self.assertIn("撤回", t)
        self.assertIn("example.com", t)
        with self.assertRaises(CL.CorrectionLogError):
            self.log.render("tpl_tg_retract", subject="x")  # 缺字段拒绝

    def test_15_ingest_fact_history(self):
        p = self._source("fact_history", [
            ("fct_000000000001", "RETRACT", '{"old":"假消息","new":"已撤回"}'),
            ("fct_000000000002", "CORRECT", '{"old":"旧值","new":"新值"}'),
        ])
        rep = self.log.ingest_from_fact_history(p)
        self.assertEqual(rep["read"], 2)
        self.assertEqual(rep["added"], 2)
        rows = self.log.records(target_kind=CL.TARGET_FACT)
        self.assertEqual(len(rows), 2)
        self.assertTrue(any(r["action"] == CL.A_RETRACT for r in rows))

    def test_16_ingest_is_idempotent(self):
        p = self._source("fact_history", [
            ("fct_000000000001", "RETRACT", "{}"),
        ])
        self.log.ingest_from_fact_history(p)
        rep = self.log.ingest_from_fact_history(p)
        self.assertEqual(rep["added"], 0)
        self.assertEqual(rep["skipped"], 1)
        self.assertEqual(self.log.stats()["records"], 1)

    def test_17_ingest_candidate_history(self):
        p = self._source("candidate_history", [
            ("ent_000000000001", "APPROVAL_REVOKED"),
        ])
        rep = self.log.ingest_from_candidate_history(p)
        self.assertEqual(rep["added"], 1)
        r = self.log.records(target_kind=CL.TARGET_CANDIDATE)[0]
        self.assertEqual(r["action"], CL.A_REVERSE)

    def test_18_stats_and_filters(self):
        self._propose(target_id="fct_000000000001")
        self._propose(target_id="fct_000000000002", reason="另一个")
        s = self.log.stats()
        self.assertEqual(s["corrections"], 2)
        self.assertEqual(s["templates"], 6)
        self.assertEqual(len(self.log.records(status=CL.PROPOSED)), 2)
        c = sqlite3.connect(os.path.join(self.tmp.name, "none.db"))
        self.assertEqual(CL.CorrectionLog(c).stats()["table"], "MISSING")
        c.close()


if __name__ == "__main__":
    unittest.main()
