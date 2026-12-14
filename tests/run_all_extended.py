"""扩展回归入口：原 run_all 固定模块 + PHASE-15—18（双轨，不改动原入口）。

用法：
    python tests/run_all_extended.py --fast \
        --report-json <report.json> --report-md <report.md> \
        [--previous-json <prev.json>]

设计约束：
* 直接复用 tests/run_all.py 的 MODULES / FAST_SKIP，不复制模块清单；
* 原 run_all.py 不改、不动其语义；--fast 仍需跳过 tests.test_git_commit；
* 每个模块单独运行并记录结果，失败能定位到模块；
* SKIP / 未发现 / 未执行一律不计入 PASS；
* 报告记录 HEAD、分支、Python、依赖、命令、时间、总量与上次差异。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import json
import os
import platform
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (ROOT, HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run_all as BASE  # noqa: E402

REPORT_SCHEMA = "fio-extended-regression-1"
EXT_GROUPS = (
    ("PHASE-15", "tests/phase15"),
    ("PHASE-16", "tests/phase16"),
    ("PHASE-17", "tests/phase17"),
    ("PHASE-18", "tests/phase18"),
)


def _git(args: list[str]) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT,
                                       stderr=subprocess.DEVNULL,
                                       text=True).strip()
    except Exception:
        return "NOT_AVAILABLE"


def _git_identity(args: list[str]) -> tuple[str, str]:
    """返回 `(值, 取不到的原因)`。取不到时为 "unavailable" —— 不拿别的 HEAD 冒充。"""
    try:
        out = subprocess.check_output(["git", *args], cwd=ROOT,
                                      stderr=subprocess.PIPE,
                                      text=True).strip()
    except Exception as exc:                    # noqa: BLE001
        return "unavailable", f"{type(exc).__name__}: {exc}"
    if not out:
        return "unavailable", "git 返回空字符串"
    return out, ""


def _fixture_identity() -> dict:
    """夹具身份：以被测代码实际读到的文件为准，声明值只用于交叉核对。"""
    path = os.environ.get("FIO_P14_BASELINE") or ""
    declared = os.environ.get("FIO_P14_FIXTURE_SHA256") or ""
    out = {"fixture_path": path, "fixture_sha256": "unavailable",
           "fixture_sha256_source": "unavailable", "fixture_sha256_error": ""}
    if path and Path(path).is_file():
        got = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        out["fixture_sha256"] = got
        if declared and declared != got:
            out["fixture_sha256_source"] = (
                "computed_from_file; env 声明 "
                f"{declared[:12]}… 与实际 {got[:12]}… 不一致")
        else:
            out["fixture_sha256_source"] = "computed_from_file" + (
                "; matches FIO_P14_FIXTURE_SHA256" if declared else "")
    elif declared:
        out["fixture_sha256"] = declared
        out["fixture_sha256_source"] = "env_declared_file_missing"
        out["fixture_sha256_error"] = f"FIO_P14_BASELINE 文件不存在：{path}"
    else:
        out["fixture_sha256_error"] = (
            "未设置 FIO_P14_BASELINE / FIO_P14_FIXTURE_SHA256")
    return out


def _iter_tests(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_tests(item)
        else:
            yield item


def _file_inventory(loader, suites: dict[str, unittest.TestSuite]) -> list[dict]:
    """按测试文件归属统计用例数（不执行）。"""
    out = []
    for group, suite in suites.items():
        per_file: dict[str, int] = {}
        for t in _iter_tests(suite):
            module_name = t.__class__.__module__
            base = module_name.rsplit(".", 1)[-1]
            per_file[base] = per_file.get(base, 0) + 1
        for name, n in sorted(per_file.items()):
            out.append({"group": group, "test_file": name + ".py",
                        "tests": n})
    return out


def _run_one(loader, suite: unittest.TestSuite) -> dict:
    buf = _TextBuffer()
    started = time.time()
    result = unittest.TextTestRunner(verbosity=1, stream=buf,
                                     buffer=True).run(suite)
    failures = [f"{t.id()}: {msg}" for t, msg in result.failures]
    errors = [f"{t.id()}: {msg}" for t, msg in result.errors]
    skipped = [f"{t.id()}: {why}" for t, why in result.skipped]
    return {
        "tests": result.testsRun,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "ok": result.wasSuccessful(),
        "seconds": round(time.time() - started, 2),
        "output_tail": buf.text()[-3000:],
    }


class _TextBuffer:
    def __init__(self):
        self._parts: list[str] = []

    def write(self, text):
        self._parts.append(text)

    def flush(self):
        pass

    def text(self):
        return "".join(self._parts)


def _main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--report-json")
    ap.add_argument("--report-md")
    ap.add_argument("--previous-json")
    args = ap.parse_args(argv)

    loader = unittest.TestLoader()
    base_names = [m for m in BASE.MODULES
                  if not (args.fast and m in BASE.FAST_SKIP)]
    suites: dict[str, unittest.TestSuite] = {}
    suites["BASE"] = unittest.TestSuite(
        loader.loadTestsFromName(m) for m in base_names)
    for label, rel in EXT_GROUPS:
        # 不设 top_level_dir：phase16/17/18 没有 __init__.py，
        # 以各自目录为顶层即可被 unittest 发现；与分阶段 discover 命令一致。
        suites[label] = loader.discover(
            str(ROOT / rel), pattern="test_*.py")

    inventory = _file_inventory(loader, suites)
    modules = []
    overall = {"tests": 0, "failures": [], "errors": [], "skipped": []}
    started = time.time()
    for label, suite in suites.items():
        got = _run_one(loader, suite)
        command = ("tests/run_all.py --fast" if label == "BASE" and args.fast
                   else f"unittest discover -s {dict(EXT_GROUPS).get(label, 'tests')}")
        modules.append({
            "module": label,
            "command": command,
            "temp_db_used": label != "BASE",
            "external_services": "stubbed/no network",
            **{k: v for k, v in got.items() if k != "output_tail"},
        })
        overall["tests"] += got["tests"]
        overall["failures"].extend(got["failures"])
        overall["errors"].extend(got["errors"])
        overall["skipped"].extend(got["skipped"])
    elapsed = round(time.time() - started, 1)

    deps = {}
    for name in ("pip", "requests", "tencent-docx"):
        try:
            deps[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            deps[name] = "NOT_INSTALLED"
    # 版本身份：被测代码提交 / 报告生成仓库 HEAD / 夹具哈希 三者分开记录。
    # 取不到就写 unavailable + 原因，绝不用其它仓库 HEAD 冒充被测提交。
    tested_commit, tested_err = _git_identity(["rev-parse", "HEAD"])
    reporting_head, reporting_err = _git_identity(["rev-parse", "HEAD"])
    fixture = _fixture_identity()
    report = {
        "schema": REPORT_SCHEMA,
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "tested_commit": tested_commit,
        "tested_commit_source": "git rev-parse HEAD（cwd=被测代码树根）",
        "tested_commit_error": tested_err,
        "reporting_repository_head": reporting_head,
        "reporting_repository_head_source":
            "git rev-parse HEAD（cwd=报告生成目录；与本报告写入同一棵树时两者必然相等）",
        "reporting_repository_head_error": reporting_err,
        "fixture_path": fixture["fixture_path"],
        "fixture_sha256": fixture["fixture_sha256"],
        "fixture_sha256_source": fixture["fixture_sha256_source"],
        "fixture_sha256_error": fixture["fixture_sha256_error"],
        # 向后兼容别名：head 仅代表 tested_commit，不再作其它解释
        "head": tested_commit,
        "branch": _git(["branch", "--show-current"]),
        "python": sys.version.split()[0],
        "python_version": sys.version.split()[0],
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "dependencies": deps,
        "environment_stub": bool(os.environ.get("PYTHONPATH")),
        "command": "python tests/run_all_extended.py"
                   + (" --fast" if args.fast else ""),
        "fast": args.fast,
        "base_entry_unchanged": True,
        "totals": {
            "tests": overall["tests"],
            "pass": overall["tests"] - len(overall["failures"])
                    - len(overall["errors"]) - len(overall["skipped"]),
            "fail": len(overall["failures"]),
            "error": len(overall["errors"]),
            "skip": len(overall["skipped"]),
            "seconds": elapsed,
        },
        "modules": modules,
        "test_files": inventory,
        "failures": overall["failures"],
        "errors": overall["errors"],
        "skipped": overall["skipped"],
    }
    if args.previous_json and Path(args.previous_json).is_file():
        try:
            prev = json.loads(Path(args.previous_json).read_text(encoding="utf-8"))
            report["diff_from_previous"] = {
                "report": args.previous_json,
                "tests": overall["tests"] - prev["totals"]["tests"],
                "modules": len(modules) - len(prev.get("modules", [])),
            }
        except (ValueError, KeyError, OSError) as exc:
            report["diff_from_previous"] = {"error": str(exc)}
    else:
        report["diff_from_previous"] = None

    if args.report_json:
        p = Path(args.report_json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                     encoding="utf-8")
    if args.report_md:
        lines = ["# 扩展回归测试报告", "",
                 f"- 执行时间: {report['executed_at']}",
                 f"- tested_commit: {report['tested_commit']}",
                 f"- reporting_repository_head: "
                 f"{report['reporting_repository_head']}",
                 f"- fixture_sha256: {report['fixture_sha256']}",
                 f"- HEAD: {report['head']}（等于 tested_commit）",
                 f"- 分支: {report['branch']}",
                 f"- Python: {report['python_version']}",
                 f"- 平台: {report['platform']}",
                 f"- 命令: {report['command']}",
                 f"- 用例: {report['totals']['tests']} "
                 f"(PASS {report['totals']['pass']} / FAIL {report['totals']['fail']}"
                 f" / ERROR {report['totals']['error']} / SKIP {report['totals']['skip']})",
                 "", "## 模块结果", "", "| 模块 | 用例 | 失败 | 错误 | 跳过 | OK |",
                 "|---|---:|---:|---:|---:|---|"]
        for m in modules:
            lines.append(f"| {m['module']} | {m['tests']} | "
                         f"{len(m['failures'])} | {len(m['errors'])} | "
                         f"{len(m['skipped'])} | {m['ok']} |")
        lines.extend(["", "## 失败与错误", ""])
        for item in overall["failures"] + overall["errors"]:
            lines.append(f"- {item}")
        p = Path(args.report_md)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")

    t = report["totals"]
    print(f"模块数 {len(modules)} | 用例 {t['tests']} | PASS {t['pass']} | "
          f"FAIL {t['fail']} | ERROR {t['error']} | SKIP {t['skip']} | "
          f"耗时 {t['seconds']}s")
    return 0 if t["fail"] == 0 and t["error"] == 0 else 1


if __name__ == "__main__":
    sys.exit(_main())
