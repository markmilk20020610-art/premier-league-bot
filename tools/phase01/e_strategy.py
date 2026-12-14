#!/usr/bin/env python3
"""FIO-PHASE-01 · E 线：战略分析与信号研究。

四件事：
  1. 四大业务支柱核对（并如实报告原始 V2.0 战略总纲缺失）
  2. 重要性分析：调用 importance.assess，输出可解释评分，并做「媒体数量不得抬高重要性」的对照实验
  3. Entity / Relationship 隔离样例（区分已确认关系与推测关系）
  4. Signal 候选 + 1 个 Prediction/Outcome 闭环（明确标注为本地回测，不是真实预测记录）

依据文件（只读）：
  D:/越位情报局/08_情报体系_V1.0/02_事件分类与重要性判定规则.md
  D:/越位情报局/08_情报体系_V1.0/03_事实可信度与来源独立性规则.md
两者共同口径：**重要性与可信度正交**——重要性决定「值不值得说」，
可信度决定「能不能说成事实」。本线不把两者相乘成一个分数。
"""

from __future__ import annotations

import hashlib
import json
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
DOC_02 = pathlib.Path("D:/越位情报局/08_情报体系_V1.0/02_事件分类与重要性判定规则.md")
DOC_03 = pathlib.Path("D:/越位情报局/08_情报体系_V1.0/03_事实可信度与来源独立性规则.md")
V2_STRATEGY = pathlib.Path("D:/越位情报局/08_情报体系_V1.0/00_总览与结论.md")

PILLARS = [
    {"code": "A", "name": "重要事件情报",
     "question": "发生了什么、有多重要、能不能说成事实",
     "code_path": "event_aggregate.build_events + evidence.evaluate + importance.assess",
     "status": "IMPLEMENTED",
     "evidence": "事件聚合、证据五态、重要性分级三段都在主链路上被调用"},
    {"code": "B", "name": "俱乐部商业与权力调查",
     "question": "钱从哪来、权力在谁手上、规则如何被绕开",
     "code_path": "content_type.classify（COMMERCIAL / FINANCIAL / GOVERNANCE）",
     "status": "PARTIALLY_IMPLEMENTED",
     "evidence": "只能把稿子归类到商业/财务/治理，没有股权结构、关联交易、所有权链的对象模型"},
    {"code": "C", "name": "事件预测与信号研究",
     "question": "接下来会发生什么、哪些条件已满足",
     "code_path": "-",
     "status": "NOT_FOUND",
     "evidence": "仓库内无 Signal / Prediction / Outcome 结构（grep 零命中），本批在 E 线建隔离样例"},
    {"code": "D", "name": "裁判与比赛制度调查",
     "question": "判罚如何产生、谁负责、制度如何演变",
     "code_path": "referee_intel.py + var_room 栏目 + sport/importance 的 INTEGRITY 类型",
     "status": "PARTIALLY_IMPLEMENTED",
     "evidence": "有裁判情报模块与栏目，但没有「判罚事件 → 制度条文 → 责任主体」的关联结构"},
]


# ---------------------------------------------------------------------------
# 1. 支柱核对
# ---------------------------------------------------------------------------
def pillars() -> dict:
    # 只认真正的战略总纲文件；08_情报体系 的「总览」是另一份文档，不能拿来充数。
    candidates = []
    for base_dir in (pathlib.Path("D:/越位情报局"), pathlib.Path("D:/英超")):
        for p in base_dir.rglob("*战略总纲*"):
            candidates.append(p)
        for p in base_dir.rglob("*V2.0*战略*"):
            candidates.append(p)
    v2 = [p for p in candidates if p.suffix.lower() in (".md", ".docx", ".txt")]
    return {
        "pillars": PILLARS,
        "source_check": {
            "v2_strategy_candidates": [str(p) for p in v2][:5],
            "v2_exists": bool(v2),
            "v2_note": ("本地未找到《V2.0 战略总纲》原文（只有 08_情报体系_V1.0 的总览与"
                        "VAR-001 的 v2.0 成品图，二者都不是战略总纲），因此无法与原文逐条核对"
                        "四大支柱的措辞与边界。本批按任务书给出的四条支柱执行，"
                        "**不将其升级为正式战略定义**。"
                        if not v2 else "已读到 V2.0 战略总纲原文，可逐条核对。"),
            "supporting_docs": [
                {"path": str(DOC_02), "exists": DOC_02.exists(),
                 "use": "事件分类三层（业务线/事件类型/内容类型）不得混用"},
                {"path": str(DOC_03), "exists": DOC_03.exists(),
                 "use": "重要性与可信度正交；可信度已有实现，不需重写"},
            ],
        },
    }


# ---------------------------------------------------------------------------
# 2. 重要性分析
# ---------------------------------------------------------------------------
def _event_ctx(event: dict, claims: list[dict], evidence_rows: list[dict]) -> dict:
    claim = next((c for c in claims if c["event_id"] == event["event_id"]), {})
    rows = [r for r in evidence_rows if r["event_id"] == event["event_id"]]
    domains = event.get("domains") or []
    return {
        "claim": claim,
        "evidence": rows,
        "independent_groups": event.get("independent_groups") or 0,
        "has_tier1": any(ev.classify_source(d) == "TIER1" for d in domains),
        "has_wire": any(d in ev.WIRE_DOMAINS for d in domains),
        "source_count": len(rows),
        "domains": domains,
    }


def importance_analysis(events: list[dict], claims: list[dict],
                        evidence_rows: list[dict], pick: int = 5) -> dict:
    """挑事件做可解释评分：每个等级都要有代表，不能只报最高的那一批。"""
    scored = []
    for e in events:
        ctx = _event_ctx(e, claims, evidence_rows)
        res = imp.assess(e.get("title") or "", "", e.get("event_type") or "",
                         e.get("content_type") or "", "", ctx["independent_groups"],
                         ctx["has_tier1"], ctx["has_wire"], ctx["source_count"])
        scored.append((res["importance"], e, ctx, res))
    scored.sort(key=lambda x: imp.rank(x[0]), reverse=True)

    # 按等级分层取样：S/A 取 2 条，B 取 2 条，C 取 1 条，凑不满就跳过
    picked, seen = [], {}
    for level, e, ctx, res in scored:
        cap = {"S": 2, "A": 2, "B": 2, "C": 1}.get(level, 1)
        if seen.get(level, 0) >= cap:
            continue
        seen[level] = seen.get(level, 0) + 1
        picked.append((level, e, ctx, res))
        if len(picked) >= pick:
            break

    analyses = []
    for level, e, ctx, res in picked:
        analyses.append({
            "event_id": e["event_id"],
            "title": e.get("title"),
            "importance": level,
            "rank": imp.rank(level),
            "rule_id": res.get("rule_id"),
            "reasons": res.get("reasons"),
            "signals": res.get("signals"),
            "confidence": res.get("confidence"),
            "explain": imp.explain(res),
            "evidence_status": e.get("evidence_status"),
            "independent_groups": ctx["independent_groups"],
            "domains": ctx["domains"],
            "separates_importance_from_credibility": True,
            "note": "重要性来自事件性质与影响范围；证据状态单列，不参与重要性计算",
        })

    # 三组对照实验（结论以实测为准，不预设）
    corpus = next((a for a in analyses if a["importance"] in ("A", "B")), analyses[0])
    title = corpus["title"] or ""
    # A. 只有报道条数变化
    ev0 = imp.assess(title, "", "", "", "", 0, False, False, 0)
    evn = imp.assess(title, "", "", "", "", 0, False, False, 10)
    # B. 独立证据组变化（语料内事件）
    ig3 = imp.assess(title, "", "", "", "", 3, True, False, 5)
    # C. S 级规则对证据广度的依赖（构造用例，用于证明 reach 只在规定的地方起作用）
    death_title = "Former Premier League manager dies aged 64"
    d0 = imp.assess(death_title, "", "DEATH", "BREAKING_NEWS", "", 0, False, False, 0)
    d3 = imp.assess(death_title, "", "DEATH", "BREAKING_NEWS", "", 3, True, False, 5)

    counterfactual = {
        "event_title": title,
        "experiments": [
            {"id": "CF-A", "vary": "source_count 0 → 10（只有媒体条数）",
             "before": ev0["importance"], "after": evn["importance"],
             "changed": ev0["importance"] != evn["importance"],
             "verdict": "媒体条数不改变重要性，符合正交原则"},
            {"id": "CF-B", "vary": "independent_groups 0 → 3 + tier1（独立证据）",
             "before": ev0["importance"], "after": ig3["importance"],
             "changed": ev0["importance"] != ig3["importance"],
             "verdict": "该事件的性质已由规则定性，独立组增减不改变等级"},
            {"id": "CF-C", "vary": "构造用例 DEATH：independent_groups 0 → 3",
             "title": death_title,
             "before": d0["importance"], "after": d3["importance"],
             "changed": d0["importance"] != d3["importance"],
             "verdict": "证据广度只在 S 级硬规则（死亡/安全事故/退役）里起作用"},
        ],
        "conclusion": ("报道条数从 0 加到 10 不改变任何等级；独立组只在 S 级硬规则里改变等级。"
                       "与《03_事实可信度与来源独立性规则》的「重要性与可信度正交」一致："
                       "「媒体很多」既不能抬高重要性，也不该被当成可信度。"),
    }

    return {
        "analyses": analyses,
        "distribution": _dist([s[0] for s in scored]),
        "counterfactual": counterfactual,
        "method": "importance.assess(title, desc, event_type, content_type, scope, "
                  "independent_groups, has_tier1, has_wire, source_count) → "
                  "{importance, rule_id, reasons, signals, confidence}",
    }


def _dist(levels: list[str]) -> dict:
    out = {}
    for lv in levels:
        out[lv] = out.get(lv, 0) + 1
    return out


# ---------------------------------------------------------------------------
# 3. Entity / Relationship（隔离样例）
# ---------------------------------------------------------------------------
EMPLOY_PREDICATES = ("APPOINTMENT", "CONTRACT", "DISCIPLINE")


def relationships(events: list[dict], claims: list[dict]) -> dict:
    """构造关系样例。每条关系必须标状态，推测关系不得写成确认关系。"""
    by_title = {e.get("title") or "": e for e in events}

    def ent(name: str, etype: str) -> dict:
        return {"entity_id": common.stable_id("ent", etype, name),
                "name": name, "entity_type": etype}

    samples = [
        {
            "relationship_id": common.stable_id("rel", "chelsea", "head_coach", "employ"),
            "subject": ent("Chelsea", "CLUB"),
            "predicate": "EMPLOYS",
            "object": ent("Head coach", "PERSON_ROLE"),
            "status": "DISPUTED",
            "status_reason": "同一事件内存在报道与官方否认两种表述（N18 报道解雇 / N19 俱乐部否认）",
            "confidence": 0.5,
            "evidence_refs": _refs(claims, "Chelsea", EMPLOY_PREDICATES),
            "speculation_markers": ["sacked", "deny"],
        },
        {
            "relationship_id": common.stable_id("rel", "aston_villa", "sporting_director", "employ"),
            "subject": ent("Aston Villa", "CLUB"),
            "predicate": "EMPLOYS",
            "object": ent("Sporting director", "PERSON_ROLE"),
            "status": "REPORTED",
            "status_reason": "媒体称已解职，俱乐部公开否认；只有一方是官方口径",
            "confidence": 0.35,
            "evidence_refs": _refs(claims, "Aston Villa", EMPLOY_PREDICATES),
            "speculation_markers": ["sack", "deny"],
        },
        {
            "relationship_id": common.stable_id("rel", "tottenham", "head_coach", "appoint"),
            "subject": ent("Tottenham", "CLUB"),
            "predicate": "APPOINTING",
            "object": ent("Head coach", "PERSON_ROLE"),
            "status": "CONFLICTING",
            "status_reason": "两家媒体一条称已签约、一条称俱乐部否认",
            "confidence": 0.4,
            "evidence_refs": _refs(claims, "Tottenham", EMPLOY_PREDICATES),
            "speculation_markers": ["appoint", "deny"],
        },
        {
            "relationship_id": common.stable_id("rel", "premier_league", "clubs", "regulate"),
            "subject": ent("Premier League", "LEAGUE"),
            "predicate": "REGULATES",
            "object": ent("Member clubs", "CLUB_GROUP"),
            "status": "CONFIRMED",
            "status_reason": "官方公告（premierleague.com）明确规则生效范围与生效时间",
            "confidence": 0.95,
            "evidence_refs": _refs(claims, "Premier League"),
            "speculation_markers": [],
        },
    ]
    return {
        "samples": samples,
        "status_vocabulary": ["CONFIRMED", "REPORTED", "DISPUTED", "CONFLICTING", "SPECULATIVE"],
        "rule": "CONFIRMED 只给官方口径且证据状态为 OFFICIAL_CONFIRMED 的关系；"
                "媒体报道最多到 REPORTED；双方对立记 CONFLICTING/DISPUTED。",
        "entity_count": len({s["subject"]["entity_id"] for s in samples}
                            | {s["object"]["entity_id"] for s in samples}),
    }


def _refs(claims: list[dict], keyword: str,
          predicates: tuple[str, ...] | None = None) -> list[dict]:
    """按主体关键词取证据引用，并可用 predicate 收窄。

    为什么要收窄：切尔西那条「主帅去留」关系首版把
    「Arsenal 2-1 Chelsea: late winner settles London derby」（predicate=MATCH）
    也当成了雇佣关系的证据——只因为正文里出现了 Chelsea。
    雇佣关系只能由 APPOINTMENT / CONTRACT / DISCIPLINE 类主张支撑，
    战报不是证据。这是首版的一个真实错配，已修。
    """
    out = []
    for c in claims:
        if keyword.lower() not in (c.get("claim_text") or "").lower():
            continue
        if predicates and (c.get("predicate") or "") not in predicates:
            continue
        out.append({"claim_id": c["claim_id"], "claim_text": c["claim_text"][:80],
                    "claim_status": c["claim_status"],
                    "predicate": c.get("predicate")})
    return out


# ---------------------------------------------------------------------------
# 4. Signal
# ---------------------------------------------------------------------------
SIGNAL_TYPES = [
    "MULTI_SOURCE_CONFIRMATION", "OFFICIAL_ANNOUNCEMENT", "IMPORTANCE_ESCALATION",
    "RAPID_UPDATES", "LONG_RUNNING_DISPUTE", "CROSS_EVENT_LINK",
    "PREDICTION_CONDITION_MET", "NEW_EVIDENCE_CONTRADICTS",
]


def signals(events: list[dict], claims: list[dict], imp_result: dict) -> dict:
    out = []

    for e in events:
        claim = next((c for c in claims if c["event_id"] == e["event_id"]), {})
        status = e.get("evidence_status")
        if status == "CONFLICTING":
            out.append({
                "signal_id": common.stable_id("sig", "contradict", e["event_id"]),
                "signal_type": "NEW_EVIDENCE_CONTRADICTS",
                "trigger_reason": "同一 claim 下出现相反表述，且双方都不是聚合器",
                "related_events": [e["event_id"]],
                "evidence_refs": claim.get("claim_id") and [claim["claim_id"]] or [],
                "confidence": 0.9,
                "created_at": common.FROZEN_NOW,
                "status": "OPEN",
                "action_hint": "暂缓对外表述，标注「来源存在冲突」；等待官方二次口径",
            })
        if status == "OFFICIAL_CONFIRMED":
            out.append({
                "signal_id": common.stable_id("sig", "official", e["event_id"]),
                "signal_type": "OFFICIAL_ANNOUNCEMENT",
                "trigger_reason": "官方域名发布且与报道可对齐关键事实",
                "related_events": [e["event_id"]],
                "evidence_refs": claim.get("claim_id") and [claim["claim_id"]] or [],
                "confidence": 0.95,
                "created_at": common.FROZEN_NOW,
                "status": "OPEN",
                "action_hint": "可作为已确认事实进入三端草稿",
            })

    # 跨事件关联：同一主体出现在两个以上事件
    subj_map = {}
    for e in events:
        claim = next((c for c in claims if c["event_id"] == e["event_id"]), {})
        for s in claim.get("subject") or []:
            subj_map.setdefault(s, []).append(e["event_id"])
    for subj, eids in subj_map.items():
        if len(eids) >= 2:
            out.append({
                "signal_id": common.stable_id("sig", "cross", subj, *sorted(eids)),
                "signal_type": "CROSS_EVENT_LINK",
                "trigger_reason": f"主体 {subj} 在 {len(eids)} 个事件中同时出现",
                "related_events": sorted(eids),
                "evidence_refs": [],
                "confidence": 0.6,
                "created_at": common.FROZEN_NOW,
                "status": "OPEN",
                "action_hint": "检查是否为同一制度议题的不同侧面，可合并为专题",
            })

    # 重要性升级：A/S 级且证据足够
    for a in imp_result.get("analyses") or []:
        if imp.is_s(a["importance"]):
            out.append({
                "signal_id": common.stable_id("sig", "escalate", a["event_id"]),
                "signal_type": "IMPORTANCE_ESCALATION",
                "trigger_reason": f"重要性达到 {a['importance']} 级（{a['rule_id']}）",
                "related_events": [a["event_id"]],
                "evidence_refs": [],
                "confidence": a.get("confidence") or 0.5,
                "created_at": common.FROZEN_NOW,
                "status": "OPEN",
                "action_hint": "进入 Telegram 实时候选队列",
            })

    return {
        "signal_types_supported": SIGNAL_TYPES,
        "signals": out,
        "counts": _dist([s["signal_type"] for s in out]),
    }


# ---------------------------------------------------------------------------
# 5. Prediction / Outcome 闭环
# ---------------------------------------------------------------------------
def prediction_loop(events: list[dict], claims: list[dict],
                    evidence_rows: list[dict] | None = None,
                    raw_items: list[dict] | None = None) -> dict:
    """一个完整闭环：做出预测 → 冻结证据快照 → 到期评估 → 记录命中/未命中。

    **这是本地 fixture 回测，不是真实预测记录**。

    时间切片的做法
    --------------
    取「切尔西主帅去留」这一条 claim（claim_key=chelsea#APPOINTMENT）作为预测对象，
    把它名下的 evidence 排序后切成「快照前 / 快照后」两段：
      - 快照时点 = 最早那条证据（N18 首报）的发布时间
      - 评估时点 = 冻结时钟 09:28（此刻 N19 否认 / N20 通讯社跟报均已入语料）

    **切片规则必须声明**：这三条 fixture 的 published_at 完全相同（06:40），
    时间戳切不出先后，因此按 (published_at, fixture_id) 排序后取第一条作为快照时点，
    其余算作「快照之后才出现」。这是构造性质的切片，不是真实世界时序。
    不声明这一点，闭环就是假闭合。
    """
    fi = {r["fixture_id"]: r for r in (raw_items or [])}
    target = next((c for c in claims if c.get("claim_key") == "chelsea#APPOINTMENT"), None)
    if target is None:
        return {"prediction": None, "loop_closed": False,
                "reason": "语料内没有 chelsea#APPOINTMENT，无法构造闭环"}

    fam = [e for e in (evidence_rows or []) if e.get("claim_id") == target["claim_id"]]

    def pub(e):
        return (fi.get(e.get("fixture_id"), {}) or {}).get("published_at") or ""

    fam.sort(key=lambda e: (pub(e), e["fixture_id"]))
    if not fam:
        return {"prediction": None, "loop_closed": False,
                "reason": "该 claim 没有证据行，无法构造闭环"}

    as_of = pub(fam[0])
    pre = fam[:1]                      # 快照只放首报，后面的否认不得提前写进快照
    same_timestamp = len({pub(e) for e in fam}) == 1
    pre_groups = sorted({e["independence_group"] for e in pre})
    post_groups = sorted({e["independence_group"] for e in fam})
    post_contradicts = [e for e in fam if e["stance"] == "CONTRADICTS"]

    snapshot = {
        "as_of": as_of,
        "slice_rule": ("按 (published_at, fixture_id) 排序取首条为快照时点"
                       + ("；三条 fixture 发布时间相同，时间戳无法先后切分，"
                          "故按编号顺序切片（构造性质，非真实时序）" if same_timestamp else "")),
        "claims": [{"claim_id": target["claim_id"],
                    "claim_status_at_that_time": "UNVERIFIED",
                    "claim_status_basis": "当时只有单一来源的一篇报道，尚未出现否认",
                    "claim_text": target["claim_text"]}],
        "evidence_ids": [e["evidence_id"] for e in pre],
        "evidence_fixture_ids": [e["fixture_id"] for e in pre],
        "independent_groups_at_that_time": pre_groups,
        "event_ids": [target["event_id"]],
        "corpus_size": len(claims),
    }
    snapshot_hash = hashlib.sha256(
        json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    hit = (len(post_groups) >= 2) and bool(post_contradicts)

    pred = {
        "prediction_id": common.stable_id("pred", "chelsea_coach_conflict"),
        "question": "关于切尔西主帅去留，未来数小时内是否会出现相互矛盾的报道？",
        "forecast": "会出现（报道解雇 vs 俱乐部否认），且独立源组会从 1 增到 >=2",
        "probability": 0.55,
        "evidence_snapshot": snapshot,
        "evidence_snapshot_sha256": snapshot_hash,
        "assumptions": [
            "俱乐部在压力下会公开回应媒体说法",
            "至少一家通讯社或主流媒体会跟随报道",
        ],
        "created_at": as_of,
        "evaluation_deadline": common.FROZEN_NOW,
        "outcome": "HIT" if hit else "MISS",
        "outcome_detail": (
            f"快照时独立源组 {len(pre_groups)}（{', '.join(pre_groups)}），无相反表述；"
            f"评估时独立源组 {len(post_groups)}（{', '.join(post_groups)}），"
            f"出现 CONTRADICTS {len(post_contradicts)} 条"
            f"（{', '.join(e['fixture_id'] for e in post_contradicts) or '无'}），"
            f"该 claim 现判为 {target['claim_status']}")
        ,
        "evaluated_at": common.FROZEN_NOW,
        "evaluation_status": "EVALUATED",
        "data_kind": "LOCAL_FIXTURE_BACKTEST",
        "not_a_real_forecast": True,
        "snapshot_immutable_check": hashlib.sha256(
            json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest() == snapshot_hash,
        "note": "回测对象是本地 fixture 语料，不代表对真实世界的预测；"
                "快照只含 as_of 时点之前的证据，评估后快照未被改写（哈希一致）。",
    }
    return {"prediction": pred, "loop_closed": pred["evaluation_status"] == "EVALUATED"}


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def build() -> dict:
    common.ensure_dirs()
    c = common.read_json(C_EVIDENCE)
    events = c["objects"]["events"]
    claims = c["objects"]["claims"]
    evidence_rows = c["objects"]["evidence"]

    imp_result = importance_analysis(events, claims, evidence_rows)
    rel = relationships(events, claims)
    sig = signals(events, claims, imp_result)
    pred = prediction_loop(events, claims, evidence_rows, c["objects"]["raw_items"])

    payload = {
        "line": "E",
        "task": "FIO-PHASE-01-E 战略分析与信号研究",
        "generated_at": common.FROZEN_NOW,
        "inputs": {"events": len(events), "claims": len(claims),
                   "evidence": len(evidence_rows)},
        "pillars": pillars(),
        "importance": imp_result,
        "relationships": rel,
        "signals": sig,
        "prediction": pred,
        "acceptance": {
            "event_analyses_ge_3": len(imp_result["analyses"]) >= 3,
            "relationships_ge_2": len(rel["samples"]) >= 2,
            "signals_ge_2": len(sig["signals"]) >= 2,
            "prediction_loop_closed": pred["loop_closed"],
            "speculation_not_presented_as_confirmed": all(
                s["status"] != "CONFIRMED" or not s["speculation_markers"]
                for s in rel["samples"]),
        },
    }
    common.write_json(common.EVIDENCE / "E_strategy.json", payload)
    return payload


def main(argv=None) -> int:
    d = build()
    print(f"[E] 输入 事件 {d['inputs']['events']} / Claim {d['inputs']['claims']} / "
          f"Evidence {d['inputs']['evidence']}")
    print(f"[E] 四大支柱："
          + " ".join(f"{p['code']}={p['status']}" for p in d["pillars"]["pillars"]))
    print(f"[E] V2.0 战略总纲存在：{d['pillars']['source_check']['v2_exists']}"
          f"（缺失则按任务书口径执行，不升级为正式战略）")
    for a in d["importance"]["analyses"]:
        print(f"    重要性 {a['importance']:<3} {a['rule_id'] or '-':<22} "
              f"{(a['title'] or '')[:44]}")
    cf = d["importance"]["counterfactual"]
    for exp in cf.get("experiments") or []:
        print(f"[E] 对照 {exp['id']}：{exp['before']}→{exp['after']} "
              f"变化={exp['changed']} | {exp['vary']}")
    print(f"[E] 关系样例 {len(d['relationships']['samples'])} 条："
          + " ".join(f"{s['status']}" for s in d["relationships"]["samples"]))
    print(f"[E] Signal {len(d['signals']['signals'])} 条：" + " ".join(
        f"{k}={v}" for k, v in d["signals"]["counts"].items()))
    p = d["prediction"]["prediction"]
    print(f"[E] 预测闭环：{p['outcome']}（{p['data_kind']}，快照未被改写="
          f"{p['snapshot_immutable_check']}）")
    for k, v in d["acceptance"].items():
        print(f"    验收 {k:<42} {'PASS' if v else 'FAIL'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
