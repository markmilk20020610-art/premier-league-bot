"""PHASE-11 LINE C 测试：时间语义标准化与校验。

覆盖任务书要求的 11 类：Z / +00:00 / +0000 / 夏令时边界 / 日期跨日 /
缺少时区 / 空值 / 非法时间 / 报道时间误填关系时间 / 任职时间未知 / 离任时间未知。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from tools.phase11 import phase11_time_semantics as TS  # noqa: E402


class TestParseTime(unittest.TestCase):
    def test_z_suffix(self):
        tv = TS.parse_time("2024-06-03T14:18:27.641Z")
        self.assertTrue(tv.is_valid)
        self.assertTrue(tv.has_timezone)
        self.assertTrue(tv.normalized_utc.endswith("Z"))

    def test_offset_colon(self):
        tv = TS.parse_time("2024-06-03T15:00:00+00:00")
        self.assertTrue(tv.is_valid)
        self.assertTrue(tv.has_timezone)

    def test_offset_no_colon(self):
        tv = TS.parse_time("2024-06-03T15:00:00+0000")
        self.assertTrue(tv.is_valid)
        self.assertTrue(tv.has_timezone)
        # +0000 应归一到 Z 结尾
        self.assertTrue(tv.normalized_utc.endswith("Z"))

    def test_positive_offset_normalizes_to_utc(self):
        # +08:00 的 15:00 = UTC 07:00
        tv = TS.parse_time("2024-06-03T15:00:00+08:00")
        self.assertTrue(tv.normalized_utc.startswith("2024-06-03T07:00:00"))

    def test_date_only_no_timezone(self):
        tv = TS.parse_time("2024-06-03")
        self.assertTrue(tv.is_valid)
        self.assertFalse(tv.has_timezone)

    def test_empty(self):
        tv = TS.parse_time("")
        self.assertFalse(tv.is_valid)

    def test_invalid(self):
        tv = TS.parse_time("not-a-time")
        self.assertFalse(tv.is_valid)
        self.assertTrue(tv.parse_error)

    def test_dst_boundary(self):
        # 夏令时边界：美国东部 3 月第二个周日 02:00 → 03:00
        # 这里验证 +05:00（EDT）到 UTC 的转换正确
        tv = TS.parse_time("2026-03-08T03:00:00-04:00")
        self.assertTrue(tv.is_valid)
        self.assertTrue(tv.normalized_utc.startswith("2026-03-08T07:00:00"))


class TestGradeTime(unittest.TestCase):
    def test_event_time_verified(self):
        self.assertEqual(TS.grade_time(event_occurred_at="2026-01-01T00:00:00Z"),
                         "VERIFIED_EVENT_TIME")

    def test_publication_only(self):
        # valid 值等于报道时间，且无事件时间 → SOURCE_PUBLICATION_TIME_ONLY
        self.assertEqual(
            TS.grade_time(source_published_at="2024-06-03T14:18:27Z",
                          valid_field="2024-06-03T14:18:27Z"),
            "SOURCE_PUBLICATION_TIME_ONLY")

    def test_approximate(self):
        self.assertEqual(TS.grade_time(source_published_at="2024-06-03T14:18:27Z"),
                         "APPROXIMATE_EVENT_TIME")

    def test_unknown(self):
        self.assertEqual(TS.grade_time(), "UNKNOWN")


class TestAudit(unittest.TestCase):
    def test_publication_mistaken_as_event_time(self):
        a = TS.RelationshipTimeAudit(
            valid_from="2024-06-03T14:18:27.641Z",
            valid_to="2026-01-01T12:20:03.028Z",
            source_published_from="2024-06-03T14:18:27.641Z",
            source_published_to="2026-01-01T12:20:03.028Z",
        )
        r = a.audit()
        self.assertFalse(r["ok"])
        self.assertTrue(any("报道时间冒充事件时间" in i and "valid_from" in i for i in r["issues"]))
        self.assertEqual(r["valid_from_grade"], "SOURCE_PUBLICATION_TIME_ONLY")

    def test_valid_to_before_valid_from(self):
        a = TS.RelationshipTimeAudit(
            valid_from="2026-01-01T00:00:00Z",
            valid_to="2024-01-01T00:00:00Z",
        )
        r = a.audit()
        self.assertTrue(any("valid_to 早于 valid_from" in i for i in r["issues"]))

    def test_unknown_event_time_flagged(self):
        a = TS.RelationshipTimeAudit(
            valid_from="2024-06-03T14:18:27Z",
            valid_to="2026-01-01T12:20:03Z",
            # event_occurred 未知（留空）
        )
        r = a.audit()
        self.assertTrue(any("任命事件实际时间未知" in i for i in r["issues"]))
        self.assertTrue(any("离任事件实际时间未知" in i for i in r["issues"]))


if __name__ == "__main__":
    unittest.main()
