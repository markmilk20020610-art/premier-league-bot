"""对账脚本（FIO-PHASE-03 T-P0-05 交付物）。

核对 state.json 的事件数与 intel_store 的 events 行数是否一致，
以及库内是否有重复 fingerprint。

用法：
    python tools/phase03/reconcile.py --state state.json --db data/phase03/prod_intel.db

只读：不修改 state.json、不修改数据库、不写任何文件（除非 --report 指定输出）。
"""

import argparse
import hashlib
import json
import os
import sqlite3
import sys


def _load_state(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _state_event_count(state):
    return len(state.get("events") or {})


def _db_event_count(db_path):
    if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
        return 0, [], []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        conn.row_factory = sqlite3.Row
        n = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        # 重复 fingerprint 检测：payload 里的 fingerprint 字段
        rows = conn.execute("SELECT event_id, payload FROM events").fetchall()
        seen = {}
        dupes = []
        for r in rows:
            try:
                fp = json.loads(r["payload"] or "{}").get("fingerprint") or ""
            except (TypeError, ValueError):
                fp = ""
            if fp:
                if fp in seen:
                    dupes.append((fp, seen[fp], r["event_id"]))
                else:
                    seen[fp] = r["event_id"]
        return n, dupes, []
    finally:
        conn.close()


def _db_alignment(db_path):
    """Event / Claim / Evidence 关联一致性（FIO-PHASE-03-CORRECTION-01 A3-7）。

    为什么单列一项：`state.json` 只记事件，不知道 Claim 存在。于是「Claim 挂在
    一个不存在的事件上」这种漂移在事件数对齐时完全看不出来——事件 10 条、
    Claim 10 条、对账 ALIGNED，但其中 3 条 Claim 的 event_id 谁也指不到。
    必须单独查三件事：

      orphan_claims        claims.event_id 在 events 表里找不到
      unlinked_claims      事件存在、但 event_claims 里没有这条 Claim
      dangling_event_claims 关联表里指向不存在 Claim 的行
      orphan_evidence      evidence.claim_id 指向不存在的 Claim

    全只读：`mode=ro` 打开，不建表、不写行。
    """
    out = {"orphan_claims": 0, "unlinked_claims": 0,
           "dangling_event_claims": 0, "orphan_evidence": 0, "samples": []}
    if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
        return out
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        conn.row_factory = sqlite3.Row
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "claims" not in tables or "events" not in tables:
            return out

        orphan = conn.execute(
            "SELECT c.claim_id, c.event_id FROM claims c "
            "LEFT JOIN events e ON e.event_id=c.event_id "
            "WHERE c.event_id<>'' AND e.event_id IS NULL").fetchall()
        out["orphan_claims"] = len(orphan)
        out["samples"] += [{"kind": "ORPHAN_CLAIM", "claim_id": r[0], "event_id": r[1]}
                           for r in orphan[:5]]

        if "event_claims" in tables:
            unlinked = conn.execute(
                "SELECT c.claim_id, c.event_id FROM claims c "
                "JOIN events e ON e.event_id=c.event_id "
                "LEFT JOIN event_claims ec ON ec.claim_id=c.claim_id AND ec.event_id=c.event_id "
                "WHERE c.event_id<>'' AND ec.claim_id IS NULL").fetchall()
            out["unlinked_claims"] = len(unlinked)
            out["samples"] += [{"kind": "UNLINKED_CLAIM", "claim_id": r[0], "event_id": r[1]}
                               for r in unlinked[:5]]

            dangling = conn.execute(
                "SELECT ec.event_id, ec.claim_id FROM event_claims ec "
                "LEFT JOIN claims c ON c.claim_id=ec.claim_id "
                "WHERE c.claim_id IS NULL").fetchall()
            out["dangling_event_claims"] = len(dangling)
            out["samples"] += [{"kind": "DANGLING_EVENT_CLAIM",
                                "event_id": r[0], "claim_id": r[1]} for r in dangling[:5]]

        if "evidence" in tables:
            bad_evd = conn.execute(
                "SELECT v.evidence_id, v.claim_id FROM evidence v "
                "LEFT JOIN claims c ON c.claim_id=v.claim_id "
                "WHERE c.claim_id IS NULL").fetchall()
            out["orphan_evidence"] = len(bad_evd)
            out["samples"] += [{"kind": "ORPHAN_EVIDENCE", "evidence_id": r[0],
                                "claim_id": r[1]} for r in bad_evd[:5]]
        return out
    finally:
        conn.close()


def reconcile(state_path, db_path):
    state = _load_state(state_path)
    st_count = _state_event_count(state)
    db_count, dupes, _ = _db_event_count(db_path)
    align = _db_alignment(db_path)

    misaligned = (align["orphan_claims"] + align["unlinked_claims"]
                  + align["dangling_event_claims"] + align["orphan_evidence"])

    result = {
        "state_events": st_count,
        "db_events": db_count,
        "diff": db_count - st_count,
        "duplicate_fingerprints": len(dupes),
        "dupes_detail": dupes,
        "claim_event_alignment": align,
        "claim_event_misaligned": misaligned,
        "conclusion": "",
    }

    # 结论：state 是唯一真相，库是镜像。库可以 <= state（部分事件未写库是
    # 允许的降级），但库 > state 意味着「库里有、state 没有」的幽灵记录。
    # 关联漂移优先级最高：事件数对齐时它依然可能整片错挂。
    if dupes:
        result["conclusion"] = "DUPLICATE_FINGERPRINT_FOUND"
    elif misaligned:
        result["conclusion"] = "CLAIM_EVENT_MISALIGNED"
    elif db_count > st_count:
        result["conclusion"] = "ORPHAN_EVENTS_IN_DB"
    elif db_count == st_count:
        result["conclusion"] = "ALIGNED"
    elif db_count < st_count:
        result["conclusion"] = "DB_BEHIND_STATE"
    else:
        result["conclusion"] = "UNKNOWN"
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="state.json 与 intel_store 事件对账")
    ap.add_argument("--state", required=True, help="state.json 路径")
    ap.add_argument("--db", required=True, help="intel_store SQLite 路径")
    ap.add_argument("--report", default="", help="可选：把 JSON 结果写到该文件")
    args = ap.parse_args(argv)

    result = reconcile(args.state, args.db)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)

    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(text + "\n")

    # 退出码：0 = 对齐；1 = 发现问题（重复指纹 / 关联漂移 / 幽灵事件）
    if result["conclusion"] in ("DUPLICATE_FINGERPRINT_FOUND",
                                "CLAIM_EVENT_MISALIGNED",
                                "ORPHAN_EVENTS_IN_DB"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
