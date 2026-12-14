"""PHASE-15 端到端场景验证（LINE E）。

## 为什么要分"真实命中"与"构造覆盖"

真实回放库只有 43 claims / 49 evidence / 49 events，它证明不了"一个 Fact 有
三家独立来源"（真实的只有 4 条双源），也证明不了"拆分后可解析"（真实数据没有
拆分操作）。如果只报"11 个场景全部通过"，那是把构造 Fixture 的成绩算到真实
数据头上。

所以每个场景都标 `kind`：

    real     在 PHASE-14 真实数据回放库上命中，可复算
    fixture  在独立构造库里验证，证明**能力存在**，不代表库里已有实例

两者分开统计，合并总数只用来判断"设计是否覆盖完整"，不用来宣称效果。
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

import candidate_audit_archive as CA   # noqa: E402
import candidate_history as CH         # noqa: E402
import contracts as C                  # noqa: E402
import event_evidence as EE            # noqa: E402
import event_support_store as ES       # noqa: E402
import fact_history as FH              # noqa: E402
import fact_store as FS                # noqa: E402

SCENARIOS = [
    ("S01", "一个 Claim 包含多个 Fact", "real"),
    ("S02", "一个 Fact 由多个 Claim 表达", "fixture"),
    ("S03", "一个 Fact 拥有三家独立来源", "fixture"),
    ("S04", "同一 Fact 拥有原创和转载来源", "fixture"),
    ("S05", "不同 Fact 存在冲突", "real"),
    ("S06", "一个 Evidence 支持多个 Event", "real"),
    ("S07", "一个 Event 包含多个 Fact", "real"),
    ("S08", "Fact 拆分后旧引用仍可解析", "fixture"),
    ("S09", "Fact 合并后历史 ID 仍可追溯", "fixture"),
    ("S10", "Candidate 审批失败后历史和状态一致", "fixture"),
    ("S11", "历史记录归档后仍可查询", "fixture"),
]


def _r(sid: str, name: str, kind: str, ok: bool, detail: str,
       sample=None) -> dict:
    return {"id": sid, "name": name, "kind": kind,
            "status": "PASS" if ok else "FAIL", "detail": detail,
            "sample": sample}


# ---------------------------------------------------------------------------
# 真实数据
# ---------------------------------------------------------------------------

def check_real(fs) -> list[dict]:
    """真实回放库能证明的场景。

    `S02`（一事实多 claim）**不在这里**：回放库里 47 个事实对应 43 个 claim，
    没有跨 claim 共享的实例。原因是 `claim_key = 主体#谓词` 已经把所有同主体
    同谓词的报道合并成一条 claim，跨 claim 共享事实需要 claim 粒度更细 ——
    那是 PHASE-16 的议题，不是本批能改的（改 claim_key 会让历史 claim_id 悬空）。
    该场景改由 fixture 证明"能力存在"。
    """
    conn = fs.conn
    out = []

    row = conn.execute(
        "SELECT claim_id, COUNT(DISTINCT fact_id) n FROM fact_claims "
        "GROUP BY claim_id HAVING n>1 ORDER BY n DESC LIMIT 1").fetchone()
    out.append(_r("S01", SCENARIOS[0][1], "real", bool(row),
                  (f"{row['claim_id']} 关联 {row['n']} 个事实" if row
                   else "回放库里没有一 claim 多事实"),
                  row["claim_id"] if row else None))

    n = conn.execute("SELECT COUNT(*) FROM fact_conflicts").fetchone()[0]
    sample = [dict(r) for r in conn.execute(
        "SELECT fact_a, fact_b, kind FROM fact_conflicts LIMIT 3")]
    out.append(_r("S05", SCENARIOS[4][1], "real", n > 0,
                  f"{n} 条事实冲突（两条互斥事实并存、未互相覆盖）", sample))

    row = conn.execute(
        "SELECT evidence_id, COUNT(DISTINCT event_id) n FROM event_evidence "
        "WHERE status='ACTIVE' GROUP BY evidence_id HAVING n>1 "
        "ORDER BY n DESC LIMIT 1").fetchone()
    out.append(_r("S06", SCENARIOS[5][1], "real", bool(row),
                  (f"{row['evidence_id']} 支持 {row['n']} 个事件" if row
                   else "没有一证多事件"), row["evidence_id"] if row else None))

    row = conn.execute(
        "SELECT event_id, COUNT(DISTINCT fact_id) n FROM fact_events "
        "GROUP BY event_id HAVING n>1 ORDER BY n DESC LIMIT 1").fetchone()
    out.append(_r("S07", SCENARIOS[6][1], "real", bool(row),
                  (f"{row['event_id']} 含 {row['n']} 个事实" if row
                   else "没有一事件多事实"), row["event_id"] if row else None))
    return out


# ---------------------------------------------------------------------------
# 构造 Fixture
# ---------------------------------------------------------------------------

BODY_ORIGINAL = (
    "Leicester City have ended their sponsorship agreement with BC Game after "
    "supporters complained about the gambling operator, the club said, adding "
    "that the decision was taken jointly and would not affect the budget.")
BODY_REPRINT = BODY_ORIGINAL      # 逐字相同 = 转载
BODY_OTHER = (
    "Leicester City have confirmed a new training ground plan will go before "
    "the local council next month, with work expected to begin in the spring "
    "and the academy moving to the site in stages over two years.")
BODY_THIRD = (
    "Leicester City's owners have approved a revised stadium expansion design "
    "that adds four thousand seats to the east stand, with construction "
    "tenders expected to be issued before the end of the financial year.")


class _Patch:
    """临时替换实例方法，用于注入失败。"""

    def __init__(self, obj, name, repl):
        self.obj, self.name, self.repl, self.orig = obj, name, repl, None

    def __enter__(self):
        self.orig = getattr(self.obj, self.name)
        setattr(self.obj, self.name, self.repl)
        return self

    def __exit__(self, *a):
        setattr(self.obj, self.name, self.orig)
        return False


def _fixture(fs):
    """搭一个独立的小库，供构造场景使用。"""
    st = fs.intel
    cid = st.upsert_claim(claim_key="leicester#OTHER",
                          claim_text="Leicester sponsor row",
                          predicate="OTHER", subject_key="leicester")
    return st, cid


def _ev(st, cid, dom, title, body, at="2026-11-18T10:00:00Z", n=0):
    sid = st.upsert_source(dom)
    raw = st.upsert_raw_item(sid, url=f"https://{dom}/fx{n}", title=title,
                             published_at=at, content_hash=f"fx{n}")
    eid = st.add_evidence(cid, stance="SUPPORTS", source_id=sid, raw_id=raw,
                          independence_group=dom, quote="")
    if body is not None:
        st._conn.execute("UPDATE evidence SET payload=? WHERE evidence_id=?",
                         (json.dumps({"body": body}), eid))
        st._conn.commit()
    return eid


def check_fixture(db_path: str) -> list[dict]:
    fs = FS.open_with_facts(db_path)
    EE.ensure_schema(fs)
    ES.ensure_schema(fs)
    CH.install(fs.intel)
    CA.ensure_schema(fs.intel)
    st = fs.intel
    out = []
    try:
        st, cid = _fixture(fs)

        # ---- S02 一个 Fact 由多个 Claim 表达 ----
        cid_b = st.upsert_claim(claim_key="leicester#SPONSOR",
                                claim_text="为同一句话的另一种说法",
                                predicate="SPONSOR", subject_key="leicester")
        f2, _ = fs.create_fact(subject_key="leicester", predicate="OTHER",
                               fact_text="shared fact", basis="fixture",
                               fact_key="leicester#OTHER@shared")
        fs.link_claim(f2.fact_id, cid)
        fs.link_claim(f2.fact_id, cid_b)
        n2 = len(fs.claims_for_fact(f2.fact_id))
        out.append(_r("S02", SCENARIOS[1][1], "fixture", n2 == 2,
                      f"事实 {f2.fact_id} 同时被 {n2} 个 claim 表达"
                      f"（{cid} / {cid_b}）。真实库里没有此形态，因为 "
                      f"claim_key=主体#谓词 已把同主体同谓词合并成一条。"))

        # ---- S03 三家独立来源 ----
        f3, _ = fs.create_fact(subject_key="leicester", predicate="OTHER",
                               fact_text="three source fact", basis="fixture",
                               fact_key="leicester#OTHER@three")
        ev3 = "evt_00000000003"
        st.upsert_event(event_id=ev3, title="three source event")
        for i, (dom, title, body) in enumerate((
                ("bbc.co.uk", "Leicester end BC Game sponsorship after fan complaints",
                 BODY_ORIGINAL),
                ("theguardian.com", "Leicester City terminate gambling sponsor deal",
                 BODY_OTHER),
                ("skysports.com", "Foxes drop shirt sponsor after supporter backlash",
                 BODY_THIRD))):
            eid = _ev(st, cid, dom, title, body, n=100 + i)
            fs.link_evidence(f3.fact_id, eid)
            EE.link(fs, ev3, eid, fact_id=f3.fact_id)
        ES.write(fs, ev3)
        m = ES.read(fs, ev3)
        out.append(_r("S03", SCENARIOS[2][1], "fixture",
                      m["event_publishers"] == 3,
                      f"event_publishers={m['event_publishers']} "
                      f"raw_domains={m['raw_domains']} "
                      f"folded={m['folded_publishers']}",
                      m["basis"][:160]))

        # ---- S04 原创 + 转载 ----
        f4, _ = fs.create_fact(subject_key="leicester", predicate="OTHER",
                               fact_text="reprint fact", basis="fixture",
                               fact_key="leicester#OTHER@reprint")
        ev4 = "evt_00000000004"
        st.upsert_event(event_id=ev4, title="reprint event")
        for i, (dom, title, body) in enumerate((
                ("bbc.co.uk", "Leicester end BC Game sponsorship after fan complaints",
                 BODY_ORIGINAL),
                ("theguardian.com",
                 "Leicester end BC Game sponsorship after fan complaints",
                 BODY_REPRINT),                        # 同标题 + 逐字正文 = 转载
                ("skysports.com", "Foxes drop shirt sponsor after supporter backlash",
                 BODY_THIRD))):
            eid = _ev(st, cid, dom, title, body, n=200 + i)
            fs.link_evidence(f4.fact_id, eid)
            EE.link(fs, ev4, eid, fact_id=f4.fact_id)
        ES.write(fs, ev4)
        m = ES.read(fs, ev4)
        out.append(_r("S04", SCENARIOS[3][1], "fixture",
                      m["event_publishers"] == 2 and m["evidence_count"] == 3,
                      f"3 条证据（含 1 条逐字转载）→ event_publishers="
                      f"{m['event_publishers']}（转载已折叠），"
                      f"raw_domains={m['raw_domains']}",
                      m["basis"][:160]))

        # ---- S08 拆分后旧引用可解析 ----
        parent, _ = fs.create_fact(subject_key="leicester", predicate="OTHER",
                                   fact_text="parent fact", basis="fixture",
                                   fact_key="leicester#OTHER@parent")
        kids = [fs.create_fact(subject_key="leicester", predicate="OTHER",
                               fact_text=f"child {i}", basis="fixture",
                               fact_key=f"leicester#OTHER@kid{i}")[0]
                for i in range(2)]
        eid8 = _ev(st, cid, "bbc.co.uk", "split story", BODY_ORIGINAL, n=300)
        fs.link_evidence(parent.fact_id, eid8)
        FH.audit_split(fs, parent.fact_id, [k.fact_id for k in kids],
                       actor="fixture", reason="三件事混在一起")
        res = FH.resolve(fs, parent.fact_id)
        ev = [e for e in FH.chain(fs, parent.fact_id) if e.action == "SPLIT"][0]
        out.append(_r("S08", SCENARIOS[7][1], "fixture",
                      res["resolved"] and len(ev.payload["children"]) == 2,
                      f"parent 仍在库中可解析（{res['fact_id']}），"
                      f"历史记录 {len(ev.payload['children'])} 个子事实，"
                      f"原证据关联未断："
                      f"{len(fs.evidence_for_fact(parent.fact_id))} 条"))

        # ---- S09 合并后历史 ID 可追溯 ----
        a, _ = fs.create_fact(subject_key="leicester", predicate="OTHER",
                              fact_text="merge target", basis="fixture",
                              fact_key="leicester#OTHER@mt")
        b, _ = fs.create_fact(subject_key="leicester", predicate="OTHER",
                              fact_text="merge source", basis="fixture",
                              fact_key="leicester#OTHER@ms")
        eid9 = _ev(st, cid, "theguardian.com", "merge story", BODY_OTHER, n=400)
        fs.link_evidence(b.fact_id, eid9)
        FH.audit_merge(fs, a.fact_id, [b.fact_id], actor="fixture",
                       reason="其实是同一件事")
        res9 = FH.resolve(fs, b.fact_id)
        out.append(_r("S09", SCENARIOS[8][1], "fixture",
                      res9["fact_id"] == a.fact_id and res9["hops"] == 1,
                      f"源事实 {b.fact_id} → {res9['fact_id']}（{res9['hops']} 跳），"
                      f"evidence 已搬运 "
                      f"{len(fs.evidence_for_fact(a.fact_id))} 条，"
                      f"源事实状态 "
                      f"{fs.get_fact(b.fact_id).status}"))

        # ---- S10 审批失败后历史与状态一致 ----
        from entities import CandidateLedger
        led = CandidateLedger(st)
        for i in range(3):
            led.propose("zz fixture person", "PERSON", method=f"F{i}",
                        confidence=0.1)
        cid10 = [c for c in led.list_candidates(limit=300)
                 if c.get("surface") == "zz fixture person"][0]["candidate_id"]
        before_status = st.get_entity(cid10)["verification_status"]
        before_audit = len(CH.records(st, cid10))

        def _boom(*a, **k):
            raise RuntimeError("injected failure: upsert_entity")

        failed = False
        with _Patch(st, "upsert_entity", _boom):
            try:
                led.approve(cid10, actor="fixture", note="应当失败")
            except Exception:                            # noqa: BLE001
                failed = True
        after_status = st.get_entity(cid10)["verification_status"]
        after_audit = len(CH.records(st, cid10))
        out.append(_r("S10", SCENARIOS[9][1], "fixture",
                      failed and before_status == after_status
                      and before_audit == after_audit,
                      f"注入 upsert 失败：异常已抛={failed}，状态 "
                      f"{before_status}→{after_status}（未变），审计条数 "
                      f"{before_audit}→{after_audit}（未增量，无半成品）"))

        # ---- S11 归档后仍可查询 ----
        total11 = len(CH.records(st, cid10))
        rep11 = CA.archive(st, candidate_id=cid10, keep_recent=1)
        merged = CH.records(st, cid10)
        ver = CA.verify_after_archive(st, cid10)
        out.append(_r("S11", SCENARIOS[10][1], "fixture",
                      len(merged) == total11 and ver["ok"],
                      f"归档 {rep11['moved']} 条后合并查询仍为 "
                      f"{len(merged)}/{total11} 条，seq 连续，"
                      f"哈希链 ok={ver['chain_ok']}"))
        return out
    finally:
        fs.close()


def run(replay_db: str, fixture_db: str) -> dict:
    fs = FS.open_with_facts(replay_db)
    try:
        real = check_real(fs)
    finally:
        fs.close()
    fix = check_fixture(fixture_db)
    allrows = real + fix
    by_kind = {}
    for r in allrows:
        k = r["kind"]
        by_kind.setdefault(k, {"total": 0, "pass": 0, "fail": 0})
        by_kind[k]["total"] += 1
        by_kind[k]["pass"] += 1 if r["status"] == "PASS" else 0
        by_kind[k]["fail"] += 1 if r["status"] != "PASS" else 0
    return {
        "declared": len(SCENARIOS),
        "covered": len(allrows),
        "pass": sum(1 for r in allrows if r["status"] == "PASS"),
        "by_kind": by_kind,
        "rows": allrows,
        "missing": [s for s in SCENARIOS if s[0] not in
                    {r["id"] for r in allrows}],
    }


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", default="db/phase15_replay.db")
    ap.add_argument("--fixture", default="db/phase15_fixture.db")
    ap.add_argument("--out", default="queries/e2e_scenarios.json")
    a = ap.parse_args()
    if os.path.exists(a.fixture):
        os.remove(a.fixture)
    rep = run(a.replay, a.fixture)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1, default=str)
    for r in rep["rows"]:
        print(f"{r['id']} {r['status']:4} [{r['kind']:7}] {r['name']} "
              f"—— {r['detail']}")
    print(f"\n覆盖 {rep['covered']}/{rep['declared']}，通过 {rep['pass']}"
          f"（真实 {rep['by_kind'].get('real', {}).get('pass', 0)}"
          f"/{rep['by_kind'].get('real', {}).get('total', 0)}，"
          f"构造 {rep['by_kind'].get('fixture', {}).get('pass', 0)}"
          f"/{rep['by_kind'].get('fixture', {}).get('total', 0)}）")
    return 0 if rep["pass"] == rep["declared"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
