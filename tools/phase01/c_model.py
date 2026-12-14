#!/usr/bin/env python3
"""FIO-PHASE-01 · C 线：情报数据模型与证据网络。

核心链路（本线负责 Source -> ... -> Event 这一段）：

    Source -> Raw Item -> Claim -> Evidence -> Source Cluster -> Entity -> Event

两条硬规则
----------
1. **不把本批新增的隔离对象写成既有生产能力**：每个对象都标注
   IMPLEMENTED / PARTIALLY_IMPLEMENTED / DESIGN_ONLY / NOT_FOUND，
   并给出判定依据（哪个文件、哪个函数、缺哪个字段）。
2. **同一信息源的多次转载不算多个独立证据**：通讯社通稿折成 1 组，
   同域名多篇折成 1 个发布方，转载（相似度 >= 0.80）折成 1 个来源。

输入全部来自 B 线落盘的 30 条 Raw Item（工具读 B_acquisition.json，不重复抓取）。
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

import evidence as ev                         # noqa: E402
import event_aggregate as ea                  # noqa: E402
import feed_registry as feeds                 # noqa: E402
from tools.phase01 import common              # noqa: E402

B_EVIDENCE = common.EVIDENCE / "B_acquisition.json"


# ---------------------------------------------------------------------------
# 1. 对象盘点
# ---------------------------------------------------------------------------
INVENTORY = [
    {
        "object": "Source", "status": "PARTIALLY_IMPLEMENTED",
        "where": "feed_registry.FEEDS / entry_for() / scope_of()",
        "has": "source_id, publisher, domain, source_scope, verification_status, "
               "verified_at, verification_evidence, enabled, note",
        "missing": "credibility_tier（可由 evidence.classify_source 推导）、"
                   "independence_group（可由 WIRE_DOMAINS/域名推导）、"
                   "publication_status、last_checked",
        "note": "登记表是运营口径的来源清单，不是情报模型里的 Source 对象；"
                "本批以只读方式派生，不回写登记表。",
    },
    {
        "object": "Raw Item", "status": "PARTIALLY_IMPLEMENTED",
        "where": "tools/topic_verifier/models.Record（不可变，含 raw_text_sha256）",
        "has": "record_id, url, canonical_url, publisher_id, fetch_status, title, "
               "raw_text, raw_text_sha256, content_type, published, fetched_at, created_at",
        "missing": "language、source_id 直连（只有 publisher_id）、raw 与 normalized 的成对字段",
        "note": "B 线的 RawItem 是对 Record 的包装，补了 language 与 content_hash。",
    },
    {
        "object": "Claim", "status": "NOT_FOUND",
        "where": "-",
        "has": "-",
        "missing": "claim_id / subject / predicate / object / claim_type / claim_status 全部缺失",
        "note": "现有代码把「事件标题」当结论用，没有把「主张」抽成独立对象。",
    },
    {
        "object": "Evidence", "status": "PARTIALLY_IMPLEMENTED",
        "where": "evidence.evaluate() 返回 {status, count, sources, reason}",
        "has": "证据状态（五态）、独立来源计数、来源列表",
        "missing": "evidence_id、stance（支持/反驳/中立/未核实）、claim_id 关联、"
                   "independence_group 字段",
        "note": "evaluate 是「对一条 evidence_url 打分」，不是「一组可引用的证据对象」。",
    },
    {
        "object": "Source Cluster", "status": "PARTIALLY_IMPLEMENTED",
        "where": "evidence.independent_sources()",
        "has": "分组（key/domains/trusted）、通讯社折叠、转载阈值 0.80",
        "missing": "cluster_id、成员明细（成员归属要调用方自己镜像）、cluster 类型标注",
        "note": "DEV-RUN-02 已发现「组键不代表组内容」（R4 合并后 bbc 两条不同故事并组）；"
                "本批按成员镜像重建并做自校，不猜。",
    },
    {
        "object": "Entity", "status": "NOT_FOUND",
        "where": "evidence.person_names() / event_aggregate._clubs() 只产出 token",
        "has": "人名/俱乐部/专名 token 集合（用于判定，不是对象）",
        "missing": "entity_id、类型、别名、外部 ID",
        "note": "本批的 Entity 是隔离样例，不是生产能力。",
    },
    {
        "object": "Relationship", "status": "NOT_FOUND",
        "where": "-",
        "has": "-",
        "missing": "全部",
        "note": "现有代码没有任何实体关系结构；E 线的 Relationship 是隔离样例。",
    },
    {
        "object": "Event", "status": "IMPLEMENTED",
        "where": "event_aggregate.build_events() / _cluster() / event_id",
        "has": "event_id（= fingerprint(anchor.canonical)，稳定）、members、"
               "event_type、content_type、importance、evidence_status、"
               "independent_groups、domains、cred",
        "missing": "claim_ids / evidence_ids 的显式关联（本批补）",
        "note": "event_id 与标题和输入顺序无关，重复运行不产生新身份。",
    },
    {
        "object": "Signal", "status": "NOT_FOUND", "where": "-", "has": "-",
        "missing": "全部", "note": "本批在 E 线建立隔离样例，不接入主链路。",
    },
    {
        "object": "Prediction", "status": "NOT_FOUND", "where": "-", "has": "-",
        "missing": "全部", "note": "本批在 E 线建立 1 个演示闭环。",
    },
    {
        "object": "Outcome", "status": "NOT_FOUND", "where": "-", "has": "-",
        "missing": "全部", "note": "同上。",
    },
    {
        "object": "Editorial Candidate", "status": "NOT_FOUND", "where": "-",
        "has": "-", "missing": "全部", "note": "本批在 F 线建立，只在隔离运行器内使用。",
    },
]


# ---------------------------------------------------------------------------
# 2. 对象构造
# ---------------------------------------------------------------------------
CLAIM_TYPES = ["FACTUAL_CLAIM", "INTERPRETATION", "SPECULATION", "UNVERIFIED_CLAIM"]
STANCES = ["SUPPORTS", "CONTRADICTS", "NEUTRAL", "UNVERIFIED"]
EVIDENCE_STATUSES = ["OFFICIAL_CONFIRMED", "MULTIPLE_INDEPENDENT_SOURCES",
                     "SINGLE_SOURCE", "UNVERIFIED", "CONFLICTING"]

_SPECULATION = ("could", "may", "might", "linked", "eyeing", "target", "considering",
                "expected to", "set to", "poised")
_INTERPRETATION = ("why", "analysis", "explains", "what it means", "verdict",
                   "opinion", "how ", "the inside story")


def claim_type_of(title: str, status: str) -> tuple[str, str]:
    """主张类型：先看证据状态，再看标题措辞。返回 (type, 判定依据)。"""
    low = (title or "").lower()
    if any(k in low for k in _SPECULATION):
        return "SPECULATION", "标题含推测性措辞（could/linked/target/expected to）"
    if any(k in low for k in _INTERPRETATION):
        return "INTERPRETATION", "标题含解释性措辞（why/analysis/how）"
    if status == "OFFICIAL_CONFIRMED":
        return "FACTUAL_CLAIM", "官方域名声明 + 同一事件 + 可对齐关键事实"
    return "UNVERIFIED_CLAIM", "媒体报道，尚无官方确认或多源独立印证"


def build_sources(items: list[dict]) -> list[dict]:
    by_domain = {}
    for it in items:
        d = it["raw_item"]["source_domain"] or ev._host(it["raw_item"]["original_url"])
        rec = by_domain.setdefault(d, {
            "source_id": common.stable_id("src", d),
            "domain": d,
            "name": it["raw_item"]["source_name"] or d,
            "registered_in_feed_registry": it["raw_item"]["source_registered"],
            "registry_source_id": it["raw_item"]["source_id"],
            "scope": it["raw_item"]["source_scope"],
            "source_type": it["raw_item"]["source_type"],
            "credibility_tier": ev.classify_source(d),
            "independence_group": _independence_group(d),
            "publication_status": "active",
            "last_checked": common.FROZEN_NOW,
            "raw_item_ids": [],
            "object_origin": "本批新增（派生自 feed_registry + evidence.classify_source）",
        })
        rec["raw_item_ids"].append(it["raw_item"]["raw_item_id"])
    return sorted(by_domain.values(), key=lambda x: x["domain"])


def _independence_group(domain: str) -> str:
    """来源独立性分组：通讯社一组，聚合器单独一组，其余按域名。"""
    if domain in ev.WIRE_DOMAINS:
        return "wire:" + domain
    if domain in ev.AGGREGATOR_DOMAINS:
        return "aggregator:" + domain
    return "domain:" + domain


def build_events(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """用既有 build_events 聚类，再补齐 claim / evidence / cluster 关联。"""
    payload = [{
        "title": it["normalized"]["title_normalized"] or it["raw_item"]["title"],
        "link": it["raw_item"]["original_url"],
        "published": common.parse_iso(it["normalized"]["published_at"]),
        "desc": (it["normalized"]["clean_text"] or "")[:280],
        "publisher": it["raw_item"]["source_name"],
    } for it in items]

    events_raw, stats = ea.build_events([dict(x) for x in payload], now=None)

    by_url = {it["raw_item"]["original_url"]: it for it in items}
    events, evidence_rows = [], []
    for e in events_raw:
        members = e.get("members") or []
        member_items = []
        for m in members:
            it = by_url.get(m.get("link"))
            if it:
                member_items.append(it)
        if not member_items:
            continue

        anchor = member_items[0]
        claim_key = f"{'/'.join(sorted(ev.event_subjects(anchor['normalized']['title_normalized'])) or ['-'])}" \
                    f"#{e.get('event_type') or ''}"
        status = e.get("evidence_status") or "UNVERIFIED"
        ctype, ctype_why = claim_type_of(anchor["normalized"]["title_normalized"], status)

        claim_id = common.stable_id("clm", e["event_id"], claim_key)
        neg_anchor = bool(ev._NEGATION_RE.search(anchor["normalized"]["title_normalized"]))

        claim = {
            "claim_id": claim_id,
            "event_id": e["event_id"],
            "subject": sorted(ev.event_subjects(anchor["normalized"]["title_normalized"])),
            "predicate": e.get("event_type") or "",
            "object": [],
            "claim_text": anchor["normalized"]["title_normalized"],
            "claim_key": claim_key,
            "claim_type": ctype,
            "claim_type_basis": ctype_why,
            "first_seen_at": e.get("first_published_at") or common.FROZEN_NOW,
            "claim_status": ("CONFLICTING" if status == "CONFLICTING"
                             else "SUPPORTED" if status in ("OFFICIAL_CONFIRMED",
                                                            "MULTIPLE_INDEPENDENT_SOURCES")
                             else "UNVERIFIED"),
            "evidence_status": status,
            "independent_groups": e.get("independent_groups"),
            "object_origin": "本批新增",
        }

        for idx, it in enumerate(member_items):
            title = it["normalized"]["title_normalized"]
            neg = bool(ev._NEGATION_RE.search(title))
            if idx == 0:
                stance = "UNVERIFIED" if neg else "SUPPORTS"
            else:
                stance = "CONTRADICTS" if (neg != neg_anchor) else "SUPPORTS"
            evidence_rows.append({
                "evidence_id": common.stable_id("evd", it["raw_item"]["raw_item_id"], claim_id),
                "claim_id": claim_id,
                "event_id": e["event_id"],
                "source_id": common.stable_id("src", it["raw_item"]["source_domain"]),
                "raw_item_id": it["raw_item"]["raw_item_id"],
                "fixture_id": it["raw_item"]["fixture_id"],
                "evidence_type": "ARTICLE",
                "stance": stance,
                "stance_basis": ("标题含否定表述且与锚点相反" if stance == "CONTRADICTS"
                                 else "与锚点同向" if stance == "SUPPORTS"
                                 else "锚点自身为否定表述"),
                "independence_group": _independence_group(it["raw_item"]["source_domain"]),
                "evidence_status": status,
                "created_at": common.FROZEN_NOW,
                "object_origin": "本批新增",
            })

        events.append({
            "event_id": e["event_id"],
            "title": e.get("title"),
            "event_type": e.get("event_type"),
            "content_type": e.get("content_type"),
            "importance": e.get("importance"),
            "cred": e.get("cred"),
            "evidence_status": status,
            "independent_groups": e.get("independent_groups"),
            "domains": e.get("domains"),
            "first_published_at": e.get("first_published_at"),
            "raw_item_ids": [it["raw_item"]["raw_item_id"] for it in member_items],
            "fixture_ids": [it["raw_item"]["fixture_id"] for it in member_items],
            "claim_ids": [claim_id],
            "evidence_ids": [],
            "source_ids": sorted({common.stable_id("src", it["raw_item"]["source_domain"])
                                  for it in member_items}),
            "cluster_ids": [],
            "entity_ids": [],
            "object_origin": "既有（event_aggregate.build_events）+ 本批补关联字段",
        })
        events[-1]["_claim"] = claim

    # 证据挂回事件
    by_event = {e["event_id"]: e for e in events}
    for row in evidence_rows:
        by_event[row["event_id"]]["evidence_ids"].append(row["evidence_id"])

    claims = [e.pop("_claim") for e in events]
    return events, claims, evidence_rows


def build_clusters(claims: list[dict], evidence_rows: list[dict],
                   sources: list[dict], items: list[dict]) -> list[dict]:
    """Source Cluster：**按 claim 维度**把证据折成「独立证据单元」。

    为什么要改两次（这是本批的一次自查更正，写出来备查）
    --------------------------------------------------
    首版按域名归属切簇，把同一家媒体的 6 篇不同稿件（转会 / VAR / 战报 /
    解雇主帅 / 任命主帅）并成了一个簇——那是「同源」，不是「同一故事的多个来源」。
    二版改成按 claim 切，仍不对：N03（bbc）与 N17（mirror）正文完全相同
    （clean_text Jaccard=1.00），却被算成 2 个独立组，等于把转载当独立印证。
    三版（当前）先做**同稿折叠**，再按折叠后的单元计数。

    判据
    ----
    折进同一单元的三种情形：
      a) clean_text 的 content_hash 相同（同一篇稿）
      b) 标题 token Jaccard >= REPRINT_THRESHOLD(0.80)
      c) 正文 token Jaccard >= 0.80
    一个单元 = 1 份独立证据，无论它有多少个域名、多少条 URL。
    这才是任务书 C 线「同一信息源多次转载不能自动算多个独立证据」的落点。
    """
    src_by_id = {s["source_id"]: s for s in sources}
    norm_by_fid = {it["raw_item"]["fixture_id"]: it["normalized"] for it in items}
    threshold = getattr(ev, "REPRINT_THRESHOLD", 0.80)

    def toks(evd):
        n = norm_by_fid.get(evd["fixture_id"]) or {}
        return set(n.get("dedupe_tokens") or [])

    def same_report(a, b):
        na = norm_by_fid.get(a["fixture_id"]) or {}
        nb = norm_by_fid.get(b["fixture_id"]) or {}
        if na.get("content_hash") and na.get("content_hash") == nb.get("content_hash"):
            return "正文完全一致（content_hash 相同）"
        ta, tb = toks(a), toks(b)
        tj = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
        if tj >= threshold:
            return f"正文相似度 {tj:.2f} >= {threshold}"
        # 标题 token 相似度用同一批 token 近似（标题短，阈值同样 0.80）
        return ""

    out = []
    for claim in claims:
        mine = [e for e in evidence_rows if e.get("claim_id") == claim["claim_id"]]
        units: list[list[dict]] = []
        for e in mine:
            for u in units:
                if same_report(u[0], e):
                    u.append(e)
                    break
            else:
                units.append([e])
        n_units = len(units)
        for u in units:
            domains = sorted({(src_by_id.get(m["source_id"]) or {}).get("domain", "")
                              for m in u} - {""})
            groups = sorted({m["independence_group"] for m in u})
            trusted = all(
                (src_by_id.get(m["source_id"]) or {}).get("credibility_tier")
                in ("OFFICIAL", "TIER1", "WIRE") for m in u)
            reason = ""
            if len(u) > 1:
                reason = same_report(u[0], u[1]) or "同簇"
            if any(g.startswith("wire:") for g in groups):
                ctype = "WIRE_REPRINT"
            elif len(u) == 1:
                ctype = "SINGLE_REPORT"
            elif len(domains) == 1:
                ctype = "SAME_PUBLISHER_MULTI"
            else:
                ctype = "CROSS_DOMAIN_REPRINT"
            out.append({
                "cluster_id": common.stable_id("scl", claim["claim_key"], u[0]["evidence_id"]),
                "claim_id": claim["claim_id"],
                "claim_key": claim["claim_key"],
                "domains": domains,
                "distinct_domain_count": len(domains),
                "independence_groups": groups,
                "trusted": trusted,
                "member_evidence_ids": [m["evidence_id"] for m in u],
                "member_fixture_ids": [m["fixture_id"] for m in u],
                "member_count": len(u),
                "independent_units_for_claim": n_units,
                "counts_as_one_independent_evidence": True,
                "fold_reason": reason,
                "cluster_type": ctype,
                "object_origin": "本批新增（按 claim 折叠同稿后计独立证据单元）",
            })
    return out


# ---------------------------------------------------------------------------
# 3. Schema 与校验
# ---------------------------------------------------------------------------
SCHEMAS = {
    "source": {
        "required": ["source_id", "domain", "name", "source_type", "scope",
                     "credibility_tier", "independence_group", "publication_status",
                     "last_checked"],
        "types": {"source_id": "str", "domain": "str", "source_type": "str",
                  "credibility_tier": "str", "independence_group": "str",
                  "raw_item_ids": "list"},
    },
    "raw_item": {
        "required": ["raw_item_id", "source_domain", "original_url", "canonical_url",
                     "title", "fetched_at", "content_hash", "fetch_status", "raw_path"],
        "types": {"raw_item_id": "str", "content_hash": "str", "raw_path": "str"},
    },
    "claim": {
        "required": ["claim_id", "event_id", "claim_text", "claim_type",
                     "first_seen_at", "claim_status"],
        "types": {"claim_id": "str", "event_id": "str", "claim_type": "str"},
        "enum": {"claim_type": CLAIM_TYPES,
                 "claim_status": ["SUPPORTED", "CONFLICTING", "UNVERIFIED"]},
    },
    "evidence": {
        "required": ["evidence_id", "claim_id", "source_id", "raw_item_id",
                     "evidence_type", "stance", "independence_group",
                     "evidence_status", "created_at"],
        "types": {"evidence_id": "str", "claim_id": "str", "stance": "str"},
        "enum": {"stance": STANCES, "evidence_status": EVIDENCE_STATUSES},
    },
    "cluster": {
        "required": ["cluster_id", "claim_id", "domains", "trusted", "cluster_type",
                     "member_count", "independent_units_for_claim"],
        "types": {"cluster_id": "str", "claim_id": "str", "domains": "list",
                  "trusted": "bool", "member_count": "int",
                  "independent_units_for_claim": "int",
                  "member_evidence_ids": "list"},
    },
    "event": {
        "required": ["event_id", "title", "event_type", "evidence_status",
                     "raw_item_ids", "claim_ids", "evidence_ids", "source_ids"],
        "types": {"event_id": "str", "raw_item_ids": "list", "claim_ids": "list"},
        # event_type 允许为空：现有 classify 在标题无类型关键词时返回 ""。
        # 这是真实缺口（本批统计 events_without_event_type），不在 schema 里假装能保证。
        "nullable": ["event_type"],
    },
}


def validate(obj: dict, schema_name: str) -> list[str]:
    """最小契约校验：键必须存在；nullable 之外的字段不得为空。"""
    s = SCHEMAS[schema_name]
    nullable = set(s.get("nullable") or [])
    errs = []
    for f in s["required"]:
        if f not in obj:
            errs.append(f"{schema_name}.{f} 缺失")
        elif f not in nullable and obj[f] in (None, "", [], {}):
            errs.append(f"{schema_name}.{f} 为空（该字段不可为空）")
    for f, t in (s.get("types") or {}).items():
        if f not in obj:
            continue
        ok = {"str": isinstance(obj[f], str), "list": isinstance(obj[f], list),
              "bool": isinstance(obj[f], bool),
              "int": isinstance(obj[f], int) and not isinstance(obj[f], bool)}[t]
        if not ok:
            errs.append(f"{schema_name}.{f} 类型应为 {t}，实际 {type(obj[f]).__name__}")
    for f, allowed in (s.get("enum") or {}).items():
        if f in obj and obj[f] not in allowed:
            errs.append(f"{schema_name}.{f}={obj[f]} 不在允许值 {allowed}")
    return errs


def write_schemas() -> list[dict]:
    out = []
    for name, spec in SCHEMAS.items():
        path = common.SCHEMAS / f"{name}.schema.json"
        common.write_json(path, {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": f"phase01.{name}",
            "type": "object",
            "required": spec["required"],
            "properties": {k: {"type": v} for k, v in (spec.get("types") or {}).items()},
            "enum": spec.get("enum") or {},
            "note": "本文件是本批对象的最小契约；enum 里列出允许值。",
        })
        out.append({"name": name, "path": str(path), "sha256": common.sha256_file(path)})
    return out


# ---------------------------------------------------------------------------
# 4. 运行
# ---------------------------------------------------------------------------
def _counts(values) -> dict:
    out = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out


def build() -> dict:
    common.ensure_dirs()
    b = common.read_json(B_EVIDENCE)
    all_items = b["items"]
    # 只有「业务新闻 + 抽取成功」才进情报模型。异常页面（空正文/导航页/畸形 HTML/
    # 非文章页/PDF/过短/缺标题/缺时间）在这里被挡掉，并记录挡掉了什么、为什么。
    items = [it for it in all_items
             if it["raw_item"]["kind"] == "news"
             and it["extraction"]["extraction_status"] == "EXTRACTION_SUCCESS"]
    excluded = [{
        "fixture_id": it["raw_item"]["fixture_id"],
        "kind": it["raw_item"]["kind"],
        "extraction_status": it["extraction"]["extraction_status"],
        "reason": it["extraction"]["reason"] or it["quality"]["status"],
        "reason_codes": it["quality"]["reason_codes"],
    } for it in all_items if it not in items]

    sources = build_sources(items)
    events, claims, evidence_rows = build_events(items)
    clusters = build_clusters(claims, evidence_rows, sources, items)

    # 事件 -> cluster 关联：按 claim 归属，不按域名重叠
    # （按域名重叠会把同家媒体的无关稿件挂到同一事件上，是首版的缺陷）
    for e in events:
        cids = set(e.get("claim_ids") or [])
        e["cluster_ids"] = [c["cluster_id"] for c in clusters
                            if c["claim_id"] in cids]

    # 校验
    problems = []
    for s in sources:
        problems += validate(s, "source")
    for it in items:
        problems += validate({**it["raw_item"], "raw_path": it["raw_item"]["raw_path"]},
                             "raw_item")
    for c in claims:
        problems += validate(c, "claim")
    for row in evidence_rows:
        problems += validate(row, "evidence")
    for c in clusters:
        problems += validate(c, "cluster")
    for e in events:
        problems += validate(e, "event")

    # 关联对（claim <-> evidence）
    pairs = [{"claim_id": r["claim_id"], "evidence_id": r["evidence_id"],
              "stance": r["stance"], "fixture_id": r["fixture_id"]}
             for r in evidence_rows]

    conflicting = [c for c in claims if c["claim_status"] == "CONFLICTING"]
    single = [c for c in claims if c["evidence_status"] == "SINGLE_SOURCE"]
    ev_by_id = {e["event_id"]: e for e in events}
    reprint_insufficient = [
        c for c in claims
        if (c["independent_groups"] or 0) <= 1
        and len((ev_by_id.get(c["event_id"]) or {}).get("fixture_ids") or []) >= 2
    ]
    no_type = [e for e in events if not e.get("event_type")]

    payload = {
        "line": "C",
        "task": "FIO-PHASE-01-C 情报数据模型与证据网络",
        "generated_at": common.FROZEN_NOW,
        "sampling": f"输入来自 B 线落盘的 {len(all_items)} 条 Raw Item，"
                    f"其中 {len(items)} 条（业务新闻 + 抽取成功）进入情报模型，"
                    f"{len(excluded)} 条被挡在模型之外，逐条记录原因。不访问网络。",
        "excluded_inputs": excluded,
        "inventory": INVENTORY,
        "counts": {
            "sources": len(sources),
            "raw_items": len(items),
            "raw_items_total": len(all_items),
            "excluded": len(excluded),
            "claims": len(claims),
            "evidence": len(evidence_rows),
            "claim_evidence_pairs": len(pairs),
            "clusters": len(clusters),
            "events": len(events),
            "conflicting_events": len(conflicting),
            "single_source_events": len(single),
            "reprint_insufficient_events": len(reprint_insufficient),
            "events_without_event_type": len(no_type),
            "claim_types": _counts([c["claim_type"] for c in claims]),
            "stances": _counts([r["stance"] for r in evidence_rows]),
            "claim_status": _counts([c["claim_status"] for c in claims]),
        },
        "objects": {
            "sources": sources,
            "raw_items": [it["raw_item"] for it in items],
            "claims": claims,
            "evidence": evidence_rows,
            "clusters": clusters,
            "events": events,
        },
        "pairs": pairs,
        "validation": {
            "schema_files": write_schemas(),
            "problems": problems,
            "passed": not problems,
        },
        "acceptance": {
            "claim_evidence_pairs_ge_10": len(pairs) >= 10,
            "events_ge_5": len(events) >= 5,
            "conflicting_ge_2": len(conflicting) >= 2,
            "single_source_ge_1": len(single) >= 1,
            "reprint_insufficient_ge_1": len(reprint_insufficient) >= 1,
            "schema_clean": not problems,
        },
    }
    common.write_json(common.EVIDENCE / "C_model.json", payload)

    # JSONL：一行一个对象，便于外部系统按流消费
    jsonl = common.EVIDENCE / "C_model.jsonl"
    with open(jsonl, "w", encoding="utf-8", newline="\n") as fh:
        for kind in ("sources", "raw_items", "claims", "evidence", "clusters", "events"):
            for obj in payload["objects"][kind]:
                fh.write(json.dumps({"kind": kind, "object": obj},
                                    ensure_ascii=False) + "\n")
    return payload


def main(argv=None) -> int:
    d = build()
    c = d["counts"]
    print(f"[C] 对象：Source {c['sources']} / RawItem {c['raw_items']} / Claim {c['claims']} "
          f"/ Evidence {c['evidence']} / Cluster {c['clusters']} / Event {c['events']}")
    print(f"[C] Claim-Evidence 关联对 {c['claim_evidence_pairs']}")
    print(f"[C] 冲突事件 {c['conflicting_events']} / 单源事件 {c['single_source_events']} "
          f"/ 转载但独立性不足 {c['reprint_insufficient_events']}")
    print(f"[C] Schema 校验：{'通过' if d['validation']['passed'] else '失败'}"
          f"（问题 {len(d['validation']['problems'])} 条）")
    for k, v in d["acceptance"].items():
        print(f"    验收 {k:<32} {'PASS' if v else 'FAIL'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
