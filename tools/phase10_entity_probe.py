"""PHASE-10 LINE C：实体解析实证分析。

把真实 RSS 标题喂给当前 entities.detect() 与 link_text()，
统计人物/俱乐部识别覆盖率，并对照人工标注的黄金答案。
"""
import json
import pathlib
import re
import sys

sys.path.insert(0, r"D:/yuewei-intelligence-dev")
import entities as E  # noqa: E402

LEDGER = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-10-EXECUTION-01/evidence/real_sources/real_source_ledger_raw.json")
records = json.loads(LEDGER.read_text(encoding="utf-8"))

# 种子人物（从 entities.SEED_ENTITIES 提取）
SEED_PERSON = {name for t, name, a in E.SEED_ENTITIES if t == "PERSON"}
SEED_PERSON_ALIASES = set()
for t, name, aliases in E.SEED_ENTITIES:
    if t in ("PERSON", "REFEREE", "AGENT"):
        SEED_PERSON_ALIASES.add(name.lower())
        for a in aliases:
            SEED_PERSON_ALIASES.add(a.lower())
SEED_CLUB = {name for t, name, a in E.SEED_ENTITIES if t == "CLUB"}
SEED_CLUB_ALIASES = set()
for t, name, aliases in E.SEED_ENTITIES:
    if t == "CLUB":
        SEED_CLUB_ALIASES.add(name.lower())
        for a in aliases:
            SEED_CLUB_ALIASES.add(a.lower())

rows = []
print("=== 实体解析覆盖分析（前 80 条标题）===")
for r in records[:80]:
    title = r["title"]
    det = E.detect(title)
    persons = [d for d in det if d["type"] in ("PERSON", "REFEREE", "AGENT")]
    clubs = [d for d in det if d["type"] == "CLUB"]
    # 命中种子与否
    hit_person_seed = [p["canonical"] for p in persons if p.get("canonical")]
    rows.append({
        "title": title, "feed": r["feed"],
        "detect_persons": [p["name"] for p in persons],
        "detect_persons_canonical": [p.get("canonical") for p in persons],
        "detect_clubs": [c["name"] for c in clubs],
        "n_persons": len(persons), "n_clubs": len(clubs),
    })

# 统计
n_with_person = sum(1 for x in rows if x["n_persons"] > 0)
n_with_club = sum(1 for x in rows if x["n_clubs"] > 0)
n_seed_person_hit = sum(1 for x in rows if any(
    (c or "").lower() in SEED_PERSON_ALIASES for c in x["detect_persons_canonical"]))
print(f"\n总样本 {len(rows)} 条标题")
print(f"检出至少 1 个人物: {n_with_person} ({n_with_person/len(rows)*100:.0f}%)")
print(f"检出至少 1 个俱乐部: {n_with_club} ({n_with_club/len(rows)*100:.0f}%)")
print(f"检出人物中命中种子别名: {n_seed_person_hit} 条标题")

# 输出 CSV 数据集
out = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-10-EXECUTION-01/datasets/entity_detect_probe.csv")
lines = ["title,feed,n_persons,n_clubs,detect_persons,detect_clubs"]
for x in rows:
    lines.append(",".join([
        f'"{x["title"]}"', x["feed"], str(x["n_persons"]), str(x["n_clubs"]),
        f'"{"|".join(x["detect_persons"])}"',
        f'"{"|".join(x["detect_clubs"])}"',
    ]))
out.write_text("\n".join(lines), encoding="utf-8")
print(f"\n已写出 {out}")
