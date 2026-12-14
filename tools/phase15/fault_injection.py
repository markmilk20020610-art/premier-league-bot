"""PHASE-15 失败注入验证（LINE D / 交付物：失败注入记录）。

七种注入，每种都验证同一件事：**失败之后库不留下半成品**。
"没有半成品"的定义是三句话：

    状态没变（该 CANDIDATE 的还是 CANDIDATE）
    引用没变（没有指向不存在对象的边）
    审计没变（没有"操作失败但记了一笔"）

任何一条不满足，就说明事务边界画错了。
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

import candidate_history as CH        # noqa: E402
import contracts as C                 # noqa: E402
import event_evidence as EE           # noqa: E402
import fact_history as FH             # noqa: E402
import fact_store as FS               # noqa: E402


class Boom(RuntimeError):
    pass


def _patch(obj, name, repl):
    class _P:
        def __enter__(self):
            self.orig = getattr(obj, name)
            setattr(obj, name, repl)

        def __exit__(self, *a):
            setattr(obj, name, self.orig)
            return False
    return _P()


def _new_db(tag: str) -> tuple[str, object]:
    d = tempfile.mkdtemp(prefix=f"inj_{tag}_")
    fs = FS.open_with_facts(os.path.join(d, "t.db"))
    EE.ensure_schema(fs)
    return d, fs


def _seed(fs):
    st = fs.intel
    cid = st.upsert_claim(claim_key="leicester#OTHER", claim_text="t",
                          predicate="OTHER", subject_key="leicester")
    sid = st.upsert_source("bbc.co.uk")
    raw = st.upsert_raw_item(sid, url="https://bbc.co.uk/1", title="t",
                             published_at="2026-11-18T10:00:00Z",
                             content_hash="h1")
    eid = st.add_evidence(cid, stance="SUPPORTS", source_id=sid, raw_id=raw,
                          independence_group="bbc.co.uk", quote="")
    return st, cid, eid


# ---------------------------------------------------------------------------
# 七种注入
# ---------------------------------------------------------------------------

def inj_1_fact_create_fail() -> dict:
    """在外层事务里创建 Fact，然后人为抛错 —— 验证连同历史一起回滚。

    不 patch `conn`（它是 property，setter 会报 AttributeError，我第一次
    就踩了），而是用真实事务边界：`with fs.tx():` 里制造异常。这样测的是
    "事务画得对不对"，而不是"能不能把连接换掉"。
    """
    d, fs = _new_db("f1")
    try:
        try:
            with fs.tx():
                fs.create_fact(subject_key="x", predicate="OTHER",
                               fact_text="t", basis="b",
                               fact_key="x#OTHER@1")
                raise Boom("injected after create")
            raised = False
        except Boom:
            raised = True
        facts = _count(fs, "facts")
        hist = _count(fs, "fact_history")
        return {"id": "INJ-1", "name": "Fact 创建后事务内失败",
                "raised": raised, "no_partial": facts == 0 and hist == 0,
                "facts": facts, "history": hist}
    finally:
        fs.close()
        shutil.rmtree(d, ignore_errors=True)


def inj_2_fact_link_fail() -> dict:
    d, fs = _new_db("f2")
    try:
        st, cid, eid = _seed(fs)
        f, _ = fs.create_fact(subject_key="x", predicate="OTHER",
                              fact_text="t", basis="b", fact_key="x#OTHER@1")
        try:
            with fs.tx():
                fs.link_evidence(f.fact_id, eid)
                raise Boom("injected after link")
            raised = False
        except Boom:
            raised = True
        n = _count(fs, "fact_evidence")
        return {"id": "INJ-2", "name": "Fact-Evidence 关联后事务内失败",
                "raised": raised, "no_partial": n == 0, "links": n}
    finally:
        fs.close()
        shutil.rmtree(d, ignore_errors=True)


def inj_3_split_child_missing() -> dict:
    d, fs = _new_db("f3")
    try:
        st, cid, eid = _seed(fs)
        parent, _ = fs.create_fact(subject_key="x", predicate="OTHER",
                                   fact_text="p", basis="b",
                                   fact_key="x#OTHER@p")
        good, _ = fs.create_fact(subject_key="x", predicate="OTHER",
                                 fact_text="g", basis="b",
                                 fact_key="x#OTHER@g")
        try:
            FH.audit_split(fs, parent.fact_id,
                           [good.fact_id, "fct_000000000000"],
                           actor="inj", reason="注入")
            raised = False
        except Exception:                            # noqa: BLE001
            raised = True
        status = fs.get_fact(parent.fact_id).status
        edges = _count(fs, "fact_edges")
        return {"id": "INJ-3", "name": "拆分时子事实不存在",
                "raised": raised, "no_partial": status == "ACTIVE" and edges == 0,
                "parent_status": status, "edges": edges}
    finally:
        fs.close()
        shutil.rmtree(d, ignore_errors=True)


def inj_4_merge_source_missing() -> dict:
    d, fs = _new_db("f4")
    try:
        st, cid, eid = _seed(fs)
        target, _ = fs.create_fact(subject_key="x", predicate="OTHER",
                                   fact_text="t", basis="b",
                                   fact_key="x#OTHER@t")
        rev_before = fs.get_fact(target.fact_id).revision
        try:
            FH.audit_merge(fs, target.fact_id, ["fct_000000000000"],
                           actor="inj", reason="注入")
            raised = False
        except Exception:                            # noqa: BLE001
            raised = True
        rev_after = fs.get_fact(target.fact_id).revision
        return {"id": "INJ-4", "name": "合并时源事实不存在",
                "raised": raised, "no_partial": rev_before == rev_after,
                "revision": [rev_before, rev_after]}
    finally:
        fs.close()
        shutil.rmtree(d, ignore_errors=True)


def inj_5_approve_fail() -> dict:
    import entities as E
    d, fs = _new_db("f5")
    try:
        st = fs.intel
        CH.install(st)
        led = E.CandidateLedger(st)
        led.propose("zz inj", "PERSON", method="M", confidence=0.1)
        cid = [c for c in led.list_candidates(limit=200)
               if c.get("surface") == "zz inj"][0]["candidate_id"]
        before_status = st.get_entity(cid)["verification_status"]
        before_audit = len(CH.records(st, cid))

        def boom(*a, **k):
            raise Boom("injected")

        with _patch(st, "upsert_entity", boom):
            try:
                led.approve(cid, actor="inj", note="应失败")
                raised = False
            except Exception:                        # noqa: BLE001
                raised = True
        after_status = st.get_entity(cid)["verification_status"]
        after_audit = len(CH.records(st, cid))
        return {"id": "INJ-5", "name": "审批写库失败",
                "raised": raised,
                "no_partial": before_status == after_status
                              and before_audit == after_audit,
                "status": [before_status, after_status],
                "audit": [before_audit, after_audit]}
    finally:
        fs.close()
        shutil.rmtree(d, ignore_errors=True)


def inj_6_archive_query_gap() -> dict:
    import candidate_audit_archive as CA
    d, fs = _new_db("f6")
    try:
        st = fs.intel
        CH.install(st)
        CA.ensure_schema(st)
        import entities as E
        led = E.CandidateLedger(st)
        for i in range(6):
            led.propose("zz arch", "PERSON", method=f"M{i}", confidence=0.1)
        cid = [c for c in led.list_candidates(limit=200)
               if c.get("surface") == "zz arch"][0]["candidate_id"]
        CA.archive(st, candidate_id=cid, keep_recent=2)
        ok_before = CA.verify_after_archive(st, cid)["ok"]
        st._conn.execute(
            "UPDATE candidate_audit_archive SET candidate_id='ent_ghost' "
            "WHERE candidate_id=?", (cid,))
        st._conn.commit()
        ok_after = CA.verify_after_archive(st, cid)["ok"]
        return {"id": "INJ-6", "name": "归档后人为制造查询缺口",
                "raised": False, "no_partial": ok_before and not ok_after,
                "detect_before": ok_before, "detect_after": ok_after}
    finally:
        fs.close()
        shutil.rmtree(d, ignore_errors=True)


def inj_7_migration_partial() -> dict:
    import tools.phase15.migration_p15 as MG
    d = tempfile.mkdtemp(prefix="inj_m7_")
    db = os.path.join(d, "m.db")
    try:
        MG.apply(db)
        before = MG._objects(db)
        # 注入：在计划里插一条非法 DDL，中途抛错
        orig = MG.collect
        try:
            def bad_collect():
                plan = orig()
                plan["modules"].append({"module": "INJECTED", "python": "x",
                                        "ddl": "CREATE TABLE broken (",
                                        "tables": ["broken"], "indexes": []})
                return plan
            MG.collect = bad_collect
            try:
                MG.apply(db)
                raised = False
            except Exception:                        # noqa: BLE001
                raised = True
        finally:
            MG.collect = orig
        after = MG._objects(db)
        rb = MG.rollback(db)
        final = MG._objects(db)
        return {"id": "INJ-7", "name": "迁移中途语句失败",
                "raised": raised,
                "no_partial": sorted(after["tables"]) == sorted(before["tables"])
                              and rb["rolled_back"],
                "tables_before": len(before["tables"]),
                "tables_after_fail": len(after["tables"]),
                "tables_after_rollback": len(final["tables"])}
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _count(fs, table: str) -> int:
    try:
        return fs.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    except sqlite3.Error:
        return -1


INJECTIONS = [inj_1_fact_create_fail, inj_2_fact_link_fail,
              inj_3_split_child_missing, inj_4_merge_source_missing,
              inj_5_approve_fail, inj_6_archive_query_gap,
              inj_7_migration_partial]


def main():
    out = []
    for fn in INJECTIONS:
        try:
            out.append(fn())
        except Exception as e:                       # noqa: BLE001
            out.append({"id": fn.__name__, "name": fn.__name__,
                        "error": f"{type(e).__name__}: {e}",
                        "no_partial": False})
    rep = {"total": len(out),
           "no_partial": sum(1 for r in out if r.get("no_partial")),
           "rows": out}
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    path = sys.argv[1] if len(sys.argv) > 1 else ""
    if path:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    return 0 if rep["no_partial"] == rep["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
