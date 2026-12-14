"""E 线：Signal 自动触发与预测快照的测试（FIO-PHASE-02 E5）。

## 两条主线

**触发**：9 种领域事件 → 9 种 Signal。关键不是「能发出来」，而是
**重复的同一条事实不能无限发**。生产的实际情况是同一个事件每轮采集都会
被再算一遍：如果 `EVENT_UPDATED` 每轮都发一条 `NEW_EVIDENCE`，
一天 48 轮之后信号流就全是重复项，真正的升级被埋掉。

所以幂等键不是 `(类型, 主体)`，而是 `(类型, 主体, 事实指纹)`：
事实没变就不发，事实变了才发。

**预测**：快照写入后不可覆盖，Outcome 只追加不修改。这两条是回测可信的
前提——快照能改，回测就等于「用今天的知识预测昨天」。

准确率一律给分子分母，不给百分比。
"""

import unittest

import signals as sig
from _support import StoreCase, seed_event

NOW = "2026-11-16T18:40:00+00:00"
LATER = "2026-11-17T18:40:00+00:00"


class TriggerCoverageTest(StoreCase):
    def test_01_九种触发源都登记了(self):
        self.assertEqual(len(sig.TRIGGERS), 9)
        for t in ("SOURCE_NEW_ITEM", "CLAIM_CREATED", "EVIDENCE_UPDATED",
                  "EVENT_CREATED", "EVENT_UPDATED", "IMPORTANCE_ESCALATED",
                  "CONFLICT_DETECTED", "PREDICTION_DUE", "OUTCOME_RECORDED"):
            self.assertIn(t, sig.TRIGGERS)

    def test_02_九种信号类型都登记了(self):
        self.assertEqual(len(sig.SIGNAL_TYPES), 9)

    def test_03_每种触发源都有处理分支(self):
        """登记了却没人处理，等于「信号系统支持」，实际什么都不发。"""
        engine = sig.SignalEngine(self.store)
        for t in sig.TRIGGERS:
            handled = engine.handle(sig.DomainEvent(t, "nonexistent_subject"))
            self.assertEqual(handled, [], f"{t} 对空主体返回了信号")
        # 不能有异常：不存在的对象应当被安静跳过，而不是打断总线
        self.assertEqual(engine.errors, [], f"处理过程报错: {engine.errors}")


class SignalShapeTest(StoreCase):
    """Signal 必须带齐八个字段，缺一个就没法追溯「为什么发这条」。"""

    def setUp(self):
        super().setUp()
        self.got = seed_event(self.store)
        self.engine = sig.SignalEngine(self.store)
        self.engine.handle(sig.DomainEvent("EVENT_CREATED", self.got["event_id"]))
        self.rows = self.store.signals()
        self.assertTrue(self.rows)

    def test_04_信号字段齐全(self):
        need = ("signal_id", "signal_type", "idempotency_key", "trigger_reason",
                "related_events", "evidence_refs", "confidence", "status",
                "created_at")
        for r in self.rows:
            for k in need:
                self.assertIn(k, r, f"Signal 缺字段 {k}")
                self.assertNotIn(r[k], (None, ""), f"{k} 不能为空")

    def test_05_信号能回溯到事件(self):
        for r in self.rows:
            self.assertIn(self.got["event_id"], r["related_events"])

    def test_06_触发原因是人能读懂的一句话(self):
        for r in self.rows:
            self.assertGreaterEqual(len(r["trigger_reason"]), 6)
            self.assertNotIn("None", r["trigger_reason"])


class IdempotencyTest(StoreCase):
    """核心：重复的事实不得重复发信号。"""

    def setUp(self):
        super().setUp()
        self.got = seed_event(self.store)
        self.engine = sig.SignalEngine(self.store)

    def test_07_同一事件重复触发只发一次(self):
        e = sig.DomainEvent("EVENT_CREATED", self.got["event_id"])
        first = self.engine.handle(e)
        second = self.engine.handle(sig.DomainEvent("EVENT_CREATED",
                                                    self.got["event_id"]))
        self.assertTrue(all(s["created"] for s in first))
        self.assertTrue(all(not s["created"] for s in second),
                        "同一事件第二次触发又建了新信号")
        self.assertEqual(len(self.store.signals()), len(first))

    def test_08_连续十轮重复触发信号数不变(self):
        e = sig.DomainEvent("EVENT_CREATED", self.got["event_id"])
        self.engine.handle(e)
        n = len(self.store.signals())
        for _ in range(10):
            self.engine.handle(sig.DomainEvent("EVENT_CREATED",
                                               self.got["event_id"]))
        self.assertEqual(len(self.store.signals()), n, "重复轮次把信号数量放大了")

    def test_09_证据集合不变时证据信号不重发(self):
        claim_id = self.got["claim_ids"][0]
        self.engine.handle(sig.DomainEvent("EVIDENCE_UPDATED", claim_id))
        n = len(self.store.signals("NEW_EVIDENCE"))
        self.assertGreaterEqual(n, 1)
        for _ in range(5):
            self.engine.handle(sig.DomainEvent("EVIDENCE_UPDATED", claim_id))
        self.assertEqual(len(self.store.signals("NEW_EVIDENCE")), n)

    def test_10_证据集合变化时才发新信号(self):
        claim_id = self.got["claim_ids"][0]
        self.engine.handle(sig.DomainEvent("EVIDENCE_UPDATED", claim_id))
        before = len(self.store.signals("NEW_EVIDENCE"))
        src = self.store.upsert_source("sky.com")
        raw = self.store.upsert_raw_item(src, url="https://sky.com/x",
                                         content_hash="sky-1")
        self.store.add_evidence(claim_id, stance="SUPPORTS", raw_id=raw,
                                independence_group="sky.com", quote="确认")
        self.engine.handle(sig.DomainEvent("EVIDENCE_UPDATED", claim_id))
        self.assertEqual(len(self.store.signals("NEW_EVIDENCE")), before + 1)

    def test_11_摘要能说清去重了多少(self):
        e = sig.DomainEvent("EVENT_CREATED", self.got["event_id"])
        self.engine.handle(e)
        self.engine.handle(sig.DomainEvent("EVENT_CREATED", self.got["event_id"]))
        s = self.engine.summary()
        self.assertEqual(s["events_handled"], 2)
        self.assertEqual(s["signals_created"] + s["signals_deduplicated"],
                         s["signals_produced"])
        self.assertGreater(s["signals_deduplicated"], 0)


class TriggerSemanticsTest(StoreCase):
    def setUp(self):
        super().setUp()
        self.got = seed_event(self.store)
        self.engine = sig.SignalEngine(self.store)

    def test_12_单条RSS不产生信号(self):
        """每条 RSS 都发信号会把信号流冲成日志流。"""
        out = self.engine.handle(sig.DomainEvent(
            "SOURCE_NEW_ITEM", "https://bbc.co.uk/x", {"title": "x"}))
        self.assertEqual(out, [])
        self.assertEqual(self.store.signals(), [])

    def test_13_官方口径首报额外产出官方信号(self):
        seed_event(self.store, event_id="ev_off", title="Club statement: ticket prices",
                   claim_keys=["ticketing#GOVERNANCE"], status="OFFICIAL_CONFIRMED")
        out = self.engine.handle(sig.DomainEvent("EVENT_CREATED", "ev_off"))
        types = {s["signal_type"] for s in out}
        self.assertIn("NEW_EVENT", types)
        self.assertIn("OFFICIAL_ANNOUNCEMENT", types)

    def test_14_状态没变的事件更新不发信号(self):
        ev = self.store.get_event(self.got["event_id"])
        out = self.engine.handle(sig.DomainEvent(
            "EVENT_UPDATED", self.got["event_id"],
            {"before": {"evidence_status": ev["evidence_status"],
                        "independent_groups": ev["independent_groups"]}}))
        self.assertEqual(out, [])

    def test_15_证据状态变化时发信号(self):
        out = self.engine.handle(sig.DomainEvent(
            "EVENT_UPDATED", self.got["event_id"],
            {"before": {"evidence_status": "UNVERIFIED",
                        "independent_groups": 1}}))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["signal_type"], "NEW_EVIDENCE")
        row = self.store.signals("NEW_EVIDENCE")[0]
        self.assertIn("UNVERIFIED", row["trigger_reason"])
        self.assertIn("SINGLE_SOURCE", row["trigger_reason"])

    def test_16_重要性只向上才叫升级(self):
        low = self.engine.handle(sig.DomainEvent(
            "IMPORTANCE_ESCALATED", self.got["event_id"],
            {"before": "B", "after": "A"}))
        self.assertEqual(len(low), 1)
        down = self.engine.handle(sig.DomainEvent(
            "IMPORTANCE_ESCALATED", self.got["event_id"],
            {"before": "A", "after": "B"}))
        self.assertEqual(down, [], "降级不是升级，不该发升级信号")

    def test_17_同级重复不发(self):
        out = self.engine.handle(sig.DomainEvent(
            "IMPORTANCE_ESCALATED", self.got["event_id"],
            {"before": "A", "after": "A"}))
        self.assertEqual(out, [])

    def test_18_冲突触发需要两方证据(self):
        claim_id = self.got["claim_ids"][0]
        # 只有支持证据时，即便收到冲突事件也不该发「冲突」信号
        out = self.engine.handle(sig.DomainEvent("CONFLICT_DETECTED", claim_id))
        self.assertEqual(out, [])
        src = self.store.upsert_source("sky.com")
        raw = self.store.upsert_raw_item(src, url="https://sky.com/y",
                                         content_hash="sky-2")
        self.store.add_evidence(claim_id, stance="CONTRADICTS", raw_id=raw,
                                independence_group="sky.com", quote="否认")
        out2 = self.engine.handle(sig.DomainEvent("CONFLICT_DETECTED", claim_id))
        self.assertEqual(len(out2), 1)
        self.assertEqual(out2[0]["signal_type"], "EVIDENCE_CONTRADICTS")


class ErrorIsolationTest(StoreCase):
    def test_19_单条信号失败不中断总线(self):
        got = seed_event(self.store)
        engine = sig.SignalEngine(self.store)
        # 主体 ID 指向不存在的对象：应当安静跳过，不影响后续
        engine.handle(sig.DomainEvent("EVENT_CREATED", "ev_does_not_exist"))
        engine.handle(sig.DomainEvent("EVENT_CREATED", got["event_id"]))
        self.assertTrue(self.store.signals(), "前一条失败把后一条也带崩了")
        self.assertEqual(engine.errors, [])

    def test_20_真异常被记录而不是吞掉(self):
        engine = sig.SignalEngine(self.store)

        class Boom(sig.SignalEngine):
            def _on_event_created(self, e):
                raise RuntimeError("boom")

        b = Boom(self.store)
        b.handle(sig.DomainEvent("EVENT_CREATED", "x"))
        self.assertEqual(len(b.errors), 1)
        self.assertIn("boom", b.errors[0]["error"])


class PredictionTest(StoreCase):
    def setUp(self):
        super().setUp()
        self.book = sig.PredictionBook(self.store)
        self.pid = self.book.open(
            question="阿森纳是否在冬窗签下前锋？",
            forecast="会签下一名前锋",
            probability=0.65,
            snapshot={"event_id": "ev_x", "sources": ["bbc.co.uk"],
                      "article_count": 2, "evidence_status": "SINGLE_SOURCE"},
            assumptions=["冬窗截止前完成"],
            created_at=NOW, deadline=LATER)["prediction_id"]

    def test_21_快照写入后内容可读且带时间锚(self):
        p = self.store.get_prediction(self.pid)
        snap = p["snapshot"]
        self.assertEqual(snap["as_of"], NOW)
        self.assertTrue(snap["immutable"])
        self.assertEqual(snap["article_count"], 2)

    def test_22_快照不可被新内容覆盖(self):
        from intel_store import StoreConflict
        with self.assertRaises(StoreConflict):
            self.book.open(question="阿森纳是否在冬窗签下前锋？",
                           forecast="会签下一名前锋", probability=0.9,
                           snapshot={"article_count": 99},
                           assumptions=[], created_at=NOW, deadline=LATER)
        self.assertEqual(self.store.get_prediction(self.pid)["snapshot"]
                         ["article_count"], 2)

    def test_23_同内容重复开单返回同一条(self):
        again = self.book.open(
            question="阿森纳是否在冬窗签下前锋？", forecast="会签下一名前锋",
            probability=0.65,
            snapshot={"event_id": "ev_x", "sources": ["bbc.co.uk"],
                      "article_count": 2, "evidence_status": "SINGLE_SOURCE"},
            assumptions=["冬窗截止前完成"], created_at=NOW, deadline=LATER)
        self.assertEqual(again["prediction_id"], self.pid)
        self.assertFalse(again["created"])
        self.assertEqual(len(self.store.predictions()), 1)

    def test_24_到期前不出现在待评估列表(self):
        self.assertEqual(self.book.due(now="2026-11-16T20:00:00+00:00"), [])

    def test_25_到期后出现在待评估列表(self):
        self.assertEqual(len(self.book.due(now=LATER)), 1)

    def test_26_Outcome只追加不覆盖(self):
        from intel_store import StoreConflict
        self.book.evaluate(self.pid, outcome="HIT", detail="签约完成")
        with self.assertRaises(StoreConflict):
            self.book.evaluate(self.pid, outcome="MISS", detail="改判")
        outs = self.store.outcomes(self.pid)
        self.assertEqual(len(outs), 1)
        self.assertEqual(outs[0]["outcome"], "HIT")

    def test_27_未到期也能结案但状态会变(self):
        self.book.evaluate(self.pid, outcome="VOID", detail="球员重伤，预测失效")
        self.assertEqual(self.store.get_prediction(self.pid)["evaluation_status"],
                         "EVALUATED")

    def test_28_非法结果码被拒绝(self):
        with self.assertRaises(ValueError):
            self.book.evaluate(self.pid, outcome="MAYBE")

    def test_29_准确率给分子分母(self):
        self.book.evaluate(self.pid, outcome="HIT")
        acc = self.book.accuracy()
        self.assertEqual(acc["predictions"], 1)
        self.assertEqual(acc["evaluated"], 1)
        self.assertEqual(acc["hits"], 1)
        self.assertEqual(acc["hits_over_evaluated"], [1, 1])
        self.assertEqual(acc["pending"], 0)

    def test_30_未评估的不进分母(self):
        self.book.open(question="第二个问题？", forecast="会", probability=0.4,
                       snapshot={"x": 1}, assumptions=[], created_at=NOW,
                       deadline="2026-12-01T00:00:00+00:00")
        self.book.evaluate(self.pid, outcome="MISS")
        acc = self.book.accuracy()
        self.assertEqual(acc["predictions"], 2)
        self.assertEqual(acc["evaluated"], 1)
        self.assertEqual(acc["hits_over_evaluated"], [0, 1],
                         "把未评估的算进分母会让准确率失真")

    def test_31_到期与结案各触发一次信号(self):
        engine = sig.SignalEngine(self.store)
        due = engine.handle(sig.DomainEvent("PREDICTION_DUE", self.pid))
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0]["signal_type"], "PREDICTION_DUE")
        self.book.evaluate(self.pid, outcome="HIT")
        done = engine.handle(sig.DomainEvent("OUTCOME_RECORDED", self.pid,
                                             {"outcome": "HIT"}))
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["signal_type"], "OUTCOME_RECORDED")
        # 已结案的预测不再报到期
        again = engine.handle(sig.DomainEvent("PREDICTION_DUE", self.pid))
        self.assertEqual(again, [])

    def test_32_预测与结果跨进程可读(self):
        import json
        import subprocess
        import sys
        from _support import ROOT
        self.book.evaluate(self.pid, outcome="HIT")
        code = f"""
import sys; sys.dont_write_bytecode=True
sys.path.insert(0, {str(ROOT)!r})
import intel_store as S, json
st = S.IntelStore({self.path!r}, create=False)
print(json.dumps({{"pred": len(st.predictions()), "out": len(st.outcomes())}}))
st.close()
"""
        proc = subprocess.run([sys.executable, "-c", code],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout.strip())
        self.assertEqual(got, {"pred": 1, "out": 1})


if __name__ == "__main__":
    unittest.main(verbosity=2)
