"""PHASE-09：用真实函数诊断端点解析，逐 claim 打印主体/客体与失败原因。

用法：python tools/phase09_endpoint_probe.py <db>
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import entities as ENT
import intel_store as S


def main(db):
    st = S.open_store(db)
    reg = ENT.EntityRegistry(st)
    claims = [dict(r) for r in st._conn.execute(
        "SELECT claim_id, claim_text, predicate, claim_status FROM claims")]
    print("== 逐 claim 端点解析 ==")
    hit = tried = 0
    for c in claims:
        pred = ENT.CLAIM_TO_RELATION.get((c["predicate"] or "").upper())
        if not pred:
            continue
        tried += 1
        subj, obj, why = ENT._resolve_endpoints(c["claim_text"], pred, reg)
        ok = bool(subj and obj)
        hit += ok
        print("%s [%s->%s]" % (c["claim_id"][:16], c["predicate"], pred))
        print("   文本: %s" % c["claim_text"][:74])
        print("   主体: %-18s 客体: %-18s 原因: %s" % (
            (subj or {}).get("canonical", "-"),
            (obj or {}).get("canonical", "-"), why))
    print("\n端点齐全: %d / %d" % (hit, tried))

    print("\n== 别名表规模 ==")
    n = st._conn.execute("SELECT COUNT(*) FROM entity_aliases").fetchone()[0]
    print("  entity_aliases: %d 行" % n)
    for r in st._conn.execute("SELECT alias, entity_id FROM entity_aliases LIMIT 10"):
        print("   ", r[0], "->", r[1][:14])
    st.close()


if __name__ == "__main__":
    main(sys.argv[1])
