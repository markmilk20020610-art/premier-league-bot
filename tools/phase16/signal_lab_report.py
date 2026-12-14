"""把 PHASE-15 回放库的事件支撑折算成信号观测，写入隔离实验室库。

只读打开来源库；只写独立的 lab.db。没有真实结果数据时不出决策、不出概率，
报告里明确写 NEED_MORE_DATA，避免把"信号观测"伪装成"预测有效性"。
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import signal_lab as L  # noqa: E402


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(source_db, lab_db, report_path, split_at):
    if not os.path.exists(source_db):
        raise SystemExit(f"来源库不存在: {source_db}")
    src = sqlite3.connect(f"file:{source_db.replace(chr(92), '/')}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    lab = sqlite3.connect(lab_db)
    lab.row_factory = sqlite3.Row
    L.ensure_schema(lab)

    definition = L.define(
        lab, name="同一 Fact 达到两家独立发布方",
        mechanism="event_support.event_publishers >= 2（org 去重，不累加不同 Fact）",
        event_type="ANY", direction="POSITIVE", strength_scale="0/1",
        dependency_group="publisher-org",
        observation_rule="读取 P15 event_support，按 computed_at 记录观测时间",
        missing_semantics="MISSING")

    rows = src.execute(
        "SELECT event_id, event_publishers, is_multi_source, computed_at "
        "FROM event_support ORDER BY event_id").fetchall()
    rows = [dict(r) for r in rows]
    cutoff = max((r["computed_at"] for r in rows), default=dt.datetime.now(dt.timezone.utc)
                 .isoformat(timespec="seconds").replace("+00:00", "Z"))
    observed = 0
    for r in rows:
        at = r["computed_at"] or cutoff
        current = L.observe(
            lab, signal_id=definition["signal_id"], subject=r["event_id"],
            event_id=r["event_id"], observed_at=at, as_of=cutoff,
            value=1.0 if r["event_publishers"] >= 2 else 0.0,
            strength=1.0 if r["event_publishers"] >= 2 else 0.4,
            source_refs=[os.path.basename(source_db), r["event_id"]])
        if current["status"] == "OBSERVED":
            observed += 1

    ev = L.evaluate(lab, signal_id=definition["signal_id"],
                    split_at=split_at, as_of=cutoff)
    drift = L.drift(lab, signal_id=definition["signal_id"],
                    split_at=split_at, as_of=cutoff)
    rep = L.report(lab)
    multi = sum(1 for r in rows if r["event_publishers"] >= 2)
    out = {
        "source_db": os.path.abspath(source_db),
        "source_sha256": _sha256(source_db),
        "source_mode": "sqlite read-only URI",
        "lab_db": os.path.abspath(lab_db),
        "contract": "signal-lab-p16.1",
        "definition": definition,
        "source_event_support_rows": len(rows),
        "observations_written": observed,
        "events_signal_on": multi,
        "events_signal_off": len(rows) - multi,
        "outcomes_available": rep["outcomes_count"] > 0,
        "evaluation": ev,
        "drift": drift,
        "lab_report": rep,
        "decision": "NEED_MORE_DATA",
        "decision_reason": (
            "回放库没有真实结果（HIT/MISS）记录；只有信号观测，不能评估有效性，"
            "也不能生成概率。需先按手册 17.3 定义事件判定与时间窗并积累结果。"),
        "limitations": [
            "event_support 的 computed_at 是重算时间，不是记者首次观测时间；本批仅作机制演示。",
            "49 条真实样本中 0 条转载/通稿，依赖组拆分未取得真实反例。",
            "本工具不修改 P15 回放库，也不写生产库。",
        ],
    }
    os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
        f.write("\n")
    src.close()
    lab.close()
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--source", required=True)
    p.add_argument("--lab", required=True)
    p.add_argument("--report", required=True)
    p.add_argument("--split-at", default="2026-11-19T12:37:03Z")
    a = p.parse_args()
    r = run(a.source, a.lab, a.report, a.split_at)
    print(json.dumps({
        "observations_written": r["observations_written"],
        "events_signal_on": r["events_signal_on"],
        "decision": r["decision"],
        "drift": r["drift"]["status"],
        "report": os.path.abspath(a.report),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
