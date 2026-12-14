"""PHASE-18 真实回放：对隔离库执行一组查询并留存只读证据。

读：PHASE-15 回放库 / PHASE-17 注册表库 / 82 项课题索引（全部只读）
写：仅 JSON 报告文件；报告前后比对源库 SHA256，确认查询过程零写入。

用法：
  python tools/phase18/query_replay.py \
      --event-db <phase15_replay.db> --registry-db <phase17_registry.db> \
      --topics <topic_registry.json> --report <phase18_query_report.json>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import topic_query as Q  # noqa: E402

QUERIES = (
    ("entity_case", 'entity:"Man United"'),
    ("source_strict", "source:bbc minsrc:2"),
    ("status", "status:DISPUTED"),
    ("fact", "fact:fct_c88c25320524"),
    ("topic", "topic:VAR-003"),
    ("domain", "domain:F"),
    ("time_strict", "since:2026-01-01T00:00:00Z minsrc:2"),
    ("union_guard", "minsrc:2"),
    ("disjoint_scopes", "topic:VAR-001 entity:manutd"),
    ("injection_like", "source:\"' OR 1=1 --\""),
)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run(event_db: str, registry_db: str, topics: str, report: str) -> dict:
    inputs = {"event_db": event_db, "registry_db": registry_db,
              "topics": topics}
    before = {k: _sha256(v) for k, v in inputs.items()}
    rows = []
    for name, query in QUERIES:
        out = Q.run_query(query, event_db=event_db, registry_db=registry_db,
                          topics_json=topics)
        sample = []
        for kind in Q.ALL_KINDS:
            sample.extend(dict(r, record_type=kind)
                          for r in out["results"].get(kind, [])[:3])
        rows.append({
            "name": name,
            "query": query,
            "counts": out["counts"],
            "unjoinable": out["unjoinable"],
            "common_scopes": out["common_scopes"],
            "diagnostics": out["diagnostics"],
            "sample": sample,
        })
    after = {k: _sha256(v) for k, v in inputs.items()}
    out = {
        "spec": Q.SPEC_VERSION,
        "inputs": {k: os.path.basename(v) for k, v in inputs.items()},
        "sha256_before": before,
        "sha256_after": after,
        "readonly_confirmed": before == after,
        "queries": rows,
    }
    Path(report).parent.mkdir(parents=True, exist_ok=True)
    with open(report, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
        fh.write("\n")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--event-db", required=True)
    ap.add_argument("--registry-db", required=True)
    ap.add_argument("--topics", required=True)
    ap.add_argument("--report", required=True)
    args = ap.parse_args(argv)
    out = run(args.event_db, args.registry_db, args.topics, args.report)
    for r in out["queries"]:
        print(f"{r['name']}: {r['counts']} unjoinable={r['unjoinable']}")
    print("readonly_confirmed:", out["readonly_confirmed"])
    return 0 if out["readonly_confirmed"] else 1


if __name__ == "__main__":
    sys.exit(main())
