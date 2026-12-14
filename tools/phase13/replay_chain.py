"""真实来源 → Relationship 端到端链路（FIO-PHASE-13 LINE J）。

## 链路

    replay.db（真实 URL + 正文 + 源站时间）
        ↓  Bridge.record_scan      事件 / RawItem / Source
        ↓  Bridge.record_claims    Claim / Evidence（含时间语义）/ Entity
        ↓  entities.derive_relationships   Relationship
        ↓  CandidateLedger         未识别写法留候选

## 为什么必须走 Bridge 而不是自己拼 SQL

只读验收里最容易犯的错是「用一套脚本拼出漂亮结果，然后宣称业务链路可用」。
本模块的所有写入都经过生产的 `IntelBridge`，证据准入、独立性分级、
关系端点校验、时间语义全部是线上那套代码。重放层只负责喂数据与统计，
一旦结果难看，说明业务链路本身难看——这正是重放的意义。

## 开关

四项 `FIO_INTEL_*` 只在**本进程**内以环境变量打开，且库是独立临时库；
不写配置文件、不动持久化环境。进程结束即失效。
"""

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

FLAG_KEYS = ("FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
             "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_SIGNALS_ENABLED",
             "FIO_INTEL_CANDIDATES_ENABLED")


def _enable_flags(candidates=True):
    for k in FLAG_KEYS:
        os.environ[k] = "1"
    os.environ["FIO_INTEL_CANDIDATES_ENABLED"] = "1" if candidates else "0"
    os.environ["FIO_INTEL_TRACE_ENABLED"] = "0"


def _disable_flags():
    for k in FLAG_KEYS:
        os.environ.pop(k, None)
    os.environ.pop("FIO_INTEL_TRACE_ENABLED", None)


def build_inputs(row):
    """把一行重放记录变成 Bridge 需要的四个入参。

    只做形状转换，不改内容：
      · 标题用源站标题（没有才用 RSS 标题）
      · published 用解析出的原始时间串，不用我们算出来的 UTC —— 上游解析
        能力必须在链路里被真实检验，而不是被这里「提前转好」
      · 正文进 desc，截断 1200 字：证据 relevance 判定读的是文本，
        给全量正文会让 ORIGIN_TEXT 命中率虚高（主张全文必然在正文里）
    """
    aid = row.get("article_id") or ""
    url = row.get("url") or ""
    title = (row.get("title") or row.get("rss_title") or "").strip()
    body = row.get("body_text") or ""
    published = (row.get("published_raw") or row.get("rss_published") or "").strip()
    domain = row.get("domain") or ""

    event = {
        "event_id": f"evt_{aid}",
        "title": title,
        "event_type": row.get("category") or "",
        "evidence_status": "SINGLE_SOURCE",
        "evidence_url": url,
        "event_fingerprint": f"fp_{aid}",
        "independent_groups": 1,
        "domains": [domain] if domain else [],
        "_origin": "REPLAY",
    }
    items = [{"title": title, "link": url, "published": published,
              "publisher": domain, "feed_origin": row.get("feed") or ""}]
    claims = [{"title": title, "desc": body[:1200], "publisher": domain}]
    records = [{"url": url, "title": title, "desc": body[:1200],
                "published": published, "publisher": domain}]
    return event, items, claims, records


def run(replay_db, *, out_db="", limit=0, candidates=True,
        max_writes=200000, log=print):
    """跑完整链路。返回统计字典（含每篇的处理结果）。"""
    from tools.phase13.real_source_replay import ReplayStore
    import entities as E
    import intel_bridge as ib
    import intel_store as S

    rs = ReplayStore(replay_db)
    try:
        rows = [r for r in rs.all()
                if (r.get("body_text") or "").strip()
                and r.get("body_status") in ("BODY_OK", "BODY_PARTIAL")]
    finally:
        rs.close()
    if limit:
        rows = rows[:int(limit)]
    if not out_db:
        out_db = os.path.join(os.path.dirname(replay_db), "chain.db")

    _enable_flags(candidates)
    try:
        store = S.open_store(out_db)
        reg = E.EntityRegistry(store)
        reg.seed()
        # 批量重放不是「一轮采集」：默认 200 条写入预算会把 49 篇的链路
        # 在第 18 篇附近截断，表现为后半批事件「库内无此事件行」。
        # 这里的上限是显式给的，不是把生产阈值改掉。
        bridge = ib.Bridge(db_path=out_db, round_key="replay13",
                           max_writes=max_writes)
        bridge.open()
        per = []
        try:
            for row in rows:
                event, items, claims, records = build_inputs(row)
                seen_at = row.get("first_seen_at") or ""
                st1 = bridge.record_scan(event, items, observed_at=seen_at)
                eid = st1.get("resolved_event_id") or event["event_id"]
                st2 = bridge.record_claims(eid, claims, records,
                                           observed_at=seen_at)
                per.append({
                    "article_id": row.get("article_id"),
                    "category": row.get("category"),
                    "event_id": eid,
                    "scan": {k: st1.get(k) for k in
                             ("attempted", "written", "deduped", "skipped")},
                    "claims": {k: st2.get(k) for k in
                               ("attempted", "written", "claim_skipped",
                                "evidence_skipped", "evidence_time_published",
                                "evidence_time_fallback", "entities_unresolved",
                                "relationships")},
                })
                log(f"  {row.get('article_id'):7s} event={eid[:20]:20s} "
                    f"claims+{st2.get('written', 0)} "
                    f"ev_pub={st2.get('evidence_time_published', 0)} "
                    f"ev_fb={st2.get('evidence_time_fallback', 0)}")
        finally:
            bridge.close()
        stats = summarize(store, per)
        stats["stats_snapshot"] = dict(bridge.stats)
        store.close()
    finally:
        _disable_flags()
    return stats


def summarize(store, per):
    """从真实写下的行里统计，不看 stats 自报数。"""
    import entities as E

    def q(sql, args=()):
        return [dict(r) for r in store._conn.execute(sql, args).fetchall()]

    claims = q("SELECT claim_id, claim_type, predicate, claim_status "
               "FROM claims")
    evidence = q("SELECT evidence_id, claim_id, observed_at, payload FROM evidence")
    rels = q("SELECT relationship_id, subject_id, predicate, object_id, "
             "confidence, valid_from, valid_to, verification_status "
             "FROM relationships")
    ents = q("SELECT entity_id, entity_type, canonical_name, verification_status "
             "FROM entities")

    # ---- Evidence 时间字段完整率 ----
    pub = fallback = unknown = 0
    for e in evidence:
        p = E._payload_of(e)
        basis = str(p.get("time_basis") or "").upper()
        if basis == "SOURCE_PUBLICATION_TIME":
            pub += 1
        elif basis == "OBSERVED_FALLBACK":
            fallback += 1
        else:
            unknown += 1
    ev_total = len(evidence) or 1

    # ---- 关系时间依据 ----
    # 关系行上存的是 evidence_refs（不是 payload），时间依据写在每个 ref 里，
    # 由 derive_relationships 从证据行抄下来。这样「这条关系的起点凭什么」
    # 不必回头 join evidence 就能回答。
    basis_of_rel = {}
    rel_rows = q("SELECT relationship_id, evidence_refs FROM relationships")
    for r in rel_rows:
        for ref in (json.loads(r["evidence_refs"] or "[]") or []):
            b = ref.get("time_basis") or "UNKNOWN"
            basis_of_rel[b] = basis_of_rel.get(b, 0) + 1

    cands = [e for e in ents if E.is_candidate_type(e["entity_type"])]
    formal = [e for e in ents if not E.is_candidate_type(e["entity_type"])]
    cand_status = {}
    for c in cands:
        key = c.get("verification_status") or "CANDIDATE"
        cand_status[key] = cand_status.get(key, 0) + 1

    pred = {}
    for r in rels:
        pred[r["predicate"]] = pred.get(r["predicate"], 0) + 1
    vstat = {}
    for r in rels:
        vstat[r["verification_status"]] = vstat.get(r["verification_status"], 0) + 1

    empty_from = sum(1 for r in rels if not (r["valid_from"] or "").strip())
    empty_to = sum(1 for r in rels if not (r["valid_to"] or "").strip())
    # 端点完整性：关系两端是否都有实体行（防悬挂）
    ent_ids = {e["entity_id"] for e in ents}
    dangling = [r["relationship_id"] for r in rels
                if r["subject_id"] not in ent_ids or r["object_id"] not in ent_ids]

    ctypes = {}
    for c in claims:
        ctypes[c["claim_type"]] = ctypes.get(c["claim_type"], 0) + 1
    pr = {}
    for c in claims:
        pr[c["predicate"]] = pr.get(c["predicate"], 0) + 1

    return {
        "articles_processed": len(per),
        "per_article": per,
        "counts": {
            "sources": len(q("SELECT 1 FROM sources")),
            "raw_items": len(q("SELECT 1 FROM raw_items")),
            "claims": len(claims),
            "evidence": len(evidence),
            "entities_formal": len(formal),
            "entities_candidate": len(cands),
            "relationships": len(rels),
            "events": len(q("SELECT 1 FROM events")),
            "signals": len(q("SELECT 1 FROM signals")),
        },
        "claim_types": ctypes,
        "claim_predicates": pr,
        "evidence_time": {
            "total": len(evidence),
            "source_publication_time": pub,
            "observed_fallback": fallback,
            "unknown": unknown,
            "published_rate": round(pub / ev_total, 4),
            "fallback_rate": round(fallback / ev_total, 4),
        },
        "relationships": {
            "total": len(rels),
            "by_predicate": pred,
            "by_verification": vstat,
            "by_time_basis": basis_of_rel,
            "empty_valid_from": empty_from,
            "empty_valid_to": empty_to,
            "dangling_endpoints": dangling,
            "avg_confidence": round(
                sum(r["confidence"] or 0 for r in rels) / (len(rels) or 1), 3),
        },
        "candidates": {
            "total": len(cands),
            "by_status": cand_status,
            "surfaces": [c["canonical_name"] for c in cands][:30],
        },
        "formal_entities": sorted(e["canonical_name"] for e in formal)[:40],
    }


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="PHASE-13 端到端链路")
    p.add_argument("--replay-db", required=True)
    p.add_argument("--out-db", default="")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--no-candidates", action="store_true")
    p.add_argument("--json-out", default="")
    a = p.parse_args(argv)
    st = run(a.replay_db, out_db=a.out_db, limit=a.limit,
             candidates=not a.no_candidates)
    text = json.dumps(st, ensure_ascii=False, indent=2)
    print(text)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
