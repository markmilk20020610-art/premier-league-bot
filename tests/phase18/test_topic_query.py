"""PHASE-18 检索语法解析器与只读执行器测试。

全部只写临时 SQLite 库与临时 JSON；不连生产库、不改任何既有库。
"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import topic_query as Q  # noqa: E402
from tools.phase18 import query_cli, query_replay  # noqa: E402


class TopicQueryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.event_db = os.path.join(self.tmp.name, "event.db")
        self.registry_db = os.path.join(self.tmp.name, "registry.db")
        self.topics_json = os.path.join(self.tmp.name, "topics.json")
        self._build_event_db()
        self._build_registry_db()
        self._build_topics()

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------- fixtures
    def _build_event_db(self):
        c = sqlite3.connect(self.event_db)
        for stmt in (
            "CREATE TABLE events (event_id TEXT PRIMARY KEY,title TEXT,"
            "event_type TEXT,evidence_status TEXT,first_seen_at TEXT)",
            "CREATE TABLE event_support (event_id TEXT PRIMARY KEY,"
            "event_publishers INTEGER,union_publishers INTEGER,fact_count INTEGER)",
            "CREATE TABLE event_support_detail (event_id TEXT,fact_id TEXT,"
            "publisher TEXT)",
            "CREATE TABLE event_entities (event_id TEXT,entity_id TEXT,role TEXT)",
            "CREATE TABLE entities (entity_id TEXT,canonical_name TEXT,"
            "aliases TEXT,external_ids TEXT)",
            "CREATE TABLE facts (fact_id TEXT,fact_key TEXT,status TEXT)",
            "CREATE TABLE fact_events (fact_id TEXT,event_id TEXT)",
            "CREATE TABLE candidate_history (candidate_id TEXT,seq INTEGER,"
            "new_status TEXT,action_at TEXT,reason TEXT)",
            "CREATE TABLE sources (name TEXT,domain TEXT,independence_group TEXT)",
        ):
            c.execute(stmt)
        c.executemany("INSERT INTO events VALUES (?,?,?,?,?)", [
            ("e1", "C罗退役", "RETIREMENT", "VERIFIED",
             "2026-01-01T00:00:00Z"),
            ("e2", "曼联转会", "TRANSFER", "UNVERIFIED",
             "2026-02-01T00:00:00+08:00"),
            ("e3", "争议判罚", "DISCIPLINE", "DISPUTED",
             "2026-03-01T00:00:00Z"),
        ])
        c.executemany("INSERT INTO event_support VALUES (?,?,?,?)", [
            ("e1", 2, 5, 1), ("e2", 1, 4, 1), ("e3", 2, 2, 1)])
        c.executemany("INSERT INTO event_support_detail VALUES (?,?,?)", [
            ("e1", "f1", "bbc"), ("e1", "f1", "sky-uk"),
            ("e2", "f2", "bbc"), ("e3", "f3", "dmg"),
            ("e3", "f3", "bbc")])
        c.executemany("INSERT INTO event_entities VALUES (?,?,?)", [
            ("e1", "ent_cr7", "SUBJECT"), ("e2", "ent_manutd", "SUBJECT"),
            ("e3", "ent_ref", "SUBJECT")])
        c.executemany("INSERT INTO entities VALUES (?,?,?,?)", [
            ("ent_cr7", "Cristiano Ronaldo", "[]", "{}"),
            ("ent_manutd", "Manchester United", '["Man Utd","曼联"]', "{}"),
            ("ent_ref", "Referee", "[]", "{}")])
        c.executemany("INSERT INTO facts VALUES (?,?,?)", [
            ("f1", "fact_cr7", "VERIFIED"), ("f2", "fact_var", "UNVERIFIED")])
        c.executemany("INSERT INTO fact_events VALUES (?,?)", [
            ("f1", "e1"), ("f2", "e3")])
        c.executemany("INSERT INTO candidate_history VALUES (?,?,?,?,?)", [
            ("c1", 1, "REJECTED", "2026-01-02T00:00:00Z", "old"),
            ("c2", 1, "PENDING", "2026-01-03T00:00:00Z", "first"),
            ("c2", 2, "APPROVED", "2026-01-04T00:00:00Z", "second")])
        c.execute("INSERT INTO sources VALUES (?,?,?)",
                  ("BBC Sport", "bbc.co.uk", "bbc"))
        c.commit()
        c.close()

    def _build_registry_db(self):
        c = sqlite3.connect(self.registry_db)
        c.execute("CREATE TABLE event_registry (event_id TEXT,status TEXT)")
        c.executemany("INSERT INTO event_registry VALUES (?,?)", [
            ("e1", "DISCOVERED"), ("e3", "DISPUTED")])
        c.commit()
        c.close()

    def _build_topics(self):
        data = {"topics": [
            {"topic_id": "VAR-001", "title": "英超重大对决的主裁判",
             "domain_code": "A", "domain": "A 裁判、VAR 与判罚治理",
             "primary_column": "var_room", "status": "可发布",
             "priority": "P0"},
            {"topic_id": "VAR-002", "title": "裁判任命因素",
             "domain_code": "A", "domain": "A 裁判、VAR 与判罚治理",
             "primary_column": "var_room", "status": "待核验",
             "priority": "P1"},
            {"topic_id": "TRA-010", "title": "曼联转会窗操作",
             "domain_code": "F", "domain": "F 转会与合同",
             "primary_column": "transfer", "status": "可发布",
             "priority": "P0"},
        ]}
        with open(self.topics_json, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def _run(self, query, **kw):
        opts = dict(event_db=self.event_db, registry_db=self.registry_db,
                    topics_json=self.topics_json)
        opts.update(kw)
        return Q.run_query(query, **opts)

    # --------------------------------------------------------------- parser
    def test_01_parse_fields_and_quoted_phrase(self):
        plan = Q.parse('topic:"VAR-003" domain:F minsrc:2')
        self.assertEqual([c.field for c in plan.clauses],
                         ["topic", "domain", "minsrc"])
        self.assertTrue(plan.clauses[0].exact)
        self.assertEqual(plan.clauses[0].value, "VAR-003")
        self.assertEqual(plan.groups()["minsrc"][0].value, "2")

    def test_02_same_field_or_is_grouped(self):
        plan = Q.parse("source:bbc source:sky-uk")
        self.assertEqual(len(plan.groups()), 1)
        self.assertEqual(len(plan.groups()["source"]), 2)

    def test_03_unknown_field_rejected(self):
        with self.assertRaises(Q.QueryError):
            Q.parse("foo:bar")

    def test_04_bare_term_rejected(self):
        with self.assertRaises(Q.QueryError):
            Q.parse("BBC 退役")

    def test_05_empty_value_rejected(self):
        with self.assertRaises(Q.QueryError):
            Q.parse("source:")

    def test_06_unterminated_quote_rejected(self):
        with self.assertRaises(Q.QueryError):
            Q.parse('topic:"VAR-003')

    def test_07_minsrc_zero_rejected(self):
        with self.assertRaises(Q.QueryError):
            Q.parse("minsrc:0")

    def test_08_union_publishers_cannot_impersonate_minsrc(self):
        with self.assertRaises(Q.QueryError) as ctx:
            Q.parse("minsrc:union_publishers")
        self.assertIn("union_publishers", str(ctx.exception))

    def test_09_since_after_until_rejected(self):
        with self.assertRaises(Q.QueryError):
            Q.parse("since:2026-05-01T00:00:00Z until:2026-01-01T00:00:00Z")

    def test_10_explain_states_event_publishers_only(self):
        text = "\n".join(Q.parse("minsrc:2").explain())
        self.assertIn("event_support.event_publishers", text)
        self.assertIn("union_publishers is NOT used", text)

    # --------------------------------------------------------------- engine
    def test_11_entity_matches_alias(self):
        out = self._run("entity:\"Man Utd\"")
        self.assertEqual(out["counts"]["event"], 1)
        self.assertEqual(out["results"]["event"][0]["event_id"], "e2")

    def test_12_source_filters_events(self):
        out = self._run("source:bbc")
        self.assertEqual(
            {r["event_id"] for r in out["results"]["event"]},
            {"e1", "e2", "e3"})

    def test_13_org_via_observed_independence_group(self):
        out = self._run("org:BBC")
        self.assertEqual(
            {r["event_id"] for r in out["results"]["event"]},
            {"e1", "e2", "e3"})

    def test_14_since_normalizes_timezone(self):
        out = self._run("since:2026-02-01T00:00:00Z")
        self.assertEqual([r["event_id"] for r in out["results"]["event"]],
                         ["e3"])

    def test_15_until_includes_earlier_equivalent_time(self):
        out = self._run("until:2026-02-01T00:00:00+08:00")
        self.assertEqual(
            {r["event_id"] for r in out["results"]["event"]},
            {"e1", "e2"})

    def test_16_evidence_status_or_fact_status(self):
        out = self._run("evidence:UNVERIFIED")
        self.assertEqual(
            {r["event_id"] for r in out["results"]["event"]},
            {"e2", "e3"})

    def test_17_status_returns_event_and_candidate(self):
        out = self._run("status:APPROVED")
        self.assertEqual(out["counts"]["event"], 0)
        self.assertEqual(out["counts"]["candidate"], 1)
        self.assertEqual(out["results"]["candidate"][0]["candidate_id"],
                         "c2")

    def test_18_status_event_registry(self):
        out = self._run("status:DISPUTED")
        self.assertEqual([r["event_id"] for r in out["results"]["event"]],
                         ["e3"])

    def test_19_fact_maps_to_event(self):
        out = self._run("fact:fact_var")
        self.assertEqual([r["event_id"] for r in out["results"]["event"]],
                         ["e3"])

    def test_20_minsrc_ignores_inflated_union(self):
        # e1/e3 的 union>=2 但只有 e1/e3 的 event_publishers>=2；e2 union=4 却只有 1。
        out = self._run("minsrc:2")
        self.assertEqual(
            {r["event_id"] for r in out["results"]["event"]},
            {"e1", "e3"})
        for row in out["results"]["event"]:
            self.assertGreaterEqual(row["event_publishers"], 2)
            self.assertEqual(row["union_publishers_for_diagnostic_only"] >= 2,
                             True)

    def test_21_minsrc_uses_min_of_repeated_values(self):
        out = self._run("minsrc:2 minsrc:3")
        self.assertEqual(len(out["results"]["event"]), 2)

    def test_22_cross_field_and(self):
        out = self._run("source:bbc minsrc:2")
        self.assertEqual(
            {r["event_id"] for r in out["results"]["event"]},
            {"e1", "e3"})

    def test_23_topic_returns_topic_records(self):
        out = self._run("topic:VAR-001")
        self.assertEqual(out["counts"]["topic"], 1)
        self.assertEqual(out["results"]["topic"][0]["topic_id"], "VAR-001")

    def test_24_domain_returns_topic_records(self):
        out = self._run("domain:F")
        self.assertEqual([t["topic_id"] for t in out["results"]["topic"]],
                         ["TRA-010"])

    def test_25_disjoint_scopes_fail_closed(self):
        out = self._run("topic:VAR-001 entity:manutd")
        self.assertTrue(out["unjoinable"])
        self.assertEqual(out["results"], {})
        self.assertTrue(any(d["message"].startswith("NO_COMMON_SCOPE")
                            for d in out["diagnostics"]))

    def test_26_missing_topic_index_is_not_applicable(self):
        out = self._run("topic:VAR-001", topics_json=None)
        self.assertEqual(out["results"], {})
        self.assertTrue(any(d.get("value") == Q.C.NOT_APPLICABLE
                            for d in out["diagnostics"]))

    def test_27_readonly_connection_rejects_write(self):
        with Q.QueryEngine(event_db=self.event_db) as engine:
            with self.assertRaises(sqlite3.OperationalError):
                engine._connections["event"].execute(
                    "INSERT INTO events VALUES ('x','x','x','x','x')")

    def test_28_injection_like_value_does_not_broaden(self):
        out = self._run("source:\"' OR 1=1 --\"")
        self.assertEqual(out["counts"], {"event": 0})

    def test_29_missing_support_is_explicit_sentinel(self):
        c = sqlite3.connect(self.event_db)
        c.execute("DELETE FROM event_support WHERE event_id='e3'")
        c.commit()
        c.close()
        out = self._run("entity:ent_ref")
        row = out["results"]["event"][0]
        self.assertEqual(row["event_publishers"], Q.C.MISSING)

    def test_30_cli_writes_report_only(self):
        report = os.path.join(self.tmp.name, "report.json")
        code = query_cli.main([
            "--event-db", self.event_db,
            "--registry-db", self.registry_db,
            "--topics", self.topics_json,
            "--query", "minsrc:2", "--out", report,
            "--format", "text"])
        self.assertEqual(code, 0)
        with open(report, encoding="utf-8") as f:
            out = json.load(f)
        self.assertEqual(out["counts"]["event"], 2)

    def test_31_cli_rejects_bad_query(self):
        code = query_cli.main([
            "--event-db", self.event_db, "--query", "union:2"])
        self.assertEqual(code, 2)

    def test_32_cli_explain_only(self):
        code = query_cli.main(["--query", "minsrc:2", "--explain-only"])
        self.assertEqual(code, 0)

    def test_33_replay_confirms_inputs_unchanged(self):
        report = os.path.join(self.tmp.name, "replay.json")
        out = query_replay.run(self.event_db, self.registry_db,
                               self.topics_json, report)
        self.assertTrue(out["readonly_confirmed"])
        self.assertEqual(len(out["queries"]), len(query_replay.QUERIES))
        with open(report, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["readonly_confirmed"], True)

    def test_34_replay_union_guard(self):
        report = os.path.join(self.tmp.name, "replay.json")
        out = query_replay.run(self.event_db, self.registry_db,
                               self.topics_json, report)
        guard = [r for r in out["queries"] if r["name"] == "union_guard"][0]
        self.assertEqual(guard["counts"]["event"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
