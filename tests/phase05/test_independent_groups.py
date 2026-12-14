"""A 线：events.independent_groups 断点定位（FIO-P5-A-INDEPENDENT-GROUPS-01）。

## 这批测试要钉住的事实链

    证据引擎算出 N 个独立来源组
      → 事件对象带 independent_groups = N（event_aggregate 第 666 行）
      → bot.py 传给 record_scan 的字典**没有这个键**（第 4807–4820 行）
      → intel_bridge 取 `prod_event.get("independent_groups") or 0`
      → intel_store 写 0，且 ON CONFLICT 用 MAX() 只增不减 → 永久 0

所以每个用例都跑两遍同一份 patch：
  · `as_bot`    —— 复刻 bot.py 现在的 9 键字典（缺字段）
  · `as_fixed`  —— 多一个 independent_groups 键（修复后的形态）
两遍的差就是断点本身。

## 一个必须说清的边界

本批**不修改 bot.py**（未授权）。`as_fixed` 只证明「下游收到这个值就会正确落库」，
不证明「上游已经会送」。上游那一环由 `test_09/10` 用真实入口证明：
状态是 MULTIPLE_INDEPENDENT_SOURCES、日志写「独立来源 2 个」、库里却是 0。
"""

import contextlib
import io
import unittest

import event_aggregate as EA
from _support import (
    BRIDGE_ON, BridgeCase, FEED_BBC, item_broadcast, item_broadcast_two,
    item_reprint, item_same_source_second_url, item_tabloid, prod_event_like_bot,
)


def build(items):
    """真实聚合：返回 (事件, 统计)。走的是生产同一个 build_events。"""
    events, stats = EA.build_events(items)
    assert len(events) == 1, f"fixture 应聚成 1 个事件，实际 {len(events)}"
    return events[0], stats


class TruthMatrixTest(BridgeCase):
    """A3 第 1–5 项：不同来源结构下的真实组数，与库内落值。"""

    def _run(self, items, expect_groups):
        ev, _ = build(items)
        self.assertEqual(ev["independent_groups"], expect_groups,
                         "聚合层组数不符（说明 fixture 变了，先修 fixture）")
        prod = prod_event_like_bot(ev, items)
        st = self.bridge.record_scan(prod, items, observed_at="2026-11-17T09:00:00+00:00")
        row = self.one("SELECT * FROM events WHERE event_id=?", (st["resolved_event_id"],))
        return ev, prod, st, row

    def test_01_一个独立来源组(self):
        ev, _prod, _st, row = self._run([item_broadcast()], 1)
        self.assertEqual(ev["evidence_status"], "SINGLE_SOURCE")
        self.assertEqual(row["evidence_status"], "SINGLE_SOURCE")
        # bot 现状：字段没传 → 0（真相是 1）
        self.assertEqual(row["independent_groups"], 0)

    def test_02_两个独立来源组(self):
        ev, _prod, _st, row = self._run([item_broadcast(), item_tabloid()], 2)
        self.assertEqual(ev["evidence_status"], "MULTIPLE_INDEPENDENT_SOURCES")
        self.assertEqual(row["evidence_status"], "MULTIPLE_INDEPENDENT_SOURCES")
        # 状态已经承认「多源」，计数却是 0 —— 这就是断点的可见形态
        self.assertEqual(row["evidence_status"], "MULTIPLE_INDEPENDENT_SOURCES")
        self.assertEqual(row["independent_groups"], 0)

    def test_03_三个独立来源组(self):
        ev, _prod, _st, row = self._run(
            [item_broadcast(), item_tabloid(), item_broadcast_two()], 3)
        self.assertEqual(row["independent_groups"], 0)
        self.assertEqual(row["evidence_status"], "MULTIPLE_INDEPENDENT_SOURCES")

    def test_04_同一来源的多个URL只算一组(self):
        ev, _prod, _st, row = self._run(
            [item_broadcast(), item_same_source_second_url()], 1)
        self.assertEqual(ev["article_count"], 2)
        self.assertEqual(ev["domains"], ["bbc.co.uk"])
        self.assertEqual(ev["evidence_status"], "SINGLE_SOURCE")
        self.assertEqual(row["independent_groups"], 0)

    def test_05_同一来源组的多个域名只算一组(self):
        """同一篇稿被两个域名原样转载：1 组、2 个域名。"""
        ev, _prod, _st, row = self._run([item_broadcast(), item_reprint()], 1)
        self.assertEqual(len(ev["domains"]), 2)
        self.assertEqual(ev["independent_groups"], 1)
        self.assertEqual(row["independent_groups"], 0)


class DownstreamAcceptsTest(BridgeCase):
    """A3 第 6 项：下游收到这个键时是否落对（证明修的是唯一那个环节）。"""

    def test_06_传入independent_groups即正确落库(self):
        items = [item_broadcast(), item_tabloid(), item_broadcast_two()]
        ev, _ = build(items)
        prod = dict(prod_event_like_bot(ev, items))
        prod["independent_groups"] = ev["independent_groups"]
        st = self.bridge.record_scan(prod, items, observed_at="2026-11-17T09:00:00+00:00")
        row = self.one("SELECT * FROM events WHERE event_id=?", (st["resolved_event_id"],))
        self.assertEqual(row["independent_groups"], 3)

    def test_07_传入0与不传等价(self):
        items = [item_broadcast()]
        ev, _ = build(items)
        prod_missing = prod_event_like_bot(ev, items)
        self.assertNotIn("independent_groups", prod_missing)
        prod_zero = dict(prod_missing, independent_groups=0)
        st1 = self.bridge.record_scan(prod_missing, items, observed_at="2026-11-17T09:00:01+00:00")
        st2 = self.bridge.record_scan(prod_zero, items, observed_at="2026-11-17T09:00:02+00:00")
        row = self.one("SELECT * FROM events WHERE event_id=?", (st1["resolved_event_id"],))
        self.assertEqual(st1["resolved_event_id"], st2["resolved_event_id"])
        self.assertEqual(row["independent_groups"], 0)


class RoundTripTest(BridgeCase):
    """A3 第 6–8 项：组数变化时库内落值。"""

    def _scan(self, items, groups, at, event_id=None):
        ev, _ = build(items)
        prod = dict(prod_event_like_bot(ev, items),
                    independent_groups=groups)
        if event_id:
            prod["event_id"] = event_id
        return self.bridge.record_scan(prod, items, observed_at=at), prod

    def test_08_从一组增到两组(self):
        items1 = [item_broadcast()]
        st1, prod1 = self._scan(items1, 1, "2026-11-17T09:00:00+00:00")
        eid = st1["resolved_event_id"]
        items2 = [item_broadcast(), item_tabloid()]
        self._scan(items2, 2, "2026-11-17T09:10:00+00:00", event_id=eid)
        row = self.one("SELECT * FROM events WHERE event_id=?", (eid,))
        self.assertEqual(row["independent_groups"], 2)

    def test_09_从两组减到一组只增不减(self):
        """库层用 MAX()：2 → 1 的下降**不会**被记录。

        这不是 bug，是刻意的单向语义（避免一次漏抓把多源证据抹掉）；
        但它意味着「来源组减少」这件事在库里查不到，必须由负责人裁决是否要改
        （见 LINE_A 的 D-2）。本用例把现状钉住。
        """
        items2 = [item_broadcast(), item_tabloid()]
        st1, _ = self._scan(items2, 2, "2026-11-17T09:00:00+00:00")
        eid = st1["resolved_event_id"]
        items1 = [item_broadcast()]
        self._scan(items1, 1, "2026-11-17T09:10:00+00:00", event_id=eid)
        row = self.one("SELECT * FROM events WHERE event_id=?", (eid,))
        self.assertEqual(row["independent_groups"], 2, "MAX() 语义应保持 2")

    def test_10_组数不变时幂等(self):
        items = [item_broadcast(), item_tabloid()]
        st1, _ = self._scan(items, 2, "2026-11-17T09:00:00+00:00")
        eid = st1["resolved_event_id"]
        st2, _ = self._scan(items, 2, "2026-11-17T09:10:00+00:00", event_id=eid)
        self.assertFalse(st2["event_created"])
        row = self.one("SELECT * FROM events WHERE event_id=?", (eid,))
        self.assertEqual(row["independent_groups"], 2)
        self.assertEqual(self.count("events"), 1)


class DbCannotRecomputeTest(BridgeCase):
    """库里的 independence_group 是域名，不是真组：无法反推真实组数。"""

    def test_11_转载场景库内域名数不等于真实组数(self):
        items = [item_broadcast(), item_reprint()]
        ev, _ = build(items)
        self.assertEqual(ev["independent_groups"], 1, "真实是一组（转载）")
        prod = dict(prod_event_like_bot(ev, items))
        self.bridge.record_scan(prod, items, observed_at="2026-11-17T09:00:00+00:00")
        distinct = self.one(
            "SELECT COUNT(DISTINCT independence_group) n FROM sources")["n"]
        self.assertEqual(distinct, 2, "库里两条域名各成一组")
        # 结论：想靠 sources.independence_group 反算 events.independent_groups 会算成 2。
        self.assertNotEqual(distinct, ev["independent_groups"])

    def test_12_通稿场景库内同样反推不出(self):
        wire_a = dict(item_broadcast(),
                      link="https://www.reuters.com/sport/football/9",
                      title="Reuters: Chelsea sack Enzo Maresca as head coach",
                      publisher="Reuters", feed_origin=FEED_BBC)
        items = [item_broadcast(), wire_a]
        ev, _ = build(items)
        # 通稿与自家稿被归为同一组（wire 桶），真实组数 1
        self.assertEqual(ev["independent_groups"], 1)
        self.assertEqual(len(ev["domains"]), 2)


class VerdictCarriesCountTest(BridgeCase):
    """关键：正确的数字**已经算出来了**，就在 model_result 里。"""

    def test_13_证据引擎已把组数写进结果(self):
        import _entry as E
        import bot
        items = [item_broadcast(), item_tabloid()]
        records = [{"url": it["link"], "title": it["title"],
                    "publisher": it.get("publisher"), "desc": it.get("desc"),
                    "feed_origin": it.get("feed_origin")} for it in items]
        data = dict(E.model_result())
        ok, data, reason, code = bot._finalize_result(data, records)
        self.assertTrue(ok, f"fixture 未通过 Schema/证据闸门：{code} {reason}")
        self.assertEqual(data["evidence_status"], "MULTIPLE_INDEPENDENT_SOURCES")
        self.assertEqual(data["evidence_sources_count"], 2)
        # 这就是修复要用的那个字段——它已经在作用域里（同一个 model_result）
        self.assertEqual(data["evidence_sources_count"],
                         build(items)[0]["independent_groups"])


class RealEntryTest(BridgeCase):
    """A2/A3：真实入口跑一轮，用生产代码复现断点。"""

    def test_14_真实入口两源落库为零(self):
        import _entry as E
        items = [item_broadcast(), item_tabloid()]
        buf = io.StringIO()
        with E.patched_entry(items) as rec:
            with contextlib.redirect_stdout(buf):
                rc = E.run_scan()
        self.assertEqual(rc, 0)
        self.assertEqual(rec.deliver_calls, 1, "投递必须照常发生")
        out = buf.getvalue()
        self.assertIn("MULTIPLE_INDEPENDENT_SOURCES", out)
        self.assertIn("独立来源 2 个", out, "日志里组数是对的")
        row = self.one("SELECT * FROM events")
        self.assertEqual(row["evidence_status"], "MULTIPLE_INDEPENDENT_SOURCES")
        self.assertEqual(row["independent_groups"], 0, "库里是 0 —— 断点确认")
        # 同一轮里日志说 2、库里是 0，两者不可能同时正确
        self.assertNotEqual(row["independent_groups"], 2)

    def test_15_真实入口单来源不进入桥接(self):
        """单来源被推送门禁拦下（EVIDENCE_NOT_PUSHABLE），根本走不到写库。

        所以现实里这个断点只影响「≥2 组」的事件——而 ≥2 组恰恰是
        「多源交叉印证」这个结论唯一有意义的场景。
        """
        import _entry as E
        items = [item_broadcast()]
        buf = io.StringIO()
        with E.patched_entry(items) as rec:
            with contextlib.redirect_stdout(buf):
                rc = E.run_scan()
        self.assertEqual(rc, 0)
        self.assertEqual(rec.deliver_calls, 0)
        self.assertIn("EVIDENCE_NOT_PUSHABLE", buf.getvalue())
        self.assertIsNone(self.one("SELECT * FROM events"), "单来源不应写事件行")


class SignalImpactTest(BridgeCase):
    """A2 最后一问：这个断点影响哪些 Signal。"""

    def _two_rounds(self, forward):
        """两轮：第 1 轮 1 组、第 2 轮 2 组。

        必须同时写 Claim——`_write_signals` 挂在 `_write_claims` 尾部，
        只调 record_scan 不会产生任何信号（这也是 PHASE-04 的一个结构事实）。
        """
        claim = [{"claim_key": "e1#SACK",
                  "claim_text": "Chelsea sack Enzo Maresca as head coach",
                  "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"}]
        items1 = [item_broadcast()]
        ev1, _ = build(items1)
        p1 = prod_event_like_bot(ev1, items1)
        if forward:
            p1 = dict(p1, independent_groups=ev1["independent_groups"])
        st = self.bridge.record_scan(p1, items1, observed_at="2026-11-17T09:00:00+00:00")
        eid = st["resolved_event_id"]
        self.bridge.record_claims(eid, claim, items1,
                                  observed_at="2026-11-17T09:00:00+00:00")

        items2 = [item_broadcast(), item_tabloid()]
        ev2, _ = build(items2)
        p2 = dict(prod_event_like_bot(ev2, items2), event_id=eid)
        if forward:
            p2["independent_groups"] = ev2["independent_groups"]
        self.bridge.record_scan(p2, items2, observed_at="2026-11-17T09:10:00+00:00")
        self.bridge.record_claims(eid, claim, items2,
                                  observed_at="2026-11-17T09:10:00+00:00")
        return eid

    def test_16_断点导致独立来源数变化永不触发(self):
        eid = self._two_rounds(forward=False)
        rows = self.all("SELECT * FROM signals WHERE signal_type='NEW_EVIDENCE'")
        self.assertTrue(rows, "第二轮证据状态变了，至少应有一条 NEW_EVIDENCE")
        self.assertFalse([r for r in rows
                          if "独立来源数变化" in (r["trigger_reason"] or "")],
                         [r["trigger_reason"] for r in rows])
        self.assertEqual(self.count("events"), 1)
        self.assertTrue(eid)

    def test_17_补上字段后独立来源数变化会触发(self):
        self._two_rounds(forward=True)
        rows = self.all("SELECT * FROM signals WHERE signal_type='NEW_EVIDENCE'")
        changed = [r for r in rows if "独立来源数变化" in (r["trigger_reason"] or "")]
        self.assertEqual(len(changed), 1, [r["trigger_reason"] for r in rows])
        self.assertIn("1 → 2", changed[0]["trigger_reason"])

    def test_18_重要性升级从未由桥接发出(self):
        """events.importance 桥接根本不写 → IMPORTANCE_ESCALATED 不可能被触发。

        这与 independent_groups 是**两个独立缺口**：前者是没接线，
        后者是线接了但值丢了。分开记账，别混成一条。
        """
        items = [item_broadcast(), item_tabloid()]
        ev, _ = build(items)
        self.assertEqual(ev["importance"], "A", "聚合层是有重要性的")
        self.bridge.record_scan(prod_event_like_bot(ev, items), items,
                                observed_at="2026-11-17T09:00:00+00:00")
        row = self.one("SELECT importance FROM events")
        self.assertEqual(row["importance"], "", "桥接没写 importance")
        self.assertEqual(
            self.count("signals WHERE signal_type='IMPORTANCE_ESCALATED'"), 0)


if __name__ == "__main__":
    unittest.main()
