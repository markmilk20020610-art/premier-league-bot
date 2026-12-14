"""LINE D / 跨模块契约一致性测试（PHASE-15）。

契约层的价值不在"定义了字段"，而在**违反时必须拒绝写入**。所以这里
大部分用例是"给一个错的，断言它被拒"。
"""

import unittest

import contracts as C


class T1_SelfCheck(unittest.TestCase):
    def test_self_check_clean(self):
        self.assertEqual(C.self_check(), [])

    def test_header_is_stable(self):
        a, b = C.contract_header(), C.contract_header()
        self.assertEqual(a, b)
        self.assertEqual(a["contract_version"], C.CONTRACT_VERSION)
        self.assertGreaterEqual(a["id_prefixes"], 16)
        self.assertGreaterEqual(a["contracts"], 9)


class T2_IdSpec(unittest.TestCase):
    def test_new_id_is_canonical_12_hex(self):
        got = C.new_id("fct", "a", "b")
        self.assertEqual(len(got.split("_", 1)[1]), 12)
        self.assertEqual(C.id_format(got), "CANONICAL")

    def test_new_id_is_deterministic(self):
        self.assertEqual(C.new_id("clm", 1, None, "x"),
                         C.new_id("clm", 1, None, "x"))
        self.assertNotEqual(C.new_id("clm", 1), C.new_id("clm", 2))

    def test_unknown_prefix_rejected(self):
        with self.assertRaises(ValueError):
            C.new_id("zzz", "x")

    def test_parse_rejects_malformed(self):
        for bad in ("", "clm", "clm_xyz", "clm_123", "CLM_000000000000"):
            with self.assertRaises(ValueError, msg=bad):
                C.parse_id(bad)

    def test_legacy_11_hex_is_readable_but_not_strict(self):
        """真实库里 49/49 事件 ID 是 11 位；读取必须宽容、写入必须严格。"""
        legacy = "evt_a03c5d4870e"
        self.assertEqual(C.id_format(legacy), "LEGACY")
        self.assertEqual(C.parse_id(legacy), ("evt", "a03c5d4870e"))
        with self.assertRaises(ValueError):
            C.validate_id(legacy, "evt", strict=True)
        self.assertTrue(C.is_id(legacy, "evt"))
        self.assertFalse(C.is_id(legacy, "evt", strict=True))

    def test_prefix_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            C.validate_id("clm_000000000000", "evt")

    def test_invalid_format(self):
        self.assertEqual(C.id_format(""), "INVALID")
        self.assertEqual(C.id_format("nope"), "INVALID")


class T3_TimeSpec(unittest.TestCase):
    def test_variants_normalize_to_z(self):
        cases = {
            "2026-11-19T10:00:00Z": "2026-11-19T10:00:00Z",
            "2026-11-19T10:00:00+00:00": "2026-11-19T10:00:00Z",
            "2026-11-19T18:00:00+08:00": "2026-11-19T10:00:00Z",
            "2026-11-19 10:00:00": "2026-11-19T10:00:00Z",
            "2026-11-19": "2026-11-19T00:00:00Z",
        }
        for raw, want in cases.items():
            self.assertEqual(C.to_utc(raw), want, raw)

    def test_empty_never_becomes_empty_string(self):
        self.assertIsNone(C.to_utc(""))
        self.assertIsNone(C.to_utc(None))
        self.assertIsNone(C.to_utc("not a date"))
        self.assertEqual(C.to_utc("", default="MISSING"), "MISSING")

    def test_naive_is_treated_as_utc(self):
        self.assertEqual(C.to_utc("2026-11-19T10:00:00"), "2026-11-19T10:00:00Z")

    def test_hours_between_and_shift(self):
        self.assertAlmostEqual(
            C.hours_between("2026-11-19T10:00:00Z", "2026-11-19T13:30:00Z"), 3.5)
        self.assertEqual(C.shift("2026-11-19T10:00:00Z", 2),
                         "2026-11-19T12:00:00Z")
        self.assertIsNone(C.hours_between("", "2026-11-19T10:00:00Z"))

    def test_now_iso_is_contract_shaped(self):
        got = C.now_iso()
        self.assertTrue(got.endswith("Z"))
        self.assertEqual(C.to_utc(got), got)


class T4_KeySpec(unittest.TestCase):
    def test_key_of_folds_whitespace_and_case(self):
        self.assertEqual(C.key_of("  Manchester   United "),
                         "manchester united")
        self.assertEqual(C.key_of("Martínez"), "martinez")

    def test_key_kind(self):
        self.assertEqual(C.key_kind("p:michael-carrick"), "PERSON_KEY")
        self.assertEqual(C.key_kind("manutd#OTHER"), "CLAIM_KEY")
        self.assertEqual(C.key_kind("manchester city"), "SURFACE_KEY")

    def test_legacy_keys_are_conservative(self):
        got = C.legacy_keys("p:michael-carrick")
        self.assertIn("michael carrick", got)
        self.assertNotIn("michael", got, "不得做模糊匹配，否则 man city / man utd 会归一起")
        self.assertEqual(C.legacy_keys("manutd"), ["manutd"],
                         "短键没有更多等价写法，不得凭空造")


class T5_PayloadValidation(unittest.TestCase):
    SAMPLES = {
        "fact.create": {"fact_key": "leicester#OTHER@abc", "subject_key": "leicester",
                        "predicate": "OTHER", "fact_text": "t", "basis": "b",
                        "published_at": "2026-11-19T10:00:00+08:00"},
        "fact.link_evidence": {"fact_id": "fct_000000000001",
                               "evidence_id": "evd_000000000001",
                               "stance": "SUPPORTS", "linked_at": "2026-11-19"},
        "fact.link_claim": {"fact_id": "fct_000000000001",
                            "claim_id": "clm_000000000001"},
        "fact.split": {"parent_fact_id": "fct_000000000001",
                       "child_fact_ids": ["fct_000000000002"],
                       "reason": "r", "actor": "a",
                       "action_at": "2026-11-19T10:00:00Z"},
        "fact.merge": {"target_fact_id": "fct_000000000001",
                       "source_fact_ids": ["fct_000000000002"],
                       "reason": "r", "actor": "a"},
        "event.link_evidence": {"event_id": "evt_000000000001",
                                "evidence_id": "evd_000000000001",
                                "basis": "DIRECT"},
        "event.revoke_evidence": {"link_id": "eel_000000000001",
                                  "reason": "r", "actor": "a"},
        "candidate.audit_append": {"candidate_id": "ent_000000000001",
                                   "action": "APPROVED", "actor": "a",
                                   "action_at": "2026-11-19"},
        "support.metrics": {"event_id": "evt_000000000001", "evidence_count": 2,
                            "fact_count": 1, "event_publishers": 2},
    }

    def test_every_declared_contract_has_a_valid_sample(self):
        self.assertEqual(set(self.SAMPLES), set(C.CONTRACTS),
                         "每个声明过的契约都必须有可通过的样例")

    def test_samples_pass(self):
        for kind, payload in self.SAMPLES.items():
            got = C.validate_payload(kind, payload)
            self.assertIsInstance(got, dict, kind)

    def test_time_fields_normalized(self):
        got = C.validate_payload("fact.create", self.SAMPLES["fact.create"])
        self.assertEqual(got["published_at"], "2026-11-19T02:00:00Z")

    def test_missing_required_rejected(self):
        for kind in ("fact.create", "event.link_evidence",
                     "candidate.audit_append"):
            payload = dict(self.SAMPLES[kind])
            payload.pop(sorted(C.CONTRACTS[kind]["required"])[0])
            with self.assertRaises(C.ContractError, msg=kind):
                C.validate_payload(kind, payload)

    def test_empty_required_rejected(self):
        payload = dict(self.SAMPLES["fact.create"])
        payload["fact_text"] = "   "
        with self.assertRaises(C.ContractError):
            C.validate_payload("fact.create", payload)

    def test_bad_id_prefix_rejected(self):
        payload = dict(self.SAMPLES["fact.link_evidence"])
        payload["evidence_id"] = "clm_000000000001"
        with self.assertRaises(C.ContractError):
            C.validate_payload("fact.link_evidence", payload)

    def test_none_becomes_missing_sentinel(self):
        payload = dict(self.SAMPLES["event.link_evidence"])
        payload["fact_id"] = None
        got = C.validate_payload("event.link_evidence", payload)
        self.assertEqual(got["fact_id"], C.MISSING)

    def test_unregistered_contract_rejected(self):
        with self.assertRaises(C.ContractError):
            C.validate_payload("nope.nope", {})

    def test_declare_output_checks_registration(self):
        self.assertEqual(C.declare_output("fact_store", "fact.create")["kind"],
                         "fact.create")
        with self.assertRaises(C.ContractError):
            C.declare_output("x", "unknown.kind")


class T6_MetricDefinitions(unittest.TestCase):
    def test_definitions_match_dataclass(self):
        fields = set(C.IndependenceMetrics.__dataclass_fields__)
        for k in C.METRIC_DEFINITIONS:
            self.assertIn(k, fields, f"{k} 在定义里但不在结构里")
        for k in ("evidence_count", "fact_count", "single_fact_publishers",
                  "event_publishers", "folded_publishers"):
            self.assertIn(k, C.METRIC_DEFINITIONS)

    def test_inflation_helpers(self):
        m = C.IndependenceMetrics(union_publishers=3, event_publishers=1,
                                  raw_domains=4)
        self.assertEqual(m.inflation(), 2)
        self.assertEqual(m.domain_inflation(), 3)
        self.assertFalse(m.is_multi_source)
        self.assertTrue(C.IndependenceMetrics(event_publishers=2).is_multi_source)


class T7_SentinelSemantics(unittest.TestCase):
    def test_three_states(self):
        self.assertEqual(C.empty_of(None), C.MISSING)
        self.assertEqual(C.empty_of(""), C.UNKNOWN)
        self.assertEqual(C.empty_of("x"), "PRESENT")
        self.assertTrue(C.is_sentinel(C.NOT_APPLICABLE))
        self.assertFalse(C.is_sentinel(""))


if __name__ == "__main__":
    unittest.main()
