"""Event Registry：事件类型目录 + 事件注册表（PHASE-17 / 手册 21.2）。

为什么需要独立注册层
--------------------
现有 ``event_aggregate`` 负责**判定两条新闻是不是同一事件**，
``event_identity`` 负责**聚类与边界案例**，``signals`` 负责事件聚合后的报送。
三者都没有回答手册 21.2 提出的两个问题：

1. 一个事件到底属于哪种类型、这个类型属于哪个族、能否被撤回？
2. 事件被发现、确认、争议、归档、撤回的状态变化，事后能不能查？

所以这里不重复做聚类，只做**目录 + 身份 + 状态机 + 追加式审计**。
事件 ID 沿用 ``events.event_id``，不引入新前缀，避免与既有 16 个契约前缀冲突。

三条约束
--------
* 只读导入源库：``import_from()`` 用 ``mode=ro`` 打开，绝不写 PHASE-14/15 的源库。
* 状态只追加不覆盖：每次 ``transition()`` 写一条历史，并挂哈希链。
* 类型目录有版本：``CATALOG_VERSION`` 变化时可追溯，不静默改语义。

本模块只写调用方传入的隔离库；不改 schema.py、不碰生产库。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

import contracts as C
from fact_history import record_hash

CATALOG_VERSION = "evtreg-p17-1"

DISCOVERED = "DISCOVERED"
CONFIRMED = "CONFIRMED"
DISPUTED = "DISPUTED"
ARCHIVED = "ARCHIVED"
RETRACTED = "RETRACTED"

EVENT_STATUSES = (DISCOVERED, CONFIRMED, DISPUTED, ARCHIVED, RETRACTED)
TERMINAL_STATUSES = frozenset({ARCHIVED, RETRACTED})

# 状态机：争议可回到确认（新证据洗清），归档与撤回是终态。
# 不允许从 DISCOVERED 直接进 RETRACTED——没确认过的东西谈不上撤回。
TRANSITIONS: dict[str, tuple[str, ...]] = {
    DISCOVERED: (CONFIRMED, DISPUTED, ARCHIVED),
    CONFIRMED: (DISPUTED, ARCHIVED),
    DISPUTED: (CONFIRMED, ARCHIVED, RETRACTED),
    ARCHIVED: (),
    RETRACTED: (),
}

A_REGISTER = "REGISTER"
A_TRANSITION = "TRANSITION"
A_IMPORT = "IMPORT"
EVENT_ACTIONS = (A_REGISTER, A_TRANSITION, A_IMPORT)

# 类型 → 族。前 17 项来自 event_aggregate.TYPE_FAMILY（真实生产口径）；
# DEPARTURE 是 P15 回放库里实际存在、但旧 TYPE_FAMILY 没有覆盖的类型，
# 这里补进目录并显式标注 in_production=1，避免"库里有、目录里没有"。
_TYPE_FAMILY: dict[str, str] = {
    "RETIREMENT": "CAREER_END",
    "PLAYER_CAREER": "CAREER_END",
    "NATIONAL_TEAM": "CAREER_END",
    "DEPARTURE": "CAREER_END",
    "TRANSFER": "TRANSFER",
    "CONTRACT": "TRANSFER",
    "INJURY": "INJURY",
    "DISCIPLINE": "DISCIPLINE",
    "MATCH": "MATCH",
    "APPOINTMENT": "APPOINTMENT",
    "DEATH": "DEATH",
    "ILLNESS": "ILLNESS",
    "LEGAL": "INTEGRITY",
    "MATCH_FIXING": "INTEGRITY",
    "CLUB_OWNERSHIP": "GOVERNANCE",
    "GOVERNANCE": "GOVERNANCE",
    "SPONSORSHIP": "COMMERCIAL",
    "COMMERCIAL": "COMMERCIAL",
    "SAFETY_WELFARE": "SAFETY",
}
TYPE_FAMILY = dict(_TYPE_FAMILY)
EVENT_TYPES = tuple(sorted(TYPE_FAMILY))

# 回放库里真实出现的 5 类，用于目录审计时不误报"未登记类型"。
OBSERVED_IN_P15 = ("COMMERCIAL", "DISCIPLINE", "APPOINTMENT",
                   "DEPARTURE", "TRANSFER")

DDL = """
CREATE TABLE IF NOT EXISTS event_type_catalog (
    event_type    TEXT PRIMARY KEY,
    family        TEXT NOT NULL,
    label         TEXT NOT NULL,
    definition    TEXT NOT NULL,
    in_production INTEGER NOT NULL DEFAULT 0,
    version       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event_registry (
    event_id      TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    event_type    TEXT NOT NULL,
    family        TEXT NOT NULL,
    first_seen_at TEXT,
    status        TEXT NOT NULL,
    source_db     TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    payload       TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_er_status ON event_registry(status);
CREATE INDEX IF NOT EXISTS ix_er_family ON event_registry(family);
CREATE TABLE IF NOT EXISTS event_registry_history (
    history_id TEXT PRIMARY KEY,
    event_id   TEXT NOT NULL,
    seq        INTEGER NOT NULL,
    action     TEXT NOT NULL,
    old_status TEXT,
    new_status TEXT NOT NULL,
    reason     TEXT NOT NULL DEFAULT '',
    actor      TEXT NOT NULL DEFAULT '',
    action_at  TEXT NOT NULL,
    prev_hash  TEXT NOT NULL DEFAULT '',
    record_hash TEXT NOT NULL,
    payload    TEXT NOT NULL DEFAULT '{}',
    UNIQUE(event_id, seq)
);
CREATE INDEX IF NOT EXISTS ix_erh_event ON event_registry_history(event_id);
"""


class EventRegistryError(RuntimeError):
    """注册表契约违反（非法类型、非法跳转、篡改历史等）。"""


def _dump(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _load(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        got = json.loads(raw)
        return got if isinstance(got, dict) else {}
    except (TypeError, ValueError):
        return {}


class EventRegistry:
    """事件注册门面；``conn`` 是调用方的隔离库连接。"""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.conn.row_factory = sqlite3.Row

    # ---------------------------------------------------------------- schema
    def ensure_schema(self) -> "EventRegistry":
        # 逐条 execute 而不是 executescript：后者会隐式 COMMIT，
        # 把调用方外层 SAVEPOINT 一起释放掉（PHASE-15 踩过这个坑）。
        for stmt in DDL.split(";"):
            if stmt.strip():
                self.conn.execute(stmt)
        for et in EVENT_TYPES:
            self.conn.execute(
                "INSERT OR IGNORE INTO event_type_catalog "
                "(event_type,family,label,definition,in_production,version) "
                "VALUES (?,?,?,?,?,?)",
                (et, TYPE_FAMILY[et], et.replace("_", " ").title(),
                 f"由 {CATALOG_VERSION} 目录登记；族={TYPE_FAMILY[et]}",
                 1 if et in OBSERVED_IN_P15 else 0, CATALOG_VERSION))
        if not self.conn.in_transaction:
            self.conn.commit()
        return self

    # --------------------------------------------------------------- catalog
    def catalog(self, *, production_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM event_type_catalog"
        if production_only:
            sql += " WHERE in_production=1"
        sql += " ORDER BY event_type"
        return [dict(r) for r in self.conn.execute(sql)]

    def family_of(self, event_type: str) -> str:
        row = self.conn.execute(
            "SELECT family FROM event_type_catalog WHERE event_type=?",
            (event_type,)).fetchone()
        return row["family"] if row else ""

    # -------------------------------------------------------------- register
    def register(self, event_id: str, title: str, event_type: str, *,
                 first_seen_at: str | None = None, status: str = DISCOVERED,
                 source_db: str = "", payload: dict | None = None,
                 actor: str = "system", at: str | None = None) -> dict:
        """注册事件（幂等）。已存在的 event_id 原样返回，不覆盖任何字段。"""
        if status not in EVENT_STATUSES:
            raise EventRegistryError(f"未知状态：{status!r}")
        C.validate_id(event_id)  # 宽容读取：LEGACY 的 11 位 evt_ 也接受
        family = self.family_of(event_type)
        if not family:
            raise EventRegistryError(
                f"事件类型 {event_type!r} 不在目录 {CATALOG_VERSION} 中；"
                "先补目录，不要静默写空族")
        now = C.to_utc(at) or C.now_iso()
        seen = C.to_utc(first_seen_at)
        old = self.conn.execute(
            "SELECT * FROM event_registry WHERE event_id=?", (event_id,)).fetchone()
        if old:
            return dict(old)

        self.conn.execute(
            "INSERT INTO event_registry (event_id,title,event_type,family,"
            "first_seen_at,status,source_db,created_at,updated_at,payload) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (event_id, title or "", event_type, family, seen, status,
             source_db or "", now, now, _dump(payload or {})))
        seq = 1
        core = {"event_id": event_id, "seq": seq, "action": A_REGISTER,
                "old_status": None, "new_status": status, "reason": "",
                "actor": actor, "action_at": now, "payload": {}}
        self.conn.execute(
            "INSERT INTO event_registry_history (history_id,event_id,seq,action,"
            "old_status,new_status,reason,actor,action_at,prev_hash,record_hash,payload) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (C.new_id("aud", event_id, A_REGISTER, now, seq), event_id, seq,
             A_REGISTER, None, status, "", actor, now, "",
             record_hash(core), "{}"))
        row = self.conn.execute(
            "SELECT * FROM event_registry WHERE event_id=?", (event_id,)).fetchone()
        return dict(row)

    # ------------------------------------------------------------ transition
    def transition(self, event_id: str, new_status: str, *, reason: str = "",
                   actor: str = "system", at: str | None = None,
                   payload: dict | None = None) -> dict:
        """追加一次状态变更；非法跳转直接拒绝，不写半条。"""
        if new_status not in EVENT_STATUSES:
            raise EventRegistryError(f"未知状态：{new_status!r}")
        row = self.conn.execute(
            "SELECT * FROM event_registry WHERE event_id=?", (event_id,)).fetchone()
        if not row:
            raise EventRegistryError(f"事件未注册：{event_id}")
        old_status = row["status"]
        if new_status not in TRANSITIONS[old_status]:
            raise EventRegistryError(
                f"非法状态跳转：{old_status} → {new_status}；"
                f"允许 {TRANSITIONS[old_status]}")
        if not reason:
            raise EventRegistryError("状态变更必须给出 reason（审计要求）")
        now = C.to_utc(at) or C.now_iso()
        seq = (self.conn.execute(
            "SELECT COALESCE(MAX(seq),0) FROM event_registry_history "
            "WHERE event_id=?", (event_id,)).fetchone()[0] or 0) + 1
        prev = self.conn.execute(
            "SELECT record_hash FROM event_registry_history WHERE event_id=? "
            "ORDER BY seq DESC LIMIT 1", (event_id,)).fetchone()
        prev_hash = (prev["record_hash"] if prev else "") or ""
        core = {"event_id": event_id, "seq": seq, "action": A_TRANSITION,
                "old_status": old_status, "new_status": new_status,
                "reason": reason, "actor": actor or "system",
                "action_at": now, "payload": payload or {}}
        self.conn.execute(
            "INSERT INTO event_registry_history (history_id,event_id,seq,action,"
            "old_status,new_status,reason,actor,action_at,prev_hash,record_hash,payload) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (C.new_id("aud", event_id, A_TRANSITION, now, seq), event_id, seq,
             A_TRANSITION, old_status, new_status, reason, actor or "system",
             now, prev_hash, record_hash({**core, "prev_hash": prev_hash}),
             _dump(payload or {})))
        self.conn.execute(
            "UPDATE event_registry SET status=?, updated_at=? WHERE event_id=?",
            (new_status, now, event_id))
        return self.get(event_id)

    # ------------------------------------------------------------------ read
    def get(self, event_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM event_registry WHERE event_id=?", (event_id,)).fetchone()
        if not row:
            return None
        got = dict(row)
        got["payload"] = _load(got.get("payload"))
        return got

    def records(self, *, status: str | None = None,
                event_type: str | None = None,
                family: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM event_registry WHERE 1=1", []
        if status:
            sql += " AND status=?"; args.append(status)
        if event_type:
            sql += " AND event_type=?"; args.append(event_type)
        if family:
            sql += " AND family=?"; args.append(family)
        sql += " ORDER BY event_id"
        rows = []
        for r in self.conn.execute(sql, args):
            got = dict(r); got["payload"] = _load(got.get("payload"))
            rows.append(got)
        return rows

    def history(self, event_id: str) -> list[dict]:
        rows = []
        for r in self.conn.execute(
                "SELECT * FROM event_registry_history WHERE event_id=? ORDER BY seq",
                (event_id,)):
            got = dict(r); got["payload"] = _load(got.get("payload"))
            rows.append(got)
        return rows

    # --------------------------------------------------------------- import
    def import_from(self, source_db: str | Path, *,
                    source_label: str = "", limit: int | None = None) -> dict:
        """只读导入源库的 events 表；重复导入幂等。"""
        src = Path(source_db)
        if not src.exists():
            raise EventRegistryError(f"源库不存在：{src}")
        uri = "file:" + str(src.resolve()).replace("\\", "/") + "?mode=ro"
        ro = sqlite3.connect(uri, uri=True)
        ro.row_factory = sqlite3.Row
        try:
            names = {r[0] for r in ro.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if "events" not in names:
                raise EventRegistryError(f"源库没有 events 表：{src}")
            sql = ("SELECT event_id,title,event_type,first_seen_at,updated_at,payload "
                   "FROM events ORDER BY event_id")
            rows = ro.execute(sql).fetchall()
        finally:
            ro.close()
        if limit is not None:
            rows = rows[:limit]
        added = skipped = unknown_type = 0
        problems: list[str] = []
        for r in rows:
            eid = r["event_id"]
            if self.get(eid):
                skipped += 1
                continue
            et = r["event_type"] or ""
            if et not in TYPE_FAMILY:
                unknown_type += 1
                problems.append(f"{eid}: 未登记类型 {et!r}")
                et = "GOVERNANCE" if "GOVERNANCE" in TYPE_FAMILY else EVENT_TYPES[0]
            payload = _load(r["payload"])
            payload["imported_event_type"] = r["event_type"]
            self.register(
                eid, r["title"] or "", et,
                first_seen_at=r["first_seen_at"] or r["updated_at"],
                source_db=source_label or str(src.name), payload=payload,
                actor="import")
            added += 1
        return {"source": str(src.name), "read": len(rows), "added": added,
                "skipped": skipped, "unknown_type": unknown_type,
                "problems": problems}

    # ---------------------------------------------------------------- verify
    def verify(self) -> dict:
        checks: dict[str, bool] = {}
        problems: list[str] = []

        ids = [r[0] for r in self.conn.execute(
            "SELECT event_id FROM event_registry")]
        chain_ok = True
        for eid in ids:
            prev = ""
            for h in self.history(eid):
                core = {"event_id": eid, "seq": h["seq"], "action": h["action"],
                        "old_status": h["old_status"],
                        "new_status": h["new_status"], "reason": h["reason"],
                        "actor": h["actor"], "action_at": h["action_at"],
                        "payload": h["payload"]}
                if h["prev_hash"] != prev:
                    chain_ok = False
                    problems.append(f"{eid} seq={h['seq']}: prev_hash 断链")
                    prev = h["record_hash"]
                    continue
                # REGISTER 的 core 没有 prev_hash 字段；TRANSITION 有。
                if h["action"] == A_TRANSITION:
                    core["prev_hash"] = prev
                if record_hash(core) != h["record_hash"]:
                    chain_ok = False
                    problems.append(f"{eid} seq={h['seq']}: record_hash 不符")
                prev = h["record_hash"]
        checks["hash_chain"] = chain_ok

        no_history = [eid for eid in ids if not self.history(eid)]
        checks["every_event_has_history"] = not no_history
        if no_history:
            problems.append(f"无注册历史的事件：{no_history[:5]}")

        bad_status = [r["event_id"] for r in self.records()
                      if r["status"] not in EVENT_STATUSES]
        checks["status_vocabulary"] = not bad_status
        if bad_status:
            problems.append(f"非法状态：{bad_status[:5]}")

        unknown_types = sorted({r["event_type"] for r in self.records()}
                               - set(EVENT_TYPES))
        checks["catalog_covers_types"] = not unknown_types
        if unknown_types:
            problems.append(f"目录未覆盖类型：{unknown_types}")

        dup_seq = [r[0] for r in self.conn.execute(
            "SELECT event_id FROM event_registry_history "
            "GROUP BY event_id,seq HAVING COUNT(*)>1")]
        checks["unique_seq"] = not dup_seq
        if dup_seq:
            problems.append(f"seq 重复：{dup_seq[:5]}")

        return {"ok": all(checks.values()), "checks": checks,
                "problems": problems, "catalog_version": CATALOG_VERSION}

    def stats(self) -> dict:
        has = self.conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
            "AND name IN ('event_registry','event_registry_history',"
            "'event_type_catalog')").fetchone()[0]
        if has < 3:
            return {"table": "MISSING", "events": 0, "history": 0,
                    "types": 0}
        by_status = {r["status"]: r["n"] for r in self.conn.execute(
            "SELECT status,COUNT(*) n FROM event_registry GROUP BY status")}
        return {
            "table": "OK",
            "events": self.conn.execute(
                "SELECT COUNT(*) FROM event_registry").fetchone()[0],
            "history": self.conn.execute(
                "SELECT COUNT(*) FROM event_registry_history").fetchone()[0],
            "types": self.conn.execute(
                "SELECT COUNT(*) FROM event_type_catalog").fetchone()[0],
            "by_status": by_status,
            "catalog_version": CATALOG_VERSION,
        }
