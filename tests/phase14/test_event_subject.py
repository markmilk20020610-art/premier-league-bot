"""FIO-PHASE-14 LINE C：正文级事件主体识别。

金标是冻结文件（golden/event_subject_golden.json），本测试**只读**它，
不在测试里改标签、不剔除难例。判据：
  · 严格准确率 ≥ 90%（分母 = 有主体且人工置信度非 LOW 的样本）
  · PHASE-13 的 5 条错判必须全部纠正
  · 3 条正确 UNKNOWN 必须保持 UNKNOWN（不能靠多判 UNKNOWN 抬准确率）
"""

import json
import os
import unittest

import event_subject as es

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GOLDEN = os.path.join(os.path.dirname(ROOT), "英超", "deliverables",
                      "FIO-PHASE-14-EXECUTION-01", "golden",
                      "event_subject_golden.json")

# PHASE-13 的 5 条错误判定（POSTCHECK 逐条复核过的）
KNOWN_ERRORS = {
    "evt_a1be226aab0": "JJ Gabriel",
    "evt_a4baaed87b6": "JJ Gabriel",
    "evt_aa65d8b9404": "JJ Gabriel",
    "evt_a36ff203ff3": "South Africa Rugby",
    "evt_ae9689892eb": "Clearlake Capital",
}

# PHASE-13 判 UNKNOWN、实为可回收的两条
RECOVERABLE = ["evt_a7ec9974a78", "evt_adc5e11893c"]


def load_golden():
    with open(GOLDEN, encoding="utf-8") as f:
        return {e["event_id"]: e for e in json.load(f)["events"]}


@unittest.skipUnless(os.path.exists(GOLDEN), "没有冻结黄金集")
class EventSubjectGoldenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.golden = load_golden()
        cls.rows = {}
        for eid, g in cls.golden.items():
            cls.rows[eid] = (es.determine(g["title"]), g)

    def test_strict_accuracy_at_least_90_percent(self):
        judged = [(d, g) for d, g in self.rows.values()
                  if g["surface"] != "UNKNOWN" and g["confidence"] != "LOW"]
        self.assertGreaterEqual(len(judged), 40)
        ok = sum(1 for d, g in judged if g["surface"] == d["subject_surface"])
        rate = ok / len(judged)
        self.assertGreaterEqual(
            rate, 0.90,
            f"严格准确率 {ok}/{len(judged)} = {rate:.2%}，未达 90%")

    def test_known_errors_are_fixed(self):
        for eid, want in KNOWN_ERRORS.items():
            got = self.rows[eid][0]["subject_surface"]
            self.assertEqual(got, want, f"{eid} 仍判错：{got} != {want}")

    def test_recoverable_unknowns_are_recovered(self):
        for eid in RECOVERABLE:
            got = self.rows[eid][0]["subject_surface"]
            self.assertTrue(got, f"{eid} 仍判 UNKNOWN，应可回收")
            self.assertNotIn(got, ("half", "netflix-fox"))

    def test_true_unknowns_stay_unknown(self):
        for eid, g in self.golden.items():
            if g["surface"] != "UNKNOWN":
                continue
            self.assertFalse(self.rows[eid][0]["subject_surface"],
                             f"{eid} 本应 UNKNOWN，却给出了主体")

    def test_unknown_ratio_not_inflated(self):
        unknown = sum(1 for d, g in self.rows.values() if not d["subject_surface"])
        self.assertLessEqual(unknown / len(self.rows), 0.10,
                             "UNKNOWN 比例超过 10%，有虚增准确率的嫌疑")

    def test_roles_use_single_vocabulary(self):
        for d, _g in self.rows.values():
            for item in d["roles"]:
                self.assertIn(item["role"], es.ALL_ROLES)
        # 主角只有一个
        for d, _g in self.rows.values():
            self.assertLessEqual(
                sum(1 for x in d["roles"] if x["role"] == es.ROLE_SUBJECT), 1)


class SubjectRuleTest(unittest.TestCase):
    def test_two_letter_initial_name(self):
        d = es.determine("JJ Gabriel catches Man United by surprise after "
                         "confirming exit")
        self.assertEqual(d["subject_surface"], "JJ Gabriel")

    def test_person_after_subordinator_is_not_subject(self):
        d = es.determine("Nations Championship: South Africa Rugby condemns "
                         "online abuse at officials following Rassie Erasmus "
                         "six-match ban")
        self.assertEqual(d["subject_surface"], "South Africa Rugby")
        self.assertEqual(d["subject_type"], es.TYPE_ORG)

    def test_organization_beats_person_object(self):
        d = es.determine("Clearlake Capital close on buying out Chelsea co-owners "
                         "Todd Boehly and Mark Walter")
        self.assertEqual(d["subject_surface"], "Clearlake Capital")

    def test_owner_phrase(self):
        d = es.determine("Liverpool owner FSG holds talks over buying majority "
                         "stake in Cadillac F1 team")
        self.assertEqual(d["subject_surface"], "FSG")

    def test_named_role_only_is_unknown(self):
        d = es.determine("Goalkeeper involved in fatal collision with Spanish "
                         "footballer Jesus de Miguel given 12-MATCH ban")
        self.assertEqual(d["subject_surface"], "")

    def test_column_name_is_unknown(self):
        d = es.determine("Sport News")
        self.assertEqual(d["subject_surface"], "")

    def test_possessive_is_stripped(self):
        d = es.determine("Mauricio Pochettino's first six Manchester United games "
                         "confirmed as brutal opener awaits")
        self.assertEqual(d["subject_surface"], "Mauricio Pochettino")


if __name__ == "__main__":
    unittest.main(verbosity=2)
