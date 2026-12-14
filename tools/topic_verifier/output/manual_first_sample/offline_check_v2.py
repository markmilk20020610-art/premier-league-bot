"""v2 修正版离线核验 —— 纯静态，不调用 load_manual_bundle，不执行 T3。

额外做字节级差异证明：v2 与 v1 只允许 3 处键名不同。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(r"D:\yuewei-intelligence-dev")
sys.path.insert(0, str(ROOT))

from tools.topic_verifier import models as M
from tools.topic_verifier.manual_input import scan_forbidden_fields

HERE = Path(__file__).resolve().parent
V1 = HERE / "bbc_var_20261109_manual.json"
V2 = HERE / "bbc_var_20261109_manual_v2.json"
OUT = HERE / "offline_check_v2_result.json"

ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,63}$")
ISO_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?)?$"
)

EXPECTED_RAW_SHA = "9a2fe9ec7f8f977ad1e8cac387bafaadaa14da8f0a21135cc61c3ec768cd2c39"
EXPECTED_SPAN = "reported just two VAR errors after eight rounds of matches."
EXPECTED_OFFSET = [119, 178]

results: list[dict] = []


def rec(name: str, ok: bool, detail: str) -> None:
    results.append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail})


def main() -> int:
    v1_bytes = V1.read_bytes()
    v2_bytes = V2.read_bytes()
    data = json.loads(v2_bytes.decode("utf-8"))

    # ---- 0. 字节级差异证明 --------------------------------------------
    v1_lines = v1_bytes.decode("utf-8").splitlines(keepends=True)
    v2_lines = v2_bytes.decode("utf-8").splitlines(keepends=True)
    if len(v1_lines) != len(v2_lines):
        rec("行数一致", False, f"v1={len(v1_lines)} v2={len(v2_lines)}")
        diff_lines: list[tuple[int, str, str]] = []
    else:
        rec("行数一致", True, f"{len(v1_lines)} 行")
        diff_lines = [
            (i + 1, a.rstrip("\n"), b.rstrip("\n"))
            for i, (a, b) in enumerate(zip(v1_lines, v2_lines))
            if a != b
        ]
        only_key = all(
            a.replace('"type":', '"element_type":') == b for _, a, b in diff_lines
        )
        rec("仅 3 行发生变化", len(diff_lines) == 3,
            f"{len(diff_lines)} 行：{[i for i, _, _ in diff_lines]}")
        rec("变化仅为键名 type→element_type", only_key,
            "；".join(f"L{i}: {a.strip()} → {b.strip()}" for i, a, b in diff_lines))

    # ---- 1. JSON 可解析 -----------------------------------------------
    rec("JSON 可解析", True, f"UTF-8 + json.loads 成功，{len(v2_bytes)} B")

    # ---- 2/3/4. elements 字段名与取值 ---------------------------------
    els = data["claims"][0]["elements"]
    all_have = all("element_type" in el for el in els)
    none_old = all("type" not in el for el in els)
    rec("三个元素均为 element_type", all_have,
        "；".join(f"{el.get('element_id')}={el.get('element_type')}" for el in els))
    rec("elements 内不存在旧 type 字段", none_old,
        f"仍含 type 的元素：{[el.get('element_id') for el in els if 'type' in el] or '无'}")

    # 全文不得再出现裸 "type": 键（relations 等也没有）
    raw_text_file = v2_bytes.decode("utf-8")
    stray = raw_text_file.count('"type":')
    rec("全文无残留 \"type\": 键", stray == 0, f"残留 {stray} 处")

    rec("枚举值保持 ACTOR/ACTION/OUTCOME",
        [el.get("element_type") for el in els] == ["ACTOR", "ACTION", "OUTCOME"],
        str([el.get("element_type") for el in els]))

    el_types = {t.value for t in M.ElementType}
    rec("枚举值合法", all(el["element_type"] in el_types for el in els),
        f"全部 ∈ {len(el_types)} 种 ElementType")

    # ---- 5. 正文 SHA256 -----------------------------------------------
    src = data["sources"][0]
    raw_text = src["raw_text"]
    digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    rec("正文 SHA256 未变", digest == EXPECTED_RAW_SHA,
        f"实算 {digest}")
    rec("正文哈希声明未变", src.get("raw_text_sha256") == EXPECTED_RAW_SHA,
        src.get("raw_text_sha256"))
    rec("正文逐字节与 v1 相同",
        raw_text == json.loads(v1_bytes.decode("utf-8"))["sources"][0]["raw_text"],
        f"{len(raw_text)} 字符")

    # ---- 6/7. span 与偏移 ---------------------------------------------
    ev = data["evidences"][0]
    span = ev["span"]
    idx = raw_text.find(span)
    rec("span 原文未变", span == EXPECTED_SPAN, repr(span))
    rec("span 偏移未变", ev.get("span_offset") == EXPECTED_OFFSET, str(ev.get("span_offset")))
    rec("偏移与实际一致", ev.get("span_offset") == [idx, idx + len(span)],
        f"实算 [{idx}, {idx + len(span)}]")
    rec("span 唯一出现", raw_text.count(span) == 1, f"{raw_text.count(span)} 次")

    # ---- 8. ID / Link / V-8 -------------------------------------------
    hits = scan_forbidden_fields(data)
    rec("V-8 结论字段扫描", not hits, f"命中 {hits or '无'}")

    ids = [s["record_id"] for s in data["sources"]]
    ids += [e["ue_id"] for e in data["evidences"]]
    for c in data["claims"]:
        ids.append(c["claim_id"])
        ids += [el["element_id"] for el in c["elements"]]
    ids += [lk["link_id"] for lk in data["links"]]
    rec("ID 格式合法", all(ID_RE.match(i) for i in ids), f"{len(ids)} 个")
    rec("ID 唯一", len(set(ids)) == len(ids), f"唯一 {len(set(ids))}/{len(ids)}")

    ue_ids = {e["ue_id"] for e in data["evidences"]}
    claim_ids = {c["claim_id"] for c in data["claims"]}
    el_ids = {el["element_id"] for c in data["claims"] for el in c["elements"]}
    st = {s.value for s in M.SupportType}
    ps = {p.value for p in M.ProofStatus}
    problems = []
    for lk in data["links"]:
        if lk["claim_id"] not in claim_ids:
            problems.append(f"{lk['link_id']}: claim 缺失")
        if lk["ue_id"] not in ue_ids:
            problems.append(f"{lk['link_id']}: ue 缺失")
        if lk["element_id"] not in el_ids:
            problems.append(f"{lk['link_id']}: element 缺失")
        if lk["supporting_evidence_span"] != span:
            problems.append(f"{lk['link_id']}: span 不一致")
        if lk.get("support_type") not in st:
            problems.append(f"{lk['link_id']}: support_type 非法")
        if lk.get("verification_status") not in ps:
            problems.append(f"{lk['link_id']}: verification_status 非法")
    rec("Link 关联与取值", not problems, "；".join(problems) if problems else "3 条全部有效")

    rec("verification_status 仍为 UNVERIFIED",
        all(lk["verification_status"] == "UNVERIFIED" for lk in data["links"]),
        str([lk["verification_status"] for lk in data["links"]]))

    rec("claim_evidence_model 未变",
        data["claims"][0]["claim_evidence_model"] == "FACT_ABOUT_STATEMENT",
        data["claims"][0]["claim_evidence_model"])
    rec("无新增 Claim", len(data["claims"]) == 1, f"{len(data['claims'])} 个")
    rec("无 derived_from_claim_id",
        "derived_from_claim_id" not in data["claims"][0], "未出现该字段")
    rec("时间格式与 V-7", bool(ISO_RE.match(data["topic"]["as_of"]))
        and bool(ISO_RE.match(src["published"]))
        and src["published"] <= data["topic"]["as_of"],
        f"{src['published']} ≤ {data['topic']['as_of']}")

    payload = {
        "v1": {"path": str(V1), "bytes": len(v1_bytes),
               "sha256": hashlib.sha256(v1_bytes).hexdigest()},
        "v2": {"path": str(V2), "bytes": len(v2_bytes),
               "sha256": hashlib.sha256(v2_bytes).hexdigest()},
        "changed_lines": [{"line": i, "before": a, "after": b} for i, a, b in diff_lines],
        "raw_text_sha256": digest,
        "span": span,
        "span_len": len(span),
        "span_offset_actual": [idx, idx + len(span)],
        "checks": results,
        "pass": sum(1 for r in results if r["result"] == "PASS"),
        "fail": sum(1 for r in results if r["result"] == "FAIL"),
        "note": "纯静态核验；未调用 load_manual_bundle，未执行 T3，无网络",
    }
    with open(OUT, "x", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    w = max(len(r["check"]) for r in results)
    for r in results:
        print(f"{r['result']:4s}  {r['check']:<{w}}  {r['detail']}")
    print(f"\nPASS={payload['pass']}  FAIL={payload['fail']}")
    print("v1_sha256 =", payload["v1"]["sha256"])
    print("v2_sha256 =", payload["v2"]["sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
