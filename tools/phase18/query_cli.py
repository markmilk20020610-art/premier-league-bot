"""PHASE-18 查询 CLI：只读执行 §21.2 检索语法。

只读边界
--------
* 用 mode=ro + query_only 打开传入的库，不写库、不建表、不迁移。
* 没有生产查询入口：本 CLI 只接受显式传参的隔离库。
* ``--out`` 只写 JSON 报告文件，不写数据库。

用法：
  python tools/phase18/query_cli.py \
      --event-db <phase15_replay.db> \
      --registry-db <phase17_registry.db> \
      --topics <topic_registry.json> \
      --query 'entity:manutd minsrc:2'
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import topic_query as Q  # noqa: E402


def _text(out: dict) -> str:
    lines = ["query: " + out["query"],
             "readonly: " + str(out["readonly"]),
             "common scopes: " + ", ".join(out["common_scopes"]),
             "unjoinable: " + str(out["unjoinable"])]
    for kind, n in out["counts"].items():
        lines.append(f"{kind}: {n}")
        for row in out["results"].get(kind, [])[:10]:
            label = (row.get("title") or row.get("topic_id") or
                     row.get("candidate_id") or "")
            lines.append(f"  - {label}")
    for d in out["diagnostics"]:
        lines.append("diagnostic: " + d["message"])
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--event-db")
    ap.add_argument("--registry-db")
    ap.add_argument("--topics")
    ap.add_argument("--query", required=True)
    ap.add_argument("--format", choices=("json", "text"), default="json")
    ap.add_argument("--out", help="write JSON report here (never a database)")
    ap.add_argument("--explain-only", action="store_true")
    args = ap.parse_args(argv)

    try:
        plan = Q.parse(args.query)
        if args.explain_only:
            print("\n".join(plan.explain()))
            return 0
        out = Q.run_query(args.query, event_db=args.event_db,
                          registry_db=args.registry_db,
                          topics_json=args.topics)
    except Q.QueryError as exc:
        print(f"QUERY_ERROR: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"INPUT_ERROR: {exc}", file=sys.stderr)
        return 2

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
            fh.write("\n")
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str)
          if args.format == "json" else _text(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
