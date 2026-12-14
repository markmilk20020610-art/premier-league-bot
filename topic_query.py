"""检索查询语法解析器 + 隔离库只读执行器（PHASE-18 / 手册 21.2）。

为什么单独做
------------
PHASE-17 规格 `PHASE17_TOOLING_AND_SPECS.txt` 第二节把查询语法写成了建议稿，
同时明确标注「解析器未实现、没有接入任何生产查询入口」。这里补的正是那一块：

* 解析：`topic: / domain: / entity: / source: / org: / since: / until:
  / evidence: / status: / fact: / minsrc:N`，同字段 OR、跨字段 AND，
  引号内为精确短语；未知字段和裸词一律拒绝，不做模糊猜测。
* 执行：只接受调用方显式传入的**隔离库**，用 ``mode=ro`` + ``query_only``
  打开；表名与列名全部是代码常量，用户值只作为参数或 Python 子串匹配，
  不拼接进 SQL。
* 失败闭合：`minsrc:N` 只过滤 ``event_support.event_publishers``，
  **绝不使用** ``union_publishers``（P15 实测该字段有来源数虚高）。
  不同记录类型（课题 / 事件 / 候选）没有可靠关联时返回空结果并给出
  ``NO_COMMON_SCOPE`` 诊断，不把跨库约束悄悄丢掉。

边界
----
本模块**没有**接入生产查询入口、没有改白名单、没有改阈值、
没有写任何库。解析器可用不等于生产可用。
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import contracts as C

SPEC_VERSION = "p18.1"

# 记录类型：课题池 / 事件 / 候选。三者之间没有可证明的外键，不伪造 JOIN。
KIND_TOPIC = "topic"
KIND_EVENT = "event"
KIND_CANDIDATE = "candidate"
ALL_KINDS = (KIND_TOPIC, KIND_EVENT, KIND_CANDIDATE)

FIELD_PREFIXES = (
    "topic", "domain", "entity", "source", "org", "since", "until",
    "evidence", "status", "fact", "minsrc",
)

# 字段静态覆盖范围。status 还取决于是否传入 registry_db / candidate_history，
# 实际 coverage 由 QueryEngine 在运行时计算。
FIELD_KINDS: dict[str, frozenset[str]] = {
    "topic": frozenset({KIND_TOPIC}),
    "domain": frozenset({KIND_TOPIC}),
    "entity": frozenset({KIND_EVENT}),
    "source": frozenset({KIND_EVENT}),
    "org": frozenset({KIND_EVENT}),
    "since": frozenset({KIND_EVENT}),
    "until": frozenset({KIND_EVENT}),
    "evidence": frozenset({KIND_EVENT}),
    "status": frozenset({KIND_EVENT, KIND_CANDIDATE}),
    "fact": frozenset({KIND_EVENT}),
    "minsrc": frozenset({KIND_EVENT}),
}

_WHITESPACE = re.compile(r"\s")


class QueryError(ValueError):
    """查询语法或输入契约违反。"""


@dataclass(frozen=True)
class Clause:
    field: str
    value: str
    exact: bool = False

    def as_dict(self) -> dict:
        return {"field": self.field, "value": self.value, "exact": self.exact}


@dataclass(frozen=True)
class QueryPlan:
    raw: str
    clauses: tuple[Clause, ...]

    def groups(self) -> dict[str, tuple[Clause, ...]]:
        """同字段聚成一组，组内 OR。保持首次出现顺序。"""
        out: dict[str, list[Clause]] = {}
        for cl in self.clauses:
            out.setdefault(cl.field, []).append(cl)
        return {k: tuple(v) for k, v in out.items()}

    def explain(self) -> list[str]:
        lines = [
            f"spec={SPEC_VERSION}",
            "same field OR, cross field AND; quoted value is a literal phrase",
            "topic/domain -> topic_registry; entity/source/org/since/until/evidence/fact/minsrc -> event stores",
            "status -> event_registry.status (event) + candidate_history.new_status (candidate)",
            "minsrc:N filters event_support.event_publishers; union_publishers is NOT used",
            "no reliable foreign key across topic/event/candidate: disjoint scopes return NO_COMMON_SCOPE",
            "readonly: mode=ro + query_only, all tables/columns fixed in code",
        ]
        for field, group in self.groups().items():
            rendered = " OR ".join(
                f'"{c.value}"' if c.exact else c.value for c in group)
            lines.append(f"  {field}: {rendered}")
        return lines

    def as_dict(self) -> dict:
        return {
            "raw": self.raw,
            "spec": SPEC_VERSION,
            "clauses": [c.as_dict() for c in self.clauses],
            "groups": {k: [c.as_dict() for c in v]
                       for k, v in self.groups().items()},
        }


def _tokenize(query: str) -> list[tuple[str, str, bool]]:
    """把查询切成 (field, value, exact)。不把任何片段交给 SQL 解析。"""
    if not isinstance(query, str) or not query.strip():
        raise QueryError("empty query")
    text = query.strip()
    out: list[tuple[str, str, bool]] = []
    i = 0
    n = len(text)
    while i < n:
        while i < n and _WHITESPACE.match(text[i]):
            i += 1
        if i >= n:
            break
        if text[i] in "\"'":
            raise QueryError("bare quoted phrase without field prefix")
        start = i
        while i < n and not _WHITESPACE.match(text[i]) and text[i] not in "\"'":
            i += 1
        head = text[start:i]
        if ":" not in head:
            raise QueryError(f"bare term is not allowed: {head!r} "
                             "(use field:value)")
        name, value = head.split(":", 1)
        if name not in FIELD_PREFIXES:
            raise QueryError(f"unknown field: {name!r}")
        exact = False
        if not value and i < n and text[i] in "\"'":
            quote = text[i]
            end = text.find(quote, i + 1)
            if end < 0:
                raise QueryError(f"unterminated quoted value for {name!r}")
            value = text[i + 1:end]
            exact = True
            i = end + 1
            if i < n and not _WHITESPACE.match(text[i]):
                raise QueryError(f"trailing characters after quoted value: "
                                 f"{text[i:i + 12]!r}")
        if not value:
            raise QueryError(f"empty value for {name!r}")
        if name == "minsrc":
            if not re.fullmatch(r"[1-9][0-9]*", value):
                raise QueryError(
                    "minsrc must be a positive integer; union_publishers "
                    "is deliberately not accepted as a source-count proxy")
        out.append((name, value, exact))
    if not out:
        raise QueryError("empty query")
    return out


def parse(query: str) -> QueryPlan:
    clauses = tuple(Clause(f, v, e) for f, v, e in _tokenize(query))
    since = [c.value for c in clauses if c.field == "since"]
    until = [c.value for c in clauses if c.field == "until"]
    if since and until:
        lowers = [x for x in (_norm_time(v) for v in since) if x is not None]
        uppers = [x for x in (_norm_time(v) for v in until) if x is not None]
        if lowers and uppers and min(lowers) > max(uppers):
            raise QueryError("since is later than until")
    return QueryPlan(raw=query, clauses=clauses)


def _norm_time(value: str | None) -> datetime | None:
    if not value or value == C.MISSING:
        return None
    text = str(value).strip().replace(" ", "T")
    if text.endswith("Z") or text.endswith("z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _contains(haystack: Any, needle: str) -> bool:
    if haystack is None:
        return False
    if isinstance(haystack, (list, tuple, set)):
        return any(_contains(x, needle) for x in haystack)
    if isinstance(haystack, dict):
        return any(_contains(x, needle) for x in haystack.values())
    if not isinstance(haystack, str) or not haystack:
        return False
    return needle.casefold() in haystack.casefold()


def _json_list(raw: Any) -> list:
    if not raw:
        return []
    try:
        got = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return []
    return got if isinstance(got, list) else []


class QueryEngine:
    """查询执行器；构造后只读，不提供任何写接口。"""

    def __init__(self, *, event_db: str | None = None,
                 registry_db: str | None = None,
                 topics_json: str | None = None):
        self._connections: dict[str, sqlite3.Connection | None] = {
            "event": self._open(event_db) if event_db else None,
            "registry": self._open(registry_db) if registry_db else None,
        }
        self.topics: list[dict] | None = None
        self.topics_source = C.MISSING
        if topics_json:
            path = Path(topics_json)
            if not path.is_file():
                raise QueryError(f"topics index not found: {path}")
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise QueryError("topics index must be a JSON object")
            self.topics = [t for t in data.get("topics", [])
                           if isinstance(t, dict)]
            self.topics_source = str(path.name)

    @staticmethod
    def _open(path: str) -> sqlite3.Connection:
        resolved = Path(path).resolve()
        if not resolved.is_file():
            raise QueryError(f"database not found: {resolved}")
        conn = sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        return conn

    def close(self) -> None:
        for conn in self._connections.values():
            if conn is not None:
                conn.close()

    def __enter__(self) -> "QueryEngine":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _has(self, alias: str, table: str) -> bool:
        conn = self._connections.get(alias)
        if conn is None:
            return False
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,)).fetchone()
        return row is not None

    @staticmethod
    def _diag(message: str, **extra) -> dict:
        out = {"message": message}
        out.update(extra)
        return out

    # ------------------------------------------------------------ field hits
    def _field_hits(self, field: str, clauses: tuple[Clause, ...]
                    ) -> tuple[dict[str, set[str]], set[str], list[dict]]:
        handler = getattr(self, f"_hits_{field}")
        return handler(clauses)

    def _hits_topic(self, clauses):
        if self.topics is None:
            return {}, set(), [self._diag(
                "topic index not supplied; topic: is NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        hits = {t["topic_id"] for t in self.topics
                if any(_contains(t.get("topic_id"), c.value) or
                       _contains(t.get("title"), c.value) for c in clauses)}
        return {KIND_TOPIC: hits}, {KIND_TOPIC}, []

    def _hits_domain(self, clauses):
        if self.topics is None:
            return {}, set(), [self._diag(
                "topic index not supplied; domain: is NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        hits = set()
        for t in self.topics:
            code = str(t.get("domain_code", "") or "").casefold()
            label = str(t.get("domain", "") or "")
            for c in clauses:
                if code == c.value.casefold() or _contains(label, c.value):
                    hits.add(t["topic_id"])
        return {KIND_TOPIC: hits}, {KIND_TOPIC}, []

    def _hits_entity(self, clauses):
        if not self._has("event", "event_entities"):
            return {}, set(), [self._diag(
                "event_entities missing; entity: is NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        conn = self._connections["event"]
        rows = conn.execute(
            "SELECT event_id, entity_id, role FROM event_entities").fetchall()
        names: dict[str, list[str]] = {}
        if self._has("event", "entities"):
            for r in conn.execute(
                    "SELECT entity_id, canonical_name, aliases, external_ids "
                    "FROM entities"):
                names[r["entity_id"]] = [
                    r["canonical_name"], _json_list(r["aliases"]),
                    r["external_ids"]]
        hits = set()
        for r in rows:
            candidates = [r["entity_id"], r["role"]]
            candidates.extend(names.get(r["entity_id"], []))
            if any(_contains(x, c.value) for c in clauses for x in candidates):
                hits.add(r["event_id"])
        return {KIND_EVENT: hits}, {KIND_EVENT}, []

    def _hits_source(self, clauses):
        if not self._has("event", "event_support_detail"):
            return {}, set(), [self._diag(
                "event_support_detail missing; source: is NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        hits = set()
        for r in self._connections["event"].execute(
                "SELECT event_id, publisher FROM event_support_detail"):
            if any(_contains(r["publisher"], c.value) for c in clauses):
                hits.add(r["event_id"])
        return {KIND_EVENT: hits}, {KIND_EVENT}, []

    def _hits_org(self, clauses):
        if not self._has("event", "event_support_detail"):
            return {}, set(), [self._diag(
                "event_support_detail missing; org: is NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        conn = self._connections["event"]
        publishers = [r["publisher"] for r in conn.execute(
            "SELECT DISTINCT publisher FROM event_support_detail")]
        # sources.independence_group 只有在它恰好等于库里真实出现的
        # publisher 时才作为别名使用，不凭文本猜新发布方。
        aliases: set[str] = set()
        if self._has("event", "sources"):
            for r in conn.execute(
                    "SELECT name, domain, independence_group FROM sources"):
                text = " ".join(str(x or "") for x in (
                    r["name"], r["domain"], r["independence_group"]))
                if any(_contains(text, c.value) for c in clauses):
                    if r["independence_group"] in publishers:
                        aliases.add(r["independence_group"])
        hits = set()
        for r in conn.execute(
                "SELECT event_id, publisher FROM event_support_detail"):
            if any(_contains(r["publisher"], c.value) or
                   r["publisher"] in aliases for c in clauses):
                hits.add(r["event_id"])
        notes = []
        if not hits:
            notes.append(self._diag(
                "org matched no observed publisher; no event is inferred"))
        return {KIND_EVENT: hits}, {KIND_EVENT}, notes

    def _hits_since(self, clauses):
        return self._time_hits(clauses, lower=True)

    def _hits_until(self, clauses):
        return self._time_hits(clauses, lower=False)

    def _time_hits(self, clauses, *, lower: bool):
        if not self._has("event", "events"):
            return {}, set(), [self._diag(
                "events missing; time filter is NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        bounds = [x for x in (_norm_time(c.value) for c in clauses)
                  if x is not None]
        if not bounds:
            return {KIND_EVENT: set()}, {KIND_EVENT}, [self._diag(
                f"unparseable time value: {clauses[0].value!r}",
                value=C.UNKNOWN)]
        hits = set()
        for r in self._connections["event"].execute(
                "SELECT event_id, first_seen_at FROM events"):
            seen = _norm_time(r["first_seen_at"])
            if seen is None:
                continue
            ok = any(seen >= b for b in bounds) if lower else any(
                seen <= b for b in bounds)
            if ok:
                hits.add(r["event_id"])
        return {KIND_EVENT: hits}, {KIND_EVENT}, []

    def _hits_evidence(self, clauses):
        if not self._has("event", "events"):
            return {}, set(), [self._diag(
                "events missing; evidence: is NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        conn = self._connections["event"]
        hits = {r["event_id"] for r in conn.execute(
            "SELECT event_id, evidence_status FROM events")
            if any(_contains(r["evidence_status"], c.value) for c in clauses)}
        notes = []
        if self._has("event", "facts") and self._has("event", "fact_events"):
            fact_ids = {r["fact_id"] for r in conn.execute(
                "SELECT fact_id, status FROM facts")
                if any(_contains(r["status"], c.value) for c in clauses)}
            if fact_ids:
                for r in conn.execute(
                        "SELECT fact_id, event_id FROM fact_events"):
                    if r["fact_id"] in fact_ids:
                        hits.add(r["event_id"])
        else:
            notes.append(self._diag(
                "facts/fact_events absent; fact-side evidence status "
                "not evaluated", value=C.NOT_APPLICABLE))
        return {KIND_EVENT: hits}, {KIND_EVENT}, notes

    def _hits_status(self, clauses):
        hits: dict[str, set[str]] = {}
        coverage: set[str] = set()
        notes = []
        if self._has("registry", "event_registry"):
            hits[KIND_EVENT] = {
                r["event_id"] for r in self._connections["registry"].execute(
                    "SELECT event_id, status FROM event_registry")
                if any(_contains(r["status"], c.value) for c in clauses)}
            coverage.add(KIND_EVENT)
        if self._has("event", "candidate_history"):
            latest: dict[str, str] = {}
            for r in self._connections["event"].execute(
                    "SELECT candidate_id, seq, new_status FROM "
                    "candidate_history ORDER BY candidate_id, seq"):
                latest[r["candidate_id"]] = r["new_status"] or ""
            hits[KIND_CANDIDATE] = {
                cid for cid, st in latest.items()
                if any(_contains(st, c.value) for c in clauses)}
            coverage.add(KIND_CANDIDATE)
        if not coverage:
            notes.append(self._diag(
                "neither event_registry nor candidate_history available; "
                "status: is NOT_APPLICABLE", value=C.NOT_APPLICABLE))
        return hits, coverage, notes

    def _hits_fact(self, clauses):
        if not self._has("event", "facts"):
            return {}, set(), [self._diag(
                "facts missing; fact: is NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        conn = self._connections["event"]
        fact_ids = {r["fact_id"] for r in conn.execute(
            "SELECT fact_id, fact_key FROM facts")
            if any(_contains(r["fact_id"], c.value) or
                   _contains(r["fact_key"], c.value) for c in clauses)}
        if not self._has("event", "fact_events"):
            return {}, set(), [self._diag(
                "fact_events missing; fact->event mapping NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        hits = {r["event_id"] for r in conn.execute(
            "SELECT fact_id, event_id FROM fact_events")
            if r["fact_id"] in fact_ids}
        notes = []
        if fact_ids and not hits:
            notes.append(self._diag(
                "facts matched but no fact_events link; no event inferred",
                matched_facts=sorted(fact_ids)))
        return {KIND_EVENT: hits}, {KIND_EVENT}, notes

    def _hits_minsrc(self, clauses):
        if not self._has("event", "event_support"):
            return {}, set(), [self._diag(
                "event_support missing; minsrc: is NOT_APPLICABLE",
                value=C.NOT_APPLICABLE)]
        # clauses 已由 parse() 校验为正整数；这里只取最小值做 AND 语义。
        threshold = min(int(c.value) for c in clauses)
        hits = {r["event_id"] for r in self._connections["event"].execute(
            "SELECT event_id, event_publishers FROM event_support "
            "WHERE event_publishers >= ?", (threshold,))}
        return {KIND_EVENT: hits}, {KIND_EVENT}, []

    # -------------------------------------------------------------- hydrate
    def _hydrate_events(self, ids: list[str]) -> list[dict]:
        if not ids or not self._has("event", "events"):
            return []
        conn = self._connections["event"]
        support: dict[str, dict] = {}
        if self._has("event", "event_support"):
            for r in conn.execute(
                    "SELECT event_id, event_publishers, union_publishers, "
                    "fact_count FROM event_support"):
                support[r["event_id"]] = dict(r)
        out = []
        for eid in ids:
            row = conn.execute(
                "SELECT event_id, title, event_type, evidence_status, "
                "first_seen_at FROM events WHERE event_id=?", (eid,)).fetchone()
            if row is None:
                continue
            got = dict(row)
            s = support.get(eid, {})
            got["event_publishers"] = s.get("event_publishers", C.MISSING)
            got["union_publishers_for_diagnostic_only"] = s.get(
                "union_publishers", C.MISSING)
            got["fact_count"] = s.get("fact_count", C.MISSING)
            out.append(got)
        return out

    def _hydrate_topics(self, ids: list[str]) -> list[dict]:
        if not ids or self.topics is None:
            return []
        wanted = set(ids)
        return [{k: t.get(k, C.MISSING) for k in (
            "topic_id", "title", "domain_code", "domain", "primary_column",
            "status", "priority")}
            for t in self.topics if t.get("topic_id") in wanted]

    def _hydrate_candidates(self, ids: list[str]) -> list[dict]:
        if not ids or not self._has("event", "candidate_history"):
            return []
        out = []
        for cid in ids:
            row = self._connections["event"].execute(
                "SELECT candidate_id, seq, new_status, action_at, reason "
                "FROM candidate_history WHERE candidate_id=? "
                "ORDER BY seq DESC LIMIT 1", (cid,)).fetchone()
            if row is not None:
                out.append(dict(row))
        return out

    # ------------------------------------------------------------------ run
    def run(self, query: str) -> dict:
        plan = parse(query)
        groups = plan.groups()
        result_sets: dict[str, dict[str, set[str]]] = {}
        coverage_by_field: dict[str, set[str]] = {}
        diagnostics: list[dict] = []
        for field, clauses in groups.items():
            hits, coverage, notes = self._field_hits(field, clauses)
            result_sets[field] = hits
            coverage_by_field[field] = coverage
            diagnostics.extend(notes)

        common = set(ALL_KINDS)
        for coverage in coverage_by_field.values():
            common &= coverage
        common_ordered = [k for k in ALL_KINDS if k in common]

        if not common_ordered:
            diagnostics.append(self._diag(
                "NO_COMMON_SCOPE: constraints resolve to disjoint record "
                "types; returning empty result instead of dropping a "
                "constraint", fields=sorted(groups),
                coverage={f: sorted(coverage_by_field[f]) for f in groups}))
            return {
                "query": plan.raw,
                "plan": plan.as_dict(),
                "explain": plan.explain(),
                "readonly": True,
                "unjoinable": True,
                "common_scopes": [],
                "results": {},
                "counts": {},
                "diagnostics": diagnostics,
                "topics_source": self.topics_source,
            }

        results: dict[str, list[dict]] = {}
        counts: dict[str, int] = {}
        for kind in common_ordered:
            acc: set[str] | None = None
            for field in groups:
                got = result_sets[field].get(kind, set())
                acc = set(got) if acc is None else (acc & got)
            ids = sorted(acc or set())
            counts[kind] = len(ids)
            if kind == KIND_EVENT:
                results[kind] = self._hydrate_events(ids)
            elif kind == KIND_TOPIC:
                results[kind] = self._hydrate_topics(ids)
            else:
                results[kind] = self._hydrate_candidates(ids)

        discarded = [k for k in ALL_KINDS if k not in common_ordered]
        if discarded:
            diagnostics.append(self._diag(
                "record types excluded from intersection", kinds=discarded))
        return {
            "query": plan.raw,
            "plan": plan.as_dict(),
            "explain": plan.explain(),
            "readonly": True,
            "unjoinable": False,
            "common_scopes": common_ordered,
            "results": results,
            "counts": counts,
            "diagnostics": diagnostics,
            "topics_source": self.topics_source,
        }


def run_query(query: str, *, event_db: str | None = None,
              registry_db: str | None = None,
              topics_json: str | None = None) -> dict:
    """一次性查询；连接一定被关闭。"""
    with QueryEngine(event_db=event_db, registry_db=registry_db,
                     topics_json=topics_json) as engine:
        return engine.run(query)
