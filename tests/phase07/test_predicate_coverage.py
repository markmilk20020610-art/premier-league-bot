"""FIO-PHASE-07 B 线｜谓词标注与指标的离线测试。

不访问网络：真实样本的指标由 tools/phase07/predicate_coverage.py 现场算，
报告里贴原始输出。这里守的是「标注表本身自洽」和「指标算法不漂」，
这两样一旦坏了，报告里的数字就会静默变味。
"""

import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
TOOLS = os.path.join(REPO, "tools", "phase07")
for p in (REPO, TOOLS, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import manual_predicate_labels as L       # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(TOOLS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class LabelTableTest(unittest.TestCase):

    def test_01_签名唯一(self):
        self.assertEqual(len(L.LABELS), len(set(L.LABELS)),
                         "标注表里有重复签名")

    def test_02_签名长度符合约定(self):
        for k in L.LABELS:
            self.assertLessEqual(len(k), 26, "签名超长：%s" % k)
            self.assertEqual(k, L.sig(k), "签名未被归一化：%s" % k)

    def test_03_标注值都在允许集合内(self):
        allowed = {"NO_RELATION", "LEFT_ROLE", "APPOINTED", "HOLDS_ROLE",
                   "TRANSFER", "RENEWED", "CALLED_UP", "SANCTIONED"}
        for k, (label, note) in L.LABELS.items():
            self.assertIn(label, allowed, "%s 用了未定义的标注 %s" % (k, label))
            self.assertTrue(note.strip(), "%s 缺少判断理由" % k)

    def test_04_标注表覆盖全部真实样本(self):
        """35 条真实标题必须逐条有标注，不能漏。漏了就等于偷偷放弃一条。"""
        titles = SAMPLE_TITLES
        missing = [t for t in titles if L.label_of(t) is None]
        self.assertEqual(missing, [], "未标注：%s" % missing)
        self.assertEqual(len(titles), 35, "样本条数变了，报告需重算")

    def test_05_签名对大小写与标点不敏感(self):
        a = "Blackburn boss Mowbray steps down over health issues"
        b = "blackburn BOSS mowbray steps down, over health issues!"
        self.assertEqual(L.sig(a), L.sig(b))

    def test_06_离任不被标成就任(self):
        """本批最要紧的一条：steps down 是离任，不是任命。"""
        for t in ("Blackburn boss Mowbray steps down over health issues",
                  "Mowbray steps down from Blackburn due to health issues",
                  "Tony Mowbray steps down as Blackburn Rovers manager with immediate effect"):
            label = L.label_of(t)[0]
            self.assertEqual(label, "LEFT_ROLE", "%s 被标成 %s" % (t[:30], label))


class MetricGuardTest(unittest.TestCase):

    def test_07_家族映射完整(self):
        PC = _load("predicate_coverage")
        import entities as E
        for pred in E.CLAIM_TO_RELATION:
            self.assertIn(pred, PC.FAMILY_OF_SYSTEM,
                          "系统谓词 %s 没有家族映射，正确率会算错" % pred)
        for label in {v[0] for v in L.LABELS.values()}:
            self.assertIn(label, PC.FAMILY_OF_LABEL,
                          "标注 %s 没有家族映射" % label)

    def test_08_候选谓词表无重名且方向敏感(self):
        PC = _load("predicate_coverage")
        names = [n for n, _s, _t in PC.CANDIDATE_TAXONOMY]
        self.assertEqual(len(names), len(set(names)), "候选谓词重名")
        # 离任与就任必须同时存在，否则方向又被合并
        self.assertIn("APPOINTED", names)
        self.assertIn("LEFT_ROLE", names)

    def test_09_百分数口径为空时返回0(self):
        PC = _load("predicate_coverage")
        m = PC.metrics({"rows": [], "written": 0, "skipped": 0, "pool": 0,
                        "chain": {}})
        self.assertEqual(m["n"], 0)
        for key, val in m.items():
            if key == "n":
                continue
            self.assertIsInstance(val, tuple, "%s 应为 (数量, 百分比)" % key)
            self.assertEqual(val[1], 0.0, "%s 在空样本下应为 0.0，不能抛异常" % key)

    def test_10_本文件不修改任何业务源码(self):
        """B5 只出草案。跑一遍生成器前后，源码哈希必须不变。"""
        import contextlib
        import hashlib
        import io

        def digest(f):
            with open(os.path.join(REPO, f), "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()

        before = {f: digest(f) for f in ("claims.py", "entities.py")}
        with contextlib.redirect_stdout(io.StringIO()):
            _load("predicate_map_draft").main()
        after = {f: digest(f) for f in ("claims.py", "entities.py")}
        self.assertEqual(before, after, "生成草案不得改动源码")


# 真实样本标题（PHASE-07 实测 4 源 35 条，去重后）
SAMPLE_TITLES = [
    "Why always him? The rise and fall of Balotelli",
    "Blackburn boss Mowbray steps down over health issues",
    "London City's Goodwin gets first England call-up",
    "Will Infantino feel he's already won as Fifa challengers are revealed?",
    "Owono did not deserve 12-match ban - Pique",
    "'Why not have a go?' - the halfway line goal phenomenon",
    "Ronaldo, Maradona, Baggio - what happened to the World XI?",
    "Almost impossible for Scotland to not qualify for Euro 2028... or is it?",
    "Pochettino says he would tell Guardiola to take USA job",
    "Are Scotland still too reliant on 'old guard'?",
    "Chelsea latest: Estevao scores in dominant Brazil win",
    "EFL latest: Matos set to leave Swansea for Strasbourg",
    "Mowbray steps down from Blackburn due to health issues",
    "VOTE: There's a new Bond... but who is the best (00)7 in PL history?",
    "'I didn't want to look back on my career with regret' - the journey of Aaron Connolly",
    "Palace latest: Frank speaks for first time as Palace boss",
    "Newcastle vs Arsenal: Bet £10, Get £20 free bets + 25% Bet Builder win boost",
    "Glamorous Premier League presenter Ellie Collins reports catfish to police after messages",
    "Peter Shilton pays emotional tribute to best man and former footballer who died",
    "Who can England face in Nations League quarter-finals?",
    "Tony Mowbray, 62, steps down from Blackburn due to health issues as he releases statement",
    "Chelsea kits reduced in Black Friday sale – get 20 per cent off any orders over £50",
    "Differential options for Gameweek 11: Noni Madueke among overlooked prospects",
    "Body language expert says there is ‘no doubt’ Mauricio Pochettino will sign USA players",
    "Tottenham ‘turned down chance to sign James Trafford in cut-price transfer’",
    "Tony Mowbray steps down as Blackburn Rovers manager with immediate effect",
    "Wayne Rooney reveals how two-day binge drinking sessions almost pushed wife Coleen away",
    "Chelsea's Malo Gusto named 'biggest disappointment of the Zidane era'",
    "Man United's first woman on their backroom team, the fitness enforcer, a goalkeeper",
    "Declan Rice agrees new five-year Arsenal contract: Star to join Bukayo Saka",
    "Premier League TV presenter reports WhatsApp 'impersonator' to the police",
    "Florian Wirtz scores twice (including a stunner) as Germany thump Netherlands 5-0",
    "Thomas Tuchel is now embracing traditional English values - clarity has helped England",
    "The boyish, Lego-obsessed son of a farmer who quit Man City to become England's No 1",
    "Man United hire private jet to get Mauricio Pochettino straight to Manchester",
]


if __name__ == "__main__":
    unittest.main()
