"""FIO-PHASE-08 A 线｜P6-01 / P6-02 的独立验收探针（FIO-P8-A-PHASE07-ACCEPTANCE）。

为什么不直接跑 PHASE-07 的验收测试：那是**同一批人写的**测试。
独立验收要能用完全不同的入口得出同样结论，否则「测试通过」只证明
「测试和实现互相自洽」。本探针因此：

  · 不复用 tests/phase07 的任何夹具，种子数据在这里现造；
  · 断言对象是**库里的行**与**函数的返回值**，不是报告里的数字；
  · 故障注入用「代理对象」而不是改库或改类，注入点明确可数。

P6-01：Signal 部分失败时，返回值 / 统计 / 库行三者必须一致。
P6-02：Relationship 重复写入时，历史证据必须合并而不是覆盖。
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for _p in (REPO, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import intel_store as S                                    # noqa: E402
import signals as SIG                                      # noqa: E402

OK, BAD = "PASS", "FAIL"
results = []


def check(name, cond, detail=""):
    results.append((OK if cond else BAD, name, detail))
    print("  [%s] %-46s %s" % (OK if cond else BAD, name, detail))


class FailingStore:
    """把 store 包一层：第 N 次 emit_signal 抛错，其余透传。"""

    def __init__(self, inner, fail_on=(2,)):
        self._inner = inner
        self._fail = set(fail_on)
        self.n = 0
        self.raised = []

    def __getattr__(self, item):
        return getattr(self._inner, item)

    def emit_signal(self, **kw):
        self.n += 1
        if self.n in self._fail:
            self.raised.append(self.n)
            raise RuntimeError("injected emit failure #%d" % self.n)
        return self._inner.emit_signal(**kw)


def new_store():
    tmp = tempfile.mkdtemp(prefix="p8_acc_")
    return tmp, S.open_store(os.path.join(tmp, "acc.db"))


def seed_conflict_claim(st):
    st.upsert_event(event_id="ev_a", title="Chelsea appoint Enzo Maresca",
                    evidence_status="MULTIPLE_INDEPENDENT_SOURCES")
    cid = st.upsert_claim(claim_key="p8#A", claim_text="Chelsea appoint Enzo Maresca",
                          predicate="APPOINTMENT", event_id="ev_a")
    src = st.upsert_source("bbc.co.uk")
    r1 = st.upsert_raw_item(src, url="https://bbc.co.uk/a1", content_hash="h1", title="t1")
    r2 = st.upsert_raw_item(src, url="https://bbc.co.uk/a2", content_hash="h2", title="t2")
    st.add_evidence(cid, stance=S.SUPPORTS, source_id=src, raw_id=r1,
                    independence_group="bbc.co.uk")
    st.add_evidence(cid, stance=S.CONTRADICTS, source_id=src, raw_id=r2,
                    independence_group="bbc.co.uk")
    return cid


def signal_rows(st):
    return [dict(r) for r in st._conn.execute(
        "SELECT signal_id, signal_type FROM signals ORDER BY rowid").fetchall()]


def p601():
    print("\n== P6-01 Signal 部分失败：返回值 / 统计 / 库行 三者一致 ==")
    tmp, st = new_store()
    try:
        cid = seed_conflict_claim(st)
        eng = SIG.SignalEngine(st)
        wrap = FailingStore(st, fail_on=(2,))
        eng.store = wrap
        out = eng.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        rows = signal_rows(st)
        check("第一个信号仍在返回值里",
              len(out) == 1 and out[0]["signal_type"] == "NEW_EVIDENCE",
              "返回 %r" % [x["signal_type"] for x in out])
        check("库行数与返回值一致", len(rows) == len(out),
              "库 %d 行 / 返回 %d" % (len(rows), len(out)))
        check("失败的信号没有入库",
              [r["signal_type"] for r in rows] == ["NEW_EVIDENCE"],
              str([r["signal_type"] for r in rows]))
        check("统计 created=1 failed=1",
              eng.stats["created"] == 1 and eng.stats["failed"] == 1,
              str(eng.stats))
        check("错误被记成 EMIT 阶段",
              [e.get("stage") for e in eng.errors] == ["EMIT"],
              str(eng.errors))
        # 幂等：重放同一事件，成功过的那条不得重复；
        # 上次失败的那条这次补上（1 → 2），这不是重复，是补齐。
        before = signal_rows(st)
        eng2 = SIG.SignalEngine(st)
        eng2.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        after = signal_rows(st)
        dup = [t for t in {r["signal_type"] for r in after}
               if [r["signal_type"] for r in after].count(t) > 1]
        check("重放不产生重复信号", dup == [], "重复类型 %r" % (dup,))
        check("上次失败的信号这次被补齐",
              len(after) == 2 and
              sorted(r["signal_type"] for r in after) ==
              ["EVIDENCE_CONTRADICTS", "NEW_EVIDENCE"],
              "%d -> %d 行" % (len(before), len(after)))
        check("重放计入 deduplicated", eng2.stats["deduplicated"] >= 1,
              str(eng2.stats))

        # 第一个就失败：兄弟信号必须继续
        st._conn.execute("DELETE FROM signals")
        st._conn.commit()
        eng3 = SIG.SignalEngine(st)
        eng3.store = FailingStore(st, fail_on=(1,))
        out3 = eng3.handle(SIG.DomainEvent("EVIDENCE_UPDATED", cid))
        check("第一条失败时第二条照常产出",
              [x["signal_type"] for x in out3] == ["EVIDENCE_CONTRADICTS"],
              str([x["signal_type"] for x in out3]))
        check("此时库行数仍等于返回值", len(signal_rows(st)) == len(out3),
              "%d / %d" % (len(signal_rows(st)), len(out3)))
    finally:
        st.close()
        shutil.rmtree(tmp, ignore_errors=True)


def refs(st, rid):
    row = st._conn.execute("SELECT evidence_refs FROM relationships "
                           "WHERE relationship_id=?", (rid,)).fetchone()
    return json.loads(row["evidence_refs"]) if row else None


def p602():
    print("\n== P6-02 Relationship 证据合并：不覆盖、不重复、不串 claim ==")
    tmp, st = new_store()
    try:
        st.upsert_entity(entity_type="PERSON", canonical_name="Enzo Maresca")
        st.upsert_entity(entity_type="CLUB", canonical_name="Chelsea")
        sub, obj = "ent_person_enzo maresca", "ent_club_chelsea"
        r1 = st.upsert_relationship(sub, "HEAD_COACH_OF", obj, evidence_refs=[
            {"claim_id": "c1", "evidence_ids": ["e1"], "raw_ids": ["r1"]}])
        n1 = len(refs(st, r1))

        # 同 claim 再来一条证据 → 必须是并集
        st.upsert_relationship(sub, "HEAD_COACH_OF", obj, evidence_refs=[
            {"claim_id": "c1", "evidence_ids": ["e2"], "raw_ids": ["r2"]}])
        got = refs(st, r1)
        ids = sorted(got[0]["evidence_ids"]) if got else []
        check("同一 claim 的证据取并集", ids == ["e1", "e2"], str(ids))
        check("历史证据没被覆盖", "e1" in ids, str(ids))

        # 完全重复的一条 → 不得重复堆积
        st.upsert_relationship(sub, "HEAD_COACH_OF", obj, evidence_refs=[
            {"claim_id": "c1", "evidence_ids": ["e1"], "raw_ids": ["r1"]}])
        ids2 = refs(st, r1)[0]["evidence_ids"]
        check("重复写入不重复堆积", ids2.count("e1") == 1, str(ids2))

        # 不同 claim → 两条都要在
        st.upsert_relationship(sub, "HEAD_COACH_OF", obj, evidence_refs=[
            {"claim_id": "c2", "evidence_ids": ["e9"], "raw_ids": ["r9"]}])
        got = refs(st, r1)
        claims = sorted(x["claim_id"] for x in got)
        check("不同 claim 不被合并", claims == ["c1", "c2"], str(claims))
        check("不同 claim 各自带自己的证据",
              {x["claim_id"]: x["evidence_ids"] for x in got} ==
              {"c1": ["e1", "e2"], "c2": ["e9"]}, str(got))

        # 写失败 → 旧证据必须原样保留
        before = json.dumps(refs(st, r1), sort_keys=True)
        st._conn.execute(
            "CREATE TRIGGER p8_no_update BEFORE UPDATE ON relationships "
            "BEGIN SELECT RAISE(ABORT, 'injected'); END")
        st._conn.commit()
        raised = False
        try:
            st.upsert_relationship(sub, "HEAD_COACH_OF", obj, evidence_refs=[
                {"claim_id": "c1", "evidence_ids": ["e_new"], "raw_ids": ["r_new"]}])
        except sqlite3.DatabaseError:
            raised = True
        after = json.dumps(refs(st, r1), sort_keys=True)
        check("写入失败会抛出（不静默吞掉）", raised)
        check("写入失败后旧证据逐字节不变", before == after,
              "before=%s" % before[:60])
        n_rel = st._conn.execute("SELECT COUNT(*) FROM relationships").fetchone()[0]
        check("关系行数不变", n_rel == 1, str(n_rel))
    finally:
        st.close()
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    print("P6-01 / P6-02 独立验收（不依赖 tests/phase07 的任何夹具）")
    p601()
    p602()
    bad = [r for r in results if r[0] == BAD]
    print("\n合计 %d 项：PASS %d ｜ FAIL %d"
          % (len(results), len(results) - len(bad), len(bad)))
    for r in bad:
        print("  未通过：%s %s" % (r[1], r[2]))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
