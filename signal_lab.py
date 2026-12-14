"""Signal 有效性实验室（FIO 下一模块，隔离开发）。

对应手册第 17 节：定义信号 → 记录来源与观测时间 → 识别依赖组 → 检验历史有效性
→ 样本外验证 → 纳入或排除模型 → 漂移监控。

边界：
  · 只新增本模块自己的表，不改 schema.py、不改生产模块、不写生产库。
  · 输入是调用方传入的 Fact/Event ID 与已观测值，不自己推导、不造概率。
  · 事件结果只追加，预测/信号观测只插入，任何写入都幂等。

时间语义：全部 UTC ISO-8601，强制 Z 后缀；空值一律 None，绝不用 '' 表示缺失。
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import sqlite3

STATUSES = ("OBSERVED", "MISSING", "NOT_APPLICABLE", "UNKNOWN")
DIRECTIONS = ("POSITIVE", "NEGATIVE")
OUTCOMES = ("HIT", "MISS", "VOID")
VERDICTS = ("INCLUDE", "EXCLUDE", "NEED_MORE_DATA")


class SignalLabError(ValueError):
    """输入不合法；调用方应把它当成参数错误，不得静默继续写库。"""


def _utc(value, field="time"):
    if not isinstance(value, str) or not value.strip():
        raise SignalLabError(f"{field} 不能为空")
    raw = value.strip().replace("Z", "+00:00")
    try:
        dt = _dt.datetime.fromisoformat(raw)
    except ValueError as exc:
        raise SignalLabError(f"{field} 不是合法 ISO 时间: {value!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return dt.astimezone(_dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def now_iso():
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_id(prefix, *parts):
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()
    return f"{prefix}_{digest[:12]}"


def _json(value, field):
    if value is None:
        return "[]"
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError as exc:
            raise SignalLabError(f"{field} 不是合法 JSON: {value!r}") from exc
    else:
        parsed = value
    if not isinstance(parsed, list):
        raise SignalLabError(f"{field} 必须是列表")
    return json.dumps(parsed, ensure_ascii=False, sort_keys=True)


DDL = (
    """CREATE TABLE IF NOT EXISTS sig_lab_definitions (
        signal_id TEXT PRIMARY KEY,
        definition_key TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        mechanism TEXT NOT NULL,
        event_type TEXT NOT NULL,
        direction TEXT NOT NULL,
        strength_scale TEXT NOT NULL,
        dependency_group TEXT NOT NULL,
        observation_rule TEXT NOT NULL,
        missing_semantics TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS sig_lab_observations (
        observation_id TEXT PRIMARY KEY,
        signal_id TEXT NOT NULL REFERENCES sig_lab_definitions(signal_id),
        subject TEXT NOT NULL,
        event_id TEXT,
        fact_id TEXT,
        observed_at TEXT NOT NULL,
        as_of TEXT NOT NULL,
        value REAL,
        strength REAL NOT NULL,
        direction TEXT NOT NULL,
        dependency_group TEXT NOT NULL,
        status TEXT NOT NULL,
        source_refs TEXT NOT NULL,
        note TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS ix_slo_signal_time ON sig_lab_observations(signal_id, observed_at)",
    "CREATE INDEX IF NOT EXISTS ix_slo_event ON sig_lab_observations(event_id)",
    """CREATE TABLE IF NOT EXISTS sig_lab_outcomes (
        outcome_id TEXT PRIMARY KEY,
        event_id TEXT NOT NULL UNIQUE,
        outcome TEXT NOT NULL,
        outcome_time TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        source TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS sig_lab_evaluations (
        evaluation_id TEXT PRIMARY KEY,
        evaluation_key TEXT NOT NULL UNIQUE,
        signal_id TEXT NOT NULL,
        split_at TEXT NOT NULL,
        as_of TEXT NOT NULL,
        threshold REAL NOT NULL,
        base_rate REAL NOT NULL,
        on_rate REAL NOT NULL,
        off_rate REAL NOT NULL,
        lift REAL NOT NULL,
        wilson_lower REAL NOT NULL,
        n_train INTEGER NOT NULL,
        n_test INTEGER NOT NULL,
        oos_lift REAL NOT NULL,
        missing_rate REAL NOT NULL,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS sig_lab_decisions (
        decision_id TEXT PRIMARY KEY,
        signal_id TEXT NOT NULL,
        evaluation_id TEXT NOT NULL REFERENCES sig_lab_evaluations(evaluation_id),
        verdict TEXT NOT NULL,
        reasons TEXT NOT NULL,
        decided_at TEXT NOT NULL,
        UNIQUE(signal_id, evaluation_id)
    )""",
)


def ensure_schema(conn):
    if not isinstance(conn, sqlite3.Connection):
        raise SignalLabError("需要 sqlite3.Connection")
    for stmt in DDL:
        conn.execute(stmt)
    if not conn.in_transaction:
        conn.commit()


def define(conn, *, name, mechanism, event_type, direction, strength_scale,
           dependency_group, observation_rule, missing_semantics="UNKNOWN",
           created_at=None):
    """登记一个信号定义。同名同机制同依赖组视为同一信号，重复调用返回原行。"""
    ensure_schema(conn)
    for field, value in (("name", name), ("mechanism", mechanism),
                         ("event_type", event_type), ("dependency_group", dependency_group),
                         ("observation_rule", observation_rule)):
        if not isinstance(value, str) or not value.strip():
            raise SignalLabError(f"{field} 不能为空")
    if direction not in DIRECTIONS:
        raise SignalLabError(f"direction 只能是 {DIRECTIONS}")
    if missing_semantics not in ("MISSING", "NOT_APPLICABLE", "UNKNOWN"):
        raise SignalLabError("missing_semantics 必须是三态之一")
    key = "|".join([name, mechanism, event_type, direction, dependency_group])
    sid = new_id("slb", key)
    at = _utc(created_at, "created_at") if created_at else now_iso()
    row = conn.execute("SELECT * FROM sig_lab_definitions WHERE definition_key=?", (key,)).fetchone()
    if row:
        return dict(row)
    conn.execute(
        "INSERT INTO sig_lab_definitions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (sid, key, name, mechanism, event_type, direction, strength_scale,
         dependency_group, observation_rule, missing_semantics, at))
    conn.commit()
    return dict(conn.execute("SELECT * FROM sig_lab_definitions WHERE signal_id=?", (sid,)).fetchone())


def observe(conn, *, signal_id, subject, observed_at, as_of, status="OBSERVED",
            value=None, strength=0.0, direction=None, dependency_group=None,
            event_id=None, fact_id=None, source_refs=None, note=None):
    """写入一次观测。ID 由身份字段确定，重复导入不会翻倍。"""
    ensure_schema(conn)
    definition = conn.execute(
        "SELECT * FROM sig_lab_definitions WHERE signal_id=?", (signal_id,)).fetchone()
    if not definition:
        raise SignalLabError(f"未登记的信号 {signal_id!r}")
    if status not in STATUSES:
        raise SignalLabError(f"status 只能是 {STATUSES}")
    if not isinstance(subject, str) or not subject.strip():
        raise SignalLabError("subject 不能为空")
    at = _utc(observed_at, "observed_at")
    cutoff = _utc(as_of, "as_of")
    if cutoff < at:
        raise SignalLabError("as_of 早于 observed_at：不能用未来数据回填过去")
    if status == "OBSERVED":
        if value is None or not isinstance(value, (int, float)):
            raise SignalLabError("OBSERVED 必须有数值 value")
        if not -1.0 <= float(value) <= 1.0:
            raise SignalLabError("value 必须在 [-1, 1]")
    else:
        value = None
    strength = float(strength)
    if not 0.0 <= strength <= 1.0:
        raise SignalLabError("strength 必须在 [0, 1]")
    direction = direction or definition["direction"]
    if direction not in DIRECTIONS:
        raise SignalLabError(f"direction 只能是 {DIRECTIONS}")
    dependency_group = dependency_group or definition["dependency_group"]
    if not dependency_group:
        raise SignalLabError("dependency_group 不能为空")
    refs = _json(source_refs, "source_refs")
    oid = new_id("sob", signal_id, subject, event_id or "", fact_id or "", at, cutoff)
    existing = conn.execute(
        "SELECT * FROM sig_lab_observations WHERE observation_id=?", (oid,)).fetchone()
    if existing:
        return dict(existing)
    conn.execute(
        "INSERT INTO sig_lab_observations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (oid, signal_id, subject, event_id, fact_id, at, cutoff, value, strength,
         direction, dependency_group, status, refs, note))
    conn.commit()
    return dict(conn.execute(
        "SELECT * FROM sig_lab_observations WHERE observation_id=?", (oid,)).fetchone())


def record_outcome(conn, *, event_id, outcome, outcome_time, recorded_at, source):
    """结果只追加；同一事件重复登记返回原行，不覆盖。"""
    ensure_schema(conn)
    if not isinstance(event_id, str) or not event_id.strip():
        raise SignalLabError("event_id 不能为空")
    if outcome not in OUTCOMES:
        raise SignalLabError(f"outcome 只能是 {OUTCOMES}")
    if not isinstance(source, str) or not source.strip():
        raise SignalLabError("source 不能为空")
    happened = _utc(outcome_time, "outcome_time")
    recorded = _utc(recorded_at, "recorded_at")
    oid = new_id("sout", event_id)
    existing = conn.execute(
        "SELECT * FROM sig_lab_outcomes WHERE event_id=?", (event_id,)).fetchone()
    if existing:
        return dict(existing)
    conn.execute("INSERT INTO sig_lab_outcomes VALUES (?,?,?,?,?,?)",
                 (oid, event_id, outcome, happened, recorded, source))
    conn.commit()
    return dict(conn.execute(
        "SELECT * FROM sig_lab_outcomes WHERE outcome_id=?", (oid,)).fetchone())


def _wilson_lower(hits, n, z=1.96):
    if n == 0:
        return 0.0
    p = hits / n
    den = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(max(p * (1 - p) / n + z * z / (4 * n * n), 0.0))
    return max(0.0, (centre - margin) / den)


def _group(rows, threshold):
    on = [r for r in rows if ((r["value"] >= threshold) if r["direction"] == "POSITIVE"
                              else (r["value"] <= -threshold))]
    off = [r for r in rows if r not in on]
    on_hits = sum(1 for r in on if r["outcome"] == "HIT")
    off_hits = sum(1 for r in off if r["outcome"] == "HIT")
    on_rate = on_hits / len(on) if on else 0.0
    off_rate = off_hits / len(off) if off else 0.0
    base = (on_hits + off_hits) / len(rows) if rows else 0.0
    return {"n": len(rows), "on": len(on), "on_hits": on_hits,
            "on_rate": on_rate, "off_rate": off_rate, "base_rate": base,
            "lift": on_rate - base, "wilson_lower": _wilson_lower(on_hits, len(on))}


def evaluate(conn, *, signal_id, split_at, threshold=0.5, as_of=None):
    """历史有效性 + 样本外验证。观测时间晚于结果记录时间的一律排除，防未来信息泄漏。"""
    ensure_schema(conn)
    split = _utc(split_at, "split_at")
    cutoff = _utc(as_of, "as_of") if as_of else now_iso()
    if not 0.0 < float(threshold) <= 1.0:
        raise SignalLabError("threshold 必须在 (0, 1]")
    key = "|".join([signal_id, split, cutoff, str(float(threshold))])
    eid = new_id("sev", key)
    found = conn.execute(
        "SELECT * FROM sig_lab_evaluations WHERE evaluation_key=?", (key,)).fetchone()
    if found:
        return dict(found)
    rows = conn.execute(
        """SELECT o.observed_at, o.value, o.direction, u.outcome
             FROM sig_lab_observations o
             JOIN sig_lab_outcomes u ON u.event_id = o.event_id
            WHERE o.signal_id=? AND o.status='OBSERVED'
              AND o.as_of<=? AND o.observed_at<=?
              AND o.observed_at<=u.recorded_at AND u.outcome IN ('HIT','MISS')""",
        (signal_id, cutoff, cutoff)).fetchall()
    rows = [dict(r) for r in rows]
    train = _group([r for r in rows if r["observed_at"] < split], float(threshold))
    test = _group([r for r in rows if r["observed_at"] >= split], float(threshold))
    total = conn.execute(
        "SELECT COUNT(*) n, SUM(CASE WHEN status IN ('MISSING','UNKNOWN') THEN 1 ELSE 0 END) m "
        "FROM sig_lab_observations WHERE signal_id=? AND as_of<=?", (signal_id, cutoff)).fetchone()
    missing_rate = (total["m"] or 0) / total["n"] if total["n"] else 0.0
    conn.execute("INSERT INTO sig_lab_evaluations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        eid, key, signal_id, split, cutoff, float(threshold),
        train["base_rate"], train["on_rate"], train["off_rate"], train["lift"],
        train["wilson_lower"], train["n"], test["n"], test["lift"], missing_rate, now_iso()))
    conn.commit()
    return dict(conn.execute(
        "SELECT * FROM sig_lab_evaluations WHERE evaluation_id=?", (eid,)).fetchone())


def decide(conn, *, signal_id, evaluation_id, min_train=8, min_test=4,
           min_lift=0.10, max_missing=0.20):
    """按可解释门槛给出纳入/排除/样本不足，不把信号直接等同预测。"""
    ensure_schema(conn)
    ev = conn.execute(
        "SELECT * FROM sig_lab_evaluations WHERE evaluation_id=? AND signal_id=?",
        (evaluation_id, signal_id)).fetchone()
    if not ev:
        raise SignalLabError("evaluation_id 与 signal_id 不匹配")
    reasons = []
    if ev["missing_rate"] > max_missing:
        verdict = "EXCLUDE"
        reasons.append(f"缺失/未知率 {ev['missing_rate']:.2f} > {max_missing:.2f}")
    elif ev["n_train"] < min_train or ev["n_test"] < min_test:
        verdict = "NEED_MORE_DATA"
        reasons.append(f"样本不足 train={ev['n_train']} test={ev['n_test']}")
    elif ev["lift"] <= min_lift or ev["oos_lift"] <= 0:
        verdict = "EXCLUDE"
        reasons.append(f"历史提升 {ev['lift']:.2f} / 样本外提升 {ev['oos_lift']:.2f} 未过门槛")
    elif ev["wilson_lower"] <= 0:
        verdict = "NEED_MORE_DATA"
        reasons.append("Wilson 下界不为正，置信不足")
    else:
        verdict = "INCLUDE"
        reasons.append("历史与样本外同向为正，置信下界为正，缺失率可接受")
    did = new_id("sdec", signal_id, evaluation_id)
    found = conn.execute("SELECT * FROM sig_lab_decisions WHERE decision_id=?", (did,)).fetchone()
    if found:
        return dict(found)
    conn.execute("INSERT INTO sig_lab_decisions VALUES (?,?,?,?,?,?)",
                 (did, signal_id, evaluation_id, verdict, json.dumps(reasons, ensure_ascii=False), now_iso()))
    conn.commit()
    return dict(conn.execute("SELECT * FROM sig_lab_decisions WHERE decision_id=?", (did,)).fetchone())


def drift(conn, *, signal_id, split_at, as_of=None, threshold=0.25):
    """漂移监控：比较切点前后的有效观测占比，不自动改纳入结论。"""
    ensure_schema(conn)
    split = _utc(split_at, "split_at")
    cutoff = _utc(as_of, "as_of") if as_of else now_iso()
    rows = conn.execute(
        "SELECT observed_at, status FROM sig_lab_observations WHERE signal_id=? AND as_of<=?",
        (signal_id, cutoff)).fetchall()
    before = [r for r in rows if r["observed_at"] < split]
    after = [r for r in rows if r["observed_at"] >= split]
    rate = lambda rs: sum(1 for r in rs if r["status"] == "OBSERVED") / len(rs) if rs else 0.0
    b, a = rate(before), rate(after)
    delta = a - b
    if not before or not after:
        status = "NOT_EVALUABLE"
    else:
        status = "DRIFT_DETECTED" if abs(delta) > threshold else "STABLE"
    return {"before_n": len(before), "after_n": len(after), "before_rate": b,
            "after_rate": a, "delta": delta, "status": status,
            "note": ("切点一侧没有观测，不能判漂移" if status == "NOT_EVALUABLE"
                     else "按有效观测占比比较切点前后")}


def report(conn):
    ensure_schema(conn)
    out = {}
    for table in ("definitions", "observations", "outcomes", "evaluations", "decisions"):
        out[table + "_count"] = conn.execute(f"SELECT COUNT(*) FROM sig_lab_{table}").fetchone()[0]
    out["decisions_by_verdict"] = dict(conn.execute(
        "SELECT verdict, COUNT(*) FROM sig_lab_decisions GROUP BY verdict").fetchall())
    out["definitions"] = [dict(r) for r in conn.execute(
        "SELECT signal_id, name, dependency_group FROM sig_lab_definitions ORDER BY signal_id")]
    return out
