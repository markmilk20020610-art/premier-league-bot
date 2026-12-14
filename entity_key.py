"""Entity 规范键统一（FIO-PHASE-14 LINE E 任务一）。

## 现状：同一个俱乐部有 4 种键形

    claims.subject_key         mancity / manutd / leicester / westbromwichalbion
    entities.canonical_name    Manchester City / Manchester United / …
    entities.entity_id         ent_xxx（由 canonical_name 派生）
    claims.claim_key 的裸键     westbromwichalbion（归一化后）

它们之间**没有可推导的映射**：`mancity` 与 `Manchester City` 之间靠的是
`event_aggregate._CLUB_PATTERNS` 里那条人写死的正则，不是任何字符串规则。
于是同一个俱乐部在不同表里以不同面貌出现，任何跨表 join 都要重写一次
"怎么从 A 认到 B"。

## 本模块给什么

1. `canonical_key(name)` —— 规范键（唯一、可复算、不分表）；
2. `build_mapping(store)` —— 旧键 → 规范键的映射表，带来源与依据；
3. `report_conflicts(mapping)` —— 两类冲突：
     · 不同实体撞到同一个规范键（真冲突，必须人工裁决）
     · 同一实体有多个旧键（正常，但要收敛）
4. `apply_on_copy(src, dst, mapping)` —— **只在副本上**试跑重写；
5. `rollback(dst, backup)` —— 副本回滚。

## 为什么本批不迁移历史库

任务书 LINE E 明确：本批只完成设计、隔离验证和回滚方案，不直接迁移、
不执行 Schema 变更。所以 `apply_on_copy` 的写入目标是**交付目录下的副本**，
不是任何生产库或既有重放库。这一点由函数签名强制：必须显式传 dst。
"""

import json
import os
import re
import shutil
import sqlite3

CANON_VERSION = "p14-key-1"


def _norm(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (s or "").lower())


def canonical_key(name):
    """规范键：去符号、小写、去空格。

    与 `claims._norm` / `entities.normalize` 的**最终形态**保持一致，
    但显式去掉空格——`entities.normalize("Manchester City")` 是
    `"manchester city"`（带空格），而 claim 键是 `manchestercity`。
    两个归一化混用正是 PHASE-13 里 `westbromwichalbion` 永远解析不到的根因。
    """
    return _norm(name)


def _club_patterns():
    try:
        import event_aggregate as ea
        return list(getattr(ea, "_CLUB_PATTERNS", ()))
    except Exception:                            # noqa: BLE001
        return []


def _resolve_key(raw_key, store):
    """旧键 → 实体。返回 (entity_id, canonical_name, method)。

    两条路，顺序不能反：
      1. 规范键相等（`manchestercity` ↔ `Manchester City`）；
      2. 用产出该键的那条正则去匹配实体名（`mancity` ↔ `Manchester City`）。
    第二条是唯一的桥：短键和规范名之间没有字符串关系。
    """
    key = (raw_key or "").strip()
    if not key:
        return "", "", ""
    bare = key[2:] if key.startswith(("p:", "t:")) else key
    for e in store.entities(include_candidates=False):
        if canonical_key(e.get("canonical_name")) == canonical_key(bare):
            return e["entity_id"], e["canonical_name"], "KEY_EQUALS_CANONICAL"
    for pat, k in _club_patterns():
        if k != bare:
            continue
        try:
            rx = re.compile(r"\b" + pat + r"\b", re.I)
        except re.error:
            continue
        for e in store.entities("CLUB", include_candidates=False):
            names = [e.get("canonical_name") or ""]
            try:
                names += [str(x) for x in json.loads(e.get("aliases") or "[]")]
            except (TypeError, ValueError):
                pass
            if any(rx.search(n or "") for n in names):
                return e["entity_id"], e["canonical_name"], f"PATTERN:{pat}"
    return "", "", ""


def observed_keys(store):
    """库里出现过的所有主体键（claims.subject_key 去重）。"""
    rows = store._conn.execute(          # noqa: SLF001 —— 只读清单，不写
        "SELECT subject_key, COUNT(*) n FROM claims "
        "WHERE subject_key<>'' GROUP BY subject_key ORDER BY subject_key"
    ).fetchall()
    return [{"key": r[0], "claims": r[1]} for r in rows]


def report_conflicts(mapping, by_entity=None):
    """从映射表里读出两类冲突。

    独立成函数是为了能被单独测试：`build_mapping` 需要真实库才能跑，
    而"两个实体撞同一个规范键"这种情形在现有库里还没出现，只能构造验证。
    """
    seen, conflicts = {}, []
    for e in (mapping or []):
        seen.setdefault(e["new_key"], set()).add(e["entity_id"])
    for key, eids in seen.items():
        if len(eids) > 1:
            conflicts.append({"new_key": key, "entity_ids": sorted(eids),
                              "kind": "MULTI_ENTITY_SAME_KEY"})

    # 冲突 2：同一实体有多个旧键。不是错误，但需要收敛（否则 join 仍会漏）。
    by_entity = by_entity or {}
    multi = [{"entity_id": eid, "canonical_name": v["canonical_name"],
              "old_keys": sorted(v["old_keys"])}
             for eid, v in by_entity.items() if len(v["old_keys"]) > 1]
    return {"conflicts": conflicts, "multi_key_entities": multi}


def build_mapping(store):
    """旧键 → 规范键映射表 + 冲突报告。"""
    mapping, unmapped, by_entity = [], [], {}
    for item in observed_keys(store):
        eid, cname, method = _resolve_key(item["key"], store)
        if not eid:
            unmapped.append(item)
            continue
        entry = {"old_key": item["key"], "new_key": canonical_key(cname),
                 "canonical_name": cname, "entity_id": eid,
                 "method": method, "claims": item["claims"]}
        mapping.append(entry)
        by_entity.setdefault(eid, {"canonical_name": cname,
                                   "old_keys": []})["old_keys"].append(item["key"])

    rep = report_conflicts(mapping, by_entity)
    return {
        "version": CANON_VERSION,
        "mapping": mapping,
        "unmapped": unmapped,
        "conflicts": rep["conflicts"],
        "multi_key_entities": rep["multi_key_entities"],
        "stats": {
            "claimed_keys": len(mapping) + len(unmapped),
            "mapped": len(mapping),
            "unmapped": len(unmapped),
            "conflicts": len(rep["conflicts"]),
            "multi_key_entities": len(rep["multi_key_entities"]),
        },
    }


def simulate_rewrite(store, mapping):
    """在不写库的前提下，算出"如果按映射重写 claims 会发生什么"。

    返回每一条 claim 的新 claim_key、以及**会撞唯一约束**的组（说明这两条
    claim 会被迫合并——那是事实粒度问题，不是键问题，必须人工看）。
    """
    by_old = {m["old_key"]: m["new_key"] for m in mapping["mapping"]}
    rows = store._conn.execute(      # noqa: SLF001
        "SELECT claim_id, claim_key, subject_key, predicate FROM claims"
    ).fetchall()
    plan, buckets = [], {}
    for r in rows:
        cid, ckey, sk = r[0], r[1], r[2]
        new_sk = by_old.get(sk, sk)
        new_key = f"{new_sk}#{r[3] or ''}"
        plan.append({"claim_id": cid, "old_claim_key": ckey,
                     "new_claim_key": new_key,
                     "changed": new_key != ckey})
        buckets.setdefault(new_key, []).append(cid)
    collisions = [{"new_claim_key": k, "claim_ids": v}
                  for k, v in buckets.items() if len(v) > 1]
    return {
        "claims": len(plan),
        "changed": sum(1 for p in plan if p["changed"]),
        "collisions": collisions,
        "plan": plan,
    }


def apply_on_copy(src_db, dst_db, mapping, *, backup=True):
    """在**副本**上执行重写。src 只读，dst 是新建的副本。

    这不是迁移工具，是验证工具：它证明"映射 + 重写 + 引用保持 + 回滚"
    这条链在真实数据上可行，然后再决定要不要授权真正的迁移。
    """
    if os.path.abspath(src_db) == os.path.abspath(dst_db):
        raise ValueError("拒绝在源库上写：本批只允许在副本上验证")
    if os.path.exists(dst_db):
        os.remove(dst_db)
    shutil.copy2(src_db, dst_db)                 # 冷拷贝，源库不受影响

    con = sqlite3.connect(dst_db)
    con.row_factory = sqlite3.Row
    try:
        before = {r["claim_id"]: r["claim_key"] for r in
                  con.execute("SELECT claim_id, claim_key FROM claims")}
        by_old = {m["old_key"]: m["new_key"] for m in mapping["mapping"]}
        changed = skipped = 0
        with con:
            for cid, ckey in list(before.items()):
                row = con.execute(
                    "SELECT subject_key, predicate FROM claims WHERE claim_id=?",
                    (cid,)).fetchone()
                new_sk = by_old.get(row["subject_key"], row["subject_key"])
                new_key = f"{new_sk}#{row['predicate'] or ''}"
                if new_key == ckey:
                    continue
                try:
                    con.execute("UPDATE claims SET subject_key=?, claim_key=? "
                                "WHERE claim_id=?", (new_sk, new_key, cid))
                    changed += 1
                except sqlite3.IntegrityError:
                    # 唯一约束撞车 = 两条 claim 会变成同一条。
                    # 这里**不**合并（合并属于事实粒度决策），只统计并跳过。
                    skipped += 1
        after = {r["claim_id"]: r["claim_key"] for r in
                 con.execute("SELECT claim_id, claim_key FROM claims")}
        refs = {
            "claims": con.execute("SELECT COUNT(*) FROM claims").fetchone()[0],
            "evidence": con.execute("SELECT COUNT(*) FROM evidence").fetchone()[0],
            "clusters": con.execute("SELECT COUNT(*) FROM clusters").fetchone()[0],
            "event_claims": con.execute("SELECT COUNT(*) FROM event_claims").fetchone()[0],
            "orphan_evidence": con.execute(
                "SELECT COUNT(*) FROM evidence e LEFT JOIN claims c "
                "ON c.claim_id=e.claim_id WHERE c.claim_id IS NULL").fetchone()[0],
            "orphan_event_claims": con.execute(
                "SELECT COUNT(*) FROM event_claims ec LEFT JOIN claims c "
                "ON c.claim_id=ec.claim_id WHERE c.claim_id IS NULL").fetchone()[0],
        }
        return {"dst": dst_db, "changed": changed,
                "skipped_collision": skipped,
                "unchanged": len(before) - changed - skipped,
                "refs": refs,
                "sample": [{"claim_id": k, "old": before[k], "new": after[k]}
                           for k in list(before)[:5]]}
    finally:
        con.close()


def rollback(dst_db, backup_db):
    """回滚 = 用备份覆盖副本。生产库不参与。"""
    if not os.path.exists(backup_db):
        raise FileNotFoundError(backup_db)
    shutil.copy2(backup_db, dst_db)
    return {"restored_from": backup_db, "target": dst_db}
