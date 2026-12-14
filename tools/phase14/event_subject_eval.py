"""LINE C 评估：在冻结黄金集上跑新的主体判定，并与 PHASE-13 旧判定对照。

用法：
    python tools/phase14/event_subject_eval.py --out <json> --md <txt>

输入：
    黄金集  deliverables/FIO-PHASE-14-EXECUTION-01/golden/event_subject_golden.json
    正文    deliverables/FIO-PHASE-14-EXECUTION-01/queries/events_49_bodies.json
    旧判定  deliverables/FIO-PHASE-14-EXECUTION-01/queries/events_49_raw.json

输出必须分开列示：
    · 覆盖率（有判定/全部）
    · 严格准确率（判对/有判定；LOW 置信度人工标签不计入分母，单独列示）
    · UNKNOWN 处理正确率
    · 各角色 Precision / Recall / F1（样本量不足处明确标注）
"""

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import event_aggregate as ea          # noqa: E402
import event_subject as es           # noqa: E402

DELIV = os.path.join(os.path.dirname(ROOT), "英超", "deliverables",
                     "FIO-PHASE-14-EXECUTION-01")


def _n(s):
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _club_keys(text):
    try:
        return {str(k) for k in (ea._clubs(text or "") or ())}
    except Exception:                                  # noqa: BLE001
        return set()


def same_subject(got, want, got_type="", want_type=""):
    """两个写法是否指同一主体。裁定顺序：字符串 → 俱乐部键 → 分词包含。"""
    a, b = _n(got), _n(want)
    if not a or not b:
        return a == b
    if a == b:
        return True
    ka, kb = _club_keys(got), _club_keys(want)
    if ka and kb and (ka & kb):
        return True
    if len(a) >= 5 and len(b) >= 5 and (a in b or b in a):
        return True
    # 名字的部分匹配：`Bilkul Football` vs `Bilkul`，`South Africa Rugby` vs `South Africa`
    ta = {t for t in re.split(r"\s+", (got or "").lower()) if len(t) >= 4}
    tb = {t for t in re.split(r"\s+", (want or "").lower()) if len(t) >= 4}
    if ta and tb and len(ta & tb) >= 1 and (got_type == want_type):
        return True
    return False


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def evaluate(golden, bodies, old):
    rows = []
    body_by_id = {b["event_id"]: b.get("body_head") or "" for b in bodies}
    old_by_id = {o["event_id"]: o.get("old_surface") or "" for o in old}

    for g in golden["events"]:
        eid = g["event_id"]
        body = body_by_id.get(eid, "")
        got = es.determine(g["title"], body)
        if g["surface"] == "UNKNOWN":
            # 金标是"判不出主体"，新判定同样不给出主体才算对
            ok = not got["subject_surface"] or got["subject_surface"] == "UNKNOWN"
        else:
            ok = same_subject(got["subject_surface"], g["surface"],
                              got["subject_type"], g["type"])
        if g["surface"] == "UNKNOWN":
            old_ok = not (old_by_id.get(eid) or "")
        else:
            old_ok = same_subject(old_by_id.get(eid, ""), g["surface"])
        rows.append({
            "event_id": eid,
            "title": g["title"],
            "golden_surface": g["surface"],
            "golden_type": g["type"],
            "golden_confidence": g["confidence"],
            "new_surface": got["subject_surface"],
            "new_type": got["subject_type"],
            "new_basis": got["basis"],
            "new_confidence": got["confidence"],
            "ok": ok,
            "old_surface": old_by_id.get(eid, ""),
            "old_ok": old_ok,
            "has_body": bool(body),
        })
    return rows


def metrics(rows):
    total = len(rows)
    judged = [r for r in rows if r["golden_surface"] != "UNKNOWN"]
    # 严格分母：有明确标签且人工置信度不是 LOW
    strict = [r for r in judged if r["golden_confidence"] != "LOW"]
    low = [r for r in judged if r["golden_confidence"] == "LOW"]
    unknown_rows = [r for r in rows if r["golden_surface"] == "UNKNOWN"]

    out = {
        "total": total,
        "golden_subject_total": len(judged),
        "golden_unknown_total": len(unknown_rows),
        "strict_denominator": len(strict),
        "low_confidence_excluded": len(low),
        "new_correct_strict": sum(1 for r in strict if r["ok"]),
        "new_strict_accuracy": (sum(1 for r in strict if r["ok"]) / len(strict)
                                if strict else 0.0),
        "old_correct_strict": sum(1 for r in strict if r["old_ok"]),
        "old_strict_accuracy": (sum(1 for r in strict if r["old_ok"]) / len(strict)
                                if strict else 0.0),
        "new_correct_all_judged": sum(1 for r in judged if r["ok"]),
        "new_accuracy_all_judged": (sum(1 for r in judged if r["ok"]) / len(judged)
                                    if judged else 0.0),
        "old_accuracy_all_judged": (sum(1 for r in judged if r["old_ok"]) / len(judged)
                                    if judged else 0.0),
        "new_unknown_correct": sum(1 for r in unknown_rows
                                   if r["new_surface"] in ("", "UNKNOWN")),
        "new_unknown_total": len(unknown_rows),
        "new_coverage": (sum(1 for r in rows if r["new_surface"]) / total),
        "new_wrong_mount": sum(1 for r in rows
                               if r["new_surface"] and not r["ok"]),
        "wrong_mount_rate": (sum(1 for r in rows if r["new_surface"] and not r["ok"])
                             / max(1, sum(1 for r in rows if r["new_surface"]))),
        "low_detail": [{"event_id": r["event_id"], "golden": r["golden_surface"],
                        "new": r["new_surface"], "ok": r["ok"]} for r in low],
    }

    # 角色级 P/R/F1（样本量小，逐条列样本数）
    roles = ("SUBJECT", "PARTICIPANT", "MENTIONED", "CLUB", "ORGANIZATION")
    per_role = {}
    for role in roles:
        tp = fp = fn = 0
        for r in rows:
            want_subject = r["golden_surface"] != "UNKNOWN"
            # 金标只标注了主体，其余实体的角色没有逐条人工标注 →
            # 这里只能计算 SUBJECT 角色的 P/R/F1，其余角色列为"无金标"
            if role != "SUBJECT":
                continue
            got = bool(r["new_surface"])
            if want_subject and got and r["ok"]:
                tp += 1
            elif want_subject and got and not r["ok"]:
                fp += 1
            elif want_subject and not got:
                fn += 1
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        per_role[role] = {"tp": tp, "fp": fp, "fn": fn, "precision": precision,
                          "recall": recall, "f1": f1,
                          "note": "金标仅标注主体，其余角色的金标缺失" if role != "SUBJECT" else ""}
    out["per_role"] = per_role
    return out


def mount_metrics(rows, db):
    """正式 Entity 挂载率：判出来的写法里，多少能挂到**正式**实体上。

    与准确率是两件事：判对了但实体还没审批，挂不上；判错了却撞上正式别名，
    会挂错。所以三个数字必须分开报（准确率 / 挂载率 / 错误挂载率）。
    """
    if not db or not os.path.exists(db):
        return {"available": False, "reason": f"库不存在：{db}"}
    import entity_resolve
    import intel_store
    surfaces = [r["new_surface"] for r in rows if r["new_surface"]]
    store = intel_store.open_store(db)
    try:
        got = entity_resolve.mount_rate(store, surfaces)
    finally:
        store.close()
    got["available"] = True
    got["db"] = db
    # 判错却挂上正式实体的，单独计数（这是最贵的错误）
    wrong = {r["new_surface"] for r in rows if r["new_surface"] and not r["ok"]}
    got["wrong_surfaces"] = sorted(wrong)
    got["wrong_mounted"] = [d for d in got["detail"]
                            if d["surface"] in wrong and d["status"] == "FORMAL"]
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=os.path.join(DELIV, "golden",
                                                     "event_subject_golden.json"))
    ap.add_argument("--bodies", default=os.path.join(DELIV, "queries",
                                                     "events_49_bodies.json"))
    ap.add_argument("--old", default=os.path.join(DELIV, "queries",
                                                  "events_49_raw.json"))
    ap.add_argument("--db", default=os.path.join(DELIV, "db", "chain14.db"))
    ap.add_argument("--out", default="")
    ap.add_argument("--md", default="")
    args = ap.parse_args()

    golden = load(args.golden)
    bodies = load(args.bodies) if os.path.exists(args.bodies) else []
    old = load(args.old) if os.path.exists(args.old) else []
    rows = evaluate(golden, bodies, old)
    m = metrics(rows)
    m["mount"] = mount_metrics(rows, args.db)

    result = {"metrics": m, "rows": rows}
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)

    lines = []
    lines.append("LINE C 主体判定评估（冻结黄金集）")
    lines.append("=" * 78)
    lines.append(f"样本总数 ................... {m['total']}")
    lines.append(f"金标有主体 ................. {m['golden_subject_total']}")
    lines.append(f"金标 UNKNOWN ............... {m['golden_unknown_total']}")
    lines.append(f"严格分母（去 LOW 置信）..... {m['strict_denominator']}")
    lines.append(f"新判定严格准确率 ........... {m['new_correct_strict']}/{m['strict_denominator']} = {m['new_strict_accuracy']*100:.2f}%")
    lines.append(f"旧判定严格准确率 ........... {m['old_correct_strict']}/{m['strict_denominator']} = {m['old_strict_accuracy']*100:.2f}%")
    lines.append(f"新判定全量准确率 ........... {m['new_correct_all_judged']}/{m['golden_subject_total']} = {m['new_accuracy_all_judged']*100:.2f}%")
    lines.append(f"UNKNOWN 处理正确 ........... {m['new_unknown_correct']}/{m['new_unknown_total']}")
    lines.append(f"覆盖率（有判定/49）......... {m['new_coverage']*100:.2f}%")
    lines.append(f"错误主体挂载率 ............. {m['wrong_mount_rate']*100:.2f}%")
    mo = m.get("mount") or {}
    if mo.get("available"):
        lines.append(f"正式Entity挂载率 ........... {mo['formal']}/{mo['total']} = "
                     f"{mo['rate']*100:.2f}%（候选 {mo['candidate']} / 未命中 {mo['unknown']}）")
        lines.append(f"判错却挂上正式实体 ......... {len(mo['wrong_mounted'])}"
                     f" {[d['surface'] for d in mo['wrong_mounted']][:5]}")
    else:
        lines.append(f"正式Entity挂载率 ........... 未计算（{mo.get('reason')}）")
    lines.append("")
    lines.append("逐条：")
    for r in rows:
        flag = "OK " if r["ok"] else ("MISS" if not r["new_surface"] else "WRONG")
        lines.append(f"  {r['event_id']} {flag:5} golden={r['golden_surface'][:26]:26} "
                     f"new={r['new_surface'][:26]:26} old={r['old_surface'][:20]:20} "
                     f"basis={r['new_basis'][:34]}")
    lines.append("")
    lines.append("角色指标（金标只标注主体，其余角色无金标）：")
    for role, v in m["per_role"].items():
        lines.append(f"  {role:13} P={v['precision']:.2f} R={v['recall']:.2f} "
                     f"F1={v['f1']:.2f} tp={v['tp']} fp={v['fp']} fn={v['fn']} {v['note']}")
    text = "\n".join(lines)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
