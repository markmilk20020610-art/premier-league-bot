#!/usr/bin/env python3
"""FIO-PHASE-01 · B 线：采集与正文生产链路。

目标：让新闻不再停留在 RSS 标题与摘要层，建立可被后续情报分析使用的正文级输入。

四层职责（分开实现，不合并成一个布尔值）
----------------------------------------
  采集       ingest()     -> RawItem（原始内容 + 哈希，永不覆盖）
  抽取       extract()    -> Extraction（调用真实 acquisition.extract_article）
  规范化     normalize()  -> Normalized（标题/URL/时间/语言/清洗/实体候选）
  质量判定   judge()      -> 状态码（FETCH_* / EXTRACTION_* / QUALITY_* / DUPLICATE_*）

三条不可越过的边界
------------------
1. **不把「读 fixture 成功」写成「抽取成功」**：抽取一律走 acquisition.extract_article，
   它返回 reason 就说明抽取失败，本模块照实记 EXTRACTION_FAILED。
2. **原始内容与规范化结果分开保存**：raw_item 里存原始 HTML 的路径与 SHA-256，
   normalized 里只存清洗后的文本；运行结束后复核原始文件哈希未变。
3. **作者字段现有实现拿不到**：acquisition 只抽 title/published/paragraphs，
   没有 author 抽取。这里写 author="" + author_status=NOT_IMPLEMENTED，
   不用正则从 HTML 里随手抓一个 byline 来冒充能力。

字段来源：本模块**复用** acquisition.FetchOutcome / ArticleExtraction /
ExtractionGate / to_record / canonicalize_url，不另造一套抽取器。
"""

from __future__ import annotations

import hashlib
import pathlib
import re
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import evidence as ev                                # noqa: E402
import event_aggregate as ea                          # noqa: E402
import feed_registry as feeds                         # noqa: E402
import sport_scope as sport                           # noqa: E402
from tools.topic_verifier import acquisition as acq   # noqa: E402
from tools.topic_verifier.models import FetchStatus   # noqa: E402
from tools.phase01 import common                      # noqa: E402

FIXTURES = PKG / "fixtures"
MANIFEST = FIXTURES / "manifest.json"

# ---------------------------------------------------------------------------
# 0. 统一采集输入结构（字段来源必须声明）
# ---------------------------------------------------------------------------
INPUT_FIELDS = [
    ("source_id", "str", "feed_registry.FEEDS[].source_id", "既有"),
    ("source_name", "str", "feed_registry.FEEDS[].publisher", "既有"),
    ("source_domain", "str", "feed_registry.FEEDS[].domain", "既有"),
    ("source_type", "str", "由 source_scope + publisher 推导（official / wire / media / aggregator）", "新增（推导）"),
    ("source_scope", "str", "feed_registry.FEEDS[].source_scope", "既有"),
    ("original_url", "str", "RSS item link", "既有"),
    ("canonical_url", "str", "acquisition.canonicalize_url()", "既有"),
    ("title", "str", "RSS item title / 页面 <title>", "既有"),
    ("published_at", "str", "RSS pubDate / article:published_time", "既有"),
    ("fetched_at", "str", "FetchOutcome.fetched_at", "既有"),
    ("language", "str", "本模块 detect_language()", "新增（推导）"),
    ("raw_content", "bytes/str", "页面原文（本批为本地 fixture 文件）", "既有（FetchOutcome.body）"),
    ("fetch_status", "str", "FetchStatus 枚举", "既有"),
    ("content_hash", "str", "sha256(raw_content)", "新增（推导）"),
]

# 状态词表：先对齐现有定义，再补本线需要的，避免与 FetchStatus 冲突
STATUS_WORDS = [
    {"name": "FETCH_SUCCESS", "origin": "映射自 FetchStatus.ok", "collision": "无",
     "meaning": "传输层成功拿到内容"},
    {"name": "FETCH_FAILED", "origin": "映射自 FetchStatus.fetch_blocked / timeout / "
                                       "unsupported_format / PARSER_UNAVAILABLE", "collision": "无",
     "meaning": "传输层失败，原因保留原枚举值"},
    {"name": "EXTRACTION_SUCCESS", "origin": "新增（本线）", "collision": "无",
     "meaning": "抽出正文且通过三条质量门槛（>=500 字符 / >=3 段 / 可回指原文）"},
    {"name": "EXTRACTION_PARTIAL", "origin": "与 FetchStatus.extract_partial 同名不同义，"
                                             "本线只用于抽取结果，不改 FetchStatus", "collision": "同名",
     "meaning": "抽出了正文但未过质量门槛"},
    {"name": "EXTRACTION_FAILED", "origin": "新增（本线）", "collision": "无",
     "meaning": "没抽出正文，reason 保留 extraction.reason（no_container / pdf / ...）"},
    {"name": "QUALITY_REJECTED", "origin": "新增（本线）", "collision": "无",
     "meaning": "抽取成功但业务上不可用（过短 / 标题缺失 / 标题正文不一致）"},
    {"name": "DUPLICATE_CANDIDATE", "origin": "新增（本线）", "collision": "无",
     "meaning": "与批次内已有条目高度相似，疑似同一稿的重复发布"},
]

# 原因码表：与状态码分开，一个条目可以同时带多条原因
# 每条都声明来源与是否与既有定义撞名
REASON_CODES = [
    {"code": "EXTRACTION_FAILED", "origin": "本线", "collision": "无",
     "meaning": "没抽出正文，原因见 extraction.reason"},
    {"code": "GATE_BELOW_THRESHOLD", "origin": "本线，对应 acquisition.ExtractionGate", "collision": "无",
     "meaning": "抽出正文但未同时满足 >=500 字符 / >=3 段 / 首段 >=80 字符"},
    {"code": "BODY_TOO_SHORT", "origin": "本线，对应 MIN_ARTICLE_CHARS=300", "collision": "无",
     "meaning": "正文字符数低于状态门槛，业务上不足以支撑分析"},
    {"code": "TITLE_MISSING", "origin": "本线", "collision": "无", "meaning": "标题为空"},
    {"code": "PUBLISHED_MISSING", "origin": "本线", "collision": "无",
     "meaning": "抽取与 feed 两处都拿不到发布时间"},
    {"code": "DUPLICATE_PARAGRAPHS", "origin": "本线，对应 acquisition.duplicate_paragraph_ratio",
     "collision": "无", "meaning": "正文内部重复段落占比 >=0.5，疑似模板污染"},
    {"code": "TITLE_BODY_MISMATCH", "origin": "本线新增（X09 专项）", "collision": "无",
     "meaning": "标题抽出的实体在正文中零命中，标题与正文指向不同事件"},
    {"code": "DUPLICATE_CANDIDATE", "origin": "本线", "collision": "无",
     "meaning": "与批次内另一条高度相似（标题指纹相等或正文 Jaccard>=0.80）"},
]

LANGUAGE_HINT = {"en": re.compile(r"[A-Za-z]"), "zh": re.compile(r"[\u4e00-\u9fff]")}


# ---------------------------------------------------------------------------
# 1. 采集
# ---------------------------------------------------------------------------
def source_meta(domain: str, feed_url: str = "") -> dict:
    """从登记表取来源元数据。未登记就如实标 unregistered，不编造。"""
    entry = None
    if feed_url:
        entry = feeds.entry_for(feed_url)
    if entry is None:
        for f in feeds.FEEDS:
            if f.get("domain") == domain:
                entry = f
                break
    if entry is None:
        return {"source_id": "", "source_name": "", "source_domain": domain,
                "source_scope": feeds.UNKNOWN_SCOPE, "registered": False,
                "source_type": "unregistered"}
    scope = entry.get("source_scope")
    if entry.get("verification_status") == "OFFICIAL" or domain in ev.OFFICIAL_DOMAINS:
        stype = "official"
    elif domain in ev.AGGREGATOR_DOMAINS:
        stype = "aggregator"
    elif domain in ev.WIRE_DOMAINS:
        stype = "wire"
    else:
        stype = "media"
    return {
        "source_id": entry.get("source_id"),
        "source_name": entry.get("publisher"),
        "source_domain": entry.get("domain"),
        "source_scope": scope,
        "registered": True,
        "source_type": stype,
    }


def ingest(spec: dict) -> dict:
    """把一个 fixture 变成 RawItem。原始内容原样保存，并记录哈希。"""
    path = PKG / spec["path"]
    raw_bytes = path.read_bytes()
    meta = source_meta(spec["domain"])
    canonical = acq.canonicalize_url(spec["url"]) or spec["url"]
    return {
        "raw_item_id": common.stable_id("raw", spec["fixture_id"], canonical),
        "fixture_id": spec["fixture_id"],
        "kind": spec.get("kind", "news"),
        "category": spec.get("category", ""),
        "source_id": meta["source_id"],
        "source_name": meta["source_name"] or spec.get("publisher", ""),
        "source_domain": meta["source_domain"],
        "source_type": meta["source_type"],
        "source_scope": meta["source_scope"],
        "source_registered": meta["registered"],
        "original_url": spec["url"],
        "canonical_url": canonical,
        "title": spec.get("title", ""),
        "published_at": spec.get("published_at"),
        "fetched_at": common.FROZEN_NOW,
        "language": "",
        "raw_path": spec["path"],
        "raw_bytes": len(raw_bytes),
        "content_hash": common.sha256_bytes(raw_bytes),
        "fetch_status": FetchStatus.OK.value,
        "mime": spec.get("mime", "text/html"),
    }


# ---------------------------------------------------------------------------
# 2. 抽取（调用真实函数）
# ---------------------------------------------------------------------------
def extract(raw: dict) -> dict:
    """调用 acquisition.extract_article + evaluate_extraction，不自己解析 HTML。"""
    body = (PKG / raw["raw_path"]).read_bytes()
    outcome = acq.FetchOutcome(
        url=raw["original_url"],
        final_url=raw["original_url"],
        status=FetchStatus.OK,
        http_status=200,
        content_type=raw["mime"] + "; charset=utf-8",
        mime=raw["mime"],
        charset="utf-8",
        body=body,
        body_sha256=hashlib.sha256(body).hexdigest(),
        content_length=len(body),
        truncated=False,
        detected_format=("pdf" if raw["mime"] == "application/pdf" else "html"),
        fetched_at=raw["fetched_at"],
    )
    art = acq.extract_article(outcome)
    gate = acq.evaluate_extraction(outcome, extraction=art)

    paragraphs = list(art.paragraphs)
    dup_ratio = _duplicate_ratio(paragraphs)
    distinct = _distinct(paragraphs)

    if not paragraphs:
        status = "EXTRACTION_FAILED"
    elif gate.passed:
        status = "EXTRACTION_SUCCESS"
    else:
        status = "EXTRACTION_PARTIAL"

    return {
        "extraction_status": status,
        "reason": art.reason,
        "title": art.title,
        "published_at": art.published,
        "author": "",
        "author_status": "NOT_IMPLEMENTED",
        "author_note": "acquisition.extract_article 不抽作者；本批不新增正则抓 byline，"
                       "避免把页脚/署名区噪声当成作者",
        "paragraphs": paragraphs,
        "paragraph_count": art.paragraph_count,
        "char_count": art.char_count,
        "duplicate_paragraph_ratio": round(dup_ratio, 3),
        "distinct_char_count": sum(len(p) for p in distinct),
        "container_tag": art.container_tag,
        "container_score": round(float(art.container_score or 0), 3),
        "overflow": art.overflow,
        "gate": {
            "char_count": gate.char_count,
            "paragraph_count": gate.paragraph_count,
            "meets_chars": gate.meets_chars,
            "meets_paragraphs": gate.meets_paragraphs,
            "meets_span": gate.meets_span,
            "passed": gate.passed,
            "describe": gate.describe(),
        },
    }


def _duplicate_ratio(paragraphs: list[str]) -> float:
    if not paragraphs:
        return 0.0
    seen, dup = set(), 0
    for p in paragraphs:
        key = re.sub(r"\s+", " ", p.strip().lower())
        if key in seen:
            dup += 1
        seen.add(key)
    return dup / len(paragraphs)


def _distinct(paragraphs: list[str]) -> list[str]:
    seen, out = set(), []
    for p in paragraphs:
        key = re.sub(r"\s+", " ", p.strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


# ---------------------------------------------------------------------------
# 3. 规范化（原始内容不动）
# ---------------------------------------------------------------------------
_WS = re.compile(r"\s+")


def detect_language(text: str) -> str:
    sample = (text or "")[:600]
    if not sample:
        return "und"
    zh = len(LANGUAGE_HINT["zh"].findall(sample))
    en = len(LANGUAGE_HINT["en"].findall(sample))
    if zh and zh * 4 >= en:
        return "zh"
    if en:
        return "en"
    return "und"


def normalize(raw: dict, ext: dict) -> dict:
    """标题 / URL / 时间 / 语言 / 正文清洗 / 实体候选。**不覆盖 raw_item**。"""
    clean_text = "\n\n".join(_WS.sub(" ", p).strip() for p in _distinct(ext["paragraphs"]))
    published = ext["published_at"] or raw.get("published_at")
    pub_norm, tz = _normalize_time(published)
    title = _WS.sub(" ", (ext["title"] or raw["title"] or "")).strip()
    title = re.sub(r"\s+-\s+[^-]{2,40}$", "", title) if title.count(" - ") else title

    entities = {
        "persons": sorted(ev.person_names(title)),
        "clubs": sorted(ea._clubs(title)),
        "subjects": sorted(ev.event_subjects(title)),
        "event_type": ev.primary_event_type(title),
        "content_type": ea.ct.classify(title, "")["content_type"],
        "sport": sport.classify_sport(title, clean_text[:300],
                                      raw["original_url"]).category,
    }
    tokens = _tokens(clean_text or title)
    result = {
        "title_normalized": title,
        "canonical_url": raw["canonical_url"],
        "published_at": pub_norm,
        "published_tz": tz,
        "published_source": "extraction" if ext["published_at"] else "feed",
        "language": detect_language(clean_text or title),
        "clean_text": clean_text,
        "word_count": len(clean_text.split()),
        "content_hash": hashlib.sha256(clean_text.encode("utf-8")).hexdigest(),
        "title_key": re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", title.lower()),
        "dedupe_tokens": sorted(tokens)[:200],
        "entities": entities,
        "duplicate_paragraph_ratio": ext["duplicate_paragraph_ratio"],
        "raw_preserved": True,
    }
    result["title_body"] = title_body_consistency(result)
    return result


def _normalize_time(value):
    dt = common.parse_iso(value)
    if dt is None:
        return None, ""
    offset = dt.utcoffset()
    tz = "UTC" if offset is not None and offset.total_seconds() == 0 else str(offset)
    return common.iso(dt), tz


def _tokens(text: str) -> set:
    stop = {"the", "and", "for", "with", "from", "that", "this", "have", "has", "was",
            "were", "will", "after", "before", "into", "over", "than", "they", "their"}
    words = re.findall(r"[a-z]{3,}", (text or "").lower())
    return {w for w in words if w not in stop}


# ---------------------------------------------------------------------------
# 4. 质量判定
# ---------------------------------------------------------------------------
def judge(raw: dict, ext: dict, norm: dict) -> dict:
    """质量与重复判定。**失败不会静默消失**：每条都带 reason_codes。"""
    codes = []
    if ext["extraction_status"] == "EXTRACTION_FAILED":
        codes.append("EXTRACTION_FAILED")
    elif ext["extraction_status"] == "EXTRACTION_PARTIAL":
        codes.append("GATE_BELOW_THRESHOLD")
    if not norm["title_normalized"]:
        codes.append("TITLE_MISSING")
    if not norm["published_at"]:
        codes.append("PUBLISHED_MISSING")
    if norm["duplicate_paragraph_ratio"] >= 0.5:
        codes.append("DUPLICATE_PARAGRAPHS")
    if ext["extraction_status"] != "EXTRACTION_FAILED" and not ext["gate"]["meets_chars"]:
        codes.append("BODY_TOO_SHORT")
    tb = norm.get("title_body") or title_body_consistency(norm)
    if tb["verdict"] == "MISMATCH":
        codes.append("TITLE_BODY_MISMATCH")

    status = "EXTRACTION_SUCCESS" if ext["extraction_status"] == "EXTRACTION_SUCCESS" else \
        ("EXTRACTION_FAILED" if ext["extraction_status"] == "EXTRACTION_FAILED"
         else "EXTRACTION_PARTIAL")
    if codes and status == "EXTRACTION_SUCCESS" and (
            "TITLE_MISSING" in codes or "BODY_TOO_SHORT" in codes
            or "TITLE_BODY_MISMATCH" in codes):
        status = "QUALITY_REJECTED"
    return {"status": status, "reason_codes": codes}


def find_duplicates(rows: list[dict]) -> list[dict]:
    """批次内重复候选：标题指纹相同，或正文 token Jaccard >= 0.80。"""
    out = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            na, nb = a["normalized"], b["normalized"]
            why = ""
            if na["title_key"] and na["title_key"] == nb["title_key"]:
                why = "TITLE_KEY_EQUAL"
            else:
                sim = _jaccard(set(na["dedupe_tokens"]), set(nb["dedupe_tokens"]))
                if sim >= 0.80:
                    why = f"BODY_JACCARD={sim:.2f}"
            if why:
                out.append({"a": a["raw_item"]["fixture_id"],
                            "b": b["raw_item"]["fixture_id"], "why": why})
    return out


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ---------------------------------------------------------------------------
# 3.5 标题与正文一致性（X09 专项）
# ---------------------------------------------------------------------------
def _title_entities(title: str) -> list[str]:
    """标题里能被既有抽器识别的实体：人物 / 俱乐部 / 事件主体。"""
    out = set()
    for x in ev.person_names(title):
        out.add(x.lower())
    for x in ea._clubs(title):
        out.add(x.lower())
    for x in ev.event_subjects(title):
        out.add(x.lower())
    return sorted(out)


def title_body_consistency(norm: dict) -> dict:
    """标题实体在正文中的落地检查。

    判据（集合判据，不是阈值判据）
    ------------------------------
    标题抽出的实体在正文**全文零命中** → MISMATCH。
    反过来只要有一个实体落地就算 CONSISTENT（正文可能只是后来换了主语叙述，
    这在连载/战报里很常见，不能因为少提一个名字就判不一致）。

    为什么不用 title-token recall 阈值
    ----------------------------------
    实测 34 条 fixture：正常报道 N13 的 title-token recall = 0.29，
    而 X09（标题正文不匹配）只有 0.20。两者区间重叠，任何单一阈值
    都会在「检出 X09」和「不误杀 N13」之间二选一。所以 recall 只作为
    诊断字段输出，**不参与判定**。

    覆盖限制（必须如实声明）
    ------------------------
    标题里没有可识别实体时（例如 「Club statement: ...」「Club reports ...」
    这类匿名官方通稿），本检查不适用，返回 applicable=False、verdict=NOT_APPLICABLE。
    NOT_APPLICABLE **不等于通过**，只是没能力判。
    """
    title = norm.get("title_normalized") or ""
    body = norm.get("clean_text") or ""
    ents = _title_entities(title)
    low = body.lower()
    in_body = [e for e in ents if e in low]
    missing = [e for e in ents if e not in low]
    ttok = _tokens(title)
    recall = (len(ttok & _tokens(body)) / len(ttok)) if ttok else 0.0

    if not ents:
        verdict, applicable = "NOT_APPLICABLE", False
    elif not in_body:
        verdict, applicable = "MISMATCH", True
    else:
        verdict, applicable = "CONSISTENT", True

    return {
        "applicable": applicable,
        "verdict": verdict,
        "rule": "TITLE_ENTITY_ZERO_HIT",
        "title_entities": ents,
        "entities_in_body": in_body,
        "missing_entities": missing,
        "title_token_recall": round(recall, 4),
        "token_recall_used_for_verdict": False,
    }


# ---------------------------------------------------------------------------
# 5. 运行
# ---------------------------------------------------------------------------
def run() -> dict:
    common.ensure_dirs()
    manifest = common.read_json(MANIFEST)
    rows = []
    for spec in manifest["news"] + manifest["anomaly"]:
        raw = ingest(spec)
        ext = extract(raw)
        norm = normalize(raw, ext)
        q = judge(raw, ext, norm)
        rows.append({
            "raw_item": raw,
            "extraction": ext,
            "normalized": norm,
            "quality": q,
            "fixture_expect": spec.get("expect", ""),
        })

    dups = find_duplicates(rows)
    dup_ids = {d["b"] for d in dups}
    for r in rows:
        if r["raw_item"]["fixture_id"] in dup_ids:
            r["quality"]["reason_codes"].append("DUPLICATE_CANDIDATE")

    # 原始内容完整性复核
    integrity = []
    for r in rows:
        p = PKG / r["raw_item"]["raw_path"]
        integrity.append({
            "fixture_id": r["raw_item"]["fixture_id"],
            "sha256_at_ingest": r["raw_item"]["content_hash"],
            "sha256_after_run": common.sha256_bytes(p.read_bytes()),
        })
    for x in integrity:
        x["unchanged"] = x["sha256_at_ingest"] == x["sha256_after_run"]

    status_counts, code_counts = {}, {}
    for r in rows:
        s = r["quality"]["status"]
        status_counts[s] = status_counts.get(s, 0) + 1
        for c in r["quality"]["reason_codes"]:
            code_counts[c] = code_counts.get(c, 0) + 1

    # 标题正文一致性：适用 / 一致 / 不一致 / 不适用 四态分开统计
    tb = {"applicable": 0, "CONSISTENT": 0, "MISMATCH": 0, "NOT_APPLICABLE": 0}
    for r in rows:
        c = r["normalized"]["title_body"]
        tb["CONSISTENT" if c["verdict"] == "CONSISTENT" else
           "MISMATCH" if c["verdict"] == "MISMATCH" else "NOT_APPLICABLE"] += 1
        if c["applicable"]:
            tb["applicable"] += 1

    payload = {
        "line": "B",
        "task": "FIO-PHASE-01-B 采集与正文生产链路",
        "generated_at": common.FROZEN_NOW,
        "input_fields": [{"field": a, "type": b, "reuse": c, "origin": d}
                         for a, b, c, d in INPUT_FIELDS],
        "status_vocabulary": STATUS_WORDS,
        "reason_code_vocabulary": REASON_CODES,
        "counts": {
            "items": len(rows),
            "news": sum(1 for r in rows if r["raw_item"]["kind"] == "news"),
            "anomaly": sum(1 for r in rows if r["raw_item"]["kind"] != "news"),
            "status": status_counts,
            "reason_codes": code_counts,
            "duplicates": len(dups),
            "raw_unchanged": sum(1 for x in integrity if x["unchanged"]),
            "title_body": tb,
        },
        "items": rows,
        "duplicates": dups,
        "integrity": integrity,
    }
    common.write_json(common.EVIDENCE / "B_acquisition.json", payload)
    return payload


def main(argv=None) -> int:
    data = run()
    c = data["counts"]
    print(f"[B] 输入 {c['items']} 条（news {c['news']} / anomaly {c['anomaly']}）")
    for k, v in sorted(c["status"].items()):
        print(f"    状态 {k:<18} {v}")
    print(f"[B] 原因码：" + " ".join(f"{k}={v}" for k, v in sorted(c["reason_codes"].items())))
    tbc = c["title_body"]
    print(f"[B] 标题正文一致性：适用 {tbc['applicable']}（一致 {tbc['CONSISTENT']} / "
          f"不一致 {tbc['MISMATCH']}）不适用 {tbc['NOT_APPLICABLE']}")
    print(f"[B] 批次内重复候选 {c['duplicates']} 对；原始内容未被覆盖 {c['raw_unchanged']}/{c['items']}")
    print(f"[B] 作者字段：NOT_IMPLEMENTED（acquisition 无 author 抽取）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
