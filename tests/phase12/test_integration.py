"""LINE D｜跨模块集成：一条新闻走完整个链路。

链路：RawItem → Entity Candidate → Disambiguation → Approved Entity
      → Claim → Evidence → Relationship

三项能力在这里第一次同时生效，所以要盯的不是各自的正确性，而是**接缝**：
候选会不会漏进正式实体、时间会不会在传递中退化成采集时间、
未审批的候选会不会被关系层当作端点。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from tests.phase12._support import StoreCase, load_json  # noqa: E402
import entities as E                                     # noqa: E402
import intel_bridge as B                                 # noqa: E402

TEXT = "Ipswich Town appoint John Smith as head coach"
PUB = "2024-06-03T14:18:27Z"
ROUND = "2026-11-19T00:00:00Z"


class TestFullChain(StoreCase):

    def setUp(self):
        super().setUp()
        self._env = {}
        for k, v in (("FIO_INTEL_BRIDGE_ENABLED", "1"),
                     ("FIO_INTEL_CLAIMS_ENABLED", "1"),
                     ("FIO_INTEL_ENTITIES_ENABLED", "1"),
                     ("FIO_INTEL_CANDIDATES_ENABLED", "1"),
                     # 新联赛/新人名冷启动时必须允许人名猜测入候选，
                     # 否则第一条新闻永远进不了候选通道（鸡生蛋问题）。
                     ("FIO_INTEL_CANDIDATE_GUESSES", "1")):
            self._env[k] = os.environ.get(k)
            os.environ[k] = v
        self.bridge = B.Bridge(db_path=self.db_path, round_key=ROUND)
        self.bridge.open()

    def tearDown(self):
        try:
            self.bridge.close()
        except Exception:                          # noqa: BLE001
            pass
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    # ---------- 驱动 ----------
    def item(self, published=PUB, text=TEXT):
        return {"link": "https://www.bbc.co.uk/sport/ipswich-1",
                "title": text,
                "desc": text,
                "publisher": "BBC Sport",
                "published": published,
                "feed_origin": ""}

    def run_round(self, items=None, at=ROUND):
        items = items or [self.item()]
        prod = {"event_id": "ev_chain", "title": TEXT, "article_title": TEXT,
                "event_fingerprint": "fp_chain", "event_type": "APPOINTMENT",
                "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
                "evidence_url": items[0]["link"],
                "evidence_refs": [{"url": i["link"], "title": i["title"]}
                                  for i in items],
                "domains": ["bbc.co.uk"]}
        self.bridge.record_scan(prod, items, observed_at=at)
        self.bridge.record_claims(
            "ev_chain",
            [{"claim_key": "chain#1", "claim_text": TEXT,
              "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"}],
            items, observed_at=at)

    def relationships(self):
        return [dict(r) for r in self.store._conn.execute(
            "SELECT * FROM relationships").fetchall()]

    def evidence(self):
        return [dict(r) for r in self.store._conn.execute(
            "SELECT * FROM evidence").fetchall()]

    # ---------- 1. 第一轮：候选产生，关系不得产生 ----------
    def test_01_first_round_produces_candidate_not_relationship(self):
        self.run_round()
        cands = self.reg.ledger.list_candidates()
        surfaces = {c["surface"].lower() for c in cands}
        self.assertIn("john smith", surfaces, f"实际候选：{surfaces}")
        self.assertEqual(self.relationships(), [],
                         "未审批的候选不得成为关系端点")

    # ---------- 2. 候选特征完整 ----------
    def test_02_candidate_carries_source_trace(self):
        self.run_round()
        cand = [c for c in self.reg.ledger.list_candidates()
                if c["surface"].lower() == "john smith"][0]
        self.assertTrue(cand["source_refs"])
        self.assertTrue(any(r.get("event_id") == "ev_chain"
                            for r in cand["source_refs"]))
        self.assertIn(cand["status"], E.CANDIDATE_OPEN_STATES)

    # ---------- 3. 审批 → 正式实体 → 关系落地 ----------
    def test_03_approve_then_relationship(self):
        self.run_round()
        cand = [c for c in self.reg.ledger.list_candidates()
                if c["surface"].lower() == "john smith"][0]
        eid = self.reg.ledger.approve(cand["candidate_id"], actor="owner",
                                      note="confirmed")

        self.run_round()          # 第二轮：此时身份已确认
        rels = self.relationships()
        self.assertEqual(len(rels), 1, f"应产出 1 条关系，实际 {rels}")

        rel = rels[0]
        self.assertEqual(rel["predicate"], "HEAD_COACH_OF")
        club = self.reg.resolve("Ipswich Town")["entity_id"]
        self.assertEqual(rel["object_id"], club)
        self.assertEqual(rel["subject_id"], eid)
        # 端点必须是正式类型
        self.assertFalse(E.is_candidate_type(
            self.store.get_entity(rel["subject_id"])["entity_type"]))

    # ---------- 4. 时间贯穿：valid_from = 源站发布时间 ----------
    def test_04_time_survives_the_chain(self):
        self.run_round()
        cand = [c for c in self.reg.ledger.list_candidates()
                if c["surface"].lower() == "john smith"][0]
        self.reg.ledger.approve(cand["candidate_id"], actor="owner")
        self.run_round()

        rel = self.relationships()[0]
        self.assertTrue(rel["valid_from"].startswith("2024-06-03T14:18:27"),
                        f"valid_from={rel['valid_from']}，应为源站发布时间")
        self.assertNotIn(ROUND[:10], rel["valid_from"],
                         "采集轮次时间不得冒充关系起点")

        ev = load_json(self.evidence()[0]["payload"])
        self.assertEqual(ev["time_basis"], B.TIME_BASIS_PUBLISHED)
        self.assertEqual(ev["event_occurred_at"], "",
                         "事件发生时间不得由发布时间推断")
        self.assertEqual(ev["event_time_basis"], "UNKNOWN")

    # ---------- 5. 事件挂接与候选隔离 ----------
    def test_05_event_links_only_formal_entities(self):
        self.run_round()
        rows = self.store._conn.execute(
            "SELECT e.entity_type FROM event_entities ee "
            "JOIN entities e ON e.entity_id=ee.entity_id").fetchall()
        self.assertTrue(rows, "应至少挂上 Ipswich Town")
        for r in rows:
            self.assertFalse(str(r[0]).startswith("CANDIDATE_"),
                             f"候选 {r[0]} 被挂到了事件上")

    # ---------- 6. 全链路幂等 ----------
    def test_06_repeat_round_is_idempotent(self):
        self.run_round()
        cand = [c for c in self.reg.ledger.list_candidates()
                if c["surface"].lower() == "john smith"][0]
        self.reg.ledger.approve(cand["candidate_id"], actor="owner")
        self.run_round()
        first = (len(self.relationships()), len(self.evidence()))
        self.run_round()
        second = (len(self.relationships()), len(self.evidence()))
        self.assertEqual(first, second, "重复运行不得新增关系或证据行")

    # ---------- 7. 候选被驳回后不得复活为关系 ----------
    def test_07_rejected_candidate_never_reaches_relationship(self):
        self.run_round()
        cand = [c for c in self.reg.ledger.list_candidates()
                if c["surface"].lower() == "john smith"][0]
        self.reg.ledger.reject(cand["candidate_id"], actor="owner",
                               reason="not a real person")
        self.run_round()
        self.assertEqual(self.relationships(), [])
        # 再次发现也不得把它改回 OPEN
        after = self.reg.ledger.get(cand["candidate_id"])
        self.assertEqual(after["status"], "REJECTED")


if __name__ == "__main__":
    unittest.main()
