"""聚簇 / 事件主体 / 候选审计（PHASE-13 LINE B / C / D）回归测试。

## 三组断言，各自锁一个「PHASE-12 只是表结构、没有真实数据」的能力

B 聚簇：`clusters` 表以前**没有任何调用方**（只有 tools/phase02/e2e.py 用过），
        真实重放 49 篇产出 0 行。现在必须由桥接层在写完证据后立刻落库，
        而且「三家转载」不能被算成三个来源。

C 审计：候选审批以前只往 history 里追加 {status, at, actor, note}，
        没有 action / previous_status / target_entity_id / audit_record_id，
        事后无法把「我批过这一条」单独引用出来。

D 主体：`event_entities` 的 role 一直是 `person` / `club`（=被提到），
        没有人区分「这篇报道是**关于**谁的」。现在主角单独一行 role=SUBJECT，
        未确认的主体只登记判定、不挂载。
"""

import json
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
import intel_bridge as ib                                # noqa: E402
import intel_store                                       # noqa: E402

TITLE = "Manchester United appoint Ruben Amorim as head coach"
BODY = ("Manchester United have appointed Ruben Amorim as their new head "
        "coach on a three-year contract after weeks of talks in London.")
WIRE_BODY = ("Manchester United have appointed Ruben Amorim as their new head "
             "coach on a three-year contract, the club said in a statement.")
# 同一事件、两家各写各的：标题措辞不同、正文事实不同（合同年限 vs 排名与履历）。
INDEP_TITLE = "Ruben Amorim confirmed as Manchester United head coach"
INDEP_BODY = ("Old Trafford has a new man in the dugout. The Portuguese coach, "
              "39, arrives from Sporting Lisbon with a reputation for "
              "rebuilding squads, and inherits a side sitting eighth in the "
              "Premier League table.")


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p13cs_")
        self.db = os.path.join(self.tmp, "intel.db")
        self._saved = {k: os.environ.get(k) for k in
                       ("FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
                        "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_SIGNALS_ENABLED",
                        "FIO_INTEL_CANDIDATES_ENABLED", "FIO_INTEL_DB_PATH",
                        "FIO_INTEL_CANDIDATE_GUESSES")}
        for k in ("FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
                  "FIO_INTEL_ENTITIES_ENABLED"):
            os.environ[k] = "1"
        os.environ["FIO_INTEL_SIGNALS_ENABLED"] = "0"
        os.environ["FIO_INTEL_CANDIDATES_ENABLED"] = "1"
        os.environ["FIO_INTEL_CANDIDATE_GUESSES"] = "1"
        os.environ["FIO_INTEL_DB_PATH"] = self.db

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, records, *, title=TITLE, event_id="evt_c1"):
        event = {"event_id": event_id, "title": title,
                 "event_type": "APPOINTMENT",
                 "evidence_status": "SINGLE_SOURCE",
                 "evidence_url": records[0]["url"],
                 "event_fingerprint": f"fp_{event_id}",
                 "domains": sorted({r.get("publisher") for r in records})}
        items = [{"title": title, "link": r["url"],
                  # 摘要必须一起给：RawItem 的主键是 (source_id, content_hash)，
                  # 而 content_hash 在没有摘要时退回标题 —— 同一家媒体的两篇
                  # 同标题稿件会被折叠成 1 条原始记录，于是「同发布方多篇」
                  # 这个场景在库里根本不存在，测出来永远是 SINGLE_REPORT。
                  # 真实 RSS 条目带 summary，这里必须对齐，否则是用失真的
                  # 夹具去测一个自己造出来的错误结论。
                  "desc": r.get("desc") or "",
                  "published": "Wed, 18 Nov 2026 09:30:00 GMT",
                  "publisher": r.get("publisher") or ""} for r in records]
        claims = [{"title": title, "desc": records[0].get("desc") or "",
                   "publisher": records[0].get("publisher") or ""}]
        b = ib.Bridge(db_path=self.db, round_key="cstest")
        b.open()
        try:
            st = b.record_scan(event, items, observed_at="2026-11-19T00:00:00Z")
            eid = st.get("resolved_event_id") or event_id
            b.record_claims(eid, claims, records,
                            observed_at="2026-11-19T00:00:00Z")
        finally:
            b.close()
        return eid

    def _store(self):
        return intel_store.open_store(self.db)


class ClusterTest(BaseCase):
    def test_two_independent_reports_make_two_clusters(self):
        # 「两家独立稿」的夹具必须真的是两家各写各的：不同标题、不同正文事实。
        # 同标题 + 正文只改一个词，在相似度规则下**就是转载**（≥0.80），
        # 判成 1 组才是对的；拿这种夹具断言「2 组」等于要求代码把转载算成
        # 两个来源，方向反了。
        self._write([
            {"url": "https://www.bbc.co.uk/a", "title": TITLE, "desc": BODY,
             "publisher": "bbc.co.uk"},
            {"url": "https://www.mirror.co.uk/b", "title": INDEP_TITLE,
             "desc": INDEP_BODY, "publisher": "mirror.co.uk"}])
        s = self._store()
        try:
            rows = [dict(r) for r in s._conn.execute(
                "SELECT * FROM clusters").fetchall()]
        finally:
            s.close()
        self.assertEqual(len(rows), 2, "两家独立稿 → 两个来源组")
        self.assertTrue(all(r["trusted"] == 1 for r in rows))
        self.assertEqual({r["member_count"] for r in rows}, {1})

    def test_wire_repost_is_one_cluster_not_three(self):
        wire = "Manchester United appoint Ruben Amorim - Reuters"
        self._write([
            {"url": "https://www.bbc.co.uk/w1", "title": wire, "desc": WIRE_BODY,
             "publisher": "bbc.co.uk"},
            {"url": "https://www.mirror.co.uk/w2", "title": wire,
             "desc": WIRE_BODY, "publisher": "mirror.co.uk"},
            {"url": "https://www.standard.co.uk/w3", "title": wire,
             "desc": WIRE_BODY, "publisher": "standard.co.uk"}])
        s = self._store()
        try:
            rows = [dict(r) for r in s._conn.execute(
                "SELECT * FROM clusters").fetchall()]
        finally:
            s.close()
        self.assertEqual(len(rows), 1, "同一通稿不管几家转载都只有 1 组")
        self.assertEqual(rows[0]["cluster_type"], "WIRE_REPOST")
        self.assertEqual(rows[0]["member_count"], 3)
        self.assertEqual(rows[0]["trusted"], 0,
                         "通稿组不能用来做交叉印证")

    def test_same_publisher_two_pieces_is_one_group(self):
        self._write([
            {"url": "https://www.bbc.co.uk/p1", "title": TITLE, "desc": BODY,
             "publisher": "bbc.co.uk"},
            {"url": "https://www.bbc.co.uk/p2", "title": TITLE,
             "desc": BODY + " United are eighth in the table.",
             "publisher": "bbc.co.uk"}])
        s = self._store()
        try:
            rows = [dict(r) for r in s._conn.execute(
                "SELECT * FROM clusters").fetchall()]
        finally:
            s.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["cluster_type"], "SAME_PUBLISHER")
        self.assertEqual(rows[0]["member_count"], 2)

    def test_cluster_traceable_to_evidence(self):
        self._write([{"url": "https://www.bbc.co.uk/t", "title": TITLE,
                      "desc": BODY, "publisher": "bbc.co.uk"}])
        s = self._store()
        try:
            cl = s._conn.execute("SELECT claim_id FROM clusters").fetchall()
            ev = s._conn.execute(
                "SELECT DISTINCT claim_id FROM evidence").fetchall()
        finally:
            s.close()
        self.assertTrue(cl)
        self.assertEqual({r[0] for r in cl}, {r[0] for r in ev},
                         "每个 cluster 都必须挂到一条真实存在的 claim 上")


class SubjectTest(BaseCase):
    def _payload(self, eid):
        s = self._store()
        try:
            p = (s.get_event(eid) or {}).get("payload")
        finally:
            s.close()
        return p if isinstance(p, dict) else json.loads(p or "{}")

    def test_person_subject_is_declared_but_not_mounted(self):
        eid = self._write([{"url": "https://www.bbc.co.uk/s1", "title": TITLE,
                            "desc": BODY, "publisher": "bbc.co.uk"}])
        p = self._payload(eid)
        self.assertEqual(p.get("subject_surface"), "Ruben Amorim")
        self.assertIn(p.get("subject_status"), ("CANDIDATE", "UNKNOWN"))
        s = self._store()
        try:
            n = s._conn.execute(
                "SELECT COUNT(*) FROM event_entities WHERE role='SUBJECT'"
            ).fetchone()[0]
        finally:
            s.close()
        self.assertEqual(n, 0, "未确认主体不得挂到事件上")

    def test_approved_subject_becomes_formal_and_mounted(self):
        eid = self._write([{"url": "https://www.bbc.co.uk/s2", "title": TITLE,
                            "desc": BODY, "publisher": "bbc.co.uk"}])
        s = self._store()
        try:
            ledger = entities.CandidateLedger(s)
            cand = None
            for c in ledger.list_candidates(limit=200):
                if (c.get("surface") or "").lower() == "ruben amorim":
                    cand = c
                    break
            self.assertIsNotNone(cand, "候选台账里应有 Ruben Amorim")
            ledger.approve(cand["candidate_id"], actor="tester",
                           note="unit test")
            b = ib.Bridge(db_path=self.db, round_key="cstest2")
            b.open()
            try:
                b._declare_event_subject(eid, [r[0] for r in s._conn.execute(
                    "SELECT claim_id FROM event_claims WHERE event_id=?",
                    (eid,)).fetchall()])
            finally:
                b.close()
            p = (s.get_event(eid) or {}).get("payload")
            p = p if isinstance(p, dict) else json.loads(p or "{}")
            self.assertEqual(p.get("subject_status"), "FORMAL")
            n = s._conn.execute(
                "SELECT COUNT(*) FROM event_entities WHERE role='SUBJECT'"
            ).fetchone()[0]
            self.assertEqual(n, 1, "确认后应挂上一行 SUBJECT")
        finally:
            s.close()

    def test_number_only_title_is_unknown(self):
        # title 必须一起传：`_write` 的 title 参数默认是 TITLE（Amorim 那条），
        # 只改 records 里的 title 不会改主张文本，测出来仍是 p:ruben-amorim。
        eid = self._write([{"url": "https://www.bbc.co.uk/s3",
                            "title": "Sport News",
                            "desc": "Sport News brings you the latest.",
                            "publisher": "bbc.co.uk"}],
                          title="Sport News")
        p = self._payload(eid)
        self.assertEqual(p.get("subject_status"), "UNKNOWN")
        self.assertEqual(p.get("subject_surface"), "",
                         "兜底键不是实体，不能拿来当主体写法")


class CandidateAuditTest(BaseCase):
    def setUp(self):
        super().setUp()
        self.store = intel_store.open_store(self.db)
        self.ledger = entities.CandidateLedger(self.store)
        self.cand = self.ledger.propose("Test Player", "PERSON",
                                        method="PERSON_NAMES",
                                        context="Ipswich sign Test Player")

    def tearDown(self):
        self.store.close()
        super().tearDown()

    def _audit(self):
        row = self.store.get_entity(self.cand["candidate_id"]) or {}
        return json.loads(row.get("attributes") or "{}").get("audit") or []

    def test_audit_has_all_required_fields(self):
        self.ledger.reject(self.cand["candidate_id"], actor="ops1",
                           reason="同名不同人")
        a = self._audit()[-1]
        for k in ("audit_record_id", "candidate_id", "actor", "action",
                  "action_at", "reason", "target_entity_id",
                  "previous_status", "new_status"):
            self.assertIn(k, a)
        self.assertEqual(a["actor"], "ops1")
        self.assertEqual(a["previous_status"], "CANDIDATE")
        self.assertEqual(a["new_status"], "REJECTED")
        self.assertTrue(a["audit_record_id"].startswith("aud_"))

    def test_approve_records_target_entity(self):
        eid = self.ledger.approve(self.cand["candidate_id"], actor="ops2")
        a = self._audit()[-1]
        self.assertEqual(a["target_entity_id"], eid)
        self.assertEqual(a["new_status"], "APPROVED")

    def test_rejected_cannot_be_approved(self):
        self.ledger.reject(self.cand["candidate_id"], actor="ops3",
                           reason="不是实体")
        with self.assertRaises(ValueError):
            self.ledger.approve(self.cand["candidate_id"], actor="ops3")

    def test_anonymous_action_rejected(self):
        with self.assertRaises(ValueError):
            self.ledger.approve(self.cand["candidate_id"], actor="")
        with self.assertRaises(ValueError):
            self.ledger.reject(self.cand["candidate_id"], actor="")

    def test_merge_points_to_formal_entity(self):
        # 先 seed 正式实体表：MERGED 的语义是「并入一个**已确认**实体」，
        # 空库里没有正式实体可并，测出来的会是「合并成功但指向空气」。
        entities.EntityRegistry(self.store).seed()
        ok = self.store.entities("CLUB")[0]["entity_id"]
        self.ledger.merge(self.cand["candidate_id"], ok, actor="ops4",
                          note="并入既有俱乐部")
        a = self._audit()[-1]
        self.assertEqual(a["target_entity_id"], ok)
        self.assertEqual(a["new_status"], "MERGED")
        self.assertIsNotNone(self.ledger.get(self.cand["candidate_id"]),
                             "合并后候选记录仍应可查")


if __name__ == "__main__":
    unittest.main()
