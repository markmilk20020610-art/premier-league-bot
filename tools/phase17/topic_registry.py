"""把 82 项课题池 xlsx 转成机器可检索的 CSV/JSON 注册表（手册 21.2 P0）。

只读打开源 xlsx（zipfile + ElementTree，零第三方依赖），不修改原文件。
输出三份资产：

* topic_registry.csv   —— 82 行，字段与 xlsx 一一对应，便于 Excel/检索
* topic_registry.json  —— 含来源哈希、生成时间、状态机、别名占位说明
* domain_registry.json —— 八领域前缀映射 + 状态流转规则 + 字段字典

**别名不自动派生**：xlsx 没有别名列，工具不会从标题猜"同义词"。
aliases 留空数组并显式标注来源，避免制造查重假象。
"""
from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import json
import os
import xml.etree.ElementTree as ET
import zipfile

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
FIELDS = (
    "index", "topic_id", "title", "domain_code", "domain", "form_code",
    "form_name", "narrative_template", "optional_template", "primary_column",
    "primary_column_name", "secondary_tags", "tag_check", "information_gap",
    "priority", "suggested_images", "publish_advice", "status", "owner",
    "created_at", "aliases", "alias_source",
)


def _sheet(z: zipfile.ZipFile, name: str) -> list[list[str]]:
    root = ET.fromstring(z.read(name))
    out = []
    for row in root.findall(".//m:sheetData/m:row", NS):
        vals = []
        for c in row.findall("m:c", NS):
            inline = c.find("m:is", NS)
            v = c.find("m:v", NS)
            if inline is not None:
                text = "".join(t.text or ""
                               for t in inline.findall(".//m:t", NS))
            else:
                text = v.text if v is not None else ""
            vals.append((text or "").strip())
        out.append(vals)
    return out


def _cells(row: list[str], n: int) -> list[str]:
    return (row + [""] * n)[:n]


def build(xlsx: str, out_dir: str) -> dict:
    with open(xlsx, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    z = zipfile.ZipFile(xlsx)
    try:
        topics = _sheet(z, "xl/worksheets/sheet2.xml")
        status_rows = _sheet(z, "xl/worksheets/sheet5.xml")
        dict_rows = _sheet(z, "xl/worksheets/sheet6.xml")
        domain_rows = _sheet(z, "xl/worksheets/sheet4.xml")
    finally:
        z.close()

    header = topics[0]
    records = []
    for row in topics[1:]:
        if not any(row):
            continue
        c = _cells(row, 20)
        records.append({
            "index": c[0], "topic_id": c[1], "title": c[2],
            "domain_code": c[3], "domain": c[4],
            "form_code": c[5], "form_name": c[6],
            "narrative_template": c[7], "optional_template": c[8],
            "primary_column": c[9], "primary_column_name": c[10],
            "secondary_tags": c[11], "tag_check": c[12],
            "information_gap": c[13], "priority": c[14],
            "suggested_images": c[15], "publish_advice": c[16],
            "status": c[17], "owner": c[18], "created_at": c[19],
            "aliases": [], "alias_source": "NOT_IN_SOURCE_XLSX",
        })

    # sheet5 的前 8 行是状态机；其后是「一票否决」条目（编号 1.-5.），
    # 属于发布门槛，不是状态，必须分开存，否则状态词表会被规则说明污染。
    status_machine = {}
    for r in status_rows[1:9]:
        c = _cells(r, 3)
        if c[0]:
            status_machine[c[0]] = {
                "meaning": c[1],
                "allowed_next": [x.strip() for x in c[2].replace("，", ",")
                                 .split(",") if x.strip()],
            }
    veto_rules = [
        {"code": _cells(r, 3)[0], "rule": _cells(r, 3)[1]}
        for r in status_rows[10:] if any(r)
    ]
    field_dict = [{"field": c[0], "meaning": c[1], "rule": c[2]}
                  for r in dict_rows[1:] if (c := _cells(r, 3))[0]]
    domains = []
    # sheet4 的第 3-10 行（0-based 2..9）才是 A-H；第 1 行是标题，
    # 第 2 行是表头，第 11 行起是「按内容形态统计」。
    for r in domain_rows[2:10]:
        c = _cells(r, 9)
        if c[0] and len(c[0]) == 1 and c[0].isalpha():
            domains.append({"code": c[0], "domain": c[1],
                            "primary_column": c[8]})
    by_domain: dict[str, int] = {}
    for rec in records:
        by_domain[rec["domain_code"]] = by_domain.get(rec["domain_code"], 0) + 1
    du = {d["code"]: d for d in domains}
    for code, n in by_domain.items():
        if code in du:
            du[code]["topic_count"] = n
        else:
            domains.append({"code": code, "domain": "",
                            "primary_column": "", "topic_count": n})

    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "topic_registry.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for rec in records:
            row = dict(rec)
            row["aliases"] = ""
            w.writerow(row)

    now = datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")
    manifest = {
        "asset": "完整82项课题池结构化索引",
        "generated_at": now,
        "source_xlsx": os.path.basename(xlsx),
        "source_sha256": digest,
        "source_readonly": True,
        "count": len(records),
        "header_from_source": header,
        "status_vocabulary": sorted(status_machine),
        "topics": records,
    }
    json_path = os.path.join(out_dir, "topic_registry.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
        f.write("\n")

    domain_manifest = {
        "asset": "八研究领域映射与编号规则",
        "generated_at": now,
        "id_rule": "领域前缀 + 三位序号；永不复用、不重编号",
        "prefixes": {d["code"]: d for d in domains},
        "status_machine": status_machine,
        "veto_rules": veto_rules,
        "field_dictionary": field_dict,
        "counts": by_domain,
    }
    domain_path = os.path.join(out_dir, "domain_registry.json")
    with open(domain_path, "w", encoding="utf-8") as f:
        json.dump(domain_manifest, f, ensure_ascii=False, indent=1)
        f.write("\n")

    return {"csv": csv_path, "json": json_path, "domains": domain_path,
            "count": len(records), "domains_found": len(domains),
            "statuses": len(status_machine),
            "source_sha256": digest, "duplicate_ids": _dupes(records)}


def _dupes(records: list[dict]) -> list[str]:
    seen, dup = set(), []
    for r in records:
        tid = r["topic_id"]
        if tid in seen:
            dup.append(tid)
        seen.add(tid)
    return sorted(dup)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args(argv)
    out = build(args.xlsx, args.out_dir)
    print("topics:", out["count"], "domains:", out["domains_found"],
          "statuses:", out["statuses"],
          "duplicate_ids:", out["duplicate_ids"])
    return 0 if out["count"] == 82 and not out["duplicate_ids"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
