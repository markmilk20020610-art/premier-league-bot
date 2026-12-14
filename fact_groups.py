"""事实分组落库（FIO-PHASE-14 LINE A）。

把 `claim_grain.partition` 的结论写回 `evidence.payload`：

    fact_id / fact_group_size / fact_basis / fact_anchor

## 为什么是派生字段，不是主键

`claim_key = 主体#谓词` 是 claim 的**去重身份**（`ux_claims_key` 唯一索引），
改它会让所有历史 claim_id / evidence 引用悬空。事实粒度只能挂在证据的
payload 上，作为**派生维度**存在。这样：

  · 一条 claim 仍对应它的历史引用（claim_id 不变）；
  · 事实分组可以随时按新规则重算，重算只覆盖 payload 里这四个键；
  · 下游（事件层多源折算、报告）读派生字段，不反向依赖。

## 幂等

排序键固定为 `(published_at, evidence_id)`，锚点固定 → `fact_id` 固定；
重复执行只是把同样的值再写一遍。`store.annotate_evidence` 对值未变化
的行不写库，所以重复执行不产生时间戳抖动。
"""

import claim_grain as cg

GRAIN_VERSION = "p14-grain-1"

ANNOTATE_KEYS = ("fact_id", "fact_group_size", "fact_basis", "fact_anchor")


def compute(store, claim_id):
    """算一条 claim 的事实分组，不写库。"""
    claim = store.get_claim(claim_id) or {}
    rows = store.evidence_for_claim(claim_id) or []
    if not rows:
        return {"claim_id": claim_id, "groups": [], "evidence": 0}
    items = []
    for r in rows:
        raw = store.get_raw_item(r.get("raw_id") or "") or {}
        sig = cg.signature(raw.get("title") or "", r.get("quote") or "",
                           subject_key=claim.get("subject_key") or "",
                           predicate=claim.get("predicate") or "",
                           published_at=raw.get("published_at") or "",
                           domain=r.get("independence_group") or "")
        sig["evidence_id"] = r.get("evidence_id")
        items.append(sig)
    items.sort(key=lambda x: (x.get("published_at") or "", x["evidence_id"]))
    groups = cg.partition(items)
    return {"claim_id": claim_id, "groups": groups, "evidence": len(rows),
            "subject_key": claim.get("subject_key") or "",
            "predicate": claim.get("predicate") or ""}


def write(store, claim_ids, stats=None):
    """把事实分组标注到证据行上。返回逐条结果（含失败），失败不中断整批。"""
    stats = stats if stats is not None else {}
    out = []
    for cid in (claim_ids or []):
        try:
            got = compute(store, cid)
        except Exception as e:                       # noqa: BLE001
            out.append({"claim_id": cid, "error": f"{type(e).__name__}: {e}"})
            continue
        groups = got["groups"]
        if not groups:
            continue
        stats["fact_claims"] = stats.get("fact_claims", 0) + 1
        stats["fact_groups"] = stats.get("fact_groups", 0) + len(groups)
        if len(groups) > 1:
            stats["fact_split_claims"] = stats.get("fact_split_claims", 0) + 1
        for g in groups:
            # 每条证据标注**它自己**的判定理由，不能整组共用锚点那句。
            # 否则一条 SAME 成员的依据会显示成"作为本组锚点"，审计时看不出
            # 它为什么被并进来。
            why = {d["evidence_id"]: (d["reasons"][0] if d.get("reasons") else "")
                   for d in (g.get("decisions") or [])}
            for m in g["members"]:
                try:
                    store.annotate_evidence(
                        m["evidence_id"],
                        fact_id=g["fact_id"],
                        fact_group_size=len(g["members"]),
                        fact_basis=why.get(m["evidence_id"], ""),
                        fact_anchor=(g["anchor"].get("evidence_id") or ""),
                    )
                except Exception as e:               # noqa: BLE001
                    out.append({"claim_id": cid, "evidence_id": m.get("evidence_id"),
                                "error": f"{type(e).__name__}: {e}"})
        out.append({"claim_id": cid, "groups": len(groups),
                    "fact_ids": [g["fact_id"] for g in groups],
                    "sizes": [len(g["members"]) for g in groups],
                    "basis": [why_of(g) for g in groups]})
    return out


def why_of(group):
    """整组的可读依据：锚点之外的第一条判定（SAME 的理由才是并组依据）。"""
    for d in (group.get("decisions") or []):
        if d.get("verdict") == "SAME" and d.get("reasons"):
            return d["reasons"][0]
    for d in (group.get("decisions") or []):
        if d.get("reasons"):
            return d["reasons"][0]
    return ""
    return out
