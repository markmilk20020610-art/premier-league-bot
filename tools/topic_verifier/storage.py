"""存储层（T1-D）。

标准库 ``sqlite3``，追加式记录，原子写入。

四条硬约束：

1. **追加式**：实体表只允许 ``INSERT``；``UPDATE`` / ``DELETE`` 由触发器拦截，
   ``INSERT OR REPLACE`` 的覆盖路径由 ``BEFORE INSERT`` 守卫拦截（NEW-2）。
2. **原始证据不可覆盖**：``records`` / ``underlying_evidences`` 的 payload 不可修改，
   只允许写 ``superseded_by`` 这一列元数据。
3. **审核历史保留**：``review_records`` 只追加，永不覆盖。
4. **不读写现有 ``state.json``**：路径含 ``state.json`` 直接拒绝。

所有写入都在单个事务内完成；任一失败整体回滚，旧记录不受影响。
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from typing import Any, Mapping

from .models import (
    Claim,
    ClaimEvidenceLink,
    ConflictRecord,
    IndependenceProof,
    ModelValidationError,
    Record,
    Relation,
    ReportingOrigin,
    ReviewRecord,
    TZ_CN,
    TopicGraph,
    TopicInput,
    UnderlyingEvidence,
)

__all__ = ["StorageError", "Store"]


class StorageError(RuntimeError):
    """存储层错误。调用方必须显式处理，不得静默忽略。"""


#: 实体表 → (主键列, 是否允许更新 superseded_by)
#:
#: ``conflicts`` 为 ``False``：P-3b 裁决后 Conflict **不参与** ``superseded_by``
#: 版本链，生命周期只由 ``conflict_history[]`` 与 ``conflict_status`` 表达。
_ENTITY_TABLES: dict[str, tuple[str, bool]] = {
    "records": ("record_id", False),
    "origins": ("origin_id", True),
    "underlying_evidences": ("ue_id", True),
    "claims": ("claim_id", True),
    "elements": ("element_id", False),
    "claim_evidence_links": ("link_id", False),
    "relations": ("relation_id", True),
    "independence_proofs": ("proof_id", True),
    "conflicts": ("conflict_id", False),
    "topic_inputs": ("topic_id", False),
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS {table} (
    {pk} TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    superseded_by TEXT
);
"""

#: 关系表：多对多边
_EDGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS record_origin (
    record_id TEXT NOT NULL,
    origin_id TEXT NOT NULL,
    PRIMARY KEY (record_id, origin_id)
);
CREATE TABLE IF NOT EXISTS record_evidence (
    record_id TEXT NOT NULL,
    ue_id TEXT NOT NULL,
    PRIMARY KEY (record_id, ue_id)
);
CREATE TABLE IF NOT EXISTS origin_evidence (
    origin_id TEXT NOT NULL,
    ue_id TEXT NOT NULL,
    PRIMARY KEY (origin_id, ue_id)
);
CREATE TABLE IF NOT EXISTS review_records (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    natural_key TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (subject_type, subject_id, natural_key)
);
"""

#: 多对多边表。列顺序即 ``(左键, 右键)``，用于完整性核对。
_EDGE_TABLES: dict[str, tuple[str, str]] = {
    "record_origin": ("record_id", "origin_id"),
    "record_evidence": ("record_id", "ue_id"),
    "origin_evidence": ("origin_id", "ue_id"),
}

_IMMUTABLE_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS {table}_no_update
BEFORE UPDATE ON {table}
BEGIN
    SELECT RAISE(ABORT, '{table} 是追加式表，禁止 UPDATE');
END;
CREATE TRIGGER IF NOT EXISTS {table}_no_delete
BEFORE DELETE ON {table}
BEGIN
    SELECT RAISE(ABORT, '{table} 是追加式表，禁止 DELETE');
END;
"""

#: 边表保护（F-3）。边表没有 payload，任何 UPDATE / DELETE 都是非预期的。
_EDGE_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS {table}_no_update
BEFORE UPDATE ON {table}
BEGIN
    SELECT RAISE(ABORT, '{table} 是追加式边表，禁止 UPDATE');
END;
CREATE TRIGGER IF NOT EXISTS {table}_no_delete
BEFORE DELETE ON {table}
BEGIN
    SELECT RAISE(ABORT, '{table} 是追加式边表，禁止 DELETE');
END;
"""

_SUPERSEDE_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS {table}_guard_payload
BEFORE UPDATE ON {table}
WHEN NEW.payload IS NOT OLD.payload
     OR NEW.created_at IS NOT OLD.created_at
     OR NEW.{pk} IS NOT OLD.{pk}
BEGIN
    SELECT RAISE(ABORT, '{table} 的 payload 不可修改');
END;
CREATE TRIGGER IF NOT EXISTS {table}_no_delete
BEFORE DELETE ON {table}
BEGIN
    SELECT RAISE(ABORT, '{table} 是追加式表，禁止 DELETE');
END;
"""

#: 版本链的数据库级保护（P-4）。
#:
#: Python API（``mark_superseded`` / ``append_and_supersede``）已经校验目标
#: 存在性，但直接 SQL 仍可绕过。这两条触发器把同一条规则下沉到 SQLite：
#:
#: * INSERT：新行不得自带悬空 / 自指的 ``superseded_by``
#: * UPDATE：``superseded_by`` 不得被改成悬空 / 自指的目标
#:
#: 合法的 ``append_and_supersede`` 是「先插新行（sb 为空）→ 再标旧行」，
#: 两步都满足上述条件，因此不会被误拦；任何一步失败时 SQLite 语句级 ABORT
#: 会让整个事务回滚，不会留下部分提交。
#:
#: 注意：这两条守卫**只做存在性判断**，不检测环。环由应用层在写入前拦截
#: （``_would_create_cycle``），并由 ``verify_version_chain`` 在回读时兜底。
_SUPERSEDE_GUARDS = """
CREATE TRIGGER IF NOT EXISTS {table}_sb_insert_guard
BEFORE INSERT ON {table}
WHEN NEW.superseded_by IS NOT NULL
     AND (NEW.superseded_by = NEW.{pk}
          OR NOT EXISTS (SELECT 1 FROM {table} WHERE {pk} = NEW.superseded_by))
BEGIN
    SELECT RAISE(ABORT, '{table} 的 superseded_by 必须指向已存在的其他记录');
END;
CREATE TRIGGER IF NOT EXISTS {table}_sb_update_guard
BEFORE UPDATE OF superseded_by ON {table}
WHEN NEW.superseded_by IS NOT NULL
     AND (NEW.superseded_by = NEW.{pk}
          OR NOT EXISTS (SELECT 1 FROM {table} WHERE {pk} = NEW.superseded_by))
BEGIN
    SELECT RAISE(ABORT, '{table} 的 superseded_by 必须指向已存在的其他记录');
END;
"""

_REVIEW_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS review_records_no_update
BEFORE UPDATE ON review_records
BEGIN
    SELECT RAISE(ABORT, 'review_records 只允许追加');
END;
CREATE TRIGGER IF NOT EXISTS review_records_no_delete
BEFORE DELETE ON review_records
BEGIN
    SELECT RAISE(ABORT, 'review_records 只允许追加');
END;
"""

#: 非版本化表的 ``superseded_by`` 写入守卫（KL-5）。
#:
#: ``allow_supersede=False`` 的表没有版本链语义，任何非空 ``superseded_by``
#: 都是越界写入。这些表已经被 ``_IMMUTABLE_TRIGGERS`` 整表禁止 UPDATE /
#: DELETE，本守卫补上 **INSERT** 一侧——越界在写入语句执行时就失败，而不是
#: 等到 ``load_graph()`` 回读才报错。
#:
#: 只约束 ``superseded_by`` 这一列，因此 ``conflicts`` 的 ``conflict_history``
#: / ``conflict_status`` 等 payload 内容不受影响（它们本来就随整行追加）。
_NON_VERSIONED_SB_GUARD = """
CREATE TRIGGER IF NOT EXISTS {table}_sb_insert_guard
BEFORE INSERT ON {table}
WHEN NEW.superseded_by IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, '{table} 不支持 superseded_by 版本链，禁止写入非空值');
END;
"""

#: 追加式不可变表（NEW-2）：任何写入路径都不允许覆盖既有行。
#:
#: * **10 张实体表**：``payload`` / ``created_at`` 一旦写入即不可变；
#: * **3 张边表**：列全部属于主键，``REPLACE`` 事实上无法改变内容，但仍统一
#:   加守卫，保证「追加式表不接受冲突插入」这条不变量没有例外；
#: * **``review_records``**：审核历史只追加，``seq`` 与 ``payload`` 不可被替换。
#:
#: 触发器的 ``WHEN`` 条件按真实主键 / 唯一索引动态生成，见
#: :meth:`Store._build_overwrite_guards`。
_APPEND_ONLY_TABLES: tuple[str, ...] = (
    *tuple(_ENTITY_TABLES),
    *tuple(_EDGE_TABLES),
    "review_records",
)

#: ``INSERT OR REPLACE`` 覆盖守卫（NEW-2）。
#:
#: ``recursive_triggers = OFF``（SQLite 默认值）时，REPLACE 的「删除冲突行」
#: 阶段**不会**激活 ``BEFORE DELETE`` 触发器，于是
#: ``{table}_no_update`` / ``{table}_no_delete`` 可以被整行替换绕过：
#: 旧行被静默删除、新行被写入，``payload`` 随之改变而 ``load_graph`` 看不出
#: 异常。``BEFORE INSERT`` 触发器不受 ``recursive_triggers`` 影响——冲突解析
#: 发生在触发器之后，因此在这里 ``RAISE(ABORT)`` 可以真正阻断覆盖。
#:
#: ``{conditions}`` 由 :meth:`Store._unique_column_sets` 生成：每个主键 /
#: UNIQUE 约束一个 ``EXISTS`` 子句，任一命中即拒绝。用 ``IS`` 而不是 ``=``
#: 是为了让 NULL 也按「相等」处理（本模块所有唯一键列都是 NOT NULL，此写法
#: 只是不依赖该前提）。
_OVERWRITE_GUARD = """
CREATE TRIGGER IF NOT EXISTS {table}_no_overwrite
BEFORE INSERT ON {table}
WHEN {conditions}
BEGIN
    SELECT RAISE(ABORT, '{table} 是追加式表，禁止覆盖既有行（含 INSERT OR REPLACE）');
END;
"""


def _now() -> str:
    return datetime.now(TZ_CN).replace(microsecond=0).isoformat()


def _dump(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


#: 比较实体内容时忽略的易变字段。
#: ``created_at`` 是写入时间戳，同一份材料两次构造必然不同，
#: 不能因此判定「内容冲突」。
_VOLATILE_FIELDS: frozenset[str] = frozenset({"created_at"})


def _signature(payload: Mapping[str, Any]) -> str:
    return _dump({k: v for k, v in payload.items() if k not in _VOLATILE_FIELDS})


def _canonical_payload(
    payload: Mapping[str, Any], superseded_by: str | None
) -> dict[str, Any]:
    """把「payload + 列」规范化成唯一的逻辑实体表示（P-3）。

    ``superseded_by`` 的**唯一权威来源是列**：``mark_superseded`` 只改列，
    不改 payload（追加式约束）。payload 里的同名字段只是 ``to_dict()`` 的
    序列化残留。读取与写入比较都先经过这里，于是

    * 内存模型（``to_dict()`` 的输出）
    * 数据库回读结果
    * ``_signature()`` 的比较输入

    三者得到同一个值，``append_graph(load_graph())`` 不再因「读出来的写不
    回去」而失败。

    两种**真正的矛盾**必须报错，不得静默丢弃：

    * 列非空、payload 非空且两者不同
    * 列为空、payload 非空（旧版写入遗留：INSERT 未同步列）

    后者可用 :meth:`Store.repair_version_metadata` 做无损迁移。
    """
    data = dict(payload)
    declared = data.get("superseded_by")
    if superseded_by is None:
        if declared is not None:
            raise StorageError(
                f"payload 中的 superseded_by={declared!r} 与库中空列不一致"
                "（旧版写入遗留），拒绝静默丢弃；"
                "请先运行 Store.repair_version_metadata() 做无损迁移"
            )
        data["superseded_by"] = None
        return data
    if declared is not None and declared != superseded_by:
        raise StorageError(
            f"payload 中的 superseded_by={declared!r} 与列值 "
            f"{superseded_by!r} 矛盾，拒绝读取"
        )
    data["superseded_by"] = superseded_by
    return data


def _version_ordered(items: Any, id_attr: str) -> list[Any]:
    """按 ``superseded_by`` 依赖排序：被指向的记录先写（P-4）。

    ``_insert_entity`` 要求新行的 ``superseded_by`` 目标已存在，因此把一张带
    版本链的图写入**空库**时，必须先写链尾。这里做一次稳定的拓扑排序；
    检测到环时保持原顺序交给存在性校验报错，不静默吞掉。
    """
    entities = list(items)
    by_id = {getattr(e, id_attr): e for e in entities}
    ordered: list[Any] = []
    placed: set[str] = set()
    pending = entities
    while pending:
        rest: list[Any] = []
        progressed = False
        for entity in pending:
            target = getattr(entity, "superseded_by", None)
            if target is None or target not in by_id or target in placed:
                ordered.append(entity)
                placed.add(getattr(entity, id_attr))
                progressed = True
            else:
                rest.append(entity)
        pending = rest
        if not progressed:
            ordered.extend(pending)
            break
    return ordered


class Store:
    """SQLite 存储。所有写操作都在显式事务内完成。"""

    def __init__(self, db_path: str | os.PathLike[str]):
        path = os.fspath(db_path)
        if os.path.basename(path).lower() == "state.json":
            raise StorageError("禁止把 topic_verifier 的存储指向 state.json")
        if path.endswith(".json"):
            raise StorageError(
                f"存储层使用 SQLite，不接受 .json 路径：{path}"
                "（如需 JSON 快照请用 TopicGraph.to_dict()）"
            )
        self.path = path
        parent = os.path.dirname(os.path.abspath(path))
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        # NORMAL 保证「事务原子性」（本模块的硬要求），只在操作系统崩溃时可能丢失
        # 最后一个已提交事务；FULL 会在机械盘上带来几十次 fsync 的代价。
        self._conn.execute("PRAGMA synchronous = NORMAL")
        #: 最近一次 ``append_graph`` / ``append_review`` 中**被跳过**的审核记录
        #: 说明（P-6）。不完整 Review 不进入 ``review_records``，但必须可追踪。
        self.last_warnings: list[str] = []
        self._init_schema()

    # -- 生命周期 --------------------------------------------------------

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    def close(self) -> None:
        try:
            self._conn.close()
        except sqlite3.Error:  # pragma: no cover
            pass

    def _init_schema(self) -> None:
        """建表 + 建触发器。

        分两次 ``executescript``：NEW-2 的覆盖守卫必须**先**读到真实的主键与
        UNIQUE 索引（``PRAGMA`` 只能查已存在的表），才能生成正确的 ``WHEN``
        条件。其余 DDL 仍尽量合并，避免逐条语句带来的 fsync 开销。
        """
        tables: list[str] = []
        for table, (pk, allow_supersede) in _ENTITY_TABLES.items():
            tables.append(_SCHEMA.format(table=table, pk=pk))
        tables.append(_EDGE_SCHEMA)
        self._conn.executescript("\n".join(tables))

        parts: list[str] = []
        for table, (pk, allow_supersede) in _ENTITY_TABLES.items():
            if allow_supersede:
                parts.append(_SUPERSEDE_TRIGGERS.format(table=table, pk=pk))
                parts.append(_SUPERSEDE_GUARDS.format(table=table, pk=pk))
            else:
                parts.append(_IMMUTABLE_TRIGGERS.format(table=table))
                parts.append(_NON_VERSIONED_SB_GUARD.format(table=table))
        for table in _EDGE_TABLES:
            parts.append(_EDGE_TRIGGERS.format(table=table))
        parts.append(_REVIEW_TRIGGERS)
        parts.extend(self._build_overwrite_guards())
        self._conn.executescript("\n".join(parts))

    def _unique_column_sets(self, table: str) -> list[tuple[str, ...]]:
        """返回一张表全部唯一键的列组合：主键 + 每个非部分 UNIQUE 索引。

        ``PRAGMA table_info`` 给出主键列及其在复合主键中的序号；
        ``PRAGMA index_list`` / ``index_info`` 给出 UNIQUE 约束与唯一索引。
        部分索引（``partial=1``）只约束满足条件的行，不是全表唯一性，
        因此不纳入守卫——本模块的 schema 中不存在部分索引。
        """
        info = self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        pk_cols = tuple(
            row["name"]
            for row in sorted((r for r in info if r["pk"]), key=lambda r: r["pk"])
        )
        keysets: list[tuple[str, ...]] = [pk_cols] if pk_cols else []
        for idx in self._conn.execute(f"PRAGMA index_list({table})").fetchall():
            if not idx["unique"]:
                continue
            if idx["origin"] == "pk":  # 已由 table_info 覆盖
                continue
            if "partial" in set(idx.keys()) and idx["partial"]:
                continue
            cols = tuple(
                row["name"]
                for row in sorted(
                    self._conn.execute(
                        f"PRAGMA index_info({idx['name']})"
                    ).fetchall(),
                    key=lambda r: r["seqno"],
                )
            )
            if cols and cols not in keysets:
                keysets.append(cols)
        return keysets

    def _build_overwrite_guards(self) -> list[str]:
        """为追加式不可变表生成 ``BEFORE INSERT`` 覆盖守卫（NEW-2）。"""
        guards: list[str] = []
        for table in _APPEND_ONLY_TABLES:
            keysets = self._unique_column_sets(table)
            if not keysets:  # pragma: no cover - 本模块的每张表都有主键
                continue
            conditions = " OR ".join(
                "EXISTS (SELECT 1 FROM {table} WHERE {cond})".format(
                    table=table,
                    cond=" AND ".join(f"{col} IS NEW.{col}" for col in cols),
                )
                for cols in keysets
            )
            guards.append(_OVERWRITE_GUARD.format(table=table, conditions=conditions))
        return guards

    # -- 内部写入 --------------------------------------------------------

    def _insert_entity(
        self,
        table: str,
        entity_id: str,
        payload: Mapping[str, Any],
        created_at: str | None = None,
    ) -> bool:
        """插入一条实体。返回 True 表示新增，False 表示已存在且完全一致。

        同主键但内容不同 → 抛错，绝不覆盖。

        P-3：比较的是**规范化后的逻辑实体**（``payload`` + 列值），而不是
        裸 payload。这样「已 ``mark_superseded`` 的记录重新 append」不会被误判
        成内容冲突，同时 ``superseded_by`` 仍参与比较——它来自列，两侧都取
        列值，真正不同才会不相等。

        P-4：新行的 ``superseded_by`` 若指向不存在的记录（或指向自身）直接拒绝；
        同时把该值写入列，保证 payload 与列从写入那一刻起就一致。
        """
        pk = _ENTITY_TABLES[table][0]
        incoming_sb = payload.get("superseded_by")
        row = self._conn.execute(
            f"SELECT payload, superseded_by FROM {table} WHERE {pk} = ?", (entity_id,)
        ).fetchone()
        if row is not None:
            stored_sb = row["superseded_by"]
            if incoming_sb is not None and incoming_sb != stored_sb:
                raise StorageError(
                    f"{table} 中 {entity_id} 的 superseded_by 已为 {stored_sb!r}，"
                    f"与传入的 {incoming_sb!r} 矛盾，拒绝覆盖"
                )
            stored = _canonical_payload(json.loads(row["payload"]), stored_sb)
            incoming = _canonical_payload(payload, stored_sb)
            if _signature(stored) == _signature(incoming):
                return False
            raise StorageError(
                f"{table} 中 {entity_id} 已存在且内容不同，拒绝覆盖（原始证据不可改写）"
            )
        if incoming_sb is not None:
            # 新行自带版本链 → 表必须支持版本链，目标必须已存在且不是自己（P-4）。
            self._resolve_version_table(table)
            if incoming_sb == entity_id:
                raise StorageError(f"版本链不得指向自身：{entity_id}")
            self._require_row(table, pk, incoming_sb, "superseded_by 目标")
        self._conn.execute(
            f"INSERT INTO {table} ({pk}, payload, created_at, superseded_by)"
            " VALUES (?, ?, ?, ?)",
            (entity_id, _dump(payload), created_at or _now(), incoming_sb),
        )
        return True

    def _insert_edge(self, table: str, left_val: str, right_val: str) -> bool:
        """追加一条边记录。已存在则返回 ``False``（幂等），不重复插入。

        NEW-2 之后边表也有 ``{table}_no_overwrite`` 守卫，``INSERT OR IGNORE``
        会先被 ``BEFORE INSERT`` 触发器拦下（触发器在冲突解析之前执行），
        因此这里显式「先查后插」，保留原先的幂等语义。
        """
        left, right = _EDGE_TABLES[table]
        exists = self._conn.execute(
            f"SELECT 1 FROM {table} WHERE {left} = ? AND {right} = ?",
            (left_val, right_val),
        ).fetchone()
        if exists is not None:
            return False
        self._conn.execute(
            f"INSERT INTO {table} ({left}, {right}) VALUES (?, ?)",
            (left_val, right_val),
        )
        return True

    # -- 写入 ------------------------------------------------------------

    def append_topic(self, topic: TopicInput) -> bool:
        with self._conn:
            return self._insert_entity("topic_inputs", topic.topic_id, topic.to_dict())

    def append_graph(self, graph: TopicGraph) -> dict[str, int]:
        """把整张图追加进库。单事务，失败整体回滚。

        G-2：**写入任何记录（含边表）之前**先做完整图校验。校验失败直接抛
        ``StorageError``，事务不会开启，数据库不会留下任何部分数据。
        """
        try:
            graph.validate()
        except ModelValidationError as exc:
            raise StorageError(f"图校验失败，未写入任何数据：{exc}") from exc

        inserted = {table: 0 for table in _ENTITY_TABLES}
        self.last_warnings = []

        try:
            with self._conn:  # BEGIN ... COMMIT / ROLLBACK
                for rec in graph.records.values():
                    inserted["records"] += int(
                        self._insert_entity("records", rec.record_id, rec.to_dict())
                    )
                for ue in _version_ordered(
                    graph.underlying_evidences.values(), "ue_id"
                ):
                    inserted["underlying_evidences"] += int(
                        self._insert_entity(
                            "underlying_evidences", ue.ue_id, ue.to_dict()
                        )
                    )
                    for rid in ue.record_ids:
                        self._insert_edge("record_evidence", rid, ue.ue_id)
                for origin in _version_ordered(graph.origins.values(), "origin_id"):
                    inserted["origins"] += int(
                        self._insert_entity("origins", origin.origin_id, origin.to_dict())
                    )
                    for rid in origin.record_ids:
                        self._insert_edge("record_origin", rid, origin.origin_id)
                    for ue_id in origin.underlying_evidence_ids:
                        self._insert_edge("origin_evidence", origin.origin_id, ue_id)
                for claim in _version_ordered(graph.claims.values(), "claim_id"):
                    inserted["claims"] += int(
                        self._insert_entity("claims", claim.claim_id, claim.to_dict())
                    )
                    for element in claim.required_elements:
                        inserted["elements"] += int(
                            self._insert_entity(
                                "elements", element.element_id, element.to_dict()
                            )
                        )
                for link in graph.links.values():
                    inserted["claim_evidence_links"] += int(
                        self._insert_entity(
                            "claim_evidence_links", link.link_id, link.to_dict()
                        )
                    )
                for relation in _version_ordered(
                    graph.relations.values(), "relation_id"
                ):
                    inserted["relations"] += int(
                        self._insert_entity(
                            "relations", relation.relation_id, relation.to_dict()
                        )
                    )
                    if relation.review is not None:
                        self._append_review_inner(
                            "relation",
                            relation.relation_id,
                            relation.review,
                            self.last_warnings,
                        )
                for proof in _version_ordered(graph.proofs.values(), "proof_id"):
                    inserted["independence_proofs"] += int(
                        self._insert_entity(
                            "independence_proofs", proof.proof_id, proof.to_dict()
                        )
                    )
                    if proof.review is not None:
                        self._append_review_inner(
                            "proof", proof.proof_id, proof.review, self.last_warnings
                        )
                for conflict in graph.conflicts.values():
                    inserted["conflicts"] += int(
                        self._insert_entity(
                            "conflicts", conflict.conflict_id, conflict.to_dict()
                        )
                    )
        except (StorageError, sqlite3.Error, ModelValidationError) as exc:
            raise StorageError(f"写入失败，已整体回滚：{exc}") from exc

        return inserted

    def _append_review_inner(
        self,
        subject_type: str,
        subject_id: str,
        review: ReviewRecord,
        warnings: list[str] | None = None,
    ) -> bool:
        """写入一条审核记录（P-6）。

        **统一不变量**：不完整 Review 永不进入 ``review_records``。

        * 公开 :meth:`append_review` 直接拒绝（请求本身无法满足）
        * ``append_graph`` 跳过并留痕（Review 是实体附属物，跳过不损失实体，
          也符合 F-1「回退后对象必须保留」）

        返回 True 表示新增，False 表示未写入（重复或不完整）。
        """
        missing = review.missing_fields()
        if missing:
            reason = (
                f"{subject_type} {subject_id} 的审核记录不完整"
                f"（缺少：{', '.join(missing)}），未写入 review_records"
            )
            if warnings is not None:
                warnings.append(reason)
            return False
        natural_key = "|".join(
            [
                review.reviewed_at or "",
                review.reviewer or "",
                review.conclusion or "",
            ]
        )
        existing = self._conn.execute(
            "SELECT 1 FROM review_records"
            " WHERE subject_type = ? AND subject_id = ? AND natural_key = ?",
            (subject_type, subject_id, natural_key),
        ).fetchone()
        if existing is not None:
            return False
        # NEW-2：review_records 也有 ``_no_overwrite`` 守卫，``INSERT OR IGNORE``
        # 会在触发器处直接 ABORT，因此改为显式去重后再插入，语义保持不变。
        self._conn.execute(
            "INSERT INTO review_records"
            " (subject_type, subject_id, natural_key, payload, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (subject_type, subject_id, natural_key, _dump(review.to_dict()), _now()),
        )
        return True

    def append_review(
        self, subject_type: str, subject_id: str, review: ReviewRecord
    ) -> bool:
        """追加一条审核记录。同一 (subject, natural_key) 只存一次。

        P-6：与 ``append_graph`` 共用同一完整性闸门。此处选择**拒绝**而非跳过，
        因为调用方明确要求「把这条审核记录存下来」，静默跳过等于欺骗调用方。
        """
        self.last_warnings = []
        missing = review.missing_fields()
        if missing:
            raise StorageError(f"审核记录不完整，缺少：{', '.join(missing)}")
        with self._conn:
            return self._append_review_inner(
                subject_type, subject_id, review, self.last_warnings
            )

    def _require_row(self, table: str, pk: str, entity_id: str, label: str) -> None:
        row = self._conn.execute(
            f"SELECT 1 FROM {table} WHERE {pk} = ?", (entity_id,)
        ).fetchone()
        if row is None:
            raise StorageError(
                f"{label} {entity_id} 不存在于 {table}，拒绝写入悬空 superseded_by"
            )

    def _resolve_version_table(self, table: str) -> str:
        if table not in _ENTITY_TABLES:
            raise StorageError(f"未知表：{table}")
        pk, allow = _ENTITY_TABLES[table]
        if not allow:
            raise StorageError(f"{table} 不支持版本链")
        return pk

    def _check_supersede_targets(self, table: str, pk: str, old_id: str, by_id: str) -> None:
        """E-4：旧版本与新版本都必须存在，且不得自指。"""
        if old_id == by_id:
            raise StorageError(f"版本链不得指向自身：{old_id}")
        self._require_row(table, pk, old_id, "旧版本")
        self._require_row(table, pk, by_id, "新版本")

    def _would_create_cycle(
        self, table: str, pk: str, old_id: str, by_id: str
    ) -> tuple[str, list[str]] | None:
        """检查把 ``old_id`` 标记为 ``by_id`` 是否允许，返回 ``(kind, path)``。

        ``superseded_by`` 的语义是「本记录已被 X 取代」，因此链必须是有向无环
        的——成环后没有任何一条是「当前版本」。从 ``by_id`` 出发沿
        ``superseded_by`` 前进，三种结局：

        * **到达 ``old_id``** → 本次写入会**新造**一个环，返回
          ``("new", [by_id, …, old_id])``；闭环边是 ``old_id -> by_id``。
        * **走到链尾（``superseded_by`` 为 NULL）** → 安全，返回 ``None``。
        * **撞上本次已访问过的节点** → 目标链**本身已经含环**（且该环不含
          ``old_id``），返回 ``("existing", [n0, …, n0])``。

        第三种情况必须**拒绝**（NEW-1）。此前的实现遇到已访问节点直接
        ``return None`` 放行，理由是「环不是本次写入造成的」；但让写入继续
        等于在一条已经无法确定「当前版本」的链上再挂一个版本，只会让损坏更
        难恢复，也与「环一律不得出现」的不变量相悖。两种情况的错误信息因此
        分开表述，便于运维区分「本次要造的环」与「库里已有的环」。

        覆盖直接环（A→B→A）、任意长度环（A→B→C→A）与「目标链已损坏」。
        """
        path = [by_id]
        visited = {by_id: 0}
        current = by_id
        while True:
            row = self._conn.execute(
                f"SELECT superseded_by FROM {table} WHERE {pk} = ?", (current,)
            ).fetchone()
            if row is None or row["superseded_by"] is None:
                return None
            nxt = row["superseded_by"]
            if nxt == old_id:
                return ("new", path + [nxt])
            if nxt in visited:
                # 既有环：环体从 nxt 第一次出现的位置开始，末尾再补一次 nxt。
                return ("existing", path[visited[nxt]:] + [nxt])
            visited[nxt] = len(path)
            path.append(nxt)
            current = nxt

    def _mark_superseded_inner(self, table: str, pk: str, entity_id: str, by_id: str) -> None:
        # P-4 补充 / NEW-1：先查环再改列。位置必须在 UPDATE 之前，且与「目标是
        # 否存在」无关——因此 ``append_and_supersede`` 即使因幂等插入返回 False，
        # 也一样会走到这里并接受完整性检查。
        finding = self._would_create_cycle(table, pk, entity_id, by_id)
        if finding is not None:
            kind, cycle = finding
            if kind == "new":
                # cycle 形如 [by_id, …, entity_id]，闭环边是 entity_id -> by_id。
                raise StorageError(
                    f"版本链不得成环：{' -> '.join(cycle + [by_id])}"
                )
            raise StorageError(
                f"版本链已损坏：{by_id} 的后继链本身构成环 "
                f"{' -> '.join(cycle)}，拒绝在已损坏的链上继续追加版本关系"
            )
        cur = self._conn.execute(
            f"UPDATE {table} SET superseded_by = ? WHERE {pk} = ? AND superseded_by IS NULL",
            (by_id, entity_id),
        )
        if cur.rowcount == 0:
            row = self._conn.execute(
                f"SELECT superseded_by FROM {table} WHERE {pk} = ?", (entity_id,)
            ).fetchone()
            if row is not None and row["superseded_by"] == by_id:
                return  # 同一目标重复标记，幂等
            raise StorageError(
                f"{table} 中 {entity_id} 已被标记为 {row['superseded_by']!r}，"
                f"拒绝改写为 {by_id!r}"
            )

    def _align_primary_key(
        self, pk: str, entity_id: str, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        """确保 payload 内的主键与行主键一致（E-4）。

        行主键存在 ``pk`` 列，而 ``load_graph`` 用 payload 重建对象。
        两者不一致会造成「字典键与对象 ID 分离」的静默身份错乱，
        因此这里显式对齐：缺失则补写，冲突则拒绝。
        """
        if pk in payload and payload[pk] != entity_id:
            raise StorageError(
                f"payload 中的 {pk}={payload[pk]!r} 与目标 ID {entity_id!r} 不一致，"
                "拒绝写入身份不一致的版本"
            )
        data = dict(payload)
        data.setdefault(pk, entity_id)
        return data

    def mark_superseded(self, table: str, entity_id: str, by_id: str) -> None:
        """标记版本链。只改 ``superseded_by`` 一列，不改 payload。

        E-4：``entity_id`` 与 ``by_id`` 都必须已存在于同一实体表，且不得相同。
        不再允许写入指向不存在记录的 ``superseded_by``。若新版本尚未写入，
        请用 :meth:`append_and_supersede`（同一事务内先写新版本再标记）。
        """
        pk = self._resolve_version_table(table)
        with self._conn:
            self._check_supersede_targets(table, pk, entity_id, by_id)
            self._mark_superseded_inner(table, pk, entity_id, by_id)

    def append_and_supersede(
        self,
        table: str,
        new_id: str,
        payload: Mapping[str, Any],
        old_id: str,
        created_at: str | None = None,
    ) -> None:
        """在同一事务内写入新版本并标记旧版本（E-4 第 5 条）。

        任一步失败整体回滚：不会留下「新版本已写入但旧版本未标记」或
        「旧版本已标记但新版本不存在」的中间态。

        ``payload`` 中的主键必须与 ``new_id`` 一致（缺失时自动补写），
        避免行主键与 payload 身份分离。
        """
        pk = self._resolve_version_table(table)
        if old_id == new_id:
            raise StorageError(f"版本链不得指向自身：{old_id}")
        data = self._align_primary_key(pk, new_id, payload)
        if data.get("superseded_by") is not None:
            raise StorageError(
                f"新版本 {new_id} 不得自带 superseded_by（它本身就是最新版本）；"
                "如需继续链接请在上一次写入完成后显式调用 mark_superseded"
            )
        try:
            with self._conn:
                self._require_row(table, pk, old_id, "旧版本")
                self._insert_entity(table, new_id, data, created_at)
                self._mark_superseded_inner(table, pk, old_id, new_id)
        except (StorageError, sqlite3.Error, ModelValidationError) as exc:
            raise StorageError(f"版本更新失败，已整体回滚：{exc}") from exc

    # -- 读取 ------------------------------------------------------------

    def _load_table(self, table: str) -> dict[str, dict[str, Any]]:
        """读回一张实体表，并按统一的逻辑表示还原 ``superseded_by``（P-3）。

        列是 ``superseded_by`` 的唯一权威来源；payload 内的同名字段只作校验，
        与列矛盾时直接报错，不静默取其中一个。
        """
        pk = _ENTITY_TABLES[table][0]
        rows = self._conn.execute(
            f"SELECT {pk} AS id, payload, superseded_by FROM {table}"
        ).fetchall()
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            result[row["id"]] = _canonical_payload(
                json.loads(row["payload"]), row["superseded_by"]
            )
        return result

    def _build_graph_from_tables(self) -> TopicGraph:
        """从 payload 重建图对象。**不做**任何一致性校验。"""
        records = {
            k: Record.from_dict(v) for k, v in self._load_table("records").items()
        }
        origins = {
            k: ReportingOrigin.from_dict(v)
            for k, v in self._load_table("origins").items()
        }
        ues = {
            k: UnderlyingEvidence.from_dict(v)
            for k, v in self._load_table("underlying_evidences").items()
        }
        claims = {
            k: Claim.from_dict(v) for k, v in self._load_table("claims").items()
        }
        links = {
            k: ClaimEvidenceLink.from_dict(v)
            for k, v in self._load_table("claim_evidence_links").items()
        }
        relations = {
            k: Relation.from_dict(v) for k, v in self._load_table("relations").items()
        }
        proofs = {
            k: IndependenceProof.from_dict(v)
            for k, v in self._load_table("independence_proofs").items()
        }
        conflicts = {
            k: ConflictRecord.from_dict(v)
            for k, v in self._load_table("conflicts").items()
        }
        return TopicGraph(
            records=records,
            origins=origins,
            underlying_evidences=ues,
            claims=claims,
            links=links,
            relations=relations,
            proofs=proofs,
            conflicts=conflicts,
        )

    def load_graph(self, verify_edges: bool = True) -> TopicGraph:
        """回读整张图，并**无条件**执行模型校验（G-2）与版本链校验（P-4）。

        ``verify_edges`` 只控制是否额外核对边表，**不能**跳过图模型校验，
        也不能跳过版本链校验。即使有人绕过触发器改写了 payload，伪造的
        ``supporting_evidence_span`` 也会在 ``graph.validate()`` 处被拦下；
        悬空的 ``superseded_by`` 会在 :meth:`verify_version_chain` 处被拦下。
        """
        try:
            graph = self._build_graph_from_tables()
            graph.validate()
        except ModelValidationError as exc:
            raise StorageError(f"回读的图未通过模型校验：{exc}") from exc
        self.verify_version_chain()
        if verify_edges:
            self.verify_edge_integrity(graph)
        return graph

    def verify_version_chain(self) -> None:
        """核对 ``superseded_by`` 版本链（P-4 / P-3b / 环检测）。

        覆盖四类历史数据问题：

        * 悬空：``superseded_by`` 指向同表中不存在的记录
        * 自指：``superseded_by`` 等于自身主键
        * 越界：**不支持版本链**的表（含 ``conflicts``）出现非空 ``superseded_by``
        * **成环**：沿 ``superseded_by`` 能回到起点（直接环与多节点环）

        第三类正是 P-3b 的兼容检查：旧版实现允许 ``conflicts`` 参与版本链，
        但 ``ConflictRecord`` 没有对应字段，列值无法无损映射到模型。这里**报错**
        而不是静默丢弃——必须先由人工确认这些记录的含义，再决定如何处理。

        第四类是写入期环检查（``_would_create_cycle``）的兜底：环一旦已经
        落库（例如被直接 SQL 写入），读取侧必须拒绝，而不是让下游沿链死循环。
        """
        problems: list[str] = []
        for table, (pk, allow) in _ENTITY_TABLES.items():
            rows = self._conn.execute(
                f"SELECT {pk} AS id, superseded_by FROM {table}"
                " WHERE superseded_by IS NOT NULL"
            ).fetchall()
            if not rows:
                continue
            ids = [r["id"] for r in rows]
            if not allow:
                problems.append(
                    f"{table} 不支持 superseded_by 版本链，但存在 {len(rows)} 条带该列"
                    f"的记录：{sorted(ids)}（需人工确认后迁移，不得静默丢弃）"
                )
                continue
            known = {
                r["id"]
                for r in self._conn.execute(f"SELECT {pk} AS id FROM {table}")
            }
            for row in rows:
                if row["superseded_by"] == row["id"]:
                    problems.append(f"{table} 中 {row['id']} 的 superseded_by 指向自身")
                elif row["superseded_by"] not in known:
                    problems.append(
                        f"{table} 中 {row['id']} 的 superseded_by="
                        f"{row['superseded_by']!r} 指向不存在的记录"
                    )
            problems.extend(self._detect_cycles(table, pk))
        if problems:
            raise StorageError("版本链不一致：" + "；".join(problems))

    def _detect_cycles(self, table: str, pk: str) -> list[str]:
        """检出 ``superseded_by`` 链上的环（自指由调用方另行报告）。

        对每个起点沿链前进，用 ``index`` 记录本次行走的访问顺序：再次遇到
        本次已访问的节点即说明进入环，环体是 ``path[index[node]:]``。
        同一环可能被多个起点走到，用 ``frozenset`` 去重，避免重复报错。
        """
        rows = {
            r["id"]: r["superseded_by"]
            for r in self._conn.execute(
                f"SELECT {pk} AS id, superseded_by FROM {table}"
            )
        }
        problems: list[str] = []
        reported: set[frozenset[str]] = set()
        for start in rows:
            path: list[str] = []
            index: dict[str, int] = {}
            current: str | None = start
            while current is not None and current in rows:
                if current in index:
                    cycle = path[index[current]:]
                    if len(cycle) > 1:  # 自指已由 verify_version_chain 报过
                        key = frozenset(cycle)
                        if key not in reported:
                            reported.add(key)
                            problems.append(
                                f"{table} 版本链存在环："
                                f"{' -> '.join(cycle + [cycle[0]])}"
                            )
                    break
                index[current] = len(path)
                path.append(current)
                current = rows[current]
        return problems

    def repair_version_metadata(self) -> dict[str, int]:
        """把「payload 有、列没有」的 ``superseded_by`` 无损迁移到列（P-3）。

        只处理**旧版写入遗留**：旧实现 INSERT 时不写 ``superseded_by`` 列，
        若 payload 自带该字段，读路径会丢失版本关系。本方法把 payload 的值
        复制到列（payload 不动），并在复制前校验目标存在且非自指。

        返回 ``{表名: 迁移条数}``。无法安全迁移的记录不会被修改，而是汇总成
        ``StorageError`` 抛出——保留原数据，交由人工判断。

        KL-2：**payload 与列都有值但两者不同**属于真实矛盾，本方法既不迁移
        也不选择任一值，而是把该实体 ID 列入 ``problems`` 并整体回滚。此前
        这种行会被静默跳过，运维看到 ``{}`` 却仍然读不出库。
        """
        migrated: dict[str, int] = {}
        problems: list[str] = []
        pending: list[tuple[str, str, str, str]] = []
        for table, (pk, allow) in _ENTITY_TABLES.items():
            rows = self._conn.execute(
                f"SELECT {pk} AS id, payload, superseded_by FROM {table}"
            ).fetchall()
            known = {r["id"] for r in rows}
            if not allow:
                leftovers = [
                    r["id"] for r in rows if r["superseded_by"] is not None
                ]
                if leftovers:
                    problems.append(
                        f"{table} 不支持版本链，但存在带 superseded_by 列的记录："
                        f"{sorted(leftovers)}（需人工确认后处理，本方法不猜测含义）"
                    )
            for row in rows:
                declared = json.loads(row["payload"]).get("superseded_by")
                column = row["superseded_by"]
                # KL-2：两边都有值且不同 → 真实矛盾，不选择、不改写、报错。
                if declared is not None and column is not None and declared != column:
                    problems.append(
                        f"{table} 中 {row['id']} 的 payload 声明 "
                        f"superseded_by={declared!r} 与列值 {column!r} 冲突，"
                        "需人工裁决（本方法不选择任一值）"
                    )
                    continue
                if declared is None or column is not None:
                    continue
                if not allow:
                    problems.append(
                        f"{table} 不支持版本链，{row['id']} 的 payload 却声明 "
                        f"superseded_by={declared!r}"
                    )
                    continue
                if declared == row["id"] or declared not in known:
                    problems.append(
                        f"{table} 中 {row['id']} 的 payload 声明 "
                        f"superseded_by={declared!r} 悬空或自指"
                    )
                    continue
                pending.append((table, pk, row["id"], declared))
        if problems:
            raise StorageError(
                "存在无法无损迁移的版本链记录（本次未修改任何数据）："
                + "；".join(problems)
            )
        with self._conn:
            for table, pk, entity_id, value in pending:
                self._conn.execute(
                    f"UPDATE {table} SET superseded_by = ? WHERE {pk} = ?",
                    (value, entity_id),
                )
                migrated[table] = migrated.get(table, 0) + 1
        return migrated

    def verify_edge_integrity(self, graph: TopicGraph | None = None) -> None:
        """核对边表与实体 payload 是否一致（F-3）。

        边表是 payload 的冗余索引，而 ``load_graph()`` 只读 payload，因此边表
        被删除或篡改时图对象看起来仍然完整。这里把两边逐条比对，任何缺失或
        多余都抛 ``StorageError``——不允许「只检查主记录就当作边表也通过」。
        """
        if graph is None:
            graph = self.load_graph(verify_edges=False)
        expected: dict[str, set[tuple[str, str]]] = {t: set() for t in _EDGE_TABLES}
        for oid, origin in graph.origins.items():
            for rid in origin.record_ids:
                expected["record_origin"].add((rid, oid))
            for ue_id in origin.underlying_evidence_ids:
                expected["origin_evidence"].add((oid, ue_id))
        for ue_id, ue in graph.underlying_evidences.items():
            for rid in ue.record_ids:
                expected["record_evidence"].add((rid, ue_id))

        problems: list[str] = []
        for table, (left, right) in _EDGE_TABLES.items():
            actual = {
                (row[0], row[1])
                for row in self._conn.execute(f"SELECT {left}, {right} FROM {table}")
            }
            missing = expected[table] - actual
            extra = actual - expected[table]
            if missing:
                problems.append(f"{table} 缺少边记录：{sorted(missing)}")
            if extra:
                problems.append(f"{table} 存在冗余边记录：{sorted(extra)}")
        if problems:
            raise StorageError(
                "边表与实体不一致（边表被破坏或未完整写入）：" + "；".join(problems)
            )

    def load_topic(self, topic_id: str) -> TopicInput | None:
        row = self._conn.execute(
            "SELECT payload FROM topic_inputs WHERE topic_id = ?", (topic_id,)
        ).fetchone()
        return None if row is None else TopicInput.from_dict(json.loads(row["payload"]))

    def load_topics(self) -> list[TopicInput]:
        rows = self._conn.execute(
            "SELECT payload FROM topic_inputs ORDER BY created_at, topic_id"
        ).fetchall()
        return [TopicInput.from_dict(json.loads(r["payload"])) for r in rows]

    def load_reviews(
        self, subject_type: str | None = None, subject_id: str | None = None
    ) -> list[ReviewRecord]:
        sql = "SELECT payload FROM review_records"
        clauses: list[str] = []
        params: list[Any] = []
        if subject_type is not None:
            clauses.append("subject_type = ?")
            params.append(subject_type)
        if subject_id is not None:
            clauses.append("subject_id = ?")
            params.append(subject_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY seq"
        rows = self._conn.execute(sql, params).fetchall()
        return [ReviewRecord.from_dict(json.loads(r["payload"])) for r in rows]

    def counts(self) -> dict[str, int]:
        result = {}
        for table in _ENTITY_TABLES:
            result[table] = self._conn.execute(
                f"SELECT COUNT(*) AS c FROM {table}"
            ).fetchone()["c"]
        result["review_records"] = self._conn.execute(
            "SELECT COUNT(*) AS c FROM review_records"
        ).fetchone()["c"]
        return result

    def edge_counts(self) -> dict[str, int]:
        return {
            table: self._conn.execute(
                f"SELECT COUNT(*) AS c FROM {table}"
            ).fetchone()["c"]
            for table in _EDGE_TABLES
        }
