"""D 线：实体与关系网络的测试（FIO-PHASE-02 D6）。

## 这份测试要挡住的三类错

1. **把两个人合成一个人**。`Martínez` 有两个（Emiliano / Lisandro），
   `Silva` 有两个（Bernardo / David），`Pedro` 有两个（Pedro Neto /
   João Pedro）。T3 事故就是「按字符串相似度合并」把不同球员的历史
   战绩串到了一起，导致伤病记录张冠李戴。所以这里的判据是：
   别名**只能来自显式登记**，相似度只能用来**提议**，不能用来合并。
2. **把不是人的词当成球员**。球场名（Emirates / Stamford Bridge）、
   赛事名（FA Cup）、月份、赞助商在标题里同样首字母大写。
3. **没有证据的关系**。`upsert_relationship` 不收空 `evidence_refs`，
   而且谓词对主客体类型有硬性要求——否则会长出「主教练—主教练」
   「裁判—俱乐部」这种语义不通的边。

## 数量口径（任务书 D 线要求）

≥10 实体 / ≥10 关系 / ≥3 组别名 / 2 组易混人物 / 1 组同名不同人。
下面每个断言都写清分子分母，不用百分比代替。
"""

import unittest

import entities as E
import intel_store as S
from _support import StoreCase
from tools.phase02 import entity_corpus


class SeedTest(StoreCase):
    def test_01_九种实体类型都定义了(self):
        self.assertEqual(len(E.ENTITY_TYPES), 9)
        for t in ("PERSON", "CLUB", "LEAGUE", "ORGANIZATION", "AGENT",
                  "REFEREE", "COMPETITION", "VENUE", "COMPANY"):
            self.assertIn(t, E.ENTITY_TYPES)

    def test_02_种子实体覆盖九种类型(self):
        got = {e[0] for e in E.SEED_ENTITIES}
        self.assertEqual(got, set(E.ENTITY_TYPES),
                         f"种子实体缺少类型: {set(E.ENTITY_TYPES) - got}")

    def test_03_种子实体数量不少于40(self):
        self.assertGreaterEqual(len(E.SEED_ENTITIES), 40)

    def test_04_别名不得跨实体重复登记(self):
        """同一条别名指向两个实体，等于把两个人锁死成一个人。"""
        seen = {}
        dup = []
        for etype, canonical, aliases in E.SEED_ENTITIES:
            for a in [canonical] + list(aliases or []):
                key = E.normalize(a)
                if key in seen and seen[key] != canonical:
                    dup.append((a, seen[key], canonical))
                seen[key] = canonical
        self.assertEqual(dup, [], f"别名冲突: {dup}")

    def test_05_禁止把人名登记成非人名类型(self):
        for etype, canonical, aliases in E.SEED_ENTITIES:
            if etype == "PERSON":
                self.assertNotIn(E.normalize(canonical), E.NOT_PERSON,
                                 f"{canonical} 同时出现在 NOT_PERSON 里")


class NotPersonTest(unittest.TestCase):
    """把非人名挡在外面，是「人名抽不准」的第一道闸。"""

    def test_06_球场名不被当成球员(self):
        for text in ("Emirates Stadium to host the final",
                     "Stamford Bridge redevelopment approved"):
            names = [h["canonical"] for h in E.detect(text)]
            self.assertNotIn("Emirates", names)
            self.assertNotIn("Stamford", names)

    def test_07_赛事与机构名不被当成人名(self):
        hits = E.detect("FA Cup final set for Wembley as Premier League pauses")
        names = [h["canonical"] for h in hits]
        for bad in ("Cup", "Premier", "League", "Fa"):
            self.assertNotIn(bad, names)

    def test_08_长名优先且不拆成碎片(self):
        """`Michael Oliver` 命中后不应再各报一条 `Michael` / `Oliver`。"""
        hits = E.detect("Michael Oliver appointed to referee FA Cup final")
        names = [h["canonical"] for h in hits]
        persons = [n for n in names if n and n.lower() in
                   ("michael", "oliver", "michael oliver")]
        self.assertEqual(persons, ["Michael Oliver"], f"人名碎片: {persons}")


class AmbiguousAliasTest(unittest.TestCase):
    """2 组易混人物 + 1 组同名不同人，都必须先判歧义再消歧。"""

    def test_09_三组歧义别名的候选都在(self):
        self.assertIn("martinez", E.AMBIGUOUS_ALIASES)
        self.assertIn("silva", E.AMBIGUOUS_ALIASES)
        self.assertIn("pedro", E.AMBIGUOUS_ALIASES)
        self.assertEqual(len(E.AMBIGUOUS_ALIASES), 3)

    def test_10_歧义别名只报一次而不是展开成两个人(self):
        hits = [h for h in E.detect("Martinez returns to training")
                if h["name"] == "martinez"]
        self.assertEqual(len(hits), 1, "同一个别名被报成了多条命中")
        self.assertEqual(hits[0]["method"], "AMBIGUOUS_ALIAS")
        self.assertIsNone(hits[0]["canonical"], "未消歧时不得给出 canonical")
        self.assertEqual(len(hits[0]["candidates"]), 2)

    def test_11_带上下文能消歧(self):
        got = E.disambiguate("martinez", "Aston Villa goalkeeper Martinez out injured")
        self.assertEqual(got["canonical"], "Emiliano Martínez")
        self.assertEqual(got["method"], "AMBIGUOUS_CONTEXT")
        got2 = E.disambiguate("martinez", "Manchester United defender Martinez returns")
        self.assertEqual(got2["canonical"], "Lisandro Martínez")

    def test_12_同名不同人靠上下文分开(self):
        neto = E.disambiguate("pedro", "Chelsea winger Pedro signs extension")
        joao = E.disambiguate("pedro", "Brighton striker Pedro agrees new deal")
        self.assertEqual(neto["canonical"], "Pedro Neto")
        self.assertEqual(joao["canonical"], "João Pedro")
        self.assertNotEqual(neto["canonical"], joao["canonical"])

    def test_13_没有上下文时如实报告未解决(self):
        got = E.disambiguate("silva", "")
        self.assertEqual(got["method"], "AMBIGUOUS_UNRESOLVED")
        self.assertIsNone(got["canonical"],
                          "证据不足时必须留空，不能猜一个")

    def test_14_上下文打成平手也不猜(self):
        # argentina 同时是 Emiliano 与 Lisandro 的 disambiguator
        got = E.disambiguate("martinez", "Argentina squad announced")
        self.assertEqual(got["method"], "AMBIGUOUS_UNRESOLVED")

    def test_15_相似度只能提议不能合并(self):
        """重音差异（=同一人）能被提议；同姓不同人**根本不会被提议**。"""
        reg = E.EntityRegistry.__new__(E.EntityRegistry)   # 只测纯函数行为
        same = E.EntityRegistry.propose_alias_candidates(
            reg, ["Emiliano Martinez", "Emiliano Martínez"])
        self.assertTrue(same, "重音差异的同一人应当被提议")
        for p in same:
            self.assertFalse(p.get("auto_merged"), "提议不得自动合并")
            self.assertTrue(p.get("requires_human_review"))
            self.assertIn("similarity", p)
        diff = E.EntityRegistry.propose_alias_candidates(
            reg, ["Bernardo Silva", "David Silva"])
        self.assertEqual(diff, [], "同姓不同人不应进入合并提议——相似度没这么高")

    def test_15b_重音折叠后两种写法归一(self):
        self.assertEqual(E.normalize("Emiliano Martínez"),
                         E.normalize("Emiliano Martinez"))
        self.assertEqual(E.normalize("João Pedro"), E.normalize("Joao Pedro"))

    def test_16_同姓不同人不被判定为同一人(self):
        self.assertFalse(E.same_person("Bernardo Silva", "David Silva"))
        self.assertFalse(E.same_person("Emiliano Martinez", "Lisandro Martinez"))

    def test_17_未登记不等于相同(self):
        """`Rodri` 与 `Rodrigo Hernández` 若没登记别名，就必须返回 False。"""
        self.assertFalse(E.same_person("Rodri", "Rodrigo Hernandez"))

    def test_18_登记过的写法判为同一人(self):
        self.assertTrue(E.same_person("Emiliano Martínez", "emiliano martinez"))


class RelationshipRuleTest(StoreCase):
    """关系的三条硬约束：有证据、类型匹配、无自环。"""

    def test_19_无证据关系写不进去(self):
        a = self.store.upsert_entity(entity_type="PERSON", canonical_name="A")
        b = self.store.upsert_entity(entity_type="CLUB", canonical_name="B")
        with self.assertRaises(S.StoreConflict):
            self.store.upsert_relationship(a, "PLAYS_FOR", b)

    def test_20_每个谓词都声明了主客体类型(self):
        for p in E.RELATIONSHIP_PREDICATES:
            self.assertIn(p, E.PREDICATE_TYPES, f"{p} 没有类型声明")
            subj, obj = E.PREDICATE_TYPES[p]
            self.assertTrue(subj and obj)

    def test_21_主客体类型必须兼容(self):
        """裁判不能执教俱乐部：REFEREED 的主体只能是 REFEREE。"""
        subj, obj = E.PREDICATE_TYPES["REFEREED"]
        self.assertEqual(subj, ("REFEREE",))
        self.assertIn("COMPETITION", obj)

    def test_22_claim谓词只映射到有主客体的关系(self):
        for claim_pred, rel in E.CLAIM_TO_RELATION.items():
            self.assertIn(rel, E.RELATIONSHIP_PREDICATES,
                          f"{claim_pred} 映射到了未登记的关系 {rel}")
            self.assertIn(rel, E.PREDICATE_TYPES)


class EntityCorpusTest(StoreCase):
    """跑一遍 D 线语料，给出可核对的分子分母。"""

    @classmethod
    def setUpClass(cls):
        pass

    def setUp(self):
        super().setUp()
        self.report = entity_corpus.run(self.store)

    def test_23_实体数量不少于10(self):
        n = self.store.counts()["entities"]
        self.assertGreaterEqual(n, 10, f"实体只有 {n} 个")

    def test_24_关系数量不少于10(self):
        n = self.report["relationships"]
        self.assertGreaterEqual(n, 10,
                                f"关系只有 {n} 条（跳过 {len(self.report['skipped'])}）")

    def test_25_别名数量不少于3组(self):
        n = self.store.counts()["entity_aliases"]
        self.assertGreaterEqual(n, 3, f"别名只有 {n} 条")

    def test_26_跳过项必须写明原因(self):
        """跳过不是错误，但**不能静默**。每条跳过都要能归类到原因。"""
        skipped = self.report["skipped"]
        self.assertIsInstance(skipped, dict, "跳过原因应当是 {原因: 条数}")
        for reason, count in skipped.items():
            self.assertTrue(reason, "存在没有原因码的跳过")
            self.assertGreater(count, 0)
            self.assertNotIn("STORE_REJECT", reason,
                             f"库层拒绝了关系，说明约束与实际数据打架: {reason}")

    def test_27_所有写入的关系都带证据引用(self):
        rows = self.store._conn.execute(
            "SELECT evidence_refs FROM relationships").fetchall()
        self.assertTrue(rows)
        for r in rows:
            self.assertTrue(r["evidence_refs"], "存在没有证据引用的关系")
            self.assertNotIn(r["evidence_refs"], ("[]", "", None))

    def test_28_易混人物各自建了实体(self):
        names = {r[0] for r in self.store._conn.execute(
            "SELECT canonical_name FROM entities WHERE entity_type='PERSON'")}
        for want in ("Emiliano Martínez", "Lisandro Martínez"):
            self.assertIn(want, names, f"{want} 没有单独建实体")

    def test_29_同名不同人没有串成一个实体(self):
        rows = self.store._conn.execute(
            "SELECT canonical_name FROM entities WHERE entity_type='PERSON'").fetchall()
        persons = [r[0] for r in rows]
        for want in ("Pedro Neto", "João Pedro"):
            self.assertIn(want, persons, f"{want} 缺失，可能被合并掉了")
        self.assertNotEqual(
            self.store._conn.execute(
                "SELECT entity_id FROM entities WHERE canonical_name=?",
                ("Pedro Neto",)).fetchone()[0],
            self.store._conn.execute(
                "SELECT entity_id FROM entities WHERE canonical_name=?",
                ("João Pedro",)).fetchone()[0])

    def test_30_歧义别名映射到两个候选而不是被合并(self):
        got = {c for c, _t in E.ALIAS_INDEX.get(E.normalize("pedro"), [])}
        self.assertEqual(got, {"Pedro Neto", "João Pedro"})
        self.assertEqual(len(E.ALIAS_INDEX[E.normalize("silva")]), 2)
        self.assertEqual(len(E.ALIAS_INDEX[E.normalize("martinez")]), 2)

    def test_30b_歧义别名不参与同一性判定(self):
        """`same_person("Pedro","João Pedro")` 若为 True，就是把歧义名
        直接锁给了其中一个候选人。"""
        self.assertFalse(E.same_person("Pedro", "João Pedro"))
        self.assertFalse(E.same_person("Silva", "Bernardo Silva"))

    def test_31_关系推导可重复运行且幂等(self):
        before = self.store.counts()["relationships"]
        again, _ = E.derive_relationships(self.store, self.store.dump()["claims"])
        after = self.store.counts()["relationships"]
        self.assertEqual(before, after, "重复推导关系导致数量变化")
        self.assertEqual(len(again), before)

    def test_32_语料条数与报告条数一致(self):
        self.assertEqual(self.report["texts"], len(entity_corpus.TEXTS))
        self.assertEqual(len(self.report["rows"]), len(entity_corpus.TEXTS))

    def test_33_每个提及都能追溯到实体或如实未解析(self):
        for row in self.report["rows"]:
            for h in row["entities"]:
                if h["id"]:
                    self.assertTrue(h["canonical"], f"有 id 但没 canonical: {h}")
                else:
                    self.assertIn(h["method"],
                                  ("AMBIGUOUS_ALIAS", "AMBIGUOUS_UNRESOLVED",
                                   "FOUND_NONE"),
                                  f"未解析却没有说明方式: {h}")

    def test_34_跨进程重新读到同样的实体与关系(self):
        """持久化不是「同一连接里读得到」，要重启后读得到。"""
        import json
        import subprocess
        import sys
        from _support import ROOT
        code = f"""
import sys; sys.dont_write_bytecode=True
sys.path.insert(0, {str(ROOT)!r})
import intel_store as S, json
st = S.IntelStore({self.path!r}, create=False)
print(json.dumps(st.counts(), ensure_ascii=False))
st.close()
"""
        proc = subprocess.run([sys.executable, "-c", code],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout.strip())
        here = self.store.counts()
        for k in ("entities", "entity_aliases", "relationships"):
            self.assertEqual(got[k], here[k], f"{k} 跨进程不一致")


if __name__ == "__main__":
    unittest.main(verbosity=2)
