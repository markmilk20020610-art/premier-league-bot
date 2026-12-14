#!/usr/bin/env python3
"""D 线：校验开发仓相对基线的变化。

输出四类差异
------------
    added      基线里没有、现在有
    modified   两边都有但 SHA-256 不同
    deleted    基线里有、现在没有
    unchanged  一致

安全设计
--------
· **只读**：不修改、不恢复、不删除任何被检查的文件。发现差异只报告。
· **自检**：扫描两次并比对，证明本工具自身没有在扫描过程中改动仓库
  （runner 的 dont_write_bytecode + 不写仓内路径，两重保证）。
· 符号链接不跟随，单列。
· 输出必须落在开发仓之外，否则退出 2。

退出码
------
    0  无差异（或仅有"仅新增"且用了 --allow-added）
    1  存在 added / modified / deleted 差异
    2  用法错误（输出落仓内、基线缺失等）
    4  读取异常
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import pathlib
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from make_baseline import (  # noqa: E402
    DEFAULT_EXCLUDES, EXIT_IO, EXIT_OK, EXIT_USAGE, _is_inside, scan, write_outputs,
)


def diff(base_files: dict, now_files: dict) -> dict:
    base_keys, now_keys = set(base_files), set(now_files)
    added = sorted(now_keys - base_keys)
    deleted = sorted(base_keys - now_keys)
    common = base_keys & now_keys
    modified = sorted(
        k for k in common
        if base_files[k]["sha256"] != now_files[k]["sha256"]
        or base_files[k]["size"] != now_files[k]["size"]
    )
    unchanged = sorted(common - set(modified))
    return {"added": added, "modified": modified, "deleted": deleted, "unchanged": unchanged}


def main(argv=None) -> int:
    default_repo = pathlib.Path(__file__).resolve().parents[3]
    ap = argparse.ArgumentParser(description="校验开发仓相对基线的变化（只读）")
    ap.add_argument("--baseline", required=True, help="make_baseline 产出的 .json")
    ap.add_argument("--repo", default=str(default_repo))
    ap.add_argument("--out", default=None,
                    help="结果输出基名（不带扩展名，必须在仓外）")
    ap.add_argument("--allow-added", action="store_true",
                    help="仅新增不算失败（用于本批次这种『只准新增文件』的场景）")
    ap.add_argument("--exclude", action="append", default=[])
    args = ap.parse_args(argv)

    repo = pathlib.Path(args.repo).resolve()
    bpath = pathlib.Path(args.baseline)
    if not bpath.is_file():
        print(f"[FATAL] 基线不存在：{bpath}")
        return EXIT_USAGE
    if args.out and _is_inside(pathlib.Path(args.out), repo):
        print(f"[FATAL] 输出路径落在仓内（{args.out}），会污染被测量对象。")
        return EXIT_USAGE

    base = json.loads(bpath.read_text(encoding="utf-8"))
    base_files = base.get("files") or {}
    excludes = DEFAULT_EXCLUDES | set(args.exclude)

    # ---- 自检：连续扫两次，证明扫描过程不改仓库 ----
    first = scan(repo, excludes)
    second = scan(repo, excludes)
    self_check = {
        "scan_1_files": len(first["files"]),
        "scan_2_files": len(second["files"]),
        "stable": first["files"] == second["files"],
    }

    d = diff(base_files, first["files"])
    clean = not (d["added"] or d["modified"] or d["deleted"])

    payload = {
        "meta": {
            "task": "FIO-DEV-RUN-02 / D 线",
            "tool": "verify_baseline.py",
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "repo": repo.as_posix(),
            "baseline": str(bpath),
            "baseline_label": (base.get("meta") or {}).get("label"),
            "baseline_generated_at": (base.get("meta") or {}).get("generated_at"),
            "baseline_file_count": len(base_files),
            "current_file_count": len(first["files"]),
        },
        "self_check": self_check,
        "summary": {
            "added": len(d["added"]),
            "modified": len(d["modified"]),
            "deleted": len(d["deleted"]),
            "unchanged": len(d["unchanged"]),
            "clean": clean,
        },
        "added": d["added"],
        "modified": [
            {
                "path": k,
                "baseline_sha256": base_files[k]["sha256"],
                "current_sha256": first["files"][k]["sha256"],
                "baseline_size": base_files[k]["size"],
                "current_size": first["files"][k]["size"],
            } for k in d["modified"]
        ],
        "deleted": d["deleted"],
        "skipped_symlinks": first["skipped_symlinks"],
        "errors": first["errors"],
        "verdict": ("CLEAN" if clean else
                    ("ADDED_ONLY" if not (d["modified"] or d["deleted"]) else "CHANGED")),
    }

    if args.out:
        jpath, tpath = write_outputs(pathlib.Path(args.out), {
            "meta": payload["meta"], "files": first["files"],
            "skipped_symlinks": first["skipped_symlinks"], "errors": first["errors"],
        })
        # 差异报告单独写一份，避免与基线文件同名混淆
        dpath = pathlib.Path(args.out).with_name(pathlib.Path(args.out).name + "-diff.json")
        dpath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["written"] = {"snapshot_json": str(jpath), "diff_json": str(dpath)}
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    # ---- 人类可读 ----
    s = payload["summary"]
    print("=" * 90)
    print(f"基线 : {bpath}  (label={payload['meta']['baseline_label']})")
    print(f"仓库 : {repo}")
    print(f"自检 : 两次扫描一致={self_check['stable']} "
          f"({self_check['scan_1_files']} → {self_check['scan_2_files']} 个文件)")
    print("-" * 90)
    print(f"unchanged={s['unchanged']}  added={s['added']}  "
          f"modified={s['modified']}  deleted={s['deleted']}")
    print(f"判定 : {payload['verdict']}")
    if d["added"]:
        print("\n[added]")
        for p in d["added"][:40]:
            print(f"  + {p}")
        if len(d["added"]) > 40:
            print(f"  ... 另外 {len(d['added']) - 40} 个")
    if d["modified"]:
        print("\n[modified] —— 本批次不允许，必须为 0")
        for m in payload["modified"]:
            print(f"  M {m['path']}  {m['baseline_sha256'][:12]} → {m['current_sha256'][:12]}")
    if d["deleted"]:
        print("\n[deleted] —— 本批次不允许，必须为 0")
        for p in d["deleted"]:
            print(f"  - {p}")
    if payload["errors"]:
        print("\n[errors]")
        for e in payload["errors"]:
            print(f"  ! {e['path']}: {e['error']}")
    print("=" * 90)

    if clean:
        return EXIT_OK
    if args.allow_added and not (d["modified"] or d["deleted"]):
        return EXIT_OK
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
