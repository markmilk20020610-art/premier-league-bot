"""PHASE-13 指标采集：只读一个重放库，输出可核对的结构化指标。

## 为什么单独一个文件

报告里的每个数字都必须能从这里复算。凡是「报告说 X，库里有 Y」的分歧，
以本文件为准——它只做 SELECT，不写库、不改状态。

采集内容（对应任务书 LINE E 的对照表 + LINE B/D 的验收指标）：

    counts              各表行数
    claims              条数 / 去重后主体数 / 主体键污染
    evidence            条数 / 时间依据 / tier
    clusters            条数 / 类型分布 / 多域名组 / 被折叠的组
    subjects            事件主体状态分布 / 无主体比例
    relationships       条数 / 证据引用完整性
    candidates          条数 / 状态分布
    articles_per_claim  每条 claim 被几篇报道支撑（聚簇效果的直接体现）

用法:
    python tools/phase13/phase13_metrics.py --db <chain.db> [--out m.json]
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)


def collect(db_path):
    import claims as claims_mod
    import intel_store as S

    store = S.open_store(db_path)
    out = {"db": db_path.replace("\\", "/")}
    try:
        def q(sql, args=()):
            return [dict(r) for r in store._conn.execute(sql, args).fetchall()]

        def q1(sql, args=()):
            return store._conn.execute(sql, args).fetchone()[0]

        out["counts"] = {
            "sources": q1("SELECT COUNT(*) FROM sources"),
            "raw_items": q1("SELECT COUNT(*) FROM raw_items"),
            "claims": q1("SELECT COUNT(*) FROM claims"),
            "evidence": q1("SELECT COUNT(*) FROM evidence"),
            "entities_formal": q1(
                "SELECT COUNT(*) FROM entities "
                "WHERE entity_type NOT LIKE 'CANDIDATE_%'"),
            "entities_candidate": q1(
                "SELECT COUNT(*) FROM entities "
                "WHERE entity_type LIKE 'CANDIDATE_%'"),
            "clusters": q1("SELECT COUNT(*) FROM clusters"),
            "relationships": q1("SELECT COUNT(*) FROM relationships"),
            "events": q1("SELECT COUNT(*) FROM events"),
        }

        # ---- Claim 主体键 ----
        rows = q("SELECT claim_id, claim_key, subject_key, claim_text, "
                 "claim_status FROM claims")
        stale, junk, subjects = [], [], {}
        for r in rows:
            recomputed = claims_mod.subject_key(r["claim_text"] or "")
            if recomputed != r["subject_key"]:
                stale.append({"claim_id": r["claim_id"],
                              "stored": r["subject_key"],
                              "recomputed": recomputed})
            sk = r["subject_key"] or ""
            prefix = sk.split(":", 1)[0] if ":" in sk else "club"
            subjects[prefix] = subjects.get(prefix, 0) + 1
            if prefix == "p":
                first = sk[2:].split("-")[0]
                if first in claims_mod._KEY_NOISE or first in claims_mod._CLUB_SUFFIX:
                    junk.append({"claim_id": r["claim_id"], "subject_key": sk})
        out["claims"] = {
            "total": len(rows),
            "distinct_subjects": len({r["subject_key"] for r in rows}),
            "by_prefix": subjects,
            "stored_keys_stale": len(stale),
            "stale_sample": stale[:10],
            "person_key_junk": len(junk),
            "person_key_junk_sample": junk[:10],
            # 污染率的分母是**人物键**，不是全部 claim——
            # 用全部 claim 当分母会把污染率稀释掉（PHASE-12 的 8/31 就是这么算的）
            "person_keys": subjects.get("p", 0),
            "person_key_junk_rate": (round(len(junk) / subjects["p"], 4)
                                     if subjects.get("p") else 0.0),
        }

        # ---- 每条 claim 有几篇报道支撑（聚簇效果）----
        per = q("SELECT claim_id, COUNT(*) n, "
                "COUNT(DISTINCT independence_group) g FROM evidence "
                "GROUP BY claim_id ORDER BY n DESC")
        out["articles_per_claim"] = {
            "claims_with_evidence": len(per),
            "multi_evidence_claims": sum(1 for r in per if r["n"] > 1),
            "multi_domain_claims": sum(1 for r in per if r["g"] > 1),
            "max_evidence": per[0]["n"] if per else 0,
            "top": per[:8],
        }

        # ---- 聚簇 ----
        # 命名按实际口径写清楚，不要留 ``multi_domain_groups`` 这种
        # 「名字说的是域名、算的是成员数」的键：本批第一版就踩过，
        # 报告里差点把「1 个多成员组」读成「1 个多域名组」。
        cl = q("SELECT cluster_type, trusted, COUNT(*) n FROM clusters "
               "GROUP BY cluster_type, trusted")
        out["clusters"] = {
            "total": q1("SELECT COUNT(*) FROM clusters"),
            "by_type": {f"{r['cluster_type']}|trusted={r['trusted']}": r["n"]
                        for r in cl},
            # 折进一个组的证据 >1 条（同发布方多篇 / 通稿多家采用 / 转载链）
            "folded_clusters": q1(
                "SELECT COUNT(*) FROM clusters WHERE member_count>1"),
            # 组内覆盖 ≥2 个域名（真·多来源）
            "multi_domain_clusters": q1(
                "SELECT COUNT(*) FROM clusters "
                "WHERE json_array_length(domains) >= 2"),
            "claims_with_cluster": q1(
                "SELECT COUNT(DISTINCT claim_id) FROM clusters"),
            "claims_multi_group": q1(
                "SELECT COUNT(*) FROM (SELECT claim_id FROM clusters "
                "GROUP BY claim_id HAVING COUNT(*)>1)"),
            # 一条主张下的组覆盖 ≥2 个域名 = 这条主张真的有多来源
            "claims_multi_domain": q1(
                "SELECT COUNT(*) FROM (SELECT claim_id FROM clusters "
                "WHERE json_array_length(domains) >= 1 "
                "GROUP BY claim_id "
                "HAVING COUNT(DISTINCT json_extract(domains,'$[0]')) >= 2)"),
        }

        # ---- 事件主体 ----
        ev = q("SELECT event_id, "
               "json_extract(payload,'$.subject_status') AS st, "
               "json_extract(payload,'$.subject_surface') AS surf, "
               "json_extract(payload,'$.subject_entity_id') AS eid "
               "FROM events")
        by_status = {}
        for r in ev:
            by_status[r["st"] or "UNDECLARED"] = \
                by_status.get(r["st"] or "UNDECLARED", 0) + 1
        out["subjects"] = {
            "events": len(ev),
            "by_status": by_status,
            "with_subject": sum(1 for r in ev if r["surf"]),
            "mounted_formal": q1(
                "SELECT COUNT(*) FROM event_entities WHERE role='SUBJECT'"),
            "no_subject_events": sum(1 for r in ev if not r["surf"]),
            "no_subject_rate": (round(sum(1 for r in ev if not r["surf"])
                                      / len(ev), 4) if ev else 0.0),
            "roles": {r["role"] or "(empty)": r["n"] for r in q(
                "SELECT role, COUNT(*) n FROM event_entities GROUP BY role")},
        }

        # ---- 证据时间 ----
        out["evidence_time"] = {
            "total": q1("SELECT COUNT(*) FROM evidence"),
            "published": q1("SELECT COUNT(*) FROM evidence WHERE "
                            "json_extract(payload,'$.time_basis')="
                            "'SOURCE_PUBLICATION_TIME'"),
            "fallback": q1("SELECT COUNT(*) FROM evidence WHERE "
                           "json_extract(payload,'$.time_basis')="
                           "'OBSERVED_FALLBACK'"),
        }

        # ---- 关系 ----
        rel = q("SELECT r.relationship_id, r.predicate, r.confidence, "
                "r.verification_status, r.evidence_refs, r.valid_from, "
                "s.canonical_name subj, s.entity_type st, "
                "o.canonical_name obj, o.entity_type ot "
                "FROM relationships r JOIN entities s ON s.entity_id=r.subject_id "
                "JOIN entities o ON o.entity_id=r.object_id")
        out["relationships"] = {
            "total": len(rel),
            "rows": [{"predicate": r["predicate"], "subject": r["subj"],
                      "object": r["obj"],
                      "confidence": r["confidence"],
                      "verification": r["verification_status"],
                      "valid_from": r["valid_from"],
                      "time_basis": (json.loads(r["evidence_refs"] or "[]")
                                     or [{}])[0].get("time_basis", "")}
                     for r in rel],
        }

        out["candidates"] = {
            "total": q1("SELECT COUNT(*) FROM entities WHERE "
                        "entity_type LIKE 'CANDIDATE_%'"),
            "by_status": {r["verification_status"]: r["n"] for r in q(
                "SELECT verification_status, COUNT(*) n FROM entities "
                "WHERE entity_type LIKE 'CANDIDATE_%' GROUP BY 1")},
        }
    finally:
        store.close()
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    m = collect(a.db)
    text = json.dumps(m, ensure_ascii=False, indent=1)
    if a.out:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print(text[:3000])
