"""v3 受限运行时加载验证：只调用一次 load_manual_bundle(v3_path)。

本脚本是「人工输入加载验证」，**不是完整 T3 执行**：
不抓取、不调用模型、不推送、不做 claim 自动抽取、不跑 T3 测试套件。

为使「零网络」成为经验性结论而非口头声明，本脚本在调用前安装进程内
socket 守卫：任何 connect / create_connection 尝试都会被记录并拒绝。
守卫与插桩只作用于本进程，不修改仓库内任何源文件（前后哈希自证）。
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(BASE, "..", "..", "..", ".."))
TARGET = os.path.join(BASE, "bbc_var_20261109_manual_v3.json")
OUT = os.path.join(BASE, "runtime_load_result.json")

WATCHED_SOURCES = [
    "tools/topic_verifier/models.py",
    "tools/topic_verifier/manual_input.py",
    "tools/topic_verifier/input_handler.py",
    "tools/topic_verifier/cli.py",
]

result: dict = {}


def sha256_file(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout.strip()


def main() -> int:
    sys.path.insert(0, REPO)

    result["target_path"] = TARGET
    result["target_sha256"] = sha256_file(TARGET)
    result["target_bytes"] = os.path.getsize(TARGET)
    result["repo"] = REPO
    result["branch"] = git("rev-parse", "--abbrev-ref", "HEAD")
    result["head"] = git("rev-parse", "HEAD")
    result["python"] = sys.version.split()[0]
    result["sources_before"] = {p: sha256_file(os.path.join(REPO, p)) for p in WATCHED_SOURCES}

    # ---- 网络守卫（进程内） -------------------------------------------
    net_attempts: list[str] = []
    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex
    orig_create_connection = socket.create_connection

    def blocked_connect(self, address, *a, **kw):
        net_attempts.append(f"socket.connect{address!r}")
        raise RuntimeError("NETWORK_BLOCKED_BY_RUNTIME_VALIDATION_GUARD")

    def blocked_connect_ex(self, address, *a, **kw):
        net_attempts.append(f"socket.connect_ex{address!r}")
        raise RuntimeError("NETWORK_BLOCKED_BY_RUNTIME_VALIDATION_GUARD")

    def blocked_create_connection(address, *a, **kw):
        net_attempts.append(f"create_connection{address!r}")
        raise RuntimeError("NETWORK_BLOCKED_BY_RUNTIME_VALIDATION_GUARD")

    socket.socket.connect = blocked_connect
    socket.socket.connect_ex = blocked_connect_ex
    socket.create_connection = blocked_create_connection

    # ---- 导入被测代码 --------------------------------------------------
    import tools.topic_verifier.manual_input as mi
    import tools.topic_verifier.models as models

    result["sources_after_import"] = {
        p: sha256_file(os.path.join(REPO, p)) for p in WATCHED_SOURCES
    }

    # ---- 插桩（仅内存，不改源文件） ------------------------------------
    find_span_calls: list[dict] = []
    orig_find_span = mi._find_span

    def spy_find_span(span, raw, offset=None):
        out = orig_find_span(span, raw, offset)
        find_span_calls.append(
            {
                "span_len": len(span) if isinstance(span, str) else None,
                "raw_len": len(raw) if isinstance(raw, str) else None,
                "offset": list(offset) if offset is not None else None,
                "result": out,
            }
        )
        return out

    mi._find_span = spy_find_span

    span_check_calls: list[dict] = []
    orig_check = models.TopicGraph._check_link_span

    def spy_check(link, record):
        entry = {
            "link_id": link.link_id,
            "record_id": record.record_id,
            "raw_len": len(record.raw_text),
            "span_len": len(link.supporting_evidence_span or ""),
            "span_in_raw": (link.supporting_evidence_span or "") in record.raw_text,
            "outcome": None,
        }
        span_check_calls.append(entry)
        try:
            out = orig_check(link, record)
        except Exception as exc:  # noqa: BLE001
            entry["outcome"] = f"{type(exc).__name__}: {exc}"
            raise
        entry["outcome"] = "OK"
        return out

    models.TopicGraph._check_link_span = staticmethod(spy_check)

    validate_calls: list[dict] = []
    orig_validate = models.TopicGraph.validate

    def spy_validate(self):
        t0 = time.perf_counter()
        try:
            out = orig_validate(self)
        except Exception as exc:  # noqa: BLE001
            validate_calls.append(
                {
                    "outcome": f"{type(exc).__name__}: {exc}",
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
                }
            )
            raise
        validate_calls.append(
            {"outcome": "OK", "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3)}
        )
        return out

    models.TopicGraph.validate = spy_validate

    # ---- 唯一一次加载调用 ----------------------------------------------
    t0 = time.perf_counter()
    try:
        bundle = mi.load_manual_bundle(TARGET)
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - t0
        result.update(
            {
                "load_ok": False,
                "elapsed_s": round(elapsed, 6),
                "exception_type": type(exc).__name__,
                "exception_message": str(exc),
                "exception_mro": [c.__name__ for c in type(exc).__mro__],
                "traceback": traceback.format_exc(),
                "traceback_last_frame": traceback.extract_tb(exc.__traceback__)[-1]._asdict(),
                "find_span_calls": find_span_calls,
                "check_link_span_calls": span_check_calls,
                "validate_calls": validate_calls,
                "net_attempts": net_attempts,
                "sources_after": {
                    p: sha256_file(os.path.join(REPO, p)) for p in WATCHED_SOURCES
                },
            }
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    elapsed = time.perf_counter() - t0

    graph = bundle.graph
    rec = graph.records["bbc_var_20261109_01"]
    ue = graph.underlying_evidences["UE-BBC-001"]
    claim = graph.claims["CL-BBC-001"]

    link_report = []
    for lid, lk in sorted(graph.links.items()):
        link_report.append(
            {
                "link_id": lid,
                "claim_id": lk.claim_id,
                "element_id": lk.element_id,
                "ue_id": lk.ue_id,
                "record_id": lk.record_id,
                "support_type": lk.support_type,
                "verification_status": lk.verification_status,
                "span_len": len(lk.supporting_evidence_span or ""),
                "span_in_record_raw_text": (lk.supporting_evidence_span or "")
                in rec.raw_text,
                "span_find_index": rec.raw_text.find(lk.supporting_evidence_span or ""),
                "element_exists_in_claim": claim.element_by_id(lk.element_id) is not None,
                "ue_exists": lk.ue_id in graph.underlying_evidences,
                "record_exists": lk.record_id in graph.records,
                "registered_in_graph_links": lid in graph.links,
            }
        )

    result.update(
        {
            "load_ok": True,
            "elapsed_s": round(elapsed, 6),
            "bundle_type": type(bundle).__name__,
            "schema_version": bundle.schema_version,
            "has_rejections": bundle.has_rejections,
            "rejected_items": [r.to_dict() for r in bundle.rejected_items],
            "rejected_count": len(bundle.rejected_items),
            "warnings": list(bundle.warnings),
            "warning_count": len(bundle.warnings),
            "graph_stats": graph.stats(),
            "summary": bundle.summary(),
            "topic": {
                "topic_id": bundle.topic.topic_id,
                "mode": bundle.topic.mode,
                "as_of": bundle.topic.as_of,
                "title": bundle.topic.title,
                "source_url": bundle.topic.source_url,
            },
            "record": {
                "record_id": rec.record_id,
                "url": rec.url,
                "canonical_url": rec.canonical_url,
                "publisher_id": rec.publisher_id,
                "fetch_status": rec.fetch_status,
                "is_countable": rec.is_countable,
                "title": rec.title,
                "published": rec.published,
                "fetched_at": rec.fetched_at,
                "content_type": rec.content_type,
                "raw_text_len": len(rec.raw_text),
                "raw_text_sha256": rec.raw_text_sha256,
                "raw_text_sha256_matches_target_file": rec.raw_text_sha256
                == json.load(open(TARGET, encoding="utf-8"))["sources"][0]["raw_text_sha256"],
            },
            "underlying_evidence": {
                "ue_id": ue.ue_id,
                "record_ids": list(ue.record_ids),
                "evidence_text_len": len(ue.evidence_text),
                "evidence_text_equals_span": ue.evidence_text
                == "reported just two VAR errors after eight rounds of matches.",
                "evidence_sha256": ue.evidence_sha256,
                "independence_status": ue.independence_status,
            },
            "claim": {
                "claim_id": claim.claim_id,
                "claim_text": claim.claim_text,
                "claim_evidence_model": claim.claim_evidence_model,
                "claim_kind": claim.claim_kind,
                "derived_from_claim_id": claim.derived_from_claim_id,
                "element_count": len(claim.required_elements),
                "elements": [
                    {
                        "element_id": e.element_id,
                        "element_type": e.element_type,
                        "value": e.value,
                        "is_material": e.is_material,
                        "source_span": e.source_span,
                    }
                    for e in claim.required_elements
                ],
            },
            "links": link_report,
            "cross_checks": {
                "records_for_evidence": graph.records_for_evidence("UE-BBC-001"),
                "claims_for_evidence": graph.claims_for_evidence("UE-BBC-001"),
                "elements_for_evidence": graph.elements_for_evidence("UE-BBC-001"),
                "links_for_evidence": sorted(
                    lk.link_id for lk in graph.links_for_evidence("UE-BBC-001")
                ),
                "links_for_element": {
                    eid: sorted(lk.link_id for lk in graph.links_for_element(eid))
                    for eid in ("EL-BBC-001", "EL-BBC-002", "EL-BBC-003")
                },
                "relations_for_claim": [r.relation_id for r in graph.relations_for_claim("CL-BBC-001")],
            },
            "span_validation_evidence": {
                "find_span_call_count": len(find_span_calls),
                "find_span_calls": find_span_calls,
                "check_link_span_call_count": len(span_check_calls),
                "check_link_span_calls": span_check_calls,
                "validate_call_count": len(validate_calls),
                "validate_calls": validate_calls,
            },
            "net_attempts": net_attempts,
            "net_attempt_count": len(net_attempts),
            "heavy_modules_loaded": sorted(
                m
                for m in (
                    "requests",
                    "httpx",
                    "urllib3",
                    "openai",
                    "anthropic",
                    "telegram",
                    "aiohttp",
                )
                if m in sys.modules
            ),
            "sources_after": {
                p: sha256_file(os.path.join(REPO, p)) for p in WATCHED_SOURCES
            },
        }
    )
    result["sources_unmodified"] = result["sources_before"] == result["sources_after"]

    with open(OUT, "x", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(json.dumps({k: v for k, v in result.items() if k != "summary"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
