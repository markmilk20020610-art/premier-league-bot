"""P0 隔离补强测试（PHASE-13 LINE G）。

## 这些用例针对的是「旁路」，不是「主路」

主路（`link_event_entity` / `upsert_relationship`）已经有候选闸门，
PHASE-12 的用例也覆盖了。本文件补的是**第三条写入路径**：
`upsert_event(entity_links=...)` 原来直接 INSERT 到 event_entities，
不经任何检查。仓内当前没有调用方传这个参数，所以它一直是「潜伏旁路」——
但潜伏旁路只要有人开始用就会立刻变成泄漏，而它的入参看起来完全正常。

缺陷编号：P13-02（P0｜候选可经 entity_links 绕过隔离）
"""

import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import entities                                          # noqa: E402
import intel_store                                       # noqa: E402


class IsolationCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p13i_")
        self.store = intel_store.open_store(os.path.join(self.tmp, "intel.db"))
        self.reg = entities.EntityRegistry(self.store)
        self.reg.seed()
        self.ledger = entities.CandidateLedger(self.store)

    def tearDown(self):
        try:
            self.store.close()
        except Exception:                                # noqa: BLE001
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _candidate(self, name="John Smith"):
        return self.ledger.propose(name, "PERSON", method="PERSON_NAMES",
                                   context="Ipswich appoint John Smith")

    # ---------- 主路（回归保护，防止将来被改回去）----------
    def test_link_event_entity_rejects_candidate(self):
        c = self._candidate()
        self.store.upsert_event(event_id="evt_1", title="t")
        with self.assertRaises(intel_store.StoreConflict):
            self.store.link_event_entity("evt_1", c["candidate_id"], role="SUBJECT")

    def test_upsert_relationship_rejects_candidate(self):
        c = self._candidate()
        ok = self.store.entities("CLUB")[0]["entity_id"]
        with self.assertRaises(intel_store.StoreConflict):
            self.store.upsert_relationship(
                c["candidate_id"], "HEAD_COACH_OF", ok,
                evidence_refs=[{"claim_id": "c1", "evidence_ids": ["e1"]}])

    # ---------- 旁路（本批修复）----------
    def test_upsert_event_entity_links_rejects_candidate(self):
        c = self._candidate()
        with self.assertRaises(intel_store.StoreConflict) as ctx:
            self.store.upsert_event(event_id="evt_2", title="t",
                                    entity_links=[{"entity_id": c["candidate_id"],
                                                   "role": "SUBJECT"}])
        self.assertIn("候选实体", str(ctx.exception))

    def test_upsert_event_entity_links_rejects_mixed_batch(self):
        """一批链接里只要有一个候选，整笔都不写（不留半个事件）。"""
        c = self._candidate()
        ok = self.store.entities("CLUB")[0]["entity_id"]
        with self.assertRaises(intel_store.StoreConflict):
            self.store.upsert_event(event_id="evt_3", title="t",
                                    entity_links=[{"entity_id": ok, "role": "SUBJECT"},
                                                  {"entity_id": c["candidate_id"],
                                                   "role": "OBJECT"}])
        self.assertIsNone(self.store.get_event("evt_3"),
                          "校验失败必须整笔回滚，不能留下事件行")
        rows = self.store._conn.execute(
            "SELECT COUNT(*) FROM event_entities WHERE event_id=?",
            ("evt_3",)).fetchone()[0]
        self.assertEqual(rows, 0)

    def test_upsert_event_entity_links_accepts_formal(self):
        ok = self.store.entities("CLUB")[0]["entity_id"]
        self.store.upsert_event(event_id="evt_4", title="t",
                                entity_links=[{"entity_id": ok, "role": "SUBJECT"}])
        rows = self.store.entities_for_event("evt_4")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["entity_id"], ok)

    # ---------- 读隔离 ----------
    def test_formal_listing_never_contains_candidate(self):
        self._candidate()
        names = [r["canonical_name"] for r in self.store.entities()]
        self.assertFalse(any(n.lower().startswith("john") for n in names))
        self.assertEqual(len(self.store.entities(include_candidates=True)),
                         len(names) + 1)

    def test_candidate_not_in_alias_table(self):
        """候选不得占用正式别名位：别名表是「这个写法就是那个实体」的断言。"""
        self._candidate()
        self.assertIsNone(self.store.resolve_alias("John Smith"))

    def test_approve_creates_formal_and_links_alias(self):
        c = self._candidate()
        eid = self.ledger.approve(c["candidate_id"], actor="owner", note="ok")
        rec = self.store.get_entity(eid)
        self.assertFalse(intel_store.is_candidate_type(rec["entity_type"]))
        self.assertEqual(self.store.resolve_alias("John Smith"), eid)
        # 候选行保留（可追溯），状态为 APPROVED
        self.assertEqual(self.ledger.get(c["candidate_id"])["status"], "APPROVED")
        self.assertEqual(self.ledger.get(c["candidate_id"])["promoted_entity_id"], eid)


if __name__ == "__main__":
    unittest.main(verbosity=2)
