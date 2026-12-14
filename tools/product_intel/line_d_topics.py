#!/usr/bin/env python3
"""PRODUCT-INTEL-01 · D 线：82 项选题池索引与编号调用。

来源与缺失声明（必须先说）
--------------------------
原始课题池**不在开发仓**，位于内容工作台：

    D:/越位情报局/01_课题池/课题池_首批82项.xlsx
    D:/越位情报局/00_编辑规范/越位情报局_编辑生产标准_V1.2_可执行版.md

本模块只读这两个路径，不复制、不改写。若路径缺失，本线直接返回 BLOCKED
并声明缺失来源，**不凭记忆补齐编号或标题**。

索引从哪里来
------------
直接解 xlsx 的 OOXML 包（zipfile + 正则），读「课题池」工作表，
不引入 openpyxl 依赖。校验规则全部取自同一工作簿的「说明」表原文：
  · 六栏目合法值 var_room / dugout / transfer / ledger / ninety / intelligence
  · primary_column 有且只有一个、不得为空
  · secondary_tags 逗号分隔、不含空格、不得与主栏目重复
  · 状态八种
  · 优先级 P0/P1/P2
"""

from __future__ import annotations

import html
import json
import pathlib
import re
import sys
import zipfile

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

XLSX = pathlib.Path("D:/越位情报局/01_课题池/课题池_首批82项.xlsx")
STANDARD_MD = pathlib.Path("D:/越位情报局/00_编辑规范/越位情报局_编辑生产标准_V1.2_可执行版.md")

LEGAL_COLUMNS = {"var_room", "dugout", "transfer", "ledger", "ninety", "intelligence"}
LEGAL_STATUS = {"待研究", "研究中", "待核验", "可发布", "已发布", "持续追踪", "待补充", "已失效"}
LEGAL_PRIORITY = {"P0", "P1", "P2"}
EXPECTED_COUNT = 82


# ---------------------------------------------------------------------------
# xlsx 解析
# ---------------------------------------------------------------------------
def _cells(row_xml: str) -> dict:
    out = {}
    for m in re.finditer(r'<c r="([A-Z]+)(\d+)"([^>]*)>(.*?)</c>', row_xml, re.S):
        col, _row, _attrs, inner = m.groups()
        t = re.search(r"<t[^>]*>(.*?)</t>", inner, re.S)
        v = re.search(r"<v>(.*?)</v>", inner, re.S)
        val = html.unescape(t.group(1)) if t else (v.group(1) if v else "")
        out[col] = val.strip()
    return out


def _sheet_rows(path: pathlib.Path, sheet: str) -> list[dict]:
    with zipfile.ZipFile(path) as z:
        xml = z.read(f"xl/worksheets/{sheet}.xml").decode("utf-8")
    rows = re.findall(r'<row[^>]*r="(\d+)"[^>]*>(.*?)</row>', xml, re.S)
    return [{"_row": int(rn), **(_cells(body))} for rn, body in rows]


def _header_map(header: dict) -> dict:
    return {col: name for col, name in header.items() if col != "_row"}


def load_topics() -> list[dict]:
    rows = _sheet_rows(XLSX, "sheet2")
    if not rows:
        return []
    hmap = _header_map(rows[0])
    topics = []
    for r in rows[1:]:
        rec = {hmap.get(col, col): val for col, val in r.items() if col != "_row"}
        if not (rec.get("课题编号") or "").strip():
            continue
        topics.append(rec)
    return topics


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------
def validate(topics: list[dict]) -> dict:
    issues = []
    ids, seqs = [], []

    for i, t in enumerate(topics, 1):
        rid = (t.get("课题编号") or "").strip()
        seq = (t.get("序号") or "").strip()
        name = (t.get("课题名称") or "").strip()
        col = (t.get("primary_column") or "").strip()
        tags = (t.get("secondary_tags") or "").strip()
        status = (t.get("状态") or "").strip()
        prio = (t.get("优先级") or "").strip()

        ids.append(rid)
        seqs.append(seq)

        if not rid:
            issues.append({"row": t.get("_row"), "rule": "编号非空", "detail": "编号为空"})
        if not name:
            issues.append({"row": t.get("_row"), "rule": "课题名称非空", "detail": "名称为空"})
        if col not in LEGAL_COLUMNS:
            issues.append({"row": t.get("_row"), "rule": "primary_column 合法",
                           "detail": f"{rid} 的主栏目为 {col!r}，不在六个合法值内"})
        if tags:
            for tag in [x.strip() for x in tags.split(",") if x.strip()]:
                if tag not in LEGAL_COLUMNS:
                    issues.append({"row": t.get("_row"), "rule": "secondary_tags 合法",
                                   "detail": f"{rid} 标签 {tag!r} 非法"})
                if tag == col:
                    issues.append({"row": t.get("_row"), "rule": "标签不与主栏目重复",
                                   "detail": f"{rid} 标签与主栏目同为 {tag}"})
            if " " in tags:
                issues.append({"row": t.get("_row"), "rule": "标签不含空格",
                               "detail": f"{rid} 标签含空格：{tags!r}"})
        if status not in LEGAL_STATUS:
            issues.append({"row": t.get("_row"), "rule": "状态合法",
                           "detail": f"{rid} 状态 {status!r} 不在八种内"})
        if prio not in LEGAL_PRIORITY:
            issues.append({"row": t.get("_row"), "rule": "优先级合法",
                           "detail": f"{rid} 优先级 {prio!r} 不在 P0/P1/P2 内"})

    dup_ids = sorted({x for x in ids if ids.count(x) > 1})
    dup_seqs = sorted({x for x in seqs if seqs.count(x) > 1})
    if dup_ids:
        issues.append({"rule": "编号唯一", "detail": f"重复编号：{dup_ids}"})
    if dup_seqs:
        issues.append({"rule": "序号唯一", "detail": f"重复序号：{dup_seqs}"})

    return {
        "count": len(topics),
        "expected": EXPECTED_COUNT,
        "count_ok": len(topics) == EXPECTED_COUNT,
        "duplicate_ids": dup_ids,
        "duplicate_seqs": dup_seqs,
        "issues": issues,
        "passed": len(topics) == EXPECTED_COUNT and not issues,
    }


def _series(rid: str) -> str:
    m = re.match(r"^([A-Za-z]+)-", rid or "")
    return m.group(1).upper() if m else "?"


def build_index(topics: list[dict]) -> dict:
    by_id, by_title, series, domains, columns, statuses = {}, {}, {}, {}, {}, {}
    for t in topics:
        rid = (t.get("课题编号") or "").strip()
        by_id[rid] = t
        title = (t.get("课题名称") or "").strip()
        if title:
            by_title.setdefault(title, []).append(rid)
        series.setdefault(_series(rid), []).append(rid)
        dom = (t.get("研究领域") or "").strip()
        domains[dom] = domains.get(dom, 0) + 1
        col = (t.get("primary_column") or "").strip()
        columns[col] = columns.get(col, 0) + 1
        st = (t.get("状态") or "").strip()
        statuses[st] = statuses.get(st, 0) + 1

    return {
        "by_id": by_id,
        "by_title": by_title,
        "series": {k: sorted(v) for k, v in sorted(series.items())},
        "distributions": {
            "research_domain": domains,
            "primary_column": columns,
            "status": statuses,
        },
    }


# ---------------------------------------------------------------------------
# 调用方式验证
# ---------------------------------------------------------------------------
class TopicIndex:
    def __init__(self, index: dict):
        self.i = index

    def by_id(self, rid: str) -> dict:
        key = (rid or "").strip().upper()
        if key not in self.i["by_id"]:
            raise KeyError(f"未知课题编号：{rid}")
        return self.i["by_id"][key]

    def by_title(self, title: str) -> list[str]:
        key = (title or "").strip()
        if key not in self.i["by_title"]:
            raise KeyError(f"未知课题名称：{title}")
        return self.i["by_title"][key]

    def search(self, keyword: str) -> list[dict]:
        kw = (keyword or "").strip().lower()
        if not kw:
            return []
        return [t for t in self.i["by_id"].values()
                if kw in (t.get("课题名称") or "").lower()
                or kw in (t.get("课题编号") or "").lower()]

    def by_series(self, series: str) -> list[str]:
        return self.i["series"].get((series or "").strip().upper(), [])


def verify_lookup(index: dict) -> dict:
    idx = TopicIndex(index)
    checks = []

    # 编号调用
    try:
        t = idx.by_id("VAR-002")
        checks.append({"op": "by_id('VAR-002')", "ok": True,
                       "result": {"编号": t.get("课题编号"), "名称": t.get("课题名称"),
                                  "领域": t.get("研究领域"), "状态": t.get("状态")}})
    except KeyError as exc:
        checks.append({"op": "by_id('VAR-002')", "ok": False, "result": str(exc)})

    # 小写编号也应能调用（调用方常写小写）
    try:
        t = idx.by_id("var-003")
        checks.append({"op": "by_id('var-003') 小写", "ok": True,
                       "result": {"编号": t.get("课题编号"), "名称": t.get("课题名称")}})
    except KeyError as exc:
        checks.append({"op": "by_id('var-003') 小写", "ok": False, "result": str(exc)})

    # 标题调用
    try:
        ids = idx.by_title("裁判任命时会考虑哪些因素？")
        checks.append({"op": "by_title(...)", "ok": True, "result": ids})
    except KeyError as exc:
        checks.append({"op": "by_title(...)", "ok": False, "result": str(exc)})

    # 关键词检索
    hits = idx.search("裁判")
    checks.append({"op": "search('裁判')", "ok": len(hits) > 0,
                   "result": [h.get("课题编号") for h in hits]})

    # 未知编号
    try:
        idx.by_id("VAR-999")
        checks.append({"op": "by_id('VAR-999') 未知", "ok": False,
                       "result": "未抛异常（不可接受）"})
    except KeyError as exc:
        checks.append({"op": "by_id('VAR-999') 未知", "ok": True,
                       "result": f"按预期拒绝：{exc}"})

    # 未知标题
    try:
        idx.by_title("不存在的课题")
        checks.append({"op": "by_title(不存在)", "ok": False,
                       "result": "未抛异常（不可接受）"})
    except KeyError as exc:
        checks.append({"op": "by_title(不存在)", "ok": True,
                       "result": f"按预期拒绝：{exc}"})

    return {"checks": checks, "all_ok": all(c["ok"] for c in checks)}


REGISTRATION_RULES = {
    "来源": "课题池「说明」表 + 「状态流转」表原文",
    "编号": "长期保留；不因状态变化而删除或改号",
    "编号格式": "<系列>-<三位序号>，如 VAR-001 / REG-001",
    "主栏目": "primary_column 有且只有一个，不得为空，取值限于六栏目",
    "关联标签": "secondary_tags 零个或多个，逗号分隔、不含空格、不得与主栏目重复",
    "状态": "待研究/研究中/待核验/可发布/已发布/持续追踪/待补充/已失效",
    "优先级": "P0 首批验证 / P1 时效强证据现成 / P2 长期档案型",
    "新课题登记": "在「课题池」sheet 追加一行，序号顺延、编号按系列递增、"
                  "主栏目必填、状态置「待研究」；不改动既有行",
    "不得": "不为填满空栏目而制造课题（ninety 为零是负责人明确决定，不是缺口）",
}


def run() -> dict:
    if not XLSX.is_file():
        return {
            "line": "D", "status": "BLOCKED",
            "reason": "原始课题池不在开发仓，且给定路径不存在",
            "missing_sources": [str(XLSX), str(STANDARD_MD)],
            "note": "按任务书要求：报告缺失来源，不凭记忆补齐编号或标题。",
        }

    topics = load_topics()
    val = validate(topics)
    index = build_index(topics)
    lookups = verify_lookup(index)

    sample = [
        {k: topics[i].get(k) for k in
         ("序号", "课题编号", "课题名称", "研究领域", "形态", "叙事模板",
          "primary_column", "优先级", "状态")}
        for i in range(min(3, len(topics)))
    ]

    return {
        "line": "D",
        "status": "OK",
        "title": "82 项选题池索引与编号调用",
        "sources": {
            "topic_pool": {"path": str(XLSX), "exists": XLSX.is_file(),
                           "in_dev_repo": False,
                           "note": "原始文件在内容工作台，不在开发仓；本模块只读"},
            "standard": {"path": str(STANDARD_MD), "exists": STANDARD_MD.is_file(),
                         "in_dev_repo": False},
        },
        "validation": val,
        "distributions": index["distributions"],
        "series": index["series"],
        "sample_rows": sample,
        "lookup_verification": lookups,
        "registration_rules": REGISTRATION_RULES,
        "index_full": [
            {"编号": t.get("课题编号"), "名称": t.get("课题名称"),
             "系列": _series(t.get("课题编号") or ""),
             "研究领域": t.get("研究领域"), "形态": t.get("形态"),
             "叙事模板": t.get("叙事模板"), "主栏目": t.get("primary_column"),
             "关联标签": t.get("secondary_tags"), "信息差": t.get("信息差类型"),
             "优先级": t.get("优先级"), "状态": t.get("状态"),
             "备注": t.get("备注 / 风险")}
            for t in sorted(topics, key=lambda x: (x.get("序号") or ""))
        ],
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if out.get("status") != "OK":
        print(f"\n[BLOCKED] {out['reason']}")
        return 1
    v = out["validation"]
    print("\n" + "=" * 96)
    print(f"课题数 {v['count']}（预期 {v['expected']}）  完整={v['count_ok']}  规则通过={v['passed']}")
    print(f"系列：{ {k: len(x) for k, x in out['series'].items()} }")
    print(f"栏目分布：{out['distributions']['primary_column']}")
    print(f"状态分布：{out['distributions']['status']}")
    print("-" * 96)
    for row in out["sample_rows"]:
        print(f"  {row['课题编号']:<10}{row['状态']:<8}{row['优先级']:<4}"
              f"{(row['课题名称'] or '')[:40]}")
    print("-" * 96)
    print("调用验证：")
    for c in out["lookup_verification"]["checks"]:
        print(f"  [{'OK' if c['ok'] else 'FAIL'}] {c['op']} → {str(c['result'])[:70]}")
    if v["issues"]:
        print("-" * 96)
        print(f"规则问题 {len(v['issues'])} 条：")
        for i in v["issues"][:10]:
            print(f"  ! {i.get('rule')}: {i.get('detail')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
