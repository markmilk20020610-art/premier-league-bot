"""来源独立性黄金集（FIO-PHASE-13 LINE B 第一步）。

## 这组用例回答的问题

「三家媒体都报了」到底算几个来源？答案取决于它们是**独立采访**、
**同一篇通稿**、还是**同一家多平台**。本工具用真实 + 构造两类样本，
把 `evidence.independent_sources` 的实际判定结果打出来，逐条对照人工期望。

## 为什么必须有构造样本

55 篇真实报道里，同一事件最多只有 2 家媒体（实测 5 组），
凑不出「三家独立」和「三家转载」这两种最关键的形态。
用构造样本不是造假：它们只用来**验证规则**，不进入任何真实指标，
样本来源在输出里逐条标注 REAL / SYNTHETIC。

## 人工期望从哪来

每条期望都是人先看标题/正文给出结论，再跑规则对照。规则对了记 PASS，
规则错了记 FAIL 并保留现场（这是缺陷，不是调参机会）。

用法:
    python tools/phase13/independence_golden_set.py --out <json>
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

# ---- 构造样本的文本（故意做成三种形态）----
BASE = ("Manchester United have appointed Mauricio Pochettino as their new head "
        "coach on a three-year contract. The 54-year-old Argentine replaces the "
        "interim arrangement and will take charge from Monday, the club said in "
        "a statement. United are eighth in the Premier League after a difficult "
        "start to the season and the new coach will be expected to stabilise the "
        "side before the January window opens.")
REWORDED = ("United have turned to Mauricio Pochettino to fix a season that has "
            "already gone wrong. Sources at Old Trafford say the Argentine signed "
            "a deal until 2029 after two rounds of talks in London. He inherits a "
            "squad low on confidence and a fixture list that offers little mercy "
            "before the winter break, with Newcastle and Arsenal to come.")


def _rec(domain, title, desc, wire="", url=None):
    return {"url": url or f"https://{domain}/story/{abs(hash(title)) % 10**8}",
            "title": title, "desc": desc, "publisher": domain,
            "feed_origin": "synthetic"}


def build_cases():
    """返回 [(case_id, 说明, 记录列表, 期望组数, 期望说明, 来源类型)]。"""
    cases = []

    # G1 真实：Carrick 被解雇，mirror + dailymail，两家不同稿
    cases.append((
        "G1_REAL_TWO_INDEPENDENT_CARRICK",
        "同一事件两家独立报道（真实，Carrick 离任）",
        [_rec("mirror.co.uk",
              "Michael Carrick gets chance of immediate return after Man Utd exit",
              "Carrick left United after a short spell in charge and is already "
              "being linked with a return to Middlesbrough, where he previously "
              "worked as a coach under Michael Carrick's own staff."),
         _rec("dailymail.com",
              "You're Not Nineteenth Forever! Sacked Man United manager Michael "
              "Carrick breaks silence",
              "Michael Carrick has spoken for the first time since leaving "
              "Manchester United, saying the club needs stability and that he "
              "wishes the new coach well after a chaotic month.")],
        2, "两家不同媒体、不同措辞 → 2 个独立组", "REAL"))

    # G2 真实：曼城财务指控，mirror + bbc
    cases.append((
        "G2_REAL_TWO_INDEPENDENT_MANCITY",
        "同一事件两家独立报道（真实，曼城财务指控）",
        [_rec("mirror.co.uk",
              "Premier League sent clear 'justice' warning over Man City appeal",
              "The Premier League has been warned it must deliver justice in the "
              "Manchester City case quickly or risk damaging the competition's "
              "reputation among sponsors and broadcasters."),
         _rec("bbc.co.uk",
              "Manchester City charges: Were any of club's current players signed "
              "during charges period?",
              "A look at which of Manchester City's current squad arrived at the "
              "club during the period covered by the Premier League charges, and "
              "what it means for the hearing.")],
        2, "两家不同媒体 → 2 个独立组", "REAL"))

    # G3 构造：三家转载同一通讯社通稿
    wire = BASE
    cases.append((
        "G3_SYNTH_THREE_WIRE_REPOST",
        "三家转载同一通讯社通稿（构造，PA 通稿）",
        [_rec("bbc.co.uk", "Manchester United appoint Mauricio Pochettino - Reuters",
              wire),
         _rec("mirror.co.uk",
              "Manchester United appoint Mauricio Pochettino - Reuters",
              wire),
         _rec("standard.co.uk",
              "Manchester United appoint Mauricio Pochettino - Reuters", wire)],
        1, "同一通稿无论几家转载 → 只算 1 个来源组（wire:PA）", "SYNTHETIC"))

    # G4 构造：三家正文几乎一字不差（无通讯社标记）
    copy = BASE
    cases.append((
        "G4_SYNTH_THREE_COPY_REPRINT",
        "三家正文一字不差但无通讯社标记（构造）",
        [_rec("bbc.co.uk", "United name Pochettino as head coach", copy),
         _rec("mirror.co.uk", "United name Pochettino as head coach", copy),
         _rec("dailymail.com", "United name Pochettino as head coach", copy)],
        1, "相似度 ≥ 转载阈值 → 1 个组（story:* 转载簇）", "SYNTHETIC"))

    # G5 构造：三家独立采访，同一事件但措辞各异
    cases.append((
        "G5_SYNTH_THREE_INDEPENDENT",
        "三家独立报道同一事件（构造，措辞完全不同）",
        [_rec("bbc.co.uk", "Manchester United appoint Mauricio Pochettino", BASE),
         _rec("theguardian.com", "Pochettino takes over at Old Trafford",
              REWORDED),
         _rec("sky.com", "United turn to Pochettino to steady the ship",
              "Sky Sports understands the deal was agreed on Friday after the "
              "club's co-owners signed off a compensation package with the "
              "Argentine's representatives. An announcement is expected within "
              "48 hours, with a unveiling planned for next week.")],
        3, "三家独立措辞 → 3 个独立组", "SYNTHETIC"))

    # G6 构造：标题几乎一样，但事件不同（一方是任命，一方是球场计划）
    cases.append((
        "G6_SYNTH_TITLE_SIMILAR_DIFFERENT_EVENT",
        "标题相似但事件不同（构造）",
        [_rec("bbc.co.uk", "Manchester United announce major Pochettino decision",
              BASE),
         _rec("mirror.co.uk",
              "Manchester United announce major stadium decision",
              "Manchester United have confirmed plans to rebuild the Old Trafford "
              "training complex, with work starting in the summer and a new "
              "indoor pitch funded by the club's infrastructure budget.")],
        2, "标题相似但正文讲两件事 → 不得合并（2 个组）", "SYNTHETIC"))

    # G7 构造：同一事件，两家事实细节不同（合同年限说法相左）
    cases.append((
        "G7_SYNTH_SAME_EVENT_DIFFERENT_FACTS",
        "同一事件但事实内容不同（构造：3 年 vs 2+1 年）",
        [_rec("bbc.co.uk", "Pochettino appointed Manchester United head coach",
              "United said the Argentine had signed a three-year contract "
              "running to 2029, with the option of a further year attached to "
              "the deal agreed by the club's football committee."),
         _rec("dailymail.com", "Pochettino appointed Manchester United head coach",
              "Pochettino has signed a two-year deal with a break clause after "
              "twelve months, insiders said, contradicting the club's own "
              "statement about the length of the contract.")],
        2, "同一事件、不同事实来源 → 两条独立证据，不得合并成 1 组", "SYNTHETIC"))

    return cases


def run(out_path=""):
    import evidence as ev

    results = []
    for cid, desc, records, expect, note, origin in build_cases():
        try:
            built = ev.build_records(records)
            groups = ev.independent_sources(built)
        except Exception as e:                     # noqa: BLE001
            results.append({"case": cid, "desc": desc, "origin": origin,
                            "error": f"{type(e).__name__}: {e}",
                            "expect_groups": expect, "pass": False})
            continue
        got = len(groups)
        results.append({
            "case": cid,
            "desc": desc,
            "origin": origin,
            "records": len(records),
            "expect_groups": expect,
            "got_groups": got,
            "groups": [{"key": g["key"], "domains": g["domains"],
                        "trusted": g["trusted"]} for g in groups],
            "note": note,
            "pass": got == expect,
        })

    summary = {
        "cases": len(results),
        "pass": sum(1 for r in results if r.get("pass")),
        "fail": [r["case"] for r in results if not r.get("pass")],
        "real_cases": sum(1 for r in results if r["origin"] == "REAL"),
        "synthetic_cases": sum(1 for r in results
                               if r["origin"] == "SYNTHETIC"),
        "results": results,
    }
    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    s = run(a.out)
    print(json.dumps({k: v for k, v in s.items() if k != "results"},
                     ensure_ascii=False, indent=1))
    for r in s["results"]:
        print(f"  {r['case']:42s} expect={r['expect_groups']} "
              f"got={r.get('got_groups')} {'PASS' if r.get('pass') else 'FAIL'}")
        for g in r.get("groups") or []:
            print(f"      {g['key']:34s} {g['domains']} trusted={g['trusted']}")
