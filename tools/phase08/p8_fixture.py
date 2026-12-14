"""FIO-PHASE-08 P8-01｜同一夹具的修复前/后对照（FIO-P8-B-SAME-DOMAIN-FIX）。

为什么要有这个工具：单测能证明「新代码符合新规则」，但证明不了
「同一份输入在修复前后的结果差异」。任务书 §2.2-10 要求用**相同 Fixture**
比较 Evidence 总量、独立来源数、Claim 关联数量与错误关联数量，
所以这里把整条写入路径（record_scan → record_claims）跑一遍，只换实现：

    --before  用 backup/intel_bridge.py.before（PHP 07 交付时的实现）
    默认      用开发仓当前的 intel_bridge.py

两条路径共用同一个 intel_store / evidence / claims，数据落独立临时库，
不连开发库、不连生产库。

输出四组数：
    A. 行数口径：evidence 行数、按 basis 分布、Claim/Event 关联数
    B. 旧口径独立来源数：COUNT(DISTINCT independence_group)（域名字段）
    C. 新口径独立来源数：claim_independence()（语义分级 + 转载折叠）
    D. 逐条明细：每条证据的 basis / tier / independent / 组名
"""

import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for _p in (REPO, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
DELIV = r"D:\英超\deliverables\FIO-PHASE-08-EXECUTION-01"

BEFORE_SRC = os.path.join(DELIV, "backup", "intel_bridge.py.before")

FEED_BBC = "https://feeds.bbci.co.uk/sport/football/rss.xml"
FEED_MIRROR = "https://www.mirror.co.uk/sport/football/rss.xml"
FEED_SKY = "https://www.skysports.com/rss/12040"
FEED_SUN = "https://www.thesun.co.uk/sport/football/feed/"

# 夹具刻意复刻 PHASE-07 真实数据的四种形态，每一条都有明确用途：
#   1 原发稿（BBC）        → ORIGIN_TEXT + 同发布方 → SELF
#   2 同媒体另一篇无关稿     → SAME_DOMAIN        → CONTEXT
#   3 别的媒体一字不差转载   → ORIGIN_TEXT        → CONTENT，但与 1 同组 → 不算独立
#   4 真·异源同题（Sky）    → SUBJECT_MATCH     → CONTENT + 独立组 → 算 1 个独立来源
#   5 完全无关（Sun）       → 无依据            → 不挂证据（对照组）
ITEMS = [
    {"link": "https://www.bbc.co.uk/sport/football/p8-a",
     "title": "Chelsea sack Enzo Maresca as head coach",
     "publisher": "BBC Sport",
     "desc": "Chelsea have sacked Enzo Maresca after a poor run.",
     "published": "2026-11-18T06:00:00+00:00", "feed_origin": FEED_BBC},
    {"link": "https://www.bbc.co.uk/sport/football/p8-b",
     "title": "Arsenal go top after late winner at Everton",
     "publisher": "BBC Sport",
     "desc": "Arsenal moved to the top of the table.",
     "published": "2026-11-18T06:05:00+00:00", "feed_origin": FEED_BBC},
    {"link": "https://www.mirror.co.uk/sport/football/p8-c",
     "title": "Chelsea sack Enzo Maresca as head coach",
     "publisher": "Mirror Football",
     "desc": "Chelsea have sacked Enzo Maresca after a poor run.",
     "published": "2026-11-18T06:10:00+00:00", "feed_origin": FEED_MIRROR},
    {"link": "https://www.skysports.com/football/p8-d",
     "title": "Maresca exit: Chelsea start search for a successor",
     "publisher": "Sky Sports",
     "desc": "Chelsea have begun looking for a replacement after Enzo Maresca left the club.",
     "published": "2026-11-18T06:20:00+00:00", "feed_origin": FEED_SKY},
    {"link": "https://www.theguardian.com/football/p8-f",
     "title": "Enzo Maresca departs Chelsea after 18 months",
     "publisher": "The Guardian",
     "desc": "Chelsea confirmed the departure of their head coach on Tuesday.",
     "published": "2026-11-18T06:25:00+00:00", "feed_origin": FEED_MIRROR},
    {"link": "https://www.thesun.co.uk/sport/football/p8-e",
     "title": "Strictly star reveals secret feud with judge",
     "publisher": "The Sun",
     "desc": "A celebrity has spoken out about backstage tension.",
     "published": "2026-11-18T06:30:00+00:00", "feed_origin": FEED_SUN},
]

EVENT = {"event_id": "ev_p8_fixture",
         "title": "Chelsea sack Enzo Maresca as head coach",
         "article_title": "Chelsea sack Enzo Maresca as head coach",
         "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
         "evidence_url": ITEMS[0]["link"],
         "event_fingerprint": "p8fixture",
         "event_type": "APPOINTMENT",
         "evidence_refs": [{"url": it["link"], "title": it["title"]} for it in ITEMS],
         "domains": ["bbc.co.uk", "mirror.co.uk", "skysports.com", "thesun.co.uk"]}

CLAIMS = [{"title": ITEMS[0]["title"],
           "desc": ITEMS[0]["desc"],
           "publisher": "BBC Sport",
           "domain": "bbc.co.uk"}]


def _load_before():
    """把 PHASE-07 时的实现放进 sys.path 首位，让 `import intel_bridge` 命中它。"""
    if not os.path.isfile(BEFORE_SRC):
        raise SystemExit("缺少修复前实现：%s" % BEFORE_SRC)
    tmp = tempfile.mkdtemp(prefix="p8_before_")
    shutil.copy2(BEFORE_SRC, os.path.join(tmp, "intel_bridge.py"))
    sys.path.insert(0, tmp)
    return tmp


def main():
    before = "--before" in sys.argv
    tmp_mod = _load_before() if before else ""
    for k, v in (("FIO_INTEL_BRIDGE_ENABLED", "1"), ("FIO_INTEL_CLAIMS_ENABLED", "1"),
                 ("FIO_INTEL_ENTITIES_ENABLED", "0"), ("FIO_INTEL_SIGNALS_ENABLED", "0"),
                 ("FIO_INTEL_MAX_WRITES", "200")):
        os.environ[k] = v

    tmp = tempfile.mkdtemp(prefix="p8_fix_")
    db = os.path.join(tmp, "fixture.db")
    os.environ["FIO_INTEL_DB_PATH"] = db
    try:
        import intel_bridge as IB
        print("实现：%s" % os.path.abspath(IB.__file__))
        print("库  ：%s" % db)
        b = IB.Bridge(db_path=db, max_writes=200)
        b.open()
        try:
            b.record_scan(EVENT, ITEMS, observed_at="2026-11-18T07:00:00+00:00")
            b.record_claims(EVENT["event_id"], CLAIMS, ITEMS,
                            observed_at="2026-11-18T07:00:00+00:00")
            st = b.flush_stats()
            store = b._store
            rows = store._conn.execute(
                "SELECT evidence_id, claim_id, raw_id, stance, independence_group, "
                "payload FROM evidence ORDER BY evidence_id").fetchall()
            rows = [dict(r) for r in rows]
            claim_ids = [r["claim_id"] for r in store._conn.execute(
                "SELECT claim_id FROM claims").fetchall()]
            n_event_claims = store._conn.execute(
                "SELECT COUNT(*) FROM event_claims").fetchone()[0]

            print("\n== A. 行数口径 ==")
            print("evidence 行数                 : %d" % len(rows))
            print("claims 行数                   : %d" % len(claim_ids))
            print("event_claims 关联数           : %d" % n_event_claims)
            print("events 行数                   : %d" % store._conn.execute(
                "SELECT COUNT(*) FROM events").fetchone()[0])
            basis_cnt = {}
            for r in rows:
                p = json.loads(r["payload"] or "{}")
                basis_cnt[p.get("basis", "?")] = basis_cnt.get(p.get("basis", "?"), 0) + 1
            print("按 basis 分布                 : %s" % json.dumps(
                basis_cnt, ensure_ascii=False, sort_keys=True))
            print("stats.written / attempted     : %s / %s"
                  % (st.get("written"), st.get("attempted")))
            print("stats.tier content/self/ctx   : %s / %s / %s"
                  % (st.get("evidence_tier_content"), st.get("evidence_tier_self"),
                     st.get("evidence_tier_context")))

            print("\n== B. 旧口径（域名字段当独立来源）==")
            for cid in claim_ids:
                g = store._conn.execute(
                    "SELECT COUNT(DISTINCT independence_group) FROM evidence "
                    "WHERE claim_id=?", (cid,)).fetchone()[0]
                print("%s  独立来源数(旧) = %d" % (cid, g))

            print("\n== C. 新口径 claim_independence() ==")
            for cid in claim_ids:
                try:
                    ind = IB.claim_independence(store, cid)
                except Exception as e:                 # noqa: BLE001
                    print("%s  NOT_AVAILABLE(%s)" % (cid, type(e).__name__))
                    continue
                print("%s  total=%d self=%d content=%d context=%d "
                      "independent=%d sources=%d legacy=%d"
                      % (cid, ind["total"], ind["self"], ind["content"],
                         ind["context"], ind["independent"],
                         ind["independent_sources"], ind["legacy"]))

            print("\n== D. 逐条明细 ==")
            for r in rows:
                p = json.loads(r["payload"] or "{}")
                print("  %-28s %-14s group=%-10s tier=%-8s indep=%-5s basis=%s"
                      % ((p.get("url") or "")[:28], r["stance"],
                         r["independence_group"], p.get("tier", "-"),
                         p.get("independent", "-"), p.get("basis", "-")))
        finally:
            b.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if tmp_mod:
            shutil.rmtree(tmp_mod, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
