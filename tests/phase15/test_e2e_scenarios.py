"""LINE E / 端到端场景测试（PHASE-15）。

直接调用 `tools/phase15/e2e_scenarios.py` 的检查逻辑，保证"报告里的
11 个场景通过"与"测试能复现"是同一份代码，而不是两套各说各话。
"""

import os
import shutil
import tempfile
import unittest

import tools.phase15.e2e_scenarios as SC

# CI 上由 tools/ci_fixtures/phase14_baseline.py 生成结构等价隔离库并注入路径。
# 本地未设置环境变量时仍使用原有 PHASE-14 交付库，行为不变。
# skipUnless 的条件与理由不做任何修改：基线不在位就仍然 SKIP，不伪造 PASS。
BASELINE = (os.environ.get("FIO_P14_BASELINE")
            or r"D:\英超\deliverables\FIO-PHASE-14-EXECUTION-01\db\chain14.db")


class T1_FixtureScenarios(unittest.TestCase):
    """构造场景不依赖真实基线，任何环境都应通过。"""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="p15_sc_")
        self.db = os.path.join(self.dir, "fixture.db")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_all_fixture_scenarios_pass(self):
        rows = SC.check_fixture(self.db)
        fails = [r for r in rows if r["status"] != "PASS"]
        self.assertEqual(fails, [], f"构造场景未通过：{fails}")
        ids = {r["id"] for r in rows}
        self.assertEqual(ids, {"S02", "S03", "S04", "S08", "S09", "S10", "S11"},
                         "构造场景清单应与声明一致（缺一个都算覆盖不全）")

    def test_three_independent_publishers_not_folded(self):
        rows = {r["id"]: r for r in SC.check_fixture(self.db)}
        self.assertIn("event_publishers=3", rows["S03"]["detail"])

    def test_reprint_is_folded_but_original_is_not(self):
        rows = {r["id"]: r for r in SC.check_fixture(self.db)}
        self.assertIn("event_publishers=2", rows["S04"]["detail"])
        self.assertIn("raw_domains=3", rows["S04"]["detail"],
                      "3 个域名但只有 2 个独立来源，差额就是转载折叠")

    def test_failed_approval_leaves_no_partial_state(self):
        rows = {r["id"]: r for r in SC.check_fixture(self.db)}
        self.assertIn("未变", rows["S10"]["detail"])
        self.assertIn("未增量", rows["S10"]["detail"])


@unittest.skipUnless(os.path.exists(BASELINE), "PHASE-14 基线库不在位")
class T2_RealReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tools.phase15.e2e_replay as RP
        cls.dir = tempfile.mkdtemp(prefix="p15_rp_")
        cls.replay_db = os.path.join(cls.dir, "replay.db")
        cls.rep = RP.run(BASELINE, cls.replay_db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_integrity_ok(self):
        self.assertTrue(self.rep["integrity"]["ok"],
                        self.rep["integrity"])

    def test_idempotent(self):
        self.assertTrue(self.rep["idempotent"]["same"],
                        "两次回放的统计必须完全一致")

    def test_all_evidence_replayed(self):
        st = self.rep["fact_stats"]
        self.assertEqual(st["evidence_linked"], 49)
        self.assertEqual(st["claims_linked"], 43)

    def test_legacy_and_modern_agree(self):
        self.assertEqual(self.rep["side_by_side"]["diff"], 0,
                         "新旧查询口径应一致；有差异必须在报告里逐条解释")

    def test_real_scenarios_pass(self):
        import fact_store as FS
        fs = FS.open_with_facts(self.replay_db)
        try:
            rows = SC.check_real(fs)
        finally:
            fs.close()
        fails = [r for r in rows if r["status"] != "PASS"]
        self.assertEqual(fails, [], f"真实场景未通过：{fails}")
        self.assertEqual({r["id"] for r in rows}, {"S01", "S05", "S06", "S07"})


if __name__ == "__main__":
    unittest.main()
