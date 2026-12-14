"""生成一份可复核的完整性证据库（只写指定的新文件，不碰任何既有库）。

用法（开发仓根目录）：
    PYTHONDONTWRITEBYTECODE=1 python tools/phase05/build_integrity_db.py <目标.db>

内容：三个独立来源组的事件 + 3 条 Claim + 实体/关系/信号，全部经真实
`intel_bridge.Bridge` 写入（不手工 INSERT 业务表）。

随后打印 11 张表的行数、13 项完整性检查、以及 key 行的原样内容，
供 DATA_INTEGRITY_REPORT 直接引用。
"""

import os
import sys

sys.dont_write_bytecode = True
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

import intel_bridge as IB

BBC = {"link": "https://www.bbc.co.uk/sport/football/1",
       "title": "Chelsea sack Enzo Maresca as head coach", "publisher": "BBC Sport",
       "desc": "Chelsea have sacked Enzo Maresca.",
       "published": "2026-11-17T06:00:00+00:00",
       "feed_origin": "https://feeds.bbci.co.uk/sport/football/rss.xml"}
SUN = {"link": "https://www.thesun.co.uk/sport/football/2",
       "title": "Chelsea confirm Enzo Maresca sacking", "publisher": "The Sun",
       "desc": "Chelsea confirmed the sacking of Enzo Maresca.",
       "published": "2026-11-17T06:10:00+00:00",
       "feed_origin": "https://www.thesun.co.uk/sport/football/feed/"}
SKY = {"link": "https://www.skysports.com/football/3",
       "title": "Chelsea part company with Enzo Maresca", "publisher": "Sky Sports",
       "desc": "Chelsea have parted company with head coach Enzo Maresca.",
       "published": "2026-11-17T06:20:00+00:00",
       "feed_origin": "https://www.skysports.com/rss/12040"}

CLAIMS = [
    {"claim_key": "ev#SACK", "claim_text": "Chelsea sack Enzo Maresca",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
    {"claim_key": "ev#APPOINT", "claim_text": "Arsenal appoint Mikel Arteta",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
    {"claim_key": "ev#CITY", "claim_text": "Manchester City appoint Pep Guardiola",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
]

CHECKS = {
    "foreign_key_check": None,
    "event_entities.entity_id": (
        "SELECT COUNT(*) FROM event_entities ee LEFT JOIN entities e "
        "ON e.entity_id=ee.entity_id WHERE e.entity_id IS NULL"),
    "event_entities.event_id": (
        "SELECT COUNT(*) FROM event_entities ee LEFT JOIN events e "
        "ON e.event_id=ee.event_id WHERE e.event_id IS NULL"),
    "relationships.subject_id": (
        "SELECT COUNT(*) FROM relationships r LEFT JOIN entities e "
        "ON e.entity_id=r.subject_id WHERE e.entity_id IS NULL"),
    "relationships.object_id": (
        "SELECT COUNT(*) FROM relationships r LEFT JOIN entities e "
        "ON e.entity_id=r.object_id WHERE e.entity_id IS NULL"),
    "evidence.claim_id": (
        "SELECT COUNT(*) FROM evidence v LEFT JOIN claims c "
        "ON c.claim_id=v.claim_id WHERE c.claim_id IS NULL"),
    "evidence.raw_id": (
        "SELECT COUNT(*) FROM evidence v LEFT JOIN raw_items r "
        "ON r.raw_id=v.raw_id WHERE r.raw_id IS NULL"),
    "claims.event_id": (
        "SELECT COUNT(*) FROM claims c LEFT JOIN events e "
        "ON e.event_id=c.event_id WHERE e.event_id IS NULL"),
    "event_claims.claim_id": (
        "SELECT COUNT(*) FROM event_claims ec LEFT JOIN claims c "
        "ON c.claim_id=ec.claim_id WHERE c.claim_id IS NULL"),
    "无证据关系": (
        "SELECT COUNT(*) FROM relationships WHERE evidence_refs IN ('','[]')"),
    "signal JSON 非法": (
        "SELECT COUNT(*) FROM signals WHERE json_valid(related_events)=0"),
    "signal 指向不存在事件": (
        "SELECT COUNT(*) FROM signals s WHERE EXISTS("
        " SELECT 1 FROM json_each(s.related_events) v"
        " WHERE v.value NOT IN (SELECT event_id FROM events))"),
    "重复幂等键": (
        "SELECT COUNT(*) FROM (SELECT idempotency_key FROM signals"
        " GROUP BY idempotency_key HAVING COUNT(*)>1)"),
    "实体无别名行": (
        "SELECT COUNT(*) FROM entities e WHERE NOT EXISTS("
        " SELECT 1 FROM entity_aliases a WHERE a.entity_id=e.entity_id)"),
}

TABLES = ("sources", "raw_items", "events", "claims", "evidence", "entities",
          "entity_aliases", "event_entities", "event_claims", "relationships",
          "signals")


def main():
    if len(sys.argv) < 2:
        print("用法: build_integrity_db.py <目标.db>")
        return 2
    db = os.path.abspath(sys.argv[1])
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(db + suffix):
            os.remove(db + suffix)
    os.environ.update({"FIO_INTEL_BRIDGE_ENABLED": "1",
                       "FIO_INTEL_CLAIMS_ENABLED": "1",
                       "FIO_INTEL_ENTITIES_ENABLED": "1",
                       "FIO_INTEL_SIGNALS_ENABLED": "1",
                       "FIO_INTEL_TRACE_ENABLED": "1",
                       "FIO_INTEL_DB_PATH": db})
    items = [BBC, SUN, SKY]
    b = IB.Bridge(db_path=db)
    b.open()
    try:
        st = b.record_scan(
            {"event_id": "ev_p5_proof",
             "title": "Chelsea sack Enzo Maresca as head coach",
             "article_title": "Chelsea sack Enzo Maresca as head coach",
             "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
             "evidence_url": BBC["link"],
             "event_fingerprint": "fp_p5_proof", "event_type": "APPOINTMENT",
             "evidence_refs": [{"url": it["link"], "title": it["title"],
                                "domain": it["link"].split("/")[2]}
                               for it in items],
             "domains": ["bbc.co.uk", "thesun.co.uk", "skysports.com"],
             # A 线修复的形态：字段**显式传入**（bot.py 现在没传，故线上恒 0）
             "independent_groups": 3},
            items, observed_at="2026-11-17T09:00:00+00:00")
        b.record_claims(st["resolved_event_id"], CLAIMS, items,
                        observed_at="2026-11-17T09:01:00+00:00")
        snap = b.flush_stats()
    finally:
        b.close()

    print("== 写入完成 ==")
    print("  resolved_event_id = %s" % st.get("resolved_event_id"))
    print("  attempted=%s written=%s deduped=%s failed=%s"
          % (snap["attempted"], snap["written"], snap["deduped"], snap["failed"]))
    print("  entities_attempted=%s linked=%s | relationships_written=%s"
          " | signals_created=%s"
          % (snap["entities_attempted"], snap["entities_linked"],
             snap["relationships_written"], snap["signals_created"]))
    for k in ("FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
              "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_SIGNALS_ENABLED",
              "FIO_INTEL_TRACE_ENABLED", "FIO_INTEL_DB_PATH"):
        os.environ.pop(k, None)

    import sqlite3
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    print("\n== 表行数 ==")
    for t in TABLES:
        print("  %-16s %d" % (t, c.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]))

    print("\n== 13 项完整性检查 ==")
    for k, sql in CHECKS.items():
        if sql is None:
            print("  %-26s %s" % (k, c.execute("PRAGMA foreign_key_check").fetchall()))
        else:
            print("  %-26s %s" % (k, c.execute(sql).fetchone()[0]))
    print("  %-26s %s" % ("integrity_check",
                          c.execute("PRAGMA integrity_check").fetchone()[0]))

    print("\n== key 行 ==")
    for row in c.execute("SELECT event_id,title,evidence_status,independent_groups,"
                         "domains FROM events"):
        print("  event: %s" % dict(row))
    for row in c.execute("SELECT entity_id,entity_type,canonical_name,"
                         "verification_status FROM entities ORDER BY entity_type"):
        print("  entity: %s" % dict(row))
    for row in c.execute("SELECT relationship_id,subject_id,predicate,object_id,"
                         "verification_status,confidence,evidence_refs FROM relationships"):
        print("  rel: %s" % dict(row))
    for row in c.execute("SELECT signal_type,related_events,evidence_refs FROM signals"
                         " ORDER BY signal_type"):
        print("  signal: %s" % dict(row))
    for row in c.execute("SELECT claim_id,claim_key,predicate,event_id FROM claims"):
        print("  claim: %s" % dict(row))
    for row in c.execute("SELECT evidence_id,claim_id,stance,independence_group FROM evidence"):
        print("  evidence: %s" % dict(row))
    c.close()
    print("\n库路径: %s (%d B)" % (db, os.path.getsize(db)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
