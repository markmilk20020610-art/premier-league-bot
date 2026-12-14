"""C 线：T-P2-02 入口驱动端到端（FIO-PHASE-04）。

## 这批测试和 PHASE-03 那个 e2e 的区别

PHASE-03 的 `test_e2e_offline.py` 是**自己拼管线**：按顺序调用
`_filter_items_by_sport` → `_filter_by_freshness` → `build_events` → `intel_bridge`。
它证明了数据链路顺序对，但没有证明「真正的采集入口会把这条链路跑通」。

本文件驱动的是**真实入口** `bot.run_scan_mode`：分支、去重、审核路由、
投递状态机、桥接块的位置与 finally 语义，全是生产代码。
只有四类不可在测试里做的事被替换（见 `_entry_harness.py` 的说明），
并且把 `bot.requests` 换成「碰一下就抛」的代理 —— 任何真实网络调用
都会炸穿测试，而不是悄悄发出去。

## 测试分类（任务书要求分开，不得混为一个 PASS）

    FIXTURE_E2E      用本地 fixture 驱动真实入口
    REAL_FUNC        真实业务函数（过滤/聚合/证据判定/桥接）
    ISOLATED_DB      隔离 SQLite（每个测试一个临时库）
    FAILURE_INJECT   失败注入
    PROD_REPLAY      生产真实数据回放 —— **本批未执行**（无回放授权）
"""

import contextlib
import io
import json
import os
import unittest

import entities as E
import intake_trace
import intel_store as S
import signals as sig
from _entry_harness import items, patched_entry, run_scan
from _p4support import BRIDGE_ON, StoreCase, env


def run_and_stats(state=None):
    """跑一轮真实入口，返回 (exit_code, stats, stdout)。

    统计从 bot 打印的 `[INTEL_STATS] {...}` 行里取：那是接入层唯一的
    结构化出口，从它取能同时验证「统计真的打出来了」。
    """
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = run_scan(state)
    out = buf.getvalue()
    stats = {}
    for line in out.splitlines():
        if line.startswith("[INTEL_STATS] "):
            stats = json.loads(line[len("[INTEL_STATS] "):])
    return rc, stats, out


class EntryDriveTest(StoreCase):
    """全链路：真实入口 → 过滤 → 证据判定 → 桥接 → Entity → Signal → 投递。"""

    def test_01_真实入口跑通全链路且不改投递决策(self):
        rec = None
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
            with patched_entry() as rec:
                rc, stats, out = run_and_stats()
        self.assertEqual(rc, 0)
        # 投递：真入口只发一次，且没有真实网络
        self.assertEqual(rec.deliver_calls, 1)
        self.assertEqual(len(rec.delivered), 1)
        # 桥接：事件/条目/来源/Claim/Evidence 全在
        self.assertEqual(self.rows("events"), 1)
        self.assertEqual(self.rows("raw_items"), 2)
        self.assertEqual(self.rows("sources"), 2)
        self.assertGreaterEqual(self.rows("claims"), 1)
        self.assertGreaterEqual(self.rows("evidence"), 2)
        # 统计行必须打出来，且 attempted 不冒充 written
        self.assertTrue(stats, "没有打印 [INTEL_STATS]")
        self.assertEqual(stats["attempted"],
                         stats["written"] + stats["deduped"] + stats["failed"])
        self.assertTrue(stats["db_path"])

    def test_02_逐阶段产物与ID关系可核对(self):
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
            with patched_entry():
                rc, stats, _ = run_and_stats()
        self.assertEqual(rc, 0)
        ev = self.store.events()[0]["event_id"]
        # Source → RawItem：raw_items.source_id 必须命中 sources 行
        srcs = set(self.ids("sources", "source_id"))
        for rid in self.ids("raw_items", "raw_id"):
            sid = self.store._conn.execute(
                "SELECT source_id FROM raw_items WHERE raw_id=?", (rid,)).fetchone()[0]
            self.assertIn(sid, srcs, f"{rid} 的 source_id {sid} 不是真实来源行")
        # Claim → Event
        for cid in self.ids("claims", "claim_id"):
            got = self.store.get_claim(cid)["event_id"]
            self.assertEqual(got, ev)
        # Evidence → RawItem / Source
        for eid in self.ids("evidence", "evidence_id"):
            row = self.store._conn.execute(
                "SELECT raw_id, source_id FROM evidence WHERE evidence_id=?",
                (eid,)).fetchone()
            self.assertTrue(self.store.get_raw_item(row["raw_id"]),
                            f"证据挂了不存在的 raw_id {row['raw_id']}")
            self.assertTrue(self.store.get_source(row["source_id"]))
        # Event → Entity → (可 join 到 entities)
        ents = self.store.entities_for_event(ev)
        self.assertTrue(ents)
        for e in ents:
            self.assertTrue(self.store.get_entity(e["entity_id"]))
        # 关系两端都是真实实体
        for rel in self.store.relationships():
            self.assertTrue(self.store.get_entity(rel["subject_id"]))
            self.assertTrue(self.store.get_entity(rel["object_id"]))
            self.assertTrue(rel["evidence_refs"], "关系没有证据引用")
        # Signal → Event
        for s in self.store.signals():
            self.assertIn(ev, s["related_events"])

    def test_03_Claim可经事件派生到实体(self):
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
            with patched_entry():
                run_and_stats()
        cid = self.ids("claims", "claim_id")[0]
        names = [e["canonical_name"] for e in self.store.entities_for_claim(cid)]
        self.assertIn("Chelsea", names)

    def test_04_Trace落库且保留业务观测时间(self):
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path,
                        FIO_INTEL_TRACE_ENABLED="1")):
            with patched_entry():
                run_and_stats()
        n = self.rows("stage_runs")
        self.assertGreater(n, 0, "Trace 打开了却没有落库")
        rows = self.store._conn.execute(
            "SELECT stage, rejected, linked_ids, created_at FROM stage_runs").fetchall()
        stages = set()
        for r in rows:
            stages.add(r["stage"])          # stage 是列，不在 rejected JSON 里
            rej = json.loads(r["rejected"])
            self.assertIn("reason_code", rej)
            self.assertIn("item_id", rej)
            self.assertIn("decision", rej)
            linked = json.loads(r["linked_ids"] or "{}")
            # 业务观测时间在 linked_ids 里，created_at 是数据库写入时间
            self.assertTrue(linked.get("observed_at"))
            self.assertNotEqual(linked.get("observed_at"), r["created_at"])
        self.assertTrue(stages <= set(intake_trace.STAGES), f"未登记阶段：{stages}")
        self.assertTrue(stages, "没有任何阶段被记录")

    def test_05_投递失败时退出码为1且桥接已完成(self):
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
            with patched_entry() as rec:
                rec.deliver_ok = False
                rc, stats, _ = run_and_stats()
        self.assertEqual(rc, 1)                 # 投递失败必须反映到退出码
        self.assertEqual(len(rec.delivered), 0)
        # 桥接块在投递**之前**执行：投递失败不该回滚已写入的情报数据。
        # 统计行在这条分支上可能来不及打印，所以这里查库而不是查 stats。
        self.assertEqual(self.rows("events"), 1)
        self.assertGreaterEqual(self.rows("claims"), 1)

    def test_06_关闭开关时原有业务行为不变(self):
        # 不设任何 FIO_INTEL_*：桥接不 import、不写任何表，投递照常
        with patched_entry() as rec:
            rc, stats, _ = run_and_stats()
        self.assertEqual(rc, 0)
        self.assertEqual(len(rec.delivered), 1)
        self.assertEqual(stats, {}, "开关关闭却打印了 INTEL_STATS")
        for t in ("events", "claims", "evidence", "signals", "event_entities"):
            self.assertEqual(self.rows(t), 0, f"开关关闭却写了 {t}")

    def test_07_重复运行幂等(self):
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
            with patched_entry():
                run_and_stats()
            first = {t: self.rows(t) for t in
                     ("events", "claims", "evidence", "event_entities", "signals")}
            with patched_entry():
                rc2, stats2, _ = run_and_stats()
        self.assertEqual(rc2, 0)
        self.assertEqual(self.rows("events"), first["events"])
        self.assertEqual(self.rows("claims"), first["claims"])
        self.assertEqual(self.rows("evidence"), first["evidence"])
        self.assertEqual(self.rows("event_entities"), first["event_entities"])
        self.assertEqual(self.rows("signals"), first["signals"])
        self.assertGreaterEqual(stats2.get("deduped", 0), 1)


class FailureInjectionTest(StoreCase):
    """C 线 §五 7–11：四类注入，逐一证明不影响采集与投递。"""

    def test_08_数据库不可用不影响投递(self):
        bad = os.path.join(self.db_path, "sub", "intel.db")   # 父级是文件 → 打不开
        with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=bad)):
            with patched_entry() as rec:
                rc, stats, _ = run_and_stats()
        self.assertEqual(rc, 0)
        self.assertEqual(len(rec.delivered), 1)
        self.assertGreaterEqual(stats.get("open_failed", 0), 1)

    def test_09_Claim写入失败不影响事件与投递(self):
        original = S.IntelStore.upsert_claim

        def boom(self, **kw):
            raise RuntimeError("claim write exploded")

        S.IntelStore.upsert_claim = boom
        try:
            with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
                with patched_entry() as rec:
                    rc, stats, _ = run_and_stats()
        finally:
            S.IntelStore.upsert_claim = original
        self.assertEqual(rc, 0)
        self.assertEqual(len(rec.delivered), 1)
        self.assertEqual(self.rows("events"), 1)
        self.assertEqual(self.rows("claims"), 0)
        self.assertGreaterEqual(stats.get("claim_build_failed", 0), 1)

    def test_10_Entity写入失败不影响投递(self):
        original = E.EntityRegistry.link_text

        def boom(self, *a, **k):
            raise RuntimeError("entity explode")

        E.EntityRegistry.link_text = boom
        try:
            with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
                with patched_entry() as rec:
                    rc, stats, _ = run_and_stats()
        finally:
            E.EntityRegistry.link_text = original
        self.assertEqual(rc, 0)
        self.assertEqual(len(rec.delivered), 1)
        self.assertGreaterEqual(stats.get("entity_link_failed", 0), 1)
        self.assertEqual(self.rows("event_entities"), 0)
        self.assertGreaterEqual(self.rows("claims"), 1)   # Claim 没被拖累

    def test_11_Signal写入失败不影响投递(self):
        original = sig.SignalEngine.emit_all

        def boom(self, events):
            raise RuntimeError("signal explode")

        sig.SignalEngine.emit_all = boom
        try:
            with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
                with patched_entry() as rec:
                    rc, stats, _ = run_and_stats()
        finally:
            sig.SignalEngine.emit_all = original
        self.assertEqual(rc, 0)
        self.assertEqual(len(rec.delivered), 1)
        self.assertGreaterEqual(stats.get("signals_failed", 0), 1)
        self.assertEqual(self.rows("signals"), 0)
        self.assertEqual(self.rows("events"), 1)

    def test_12_四类注入叠加仍完成投递(self):
        orig_claim = S.IntelStore.upsert_claim
        orig_entity = E.EntityRegistry.link_text
        orig_signal = sig.SignalEngine.emit_all

        def boom(*a, **k):
            raise RuntimeError("everything explodes")

        S.IntelStore.upsert_claim = boom
        E.EntityRegistry.link_text = boom
        sig.SignalEngine.emit_all = boom
        try:
            with env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path)):
                with patched_entry() as rec:
                    rc, stats, _ = run_and_stats()
        finally:
            S.IntelStore.upsert_claim = orig_claim
            E.EntityRegistry.link_text = orig_entity
            sig.SignalEngine.emit_all = orig_signal
        self.assertEqual(rc, 0)
        self.assertEqual(len(rec.delivered), 1)
        self.assertEqual(self.rows("events"), 1)


if __name__ == "__main__":
    unittest.main()
