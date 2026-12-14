#!/usr/bin/env python3
"""A 线：正文抽取离线验证。

要回答的问题
------------
``tools/topic_verifier/acquisition.py`` 里的抽取逻辑，能不能脱离网络、
只拿本地 HTML 就独立跑起来？它到底负责到哪一层？

五层能力必须分开记，不能混为一谈（任务书 §三 特别要求）：

  第 1 层  HTML 加载       —— 把字节流变成 str
  第 2 层  正文抽取       —— 从 DOM 里挑出正文容器和段落
  第 3 层  正文清洗       —— 去样板文字、压缩空白、去重
  第 4 层  正文质量判断   —— 500 字符 / 3 段 / span 三条件
  第 5 层  主链路接入     —— bot.py 是否调用

本模块只测前 4 层。第 5 层的事实是：bot.py 对 acquisition 零引用
（grep 结果为 0），所以「主链路接入」= 未接入，本轮不假装它已接入。

实测结果由 run() 返回，报告里的矩阵直接取自返回值，不手写。
"""

from __future__ import annotations

import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.fio_run02.support import HTML_DIR, load_html, make_outcome  # noqa: E402
from tools.topic_verifier import acquisition as acq  # noqa: E402
from tools.topic_verifier.models import FetchStatus  # noqa: E402

# 每份 fixture 的目的（写进矩阵，便于报告直接引用）
CASES = [
    ("01_normal_article.html", "正常文章正文", "article 容器 + 4 个长段落"),
    ("02_empty_body.html", "正文为空", "article 存在但无达标段落"),
    ("03_nav_ads_only.html", "只有导航和广告", "无 article，全是链接与广告位"),
    ("04_duplicate_paragraphs.html", "正文重复段落", "同一段落出现 3 次 + 1 段新内容"),
    ("05_malformed.html", "HTML 结构异常", "p/h1 未闭合，属性无引号"),
    ("06_non_article_page.html", "非文章页面", "表格型列表页 + 说明句"),
]

# 状态门槛（与 GATE 门槛是两件事，任务书要求不得混用）
MIN_ARTICLE_CHARS = acq.MIN_ARTICLE_CHARS


def _status_by_chars(char_count: int) -> str:
    """按 acquisition 的 300 字符门槛推导「若接入主链会得到什么状态」。

    这是**推演**，不是实际写回：本轮没有调用 fetch()，也没有改任何
    fetch_status 字段。报告里必须标成「推演值」。
    """
    return (
        FetchStatus.OK.value
        if char_count >= MIN_ARTICLE_CHARS
        else FetchStatus.EXTRACT_PARTIAL.value
    )


def run_one(filename: str, purpose: str, note: str) -> dict:
    html = load_html(filename)
    outcome = make_outcome(html, url=f"https://fixture.local/{filename}")

    # ---- 第 1 层：HTML 加载 ----
    decoded = outcome.decoded_text
    layer1 = {
        "bytes": len(outcome.body),
        "decoded_chars": len(decoded),
        "charset": outcome.charset,
        "ok": bool(decoded.strip()),
    }

    # ---- 第 2/3 层：抽取 + 清洗（同一个函数的产物，分开统计可观察点）----
    extraction = acq.extract_article(outcome)
    text = acq.extract_text(outcome)

    # 清洗是否真的发生：正文里不应残留标签
    layer3 = {
        "text_has_tag": "<" in text and ">" in text,
        "text_equals_join_of_paragraphs": text == "\n\n".join(extraction.paragraphs),
        "paragraphs_deduped": len(set(extraction.paragraphs)) == len(extraction.paragraphs),
    }

    # ---- 第 4 层：质量判断 ----
    gate = acq.evaluate_extraction(outcome, extraction=extraction)

    return {
        "fixture": filename,
        "purpose": purpose,
        "note": note,
        "layer1_html_load": layer1,
        "layer2_extract": {
            "reason": extraction.reason,
            "paragraph_count": extraction.paragraph_count,
            "char_count": extraction.char_count,
            "container_tag": extraction.container_tag,
            "container_score": round(extraction.container_score, 3),
            "overflow": extraction.overflow,
            "is_empty": extraction.is_empty,
        },
        "layer3_clean": layer3,
        "meta": {
            "title": extraction.title,
            "published": extraction.published,
            "url": outcome.url,
        },
        "layer4_gate": {
            "meets_chars": gate.meets_chars,
            "meets_paragraphs": gate.meets_paragraphs,
            "meets_span": gate.meets_span,
            "passed": gate.passed,
            "describe": gate.describe(),
            "span_chars": len(gate.span),
        },
        "text_len": len(text),
        "text_preview": text[:120],
        "status_if_wired": _status_by_chars(extraction.char_count),
        "status_if_wired_is_inference": True,
    }


def run() -> dict:
    rows = [run_one(f, p, n) for f, p, n in CASES]
    return {
        "line": "A",
        "title": "正文抽取离线验证",
        "interface": {
            "extract_article": "extract_article(outcome: FetchOutcome) -> ArticleExtraction",
            "extract_text": "extract_text(outcome: FetchOutcome) -> str",
            "evaluate_extraction": "evaluate_extraction(outcome, *, extraction=None) -> ExtractionGate",
            "outcome_ctor": "FetchOutcome(frozen dataclass) —— 可用 body=bytes 直接构造，无网络依赖",
            "grep_error": acq.GATE_MIN_CHARS,
            "min_article_chars": MIN_ARTICLE_CHARS,
            "gate_min_chars": acq.GATE_MIN_CHARS,
            "gate_min_paragraphs": acq.GATE_MIN_PARAGRAPHS,
            "span_min_chars": acq.SPAN_MIN_CHARS,
        },
        "layers": {
            "1_html_load": "已实现（FetchOutcome.decoded_text）",
            "2_extract": "已实现（extract_article / _extract_from_html）",
            "3_clean": "已实现（_is_boilerplate / _norm_text / _paragraphs_in）",
            "4_quality": "已实现（evaluate_extraction，与状态门槛分离）",
            "5_wire_into_bot": "未接入（bot.py 对 acquisition 零引用，见 E 线证据）",
        },
        "rows": rows,
        "counts": {
            "total": len(rows),
            "extracted_nonempty": sum(1 for r in rows if r["layer2_extract"]["paragraph_count"] > 0),
            "gate_passed": sum(1 for r in rows if r["layer4_gate"]["passed"]),
            "empty_reason": sum(1 for r in rows if r["layer2_extract"]["reason"]),
        },
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    # 人类可读一览
    print("\n" + "=" * 100)
    print(f"{'fixture':<32}{'reason':<12}{'paras':>6}{'chars':>7}{'容器':<10}{'gate':<6}标题")
    print("-" * 100)
    for r in out["rows"]:
        e, g = r["layer2_extract"], r["layer4_gate"]
        print(
            f"{r['fixture']:<32}{(e['reason'] or '-'):<12}"
            f"{e['paragraph_count']:>6}{e['char_count']:>7}"
            f"{(e['container_tag'] or '-'):<10}"
            f"{('PASS' if g['passed'] else 'FAIL'):<6}"
            f"{r['meta']['title'][:28]}"
        )
    print("=" * 100)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
