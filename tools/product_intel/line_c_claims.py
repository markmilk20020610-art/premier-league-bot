#!/usr/bin/env python3
"""PRODUCT-INTEL-01 · C 线：Claim 与 Evidence 关联。

必须先说清"哪些是既有、哪些是本批新增"
----------------------------------------
**既有（本次直接调用，未改动）**
  evidence.build_records()            记录规范化（canonical / domain / source_class）
  evidence.rebuild_claims(records)    从记录重建 claim（claim_key / stance / source / url）
  evidence.independent_sources(recs)  独立来源分组（含通讯社折叠）
  evidence.evaluate(url, recs)        证据状态五分类
  evidence.REGISTRABLE / WIRE_DOMAINS 等域名表

**本批新增（隔离输出，未接入主链）**
  Claim 对象：把 rebuild_claims 的裸 dict 补上 statement / subject / event_type /
              evidence_ids / status / support-refute 关系
  Evidence 对象：把一条 record 包装成可引用的证据单元，带 evidence_id
  SourceCluster 对象：包装 independent_sources 的分组结果，带 cluster_id
  ClaimEvidenceGraph：把三者连起来，并给出「支持 / 反驳 / 冲突 / 未核实」四态

为什么不直接把 rebuild_claims 的输出当 Claim 用
----------------------------------------------
它只覆盖"有 subject + 有明确立场"的窄路径（见 RUN-02 F-C4），
大量报道的 stance 是 None。作为**结构化对象**，需要显式表达"立场未知"，
否则调用方会把 None 误当成"不支持"。本模块补的就是这一层。
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import event_aggregate as ea  # noqa: E402
import evidence as ev  # noqa: E402
from tools.product_intel import samples  # noqa: E402

NOW = samples.NOW

# 四态
SUPPORTED = "SUPPORTED"          # 至少一条支持，无反驳
REFUTED = "REFUTED"              # 至少一条反驳，无支持
CONFLICTING = "CONFLICTING"      # 同时有支持与反驳
UNVERIFIED = "UNVERIFIED"        # 只有立场未知的证据，或没有证据


def _eid(url: str) -> str:
    return "evd_" + hashlib.sha1((url or "").encode("utf-8")).hexdigest()[:12]


def _cid(key: str) -> str:
    return "clm_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def _scluster_id(key: str) -> str:
    return "src_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def build_graph(items: list[dict]) -> dict:
    records = ev.build_records([
        {"url": it["link"], "title": it["title"], "publisher": it.get("publisher"),
         "desc": it.get("desc"), "feed_origin": it.get("feed_origin") or it["link"]}
        for it in items
    ])
    by_url = {}
    for rec, it in zip(records, items):
        by_url[rec.get("url")] = it

    # ---- Evidence 对象 ----
    evidence_objs = []
    for rec in records:
        it = by_url.get(rec.get("url")) or {}
        evidence_objs.append({
            "evidence_id": _eid(rec.get("url")),
            "fixture_id": it.get("fixture_id"),
            "url": rec.get("url"),
            "title": rec.get("title"),
            "domain": rec.get("domain"),
            "source_class": rec.get("source_class"),
            "published": it.get("published"),
            "is_wire": bool(ev._wire_service(rec)),
            "object_origin": "本批新增（包装既有 Record）",
        })
    ev_by_url = {e["url"]: e for e in evidence_objs}

    # ---- Source Cluster 对象 ----
    # 成员归属：优先用产品自己的组键 story:<canonical> 反查（每条记录创建自己的 story 组，
    # 因此正常情况下是唯一命中）；命中不了才退化到「域名唯一匹配」；仍不唯一则记歧义。
    # 不能用「域名包含」直接反查——R4 只合并单域名组，bbc.co.uk 会合法地出现在两个组里，
    # 按域名反查会让一条证据同时挂进多个组，独立组计数虚高。
    clusters = ev.independent_sources(records)
    idx_by_key = {c["key"]: i for i, c in enumerate(clusters)}
    assigned: list[list] = [[] for _ in clusters]
    ambiguous: list[dict] = []
    unassigned: list[str] = []

    for r in records:
        if r.get("source_class") == "AGGREGATOR":
            continue
        canon = r.get("canonical")
        target = idx_by_key.get(f"story:{canon}") if canon else None

        if target is None:
            wire = ev._wire_service(r)
            if wire:
                target = idx_by_key.get(f"wire:{wire}")

        if target is None:
            cands = [i for i, c in enumerate(clusters) if (r.get("domain") or "") in c["domains"]]
            if len(cands) == 1:
                target = cands[0]
            elif len(cands) > 1:
                target = cands[0]
                ambiguous.append({
                    "url": r.get("url"), "domain": r.get("domain"),
                    "candidates": [clusters[i]["key"] for i in cands],
                    "picked": clusters[cands[0]]["key"],
                })
            else:
                unassigned.append(r.get("url") or "")

        if target is None:
            raise RuntimeError(f"聚类归属失败：记录无法落组 {r.get('url')}")
        assigned[target].append(r)

    cluster_objs = []
    for i, c in enumerate(clusters):
        cluster_objs.append({
            "cluster_id": _scluster_id(c["key"]),
            "key": c["key"],
            "domains": c["domains"],
            "trusted": c["trusted"],
            "member_evidence_ids": [
                ev_by_url[r["url"]]["evidence_id"] for r in assigned[i]
            ],
            "member_fixture_ids": sorted(
                x for x in (by_url.get(r["url"], {}).get("fixture_id") for r in assigned[i]) if x),
            "membership": "partition（每条证据只属一个组）",
            "object_origin": "本批新增（包装既有 independent_sources 结果）",
        })

    # ---- Claim 对象 ----
    raw_claims = ev.rebuild_claims(records)
    claims = []
    seen_keys = set()
    for rc in raw_claims:
        key = rc["claim_key"]
        existing = next((c for c in claims if c["claim_key"] == key), None)
        evd = ev_by_url.get(rc["url"])
        if existing is None:
            subject, _, etype = key.partition("#")
            existing = {
                "claim_id": _cid(key),
                "claim_key": key,
                "subject": subject,
                "event_type": etype,
                "statement": f"{subject} 的 {etype} 事件是否成立",
                "stance": rc["stance"],
                "supports": [],
                "refutes": [],
                "unknown": [],
                "object_origin": "本批新增（骨架来自既有 rebuild_claims）",
            }
            claims.append(existing)
            seen_keys.add(key)
        bucket = ("supports" if rc["stance"] == "supports"
                  else "refutes" if rc["stance"] == "denies" else "unknown")
        if evd:
            existing[bucket].append(evd["evidence_id"])

    # 补上 stance 未知的记录：这是 rebuild_claims 覆盖不到的多数情况
    covered_urls = {ue["url"] for ue in evidence_objs
                    if any(ue["evidence_id"] in c["supports"] + c["refutes"] + c["unknown"]
                           for c in claims)}
    for e in evidence_objs:
        if e["url"] in covered_urls:
            continue
        key = f"{(_subject_of(e['title'])) or 'unknown'}#UNSPECIFIED"
        target = next((c for c in claims if c["claim_key"] == key), None)
        if target is None:
            target = {
                "claim_id": _cid(key),
                "claim_key": key,
                "subject": key.split("#")[0],
                "event_type": "UNSPECIFIED",
                "statement": f"{key.split('#')[0]} 的事件类型未判定，立场未知",
                "stance": "unknown",
                "supports": [], "refutes": [], "unknown": [],
                "object_origin": "本批新增（立场未知路径，rebuild_claims 不覆盖）",
            }
            claims.append(target)
        target["unknown"].append(e["evidence_id"])

    # ---- 四态判定 ----
    for c in claims:
        if c["supports"] and c["refutes"]:
            c["status"] = CONFLICTING
        elif c["supports"]:
            c["status"] = SUPPORTED
        elif c["refutes"]:
            c["status"] = REFUTED
        else:
            c["status"] = UNVERIFIED
        c["support_count"] = len(c["supports"])
        c["refute_count"] = len(c["refutes"])
        c["unknown_count"] = len(c["unknown"])
        # 独立性：这条 claim 背后的证据横跨几个独立组
        # 由于上面已保证「每条证据只属一个组」，这里的交集计数不会重复计入同一条证据。
        ids = set(c["supports"] + c["refutes"] + c["unknown"])
        c["independent_clusters"] = sum(
            1 for cl in cluster_objs if set(cl["member_evidence_ids"]) & ids)
        c["independent_clusters_trusted"] = sum(
            1 for cl in cluster_objs
            if set(cl["member_evidence_ids"]) & ids and cl["trusted"])

    return {
        "evidence": evidence_objs,
        "clusters": cluster_objs,
        "claims": claims,
        "records": records,
        "cluster_assignment": {
            "rule": "优先 story:<canonical> 键反查 → wire 组 → 域名唯一匹配 → 记歧义",
            "partition": True,
            "ambiguous": ambiguous,
            "ambiguous_count": len(ambiguous),
            "unassigned": unassigned,
            "unassigned_count": len(unassigned),
            "note": (
                "产品 independent_sources 的返回只到「组 → 域名集合」，"
                "不是「证据 → 组」。本批因此按组键 story:<canonical> 反查来做归属："
                "每条非聚合器记录原本都会生成自己的 story 组，正常是唯一命中。"
                "R4 合并只处理单域名组，会让同一域名合法地出现在两个组里"
                "（例如 bbc.co.uk 同时属于 rodri 与 liverpool 两条不同故事），"
                "所以**不能**按域名包含关系反查，否则一条证据会挂进多个组、"
                "independent_clusters 被虚高。歧义与未归属条目在本字段显式列出，不静默丢弃。"
            ),
        },
    }


def _subject_of(title: str) -> str:
    subs = ev.event_subjects(title or "")
    return "|".join(sorted(subs)) if subs else ""


def run() -> dict:
    items = [dict(s) for s in samples.SAMPLES]
    g = build_graph(items)

    # 事件层面：把 claim 挂到事件上（用 build_events 的成员关系）
    events, stats = ea.build_events([dict(x) for x in items], now=NOW)
    event_links = []
    for e in events:
        urls = {m.get("link") for m in (e.get("members") or [])}
        ids = {ev_by_url_id for ev_by_url_id in
               [x["evidence_id"] for x in g["evidence"] if x["url"] in urls]}
        linked = [c["claim_id"] for c in g["claims"]
                  if set(c["supports"] + c["refutes"] + c["unknown"]) & ids]
        event_links.append({
            "event_id": e.get("event_id"),
            "title": e.get("title"),
            "evidence_status": e.get("evidence_status"),
            "claim_ids": linked,
            "evidence_ids": sorted(ids),
        })

    # 通讯社折叠验证（任务书要求：不得把同一通讯社转载计为多个独立来源）
    wire = ev.build_records([
        {"url": "https://www.reuters.com/sports/soccer/x", "title":
         "Newcastle confirm training ground overhaul", "publisher": "Reuters"},
        {"url": "https://www.mirror.co.uk/sport/football/x", "title":
         "Newcastle confirm training ground overhaul", "publisher": "Mirror"},
        {"url": "https://www.express.co.uk/sport/football/x", "title":
         "Newcastle confirm training ground overhaul", "publisher": "Express"},
    ])
    wire_groups = ev.independent_sources(wire)

    statuses = {}
    for c in g["claims"]:
        statuses[c["status"]] = statuses.get(c["status"], 0) + 1

    return {
        "line": "C",
        "title": "Claim 与 Evidence 关联",
        "object_inventory": {
            "existing_in_schema": [
                "Record（evidence.build_records）",
                "claim 原始 dict（evidence.rebuild_claims：claim_key/stance/source/url）",
                "独立来源组（evidence.independent_sources）",
                "证据状态五分类（evidence.evaluate）",
                "Event（event_aggregate.build_events）",
            ],
            "new_isolated_this_batch": [
                "Evidence 对象（evidence_id + fixture_id + is_wire）",
                "SourceCluster 对象（cluster_id + member_evidence_ids）",
                "Claim 对象（claim_id + statement + supports/refutes/unknown + status）",
                "ClaimEvidenceGraph（四态 + 独立组计数）",
                "立场未知路径（rebuild_claims 不覆盖，本批补齐）",
            ],
        },
        "schema": {
            "Claim": {
                "claim_id": {"type": "str", "required": True, "origin": "本批新增"},
                "claim_key": {"type": "str(subject#event_type)", "required": True,
                              "origin": "既有 rebuild_claims"},
                "statement": {"type": "str", "required": True, "origin": "本批新增"},
                "stance": {"type": "supports|denies|unknown", "required": True,
                           "origin": "既有（unknown 为本批扩展）"},
                "supports": {"type": "list[evidence_id]", "required": True,
                             "origin": "本批新增"},
                "refutes": {"type": "list[evidence_id]", "required": True,
                            "origin": "本批新增"},
                "unknown": {"type": "list[evidence_id]", "required": True,
                            "origin": "本批新增"},
                "status": {"type": "SUPPORTED|REFUTED|CONFLICTING|UNVERIFIED",
                           "required": True, "origin": "本批新增"},
                "independent_clusters": {"type": "int", "required": True,
                                         "origin": "本批新增（复用 independent_sources）"},
            },
            "Evidence": {
                "evidence_id": {"type": "str", "required": True, "origin": "本批新增"},
                "url": {"type": "str", "required": True, "origin": "既有 Record"},
                "domain": {"type": "str", "required": True, "origin": "既有 Record"},
                "source_class": {"type": "str", "required": True, "origin": "既有 Record"},
                "is_wire": {"type": "bool", "required": True,
                            "origin": "既有 _wire_service"},
            },
            "SourceCluster": {
                "cluster_id": {"type": "str", "required": True, "origin": "本批新增"},
                "key": {"type": "str", "required": True,
                        "origin": "既有 independent_sources"},
                "domains": {"type": "list[str]", "required": True, "origin": "既有"},
                "trusted": {"type": "bool", "required": True, "origin": "既有"},
                "member_fixture_ids": {"type": "list[str]", "required": True,
                                       "origin": "本批新增（可回溯到本地 fixture）"},
                "membership": {"type": "str", "required": True,
                               "origin": "本批新增（声明为 partition）"},
            },
        },
        "evidence": g["evidence"],
        "clusters": g["clusters"],
        "claims": g["claims"],
        "cluster_assignment": g["cluster_assignment"],
        "event_links": event_links,
        "wire_check": {
            "records": len(wire),
            "groups": len(wire_groups),
            "groups_detail": wire_groups,
            "pass": len(wire_groups) == 1,
        },
        "counts": {
            "evidence": len(g["evidence"]),
            "clusters": len(g["clusters"]),
            "clusters_trusted": sum(1 for c in g["clusters"] if c["trusted"]),
            "claims": len(g["claims"]),
            "claims_with_support": sum(1 for c in g["claims"] if c["supports"]),
            "claims_with_refute": sum(1 for c in g["claims"] if c["refutes"]),
            "claims_unknown_only": sum(1 for c in g["claims"] if c["status"] == UNVERIFIED),
            "status_distribution": statuses,
            "claim_evidence_pairs": sum(len(c["supports"]) + len(c["refutes"]) + len(c["unknown"])
                                        for c in g["claims"]),
        },
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    c = out["counts"]
    print("\n" + "=" * 100)
    print(f"Evidence {c['evidence']} 条 → SourceCluster {c['clusters']} 组"
          f"（可信 {c['clusters_trusted']}）→ Claim {c['claims']} 个")
    print(f"关联对（claim↔evidence）= {c['claim_evidence_pairs']} | 状态分布 {c['status_distribution']}")
    print("-" * 100)
    print(f"{'claim_id':<18}{'claim_key':<28}{'状态':<14}{'支持':<5}{'反驳':<5}{'未知':<5}{'独立组'}")
    print("-" * 100)
    for cl in out["claims"]:
        print(f"{cl['claim_id']:<18}{cl['claim_key'][:27]:<28}{cl['status']:<14}"
              f"{cl['support_count']:<5}{cl['refute_count']:<5}{cl['unknown_count']:<5}"
              f"{cl['independent_clusters']}")
    print("=" * 100)
    w = out["wire_check"]
    print(f"通讯社折叠：{w['records']} 条转载 → {w['groups']} 组（pass={w['pass']}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
