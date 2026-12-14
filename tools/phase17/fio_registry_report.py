"""PHASE-17 真实回放：把三个剩余工具接到 P15 隔离库。

读：PHASE-15 回放库（mode=ro，绝不写）
写：独立的 phase17_registry.db
出：queries/phase17_registry_report.json

用法：
  python tools/phase17/fio_registry_report.py \
      --source <phase15_replay.db> --db <phase17_registry.db> \
      --report <report.json>
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import correction_log as CL  # noqa: E402
import event_registry as ER  # noqa: E402
import source_performance as SP  # noqa: E402


def run(source: str, db: str, report: str) -> dict:
    if os.path.exists(db):
        os.remove(db)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row

    reg = ER.EventRegistry(conn)
    reg.ensure_schema()
    imported = reg.import_from(source, source_label="phase15_replay")

    perf = SP.SourcePerformance(conn)
    perf.ensure_schema()
    rebuilt = perf.rebuild(source)

    log = CL.CorrectionLog(conn)
    log.ensure_schema()
    from_fact = log.ingest_from_fact_history(source)
    from_candidate = log.ingest_from_candidate_history(source)

    out = {
        "source": os.path.basename(source),
        "target_db": os.path.basename(db),
        "event_registry": {
            "import": imported,
            "stats": reg.stats(),
            "verify": reg.verify(),
            "by_status": {r["status"]: r["n"] for r in conn.execute(
                "SELECT status,COUNT(*) n FROM event_registry GROUP BY status")},
            "known_types": sorted({r["event_type"] for r in reg.records()}),
        },
        "source_performance": {
            "rebuild": rebuilt,
            "stats": perf.stats(),
            "verify": perf.verify(),
            "publishers": perf.summary(),
            "top_by_events": sorted(
                perf.summary(),
                key=lambda p: (-p["distinct_events"], p["publisher_id"]))[:10],
        },
        "correction_log": {
            "from_fact_history": from_fact,
            "from_candidate_history": from_candidate,
            "stats": log.stats(),
            "verify": log.verify(),
            "sample": log.records()[:8],
        },
    }
    out["all_verified"] = all(
        out[k]["verify"]["ok"] for k in
        ("event_registry", "source_performance", "correction_log"))
    conn.close()
    with open(report, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
        f.write("\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--report", required=True)
    args = ap.parse_args(argv)
    out = run(args.source, args.db, args.report)
    print("events:", out["event_registry"]["stats"]["events"],
          "verify:", out["event_registry"]["verify"]["ok"])
    print("publishers:", out["source_performance"]["stats"]["publishers"],
          "verify:", out["source_performance"]["verify"]["ok"])
    print("corrections:", out["correction_log"]["stats"]["corrections"],
          "verify:", out["correction_log"]["verify"]["ok"])
    print("all_verified:", out["all_verified"])
    return 0 if out["all_verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
