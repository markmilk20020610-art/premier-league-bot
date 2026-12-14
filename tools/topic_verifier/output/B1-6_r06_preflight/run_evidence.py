"""R-06 T3 前置自检与 Dry Run —— 证据采集器（离线 / 只读 / 排他落盘）。

用途
----
按 T3_START_GATE_AND_KNOWN_LIMITATIONS.md §6.6.1 的要求，对两份 B1-6 驱动脚本
执行 ``--self-test`` 与 ``--dry-run``，并保存原始执行结果。

安全设计
--------
* 子进程环境强制剔除 ``TV_INCLUDE_NETWORK``（即使外部已设置）。
* 绝不传递 ``--execute``。
* 每类命令执行两次：
  - PRIMARY  ：与文档一致的原样命令（作为正式证据）；
  - GUARDED  ：同一命令 + PYTHONPATH 注入 sitecustomize 阻断 socket，
               用于**经验性**证明该代码路径未创建任何套接字。
* 证据文件以 ``open(path, "x")`` 排他创建，已存在即中止，绝不覆盖。
* 全程不写入仓库源码区、不写正式情报数据、不触发 Telegram。

本文件本身位于 git 忽略的 output 目录，属本地证据，不构成对外发布位置。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

EVID_DIR = Path(r"D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_r06_preflight")
GUARD_DIR = EVID_DIR / "_socket_guard"
OUT_DIR = Path(r"D:\tmp")
REPO_OUTPUT = Path(r"D:\yuewei-intelligence-dev\tools\topic_verifier\output")

SCRIPTS = {
    "round2": Path(r"D:\tmp\b1_6_round2_probe.py"),
    "round3_pdf": Path(r"D:\tmp\b1_6_round3_pdf_probe.py"),
}

GUARD_SRC = '''"""R-06 preflight socket guard: any real network attempt raises immediately."""
import socket


def _deny(*args, **kwargs):
    raise RuntimeError("NETWORK_BLOCKED_BY_R06_PREFLIGHT_GUARD")


socket.socket.connect = _deny
socket.socket.connect_ex = _deny
socket.create_connection = _deny
socket.getaddrinfo = _deny
'''


def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot(root: Path, recursive: bool = False, exclude_prefix: str | None = None) -> dict:
    """记录目录快照（相对路径 -> 大小+mtime），用于证明未生成新文件。

    ``exclude_prefix`` 用于排除证据目录自身，避免把证据文件误计为「新增产物」。
    """
    snap: dict[str, str] = {}
    if not root.exists():
        return snap
    it = root.rglob("*") if recursive else root.glob("*")
    for p in sorted(it):
        try:
            if not p.is_file():
                continue
            rel = str(p.relative_to(root)).replace("\\", "/")
            if exclude_prefix and rel.startswith(exclude_prefix):
                continue
            st = p.stat()
            snap[rel] = f"{st.st_size}|{int(st.st_mtime)}"
        except OSError:
            snap[str(p).replace("\\", "/")] = "<stat-error>"
    return snap


def write_exclusive(path: Path, text: str) -> None:
    with open(path, "x", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def run_one(key: str, script: Path, flag: str, guarded: bool) -> dict:
    """执行单次命令并返回完整证据字典。"""
    cmd = [sys.executable, str(script), flag]
    env = {k: v for k, v in os.environ.items() if k != "TV_INCLUDE_NETWORK"}
    injected: dict[str, str] = {}
    if guarded:
        env["PYTHONPATH"] = str(GUARD_DIR)
        injected["PYTHONPATH"] = str(GUARD_DIR)

    before_tmp = snapshot(OUT_DIR)
    before_out = snapshot(REPO_OUTPUT, recursive=True, exclude_prefix="B1-6_r06_preflight/")
    before_sha = sha256_of(script)

    started = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=r"D:\yuewei-intelligence-dev",
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    finished = datetime.now(timezone.utc)

    after_tmp = snapshot(OUT_DIR)
    after_out = snapshot(REPO_OUTPUT, recursive=True, exclude_prefix="B1-6_r06_preflight/")
    after_sha = sha256_of(script)

    new_tmp = sorted(set(after_tmp) - set(before_tmp))
    new_out = sorted(set(after_out) - set(before_out))

    return {
        "evidence_key": key,
        "mode": "GUARDED" if guarded else "PRIMARY",
        "phase": "self-test" if flag == "--self-test" else "dry-run",
        "script_path": str(script),
        "script_bytes": script.stat().st_size,
        "script_sha256_before": before_sha,
        "script_sha256_after": after_sha,
        "script_unchanged": before_sha == after_sha,
        "command": cmd,
        "command_line": " ".join(cmd),
        "cwd": r"D:\yuewei-intelligence-dev",
        "env_TV_INCLUDE_NETWORK": None,
        "env_injected": injected,
        "python_executable": sys.executable,
        "python_version": sys.version.split()[0],
        "started_at_utc": started.isoformat(),
        "finished_at_utc": finished.isoformat(),
        "duration_ms": elapsed_ms,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "files_created_in_D_tmp": new_tmp,
        "files_created_in_repo_output": new_out,
    }


def main() -> int:
    if not EVID_DIR.exists():
        print("证据目录不存在，中止", file=sys.stderr)
        return 3

    # 1) 写入 socket 守护（排他）
    GUARD_DIR.mkdir(parents=False, exist_ok=False)
    write_exclusive(GUARD_DIR / "sitecustomize.py", GUARD_SRC)

    # 2) 脚本身份预检
    identity = {}
    for k, p in SCRIPTS.items():
        identity[k] = {
            "path": str(p),
            "exists": p.exists(),
            "bytes": p.stat().st_size if p.exists() else None,
            "sha256": sha256_of(p) if p.exists() else None,
            "lines": len(p.read_text(encoding="utf-8").splitlines()) if p.exists() else None,
        }
    if not all(v["exists"] for v in identity.values()):
        print("脚本缺失，中止", file=sys.stderr)
        return 3

    write_exclusive(
        EVID_DIR / "00_script_identity.json",
        json.dumps(identity, ensure_ascii=False, indent=2) + "\n",
    )

    # 3) 顺序执行：self-test 先，dry-run 后（严格遵循 §6.6.1 顺序）
    plan = [
        ("01_round2_self_test_PRIMARY", "round2", "--self-test", False),
        ("02_round2_self_test_GUARDED", "round2", "--self-test", True),
        ("03_round2_dry_run_PRIMARY", "round2", "--dry-run", False),
        ("04_round2_dry_run_GUARDED", "round2", "--dry-run", True),
        ("05_round3_self_test_PRIMARY", "round3_pdf", "--self-test", False),
        ("06_round3_self_test_GUARDED", "round3_pdf", "--self-test", True),
        ("07_round3_dry_run_PRIMARY", "round3_pdf", "--dry-run", False),
        ("08_round3_dry_run_GUARDED", "round3_pdf", "--dry-run", True),
    ]

    results = []
    for key, skey, flag, guarded in plan:
        rec = run_one(key, SCRIPTS[skey], flag, guarded)
        results.append(rec)
        write_exclusive(
            EVID_DIR / f"{key}.json",
            json.dumps(rec, ensure_ascii=False, indent=2) + "\n",
        )
        print(
            f"{key:34s} rc={rec['returncode']} {rec['duration_ms']:>6d}ms "
            f"new_tmp={len(rec['files_created_in_D_tmp'])} new_out={len(rec['files_created_in_repo_output'])}"
        )

    # 4) 汇总（排他）
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": sys.version.split()[0],
        "runs": [
            {
                "key": r["evidence_key"],
                "mode": r["mode"],
                "phase": r["phase"],
                "returncode": r["returncode"],
                "duration_ms": r["duration_ms"],
                "script_sha256": r["script_sha256_before"],
                "script_unchanged": r["script_unchanged"],
                "files_created": r["files_created_in_D_tmp"] + r["files_created_in_repo_output"],
            }
            for r in results
        ],
        "all_returncode_zero": all(r["returncode"] == 0 for r in results),
        "all_scripts_unchanged": all(r["script_unchanged"] for r in results),
        "any_file_created": any(
            r["files_created_in_D_tmp"] or r["files_created_in_repo_output"] for r in results
        ),
    }
    write_exclusive(
        EVID_DIR / "09_summary.json",
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
    )
    print("\nSUMMARY all_rc0=%s all_unchanged=%s any_file_created=%s" % (
        summary["all_returncode_zero"], summary["all_scripts_unchanged"], summary["any_file_created"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
