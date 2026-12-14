"""FIO-PHASE-08 C 线｜Relationship 与谓词方向审计。

**PHASE-09 更新**：本文件最初（PHASE-08）是在「谓词方向未授权修改」的前提下写的，
所以有一组「现状守卫」用例断言的是**当时的缺陷**（解雇被判成 APPOINTMENT 等）。
PHASE-09 的 P9-01 已经把方向修好，这组守卫随之翻面：
现在断言的是**修复后的正确行为**，每条都保留了「原来错在哪」的说明。

翻了哪些、为什么翻，逐条写在 TEST_RESULTS（PHASE-09）的「历史测试期望变更」表里。
没有删除任何用例，也没有放宽断言 —— 断言从「缺陷在位」改成「缺陷不在位」，
强度是一样的。

  ① 方向契约（Direction）
     解雇/辞职/离任一律 DEPARTURE，且**不得**映射成 HEAD_COACH_OF。
     注意它们不是「映射到另一个关系谓词」，而是走「关闭在任关系」这条路径。
  ② 正确性约束（Contract）
     断言那些本来就对的行为不许被顺手改坏：续约不是转会、
     加谓词必须三处同时登记、未映射谓词不许硬造关系。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _support as P
import claims as C
import entities as ENT
import evidence as EV


def judge(title, desc=""):
    """(claim predicate, event type, 映射到的关系谓词)"""
    b = C.build(title, desc=desc)
    pred = b.get("predicate", "")
    return pred, EV.primary_event_type(title), ENT.CLAIM_TO_RELATION.get(pred, "")


#: 人工判定的正确谓词（不来自系统输出，是逐条读标题得出的）
MANUAL = {
    "Maresca steps down as Chelsea head coach": "DEPARTURE",
    "Chelsea appoint Enzo Maresca as head coach": "APPOINTMENT",
    "Maresca joins Chelsea on three-year deal": "TRANSFER",
    "Maresca leaves Chelsea after 18 months": "DEPARTURE",
    "Chelsea extend Maresca contract until 2029": "CONTRACT",
    "Chelsea acquired by American consortium": "OWNERSHIP",
    "Chelsea appeal against transfer ban": "APPEAL",
    "Maresca suspended for two matches": "DISCIPLINE",
    "Maresca injured in training": "INJURY",
    "Maresca returns to training after injury": "RECOVERY",
}


class CoverageTest(unittest.TestCase):
    """C1：十个短语的逐条判定表。"""

    def test_01_十个短语的判定与人工判定对照(self):
        bad = []
        for title, want in MANUAL.items():
            got, etype, rel = judge(title)
            if got != want:
                bad.append((title, want, got, etype, rel))
        # PHASE-08 时是 4 条错（DEPARTURE×2 / APPEAL / RECOVERY）；
        # P9-01 修好离任方向后剩 2 条：申诉仍被当处罚、复出仍被当伤停。
        # 这两条属 P9-02/P9-03 范围（本批只修离任方向），留着继续当守卫。
        self.assertEqual(len(bad), 2, "谓词错误条数变了，需重新核对下表：%r" % (bad,))
        self.assertEqual(sorted(w for _t, w, _g, _e, _r in bad),
                         ["APPEAL", "RECOVERY"])

    def test_02_命中率与正确率必须分开看(self):
        total = len(MANUAL)
        recognized = [t for t in MANUAL if judge(t)[0] not in ("", "OTHER")]
        correct = [t for t, want in MANUAL.items() if judge(t)[0] == want]
        self.assertEqual(len(recognized), 10, "识别率 100%")
        self.assertEqual(len(correct), 8, "正确率 80%（P9-01 前是 60%）")
        # 这条断言的意义：识别率高不等于正确率高，报告里不能只报前者
        self.assertLess(len(correct), len(recognized))


class DirectionTest(unittest.TestCase):
    """① 方向契约：P9-01 修复后，离任不得再变成任职。"""

    def test_03_解雇不再被写成现任任职(self):
        # P8 时的缺陷：evidence._APPOINTMENT_PHRASES 把 "step down as" /
        # "part company with" 也算成 APPOINTMENT，而 CLAIM_TO_RELATION 只有
        # APPOINTMENT→HEAD_COACH_OF，于是解雇被写成「现任主帅」。
        # P9-01：claims.predicate_of 用标题里的方向词先判 DEPARTURE，
        # 且 DEPARTURE **不映射**任何建边谓词（它走关闭旧关系的路径）。
        for title in ("Chelsea sack Enzo Maresca as head coach",
                      "Maresca steps down as Chelsea head coach",
                      "Chelsea part company with Enzo Maresca"):
            pred, _t, rel = judge(title)
            self.assertEqual(pred, "DEPARTURE", title)
            self.assertEqual(rel, "",
                             "离任不许映射成建边谓词：%s -> %s" % (title, rel))

    def test_04_离任动词有独立谓词且措辞不影响结论(self):
        # P8 时这三句落在 {"APPOINTMENT", "OTHER"} 两个结论上；
        # 现在必须是同一个谓词 —— 事实决定结论，措辞不影响。
        got = {judge(t)[0] for t in (
            "Chelsea sack Enzo Maresca as head coach",
            "Maresca steps down as Chelsea head coach",
            "Maresca leaves Chelsea after 18 months")}
        self.assertEqual(got, {"DEPARTURE"},
                         "同一事实落在 %r：措辞决定结论，事实不影响结论" % (got,))

    def test_05_申诉被当成处罚(self):
        pred, _t, rel = judge("Chelsea appeal against transfer ban")
        self.assertEqual(pred, "DISCIPLINE")
        self.assertEqual(rel, "DISCIPLINED_BY",
                         "「申诉」是挑战处罚，方向与处罚相反，却写成被处罚")

    def test_06_复出被当成伤停(self):
        pred, _t, rel = judge("Maresca returns to training after injury")
        self.assertEqual(pred, "INJURY")
        self.assertEqual(rel, "OUT_FOR",
                         "「恢复训练」是伤停结束，写成 OUT_FOR 会让伤停永不结束")

    def test_07_收购没有对应关系谓词(self):
        pred, _t, rel = judge("Chelsea acquired by American consortium")
        self.assertEqual(pred, "OWNERSHIP")
        self.assertEqual(rel, "", "OWNERSHIP 不在 CLAIM_TO_RELATION 里 → 无法建关系")

    def test_08_离任不建边而是关闭在任关系(self):
        # P8 时的断言是「关系谓词集合里没有离任类谓词，说明 P7-02 未应用」。
        # P9-01 应用后仍然**不新增关系谓词** —— 这是有意的：离任不是一条新边，
        # 而是把既有那条边的 valid_to 关上。新增 NO_LONGER_XXX 谓词会让
        # 「他当过我队主帅」和「他现在不是我队主帅」变成两条平行边，
        # 查询时还得自己挑，历史一长就没人说得清谁在位。
        for name in ("DEPARTED_FROM", "NO_LONGER_COACH_OF", "LEFT", "SACKED_BY"):
            self.assertNotIn(name, ENT.RELATIONSHIP_PREDICATES)
        self.assertNotIn("DEPARTURE", ENT.CLAIM_TO_RELATION,
                         "DEPARTURE 不许进建边映射表")
        src = P.read_src("intel_store.py")
        self.assertIn("def close_relationships", src,
                      "离任必须走关闭路径，否则旧任职永不失效")

    def test_09_映射得出谓词的条数与方向错条数(self):
        # P8 时：映射 8 条、其中 3 条方向错。P9-01 之后离任不再被映射，
        # 所以映射条数掉到 6 —— **数量变少不是退步**，是把「错误的映射」
        # 换成了「不映射 + 关闭」。剩下 2 条方向错（申诉、复出）属后续任务。
        mapped = [t for t in MANUAL if judge(t)[2]]
        self.assertEqual(len(mapped), 7, "映射得出谓词的条数：%d" % len(mapped))
        wrong = [t for t in mapped if judge(t)[0] != MANUAL[t]]
        self.assertEqual(len(wrong), 2, "映射出来但方向错的条数：%r" % (wrong,))


class ContractTest(unittest.TestCase):
    """② 正确行为不许被改坏。"""

    def test_10_续约不是转会(self):
        pred, _t, rel = judge("Chelsea extend Maresca contract until 2029")
        self.assertEqual(pred, "CONTRACT", "强关键词必须压过事件分类器")
        self.assertEqual(rel, "CONTRACTED_TO")

    def test_11_加盟走转会(self):
        pred, _t, rel = judge("Maresca joins Chelsea on three-year deal")
        self.assertEqual(pred, "TRANSFER")
        self.assertEqual(rel, "TRANSFERRED_TO")

    def test_12_受伤走伤停(self):
        pred, _t, rel = judge("Maresca injured in training")
        self.assertEqual(pred, "INJURY")
        self.assertEqual(rel, "OUT_FOR")

    def test_13_加谓词必须三处同时登记(self):
        # 1) RELATIONSHIP_PREDICATES 2) CLAIM_TO_RELATION 3) PREDICATE_TYPES
        for pred in ENT.CLAIM_TO_RELATION.values():
            self.assertIn(pred, ENT.RELATIONSHIP_PREDICATES)
            self.assertIn(pred, ENT.PREDICATE_TYPES,
                          "%s 缺类型约束，会写出「主教练—主教练」这种边" % pred)

    def test_14_未映射的谓词不许硬造关系(self):
        for pred in ("OTHER", "MATCH", "GOVERNANCE", "COMMERCIAL", "FINANCE"):
            self.assertNotIn(pred, ENT.CLAIM_TO_RELATION,
                             "%s 无法确定主体/客体，映射出去只会造噪声" % pred)

    def test_15_端点类型约束存在且可执行(self):
        types = ENT.PREDICATE_TYPES["HEAD_COACH_OF"]
        self.assertEqual(len(types), 2)
        self.assertIn("PERSON", types[0])
        self.assertIn("CLUB", types[1])

    def test_16_谓词判定优先看强关键词(self):
        # 顺序错了就会出现「续约→转会」这类形式合法、语义全错的关系
        src = P.read_src("claims.py")
        i_strong = src.index("STRONG_PREDICATE_KEYWORDS")
        i_type = src.index("etype = ev.primary_event_type")
        self.assertLess(i_strong, i_type, "强关键词必须在事件分类器之前生效")

    def test_17_关系必须有证据引用才能落库(self):
        # 这条是库层校验，谓词修好之后仍然必须成立
        src = P.read_src("intel_store.py")
        self.assertIn("没有证据引用，拒绝写入", src)


if __name__ == "__main__":
    unittest.main()
