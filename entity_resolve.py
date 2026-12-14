"""可读写法 → 实体（FORMAL / CANDIDATE / UNKNOWN）。

## 为什么单独成模块

这段判定原来埋在 `intel_bridge.Bridge._resolve_named_surface` 里，只有"真正跑一次
采集"才能验证。于是报告里"正式 Entity 挂载率"这个数字只能靠跑一遍才知道，
离线评测（`tools/phase14/event_subject_eval.py`）拿不到它。

抽出来以后两处共用同一份口径：
  · 写入路径：Bridge 挂 event_entities 前先问它；
  · 评测路径：离线把所有判定过的写法喂进来，算挂载率。

## 口径

    FORMAL     命中正式实体（entity_type 不是 CANDIDATE_*）
    CANDIDATE  只命中候选（未审批）→ **不挂载**
    UNKNOWN    两边都没命中

候选不能挂载是 P0 红线：一旦挂上，候选就绕过了审批环节。
"""


def resolve_named_surface(store, surface):
    """返回 (entity_id, status)。status ∈ FORMAL / CANDIDATE / UNKNOWN。"""
    surface = (surface or "").strip()
    if not surface:
        return "", "UNKNOWN"
    try:
        import entities as ent_mod
        res = ent_mod.EntityRegistry(store).resolve(surface) or {}
    except Exception:                            # noqa: BLE001
        res = {}
    eid = res.get("entity_id") or ""
    if eid:
        try:
            etype = store._entity_type_of(eid)   # noqa: SLF001
        except Exception:                        # noqa: BLE001
            etype = ""
        if etype.startswith("CANDIDATE_"):
            return eid, "CANDIDATE"
        if etype:
            return eid, "FORMAL"
    try:
        import entities as ent_mod
        ledger = ent_mod.CandidateLedger(store)
        want = ent_mod.normalize(surface)
        for cand in ledger.list_candidates(limit=500):
            got = ent_mod.normalize(cand.get("surface") or "")
            if got and (got == want or got in want):
                return cand.get("candidate_id") or "", "CANDIDATE"
    except Exception:                            # noqa: BLE001
        pass
    return "", "UNKNOWN"


def mount_rate(store, surfaces):
    """一批写法里，有多少能挂到**正式**实体上。"""
    out = {"total": 0, "formal": 0, "candidate": 0, "unknown": 0, "detail": []}
    for s in surfaces or []:
        if not s:
            continue
        out["total"] += 1
        eid, st = resolve_named_surface(store, s)
        key = {"FORMAL": "formal", "CANDIDATE": "candidate"}.get(st, "unknown")
        out[key] += 1
        out["detail"].append({"surface": s, "entity_id": eid, "status": st})
    out["rate"] = round(out["formal"] / max(1, out["total"]), 4)
    return out
