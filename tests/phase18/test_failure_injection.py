"""PHASE-18 失败注入补强：损坏 JSON / 缺表 / 只读与错误数据隔离。

只写临时目录与临时 SQLite 库；不触碰真实回放库、生产库或任何外部服务。
已有覆盖（空库、重复导入、时区边界、只读连接、跨记录类型、中断恢复、
无效实体标识、错误数据不污染）保留，不在此重复造测试。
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

import correction_log as CL  # noqa: E402
import event_registry as ER  # noqa: E402
import topic_query as Q  # noqa: E402
from tools.phase18 import query_cli  # noqa: E402


class FailureInjectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.event_db = os.path.join(self.tmp.name, "event.db")
        self.registry_db = os.path.join(self.tmp.name, "registry.db")
        self.topics = os.path.join(self.tmp.name, "topics.json")

    def tearDown(self):
        self.tmp.cleanup()

    def _topics(self):
        with open(self.topics, "w", encoding="utf-8") as f:
            json.dump({"topics": [
                {"topic_id": "VAR-001", "title": "正常课题", "domain_code": "A"},
                {"topic_id": "VAR-002", "title": "另一课题", "domain_code": "A"},
            ]}, f, ensure_ascii=False)

    def _event_db(self):
        c = sqlite3.connect(self.event_db)
        c.execute("CREATE TABLE events (event_id TEXT, title TEXT, "
                  "event_type TEXT, evidence_status TEXT, first_seen_at TEXT)")
        c.execute("INSERT INTO events VALUES ('e1','正常','MATCH','VERIFIED',"
                  "'2026-01-01T00:00:00Z')")
        c.commit()
        c.close()

    def test_01_corrupted_topics_json_is_rejected(self):
        with open(self.topics, "w", encoding="utf-8") as f:
            f.write('{"topics": [{"topic_id": ')
        with self.assertRaises(json.JSONDecodeError):
            Q.QueryEngine(topics_json=self.topics)

    def test_02_cli_reports_corrupted_json_without_writing(self):
        with open(self.topics, "w", encoding="utf-8") as f:
            f.write("{not json")
        before = os.stat(self.topics).st_size
        code = query_cli.main(["--topics", self.topics, "--query", "topic:x"])
        self.assertEqual(code, 2)
        self.assertEqual(os.stat(self.topics).st_size, before)

    def test_03_missing_tables_are_not_applicable_not_crash(self):
        self._event_db()
        out = Q.run_query("minsrc:2", event_db=self.event_db)
        self.assertEqual(out["results"], {})
        self.assertTrue(any(d.get("value") == Q.C.NOT_APPLICABLE
                            for d in out["diagnostics"]))

    def test_04_corrupt_event_payload_does_not_poison_neighbours(self):
        c = sqlite3.connect(self.registry_db)
        reg = ER.EventRegistry(c)
        reg.ensure_schema()
        reg.register("evt_000000000001", "正常事件", "TRANSFER")
        reg.register("evt_000000000002", "另一事件", "MATCH")
        c.execute("UPDATE event_registry SET payload='{broken' "
                  "WHERE event_id='evt_000000000001'")
        rows = {r["event_id"]: r for r in reg.records()}
        self.assertEqual(rows["evt_000000000001"]["payload"], {})
        self.assertEqual(rows["evt_000000000002"]["title"], "另一事件")
        self.assertTrue(reg.verify()["ok"])
        c.close()

    def test_05_corrupt_correction_payload_does_not_poison_others(self):
        c = sqlite3.connect(self.registry_db)
        log = CL.CorrectionLog(c)
        log.ensure_schema()
        good = log.propose(CL.TARGET_FACT, "fct_000000000001", CL.A_CORRECT,
                           reason="测试纠错", actor="tester")
        other = log.propose(CL.TARGET_FACT, "fct_000000000002", CL.A_RETRACT,
                            reason="另一纠错", actor="tester")
        c.execute("UPDATE correction_log SET payload='{broken' "
                  "WHERE correction_id=? AND seq=1", (good["correction_id"],))
        by_id = {r["correction_id"]: r for r in log.records()}
        self.assertEqual(by_id[good["correction_id"]]["payload"], {})
        self.assertEqual(by_id[other["correction_id"]]["reason"], "另一纠错")
        self.assertTrue(log.verify()["ok"])
        c.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
