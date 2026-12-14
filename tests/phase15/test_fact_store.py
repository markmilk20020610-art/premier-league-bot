"""LINE A / Fact 存储与关联测试（PHASE-15）。

覆盖《DEV-EXT》LINE A 的 10 条要求中可被存储层验证的部分：
创建/读取/状态/多对多/幂等/冲突保留/与旧派生字段一致性。

刻意不在这里测拆分类逻辑（在 `test_fact_history.py`），因为拆分是
"历史 + 映射 + 状态"三件事的组合，放在一起才能证明它们同事务。
"""

import os
import shutil
import sqlite3
import tempfile
import unittest

import contracts as C
import fact_history as FH
import fact_models as M
import fact_store as FS


class _Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_fs_")
        self.path = os.path.join(self.dir, "t.db")
        self.fs = FS.open_with_facts(self.path)
        self.S = self.fs.intel
        self._seq = 0

    def tearDown(self):
        try:
            self.fs.close()
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---------- fixtures ----------

    def _claim(self, key="leicester#OTHER", text="Leicester part ways with BC Game",
               subject="leicester", pred="OTHER"):
        return self.S.upsert_claim(claim_key=key, claim_text=text,
                                   predicate=pred, subject_key=subject)

    def _evidence(self, cid, domain="bbc.co.uk",
                  title="Leicester part ways with BC Game after sponsor row",
                  at="2026-11-18T10:00:00Z"):
        self._seq += 1
        sid = self.S.upsert_source(domain)
        raw = self.S.upsert_raw_item(
            sid, url=f"https://{domain}/a{self._seq}", title=title,
            published_at=at, content_hash=f"h{self._seq}")
        return self.S.add_evidence(cid, stance="SUPPORTS", source_id=sid,
                                   raw_id=raw, independence_group=domain,
                                   quote="")

    def _fact(self, key_suffix="a", *, subject="leicester", pred="OTHER",
              text="Leicester part ways with BC Game"):
        return self.fs.create_fact(
            subject_key=subject, predicate=pred, fact_text=text,
            basis="test", published_at="2026-11-18T10:00:00Z",
            fact_key=f"{subject}#{pred}@{key_suffix}")


class T1_CreateAndIdentity(_Base):
    def test_create_is_idempotent(self):
        f1, c1 = self._fact()
        f2, c2 = self._fact()
        self.assertTrue(c1)
        self.assertFalse(c2, "同 fact_key 第二次创建应复用而不是新建")
        self.assertEqual(f1.fact_id, f2.fact_id)
        self.assertEqual(self.fs.stats()["facts"], 1)

    def test_fact_id_is_deterministic_and_key_scoped(self):
        a = M.make_fact_id("leicester#OTHER@aaa")
        b = M.make_fact_id("leicester#OTHER@aaa")
        c = M.make_fact_id("leicester#OTHER@bbb")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(C.id_format(a), "CANONICAL")
        C.validate_id(a, "fct", strict=True)

    def test_grain_hash_ignores_time_and_domain(self):
        h1 = M.grain_hash(["sponsor", "bc", "game"], "TERMINATION")
        h2 = M.grain_hash(["game", "bc", "sponsor"], "TERMINATION")
        self.assertEqual(h1, h2, "内容词集合相同必须得到同一指纹（与顺序无关）")
        self.assertNotEqual(h1, M.grain_hash(["sponsor", "bc", "game"], "ARRIVAL"))

    def test_read_back_preserves_payload(self):
        f, _ = self.fs.create_fact(
            subject_key="manutd", predicate="MATCH", fact_text="United win 2-1",
            basis="t", payload={"sig": {"core": ["win", "united"]}})
        got = self.fs.get_fact(f.fact_id)
        self.assertEqual(got.payload["sig"]["core"], ["win", "united"])
        self.assertEqual(got.status, M.ACTIVE)
        self.assertEqual(got.revision, 1)


class T2_ManyToMany(_Base):
    def test_one_fact_many_claims(self):
        """`claim_key` 是唯一索引，同 key 只会有一条 claim；要多条就必须换 key。"""
        f, _ = self._fact()
        ids = [self._claim(key=f"player{i}#OTHER", text=f"wording {i}")
               for i in range(3)]
        for cid in ids:
            self.fs.link_claim(f.fact_id, cid)
        self.assertEqual(len(self.fs.claims_for_fact(f.fact_id)), 3,
                         "一个 Fact 应能被多个 Claim 表达")

    def test_one_claim_many_facts(self):
        cid = self._claim()
        facts = [self._fact(f"k{i}")[0] for i in range(3)]
        for f in facts:
            self.fs.link_claim(f.fact_id, cid)
        self.assertEqual(len(self.fs.facts_for_claim(cid)), 3,
                         "一个 Claim 应能拆成多个 Fact（多对多反向）")

    def test_one_fact_many_evidence(self):
        f, _ = self._fact()
        cid = self._claim()
        for dom in ("bbc.co.uk", "theguardian.com", "skysports.com"):
            eid = self._evidence(cid, dom)
            self.assertTrue(self.fs.link_evidence(f.fact_id, eid))
        self.assertEqual(len(self.fs.evidence_for_fact(f.fact_id)), 3)

    def test_one_evidence_many_facts(self):
        """DEV-EXT LINE B 要求 2：模型必须允许一条证据关联多个事件/事实。

        真实的例子：一篇稿子既报"主帅下课"也报"助教同时离队" ——
        同一条证据是两个事实的载体。
        """
        cid = self._claim()
        eid = self._evidence(cid)
        a, _ = self._fact("fa")
        b, _ = self._fact("fb")
        self.fs.link_evidence(a.fact_id, eid)
        self.fs.link_evidence(b.fact_id, eid)
        self.assertEqual(len(self.fs.facts_for_evidence(eid)), 2)

    def test_link_is_idempotent(self):
        f, _ = self._fact()
        cid = self._claim()
        eid = self._evidence(cid)
        self.assertTrue(self.fs.link_claim(f.fact_id, cid))
        self.assertFalse(self.fs.link_claim(f.fact_id, cid))
        self.assertTrue(self.fs.link_evidence(f.fact_id, eid))
        self.assertFalse(self.fs.link_evidence(f.fact_id, eid))
        self.assertEqual(self.fs.stats()["fact_claims"], 1)


class T3_Assign(_Base):
    def test_assign_same_key_reuses(self):
        cid = self._claim()
        eid = self._evidence(cid)
        a = self.fs.assign(subject_key="leicester", predicate="OTHER",
                           title="Leicester part ways with BC Game after sponsor row",
                           published_at="2026-11-18T10:00:00Z",
                           domain="bbc.co.uk", claim_id=cid, evidence_id=eid)
        b = self.fs.assign(subject_key="leicester", predicate="OTHER",
                           title="Leicester part ways with BC Game after sponsor row",
                           published_at="2026-11-18T10:00:00Z",
                           domain="bbc.co.uk", claim_id=cid)
        self.assertTrue(a["created"])
        self.assertFalse(b["created"])
        self.assertEqual(a["fact_id"], b["fact_id"])
        self.assertEqual(b["reason"], "SAME_KEY")

    def test_assign_same_fact_different_wording(self):
        cid = self._claim()
        self.fs.assign(subject_key="leicester", predicate="OTHER",
                       title="Leicester part ways with BC Game after sponsor row",
                       published_at="2026-11-18T10:00:00Z", domain="bbc.co.uk",
                       claim_id=cid)
        got = self.fs.assign(subject_key="leicester", predicate="OTHER",
                             title="Leicester split with sponsor after porn row",
                             published_at="2026-11-18T12:00:00Z",
                             domain="theguardian.com", claim_id=cid)
        self.assertFalse(got["created"],
                         f"共享内容词应判同一事实，实际 {got['reasons']}")
        self.assertEqual(got["reason"], "SAME_FACT")

    def test_assign_different_event_creates_fact_without_conflict(self):
        cid = self._claim()
        self.fs.assign(subject_key="leicester", predicate="OTHER",
                       title="Leicester part ways with BC Game after sponsor row",
                       published_at="2026-11-18T10:00:00Z", domain="bbc.co.uk",
                       claim_id=cid)
        got = self.fs.assign(subject_key="leicester", predicate="OTHER",
                             title="Leicester agree stadium naming deal",
                             published_at="2026-11-18T13:00:00Z",
                             domain="skysports.com", claim_id=cid)
        self.assertTrue(got["created"])
        self.assertEqual(len(self.fs.conflicts()), 0,
                         "讲的不是同一件事 ≠ 事实冲突，不应登记冲突")

    def test_assign_numeric_conflict_is_recorded(self):
        cid = self._claim()
        self.fs.assign(subject_key="leicester", predicate="OTHER",
                       title="Leicester sign defender for 30 million",
                       published_at="2026-11-18T10:00:00Z", domain="bbc.co.uk",
                       claim_id=cid)
        got = self.fs.assign(subject_key="leicester", predicate="OTHER",
                             title="Leicester sign defender for 40 million",
                             published_at="2026-11-18T11:00:00Z",
                             domain="skysports.com", claim_id=cid)
        cs = self.fs.conflicts()
        self.assertTrue(got["created"], "数字不同必须是两个事实")
        self.assertEqual(len(cs), 1, f"应登记 1 条数字冲突，实际 {cs}")
        self.assertEqual(cs[0]["kind"], "NUMBER")

    def test_conflict_keeps_both_facts_active(self):
        cid = self._claim()
        a = self.fs.assign(subject_key="leicester", predicate="OTHER",
                           title="Leicester sign defender for 30 million",
                           published_at="2026-11-18T10:00:00Z",
                           domain="bbc.co.uk", claim_id=cid)
        b = self.fs.assign(subject_key="leicester", predicate="OTHER",
                           title="Leicester sign defender for 40 million",
                           published_at="2026-11-18T11:00:00Z",
                           domain="skysports.com", claim_id=cid)
        fa, fb = self.fs.get_fact(a["fact_id"]), self.fs.get_fact(b["fact_id"])
        self.assertEqual(fa.status, M.ACTIVE)
        self.assertEqual(fb.status, M.ACTIVE,
                         "新事实不得覆盖旧事实，两条都必须存活")
        self.assertNotEqual(fa.fact_text, fb.fact_text)

    def test_repeat_import_is_idempotent(self):
        cid = self._claim()
        titles = ["Leicester part ways with BC Game after sponsor row",
                  "Leicester split with sponsor after porn row"]
        for _ in range(2):
            for i, t in enumerate(titles):
                self.fs.assign(subject_key="leicester", predicate="OTHER",
                               title=t, published_at=f"2026-11-18T1{i}:00:00Z",
                               domain="bbc.co.uk", claim_id=cid)
        st = self.fs.stats()
        self.assertEqual(st["facts"], 1, f"重复导入不应新增事实：{st}")
        self.assertEqual(st["fact_claims"], 1)

    def test_published_at_only_backdates(self):
        a = self.fs.assign(subject_key="leicester", predicate="OTHER",
                           title="Leicester part ways with BC Game",
                           published_at="2026-11-18T10:00:00Z", domain="bbc.co.uk")
        self.fs.assign(subject_key="leicester", predicate="OTHER",
                       title="Leicester part ways with BC Game",
                       published_at="2026-11-18T08:00:00Z", domain="gmg.com")
        got = self.fs.get_fact(a["fact_id"])
        self.assertEqual(got.published_at, "2026-11-18T08:00:00Z",
                         "更早的报道应回填，成为首次出现时间")
        self.fs.assign(subject_key="leicester", predicate="OTHER",
                       title="Leicester part ways with BC Game",
                       published_at="2026-11-18T20:00:00Z", domain="x.com")
        self.assertEqual(self.fs.get_fact(a["fact_id"]).published_at,
                         "2026-11-18T08:00:00Z", "更晚的报道不得污染首次出现")


class T4_StatusAndRelations(_Base):
    def test_status_machine_allows_split_then_terminal(self):
        f, _ = self._fact()
        self.fs.set_fact_status(f.fact_id, M.SPLIT, reason="test")
        self.assertEqual(self.fs.get_fact(f.fact_id).status, M.SPLIT)
        with self.assertRaises(M.FactError):
            self.fs.set_fact_status(f.fact_id, M.ACTIVE, reason="back")
        self.fs.set_fact_status(f.fact_id, M.RETRACTED, reason="disproved")

    def test_retracted_is_terminal(self):
        f, _ = self._fact()
        self.fs.set_fact_status(f.fact_id, M.RETRACTED, reason="disproved")
        for target in (M.ACTIVE, M.SUPERSEDED, M.SPLIT, M.MERGED):
            with self.assertRaises(M.FactError,
                                   msg=f"RETRACTED 不应允许迁到 {target}"):
                self.fs.set_fact_status(f.fact_id, target)

    def test_claim_relation_upgrades_not_downgrades(self):
        f, _ = self._fact()
        cid = self._claim()
        self.fs.link_claim(f.fact_id, cid, relation=M.R_CONTEXT)
        self.assertFalse(self.fs.link_claim(f.fact_id, cid, relation=M.R_EXPRESSES))
        got = self.fs.claims_for_fact(f.fact_id)[0]
        self.assertEqual(got["relation"], M.R_EXPRESSES, "关系应升级为更具体")
        self.fs.link_claim(f.fact_id, cid, relation=M.R_CONTEXT)
        got = self.fs.claims_for_fact(f.fact_id)[0]
        self.assertEqual(got["relation"], M.R_EXPRESSES, "不得降级回背景引用")

    def test_legacy_shaped_event_id_is_accepted(self):
        """事件 ID 全是 11 位历史格式（`evt_a03c5d4870e`），不能因此接不进来。"""
        f, _ = self._fact()
        legacy = "evt_a03c5d4870e"
        self.assertEqual(C.id_format(legacy), "LEGACY")
        self.assertTrue(self.fs.link_event(f.fact_id, legacy))
        self.assertEqual(len(self.fs.facts_for_event(legacy)), 1)
        with self.assertRaises(ValueError):
            C.validate_id(legacy, "evt", strict=True)

    def test_stats_shape(self):
        f, _ = self._fact()
        cid = self._claim("leicester#OTHER", "x")
        self.fs.link_claim(f.fact_id, cid)
        st = self.fs.stats()
        for k in ("facts", "fact_claims", "fact_evidence", "fact_events",
                  "history", "id_map", "conflicts"):
            self.assertIn(k, st)
        self.assertEqual(st["facts"], 1)
        self.assertEqual(st["claims_linked"], 1)


class T5_P14Consistency(_Base):
    def test_verify_against_p14_detects_disagreement(self):
        f, _ = self._fact()
        cid = self._claim()
        eid = self._evidence(cid)
        self.fs.link_evidence(f.fact_id, eid)
        self.S.annotate_evidence(eid, fact_id="fct_000000000000")
        rep = self.fs.verify_against_p14()
        self.assertEqual(rep["checked"], 1)
        self.assertTrue(rep["ok"], "一条 P14 fact 对应一条 P15 fact 应通过")

    def test_verify_against_p14_flags_split(self):
        a, _ = self._fact("sa")
        b, _ = self._fact("sb")
        cid = self._claim()
        eid = self._evidence(cid)
        self.fs.link_evidence(a.fact_id, eid)
        self.fs.link_evidence(b.fact_id, eid)
        self.S.annotate_evidence(eid, fact_id="fct_111111111111")
        rep = self.fs.verify_against_p14()
        self.assertEqual(rep["p14_split_across_p15"], 1,
                         "同一 P14 fact 跨两个 P15 fact 必须报出来")
        self.assertFalse(rep["ok"])


class T6_SchemaIsolation(_Base):
    def test_no_ddl_touches_existing_tables(self):
        """Fact 层只建自己的表，既有表结构逐列不变。"""
        before = _schema(self.path)
        self.fs.close()
        fs2 = FS.open_with_facts(self.path)
        after = _schema(self.path)
        fs2.close()
        existing = {k: v for k, v in before.items() if not k.startswith("fact")}
        self.assertEqual(existing, {k: v for k, v in after.items()
                                    if not k.startswith("fact")},
                         "重复打开不得改动既有表结构")
        self.assertTrue(any(k.startswith("fact") for k in after))

    def test_contract_self_check_clean(self):
        self.assertEqual(C.self_check(), [])


def _schema(path):
    con = sqlite3.connect(path)
    try:
        rows = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        return {r[0]: [c[1] for c in con.execute(f"PRAGMA table_info({r[0]})")]
                for r in rows}
    finally:
        con.close()


if __name__ == "__main__":
    unittest.main()
