"""FIO 下一模块：Signal 有效性实验室测试。

只写隔离 SQLite 库，不改生产模块、不改 schema.py。
"""
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import signal_lab as L  # noqa: E402


class SignalLabTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "lab.db")
        self.conn = sqlite3.connect(self.db)
        self.conn.row_factory = sqlite3.Row
        L.ensure_schema(self.conn)
        self.sd = L.define(
            self.conn, name="独立记者爆料", mechanism="署名记者首次披露",
            event_type="TRANSFER", direction="POSITIVE", strength_scale="[-1,1]",
            dependency_group="independent-reporter", observation_rule="正文署名 + 原始链接")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _seed(self, *, tag, count, on, hits_on, observed_at,
              as_of="2026-01-20T00:00:00Z"):
        for i in range(count):
            is_on = i < on
            hit = (i < hits_on) if is_on else False
            eid = f"evt_{tag}_{i:02d}"
            L.observe(self.conn, signal_id=self.sd["signal_id"], subject=f"{tag}-{i}",
                      event_id=eid, observed_at=observed_at,
                      as_of=as_of, value=0.9 if is_on else 0.0,
                      strength=0.9 if is_on else 0.3)
            L.record_outcome(self.conn, event_id=eid,
                             outcome="HIT" if hit else "MISS",
                             outcome_time="2026-01-15T00:00:00Z",
                             recorded_at="2026-01-18T00:00:00Z", source="test")

    def test_01_define_is_idempotent(self):
        again = L.define(
            self.conn, name="独立记者爆料", mechanism="署名记者首次披露",
            event_type="TRANSFER", direction="POSITIVE", strength_scale="[-1,1]",
            dependency_group="independent-reporter", observation_rule="正文署名 + 原始链接")
        self.assertEqual(again["signal_id"], self.sd["signal_id"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM sig_lab_definitions").fetchone()[0], 1)

    def test_02_define_rejects_missing_fields_and_bad_direction(self):
        with self.assertRaises(L.SignalLabError):
            L.define(self.conn, name="x", mechanism="", event_type="T",
                     direction="POSITIVE", strength_scale="s",
                     dependency_group="g", observation_rule="r")
        with self.assertRaises(L.SignalLabError):
            L.define(self.conn, name="y", mechanism="m", event_type="T",
                     direction="UP", strength_scale="s",
                     dependency_group="g", observation_rule="r")

    def test_03_observe_is_idempotent(self):
        kw = dict(signal_id=self.sd["signal_id"], subject="s1",
                  observed_at="2026-01-02T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                  value=0.8, strength=0.7)
        a = L.observe(self.conn, **kw)
        b = L.observe(self.conn, **kw)
        self.assertEqual(a["observation_id"], b["observation_id"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM sig_lab_observations").fetchone()[0], 1)

    def test_04_tristate_missing_never_becomes_empty_string(self):
        row = L.observe(self.conn, signal_id=self.sd["signal_id"], subject="m",
                        observed_at="2026-01-02T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                        status="MISSING")
        self.assertIsNone(row["value"])
        self.assertEqual(row["status"], "MISSING")
        with self.assertRaises(L.SignalLabError):
            L.observe(self.conn, signal_id=self.sd["signal_id"], subject="bad",
                      observed_at="2026-01-02T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                      status="OBSERVED")

    def test_05_observe_rejects_unknown_signal_and_future_as_of(self):
        with self.assertRaises(L.SignalLabError):
            L.observe(self.conn, signal_id="slb_nope", subject="s",
                      observed_at="2026-01-02T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                      value=0.5)
        with self.assertRaises(L.SignalLabError):
            L.observe(self.conn, signal_id=self.sd["signal_id"], subject="s",
                      observed_at="2026-01-02T00:00:00Z", as_of="2026-01-01T00:00:00Z",
                      value=0.5)

    def test_06_outcome_is_append_only(self):
        kw = dict(event_id="evt_x", outcome="HIT",
                  outcome_time="2026-01-15T00:00:00Z",
                  recorded_at="2026-01-18T00:00:00Z", source="official")
        a = L.record_outcome(self.conn, **kw)
        b = L.record_outcome(self.conn, **dict(kw, outcome="MISS"))
        self.assertEqual(a["outcome_id"], b["outcome_id"])
        self.assertEqual(b["outcome"], "HIT")
        with self.assertRaises(L.SignalLabError):
            L.record_outcome(self.conn, **dict(kw, event_id=""))

    def test_07_evaluate_computes_lift_and_split(self):
        self._seed(tag="tr", count=10, on=6, hits_on=5, observed_at="2026-01-02T00:00:00Z")
        self._seed(tag="te", count=4, on=3, hits_on=3, observed_at="2026-01-12T00:00:00Z")
        ev = L.evaluate(self.conn, signal_id=self.sd["signal_id"],
                        split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        self.assertEqual(ev["n_train"], 10)
        self.assertEqual(ev["n_test"], 4)
        self.assertAlmostEqual(ev["on_rate"], 5 / 6, places=6)
        self.assertAlmostEqual(ev["base_rate"], 5 / 10, places=6)
        self.assertAlmostEqual(ev["lift"], 5 / 6 - 5 / 10, places=6)
        self.assertAlmostEqual(ev["oos_lift"], 0.25, places=6)
        self.assertLess(ev["wilson_lower"], ev["on_rate"])

    def test_08_future_observation_is_excluded(self):
        self._seed(tag="ok", count=2, on=2, hits_on=2, observed_at="2026-01-02T00:00:00Z")
        L.observe(self.conn, signal_id=self.sd["signal_id"], subject="leak",
                  event_id="evt_leak", observed_at="2026-01-19T00:00:00Z",
                  as_of="2026-01-20T00:00:00Z", value=0.9, strength=0.9)
        L.record_outcome(self.conn, event_id="evt_leak", outcome="MISS",
                         outcome_time="2026-01-15T00:00:00Z",
                         recorded_at="2026-01-18T00:00:00Z", source="test")
        ev = L.evaluate(self.conn, signal_id=self.sd["signal_id"],
                        split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        self.assertEqual(ev["n_train"] + ev["n_test"], 2)
        self.assertAlmostEqual(ev["on_rate"], 1.0)

    def test_09_as_of_cutoff_is_respected(self):
        self._seed(tag="ok", count=2, on=2, hits_on=2, observed_at="2026-01-02T00:00:00Z",
                   as_of="2026-01-10T00:00:00Z")
        L.observe(self.conn, signal_id=self.sd["signal_id"], subject="future",
                  event_id="evt_future", observed_at="2026-01-19T00:00:00Z",
                  as_of="2026-01-20T00:00:00Z", value=0.9, strength=0.9)
        L.record_outcome(self.conn, event_id="evt_future", outcome="HIT",
                         outcome_time="2026-01-19T00:00:00Z",
                         recorded_at="2026-01-20T00:00:00Z", source="test")
        ev = L.evaluate(self.conn, signal_id=self.sd["signal_id"],
                        split_at="2026-01-10T00:00:00Z", as_of="2026-01-10T00:00:00Z")
        self.assertEqual(ev["n_train"] + ev["n_test"], 2)

    def test_10_evaluate_is_idempotent(self):
        self._seed(tag="a", count=2, on=1, hits_on=1, observed_at="2026-01-02T00:00:00Z")
        kw = dict(signal_id=self.sd["signal_id"], split_at="2026-01-10T00:00:00Z",
                  as_of="2026-01-20T00:00:00Z")
        self.assertEqual(L.evaluate(self.conn, **kw)["evaluation_id"],
                         L.evaluate(self.conn, **kw)["evaluation_id"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM sig_lab_evaluations").fetchone()[0], 1)

    def test_11_threshold_must_be_valid(self):
        with self.assertRaises(L.SignalLabError):
            L.evaluate(self.conn, signal_id=self.sd["signal_id"],
                       split_at="2026-01-10T00:00:00Z", threshold=0)

    def test_12_decide_include_when_both_periods_agree(self):
        self._seed(tag="tr", count=10, on=6, hits_on=5, observed_at="2026-01-02T00:00:00Z")
        self._seed(tag="te", count=4, on=3, hits_on=3, observed_at="2026-01-12T00:00:00Z")
        ev = L.evaluate(self.conn, signal_id=self.sd["signal_id"],
                        split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        d = L.decide(self.conn, signal_id=self.sd["signal_id"], evaluation_id=ev["evaluation_id"])
        self.assertEqual(d["verdict"], "INCLUDE")
        self.assertEqual(L.decide(self.conn, signal_id=self.sd["signal_id"],
                                  evaluation_id=ev["evaluation_id"])["decision_id"], d["decision_id"])

    def test_13_decide_exclude_when_oos_contradicts(self):
        self._seed(tag="tr", count=10, on=6, hits_on=5, observed_at="2026-01-02T00:00:00Z")
        self._seed(tag="te", count=4, on=3, hits_on=0, observed_at="2026-01-12T00:00:00Z")
        ev = L.evaluate(self.conn, signal_id=self.sd["signal_id"],
                        split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        d = L.decide(self.conn, signal_id=self.sd["signal_id"], evaluation_id=ev["evaluation_id"])
        self.assertEqual(d["verdict"], "EXCLUDE")

    def test_14_decide_need_more_data(self):
        self._seed(tag="tr", count=2, on=2, hits_on=2, observed_at="2026-01-02T00:00:00Z")
        self._seed(tag="te", count=1, on=1, hits_on=1, observed_at="2026-01-12T00:00:00Z")
        ev = L.evaluate(self.conn, signal_id=self.sd["signal_id"],
                        split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        d = L.decide(self.conn, signal_id=self.sd["signal_id"], evaluation_id=ev["evaluation_id"])
        self.assertEqual(d["verdict"], "NEED_MORE_DATA")

    def test_15_decide_exclude_high_missing_rate(self):
        self._seed(tag="tr", count=10, on=6, hits_on=5, observed_at="2026-01-02T00:00:00Z")
        self._seed(tag="te", count=4, on=3, hits_on=3, observed_at="2026-01-12T00:00:00Z")
        for i in range(6):
            L.observe(self.conn, signal_id=self.sd["signal_id"], subject=f"miss-{i}",
                      observed_at="2026-01-03T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                      status="MISSING")
        ev = L.evaluate(self.conn, signal_id=self.sd["signal_id"],
                        split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        d = L.decide(self.conn, signal_id=self.sd["signal_id"], evaluation_id=ev["evaluation_id"])
        self.assertEqual(d["verdict"], "EXCLUDE")
        self.assertIn("缺失", "".join(__import__("json").loads(d["reasons"])))

    def test_16_drift_detects_rate_change(self):
        for i in range(4):
            L.observe(self.conn, signal_id=self.sd["signal_id"], subject=f"b-{i}",
                      observed_at="2026-01-02T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                      value=0.8, strength=0.8)
        for i in range(4):
            L.observe(self.conn, signal_id=self.sd["signal_id"], subject=f"a-{i}",
                      observed_at="2026-01-12T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                      status="UNKNOWN")
        d = L.drift(self.conn, signal_id=self.sd["signal_id"],
                    split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        self.assertEqual(d["status"], "DRIFT_DETECTED")
        self.assertEqual(d["before_n"], 4)
        self.assertEqual(d["after_n"], 4)

    def test_17_drift_stable_when_rate_same(self):
        for day in ("2026-01-02T00:00:00Z", "2026-01-12T00:00:00Z"):
            L.observe(self.conn, signal_id=self.sd["signal_id"], subject=day,
                      observed_at=day, as_of="2026-01-20T00:00:00Z",
                      status="OBSERVED", value=0.7, strength=0.7)
        d = L.drift(self.conn, signal_id=self.sd["signal_id"],
                    split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        self.assertEqual(d["status"], "STABLE")
        self.assertAlmostEqual(d["delta"], 0.0)

    def test_21_drift_not_evaluable_with_one_sided_data(self):
        L.observe(self.conn, signal_id=self.sd["signal_id"], subject="only",
                  observed_at="2026-01-02T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                  value=0.8, strength=0.8)
        d = L.drift(self.conn, signal_id=self.sd["signal_id"],
                    split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        self.assertEqual(d["status"], "NOT_EVALUABLE")
        self.assertEqual(d["after_n"], 0)

    def test_18_report_counts_and_verdicts(self):
        self._seed(tag="tr", count=10, on=6, hits_on=5, observed_at="2026-01-02T00:00:00Z")
        self._seed(tag="te", count=4, on=3, hits_on=3, observed_at="2026-01-12T00:00:00Z")
        ev = L.evaluate(self.conn, signal_id=self.sd["signal_id"],
                        split_at="2026-01-10T00:00:00Z", as_of="2026-01-20T00:00:00Z")
        L.decide(self.conn, signal_id=self.sd["signal_id"], evaluation_id=ev["evaluation_id"])
        rep = L.report(self.conn)
        self.assertEqual(rep["definitions_count"], 1)
        self.assertEqual(rep["observations_count"], 14)
        self.assertEqual(rep["outcomes_count"], 14)
        self.assertEqual(rep["decisions_by_verdict"]["INCLUDE"], 1)

    def test_19_dependency_group_not_lost_on_observation(self):
        row = L.observe(self.conn, signal_id=self.sd["signal_id"], subject="dep",
                        observed_at="2026-01-02T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                        value=0.6, strength=0.6)
        self.assertEqual(row["dependency_group"], "independent-reporter")
        row2 = L.observe(self.conn, signal_id=self.sd["signal_id"], subject="dep2",
                         observed_at="2026-01-02T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                         value=0.6, strength=0.6, dependency_group="wire-ap")
        self.assertEqual(row2["dependency_group"], "wire-ap")

    def test_20_no_partial_write_on_invalid_observation(self):
        before = self.conn.execute("SELECT COUNT(*) FROM sig_lab_observations").fetchone()[0]
        with self.assertRaises(L.SignalLabError):
            L.observe(self.conn, signal_id=self.sd["signal_id"], subject="bad",
                      observed_at="2026-01-02T00:00:00Z", as_of="2026-01-20T00:00:00Z",
                      status="OBSERVED", value=0.5, strength=2.0)
        after = self.conn.execute("SELECT COUNT(*) FROM sig_lab_observations").fetchone()[0]
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
