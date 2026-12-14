"""B 线测试：时效边界。

全部断言基于**运行期读取的真实配置**，不写死 8 小时。
"""

import datetime
import sys
import unittest

sys.dont_write_bytecode = True

import bot
from tools.fio_run02 import line_b
from tools.fio_run02.support import FIXED_TIME_ISO, frozen_clock

UTC = datetime.timezone.utc


class FreshnessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = line_b.run()
        cls.by = {r["case"]: r for r in cls.result["rows"]}
        cls.cfg = cls.result["config_read_at_runtime"]
        cls.hours = cls.cfg["FRESHNESS_HOURS"]
        cls.now = datetime.datetime.fromisoformat(FIXED_TIME_ISO)

    def _item(self, delta_hours):
        return {"title": "t", "link": "https://fixture.local/x",
                "published": self.now + datetime.timedelta(hours=delta_hours)}

    # ---- 配置与时钟 ----
    def test_01_config_read_at_runtime(self):
        self.assertIsInstance(self.cfg["FRESHNESS_HOURS"], (int, float))
        self.assertGreaterEqual(self.cfg["FRESHNESS_HARD_CAP_HOURS"],
                                self.cfg["FRESHNESS_HOURS"])
        self.assertIn("FUTURE_SKEW_TOLERANCE_MIN", self.cfg)

    def test_02_frozen_clock_really_takes_effect(self):
        probe = self.result["clock_frozen_probe"]
        self.assertTrue(probe["ok"], f"冻结时钟探针失败：{probe}")
        self.assertAlmostEqual(probe["age_of_7.9h_item_under_frozen_clock"], 7.9, places=6)

    def test_03_age_hours_works_on_real_clock(self):
        chk = self.result["age_hours_real_clock"]
        self.assertTrue(chk["ok"], f"_age_hours 误差过大：{chk}")

    # ---- 三个主边界 ----
    def test_04_just_inside_window_kept(self):
        self.assertEqual(self.by["7.9h_窗口内"]["outcome"], "KEPT")

    def test_05_exact_boundary_is_kept_inclusive(self):
        """窗口边界含等号：age <= hours 保留。这是源码行为，不是巧合。"""
        self.assertEqual(self.by["8.0h_恰在边界"]["outcome"], "KEPT")
        self.assertAlmostEqual(self.by["8.0h_恰在边界"]["age_hours"], self.hours, places=4)

    def test_06_just_outside_window_dropped_silently(self):
        """已知结构事实：超龄条目既不进 kept 也不进 unknown，是静默丢弃。"""
        row = self.by["8.1h_窗外"]
        self.assertEqual(row["outcome"], "DROPPED_SILENT")
        self.assertEqual(row["kept"], 0)
        self.assertEqual(row["unknown"], 0, "超龄不应被计入 unknown")

    def test_07_hard_cap_boundary_beyond_window(self):
        row = self.by["12.0h_硬上限边界"]
        self.assertEqual(row["kept"], 0, f"{self.hours}h 窗口下 12h 应被刷掉")

    # ---- 未来时间 ----
    def test_08_future_within_tolerance_is_treated_as_normal(self):
        row = self.by[f"未来{self.cfg['FUTURE_SKEW_TOLERANCE_MIN']}分钟_恰好容差"]
        self.assertEqual(row["kept"], 1)

    def test_09_future_beyond_tolerance_is_unknown(self):
        row = self.by["未来6分钟_超容差"]
        self.assertEqual(row["outcome"], "UNKNOWN_TIME")
        self.assertEqual(row["unknown"], 1)

    def test_10_far_future_is_unknown(self):
        self.assertEqual(self.by["未来2小时_明显异常"]["outcome"], "UNKNOWN_TIME")

    # ---- 缺失 / 不可解析 ----
    def test_11_missing_published_is_unknown(self):
        self.assertEqual(self.by["published为None"]["outcome"], "UNKNOWN_TIME")

    def test_12_string_published_raises_typeerror(self):
        """已知边界：published 必须是 datetime 或 None，函数不做字符串解析。"""
        row = self.by["published为字符串"]
        self.assertEqual(row["outcome"], "RAISED")
        self.assertIn("TypeError", row["raised"])

    # ---- 时区等价 ----
    def test_13_timezone_equivalence_no_offset_bug(self):
        a = self.by["同一时刻_UTC表示"]
        b = self.by["同一时刻_+08:00表示"]
        self.assertAlmostEqual(a["age_hours"], b["age_hours"], places=6)
        self.assertEqual(a["outcome"], b["outcome"])
        self.assertEqual(a["kept"], 1)
        self.assertEqual(b["kept"], 1)

    # ---- 批次计数自洽 ----
    def test_14_batch_accounting_shows_silent_drop(self):
        bc = self.result["batch_checks"]["under_FRESHNESS_HOURS"]
        self.assertEqual(bc["kept"] + bc["unknown"] + bc["silent_drop"], bc["items"])
        self.assertEqual(bc["silent_drop"], 1, "4 条里应有 1 条因超龄静默丢弃")

    def test_15_widening_to_hard_cap_recovers_item(self):
        bc8 = self.result["batch_checks"]["under_FRESHNESS_HOURS"]
        bc12 = self.result["batch_checks"]["under_HARD_CAP"]
        self.assertGreater(bc12["kept"], bc8["kept"],
                           "放宽到硬上限后保留数应增加，否则放宽逻辑失效")


if __name__ == "__main__":
    unittest.main()
