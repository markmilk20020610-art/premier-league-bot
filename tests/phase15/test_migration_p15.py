"""LINE D / 迁移与回滚验证测试（PHASE-15）。"""

import os
import shutil
import sqlite3
import tempfile
import unittest

import intel_store as S
import tools.phase15.migration_p15 as MG


class T1_Plan(unittest.TestCase):
    def test_collects_seven_tables(self):
        plan = MG.collect()
        expected = {"facts", "fact_claims", "fact_evidence", "fact_events",
                    "fact_edges", "fact_history", "fact_id_map",
                    "fact_conflicts", "fact_meta", "event_evidence",
                    "event_evidence_history", "event_support",
                    "event_support_detail", "candidate_history",
                    "candidate_audit_archive", "candidate_audit_archive_batch"}
        self.assertTrue(expected.issubset(set(plan["tables"])),
                        f"缺表：{sorted(expected - set(plan['tables']))}")

    def test_sql_contains_every_table(self):
        sql = MG.render_sql(MG.collect())
        for t in MG.collect()["tables"]:
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {t}", sql)

    def test_sql_is_pure_addition(self):
        sql = MG.render_sql(MG.collect()).upper()
        for bad in ("ALTER TABLE", "DROP TABLE", "UPDATE ", "DELETE FROM"):
            self.assertNotIn(bad, sql, f"正式 DDL 里不得出现 {bad}")


class T2_ApplyRollback(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_mg_")
        self.db = os.path.join(self.dir, "fresh.db")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_apply_on_empty_db(self):
        rep = MG.apply(self.db)
        self.assertGreater(len(rep["tables_added"]), 10)
        self.assertFalse(rep["nothing_new"])

    def test_second_apply_creates_nothing(self):
        MG.apply(self.db)
        again = MG.apply(self.db)
        self.assertEqual(again["tables_added"], [])
        self.assertEqual(again["indexes_added"], [])
        self.assertTrue(again["nothing_new"])

    def test_rollback_removes_only_created(self):
        before = MG._objects(self.db)
        MG.apply(self.db)
        rb = MG.rollback(self.db)
        after = MG._objects(self.db)
        self.assertTrue(rb["rolled_back"])
        self.assertEqual(sorted(after["tables"]), sorted(before["tables"]),
                         "回滚后应回到迁移前的对象集合（空库即空集）")
        self.assertNotIn("facts", after["tables"])

    def test_rollback_without_record_is_noop(self):
        rep = MG.rollback(self.db)
        self.assertFalse(rep["rolled_back"])

    def test_preexisting_tables_survive_rollback(self):
        """库上已有 fact 表时，回滚不得把它删掉（那是回放阶段建的）。"""
        st = S.open_store(self.db)
        st.close()
        import fact_store as FS
        fs = FS.open_with_facts(self.db)
        fs.close()
        before = MG._objects(self.db)
        self.assertIn("facts", before["tables"])
        MG.apply(self.db)
        MG.rollback(self.db)
        after = MG._objects(self.db)
        self.assertIn("facts", after["tables"], "既有 fact 表被误删")
        self.assertEqual(sorted(after["tables"]), sorted(before["tables"]))


class T3_VerifyOnCopy(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_mgc_")
        self.db = os.path.join(self.dir, "src.db")
        st = S.open_store(self.db)
        sid = st.upsert_source("bbc.co.uk")
        st.upsert_claim(claim_key="x#OTHER", claim_text="t",
                        predicate="OTHER", subject_key="x")
        st.upsert_raw_item(sid, url="u", title="t",
                           published_at="2026-11-18T10:00:00Z")
        st.close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_verify_ok_and_data_preserved(self):
        work = os.path.join(self.dir, "work.db")
        rep = MG.verify_on_copy(self.db, work)
        self.assertTrue(rep["ok"], rep)
        self.assertTrue(rep["existing_data_unchanged"])
        self.assertTrue(rep["restored_exactly"])
        self.assertGreater(rep["tables_added"], 10)

    def test_source_db_untouched(self):
        conn = sqlite3.connect(self.db)
        try:
            n_before = conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
        finally:
            conn.close()
        work = os.path.join(self.dir, "work2.db")
        MG.verify_on_copy(self.db, work)
        conn = sqlite3.connect(self.db)
        try:
            n_after = conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
            tabs = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")]
        finally:
            conn.close()
        self.assertEqual(n_before, n_after)
        self.assertNotIn("facts", tabs, "验证过程不得在源库上建 P15 表")


if __name__ == "__main__":
    unittest.main()
