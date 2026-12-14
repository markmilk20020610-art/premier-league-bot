"""来源表现库（PHASE-17 / 手册 21.2「来源注册表与评级规则」）。

与既有模块的分工
----------------
* ``source_graph``：回答「这个域名属于谁、能不能算独立来源」——**身份**问题。
* ``tools/topic_verifier/publisher_registry``：把 URL 归一化成 ``publisher_id``。
* 本模块：回答「这个发布方历史上供了多少稿、覆盖了多少事件、被纠错多少次」——**表现**问题。

它**不改白名单、不改身份判定**，只把可复算的客观计数落到隔离库。
刻意不提供"可靠性评分 0-100"：在只有 49 条样本、没有人工标注的情况下，
任何综合分都是伪精度。这里提供的是可解释的 ``correction_rate`` 与
``multi_source_events``，由使用方自己判断。

最关键的口径
------------
一条证据可能同时挂在多个 Fact、一个 Fact 又可能出现在多个 Event。
所以：

* ``raw_rows``           = 物理明细行数（允许重复，反映供稿量）
* ``distinct_events``    = 去重后的事件数
* ``event_pairs``        = 去重后的 (event_id, publisher_id) 数
* ``multi_source_events``= 参与过严格多源事件的**事件数**（不是来源数）

**禁止**把不同 Fact 的来源数相加当成事件来源数；本模块的每个计数
都在 (event_id, publisher_id) 粒度上先去重再汇总。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import contracts as C

VERSION = "srcperf-p17-1"
VALID_PROPAGATION = ("REPRINT", "WIRE", "SAME_PUBLISHER", "SUSPECTED_REPRINT")

DDL = """
CREATE TABLE IF NOT EXISTS src_perf_event (
    event_id       TEXT NOT NULL,
    publisher_id   TEXT NOT NULL,
    org            TEXT NOT NULL,
    rows           INTEGER NOT NULL,
    fact_count     INTEGER NOT NULL,
    is_multi_source INTEGER NOT NULL DEFAULT 0,
    is_unknown     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (event_id, publisher_id)
);
CREATE INDEX IF NOT EXISTS ix_spe_pub ON src_perf_event(publisher_id);
CREATE TABLE IF NOT EXISTS src_perf_publisher (
    publisher_id       TEXT PRIMARY KEY,
    org                TEXT NOT NULL,
    domain             TEXT NOT NULL DEFAULT '',
    raw_rows           INTEGER NOT NULL DEFAULT 0,
    distinct_events    INTEGER NOT NULL DEFAULT 0,
    event_pairs        INTEGER NOT NULL DEFAULT 0,
    multi_source_events INTEGER NOT NULL DEFAULT 0,
    distinct_facts     INTEGER NOT NULL DEFAULT 0,
    unknown_rows       INTEGER NOT NULL DEFAULT 0,
    reprint_rows       INTEGER NOT NULL DEFAULT 0,
    correction_rows    INTEGER NOT NULL DEFAULT 0,
    correction_rate    REAL NOT NULL DEFAULT 0.0,
    computed_at        TEXT NOT NULL,
    version            TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS src_perf_propagation (
    event_id         TEXT NOT NULL,
    publisher_id     TEXT NOT NULL,
    kind             TEXT NOT NULL,
    origin_publisher TEXT NOT NULL DEFAULT '',
    reason           TEXT NOT NULL DEFAULT '',
    recorded_at      TEXT NOT NULL,
    PRIMARY KEY (event_id, publisher_id, kind)
);
CREATE TABLE IF NOT EXISTS src_perf_correction (
    correction_id TEXT NOT NULL,
    publisher_id  TEXT NOT NULL,
    kind          TEXT NOT NULL,
    at            TEXT NOT NULL,
    PRIMARY KEY (correction_id, publisher_id)
);
"""


class SourcePerformanceError(RuntimeError):
    pass


def _as_ids(raw: str | None) -> set[str]:
    if not raw:
        return set()
    try:
        got = json.loads(raw)
    except (TypeError, ValueError):
        return set()
    if isinstance(got, list):
        return {str(x) for x in got if x}
    return set()


class SourcePerformance:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.conn.row_factory = sqlite3.Row

    def ensure_schema(self) -> "SourcePerformance":
        for stmt in DDL.split(";"):
            if stmt.strip():
                self.conn.execute(stmt)
        if not self.conn.in_transaction:
            self.conn.commit()
        return self

    # --------------------------------------------------------------- rebuild
    def rebuild(self, source_db: str | Path, *, at: str | None = None) -> dict:
        """从隔离的 P15 回放库只读重建来源表现；重复执行幂等。"""
        src = Path(source_db)
        if not src.exists():
            raise SourcePerformanceError(f"源库不存在：{src}")
        uri = "file:" + str(src.resolve()).replace("\\", "/") + "?mode=ro"
        ro = sqlite3.connect(uri, uri=True)
        ro.row_factory = sqlite3.Row
        try:
            names = {r[0] for r in ro.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            need = {"event_support_detail", "event_support"}
            if not need <= names:
                raise SourcePerformanceError(
                    f"源库缺表：{sorted(need - names)}")
            multi = {r["event_id"]: int(r["is_multi_source"] or 0)
                     for r in ro.execute(
                         "SELECT event_id,is_multi_source FROM event_support")}
            details = ro.execute(
                "SELECT event_id,fact_id,publisher,domains,is_unknown "
                "FROM event_support_detail").fetchall()
        finally:
            ro.close()

        # 先按 (event, publisher) 聚合，杜绝同一事实组里多行被误当成多来源。
        grouped: dict[tuple[str, str], dict[str, Any]] = {}
        for d in details:
            pub = (d["publisher"] or "").strip() or "UNKNOWN"
            key = (d["event_id"], pub)
            g = grouped.setdefault(key, {
                "event_id": d["event_id"], "publisher_id": pub,
                "org": pub, "domain": (d["domains"] or "").split(",")[0].strip(),
                "rows": 0, "facts": set(),
                "multi": int(multi.get(d["event_id"], 0)),
                "unknown": int(d["is_unknown"] or 0)})
            g["rows"] += 1
            if d["fact_id"]:
                g["facts"].add(d["fact_id"])
            if d["is_unknown"]:
                g["unknown"] = 1

        now = C.to_utc(at) or C.now_iso()
        self.conn.execute("DELETE FROM src_perf_event")
        for g in grouped.values():
            self.conn.execute(
                "INSERT INTO src_perf_event (event_id,publisher_id,org,rows,"
                "fact_count,is_multi_source,is_unknown) VALUES (?,?,?,?,?,?,?)",
                (g["event_id"], g["publisher_id"], g["org"], g["rows"],
                 len(g["facts"]), g["multi"], g["unknown"]))

        by_pub: dict[str, dict[str, Any]] = {}
        for g in grouped.values():
            p = by_pub.setdefault(g["publisher_id"], {
                "publisher_id": g["publisher_id"], "org": g["org"],
                "domain": g["domain"], "raw_rows": 0, "events": set(),
                "pairs": 0, "multi_events": set(), "facts": set(),
                "unknown_rows": 0})
            p["raw_rows"] += g["rows"]
            p["events"].add(g["event_id"])
            p["pairs"] += 1
            if g["multi"]:
                p["multi_events"].add(g["event_id"])
            p["facts"].update(g["facts"])
            p["unknown_rows"] += g["unknown"]

        corrections: dict[str, int] = {}
        if "src_perf_correction" in {
                r[0] for r in self.conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}:
            for r in self.conn.execute(
                    "SELECT publisher_id,COUNT(*) n FROM src_perf_correction "
                    "GROUP BY publisher_id"):
                corrections[r["publisher_id"]] = r["n"]
        reprints: dict[str, int] = {}
        for r in self.conn.execute(
                "SELECT publisher_id,COUNT(*) n FROM src_perf_propagation "
                "WHERE kind IN ('REPRINT','WIRE','SAME_PUBLISHER') "
                "GROUP BY publisher_id"):
            reprints[r["publisher_id"]] = r["n"]

        self.conn.execute("DELETE FROM src_perf_publisher")
        for p in by_pub.values():
            corr = corrections.get(p["publisher_id"], 0)
            rate = round(corr / p["raw_rows"], 6) if p["raw_rows"] else 0.0
            self.conn.execute(
                "INSERT INTO src_perf_publisher (publisher_id,org,domain,raw_rows,"
                "distinct_events,event_pairs,multi_source_events,distinct_facts,"
                "unknown_rows,reprint_rows,correction_rows,correction_rate,"
                "computed_at,version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (p["publisher_id"], p["org"], p["domain"], p["raw_rows"],
                 len(p["events"]), p["pairs"], len(p["multi_events"]),
                 len(p["facts"]), p["unknown_rows"],
                 reprints.get(p["publisher_id"], 0), corr, rate, now, VERSION))
        if not self.conn.in_transaction:
            self.conn.commit()
        return {"source": str(src.name), "detail_rows": len(details),
                "event_pairs": len(grouped), "publishers": len(by_pub),
                "computed_at": now, "version": VERSION}

    # ---------------------------------------------------------- explicit ops
    def record_propagation(self, event_id: str, publisher_id: str, kind: str, *,
                           origin_publisher: str = "", reason: str = "",
                           at: str | None = None) -> dict:
        """显式登记转载/通稿判定；必须有理由，不靠猜。"""
        if kind not in VALID_PROPAGATION:
            raise SourcePerformanceError(f"未知传播类型：{kind!r}")
        if not reason:
            raise SourcePerformanceError("转载/通稿登记必须给出 reason")
        self.conn.execute(
            "INSERT OR IGNORE INTO src_perf_propagation (event_id,publisher_id,"
            "kind,origin_publisher,reason,recorded_at) VALUES (?,?,?,?,?,?)",
            (event_id, publisher_id, kind, origin_publisher, reason,
             C.to_utc(at) or C.now_iso()))
        if not self.conn.in_transaction:
            self.conn.commit()
        return {"event_id": event_id, "publisher_id": publisher_id,
                "kind": kind, "reason": reason}

    def record_correction(self, correction_id: str, publisher_id: str, kind: str,
                          *, at: str | None = None) -> dict:
        self.conn.execute(
            "INSERT OR IGNORE INTO src_perf_correction "
            "(correction_id,publisher_id,kind,at) VALUES (?,?,?,?)",
            (correction_id, publisher_id, kind, C.to_utc(at) or C.now_iso()))
        if not self.conn.in_transaction:
            self.conn.commit()
        return {"correction_id": correction_id, "publisher_id": publisher_id,
                "kind": kind}

    # ------------------------------------------------------------------ read
    def summary(self, publisher_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM src_perf_publisher"
        args: tuple = ()
        if publisher_id:
            sql += " WHERE publisher_id=?"; args = (publisher_id,)
        sql += " ORDER BY publisher_id"
        return [dict(r) for r in self.conn.execute(sql, args)]

    def by_event(self, event_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM src_perf_event"
        args: tuple = ()
        if event_id:
            sql += " WHERE event_id=?"; args = (event_id,)
        sql += " ORDER BY event_id,publisher_id"
        return [dict(r) for r in self.conn.execute(sql, args)]

    # ---------------------------------------------------------------- verify
    def verify(self) -> dict:
        checks: dict[str, bool] = {}
        problems: list[str] = []

        pairs = {(r["event_id"], r["publisher_id"]) for r in self.by_event()}
        checks["event_publisher_unique"] = len(pairs) == len(self.by_event())
        if not checks["event_publisher_unique"]:
            problems.append("存在重复的 (event_id, publisher_id)")

        bad_rate = [r["publisher_id"] for r in self.summary()
                    if not (0.0 <= (r["correction_rate"] or 0) <= 1.0)]
        checks["correction_rate_bounded"] = not bad_rate
        if bad_rate:
            problems.append(f"correction_rate 越界：{bad_rate[:5]}")

        bad_kind = [r[0] for r in self.conn.execute(
            "SELECT DISTINCT kind FROM src_perf_propagation "
            "WHERE kind NOT IN ('REPRINT','WIRE','SAME_PUBLISHER',"
            "'SUSPECTED_REPRINT')")]
        checks["propagation_vocabulary"] = not bad_kind
        if bad_kind:
            problems.append(f"非法传播类型：{bad_kind}")

        # event_pairs 必须等于该发布方在 src_perf_event 中的行数，
        # 防止把不同 Fact 的来源数求和塞进这个字段。
        mismatch = []
        for p in self.summary():
            n = len([r for r in self.by_event()
                     if r["publisher_id"] == p["publisher_id"]])
            if n != p["event_pairs"]:
                mismatch.append(p["publisher_id"])
        checks["event_pairs_deduplicated"] = not mismatch
        if mismatch:
            problems.append(f"event_pairs 与去重行数不符：{mismatch[:5]}")

        return {"ok": all(checks.values()), "checks": checks,
                "problems": problems, "version": VERSION}

    def stats(self) -> dict:
        if self.conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
                "AND name='src_perf_publisher'").fetchone()[0] == 0:
            return {"table": "MISSING", "publishers": 0, "event_pairs": 0}
        return {
            "table": "OK",
            "publishers": len(self.summary()),
            "event_pairs": self.conn.execute(
                "SELECT COUNT(*) FROM src_perf_event").fetchone()[0],
            "propagations": self.conn.execute(
                "SELECT COUNT(*) FROM src_perf_propagation").fetchone()[0],
            "corrections": self.conn.execute(
                "SELECT COUNT(*) FROM src_perf_correction").fetchone()[0],
            "version": VERSION,
        }
