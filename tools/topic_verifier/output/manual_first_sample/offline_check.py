"""BBC 首条人工样本 —— 离线静态核验（不调用 load_manual_bundle，不执行 T3）。

边界
----
* 只读输入 JSON；只做纯字符串 / 枚举 / 字段名检查。
* 不导入 acquisition / cli，不发起任何网络，不调用模型。
* 唯一写入：同目录下的 offline_check_result.json（证据留档）。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(r"D:\yuewei-intelligence-dev")
sys.path.insert(0, str(ROOT))

from tools.topic_verifier import models as M            # 仅取枚举与常量，纯声明
from tools.topic_verifier.manual_input import scan_forbidden_fields  # 纯函数，V-8

SAMPLE = Path(__file__).resolve().parent / "bbc_var_20261109_manual.json"
OUT = Path(__file__).resolve().parent / "offline_check_result.json"

ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,63}$")

results: list[dict] = []


def rec(name: str, ok: bool, detail: str) -> None:
    results.append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail})


def main() -> int:
    raw_bytes = SAMPLE.read_bytes()
    data = json.loads(raw_bytes.decode("utf-8"))
    rec("JSON 可解析", True, f"UTF-8 解码 + json.loads 成功，{len(raw_bytes)} B")

    # ---- 1. 顶层结构 -------------------------------------------------
    rec("schema_version", data.get("schema_version") == "tv-manual-1",
        f"实际 {data.get('schema_version')!r}，要求 'tv-manual-1'")
    tops = [k for k in ("topic", "sources", "evidences", "claims", "links") if k in data]
    rec("顶层字段齐备", len(tops) == 5, f"存在：{tops}")

    # ---- 2. V-8 禁止字段（调用真实实现） ------------------------------
    hits = scan_forbidden_fields(data)
    rec("V-8 结论字段扫描", not hits, f"命中 {hits or '无'}")

    # ---- 3. 正文哈希 -------------------------------------------------
    src = data["sources"][0]
    raw_text = src.get("raw_text", "")
    digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    rec("raw_text SHA256", digest == src.get("raw_text_sha256"),
        f"实算 {digest}；声明 {src.get('raw_text_sha256')}")

    # ---- 4. span 与偏移 ----------------------------------------------
    ev = data["evidences"][0]
    span = ev["span"]
    idx = raw_text.find(span)
    off = ev.get("span_offset")
    rec("span 是严格连续子串", idx >= 0, f"raw_text.find(span) = {idx}")
    rec("span 唯一出现", raw_text.count(span) == 1, f"出现 {raw_text.count(span)} 次")
    rec("span 偏移与声明一致", off == [idx, idx + len(span)],
        f"实算 [{idx}, {idx + len(span)}]；声明 {off}")
    rec("span 长度", True, f"{len(span)} 字符（门槛 SPAN_MIN_CHARS=80 仅供参考）")

    # ---- 5. ID 唯一性与格式 -------------------------------------------
    ids: list[str] = []
    for s in data["sources"]:
        ids.append(s["record_id"])
    for e in data["evidences"]:
        ids.append(e["ue_id"])
    for c in data["claims"]:
        ids.append(c["claim_id"])
        ids.extend(el["element_id"] for el in c["elements"])
    for lk in data["links"]:
        ids.append(lk["link_id"])
    bad = [i for i in ids if not ID_RE.match(i)]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    rec("ID 格式合法", not bad, f"非法 {bad or '无'}（正则 ^[A-Za-z][A-Za-z0-9_.:-]{{0,63}}$）")
    rec("ID 全局唯一", not dup, f"重复 {dup or '无'}；共 {len(ids)} 个")

    # ---- 6. 枚举合法性 -------------------------------------------------
    el_types = {t.value for t in M.ElementType}
    cem = {m.value for m in M.ClaimEvidenceModel}
    st = {s.value for s in M.SupportType}
    ps = {p.value for p in M.ProofStatus}
    fs = {s.value for s in M.FetchStatus}

    rec("fetch_status 合法", src.get("fetch_status") in fs,
        f"{src.get('fetch_status')!r} ∈ {sorted(fs)}")

    # ---- 7. 关键：elements 字段名是否符合代码要求 ---------------------
    claim = data["claims"][0]
    field_issues = []
    for el in claim["elements"]:
        has_type = "element_type" in el
        has_short = "type" in el
        if not has_type:
            field_issues.append(
                f"{el.get('element_id')}: 缺 'element_type'（实际提供 {'type' if has_short else '无'}）"
            )
    rec("elements[].element_type 字段名", not field_issues,
        "；".join(field_issues) if field_issues else "全部使用 element_type")

    # 枚举值本身是否合法（即便字段名错，也单独核一次值域）
    for el in claim["elements"]:
        v = el.get("element_type") or el.get("type")
        rec(f"element_type 取值 {el.get('element_id')}", v in el_types,
            f"{v!r} ∈ {sorted(el_types)}")

    rec("claim_evidence_model 合法", claim.get("claim_evidence_model") in cem,
        f"{claim.get('claim_evidence_model')!r} ∈ {sorted(cem)}")

    # ---- 8. Link 引用完整性 -------------------------------------------
    ue_ids = {e["ue_id"] for e in data["evidences"]}
    rec_ids = {s["record_id"] for s in data["sources"]}
    claim_ids = {c["claim_id"] for c in data["claims"]}
    el_ids = {el["element_id"] for c in data["claims"] for el in c["elements"]}

    problems = []
    for lk in data["links"]:
        if lk["claim_id"] not in claim_ids:
            problems.append(f"{lk['link_id']}: claim 不存在")
        if lk["ue_id"] not in ue_ids:
            problems.append(f"{lk['link_id']}: ue 不存在")
        if lk["element_id"] not in el_ids:
            problems.append(f"{lk['link_id']}: element 不存在")
        if lk["supporting_evidence_span"] != span:
            problems.append(f"{lk['link_id']}: span 与 evidence 不一致")
        if lk.get("support_type") not in st:
            problems.append(f"{lk['link_id']}: support_type 非法")
        if lk.get("verification_status") not in ps:
            problems.append(f"{lk['link_id']}: verification_status 非法")
    rec("Link 引用与取值", not problems, "；".join(problems) if problems else "3 条 link 全部指向有效实体")

    # ---- 9. 不得擅自升级为 HUMAN_VERIFIED -----------------------------
    ups = [lk["link_id"] for lk in data["links"] if lk.get("verification_status") == "HUMAN_VERIFIED"]
    rec("verification_status 未被升级", not ups, f"被升级：{ups or '无'}（全部 UNVERIFIED）")

    # ---- 10. Evidence 与 Record 关联 ----------------------------------
    rec("evidence.record_id 存在", ev["record_id"] in rec_ids, ev["record_id"])
    rec("record.url 与 topic.source_url 同源",
        src["url"].split("//")[-1].split("/")[0] == data["topic"]["source_url"].split("//")[-1].split("/")[0],
        f"record={src['url']} | topic={data['topic']['source_url']}")

    # ---- 11. 时间格式 -------------------------------------------------
    iso = re.compile(
        r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?)?$"
    )
    rec("topic.as_of 格式", bool(iso.match(data["topic"]["as_of"])), data["topic"]["as_of"])
    rec("source.published 格式", bool(iso.match(src["published"])), src["published"])
    rec("published ≤ as_of（V-7）",
        src["published"] <= data["topic"]["as_of"],
        f"{src['published']} ≤ {data['topic']['as_of']}")

    # ---- 12. Q6 语义（非字段级） --------------------------------------
    rec("Q6 双单元结构（语义）", False,
        "FACT_ABOUT_STATEMENT 按计划 §1.7.1 须拆为「陈述事实单元 + 内容事实单元」并由 "
        "derived_from_claim_id 关联；本样本仅 1 个 claim，无内容事实单元")

    payload = {
        "sample": str(SAMPLE),
        "sample_bytes": len(raw_bytes),
        "sample_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "raw_text_sha256": digest,
        "span": span,
        "span_len": len(span),
        "span_offset_actual": [idx, idx + len(span)],
        "span_offset_declared": off,
        "checks": results,
        "pass": sum(1 for r in results if r["result"] == "PASS"),
        "fail": sum(1 for r in results if r["result"] == "FAIL"),
        "note": "本脚本不调用 load_manual_bundle，不执行 T3，不发网络请求",
    }
    with open(OUT, "x", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    w = max(len(r["check"]) for r in results)
    for r in results:
        print(f"{r['result']:4s}  {r['check']:<{w}}  {r['detail']}")
    print(f"\nPASS={payload['pass']}  FAIL={payload['fail']}")
    print("sample_sha256 =", payload["sample_sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
