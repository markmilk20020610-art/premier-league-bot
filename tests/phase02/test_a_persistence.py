"""A 线：Claim / Evidence 持久化。"""

import json
import os
import pathlib
import sqlite3
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import intel_store as S                     # noqa: E402
from tests.phase02._support import (StoreCase, run_py, seed_event,   # noqa: E402
                                    temp_db)


class SchemaTest(StoreCase):
    def test_01_全部对象表已建立(self):
        tables = set(self.store.tables())
        expect = {"sources", "raw_items", "claims", "evidence", "clusters",
                  "entities", "entity_aliases", "relationships", "events",
                  "event_claims", "event_entities", "conflicts", "signals",
                  "predictions", "outcomes", "drafts", "draft_revisions",
                  "review_actions", "stage_runs"}
        self.assertTrue(expect <= tables, expect - tables)

    def test_02_版本号写入(self):
        row = self.store._conn.execute("PRAGMA user_version").fetchone()
        self.assertEqual(row[0], S.SCHEMA_VERSION)

    def test_03_完整性检查通过(self):
        self.assertTrue(self.store.integrity()["ok"])

    def test_04_重复打开幂等(self):
        before = self.store.counts()["sources"]
        with S.IntelStore(self.path) as again:
            self.assertEqual(again.counts()["sources"], before)


class RawItemTest(StoreCase):
    def test_05_同源同内容不产生重复RawItem(self):
        src = self.store.upsert_source("bbc.co.uk")
        a = self.store.upsert_raw_item(src, url="https://bbc.co.uk/x",
                                       content_hash="h1", title="t")
        b = self.store.upsert_raw_item(src, url="https://bbc.co.uk/x",
                                       content_hash="h1", title="t")
        self.assertEqual(a, b)
        self.assertEqual(self.store.counts()["raw_items"], 1)

    def test_06_不同源同内容算两条(self):
        """转载的两家必须各留一条原始记录，否则独立性无从判断。"""
        s1 = self.store.upsert_source("bbc.co.uk")
        s2 = self.store.upsert_source("reuters.com")
        self.store.upsert_raw_item(s1, url="https://bbc.co.uk/x", content_hash="same")
        self.store.upsert_raw_item(s2, url="https://reuters.com/x", content_hash="same")
        self.assertEqual(self.store.counts()["raw_items"], 2)

    def test_07_first_seen不被覆盖(self):
        src = self.store.upsert_source("bbc.co.uk")
        rid = self.store.upsert_raw_item(src, url="https://bbc.co.uk/x",
                                         content_hash="h1")
        first = self.store.get_raw_item(rid)["first_seen_at"]
        self.store.upsert_raw_item(src, url="https://bbc.co.uk/x",
                                   content_hash="h1", title="changed")
        self.assertEqual(self.store.get_raw_item(rid)["first_seen_at"], first)

    def test_08_已有发布时间不被空值覆盖(self):
        src = self.store.upsert_source("bbc.co.uk")
        rid = self.store.upsert_raw_item(src, url="https://bbc.co.uk/x",
                                         content_hash="h1",
                                         published_at="2026-11-16T06:40:00+00:00")
        self.store.upsert_raw_item(src, url="https://bbc.co.uk/x",
                                   content_hash="h1", published_at="")
        self.assertEqual(self.store.get_raw_item(rid)["published_at"],
                         "2026-11-16T06:40:00+00:00")


class ClaimEvidenceTest(StoreCase):
    def test_09_新增Claim与Evidence(self):
        got = seed_event(self.store)
        self.assertEqual(self.store.counts()["claims"], 1)
        self.assertEqual(self.store.counts()["evidence"], 1)
        self.assertIn(got["claim_ids"][0],
                      self.store.event_claims(got["event_id"]))

    def test_10_重复写证据不产生重复行(self):
        src = self.store.upsert_source("bbc.co.uk")
        raw = self.store.upsert_raw_item(src, url="u", content_hash="h")
        cid = self.store.upsert_claim(claim_key="k#A", claim_text="t")
        for _ in range(3):
            self.store.add_evidence(cid, stance=S.SUPPORTS, source_id=src,
                                    raw_id=raw, independence_group="bbc")
        self.assertEqual(len(self.store.evidence_for_claim(cid)), 1)

    def test_11_非法立场被拒绝(self):
        cid = self.store.upsert_claim(claim_key="k#A", claim_text="t")
        with self.assertRaises(S.StoreConflict):
            self.store.add_evidence(cid, stance="MAYBE")

    def test_12_证据冲突两类都保留(self):
        src = self.store.upsert_source("bbc.co.uk")
        r1 = self.store.upsert_raw_item(src, url="u1", content_hash="h1")
        r2 = self.store.upsert_raw_item(src, url="u2", content_hash="h2")
        cid = self.store.upsert_claim(claim_key="chelsea#APPOINTMENT",
                                      claim_text="Chelsea sack coach")
        self.store.add_evidence(cid, stance=S.SUPPORTS, raw_id=r1,
                                independence_group="bbc")
        self.store.add_evidence(cid, stance=S.CONTRADICTS, raw_id=r2,
                                independence_group="sky")
        rows = self.store.evidence_for_claim(cid)
        self.assertEqual({r["stance"] for r in rows}, {"SUPPORTS", "CONTRADICTS"})
        self.assertEqual(self.store.get_claim(cid)["claim_status"], "CONFLICTING")

    def test_13_冲突记录含独立组与首次发现时间(self):
        src = self.store.upsert_source("bbc.co.uk")
        r1 = self.store.upsert_raw_item(src, url="u1", content_hash="h1")
        r2 = self.store.upsert_raw_item(src, url="u2", content_hash="h2")
        cid = self.store.upsert_claim(claim_key="k#A", claim_text="t")
        self.store.add_evidence(cid, stance=S.SUPPORTS, raw_id=r1,
                                independence_group="bbc")
        self.store.add_evidence(cid, stance=S.CONTRADICTS, raw_id=r2,
                                independence_group="sky")
        c = self.store.open_conflicts()[0]
        self.assertEqual(json.loads(c["independence_groups"]), ["bbc", "sky"])
        self.assertTrue(c["first_detected_at"])

    def test_14_冲突首次时间不被后续写入刷新(self):
        src = self.store.upsert_source("bbc.co.uk")
        r1 = self.store.upsert_raw_item(src, url="u1", content_hash="h1")
        r2 = self.store.upsert_raw_item(src, url="u2", content_hash="h2")
        cid = self.store.upsert_claim(claim_key="k#A", claim_text="t")
        self.store.add_evidence(cid, stance=S.SUPPORTS, raw_id=r1,
                                independence_group="bbc")
        self.store.add_evidence(cid, stance=S.CONTRADICTS, raw_id=r2,
                                independence_group="sky")
        first = self.store.open_conflicts()[0]["first_detected_at"]
        self.store.refresh_claim_status(cid)
        self.assertEqual(self.store.open_conflicts()[0]["first_detected_at"], first)

    def test_15_单源证据不判冲突(self):
        got = seed_event(self.store)
        self.assertEqual(self.store.get_claim(got["claim_ids"][0])["claim_status"],
                         "SUPPORTED")
        self.assertEqual(self.store.open_conflicts(), [])

    def test_16_同一条原始记录重判立场才会让冲突消失(self):
        """唯一能让 OPEN 冲突自动消失的路径：同一 raw 的立场被重判。

        这不是「删证据」，是「纠正同一条记录的判定」。之所以要单独测：
        抽取器升级后可能把 NEUTRAL 改判成 CONTRADICTS，反向亦然，
        若不允许更新，错误判定就永久固化。
        """
        src = self.store.upsert_source("bbc.co.uk")
        r1 = self.store.upsert_raw_item(src, url="u1", content_hash="h1")
        cid = self.store.upsert_claim(claim_key="k#A", claim_text="t")
        self.store.add_evidence(cid, stance=S.SUPPORTS, raw_id=r1,
                                independence_group="bbc")
        r2 = self.store.upsert_raw_item(src, url="u2", content_hash="h2")
        e2 = self.store.add_evidence(cid, stance=S.CONTRADICTS, raw_id=r2,
                                     independence_group="sky")
        self.assertEqual(len(self.store.open_conflicts()), 1)
        # 重判同一条记录的立场：证据行数不变，只是立场变了
        self.store.add_evidence(cid, stance=S.SUPPORTS, raw_id=r2,
                                independence_group="sky")
        self.assertEqual(len(self.store.evidence_for_claim(cid)), 2)
        self.assertEqual(e2, self.store.evidence_for_claim(cid)[1]["evidence_id"])
        self.assertEqual(self.store.open_conflicts(), [])

    def test_16b_人工裁决关闭冲突但不改证据(self):
        """现实里冲突靠官方二次口径或人判断结束，双方证据都必须留着。"""
        src = self.store.upsert_source("bbc.co.uk")
        r1 = self.store.upsert_raw_item(src, url="u1", content_hash="h1")
        r2 = self.store.upsert_raw_item(src, url="u2", content_hash="h2")
        cid = self.store.upsert_claim(claim_key="k#B", claim_text="t")
        self.store.add_evidence(cid, stance=S.SUPPORTS, raw_id=r1,
                                independence_group="bbc")
        self.store.add_evidence(cid, stance=S.CONTRADICTS, raw_id=r2,
                                independence_group="sky")
        cf = self.store.open_conflicts()[0]
        with self.assertRaises(S.StoreConflict):
            self.store.resolve_conflict(cf["conflict_id"], resolution="官方否认",
                                        operator="")
        self.store.resolve_conflict(cf["conflict_id"],
                                    resolution="俱乐部官方公告为准", operator="editor1")
        self.assertEqual(self.store.open_conflicts(), [])
        # 证据一条都没少，claim 状态仍是 CONFLICTING（事实层面仍有两种说法）
        self.assertEqual(len(self.store.evidence_for_claim(cid)), 2)
        self.assertEqual(self.store.get_claim(cid)["claim_status"], "CONFLICTING")
        hist = self.store.conflicts_for_claim(cid)
        self.assertEqual(hist[0]["status"], "RESOLVED")
        self.assertIn("俱乐部官方公告为准", hist[0]["resolution"])
        # 不重复裁决
        with self.assertRaises(S.StoreConflict):
            self.store.resolve_conflict(cf["conflict_id"], resolution="再关一次",
                                        operator="editor1")

    def test_17_没有删除证据的接口(self):
        """冲突的价值在于两种说法同时存在，所以表上不提供 DELETE。"""
        self.assertFalse(hasattr(self.store, "delete_evidence"))
        self.assertFalse(hasattr(self.store, "remove_evidence"))


class CrossProcessTest(unittest.TestCase):
    """跨进程读取：同进程复用连接证明不了「重启后还在」。"""

    def test_18_子进程写入父进程读出(self):
        db = temp_db()
        code = f"""
import sys; sys.dont_write_bytecode=True
sys.path.insert(0, {str(ROOT)!r})
import intel_store as S
st = S.IntelStore({db!r})
src = st.upsert_source("bbc.co.uk", name="BBC Sport")
raw = st.upsert_raw_item(src, url="https://bbc.co.uk/x", content_hash="h1",
                         title="Chelsea sack head coach")
cid = st.upsert_claim(claim_key="chelsea#APPOINTMENT",
                      claim_text="Chelsea sack head coach", predicate="APPOINTMENT")
st.add_evidence(cid, stance="SUPPORTS", source_id=src, raw_id=raw,
                independence_group="bbc.co.uk", quote="Chelsea sack head coach")
st.upsert_event(event_id="ev_x", title="Chelsea sack head coach",
                evidence_status="SINGLE_SOURCE", claim_ids=[cid])
print("WROTE", st.counts()["claims"])
st.close()
"""
        rc, out = run_py(code)
        self.assertEqual(rc, 0, out)
        self.assertIn("WROTE 1", out)

        rc2, out2 = run_py(f"""
import sys; sys.dont_write_bytecode=True
sys.path.insert(0, {str(ROOT)!r})
import intel_store as S
st = S.IntelStore({db!r}, create=False)
print("CLAIMS", st.counts()["claims"], "EVENTS", st.counts()["events"])
print("KEY", st.get_claim_by_key("chelsea#APPOINTMENT")["claim_id"])
st.close()
""")
        self.assertEqual(rc2, 0, out2)
        self.assertIn("CLAIMS 1 EVENTS 1", out2)

    def test_19_子进程读到证据立场(self):
        db = temp_db()
        run_py(f"""
import sys; sys.dont_write_bytecode=True
sys.path.insert(0, {str(ROOT)!r})
import intel_store as S
st = S.IntelStore({db!r})
src = st.upsert_source("bbc.co.uk")
r1 = st.upsert_raw_item(src, url="u1", content_hash="h1")
r2 = st.upsert_raw_item(src, url="u2", content_hash="h2")
cid = st.upsert_claim(claim_key="k#A", claim_text="t")
st.add_evidence(cid, stance="SUPPORTS", raw_id=r1, independence_group="bbc")
st.add_evidence(cid, stance="CONTRADICTS", raw_id=r2, independence_group="sky")
st.close()
""")
        rc, out = run_py(f"""
import sys; sys.dont_write_bytecode=True
sys.path.insert(0, {str(ROOT)!r})
import intel_store as S
st = S.IntelStore({db!r}, create=False)
st_ = st.get_claim_by_key("k#A")
print("STATUS", st_["claim_status"])
print("N", len(st.evidence_for_claim(st_["claim_id"])))
st.close()
""")
        self.assertEqual(rc, 0, out)
        self.assertIn("STATUS CONFLICTING", out)
        self.assertIn("N 2", out)


class DamageTest(unittest.TestCase):
    def test_20_损坏文件不被静默重建(self):
        d = temp_db()
        with open(d, "wb") as fh:
            fh.write(b"this is definitely not a sqlite database")
        with self.assertRaises(S.StoreError):
            S.IntelStore(d)

    def test_21_不存在的库create_False时报错(self):
        with self.assertRaises(S.StoreError):
            S.IntelStore(temp_db("nope.db"), create=False)

    def test_22_缺表旧库可自动补齐(self):
        """旧库（user_version=0）应当能通过 DDL 补齐，不丢已有数据。"""
        d = temp_db()
        conn = sqlite3.connect(d)
        conn.execute("CREATE TABLE sources (source_id TEXT PRIMARY KEY, domain TEXT)")
        conn.execute("INSERT INTO sources VALUES ('src_old', 'old.com')")
        conn.commit()
        conn.close()
        with S.IntelStore(d) as st:
            self.assertIn("claims", st.tables())
            row = st._conn.execute("SELECT domain FROM sources").fetchone()
            self.assertEqual(row[0], "old.com")

    def test_23_高版本库拒绝降级(self):
        d = temp_db()
        conn = sqlite3.connect(d)
        conn.execute(f"PRAGMA user_version={S.SCHEMA_VERSION + 5}")
        conn.commit()
        conn.close()
        with self.assertRaises(S.StoreError):
            S.IntelStore(d)


class RelationshipAndDraftTest(StoreCase):
    def test_24_无证据的关系写不进去(self):
        a = self.store.upsert_entity(entity_type="PERSON", canonical_name="A")
        b = self.store.upsert_entity(entity_type="CLUB", canonical_name="B")
        with self.assertRaises(S.StoreConflict):
            self.store.upsert_relationship(a, "PLAYS_FOR", b)

    def test_25_带证据的关系可写入且幂等(self):
        a = self.store.upsert_entity(entity_type="PERSON", canonical_name="A")
        b = self.store.upsert_entity(entity_type="CLUB", canonical_name="B")
        refs = [{"claim_id": "c1", "evidence_ids": ["e1"]}]
        r1 = self.store.upsert_relationship(a, "PLAYS_FOR", b, evidence_refs=refs)
        r2 = self.store.upsert_relationship(a, "PLAYS_FOR", b, evidence_refs=refs)
        self.assertEqual(r1, r2)
        self.assertEqual(self.store.counts()["relationships"], 1)

    def test_26_别名冲突抛错不覆盖(self):
        a = self.store.upsert_entity(entity_type="PERSON", canonical_name="A",
                                     aliases=["pedro"])
        with self.assertRaises(S.StoreConflict):
            self.store.upsert_entity(entity_type="PERSON", canonical_name="B",
                                     aliases=["Pedro"])

    def test_27_草稿非法迁移被拒绝(self):
        d = self.store.create_draft(event_id="ev1", platform="telegram",
                                    title="t", content="c")
        with self.assertRaises(S.StoreConflict):
            self.store.transition_draft(d, "PUBLISHED")

    def test_28_草稿改版保留历史(self):
        d = self.store.create_draft(event_id="ev1", platform="telegram",
                                    title="t", content="v1")
        self.store.transition_draft(d, "PENDING_REVIEW")
        self.store.revise_draft(d, content="v2", note="edit")
        revs = self.store.draft_revisions(d)
        self.assertEqual([r["revision_number"] for r in revs], [1, 2])
        self.assertEqual(revs[0]["content"], "v1")

    def test_29_预测Outcome只追加不覆盖(self):
        p = self.store.create_prediction(question="q", forecast="f",
                                         probability=0.5, snapshot={"a": 1},
                                         created_at="2026-11-16T00:00:00+00:00")
        self.store.record_outcome(p["prediction_id"], outcome="HIT")
        with self.assertRaises(S.StoreConflict):
            self.store.record_outcome(p["prediction_id"], outcome="MISS")

    def test_30_信号幂等键生效(self):
        a, created_a = self.store.emit_signal(signal_type="NEW_EVENT",
                                              idempotency_key="k1")
        b, created_b = self.store.emit_signal(signal_type="NEW_EVENT",
                                              idempotency_key="k1")
        self.assertTrue(created_a)
        self.assertFalse(created_b)
        self.assertEqual(a, b)
        self.assertEqual(self.store.counts()["signals"], 1)


if __name__ == "__main__":
    unittest.main()
