"""分层指标（FIO-PHASE-14 报告用数字的唯一来源）。

## 为什么要单独一个工具

报告里必须把三层数字**分开**写，不能混：

    claim 层   一条事实主张被几家独立发布方支持
    event 层   一个事件被几家独立发布方报道（跨事实取单事实最大值）
    来源层     域名数 / 发布方(org)数 / 已核验数

以前（PHASE-13）这三个数字混着用，于是"6 家媒体报道"既能被读成
"6 个域名"，也能被读成"6 条独立证实"。本工具把它们固定成互不替代的字段。

用法：
    python tools/phase14/layer_metrics.py <db> [out.json]
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import event_support                                  # noqa: E402
import intel_store                                    # noqa: E402
import source_graph                                   # noqa: E402


def claim_layer(store):
    import fact_groups
    claims = [r[0] for r in store._conn.execute(      # noqa: SLF001
        "SELECT claim_id FROM claims ORDER BY claim_id").fetchall()]
    out = {"claims": len(claims), "claims_with_evidence": 0, "facts": 0,
           "split_claims": 0, "multi_source_claims": 0, "claims": len(claims),
           "detail": []}
    for cid in claims:
        got = fact_groups.compute(store, cid)
        groups = got["groups"]
        if not groups:
            continue
        out["claims_with_evidence"] += 1
        out["facts"] += len(groups)
        if len(groups) > 1:
            out["split_claims"] += 1
        best = {"orgs": []}
        for g in groups:
            members = []
            for m in g["members"]:
                members.append({
                    "evidence_id": m["evidence_id"],
                    "domain": m.get("domain") or "",
                    "published_at": m.get("published_at") or "",
                })
            unit = source_graph.independence_units(members)
            orgs = sorted({u["org"] for u in unit["units"] if u["org"]})
            if len(orgs) > len(best["orgs"]):
                best = {"orgs": orgs, "fact_id": g["fact_id"],
                        "size": len(g["members"])}
        multi = len(best["orgs"]) >= 2
        if multi:
            out["multi_source_claims"] += 1
        out["detail"].append({
            "claim_id": cid, "facts": len(groups),
            "fact_ids": [g["fact_id"] for g in groups],
            "best_orgs": best["orgs"], "best_fact_id": best.get("fact_id"),
            "best_fact_size": best.get("size"),
            "multi_source": multi,
        })
    out["claim_multi_rate"] = (round(out["multi_source_claims"]
                                     / max(1, out["claims_with_evidence"]), 4))
    return out


def event_layer(store):
    rows = [dict(r) for r in store._conn.execute(  # noqa: SLF001
        "SELECT event_id, evidence_status, independent_groups FROM events "
        "ORDER BY event_id").fetchall()]
    out = {"events": len(rows), "multi_source": 0, "single_source": 0,
           "official": 0, "union_inflation": 0, "detail": []}
    for r in rows:
        got = event_support.compute(store, r["event_id"])
        st = r["evidence_status"]
        if st == event_support.EVIDENCE_OFFICIAL:
            out["official"] += 1
        elif st == event_support.EVIDENCE_MULTI:
            out["multi_source"] += 1
        else:
            out["single_source"] += 1
        # 相加出来的"多源"（不同事实各一家）——只做诊断，不参与判定
        if len(got["orgs_union"]) >= 2 and len(got["orgs"]) < 2:
            out["union_inflation"] += 1
        out["detail"].append({
            "event_id": r["event_id"], "status": st,
            "groups": r["independent_groups"], "orgs": got["orgs"],
            "orgs_union": got["orgs_union"], "fact_conflict": got["fact_conflict"],
            "claims": got["claims"], "evidence": got["evidence"],
        })
    out["event_multi_rate"] = round(out["multi_source"] / max(1, len(rows)), 4)
    return out


def source_layer(store):
    rows = [dict(r) for r in store._conn.execute(  # noqa: SLF001
        "SELECT source_id, domain, name, credibility_tier, payload FROM sources "
        "ORDER BY domain").fetchall()]
    orgs, known, tiers = set(), 0, {}
    detail = []
    for r in rows:
        ident = source_graph.identity(r["domain"])
        if ident["known"]:
            known += 1
            orgs.add(ident["org"])
        tiers[r["credibility_tier"] or "UNKNOWN"] = \
            tiers.get(r["credibility_tier"] or "UNKNOWN", 0) + 1
        detail.append({"domain": r["domain"], "tier": r["credibility_tier"],
                       "name": r["name"], "known": ident["known"],
                       "org": ident["org"], "role": ident["role"],
                       "verification_status": ident["verification_status"],
                       "reason": ident["reason"]})
    return {"domains": len(rows), "known_domains": known,
            "unknown_domains": len(rows) - known, "orgs": sorted(orgs),
            "org_count": len(orgs), "tier_counts": tiers, "detail": detail}


def build(db):
    store = intel_store.open_store(db)
    try:
        return {"db": db,
                "claim_layer": claim_layer(store),
                "event_layer": event_layer(store),
                "source_layer": source_layer(store),
                "versions": {"grain": "p14-grain-1",
                             "support": event_support.SUPPORT_VERSION,
                             "registry": source_graph.REGISTRY_VERSION}}
    finally:
        store.close()


def summary(metrics):
    c, e, s = metrics["claim_layer"], metrics["event_layer"], metrics["source_layer"]
    lines = [
        f"claims={c['claims']} (有证据 {c['claims_with_evidence']}) "
        f"facts={c['facts']} 拆分claim={c['split_claims']} "
        f"claim层多源={c['multi_source_claims']} ({c['claim_multi_rate']:.2%})",
        f"events={e['events']} 多源={e['multi_source']} 单源={e['single_source']} "
        f"官方={e['official']} 相加虚高={e['union_inflation']} "
        f"({e['event_multi_rate']:.2%})",
        f"domains={s['domains']} 已核验={s['known_domains']} "
        f"未核验={s['unknown_domains']} 发布方={s['org_count']} {s['orgs']}",
        f"tier={s['tier_counts']}",
    ]
    return "\n".join(lines)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    m = build(argv[1])
    print(summary(m))
    if len(argv) > 2:
        with open(argv[2], "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        print(f"\nwritten {argv[2]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
