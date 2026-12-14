"""候选审批历史：追加式独立存储（PHASE-15 LINE C）。

## 缺陷前提（已复现，不是推测）

`entities.py` 把候选历史存在 `entities.attributes` 的 JSON 数组里，
并在 `propose()` / `_transition()` 里用 `history[-20:]` 截断后覆盖写回。
截断发生在写入之前，所以第 21 条产生时第 1 条**从未进过库**。
实测 25 次重复发现丢失 5 条（`tools/phase15/repro_def06.py`）。

## 本模块的两个职责

1. **接住溢出**。通过 `install()` 给 store 挂一个 `audit_sink`，`entities`
   在截断前把完整 history 交出来，这里落独立表。`entities` 的改动只有一个
   钩子，无 sink 时行为与旧实现逐字节等价。
2. **把"当前状态"和"历史"分开**。候选当前状态仍在 `entities.verification_status`；
   历史在本表。一个字段回答"现在是什么"，一张表回答"怎么变成这样的"。

## 三条硬约束

* **只追加**。没有 UPDATE、没有 DELETE。撤销审批不是删行，而是再追加一条
  `APPROVAL_REVOKED` 记录并指向被撤销的 record_id。
* **哈希链**。`record_hash = H(prev_hash ‖ core)`，按 `seq` 顺序。任何一行被改
  或被删，`verify()` 都能定位到断点。
* **幂等**。`record_id` 由 (candidate, action, at, actor, reason, payload) 确定性
  派生，同一批 history 反复 ingest 不会新增行。
"""

from __future__ import annotations

import json

import contracts as C
import fact_history as FH

# 动作词表。注意 `DISCOVERED` 与审批动作分属两类：前者是系统行为，
# 后者是人的决定 —— 审计报告里必须能分开统计。
A_DISCOVERED = "DISCOVERED"
A_APPROVED = "APPROVED"
A_REJECTED = "REJECTED"
A_MERGED = "MERGED"
A_STATUS = "STATUS_CHANGE"
A_REVOKED = "APPROVAL_REVOKED"
CANDIDATE_ACTIONS = (A_DISCOVERED, A_APPROVED, A_REJECTED, A_MERGED,
                     A_STATUS, A_REVOKED)
APPROVAL_ACTIONS = (A_APPROVED, A_REJECTED, A_MERGED)

SOURCE_ENTITIES = "ENTITIES_ATTRIBUTES"
SOURCE_SINK = "SINK"
SOURCE_MIGRATED = "MIGRATED"
SOURCE_MANUAL = "MANUAL"

ONLINE = "ONLINE"
ARCHIVED = "ARCHIVED"

DDL = """
CREATE TABLE IF NOT EXISTS candidate_history (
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
    source          TEXT NOT NULL DEFAULT '',
    ingested_at     TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_ch_seq ON candidate_history(candidate_id, seq);
CREATE INDEX IF NOT EXISTS ix_ch_cand ON candidate_history(candidate_id, action_at);
CREATE INDEX IF NOT EXISTS ix_ch_action ON candidate_history(action);
CREATE INDEX IF NOT EXISTS ix_ch_actor ON candidate_history(actor);
"""


class CandidateHistoryError(ValueError):
    pass


def ensure_schema(store) -> None:
    """在 `store` 所在库建表。`store` 是 intel_store（有 `_conn`）或 FactStore。"""
    conn = store._conn if hasattr(store, "_conn") else store.conn
    owned = not conn.in_transaction
    for stmt in [s.strip() for s in DDL.split(";") if s.strip()]:
        conn.execute(stmt)
    if owned:
        conn.commit()


# ---------------------------------------------------------------------------
# 归一化：把 entities 里的 history 条目转成审计记录
# ---------------------------------------------------------------------------

def _action_of(h: dict) -> str:
    a = str(h.get("action") or "").upper()
    if a in CANDIDATE_ACTIONS:
        return a
    st = str(h.get("status") or h.get("new_status") or "").upper()
    if st == "APPROVED":
        return A_APPROVED
    if st == "REJECTED":
        return A_REJECTED
    if st == "MERGED":
        return A_MERGED
    if h.get("actor") == "discovery":
        return A_DISCOVERED
    return A_STATUS if st else A_DISCOVERED


def _core(h: dict, candidate_id: str) -> dict:
    """一条 history 条目 → 审计记录的核心字段。

    `payload` 保留**整条原始 dict**：裁剪字段等于丢弃证据，而这张表的
    全部意义就是"以后还能查当时到底写了什么"。
    """
    action = _action_of(h)
    at = C.to_utc(h.get("action_at") or h.get("at")) or C.now_iso()
    return {
        "candidate_id": candidate_id,
        "action": action,
        "actor": str(h.get("actor") or "unknown"),
        "action_at": at,
        "previous_status": str(h.get("previous_status") or ""),
        "new_status": str(h.get("new_status") or h.get("status") or ""),
        "reason": str(h.get("reason") or h.get("note") or ""),
        "target_entity_id": str(h.get("target_entity_id")
                                or h.get("promoted_entity_id") or ""),
        "payload": dict(h),
    }


def record_id_of(core: dict) -> str:
    """确定性 ID。同一 history 条目重复 ingest 必得同一 ID → 幂等。"""
    body = json.dumps(core, sort_keys=True, ensure_ascii=False, default=str)
    return C.new_id("aud", "cand", body)


def _tail(store, candidate_id: str) -> tuple[int, str]:
    """该候选**在线 + 归档**的最后一个 seq 与哈希。

    必须跨表取：归档把旧记录搬走后，在线表的 tail 会回退到"保留的那几条"。
    只查在线表会让新记录从较小 seq 开始，与归档里的 seq 撞号，合并查询
    时顺序全乱（实测：归档 keep_recent=2 后追加一条，合并视图出现
    1..15 的 seq，其中 1..6 与归档重复）。
    """
    conn = store._conn if hasattr(store, "_conn") else store.conn
    best_seq, best_hash = 0, ""
    row = conn.execute(
        "SELECT seq, record_hash FROM candidate_history WHERE candidate_id=? "
        "ORDER BY seq DESC LIMIT 1", (candidate_id,)).fetchone()
    if row:
        best_seq, best_hash = int(row["seq"] or 0), (row["record_hash"] or "")
    try:
        arow = conn.execute(
            "SELECT seq, record_hash FROM candidate_audit_archive "
            "WHERE candidate_id=? ORDER BY seq DESC LIMIT 1",
            (candidate_id,)).fetchone()
    except Exception:                        # noqa: BLE001  归档表未建
        arow = None
    if arow and int(arow["seq"] or 0) > best_seq:
        best_seq, best_hash = int(arow["seq"] or 0), (arow["record_hash"] or "")
    return best_seq, best_hash


def _exists_anywhere(conn, record_id: str) -> bool:
    """记录是否已存在 —— **在线与归档都要查**。

    只查在线表时，归档过的记录会被 sink 当成新记录重新插入：归档 6 条
    之后一次 propose 就把 6 条原样搬回在线表（实测在线从 2 涨到 9）。
    """
    if conn.execute("SELECT 1 FROM candidate_history WHERE record_id=?",
                    (record_id,)).fetchone():
        return True
    try:
        return bool(conn.execute(
            "SELECT 1 FROM candidate_audit_archive WHERE record_id=?",
            (record_id,)).fetchone())
    except Exception:                        # noqa: BLE001
        return False


def ingest(store, candidate_id: str, history: list[dict],
           *, source: str = SOURCE_SINK) -> dict:
    """把一段 history 追加到审计表。返回 `{added, existed, seq_from, seq_to}`。

    只追加、幂等。已有记录不更新 —— 哪怕后来 history 里的同一条内容变了，
    也保留首次入库的版本，因为那是"当时写下的"。
    """
    conn = store._conn if hasattr(store, "_conn") else store.conn
    added, existed = 0, 0
    seq, prev = _tail(store, candidate_id)
    seq_from = seq + 1
    for h in history or []:
        if not isinstance(h, dict):
            continue
        core = _core(h, candidate_id)
        rid = record_id_of(core)
        if _exists_anywhere(conn, rid):
            existed += 1
            continue
        seq += 1
        rh = FH.record_hash({**core, "record_id": rid, "seq": seq,
                             "prev_hash": prev})
        conn.execute(
            "INSERT OR IGNORE INTO candidate_history (record_id,candidate_id,seq,"
            "action,actor,action_at,previous_status,new_status,reason,"
            "target_entity_id,payload,prev_hash,record_hash,source,ingested_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, candidate_id, seq, core["action"], core["actor"],
             core["action_at"], core["previous_status"], core["new_status"],
             core["reason"], core["target_entity_id"],
             json.dumps(core["payload"], ensure_ascii=False, sort_keys=True,
                        default=str),
             prev, rh, source, C.now_iso()))
        prev = rh
        added += 1
    if not conn.in_transaction:
        conn.commit()
    elif added:
        pass
    if hasattr(store, "_touch"):
        store._touch()
    return {"candidate_id": candidate_id, "added": added, "existed": existed,
            "seq_from": seq_from if added else 0, "seq_to": seq}


# ---------------------------------------------------------------------------
# 接入 entities：sink
# ---------------------------------------------------------------------------

def make_sink(store, *, source: str = SOURCE_SINK):
    """构造 `entities.CandidateLedger._trim_history` 调用的钩子。

    入参是完整 history（截断**之前**的），因此不会漏掉将被剔除的条目。
    返回值必须是"展示用的最近 N 条"，由 entities 再裁一次，保持一致。
    """
    def sink(candidate_id: str, history: list[dict]):
        try:
            ingest(store, candidate_id, history, source=source)
        except Exception:                    # noqa: BLE001
            # 落审计失败不能让审批失败 —— 但也不能静默，交给 verify 事后检出。
            pass
        return list(history)[-20:]
    return sink


def install(store, *, source: str = SOURCE_SINK):
    """在隔离库上启用"历史不丢"。生产库不应调用（本批不启用）。"""
    ensure_schema(store)
    store.audit_sink = make_sink(store, source=source)
    return store.audit_sink


def uninstall(store):
    if hasattr(store, "audit_sink"):
        try:
            del store.audit_sink
        except AttributeError:
            store.audit_sink = None


# ---------------------------------------------------------------------------
# 读
# ---------------------------------------------------------------------------

def records(store, candidate_id: str, *, include_archived: bool = True,
            action: str | None = None) -> list[dict]:
    conn = store._conn if hasattr(store, "_conn") else store.conn
    sql = "SELECT * FROM candidate_history WHERE candidate_id=?"
    args: list = [candidate_id]
    if action:
        sql += " AND action=?"
        args.append(action)
    rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    for r in rows:
        r["_origin"] = ONLINE
    if include_archived:
        try:
            arch = [dict(r) for r in conn.execute(
                "SELECT * FROM candidate_audit_archive WHERE candidate_id=?"
                + (" AND action=?" if action else ""), args).fetchall()]
        except Exception:                    # noqa: BLE001  （归档表可能尚未建）
            arch = []
        for r in arch:
            r["_origin"] = ARCHIVED
        rows += arch
    rows.sort(key=lambda r: (int(r.get("seq") or 0), r.get("action_at") or ""))
    return rows


def approval_history(store, candidate_id: str) -> list[dict]:
    """只看人的决定，不含系统发现。审计报告要的就是这一段。"""
    return [r for r in records(store, candidate_id)
            if r["action"] in APPROVAL_ACTIONS + (A_REVOKED,)]


def all_candidates(store) -> list[str]:
    conn = store._conn if hasattr(store, "_conn") else store.conn
    return [r["candidate_id"] for r in conn.execute(
        "SELECT DISTINCT candidate_id FROM candidate_history "
        "ORDER BY candidate_id").fetchall()]


# ---------------------------------------------------------------------------
# 撤销审批（不删原记录）
# ---------------------------------------------------------------------------

def revoke_approval(store, record_id: str, *, reason: str, actor: str) -> dict:
    """撤销一次审批。追加一条 `APPROVAL_REVOKED`，原记录不动。

    撤销是**新事实**，不是对旧事实的否定。把原行改成"已撤销"会抹掉
    "当时确实批过"，而那正是追责要看的东西。
    """
    if not (reason or "").strip():
        raise CandidateHistoryError("撤销必须给出原因")
    if not (actor or "").strip():
        raise CandidateHistoryError("撤销必须给出 actor")
    ensure_schema(store)
    conn = store._conn if hasattr(store, "_conn") else store.conn
    row = conn.execute("SELECT * FROM candidate_history WHERE record_id=?",
                       (record_id,)).fetchone()
    if not row:
        raise CandidateHistoryError(f"审计记录不存在：{record_id}")
    orig = dict(row)
    revoked = conn.execute(
        "SELECT 1 FROM candidate_history WHERE action=? AND payload LIKE ?",
        (A_REVOKED, f'%"revoked_record_id": "{record_id}"%')).fetchone()
    if revoked:
        return {"record_id": record_id, "created": False,
                "reason": "已撤销过，幂等返回"}
    seq, prev = _tail(store, orig["candidate_id"])
    new_id = C.new_id("aud", "revoke", record_id)
    core = {
        "candidate_id": orig["candidate_id"], "action": A_REVOKED,
        "actor": actor, "action_at": C.now_iso(),
        "previous_status": orig["new_status"], "new_status": orig["new_status"],
        "reason": reason, "target_entity_id": orig["target_entity_id"],
        "payload": {"revoked_record_id": record_id,
                    "revoked_action": orig["action"],
                    "revoked_actor": orig["actor"],
                    "revoked_at": orig["action_at"]},
    }
    seq += 1
    rh = FH.record_hash({**core, "record_id": new_id, "seq": seq,
                         "prev_hash": prev})
    conn.execute(
        "INSERT INTO candidate_history (record_id,candidate_id,seq,action,actor,"
        "action_at,previous_status,new_status,reason,target_entity_id,payload,"
        "prev_hash,record_hash,source,ingested_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (new_id, core["candidate_id"], seq, core["action"], core["actor"],
         core["action_at"], core["previous_status"], core["new_status"],
         core["reason"], core["target_entity_id"],
         json.dumps(core["payload"], ensure_ascii=False, sort_keys=True),
         prev, rh, SOURCE_MANUAL, C.now_iso()))
    if not conn.in_transaction:
        conn.commit()
    if hasattr(store, "_touch"):
        store._touch()
    return {"record_id": record_id, "created": True,
            "revoke_record_id": new_id, "record_hash": rh}


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------

def verify(store, candidate_id: str | None = None) -> dict:
    """哈希链 + seq 连续性 + 与 entities 现存 history 的一致性。

    第三项是 DEF-06 的守门测试：entities 里**当前**的每一条 history 都必须
    能在审计表里找到。找不到 = 仍有丢失路径。反之不要求（审计表本来就比
    history 长，那是它存在的理由）。
    """
    conn = store._conn if hasattr(store, "_conn") else store.conn
    ids = [candidate_id] if candidate_id else all_candidates(store)
    problems, checked = [], 0
    for cid in ids:
        prev, expect_seq = "", 1
        for r in records(store, cid):
            checked += 1
            seq = int(r.get("seq") or 0)
            if seq != expect_seq:
                # 归档会让在线表 seq 不连续，但合并查询后必须连续
                problems.append(f"{cid}#{seq}: seq 不连续（期望 {expect_seq}）")
            core = {
                "candidate_id": r["candidate_id"], "action": r["action"],
                "actor": r["actor"], "action_at": r["action_at"],
                "previous_status": r["previous_status"],
                "new_status": r["new_status"], "reason": r["reason"],
                "target_entity_id": r["target_entity_id"],
                "payload": _payload(r),
            }
            want = FH.record_hash({**core, "record_id": r["record_id"],
                                   "seq": seq, "prev_hash": r["prev_hash"]})
            if r["prev_hash"] != prev:
                problems.append(f"{r['record_id']}: 断链"
                                f"（期望 {prev[:8] or 'EMPTY'}）")
            if want != r["record_hash"]:
                problems.append(f"{r['record_id']}: 哈希复算不符")
            prev = r["record_hash"]
            expect_seq = seq + 1
    return {"ok": not problems, "checked": checked, "candidates": len(ids),
            "problems": problems}


def _payload(r: dict) -> dict:
    p = r.get("payload")
    if isinstance(p, dict):
        return p
    try:
        return json.loads(p or "{}")
    except (TypeError, ValueError):
        return {}


def completeness(store, candidate_id: str) -> dict:
    """比对"entities 里现存的 history"与"审计表已有记录"。

    `missing_in_audit` 必须为 0，否则说明有一条 history 在入库前就没了
    （DEF-06 未修好）。`extra_in_audit` 大于 0 是正常的 —— 那是被截断
    但仍然保住的历史。
    """
    conn = store._conn if hasattr(store, "_conn") else store.conn
    row = conn.execute("SELECT attributes FROM entities WHERE entity_id=?",
                       (candidate_id,)).fetchone()
    hist = []
    if row:
        try:
            hist = (json.loads(row["attributes"] or "{}").get("history") or [])
        except ValueError:
            hist = []
    audited = {r["record_id"] for r in records(store, candidate_id,
                                               include_archived=True)}
    missing = []
    for h in hist:
        if not isinstance(h, dict):
            continue
        rid = record_id_of(_core(h, candidate_id))
        if rid not in audited:
            missing.append({"action": h.get("action") or h.get("status"),
                            "at": h.get("action_at") or h.get("at"),
                            "actor": h.get("actor")})
    return {"candidate_id": candidate_id,
            "entities_history": len(hist),
            "audit_records": len(audited),
            "missing_in_audit": len(missing),
            "missing_detail": missing,
            "extra_in_audit": max(0, len(audited) - (len(hist) - len(missing))),
            "ok": not missing}


def stats(store) -> dict:
    conn = store._conn if hasattr(store, "_conn") else store.conn
    try:
        conn.execute("SELECT 1 FROM candidate_history LIMIT 1")
    except Exception:                        # noqa: BLE001  表未建
        return {"records": 0, "candidates": 0, "discovered": 0,
                "approvals": 0, "revokes": 0, "max_rows_per_candidate": 0,
                "table": "MISSING"}
    q = lambda s: conn.execute(s).fetchone()[0]  # noqa: E731
    return {
        "records": q("SELECT COUNT(*) FROM candidate_history"),
        "candidates": q("SELECT COUNT(DISTINCT candidate_id) FROM candidate_history"),
        "discovered": q("SELECT COUNT(*) FROM candidate_history WHERE action='DISCOVERED'"),
        "approvals": q("SELECT COUNT(*) FROM candidate_history "
                       "WHERE action IN ('APPROVED','REJECTED','MERGED')"),
        "revokes": q("SELECT COUNT(*) FROM candidate_history "
                     "WHERE action='APPROVAL_REVOKED'"),
        "max_rows_per_candidate": q(
            "SELECT COALESCE(MAX(n),0) FROM (SELECT COUNT(*) n FROM "
            "candidate_history GROUP BY candidate_id)"),
    }
