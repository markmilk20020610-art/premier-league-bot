"""A 线：Entity / Relationship 实际接入（FIO-PHASE-04）。

## 这批测试要证明的四件事

1. **Entity 真的进了正式情报库**，不是只活在返回值里；
2. Entity 与 Event 的关联是**可 join 的真实行**，不是算出来的 ID 字符串
   （`event_entities` 与 `relationships` 都没有外键声明，写悬挂 ID 不会报错
   ——这正是 PHASE-03 A1 的形态，必须在实体层单独钉住）；
3. 同名不同人 / 同名不同类**不合并**，解析不出来就留候选；
4. 关系必须有证据引用，推导不出来就跳过，不伪造边。

## 与 PHASE-03 的口径关系

Claim↔Entity 目前是**派生**的（claim.event_id → event_entities → entities），
因为库里没有 `claim_entities` 表（BLK-3，需 Schema v3，本批未授权）。
测试里凡是涉及 Claim 级归属的，断言的都是「经事件派生」，不是「直接归属」。
"""

import unittest

import entities as E
import intel_bridge as IB
import intel_store as S
from _p4support import (BRIDGE_ON, StoreCase, env, fixture_claim,
                        fixture_event, fixture_items)


class EntityCreationTest(StoreCase):
    """A1：实体成为正式数据对象。"""

    def test_01_实体真实写入正式库(self):
        eid = self.store.upsert_entity(entity_type="CLUB", canonical_name="Chelsea")
        rows = self.store.entities("CLUB")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["entity_id"], eid)
        self.assertEqual(rows[0]["canonical_name"], "Chelsea")
        self.assertEqual(rows[0]["entity_type"], "CLUB")

    def test_02_entity_id_规则与store一致(self):
        eid = self.store.upsert_entity(entity_type="PERSON", canonical_name="Enzo Maresca")
        self.assertEqual(eid, S._id("ent", "PERSON", "enzo maresca"))
        # 与 entities.py 里的算法必须一致，否则「解析出的 ID」与「库里的 ID」会分叉
        self.assertEqual(eid, E.EntityRegistry(self.store)._entity_id_of(
            "Enzo Maresca", "PERSON"))

    def test_03_别名落库可查(self):
        eid = self.store.upsert_entity(entity_type="CLUB", canonical_name="Manchester United",
                                       aliases=["Man Utd", "MUFC"])
        aliases = [a["alias"] for a in self.store.aliases_for_entity(eid)]
        self.assertIn("Man Utd", aliases)
        self.assertIn("MUFC", aliases)

    def test_04_external_id_落库(self):
        eid = self.store.upsert_entity(entity_type="CLUB", canonical_name="Chelsea",
                                       external_ids={"official_slug": "chelsea",
                                                     "transfermarkt": "631"})
        got = self.store.get_entity(eid)["external_ids"]
        self.assertIn("transfermarkt", got)

    def test_05_首次与最近更新时间分别存在(self):
        eid = self.store.upsert_entity(entity_type="CLUB", canonical_name="Arsenal",
                                       aliases=["Arsenal FC"])
        row = self.store.get_entity(eid)
        self.assertTrue(row["created_at"])
        self.assertTrue(row["updated_at"])
        # 重复写入不得把 created_at 冲掉（首次发现时间要能留档）
        self.store.upsert_entity(entity_type="CLUB", canonical_name="Arsenal",
                                 aliases=["Arsenal FC", "the Gunners"])
        row2 = self.store.get_entity(eid)
        self.assertEqual(row["created_at"], row2["created_at"])

    def test_06_置信状态可保存(self):
        eid = self.store.upsert_entity(entity_type="PERSON", canonical_name="Rodri",
                                       verification_status="REPORTED")
        self.assertEqual(self.store.get_entity(eid)["verification_status"], "REPORTED")

    def test_07_实体类型必须先核对既有枚举(self):
        # 任务书 A1 列了 7 类，但既有 entities.py 的枚举是 9 个值：
        #   PERSON / CLUB / LEAGUE / ORGANIZATION / AGENT / REFEREE / VENUE /
        #   COMPETITION / COMPANY
        # 逐项核对后：4 类直接对应，3 类**没有**对应枚举。
        # 没有对应就不新造——新增枚举值会与既有数据词汇冲突，属负责人决策。
        direct = ("CLUB", "PERSON", "ORGANIZATION", "COMPETITION")
        for t in direct:
            self.assertIn(t, E.ENTITY_TYPES, f"{t} 应在既有枚举里")
        unmapped = ("OFFICIAL", "AGENCY", "INVESTOR")
        for t in unmapped:
            self.assertNotIn(
                t, E.ENTITY_TYPES,
                f"{t} 不在既有枚举里；沿用最接近的既有类型，不新造（需负责人决策）")
        # 现有最接近的落法：AGENCY→AGENT / ORGANIZATION，INVESTOR→COMPANY
        self.assertIn("AGENT", E.ENTITY_TYPES)
        self.assertIn("COMPANY", E.ENTITY_TYPES)
        # 未登记类型必须报错，不能悄悄写进去
        with self.assertRaises(ValueError):
            E.EntityRegistry(self.store).register("INVESTOR", "X")


class AliasResolutionTest(StoreCase):
    """A1 别名：登记完必须解析得到（这是「人工扩别名等于白扩」的修复点）。"""

    def test_08_运行时登记后resolve命中(self):
        reg = E.EntityRegistry(self.store)
        eid = reg.register("PERSON", "Cole Palmer", aliases=["Palmer"],
                           external_ids={"epl": "12345"},
                           source_refs=["https://www.bbc.com/x"])
        self.assertEqual(reg.resolve("Palmer")["entity_id"], eid)
        self.assertEqual(reg.resolve("Cole Palmer")["entity_id"], eid)

    def test_09_库不可用时回落常量表(self):
        # store=None 时不得抛，也不得假装解析成功；常量表命中的仍要命中
        reg = E.EntityRegistry(None)
        self.assertEqual(reg.resolve("Chelsea")["method"], "ALIAS_EXACT")
        self.assertEqual(reg.resolve("完全不存在的名字 xyz")["method"], "FOUND_NONE")

    def test_10_带重音写法归一化后可解析(self):
        reg = E.EntityRegistry(self.store)
        eid = reg.register("PERSON", "Kylian Mbappé", aliases=["Mbappe"])
        # 归一化键与 DB 的原始小写键不是同一个东西，必须补 NORM 别名
        self.assertEqual(reg.resolve("Mbappe")["entity_id"], eid)
        self.assertEqual(reg.resolve("Kylian Mbappe")["entity_id"], eid)
        self.assertEqual(reg.resolve("Kylian Mbappé")["entity_id"], eid)

    def test_11_别名冲突抛错不静默覆盖(self):
        self.store.upsert_entity(entity_type="CLUB", canonical_name="Chelsea",
                                 aliases=["Chelsea FC"])
        with self.assertRaises(S.StoreConflict):
            self.store.upsert_entity(entity_type="PERSON", canonical_name="Fake Player",
                                     aliases=["Chelsea FC"])
        # 冲突后别名仍属原主，没被抢走
        self.assertEqual(
            self.store.resolve_alias("Chelsea FC"),
            S._id("ent", "CLUB", "chelsea"))


class EventLinkTest(StoreCase):
    """A1 第 8 条：Entity 与 Event 的关联必须是真实行。"""

    def _round(self):
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
            b = IB.Bridge()
            b.open()
            st = b.record_scan(fixture_event(), fixture_items(),
                               observed_at="2026-11-17T09:00:00+00:00")
            st2 = b.record_claims(st["resolved_event_id"], [fixture_claim()],
                                  fixture_items(),
                                  observed_at="2026-11-17T09:00:00+00:00")
            b.close()
        return st, st2

    def test_12_事件与实体真实关联可join(self):
        st, _ = self._round()
        ev = st["resolved_event_id"]
        ents = self.store.entities_for_event(ev)
        self.assertTrue(ents, "event_entities 写了吗？")
        names = {e["canonical_name"] for e in ents}
        self.assertIn("Chelsea", names)
        # 关键：能 join 到 entities 行，说明不是悬挂 ID
        for e in ents:
            self.assertTrue(self.store.get_entity(e["entity_id"]))

    def test_13_重复链接幂等(self):
        st, _ = self._round()
        ev = st["resolved_event_id"]
        eid = self.store.entities_for_event(ev)[0]["entity_id"]
        before = self.rows("event_entities")
        self.assertEqual(self.store.link_event_entity(ev, eid, role="club"), 0)
        self.assertEqual(self.rows("event_entities"), before)

    def test_14_查询不会把悬挂ID当有效(self):
        # 直接往 event_entities 写一个不存在的 entity_id（表上没有外键，写得进去）
        self.store.upsert_event(event_id="ev_x", title="t")
        self.store.link_event_entity("ev_x", "ent_does_not_exist", "club")
        # 写进去了（证明没有外键保护），但查询必须查不出来
        self.assertEqual(self.rows("event_entities"), 1)
        self.assertEqual(self.store.entities_for_event("ev_x"), [])

    def test_15_claim可经事件派生到实体(self):
        st, _ = self._round()
        cids = self.store.event_claims(st["resolved_event_id"])
        self.assertTrue(cids)
        names = [e["canonical_name"] for e in self.store.entities_for_claim(cids[0])]
        self.assertIn("Chelsea", names)

    def test_16_无事件的claim派生为空不伪造(self):
        cid = self.store.upsert_claim(claim_key="orphan#X", claim_text="orphan claim",
                                      predicate="OTHER", event_id="")
        self.assertEqual(self.store.entities_for_claim(cid), [])

    def test_17_不同事件的实体互不串台(self):
        st, _ = self._round()
        self.store.upsert_event(event_id="ev_other", title="Arsenal sign striker")
        self.store.upsert_entity(entity_type="CLUB", canonical_name="Arsenal")
        self.store.link_event_entity("ev_other", S._id("ent", "CLUB", "arsenal"), "club")
        names = {e["canonical_name"] for e in
                 self.store.entities_for_event(st["resolved_event_id"])}
        self.assertNotIn("Arsenal", names)


class NoWrongMergeTest(StoreCase):
    """A3：同名不同人 / 同名不同类防错合。"""

    def setUp(self):
        super().setUp()
        self.reg = E.EntityRegistry(self.store)

    def test_18_同姓不同人无上下文不合并(self):
        r = self.reg.resolve("Martinez", context="nothing useful here")
        self.assertIsNone(r["entity_id"])
        self.assertEqual(r["method"], "AMBIGUOUS_UNRESOLVED")
        self.assertEqual(len(r["candidates"]), 2)

    def test_19_上下文可裁决(self):
        a = self.reg.resolve("Martinez", context="Aston Villa goalkeeper Argentina")
        b = self.reg.resolve("Martinez", context="Man Utd centre-back Argentina")
        self.assertEqual(a["canonical"], "Emiliano Martínez")
        self.assertEqual(b["canonical"], "Lisandro Martínez")
        self.assertNotEqual(a["entity_id"], b["entity_id"])

    def test_20_同名不同类ID不同(self):
        club = self.store.upsert_entity(entity_type="CLUB", canonical_name="Chelsea")
        company = self.store.upsert_entity(entity_type="COMPANY", canonical_name="Chelsea")
        self.assertNotEqual(club, company)
        self.assertEqual(len(self.store.entities("CLUB")), 1)
        self.assertEqual(len(self.store.entities("COMPANY")), 1)

    def test_21_缩写与全称同实体(self):
        a = self.reg.resolve("Man Utd")
        b = self.reg.resolve("Manchester United")
        c = self.reg.resolve("MUFC")
        self.assertEqual(a["entity_id"], b["entity_id"])
        self.assertEqual(b["entity_id"], c["entity_id"])

    def test_22_未登记译名不猜(self):
        r = self.reg.resolve("基利安·姆巴佩")
        self.assertIsNone(r["entity_id"])
        self.assertEqual(r["method"], "FOUND_NONE")

    def test_23_低置信单人名不建实体(self):
        links = self.reg.link_text("Kylian Mbappe to Real Madrid")
        self.assertTrue(all(ln["entity_id"] is None for ln in links))
        # 不能把 0.5 置信的猜测写成实体行
        self.assertEqual(self.store.rows("entities")
                         if hasattr(self.store, "rows") else
                         self.store._conn.execute(
                             "SELECT COUNT(*) FROM entities").fetchone()[0], 0)

    def test_24_候选不静默丢弃(self):
        self.reg.link_text("Kylian Mbappe to Real Madrid")
        cands = self.reg.candidate_report()
        self.assertTrue(cands)
        # 候选里存的是归一化后的写法（小写、去重音），不是原文字面
        self.assertTrue(any("kylian" in (c.get("surface") or "").lower()
                            for c in cands))
        self.assertTrue(any(c.get("method") == "PERSON_NAMES" for c in cands))


class RelationshipTest(StoreCase):
    """A2：有方向的实体关系，必须有证据。"""

    def _two_entities(self):
        a = self.store.upsert_entity(entity_type="PERSON", canonical_name="Enzo Maresca")
        b = self.store.upsert_entity(entity_type="CLUB", canonical_name="Chelsea")
        return a, b

    def test_25_关系必须有证据引用(self):
        a, b = self._two_entities()
        with self.assertRaises(S.StoreConflict):
            self.store.upsert_relationship(a, "HEAD_COACH_OF", b)
        self.assertEqual(self.store.relationships(), [])

    def test_26_关系写入后可查且带证据(self):
        a, b = self._two_entities()
        rid = self.store.upsert_relationship(
            a, "HEAD_COACH_OF", b,
            evidence_refs=[{"claim_id": "clm_x", "evidence_ids": ["evd_x"]}],
            confidence=0.65, verification_status="REPORTED")
        rows = self.store.relationships()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["relationship_id"], rid)
        self.assertEqual(rows[0]["predicate"], "HEAD_COACH_OF")
        self.assertEqual(rows[0]["subject_id"], a)
        self.assertEqual(rows[0]["object_id"], b)
        self.assertTrue(rows[0]["evidence_refs"])

    def test_27_重复写关系幂等(self):
        a, b = self._two_entities()
        r1 = self.store.upsert_relationship(a, "HEAD_COACH_OF", b,
                                            evidence_refs=[{"claim_id": "c"}])
        r2 = self.store.upsert_relationship(a, "HEAD_COACH_OF", b,
                                            evidence_refs=[{"claim_id": "c2"}])
        self.assertEqual(r1, r2)
        self.assertEqual(len(self.store.relationships()), 1)

    def test_28_端点解析不到不建边(self):
        # 两个 PERSON，谓词要求客体是 CLUB → 不得建「主教练—主教练」
        rows = [{"claim_id": "clm_1", "predicate": "APPOINTMENT",
                 "claim_text": "Enzo Maresca and Mikel Arteta",
                 "claim_status": "UNVERIFIED"}]
        self.store.upsert_claim(claim_key="c1", claim_text="x", predicate="APPOINTMENT")
        out, skipped = E.derive_relationships(self.store, rows)
        self.assertEqual(out, [])
        self.assertTrue(any(k.startswith("ENDPOINT_UNRESOLVED") for k in skipped))

    def test_29_验证状态随Claim状态映射(self):
        self.store.upsert_entity(entity_type="PERSON", canonical_name="Enzo Maresca")
        self.store.upsert_entity(entity_type="CLUB", canonical_name="Chelsea")
        cid = self.store.upsert_claim(claim_key="k#APPOINTMENT",
                                      claim_text="Chelsea appoint Enzo Maresca as head coach",
                                      predicate="APPOINTMENT")
        self.store.add_evidence(cid, stance="SUPPORTS")
        rows = [dict(self.store.get_claim(cid), claim_status="CONFLICTING")]
        out, _ = E.derive_relationships(self.store, rows)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["verification_status"], "DISPUTED")

    def test_30_桥接层跑通关系并落到正式库(self):
        # 口径翻面（P9-01）：原来这里喂的是 `fixture_claim()`，文案是
        # "Chelsea sack Enzo Maresca as head coach" —— 那是**解雇**。极性修正前
        # "sack" 被归进 APPOINTMENT，于是解雇被写成一条「现任主帅」的边，
        # 本用例正是靠这个错误才拿到 relationships_written=1。
        # 修好之后解雇走「关闭在任关系」，压根不该建边；要证明**建边落库**
        # 这条路，夹具必须是任命口径。断言强度不变，只是不再拿缺陷当预期。
        appoint_claim = {"title": "Chelsea appoint Enzo Maresca as head coach",
                         "publisher": "BBC Sport", "domain": "bbc.com"}
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
            b = IB.Bridge()
            b.open()
            st = b.record_scan(fixture_event(), fixture_items(),
                               observed_at="2026-11-17T09:00:00+00:00")
            st2 = b.record_claims(st["resolved_event_id"], [appoint_claim],
                                  fixture_items(),
                                  observed_at="2026-11-17T09:00:00+00:00")
            b.close()
        self.assertEqual(st2["relationships_written"], 1)
        rel = self.store.relationships()[0]
        self.assertEqual(rel["predicate"], "HEAD_COACH_OF")
        # 两端都必须是真实实体行
        self.assertTrue(self.store.get_entity(rel["subject_id"]))
        self.assertTrue(self.store.get_entity(rel["object_id"]))


class IsolationTest(StoreCase):
    """A5：失败隔离——实体层出错不得影响事件与 Claim。"""

    def test_31_实体写失败只记账不抛(self):
        original = S.IntelStore.link_event_entity

        def boom(self, *a, **k):
            raise RuntimeError("entity write exploded")

        S.IntelStore.link_event_entity = boom
        try:
            with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
                b = IB.Bridge()
                b.open()
                st = b.record_scan(fixture_event(), fixture_items(),
                                   observed_at="2026-11-17T09:00:00+00:00")
                st2 = b.record_claims(st["resolved_event_id"], [fixture_claim()],
                                      fixture_items(),
                                      observed_at="2026-11-17T09:00:00+00:00")
                b.close()
        finally:
            S.IntelStore.link_event_entity = original
        self.assertEqual(st["event_created"], True)
        self.assertGreaterEqual(st["entity_link_failed"], 1)
        self.assertEqual(st2["failed"], 0)          # Claim 写入没被拖累
        self.assertEqual(self.rows("events"), 1)
        self.assertGreaterEqual(self.rows("claims"), 1)

    def test_32_实体开关关闭时一行都不写(self):
        with env(FIO_INTEL_BRIDGE_ENABLED="1", FIO_INTEL_DB_PATH=self.db_path,
                 FIO_INTEL_ENTITIES_ENABLED="0"):
            b = IB.Bridge()
            b.open()
            st = b.record_scan(fixture_event(), fixture_items(),
                               observed_at="2026-11-17T09:00:00+00:00")
            b.close()
        self.assertEqual(st["entities_attempted"], 0)
        self.assertEqual(self.rows("event_entities"), 0)
        self.assertEqual(self.rows("entities"), 0)

    def test_33_子开关不能绕过总开关(self):
        # 总开关关、实体子开关开 → 仍然一行都不写
        with env(FIO_INTEL_BRIDGE_ENABLED="0", FIO_INTEL_ENTITIES_ENABLED="1",
                 FIO_INTEL_DB_PATH=self.db_path):
            self.assertFalse(IB.entities_enabled())
        with env(FIO_INTEL_BRIDGE_ENABLED="1", FIO_INTEL_ENTITIES_ENABLED="1",
                 FIO_INTEL_DB_PATH=self.db_path):
            self.assertTrue(IB.entities_enabled())


if __name__ == "__main__":
    unittest.main()
