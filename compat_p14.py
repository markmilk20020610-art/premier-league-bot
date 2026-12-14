"""PHASE-14 → PHASE-15 兼容适配层（LINE D / 要求 8、9、10）。

## 为什么需要兼容层

P14 的事实粒度是 `evidence.payload.fact_id` 派生标注，P15 把它变成 `facts` 表。
两者并存期间必须回答三个问题，否则迟早会写出两份互相矛盾的数据：

  1. 旧查询怎么继续用？（不能要求调用方同时改）
  2. 新查询与旧查询结果不一致时，谁对？
  3. 有没有同一条数据被两条路径各写一次？

本模块**不决定谁对**，只把差异摆出来。`unified_fact_view` 返回两边结果与
`consistent` 标志；`detect_duplicate_writes` 列出所有疑似重复写入。
判定与处置留给调用方 —— 让适配层悄悄挑一边，是把分歧藏起来。
"""

from __future__ import annotations

import json

import contracts as C


def _payload(ev_row) -> dict:
    p = (ev_row or {}).get("payload") if isinstance(ev_row, dict) else None
    if isinstance(p, dict):
        return p
    if not p:
        return {}
    try:
        got = json.loads(p)
        return got if isinstance(got, dict) else {}
    except (TypeError, ValueError):
        return {}


# ---------------------------------------------------------------------------
# 单条证据的统一视图
# ---------------------------------------------------------------------------

def unified_fact_view(fs, evidence_id: str) -> dict:
    """一条证据在 P14 与 P15 两套口径下的归属。

    返回：
        p14_fact_id   P14 写在 evidence.payload 里的派生 ID（可能为空）
        p15_facts     P15 `fact_evidence` 里的实际关联（可能多条）
        consistent    两边是否指向同一批事实（P14 一个 ID 对应 P15 一个 fact）
        note          不一致时的可读说明
    """
    ev = fs.conn.execute("SELECT * FROM evidence WHERE evidence_id=?",
                         (evidence_id,)).fetchone()
    if not ev:
        return {"evidence_id": evidence_id, "exists": False,
                "p14_fact_id": "", "p15_facts": [], "consistent": False,
                "note": "证据不存在"}
    p14 = _payload(dict(ev)).get("fact_id") or ""
    p15 = [dict(r) for r in fs.conn.execute(
        "SELECT * FROM fact_evidence WHERE evidence_id=? ORDER BY linked_at",
        (evidence_id,)).fetchall()]
    consistent, note = True, ""
    # 顺序重要：一证多事先判。若先判"p15 有、p14 无"，一证多事会被
    # 当成正常的新写入路径放过 —— 而它恰恰是最需要人工确认的形态。
    if len(p15) > 1:
        consistent, note = False, (
            f"P15 关联了 {len(p15)} 个事实（一证多事，需人工确认是否重复计数）")
    elif p14 and not p15:
        consistent, note = False, "P14 有派生事实但 P15 未建立关联"
    elif p15 and not p14:
        consistent, note = True, "P15 已建关联，P14 派生字段为空（新写入路径）"
    return {"evidence_id": evidence_id, "exists": True, "p14_fact_id": p14,
            "p15_facts": [r["fact_id"] for r in p15], "consistent": consistent,
            "note": note,
            "p14_format": C.id_format(p14) if p14 else ""}


# ---------------------------------------------------------------------------
# Event 层：旧查询 / 新查询 / 并存
# ---------------------------------------------------------------------------

def legacy_query(store, event_id: str) -> dict:
    """P14 口径：event → claim → evidence，事实分组现场重算。

    直接复用 P14 的 `event_support.compute`，保证"旧查询"真的是旧逻辑，
    而不是我重新实现一遍然后声称它等价。
    """
    import event_support as p14
    # P14 的 compute 需要 intel_store（有 claims_for_event）；本层常被传入
    # FactStore 包装。这里解包一次，而不是要求调用方记住传哪个。
    target = getattr(store, "intel", store)
    try:
        got = p14.compute(target, event_id)
    except Exception as e:                    # noqa: BLE001
        return {"event_id": event_id, "error": f"{type(e).__name__}: {e}",
                "claims": 0, "evidence": 0, "facts": 0, "org_count": 0,
                "orgs": [], "orgs_union": [], "status": "", "basis": []}
    return {"event_id": event_id,
            "claims": got.get("claims", 0),
            "evidence": got.get("evidence", 0),
            "facts": len(got.get("facts") or []),
            "org_count": got.get("org_count", 0),
            "orgs": got.get("orgs") or [],
            "orgs_union": got.get("orgs_union") or [],
            "status": got.get("status") or "",
            "basis": got.get("basis") or []}


def new_query(fs, event_id: str) -> dict:
    """P15 口径：event_evidence 直连 + fact_evidence，五个指标分开。"""
    import event_support_store as ES
    m = ES.compute(fs, event_id)
    return m.as_dict()


def side_by_side(fs, event_id: str, *, write: bool = False) -> dict:
    """两套口径并排。`write=True` 时顺便把新指标落表。"""
    import event_support_store as ES
    old = legacy_query(fs, event_id)
    new = new_query(fs, event_id)
    if write:
        ES.write(fs, event_id)
    diff = {}
    if "error" not in old:
        if old["org_count"] != new["event_publishers"]:
            diff["publishers"] = {"p14": old["org_count"],
                                  "p15": new["event_publishers"]}
        if old["evidence"] != new["evidence_count"]:
            diff["evidence"] = {"p14": old["evidence"],
                                "p15": new["evidence_count"]}
        if old["facts"] != new["fact_count"]:
            diff["facts"] = {"p14": old["facts"], "p15": new["fact_count"]}
    return {"event_id": event_id, "legacy": old, "modern": new,
            "diff": diff, "same": not diff}


# ---------------------------------------------------------------------------
# 重复写入检测
# ---------------------------------------------------------------------------

def detect_duplicate_writes(fs, *, limit: int = 50) -> dict:
    """找出"同一条数据被两条路径各写一次"的痕迹。

    检查项与判定依据：

    A. `facts` 里同一 scope 下 `canon_text` 相同但有多个 ACTIVE 行
       → 分区不稳定。同一个内容被算成两个事实，多源统计会翻倍。
    B. 同一 evidence 在 P14 与 P15 各有一个 fact，且两者不互相对应
       → 新旧路径各写一次。
    C. `event_evidence` 同一 (event, evidence) 有多条 ACTIVE
       → 部分唯一索引应当挡住；若出现说明索引丢了。
    D. `fact_evidence` 同一 evidence 挂到多个"canon_text 相同"的 fact
       → 与 A 同源，但会直接让该证据被重复计数。
    """
    conn = fs.conn
    problems = []

    rows = conn.execute(
        "SELECT subject_key, predicate, canon_text, COUNT(*) n, "
        "GROUP_CONCAT(fact_id) fids FROM facts WHERE status='ACTIVE' "
        "GROUP BY subject_key, predicate, canon_text HAVING n>1 "
        f"LIMIT {int(limit)}").fetchall()
    for r in rows:
        problems.append({"kind": "DUPLICATE_FACT_BY_TEXT",
                         "scope": f"{r['subject_key']}#{r['predicate']}",
                         "facts": (r["fids"] or "").split(","),
                         "detail": f"同内容 {r['n']} 个 ACTIVE 事实"})

    try:
        idx = {r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='event_evidence'").fetchall()}
        if "ux_ee_active" not in idx:
            problems.append({"kind": "MISSING_UNIQUE_INDEX",
                             "scope": "event_evidence",
                             "detail": "缺 ux_ee_active，同 (event,evidence) 可能重复"})
    except Exception:                        # noqa: BLE001
        pass

    rows2 = conn.execute(
        "SELECT event_id, evidence_id, COUNT(*) n FROM event_evidence "
        "WHERE status='ACTIVE' GROUP BY event_id, evidence_id HAVING n>1 "
        f"LIMIT {int(limit)}").fetchall()
    for r in rows2:
        problems.append({"kind": "DUPLICATE_EVENT_EVIDENCE",
                         "scope": f"{r['event_id']}×{r['evidence_id']}",
                         "detail": f"{r['n']} 条 ACTIVE 关联"})

    rows3 = conn.execute(
        "SELECT fe.evidence_id, COUNT(DISTINCT fe.fact_id) n, "
        "GROUP_CONCAT(DISTINCT fe.fact_id) fids FROM fact_evidence fe "
        "GROUP BY fe.evidence_id HAVING n>1 "
        f"LIMIT {int(limit)}").fetchall()
    for r in rows3:
        # 一证多事是模型允许的；只有这些事实内容相同才算重复
        fids = (r["fids"] or "").split(",")
        texts = set()
        for fid in fids:
            got = conn.execute("SELECT canon_text FROM facts WHERE fact_id=?",
                               (fid,)).fetchone()
            if got:
                texts.add(got["canon_text"])
        if len(texts) == 1 and len(fids) > 1:
            problems.append({"kind": "EVIDENCE_COUNTED_TWICE",
                             "scope": r["evidence_id"], "facts": fids,
                             "detail": "同一条证据挂在内容相同的多个事实上"})

    evds = conn.execute(
        "SELECT evidence_id, payload FROM evidence LIMIT 500").fetchall()
    inconsistent = 0
    for e in evds:
        view = unified_fact_view(fs, e["evidence_id"])
        if view["exists"] and not view["consistent"]:
            inconsistent += 1
            if len(problems) < 200:
                problems.append({"kind": "P14_P15_DIVERGED",
                                 "scope": e["evidence_id"],
                                 "detail": view["note"]})
    return {"ok": not problems, "checked_evidence": len(evds),
            "inconsistent": inconsistent, "problems": problems}


# ---------------------------------------------------------------------------
# ID 格式存量审计
# ---------------------------------------------------------------------------

def id_format_audit(conn) -> dict:
    """统计各表主键的格式偏差。

    实测 `events.event_id` 49/49 是 11 位（回放工具绕过了 `_id()`），
    这类存量不会因为"新规范上线"而自动消失，必须能报出来。
    """
    targets = [("claims", "claim_id"), ("evidence", "evidence_id"),
               ("events", "event_id"), ("entities", "entity_id"),
               ("sources", "domain"), ("raw_items", "raw_id"),
               ("facts", "fact_id"), ("candidate_history", "record_id")]
    out = {}
    for table, col in targets:
        try:
            vals = [r[0] for r in conn.execute(
                f"SELECT {col} FROM {table} LIMIT 2000").fetchall()]
        except Exception:                    # noqa: BLE001
            continue
        if not vals:
            continue
        if table == "sources":
            out[table] = {"total": len(vals), "note": "domain 非 ID 格式，跳过"}
            continue
        fmt = {}
        for v in vals:
            k = C.id_format(str(v))
            fmt[k] = fmt.get(k, 0) + 1
        out[table] = {"total": len(vals), **fmt}
    return out


def legacy_id_samples(conn, table: str, col: str, limit: int = 5) -> list[str]:
    try:
        vals = [r[0] for r in conn.execute(
            f"SELECT {col} FROM {table} LIMIT 2000").fetchall()]
    except Exception:                        # noqa: BLE001
        return []
    return [v for v in vals if C.id_format(str(v)) == "LEGACY"][:limit]
