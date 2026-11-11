"""T1-C：CLI 测试。

覆盖用户验收清单第 21–25 项：各输入模式解析、错误信息、不调 AI、不发网络请求、
不读写 state.json。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from tests.topic_verifier import fixtures
from tools.topic_verifier import cli
from tools.topic_verifier.cli import EXIT_OK, EXIT_USAGE, EXIT_VALIDATION

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL_DIR = os.path.join(REPO_ROOT, "tools", "topic_verifier")
TOOL_MODULES = ("models.py", "input_handler.py", "manual_input.py", "storage.py", "cli.py")


def _run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def _write(self, name: str, content: str) -> str:
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return path

    def _json_case(self) -> str:
        return self._write(
            "case.json", json.dumps(fixtures.manual_payload(), ensure_ascii=False)
        )


class TestInputModes(CliTestCase):
    """21. 各输入模式可以正确解析。"""

    def test_title_mode(self):
        code, out, _ = _run(
            ["--mode", "title", "--title", "曼城 115 项指控", "--as-of", "2026-11-09"]
        )
        self.assertEqual(code, EXIT_OK)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["mode"], "title")
        self.assertEqual(payload["topic_count"], 1)
        self.assertEqual(payload["topics"][0]["title"], "曼城 115 项指控")

    def test_url_mode(self):
        code, out, _ = _run(
            [
                "--mode",
                "url",
                "--url",
                "https://www.bbc.co.uk/sport/football/1?x=1#frag",
                "--as-of",
                "2026-11-09",
            ]
        )
        self.assertEqual(code, EXIT_OK)
        topic = json.loads(out)["topics"][0]
        # 规范化复用 evidence.canonical_url：去 query / fragment / 尾斜杠 / www
        self.assertEqual(topic["source_url"], "https://bbc.co.uk/sport/football/1")

    def test_text_mode(self):
        code, out, _ = _run(
            [
                "--mode",
                "text",
                "--text",
                "曼城被英超指控 115 项财务违规\n俱乐部表示将抗辩。",
                "--as-of",
                "2026-11-09",
            ]
        )
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(json.loads(out)["topic_count"], 1)

    def test_text_file_mode(self):
        path = self._write("case.txt", "第一行标题\n正文内容")
        code, out, _ = _run(
            ["--mode", "text_file", "--text-file", path, "--as-of", "2026-11-09"]
        )
        self.assertEqual(code, EXIT_OK)
        topic = json.loads(out)["topics"][0]
        self.assertEqual(topic["title"], "第一行标题")

    def test_csv_mode(self):
        path = self._write(
            "topics.csv",
            "title,source_url,topic_description,investigation_questions,as_of\n"
            "曼城115项指控,https://www.bbc.co.uk/sport/1,描述,问题1|问题2,2026-11-09\n"
            "另一选题,https://www.skysports.com/2,,,2026-11-09\n",
        )
        code, out, _ = _run(["--mode", "csv", "--input", path])
        self.assertEqual(code, EXIT_OK)
        payload = json.loads(out)
        self.assertEqual(payload["topic_count"], 2)

    def test_json_mode(self):
        code, out, _ = _run(["--mode", "json", "--input", self._json_case()])
        self.assertEqual(code, EXIT_OK)
        payload = json.loads(out)
        self.assertEqual(payload["stats"]["record_count"], 2)
        self.assertEqual(payload["stats"]["relation_count"], 1)

    def test_out_file_written(self):
        out_path = os.path.join(self.tmp, "result.json")
        code, _, _ = _run(
            [
                "--mode",
                "title",
                "--title",
                "x",
                "--as-of",
                "2026-11-09",
                "--out",
                out_path,
            ]
        )
        self.assertEqual(code, EXIT_OK)
        self.assertTrue(os.path.isfile(out_path))
        with open(out_path, encoding="utf-8") as fh:
            self.assertTrue(json.load(fh)["ok"])

    def test_db_persists(self):
        db_path = os.path.join(self.tmp, "out", "tv.sqlite3")
        code, _, _ = _run(["--mode", "json", "--input", self._json_case(), "--db", db_path])
        self.assertEqual(code, EXIT_OK)
        self.assertTrue(os.path.isfile(db_path))

    def test_not_implemented_is_declared(self):
        code, out, _ = _run(["--mode", "title", "--title", "x", "--as-of", "2026-11-09"])
        payload = json.loads(out)
        self.assertIn("evidence_leveling", payload["not_implemented"])
        self.assertIn("web_acquisition", payload["not_implemented"])


class TestErrorMessages(CliTestCase):
    """22. 输入错误返回清晰错误信息。"""

    def test_missing_title(self):
        code, _, err = _run(["--mode", "title"])
        self.assertEqual(code, EXIT_VALIDATION)
        payload = json.loads(err)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_type"], "validation_error")
        self.assertIn("title", payload["error"])

    def test_missing_url(self):
        code, _, err = _run(["--mode", "url"])
        self.assertEqual(code, EXIT_VALIDATION)
        self.assertIn("url", json.loads(err)["error"])

    def test_bad_url_scheme(self):
        code, _, err = _run(["--mode", "url", "--url", "ftp://example.com/a"])
        self.assertEqual(code, EXIT_VALIDATION)
        self.assertIn("http", json.loads(err)["error"])

    def test_forbidden_field_reports_name(self):
        payload = fixtures.payload_copy()
        payload["claims"][0]["claim_level"] = "E3"
        path = self._write("bad.json", json.dumps(payload, ensure_ascii=False))
        code, _, err = _run(["--mode", "json", "--input", path])
        self.assertEqual(code, EXIT_VALIDATION)
        self.assertIn("claim_level", json.loads(err)["error"])

    def test_missing_csv_file(self):
        code, _, err = _run(["--mode", "csv", "--input", os.path.join(self.tmp, "nope.csv")])
        self.assertEqual(code, EXIT_VALIDATION)
        self.assertIn("不存在", json.loads(err)["error"])

    def test_csv_bad_header(self):
        path = self._write("bad.csv", "foo,bar\n1,2\n")
        code, _, err = _run(["--mode", "csv", "--input", path])
        self.assertEqual(code, EXIT_VALIDATION)
        self.assertIn("必需列", json.loads(err)["error"])

    def test_invalid_mode_is_usage_error(self):
        code, _, _ = _run(["--mode", "telepathy"])
        self.assertEqual(code, EXIT_USAGE)

    def test_no_out_file_on_failure(self):
        out_path = os.path.join(self.tmp, "should_not_exist.json")
        code, _, _ = _run(["--mode", "title", "--out", out_path])
        self.assertEqual(code, EXIT_VALIDATION)
        self.assertFalse(os.path.exists(out_path))


class TestNoSideEffects(CliTestCase):
    """23–25. 不调 AI、不发网络请求、不读写 state.json。"""

    def test_no_ai_or_network_imports(self):
        forbidden = (
            "ai_provider",
            "google.genai",
            "import requests",
            "from requests",
            "urllib.request",
            "import socket",
        )
        for name in TOOL_MODULES:
            with open(os.path.join(TOOL_DIR, name), encoding="utf-8") as fh:
                source = fh.read()
            for token in forbidden:
                with self.subTest(module=name, token=token):
                    self.assertNotIn(token, source)

    def test_runs_with_socket_disabled(self):
        """把 socket 全部封死后 CLI 仍能跑通 → 证明没有网络请求。"""
        with mock.patch("socket.socket", side_effect=AssertionError("网络被禁用")):
            code, out, _ = _run(
                ["--mode", "title", "--title", "x", "--as-of", "2026-11-09"]
            )
        self.assertEqual(code, EXIT_OK)
        self.assertTrue(json.loads(out)["ok"])

    def test_json_mode_runs_with_socket_disabled(self):
        with mock.patch("socket.socket", side_effect=AssertionError("网络被禁用")):
            code, out, _ = _run(["--mode", "json", "--input", self._json_case()])
        self.assertEqual(code, EXIT_OK)

    def test_state_json_untouched(self):
        state_path = os.path.join(REPO_ROOT, "state.json")
        if not os.path.exists(state_path):
            self.skipTest("仓库没有 state.json")
        before = (os.path.getmtime(state_path), os.path.getsize(state_path))
        _run(["--mode", "json", "--input", self._json_case(), "--db", os.path.join(self.tmp, "a.sqlite3")])
        after = (os.path.getmtime(state_path), os.path.getsize(state_path))
        self.assertEqual(before, after)

    def test_does_not_write_into_repo_root(self):
        before = set(os.listdir(REPO_ROOT))
        _run(["--mode", "title", "--title", "x", "--as-of", "2026-11-09"])
        after = set(os.listdir(REPO_ROOT))
        self.assertEqual(before, after)

    def test_no_output_dir_created_without_db(self):
        cwd_before = set(os.listdir(os.getcwd()))
        _run(["--mode", "title", "--title", "x", "--as-of", "2026-11-09"])
        self.assertEqual(cwd_before, set(os.listdir(os.getcwd())))


class TestSpanCannotBeBypassedViaCli(CliTestCase):
    """F-2：JSON 人工输入入口同样不能绕过严格子串约束。"""

    def _case_without_span(self) -> str:
        payload = fixtures.manual_payload()
        for link in payload["links"]:
            link.pop("supporting_evidence_span", None)
        return self._write("nospan.json", json.dumps(payload, ensure_ascii=False))

    def test_json_mode_rejects_links_without_span(self):
        code, out, _ = _run(["--mode", "json", "--input", self._case_without_span()])
        self.assertEqual(code, EXIT_OK, "整份输入仍应生成结果，只是 link 被拒绝")
        data = json.loads(out)
        self.assertEqual(data["stats"]["link_count"], 0, "无 span 的 link 不得入库")
        self.assertEqual(len(data["rejected_items"]), 3)
        self.assertTrue(
            all("V-1" in item["reason"] for item in data["rejected_items"]),
            data["rejected_items"],
        )

    def test_json_mode_rejects_self_declared_verification(self):
        payload = fixtures.manual_payload()
        for link in payload["links"]:
            link.pop("supporting_evidence_span", None)
            link["verification_status"] = "HUMAN_VERIFIED"
        path = self._write("selfverify.json", json.dumps(payload, ensure_ascii=False))
        code, out, _ = _run(["--mode", "json", "--input", path])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self.assertEqual(data["stats"]["link_count"], 0)

    def test_json_mode_with_valid_spans_still_works(self):
        code, out, _ = _run(["--mode", "json", "--input", self._json_case()])
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(json.loads(out)["stats"]["link_count"], 3)


class TestPartialFlag(CliTestCase):
    """P2：CLI 新增 ``partial`` / ``orphan_claim_ids`` / ``orphan_claim_count``
    / ``rejected_count``。

    契约要点（不得互相替代）：

    * ``ok`` = 流程是否成功完成，**保留 T1 语义**，不因拒绝项改成 ``false``；
    * ``partial`` = 结果是否含拒绝项或孤立 Claim；
    * ``partial=true`` 不代表可发布，也不改变退出码（仍为 ``EXIT_OK``）。
    """

    # -- 1. 完整正常：无 rejected、无孤立 Claim -------------------------

    def test_full_normal_payload_is_not_partial(self):
        code, out, _ = _run(["--mode", "json", "--input", self._json_case()])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self.assertTrue(data["ok"], "ok 语义不得被 partial 改写")
        self.assertFalse(data["partial"])
        self.assertEqual(data["rejected_count"], 0)
        self.assertEqual(data["rejected_items"], [])
        self.assertEqual(data["orphan_claim_ids"], [])
        self.assertEqual(data["orphan_claim_count"], 0)
        self.assertEqual(data["stats"]["orphan_claim_count"], 0)
        self.assertEqual(data["stats"]["link_count"], 3)

    # -- 2. 有 rejected（同时产生孤立 Claim）---------------------------

    def test_rejected_items_set_partial(self):
        payload = fixtures.manual_payload()
        for link in payload["links"]:
            link.pop("supporting_evidence_span", None)
        path = self._write("nospan.json", json.dumps(payload, ensure_ascii=False))
        code, out, _ = _run(["--mode", "json", "--input", path])
        self.assertEqual(code, EXIT_OK, "条目级拒绝不得改变退出码")
        data = json.loads(out)
        self.assertTrue(data["ok"], "ok 仍表示流程成功完成")
        self.assertTrue(data["partial"])
        self.assertEqual(data["rejected_count"], 3)
        self.assertEqual(len(data["rejected_items"]), 3)
        self.assertEqual(data["stats"]["link_count"], 0)
        # 三条 link 全被拒 → c1 没有任何有效关联 → 孤立。
        self.assertEqual(data["orphan_claim_ids"], ["c1"])
        self.assertEqual(data["orphan_claim_count"], 1)
        self.assertEqual(data["stats"]["orphan_claim_count"], 1)

    # -- 3. 无 rejected 但有孤立 Claim ---------------------------------

    def test_orphan_claim_without_rejections_sets_partial(self):
        payload = fixtures.manual_payload()
        payload["links"] = []  # 人工根本没提供证据，不属于「被拒绝」
        path = self._write("nolinks.json", json.dumps(payload, ensure_ascii=False))
        code, out, _ = _run(["--mode", "json", "--input", path])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertTrue(data["partial"], "只有孤立 Claim 也必须标记 partial")
        self.assertEqual(data["rejected_count"], 0, "无拒绝项")
        self.assertEqual(data["rejected_items"], [])
        self.assertEqual(data["orphan_claim_ids"], ["c1"])
        self.assertEqual(data["orphan_claim_count"], 1)

    # -- 4. 两者兼有 ---------------------------------------------------

    def test_rejected_and_orphan_together(self):
        payload = fixtures.manual_payload()
        # c2：完全没有任何 link 的第二个 Claim。
        payload["claims"].append(
            {
                "claim_id": "c2",
                "claim_text": "另一条没有证据支撑的主张",
                "claim_evidence_model": "FACT_ABOUT_WORLD",
                "elements": [
                    {
                        "element_id": "e3",
                        "element_type": "ACTION",
                        "value": "无证据动作",
                    }
                ],
            }
        )
        # 只留一条 link，并把它的 span 改成原文中不存在的字符串 → 被拒绝。
        payload["links"] = [payload["links"][0]]
        payload["links"][0]["supporting_evidence_span"] = "这段话并不存在于原文之中"
        path = self._write("mixed.json", json.dumps(payload, ensure_ascii=False))
        code, out, _ = _run(["--mode", "json", "--input", path])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertTrue(data["partial"])
        self.assertEqual(data["rejected_count"], 1)
        self.assertIn("V-1", data["rejected_items"][0]["reason"])
        # c1 因唯一 link 被拒而孤立；c2 从未有 link。按 ID 升序输出。
        self.assertEqual(data["orphan_claim_ids"], ["c1", "c2"])
        self.assertEqual(data["orphan_claim_count"], 2)
        self.assertEqual(data["stats"]["claim_count"], 2)
        self.assertEqual(data["stats"]["link_count"], 0)

    # -- 5. 非 JSON 模式没有图，partial 恒为 false ----------------------

    def test_non_graph_mode_is_not_partial(self):
        code, out, _ = _run(
            ["--mode", "title", "--title", "曼城 115 项指控", "--as-of", "2026-11-09"]
        )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertFalse(data["partial"])
        self.assertEqual(data["rejected_count"], 0)
        self.assertEqual(data["orphan_claim_ids"], [])
        self.assertEqual(data["orphan_claim_count"], 0)

    # -- 6. 被整份拒绝时不产生 partial 载荷 -----------------------------

    def test_whole_file_rejection_keeps_exit_code_2(self):
        payload = fixtures.manual_payload()
        payload["claims"][0]["level"] = "E0"
        path = self._write("forbidden.json", json.dumps(payload, ensure_ascii=False))
        code, out, err = _run(["--mode", "json", "--input", path])
        self.assertEqual(code, EXIT_VALIDATION)
        self.assertEqual(out, "", "整份拒绝不写成功载荷")
        self.assertIn("V-8", err)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
