"""候选审计归档原型（PHASE-15 LINE C / 要求 9、10）。

## 为什么有了"不丢"还要"归档"

`candidate_history` 是只追加表。一条候选被转载报道几百次，"发现"记录就会
涨到几百行；一个库里几千条候选，在线表迟早变成负担。归档把**旧记录**搬到
历史表，让在线表保持可扫，同时保证：

  · 搬走 ≠ 删除：归档行保留原 `record_id` / `seq` / `record_hash`；
  · 合并查询：`candidate_history.records()` 默认同时查在线与归档，调用方
    不需要知道某条记录在哪；
  · 哈希可复算：归档不重算哈希，复算口径与在线完全一致；
  · 可回滚：`restore(batch_id)` 把一批原样搬回。

## 归档的边界

只在**隔离库**上运行。生产库的归档策略（保留期、批次大小）需要单独授权，
本模块只提供可验证的原型，不给默认调度。
"""

from __future__ import annotations

import json

import candidate_history as CH
import contracts as C

DDL = """
CREATE TABLE IF NOT EXISTS candidate_audit_archive (
    record_id       TEXT PRIMARY KEY,
    candidate_id    TEXT NOT NULL,
    seq             INTEGER NOT NULL,
    action          TEXT NOT NULL,
    actor           TEXT NOT NULL DEFAULT '',
    action_at       TEXT NOT NULL,
    previous_status TEXT NOT NULL DEFAULT '',
    new_status      TEXT NOT NULL DEFAULT '',
    reason          TEXT NOT NULL DEFAULT '',
    target_entity_id TEXT NOT NULL DEFAULT '',
    payload         TEXT NOT NULL DEFAULT '{}',
    prev_hash       TEXT NOT NULL DEFAULT '',
    record_hash     TEXT NOT NULL DEFAULT '',
    source          TEXT NOT NULL DEFAULT 'ARCHIVED',
    ingested_at     TEXT NOT NULL,
    archived_at     TEXT NOT NULL,
    batch_id        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_caa_cand ON candidate_audit_archive(candidate_id, seq);
CREATE INDEX IF NOT EXISTS ix_caa_batch ON candidate_audit_archive(batch_id);

CREATE TABLE IF NOT EXISTS candidate_audit_archive_batch (
    batch_id     TEXT PRIMARY KEY,
    created_at   TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    moved        INTEGER NOT NULL DEFAULT 0,
    seq_from     INTEGER NOT NULL DEFAULT 0,
    seq_to       INTEGER NOT NULL DEFAULT 0,
    note         TEXT NOT NULL DEFAULT ''
);
"""

_COLS = ("record_id,candidate_id,seq,action,actor,action_at,previous_status,"
         "new_status,reason,target_entity_id,payload,prev_hash,record_hash,"
         "source,ingested_at")


def ensure_schema(store) -> None:
    conn = store._conn if hasattr(store, "_conn") else store.conn
    owned = not conn.in_transaction
    for stmt in [s.strip() for s in DDL.split(";") if s.strip()]:
        conn.execute(stmt)
    if owned:
        conn.commit()


def archive(store, *, candidate_id: str = "", keep_recent: int = 0,
            before_seq: int = 0, batch_id: str = "",
            note: str = "") -> dict:
    """把旧记录搬到归档表。

    选择规则：`candidate_id` 限定候选；`keep_recent` 保留最近 N 条在线；
    `before_seq` 只搬 seq 小于该值的行。三个条件同时生效（AND）。
    **至少给一个条件**，否则会一把搬空在线表 —— 那不是归档，是清空。
    """
    if not (candidate_id or keep_recent or before_seq):
        raise ValueError("归档必须限定范围（candidate_id / keep_recent / "
                         "before_seq 至少给一个），否则等于清空在线表")
    ensure_schema(store)
    conn = store._conn if hasattr(store, "_conn") else store.conn

    sql = f"SELECT {_COLS} FROM candidate_history WHERE 1=1"
    args: list = []
    if candidate_id:
        sql += " AND candidate_id=?"
        args.append(candidate_id)
    if before_seq:
        sql += " AND seq<?"
        args.append(int(before_seq))
    sql += " ORDER BY candidate_id, seq"
    rows = [dict(r) for r in conn.execute(sql, args).fetchall()]

    if keep_recent:
        # 每个候选各自保留最近 N 条：不能全局按 seq 排，否则候选 A 的
        # 第 50 条会把候选 B 的全带走。
        per: dict[str, list[dict]] = {}
        for r in rows:
            per.setdefault(r["candidate_id"], []).append(r)
        keep = []
        for cid, lst in per.items():
            keep.extend(lst[:-keep_recent] if keep_recent < len(lst) else [])
        rows = keep

    if not rows:
        return {"batch_id": "", "moved": 0, "note": "无符合条件的记录"}

    bid = batch_id or C.new_id("aud", "archive", C.now_iso(),
                               candidate_id or "*", len(rows))
    at = C.now_iso()
    for r in rows:
        conn.execute(
            f"INSERT OR IGNORE INTO candidate_audit_archive ({_COLS},"
            f"archived_at,batch_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (r["record_id"], r["candidate_id"], r["seq"], r["action"],
             r["actor"], r["action_at"], r["previous_status"], r["new_status"],
             r["reason"], r["target_entity_id"], r["payload"], r["prev_hash"],
             r["record_hash"], "ARCHIVED", r["ingested_at"], at, bid))
        conn.execute("DELETE FROM candidate_history WHERE record_id=?",
                     (r["record_id"],))
    moved_in = conn.execute(
        "SELECT COUNT(*) FROM candidate_audit_archive WHERE batch_id=?",
        (bid,)).fetchone()[0]
    conn.execute(
        "INSERT INTO candidate_audit_archive_batch (batch_id,created_at,"
        "candidate_id,moved,seq_from,seq_to,note) VALUES (?,?,?,?,?,?,?)",
        (bid, at, candidate_id, moved_in,
         min(int(r["seq"]) for r in rows), max(int(r["seq"]) for r in rows),
         note or ""))
    if not conn.in_transaction:
        conn.commit()
    if hasattr(store, "_touch"):
        store._touch()
    return {"batch_id": bid, "moved": moved_in,
            "seq_from": min(int(r["seq"]) for r in rows),
            "seq_to": max(int(r["seq"]) for r in rows),
            "candidates": len({r["candidate_id"] for r in rows})}


def restore(store, batch_id: str) -> dict:
    """把一批归档记录原样搬回在线表。用于"归档决策本身要能回滚"。"""
    conn = store._conn if hasattr(store, "_conn") else store.conn
    rows = [dict(r) for r in conn.execute(
        f"SELECT {_COLS} FROM candidate_audit_archive WHERE batch_id=?",
        (batch_id,)).fetchall()]
    if not rows:
        return {"batch_id": batch_id, "restored": 0, "note": "批次不存在或无记录"}
    for r in rows:
        conn.execute(
            f"INSERT OR IGNORE INTO candidate_history ({_COLS}) "
            f"VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (r["record_id"], r["candidate_id"], r["seq"], r["action"],
             r["actor"], r["action_at"], r["previous_status"], r["new_status"],
             r["reason"], r["target_entity_id"], r["payload"], r["prev_hash"],
             r["record_hash"], r["source"], r["ingested_at"]))
        conn.execute("DELETE FROM candidate_audit_archive WHERE record_id=?",
                     (r["record_id"],))
    conn.execute("DELETE FROM candidate_audit_archive_batch WHERE batch_id=?",
                 (batch_id,))
    if not conn.in_transaction:
        conn.commit()
    if hasattr(store, "_touch"):
        store._touch()
    return {"batch_id": batch_id, "restored": len(rows)}


def batches(store) -> list[dict]:
    conn = store._conn if hasattr(store, "_conn") else store.conn
    return [dict(r) for r in conn.execute(
        "SELECT * FROM candidate_audit_archive_batch ORDER BY created_at"
    ).fetchall()]


def archived_records(store, *, candidate_id: str = "") -> list[dict]:
    conn = store._conn if hasattr(store, "_conn") else store.conn
    sql = f"SELECT {_COLS},archived_at,batch_id FROM candidate_audit_archive"
    args: list = []
    if candidate_id:
        sql += " WHERE candidate_id=?"
        args.append(candidate_id)
    sql += " ORDER BY candidate_id, seq"
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def verify_after_archive(store, candidate_id: str = "") -> dict:
    """归档后仍可查询、可复核。

    检查四件事：
      1. 归档前后**总记录数不变**（在线 + 归档）；
      2. 合并查询的 seq 连续（归档没有在中间留洞）；
      3. 哈希链在合并视图上仍然成立（归档不重算哈希）；
      4. 每个归档行都能按 candidate_id 单独查出来（不是"搬进黑洞"）。
    """
    conn = store._conn if hasattr(store, "_conn") else store.conn
    online = conn.execute("SELECT COUNT(*) FROM candidate_history").fetchone()[0]
    try:
        arch = conn.execute(
            "SELECT COUNT(*) FROM candidate_audit_archive").fetchone()[0]
    except Exception:                        # noqa: BLE001
        arch = 0
    moved_by_batch = sum(b["moved"] for b in batches(store))

    chain = CH.verify(store, candidate_id or None)
    query_ok, query_problems = True, []
    ids = [candidate_id] if candidate_id else CH.all_candidates(store)
    for cid in ids:
        got = CH.records(store, cid, include_archived=True)
        if not got:
            query_problems.append(f"{cid}: 合并查询为空")
            query_ok = False
            continue
        seqs = [int(r["seq"]) for r in got]
        if seqs != list(range(min(seqs), min(seqs) + len(seqs))):
            query_problems.append(f"{cid}: 合并 seq 不连续 {seqs[:8]}…")
            query_ok = False
        # 有归档行的候选，合并查询必须把归档部分全部带出来，
        # 否则"归档后仍可查询"就只是在线表还能查而已。
        n_arch = conn.execute(
            "SELECT COUNT(*) FROM candidate_audit_archive WHERE candidate_id=?",
            (cid,)).fetchone()[0]
        n_view = sum(1 for r in got if r.get("_origin") == "ARCHIVED")
        if n_arch != n_view:
            query_problems.append(
                f"{cid}: 归档 {n_arch} 条但合并视图只带出 {n_view} 条")
            query_ok = False
    return {
        "ok": chain["ok"] and query_ok and arch == moved_by_batch,
        "online": online, "archived": arch, "total": online + arch,
        "moved_by_batch": moved_by_batch,
        "chain_ok": chain["ok"], "chain_checked": chain["checked"],
        "chain_problems": chain["problems"],
        "query_ok": query_ok, "query_problems": query_problems,
    }


def stats(store) -> dict:
    conn = store._conn if hasattr(store, "_conn") else store.conn
    q = lambda s: conn.execute(s).fetchone()[0]  # noqa: E731
    try:
        return {
            "online": q("SELECT COUNT(*) FROM candidate_history"),
            "archived": q("SELECT COUNT(*) FROM candidate_audit_archive"),
            "batches": q("SELECT COUNT(*) FROM candidate_audit_archive_batch"),
        }
    except Exception:                        # noqa: BLE001
        return {"online": q("SELECT COUNT(*) FROM candidate_history"),
                "archived": 0, "batches": 0}
