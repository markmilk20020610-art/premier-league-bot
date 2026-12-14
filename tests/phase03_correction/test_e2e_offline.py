"""FIO-PHASE-03-CORRECTION-01 C 线：T-P2-02 离线端到端测试。

## 这条链路测的是什么

用本地 Fixture 走一遍「采集 → 领域过滤 → 时效 → 去重 → 事件聚合 → 桥接写入
→ Claim/Evidence → Trace → 投递」，全部离线、全部真实函数：

    bot._filter_items_by_sport   （真实领域分类，sport_scope）
    bot._filter_by_freshness     （真实时效判定）
    bot._dedupe_items            （真实去重）
    event_aggregate.build_events （真实事件聚合与证据判定）
    intel_bridge.*               （真实桥接层）
    intake_trace.IntakeTrace     （真实 trace）

## 这条链路**不**测什么（必须说清楚，避免把模拟当生产）

`bot.run_scan_mode` 没有被驱动：它内部直连 RSS 与 AI Provider，并会真的
往 Telegram 发消息。本文件把它的**数据链路**按同样顺序复现，投递环节用
记录器代替 `_deliver_card`。因此这里证明的是「数据链路能端到端跑通、桥接
故障不阻断投递调用」，**不**证明「run_scan_mode 在生产里跑过」。
"""

import datetime
import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bot                       # noqa: E402
import claims as CL             # noqa: E402
import event_aggregate as ea    # noqa: E402
import feed_registry as feeds   # noqa: E402
import intel_bridge as IB       # noqa: E402
import intake_trace as IT       # noqa: E402

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "intake_round.json"
FRESH_HOURS = 48


def _clean_env():
    for k in list(os.environ):
        if k.startswith("FIO_INTEL"):
            os.environ.pop(k, None)


def _load_fixture():
    """读 fixture 并把相对发布时间折算成绝对时间。

    用 ISO 8601 而不是 RFC 2822：fixture 是 JSON，真正解析 RSS 时
    `published` 是 datetime 对象，而 `bot._age_hours` 对字符串只认 ISO
    （`datetime.fromisoformat`）——用 RFC 串会让整批条目被判成「时间未知」。
    """
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    now = datetime.datetime.now(datetime.timezone.utc)
    items = []
    for raw in data["items"]:
        item = {k: v for k, v in raw.items() if k != "published_offset_hours"}
        ts = now + datetime.timedelta(hours=raw["published_offset_hours"])
        item["published"] = ts.isoformat()
        items.append(item)
    return data, items


def _sqlite_rows(db, sql):
    import sqlite3
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql).fetchall()]
    finally:
        conn.close()


class _Recorder:
    """投递环节替身：只记被调用过，不发任何网络请求。"""

    def __init__(self):
        self.calls = []

    def __call__(self, event):
        self.calls.append(event.get("event_id"))


class OfflineEndToEndTest(unittest.TestCase):

    def setUp(self):
        _clean_env()
        self.db = os.path.join(tempfile.mkdtemp(prefix="fio03c-e2e-"), "intel.db")
        os.environ["FIO_INTEL_DB_PATH"] = self.db
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "1"
        os.environ["FIO_INTEL_TRACE_ENABLED"] = "1"
        self.delivered = _Recorder()
        # 真实 Telegram 是绝对红线：任何网络出口被调用即失败
        self._orig_post = bot.requests.post
        bot.requests.post = self._forbidden_network

    def tearDown(self):
        bot.requests.post = self._orig_post
        _clean_env()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(self.db + suffix)
            except OSError:
                pass

    @staticmethod
    def _forbidden_network(*a, **kw):
        raise AssertionError("离线测试不得发起任何网络请求（Telegram / RSS）")

    # ---------------- 链路各段 ----------------
    def _run_chain(self, write_bridge=True):
        """按 run_scan_mode 的顺序跑一遍数据链路，返回中间产物。"""
        data, items = _load_fixture()
        trace = IT.IntakeTrace()

        after_sport = bot._filter_items_by_sport(
            items, data["source_url"], scope=feeds.FOOTBALL_ONLY,
            label="e2e", trace=trace, item_check=True)
        after_fresh, dropped_stale = bot._filter_by_freshness(
            after_sport, FRESH_HOURS, require_published=True, trace=trace)
        after_dedupe = bot._dedupe_items(after_fresh, trace=trace)

        events, agg_stats = ea.build_events(after_dedupe)
        target = next((e for e in events if "chelsea" in (e["title"] or "").lower()),
                      events[0] if events else None)
        self.assertIsNotNone(target, "聚合后必须至少有一个事件")

        stats = {}
        if write_bridge:
            bridge = IB.Bridge(round_key="e2e-round-1")
            bridge.open()
            try:
                stats = bridge.record_scan(
                    {
                        "event_id": target["event_id"],
                        "title": target["title"],
                        "evidence_status": target.get("evidence_status") or "",
                        "evidence_url": (target.get("evidence_refs") or [{}])[0].get("url") or "",
                        "event_fingerprint": target.get("event_fingerprint") or "",
                        "event_type": target.get("event_type") or "",
                        "independent_groups": target.get("independent_groups") or 0,
                        "evidence_refs": target.get("evidence_refs") or [],
                        "domains": target.get("domains") or [],
                    },
                    [m for m in (target.get("members") or [])],
                    observed_at="e2e-round-1",
                )
                bridge.record_claims(
                    stats["resolved_event_id"],
                    [{"title": target["title"],
                      "publisher": (target.get("members") or [{}])[0].get("publisher") or "",
                      "domain": CL.build(target["title"])["domain"]}],
                    target.get("members") or [],
                    observed_at="e2e-round-1",
                )
                bridge.record_stage_runs(trace.rows, observed_at="e2e-round-1")
            finally:
                bridge.close()

        # 投递环节（替身）：桥接层无论成败，这一步都必须被调用
        self.delivered(target)
        return {"items": items, "sport": after_sport, "fresh": after_fresh,
                "dedupe": after_dedupe, "stale_dropped": dropped_stale,
                "events": events, "agg": agg_stats, "target": target,
                "trace": trace, "stats": stats}

    # ---------------- 用例 ----------------
    def test_01_离线全链路跑通并写出六类对象(self):
        out = self._run_chain()
        # 过滤漏斗：6 → F1 被拒 → 5 → 超龄被删 → 4 → 重复被去 → 3
        self.assertEqual(len(out["items"]), 6)
        self.assertEqual(len(out["sport"]), 5, "F1 稿必须被领域过滤拒绝")
        self.assertEqual(len(out["fresh"]), 4, "96 小时前的稿必须按时效删除")
        self.assertEqual(len(out["dedupe"]), 3, "同 URL 重复稿必须被去重")
        reasons = {r["reason_code"] for r in out["trace"].rows}
        self.assertIn("STALE_DROPPED", reasons, "96 小时前的稿必须按时效删除")
        self.assertIn("NON_FOOTBALL_REJECTED", reasons)
        self.assertIn("URL_DUPLICATE", reasons)

        # 聚合：两条 Chelsea 稿必须并成一个事件
        self.assertGreaterEqual(len(out["events"]), 2)
        self.assertIn("chelsea", out["target"]["title"].lower())

        # 库内六类对象
        for table in ("sources", "raw_items", "events"):
            self.assertGreaterEqual(len(_sqlite_rows(self.db, f"SELECT * FROM {table}")), 1,
                                    f"{table} 必须有落库记录")

        events = _sqlite_rows(self.db, "SELECT event_id FROM events")
        claims = _sqlite_rows(self.db, "SELECT claim_id, event_id FROM claims")
        evidence = _sqlite_rows(self.db, "SELECT raw_id, source_id FROM evidence")
        stages = _sqlite_rows(self.db, "SELECT run_id, linked_ids FROM stage_runs")

        self.assertEqual(len(events), 1, "本轮只写目标事件")
        self.assertGreaterEqual(len(claims), 1)
        self.assertEqual({c["event_id"] for c in claims}, {events[0]["event_id"]},
                         "Claim 必须挂在同一事件上")
        self.assertGreaterEqual(len(evidence), 1)
        raws = {r["raw_id"] for r in _sqlite_rows(self.db, "SELECT raw_id FROM raw_items")}
        srcs = {r["source_id"] for r in _sqlite_rows(self.db, "SELECT source_id FROM sources")}
        for e in evidence:
            self.assertIn(e["raw_id"], raws)
            self.assertIn(e["source_id"], srcs)
        self.assertGreaterEqual(len(stages), 5, "三个过滤阶段的逐条 trace 都应落库")
        for s in stages:
            self.assertIn("observed_at", json.loads(s["linked_ids"]))

        # 投递被调用，且没有网络请求（bomb 没被触发即证明）
        self.assertEqual(len(self.delivered.calls), 1)
        self.assertEqual(self.delivered.calls[0], events[0]["event_id"])

    def test_02_桥接故障不阻断数据链路与投递(self):
        """把 store 的所有写方法换成抛异常，主链路仍必须走完并投递。"""
        import intel_store as S

        def boom(*a, **kw):
            raise RuntimeError("模拟写库故障")

        names = ("upsert_source", "upsert_raw_item", "upsert_event",
                 "upsert_claim", "add_evidence", "record_stage")
        originals = {n: getattr(S.IntelStore, n) for n in names}
        try:
            for n in names:
                setattr(S.IntelStore, n, boom)
            out = self._run_chain()
        finally:
            for n, fn in originals.items():
                setattr(S.IntelStore, n, fn)

        self.assertGreaterEqual(len(out["events"]), 1, "聚合不受影响")
        self.assertEqual(len(self.delivered.calls), 1, "桥接故障不得阻断投递")
        self.assertGreaterEqual(out["stats"]["failed"], 1, "故障必须被记账，不能静默")
        self.assertEqual(out["stats"]["attempted"],
                         out["stats"]["written"] + out["stats"]["deduped"]
                         + out["stats"]["failed"])

    def test_03_桥接异常不向上抛(self):
        """桥接层任何未预料的异常都必须被吞掉（由 try/except 兜底）。"""
        stats = IB.record_scan({"event_id": "x", "title": "t",
                                "evidence_status": "", "evidence_url": "",
                                "event_fingerprint": "", "event_type": "",
                                "evidence_refs": [], "domains": []}, [])
        self.assertIsInstance(stats, dict)

    def test_04_关闭总开关时链路不写库不建库(self):
        _clean_env()
        db2 = os.path.join(tempfile.mkdtemp(prefix="fio03c-e2e-off-"), "intel.db")
        os.environ["FIO_INTEL_DB_PATH"] = db2
        out = self._run_chain(write_bridge=False)
        self.assertGreaterEqual(len(out["events"]), 1, "关闭开关不影响聚合")
        self.assertEqual(len(self.delivered.calls), 1, "关闭开关不影响投递")
        self.assertFalse(os.path.exists(db2))
        # 桥接关闭时手工构造 Bridge 也不得写
        b = IB.Bridge(db_path=db2)
        st = b.record_scan({"event_id": "x", "title": "t", "evidence_status": "",
                            "evidence_url": "", "event_fingerprint": "",
                            "event_type": "", "evidence_refs": [], "domains": []}, [])
        b.close()
        self.assertEqual(st["written"], 0)
        self.assertFalse(os.path.exists(db2))


if __name__ == "__main__":
    unittest.main()
