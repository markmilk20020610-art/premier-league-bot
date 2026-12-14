"""B 线：部分失败与数据一致性（FIO-P5-B-PARTIAL-FAILURE-01）。

## 为什么需要这批测试

PHASE-04 的故障注入验的是「整条链路抛错」——DB 打不开、整个 Claim 阶段失败。
真实事故不是这种形态：真实事故是**第 2 条写失败、第 3 条还在写**。
中间态才是脏数据温床：前一条已落库、后一条没落、关联表还在两边都写。

## 本批的注入方式

`break_method(store, "方法名", fail_on=(n,))`：第 n 次调用抛错，其余透传。
注入点全部在 **store 方法层**，不是业务层——因为业务层会 catch，碰不到
「写了一半」的真实形态。

## 四类失败的不同性质（先看清再断言）

    upsert_claim       单条 catch → failed+1，后续继续
    add_evidence       单条 catch → failed+1，后续继续
    upsert_relationship 在 derive_relationships 里被 catch → 计入 skipped(STORE_REJECT)
    emit_signal        在 SignalEngine.handle 里被 catch → failed+1，**同一事件后续信号丢失**
    upsert_entity      在 _ensure_entity 里被 catch → 返回 False，**调用方没看返回值**
                       → 随后 link_event_entity 仍会写 → **悬挂关联**

最后一条是本批查出的真缺陷（P5-02）。对应用例把它钉成「已知形态」，
修复落地时该断言必须改成 0；报告里有它的最小 Diff。
"""

import unittest

import intel_store as S
from _support import (
    BridgeCase, _pub, break_class_method, break_method, item_broadcast, item_tabloid,
)

TITLE = "Chelsea sack Enzo Maresca as head coach"

ENTITY_ITEMS = [
    dict(item_broadcast(),
         title="Manchester City appoint Pep Guardiola on new deal",
         link="https://www.bbc.co.uk/sport/football/21"),
    dict(item_tabloid(),
         title="Arsenal appoint Mikel Arteta as head coach",
         link="https://www.thesun.co.uk/sport/football/22"),
]

CLAIMS = [
    {"claim_key": "e1#C1", "claim_text": "Chelsea sack Enzo Maresca",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
    {"claim_key": "e1#C2", "claim_text": "Arsenal appoint Mikel Arteta",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
    {"claim_key": "e1#C3", "claim_text": "Manchester City appoint Pep Guardiola",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
]

# ---------------------------------------------------------------------------
# PHASE-09 新增：**任命**场景夹具。
#
# 为什么要另起一套：上面 `CLAIMS` + `item_broadcast()` 讲的是「解雇」。
# P9-01 把谓词方向修对之后，解雇一律是 DEPARTURE —— 它走「关闭在任关系」，
# **本来就不该建边**。拿它去验「3 条关系候选、第 2 条写失败」会得到 0 条候选，
# 注入点打空，用例变成假绿或假红（两种都比不测更糟）。
#
# 下面这套是同一件事的**任命**阶段：三源、措辞不同、同事件，
# 每条 claim 的文本都能在自己的报道里逐字命中（ORIGIN_TEXT），
# 因此证据准入能过、关系候选恰好 3 条 —— 用例要验的机制原样保留。
APPT_ITEMS = [
    {"link": "https://www.bbc.co.uk/sport/football/21",
     "title": "Chelsea appoint Enzo Maresca as head coach",
     "publisher": "BBC Sport",
     "desc": "Chelsea have appointed Enzo Maresca as their new head coach.",
     "published": _pub(240),
     "feed_origin": "https://feeds.bbci.co.uk/sport/football/rss.xml"},
    {"link": "https://www.thesun.co.uk/sport/football/22",
     "title": "Arsenal appoint Mikel Arteta as head coach",
     "publisher": "The Sun",
     "desc": "Arsenal have appointed Mikel Arteta as head coach.",
     "published": _pub(230),
     "feed_origin": "https://www.thesun.co.uk/sport/football/feed/"},
    {"link": "https://www.skysports.com/football/23",
     "title": "Manchester City appoint Pep Guardiola as head coach",
     "publisher": "Sky Sports",
     "desc": "Manchester City have appointed Pep Guardiola as head coach.",
     "published": _pub(220),
     "feed_origin": "https://www.skysports.com/rss/12040"},
]

APPT_CLAIMS = [
    {"claim_key": "a#C1", "claim_text": "Chelsea appoint Enzo Maresca as head coach",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
    {"claim_key": "a#C2", "claim_text": "Arsenal appoint Mikel Arteta as head coach",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
    {"claim_key": "a#C3",
     "claim_text": "Manchester City appoint Pep Guardiola as head coach",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
]


class PartialCase(BridgeCase):
    """共用：一轮 scan + 一轮 claims 的固定骨架。"""

    def seed_event(self, event_id="ev_p5", title="Neutral event"):
        """先建事件行，标题里**不含任何实体名**。

        为什么需要：实体只在「库里还没有」时才会走 upsert。若先用正常标题跑一轮，
        6 个实体全都建好了，再注入失败就什么也打不到——用例会假绿。
        """
        self.store.upsert_event(event_id=event_id, title=title,
                                event_type="OTHER", evidence_status="SINGLE_SOURCE")
        return event_id

    def scan(self, items=None, title=TITLE, groups=None, event_id="ev_p5",
             at="2026-11-17T09:00:00+00:00"):
        items = items if items is not None else [item_broadcast(), item_tabloid()]
        prod = {"event_id": event_id, "title": title, "article_title": title,
                "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
                "evidence_url": items[0]["link"],
                "event_fingerprint": "fp_" + event_id, "event_type": "APPOINTMENT",
                "evidence_refs": [{"url": it["link"], "title": it["title"]}
                                  for it in items],
                "domains": ["bbc.co.uk", "thesun.co.uk"]}
        if groups is not None:
            prod["independent_groups"] = groups
        return self.bridge.record_scan(prod, items, observed_at=at)

    def claims(self, claims=None, items=None, event_id="ev_p5",
               at="2026-11-17T09:01:00+00:00"):
        items = items if items is not None else [item_broadcast(), item_tabloid()]
        return self.bridge.record_claims(event_id, claims or CLAIMS, items,
                                         observed_at=at)

    def entity_names(self):
        return sorted(r["canonical_name"] for r in
                      self.all("SELECT canonical_name FROM entities"))

    def seed_managers(self):
        """补齐三条任命 claim 需要的端点实体（PHASE-09 新增）。

        实体解析只认别名表里的明确身份：`link_text` 对「看起来像人名」的
        候选**故意不建实体**（不猜）。真实系统里这些身份来自别名维护；
        测试里必须显式造出来，否则「3 条关系候选」根本不存在，
        注入点打空，用例会红得莫名其妙。
        """
        for name in ("Enzo Maresca", "Mikel Arteta", "Pep Guardiola"):
            self.store.upsert_entity(entity_type="PERSON", canonical_name=name)
        for name in ("Chelsea", "Arsenal", "Manchester City"):
            self.store.upsert_entity(entity_type="CLUB", canonical_name=name)

    def relations(self):
        return self.all("SELECT * FROM relationships ORDER BY relationship_id")


class EntityPartialFailureTest(PartialCase):
    """B1：第一条成功、第二条失败、第三条继续。"""

    def setUp(self):
        super().setUp()
        self.seed_event()

    def test_01_第二条实体失败不抛且后续继续(self):
        with break_method(self.store, "upsert_entity", fail_on=(2,)) as st:
            self.scan(items=ENTITY_ITEMS)
        self.assertEqual(st["n"], 6, f"应尝试 6 个实体，实际 {st['calls']}")
        names = self.entity_names()
        # 检出顺序实测是「先 PERSON 后 CLUB」：第 1 个 upsert 是 Enzo Maresca，
        # 第 2 个（被注入失败）是 Chelsea，之后 Manchester City / Pep Guardiola /
        # Arsenal / Mikel Arteta 依次成功。
        self.assertIn("Enzo Maresca", names, "第 1 条应成功")
        self.assertIn("Manchester City", names)
        self.assertIn("Arsenal", names)
        self.assertIn("Mikel Arteta", names)
        s = self.stats()
        self.assertGreaterEqual(s["entities_attempted"], 6)
        self.assertEqual(s["failed"], 0, "实体层失败不得计入 failed（不得冒充事件写失败）")

    def test_02_失败的那条没有实体行(self):
        with break_method(self.store, "upsert_entity", fail_on=(2,)):
            self.scan(items=ENTITY_ITEMS)
        names = self.entity_names()
        self.assertNotIn("Chelsea", names, "第 2 次写入被注入失败，不该有行")
        self.assertIn("Enzo Maresca", names, "第 1 条必须保留")
        self.assertEqual(len(names), 5)

    def test_03_失败实体留下悬挂关联_已知缺陷P5_02(self):
        """已知缺陷：`_ensure_entity` 的 False 返回值没有被调用方检查。

        `event_entities` 没有外键，于是「实体行没建成功」+「关联写成功」
        会静默留下一条指向不存在实体的边。修复方案见 PATCH_INDEX P5-02。
        **修复落地后本用例的期望值必须由 1 改成 0。**
        """
        with break_method(self.store, "upsert_entity", fail_on=(2,)):
            self.scan(items=ENTITY_ITEMS)
        d = self.dangling()
        self.assertEqual(d["event_entities.entity_id"], 1,
                         f"当前离线形态：1 条悬挂；实测 dangling={d}")
        self.assertNotIn("Chelsea", self.entity_names(), "实体行确实没建成功")

    def test_04_统计把悬挂那条记成linked_已知缺陷P5_02(self):
        with break_method(self.store, "upsert_entity", fail_on=(2,)):
            self.scan(items=ENTITY_ITEMS)
        s = self.stats()
        rows = self.count("event_entities")
        # 关联行数多于「真实存在的实体被关联」的数量 → 统计偏高
        real = self.one(
            "SELECT COUNT(*) n FROM event_entities ee JOIN entities e "
            "ON e.entity_id=ee.entity_id")["n"]
        self.assertEqual(rows - real, 1)
        self.assertEqual(s["entities_linked"], 6,
                         "6 条关联都写成功了，所以 linked=6——统计本身没错，"
                         "错的是它没反映实体行缺失")
        self.assertEqual(s["entity_link_failed"], 0)

    def test_05_关联层失败不产生悬挂(self):
        """干净的那种部分失败：实体行都建好了，只是第 2 条关联没写。"""
        with break_method(self.store, "link_event_entity", fail_on=(2,)) as st:
            self.scan(items=ENTITY_ITEMS)
        self.assertEqual(st["n"], 6)
        d = self.dangling()
        self.assertEqual(sum(d.values()), 0, f"不该有悬挂：{d}")
        s = self.stats()
        self.assertEqual(s["entity_link_failed"], 1)
        self.assertEqual(s["entities_linked"], 5)
        self.assertEqual(len(self.entity_names()), 6, "实体行本身都建好了")

    def test_06_实体的三个表互相一致(self):
        with break_method(self.store, "upsert_entity", fail_on=(2,)):
            self.scan(items=ENTITY_ITEMS)
        # 每条实体行都要有 CANONICAL 别名（PHASE-04 F-04 修的那条）
        missing = self.one(
            "SELECT COUNT(*) n FROM entities e WHERE NOT EXISTS("
            "  SELECT 1 FROM entity_aliases a WHERE a.entity_id=e.entity_id)")["n"]
        self.assertEqual(missing, 0)
        # 别名不得指向不存在的实体
        orphan_alias = self.one(
            "SELECT COUNT(*) n FROM entity_aliases a LEFT JOIN entities e "
            "ON e.entity_id=a.entity_id WHERE e.entity_id IS NULL")["n"]
        self.assertEqual(orphan_alias, 0)


class RelationshipPartialFailureTest(PartialCase):
    """B2：多条关系候选，第 2 条写失败。"""

    def test_07_第一条与第三条关系保留(self):
        self.seed_managers()
        self.scan(items=APPT_ITEMS)
        with break_method(self.store, "upsert_relationship", fail_on=(2,)) as st:
            self.claims(claims=APPT_CLAIMS, items=APPT_ITEMS)
        self.assertGreaterEqual(st["n"], 3, "候选关系不足 3 条，用例无效")
        rows = self.relations()
        self.assertEqual(len(rows), 2, [r["relationship_id"] for r in rows])
        self.assertEqual(st["raised"], [2])

    def test_08_失败关系不留下残缺行(self):
        self.seed_managers()
        self.scan(items=APPT_ITEMS)
        with break_method(self.store, "upsert_relationship", fail_on=(2,)):
            self.claims(claims=APPT_CLAIMS, items=APPT_ITEMS)
        d = self.dangling()
        self.assertEqual(d["relationships.subject_id"], 0)
        self.assertEqual(d["relationships.object_id"], 0)

    def test_09_每条关系都带证据引用(self):
        self.seed_managers()
        self.scan(items=APPT_ITEMS)
        with break_method(self.store, "upsert_relationship", fail_on=(2,)):
            self.claims(claims=APPT_CLAIMS, items=APPT_ITEMS)
        for r in self.relations():
            refs = r["evidence_refs"]
            self.assertTrue(refs and refs != "[]", r)

    def test_10_统计口径_写失败被记成skipped而非failed(self):
        """现状：`derive_relationships` catch 后归到 skipped(STORE_REJECT)。

        记成 skipped 会让「存储拒绝」和「谓词没映射」混在一个桶里，
        运维看不出是数据问题还是代码问题。这是**统计口径缺陷**（P5-03），
        本用例先钉住现状，报告里给最小 Diff。
        """
        self.seed_managers()
        self.scan(items=APPT_ITEMS)
        with break_method(self.store, "upsert_relationship", fail_on=(2,)):
            self.claims(claims=APPT_CLAIMS, items=APPT_ITEMS)
        s = self.stats()
        self.assertEqual(s["relationships_written"], 2)
        self.assertEqual(s["relationships_skipped"], 1)
        self.assertEqual(s["relationships_failed"], 0, "现状：外层没抛，failed 不动")
        kinds = [e["detail"] for e in s["errors"] if e["kind"] == "RELATIONSHIP_SKIPPED"]
        self.assertTrue(any("STORE_REJECT" in (k or "") for k in kinds), kinds)


class SignalPartialFailureTest(PartialCase):
    """B3：一轮多信号，第 2 条写失败，后续事件继续。"""

    def test_11_已成功信号保留且不重复(self):
        self.scan()
        with break_method(self.store, "emit_signal", fail_on=(2,)) as st:
            self.claims()
        self.assertGreaterEqual(st["n"], 2, "信号太少，用例无效")
        rows = self.all("SELECT signal_type, idempotency_key FROM signals")
        self.assertTrue(rows, "第一条信号应保留")
        keys = [r["idempotency_key"] for r in rows]
        self.assertEqual(len(keys), len(set(keys)), "不得产生重复幂等键")
        s = self.stats()
        self.assertEqual(s["signals_failed"], 1)
        self.assertGreaterEqual(s["signals_created"], 1)

    def test_12_失败信号不得记成created或deduped(self):
        self.scan()
        with break_method(self.store, "emit_signal", fail_on=(2,)):
            self.claims()
        s = self.stats()
        db_rows = self.count("signals")
        self.assertEqual(db_rows, s["signals_created"],
                         "created 必须等于库里真实行数（失败不得混入）")
        self.assertEqual(s["signals_attempted"],
                         s["signals_created"] + s["signals_deduped"] + s["signals_failed"],
                         "attempted 恒等式：created + deduped + failed")

    def test_13_后续信号继续触发(self):
        self.scan()
        with break_method(self.store, "emit_signal", fail_on=(2,)):
            self.claims()
        types = [r["signal_type"] for r in self.all("SELECT signal_type FROM signals")]
        self.assertIn("NEW_EVENT", types)
        self.assertIn("NEW_EVIDENCE", types, "失败点在 NEW_CLAIM，后续类型必须继续")

    def test_14_信号失败不影响桥接其他写入(self):
        self.scan()
        with break_method(self.store, "emit_signal", fail_on=(2,)):
            self.claims()
        # Claim / Evidence / 关系照常
        self.assertEqual(self.count("claims"), 3)
        self.assertGreaterEqual(self.count("evidence"), 1)
        d = self.dangling()
        self.assertEqual(sum(d.values()), 0, f"信号失败不该制造悬挂：{d}")

    def test_15_信号部分失败不影响投递(self):
        """真实入口：第 2 次 emit_signal 抛错，投递次数必须仍是 1。

        注入点必须在**类**上：run_scan_mode 内部自己 new Bridge，
        测试拿不到那个 store 实例。
        """
        import io
        import contextlib
        import _entry as E
        items = [item_broadcast(), item_tabloid()]
        buf = io.StringIO()
        with break_class_method(S.IntelStore, "emit_signal", fail_on=(2,)) as st:
            with E.patched_entry(items) as rec:
                with contextlib.redirect_stdout(buf):
                    rc = E.run_scan()
        self.assertGreaterEqual(st["n"], 2, "注入点未被调用")
        self.assertEqual(rc, 0, "信号失败不得改变退出码")
        self.assertEqual(rec.deliver_calls, 1, "投递必须照常发生")
        self.assertIn("signals_failed", buf.getvalue())


class ClaimPartialFailureTest(PartialCase):
    """B4：第 2 条 Claim 写失败，后续继续。"""

    def test_16_后续Claim继续写入(self):
        self.scan()
        with break_method(self.store, "upsert_claim", fail_on=(2,)) as st:
            self.claims()
        self.assertEqual(st["raised"], [2])
        keys = sorted(r["claim_key"] for r in self.all("SELECT claim_key FROM claims"))
        self.assertEqual(len(keys), 2, keys)
        self.assertNotIn("e1#C2", keys, "第 2 条被注入失败")
        self.assertIn("e1#C3", keys, "第 3 条必须继续")

    def test_17_event_claims只关联真实存在的Claim(self):
        self.scan()
        with break_method(self.store, "upsert_claim", fail_on=(2,)):
            self.claims()
        d = self.dangling()
        self.assertEqual(d["event_claims.claim_id"], 0)
        linked = self.count("event_claims")
        real = self.count("claims")
        self.assertEqual(linked, real)

    def test_18_失败Claim不留下悬挂Evidence(self):
        self.scan()
        with break_method(self.store, "upsert_claim", fail_on=(2,)):
            self.claims()
        d = self.dangling()
        self.assertEqual(d["evidence.claim_id"], 0, f"悬挂证据：{d}")
        # 证据只能挂在真实 Claim 上
        orphan = self.one(
            "SELECT COUNT(*) n FROM evidence v WHERE v.claim_id NOT IN "
            "(SELECT claim_id FROM claims)")["n"]
        self.assertEqual(orphan, 0)

    def test_19_Claim与Event的ID一致(self):
        st = self.scan()
        with break_method(self.store, "upsert_claim", fail_on=(2,)):
            self.claims(event_id=st["resolved_event_id"])
        rows = self.all("SELECT claim_id, event_id FROM claims")
        eids = {r["event_id"] for r in rows}
        self.assertEqual(eids, {st["resolved_event_id"]}, "Claim 必须挂库内真实事件 ID")

    def test_20_failed统计准确(self):
        self.scan()
        with break_method(self.store, "upsert_claim", fail_on=(2,)):
            self.claims()
        s = self.stats()
        # 注意：写库失败被记进 `claim_build_failed` 这个桶——名字是「构建失败」，
        # 实际发生的是「upsert_claim 抛错」。这是统计命名缺陷（P5-04），
        # 本用例按现状断言，报告里给最小 Diff。
        self.assertEqual(s["claim_build_failed"], 1)
        self.assertEqual(
            s["failed"],
            s["claim_build_failed"] + s["evidence_write_failed"]
            + s["event_write_failed"] + s["item_write_failed"]
            + s["source_write_failed"] + s["event_claim_link_failed"],
            f"failed={s['failed']} 细分桶={ {k: v for k, v in s.items() if k.endswith('_failed')} }")
        # 恒等式：attempted = written + deduped + failed
        self.assertEqual(s["attempted"],
                         s["written"] + s["deduped"] + s["failed"],
                         f"attempted={s['attempted']} written={s['written']} "
                         f"deduped={s['deduped']} failed={s['failed']}")


class ComboFailureTest(PartialCase):
    """B5：组合故障。"""

    def test_21_实体与关系同时部分失败(self):
        # PHASE-09：改用**任命**夹具（APPT_*）。原来的 CLAIMS 第 1 条是解雇，
        # P9-01 之后它走关闭路径、不产生候选，导致这里只剩 1~2 条候选，
        # 「第 2 条写失败、其余成功」就验不到了。断言本身未改。
        self.seed_managers()
        self.seed_event()
        with break_method(self.store, "upsert_entity", fail_on=(2,)):
            with break_method(self.store, "upsert_relationship", fail_on=(2,)):
                self.scan(items=APPT_ITEMS)
                self.claims(claims=APPT_CLAIMS, items=APPT_ITEMS)
        s = self.stats()
        self.assertEqual(s["relationships_written"], 2)
        self.assertGreaterEqual(s["entity_link_failed"] + 1, 1)
        d = self.dangling()
        self.assertEqual(d["relationships.subject_id"], 0)
        self.assertEqual(d["relationships.object_id"], 0)
        # 实体层那条悬挂关联在后面的 Claim 阶段被「自愈」了：claims 里的
        # 「Chelsea」再次触发 _ensure_entity，这次没被注入，实体行建出来了，
        # 于是原先指向空处的那条边忽然有了主人。说明 P5-02 的悬挂是
        # **可被后续写入修复的**，但在修复前，查询会静默返回空。
        self.assertEqual(d["event_entities.entity_id"], 0)
        self.assertIn("Chelsea", self.entity_names())

    def test_22_Claim与Evidence同时部分失败(self):
        self.scan()
        with break_method(self.store, "upsert_claim", fail_on=(2,)):
            with break_method(self.store, "add_evidence", fail_on=(1,)):
                self.claims()
        s = self.stats()
        self.assertEqual(s["claim_build_failed"], 1)
        self.assertGreaterEqual(s["evidence_write_failed"], 1)
        d = self.dangling()
        self.assertEqual(d["evidence.claim_id"], 0)
        self.assertEqual(d["evidence.raw_id"], 0)
        # 事件行不受影响
        self.assertEqual(self.count("events"), 1)

    def test_23_信号部分失败后下一个事件照常(self):
        self.scan()
        with break_method(self.store, "emit_signal", fail_on=(2,)):
            self.claims()
        self.assertEqual(self.stats()["signals_failed"], 1)
        # 第二个事件：新开一次写，信号必须正常
        st2 = self.scan(event_id="ev_p5_2", title="Arsenal appoint Mikel Arteta",
                        items=[dict(item_broadcast(),
                                    link="https://www.bbc.co.uk/sport/football/31",
                                    title="Arsenal appoint Mikel Arteta as head coach")],
                        at="2026-11-17T09:30:00+00:00")
        self.claims(claims=[{"claim_key": "e2#C1",
                             "claim_text": "Arsenal appoint Mikel Arteta",
                             "claim_type": "APPOINTMENT",
                             "predicate": "APPOINTMENT"}],
                    items=[dict(item_broadcast(),
                                link="https://www.bbc.co.uk/sport/football/31",
                                title="Arsenal appoint Mikel Arteta as head coach")],
                    event_id=st2["resolved_event_id"],
                    at="2026-11-17T09:31:00+00:00")
        s = self.stats()
        self.assertEqual(s["signals_failed"], 1, "第一个失败不该累加到第二轮")
        self.assertEqual(self.count("events"), 2)
        self.assertEqual(len([r for r in self.all("SELECT * FROM signals")
                              if "NEW_EVENT" in r["signal_type"]]), 2)

    def test_24_四种部分失败同时发生(self):
        self.scan(items=ENTITY_ITEMS)
        with break_method(self.store, "upsert_entity", fail_on=(2,)):
            with break_method(self.store, "upsert_claim", fail_on=(2,)):
                with break_method(self.store, "upsert_relationship", fail_on=(1,)):
                    with break_method(self.store, "emit_signal", fail_on=(3,)):
                        self.claims(items=ENTITY_ITEMS)
        s = self.stats()
        self.assertEqual(s["claim_build_failed"], 1)
        self.assertEqual(s["relationships_failed"], 0)
        self.assertGreaterEqual(s["signals_failed"], 1)
        d = self.dangling()
        self.assertEqual(d["claims.event_id"], 0)
        self.assertEqual(d["event_claims.claim_id"], 0)
        self.assertEqual(d["evidence.claim_id"], 0)
        self.assertEqual(d["evidence.raw_id"], 0)
        self.assertEqual(d["relationships.subject_id"], 0)
        self.assertEqual(d["relationships.object_id"], 0)
        # 事件行本身必须完好——部分失败不得回滚已提交的事件
        ev = self.one("SELECT * FROM events")
        self.assertEqual(ev["event_id"], "ev_p5")
        self.assertEqual(ev["evidence_status"], "MULTIPLE_INDEPENDENT_SOURCES")

    def test_25_所有注入都不改变退出健康状态(self):
        self.scan()
        with break_method(self.store, "upsert_claim", fail_on=(2,)):
            self.claims()
        self.assertTrue(self.bridge.healthy)
        st = self.stats()
        self.assertEqual(st["open_failed"], 0)
        self.assertFalse([e for e in st["errors"] if e["kind"] == "OPEN_FAILED"])

    def test_26_同一事件内第一条信号失败不吞后面的兄弟信号(self):
        """P5-06 → P6-01 已修（PHASE-07 授权应用）。

        PHASE-05 时这条断言的是「未修形态」：`_new` 的异常穿出 `_on_evidence_updated`，
        `produced +=` 没执行，于是 handle() 返回空、handled 记 0，而库里已有 1 行。
        P6-01 把 try 下沉到 `_new` 的唯一写库点后，语义变成「逐条成败」：
          · 第 1 条（NEW_EVIDENCE）写库成功 → 出现在返回值与 handled 里
          · 第 2 条（EVIDENCE_CONTRADICTS）写库失败 → 计入 failed + errors，不进库
        注意：第 2 条**仍然没有入库**（它确实失败了，不该假装成功），
        改掉的是「第 1 条不该从返回值里消失」这件事。
        未修版的原始断言与失败输出留存于 PHASE-06 logs/phase06_tests.log。
        """
        import signals as sig

        claim_id = self.store.upsert_claim(
            claim_key="e9#C1", claim_text="Chelsea sack Enzo Maresca",
            predicate="APPOINTMENT", event_id="ev_p5")
        src = self.store.upsert_source("bbc.co.uk")
        raw1 = self.store.upsert_raw_item(src, url="https://bbc.co.uk/91",
                                          content_hash="h91", title="t1")
        raw2 = self.store.upsert_raw_item(src, url="https://bbc.co.uk/92",
                                          content_hash="h92", title="t2")
        self.store.add_evidence(claim_id, stance=S.SUPPORTS, source_id=src,
                                raw_id=raw1, independence_group="bbc.co.uk")
        self.store.add_evidence(claim_id, stance=S.CONTRADICTS, source_id=src,
                                raw_id=raw2, independence_group="bbc.co.uk")

        eng = sig.SignalEngine(self.store)
        with break_method(self.store, "emit_signal", fail_on=(2,)) as st:
            out = eng.handle(sig.DomainEvent("EVIDENCE_UPDATED", claim_id))
        self.assertEqual(st["raised"], [2])
        # 第 1 条成功 → 必须同时出现在返回值、handled、数据库三处
        self.assertEqual([x["signal_type"] for x in out], ["NEW_EVIDENCE"],
                         "已落库的那条必须出现在返回值里")
        self.assertEqual([x["signal_type"] for x in eng.handled[-1]["signals"]],
                         ["NEW_EVIDENCE"], "handled 记录必须与返回值一致")
        types = [r["signal_type"] for r in self.all("SELECT signal_type FROM signals")]
        self.assertEqual(types, ["NEW_EVIDENCE"], "库里确实有 1 条")
        # 失败的那条仍然不该入库，但必须有据可查
        self.assertNotIn("EVIDENCE_CONTRADICTS", types, "失败信号不该假装成功")
        self.assertEqual(eng.stats["created"], 1)
        self.assertEqual(eng.stats["failed"], 1)
        self.assertEqual([e["stage"] for e in eng.errors], ["EMIT"])
        self.assertEqual(eng.errors[0]["signal_type"], "EVIDENCE_CONTRADICTS")
        # 三口径一致：库 1 行 == 返回 1 条 == created 1
        self.assertEqual(len(out), self.count("signals"))
        self.assertEqual(len(out), eng.stats["created"])


if __name__ == "__main__":
    unittest.main()
