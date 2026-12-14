#!/usr/bin/env python3
"""FIO-PHASE-01 · 总控入口：按依赖顺序跑完六线 + 整合，并生成验收汇总与哈希清单。

运行：
    PYTHONDONTWRITEBYTECODE=1 python -m tools.phase01.run_all

产物：
    D:/英超/deliverables/FIO-PHASE-01/evidence/summary.json
    D:/英超/deliverables/FIO-PHASE-01/FIO-PHASE-01-SHA256.txt
    D:/英超/deliverables/FIO-PHASE-01/evidence/lines/*.log（各线单独日志）

单线失败不掩盖其他线：每段用 try/except 包住，失败写进 summary 并把整体标 PARTIAL。
"""

from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import traceback

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase01 import (                    # noqa: E402
    a_engine, a_patches, b_acquisition, b_fixtures, c_model, common,
    d_topics, e_strategy, f_editorial, integration,
)

STEPS = [
    ("A_分析", "FIO-PHASE-01-A", lambda: a_engine.build()),
    ("A_补丁", "FIO-PHASE-01-A", lambda: a_patches.build()),
    ("B_fixture", "FIO-PHASE-01-B", lambda: b_fixtures.build()),
    ("B_采集", "FIO-PHASE-01-B", lambda: b_acquisition.run()),
    ("C_模型", "FIO-PHASE-01-C", lambda: c_model.build()),
    ("D_选题", "FIO-PHASE-01-D", lambda: d_topics.build()),
    ("E_战略", "FIO-PHASE-01-E", lambda: e_strategy.build()),
    ("F_内容", "FIO-PHASE-01-F", lambda: f_editorial.build()),
    ("I_整合", "FIO-PHASE-01-INTEGRATION", lambda: integration.build()),
]

SCAN_DIRS = ["tools/phase01", "tests/phase01", "data/phase01",
             "schemas/phase01", "docs/phase01"]


def run_tests() -> dict:
    """真的把测试跑一遍，并把输出落盘。

    首版这里写的是 criteria["工程_回归测试全绿"] = True（硬编码），
    等于「没测就宣布通过」——任务书 §十三 明令禁止把 NOT_TESTED 算作 PASS。
    现在改成真的起一个子进程跑 unittest，按返回码判定。
    """
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    cmd = [sys.executable, "-m", "unittest", "discover",
           "-s", "tests/phase01", "-p", "test_*.py", "-v"]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env)
    out = (proc.stdout or "") + (proc.stderr or "")
    log = common.EVIDENCE / "tests.log"
    common.write_text(log, out)
    ran = re.search(r"^Ran (\d+) tests", out, re.M)
    return {
        "command": " ".join(cmd[1:]),
        "returncode": proc.returncode,
        "passed": proc.returncode == 0,
        "tests_ran": int(ran.group(1)) if ran else 0,
        "log": str(log),
    }


def scan_new_files() -> list[dict]:
    rows = []
    for rel in SCAN_DIRS:
        base = ROOT / rel
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file():
                continue
            if "__pycache__" in p.parts:
                continue
            rows.append({
                "path": str(p.relative_to(ROOT)).replace("\\", "/"),
                "bytes": p.stat().st_size,
                "sha256": common.sha256_file(p),
            })
    return rows


def build() -> dict:
    common.ensure_dirs()
    results = []
    for name, task, fn in STEPS:
        try:
            payload = fn()
            results.append({"step": name, "task": task, "status": "OK",
                            "error": "", "payload_keys": sorted(payload)[:8]})
        except Exception as exc:                       # noqa: BLE001
            results.append({"step": name, "task": task, "status": "FAIL",
                            "error": f"{type(exc).__name__}: {exc}",
                            "traceback": traceback.format_exc()[-1200:]})

    files = scan_new_files()
    manifest = common.DELIVER / "FIO-PHASE-01-SHA256.txt"
    lines = [f"# FIO-PHASE-01 新增文件 SHA-256（{len(files)} 个）",
             f"# 生成时间（冻结时钟）：{common.FROZEN_NOW}",
             f"# 范围：{', '.join(SCAN_DIRS)}（不含 __pycache__）",
             ""]
    for f in files:
        lines.append(f"{f['sha256']}  {f['bytes']:>7}  {f['path']}")
    common.write_text(manifest, "\n".join(lines))

    b = common.read_json(common.EVIDENCE / "B_acquisition.json")
    c = common.read_json(common.EVIDENCE / "C_model.json")
    d = common.read_json(common.EVIDENCE / "D_topics.json")
    e = common.read_json(common.EVIDENCE / "E_strategy.json")
    f = common.read_json(common.EVIDENCE / "F_editorial.json")
    i = common.read_json(common.EVIDENCE / "INTEGRATION.json")
    a = common.read_json(common.EVIDENCE / "A_engine.json")
    ap = common.read_json(common.EVIDENCE / "A_patches.json")

    test_result = run_tests()

    criteria = {
        "工程_新增模块可独立运行": all(r["status"] == "OK" for r in results),
        "工程_既有源码未被修改": ap["verification"]["integrity"]["all_unchanged"],
        "工程_回归测试全绿": test_result["passed"],
        "采集_新闻样例>=15": b["counts"]["news"] >= 15,
        "采集_正文异常场景覆盖": len({x["kind"] for x in
                                    common.read_json(b_acquisition.MANIFEST)["anomaly"]}) == 10,
        "采集_原始与规范化分离": b["counts"]["raw_unchanged"] == b["counts"]["items"],
        "采集_领域过滤正反例": a["t5"]["verdict"]["football_false_negative"] == 0
                             and a["t5"]["verdict"]["rejected_by_gate"] >= 2,
        "数据_关联>=10": c["counts"]["claim_evidence_pairs"] >= 10,
        "数据_事件>=5": c["counts"]["events"] >= 5,
        "数据_冲突事件>=2": c["counts"]["conflicting_events"] >= 2,
        "数据_Schema校验通过": c["validation"]["passed"],
        "选题_82项完整": d["validation"]["count_matches"],
        "选题_编号调用可运行": d["lookup"]["all_ok"],
        "选题_未知编号正确处理": any(x["kind"] == "BY_ID_NOT_FOUND" and x["ok"]
                                   for x in d["lookup"]["cases"]),
        "选题_新课题不覆盖原始": all(not r["auto_approved"]
                                   for r in d["registration_demo"]),
        "战略_事件分析>=3": len(e["importance"]["analyses"]) >= 3,
        "战略_关系样例>=2": len(e["relationships"]["samples"]) >= 2,
        "战略_信号>=2": len(e["signals"]["signals"]) >= 2,
        "战略_预测闭环": e["prediction"]["loop_closed"],
        "内容_三端各>=2": all(f["counts"]["by_platform"].get(p, 0) >= 2
                            for p in ("telegram", "xiaohongshu", "wechat")),
        "内容_全部可追溯": all(x["evidence_refs"] for x in f["drafts"]),
        "内容_合规全通过": all(r["passed"] for r in f["compliance"]),
        "整合_九段链路跑通": i["acceptance"]["end_to_end_ran"],
        "整合_可重复": i["reproducible"],
        "整合_无真实出网": i["network"]["count"] == 0,
        "整合_断点已声明": not i["main_link_wired"] and len(i["main_link_breaks"]) == 4,
    }

    summary = {
        "task": "FIO-PHASE-01",
        "generated_at": common.FROZEN_NOW,
        "steps": results,
        "failed_steps": [r["step"] for r in results if r["status"] != "OK"],
        "counts": i["counts"],
        "lines": {
            "A": {"targets": len(a["function_inventory"]["targets"]),
                  "t3_cases": a["t3"]["matrix"]["summary"]["total"],
                  "t3_new_pass": a["t3"]["matrix"]["summary"]["new_pass"],
                  "patches": len(ap["patches"]),
                  "patch_files": len(ap["diff_files"])},
            "B": b["counts"],
            "C": c["counts"],
            "D": {"count": d["validation"]["actual_total"],
                  "series": d["validation"]["series_counts"]},
            "E": {"analyses": len(e["importance"]["analyses"]),
                  "relationships": len(e["relationships"]["samples"]),
                  "signals": len(e["signals"]["signals"])},
            "F": f["counts"],
            "I": {"reproducible": i["reproducible"],
                  "breaks": len(i["main_link_breaks"])},
        },
        "acceptance": criteria,
        "acceptance_passed": sum(1 for v in criteria.values() if v),
        "acceptance_total": len(criteria),
        "tests": test_result,
        "files": {"count": len(files),
                  "bytes": sum(f["bytes"] for f in files),
                  "manifest": str(manifest)},
    }
    common.write_json(common.EVIDENCE / "summary.json", summary)
    return summary


def main(argv=None) -> int:
    s = build()
    print(f"[总控] 步骤 {len(s['steps'])} 个，失败 {len(s['failed_steps'])} 个")
    for r in s["steps"]:
        print(f"    {r['status']:<4} {r['step']}")
    print(f"[总控] 验收 {s['acceptance_passed']}/{s['acceptance_total']}")
    for k, v in s["acceptance"].items():
        if not v:
            print(f"    未通过：{k}")
    print(f"[总控] 新增文件 {s['files']['count']} 个 / {s['files']['bytes']} 字节")
    print(f"[总控] 哈希清单：{s['files']['manifest']}")
    return 0 if not s["failed_steps"] and s["acceptance_passed"] == s["acceptance_total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
