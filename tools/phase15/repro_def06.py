"""DEF-06 复现：候选历史在第 21 次发现后丢失（PHASE-15 LINE C）。

## 真实触发路径

    entities.CandidateLedger.propose()
      └─ history.append({...})                      # 追加第 N 条
      └─ merged["history"] = history[-20:]          # ← entities.py:1256 就地截断
      └─ store.upsert_entity(..., attributes=merged)

    entities.CandidateLedger._transition()
      └─ history.append({...})                      # 审批/状态迁移
      └─ attrs["history"] = history[-20:]           # ← entities.py:1311 同一上限

## 为什么是"丢失"而不是"归档"

截断发生在**写入之前**。第 21 条产生时，前 20 条里有 1 条被从 list 里剔除，
然后才 `upsert_entity` 覆盖写回。因此库里从未存在过第 1 条与第 21 条并存的
状态 —— 没有副本、没有旁路表、没有 WAL 之外的痕迹。这不是"删了还能找回来"，
是"从来没写进去"。

## 为什么更严重

`history` 与 `audit` 是**两个独立数组**：`audit` 上限 50 只记审批，
`history` 上限 20 记发现 + 审批。于是：

  · 20 次以上的重复发现，会把**审批行**挤出 history（审批行为在 history 里消失）；
  · 审批行仍在 `audit` 里，但 `audit` 没有发现行，两边都看不全。

`history` 是候选详情页展示的那一份，所以运维看到的是"这条候选没有任何审批记录"。

## 运行

    python tools/phase15/repro_def06.py [--n 25]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

import entities as E          # noqa: E402
import intel_store as S       # noqa: E402

LIMIT = 20


def run(n_propose: int = 21, extra_transitions: int = 0,
        *, enable_sink: bool = False) -> dict:
    """`enable_sink=True` 时装上 `candidate_history` 的 sink，用于前后对比。

    每次发现用不同的 `method`，让每条 history 条目**可区分**。
    若全部同秒同 method，`candidate_history` 会按确定性 ID 合并成 1 条 ——
    那是幂等（重复运行保护），不是丢失；两种情形在报告里必须分开说。
    """
    d = tempfile.mkdtemp(prefix="def06_")
    st = S.open_store(os.path.join(d, "t.db"))
    led = E.CandidateLedger(st)
    sink_on = False
    if enable_sink:
        import candidate_history as CH
        CH.install(st)
        sink_on = True
    out = {"store": os.path.join(d, "t.db"), "propose": n_propose,
           "transitions": extra_transitions, "sink": sink_on}
    try:
        for i in range(n_propose):
            led.propose("zz repeat", "PERSON", method=f"REPRO-{i}",
                        confidence=0.1)

        cand = [c for c in led.list_candidates(limit=200)
                if c.get("surface") == "zz repeat"][0]
        cid = cand["candidate_id"]
        row = st.get_entity(cid)
        hist = json.loads(row["attributes"]).get("history") or []
        out["candidate_id"] = cid
        out["history_len"] = len(hist)
        out["expected_len_without_loss"] = n_propose
        out["lost"] = max(0, n_propose - len(hist))
        out["first_at"] = hist[0]["at"] if hist else None
        out["last_at"] = hist[-1]["at"] if hist else None
        out["all_methods_present"] = sorted(
            (h.get("note") or "") for h in hist)[:3]
        out["truncated_at_limit"] = len(hist) == LIMIT

        if sink_on:
            import candidate_history as CH
            out["audit"] = CH.stats(st)
            out["completeness"] = CH.completeness(st, cid)
            out["verify"] = CH.verify(st, cid)
            recs = CH.records(st, cid)
            out["audit_methods"] = sorted(
                {(_payload(r).get("note") or "") for r in recs})[:5]
            out["audit_total"] = len(recs)

        # 追加审批，观察审批行是否挤掉发现行
        if extra_transitions:
            for i in range(extra_transitions):
                try:
                    led.approve(cid, actor=f"reviewer{i}", note=f"第 {i} 次审批")
                except Exception as e:                      # noqa: BLE001
                    out["approve_error"] = f"{type(e).__name__}: {e}"
                    break
            attrs = json.loads(st.get_entity(cid)["attributes"])
            h2 = attrs.get("history") or []
            out["after_approve"] = {
                "history_len": len(h2),
                "history_actions": [x.get("action") or x.get("status") for x in h2],
                "audit_len": len(attrs.get("audit") or []),
                "discovery_rows_in_history":
                    sum(1 for x in h2 if x.get("actor") == "discovery"),
                "approval_rows_in_history":
                    sum(1 for x in h2 if x.get("actor") != "discovery"),
            }
            if sink_on:
                import candidate_history as CH
                out["after_approve"]["audit_records"] = len(CH.records(st, cid))
                out["after_approve"]["audit_approvals"] = len(
                    CH.approval_history(st, cid))
        return out
    finally:
        st.close()


def _payload(r):
    import json as _j
    p = r.get("payload")
    if isinstance(p, dict):
        return p
    try:
        return _j.loads(p or "{}")
    except (TypeError, ValueError):
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=21)
    ap.add_argument("--transitions", type=int, default=3)
    ap.add_argument("--sink", action="store_true",
                    help="启用 candidate_history sink（修复后对照）")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    rep = run(a.n, a.transitions, enable_sink=a.sink)
    rep["limit"] = LIMIT
    txt = json.dumps(rep, ensure_ascii=False, indent=1)
    print(txt)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt + "\n")
    if a.sink:
        ok = (rep.get("completeness", {}).get("missing_in_audit") == 0
              and rep.get("audit_total", 0) >= a.n
              and rep.get("verify", {}).get("ok"))
        print("\nverdict:", "FIXED_AND_VERIFIED（审计表完整保留 "
              f"{rep.get('audit_total')} 条，缺失 0）" if ok
              else "FIXED_NOT_VERIFIED")
        return 0 if ok else 1
    verdict = ("REPRODUCED（第 21 次发现后历史被截断丢失）"
               if rep["lost"] > 0 else "NOT_REPRODUCED")
    print("\nverdict:", verdict)
    return 0 if rep["lost"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
