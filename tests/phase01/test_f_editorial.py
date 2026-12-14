"""FIO-PHASE-01 · F 线测试：三端差异、七项交付包、十段结构、合规。"""

import json
import pathlib
import re
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase01 import common   # noqa: E402


class DraftTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = common.read_json(common.EVIDENCE / "F_editorial.json")
        cls.c = common.read_json(common.EVIDENCE / "C_model.json")
        cls.drafts = cls.d["drafts"]

    def test_01_two_per_platform(self):
        for p in ("telegram", "xiaohongshu", "wechat"):
            self.assertGreaterEqual(sum(1 for x in self.drafts if x["platform"] == p), 2)

    def test_02_all_are_drafts_only(self):
        for x in self.drafts:
            self.assertEqual(x["status"], "DRAFT")
            self.assertFalse(x["publish_allowed"])

    def test_03_every_draft_traces_to_event(self):
        events = {e["event_id"] for e in self.c["objects"]["events"]}
        for x in self.drafts:
            self.assertIn(x["event_id"], events)
            self.assertTrue(x["evidence_refs"])

    def test_04_telegram_has_eight_fields(self):
        need = ("事件标题", "事件时间", "事件内容", "信息来源", "证据状态",
                "重要性", "待核实事项", "后续观察点")
        for x in self.drafts:
            if x["platform"] != "telegram":
                continue
            for k in need:
                self.assertIn(k, x["sections"])

    def test_05_xhs_has_seven_pack(self):
        for x in self.drafts:
            if x["platform"] != "xiaohongshu":
                continue
            keys = list(x["seven_pack"])
            self.assertEqual(len(keys), 7)
            self.assertTrue(any("选题" in k for k in keys))
            self.assertTrue(any("分页" in k for k in keys))
            self.assertTrue(any("封面" in k for k in keys))

    def test_06_wechat_has_ten_sections(self):
        need = ("研究问题", "核心论点", "时间线", "关键人物与机构", "证据结构",
                "不同观点", "争议与不确定性", "结论", "后续追踪方向", "来源清单")
        for x in self.drafts:
            if x["platform"] != "wechat":
                continue
            for k in need:
                self.assertIn(k, x["sections"])

    def test_07_conflict_never_written_as_confirmed(self):
        for x in self.drafts:
            if x["evidence_status"] != "CONFLICTING":
                continue
            text = str(x.get("sections")) + str(x.get("body_markdown")) + \
                str((x.get("seven_pack") or {}).get("6_完整正文"))
            self.assertNotIn("实锤", text)
            self.assertTrue(("尚未定论" in text) or ("存在冲突" in text), x["draft_id"])

    def test_08_fact_inference_unknown_split(self):
        for x in self.drafts:
            for k in ("facts", "inferences", "unknowns"):
                self.assertIn(k, x)
            self.assertTrue(x["facts"])

    def test_09_every_fact_has_evidence_ref(self):
        for x in self.drafts:
            for f in x["facts"]:
                self.assertTrue(f["evidence_ref"])
                self.assertIn("@", f["evidence_ref"])

    def test_10_compliance_all_passed(self):
        for r in self.d["compliance"]:
            self.assertTrue(r["passed"], r)

    def test_11_cross_platform_texts_differ(self):
        for c in self.d["differentiation"]:
            self.assertFalse(c["texts_identical"], c)

    def test_12_internal_hints_not_in_body(self):
        # 内部提示语（不得写成已确认）不应出现在正文里
        for x in self.drafts:
            body = x.get("body_markdown") or (x.get("seven_pack") or {}).get("6_完整正文") or ""
            self.assertNotIn("不得写成已确认", body)

    def test_13_title_media_count_matches_evidence(self):
        """标题里的「N 家媒体」必须等于证据里真实出现的域名数，不能写死。"""
        c = common.read_json(common.EVIDENCE / "C_model.json")
        src = {s["source_id"]: s["domain"] for s in c["objects"]["sources"]}
        pub_of_event = {}
        for e in c["objects"]["evidence"]:
            if e["evidence_type"] != "ARTICLE":
                continue
            pub_of_event.setdefault(e["event_id"], set()).add(src.get(e["source_id"]))
        for x in self.drafts:
            if x["platform"] != "xiaohongshu":
                continue
            title = x["seven_pack"]["3_标题方案"][0]
            if "家媒体" not in title:
                continue
            n = int(title.split("，")[1].split("家媒体")[0])
            self.assertEqual(n, len(pub_of_event[x["event_id"]]), title)

    def test_14_no_unverified_number_claim_in_copy(self):
        """所有事实句都必须带 evidence_ref，且不含「实锤/已确认」等断言词。"""
        banned = ("实锤", "已确认", "100%", "确定无疑")
        for x in self.drafts:
            for f in x.get("facts") or []:
                for b in banned:
                    self.assertNotIn(b, f["text"], (x["draft_id"], f["text"]))

    def test_15_independent_source_count_matches_event_object(self):
        """正文里的「独立来源 N 个」必须等于事件对象的 independent_groups，
        不能拿域名数冒充（bbc + reuters 是同一稿两次发布）。"""
        c = common.read_json(common.EVIDENCE / "C_model.json")
        indep = {e["event_id"]: e["independent_groups"] for e in c["objects"]["events"]}
        checked = 0
        for x in self.drafts:
            blob = json.dumps(x.get("sections") or x.get("seven_pack") or {},
                              ensure_ascii=False)
            for m in re.finditer(r"独立来源 (\d+) 个", blob):
                self.assertEqual(int(m.group(1)), indep[x["event_id"]], x["draft_id"])
                checked += 1
        # 至少要有一处真的写了数量，否则这条断言等于没跑
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
