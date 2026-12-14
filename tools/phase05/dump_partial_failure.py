"""B 线取证：四种部分失败前后的库状态（只读、可复跑）。

用法（开发仓根目录）：
    PYTHONDONTWRITEBYTECODE=1 python tools/phase05/dump_partial_failure.py

每个场景一个临时库：
    ① 建事件行（标题不含实体名）→ ② 快照 → ③ 注入失败跑一轮 → ④ 快照 → ⑤ 打印差异

打印的是**真实库行**，不是断言结论。报告里的「失败前后状态」直接引用本工具输出。
"""

import os
import shutil
import sys
import tempfile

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
ENT_ITEMS = [
    dict(BBC, title="Manchester City appoint Pep Guardiola on new deal",
         link="https://www.bbc.co.uk/sport/football/21"),
    dict(SUN, title="Arsenal appoint Mikel Arteta as head coach",
         link="https://www.thesun.co.uk/sport/football/22"),
]
CLAIMS = [
    {"claim_key": "e1#C1", "claim_text": "Chelsea sack Enzo Maresca",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
    {"claim_key": "e1#C2", "claim_text": "Arsenal appoint Mikel Arteta",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
    {"claim_key": "e1#C3", "claim_text": "Manchester City appoint Pep Guardiola",
     "claim_type": "APPOINTMENT", "predicate": "APPOINTMENT"},
]
TABLES = ("entities", "entity_aliases", "event_entities", "relationships",
          "claims", "evidence", "event_claims", "signals")

DANGLING = {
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
}


class Breaker:
    """第 n 次调用抛错，其余透传。"""

    def __init__(self, obj, name, fail_on):
        self.obj, self.name, self.fail_on = obj, name, set(fail_on)
        self.n, self.raised = 0, []

    def __enter__(self):
        self.orig = getattr(self.obj, self.name)

        def wrapper(*a, **k):
            self.n += 1
            if self.n in self.fail_on:
                self.raised.append(self.n)
                raise RuntimeError("injected #%d on %s" % (self.n, self.name))
            return self.orig(*a, **k)

        setattr(self.obj, self.name, wrapper)
        return self

    def __exit__(self, *exc):
        setattr(self.obj, self.name, self.orig)
        return False


def snapshot(store):
    snap = {t: store._conn.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
            for t in TABLES}
    snap["dangling"] = {k: store._conn.execute(v).fetchone()[0]
                        for k, v in DANGLING.items()}
    snap["entities"] = [r[0] for r in store._conn.execute(
        "SELECT canonical_name FROM entities ORDER BY canonical_name")]
    snap["signals"] = [r[0] for r in store._conn.execute(
        "SELECT signal_type FROM signals ORDER BY signal_type")]
    return snap


def show(tag, snap, stats=None):
    print("  [%s] 行数：%s" % (tag, {t: snap[t] for t in TABLES}))
    print("       实体：%s" % (snap["entities"] or "—"))
    print("       信号：%s" % (snap["signals"] or "—"))
    bad = {k: v for k, v in snap["dangling"].items() if v}
    print("       悬挂：%s" % (bad if bad else "0（全部干净）"))
    if stats is not None:
        keep = ("entities_attempted", "entities_linked", "entity_link_failed",
                "relationships_attempted", "relationships_written",
                "relationships_skipped", "relationships_failed",
                "signals_attempted", "signals_created", "signals_failed",
                "failed", "written", "deduped", "attempted",
                "claim_build_failed", "evidence_write_failed")
        print("       统计：%s" % {k: stats.get(k) for k in keep})


def scenario(name, injections, with_claims=True, items=ENT_ITEMS):
    print("=" * 78)
    print(name)
    print("=" * 78)
    tmp = tempfile.mkdtemp(prefix="fio_p5_dump_")
    os.environ.update({"FIO_INTEL_BRIDGE_ENABLED": "1",
                       "FIO_INTEL_CLAIMS_ENABLED": "1",
                       "FIO_INTEL_ENTITIES_ENABLED": "1",
                       "FIO_INTEL_SIGNALS_ENABLED": "1",
                       "FIO_INTEL_DB_PATH": os.path.join(tmp, "intel.db")})
    b = IB.Bridge(db_path=os.path.join(tmp, "intel.db"))
    b.open()
    try:
        b._store.upsert_event(event_id="ev_p5", title="Neutral event",
                              event_type="OTHER", evidence_status="SINGLE_SOURCE")
        show("失败前", snapshot(b._store))
        with _stack(b._store, injections):
            prod = {"event_id": "ev_p5",
                    "title": "Chelsea sack Enzo Maresca as head coach",
                    "article_title": "Chelsea sack Enzo Maresca as head coach",
                    "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
                    "evidence_url": items[0]["link"],
                    "event_fingerprint": "fp_ev_p5", "event_type": "APPOINTMENT",
                    "evidence_refs": [{"url": it["link"], "title": it["title"]}
                                      for it in items],
                    "domains": ["bbc.co.uk", "thesun.co.uk"]}
            b.record_scan(prod, items, observed_at="2026-11-17T09:00:00+00:00")
            if with_claims:
                b.record_claims("ev_p5", CLAIMS, items,
                                observed_at="2026-11-17T09:01:00+00:00")
        show("失败后", snapshot(b._store), b.flush_stats())
        print("       注入：%s" % (injections,))
    finally:
        b.close()
        shutil.rmtree(tmp, ignore_errors=True)
        for k in ("FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
                  "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_SIGNALS_ENABLED",
                  "FIO_INTEL_DB_PATH"):
            os.environ.pop(k, None)
    print()


class _stack:
    def __init__(self, store, injections):
        self.store = store
        self.injections = injections
        self.breakers = []

    def __enter__(self):
        for name, fail_on in self.injections:
            br = Breaker(self.store, name, fail_on)
            br.__enter__()
            self.breakers.append(br)
        return self.breakers

    def __exit__(self, *exc):
        for br in reversed(self.breakers):
            br.__exit__(*exc)
        return False


def main():
    scenario("① Entity 第二条写失败（upsert_entity #2）",
             [("upsert_entity", (2,))], with_claims=False)
    scenario("② Relationship 第二条写失败（upsert_relationship #2）",
             [("upsert_relationship", (2,))])
    scenario("③ Signal 第二条写失败（emit_signal #2）",
             [("emit_signal", (2,))])
    scenario("④ Claim 第二条写失败（upsert_claim #2）",
             [("upsert_claim", (2,))])
    scenario("⑤ 四类同时部分失败",
             [("upsert_entity", (2,)), ("upsert_claim", (2,)),
              ("upsert_relationship", (1,)), ("emit_signal", (3,))])


if __name__ == "__main__":
    main()
