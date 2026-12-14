"""人工粘贴与 PDF 兜底入口（T2 · B1-5）。

职责
----
把「无法自动采集 / 无法自动解析」的资料接进 Topic Verifier，并保证
**原始材料与结构化结果分开保存、分别可追溯**：

1. 接收人工粘贴的原文，连同**页码**与**条款 / 段落位置**；
2. 原文按 UTF-8 逐字节落盘到 ``raw/``（``suffix="txt"``），
   页码 / 条款写进该快照的 ``.meta.json`` 的 ``extra``；
3. 生成一条 ``tv-manual-1`` 的 ``sources[]`` 条目，交给
   :func:`~tools.topic_verifier.manual_input.load_manual_bundle` 做
   V-1–V-10 校验——**本模块不重新实现任何校验**；
4. PDF 无法解析时：PDF 快照与 ``PARSER_UNAVAILABLE`` 原样保留，
   粘贴文本另立一条 ``manual_paste`` 记录，两者用 ``pdf_record_id`` 关联。

**人工输入不等于人工审核完成。** 本模块不产生 ``HUMAN_VERIFIED``，不改
``ProofStatus``，不写 ``ReviewRecord``；等级与闸门仍由 T5 / T6 计算。

文件归属说明
------------
实施计划 §6.2 的 18 个源码文件里**没有** B1-5 的入口文件：第 4 行
``manual_input.py`` 标为 **T1**，职责是「人工模式 JSON 解析 + V-1–V-10
校验」。因此本模块是**新增**文件，而非改造 T1 文件。理由见报告 §2：

* ``manual_input.py`` 属 §6.3 的 **L2 输入**层，允许依赖只有 L0；本模块
  必须依赖 L1（``output_store``）才能落盘，若塞进 ``manual_input.py``
  会形成 L2→L1 的跨层依赖，直接违反 §6.3 的分层表；
* ``manual_input.py`` 是 T1 已验收文件（986 行），改它会牵动
  ``test_manual_input.py`` 的 1154 行 T1 断言，而任务书禁止修改既有 T1 测试；
* §2.4 的 ``tv-manual-1`` 是冻结输入格式，**不新增页码 / 条款字段**；
  页码与条款走快照元数据，格式保持原样。

分层位置：L0 + L1（``output_store``）+ L2（``manual_input``），
**单向**——``manual_input.py`` 与 ``output_store.py`` 都不 import 本模块。

占位身份（P-1 / P-2 修复，2026-11-10）
-------------------------------------
无来源 URL 的粘贴材料需要一个**不可解析**的占位 URL 才能满足
``Record.canonical_url`` 非空与 ``canonicalize_url`` 只收 http/https 的约束。

占位主机是**单标签**的 ``manual-paste``（不含 ``.``）：它不是任何可注册域名，
交给 B1-1 的 :func:`~tools.topic_verifier.publisher_registry.publisher_id_for`
会命中 ``DESIGN_V2_1_2_1`` §4.3 第 4 步「``reg`` 只有一个标签」分支，得到

* ``publisher_id = "unknown:manual-paste"``
* ``status = UNKNOWN`` / ``reason = no_registrable_domain``
* ``qualifies_as_reliable = False``（§4.4 fail-closed）

**不再使用 ``manual.invalid``**：它是合法的二标签域，B1-1 会把它判成
``SUPPORTED`` 且 ``qualifies_as_reliable = True``——等于把一个人造占位身份
伪装成真实发布者。旧域名保留在 :data:`LEGACY_MANUAL_HOST`，**只**用于
（a）拒绝用户把它当真实来源传入，（b）识别历史快照的身份迁移。

副作用：所有无 URL 的粘贴材料共享同一个 ``publisher_id``，T4 聚类会把它们
并成一个 origin ——这是**保守方向**（少算独立来源，不会虚增独立性）。

依据
----
实施计划 §4.3 第 693 行（人工粘贴入口须带原文 + 页码 + 条款/段落位置）、
§4.6（PDF 无解析不停止，但须标 ``capability_limited: ["pdf_parsing"]``）、
§7.5 D-5 / D-6（PDF 与 403 必须提供人工粘贴入口）、§9 B-1（PDF 无解析
能力的兜底方案）、§2.5 V-1–V-10。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlparse

from .input_handler import InputValidationError, canonicalize_url
from .manual_input import (
    ManualBundle,
    ManualInputError,
    RejectedItem,
    load_manual_bundle,
)
from .models import (
    TZ_CN,
    FetchStatus,
    ModelValidationError,
    parse_iso_datetime,
    stable_id,
    validate_id,
)
from .output_store import (
    OutputStore,
    OutputStoreError,
    RawSnapshot,
    make_slug,
)
from .publisher_registry import publisher_id_for

__all__ = [
    "LEGACY_MANUAL_HOST",
    "LOCATING_FIELDS",
    "MANUAL_HOST",
    "MANUAL_PUBLISHER_ID",
    "MANUAL_URL_PREFIX",
    "META_HISTORY_SUFFIX",
    "PASTE_CONTENT_TYPE",
    "PASTE_DETECTED_FORMAT",
    "PASTE_SUFFIX",
    "PDF_FAILURE_STATUSES",
    "ManualPasteError",
    "PasteBundle",
    "PasteLocator",
    "PasteMaterial",
    "PasteRejected",
    "PdfFallback",
    "build_sources_entry",
    "load_paste_bundle",
    "load_pdf_fallback",
    "make_manual_url",
    "persist_paste",
    "record_id_for_paste",
    "resolve_source",
    "run_identity",
]


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

#: 占位主机。**单标签**（不含 ``.``）→ 不是可注册域名，B1-1 判为
#: ``UNKNOWN`` / ``no_registrable_domain``（§4.3 第 4 步），不冒充真实发布者。
MANUAL_HOST = "manual-paste"
MANUAL_URL_PREFIX = "https://" + MANUAL_HOST + "/"

#: 旧占位域名（B1-5 首版）。二标签域会被 B1-1 判成 ``SUPPORTED`` 且
#: ``qualifies_as_reliable = True``，因此**只**用于拒绝用户输入与识别历史迁移，
#: 不再用于生成占位 URL。
LEGACY_MANUAL_HOST = "manual.invalid"

#: 占位 ``publisher_id``：**由 B1-1 计算**，不硬编码（P-2 修复）。
#: B1-1 的分类口径一变，这里跟着变，不会出现两份互相漂移的身份定义。
MANUAL_PUBLISHER_ID = publisher_id_for(MANUAL_URL_PREFIX)

#: 粘贴原文的落盘格式。``txt`` 通过 ``output_store`` 的 ``_SAFE_SUFFIX_RE``。
PASTE_SUFFIX = "txt"
PASTE_CONTENT_TYPE = "text/plain; charset=utf-8"
PASTE_DETECTED_FORMAT = "text"

#: PDF 快照的落盘格式。
PDF_SUFFIX = "pdf"
PDF_CONTENT_TYPE = "application/pdf"
PDF_DETECTED_FORMAT = "pdf"

#: 每条粘贴材料在 ``processed/`` 下的定位索引名后缀。
LOCATOR_NAME_SUFFIX = "-locator"

#: 被覆盖前留档的历史 ``raw`` 元数据文件名后缀（``processed/`` 下，
#: 内容哈希命名 → 天然追加不覆盖）。
META_HISTORY_SUFFIX = "-meta-history"

#: 参与「定位冲突」判定的 ``extra`` 字段。四项任一不同，就说明同一
#: ``record_id`` 下出现了**不同的定位**，旧 meta 必须留档后再覆盖。
LOCATING_FIELDS: tuple[str, ...] = ("page", "clause", "source_note", "source_url")

#: PDF 兜底允许携带的状态：**只允许失败态**。
#: 出现 ``ok`` / ``extract_partial`` 即视为「把无法解析伪装成解析成功」，
#: 直接拒绝——这是 §4.3 / §六 的硬约束，不是可配置项。
PDF_FAILURE_STATUSES: frozenset[str] = frozenset(
    {
        FetchStatus.PARSER_UNAVAILABLE.value,
        FetchStatus.UNSUPPORTED_FORMAT.value,
        FetchStatus.FETCH_BLOCKED.value,
        FetchStatus.TIMEOUT.value,
    }
)

#: ``publisher_origin`` 的三种取值，写进快照 ``extra`` 供审计。
_ORIGIN_DECLARED = "declared"
_ORIGIN_DERIVED = "derived"
_ORIGIN_SYNTHESIZED = "synthesized"


# ---------------------------------------------------------------------------
# 异常
# ---------------------------------------------------------------------------


class ManualPasteError(ValueError):
    """人工粘贴入口的整体失败（无法继续，必须让调用方看到）。"""


class PasteRejected(ManualPasteError):
    """单条粘贴材料被拒绝（V-10 风格：拒绝该条，不影响其余条目）。"""

    def __init__(self, item_id: str | None, reason: str) -> None:
        super().__init__(reason)
        self.item_id = item_id
        self.reason = reason


# ---------------------------------------------------------------------------
# 输入：一条人工粘贴材料
# ---------------------------------------------------------------------------


def _host_of(url: str) -> str:
    return (urlparse(url).netloc or "").lower().split(":")[0]


def _is_reserved_manual_host(host: str) -> bool:
    """``host`` 是否落在人工占位命名空间（含子域与旧域名）。

    子域也必须挡：``a.manual.invalid`` 会被 B1-1 归到注册域
    ``manual.invalid`` 并判为 ``SUPPORTED``，等于绕开占位身份直接冒充
    真实发布者。占位命名空间是**保留**的，不接受任何用户输入。
    """
    if not host:
        return False
    for reserved in (MANUAL_HOST, LEGACY_MANUAL_HOST):
        if host == reserved or host.endswith("." + reserved):
            return True
    return False


def _opt_text(value: Any, field_name: str) -> str | None:
    """可选文本：只裁首尾空白，内部原样保留（与 ``manual_input`` 同口径）。"""
    if value is None:
        return None
    if not isinstance(value, str):
        raise PasteRejected(None, f"{field_name} 必须是字符串，得到 {type(value).__name__}")
    text = value.strip()
    return text or None


@dataclass(frozen=True)
class PasteMaterial:
    """一条人工粘贴材料。

    ``text`` 是**逐字节**落盘的原文，本模块不做任何归一化（不折空白、不改
    标点、不改大小写）——V-1 要求 ``span`` 是原文的**严格子串**，任何
    归一化都会让证据失去可回溯性。
    """

    #: 粘贴的原文。必填，且 ``strip()`` 后不能为空。
    text: str
    #: 来源 URL。可缺省；缺省时使用 :data:`MANUAL_URL_PREFIX` 占位。
    source_url: str | None = None
    #: 来源说明（机构名、文件编号、访谈对象等）。无 URL 时它是来源身份。
    source_note: str | None = None
    #: 页码。整数或字符串（``"3"``、``"3-5"``、``"xii"`` 都接受）。
    page: int | str | None = None
    #: 条款 / 段落位置（如 ``"§2.1"``、``"第 4 段"``、``"Art. 7(2)"``）。
    clause: str | None = None
    #: 标题，用于 ``Record.title`` 与 ``sources[]``。
    title: str = ""
    #: 发布时间。交给 ``manual_input`` 做 V-7 校验。
    published: str | None = None
    #: 显式 publisher_id。缺省时按来源 URL 归一化；无 URL 则走占位身份
    #: ``unknown:manual-paste``（由 B1-1 计算，非硬编码）。
    publisher_id: str | None = None
    #: 需要锚定的原文片段。每个都必须是 ``text`` 的严格子串（V-1）。
    spans: tuple[str, ...] = ()
    #: PDF 兜底：这条粘贴文本来自哪个 PDF 记录。
    pdf_record_id: str | None = None

    def __post_init__(self) -> None:
        # -- 原文 ---------------------------------------------------------
        if not isinstance(self.text, str):
            raise PasteRejected(
                None, f"text 必须是字符串，得到 {type(self.text).__name__}"
            )
        if not self.text.strip():
            # KL-B1-2-b 的人工侧对应约束：空正文不得作为有效证据进入流程。
            raise PasteRejected(
                None, "text 不能为空——人工粘贴必须带原文，空正文不得冒充已获取内容"
            )

        # -- 来源 URL -----------------------------------------------------
        url = _opt_text(self.source_url, "source_url")
        if url is not None:
            try:
                url = canonicalize_url(url)
            except InputValidationError as exc:
                raise PasteRejected(None, f"source_url 非法：{exc}") from exc
            if _is_reserved_manual_host(_host_of(url)):
                raise PasteRejected(
                    None,
                    f"source_url 不得使用保留域名 {MANUAL_HOST} / {LEGACY_MANUAL_HOST}"
                    "（该命名空间专用于「无来源 URL」的占位，混用会破坏可追溯性，"
                    "也会把占位身份冒充成真实发布者）",
                )
        object.__setattr__(self, "source_url", url)

        # -- 其余可选文本 -------------------------------------------------
        object.__setattr__(self, "source_note", _opt_text(self.source_note, "source_note"))
        object.__setattr__(self, "clause", _opt_text(self.clause, "clause"))
        object.__setattr__(self, "published", _opt_text(self.published, "published"))
        title = self.title
        if not isinstance(title, str):
            raise PasteRejected(None, "title 必须是字符串")
        object.__setattr__(self, "title", title.strip())

        pid = _opt_text(self.publisher_id, "publisher_id")
        object.__setattr__(self, "publisher_id", pid)

        # -- 页码 ---------------------------------------------------------
        page = self.page
        if page is not None:
            if isinstance(page, bool) or not isinstance(page, (int, str)):
                raise PasteRejected(
                    None, f"page 必须是整数或字符串，得到 {type(page).__name__}"
                )
            if isinstance(page, int):
                if page < 1:
                    raise PasteRejected(None, f"page 必须 ≥ 1，得到 {page}")
                page = str(page)
            else:
                page = page.strip() or None
        object.__setattr__(self, "page", page)

        # -- 锚定片段（V-1） ----------------------------------------------
        raw_spans: Sequence[Any] = self.spans or ()
        spans: list[str] = []
        for span in raw_spans:
            if not isinstance(span, str) or not span.strip():
                raise PasteRejected(None, "spans 不能包含空片段或非字符串")
            if span not in self.text:
                raise PasteRejected(
                    None,
                    f"span 不是粘贴原文的严格子串（V-1）：{span[:40]!r}",
                )
            spans.append(span)
        object.__setattr__(self, "spans", tuple(spans))

        # -- PDF 关联 -----------------------------------------------------
        if self.pdf_record_id is not None:
            try:
                rid = validate_id(str(self.pdf_record_id), "pdf_record_id")
            except ModelValidationError as exc:
                raise PasteRejected(None, f"pdf_record_id 非法：{exc}") from exc
            object.__setattr__(self, "pdf_record_id", rid)

        # -- 来源身份：三者至少有一个 -------------------------------------
        if not self.source_key:
            raise PasteRejected(
                None,
                "缺少来源身份：source_url / source_note / title 至少要有一个，"
                "否则无法确定这条材料来自哪里，也无法生成稳定的 record_id",
            )

    # -- 派生键 -----------------------------------------------------------

    @property
    def source_key(self) -> str:
        """来源身份的优先级：URL > 来源说明 > 标题。"""
        return self.source_url or self.source_note or self.title or ""

    @property
    def page_key(self) -> str:
        return "" if self.page is None else str(self.page)

    @property
    def clause_key(self) -> str:
        return self.clause or ""

    @property
    def locator_label(self) -> str:
        """人类可读的定位标签，如 ``p.3 §2.1``。仅用于报告与日志。"""
        parts = []
        if self.page is not None:
            parts.append(f"p.{self.page}")
        if self.clause:
            parts.append(self.clause)
        return " ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "source_url": self.source_url,
            "source_note": self.source_note,
            "page": self.page,
            "clause": self.clause,
            "title": self.title,
            "published": self.published,
            "publisher_id": self.publisher_id,
            "spans": list(self.spans),
            "pdf_record_id": self.pdf_record_id,
        }


# ---------------------------------------------------------------------------
# 输出：定位信息
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PasteLocator:
    """一条粘贴材料的落盘定位信息。

    页码与条款**不在** ``tv-manual-1`` 里（§2.4 无该字段），而是：
    ① 写进原始快照 ``.meta.json`` 的 ``extra``；② 另存一份
    ``processed/<record_id>-locator__<sha12>.json`` 便于一次读取。
    """

    record_id: str
    url: str
    publisher_id: str
    publisher_origin: str
    raw_path: str
    raw_sha256: str
    text_length: int
    page: str | None = None
    clause: str | None = None
    source_note: str | None = None
    source_url: str | None = None
    title: str = ""
    pdf_record_id: str | None = None
    spans: tuple[tuple[str, int, int], ...] = ()
    #: 审计用：定位索引文件路径。**不参与**内容哈希，也不写进索引自身。
    locator_path: str = ""
    #: 审计用：因定位信息不同、在 ``raw`` meta 被覆盖前留档的历史元数据路径。
    #: 与 ``locator_path`` 同理，**不参与**内容哈希，也不写进索引自身——
    #: 否则重复导入会因为留档列表变化而反复产生新的索引文件。
    superseded_meta_paths: tuple[str, ...] = ()

    def offset_of(self, span: str) -> tuple[int, int] | None:
        """返回 ``span`` 在原文中的 ``(start, end)``；未登记则 ``None``。"""
        for text, start, end in self.spans:
            if text == span:
                return (start, end)
        return None

    @property
    def locator_label(self) -> str:
        parts = []
        if self.page:
            parts.append(f"p.{self.page}")
        if self.clause:
            parts.append(self.clause)
        return " ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "url": self.url,
            "publisher_id": self.publisher_id,
            "publisher_origin": self.publisher_origin,
            "raw_path": self.raw_path,
            "raw_sha256": self.raw_sha256,
            "text_length": self.text_length,
            "page": self.page,
            "clause": self.clause,
            "source_note": self.source_note,
            "source_url": self.source_url,
            "title": self.title,
            "pdf_record_id": self.pdf_record_id,
            "spans": [
                {"text": t, "start": s, "end": e} for t, s, e in self.spans
            ],
            "locator_label": self.locator_label,
        }


@dataclass(frozen=True)
class PdfFallback:
    """PDF 兜底结果：原始 PDF 与粘贴文本是**两条独立记录**。"""

    pdf_record_id: str
    pdf_snapshot: RawSnapshot | None
    parser_status: str
    locator: PasteLocator

    def capability_limited(self) -> list[str]:
        """§4.6：PDF 无解析时必须显式标注的能力缺口。"""
        return ["pdf_parsing"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "pdf_record_id": self.pdf_record_id,
            "pdf_snapshot_path": "" if self.pdf_snapshot is None else str(self.pdf_snapshot.path),
            "pdf_snapshot_sha256": "" if self.pdf_snapshot is None else self.pdf_snapshot.sha256,
            "parser_status": self.parser_status,
            "pasted_record_id": self.locator.record_id,
            "capability_limited": self.capability_limited(),
            "locator": self.locator.to_dict(),
        }


@dataclass
class PasteBundle:
    """一次人工粘贴导入的结果。"""

    locators: list[PasteLocator] = field(default_factory=list)
    bundle: ManualBundle | None = None
    rejected_items: list[RejectedItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    as_of: str = ""
    slug: str = ""
    #: 已写入 ``processed/`` 的 ``Record`` 路径（审计用）。
    processed_paths: list[str] = field(default_factory=list)

    def locator_for(self, record_id: str) -> PasteLocator | None:
        for locator in self.locators:
            if locator.record_id == record_id:
                return locator
        return None

    def offset_for(self, record_id: str, span: str) -> tuple[int, int] | None:
        locator = self.locator_for(record_id)
        return None if locator is None else locator.offset_of(span)

    def all_rejected(self) -> list[RejectedItem]:
        """粘贴层拒绝 + 校验层拒绝（V-10 要求全量可见，不得静默丢弃）。"""
        items = list(self.rejected_items)
        if self.bundle is not None:
            items.extend(self.bundle.rejected_items)
        return items

    @property
    def has_rejections(self) -> bool:
        return bool(self.all_rejected())

    def summary(self) -> dict[str, Any]:
        return {
            "as_of": self.as_of,
            "slug": self.slug,
            "pasted_count": len(self.locators),
            "processed_count": len(self.processed_paths),
            "rejected_count": len(self.all_rejected()),
            "warning_count": len(self.warnings),
            "locators": [loc.to_dict() for loc in self.locators],
            "rejected_items": [r.to_dict() for r in self.all_rejected()],
            "warnings": list(self.warnings),
            "graph": None if self.bundle is None else self.bundle.graph.stats(),
        }


# ---------------------------------------------------------------------------
# 身份与来源解析
# ---------------------------------------------------------------------------


def make_manual_url(record_id: str) -> str:
    """``https://manual-paste/<record_id>`` —— 单标签占位 URL。

    单标签主机不是可注册域名，交给 B1-1 必然得到 ``unknown:manual-paste``
    （§4.3 第 4 步），因此这条 URL **不会**被误认为真实来源。
    """
    rid = validate_id(str(record_id), "record_id")
    return MANUAL_URL_PREFIX + rid


def record_id_for_paste(material: PasteMaterial) -> str:
    """确定性 ``record_id``：由「来源身份 + 页码 + 条款」决定，**不含正文**。

    正文不进 ID 的理由：同一位置的原文改错别字后仍应是同一条记录，
    内容变化由 ``output_store`` 的「内容变 → 新文件、旧文件不覆盖」表达。
    """
    if not isinstance(material, PasteMaterial):
        raise ManualPasteError(
            f"record_id_for_paste 需要 PasteMaterial，得到 {type(material).__name__}"
        )
    return stable_id(
        "rc", "manual", material.source_key, material.page_key, material.clause_key
    )


def resolve_source(
    material: PasteMaterial, record_id: str
) -> tuple[str, str, str]:
    """解析 ``(url, publisher_id, publisher_origin)``。

    * 有来源 URL → ``publisher_id_for(url)``（**B1-1 口径**，D-2 裁决），
      不是 T1 的弱 ``normalize_publisher_id``；
    * 无来源 URL → 占位 URL，且 ``publisher_id`` **同样交给
      ``publisher_id_for`` 计算**（不硬编码常量，P-2）：占位主机是单标签，
      B1-1 会给出 ``unknown:manual-paste`` / ``UNKNOWN`` /
      ``qualifies_as_reliable = False``；
    * 显式 ``publisher_id`` 优先，``publisher_origin="declared"``。
    """
    url = material.source_url or make_manual_url(record_id)
    if material.publisher_id:
        publisher = material.publisher_id
        origin = _ORIGIN_DECLARED
    elif material.source_url:
        publisher = publisher_id_for(material.source_url)
        origin = _ORIGIN_DERIVED
    else:
        # 占位 URL 同样过 B1-1：单标签主机 → unknown:manual-paste。
        publisher = publisher_id_for(url)
        origin = _ORIGIN_SYNTHESIZED
    return url, publisher, origin


# ---------------------------------------------------------------------------
# 落盘
# ---------------------------------------------------------------------------


def _locating_tuple(extra: Mapping[str, Any]) -> tuple[Any, ...]:
    """取出参与「定位冲突」判定的四个字段。"""
    return tuple(extra.get(name) for name in LOCATING_FIELDS)


def _preserve_superseded_meta(
    store: OutputStore,
    as_of: Any,
    slug: Any,
    *,
    record_id: str,
    content_sha256: str,
    incoming_extra: Mapping[str, Any],
    incoming_url: str,
    incoming_publisher: str,
) -> tuple[list[str], dict[str, str], bool]:
    """在 ``raw/*.meta.json`` 被**同内容**覆盖前，把旧定位留档到 ``processed/``。

    R-A2 的根因：``output_store.save_raw`` 的文件名是
    ``<record_id>__<内容哈希前12位>.<ext>``，**元数据不参与哈希**。因此
    「同一 ``record_id`` + 同一原文 + 不同定位」会命中同一个 meta 路径，
    旧 meta 被新 meta 直接替换——这是不可逆的信息替换。

    本模块不改 ``output_store``（那会动 B1-4 已验收的命名语义），改为
    **覆盖前留档**：旧 meta 原样写进
    ``processed/<record_id>-meta-history__<sha12>.json``。``save_json`` 的名字
    里带内容哈希，所以这份留档天然是追加不覆盖的，重复导入不会增生。

    返回 ``(留档路径, 身份迁移信息, 是否已有留档记录)``：

    * 留档路径：本次新写的历史 meta 文件；
    * 身份迁移信息：占位 URL / publisher_id 发生变化时的旧值，写进新 meta 的
      ``identity_migration``，让「占位身份迁移」这件事显式可见而不是静默替换；
    * 是否已有留档记录：承接上一次的标记，保证重复导入的新 meta 稳定。
    """
    incoming_locating = _locating_tuple(incoming_extra)
    preserved: list[str] = []
    migration: dict[str, str] = {}
    prior_supersede = False

    for meta in store.load_raw_meta(as_of, slug, record_id):
        if str(meta.get("sha256") or "") != content_sha256:
            # 内容不同 → 落在不同文件名，不会覆盖，无需留档。
            continue
        extra = meta.get("extra") or {}
        if _locating_tuple(extra) != incoming_locating:
            payload = {
                "record_id": record_id,
                "reason": (
                    "同一 record_id 与同一原文内容下，定位信息（页码 / 条款 / "
                    "来源说明 / 来源 URL）与本次导入不同：旧 raw 元数据在覆盖前"
                    "留档，避免历史定位信息被静默替换"
                ),
                "superseded_locator_label": str(incoming_extra.get("locator_label") or ""),
                "meta": meta,
            }
            preserved.append(
                str(
                    store.save_json(
                        as_of,
                        slug,
                        name=record_id + META_HISTORY_SUFFIX,
                        payload=payload,
                    )
                )
            )
        if extra.get("supersedes_prior_meta"):
            prior_supersede = True
        carried = extra.get("identity_migration")
        if isinstance(carried, Mapping):
            for key, value in carried.items():
                migration.setdefault(str(key), str(value))
        old_url = str(meta.get("url") or "")
        if old_url and old_url != incoming_url:
            migration["prior_url"] = old_url
        old_publisher = str(meta.get("publisher_id") or "")
        if old_publisher and old_publisher != incoming_publisher:
            migration["prior_publisher_id"] = old_publisher

    return preserved, migration, prior_supersede


def persist_paste(
    store: OutputStore,
    as_of: Any,
    slug: Any,
    material: PasteMaterial,
) -> PasteLocator:
    """把一条粘贴材料落到 ``raw/`` 与 ``processed/``，返回定位信息。

    原文按 UTF-8 编码后**逐字节**写入（``output_store.save_raw`` 不做任何
    改写）；页码 / 条款 / 来源说明写进该快照 ``.meta.json`` 的 ``extra``，
    与原始内容同一文件名主干，天然关联。

    定位信息被覆盖前会先留档（见 :func:`_preserve_superseded_meta`），
    因此「同一原文 + 不同页码 / 条款 / 来源说明」不会静默丢失历史。

    失败（目录不可写、磁盘满等）抛 :class:`~tools.topic_verifier.output_store.OutputStoreError`，
    由调用方按「单条失败不影响其余」处理。
    """
    if not isinstance(material, PasteMaterial):
        raise ManualPasteError(
            f"persist_paste 需要 PasteMaterial，得到 {type(material).__name__}"
        )
    for name in ("load_raw_meta", "save_json", "save_raw"):
        if not hasattr(store, name):
            raise ManualPasteError(f"store 缺少 {name}()，不是可用的 OutputStore")

    record_id = record_id_for_paste(material)
    url, publisher, origin = resolve_source(material, record_id)
    data = material.text.encode("utf-8")
    spans = tuple(
        (span, start, start + len(span))
        for span, start in ((s, material.text.find(s)) for s in material.spans)
    )

    extra: dict[str, Any] = {
        "origin": FetchStatus.MANUAL_PASTE.value,
        "fetch_status": FetchStatus.MANUAL_PASTE.value,
        "page": material.page,
        "clause": material.clause,
        "locator_label": material.locator_label,
        "source_note": material.source_note,
        "source_url": material.source_url,
        "publisher_origin": origin,
        "pdf_record_id": material.pdf_record_id,
        "text_length": len(material.text),
        "spans": [{"text": t, "start": s, "end": e} for t, s, e in spans],
        "note": (
            "人工粘贴材料：非自动抓取、非自动解析。fetch_status=manual_paste，"
            "不得视为 AI 自动验证结果。"
        ),
    }

    superseded, migration, prior_supersede = _preserve_superseded_meta(
        store,
        as_of,
        slug,
        record_id=record_id,
        content_sha256=hashlib.sha256(data).hexdigest(),
        incoming_extra=extra,
        incoming_url=url,
        incoming_publisher=publisher,
    )
    if superseded or prior_supersede:
        extra["supersedes_prior_meta"] = True
    if migration:
        extra["identity_migration"] = migration

    snapshot = store.save_raw(
        as_of,
        slug,
        record_id=record_id,
        data=data,
        suffix=PASTE_SUFFIX,
        url=url,
        final_url=url,
        publisher_id=publisher,
        content_type=PASTE_CONTENT_TYPE,
        detected_format=PASTE_DETECTED_FORMAT,
        extra=extra,
    )

    locator = PasteLocator(
        record_id=record_id,
        url=url,
        publisher_id=publisher,
        publisher_origin=origin,
        raw_path=str(snapshot.path),
        raw_sha256=snapshot.sha256,
        text_length=len(material.text),
        page=material.page,
        clause=material.clause,
        source_note=material.source_note,
        source_url=material.source_url,
        title=material.title,
        pdf_record_id=material.pdf_record_id,
        spans=spans,
        superseded_meta_paths=tuple(superseded),
    )
    index_path = store.save_json(
        as_of,
        slug,
        name=record_id + LOCATOR_NAME_SUFFIX,
        payload=locator.to_dict(),
    )
    return replace(locator, locator_path=str(index_path))


# ---------------------------------------------------------------------------
# payload 构造
# ---------------------------------------------------------------------------


def build_sources_entry(material: PasteMaterial, locator: PasteLocator) -> dict[str, Any]:
    """生成 ``tv-manual-1`` 的 ``sources[]`` 条目（§2.4 字段，不新增）。"""
    entry: dict[str, Any] = {
        "record_id": locator.record_id,
        "url": locator.url,
        "publisher_id": locator.publisher_id,
        "fetch_status": FetchStatus.MANUAL_PASTE.value,
        "raw_text": material.text,
        # 与 Record.__post_init__ 用同一个 sha256 口径（UTF-8 字节），
        # 因此这条声明值不会与模型重算值冲突。
        "raw_text_sha256": locator.raw_sha256,
        "content_type": PASTE_CONTENT_TYPE,
        "title": material.title,
    }
    if material.published:
        entry["published"] = material.published
    return entry


def run_identity(payload: Mapping[str, Any]) -> tuple[str, str]:
    """从 payload 的 ``topic`` 推导 ``(as_of=YYYY-MM-DD, slug)``。

    仅作便利函数：调用方若已明确 ``as_of`` / ``slug`` 就应直接传，
    不要用本函数覆盖——两者决定落盘目录，必须由调用方掌握。
    """
    if not isinstance(payload, Mapping):
        raise ManualPasteError("payload 必须是 JSON 对象")
    topic = payload.get("topic")
    if not isinstance(topic, Mapping):
        raise ManualPasteError("$.topic 必须是对象，无法推导 as_of / slug")

    raw_as_of = topic.get("as_of")
    if raw_as_of in (None, ""):
        as_of = datetime.now(TZ_CN).date().isoformat()
    else:
        try:
            as_of = parse_iso_datetime(str(raw_as_of), "topic.as_of").date().isoformat()
        except ModelValidationError as exc:
            raise ManualPasteError(f"$.topic.as_of 非法：{exc}") from exc

    label = str(topic.get("title") or "").strip() or str(topic.get("source_url") or "").strip()
    return as_of, make_slug(label)


def _coerce_material(item: Any, path: str) -> PasteMaterial:
    """把 ``PasteMaterial`` 或 mapping 统一成 ``PasteMaterial``（条目级隔离用）。"""
    if isinstance(item, PasteMaterial):
        return item
    if not isinstance(item, Mapping):
        raise PasteRejected(None, f"{path} 必须是 PasteMaterial 或对象")
    allowed = {
        "text",
        "source_url",
        "source_note",
        "page",
        "clause",
        "title",
        "published",
        "publisher_id",
        "spans",
        "pdf_record_id",
    }
    unknown = sorted(set(item) - allowed)
    if unknown:
        # 拒绝未知字段而不是静默忽略：拼错的键（如 "pgae"）静默丢弃会让
        # 页码看起来「保存了」其实没保存。
        raise PasteRejected(None, f"{path} 含未知字段：{', '.join(unknown)}")
    if "text" not in item:
        raise PasteRejected(None, f"{path}.text 为必填字段")
    return PasteMaterial(
        text=item.get("text"),  # type: ignore[arg-type]
        source_url=item.get("source_url"),
        source_note=item.get("source_note"),
        page=item.get("page"),
        clause=item.get("clause"),
        title=item.get("title") or "",
        published=item.get("published"),
        publisher_id=item.get("publisher_id"),
        spans=tuple(item.get("spans") or ()),
        pdf_record_id=item.get("pdf_record_id"),
    )


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def load_paste_bundle(
    store: OutputStore,
    *,
    payload: Mapping[str, Any],
    materials: Iterable[PasteMaterial | Mapping[str, Any]],
    as_of: Any | None = None,
    slug: Any | None = None,
) -> PasteBundle:
    """把人工粘贴材料接进一份 ``tv-manual-1`` payload 并完成校验。

    流程：**先落盘，后校验**。

    顺序理由：原文是人工提供的、不可再生的材料；若因为 ``claims`` 写错就让
    它连快照都没留下，等于用一次校验失败抹掉了唯一的原始材料。因此即使
    :func:`~tools.topic_verifier.manual_input.load_manual_bundle` 抛错，
    原始粘贴也已安全落在 ``raw/`` 里，可用 ``list_raw()`` 找回。

    单条失败隔离（V-10 / 需求「单条输入失败不能无提示丢弃其他合法输入」）：

    * 某条材料非法 / 落盘失败 → 记入 ``rejected_items``，继续处理下一条；
    * ``record_id`` 与已有 ``sources[]`` 撞车 → 拒绝该条（不静默覆盖）；
    * **全部未能落盘** → 抛 :class:`ManualPasteError`（绝不静默返回空结果）。
    """
    if not isinstance(payload, Mapping):
        raise ManualPasteError("payload 必须是 JSON 对象")

    data: dict[str, Any] = dict(payload)
    existing = data.get("sources")
    if existing is not None and not isinstance(existing, (list, tuple)):
        raise ManualPasteError("$.sources 必须是数组")
    sources: list[Any] = [dict(s) if isinstance(s, Mapping) else s for s in (existing or [])]
    used_ids = {
        str(s.get("record_id"))
        for s in sources
        if isinstance(s, Mapping) and s.get("record_id")
    }

    resolved_as_of, resolved_slug = (
        (as_of, slug) if as_of is not None and slug is not None else run_identity(data)
    )

    locators: list[PasteLocator] = []
    rejected: list[RejectedItem] = []
    warnings: list[str] = []
    items = list(materials)
    persisted = 0

    for idx, item in enumerate(items):
        path = f"$.materials[{idx}]"
        try:
            material = _coerce_material(item, path)
        except PasteRejected as exc:
            rejected.append(RejectedItem("paste", exc.item_id, path, exc.reason))
            continue

        try:
            locator = persist_paste(store, resolved_as_of, resolved_slug, material)
        except PasteRejected as exc:
            rejected.append(RejectedItem("paste", exc.item_id, path, exc.reason))
            continue
        except (OutputStoreError, OSError) as exc:
            rejected.append(
                RejectedItem(
                    "paste",
                    None,
                    path,
                    f"原始粘贴材料落盘失败：{exc}",
                )
            )
            continue

        persisted += 1
        if locator.record_id in used_ids:
            rejected.append(
                RejectedItem(
                    "paste",
                    locator.record_id,
                    path,
                    f"record_id={locator.record_id} 与已有 sources[] 条目冲突，"
                    "拒绝覆盖（原始材料已落盘，可用 list_raw() 取回）",
                )
            )
            continue

        used_ids.add(locator.record_id)
        sources.append(build_sources_entry(material, locator))
        locators.append(locator)
        if material.page is None and material.clause is None:
            warnings.append(
                f"{path}: 未提供页码或条款位置（record_id={locator.record_id}），"
                "定位只能到整篇文本"
            )

    if items and not persisted:
        # 一条都没落盘 → 说明是输入全错或目录不可用，必须让调用方看到。
        # 注意判据是「落盘数」而不是「进 graph 数」：record_id 撞车属于
        # **已落盘但未入 payload**，原始材料没丢，不应因此中断整批。
        raise ManualPasteError(
            f"{len(items)} 条人工粘贴材料全部未能落盘，"
            f"拒绝继续（首个原因：{rejected[0].reason if rejected else '未知'}）"
        )

    data["sources"] = sources
    try:
        bundle = load_manual_bundle(data)
    except ManualInputError as exc:
        saved = "\n  ".join(f"{loc.record_id} → {loc.raw_path}" for loc in locators)
        tail = f"\n原始粘贴材料已落盘，不会因校验失败而丢失：\n  {saved}" if saved else ""
        raise ManualPasteError(f"人工输入校验失败：{exc}{tail}") from exc

    # §四 3：结构化结果单独保存。只落「真正进了 graph」的记录——被拒绝的
    # 条目不写 processed/，否则会与「已接受」混淆。单条失败不影响其余，
    # 全部失败由 save_records 抛 OutputWriteError（D-10 不得静默丢弃）。
    accepted = [
        bundle.graph.records[loc.record_id]
        for loc in locators
        if loc.record_id in bundle.graph.records
    ]
    saved_paths, failed = store.save_records(resolved_as_of, resolved_slug, accepted)
    processed_paths = [str(p) for p in saved_paths]
    if failed:
        warnings.append(
            "部分记录未能写入 processed/："
            + "; ".join(f"{rid}: {err}" for rid, err in failed)
        )

    return PasteBundle(
        locators=locators,
        bundle=bundle,
        rejected_items=rejected,
        warnings=warnings + list(bundle.warnings),
        as_of=str(resolved_as_of),
        slug=str(resolved_slug),
        processed_paths=processed_paths,
    )


def load_pdf_fallback(
    store: OutputStore,
    as_of: Any,
    slug: Any,
    *,
    pdf_record_id: str,
    material: PasteMaterial | Mapping[str, Any],
    pdf_bytes: bytes | None = None,
    parser_status: str | None = None,
    pdf_url: str = "",
    pdf_publisher_id: str = "",
) -> PdfFallback:
    """PDF 无法解析时的兜底：**保留 PDF 快照，粘贴文本另立记录**。

    硬约束（§六）：

    1. ``parser_status`` 只允许失败态（:data:`PDF_FAILURE_STATUSES`）；
       传 ``ok`` / ``extract_partial`` 直接拒绝——那等于把无法解析
       伪装成解析成功。
    2. 粘贴文本与 PDF 用**不同** ``record_id``、**不同**后缀落盘，
       因此不会互相覆盖。
    3. PDF 快照的 ``extra.parser_status`` 保持原值，粘贴快照的
       ``extra.pdf_record_id`` 指回 PDF ——两种来源可分别追溯。
    """
    status = parser_status or FetchStatus.PARSER_UNAVAILABLE.value
    if status not in {s.value for s in FetchStatus}:
        raise ManualPasteError(f"parser_status 非法：{status!r}")
    if status not in PDF_FAILURE_STATUSES:
        raise ManualPasteError(
            f"parser_status={status!r} 不可用于 PDF 兜底："
            "PDF 兜底只能标记失败态，不得把无法解析改写为解析成功"
            f"（允许：{', '.join(sorted(PDF_FAILURE_STATUSES))}）"
        )

    try:
        pdf_id = validate_id(str(pdf_record_id), "pdf_record_id")
    except ModelValidationError as exc:
        raise ManualPasteError(f"pdf_record_id 非法：{exc}") from exc

    parsed = _coerce_material(material, "$.material")
    if parsed.pdf_record_id and parsed.pdf_record_id != pdf_id:
        raise PasteRejected(
            parsed.pdf_record_id,
            f"material.pdf_record_id={parsed.pdf_record_id} 与参数 "
            f"pdf_record_id={pdf_id} 不一致",
        )
    parsed = replace(parsed, pdf_record_id=pdf_id)

    snapshot: RawSnapshot | None = None
    if pdf_bytes is not None:
        if not isinstance(pdf_bytes, (bytes, bytearray)):
            raise ManualPasteError(
                f"pdf_bytes 必须是 bytes，得到 {type(pdf_bytes).__name__}"
            )
        snapshot = store.save_raw(
            as_of,
            slug,
            record_id=pdf_id,
            data=bytes(pdf_bytes),
            suffix=PDF_SUFFIX,
            url=str(pdf_url or ""),
            final_url=str(pdf_url or ""),
            publisher_id=str(pdf_publisher_id or ""),
            content_type=PDF_CONTENT_TYPE,
            detected_format=PDF_DETECTED_FORMAT,
            extra={
                "origin": "pdf_snapshot",
                "parser_status": status,
                "note": (
                    "PDF 原始字节快照。本机无 PDF 解析能力，"
                    "自动解析状态保持失败态，原文由人工粘贴补齐。"
                ),
            },
        )
    elif not store.list_raw(as_of, slug, pdf_id):
        raise ManualPasteError(
            f"未找到 pdf_record_id={pdf_id} 的原始快照，且未提供 pdf_bytes："
            "无法证明 PDF 原始材料存在，拒绝建立兜底关联"
        )

    locator = persist_paste(store, as_of, slug, parsed)
    if locator.record_id == pdf_id:
        raise ManualPasteError(
            f"粘贴记录与 PDF 记录的 record_id 相同（{pdf_id}），"
            "会互相覆盖，拒绝"
        )
    return PdfFallback(
        pdf_record_id=pdf_id,
        pdf_snapshot=snapshot,
        parser_status=status,
        locator=locator,
    )
