"""FIO-PHASE-01 · A 线测试：T4 / T5 / T3 / T2。

测试对象是本批新增的 a_engine 与 a_patches，不修改既有文件。
断言尽量落在「真实行为」上（调用既有函数、比对输出），而不是只看字段存在。
"""

import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bot                                    # noqa: E402
from tools.fio_run02.support import frozen_clock   # noqa: E402
from tools.phase01 import a_engine, a_patches, common   # noqa: E402


class InventoryTest(unittest.TestCase):
    """10 个目标函数的签名与调用方必须全部到位。"""

    @classmethod
    def setUpClass(cls):
        cls.inv = a_engine.function_inventory()["targets"]

    def test_01_all_targets_found(self):
        self.assertEqual(len(self.inv), 10)
        self.assertTrue(all(t["found"] for t in self.inv))

    def test_02_every_target_has_signature_and_returns(self):
        for t in self.inv:
            self.assertTrue(t["signature"].startswith(t["function"]))
            self.assertTrue(t["returns"])

    def test_03_call_sites_recorded(self):
        # _dedupe_items 至少被 fetch_rss_sources 调用一次
        dedupe = next(t for t in self.inv if t["function"] == "_dedupe_items")
        self.assertTrue(dedupe["call_sites"])
        self.assertTrue(any("fetch_rss_sources" in c["code"] or c["file"] == "bot.py"
                            for c in dedupe["call_sites"]))


class T4Test(unittest.TestCase):
    """逐条可观测：与原函数结果等价，且补齐被丢弃的条目。"""

    def setUp(self):
        self.clock = frozen_clock(bot, common.FROZEN_NOW)
        self.clock.__enter__()

    def tearDown(self):
        self.clock.__exit__(None, None, None)

    def test_04_dedupe_equals_original(self):
        kept, decisions = a_engine.dedupe_observed(a_engine.T4_ITEMS)
        self.assertEqual(len(kept), len([d for d in decisions if d["action"] == "KEEP"]))
        self.assertEqual(len(kept), len(bot._dedupe_items([dict(x) for x in a_engine.T4_ITEMS])))

    def test_05_dedupe_reason_codes_cover_both_paths(self):
        _kept, decisions = a_engine.dedupe_observed(a_engine.T4_ITEMS)
        reasons = {d["reason"] for d in decisions}
        self.assertIn("URL_DUPLICATE", reasons)
        self.assertIn("TITLE_DUPLICATE", reasons)
        self.assertIn("FIRST_OCCURRENCE", reasons)

    def test_06_dedupe_every_rejection_has_duplicate_of(self):
        _kept, decisions = a_engine.dedupe_observed(a_engine.T4_ITEMS)
        for d in decisions:
            if d["action"] == "REJECT":
                self.assertIsNotNone(d.get("duplicate_of"), d)

    def test_07_freshness_accounts_for_every_item(self):
        kept, unknown, decisions = a_engine.freshness_observed(a_engine.T4_ITEMS, 8.0)
        stale = [d for d in decisions if d["reason"] == "STALE_DROPPED"]
        self.assertEqual(len(kept) + unknown + len(stale), len(a_engine.T4_ITEMS))

    def test_08_original_silently_drops_stale(self):
        kept, unknown = bot._filter_by_freshness([dict(x) for x in a_engine.T4_ITEMS], 8.0)
        # 原函数只返回 kept 与 unknown，超龄条数完全看不到
        self.assertLess(len(kept) + unknown, len(a_engine.T4_ITEMS))
        _k, _u, decisions = a_engine.freshness_observed(a_engine.T4_ITEMS, 8.0)
        self.assertGreater(len([d for d in decisions if d["reason"] == "STALE_DROPPED"]), 0)

    def test_09_future_time_is_unknown_not_kept(self):
        _k, _u, decisions = a_engine.freshness_observed(a_engine.T4_ITEMS, 8.0)
        future = [d for d in decisions if d["reason"] == "FUTURE_TIME"]
        self.assertEqual(len(future), 1)
        self.assertEqual(future[0]["action"], "REJECT")


class T5Test(unittest.TestCase):
    """领域过滤：正例不误杀、反例被拒、缺口被记录。"""

    @classmethod
    def setUpClass(cls):
        cls.audit = a_engine.t5_audit()

    def test_10_football_never_falsely_rejected(self):
        self.assertEqual(self.audit["verdict"]["football_false_negative"], 0)

    def test_11_non_football_rejected_by_push_gate(self):
        self.assertEqual(self.audit["verdict"]["rejected_by_gate"],
                         self.audit["verdict"]["non_football_items"])
        self.assertGreaterEqual(self.audit["verdict"]["non_football_items"], 2)

    def test_12_football_only_source_skips_item_check(self):
        sun = self.audit["collector_runs"][0]
        self.assertEqual(sun["registry_scope"], "football_only")
        self.assertFalse(sun["requires_item_check"])
        self.assertEqual(sun["kept"], sun["input"])   # 全放行，含 F1
        self.assertTrue(any("F1" in x for x in sun["kept_labels"]))

    def test_13_mixed_sport_source_filters_per_item(self):
        sky = self.audit["collector_runs"][1]
        self.assertTrue(sky["requires_item_check"])
        self.assertLess(sky["kept"], sky["input"])

    def test_14_findings_have_evidence(self):
        self.assertGreaterEqual(len(self.audit["findings"]), 3)
        for f in self.audit["findings"]:
            self.assertTrue(f["evidence"])
            self.assertTrue(f["impact"])


class T3Test(unittest.TestCase):
    """人物错合：修好一个、不坏其他。"""

    @classmethod
    def setUpClass(cls):
        cls.matrix = a_engine.t3_matrix()
        cls.eq = a_engine.t3_equivalence()

    def test_15_single_surname_now_extracted(self):
        self.assertEqual(sorted(a_engine.person_names_v2(
            "Chelsea eye Dowman as summer priority")), ["dowman"])

    def test_16_no_club_false_positive(self):
        self.assertEqual(a_engine.person_names_v2("Arsenal beat Chelsea at the Emirates"), set())

    def test_17_matrix_all_pass(self):
        s = self.matrix["summary"]
        self.assertEqual(s["new_pass"], s["total"])
        self.assertGreater(s["old_pass"], 0)
        self.assertLess(s["old_pass"], s["total"])

    def test_18_no_regression_from_patch(self):
        self.assertEqual(self.matrix["summary"]["regressed_by_patch"], [])

    def test_19_different_players_split(self):
        rows = {r["id"]: r for r in self.matrix["cases"]}
        self.assertEqual(rows["T3-01"]["new_verdict"], "SPLIT")
        self.assertEqual(rows["T3-08"]["new_verdict"], "SPLIT")

    def test_20_same_player_short_vs_full_merges(self):
        rows = {r["id"]: r for r in self.matrix["cases"]}
        self.assertEqual(rows["T3-03"]["new_verdict"], "MERGE")

    def test_21_equivalence_diffs_are_only_target_family(self):
        self.assertLessEqual(self.eq["differing_titles"], 5)
        for d in self.eq["diffs"]:
            self.assertEqual(d["old"], [])
            self.assertTrue(d["new"])


class T2Test(unittest.TestCase):
    """事件与证据口径：13 个场景回归。"""

    @classmethod
    def setUpClass(cls):
        cls.m = a_engine.t2_matrix()

    def test_22_all_13_scenarios_run(self):
        self.assertEqual(self.m["summary"]["scenarios"], 13)

    def test_23_event_ids_stable(self):
        self.assertTrue(self.m["summary"]["event_id_stable_all"])
        self.assertTrue(self.m["summary"]["order_free_all"])

    def test_24_layer_disagreements_are_reported_not_hidden(self):
        # 两层口径有不一致是既有事实，必须被显式计数，而不是静默消失
        self.assertGreaterEqual(self.m["summary"]["layer_disagreements"], 1)
        for d in self.m["disagreements"]:
            self.assertIsNotNone(d["independent_groups_event"])
            self.assertIsNotNone(d["evaluate_count"])

    def test_25_decision_table_covers_six_dimensions(self):
        self.assertGreaterEqual(len(self.m["decision_table"]), 8)
        self.assertGreaterEqual(len(self.m["dimensions"]), 6)


class PatchTest(unittest.TestCase):
    """补丁包：生成、验证、并且原文件未被改动。"""

    @classmethod
    def setUpClass(cls):
        cls.pkg = a_patches.build()

    def test_26_patch_files_exist(self):
        self.assertGreaterEqual(len(self.pkg["diff_files"]), 3)
        for d in self.pkg["diff_files"]:
            self.assertTrue(pathlib.Path(d["patch"]).exists())
            self.assertGreater(d["added"], 0)

    def test_27_originals_untouched(self):
        self.assertTrue(self.pkg["verification"]["integrity"]["all_unchanged"])

    def test_28_patched_evidence_improves_t3(self):
        v = self.pkg["verification"]["P1"]
        self.assertGreater(v["after_pass"], v["before_pass"])
        self.assertEqual(v["regressed"], [])

    def test_29_patched_registry_turns_on_item_check(self):
        rows = {r["url"]: r for r in self.pkg["verification"]["P3_P4"]["registry"]}
        sun = rows["https://www.thesun.co.uk/sport/football/feed/"]
        self.assertFalse(sun["requires_item_check_before"])
        self.assertTrue(sun["requires_item_check_after"])

    def test_30_patched_filter_drops_f1(self):
        rows = {r["source"]: r for r in self.pkg["verification"]["P3_P4"]["collector"]}
        self.assertLess(rows["The Sun"]["kept_after"], rows["The Sun"]["kept_before"])

    def test_31_observability_functions_match_original(self):
        self.assertTrue(self.pkg["verification"]["P2"]["same_as_original"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
