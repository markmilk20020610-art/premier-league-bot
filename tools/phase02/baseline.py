"""§2 基线冻结：完整盘点 + 修改前备份 + 基线测试结果归档。

为什么单独一步而不是「写报告时再算」
------------------------------------
没有基线，「改了哪些文件」就只能靠记忆；没有备份，「改坏了能不能回去」
就只能靠祈祷。这两件事必须在动手前落盘，事后补做的基线是可造假的基线。
"""

import datetime
import json
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.phase02 import common as C   # noqa: E402

# 不进盘点的目录：缓存、虚拟环境、以及交付目录本身
SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules", ".mypy_cache",
             ".pytest_cache", ".idea", ".vscode"}


def walk(root: pathlib.Path):
    out = []
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.is_file():
            out.append(p)
    return out


def inventory():
    """开发仓全量盘点：文件数、大小、逐文件 SHA-256。

    1919 个测试背后是几百个文件，逐个算哈希要几十秒——值得。
    报告里的「既有源码零修改」只有在对得上哈希时才成立。
    """
    files = walk(C.ROOT)
    rows = []
    total = 0
    for p in files:
        size = p.stat().st_size
        total += size
        rows.append({
            "path": str(p.relative_to(C.ROOT)).replace("\\", "/"),
            "size": size,
            "sha256": C.sha256_file(p),
        })
    return {
        "root": str(C.ROOT),
        "scanned_at": C.now_iso(),
        "file_count": len(rows),
        "total_bytes": total,
        "files": rows,
    }


def key_file_report():
    """十一个关键文件的独立档案：存在性、大小、哈希、关键符号是否在。"""
    probes = {
        "bot.py": ("_dedupe_items", "_filter_by_freshness", "_filter_items_by_sport",
                   "_sport_gate", "fetch_rss_sources"),
        "state_store.py": ("load_state", "save_state_atomic", "record_event",
                           "ensure_shape", "SCHEMA_VERSION"),
        "evidence.py": ("person_names", "evaluate", "filter_related", "same_event",
                        "independent_sources"),
        "event_aggregate.py": ("build_events", "_cluster", "_hard_conflict"),
        "feed_registry.py": ("requires_item_check", "scope_of"),
        "sport_scope.py": ("classify_sport",),
        "schema.py": ("validate_scan", "validate_summary"),
        "importance.py": ("assess",),
        "content_type.py": ("primary_event_type",),
        "tools/topic_verifier/acquisition.py": ("extract_article",
                                                "evaluate_extraction",
                                                "FetchOutcome"),
        "review_store.py": ("LocalReviewStore",),
    }
    out = []
    for rel, symbols in probes.items():
        p = C.ROOT / rel
        if not p.exists():
            out.append({"path": rel, "status": "MISSING", "symbols": {}})
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        out.append({
            "path": rel,
            "status": "PRESENT",
            "size": p.stat().st_size,
            "sha256": C.sha256_file(p),
            "lines": text.count("\n") + 1,
            "symbols": {s: (s in text) for s in symbols},
        })
    return out


def backup_authorized(files):
    """把准备修改的既有文件复制到交付目录 backup/，保留相对路径。"""
    C.BACKUP.mkdir(parents=True, exist_ok=True)
    rows = []
    for rel in files:
        src = C.ROOT / rel
        if not src.exists():
            rows.append({"path": rel, "status": "MISSING"})
            continue
        dst = C.BACKUP / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        rows.append({
            "path": rel,
            "status": "BACKED_UP",
            "backup_path": str(dst),
            "size": src.stat().st_size,
            "sha256_before": C.sha256_file(src),
            "sha256_backup": C.sha256_file(dst),
            "byte_identical": C.sha256_file(src) == C.sha256_file(dst),
            "backed_up_at": C.now_iso(),
            "task": "FIO-PHASE-02（见 MODIFIED_FILES_MANIFEST）",
        })
    return rows


def baseline_tests():
    """跑一遍既有测试，把结果固化。

    基线必须先于任何修改跑。改完再跑，「原有的失败」和「我改出来的失败」
    就分不清了；分不清就等于给自己留了一条「把回归说成历史问题」的路。
    """
    C.LOGS.mkdir(parents=True, exist_ok=True)
    res = C.run_unittest(pattern="test_*.py", start="tests")
    C.write_text(C.LOGS / "baseline_tests.log", res["output"])
    return {
        "command": res["command"],
        "returncode": res["returncode"],
        "tests": res["tests"],
        "failures": res["failures"],
        "passed": res["passed"],
        "log": str(C.LOGS / "baseline_tests.log"),
    }


def main():
    C.guard_import()
    C.ensure_dirs()

    inv = inventory()
    C.write_json(C.MANIFESTS / "baseline_inventory.json", inv)

    keys = key_file_report()
    C.write_json(C.MANIFESTS / "baseline_key_files.json", keys)

    backups = backup_authorized(C.AUTHORIZED_EDITS)
    C.write_json(C.MANIFESTS / "baseline_backup.json", backups)

    tests = baseline_tests()
    C.write_json(C.MANIFESTS / "baseline_tests.json", tests)

    missing = [k["path"] for k in keys if k["status"] == "MISSING"]
    print(f"[基线] 开发仓 {inv['file_count']} 个文件 / {inv['total_bytes']:,} 字节")
    print(f"[基线] 关键文件 {len(keys) - len(missing)}/{len(keys)} 存在"
          + (f"；MISSING: {missing}" if missing else ""))
    print(f"[基线] 备份 {sum(1 for b in backups if b['status'] == 'BACKED_UP')}"
          f"/{len(backups)} 个文件，逐字节一致 "
          f"{sum(1 for b in backups if b.get('byte_identical'))}")
    print(f"[基线] 测试 {tests['tests']} 项 | 失败 {len(tests['failures'])} 项 | "
          f"returncode={tests['returncode']}")
    for f in tests["failures"]:
        print(f"        PRE_EXISTING_FAILURE  {f}")
    return {"inventory": inv["file_count"], "backups": backups, "tests": tests}


if __name__ == "__main__":
    main()
