"""v4 受限运行时加载验证：只调用一次 load_manual_bundle(v4_path)。

重点回答：**V-7 是否实际执行**。
证据方式：对 manual_input.parse_iso_datetime 做进程内观测包装。
`manual_input.py:505` 是唯一以「…published」为 field_name 的调用点，
且它只存在于 `if published and as_of_dt is not None:` 分支内
（`manual_input.py:503-508`）。因此只要记录到该 field_name 的调用，
即证明 V-7 分支确实进入了运行时路径。

不抓取、不调用模型、不推送、不做 claim 抽取、不跑 T3 测试套件。
插桩仅作用于本进程，不改任何源文件（前后哈希自证）。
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
TARGET = os.path.join(BASE, "bbc_var_20261109_manual_v4.json")
OUT = os.path.join(BASE, "runtime_load_result_v4.json")

WATCHED = [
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

    result.update(
        {
            "target_path": TARGET,
            "target_sha256": sha256_file(TARGET),
            "target_bytes": os.path.getsize(TARGET),
            "repo": REPO,
            "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "head": git("rev-parse", "HEAD"),
            "python": sys.version.split()[0],
            "sources_before": {p: sha256_file(os.path.join(REPO, p)) for p in WATCHED},
        }
    )

    # ---- 网络守卫 ------------------------------------------------------
    net_attempts: list[str] = []

    def _block(tag: str):
        raise RuntimeError(f"NETWORK_BLOCKED_BY_V4_VALIDATION_GUARD:{tag}")

    def blocked_connect(self, address, *a, **kw):
        net_attempts.append(f"connect{address!r}")
        _block("connect")

    def blocked_connect_ex(self, address, *a, **kw):
        net_attempts.append(f"connect_ex{address!r}")
        _block("connect_ex")

    def blocked_create_connection(address, *a, **kw):
        net_attempts.append(f"create_connection{address!r}")
        _block("create_connection")

    socket.socket.connect = blocked_connect
    socket.socket.connect_ex = blocked_connect_ex
    socket.create_connection = blocked_create_connection

    import tools.topic_verifier.manual_input as mi
    import tools.topic_verifier.models as models

    result["sources_after_import"] = {
        p: sha256_file(os.path.join(REPO, p)) for p in WATCHED
    }

    # ---- 观测：parse_iso_datetime（用于判定 V-7 是否执行） --------------
    parse_calls: list[dict] = []
    orig_parse = mi.parse_iso_datetime

    def spy_parse(value, field_name="datetime"):
        out = orig_parse(value, field_name)
        parse_calls.append(
            {
                "field_name": field_name,
                "input": value,
                "output_iso": out.isoformat(),
                "tzinfo": str(out.tzinfo),
            }
        )
        return out

    mi.parse_iso_datetime = spy_parse

    # ---- 观测：span 校验链 --------------------------------------------
    find_span_calls: list[dict] = []
    orig_find = mi._find_span

    def spy_find(span, raw, offset=None):
        out = orig_find(span, raw, offset)
        find_span_calls.append(
            {
                "span_len": len(span) if isinstance(span, str) else None,
                "offset": list(offset) if offset is not None else None,
                "result": out,
            }
        )
        return out

    mi._find_span = spy_find

    check_calls: list[dict] = []
    orig_check = models.TopicGraph._check_link_span

    def spy_check(link, record):
        entry = {
            "link_id": link.link_id,
            "record_id": record.record_id,
            "span_len": len(link.supporting_evidence_span or ""),
            "span_in_raw": (link.supporting_evidence_span or "") in record.raw_text,
            "outcome": None,
        }
        check_calls.append(entry)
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
                {"outcome": f"{type(exc).__name__}: {exc}",
                 "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3)}
            )
            raise
        validate_calls.append(
            {"outcome": "OK", "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3)}
        )
        return out

    models.TopicGraph.validate = spy_validate

    # ---- 唯一一次加载 --------------------------------------------------
    t0 = time.perf_counter()
    try:
        bundle = mi.load_manual_bundle(TARGET)
    except Exception as exc:  # noqa: BLE001
        result.update(
            {
                "load_ok": False,
                "elapsed_s": round(time.perf_counter() - t0, 6),
                "exception_type": type(exc).__name__,
                "exception_message": str(exc),
                "exception_mro": [c.__name__ for c in type(exc).__mro__],
                "traceback": traceback.format_exc(),
                "parse_calls": parse_calls,
                "net_attempts": net_attempts,
            }
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    elapsed = time.perf_counter() - t0

    graph = bundle.graph
    rec = graph.records["bbc_var_20261109_01"]
    claim = graph.claims["CL-BBC-001"]

    # ---- V-7 判定（基于观测到的 parse 调用） ---------------------------
    published_calls = [c for c in parse_calls if c["field_name"].endswith(".published")]
    v7_executed = len(published_calls) > 0
    as_of_calls = [c for c in parse_calls if c["field_name"] == "as_of"]
    v7_detail: dict = {
        "executed": v7_executed,
        "published_parse_calls": published_calls,
        "as_of_parse_calls": as_of_calls,
        "code_site": "manual_input.py:503-508（唯一以 field_name 结尾为 .published 的 parse 调用点）",
    }
    if v7_executed:
        pub_dt = models.parse_iso_datetime(rec.published, "published")
        as_of_dt = models.parse_iso_datetime(bundle.topic.as_of, "as_of")
        v7_detail.update(
            {
                "published_normalized": rec.published,
                "as_of_normalized": bundle.topic.as_of,
                "comparison": f"{pub_dt.isoformat()} > {as_of_dt.isoformat()} -> {pub_dt > as_of_dt}",
                "raised": False,
                "conclusion": "V-7 分支已执行，比较结果为 False，未抛错，记录被接受",
            }
        )
    else:
        v7_detail["reason_not_executed"] = "未观测到 .published 的 parse 调用"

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
            "topic": {
                "topic_id": bundle.topic.topic_id,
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
                "published": rec.published,
                "published_input_raw": json.load(open(TARGET, encoding="utf-8"))[
                    "sources"
                ][0]["published"],
                "fetched_at": rec.fetched_at,
                "raw_text_len": len(rec.raw_text),
                "raw_text_sha256": rec.raw_text_sha256,
            },
            "claim": {
                "claim_id": claim.claim_id,
                "claim_evidence_model": claim.claim_evidence_model,
                "derived_from_claim_id": claim.derived_from_claim_id,
                "element_count": len(claim.required_elements),
            },
            "links": [
                {
                    "link_id": lid,
                    "element_id": lk.element_id,
                    "verification_status": lk.verification_status,
                    "span_in_record_raw_text": (lk.supporting_evidence_span or "")
                    in rec.raw_text,
                    "span_find_index": rec.raw_text.find(lk.supporting_evidence_span or ""),
                }
                for lid, lk in sorted(graph.links.items())
            ],
            "v7": v7_detail,
            "parse_calls": parse_calls,
            "span_validation_evidence": {
                "find_span_call_count": len(find_span_calls),
                "find_span_calls": find_span_calls,
                "check_link_span_call_count": len(check_calls),
                "check_link_span_calls": check_calls,
                "validate_call_count": len(validate_calls),
                "validate_calls": validate_calls,
            },
            "net_attempts": net_attempts,
            "net_attempt_count": len(net_attempts),
            "heavy_modules_loaded": sorted(
                m
                for m in ("requests", "httpx", "urllib3", "openai", "anthropic",
                          "telegram", "aiohttp")
                if m in sys.modules
            ),
            "sources_after": {p: sha256_file(os.path.join(REPO, p)) for p in WATCHED},
        }
    )
    result["sources_unmodified"] = result["sources_before"] == result["sources_after"]

    with open(OUT, "x", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
