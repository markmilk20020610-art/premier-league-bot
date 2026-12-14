"""多源支持向事件层传递（FIO-PHASE-14 LINE E 任务二）。

## 修的是什么（PHASE-13 POSTCHECK DEF-08）

`events.independent_groups` 在 49 个事件上 **全为 0**，`evidence_status` 全为
`SINGLE_SOURCE`。原因不是"没有多源"，而是这条链断在两处：

  1. `_write_scan()` 里 `independent_groups` 取自 `prod_event`，
     而生产侧从来不传这个字段 → 恒 0；
  2. 聚簇结果写在 `clusters` 表，**没有任何代码回读它去更新事件**。

于是"来源分组"这一层做得再好，事件层永远看不到。本模块补上回读与折算。

## 两个层级不能互相顶替

    Claim 层：一条**事实主张**被几家独立发布方支持（`claim_grain` 的事实分组）
    Event 层：一个**事件**有几家独立发布方报道（本模块，跨事实取并集）

为什么事件层可以跨事实取并集：一条新闻事件通常由多篇稿子各自写一个侧面
（禁令、上诉、复出），它们不是同一条主张，但确实是同一个事件的独立报道。
反过来不行——**不能**因为事件层有 3 个来源，就说某条具体主张有 3 个来源。
`PHASE14_EVENT_MULTISOURCE_INTEGRATION_REPORT` 里两者分开列示。

## 不把来源数量当可信度

`evidence_status` 只表达"几个独立发布方"，不表达"这件事有多可信"。
所以这里：
  · 官方来源命中 → OFFICIAL_CONFIRMED（与来源数量无关）
  · 独立发布方 ≥2 → MULTIPLE_INDEPENDENT_SOURCES
  · 其余 → SINGLE_SOURCE
并且**只升级不降级**：已有 OFFICIAL_CONFIRMED 的事件不会被改成 SINGLE_SOURCE
（生产侧可能有本模块看不见的官方口径）。
"""

import claim_grain as cg
import source_graph as sg

SUPPORT_VERSION = "p14-evt-support-1"

EVIDENCE_OFFICIAL = "OFFICIAL_CONFIRMED"
EVIDENCE_MULTI = "MULTIPLE_INDEPENDENT_SOURCES"
EVIDENCE_SINGLE = "SINGLE_SOURCE"


def _payload(row):
    import json
    raw = (row or {}).get("payload")
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        got = json.loads(raw)
        return got if isinstance(got, dict) else {}
    except (TypeError, ValueError):
        return {}


def _record_for(store, ev_row):
    """把一条 evidence 行还原成"可比较的报道"。"""
    raw = store.get_raw_item(ev_row.get("raw_id") or "") or {}
    pay = _payload(ev_row)
    return {
        "evidence_id": ev_row.get("evidence_id"),
        "claim_id": ev_row.get("claim_id"),
        "domain": ev_row.get("independence_group") or "",
        "title": raw.get("title") or "",
        "desc": ev_row.get("quote") or "",
        "body": "",                       # 重放库不带正文；正文比对照常降级
        "published_at": raw.get("published_at") or "",
        "url": raw.get("url") or pay.get("url") or "",
        "stance": ev_row.get("stance") or "",
        "independent": bool(pay.get("independent")),
        "tier": pay.get("tier") or "",
    }


def compute(store, event_id):
    """算一个事件的多源支持。纯读，不写库。

    返回：
      {
        "event_id", "orgs": [...], "org_count", "official": bool,
        "facts": [{"claim_id","fact_id","size","orgs"}],
        "claims": n, "evidence": n, "basis": [...],
        "status": <建议的 evidence_status>
      }
    """
    claims = store.claims_for_event(event_id) or []
    facts_out, orgs, basis = [], set(), []
    official = False
    n_ev = 0
    best_orgs = set()          # 单个事实里最多的独立发布方集合
    fact_conflict = False      # 同一 claim 下存在多条不同事实 → 事件层可能过并

    for cl in claims:
        cid = cl.get("claim_id")
        if not cid:
            continue
        rows = store.evidence_for_claim(cid) or []
        if not rows:
            continue
        n_ev += len(rows)
        items = []
        for r in rows:
            rec = _record_for(store, r)
            sig = cg.signature(rec["title"], rec["desc"],
                               subject_key=cl.get("subject_key") or "",
                               predicate=cl.get("predicate") or "",
                               published_at=rec["published_at"],
                               domain=rec["domain"], body=rec["body"])
            sig["evidence_id"] = rec["evidence_id"]
            sig["_rec"] = rec
            items.append(sig)
        # 确定性顺序：决定事实分组的锚点，进而决定 fact_id（幂等的前提）
        items.sort(key=lambda x: (x.get("published_at") or "", x["evidence_id"]))
        groups = cg.partition(items)

        for g in groups:
            members = [m["_rec"] for m in g["members"]]
            unit = sg.independence_units(members)
            fact_orgs = [u["org"] for u in unit["units"] if u["org"]]
            orgs.update(fact_orgs)
            if any(sg.identity(m["domain"])["role"] == sg.ROLE_OFFICIAL
                   for m in members):
                official = True
            facts_out.append({
                "claim_id": cid,
                "fact_id": g["fact_id"],
                "size": len(members),
                "orgs": sorted(set(fact_orgs)),
                "multi_source": len(set(fact_orgs)) >= 2,
                "anchor_domain": (members[0]["domain"] if members else ""),
                "unknown_domains": [u["domains"] for u in unit["unknown"]],
                "chain_types": sorted({k for u in unit["units"] for k in u["kinds"]}),
            })
            if len(set(fact_orgs)) > len(best_orgs):
                best_orgs = set(fact_orgs)
            if len(set(fact_orgs)) >= 2:
                basis.append(
                    f"claim {cid} / fact {g['fact_id']} 由 {len(set(fact_orgs))} "
                    f"个独立发布方支持：{sorted(set(fact_orgs))}")
        if len(groups) > 1:
            fact_conflict = True

    # ---- 事件层的独立来源数 = **单个事实**里最多的那组，不是所有事实相加 ----
    # 为什么不相加：一条 claim 下可能挂着两件不同的事（PHASE-13 的过并），
    # 把它们的来源加起来，等于用"A 事件的 1 家 + B 事件的 1 家"冒充"2 家证实"。
    # 这正是任务书禁止的"为显示多源而人为增加来源数量"。
    # 相加值仍然算出来（`orgs_union`），只用于诊断过并，不参与判定。
    if official:
        status = EVIDENCE_OFFICIAL
    elif len(best_orgs) >= 2:
        status = EVIDENCE_MULTI
    else:
        status = EVIDENCE_SINGLE

    return {
        "event_id": event_id,
        "orgs": sorted(best_orgs),
        "org_count": len(best_orgs),
        "orgs_union": sorted(orgs),
        "orgs_union_count": len(orgs),
        "fact_conflict": fact_conflict,
        "official": official,
        "facts": facts_out,
        "claims": len(claims),
        "evidence": n_ev,
        "basis": basis,
        "status": status,
        "support_version": SUPPORT_VERSION,
    }


def write(store, event_id, *, only_upgrade=True):
    """算完写回事件行。

    `only_upgrade=True` 时不会把 OFFICIAL_CONFIRMED 降级成 SINGLE_SOURCE，
    也不会把 independent_groups 改小（生产侧可能算过更大的集合）。
    """
    got = compute(store, event_id)
    row = store.get_event(event_id) or {}
    cur_status = row.get("evidence_status") or ""
    cur_groups = int(row.get("independent_groups") or 0)
    new_groups = got["org_count"]
    new_status = got["status"]
    if only_upgrade:
        if cur_status == EVIDENCE_OFFICIAL:
            new_status = EVIDENCE_OFFICIAL
        new_groups = max(cur_groups, new_groups)
    store.set_event_support(
        event_id,
        independent_groups=new_groups,
        evidence_status=new_status,
        payload={
            "support_version": got["support_version"],
            "support_orgs": got["orgs"],
            "support_org_count": got["org_count"],
            "support_orgs_union": got["orgs_union"],
            "support_fact_conflict": got["fact_conflict"],
            "support_facts": got["facts"][:20],
            "support_basis": got["basis"][:10],
            "support_evidence": got["evidence"],
            "support_claims": got["claims"],
            "support_source": "DERIVED",
        },
    )
    got["written_status"] = new_status
    got["written_groups"] = new_groups
    return got
