"""FIO-PHASE-07 B 线｜Relationship 谓词覆盖率（FIO-P7-B-PREDICATE-COVERAGE-01）。

产出的是「为什么真实数据下 Relationship = 0」的可复算解释，以及一张
逐条人工复核表。核心不是把命中率算高，而是把**准确性**和命中率分开放。

指标定义（B3 七项，全部可复算）：
  谓词识别率        系统能给出非 OTHER 谓词的比例
  谓词映射命中率    系统谓词落在 CLAIM_TO_RELATION 里的比例
  正确映射率        映射命中 **且** 与人工标注同族的比例   ← 准确性
  有证据关系候选率  真实关系候选里，至少有 1 条池内记录能作证的比例
  Relationship 写入率 实际写进 relationships 的比例
  关系写入拒绝率    skipped / (written + skipped)
  错误关系率        映射命中但与人工标注不同族 / 映射命中数   ← 方向与类型错误

人工标注来自 manual_predicate_labels.py，与系统输出独立。
"""

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for p in (REPO, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import manual_predicate_labels as L                        # noqa: E402
import replay_engine as R                                  # noqa: E402

# 人工标注族 ↔ 系统谓词的对应关系（用于判定「映射是否**正确**」，
# 与「是否命中」分开算 —— 命中一个错的谓词比不命中更危险）
FAMILY_OF_SYSTEM = {
    "APPOINTMENT": "APPOINT", "CONTRACT": "RENEW", "TRANSFER": "TRANSFER",
    "DISCIPLINE": "SANCTION", "INJURY": "INJURY", "REFEREEING": "REFEREE",
    "REPRESENT": "REPRESENT",
}
FAMILY_OF_LABEL = {
    "APPOINTED": "APPOINT", "HOLDS_ROLE": "APPOINT", "LEFT_ROLE": "LEFT",
    "TRANSFER": "TRANSFER", "RENEWED": "RENEW", "CALLED_UP": "REPRESENT",
    "SANCTIONED": "SANCTION", "NO_RELATION": None,
}

# B2 候选谓词分类（方向敏感：LEFT_ROLE 与 APPOINTED 必须是两个谓词，
# 否则「离任」会被写成「就任」——本批实测确实发生了）
CANDIDATE_TAXONOMY = [
    ("APPOINTED", "X 就任 Y 的某职", "俱乐部/机构 → 人物"),
    ("LEFT_ROLE", "X 离任 Y 的某职", "人物 ↔ 俱乐部/机构（方向与 APPOINTED 相反）"),
    ("HOLDS_ROLE", "X 现任 Y 的某职（当前状态）", "人物 ↔ 俱乐部"),
    ("TRANSFER", "X 转会至 Y", "人物 → 俱乐部"),
    ("RENEWED", "X 与 Y 续约", "人物 ↔ 俱乐部"),
    ("CALLED_UP", "X 入选 Y 国家队", "人物 → 国家队"),
    ("SANCTIONED", "X 被 Y 处罚", "人物 → 机构"),
    ("INVESTIGATED", "X 正被 Y 调查", "人物/机构 → 机构"),
    ("ACQUIRED", "X 收购 Y", "机构 → 机构"),
    ("SPONSORED", "X 赞助 Y", "公司 → 俱乐部"),
    ("INJURED", "X 因伤缺阵", "人物 → 状态（客体可为空）"),
    ("REFEREED", "X 执法 Y 的比赛", "裁判 → 比赛"),
]


def run(source_ids, limit=10, timeout=20):
    import claims as C
    import entities as E
    import feed_registry as FR
    import intel_bridge as IB

    by = {f["source_id"]: f for f in FR.FEEDS}
    items = []
    for sid in source_ids:
        items.extend(R.fetch_source(by[sid], limit, timeout)["items_kept"])

    # 去重 + 逐条算系统谓词与人工标注
    seen, rows = set(), []
    for it in items:
        b = C.build(it["title"], it.get("desc", ""), domain=it.get("domain", ""))
        if b["claim_key"] in seen:
            continue
        seen.add(b["claim_key"])
        lab = L.label_of(it["title"])
        rows.append({"title": it["title"], "claim_key": b["claim_key"],
                     "url": it.get("url") or "",
                     "sys_predicate": b["predicate"],
                     "claim_type": b["claim_type"],
                     "subject_key": b["subject_key"],
                     "mapped": b["predicate"] in E.CLAIM_TO_RELATION,
                     "relation": E.CLAIM_TO_RELATION.get(b["predicate"]),
                     "label": lab[0] if lab else None,
                     "label_note": lab[1] if lab else "（未标注）"})

    # 有没有证据：把整池记录拿来逐条判，与生产口径一致（bot.py:4552）
    pool = [{"url": i["url"], "title": i["title"], "desc": i.get("desc", ""),
             "domain": i.get("domain", "")} for i in items]
    for r in rows:
        claim = C.build(r["title"], "", domain="")
        bases, other_bases = [], []
        for rec in pool:
            v = IB._evidence_basis(claim, rec)
            if v:
                bases.append(v[0])
                # 除原文之外的第二条来源才算独立佐证。
                # 主张是从那条报道里抽出来的，「它出现在自己的原文里」不是佐证。
                if rec["url"] and rec["url"] != r["url"]:
                    other_bases.append(v[0])
        r["evidence_bases"] = bases
        # 「有证据」必须区分内容依据与同媒体报道。
        # 只要 SAME_DOMAIN 就算有证据的话，任何断言都「100% 有证据」——
        # 因为同媒体的无关稿子也会给 NEUTRAL。这个数字好看但没意义。
        content = [b for b in bases
                   if b in ("ORIGIN_TEXT", "SUBJECT_MATCH",
                            "SUBJECT_OPPOSITE_POLARITY")]
        r["content_bases"] = content
        r["other_content_bases"] = [b for b in other_bases
                                    if b in ("ORIGIN_TEXT", "SUBJECT_MATCH",
                                             "SUBJECT_OPPOSITE_POLARITY")]
        r["has_evidence"] = bool(content)
        r["has_corroboration"] = bool(r["other_content_bases"])
        r["same_domain_only"] = bool(bases) and not content
        r["best_basis"] = ("ORIGIN_TEXT" if "ORIGIN_TEXT" in content else
                           (content[0] if content else
                            ("SAME_DOMAIN" if bases else None)))

    # 实际写库数
    res = R.run(source_ids, limit=limit, timeout=timeout)
    written = res["chain"]["relationships"]
    skipped = res["stats"].get("relationships_skipped", 0)
    return {"rows": rows, "written": written, "skipped": skipped,
            "pool": len(pool), "chain": res["chain"]}


def metrics(d):
    rows = d["rows"]
    n = len(rows)
    recognized = [r for r in rows if r["sys_predicate"] not in ("OTHER", "", None)]
    mapped = [r for r in rows if r["mapped"]]
    rel_cand = [r for r in rows if r["label"] and r["label"] != "NO_RELATION"]
    correct = []
    wrong = []
    for r in mapped:
        sf = FAMILY_OF_SYSTEM.get(r["sys_predicate"])
        lf = FAMILY_OF_LABEL.get(r["label"]) if r["label"] else None
        if lf and sf == lf:
            correct.append(r)
        else:
            wrong.append(r)
    cand_with_ev = [r for r in rel_cand if r["has_evidence"]]
    cand_corrob = [r for r in rel_cand if r["has_corroboration"]]
    cand_same_only = [r for r in rel_cand if r["same_domain_only"]]
    mapped_with_ev = [r for r in mapped if r["has_evidence"]]
    pct = lambda a, b: round(100.0 * a / b, 1) if b else 0.0
    return {
        "n": n,
        "predicate_recognized": (len(recognized), pct(len(recognized), n)),
        "predicate_mapped": (len(mapped), pct(len(mapped), n)),
        "mapped_correct": (len(correct), pct(len(correct), n)),
        "mapped_wrong": (len(wrong), pct(len(wrong), len(mapped))),
        "relation_candidates": (len(rel_cand), pct(len(rel_cand), n)),
        "candidates_with_evidence": (len(cand_with_ev),
                                     pct(len(cand_with_ev), len(rel_cand))),
        "candidates_same_domain_only": (len(cand_same_only),
                                        pct(len(cand_same_only), len(rel_cand))),
        "candidates_corroborated": (len(cand_corrob),
                                    pct(len(cand_corrob), len(rel_cand))),
        "mapped_with_evidence": (len(mapped_with_ev), pct(len(mapped_with_ev), n)),
        "written": (d["written"], pct(d["written"], n)),
        "skip_rate": (d["skipped"], pct(d["skipped"], d["skipped"] + d["written"])),
        "other_ratio": (n - len(recognized), pct(n - len(recognized), n)),
    }


def report(d):
    rows = d["rows"]
    m = metrics(d)
    print("=" * 108)
    print("Relationship 谓词覆盖率（真实数据）")
    print("=" * 108)
    print("候选池 %d 条 ｜ 去重后断言 %d 条" % (d["pool"], m["n"]))
    print()
    print("%-26s %s" % ("指标", "值"))
    print("-" * 108)
    print("%-26s %3d 条  %5.1f%%" % ("① 谓词识别率（非 OTHER）", *m["predicate_recognized"]))
    print("%-26s %3d 条  %5.1f%%" % ("② 谓词映射命中率", *m["predicate_mapped"]))
    print("%-26s %3d 条  %5.1f%%   ← 与人工标注同族" % ("③ 正确映射率（准确性）",
                                                    *m["mapped_correct"]))
    print("%-26s %3d 条  %5.1f%%   ← 命中但错（方向/类型）" % ("④ 错误映射率",
                                                        m["mapped_wrong"][0],
                                                        m["mapped_wrong"][1]))
    print("%-26s %3d 条  %5.1f%%   ← 人工判为真实关系" % ("⑤ 有证据关系候选率",
                                                    m["relation_candidates"][0],
                                                    m["relation_candidates"][1]))
    print("%-26s %3d 条  %5.1f%%   ← 候选里至少一条**内容**依据"
          % ("   其中：有内容依据", *m["candidates_with_evidence"]))
    print("%-26s %3d 条  %5.1f%%   ← 除原文外的第二条独立来源"
          % ("   其中：有独立佐证", *m["candidates_corroborated"]))
    print("%-26s %3d 条  %5.1f%%   ← 只有同媒体、无内容依据"
          % ("   其中：仅同媒体", *m["candidates_same_domain_only"]))
    print("%-26s %3d 条  %5.1f%%" % ("⑥ Relationship 实际写入率", *m["written"]))
    print("%-26s %3d 次  %5.1f%%" % ("⑦ 关系写入拒绝率（skipped 占比）", *m["skip_rate"]))
    print("%-26s %3d 条  %5.1f%%" % ("⑧ OTHER 比例", *m["other_ratio"]))
    print()
    print("逐条复核表（人工标注 ≠ 系统输出，两者并排才看得出问题）")
    print("-" * 108)
    print("%-42s %-12s %-12s %-6s %-4s %s"
          % ("标题（截断）", "系统谓词", "人工标注", "映射", "证据", "备注"))
    print("-" * 108)
    for r in rows:
        flag = ""
        if r["mapped"] and r["label"] and FAMILY_OF_SYSTEM.get(r["sys_predicate"]) \
                != FAMILY_OF_LABEL.get(r["label"]):
            flag = "  ✗错判"
        print("%-42s %-12s %-12s %-6s %-4s %s%s"
              % (r["title"][:40], r["sys_predicate"], r["label"] or "-",
                 "Y" if r["mapped"] else "n",
                 "Y" if r["has_evidence"] else "n",
                 (r["label_note"] or "")[:26], flag))
    print("-" * 108)
    print()
    print("B2 候选谓词分类（**提案**，未写入正式枚举）")
    print("-" * 108)
    print("%-16s %-34s %s" % ("谓词", "语义（方向敏感）", "连接类型"))
    for name, sem, types in CANDIDATE_TAXONOMY:
        print("%-16s %-34s %s" % (name, sem, types))
    print()
    print("现有正式映射（entities.CLAIM_TO_RELATION，7 项，未改动）")
    import entities as E
    for k, v in E.CLAIM_TO_RELATION.items():
        print("  %-14s -> %s" % (k, v))
    print()
    print("---- JSON ----")
    print(json.dumps({"metrics": m, "rows": rows,
                      "candidate_taxonomy": CANDIDATE_TAXONOMY},
                     ensure_ascii=False, indent=1, default=str))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default="bbc_football,skysports_news,"
                                        "thesun_football,dailymail_football")
    ap.add_argument("--limit", type=int, default=10)
    a = ap.parse_args()
    d = run([s.strip() for s in a.sources.split(",") if s.strip()], a.limit)
    report(d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
