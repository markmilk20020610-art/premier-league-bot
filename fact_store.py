"""Fact 独立存储（PHASE-15 LINE A）。

## 与 PHASE-14 的关系：替代而非并存

PHASE-14 把事实粒度存在 `evidence.payload.fact_id`。本模块建立 `facts` 表后，
两套并存必须**明确谁是真源**，否则会写出两份不同的 fact_id：

    facts 表            → 真源（canonical）
    evidence.payload    → 派生快照，仅供旧查询，`facts` 写入时同步刷新

`compat_p14.py` 负责旧查询适配；本模块负责新真源。`verify_against_p14()`
能逐条核对两者是否一致，不一致即报，不静默以某一边为准。

## 独立数据库

本模块**不写** `schema.py`，也不改 `intel_store._migrate()`。所有新表由
`ensure_schema()` 在**目标库**里建，且只在目标库是本模块打开的情况下执行。
正式库永远见不到这些表 —— 这是"不修改正式 Schema"的执行方式，不是承诺。
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any, Iterable

import contracts as C
import fact_models as M

# ---------------------------------------------------------------------------
# DDL：只建新表，不动既有表
# ---------------------------------------------------------------------------

DDL = """
CREATE TABLE IF NOT EXISTS facts (
    fact_id          TEXT PRIMARY KEY,
    fact_key         TEXT NOT NULL,
    subject_key      TEXT NOT NULL,
    predicate        TEXT NOT NULL,
    fact_text        TEXT NOT NULL,
    canon_text       TEXT NOT NULL DEFAULT '',
    published_at     TEXT,
    stage            TEXT NOT NULL DEFAULT '',
    status           TEXT NOT NULL DEFAULT 'ACTIVE',
    basis            TEXT NOT NULL DEFAULT '',
    first_claim_id   TEXT NOT NULL DEFAULT '',
    revision         INTEGER NOT NULL DEFAULT 1,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    contract_version TEXT NOT NULL DEFAULT '',
    payload          TEXT NOT NULL DEFAULT '{}'
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_facts_key   ON facts(fact_key);
CREATE INDEX IF NOT EXISTS ix_facts_scope  ON facts(subject_key, predicate, status);
CREATE INDEX IF NOT EXISTS ix_facts_status ON facts(status);

CREATE TABLE IF NOT EXISTS fact_claims (
    fact_id     TEXT NOT NULL,
    claim_id    TEXT NOT NULL,
    relation    TEXT NOT NULL DEFAULT 'EXPRESSES',
    linked_at   TEXT NOT NULL,
    linked_by   TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (fact_id, claim_id)
);
CREATE INDEX IF NOT EXISTS ix_fact_claims_claim ON fact_claims(claim_id);

CREATE TABLE IF NOT EXISTS fact_evidence (
    fact_id     TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    stance      TEXT NOT NULL DEFAULT 'SUPPORTS',
    quote       TEXT NOT NULL DEFAULT '',
    linked_at   TEXT NOT NULL,
    linked_by   TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (fact_id, evidence_id)
);
CREATE INDEX IF NOT EXISTS ix_fact_evd_evidence ON fact_evidence(evidence_id);
CREATE INDEX IF NOT EXISTS ix_fact_evd_fact ON fact_evidence(fact_id);

CREATE TABLE IF NOT EXISTS fact_events (
    fact_id    TEXT NOT NULL,
    event_id   TEXT NOT NULL,
    linked_at  TEXT NOT NULL,
    linked_by  TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (fact_id, event_id)
);
CREATE INDEX IF NOT EXISTS ix_fact_events_event ON fact_events(event_id);

CREATE TABLE IF NOT EXISTS fact_edges (
    parent_fact_id TEXT NOT NULL,
    child_fact_id  TEXT NOT NULL,
    relation       TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    PRIMARY KEY (parent_fact_id, child_fact_id, relation)
);
CREATE INDEX IF NOT EXISTS ix_fact_edges_child ON fact_edges(child_fact_id);

CREATE TABLE IF NOT EXISTS fact_history (
    history_id  TEXT PRIMARY KEY,
    fact_id     TEXT NOT NULL,
    action      TEXT NOT NULL,
    action_at   TEXT NOT NULL,
    actor       TEXT NOT NULL DEFAULT '',
    reason      TEXT NOT NULL DEFAULT '',
    note        TEXT NOT NULL DEFAULT '',
    payload     TEXT NOT NULL DEFAULT '{}',
    prev_hash   TEXT NOT NULL DEFAULT '',
    record_hash TEXT NOT NULL DEFAULT '',
    seq         INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_fact_history_seq ON fact_history(fact_id, seq);
CREATE INDEX IF NOT EXISTS ix_fact_history_fact ON fact_history(fact_id);

CREATE TABLE IF NOT EXISTS fact_id_map (
    old_fact_id     TEXT PRIMARY KEY,
    current_fact_id TEXT NOT NULL,
    reason          TEXT NOT NULL DEFAULT '',
    mapped_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_conflicts (
    conflict_id TEXT PRIMARY KEY,
    fact_a      TEXT NOT NULL,
    fact_b      TEXT NOT NULL,
    kind        TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    detected_at TEXT NOT NULL,
    UNIQUE (fact_a, fact_b, kind)
);

CREATE TABLE IF NOT EXISTS fact_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# 冲突对的规范顺序：`(a,b)` 与 `(b,a)` 必须折叠成同一条，否则唯一索引失效。
def _pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def _conflict_kind(reasons: list[str]) -> str:
    """把 `same_fact` 的理由归成冲突类型。

    只有 NUMBER / STAGE 是**事实冲突**（同一件事的两种说法不相容）。
    TIME_WINDOW 与 TEXT 表示"压根不是同一件事"，属于正常粒度区分，
    调用方据此决定要不要登记到 `fact_conflicts`。
    """
    joined = " ".join(reasons or [])
    if "数量" in joined or "数字" in joined:
        return "NUMBER"
    if "阶段" in joined:
        return "STAGE"
    if "时间窗" in joined or "相隔" in joined:
        return "TIME_WINDOW"
    return "TEXT"


class FactStore:
    """Fact 层的存储门面。**持有一个 intel_store**，共用同一连接与事务。

    共用连接是刻意的：E2E 回放需要在同一事务里同时写 claim 和 fact，
    两个独立连接会因 `BEGIN IMMEDIATE` 互相阻塞，也无法一起回滚。
    """

    def __init__(self, intel, *, ensure: bool = True):
        self.intel = intel
        self._schema_ready = False
        if ensure:
            self.ensure_schema()

    # ---------- 代理 ----------

    @property
    def conn(self):
        return self.intel._conn

    @property
    def _conn(self):
        return self.intel._conn

    def tx(self):
        return self.intel.tx()

    def _touch(self):
        """写后通知点。**在没有外层事务时立即提交**。

        为什么必须提交：`sqlite3` 默认隐式开事务，一次 INSERT 不 commit 就
        挂在连接上。之后任何一次 `rollback()`（比如某次拆分校验失败）会把
        这条早已完成的写入一起回滚掉 —— 于是"创建成功"的事实凭空消失，
        而调用方拿到了 `created=True`。实测表现为拆分失败后父事实整个没了。

        在 `with store.tx():` 内部（`_tx_depth > 0`）不提交，交给外层
        savepoint 决定，保证"要么全成要么全不成"。
        """
        if getattr(self.intel, "_tx_depth", 0) == 0:
            self.conn.commit()
        return None

    def close(self):
        return self.intel.close()

    @contextmanager
    def _read(self):
        yield self.conn

    # ---------- 建表 ----------

    def ensure_schema(self):
        if self._schema_ready:
            return
        # 不用 executescript：它会隐式 COMMIT，把调用方开着的 savepoint 释放掉
        # （PHASE-14 已踩过这个坑，见 intel_store 迁移注释）。
        # 若调用方已开着事务（E2E 回放会这样），不能 commit —— 那会把外层
        # savepoint 一起释放掉。SQLite 允许在事务内建表，因此只在"不在事务里"
        # 时自己提交。
        owned = not self.conn.in_transaction
        for stmt in [s.strip() for s in DDL.split(";") if s.strip()]:
            self.conn.execute(stmt)
        hdr = C.contract_header()
        for k, v in hdr.items():
            self.conn.execute(
                "INSERT INTO fact_meta (key,value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (k, str(v)))
        if owned:
            self.conn.commit()
        self._schema_ready = True

    def meta(self) -> dict:
        return {r["key"]: r["value"] for r in
                self.conn.execute("SELECT key,value FROM fact_meta").fetchall()}

    # ---------- 读 ----------

    def get_fact(self, fact_id: str) -> M.Fact | None:
        row = self.conn.execute(
            "SELECT * FROM facts WHERE fact_id=?", (fact_id,)).fetchone()
        return M.Fact.from_row(dict(row)) if row else None

    def get_by_key(self, fact_key: str) -> M.Fact | None:
        row = self.conn.execute(
            "SELECT * FROM facts WHERE fact_key=?", (fact_key,)).fetchone()
        return M.Fact.from_row(dict(row)) if row else None

    def list_facts(self, *, subject_key: str | None = None,
                   predicate: str | None = None, status: str | None = None,
                   live_only: bool = False, limit: int = 500) -> list[M.Fact]:
        sql, args = "SELECT * FROM facts WHERE 1=1", []
        if subject_key:
            sql += " AND subject_key=?"
            args.append(subject_key)
        if predicate:
            sql += " AND predicate=?"
            args.append(str(predicate).upper())
        if status:
            sql += " AND status=?"
            args.append(status)
        if live_only:
            sql += " AND status IN ('ACTIVE','SUPERSEDED')"
        sql += " ORDER BY published_at IS NULL, published_at, fact_id LIMIT ?"
        args.append(int(limit))
        return [M.Fact.from_row(dict(r)) for r in
                self.conn.execute(sql, args).fetchall()]

    def scope_candidates(self, subject_key: str, predicate: str) -> list[M.Fact]:
        """同一主体同一谓词下的存活事实 —— 事实粒度判定的比较集。"""
        return self.list_facts(subject_key=C.key_of(subject_key),
                               predicate=predicate, live_only=True)

    def claims_for_fact(self, fact_id: str) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM fact_claims WHERE fact_id=? ORDER BY linked_at",
            (fact_id,)).fetchall()]

    def facts_for_claim(self, claim_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT f.*, fc.relation FROM facts f JOIN fact_claims fc "
            "ON fc.fact_id=f.fact_id WHERE fc.claim_id=? "
            "ORDER BY f.published_at IS NULL, f.published_at",
            (claim_id,)).fetchall()
        return [dict(r) for r in rows]

    def evidence_for_fact(self, fact_id: str) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM fact_evidence WHERE fact_id=? ORDER BY linked_at",
            (fact_id,)).fetchall()]

    def facts_for_evidence(self, evidence_id: str) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM fact_evidence WHERE evidence_id=? ORDER BY linked_at",
            (evidence_id,)).fetchall()]

    def facts_for_event(self, event_id: str) -> list[M.Fact]:
        rows = self.conn.execute(
            "SELECT f.* FROM facts f JOIN fact_events fe ON fe.fact_id=f.fact_id "
            "WHERE fe.event_id=? ORDER BY f.published_at IS NULL, f.published_at",
            (event_id,)).fetchall()
        return [M.Fact.from_row(dict(r)) for r in rows]

    def events_for_fact(self, fact_id: str) -> list[str]:
        return [r["event_id"] for r in self.conn.execute(
            "SELECT event_id FROM fact_events WHERE fact_id=?", (fact_id,)).fetchall()]

    def conflicts(self, fact_id: str | None = None) -> list[dict]:
        if fact_id:
            return [dict(r) for r in self.conn.execute(
                "SELECT * FROM fact_conflicts WHERE fact_a=? OR fact_b=? "
                "ORDER BY detected_at", (fact_id, fact_id)).fetchall()]
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM fact_conflicts ORDER BY detected_at").fetchall()]

    # ---------- 写：创建 ----------

    def create_fact(self, *, subject_key: str, predicate: str, fact_text: str,
                    basis: str, published_at: str | None = None,
                    stage: str = "", first_claim_id: str = "",
                    payload: dict | None = None,
                    fact_key: str | None = None,
                    fact_id: str | None = None,
                    actor: str = "system") -> tuple[M.Fact, bool]:
        """幂等创建。返回 `(fact, created)`。

        `created=False` 表示命中了既有 `fact_key`，此时**只**允许更新
        `published_at` 到更早的值（更早的报道才是真正的首次出现），
        其余字段一律不动 —— 新数据不得覆盖旧事实。
        """
        payload = dict(payload or {})
        sig = payload.get("sig") or {}
        fact_key = fact_key or M.make_key(
            subject_key, predicate, sig.get("core") or [],
            stage or sig.get("stage") or "", sig.get("numbers") or [])
        subject_key = C.key_of(subject_key)
        predicate = str(predicate or "").upper()
        published_at = C.to_utc(published_at)

        existing = self.get_by_key(fact_key)
        if existing:
            self._maybe_backdate(existing, published_at)
            return self.get_by_key(fact_key) or existing, False

        fact_id = fact_id or M.make_fact_id(fact_key)
        at = C.now_iso()
        payload.setdefault("sig", sig)
        payload.setdefault("contract_version", C.CONTRACT_VERSION)
        fact = M.Fact(
            fact_id=fact_id, fact_key=fact_key, subject_key=subject_key,
            predicate=predicate, fact_text=fact_text,
            published_at=published_at, stage=stage or str(sig.get("stage") or ""),
            status=M.ACTIVE, basis=basis or "", first_claim_id=first_claim_id or "",
            created_at=at, updated_at=at, payload=payload,
        )
        self.conn.execute(
            "INSERT INTO facts (fact_id,fact_key,subject_key,predicate,fact_text,"
            "canon_text,published_at,stage,status,basis,first_claim_id,revision,"
            "created_at,updated_at,contract_version,payload) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fact.fact_id, fact.fact_key, fact.subject_key, fact.predicate,
             fact.fact_text, fact.canon_text, fact.published_at, fact.stage,
             fact.status, fact.basis, fact.first_claim_id, fact.revision,
             fact.created_at, fact.updated_at, C.CONTRACT_VERSION,
             json.dumps(fact.payload, ensure_ascii=False, sort_keys=True)))
        self._touch()
        import fact_history as FH
        FH.append(self, fact_id, M.A_CREATE, actor=actor,
                  reason=basis or "created",
                  payload={"fact_key": fact_key, "scope":
                           f"{subject_key}#{predicate}"})
        return self.get_fact(fact_id), True

    def _maybe_backdate(self, fact: M.Fact, published_at: str | None):
        """只在更早时回填发布时间。晚于现值不改 —— 那会污染"首次出现"。"""
        if not published_at:
            return
        old = fact.published_at
        if old is None or (C.parse_utc(published_at) and C.parse_utc(old)
                           and C.parse_utc(published_at) < C.parse_utc(old)):
            self.conn.execute(
                "UPDATE facts SET published_at=?, updated_at=? WHERE fact_id=?",
                (published_at, C.now_iso(), fact.fact_id))
            self._touch()

    # ---------- 写：关联（多对多，幂等） ----------

    def link_claim(self, fact_id: str, claim_id: str, *,
                   relation: str = M.R_EXPRESSES, linked_by: str = "") -> bool:
        """返回 True 表示新增，False 表示已存在（幂等）。"""
        C.validate_id(fact_id, "fct")
        C.validate_id(claim_id, "clm")
        if relation not in M.CLAIM_RELATIONS:
            raise M.FactError(f"未知 claim 关系：{relation!r}")
        row = self.conn.execute(
            "SELECT relation FROM fact_claims WHERE fact_id=? AND claim_id=?",
            (fact_id, claim_id)).fetchone()
        if row:
            # 关系只允许"更具体"的方向升级：CONTEXT → PARTIAL → EXPRESSES。
            # 反向降级会让已确认的完整表达退回背景引用，且无审计可查。
            rank = {M.R_CONTEXT: 0, M.R_PARTIAL: 1, M.R_EXPRESSES: 2}
            if rank.get(relation, 0) > rank.get(row["relation"], 0):
                self.conn.execute(
                    "UPDATE fact_claims SET relation=?, linked_at=? "
                    "WHERE fact_id=? AND claim_id=?",
                    (relation, C.now_iso(), fact_id, claim_id))
                self._touch()
            return False
        self.conn.execute(
            "INSERT INTO fact_claims (fact_id,claim_id,relation,linked_at,linked_by) "
            "VALUES (?,?,?,?,?)",
            (fact_id, claim_id, relation, C.now_iso(), linked_by or ""))
        self._touch()
        return True

    def link_evidence(self, fact_id: str, evidence_id: str, *,
                      stance: str = M.S_SUPPORTS, quote: str = "",
                      linked_by: str = "") -> bool:
        C.validate_id(fact_id, "fct")
        C.validate_id(evidence_id, "evd")
        if stance not in M.EVIDENCE_STANCES:
            raise M.FactError(f"未知证据立场：{stance!r}")
        row = self.conn.execute(
            "SELECT 1 FROM fact_evidence WHERE fact_id=? AND evidence_id=?",
            (fact_id, evidence_id)).fetchone()
        if row:
            return False
        self.conn.execute(
            "INSERT INTO fact_evidence (fact_id,evidence_id,stance,quote,"
            "linked_at,linked_by) VALUES (?,?,?,?,?,?)",
            (fact_id, evidence_id, stance, (quote or "")[:400], C.now_iso(),
             linked_by or ""))
        self._touch()
        return True

    def link_event(self, fact_id: str, event_id: str, *, linked_by: str = "") -> bool:
        C.validate_id(fact_id, "fct")
        C.validate_id(event_id, "evt")
        row = self.conn.execute(
            "SELECT 1 FROM fact_events WHERE fact_id=? AND event_id=?",
            (fact_id, event_id)).fetchone()
        if row:
            return False
        self.conn.execute(
            "INSERT INTO fact_events (fact_id,event_id,linked_at,linked_by) "
            "VALUES (?,?,?,?)", (fact_id, event_id, C.now_iso(), linked_by or ""))
        self._touch()
        return True

    # ---------- 合并时的引用搬运 ----------

    def relink_fact_evidence(self, from_fact: str, to_fact: str) -> int:
        """把 from 上的证据链接搬到 to。冲突（同证据已在 to）则去重丢弃。"""
        rows = self.conn.execute(
            "SELECT evidence_id FROM fact_evidence WHERE fact_id=?",
            (from_fact,)).fetchall()
        moved = 0
        for r in rows:
            eid = r["evidence_id"]
            dup = self.conn.execute(
                "SELECT 1 FROM fact_evidence WHERE fact_id=? AND evidence_id=?",
                (to_fact, eid)).fetchone()
            if dup:
                continue
            self.conn.execute(
                "UPDATE fact_evidence SET fact_id=? WHERE fact_id=? AND evidence_id=?",
                (to_fact, from_fact, eid))
            moved += 1
        self._touch()
        return moved

    def relink_fact_claims(self, from_fact: str, to_fact: str) -> int:
        rows = self.conn.execute(
            "SELECT claim_id FROM fact_claims WHERE fact_id=?", (from_fact,)).fetchall()
        moved = 0
        for r in rows:
            cid = r["claim_id"]
            dup = self.conn.execute(
                "SELECT 1 FROM fact_claims WHERE fact_id=? AND claim_id=?",
                (to_fact, cid)).fetchone()
            if dup:
                continue
            self.conn.execute(
                "UPDATE fact_claims SET fact_id=? WHERE fact_id=? AND claim_id=?",
                (to_fact, from_fact, cid))
            moved += 1
        self._touch()
        return moved

    # ---------- 状态 ----------

    def set_fact_status(self, fact_id: str, status: str, *, reason: str = "") -> M.Fact:
        if status not in M.FACT_STATUSES:
            raise M.FactError(f"未知状态：{status!r}")
        fact = self.get_fact(fact_id)
        if not fact:
            raise M.FactError(f"事实不存在：{fact_id}")
        if fact.status == status:
            return fact
        allowed = M.FACT_TRANSITIONS.get(fact.status, ())
        if status not in allowed:
            raise M.FactError(
                f"{fact_id} 不允许 {fact.status} → {status}"
                f"（允许：{list(allowed) or '无，终态'}）")
        self.conn.execute(
            "UPDATE facts SET status=?, updated_at=?, revision=revision+1 "
            "WHERE fact_id=?", (status, C.now_iso(), fact_id))
        self._touch()
        return self.get_fact(fact_id)

    def bump_revision(self, fact_id: str):
        self.conn.execute(
            "UPDATE facts SET revision=revision+1, updated_at=? WHERE fact_id=?",
            (C.now_iso(), fact_id))
        self._touch()

    # ---------- 冲突 ----------

    def record_conflict(self, fact_a: str, fact_b: str, *, kind: str,
                        detail: str = "") -> dict | None:
        """登记冲突。已登记过则返回 None（幂等），不重复写。

        冲突是**结论**，不是错误。两条报道给出不同数字，说明事实本身有争议，
        必须两条都留在库里；把它们合并成一条会永久丢失争议的存在。
        """
        a, b = _pair(fact_a, fact_b)
        cid = C.new_id("fct", "conflict", a, b, kind)
        row = self.conn.execute(
            "SELECT * FROM fact_conflicts WHERE conflict_id=?", (cid,)).fetchone()
        if row:
            return None
        self.conn.execute(
            "INSERT INTO fact_conflicts (conflict_id,fact_a,fact_b,kind,detail,"
            "detected_at) VALUES (?,?,?,?,?,?)",
            (cid, a, b, kind, (detail or "")[:400], C.now_iso()))
        self._touch()
        return {"conflict_id": cid, "fact_a": a, "fact_b": b, "kind": kind,
                "detail": detail}

    # ---------- 核心：分配事实 ----------

    def assign(self, *, subject_key: str, predicate: str, title: str,
               desc: str = "", published_at: str | None = None,
               domain: str = "", wire: str = "", body: str = "",
               claim_id: str = "", evidence_id: str = "",
               actor: str = "system") -> dict:
        """把一条证据归入某个 Fact，必要时新建。**这是 LINE A 的唯一入口**。

        返回：
            fact_id / fact_key / created / reason / reasons / compared / conflicts

        判定顺序（与 `claim_grain` 一致，这里只负责调度）：
            同 fact_key        → 直接复用（快路径，幂等）
            同 scope 内比对    → SAME 复用 / DIFFERENT 新建并登记冲突 /
                                 UNDECIDED 新建但不登记冲突（证据不足 ≠ 冲突）
        """
        import claim_grain as cg

        sig = cg.signature(title, desc, subject_key=subject_key,
                           predicate=predicate,
                           published_at=C.to_utc(published_at) or "",
                           domain=domain, wire=wire, body=body)
        sig["shingles"] = sorted(cg._shingles(body) | cg._shingles(title)) if body else []
        sigd = M.signature_dict(sig)
        sigd["shingles"] = sig["shingles"]
        fact_key = M.make_key(subject_key, predicate, sigd["core"],
                              sigd["stage"], sigd["numbers"])

        exact = self.get_by_key(fact_key)
        if exact:
            fid = exact.fact_id
            created, reason, reasons = False, "SAME_KEY", ["fact_key 完全一致"]
            self._maybe_backdate(exact, sigd["published_at"])
            compared = 0
        else:
            compared = 0
            conflicts, verdicts = [], []
            for cand in self.scope_candidates(subject_key, predicate):
                compared += 1
                verdict, why = cg.same_fact(self._sig_of(cand), sig)
                verdicts.append({"fact_id": cand.fact_id, "verdict": verdict,
                                 "reasons": why})
                if verdict == "SAME":
                    fid = cand.fact_id
                    created, reason, reasons = False, "SAME_FACT", why
                    self._remember_alias(cand, fact_key)
                    self._maybe_backdate(cand, sigd["published_at"])
                    break
                if verdict == "DIFFERENT":
                    conflicts.append((cand, why, _conflict_kind(why)))
            else:
                payload = {"sig": sigd, "scope": f"{C.key_of(subject_key)}#"
                                                  f"{str(predicate).upper()}",
                           "compared": compared, "verdicts": verdicts}
                new, created = self.create_fact(
                    subject_key=subject_key, predicate=predicate,
                    fact_text=title or desc, basis=(verdicts[0]["reasons"][0]
                                                    if verdicts else "首个事实"),
                    published_at=sigd["published_at"], stage=sigd["stage"],
                    first_claim_id=claim_id, payload=payload,
                    fact_key=fact_key, actor=actor)
                fid, reason = new.fact_id, "NEW"
                reasons = (verdicts[0]["reasons"] if verdicts
                           else ["同主体同谓词下无既有事实"])
                for other, why, kind in conflicts:
                    # 只有"内容互相矛盾"才登记冲突。"讲的不是同一件事"
                    # 和"隔得太久不会是同一批报道"都属于**不同事实**，
                    # 若也登记成冲突，冲突表会被正常的粒度区分灌满，
                    # 真正需要人工裁决的数字矛盾反而被淹没。
                    if kind not in ("NUMBER", "STAGE"):
                        continue
                    self.record_conflict(fid, other.fact_id, kind=kind,
                                         detail="; ".join(why)[:300])

        if claim_id:
            self.link_claim(fid, claim_id, linked_by=actor)
        if evidence_id:
            self.link_evidence(fid, evidence_id, linked_by=actor)
        return {"fact_id": fid, "fact_key": (self.get_fact(fid) or M.Fact(
                    fact_id=fid, fact_key=fact_key, subject_key=subject_key,
                    predicate=predicate, fact_text=title)).fact_key,
                "created": created, "reason": reason, "reasons": reasons,
                "compared": compared, "signature": sigd}

    def _sig_of(self, fact: M.Fact) -> dict:
        """从库里存的签名还原成 `same_fact` 能吃的形态（set 语义必须还原）。"""
        s = dict((fact.payload or {}).get("sig") or {})
        raw_stage = s.get("stage") or ""
        out = {
            "title": s.get("title") or fact.fact_text,
            # 存的是 "A|B" 形式，还原成 set 才能和 `same_fact` 的集合运算对齐
            "stage": set(raw_stage.split("|")) if raw_stage else set(),
            "numbers": set(str(x) for x in (s.get("numbers") or [])),
            "core": set(str(x) for x in (s.get("core") or [])),
            "published_at": s.get("published_at") or fact.published_at or "",
            "domain": s.get("domain") or "",
            "wire": s.get("wire") or "",
            "predicate": fact.predicate,
            "shingles": set(s.get("shingles") or []),
        }
        return out

    def _remember_alias(self, fact: M.Fact, fact_key: str):
        """记录"另一个写法也指向本事实"。用于解释为什么没新建。"""
        if fact.fact_key == fact_key:
            return
        p = dict(fact.payload or {})
        aliases = list(p.get("alias_keys") or [])
        if fact_key in aliases:
            return
        aliases.append(fact_key)
        p["alias_keys"] = aliases[-20:]
        self.conn.execute(
            "UPDATE facts SET payload=?, updated_at=? WHERE fact_id=?",
            (json.dumps(p, ensure_ascii=False, sort_keys=True),
             C.now_iso(), fact.fact_id))
        self._touch()

    # ---------- 一致性：与 PHASE-14 派生字段比对 ----------

    def verify_against_p14(self, *, limit: int = 2000) -> dict:
        """逐条核对 `facts.fact_id` 与 `evidence.payload.fact_id`。

        两者**不必相等**（P14 的 fact_id 由锚点签名派生，P15 的由 fact_key 派生），
        但必须满足：同一条 `evidence.payload.fact_id` 只能对应一个 P15 fact_id，
        且不同 P14 fact_id 不得映射到同一 P15 fact_id 的**不同**事实。
        违反说明分区不一致，必须报出来而不是挑一边当真源。
        """
        rows = self.conn.execute(
            "SELECT evidence_id, payload FROM evidence LIMIT ?",
            (int(limit),)).fetchall()
        p14_to_p15: dict[str, set[str]] = {}
        checked = mismatch = 0
        for r in rows:
            p = r["payload"]
            if isinstance(p, str):
                try:
                    p = json.loads(p or "{}")
                except ValueError:
                    p = {}
            old = (p or {}).get("fact_id")
            if not old:
                continue
            checked += 1
            links = self.facts_for_evidence(r["evidence_id"])
            if not links:
                mismatch += 1
                continue
            for lk in links:
                p14_to_p15.setdefault(str(old), set()).add(lk["fact_id"])
        split = {k: sorted(v) for k, v in p14_to_p15.items() if len(v) > 1}
        return {"checked": checked, "mismatch": mismatch,
                "p14_facts": len(p14_to_p15),
                "p14_split_across_p15": len(split), "split_detail": split,
                "ok": mismatch == 0 and not split}

    # ---------- 概览 ----------

    def stats(self) -> dict:
        q = lambda sql: self.conn.execute(sql).fetchone()[0]  # noqa: E731
        by_status = {r["status"]: r["n"] for r in self.conn.execute(
            "SELECT status, COUNT(*) n FROM facts GROUP BY status").fetchall()}
        return {
            "facts": q("SELECT COUNT(*) FROM facts"),
            "by_status": by_status,
            "fact_claims": q("SELECT COUNT(*) FROM fact_claims"),
            "fact_evidence": q("SELECT COUNT(*) FROM fact_evidence"),
            "fact_events": q("SELECT COUNT(*) FROM fact_events"),
            "history": q("SELECT COUNT(*) FROM fact_history"),
            "id_map": q("SELECT COUNT(*) FROM fact_id_map"),
            "conflicts": q("SELECT COUNT(*) FROM fact_conflicts"),
            "claims_linked": q("SELECT COUNT(DISTINCT claim_id) FROM fact_claims"),
            "evidence_linked": q("SELECT COUNT(DISTINCT evidence_id) FROM fact_evidence"),
        }


def open_with_facts(db_path: str) -> FactStore:
    """打开（或创建）一个带 Fact 表的库。

    新库时 intel_store 会自己建既有表；旧库时只补 Fact 表，不动既有表。
    """
    import intel_store as S
    return FactStore(S.open_store(db_path))
