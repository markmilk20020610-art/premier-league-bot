"""T1-A：数据模型测试。

覆盖用户验收清单第 1–8 项，并补充 Q3 / Q4 / Q5 的模型级锚点。
"""

from __future__ import annotations

import dataclasses
import unittest

from tests.topic_verifier import fixtures
from tools.topic_verifier import models
from tools.topic_verifier.models import (
    LEVEL_ORDER,
    NOT_VERIFIABLE,
    Claim,
    Element,
    IndependenceProof,
    ModelValidationError,
    Record,
    Relation,
    ReviewRecord,
    UnderlyingEvidence,
    min_level,
    sha256_text,
)


class TestRecordValidation(unittest.TestCase):
    """1. Record 基础数据校验。"""

    def _record(self, **overrides):
        kwargs = dict(
            record_id="r1",
            url="https://www.bbc.co.uk/sport/1",
            canonical_url="https://www.bbc.co.uk/sport/1",
            publisher_id="bbc.co.uk",
            fetch_status="ok",
            title="t",
            raw_text="hello world",
        )
        kwargs.update(overrides)
        return Record(**kwargs)

    def test_valid_record(self):
        rec = self._record()
        self.assertEqual(rec.raw_text_sha256, sha256_text("hello world"))
        self.assertTrue(rec.is_countable)

    def test_empty_url_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._record(url="")

    def test_illegal_fetch_status_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._record(fetch_status="done")

    def test_tampered_sha256_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._record(raw_text_sha256="0" * 64)

    def test_blocked_record_not_countable(self):
        rec = self._record(fetch_status="fetch_blocked")
        self.assertFalse(rec.is_countable)

    def test_parser_unavailable_not_countable(self):
        rec = self._record(fetch_status="PARSER_UNAVAILABLE")
        self.assertFalse(rec.is_countable)

    def test_record_is_immutable(self):
        rec = self._record()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            rec.raw_text = "tampered"  # type: ignore[misc]


class TestMultiplicity(unittest.TestCase):
    """2–5. 多对多关系。"""

    @classmethod
    def setUpClass(cls):
        cls.graph = fixtures.build_graph()

    def test_one_record_multiple_origins(self):
        """2. 一个 Record 对应多个 Reporting Origin。"""
        self.assertEqual(self.graph.origins_for_record("r2"), ["o1", "o2"])

    def test_one_origin_multiple_records(self):
        """一个 Origin 关联多条 Record。"""
        self.assertEqual(sorted(self.graph.records_for_origin("o1")), ["r1", "r2"])

    def test_one_origin_multiple_evidences(self):
        """3. 一个 Reporting Origin 对应多个 Underlying Evidence。"""
        self.assertEqual(sorted(self.graph.evidences_for_origin("o2")), ["u1", "u2"])

    def test_multiple_origins_share_one_evidence(self):
        """4. 多个 Reporting Origin 引用同一个 Underlying Evidence。"""
        self.assertEqual(self.graph.origins_for_evidence("u1"), ["o1", "o2"])

    def test_one_evidence_multiple_elements(self):
        """5. 一个 Evidence 支持多个 Element。"""
        self.assertEqual(sorted(self.graph.elements_for_evidence("u1")), ["e1", "e2"])

    def test_one_evidence_multiple_records(self):
        """多篇报道引用同一底层证据。"""
        self.assertEqual(sorted(self.graph.records_for_evidence("u1")), ["r1", "r2"])

    def test_each_link_verified_independently(self):
        """同一 ue 的两条 link 各自独立，不得互相借用。"""
        links = {lk.element_id: lk for lk in self.graph.links_for_evidence("u1")}
        self.assertEqual(links["e1"].support_type, "direct")
        self.assertEqual(links["e2"].support_type, "direct")
        self.assertNotEqual(links["e1"].link_id, links["e2"].link_id)

    def test_graph_validate_passes(self):
        self.graph.validate()

    def test_graph_stats(self):
        stats = self.graph.stats()
        self.assertEqual(stats["record_count"], 2)
        self.assertEqual(stats["origin_count"], 2)
        self.assertEqual(stats["underlying_evidence_count"], 2)
        self.assertEqual(stats["element_count"], 2)
        self.assertEqual(stats["link_count"], 3)


class TestRelationStructure(unittest.TestCase):
    """6. relations[] 六项必要信息完整。"""

    def test_six_slots_present(self):
        rel = fixtures.build_graph().relations["rel1"]
        report = rel.required_slot_report()
        self.assertEqual(set(report), set(Relation.REQUIRED_SLOTS))
        self.assertTrue(all(report.values()), report)

    def test_direction_required(self):
        with self.assertRaises(ModelValidationError):
            Relation(
                relation_id="rel_x",
                relation_class="MUST_LINK",
                relation_type="SAME_ROOT",
                from_ue="u1",
                to_ue="",
                claim_ids=("c1",),
            )

    def test_claim_scope_required(self):
        with self.assertRaises(ModelValidationError):
            Relation(
                relation_id="rel_x",
                relation_class="MUST_LINK",
                relation_type="SAME_ROOT",
                from_ue="u1",
                to_ue="u2",
                claim_ids=(),
            )

    def test_self_loop_rejected(self):
        with self.assertRaises(ModelValidationError):
            Relation(
                relation_id="rel_x",
                relation_class="MUST_LINK",
                relation_type="SAME_ROOT",
                from_ue="u1",
                to_ue="u1",
                claim_ids=("c1",),
            )

    def test_type_class_mismatch_rejected(self):
        """非法关系类型 / 类型与类不匹配 → 拒绝。"""
        with self.assertRaises(ModelValidationError):
            Relation(
                relation_id="rel_x",
                relation_class="MUST_LINK",
                relation_type="SHARES_SOURCE",
                from_ue="u1",
                to_ue="u2",
                claim_ids=("c1",),
            )

    def test_unknown_relation_type_rejected(self):
        with self.assertRaises(ModelValidationError):
            Relation(
                relation_id="rel_x",
                relation_class="MUST_LINK",
                relation_type="TOTALLY_MADE_UP",
                from_ue="u1",
                to_ue="u2",
                claim_ids=("c1",),
            )

    def test_code_class_mismatch_rejected(self):
        with self.assertRaises(ModelValidationError):
            Relation(
                relation_id="rel_x",
                relation_class="CANNOT_LINK",
                relation_type="SAME_ROOT",
                relation_code="ML-4",
                from_ue="u1",
                to_ue="u2",
                claim_ids=("c1",),
            )


class TestReviewRequirement(unittest.TestCase):
    """7. HUMAN_VERIFIED 缺少审核字段时拒绝。"""

    def test_relation_human_verified_without_review_rejected(self):
        with self.assertRaises(ModelValidationError):
            Relation(
                relation_id="rel_x",
                relation_class="MUST_LINK",
                relation_type="SAME_ROOT",
                from_ue="u1",
                to_ue="u2",
                claim_ids=("c1",),
                status="HUMAN_VERIFIED",
            )

    def test_relation_human_verified_incomplete_review_rejected(self):
        with self.assertRaises(ModelValidationError):
            Relation(
                relation_id="rel_x",
                relation_class="MUST_LINK",
                relation_type="SAME_ROOT",
                from_ue="u1",
                to_ue="u2",
                claim_ids=("c1",),
                status="HUMAN_VERIFIED",
                review=ReviewRecord(
                    reviewer="x",
                    reviewed_at="2026-11-09T10:00:00+08:00",
                    reason="",
                    materials=(),
                    claim_ids=(),
                    conclusion="",
                ),
            )

    def test_proof_human_verified_without_review_rejected(self):
        with self.assertRaises(ModelValidationError):
            IndependenceProof(
                proof_id="pf_x",
                object_type="REPORTING_ACQUISITION",
                subject_id="u1",
                status="HUMAN_VERIFIED",
            )

    def test_review_missing_fields_reported(self):
        review = ReviewRecord(reviewer="", reviewed_at="", reason="", conclusion="")
        self.assertEqual(
            set(review.missing_fields()),
            {"reviewer", "reviewed_at", "reason", "materials", "claim_ids", "conclusion"},
        )
        self.assertFalse(review.is_complete())

    def test_valid_review_complete(self):
        review = ReviewRecord.from_dict(fixtures.valid_review())
        self.assertTrue(review.is_complete())
        review.validate()


class TestHistoryImmutable(unittest.TestCase):
    """8. 历史记录不能被覆盖。"""

    def test_relation_cannot_be_mutated(self):
        rel = fixtures.build_graph().relations["rel1"]
        with self.assertRaises(dataclasses.FrozenInstanceError):
            rel.status = "UNVERIFIED"  # type: ignore[misc]

    def test_supersede_keeps_old_record(self):
        rel = fixtures.build_graph().relations["rel1"]
        newer = dataclasses.replace(rel, relation_id="rel2", superseded_by=None)
        old = dataclasses.replace(rel, superseded_by="rel2")
        self.assertIsNone(rel.superseded_by)
        self.assertEqual(old.superseded_by, "rel2")
        self.assertEqual(old.status, rel.status)
        self.assertNotEqual(old.relation_id, newer.relation_id)

    def test_evidence_text_immutable_and_hash_checked(self):
        ue = UnderlyingEvidence(ue_id="u1", evidence_text="abc", record_ids=("r1",))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            ue.evidence_text = "xyz"  # type: ignore[misc]
        with self.assertRaises(ModelValidationError):
            UnderlyingEvidence(
                ue_id="u1",
                evidence_text="abc",
                record_ids=("r1",),
                evidence_sha256=sha256_text("different"),
            )


class TestLevelOrder(unittest.TestCase):
    """Q4：LEVEL_ORDER 与 NOT_VERIFIABLE。"""

    def test_level_order_values(self):
        self.assertEqual(LEVEL_ORDER, {"E0": 0, "E1": 1, "E2": 2, "E3": 3, "E4": 4})

    def test_not_verifiable_excluded_from_order(self):
        self.assertNotIn(NOT_VERIFIABLE, LEVEL_ORDER)

    def test_min_level_ignores_not_verifiable(self):
        self.assertEqual(min_level(["E0", NOT_VERIFIABLE]), "E0")
        self.assertEqual(min_level(["E4", "E2"]), "E2")

    def test_min_level_all_not_verifiable(self):
        self.assertEqual(min_level([NOT_VERIFIABLE]), NOT_VERIFIABLE)

    def test_min_level_empty(self):
        self.assertEqual(min_level([]), NOT_VERIFIABLE)

    def test_not_verifiable_not_converted_to_e0(self):
        claim = Claim(
            claim_id="c1",
            claim_text="x",
            claim_evidence_model="FACT_ABOUT_WORLD",
            required_elements=(Element("e1", "c1", "ACTION", "做", is_material=True),),
            level=NOT_VERIFIABLE,
        )
        self.assertEqual(claim.level, NOT_VERIFIABLE)
        self.assertNotEqual(claim.level, "E0")

    def test_not_verifiable_with_element_summary_rejected(self):
        with self.assertRaises(ModelValidationError):
            Claim(
                claim_id="c1",
                claim_text="x",
                claim_evidence_model="FACT_ABOUT_WORLD",
                required_elements=(Element("e1", "c1", "ACTION", "做", is_material=True),),
                level=NOT_VERIFIABLE,
                element_level_summary={"e1": "E1"},
            )

    def test_illegal_level_rejected(self):
        with self.assertRaises(ModelValidationError):
            Claim(
                claim_id="c1",
                claim_text="x",
                claim_evidence_model="FACT_ABOUT_WORLD",
                required_elements=(Element("e1", "c1", "ACTION", "做", is_material=True),),
                level="E9",
            )


class TestElementRules(unittest.TestCase):
    """要素级规则：is_material 强制、九种类型。"""

    def test_forced_material_types(self):
        for element_type in ("ACTOR", "ACTION", "OUTCOME"):
            element = Element("e1", "c1", element_type, "v", is_material=True)
            self.assertTrue(element.is_material)

    def test_forced_material_cannot_be_false(self):
        with self.assertRaises(ModelValidationError):
            Element("e1", "c1", "ACTION", "v", is_material=False)

    def test_non_forced_type_defaults_false(self):
        element = Element("e1", "c1", "SCOPE", "v")
        self.assertFalse(element.is_material)

    def test_create_uses_origin_span(self):
        element = Element.create(
            "e1", "c1", "AMOUNT", "4000万", claim_origin_span="转会费 4000万 英镑"
        )
        self.assertTrue(element.is_material)
        element2 = Element.create(
            "e2", "c1", "AMOUNT", "5000万", claim_origin_span="转会费 4000万 英镑"
        )
        self.assertFalse(element2.is_material)

    def test_illegal_element_type_rejected(self):
        with self.assertRaises(ModelValidationError):
            Element("e1", "c1", "SOMETHING", "v", is_material=True)


class TestQ3Q5ModelAnchors(unittest.TestCase):
    """Q3 空 element_ids 语义、Q5 空 publishable_subset。"""

    def test_empty_element_ids_is_claim_level(self):
        rel = Relation(
            relation_id="rel_x",
            relation_class="MUST_LINK",
            relation_type="SAME_ROOT",
            from_ue="u1",
            to_ue="u2",
            claim_ids=("c1",),
            element_ids=(),
        )
        self.assertTrue(rel.is_claim_level)
        self.assertEqual(rel.scope, "CLAIM")
        self.assertEqual(rel.resolved_element_ids(), ())

    def test_empty_element_ids_does_not_expand_to_all(self):
        claim = Claim(
            claim_id="c1",
            claim_text="x",
            claim_evidence_model="FACT_ABOUT_WORLD",
            required_elements=(
                Element("e1", "c1", "ACTION", "a", is_material=True),
                Element("e2", "c1", "COUNT", "1", is_material=True),
            ),
        )
        rel = Relation(
            relation_id="rel_x",
            relation_class="MUST_LINK",
            relation_type="SAME_ROOT",
            from_ue="u1",
            to_ue="u2",
            claim_ids=("c1",),
            element_ids=(),
        )
        self.assertEqual(rel.resolved_element_ids(claim), ())
        self.assertFalse(rel.affects_element("e1"))
        self.assertFalse(rel.affects_element("e2"))

    def test_element_level_relation_only_affects_listed(self):
        rel = Relation(
            relation_id="rel_x",
            relation_class="CANNOT_LINK",
            relation_type="CONTRADICTS",
            from_ue="u1",
            to_ue="u2",
            claim_ids=("c1",),
            element_ids=("e2",),
        )
        self.assertEqual(rel.scope, "ELEMENT")
        self.assertTrue(rel.affects_element("e2"))
        self.assertFalse(rel.affects_element("e1"))

    def test_empty_publishable_subset_requires_none_text(self):
        with self.assertRaises(ModelValidationError):
            Claim(
                claim_id="c1",
                claim_text="原始主张文本",
                claim_evidence_model="FACT_ABOUT_WORLD",
                required_elements=(Element("e1", "c1", "ACTION", "a", is_material=True),),
                publishable_subset=(),
                blocking_elements=("e1",),
                reduced_claim_text="原始主张文本",
            )

    def test_publishable_and_blocking_must_not_overlap(self):
        with self.assertRaises(ModelValidationError):
            Claim(
                claim_id="c1",
                claim_text="x",
                claim_evidence_model="FACT_ABOUT_WORLD",
                required_elements=(
                    Element("e1", "c1", "ACTION", "a", is_material=True),
                    Element("e2", "c1", "COUNT", "1", is_material=True),
                ),
                publishable_subset=("e1",),
                blocking_elements=("e1",),
                reduced_claim_text="a",
            )


class TestNoRegressionFields(unittest.TestCase):
    """防回潮：shared_basis / evidence_origin_count 不得出现。"""

    def test_no_shared_basis_in_any_model(self):
        for name in dir(models):
            obj = getattr(models, name)
            if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
                continue
            if dataclasses.is_dataclass(obj) and isinstance(obj, type):
                field_names = {f.name for f in dataclasses.fields(obj)}
                self.assertNotIn("shared_basis", field_names, name)
                self.assertNotIn("evidence_origin_count", field_names, name)

    def test_claim_has_no_shared_basis(self):
        claim = fixtures.build_graph().claims["c1"]
        self.assertFalse(hasattr(claim, "shared_basis"))

    def test_relation_has_no_shared_basis(self):
        rel = fixtures.build_graph().relations["rel1"]
        self.assertFalse(hasattr(rel, "shared_basis"))


class TestDeepImmutability(unittest.TestCase):
    """F-5：frozen dataclass 的映射字段不得被外部原地改写。"""

    @staticmethod
    def _claim(level: str = "E2") -> models.Claim:
        return models.Claim(
            claim_id="c1",
            claim_text="某球员转会",
            claim_evidence_model="FACT_ABOUT_WORLD",
            required_elements=(
                models.Element(
                    element_id="e1",
                    claim_id="c1",
                    element_type="ACTION",
                    value="转会",
                    is_material=True,
                ),
            ),
            element_level_summary={"e1": level},
            independent_support_count_by_element={"e1": 1},
        )

    def test_element_level_summary_not_mutable(self):
        claim = self._claim()
        with self.assertRaises(TypeError):
            claim.element_level_summary["e1"] = "E4"  # type: ignore[index]
        self.assertEqual(claim.element_level_summary["e1"], "E2")

    def test_support_count_by_element_not_mutable(self):
        claim = self._claim()
        with self.assertRaises(TypeError):
            claim.independent_support_count_by_element["e1"] = 99  # type: ignore[index]
        self.assertEqual(claim.independent_support_count_by_element["e1"], 1)

    def test_computed_claim_level_cannot_be_inflated(self):
        """F-5：外部无法通过改写映射把 E2 抬到 E4。"""
        claim = self._claim("E2")
        self.assertEqual(claim.computed_claim_level(), "E2")
        with self.assertRaises(TypeError):
            claim.element_level_summary["e1"] = "E4"  # type: ignore[index]
        self.assertEqual(claim.computed_claim_level(), "E2")

    def test_conflict_history_entries_not_mutable(self):
        conflict = models.ConflictRecord(
            conflict_id="cf1",
            claim_id="c1",
            element_ids=("e1",),
            conflict_history=({"state": "UNRESOLVED"},),
        )
        with self.assertRaises(TypeError):
            conflict.conflict_history[0]["state"] = "RESOLVED"  # type: ignore[index]
        self.assertEqual(conflict.conflict_history[0]["state"], "UNRESOLVED")

    def test_immutable_mappings_still_serializable(self):
        """F-5：只读视图不得破坏 to_dict / from_dict。"""
        claim = self._claim()
        data = claim.to_dict()
        self.assertEqual(data["element_level_summary"], {"e1": "E2"})
        self.assertEqual(data["independent_support_count_by_element"], {"e1": 1})
        self.assertIsInstance(data["element_level_summary"], dict)

        restored = models.Claim.from_dict(data)
        self.assertEqual(restored.to_dict(), data)
        self.assertEqual(restored.computed_claim_level(), "E2")

    def test_conflict_history_roundtrip(self):
        conflict = models.ConflictRecord(
            conflict_id="cf1",
            claim_id="c1",
            element_ids=("e1",),
            conflict_history=({"state": "UNRESOLVED"},),
        )
        data = conflict.to_dict()
        self.assertEqual(data["conflict_history"], [{"state": "UNRESOLVED"}])
        restored = models.ConflictRecord.from_dict(data)
        self.assertEqual(restored.to_dict(), data)


class TestLinkSpanInvariant(unittest.TestCase):
    """G-2：模型层不允许无原文锚点的 link（任何状态都不行）。"""

    def _link(self, span, status="UNVERIFIED"):
        return models.ClaimEvidenceLink(
            link_id="l1",
            claim_id="c1",
            element_id="e1",
            ue_id="u1",
            record_id="r1",
            supporting_evidence_span=span,
            verification_status=status,
        )

    def test_none_span_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._link(None)

    def test_empty_span_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._link("")

    def test_blank_span_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._link("   ")

    def test_blank_span_rejected_even_when_verified(self):
        with self.assertRaises(ModelValidationError):
            self._link("   ", "HUMAN_VERIFIED")

    def test_non_string_span_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._link(115)

    def test_span_with_human_verified_allowed(self):
        link = self._link("completed his move", "HUMAN_VERIFIED")
        self.assertEqual(link.verification_status, "HUMAN_VERIFIED")


class TestGraphLinkSpanEnforcement(unittest.TestCase):
    """G-2：add_link / validate / from_dict 三个入口都强制严格子串。"""

    RAW = (
        "Manchester City have been charged with 115 breaches of Premier League "
        "financial rules, the league said on Monday."
    )
    GOOD = "charged with 115 breaches of Premier League financial rules"
    FAKE = "City have been acquitted of all charges"

    def _base(self) -> models.TopicGraph:
        graph = models.TopicGraph()
        graph.add_record(
            Record(
                record_id="r1",
                url="https://example.com/a",
                canonical_url="https://example.com/a",
                publisher_id="example.com",
                fetch_status="manual_paste",
                raw_text=self.RAW,
            )
        )
        graph.add_claim(
            Claim(
                claim_id="c1",
                claim_text="City were charged",
                claim_evidence_model="FACT_ABOUT_WORLD",
                required_elements=(Element.create("e1", "c1", "ACTION", "charged"),),
            )
        )
        graph.add_underlying_evidence(
            UnderlyingEvidence(ue_id="u1", evidence_text=self.GOOD, record_ids=("r1",))
        )
        return graph

    def _link(self, span, status="UNVERIFIED", link_id="lnk1", record_id="r1"):
        return models.ClaimEvidenceLink(
            link_id=link_id,
            claim_id="c1",
            element_id="e1",
            ue_id="u1",
            record_id=record_id,
            supporting_evidence_span=span,
            verification_status=status,
        )

    def test_add_link_accepts_valid_span(self):
        graph = self._base()
        graph.add_link(self._link(self.GOOD))
        self.assertIn("lnk1", graph.links)
        graph.validate()

    def test_add_link_rejects_fake_span(self):
        graph = self._base()
        with self.assertRaises(ModelValidationError):
            graph.add_link(self._link(self.FAKE))
        self.assertNotIn("lnk1", graph.links, "被拒绝的 link 不得先入字典")

    def test_add_link_rejects_fake_span_with_human_verified(self):
        graph = self._base()
        with self.assertRaises(ModelValidationError):
            graph.add_link(self._link(self.FAKE, "HUMAN_VERIFIED"))
        self.assertNotIn("lnk1", graph.links)

    def test_add_link_rejects_whitespace_variant(self):
        graph = self._base()
        with self.assertRaises(ModelValidationError):
            graph.add_link(
                self._link(
                    "charged with  115 breaches of Premier League financial rules"
                )
            )

    def test_add_link_rejects_punctuation_variant(self):
        graph = self._base()
        with self.assertRaises(ModelValidationError):
            graph.add_link(
                self._link(
                    "charged with 115 breaches of Premier League financial rules."
                )
            )

    def test_add_link_rejects_missing_record(self):
        graph = self._base()
        with self.assertRaises(ModelValidationError):
            graph.add_link(self._link(self.GOOD, record_id="r_missing"))

    def test_validate_rejects_bypassed_link(self):
        """绕过 add_link 直接写字典，validate 必须发现。"""
        graph = self._base()
        graph.add_link(self._link(self.GOOD))
        graph.links["lnk1"] = self._link(self.FAKE)  # 旁路写入
        with self.assertRaises(ModelValidationError):
            graph.validate()

    def test_from_dict_rejects_fake_span(self):
        graph = self._base()
        graph.add_link(self._link(self.GOOD))
        data = graph.to_dict()
        data["links"]["lnk1"]["supporting_evidence_span"] = self.FAKE
        with self.assertRaises(ModelValidationError):
            models.TopicGraph.from_dict(data)

    def test_from_dict_rejects_empty_span(self):
        graph = self._base()
        graph.add_link(self._link(self.GOOD))
        data = graph.to_dict()
        data["links"]["lnk1"]["supporting_evidence_span"] = ""
        with self.assertRaises(ModelValidationError):
            models.TopicGraph.from_dict(data)

    def test_from_dict_accepts_valid_graph(self):
        graph = self._base()
        graph.add_link(self._link(self.GOOD))
        restored = models.TopicGraph.from_dict(graph.to_dict())
        self.assertEqual(restored.to_dict(), graph.to_dict())


class TestConflictHistoryDeepFreeze(unittest.TestCase):
    """G-1：conflict_history 必须递归冻结，且与原始对象断开引用。"""

    @staticmethod
    def _conflict(history):
        return models.ConflictRecord(
            conflict_id="cf1",
            claim_id="c1",
            element_ids=("e1",),
            conflict_history=history,
        )

    def test_level1_mapping_write_fails(self):
        cf = self._conflict(({"state": "UNRESOLVED"},))
        with self.assertRaises(TypeError):
            cf.conflict_history[0]["state"] = "RESOLVED"  # type: ignore[index]
        self.assertEqual(cf.conflict_history[0]["state"], "UNRESOLVED")

    def test_level2_mapping_write_fails(self):
        cf = self._conflict(({"from": {"status": "UNRESOLVED"}},))
        with self.assertRaises(TypeError):
            cf.conflict_history[0]["from"]["status"] = "RESOLVED"  # type: ignore[index]
        self.assertEqual(cf.conflict_history[0]["from"]["status"], "UNRESOLVED")

    def test_level3_mapping_write_fails(self):
        cf = self._conflict(({"a": {"b": {"c": "UNRESOLVED"}}},))
        with self.assertRaises(TypeError):
            cf.conflict_history[0]["a"]["b"]["c"] = "RESOLVED"  # type: ignore[index]
        self.assertEqual(cf.conflict_history[0]["a"]["b"]["c"], "UNRESOLVED")

    def test_nested_list_cannot_append(self):
        cf = self._conflict(({"evidence_ids": ["u1"]},))
        with self.assertRaises(AttributeError):
            cf.conflict_history[0]["evidence_ids"].append("u_bogus")
        self.assertEqual(cf.conflict_history[0]["evidence_ids"], ("u1",))

    def test_nested_list_cannot_be_index_assigned(self):
        cf = self._conflict(({"evidence_ids": ["u1"]},))
        with self.assertRaises(TypeError):
            cf.conflict_history[0]["evidence_ids"][0] = "u_bogus"  # type: ignore[index]

    def test_nested_list_is_tuple(self):
        cf = self._conflict(({"evidence_ids": ["u1", "u2"]},))
        self.assertIsInstance(cf.conflict_history[0]["evidence_ids"], tuple)

    def test_original_nested_object_disconnected(self):
        inner = {"status": "UNRESOLVED"}
        cf = self._conflict(({"from": inner},))
        inner["status"] = "RESOLVED"
        self.assertEqual(cf.conflict_history[0]["from"]["status"], "UNRESOLVED")

    def test_original_list_disconnected(self):
        ids = ["u1"]
        cf = self._conflict(({"evidence_ids": ids},))
        ids.append("u_bogus")
        self.assertEqual(cf.conflict_history[0]["evidence_ids"], ("u1",))

    def test_serialized_dict_mutation_does_not_affect_model(self):
        cf = self._conflict(({"from": {"status": "UNRESOLVED"}},))
        data = cf.to_dict()
        data["conflict_history"][0]["from"]["status"] = "RESOLVED"
        self.assertEqual(cf.conflict_history[0]["from"]["status"], "UNRESOLVED")

    def test_roundtrip_keeps_deep_immutability(self):
        cf = self._conflict(({"from": {"status": "UNRESOLVED"}, "ids": [1, 2]},))
        back = models.ConflictRecord.from_dict(cf.to_dict())
        self.assertEqual(back.to_dict(), cf.to_dict())
        with self.assertRaises(TypeError):
            back.conflict_history[0]["from"]["status"] = "RESOLVED"  # type: ignore[index]
        with self.assertRaises(AttributeError):
            back.conflict_history[0]["ids"].append(3)

    def test_unsupported_type_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._conflict(({"weird": {1, 2}},))

    def test_non_mapping_entry_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._conflict(("plain string",))

    def test_deeply_nested_still_serializable(self):
        cf = self._conflict(
            ({"a": {"b": [1, {"c": "x"}]}, "ok": True, "n": 1.5, "z": None},)
        )
        data = cf.to_dict()
        self.assertEqual(
            data["conflict_history"],
            [{"a": {"b": [1, {"c": "x"}]}, "ok": True, "n": 1.5, "z": None}],
        )
        self.assertEqual(models.ConflictRecord.from_dict(data).to_dict(), data)

    def test_conflict_gate_unaffected_by_history(self):
        cf = self._conflict(({"from": {"status": "UNRESOLVED"}},))
        self.assertTrue(cf.triggers_e0)
        self.assertEqual(cf.conflict_status, "UNRESOLVED")


class TestProofIdentityRules(unittest.TestCase):
    """G-4：add_proof 不得静默覆盖；validate 检查 key 与 ID 一致。"""

    @staticmethod
    def _proof(proof_id="pf1", subject_id="u1", material_url=None):
        return IndependenceProof(
            proof_id=proof_id,
            object_type="UNDERLYING_EVIDENCE",
            subject_id=subject_id,
            material_url=material_url,
        )

    def test_same_id_same_content_is_idempotent(self):
        graph = models.TopicGraph()
        proof = self._proof()
        graph.add_proof(proof)
        graph.add_proof(proof)
        self.assertEqual(len(graph.proofs), 1)

    def test_same_id_different_material_rejected(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof(material_url="https://a"))
        with self.assertRaises(ModelValidationError):
            graph.add_proof(self._proof(material_url="https://b"))
        self.assertEqual(graph.proofs["pf1"].material_url, "https://a")

    def test_same_id_different_subject_rejected(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof(subject_id="u1"))
        with self.assertRaises(ModelValidationError):
            graph.add_proof(self._proof(subject_id="u2"))

    def test_validate_rejects_key_id_mismatch(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof())
        graph.proofs["pf_other"] = graph.proofs.pop("pf1")
        with self.assertRaises(ModelValidationError):
            graph.validate()


class TestProofIdempotency(unittest.TestCase):
    """E-1：内容比较忽略 created_at，其余字段仍参与。"""

    @staticmethod
    def _proof(**overrides):
        base = {
            "proof_id": "pf1",
            "object_type": "UNDERLYING_EVIDENCE",
            "subject_id": "u1",
            "material_url": "https://example.com/a",
            "created_at": "2026-11-09T10:00:00+08:00",
        }
        base.update(overrides)
        return IndependenceProof(**base)

    def test_created_at_difference_is_idempotent(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof())
        graph.add_proof(self._proof(created_at="2026-11-09T11:00:00+08:00"))
        self.assertEqual(len(graph.proofs), 1)

    def test_first_created_at_is_kept(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof())
        graph.add_proof(self._proof(created_at="2026-11-09T11:00:00+08:00"))
        self.assertEqual(graph.proofs["pf1"].created_at, "2026-11-09T10:00:00+08:00")

    def test_status_difference_rejected(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof())
        with self.assertRaises(ModelValidationError):
            graph.add_proof(self._proof(status="DOCUMENTED"))

    def test_review_difference_rejected(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof())
        with self.assertRaises(ModelValidationError):
            graph.add_proof(
                self._proof(
                    review=ReviewRecord(
                        reviewer="运营负责人",
                        reviewed_at="2026-11-09T10:00:00+08:00",
                        reason="核对",
                        materials=("https://example.com/a",),
                        claim_ids=("c1",),
                        conclusion="same_root_confirmed",
                    )
                )
            )

    def test_material_url_difference_rejected(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof())
        with self.assertRaises(ModelValidationError):
            graph.add_proof(self._proof(material_url="https://example.com/b"))

    def test_detail_difference_rejected(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof())
        with self.assertRaises(ModelValidationError):
            graph.add_proof(self._proof(detail="另一份说明"))

    def test_superseded_by_difference_rejected(self):
        graph = models.TopicGraph()
        graph.add_proof(self._proof())
        with self.assertRaises(ModelValidationError):
            graph.add_proof(self._proof(superseded_by="pf_next"))

    def test_content_key_ignores_only_created_at(self):
        a = self._proof()
        b = self._proof(created_at="2026-11-09T23:59:59+08:00")
        self.assertEqual(
            models._proof_content_key(a), models._proof_content_key(b)
        )
        c = self._proof(status="DOCUMENTED")
        self.assertNotEqual(models._proof_content_key(a), models._proof_content_key(c))


class TestEntityIdConflict(unittest.TestCase):
    """P-1：六类实体同 ID 同内容幂等、同 ID 不同内容拒绝覆盖。"""

    def setUp(self):
        self.graph = fixtures.build_graph()
        self.graph.add_conflict(
            models.ConflictRecord(
                conflict_id="cf1",
                claim_id="c1",
                element_ids=("e1",),
            )
        )

    #: (表名, add 方法, ID 字段, 「内容不同」的替换参数)
    CASES = (
        ("origins", "add_origin", "origin_id", {"publisher_id": "other.example"}),
        (
            "underlying_evidences",
            "add_underlying_evidence",
            "ue_id",
            {"evidence_text": "完全不同的底层证据文本", "evidence_sha256": ""},
        ),
        ("claims", "add_claim", "claim_id", {"claim_text": "另一条完全不同的主张"}),
        ("links", "add_link", "link_id", {"supporting_evidence_span": "115 breaches"}),
        ("relations", "add_relation", "relation_id", {"element_ids": ("e2",)}),
        ("conflicts", "add_conflict", "conflict_id", {"conflict_status": "RESOLVED"}),
    )

    def test_same_id_same_content_is_idempotent(self):
        for table, adder, id_attr, _ in self.CASES:
            with self.subTest(table=table):
                before = len(getattr(self.graph, table))
                entity = getattr(self.graph, table)[next(iter(getattr(self.graph, table)))]
                getattr(self.graph, adder)(entity)
                self.assertEqual(len(getattr(self.graph, table)), before)

    def test_same_id_different_content_rejected(self):
        for table, adder, id_attr, overrides in self.CASES:
            with self.subTest(table=table):
                key = next(iter(getattr(self.graph, table)))
                original = getattr(self.graph, table)[key]
                mutated = dataclasses.replace(original, **overrides)
                with self.assertRaises(models.EntityConflictError):
                    getattr(self.graph, adder)(mutated)
                # 保留原实体，不得被覆盖
                self.assertEqual(
                    getattr(self.graph, table)[key].to_dict(), original.to_dict()
                )

    def test_conflict_error_is_model_error(self):
        """fail-closed 兼容：EntityConflictError 仍是 ModelValidationError。"""
        self.assertTrue(
            issubclass(models.EntityConflictError, models.ModelValidationError)
        )

    def test_conflict_message_names_differing_fields(self):
        key = next(iter(self.graph.relations))
        mutated = dataclasses.replace(
            self.graph.relations[key], element_ids=("e2",)
        )
        with self.assertRaises(models.EntityConflictError) as ctx:
            self.graph.add_relation(mutated)
        self.assertIn("element_ids", str(ctx.exception))

    def test_conflict_status_cannot_be_flipped(self):
        """P-1：同 ID 把 UNRESOLVED 改成 RESOLVED 不得静默生效。"""
        self.assertTrue(self.graph.conflicts["cf1"].triggers_e0)
        flipped = dataclasses.replace(
            self.graph.conflicts["cf1"], conflict_status="RESOLVED"
        )
        with self.assertRaises(models.EntityConflictError):
            self.graph.add_conflict(flipped)
        self.assertTrue(self.graph.conflicts["cf1"].triggers_e0)

    def test_relation_class_cannot_be_rewritten(self):
        """P-1：MUST_LINK/SAME_ROOT 不得被同 ID 改成 POSSIBLE_LINK/SHARES_SOURCE。"""
        rel = self.graph.relations["rel1"]
        mutated = dataclasses.replace(
            rel,
            relation_class="POSSIBLE_LINK",
            relation_type="SHARES_SOURCE",
            relation_code=None,
        )
        with self.assertRaises(models.EntityConflictError):
            self.graph.add_relation(mutated)
        self.assertEqual(self.graph.relations["rel1"].relation_class, "MUST_LINK")

    def test_illegal_link_not_accepted_as_duplicate(self):
        """P-1：非法 span 必须先被 V-1 拒绝，不能被当作「幂等重复」。"""
        link = next(iter(self.graph.links.values()))
        bad = dataclasses.replace(link, supporting_evidence_span="原文里没有这句话")
        with self.assertRaises(models.ModelValidationError) as ctx:
            self.graph.add_link(bad)
        self.assertIn("严格子串", str(ctx.exception))
        self.assertNotIsInstance(ctx.exception, models.EntityConflictError)

    def test_link_same_span_is_idempotent(self):
        link = next(iter(self.graph.links.values()))
        before = len(self.graph.links)
        self.graph.add_link(link)
        self.assertEqual(len(self.graph.links), before)


class TestRecordIdempotency(unittest.TestCase):
    """P-2：Record 的幂等口径与 E-1 一致——只忽略 created_at。"""

    @staticmethod
    def _record(**overrides):
        base = dict(
            record_id="r1",
            url="https://example.com/a",
            canonical_url="https://example.com/a",
            publisher_id="example.com",
            fetch_status="manual_paste",
            raw_text="hello world",
            created_at="2026-11-09T10:00:00+08:00",
        )
        base.update(overrides)
        return Record(**base)

    def test_created_at_difference_is_idempotent(self):
        graph = models.TopicGraph()
        graph.add_record(self._record())
        graph.add_record(self._record(created_at="2026-11-09T11:30:00+08:00"))
        self.assertEqual(len(graph.records), 1)

    def test_first_created_at_kept(self):
        graph = models.TopicGraph()
        graph.add_record(self._record())
        graph.add_record(self._record(created_at="2026-11-09T11:30:00+08:00"))
        self.assertEqual(
            graph.records["r1"].created_at, "2026-11-09T10:00:00+08:00"
        )

    def test_raw_text_change_rejected(self):
        graph = models.TopicGraph()
        graph.add_record(self._record())
        with self.assertRaises(models.EntityConflictError):
            graph.add_record(self._record(raw_text="tampered"))

    def test_published_change_rejected(self):
        """published 是业务数据，不属易变字段。"""
        graph = models.TopicGraph()
        graph.add_record(self._record(published="2026-11-08"))
        with self.assertRaises(models.EntityConflictError):
            graph.add_record(
                self._record(published="2026-11-07")
            )

    def test_fetch_status_change_rejected(self):
        graph = models.TopicGraph()
        graph.add_record(self._record())
        with self.assertRaises(models.EntityConflictError):
            graph.add_record(self._record(fetch_status="ok"))

    def test_volatile_field_definition_matches_storage(self):
        """P-2：内存层与 SQLite 层必须使用同一份易变字段定义。"""
        from tools.topic_verifier import storage

        self.assertEqual(models._VOLATILE_ENTITY_FIELDS, frozenset({"created_at"}))
        self.assertEqual(storage._VOLATILE_FIELDS, models._VOLATILE_ENTITY_FIELDS)

    def test_content_key_ignores_only_created_at(self):
        a = self._record()
        b = self._record(created_at="2026-11-09T23:59:59+08:00")
        self.assertEqual(
            models._entity_content_key(a), models._entity_content_key(b)
        )
        c = self._record(raw_text="different")
        self.assertNotEqual(
            models._entity_content_key(a), models._entity_content_key(c)
        )


class TestFromDictIdentityPath(unittest.TestCase):
    """P-1：from_dict 与 add_* 共用同一插入入口，不再是旁路。"""

    def test_roundtrip_unchanged(self):
        graph = fixtures.build_graph()
        restored = models.TopicGraph.from_dict(graph.to_dict())
        self.assertEqual(restored.to_dict(), graph.to_dict())

    def test_key_id_mismatch_rejected(self):
        data = fixtures.build_graph().to_dict()
        data["claims"]["c_wrong"] = data["claims"].pop("c1")
        with self.assertRaises(models.ModelValidationError) as ctx:
            models.TopicGraph.from_dict(data)
        self.assertIn("字典键", str(ctx.exception))

    def test_missing_tables_tolerated(self):
        graph = models.TopicGraph.from_dict({})
        self.assertEqual(graph.stats()["record_count"], 0)

    def test_non_mapping_table_rejected(self):
        with self.assertRaises(models.ModelValidationError) as ctx:
            models.TopicGraph.from_dict({"records": ["not-a-mapping"]})
        self.assertIn("records", str(ctx.exception))

    def test_from_dict_uses_same_link_span_gate(self):
        graph = fixtures.build_graph()
        data = graph.to_dict()
        lid = next(iter(data["links"]))
        data["links"][lid]["supporting_evidence_span"] = "原文里没有这句话"
        with self.assertRaises(models.ModelValidationError) as ctx:
            models.TopicGraph.from_dict(data)
        self.assertIn("严格子串", str(ctx.exception))


class TestScalarTypeValidation(unittest.TestCase):
    """G-8 / G-9：bool 计数与非法等级值的异常类型。"""

    def _claim(self, **kwargs) -> Claim:
        return Claim(
            claim_id="c1",
            claim_text="某球员转会",
            claim_evidence_model="FACT_ABOUT_WORLD",
            required_elements=(Element.create("e1", "c1", "ACTION", "转会"),),
            **kwargs,
        )

    def test_true_count_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._claim(independent_support_count_by_element={"e1": True})

    def test_false_count_rejected(self):
        with self.assertRaises(ModelValidationError):
            self._claim(independent_support_count_by_element={"e1": False})

    def test_dict_level_rejected_as_model_error(self):
        with self.assertRaises(ModelValidationError):
            self._claim(element_level_summary={"e1": {"nested": "E0"}})

    def test_list_level_rejected_as_model_error(self):
        with self.assertRaises(ModelValidationError):
            self._claim(element_level_summary={"e1": ["E0"]})

    def test_int_level_rejected_as_model_error(self):
        with self.assertRaises(ModelValidationError):
            self._claim(element_level_summary={"e1": 2})

    def test_valid_scalars_still_accepted(self):
        claim = self._claim(
            element_level_summary={"e1": "E2"},
            independent_support_count_by_element={"e1": 2},
        )
        self.assertEqual(claim.computed_claim_level(), "E2")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
