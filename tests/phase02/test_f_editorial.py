"""F 线：编辑审核队列的测试（FIO-PHASE-02 F6）。

## 核心不是「能生成草稿」

生成三段文案是容易的部分。这份测试守的是**出门前的四道闸**：

  1. **状态机**：7 个状态之间只有合法路径，跳步一律拒绝。
     `DRAFT → PUBLISHED` 这类直通是审核队列被绕过的典型形态。
  2. **合规红线**：非官方口径不得写成「已确认」；冲突事件必须写明
     尚未定论；没有证据/主张引用的稿子不许入队。
  3. **人工审批**：`decide` 没有 operator 就抛错，不存在「程序自己批自己」。
  4. **没有发布入口**：模块里不存在任何 `publish_*` 函数，`PUBLISH_IMPLEMENTED`
     是给审计看的锚点，一旦有人加了发布能力，这个常量必须被改。

第 4 条尤其重要：FIO-PHASE-01 曾在文案里自判「已确认」而被判违规，
所以这里连`EVIDENCE_LABEL` 的字面都不允许出现「已确认」。
"""

import unittest

import editorial_queue as eq
import intel_store as S
from _support import ROOT, StoreCase, seed_event

CONFLICT_CLAIM = "chelsea#APPOINTMENT"


class StateMachineTest(StoreCase):
    def test_01_七个状态齐全(self):
        self.assertEqual(len(S.DRAFT_STATES), 7)
        for s in ("DRAFT", "PENDING_REVIEW", "APPROVED", "REJECTED",
                  "REVISION_REQUIRED", "PUBLISHED", "WITHDRAWN"):
            self.assertIn(s, S.DRAFT_STATES)

    def test_02_状态机的目标状态都在状态集内(self):
        for src, targets in S._DRAFT_TRANSITIONS.items():
            self.assertIn(src, S.DRAFT_STATES)
            for t in targets:
                self.assertIn(t, S.DRAFT_STATES, f"{src} -> {t} 目标未登记")

    def test_03_草稿不能直接跳到发布(self):
        got = seed_event(self.store)
        q = eq.EditorialQueue(self.store)
        draft, _ = q.enqueue(got["event_id"], "telegram")
        with self.assertRaises(S.StoreConflict):
            self.store.transition_draft(draft["draft_id"], "PUBLISHED",
                                        operator="editor")
        self.assertEqual(self.store.get_draft(draft["draft_id"])["review_status"],
                         "DRAFT")

    def test_04_合法路径可以走完(self):
        got = seed_event(self.store)
        q = eq.EditorialQueue(self.store)
        draft, _ = q.enqueue(got["event_id"], "telegram")
        did = draft["draft_id"]
        q.submit(did, operator="reporter")
        q.decide(did, action="approve", operator="editor1", note="可以")
        self.assertEqual(self.store.get_draft(did)["review_status"], "APPROVED")
        self.store.transition_draft(did, "PUBLISHED", operator="publisher")
        self.assertEqual(self.store.get_draft(did)["review_status"], "PUBLISHED")

    def test_05_已撤回是终态(self):
        got = seed_event(self.store)
        q = eq.EditorialQueue(self.store)
        draft, _ = q.enqueue(got["event_id"], "wechat")
        self.store.transition_draft(draft["draft_id"], "WITHDRAWN",
                                    operator="editor1")
        with self.assertRaises(S.StoreConflict):
            self.store.transition_draft(draft["draft_id"], "APPROVED",
                                        operator="editor1")

    def test_06_每次迁移都留审批记录(self):
        got = seed_event(self.store)
        q = eq.EditorialQueue(self.store)
        draft, _ = q.enqueue(got["event_id"], "telegram")
        did = draft["draft_id"]
        q.submit(did, operator="reporter")
        q.decide(did, action="reject", operator="editor2", note="证据不足")
        actions = [a for a in self.store.review_actions() if a["draft_id"] == did]
        self.assertEqual([a["action"] for a in actions],
                         ["PENDING_REVIEW", "REJECTED"])
        self.assertEqual([a["operator"] for a in actions], ["reporter", "editor2"])


class DraftShapeTest(StoreCase):
    def setUp(self):
        super().setUp()
        self.got = seed_event(self.store)
        self.q = eq.EditorialQueue(self.store)
        self.drafts = {}
        for p in eq.PLATFORMS:
            self.drafts[p], self.checks = self.q.enqueue(self.got["event_id"], p)

    def test_07_草稿字段不少于11个(self):
        need = ("draft_id", "event_id", "platform", "title", "content",
                "sections", "evidence_refs", "claim_refs", "uncertainty_notes",
                "review_status", "revision_number", "char_count",
                "publish_allowed", "data_kind")
        self.assertGreaterEqual(len(need), 11)
        for p, d in self.drafts.items():
            for k in need:
                self.assertIn(k, d, f"{p} 草稿缺字段 {k}")

    def test_08_入队后停在草稿而不是待审(self):
        for p, d in self.drafts.items():
            self.assertEqual(d["review_status"], "DRAFT", p)

    def test_09_草稿不允许发布(self):
        for p, d in self.drafts.items():
            self.assertFalse(d["publish_allowed"], p)

    def test_10_草稿可回溯到事件与证据(self):
        for p, d in self.drafts.items():
            self.assertEqual(d["event_id"], self.got["event_id"])
            self.assertTrue(d["evidence_refs"], p)
            self.assertTrue(d["claim_refs"], p)
            for eid in d["evidence_refs"]:
                self.assertTrue(eid.startswith("evd_"), f"{p} 证据引用不像 ID")

    def test_11_三端结构确实不同(self):
        keys = {p: set(d["sections"].keys()) for p, d in self.drafts.items()}
        self.assertNotEqual(keys["telegram"], keys["xiaohongshu"])
        self.assertNotEqual(keys["xiaohongshu"], keys["wechat"])
        self.assertNotEqual(keys["telegram"], keys["wechat"])

    def test_12_三端各自满足自己的段落要求(self):
        for p, d in self.drafts.items():
            missing = [s for s in eq.PLATFORM_SECTIONS[p]
                       if s not in d["sections"]]
            self.assertEqual(missing, [], f"{p} 缺段 {missing}")

    def test_13_三端正文长度量级不同(self):
        t = self.drafts["telegram"]["char_count"]
        x = self.drafts["xiaohongshu"]["char_count"]
        w = self.drafts["wechat"]["char_count"]
        self.assertGreater(t, 0)
        self.assertGreater(x, 0)
        self.assertGreater(w, 0)
        self.assertNotEqual(len({t, x, w}), 1, "三端长度完全一样，说明是同一份模板")

    def test_14_标签字面不含已确认(self):
        """PHASE-01 踩过：文案自称「已确认」被判违规。标签本身也不能这么写。"""
        for status, (label, note) in eq.EVIDENCE_LABEL.items():
            self.assertNotIn("已确认", label, status)
            self.assertNotIn("已确认", note, status)

    def test_15_每条草稿都过十条合规检查(self):
        for p, d in self.drafts.items():
            check = eq.compliance_check(d, eq.load_bundle(self.store,
                                                          d["event_id"]))
            self.assertTrue(check["passed"],
                            f"{p} 未通过："
                            f"{[c for c in check['checks'] if not c['passed']]}")
            self.assertEqual(len(check["checks"]), 10)


class ComplianceGateTest(StoreCase):
    """红线必须在**入队时**拦住，不能「先入库再整改」。"""

    def setUp(self):
        super().setUp()
        self.q = eq.EditorialQueue(self.store)

    def _conflict_event(self):
        """造一个证据冲突的事件：1 支持 + 1 反驳。"""
        got = seed_event(self.store)
        cid = got["claim_ids"][0]
        src = self.store.upsert_source("sky.com", name="Sky Sports")
        raw = self.store.upsert_raw_item(src, url="https://sky.com/a",
                                         content_hash="sky-a")
        self.store.add_evidence(cid, stance="CONTRADICTS", source_id=src,
                                raw_id=raw, independence_group="sky.com",
                                quote="俱乐部否认换帅传闻")
        self.store.upsert_event(event_id="ev_cf", title="Chelsea sack head coach",
                                event_type="APPOINTMENT", importance="A",
                                evidence_status="CONFLICTING",
                                independent_groups=2, claim_ids=[cid])
        return "ev_cf"

    def test_16_非官方口径写已确认被拒(self):
        got = seed_event(self.store)
        bundle = eq.load_bundle(self.store, got["event_id"])
        draft = {"draft_id": "d1", "event_id": got["event_id"],
                 "platform": "telegram", "title": "t",
                 "content": "切尔西已确认换帅。", "sections": {},
                 "evidence_refs": ["evd_1"], "claim_refs": ["clm_1"],
                 "review_status": "DRAFT"}
        check = eq.compliance_check(draft, bundle)
        self.assertFalse(check["passed"])
        bad = [c["rule"] for c in check["checks"] if not c["passed"]]
        self.assertIn("非官方口径不得写成已确认", bad)

    def test_17_官方口径时该规则记为不适用而不是蒙混通过(self):
        got = seed_event(self.store, event_id="ev_off2",
                         claim_keys=["ticketing#GOVERNANCE"],
                         status="OFFICIAL_CONFIRMED")
        bundle = eq.load_bundle(self.store, got["event_id"])
        draft = {"draft_id": "d2", "event_id": got["event_id"],
                 "platform": "telegram", "title": "t",
                 "content": "俱乐部已确认票价调整。", "sections": {},
                 "evidence_refs": ["evd_1"], "claim_refs": ["clm_1"],
                 "review_status": "DRAFT"}
        check = eq.compliance_check(draft, bundle)
        row = [c for c in check["checks"]
               if c["rule"] == "非官方口径不得写成已确认"][0]
        self.assertTrue(row["passed"])
        self.assertIn("N/A", row["detail"])

    def test_18_冲突事件没写尚未定论被拒(self):
        eid = self._conflict_event()
        bundle = eq.load_bundle(self.store, eid)
        draft = {"draft_id": "d3", "event_id": eid, "platform": "wechat",
                 "title": "t", "content": "切尔西确定换帅。", "sections": {},
                 "evidence_refs": ["evd_1"], "claim_refs": ["clm_1"],
                 "review_status": "DRAFT"}
        check = eq.compliance_check(draft, bundle)
        self.assertFalse(check["passed"])
        bad = [c["rule"] for c in check["checks"] if not c["passed"]]
        self.assertIn("冲突事件必须写明尚未定论", bad)

    def test_19_冲突事件三端渲染都写了未定论(self):
        eid = self._conflict_event()
        for p in eq.PLATFORMS:
            draft, check = self.q.enqueue(eid, p)
            self.assertTrue(check["passed"], f"{p} 未通过")
            hits = [m for m in eq.UNDETERMINED_MARKERS
                    if m in draft["content"]]
            self.assertTrue(hits, f"{p} 没有告诉读者事情还没定")

    def test_20_没有证据引用不许入队(self):
        got = seed_event(self.store)
        draft = {"draft_id": "d4", "event_id": got["event_id"],
                 "platform": "telegram", "title": "t", "content": "内容",
                 "sections": {}, "evidence_refs": [], "claim_refs": ["clm_1"],
                 "review_status": "DRAFT"}
        check = eq.compliance_check(draft, eq.load_bundle(self.store,
                                                          got["event_id"]))
        self.assertFalse(check["passed"])

    def test_21_状态不是草稿就不许过(self):
        got = seed_event(self.store)
        bundle = eq.load_bundle(self.store, got["event_id"])
        d = {"draft_id": "d5", "event_id": got["event_id"], "platform": "telegram",
             "title": "t", "content": "x", "sections": {},
             "evidence_refs": ["evd_1"], "claim_refs": ["clm_1"],
             "review_status": "APPROVED"}
        check = eq.compliance_check(d, bundle)
        bad = [c["rule"] for c in check["checks"] if not c["passed"]]
        self.assertIn("状态为内部草稿", bad)

    def test_22_未知平台被拒(self):
        got = seed_event(self.store)
        with self.assertRaises(eq.ComplianceError):
            self.q.enqueue(got["event_id"], "douyin")

    def test_23_事件不存在时报错而不是生成空草稿(self):
        with self.assertRaises(eq.ComplianceError):
            self.q.enqueue("ev_not_exist", "telegram")


class HumanApprovalTest(StoreCase):
    """审批必须是人。没有 operator 就没有审批。"""

    def setUp(self):
        super().setUp()
        got = seed_event(self.store)
        self.q = eq.EditorialQueue(self.store)
        self.draft, _ = self.q.enqueue(got["event_id"], "telegram")
        self.did = self.draft["draft_id"]
        self.q.submit(self.did, operator="reporter")

    def test_24_空审批人被拒(self):
        for empty in ("", "   ", None):
            with self.assertRaises(eq.ComplianceError):
                self.q.decide(self.did, action="approve", operator=empty)

    def test_25_未知动作被拒(self):
        with self.assertRaises(eq.ComplianceError):
            self.q.decide(self.did, action="auto_publish", operator="editor")

    def test_26_三种动作分别落到三个状态(self):
        q2 = eq.EditorialQueue(self.store)
        got = seed_event(self.store, event_id="ev_b", claim_keys=["b#X"])
        d2, _ = q2.enqueue("ev_b", "wechat")
        q2.submit(d2["draft_id"], operator="r")
        q2.decide(d2["draft_id"], action="revise", operator="e1")
        self.assertEqual(self.store.get_draft(d2["draft_id"])["review_status"],
                         "REVISION_REQUIRED")
        q2.submit(d2["draft_id"], operator="r")
        q2.decide(d2["draft_id"], action="reject", operator="e1")
        self.assertEqual(self.store.get_draft(d2["draft_id"])["review_status"],
                         "REJECTED")

    def test_27_模块里没有发布函数(self):
        names = [n for n in dir(eq) if n.startswith("publish")
                 or "publish" in n.lower()]
        self.assertEqual([n for n in names if callable(getattr(eq, n))], [],
                         f"发现了发布入口: {names}")
        self.assertFalse(eq.PUBLISH_IMPLEMENTED)

    def test_28_队列也没有发布方法(self):
        methods = [m for m in dir(eq.EditorialQueue)
                   if "publish" in m.lower() and not m.startswith("__")]
        self.assertEqual(methods, [])

    def test_29_待审列表只含已送审的(self):
        self.assertEqual(len(self.q.pending()), 1)
        got = seed_event(self.store, event_id="ev_c", claim_keys=["c#Y"])
        self.q.enqueue("ev_c", "wechat")
        self.assertEqual(len(self.q.pending()), 1, "未送审的草稿进了待审列表")


class RevisionTest(StoreCase):
    def test_30_改稿保留旧版本(self):
        got = seed_event(self.store)
        q = eq.EditorialQueue(self.store)
        draft, _ = q.enqueue(got["event_id"], "telegram")
        did = draft["draft_id"]
        q.revise(did, content="第一版改稿", note="补充细节", operator="editor1")
        q.revise(did, content="第二版改稿", note="再改", operator="editor2")
        row = self.store.get_draft(did)
        self.assertEqual(row["revision_number"], 3)
        self.assertEqual(row["content"], "第二版改稿")
        revisions = self.store.draft_revisions(did)
        self.assertGreaterEqual(len(revisions), 3, "旧版本没有留存")
        self.assertIn("editor1", " ".join(r["note"] or "" for r in revisions))

    def test_31_改稿必须记录操作人(self):
        got = seed_event(self.store)
        q = eq.EditorialQueue(self.store)
        draft, _ = q.enqueue(got["event_id"], "wechat")
        with self.assertRaises(eq.ComplianceError):
            q.revise(draft["draft_id"], content="x", operator="")


class RankingTest(StoreCase):
    def test_32_冲突优先且条数不计分(self):
        rows = [
            {"event_id": "e1", "title": "a", "evidence_status": "SINGLE_SOURCE",
             "importance": "S", "independent_groups": 9},
            {"event_id": "e2", "title": "b", "evidence_status": "CONFLICTING",
             "importance": "C", "independent_groups": 2},
            {"event_id": "e3", "title": "c",
             "evidence_status": "OFFICIAL_CONFIRMED", "importance": "B",
             "independent_groups": 1},
        ]
        ranked = eq.EditorialQueue.rank_candidates(rows)
        self.assertEqual([r["event_id"] for r in ranked], ["e2", "e3", "e1"],
                         "排序没有按冲突>官方>单源，或给条数加了分")

    def test_33_排序理由可读且写明规则(self):
        rows = [{"event_id": "e1", "title": "a",
                 "evidence_status": "SINGLE_SOURCE", "importance": "B",
                 "independent_groups": 1}]
        r = eq.EditorialQueue.rank_candidates(rows)[0]
        self.assertIn("证据状态", r["reason"])
        self.assertIn("条数不计分", r["score_rule"])


class PersistenceTest(StoreCase):
    def test_34_草稿与审批记录跨进程可读(self):
        import json
        import subprocess
        import sys
        got = seed_event(self.store)
        q = eq.EditorialQueue(self.store)
        draft, _ = q.enqueue(got["event_id"], "xiaohongshu")
        q.submit(draft["draft_id"], operator="r")
        q.decide(draft["draft_id"], action="approve", operator="e")
        code = f"""
import sys; sys.dont_write_bytecode=True
sys.path.insert(0, {str(ROOT)!r})
import intel_store as S, json
st = S.IntelStore({self.path!r}, create=False)
d = st.drafts()[0]
print(json.dumps({{"status": d["review_status"], "rev": d["revision_number"],
                   "actions": len(st.review_actions())}}))
st.close()
"""
        proc = subprocess.run([sys.executable, "-c", code],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout.strip()),
                         {"status": "APPROVED", "rev": 1, "actions": 2})


if __name__ == "__main__":
    unittest.main(verbosity=2)
