"""Fact 历史与 ID 映射（PHASE-15 LINE A / 要求 5、6、8）。

## 三条不可违反的规则

1. **只追加**。历史表没有 UPDATE 路径，也没有 DELETE 路径。要"改历史"
   只能再追加一条反向记录（如 `A_REVIVE` 跟在 `A_RETRACT` 后面）。
2. **哈希链**。每条记录的 `record_hash = H(prev_hash ‖ core)`，`prev_hash`
   取同 fact 上一条的 `record_hash`。任何一条被篡改或删除，`verify()` 都能
   定位到断点。这不是为了防外部攻击，是为了防**我们自己**事后悄悄改数。
3. **Fact ID 永不复用**。拆分/合并会产生新 ID，旧 ID 通过 `fact_id_map`
   解析到当前 ID；解析沿链走到终点，不允许跳到一半就返回。

## 为什么拆分合并必须有独立审计记录

PHASE-14 的 `evidence.payload.fact_id` 被重算时会直接换值 —— 事后无法回答
"这条证据上个月挂的是哪个事实"。一旦 Fact 成为独立对象，拆分合并就是
**结构性变更**，必须能回答：谁拆的、什么时候、依据什么、拆成了哪几个。
"""

from __future__ import annotations

import hashlib
import json
from typing import Iterable

import contracts as C
import fact_models as M


def record_hash(core: dict) -> str:
    """`H(prev_hash ‖ canonical_json(core))`。

    用 `sort_keys` 保证同样的语义得到同样的哈希，不受 dict 插入顺序影响。
    `default=str` 兜住 payload 里可能混进来的非 JSON 类型（如 datetime）。
    """
    body = json.dumps(core, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def tail_hash(store, fact_id: str) -> str:
    row = store.conn.execute(
        "SELECT record_hash FROM fact_history WHERE fact_id=? "
        "ORDER BY seq DESC LIMIT 1", (fact_id,)).fetchone()
    return (row["record_hash"] if row else "") or ""


def append(store, fact_id: str, action: str, *, actor: str = "",
           reason: str = "", note: str = "", payload: dict | None = None,
           at: str | None = None) -> M.FactHistoryEvent:
    """追加一条历史记录，返回写入的对象。

    幂等：完全相同的 (fact_id, action, at, payload, reason) 已存在时直接
    返回已有记录，不重复追加。重跑同一批数据不会把历史刷成几十行。
    """
    if action not in M.FACT_ACTIONS:
        raise M.FactError(f"未知历史动作：{action!r}")
    at = C.to_utc(at) or C.now_iso()
    payload = dict(payload or {})

    dup = store.conn.execute(
        "SELECT * FROM fact_history WHERE fact_id=? AND action=? AND action_at=? "
        "AND reason=? ORDER BY seq LIMIT 1",
        (fact_id, action, at, reason or "")).fetchone()
    if dup and _same_payload(dup["payload"], payload):
        return _row_to_event(dup)

    seq = (store.conn.execute(
        "SELECT COUNT(*) FROM fact_history WHERE fact_id=?", (fact_id,)
    ).fetchone()[0] or 0) + 1
    hid = C.new_id("fhi", fact_id, action, at, seq)
    ev = M.FactHistoryEvent(
        history_id=hid, fact_id=fact_id, action=action, action_at=at,
        actor=actor or "system", reason=reason or "", note=note or "",
        payload=payload, prev_hash=tail_hash(store, fact_id),
    )
    ev.record_hash = record_hash(ev.core())
    store.conn.execute(
        "INSERT INTO fact_history (history_id,fact_id,action,action_at,actor,"
        "reason,note,payload,prev_hash,record_hash,seq) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (ev.history_id, ev.fact_id, ev.action, ev.action_at, ev.actor,
         ev.reason, ev.note, json.dumps(ev.payload, ensure_ascii=False, sort_keys=True),
         ev.prev_hash, ev.record_hash, seq))
    store._touch()
    return ev


def _same_payload(stored, want: dict) -> bool:
    if isinstance(stored, str):
        try:
            stored = json.loads(stored or "{}")
        except ValueError:
            stored = {}
    return dict(stored or {}) == dict(want or {})


def _row_to_event(row) -> M.FactHistoryEvent:
    p = row["payload"]
    if isinstance(p, str):
        try:
            p = json.loads(p or "{}")
        except ValueError:
            p = {}
    return M.FactHistoryEvent(
        history_id=row["history_id"], fact_id=row["fact_id"],
        action=row["action"], action_at=row["action_at"],
        actor=row["actor"] or "", reason=row["reason"] or "",
        note=row["note"] or "", payload=dict(p or {}),
        prev_hash=row["prev_hash"] or "", record_hash=row["record_hash"] or "")


def chain(store, fact_id: str) -> list[M.FactHistoryEvent]:
    rows = store.conn.execute(
        "SELECT * FROM fact_history WHERE fact_id=? ORDER BY seq", (fact_id,)
    ).fetchall()
    return [_row_to_event(r) for r in rows]


def verify(store, fact_id: str | None = None) -> dict:
    """哈希链完整性检查。

    返回 {ok, checked, broken_at, reasons}。`broken_at` 是第一条出问题的
    history_id —— 不报"整体不通过"，因为运维需要知道**从哪里**断的。

    检查三件事：
      1. 每条 `record_hash` 复算等于存值（内容未被改动）；
      2. 每条 `prev_hash` 等于上一条的 `record_hash`（没被插入/删除）；
      3. 首条 `prev_hash` 为空（链头正确）。
    """
    fact_ids: Iterable[str]
    if fact_id:
        fact_ids = [fact_id]
    else:
        fact_ids = [r["fact_id"] for r in store.conn.execute(
            "SELECT DISTINCT fact_id FROM fact_history").fetchall()]

    checked, reasons, broken = 0, [], ""
    for fid in fact_ids:
        prev = ""
        for ev in chain(store, fid):
            checked += 1
            if ev.prev_hash != prev:
                reasons.append(f"{ev.history_id}: prev_hash 断链"
                               f"（期望 {prev[:12] or 'EMPTY'}，实际 {ev.prev_hash[:12] or 'EMPTY'}）")
                broken = broken or ev.history_id
            want = record_hash(ev.core())
            if want != ev.record_hash:
                reasons.append(f"{ev.history_id}: record_hash 复算不符"
                               f"（存 {ev.record_hash[:12]}，算 {want[:12]}）")
                broken = broken or ev.history_id
            prev = ev.record_hash
    return {"ok": not reasons, "checked": checked,
            "broken_at": broken, "reasons": reasons}


# ---------------------------------------------------------------------------
# 历史 Fact ID 解析
# ---------------------------------------------------------------------------

def map_id(store, old_fact_id: str, current_fact_id: str, *,
           reason: str = "", at: str | None = None) -> None:
    """登记 `old → current` 映射。**只登记一次**，不允许改写已登记的映射。

    已登记且指向不同的目标 → 报错。因为"同一个旧 ID 指向两个新 ID"意味着
    拆分后又被合并，这种语义必须通过多步映射表达（old→mid, mid→new），
    而不是把 old 直接改指 new —— 否则第一跳的审计就丢了。
    """
    C.validate_id(old_fact_id, "fct")
    C.validate_id(current_fact_id, "fct")
    if old_fact_id == current_fact_id:
        return
    row = store.conn.execute(
        "SELECT current_fact_id FROM fact_id_map WHERE old_fact_id=?",
        (old_fact_id,)).fetchone()
    if row:
        if row["current_fact_id"] == current_fact_id:
            return
        raise M.FactError(
            f"{old_fact_id} 已映射到 {row['current_fact_id']}，"
            f"拒绝改写为 {current_fact_id}（拆分后又合并请登记多跳）")
    store.conn.execute(
        "INSERT INTO fact_id_map (old_fact_id,current_fact_id,reason,mapped_at) "
        "VALUES (?,?,?,?)",
        (old_fact_id, current_fact_id, reason or "", C.to_utc(at) or C.now_iso()))
    store._touch()


def resolve(store, old_fact_id: str, *, max_hops: int = 16) -> dict:
    """沿映射链解析到当前 Fact ID。

    返回 {fact_id, hops, path, resolved}：
      resolved=False 表示链走到一个不存在的 Fact（数据不全），不是"没有映射"。
    """
    path = [old_fact_id]
    cur = old_fact_id
    for _ in range(max_hops):
        row = store.conn.execute(
            "SELECT current_fact_id FROM fact_id_map WHERE old_fact_id=?",
            (cur,)).fetchone()
        if not row:
            exists = store.conn.execute(
                "SELECT 1 FROM facts WHERE fact_id=?", (cur,)).fetchone()
            return {"fact_id": cur, "hops": len(path) - 1, "path": path,
                    "resolved": bool(exists)}
        cur = row["current_fact_id"]
        if cur in path:                      # 环：映射写错了
            return {"fact_id": cur, "hops": len(path), "path": path + [cur],
                    "resolved": False}
        path.append(cur)
    return {"fact_id": cur, "hops": max_hops, "path": path, "resolved": False}


def resolve_many(store, ids: Iterable[str]) -> dict[str, str]:
    out = {}
    for i in ids:
        out[i] = resolve(store, i)["fact_id"]
    return out


# ---------------------------------------------------------------------------
# 拆分 / 合并 / 纠错的结构化审计
# ---------------------------------------------------------------------------

def audit_split(store, parent_fact_id: str, child_fact_ids: list[str], *,
                actor: str, reason: str, note: str = "",
                at: str | None = None) -> dict:
    """记录一次拆分。三件事必须同时发生，任何一步失败整体回滚：

      1. 父 Fact 状态 → SPLIT；
      2. 子 Fact 建好并指向父；
      3. 历史里留一条 SPLIT，payload 记录子 ID 列表与拆分依据。

    父 ID **不删除、不映射到单个子**。因为一个父拆成三个子时，
    `parent → ?` 没有唯一答案；强行指向某一个会让另外两个的证据在
    按 ID 回溯时全部丢失。`resolve()` 因此会停在 SPLIT 状态的父本身，
    调用方据 `history` 拿到子集。
    """
    C.validate_id(parent_fact_id, "fct")
    for c in child_fact_ids:
        C.validate_id(c, "fct")
    if not child_fact_ids:
        raise M.FactError("拆分必须给出至少一个子事实")
    if parent_fact_id in child_fact_ids:
        raise M.FactError("子事实不能包含父事实自身")
    at = C.to_utc(at) or C.now_iso()

    with store.tx():
        parent = store.get_fact(parent_fact_id)
        if not parent:
            raise M.FactError(f"父事实不存在：{parent_fact_id}")
        if parent.status not in (M.ACTIVE, M.SUPERSEDED):
            raise M.FactError(
                f"{parent_fact_id} 当前 {parent.status}，不允许拆分"
                f"（允许：ACTIVE / SUPERSEDED）")
        for c in child_fact_ids:
            ch = store.get_fact(c)
            if not ch:
                raise M.FactError(f"子事实不存在：{c}")
            if ch.fact_id == parent_fact_id:
                raise M.FactError("子事实不能是父事实")
            store.conn.execute(
                "INSERT OR IGNORE INTO fact_edges (parent_fact_id,child_fact_id,"
                "relation,created_at) VALUES (?,?,?,?)",
                (parent_fact_id, c, "SPLIT_INTO", at))
        store.set_fact_status(parent_fact_id, M.SPLIT,
                              reason=f"拆分为 {len(child_fact_ids)} 个事实")
        ev = append(store, parent_fact_id, M.A_SPLIT, actor=actor,
                    reason=reason, note=note, at=at,
                    payload={"children": list(child_fact_ids),
                             "child_count": len(child_fact_ids),
                             "parent_status_before": parent.status})
    return {"parent": parent_fact_id, "children": list(child_fact_ids),
            "history_id": ev.history_id, "record_hash": ev.record_hash}


def audit_merge(store, target_fact_id: str, source_fact_ids: list[str], *,
                actor: str, reason: str, note: str = "",
                at: str | None = None) -> dict:
    """记录一次合并。

    被合并的源 Fact **保留**（状态 MERGED），并登记 `source → target` 映射。
    保留而不是删除的理由：源 Fact 上挂着 evidence 和 claim 链接，删了这些
    引用就断了；而且"这条证据当初被归到哪个事实"是审计要回答的问题。
    """
    C.validate_id(target_fact_id, "fct")
    for s in source_fact_ids:
        C.validate_id(s, "fct")
    if not source_fact_ids:
        raise M.FactError("合并必须给出至少一个源事实")
    if target_fact_id in source_fact_ids:
        raise M.FactError("源事实不能包含目标事实自身")
    at = C.to_utc(at) or C.now_iso()

    with store.tx():
        target = store.get_fact(target_fact_id)
        if not target:
            raise M.FactError(f"目标事实不存在：{target_fact_id}")
        moved_evidence = moved_claims = 0
        for s in source_fact_ids:
            src = store.get_fact(s)
            if not src:
                raise M.FactError(f"源事实不存在：{s}")
            if src.status == M.RETRACTED:
                raise M.FactError(f"{s} 已 RETRACTED，不允许并入：撤回的事不应复活")
            moved_evidence += store.relink_fact_evidence(s, target_fact_id)
            moved_claims += store.relink_fact_claims(s, target_fact_id)
            store.conn.execute(
                "INSERT OR IGNORE INTO fact_edges (parent_fact_id,child_fact_id,"
                "relation,created_at) VALUES (?,?,?,?)",
                (target_fact_id, s, "MERGED_FROM", at))
            store.set_fact_status(s, M.MERGED, reason=f"并入 {target_fact_id}")
            map_id(store, s, target_fact_id, reason=reason or "merge", at=at)
            append(store, s, M.A_MERGE, actor=actor, reason=reason, note=note,
                   at=at, payload={"target": target_fact_id,
                                   "merged_evidence": moved_evidence,
                                   "merged_claims": moved_claims})
        ev = append(store, target_fact_id, M.A_MERGE, actor=actor,
                    reason=reason, note=note, at=at,
                    payload={"sources": list(source_fact_ids),
                             "evidence_moved": moved_evidence,
                             "claims_moved": moved_claims})
        store.bump_revision(target_fact_id)
    return {"target": target_fact_id, "sources": list(source_fact_ids),
            "evidence_moved": moved_evidence, "claims_moved": moved_claims,
            "history_id": ev.history_id, "record_hash": ev.record_hash}


def audit_correct(store, fact_id: str, *, field_name: str, old, new,
                  actor: str, reason: str, at: str | None = None) -> dict:
    """纠错：改字段值，但**旧值必须留在历史里**。

    这是"不允许新事实覆盖旧事实"在字段级的具体实现 —— 覆盖写入只有
    `facts` 表的新值，`fact_history.payload` 里永远有 `old`。
    """
    allowed = {"fact_text", "canon_text", "published_at", "stage", "predicate"}
    if field_name not in allowed:
        raise M.FactError(f"字段 {field_name!r} 不允许纠错（允许：{sorted(allowed)}）")
    at = C.to_utc(at) or C.now_iso()
    with store.tx():
        cur = store.get_fact(fact_id)
        if not cur:
            raise M.FactError(f"事实不存在：{fact_id}")
        before = getattr(cur, field_name)
        if str(before) == str(new):
            return {"fact_id": fact_id, "changed": False,
                    "reason": "新旧值相同，未写入"}
        store._conn.execute(
            f"UPDATE facts SET {field_name}=?, updated_at=?, revision=revision+1 "
            f"WHERE fact_id=?", (new, at, fact_id))
        store._touch()
        ev = append(store, fact_id, M.A_CORRECT, actor=actor, reason=reason,
                    at=at, payload={"field": field_name, "old": before,
                                    "new": new})
    return {"fact_id": fact_id, "changed": True, "old": before, "new": new,
            "history_id": ev.history_id}
