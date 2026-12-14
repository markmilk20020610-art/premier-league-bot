"""FIO-PHASE-06 C 线｜真实来源只读回放（FIO-P6-C-READONLY-REPLAY-01 / C3+C4）。

边界（逐条看清，报告里也按这张表写）：

  真实网络 GET      ✅ 是。urllib 直连 feed_registry 里的真实 URL，无 POST。
  真实 RSS 字节     ✅ 是。解析线上响应体，不是 fixture。
  真实业务函数      ✅ 是。bot._parse_feed_items / bot._filter_items_by_sport /
                        intel_bridge.Bridge.record_scan / record_claims /
                        claims.build / entities.derive_relationships。
  模拟 AI           ⚠️ 是。**没有**调任何大模型：事件标题、evidence_status、
                        事件类型由本脚本按第一条条目标题人工设定。
                        因此本轮「证据状态」不代表 AI 判定能力。
  模拟平台发送      ⚠️ 是。不投递、不发 Telegram、不写小红书/公众号。
  生产数据库        ❌ 否。库在临时目录，进程退出即删；生产 state.json 未读。

用法：
    python tools/phase06/replay_real_sources.py [--sources a,b,c] [--limit 10]
"""

import argparse
import datetime
import json
import os
import shutil
import sys
import tempfile
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import bot
import claims as C
import feed_registry as FR
import intel_bridge as IB
import intel_store as S

UA = "FIO-Phase06-ReadOnlyReplay/1.0 (+dev, no-write)"
DEFAULT_SOURCES = ("bbc_football", "skysports_news", "thesun_football")


def fetch(spec, timeout=20):
    req = urllib.request.Request(spec["feed_url"], headers={"User-Agent": UA})
    t0 = datetime.datetime.now(datetime.timezone.utc)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        meta = {"status": r.status, "bytes": len(body),
                "content_type": r.headers.get("Content-Type", ""),
                "requested_at": t0.isoformat(), "url": spec["feed_url"]}
    return body, meta


def entities_mapped_predicates():
    """relations 只认 CLAIM_TO_RELATION 里的谓词，这里读真实常量表。"""
    import entities as E
    return tuple(E.CLAIM_TO_RELATION.keys())


def norm(items):
    """published 可能是 datetime，桥接层要字符串。只做类型归一，不改内容。"""
    out = []
    for i in items:
        d = dict(i)
        p = d.get("published")
        if isinstance(p, datetime.datetime):
            d["published"] = p.isoformat()
        out.append(d)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default=",".join(DEFAULT_SOURCES))
    ap.add_argument("--limit", type=int, default=10)
    args = ap.parse_args()
    wanted = [s.strip() for s in args.sources.split(",") if s.strip()]
    by_id = {f["source_id"]: f for f in FR.FEEDS}

    tmp = tempfile.mkdtemp(prefix="fio_p6_replay_")
    db = os.path.join(tmp, "replay.db")
    # 只在本进程内生效、指向临时库，进程退出即失效。生产仓与生产 state.json 未触碰。
    os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
    os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "1"
    os.environ["FIO_INTEL_ENTITIES_ENABLED"] = "1"
    os.environ["FIO_INTEL_SIGNALS_ENABLED"] = "1"
    os.environ["FIO_INTEL_DB_PATH"] = db

    store = S.open_store(db)
    bridge = IB.Bridge(db_path=db)
    bridge.open()

    print("FIO-PHASE-06 C3/C4｜真实来源只读回放（多源合并）")
    print("=" * 112)
    print("回放时刻：%s" % datetime.datetime.now(datetime.timezone.utc).isoformat())
    print("来源数：%d ｜ 每源上限：%d 条" % (len(wanted), args.limit))
    print()
    per_source = []
    all_s2 = []
    pred_dist = {}
    skip_mark = 0
    MAPPED = set(entities_mapped_predicates())
    try:
        for sid in wanted:
            spec = by_id.get(sid)
            if spec is None:
                per_source.append({"source": sid, "error": "NOT_IN_REGISTRY"})
                continue
            try:
                body, meta = fetch(spec)
            except Exception as e:                  # noqa: BLE001
                per_source.append({"source": sid,
                                   "error": "%s: %s" % (type(e).__name__, e)})
                print("[%s] GET 失败：%s: %s" % (sid, type(e).__name__, e))
                continue
            items = norm(bot._parse_feed_items(body, spec["feed_url"]))
            for i in items:
                pv = C.predicate_of(i.get("title") or "", i.get("desc") or "") or "(空)"
                pred_dist[pv] = pred_dist.get(pv, 0) + 1
            kept = bot._filter_items_by_sport(items, spec["feed_url"],
                                              scope=spec["source_scope"],
                                              label=sid,
                                              item_check=spec.get("item_check"))
            picked = kept[:args.limit]
            if not picked:
                per_source.append({"source": sid, "meta": meta, "parsed": len(items),
                                   "kept": len(kept), "picked": 0,
                                   "note": "过滤后无足球条目"})
                print("[%s] %d→0 条，跳过" % (sid, len(items)))
                continue

            first = picked[0]
            ev_id = "evt_p6_" + sid
            prod_event = {
                "event_id": ev_id,
                "title": first.get("title") or "",
                "article_title": first.get("title") or "",
                "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",   # 人工设定
                "evidence_url": first.get("link") or "",
                "event_fingerprint": "p6-" + sid + "-" + (first.get("link") or "")[-20:],
                "event_type": C.claim_type(first.get("title") or ""),
                "evidence_refs": [{"url": i.get("link"),
                                   "publisher": i.get("publisher"),
                                   "title": i.get("title")} for i in picked],
                "domains": sorted({i.get("publisher") or "" for i in picked}),
            }
            err_mark = len(bridge.stats["errors"])
            st1 = bridge.record_scan(prod_event, picked, observed_at=meta["requested_at"])
            claim_dicts = [C.build(i.get("title") or "", i.get("desc") or "",
                                   publisher=i.get("publisher") or "",
                                   domain=i.get("domain") or "")
                           for i in picked]
            st2 = bridge.record_claims(ev_id, claim_dicts, picked,
                                       observed_at=meta["requested_at"])
            # 只取**本轮新增**的错误条目。桥接 stats 是累计量，
            # 直接把 st2 存起来会重复计数（4 个源就会 ×4）。
            new_errs = list(bridge.stats["errors"][err_mark:])
            all_s2.append({"st": dict(st2), "errs": new_errs,
                           "skipped_this_round": st2.get("relationships_skipped", 0) - skip_mark})
            skip_mark = st2.get("relationships_skipped", 0)
            per_source.append({
                "source": sid, "meta": meta, "parsed": len(items),
                "kept": len(kept), "picked": len(picked),
                "scan": {k: st1.get(k) for k in ("attempted", "written", "deduped",
                                                 "failed", "resolved_event_id")},
                "claims": {k: st2.get(k) for k in ("attempted", "written", "deduped",
                                                   "failed", "entities_linked",
                                                   "relationships_written",
                                                   "relationships_skipped",
                                                   "relationships_failed",
                                                   "signals_attempted",
                                                   "signals_created")},
                "samples": [(i.get("title") or "")[:62] for i in picked[:3]],
            })
            print("[%s] %d→%d 条 ｜ 断言 %s/%s ｜ 实体 %s ｜ 关系 %s(跳过 %s) ｜ 信号 %s"
                  % (sid, len(items), len(picked),
                     st2.get("written"), st2.get("attempted"),
                     st2.get("entities_linked"), st2.get("relationships_written"),
                     st2.get("relationships_skipped"), st2.get("signals_created")))

        # ---- C4：八级可追溯性 ----
        sources = store._conn.execute("SELECT * FROM sources").fetchall()
        raw = store._conn.execute("SELECT * FROM raw_items").fetchall()
        clm = store._conn.execute("SELECT * FROM claims").fetchall()
        evd = store._conn.execute("SELECT * FROM evidence").fetchall()
        evt = store._conn.execute("SELECT * FROM events").fetchall()
        ent = store._conn.execute("SELECT * FROM entities").fetchall()
        rel = store._conn.execute("SELECT * FROM relationships").fetchall()
        sig = store._conn.execute("SELECT * FROM signals").fetchall()

        stages = [
            ("Source", len(sources), all(r["source_id"] for r in sources),
             "source_id 非空且可回指注册表"),
            ("RawItem", len(raw), all(r["raw_id"] and r["source_id"] for r in raw),
             "raw_id + source_id 齐备"),
            ("Claim", len(clm), all(r["claim_id"] and r["claim_key"] for r in clm),
             "claim_id + claim_key 齐备"),
            ("Evidence", len(evd), all(r["evidence_id"] and r["claim_id"] for r in evd),
             "evidence_id + claim_id 齐备"),
            ("Event", len(evt), all(r["event_id"] for r in evt), "event_id 齐备"),
            ("Entity", len(ent), all(r["entity_id"] for r in ent), "entity_id 齐备"),
            ("Relationship", len(rel),
             all(r["relationship_id"] and r["evidence_refs"] not in ("", "[]")
                 for r in rel),
             "relationship_id 齐备且 evidence_refs 非空"),
            ("Signal", len(sig),
             all(r["signal_id"] and r["idempotency_key"] for r in sig),
             "signal_id + idempotency_key 齐备"),
        ]

        print()
        print("%-14s %6s  %-6s %s" % ("阶段", "行数", "ID齐备", "判据"))
        print("-" * 112)
        for name, n, ok, why in stages:
            print("%-14s %6d  %-6s %s" % (name, n, "是" if ok else "否", why))
        print("-" * 112)

        breakpoint_stage = next((s[0] for s in stages if s[1] == 0), None)

        def q(sql):
            return store._conn.execute(sql).fetchone()[0]
        checks = {
            "evidence.claim 悬挂": q("SELECT COUNT(*) FROM evidence v LEFT JOIN claims c "
                                    "ON c.claim_id=v.claim_id WHERE c.claim_id IS NULL"),
            "evidence.raw 悬挂": q("SELECT COUNT(*) FROM evidence v LEFT JOIN raw_items r "
                                  "ON r.raw_id=v.raw_id WHERE r.raw_id IS NULL"),
            "claims.event 悬挂": q("SELECT COUNT(*) FROM claims c LEFT JOIN events e "
                                  "ON e.event_id=c.event_id WHERE e.event_id IS NULL"),
            "event_entities 悬挂": q("SELECT COUNT(*) FROM event_entities ee LEFT JOIN entities e "
                                     "ON e.entity_id=ee.entity_id WHERE e.entity_id IS NULL"),
            "relationships 端点悬挂": q(
                "SELECT (SELECT COUNT(*) FROM relationships r LEFT JOIN entities e "
                "ON e.entity_id=r.subject_id WHERE e.entity_id IS NULL) + "
                "(SELECT COUNT(*) FROM relationships r LEFT JOIN entities e "
                "ON e.entity_id=r.object_id WHERE e.entity_id IS NULL)"),
            "关系证据语义为空": q("SELECT COUNT(*) FROM relationships "
                                 "WHERE evidence_refs LIKE '%\"evidence_ids\": []%'"),
            "signals 无关联事件": q("SELECT COUNT(*) FROM signals WHERE related_events='[]'"),
        }
        print()
        print("语义级核对（数量对 ≠ 对得上）：")
        for k, v in checks.items():
            print("  %-22s %d %s" % (k, v, "" if v == 0 else "  ← 需关注"))

        agg = {}
        for rec in all_s2:
            for e in rec["errs"]:
                if "RELATION" in str(e.get("kind")):
                    d = str(e.get("detail"))
                    if " x" in d:
                        reason, n = d.rsplit(" x", 1)
                        try:
                            agg[reason] = agg.get(reason, 0) + int(n)
                        except ValueError:
                            agg[d] = agg.get(d, 0) + 1
                    else:
                        agg[d] = agg.get(d, 0) + 1
        total_pred = sum(pred_dist.values())
        hit = sum(v for k, v in pred_dist.items() if k in MAPPED)
        print()
        print("真实标题的谓词分布（%d 条）：" % total_pred)
        for k, v in sorted(pred_dist.items(), key=lambda x: -x[1]):
            mark = "" if k in MAPPED else "  ← 无关系映射"
            print("  %-22s %3d%s" % (k, v, mark))
        print("  命中已映射谓词：%d / %d = %.1f%%"
              % (hit, total_pred, (100.0 * hit / total_pred) if total_pred else 0))

        skipped_total = sum(r["skipped_this_round"] for r in all_s2)
        kind_cnt = {}
        for e in (bridge.stats.get("errors") or []):
            kind_cnt[e.get("kind")] = kind_cnt.get(e.get("kind"), 0) + 1
        print()
        print("errors 列表占用（上限 200）：共 %d 条" % len(bridge.stats.get("errors") or []))
        for k, v in sorted(kind_cnt.items(), key=lambda x: -x[1]):
            print("  %-24s %d" % (k, v))
        covered = sum(agg.values())
        print()
        print("未建边原因汇总（累计 skipped=%d，明细可归因=%d，丢失=%d）："
              % (skipped_total, covered, skipped_total - covered))
        if covered < skipped_total:
            print("  ← 差额来自 errors 列表被 ENTITY_CANDIDATE 占满 200 上限，")
            print("     后两轮的关系跳过明细根本没写进去（见上方占用分布）。")
        if not agg:
            print("  （无）")
        for k, v in sorted(agg.items(), key=lambda x: -x[1]):
            print("  - %-46s %d" % (k[:46], v))

        print()
        print("断点判定：%s" % (("链断在 %s" % breakpoint_stage) if breakpoint_stage
                                else "八级全部有数据，无结构性断点"))
        print()
        print("---- JSON ----")
        print(json.dumps({
            "replayed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "per_source": per_source,
            "stages": [{"stage": s[0], "rows": s[1], "ids_complete": s[2]} for s in stages],
            "breakpoint": breakpoint_stage,
            "semantic_checks": checks,
            "relation_skip_reasons": agg,
            "relationships_skipped": skipped_total,
            "skip_detail_covered": covered,
            "errors_kind_usage": kind_cnt,
            "predicate_distribution": pred_dist,
            "predicate_mapped_ratio": [hit, total_pred],
            "boundary": {"real_get": True, "real_bytes": True, "real_functions": True,
                         "simulated_ai": True, "simulated_delivery": True,
                         "production_db": False},
        }, ensure_ascii=False, indent=1, default=str))
    finally:
        try:
            bridge.close()
        except Exception:                           # noqa: BLE001
            pass
        store.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
