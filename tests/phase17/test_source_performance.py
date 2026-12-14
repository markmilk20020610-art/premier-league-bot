"""来源表现库单元测试（PHASE-17）。

重点验证：跨 Fact 的来源数不得相加、事件去重、纠错率可复算。
"""
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import source_performance as SP  # noqa: E402


class SourcePerformanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = sqlite3.connect(os.path.join(self.tmp.name, "perf.db"))
        self.conn.row_factory = sqlite3.Row
        self.perf = SP.SourcePerformance(self.conn)
        self.perf.ensure_schema()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _source(self, details, multi=None):
        """details: [(event_id,fact_id,publisher,domains,is_unknown)]"""
        p = os.path.join(self.tmp.name, "source.db")
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE event_support_detail (event_id TEXT,fact_id TEXT,"
                  "publisher TEXT,domains TEXT,is_unknown INTEGER)")
        c.executemany("INSERT INTO event_support_detail VALUES (?,?,?,?,?)",
                      details)
        c.execute("CREATE TABLE event_support (event_id TEXT,is_multi_source INTEGER)")
        events = sorted({d[0] for d in details})
        for e in events:
            c.execute("INSERT INTO event_support VALUES (?,?)",
                      (e, int((multi or {}).get(e, 0))))
        c.commit(); c.close()
        return p

    def test_01_rebuild_counts_rows_not_sources(self):
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "dmg", "dailymail.com", 0),
            ("evt_000000000001", "fct_000000000002", "dmg", "dailymail.com", 0),
            ("evt_000000000001", "fct_000000000003", "dmg", "dailymail.com", 0),
        ])
        rep = self.perf.rebuild(src)
        self.assertEqual(rep["event_pairs"], 1)
        p = self.perf.summary("dmg")[0]
        self.assertEqual(p["raw_rows"], 3)
        self.assertEqual(p["event_pairs"], 1)
        self.assertEqual(p["distinct_events"], 1)
        self.assertEqual(p["distinct_facts"], 3)

    def test_02_no_cross_fact_source_addition(self):
        # 两个事件各由一家报道：union 是 2 家，但任何单一事件都只有 1 家。
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "dmg", "dailymail.com", 0),
            ("evt_000000000002", "fct_000000000002", "bbc", "bbc.co.uk", 0),
        ], multi={"evt_000000000001": 1, "evt_000000000002": 1})
        self.perf.rebuild(src)
        dmg = self.perf.summary("dmg")[0]
        bbc = self.perf.summary("bbc")[0]
        self.assertEqual(dmg["distinct_events"], 1)
        self.assertEqual(bbc["distinct_events"], 1)
        self.assertEqual(self.perf.conn.execute(
            "SELECT COUNT(*) FROM src_perf_event").fetchone()[0], 2)
        # 每家都只覆盖 1 个事件，不能因为 union=2 就说某家有 2 个
        self.assertEqual(dmg["event_pairs"], 1)

    def test_03_multi_source_events_are_event_counts(self):
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "bbc", "bbc.co.uk", 0),
            ("evt_000000000001", "fct_000000000002", "dmg", "dailymail.com", 0),
            ("evt_000000000002", "fct_000000000003", "bbc", "bbc.co.uk", 0),
        ], multi={"evt_000000000001": 1, "evt_000000000002": 0})
        self.perf.rebuild(src)
        bbc = self.perf.summary("bbc")[0]
        self.assertEqual(bbc["multi_source_events"], 1)
        self.assertEqual(bbc["distinct_events"], 2)

    def test_04_unknown_rows_are_not_silently_independent(self):
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "UNKNOWN", "foo.example", 1),
        ], multi={"evt_000000000001": 1})
        self.perf.rebuild(src)
        p = self.perf.summary("UNKNOWN")[0]
        self.assertEqual(p["unknown_rows"], 1)
        self.assertEqual(p["multi_source_events"], 1)  # 参与过，但不宣称独立
        self.assertEqual(p["org"], "UNKNOWN")

    def test_05_rebuild_is_idempotent(self):
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "bbc", "bbc.co.uk", 0),
        ])
        a = self.perf.rebuild(src)
        b = self.perf.rebuild(src)
        self.assertEqual(a["event_pairs"], b["event_pairs"])
        self.assertEqual(len(self.perf.summary()), 1)
        self.assertEqual(len(self.perf.by_event()), 1)

    def test_06_correction_rate_is_recomputable(self):
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "bbc", "bbc.co.uk", 0),
            ("evt_000000000002", "fct_000000000002", "bbc", "bbc.co.uk", 0),
            ("evt_000000000003", "fct_000000000003", "bbc", "bbc.co.uk", 0),
            ("evt_000000000004", "fct_000000000004", "bbc", "bbc.co.uk", 0),
        ])
        for i in range(2):
            self.perf.record_correction(f"cor_{i:03d}", "bbc", "FACT_RETRACTED")
        self.perf.rebuild(src)
        p = self.perf.summary("bbc")[0]
        self.assertEqual(p["correction_rows"], 2)
        self.assertEqual(p["raw_rows"], 4)
        self.assertAlmostEqual(p["correction_rate"], 0.5)

    def test_07_correction_record_is_idempotent(self):
        self.perf.record_correction("cor_001", "bbc", "FACT_RETRACTED")
        self.perf.record_correction("cor_001", "bbc", "FACT_RETRACTED")
        self.assertEqual(self.perf.stats()["corrections"], 1)

    def test_08_propagation_needs_reason(self):
        with self.assertRaises(SP.SourcePerformanceError):
            self.perf.record_propagation("evt_000000000001", "dmg", "REPRINT")

    def test_09_propagation_vocabulary(self):
        with self.assertRaises(SP.SourcePerformanceError):
            self.perf.record_propagation("evt_000000000001", "dmg", "MAYBE",
                                         reason="x")

    def test_10_reprint_rows_aggregated(self):
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "reach", "mirror.co.uk", 0),
        ])
        self.perf.record_propagation("evt_000000000001", "reach", "REPRINT",
                                     origin_publisher="dmg", reason="正文 8-gram 重合 12")
        self.perf.record_propagation("evt_000000000001", "reach", "REPRINT",
                                     origin_publisher="dmg", reason="重复登记")
        self.perf.rebuild(src)
        self.assertEqual(self.perf.summary("reach")[0]["reprint_rows"], 1)

    def test_11_verify_ok(self):
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "bbc", "bbc.co.uk", 0),
        ])
        self.perf.rebuild(src)
        v = self.perf.verify()
        self.assertTrue(v["ok"], v["problems"])

    def test_12_tampered_event_pairs_detected(self):
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "bbc", "bbc.co.uk", 0),
            ("evt_000000000001", "fct_000000000002", "bbc", "bbc.co.uk", 0),
        ])
        self.perf.rebuild(src)
        self.conn.execute("UPDATE src_perf_publisher SET event_pairs=2 "
                          "WHERE publisher_id='bbc'")
        v = self.perf.verify()
        self.assertFalse(v["ok"])
        self.assertFalse(v["checks"]["event_pairs_deduplicated"])

    def test_13_summary_and_by_event_filters(self):
        src = self._source([
            ("evt_000000000001", "fct_000000000001", "bbc", "bbc.co.uk", 0),
            ("evt_000000000002", "fct_000000000002", "dmg", "dailymail.com", 0),
        ])
        self.perf.rebuild(src)
        self.assertEqual(len(self.perf.summary("bbc")), 1)
        self.assertEqual(len(self.perf.by_event("evt_000000000001")), 1)

    def test_14_stats_missing_schema(self):
        c = sqlite3.connect(os.path.join(self.tmp.name, "empty.db"))
        perf = SP.SourcePerformance(c)
        self.assertEqual(perf.stats()["table"], "MISSING")
        c.close()

    def test_15_source_without_required_tables_rejected(self):
        p = os.path.join(self.tmp.name, "bad.db")
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE something (x TEXT)")
        c.commit(); c.close()
        with self.assertRaises(SP.SourcePerformanceError):
            self.perf.rebuild(p)

    def test_16_empty_details_produces_no_publishers(self):
        src = self._source([])
        rep = self.perf.rebuild(src)
        self.assertEqual(rep["event_pairs"], 0)
        self.assertEqual(self.perf.summary(), [])


if __name__ == "__main__":
    unittest.main()
