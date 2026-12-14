"""FIO-PHASE-07 D 线｜真实链路逐级统计与追溯（FIO-P7-D-REAL-INTEL-REPLAY-01）。

本工具只做「统计与呈现」，不写任何业务字段：
    Event 标题 / evidence_status / independent_groups / Relationship / Signal
全部由 replay_engine 调真实业务函数得出。标题是唯一替代品
（生产用 AI 改写，本批不调付费 AI），报告里标 ARTICLE_TITLE + NOT_EXECUTED。

输出三段：
  一、逐级十阶段：输入 / 输出 / 成功 / 拒绝 / 失败 / 原因 / ID 完整性
  二、ID 关联完整性：9 项悬挂检查（与 PHASE-06 同一套口径，便于对比）
  三、追溯：随机抽 10 条 Signal，反向走到 Source；走不通就报断点
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for p in (REPO, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import replay_engine as R                                  # noqa: E402

DANGLING = {
    "claims.event_id": ("SELECT COUNT(*) FROM claims c LEFT JOIN events e "
                        "ON e.event_id=c.event_id WHERE e.event_id IS NULL"),
    "evidence.claim_id": ("SELECT COUNT(*) FROM evidence v LEFT JOIN claims c "
                          "ON c.claim_id=v.claim_id WHERE c.claim_id IS NULL"),
    "evidence.raw_id": ("SELECT COUNT(*) FROM evidence v LEFT JOIN raw_items r "
                        "ON r.raw_id=v.raw_id WHERE r.raw_id IS NULL"),
    "evidence.source_id": ("SELECT COUNT(*) FROM evidence v LEFT JOIN sources s "
                           "ON s.source_id=v.source_id WHERE s.source_id IS NULL"),
    "event_entities.entity_id": ("SELECT COUNT(*) FROM event_entities ee LEFT JOIN entities e "
                                 "ON e.entity_id=ee.entity_id WHERE e.entity_id IS NULL"),
    "event_entities.event_id": ("SELECT COUNT(*) FROM event_entities ee LEFT JOIN events e "
                                "ON e.event_id=ee.event_id WHERE e.event_id IS NULL"),
    "relationships.subject_id": ("SELECT COUNT(*) FROM relationships r LEFT JOIN entities e "
                                 "ON e.entity_id=r.subject_id WHERE e.entity_id IS NULL"),
    "relationships.object_id": ("SELECT COUNT(*) FROM relationships r LEFT JOIN entities e "
                                "ON e.entity_id=r.object_id WHERE e.entity_id IS NULL"),
    "signals.related_events": None,   # JSON 字段，单独算
}


def dangling(store):
    out = {}
    for k, sql in DANGLING.items():
        if sql is None:
            rows = store._conn.execute(
                "SELECT related_events FROM signals").fetchall()
            bad = 0
            for r in rows:
                for ev in json.loads(r["related_events"] or "[]"):
                    if not store._conn.execute(
                            "SELECT 1 FROM events WHERE event_id=?", (ev,)).fetchone():
                        bad += 1
                        break
            out[k] = bad
        else:
            out[k] = store._conn.execute(sql).fetchone()[0]
    return out


def main():
    srcs = ("bbc_football", "skysports_news", "thesun_football",
            "dailymail_football")
    res = R.run(list(srcs), limit=10, timeout=20)

    import intel_store as S
    store = S.open_store(res["db_path"])
    try:
        dg = dangling(store)
        rel_rows = store._conn.execute(
            "SELECT COUNT(*) FROM relationships").fetchone()[0]
        rel_skip_detail = {}
        for e in res["errors"]:
            if "RELATION" in str(e.get("kind")):
                k = str(e.get("detail"))[:60]
                rel_skip_detail[k] = rel_skip_detail.get(k, 0) + 1
    finally:
        store.close()

    ch, st = res["chain"], res["stats"]
    print("=" * 108)
    print("真实链路逐级统计（真实 GET + 真实业务函数 + 独立 SQLite）")
    print("=" * 108)
    print("数据库：%s" % res["db_path"])
    print()
    print("一、来源（REAL_GET_VERIFIED）")
    print("-" * 108)
    print("%-18s %-6s %7s %6s %-24s %6s %6s"
          % ("source_id", "HTTP", "bytes", "ms", "content-type", "原始", "过滤后"))
    for s in res["sources"]:
        h = s["http"]
        print("%-18s %-6s %7s %6s %-24s %6s %6s"
              % (s["source_id"], h.get("status") or "-", h.get("bytes") or 0,
                 h.get("ms") or 0, (h.get("content_type") or "-")[:24],
                 len(s["items_raw"]), len(s["items_kept"])))
    raw_total = sum(len(s["items_raw"]) for s in res["sources"])
    kept_total = sum(len(s["items_kept"]) for s in res["sources"])
    print("-" * 108)
    print("合计：原始 %d ｜ 足球过滤后 %d ｜ 剔除 %d ｜ 重复 %d"
          % (raw_total, kept_total, raw_total - kept_total,
             sum(s["duplicates"] for s in res["sources"])))
    print()

    print("二、逐级十阶段")
    print("-" * 108)
    print("%-4s %-16s %8s %8s %8s %8s %8s  %s"
          % ("#", "阶段", "输入", "输出", "成功", "拒绝", "失败", "说明"))
    print("-" * 108)
    stages = [
        ("1", "Source", len(srcs), len([s for s in res["sources"]
                                        if s["http"].get("status") == 200]),
         len([s for s in res["sources"] if s["http"].get("status") == 200]), 0, 0,
         "真实 GET"),
        ("2", "RawItem", raw_total, ch["raw_items"], ch["raw_items"],
         raw_total - ch["raw_items"], 0, "解析 + URL 去重"),
        ("3", "正文抽取", 0, 0, 0, 0, 0,
         "NOT_EXECUTED：采集只取 RSS summary，未实现正文抓取"),
        ("4", "足球过滤", raw_total, kept_total, kept_total, raw_total - kept_total,
         0, "sport_scope 判定"),
        ("5", "Claim", kept_total, ch["claims"], ch["claims"],
         st.get("claim_skipped", 0), st.get("claim_build_failed", 0),
         "claims.build 规则抽取（AI 抽取 NOT_EXECUTED）"),
        ("6", "Evidence", st.get("attempted", 0), ch["evidence"], ch["evidence"],
         st.get("evidence_skipped", 0), st.get("evidence_write_failed", 0),
         "EVIDENCE_NO_BASIS 见 A 线报告"),
        ("7", "Event", len(res["clusters"]), ch["events"], ch["events"], 0,
         st.get("event_write_failed", 0), "指纹去重后写入"),
        ("8", "Entity", st.get("entities_attempted", 0), ch["entities"],
         st.get("entities_linked", 0), st.get("entities_unresolved", 0),
         st.get("entity_link_failed", 0), "别名表解析"),
        ("9", "Relationship", st.get("relationships_attempted", 0), rel_rows,
         rel_rows, st.get("relationships_skipped", 0),
         st.get("relationships_failed", 0), "谓词未映射 → 全部跳过（B 线）"),
        ("10", "Signal", ch["claims"], ch["signals"], ch["signals"], 0, 0,
         "信号引擎规则触发"),
    ]
    for row in stages:
        print("%-4s %-16s %8s %8s %8s %8s %8s  %s" % row)
    print("-" * 108)
    print()
    print("桥接统计原始值（未经整理）")
    print("  %s" % json.dumps(
        {k: v for k, v in st.items()
         if isinstance(v, (int, float, bool))}, ensure_ascii=False))
    print()

    print("三、ID 关联完整性（9 项悬挂检查）")
    print("-" * 108)
    total = 0
    for k, v in dg.items():
        total += v
        print("  %-28s %s" % (k, ("OK 0" if v == 0 else "悬挂 %d" % v)))
    print("  %-28s %s" % ("合计", total))
    print("  注：relationships 表无外键，悬挂不报错 —— 这是 P5-02 的同类问题")
    print()

    print("四、关系跳过原因（来自 errors 明细，受 _MAX_ERRORS=200 限制）")
    print("-" * 108)
    if not rel_skip_detail:
        print("  （errors 里没有 RELATIONSHIP_SKIPPED 明细 —— 明细被其它类型占满）")
    for k, v in sorted(rel_skip_detail.items(), key=lambda x: -x[1])[:8]:
        print("  %-60s %d" % (k, v))
    print()

    print("五、追溯：10 条 Signal 反向走到 Source")
    print("-" * 108)
    print("%-22s %-20s %-16s %-18s %-20s %-18s %s"
          % ("signal_id", "type", "event", "claim", "evidence", "raw_item", "source"))
    for t in res["trace"]:
        print("%-22s %-20s %-16s %-18s %-20s %-18s %s"
              % (t["signal_id"], t["signal_type"], (t["event"] or "-")[:14],
                 (t["claim"] or "-")[:16], (t["evidence"] or "-")[:18],
                 (t["raw_item"] or "-")[:16], t["source"] or "-"))
    broken = [t for t in res["trace"] if t["break_at"]]
    print("-" * 108)
    print("断链条数：%d / %d" % (len(broken), len(res["trace"])))
    for t in broken:
        print("  断在 %-10s signal=%s" % (t["break_at"], t["signal_id"]))
    print()
    print("六、事件簇明细（含 independent_groups，来自 evidence.evaluate）")
    print("-" * 108)
    for c in res["clusters"][:12]:
        print("  %-14s recs=%-3d %-28s groups=%d  %s"
              % (c["event_id"], c["n_records"], c["evidence_status"],
                 c["independent_groups"], c["title"][:44]))
    print("  … 共 %d 个事件簇" % len(res["clusters"]))
    print()
    print("---- JSON ----")
    print(json.dumps({"chain": ch, "stats": st, "dangling": dg,
                      "trace": res["trace"],
                      "clusters": [{k: v for k, v in c.items() if k != "new_errors"}
                                   for c in res["clusters"]]},
                     ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
