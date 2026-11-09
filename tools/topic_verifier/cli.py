"""独立 CLI（T1-C）。

用法示例::

    python -m tools.topic_verifier.cli --mode title --title "曼城 115 项指控"
    python -m tools.topic_verifier.cli --mode url --url https://www.bbc.com/sport/...
    python -m tools.topic_verifier.cli --mode text --text-file case.txt
    python -m tools.topic_verifier.cli --mode json --input case.json
    python -m tools.topic_verifier.cli --mode csv --input topics.csv

    # 写入指定 SQLite（不指定则不落盘）
    python -m tools.topic_verifier.cli --mode json --input case.json --db ./out/tv.sqlite3

**本阶段不做的事**：不抓取网页、不调用 Google News RSS、不调用 AI Provider、
不做 E0–E4 定级、不做发布闸门。URL 只被记录与规范化，不会被访问。

退出码：``0`` 成功，``2`` 输入/校验失败，``3`` 用法错误。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Sequence

from . import NOT_IMPLEMENTED_IN_T1, STAGE, __version__
from .input_handler import InputValidationError, parse_input
from .manual_input import ManualInputError, load_manual_bundle
from .models import InputMode, ModelValidationError
from .storage import StorageError, Store

EXIT_OK = 0
EXIT_VALIDATION = 2
EXIT_USAGE = 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="topic_verifier",
        description="topic_verifier T1：输入层与数据模型（不抓取、不调用模型）",
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=[m.value for m in InputMode],
        help="输入模式",
    )
    parser.add_argument("--title", help="选题标题（mode=title/url/text）")
    parser.add_argument("--url", help="选题来源链接（不会被抓取）")
    parser.add_argument("--description", help="选题描述")
    parser.add_argument(
        "--questions",
        help="调查问题，用 | 分隔",
    )
    parser.add_argument("--text", help="直接粘贴的正文")
    parser.add_argument("--text-file", dest="text_file", help="正文文本文件路径")
    parser.add_argument("--input", help="结构化 JSON 或 CSV 文件路径")
    parser.add_argument("--as-of", dest="as_of", help="核验基准时间（ISO 8601）")
    parser.add_argument("--out", help="把结果 JSON 写到指定路径")
    parser.add_argument("--db", help="SQLite 存储路径（不指定则不落盘）")
    parser.add_argument("--quiet", action="store_true", help="只输出错误与退出码")
    parser.add_argument("--version", action="version", version=f"topic_verifier {__version__} ({STAGE})")
    return parser


def _result_payload(
    *,
    mode: str,
    topics: list[dict[str, Any]],
    stats: dict[str, int] | None = None,
    rejected: list[dict[str, Any]] | None = None,
    warnings: list[str] | None = None,
    db: str | None = None,
) -> dict[str, Any]:
    return {
        "ok": True,
        "stage": STAGE,
        "version": __version__,
        "mode": mode,
        "topic_count": len(topics),
        "topics": topics,
        "stats": stats or {},
        "rejected_items": rejected or [],
        "warnings": warnings or [],
        "db": db,
        "not_implemented": list(NOT_IMPLEMENTED_IN_T1),
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    mode = args.mode

    if mode == InputMode.JSON.value:
        if not args.input:
            raise InputValidationError("mode=json 时必须提供 --input <json 路径>")
        bundle = load_manual_bundle(args.input)
        topic = bundle.topic
        topics = [
            {
                "topic_id": topic.topic_id,
                "title": topic.title,
                "source_url": topic.source_url,
                "as_of": topic.as_of,
            }
        ]
        if args.db:
            with Store(args.db) as store:
                store.append_topic(topic)
                store.append_graph(bundle.graph)
        return _result_payload(
            mode=mode,
            topics=topics,
            stats=bundle.graph.stats(),
            rejected=[r.to_dict() for r in bundle.rejected_items],
            warnings=bundle.warnings,
            db=args.db,
        )

    topics_in = parse_input(
        mode,
        title=args.title,
        url=args.url,
        description=args.description,
        questions=args.questions,
        text=args.text,
        text_file=args.text_file,
        as_of=args.as_of,
        input=args.input,
        csv_path=args.input,
    )

    topics = [
        {
            "topic_id": t.topic_id,
            "title": t.title,
            "source_url": t.source_url,
            "as_of": t.as_of,
        }
        for t in topics_in
    ]

    if args.db:
        with Store(args.db) as store:
            for t in topics_in:
                store.append_topic(t)

    return _result_payload(mode=mode, topics=topics, db=args.db)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:  # argparse 用法错误
        return EXIT_USAGE if exc.code not in (0, None) else EXIT_OK

    try:
        payload = run(args)
    except (InputValidationError, ManualInputError, ModelValidationError) as exc:
        return _fail("validation_error", exc, args, EXIT_VALIDATION)
    except StorageError as exc:
        return _fail("storage_error", exc, args, EXIT_VALIDATION)
    except OSError as exc:
        return _fail("io_error", exc, args, EXIT_VALIDATION)

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir and not os.path.isdir(out_dir):
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")

    if not args.quiet:
        if args.out:
            print(f"已写入 {args.out}")
        else:
            print(text)
    return EXIT_OK


def _fail(kind: str, exc: BaseException, args: argparse.Namespace, code: int) -> int:
    payload = {
        "ok": False,
        "stage": STAGE,
        "error_type": kind,
        "error": str(exc),
    }
    sys.stderr.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    if getattr(args, "out", None):
        # 失败时不写成功报告，避免下游把半成品当结果
        pass
    return code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
