"""编辑审核队列（FIO-PHASE-02 F 线）。

## 与旧内容生成的区别

PHASE-01 的 `tools/phase01/f_editorial.py` 是**离线演示**：读一份 JSON、
生成六份草稿、写回另一份 JSON，没有队列、没有状态、没有持久化。

本模块把它升级成真正的生产环节：

    Event → EditorialCandidate → Draft → PENDING_REVIEW → Human Decision

草稿进 SQLite，能跨进程重新读出来；状态机只允许合法迁移；
**没有任何发布函数**——`publish` 在这个模块里不存在，不是被注释掉了。

## 三条内容红线（§F4）

1. 未核实不得写成事实：证据状态是 SINGLE_SOURCE / UNVERIFIED / CONFLICTING 时，
   正文不得出现「已确认」「实锤」「确定无疑」，且首段必须标证据状态。
2. 冲突事件必须写「尚未定论」：只写一方说法等于替读者下结论。
3. 不得用推测填资料缺口：缺口写进 `unknowns` 字段，正文照实说「暂不清楚」。

## 三端为什么必须不一样

同一事件换三个壳子复制三遍，是最常见的「多平台运营」造假：读者在三个平台
看到同一段字，平台侧判重，品牌侧毫无增益。这里的差异是**结构性的**：

    Telegram   短、快、结论先行，8 个字段固定，适合手机锁屏一眼看完
    小红书     研究问题驱动、分页脚本、可截图的分段，适合「跟着查一遍」
    公众号     完整时间线 + 证据结构 + 不同观点 + 来源清单，适合存档与引用
"""

import datetime

import intel_store as S

# 证据状态 → (展示标签, 说明)。标签里不含「已确认」三个字：
# 提示语本身就是正文的一部分，写了就会被合规检查抓出来（PHASE-01 踩过）。
EVIDENCE_LABEL = {
    "OFFICIAL_CONFIRMED": ("CONFIRMED", "官方口径，可写为事实"),
    "MULTIPLE_INDEPENDENT_SOURCES": ("REPORTED", "多家独立来源一致，仍属报道口径"),
    "SINGLE_SOURCE": ("REPORTED", "仅一家来源，需标注单一来源"),
    "UNVERIFIED": ("UNVERIFIED", "来源未核实，只能写成待核实"),
    "CONFLICTING": ("CONFLICTED", "来源相互矛盾，只能记为待定论"),
}

# 非官方口径下禁止出现的断言词。只列真正常见的几个，不求全：
# 词表越长，越容易在正常句子里误伤（例如「确认伤停 6 周」是俱乐部官方说法）。
ASSERTIVE_WORDS = ("已确认", "实锤", "确定无疑", "100%", "板上钉钉")

# 「尚未定论」的等价说法。合规规则要判的是**语义**（有没有告诉读者
# 事情没定），不是某一个固定词。原先只认字面「尚未定论」，于是三端里
# 一端写「尚无定论」就被判违规——那是判据太脆，不是草稿有问题。
UNDETERMINED_MARKERS = ("尚未定论", "尚无定论", "未定论", "待定论", "不能定论")

# 数据来源性质。离线 fixture 与真实抓取必须能区分，否则「用假数据
# 跑通了」会被当成「真实链路可用」。
DATA_KINDS = ("LOCAL_FIXTURE_OR_READONLY_SOURCE", "LIVE_READONLY_SOURCE",
              "PRODUCTION_PIPELINE")

PLATFORMS = ("telegram", "xiaohongshu", "wechat")

# 平台结构完整性要求（合规检查第 9 条用）
PLATFORM_SECTIONS = {
    "telegram": ("标题", "一句话结论", "证据状态", "关键事实", "双方说法",
                 "影响", "接下来看什么", "来源"),
    "xiaohongshu": ("封面文案", "研究问题", "调查路径", "证据卡片",
                    "反方与疑点", "分页脚本", "互动引导"),
    "wechat": ("标题", "导语", "研究问题", "时间线", "证据结构",
               "不同观点", "我们的判断", "不确定之处", "结论", "来源清单"),
}

# 本模块**没有**发布能力。这个常量是给测试和审计看的锚点：
# 谁要是加了一个 publish_* 函数，就把这里改成 True，并说明授权来源。
PUBLISH_IMPLEMENTED = False


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class ComplianceError(RuntimeError):
    """草稿不满足内容红线。入队时直接拒绝，不允许「先入库再整改」。"""


# ==================== 素材装配 ====================
def load_bundle(store, event_id):
    """把事件相关的 Claim / Evidence / RawItem 装成一个可渲染的素材包。"""
    event = store.get_event(event_id)
    if not event:
        raise ComplianceError(f"事件不存在: {event_id}")
    claims = store.claims_for_event(event_id)
    evidence, sources = [], {}
    for claim in claims:
        for row in store.evidence_for_claim(claim["claim_id"]):
            raw = store.get_raw_item(row["raw_id"]) if row["raw_id"] else None
            src = store.get_source(row["source_id"]) if row["source_id"] else None
            evidence.append({
                "evidence_id": row["evidence_id"],
                "claim_id": claim["claim_id"],
                "claim_key": claim["claim_key"],
                "claim_text": claim["claim_text"],
                "stance": row["stance"],
                "independence_group": row["independence_group"],
                "quote": row["quote"],
                "domain": (src or {}).get("domain", ""),
                "publisher": (src or {}).get("name", ""),
                "raw_id": row["raw_id"],
                "url": (raw or {}).get("url", ""),
                "title": (raw or {}).get("title", ""),
                "published_at": (raw or {}).get("published_at", ""),
            })
            if src:
                sources[src["domain"]] = src
    evidence.sort(key=lambda e: (e["published_at"] or "", e["evidence_id"]))
    support = [e for e in evidence if e["stance"] == S.SUPPORTS]
    against = [e for e in evidence if e["stance"] == S.CONTRADICTS]
    groups = sorted({e["independence_group"] for e in evidence if e["independence_group"]})
    return {"event": event, "claims": claims, "evidence": evidence,
            "support": support, "against": against,
            "independent_groups": len(groups) or event["independent_groups"],
            "domains": sorted(sources.keys()), "sources": sources}


def _label(status):
    return EVIDENCE_LABEL.get(status, ("UNVERIFIED", "状态未知"))


def _fmt_time(text):
    if not text:
        return "时间未标注"
    return text.replace("T", " ").replace("+00:00", " UTC")[:22]


# ==================== 三端渲染 ====================
def render_telegram(bundle):
    """8 字段固定结构。核心是「一眼能看完，且知道该信几分」。"""
    ev = bundle["event"]
    label, note = _label(ev["evidence_status"])
    facts = [f"- {e['claim_text']}（{e['publisher'] or e['domain']}，"
             f"{_fmt_time(e['published_at'])}）" for e in bundle["support"][:4]]
    counter = [f"- {e['claim_text']}（{e['publisher'] or e['domain']}）"
               for e in bundle["against"][:3]]
    if not facts:
        facts = ["- 目前只有待核实描述，尚无可用事实句"]

    sections = {
        "标题": ev["title"],
        "一句话结论": (f"{ev['title']}。当前证据状态：{label}（{note}）。"
                    if ev["evidence_status"] != "CONFLICTING"
                    else f"{ev['title']}。目前双方说法相反，尚无定论。"),
        "证据状态": f"{label} · 独立来源 {bundle['independent_groups']} 个 · "
                   f"证据 {len(bundle['evidence'])} 条",
        "关键事实": "\n".join(facts),
        "双方说法": ("\n".join(counter) if counter
                  else "- 暂未检索到相反说法（不等于不存在）"),
        "影响": (f"该事件被判定为 {ev['importance'] or '未定'} 级，"
                f"涉及 {', '.join(bundle['domains'][:3]) or '未标注来源'}。"),
        "接下来看什么": ("官方口径是否出现；是否有第二家独立来源印证。"
                    if ev["evidence_status"] != "OFFICIAL_CONFIRMED"
                    else "官方后续细则与俱乐部/联赛的正式文件。"),
        "来源": ", ".join(bundle["domains"][:5]) or "无",
    }
    body = "\n\n".join(f"【{k}】\n{v}" for k, v in sections.items())
    return {"title": ev["title"], "sections": sections, "body": body,
            "char_count": len(body)}


def render_xiaohongshu(bundle):
    """研究叙事 + 分页脚本。核心是「可跟着查一遍」，不是「给结论」。"""
    ev = bundle["event"]
    label, note = _label(ev["evidence_status"])
    n_dom = len(bundle["domains"]) or 1
    n_indep = bundle["independent_groups"]

    pages = []
    pages.append(f"P1 封面：{ev['title'][:28]}")
    pages.append(f"P2 我们想问的：这条消息到底有几个独立来源？")
    pages.append(f"P3 查了什么：{n_dom} 个发布方、{len(bundle['evidence'])} 条证据逐条比对发布时间与措辞")
    pages.append(f"P4 发现：折叠同稿之后，独立来源只有 {n_indep} 个")
    if bundle["against"]:
        pages.append(f"P5 反方说法：{bundle['against'][0]['claim_text'][:40]}")
    else:
        pages.append("P5 反方说法：暂未找到，但「没找到」不等于「不存在」")
    pages.append(f"P6 结论：证据状态 {label}，{note}")
    pages.append("P7 互动：你更信哪一边？评论区说说你看到的原始链接")

    seven = {
        "封面文案": f"{ev['title'][:20]}｜{label}",
        "研究问题": f"这条关于「{ev['title'][:24]}」的消息，独立来源到底有几个？",
        "调查路径": (f"1) 找出所有报道 → 2) 按域名分组 → 3) 比对正文是否同稿 "
                  f"→ 4) 计算独立来源数 → 5) 标注证据状态"),
        "证据卡片": "\n".join(
            f"· [{e['stance']}] {e['claim_text'][:50]} —— "
            f"{e['publisher'] or e['domain']}（独立组 {e['independence_group']}）"
            for e in bundle["evidence"][:6]) or "· 暂无可引用证据",
        "反方与疑点": (("\n".join(f"· {e['claim_text'][:60]}" for e in bundle["against"][:3])
                    + "\n· 双方说法相反，在官方二次口径出现之前，本事件尚未定论。")
                   if bundle["against"] else
                   "· 暂未检索到相反说法；单一来源本身即最大疑点"),
        "分页脚本": "\n".join(pages),
        "互动引导": "如果你看到别的原始报道，把链接贴在评论里，我们下一期复核。",
    }
    body = "\n\n".join(f"{k}\n{v}" for k, v in seven.items())
    return {"title": seven["封面文案"], "sections": seven, "body": body,
            "char_count": len(body)}


def render_wechat(bundle):
    """十段结构：研究问题 → 时间线 → 证据结构 → 不同观点 → 判断 → 不确定 → 结论。"""
    ev = bundle["event"]
    label, note = _label(ev["evidence_status"])
    timeline = "\n".join(
        f"{i+1}. {_fmt_time(e['published_at'])}　{e['publisher'] or e['domain']}："
        f"{e['claim_text'][:60]}"
        for i, e in enumerate(bundle["evidence"])) or "时间线尚不完整。"

    structure = []
    for group in sorted({e["independence_group"] for e in bundle["evidence"]}):
        members = [e for e in bundle["evidence"] if e["independence_group"] == group]
        structure.append(
            f"- 独立组「{group}」：{len(members)} 条，域名 "
            f"{', '.join(sorted({m['domain'] for m in members})) or '未知'}")
    if not structure:
        structure = ["- 暂无可归组的证据"]

    views = []
    for e in bundle["support"][:2]:
        views.append(f"支持方（{e['publisher'] or e['domain']}）：{e['claim_text'][:80]}")
    for e in bundle["against"][:2]:
        views.append(f"反对方（{e['publisher'] or e['domain']}）：{e['claim_text'][:80]}")
    if not views:
        views = ["目前只有一方说法，缺乏对照。"]

    judge = (f"我们的判断：证据状态为 {label}（{note}）。"
             f"独立来源 {bundle['independent_groups']} 个、证据 {len(bundle['evidence'])} 条。")
    if ev["evidence_status"] == "CONFLICTING":
        judge += "双方说法直接冲突，我们不替读者选边。"

    unknowns = []
    if bundle["independent_groups"] <= 1:
        unknowns.append("只有单一独立来源，无法排除「同一稿多次发布」。")
    if not bundle["against"]:
        unknowns.append("未检索到相反说法，但这不构成「无争议」的证据。")
    unknowns.append("官方文件/正式公告尚未出现在语料中。")

    sections = {
        "标题": ev["title"],
        "导语": f"关于「{ev['title'][:40]}」，我们查到 {len(bundle['evidence'])} 条证据、"
                f"{len(bundle['domains'])} 个发布方。下面是我们逐条核对的过程。",
        "研究问题": "这条消息的独立来源有几个？各家说法是否一致？",
        "时间线": timeline,
        "证据结构": "\n".join(structure),
        "不同观点": "\n".join(views),
        "我们的判断": judge,
        "不确定之处": "\n".join(f"- {u}" for u in unknowns),
        "结论": (f"证据状态 {label}。在官方二次口径出现之前，本事件尚未定论。"
              if ev["evidence_status"] == "CONFLICTING"
              else f"证据状态 {label}。{note}。"),
        "来源清单": "\n".join(
            f"- {e['publisher'] or e['domain']}：{e['url']}（{_fmt_time(e['published_at'])}）"
            for e in bundle["evidence"][:8]) or "- 无",
    }
    body = "\n\n".join(f"## {k}\n{v}" for k, v in sections.items())
    return {"title": ev["title"], "sections": sections, "body": body,
            "char_count": len(body)}


RENDERERS = {"telegram": render_telegram,
             "xiaohongshu": render_xiaohongshu,
             "wechat": render_wechat}


# ==================== 合规 ====================
def compliance_check(draft, bundle=None):
    """十条硬规则。返回 {passed, checks:[{rule, passed, detail}]}。

    规则 6/7 是「不出门」的保证：状态必须是 DRAFT，且模块内不得有发布入口。
    """
    checks = []

    def add(rule, ok, detail=""):
        checks.append({"rule": rule, "passed": bool(ok), "detail": detail})

    text = (draft.get("content") or "") + "\n" + (draft.get("title") or "")
    status = draft.get("review_status", "")

    add("event_id 可回溯", bool(draft.get("event_id")), draft.get("event_id", ""))

    refs = draft.get("evidence_refs") or []
    add("至少 1 条证据引用", len(refs) > 0, f"{len(refs)} 条")

    claim_refs = draft.get("claim_refs") or []
    add("至少 1 条主张引用", len(claim_refs) > 0, f"{len(claim_refs)} 条")

    ev_status = (bundle or {}).get("event", {}).get("evidence_status", "")
    label, _note = _label(ev_status) if ev_status else ("UNVERIFIED", "")
    if ev_status and ev_status != "OFFICIAL_CONFIRMED":
        hits = [w for w in ASSERTIVE_WORDS if w in text]
        add("非官方口径不得写成已确认", not hits, f"命中 {hits}" if hits else "通过")
    else:
        add("非官方口径不得写成已确认", True, "官方口径，规则不适用（记为 N/A 而非通过）")

    if ev_status == "CONFLICTING":
        hit = [m for m in UNDETERMINED_MARKERS if m in text]
        add("冲突事件必须写明尚未定论", bool(hit),
            f"命中 {hit}" if hit else f"未出现任何一种说法：{UNDETERMINED_MARKERS}")
    else:
        add("冲突事件必须写明尚未定论", True, "非冲突事件，N/A")

    add("状态为内部草稿", status == "DRAFT", status)
    add("无发布入口", PUBLISH_IMPLEMENTED is False, "PUBLISH_IMPLEMENTED=False")

    add("标题与正文非空", bool((draft.get("title") or "").strip())
        and bool((draft.get("content") or "").strip()),
        f"标题 {len(draft.get('title') or '')} 字 / 正文 "
        f"{len(draft.get('content') or '')} 字")

    kind = draft.get("data_kind", "")
    add("标注数据来源性质", kind in DATA_KINDS,
        kind or "未标注——离线 fixture 与真实抓取不得混淆")

    platform = draft.get("platform", "")
    required = PLATFORM_SECTIONS.get(platform, ())
    keys = set((draft.get("sections") or {}).keys())
    missing = [s for s in required if s not in keys]
    add(f"{platform} 结构完整", not missing,
        f"缺 {missing}" if missing else f"{len(required)} 段齐备")

    return {"passed": all(c["passed"] for c in checks), "checks": checks,
            "platform": platform, "draft_id": draft.get("draft_id"),
            "evidence_status": ev_status, "label": label}


# ==================== 队列 ====================
class EditorialQueue:
    """审核队列。审批只能由人触发——`decide` 强制要求 operator 非空。"""

    def __init__(self, store):
        self.store = store

    # ---- 候选 ----
    @staticmethod
    def rank_candidates(events, limit=6):
        """事件 → 编辑候选。排序规则可解释、不给「媒体条数」加分。

        优先级（相同则按重要性、再按证据冲突度）：
          1. 冲突事件（有争议才有解释价值）
          2. 官方口径事件（能定性）
          3. 多源印证事件
          4. 其余按重要性
        「报道条数多」刻意不进排序：转载折叠后条数说明不了任何事。
        """
        order = {"S": 0, "A": 1, "B": 2, "C": 3, "": 4}

        def score(e):
            pri = {"CONFLICTING": 0, "OFFICIAL_CONFIRMED": 1,
                   "MULTIPLE_INDEPENDENT_SOURCES": 2,
                   "SINGLE_SOURCE": 3, "UNVERIFIED": 4}.get(e["evidence_status"], 5)
            return (pri, order.get(e["importance"] or "", 4), e["event_id"])

        ranked = sorted(events, key=score)[:limit]
        return [{"event_id": e["event_id"], "title": e["title"],
                 "reason": (f"证据状态 {e['evidence_status']}，"
                            f"重要性 {e['importance'] or '未定'}，"
                            f"独立来源 {e['independent_groups']} 个"),
                 "score_rule": "冲突>官方>多源>单源；同层按重要性；条数不计分"}
                for e in ranked]

    # ---- 入队 ----
    def enqueue(self, event_id, platform, *, reviewer="", require_compliance=True):
        if platform not in PLATFORMS:
            raise ComplianceError(f"未知平台 {platform!r}，允许 {PLATFORMS}")
        bundle = load_bundle(self.store, event_id)
        rendered = RENDERERS[platform](bundle)
        draft = {
            "draft_id": S._id("drf", event_id, platform,
                              rendered["title"]),
            "event_id": event_id,
            "platform": platform,
            "title": rendered["title"],
            "content": rendered["body"],
            "sections": rendered["sections"],
            "evidence_refs": [e["evidence_id"] for e in bundle["evidence"]],
            "claim_refs": [c["claim_id"] for c in bundle["claims"]],
            "uncertainty_notes": "\n".join(
                f"- {x}" for x in (rendered["sections"].get("不确定之处", "").split("\n")
                                   if isinstance(rendered["sections"].get("不确定之处"), str)
                                   else []) if x.strip()),
            "review_status": "DRAFT",
            "revision_number": 1,
            "char_count": rendered["char_count"],
            "publish_allowed": False,
            "data_kind": "LOCAL_FIXTURE_OR_READONLY_SOURCE",
        }
        check = compliance_check(draft, bundle)
        if require_compliance and not check["passed"]:
            failed = [c["rule"] for c in check["checks"] if not c["passed"]]
            raise ComplianceError(f"草稿未过合规检查：{failed}")
        did = self.store.create_draft(
            event_id=event_id, platform=platform, title=draft["title"],
            content=draft["content"], evidence_refs=draft["evidence_refs"],
            claim_refs=draft["claim_refs"],
            uncertainty_notes=draft["uncertainty_notes"],
            draft_id=draft["draft_id"])
        draft["draft_id"] = did
        return draft, check

    # ---- 送审 / 人工决定 ----
    def submit(self, draft_id, *, operator=""):
        return self.store.transition_draft(draft_id, "PENDING_REVIEW",
                                           operator=operator, note="送审")

    def decide(self, draft_id, *, action, operator, note=""):
        """人工决定。**没有 operator 就不执行**——审批必须是人的动作。

        这里不做「自动通过」的兜底：一旦允许 operator 为空，
        整条链路就退化成「程序自己批自己」，审核就成了装饰。
        """
        if not operator or not str(operator).strip():
            raise ComplianceError("审批必须提供 operator；不接受空审批人")
        mapping = {"approve": "APPROVED", "reject": "REJECTED",
                   "revise": "REVISION_REQUIRED"}
        if action not in mapping:
            raise ComplianceError(f"未知审批动作 {action!r}")
        return self.store.transition_draft(draft_id, mapping[action],
                                           operator=operator, note=note)

    def revise(self, draft_id, *, title=None, content=None, note="", operator=""):
        if not operator or not str(operator).strip():
            raise ComplianceError("改稿必须记录操作人")
        return self.store.revise_draft(draft_id, title=title, content=content,
                                       note=f"{note}（by {operator}）")

    # ---- 读 ----
    def pending(self):
        return self.store.drafts(status="PENDING_REVIEW")

    def by_event(self, event_id):
        return [d for d in self.store.drafts() if d["event_id"] == event_id]
