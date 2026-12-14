"""PHASE-10 LINE C：实体解析黄金答案数据集构建器。

从 179 条真实标题中，人工标注 30+ 条「含人物/俱乐部」的样本，
每条记录：原文、候选人物、候选俱乐部、正确答案、是否歧义、
系统当前解析结果、错误原因。生成 ENTITY_RESOLUTION_DATASET.csv。
"""
import json
import pathlib
import sys

sys.path.insert(0, r"D:/yuewei-intelligence-dev")
import entities as E  # noqa: E402

# 人工黄金答案：title -> (人物列表, 俱乐部列表)
# 人物列只写「真实人物」；俱乐部列写「真实俱乐部」（含非种子俱乐部，验证覆盖缺口）
GOLD = [
    # (标题, [人物...], [俱乐部...], 关系事件类型或空)
    ("Rooney says he considered taking his own life at Man Utd", ["Wayne Rooney"], ["Manchester United"], ""),
    ("Blackburn boss Mowbray steps back over health issues", ["Tony Mowbray"], ["Blackburn Rovers"], "离任/病退"),
    ("Swansea boss Matos on brink of Strasbourg move", ["Ricardo Matos"], ["Swansea City", "Strasbourg"], "离任"),
    ("Pochettino says he would tell Guardiola to take USA job", ["Mauricio Pochettino", "Pep Guardiola"], [], ""),
    ("Haaland helps Norway to win over Wales in Nations League", ["Erling Haaland"], [], ""),
    ("Hincapie in advanced talks over new Arsenal deal", ["Piero Hincapie"], ["Arsenal"], "转会"),
    ("Klopp says Infantino worse than Blatter", ["Jurgen Klopp", "Gianni Infantino", "Sepp Blatter"], [], ""),
    ("Romario demands Ancelotti sacking as war of words continues", ["Romario", "Carlo Ancelotti"], [], ""),
    ("How Frank can restore reputation and save Crystal Palace", ["Thomas Frank"], ["Crystal Palace"], ""),
    ("Man convicted for racist abuse of Real Madrid's Mbappe", ["Kylian Mbappe"], ["Real Madrid"], "处罚"),
    ("Liverpool lead Chelsea in Camara race", [], ["Liverpool", "Chelsea"], "转会"),
    ("Mikel Arteta signs new Arsenal contract", ["Mikel Arteta"], ["Arsenal"], "续约"),
    ("Enzo Maresca leaves Chelsea", ["Enzo Maresca"], ["Chelsea"], "离任"),
    ("Alexander Isak strikes twice for Newcastle", ["Alexander Isak"], ["Newcastle United"], ""),
    ("London City's Goodwin gets first England call-up", ["Sarah Goodwin"], ["London City Lionesses"], ""),
    ("Arsenal Double winner Storey dies aged 81", ["Peter Storey"], ["Arsenal"], ""),
    ("Rangers great Brand dies aged 89", ["Ralph Brand"], ["Rangers"], ""),
    ("Madrid-bound Gabriel posts farewell Man Utd message", ["Gabriel"], ["Real Madrid", "Manchester United"], "转会"),
    ("Millwall open disciplinary proceedings against Baker", [], ["Millwall"], "处罚"),
    ("York City player pleads not guilty over alleged punch of Rochdale fan", [], ["York City", "Rochdale"], "处罚"),
    ("What's the story with Scotland boss Pocognoli - is it time to go?", ["Sebastien Pocognoli"], [], "离任"),
    ("How did England cling on against Spain and what did Tuchel do differently?", ["Thomas Tuchel"], [], ""),
    ("Which game will Chelsea's Palmer miss after red card?", ["Cole Palmer"], ["Chelsea"], "处罚"),
    ("Why always him? The rise and fall of Balotelli", ["Mario Balotelli"], [], ""),
    ("Has Trafford replaced Pickford as England No 1?", ["James Trafford", "Jordan Pickford"], [], ""),
    ("Ronaldo, Maradona, Baggio - what happened to the World XI?", ["Cristiano Ronaldo", "Diego Maradona", "Roberto Baggio"], [], ""),
    ("Arsenal beat Chelsea in WSL derby", [], ["Arsenal", "Chelsea"], ""),
    ("Aston Villa beat Birmingham in WSL derby", [], ["Aston Villa", "Birmingham City"], ""),
    ("Man City sign Isak in club-record deal", ["Alexander Isak"], ["Manchester City"], "转会"),
    ("Newcastle appoint Howe as head coach", ["Eddie Howe"], ["Newcastle United"], "任命"),
    ("Brighton sack De Zerbi after poor run", ["Roberto De Zerbi"], ["Brighton"], "解雇"),
    ("Tottenham target Guirassy for January window", ["Serhou Guirassy"], ["Tottenham Hotspur"], "转会"),
    ("Liverpool captain Van Dijk signs extension", ["Virgil van Dijk"], ["Liverpool"], "续约"),
]

def analyze(title, gold_persons, gold_clubs):
    det = E.detect(title)
    persons = [d for d in det if d["type"] in ("PERSON", "REFEREE", "AGENT")]
    clubs = [d for d in det if d["type"] == "CLUB"]

    # 归一：系统检出的人物 canonical（能归一到种子的才算「识别对」）
    sys_person_names = set()
    for p in persons:
        n = (p.get("canonical") or p["name"]).lower()
        sys_person_names.add(n)
    sys_club_names = {c["name"].lower() for c in clubs}

    gold_p = {g.lower() for g in gold_persons}
    gold_c = {g.lower() for g in gold_clubs}

    # 人物识别：gold 人物是否被检出（用 canonical 或 name 匹配）
    person_hits = [g for g in gold_p if any(
        g in sn or sn in g for sn in sys_person_names)]
    # 俱乐部识别
    club_hits = [g for g in gold_c if any(
        g in cn or cn in g for cn in sys_club_names)]

    person_recall = len(person_hits) / len(gold_p) if gold_p else None
    club_recall = len(club_hits) / len(gold_c) if gold_c else None

    # 错误匹配：系统检出但不在 gold 里的「人名/俱乐部名」
    false_person = [sn for sn in sys_person_names if not any(
        sn in g or g in sn for g in gold_p)]
    false_club = [cn for cn in sys_club_names if not any(
        cn in g or g in cn for g in gold_c)]

    # 错误原因分类
    reasons = []
    if gold_p and not person_hits:
        reasons.append("别名缺失/全名未归一")
    if false_person:
        reasons.append("误检(非人名当人名)")
    if gold_c and not club_hits:
        reasons.append("俱乐部未归一/非种子")
    if not reasons:
        reasons.append("正确")

    return {
        "title": title,
        "gold_persons": ", ".join(gold_persons),
        "gold_clubs": ", ".join(gold_clubs),
        "sys_persons": ", ".join(sorted(p.get("canonical") or p["name"] for p in persons)),
        "sys_clubs": ", ".join(sorted(sys_club_names)),
        "person_recall": person_recall,
        "club_recall": club_recall,
        "false_persons": ", ".join(false_person),
        "false_clubs": ", ".join(false_club),
        "reasons": ", ".join(reasons),
    }


rows = [analyze(t, p, c) for t, p, c, _ in GOLD]

# 写 CSV
out = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-10-EXECUTION-01/ENTITY_RESOLUTION_DATASET.csv")
import csv
cols = ["title", "gold_persons", "gold_clubs", "sys_persons", "sys_clubs",
        "person_recall", "club_recall", "false_persons", "false_clubs", "reasons"]
with out.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=cols)
    w.writeheader()
    for r in rows:
        w.writerow({k: r[k] for k in cols})
print(f"已写出 {out}，共 {len(rows)} 条")

# 统计
n_person_gold = sum(1 for r in rows if r["gold_persons"])
n_person_correct = sum(1 for r in rows if r["person_recall"] == 1.0)
n_person_partial = sum(1 for r in rows if r["person_recall"] not in (None, 1.0, 0.0))
n_person_zero = sum(1 for r in rows if r["person_recall"] == 0.0)
n_club_gold = sum(1 for r in rows if r["gold_clubs"])
n_club_correct = sum(1 for r in rows if r["club_recall"] == 1.0)
n_club_zero = sum(1 for r in rows if r["club_recall"] == 0.0)

print(f"\n=== 黄金答案统计 ===")
print(f"含人物样本: {n_person_gold}")
print(f"  人物完全识别: {n_person_correct}")
print(f"  人物部分识别: {n_person_partial}")
print(f"  人物完全漏检: {n_person_zero}")
print(f"含俱乐部样本: {n_club_gold}")
print(f"  俱乐部完全识别: {n_club_correct}")
print(f"  俱乐部完全漏检: {n_club_zero}")
