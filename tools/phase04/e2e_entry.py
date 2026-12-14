"""FIO-PHASE-04 入口驱动端到端：可复跑诊断脚本（不是单元测试）。

用法：
    set FIO_INTEL_BRIDGE_ENABLED=1 等（见下），然后
    python tools/phase04/e2e_entry.py [db_path]

它做一件测试也能做的事，但目的是**人工复核**：把真实入口
`bot.run_scan_mode` 跑一轮，逐阶段打印「进了多少、出了多少、写了什么 ID」，
然后对库做一遍关系核对，最后把 [INTEL_STATS] 原样打出来。

为什么这个脚本不 import tests/phase04/_entry_harness.py：
工具不应依赖测试支撑（测试可以随批次重写，工具要能长期跑）。
两边形状刻意保持一致：同样只桩四类外部依赖（RSS / AI / 投递 / state 落盘），
其余全走真实业务函数，并把 `bot.requests` 换成碰一下就抛的代理。

不发送任何真实 Telegram 消息，不写任何真实 state.json。
"""

import contextlib
import io
import json
import os
import sys
import tempfile

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

import bot
import intake_trace
import state_store as store

FEED_BBC = "https://feeds.bbci.co.uk/sport/football/rss.xml"
FEED_SUN = "https://www.thesun.co.uk/sport/football/feed/"

ITEMS = [
    {"link": "https://www.bbc.co.uk/sport/football/1",
     "title": "Chelsea sack Enzo Maresca as head coach", "publisher": "BBC Sport",
     "desc": "Chelsea have sacked Enzo Maresca.",
     "published": "2026-11-17T06:00:00+00:00", "feed_origin": FEED_BBC},
    {"link": "https://www.thesun.co.uk/sport/football/2",
     "title": "Chelsea confirm Enzo Maresca sacking", "publisher": "The Sun",
     "desc": "Chelsea confirmed the sacking of Enzo Maresca.",
     "published": "2026-11-17T06:10:00+00:00", "feed_origin": FEED_SUN},
]

MODEL = {
    "has_valid_news": True, "event_title": "切尔西解雇主帅马雷斯卡", "sport": "football",
    "sport_category": "football", "evidence_url": "https://www.bbc.co.uk/sport/football/1",
    "evidence_status": "SINGLE_SOURCE", "fact_summary": "切尔西解雇了主教练马雷斯卡。",
    "draft_a": "切尔西俱乐部今日正式宣布解除主教练马雷斯卡的职务，这一决定在球队近期战绩低迷之后作出。",
    "draft_b": "马雷斯卡不再担任切尔西主帅，俱乐部已确认这一变动，接任者尚未公布。",
    "draft_c": "斯坦福桥方面确认换帅，马雷斯卡离任，球队将由临时教练组带队。",
    "var_rating": "⚡【闪电突袭·跟队独家】",
    "cover_blueprint": "深蓝主视觉，中央为斯坦福桥球场剪影",
    "image_prompt": "a football stadium at night, blue tones",
    "banner_overlay_text": "切尔西换帅", "var_reason": "跟队记者独家确认",
    "event_type": "APPOINTMENT", "source_claims": [], "evidence_conflict": False,
    "grounding_records": [{"url": "https://www.bbc.co.uk/sport/football/1",
                            "title": "Chelsea sack Enzo Maresca as head coach",
                            "publisher": "BBC Sport"}],
}


class _NetBomb:
    def __getattr__(self, name):
        raise RuntimeError("诊断脚本发生了真实网络调用：requests." + name)


def main(argv):
    db = argv[1] if len(argv) > 1 else os.path.join(
        tempfile.mkdtemp(prefix="p4e2e_"), "intel.db")
    os.environ.setdefault("FIO_INTEL_DB_PATH", db)
    print("[ENV] FIO_INTEL_DB_PATH =", os.environ.get("FIO_INTEL_DB_PATH"))
    for k in ("FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
              "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_SIGNALS_ENABLED",
              "FIO_INTEL_TRACE_ENABLED"):
        print("[ENV] %-30s = %r" % (k, os.environ.get(k)))

    delivered = []

    def fake_fetch(trace=None, body_fetcher=None):
        t = intake_trace.IntakeTrace()
        bot._LAST_INTAKE_TRACE = t
        kept = []
        by_feed = {}
        for it in ITEMS:
            by_feed.setdefault(it["feed_origin"], []).append(it)
        for url, its in by_feed.items():
            before = len(its)
            got = bot._filter_items_by_sport(list(its), url, trace=t)
            print("[STAGE] 领域过滤 %s：%d → %d" % (url, before, len(got)))
            kept.extend(got)
        before = len(kept)
        kept, unknown = bot._filter_by_freshness(kept, 96, require_published=False, trace=t)
        print("[STAGE] 时效过滤：%d → %d（未标明时间 %d）" % (before, len(kept), unknown))
        return kept, {FEED_BBC: 200, FEED_SUN: 200}

    def fake_eval(blob, is_morning=False, state=None):
        return dict(MODEL), ""

    def fake_deliver(state, event, card):
        store.transition(event, store.DELIVERED)
        event["message_ids"] = ["mid_diag"]
        delivered.append(event.get("event_id"))
        print("[DELIVER] 投递桩：event_id=%s 卡片 %d 字" % (event.get("event_id"), len(card)))
        return True, ["mid_diag"], ""

    saved = {k: getattr(bot, k) for k in
             ("fetch_rss_sources", "evaluate_with_gemini", "save_state",
              "log_telemetry", "_deliver_card", "IMPORTANCE_SORT", "requests")}
    try:
        bot.fetch_rss_sources = fake_fetch
        bot.evaluate_with_gemini = fake_eval
        bot.save_state = lambda s: None
        bot.log_telemetry = lambda *a, **k: None
        bot._deliver_card = fake_deliver
        bot.IMPORTANCE_SORT = False
        bot.requests = _NetBomb()
        state = store.ensure_shape({})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = bot.run_scan_mode(state, "2026-11-17T09:00:00+00:00")
        out = buf.getvalue()
    finally:
        for k, v in saved.items():
            setattr(bot, k, v)

    print("[ENTRY] run_scan_mode 退出码 =", rc, "｜投递次数 =", len(delivered))
    for line in out.splitlines():
        if line.startswith(("[INFO]", "[WARN]", "[SKIP]", "[SUCCESS]", "[INTEL_STATS]")):
            print(line)

    if not os.path.exists(os.environ["FIO_INTEL_DB_PATH"]):
        print("[DB] 没有建库（桥接开关关闭时会这样）")
        return 0

    import intel_store as S
    st = S.open_store(os.environ["FIO_INTEL_DB_PATH"])
    print("\n[DB] 表行数：")
    for t in ("sources", "raw_items", "events", "claims", "evidence",
              "event_entities", "entities", "relationships", "signals", "stage_runs"):
        print("   %-16s %d" % (t, st._conn.execute(
            "SELECT COUNT(*) FROM " + t).fetchone()[0]))

    print("\n[DB] 事件：")
    for e in st.events():
        print("   event_id=%s title=%s status=%s" % (
            e["event_id"], e["title"][:40], e["evidence_status"]))
        print("   entities:", [(x["canonical_name"], x["role"])
                               for x in st.entities_for_event(e["event_id"])])
        for c in st.claims_for_event(e["event_id"]):
            print("   claim:", c["claim_id"], c["claim_type"], c["claim_text"][:40])
            print("     evidence:", [(x["evidence_id"], x["stance"], x["raw_id"])
                                     for x in st.evidence_for_claim(c["claim_id"])])
            print("     entities(派生):", [x["canonical_name"]
                                          for x in st.entities_for_claim(c["claim_id"])])
        print("   signals:", [(s["signal_type"], s["related_events"])
                              for s in st.signals_for_event(e["event_id"])])

    print("\n[DB] 关系：")
    for r in st.relationships():
        print("   %s(%s → %s) status=%s evidence=%d" % (
            r["predicate"], r["subject_id"], r["object_id"],
            r["verification_status"], len(r["evidence_refs"])))

    print("\n[CHECK] 关系完整性：")
    bad = 0
    for e in st.events():
        for x in st.entities_for_event(e["event_id"]):
            if not st.get_entity(x["entity_id"]):
                print("   !! event_entities 悬挂:", x["entity_id"])
                bad += 1
    for r in st.relationships():
        for side in ("subject_id", "object_id"):
            if not st.get_entity(r[side]):
                print("   !! relationships 悬挂:", r[side])
                bad += 1
    for ev in st._conn.execute("SELECT evidence_id, raw_id, source_id FROM evidence"):
        if not st.get_raw_item(ev["raw_id"]):
            print("   !! evidence 悬挂 raw_id:", ev["raw_id"])
            bad += 1
        if not st.get_source(ev["source_id"]):
            print("   !! evidence 悬挂 source_id:", ev["source_id"])
            bad += 1
    for c in st._conn.execute("SELECT claim_id, event_id FROM claims"):
        if c["event_id"] and not st.get_event(c["event_id"]):
            print("   !! claims 悬挂 event_id:", c["event_id"])
            bad += 1
    print("   悬挂项数量 =", bad)
    st.close()
    return 0 if (rc == 0 and bad == 0) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
