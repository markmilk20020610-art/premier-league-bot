"""v3 离线静态核验（不导入项目代码，不调用 load_manual_bundle）。

覆盖本轮指令第三节 1~11 项，并附加 3 项差异完整性检查（C12~C14）。
只读文件，不写盘（结果由调用方重定向）。
"""

from __future__ import annotations

import hashlib
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
P_V1 = os.path.join(BASE, "bbc_var_20261109_manual.json")
P_V2 = os.path.join(BASE, "bbc_var_20261109_manual_v2.json")
P_V3 = os.path.join(BASE, "bbc_var_20261109_manual_v3.json")

V3_SHA256 = "73f06689976fe79eafb18f03d5957e9bf3924c9007b8b1ac95a97d2a136dbb70"
V2_SHA256 = "1a02d19e15d43ff0fc9a5cb7d9d91e72b08b42a46cc6a89c5234402ca7bb723f"
V1_SHA256 = "0514ea3a4c336b08b56177a8e7e7a27db28d297e5b0851cd2e36ba16e20faa62"
RAW_SHA256 = "9a2fe9ec7f8f977ad1e8cac387bafaadaa14da8f0a21135cc61c3ec768cd2c39"
SPAN = "reported just two VAR errors after eight rounds of matches."
FORBIDDEN = ("claim_level", "element_level", "gate", "publishable_subset")

checks: list[dict[str, object]] = []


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
    b3 = open(P_V3, "rb").read()
    b2 = open(P_V2, "rb").read()
    b1 = open(P_V1, "rb").read()

    sha3 = hashlib.sha256(b3).hexdigest()
    sha2 = hashlib.sha256(b2).hexdigest()
    sha1 = hashlib.sha256(b1).hexdigest()

    # C01 JSON 可解析
    try:
        d = json.loads(b3.decode("utf-8"))
        add("C01", "JSON 可解析", isinstance(d, dict) and d.get("schema_version") == "tv-manual-1",
            f"root={type(d).__name__}, schema_version={d.get('schema_version')!r}, bytes={len(b3)}, lines={b3.count(b'\n')}")
    except Exception as exc:  # noqa: BLE001
        add("C01", "JSON 可解析", False, f"{type(exc).__name__}: {exc}")
        print(json.dumps({"checks": checks}, ensure_ascii=False, indent=2))
        return 1

    src = d["sources"][0]
    raw = src.get("raw_text", "")

    # C02 正文 SHA256
    raw_sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    add("C02", "正文 SHA256 正确",
        raw_sha == RAW_SHA256 and src.get("raw_text_sha256") == RAW_SHA256,
        f"computed={raw_sha}, declared={src.get('raw_text_sha256')}, chars={len(raw)}")

    # C03 Evidence Span 精确匹配
    idx = raw.find(SPAN)
    occurrences = raw.count(SPAN)
    add("C03", "Evidence Span 精确匹配",
        idx >= 0 and occurrences == 1 and raw[idx:idx + len(SPAN)] == SPAN,
        f"find={idx}, occurrences={occurrences}, span_chars={len(SPAN)}")

    # C04 span_offset
    ue = d["evidences"][0]
    off = ue.get("span_offset")
    add("C04", "span_offset 仍为 [119,178]",
        off == [119, 178] and idx == 119 and 119 + len(SPAN) == 178,
        f"declared={off}, find={idx}, find+len={idx + len(SPAN)}")

    # C05 element 字段名
    els = d["claims"][0]["elements"]
    keys_ok = all("element_type" in e and "type" not in e for e in els)
    types = [e.get("element_type") for e in els]
    add("C05", "三个 element 字段名均为 element_type",
        keys_ok and len(els) == 3 and types == ["ACTOR", "ACTION", "OUTCOME"],
        f"count={len(els)}, element_type={types}, residual_type_key={[e.get('type') for e in els]}")

    # C06 claim_evidence_model
    model = d["claims"][0].get("claim_evidence_model")
    add("C06", "Claim 仍为 FACT_ABOUT_STATEMENT",
        model == "FACT_ABOUT_STATEMENT", f"claim_evidence_model={model!r}, claims={len(d['claims'])}")

    # C07 三条 Link 引用关系
    claim = d["claims"][0]
    element_ids = {e["element_id"] for e in els}
    ue_ids = {x["ue_id"] for x in d["evidences"]}
    rec_ids = {x["record_id"] for x in d["sources"]}
    bad = []
    for lk in d["links"]:
        if lk.get("claim_id") != claim["claim_id"]:
            bad.append(f"{lk['link_id']}: claim_id 不符")
        if lk.get("element_id") not in element_ids:
            bad.append(f"{lk['link_id']}: element_id 不存在")
        if lk.get("ue_id") not in ue_ids:
            bad.append(f"{lk['link_id']}: ue_id 不存在")
        if not lk.get("record_id"):
            if lk.get("ue_id") not in ue_ids:
                bad.append(f"{lk['link_id']}: record_id 缺失且无法由 ue 推导")
        elif lk["record_id"] not in rec_ids:
            bad.append(f"{lk['link_id']}: record_id 不存在")
        if lk.get("supporting_evidence_span") != SPAN:
            bad.append(f"{lk['link_id']}: span 不一致")
        elif raw.find(lk["supporting_evidence_span"]) < 0:
            bad.append(f"{lk['link_id']}: span 不是原文子串")
    add("C07", "三条 Link 引用关系正确",
        not bad and len(d["links"]) == 3,
        f"links={len(d['links'])}, element_ids={sorted(element_ids)}, problems={bad or 'none'}")

    # C08 全部 UNVERIFIED
    vs = [lk.get("verification_status") for lk in d["links"]]
    add("C08", "所有 Link 仍为 UNVERIFIED",
        all(v == "UNVERIFIED" for v in vs), f"verification_status={vs}")

    # C09 V-8
    hits = scan_forbidden(d)
    add("C09", "V-8 禁止字段为零", not hits, f"hits={hits or 'none'}, forbidden={list(FORBIDDEN)}")

    # C10 数量与 ID 集合与 v2 一致
    d2 = json.loads(b2.decode("utf-8"))
    counts3 = {
        "sources": len(d["sources"]), "evidences": len(d["evidences"]),
        "claims": len(d["claims"]), "elements": len(els), "links": len(d["links"]),
        "relations": len(d.get("relations") or []), "origins": len(d.get("origins") or []),
        "independence_proofs": len(d.get("independence_proofs") or []),
        "conflicts": len(d.get("conflicts") or []),
    }
    counts2 = {
        "sources": len(d2["sources"]), "evidences": len(d2["evidences"]),
        "claims": len(d2["claims"]), "elements": len(d2["claims"][0]["elements"]),
        "links": len(d2["links"]),
        "relations": len(d2.get("relations") or []), "origins": len(d2.get("origins") or []),
        "independence_proofs": len(d2.get("independence_proofs") or []),
        "conflicts": len(d2.get("conflicts") or []),
    }
    ids3 = {
        "record": [x["record_id"] for x in d["sources"]],
        "ue": [x["ue_id"] for x in d["evidences"]],
        "claim": [x["claim_id"] for x in d["claims"]],
        "element": [e["element_id"] for e in els],
        "link": [lk["link_id"] for lk in d["links"]],
    }
    ids2 = {
        "record": [x["record_id"] for x in d2["sources"]],
        "ue": [x["ue_id"] for x in d2["evidences"]],
        "claim": [x["claim_id"] for x in d2["claims"]],
        "element": [e["element_id"] for e in d2["claims"][0]["elements"]],
        "link": [lk["link_id"] for lk in d2["links"]],
    }
    add("C10", "未增加任何 Claim 或 Evidence（数量与 ID 集合同 v2）",
        counts3 == counts2 and ids3 == ids2,
        f"counts_v3={counts3}, counts_v2={counts2}, ids_equal={ids3 == ids2}")

    # C11 文件 SHA256
    add("C11", "记录 v3 文件 SHA256", sha3 == V3_SHA256,
        f"sha256={sha3}, bytes={len(b3)}, expected={V3_SHA256}")

    # C12 published 已按裁决移除
    add("C12", "published 已按裁决移除（差异完整性）",
        "published" not in src and "published" not in json.dumps(d),
        f"source_keys={sorted(src.keys())}, published_present={'published' in json.dumps(d)}")

    # C13 v1 / v2 未被覆盖
    add("C13", "v1 / v2 未被覆盖",
        sha1 == V1_SHA256 and sha2 == V2_SHA256,
        f"v1={sha1}, v2={sha2}")

    # C14 无残留 "type" 键（键级，而非字符串级）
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

    walk(d)
    add("C14", "全文无残留 type 键", not residual, f"residual={residual or 'none'}")

    passed = sum(1 for c in checks if c["status"] == "PASS")
    out = {
        "file": P_V3,
        "file_sha256": sha3,
        "file_bytes": len(b3),
        "file_lines": b3.count(b"\n"),
        "checks_total": len(checks),
        "checks_passed": passed,
        "checks_failed": len(checks) - passed,
        "checks": checks,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
