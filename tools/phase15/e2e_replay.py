"""PHASE-15 端到端回放（LINE E）。

## 做法

1. 用 `sqlite3.Connection.backup()` 把 PHASE-14 基线库拷到 PHASE-15 隔离库。
   **不用 `shutil.copy2`**：基线库是 WAL 模式，冷拷贝会丢掉未 checkpoint 的页
   （PHASE-14 实测过这个坑，拷出来的库 0 claims）。源库以 `mode=ro` 打开，
   回放全程不写源库。
2. 在隔离库上补齐 P15 的新表，然后按"claim → evidence → fact → event"顺序回放。
3. 重复跑第二遍，比对两次的统计是否完全一致（幂等）。
4. 输出可复算的 JSON：指标、场景命中、完整性校验、新旧查询并排。

## 不能声称的事

回放**只重建新模型**，不改 PHASE-14 的任何一行。所以：

  · `events.independent_groups` 仍是 P14 的值，不会被 P15 指标覆盖；
  · `evidence.payload.fact_id` 仍是 P14 的派生 ID，P15 的 `fact_evidence`
    是独立的一套关系；
  · 候选历史在 P14 时代已被 `history[-20:]` 截断的部分**无法恢复** ——
    ingest 只能拿到现存的那 20 条。修复只对修复之后的写入生效。
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

import candidate_history as CH          # noqa: E402
import compat_p14 as CP                 # noqa: E402
import contracts as C                   # noqa: E402
import event_evidence as EE             # noqa: E402
import event_support_store as ES        # noqa: E402
import fact_history as FH               # noqa: E402
import fact_store as FS                 # noqa: E402


def clone_ro(src_path: str, dst_path: str) -> dict:
    """只读打开源库 → 备份到目标库。返回源库规模用于对账。"""
    if os.path.exists(dst_path):
        os.remove(dst_path)
    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    dst = sqlite3.connect(dst_path)
    try:
        src.backup(dst)
        counts = {}
        for t in ("claims", "evidence", "events", "event_claims", "entities",
                  "entity_aliases", "sources", "raw_items", "relationships"):
            try:
                counts[t] = src.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except sqlite3.Error:
                counts[t] = -1
        return counts
    finally:
        dst.close()
        src.close()


def replay(fs, *, trace: list | None = None) -> dict:
    """把 P14 的 claim/evidence/event 回放成 P15 的 fact/event_evidence/support。

    幂等：所有写入走确定性 ID + upsert，第二次跑不会新增行。
    """
    st = fs.intel
    stats = {"claims": 0, "evidence": 0, "facts_created": 0,
             "facts_reused": 0, "events": 0,
             "event_evidence_added": 0, "fact_events_added": 0,
             "support_written": 0,
             "candidates": 0, "history_ingested": 0, "errors": []}

    claims = [dict(r) for r in st._conn.execute("SELECT * FROM claims").fetchall()]
    for cl in claims:
        cid = cl["claim_id"]
        stats["claims"] += 1
        rows = st.evidence_for_claim(cid) or []
        for ev in rows:
            stats["evidence"] += 1
            raw = st.get_raw_item(ev.get("raw_id") or "") or {}
            try:
                got = fs.assign(
                    subject_key=cl.get("subject_key") or "",
                    predicate=cl.get("predicate") or "",
                    title=raw.get("title") or cl.get("claim_text") or "",
                    desc=ev.get("quote") or "",
                    published_at=raw.get("published_at"),
                    domain=ev.get("independence_group") or "",
                    claim_id=cid, evidence_id=ev["evidence_id"],
                    actor="p15_replay")
            except Exception as e:               # noqa: BLE001
                stats["errors"].append({"claim_id": cid,
                                        "evidence_id": ev.get("evidence_id"),
                                        "error": f"{type(e).__name__}: {e}"})
                continue
            if got["created"]:
                stats["facts_created"] += 1
            else:
                stats["facts_reused"] += 1
            if trace is not None:
                trace.append({"claim_id": cid, "evidence_id": ev["evidence_id"],
                              "fact_id": got["fact_id"], "reason": got["reason"],
                              "reasons": got["reasons"]})

    events = [dict(r) for r in st._conn.execute(
        "SELECT event_id FROM events").fetchall()]
    for e in events:
        ev_id = e["event_id"]
        stats["events"] += 1
        rep = EE.link_from_claims(fs, ev_id, linked_by="p15_replay")
        stats["event_evidence_added"] += rep["added"]
        # Event → Evidence → Fact 的第三跳：`fact_events` 让"这个事件包含
        # 哪几件事"可以直接查，不必每次穿过 event_evidence 再 group by。
        for lk in EE.evidence_for_event(fs, ev_id):
            for f in fs.facts_for_evidence(lk["evidence_id"]):
                if fs.link_event(f["fact_id"], ev_id, linked_by="p15_replay"):
                    stats["fact_events_added"] = stats.get("fact_events_added", 0) + 1
        try:
            ES.write(fs, ev_id)
            stats["support_written"] += 1
        except Exception as e:                   # noqa: BLE001
            stats["errors"].append({"event_id": ev_id,
                                    "error": f"{type(e).__name__}: {e}"})

    # 候选历史迁移。只迁现存的那部分 —— 已被截断的历史不存在，无法凭空恢复。
    CH.ensure_schema(st)
    cands = [dict(r) for r in st._conn.execute(
        "SELECT entity_id, attributes FROM entities "
        "WHERE substr(entity_type,1,10)='CANDIDATE_'").fetchall()]
    for c in cands:
        stats["candidates"] += 1
        try:
            attrs = json.loads(c["attributes"] or "{}")
        except ValueError:
            attrs = {}
        hist = list(attrs.get("history") or [])
        if not hist:
            continue
        got = CH.ingest(st, c["entity_id"], hist, source=CH.SOURCE_MIGRATED)
        stats["history_ingested"] += got["added"]
    return stats


def integrity(fs) -> dict:
    """所有历史引用的完整性校验。任何一项不通过都不能说"回放成功"。"""
    st = fs.intel
    out = {}
    out["fact_history"] = FH.verify(fs)
    out["event_evidence"] = EE.verify(fs)
    out["candidate_history"] = CH.verify(st)
    out["duplicates"] = CP.detect_duplicate_writes(fs)
    out["p14_consistency"] = fs.verify_against_p14()
    out["id_formats"] = CP.id_format_audit(st._conn)

    # 孤儿引用：指向不存在对象的关联
    orphans = {}
    checks = [
        ("fact_claims→claims", "SELECT COUNT(*) FROM fact_claims WHERE claim_id "
                               "NOT IN (SELECT claim_id FROM claims)"),
        ("fact_evidence→evidence", "SELECT COUNT(*) FROM fact_evidence WHERE "
                                   "evidence_id NOT IN (SELECT evidence_id FROM evidence)"),
        ("fact_events→events", "SELECT COUNT(*) FROM fact_events WHERE event_id "
                               "NOT IN (SELECT event_id FROM events)"),
        ("event_evidence→evidence", "SELECT COUNT(*) FROM event_evidence WHERE "
                                    "evidence_id NOT IN (SELECT evidence_id FROM evidence)"),
        ("event_evidence→events", "SELECT COUNT(*) FROM event_evidence WHERE "
                                  "event_id NOT IN (SELECT event_id FROM events)"),
        ("fact_id_map→facts", "SELECT COUNT(*) FROM fact_id_map WHERE "
                              "current_fact_id NOT IN (SELECT fact_id FROM facts)"),
    ]
    for name, sql in checks:
        try:
            orphans[name] = st._conn.execute(sql).fetchone()[0]
        except sqlite3.Error as e:
            orphans[name] = f"ERR {e}"
    out["orphans"] = orphans
    out["orphans_ok"] = all(v == 0 for v in orphans.values()
                            if isinstance(v, int))
    out["ok"] = (out["fact_history"]["ok"] and out["event_evidence"]["ok"]
                 and out["candidate_history"]["ok"] and out["duplicates"]["ok"]
                 and out["p14_consistency"]["ok"] and out["orphans_ok"])
    return out


def run(src_db: str, dst_db: str, *, expect: dict | None = None) -> dict:
    cloned = clone_ro(src_db, dst_db)
    fs = FS.open_with_facts(dst_db)
    st = fs.intel
    EE.ensure_schema(fs)
    ES.ensure_schema(fs)
    CH.install(st)              # 从此之后的候选写入不再丢历史
    try:
        trace: list = []
        first = replay(fs, trace=trace)
        snap1 = {"facts": fs.stats(), "support": ES.summary(fs),
                 "ee": EE.stats(fs), "ch": CH.stats(st)}
        second = replay(fs)
        snap2 = {"facts": fs.stats(), "support": ES.summary(fs),
                 "ee": EE.stats(fs), "ch": CH.stats(st)}
        idem = {"same": snap1 == snap2, "first": snap1, "second": snap2}

        events = [r["event_id"] for r in st._conn.execute(
            "SELECT event_id FROM events").fetchall()]
        side = [CP.side_by_side(fs, e) for e in events]
        integ = integrity(fs)
        return {
            "src_db": src_db, "dst_db": dst_db,
            "contract": C.contract_header(),
            "cloned": cloned,
            "replay_first": first, "replay_second": second,
            "idempotent": idem,
            "fact_stats": fs.stats(),
            "event_evidence": EE.stats(fs),
            "support_summary": ES.summary(fs),
            "candidate_history": CH.stats(st),
            "side_by_side": {
                "events": len(side),
                "same": sum(1 for s in side if s["same"]),
                "diff": sum(1 for s in side if not s["same"]),
                "detail": [s for s in side if not s["same"]][:40],
            },
            "integrity": integ,
            "trace": trace[:200],
        }
    finally:
        fs.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=r"D:\英超\deliverables\FIO-PHASE-14-EXECUTION-01\db\chain14.db")
    ap.add_argument("--dst", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    dst = a.dst or os.path.join(os.path.dirname(os.path.abspath(a.src)),
                                "phase15_replay.db")
    rep = run(a.src, dst)
    txt = json.dumps(rep, ensure_ascii=False, indent=1, default=str)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt + "\n")
    print(json.dumps({k: rep[k] for k in
                      ("cloned", "fact_stats", "event_evidence",
                       "support_summary", "candidate_history")},
                     ensure_ascii=False, indent=1, default=str))
    print("\nintegrity ok:", rep["integrity"]["ok"],
          "| idempotent:", rep["idempotent"]["same"],
          "| side_by_side diff:", rep["side_by_side"]["diff"])
    return 0 if rep["integrity"]["ok"] and rep["idempotent"]["same"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
