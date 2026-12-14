"""FIO-PHASE-14 LINE E 任务一：Entity 规范键统一（只设计 + 隔离验证）。

本批**不迁移**历史库、不改 Schema。因此这里验证的是：
  · 规范键函数是纯函数、可复算、不分表；
  · 旧键 → 规范键的映射能覆盖短键（靠产出该键的那条正则，不是字符串规则）；
  · 冲突能报出来而不是被自动合并；
  · 重写只在副本上执行，源库零写入；
  · 回滚能把副本还原成重写前状态。
"""

import os
import shutil
import sqlite3
import tempfile
import unittest

import entity_key as ek
import intel_store as S


class CanonicalKeyTest(unittest.TestCase):
    def test_spaces_removed(self):
        self.assertEqual(ek.canonical_key("Manchester City"), "manchestercity")

    def test_punctuation_removed(self):
        self.assertEqual(ek.canonical_key("Manchester-City"), "manchestercity")
        self.assertEqual(ek.canonical_key("Manchester  City FC"), "manchestercityfc")

    def test_case_folded(self):
        self.assertEqual(ek.canonical_key("MANCHESTER CITY"),
                         ek.canonical_key("manchester city"))

    def test_empty_and_none(self):
        self.assertEqual(ek.canonical_key(None), "")
        self.assertEqual(ek.canonical_key("   "), "")

    def test_two_tables_share_one_form(self):
        # 这正是 PHASE-13 的病根：entities.normalize 留空格，
        # claims 的键不留，两者永远对不上。
        self.assertEqual(ek.canonical_key("West Bromwich Albion"),
                         "westbromwichalbion")


class MappingTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="fio_p14_ek_")
        self.path = os.path.join(self.dir, "t.db")
        self.store = S.open_store(self.path)
        self.store.upsert_entity(entity_type="CLUB",
                                 canonical_name="Manchester City",
                                 aliases=["Man City", "MCFC"])
        self.store.upsert_entity(entity_type="CLUB",
                                 canonical_name="Manchester United")

    def tearDown(self):
        try:
            self.store.close()
        except Exception:                        # noqa: BLE001
            pass
        shutil.rmtree(self.dir, ignore_errors=True)

    def _claim(self, key, predicate="OTHER"):
        return self.store.upsert_claim(claim_key=f"{key}#{predicate}",
                                       claim_text=f"claim {key}",
                                       predicate=predicate, subject_key=key)

    def test_short_key_resolves_via_pattern(self):
        # mancity 与 Manchester City 之间没有字符串关系，只能靠正则
        self._claim("mancity")
        rep = ek.build_mapping(self.store)
        hit = [m for m in rep["mapping"] if m["old_key"] == "mancity"]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0]["new_key"], "manchestercity")
        self.assertTrue(hit[0]["method"].startswith("PATTERN:"))

    def test_bare_key_resolves_via_equality(self):
        self._claim("manchester city")
        rep = ek.build_mapping(self.store)
        hit = [m for m in rep["mapping"] if m["old_key"] == "manchester city"]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0]["method"], "KEY_EQUALS_CANONICAL")

    def test_unknown_key_stays_unmapped(self):
        self._claim("someclubthatdoesnotexist")
        rep = ek.build_mapping(self.store)
        self.assertEqual([u["key"] for u in rep["unmapped"]],
                         ["someclubthatdoesnotexist"])
        self.assertEqual(rep["stats"]["mapped"], 0)

    def test_person_key_is_not_forced_into_club(self):
        # p: 前缀的人物键按设计不映射到俱乐部实体
        self._claim("p:toddboehly")
        rep = ek.build_mapping(self.store)
        self.assertEqual(rep["stats"]["mapped"], 0)
        self.assertEqual(len(rep["unmapped"]), 1)

    def test_same_entity_multiple_old_keys_reported(self):
        self._claim("mancity")
        self._claim("manchester city")
        rep = ek.build_mapping(self.store)
        self.assertEqual(rep["stats"]["multi_key_entities"], 1)
        self.assertEqual(len(rep["multi_key_entities"][0]["old_keys"]), 2)

    def test_two_entities_same_key_is_conflict(self):
        mapping = [
            {"old_key": "mancity", "new_key": "manchestercity", "entity_id": "ent_a"},
            {"old_key": "mcfc", "new_key": "manchestercity", "entity_id": "ent_b"},
        ]
        rep = ek.report_conflicts(mapping)
        self.assertEqual(len(rep["conflicts"]), 1)
        self.assertEqual(rep["conflicts"][0]["kind"], "MULTI_ENTITY_SAME_KEY")
        self.assertEqual(rep["conflicts"][0]["entity_ids"], ["ent_a", "ent_b"])

    def test_one_entity_many_keys_is_not_a_conflict(self):
        mapping = [
            {"old_key": "mancity", "new_key": "manchestercity", "entity_id": "ent_a"},
            {"old_key": "mcfc", "new_key": "manchestercity", "entity_id": "ent_a"},
        ]
        rep = ek.report_conflicts(mapping)
        self.assertEqual(rep["conflicts"], [])

    def test_rewrite_detects_collision_without_merging(self):
        # mancity#OTHER 与 manchestercity#OTHER 会撞成同一个 key。
        # 它们是不是同一条 claim 属于事实粒度决策，这里只报不改。
        self._claim("mancity")
        self._claim("manchestercity")
        rep = ek.build_mapping(self.store)
        sim = ek.simulate_rewrite(self.store, rep)
        self.assertEqual(sim["claims"], 2)
        self.assertEqual(sim["changed"], 1)
        self.assertEqual(len(sim["collisions"]), 1)
        self.assertEqual(len(sim["collisions"][0]["claim_ids"]), 2)


class ApplyOnCopyTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="fio_p14_ekcopy_")
        self.src = os.path.join(self.dir, "src.db")
        self.dst = os.path.join(self.dir, "dst.db")
        self.bak = os.path.join(self.dir, "src_backup.db")
        st = S.open_store(self.src)
        st.upsert_entity(entity_type="CLUB", canonical_name="Manchester City")
        sid = st.upsert_source("bbc.co.uk")
        for key in ("mancity", "manchester city"):
            cid = st.upsert_claim(claim_key=f"{key}#OTHER",
                                  claim_text=f"claim {key}",
                                  predicate="OTHER", subject_key=key)
            raw = st.upsert_raw_item(sid, url=f"https://bbc.co.uk/{key}",
                                     title=f"title {key}", published_at="2026-11-18T10:00:00Z",
                                     content_hash=f"h-{key}")
            st.add_evidence(cid, stance="SUPPORTS", source_id=sid, raw_id=raw,
                            independence_group="bbc.co.uk")
            st.upsert_event(event_id="evt_1", title="event")
            st.link_event_claims("evt_1", [cid])
        st.close()                       # 关库 = WAL checkpoint，冷拷贝才完整
        shutil.copy2(self.src, self.bak)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _mapping(self):
        st = S.open_store(self.src)
        try:
            return ek.build_mapping(st)
        finally:
            st.close()

    def test_refuses_to_write_on_source(self):
        with self.assertRaises(ValueError):
            ek.apply_on_copy(self.src, self.src, {"mapping": []})

    def test_source_is_not_modified(self):
        before = os.path.getsize(self.src)
        ek.apply_on_copy(self.src, self.dst, self._mapping())
        self.assertEqual(os.path.getsize(self.src), before)
        con = sqlite3.connect(self.src)
        try:
            keys = [r[0] for r in con.execute(
                "SELECT claim_key FROM claims ORDER BY claim_key")]
        finally:
            con.close()
        self.assertIn("mancity#OTHER", keys)

    def test_copy_rewrite_keeps_references(self):
        rep = ek.apply_on_copy(self.src, self.dst, self._mapping())
        self.assertEqual(rep["refs"]["orphan_evidence"], 0)
        self.assertEqual(rep["refs"]["orphan_event_claims"], 0)
        self.assertEqual(rep["refs"]["claims"], 2)
        self.assertEqual(rep["changed"], 1, "只有 mancity 需要改，另一条本来就是规范键")
        con = sqlite3.connect(self.dst)
        try:
            keys = [r[0] for r in con.execute(
                "SELECT claim_key FROM claims ORDER BY claim_key")]
            subs = [r[0] for r in con.execute(
                "SELECT subject_key FROM claims ORDER BY claim_key")]
        finally:
            con.close()
        self.assertEqual(keys, ["manchester city#OTHER", "manchestercity#OTHER"])
        self.assertEqual(subs, ["manchester city", "manchestercity"])

    def test_collision_is_skipped_not_merged(self):
        st = S.open_store(self.src)
        try:
            st.upsert_claim(claim_key="manchestercity#OTHER",
                            claim_text="dup", predicate="OTHER",
                            subject_key="manchestercity")
        finally:
            st.close()
        shutil.copy2(self.src, self.bak)
        rep = ek.apply_on_copy(self.src, self.dst, self._mapping())
        # mancity#OTHER 与 manchester city#OTHER 都想变成 manchestercity#OTHER，
        # 而这条键已被第三条 claim 占用 → 两条都跳过，一条也不合。
        self.assertEqual(rep["skipped_collision"], 2)
        self.assertEqual(rep["changed"], 0)
        con = sqlite3.connect(self.dst)
        try:
            n = con.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
        finally:
            con.close()
        self.assertEqual(n, 3, "撞键时跳过而不是合并，claim 条数不能变")

    def test_rollback_restores_copy(self):
        ek.apply_on_copy(self.src, self.dst, self._mapping())
        con = sqlite3.connect(self.dst)
        try:
            changed = [r[0] for r in con.execute(
                "SELECT claim_key FROM claims WHERE claim_key LIKE 'manchestercity#%'")]
        finally:
            con.close()
        self.assertEqual(len(changed), 1)

        ek.rollback(self.dst, self.bak)
        con = sqlite3.connect(self.dst)
        try:
            keys = [r[0] for r in con.execute(
                "SELECT claim_key FROM claims ORDER BY claim_key")]
        finally:
            con.close()
        self.assertEqual(keys, ["manchester city#OTHER", "mancity#OTHER"],
                         "回滚后必须与重写前逐字一致")

    def test_rollback_without_backup_raises(self):
        with self.assertRaises(FileNotFoundError):
            ek.rollback(self.dst, os.path.join(self.dir, "nope.db"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
