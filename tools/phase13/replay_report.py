"""重放报告渲染（FIO-PHASE-13 LINE F）。

把 metrics / chain 两份 JSON 渲染成可直接贴进交付件的纯文本。
只做排版，不做二次计算——报告里出现的每个数字都必须能在 JSON 里找到，
否则「报告」与「数据」会各说各话，事后无法对账。
"""

import json
import os
import sys


def _pct(x):
    try:
        return f"{float(x) * 100:.1f}%"
    except Exception:                                  # noqa: BLE001
        return "n/a"


def _sec(title, lines):
    out = [title, "-" * len(title)]
    out.extend(lines)
    out.append("")
    return out


def render(metrics, chain=None, dataset_check=None):
    L = []
    L.append("=" * 78)
    L.append("PHASE-13 真实报道重放报告")
    L.append("=" * 78)
    L.append("")

    if dataset_check:
        L += _sec("[1] 数据集覆盖面", [
            f"总篇数            {dataset_check.get('total')}",
            "分类分布          " + ", ".join(
                f"{k}={v}" for k, v in
                (dataset_check.get("per_category") or {}).items()),
            f"每类下限          {dataset_check.get('min_per_category')}",
            f"校验结论          {'PASS' if not dataset_check.get('short_categories') else 'SHORT'}",
        ])

    b = (metrics or {}).get("body") or {}
    if b:
        per = b.get("per_category") or {}
        rows = ["分类            BODY_OK  PARTIAL  UNAVAIL  FAILED"]
        for cat, cnt in per.items():
            rows.append(f"{cat:15s} {cnt.get('BODY_OK', 0):>7d} "
                        f"{cnt.get('BODY_PARTIAL', 0):>8d} "
                        f"{cnt.get('BODY_UNAVAILABLE', 0):>8d} "
                        f"{cnt.get('FETCH_FAILED', 0):>7d}")
        L += _sec("[2] 正文取回", [
            f"总篇数            {b.get('total')}",
            f"正文可用          {b.get('body_usable')}  （{_pct(b.get('body_usable_rate'))}）",
            f"其中门禁通过      {b['overall'].get('BODY_OK', 0)}  （{_pct(b.get('body_ok_rate'))}）",
            f"取回失败          {b.get('fetch_failed')}",
            "",
        ] + rows)

    t = (metrics or {}).get("time") or {}
    if t:
        L += _sec("[3] 时间字段", [
            f"有 UTC 发布时间    {t.get('published_utc_present')}/{t.get('total')}"
            f"  （{_pct(t.get('published_utc_rate'))}）",
            f"解析失败           {t.get('published_raw_unparsed')}",
            f"完全没有时间        {t.get('no_published_at_all')}",
            "时区偏移分布       " + ", ".join(
                f"{k or 'none'}={v}" for k, v in
                (t.get("offset_distribution") or {}).items()),
            f"first_seen=published {t.get('first_seen_equals_published')}"
            f"  （{_pct(t.get('first_seen_equals_published_rate'))}，"
            "此值越高越可疑：采集时间可能被当成发布时间）",
        ])

    d = (metrics or {}).get("dup") or {}
    if d:
        L += _sec("[4] 重复", [
            f"有正文篇数         {d.get('articles_with_body')}",
            f"不同正文           {d.get('distinct_bodies')}",
            f"重复组             {d.get('duplicate_groups')}",
            f"重复篇数           {d.get('duplicate_articles')}"
            f"  （{_pct(d.get('duplicate_rate'))}）",
        ])

    e = (metrics or {}).get("entity_eval") or {}
    if e:
        L += _sec("[5] 实体识别（黄金集）", [
            f"黄金集篇数         {e.get('gold_articles')}",
            f"参与评估           {e.get('evaluated_articles')}",
            f"TP / FP / FN       {e.get('tp')} / {e.get('fp')} / {e.get('fn')}",
            f"准确率             {_pct(e.get('precision'))}",
            f"召回率             {_pct(e.get('recall'))}",
            "主要误报           " + ", ".join(
                f"{n}×{c}" for n, c in (e.get("top_false_positives") or [])),
            "主要漏检           " + ", ".join(
                f"{n}×{c}" for n, c in (e.get("top_misses") or [])),
        ])

    p = (metrics or {}).get("person_candidate") or {}
    if p:
        L += _sec("[6] 人物写法发现率", [
            f"有正文篇数         {p.get('articles_with_body')}",
            f"检出人物写法       {p.get('articles_with_person_hit')}"
            f"  （{_pct(p.get('rate'))}）",
            "注意：这是写法级发现率，不等于识别准确率。",
        ])

    if chain:
        c = chain.get("counts") or {}
        L += _sec("[7] 端到端链路产出", [
            f"处理篇数           {chain.get('articles_processed')}",
            "行数               " + ", ".join(f"{k}={v}" for k, v in c.items()),
            "Claim 类型         " + ", ".join(
                f"{k}={v}" for k, v in (chain.get("claim_types") or {}).items()),
            "Claim 谓词         " + ", ".join(
                f"{k}={v}" for k, v in
                (chain.get("claim_predicates") or {}).items()),
        ])
        et = chain.get("evidence_time") or {}
        L += _sec("[8] Evidence 时间完整率", [
            f"证据总数           {et.get('total')}",
            f"源站发布时间       {et.get('source_publication_time')}"
            f"  （{_pct(et.get('published_rate'))}）",
            f"采集时间兜底       {et.get('observed_fallback')}"
            f"  （{_pct(et.get('fallback_rate'))}）",
            f"无法判定           {et.get('unknown')}",
        ])
        r = chain.get("relationships") or {}
        L += _sec("[9] Relationship", [
            f"总数               {r.get('total')}",
            "按谓词             " + ", ".join(
                f"{k}={v}" for k, v in (r.get("by_predicate") or {}).items()),
            "按验证状态         " + ", ".join(
                f"{k}={v}" for k, v in
                (r.get("by_verification") or {}).items()),
            "按时间依据         " + ", ".join(
                f"{k}={v}" for k, v in (r.get("by_time_basis") or {}).items()),
            f"空 valid_from      {r.get('empty_valid_from')}",
            f"空 valid_to        {r.get('empty_valid_to')}",
            f"悬挂端点           {len(r.get('dangling_endpoints') or [])}",
            f"平均置信度         {r.get('avg_confidence')}",
        ])
        ca = chain.get("candidates") or {}
        L += _sec("[10] 候选台账", [
            f"候选总数           {ca.get('total')}",
            "按状态             " + ", ".join(
                f"{k}={v}" for k, v in (ca.get("by_status") or {}).items()),
            "写法               " + ", ".join(ca.get("surfaces") or []),
        ])
    return "\n".join(L)


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="PHASE-13 报告渲染")
    p.add_argument("--metrics", required=True)
    p.add_argument("--chain", default="")
    p.add_argument("--dataset-check", default="")
    p.add_argument("--out", default="")
    a = p.parse_args(argv)
    m = json.load(open(a.metrics, encoding="utf-8")) if os.path.exists(a.metrics) else {}
    c = json.load(open(a.chain, encoding="utf-8")) if a.chain and os.path.exists(a.chain) else None
    d = (json.load(open(a.dataset_check, encoding="utf-8"))
         if a.dataset_check and os.path.exists(a.dataset_check) else None)
    text = render(m, c, d)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
