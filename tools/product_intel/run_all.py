#!/usr/bin/env python3
"""PRODUCT-INTEL-01 · 五线统一执行入口。

依次跑 A/B/C/D/E 五线，把每一线的结构化结果写成 JSON，
并输出一份汇总。所有产物写到**交付目录**，不写开发仓。
"""

from __future__ import annotations

import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT_DIR = pathlib.Path("D:/英超/deliverables/FIO-PRODUCT-INTEL-01/evidence")

from tools.product_intel import (  # noqa: E402
    line_a_events, line_b_sources, line_c_claims, line_d_topics, line_e_drafts,
)


def run() -> dict:
    results = {}
    for key, mod in (
        ("A_events", line_a_events),
        ("B_sources", line_b_sources),
        ("C_claims", line_c_claims),
        ("D_topics", line_d_topics),
        ("E_drafts", line_e_drafts),
    ):
        try:
            results[key] = mod.run()
        except Exception as exc:  # 单线失败不掩盖其他线
            results[key] = {"status": "BLOCKED",
                            "error": f"{type(exc).__name__}: {exc}"}

    a = results["A_events"]
    b = results["B_sources"]
    c = results["C_claims"]
    d = results["D_topics"]
    e = results["E_drafts"]

    summary = {
        "task": "FIO-PRODUCT-INTEL-01",
        "lines": {
            "A_events": {
                "status": "OK" if a.get("events") else "BLOCKED",
                "samples": a.get("counts", {}).get("samples"),
                "events": a.get("counts", {}).get("events"),
                "evidence_distribution": {
                    k: a.get("counts", {}).get(k) for k in
                    ("official_confirmed", "multi_source", "conflicting", "single_source")
                },
            },
            "B_sources": {
                "status": "OK" if b.get("sources") else "BLOCKED",
                "sources": b.get("registry_count"),
                "credibility_projection": b.get("distributions", {}).get("credibility_tier"),
                "missing_fields": [f["field"] for f in b.get("field_audit", [])
                                   if f["status"] in ("无",)],
            },
            "C_claims": {
                "status": "OK" if c.get("claims") else "BLOCKED",
                **{k: c.get("counts", {}).get(k) for k in
                   ("claims", "evidence", "clusters", "claim_evidence_pairs")},
                "status_distribution": c.get("counts", {}).get("status_distribution"),
            },
            "D_topics": {
                "status": d.get("status"),
                "count": d.get("validation", {}).get("count"),
                "count_ok": d.get("validation", {}).get("count_ok"),
                "rules_passed": d.get("validation", {}).get("passed"),
                "lookup_ok": d.get("lookup_verification", {}).get("all_ok"),
                "series": {k: len(v) for k, v in (d.get("series") or {}).items()},
            },
            "E_drafts": {
                "status": "OK" if e.get("drafts") else "BLOCKED",
                "drafts": e.get("counts", {}).get("drafts"),
                "by_platform": e.get("counts", {}).get("by_platform"),
                "compliance_passed": e.get("counts", {}).get("compliance_passed"),
                "compliance_failed": e.get("counts", {}).get("compliance_failed"),
            },
        },
        "acceptance": {
            "samples_ge_10": (a.get("counts", {}).get("samples") or 0) >= 10,
            "events_ge_5": (a.get("counts", {}).get("events") or 0) >= 5,
            "claim_evidence_pairs_ge_10": (c.get("counts", {}).get("claim_evidence_pairs") or 0) >= 10,
            "topics_complete_82": bool(d.get("validation", {}).get("count_ok")),
            "drafts_2_per_platform": all(
                v >= 2 for v in (e.get("counts", {}).get("by_platform") or {}).values()),
            "no_auto_publish": e.get("boundary", {}).get("auto_publish") is False,
        },
        "not_connected": [
            "AI 选择/生成：本批次禁止调用真实模型，事件只到 CANDIDATE，文案为模板拼装",
            "真实采集：样例为本地 fixture",
            "发布与投递：禁止，草稿保持 DRAFT",
        ],
    }
    summary["all_acceptance_passed"] = all(summary["acceptance"].values())
    return {"results": results, "summary": summary}


def main(argv=None) -> int:
    out = run()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    written = []
    for key, data in out["results"].items():
        p = OUT_DIR / f"{key}.json"
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(str(p))
    sp = OUT_DIR / "summary.json"
    sp.write_text(json.dumps(out["summary"], ensure_ascii=False, indent=2), encoding="utf-8")
    written.append(str(sp))

    print(json.dumps(out["summary"], ensure_ascii=False, indent=2))
    print("\n" + "=" * 90)
    for w in written:
        print(f"  wrote {w}")
    print("=" * 90)
    print(f"全部验收项通过：{out['summary']['all_acceptance_passed']}")
    return 0 if out["summary"]["all_acceptance_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
