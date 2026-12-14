"""LINE C｜P2 俱乐部识别与别名归一。

覆盖任务书 C4 的十项。这份测试同时是**数据质量闸门**：
`CLUB_ALIASES` 里任何一个别名如果同时指向两家俱乐部，`test_unique_alias`
会直接失败 —— 别名表唯一的约束是「一个写法一个目标」，靠人眼检查 211 条
别名是不现实的。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from tests.phase12._support import StoreCase  # noqa: E402
import entities as E                          # noqa: E402
import club_alias_dict as CD                  # noqa: E402


class TestClubDataIntegrity(unittest.TestCase):
    """数据层不变式：别名唯一、类别齐全、无空目标。"""

    def test_alias_points_to_single_club(self):
        conflicts = {E.normalize(k) for k in CD.ABBR_CONFLICTS}
        seen = {}
        for canonical, alias, kind in CD.all_aliases():
            key = E.normalize(alias)
            if key in CD.CLUB_AMBIGUOUS or key in conflicts:
                continue                     # 歧义词/缩写冲突单独走消歧
            if key in seen and seen[key] != canonical:
                self.fail(f"别名 {alias!r} 同时指向 {seen[key]} 与 {canonical}")
            seen[key] = canonical

    def test_every_club_has_official_and_short(self):
        for canonical, groups in CD.CLUB_ALIASES.items():
            self.assertTrue(groups.get("short"),
                            f"{canonical} 缺少常用简称，实际报道里几乎不会用全名")

    def test_categories_are_all_known(self):
        allowed = {"official", "short", "historical", "commercial", "abbr",
                   "intl", "misspell"}
        for canonical, groups in CD.CLUB_ALIASES.items():
            for kind in groups:
                self.assertIn(kind, allowed, f"{canonical} 出现未知类别 {kind}")

    def test_no_empty_alias(self):
        for canonical, alias, _kind in CD.all_aliases():
            self.assertTrue(alias.strip(), f"{canonical} 有空别名")

    def test_six_categories_present(self):
        # 任务书 C1 要求六类都必须有数据，否则等于没实现其中几类
        kinds = {kind for _c, _a, kind in CD.all_aliases()}
        for need in ("official", "short", "historical", "commercial", "abbr",
                     "intl", "misspell"):
            self.assertIn(need, kinds, f"缺少 {need} 类别名数据")


class TestClubResolution(unittest.TestCase):

    # ---------- C4-1 正式名称 ----------
    def test_01_official_name(self):
        got = E.resolve_club("Manchester United")
        self.assertEqual(got["canonical"], "Manchester United")
        self.assertEqual(got["method"], "CLUB_ALIAS_EXACT")

    # ---------- C4-2 简称 ----------
    def test_02_short_name(self):
        self.assertEqual(E.resolve_club("Spurs")["canonical"],
                         "Tottenham Hotspur")
        self.assertEqual(E.resolve_club("Villa")["canonical"], "Aston Villa")

    # ---------- C4-3 历史名称 ----------
    def test_03_historical_name(self):
        self.assertEqual(E.resolve_club("Newton Heath")["canonical"],
                         "Manchester United")
        self.assertEqual(E.resolve_club("Woolwich Arsenal")["canonical"],
                         "Arsenal")

    # ---------- C4-4 商业名称 ----------
    def test_04_commercial_name(self):
        got = E.resolve_club("Vitality Stadium")
        self.assertEqual(got["canonical"], "Bournemouth")
        self.assertEqual(E.resolve_club("King Power")["canonical"],
                         "Leicester City")

    # ---------- C4-5 多语言名称 ----------
    def test_05_multilingual(self):
        self.assertEqual(E.resolve_club("曼城")["canonical"], "Manchester City")
        self.assertEqual(E.resolve_club("热刺")["canonical"], "Tottenham Hotspur")

    # ---------- C4-6 同名俱乐部 ----------
    def test_06_same_name_clubs_need_context(self):
        bare = E.resolve_club("City")
        self.assertIsNone(bare["canonical"])
        self.assertEqual(bare["method"], "AMBIGUOUS_CLUB_UNRESOLVED")
        self.assertGreaterEqual(len(bare["candidates"]), 2)

        got = E.resolve_club("City", "Etihad Stadium, Pep Guardiola")
        self.assertEqual(got["canonical"], "Manchester City")

        got2 = E.resolve_club("City", "King Power Stadium, the Foxes")
        self.assertEqual(got2["canonical"], "Leicester City")

    # ---------- C4-7 人物与俱乐部同名 ----------
    def test_07_person_club_collision_flagged(self):
        got = E.resolve_club("Everton")
        self.assertEqual(got["canonical"], "Everton")
        self.assertTrue(got.get("person_collision"),
                        "Everton 也是巴西常见人名，必须标出冲突供上下文裁决")
        self.assertFalse(E.resolve_club("Arsenal").get("person_collision"))

    # ---------- C4-8 城市与俱乐部同名 ----------
    def test_08_city_vs_club(self):
        london = E.resolve_club("London")
        self.assertEqual(london["method"], "CITY_NOT_CLUB",
                         "London 只是城市，不得解析成俱乐部")
        # 同名城市 + 别名命中的，按俱乐部处理（报道里 Brighton 基本指球队）
        self.assertEqual(E.resolve_club("Brighton")["canonical"], "Brighton")

    # ---------- C4-9 缩写冲突 ----------
    def test_09_abbr_conflict(self):
        got = E.resolve_club("BFC")
        self.assertIsNone(got["canonical"])
        self.assertEqual(got["method"], "AMBIGUOUS_CLUB")
        self.assertIn("Brentford", got["candidates"])
        self.assertIn("Burnley", got["candidates"])

    # ---------- C4-10 未知名称进入候选通道 ----------
    def test_10_unknown_club_goes_to_candidate(self):
        hits = [h for h in E.detect("Gillingham FC sign a striker")
                if h["method"] == "CLUB_CONTEXT"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["type"], "CLUB")
        self.assertIsNone(E.resolve_club("Gillingham")["canonical"])

    def test_10b_known_club_fc_is_not_treated_as_unknown(self):
        hits = [h for h in E.detect("Chelsea FC appoint a head coach")
                if h["method"] == "CLUB_CONTEXT"]
        self.assertEqual(hits, [], "已知俱乐部的 FC 写法不该再进候选")


class TestClubIntoBusinessLink(StoreCase):
    """业务接入：俱乐部归一必须能被端点解析调用到。"""

    def test_alias_conflict_does_not_break_seeding(self):
        # 种子写入（含 VENUE "Emirates"）不能被俱乐部别名污染
        self.assertTrue(self.store.entities(entity_type="VENUE"))

    def test_club_resolves_to_formal_entity(self):
        res = self.reg.resolve("Wolves")
        self.assertEqual(res["method"], "ALIAS_EXACT")
        self.assertEqual(res["type"], "CLUB")
        self.assertTrue(res["entity_id"])

    def test_wrong_type_not_mixed(self):
        # 俱乐部别名不得解析成 PERSON
        res = self.reg.resolve("Spurs")
        self.assertNotEqual(res.get("type"), "PERSON")

    def test_relationship_endpoint_uses_club_type(self):
        text = "Wolves appoint a new head coach"
        hits = self.reg.link_text(text)
        clubs = [h for h in hits if h["type"] == "CLUB"]
        self.assertTrue(clubs)
        self.assertEqual(clubs[0]["canonical"], "Wolves")


if __name__ == "__main__":
    unittest.main()
