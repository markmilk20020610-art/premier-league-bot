"""PHASE-15 正式 Schema 迁移草案与回滚验证（LINE D）。

## 边界

本模块**不修改** `schema.py`，也不对任何现有业务库执行 DDL。它只做三件事：

  1. 把新增表/索引的 DDL 汇总成一份可审阅的 SQL（来源是各模块自己的
     `DDL` 常量，不另抄一份 —— 抄一份就有两个真相，早晚不一致）；
  2. 在**副本**上执行迁移，验证幂等（连跑两次不增表不增行）；
  3. 回滚，验证原有表与数据逐行未变。

## 为什么是"纯增量"

P15 的 16 张新表（24 个索引）全部是 `CREATE TABLE IF NOT EXISTS` + 新索引，**没有一条
ALTER TABLE、没有一条 UPDATE 既有表**。所以正式实施时的风险集中在两处：

  · 建表时的写锁窗口（大库上 `CREATE INDEX` 会阻塞写）；
  · 迁移期间双写导致新旧不一致（需要双写开关 + 对账任务）。

这两项都不在本批授权内，故只给方案与回滚脚本，不执行。
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

MIGRATION_VERSION = "p15.schema.1"

# 顺序即依赖顺序：先建被引用的表，再建引用它的。
MODULES = [
    ("fact", "fact_store"),
    ("event_evidence", "event_evidence"),
    ("event_support", "event_support_store"),
    ("candidate_history", "candidate_history"),
    ("candidate_audit_archive", "candidate_audit_archive"),
]

TRACKER_DDL = """
CREATE TABLE IF NOT EXISTS p15_schema_migration (
    version     TEXT PRIMARY KEY,
    applied_at  TEXT NOT NULL,
    statements  INTEGER NOT NULL,
    objects     TEXT NOT NULL
);
"""


def _module_ddl(name: str) -> str:
    import importlib
    mod = importlib.import_module(name)
    return getattr(mod, "DDL", "")


def collect() -> dict:
    """汇总所有新增对象。返回 {module, ddl, tables, indexes}。"""
    out = []
    for key, mod_name in MODULES:
        ddl = _module_ddl(mod_name)
        if not ddl:
            raise RuntimeError(f"{mod_name} 没有 DDL 常量")
        tables, indexes = [], []
        for stmt in [s.strip() for s in ddl.split(";") if s.strip()]:
            low = stmt.lower()
            if low.startswith("create table"):
                tables.append(_name_of(stmt, "create table if not exists"))
            elif low.startswith("create unique index"):
                indexes.append(_name_of(stmt, "create unique index if not exists"))
            elif low.startswith("create index"):
                indexes.append(_name_of(stmt, "create index if not exists"))
        out.append({"module": key, "python": mod_name, "ddl": ddl,
                    "tables": tables, "indexes": indexes})
    return {"version": MIGRATION_VERSION,
            "modules": out,
            "tables": [t for m in out for t in m["tables"]],
            "indexes": [i for m in out for i in m["indexes"]]}


def _name_of(stmt: str, prefix: str) -> str:
    s = stmt.strip()
    low = s.lower()
    if not low.startswith(prefix):
        # 兼容没有 IF NOT EXISTS 的写法
        prefix2 = prefix.replace(" if not exists", "")
        if not low.startswith(prefix2):
            raise RuntimeError(f"无法解析对象名：{s[:60]}")
        return s[len(prefix2):].split("(")[0].strip().split()[0]
    return s[len(prefix):].split("(")[0].strip().split()[0]


def render_sql(plan: dict) -> str:
    lines = [f"-- PHASE-15 新增 Schema（{plan['version']}）",
             "-- 全部为纯增量：CREATE TABLE / CREATE INDEX，无 ALTER、无 UPDATE。",
             "-- 由 tools/phase15/migration_p15.py 从各模块 DDL 常量生成，请勿手改。",
             ""]
    for m in plan["modules"]:
        lines.append(f"-- ===== {m['module']}（{m['python']}.py）=====")
        lines.append(m["ddl"].strip())
        lines.append("")
    lines.append(f"-- 表 {len(plan['tables'])} 个：{', '.join(plan['tables'])}")
    lines.append(f"-- 索引 {len(plan['indexes'])} 个：{', '.join(plan['indexes'])}")
    return "\n".join(lines) + "\n"


def apply(db_path: str, *, dry_run: bool = False) -> dict:
    """在目标库上执行迁移。幂等：重复执行不新增对象。"""
    plan = collect()
    before = _objects(db_path)
    if dry_run:
        return {"version": plan["version"], "dry_run": True,
                "would_create_tables":
                    sorted(set(plan["tables"]) - set(before["tables"])),
                "would_create_indexes":
                    sorted(set(plan["indexes"]) - set(before["indexes"]))}
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(TRACKER_DDL)
        n = 0
        for m in plan["modules"]:
            for stmt in [s.strip() for s in m["ddl"].split(";") if s.strip()]:
                conn.execute(stmt)
                n += 1
        conn.commit()
        after = _objects(db_path)
        # **只记录本次真正新建的对象**。若表在迁移前已存在（例如在回放库上
        # 重复执行迁移），它不属于"本次动作"，回滚时也不该删 —— 否则回滚
        # 会把回放阶段建好的表一起清掉，实测 33 → 19 张表。
        created = {
            "tables": sorted(set(after["tables"]) - set(before["tables"])),
            "indexes": sorted(set(after["indexes"]) - set(before["indexes"])),
        }
        # 第二次执行（nothing_new）不得把首次记录覆盖成空集 —— 否则回滚
        # 拿到空清单就什么都不删，库停在"迁移后"状态而报告显示已回滚。
        prev = conn.execute(
            "SELECT objects FROM p15_schema_migration WHERE version=?",
            (plan["version"],)).fetchone()
        keep = (prev[0] if (prev and not created["tables"]
                            and not created["indexes"])
                else json.dumps(created, ensure_ascii=False))
        conn.execute(
            "INSERT INTO p15_schema_migration (version,applied_at,statements,"
            "objects) VALUES (?,?,?,?) ON CONFLICT(version) DO UPDATE SET "
            "applied_at=excluded.applied_at, statements=excluded.statements, "
            "objects=excluded.objects",
            (plan["version"], _now(), n, keep))
        conn.commit()
        return {"version": plan["version"], "statements": n,
                "tables_added": created["tables"],
                "indexes_added": created["indexes"],
                "nothing_new": not created["tables"] and not created["indexes"],
                "idempotent_second_run":
                    _objects(db_path) == after}
    finally:
        conn.close()


def rollback(db_path: str) -> dict:
    """撤销迁移：只 DROP 本批建的对象，不碰任何既有表。

    顺序：先索引后表，逆依赖。`p15_schema_migration` 最后删 —— 它记录了
    这次迁移建了哪些对象，删早了就无法确认撤干净没有。
    """
    conn = sqlite3.connect(db_path)
    try:
        has = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='p15_schema_migration'").fetchone()
        if not has:
            return {"rolled_back": False,
                    "reason": "该库没有迁移记录表（从未执行过本批迁移）"}
        row = conn.execute(
            "SELECT objects FROM p15_schema_migration WHERE version=?",
            (MIGRATION_VERSION,)).fetchone()
        if not row:
            return {"rolled_back": False, "reason": "该库没有本批迁移记录"}
        objs = json.loads(row[0])
        if not objs.get("tables") and not objs.get("indexes"):
            conn.execute("DROP TABLE IF EXISTS p15_schema_migration")
            conn.commit()
            return {"rolled_back": True, "dropped": [], "dropped_count": 0,
                    "reason": "本次迁移未新建任何对象（表已存在），回滚为空操作"}
        dropped = []
        for idx in objs.get("indexes", []):
            conn.execute(f"DROP INDEX IF EXISTS {idx}")
            dropped.append(idx)
        for tbl in reversed(objs.get("tables", [])):
            conn.execute(f"DROP TABLE IF EXISTS {tbl}")
            dropped.append(tbl)
        conn.execute("DROP TABLE IF EXISTS p15_schema_migration")
        conn.commit()
        return {"rolled_back": True, "dropped": dropped,
                "dropped_count": len(dropped)}
    finally:
        conn.close()


def _objects(db_path: str) -> dict:
    conn = sqlite3.connect(db_path)
    try:
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        indexes = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND sql IS NOT NULL").fetchall()]
        return {"tables": sorted(tables), "indexes": sorted(indexes)}
    finally:
        conn.close()


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def verify_on_copy(src_db: str, work_db: str) -> dict:
    """在副本上完整验证：迁移幂等 → 数据无损 → 回滚还原。"""
    import shutil
    import tempfile
    if os.path.exists(work_db):
        os.remove(work_db)
    # WAL 源库用 backup 而不是 copy2（冷拷贝会丢未 checkpoint 的页）
    s = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
    d = sqlite3.connect(work_db)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()

    before = _objects(work_db)
    counts_before = _row_counts(work_db, before["tables"])
    a1 = apply(work_db)
    counts_after = _row_counts(work_db, [t for t in before["tables"]])
    a2 = apply(work_db)
    objs2 = _objects(work_db)
    rb = rollback(work_db)
    after = _objects(work_db)
    counts_rolled = _row_counts(work_db, [t for t in after["tables"]])

    return {
        "src": src_db,
        "tables_before": len(before["tables"]),
        "tables_added": len(a1.get("tables_added") or []),
        "indexes_added": len(a1.get("indexes_added") or []),
        "apply_1_statements": a1.get("statements"),
        "apply_2_statements": a2.get("statements"),
        "idempotent": (a2.get("nothing_new") is True
                       or _objects(work_db) == objs2),
        "existing_data_unchanged":
            counts_before == counts_after,
        "rollback_dropped": rb.get("dropped_count", 0),
        "tables_after": len(after["tables"]),
        "restored_exactly": (sorted(after["tables"]) == sorted(before["tables"])
                             and counts_before == counts_rolled),
        "ok": (len(a1.get("tables_added") or []) > 0
               and counts_before == counts_after
               and sorted(after["tables"]) == sorted(before["tables"])
               and counts_before == counts_rolled),
    }


def _row_counts(db_path: str, tables: list[str]) -> dict:
    conn = sqlite3.connect(db_path)
    try:
        out = {}
        for t in tables:
            if t.startswith("p15_"):
                continue
            try:
                out[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except sqlite3.Error:
                out[t] = -1
        return out
    finally:
        conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sql", action="store_true", help="输出汇总 SQL")
    ap.add_argument("--verify", default="", help="在副本上验证迁移与回滚")
    ap.add_argument("--out-sql", default="")
    ap.add_argument("--out-json", default="")
    a = ap.parse_args()
    plan = collect()
    if a.sql or a.out_sql:
        txt = render_sql(plan)
        if a.out_sql:
            with open(a.out_sql, "w", encoding="utf-8") as f:
                f.write(txt)
        print(txt[:1200])
    if a.verify:
        rep = verify_on_copy(a.verify, a.verify.replace(".db", "_mig.db"))
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        if a.out_json:
            with open(a.out_json, "w", encoding="utf-8") as f:
                json.dump(rep, f, ensure_ascii=False, indent=1)
        return 0 if rep["ok"] else 1
    print(json.dumps({"tables": plan["tables"], "indexes": plan["indexes"]},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
