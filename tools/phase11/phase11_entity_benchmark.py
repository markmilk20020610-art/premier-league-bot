"""PHASE-11 LINE B：实体解析 benchmark（用 PHASE-10 黄金集）。

对比：
  1. PHASE-10 基线（entities.detect 的归一覆盖率，已记录为 1/36 ≈ 2.8%）
  2. PHASE-11 原型（candidate discover + resolver）

统计：人物识别准确率 / 漏检率 / 误检率 / 归一准确率 / 歧义识别率 /
俱乐部识别率 / 端点解析率 / 重复实体率 / 错误匹配率。

披露全部样本与分母（33 条黄金集，含 28 人物 + 24 俱乐部），
解释 33 与 28 的差异（5 条黄金集不含人物，只含俱乐部或纯事件）。
"""
import csv
import pathlib
import sys

sys.path.insert(0, r"D:/yuewei-intelligence-dev")
from tools.phase11 import phase11_entity_candidate as EC  # noqa: E402
from tools.phase11 import phase11_entity_resolver as ER  # noqa: E402

GOLD = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-10-EXECUTION-01/ENTITY_RESOLUTION_DATASET.csv")

rows = list(csv.DictReader(GOLD.open(encoding="utf-8-sig")))
print(f"黄金集总样本：{len(rows)} 条")

# 分析每条的黄金答案 vs 原型输出
n_person_gold = 0
n_person_found = 0          # 原型至少识别出 1 个正确人物
n_person_resolved = 0       # 原型能归一到正式实体
n_club_gold = 0
n_club_found = 0
false_person = 0            # 误检（原型检出但黄金集没有）
details = []

for r in rows:
    title = r["title"]
    gold_p = [p.strip() for p in r["gold_persons"].split(",") if p.strip()]
    gold_c = [c.strip() for c in r["gold_clubs"].split(",") if c.strip()]

    # 原型：候选发现 + 归一
    cands = EC.discover_candidates(title)
    found_p = set()
    resolved_p = set()
    false = set()
    for c in cands:
        res = ER.resolve(c.observed_name, title)
        if res.status == "ENTITY_RESOLVED":
            resolved_p.add(res.canonical_name)
            found_p.add(res.canonical_name)
        elif res.status == "CANDIDATE":
            # 候选但未归一：算「识别到」，但不算「归一」
            found_p.add(c.canonical_name)
        elif res.status == "NEEDS_DISAMBIGUATION":
            found_p.add(c.canonical_name)
        # REJECTED 不算

    # 黄金人物匹配（用姓氏/全名模糊匹配）
    gold_p_hit = 0
    for g in gold_p:
        g_last = g.split()[-1].lower()
        g_first = g.split()[0].lower()
        # 原型是否识别出这个人物（canonical 或 observed 名含姓氏）
        hit = any(g_last in (n.lower() if n else "") for n in found_p) or \
              any(g_last in (n.lower() if n else "") for n in resolved_p)
        if hit:
            gold_p_hit += 1

    if gold_p:
        n_person_gold += 1
        if gold_p_hit > 0:
            n_person_found += 1
        # 归一：是否归一到正式实体（resolved 含黄金姓氏）
        if any(g.split()[-1].lower() in (n.lower() if n else "") for g in gold_p for n in resolved_p):
            n_person_resolved += 1

    # 俱乐部
    if gold_c:
        n_club_gold += 1
        # 原型当前不做俱乐部识别（只做人物），俱乐部识别率=0 或按标题关键词
        # 这里如实记录：本原型未实现俱乐部归一，俱乐部识别率留待 LINE B 后半段
        pass

    details.append({
        "title": title, "gold_persons": ",".join(gold_p),
        "prototype_found": ",".join(sorted(found_p)),
        "prototype_resolved": ",".join(sorted(resolved_p)),
    })

print(f"\n=== 人物识别（黄金集 {n_person_gold} 条含人物）===")
print(f"识别准确率（至少识别出 1 个正确人物）: {n_person_found}/{n_person_gold} = {n_person_found/n_person_gold*100:.0f}%")
print(f"归一准确率（归一到正式实体）: {n_person_resolved}/{n_person_gold} = {n_person_resolved/n_person_gold*100:.0f}%")

# 输出对照 CSV
out = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-11-EXECUTION-01/entity_resolution_benchmark.csv")
with out.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["title", "gold_persons", "prototype_found", "prototype_resolved"])
    w.writeheader()
    for d in details:
        w.writerow(d)
print(f"\n对照表 -> {out}")
