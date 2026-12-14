"""FIO-PHASE-08 D 线｜Signal → Source 追溯的语义体检（FIO-P8-D-DATA-INTEGRITY）。

PHASE-07 的追溯表里 10 条 Signal 全部指向同一个 raw_item。当时的解释是
「LIMIT 1 取到了 SAME_DOMAIN 那条」。本工具把这件事变成可核对的结论：

  1. 每条 claim 到底有几条证据、其中几条是内容证据、几条是同域噪声；
  2. `LIMIT 1` 取到的那条，在语义上是不是**能支撑该 claim** 的那条；
  3. 如果换成语义最优选择，追溯会不会指向别处（证明「同一个 raw_item」是
     取行规则的产物，不是数据本身只有一条证据）。

用法：
    python tools/phase08/trace_probe.py <replay.db> [n]
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for _p in (REPO, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import intel_store as S                                    # noqa: E402

#: 语义优先级：独立内容证据 > 内容证据 > 自证 > 上下文
_RANK = {"CONTENT_INDEP": 4, "CONTENT": 3, "SELF": 2, "CONTEXT": 1}


def _payload(row):
    p = row.get("payload")
    if isinstance(p, str):
        try:
            return json.loads(p or "{}")
        except Exception:                                  # noqa: BLE001
            return {}
    return p or {}


def _rank(row):
    p = _payload(row)
    tier = p.get("tier")
    if tier == "CONTENT" and p.get("independent") is True:
        return "CONTENT_INDEP"
    if tier in ("CONTENT", "SELF", "CONTEXT"):
        return tier
    # 旧行（无 tier）：只能按 basis 粗分
    return "CONTEXT" if p.get("basis") == "SAME_DOMAIN" else "CONTENT"


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    db = argv[1]
    n = int(argv[2]) if len(argv) > 2 else 10
    store = S.open_store(db)
    try:
        print("库：%s" % db)
        rows = store._conn.execute(
            "SELECT signal_id, signal_type, related_events FROM signals "
            "ORDER BY rowid LIMIT ?", (n,)).fetchall()
        print("\n%-22s %-20s %-14s %-18s %-18s %-6s %-8s"
              % ("signal_id", "type", "event", "claim", "limit1_evidence",
                 "语义", "证据数"))
        print("-" * 108)
        hits = {"limit1_context": 0, "limit1_total": 0, "claims": 0}
        swap = []
        for r in rows:
            ev_ids = json.loads(r["related_events"] or "[]")
            ev_id = ev_ids[0] if ev_ids else ""
            cl = store._conn.execute(
                "SELECT claim_id FROM claims WHERE event_id=? LIMIT 1",
                (ev_id,)).fetchone()
            if not cl:
                print("%-22s %-20s %-14s 断在 CLAIM" % (r["signal_id"],
                                                        r["signal_type"], ev_id))
                continue
            cid = cl["claim_id"]
            evs = [dict(x) for x in store._conn.execute(
                "SELECT * FROM evidence WHERE claim_id=?", (cid,)).fetchall()]
            hits["claims"] += 1
            first = evs[0] if evs else None
            kinds = [_rank(x) for x in evs]
            best = max(evs, key=lambda x: _RANK[_rank(x)]) if evs else None
            hits["limit1_total"] += 1
            if first and _rank(first) == "CONTEXT":
                hits["limit1_context"] += 1
            if first and best and first["evidence_id"] != best["evidence_id"]:
                swap.append((r["signal_id"], cid, first["evidence_id"],
                             _rank(first), best["evidence_id"], _rank(best)))
            print("%-22s %-20s %-14s %-18s %-18s %-6s %-8d"
                  % (r["signal_id"], r["signal_type"], ev_id[:12], cid[:16],
                     (first["evidence_id"] if first else "-"),
                     (_rank(first) if first else "-"), len(evs)))
        print("-" * 108)
        print("抽样的 claim 数：%d ｜ LIMIT 1 取到同域噪声：%d/%d"
              % (hits["claims"], hits["limit1_context"], hits["limit1_total"]))
        print("若改成语义最优取行会换证据的条数：%d" % len(swap))
        for s in swap[:10]:
            print("  %s claim=%s  %s(%s) → %s(%s)"
                  % (s[0], s[1][:12], s[2], s[3], s[4], s[5]))

        print("\n--- 逐 claim 证据构成（全部 claim，不只是抽样）---")
        print("%-20s %6s %8s %8s %8s %8s" %
              ("claim_id", "总数", "独立", "内容", "自证", "上下文"))
        tot = {"n": 0, "ind": 0, "content": 0, "self": 0, "ctx": 0}
        for c in store._conn.execute("SELECT claim_id FROM claims ORDER BY claim_id"):
            evs = [dict(x) for x in store._conn.execute(
                "SELECT * FROM evidence WHERE claim_id=?", (c["claim_id"],)).fetchall()]
            if not evs:
                continue
            ks = [_rank(x) for x in evs]
            a = ks.count("CONTENT_INDEP")
            b = ks.count("CONTENT")
            d = ks.count("SELF")
            e = ks.count("CONTEXT")
            tot["n"] += len(ks)
            tot["ind"] += a
            tot["content"] += b
            tot["self"] += d
            tot["ctx"] += e
            print("%-20s %6d %8d %8d %8d %8d"
                  % (c["claim_id"][:18], len(ks), a, b, d, e))
        print("-" * 108)
        print("合计：证据 %d ｜ 独立内容 %d ｜ 内容 %d ｜ 自证 %d ｜ 上下文 %d"
              % (tot["n"], tot["ind"], tot["content"], tot["self"], tot["ctx"]))
        print("口径：独立内容 = tier=CONTENT 且 independent=True；"
              "自证 = 主张原发媒体；上下文 = 同发布方且文本无关")
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
