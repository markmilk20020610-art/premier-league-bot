"""B 线：Signal 实际接入（FIO-PHASE-04）。

## 这批测试钉住的四件事

1. **Signal 由正式数据对象触发**（events / claims / evidence 行），
   不是 fixture 里硬编码的事件名；
2. 触发控制四件套：单轮上限、去重、冷却、失败隔离，且四者的计数**分开**；
3. 证据型信号必须能指回证据（`NEW_EVIDENCE` / `EVIDENCE_CONTRADICTS`）；
4. **Prediction 未定义（BLK-2）**：接入层不得构造 `PREDICTION_DUE` /
   `OUTCOME_RECORDED`。引擎内部行为不改——改了会让 PHASE-02 的预测信号
   测试变成假绿。

## 一个必须说清的口径

`signals` 表没有 `subject_id` / `claim_id` / `event_id` 列，本批不允许改表结构。
所以：
  · 事件归属写进 `related_events`（JSON 数组），用 `json_each` 精确匹配；
  · Claim 归属靠幂等键 `SIGNAL_TYPE:subject:fact` 反查；
  · 状态目前只有创建时的 `OPEN`，没有状态迁移接口 —— 这是缺口，不是已实现。
"""

import unittest

import intel_bridge as IB
import intel_store as S
import signals as sig
from _p4support import BRIDGE_ON, StoreCase, env, fixture_claim, fixture_event, fixture_items


def seed_event(store, event_id="ev_t1", status="SINGLE_SOURCE", with_evidence=True):
    """建一个最小可用事件：source → raw → claim → evidence → event。"""
    src = store.upsert_source("bbc.com", name="BBC Sport")
    cid = store.upsert_claim(claim_key=f"{event_id}#APPOINTMENT",
                             claim_text="Chelsea sack Enzo Maresca as head coach",
                             predicate="APPOINTMENT", event_id=event_id)
    eid = None
    if with_evidence:
        raw = store.upsert_raw_item(
            src, url=f"https://bbc.com/{event_id}", canonical_url=f"bbc.com/{event_id}",
            title="Chelsea sack Enzo Maresca as head coach", content_hash=f"h-{event_id}")
        eid = store.add_evidence(cid, stance=S.SUPPORTS, source_id=src, raw_id=raw,
                                 independence_group="bbc.com")
    store.upsert_event(event_id=event_id, title="Chelsea sack Enzo Maresca",
                       event_type="APPOINTMENT", importance="A",
                       evidence_status=status, independent_groups=1,
                       claim_ids=[cid],
                       evidence_refs=([{"claim_id": cid, "evidence_ids": [eid]}]
                                      if eid else []),
                       domains=["bbc.com"])
    return {"event_id": event_id, "claim_id": cid, "evidence_id": eid}


class TriggerFromRealRowsTest(StoreCase):
    """B1：触发条件基于库内真实对象。"""

    def test_01_新事件触发且带证据依据(self):
        got = seed_event(self.store)
        eng = sig.SignalEngine(self.store)
        out = eng.handle(sig.DomainEvent("EVENT_CREATED", got["event_id"]))
        self.assertEqual([s["signal_type"] for s in out], ["NEW_EVENT"])
        row = self.store.signals("NEW_EVENT")[0]
        self.assertIn(got["event_id"], row["related_events"])

    def test_02_事件不存在时一条信号都不发(self):
        eng = sig.SignalEngine(self.store)
        self.assertEqual(
            eng.handle(sig.DomainEvent("EVENT_CREATED", "ev_not_exist")), [])
        self.assertEqual(eng.errors, [])

    def test_03_官方口径事件额外发官方公告(self):
        got = seed_event(self.store, status="OFFICIAL_CONFIRMED")
        eng = sig.SignalEngine(self.store)
        out = eng.handle(sig.DomainEvent("EVENT_CREATED", got["event_id"]))
        types = {s["signal_type"] for s in out}
        self.assertEqual(types, {"NEW_EVENT", "OFFICIAL_ANNOUNCEMENT"})

    def test_04_新主张触发且related装事件ID(self):
        got = seed_event(self.store)
        eng = sig.SignalEngine(self.store)
        out = eng.handle(sig.DomainEvent("CLAIM_CREATED", got["claim_id"]))
        self.assertEqual(out[0]["signal_type"], "NEW_CLAIM")
        row = self.store.signals("NEW_CLAIM")[0]
        # 字段叫 related_events，就必须装事件 ID，不能装 claim_id
        self.assertEqual(row["related_events"], [got["event_id"]])

    def test_05_未归属事件的主张退回claimID(self):
        cid = self.store.upsert_claim(claim_key="orphan#X",
                                      claim_text="orphan claim", predicate="OTHER",
                                      event_id="")
        eng = sig.SignalEngine(self.store)
        eng.handle(sig.DomainEvent("CLAIM_CREATED", cid))
        row = self.store.signals("NEW_CLAIM")[0]
        self.assertEqual(row["related_events"], [cid])

    def test_06_证据更新触发且带证据ID(self):
        got = seed_event(self.store)
        eng = sig.SignalEngine(self.store)
        out = eng.handle(sig.DomainEvent("EVIDENCE_UPDATED", got["claim_id"]))
        self.assertEqual([s["signal_type"] for s in out], ["NEW_EVIDENCE"])
        row = self.store.signals("NEW_EVIDENCE")[0]
        self.assertEqual(row["evidence_refs"], [got["evidence_id"]])

    def test_07_支持与反驳并存触发冲突信号(self):
        got = seed_event(self.store)
        self.store.add_evidence(got["claim_id"], stance=S.CONTRADICTS,
                                independence_group="sky.com", quote="denied")
        eng = sig.SignalEngine(self.store)
        out = eng.handle(sig.DomainEvent("EVIDENCE_UPDATED", got["claim_id"]))
        types = {s["signal_type"] for s in out}
        self.assertIn("EVIDENCE_CONTRADICTS", types)
        row = [r for r in self.store.signals("EVIDENCE_CONTRADICTS")][0]
        self.assertEqual(len(row["evidence_refs"]), 2)


class EvidenceGateTest(StoreCase):
    """B1 证据要求：证据型信号不得凭空发出。"""

    def test_08_证据型信号缺证据被拒(self):
        eng = sig.SignalEngine(self.store)
        with self.assertRaises(ValueError):
            eng._new("NEW_EVIDENCE", "clm_x", {"a": 1}, "无证据")
        self.assertEqual(eng.stats["evidence_rejected"], 1)
        self.assertEqual(self.store.signals(), [])

    def test_09_事件更新但无证据依据时不发(self):
        # 事件行 evidence_refs 为空 → 不发「证据更新」：指不出证据的信号没意义
        self.store.upsert_event(event_id="ev_noev", title="t")
        eng = sig.SignalEngine(self.store)
        out = eng.handle(sig.DomainEvent(
            "EVENT_UPDATED", "ev_noev",
            {"before": {"evidence_status": "UNVERIFIED"}}))
        self.assertEqual(out, [])
        self.assertEqual(self.store.signals(), [])

    def test_10_事件更新带事件证据依据时发信号(self):
        got = seed_event(self.store, status="MULTIPLE_INDEPENDENT_SOURCES")
        eng = sig.SignalEngine(self.store)
        out = eng.handle(sig.DomainEvent(
            "EVENT_UPDATED", got["event_id"],
            {"before": {"evidence_status": "UNVERIFIED", "independent_groups": 1}}))
        self.assertEqual(len(out), 1)
        row = self.store.signals("NEW_EVIDENCE")[0]
        self.assertTrue(row["evidence_refs"])


class DedupAndCooldownTest(StoreCase):
    """B3：去重 / 冷却 / 重复运行。"""

    def test_11_同一事实重复不发(self):
        got = seed_event(self.store)
        eng = sig.SignalEngine(self.store)
        a = eng.handle(sig.DomainEvent("EVENT_CREATED", got["event_id"]))
        b = eng.handle(sig.DomainEvent("EVENT_CREATED", got["event_id"]))
        self.assertTrue(a[0]["created"])
        self.assertFalse(b[0]["created"])
        self.assertEqual(self.store.rows("signals") if hasattr(self.store, "rows")
                         else self.store._conn.execute(
                             "SELECT COUNT(*) FROM signals").fetchone()[0], 1)
        self.assertEqual(eng.stats["deduplicated"], 1)

    def test_12_事实变化后允许新信号(self):
        got = seed_event(self.store)
        eng = sig.SignalEngine(self.store)
        eng.handle(sig.DomainEvent("IMPORTANCE_ESCALATED", got["event_id"],
                                   {"before": "C", "after": "A"}))
        eng.handle(sig.DomainEvent("IMPORTANCE_ESCALATED", got["event_id"],
                                   {"before": "A", "after": "S"}))
        self.assertEqual(len(self.store.signals("IMPORTANCE_ESCALATED")), 2)

    def test_13_冷却默认关闭不改变既有行为(self):
        got = seed_event(self.store)
        with env(FIO_SIGNAL_COOLDOWN_HOURS="0"):
            eng = sig.SignalEngine(self.store)
            self.assertEqual(eng.cooldown_hours, 0)
            eng.handle(sig.DomainEvent("IMPORTANCE_ESCALATED", got["event_id"],
                                       {"before": "C", "after": "A"}))
            eng.handle(sig.DomainEvent("IMPORTANCE_ESCALATED", got["event_id"],
                                       {"before": "A", "after": "S"}))
        self.assertEqual(len(self.store.signals("IMPORTANCE_ESCALATED")), 2)
        self.assertEqual(eng.stats["cooled"], 0)

    def test_14_冷却窗口内同主体同类型被抑制(self):
        got = seed_event(self.store)
        with env(FIO_SIGNAL_COOLDOWN_HOURS="6"):
            eng = sig.SignalEngine(self.store)
            eng.handle(sig.DomainEvent("IMPORTANCE_ESCALATED", got["event_id"],
                                       {"before": "C", "after": "A"}))
            eng.handle(sig.DomainEvent("IMPORTANCE_ESCALATED", got["event_id"],
                                       {"before": "A", "after": "S"}))
            self.assertEqual(eng.stats["cooled"], 1)
        self.assertEqual(len(self.store.signals("IMPORTANCE_ESCALATED")), 1)

    def test_15_冷却不作用于证据型信号(self):
        got = seed_event(self.store)
        with env(FIO_SIGNAL_COOLDOWN_HOURS="6"):
            eng = sig.SignalEngine(self.store)
            eng.handle(sig.DomainEvent("EVIDENCE_UPDATED", got["claim_id"]))
            self.store.add_evidence(got["claim_id"], stance=S.CONTRADICTS,
                                    independence_group="sky.com", quote="denied")
            eng.handle(sig.DomainEvent("EVIDENCE_UPDATED", got["claim_id"]))
            self.assertEqual(eng.stats["cooled"], 0)
        # 证据集合变了 → 事实指纹变 → 允许第二条
        self.assertEqual(len(self.store.signals("NEW_EVIDENCE")), 2)

    def test_16_重复运行不新增行(self):
        got = seed_event(self.store)
        eng = sig.SignalEngine(self.store)
        evs = [sig.DomainEvent("EVENT_CREATED", got["event_id"]),
               sig.DomainEvent("CLAIM_CREATED", got["claim_id"])]
        eng.emit_all(evs)
        n1 = len(self.store.signals())
        eng.emit_all(evs)
        self.assertEqual(len(self.store.signals()), n1)
        self.assertEqual(eng.stats["created"], n1)
        self.assertEqual(eng.stats["deduplicated"], n1)


class RateLimitTest(StoreCase):
    """B3：单轮上限。"""

    def _events(self, n):
        out = []
        for i in range(n):
            got = seed_event(self.store, event_id=f"ev_l{i}")
            out.append(sig.DomainEvent("EVENT_CREATED", got["event_id"]))
        return out

    def test_17_超过上限的信号被记为limited(self):
        evs = self._events(4)
        with env(FIO_SIGNAL_MAX_PER_ROUND="2"):
            eng = sig.SignalEngine(self.store)
            self.assertEqual(eng.max_per_round, 2)
            eng.emit_all(evs)
            self.assertEqual(eng.stats["created"], 2)
            self.assertEqual(eng.stats["limited"], 2)
            self.assertEqual(eng.stats["failed"], 0)
        self.assertEqual(len(self.store.signals()), 2)

    def test_18_上限判定在handle之前不拆散单条事件(self):
        # 同一事件会产出 NEW_EVENT + OFFICIAL_ANNOUNCEMENT 两条：
        # 上限若放在 _new 里，会出现「只发了其中一条」的半条事件
        got = seed_event(self.store, status="OFFICIAL_CONFIRMED")
        with env(FIO_SIGNAL_MAX_PER_ROUND="1"):
            eng = sig.SignalEngine(self.store)
            eng.emit_all([sig.DomainEvent("EVENT_CREATED", got["event_id"])])
        self.assertEqual(len(self.store.signals()), 2)

    def test_19_非法上限值回落默认(self):
        with env(FIO_SIGNAL_MAX_PER_ROUND="not-a-number"):
            eng = sig.SignalEngine(self.store)
            self.assertEqual(eng.max_per_round, 50)


class QueryContractTest(StoreCase):
    """B2：可解释性 —— 信号必须能按事件、按主体反查。"""

    def test_20_按事件精确反查(self):
        got = seed_event(self.store)
        eng = sig.SignalEngine(self.store)
        eng.emit_all([sig.DomainEvent("EVENT_CREATED", got["event_id"]),
                      sig.DomainEvent("CLAIM_CREATED", got["claim_id"])])
        types = {s["signal_type"] for s in self.store.signals_for_event(got["event_id"])}
        self.assertEqual(types, {"NEW_EVENT", "NEW_CLAIM"})

    def test_21_下划线不当通配符(self):
        # event_id 里含 `_`，LIKE 会把 `_` 当单字符通配 → 必须用精确匹配
        self.store.upsert_event(event_id="ev_a_b", title="t")
        self.store.emit_signal(signal_type="NEW_EVENT",
                               idempotency_key="NEW_EVENT:ev_axb:1",
                               related_events=["ev_axb"])
        self.assertEqual(self.store.signals_for_event("ev_a_b"), [])
        self.assertEqual(len(self.store.signals_for_event("ev_axb")), 1)

    def test_22_按主体反查claim级信号(self):
        got = seed_event(self.store)
        eng = sig.SignalEngine(self.store)
        eng.handle(sig.DomainEvent("CLAIM_CREATED", got["claim_id"]))
        rows = self.store.signals_for_subject(got["claim_id"])
        self.assertEqual([r["signal_type"] for r in rows], ["NEW_CLAIM"])

    def test_23_信号字段齐全且幂等键含事实指纹(self):
        got = seed_event(self.store)
        eng = sig.SignalEngine(self.store)
        eng.handle(sig.DomainEvent("EVENT_CREATED", got["event_id"]))
        row = self.store.signals()[0]
        for k in ("signal_id", "signal_type", "idempotency_key", "trigger_reason",
                  "related_events", "evidence_refs", "confidence", "status",
                  "created_at"):
            self.assertTrue(row.get(k) not in (None, ""), f"缺字段 {k}")
        self.assertEqual(row["idempotency_key"].split(":")[0], row["signal_type"])
        # 第三段是事实指纹（sha256 前 16 位）——这就是「版本/快照标识」
        self.assertEqual(len(row["idempotency_key"].split(":")[2]), 16)


class IntegrationTest(StoreCase):
    """B 线接入层：桥接内的信号写入与关闭语义。"""

    def _round(self, **envkw):
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path, **envkw)):
            b = IB.Bridge()
            b.open()
            st = b.record_scan(fixture_event(), fixture_items(),
                               observed_at="2026-11-17T09:00:00+00:00")
            st2 = b.record_claims(st["resolved_event_id"], [fixture_claim()],
                                  fixture_items(),
                                  observed_at="2026-11-17T09:00:00+00:00")
            b.close()
        return st, st2

    def test_24_一轮采集产出真实信号(self):
        st, st2 = self._round()
        self.assertGreaterEqual(st2["signals_created"], 2)
        rows = self.store.signals()
        types = {r["signal_type"] for r in rows}
        self.assertIn("NEW_EVENT", types)
        self.assertIn("NEW_CLAIM", types)
        # 每条信号都必须能指回这个事件
        for r in rows:
            self.assertIn(st["resolved_event_id"], r["related_events"])

    def test_25_接入层不构造预测类触发(self):
        captured = []
        original = sig.SignalEngine.emit_all

        def spy(self, events):
            captured.extend([e.trigger for e in events])
            return original(self, events)

        sig.SignalEngine.emit_all = spy
        try:
            self._round()
        finally:
            sig.SignalEngine.emit_all = original
        self.assertTrue(captured)
        for t in sig.PREDICTION_TRIGGERS:
            self.assertNotIn(t, captured, f"{t} 在 Prediction 未定义时不得构造")

    def test_26_关闭信号子开关不写信号(self):
        with env(FIO_INTEL_BRIDGE_ENABLED="1", FIO_INTEL_CLAIMS_ENABLED="1",
                 FIO_INTEL_ENTITIES_ENABLED="1", FIO_INTEL_SIGNALS_ENABLED="0",
                 FIO_INTEL_DB_PATH=self.db_path):
            b = IB.Bridge()
            b.open()
            st = b.record_scan(fixture_event(), fixture_items(),
                               observed_at="2026-11-17T09:00:00+00:00")
            st2 = b.record_claims(st["resolved_event_id"], [fixture_claim()],
                                  fixture_items(),
                                  observed_at="2026-11-17T09:00:00+00:00")
            b.close()
        self.assertEqual(st2["signals_attempted"], 0)
        self.assertEqual(len(self.store.signals()), 0)

    def test_27_信号写失败不影响事件与Claim(self):
        original = S.IntelStore.emit_signal

        def boom(self, **kw):
            raise RuntimeError("signal write exploded")

        S.IntelStore.emit_signal = boom
        try:
            st, st2 = self._round()
        finally:
            S.IntelStore.emit_signal = original
        self.assertEqual(st["event_created"], True)
        self.assertGreaterEqual(st2["signals_failed"], 1)
        # 事件与 Claim 已完成，信号失败没把它们拖下水
        self.assertEqual(self.store._conn.execute(
            "SELECT COUNT(*) FROM events").fetchone()[0], 1)
        self.assertGreaterEqual(self.store._conn.execute(
            "SELECT COUNT(*) FROM claims").fetchone()[0], 1)

    def test_28_单条信号失败不影响同一轮其他信号(self):
        seed_event(self.store, event_id="ev_ok")
        other = seed_event(self.store, event_id="ev_ok2")
        original = S.IntelStore.emit_signal
        calls = {"n": 0}

        def sometimes(self, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("first one dies")
            return original(self, **kw)

        S.IntelStore.emit_signal = sometimes
        try:
            eng = sig.SignalEngine(self.store)
            eng.emit_all([sig.DomainEvent("EVENT_CREATED", "ev_ok"),
                          sig.DomainEvent("CLAIM_CREATED", other["claim_id"])])
        finally:
            S.IntelStore.emit_signal = original
        # 第一条炸了 → failed=1、errors 有记录；第二条照常发出去
        self.assertEqual(eng.stats["failed"], 1)
        self.assertTrue(eng.errors)
        self.assertEqual(eng.stats["created"], 1)
        self.assertEqual([r["signal_type"] for r in self.store.signals()], ["NEW_CLAIM"])


if __name__ == "__main__":
    unittest.main()
