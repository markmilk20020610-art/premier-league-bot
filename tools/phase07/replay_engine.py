"""FIO-PHASE-07 真实链路回放引擎（A / D 两线共用）。

设计约束（任务书 D2 的硬要求）：
    Event 标题、evidence_status、independent_groups、Relationship、Signal
    **不得由脚本写入**，必须由真实业务函数计算。

所以本模块只做「搬运」，每个字段都标了它来自哪个真函数：
    evidence_status / independent_groups  → evidence.evaluate() 的 verdict
    event_fingerprint                     → state_store.event_fingerprint()
    event_type                            → evidence.primary_event_type()
    Claim                                 → claims.build()
    Entity                                → entities.EntityRegistry.link_text()
    Relationship                          → entities.derive_relationships()
    Signal                                → signals.SignalEngine.handle()

唯一的「替代品」是事件标题：生产里它由 Gemini 改写，本批不调付费 AI，
因此用**原始报道标题**并显式标记 title_source=ARTICLE_TITLE。
这不是伪装成真实能力 —— 报告里单列 NOT_EXECUTED。

所有网络访问只走 GET，且带磁盘缓存（默认 %TEMP%/fio_p7_feed_cache），
同一 URL 第二次运行不再出网。
"""

import hashlib
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

UA = "FIO-Phase07-ReadOnlyReplay/1.0 (+dev; read-only)"
CACHE = os.path.join(tempfile.gettempdir(), "fio_p7_feed_cache")


# ==================== 只读 GET（带缓存） ====================
def http_get(url, timeout=20, refresh=False):
    """只读 GET。返回 {url, status, ms, bytes, content_type, body, cached, error}。"""
    os.makedirs(CACHE, exist_ok=True)
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    body_path = os.path.join(CACHE, key + ".body")
    meta_path = os.path.join(CACHE, key + ".json")

    rec = {"url": url, "requested_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "cached": False, "error": None}
    if not refresh and os.path.exists(body_path) and os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        with open(body_path, "rb") as f:
            body = f.read()
        rec.update(meta)
        rec.update({"body": body, "cached": True,
                    "requested_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
        return rec

    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            rec.update({"status": r.status,
                        "content_type": r.headers.get("Content-Type", ""),
                        "bytes": len(body), "ms": int((time.time() - t0) * 1000),
                        "body": body})
    except urllib.error.HTTPError as e:
        rec.update({"status": e.code, "content_type": "", "bytes": 0,
                    "ms": int((time.time() - t0) * 1000), "body": b"",
                    "error": "HTTPError %s" % e.code})
        return rec
    except Exception as e:                          # noqa: BLE001
        rec.update({"status": None, "content_type": "", "bytes": 0,
                    "ms": int((time.time() - t0) * 1000), "body": b"",
                    "error": "%s: %s" % (type(e).__name__, e)})
        return rec

    meta = {k: v for k, v in rec.items() if k != "body"}
    with open(body_path, "wb") as f:
        f.write(rec["body"])
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return rec


# ==================== 采集：真实解析 + 真实领域过滤 ====================
def fetch_source(spec, limit, timeout=20, refresh=False):
    import bot
    rec = http_get(spec["feed_url"], timeout=timeout, refresh=refresh)
    out = {"source_id": spec["source_id"], "feed_url": spec["feed_url"],
           "domain": spec["domain"], "source_scope": spec["source_scope"],
           "http": {k: rec.get(k) for k in
                    ("status", "ms", "bytes", "content_type", "cached",
                     "requested_at", "error")},
           "items_raw": [], "items_kept": [], "parse_error": None,
           "duplicates": 0}
    if not rec.get("body"):
        out["parse_error"] = rec.get("error") or "EMPTY_BODY"
        return out
    try:
        items = bot._parse_feed_items(rec["body"], spec["feed_url"])
    except Exception as e:                          # noqa: BLE001
        out["parse_error"] = "%s: %s" % (type(e).__name__, e)
        return out
    for it in items:
        # bot 的解析器给的是 link，而 evidence.build_records / 桥接的
        # _lookup_item 认的是 url。两个字段都留着，别在别处再转换一次 ——
        # 上一轮就是因为漏了这一步，build_records 全部按空 URL 丢弃，事件簇为 0。
        if not it.get("url"):
            it["url"] = it.get("link") or ""
        it.setdefault("domain", spec["domain"])
        it.setdefault("feed_origin", spec["feed_url"])
    seen, dedup = set(), 0
    for it in items:
        k = (it.get("link") or it.get("url") or "").strip()
        if k and k in seen:
            dedup += 1
            continue
        seen.add(k)
    out["duplicates"] = dedup
    out["items_raw"] = items[:limit] if limit else items
    try:
        kept = bot._filter_items_by_sport(out["items_raw"], spec["feed_url"],
                                          scope=spec["source_scope"],
                                          label=spec["source_id"],
                                          item_check=spec.get("item_check"))
    except Exception as e:                          # noqa: BLE001
        out["parse_error"] = "SPORT_FILTER %s: %s" % (type(e).__name__, e)
        kept = []
    out["items_kept"] = kept
    return out


# ==================== 聚类 + 真 verdict ====================
def cluster_events(all_items, max_events=0):
    """用真实函数把条目聚成事件簇：evidence.same_event。

    这里不用 AI，也不用「标题相同」这种土办法 —— 与生产用的是同一个函数。
    注意 same_event 返回 (bool, 原因) 二元组：非空元组恒为真，
    直接 `if same_event(...)` 会把全部条目并成一个事件（已踩过）。
    """
    import evidence as EV
    records = EV.build_records(all_items)
    clusters, used = [], set()
    for i, rec in enumerate(records):
        if i in used:
            continue
        group = [rec]
        used.add(i)
        for j in range(i + 1, len(records)):
            if j in used:
                continue
            ok, _why = EV.same_event(rec, records[j])
            if ok:
                group.append(records[j])
                used.add(j)
        clusters.append(group)
    if max_events:
        clusters = clusters[:max_events]
    return clusters


def build_prod_event(cluster):
    """把事件簇变成 record_scan 要的那个 dict —— 每个值都来自真函数。

    与 bot.py:4807 的区别只有一处：补上了 independent_groups（P5-01 未授权），
    因为 D 线要验证的正是「组数能否一路到达 events 表」。
    报告里对这一点单独标注，不冒充已经修好 P5-01。
    """
    import evidence as EV
    import state_store as SS
    anchor = cluster[0]
    verdict = EV.evaluate(anchor["url"], cluster, related_records=cluster)
    url = anchor["url"]
    title = anchor["title"] or ""
    return {
        "event_id": SS.event_id_for(url, title),
        "title": title,                       # ARTICLE_TITLE：AI 改写 NOT_EXECUTED
        "article_title": title,
        "evidence_status": verdict["status"],
        "evidence_sources_count": verdict["count"],
        "evidence_url": url,
        "event_fingerprint": SS.event_fingerprint(title, url),
        "event_type": EV.primary_event_type(title),
        "evidence_refs": [{"url": r["url"]} for r in cluster],
        "domains": sorted({r["domain"] for r in cluster if r.get("domain")}),
        "independent_groups": verdict["count"],
    }, verdict


# ==================== 主流程 ====================
def run(source_ids, limit=10, timeout=20, refresh=False, max_events=0,
        audit_hook=None, db_path=None):
    """跑一遍真实链路，返回逐级统计 + 拒绝明细 + 追溯样本。"""
    import feed_registry as FR
    import intel_bridge as IB
    import intel_store as S
    import claims as C

    by_id = {f["source_id"]: f for f in FR.FEEDS}
    missing = [s for s in source_ids if s not in by_id]
    if missing:
        raise SystemExit("注册表里没有这些来源：%s" % missing)

    tmp = tempfile.mkdtemp(prefix="fio_p7_replay_")
    db = db_path or os.path.join(tmp, "replay.db")
    os.environ.update({"FIO_INTEL_BRIDGE_ENABLED": "1",
                       "FIO_INTEL_CLAIMS_ENABLED": "1",
                       "FIO_INTEL_ENTITIES_ENABLED": "1",
                       "FIO_INTEL_SIGNALS_ENABLED": "1",
                       "FIO_INTEL_DB_PATH": db})

    sources = [fetch_source(by_id[s], limit, timeout, refresh) for s in source_ids]

    all_items = []
    for s in sources:
        all_items.extend(s["items_kept"])

    clusters = cluster_events(all_items, max_events=max_events)

    store = S.open_store(db)
    # 预算要按「轮数 × 池大小」放宽：Bridge 的 attempted 是**跨轮累计**的，
    # 30 个事件 × 35 条候选会超过默认单轮预算，那会让 limited 变成假象，
    # 把「预算用完」当成「没有证据」。这里显式放大，并在结果里带出预算数字。
    bridge = IB.Bridge(db_path=db, max_writes=max(2000, len(all_items) * (len(clusters) + 1) * 2))
    bridge.open()
    results = []
    try:
        for cluster in clusters:
            prod_event, verdict = build_prod_event(cluster)
            # 生产口径（bot.py:4552-4568）：program_records = 本轮候选 + 24h 池的**全量**，
            # 不是按事件裁剪后的子集。上一版回放把它裁成事件簇，于是拒绝几乎消失 ——
            # 那是工具把问题藏起来了，不是链路变好了。
            items = [{"url": r["url"], "title": r["title"], "desc": r["desc"],
                      "publisher": "", "domain": r["domain"],
                      "feed_origin": r["feed_origin"]} for r in all_items]
            # 生产每轮只写一条 Claim，文本取 article_title（bot.py:4828-4830）。
            anchor = cluster[0]
            built = [C.build(prod_event["article_title"], anchor.get("desc", ""),
                             publisher="", domain=anchor.get("domain", ""))]
            err_mark = len(bridge.stats["errors"])
            skip_mark = bridge.stats.get("relationships_skipped", 0)
            bridge.record_scan(prod_event, items)
            bridge.record_claims(prod_event["event_id"], built, items)
            results.append({
                "event_id": prod_event["event_id"],
                "title": prod_event["title"][:90],
                "n_records": len(cluster),
                "pool": len(items),
                "evidence_status": prod_event["evidence_status"],
                "independent_groups": prod_event["independent_groups"],
                "claim_keys": [b["claim_key"] for b in built],
                "new_errors": [dict(e) for e in bridge.stats["errors"][err_mark:]],
                "rel_skipped": bridge.stats.get("relationships_skipped", 0) - skip_mark,
            })
        stats = {k: (v if not isinstance(v, (list, dict)) else
                     (len(v) if isinstance(v, list) else dict(v)))
                 for k, v in bridge.stats.items()}
        errors = [dict(e) for e in bridge.stats.get("errors") or []]
    finally:
        bridge.close()

    chain = stage_counts(store)
    trace = trace_samples(store, n=10)
    store.close()

    return {"db_path": db, "sources": sources, "items_total": len(all_items),
            "clusters": results, "stats": stats, "errors": errors,
            "chain": chain, "trace": trace,
            "audit": getattr(audit_hook, "rows", None) if audit_hook else None}


# ==================== 逐级统计 ====================
_TABLES = ["sources", "raw_items", "events", "claims", "evidence",
           "entities", "event_entities", "relationships", "event_claims",
           "signals", "entity_aliases"]


def stage_counts(store):
    out = {}
    for t in _TABLES:
        try:
            out[t] = store._conn.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
        except Exception:                           # noqa: BLE001
            out[t] = None
    return out


def trace_samples(store, n=10):
    """从 Signal 反向追：signal → event → claim → evidence → raw_item → source。

    只读，不补任何中间表。追不到就如实返回断点。
    """
    rows = store._conn.execute(
        "SELECT signal_id, signal_type, related_events FROM signals "
        "ORDER BY rowid LIMIT ?", (n,)).fetchall()
    out = []
    for r in rows:
        ev_ids = json.loads(r["related_events"] or "[]")
        item = {"signal_id": r["signal_id"], "signal_type": r["signal_type"],
                "related_events": ev_ids, "event": None, "claim": None,
                "evidence": None, "raw_item": None, "source": None,
                "break_at": None}
        ev_id = ev_ids[0] if ev_ids else None
        ev = store._conn.execute("SELECT * FROM events WHERE event_id=?",
                                 (ev_id,)).fetchone() if ev_id else None
        if ev:
            item["event"] = ev["event_id"]
        else:
            item["break_at"] = "EVENT"
            out.append(item)
            continue
        cl = store._conn.execute(
            "SELECT * FROM claims WHERE event_id=? LIMIT 1", (ev_id,)).fetchone()
        if cl:
            item["claim"] = cl["claim_id"]
        else:
            item["break_at"] = "CLAIM"
            out.append(item)
            continue
        ed = store._conn.execute(
            "SELECT * FROM evidence WHERE claim_id=? LIMIT 1",
            (cl["claim_id"],)).fetchone()
        if ed:
            item["evidence"] = ed["evidence_id"]
            item["raw_item"] = ed["raw_id"]
            src = store._conn.execute(
                "SELECT * FROM sources WHERE source_id=?",
                (ed["source_id"],)).fetchone() if ed["source_id"] else None
            if src:
                item["source"] = src["source_id"]
            else:
                item["break_at"] = "SOURCE"
        else:
            item["break_at"] = "EVIDENCE"
        out.append(item)
    return out
