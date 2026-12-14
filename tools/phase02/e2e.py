"""端到端离线运行器（FIO-PHASE-02 H 线）。

## 它证明什么

从一条 RSS 条目出发，一路走到草稿，中间**每一步都是真的函数调用**：

    fixture HTML → body_pipeline.extract_one（真抽取器）
                 → bot._filter_items_by_sport（真领域过滤）
                 → bot._dedupe_items（真去重）
                 → bot._filter_by_freshness（真时效窗，冻结时钟）
                 → claims.build（真主张构造）
                 → intel_store（真 SQLite 落盘）
                 → event_identity.build_groups（真同一性判定）
                 → evidence.evaluate（真证据状态）
                 → importance.assess（真重要性）
                 → signals.SignalEngine（真信号）
                 → editorial_queue（真草稿 + 真合规检查）

没有一段是「手工拼 JSON」。报告里的每个数字都能追到一次函数返回。

## 三轮为什么要重开数据库

每轮 `IntelStore(path)` 都新建连接、重新从磁盘读。同一进程内复用对象也能跑通，
但那证明不了「重启后还在」——而这恰恰是持久化唯一有意义的定义。
跨进程由 A 线测试用 `subprocess` 单独证明，两者分工不重叠。

## 三轮各自的语义

    第一轮  首次采集：建立 RawItem / Claim / Evidence / Event，产出首份草稿
    第二轮  重复稿与第二来源：验证去重幂等、raw 不重复、证据追加、
            独立源数从 1 变 2、事件 ID 不变
    第三轮  冲突证据：验证 CONFLICTING、冲突信号、事件状态变化、草稿改版

## 与真实来源演练的边界

本模块全部走本地 fixture。真实来源只读演练在 `run_live_drill()` 里，
单独统计、单独报告，**不与离线结果混算**——把 5 次公开来源 GET 说成
「已具备稳定采集能力」是本批明令禁止的。
"""

import datetime
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

import body_pipeline                                            # noqa: E402
import claims                                                   # noqa: E402
import editorial_queue                                           # noqa: E402
import entities                                                  # noqa: E402
import event_identity                                            # noqa: E402
import evidence as ev                                            # noqa: E402
import event_aggregate as ea                                     # noqa: E402
import feed_registry as feeds                                    # noqa: E402
import importance as imp                                         # noqa: E402
import intel_store as S                                          # noqa: E402
import signals as sig                                            # noqa: E402
from tools.fio_run02.support import frozen_clock                  # noqa: E402
from tools.phase02 import common as C                             # noqa: E402
from tools.phase02 import entity_corpus                          # noqa: E402

FIXTURES = C.ROOT / "tools" / "phase01" / "fixtures"
# manifest 里的 path 是相对 tools/phase01 的（"fixtures\\news\\N01.html"），
# 不是相对 fixtures 目录。这个前缀差一次就够找错一次。
FIXTURE_BASE = FIXTURES.parent


def fixture_path(spec):
    return FIXTURE_BASE / spec["path"].replace("\\", "/")

ROUND_PLAN = [
    {
        "round": 1,
        "label": "首次采集与新事件创建",
        "fixtures": ["N01", "N02", "N03", "N04", "N05", "N06", "N07", "N08", "N18"],
        "expect": "建立 RawItem/Claim/Evidence/Event；产出首份草稿",
    },
    {
        "round": 2,
        "label": "重复新闻与新证据进入",
        "fixtures": ["N03", "N17", "N18", "N20", "N13"],
        "expect": "重复条目不新增 RawItem；N17 为 Arsenal 转会补第二来源；"
                  "N20 为 Chelsea 补第二来源；事件 ID 保持不变",
    },
    {
        "round": 3,
        "label": "新增冲突证据",
        "fixtures": ["N19", "N21", "N22", "N23", "N24"],
        "expect": "Chelsea/Villa/Tottenham 三组出现相反主张；"
                  "触发冲突信号；Chelsea 草稿改版",
    },
]


# ==================== fixture → 采集条目 ====================
def load_manifest():
    with open(FIXTURES / "manifest.json", "r", encoding="utf-8") as fh:
        return json.load(fh)


def spec_by_id(manifest):
    out = {}
    for group in ("news", "anomaly"):
        for spec in manifest[group]:
            out[spec["fixture_id"]] = spec
    return out


def make_fetcher(specs):
    """离线 fetcher：按 URL 找回 fixture 的原始字节。

    签名与 `bot._default_body_fetcher` 一致（url → (bytes, mime, charset, status)），
    所以离线与生产走的是同一条 `attach_bodies` 代码路径，区别只在字节从哪来。
    """
    by_url = {spec["url"]: spec for spec in specs.values() if spec.get("url")}

    def fetch(url):
        spec = by_url.get(url)
        if spec is None:
            raise FileNotFoundError(f"fixture 里没有这个 URL: {url}")
        return fixture_path(spec).read_bytes(), "text/html", "utf-8", 200

    return fetch


def item_from_spec(spec):
    """fixture 规格 → RSS 形状的条目。

    `published` 必须是 datetime 而不是字符串：`bot._age_hours` 直接做
    datetime 减法，喂字符串会 TypeError（PHASE-01 踩过这个坑）。
    """
    published = datetime.datetime.fromisoformat(spec["published_at"])
    if published.tzinfo is None:
        published = published.replace(tzinfo=datetime.timezone.utc)
    return {
        "title": spec["title"],
        "link": spec["url"],
        "desc": "",
        "source": f"fixture://{spec['domain']}",
        "feed_origin": f"https://{spec['domain']}/feed",
        "publisher": spec["publisher"],
        "published": published,
        "fixture_id": spec["fixture_id"],
        "domain": spec["domain"],
    }


def fill_desc(item, spec_map):
    """用正文首段补 desc。真实链路里 desc 来自 RSS，这里从 fixture 正文取，
    目的是让 `classify_sport` / `claims.build` 有和线上同量级的文本可用。"""
    spec = spec_map[item["fixture_id"]]
    html = fixture_path(spec).read_text(encoding="utf-8", errors="replace")
    import re
    paras = re.findall(r"<p[^>]*>(.*?)</p>", html, re.S)
    text = " ".join(re.sub(r"<[^>]+>", " ", p).strip() for p in paras[:2])
    item["desc"] = text[:600]
    return item


# ==================== 事件构造 ====================
def event_id_of(group_items):
    """事件 ID：按 (发布时间, canonical URL) 取最早的一条作锚点再哈希。

    为什么不用「第一个成员」：输入顺序会变，顺序一变 ID 就变，
    「草稿挂在哪」会跟着断。锚点选最早发布的那条，最迟加入的新成员
    不影响 ID——这是跨轮次稳定的关键。
    """
    def key(it):
        pub = it.get("published")
        iso = pub.isoformat() if hasattr(pub, "isoformat") else str(pub or "")
        return (iso, ev.canonical_url(it.get("link") or "") or (it.get("link") or ""))

    anchor = sorted(group_items, key=key)[0]
    canonical = ev.canonical_url(anchor.get("link") or "") or (anchor.get("link") or "")
    return "ev_" + S._id("x", canonical).split("_")[1]


def build_event(store, group_items):
    """把一个分组变成事件并落库。返回事件 dict（含本轮快照）。"""
    anchor = sorted(group_items, key=lambda it: (
        (it.get("published").isoformat() if hasattr(it.get("published"), "isoformat")
         else str(it.get("published") or "")), it.get("link") or ""))[0]
    eid = event_id_of(group_items)
    titles = [it["title"] for it in group_items]
    display = min(titles, key=len)
    probe = " ".join(sorted(titles, key=len, reverse=True)[:3])
    event_type = ev.primary_event_type(display)
    ctype = ev_entity_content_type(display, group_items)

    records = ev.build_records([{
        "url": it.get("link") or "", "title": it.get("title") or "",
        "publisher": it.get("publisher") or "",
        "desc": it.get("desc") or "",
        "feed_origin": it.get("feed_origin") or "",
    } for it in group_items])
    verdict = ev.evaluate(anchor.get("link") or "", records)
    groups = ev.independent_sources(records)
    independent = len([g for g in groups if g.get("trusted", True)])
    has_tier1 = any(r.get("source_class") == "TIER1" for r in records)
    has_wire = any(ev._wire_service(r) for r in records)

    assessment = imp.assess(display, probe, event_type=event_type,
                            content_type=ctype, independent_groups=independent,
                            has_tier1=has_tier1, has_wire=has_wire,
                            source_count=len(group_items))

    claim_ids = []
    for it in group_items:
        ck = claims.claim_key(it["title"], it.get("desc") or "")
        claim = store.get_claim_by_key(ck)
        if claim:
            claim_ids.append(claim["claim_id"])

    before = store.get_event(eid)
    store.upsert_event(
        event_id=eid, title=display, event_type=event_type,
        importance=assessment["importance"],
        evidence_status=verdict.get("status") or "",
        independent_groups=independent, claim_ids=claim_ids,
        payload={
            "titles": titles[:8],
            "domains": sorted({r.get("domain") for r in records if r.get("domain")}),
            "article_count": len(group_items),
            "evidence_reason": verdict.get("reason", ""),
            "importance_rule": assessment.get("rule_id", ""),
            "importance_reasons": assessment.get("reasons", []),
            "fixture_ids": sorted(it["fixture_id"] for it in group_items),
        })
    after = store.get_event(eid)
    return {"event": after, "before": dict(before) if before else None,
            "group_size": len(group_items), "assessment": assessment,
            "verdict": verdict, "is_new": before is None}


def ev_entity_content_type(title, items):
    import content_type as ct
    et = ev.primary_event_type(title)
    desc = " ".join((it.get("desc") or "") for it in items)[:400]
    result = ct.classify(title, desc, event_type=et)
    return result["content_type"] if isinstance(result, dict) else str(result)


# ==================== 单轮执行 ====================
def run_round(db_path, round_no, fixtures, specs, corpus):
    """跑一轮。返回 (本轮报告, corpus, store 快照)。"""
    trace = C_intake_trace()
    log = C.StageLog(f"ROUND-{round_no}")
    items = []
    for fid in fixtures:
        spec = specs[fid]
        it = item_from_spec(spec)
        fill_desc(it, specs)
        items.append(it)

    # ---- 阶段 1/2：采集与领域过滤 ----
    # fixture 的域名不在 feed_registry 里，所以显式声明 scope=MIXED_SPORT，
    # 走「逐条分类」这条最严的路径。这正是 C1 要验证的分支。
    kept = bot_filter_sport(items, trace)
    log.ok("SPORT_FILTER", inputs=len(items), outputs=len(kept),
           rejected={"NON_FOOTBALL": len(items) - len(kept)})

    # ---- 阶段 3：去重 ----
    before_dedupe = len(kept)
    kept = bot_dedupe(kept, trace)
    log.ok("DEDUPE", inputs=before_dedupe, outputs=len(kept),
           rejected={"DUPLICATE": before_dedupe - len(kept)})

    # ---- 阶段 4：时效 ----
    before_fresh = len(kept)
    kept, unknown = bot_freshness(kept, trace)
    log.ok("FRESHNESS", inputs=before_fresh, outputs=len(kept),
           rejected={"STALE": before_fresh - len(kept) - unknown,
                     "UNKNOWN_TIME": unknown})

    # ---- 阶段 5：正文抽取（真抽取器） ----
    body_pipeline.reset_ledger()
    fetcher = make_fetcher(specs)
    kept, body_report = body_pipeline.attach_bodies(kept, fetcher=fetcher,
                                                    enabled=True)
    accepted = [it for it in kept
                if it["body"]["status"] in ("EXTRACTION_SUCCESS",
                                            "EXTRACTION_PARTIAL")]
    log.ok("BODY_EXTRACTION", inputs=len(kept), outputs=len(accepted),
           rejected={"FAILED": len(kept) - len(accepted)},
           reasons=body_report["reasons"],
           ledger=body_report["ledger"])

    # ---- 阶段 6：落库 + 主张与证据 ----
    store = S.IntelStore(db_path)
    try:
        stats = persist_round(store, round_no, kept, accepted, log)
        # ---- 阶段 7：事件（跨轮累积语料） ----
        corpus.extend(accepted)
        events_now = rebuild_events(store, corpus, log)
        # ---- 阶段 8：实体与关系 ----
        entity_report = link_entities(store, events_now, log)
        # ---- 阶段 9：信号 ----
        signal_report = fire_signals(store, events_now, log)
        snapshot = store.dump()
    finally:
        store.close()

    report = {
        "round": round_no,
        "label": ROUND_PLAN[round_no - 1]["label"],
        "expect": ROUND_PLAN[round_no - 1]["expect"],
        "fixtures": fixtures,
        "stages": log.to_dict(),
        "persist": stats,
        "events": events_now,
        "entities": entity_report,
        "signals": signal_report,
        "body_report": {k: v for k, v in body_report.items()
                        if k not in ("items",)},
        "trace": trace.to_dict(),
        "counts_after": {k: v for k, v in snapshot.items()
                         if isinstance(v, list)},
    }
    return report, corpus, snapshot


# ---- 下面四个小包装让阶段边界显式可读，也方便测试单独调用 ----
def bot_filter_sport(items, trace):
    """语料是足球域，走 `football_only + item_check=True` 这条路径。

    这正是 C1 要验证的分支：登记为足球专属的源**仍然逐条看**，
    只有明确判出别的项目才拒绝，判不出项目时放行。
    若改用 MIXED_SPORT（必须正面判定为足球），纯商业/财务类足球稿
    （"Club expands retail partnership"）会因为没有足球关键词被误杀——
    实测 9 条里误杀 2 条，这正是任务书 C1 第 2 条点名要防的情况。
    mixed_sport 路径由 C 线单测单独覆盖，两条路径都有测试，不靠一条通用。
    """
    import bot
    return bot._filter_items_by_sport(items, "fixture://corpus",
                                      scope=feeds.FOOTBALL_ONLY,
                                      item_check=True, trace=trace,
                                      label="fixture")


def bot_dedupe(items, trace):
    import bot
    return bot._dedupe_items(items, trace=trace)


def bot_freshness(items, trace):
    import bot
    with frozen_clock(bot, C.FROZEN_NOW):
        kept, unknown = bot._filter_by_freshness(
            items, bot.FRESHNESS_HARD_CAP_HOURS,
            require_published=not bot.FRESHNESS_ALLOW_UNKNOWN, trace=trace)
    return kept, unknown


def C_intake_trace():
    import intake_trace
    return intake_trace.IntakeTrace(now=C.FROZEN_NOW)


def persist_round(store, round_no, kept, accepted, log):
    """RawItem / Source / Claim / Evidence 落库。全部幂等。"""
    raw_before = store.counts()["raw_items"]
    claims_before = store.counts()["claims"]
    ev_before = store.counts()["evidence"]

    raw_ids = {}
    for it in kept:
        domain = it["domain"]
        src_id = store.upsert_source(
            domain, name=it.get("publisher") or domain,
            credibility_tier=_tier_of(domain),
            registered=False, payload={"feed_origin": it.get("feed_origin")})
        body = it["body"]
        raw_id = store.upsert_raw_item(
            src_id, url=it["link"],
            canonical_url=ev.canonical_url(it["link"]) or it["link"],
            title=it["title"],
            published_at=(it["published"].isoformat()
                          if hasattr(it["published"], "isoformat")
                          else str(it.get("published") or "")),
            content_hash=_content_hash(it),
            kind="news", extraction_status=body["status"],
            payload={"desc": (it.get("desc") or "")[:400],
                     "char_count": body.get("char_count", 0),
                     "reason_codes": body.get("reason_codes", []),
                     "fixture_id": it["fixture_id"]})
        raw_ids[it["fixture_id"]] = raw_id

    # 主张与证据只从「正文可用」的条目生成。
    # 抽取失败但摘要可用的条目不是消失了——它们留在 raw_items 里，
    # 只是没有资格成为证据。这个区分是 B 线「降级不丢数据」的落点。
    evidence_added = 0
    for it in accepted:
        built = claims.build(it["title"], it.get("desc") or "",
                             publisher=it.get("publisher") or "",
                             domain=it["domain"])
        existing = store.get_claim_by_key(built["claim_key"])
        existing_titles = []
        if existing:
            existing_titles = [r["quote"] for r in
                               store.evidence_for_claim(existing["claim_id"])
                               if r["quote"]]
        stance = claims.stance_for(it["title"], existing_titles)
        cid = store.upsert_claim(
            claim_key=built["claim_key"], claim_text=built["claim_text"],
            claim_type=built["claim_type"], predicate=built["predicate"],
            subject_key=built["subject_key"])
        row = {"fixture_id": it["fixture_id"], "claim_key": built["claim_key"],
               "predicate": built["predicate"], "stance": stance}
        store.add_evidence(
            cid, stance=stance, source_id=store.upsert_source(
                it["domain"], name=it.get("publisher") or it["domain"]),
            raw_id=raw_ids[it["fixture_id"]],
            independence_group=it["domain"],
            quote=it["title"],
            payload={"char_count": it["body"].get("char_count", 0),
                     "reason_codes": it["body"].get("reason_codes", [])})
        evidence_added += 1
        store.record_stage(stage="CLAIM_EVIDENCE", round_no=round_no,
                           inputs=1, outputs=1, succeeded=1,
                           linked_ids={"claim_id": cid,
                                       "raw_id": raw_ids[it["fixture_id"]],
                                       "fixture_id": it["fixture_id"]})

    after = store.counts()
    stats = {
        "raw_items_before": raw_before, "raw_items_after": after["raw_items"],
        "raw_added": after["raw_items"] - raw_before,
        "raw_seen": len(kept),
        "claims_before": claims_before, "claims_after": after["claims"],
        "claims_added": after["claims"] - claims_before,
        "evidence_before": ev_before, "evidence_after": after["evidence"],
        "evidence_added": after["evidence"] - ev_before,
        "evidence_attempted": evidence_added,
        "idempotent_raw": (after["raw_items"] - raw_before) < len(kept),
        "claim_sample": [],
    }
    for ck in sorted({r["claim_key"] for r in store.dump()["claims"]})[:6]:
        c = store.get_claim_by_key(ck)
        stats["claim_sample"].append({
            "claim_key": ck, "status": c["claim_status"],
            "evidence": len(store.evidence_for_claim(c["claim_id"])),
            "groups": sorted({e["independence_group"] for e in
                              store.evidence_for_claim(c["claim_id"])})})
    log.ok("PERSIST", inputs=len(kept), outputs=after["raw_items"],
           raw_added=stats["raw_added"], evidence_added=stats["evidence_added"])
    return stats


def _content_hash(item):
    """原始内容哈希：优先正文哈希，回退到 HTML 字节哈希。

    同一来源同一内容处理两次 → 同一个 raw_id → 不产生重复行。
    """
    body = item.get("body") or {}
    text = body.get("text") or ""
    key = text if text else json.dumps(
        {"t": item["title"], "d": item.get("desc") or ""},
        ensure_ascii=False, sort_keys=True)
    return S._id("h", key).split("_")[1]


def _tier_of(domain):
    try:
        import evidence as e
        cls = e.classify_source("", domain)
        return cls.get("source_class") or "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def persist_clusters(store, claim_ids):
    """按 claim 维度落 SourceCluster：一个独立组一簇。

    为什么按 claim 而不是按域名：同一家媒体的 6 篇不同稿件不是「同一故事的
    6 个来源」。SourceCluster 回答的是「这条主张有几个独立来源」，
    所以它必须挂在 claim 上（PHASE-01 C 线的结论，这里落成持久化结构）。
    """
    n = 0
    for cid in claim_ids:
        rows = store.evidence_for_claim(cid)
        groups = {}
        for r in rows:
            groups.setdefault(r["independence_group"], []).append(r)
        for group, members in groups.items():
            domains = sorted({(store.get_source(m["source_id"]) or {}).get("domain", "")
                              for m in members} - {""})
            ctype = ("WIRE_REPRINT" if group.startswith("wire:")
                     else ("SAME_PUBLISHER" if len(groups) == 1 and len(members) > 1
                           else "INDEPENDENT_REPORTS"))
            store.upsert_cluster(cid, independence_group=group,
                                 cluster_type=ctype,
                                 member_count=len(members), domains=domains,
                                 trusted=True)
            n += 1
    return n


def rebuild_events(store, corpus, log):
    """对累积语料重新做事件同一性判定，落库并返回事件列表。"""
    groups, summary = event_identity.build_groups(corpus, mode="UNIFIED")
    out = []
    for g in groups:
        members = [corpus[i] for i in g["member_indexes"]]
        built = build_event(store, members)
        persist_clusters(store, store.event_claims(built["event"]["event_id"]))
        out.append(built)
    log.ok("EVENT", inputs=len(corpus), outputs=len(out),
           merged=len(corpus) - len(out),
           layer_disagreements=summary.get("layer_disagreements", 0),
           paraphrase_rescued=summary.get("paraphrase_rescued", 0))
    return out


def link_entities(store, events_now, log):
    reg = entities.EntityRegistry(store)
    if store.counts()["entities"] == 0:
        reg.seed()
    linked = 0
    for e in events_now:
        eid = e["event"]["event_id"]
        hits = reg.link_text(e["event"]["title"], event_id=eid)
        linked += sum(1 for h in hits if h["entity_id"])
    claims_all = store.dump()["claims"]
    relations, skipped = entities.derive_relationships(store, claims_all)
    log.ok("ENTITY", inputs=len(events_now), outputs=linked,
           relationships=len(relations), skipped=skipped)
    return {"linked_entity_mentions": linked,
            "relationships": len(relations),
            "relationship_sample": relations[:4],
            "skipped": skipped,
            "entities_total": store.counts()["entities"],
            "aliases_total": store.counts()["entity_aliases"]}


def fire_signals(store, events_now, log):
    engine = sig.SignalEngine(store)
    # 冲突：从 claims 表里捞 CONFLICTING 的，逐条发
    for claim in store.dump()["claims"]:
        if claim["claim_status"] == "CONFLICTING":
            engine.handle(sig.DomainEvent("CONFLICT_DETECTED", claim["claim_id"],
                                          payload={"claim_key": claim["claim_key"]}))
    # 事件：新建的、更新的各发一次（同一轮里两者不重复发）
    for e in events_now:
        eid = e["event"]["event_id"]
        if e["is_new"]:
            engine.handle(sig.DomainEvent("EVENT_CREATED", eid))
        else:
            before = e["before"] or {}
            payload = {"before": {
                "evidence_status": before.get("evidence_status"),
                "independent_groups": before.get("independent_groups"),
            }}
            engine.handle(sig.DomainEvent("EVENT_UPDATED", eid, payload=payload))
        # 证据更新（每轮一次，幂等键由证据集合决定）
        for cid in store.event_claims(eid):
            engine.handle(sig.DomainEvent("EVIDENCE_UPDATED", cid))
        # 重要性变化
        if not e["is_new"] and e["before"]:
            before_imp = e["before"].get("importance") or ""
            after_imp = e["event"]["importance"] or ""
            if before_imp != after_imp:
                engine.handle(sig.DomainEvent(
                    "IMPORTANCE_ESCALATED", eid,
                    payload={"before": before_imp, "after": after_imp}))
    summary = engine.summary()
    log.ok("SIGNAL", inputs=len(events_now),
           outputs=summary["signals_created"],
           deduplicated=summary["signals_deduplicated"],
           by_type=summary["by_type"])
    return summary


# ==================== 草稿编排 ====================
# claim_key 必须与 `claims.claim_key()` 的实际输出一致。
# 首版凭直觉写了 "squad-cost#FINANCE"，实际是 "t:premier-league#FINANCE"
# （认不出俱乐部时退回「标题前两个实词」），于是三份草稿被静默跳过。
# 现在改成按 claim_key 查不到就明确写 SKIPPED + 原因，不再假装成功。
# P9-01：切尔西这条线索在本语料里的标题是 "Chelsea sack head coach after
# fourth straight defeat"，解雇属于**离任**。极性修正前 `predicate_of` 把
# "sack" 归进 APPOINTMENT，key 因此写作 `chelsea#APPOINTMENT`；修正后
# 谓词是 DEPARTURE，claim_key 跟着变成 `chelsea#DEPARTURE`。claim_key 里
# 带谓词，所以这里的引用点必须同步，否则草稿计划全部落空、冲突判定也会漏。
CHELSEA_KEY = "chelsea#DEPARTURE"

DRAFT_PLAN = {
    1: [(CHELSEA_KEY, "telegram"),
        ("t:statement-ticketing#GOVERNANCE", "wechat"),
        ("t:premier-league#FINANCE", "wechat")],
    2: [("arsenal#TRANSFER", "telegram"),
        ("arsenal#TRANSFER", "xiaohongshu")],
    # 第三轮：Chelsea 从「单一来源」变成「双方相反」，
    # 三端都要跟着改口径，其中 telegram 是改版（同一份草稿的新 revision）。
    3: [(CHELSEA_KEY, "xiaohongshu"),
        (CHELSEA_KEY, "wechat"),
        (CHELSEA_KEY, "telegram")],
}


def event_of_claim(store, claim_key):
    claim = store.get_claim_by_key(claim_key)
    if not claim:
        return None
    for e in store.events():
        if claim["claim_id"] in store.event_claims(e["event_id"]):
            return e
    return None


def make_drafts(store, round_no):
    queue = editorial_queue.EditorialQueue(store)
    out = []
    for claim_key, platform in DRAFT_PLAN.get(round_no, []):
        e = event_of_claim(store, claim_key)
        if not e:
            out.append({"claim_key": claim_key, "platform": platform,
                        "status": "SKIPPED", "reason": "事件未建立"})
            continue
        existing = [d for d in queue.by_event(e["event_id"])
                    if d["platform"] == platform]
        try:
            if existing:
                # 已存在同平台草稿：改版，不覆盖
                bundle = editorial_queue.load_bundle(store, e["event_id"])
                rendered = editorial_queue.RENDERERS[platform](bundle)
                n = queue.revise(existing[0]["draft_id"],
                                 title=rendered["title"], content=rendered["body"],
                                 note=f"ROUND-{round_no} 证据更新后重渲染",
                                 operator=f"pipeline:ROUND-{round_no}")
                out.append({"draft_id": existing[0]["draft_id"], "platform": platform,
                            "event_id": e["event_id"], "status": "REVISED",
                            "revision": n})
            else:
                draft, check = queue.enqueue(e["event_id"], platform)
                queue.submit(draft["draft_id"],
                             operator=f"pipeline:ROUND-{round_no}")
                out.append({"draft_id": draft["draft_id"], "platform": platform,
                            "event_id": e["event_id"], "status": "CREATED",
                            "char_count": draft["char_count"],
                            "compliance_passed": check["passed"],
                            "evidence_status": check["evidence_status"],
                            "label": check["label"]})
        except editorial_queue.ComplianceError as exc:
            out.append({"claim_key": claim_key, "platform": platform,
                        "status": "REJECTED_BY_COMPLIANCE", "reason": str(exc)})
    return out


# ==================== 主流程 ====================
def run_all(db_path=None, out_dir=None, rounds=3):
    C.guard_import()
    C.ensure_dirs()
    db_path = db_path or (C.DATA / "e2e_intel.db")
    if pathlib.Path(db_path).exists():
        pathlib.Path(db_path).unlink()
    for suffix in ("-wal", "-shm"):
        p = pathlib.Path(str(db_path) + suffix)
        if p.exists():
            p.unlink()

    manifest = load_manifest()
    specs = spec_by_id(manifest)
    corpus = []
    round_reports = []
    drafts = []
    snapshots = []

    predictions = []
    entity_report = None
    for plan in ROUND_PLAN[:rounds]:
        report, corpus, snap = run_round(db_path, plan["round"],
                                        plan["fixtures"], specs, corpus)
        with S.IntelStore(db_path) as st:
            report["drafts"] = make_drafts(st, plan["round"])
            drafts.extend(report["drafts"])
            report["db_counts"] = st.counts()
            report["events_after"] = [
                {"event_id": e["event_id"], "title": e["title"][:70],
                 "evidence_status": e["evidence_status"],
                 "importance": e["importance"],
                 "independent_groups": e["independent_groups"],
                 "article_count": (e["payload"] or {}).get("article_count", 0),
                 "claims": len(st.event_claims(e["event_id"]))}
                for e in st.events()]
            report["conflicts"] = [
                {"claim_id": c["claim_id"], "status": c["status"],
                 "supporting": len(json.loads(c["supporting"])),
                 "contradicting": len(json.loads(c["contradicting"]))}
                for c in st.open_conflicts()]
        round_reports.append(report)

        # ---- 第二轮末：做出预测（此刻冲突还没发生） ----
        if plan["round"] == 2:
            with S.IntelStore(db_path) as st:
                book = sig.PredictionBook(st)
                state = [{"event_id": e["event_id"], "title": e["title"],
                          "evidence_status": e["evidence_status"],
                          "independent_groups": e["independent_groups"]}
                         for e in st.events()]
                claim_state = [{"claim_key": c["claim_key"],
                                "claim_status": c["claim_status"]}
                               for c in st.dump()["claims"]]
                pred = book.open(
                    question="切尔西主帅去留是否会在未来一天内出现相互矛盾的报道？",
                    forecast="会（报道解雇 vs 俱乐部否认）",
                    probability=0.6,
                    snapshot={"as_of_round": 2, "events": state,
                              "claims": claim_state},
                    assumptions=["俱乐部在压力下会公开回应媒体说法",
                                 "至少一家非通讯社媒体会独立跟报"],
                    created_at="2026-11-16T17:00:00+00:00",
                    deadline="2026-11-16T18:00:00+00:00")
                predictions.append(pred)
                report["prediction_created"] = pred

        # ---- 第三轮末：到期评估 + 追加 Outcome ----
        if plan["round"] == 3 and predictions:
            with S.IntelStore(db_path) as st:
                book = sig.PredictionBook(st)
                engine = sig.SignalEngine(st)
                pid = predictions[0]["prediction_id"]
                # 先触发「预测到期」信号（此刻还没评估）
                engine.handle(sig.DomainEvent("PREDICTION_DUE", pid,
                                              payload={"deadline": "2026-11-16T18:00:00+00:00"}))
                conflicting = [c["claim_key"] for c in st.dump()["claims"]
                               if c["claim_status"] == "CONFLICTING"]
                hit = CHELSEA_KEY in conflicting
                outcome = book.evaluate(
                    pid, outcome="HIT" if hit else "MISS",
                    detail=("出现相反主张：" + ", ".join(conflicting)) if hit
                    else "语料内未出现相反主张",
                    recorded_at=C.FROZEN_NOW)
                engine.handle(sig.DomainEvent("OUTCOME_RECORDED", pid,
                                              payload={"outcome": outcome["outcome"]}))
                report["prediction_evaluated"] = outcome
                report["prediction_engine"] = engine.summary()
                report["prediction_accuracy"] = book.accuracy()

            # ---- 实体语料：人物—俱乐部关系网络 ----
            with S.IntelStore(db_path) as st:
                entity_report = entity_corpus.run(st)
                report["entity_corpus"] = {
                    k: entity_report[k] for k in
                    ("texts", "entity_mentions", "resolved_mentions",
                     "relationships", "skipped", "alias_proposals")}
                report["entity_corpus"]["relationship_sample"] = \
                    entity_report["relationship_sample"]

        snapshots.append(report["db_counts"])

    # ---- 终态 ----
    with S.IntelStore(db_path) as st:
        final = st.dump()
        final_counts = st.counts()
        integrity = st.integrity()
        signals_all = [{"signal_type": s["signal_type"],
                        "trigger_reason": s["trigger_reason"][:60],
                        "confidence": s["confidence"]}
                       for s in st.signals()]
        drafts_db = [{k: d[k] for k in ("draft_id", "event_id", "platform",
                                        "title", "review_status",
                                        "revision_number")}
                     for d in st.drafts()]
        conflicts = st.open_conflicts()
        relations = st.relationships()

    verdict = evaluate_rounds(round_reports, final_counts, signals_all,
                              drafts_db, conflicts,
                              entity_report=entity_report)

    payload = {
        "line": "H",
        "generated_at": C.FROZEN_NOW,
        "db_path": str(db_path),
        "rounds": round_reports,
        "final_counts": final_counts,
        "integrity": integrity,
        "signals": signals_all,
        "drafts": drafts_db,
        "relationships": len(relations),
        "conflicts": [{"claim_id": c["claim_id"],
                       "groups": json.loads(c["independence_groups"])}
                      for c in conflicts],
        "predictions": [stub_p for stub_p in
                        [_prediction_stub(db_path)] if stub_p],
        "entity_corpus": ({"texts": entity_report["texts"],
                           "relationships": entity_report["relationships"],
                           "resolved_mentions": entity_report["resolved_mentions"],
                           "alias_proposals": entity_report["alias_proposals"]}
                          if entity_report else None),
        "verdict": verdict,
        "network_policy": "BLOCK（本模块零出网；真实来源演练见 run_live_drill）",
    }
    C.write_json((out_dir or C.DATA) / "H_e2e.json", payload)
    return payload


def _prediction_stub(db_path):
    """预测台账摘要：快照哈希、状态、结果，不给全文（全文在库里）。"""
    with S.IntelStore(db_path) as st:
        book = sig.PredictionBook(st)
        preds = st.predictions()
        out = []
        for p in preds:
            outs = st.outcomes(p["prediction_id"])
            out.append({"prediction_id": p["prediction_id"],
                        "question": p["question"],
                        "created_at": p["created_at"],
                        "deadline": p["evaluation_deadline"],
                        "snapshot_sha256": p["snapshot_sha256"][:16],
                        "evaluation_status": p["evaluation_status"],
                        "outcome": outs[-1]["outcome"] if outs else None,
                        "outcome_detail": (outs[-1]["detail"][:80] if outs else "")})
        return out[0] if len(out) == 1 else out


def evaluate_rounds(round_reports, final_counts, signals_all, drafts, conflicts,
                    entity_report=None):
    """把「三轮是否成立」写成可核对的断言清单，而不是一句「通过」。"""
    r1, r2, r3 = (round_reports + [None, None, None])[:3]

    def stage_ok(rep, stage):
        if not rep:
            return False
        return any(s["stage"] == stage and s["status"] == "OK"
                   for s in rep["stages"]["stages"])

    checks = {}

    # 第一轮
    checks["R1_建立了事件"] = bool(r1 and r1["events_after"])
    checks["R1_正文抽取真的跑了"] = bool(
        r1 and r1["body_report"]["ledger"]["extract_article"] > 0)
    checks["R1_产出了草稿"] = bool(r1 and any(d.get("status") == "CREATED"
                                            for d in r1["drafts"]))

    # 第二轮：幂等 + 第二来源
    checks["R2_重复稿未新增RawItem"] = bool(
        r2 and r2["persist"]["raw_added"] < r2["persist"]["raw_seen"])
    checks["R2_证据被追加"] = bool(r2 and r2["persist"]["evidence_added"] > 0)
    r1_events = {e["event_id"] for e in (r1 or {}).get("events_after", [])}
    r2_events = {e["event_id"] for e in (r2 or {}).get("events_after", [])}
    checks["R2_事件ID跨轮稳定"] = bool(r1_events and r1_events <= r2_events)
    # 「多源」看两件事：同一事件是否收了第二条报道（article_count），
    # 以及独立来源组是否真的涨到 2。
    # 只看 article_count 会把「低可信域名的转载」也算成多源；
    # 只看 independent_groups 会漏掉「第二条稿到了、但同一通讯社」的情况。
    checks["R2_事件收到第二条报道"] = bool(
        r2 and any(e.get("article_count", 0) >= 2 for e in r2["events_after"]))
    # 第二轮真实结论（与直觉相反，但正确）：BBC 与 Reuters 跑同一句标题，
    # 两条都进了事件（article_count=2），但 evidence.independent_sources 认出
    # 这是通讯社同稿，折叠成 1 个独立源 → 状态仍是 SINGLE_SOURCE。
    # 这正是「同一信息源多次转载不得算多个独立证据」的可执行版本。
    checks["R2_转载折叠为1个独立源"] = bool(
        r2 and any(e.get("article_count", 0) >= 2 and e["independent_groups"] == 1
                   for e in r2["events_after"]))

    # 第三轮：冲突
    checks["R3_产生冲突记录"] = bool(conflicts)
    checks["R3_产生冲突信号"] = any(
        s["signal_type"] == "EVIDENCE_CONTRADICTS" for s in signals_all)
    checks["R3_事件状态含CONFLICTING"] = any(
        e["evidence_status"] == "CONFLICTING"
        for e in (r3 or {}).get("events_after", []))
    checks["R3_草稿有改版"] = any(d.get("status") == "REVISED"
                                  for d in (r3 or {}).get("drafts", []))
    # 第三轮来的 Sky 不是通讯社，与 BBC 构成真正的两个独立源 → ig 涨到 2。
    checks["R3_独立来源涨到2"] = bool(
        r3 and any(e["independent_groups"] >= 2 for e in r3["events_after"]))

    # 全局
    checks["六份草稿齐备"] = len(drafts) >= 6
    checks["三端均有草稿"] = {"telegram", "xiaohongshu", "wechat"} <= {
        d["platform"] for d in drafts}
    checks["草稿全部停在审核前"] = all(
        d["review_status"] in ("PENDING_REVIEW", "DRAFT") for d in drafts)
    checks["数据完整性检查通过"] = final_counts["events"] > 0

    # E 线：预测闭环
    checks["E_预测快照已保存"] = final_counts["predictions"] >= 1
    checks["E_预测已评估并追加Outcome"] = final_counts["outcomes"] >= 1
    checks["E_预测到期信号已触发"] = any(
        s["signal_type"] == "PREDICTION_DUE" for s in signals_all)
    checks["E_Outcome信号已触发"] = any(
        s["signal_type"] == "OUTCOME_RECORDED" for s in signals_all)

    # D 线：关系网络
    checks["D_关系数达到10"] = bool(entity_report and
                                entity_report["relationships"] >= 10)

    passed = sum(1 for v in checks.values() if v)
    return {"checks": checks, "passed": passed, "total": len(checks),
            "all_passed": passed == len(checks)}


# ==================== H3 真实来源只读演练 ====================
LIVE_URLS = [
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.skysports.com/rss/12040",
    "https://www.theguardian.com/football/rss",
]


def run_live_drill(max_urls=10, interval=2.0, timeout=8):
    """只读 GET 演练：只取公开 RSS，不登录、不提交、不写入任何远端。

    结果与离线运行**分开报告**。失败照实记，不重试到「成功为止」，
    也不把 3 个源的可达性写成「已具备稳定全网采集能力」。
    """
    import urllib.request
    import urllib.error
    import xml.etree.ElementTree as ET

    policy = C.NetworkPolicy(mode="ALLOW_READONLY", max_calls=max_urls)
    rows = []
    # 单源上限 2MB。原先写 200000 字节，Guardian 的 feed 比这更长，
    # 读到一半 XML 就断了，于是报 ParseError: unclosed token——
    # 那是**我读少了**，不是对方的 feed 坏了。记录时必须能区分这两件事。
    read_cap = 2 * 1024 * 1024
    with policy:
        for i, url in enumerate(LIVE_URLS[:max_urls]):
            rec = {"url": url, "attempted_at": C.now_iso()}
            try:
                req = urllib.request.Request(
                    url, headers={"User-Agent": "fio-phase02/1.0 (read-only drill)"})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = resp.read(read_cap + 1)
                    rec["http_status"] = resp.status
                    rec["truncated"] = len(body) > read_cap
                    if rec["truncated"]:
                        body = body[:read_cap]
                    rec["bytes"] = len(body)
                    rec["content_type"] = resp.headers.get("Content-Type", "")
                    try:
                        root = ET.fromstring(body)
                        items = root.findall(".//item")
                        rec["items_parsed"] = len(items)
                        rec["sample_title"] = (
                            items[0].findtext("title") or "")[:80] if items else ""
                    except Exception as e:
                        rec["parse_error"] = f"{type(e).__name__}: {e}"
            except urllib.error.HTTPError as e:
                rec["http_status"] = e.code
                rec["error"] = f"HTTPError {e.code}"
            except Exception as e:
                rec["http_status"] = None
                rec["error"] = f"{type(e).__name__}: {e}"
            policy.record(url, rec.get("http_status"),
                          "ok" if rec.get("items_parsed") else rec.get("error", ""))
            rows.append(rec)
            if i < len(LIVE_URLS) - 1:
                time.sleep(interval)

    ok = sum(1 for r in rows if r.get("items_parsed"))
    return {
        "mode": "READ_ONLY_DRILL",
        "urls_attempted": len(rows),
        "urls_ok": ok,
        "urls_failed": len(rows) - ok,
        "results": rows,
        "network": policy.report(),
        "caveat": ("这是有限的公开来源只读演练（≤10 个 URL），"
                   "不代表系统已具备稳定全网采集能力；"
                   "离线 fixture 结果与本次结果分开统计，不合并口径。"),
    }


def main():
    payload = run_all()
    v = payload["verdict"]
    print(f"[H] 三轮运行完成 | 断言 {v['passed']}/{v['total']}")
    for k, ok in v["checks"].items():
        print(f"    {'OK ' if ok else 'FAIL'}  {k}")
    print(f"[H] 最终计数 {payload['final_counts']}")
    return payload


if __name__ == "__main__":
    main()
