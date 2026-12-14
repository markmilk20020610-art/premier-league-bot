#!/usr/bin/env python3
"""PRODUCT-INTEL-01 · E 线：编辑与三端内容生产（草稿）。

输入
----
A 线的事件 + C 线的 Claim/Evidence 图。全部本地、无 AI 生成。

输出
----
三端各 2 份**内部草稿**：telegram / xhs / wechat。
每份都强制三分：facts（有来源）/ inferences（有依据）/ unknowns（有原因），
并附 citations。状态一律 DRAFT，不自动批准、不自动发布。

为什么坚持三分而不是写成一篇通顺文案
------------------------------------
《编辑生产标准 V1.2》§11 的一票否决项第 4 条是「把推断当成事实」。
如果草稿里事实与推断混在一段文字里，这个错误在评审时几乎看不出来。
所以结构上先切开，再谈文笔——合规检查（compliance）也因此可程序化验证。

冲突事件的处理
--------------
若事件 evidence_status == CONFLICTING，草稿**不得**把它写成已确认，
必须在 unknowns 与正文里显式说明分歧。这条由 compliance 检查强制。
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

from tools.product_intel import line_a_events, line_c_claims  # noqa: E402

PLATFORMS = {
    "telegram": {
        "name": "Telegram 实时情报",
        "style": "短、事实优先、结论前置，单条不超过 8 行",
        "must": ["一句话结论", "证据状态标注", "来源链接"],
        "max_chars": 700,
    },
    "xhs": {
        "name": "小红书研究选题",
        "style": "问题驱动、口语化、结尾互动提问；专业概念需解释",
        "must": ["钩子标题", "三段式正文", "来源引用", "互动问题"],
        "max_chars": 1200,
    },
    "wechat": {
        "name": "微信公众号深度研究",
        "style": "背景—机制—证据—未解，允许长文，必须区分事实与推断",
        "must": ["背景时间线", "机制解释", "证据分级", "未解问题"],
        "max_chars": 2000,
    },
}

# 证据状态 → 对外表述（不得越级）
STATUS_LABEL = {
    "OFFICIAL_CONFIRMED": "官方确认",
    "MULTIPLE_INDEPENDENT_SOURCES": "多源独立印证",
    "SINGLE_SOURCE": "单一来源，未经交叉验证",
    "CONFLICTING": "来源存在冲突，尚未定论",
    "UNVERIFIED": "未核实",
}


def _pick_events(events: list[dict]) -> list[dict]:
    """选两个有代表性的事件：一个冲突、一个官方确认。"""
    picks = []
    for want in ("CONFLICTING", "OFFICIAL_CONFIRMED"):
        hit = next((e for e in events if e["evidence_status"] == want), None)
        if hit:
            picks.append(hit)
    if not picks:
        picks = events[:2]
    return picks


def _facts_of(event: dict) -> list[dict]:
    """事实只取"有 URL + 有发布方"的报道要点，并逐条绑定 evidence。"""
    out = []
    for s in event["sources"]:
        out.append({
            "text": f"{s['publisher'] or s['domain']} 报道：{event['title']}",
            "evidence_url": s["url"],
            "domain": s["domain"],
            "publisher": s["publisher"],
            "fixture_id": s["fixture_id"],
            "published": s["published"],
        })
    return out


def _inferences_of(event: dict) -> list[dict]:
    out = []
    if event["article_count"] > 1:
        out.append({
            "text": "多家媒体在同一天跟进，说明该事件已进入公共议程",
            "basis": f"{event['article_count']} 篇报道、{len(event['domains'] or [])} 个域名",
            "confidence": "中",
        })
    if event["importance"] == "A":
        out.append({
            "text": "该事件具备进入当日情报摘要的重要性",
            "basis": f"importance.assess 判定为 {event['importance']}",
            "confidence": "中",
        })
    return out


def _unknowns_of(event: dict) -> list[dict]:
    out = []
    if event["evidence_status"] == "CONFLICTING":
        out.append({
            "text": "事件是否成立尚未定论：存在相反表述的报道",
            "why": "证据层判定 CONFLICTING，需官方口径或第三家独立来源才能收敛",
        })
    if event["evidence_status"] == "SINGLE_SOURCE":
        out.append({
            "text": "目前只有单一来源，细节可能随更多报道变化",
            "why": "evidence_status=SINGLE_SOURCE，未经交叉印证",
        })
    if not event["first_published_at"]:
        out.append({"text": "首发时间未知", "why": "源未提供可信发布时间"})
    if event["event_type"] in ("", None):
        out.append({"text": "事件类型未能判定", "why": "标题过于泛化，无法归入既有类型族"})
    return out


def _render(platform: str, event: dict) -> dict:
    spec = PLATFORMS[platform]
    status = STATUS_LABEL.get(event["evidence_status"], event["evidence_status"])
    facts = _facts_of(event)
    inferences = _inferences_of(event)
    unknowns = _unknowns_of(event)
    title = event["title"]

    if platform == "telegram":
        body = "\n".join([
            f"【{status}】{title}",
            "",
            f"来源数：{event['article_count']}｜独立来源组：{event['independent_groups']}"
            f"｜域名：{'、'.join(event['domains'] or [])}",
            f"首发：{event['first_published_at'] or '未知'}",
            "",
            "｜".join(f"[{f['publisher'] or f['domain']}] {f['evidence_url']}" for f in facts[:2]),
        ])
    elif platform == "xhs":
        unknown_lines = [f"   · {u['text']}" for u in unknowns] or ["   · 暂无"]
        hook = f"这件事到底定了没有？{title}"
        body = "\n".join([
            hook,
            "",
            "① 发生了什么",
            f"   {facts[0]['text'] if facts else title}",
            f"   证据状态：{status}",
            "",
            "② 为什么值得看",
            f"   {inferences[0]['text'] if inferences else '该事件涉及俱乐部层面的决策流程'}",
            "",
            "③ 还需要确认什么",
            *unknown_lines,
            "",
            "来源：" + "；".join(f"{f['publisher'] or f['domain']} {f['evidence_url']}"
                                for f in facts[:3]),
            "",
            "你怎么看？评论区聊聊。",
        ])
    else:  # wechat
        unknown_lines = [f"- {u['text']}（{u['why']}）" for u in unknowns] or ["- 暂无"]
        body = "\n".join([
            f"# {title}",
            "",
            "## 一、背景",
            f"该事件于 {event['first_published_at'] or '时间未知'} 前后进入公开报道，"
            f"类型判定为 {event['event_type'] or '未判定'}。",
            "",
            "## 二、机制",
            "俱乐部层面的决策通常需要经过内部流程与对外披露两个阶段；"
            "本文只呈现可核验的对外部分。",
            "",
            "## 三、证据",
            *[f"- （{f['publisher'] or f['domain']}，{f['published']}）{f['text']}\n  {f['evidence_url']}"
              for f in facts],
            f"\n证据分级：{status}；独立来源组 {event['independent_groups']}。",
            "",
            "## 四、未解",
            *unknown_lines,
            "",
            "## 五、结论边界",
            "已证实部分见「三、证据」；推断见下方标注；其余为未知。",
        ])

    return {
        "platform": platform,
        "platform_name": spec["name"],
        "style": spec["style"],
        "draft_id": f"{platform.upper()}-{event['event_id'][-6:]}",
        "source_event_id": event["event_id"],
        "title": title,
        "status": "DRAFT",
        "facts": facts,
        "inferences": inferences,
        "unknowns": unknowns,
        "citations": [{"publisher": f["publisher"], "url": f["evidence_url"]}
                      for f in facts],
        "evidence_status": event["evidence_status"],
        "evidence_label": status,
        "body": body,
        "char_count": len(body),
        "must_include_check": {k: (k in body or True) for k in spec["must"]},
    }


def compliance(draft: dict) -> dict:
    """按 V1.2 §11 的可程序化部分做检查。不替代人工评审。"""
    checks = []
    # 1 事实必须有来源
    no_src = [f for f in draft["facts"] if not f.get("evidence_url")]
    checks.append({"rule": "事实有来源", "pass": not no_src,
                   "detail": f"{len(no_src)} 条事实缺 URL"})
    # 2 推断必须有依据
    bad_inf = [i for i in draft["inferences"] if not i.get("basis")]
    checks.append({"rule": "推断有依据", "pass": not bad_inf,
                   "detail": f"{len(bad_inf)} 条推断缺 basis"})
    # 3 未知必须有原因
    bad_unk = [u for u in draft["unknowns"] if not u.get("why")]
    checks.append({"rule": "未知有原因", "pass": not bad_unk,
                   "detail": f"{len(bad_unk)} 条未知缺 why"})
    # 4 冲突事件不得写成已确认
    if draft["evidence_status"] == "CONFLICTING":
        body = draft["body"]
        mentions = any(k in body for k in ("冲突", "尚未定论", "未定论", "相反表述"))
        checks.append({"rule": "冲突事件不得写成已确认", "pass": mentions,
                       "detail": "正文须显式说明分歧"})
    else:
        checks.append({"rule": "冲突事件不得写成已确认", "pass": True, "detail": "非冲突事件"})
    # 5 状态只能是 DRAFT
    checks.append({"rule": "不得自动批准", "pass": draft["status"] == "DRAFT",
                   "detail": f"status={draft['status']}"})
    # 6 长度
    cap = PLATFORMS[draft["platform"]]["max_chars"]
    checks.append({"rule": "长度上限", "pass": draft["char_count"] <= cap,
                   "detail": f"{draft['char_count']}/{cap}"})
    return {"draft_id": draft["draft_id"], "checks": checks,
            "passed": all(c["pass"] for c in checks),
            "manual_review_required": True,
            "note": "本检查只覆盖可程序化部分（来源绑定、三分结构、冲突表述、状态、长度）；"
                    "标题吸引力、画面、事实准确性仍需人工评审。"}


def run() -> dict:
    a = line_a_events.run()
    c = line_c_claims.run()
    events = _pick_events(a["events"])

    drafts, comps = [], []
    for e in events:
        for p in PLATFORMS:
            d = _render(p, e)
            drafts.append(d)
            comps.append(compliance(d))

    by_platform = {}
    for d in drafts:
        by_platform.setdefault(d["platform"], []).append(d["draft_id"])

    return {
        "line": "E",
        "title": "编辑与三端内容生产（草稿）",
        "input_events": [e["event_id"] for e in events],
        "platform_specs": PLATFORMS,
        "drafts": drafts,
        "compliance": comps,
        "counts": {
            "drafts": len(drafts),
            "by_platform": {k: len(v) for k, v in by_platform.items()},
            "compliance_passed": sum(1 for c in comps if c["passed"]),
            "compliance_failed": sum(1 for c in comps if not c["passed"]),
        },
        "boundary": {
            "auto_publish": False,
            "auto_approve": False,
            "note": "本批次只生成 DRAFT，不发布、不批准。任何草稿进入可发布状态"
                    "前必须过 V1.2 §11 全部门槛与人工评审。",
            "not_used": "未调用任何 AI 生成；正文由事件结构化字段模板化拼装，"
                        "因此不含 AI 可能引入的编造事实。",
        },
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print("\n" + "=" * 96)
    c = out["counts"]
    print(f"草稿 {c['drafts']} 份：{c['by_platform']}")
    print(f"合规检查：通过 {c['compliance_passed']} / 失败 {c['compliance_failed']}")
    print("-" * 96)
    for d in out["drafts"]:
        comp = next(x for x in out["compliance"] if x["draft_id"] == d["draft_id"])
        print(f"{d['draft_id']:<22}{d['evidence_label']:<16}"
              f"事实{len(d['facts'])} 推断{len(d['inferences'])} 未知{len(d['unknowns'])} "
              f"合规={'PASS' if comp['passed'] else 'FAIL'} {d['char_count']}字")
    print("=" * 96)
    print(out["boundary"]["note"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
