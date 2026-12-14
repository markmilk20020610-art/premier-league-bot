"""HTTP 抓取与 HTML 正文抽取层（T2 · B1-2 / B1-3）。

职责
----
把一个 URL 变成 :class:`~tools.topic_verifier.models.Record`：发起只读 GET、
识别响应形态、把结果映射到 T1 的 ``FetchStatus`` 七值、为每条记录确定
``publisher_id``，并用标准库 ``html.parser`` 抽取正文、标题与发布时间。

**传输与抽取严格分离。** :func:`fetch` / :func:`fetch_many` 只做 HTTP；
抽取由 :func:`extract_article` / :func:`extract_text` 完成，两者都只在
拿到 HTML 之后才被调用（D-B1-3-3），调用方无需预先准备任何标题字典。

两个阈值不可混淆
----------------
* :data:`MIN_ARTICLE_CHARS` = **300**：只决定 ``ok`` / ``extract_partial``；
* :data:`GATE_MIN_CHARS` = **500** 且 ≥ :data:`GATE_MIN_PARAGRAPHS` 段：
  只由 :func:`evaluate_extraction` 判定，不写回 ``fetch_status``。

400 字符的正文 = 状态 ``ok`` 但门槛不通过，这是设计本意（§4.2）。

依据
----
* ``IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL`` §4.2（「成功」三条定义）、
  §4.3（PDF 失败必须记录 url / content_type / content_length / sha256 /
  detected_format）、§4.4（``PARSER_UNAVAILABLE`` 与 ``unsupported_format``
  的区分）、§5 T2 验收标准 ③④⑤⑥、§6.2 第 6 行（文件职责含正文抽取）、
  §7.5 D-4–D-7（降级用例）、§7.7 E-1–E-10（抽取门槛）、
  §9 资源预算（单页 ≤2 MB、串行抓取、单题 HTTP ≤16 次）。
* ``DESIGN_V2_1_2_2`` 的 ``FetchStatus`` 七值与 ``Record`` 结构（``models.py``）。

硬约束
------
* **只读 GET**。不绕过 403 / 登录墙 / 付费墙，不使用代理，不并发压测。
* **串行**抓取，单页上限 :data:`MAX_RESPONSE_BYTES`，连接与读取超时分开设置。
* **单个 URL 失败不中断批次**：:func:`fetch_many` / :func:`fetch_articles` 逐条隔离。
* 不 import ``bot.py``（避免带入 Telegram / state / 审核链路）、
  不 import ``evidence.py``（D-3：域名与 URL 规范化均为标准库独立实现）。
* 抽取只用标准库。无 ``bs4`` / ``lxml`` / ``trafilatura``（§4.5 第一轮不新增依赖）。
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Callable, Final, Iterable, Protocol
from urllib.parse import urlparse, urlunparse

from .models import FetchStatus, Record, stable_id
from .publisher_registry import publisher_id_for

__all__ = [
    "ACCEPT_HEADER",
    "DEFAULT_CONNECT_TIMEOUT",
    "DEFAULT_READ_TIMEOUT",
    "GATE_MIN_CHARS",
    "GATE_MIN_PARAGRAPHS",
    "HTML_MIME_TYPES",
    "MAX_REDIRECTS",
    "MAX_REQUESTS_PER_TOPIC",
    "MAX_RESPONSE_BYTES",
    "MIN_ARTICLE_CHARS",
    "MIN_PARAGRAPH_CHARS",
    "SPAN_MIN_CHARS",
    "USER_AGENT",
    "ArticleExtraction",
    "ExtractionGate",
    "FetchOutcome",
    "canonicalize_url",
    "evaluate_extraction",
    "extract_article",
    "extract_text",
    "fetch",
    "fetch_articles",
    "fetch_many",
    "fetch_records",
    "to_record",
]


# ---------------------------------------------------------------------------
# 常量（§4.4 / §9 资源预算）
# ---------------------------------------------------------------------------

#: 连接超时（秒）。与读取超时分开，便于区分「连不上」和「连上了但不给数据」。
DEFAULT_CONNECT_TIMEOUT: Final[float] = 5.0

#: 读取超时（秒）。
DEFAULT_READ_TIMEOUT: Final[float] = 15.0

#: 单页响应上限（§9：单页上限 2 MB，峰值内存 <200 MB）。
MAX_RESPONSE_BYTES: Final[int] = 2 * 1024 * 1024

#: 重定向跳数上限。超过即判失败，不无限跟随。
MAX_REDIRECTS: Final[int] = 5

#: 单题 HTTP 请求上限（§9：1 次 source_url + ≤12 次 RSS + ≤3 次官方直连）。
MAX_REQUESTS_PER_TOPIC: Final[int] = 16

#: 正文长度门槛（§4.4 / D-7：正文 <300 字符 → ``extract_partial``）。
#:
#: **这是状态门槛，不是抽取成功门槛。** 它只决定 ``ok`` / ``extract_partial``，
#: 与 :data:`GATE_MIN_CHARS`（500）分属两层判断，不得混用（B1-3 §五）。
MIN_ARTICLE_CHARS: Final[int] = 300

#: 有效正文段落的最小长度（§4.2「至少含 3 个自然段（≥40 字符的块）」）。
MIN_PARAGRAPH_CHARS: Final[int] = 40

#: 抽取质量门槛的字符数（§4.2 第 2 条）。**与 300 的状态门槛是两个独立判断。**
GATE_MIN_CHARS: Final[int] = 500

#: 抽取质量门槛的段落数（§4.2 第 2 条）。
GATE_MIN_PARAGRAPHS: Final[int] = 3

#: ``supporting_evidence_span`` 的最小长度（§4.2 第 3 条）。
SPAN_MIN_CHARS: Final[int] = 80

#: 自报身份。不伪装浏览器——遵守 §6「不得绕过限制」的前提是身份可识别。
USER_AGENT: Final[str] = "topic-verifier/0.1 (+read-only)"

#: 只索取文档类资源，不主动索取图片/视频。
ACCEPT_HEADER: Final[str] = (
    "text/html,application/xhtml+xml,application/pdf;q=0.9,text/plain;q=0.5,*/*;q=0.1"
)

#: 允许的 MIME 白名单。不在其中即 ``unsupported_format``（§4.4）。
HTML_MIME_TYPES: Final[frozenset[str]] = frozenset(
    {"text/html", "application/xhtml+xml", "text/plain"}
)

#: PDF 魔数（§4.3：以魔数为准，content-type 只作辅助）。
_PDF_MAGIC: Final[bytes] = b"%PDF-"

_HTML_SNIFF: Final[tuple[bytes, ...]] = (b"<!doctype html", b"<html", b"<head", b"<!--")

_ALLOWED_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})


# ---------------------------------------------------------------------------
# 结果类型
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FetchOutcome:
    """一次抓取的**传输层**结果。

    与 ``Record`` 的区别：``FetchOutcome`` 保存的是「服务器给了什么」，
    ``Record`` 保存的是「我们采信什么」。正文由 B1-3 抽取后经
    :func:`to_record` 注入。

    失败时本对象依然完整——§4.3 要求 PDF 失败必须留下
    url / content_type / content_length / sha256 / detected_format。
    """

    url: str
    final_url: str
    status: FetchStatus
    http_status: int | None = None
    content_type: str = ""
    mime: str = ""
    charset: str = ""
    body: bytes = b""
    body_sha256: str = ""
    content_length: int = 0
    truncated: bool = False
    redirects: tuple[str, ...] = ()
    elapsed_ms: int = 0
    detected_format: str = "unknown"
    error_kind: str = ""
    error_detail: str = ""
    fetched_at: str = ""

    @property
    def is_transport_ok(self) -> bool:
        """传输层是否拿到了可解析的正文（不代表正文已抽取成功）。"""
        return self.status is FetchStatus.OK

    @property
    def has_body(self) -> bool:
        return bool(self.body)

    @property
    def decoded_text(self) -> str:
        """按响应声明的字符集解码正文，供 B1-3 的抽取器消费。

        解码失败不抛异常（``errors="replace"``）——编码异常属 D-7 的
        ``extract_partial`` 范畴，不应让整个抓取任务崩溃。
        """
        if not self.body:
            return ""
        encoding = self.charset or "utf-8"
        try:
            return self.body.decode(encoding, errors="replace")
        except LookupError:
            # 服务器声明了 Python 不认识的字符集名，退回 UTF-8 而不是崩溃。
            return self.body.decode("utf-8", errors="replace")


class ResponseLike(Protocol):  # pragma: no cover - 仅用于类型标注
    """``requests.Response`` 的结构子集。测试用假对象满足它即可。"""

    status_code: int
    headers: Any
    url: str
    history: Any


# ---------------------------------------------------------------------------
# URL 规范化
# ---------------------------------------------------------------------------


def canonicalize_url(url: str) -> str:
    """规范化 URL：小写 host、去 ``www.``、去 query、去 fragment、去尾斜杠。

    与 ``evidence.canonical_url``（``evidence.py:184``）逐项等价，也与
    ``input_handler.canonicalize_url`` 的实际行为一致——后者在可导入时
    直接委托给前者。本地实现的原因见 D-3：不得把 ``evidence.py`` 作为
    运行时依赖。等价性由 ``test_acquisition.py`` 锁定。
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
    except ValueError:
        return raw
    if not parsed.scheme or not parsed.netloc:
        return raw
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/")
    return urlunparse((parsed.scheme.lower(), host, path, "", "", ""))


# ---------------------------------------------------------------------------
# 响应解析辅助
# ---------------------------------------------------------------------------


def _header(headers: Any, name: str, default: str = "") -> str:
    """大小写不敏感地取响应头。"""
    if headers is None:
        return default
    getter = getattr(headers, "get", None)
    if callable(getter):
        for key in (name, name.lower(), name.title()):
            try:
                value = getter(key)
            except Exception:
                value = None
            if value is not None:
                return str(value)
    try:
        for key, value in headers.items():
            if str(key).lower() == name.lower():
                return str(value)
    except Exception:
        pass
    return default


def _parse_content_type(raw: str) -> tuple[str, str]:
    """拆 ``content-type`` 为 ``(mime, charset)``。"""
    if not raw:
        return "", ""
    parts = [p.strip() for p in raw.split(";")]
    mime = parts[0].lower()
    charset = ""
    for part in parts[1:]:
        if part.lower().startswith("charset="):
            charset = part.split("=", 1)[1].strip().strip("\"'")
            break
    return mime, charset


def _looks_like_html(head: bytes) -> bool:
    """按前若干字节嗅探 HTML。用于服务器未给 content-type 的情形。"""
    probe = head[:512].lstrip().lower()
    return any(probe.startswith(marker) for marker in _HTML_SNIFF)


def _detect_format(body: bytes, mime: str) -> str:
    """判定 ``html`` / ``pdf`` / ``unknown``（§4.3 的 ``detected_format``）。"""
    if body[:1024].startswith(_PDF_MAGIC) or mime == "application/pdf":
        return "pdf"
    if mime in HTML_MIME_TYPES or _looks_like_html(body[:1024]):
        return "html"
    return "unknown"


def _read_body(response: Any, max_bytes: int) -> tuple[bytes, bool]:
    """读取响应正文，超过 ``max_bytes`` 即截断（不整份下载超大文件）。"""
    iterator = getattr(response, "iter_content", None)
    if callable(iterator):
        buffer = bytearray()
        truncated = False
        for chunk in iterator(65536):
            if not chunk:
                continue
            buffer.extend(chunk)
            if len(buffer) >= max_bytes:
                del buffer[max_bytes:]
                truncated = True
                break
        return bytes(buffer), truncated
    data = getattr(response, "content", b"") or b""
    if not isinstance(data, (bytes, bytearray)):
        data = bytes(data)
    if len(data) > max_bytes:
        return bytes(data[:max_bytes]), True
    return bytes(data), False


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------------------
# 异常分类
# ---------------------------------------------------------------------------


def _classify_exception(exc: BaseException) -> tuple[str, FetchStatus]:
    """把网络异常映射为 ``(error_kind, FetchStatus)``。

    ``FetchStatus`` 七值不可增删（D-2 / models.py），而设计里没有
    「DNS 失败」「连接被拒」的专属状态。本模块把一切**在拿到内容之前**
    就失败的传输问题映射为 ``fetch_blocked``，精确原因保存在
    ``error_kind``，不丢信息。超时单独映射为 ``timeout``（D-4）。
    """
    name = type(exc).__name__
    message = str(exc).lower()

    if name == "ConnectTimeout" or "connect timeout" in message:
        return "timeout_connect", FetchStatus.TIMEOUT
    if name == "ReadTimeout" or "read timeout" in message:
        return "timeout_read", FetchStatus.TIMEOUT
    if name in {"Timeout", "TimeoutError"} or isinstance(exc, TimeoutError):
        return "timeout", FetchStatus.TIMEOUT
    if name == "TooManyRedirects" or "too many redirects" in message:
        return "too_many_redirects", FetchStatus.FETCH_BLOCKED
    if name in {"InvalidURL", "MissingSchema", "InvalidSchema", "URLRequired"}:
        return "invalid_url", FetchStatus.FETCH_BLOCKED
    if (
        "name or service not known" in message
        or "nodename nor servname" in message
        or "getaddrinfo failed" in message
        or "name resolution" in message
        or "temporary failure in name resolution" in message
    ):
        return "dns_error", FetchStatus.FETCH_BLOCKED
    if "connection refused" in message or name == "ConnectionRefusedError":
        return "connection_refused", FetchStatus.FETCH_BLOCKED
    if "certificate" in message or "ssl" in message or name == "SSLError":
        return "tls_error", FetchStatus.FETCH_BLOCKED
    return "request_error", FetchStatus.FETCH_BLOCKED


def _status_for_http(code: int) -> tuple[FetchStatus, str]:
    """HTTP 状态码 → ``(FetchStatus, error_kind)``。

    403 单独命名（D-6：登录墙 / 反爬，提示人工粘贴）；404 与 5xx 同样
    归入 ``fetch_blocked``——设计没有为它们单列状态，精确原因进
    ``error_kind``。
    """
    if code == 403:
        return FetchStatus.FETCH_BLOCKED, "http_403"
    if code == 404:
        return FetchStatus.FETCH_BLOCKED, "http_404"
    if 500 <= code <= 599:
        return FetchStatus.FETCH_BLOCKED, "http_5xx"
    if 400 <= code <= 499:
        return FetchStatus.FETCH_BLOCKED, "http_4xx"
    if 300 <= code <= 399:
        # allow_redirects=True 时不应走到这里；防御性处理，不跟随。
        return FetchStatus.FETCH_BLOCKED, "unfollowed_redirect"
    return FetchStatus.FETCH_BLOCKED, "http_error"


# ---------------------------------------------------------------------------
# 会话
# ---------------------------------------------------------------------------


def _default_session() -> Any:
    """懒加载 ``requests.Session``。

    模块导入阶段不依赖 ``requests``，因此单元测试可以在完全不安装
    ``requests`` 的环境里注入假会话运行。
    """
    try:
        import requests  # noqa: PLC0415 — 懒加载，避免测试环境硬依赖
    except Exception as exc:  # pragma: no cover - 环境缺依赖时
        raise RuntimeError(
            "抓取需要 requests；当前环境未安装。单元测试应注入 session 假对象。"
        ) from exc
    session = requests.Session()
    session.max_redirects = MAX_REDIRECTS
    return session


def _validate_url(url: Any) -> tuple[str, str]:
    """校验并返回 ``(url, 错误说明)``。错误说明非空即不可抓。"""
    if not isinstance(url, str) or not url.strip():
        return "", "url 不能为空"
    text = url.strip()
    parsed = urlparse(text)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        return "", f"只允许 http/https：{text!r}"
    if not parsed.netloc:
        return "", f"url 缺少主机名：{text!r}"
    return text, ""


# ---------------------------------------------------------------------------
# 抓取
# ---------------------------------------------------------------------------


def fetch(
    url: str,
    *,
    session: Any = None,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    read_timeout: float = DEFAULT_READ_TIMEOUT,
    max_bytes: int = MAX_RESPONSE_BYTES,
    allow_redirects: bool = True,
) -> FetchOutcome:
    """对单个 URL 发起只读 GET，返回传输层结果。

    任何异常都被收敛为带 ``FetchStatus`` 的 :class:`FetchOutcome`——
    本函数**不抛异常**（除非注入的 session 本身不可用）。

    :param url: 目标 URL，仅接受 http/https。
    :param session: 注入的会话对象；需提供 ``.get(url, **kwargs)``。
        默认懒加载 ``requests.Session()``。
    :param connect_timeout: 连接超时（秒）。
    :param read_timeout: 读取超时（秒）。
    :param max_bytes: 单页字节上限，超出即截断并置 ``truncated=True``。
    :param allow_redirects: 是否跟随重定向。重定向链记录在 ``redirects``。
    """
    started = _now_iso()
    clock = time.perf_counter()

    def _elapsed() -> int:
        return int((time.perf_counter() - clock) * 1000)

    text_url, invalid = _validate_url(url)
    if invalid:
        return FetchOutcome(
            url=text_url or (url if isinstance(url, str) else ""),
            final_url="",
            status=FetchStatus.FETCH_BLOCKED,
            error_kind="invalid_url",
            error_detail=invalid,
            elapsed_ms=_elapsed(),
            fetched_at=started,
        )

    try:
        client = session if session is not None else _default_session()
    except Exception as exc:  # pragma: no cover - 环境缺 requests
        return FetchOutcome(
            url=text_url,
            final_url=text_url,
            status=FetchStatus.FETCH_BLOCKED,
            error_kind="no_session",
            error_detail=str(exc),
            elapsed_ms=_elapsed(),
            fetched_at=started,
        )

    headers = {"User-Agent": USER_AGENT, "Accept": ACCEPT_HEADER}
    response: Any = None
    try:
        response = client.get(
            text_url,
            headers=headers,
            timeout=(connect_timeout, read_timeout),
            allow_redirects=allow_redirects,
            stream=True,
        )
    except Exception as exc:
        kind, status = _classify_exception(exc)
        return FetchOutcome(
            url=text_url,
            final_url="",
            status=status,
            error_kind=kind,
            error_detail=f"{type(exc).__name__}: {exc}"[:300],
            elapsed_ms=_elapsed(),
            fetched_at=started,
        )

    try:
        code = int(getattr(response, "status_code", 0) or 0)
        raw_headers = getattr(response, "headers", None)
        raw_ct = _header(raw_headers, "content-type")
        mime, charset = _parse_content_type(raw_ct)
        final_url = str(getattr(response, "url", "") or text_url)

        history = getattr(response, "history", None) or ()
        chain = tuple(str(getattr(item, "url", "")) for item in history) + (final_url,)

        if code != 200:
            status, kind = _status_for_http(code)
            return FetchOutcome(
                url=text_url,
                final_url=final_url,
                status=status,
                http_status=code,
                content_type=raw_ct,
                mime=mime,
                charset=charset,
                redirects=chain,
                detected_format="unknown",
                error_kind=kind,
                error_detail=f"HTTP {code}",
                elapsed_ms=_elapsed(),
                fetched_at=started,
            )

        body, truncated = _read_body(response, max_bytes)
    finally:
        closer = getattr(response, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:
                pass

    detected = _detect_format(body, mime)
    digest = hashlib.sha256(body).hexdigest()

    base = dict(
        url=text_url,
        final_url=final_url,
        http_status=code,
        content_type=raw_ct,
        mime=mime,
        charset=charset,
        body=body,
        body_sha256=digest,
        content_length=len(body),
        truncated=truncated,
        redirects=chain,
        detected_format=detected,
        elapsed_ms=_elapsed(),
        fetched_at=started,
    )

    if detected == "pdf":
        # §4.3 / D-5：格式可识别但本机无解析器。**不产生正文**。
        return FetchOutcome(
            status=FetchStatus.PARSER_UNAVAILABLE,
            error_kind="pdf_detected",
            error_detail="检测到 PDF；本机无解析器，须人工粘贴",
            **base,
        )
    if detected != "html":
        return FetchOutcome(
            status=FetchStatus.UNSUPPORTED_FORMAT,
            error_kind="unsupported_content_type",
            error_detail=f"content-type 不在白名单：{raw_ct or '空'}",
            **base,
        )
    if not body:
        return FetchOutcome(
            status=FetchStatus.EXTRACT_PARTIAL,
            error_kind="empty_body",
            error_detail="HTTP 200 但响应体为空",
            **base,
        )

    return FetchOutcome(status=FetchStatus.OK, **base)


def fetch_many(
    urls: Iterable[str],
    *,
    session: Any = None,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    read_timeout: float = DEFAULT_READ_TIMEOUT,
    max_bytes: int = MAX_RESPONSE_BYTES,
    allow_redirects: bool = True,
    max_requests: int = MAX_REQUESTS_PER_TOPIC,
) -> list[FetchOutcome]:
    """**串行**抓取一批 URL，逐条隔离失败。

    §9 要求串行（不用线程池）；本函数保证任何一个 URL 的失败都不会
    中断其余 URL——这是 D-8「全部抓取失败报告仍输出」的前置条件。

    :raises ValueError: 批大小超过 ``max_requests``（§9 单题 ≤16 次）。
        这是**显式拒绝**，不是静默截断。
    """
    items = list(urls)
    if len(items) > max_requests:
        raise ValueError(
            f"单批 URL 数 {len(items)} 超过上限 {max_requests}"
            "（§9 单题 HTTP 请求预算）；请分批或显式提高 max_requests"
        )

    outcomes: list[FetchOutcome] = []
    for item in items:
        try:
            outcomes.append(
                fetch(
                    item,
                    session=session,
                    connect_timeout=connect_timeout,
                    read_timeout=read_timeout,
                    max_bytes=max_bytes,
                    allow_redirects=allow_redirects,
                )
            )
        except Exception as exc:  # 兜底：任何未预期异常都不得中断批次
            outcomes.append(
                FetchOutcome(
                    url=item if isinstance(item, str) else "",
                    final_url="",
                    status=FetchStatus.FETCH_BLOCKED,
                    error_kind="unexpected_error",
                    error_detail=f"{type(exc).__name__}: {exc}"[:300],
                    fetched_at=_now_iso(),
                )
            )
    return outcomes


# ---------------------------------------------------------------------------
# HTML 正文抽取（B1-3，标准库 html.parser）
# ---------------------------------------------------------------------------
#
# 算法概要
# --------
# 1. 用 ``HTMLParser`` 建一棵极简 DOM（无第三方依赖）。跳过
#    ``script/style/nav/header/footer/aside/form`` 等**整棵丢弃**的子树。
# 2. 自底向上为每个块级节点累计「有效段落字符数」与「链接文本字符数」。
# 3. 打分 ``score = 有效段落字符 - 0.6 × 链接文本``，``article``/``main``
#    乘 1.15；取最高分、同分取更小（更内层）的节点作为正文容器。
# 4. 容器内的 ``<p>`` 按文档顺序取出，过滤样板段，保留 ≥
#    :data:`MIN_PARAGRAPH_CHARS` 的段落。
#
# 为什么不用「取最长的 div」这类土办法：导航栏往往也很长，靠链接文本
# 惩罚 + 段落字符累计才能把正文与导航区分开（实测见报告 §3）。

#: 无结束标签的元素。**必须与 :data:`_SKIP_TAGS` 的交集特别处理**——
#: 若把 ``<input>`` 当普通容器推进 skip 深度，其后再无结束标签可弹出，
#: 整个文档会被静默丢弃（B1-3 试跑真实踩到过）。
_VOID_TAGS: Final[frozenset[str]] = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }
)

#: 整棵子树丢弃的标签（非正文且常含大量噪声）。
_SKIP_TAGS: Final[frozenset[str]] = frozenset(
    {
        "script", "style", "noscript", "svg", "iframe", "form", "button",
        "select", "input", "textarea", "nav", "header", "footer", "aside",
        "template", "figure", "figcaption", "video", "audio", "canvas",
        "object", "dialog",
    }
)

#: 参与容器打分的块级标签。
_BLOCK_TAGS: Final[frozenset[str]] = frozenset(
    {"article", "main", "div", "section", "td", "blockquote", "body"}
)

#: 节点数上限，防止畸形文档把内存打爆（2 MB 页面实测约 2 万节点）。
_MAX_NODES: Final[int] = 200_000

#: 样板段落识别：短段 + 命中任一模式即丢弃；长段只在命中强模式时丢弃。
_BOILERPLATE_PATTERNS: Final[tuple[str, ...]] = (
    "sign up", "signup", "subscribe", "newsletter", "follow us", "follow me",
    "download the app", "download our app", "read more", "share this",
    "advertisement", "advert", "cookies", "privacy policy", "terms of use",
    "all rights reserved", "skip to content", "back to top", "click here",
    "you might also like", "related articles", "most read", "log in",
    "sign in", "register now", "enable javascript", "javascript is disabled",
)

#: 命中即无条件丢弃的强样板模式（与长度无关）。
_BOILERPLATE_STRONG: Final[tuple[str, ...]] = (
    "all rights reserved", "skip to content", "enable javascript",
    "javascript is disabled", "cookies to", "we use cookies",
)


class _Node:
    """极简 DOM 节点。只保留抽取所需的最小状态。"""

    __slots__ = (
        "tag", "attrs", "children", "texts",
        "p_chars", "link_chars", "node_count", "own_chars",
    )

    def __init__(self, tag: str, attrs: Any = None) -> None:
        self.tag = tag
        self.attrs = dict(attrs or ())
        self.children: list[_Node] = []
        self.texts: list[str] = []
        self.p_chars = 0
        self.link_chars = 0
        self.node_count = 1
        self.own_chars = 0


class _TreeBuilder(HTMLParser):
    """容错建树。不抛异常，不依赖标签闭合正确。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root")
        self.stack: list[_Node] = [self.root]
        self.skip_depth = 0
        self.nodes = 1
        self.overflow = False

    def _new_node(self, tag: str, attrs: Any) -> _Node:
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        self.nodes += 1
        if self.nodes > _MAX_NODES:
            self.overflow = True
        return node

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in _SKIP_TAGS:
            # 自闭合标签没有结束标签，不能计入 skip_depth。
            if tag not in _VOID_TAGS:
                self.skip_depth += 1
            return
        if self.skip_depth or self.overflow:
            return
        node = self._new_node(tag, attrs)
        if tag not in _VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: Any) -> None:
        if tag in _SKIP_TAGS or self.skip_depth or self.overflow:
            return
        self._new_node(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            if tag not in _VOID_TAGS and self.skip_depth:
                self.skip_depth -= 1
            return
        if self.skip_depth or self.overflow:
            return
        # 容错：向上找同名节点再截断；找不到就忽略这个孤立结束标签。
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        if self.skip_depth or self.overflow or not data:
            return
        self.stack[-1].texts.append(data)


def _norm_text(raw: str) -> str:
    """折叠空白。**正文与全文必须用同一函数**，否则第 3 条可回溯性会假失败。"""
    if not raw:
        return ""
    return re.sub(r"\s+", " ", raw.replace("\u00a0", " ")).strip()


def _text_of(node: _Node) -> str:
    """按文档顺序拼接子树内的全部文本。"""
    parts: list[str] = []
    stack: list[_Node] = [node]
    while stack:
        cur = stack.pop()
        if cur.texts:
            parts.append("".join(cur.texts))
        if cur.children:
            stack.extend(reversed(cur.children))
    return "".join(parts)


def _build_tree(html: str) -> tuple[_Node, bool]:
    builder = _TreeBuilder()
    try:
        builder.feed(html)
        builder.close()
    except Exception:  # 解析器自身的容错；已有部分树仍可用
        pass
    return builder.root, builder.overflow


def _aggregate(root: _Node) -> None:
    """自底向上累计段落字符、链接字符、节点数。

    先做前序遍历再逆序处理，保证子节点先于父节点完成累计（避免递归）。
    """
    order: list[_Node] = []
    stack: list[_Node] = [root]
    while stack:
        cur = stack.pop()
        order.append(cur)
        if cur.children:
            stack.extend(cur.children)

    for cur in reversed(order):
        own = sum(len(t) for t in cur.texts)
        p_chars = 0
        if cur.tag == "p":
            text = _norm_text(_text_of(cur))
            if len(text) >= MIN_PARAGRAPH_CHARS:
                p_chars = len(text)
        link_chars = 0
        if cur.tag == "a":
            link_chars = len(_norm_text(_text_of(cur)))
        count = 1
        for child in cur.children:
            p_chars += child.p_chars
            link_chars += child.link_chars
            count += child.node_count
        cur.own_chars = own
        cur.p_chars = p_chars
        cur.link_chars = link_chars
        cur.node_count = count


def _container_score(node: _Node) -> float:
    score = node.p_chars - 0.6 * node.link_chars
    if node.tag in ("article", "main"):
        score *= 1.15
    return score


def _pick_container(root: _Node) -> tuple[_Node | None, float]:
    """按分数选正文容器；同分取更小（更内层）的节点。"""
    best: _Node | None = None
    best_score = 0.0
    best_size = 0
    for node in _iter_nodes(root):
        if node.tag not in _BLOCK_TAGS:
            continue
        if node.p_chars <= 0:
            continue
        score = _container_score(node)
        if score <= 0:
            continue
        if score > best_score or (score == best_score and node.node_count < best_size):
            best, best_score, best_size = node, score, node.node_count
    return best, best_score


def _iter_nodes(root: _Node):
    stack: list[_Node] = [root]
    while stack:
        cur = stack.pop()
        yield cur
        if cur.children:
            stack.extend(reversed(cur.children))


def _is_boilerplate(text: str) -> bool:
    """判断段落是否为导航/广告/订阅/页脚一类的样板内容。

    **不用「空格数量」判断链接堆叠**——中文/日文正文天然没有空格，那样
    会把正常段落全部误杀（B1-3 开发中真实踩到）。链接密度改由
    :func:`_paragraphs_in` 用 ``<a>`` 文本占比判断。
    """
    low = text.lower()
    for pat in _BOILERPLATE_STRONG:
        if pat in low:
            return True
    # 短段命中任一模式即丢；长段允许出现「sign up」这类词而不被误杀。
    if len(text) < 300:
        for pat in _BOILERPLATE_PATTERNS:
            if pat in low:
                return True
    return False


def _paragraphs_in(container: _Node) -> tuple[str, ...]:
    """按文档顺序取容器内的 ``<p>``，过滤样板段与链接堆叠段。"""
    out: list[str] = []
    for node in _iter_nodes(container):
        if node.tag != "p":
            continue
        text = _norm_text(_text_of(node))
        if len(text) < MIN_PARAGRAPH_CHARS:
            continue
        if _is_boilerplate(text):
            continue
        # 链接文本占比过半 → 导航/推荐位，不是正文（与语言无关）。
        if node.link_chars and node.link_chars / len(text) > 0.5:
            continue
        out.append(text)
    return tuple(out)


def _plain_text_of(root: _Node) -> str:
    """去标签后的全文（同一套跳过规则 + 同一套空白折叠）。

    第 3 条可回溯性以本函数为准：段落文本是它的连续子串。
    """
    return _norm_text(_text_of(root))


def _clean_document_title(raw: str) -> str:
    """清理 ``<title>`` 的站点后缀，如 ``... - BBC Sport``。"""
    text = _norm_text(raw)
    for sep in (" | ", " - ", " — ", " – ", " :: "):
        if sep in text:
            head, _, tail = text.rpartition(sep)
            if head and 0 < len(tail) <= 40:
                text = head.strip()
    return text


def _extract_title(root: _Node, container: _Node | None) -> str:
    """标题优先级：容器内 ``h1`` → 全文首个 ``h1`` → ``og:title`` → ``<title>``。"""
    if container is not None:
        for node in _iter_nodes(container):
            if node.tag == "h1":
                text = _norm_text(_text_of(node))
                if text:
                    return text
    for node in _iter_nodes(root):
        if node.tag == "h1":
            text = _norm_text(_text_of(node))
            if text:
                return text
    og = ""
    doc_title = ""
    for node in _iter_nodes(root):
        if node.tag == "meta":
            prop = (node.attrs.get("property") or node.attrs.get("name") or "").lower()
            if prop in ("og:title", "twitter:title") and not og:
                og = _norm_text(node.attrs.get("content") or "")
        elif node.tag == "title" and not doc_title:
            doc_title = _norm_text(_text_of(node))
    if og:
        return og
    return _clean_document_title(doc_title)


def _normalize_published(raw: str) -> str:
    """把发布时间规整为 ISO 8601；无法解析时原样返回（截断到 64 字符）。"""
    text = _norm_text(raw)
    if not text:
        return ""
    text = text[:64]
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return text
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.isoformat()


def _extract_published(root: _Node, html: str) -> str | None:
    """发布时间优先级：``article:published_time`` meta → ``<time datetime>`` → JSON-LD。"""
    for node in _iter_nodes(root):
        if node.tag != "meta":
            continue
        prop = (node.attrs.get("property") or node.attrs.get("name") or "").lower()
        if prop in ("article:published_time", "og:article:published_time", "datepublished"):
            value = _normalize_published(node.attrs.get("content") or "")
            if value:
                return value
    for node in _iter_nodes(root):
        if node.tag != "time":
            continue
        value = _normalize_published(
            node.attrs.get("datetime") or _text_of(node)
        )
        if value:
            return value
    match = re.search(r'"datePublished"\s*:\s*"([^"]{4,64})"', html)
    if match:
        value = _normalize_published(match.group(1))
        if value:
            return value
    return None


@dataclass(frozen=True)
class ArticleExtraction:
    """一次正文抽取的完整结果（正文 + 元数据 + 质量信息）。"""

    text: str
    paragraphs: tuple[str, ...]
    title: str = ""
    published: str | None = None
    container_tag: str = ""
    container_score: float = 0.0
    reason: str = ""
    overflow: bool = False

    @property
    def char_count(self) -> int:
        """正文字符数 = 各有效段落长度之和（不含段落分隔符）。"""
        return sum(len(p) for p in self.paragraphs)

    @property
    def paragraph_count(self) -> int:
        return len(self.paragraphs)

    @property
    def is_empty(self) -> bool:
        return not self.paragraphs


@dataclass(frozen=True)
class ExtractionGate:
    """§4.2「成功」的三条判据。

    **这是抽取质量门槛，与 300 字符的状态门槛是两件事**：本对象不读写
    ``fetch_status``，也不把两者合成一个布尔值对外暴露。
    """

    char_count: int
    paragraph_count: int
    span: str
    meets_chars: bool
    meets_paragraphs: bool
    meets_span: bool

    @property
    def passed(self) -> bool:
        """三条同时满足才算「可核验正文」（§4.2）。"""
        return self.meets_chars and self.meets_paragraphs and self.meets_span

    def describe(self) -> str:
        return (
            f"chars={self.char_count}({'ok' if self.meets_chars else 'short'}) "
            f"paras={self.paragraph_count}({'ok' if self.meets_paragraphs else 'few'}) "
            f"span={'ok' if self.meets_span else 'missing'}"
        )


def _empty_extraction(reason: str) -> ArticleExtraction:
    return ArticleExtraction(text="", paragraphs=(), reason=reason)


def extract_article(outcome: FetchOutcome) -> ArticleExtraction:
    """从 :class:`FetchOutcome` 抽取正文、标题与发布时间。

    不抛异常：任何解析失败都返回带 ``reason`` 的空结果，由调用方决定
    如何降级。PDF / 非 HTML / 空正文不尝试抽取（§4.3、§4.4）。
    """
    if not isinstance(outcome, FetchOutcome):
        return _empty_extraction("not_an_outcome")
    if outcome.detected_format == "pdf" or outcome.body[:5] == _PDF_MAGIC:
        return _empty_extraction("pdf")
    if not outcome.body:
        return _empty_extraction("empty_body")
    if outcome.mime and outcome.mime not in HTML_MIME_TYPES:
        return _empty_extraction("non_html")
    html = outcome.decoded_text
    if not html.strip():
        return _empty_extraction("empty_body")
    try:
        return _extract_from_html(html)
    except Exception:  # 兜底：抽取失败不得影响批次
        return _empty_extraction("parse_error")


def _extract_from_html(html: str) -> ArticleExtraction:
    root, overflow = _build_tree(html)
    _aggregate(root)
    container, score = _pick_container(root)
    paragraphs = _paragraphs_in(container) if container is not None else ()
    if not paragraphs:
        return ArticleExtraction(
            text="",
            paragraphs=(),
            title=_extract_title(root, container),
            published=_extract_published(root, html),
            container_tag=container.tag if container is not None else "",
            container_score=score,
            reason="no_container",
            overflow=overflow,
        )
    return ArticleExtraction(
        text="\n\n".join(paragraphs),
        paragraphs=paragraphs,
        title=_extract_title(root, container),
        published=_extract_published(root, html),
        container_tag=container.tag,
        container_score=score,
        reason="",
        overflow=overflow,
    )


def extract_text(outcome: FetchOutcome) -> str:
    """正文抽取公共入口（D-B1-3-2）。抽取不到返回 ``""``，绝不返回 HTML 原文。"""
    return extract_article(outcome).text


def evaluate_extraction(
    outcome: FetchOutcome, *, extraction: ArticleExtraction | None = None
) -> ExtractionGate:
    """按 §4.2 判定抽取质量。**不修改任何状态字段。**"""
    result = extraction if extraction is not None else extract_article(outcome)
    if not result.paragraphs:
        return ExtractionGate(
            char_count=0,
            paragraph_count=0,
            span="",
            meets_chars=False,
            meets_paragraphs=False,
            meets_span=False,
        )
    plain = ""
    if outcome.body:
        root, _ = _build_tree(outcome.decoded_text)
        plain = _plain_text_of(root)
    longest = max(result.paragraphs, key=len)
    span = longest[:200] if len(longest) >= SPAN_MIN_CHARS else ""
    meets_span = bool(span) and bool(plain) and span in plain
    return ExtractionGate(
        char_count=result.char_count,
        paragraph_count=result.paragraph_count,
        span=span,
        meets_chars=result.char_count >= GATE_MIN_CHARS,
        meets_paragraphs=result.paragraph_count >= GATE_MIN_PARAGRAPHS,
        meets_span=meets_span,
    )


# ---------------------------------------------------------------------------
# 映射到 Record
# ---------------------------------------------------------------------------


def to_record(
    outcome: FetchOutcome,
    *,
    record_id: str | None = None,
    raw_text: str = "",
    title: str = "",
    published: str | None = None,
    created_at: str = "",
    fetched_at: str | None = None,
) -> Record:
    """把传输结果映射为 T1 的 :class:`Record`。

    ``fetch_status`` 的两段式规则：

    1. 传输层已判失败（``fetch_blocked`` / ``timeout`` /
       ``PARSER_UNAVAILABLE`` / ``unsupported_format``）→ **原样保留**；
    2. 传输层 ``ok`` 但 ``raw_text`` 不足 :data:`MIN_ARTICLE_CHARS`
       → 降级为 ``extract_partial``（§4.4 / D-7）。

    因此**不存在「``ok`` 但没有正文」的记录**。B1-3 接入抽取器后，
    只要正文达标就会自然回到 ``ok``。

    :param record_id: 缺省由规范化 URL 派生（``stable_id("rc", ...)``），
        同一 URL 永远得到同一 ID。
    :param raw_text: B1-3 抽取出的正文；未接入抽取器时留空。
    """
    effective_url = outcome.final_url or outcome.url
    canonical = canonicalize_url(effective_url) or effective_url
    # D-2：publisher_id 一律经注册表，不得直接用页面 hostname。
    publisher_id = publisher_id_for(effective_url or outcome.url)

    status = outcome.status
    if status is FetchStatus.OK and len(raw_text.strip()) < MIN_ARTICLE_CHARS:
        status = FetchStatus.EXTRACT_PARTIAL

    return Record(
        record_id=record_id or stable_id("rc", canonical),
        url=outcome.url,
        canonical_url=canonical,
        publisher_id=publisher_id,
        fetch_status=status.value,
        title=title,
        raw_text=raw_text,
        content_type=outcome.content_type,
        published=published,
        fetched_at=fetched_at if fetched_at is not None else (outcome.fetched_at or _now_iso()),
        created_at=created_at,
    )


def fetch_records(
    urls: Iterable[str],
    *,
    extractor: Callable[[FetchOutcome], str] | None = None,
    session: Any = None,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    read_timeout: float = DEFAULT_READ_TIMEOUT,
    max_bytes: int = MAX_RESPONSE_BYTES,
    allow_redirects: bool = True,
    max_requests: int = MAX_REQUESTS_PER_TOPIC,
    titles: dict[str, str] | None = None,
) -> list[Record]:
    """抓取一批 URL 并映射为 ``Record`` 列表。

    ``extractor`` 是 B1-3 的接入点：接收 :class:`FetchOutcome`（含
    ``decoded_text``），返回正文。**本批不提供默认抽取器**——不传就
    按 D-7 得到 ``extract_partial``，而不是把 HTML 原文塞进 ``raw_text``。

    抽取器抛异常时该条记录降级为 ``extract_partial``，不影响其余 URL。
    """
    outcomes = fetch_many(
        urls,
        session=session,
        connect_timeout=connect_timeout,
        read_timeout=read_timeout,
        max_bytes=max_bytes,
        allow_redirects=allow_redirects,
        max_requests=max_requests,
    )
    records: list[Record] = []
    title_map = titles or {}
    for outcome in outcomes:
        text = ""
        if extractor is not None and outcome.is_transport_ok:
            try:
                text = extractor(outcome) or ""
            except Exception:
                text = ""
        records.append(
            to_record(
                outcome,
                raw_text=text,
                title=title_map.get(outcome.url, ""),
            )
        )
    return records


def fetch_articles(
    urls: Iterable[str],
    *,
    session: Any = None,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    read_timeout: float = DEFAULT_READ_TIMEOUT,
    max_bytes: int = MAX_RESPONSE_BYTES,
    allow_redirects: bool = True,
    max_requests: int = MAX_REQUESTS_PER_TOPIC,
    title_overrides: dict[str, str] | None = None,
) -> list[Record]:
    """抓取 → 逐条抽取 → 映射为 ``Record``（D-B1-3-3 的正式数据通路）。

    与 :func:`fetch_records` 的区别：本函数**自带**抽取器，且把标题与
    发布时间一并取出。调用方**不需要**在抓取前准备任何字典。

    每条 outcome 独立处理：某条抽取抛异常只影响它自己，其余照常产出
    ``Record``；该条会因 ``raw_text`` 为空降级为 ``extract_partial``。

    :param title_overrides: 可选。仅用于「外部已有更权威标题」的场景
        （如 RSS 标题），**不是必填项**。
    """
    outcomes = fetch_many(
        urls,
        session=session,
        connect_timeout=connect_timeout,
        read_timeout=read_timeout,
        max_bytes=max_bytes,
        allow_redirects=allow_redirects,
        max_requests=max_requests,
    )
    overrides = title_overrides or {}
    records: list[Record] = []
    for outcome in outcomes:
        extraction = _empty_extraction("not_attempted")
        if outcome.is_transport_ok:
            try:
                extraction = extract_article(outcome)
            except Exception:  # 单条抽取失败不影响其余
                extraction = _empty_extraction("parse_error")
        title = overrides.get(outcome.url) or extraction.title
        records.append(
            to_record(
                outcome,
                raw_text=extraction.text,
                title=title,
                published=extraction.published,
            )
        )
    return records
