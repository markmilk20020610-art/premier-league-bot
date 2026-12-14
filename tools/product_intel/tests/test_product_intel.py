"""FIO-PRODUCT-INTEL-01 五线验收测试。

断言任务书 §四 的硬指标，以及几条容易被含糊过去的事实：
样例必须可追溯到 fixture、不得把转载算多个来源、D 线必须真的 82 项、
E 线只能是草稿且不得把冲突写成已确认。
"""

import sys
import unittest

sys.dont_write_bytecode = True

from tools.product_intel import (
    line_a_events, line_b_sources, line_c_claims, line_d_topics,
    line_e_drafts, samples,
)


class SamplesTest(unittest.TestCase):
    def test_01_at_least_10_samples(self):
        self.assertGreaterEqual(len(samples.SAMPLES), 10)

    def test_02_every_sample_traceable(self):
        ids = samples.fixture_ids()
        self.assertEqual(len(ids), len(set(ids)), "fixture_id 必须唯一")
        for s in samples.SAMPLES:
            self.assertTrue(s["fixture_id"].startswith("S"))

    def test_03_coverage_covers_seven_categories(self):
        self.assertEqual(len(samples.COVERAGE), 7)
        for cat, ids in samples.COVERAGE.items():
            for fid in ids:
                self.assertIn(fid, samples.fixture_ids(), f"{cat} 引用了不存在的 {fid}")


class LineATest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = line_a_events.run()

    def test_04_at_least_5_events(self):
        self.assertGreaterEqual(self.r["counts"]["events"], 5)

    def test_05_event_fields_complete(self):
        required = {"event_id", "title", "event_type", "importance",
                    "evidence_status", "cred", "article_count",
                    "independent_groups", "domains", "first_published_at",
                    "sources", "outcome"}
        for e in self.r["events"]:
            missing = required - set(e)
            self.assertFalse(missing, f"{e['event_id']} 缺字段 {missing}")

    def test_06_outcome_is_candidate_not_selected(self):
        """没有 AI 就不能出现 SELECTED——这是诚实性断言。"""
        for e in self.r["events"]:
            self.assertEqual(e["outcome"], "CANDIDATE")

    def test_07_sources_have_fixture_and_url(self):
        for e in self.r["events"]:
            for s in e["sources"]:
                self.assertTrue(s["fixture_id"])
                self.assertTrue(s["url"].startswith("http"))

    def test_08_not_connected_is_declared(self):
        self.assertTrue(self.r["not_connected"])
        joined = " ".join(self.r["not_connected"])
        self.assertIn("AI", joined)


class LineBTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = line_b_sources.run()

    def test_09_registry_exported_with_fields(self):
        self.assertGreater(len(self.r["sources"]), 0)
        for row in self.r["sources"]:
            for k in ("source_id", "publisher", "domain", "source_scope",
                      "credibility_tier", "independence_group"):
                self.assertIn(k, row)

    def test_10_missing_fields_are_admitted_not_faked(self):
        """可信度/独立性在登记表里本来没有，必须标「部分」而不是「有」。"""
        audit = {f["field"]: f["status"] for f in self.r["field_audit"]}
        self.assertEqual(audit["可信度"], "部分")
        self.assertEqual(audit["独立性分组"], "部分")
        self.assertEqual(audit["来源类型"], "无")

    def test_11_credibility_comes_from_existing_evidence_module(self):
        for row in self.r["sources"]:
            self.assertEqual(row["credibility_source"], "evidence.classify_source()")

    def test_12_wire_domains_share_independence_group(self):
        self.assertTrue(self.r["validation"]["wire_check"]["all_wire_shares_one_group"])

    def test_13_incremental_design_declares_what_it_wont_do(self):
        d = self.r["incremental_design"]
        self.assertTrue(d["fields_to_add"])
        self.assertTrue(d["not_doing"])


class LineCTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = line_c_claims.run()

    def test_14_at_least_10_claim_evidence_pairs(self):
        self.assertGreaterEqual(self.r["counts"]["claim_evidence_pairs"], 10)

    def test_15_four_states_are_expressible(self):
        allowed = {"SUPPORTED", "REFUTED", "CONFLICTING", "UNVERIFIED"}
        for c in self.r["claims"]:
            self.assertIn(c["status"], allowed)

    def test_16_conflicting_claim_exists(self):
        statuses = {c["status"] for c in self.r["claims"]}
        self.assertIn("CONFLICTING", statuses)

    def test_17_wire_reprints_not_counted_as_multiple_sources(self):
        w = self.r["wire_check"]
        self.assertEqual(w["records"], 3)
        self.assertEqual(w["groups"], 1)

    def test_17b_cluster_membership_is_a_partition(self):
        """每条证据只能属于一个独立来源组，否则 independent_clusters 会被虚高。"""
        r = self.r
        ids = [e["evidence_id"] for e in r["evidence"]]
        owners = {}
        for cl in r["clusters"]:
            for eid in cl["member_evidence_ids"]:
                owners.setdefault(eid, []).append(cl["cluster_id"])
        dup = {k: v for k, v in owners.items() if len(v) > 1}
        self.assertEqual(dup, {}, f"证据被重复归组：{dup}")
        # 覆盖度：非聚合器证据必须全部落组（不能静默丢）
        agg = {e["evidence_id"] for e in r["evidence"] if e["source_class"] == "AGGREGATOR"}
        self.assertEqual(set(ids) - agg, set(owners), "有证据未归入任何组")
        # 歧义必须显式记录，不能悄悄选一个
        ca = r["cluster_assignment"]
        self.assertTrue(ca["partition"])
        self.assertEqual(ca["unassigned_count"], 0)
        self.assertEqual(ca["ambiguous_count"], len(ca["ambiguous"]))

    def test_18_object_origin_is_declared(self):
        inv = self.r["object_inventory"]
        self.assertTrue(inv["existing_in_schema"])
        self.assertTrue(inv["new_isolated_this_batch"])
        # 新增对象必须显式标注来源
        for c in self.r["claims"]:
            self.assertIn("object_origin", c)
        for e in self.r["evidence"]:
            self.assertIn("object_origin", e)

    def test_19_schema_fields_have_origin(self):
        for obj, fields in self.r["schema"].items():
            for fname, meta in fields.items():
                self.assertIn("origin", meta, f"{obj}.{fname} 缺 origin")
                self.assertIn("required", meta, f"{obj}.{fname} 缺 required")


class LineDTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = line_d_topics.run()

    def test_20_topics_available_or_blocked_honestly(self):
        if self.r.get("status") == "BLOCKED":
            self.assertIn("missing_sources", self.r)
            self.skipTest(f"原始课题池缺失：{self.r.get('reason')}")
        self.assertEqual(self.r["status"], "OK")

    def test_21_exactly_82_topics(self):
        if self.r.get("status") != "OK":
            self.skipTest("课题池不可用")
        self.assertEqual(self.r["validation"]["count"], 82)
        self.assertTrue(self.r["validation"]["count_ok"])

    def test_22_all_rules_pass(self):
        if self.r.get("status") != "OK":
            self.skipTest("课题池不可用")
        self.assertTrue(self.r["validation"]["passed"],
                        f"规则问题：{self.r['validation']['issues'][:3]}")

    def test_23_series_sum_equals_82(self):
        if self.r.get("status") != "OK":
            self.skipTest("课题池不可用")
        total = sum(len(v) for v in self.r["series"].values())
        self.assertEqual(total, 82)

    def test_24_lookup_by_id_title_and_unknown(self):
        if self.r.get("status") != "OK":
            self.skipTest("课题池不可用")
        checks = self.r["lookup_verification"]["checks"]
        self.assertTrue(all(c["ok"] for c in checks), checks)
        ops = " ".join(c["op"] for c in checks)
        self.assertIn("by_id", ops)
        self.assertIn("by_title", ops)
        self.assertIn("未知", ops)

    def test_25_source_is_outside_dev_repo_and_declared(self):
        if self.r.get("status") != "OK":
            self.skipTest("课题池不可用")
        src = self.r["sources"]["topic_pool"]
        self.assertFalse(src["in_dev_repo"], "必须声明原始文件不在开发仓")

    def test_26_ninety_column_is_zero_by_design(self):
        if self.r.get("status") != "OK":
            self.skipTest("课题池不可用")
        cols = self.r["distributions"]["primary_column"]
        self.assertEqual(cols.get("ninety", 0), 0,
                         "说明表明确写 ninety 为零是负责人决定，不是缺口")


class LineETest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = line_e_drafts.run()

    def test_27_two_drafts_per_platform(self):
        by = self.r["counts"]["by_platform"]
        self.assertEqual(set(by), {"telegram", "xhs", "wechat"})
        for p, n in by.items():
            self.assertGreaterEqual(n, 2, f"{p} 草稿不足 2 份")

    def test_28_drafts_separate_facts_inferences_unknowns(self):
        for d in self.r["drafts"]:
            self.assertIn("facts", d)
            self.assertIn("inferences", d)
            self.assertIn("unknowns", d)
            for f in d["facts"]:
                self.assertTrue(f["evidence_url"])
            for i in d["inferences"]:
                self.assertTrue(i["basis"])

    def test_29_conflicting_event_not_written_as_confirmed(self):
        for d in self.r["drafts"]:
            if d["evidence_status"] != "CONFLICTING":
                continue
            body = d["body"]
            self.assertTrue(any(k in body for k in ("冲突", "尚未定论", "未定论")),
                            f"{d['draft_id']} 把冲突写成了已确认")

    def test_30_status_is_always_draft(self):
        for d in self.r["drafts"]:
            self.assertEqual(d["status"], "DRAFT")

    def test_31_no_auto_publish_or_approve(self):
        b = self.r["boundary"]
        self.assertFalse(b["auto_publish"])
        self.assertFalse(b["auto_approve"])

    def test_32_all_compliance_pass(self):
        self.assertEqual(self.r["counts"]["compliance_failed"], 0)
        for c in self.r["compliance"]:
            self.assertTrue(c["manual_review_required"])


if __name__ == "__main__":
    unittest.main()
