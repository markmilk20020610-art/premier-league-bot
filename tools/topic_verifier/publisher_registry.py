"""发布者注册与规范化（T2 · B1-1）。

职责
----
把任意 URL / 主机名映射为**稳定**的 ``publisher_id``；无法确定时一律
fail-closed 给出 ``unknown:<host>``，绝不猜测归并。

依据
----
* ``DESIGN_V2_1_2_1`` §4.3（规范化算法）、§4.4（UNKNOWN 表示）、
  §4.5（后缀数据与版本）、§4.6（PA-1–PA-4 / PS-1–PS-6 用例）。
  ``DESIGN_V2_1_2_2`` 第 787 行明确「公共后缀 fail-closed（PS-1–PS-6）
  ✅ 继承，未改」，故语义以 V2.1.2.1 §4 为准。
* ``IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL`` §6.2 第 7 行（文件职责：
  ``PUBLISHER_ALIAS_REGISTRY``、公共后缀校验、``normalize_publisher()``）、
  §5 T2 验收标准 ⑦（``sport.example.co.za`` → ``unknown:*`` 而非 ``co.za``）。

分层约束
--------
§6.3 把本模块列在 **L0 基础（仅标准库）**，因此**不导入** ``evidence.py``
与 ``models.py``。可注册域名抽取按 ``evidence.extract_domain`` 的语义本地
实现（多级后缀表同为 7 项），其退化结果由 §4.3 第 5/6 步的 fail-closed
校验兜住——这正是 PS-1–PS-4 要验证的路径。

硬约束
------
* **纯函数**：同一输入永远得到同一结果，不依赖调用顺序、不依赖当前时间。
* **无全局可变状态**：注册表以 ``MappingProxyType`` 暴露，构造后不可改。
* **无网络 / 无 AI / 无 Telegram / 无第三方依赖**。

``publisher_id`` 的取值空间（三条互斥规则）
-------------------------------------------
1. 已注册且可识别 → 注册表登记的规范域名（如 ``bbc.co.uk``）；
2. 可识别但未注册 → 可注册域名本身（如 ``skysports.com``）；
3. 无法确定 → ``unknown:<原始 host>``（每个 host 独立，永不合并）。

规则 3 是 §4.4 的硬要求：若所有 UNKNOWN 共享同一 ID，``ML-6`` 会跨未知
站点误触发，``publisher_count`` 会偏低，属于**静默错误**。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Final, Iterator, Mapping
from urllib.parse import urlparse

__all__ = [
    "BARE_SL_SUFFIX_PATTERN",
    "MULTI_LABEL_SUFFIXES",
    "PUBLISHER_ALIAS_REGISTRY",
    "PUBLIC_SUFFIX_COVERAGE",
    "PUBLIC_SUFFIX_SOURCE",
    "PUBLIC_SUFFIX_VERSION",
    "PublisherEntry",
    "PublisherIdentity",
    "PublisherStatus",
    "SUPPORTED_SUFFIXES",
    "UNKNOWN_PUBLISHER_PREFIX",
    "UNKNOWN_REASONS",
    "UNSUPPORTED_BEHAVIOR",
    "iter_aliases",
    "lookup_publisher",
    "normalize_publisher",
    "public_suffix_metadata",
    "publisher_id_for",
    "registry_entries",
]


# ---------------------------------------------------------------------------
# 常量：公共后缀数据（§4.5 要求显式声明来源、版本与覆盖度）
# ---------------------------------------------------------------------------

#: 后缀数据来源。**不使用第三方 PSL 库**（零新增依赖）。
PUBLIC_SUFFIX_SOURCE: Final[str] = "local_static_list"

#: 后缀表版本（与 §4.5 一致）。
PUBLIC_SUFFIX_VERSION: Final[str] = "2026-11-09"

#: 覆盖度。必须显式标注不完整，不得宣称完整。
PUBLIC_SUFFIX_COVERAGE: Final[str] = "partial"

#: 未知后缀的处理方式：一律 UNKNOWN，禁止启发式猜测。
UNSUPPORTED_BEHAVIOR: Final[str] = "FAIL_CLOSED"

#: §4.5 的显式后缀表（7 + 7 = 14 项）。用于 §4.3 第 5 步。
SUPPORTED_SUFFIXES: Final[frozenset[str]] = frozenset(
    {
        "co.uk",
        "org.uk",
        "ac.uk",
        "com.au",
        "co.jp",
        "com.br",
        "co.nz",
        # 本次显式补充（仍不完整）
        "co.za",
        "com.mx",
        "co.in",
        "com.sg",
        "com.hk",
        "co.kr",
        "com.tr",
    }
)

#: 可注册域名抽取所用的多级后缀表，与 ``evidence.py:88`` 的
#: ``_MULTI_LABEL_SUFFIXES`` **逐项一致**（同为 7 项）。
#: 刻意不扩充：一旦扩充，``sport.example.co.za`` 会被解析成
#: ``example.co.za`` 而不再是 UNKNOWN，PS-1 的 fail-closed 语义即被破坏。
MULTI_LABEL_SUFFIXES: Final[tuple[str, ...]] = (
    "co.uk",
    "org.uk",
    "ac.uk",
    "com.au",
    "co.jp",
    "com.br",
    "co.nz",
)

#: §4.3 第 6 步的启发式：命中即说明「只取到了二级公共后缀，真实注册域名未知」。
#: 这是在不引入完整 PSL 的前提下拦住 ``co.th`` / ``com.hk`` 等未登记后缀的关键。
BARE_SL_SUFFIX_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(?:co|com|org|net|gov|edu|ac|or|ne|go|gob|mil|int|info|biz)\.[a-z]{2}$"
)

#: 未知发布者前缀。与 ``input_handler.UNKNOWN_PUBLISHER_PREFIX`` 保持一致。
UNKNOWN_PUBLISHER_PREFIX: Final[str] = "unknown:"

#: 主机名合法字符集。刻意保守：IPv6 字面量与 IDN 不在 B1-1 支持范围内。
_HOST_RE: Final[re.Pattern[str]] = re.compile(
    r"^[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?)*$"
)


class PublisherStatus(str, Enum):
    """发布者识别结果。仅两个取值，与 §4.3 的输出一致。"""

    SUPPORTED = "SUPPORTED"
    UNKNOWN = "UNKNOWN"


class UnknownReason(str, Enum):
    """UNKNOWN 的确定性原因码（§4.3 第 3–6 步 + 输入层兜底）。"""

    INVALID_TYPE = "invalid_type"
    EMPTY_INPUT = "empty_input"
    EMPTY_HOST = "empty_host"
    INVALID_HOST = "invalid_host"
    NO_REGISTRABLE_DOMAIN = "no_registrable_domain"
    BARE_PUBLIC_SUFFIX = "bare_public_suffix"
    BARE_SECOND_LEVEL_SUFFIX = "bare_second_level_suffix"


#: 全部合法 reason 值（SUPPORTED 时为 ``""``）。
UNKNOWN_REASONS: Final[frozenset[str]] = frozenset(r.value for r in UnknownReason)


# ---------------------------------------------------------------------------
# 注册表
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PublisherEntry:
    """一个已登记的发布者。

    ``publisher_id`` 一律取**规范域名**，使 ID 空间保持单一口径：
    已知发布者是可注册域名，未知发布者是 ``unknown:<host>``。
    """

    publisher_id: str
    display_name: str
    domains: tuple[str, ...]
    parent_company_id: str | None = None
    note: str = ""


#: 人工维护的注册表（B-8：漏维护只会导致 fail-closed 到 ``unknown:*``，不会错并）。
#:
#: 收录原则（刻意保守）：
#: * 只收录**确需跨域名合并**或**需要母公司元数据**的发布者；
#: * 单域名发布者无需登记——§4.3 第 8 步会直接返回其可注册域名，
#:   登记与否结果相同，登记只会增加维护面。
_ENTRIES: Final[tuple[PublisherEntry, ...]] = (
    PublisherEntry(
        publisher_id="bbc.co.uk",
        display_name="BBC",
        domains=("bbc.co.uk", "bbc.com"),
        note="公共广播机构；bbc.com 为其国际站，与 bbc.co.uk 同一发布方（PA-3）",
    ),
    PublisherEntry(
        publisher_id="thetimes.co.uk",
        display_name="The Times",
        domains=("thetimes.co.uk",),
        parent_company_id="news_uk",
        note="News UK 旗下；与 The Sun 同母公司但为独立媒体（PA-4）",
    ),
    PublisherEntry(
        publisher_id="thesun.co.uk",
        display_name="The Sun",
        domains=("thesun.co.uk",),
        parent_company_id="news_uk",
        note="News UK 旗下；与 The Times 同母公司但为独立媒体（PA-4）",
    ),
    PublisherEntry(
        publisher_id="skysports.com",
        display_name="Sky Sports",
        domains=("skysports.com",),
        parent_company_id="sky_group",
        note="Sky 集团旗下体育媒体",
    ),
    PublisherEntry(
        publisher_id="sky.com",
        display_name="Sky",
        domains=("sky.com",),
        parent_company_id="sky_group",
        note="Sky 集团主站；news.sky.com 归并到 sky.com",
    ),
    PublisherEntry(
        publisher_id="premierleague.com",
        display_name="Premier League",
        domains=("premierleague.com",),
        note="联赛官方站（T2 官方样本来源之一）",
    ),
    PublisherEntry(
        publisher_id="thefa.com",
        display_name="The FA",
        domains=("thefa.com",),
        note="英格兰足总官方站（T2 官方样本来源之一）",
    ),
)


def _build_alias_index(entries: tuple[PublisherEntry, ...]) -> Mapping[str, PublisherEntry]:
    """构造 域名 → 条目 的索引，并在导入期做完整性校验。

    校验失败直接抛 ``ValueError``（导入即失败），避免带着歧义注册表上线。
    """
    index: dict[str, PublisherEntry] = {}
    for entry in entries:
        if not entry.publisher_id:
            raise ValueError(f"注册表条目缺少 publisher_id：{entry!r}")
        if not entry.domains:
            raise ValueError(f"注册表条目缺少 domains：{entry.publisher_id}")
        for domain in entry.domains:
            if domain in SUPPORTED_SUFFIXES or BARE_SL_SUFFIX_PATTERN.match(domain):
                raise ValueError(
                    f"注册表不得把公共后缀登记为发布者域名：{domain}"
                    f"（条目 {entry.publisher_id}）"
                )
            if domain in index and index[domain] is not entry:
                raise ValueError(
                    f"域名 {domain} 被多个发布者登记："
                    f"{index[domain].publisher_id} / {entry.publisher_id}"
                )
            index[domain] = entry
    return MappingProxyType(index)


#: 域名 → 条目 的只读索引。
PUBLISHER_ALIAS_REGISTRY: Final[Mapping[str, PublisherEntry]] = _build_alias_index(_ENTRIES)


def registry_entries() -> tuple[PublisherEntry, ...]:
    """按登记顺序返回全部条目（只读副本）。"""
    return _ENTRIES


def lookup_publisher(domain: str) -> PublisherEntry | None:
    """按可注册域名查注册表。未登记返回 ``None``（不抛异常、不猜）。"""
    if not isinstance(domain, str):
        return None
    return PUBLISHER_ALIAS_REGISTRY.get(domain.strip().lower())


# ---------------------------------------------------------------------------
# 识别结果
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PublisherIdentity:
    """``normalize_publisher`` 的返回值。

    比 §4.3 的三元组多携带注册表元数据——PA-3 要求 ``verified_aliases``
    含全部别名，PA-4 要求 ``parent_company_id`` 可比较，均需随结果返回。
    ``as_tuple()`` 给出与 §4.3 签名一致的 ``(publisher_id, status, reason)``。
    """

    publisher_id: str
    status: PublisherStatus
    reason: str
    host: str
    registrable_domain: str
    display_name: str = ""
    parent_company_id: str | None = None
    verified_aliases: tuple[str, ...] = ()
    matched_alias: str | None = None

    @property
    def is_unknown(self) -> bool:
        """是否为 fail-closed 的未知发布者。"""
        return self.status is PublisherStatus.UNKNOWN

    @property
    def qualifies_as_reliable(self) -> bool:
        """§4.4 的 fail-closed 标记，**不是质量分档**。

        UNKNOWN 一律 ``False``。SUPPORTED 仅表示「域名可识别、未被
        fail-closed 排除」；是否达到 OFFICIAL / TIER1 质量档属 T5 的
        ``classify_source`` 职责，不在本模块判定。
        """
        return self.status is PublisherStatus.SUPPORTED

    def as_tuple(self) -> tuple[str, str, str]:
        """§4.3 签名的三元组形式。"""
        return (self.publisher_id, self.status.value, self.reason)


def _unknown(publisher_id: str, reason: UnknownReason, host: str, reg: str) -> PublisherIdentity:
    return PublisherIdentity(
        publisher_id=publisher_id,
        status=PublisherStatus.UNKNOWN,
        reason=reason.value,
        host=host,
        registrable_domain=reg,
    )


# ---------------------------------------------------------------------------
# 主机名与可注册域名
# ---------------------------------------------------------------------------


def _extract_host(value: str) -> str:
    """取原始主机名：小写、去 userinfo、去端口、去 ``www.``、去尾点。

    允许无 scheme 的输入（``www.bbc.co.uk``）——PA-1/PA-2 的用例即此形态。
    """
    raw = value.strip()
    if not raw:
        return ""
    if raw.startswith("//") or "://" in raw:
        candidate = raw
    else:
        candidate = "//" + raw
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return ""
    host = (parsed.netloc or "").strip().lower()
    if "@" in host:
        host = host.rsplit("@", 1)[-1]
    if host.startswith("["):  # IPv6 字面量，交给 _HOST_RE 拒绝
        return host
    if ":" in host:
        host = host.split(":", 1)[0]
    host = host.rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def _registrable_domain(host: str) -> str:
    """按 ``evidence.extract_domain`` 的语义取可注册域名。

    行为与 ``evidence.py:132`` 逐项一致：``www.bbc.co.uk`` → ``bbc.co.uk``、
    ``sport.skysports.com`` → ``skysports.com``、``sport.example.co.za`` →
    ``co.za``（退化结果，由调用方按 §4.3 第 5/6 步判为 UNKNOWN）。
    """
    if not host:
        return ""
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    if ".".join(parts[-2:]) in MULTI_LABEL_SUFFIXES:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


# ---------------------------------------------------------------------------
# 公共 API
# ---------------------------------------------------------------------------


def normalize_publisher(value: str | None) -> PublisherIdentity:
    """把 URL 或主机名规范化为发布者身份（§4.3 的八步流程）。

    步骤与 §4.3 一一对应::

        1. host = _extract_host(value)
        2. reg  = _registrable_domain(host)
        3. reg 为空                      -> UNKNOWN / empty_host
        4. reg 只有一个标签               -> UNKNOWN / no_registrable_domain
        5. reg ∈ SUPPORTED_SUFFIXES      -> UNKNOWN / bare_public_suffix
        6. reg 匹配 BARE_SL_SUFFIX_PATTERN -> UNKNOWN / bare_second_level_suffix
        7. reg ∈ PUBLISHER_ALIAS_REGISTRY -> 用注册表登记的 publisher_id
        8. 否则                           -> publisher_id = reg, SUPPORTED

    第 3–6 步的 UNKNOWN 一律带原始 host（``unknown:<host>``），保证不同
    未知站点**不会**共享同一 ID（§4.4）。

    :param value: URL、``//host/path`` 或裸主机名；``None`` 与非字符串被安全拒绝。
    :returns: 冻结的 :class:`PublisherIdentity`，永不为 ``None``、永不抛异常。
    """
    if value is None:
        return _unknown(f"{UNKNOWN_PUBLISHER_PREFIX}<empty>", UnknownReason.EMPTY_INPUT, "", "")
    if not isinstance(value, str):
        return _unknown(f"{UNKNOWN_PUBLISHER_PREFIX}<empty>", UnknownReason.INVALID_TYPE, "", "")

    raw = value.strip()
    if not raw:
        return _unknown(f"{UNKNOWN_PUBLISHER_PREFIX}<empty>", UnknownReason.EMPTY_INPUT, "", "")

    host = _extract_host(raw)
    if not host:
        return _unknown(f"{UNKNOWN_PUBLISHER_PREFIX}<no-host>", UnknownReason.EMPTY_HOST, "", "")
    if not _HOST_RE.match(host):
        # 保留原始 host 以便审计「到底是哪个输入没识别出来」。
        return _unknown(f"{UNKNOWN_PUBLISHER_PREFIX}{host}", UnknownReason.INVALID_HOST, host, "")

    reg = _registrable_domain(host)
    if not reg:
        return _unknown(f"{UNKNOWN_PUBLISHER_PREFIX}{host}", UnknownReason.EMPTY_HOST, host, "")
    if "." not in reg:
        return _unknown(
            f"{UNKNOWN_PUBLISHER_PREFIX}{host}",
            UnknownReason.NO_REGISTRABLE_DOMAIN,
            host,
            reg,
        )
    if reg in SUPPORTED_SUFFIXES:
        return _unknown(
            f"{UNKNOWN_PUBLISHER_PREFIX}{host}",
            UnknownReason.BARE_PUBLIC_SUFFIX,
            host,
            reg,
        )
    if BARE_SL_SUFFIX_PATTERN.match(reg):
        return _unknown(
            f"{UNKNOWN_PUBLISHER_PREFIX}{host}",
            UnknownReason.BARE_SECOND_LEVEL_SUFFIX,
            host,
            reg,
        )

    entry = PUBLISHER_ALIAS_REGISTRY.get(reg)
    if entry is not None:
        return PublisherIdentity(
            publisher_id=entry.publisher_id,
            status=PublisherStatus.SUPPORTED,
            reason="",
            host=host,
            registrable_domain=reg,
            display_name=entry.display_name,
            parent_company_id=entry.parent_company_id,
            verified_aliases=entry.domains,
            matched_alias=reg,
        )

    return PublisherIdentity(
        publisher_id=reg,
        status=PublisherStatus.SUPPORTED,
        reason="",
        host=host,
        registrable_domain=reg,
    )


def publisher_id_for(value: str | None) -> str:
    """只取 ``publisher_id`` 的便捷入口（B1-2 写 ``Record.publisher_id`` 用）。

    与 ``normalize_publisher(value).publisher_id`` 完全等价；返回值恒非空，
    可直接满足 ``Record.publisher_id`` 的非空约束。
    """
    return normalize_publisher(value).publisher_id


def public_suffix_metadata() -> dict[str, object]:
    """后缀数据的报告元数据（PS-6：覆盖度必须显式写入报告）。

    供 T6 的 ``report.py`` 直接并入报告头部；本模块不渲染任何文本。
    """
    return {
        "source": PUBLIC_SUFFIX_SOURCE,
        "version": PUBLIC_SUFFIX_VERSION,
        "coverage": PUBLIC_SUFFIX_COVERAGE,
        "unsupported_behavior": UNSUPPORTED_BEHAVIOR,
        "supported_suffixes": sorted(SUPPORTED_SUFFIXES),
    }


def iter_aliases() -> Iterator[tuple[str, str]]:
    """遍历 ``(域名, publisher_id)``，便于审计与测试。"""
    for domain, entry in PUBLISHER_ALIAS_REGISTRY.items():
        yield domain, entry.publisher_id
