"""派生字段补算（FIO-PHASE-14 交付物可复现入口）。

## 干什么

从 `baseline_chain13.db` 拷一份 `chain14.db`，然后在**副本**上重算两类派生数据：

    1. 事实粒度标注（evidence.payload.fact_*）      —— LINE A
    2. 事件多源支持（events.independent_groups 等） —— LINE E 任务二
    3. 来源事实表（sources.credibility_tier 等）    —— LINE B（只回填已登记域名）

原库（`baseline_chain13.db`）只读：拷贝用 sqlite 在线备份 API，不用 `cp`，
因为 WAL 模式下冷拷贝会丢还没 checkpoint 的页（PHASE-13 踩过）。

## 为什么要有这个工具

交付报告里所有"49 个事件里 N 个多源"之类的数字，都必须能由一条命令复算出来。
把数字写进报告而不给复算路径，等于要求读者相信一次性的手工操作。所以：

    python tools/phase14/derived_backfill.py <baseline.db> <target.db>

## 它不是什么

不是 Schema 迁移，不是历史数据重写。它只写 payload 与 events 的三个派生列，
不增删表、不改主键、不动 claim_key。
"""

import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)


def copy_db(src, dst):
    """用 sqlite 在线备份 API 复制：源库可以带 WAL，不需要先 checkpoint。"""
    if os.path.abspath(src) == os.path.abspath(dst):
        raise ValueError("目标库不能是源库")
    if os.path.exists(dst):
        for ext in ("", "-wal", "-shm"):
            try:
                os.remove(dst + ext)
            except OSError:
                pass
    src_con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    dst_con = sqlite3.connect(dst)
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()
    return dst


def backfill_sources(store):
    """把已登记域名的发布方身份写进 sources 行（DEF-03）。"""
    import source_graph as sg
    n = ok = 0
    for row in store._conn.execute(                       # noqa: SLF001
            "SELECT source_id, domain FROM sources").fetchall():
        n += 1
        ident = sg.identity(row["domain"])
        if not ident.get("known"):
            continue
        store.upsert_source(
            row["domain"], name=ident["org"],
            credibility_tier=sg.tier_of(row["domain"]),
            payload={"publisher": ident["publisher"], "org": ident["org"],
                     "identity_status": ident["verification_status"],
                     "identity_basis": ident["verification_basis"],
                     "registry_version": ident["registry_version"]})
        ok += 1
    return {"sources": n, "known": ok}


def run(baseline, target):
    import event_support
    import fact_groups
    import intel_store

    copy_db(baseline, target)
    store = intel_store.open_store(target)
    try:
        claim_ids = [r[0] for r in store._conn.execute(   # noqa: SLF001
            "SELECT claim_id FROM claims ORDER BY claim_id").fetchall()]
        event_ids = [r[0] for r in store._conn.execute(   # noqa: SLF001
            "SELECT event_id FROM events ORDER BY event_id").fetchall()]

        stats = {}
        fg = fact_groups.write(store, claim_ids, stats)

        support = []
        for eid in event_ids:
            got = event_support.write(store, eid)
            support.append({"event_id": eid, "state": got["status"],
                            "groups": got["written_groups"],
                            "orgs": got["orgs"],
                            "union": got["orgs_union"],
                            "conflict": got["fact_conflict"],
                            "claims": got["claims"], "evidence": got["evidence"],
                            "basis": got["basis"]})

        src = backfill_sources(store)

        return {
            "baseline": baseline, "target": target,
            "claims": len(claim_ids), "events": len(event_ids),
            "fact_groups_stats": stats,
            "fact_errors": [x for x in fg if x.get("error")],
            "sources": src,
            "multi_source_events": [s for s in support if s["groups"] >= 2],
            "fact_conflict_events": [s for s in support if s["conflict"]],
            "status_counts": _counts(s["state"] for s in support),
        }
    finally:
        store.close()


def _counts(it):
    out = {}
    for k in it:
        out[k] = out.get(k, 0) + 1
    return out


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    got = run(argv[1], argv[2])
    print(json.dumps(got, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
