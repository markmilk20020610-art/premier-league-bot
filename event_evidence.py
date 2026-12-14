"""Evidence ↔ Event 直连关联（PHASE-15 LINE B）。

## 为什么要直连，而不是走 event → claim → evidence

链路原来是 `Event ─event_claims─ Claim ─evidence.claim_id─ Evidence`。
它有一个说不上错、但用起来很难受的性质：**一条证据要挂到事件上，必须先有
一条 claim 把它归到该事件**。于是：

  · 同一篇稿子同时讲两件事（主帅下课 + 助教离队），只能归给一条 claim；
  · 想表达"这条证据只是背景提及"，没有地方放，只能硬塞成 SUPPORTS；
  · 想撤销某条证据与事件的关联，唯一的办法是删 evidence 行 —— 而那是
    claim 的证据，删了会影响另一条事件。

直连表把"证据与事件的关系"独立出来：有依据、有时间、有状态、可撤销、
撤销留痕。claim 链路保留不动，两条路都能查到，互为校验。

## 撤销不删除

撤销把 `status` 改成 `REVOKED` 并记 `revoked_at/reason/actor`，行仍在。
删行的代价是"这条证据曾经支持过这个事件"这件事无法再被查证 —— 而
审计要回答的恰恰是这一类问题。
"""

from __future__ import annotations

import hashlib
import json

import contracts as C
import fact_history as FH
import fact_models as M

# 关联依据：证据为什么会挂到这个事件上
B_DIRECT = "DIRECT"                    # 人工/上游明确指定
B_FROM_CLAIM = "DERIVED_FROM_CLAIM"    # 由 event_claims 链路推导
B_FACT = "FACT_BRIDGE"                 # 经由同一 Fact 关联
B_MENTION = "MENTION_ONLY"             # 仅在正文中被提及
BASES = (B_DIRECT, B_FROM_CLAIM, B_FACT, B_MENTION)

ST_ACTIVE = "ACTIVE"
ST_REVOKED = "REVOKED"

A_LINK = "LINK"
A_REVOKE = "REVOKE"

DDL = """
CREATE TABLE IF NOT EXISTS event_evidence (
    link_id       TEXT PRIMARY KEY,
    event_id      TEXT NOT NULL,
    evidence_id   TEXT NOT NULL,
    fact_id       TEXT NOT NULL DEFAULT '',
    basis         TEXT NOT NULL DEFAULT 'DERIVED_FROM_CLAIM',
    status        TEXT NOT NULL DEFAULT 'ACTIVE',
    linked_at     TEXT NOT NULL,
    linked_by     TEXT NOT NULL DEFAULT '',
    revoked_at    TEXT NOT NULL DEFAULT '',
    revoke_reason TEXT NOT NULL DEFAULT '',
    revoke_actor  TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_ee_active
    ON event_evidence(event_id, evidence_id) WHERE status='ACTIVE';
CREATE INDEX IF NOT EXISTS ix_ee_event ON event_evidence(event_id, status);
CREATE INDEX IF NOT EXISTS ix_ee_evidence ON event_evidence(evidence_id, status);
CREATE INDEX IF NOT EXISTS ix_ee_fact ON event_evidence(fact_id);

CREATE TABLE IF NOT EXISTS event_evidence_history (
    history_id  TEXT PRIMARY KEY,
    link_id     TEXT NOT NULL,
    event_id    TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    action      TEXT NOT NULL,
    action_at   TEXT NOT NULL,
    actor       TEXT NOT NULL DEFAULT '',
    reason      TEXT NOT NULL DEFAULT '',
    payload     TEXT NOT NULL DEFAULT '{}',
    prev_hash   TEXT NOT NULL DEFAULT '',
    record_hash TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_eeh_link ON event_evidence_history(link_id);
CREATE INDEX IF NOT EXISTS ix_eeh_event ON event_evidence_history(event_id);
"""


class EventEvidenceError(ValueError):
    pass


def ensure_schema(fs):
    owned = not fs.conn.in_transaction
    for stmt in [s.strip() for s in DDL.split(";") if s.strip()]:
        fs.conn.execute(stmt)
    if owned:
        fs.conn.commit()


def _payload(row) -> dict:
    p = row["payload"] if "payload" in row.keys() else {}
    if isinstance(p, str):
        try:
            p = json.loads(p or "{}")
        except ValueError:
            p = {}
    return dict(p or {})


def _hash(core: dict) -> str:
    return FH.record_hash(core)


def _append_history(fs, link: dict, action: str, *, actor: str = "",
                    reason: str = "", payload: dict | None = None,
                    at: str | None = None) -> dict:
    at = C.to_utc(at) or C.now_iso()
    prev = fs.conn.execute(
        "SELECT record_hash FROM event_evidence_history WHERE link_id=? "
        "ORDER BY rowid DESC LIMIT 1", (link["link_id"],)).fetchone()
    prev_hash = (prev["record_hash"] if prev else "") or ""
    hid = C.new_id("aud", link["link_id"], action, at, reason or "")
    core = {"history_id": hid, "link_id": link["link_id"],
            "event_id": link["event_id"], "evidence_id": link["evidence_id"],
            "action": action, "action_at": at, "actor": actor or "",
            "reason": reason or "", "payload": dict(payload or {}),
            "prev_hash": prev_hash}
    rh = _hash(core)
    fs.conn.execute(
        "INSERT OR IGNORE INTO event_evidence_history (history_id,link_id,"
        "event_id,evidence_id,action,action_at,actor,reason,payload,"
        "prev_hash,record_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (hid, core["link_id"], core["event_id"], core["evidence_id"], action,
         at, core["actor"], core["reason"],
         json.dumps(core["payload"], ensure_ascii=False, sort_keys=True),
         prev_hash, rh))
    return {**core, "record_hash": rh}


# ---------------------------------------------------------------------------
# 写
# ---------------------------------------------------------------------------

def link(fs, event_id: str, evidence_id: str, *, fact_id: str = "",
         basis: str = B_DIRECT, linked_by: str = "") -> dict:
    """建立关联。幂等：已存在 ACTIVE 关联时返回既有行并标记 `created=False`。

    同 (event, evidence) 允许多次撤销后再关联 —— 每次撤销都把旧行留成
    REVOKED，新关联是新的 link_id。这样"撤销—恢复"有完整轨迹。
    """
    C.validate_id(event_id, "evt")
    C.validate_id(evidence_id, "evd")
    if fact_id:
        C.validate_id(fact_id, "fct")
    if basis not in BASES:
        raise EventEvidenceError(f"未知关联依据：{basis!r}")

    row = fs.conn.execute(
        "SELECT * FROM event_evidence WHERE event_id=? AND evidence_id=? "
        "AND status='ACTIVE'", (event_id, evidence_id)).fetchone()
    if row:
        got = dict(row)
        if fact_id and not got["fact_id"]:
            fs.conn.execute("UPDATE event_evidence SET fact_id=? WHERE link_id=?",
                            (fact_id, got["link_id"]))
            fs._touch()
        got = dict(fs.conn.execute("SELECT * FROM event_evidence WHERE link_id=?",
                                   (got["link_id"],)).fetchone())
        got["created"] = False
        return got

    at = C.now_iso()
    # 序号参与 ID：撤销后重新关联时 (event, evidence) 相同，若 ID 只由
    # 三元组派生会与已撤销的旧 link 撞主键（实测 IntegrityError）。
    # 带上序号后既唯一又仍可复算（同一场景重放得到同一 ID）。
    nth = (fs.conn.execute(
        "SELECT COUNT(*) FROM event_evidence WHERE event_id=? AND evidence_id=?",
        (event_id, evidence_id)).fetchone()[0] or 0) + 1
    lid = C.new_id("eel", event_id, evidence_id, at, nth)
    fs.conn.execute(
        "INSERT INTO event_evidence (link_id,event_id,evidence_id,fact_id,basis,"
        "status,linked_at,linked_by) VALUES (?,?,?,?,?,?,?,?)",
        (lid, event_id, evidence_id, fact_id or "", basis, ST_ACTIVE, at,
         linked_by or ""))
    fs._touch()
    rec = dict(fs.conn.execute("SELECT * FROM event_evidence WHERE link_id=?",
                               (lid,)).fetchone())
    _append_history(fs, rec, A_LINK, actor=linked_by or "system",
                    reason=f"关联依据 {basis}",
                    payload={"basis": basis, "fact_id": fact_id or ""}, at=at)
    fs._touch()
    rec["created"] = True
    return rec


def revoke(fs, link_id: str, *, reason: str, actor: str) -> dict:
    """撤销关联。**不删行**，改状态并留历史。

    已撤销的再撤销是幂等的，`changed=False`。
    """
    if not (reason or "").strip():
        raise EventEvidenceError("撤销必须给出原因，否则事后无法解释")
    if not (actor or "").strip():
        raise EventEvidenceError("撤销必须给出 actor")
    row = fs.conn.execute("SELECT * FROM event_evidence WHERE link_id=?",
                          (link_id,)).fetchone()
    if not row:
        raise EventEvidenceError(f"关联不存在：{link_id}")
    rec = dict(row)
    if rec["status"] == ST_REVOKED:
        rec["changed"] = False
        return rec
    at = C.now_iso()
    fs.conn.execute(
        "UPDATE event_evidence SET status=?, revoked_at=?, revoke_reason=?, "
        "revoke_actor=? WHERE link_id=?",
        (ST_REVOKED, at, reason, actor, link_id))
    fs._touch()
    _append_history(fs, rec, A_REVOKE, actor=actor, reason=reason,
                    payload={"previous_status": ST_ACTIVE}, at=at)
    fs._touch()
    got = dict(fs.conn.execute("SELECT * FROM event_evidence WHERE link_id=?",
                               (link_id,)).fetchone())
    got["changed"] = True
    return got


def link_from_claims(fs, event_id: str, *, linked_by: str = "replay") -> dict:
    """把既有 `event_claims` 链路下的证据补成直连关联。

    这是**迁移/回放**专用入口，不是日常写入路径。它只补缺失的关联，
    不覆盖已有直连（已有直连可能带人工依据，不能被推导结果冲掉）。
    """
    claims = [r["claim_id"] for r in fs.conn.execute(
        "SELECT claim_id FROM event_claims WHERE event_id=?", (event_id,))]
    added = existing = 0
    for cid in claims:
        rows = fs.conn.execute(
            "SELECT evidence_id FROM evidence WHERE claim_id=?", (cid,)).fetchall()
        for r in rows:
            rec = link(fs, event_id, r["evidence_id"], basis=B_FROM_CLAIM,
                       linked_by=linked_by)
            if rec.get("created"):
                added += 1
            else:
                existing += 1
    return {"event_id": event_id, "claims": len(claims),
            "added": added, "existing": existing}


# ---------------------------------------------------------------------------
# 读
# ---------------------------------------------------------------------------

def evidence_for_event(fs, event_id: str, *, include_revoked: bool = False) -> list[dict]:
    sql = ("SELECT * FROM event_evidence WHERE event_id=?"
           + ("" if include_revoked else " AND status='ACTIVE'")
           + " ORDER BY linked_at, link_id")
    return [dict(r) for r in fs.conn.execute(sql, (event_id,)).fetchall()]


def events_for_evidence(fs, evidence_id: str, *,
                        include_revoked: bool = False) -> list[dict]:
    sql = ("SELECT * FROM event_evidence WHERE evidence_id=?"
           + ("" if include_revoked else " AND status='ACTIVE'")
           + " ORDER BY linked_at, link_id")
    return [dict(r) for r in fs.conn.execute(sql, (evidence_id,)).fetchall()]


def history_for(fs, link_id: str) -> list[dict]:
    return [dict(r) for r in fs.conn.execute(
        "SELECT * FROM event_evidence_history WHERE link_id=? ORDER BY rowid",
        (link_id,)).fetchall()]


def verify(fs, *, event_id: str | None = None) -> dict:
    """关联层完整性检查。

    检查四件事：
      1. 每条 ACTIVE 关联都有 LINK 历史；
      2. 每条 REVOKED 关联都有 REVOKE 历史且带原因/actor；
      3. 历史哈希链逐条自洽；
      4. 不存在指向不存在证据的悬空关联。
    """
    sql = "SELECT * FROM event_evidence"
    args: tuple = ()
    if event_id:
        sql += " WHERE event_id=?"
        args = (event_id,)
    rows = [dict(r) for r in fs.conn.execute(sql, args).fetchall()]

    problems, checked = [], 0
    for r in rows:
        hist = history_for(fs, r["link_id"])
        checked += 1
        if not hist:
            problems.append(f"{r['link_id']}: 无历史记录")
            continue
        acts = [h["action"] for h in hist]
        if r["status"] == ST_ACTIVE and A_LINK not in acts:
            problems.append(f"{r['link_id']}: ACTIVE 但无 LINK 历史")
        if r["status"] == ST_REVOKED:
            if A_REVOKE not in acts:
                problems.append(f"{r['link_id']}: REVOKED 但无 REVOKE 历史")
            if not r["revoke_reason"] or not r["revoke_actor"]:
                problems.append(f"{r['link_id']}: 撤销缺少原因或 actor")
        prev = ""
        for h in hist:
            core = {k: h[k] for k in ("history_id", "link_id", "event_id",
                                      "evidence_id", "action", "action_at",
                                      "actor", "reason", "prev_hash")}
            core["payload"] = _payload(h)
            if h["prev_hash"] != prev:
                problems.append(f"{h['history_id']}: 历史断链")
            if _hash(core) != h["record_hash"]:
                problems.append(f"{h['history_id']}: 历史哈希不符")
            prev = h["record_hash"]
        evd = fs.conn.execute("SELECT 1 FROM evidence WHERE evidence_id=?",
                              (r["evidence_id"],)).fetchone()
        if not evd:
            problems.append(f"{r['link_id']}: 悬空证据 {r['evidence_id']}")
    return {"ok": not problems, "checked": checked, "problems": problems}


def stats(fs) -> dict:
    q = lambda s: fs.conn.execute(s).fetchone()[0]  # noqa: E731
    return {
        "links": q("SELECT COUNT(*) FROM event_evidence"),
        "active": q("SELECT COUNT(*) FROM event_evidence WHERE status='ACTIVE'"),
        "revoked": q("SELECT COUNT(*) FROM event_evidence WHERE status='REVOKED'"),
        "history": q("SELECT COUNT(*) FROM event_evidence_history"),
        "events_covered": q("SELECT COUNT(DISTINCT event_id) FROM event_evidence"),
        "evidence_covered": q("SELECT COUNT(DISTINCT evidence_id) FROM event_evidence"),
        "multi_event_evidence": q(
            "SELECT COUNT(*) FROM (SELECT evidence_id FROM event_evidence "
            "WHERE status='ACTIVE' GROUP BY evidence_id HAVING COUNT(*)>1)"),
    }
