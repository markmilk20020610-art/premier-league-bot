"""FIO-PHASE-06｜补丁语义验证（P6-01 / P6-02）。

作用：证明两份 .diff **不只是能编译**，而是真的把问题修好了。

做法：把 signals.py / intel_store.py 复制到临时目录，按与 .diff 完全相同的
替换串打补丁，然后以独立模块加载，跑真实场景对比。**开发仓源码不动。**

为什么不用 `patch` 命令：Windows 环境不保证有，且这里只有两处替换，
用字符串替换更可审计（锚点唯一性当场断言）。
"""

import importlib.util
import json
import os
import py_compile
import shutil
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

P601_OLD = '''        self.stats["attempted"] += 1
        sid, created = self.store.emit_signal(
            signal_type=signal_type,
            idempotency_key=_idem(signal_type, subject, fact),
            trigger_reason=trigger_reason,
            related_events=related_events or ([subject] if subject else []),
            evidence_refs=evidence_refs or [],
            confidence=confidence)
        if created:'''

P601_NEW = '''        self.stats["attempted"] += 1
        try:
            sid, created = self.store.emit_signal(
                signal_type=signal_type,
                idempotency_key=_idem(signal_type, subject, fact),
                trigger_reason=trigger_reason,
                related_events=related_events or ([subject] if subject else []),
                evidence_refs=evidence_refs or [],
                confidence=confidence)
        except Exception as e:                      # noqa: BLE001
            self.stats["failed"] += 1
            self.errors.append({"trigger": "", "subject": subject,
                                "signal_type": signal_type,
                                "error": f"{type(e).__name__}: {e}",
                                "stage": "EMIT"})
            return None
        if created:'''

P602_OLD = '''        rid = _id("rel", subject_id, predicate, object_id, valid_from)
        now = _now()
        with self.tx() as conn:'''

P602_NEW = '''        rid = _id("rel", subject_id, predicate, object_id, valid_from)
        now = _now()
        merged = list(evidence_refs or [])
        try:
            existing = self._conn.execute(
                "SELECT evidence_refs FROM relationships WHERE relationship_id=?",
                (rid,)).fetchone()
            if existing and existing["evidence_refs"]:
                merged = _merge_rel_refs(_loads(existing["evidence_refs"], []),
                                         evidence_refs or [])
        except Exception:                          # noqa: BLE001
            merged = list(evidence_refs or [])
        with self.tx() as conn:'''

P602_WRITE_OLD = '''verification_status, _json(evidence_refs),
                 now, now)'''
P602_WRITE_NEW = '''verification_status, _json(merged),
                 now, now)'''

HELPER = '''

def _merge_rel_refs(old, new):
    """合并两组关系证据引用：同 claim 取并集，不同 claim 保留。"""
    order, bucket = [], {}
    for group in (old or [], new or []):
        for ref in group:
            if not isinstance(ref, dict):
                continue
            cid = ref.get("claim_id") or ""
            if cid not in bucket:
                bucket[cid] = {"claim_id": cid, "evidence_ids": [], "raw_ids": []}
                order.append(cid)
            for key in ("evidence_ids", "raw_ids"):
                for v in (ref.get(key) or []):
                    if v not in bucket[cid][key]:
                        bucket[cid][key].append(v)
    return [bucket[c] for c in order]
'''


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def main():
    tmp = tempfile.mkdtemp(prefix="fio_p6_patch_")
    print("FIO-PHASE-06｜补丁语义验证")
    print("=" * 92)
    print("临时目录：%s" % tmp)
    print()

    # ---------------- P6-01 ----------------
    src = open(os.path.join(REPO, "signals.py"), encoding="utf-8").read()
    assert src.count(P601_OLD) == 1, "P6-01 锚点不唯一"
    p1src = src.replace(P601_OLD, P601_NEW)
    p1 = os.path.join(tmp, "signals_p601.py")
    open(p1, "w", encoding="utf-8", newline="\n").write(p1src)
    py_compile.compile(p1, doraise=True)
    print("P6-01 signals.py：%d → %d 行，编译 OK"
          % (len(src.splitlines()), len(p1src.splitlines())))

    S = load("intel_store_base", os.path.join(REPO, "intel_store.py"))
    sig = load("signals_p601", p1)
    d1 = tempfile.mkdtemp(prefix="p601_")
    st = S.open_store(os.path.join(d1, "a.db"))
    st.upsert_event(event_id="e1", title="t", evidence_status="X",
                    evidence_refs=[{"url": "u"}])
    cid = st.upsert_claim(claim_key="k1", claim_text="Chelsea sack Enzo Maresca",
                          claim_type="EVENT_FACT", predicate="SACKS", event_id="e1")
    st.add_evidence(cid, stance="SUPPORTS", raw_id="r1", independence_group="bbc.co.uk")
    st.add_evidence(cid, stance="CONTRADICTS", raw_id="r2", independence_group="sun.co.uk")

    orig = st.emit_signal
    cnt = {"i": 0}

    def flaky(*a, **k):
        cnt["i"] += 1
        if cnt["i"] == 2:
            raise RuntimeError("injected #2")
        return orig(*a, **k)

    st.emit_signal = flaky
    eng = sig.SignalEngine(st)
    out = eng.handle(sig.DomainEvent("EVIDENCE_UPDATED", cid))
    db_rows = st._conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
    ok1 = (len(out) == 1 and db_rows == 1 and eng.stats["failed"] == 1
           and eng.stats["created"] == 1 and out[0]["signal_type"] == "NEW_EVIDENCE")
    print("  注入第 2 条写库失败 → 返回 %d 条 / 库内 %d 行 / failed=%d / created=%d"
          % (len(out), db_rows, eng.stats["failed"], eng.stats["created"]))
    print("  返回类型：%s ｜ errors=%d"
          % ([x["signal_type"] for x in out], len(eng.errors)))
    print("  判定：%s" % ("PASS —— 第 1 条保住，且「库行数 == 返回条数」" if ok1 else "FAIL"))
    st.close()
    shutil.rmtree(d1, ignore_errors=True)
    print()

    # ---------------- P6-02 ----------------
    src2 = open(os.path.join(REPO, "intel_store.py"), encoding="utf-8").read()
    assert src2.count(P602_OLD) == 1, "P6-02 锚点不唯一"
    p2src = src2.replace(P602_OLD, P602_NEW)
    assert p2src.count(P602_WRITE_OLD) == 1, "P6-02 写入锚点不唯一"
    p2src = p2src.replace(P602_WRITE_OLD, P602_WRITE_NEW)
    anchor = "\n\ndef _decode_signal(row):"
    assert p2src.count(anchor) == 1
    p2src = p2src.replace(anchor, HELPER + "\n\ndef _decode_signal(row):")
    p2 = os.path.join(tmp, "intel_store_p602.py")
    open(p2, "w", encoding="utf-8", newline="\n").write(p2src)
    py_compile.compile(p2, doraise=True)
    print("P6-02 intel_store.py：%d → %d 行，编译 OK"
          % (len(src2.splitlines()), len(p2src.splitlines())))

    T = load("intel_store_p602", p2)
    d2 = tempfile.mkdtemp(prefix="p602_")
    s2 = T.open_store(os.path.join(d2, "b.db"))
    s2.upsert_relationship("ent_a", "HEAD_COACH_OF", "ent_b",
                           evidence_refs=[{"claim_id": "c1",
                                           "evidence_ids": ["e1", "e2"],
                                           "raw_ids": ["r1", "r2"]}])
    s2.upsert_relationship("ent_a", "HEAD_COACH_OF", "ent_b",
                           evidence_refs=[{"claim_id": "c1", "evidence_ids": ["e3"],
                                           "raw_ids": ["r3"]}])
    refs = json.loads(s2._conn.execute(
        "SELECT evidence_refs FROM relationships").fetchone()[0])
    ok2 = (sorted(refs[0]["evidence_ids"]) == ["e1", "e2", "e3"]
           and sorted(refs[0]["raw_ids"]) == ["r1", "r2", "r3"])
    print("  写 2 次（第 2 次只带 e3）→ evidence_ids=%s" % refs[0]["evidence_ids"])
    print("  行数=%d ｜ 判定：%s" % (
        s2._conn.execute("SELECT COUNT(*) FROM relationships").fetchone()[0],
        "PASS —— 证据并集保留，未覆盖" if ok2 else "FAIL"))

    s2.upsert_relationship("ent_a", "HEAD_COACH_OF", "ent_b",
                           evidence_refs=[{"claim_id": "c2", "evidence_ids": ["e4"]}])
    refs2 = json.loads(s2._conn.execute(
        "SELECT evidence_refs FROM relationships").fetchone()[0])
    ok3 = len(refs2) == 2 and {r["claim_id"] for r in refs2} == {"c1", "c2"}
    print("  跨 claim 写入 → %s ｜ 判定：%s"
          % ([(r["claim_id"], r["evidence_ids"]) for r in refs2],
             "PASS —— 两个 claim 都保留" if ok3 else "FAIL"))
    s2.close()
    shutil.rmtree(d2, ignore_errors=True)

    print()
    print("结论：P6-01 %s ｜ P6-02 %s"
          % ("VERIFIED" if ok1 else "FAILED",
             "VERIFIED" if (ok2 and ok3) else "FAILED"))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
