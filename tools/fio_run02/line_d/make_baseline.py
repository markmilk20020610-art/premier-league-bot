#!/usr/bin/env python3
"""D 线：生成开发仓文件基线。

做什么
------
递归扫描开发仓，为每个文件记录 **相对路径 + 字节数 + SHA-256**，
输出两份文件到**开发仓之外**的目录（强制，写进仓内直接拒绝）：

    <out>.json   机器可读
    <out>.txt    人工可读

安全设计
--------
· 不跟随符号链接（记录为 skipped，避免把仓外内容算进基线，也避免环）。
· 读不了的文件（权限/占用）记进 errors，不中断整次扫描。
· 本工具**只读**：除两个输出文件外不写任何东西，也不做任何"恢复"动作。
· 输出路径若落在开发仓内 → 直接退出 2。否则基线自己就会改变被测量的对象。

关于时间点
----------
本基线是**新时间点基线**。它记录的是"现在"的仓库状态，
不能用来重建 FIO-DEV-RUN-01 之前的原始状态——那需要当时的清单
（baseline_manifest_before.txt），两者不可互相替代。
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import pathlib
from datetime import datetime, timezone

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_IO = 4

DEFAULT_EXCLUDES = {".git", "__pycache__", ".pytest_cache", ".mypy_cache"}
CHUNK = 1 << 20


def sha256_of(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            b = fh.read(CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def scan(repo: pathlib.Path, excludes: set[str]) -> dict:
    """返回 {files, skipped_symlinks, errors, dirs}。"""
    files, symlinks, errors = {}, [], []
    for root, dirs, names in os.walk(repo, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in excludes)
        for name in sorted(names):
            p = pathlib.Path(root, name)
            rel = p.relative_to(repo).as_posix()
            if p.is_symlink():
                symlinks.append({"path": rel, "target": os.readlink(p)})
                continue
            try:
                st = p.stat()
                files[rel] = {"size": st.st_size, "sha256": sha256_of(p)}
            except (PermissionError, OSError) as exc:
                errors.append({"path": rel, "error": f"{type(exc).__name__}: {exc}"})
    return {"files": files, "skipped_symlinks": symlinks, "errors": errors}


def _is_inside(child: pathlib.Path, parent: pathlib.Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def write_outputs(out_base: pathlib.Path, payload: dict) -> tuple[pathlib.Path, pathlib.Path]:
    out_base.parent.mkdir(parents=True, exist_ok=True)
    jpath = out_base.with_suffix(".json")
    tpath = out_base.with_suffix(".txt")
    jpath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    m = payload["meta"]
    lines = [
        "# 开发仓文件基线（新时间点基线，不可用于重建历史状态）",
        f"# generated_at = {m.get('generated_at', m.get('checked_at', ''))}",
        f"# repo         = {m.get('repo', '')}",
        f"# label        = {m.get('label', m.get('baseline_label', ''))}",
        f"# excludes     = {','.join(m.get('excludes', sorted(DEFAULT_EXCLUDES)))}",
        f"# file_count   = {m.get('file_count', len(payload.get('files') or {}))}",
        f"# total_bytes  = {m.get('total_bytes', sum(v['size'] for v in (payload.get('files') or {}).values()))}",
        "# format=<sha256>  <bytes>  <relpath>",
        "#",
    ]
    for rel in sorted(payload["files"]):
        info = payload["files"][rel]
        lines.append(f"{info['sha256']}  {info['size']:>9}  {rel}")
    if payload.get("skipped_symlinks"):
        lines.append("")
        lines.append("# --- skipped symlinks ---")
        for s in payload["skipped_symlinks"]:
            lines.append(f"# {s['path']} -> {s['target']}")
    if payload.get("errors"):
        lines.append("")
        lines.append("# --- errors ---")
        for e in payload["errors"]:
            lines.append(f"# {e['path']}: {e['error']}")
    tpath.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return jpath, tpath


def main(argv=None) -> int:
    default_repo = pathlib.Path(__file__).resolve().parents[3]
    default_out = pathlib.Path(
        "D:/英超/deliverables/FIO-DEV-RUN-02/evidence/baseline/run02")

    ap = argparse.ArgumentParser(description="生成开发仓文件基线（只读）")
    ap.add_argument("--repo", default=str(default_repo), help="开发仓根目录")
    ap.add_argument("--out", default=str(default_out), help="输出基名（不带扩展名）")
    ap.add_argument("--label", default="RUN-02", help="基线标签，写进 meta")
    ap.add_argument("--exclude", action="append", default=[], help="额外排除的目录名")
    args = ap.parse_args(argv)

    repo = pathlib.Path(args.repo).resolve()
    out_base = pathlib.Path(args.out)
    if not repo.is_dir():
        print(f"[FATAL] 仓库目录不存在：{repo}")
        return EXIT_USAGE
    if _is_inside(out_base, repo):
        print(f"[FATAL] 输出路径落在开发仓内（{out_base}），"
              f"基线会污染被测量对象。请改到仓外目录。")
        return EXIT_USAGE

    excludes = DEFAULT_EXCLUDES | set(args.exclude)
    result = scan(repo, excludes)
    files = result["files"]
    total = sum(v["size"] for v in files.values())

    payload = {
        "meta": {
            "task": "FIO-DEV-RUN-02 / D 线",
            "tool": "make_baseline.py",
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "repo": repo.as_posix(),
            "label": args.label,
            "excludes": sorted(excludes),
            "file_count": len(files),
            "total_bytes": total,
            "note": "新时间点基线。不可用于重建 RUN-01 之前的仓库状态。",
        },
        "files": files,
        "skipped_symlinks": result["skipped_symlinks"],
        "errors": result["errors"],
    }
    jpath, tpath = write_outputs(out_base, payload)

    print(f"repo        : {repo}")
    print(f"excludes    : {sorted(excludes)}")
    print(f"files       : {len(files)}")
    print(f"total_bytes : {total}")
    print(f"symlinks    : {len(result['skipped_symlinks'])} (skipped)")
    print(f"errors      : {len(result['errors'])}")
    print(f"json        : {jpath}")
    print(f"text        : {tpath}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
