"""临时调试：phase05 关系候选为什么不足 3 条（PHASE-09 回归定位用）。"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests", "phase05"))

import entities as E  # noqa: E402
import test_partial_failure as T  # noqa: E402

t = T.RelationshipPartialFailureTest("test_07_第一条与第三条关系保留")
t.setUp()
t.seed_managers()
print("entities:", t.entity_names())
t.scan()
print("claim_ids:", t.claims())
rows = t.all("SELECT claim_id, predicate, claim_text FROM claims")
print("claims in db:", [(r["predicate"], r["claim_text"][:40]) for r in rows])
reg = E.EntityRegistry(t.store)
for r in rows:
    pred = E.CLAIM_TO_RELATION.get((r["predicate"] or "").upper())
    if not pred:
        print("  无映射:", r["predicate"])
        continue
    s, o, w = E._resolve_endpoints(r["claim_text"], pred, reg)
    print("  %-40s %-14s subj=%-16s obj=%-16s why=%s"
          % (r["claim_text"][:40], pred, (s or {}).get("canonical"),
             (o or {}).get("canonical"), w))
print("relations:", len(t.relations()))
t.tearDown()
