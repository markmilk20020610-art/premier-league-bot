"""T1-B：人工结构化输入校验测试。

覆盖用户验收清单第 9–15 项，并补充 V-2 / V-3 / V-4 / V-6 / V-7 的锚点。
"""

from __future__ import annotations

import dataclasses
import time
import unittest

from tests.topic_verifier import fixtures
from tools.topic_verifier import models
from tools.topic_verifier.manual_input import (
    FORBIDDEN_CONCLUSION_FIELDS,
    ManualInputError,
    load_manual_bundle,
    scan_forbidden_fields,
)
from tools.topic_verifier.models import Claim


class TestBasePayload(unittest.TestCase):
    """基准 fixture 本身必须干净，否则后续断言没有意义。"""

    def test_base_payload_has_no_rejections(self):
        bundle = fixtures.load_bundle()
        self.assertEqual(bundle.rejected_items, [], bundle.rejected_items)
        self.assertEqual(bundle.warnings, [])

    def test_base_payload_graph_counts(self):
        bundle = fixtures.load_bundle()
        self.assertEqual(bundle.graph.stats()["record_count"], 2)
        self.assertEqual(bundle.graph.stats()["relation_count"], 1)


class TestRequiredFields(unittest.TestCase):
    """9. 缺少必填字段时拒绝。"""

    def test_missing_claim_text_rejected(self):
        payload = fixtures.payload_copy()
        del payload["claims"][0]["claim_text"]
        with self.assertRaises(ManualInputError) as ctx:
            load_manual_bundle(payload)
        self.assertIn("claim_text", str(ctx.exception))

    def test_missing_topic_rejected(self):
        payload = fixtures.payload_copy()
        del payload["topic"]
        with self.assertRaises(ManualInputError):
            load_manual_bundle(payload)

    def test_missing_schema_version_rejected(self):
        payload = fixtures.payload_copy()
        del payload["schema_version"]
        with self.assertRaises(ManualInputError) as ctx:
            load_manual_bundle(payload)
        self.assertIn("schema_version", str(ctx.exception))

    def test_missing_record_url_rejected(self):
        payload = fixtures.payload_copy()
        del payload["sources"][0]["url"]
        with self.assertRaises(ManualInputError):
            load_manual_bundle(payload)

    def test_claim_without_elements_rejected(self):
        payload = fixtures.payload_copy()
        payload["claims"][0]["elements"] = []
        with self.assertRaises(ManualInputError) as ctx:
            load_manual_bundle(payload)
        self.assertIn("element", str(ctx.exception))

    def test_unstable_id_rejected(self):
        """稳定 ID 检查：含空格 / 非法字符的 ID 必须拒绝。"""
        payload = fixtures.payload_copy()
        payload["sources"][0]["record_id"] = "r 1 with spaces"
        with self.assertRaises(ManualInputError):
            load_manual_bundle(payload)

    def test_topic_without_title_and_url_rejected(self):
        payload = fixtures.payload_copy()
        payload["topic"].pop("title", None)
        payload["topic"].pop("source_url", None)
        with self.assertRaises(ManualInputError):
            load_manual_bundle(payload)


class TestV1Span(unittest.TestCase):
    """10. supporting_evidence_span 不属于原文时拒绝。"""

    def test_link_span_not_in_text_rejected(self):
        payload = fixtures.payload_copy()
        payload["links"][0]["supporting_evidence_span"] = "this sentence does not exist"
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.links), 2)
        self.assertFalse(
            any(
                lk.ue_id == "u1" and lk.element_id == "e1"
                for lk in bundle.graph.links.values()
            ),
            "被拒绝的 link 不得以任何形式残留",
        )
        self.assertTrue(bundle.has_rejections)
        kinds = {r.kind for r in bundle.rejected_items}
        self.assertIn("link", kinds)
        self.assertTrue(any("V-1" in r.reason for r in bundle.rejected_items))

    def test_rejected_link_is_not_downgraded_to_spanless_link(self):
        """V-1：拒绝该 link，不得降级成「无 span 的 link」。"""
        payload = fixtures.payload_copy()
        payload["links"][0]["supporting_evidence_span"] = "not present anywhere"
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.links), 2)
        for link in bundle.graph.links.values():
            if link.element_id == "e1" and link.ue_id == "u1":
                self.fail("被拒绝的 link 不应以无 span 形式出现")

    def test_evidence_span_not_in_text_rejected(self):
        payload = fixtures.payload_copy()
        payload["evidences"][0]["span"] = "completely unrelated sentence"
        bundle = load_manual_bundle(payload)
        self.assertNotIn("u1", bundle.graph.underlying_evidences)
        self.assertTrue(any(r.kind == "evidence" for r in bundle.rejected_items))

    def test_span_offset_mismatch_rejected(self):
        """V-2：offset 与子串位置不一致 → 拒绝。"""
        payload = fixtures.payload_copy()
        payload["links"][0]["span_offset"] = [0, 5]
        bundle = load_manual_bundle(payload)
        self.assertTrue(any("V-1" in r.reason for r in bundle.rejected_items))

    def test_whitespace_variant_span_rejected(self):
        """V-1 要求「严格子串」，不做空白归一化；空白变体必须拒绝。"""
        payload = fixtures.payload_copy()
        payload["links"][0]["supporting_evidence_span"] = "charged  with  115 breaches"
        bundle = load_manual_bundle(payload)
        self.assertTrue(
            any("V-1" in r.reason for r in bundle.rejected_items), bundle.rejected_items
        )
        self.assertEqual(len(bundle.graph.links), 2)

    # -- F-2：缺失 / 非严格子串 / 状态绕过 ---------------------------------

    def test_missing_span_rejected(self):
        """F-2：省略 supporting_evidence_span 字段必须拒绝该 link（不得降级）。"""
        payload = fixtures.payload_copy()
        for link in payload["links"]:
            link.pop("supporting_evidence_span", None)
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.links), 0, "无 span 的 link 不得入库")
        self.assertEqual(len(bundle.rejected_items), 3)
        self.assertTrue(
            all("V-1" in r.reason for r in bundle.rejected_items),
            bundle.rejected_items,
        )

    def test_null_span_rejected(self):
        """F-2：span 显式置 null 与省略等价，必须拒绝。"""
        payload = fixtures.payload_copy()
        for link in payload["links"]:
            link["supporting_evidence_span"] = None
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.links), 0)

    def test_blank_span_rejected(self):
        """F-2：纯空白 span 不构成原文锚点。"""
        payload = fixtures.payload_copy()
        payload["links"][0]["supporting_evidence_span"] = "   "
        bundle = load_manual_bundle(payload)
        self.assertTrue(
            any("V-1" in r.reason for r in bundle.rejected_items), bundle.rejected_items
        )

    def test_partially_similar_span_rejected(self):
        """F-2：只是部分词相同、整体不是连续子串时必须拒绝。"""
        payload = fixtures.payload_copy()
        # 原文是 "charged with 115 breaches of Premier League financial rules"，
        # 这里挖掉中间一段，整体不再是连续子串。
        payload["links"][0]["supporting_evidence_span"] = "charged with financial rules"
        bundle = load_manual_bundle(payload)
        self.assertTrue(
            any("V-1" in r.reason for r in bundle.rejected_items), bundle.rejected_items
        )
        self.assertEqual(len(bundle.graph.links), 2)

    def test_case_variant_span_rejected(self):
        """F-2：大小写不同即非严格子串。"""
        payload = fixtures.payload_copy()
        payload["links"][0]["supporting_evidence_span"] = "CHARGED WITH 115 BREACHES"
        bundle = load_manual_bundle(payload)
        self.assertTrue(
            any("V-1" in r.reason for r in bundle.rejected_items), bundle.rejected_items
        )

    def test_human_verified_status_cannot_bypass_missing_span(self):
        """F-2：自填 HUMAN_VERIFIED 不能绕过 span 校验。"""
        payload = fixtures.payload_copy()
        for link in payload["links"]:
            link.pop("supporting_evidence_span", None)
            link["verification_status"] = "HUMAN_VERIFIED"
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.links), 0, "不得产生无 span 的已核验 link")
        for link in bundle.graph.links.values():
            self.assertIsNotNone(link.supporting_evidence_span)

    def test_human_verified_status_allowed_when_span_valid(self):
        """F-2：span 合法时允许人工标注 HUMAN_VERIFIED（不误伤）。"""
        payload = fixtures.payload_copy()
        payload["links"][0]["verification_status"] = "HUMAN_VERIFIED"
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.links), 3)
        verified = [lk for lk in bundle.graph.links.values() if lk.verification_status == "HUMAN_VERIFIED"]
        self.assertEqual(len(verified), 1)
        self.assertIsNotNone(verified[0].supporting_evidence_span)

    def test_no_link_without_span_in_any_rejected_scenario(self):
        """F-2：任何输入组合下，图中都不存在无 span 的 link。"""
        variants = [
            {"supporting_evidence_span": None},
            {"supporting_evidence_span": ""},
            {"supporting_evidence_span": "   "},
            {"supporting_evidence_span": "not in text at all"},
        ]
        for variant in variants:
            payload = fixtures.payload_copy()
            payload["links"][0].update(variant)
            payload["links"][0]["verification_status"] = "DOCUMENTED"
            bundle = load_manual_bundle(payload)
            for link in bundle.graph.links.values():
                self.assertIsNotNone(
                    link.supporting_evidence_span, f"variant={variant} 产生无 span link"
                )


class TestV8ForbiddenFields(unittest.TestCase):
    """11. forbidden conclusion fields 出现时拒绝整份输入。"""

    def test_scan_reports_paths(self):
        payload = {"claims": [{"claim_id": "c1", "claim_level": "E3"}]}
        hits = scan_forbidden_fields(payload)
        self.assertEqual(hits, ["$.claims[0].claim_level"])

    def test_each_forbidden_field_rejects_whole_file(self):
        for field in sorted(FORBIDDEN_CONCLUSION_FIELDS):
            with self.subTest(field=field):
                payload = fixtures.payload_copy()
                payload["claims"][0][field] = "x"
                with self.assertRaises(ManualInputError) as ctx:
                    load_manual_bundle(payload)
                self.assertIn(field, str(ctx.exception))
                self.assertIn("V-8", str(ctx.exception))

    def test_nested_forbidden_field_rejected(self):
        payload = fixtures.payload_copy()
        payload["claims"][0]["elements"][0]["element_level"] = "E4"
        with self.assertRaises(ManualInputError) as ctx:
            load_manual_bundle(payload)
        self.assertIn("element_level", str(ctx.exception))

    def test_similar_but_legal_field_not_flagged(self):
        """合法业务字段不得被误报（P1 修订）。

        原断言 ``{"element_level_summary": {}} -> []`` 已失效：P1 把
        ``element_level_summary`` 列入 V-8，因为它就是 ``Claim`` 的**真实**
        要素等级汇总字段。这里改为验证真正的合法字段不被误伤，避免
        「黑名单扩表」演变成「禁止一切人工输入」。
        """
        legal = {
            "claim_id": "c1",
            "claim_text": "曼城被指控 115 项违规",
            "claim_evidence_model": "FACT_ABOUT_WORLD",
            "claim_kind": "FACTUAL",
            "derived_from_claim_id": "c0",
            "created_at": "2026-11-09T00:00:00+08:00",
            "conflicts": [],  # _build_conflict 会读取，属合法业务字段
            "superseded_by": None,  # 版本管理字段，不属于禁止的三类
        }
        self.assertEqual(scan_forbidden_fields(legal), [])

    def test_element_level_summary_now_rejected(self):
        """P1 新契约：``element_level_summary`` 是真实字段，必须被拦截。"""
        self.assertEqual(
            scan_forbidden_fields({"element_level_summary": {"e1": "E1"}}),
            ["$.element_level_summary"],
        )
        payload = fixtures.payload_copy()
        payload["claims"][0]["element_level_summary"] = {"e1": "E1"}
        with self.assertRaises(ManualInputError) as ctx:
            load_manual_bundle(payload)
        self.assertIn("element_level_summary", str(ctx.exception))
        self.assertIn("V-8", str(ctx.exception))

    def test_claim_level_field_rejected_explicitly(self):
        """P1 核心回归：``"level": "E0"`` 必须被**明确拒绝**，不得静默忽略。

        修改前 ``FORBIDDEN_CONCLUSION_FIELDS`` 写的是 ``claim_level``（模型中
        不存在），而 ``Claim`` 的真实字段是 ``level``（``models.py:1082``）。
        于是 ``level`` 既不被 V-8 拦截、也不被 ``_build_claim`` 读取，安全性
        只靠「构造器恰好不读该键」。本测试把这一隐式行为钉成显式契约。
        """
        payload = fixtures.payload_copy()
        payload["claims"][0]["level"] = "E0"
        with self.assertRaises(ManualInputError) as ctx:
            load_manual_bundle(payload)
        message = str(ctx.exception)
        self.assertIn("level", message)
        self.assertIn("V-8", message)
        self.assertIn("$.claims[0].level", message)

    def test_each_forbidden_field_rejected_individually(self):
        """P1：每个被禁字段各有一条独立负向断言（14 个字段逐一验证）。

        与 ``test_each_forbidden_field_rejects_whole_file`` 的区别：那条只断言
        「字段名出现在错误信息里」，本条额外断言**命中路径**精确指向注入位置，
        确保拒绝不是因为其它字段顺带触发。
        """
        for field in sorted(FORBIDDEN_CONCLUSION_FIELDS):
            with self.subTest(field=field):
                payload = fixtures.payload_copy()
                payload["claims"][0][field] = "E0"
                with self.assertRaises(ManualInputError) as ctx:
                    load_manual_bundle(payload)
                message = str(ctx.exception)
                self.assertIn("V-8", message)
                self.assertIn(f"$.claims[0].{field}", message)

    def test_forbidden_set_covers_real_model_fields(self):
        """P1：黑名单键名必须与 ``Claim`` 的真实字段对齐，不能只有历史别名。"""
        claim_fields = {f.name for f in dataclasses.fields(Claim)}
        # 系统内部计算 / 核验 / 发布控制三类，必须在黑名单里。
        for field in (
            "level",
            "level_basis",
            "level_reasons",
            "element_level_summary",
            "independent_support_count_by_element",
            "counts",
            "publishable_subset",
            "publish_constraint",
            "blocking_elements",
            "output_class",
            "reduced_claim_text",
        ):
            with self.subTest(field=field):
                self.assertIn(field, claim_fields, f"{field} 不是 Claim 的真实字段")
                self.assertIn(field, FORBIDDEN_CONCLUSION_FIELDS)

        # 合法业务字段不得进黑名单。
        for field in (
            "claim_id",
            "claim_text",
            "claim_evidence_model",
            "required_elements",
            "derived_from_claim_id",
            "claim_kind",
            "created_at",
            "conflicts",
            "superseded_by",
        ):
            with self.subTest(legal=field):
                self.assertNotIn(field, FORBIDDEN_CONCLUSION_FIELDS)

    def test_gate_field_rejected(self):
        payload = fixtures.payload_copy()
        payload["gate"] = "ALLOW"
        with self.assertRaises(ManualInputError) as ctx:
            load_manual_bundle(payload)
        self.assertIn("gate", str(ctx.exception))


class TestLinkUeRecordOwnershipInManualInput(unittest.TestCase):
    """R-N1 / P0-D：人工输入显式指定错误 ``record_id`` 的处理。

    ``load_manual_bundle`` 在 ``add_link`` 处捕获 ``ModelValidationError`` 并转为
    ``RejectedItem``（V-10 条目级拒绝），因此错误的 UE↔Record 关联不会进入有效
    图，也不会让相关 Claim 被错误标记为非孤立。
    """

    def _payload_with_single_link(self, ue_id: str, record_id: str, span: str) -> dict:
        payload = fixtures.payload_copy()
        payload["links"] = [
            {
                "claim_id": "c1",
                "ue_id": ue_id,
                "record_id": record_id,
                "element_id": "e1",
                "supporting_evidence_span": span,
            }
        ]
        return payload

    def test_explicit_foreign_record_id_is_rejected(self):
        """u2 的 record_ids=[r2]，link 显式写 r1 → 该 link 被拒绝。"""
        payload = self._payload_with_single_link(
            "u2", "r1", "charged with 115 breaches"
        )
        bundle = load_manual_bundle(payload)

        self.assertEqual(len(bundle.rejected_items), 1)
        rejected = bundle.rejected_items[0]
        self.assertEqual(rejected.kind, "link")
        # V-10：link 按 element 粒度记录路径（_build_links 逐 element 展开）
        self.assertTrue(
            rejected.path.startswith("$.links[0]"), rejected.path
        )
        self.assertIn("不属于 ue", rejected.reason)
        self.assertIn("u2", rejected.reason)

        # 错误关联不得进入有效图
        self.assertEqual(bundle.graph.stats()["link_count"], 0)
        self.assertEqual(bundle.graph.links, {})

    def test_claim_is_orphan_after_foreign_record_rejected(self):
        """错误 link 被拒后，唯一 Claim 必须被识别为孤立。"""
        payload = self._payload_with_single_link(
            "u2", "r1", "charged with 115 breaches"
        )
        bundle = load_manual_bundle(payload)

        self.assertEqual(bundle.graph.stats()["claim_count"], 1)
        self.assertEqual(bundle.graph.stats()["link_count"], 0)
        self.assertEqual(bundle.graph.orphan_claim_ids, ["c1"])
        self.assertEqual(bundle.graph.stats()["orphan_claim_count"], 1)
        # Claim 未被删除（不得用删除掩盖错误）
        self.assertIn("c1", bundle.graph.claims)

    def test_record_id_not_silently_rewritten(self):
        """不得把错误的 record_id 静默替换成 UE 的其它 record。"""
        payload = self._payload_with_single_link(
            "u2", "r1", "charged with 115 breaches"
        )
        bundle = load_manual_bundle(payload)

        # 若被静默替换为 r2，则 link 会成功入库（span 也需在 r2 中；
        # 这里 span 只存在于 r1，双重保险：既无 link，也无任何替换痕迹）
        self.assertEqual(bundle.graph.stats()["link_count"], 0)
        self.assertEqual(bundle.graph.orphan_claim_ids, ["c1"])

    def test_owned_record_still_accepted(self):
        """归属正确时照常接受（u1 的 record_ids 含 r2）。"""
        payload = self._payload_with_single_link(
            "u1", "r2", "City face 115 charges"
        )
        bundle = load_manual_bundle(payload)

        self.assertEqual(bundle.rejected_items, [])
        self.assertEqual(bundle.graph.stats()["link_count"], 1)
        self.assertEqual(bundle.graph.orphan_claim_ids, [])
        link = next(iter(bundle.graph.links.values()))
        self.assertEqual(link.ue_id, "u1")
        self.assertEqual(link.record_id, "r2")

    def test_derived_record_id_from_ue_is_owned(self):
        """省略 record_id 时由 ue 推导，推导结果必然满足归属。"""
        payload = fixtures.payload_copy()
        payload["links"] = [
            {
                "claim_id": "c1",
                "ue_id": "u2",
                "element_id": "e1",
                "supporting_evidence_span": "City face 115 charges",
            }
        ]
        bundle = load_manual_bundle(payload)

        self.assertEqual(bundle.rejected_items, [])
        link = next(iter(bundle.graph.links.values()))
        self.assertEqual(link.record_id, "r2")
        self.assertEqual(bundle.graph.orphan_claim_ids, [])

    def test_missing_record_id_still_rejected(self):
        """原有「record 不存在」校验继续生效，且优先于归属校验。"""
        payload = self._payload_with_single_link(
            "u2", "r_ghost", "charged with 115 breaches"
        )
        bundle = load_manual_bundle(payload)

        self.assertEqual(len(bundle.rejected_items), 1)
        self.assertIn("不存在的 record", bundle.rejected_items[0].reason)
        self.assertEqual(bundle.graph.stats()["link_count"], 0)
        self.assertEqual(bundle.graph.orphan_claim_ids, ["c1"])


class TestQ3EmptyElementIds(unittest.TestCase):
    """12–13. element_ids 空数组按 Claim 级关系处理，不得解释为全部 Element。"""

    def test_empty_element_ids_accepted_as_claim_level(self):
        payload = fixtures.payload_copy()
        payload["relations"][0]["element_ids"] = []
        bundle = load_manual_bundle(payload)
        rel = bundle.graph.relations["rel1"]
        self.assertTrue(rel.is_claim_level)
        self.assertEqual(rel.scope, "CLAIM")
        self.assertEqual(rel.element_ids, ())

    def test_empty_element_ids_not_expanded(self):
        payload = fixtures.payload_copy()
        payload["relations"][0]["element_ids"] = []
        bundle = load_manual_bundle(payload)
        rel = bundle.graph.relations["rel1"]
        claim = bundle.graph.claims["c1"]
        self.assertEqual(rel.resolved_element_ids(claim), ())
        self.assertFalse(rel.affects_element("e1"))
        self.assertFalse(rel.affects_element("e2"))

    def test_claim_level_relation_excluded_from_element_level_list(self):
        payload = fixtures.payload_copy()
        payload["relations"][0]["element_ids"] = []
        bundle = load_manual_bundle(payload)
        self.assertEqual(bundle.graph.element_level_relations_for_claim("c1"), [])
        self.assertEqual(len(bundle.graph.claim_level_relations_for_claim("c1")), 1)

    def test_non_empty_element_ids_stays_element_level(self):
        bundle = fixtures.load_bundle()
        rel = bundle.graph.relations["rel1"]
        self.assertEqual(rel.scope, "ELEMENT")
        self.assertEqual(rel.resolved_element_ids(), ("e1",))


class TestRelationValidation(unittest.TestCase):
    """14. 不合法的关系类型拒绝。"""

    def test_unknown_relation_type_rejected(self):
        payload = fixtures.payload_copy()
        payload["relations"][0]["relation_type"] = "MADE_UP_TYPE"
        bundle = load_manual_bundle(payload)
        self.assertEqual(bundle.graph.relations, {})
        self.assertTrue(any(r.kind == "relation" for r in bundle.rejected_items))

    def test_type_class_mismatch_rejected(self):
        payload = fixtures.payload_copy()
        payload["relations"][0]["relation_class"] = "CANNOT_LINK"
        bundle = load_manual_bundle(payload)
        self.assertEqual(bundle.graph.relations, {})

    def test_unknown_code_rejected(self):
        payload = fixtures.payload_copy()
        payload["relations"][0]["relation_code"] = "ML-99"
        bundle = load_manual_bundle(payload)
        self.assertEqual(bundle.graph.relations, {})

    def test_relation_unknown_element_rejected(self):
        """V-9：element_ids 中的 ID 必须存在。"""
        payload = fixtures.payload_copy()
        payload["relations"][0]["element_ids"] = ["e404"]
        bundle = load_manual_bundle(payload)
        self.assertEqual(bundle.graph.relations, {})
        self.assertTrue(any("e404" in r.reason for r in bundle.rejected_items))

    def test_relation_unknown_ue_rejected(self):
        payload = fixtures.payload_copy()
        payload["relations"][0]["to"] = "u404"
        bundle = load_manual_bundle(payload)
        self.assertEqual(bundle.graph.relations, {})


class TestDateValidation(unittest.TestCase):
    """15. 错误时间格式拒绝。"""

    def test_bad_as_of_format_rejected(self):
        payload = fixtures.payload_copy()
        payload["topic"]["as_of"] = "2026/11/09"
        with self.assertRaises(ManualInputError) as ctx:
            load_manual_bundle(payload)
        self.assertIn("as_of", str(ctx.exception))

    def test_bad_published_format_rejected(self):
        payload = fixtures.payload_copy()
        payload["sources"][0]["published"] = "09-11-2026"
        with self.assertRaises(ManualInputError):
            load_manual_bundle(payload)

    def test_published_after_as_of_rejected(self):
        """V-7：as_of 必须 ≥ 所有 published。"""
        payload = fixtures.payload_copy()
        payload["sources"][0]["published"] = "2027-01-01T00:00:00Z"
        with self.assertRaises(ManualInputError) as ctx:
            load_manual_bundle(payload)
        self.assertIn("V-7", str(ctx.exception))

    def test_date_only_as_of_accepted(self):
        payload = fixtures.payload_copy()
        payload["topic"]["as_of"] = "2026-11-09"
        bundle = load_manual_bundle(payload)
        self.assertTrue(bundle.topic.as_of.startswith("2026-11-09T00:00:00"))


class TestV3V4V6(unittest.TestCase):
    """V-3 / V-4 / V-6 条目级拒绝。"""

    def test_link_element_not_in_claim(self):
        payload = fixtures.payload_copy()
        payload["links"][0]["element_id"] = "e404"
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.links), 2)
        self.assertTrue(any("V-3" in r.reason for r in bundle.rejected_items))

    def test_link_unknown_ue(self):
        payload = fixtures.payload_copy()
        payload["links"][0]["ue_id"] = "u404"
        bundle = load_manual_bundle(payload)
        self.assertTrue(any("V-4" in r.reason for r in bundle.rejected_items))

    def test_origin_unknown_record(self):
        payload = fixtures.payload_copy()
        payload["origins"][0]["record_ids"] = ["r404"]
        bundle = load_manual_bundle(payload)
        self.assertNotIn("o1", bundle.graph.origins)

    def test_human_verified_proof_without_review_falls_back_to_unverified(self):
        """F-1 / V-6：缺 review 时回退 UNVERIFIED，不得拒绝或丢弃（冻结设计 §0.3）。"""
        payload = fixtures.payload_copy()
        del payload["independence_proofs"][0]["review"]
        bundle = load_manual_bundle(payload)
        self.assertIn("pf1", bundle.graph.proofs, "回退后 Proof 必须保留")
        self.assertEqual(bundle.graph.proofs["pf1"].status, "UNVERIFIED")
        self.assertEqual(bundle.rejected_items, [], "回退不应产生条目级拒绝")
        self.assertTrue(
            any("V-6" in w for w in bundle.warnings),
            "回退必须留下可审计的 warning",
        )

    def test_human_verified_proof_incomplete_review_falls_back_to_unverified(self):
        """F-1：review 存在但六字段不全，同样回退而非拒绝。"""
        payload = fixtures.payload_copy()
        payload["independence_proofs"][0]["review"]["conclusion"] = ""
        bundle = load_manual_bundle(payload)
        self.assertIn("pf1", bundle.graph.proofs)
        self.assertEqual(bundle.graph.proofs["pf1"].status, "UNVERIFIED")
        # 已提交的审核材料必须保留，供人工补齐
        self.assertIsNotNone(bundle.graph.proofs["pf1"].review)
        self.assertEqual(
            bundle.graph.proofs["pf1"].review.reviewer, "运营负责人"
        )

    def test_fallback_keeps_proof_ids_resolvable(self):
        """F-1：回退后 relations 的 proof_ids 不得悬空。"""
        payload = fixtures.payload_copy()
        del payload["independence_proofs"][0]["review"]
        bundle = load_manual_bundle(payload)
        for rel in bundle.graph.relations.values():
            for pid in rel.evidence.proof_ids:
                self.assertIn(
                    pid, bundle.graph.proofs, f"relation {rel.relation_id} 的 proof 悬空"
                )
        bundle.graph.validate()

    def test_human_verified_relation_without_review_falls_back(self):
        """F-1：关系层同样回退，关系本身必须保留。"""
        payload = fixtures.payload_copy()
        payload["relations"][0]["status"] = "HUMAN_VERIFIED"
        payload["relations"][0]["review"] = None
        bundle = load_manual_bundle(payload)
        self.assertIn("rel1", bundle.graph.relations)
        self.assertEqual(bundle.graph.relations["rel1"].status, "UNVERIFIED")
        self.assertEqual(bundle.rejected_items, [])

    def test_human_verified_with_complete_review_kept(self):
        """F-1：六字段齐全时仍保持 HUMAN_VERIFIED（不误降级）。"""
        bundle = load_manual_bundle(fixtures.payload_copy())
        self.assertEqual(bundle.graph.proofs["pf1"].status, "HUMAN_VERIFIED")
        self.assertEqual(bundle.rejected_items, [])

    def test_documented_proof_without_review_accepted(self):
        payload = fixtures.payload_copy()
        payload["independence_proofs"][0]["status"] = "DOCUMENTED"
        del payload["independence_proofs"][0]["review"]
        bundle = load_manual_bundle(payload)
        self.assertIn("pf1", bundle.graph.proofs)

    def test_dangling_proof_reference_rejects_relation(self):
        """F-1：引用不存在的 proof 时按 V-10 拒绝该关系并记录。"""
        payload = fixtures.payload_copy()
        payload["relations"][0]["evidence"]["proof_ids"] = ["pf_missing"]
        bundle = load_manual_bundle(payload)
        self.assertNotIn("rel1", bundle.graph.relations)
        self.assertTrue(
            any("proof" in r.reason for r in bundle.rejected_items),
            bundle.rejected_items,
        )
        bundle.graph.validate()


class TestRejectionReporting(unittest.TestCase):
    """V-10：被拒绝的条目必须全量输出，不得静默丢弃。"""

    def test_multiple_rejections_all_reported(self):
        payload = fixtures.payload_copy()
        payload["links"][0]["supporting_evidence_span"] = "nope"
        payload["links"][1]["element_id"] = "e404"
        bundle = load_manual_bundle(payload)
        self.assertGreaterEqual(len(bundle.rejected_items), 2)
        summary = bundle.summary()
        self.assertEqual(summary["rejected_count"], len(bundle.rejected_items))
        for item in summary["rejected_items"]:
            self.assertIn("path", item)
            self.assertIn("reason", item)

    def test_one_bad_link_does_not_break_others(self):
        payload = fixtures.payload_copy()
        payload["links"][0]["supporting_evidence_span"] = "nope"
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.links), 2)


class TestProofIdentity(unittest.TestCase):
    """G-4 / G-5 / G-6：proof 身份只由「对象 + 材料」决定，与状态无关。"""

    @staticmethod
    def _proof(**overrides):
        item = {
            "object_type": "UNDERLYING_EVIDENCE",
            "subject_id": "u1",
            "status": "UNVERIFIED",
            # E-3 后自动 ID 需要至少一个身份字段
            "material_url": "https://example.com/a",
        }
        item.update(overrides)
        return item

    @staticmethod
    def _load(proofs):
        payload = fixtures.payload_copy()
        payload["relations"] = []
        payload["independence_proofs"] = proofs
        return load_manual_bundle(payload)

    def _single_id(self, **overrides):
        bundle = self._load([self._proof(**overrides)])
        self.assertEqual(len(bundle.graph.proofs), 1, bundle.rejected_items)
        return next(iter(bundle.graph.proofs))

    def test_id_independent_of_status(self):
        """G-6：UNVERIFIED 与 HUMAN_VERIFIED 必须得到同一个自动 ID。"""
        unverified = self._single_id(status="UNVERIFIED")
        verified = self._single_id(
            status="HUMAN_VERIFIED", review=fixtures.valid_review()
        )
        self.assertEqual(unverified, verified)

    def test_id_stable_across_v6_downgrade(self):
        """G-6：HUMAN_VERIFIED 缺审核回退后，ID 与补齐审核时相同。"""
        downgraded = self._single_id(status="HUMAN_VERIFIED")
        completed = self._single_id(
            status="HUMAN_VERIFIED", review=fixtures.valid_review()
        )
        self.assertEqual(downgraded, completed)

    def test_different_material_url_gives_different_id(self):
        """G-5：不同材料不得撞成同一个 ID。"""
        a = self._single_id(material_url="https://example.com/a")
        b = self._single_id(material_url="https://example.com/b")
        self.assertNotEqual(a, b)

    def test_different_detail_gives_different_id(self):
        a = self._single_id(detail="公告原文 A")
        b = self._single_id(detail="公告原文 B")
        self.assertNotEqual(a, b)

    def test_explicit_id_preserved(self):
        bundle = self._load([self._proof(proof_id="pf_custom")])
        self.assertIn("pf_custom", bundle.graph.proofs)

    def test_two_proofs_same_subject_different_material_coexist(self):
        """场景 5：同 subject、不同 material 的两条证明必须同时存在。"""
        bundle = self._load(
            [
                self._proof(material_url="https://example.com/a"),
                self._proof(material_url="https://example.com/b"),
            ]
        )
        self.assertEqual(len(bundle.graph.proofs), 2, bundle.rejected_items)
        self.assertEqual(bundle.rejected_items, [])
        bundle.graph.validate()

    def test_duplicate_explicit_id_different_content_rejected(self):
        """场景 6：同 ID 不同内容必须报错，不得后者覆盖前者。"""
        bundle = self._load(
            [
                self._proof(proof_id="pf_dup", material_url="https://example.com/a"),
                self._proof(proof_id="pf_dup", material_url="https://example.com/b"),
            ]
        )
        self.assertEqual(len(bundle.graph.proofs), 1)
        self.assertEqual(
            bundle.graph.proofs["pf_dup"].material_url, "https://example.com/a"
        )
        self.assertTrue(
            any(r.kind == "proof" for r in bundle.rejected_items),
            bundle.rejected_items,
        )


class TestRelationFallbackWarning(unittest.TestCase):
    """G-7：关系层 V-6 回退必须留痕，且不完整审核不得产生已核验效果。"""

    @staticmethod
    def _payload(status="HUMAN_VERIFIED", review="__keep__"):
        payload = fixtures.payload_copy()
        payload["relations"][0]["status"] = status
        if review == "__keep__":
            payload["relations"][0].pop("review", None)
        elif review is not None:
            payload["relations"][0]["review"] = review
        return payload

    def test_missing_review_falls_back_with_warning(self):
        bundle = load_manual_bundle(self._payload())
        rel = bundle.graph.relations["rel1"]
        self.assertEqual(rel.status, "UNVERIFIED")
        self.assertEqual(bundle.rejected_items, [])
        self.assertTrue(
            any("V-6" in w and "rel1" in w and "HUMAN_VERIFIED" in w for w in bundle.warnings),
            bundle.warnings,
        )

    def test_incomplete_review_warns_missing_fields(self):
        bundle = load_manual_bundle(
            self._payload(review={"reviewer": "运营负责人", "reviewed_at": "2026-11-09T10:00:00+08:00"})
        )
        rel = bundle.graph.relations["rel1"]
        self.assertEqual(rel.status, "UNVERIFIED")
        self.assertTrue(any("reason" in w for w in bundle.warnings), bundle.warnings)

    def test_complete_review_kept_without_warning(self):
        bundle = load_manual_bundle(
            self._payload(review=fixtures.valid_review())
        )
        self.assertEqual(bundle.graph.relations["rel1"].status, "HUMAN_VERIFIED")
        self.assertEqual(bundle.warnings, [])

    def test_relation_record_preserved_after_fallback(self):
        bundle = load_manual_bundle(self._payload())
        self.assertIn("rel1", bundle.graph.relations)
        bundle.graph.validate()

    def test_incomplete_review_not_usable_as_verified(self):
        bundle = load_manual_bundle(
            self._payload(review={"reviewer": "运营负责人", "reviewed_at": "2026-11-09T10:00:00+08:00"})
        )
        rel = bundle.graph.relations["rel1"]
        self.assertIsNotNone(rel.review)
        self.assertFalse(rel.review.is_complete())
        self.assertNotEqual(rel.status, "HUMAN_VERIFIED")

    def test_no_review_cannot_be_mistaken_for_verified(self):
        bundle = load_manual_bundle(self._payload())
        rel = bundle.graph.relations["rel1"]
        self.assertIsNone(rel.review)
        self.assertNotEqual(rel.status, "HUMAN_VERIFIED")


class _ProofPayloadCase(unittest.TestCase):
    """构造只含 proof 的 payload，隔离其它实体的校验噪音。"""

    @staticmethod
    def _load(proofs):
        payload = fixtures.payload_copy()
        payload["relations"] = []
        payload["independence_proofs"] = proofs
        return load_manual_bundle(payload)

    @staticmethod
    def _base(**overrides):
        item = {
            "object_type": "UNDERLYING_EVIDENCE",
            "subject_id": "u1",
            "status": "UNVERIFIED",
        }
        item.update(overrides)
        return item

    def _single(self, **overrides):
        bundle = self._load([self._base(**overrides)])
        self.assertEqual(len(bundle.graph.proofs), 1, bundle.rejected_items)
        return next(iter(bundle.graph.proofs.values()))


class TestProofMaterialNormalization(_ProofPayloadCase):
    """E-2：material_url / detail 先规范化，再用于身份与存储。"""

    def test_none_material_stays_none(self):
        proof = self._single(material_url=None, detail="说明")
        self.assertIsNone(proof.material_url)
        self.assertEqual(proof.detail, "说明")

    def test_empty_string_becomes_none(self):
        proof = self._single(material_url="", detail="说明")
        self.assertIsNone(proof.material_url)

    def test_whitespace_becomes_none(self):
        proof = self._single(material_url="   ", detail="说明")
        self.assertIsNone(proof.material_url)

    def test_url_is_trimmed(self):
        proof = self._single(material_url="  https://example.com/a  ")
        self.assertEqual(proof.material_url, "https://example.com/a")

    def test_detail_is_trimmed(self):
        proof = self._single(material_url="https://example.com/a", detail="  说明  ")
        self.assertEqual(proof.detail, "说明")

    def test_same_normalized_value_gives_same_id(self):
        a = self._single(material_url="https://example.com/a")
        b = self._single(material_url="   https://example.com/a   ")
        self.assertEqual(a.proof_id, b.proof_id)

    def test_id_uses_same_value_as_object(self):
        """ID 与对象存储值同源：空白差异不产生新 ID。"""
        a = self._single(material_url="   ", detail="  说明  ")
        b = self._single(material_url=None, detail="说明")
        self.assertEqual(a.proof_id, b.proof_id)
        self.assertEqual((a.material_url, a.detail), (b.material_url, b.detail))
        self.assertEqual((a.material_url, a.detail), (None, "说明"))

    def test_internal_content_not_normalized(self):
        proof = self._single(
            material_url="https://example.com/A?b=1", detail="两份  空格"
        )
        self.assertEqual(proof.material_url, "https://example.com/A?b=1")
        self.assertEqual(proof.detail, "两份  空格")


class TestProofIdentityRequired(_ProofPayloadCase):
    """E-3：身份字段全空时必须显式 proof_id。"""

    def test_both_none_without_id_rejected(self):
        bundle = self._load([self._base(material_url=None, detail=None)])
        self.assertEqual(len(bundle.graph.proofs), 0)
        self.assertTrue(
            any("proof_id" in r.reason for r in bundle.rejected_items),
            bundle.rejected_items,
        )

    def test_both_empty_string_without_id_rejected(self):
        bundle = self._load([self._base(material_url="", detail="")])
        self.assertEqual(len(bundle.graph.proofs), 0)
        self.assertTrue(any("proof_id" in r.reason for r in bundle.rejected_items))

    def test_both_whitespace_without_id_rejected(self):
        bundle = self._load([self._base(material_url="   ", detail="   ")])
        self.assertEqual(len(bundle.graph.proofs), 0)
        self.assertTrue(any("proof_id" in r.reason for r in bundle.rejected_items))

    def test_both_empty_with_explicit_id_allowed(self):
        bundle = self._load(
            [self._base(proof_id="pf_explicit", material_url=None, detail=None)]
        )
        self.assertIn("pf_explicit", bundle.graph.proofs)
        self.assertEqual(bundle.rejected_items, [])

    def test_only_material_allows_auto_id(self):
        proof = self._single(material_url="https://example.com/a")
        self.assertTrue(proof.proof_id.startswith("pf_"))
        self.assertIsNone(proof.detail)

    def test_only_detail_allows_auto_id(self):
        proof = self._single(detail="公告原文")
        self.assertTrue(proof.proof_id.startswith("pf_"))
        self.assertIsNone(proof.material_url)

    def test_different_material_coexist(self):
        bundle = self._load(
            [
                self._base(material_url="https://example.com/a"),
                self._base(material_url="https://example.com/b"),
            ]
        )
        self.assertEqual(len(bundle.graph.proofs), 2, bundle.rejected_items)

    def test_same_material_different_detail_coexist(self):
        bundle = self._load(
            [
                self._base(material_url="https://example.com/a", detail="说明 A"),
                self._base(material_url="https://example.com/a", detail="说明 B"),
            ]
        )
        self.assertEqual(len(bundle.graph.proofs), 2, bundle.rejected_items)

    def test_two_no_identity_with_different_explicit_ids_coexist(self):
        bundle = self._load(
            [
                self._base(proof_id="pf_a", material_url=None, detail=None),
                self._base(proof_id="pf_b", material_url=None, detail=None),
            ]
        )
        self.assertEqual(len(bundle.graph.proofs), 2, bundle.rejected_items)
        self.assertEqual(sorted(bundle.graph.proofs), ["pf_a", "pf_b"])


class TestProofReimport(_ProofPayloadCase):
    """E-1：同一材料两次独立导入后可在内存中幂等合并。"""

    def test_two_independent_loads_merge_idempotently(self):
        item = self._base(
            material_url="https://example.com/a", detail="说明", status="UNVERIFIED"
        )
        first = self._load([item])
        time.sleep(1.1)
        second = self._load([item])

        p1 = next(iter(first.graph.proofs.values()))
        p2 = next(iter(second.graph.proofs.values()))
        self.assertEqual(p1.proof_id, p2.proof_id)
        self.assertNotEqual(p1.created_at, p2.created_at)

        first.graph.add_proof(p2)  # 必须幂等，不抛错
        self.assertEqual(len(first.graph.proofs), 1)
        self.assertEqual(
            first.graph.proofs[p1.proof_id].created_at, p1.created_at
        )

    def test_reimport_with_different_status_still_rejected(self):
        first = self._load(
            [self._base(material_url="https://example.com/a", status="UNVERIFIED")]
        )
        second = self._load(
            [self._base(material_url="https://example.com/a", status="DOCUMENTED")]
        )
        p1 = next(iter(first.graph.proofs.values()))
        p2 = next(iter(second.graph.proofs.values()))
        self.assertEqual(p1.proof_id, p2.proof_id)
        with self.assertRaises(models.ModelValidationError):
            first.graph.add_proof(p2)


class TestEntityConflictOnImport(unittest.TestCase):
    """P-1：JSON 导入路径的身份冲突处理（幂等 / 拒绝 / 不影响其它条目）。"""

    def test_duplicate_claim_same_content_idempotent(self):
        payload = fixtures.payload_copy()
        payload["claims"].append(dict(payload["claims"][0]))
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.claims), 1)
        self.assertEqual(bundle.rejected_items, [])

    def test_duplicate_claim_different_content_rejected(self):
        payload = fixtures.payload_copy()
        payload["claims"].append(
            dict(payload["claims"][0], claim_text="另一条完全不同的主张")
        )
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.claims), 1)
        self.assertEqual(
            bundle.graph.claims["c1"].claim_text, "曼城被英超指控 115 项财务违规"
        )
        self.assertTrue(
            any(r.kind == "claim" for r in bundle.rejected_items), bundle.rejected_items
        )

    def test_rejected_claim_does_not_block_other_entities(self):
        """V-10：单条冲突只拒绝该条，其它合法实体照常导入。"""
        payload = fixtures.payload_copy()
        payload["claims"].append(
            dict(payload["claims"][0], claim_text="冲突主张")
        )
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.records), 2)
        self.assertEqual(len(bundle.graph.underlying_evidences), 2)
        self.assertEqual(len(bundle.graph.links), 3)
        self.assertEqual(len(bundle.graph.relations), 1)
        self.assertEqual(len(bundle.graph.proofs), 1)
        bundle.graph.validate()

    def test_duplicate_record_different_text_rejected(self):
        payload = fixtures.payload_copy()
        dup = dict(payload["sources"][0])
        dup["raw_text"] = "完全不同的原文"
        payload["sources"].append(dup)
        bundle = load_manual_bundle(payload)
        self.assertEqual(
            bundle.graph.records["r1"].raw_text, fixtures.R1_TEXT
        )
        self.assertTrue(
            any(r.kind == "record" for r in bundle.rejected_items), bundle.rejected_items
        )

    def test_duplicate_record_same_content_idempotent(self):
        payload = fixtures.payload_copy()
        payload["sources"].append(dict(payload["sources"][0]))
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.records), 2)
        self.assertEqual(bundle.rejected_items, [])

    def test_duplicate_link_same_id_different_span_rejected(self):
        payload = fixtures.payload_copy()
        payload["links"][0]["link_id"] = "lnk_fixed"
        payload["links"].append(dict(payload["links"][1], link_id="lnk_fixed"))
        bundle = load_manual_bundle(payload)
        self.assertEqual(
            bundle.graph.links["lnk_fixed"].supporting_evidence_span,
            "charged with 115 breaches",
        )
        self.assertTrue(
            any(r.kind == "link" for r in bundle.rejected_items), bundle.rejected_items
        )

    def test_duplicate_relation_different_class_rejected(self):
        payload = fixtures.payload_copy()
        payload["relations"].append(
            dict(
                payload["relations"][0],
                relation_class="POSSIBLE_LINK",
                relation_type="SHARES_SOURCE",
                relation_code=None,
            )
        )
        bundle = load_manual_bundle(payload)
        self.assertEqual(
            bundle.graph.relations["rel1"].relation_class, "MUST_LINK"
        )
        self.assertTrue(
            any(r.kind == "relation" for r in bundle.rejected_items),
            bundle.rejected_items,
        )

    def test_conflict_status_cannot_be_flipped_by_reimport(self):
        """P-1：同 ID 把 UNRESOLVED 改成 RESOLVED 不得静默生效。"""
        payload = fixtures.payload_copy()
        payload["conflicts"] = [
            {
                "conflict_id": "cf1",
                "claim_id": "c1",
                "element_ids": ["e1"],
                "conflict_status": "UNRESOLVED",
            }
        ]
        first = load_manual_bundle(payload)
        self.assertTrue(first.graph.conflicts["cf1"].triggers_e0)

        payload["conflicts"].append(
            {
                "conflict_id": "cf1",
                "claim_id": "c1",
                "element_ids": ["e1"],
                "conflict_status": "RESOLVED",
            }
        )
        second = load_manual_bundle(payload)
        self.assertEqual(
            second.graph.conflicts["cf1"].conflict_status, "UNRESOLVED"
        )
        self.assertTrue(second.graph.conflicts["cf1"].triggers_e0)
        self.assertTrue(
            any(r.kind == "conflict" for r in second.rejected_items),
            second.rejected_items,
        )

    def test_duplicate_conflict_same_content_idempotent(self):
        payload = fixtures.payload_copy()
        entry = {
            "conflict_id": "cf1",
            "claim_id": "c1",
            "element_ids": ["e1"],
        }
        payload["conflicts"] = [entry, dict(entry)]
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.conflicts), 1)
        self.assertEqual(bundle.rejected_items, [])


class TestProofFallbackWarning(_ProofPayloadCase):
    """P-5：Proof 层 V-6 回退 warning 必须说明缺失字段。"""

    def _warning(self, bundle):
        hits = [w for w in bundle.warnings if "V-6" in w]
        self.assertEqual(len(hits), 1, bundle.warnings)
        return hits[0]

    def test_missing_review_is_named(self):
        bundle = self._load(
            [
                self._base(
                    status="HUMAN_VERIFIED",
                    material_url="https://example.com/a",
                )
            ]
        )
        self.assertIn("review 缺失", self._warning(bundle))

    def test_missing_fields_are_listed(self):
        bundle = self._load(
            [
                self._base(
                    status="HUMAN_VERIFIED",
                    material_url="https://example.com/a",
                    review={"reviewer": "运营负责人", "reviewed_at": "2026-11-09T10:00:00+08:00"},
                )
            ]
        )
        warning = self._warning(bundle)
        for field in ("reason", "materials", "claim_ids", "conclusion"):
            self.assertIn(field, warning, warning)

    def test_warning_names_proof_id_and_keeps_record(self):
        bundle = self._load(
            [self._base(proof_id="pf_keep", status="HUMAN_VERIFIED")]
        )
        warning = self._warning(bundle)
        self.assertIn("pf_keep", warning)
        self.assertIn("证明记录已保留", warning)
        self.assertIn("pf_keep", bundle.graph.proofs)

    def test_warning_parity_with_relation_layer(self):
        """P-5：两层 warning 的信息完整度必须一致（都点名缺失字段）。"""
        relation_payload = fixtures.payload_copy()
        relation_payload["relations"][0]["status"] = "HUMAN_VERIFIED"
        relation_payload["relations"][0].pop("review", None)
        relation_bundle = load_manual_bundle(relation_payload)
        relation_warning = [w for w in relation_bundle.warnings if "V-6" in w][0]

        proof_bundle = self._load(
            [
                self._base(
                    status="HUMAN_VERIFIED",
                    material_url="https://example.com/a",
                )
            ]
        )
        proof_warning = self._warning(proof_bundle)

        for warning in (relation_warning, proof_warning):
            self.assertIn("HUMAN_VERIFIED", warning)
            self.assertIn("V-6", warning)
            self.assertIn("不完整", warning)

    def test_complete_review_has_no_warning(self):
        bundle = self._load(
            [
                self._base(
                    status="HUMAN_VERIFIED",
                    review=fixtures.valid_review(),
                    material_url="https://example.com/a",
                )
            ]
        )
        self.assertEqual(bundle.warnings, [])
        proof = next(iter(bundle.graph.proofs.values()))
        self.assertEqual(proof.status, "HUMAN_VERIFIED")


class TestRejectedItemId(unittest.TestCase):
    """KL-1：``rejected_items[].item_id`` 必须与真实实体 ID 对应。

    旧实现只探测 ``record_id / ue_id / link_id / relation_id / proof_id /
    claim_id``：origin 的拒绝记录 ``item_id`` 恒为 ``None``；conflict 的
    payload 同时带 ``conflict_id`` 与 ``claim_id``，会被错挂到 claim 上。
    """

    def _rejected(self, bundle, kind):
        return [r for r in bundle.rejected_items if r.kind == kind]

    # -- 修复点：origin / conflict -------------------------------------
    def test_origin_rejection_uses_origin_id(self):
        payload = fixtures.payload_copy()
        payload["origins"].append(
            dict(payload["origins"][1], publisher_id="evil.example")
        )
        bundle = load_manual_bundle(payload)
        items = self._rejected(bundle, "origin")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].item_id, "o2")

    def test_conflict_rejection_uses_conflict_id(self):
        payload = fixtures.payload_copy()
        payload["conflicts"] = [
            {"conflict_id": "cf1", "claim_id": "c1", "element_ids": ["e1"]},
            {
                "conflict_id": "cf1",
                "claim_id": "c1",
                "element_ids": ["e1"],
                "conflict_status": "RESOLVED",
            },
        ]
        bundle = load_manual_bundle(payload)
        items = self._rejected(bundle, "conflict")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].item_id, "cf1")
        # 不得错挂到 claim 上
        self.assertNotEqual(items[0].item_id, "c1")

    def test_conflict_id_wins_over_claim_id(self):
        """conflict 的 payload 同时含两个键时，必须优先取 conflict_id。"""
        payload = fixtures.payload_copy()
        payload["conflicts"] = [
            {"conflict_id": "cf1", "claim_id": "c1", "element_ids": ["e1"]},
            {"conflict_id": "cf1", "claim_id": "c1", "element_ids": ["e9"]},
        ]
        bundle = load_manual_bundle(payload)
        item = self._rejected(bundle, "conflict")[0]
        self.assertEqual(item.item_id, "cf1")

    # -- 其它类型不得回归 ----------------------------------------------
    def test_other_kinds_keep_their_ids(self):
        payload = fixtures.payload_copy()
        # record
        dup_record = dict(payload["sources"][0], raw_text="完全不同的原文")
        payload["sources"].append(dup_record)
        # evidence
        dup_ue = dict(payload["evidences"][0], span="City face 115 charges")
        payload["evidences"].append(dup_ue)
        # claim
        payload["claims"].append(dict(payload["claims"][0], claim_text="冲突主张"))
        # link
        payload["links"][0]["link_id"] = "lnk_fixed"
        payload["links"].append(
            dict(payload["links"][1], link_id="lnk_fixed")
        )
        # relation
        payload["relations"].append(
            dict(
                payload["relations"][0],
                relation_class="POSSIBLE_LINK",
                relation_type="SHARES_SOURCE",
                relation_code=None,
            )
        )
        # proof
        payload["independence_proofs"].append(
            dict(
                payload["independence_proofs"][0],
                material_url="https://example.com/other",
            )
        )
        bundle = load_manual_bundle(payload)
        expected = {
            "record": "r1",
            "evidence": "u1",
            "claim": "c1",
            "link": "lnk_fixed",
            "relation": "rel1",
            "proof": "pf1",
        }
        for kind, entity_id in expected.items():
            with self.subTest(kind=kind):
                items = self._rejected(bundle, kind)
                self.assertEqual(len(items), 1, bundle.rejected_items)
                self.assertEqual(items[0].item_id, entity_id)

    def test_rejected_item_shape_unchanged(self):
        """格式不变：四个字段，``to_dict`` 键集合固定。"""
        payload = fixtures.payload_copy()
        payload["origins"].append(
            dict(payload["origins"][1], publisher_id="evil.example")
        )
        bundle = load_manual_bundle(payload)
        item = self._rejected(bundle, "origin")[0]
        self.assertEqual(
            set(item.to_dict()),
            {"kind", "item_id", "path", "reason"},
        )
        self.assertTrue(item.path.startswith("$.origins["))
        self.assertTrue(item.reason)

    def test_rejection_does_not_change_import_result(self):
        """KL-1 只改 ID 记录，不影响实体导入结果与图校验。"""
        payload = fixtures.payload_copy()
        payload["origins"].append(
            dict(payload["origins"][1], publisher_id="evil.example")
        )
        bundle = load_manual_bundle(payload)
        self.assertEqual(len(bundle.graph.origins), 2)
        self.assertEqual(bundle.graph.origins["o2"].publisher_id, "bbc.co.uk")
        bundle.graph.validate()


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
