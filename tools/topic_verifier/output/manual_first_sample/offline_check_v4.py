"""v4 静态核验（9 项）+ 差异完整性附加项。

允许导入 models.py 的**纯函数**（parse_iso_datetime / normalize_iso_datetime）
来验证「日期精度能被代码正常解析」——这是纯函数调用，不是加载。
**不调用 load_manual_bundle**（该调用只在 runtime_load_v4.py 中发生一次）。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(BASE, "..", "..", "..", ".."))
sys.path.insert(0, REPO)

from tools.topic_verifier.models import (  # noqa: E402
    _ISO_PATTERN,
    normalize_iso_datetime,
    parse_iso_datetime,
)

P_V1 = os.path.join(BASE, "bbc_var_20261109_manual.json")
P_V2 = os.path.join(BASE, "bbc_var_20261109_manual_v2.json")
P_V3 = os.path.join(BASE, "bbc_var_20261109_manual_v3.json")
P_V4 = os.path.join(BASE, "bbc_var_20261109_manual_v4.json")

V1_SHA = "0514ea3a4c336b08b56177a8e7e7a27db28d297e5b0851cd2e36ba16e20faa62"
V2_SHA = "1a02d19e15d43ff0fc9a5cb7d9d91e72b08b42a46cc6a89c5234402ca7bb723f"
V3_SHA = "73f06689976fe79eafb18f03d5957e9bf3924c9007b8b1ac95a97d2a136dbb70"
V4_SHA = "ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92"
RAW_SHA = "9a2fe9ec7f8f977ad1e8cac387bafaadaa14da8f0a21135cc61c3ec768cd2c39"
SPAN = "reported just two VAR errors after eight rounds of matches."
FORBIDDEN = ("claim_level", "element_level", "gate", "publishable_subset")

checks: list[dict] = []


def add(cid: str, name: str, ok: bool, detail: str) -> None:
    checks.append({"id": cid, "name": name, "status": "PASS" if ok else "FAIL", "detail": detail})


def scan_forbidden(node, path="$"):
    hits = []
    if isinstance(node, dict):
        for k, v in node.items():
            child = f"{path}.{k}"
            if k in FORBIDDEN:
                hits.append(child)
            hits.extend(scan_forbidden(v, child))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            hits.extend(scan_forbidden(v, f"{path}[{i}]"))
    return hits


def main() -> int:
    b1 = open(P_V1, "rb").read()
    b2 = open(P_V2, "rb").read()
    b3 = open(P_V3, "rb").read()
    b4 = open(P_V4, "rb").read()
    sha1, sha2, sha3, sha4 = (hashlib.sha256(x).hexdigest() for x in (b1, b2, b3, b4))

    # 1 JSON 可解析
    try:
        d4 = json.loads(b4.decode("utf-8"))
        add("S1", "v4 JSON 可解析",
            isinstance(d4, dict) and d4.get("schema_version") == "tv-manual-1",
            f"root={type(d4).__name__}, schema_version={d4.get('schema_version')!r}, "
            f"bytes={len(b4)}, lines={b4.count(b'\n')}")
    except Exception as exc:  # noqa: BLE001
        add("S1", "v4 JSON 可解析", False, f"{type(exc).__name__}: {exc}")
        print(json.dumps({"checks": checks}, ensure_ascii=False, indent=2))
        return 1

    d3 = json.loads(b3.decode("utf-8"))

    # 2 除 published 外结构一致
    stripped = json.loads(b4.decode("utf-8"))
    stripped["sources"][0].pop("published", None)
    add("S2", "除 published 外 v3 与 v4 结构一致",
        stripped == d3,
        f"v4_minus_published == v3 : {stripped == d3}；"
        f"仅 sources[0] 新增键：{[k for k in d4['sources'][0] if k not in d3['sources'][0]]}")

    # 3 正文 SHA256 不变
    raw4 = d4["sources"][0]["raw_text"]
    raw3 = d3["sources"][0]["raw_text"]
    add("S3", "raw_text SHA256 不变",
        hashlib.sha256(raw4.encode()).hexdigest() == RAW_SHA
        and raw4 == raw3
        and d4["sources"][0]["raw_text_sha256"] == RAW_SHA,
        f"sha256={hashlib.sha256(raw4.encode()).hexdigest()}, "
        f"chars={len(raw4)}, bytes_identical_to_v3={raw4.encode() == raw3.encode()}")

    # 4 span 与偏移不变
    ue4, ue3 = d4["evidences"][0], d3["evidences"][0]
    idx = raw4.find(SPAN)
    add("S4", "span 及偏移不变",
        ue4["span"] == SPAN and ue4["span_offset"] == [119, 178]
        and ue4 == ue3 and idx == 119 and raw4.count(SPAN) == 1,
        f"span_len={len(SPAN)}, find={idx}, offset={ue4['span_offset']}, "
        f"occurrences={raw4.count(SPAN)}, ue_identical_to_v3={ue4 == ue3}")

    # 5 三条 Link 不变
    l4, l3 = d4["links"], d3["links"]
    add("S5", "三条 Link 不变",
        l4 == l3 and len(l4) == 3
        and all(lk["verification_status"] == "UNVERIFIED" for lk in l4),
        f"links={len(l4)}, identical_to_v3={l4 == l3}, "
        f"link_ids={[lk['link_id'] for lk in l4]}")

    # 6 V-8 零命中
    hits = scan_forbidden(d4)
    add("S6", "V-8 禁止字段零命中", not hits, f"hits={hits or 'none'}")

    # 7 published 被代码正常解析为日期精度
    pub = d4["sources"][0].get("published")
    date_only = bool(pub) and pub.count("-") == 2 and "T" not in pub and ":" not in pub
    pattern_ok = bool(_ISO_PATTERN.match(pub)) if isinstance(pub, str) else False
    parsed = parse_iso_datetime(pub, "sources[0].published")
    add("S7", "published 被代码正常解析为日期精度",
        date_only and pattern_ok and parsed is not None,
        f"published={pub!r}, 无时间分量={date_only}, _ISO_PATTERN 匹配={pattern_ok}, "
        f"parse_iso_datetime -> {parsed.isoformat()} (tzinfo={parsed.tzinfo})")

    # 8 记录实际归一化结果
    normalized = normalize_iso_datetime(pub, "sources[0].published")
    as_of_norm = normalize_iso_datetime(d4["topic"]["as_of"], "topic.as_of")
    add("S8", "记录归一化结果（含 V-7 静态预演）",
        normalized == "2026-11-09T00:00:00+08:00",
        f"normalize_iso_datetime({pub!r}) = {normalized!r}；"
        f"topic.as_of 归一化 = {as_of_norm!r}；"
        f"published < as_of = {parse_iso_datetime(pub) < parse_iso_datetime(d4['topic']['as_of'])}"
        f"（静态预演，非运行时证明）")

    # 9 文件 SHA256
    add("S9", "记录 v4 文件 SHA256", sha4 == V4_SHA,
        f"sha256={sha4}, bytes={len(b4)}, expected={V4_SHA}")

    # 附加：v1/v2/v3 未被覆盖
    add("S10", "v1 / v2 / v3 未被覆盖",
        sha1 == V1_SHA and sha2 == V2_SHA and sha3 == V3_SHA,
        f"v1={sha1}, v2={sha2}, v3={sha3}")

    # 附加：无残留 type 键
    residual = []

    def walk(node, path="$"):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "type":
                    residual.append(f"{path}.type")
                walk(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")

    walk(d4)
    add("S11", "全文无残留 type 键", not residual, f"residual={residual or 'none'}")

    # 附加：计数不变
    counts = {
        "sources": len(d4["sources"]), "evidences": len(d4["evidences"]),
        "claims": len(d4["claims"]), "elements": len(d4["claims"][0]["elements"]),
        "links": len(d4["links"]),
    }
    add("S12", "实体计数与 v3 一致", counts == {
        "sources": 1, "evidences": 1, "claims": 1, "elements": 3, "links": 3,
    }, f"counts={counts}")

    passed = sum(1 for c in checks if c["status"] == "PASS")
    out = {
        "file": P_V4,
        "file_sha256": sha4,
        "file_bytes": len(b4),
        "file_lines": b4.count(b"\n"),
        "published_raw": pub,
        "published_normalized": normalized,
        "checks_total": len(checks),
        "checks_passed": passed,
        "checks_failed": len(checks) - passed,
        "checks": checks,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
