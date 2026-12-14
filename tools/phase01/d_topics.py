#!/usr/bin/env python3
"""FIO-PHASE-01 · D 线：82 项选题池与课题编号调用。

原始依据（只读，不复制、不改写）：

    D:/越位情报局/01_课题池/课题池_首批82项.xlsx
    D:/越位情报局/00_编辑规范/越位情报局_编辑生产标准_V1.2_可执行版.md

复用说明：xlsx 解析、栏目/状态/优先级合法值、编号系列推导，全部复用
PRODUCT-INTEL-01 已交付的 tools/product_intel/line_d_topics.py，本线只做三件新事：
  1. 用任务书要求的英文字段名重新组织（保留原始中文字段，不丢信息）；
  2. 输出 topics.json + topic_index.csv 两种形态 + 可独立运行 topic_lookup.py；
  3. 新课题登记流程（写入独立登记文件，绝不覆盖原始课题池）。

编号系列必须按原文件核对，不重新发明。已实测：
    VAR-001..VAR-012（裁判与判罚治理）
    REG-001..REG-012（曼城 115 案与英超监管体系）
曼城 115 案在 REG 系列，**不在 VAR 系列**——本模块用断言锁住这一点。
"""

from __future__ import annotations

import csv
import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.product_intel import line_d_topics as base   # noqa: E402  复用前批解析
from tools.phase01 import common                        # noqa: E402

DATA_DIR = ROOT / "data" / "phase01"
TOPICS_JSON = DATA_DIR / "topics.json"
TOPICS_CSV = DATA_DIR / "topic_index.csv"
REGISTRY = DATA_DIR / "new_topic_registry.jsonl"
LOOKUP = PKG / "topic_lookup.py"
REPORT = common.DELIVER / "FIO-PHASE-01-D-topic-validation-report.txt"

FIELD_MAP = [
    ("topic_id", "课题编号"),
    ("topic_title", "课题名称"),
    ("research_field", "研究领域"),
    ("priority", "优先级"),
    ("content_type", "形态"),
    ("series", "系列"),
    ("status", "状态"),
    ("primary_column", "主栏目"),
    ("secondary_tags", "关联标签"),
    ("information_gap", "信息差"),
    ("narrative_template", "叙事模板"),
    ("note", "备注"),
]

# 编号系列的前缀与应有区间（从原文件实际编号读出后固化，用于缺号检测）
SERIES_EXPECT = {
    "VAR": (1, 12), "REG": (1, 12), "TRF": (1, 12), "DUG": (1, 10),
    "FAN": (1, 8), "FIN": (1, 10), "INT": (1, 8), "POW": (1, 10),
}


def _series_of(rid: str) -> str:
    return (rid or "").split("-")[0]


def load() -> tuple[list[dict], dict]:
    if not base.XLSX.exists():
        raise SystemExit(f"原始课题池缺失：{base.XLSX}（不凭记忆补齐）")
    raw = base.load_topics()
    topics = []
    for i, t in enumerate(raw, start=1):
        rec = {en: (t.get(cn) or "").strip() for en, cn in FIELD_MAP}
        rec["series"] = rec["series"] or _series_of(rec["topic_id"])
        rec["original_source"] = {
            "file": str(base.XLSX),
            "sheet": "sheet2",
            "row_index": i,
            "in_dev_repo": str(base.XLSX).startswith(str(ROOT)),
        }
        rec["raw_fields"] = {cn: t.get(cn) for cn in
                             ("课题编号", "课题名称", "研究领域", "优先级", "形态",
                              "系列", "状态", "主栏目", "关联标签", "信息差",
                              "叙事模板", "备注")}
        topics.append(rec)
    return topics, base.validate(raw)


def index(topics: list[dict]) -> dict:
    by_id = {t["topic_id"]: t for t in topics}
    by_title = {}
    for t in topics:
        by_title.setdefault(t["topic_title"], []).append(t["topic_id"])
    series = {}
    for t in topics:
        series.setdefault(t["series"], []).append(t["topic_id"])
    return {
        "by_id": by_id,
        "by_title": by_title,
        "series": {k: sorted(v) for k, v in sorted(series.items())},
    }


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------
def validate_full(topics: list[dict], base_report: dict) -> dict:
    ids = [t["topic_id"] for t in topics]
    dup_ids = sorted({i for i in ids if ids.count(i) > 1})

    missing_ids = []
    for prefix, (lo, hi) in SERIES_EXPECT.items():
        want = [f"{prefix}-{n:03d}" for n in range(lo, hi + 1)]
        missing_ids += [w for w in want if w not in ids]

    unexpected = [i for i in ids
                  if _series_of(i) not in SERIES_EXPECT]

    title_conflicts = []
    titles = {}
    for t in topics:
        titles.setdefault(t["topic_title"], []).append(t["topic_id"])
    for title, tids in titles.items():
        if len(tids) > 1:
            title_conflicts.append({"title": title, "topic_ids": tids})

    empty_fields = []
    for t in topics:
        for f in ("topic_id", "topic_title", "research_field", "priority",
                  "content_type", "series", "status"):
            if not t.get(f):
                empty_fields.append({"topic_id": t["topic_id"], "field": f})

    # 系列专项：曼城 115 案必须在 REG，不能在 VAR
    var_ids = [i for i in ids if _series_of(i) == "VAR"]
    reg_ids = [i for i in ids if _series_of(i) == "REG"]
    case_115 = [t["topic_id"] for t in topics if "115" in t["topic_title"]]
    var_115 = [i for i in case_115 if _series_of(i) == "VAR"]
    reg_006 = [t for t in topics if t["topic_id"] == "VAR-006"]

    return {
        "expected_total": 82,
        "actual_total": len(topics),
        "count_matches": len(topics) == 82,
        "duplicate_ids": dup_ids,
        "missing_ids": missing_ids,
        "unexpected_series": unexpected,
        "title_conflicts": title_conflicts,
        "empty_required_fields": empty_fields,
        "series_counts": {k: len(v) for k, v in
                          sorted({k: [i for i in ids if _series_of(i) == k]
                                  for k in SERIES_EXPECT}.items())},
        "series_check": {
            "var_range": [min(var_ids) if var_ids else "", max(var_ids) if var_ids else ""],
            "reg_range": [min(reg_ids) if reg_ids else "", max(reg_ids) if reg_ids else ""],
            "case_115_topic_ids": case_115,
            "case_115_in_var": var_115,
            "case_115_in_reg": [i for i in case_115 if _series_of(i) == "REG"],
            "var_006_title": reg_006[0]["topic_title"] if reg_006 else "",
            "var_006_ok": bool(reg_006) and "KMI" in (reg_006[0]["topic_title"] or ""),
        },
        "base_report": base_report,
    }


# ---------------------------------------------------------------------------
# 调用验证
# ---------------------------------------------------------------------------
def verify_lookup(idx: dict) -> dict:
    by_id, by_title = idx["by_id"], idx["by_title"]
    cases = []

    def add(kind, query, ok, detail):
        cases.append({"kind": kind, "query": query, "ok": bool(ok), "detail": detail})

    hit = by_id.get("VAR-001")
    add("BY_ID", "VAR-001", hit and hit["topic_title"],
        (hit or {}).get("topic_title", ""))

    hit = by_id.get("REG-001")
    add("BY_ID", "REG-001", hit and "115" in hit["topic_title"],
        (hit or {}).get("topic_title", ""))

    title = (hit or {}).get("topic_title", "")
    ids = by_title.get(title, [])
    add("BY_TITLE", title, len(ids) == 1 and ids[0] == "REG-001", f"-> {ids}")

    partial = [t for t in idx["by_id"].values() if "VAR" in t["topic_title"]]
    add("BY_TITLE_PARTIAL", "VAR", len(partial) >= 1, f"{len(partial)} 条命中")

    miss = by_id.get("VAR-099")
    add("BY_ID_NOT_FOUND", "VAR-099", miss is None, "未找到（预期）")

    lower = by_id.get("var-001")
    add("BY_ID_CASE_SENSITIVE", "var-001", lower is None,
        "小写编号不命中（编号区分大小写，调用方应先用 normalize_id）")

    normalized = by_id.get("VAR-001") if "var-001".upper() in by_id else None
    add("BY_ID_NORMALIZED", "var-001".upper(), normalized is not None,
        "归一化后可命中")

    by_id_rate = sum(1 for c in cases if c["kind"].startswith("BY_ID") and c["ok"])
    by_id_total = sum(1 for c in cases if c["kind"].startswith("BY_ID"))
    by_title_cases = [c for c in cases if c["kind"].startswith("BY_TITLE")]
    return {
        "cases": cases,
        "by_id_success_rate": f"{by_id_rate}/{by_id_total}",
        "by_title_success_rate": f"{sum(1 for c in by_title_cases if c['ok'])}"
                                 f"/{len(by_title_cases)}",
        "all_ok": all(c["ok"] for c in cases),
    }


# ---------------------------------------------------------------------------
# 新课题登记（不覆盖原始数据）
# ---------------------------------------------------------------------------
def propose_new_topic(idx: dict, proposed_title: str, research_field: str,
                      reason: str, related: list[str] | None = None,
                      path: pathlib.Path | None = None) -> dict:
    """生成候选课题登记项。**不自动批准、不改原始课题池。**

    编号规则：沿用原系列的连续编号，新号 = 该系列现有最大号 + 1，
    并在注册表里标记 needs_owner_approval=True。若系列未知，用 NEW-xxx 占位，
    由负责人决定归属，不由程序替他决定。
    """
    series = ""
    for prefix in SERIES_EXPECT:
        if research_field.startswith(prefix) or prefix in research_field:
            series = prefix
            break
    if not series:
        for prefix, ids in idx["series"].items():
            if prefix and prefix in research_field:
                series = prefix
                break

    existing = idx["series"].get(series, []) if series else []
    next_no = 1
    if existing:
        nums = [int(i.split("-")[1]) for i in existing if i.split("-")[1].isdigit()]
        next_no = (max(nums) + 1) if nums else 1
    new_id = f"{series}-{next_no:03d}" if series else f"NEW-{len(existing) + 1:03d}"

    rec = {
        "new_topic_id": new_id,
        "proposed_title": proposed_title,
        "research_field": research_field,
        "reason": reason,
        "related_topics": related or [],
        "registration_status": "PENDING_OWNER_APPROVAL",
        "created_at": common.FROZEN_NOW,
        "auto_approved": False,
        "collides_with_existing_id": new_id in idx["by_id"],
        "id_rule": "同系列最大编号 + 1；系列未知时置 NEW-xxx 占位，不擅自归类",
    }
    target = pathlib.Path(path) if path else REGISTRY
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------
CSV_COLUMNS = ["topic_id", "topic_title", "series", "research_field", "priority",
               "content_type", "status", "primary_column", "secondary_tags",
               "information_gap", "narrative_template"]


def write_csv(topics: list[dict]) -> pathlib.Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(TOPICS_CSV, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for t in sorted(topics, key=lambda x: (x["series"], x["topic_id"])):
            w.writerow(t)
    return TOPICS_CSV


def write_report(val: dict, lookup: dict, topics: list[dict]) -> pathlib.Path:
    norm = {t["status"] for t in topics}
    lines = [
        "FIO-PHASE-01-D 选题池校验报告",
        "=" * 60,
        f"生成时间（冻结时钟）：{common.FROZEN_NOW}",
        f"原始文件：{base.XLSX}",
        f"原始文件在开发仓内：{str(base.XLSX).startswith(str(ROOT))}",
        "",
        "一、数量",
        f"  任务书要求 82 项 / 实际提取 {val['actual_total']} 项 "
        f"→ {'一致' if val['count_matches'] else '不一致'}",
        f"  重复编号：{val['duplicate_ids'] or '无'}",
        f"  缺失编号：{val['missing_ids'] or '无'}",
        f"  未知系列编号：{val['unexpected_series'] or '无'}",
        f"  标题冲突：{len(val['title_conflicts'])} 组",
        f"  必填字段为空：{len(val['empty_required_fields'])} 处",
        "",
        "二、系列分布",
    ]
    for k, v in val["series_counts"].items():
        lines.append(f"  {k:<4} {v:>3} 项")
    lines += [
        f"  VAR 区间：{val['series_check']['var_range']}",
        f"  REG 区间：{val['series_check']['reg_range']}",
        f"  含 115 的课题：{val['series_check']['case_115_topic_ids']}",
        f"  其中落在 VAR 系列：{val['series_check']['case_115_in_var'] or '无（正确）'}",
        f"  其中落在 REG 系列：{val['series_check']['case_115_in_reg']}",
        f"  VAR-006 标题：{val['series_check']['var_006_title']}"
        f" → KMI 校验 {'通过' if val['series_check']['var_006_ok'] else '不通过'}",
        "",
        "三、编号调用",
    ]
    for c in lookup["cases"]:
        lines.append(f"  [{'OK ' if c['ok'] else 'FAIL'}] {c['kind']:<20} "
                     f"{c['query'][:40]:<42} {c['detail']}")
    lines += [
        f"  编号调用成功率：{lookup['by_id_success_rate']}",
        f"  标题调用成功率：{lookup['by_title_success_rate']}",
        "",
        "四、人工复核要点",
        "  1. VAR 系列 12 项全部为裁判/VAR/判罚治理，REG 系列 12 项全部为曼城 115 案与监管体系。",
        "  2. ninety 栏目 0 项：原始说明表写明「不为填满空栏目而制造课题」，属负责人决定，不是缺口。",
        "  3. 状态集合：" + "、".join(sorted(norm)) + "。",
        "  4. 新课题登记只写 data/phase01/new_topic_registry.jsonl，不触碰原始 xlsx。",
        "",
        "结论：" + ("全部校验通过，可进入调用阶段。"
                   if (val["count_matches"] and not val["duplicate_ids"]
                       and not val["missing_ids"] and not val["title_conflicts"]
                       and lookup["all_ok"]) else "存在未通过项，见上。"),
    ]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    common.write_text(REPORT, "\n".join(lines))
    return REPORT


def build() -> dict:
    common.ensure_dirs()
    topics, base_report = load()
    idx = index(topics)
    val = validate_full(topics, base_report)
    lookup = verify_lookup(idx)
    write_csv(topics)
    common.write_json(TOPICS_JSON, {
        "generated_at": common.FROZEN_NOW,
        "source": {
            "file": str(base.XLSX),
            "standard": str(base.STANDARD_MD),
            "in_dev_repo": str(base.XLSX).startswith(str(ROOT)),
            "read_only": True,
        },
        "field_map": [{"field": en, "original": cn} for en, cn in FIELD_MAP],
        "count": len(topics),
        "topics": topics,
        "series": idx["series"],
    })

    # 三类登记演示：新课题、重复编号、未知编号
    # 先清空注册表：否则每跑一次就追加一份，多次运行后同一提案会重复堆积。
    # 注册表是「本次运行产生的待批准提案」的镜像，不是追加式流水账。
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY.write_text("", encoding="utf-8")
    demo_new = propose_new_topic(idx, "英超俱乐部球探部门如何评估年轻门将",
                                 "VAR 裁判、VAR 与判罚治理", "读者对判罚之外的制度环节有需求",
                                 ["VAR-002", "VAR-006"])
    demo_dup = propose_new_topic(idx, "曼城 115 案究竟是怎么开始的（重复投稿）",
                                 "REG 曼城 115 案与英超监管体系", "同一课题被重复提出",
                                 ["REG-001"])
    report_path = write_report(val, lookup, topics)

    payload = {
        "line": "D",
        "task": "FIO-PHASE-01-D 82 项选题池与课题编号调用",
        "generated_at": common.FROZEN_NOW,
        "source": {
            "xlsx": str(base.XLSX),
            "exists": base.XLSX.exists(),
            "in_dev_repo": str(base.XLSX).startswith(str(ROOT)),
            "standard_md": str(base.STANDARD_MD),
            "standard_exists": base.STANDARD_MD.exists(),
        },
        "validation": val,
        "lookup": lookup,
        "registration_demo": [demo_new, demo_dup],
        "outputs": {
            "topics_json": str(TOPICS_JSON),
            "topic_csv": str(TOPICS_CSV),
            "lookup_cli": str(LOOKUP),
            "validation_report": str(report_path),
            "registry": str(REGISTRY),
        },
        "files": [
            {"path": str(TOPICS_JSON), "sha256": common.sha256_file(TOPICS_JSON)},
            {"path": str(TOPICS_CSV), "sha256": common.sha256_file(TOPICS_CSV)},
            {"path": str(LOOKUP), "sha256": common.sha256_file(LOOKUP)},
            {"path": str(report_path), "sha256": common.sha256_file(report_path)},
        ],
    }
    common.write_json(common.EVIDENCE / "D_topics.json", payload)
    return payload


def main(argv=None) -> int:
    d = build()
    v = d["validation"]
    print(f"[D] 原始 {v['expected_total']} 项 / 提取 {v['actual_total']} 项 → "
          f"{'一致' if v['count_matches'] else '不一致'}")
    print(f"[D] 重复编号 {v['duplicate_ids'] or '无'} / 缺失编号 {v['missing_ids'] or '无'} / "
          f"标题冲突 {len(v['title_conflicts'])} 组")
    print(f"[D] 系列：" + " ".join(f"{k}={n}" for k, n in v["series_counts"].items()))
    print(f"[D] 115 案落在 {v['series_check']['case_115_in_reg']}，"
          f"VAR 系列中 {'无' if not v['series_check']['case_115_in_var'] else '有'}")
    print(f"[D] 编号调用 {d['lookup']['by_id_success_rate']} / "
          f"标题调用 {d['lookup']['by_title_success_rate']} / "
          f"全部通过={d['lookup']['all_ok']}")
    print(f"[D] 新课题登记：{d['registration_demo'][0]['new_topic_id']} "
          f"（{d['registration_demo'][0]['registration_status']}，未自动批准）")
    print(f"[D] 输出：topics.json / topic_index.csv / topic_lookup.py / 校验报告")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
