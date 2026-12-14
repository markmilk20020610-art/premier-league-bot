"""FIO-PHASE-03-CORRECTION-01 C 线：数据完整性 / 历史留存 / 失败隔离回归。

本文件只新增，不修改任何既有测试与业务源码。25 个用例与任务书 §三 C 线的
25 条场景一一对应（编号见每个用例名）。

三条原则（沿用 phase02/phase03）：
  1. 每个用例独立建临时库，互不污染；
  2. 跨进程用例真的起子进程（开关关闭时「连 import 都不发生」只能这样证明）；
  3. 失败注入必须证明「桥接层失败不改变主流程」。

`tests/phase03_correction/` 故意不放 `__init__.py`：与 `tests/phase03/` 一致，
`python -m unittest discover -s tests` 不会把它算进既有基线（1919 项），
必须显式指定 `-s tests/phase03_correction` 才会执行。
"""

import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import intel_bridge as IB          # noqa: E402
import intel_store as S            # noqa: E402
import intake_trace as IT          # noqa: E402
import claims as CL                # noqa: E402

ROUND_A = "2026-11-17T08:00:00+00:00"
ROUND_B = "2026-11-17T09:00:00+00:00"
OLD_TS = "2020-01-01T00:00:00+00:00"


def _temp_db():
    d = tempfile.mkdtemp(prefix="fio03c-")
    return os.path.join(d, "intel.db")


def _clean_env():
    for k in list(os.environ):
        if k.startswith("FIO_INTEL"):
            os.environ.pop(k, None)


def _rows(db, sql, args=()):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def _count(db, table):
    return _rows(db, f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]


BBC_ITEM = {"title": "Chelsea sack head coach", "link": "https://www.bbc.com/sport/1",
            "desc": "Chelsea have sacked their head coach.", "publisher": "BBC Sport",
            "published": "2026-11-17T07:00:00Z", "content_hash": "h-same"}
SKY_ITEM = {"title": "Chelsea sack head coach", "link": "https://www.skysports.com/f/9",
            "desc": "Chelsea have sacked their head coach.", "publisher": "Sky Sports",
            "published": "2026-11-17T07:10:00Z", "content_hash": "h-same"}
REUTERS_UNRELATED = {"title": "Arsenal sign new striker from Lyon",
                     "link": "https://www.reuters.com/sport/ars",
                     "desc": "Arsenal completed the signing of a striker on Monday.",
                     "publisher": "Reuters", "published": "2026-11-17T07:20:00Z",
                     "content_hash": "h-other"}


def _event(**kw):
    base = {"event_id": "evt_bbc_001", "title": "Chelsea sack head coach",
            "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
            "evidence_url": "https://www.bbc.com/sport/1",
            "event_fingerprint": "fp_chelsea_sack",
            "event_type": "APPOINTMENT", "independent_groups": 2,
            "evidence_refs": [{"url": "https://www.bbc.com/sport/1"}],
            "domains": ["bbc.com", "skysports.com"]}
    base.update(kw)
    return base


class _BridgeCase(unittest.TestCase):
    """公共夹具：三个开关全开 + 独立临时库。"""

    claims_flag = "1"
    trace_flag = "1"

    def setUp(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        os.environ["FIO_INTEL_CLAIMS_ENABLED"] = self.claims_flag
        os.environ["FIO_INTEL_TRACE_ENABLED"] = self.trace_flag
        self.db = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = self.db
        self.b = IB.Bridge(round_key=ROUND_A)
        self.b.open()
        self.assertTrue(self.b.healthy)

    def tearDown(self):
        self.b.close()
        _clean_env()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(self.db + suffix)
            except OSError:
                pass


# ====================================================================
# 1-6：Source / RawItem / Evidence 关联完整性
# ====================================================================
class SourceRawAlignmentTest(_BridgeCase):
    """A1：ID 必须由 store 生成并原样传递，桥接层不得另算一套。"""

    def test_01_source_id_与_rawitem_id_一致(self):
        self.b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        sources = {r["source_id"]: r for r in _rows(self.db, "SELECT * FROM sources")}
        raws = _rows(self.db, "SELECT * FROM raw_items")
        self.assertEqual(len(raws), 1)
        raw = raws[0]
        self.assertIn(raw["source_id"], sources, "raw_items.source_id 必须是真实 sources 行")
        self.assertEqual(sources[raw["source_id"]]["domain"], "bbc.com")
        self.assertTrue(raw["raw_id"].startswith("raw_"))

    def test_02_evidence_使用真实_raw_id(self):
        st = self.b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        self.b.record_claims(st["resolved_event_id"],
                             [{"title": "Chelsea sack head coach", "domain": "bbc.com"}],
                             [BBC_ITEM], observed_at=ROUND_A)
        raws = {r["raw_id"] for r in _rows(self.db, "SELECT raw_id FROM raw_items")}
        evd = _rows(self.db, "SELECT raw_id FROM evidence")
        self.assertTrue(evd)
        for row in evd:
            self.assertIn(row["raw_id"], raws, "evidence.raw_id 必须命中 raw_items 真实行")

    def test_03_evidence_使用真实_source_id(self):
        st = self.b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        self.b.record_claims(st["resolved_event_id"],
                             [{"title": "Chelsea sack head coach", "domain": "bbc.com"}],
                             [BBC_ITEM], observed_at=ROUND_A)
        srcs = {r["source_id"]: r["domain"] for r in _rows(self.db, "SELECT * FROM sources")}
        evd = _rows(self.db, "SELECT source_id, independence_group FROM evidence")
        self.assertTrue(evd)
        for row in evd:
            # 历史缺陷：这里存的是域名 "bbc.com"，不是 "src_xxxx"
            self.assertIn(row["source_id"], srcs)
            self.assertNotEqual(row["source_id"], "bbc.com")
            self.assertEqual(row["independence_group"], "bbc.com")

    def test_04_同内容跨媒体保留不同_rawitem(self):
        self.b.record_scan(_event(), [BBC_ITEM, SKY_ITEM], observed_at=ROUND_A)
        raws = _rows(self.db, "SELECT raw_id, source_id, content_hash FROM raw_items")
        self.assertEqual(len(raws), 2, "同一篇通稿被两家转载 = 两条原始记录，不得折叠")
        self.assertEqual(len({r["source_id"] for r in raws}), 2)
        self.assertEqual(len({r["raw_id"] for r in raws}), 2)
        self.assertEqual({r["content_hash"] for r in raws}, {"h-same"})

    def test_05_同一_claim_可挂多条不同来源_evidence(self):
        st = self.b.record_scan(_event(), [BBC_ITEM, SKY_ITEM], observed_at=ROUND_A)
        self.b.record_claims(st["resolved_event_id"],
                             [{"title": "Chelsea sack head coach", "domain": "bbc.com"}],
                             [BBC_ITEM, SKY_ITEM], observed_at=ROUND_A)
        self.assertEqual(_count(self.db, "claims"), 1)
        evd = _rows(self.db, "SELECT stance, independence_group, raw_id FROM evidence")
        self.assertEqual(len(evd), 2)
        self.assertEqual({e["independence_group"] for e in evd}, {"bbc.com", "skysports.com"})
        self.assertEqual(len({e["raw_id"] for e in evd}), 2)
        for e in evd:
            self.assertIn(e["stance"], ("SUPPORTS", "NEUTRAL"))

    def test_06_不相关_evidence_不得错误挂载(self):
        st = self.b.record_scan(_event(), [BBC_ITEM, REUTERS_UNRELATED], observed_at=ROUND_A)
        stats = self.b.record_claims(
            st["resolved_event_id"],
            [{"title": "Chelsea sack head coach", "domain": "bbc.com"}],
            [BBC_ITEM, REUTERS_UNRELATED], observed_at=ROUND_A)
        evd = _rows(self.db, "SELECT raw_id, independence_group FROM evidence")
        self.assertEqual(len(evd), 1, "无关报道不得作为该主张的证据")
        self.assertEqual(evd[0]["independence_group"], "bbc.com")
        self.assertGreaterEqual(stats["evidence_skipped"], 1)
        self.assertTrue(any(e["kind"] == "EVIDENCE_NO_BASIS" for e in stats["errors"]))


# ====================================================================
# 7-8：Claim 语义
# ====================================================================
class ClaimSemanticsTest(_BridgeCase):

    def test_07_候选与正式_claim_有明确区分(self):
        st = self.b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        self.b.record_claims(
            st["resolved_event_id"],
            [{"title": "Chelsea sack head coach", "domain": "bbc.com"},
             {"claim_text": "Arsenal sign striker from Lyon.",
              "desc": "club statement", "domain": "reuters.com"}],
            [BBC_ITEM], observed_at=ROUND_A)
        rows = {r["claim_type"]: r for r in _rows(self.db, "SELECT * FROM claims")}
        self.assertIn("CLAIM_CANDIDATE", rows, "只给标题时必须落为候选，不得当成既成事实")
        formal = [t for t in rows if t != "CLAIM_CANDIDATE"]
        self.assertTrue(formal, "明确给出主张文本时应落为正式 claim 类型")
        self.assertIn(formal[0], ("FACTUAL", "REPORTED", "SPECULATIVE", "UNVERIFIED_CLAIM"))

    def test_08_缺可靠主张文本不伪造_claim(self):
        st = self.b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        stats = self.b.record_claims(st["resolved_event_id"],
                                     [{"title": "   "}, {"desc": "只有摘要没有标题"}],
                                     [BBC_ITEM], observed_at=ROUND_A)
        self.assertEqual(_count(self.db, "claims"), 0)
        self.assertGreaterEqual(stats["claim_skipped"], 2)
        self.assertTrue(any(e["kind"] == "CLAIM_TEXT_MISSING" for e in stats["errors"]))


# ====================================================================
# 9-11：Event ID 对齐
# ====================================================================
class EventIdAlignmentCorrectionTest(_BridgeCase):

    def test_09_指纹命中后_claim_使用最终_resolved_id(self):
        first = self.b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        # 生产侧给出了不同的 event_id，但指纹相同 → 库内必须复用第一条
        second = self.b.record_scan(
            _event(event_id="evt_sky_002", evidence_url="https://www.skysports.com/f/9"),
            [SKY_ITEM], observed_at=ROUND_B)
        self.assertEqual(second["resolved_event_id"], first["resolved_event_id"])
        self.assertFalse(second["event_created"])
        self.b.record_claims("evt_sky_002",          # 故意传生产 ID
                             [{"title": "Chelsea sack head coach", "domain": "skysports.com"}],
                             [SKY_ITEM], observed_at=ROUND_B)
        claims = _rows(self.db, "SELECT event_id FROM claims")
        self.assertTrue(claims)
        self.assertEqual({c["event_id"] for c in claims}, {first["resolved_event_id"]},
                         "Claim 必须挂在库内最终 event_id 上，不能是已被复用的生产 ID")
        self.assertEqual(_count(self.db, "events"), 1)

    def test_10_指纹不同不得复用事件_id(self):
        self.b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        self.b.record_scan(_event(event_id="evt_other", event_fingerprint="fp_table",
                                  title="Chelsea appoint new head coach"),
                           [dict(SKY_ITEM, title="Chelsea appoint new head coach",
                                 content_hash="h-other2")], observed_at=ROUND_B)
        self.assertEqual(_count(self.db, "events"), 2)

    def test_11_查重失败不得错误合并(self):
        def boom(_fp):
            raise RuntimeError("查重查询失败")
        self.b._store.find_event_by_fingerprint = boom
        st = self.b.record_scan(_event(event_id="evt_keep_me"), [BBC_ITEM], observed_at=ROUND_A)
        self.assertEqual(st["resolved_event_id"], "evt_keep_me")
        self.assertGreaterEqual(st["duplicate_risk"], 1)
        self.assertEqual(_count(self.db, "events"), 1)
        self.assertTrue(any(e["kind"] == "DUPLICATE_RISK" for e in st["errors"]))


# ====================================================================
# 12：批次与幂等
# ====================================================================
class BatchIdempotencyTest(_BridgeCase):

    def test_12_同一轮重试幂等(self):
        for _ in range(3):
            b = IB.Bridge(round_key=ROUND_A)     # 同一轮（同 round_key）
            b.open()
            st = b.record_scan(_event(), [BBC_ITEM, SKY_ITEM], observed_at=ROUND_A)
            b.record_claims(st["resolved_event_id"],
                            [{"title": "Chelsea sack head coach", "domain": "bbc.com"}],
                            [BBC_ITEM], observed_at=ROUND_A)
            b.close()
        self.assertEqual(_count(self.db, "events"), 1)
        self.assertEqual(_count(self.db, "raw_items"), 2)
        self.assertEqual(_count(self.db, "sources"), 2)
        self.assertEqual(_count(self.db, "claims"), 1)
        self.assertEqual(_count(self.db, "evidence"), 1)
        bids = {r["batch_id"] for r in _rows(
            self.db, "SELECT json_extract(payload,'$.batch_id') AS batch_id FROM events")}
        self.assertEqual(len(bids), 1, "同一轮重试应落在同一个 batch_id 下")

    def test_12b_不同轮次_batch_id_不同(self):
        a = IB.Bridge(round_key=ROUND_A).stats["batch_id"]
        b = IB.Bridge(round_key=ROUND_B).stats["batch_id"]
        a_retry = IB.Bridge(round_key=ROUND_A).stats["batch_id"]
        self.assertEqual(a, a_retry)
        self.assertNotEqual(a, b)


# ====================================================================
# 13-15：Trace 历史留存
# ====================================================================
class TraceHistoryTest(_BridgeCase):

    def _trace(self, ts, reason, decision="KEEP", link="https://a.com/1"):
        t = IT.IntakeTrace(now=ts)
        t.record({"link": link, "title": "Arsenal win"}, "DEDUPE", decision, reason)
        return t

    def test_13_不同轮次_trace_不覆盖(self):
        self.b.record_stage_runs(self._trace(ROUND_A, "URL_DUPLICATE", "DROP").rows,
                                 observed_at=ROUND_A)
        self.b.record_stage_runs(self._trace(ROUND_B, "UNIQUE").rows, observed_at=ROUND_B)
        rows = _rows(self.db, "SELECT run_id, rejected FROM stage_runs")
        self.assertEqual(len(rows), 2, "两轮必须是两行，不能 UPSERT 覆盖")
        self.assertEqual(len({r["run_id"] for r in rows}), 2)
        codes = {json.loads(r["rejected"])["reason_code"] for r in rows}
        self.assertEqual(codes, {"URL_DUPLICATE", "UNIQUE"}, "上一轮的拒绝原因必须还在")

    def test_14_同item同stage跨轮次独立保存(self):
        self.b.record_stage_runs(self._trace(ROUND_A, "STALE_DROPPED", "DROP").rows,
                                 observed_at=ROUND_A)
        self.b.record_stage_runs(self._trace(ROUND_B, "UNIQUE").rows, observed_at=ROUND_B)
        rows = _rows(self.db, "SELECT run_id, rejected FROM stage_runs")
        item_ids = {json.loads(r["rejected"])["item_id"] for r in rows}
        self.assertEqual(len(item_ids), 1, "同一条目（item_id 相同）")
        self.assertEqual(len(rows), 2, "但两轮各留一行历史")

    def test_15_observed_at_与_created_at_分别保留(self):
        self.b.record_stage_runs(self._trace(OLD_TS, "UNIQUE").rows, observed_at=OLD_TS)
        row = _rows(self.db, "SELECT linked_ids, created_at FROM stage_runs")[0]
        linked = json.loads(row["linked_ids"])
        self.assertEqual(linked["observed_at"], OLD_TS, "业务观测时间必须原样保留")
        self.assertNotEqual(row["created_at"], OLD_TS, "created_at 是数据库写入时间")
        self.assertTrue(row["created_at"].startswith("20"), row["created_at"])
        self.assertGreater(row["created_at"], OLD_TS)


# ====================================================================
# 16-19：失败隔离
# ====================================================================
class FailureIsolationTest(_BridgeCase):

    def test_16_开关关闭时不_import_桥接也不建库(self):
        db = _temp_db()
        code = (
            "import os, sys, json\n"
            "os.environ.pop('FIO_INTEL_BRIDGE_ENABLED', None)\n"
            f"os.environ['FIO_INTEL_DB_PATH'] = {db!r}\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            "import bot\n"
            "print(json.dumps({'imported': 'intel_bridge' in sys.modules,\n"
            f"                  'db_exists': os.path.exists({db!r})}}))\n"
        )
        out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, env={k: v for k, v in os.environ.items()
                                             if not k.startswith("FIO_INTEL")},
                             cwd=str(ROOT), timeout=180)
        self.assertEqual(out.returncode, 0, out.stderr[-800:])
        payload = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertFalse(payload["imported"], "关闭总开关时不得 import 桥接模块")
        self.assertFalse(payload["db_exists"], "关闭总开关时不得初始化数据库")

    def test_17_单条_evidence_失败不影响其他(self):
        st = self.b.record_scan(_event(), [BBC_ITEM, SKY_ITEM], observed_at=ROUND_A)
        original = self.b._store.add_evidence
        calls = {"n": 0}

        def flaky(*a, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("模拟单条证据写入失败")
            return original(*a, **kw)

        self.b._store.add_evidence = flaky
        stats = self.b.record_claims(
            st["resolved_event_id"],
            [{"title": "Chelsea sack head coach", "domain": "bbc.com"}],
            [BBC_ITEM, SKY_ITEM], observed_at=ROUND_A)
        self.assertEqual(calls["n"], 2, "第二条仍必须尝试")
        self.assertEqual(_count(self.db, "evidence"), 1)
        self.assertGreaterEqual(stats["evidence_write_failed"], 1)
        self.assertEqual(_count(self.db, "claims"), 1, "Claim 不受证据失败影响")

    def test_18_数据库只读时失败不抛(self):
        os.environ["FIO_INTEL_DB_PATH"] = self.db
        self.b.close()
        os.chmod(self.db, 0o444)
        try:
            b = IB.Bridge(round_key=ROUND_A)
            b.open()
            st = b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
            self.assertIsInstance(st, dict)          # 关键：不抛
            self.assertEqual(st["written"] + st["deduped"] + st["failed"], st["attempted"])
            b.close()
        finally:
            os.chmod(self.db, 0o644)

    def test_19_数据库损坏时失败不抛(self):
        bad = _temp_db()
        with open(bad, "wb") as f:
            f.write(b"not a sqlite database at all")
        b = IB.Bridge(db_path=bad, round_key=ROUND_A)
        b.open()
        st = b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        self.assertIsInstance(st, dict)
        self.assertEqual(st["written"], 0)
        self.assertGreaterEqual(st["skipped"] + st["failed"], 1)
        b.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(bad + suffix)
            except OSError:
                pass


# ====================================================================
# 20：预算记账
# ====================================================================
class BudgetTest(_BridgeCase):

    def test_20_预算上限准确记账(self):
        small = IB.Bridge(db_path=self.db, max_writes=2, round_key=ROUND_A)
        small.open()
        try:
            items = [BBC_ITEM, SKY_ITEM, REUTERS_UNRELATED]
            st = small.record_scan(_event(), items, observed_at=ROUND_A)
            self.assertEqual(st["attempted"], 2, "上限 2 → 只尝试 2 次")
            self.assertEqual(st["attempted"],
                             st["written"] + st["deduped"] + st["failed"])
            self.assertGreaterEqual(st["limited"], 1, "剩余条目必须记成 limited，不是 written")
            self.assertEqual(st["written"], 2)
        finally:
            small.close()


# ====================================================================
# 21-24：开关语义
# ====================================================================
class SwitchSemanticsTest(unittest.TestCase):

    def tearDown(self):
        _clean_env()

    def test_21_错误配置值不得打开开关(self):
        for value in ("0", "false", "no", "off", "", "garbage", "2", "  "):
            os.environ["FIO_INTEL_BRIDGE_ENABLED"] = value
            self.assertFalse(IB.bridge_enabled(), repr(value))
            os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
            os.environ["FIO_INTEL_CLAIMS_ENABLED"] = value
            os.environ["FIO_INTEL_TRACE_ENABLED"] = value
            self.assertFalse(IB.claims_enabled(), repr(value))
            self.assertFalse(IB.trace_enabled(), repr(value))

    def test_22_关闭总开关不初始化数据库(self):
        _clean_env()
        db = _temp_db()
        b = IB.Bridge(db_path=db, round_key=ROUND_A)
        st = b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        self.assertFalse(st["enabled"])
        self.assertEqual(st["written"], 0)
        self.assertFalse(os.path.exists(db), "总开关关闭时不得建库")
        self.assertGreaterEqual(st["skipped"], 1)
        b.close()

    def test_23_关闭_claims_子开关不写_claim(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "0"
        db = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = db
        b = IB.Bridge(round_key=ROUND_A); b.open()
        st = b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        stats = b.record_claims(st["resolved_event_id"],
                                [{"title": "Chelsea sack head coach"}],
                                [BBC_ITEM], observed_at=ROUND_A)
        self.assertEqual(_count(db, "claims"), 0)
        # stats 是会话累计值（record_scan 已写过事件与条目），因此只看 skipped
        self.assertGreaterEqual(stats["skipped"], 1)
        self.assertTrue(any(e["kind"] == "CLAIMS_DISABLED" for e in stats["errors"]))
        b.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(db + suffix)
            except OSError:
                pass

    def test_24_关闭_trace_子开关不写_trace(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        os.environ["FIO_INTEL_TRACE_ENABLED"] = "0"
        db = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = db
        b = IB.Bridge(round_key=ROUND_A); b.open()
        t = IT.IntakeTrace(now=ROUND_A)
        t.record({"link": "https://a.com/1", "title": "A"}, "DEDUPE", "KEEP", "UNIQUE")
        stats = b.record_stage_runs(t.rows, observed_at=ROUND_A)
        self.assertEqual(_count(db, "stage_runs"), 0)
        self.assertEqual(stats["written"], 0)
        b.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(db + suffix)
            except OSError:
                pass

    def test_24b_子开关不得绕过总开关(self):
        _clean_env()
        os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "1"     # 子开关开
        os.environ["FIO_INTEL_TRACE_ENABLED"] = "1"
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "0"     # 总开关关
        db = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = db
        b = IB.Bridge(round_key=ROUND_A)
        st = b.record_claims("evt", [{"title": "Chelsea sack head coach"}], [BBC_ITEM])
        t = IT.IntakeTrace(now=ROUND_A)
        t.record({"link": "https://a.com/1", "title": "A"}, "DEDUPE", "KEEP", "UNIQUE")
        b.record_stage_runs(t.rows)
        b.close()
        self.assertEqual(st["written"], 0)
        self.assertFalse(os.path.exists(db))


# ====================================================================
# 25：对账工具只读
# ====================================================================
class ReconcileReadOnlyTest(_BridgeCase):

    def test_25_重复运行对账工具不修改业务数据(self):
        from tools.phase03.reconcile import reconcile
        st = self.b.record_scan(_event(), [BBC_ITEM], observed_at=ROUND_A)
        self.b.record_claims(st["resolved_event_id"],
                             [{"title": "Chelsea sack head coach", "domain": "bbc.com"}],
                             [BBC_ITEM], observed_at=ROUND_A)
        state_path = os.path.join(tempfile.mkdtemp(prefix="fio03c-state-"), "state.json")
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"events": {st["resolved_event_id"]: {"x": 1}}}, f)

        before_counts = {t: _count(self.db, t) for t in
                         ("events", "claims", "evidence", "raw_items", "sources", "stage_runs")}
        with open(state_path, "rb") as f:
            state_before = f.read()

        r1 = reconcile(state_path, self.db)
        r2 = reconcile(state_path, self.db)

        after_counts = {t: _count(self.db, t) for t in before_counts}
        with open(state_path, "rb") as f:
            state_after = f.read()
        self.assertEqual(before_counts, after_counts, "对账不得修改业务数据")
        self.assertEqual(state_before, state_after, "对账不得修改 state.json")
        self.assertEqual(r1, r2)
        self.assertEqual(r1["conclusion"], "ALIGNED")
        self.assertEqual(r1["claim_event_misaligned"], 0)


if __name__ == "__main__":
    unittest.main()
