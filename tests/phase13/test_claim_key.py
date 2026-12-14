"""主体键去噪（P13-13）回归测试。

## 这些用例锁的是「同一件事必须拿到同一个 key，不同的事不许撞 key」

PHASE-12 实测：46 条 claim 里 31 条人物键，其中 8 条被页面构件/职务词/平台名
污染（`p:how-mauricio` / `p:ceo-tom` / `p:netflix-fox` …）。
污染的直接后果不是「名字难看」，而是**同一事件被拆成多条 claim**：
每条 claim 各自挂 1 条证据，多源聚簇永远凑不齐 3 个成员，
独立性判定一次也不会执行。

所以这里的断言分三组：
  A. 8 条污染样本逐条给出期望键（不许再出现 p:how-* / p:ceo-* …）
  B. 同一实体的不同写法必须收敛到同一个键（否则合并无从谈起）
  C. 不同实体不得因为共享姓氏/共享俱乐部而被并成一个键
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import claims                                             # noqa: E402


# PHASE-12 报告里逐条列出的 8 条污染样本（原始键 → 现在的期望）
POLLUTED = [
    ("How Mauricio Pochettino's culture shock tactics will resurrect Man United",
     "p:how-mauricio", "p:mauricio-pochettino"),
    ("Man United Confidential: Mauricio Pochettino to be given money to spend "
     "in January window",
     "p:confidential-mauricio", "p:mauricio-pochettino"),
    ("Newcastle Confidential: Major update on new £1.3bn super stadium as "
     "secret meeting with Wall Street money men is revealed, Amar Dedic bow "
     "and arrow case resolved and Joelinton injury boost",
     "p:confidential-major", "newcastle"),
    ("Swansea City CEO Tom Gorringe on transfers, finances and Snoop Dogg "
     "as US owners take over",
     "p:ceo-tom", "p:tom-gorringe"),
    ("You're Not Nineteenth Forever! Sacked Man United manager Michael Carrick "
     "looks relieved to be out of the relegation fight as he watches The "
     "Courteeners at gig in London",
     "p:you're-not", "p:michael-carrick"),
    ("Netflix, Fox and the $2bn bid for the 2030 World Cup that could "
     "change football forever",
     "p:netflix-fox", "t:netflix-fox"),
    ("Nations Championship: South Africa Rugby condemns online abuse at "
     "officials following Rassie Erasmus six-match ban",
     "p:nations-championship", "p:rassie-erasmus"),
    ("Liverpool Confidential: Latest on new deals for Virgil van Dijk and "
     "Alisson as European giants circle, how Reds are trying to turbocharge "
     "academy recruitment and Joshua Abe's comeback",
     "p:joshua-abe's", "liverpool"),
]


class PollutedSamplesTest(unittest.TestCase):
    """A 组：8 条样本逐条核对。"""

    def test_all_eight_no_longer_polluted(self):
        for title, _old, want in POLLUTED:
            with self.subTest(title=title[:40]):
                self.assertEqual(claims.subject_key(title), want)

    def test_no_person_key_starts_with_junk_token(self):
        junk = {"how", "confidential", "ceo", "netflix", "you", "major",
                "nations", "not", "sacked", "forever", "turkish"}
        for title, _old, _want in POLLUTED:
            key = claims.subject_key(title)
            if key.startswith("p:"):
                first = key[2:].split("-")[0]
                self.assertNotIn(first, junk, f"{title[:30]} → {key}")

    def test_original_problem_is_reproducible_in_old_rule(self):
        # 反证：旧规则（只挡俱乐部二元组）在同一句话上确实会产出 p:how-*。
        # 这条用例存在的意义是防止有人「顺手把噪声表删了」还自以为修好了。
        tokens = ["How", "Mauricio"]
        self.assertTrue(claims.ev._name_like(tokens[0]))
        self.assertTrue(claims.ev._name_like(tokens[1]))
        self.assertNotIn(("how", "mauricio"), claims.ev.NON_PERSON_BIGRAMS)


class MergeTest(unittest.TestCase):
    """B 组：同一实体的不同写法必须收敛。"""

    def test_possessive_and_plain_title_share_key(self):
        a = claims.subject_key("Mauricio Pochettino's first six Manchester "
                               "United games analysed")
        b = claims.subject_key("Manchester United confirm departures as "
                               "Mauricio Pochettino arrives")
        self.assertEqual(a, b)
        self.assertEqual(a, "p:mauricio-pochettino")

    def test_article_label_prefix_does_not_change_key(self):
        a = claims.subject_key("Man United Confidential: Mauricio Pochettino "
                               "to be given money")
        b = claims.subject_key("How Mauricio Pochettino's tactics will work")
        self.assertEqual(a, b)

    def test_club_led_commercial_story_uses_club(self):
        # 非人物核心谓词（商业/赞助）：主体是俱乐部，不是顺带提到的公司名
        key = claims.subject_key("Liverpool agree £60m-a-year shirt "
                                 "sponsorship deal with Turkish Airlines")
        self.assertEqual(key, "liverpool")


class NoOverMergeTest(unittest.TestCase):
    """C 组：不同实体不得合并。"""

    def test_two_different_people_same_club_keep_separate_keys(self):
        a = claims.subject_key("Manchester United appoint Ruben Amorim")
        b = claims.subject_key("Manchester United appoint Mauricio Pochettino")
        self.assertNotEqual(a, b)
        self.assertEqual(a, "p:ruben-amorim")
        self.assertEqual(b, "p:mauricio-pochettino")

    def test_two_players_different_clubs(self):
        a = claims.subject_key("Harry Kane scores twice as Bayern win")
        b = claims.subject_key("Cole Palmer scores twice as Chelsea win")
        self.assertNotEqual(a, b)

    def test_same_surname_different_person(self):
        a = claims.subject_key("Michael Carrick leaves Manchester United")
        b = claims.subject_key("Todd Carrick joins Ipswich as analyst")
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
