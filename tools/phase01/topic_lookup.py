#!/usr/bin/env python3
"""越位情报局 选题调用 CLI（FIO-PHASE-01-D 交付物）。

数据来源：data/phase01/topics.json（由 tools/phase01/d_topics.py 生成，只读）
原始课题池：D:/越位情报局/01_课题池/课题池_首批82项.xlsx（本工具不写它）

用法：
    python tools/phase01/topic_lookup.py --id VAR-001
    python tools/phase01/topic_lookup.py --title "KMI 小组如何评估关键判罚？"
    python tools/phase01/topic_lookup.py --search 曼城
    python tools/phase01/topic_lookup.py --series REG
    python tools/phase01/topic_lookup.py --stats
    python tools/phase01/topic_lookup.py --new --title "..." --field "REG ..." --reason "..."

退出码：0 命中 / 1 未找到或参数错误 / 2 数据文件缺失
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
TOPICS = ROOT / "data" / "phase01" / "topics.json"
REGISTRY = ROOT / "data" / "phase01" / "new_topic_registry.jsonl"
CLOCK = "2026-11-16T09:28:00+00:00"


def load() -> dict:
    if not TOPICS.exists():
        print(f"数据文件缺失：{TOPICS}\n请先运行 python -m tools.phase01.d_topics", file=sys.stderr)
        raise SystemExit(2)
    return json.loads(TOPICS.read_text(encoding="utf-8"))


def show(t: dict) -> None:
    print(f"{t['topic_id']}  {t['topic_title']}")
    print(f"  系列 {t['series']} | 领域 {t['research_field']} | 优先级 {t['priority']}"
          f" | 形态 {t['content_type']} | 状态 {t['status']}")
    print(f"  主栏目 {t['primary_column']} | 标签 {t['secondary_tags'] or '-'}"
          f" | 信息差 {t['information_gap'] or '-'}")
    if t.get("note"):
        print(f"  备注 {t['note'][:120]}")


def cmd_id(data: dict, rid: str) -> int:
    rid = rid.strip().upper()
    for t in data["topics"]:
        if t["topic_id"] == rid:
            show(t)
            return 0
    print(f"未找到课题编号：{rid}")
    near = [t["topic_id"] for t in data["topics"]
            if t["topic_id"].startswith(rid.split("-")[0])][:5]
    if near:
        print(f"该系列现有编号示例：{', '.join(near)}")
    return 1


def cmd_title(data: dict, title: str) -> int:
    key = title.strip()
    exact = [t for t in data["topics"] if t["topic_title"] == key]
    if exact:
        for t in exact:
            show(t)
        return 0
    print(f"未找到完整标题：{key}\n改用部分匹配：")
    return cmd_search(data, key, quiet=False)


def cmd_search(data: dict, keyword: str, quiet: bool = True) -> int:
    kw = keyword.strip().lower()
    hits = [t for t in data["topics"]
            if kw in t["topic_title"].lower() or kw in t["topic_id"].lower()
            or kw in (t["research_field"] or "").lower()]
    if not hits:
        print(f"没有匹配「{keyword}」的课题")
        return 1
    print(f"命中 {len(hits)} 条：")
    for t in hits:
        print(f"  {t['topic_id']}  {t['topic_title'][:48]}  [{t['status']}]")
    return 0


def cmd_series(data: dict, series: str) -> int:
    pre = series.strip().upper()
    hits = [t for t in data["topics"] if t["series"] == pre]
    if not hits:
        print(f"没有系列 {pre}")
        return 1
    print(f"{pre} 系列 {len(hits)} 项：")
    for t in hits:
        print(f"  {t['topic_id']}  {t['topic_title'][:52]}")
    return 0


def cmd_stats(data: dict) -> int:
    from collections import Counter
    print(f"课题总数 {data['count']}（生成于 {data['generated_at']}）")
    for name, key in (("系列", "series"), ("状态", None), ("主栏目", None)):
        if key:
            c = Counter(t["series"] for t in data["topics"] if t["series"])
        elif name == "状态":
            c = Counter(t["status"] for t in data["topics"])
        else:
            c = Counter(t["primary_column"] for t in data["topics"])
        print(f"  {name}：" + " ".join(f"{k}={v}" for k, v in sorted(c.items())))
    return 0


def cmd_new(data: dict, title: str, field: str, reason: str) -> int:
    """新课题登记：生成编号、写入登记表，**不自动批准、不改原始课题池**。"""
    titles = {t["topic_title"] for t in data["topics"]}
    series = ""
    for pre in data["series"]:
        if pre and pre in field:
            series = pre
            break
    ids = data["series"].get(series, []) if series else []
    nums = [int(i.split("-")[1]) for i in ids if i.split("-")[1].isdigit()]
    new_id = f"{series}-{(max(nums) + 1) if nums else 1:03d}" if series else "NEW-001"

    rec = {
        "new_topic_id": new_id,
        "proposed_title": title.strip(),
        "research_field": field.strip(),
        "reason": reason.strip(),
        "related_topics": [],
        "registration_status": "PENDING_OWNER_APPROVAL",
        "created_at": CLOCK,
        "auto_approved": False,
        "duplicate_of_existing_title": title.strip() in titles,
        "id_rule": "同系列最大编号 + 1；系列未知时置 NEW-xxx 占位",
    }
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    with open(REGISTRY, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"已登记候选课题 {new_id}（状态 {rec['registration_status']}）")
    print(f"  标题：{rec['proposed_title']}")
    print(f"  领域：{rec['research_field']}")
    if rec["duplicate_of_existing_title"]:
        print("  注意：与现有课题标题完全相同，需负责人判定是否为重复投稿")
    print(f"  登记表：{REGISTRY}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="越位情报局选题调用")
    ap.add_argument("--id")
    ap.add_argument("--title")
    ap.add_argument("--search")
    ap.add_argument("--series")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--new", action="store_true")
    ap.add_argument("--field", default="")
    ap.add_argument("--reason", default="")
    a = ap.parse_args(argv)

    data = load()
    if a.id:
        return cmd_id(data, a.id)
    if a.title and not a.new:
        return cmd_title(data, a.title)
    if a.search:
        return cmd_search(data, a.search)
    if a.series:
        return cmd_series(data, a.series)
    if a.stats:
        return cmd_stats(data)
    if a.new:
        if not a.title:
            print("--new 需要 --title", file=sys.stderr)
            return 1
        return cmd_new(data, a.title, a.field, a.reason)
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
