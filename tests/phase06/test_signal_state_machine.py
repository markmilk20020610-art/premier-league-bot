"""FIO-PHASE-06 A 线｜Signal 状态机与失败恢复（FIO-P6-A-SIGNAL-STATE-01）。

分三段：
  StateMachineTest    01–05 状态机定义自洽性 + 现状「根本没有状态机」的实证
  PatchedBehaviorTest 06–14 P6-01 应用后的真实形态（06 为 PHASE-06 留证版本）
  ReferenceEngineTest 15–24 参考实现（_refimpl.DeferredSignalEngine）逐条满足 10 项要求

第三段是本线的价值所在：它证明这套设计**能落地、能验收**，
而不是又一份画在图上的状态表。

【PHASE-07 变更留痕】P6-01 已获授权并在开发仓实际应用（signals.py 473→481）。
第二段原先断言的是「P5-06 未修时的丑陋事实」：第 1 条已落库却从返回值里消失、
handled 记 0 条、summary 与库行数对不上。补丁把这些断言全部推翻——这正是补丁的目的。
因此 07/09/13 三条改为断言**修好之后**的行为；未修版的原始断言与失败输出
保留在 PHASE-06 的 logs/phase06_tests.log 与 LINE_A_SIGNAL_STATE_MACHINE.txt，
不删除、不改写，作为「补丁确实改变了行为」的证据。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _support as P
import _refimpl as R
import signals as sig_mod

REPO = P._REPO


class SignalFixture(P.TempCase):
    """建一条事件 + 一条主张 + 两条立场相反的证据。

    为什么用「支持 + 反驳」两条：它让 `_on_evidence_updated` 一次产出
    **两个**信号（NEW_EVIDENCE + EVIDENCE_CONTRADICTS），
    正是「第 1 条成功、第 2 条失败」需要的场景。
    """

    def seed(self, event_id="evt_a", claim_key="ck_a"):
        self.store.upsert_event(
            event_id=event_id, title="Chelsea sack Enzo Maresca",
            event_type="SACKING", evidence_status="MULTIPLE_INDEPENDENT_SOURCES",
            evidence_refs=[{"url": "https://www.bbc.co.uk/sport/football/1"}])
        cid = self.store.upsert_claim(
            claim_key=claim_key, claim_text="Chelsea have sacked Enzo Maresca",
            claim_type="EVENT_FACT", predicate="SACKS", event_id=event_id,
            claim_status="CONFLICTING")
        self.store.add_evidence(cid, stance="SUPPORTS", raw_id="raw_a",
                                independence_group="bbc.co.uk", quote="sacked")
        self.store.add_evidence(cid, stance="CONTRADICTS", raw_id="raw_b",
                                independence_group="thesun.co.uk",
                                quote="Chelsea deny the sacking")
        return event_id, cid


class StateMachineTest(SignalFixture):
    """01–05：设计自洽性 + 现状实证。"""

    def test_01_状态表自洽(self):
        problems = R.assert_machine_consistent()
        self.assertEqual(problems, [], "状态机定义存在不自洽：%s" % problems)

    def test_02_八个候选状态全部登记(self):
        self.assertEqual(len(R.STATES), 8)
        self.assertEqual(set(R.STATES), set(R.TRANSITIONS.keys()))

    def test_03_RESOLVED为严格终态(self):
        self.assertEqual(R.TRANSITIONS["RESOLVED"], set())
        self.assertTrue(R.is_terminal("RESOLVED"))
        # 其余状态都不是终态：允许后续事件继续推进
        for s in ("ACTIVE", "UPDATED", "SUPPRESSED", "EXPIRED", "FAILED"):
            self.assertFalse(R.is_terminal(s), s)

    def test_04_三个状态允许重新激活(self):
        self.assertEqual(set(R.REACTIVATABLE), {"SUPPRESSED", "EXPIRED", "FAILED"})
        for s in R.REACTIVATABLE:
            self.assertTrue(R.can_transition(s, "PENDING"), s)
        # ACTIVE 不能回到 PENDING——已对下游可见的信号不允许「假装没发生」
        self.assertFalse(R.can_transition("ACTIVE", "PENDING"))
        # 未知状态一律拒绝，不猜
        self.assertFalse(R.can_transition("WHATEVER", "ACTIVE"))
        self.assertFalse(R.can_transition("ACTIVE", "WHATEVER"))

    def test_05_现状库里只有一种状态且无任何转移路径(self):
        """这条是**现状留证**，不是期望行为。

        signals 表有 status 列（DEFAULT 'OPEN'），但：
          · emit_signal 的 status 参数在全部调用点都没被传过；
          · 整个仓库没有任何 `UPDATE signals` 语句。
        所以「状态」目前是一个**只写一次的常量**，不是状态机。
        """
        _, cid = self.seed()
        eng = sig_mod.SignalEngine(self.store)
        eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        # 库内取值只有 OPEN
        rows = self.all("SELECT DISTINCT status FROM signals")
        self.assertEqual([r["status"] for r in rows], ["OPEN"],
                         "signals.status 出现了 OPEN 以外的取值，说明状态机已存在，需更新本报告")
        # 静态证明：没有任何代码能把 OPEN 改掉
        hits = []
        for fn in ("signals.py", "intel_store.py", "intel_bridge.py"):
            with open(os.path.join(REPO, fn), encoding="utf-8") as f:
                src = f.read().upper()
            if "UPDATE SIGNALS" in src:
                hits.append(fn)
        self.assertEqual(hits, [], "发现 UPDATE signals，状态机已落地，需更新本报告")


class PatchedBehaviorTest(SignalFixture):
    """06–14：P6-01 应用之后的行为。

    PHASE-06 时这一段叫 CurrentBehaviorTest，断言的是「P5-06 未修」的丑陋事实。
    P6-01 应用后，07/09/13 三条被有意改写为断言修复后的结果（见文件头变更留痕）。
    其余各条（08/10/11/12/14）在当时就不依赖「返回值为空」，原样保留未动。
    """

    def _engine_with_second_write_failing(self):
        eng = sig_mod.SignalEngine(self.store)
        # 让第 2 次 emit_signal 抛错：第 1 条（NEW_EVIDENCE）成功落库
        return eng, P.break_method(self.store, "emit_signal", fail_on=(2,))

    def test_06_同一事件生成多个信号(self):
        _, cid = self.seed()
        eng = sig_mod.SignalEngine(self.store)
        out = eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        types = sorted(s["signal_type"] for s in out)
        self.assertEqual(types, ["EVIDENCE_CONTRADICTS", "NEW_EVIDENCE"])
        self.assertEqual(self.count("signals"), 2)

    def test_07_第一条成功必须留在返回值里(self):
        _, cid = self.seed()
        eng = sig_mod.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)) as st:
            out = eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(st["raised"], [2])
        # 库里确实有第 1 条
        self.assertEqual(self.count("signals"), 1)
        row = self.one("SELECT * FROM signals")
        self.assertEqual(row["signal_type"], "NEW_EVIDENCE")
        # P6-01 之后：调用方拿到的就是那条已落库的记录，两边对得上
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["signal_type"], "NEW_EVIDENCE")
        self.assertEqual(out[0]["signal_id"], row["signal_id"])
        self.assertEqual(len(eng.handled[-1]["signals"]), 1)

    def test_08_现状失败计数正确(self):
        _, cid = self.seed()
        eng = sig_mod.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(eng.stats["failed"], 1)
        self.assertEqual(eng.stats["created"], 1)
        self.assertEqual(len(eng.errors), 1)
        self.assertIn("injected failure", eng.errors[0]["error"])

    def test_09_兄弟事件不受影响(self):
        """一条事件失败不阻断后续事件（总线级隔离仍然有效）。"""
        ev1, cid = self.seed()
        self.store.upsert_event(event_id="evt_b", title="Second event",
                                evidence_status="OFFICIAL_CONFIRMED")
        eng = sig_mod.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            out1 = eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
            out2 = eng.handle(sig_mod.DomainEvent("EVENT_CREATED", "evt_b"))
        self.assertEqual(len(out1), 1, "第 1 条成功信号不应因兄弟失败而消失")
        # 第二条事件照常产出（NEW_EVENT + OFFICIAL_ANNOUNCEMENT）
        self.assertEqual(len(out2), 2)
        self.assertEqual(eng.stats["failed"], 1)

    def test_10_重试不重复创建已成功信号(self):
        _, cid = self.seed()
        eng = sig_mod.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(self.count("signals"), 1)
        # 重跑：第 1 条命中幂等键，第 2 条这次成功
        eng2 = sig_mod.SignalEngine(self.store)
        out = eng2.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(len(out), 2)
        self.assertFalse(out[0]["created"], "重跑不应重复创建 NEW_EVIDENCE")
        self.assertTrue(out[1]["created"])
        self.assertEqual(self.count("signals"), 2)
        self.assertEqual(eng2.stats["deduplicated"], 1)

    def test_11_事实变化不覆盖历史行(self):
        """同一主张新增一条证据 → 新幂等键 → 新行；旧行原样保留。"""
        _, cid = self.seed()
        eng = sig_mod.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        before = self.one("SELECT * FROM signals WHERE signal_type='NEW_EVIDENCE'")
        # 新增第三条证据（NEUTRAL）→ 事实集合变了
        self.store.add_evidence(cid, stance="NEUTRAL", raw_id="raw_c",
                                independence_group="skysports.com", quote="no comment")
        eng2 = sig_mod.SignalEngine(self.store)
        eng2.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        rows = self.all("SELECT * FROM signals WHERE signal_type='NEW_EVIDENCE' "
                        "ORDER BY created_at")
        self.assertEqual(len(rows), 2, "事实变化应新增一行，而不是覆盖旧行")
        self.assertEqual(rows[0]["signal_id"], before["signal_id"])
        self.assertEqual(rows[0]["trigger_reason"], before["trigger_reason"])
        self.assertEqual(rows[0]["evidence_refs"], before["evidence_refs"])
        # 但两行之间**没有任何指针**——旧行永远停在 OPEN，无法标成「已被取代」
        self.assertEqual(rows[0]["status"], "OPEN")
        self.assertNotIn("superseded_by", rows[0])

    def test_12_部分失败后重跑结果可重复(self):
        _, cid = self.seed()
        for _ in range(2):
            eng = sig_mod.SignalEngine(self.store)
            with P.break_method(self.store, "emit_signal", fail_on=(2,)):
                eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        # 两轮注入后，库里仍只有第 1 条成功的那一行
        self.assertEqual(self.count("signals"), 1)
        types = [r["signal_type"] for r in self.all("SELECT signal_type FROM signals")]
        self.assertEqual(types, ["NEW_EVIDENCE"])

    def test_13_库行数与返回统计一致(self):
        """P5-06 的第二半，P6-01 之后：created=1 ↔ 返回 1 条 ↔ summary 1 条 ↔ 库 1 行。"""
        _, cid = self.seed()
        eng = sig_mod.SignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            out = eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        summary = eng.summary()
        self.assertEqual(summary["control"]["created"], 1)
        self.assertEqual(len(out), 1)
        self.assertEqual(summary["signals_produced"], 1)
        # 四个口径必须一致：库行数 == 返回条数 == summary 产出数 == created
        self.assertEqual(self.count("signals"), summary["signals_produced"])
        self.assertEqual(self.count("signals"), len(out))
        self.assertEqual(self.count("signals"), summary["control"]["created"])
        # 失败那一条既不在库里，也不在返回值里，但必须有据可查
        self.assertEqual(summary["control"]["failed"], 1)
        self.assertEqual(len(eng.errors), 1)

    def test_14_emit_signal的status参数从未被调用方传入(self):
        with open(os.path.join(REPO, "signals.py"), encoding="utf-8") as f:
            src = f.read()
        with open(os.path.join(REPO, "intel_store.py"), encoding="utf-8") as f:
            store_src = f.read()
        self.assertIn("def emit_signal", store_src)
        # 引擎侧调用点没有 status= 关键字
        call = src[src.index("self.store.emit_signal("):]
        call = call[:call.index(")") + 1]
        self.assertNotIn("status=", call)


class ReferenceEngineTest(SignalFixture):
    """15–24：参考实现逐条满足 10 项要求。"""

    def test_15_要求4_第一条成功出现在返回值里(self):
        _, cid = self.seed()
        eng = R.DeferredSignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            out = eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(len(out), 1, "第 1 条成功信号必须出现在返回值里")
        self.assertEqual(out[0]["signal_type"], "NEW_EVIDENCE")
        self.assertTrue(out[0]["created"])

    def test_16_要求2_失败项被准确记录(self):
        _, cid = self.seed()
        eng = R.DeferredSignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(eng.stats["failed"], 1)
        self.assertEqual(eng.stats["commit_failed"], 1)
        self.assertEqual(len(eng.errors), 1)
        err = eng.errors[0]
        self.assertEqual(err["stage"], "COMMIT")
        self.assertEqual(err["signal_type"], "EVIDENCE_CONTRADICTS")
        self.assertIn("injected failure", err["error"])

    def test_17_要求3_第三条继续执行(self):
        """三个 DomainEvent 共用一次注入：第 2 次写失败，第 3 次照常。"""
        ev1, cid = self.seed()
        self.store.upsert_event(event_id="evt_b", title="Second event",
                                evidence_status="OFFICIAL_CONFIRMED")
        eng = R.DeferredSignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            out1 = eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
            out2 = eng.handle(sig_mod.DomainEvent("EVENT_CREATED", "evt_b"))
        self.assertEqual(len(out1), 1)          # 第 1 条成功
        self.assertEqual(len(out2), 2)          # 第 3 条及以后继续
        self.assertEqual(eng.stats["failed"], 1)

    def test_18_要求10_库行数与返回条数一致(self):
        _, cid = self.seed()
        eng = R.DeferredSignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            out = eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(self.count("signals"), len(out))
        self.assertEqual(self.count("signals"), 1)
        rec = eng.reconcile()
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["engine_active_this_round"], 1)

    def test_19_收集阶段抛错时已入队的仍提交(self):
        """COLLECT 阶段失败（第 2 条判定就炸）时，第 1 条判定结果不许被丢弃。"""
        _, cid = self.seed()
        eng = R.DeferredSignalEngine(self.store)
        # 让 evidence_for_claim 在收集阶段第 2 次调用抛错 —— 这里改用更直接的方式：
        # 让 _new 在第 2 次调用时抛错（模拟判定阶段异常）
        orig_new = eng._new
        calls = {"n": 0}

        def flaky_new(*a, **k):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("collect failure #2")
            return orig_new(*a, **k)

        eng._new = flaky_new
        out = eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(calls["n"], 2)
        self.assertEqual(len(out), 1, "第 1 条已判定，必须提交，不能随整体失败一起丢")
        self.assertEqual(self.count("signals"), 1)
        self.assertEqual(eng.errors[0]["stage"], "COLLECT")

    def test_20_参考实现重试幂等(self):
        _, cid = self.seed()
        eng = R.DeferredSignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        eng2 = R.DeferredSignalEngine(self.store)
        out = eng2.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(len(out), 2)
        self.assertFalse(out[0]["created"])
        self.assertTrue(out[1]["created"])
        self.assertEqual(self.count("signals"), 2)

    def test_21_draft状态逐条可查(self):
        _, cid = self.seed()
        eng = R.DeferredSignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        states = [d["state"] for d in eng.drafts]
        self.assertEqual(states, ["ACTIVE", "FAILED"])
        self.assertEqual(eng.drafts[0]["signal_type"], "NEW_EVIDENCE")
        self.assertEqual(eng.drafts[1]["signal_type"], "EVIDENCE_CONTRADICTS")
        self.assertIn("signal_id", eng.drafts[0])
        self.assertIn("error", eng.drafts[1])

    def test_22_冷却命中记SUPPRESSED不计failed(self):
        _, cid = self.seed()
        eng = R.DeferredSignalEngine(self.store)
        eng.cooldown_hours = 24
        eng.cooldown_types = ("NEW_EVIDENCE",)
        # 第一轮正常写入
        eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        # 第二轮：换事实（避免幂等），但同类型同主体 → 冷却命中
        self.store.add_evidence(cid, stance="NEUTRAL", raw_id="raw_c",
                                independence_group="skysports.com", quote="x")
        eng2 = R.DeferredSignalEngine(self.store)
        eng2.cooldown_hours = 24
        eng2.cooldown_types = ("NEW_EVIDENCE",)
        eng2.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertGreaterEqual(eng2.stats["cooled"], 1)
        self.assertEqual(eng2.stats["failed"], 0)
        suppressed = [d for d in eng2.drafts if d["state"] == "SUPPRESSED"]
        self.assertTrue(suppressed, "冷却命中的 draft 应记为 SUPPRESSED")

    def test_23_收集数与尝试数是两个分母(self):
        _, cid = self.seed()
        eng = R.DeferredSignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        self.assertEqual(eng.stats["collected"], 2)
        self.assertEqual(eng.stats["attempted"], 2)
        self.assertEqual(eng.stats["created"], 1)
        self.assertEqual(eng.stats["failed"], 1)
        # 恒等式：attempted = created + deduplicated + failed
        self.assertEqual(eng.stats["attempted"],
                         eng.stats["created"] + eng.stats["deduplicated"]
                         + eng.stats["failed"])

    def test_24_状态机与实现对齐(self):
        """draft 用到的三个状态必须都在状态表里，且转移合法。"""
        _, cid = self.seed()
        eng = R.DeferredSignalEngine(self.store)
        with P.break_method(self.store, "emit_signal", fail_on=(2,)):
            eng.handle(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
        for d in eng.drafts:
            self.assertIn(d["state"], R.STATES)
        # DETECTED 是所有 draft 的起点，且 DETECTED 之后只有 PENDING 能到 ACTIVE
        self.assertIn("ACTIVE", R.TRANSITIONS["PENDING"])
        self.assertIn("FAILED", R.TRANSITIONS["PENDING"])
        # 实现在失败后允许重试：FAILED → PENDING 必须成立
        self.assertTrue(R.can_transition("FAILED", "PENDING"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
