#!/usr/bin/env python3
"""附加工作：The Sun 领域过滤专项观察（SCOPE）。

纪律先行
--------
本模块**只观察与记录**，不修改 feed_registry.py / bot.py 或任何既有业务文件。
修复方案只做对比分析，不落地。

要回答的四个问题
----------------
1. The Sun 在 feed_registry 里到底登记成什么？
2. 它那 3 条样例逐条的领域分类是什么？（来源 / URL / 分类 / 处理结果）
3. 非足球条目为什么能进结构化事件输出？进入的条件是什么？
4. NOT_SELECTED 与「被领域拒绝」是不是一回事？（不是，本模块会证明）

一条不能越过的红线
------------------
FIO-DEV-RUN-01 观察到的是「F1 稿进入了结构化输出、且 outcome=NOT_SELECTED」。
**没有发生真实的 Telegram 误推。** 本模块不得把尚未发生的事故写成已发生。
"""

from __future__ import annotations

import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bot  # noqa: E402
import feed_registry as feeds  # noqa: E402
import sport_scope as sport  # noqa: E402

# RUN-01 留下的 The Sun 样例（读，不改）
SUN_FIXTURE = ROOT / "tools" / "offline_runner" / "fixtures" / "rss" / "06_thesun_football.xml"
RUN01_EVENTS = pathlib.Path(
    "D:/英超/deliverables/FIO-DEV-RUN-01/evidence/run-all/events.jsonl")


def _read_fixture_items() -> list[dict]:
    import xml.etree.ElementTree as ET
    content = SUN_FIXTURE.read_bytes()
    entry = next((f for f in feeds.FEEDS if f.get("source_id") == "thesun_football"), None)
    feed_url = entry["feed_url"] if entry else "https://www.thesun.co.uk/sport/football/feed/"
    # 走真实解析函数，不自己写 XML 解析
    return bot._parse_feed_items(content, feed_url)


def run() -> dict:
    if not SUN_FIXTURE.is_file():
        return {"status": "BLOCKED", "reason": f"找不到 {SUN_FIXTURE}"}

    entry = next((f for f in feeds.FEEDS if f.get("source_id") == "thesun_football"), None)
    if entry is None:
        return {"status": "BLOCKED", "reason": "feed_registry 中不存在 thesun_football"}

    scope = feeds.scope_of(entry["feed_url"])
    needs_item_check = feeds.requires_item_check(entry["feed_url"])

    items = _read_fixture_items()
    domain = entry.get("domain") or "thesun.co.uk"

    per_item = []
    for it in items:
        verdict = sport.classify_sport(it.get("title"), it.get("desc"), it.get("link"), domain)
        # ① 采集层（现行策略：football_only 不逐条检查）
        kept_by_current = bot._filter_items_by_sport(
            [it], entry["feed_url"], scope=scope, label="thesun_football")
        # ② 若按 mixed_sport 策略，会怎么处理（分析用，不改登记）
        kept_if_mixed = bot._filter_items_by_sport(
            [it], entry["feed_url"], scope=feeds.MIXED_SPORT, label="thesun_football(sim)")
        # ③ 推送前的领域闸门（真实业务函数）
        allowed_gate, why_gate, code_gate = bot._sport_gate(
            it.get("title"), it.get("desc"), it.get("link"), "", domain)

        per_item.append({
            "title": it.get("title"),
            "link": it.get("link"),
            "published": str(it.get("published")),
            "sport_category": verdict.category,
            "is_football": verdict.allowed,
            "classify_reason": verdict.reason,
            "collection_kept_under_current_scope": len(kept_by_current) == 1,
            "collection_kept_if_mixed_sport": len(kept_if_mixed) == 1,
            "prepush_gate_allowed": allowed_gate,
            "prepush_gate_code": code_gate,
            "prepush_gate_reason": why_gate,
        })

    nonfootball = [r for r in per_item if not r["is_football"]]

    # 与 RUN-01 产物对账：这些条目当时真的进了 events.jsonl 吗
    run01 = {"available": RUN01_EVENTS.is_file(), "matched": [], "note": ""}
    if run01["available"]:
        events = [json.loads(l) for l in RUN01_EVENTS.read_text(encoding="utf-8").splitlines() if l.strip()]
        for r in per_item:
            hit = next((e for e in events if r["link"] in (e.get("raw_items") or [{}])[0].get("link", "")
                        or r["title"] == e.get("title")), None)
            run01["matched"].append({
                "title": r["title"],
                "in_run01_events": hit is not None,
                "run01_event_id": (hit or {}).get("event_id"),
                "run01_sport_category": (hit or {}).get("sport_category"),
                "run01_outcome": (hit or {}).get("outcome"),
                "run01_reason_code": (hit or {}).get("reason_code"),
            })
        run01["note"] = ("NOT_SELECTED 表示「模型本轮没选它」，"
                         "与「被领域拒绝」是两回事：它已经作为事件存在于输出里。")

    # 修复方案对比（只分析，不落地）
    options = [
        {
            "id": "OPT-1",
            "name": "把 thesun_football 改为 mixed_sport",
            "change": "feed_registry.py 中该条 source_scope: football_only → mixed_sport",
            "effect_now": f"3 条中 {len(nonfootball)} 条非足球会在采集层被剔除",
            "pros": "改动量最小（一个字段），复用现成的逐条分类分支",
            "cons": "The Sun 足球频道本身确实只出足球，改成 mixed_sport 会让其他 "
                    "纯足球稿也走逐条分类，增加误杀面；且掩盖了真正的问题",
            "risk": "中：改变了源的语义登记，而不只是修正漏检",
            "needs_existing_file_change": True,
        },
        {
            "id": "OPT-2",
            "name": "保留 football_only，但在采集层追加逐条领域检查",
            "change": "bot._filter_items_by_sport 的 football_only 分支不再直接 return，"
                      "改为同样逐条分类（或对高噪音源单独开关）",
            "effect_now": f"同样剔除 {len(nonfootball)} 条",
            "pros": "不改变来源语义登记；对所有 football_only 源统一加固，"
                    "能防住同类问题（其他频道的「足球站但非足球稿」）",
            "cons": "改动的是主链路过滤函数，影响所有源；需要评估误杀（例如"
                    "标题里不含足球关键词的合法足球稿）",
            "risk": "中高：影响面最大，但收益也最大",
            "needs_existing_file_change": True,
        },
        {
            "id": "OPT-3",
            "name": "不改采集层，只依赖已有的推送前领域闸门",
            "change": "无代码改动；运维层面接受现状，因为 _sport_gate 已在推送前拦一次",
            "effect_now": f"条目仍进入事件池，但推送前会被 "
                          f"{per_item[0]['prepush_gate_code'] or '领域闸门'} 拦下",
            "pros": "零改动、零回归风险；已有闸门确实能兜住",
            "cons": "F1 稿仍占用候选名额与模型注意力；若哪天闸门被绕过，"
                    "问题会直接暴露到推送层",
            "risk": "低（短期）/ 中（长期）",
            "needs_existing_file_change": False,
        },
    ]

    return {
        "status": "OK",
        "fixture": str(SUN_FIXTURE),
        "source_entry": {
            "source_id": entry.get("source_id"),
            "publisher": entry.get("publisher"),
            "domain": domain,
            "feed_url": entry.get("feed_url"),
            "source_scope": scope,
            "requires_item_check": needs_item_check,
            "sport_category": entry.get("sport_category"),
        },
        "items_total": len(items),
        "items_nonfootball": len(nonfootball),
        "per_item": per_item,
        "entry_condition": {
            "collection_layer": (
                f"scope={scope} → _filter_items_by_sport 直接 return items，"
                f"不做逐条分类，故 {len(nonfootball)} 条非足球全部通过采集层"),
            "event_layer": "通过的条目全部参与 build_events，成为结构化事件",
            "output_layer": "事件写入 events.jsonl；outcome 由模型选择决定，"
                            "非足球事件若被模型选中，推送前 _sport_gate 仍会拒绝",
            "why_not_rejected": "领域拒绝只发生在两层：采集层逐条分类（当前对 "
                                "football_only 不执行）与推送前 _sport_gate（仅对"
                                "被选中的事件执行）。未被选中的事件不会走到 _sport_gate。",
        },
        "run01_reconciliation": run01,
        "options": options,
        "accident_statement": (
            "本轮及上一轮均**未发生** Telegram 误推。观察到的是：非足球条目进入了"
            "结构化事件输出并标记为 NOT_SELECTED。这不构成推送事故。"
            "若模型将来选中该事件，_sport_gate 会以 OUT_OF_SCOPE_SPORT 拒绝，"
            "该路径已由 FIO-DEV-RUN-01 的 test_04b 验证。"),
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if out.get("status") != "OK":
        return 1
    print("\n" + "=" * 104)
    se = out["source_entry"]
    print(f"来源登记：{se['source_id']} / {se['publisher']} / {se['domain']}")
    print(f"  source_scope={se['source_scope']}  requires_item_check={se['requires_item_check']}")
    print("-" * 104)
    print(f"{'领域':<16}{'采集层':<8}{'若mixed':<9}{'推送闸门':<10}{'标题'}")
    print("-" * 104)
    for r in out["per_item"]:
        print(f"{r['sport_category']:<16}"
              f"{('放行' if r['collection_kept_under_current_scope'] else '剔除'):<8}"
              f"{('放行' if r['collection_kept_if_mixed_sport'] else '剔除'):<9}"
              f"{('放行' if r['prepush_gate_allowed'] else '拒绝'):<10}"
              f"{(r['title'] or '')[:44]}")
    print("=" * 104)
    print(f"合计 {out['items_total']} 条，其中非足球 {out['items_nonfootball']} 条")
    rr = out["run01_reconciliation"]
    if rr["available"]:
        print("与 RUN-01 产物对账：")
        for m in rr["matched"]:
            print(f"  {m['title'][:44]:<46} in_events={m['in_run01_events']} "
                  f"领域={m['run01_sport_category']} outcome={m['run01_outcome']}")
    print("-" * 104)
    for o in out["options"]:
        print(f"{o['id']} {o['name']}  改既有文件={o['needs_existing_file_change']} 风险={o['risk']}")
    print("-" * 104)
    print(out["accident_statement"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
