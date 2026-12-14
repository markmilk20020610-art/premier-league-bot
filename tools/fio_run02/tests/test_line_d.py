"""D 线测试：基线工具。

在临时目录里造一个假仓库来测，不碰真实开发仓，
避免测试自己制造差异（那会让"零修改"的验证失去意义）。
"""

import json
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

from tools.fio_run02.line_d import make_baseline, verify_baseline


class BaselineTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="fio_baseline_")
        self.root = pathlib.Path(self._tmp.name)
        self.repo = self.root / "repo"
        self.out = self.root / "out"
        self.repo.mkdir()
        self.out.mkdir()
        (self.repo / "a.py").write_text("print(1)\n", encoding="utf-8")
        (self.repo / "b.txt").write_text("hello\n", encoding="utf-8")
        (self.repo / "sub").mkdir()
        (self.repo / "sub" / "c.md").write_text("# c\n", encoding="utf-8")
        # 应被排除
        (self.repo / "__pycache__").mkdir()
        (self.repo / "__pycache__" / "x.pyc").write_bytes(b"\x00")
        (self.repo / ".git").mkdir()
        (self.repo / ".git" / "HEAD").write_text("ref\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _mkl(self, label="T"):
        base = self.out / "base"
        code = make_baseline.main(["--repo", str(self.repo), "--out", str(base),
                                   "--label", label])
        self.assertEqual(code, 0)
        return pathlib.Path(str(base) + ".json")

    # ---- 生成 ----
    def test_01_baseline_records_relative_paths_and_hashes(self):
        j = self._mkl()
        data = json.loads(j.read_text(encoding="utf-8"))
        self.assertEqual(set(data["files"]), {"a.py", "b.txt", "sub/c.md"})
        for rel, info in data["files"].items():
            self.assertFalse(rel.startswith("/"), "必须是相对路径")
            self.assertEqual(len(info["sha256"]), 64)
            self.assertGreater(info["size"], 0)

    def test_02_excludes_git_and_pycache(self):
        j = self._mkl()
        data = json.loads(j.read_text(encoding="utf-8"))
        self.assertFalse(any("__pycache__" in k for k in data["files"]))
        self.assertFalse(any(k.startswith(".git/") for k in data["files"]))
        self.assertIn(".git", data["meta"]["excludes"])

    def test_03_writes_both_json_and_text(self):
        base = self.out / "b2"
        make_baseline.main(["--repo", str(self.repo), "--out", str(base)])
        self.assertTrue(pathlib.Path(str(base) + ".json").is_file())
        txt = pathlib.Path(str(base) + ".txt").read_text(encoding="utf-8")
        self.assertIn("# format=<sha256>", txt)
        self.assertIn("a.py", txt)

    def test_04_refuses_output_inside_repo(self):
        code = make_baseline.main(["--repo", str(self.repo),
                                   "--out", str(self.repo / "base")])
        self.assertEqual(code, make_baseline.EXIT_USAGE)
        self.assertFalse((self.repo / "base.json").exists(), "拒绝时不得留下输出")

    # ---- 校验 ----
    def test_05_clean_when_nothing_changed(self):
        j = self._mkl()
        code = verify_baseline.main(["--baseline", str(j), "--repo", str(self.repo),
                                     "--out", str(self.out / "v")])
        self.assertEqual(code, 0)

    def test_06_detects_added(self):
        j = self._mkl()
        (self.repo / "new.py").write_text("x=1\n", encoding="utf-8")
        code = verify_baseline.main(["--baseline", str(j), "--repo", str(self.repo),
                                     "--out", str(self.out / "v2")])
        self.assertEqual(code, 1)
        diff = json.loads((self.out / "v2-diff.json").read_text(encoding="utf-8"))
        self.assertIn("new.py", diff["added"])
        self.assertEqual(diff["verdict"], "ADDED_ONLY")

    def test_07_detects_modified_with_both_hashes(self):
        j = self._mkl()
        (self.repo / "a.py").write_text("print(2)\n", encoding="utf-8")
        code = verify_baseline.main(["--baseline", str(j), "--repo", str(self.repo),
                                     "--out", str(self.out / "v3")])
        self.assertEqual(code, 1)
        diff = json.loads((self.out / "v3-diff.json").read_text(encoding="utf-8"))
        self.assertEqual(diff["modified"][0]["path"], "a.py")
        self.assertNotEqual(diff["modified"][0]["baseline_sha256"],
                            diff["modified"][0]["current_sha256"])
        self.assertEqual(diff["verdict"], "CHANGED")

    def test_08_detects_deleted(self):
        j = self._mkl()
        (self.repo / "b.txt").unlink()
        code = verify_baseline.main(["--baseline", str(j), "--repo", str(self.repo),
                                     "--out", str(self.out / "v4")])
        self.assertEqual(code, 1)
        diff = json.loads((self.out / "v4-diff.json").read_text(encoding="utf-8"))
        self.assertEqual(diff["deleted"], ["b.txt"])

    def test_09_allow_added_flag(self):
        j = self._mkl()
        (self.repo / "new.py").write_text("x=1\n", encoding="utf-8")
        code = verify_baseline.main(["--baseline", str(j), "--repo", str(self.repo),
                                     "--out", str(self.out / "v5"), "--allow-added"])
        self.assertEqual(code, 0)

    def test_10_self_check_reports_stable(self):
        j = self._mkl()
        verify_baseline.main(["--baseline", str(j), "--repo", str(self.repo),
                              "--out", str(self.out / "v6")])
        diff = json.loads((self.out / "v6-diff.json").read_text(encoding="utf-8"))
        self.assertTrue(diff["self_check"]["stable"], "扫描两次结果不一致")

    def test_11_tool_never_writes_into_repo(self):
        """工具只读：校验一轮后仓库文件集合不变。"""
        j = self._mkl()
        before = sorted(p.as_posix() for p in self.repo.rglob("*") if p.is_file())
        verify_baseline.main(["--baseline", str(j), "--repo", str(self.repo),
                              "--out", str(self.out / "v7")])
        after = sorted(p.as_posix() for p in self.repo.rglob("*") if p.is_file())
        self.assertEqual(before, after)

    def test_12_output_inside_repo_is_refused(self):
        j = self._mkl()
        code = verify_baseline.main(["--baseline", str(j), "--repo", str(self.repo),
                                     "--out", str(self.repo / "v")])
        self.assertEqual(code, verify_baseline.EXIT_USAGE)

    def test_13_missing_baseline_returns_usage_error(self):
        code = verify_baseline.main(["--baseline", str(self.out / "nope.json"),
                                     "--repo", str(self.repo)])
        self.assertEqual(code, verify_baseline.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
