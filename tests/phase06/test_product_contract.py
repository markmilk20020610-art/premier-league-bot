"""FIO-PHASE-06 D 线｜产品契约与审核体系审计（FIO-P6-D-PRODUCT-DECISIONS-01）。

两段：
  CalibrationTest   01–06  概率校准指标（_calib）的可执行定义
  DualReviewTest    07–12  两套审核体系的真实关系（谁能不一致、有没有对账）

D 线只做调查与决策准备，**不替负责人做决定**：
这里断言的是「当前事实」与「指标定义」，不是「最终应选哪个方案」。
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _support as P
import _calib as CAL
import intel_store as S
import review_store as RS
import signals as sig_mod


class CalibrationTest(unittest.TestCase):
    """01–06：指标本身必须先定义清楚，否则「准不准」无法讨论。"""

    def test_01_完美预测的Brier为0(self):
        self.assertEqual(CAL.brier_binary(0.0, False), 0.0)
        self.assertEqual(CAL.brier_binary(1.0, True), 0.0)

    def test_02_全错的Brier为1(self):
        self.assertEqual(CAL.brier_binary(1.0, False), 1.0)
        self.assertEqual(CAL.brier_binary(0.0, True), 1.0)

    def test_03_常数05的Brier为025(self):
        pairs = [(0.5, True), (0.5, False)]
        self.assertEqual(CAL.brier_set(pairs), 0.25)

    def test_04_空样本返回None而不是0(self):
        """0 是「完美」的含义。用 0 表示「没样本」会让空库看起来比全对还好。"""
        self.assertIsNone(CAL.brier_set([]))
        self.assertIsNone(CAL.ece([]))
        rep = CAL.calibration_report([])
        self.assertIsNone(rep["brier"])
        self.assertEqual(rep["n_used"], 0)
        self.assertEqual(rep["n_total"], 0)

    def test_05_VOID被剔除且不从分母消失(self):
        rows = [{"probability": 0.9, "outcome": "HIT"},
                {"probability": 0.8, "outcome": "MISS"},
                {"probability": 0.7, "outcome": "VOID"}]
        rep = CAL.calibration_report(rows)
        self.assertEqual(rep["n_total"], 3)
        self.assertEqual(rep["n_used"], 2)
        self.assertEqual(rep["n_void"], 1)
        self.assertAlmostEqual(rep["brier"], (0.1 ** 2 + 0.8 ** 2) / 2, places=6)

    def test_06_分箱覆盖全区间且ECE算得出(self):
        pairs = [(0.05, False), (0.15, False), (0.85, True), (0.95, True)]
        bins = CAL.reliability_bins(pairs, n=5)
        self.assertEqual(len(bins), 5)
        self.assertAlmostEqual(sum(b["n"] for b in bins), 4)
        self.assertEqual(bins[0]["n"], 2)     # 0.05 与 0.15 同箱
        self.assertEqual(bins[4]["n"], 2)     # 0.85 与 0.95 同箱
        # 每箱实际频率应与预测均值接近 → ECE 很小但不为 0
        e = CAL.ece(pairs, n=5)
        self.assertIsNotNone(e)
        self.assertLess(e, 0.15)
        # 过度自信的反例：全说 0.99 但一半错
        bad = [(0.99, True), (0.99, False)]
        self.assertGreater(CAL.ece(bad, n=5), 0.4)


class DualReviewTest(P.TempCase):
    """07–12：两套审核体系的真实关系。"""

    def setUp(self):
        super().setUp()
        self.reviews = RS.LocalReviewStore(":memory:")

    def tearDown(self):
        try:
            self.reviews._conn.close()
        except Exception:                          # noqa: BLE001
            pass
        super().tearDown()

    def _enqueue_review(self, event_id="evt_dual"):
        return self.reviews.enqueue({"event_id": event_id, "title": "t"})

    def _mk_draft(self, event_id="evt_dual", platform="telegram"):
        return self.store.create_draft(
            event_id=event_id, platform=platform, title="t", content="c",
            evidence_refs=[], claim_refs=[], uncertainty_notes="")

    def test_07_同一事件可同时处于互斥状态(self):
        """投递审核说「拒绝」，内容审核说「批准」——两套库谁也不看谁。"""
        r = self._enqueue_review()
        self.reviews.decide(r["review_ref"], "decline", "op1", "不发")
        did = self._mk_draft()
        self.store.transition_draft(did, "PENDING_REVIEW", operator="op1")
        self.store.transition_draft(did, "APPROVED", operator="op1")

        review_status = self.reviews.get(r["review_ref"])["status"]
        draft_status = self.one("SELECT review_status FROM drafts WHERE draft_id=?",
                                (did,))["review_status"]
        self.assertEqual(review_status, RS.DECIDED)
        self.assertEqual(self.reviews.get(r["review_ref"])["action"], "decline")
        self.assertEqual(draft_status, "APPROVED")
        # 两个库对同一 event 的判断相反，且没有任何一侧知道另一侧存在
        self.assertNotEqual(draft_status, "REJECTED")

    def test_08_两套状态词表没有交集(self):
        """想直接 join 都做不到：状态名根本不是一套词。"""
        review_terms = {RS.PENDING, RS.DECIDED, RS.CLAIMED, RS.DELIVERED,
                        RS.DECLINED, RS.NEEDS_MANUAL, RS.FAILED, RS.EXITED}
        draft_terms = set(S.DRAFT_STATES)
        self.assertEqual(review_terms & draft_terms, set(),
                         "出现同名词，说明两套体系曾试图对齐过，需重新评估")

    def test_09_两套体系之间没有对账代码(self):
        """静态检查：没有任何模块同时读写两边并做一致性校验。"""
        repo = P._REPO
        offenders = []
        for fn in os.listdir(repo):
            if not fn.endswith(".py"):
                continue
            path = os.path.join(repo, fn)
            with open(path, encoding="utf-8") as f:
                src = f.read()
            if "import review_store" in src and "transition_draft" in src:
                offenders.append(fn)
        self.assertEqual(offenders, [],
                         "发现同时操作两套体系的模块，需人工确认是否已做对账")

    def test_10_editorial_queue未接入bot(self):
        """生产入口 bot.py 不 import editorial_queue —— 内容审核目前是离线工具。"""
        with open(os.path.join(P._REPO, "bot.py"), encoding="utf-8") as f:
            bot_src = f.read()
        self.assertNotIn("editorial_queue", bot_src)
        self.assertIn("import review_store", bot_src)

    def test_11_review_store对同一事件只允许一条在审(self):
        a = self._enqueue_review()
        b = self._enqueue_review()
        self.assertTrue(b["duplicate"])
        self.assertEqual(a["review_ref"], b["review_ref"])
        # decided 仍然占位 —— 「有人点了拒绝」不等于「这条已经不占号」。
        # 必须走完 claim → finish(declined) 才进终态。这个细节容易记错。
        self.reviews.decide(a["review_ref"], "decline", "op1")
        c = self._enqueue_review()
        self.assertTrue(c["duplicate"], "decided 状态仍应占用唯一在审名额")
        tok = self.reviews.claim(a["review_ref"])["claim_token"]
        self.reviews.finish(a["review_ref"], tok, "declined")
        self.assertEqual(self.reviews.get(a["review_ref"])["status"], RS.DECLINED)
        # 终态不占位：真正 declined 之后可再次送审
        d = self._enqueue_review()
        self.assertFalse(d["duplicate"])
        self.assertNotEqual(d["review_ref"], a["review_ref"])

    def test_12_两套体系的粒度不同(self):
        """review_store 一条/事件；drafts 一条/(事件×平台)。"""
        self._enqueue_review()
        self._mk_draft(platform="telegram")
        self._mk_draft(platform="xiaohongshu")
        self._mk_draft(platform="wechat")
        self.assertEqual(self.count("drafts"), 3)
        self.assertEqual(len(self.reviews.find_active("evt_dual")), 3)  # dict 三键
        actives = self.reviews._conn.execute(
            "SELECT COUNT(*) FROM review WHERE event_id='evt_dual' "
            "AND status IN ('pending','decided','claimed','failed','needs_manual')"
        ).fetchone()[0]
        self.assertEqual(actives, 1)

    # ---- 附：Prediction 现有契约的字段缺口（D2 的直接依据） ----
    def test_13_现有predictions表缺少契约要求的字段(self):
        cols = {r["name"] for r in self.all(
            "PRAGMA table_info(predictions)")}
        required = {"prediction_id", "event_id", "signal_id", "prediction_type",
                    "predicted_outcome", "probability", "confidence",
                    "prediction_deadline", "created_at", "evidence_refs",
                    "model_version", "revision_history", "outcome", "resolved_at",
                    "calibration_group"}
        present = required & cols
        missing = required - cols
        # 现有 10 列里能对上的
        self.assertIn("prediction_id", present)
        self.assertIn("probability", present)
        # 15 项契约里缺的这些，就是 Schema v3 要补的（或明确不补）
        self.assertEqual(missing, {"event_id", "signal_id", "prediction_type",
                                   "predicted_outcome", "confidence",
                                   "prediction_deadline", "evidence_refs",
                                   "model_version", "revision_history", "outcome",
                                   "resolved_at", "calibration_group"})

    def test_14_快照不可覆盖机制已存在(self):
        """D2 说「历史版本不可覆盖」——预测这一半已经做到了，不用重做。"""
        book = sig_mod.PredictionBook(self.store)
        r1 = book.open(question="q", forecast="f", probability=0.7,
                       snapshot={"as_of": "2026-11-17"}, assumptions=[],
                       created_at="2026-11-17T00:00:00+00:00",
                       deadline="2026-12-01T00:00:00+00:00")
        with self.assertRaises(S.StoreConflict):
            book.open(question="q", forecast="f2", probability=0.9,
                      snapshot={"as_of": "2026-11-18"}, assumptions=[],
                      created_at="2026-11-17T00:00:00+00:00",
                      deadline="2026-12-01T00:00:00+00:00")
        row = self.one("SELECT * FROM predictions WHERE prediction_id=?",
                       (r1["prediction_id"],))
        self.assertEqual(json.loads(row["snapshot"])["as_of"], "2026-11-17")


if __name__ == "__main__":
    unittest.main(verbosity=2)
