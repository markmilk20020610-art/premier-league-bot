#!/usr/bin/env python3
"""FIO-PHASE-01 · F 线：编辑生产与三端内容输出。

三端各 2 份，共 6 份**内部草稿**。全部共享同一 Event ID 与证据引用；
状态恒为 DRAFT，`publish_allowed` 恒为 False——本模块没有任何发布入口。

三端差异化（不是把同一篇改标题）
-------------------------------
  Telegram  时效优先：8 个固定字段，冲突事件必须写「来源存在冲突，尚未定论」
  小红书    调查叙事 + 视觉：七项交付包逐项填写，含分页脚本与封面方案
  微信公众号 证据链 + 制度解释：十段结构，含不同观点与不确定性

事实 / 推断 / 未知三分
----------------------
每份草稿都有 `facts` / `inferences` / `unknowns` 三个数组，
`facts` 的每一条都必须带 evidence_ref（fixture_id + 域名），
不允许出现「据可靠消息」这类无法回溯的表述。
"""

from __future__ import annotations

import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import evidence as ev                          # noqa: E402
import importance as imp                       # noqa: E402
from tools.phase01 import common               # noqa: E402

C_EVIDENCE = common.EVIDENCE / "C_model.json"
E_EVIDENCE = common.EVIDENCE / "E_strategy.json"

EVIDENCE_LABEL = {
    "OFFICIAL_CONFIRMED": ("CONFIRMED", "官方口径，可写为事实"),
    "MULTIPLE_INDEPENDENT_SOURCES": ("REPORTED", "多家独立来源报道，未见官方口径"),
    "SINGLE_SOURCE": ("REPORTED", "单一独立来源，需标注来源数量"),
    "UNVERIFIED": ("UNVERIFIED", "证据不足，只能记为待核实"),
    "CONFLICTING": ("CONFLICTED", "来源相互矛盾，只能记为待定论"),
}


# ---------------------------------------------------------------------------
# 素材准备
# ---------------------------------------------------------------------------
def _pick(c: dict) -> dict:
    events = {e["event_id"]: e for e in c["objects"]["events"]}
    claims = {cl["claim_id"]: cl for cl in c["objects"]["claims"]}
    evidence = c["objects"]["evidence"]
    raws = {r["raw_item_id"]: r for r in c["objects"]["raw_items"]}
    sources = {s["source_id"]: s for s in c["objects"]["sources"]}

    def bundle(event_id: str) -> dict:
        e = events[event_id]
        claim = next(cl for cl in claims.values() if cl["event_id"] == event_id)
        rows = [r for r in evidence if r["event_id"] == event_id]
        facts = []
        for r in rows:
            raw = raws.get(r["raw_item_id"], {})
            src = sources.get(r["source_id"], {})
            facts.append({
                "evidence_id": r["evidence_id"],
                "fixture_id": r["fixture_id"],
                "domain": src.get("domain") or raw.get("source_domain"),
                "publisher": src.get("name"),
                "credibility_tier": src.get("credibility_tier"),
                "stance": r["stance"],
                "title": raw.get("title"),
                "url": raw.get("original_url"),
            })
        return {"event": e, "claim": claim, "evidence": facts}

    return {"bundle": bundle, "events": events, "claims": claims}


def _find_event(events: dict, keyword: str) -> str:
    for eid, e in events.items():
        if keyword.lower() in (e.get("title") or "").lower():
            return eid
    raise KeyError(keyword)


def _find_by_status(events: dict, status: str, keyword: str | None = None) -> str:
    """按证据状态挑事件，可再叠加关键词。

    只按关键词挑会踩坑：搜 "Chelsea" 会先命中「Arsenal 2-1 Chelsea」这场比赛，
    而真正要写的是那条 CONFLICTING 的换帅消息。
    """
    for eid, e in events.items():
        if e.get("evidence_status") != status:
            continue
        if keyword and keyword.lower() not in (e.get("title") or "").lower():
            continue
        return eid
    raise KeyError(f"{status}/{keyword}")


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------
def telegram_draft(bundle: dict, *, seq: str) -> dict:
    e, claim, facts = bundle["event"], bundle["claim"], bundle["evidence"]
    status = e["evidence_status"]
    label, label_note = EVIDENCE_LABEL[status]
    imp_res = imp.assess(e.get("title") or "", "", e.get("event_type") or "",
                         e.get("content_type") or "", "",
                         0, False, False, 0)

    conflict = status == "CONFLICTING"
    body_lines = [
        f"【{label}】{claim['claim_text']}",
        "",
        f"事件类型：{e.get('event_type') or '未分类'}｜栏目归口：由编辑确认",
        f"报道时间窗口：{e.get('first_published_at')} 起，本批抓取时点 {common.FROZEN_NOW}",
        "",
        "核心内容：",
    ]
    if conflict:
        yes = [f for f in facts if f["stance"] != "CONTRADICTS"]
        no = [f for f in facts if f["stance"] == "CONTRADICTS"]
        body_lines.append(
            f"· 一方报道：{yes[0]['title']}（{yes[0]['publisher']}）" if yes else "· 一方报道：—")
        body_lines.append(
            f"· 另一方：{no[0]['title']}（{no[0]['publisher']}）" if no else "· 另一方：—")
        body_lines.append("· 两种表述直接对立，**来源存在冲突，尚未定论**。")
    else:
        for f in facts[:3]:
            body_lines.append(f"· {f['title']}（{f['publisher']}，{f['credibility_tier']}）")

    body_lines += [
        "",
        "信息来源：" + "；".join(f"{f['publisher']}/{f['domain']}" for f in facts[:4]),
        f"证据状态：{label}（{label_note}）",
        f"重要性：{imp_res['importance']} 级（{imp_res['rule_id']}）",
        "",
        "待核实：",
    ]
    if conflict:
        body_lines.append("· 哪一方的表述成立，需要官方二次口径或第二家独立来源")
    if status == "SINGLE_SOURCE":
        body_lines.append("· 目前只有一个独立来源，未经第二家媒体独立确认")
    if not any(f["credibility_tier"] == "OFFICIAL" for f in facts):
        body_lines.append("· 尚无官方渠道表态")
    body_lines.append("· 细节（金额/期限/人名）尚未逐项核对")

    body_lines += [
        "",
        "后续观察点：",
        "· 官方渠道是否发布声明",
        "· 是否出现第二家独立来源的同向报道",
        "· 事件是否升级为制度性问题（而非单点人事）",
    ]

    return {
        "draft_id": common.stable_id("draft", "telegram", e["event_id"], seq),
        "platform": "telegram",
        "format": "realtime_intel",
        "status": "DRAFT",
        "publish_allowed": False,
        "event_id": e["event_id"],
        "claim_id": claim["claim_id"],
        "evidence_status": status,
        "display_label": label,
        "title": claim["claim_text"],
        "importance": imp_res["importance"],
        "sections": {
            "事件标题": claim["claim_text"],
            "事件时间": e.get("first_published_at"),
            "事件内容": "\n".join(body_lines),
            "信息来源": "；".join(f"{f['publisher']}/{f['domain']}" for f in facts[:4]),
            "证据状态": f"{label}（{label_note}）",
            "重要性": f"{imp_res['importance']} 级（{imp_res['rule_id']}）",
            "待核实事项": [l[2:] for l in body_lines if l.startswith("· ")][-3:],
            "后续观察点": ["官方渠道声明", "第二家独立来源", "是否升级为制度性问题"],
        },
        "facts": [{"text": f"{f['title']}（{f['publisher']}）",
                   "evidence_ref": f"{f['fixture_id']}@{f['domain']}",
                   "stance": f["stance"]} for f in facts],
        "inferences": [
            "若出现第二家独立来源同向报道，证据状态可能从 "
            f"{label} 上调（本句是推断，不是事实）"
        ],
        "unknowns": [
            "俱乐部/机构的正式口径文本",
            "涉及的金额、期限等细节数字",
        ],
        "evidence_refs": [f["evidence_id"] for f in facts],
        "char_count": sum(len(x) for x in body_lines),
    }


# ---------------------------------------------------------------------------
# 小红书
# ---------------------------------------------------------------------------
def xhs_draft(bundle: dict, *, seq: str, angle: str, titles: list[str]) -> dict:
    e, claim, facts = bundle["event"], bundle["claim"], bundle["evidence"]
    status = e["evidence_status"]
    label, label_note = EVIDENCE_LABEL[status]
    n_domains = len({f["domain"] for f in facts})
    # 「发布方数量」与「独立来源数量」不是一回事：
    # N18(bbc) 与 N20(reuters) 是同一稿的两次发布，算 1 个独立来源。
    # 口径取自 C 线事件对象的 independent_groups，不在这里另算一套。
    n_indep = e.get("independent_groups")

    topic_analysis = (
        f"选题判断：这条线索的价值不在「发生了什么」，而在「为什么同一件事会出现两种说法」。"
        f"当前证据状态为 {label}，共 {len(facts)} 条记录、{n_domains} 个发布方"
        f"（折叠同稿后独立来源 {n_indep} 个）。"
        f"如果只写结论，读者无法判断可信度；写成「证据怎么长出来」的过程，反而更有信息差。"
    )
    archive = [
        f"证据台账（共 {len(facts)} 条）：",
        *[f"{i+1}. {f['fixture_id']}｜{f['publisher']}（{f['credibility_tier']}）"
          f"｜立场 {f['stance']}｜{f['title'][:40]}" for i, f in enumerate(facts)],
        f"事件 ID：{e['event_id']}（三端共用，可回溯）",
        f"Claim ID：{claim['claim_id']}",
    ]
    cover = [
        "封面主标题：一句话说清冲突或制度问题，不超过 14 字",
        "封面副标题：标注证据状态（如「两家说法相反」），避免读者误以为已定论",
        "视觉：深色底 + 单张证据截图裁切，不做人物合成图",
    ]
    pages = [
        {"page": 1, "role": "钩子", "content": f"同一件事，两种说法：{claim['claim_text'][:24]}…"},
        {"page": 2, "role": "事实", "content": "把每条报道按时间顺序列出，标发布方与证据等级"},
        {"page": 3, "role": "冲突点", "content": "指出两种表述的差异具体在哪一句，不评价谁对"},
        {"page": 4, "role": "制度解释", "content": "解释为什么会出现这种分歧（信息源结构/官方节奏）"},
        {"page": 5, "role": "读者能做什么", "content": "给出三个可自查的判断标准"},
        {"page": 6, "role": "追踪", "content": "说明后续会更新什么，引导关注而非诱导转发"},
    ]
    body = (
        f"{claim['claim_text']}\n\n"
        f"先把证据摆出来：这条线索目前有 {len(facts)} 条记录，来自 {n_domains} 个发布方，"
        f"但折叠同稿之后，独立来源只有 {n_indep} 个。"
        f"证据状态是 {label}——{label_note}。\n\n"
        + ("两家说法正好相反：一边说事情已经发生，另一边公开否认。"
           "**这不是「谁在撒谎」的问题，而是证据链还没闭合，尚未定论。**\n\n"
           if status == "CONFLICTING" else "")
        + "很多人看到标题就下结论，但这类事情真正值得看的是「谁先说的、谁跟着说、谁出来否认」。"
        "把这三步拆开，你会发现看起来一致的报道，其实可能来自同一个信息源。\n\n"
        f"目前能确认的是：{facts[0]['title']}（{facts[0]['publisher']}）。"
        "还不能确认的是：细节数字、时间点、以及官方是否会给出一致口径。\n\n"
        "判断这类消息，可以看三件事：一是有没有官方原文，二是有没有第二家独立来源，"
        "三是两家说法是否互相矛盾。三条都过，才可以当事实；只过一条，只能当线索。\n\n"
        "这条线索我会继续跟，有官方口径再更新。"
    )

    return {
        "draft_id": common.stable_id("draft", "xhs", e["event_id"], seq),
        "platform": "xiaohongshu",
        "format": "research_note",
        "status": "DRAFT",
        "publish_allowed": False,
        "event_id": e["event_id"],
        "claim_id": claim["claim_id"],
        "evidence_status": status,
        "display_label": label,
        "angle": angle,
        "seven_pack": {
            "1_选题分析": topic_analysis,
            "2_研究档案": archive,
            "3_标题方案": titles,
            "4_封面方案": cover,
            "5_分页脚本": pages,
            "6_完整正文": body,
            "7_发布与追踪": [
                "发布前：核对每条事实是否都有 evidence_ref",
                "发布时：正文首段标注证据状态，不使用「实锤」「确认」等词",
                "发布后：24 小时内记录评论区的质疑点，作为下一轮追踪线索",
                "更新规则：证据状态变化时补发更正，不删除原帖",
            ],
        },
        "facts": [{"text": f["title"], "evidence_ref": f"{f['fixture_id']}@{f['domain']}",
                   "stance": f["stance"]} for f in facts],
        "inferences": [
            "两家说法相反，可能意味着俱乐部内部尚未形成统一口径（推断，无直接证据）",
        ],
        "unknowns": ["官方原文", "关键细节数字", "是否存在未公开的第三方信源"],
        "evidence_refs": [f["evidence_id"] for f in facts],
        "char_count": len(body),
        "seven_pack_complete": True,
    }


# ---------------------------------------------------------------------------
# 微信公众号
# ---------------------------------------------------------------------------
def wechat_draft(bundle: dict, *, seq: str, question: str, thesis: str) -> dict:
    e, claim, facts = bundle["event"], bundle["claim"], bundle["evidence"]
    status = e["evidence_status"]
    label, label_note = EVIDENCE_LABEL[status]
    n_domains = len({f["domain"] for f in facts})
    n_indep = e.get("independent_groups")
    official = [f for f in facts if f["credibility_tier"] == "OFFICIAL"]
    media = [f for f in facts if f["credibility_tier"] != "OFFICIAL"]

    sections = {
        "研究问题": question,
        "核心论点": thesis,
        "时间线": [
            f"{f['fixture_id']}｜{f['publisher']}｜立场 {f['stance']}｜{f['title']}"
            for f in facts
        ],
        "关键人物与机构": sorted({f["publisher"] for f in facts}),
        "证据结构": [
            f"共 {len(facts)} 条证据，{n_domains} 个发布方，折叠同稿后独立来源 {n_indep} 个；"
            f"官方口径 {len(official)} 条，媒体口径 {len(media)} 条",
            f"证据状态：{label}（{label_note}）",
            "证据等级来自 evidence.classify_source 的域名分级，不由编辑主观判断",
        ],
        "不同观点": [
            "观点一：以官方声明为准，媒体在官方表态前不应定性",
            "观点二：官方否认本身也需要被检验，历史上存在先否认后承认的案例",
            "观点三：真正需要追问的是流程（谁在何时决定），而不是单点结论",
        ],
        "争议与不确定性": [
            "核心事实存在两种对立表述，本文不裁定哪一方正确",
            f"独立来源仅 {n_indep} 个，样本量不足以做趋势判断",
            "细节数字未经二次核对，文中不作精确引用",
        ],
        "结论": (
            (f"就目前证据看，可以确认的是「存在相互矛盾的公开表述」，"
             f"不能确认的是「哪一种表述成立」。这不是报道的失败，而是证据链尚未闭合的正常状态。"
             + ("**在官方二次口径出现之前，本事件尚未定论。**"
                if status == "CONFLICTING" else ""))
        ),
        "后续追踪方向": [
            "官方渠道的二次声明",
            "是否出现第二家独立来源",
            "事件是否进入纪律或监管程序",
        ],
        "来源清单": [
            f"{f['fixture_id']}｜{f['publisher']}（{f['domain']}，{f['credibility_tier']}）"
            f"｜{f['url']}" for f in facts
        ],
    }

    body_parts = [f"# {claim['claim_text']}", ""]
    for name in ("研究问题", "核心论点"):
        body_parts += [f"## {name}", sections[name], ""]
    body_parts += ["## 时间线"]
    body_parts += [f"- {x}" for x in sections["时间线"]] + [""]
    body_parts += ["## 关键人物与机构", "、".join(sections["关键人物与机构"]), ""]
    body_parts += ["## 证据结构"] + [f"- {x}" for x in sections["证据结构"]] + [""]
    body_parts += ["## 不同观点"] + [f"- {x}" for x in sections["不同观点"]] + [""]
    body_parts += ["## 争议与不确定性"] + [f"- {x}" for x in sections["争议与不确定性"]] + [""]
    body_parts += ["## 结论", sections["结论"], ""]
    body_parts += ["## 后续追踪方向"] + [f"- {x}" for x in sections["后续追踪方向"]] + [""]
    body_parts += ["## 来源清单"] + [f"- {x}" for x in sections["来源清单"]]
    body = "\n".join(body_parts)

    return {
        "draft_id": common.stable_id("draft", "wechat", e["event_id"], seq),
        "platform": "wechat",
        "format": "deep_research",
        "status": "DRAFT",
        "publish_allowed": False,
        "event_id": e["event_id"],
        "claim_id": claim["claim_id"],
        "evidence_status": status,
        "display_label": label,
        "sections": sections,
        "body_markdown": body,
        "facts": [{"text": f["title"], "evidence_ref": f"{f['fixture_id']}@{f['domain']}",
                   "stance": f["stance"]} for f in facts],
        "inferences": [
            "官方与媒体的口径差异，可能反映决策流程尚未走完（推断）",
            "若后续进入纪律程序，事件重要性会从当前等级上调（推断）",
        ],
        "unknowns": ["官方完整声明", "内部决策时间点", "是否存在第三方知情方"],
        "evidence_refs": [f["evidence_id"] for f in facts],
        "char_count": len(body),
        "required_sections_present": len(sections) == 10,
    }


# ---------------------------------------------------------------------------
# 合规检查
# ---------------------------------------------------------------------------
def compliance(draft: dict, events: dict) -> dict:
    e = events.get(draft["event_id"]) or {}
    status = draft["evidence_status"]
    checks = []

    def chk(name, ok, note=""):
        checks.append({"rule": name, "passed": bool(ok), "note": note})

    chk("event_id 可回溯", draft["event_id"] in events, draft["event_id"])
    chk("至少 1 条证据引用", len(draft["evidence_refs"]) >= 1,
        f"{len(draft['evidence_refs'])} 条")
    chk("每条事实都有来源引用",
        all(f.get("evidence_ref") for f in draft["facts"]),
        f"{len(draft['facts'])} 条事实")

    text = "\n".join(
        str(v) for k, v in (draft.get("sections") or {}).items() if k != "证据状态"
    ) + (draft.get("body_markdown") or "") \
        + ((draft.get("seven_pack") or {}).get("6_完整正文") or "")
    if status != "OFFICIAL_CONFIRMED":
        bad = [w for w in ("已确认", "实锤", "官方确认") if w in text]
        chk("非官方口径不得写成已确认", not bad, f"命中 {bad}" if bad else "未见违规表述")
        chk("冲突事件必须写明尚未定论",
            status != "CONFLICTING" or "尚未定论" in text or "存在冲突" in text,
            "已写明" if status == "CONFLICTING" else "不适用")
    chk("状态为内部草稿", draft["status"] == "DRAFT", draft["status"])
    chk("无发布入口", draft["publish_allowed"] is False, "publish_allowed=False")
    chk("事实/推断/未知三分",
        all(k in draft for k in ("facts", "inferences", "unknowns")),
        "三数组齐备")

    if draft["platform"] == "telegram":
        need = ["事件标题", "事件时间", "事件内容", "信息来源", "证据状态",
                "重要性", "待核实事项", "后续观察点"]
        chk("Telegram 八字段齐备", all(k in draft["sections"] for k in need),
            f"{sum(1 for k in need if k in draft['sections'])}/8")
    elif draft["platform"] == "xiaohongshu":
        chk("小红书七项交付包齐备",
            len(draft.get("seven_pack") or {}) == 7,
            f"{len(draft.get('seven_pack') or {})}/7")
    elif draft["platform"] == "wechat":
        chk("公众号十段结构齐备",
            draft.get("required_sections_present") is True,
            f"{len(draft.get('sections') or {})}/10")

    return {"draft_id": draft["draft_id"], "platform": draft["platform"],
            "checks": checks, "passed": all(c["passed"] for c in checks),
            "failed": [c["rule"] for c in checks if not c["passed"]]}


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def build() -> dict:
    common.ensure_dirs()
    c = common.read_json(C_EVIDENCE)
    picker = _pick(c)
    events = picker["events"]
    bundle = picker["bundle"]

    e_conflict = _find_by_status(events, "CONFLICTING", "Chelsea")   # 冲突事件
    e_official = _find_by_status(events, "OFFICIAL_CONFIRMED", "squad cost")  # 官方公告
    e_transfer = _find_event(events, "Sporting forward")              # 单一来源 + 转载
    e_gov = _find_by_status(events, "UNVERIFIED", "sporting director")  # 官方否认

    # 标题里的「几家媒体」必须来自实际证据，不能写死。
    # 首版写死「四家媒体」，而这批证据实际只有 2 个发布方（bbc + mirror），
    # 标题本身就成了不实陈述——这是内容生产环节最不能犯的错。
    _tb = bundle(e_transfer)
    n_pub = len({f["domain"] for f in _tb["evidence"] if f.get("domain")}) or 1

    drafts = [
        telegram_draft(bundle(e_conflict), seq="01"),
        telegram_draft(bundle(e_official), seq="02"),
        xhs_draft(bundle(e_transfer), seq="01",
                  angle="转载如何制造出「很多家在报」的错觉",
                  titles=[f"同一笔转会，{n_pub} 家媒体其实只有一个信源",
                          "转会窗里最容易被骗的一步：把转载当独立来源",
                          "看懂了转载链，你就不会被「多家报道」带节奏"]),
        xhs_draft(bundle(e_conflict), seq="02",
                  angle="同一件事两种说法，怎么判断谁在说真话",
                  titles=["同一件事，两种完全相反的说法",
                          "当俱乐部说「没这回事」，该信谁",
                          "一条新闻的可信度，看这三步就够了"]),
        wechat_draft(bundle(e_conflict), seq="01",
                     question="同一事件出现相互矛盾的公开表述时，情报系统应当如何定性？",
                     thesis="在证据链闭合之前，正确做法是记录冲突而不是裁定对错；"
                            "冲突本身是信息，不是噪声。"),
        wechat_draft(bundle(e_gov), seq="02",
                     question="俱乐部官方否认与媒体报道对立时，制度上应当由谁给出最终口径？",
                     thesis="官方否认只解决「机构立场」，不解决「事实是否发生」；"
                            "两者的差别决定了一条情报能不能被写成事实。"),
    ]

    results = [compliance(d, events) for d in drafts]

    # 三端差异化检查：同一事件不得三端同一文本
    by_event = {}
    for d in drafts:
        by_event.setdefault(d["event_id"], []).append(d)
    diff_checks = []
    for eid, group in by_event.items():
        if len(group) < 2:
            continue
        texts = [(d.get("body_markdown")
                  or (d.get("seven_pack") or {}).get("6_完整正文")
                  or d.get("sections", {}).get("事件内容", "")) for d in group]
        diff_checks.append({
            "event_id": eid,
            "platforms": [d["platform"] for d in group],
            "texts_identical": len(set(texts)) < len(texts),
            "lengths": [len(t) for t in texts],
        })

    payload = {
        "line": "F",
        "task": "FIO-PHASE-01-F 编辑生产与三端内容输出",
        "generated_at": common.FROZEN_NOW,
        "policy": "全部为内部草稿；无发布函数、无平台 API 调用、无自动批准。",
        "counts": {
            "total": len(drafts),
            "by_platform": _counts([d["platform"] for d in drafts]),
            "by_event": _counts([d["event_id"] for d in drafts]),
            "by_status": _counts([d["status"] for d in drafts]),
            "by_evidence_status": _counts([d["evidence_status"] for d in drafts]),
        },
        "drafts": drafts,
        "compliance": results,
        "differentiation": diff_checks,
        "acceptance": {
            "telegram_ge_2": sum(1 for d in drafts if d["platform"] == "telegram") >= 2,
            "xiaohongshu_ge_2": sum(1 for d in drafts if d["platform"] == "xiaohongshu") >= 2,
            "wechat_ge_2": sum(1 for d in drafts if d["platform"] == "wechat") >= 2,
            "all_traceable": all(d["event_id"] in events and d["evidence_refs"]
                                 for d in drafts),
            "all_compliance_passed": all(r["passed"] for r in results),
            "all_drafts_only": all(d["status"] == "DRAFT" and not d["publish_allowed"]
                                   for d in drafts),
            "no_identical_cross_platform": all(not c["texts_identical"] for c in diff_checks),
        },
    }
    common.write_json(common.EVIDENCE / "F_editorial.json", payload)
    return payload


def _counts(values) -> dict:
    out = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out


def main(argv=None) -> int:
    d = build()
    print(f"[F] 草稿 {d['counts']['total']} 份：" +
          " ".join(f"{k}={v}" for k, v in d["counts"]["by_platform"].items()))
    print(f"[F] 证据状态分布：" +
          " ".join(f"{k}={v}" for k, v in d["counts"]["by_evidence_status"].items()))
    for r in d["compliance"]:
        print(f"    {r['platform']:<12} {r['draft_id']} "
              f"{'PASS' if r['passed'] else 'FAIL ' + str(r['failed'])}")
    for c in d["differentiation"]:
        print(f"[F] 同事件多端：{c['platforms']} 文本相同={c['texts_identical']} "
              f"字数={c['lengths']}")
    for k, v in d["acceptance"].items():
        print(f"    验收 {k:<32} {'PASS' if v else 'FAIL'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
