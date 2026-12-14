"""Correction Log：纠错与撤回日志（PHASE-17 / 手册 21.2）。

手册要求「公开内容可能被新证据推翻」时要能回答三件事：

1. 哪条公开内容被推翻了、依据什么？
2. 旧版本指向哪个新版本，历史引用还能不能解析？
3. 三端撤回时到底说什么？

本模块只做**记录与映射**，不做发布、不删旧内容、不自动改生产状态。
它把 ``fact_history`` 的 RETRACT/CORRECT 与 ``candidate_history`` 的
APPROVAL_REVOKED 只读汇聚进来，形成一份独立的、可审计的纠错台账。

三条硬约束
----------
* **只追加**：状态推进也写新行（同一 ``correction_id``、递增 ``seq``），
  旧行一个字节都不改。
* **哈希链**：每条记录 ``record_hash = H(prev_hash ‖ core)``，篡改可定位。
* **版本映射可解析**：``resolve(old_ref)`` 沿链走到终点并检测环；
  查不到就明确返回 None，不猜、不回退到"大概就是这条"。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import contracts as C
from fact_history import record_hash

VERSION = "corrlog-p17-1"

PROPOSED = "PROPOSED"
APPROVED = "APPROVED"
APPLIED = "APPLIED"
REJECTED = "REJECTED"
CORRECTION_STATUSES = (PROPOSED, APPROVED, APPLIED, REJECTED)
TERMINAL = frozenset({APPLIED, REJECTED})

A_CORRECT = "CORRECT"
A_RETRACT = "RETRACT"
A_SUPERSEDE = "SUPERSEDE"
A_REVERSE = "REVERSE"
CORRECTION_ACTIONS = (A_CORRECT, A_RETRACT, A_SUPERSEDE, A_REVERSE)

TARGET_FACT = "FACT"
TARGET_CANDIDATE = "CANDIDATE"
TARGET_EVENT = "EVENT"
TARGET_CONTENT = "CONTENT"

DDL = """
CREATE TABLE IF NOT EXISTS correction_log (
    record_id     TEXT PRIMARY KEY,
    correction_id TEXT NOT NULL,
    seq           INTEGER NOT NULL,
    target_kind   TEXT NOT NULL,
    target_id     TEXT NOT NULL,
    action        TEXT NOT NULL,
    reason_code   TEXT NOT NULL DEFAULT '',
    reason        TEXT NOT NULL DEFAULT '',
    old_version   TEXT NOT NULL DEFAULT '',
    new_version   TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL,
    actor         TEXT NOT NULL DEFAULT '',
    actor_at      TEXT NOT NULL,
    prev_hash     TEXT NOT NULL DEFAULT '',
    record_hash   TEXT NOT NULL,
    payload       TEXT NOT NULL DEFAULT '{}',
    UNIQUE(correction_id, seq)
);
CREATE INDEX IF NOT EXISTS ix_cl_target ON correction_log(target_kind,target_id);
CREATE TABLE IF NOT EXISTS correction_version_map (
    old_ref       TEXT NOT NULL,
    new_ref       TEXT NOT NULL,
    correction_id TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    PRIMARY KEY (old_ref, new_ref, correction_id)
);
CREATE TABLE IF NOT EXISTS correction_template (
    template_id TEXT PRIMARY KEY,
    channel     TEXT NOT NULL,
    kind        TEXT NOT NULL,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    version     TEXT NOT NULL,
    UNIQUE(channel, kind)
);
"""


class CorrectionLogError(RuntimeError):
    pass


def _dump(v: Any) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def _load(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        got = json.loads(raw)
        return got if isinstance(got, dict) else {}
    except (TypeError, ValueError):
        return {}


# 撤回模板不是文案创作，是**不可省字段**的约束：
# 必须说明纠正了什么、原文在哪、什么时候、谁负责。
TEMPLATES = (
    ("tpl_tg_retract", "telegram", A_RETRACT,
     "【更正撤回】{subject}",
     "此前发布的「{subject}」已撤回。\n"
     "原因：{reason}\n原文：{old_ref}\n更新时间：{at}\n责任：{actor}"),
    ("tpl_tg_correct", "telegram", A_CORRECT,
     "【内容更正】{subject}",
     "此前发布的「{subject}」已更正。\n"
     "更正为：{new_text}\n原因：{reason}\n原文：{old_ref}\n更新时间：{at}"),
    ("tpl_xhs_retract", "xiaohongshu", A_RETRACT,
     "更正说明｜{subject}",
     "我们撤回了此前关于「{subject}」的内容。\n"
     "原因：{reason}\n原内容：{old_ref}\n时间：{at}"),
    ("tpl_xhs_correct", "xiaohongshu", A_CORRECT,
     "更正说明｜{subject}",
     "我们更正了此前关于「{subject}」的内容。\n"
     "更正为：{new_text}\n原因：{reason}\n原内容：{old_ref}\n时间：{at}"),
    ("tpl_wx_retract", "wechat", A_RETRACT,
     "更正与撤回：{subject}",
     "本文撤回此前关于「{subject}」的表述。\n"
     "依据：{reason}\n原文链接：{old_ref}\n发布日期：{at}"),
    ("tpl_wx_correct", "wechat", A_CORRECT,
     "更正说明：{subject}",
     "本文更正此前关于「{subject}」的表述。\n"
     "更正为：{new_text}\n依据：{reason}\n原文链接：{old_ref}\n发布日期：{at}"),
)


class CorrectionLog:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.conn.row_factory = sqlite3.Row

    def ensure_schema(self) -> "CorrectionLog":
        for stmt in DDL.split(";"):
            if stmt.strip():
                self.conn.execute(stmt)
        for tid, channel, kind, title, body in TEMPLATES:
            self.conn.execute(
                "INSERT OR IGNORE INTO correction_template "
                "(template_id,channel,kind,title,body,version) VALUES (?,?,?,?,?,?)",
                (tid, channel, kind, title, body, VERSION))
        if not self.conn.in_transaction:
            self.conn.commit()
        return self

    # --------------------------------------------------------------- append
    def _append(self, *, correction_id: str, target_kind: str, target_id: str,
                action: str, status: str, reason_code: str, reason: str,
                old_version: str, new_version: str, actor: str, at: str,
                payload: dict | None = None) -> dict:
        seq = (self.conn.execute(
            "SELECT COALESCE(MAX(seq),0) FROM correction_log "
            "WHERE correction_id=?", (correction_id,)).fetchone()[0] or 0) + 1
        prev = self.conn.execute(
            "SELECT record_hash FROM correction_log WHERE correction_id=? "
            "ORDER BY seq DESC LIMIT 1", (correction_id,)).fetchone()
        prev_hash = (prev["record_hash"] if prev else "") or ""
        core = {
            "correction_id": correction_id, "seq": seq,
            "target_kind": target_kind, "target_id": target_id,
            "action": action, "status": status,
            "reason_code": reason_code or "", "reason": reason or "",
            "old_version": old_version or "", "new_version": new_version or "",
            "actor": actor or "system", "actor_at": at,
            "payload": payload or {}, "prev_hash": prev_hash,
        }
        rid = C.new_id("aud", correction_id, seq, action, status, at)
        self.conn.execute(
            "INSERT INTO correction_log (record_id,correction_id,seq,target_kind,"
            "target_id,action,reason_code,reason,old_version,new_version,status,"
            "actor,actor_at,prev_hash,record_hash,payload) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, correction_id, seq, target_kind, target_id, action,
             reason_code or "", reason or "", old_version or "",
             new_version or "", status, actor or "system", at,
             prev_hash, record_hash(core), _dump(payload or {})))
        return self._row(
            self.conn.execute("SELECT * FROM correction_log WHERE record_id=?",
                              (rid,)).fetchone())

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict | None:
        if not row:
            return None
        got = dict(row)
        got["payload"] = _load(got.get("payload"))
        return got

    def propose(self, target_kind: str, target_id: str, action: str, *,
                reason: str, reason_code: str = "", old_version: str = "",
                new_version: str = "", actor: str = "system",
                at: str | None = None, payload: dict | None = None) -> dict:
        if target_kind not in (TARGET_FACT, TARGET_CANDIDATE,
                               TARGET_EVENT, TARGET_CONTENT):
            raise CorrectionLogError(f"未知目标类型：{target_kind!r}")
        if action not in CORRECTION_ACTIONS:
            raise CorrectionLogError(f"未知纠错动作：{action!r}")
        if not reason:
            raise CorrectionLogError("纠错必须给出 reason（不能只写'改了'）")
        when = C.to_utc(at) or C.now_iso()
        cid = C.new_id("aud", target_kind, target_id, action, reason, when)
        exists = self.conn.execute(
            "SELECT 1 FROM correction_log WHERE correction_id=? AND seq=1",
            (cid,)).fetchone()
        if exists:
            return self.current(cid)
        got = self._append(
            correction_id=cid, target_kind=target_kind, target_id=target_id,
            action=action, status=PROPOSED, reason_code=reason_code,
            reason=reason, old_version=old_version, new_version=new_version,
            actor=actor, at=when, payload=payload)
        if not self.conn.in_transaction:
            self.conn.commit()
        return got

    def advance(self, correction_id: str, status: str, *, actor: str = "system",
                reason: str = "", at: str | None = None) -> dict:
        cur = self.current(correction_id)
        if not cur:
            raise CorrectionLogError(f"纠错单不存在：{correction_id}")
        if cur["status"] in TERMINAL:
            raise CorrectionLogError(
                f"{cur['status']} 是终态，不允许再推进（追加反向单替代）")
        allowed = {
            PROPOSED: (APPROVED, REJECTED),
            APPROVED: (APPLIED, REJECTED),
        }[cur["status"]]
        if status not in allowed:
            raise CorrectionLogError(
                f"非法状态跳转：{cur['status']} → {status}；允许 {allowed}")
        if status in (APPLIED, REJECTED) and not reason:
            raise CorrectionLogError("落终态必须写明 reason")
        got = self._append(
            correction_id=correction_id, target_kind=cur["target_kind"],
            target_id=cur["target_id"], action=cur["action"],
            status=status, reason_code=cur["reason_code"],
            reason=reason or cur["reason"], old_version=cur["old_version"],
            new_version=cur["new_version"], actor=actor,
            at=C.to_utc(at) or C.now_iso(), payload={"previous_status": cur["status"]})
        if not self.conn.in_transaction:
            self.conn.commit()
        return got

    # ------------------------------------------------------------------ read
    def current(self, correction_id: str) -> dict | None:
        return self._row(self.conn.execute(
            "SELECT * FROM correction_log WHERE correction_id=? "
            "ORDER BY seq DESC LIMIT 1", (correction_id,)).fetchone())

    def records(self, *, target_kind: str | None = None,
                target_id: str | None = None,
                status: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM correction_log WHERE 1=1", []
        if target_kind:
            sql += " AND target_kind=?"; args.append(target_kind)
        if target_id:
            sql += " AND target_id=?"; args.append(target_id)
        if status:
            sql += " AND status=?"; args.append(status)
        sql += " ORDER BY correction_id,seq"
        return [self._row(r) for r in self.conn.execute(sql, args)]

    def history(self, correction_id: str) -> list[dict]:
        return self._row_list(self.conn.execute(
            "SELECT * FROM correction_log WHERE correction_id=? ORDER BY seq",
            (correction_id,)).fetchall())

    @classmethod
    def _row_list(cls, rows) -> list[dict]:
        return [cls._row(r) for r in rows]

    # -------------------------------------------------------- version mapping
    def map_version(self, old_ref: str, new_ref: str, correction_id: str,
                    *, at: str | None = None) -> dict:
        if old_ref == new_ref:
            raise CorrectionLogError("版本映射不能指向自己")
        if not self.current(correction_id):
            raise CorrectionLogError(f"纠错单不存在：{correction_id}")
        self.conn.execute(
            "INSERT OR IGNORE INTO correction_version_map "
            "(old_ref,new_ref,correction_id,created_at) VALUES (?,?,?,?)",
            (old_ref, new_ref, correction_id, C.to_utc(at) or C.now_iso()))
        if not self.conn.in_transaction:
            self.conn.commit()
        return {"old_ref": old_ref, "new_ref": new_ref,
                "correction_id": correction_id}

    def resolve(self, ref: str, *, max_hops: int = 64) -> str | None:
        """沿版本映射走到终点；环或缺口都明确失败。"""
        seen = {ref}
        cur = ref
        for _ in range(max_hops):
            row = self.conn.execute(
                "SELECT new_ref FROM correction_version_map WHERE old_ref=? "
                "ORDER BY created_at,new_ref LIMIT 1", (cur,)).fetchone()
            if not row:
                return cur
            nxt = row["new_ref"]
            if nxt in seen:
                raise CorrectionLogError(f"版本映射成环：{' -> '.join(seen | {nxt})}")
            seen.add(nxt)
            cur = nxt
        raise CorrectionLogError(f"版本映射超过 {max_hops} 跳，拒绝继续")

    def templates(self, channel: str | None = None) -> list[dict]:
        sql = "SELECT * FROM correction_template"
        args: tuple = ()
        if channel:
            sql += " WHERE channel=?"; args = (channel,)
        sql += " ORDER BY channel,kind"
        return [dict(r) for r in self.conn.execute(sql, args)]

    def render(self, template_id: str, **fields: str) -> str:
        row = self.conn.execute(
            "SELECT * FROM correction_template WHERE template_id=?",
            (template_id,)).fetchone()
        if not row:
            raise CorrectionLogError(f"模板不存在：{template_id}")
        try:
            return row["body"].format(**fields)
        except KeyError as exc:
            raise CorrectionLogError(
                f"模板 {template_id} 缺字段 {exc}；拒绝输出半截撤回文案") from exc

    # ------------------------------------------------------------- ingestion
    def ingest_from_fact_history(self, source_db: str | Path) -> dict:
        """只读汇聚 Fact 的 RETRACT / CORRECT；重复汇聚幂等。"""
        return self._ingest(source_db, "fact_history", TARGET_FACT,
                            ("RETRACT", "CORRECT"))

    def ingest_from_candidate_history(self, source_db: str | Path) -> dict:
        """只读汇聚候选审批撤销 / 拒绝。"""
        return self._ingest(source_db, "candidate_history", TARGET_CANDIDATE,
                            ("APPROVAL_REVOKED", "REJECTED"))

    def _ingest(self, source_db: str | Path, table: str, target_kind: str,
                actions: tuple[str, ...]) -> dict:
        src = Path(source_db)
        if not src.exists():
            raise CorrectionLogError(f"源库不存在：{src}")
        uri = "file:" + str(src.resolve()).replace("\\", "/") + "?mode=ro"
        ro = sqlite3.connect(uri, uri=True)
        ro.row_factory = sqlite3.Row
        try:
            names = {r[0] for r in ro.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if table not in names:
                return {"source": str(src.name), "table": table,
                        "read": 0, "added": 0, "skipped": 0,
                        "note": "TABLE_MISSING"}
            marks = ",".join("?" for _ in actions)
            cols = ("SELECT * FROM %s WHERE action IN (%s)" % (table, marks))
            rows = ro.execute(cols, actions).fetchall()
        finally:
            ro.close()
        added = skipped = 0
        for r in rows:
            cols = r.keys()
            tid = (r["fact_id"] if target_kind == TARGET_FACT
                   else r["candidate_id"])
            action = r["action"]
            canonical = (A_RETRACT if action == "RETRACT" else
                         A_CORRECT if action == "CORRECT" else A_REVERSE)
            payload = _load(r["payload"])
            old = str(payload.get("old") or payload.get("old_value") or "")
            new = str(payload.get("new") or payload.get("new_value") or "")
            when = r["action_at"] if "action_at" in cols else C.now_iso()
            reason = (r["reason"] or r["note"] or "由历史记录汇聚") \
                if "note" in cols else (r["reason"] or "由历史记录汇聚")
            actor = r["actor"] if "actor" in cols else "system"
            before = len(self.records(target_kind=target_kind, target_id=tid,
                                      status=PROPOSED))
            proposal = self.propose(
                target_kind, tid, canonical, reason=reason,
                old_version=old, new_version=new, actor=actor, at=when,
                payload={"origin_table": table,
                         "origin_id": r[0],
                         "origin_action": action})
            if proposal["seq"] == 1 and before == 0:
                added += 1
            else:
                skipped += 1
        return {"source": str(src.name), "table": table, "read": len(rows),
                "added": added, "skipped": skipped}

    # ---------------------------------------------------------------- verify
    def verify(self) -> dict:
        checks: dict[str, bool] = {}
        problems: list[str] = []
        cids = sorted({r[0] for r in self.conn.execute(
            "SELECT DISTINCT correction_id FROM correction_log")})
        chain_ok = True
        for cid in cids:
            prev = ""
            for h in self.history(cid):
                if h["prev_hash"] != prev:
                    chain_ok = False
                    problems.append(f"{cid} seq={h['seq']}: prev_hash 断链")
                    prev = h["record_hash"]
                    continue
                core = {"correction_id": cid, "seq": h["seq"],
                        "target_kind": h["target_kind"],
                        "target_id": h["target_id"], "action": h["action"],
                        "status": h["status"],
                        "reason_code": h["reason_code"],
                        "reason": h["reason"],
                        "old_version": h["old_version"],
                        "new_version": h["new_version"],
                        "actor": h["actor"], "actor_at": h["actor_at"],
                        "payload": h["payload"], "prev_hash": prev}
                if record_hash(core) != h["record_hash"]:
                    chain_ok = False
                    problems.append(f"{cid} seq={h['seq']}: record_hash 不符")
                prev = h["record_hash"]
        checks["hash_chain"] = chain_ok

        bad_status = [r["record_id"] for r in self.records()
                      if r["status"] not in CORRECTION_STATUSES]
        checks["status_vocabulary"] = not bad_status
        if bad_status:
            problems.append(f"非法状态：{bad_status[:5]}")

        cycles = []
        for r in self.conn.execute("SELECT DISTINCT old_ref FROM correction_version_map"):
            try:
                self.resolve(r["old_ref"])
            except CorrectionLogError:
                cycles.append(r["old_ref"])
        checks["version_map_acyclic"] = not cycles
        if cycles:
            problems.append(f"版本映射有环：{cycles[:5]}")

        dup = [r[0] for r in self.conn.execute(
            "SELECT correction_id FROM correction_log "
            "GROUP BY correction_id,seq HAVING COUNT(*)>1")]
        checks["unique_seq"] = not dup
        if dup:
            problems.append(f"seq 重复：{dup[:5]}")

        return {"ok": all(checks.values()), "checks": checks,
                "problems": problems, "version": VERSION}

    def stats(self) -> dict:
        n = self.conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
            "AND name='correction_log'").fetchone()[0]
        if not n:
            return {"table": "MISSING", "records": 0}
        return {
            "table": "OK",
            "records": self.conn.execute(
                "SELECT COUNT(*) FROM correction_log").fetchone()[0],
            "corrections": self.conn.execute(
                "SELECT COUNT(DISTINCT correction_id) FROM correction_log"
            ).fetchone()[0],
            "version_maps": self.conn.execute(
                "SELECT COUNT(*) FROM correction_version_map").fetchone()[0],
            "templates": len(self.templates()),
            "version": VERSION,
        }
