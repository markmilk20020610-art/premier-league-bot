"""FIO-PHASE-07 A 线｜Evidence 拒绝诊断的测试（FIO-P7-A-EVIDENCE-DIAGNOSTICS-01）。

任务书要求「至少覆盖 20 种拒绝情况」，并且「不得直接降低证据门槛」。
所以这里一条都不改证据规则，只做两件事：

  1. 把 `_evidence_basis` 的三条规则逐条钉死（某条什么时候命中、什么时候不命中）；
  2. 把诊断工具的分桶逻辑钉死（每行只进一个桶、阈值边界不漂）。

第 2 部分尤其重要：分桶阈值如果随手改，报告的数字就会跟着变，
而数字变了结论就会变。测试把阈值和优先级都锁住。

全部离线，不访问网络。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "tools", "phase07"))

import _support as P                      # noqa: E402
import claims as C                        # noqa: E402
import intel_bridge as IB                 # noqa: E402
import evidence_rejection_audit as A      # noqa: E402


def feat(**kw):
    """造一行特征，缺省值对应「零重叠、无主体、不同类型」。"""
    base = {"claim_in_text": False, "claim_norm_len": 40,
            "subject_ok": False, "subject_len": 12, "overlap": 0.0,
            "type_match": False}
    base.update(kw)
    return base


# ======================================================================
# 一、分桶逻辑：每行有且只有一个桶，阈值边界不漂
# ======================================================================
class BucketTest(unittest.TestCase):

    def test_01_规则门槛_D桶(self):
        """主张全文出现在报道里但不足 8 字符 —— 这是纯规则门槛问题。"""
        self.assertEqual(A.classify(feat(claim_in_text=True,
                                         claim_norm_len=7)),
                         "D_RULE_MINLEN")

    def test_02_恰好8字符不算D桶(self):
        self.assertNotEqual(A.classify(feat(claim_in_text=True,
                                            claim_norm_len=8)),
                            "D_RULE_MINLEN")

    def test_03_零重叠_A桶(self):
        self.assertEqual(A.classify(feat(overlap=0.0)), "A_GENUINE_ABSENT")

    def test_04_单个虚词命中仍算无关(self):
        """`Why always him?` 与另一篇共用一个 him，不是同题。"""
        self.assertEqual(A.classify(feat(overlap=0.17)), "A_GENUINE_ABSENT")

    def test_05_重叠0_29仍算无关(self):
        self.assertEqual(A.classify(feat(overlap=0.29)), "A_GENUINE_ABSENT")

    def test_06_重叠0_30且主体对不上_C桶(self):
        self.assertEqual(A.classify(feat(overlap=0.30, subject_len=10)),
                         "C_SURFACE_MISMATCH")

    def test_07_主体过短且有点重叠_B桶(self):
        self.assertEqual(A.classify(feat(overlap=0.20, subject_len=2)),
                         "B_NO_SUBJECT")

    def test_08_主体过短但零重叠仍是A桶(self):
        """主体过短不改变「这篇报道与主张无关」这个更强的事实。"""
        self.assertEqual(A.classify(feat(overlap=0.0, subject_len=2)),
                         "A_GENUINE_ABSENT")

    def test_09_主体命中_重叠够_类型不同_E桶(self):
        self.assertEqual(A.classify(feat(overlap=0.40, subject_ok=True,
                                         type_match=False)),
                         "E_TYPE_MISMATCH")

    def test_10_主体命中_重叠够_类型相同不算拒绝(self):
        # 这种组合在真实 _evidence_basis 里会走 SUBJECT_MATCH，不会到这里；
        # 真到了也只能归入「无关」，不能算成「规则拒绝」。
        self.assertEqual(A.classify(feat(overlap=0.40, subject_ok=True,
                                         type_match=True)),
                         "A_GENUINE_ABSENT")

    def test_11_五个桶穷尽且互斥(self):
        """穷举特征组合，每行必须恰好落到一个已知桶。"""
        import itertools
        seen = set()
        for vals in itertools.product(
                [False, True], [7, 40], [False, True], [2, 10],
                [0.0, 0.2, 0.3, 0.9], [False, True]):
            f = feat(claim_in_text=vals[0], claim_norm_len=vals[1],
                     subject_ok=vals[2], subject_len=vals[3],
                     overlap=vals[4], type_match=vals[5])
            b = A.classify(f)
            self.assertIn(b, A.BUCKETS, "出现了未定义的分桶：%s" % b)
            seen.add(b)
        self.assertEqual(seen, set(A.BUCKETS), "有桶永远进不去，说明规则写死了")

    def test_12_D桶优先于一切(self):
        f = feat(claim_in_text=True, claim_norm_len=3, overlap=0.9,
                 subject_ok=True, type_match=True)
        self.assertEqual(A.classify(f), "D_RULE_MINLEN")


# ======================================================================
# 二、证据规则本身：三条规则逐条钉死
# ======================================================================
class BasisRuleTest(unittest.TestCase):

    def _rec(self, title, domain, desc=""):
        return {"url": "https://%s/x" % domain, "title": title,
                "desc": desc, "domain": domain}

    def test_13_主张全文出现_判SUPPORTS(self):
        b = C.build("Arsenal appoint Mikel Arteta as head coach",
                    "", domain="bbc.co.uk")
        got = IB._evidence_basis(b, self._rec(
            "Arsenal appoint Mikel Arteta as head coach", "bbc.co.uk"))
        self.assertEqual(got, ("ORIGIN_TEXT", "SUPPORTS"))

    def test_14_否定式主张被同样否定式的原文支持(self):
        """同一句否定，报道照说一遍 → 它是**支持**该主张，不是反驳。"""
        b = C.build("Real Madrid deny Vinicius Junior transfer rumours",
                    "", domain="bbc.co.uk")
        self.assertTrue(b["negated"], "该标题应被识别为否定式")
        got = IB._evidence_basis(b, self._rec(
            "Real Madrid deny Vinicius Junior transfer rumours", "bbc.co.uk"))
        self.assertEqual(got, ("ORIGIN_TEXT", "SUPPORTS"))

    def test_14b_摘要里的否定词不再让原文反驳自己(self):
        """缺陷已修（P7-NEW-03 → PHASE-09 C1）。

        PHASE-07 时极性判定读 `title + desc`，而主张只读 title：RSS 摘要里
        出现一个 never / not / no，同一条原发稿就会给自己的主张判 CONTRADICTS。
        实测 30 条 ORIGIN_TEXT 里 3 条是这么来的，其中一条是 dailymail 的
        Wirtz 稿 —— 标题与主张逐字相同，摘要里有一句 "but has never ..."。

        PHASE-09：`_evidence_basis` 的极性读取范围收窄到标题，与
        `claims.is_negated` 完全一致。本用例从「留证」翻成「契约」。
        """
        title = "Florian Wirtz scores twice as Germany thump Netherlands 5-0"
        b = C.build(title, "", domain="dailymail.com")
        rec = {"url": "https://dailymail.co.uk/x", "title": title,
               "desc": "The 23-year-old has had a tough time of it, but has never "
                       "looked better than tonight.",
               "domain": "dailymail.com"}
        got = IB._evidence_basis(b, rec)
        self.assertEqual(got[0], "ORIGIN_TEXT", "全文命中，关联本身是对的")
        self.assertEqual(got[1], "SUPPORTS",
                         "摘要里的 never 不该再翻立场：两侧都只读标题")
        # 标题里真的带否定词时，仍然必须判 CONTRADICTS —— 别把缺陷修成漏判
        rec3 = dict(rec, title=title + " (denied)")
        self.assertEqual(IB._evidence_basis(b, rec3)[1], "CONTRADICTS",
                         "标题里的否定词必须继续生效")
        # 同一篇报道，摘要不含否定词时判 SUPPORTS
        rec2 = dict(rec, desc="The 23-year-old scored twice in a dominant win.")
        self.assertEqual(IB._evidence_basis(b, rec2),
                         ("ORIGIN_TEXT", "SUPPORTS"))

    def test_15_主体命中_判NEUTRAL(self):
        b = C.build("Arsenal appoint Mikel Arteta as head coach",
                    "", domain="bbc.co.uk")
        got = IB._evidence_basis(b, self._rec(
            "Mikel Arteta speaks about the new season", "skysports.com"))
        self.assertEqual(got, ("SUBJECT_MATCH", "NEUTRAL"))

    def test_16_主体命中且极性相反_判CONTRADICTS(self):
        b = C.build("Arsenal appoint Mikel Arteta as head coach",
                    "", domain="bbc.co.uk")
        got = IB._evidence_basis(b, self._rec(
            "Mikel Arteta denies appointment talk", "skysports.com"))
        self.assertEqual(got, ("SUBJECT_OPPOSITE_POLARITY", "CONTRADICTS"))

    def test_17_同媒体即给证据_这是缺陷所在(self):
        """SAME_DOMAIN 不看是否同题 —— 本批最重要的发现，钉在这里。"""
        b = C.build("Arsenal appoint Mikel Arteta as head coach",
                    "", domain="bbc.co.uk")
        got = IB._evidence_basis(b, self._rec(
            "Will Infantino feel he's already won as Fifa challengers", "bbc.co.uk"))
        self.assertEqual(got, ("SAME_DOMAIN", "NEUTRAL"),
                         "同媒体无关报道被记成 NEUTRAL 证据")

    def test_18_异媒体无关报道_返回None(self):
        b = C.build("Arsenal appoint Mikel Arteta as head coach",
                    "", domain="bbc.co.uk")
        self.assertIsNone(IB._evidence_basis(b, self._rec(
            "Will Infantino feel he's already won as Fifa challengers",
            "skysports.com")))

    def test_19_同域名的判定用归一化主机名(self):
        b = C.build("Arsenal appoint Mikel Arteta as head coach",
                    "", domain="www.bbc.co.uk")
        self.assertIsNotNone(IB._evidence_basis(b, self._rec(
            "Unrelated piece", "bbc.co.uk")), "www. 前缀应被归一化掉")

    def test_20_主体键p前缀_只比最后两段(self):
        b = {"claim_text": "x", "subject_key": "p:arsenal-mikel-arteta",
             "negated": False, "domain": ""}
        rec = self._rec("Mikel Arteta update", "sky.com")
        self.assertEqual(IB._evidence_basis(b, rec)[0], "SUBJECT_MATCH")

    def test_21_主体键t前缀_只比第一段(self):
        b = {"claim_text": "x", "subject_key": "t:arsenal-other-thing",
             "negated": False, "domain": ""}
        rec = self._rec("Arsenal news today", "sky.com")
        self.assertEqual(IB._evidence_basis(b, rec)[0], "SUBJECT_MATCH")

    def test_22_主体键无前缀_整体归一化匹配(self):
        b = {"claim_text": "x", "subject_key": "Selhurst Park",
             "negated": False, "domain": ""}
        self.assertEqual(IB._evidence_basis(b, self._rec(
            "Selhurst Park redevelopment approved", "sky.com"))[0],
            "SUBJECT_MATCH")

    def test_23_短主张全文命中_被长度门槛挡掉(self):
        """归一化后不足 8 字符：ORIGIN_TEXT 不触发，落到主体档。"""
        b = {"claim_text": "Arsenal", "subject_key": "arsenal",
             "negated": False, "domain": ""}
        got = IB._evidence_basis(b, self._rec("Arsenal win", "sky.com"))
        self.assertNotEqual(got[0], "ORIGIN_TEXT")
        self.assertEqual(got[0], "SUBJECT_MATCH")


# ======================================================================
# 三、拦截器：不改判定结果、能还原、能带上 claim_id
# ======================================================================
class InstrumentationTest(unittest.TestCase):

    def test_24_包裹后判定结果不变(self):
        import claims as CM
        b = CM.build("Arsenal appoint Mikel Arteta as head coach",
                     "", domain="bbc.co.uk")
        rec = {"url": "https://bbc.co.uk/x",
               "title": "Will Infantino feel he's already won", "desc": ""}
        before = IB._evidence_basis(b, rec)

        audit = A.Audit()
        saved = audit.wrap()
        try:
            after = IB._evidence_basis(b, rec)
            self.assertEqual(after, before, "拦截器不得改变判定")
            self.assertEqual(len(audit.rows), 1)
        finally:
            IB._evidence_basis, IB.Bridge._write_evidence = saved

    def test_25_结束后函数被还原(self):
        orig = IB._evidence_basis
        orig_w = IB.Bridge._write_evidence
        audit = A.Audit()
        saved = audit.wrap()
        IB._evidence_basis, IB.Bridge._write_evidence = saved
        self.assertIs(IB._evidence_basis, orig)
        self.assertIs(IB.Bridge._write_evidence, orig_w)

    def test_26_通过与拒绝都被记录(self):
        """只记拒绝会看不见「证据是怎么被造出来的」。"""
        import claims as CM
        b = CM.build("Arsenal appoint Mikel Arteta as head coach",
                     "", domain="bbc.co.uk")
        good = {"url": "https://bbc.co.uk/a",
                "title": "Arsenal appoint Mikel Arteta as head coach", "desc": ""}
        bad = {"url": "https://sky.com/b",
               "title": "Will Infantino feel he's already won", "desc": ""}
        audit = A.Audit()
        saved = audit.wrap()
        try:
            IB._evidence_basis(b, good)
            IB._evidence_basis(b, bad)
        finally:
            IB._evidence_basis, IB.Bridge._write_evidence = saved
        self.assertEqual([r["accepted"] for r in audit.rows], [True, False])
        self.assertEqual([r["basis"] for r in audit.rows], ["ORIGIN_TEXT", None])

    def test_27_claim_id被写入每一行(self):
        import claims as CM
        b = CM.build("Arsenal appoint Mikel Arteta as head coach",
                     "", domain="bbc.co.uk")
        audit = A.Audit()
        audit.claim_ctx = "clm_test_001"
        saved = audit.wrap()
        try:
            IB._evidence_basis(b, {"url": "https://sky.com/b",
                                   "title": "Unrelated", "desc": ""})
        finally:
            IB._evidence_basis, IB.Bridge._write_evidence = saved
        self.assertEqual(audit.rows[0]["claim_id"], "clm_test_001")

    def test_28_记录字段足够复算(self):
        import claims as CM
        b = CM.build("Arsenal appoint Mikel Arteta as head coach",
                     "", domain="bbc.co.uk")
        audit = A.Audit()
        saved = audit.wrap()
        try:
            IB._evidence_basis(b, {"url": "https://sky.com/b",
                                   "title": "Unrelated report", "desc": "x"})
        finally:
            IB._evidence_basis, IB.Bridge._write_evidence = saved
        row = audit.rows[0]
        for key in ("claim_text", "subject_key", "rec_url", "rec_title",
                    "overlap", "claim_in_text", "subject_ok", "type_match",
                    "claim_norm_len", "subject_len", "shared_tokens"):
            self.assertIn(key, row, "缺少可复算字段：%s" % key)
        # 分桶只依赖这几项，缺一不可
        self.assertEqual(A.classify(row), "A_GENUINE_ABSENT")


if __name__ == "__main__":
    unittest.main()
