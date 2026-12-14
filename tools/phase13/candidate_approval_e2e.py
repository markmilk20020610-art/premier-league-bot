"""候选审批真实闭环 E2E（FIO-PHASE-13 LINE C）。

## 目标

PHASE-12 的候选台账只被单测覆盖过：隔离测试全绿，但**真实数据里一次审批
都没发生过**（128 条提案 / 0 次 approve）。本工具用真实重放库里的真实候选
跑完 APPROVED / REJECTED / MERGED 三种状态，并把「审批之后下游能不能用上」
一并验证掉：

    approve → 正式实体 → 事件主体升级 FORMAL → 关系端点可解析
    reject  → 不建实体、不进关系、不可再批
    merge   → 并入正式实体、不重复建实体、原候选仍可查

## 为什么在独立库上跑

`chain13.db` 是重放专用库（`replay_out/`），不是生产库、不是开发默认库。
开关也只在**本进程**内设置环境变量，进程结束即失效。任务书要求
「允许在独立测试进程和独立测试数据库中临时验证，不允许修改持久化环境配置」，
本工具遵守该边界。

## 用法

    python tools/phase13/candidate_approval_e2e.py \
        --db D:/.../replay_out/chain13.db --out D:/.../evidence/candidate_audit.json
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

FLAGS = ("FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
         "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_CANDIDATES_ENABLED")


def _flags_on():
    for k in FLAGS:
        os.environ[k] = "1"


def _flags_off():
    for k in FLAGS:
        os.environ.pop(k, None)


def _payload_of(store, event_id):
    """get_event 返回的 payload 已被解析成 dict；兼容字符串形态。"""
    row = store.get_event(event_id) or {}
    p = row.get("payload")
    if isinstance(p, dict):
        return p
    try:
        return json.loads(p or "{}")
    except Exception:                              # noqa: BLE001
        return {}


def _pick(cands, want_surface):
    for c in cands:
        if (c.get("surface") or "").strip().lower() == want_surface.lower():
            return c
    return None


def _audit_of(store, cid):
    row = store.get_entity(cid) or {}
    try:
        attrs = json.loads(row.get("attributes") or "{}")
    except Exception:                              # noqa: BLE001
        attrs = {}
    return attrs


def run(db_path, out_path, actor="p13-e2e-operator"):
    import entities as E
    import intel_store as S
    import intel_bridge as ib

    _flags_on()
    store = S.open_store(db_path)
    ledger = E.CandidateLedger(store)
    report = {"db": db_path.replace("\\", "/"), "actor": actor,
              "operations": [], "checks": [], "before": {}, "after": {}}
    try:
        def q1(sql, args=()):
            return store._conn.execute(sql, args).fetchone()[0]

        report["before"] = {
            "entities_formal": q1("SELECT COUNT(*) FROM entities "
                                  "WHERE entity_type NOT LIKE 'CANDIDATE_%'"),
            "entities_candidate": q1("SELECT COUNT(*) FROM entities "
                                     "WHERE entity_type LIKE 'CANDIDATE_%'"),
            "event_entities": q1("SELECT COUNT(*) FROM event_entities"),
            "relationships": q1("SELECT COUNT(*) FROM relationships"),
            "clusters": q1("SELECT COUNT(*) FROM clusters"),
        }

        cands = ledger.list_candidates(limit=500)
        person = _pick(cands, "Mauricio Pochettino")
        variant = _pick(cands, "mauricio")
        junk = _pick(cands, "not") or _pick(cands, "confidential")

        # ---------- 1. APPROVED ----------
        if person:
            before_status = person["status"]
            eid = ledger.approve(person["candidate_id"], actor=actor,
                                 note="真实来源 12 条引用，确认为曼联主帅")
            attrs = _audit_of(store, person["candidate_id"])
            audit = (attrs.get("audit") or [])[-1]
            row = store.get_entity(eid) or {}
            alias_hit = store._conn.execute(
                "SELECT COUNT(*) FROM entity_aliases WHERE entity_id=?",
                (eid,)).fetchone()[0]
            report["operations"].append({
                "action": "APPROVE",
                "candidate_id": person["candidate_id"],
                "previous_status": before_status,
                "new_status": (store.get_entity(person["candidate_id"])
                               or {}).get("verification_status"),
                "created_entity_id": eid,
                "created_entity_type": row.get("entity_type"),
                "created_entity_name": row.get("canonical_name"),
                "aliases_registered": alias_hit,
                "audit": audit,
            })
        # ---------- 2. REJECTED ----------
        if junk:
            before_status = junk["status"]
            ledger.reject(junk["candidate_id"], actor=actor,
                          reason="页面构件词/虚词，不是人名实体")
            attrs = _audit_of(store, junk["candidate_id"])
            report["operations"].append({
                "action": "REJECT",
                "candidate_id": junk["candidate_id"],
                "surface": junk["surface"],
                "previous_status": before_status,
                "new_status": (store.get_entity(junk["candidate_id"])
                               or {}).get("verification_status"),
                "created_entity_id": "",
                "audit": (attrs.get("audit") or [])[-1],
            })
        # ---------- 3. MERGED ----------
        if variant and person:
            target = (store.get_entity(person["candidate_id"]) or {}).get(
                "attributes")
            target_id = (json.loads(target or "{}").get("promoted_entity_id")
                         or "")
            before_status = variant["status"]
            ledger.merge(variant["candidate_id"], target_id, actor=actor,
                         note="同一人的短写法，并入正式实体")
            attrs = _audit_of(store, variant["candidate_id"])
            report["operations"].append({
                "action": "MERGE",
                "candidate_id": variant["candidate_id"],
                "surface": variant["surface"],
                "previous_status": before_status,
                "new_status": (store.get_entity(variant["candidate_id"])
                               or {}).get("verification_status"),
                "target_entity_id": target_id,
                "audit": (attrs.get("audit") or [])[-1],
            })

        # ---------- 4. 下游可用性：主体升级 + 关系补建 ----------
        bridge = ib.Bridge(db_path=db_path, round_key="e2e13",
                           max_writes=10000)
        bridge.open()
        upgraded = 0
        try:
            events = store._conn.execute(
                "SELECT event_id FROM events ORDER BY event_id").fetchall()
            for (ev_id,) in events:
                claim_ids = [r[0] for r in store._conn.execute(
                    "SELECT claim_id FROM event_claims WHERE event_id=?",
                    (ev_id,)).fetchall()]
                if not claim_ids:
                    continue
                before = _payload_of(store, ev_id).get("subject_status")
                bridge._declare_event_subject(ev_id, claim_ids)
                after = _payload_of(store, ev_id).get("subject_status")
                if before != "FORMAL" and after == "FORMAL":
                    upgraded += 1
        finally:
            bridge.close()

        # 关系补建：只对「主体已经成为正式实体」的 claim 重新推导一次。
        # 证据、门槛、谓词全部不动，只是端点现在能解析了。
        rel_before = q1("SELECT COUNT(*) FROM relationships")
        rows = [dict(r) for r in store._conn.execute(
            "SELECT * FROM claims WHERE subject_key='p:mauricio-pochettino'"
        ).fetchall()]
        out, skipped = E.derive_relationships(store, rows)
        rel_after = q1("SELECT COUNT(*) FROM relationships")

        report["after"] = {
            "entities_formal": q1("SELECT COUNT(*) FROM entities "
                                  "WHERE entity_type NOT LIKE 'CANDIDATE_%'"),
            "entities_candidate": q1("SELECT COUNT(*) FROM entities "
                                     "WHERE entity_type LIKE 'CANDIDATE_%'"),
            "event_entities": q1("SELECT COUNT(*) FROM event_entities"),
            "relationships": rel_after,
            "clusters": q1("SELECT COUNT(*) FROM clusters"),
            "subjects_upgraded_to_formal": upgraded,
            "relationships_derived_now": len(out),
            "relationship_skips": skipped,
        }

        # ---------- 5. 反例：越权/重复操作必须失败 ----------
        neg = []
        if person:
            try:
                ledger.approve(person["candidate_id"], actor="")
                neg.append({"case": "无 actor 审批", "expected": "raise",
                            "actual": "no-raise", "ok": False})
            except Exception as e:                 # noqa: BLE001
                neg.append({"case": "无 actor 审批", "expected": "raise",
                            "actual": f"{type(e).__name__}: {e}", "ok": True})
            try:
                ledger.reject(person["candidate_id"], actor=actor,
                              reason="重复裁决试试")
                neg.append({"case": "已批准后驳回", "expected": "raise",
                            "actual": "no-raise", "ok": False})
            except Exception as e:                 # noqa: BLE001
                neg.append({"case": "已批准后驳回", "expected": "raise",
                            "actual": f"{type(e).__name__}: {e}", "ok": True})
        if junk:
            try:
                ledger.approve(junk["candidate_id"], actor=actor)
                neg.append({"case": "已驳回后批准", "expected": "raise",
                            "actual": "no-raise", "ok": False})
            except Exception as e:                 # noqa: BLE001
                neg.append({"case": "已驳回后批准", "expected": "raise",
                            "actual": f"{type(e).__name__}: {e}", "ok": True})
        report["negative_cases"] = neg

        # ---------- 6. 隔离后置检查 ----------
        report["checks"] = [
            {"check": "候选不在 event_entities",
             "value": q1("SELECT COUNT(*) FROM event_entities x JOIN entities e "
                         "ON e.entity_id=x.entity_id "
                         "WHERE e.entity_type LIKE 'CANDIDATE_%'")},
            {"check": "候选不在 relationship 端点",
             "value": q1("SELECT COUNT(*) FROM relationships r JOIN entities e "
                         "ON e.entity_id IN (r.subject_id, r.object_id) "
                         "WHERE e.entity_type LIKE 'CANDIDATE_%'")},
            {"check": "APPROVED 候选仍有行",
             "value": q1("SELECT COUNT(*) FROM entities WHERE "
                         "verification_status='APPROVED' "
                         "AND entity_type LIKE 'CANDIDATE_%'")},
            {"check": "MERGED 候选仍有行",
             "value": q1("SELECT COUNT(*) FROM entities WHERE "
                         "verification_status='MERGED' "
                         "AND entity_type LIKE 'CANDIDATE_%'")},
            {"check": "REJECTED 候选仍有行",
             "value": q1("SELECT COUNT(*) FROM entities WHERE "
                         "verification_status='REJECTED' "
                         "AND entity_type LIKE 'CANDIDATE_%'")},
        ]
    finally:
        store.close()
        _flags_off()

    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--actor", default="p13-e2e-operator")
    a = ap.parse_args()
    r = run(a.db, a.out, a.actor)
    print(json.dumps(r, ensure_ascii=False, indent=1))
