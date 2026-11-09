"""输入层（T1）。

职责：接收、校验、标准化用户输入，产出 :class:`~tools.topic_verifier.models.TopicInput`。

**本模块不做任何网络请求，也不调用模型。** URL 只是被记录和规范化，
不会被抓取——抓取属于 T2 的 ``acquisition``。
"""

from __future__ import annotations

import csv
import hashlib
import os
import re
from datetime import datetime
from typing import Any, Sequence
from urllib.parse import urlparse, urlunparse

from .models import (
    InputMode,
    ModelValidationError,
    TZ_CN,
    TopicInput,
    normalize_iso_datetime,
    stable_id,
)

__all__ = [
    "InputValidationError",
    "CSV_REQUIRED_COLUMNS",
    "canonicalize_url",
    "normalize_publisher_id",
    "resolve_as_of",
    "read_text_file",
    "split_questions",
    "build_topic_input",
    "parse_csv_topics",
    "parse_input",
]


class InputValidationError(ModelValidationError):
    """输入层校验失败。"""


CSV_REQUIRED_COLUMNS: tuple[str, ...] = ("title", "source_url")

CSV_OPTIONAL_COLUMNS: tuple[str, ...] = (
    "topic_description",
    "investigation_questions",
    "as_of",
)

#: 允许的 URL scheme。``file://`` / ``javascript:`` 一律拒绝。
_ALLOWED_SCHEMES = frozenset({"http", "https"})

#: 无主机名时的占位前缀。真正的 publisher 别名表与公共后缀校验在 T2 完成。
UNKNOWN_PUBLISHER_PREFIX = "unknown:"

_TRAILING_SLASHES = re.compile(r"/+$")


# ---------------------------------------------------------------------------
# URL / publisher
# ---------------------------------------------------------------------------


def canonicalize_url(url: str) -> str:
    """规范化 URL：小写 host、去默认端口、去 query、去 fragment、去尾斜杠。

    优先复用仓库根目录 ``evidence.canonical_url``（纯函数，T1 允许直接复用）；
    导入失败时退回本地等价实现，保证工具可独立运行。
    """
    if not isinstance(url, str) or not url.strip():
        raise InputValidationError("url 不能为空")
    text = url.strip()
    parsed = urlparse(text)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        raise InputValidationError(
            f"url 只允许 http/https：{text!r}（实际 scheme={parsed.scheme or '空'}）"
        )
    if not parsed.netloc:
        raise InputValidationError(f"url 缺少主机名：{text!r}")

    try:  # 直接复用仓库既有纯函数
        from evidence import canonical_url as _repo_canonical_url

        return _repo_canonical_url(text)
    except Exception:
        pass

    netloc = parsed.netloc.lower()
    if netloc.endswith(":80") and parsed.scheme.lower() == "http":
        netloc = netloc[:-3]
    if netloc.endswith(":443") and parsed.scheme.lower() == "https":
        netloc = netloc[:-4]
    path = _TRAILING_SLASHES.sub("", parsed.path) or "/"
    return urlunparse((parsed.scheme.lower(), netloc, path, "", "", ""))


def normalize_publisher_id(url: str) -> str:
    """从 URL 推导 publisher_id。

    T1 只做「去 www、小写」这一层；别名表（``PUBLISHER_ALIAS_REGISTRY``）、
    公共后缀安全校验（``.co.za`` 等）与 ``unknown:{host}`` 的完整语义在 T2 实现。
    """
    if not isinstance(url, str) or not url.strip():
        return f"{UNKNOWN_PUBLISHER_PREFIX}<empty>"
    parsed = urlparse(url.strip())
    host = (parsed.netloc or "").lower()
    if "@" in host:
        host = host.rsplit("@", 1)[-1]
    if ":" in host:
        host = host.split(":", 1)[0]
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return f"{UNKNOWN_PUBLISHER_PREFIX}<no-host>"
    return host


# ---------------------------------------------------------------------------
# 时间 / 文本
# ---------------------------------------------------------------------------


def resolve_as_of(value: str | None = None) -> str:
    """解析 ``as_of``。缺省取当前时间（+08:00），统一输出 ISO 字符串。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return datetime.now(TZ_CN).replace(microsecond=0).isoformat()
    return normalize_iso_datetime(value, "as_of")


def read_text_file(path: str) -> str:
    """读取文本文件。UTF-8 优先，失败回退 GB18030（Windows 中文环境常见）。"""
    if not os.path.isfile(path):
        raise InputValidationError(f"文本文件不存在：{path}")
    for encoding in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            with open(path, "r", encoding=encoding) as fh:
                return fh.read()
        except UnicodeDecodeError:
            continue
    raise InputValidationError(f"无法解码文本文件（尝试 utf-8 / gb18030）：{path}")


def split_questions(value: str | Sequence[str] | None) -> tuple[str, ...]:
    """把调查问题拆成元组。支持 ``|`` 分隔字符串或序列。"""
    if value is None:
        return ()
    if isinstance(value, str):
        parts = [p.strip() for p in value.split("|")]
    else:
        parts = [str(p).strip() for p in value]
    return tuple(p for p in parts if p)


# ---------------------------------------------------------------------------
# TopicInput 构造
# ---------------------------------------------------------------------------


def _raw_fingerprint(*parts: Any) -> str:
    joined = "\x1f".join("" if p is None else str(p) for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def build_topic_input(
    *,
    mode: str,
    title: str | None = None,
    url: str | None = None,
    description: str | None = None,
    questions: str | Sequence[str] | None = None,
    text: str | None = None,
    text_file: str | None = None,
    as_of: str | None = None,
) -> TopicInput:
    """构造并校验一个 :class:`TopicInput`。

    纯标题 / 带链接 / 粘贴文本 / 文本文件四种模式都走这里。
    结构化 JSON 与 CSV 分别由 :mod:`manual_input` 与 :func:`parse_csv_topics` 处理。
    """
    if mode not in {
        InputMode.TITLE.value,
        InputMode.URL.value,
        InputMode.TEXT.value,
        InputMode.TEXT_FILE.value,
    }:
        raise InputValidationError(f"build_topic_input 不支持的 mode：{mode!r}")

    title = (title or "").strip() or None
    url = (url or "").strip() or None
    description = (description or "").strip() or None

    if mode == InputMode.TITLE.value and not title:
        raise InputValidationError("mode=title 时必须提供非空 title")
    if mode == InputMode.URL.value and not url:
        raise InputValidationError("mode=url 时必须提供非空 url")

    if mode in (InputMode.TEXT.value, InputMode.TEXT_FILE.value):
        if text_file:
            text = read_text_file(text_file)
        if not (text or "").strip():
            raise InputValidationError(f"mode={mode} 时必须提供非空正文")
        if not title and not url:
            # 粘贴文本没有标题时，用正文首行做标题，避免产出无标识的选题
            first_line = next(
                (ln.strip() for ln in text.splitlines() if ln.strip()), ""
            )
            if not first_line:
                raise InputValidationError("粘贴文本为空，无法推导标题")
            title = first_line[:120]

    canonical = canonicalize_url(url) if url else None
    as_of_norm = resolve_as_of(as_of)

    topic_id = stable_id(
        "tp",
        mode,
        (title or "").lower(),
        canonical or "",
        as_of_norm,
    )

    payload = _raw_fingerprint(mode, title, canonical, description, text, as_of_norm)

    return TopicInput(
        topic_id=topic_id,
        mode=mode,
        as_of=as_of_norm,
        title=title,
        source_url=canonical,
        topic_description=description,
        investigation_questions=split_questions(questions),
        raw_input_sha256=payload,
        created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
    )


# ---------------------------------------------------------------------------
# CSV 批量输入
# ---------------------------------------------------------------------------


def parse_csv_topics(path: str) -> list[TopicInput]:
    """解析 CSV 批量输入。

    必需列：``title``、``source_url``（至少一列非空）。
    可选列：``topic_description``、``investigation_questions``、``as_of``。

    任一行校验失败即整批拒绝（fail-closed），错误信息带行号。
    """
    if not os.path.isfile(path):
        raise InputValidationError(f"CSV 文件不存在：{path}")

    raw = read_text_file(path)
    reader = csv.DictReader(raw.splitlines())
    if not reader.fieldnames:
        raise InputValidationError("CSV 缺少表头")

    headers = [h.strip() for h in reader.fieldnames if h is not None]
    missing = [c for c in CSV_REQUIRED_COLUMNS if c not in headers]
    if missing:
        raise InputValidationError(
            f"CSV 缺少必需列：{', '.join(missing)}（现有列：{', '.join(headers)}）"
        )
    unknown = [h for h in headers if h not in CSV_REQUIRED_COLUMNS + CSV_OPTIONAL_COLUMNS]
    if unknown:
        raise InputValidationError(f"CSV 含未知列：{', '.join(unknown)}")

    topics: list[TopicInput] = []
    errors: list[str] = []
    for lineno, row in enumerate(reader, start=2):
        try:
            title = (row.get("title") or "").strip()
            url = (row.get("source_url") or "").strip()
            if not title and not url:
                raise InputValidationError("title 与 source_url 不能同时为空")
            mode = InputMode.URL.value if url else InputMode.TITLE.value
            topics.append(
                build_topic_input(
                    mode=mode,
                    title=title or None,
                    url=url or None,
                    description=(row.get("topic_description") or "").strip() or None,
                    questions=(row.get("investigation_questions") or "").strip() or None,
                    as_of=(row.get("as_of") or "").strip() or None,
                )
            )
        except ModelValidationError as exc:
            errors.append(f"第 {lineno} 行：{exc}")

    if errors:
        raise InputValidationError("CSV 校验失败：\n" + "\n".join(errors))
    if not topics:
        raise InputValidationError("CSV 没有任何有效数据行")
    return topics


# ---------------------------------------------------------------------------
# 统一入口
# ---------------------------------------------------------------------------


def parse_input(mode: str, **kwargs: Any) -> list[TopicInput]:
    """按模式解析输入，返回 TopicInput 列表。

    结构化 JSON 模式不在这里处理——它需要产出完整 ``TopicGraph``，
    由 :func:`tools.topic_verifier.manual_input.load_manual_bundle` 负责。
    """
    if mode == InputMode.CSV.value:
        path = kwargs.get("input") or kwargs.get("csv_path")
        if not path:
            raise InputValidationError("mode=csv 时必须提供 --input <csv 路径>")
        return parse_csv_topics(str(path))

    if mode == InputMode.JSON.value:
        raise InputValidationError(
            "mode=json 请使用 manual_input.load_manual_bundle()，它产出完整证据图"
        )

    return [
        build_topic_input(
            mode=mode,
            title=kwargs.get("title"),
            url=kwargs.get("url"),
            description=kwargs.get("description"),
            questions=kwargs.get("questions"),
            text=kwargs.get("text"),
            text_file=kwargs.get("text_file"),
            as_of=kwargs.get("as_of"),
        )
    ]
