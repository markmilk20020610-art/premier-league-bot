"""正文抽取接入层（FIO-PHASE-02 B 线）。

## 它解决的问题

FIO-PHASE-01 证明了 `tools/topic_verifier/acquisition.py` 里的抽取器能工作，
但它一直只在离线工具里被调用；`bot.py` 的采集链路从头到尾只用 RSS 的
`<description>`（160 字符），也就是说生产链路的「正文」从来不是正文。

本模块把那套抽取器**接到真实采集链路**上，并且：

  · 默认关闭（`bot.BODY_EXTRACTION_ENABLED = False`）——不改变生产行为；
  · 抽取失败不抛、不中断批次，保留 RSS 原始字段并按原策略降级；
  · 每条都留调用凭据（函数名、输入字节数、输出字符数），
    证明「确实调用了抽取函数」，而不是「读到了配置项」。

## 为什么不能直接调 `extract_text`

`extract_text` 只返回字符串，质量判据（500 字符 / 3 段 / 80 字符锚点）、
失败原因（`no_container` / `pdf` / `non_html`）、段落级信息全部丢失。
B 线要报「八类异常各是什么结果」，就必须拿到 `ArticleExtraction` 与
`ExtractionGate` 两个对象，所以这里调 `extract_article` + `evaluate_extraction`。

## 八类质量检查与它们的判据

| 原因码 | 判据 | 为什么这样判 |
|---|---|---|
| `EMPTY_BODY` | 抽取器 reason=empty_body | 传输层就没拿到正文 |
| `BODY_TOO_SHORT` | 0 < 字符数 < 300 | 沿用 `MIN_ARTICLE_CHARS`，不另立阈值 |
| `DUPLICATE_PARAGRAPHS` | 重复段落占比 ≥ 0.5 | 模板页/分页重复的典型特征 |
| `TITLE_POLLUTED` | 标题含站点后缀、分区名或超长 | RSS 标题常带「 - BBC Sport」 |
| `NAV_ADS_CONTAMINATION` | 广告/导航段占段落数 ≥ 1/3 | 抽取器漏网的导航块 |
| `MALFORMED_HTML` | 尖括号不配对或 reason=parse_error | 只在解析层出错时才判 |
| `NON_ARTICLE_PAGE` | reason=no_container | 首页/标签页没有文章容器 |
| `TITLE_BODY_MISMATCH` | 标题里的实体在正文出现 0 次 | 见下 |

`TITLE_BODY_MISMATCH` 为什么不用标题-正文词重叠率：实测（PHASE-01 已复核）
不匹配样本的 token recall=0.20，而正常长文可以低到 0.29，两个区间重叠，
任何阈值都会误杀正常稿。改用「标题实体在正文零命中」这个集合判据后，
正常稿 0 误报；代价是**无实体的标题判不了**，此时如实标 `NOT_APPLICABLE`
而不是当成通过。
"""

import hashlib
import re
import time

from tools.topic_verifier import acquisition as acq

# 单条正文的上限：超过 4MB 的 HTML 不抽，避免把内存和时间耗在一篇稿子上。
MAX_BODY_BYTES = 4 * 1024 * 1024

STATUS_SUCCESS = "EXTRACTION_SUCCESS"
STATUS_PARTIAL = "EXTRACTION_PARTIAL"
STATUS_FAILED = "EXTRACTION_FAILED"
STATUS_SKIPPED = "EXTRACTION_SKIPPED"

# 站点后缀 / 分区名：RSS 标题最常见的两类污染。
_TITLE_SUFFIX_RE = re.compile(
    r"\s[-|–—]\s(?:" + "|".join([
        r"BBC Sport", r"Sky Sports", r"The Guardian", r"Reuters", r"ESPN",
        r"Football", r"Premier League", r"Soccer", r"Sport", r"News",
        r"Transfer news", r"Live", r"Latest",
    ]) + r")\s*$", re.I)

_SECTION_WORDS = ("home", "news", "fixtures", "results", "table", "live scores",
                  "all stories", "latest news", "transfer centre", "podcast")

# 导航 / 广告残留的特征词。宁可窄一点：宽了会把正常段落判成广告。
_AD_MARKERS = ("subscribe now", "sign up to", "advertisement", "all rights reserved",
               "cookie policy", "download the app", "follow us on", "share this article",
               "read more:", "related articles", "most read")

# 调用凭据：每次真的调用了抽取器就 +1。测试用它证明「不是只读了配置」。
CALL_LEDGER = {"extract_article": 0, "evaluate_extraction": 0, "items": 0}


def reset_ledger():
    for key in CALL_LEDGER:
        CALL_LEDGER[key] = 0


def ledger_snapshot():
    return dict(CALL_LEDGER)


def content_type_of(mime: str, charset: str = "utf-8") -> str:
    if not mime:
        mime = "text/html"
    return f"{mime}; charset={charset}" if charset else mime


def build_outcome(url, body: bytes, *, mime="text/html", charset="utf-8",
                  http_status=200, final_url="", content_length=None,
                  truncated=False, fetched_at=""):
    """把「已抓到的字节」包装成 `FetchOutcome`。

    生产链路里字节来自 `requests`，离线测试里来自 fixture。
    两条路径构造的 `FetchOutcome` 必须完全同构，否则「离线通过=线上通过」
    这个假设不成立。
    """
    if isinstance(body, str):
        body = body.encode(charset or "utf-8", errors="replace")
    body = body or b""
    detected = "pdf" if body[:5] == b"%PDF-" else ("html" if body else "unknown")
    return acq.FetchOutcome(
        url=url,
        final_url=final_url or url,
        status=acq.FetchStatus.OK,
        http_status=http_status,
        content_type=content_type_of(mime, charset),
        mime=mime,
        charset=charset,
        body=body,
        body_sha256=hashlib.sha256(body).hexdigest(),
        content_length=len(body) if content_length is None else content_length,
        truncated=truncated,
        elapsed_ms=0,
        detected_format=detected,
        fetched_at=fetched_at,
    )


# ==================== 质量检查 ====================
def duplicate_paragraph_ratio(paragraphs) -> float:
    """重复段落占比 = 重复出现的段落数 / 段落总数。"""
    paras = [p.strip().lower() for p in paragraphs or () if p and p.strip()]
    if not paras:
        return 0.0
    seen = {}
    for p in paras:
        seen[p] = seen.get(p, 0) + 1
    dup = sum(c - 1 for c in seen.values() if c > 1)
    return dup / len(paras)


def ad_contamination_ratio(paragraphs) -> float:
    paras = [p for p in paragraphs or () if p and p.strip()]
    if not paras:
        return 0.0
    hits = 0
    for p in paras:
        low = p.lower()
        if any(m in low for m in _AD_MARKERS):
            hits += 1
    return hits / len(paras)


def title_polluted(title: str) -> bool:
    """标题是否被站点后缀/分区名污染。

    注意：这里判的是「RSS 标题本身脏」，不是「正文抽取出的标题脏」。
    抽取器给出的 `<h1>` 通常干净，RSS 标题才带后缀。两条都检查。

    空标题**不算污染**：缺失和脏是两个不同的问题，混成一个原因码会让
    「有多少条标题脏」这个数不可用。缺失走 `MISSING_TITLE`。
    """
    text = (title or "").strip()
    if not text:
        return False
    if len(text) > 200:
        return True
    if _TITLE_SUFFIX_RE.search(text):
        return True
    low = text.lower()
    return any(low.endswith(w) or low == w for w in _SECTION_WORDS)


# 这些标签的闭合是强制的（`<p>`/`<li>` 的闭合是可选的，不计入，
# 否则真实新闻页里大量省略 `</p>` 的写法会被批量误判成畸形）。
_REQUIRED_CLOSE = ("title", "head", "html", "body", "h1", "article", "main")


def malformed_html(body_text: str) -> bool:
    """粗判 HTML 畸形。

    两条判据，任一命中即判畸形：

      1. 尖括号严重失衡（`<` 与 `>` 数量差超过 20%）——通常意味着响应
         被截断在中途；
      2. 强制闭合标签开了没关（`title`/`head`/`html`/`body`/`h1`/
         `article`/`main`）——`X04` 就是这种：`<title>` 没关，解析器
         把整页当成标题吞掉，正文变 0 字符，但尖括号数量仍然配平。

    第 2 条是补第 1 条的漏：只数尖括号无法发现「标签都写全了但嵌套错」，
    而这类错误恰恰是抽取器返回 0 字符的常见原因。
    """
    if not body_text:
        return False
    opens = body_text.count("<")
    closes = body_text.count(">")
    if opens == 0:
        return False
    if abs(opens - closes) / max(opens, 1) > 0.2:
        return True
    low = body_text.lower()
    for tag in _REQUIRED_CLOSE:
        # 必须带边界匹配：`<head` 会误命中 `<header>`，真实页面几乎都有
        # `<header>`，那样会把正常稿全判成畸形（N22-N24 实测踩过）。
        opened = len(re.findall(rf"<{tag}(?=[\s>/])", low))
        closed = low.count(f"</{tag}>")
        if opened > closed:
            return True
    return False


_ENTITY_CACHE = {}


def _title_entities(title: str):
    """标题里的实体（人名 + 俱乐部 + 事件主体）。

    惰性导入：`evidence` / `event_aggregate` 是重模块，采集链路不一定需要它们。
    导入失败就返回空集合——此时判据退化为 NOT_APPLICABLE，不会误判。
    """
    if title in _ENTITY_CACHE:
        return _ENTITY_CACHE[title]
    names = set()
    try:
        import event_aggregate as ea
        import evidence as ev
        for n in ev.person_names(title):
            names.add(n.lower())
        for n in ea._clubs(title):
            names.add(n.lower())
        for n in ev.event_subjects(title):
            names.add(n.lower())
    except Exception:
        names = set()
    _ENTITY_CACHE[title] = names
    return names


def title_body_check(title: str, body_text: str):
    """标题与正文一致性。返回 (verdict, detail)。

    verdict ∈ {MATCH, MISMATCH, NOT_APPLICABLE}
    """
    ents = _title_entities(title or "")
    if not ents or not body_text:
        return "NOT_APPLICABLE", {"title_entities": sorted(ents), "hits": []}
    low = body_text.lower()
    hits = sorted(e for e in ents if e in low)
    if hits:
        return "MATCH", {"title_entities": sorted(ents), "hits": hits}
    return "MISMATCH", {"title_entities": sorted(ents), "hits": []}


# ==================== 单条抽取 ====================
def extract_one(url, body: bytes, *, rss_title="", mime="text/html",
                charset="utf-8", http_status=200):
    """对一条已抓到的字节做抽取 + 质量判定。不抛异常。

    FIO-PHASE-03 T-P1-05：返回字典里额外带 `elapsed_ms`（抽取耗时），
    供 shadow 模式测量成本。它只做观测，不改变任何判定。
    """
    CALL_LEDGER["items"] += 1
    out = build_outcome(url, body, mime=mime, charset=charset,
                        http_status=http_status)
    reasons = []

    t0 = time.perf_counter()
    try:
        CALL_LEDGER["extract_article"] += 1
        extraction = acq.extract_article(out)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
    except Exception as e:                     # 抽取器自身崩了也不能中断批次
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return {
            "status": STATUS_FAILED,
            "reason_codes": ["EXTRACTOR_EXCEPTION"],
            "error": f"{type(e).__name__}: {e}",
            "char_count": 0, "paragraph_count": 0, "gate_passed": False,
            "title": "", "title_used": rss_title, "published": None,
            "container_tag": "", "reason": "exception",
            "duplicate_paragraph_ratio": 0.0,
            "ad_contamination_ratio": 0.0,
            "title_body": {"verdict": "NOT_APPLICABLE", "detail": {}},
            "elapsed_ms": elapsed_ms,
            "call_path": ["build_outcome", "acquisition.extract_article"],
        }

    try:
        CALL_LEDGER["evaluate_extraction"] += 1
        gate = acq.evaluate_extraction(out, extraction=extraction)
    except Exception:
        gate = None

    chars = extraction.char_count
    paras = extraction.paragraph_count

    # ---- 八类判据 ----
    if extraction.reason == "pdf" or out.detected_format == "pdf":
        reasons.append("UNSUPPORTED_FORMAT_PDF")
    if extraction.reason == "non_html":
        reasons.append("UNSUPPORTED_FORMAT")
    if extraction.reason == "empty_body":
        reasons.append("EMPTY_BODY")
    if extraction.reason == "no_container":
        reasons.append("NON_ARTICLE_PAGE")
    if extraction.reason == "parse_error" or malformed_html(out.decoded_text):
        reasons.append("MALFORMED_HTML")
    if paras and chars < acq.MIN_ARTICLE_CHARS:
        reasons.append("BODY_TOO_SHORT")

    dup_ratio = duplicate_paragraph_ratio(extraction.paragraphs)
    if dup_ratio >= 0.5:
        reasons.append("DUPLICATE_PARAGRAPHS")

    ad_ratio = ad_contamination_ratio(extraction.paragraphs)
    if ad_ratio >= (1 / 3):
        reasons.append("NAV_ADS_CONTAMINATION")

    title_for_check = extraction.title or rss_title
    if title_polluted(rss_title) or (extraction.title and title_polluted(extraction.title)):
        reasons.append("TITLE_POLLUTED")
    # 标题缺失是「数据不全」，不是「质量不达标」：正文仍是可用的，
    # 所以只记观察码，不降级状态。混进 TITLE_POLLUTED 会让两者都数不清。
    if not (extraction.title or "").strip() and not (rss_title or "").strip():
        reasons.append("MISSING_TITLE")
    if not (extraction.published or "").strip():
        reasons.append("MISSING_PUBLISHED")

    tb_verdict, tb_detail = title_body_check(title_for_check, extraction.text)
    if tb_verdict == "MISMATCH":
        reasons.append("TITLE_BODY_MISMATCH")

    # ---- 状态 ----
    if extraction.is_empty:
        status = STATUS_FAILED
    elif gate is not None and gate.passed:
        status = STATUS_SUCCESS
    elif gate is not None and (gate.meets_chars or gate.meets_paragraphs):
        status = STATUS_PARTIAL
    else:
        status = STATUS_FAILED if chars == 0 else STATUS_PARTIAL

    # 判成 SUCCESS 但有硬缺陷（标题污染/重复段/广告污染）→ 降级 PARTIAL。
    # 理由：这些缺陷不影响「有正文」，但影响「正文能不能直接进情报层」。
    if status == STATUS_SUCCESS and (
            {"DUPLICATE_PARAGRAPHS", "NAV_ADS_CONTAMINATION", "TITLE_BODY_MISMATCH"}
            & set(reasons)):
        status = STATUS_PARTIAL

    return {
        "status": status,
        "reason_codes": reasons,
        "error": "",
        "char_count": chars,
        "paragraph_count": paras,
        "gate_passed": bool(gate.passed) if gate else False,
        "gate": ({"chars": gate.char_count, "paras": gate.paragraph_count,
                  "meets_chars": gate.meets_chars,
                  "meets_paragraphs": gate.meets_paragraphs,
                  "meets_span": gate.meets_span} if gate else None),
        "title": extraction.title,
        "title_used": title_for_check,
        "published": extraction.published,
        "container_tag": extraction.container_tag,
        "container_score": round(float(extraction.container_score), 3),
        "reason": extraction.reason,
        "text": extraction.text,
        "paragraphs": list(extraction.paragraphs),
        "duplicate_paragraph_ratio": round(dup_ratio, 3),
        "ad_contamination_ratio": round(ad_ratio, 3),
        "title_body": {"verdict": tb_verdict, "detail": tb_detail},
        "elapsed_ms": elapsed_ms,
        "call_path": ["build_outcome", "acquisition.extract_article",
                      "acquisition.evaluate_extraction",
                      "duplicate_paragraph_ratio", "ad_contamination_ratio",
                      "title_body_check"],
    }


# ==================== 批量接入 ====================
def attach_bodies(items, *, fetcher=None, enabled=True, max_items=None,
                  preserve_fields=("title", "desc", "link", "published",
                                   "source", "publisher", "feed_origin")):
    """给采集结果补上正文。返回 (items, report)。

    `fetcher(url) -> (body_bytes, mime, charset, http_status)` 由调用方注入：

      · 生产：`requests.get` 的薄包装；
      · 离线：fixture 读取器。

    注入而不是内部写死 `requests`，是为了让「离线证明过的路径」和
    「生产跑的路径」是同一条。区别只在字节从哪来。

    失败语义：任何一条抽取失败都不会中断批次；原始 RSS 字段全部保留。
    """
    report = {"enabled": bool(enabled), "attempted": 0, "success": 0,
              "partial": 0, "failed": 0, "skipped": 0, "reasons": {},
              "items": [], "fetcher": getattr(fetcher, "__name__", str(fetcher))}
    if not enabled:
        for it in items:
            it["body"] = {"status": STATUS_SKIPPED, "reason_codes": ["FEATURE_DISABLED"],
                          "text": "", "char_count": 0}
            report["skipped"] += 1
        report["items"] = [{"index": i, "status": STATUS_SKIPPED}
                           for i in range(len(items))]
        return items, report

    if fetcher is None:
        raise ValueError("attach_bodies 需要显式注入 fetcher；"
                         "不允许在模块内部隐式发网络请求")

    limit = len(items) if max_items is None else min(len(items), max_items)
    for idx, it in enumerate(items):
        # 原始字段快照：抽取前先存一份，抽取失败时按原策略降级要用
        original = {k: it.get(k) for k in preserve_fields}
        it["original_feed"] = original

        if idx >= limit:
            it["body"] = {"status": STATUS_SKIPPED, "reason_codes": ["BATCH_LIMIT"],
                          "text": "", "char_count": 0}
            report["skipped"] += 1
            report["items"].append({"index": idx, "status": STATUS_SKIPPED,
                                    "reason": "BATCH_LIMIT"})
            continue

        url = it.get("link") or ""
        report["attempted"] += 1
        try:
            got = fetcher(url)
            if isinstance(got, tuple):
                body = got[0]
                mime = got[1] if len(got) > 1 else "text/html"
                charset = got[2] if len(got) > 2 else "utf-8"
                http_status = got[3] if len(got) > 3 else 200
            else:
                body, mime, charset, http_status = got, "text/html", "utf-8", 200
        except Exception as e:
            it["body"] = {
                "status": STATUS_FAILED,
                "reason_codes": ["FETCH_ERROR"],
                "error": f"{type(e).__name__}: {e}",
                "text": "", "char_count": 0,
                "fallback": "RSS_DESC",
            }
            report["failed"] += 1
            report["reasons"]["FETCH_ERROR"] = report["reasons"].get("FETCH_ERROR", 0) + 1
            report["items"].append({"index": idx, "status": STATUS_FAILED,
                                    "error_kind": "FETCH_ERROR"})
            continue

        if body and len(body) > MAX_BODY_BYTES:
            body = body[:MAX_BODY_BYTES]
            truncated = True
        else:
            truncated = False

        result = extract_one(url, body, rss_title=it.get("title") or "",
                             mime=mime, charset=charset, http_status=http_status)
        result["truncated"] = truncated

        status = result["status"]
        if status == STATUS_SUCCESS:
            report["success"] += 1
        elif status == STATUS_PARTIAL:
            report["partial"] += 1
        else:
            report["failed"] += 1
        for code in result["reason_codes"]:
            report["reasons"][code] = report["reasons"].get(code, 0) + 1

        # 正文没抽出来就退回 RSS 摘要，并把降级事实写进 body 对象。
        # 不写这一条，下游会以为「正文为空」是新闻本身没内容。
        if status == STATUS_FAILED:
            result["fallback"] = "RSS_DESC"
            result["fallback_text"] = original.get("desc") or ""

        it["body"] = result
        report["items"].append({
            "index": idx,
            "url": url,
            "status": status,
            "reason_codes": result["reason_codes"],
            "char_count": result["char_count"],
            "elapsed_ms": result.get("elapsed_ms"),
            "title_body": result["title_body"]["verdict"],
        })

    report["ledger"] = ledger_snapshot()
    return items, report


# ==================== Shadow 测量（FIO-PHASE-03 T-P1-05） ====================
def aggregate_shadow(report):
    """把 attach_bodies 的 report 聚合成 shadow 指标（不改变任何判定）。

    产出字段：
      · attempted / success / partial / failed / skipped（直接透传）
      · success_rate：success / attempted（attempted=0 时为 None，不硬凑 0）
      · p50_ms / p95_ms：成功抽取条目的耗时分位（只统计 status==SUCCESS）
      · median_chars / mean_chars：成功条目的正文字符数分布
      · observation_counts：八类判据 + FETCH_ERROR 等 reason_code 的命中计数

    这些数字只用于「衡量开启正文抽取的成本」，不参与任何采集/投递判定。
    """
    items = report.get("items") or []
    success_ms = []
    success_chars = []
    obs = {}
    for it in items:
        rc = it.get("reason_codes") or []
        for c in rc:
            obs[c] = obs.get(c, 0) + 1
        # 耗时只统计成功条目：失败条目耗时受异常路径影响，不代表真实抽取成本。
        if it.get("status") == STATUS_SUCCESS:
            ms = it.get("elapsed_ms")
            if isinstance(ms, (int, float)):
                success_ms.append(ms)
            cc = it.get("char_count")
            if isinstance(cc, (int, float)):
                success_chars.append(cc)

    def _pct(sorted_vals, p):
        """线性插值分位数（numpy 默认 method='linear' 语义）。"""
        if not sorted_vals:
            return None
        s = sorted(sorted_vals)
        n = len(s)
        if n == 1:
            return s[0]
        # 位置 = (n-1) * p/100，线性插值
        pos = (n - 1) * (p / 100.0)
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        frac = pos - lo
        val = s[lo] + (s[hi] - s[lo]) * frac
        return round(val, 2)

    attempted = report.get("attempted") or 0
    success = report.get("success") or 0
    return {
        "attempted": attempted,
        "success": success,
        "partial": report.get("partial") or 0,
        "failed": report.get("failed") or 0,
        "skipped": report.get("skipped") or 0,
        "success_rate": round(success / attempted, 4) if attempted else None,
        "p50_ms": _pct(success_ms, 50),
        "p95_ms": _pct(success_ms, 95),
        "median_chars": _pct(success_chars, 50),
        "mean_chars": round(sum(success_chars) / len(success_chars), 1) if success_chars else None,
        "observation_counts": obs,
        "observed_reason_codes": sorted(obs),
    }
