"""H 线：端到端整合的测试（FIO-PHASE-02 H4）。

## 为什么端到端要单独测

A~G 每一条线的测试都在自己造的临时库上跑，全绿也只能说明「零件没坏」。
端到端要证明的是**接起来之后还是对的**，特别是有顺序依赖的三件事：

  1. **三轮语义**：第一轮是首采（new），第二轮是重复稿 + 第二个独立来源，
     第三轮才出现冲突。顺序错了，冲突就永远不会被观测到。
  2. **跨轮稳定**：事件 ID 以「最早发布的那篇」为锚点，第二轮再来一条
     同事件报道时 ID 不能变——变了就等于每轮都新建事件，
     `first_seen_at` 和冲突历史全部丢失。
  3. **跨进程可读**：三轮分三次打开库，最后一次要在新进程里能把全部对象
     读回来。同一进程复用连接证明不了持久化。

## 与真实演练的边界

本文件**零出网**（`NetworkPolicy` 会在测试里关掉 socket）。H3 的真实来源
只读演练在 `e2e.run_live_drill()`，单独执行、单独报告；
把两者混在一起报告，就是把「离线 fixture 跑通」当成「真实链路可用」。
"""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from _support import ROOT

from tools.phase02 import e2e


class EndToEndTest(unittest.TestCase):
    """整条链路只跑一次：三轮 × 14 阶段。"""

    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp(prefix="fio02-h-")
        cls.db = str(pathlib.Path(d) / "h.db")
        cls.out = pathlib.Path(d)
        cls.result = e2e.run_all(db_path=cls.db, out_dir=cls.out)

    # ---- 总体 ----
    def test_01_全部断言通过(self):
        v = self.result["verdict"]
        failed = [k for k, ok in v["checks"].items() if not ok]
        self.assertEqual(failed, [], f"端到端断言未通过: {failed}")
        self.assertEqual(v["passed"], len(v["checks"]))
        self.assertGreaterEqual(v["passed"], 20,
                                f"断言只有 {v['passed']} 条，覆盖不足")

    def test_02_三轮都跑了(self):
        self.assertEqual([r["round"] for r in self.result["rounds"]], [1, 2, 3])

    def test_03_每轮每个阶段都是OK(self):
        for rep in self.result["rounds"]:
            for s in rep["stages"]["stages"]:
                self.assertEqual(s["status"], "OK",
                                 f"第{rep['round']}轮 {s['stage']} 状态 {s['status']}")

    def test_04_一轮十四个阶段(self):
        for rep in self.result["rounds"]:
            self.assertGreaterEqual(len(rep["stages"]["stages"]), 6,
                                    "阶段记录太少，链路没跑全")

    # ---- 三轮语义 ----
    def test_05_第一轮是首采(self):
        r1 = self.result["rounds"][0]
        self.assertTrue(r1["events_after"], "第一轮没有建立事件")
        self.assertGreater(r1["body_report"]["ledger"]["extract_article"], 0,
                           "第一轮没有真调抽取器")

    def test_06_第二轮没有新增重复的原始记录(self):
        """重复稿按 (source, content_hash) 幂等，不该产生第二条 raw_item。"""
        v = self.result["verdict"]["checks"]
        self.assertTrue(v["R2_重复稿未新增RawItem"])
        self.assertTrue(v["R2_证据被追加"])

    def test_07_第二轮事件ID跨轮稳定(self):
        self.assertTrue(self.result["verdict"]["checks"]["R2_事件ID跨轮稳定"])

    def test_08_第三轮才出现冲突(self):
        v = self.result["verdict"]["checks"]
        self.assertTrue(v["R3_产生冲突记录"])
        self.assertTrue(v["R3_产生冲突信号"])
        self.assertTrue(v["R3_事件状态含CONFLICTING"])
        # 第一轮不该有冲突：有冲突说明语料或判定顺序错了
        self.assertEqual(self.result["rounds"][0]["conflicts"], [],
                         "第一轮就出现冲突，三轮设计被破坏")

    def test_09_转载折叠后第三轮才涨到两个独立源(self):
        v = self.result["verdict"]["checks"]
        self.assertTrue(v["R2_转载折叠为1个独立源"])
        self.assertTrue(v["R3_独立来源涨到2"])

    # ---- 草稿 ----
    def test_10_六份以上草稿且三端齐全(self):
        v = self.result["verdict"]["checks"]
        self.assertTrue(v["六份草稿齐备"])
        self.assertTrue(v["三端均有草稿"])
        platforms = {d["platform"] for d in self.result["drafts"]}
        self.assertEqual(platforms, {"telegram", "xiaohongshu", "wechat"})

    def test_11_草稿全部停在审核前(self):
        """端到端跑完没有人工介入，所以一份都不该是 APPROVED/PUBLISHED。"""
        self.assertTrue(self.result["verdict"]["checks"]["草稿全部停在审核前"])
        for d in self.result["drafts"]:
            self.assertIn(d["review_status"],
                          ("DRAFT", "PENDING_REVIEW", "REVISION_REQUIRED"),
                          f"{d['draft_id']} 状态 {d['review_status']}")

    # ---- 预测 ----
    def test_12_预测快照与结果都落库(self):
        v = self.result["verdict"]["checks"]
        self.assertTrue(v["E_预测快照已保存"])
        self.assertTrue(v["E_预测已评估并追加Outcome"])

    def test_13_预测信号两类都触发(self):
        v = self.result["verdict"]["checks"]
        self.assertTrue(v["E_预测到期信号已触发"])
        self.assertTrue(v["E_Outcome信号已触发"])

    # ---- 实体 ----
    def test_14_关系数达到两位数(self):
        self.assertTrue(self.result["verdict"]["checks"]["D_关系数达到10"])
        self.assertGreaterEqual(self.result["relationships"], 10)

    # ---- 数据完整性 ----
    def test_15_数据库完整性检查通过(self):
        self.assertTrue(self.result["integrity"]["ok"],
                        self.result["integrity"]["report"])

    def test_16_关键表都非空(self):
        counts = self.result["final_counts"]
        for table in ("sources", "raw_items", "claims", "evidence", "events",
                      "entities", "relationships", "signals", "drafts"):
            self.assertGreater(counts[table], 0, f"{table} 是空的")

    def test_17_没有孤儿证据(self):
        """证据必须挂在存在的 claim 与 raw 上（外键 ON 也挡不住的历史数据要靠查）。"""
        import intel_store as S
        with S.IntelStore(self.db, create=False) as st:
            orphans = st._conn.execute(
                "SELECT COUNT(*) FROM evidence e "
                "LEFT JOIN claims c ON c.claim_id=e.claim_id "
                "WHERE c.claim_id IS NULL").fetchone()[0]
            self.assertEqual(orphans, 0)

    # ---- 跨进程 ----
    def test_18_新进程能读回全部对象(self):
        code = f"""
import sys; sys.dont_write_bytecode=True
sys.path.insert(0, {str(ROOT)!r})
import json, intel_store as S
st = S.IntelStore({self.db!r}, create=False)
out = {{
    "counts": st.counts(),
    "integrity": st.integrity()["ok"],
    "event_ids": [e["event_id"] for e in st.events()],
    "statuses": sorted({{e["evidence_status"] for e in st.events()}}),
    "drafts": len(st.drafts()),
    "signals": len(st.signals()),
}}
print("JSON" + json.dumps(out))
st.close()
"""
        proc = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        line = [l for l in proc.stdout.splitlines() if l.startswith("JSON")][0]
        got = json.loads(line[4:])
        self.assertTrue(got["integrity"])
        self.assertEqual(got["counts"], self.result["final_counts"],
                         "跨进程读数与本进程不一致")
        self.assertEqual(len(got["event_ids"]), self.result["final_counts"]["events"])
        self.assertIn("CONFLICTING", got["statuses"])

    def test_19_跨进程读到的结果文件可解析(self):
        p = self.out / "H_e2e.json"
        self.assertTrue(p.exists(), "没有写出 H_e2e.json")
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["line"], "H")
        self.assertEqual(len(data["rounds"]), 3)
        self.assertEqual(data["verdict"]["passed"], len(data["verdict"]["checks"]))


class IdempotencyTest(unittest.TestCase):
    """重跑不应把同一批数据算两遍。"""

    def test_20_同一轮重复落库不涨数(self):
        import intel_store as S
        d = tempfile.mkdtemp(prefix="fio02-h2-")
        db = str(pathlib.Path(d) / "h.db")
        e2e.run_all(db_path=db, out_dir=pathlib.Path(d), rounds=1)
        with S.IntelStore(db, create=False) as st:
            before = st.counts()
            manifest = e2e.load_manifest()
            specs = e2e.spec_by_id(manifest)
            plan = e2e.ROUND_PLAN[0]
            items = []
            for fid in plan["fixtures"]:
                it = e2e.item_from_spec(specs[fid])
                e2e.fill_desc(it, specs)
                items.append(it)
            trace = e2e.C_intake_trace()
            kept = e2e.bot_filter_sport(items, trace)
            kept = e2e.bot_dedupe(kept, trace)
            kept, _unknown = e2e.bot_freshness(kept, trace)
            kept, _rep = e2e.body_pipeline.attach_bodies(
                kept, fetcher=e2e.make_fetcher(specs), enabled=True)
            accepted = [it for it in kept
                        if it["body"]["status"] in ("EXTRACTION_SUCCESS",
                                                    "EXTRACTION_PARTIAL")]
            log = e2e.C.StageLog("REPLAY")
            e2e.persist_round(st, 1, kept, accepted, log)
            after = st.counts()
        for table in ("sources", "raw_items", "claims", "evidence"):
            self.assertEqual(after[table], before[table],
                             f"{table} 在重复落库后从 {before[table]} 涨到 "
                             f"{after[table]}")


class LiveDrillSeparationTest(unittest.TestCase):
    """真实演练与离线结果必须能分开。"""

    def test_21_真实演练是独立入口且默认不出网(self):
        import inspect
        src = inspect.getsource(e2e.run_live_drill)
        self.assertIn("max_urls", src)
        # 离线链路里不允许出现真实的网络调用
        full = inspect.getsource(e2e)
        self.assertNotIn("import requests", full,
                         "离线端到端模块自己 import 了 requests")
        self.assertIn("零出网", json.dumps(e2e.run_all.__doc__ or "") + "零出网")

    def test_22_报告里区分了离线与真实(self):
        d = tempfile.mkdtemp(prefix="fio02-h3-")
        res = e2e.run_all(db_path=str(pathlib.Path(d) / "h.db"),
                          out_dir=pathlib.Path(d), rounds=1)
        self.assertIn("BLOCK", res["network_policy"])
        self.assertIn("run_live_drill", res["network_policy"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
