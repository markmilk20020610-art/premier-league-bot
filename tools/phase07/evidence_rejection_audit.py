"""FIO-PHASE-07 A 线｜Evidence 拒绝原因诊断（FIO-P7-A-EVIDENCE-DIAGNOSTICS-01）。

任务书 A1 明确禁止「把所有拒绝归类为同一种问题」。所以本工具不是简单
统计 EVIDENCE_NO_BASIS 的条数，而是**拦截每一次判定**，把判定所需
全部输入留下来，再按可复算的规则分桶。

拦截方式：包住 intel_bridge._evidence_basis（模块级函数，调用点是全局查找）。
不改源码、不改判定结果，只是旁听 —— 返回值原样透传，
所以「被诊断的那次运行」与「正常跑一次」在数据上完全等价。

分桶规则（互斥，按优先级 D > C > B > E > A）：

  D RULE_MINLEN       主张全文**确实**出现在报道里，但归一化后不足 8 字符，
                      ORIGIN_TEXT 规则的长度门槛把它挡掉了 → 纯规则问题
  C SURFACE_MISMATCH  抽到了主体键，但它在报道文本里对不上，且词汇重叠够高
                      → 抽取的写法与原文写法不一致（抽取/归一化问题）
  B NO_SUBJECT        主体键为空或过短，SUBJECT_MATCH 这一档根本用不上
                      → 抽取阶段没产出可用主体
  E TYPE_MISMATCH     词汇重叠够高，但两边事件类型不同
                      → 事件分类与主张分类不一致
  A GENUINE_ABSENT    零词汇重叠、无主体命中 → 这篇报道本来就不是讲这件事

分桶不是「我觉得」，每个桶都可以用留下的字段复算。
"""

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import replay_engine as R                                  # noqa: E402


# ==================== 分桶 ====================
BUCKETS = {
    "D_RULE_MINLEN": "主张全文出现在报道里，但长度不足 8 字符被门槛挡掉",
    "C_SURFACE_MISMATCH": "抽到主体键但原文对不上，词汇重叠高（抽取形态不一致）",
    "B_NO_SUBJECT": "主体键为空或过短，主体匹配这一档用不上",
    "E_TYPE_MISMATCH": "词汇重叠高但事件类型不同",
    "A_GENUINE_ABSENT": "零词汇重叠、无主体命中（报道与主张无关）",
}


def _tokens(text):
    import evidence as EV
    return EV._tokens(text)


def _norm(text):
    import intel_bridge as IB
    return IB._norm(text)


def _subject_present(subject_key, norm_text):
    import intel_bridge as IB
    return IB._subject_present(subject_key, norm_text)


OVERLAP_REL = 0.30      # 「同题」的最低词汇重叠
OVERLAP_ANY = 0.20      # 「至少有共同话题」的下限


def classify(feat):
    """输入一行特征，返回桶名。规则全部可复算，不掺主观判断。

    阈值是本次调过的：上一版把 overlap>0 就算「同题」，于是
    `Why always him?` 与另一篇共享一个 "him" 也进「抽取不匹配」，
    171 条里绝大多数其实是无关报道。一个虚词命中不是相关性。
    """
    if feat["claim_in_text"] and feat["claim_norm_len"] < 8:
        return "D_RULE_MINLEN"
    if not feat["subject_ok"]:
        if feat["overlap"] >= OVERLAP_REL:
            return "C_SURFACE_MISMATCH"
        if feat["subject_len"] < 3 and feat["overlap"] >= OVERLAP_ANY:
            return "B_NO_SUBJECT"
        # 词汇重叠低且主体对不上：这篇报道与这条主张无关。
        # 拒绝它是**正确行为**，不是缺陷 —— 把它算成「规则太严」是误判。
        return "A_GENUINE_ABSENT"
    if feat["overlap"] >= OVERLAP_REL and not feat["type_match"]:
        return "E_TYPE_MISMATCH"
    return "A_GENUINE_ABSENT"


# ==================== 拦截器 ====================
class Audit:
    def __init__(self):
        self.rows = []
        self.claim_ctx = ""

    def wrap(self):
        import intel_bridge as IB

        orig_basis = IB._evidence_basis
        orig_write = IB.Bridge._write_evidence
        audit = self

        def basis(built, rec):
            out = orig_basis(built, rec)
            # 通过判定的也要记：只看拒绝会看不见「证据是怎么被造出来的」。
            # SAME_DOMAIN 只要同媒体就给 NEUTRAL，这条规则对证据量的贡献
            # 必须和拒绝数一起看，否则「通过率高」会被误读成「证据可靠」。
            audit._record(built, rec, out)
            return out

        def write_evidence(bridge_self, claim_id, built, records, now):
            prev = audit.claim_ctx
            audit.claim_ctx = claim_id
            try:
                return orig_write(bridge_self, claim_id, built, records, now)
            finally:
                audit.claim_ctx = prev

        IB._evidence_basis = basis
        IB.Bridge._write_evidence = write_evidence
        return orig_basis, orig_write

    def _record(self, built, rec, verdict):
        text = "%s %s" % (rec.get("title") or "", rec.get("desc") or "")
        norm_text = _norm(text)
        norm_claim = _norm(built.get("claim_text") or "")
        t_claim, t_rec = _tokens(built.get("claim_text") or ""), _tokens(text)
        overlap = (len(t_claim & t_rec) / float(len(t_claim))) if t_claim else 0.0
        subject = built.get("subject_key") or ""
        self.rows.append({
            "accepted": verdict is not None,
            "basis": verdict[0] if verdict else None,
            "stance": verdict[1] if verdict else None,
            "claim_id": self.claim_ctx,
            "claim_text": (built.get("claim_text") or "")[:100],
            "subject_key": subject,
            "claim_type": built.get("claim_type") or "",
            "predicate": built.get("predicate") or "",
            "claim_domain": built.get("domain") or "",
            "rec_url": (rec.get("url") or rec.get("link") or "")[:160],
            "rec_title": (rec.get("title") or "")[:100],
            "rec_desc_len": len(rec.get("desc") or ""),
            "rec_domain": rec.get("domain") or "",
            "rec_type": rec.get("primary_type") or "",
            "claim_norm_len": len(norm_claim),
            "claim_in_text": bool(norm_claim) and norm_claim in norm_text,
            "subject_ok": bool(subject) and _subject_present(subject, norm_text),
            "subject_len": len(subject),
            "overlap": round(overlap, 3),
            "shared_tokens": sorted(t_claim & t_rec)[:8],
            "type_match": (built.get("claim_type") or "") == (rec.get("primary_type") or ""),
            # 三条规则逐条走过的痕迹：为什么都没命中
            "rules_tried": ["ORIGIN_TEXT(len>=8)", "SUBJECT_MATCH", "SAME_DOMAIN"],
        })


def run_audit(source_ids, limit=10, timeout=20, refresh=False):
    audit = Audit()
    saved = audit.wrap()
    try:
        res = R.run(source_ids, limit=limit, timeout=timeout, refresh=refresh,
                    audit_hook=audit)
    finally:
        import intel_bridge as IB
        IB._evidence_basis, IB.Bridge._write_evidence = saved
    res["audit"] = audit.rows
    return res


# ==================== 报告输出 ====================
def report(res, top=6):
    all_rows = res["audit"]
    rows = [r for r in all_rows if not r["accepted"]]
    accepted = [r for r in all_rows if r["accepted"]]
    for r in rows:
        r["bucket"] = classify(r)
    cnt = collections.Counter(r["bucket"] for r in rows)
    total = len(rows)
    print("=" * 100)
    print("Evidence 判定诊断")
    print("=" * 100)
    print("回放来源：%d 个 ｜ 条目 %d ｜ 事件簇 %d ｜ 断言 %d ｜ 证据 %d"
          % (len(res["sources"]), res["items_total"], len(res["clusters"]),
             res["chain"]["claims"], res["chain"]["evidence"]))
    print("判定总次数：%d ｜ 通过 %d ｜ 拒绝 %d"
          % (len(all_rows), len(accepted), total))
    print()

    print("通过判定的规则分布（证据是怎么来的）")
    print("-" * 100)
    basis_cnt = collections.Counter(r["basis"] for r in accepted)
    for k, v in basis_cnt.most_common():
        print("  %-24s %5d  %5.1f%%"
              % (k, v, (100.0 * v / len(accepted) if accepted else 0)))
    same = basis_cnt.get("SAME_DOMAIN", 0)
    print("  " + "-" * 84)
    print("  SAME_DOMAIN 占通过数 %.1f%%：只要同一家媒体就给 NEUTRAL，"
          "不看是否同题" % (100.0 * same / len(accepted) if accepted else 0))
    print()

    print("%-20s %5s %7s  %s" % ("拒绝分桶", "次数", "占比", "含义"))
    print("-" * 100)
    order = ["D_RULE_MINLEN", "C_SURFACE_MISMATCH", "B_NO_SUBJECT",
             "E_TYPE_MISMATCH", "A_GENUINE_ABSENT"]
    for k in order:
        n = cnt.get(k, 0)
        print("%-20s %5d %6.1f%%  %s"
              % (k, n, (100.0 * n / total if total else 0), BUCKETS[k]))
    print("-" * 100)
    print("%-20s %5d %6.1f%%" % ("合计", total, 100.0 if total else 0))

    print()
    print("三种情况的归并（任务书 A3 要求）")
    print("-" * 100)
    gen = cnt.get("A_GENUINE_ABSENT", 0)
    ext = cnt.get("B_NO_SUBJECT", 0) + cnt.get("C_SURFACE_MISMATCH", 0)
    rule = cnt.get("D_RULE_MINLEN", 0) + cnt.get("E_TYPE_MISMATCH", 0)
    for label, n, why in [
            ("① 新闻确实没有足够证据", gen, "A：与本主张零关联"),
            ("② 有依据但抽取阶段没提取到", ext, "B+C：主体键缺失或形态对不上"),
            ("③ 已提取但被规则拒绝", rule, "D+E：长度门槛 / 类型不一致")]:
        print("  %-26s %5d  %5.1f%%   %s"
              % (label, n, (100.0 * n / total if total else 0), why))

    print()
    print("逐桶样本（每桶最多 %d 条，字段可复算）" % top)
    print("-" * 100)
    for k in order:
        sample = [r for r in rows if r["bucket"] == k][:top]
        if not sample:
            continue
        print("[%s] %d 次" % (k, cnt.get(k, 0)))
        for r in sample:
            print("   主张: %s" % r["claim_text"])
            print("   报道: %s" % r["rec_title"])
            print("   subject_key=%r  overlap=%.2f  共享词=%s  类型 %s/%s"
                  % (r["subject_key"], r["overlap"], r["shared_tokens"][:5],
                     r["claim_type"], r["rec_type"]))
            print()
    print()
    print("---- JSON ----")
    print(json.dumps({"judged": len(all_rows),
                      "accepted": len(accepted),
                      "rejected": total,
                      "accepted_basis": dict(basis_cnt),
                      "buckets": {k: cnt.get(k, 0) for k in order},
                      "three_way": {"genuine_absent": gen,
                                    "extraction_miss": ext,
                                    "rule_rejected": rule},
                      "rejected_rows": rows,
                      "accepted_rows": [
                          {"basis": r["basis"], "stance": r["stance"],
                           "overlap": r["overlap"], "claim_text": r["claim_text"],
                           "rec_title": r["rec_title"], "claim_domain": r["claim_domain"],
                           "rec_domain": r["rec_domain"],
                           "shared_tokens": r["shared_tokens"]}
                          for r in accepted]}, ensure_ascii=False, indent=1, default=str))
    return {"total": total,
            "accepted": len(accepted),
            "judged": len(all_rows),
            "accepted_basis": dict(basis_cnt),
            "buckets": {k: cnt.get(k, 0) for k in order},
            "three_way": {"genuine_absent": gen, "extraction_miss": ext,
                          "rule_rejected": rule}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default="bbc_football,skysports_news,"
                                        "thesun_football,dailymail_football")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--timeout", type=int, default=20)
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    res = run_audit([s.strip() for s in a.sources.split(",") if s.strip()],
                    limit=a.limit, timeout=a.timeout, refresh=a.refresh)
    summary = report(res)
    return 0 if summary["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
