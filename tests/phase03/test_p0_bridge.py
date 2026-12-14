"""FIO-PHASE-03 P0 核心链路 + T-P1-05 的单元测试。

覆盖：
  T-P0-02 桥接层（intel_bridge）：只写不读、默认关闭、失败不抛、单轮上限、去重
  T-P0-04 IntakeTrace 落库：逐条可查、按 reason_code 统计、失败不影响主流程
  T-P0-05 事件 ID 对齐：同指纹复用、不同事件新建、宁可重复不错并
  T-P0-01 Claim/Evidence：Event→Claim→Evidence 追证、稳定 ID、不覆盖历史
  T-P1-05 正文抽取 Shadow：耗时统计、聚合、不改正式输出

三条原则（沿用 phase02）：
  1. 每个用例独立建临时库；
  2. 跨进程用例真的起子进程；
  3. 失败注入必须证明「分析层失败不影响主流程」。
"""

import json
import os
import pathlib
import sqlite3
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


def _temp_db():
    d = tempfile.mkdtemp(prefix="fio03-")
    return os.path.join(d, "intel.db")


def _clean_env():
    for k in list(os.environ):
        if k.startswith("FIO_INTEL"):
            os.environ.pop(k, None)


class EnvGateTest(unittest.TestCase):
    """T-P0-02 §4.1：开关解析的安全布尔语义。"""

    def tearDown(self):
        _clean_env()

    def test_01_默认关闭(self):
        _clean_env()
        self.assertFalse(IB.bridge_enabled())

    def test_02_真值开启(self):
        for v in ("1", "true", "TRUE", "yes", "on"):
            os.environ["FIO_INTEL_BRIDGE_ENABLED"] = v
            self.assertTrue(IB.bridge_enabled(), v)

    def test_03_假值关闭(self):
        for v in ("0", "false", "no", "off", "", "garbage"):
            os.environ["FIO_INTEL_BRIDGE_ENABLED"] = v
            self.assertFalse(IB.bridge_enabled(), repr(v))

    def test_04_缺省与空串关闭(self):
        _clean_env()
        self.assertFalse(IB.bridge_enabled())
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = ""
        self.assertFalse(IB.bridge_enabled())


class BridgeWriteTest(unittest.TestCase):
    """T-P0-02 §4.2：写入对象与统计。"""

    def setUp(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "1"
        os.environ["FIO_INTEL_TRACE_ENABLED"] = "1"
        self.db = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = self.db
        self.b = IB.Bridge()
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

    def _prod_event(self, **kw):
        base = {"event_id": "abc123def456", "title": "Chelsea sack manager",
                "article_title": "Chelsea part ways with Pochettino",
                "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
                "evidence_url": "https://bbc.com/sport/1",
                "event_fingerprint": "fp_test_0001", "event_type": "APPOINTMENT",
                "evidence_refs": [], "domains": ["bbc.com"]}
        base.update(kw)
        return base

    def _items(self):
        return [{"link": "https://bbc.com/sport/1", "title": "Chelsea part ways",
                 "published": "2026-11-16T12:00:00Z", "publisher": "BBC",
                 "desc": "Chelsea part ways with manager"}]

    def test_01_写入事件与条目(self):
        st = self.b.record_scan(self._prod_event(), self._items(),
                                observed_at="2026-11-16T12:00:00Z")
        self.assertGreaterEqual(st["written"], 2)   # event + source + raw
        self.assertEqual(st["failed"], 0)

    def test_02_统计字段齐备(self):
        st = self.b.record_scan(self._prod_event(), self._items())
        for key in ("candidates", "attempted", "written", "failed", "skipped",
                    "deduped", "limited", "errors"):
            self.assertIn(key, st)

    def test_03_幂等_同条目写两次不重复(self):
        self.b.record_scan(self._prod_event(), self._items())
        n1 = self._count("raw_items")
        self.b.record_scan(self._prod_event(), self._items())
        n2 = self._count("raw_items")
        self.assertEqual(n1, n2)

    def test_04_单轮写入上限(self):
        small = IB.Bridge(db_path=self.db, max_writes=2)
        small.open()
        try:
            st = small.record_scan(self._prod_event(), self._items())
            self.assertGreaterEqual(st["limited"] + st["skipped"] + st["failed"] +
                                    st["written"], st["attempted"])
        finally:
            small.close()

    def test_05_打开失败不抛(self):
        # 用「目录」作为 db 路径，sqlite3.connect 会失败（目录不是文件）
        d = tempfile.mkdtemp(prefix="fio03-dir-")
        b = IB.Bridge(db_path=d)
        b.open()
        self.assertFalse(b.healthy)
        st = b.record_scan(self._prod_event(), self._items())
        self.assertEqual(st["written"], 0)
        self.assertGreaterEqual(st["skipped"], 1)
        b.close()

    def _count(self, table):
        c = sqlite3.connect(self.db)
        n = c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        c.close()
        return n


class BridgeFaultInjectionTest(unittest.TestCase):
    """T-P0-02 §4.3 + 门禁 C：写入失败不影响主流程。"""

    def tearDown(self):
        _clean_env()

    def test_01_数据库只读_写失败不抛(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        db = _temp_db()
        # 先建好库再设为只读
        s = S.open_store(db); s.close()
        os.chmod(db, 0o444)
        os.environ["FIO_INTEL_DB_PATH"] = db
        try:
            b = IB.Bridge(); b.open()
            # 只读库上 WAL 也可能失败，open 或写都会兜住
            st = b.record_scan(
                {"event_id": "x", "title": "t", "evidence_status": "", "evidence_url": "u",
                 "event_fingerprint": "f", "event_type": "", "evidence_refs": [], "domains": []},
                [], observed_at="t")
            # 关键：不抛异常即通过
            self.assertIsInstance(st, dict)
            b.close()
        finally:
            os.chmod(db, 0o644)
            for suffix in ("", "-wal", "-shm"):
                try: os.remove(db + suffix)
                except OSError: pass

    def test_02_连接失败不抛(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        d = tempfile.mkdtemp(prefix="fio03-dir-")
        b = IB.Bridge(db_path=d)   # 目录作为 db 路径 → connect 失败
        b.open()
        self.assertFalse(b.healthy)
        # 写操作不抛
        b.record_scan({}, [])
        b.record_stage_runs([])
        b.close()

    def test_03_坏库文件不抛(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        db = _temp_db()
        with open(db, "wb") as f:
            f.write(b"this is not a sqlite file")
        os.environ["FIO_INTEL_DB_PATH"] = db
        try:
            b = IB.Bridge(); b.open()
            # open 可能成功（懒加载），第一条 PRAGMA 才炸，但 Bridge 应兜住
            st = b.record_scan({}, [])
            self.assertIsInstance(st, dict)
            b.close()
        finally:
            for suffix in ("", "-wal", "-shm"):
                try: os.remove(db + suffix)
                except OSError: pass


class EventIdAlignmentTest(unittest.TestCase):
    """T-P0-05 §6.2：事件 ID 与指纹对齐。"""

    def setUp(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        self.db = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = self.db

    def tearDown(self):
        _clean_env()
        for suffix in ("", "-wal", "-shm"):
            try: os.remove(self.db + suffix)
            except OSError: pass

    def _write(self, event_id, fingerprint, title):
        b = IB.Bridge(); b.open()
        st = b.record_scan(
            {"event_id": event_id, "title": title, "evidence_status": "SINGLE_SOURCE",
             "evidence_url": f"https://x.com/{event_id}", "event_fingerprint": fingerprint,
             "event_type": "APPOINTMENT", "evidence_refs": [], "domains": []},
            [], observed_at="2026-11-16T12:00:00Z")
        b.close()
        return st

    def _event_count(self):
        c = sqlite3.connect(self.db)
        n = c.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        c.close()
        return n

    def test_01_同指纹复用不新建(self):
        self._write("id_aaa", "fp_same", "Chelsea sack manager")
        n1 = self._event_count()
        st = self._write("id_bbb", "fp_same", "Chelsea sack manager")
        n2 = self._event_count()
        self.assertEqual(n1, n2)          # 仍 1 条
        self.assertEqual(st["deduped"], 1)

    def test_02_不同指纹新建(self):
        self._write("id_aaa", "fp_a", "Chelsea sack manager")
        self._write("id_bbb", "fp_b", "Chelsea sack manager")
        self.assertEqual(self._event_count(), 2)

    def test_03_无指纹按生产ID直写(self):
        self._write("id_aaa", "", "Chelsea sack manager")
        self._write("id_aaa", "", "Chelsea sack manager")
        # 同 event_id 走 upsert，不重复
        self.assertEqual(self._event_count(), 1)

    def test_04_查重失败退回新建并标记(self):
        # 直接构造一个 open 失败（store=None）的 Bridge，测 _resolve_event_id 降级路径
        b = IB.Bridge(db_path="/nonexistent_xx/no.db")
        b._store = None                    # 模拟 open 失败后的状态
        b._open_error = "simulated"
        eid, created = b._resolve_event_id(event_id="id_x", title="t", url="u", fingerprint="fp")
        self.assertEqual(eid, "id_x")
        self.assertTrue(created)


class ClaimEvidenceTest(unittest.TestCase):
    """T-P0-01 §7：Claim/Evidence 一等对象。"""

    def setUp(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "1"
        self.db = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = self.db
        self.b = IB.Bridge(); self.b.open()

    def tearDown(self):
        self.b.close()
        _clean_env()
        for suffix in ("", "-wal", "-shm"):
            try: os.remove(self.db + suffix)
            except OSError: pass

    def test_01_单条新闻产生claim和evidence(self):
        claims = [{"title": "Chelsea sack manager Pochettino", "publisher": "BBC",
                   "domain": "bbc.com"}]
        records = [{"url": "https://bbc.com/1", "publisher": "BBC",
                    "desc": "Chelsea part ways", "title": "Chelsea part ways"}]
        st = self.b.record_claims("evt_1", claims, records, observed_at="t")
        self.assertGreaterEqual(st["written"], 2)
        c = sqlite3.connect(self.db)
        self.assertGreaterEqual(c.execute("SELECT COUNT(*) FROM claims").fetchone()[0], 1)
        self.assertGreaterEqual(c.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 1)
        c.close()

    def test_02_evidence关联claim外键非空(self):
        claims = [{"title": "Chelsea sack manager", "publisher": "BBC", "domain": "bbc.com"}]
        records = [{"url": "https://bbc.com/1", "publisher": "BBC", "desc": "x", "title": "x"}]
        self.b.record_claims("evt_2", claims, records, observed_at="t")
        c = sqlite3.connect(self.db)
        bad = c.execute("SELECT COUNT(*) FROM evidence WHERE claim_id=''").fetchone()[0]
        c.close()
        self.assertEqual(bad, 0)

    def test_03_幂等_连跑三次行数不变(self):
        claims = [{"title": "Chelsea sack manager", "publisher": "BBC", "domain": "bbc.com"}]
        records = [{"url": "https://bbc.com/1", "publisher": "BBC", "desc": "x", "title": "x"}]
        for _ in range(3):
            self.b.record_claims("evt_3", claims, records, observed_at="t")
        c = sqlite3.connect(self.db)
        n_clm = c.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
        n_evd = c.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
        c.close()
        self.assertEqual(n_clm, 1)      # 幂等：同 claim_key 只一条
        self.assertEqual(n_evd, 1)      # 同 (claim, raw) 只一条

    def test_04_对立表述产生两条claim(self):
        claims = [{"title": "Chelsea sack manager Pochettino", "publisher": "BBC", "domain": "bbc.com"},
                  {"title": "Chelsea deny sacking Pochettino", "publisher": "Sky", "domain": "sky.com"}]
        records = [{"url": "https://bbc.com/1", "publisher": "BBC", "desc": "x", "title": "x"}]
        self.b.record_claims("evt_4", claims, records, observed_at="t")
        c = sqlite3.connect(self.db)
        n = c.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
        c.close()
        self.assertGreaterEqual(n, 2)   # 对立 → 不同 claim_key

    def test_05_claims开关关闭不写(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "0"
        db2 = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = db2
        b = IB.Bridge(); b.open()
        st = b.record_claims("evt", [{"title": "x"}], [], observed_at="t")
        b.close()
        self.assertEqual(st["written"], 0)
        self.assertGreaterEqual(st["skipped"], 1)
        _clean_env()


class TracePersistenceTest(unittest.TestCase):
    """T-P0-04 §五：IntakeTrace 落库。"""

    def setUp(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        os.environ["FIO_INTEL_TRACE_ENABLED"] = "1"
        self.db = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = self.db
        self.b = IB.Bridge(); self.b.open()

    def tearDown(self):
        self.b.close()
        _clean_env()
        for suffix in ("", "-wal", "-shm"):
            try: os.remove(self.db + suffix)
            except OSError: pass

    def _trace(self):
        t = IT.IntakeTrace()
        t.record({"link": "https://a.com/1", "title": "Arsenal win"}, "SPORT_FILTER",
                 "KEEP", "FOOTBALL_ITEM_PASS")
        t.record({"link": "https://a.com/2", "title": "F1"}, "SPORT_FILTER",
                 "DROP", "NON_FOOTBALL_REJECTED")
        t.record({"link": "https://a.com/3", "title": "old"}, "FRESHNESS",
                 "DROP", "STALE_DROPPED")
        return t

    def test_01_逐条落库(self):
        st = self.b.record_stage_runs(self._trace().rows, observed_at="t")
        self.assertEqual(st["written"], 3)

    def test_02_按reason_code可查(self):
        self.b.record_stage_runs(self._trace().rows, observed_at="t")
        c = sqlite3.connect(self.db)
        rows = c.execute("SELECT rejected FROM stage_runs").fetchall()
        c.close()
        rejects = [json.loads(r[0]) for r in rows]
        by = {}
        for r in rejects:
            by[r["reason_code"]] = by.get(r["reason_code"], 0) + 1
        self.assertEqual(by.get("NON_FOOTBALL_REJECTED"), 1)
        self.assertEqual(by.get("STALE_DROPPED"), 1)

    def test_03_区分来源级与单条过滤(self):
        # reason_code 的类别（BUSINESS_REJECT/TECHNICAL 等）保留在 rejected 里
        self.b.record_stage_runs(self._trace().rows, observed_at="t")
        c = sqlite3.connect(self.db)
        rows = c.execute("SELECT rejected FROM stage_runs").fetchall()
        c.close()
        cats = {json.loads(r[0])["category"] for r in rows}
        self.assertIn("BUSINESS_REJECT", cats)

    def test_04_不存完整正文(self):
        t = IT.IntakeTrace()
        long_body = "x" * 5000
        t.record({"link": "https://a.com/1", "title": "t"}, "BODY_EXTRACTION",
                 "KEEP", "BODY_EXTRACTED", {"body": long_body})
        self.b.record_stage_runs(t.rows, observed_at="t")
        c = sqlite3.connect(self.db)
        rows = c.execute("SELECT linked_ids, rejected FROM stage_runs").fetchall()
        c.close()
        for r in rows:
            blob = json.dumps(r)
            self.assertNotIn("xxxxx", blob)   # 长正文没进库

    def test_05_trace开关关闭不写(self):
        _clean_env()
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
        os.environ["FIO_INTEL_TRACE_ENABLED"] = "0"
        db2 = _temp_db()
        os.environ["FIO_INTEL_DB_PATH"] = db2
        b = IB.Bridge(); b.open()
        st = b.record_stage_runs(self._trace().rows, observed_at="t")
        b.close()
        self.assertEqual(st["written"], 0)
        _clean_env()


class ShadowMeasurementTest(unittest.TestCase):
    """T-P1-05 §八：正文抽取 Shadow 测量。"""

    def test_01_elapsed_ms字段存在(self):
        import body_pipeline as bp
        html = b"<html><head><title>T</title></head><body><article><h1>Chelsea sack</h1><p>" + b"x" * 600 + b"</p></article></body></html>"
        items = [{"link": "https://bbc.com/1", "title": "Chelsea sack manager",
                  "desc": "x", "published": "2026-11-16T12:00:00Z"}]
        def fetcher(url):
            return html, "text/html", "utf-8", 200
        items2, report = bp.attach_bodies(items, fetcher=fetcher, enabled=True)
        self.assertIn("elapsed_ms", items2[0]["body"])

    def test_02_聚合函数产出分位与成功率(self):
        import body_pipeline as bp
        report = {
            "attempted": 3, "success": 2, "partial": 0, "failed": 1, "skipped": 0,
            "items": [
                {"status": bp.STATUS_SUCCESS, "elapsed_ms": 100, "char_count": 800, "reason_codes": []},
                {"status": bp.STATUS_SUCCESS, "elapsed_ms": 300, "char_count": 900, "reason_codes": []},
                {"status": bp.STATUS_FAILED, "elapsed_ms": 999, "char_count": 0, "reason_codes": ["FETCH_ERROR"]},
            ],
        }
        agg = bp.aggregate_shadow(report)
        self.assertEqual(agg["attempted"], 3)
        self.assertEqual(agg["success"], 2)
        self.assertAlmostEqual(agg["success_rate"], 2 / 3, places=3)
        self.assertEqual(agg["p50_ms"], 200)   # 成功条目的中位
        self.assertIn("FETCH_ERROR", agg["observation_counts"])

    def test_03_默认关闭不改变输出(self):
        import body_pipeline as bp
        items = [{"link": "https://bbc.com/1", "title": "Chelsea sack",
                  "desc": "x", "published": "2026-11-16T12:00:00Z"}]
        items2, report = bp.attach_bodies(items, enabled=False)
        # 关闭时每条标 SKIPPED，且没有触发网络
        self.assertEqual(items2[0]["body"]["status"], bp.STATUS_SKIPPED)
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(report["attempted"], 0)


if __name__ == "__main__":
    unittest.main()
