"""Event Registry 单元测试（PHASE-17）。

全部只写临时 SQLite 库；源库用 mode=ro 打开，不改任何既有库。
"""
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import event_registry as ER  # noqa: E402


class EventRegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = sqlite3.connect(os.path.join(self.tmp.name, "reg.db"))
        self.reg = ER.EventRegistry(self.conn)
        self.reg.ensure_schema()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _register(self, n=1, **kw):
        out = []
        for i in range(n):
            out.append(self.reg.register(
                f"evt_{i:012d}", f"事件 {i}", kw.get("event_type", "TRANSFER"),
                first_seen_at=kw.get("first_seen_at", "2026-01-01T00:00:00+08:00"),
                actor=kw.get("actor", "tester")))
        return out

    def _source_db(self, rows):
        p = os.path.join(self.tmp.name, "source.db")
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE events (event_id TEXT PRIMARY KEY,title TEXT,"
                  "event_type TEXT,first_seen_at TEXT,updated_at TEXT,payload TEXT)")
        for r in rows:
            c.execute("INSERT INTO events VALUES (?,?,?,?,?,?)",
                      (r[0], r[1], r[2], r[3], r[4], r[5] if len(r) > 5 else "{}"))
        c.commit(); c.close()
        return p

    # ------------------------------------------------------------- catalog
    def test_01_catalog_covers_observed_types(self):
        types = {r["event_type"] for r in self.reg.catalog()}
        self.assertTrue(set(ER.OBSERVED_IN_P15) <= types)
        self.assertEqual(len(types), len(ER.EVENT_TYPES))
        self.assertEqual({r["event_type"] for r in self.reg.catalog(
            production_only=True)}, set(ER.OBSERVED_IN_P15))

    def test_02_family_mapping(self):
        self.assertEqual(self.reg.family_of("DEPARTURE"), "CAREER_END")
        self.assertEqual(self.reg.family_of("RETIREMENT"), "CAREER_END")
        self.assertEqual(self.reg.family_of("MATCH_FIXING"), "INTEGRITY")
        self.assertEqual(self.reg.family_of("NOT_A_TYPE"), "")

    # ------------------------------------------------------------ register
    def test_03_register_is_idempotent(self):
        a = self.reg.register("evt_000000000001", "A", "TRANSFER")
        h1 = len(self.reg.history("evt_000000000001"))
        b = self.reg.register("evt_000000000001", "改过的标题", "MATCH")
        self.assertEqual(a["title"], b["title"])
        self.assertEqual(b["event_type"], "TRANSFER")
        self.assertEqual(len(self.reg.history("evt_000000000001")), h1)

    def test_04_rejects_unknown_type(self):
        with self.assertRaises(ER.EventRegistryError):
            self.reg.register("evt_000000000001", "A", "MADE_UP")

    def test_05_rejects_bad_status(self):
        with self.assertRaises(ER.EventRegistryError):
            self.reg.register("evt_000000000001", "A", "TRANSFER",
                              status="PROBABLY")

    def test_06_time_is_normalized_to_utc(self):
        r = self.reg.register("evt_000000000001", "A", "TRANSFER",
                              first_seen_at="2026-01-01T08:00:00+08:00")
        self.assertEqual(r["first_seen_at"], "2026-01-01T00:00:00Z")
        self.assertTrue(r["created_at"].endswith("Z"))

    # ---------------------------------------------------------- transition
    def test_07_transition_appends_history(self):
        self._register()
        got = self.reg.transition("evt_000000000000", ER.CONFIRMED,
                                  reason="两家独立来源", actor="desk")
        self.assertEqual(got["status"], ER.CONFIRMED)
        hs = self.reg.history("evt_000000000000")
        self.assertEqual([h["action"] for h in hs],
                         [ER.A_REGISTER, ER.A_TRANSITION])
        self.assertEqual(hs[1]["old_status"], ER.DISCOVERED)
        self.assertEqual(hs[1]["new_status"], ER.CONFIRMED)
        self.assertEqual(hs[1]["actor"], "desk")

    def test_08_illegal_transition_is_atomic(self):
        self._register()
        before = len(self.reg.history("evt_000000000000"))
        with self.assertRaises(ER.EventRegistryError):
            self.reg.transition("evt_000000000000", ER.RETRACTED, reason="x")
        self.assertEqual(len(self.reg.history("evt_000000000000")), before)
        self.assertEqual(self.reg.get("evt_000000000000")["status"],
                         ER.DISCOVERED)

    def test_09_terminal_status_is_final(self):
        self._register()
        self.reg.transition("evt_000000000000", ER.ARCHIVED, reason="旧闻")
        with self.assertRaises(ER.EventRegistryError):
            self.reg.transition("evt_000000000000", ER.CONFIRMED, reason="复活")

    def test_10_transition_requires_reason(self):
        self._register()
        with self.assertRaises(ER.EventRegistryError):
            self.reg.transition("evt_000000000000", ER.CONFIRMED)

    def test_11_disputed_can_be_reconfirmed(self):
        self._register()
        self.reg.transition("evt_000000000000", ER.DISPUTED, reason="被质疑")
        got = self.reg.transition("evt_000000000000", ER.CONFIRMED,
                                  reason="原始证据恢复")
        self.assertEqual(got["status"], ER.CONFIRMED)
        self.assertEqual(len(self.reg.history("evt_000000000000")), 3)

    # --------------------------------------------------------------- verify
    def test_12_hash_chain_verifies(self):
        self._register(2)
        self.reg.transition("evt_000000000000", ER.DISPUTED, reason="x")
        self.reg.transition("evt_000000000000", ER.ARCHIVED, reason="y")
        v = self.reg.verify()
        self.assertTrue(v["ok"], v["problems"])
        self.assertTrue(all(v["checks"].values()))

    def test_13_tamper_is_detected(self):
        self._register()
        self.reg.transition("evt_000000000000", ER.CONFIRMED, reason="x")
        self.conn.execute("UPDATE event_registry_history SET reason='篡改' "
                          "WHERE event_id='evt_000000000000' AND seq=2")
        v = self.reg.verify()
        self.assertFalse(v["ok"])
        self.assertFalse(v["checks"]["hash_chain"])

    # --------------------------------------------------------------- import
    def test_14_import_from_readonly_source(self):
        p = self._source_db([
            ("evt_000000000001", "转会 A", "TRANSFER", "2026-01-01T00:00:00Z", ""),
            ("evt_000000000002", "纪律 B", "DISCIPLINE", "2026-01-02T00:00:00Z", ""),
        ])
        rep = self.reg.import_from(p, source_label="unit-fixture")
        self.assertEqual(rep["read"], 2)
        self.assertEqual(rep["added"], 2)
        self.assertEqual(rep["unknown_type"], 0)
        self.assertEqual(len(self.reg.records()), 2)

    def test_15_import_is_idempotent(self):
        p = self._source_db([
            ("evt_000000000001", "转会 A", "TRANSFER", "2026-01-01T00:00:00Z", ""),
        ])
        self.reg.import_from(p)
        rep = self.reg.import_from(p)
        self.assertEqual(rep["added"], 0)
        self.assertEqual(rep["skipped"], 1)
        self.assertEqual(len(self.reg.history("evt_000000000001")), 1)

    def test_16_unknown_type_import_is_flagged_not_silent(self):
        p = self._source_db([
            ("evt_000000000001", "怪类型", "ALIEN", "2026-01-01T00:00:00Z", ""),
        ])
        rep = self.reg.import_from(p)
        self.assertEqual(rep["unknown_type"], 1)
        self.assertTrue(rep["problems"])
        rec = self.reg.get("evt_000000000001")
        self.assertEqual(rec["payload"]["imported_event_type"], "ALIEN")
        self.assertTrue(rec["family"])

    def test_17_filters_and_stats(self):
        self._register(3)
        self.reg.transition("evt_000000000000", ER.ARCHIVED, reason="x")
        self.assertEqual(len(self.reg.records(status=ER.ARCHIVED)), 1)
        self.assertEqual(len(self.reg.records(family="CAREER_END")), 0)
        s = self.reg.stats()
        self.assertEqual(s["events"], 3)
        self.assertEqual(s["history"], 4)
        self.assertEqual(s["types"], len(ER.EVENT_TYPES))

    def test_18_stats_without_schema(self):
        c = sqlite3.connect(os.path.join(self.tmp.name, "empty.db"))
        reg = ER.EventRegistry(c)
        self.assertEqual(reg.stats()["table"], "MISSING")
        c.close()


if __name__ == "__main__":
    unittest.main()
