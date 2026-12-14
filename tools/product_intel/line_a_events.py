#!/usr/bin/env python3
"""PRODUCT-INTEL-01 · A 线：重要事件情报生产。

把本地 11 条样例喂给**既有**的聚合 / 证据 / 重要性模块，产出结构化事件候选。

复用的既有能力（不复制一套）
----------------------------
    event_aggregate.build_events   → 聚类 + 事件字段 + 重要性 + 可信度
    evidence.evaluate              → 证据状态（事件锚点）
    evidence.independent_sources   → 独立来源组
    sport_scope.classify_sport     → 足球领域分类
    importance.assess / combine    → 由 build_events 内部调用

本模块**不调用任何 AI**，因此没有"模型选中"这一步。处理结果统一记为
CANDIDATE（候选），不冒充 SELECTED。任务书要求区分已实现/未连接，这里
「AI 选择」就是未连接的那一环。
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

import event_aggregate as ea  # noqa: E402
import evidence as ev  # noqa: E402
import sport_scope as sport  # noqa: E402
from tools.product_intel import samples  # noqa: E402

NOW = samples.NOW


def _sport_of(event) -> dict:
    """用事件标题 + 成员标题做领域判定，取「任一成员为足球即足球」的宽松口径，
    并记录每个成员的判定，便于发现误判。"""
    titles = [event.get("title") or ""] + [m.get("title") or "" for m in event.get("members") or []]
    verdicts = []
    for t in titles:
        v = sport.classify_sport(t, "", "")
        verdicts.append({"title": t[:70], "category": v.category, "allowed": v.allowed})
    allowed = any(v["allowed"] for v in verdicts)
    cat = next((v["category"] for v in verdicts if v["allowed"]), verdicts[0]["category"])
    reason = next((sport.reject_reason(sport.classify_sport(t, "", ""))
                   for t in titles if not sport.classify_sport(t, "", "").allowed), "")
    return {"sport_category": cat, "in_scope_football": allowed,
            "sport_reason": reason, "per_member": verdicts}


def run() -> dict:
    items = [dict(s) for s in samples.SAMPLES]
    events, stats = ea.build_events(items, now=NOW)

    produced = []
    for e in events:
        sport_info = _sport_of(e)
        members = e.get("members") or []
        produced.append({
            "event_id": e.get("event_id"),
            "title": e.get("title"),
            "event_type": e.get("event_type"),
            "type_family": e.get("type_family"),
            "content_type": e.get("content_type"),
            "importance": e.get("importance"),
            "evidence_status": e.get("evidence_status"),
            "cred": e.get("cred"),
            "article_count": e.get("article_count"),
            "independent_groups": e.get("independent_groups"),
            "domains": e.get("domains"),
            "first_published_at": e.get("first_published_at"),
            "last_progress_at": e.get("last_progress_at"),
            "sport_category": sport_info["sport_category"],
            "in_scope_football": sport_info["in_scope_football"],
            "sport_reason": sport_info["sport_reason"],
            "sources": [
                {"fixture_id": m.get("fixture_id"), "domain": ev._host(m.get("link") or ""),
                 "publisher": m.get("publisher"), "url": m.get("link"),
                 "published": m.get("published")}
                for m in members
            ],
            # 处理结果：没有 AI 环节，只能是候选
            "outcome": "CANDIDATE",
            "outcome_reason": "未调用 AI：本批次不接真实模型，"
                              "故不产生 SELECTED / NOT_SELECTED",
        })

    # 样例层面的覆盖核对
    used_fixtures = sorted({s["fixture_id"] for e in produced for s in e["sources"]})
    all_fixtures = samples.fixture_ids()

    return {
        "line": "A",
        "title": "重要事件情报生产",
        "now": samples.FIXED_NOW,
        "input_samples": len(items),
        "stats": stats,
        "coverage_matrix": samples.COVERAGE,
        "events": produced,
        "counts": {
            "samples": len(items),
            "events": len(produced),
            "merged_articles": stats.get("merged", 0),
            "in_scope_events": sum(1 for e in produced if e["in_scope_football"]),
            "official_confirmed": sum(1 for e in produced
                                      if e["evidence_status"] == "OFFICIAL_CONFIRMED"),
            "multi_source": sum(1 for e in produced
                                if e["evidence_status"] == "MULTIPLE_INDEPENDENT_SOURCES"),
            "conflicting": sum(1 for e in produced
                               if e["evidence_status"] == "CONFLICTING"),
            "single_source": sum(1 for e in produced
                                 if e["evidence_status"] == "SINGLE_SOURCE"),
        },
        "not_connected": [
            "AI 选择（evaluate_with_gemini / _call_model）：本批次禁止调用真实模型，"
            "故实际事件只到 CANDIDATE，没有 SELECTED / NOT_SELECTED。",
            "真实采集（fetch_rss_sources）：样例是本地 fixture，不是网络采集结果。",
        ],
        "fixture_trace": {
            "all": all_fixtures,
            "used_in_events": used_fixtures,
            "unused": [f for f in all_fixtures if f not in used_fixtures],
        },
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print("\n" + "=" * 104)
    print(f"{'event_id':<18}{'类型':<12}{'重要性':<7}{'证据状态':<32}{'源':<4}{'独立组':<6}标题")
    print("-" * 104)
    for e in out["events"]:
        print(f"{e['event_id']:<18}{e['event_type']:<12}{e['importance']:<7}"
              f"{e['evidence_status']:<32}{e['article_count']:<4}"
              f"{e['independent_groups']:<6}{(e['title'] or '')[:34]}")
    print("=" * 104)
    c = out["counts"]
    print(f"样例 {c['samples']} 条 → 事件 {c['events']} 个"
          f"（合并 {c['merged_articles']} 条）| 足球内 {c['in_scope_events']}")
    print(f"证据分布：OFFICIAL={c['official_confirmed']} MULTI={c['multi_source']} "
          f"CONFLICTING={c['conflicting']} SINGLE={c['single_source']}")
    if out["fixture_trace"]["unused"]:
        print(f"未被聚合的 fixture：{out['fixture_trace']['unused']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
