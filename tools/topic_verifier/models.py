"""topic_verifier 数据模型（T1）。

设计基准：``docs/reports/DESIGN_V2_1_2_2_TOPIC_VERIFIER.md``
实施基准：``docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md``

本模块只负责**数据结构与结构级校验**：

* 不做来源图判定（T4）
* 不做要素定级（T5）
* 不做发布闸门（T6）
* 不访问网络、不调用模型

三条贯穿全模块的硬约束：

1. ``relations[]`` 是唯一的关系结构，禁止重新引入 ``shared_basis``。
2. ``element_ids`` 为空数组表示 **Claim 级关系**，绝不表示「覆盖全部要素」（Q3 裁决）。
3. ``HUMAN_VERIFIED`` 必须带完整六字段审核记录，否则直接拒绝，不静默降级。
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
from dataclasses import dataclass, field, fields
from datetime import datetime, timedelta, timezone
from enum import Enum
from types import MappingProxyType
from typing import Any, ClassVar, Iterable, Mapping

__all__ = [
    "LEVEL_ORDER",
    "NOT_VERIFIABLE",
    "EVIDENCE_LEVELS",
    "TZ_CN",
    "ModelValidationError",
    "EntityConflictError",
    "min_level",
    "stable_id",
    "sha256_text",
    "parse_iso_datetime",
    "normalize_iso_datetime",
    "FetchStatus",
    "ClaimEvidenceModel",
    "ElementType",
    "ProofStatus",
    "ProofObjectType",
    "RelationClass",
    "RelationType",
    "ConflictReason",
    "ConflictStatus",
    "ConflictScope",
    "SupportType",
    "OutputClass",
    "InputMode",
    "ReviewRecord",
    "EvidenceRef",
    "Record",
    "ReportingOrigin",
    "UnderlyingEvidence",
    "Element",
    "ClaimEvidenceLink",
    "IndependenceProof",
    "Relation",
    "ConflictRecord",
    "ClaimCounts",
    "Claim",
    "TopicInput",
    "TopicGraph",
]

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

#: 等级序（Q4 裁决）。全项目唯一来源，禁止任何模块自行定义等级比较逻辑。
LEVEL_ORDER: dict[str, int] = {"E0": 0, "E1": 1, "E2": 2, "E3": 3, "E4": 4}

#: 「无法定级」。不在 ``LEVEL_ORDER`` 中，禁止隐式转换成 E0 或其他等级。
NOT_VERIFIABLE = "NOT_VERIFIABLE"

EVIDENCE_LEVELS: tuple[str, ...] = ("E0", "E1", "E2", "E3", "E4", NOT_VERIFIABLE)

TZ_CN = timezone(timedelta(hours=8))

#: 稳定 ID 允许的字符集：字母开头，不含空格。
_ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,63}$")

_ISO_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}"
    r"(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?)?$"
)

#: ``is_material`` 强制为 True 的要素类型（设计 §2.3）。
FORCED_MATERIAL_TYPES: frozenset[str] = frozenset({"ACTOR", "ACTION", "OUTCOME"})


class ModelValidationError(ValueError):
    """模型层校验失败。调用方必须 fail-closed，不得吞掉。"""


class EntityConflictError(ModelValidationError):
    """同一 ID 已存在且内容不同（P-1）。

    与 ``ModelValidationError`` 的差别只在**处理粒度**：调用方（如人工输入解析）
    应把该错误降级为「拒绝这一条」，而不是让整份输入失败。它仍然是
    ``ModelValidationError`` 的子类，因此既有的 fail-closed 捕获路径不受影响。
    """


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def sha256_text(text: str) -> str:
    """返回文本的 sha256 十六进制摘要。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def stable_id(prefix: str, *parts: Any) -> str:
    """由确定性输入派生稳定 ID。

    同一组输入永远得到同一个 ID；不同输入几乎不可能碰撞。
    用于 ``record_id`` / ``origin_id`` / ``ue_id`` / ``claim_id`` 等。
    """
    if not prefix or not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", prefix):
        raise ModelValidationError(f"ID 前缀非法：{prefix!r}")
    joined = "\x1f".join("" if p is None else str(p) for p in parts)
    return f"{prefix}_{sha256_text(joined)[:16]}"


def validate_id(value: str, field_name: str = "id") -> str:
    """校验 ID 格式：非空、字母开头、无空格、长度受限。"""
    if not isinstance(value, str) or not value.strip():
        raise ModelValidationError(f"{field_name} 不能为空")
    text = value.strip()
    if not _ID_PATTERN.match(text):
        raise ModelValidationError(
            f"{field_name} 格式非法：{text!r}（须字母开头，仅含字母/数字/_.:-，长度 ≤64）"
        )
    return text


def parse_iso_datetime(value: str, field_name: str = "datetime") -> datetime:
    """解析 ISO 8601 时间。

    只接受 ``YYYY-MM-DD`` 或 ``YYYY-MM-DDTHH:MM[:SS][Z|±HH:MM]``。
    日期形式按 ``+08:00`` 解释。拒绝 ``2026/11/09``、``09-11-2026`` 等写法。
    """
    if not isinstance(value, str) or not value.strip():
        raise ModelValidationError(f"{field_name} 不能为空")
    text = value.strip()
    if not _ISO_PATTERN.match(text):
        raise ModelValidationError(
            f"{field_name} 不是合法 ISO 8601 时间：{text!r}"
            "（示例：2026-11-09 或 2026-11-09T13:31:30+08:00）"
        )
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:  # pragma: no cover - 正则已挡掉大部分
        raise ModelValidationError(f"{field_name} 解析失败：{text!r}（{exc}）") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=TZ_CN)
    return parsed


def normalize_iso_datetime(value: str, field_name: str = "datetime") -> str:
    """解析后统一输出 ``+08:00`` 时区的 ISO 字符串。"""
    return parse_iso_datetime(value, field_name).astimezone(TZ_CN).isoformat()


def min_level(levels: Iterable[str]) -> str:
    """按 ``LEVEL_ORDER`` 取最低等级。

    ``NOT_VERIFIABLE`` 不参加数值比较（Q4）：

    * ``min_level(["E0", "NOT_VERIFIABLE"]) == "E0"``
    * ``min_level(["NOT_VERIFIABLE"]) == "NOT_VERIFIABLE"``（不是 E0）
    """
    graded = [lv for lv in levels if lv in LEVEL_ORDER]
    if not graded:
        return NOT_VERIFIABLE
    return min(graded, key=lambda lv: LEVEL_ORDER[lv])


def _as_tuple(value: Any) -> tuple:
    if value is None:
        return ()
    if isinstance(value, tuple):
        return value
    if isinstance(value, (list, set, frozenset)):
        return tuple(value)
    return (value,)


def _require_non_empty(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ModelValidationError(f"{field_name} 不能为空")
    return value


# ---------------------------------------------------------------------------
# 枚举
# ---------------------------------------------------------------------------


class FetchStatus(str, Enum):
    """抓取状态。区分「能力缺失」与「格式不适配」（实施计划 §4.4）。"""

    OK = "ok"
    EXTRACT_PARTIAL = "extract_partial"
    FETCH_BLOCKED = "fetch_blocked"
    TIMEOUT = "timeout"
    #: 格式可识别但本机无解析器（如 PDF）。能力缺失，可通过人工粘贴解决。
    PARSER_UNAVAILABLE = "PARSER_UNAVAILABLE"
    #: 格式本身不支持（图片、视频、二进制）。无法通过装依赖解决。
    UNSUPPORTED_FORMAT = "unsupported_format"
    #: 人工粘贴的原文。可计数，但必须带内容哈希。
    MANUAL_PASTE = "manual_paste"


#: 可计入证据计数的抓取状态。
COUNTABLE_FETCH_STATUS: frozenset[str] = frozenset(
    {FetchStatus.OK.value, FetchStatus.EXTRACT_PARTIAL.value, FetchStatus.MANUAL_PASTE.value}
)


class ClaimEvidenceModel(str, Enum):
    FACT_ABOUT_WORLD = "FACT_ABOUT_WORLD"
    FACT_ABOUT_STATEMENT = "FACT_ABOUT_STATEMENT"
    FACT_ABOUT_DOCUMENT = "FACT_ABOUT_DOCUMENT"
    DERIVED_QUANTITY = "DERIVED_QUANTITY"


class ElementType(str, Enum):
    """九种要素类型（设计 §2.3，已冻结）。"""

    ACTOR = "ACTOR"
    ACTION = "ACTION"
    OUTCOME = "OUTCOME"
    AMOUNT = "AMOUNT"
    TERM = "TERM"
    DATE = "DATE"
    COUNT = "COUNT"
    AUTHORITY = "AUTHORITY"
    SCOPE = "SCOPE"


class ProofStatus(str, Enum):
    """四态证明。模型最高只能到 ``MODEL_CANDIDATE``。"""

    UNVERIFIED = "UNVERIFIED"
    MODEL_CANDIDATE = "MODEL_CANDIDATE"
    DOCUMENTED = "DOCUMENTED"
    HUMAN_VERIFIED = "HUMAN_VERIFIED"


class ProofObjectType(str, Enum):
    """四类证明对象。各自独立存状态，禁止跨类传递。"""

    AUTHOR_IDENTITY = "AUTHOR_IDENTITY"
    QUOTE_ATTRIBUTION = "QUOTE_ATTRIBUTION"
    REPORTING_ACQUISITION = "REPORTING_ACQUISITION"
    UNDERLYING_EVIDENCE = "UNDERLYING_EVIDENCE"


class RelationClass(str, Enum):
    MUST_LINK = "MUST_LINK"
    POSSIBLE_LINK = "POSSIBLE_LINK"
    CANNOT_LINK = "CANNOT_LINK"


class RelationType(str, Enum):
    """五种底层证据依赖关系（设计 §0.3）。"""

    SAME_ROOT = "SAME_ROOT"
    DERIVED_FROM = "DERIVED_FROM"
    SHARES_SOURCE = "SHARES_SOURCE"
    INDEPENDENT_OF = "INDEPENDENT_OF"
    CONTRADICTS = "CONTRADICTS"


#: 关系码 → 关系类。用于校验 code 与 class 一致。
RELATION_CODE_CLASS: dict[str, str] = {
    **{f"ML-{i}": RelationClass.MUST_LINK.value for i in range(1, 7)},
    **{f"CL-{i}": RelationClass.CANNOT_LINK.value for i in range(1, 5)},
    **{f"PL-{i}": RelationClass.POSSIBLE_LINK.value for i in range(1, 4)},
}

#: 关系类型 → 允许的关系类。``SAME_ROOT`` 只能是 MUST_LINK，
#: ``SHARES_SOURCE`` 只能是 POSSIBLE_LINK，``INDEPENDENT_OF`` 只能是 CANNOT_LINK。
RELATION_TYPE_CLASSES: dict[str, frozenset[str]] = {
    RelationType.SAME_ROOT.value: frozenset({RelationClass.MUST_LINK.value}),
    RelationType.DERIVED_FROM.value: frozenset({RelationClass.MUST_LINK.value}),
    RelationType.SHARES_SOURCE.value: frozenset({RelationClass.POSSIBLE_LINK.value}),
    RelationType.INDEPENDENT_OF.value: frozenset({RelationClass.CANNOT_LINK.value}),
    RelationType.CONTRADICTS.value: frozenset({RelationClass.CANNOT_LINK.value}),
}


class ConflictReason(str, Enum):
    """``conflict_reason`` 六值（设计 §1.3）。"""

    TRUE_FACTUAL_CONFLICT = "TRUE_FACTUAL_CONFLICT"
    AMOUNT_SCOPE_MISMATCH = "AMOUNT_SCOPE_MISMATCH"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    TEMPORAL_PROGRESSION = "TEMPORAL_PROGRESSION"
    ATTRIBUTION_DIFFERENCE = "ATTRIBUTION_DIFFERENCE"
    VERSION_DIFFERENCE = "VERSION_DIFFERENCE"


#: 不构成事实冲突的原因（Q1 规则 4：金额口径差异、时间变化不自动认定为事实冲突）。
NON_CONFLICT_REASONS: frozenset[str] = frozenset(
    {
        ConflictReason.AMOUNT_SCOPE_MISMATCH.value,
        ConflictReason.CURRENCY_MISMATCH.value,
        ConflictReason.TEMPORAL_PROGRESSION.value,
        ConflictReason.ATTRIBUTION_DIFFERENCE.value,
        ConflictReason.VERSION_DIFFERENCE.value,
    }
)


class ConflictStatus(str, Enum):
    """四种解决状态（设计 §1.4）。"""

    UNRESOLVED = "UNRESOLVED"
    RESOLVED = "RESOLVED"
    NOT_A_TRUE_CONFLICT = "NOT_A_TRUE_CONFLICT"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"


class ConflictScope(str, Enum):
    ELEMENT = "ELEMENT"
    CLAIM = "CLAIM"
    TOPIC = "TOPIC"


class SupportType(str, Enum):
    DIRECT = "direct"
    PARTIAL = "partial"


class OutputClass(str, Enum):
    CONFIRMED_FACT = "CONFIRMED_FACT"
    ATTRIBUTED_REPORT = "ATTRIBUTED_REPORT"
    REASONABLE_INFERENCE = "REASONABLE_INFERENCE"
    SUBJECTIVE_EVALUATION = "SUBJECTIVE_EVALUATION"
    UNCONFIRMED = "UNCONFIRMED"


class InputMode(str, Enum):
    TITLE = "title"
    URL = "url"
    TEXT = "text"
    TEXT_FILE = "text_file"
    JSON = "json"
    CSV = "csv"


# ---------------------------------------------------------------------------
# 序列化基类
# ---------------------------------------------------------------------------


def _dump(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _dump(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(k): _dump(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_dump(v) for v in value]
    return value


def _frozen_mapping(value: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """把映射包成只读视图（F-5）。

    ``@dataclass(frozen=True)`` 只阻止字段重新绑定，不阻止字段内部的 ``dict``
    被原地改写。等级映射一旦可被外部改写，``Claim.computed_claim_level()``
    就会在构造之后被静默抬高，因此这里统一转成 ``MappingProxyType``。

    只读视图仍是 ``collections.abc.Mapping``，``_dump()`` 的 Mapping 分支
    可以正常序列化，``to_dict()`` / JSON / SQLite 存取均不受影响。

    .. note::
       这是**单层**包装，只适用于值域被 ``__post_init__`` 约束为标量的映射
       （``Claim`` 的两个映射字段）。需要保护任意嵌套结构时用
       :func:`_freeze_history_value`。
    """
    return MappingProxyType(dict(value or {}))


#: ``conflict_history`` 允许出现的标量类型。
_HISTORY_SCALARS: tuple[type, ...] = (bool, int, float, str, type(None))


def _freeze_history_value(value: Any, path: str = "conflict_history") -> Any:
    """递归冻结历史记录条目（G-1）。

    ``MappingProxyType`` 只能保护一层：嵌套 ``dict`` / ``list`` 仍可原地改写，
    且与调用者传入的对象共享引用。这里逐层**复制**并转换为不可变结构：

    * ``Mapping`` → 只读 ``MappingProxyType``，值为递归冻结结果
    * ``list`` / ``tuple`` → ``tuple``，元素递归冻结
    * ``bool`` / ``int`` / ``float`` / ``str`` / ``None`` → 原样保留
    * 其它类型（``set`` / ``bytes`` / 自定义对象…）→ ``ModelValidationError``

    复制保证与外部原始对象**完全断开引用**：构造之后再修改原始对象，模型
    内部数据不受影响。

    拒绝未知类型而不是直接透传，是为了避免「冻结失败却看起来成功」——
    任何无法安全冻结的值都必须显式报错。
    """
    if isinstance(value, Mapping):
        return MappingProxyType(
            {str(k): _freeze_history_value(v, f"{path}.{k}") for k, v in value.items()}
        )
    if isinstance(value, (list, tuple)):
        return tuple(
            _freeze_history_value(v, f"{path}[{i}]") for i, v in enumerate(value)
        )
    if isinstance(value, _HISTORY_SCALARS):
        return value
    raise ModelValidationError(
        f"{path} 含不支持的历史记录类型：{type(value).__name__}"
        "（只允许 Mapping / list / tuple / str / int / float / bool / None）"
    )


#: 实体内容比较时忽略的易变字段（E-1 / P-2）。
#:
#: 与 ``storage._VOLATILE_FIELDS`` 保持同一口径：``created_at`` 是**写入时间戳**
#: （``manual_input`` 各 ``_build_*`` 一律取 ``datetime.now()``），同一份材料两次
#: 导入必然不同，不能因此判定「内容冲突」。``published`` / ``fetched_at`` 属于
#: 原始业务数据，**不**在忽略之列。
#:
#: **只忽略 created_at**——status / review / material_url / detail /
#: superseded_by / conflict_status 全部继续参与比较。
_VOLATILE_ENTITY_FIELDS: frozenset[str] = frozenset({"created_at"})

#: 兼容旧名（E-1 引入时只用于 Proof）。语义已推广到全部实体。
_VOLATILE_PROOF_FIELDS: frozenset[str] = _VOLATILE_ENTITY_FIELDS


def _entity_content_key(entity: Any) -> tuple[tuple[str, Any], ...]:
    """实体的稳定内容表示，用于幂等性与身份冲突判断（P-1 / P-2）。

    按字段名排序后逐项 ``_dump()``，得到确定性的、与字段声明顺序无关的元组；
    排除 ``_VOLATILE_ENTITY_FIELDS`` 中的易变字段。
    """
    return tuple(
        (name, _dump(getattr(entity, name)))
        for name in sorted(f.name for f in fields(entity))
        if name not in _VOLATILE_ENTITY_FIELDS
    )


def _proof_content_key(proof: "IndependenceProof") -> tuple[tuple[str, Any], ...]:
    """Proof 的稳定内容表示（E-1）。等价于 :func:`_entity_content_key`。"""
    return _entity_content_key(proof)


def _diff_field_names(
    left: tuple[tuple[str, Any], ...], right: tuple[tuple[str, Any], ...]
) -> list[str]:
    """返回两个内容键之间取值不同的字段名（用于冲突提示可追踪）。"""
    lmap = dict(left)
    rmap = dict(right)
    return [name for name in lmap if lmap[name] != rmap.get(name)]


class _Serializable:
    """提供 ``to_dict`` / ``from_dict``。子类声明需要转元组的字段。"""

    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = ()
    _NESTED: ClassVar[dict[str, type]] = {}
    _NESTED_LIST: ClassVar[dict[str, type]] = {}

    def to_dict(self) -> dict[str, Any]:
        return _dump(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Any:
        if not isinstance(data, Mapping):
            raise ModelValidationError(f"{cls.__name__} 需要 mapping，得到 {type(data).__name__}")
        known = {f.name for f in fields(cls)}
        kwargs: dict[str, Any] = {}
        for name in known:
            if name not in data:
                continue
            value = data[name]
            # 顺序很重要：嵌套对象优先于元组转换，否则会被降级成 tuple[dict]
            if name in cls._NESTED_LIST:
                value = tuple(cls._NESTED_LIST[name].from_dict(v) for v in (value or ()))
            elif name in cls._NESTED:
                value = None if value is None else cls._NESTED[name].from_dict(value)
            elif name in cls._TUPLE_FIELDS:
                value = _as_tuple(value)
            kwargs[name] = value
        return cls(**kwargs)


# ---------------------------------------------------------------------------
# 审核记录
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReviewRecord(_Serializable):
    """人工审核记录。六字段缺一即视为不完整（V2.1.2.2 §0.3）。"""

    reviewer: str
    reviewed_at: str
    reason: str
    materials: tuple[str, ...] = ()
    claim_ids: tuple[str, ...] = ()
    conclusion: str = ""
    conclusion_detail: str | None = None

    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = ("materials", "claim_ids")

    REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = (
        "reviewer",
        "reviewed_at",
        "reason",
        "materials",
        "claim_ids",
        "conclusion",
    )

    def __post_init__(self) -> None:
        object.__setattr__(self, "materials", tuple(self.materials or ()))
        object.__setattr__(self, "claim_ids", tuple(self.claim_ids or ()))

    def missing_fields(self) -> tuple[str, ...]:
        """返回缺失的必填字段名。"""
        missing = []
        for name in self.REQUIRED_FIELDS:
            value = getattr(self, name)
            if value is None or (isinstance(value, str) and not value.strip()) or (
                isinstance(value, tuple) and len(value) == 0
            ):
                missing.append(name)
        return tuple(missing)

    def is_complete(self) -> bool:
        return not self.missing_fields()

    def validate(self, field_name: str = "review") -> None:
        missing = self.missing_fields()
        if missing:
            raise ModelValidationError(f"{field_name} 审核记录不完整，缺少：{', '.join(missing)}")
        parse_iso_datetime(self.reviewed_at, f"{field_name}.reviewed_at")


@dataclass(frozen=True)
class EvidenceRef(_Serializable):
    """关系的证明材料引用。"""

    proof_ids: tuple[str, ...] = ()
    material_url: str | None = None
    detail: str | None = None

    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = ("proof_ids",)

    def __post_init__(self) -> None:
        object.__setattr__(self, "proof_ids", tuple(self.proof_ids or ()))

    def is_empty(self) -> bool:
        return not self.proof_ids and not (self.material_url or "").strip() and not (
            self.detail or ""
        ).strip()


# ---------------------------------------------------------------------------
# 证据侧实体
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Record(_Serializable):
    """一篇抓取到的原始报道/文件。

    不可变：``raw_text`` 一旦构造即冻结，``raw_text_sha256`` 用于防篡改。
    """

    record_id: str
    url: str
    canonical_url: str
    publisher_id: str
    fetch_status: str
    title: str = ""
    raw_text: str = ""
    raw_text_sha256: str = ""
    content_type: str = "text/html"
    published: str | None = None
    fetched_at: str | None = None
    created_at: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "record_id", validate_id(self.record_id, "record_id"))
        _require_non_empty(self.url, "url")
        _require_non_empty(self.canonical_url, "canonical_url")
        _require_non_empty(self.publisher_id, "publisher_id")
        if self.fetch_status not in {s.value for s in FetchStatus}:
            raise ModelValidationError(f"fetch_status 非法：{self.fetch_status!r}")

        digest = sha256_text(self.raw_text or "")
        declared = (self.raw_text_sha256 or "").strip()
        if declared and declared != digest:
            raise ModelValidationError(
                "raw_text_sha256 与 raw_text 不一致，原始证据可能被篡改"
            )
        object.__setattr__(self, "raw_text_sha256", digest)

        if self.published:
            object.__setattr__(
                self, "published", normalize_iso_datetime(self.published, "published")
            )
        if self.fetched_at:
            object.__setattr__(
                self, "fetched_at", normalize_iso_datetime(self.fetched_at, "fetched_at")
            )

    @property
    def is_countable(self) -> bool:
        """该记录能否计入证据计数。"""
        return self.fetch_status in COUNTABLE_FETCH_STATUS


@dataclass(frozen=True)
class ReportingOrigin(_Serializable):
    """报道来源（采集方式层面的实体）。

    ``record_ids`` 与 ``underlying_evidence_ids`` 都是多对多边：
    一个 origin 可含多篇 record，也可产出/引用多份底层证据。
    """

    origin_id: str
    publisher_id: str
    record_ids: tuple[str, ...] = ()
    underlying_evidence_ids: tuple[str, ...] = ()
    independence_status: str = ProofStatus.UNVERIFIED.value
    created_at: str = ""
    superseded_by: str | None = None

    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = ("record_ids", "underlying_evidence_ids")

    def __post_init__(self) -> None:
        object.__setattr__(self, "origin_id", validate_id(self.origin_id, "origin_id"))
        _require_non_empty(self.publisher_id, "publisher_id")
        object.__setattr__(self, "record_ids", tuple(self.record_ids or ()))
        object.__setattr__(
            self, "underlying_evidence_ids", tuple(self.underlying_evidence_ids or ())
        )
        if not self.record_ids:
            raise ModelValidationError("ReportingOrigin 至少需要一条 record_ids")
        if self.independence_status not in {s.value for s in ProofStatus}:
            raise ModelValidationError(
                f"independence_status 非法：{self.independence_status!r}"
            )


@dataclass(frozen=True)
class UnderlyingEvidence(_Serializable):
    """底层证据。多篇报道可引用同一份底层证据（``record_ids`` 多值）。"""

    ue_id: str
    evidence_text: str
    record_ids: tuple[str, ...] = ()
    evidence_sha256: str = ""
    independence_status: str = ProofStatus.UNVERIFIED.value
    document_assertion_type: str | None = None
    created_at: str = ""
    superseded_by: str | None = None

    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = ("record_ids",)

    def __post_init__(self) -> None:
        object.__setattr__(self, "ue_id", validate_id(self.ue_id, "ue_id"))
        _require_non_empty(self.evidence_text, "evidence_text")
        object.__setattr__(self, "record_ids", tuple(self.record_ids or ()))
        if not self.record_ids:
            raise ModelValidationError("UnderlyingEvidence 至少需要一条 record_ids")

        digest = sha256_text(self.evidence_text)
        declared = (self.evidence_sha256 or "").strip()
        if declared and declared != digest:
            raise ModelValidationError(
                "evidence_sha256 与 evidence_text 不一致，底层证据可能被篡改"
            )
        object.__setattr__(self, "evidence_sha256", digest)

        if self.independence_status not in {s.value for s in ProofStatus}:
            raise ModelValidationError(
                f"independence_status 非法：{self.independence_status!r}"
            )


# ---------------------------------------------------------------------------
# 主张侧实体
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Element(_Serializable):
    """事实要素。九种类型，``is_material`` 由程序判定。"""

    element_id: str
    claim_id: str
    element_type: str
    value: str
    is_material: bool = False
    source_span: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "element_id", validate_id(self.element_id, "element_id"))
        object.__setattr__(self, "claim_id", validate_id(self.claim_id, "claim_id"))
        if self.element_type not in {t.value for t in ElementType}:
            raise ModelValidationError(f"element_type 非法：{self.element_type!r}")
        _require_non_empty(self.value, "element.value")

        if self.element_type in FORCED_MATERIAL_TYPES:
            if not self.is_material:
                # 设计 §2.3：模型不得把 ACTOR/ACTION/OUTCOME 标成非必要要素。
                raise ModelValidationError(
                    f"{self.element_type} 类型要素的 is_material 强制为 True，"
                    f"不得置为 False（element_id={self.element_id}）"
                )
        else:
            object.__setattr__(self, "is_material", bool(self.is_material))

    @classmethod
    def create(
        cls,
        element_id: str,
        claim_id: str,
        element_type: str,
        value: str,
        *,
        is_material: bool | None = None,
        source_span: str | None = None,
        claim_origin_span: str | None = None,
    ) -> "Element":
        """按设计 §2.3 的程序规则判定 ``is_material``。

        * ``ACTOR`` / ``ACTION`` / ``OUTCOME`` → 强制 True
        * 其余类型 → ``value`` 是否出现在 ``claim_origin_span`` 中
        """
        if element_type in FORCED_MATERIAL_TYPES:
            material = True
        elif is_material is not None:
            material = bool(is_material)
        elif claim_origin_span:
            material = value in claim_origin_span
        else:
            material = False
        return cls(
            element_id=element_id,
            claim_id=claim_id,
            element_type=element_type,
            value=value,
            is_material=material,
            source_span=source_span,
        )


@dataclass(frozen=True)
class ClaimEvidenceLink(_Serializable):
    """要素级证据关联。一条 link 只对应一个要素，独立核验。

    同一 ``ue`` 可以出现在多条 link 中（支持多个要素），但每条 link 的
    ``support_type`` 与 ``verification_status`` 相互独立，不得互相借用。
    """

    link_id: str
    claim_id: str
    element_id: str
    ue_id: str
    record_id: str
    support_type: str = SupportType.DIRECT.value
    supporting_evidence_span: str | None = None
    verification_status: str = ProofStatus.UNVERIFIED.value
    created_at: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "link_id", validate_id(self.link_id, "link_id"))
        for name in ("claim_id", "element_id", "ue_id", "record_id"):
            object.__setattr__(self, name, validate_id(getattr(self, name), name))
        if self.support_type not in {s.value for s in SupportType}:
            raise ModelValidationError(f"support_type 非法：{self.support_type!r}")
        if self.verification_status not in {s.value for s in ProofStatus}:
            raise ModelValidationError(
                f"verification_status 非法：{self.verification_status!r}"
            )
        # G-2：span 是 link 唯一的原文锚点，任何状态下都不允许缺失。
        # 本类没有 Record 上下文，**不在这里假装完成原文匹配**——它只保证
        # span 是一个非空、非纯空白的字符串；「必须逐字符出现在
        # Record.raw_text 中」由 TopicGraph.add_link / TopicGraph.validate
        # 在拿到 Record 之后强制。
        if not isinstance(self.supporting_evidence_span, str):
            raise ModelValidationError(
                f"link {self.link_id} 的 supporting_evidence_span 必须是字符串，"
                f"得到 {type(self.supporting_evidence_span).__name__}"
            )
        if not self.supporting_evidence_span.strip():
            raise ModelValidationError(
                f"link {self.link_id} 缺少 supporting_evidence_span，"
                "不允许无原文锚点的 link（任何状态都不行）"
            )


@dataclass(frozen=True)
class IndependenceProof(_Serializable):
    """独立性证明。四类证明对象各自独立存状态。"""

    proof_id: str
    object_type: str
    subject_id: str
    status: str = ProofStatus.UNVERIFIED.value
    review: ReviewRecord | None = None
    material_url: str | None = None
    detail: str | None = None
    created_at: str = ""
    superseded_by: str | None = None

    _NESTED: ClassVar[dict[str, type]] = {"review": ReviewRecord}

    def __post_init__(self) -> None:
        object.__setattr__(self, "proof_id", validate_id(self.proof_id, "proof_id"))
        object.__setattr__(self, "subject_id", validate_id(self.subject_id, "subject_id"))
        if self.object_type not in {t.value for t in ProofObjectType}:
            raise ModelValidationError(f"object_type 非法：{self.object_type!r}")
        if self.status not in {s.value for s in ProofStatus}:
            raise ModelValidationError(f"status 非法：{self.status!r}")
        if self.status == ProofStatus.HUMAN_VERIFIED.value:
            if self.review is None:
                raise ModelValidationError(
                    f"status=HUMAN_VERIFIED 必须提供 review 六字段（proof_id={self.proof_id}）"
                )
            self.review.validate(f"proof[{self.proof_id}].review")


@dataclass(frozen=True)
class Relation(_Serializable):
    """``relations[]`` 的唯一关系结构。

    六项必要信息：关系类型 / 关系方向 / claim 作用域 / 证明材料 / 证明状态 / 审核记录。

    ``element_ids`` 语义（Q3 裁决）：

    * 非空 → 要素级关系，只作用于列出的要素
    * 空   → **Claim 级关系**，不进入要素级计数与定级，**绝不**表示覆盖全部要素
    """

    relation_id: str
    relation_class: str
    relation_type: str
    from_ue: str
    to_ue: str
    claim_ids: tuple[str, ...] = ()
    element_ids: tuple[str, ...] = ()
    evidence: EvidenceRef = field(default_factory=EvidenceRef)
    status: str = ProofStatus.UNVERIFIED.value
    review: ReviewRecord | None = None
    relation_code: str | None = None
    created_at: str = ""
    superseded_by: str | None = None

    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = ("claim_ids", "element_ids")
    _NESTED: ClassVar[dict[str, type]] = {"review": ReviewRecord, "evidence": EvidenceRef}

    #: 六项必要信息在报告里的槽位名。
    REQUIRED_SLOTS: ClassVar[tuple[str, ...]] = (
        "relation_type",
        "direction",
        "claim_scope",
        "evidence",
        "status",
        "review",
    )

    def __post_init__(self) -> None:
        object.__setattr__(self, "relation_id", validate_id(self.relation_id, "relation_id"))
        object.__setattr__(self, "from_ue", validate_id(self.from_ue, "from_ue"))
        object.__setattr__(self, "to_ue", validate_id(self.to_ue, "to_ue"))
        object.__setattr__(self, "claim_ids", tuple(self.claim_ids or ()))
        object.__setattr__(self, "element_ids", tuple(self.element_ids or ()))

        if self.relation_class not in {c.value for c in RelationClass}:
            raise ModelValidationError(f"relation_class 非法：{self.relation_class!r}")
        if self.relation_type not in {t.value for t in RelationType}:
            raise ModelValidationError(f"relation_type 非法：{self.relation_type!r}")

        allowed = RELATION_TYPE_CLASSES[self.relation_type]
        if self.relation_class not in allowed:
            raise ModelValidationError(
                f"关系类型 {self.relation_type} 不允许出现在 {self.relation_class} 中"
                f"（允许：{sorted(allowed)}）"
            )

        if self.relation_code is not None:
            code_class = RELATION_CODE_CLASS.get(self.relation_code)
            if code_class is None:
                raise ModelValidationError(f"relation_code 非法：{self.relation_code!r}")
            if code_class != self.relation_class:
                raise ModelValidationError(
                    f"relation_code {self.relation_code} 属于 {code_class}，"
                    f"与 relation_class={self.relation_class} 不一致"
                )

        if not self.claim_ids:
            raise ModelValidationError("Relation 必须至少声明一个 claim_ids（claim 作用域）")

        if self.status not in {s.value for s in ProofStatus}:
            raise ModelValidationError(f"status 非法：{self.status!r}")

        if self.status == ProofStatus.HUMAN_VERIFIED.value:
            if self.review is None:
                raise ModelValidationError(
                    f"status=HUMAN_VERIFIED 必须提供 review（relation_id={self.relation_id}）"
                )
            self.review.validate(f"relation[{self.relation_id}].review")

        if self.from_ue == self.to_ue:
            raise ModelValidationError("关系两端不能是同一个 ue")

    # -- Q3 语义 ---------------------------------------------------------

    @property
    def scope(self) -> str:
        """``ELEMENT``（显式列出要素）或 ``CLAIM``（Claim 级关系）。"""
        return "ELEMENT" if self.element_ids else "CLAIM"

    @property
    def is_claim_level(self) -> bool:
        return not self.element_ids

    def resolved_element_ids(self, claim: "Claim | None" = None) -> tuple[str, ...]:
        """返回该关系实际作用的要素 ID。

        **空数组返回空元组**，不展开成 claim 的全部要素（Q3）。
        ``claim`` 参数仅为接口兼容保留，不参与计算。
        """
        return tuple(self.element_ids)

    def affects_element(self, element_id: str) -> bool:
        """Claim 级关系不影响任何具体要素。"""
        return element_id in self.element_ids

    def required_slot_report(self) -> dict[str, bool]:
        """六项必要信息的齐备情况。

        ``review`` 是**条件必填**：``status == HUMAN_VERIFIED`` 时必须六字段齐全，
        其余状态允许为 ``null``（设计 §0.3）。
        """
        review_ok = True
        if self.status == ProofStatus.HUMAN_VERIFIED.value:
            review_ok = self.review is not None and self.review.is_complete()
        return {
            "relation_type": bool(self.relation_type),
            "direction": bool(self.from_ue and self.to_ue),
            "claim_scope": bool(self.claim_ids),
            "evidence": not self.evidence.is_empty(),
            "status": bool(self.status),
            "review": review_ok,
        }


@dataclass(frozen=True)
class ConflictRecord(_Serializable):
    """冲突记录（设计 §1.5）。作用域默认 ``ELEMENT``，不外溢。"""

    conflict_id: str
    claim_id: str
    element_ids: tuple[str, ...] = ()
    conflict_scope: str = ConflictScope.ELEMENT.value
    conflict_reason: str = ConflictReason.TRUE_FACTUAL_CONFLICT.value
    conflict_status: str = ConflictStatus.UNRESOLVED.value
    supporting_evidence_ids: tuple[str, ...] = ()
    contradicting_evidence_ids: tuple[str, ...] = ()
    contradicted_elements: tuple[str, ...] = ()
    conflict_reason_detail: str | None = None
    resolution_evidence_ids: tuple[str, ...] = ()
    resolution_status: str = "PENDING"
    resolution_review: ReviewRecord | None = None
    conflict_history: tuple[Mapping[str, Any], ...] = ()
    created_at: str = ""

    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = (
        "element_ids",
        "supporting_evidence_ids",
        "contradicting_evidence_ids",
        "contradicted_elements",
        "resolution_evidence_ids",
    )
    _NESTED: ClassVar[dict[str, type]] = {"resolution_review": ReviewRecord}

    def __post_init__(self) -> None:
        object.__setattr__(self, "conflict_id", validate_id(self.conflict_id, "conflict_id"))
        object.__setattr__(self, "claim_id", validate_id(self.claim_id, "claim_id"))
        for name in self._TUPLE_FIELDS:
            object.__setattr__(self, name, tuple(getattr(self, name) or ()))
        # G-1：元组外壳本身不可变，但元素若是 dict 仍可原地改写
        # （例如把 UNRESOLVED 改成 RESOLVED，绕开 Q1 的 E0 合取条件）。
        # 这里做**递归**冻结：每一层 Mapping 转只读视图、每一层 list/tuple
        # 转不可变 tuple，且全部是复制，与外部原始对象彻底断开引用。
        frozen_history: list[Mapping[str, Any]] = []
        for idx, entry in enumerate(self.conflict_history or ()):
            if not isinstance(entry, Mapping):
                raise ModelValidationError(
                    f"conflict_history[{idx}] 必须是 Mapping，"
                    f"得到 {type(entry).__name__}"
                )
            frozen_history.append(
                _freeze_history_value(entry, f"conflict_history[{idx}]")
            )
        object.__setattr__(self, "conflict_history", tuple(frozen_history))

        if self.conflict_scope not in {s.value for s in ConflictScope}:
            raise ModelValidationError(f"conflict_scope 非法：{self.conflict_scope!r}")
        if self.conflict_reason not in {r.value for r in ConflictReason}:
            raise ModelValidationError(f"conflict_reason 非法：{self.conflict_reason!r}")
        if self.conflict_status not in {s.value for s in ConflictStatus}:
            raise ModelValidationError(f"conflict_status 非法：{self.conflict_status!r}")

        if self.conflict_scope == ConflictScope.ELEMENT.value and not self.element_ids:
            raise ModelValidationError(
                "conflict_scope=ELEMENT 时必须显式给出 element_ids，不得留空"
            )

    @property
    def is_hard_conflict(self) -> bool:
        """``HARD_CONFLICT`` 判定结果：真冲突且口径可比（Q1）。"""
        return self.conflict_reason == ConflictReason.TRUE_FACTUAL_CONFLICT.value

    @property
    def triggers_e0(self) -> bool:
        """Q1：只有「真冲突 ∧ 未解决」才给 E0。"""
        return self.is_hard_conflict and self.conflict_status == ConflictStatus.UNRESOLVED.value

    def affected_element_ids(self) -> tuple[str, ...]:
        """作用域内的要素。``CLAIM`` 作用域返回空，由调用方按 claim 处理。"""
        if self.conflict_scope == ConflictScope.ELEMENT.value:
            return tuple(self.element_ids)
        return ()


@dataclass(frozen=True)
class ClaimCounts(_Serializable):
    """Claim 级计数（Layer 2 聚合，不做新计数）。"""

    raw_record_count: int = 0
    publisher_count: int = 0
    reporting_origin_count: int = 0
    underlying_evidence_count: int = 0
    reliable_source_count: int = 0
    independent_source_count: int = 0

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            if not isinstance(value, int) or value < 0:
                raise ModelValidationError(f"counts.{f.name} 必须是非负整数，得到 {value!r}")


@dataclass(frozen=True)
class Claim(_Serializable):
    """一条事实主张。复合主张必须拆成要素（设计 §2.2）。"""

    claim_id: str
    claim_text: str
    claim_evidence_model: str
    required_elements: tuple[Element, ...] = ()
    derived_from_claim_id: str | None = None
    claim_kind: str | None = None
    output_class: str | None = None
    level: str | None = None
    level_basis: str | None = None
    element_level_summary: Mapping[str, str] = field(default_factory=dict)
    independent_support_count_by_element: Mapping[str, int] = field(default_factory=dict)
    blocking_elements: tuple[str, ...] = ()
    publishable_subset: tuple[str, ...] = ()
    reduced_claim_text: str | None = None
    publish_constraint: str | None = None
    conflicts: tuple[ConflictRecord, ...] = ()
    counts: ClaimCounts | None = None
    level_reasons: tuple[str, ...] = ()
    created_at: str = ""
    superseded_by: str | None = None

    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = (
        "required_elements",
        "blocking_elements",
        "publishable_subset",
        "conflicts",
        "level_reasons",
    )
    _NESTED: ClassVar[dict[str, type]] = {"counts": ClaimCounts}
    _NESTED_LIST: ClassVar[dict[str, type]] = {"required_elements": Element, "conflicts": ConflictRecord}

    def __post_init__(self) -> None:
        object.__setattr__(self, "claim_id", validate_id(self.claim_id, "claim_id"))
        _require_non_empty(self.claim_text, "claim_text")
        if self.claim_evidence_model not in {m.value for m in ClaimEvidenceModel}:
            raise ModelValidationError(
                f"claim_evidence_model 非法：{self.claim_evidence_model!r}"
            )
        object.__setattr__(self, "required_elements", tuple(self.required_elements or ()))
        object.__setattr__(self, "blocking_elements", tuple(self.blocking_elements or ()))
        object.__setattr__(self, "publishable_subset", tuple(self.publishable_subset or ()))
        object.__setattr__(self, "conflicts", tuple(self.conflicts or ()))
        object.__setattr__(self, "level_reasons", tuple(self.level_reasons or ()))
        object.__setattr__(
            self, "element_level_summary", _frozen_mapping(self.element_level_summary)
        )
        object.__setattr__(
            self,
            "independent_support_count_by_element",
            _frozen_mapping(self.independent_support_count_by_element),
        )

        if not self.required_elements:
            raise ModelValidationError(
                f"Claim 必须至少有一个要素（claim_id={self.claim_id}）"
            )

        element_ids = [e.element_id for e in self.required_elements]
        if len(set(element_ids)) != len(element_ids):
            raise ModelValidationError(f"要素 ID 重复：{element_ids}")
        for e in self.required_elements:
            if e.claim_id != self.claim_id:
                raise ModelValidationError(
                    f"要素 {e.element_id} 的 claim_id={e.claim_id} 与所属 claim 不一致"
                )
        id_set = set(element_ids)

        if self.derived_from_claim_id is not None:
            object.__setattr__(
                self,
                "derived_from_claim_id",
                validate_id(self.derived_from_claim_id, "derived_from_claim_id"),
            )

        if self.output_class is not None and self.output_class not in {
            o.value for o in OutputClass
        }:
            raise ModelValidationError(f"output_class 非法：{self.output_class!r}")

        if self.level is not None:
            if self.level not in LEVEL_ORDER and self.level != NOT_VERIFIABLE:
                raise ModelValidationError(
                    f"level 非法：{self.level!r}（允许 E0–E4 或 {NOT_VERIFIABLE}）"
                )
            if self.level == NOT_VERIFIABLE:
                # Q4：不得隐式转换成 E0，也不得带要素级等级。
                if self.element_level_summary:
                    raise ModelValidationError(
                        "level=NOT_VERIFIABLE 时不得同时给出 element_level_summary"
                    )

        for name, levels in (("element_level_summary", self.element_level_summary),):
            for eid, lv in levels.items():
                if eid not in id_set:
                    raise ModelValidationError(f"{name} 含未知要素：{eid}")
                # G-9：先判类型再判取值。否则 dict / list 会在
                # ``lv not in LEVEL_ORDER`` 处抛出 TypeError: unhashable，
                # 让调用方看到与「等级非法」不一致的异常类型。
                if not isinstance(lv, str):
                    raise ModelValidationError(
                        f"{name}[{eid}] 等级必须是字符串，得到 {type(lv).__name__}"
                    )
                if lv not in LEVEL_ORDER and lv != NOT_VERIFIABLE:
                    raise ModelValidationError(f"{name}[{eid}] 等级非法：{lv!r}")

        for eid, count in self.independent_support_count_by_element.items():
            if eid not in id_set:
                raise ModelValidationError(
                    f"independent_support_count_by_element 含未知要素：{eid}"
                )
            # G-8：bool 是 int 子类，必须显式排除，否则 True 会被当成 1。
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ModelValidationError(
                    f"independent_support_count_by_element[{eid}] "
                    f"必须是非负整数（不接受 bool），得到 {count!r}"
                )

        material_ids = {e.element_id for e in self.required_elements if e.is_material}

        # N14：blocking ⊆ material，publishable ∩ blocking = ∅
        unknown_blocking = set(self.blocking_elements) - id_set
        if unknown_blocking:
            raise ModelValidationError(f"blocking_elements 含未知要素：{sorted(unknown_blocking)}")
        non_material_blocking = set(self.blocking_elements) - material_ids
        if non_material_blocking:
            raise ModelValidationError(
                f"blocking_elements 只能包含关键要素，非关键要素出现：{sorted(non_material_blocking)}"
            )
        unknown_pub = set(self.publishable_subset) - id_set
        if unknown_pub:
            raise ModelValidationError(f"publishable_subset 含未知要素：{sorted(unknown_pub)}")
        overlap = set(self.publishable_subset) & set(self.blocking_elements)
        if overlap:
            raise ModelValidationError(
                f"publishable_subset 与 blocking_elements 不得重叠：{sorted(overlap)}"
            )

        # Q5：空集 → reduced_claim_text 必须为 None，禁止回退原文。
        if not self.publishable_subset:
            if self.reduced_claim_text is not None:
                raise ModelValidationError(
                    "publishable_subset 为空时 reduced_claim_text 必须为 None，"
                    "禁止回退使用原始 claim 文本（Q5）"
                )
        else:
            if not (self.reduced_claim_text or "").strip():
                raise ModelValidationError(
                    "publishable_subset 非空时必须提供非空 reduced_claim_text"
                )

        for cf in self.conflicts:
            if cf.claim_id != self.claim_id:
                raise ModelValidationError(
                    f"冲突 {cf.conflict_id} 的 claim_id 与所属 claim 不一致"
                )
            extra = set(cf.element_ids) - id_set
            if extra:
                raise ModelValidationError(
                    f"冲突 {cf.conflict_id} 的作用域含未知要素：{sorted(extra)}"
                )

    @property
    def material_elements(self) -> tuple[Element, ...]:
        return tuple(e for e in self.required_elements if e.is_material)

    def element_by_id(self, element_id: str) -> Element | None:
        for e in self.required_elements:
            if e.element_id == element_id:
                return e
        return None

    def computed_claim_level(self) -> str:
        """按 ``min(material)`` 计算主张等级（N12）。

        T1 只提供计算函数，不在这里做定级决策。
        """
        levels = [
            self.element_level_summary[e.element_id]
            for e in self.material_elements
            if e.element_id in self.element_level_summary
        ]
        return min_level(levels)


@dataclass(frozen=True)
class TopicInput(_Serializable):
    """用户输入的一个选题（T1 的输入层产物）。"""

    topic_id: str
    mode: str
    as_of: str
    title: str | None = None
    source_url: str | None = None
    topic_description: str | None = None
    investigation_questions: tuple[str, ...] = ()
    raw_input_sha256: str = ""
    created_at: str = ""

    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = ("investigation_questions",)

    def __post_init__(self) -> None:
        object.__setattr__(self, "topic_id", validate_id(self.topic_id, "topic_id"))
        if self.mode not in {m.value for m in InputMode}:
            raise ModelValidationError(f"mode 非法：{self.mode!r}")
        object.__setattr__(self, "as_of", normalize_iso_datetime(self.as_of, "as_of"))
        object.__setattr__(
            self, "investigation_questions", tuple(self.investigation_questions or ())
        )
        if not (self.title or "").strip() and not (self.source_url or "").strip():
            raise ModelValidationError("topic 至少需要 title 或 source_url 之一")


# ---------------------------------------------------------------------------
# 图容器
# ---------------------------------------------------------------------------


@dataclass
class TopicGraph:
    """一个选题的全部实体与多对多关系。

    提供双向查询，使「一个 Record 对应多个 Origin」「一个 Origin 对应多个 UE」
    「多个 Origin 引用同一个 UE」「一个 UE 支持多个 Element」都能直接验证。
    """

    records: dict[str, Record] = field(default_factory=dict)
    origins: dict[str, ReportingOrigin] = field(default_factory=dict)
    underlying_evidences: dict[str, UnderlyingEvidence] = field(default_factory=dict)
    claims: dict[str, Claim] = field(default_factory=dict)
    links: dict[str, ClaimEvidenceLink] = field(default_factory=dict)
    relations: dict[str, Relation] = field(default_factory=dict)
    proofs: dict[str, IndependenceProof] = field(default_factory=dict)
    conflicts: dict[str, ConflictRecord] = field(default_factory=dict)

    #: ``from_dict`` 的插入顺序：被引用者先于引用者。
    #: 每一项是 ``(字典键, 实体 ID 字段, 实体类, 对应 add_* 方法名)``。
    _LOAD_ORDER: ClassVar[tuple[tuple[str, str, type, str], ...]] = (
        ("records", "record_id", Record, "add_record"),
        ("underlying_evidences", "ue_id", UnderlyingEvidence, "add_underlying_evidence"),
        ("origins", "origin_id", ReportingOrigin, "add_origin"),
        ("claims", "claim_id", Claim, "add_claim"),
        ("links", "link_id", ClaimEvidenceLink, "add_link"),
        ("relations", "relation_id", Relation, "add_relation"),
        ("proofs", "proof_id", IndependenceProof, "add_proof"),
        ("conflicts", "conflict_id", ConflictRecord, "add_conflict"),
    )

    # -- 添加 ------------------------------------------------------------

    def _register_entity(
        self,
        table: dict[str, Any],
        entity: Any,
        id_attr: str,
        label: str,
    ) -> None:
        """统一插入原语（P-1）。所有 ``add_*`` 与 ``from_dict`` 共用此入口。

        同一 ID 的三种结果：

        * 表里没有 → 插入
        * 已存在且**内容相同** → 幂等返回，保留先到者（含其 ``created_at``）
        * 已存在且**内容不同** → :class:`EntityConflictError`，**绝不覆盖**

        「内容相同」的判定与存储层 ``_signature()`` 同口径：忽略 ``created_at``，
        其余字段（含 ``status`` / ``review`` / ``superseded_by`` /
        ``conflict_status``）全部参与比较。这样内存层与 SQLite 层对同一份重复
        导入给出同一个结论。
        """
        key = getattr(entity, id_attr)
        existing = table.get(key)
        if existing is None:
            table[key] = entity
            return
        left = _entity_content_key(existing)
        right = _entity_content_key(entity)
        if left == right:
            return  # 幂等：保留先到者（含其 created_at），不替换
        raise EntityConflictError(
            f"{label} {key} 已存在且内容不同，拒绝覆盖（保留原记录）；"
            f"差异字段：{', '.join(_diff_field_names(left, right))}"
        )

    def add_record(self, record: Record) -> None:
        """加入一条 Record（P-1 / P-2）。

        ``created_at`` 是写入时间戳，不参与内容比较；``raw_text`` / ``url`` /
        ``published`` 等业务字段变化仍然触发身份冲突。
        """
        self._register_entity(self.records, record, "record_id", "record")

    def add_origin(self, origin: ReportingOrigin) -> None:
        for rid in origin.record_ids:
            if rid not in self.records:
                raise ModelValidationError(
                    f"origin {origin.origin_id} 引用了不存在的 record：{rid}"
                )
        self._register_entity(self.origins, origin, "origin_id", "origin")

    def add_underlying_evidence(self, ue: UnderlyingEvidence) -> None:
        for rid in ue.record_ids:
            if rid not in self.records:
                raise ModelValidationError(
                    f"ue {ue.ue_id} 引用了不存在的 record：{rid}"
                )
        self._register_entity(
            self.underlying_evidences, ue, "ue_id", "underlying_evidence"
        )

    def add_claim(self, claim: Claim) -> None:
        self._register_entity(self.claims, claim, "claim_id", "claim")

    @staticmethod
    def _check_link_span(link: ClaimEvidenceLink, record: Record) -> None:
        """G-2：``span`` 必须是 ``record.raw_text`` 的严格连续子串。

        不做空白 / 标点 / 大小写归一化——归一化后的匹配会让
        ``supporting_evidence_span`` 失去可回溯性。
        """
        span = link.supporting_evidence_span
        if not isinstance(span, str) or not span.strip():
            raise ModelValidationError(
                f"link {link.link_id} 的 supporting_evidence_span 为空，"
                "不允许无原文锚点的 link"
            )
        if span not in record.raw_text:
            raise ModelValidationError(
                f"link {link.link_id} 的 supporting_evidence_span 不是 record "
                f"{record.record_id} 原文的严格子串"
            )

    def _check_link_ue_record(self, link: ClaimEvidenceLink) -> None:
        """R-N1：``link.record_id`` 必须属于该 link 所指 UE 的 ``record_ids``。

        「Claim / UE / Record 三个对象都存在」**不等于**「关联有效」：一条
        ``ue_id=u2``（其 ``record_ids=[r2]``）却声明 ``record_id=r1`` 的 link，
        等于用 r1 的原文去支撑一份并不来自 r1 的底层证据——这是内部矛盾的
        证据链，必须拒绝。

        调用方必须先确认 ``link.ue_id`` 已在图中存在（本方法直接索引）。
        **不得**把错误的 ``record_id`` 静默替换成 UE 的其它 record：那会把
        「人工填错」变成「系统替人编证据」。
        """
        ue = self.underlying_evidences[link.ue_id]
        if link.record_id not in ue.record_ids:
            raise ModelValidationError(
                f"link {link.link_id} 的 record {link.record_id} 不属于 ue "
                f"{link.ue_id} 的 record_ids {list(ue.record_ids)}"
            )

    def add_link(self, link: ClaimEvidenceLink) -> None:
        """加入一条要素级证据关联（P-1 / G-2 / R-N1）。

        **校验顺序**：引用存在性 → UE↔Record 归属 → 严格子串 → 身份冲突。
        非法 link 先被前几步拒绝，不会被当成「幂等重复」而静默接受。
        """
        claim = self.claims.get(link.claim_id)
        if claim is None:
            raise ModelValidationError(f"link 引用了不存在的 claim：{link.claim_id}")
        if claim.element_by_id(link.element_id) is None:
            raise ModelValidationError(
                f"link 引用了 claim {link.claim_id} 下不存在的要素：{link.element_id}"
            )
        if link.ue_id not in self.underlying_evidences:
            raise ModelValidationError(f"link 引用了不存在的 ue：{link.ue_id}")
        record = self.records.get(link.record_id)
        if record is None:
            raise ModelValidationError(f"link 引用了不存在的 record：{link.record_id}")
        # R-N1：三者都存在还不够，record 必须属于该 UE。
        self._check_link_ue_record(link)
        # G-2：入图前就完成严格子串校验，不把问题留到 validate() 才暴露。
        self._check_link_span(link, record)
        self._register_entity(self.links, link, "link_id", "link")

    def add_relation(self, relation: Relation) -> None:
        for cid in relation.claim_ids:
            if cid not in self.claims:
                raise ModelValidationError(f"relation 引用了不存在的 claim：{cid}")
            claim = self.claims[cid]
            for eid in relation.element_ids:
                if claim.element_by_id(eid) is None:
                    raise ModelValidationError(
                        f"relation {relation.relation_id} 的 element_ids 含 claim {cid} "
                        f"下不存在的要素：{eid}"
                    )
        for ue in (relation.from_ue, relation.to_ue):
            if ue not in self.underlying_evidences:
                raise ModelValidationError(f"relation 引用了不存在的 ue：{ue}")
        self._register_entity(self.relations, relation, "relation_id", "relation")

    def add_proof(self, proof: IndependenceProof) -> None:
        """加入一条独立性证明（G-4 / E-1 / P-1）。

        同一 ``proof_id`` 承载**同一身份**的证明时幂等；内容不同则拒绝——
        绝不静默覆盖。否则 ``relations[].evidence.proof_ids`` 会在无人察觉的
        情况下指向另一条证明。

        「内容相同」的判定与存储层 ``_signature()`` 一致：**忽略 ``created_at``**，
        其余字段（含 ``status`` / ``review`` / ``material_url`` / ``detail`` /
        ``superseded_by``）全部参与比较。这样同一份材料重复导入在内存层与
        SQLite 层行为一致，且保留先到者的 ``created_at``。
        """
        self._register_entity(self.proofs, proof, "proof_id", "proof")

    def add_conflict(self, conflict: ConflictRecord) -> None:
        """加入一条冲突记录（P-1）。

        ``conflict_status`` 参与内容比较：同 ID 把 ``UNRESOLVED`` 改成
        ``RESOLVED`` 会被拒绝，不能借重复导入静默翻转 ``triggers_e0``。
        """
        self._register_entity(self.conflicts, conflict, "conflict_id", "conflict")

    # -- 双向查询 --------------------------------------------------------

    def origins_for_record(self, record_id: str) -> list[str]:
        return sorted(
            oid for oid, o in self.origins.items() if record_id in o.record_ids
        )

    def records_for_origin(self, origin_id: str) -> list[str]:
        origin = self.origins.get(origin_id)
        return list(origin.record_ids) if origin else []

    def evidences_for_origin(self, origin_id: str) -> list[str]:
        origin = self.origins.get(origin_id)
        return list(origin.underlying_evidence_ids) if origin else []

    def origins_for_evidence(self, ue_id: str) -> list[str]:
        return sorted(
            oid for oid, o in self.origins.items() if ue_id in o.underlying_evidence_ids
        )

    def records_for_evidence(self, ue_id: str) -> list[str]:
        ue = self.underlying_evidences.get(ue_id)
        return list(ue.record_ids) if ue else []

    def links_for_element(self, element_id: str) -> list[ClaimEvidenceLink]:
        return [lk for lk in self.links.values() if lk.element_id == element_id]

    def links_for_evidence(self, ue_id: str) -> list[ClaimEvidenceLink]:
        return [lk for lk in self.links.values() if lk.ue_id == ue_id]

    def claims_for_evidence(self, ue_id: str) -> list[str]:
        return sorted({lk.claim_id for lk in self.links_for_evidence(ue_id)})

    def elements_for_evidence(self, ue_id: str) -> list[str]:
        return sorted({lk.element_id for lk in self.links_for_evidence(ue_id)})

    def relations_for_claim(self, claim_id: str) -> list[Relation]:
        return [r for r in self.relations.values() if claim_id in r.claim_ids]

    def element_level_relations_for_claim(self, claim_id: str) -> list[Relation]:
        """只返回要素级关系。Claim 级关系不参与要素定级（Q3）。"""
        return [r for r in self.relations_for_claim(claim_id) if not r.is_claim_level]

    def claim_level_relations_for_claim(self, claim_id: str) -> list[Relation]:
        return [r for r in self.relations_for_claim(claim_id) if r.is_claim_level]

    # -- 校验 ------------------------------------------------------------

    def validate(self) -> None:
        """全图一致性校验。任一失败即抛错，调用方不得吞掉。"""
        # G-4：字典 key 必须与实体自身的 ID 一致。否则「按 key 取到的对象」
        # 与「对象自述的身份」不符，后续按 ID 解析引用会静默错位。
        for table_name, table, id_attr in (
            ("records", self.records, "record_id"),
            ("origins", self.origins, "origin_id"),
            ("underlying_evidences", self.underlying_evidences, "ue_id"),
            ("claims", self.claims, "claim_id"),
            ("links", self.links, "link_id"),
            ("relations", self.relations, "relation_id"),
            ("proofs", self.proofs, "proof_id"),
            ("conflicts", self.conflicts, "conflict_id"),
        ):
            for key, entity in table.items():
                if getattr(entity, id_attr) != key:
                    raise ModelValidationError(
                        f"{table_name}[{key}] 的 {id_attr}="
                        f"{getattr(entity, id_attr)} 与字典键不一致"
                    )
        for rid, rec in self.records.items():
            if sha256_text(rec.raw_text) != rec.raw_text_sha256:
                raise ModelValidationError(f"record {rid} 原文哈希不一致")
        for oid, origin in self.origins.items():
            for rid in origin.record_ids:
                if rid not in self.records:
                    raise ModelValidationError(f"origin {oid} 引用缺失 record {rid}")
            for ue in origin.underlying_evidence_ids:
                if ue not in self.underlying_evidences:
                    raise ModelValidationError(f"origin {oid} 引用缺失 ue {ue}")
        for ue_id, ue in self.underlying_evidences.items():
            for rid in ue.record_ids:
                if rid not in self.records:
                    raise ModelValidationError(f"ue {ue_id} 引用缺失 record {rid}")
            if sha256_text(ue.evidence_text) != ue.evidence_sha256:
                raise ModelValidationError(f"ue {ue_id} 证据哈希不一致")
        for lid, link in self.links.items():
            claim = self.claims.get(link.claim_id)
            if claim is None:
                raise ModelValidationError(f"link {lid} 引用缺失 claim {link.claim_id}")
            if claim.element_by_id(link.element_id) is None:
                raise ModelValidationError(f"link {lid} 引用缺失要素 {link.element_id}")
            if link.ue_id not in self.underlying_evidences:
                raise ModelValidationError(f"link {lid} 引用缺失 ue {link.ue_id}")
            if link.record_id not in self.records:
                raise ModelValidationError(f"link {lid} 引用缺失 record {link.record_id}")
            # R-N1：即使绕过 add_link() 直接注入，也必须在此检出 UE↔Record 错配。
            # 三者分别存在不等于关联有效。
            self._check_link_ue_record(link)
            # G-2：**每一个** link 都必须完成严格子串校验。
            # 不允许用 ``if link.supporting_evidence_span:`` 让空值跳过校验。
            self._check_link_span(link, self.records[link.record_id])
        for rid, rel in self.relations.items():
            for cid in rel.claim_ids:
                if cid not in self.claims:
                    raise ModelValidationError(f"relation {rid} 引用缺失 claim {cid}")
            for ue in (rel.from_ue, rel.to_ue):
                if ue not in self.underlying_evidences:
                    raise ModelValidationError(f"relation {rid} 引用缺失 ue {ue}")
            # F-1：proof_ids 不得悬空。V-6 回退必须保留 Proof 记录，
            # 否则关系会声称拥有一个并不存在的独立性证明。
            for pid in rel.evidence.proof_ids:
                if pid not in self.proofs:
                    raise ModelValidationError(f"relation {rid} 引用缺失 proof {pid}")
        for cfid, cf in self.conflicts.items():
            claim = self.claims.get(cf.claim_id)
            if claim is None:
                raise ModelValidationError(f"conflict {cfid} 引用缺失 claim {cf.claim_id}")
            for eid in cf.element_ids:
                if claim.element_by_id(eid) is None:
                    raise ModelValidationError(
                        f"conflict {cfid} 作用域含缺失要素 {eid}"
                    )

    # -- 孤立 Claim 识别（P0 安全加固）----------------------------------

    @property
    def orphan_claim_ids(self) -> list[str]:
        """没有任何**有效** ``ClaimEvidenceLink`` 关联的 Claim ID（升序）。

        定义（与负责人 2026-11-11 裁决一致）：

        * **孤立 Claim** = 当前图中存在、但没有任何有效 Evidence Link 的 Claim；
        * **有效** = 该 link 的 ``claim_id`` / ``ue_id`` / ``record_id`` 都能在
          **当前图里**解析到真实实体，**且** ``link.record_id`` 属于该 ``ue_id``
          的 ``record_ids``（R-N1：三个对象分别存在不等于关联有效——UE 来自 r2
          却用 r1 的原文支撑，是内部矛盾的证据链，不构成有效关联）。
          判定完全依据图内真实关联关系，**不读取**输入 JSON 里声明的 link
          数量，也不信任被拒绝的 link；
        * **只读**：不修改 ``claims`` / ``links`` / ``elements``，不补造证据，
          也不因为「无证据」删除任何实体（删除会丢失「人工声明了但没证据」
          这一信号）。

        ``verification_status`` **不参与**本判定：一个全部为 ``UNVERIFIED``
        的 link 仍然算「存在关联」，因为孤立与否是**结构**问题，不是核验状态
        问题。本属性**不提供任何「已核验」含义**，也不得被用来把孤立 Claim
        标记成已核验事实。
        """
        linked = {
            link.claim_id
            for link in self.links.values()
            if link.claim_id in self.claims
            and link.ue_id in self.underlying_evidences
            and link.record_id in self.records
            # R-N1：record 必须属于该 UE。条件顺序保证索引安全（先判存在）。
            and link.record_id
            in self.underlying_evidences[link.ue_id].record_ids
        }
        return sorted(cid for cid in self.claims if cid not in linked)

    def stats(self) -> dict[str, int]:
        return {
            "record_count": len(self.records),
            "origin_count": len(self.origins),
            "underlying_evidence_count": len(self.underlying_evidences),
            "claim_count": len(self.claims),
            "element_count": sum(len(c.required_elements) for c in self.claims.values()),
            "link_count": len(self.links),
            "relation_count": len(self.relations),
            "proof_count": len(self.proofs),
            "conflict_count": len(self.conflicts),
            # P0：无任何有效 Evidence Link 的 Claim 数量（只读派生值）。
            # 追加在末尾，不改变既有键的顺序与语义；旧调用方按 key 取值不受影响。
            "orphan_claim_count": len(self.orphan_claim_ids),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "records": {k: v.to_dict() for k, v in self.records.items()},
            "origins": {k: v.to_dict() for k, v in self.origins.items()},
            "underlying_evidences": {
                k: v.to_dict() for k, v in self.underlying_evidences.items()
            },
            "claims": {k: v.to_dict() for k, v in self.claims.items()},
            "links": {k: v.to_dict() for k, v in self.links.items()},
            "relations": {k: v.to_dict() for k, v in self.relations.items()},
            "proofs": {k: v.to_dict() for k, v in self.proofs.items()},
            "conflicts": {k: v.to_dict() for k, v in self.conflicts.items()},
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TopicGraph":
        """反序列化整张图，并**立即执行完整图校验**（G-2）。

        只完成对象构造不等于数据有效：payload 里的 span 可能与 ``raw_text``
        不符，``proof_ids`` 可能悬空。反序列化后直接校验，避免「构造成功、
        使用时报错」的中间态。

        P-1：反序列化**不再直接写字典**，而是走与 ``add_*`` 相同的
        :meth:`_register_entity` 入口——内存 API 与 JSON 导入路径共用同一套
        身份冲突规则，不存在「只修了 add_*、from_dict 仍是旁路」的缺口。
        字典键与实体自述 ID 不一致时立即报错（G-4），不静默改名。
        """
        graph = cls()
        for table_name, id_attr, entity_cls, adder_name in cls._LOAD_ORDER:
            raw = data.get(table_name)
            if raw is None:
                continue
            if not isinstance(raw, Mapping):
                raise ModelValidationError(
                    f"{table_name} 必须是 mapping，得到 {type(raw).__name__}"
                )
            adder = getattr(graph, adder_name)
            for key, payload in raw.items():
                entity = entity_cls.from_dict(payload)
                actual = getattr(entity, id_attr)
                if actual != key:
                    raise ModelValidationError(
                        f"{table_name}[{key}] 的 {id_attr}={actual} 与字典键不一致"
                    )
                adder(entity)
        graph.validate()
        return graph


#: 防回潮断言：模型不得出现 ``shared_basis``。
FORBIDDEN_MODEL_FIELDS: frozenset[str] = frozenset({"shared_basis", "evidence_origin_count"})
