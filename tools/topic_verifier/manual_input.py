"""人工结构化输入（T1-B）。

用户可以直接提供结构化材料（Record / Claim / Element / UE / Link / Relation / Proof），
程序做确定性校验并构建 :class:`~tools.topic_verifier.models.TopicGraph`。

**人工只能提供材料，不能提供结论。** 这是 V-8 的核心约束：
出现 ``claim_level`` / ``element_level`` / ``gate`` / ``publishable_subset``
任一字段，整份输入立即被拒绝。

校验清单（对应实施计划 §2.5 V-1 ~ V-10）：

===========  ==========================================================
V-1          ``supporting_evidence_span`` 必须是对应原文的严格子串
V-2          ``span_offset`` 若给出，必须与子串实际位置一致
V-3          ``supported_element_ids`` 必须存在于该 claim
V-4          ``ue.record_id`` / ``link.ue_id`` / ``link.claim_id`` 必须存在
V-5          ``publisher_id`` 归一化，未命中给 ``unknown:{host}``
V-6          ``HUMAN_VERIFIED`` 必须六字段齐全
V-7          ``as_of`` 必须 ≥ 所有 ``published``
V-8          禁止输入结论字段
V-9          ``relations[].element_ids`` 中的 ID 必须存在
V-10         任一校验失败 → 该条目不进入计算，记入 ``rejected_items[]``
===========  ==========================================================
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping, Sequence

from .input_handler import (
    InputValidationError,
    canonicalize_url,
    normalize_publisher_id,
    split_questions,
)
from .models import (
    Claim,
    ClaimEvidenceLink,
    ConflictRecord,
    Element,
    EntityConflictError,
    EvidenceRef,
    FetchStatus,
    IndependenceProof,
    ModelValidationError,
    ProofStatus,
    Record,
    Relation,
    ReportingOrigin,
    ReviewRecord,
    TZ_CN,
    TopicGraph,
    TopicInput,
    UnderlyingEvidence,
    parse_iso_datetime,
    stable_id,
    validate_id,
)

__all__ = [
    "ManualInputError",
    "FORBIDDEN_CONCLUSION_FIELDS",
    "RejectedItem",
    "ManualBundle",
    "load_manual_bundle",
    "scan_forbidden_fields",
]

SCHEMA_VERSION = "tv-manual-1"

#: V-8：人工输入禁止出现的结论字段。
#:
#: **键名必须与 ``models.py`` 中真实存在的字段一致**，否则拒绝逻辑会被绕过。
#: 旧集合只写了 ``claim_level`` / ``element_level``，但 ``Claim`` 的真实字段是
#: ``level`` / ``element_level_summary``（``models.py:1082`` / ``:1084``），
#: 于是 ``{"level": "E0"}`` 既不被 V-8 拦截、也不被 ``_build_claim`` 读取，
#: 安全性只能靠「构造器恰好不读该键」这种隐式行为。本集合把真实字段名补齐，
#: 让「人工不得声明等级 / 发布结论」从隐式约定变成显式拒绝。
#:
#: 分类原则：只收系统内部计算、核验、发布控制三类字段。**不收**人工输入
#: 合法拥有的业务字段（``claim_id`` / ``claim_text`` / ``claim_evidence_model`` /
#: ``required_elements`` / ``derived_from_claim_id`` / ``claim_kind`` /
#: ``created_at``），也不收跨模型合法的通用字段 ``conflicts``（
#: ``_build_conflict`` 会读取）与 ``superseded_by``（版本管理，不属于上述三类）。
FORBIDDEN_CONCLUSION_FIELDS: frozenset[str] = frozenset(
    {
        # -- 等级：由系统按证据强度计算，人工不得声明 -------------------
        "level",  # Claim.level：主张等级
        "level_basis",  # Claim.level_basis：等级依据
        "level_reasons",  # Claim.level_reasons：等级理由
        "element_level_summary",  # Claim.element_level_summary：要素等级汇总
        # -- 核验计数：由系统遍历证据链计算 -----------------------------
        "independent_support_count_by_element",  # 每要素独立支持数
        "counts",  # Claim.counts：ClaimCounts 汇总
        # -- 发布控制：决定「能不能发、发哪一部分」---------------------
        "publishable_subset",  # 可发布子集
        "publish_constraint",  # 发布约束
        "blocking_elements",  # 阻断发布的要素
        "output_class",  # 输出分类，决定是否可发布
        "reduced_claim_text",  # 降级后的可发布文本
        "gate",  # 发布闸门结论
        # -- 历史别名：模型中不存在，保留拒绝以防用旧名绕过 ------------
        "claim_level",
        "element_level",
    }
)


class ManualInputError(InputValidationError):
    """人工输入整体被拒绝。"""


@dataclass
class RejectedItem:
    """V-10：被拒绝的条目。必须全量输出，不得静默丢弃。"""

    kind: str
    item_id: str | None
    path: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "item_id": self.item_id,
            "path": self.path,
            "reason": self.reason,
        }


@dataclass
class ManualBundle:
    """人工结构化输入的解析结果。"""

    topic: TopicInput
    graph: TopicGraph
    rejected_items: list[RejectedItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION

    @property
    def has_rejections(self) -> bool:
        return bool(self.rejected_items)

    def summary(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "topic_id": self.topic.topic_id,
            "stats": self.graph.stats(),
            "rejected_count": len(self.rejected_items),
            "warning_count": len(self.warnings),
            "rejected_items": [r.to_dict() for r in self.rejected_items],
            "warnings": list(self.warnings),
        }


# ---------------------------------------------------------------------------
# V-8：结论字段扫描
# ---------------------------------------------------------------------------


def scan_forbidden_fields(data: Any, path: str = "$") -> list[str]:
    """递归扫描结论字段，返回 ``$.claims[0].claim_level`` 形式的路径列表。"""
    hits: list[str] = []
    if isinstance(data, Mapping):
        for key, value in data.items():
            child = f"{path}.{key}"
            if key in FORBIDDEN_CONCLUSION_FIELDS:
                hits.append(child)
            hits.extend(scan_forbidden_fields(value, child))
    elif isinstance(data, (list, tuple)):
        for idx, value in enumerate(data):
            hits.extend(scan_forbidden_fields(value, f"{path}[{idx}]"))
    return hits


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


def _find_span(span: str, raw: str, offset: Sequence[int] | None = None) -> str | None:
    """校验 ``span`` 是否为 ``raw`` 的**严格子串**（V-1）。

    刻意不做空白归一化：裁决要求「严格子串」，任何模糊匹配都会让
    ``supporting_evidence_span`` 失去可回溯性。找不到就返回 ``None``，
    调用方必须拒绝该条目，**不得**降级成「无 span 的 link」。

    返回 ``"exact"`` 表示匹配成功。
    """
    if not span or not raw:
        return None
    idx = raw.find(span)
    if idx < 0:
        return None
    if offset is not None:
        try:
            start, end = int(offset[0]), int(offset[1])
        except (TypeError, ValueError, IndexError):
            return None
        if start != idx or end != idx + len(span):
            return None
    return "exact"


def _require(data: Mapping[str, Any], key: str, path: str) -> Any:
    if key not in data or data[key] in (None, "", [], {}):
        raise ManualInputError(f"{path}.{key} 为必填字段，不能为空")
    return data[key]


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _normalize_optional_text(value: Any) -> str | None:
    """人工输入的可选文本字段规范化（E-2）。

    只做**首尾**空白裁剪：

    * ``None`` → ``None``
    * 字符串 ``strip()``
    * ``strip()`` 后为空 → ``None``
    * 内部内容原样保留（不做大小写、路径、内部空格或标点归一化）

    规范化结果同时用于身份 ID 计算与对象保存，两者必须同源。
    """
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_review(value: Any, path: str) -> ReviewRecord | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ManualInputError(f"{path} 必须是对象")
    return ReviewRecord(
        reviewer=str(value.get("reviewer") or ""),
        reviewed_at=str(value.get("reviewed_at") or ""),
        reason=str(value.get("reason") or ""),
        materials=tuple(str(m) for m in _as_list(value.get("materials"))),
        claim_ids=tuple(str(c) for c in _as_list(value.get("claim_ids"))),
        conclusion=str(value.get("conclusion") or ""),
        conclusion_detail=(
            None if value.get("conclusion_detail") is None else str(value["conclusion_detail"])
        ),
    )


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def load_manual_bundle(source: str | os.PathLike[str] | Mapping[str, Any]) -> ManualBundle:
    """解析人工结构化输入。

    ``source`` 可以是 JSON 文件路径，也可以直接是已解析的 mapping（便于测试）。
    """
    data = _load_json(source)
    if not isinstance(data, Mapping):
        raise ManualInputError("人工输入根节点必须是 JSON 对象")

    # ---- V-8：先扫结论字段，命中即拒绝整份文件 -------------------------
    hits = scan_forbidden_fields(data)
    if hits:
        raise ManualInputError(
            "人工输入不得包含结论字段（V-8），出现位置：\n  "
            + "\n  ".join(hits)
            + "\n人工只能提供材料，等级与闸门由程序计算。"
        )

    schema_version = str(data.get("schema_version") or "")
    if schema_version != SCHEMA_VERSION:
        raise ManualInputError(
            f"schema_version 必须为 {SCHEMA_VERSION!r}，实际 {schema_version!r}"
        )

    rejected: list[RejectedItem] = []
    warnings: list[str] = []

    topic = _build_topic(data, rejected)
    as_of_dt = parse_iso_datetime(topic.as_of, "as_of")
    graph = TopicGraph()

    # ---- records ------------------------------------------------------
    records_by_id: dict[str, Record] = {}
    for idx, item in enumerate(_as_list(data.get("sources"))):
        path = f"$.sources[{idx}]"
        try:
            record = _build_record(item, path, warnings, as_of_dt)
            graph.add_record(record)
        except EntityConflictError as exc:
            # P-1 / V-10：单条身份冲突只拒绝这一条，不影响其它合法记录。
            rejected.append(RejectedItem("record", _maybe_id(item), path, str(exc)))
            continue
        except ModelValidationError as exc:
            raise ManualInputError(f"{path} 记录非法：{exc}") from exc
        records_by_id.setdefault(record.record_id, record)

    # ---- underlying evidences ----------------------------------------
    ue_by_id: dict[str, UnderlyingEvidence] = {}
    for idx, item in enumerate(_as_list(data.get("evidences"))):
        path = f"$.evidences[{idx}]"
        try:
            ue = _build_ue(item, path, records_by_id)
            graph.add_underlying_evidence(ue)
            ue_by_id[ue.ue_id] = ue
        except _Reject as rej:
            rejected.append(RejectedItem("evidence", rej.item_id, path, rej.reason))
        except ModelValidationError as exc:
            rejected.append(
                RejectedItem("evidence", _maybe_id(item), path, str(exc))
            )

    # ---- origins（多对多：origin ↔ record / origin ↔ ue）--------------
    for idx, item in enumerate(_as_list(data.get("origins"))):
        path = f"$.origins[{idx}]"
        try:
            origin = _build_origin(item, path, records_by_id, ue_by_id)
            graph.add_origin(origin)
        except _Reject as rej:
            rejected.append(RejectedItem("origin", rej.item_id, path, rej.reason))
        except ModelValidationError as exc:
            rejected.append(RejectedItem("origin", _maybe_id(item), path, str(exc)))

    # ---- claims -------------------------------------------------------
    for idx, item in enumerate(_as_list(data.get("claims"))):
        path = f"$.claims[{idx}]"
        try:
            claim = _build_claim(item, path)
            graph.add_claim(claim)
        except EntityConflictError as exc:
            # P-1 / V-10：同 ID 不同内容的 claim 被拒绝，其余 claim 照常导入。
            rejected.append(RejectedItem("claim", _maybe_id(item), path, str(exc)))
        except ModelValidationError as exc:
            raise ManualInputError(f"{path} 主张非法：{exc}") from exc

    # ---- links --------------------------------------------------------
    for idx, item in enumerate(_as_list(data.get("links"))):
        path = f"$.links[{idx}]"
        for sub_path, link in _build_links(item, path, graph, records_by_id):
            if isinstance(link, _Reject):
                rejected.append(RejectedItem("link", link.item_id, sub_path, link.reason))
                continue
            try:
                graph.add_link(link)
            except ModelValidationError as exc:
                rejected.append(RejectedItem("link", link.link_id, sub_path, str(exc)))

    # ---- relations ----------------------------------------------------
    for idx, item in enumerate(_as_list(data.get("relations"))):
        path = f"$.relations[{idx}]"
        try:
            relation = _build_relation(item, path, warnings)
            graph.add_relation(relation)
        except _Reject as rej:
            rejected.append(RejectedItem("relation", rej.item_id, path, rej.reason))
        except ModelValidationError as exc:
            rejected.append(
                RejectedItem("relation", _maybe_id(item), path, str(exc))
            )

    # ---- independence proofs -----------------------------------------
    for idx, item in enumerate(_as_list(data.get("independence_proofs"))):
        path = f"$.independence_proofs[{idx}]"
        try:
            proof = _build_proof(item, path, warnings)
            graph.add_proof(proof)
        except _Reject as rej:
            rejected.append(RejectedItem("proof", rej.item_id, path, rej.reason))
        except ModelValidationError as exc:
            rejected.append(RejectedItem("proof", _maybe_id(item), path, str(exc)))

    # ---- F-1：清理悬空 proof 引用 ------------------------------------
    # relations 先于 proofs 构建，若某条 relation 引用了构建失败的 proof，
    # 该引用会悬空。V-6 回退已保证「审核记录不全」不再导致 Proof 丢失，
    # 这里只处理其它真实的构建失败，按 V-10 记入 rejected_items 而非静默吞掉。
    for rid in list(graph.relations):
        rel = graph.relations[rid]
        missing = [p for p in rel.evidence.proof_ids if p not in graph.proofs]
        if missing:
            del graph.relations[rid]
            rejected.append(
                RejectedItem(
                    "relation",
                    rid,
                    f"$.relations[{rid}]",
                    f"引用了不存在的 proof：{', '.join(missing)}，拒绝该关系",
                )
            )

    # ---- conflicts（T1 只做结构校验，绑定到 Claim 留给 T5）------------
    for idx, item in enumerate(_as_list(data.get("conflicts"))):
        path = f"$.conflicts[{idx}]"
        try:
            conflict = _build_conflict(item, path)
            if conflict.claim_id not in graph.claims:
                raise _Reject(None, f"引用了不存在的 claim：{conflict.claim_id}")
            claim = graph.claims[conflict.claim_id]
            for eid in conflict.element_ids:
                if claim.element_by_id(eid) is None:
                    raise _Reject(
                        conflict.conflict_id,
                        f"作用域含 claim {conflict.claim_id} 下不存在的要素：{eid}",
                    )
            graph.add_conflict(conflict)
        except _Reject as rej:
            rejected.append(RejectedItem("conflict", rej.item_id, path, rej.reason))
        except ModelValidationError as exc:
            rejected.append(RejectedItem("conflict", _maybe_id(item), path, str(exc)))

    # ---- V-7 已在 _build_record 内逐条校验，这里不再后置删除记录 -------
    graph.validate()

    return ManualBundle(
        topic=topic,
        graph=graph,
        rejected_items=rejected,
        warnings=warnings,
        schema_version=schema_version,
    )


# ---------------------------------------------------------------------------
# 内部异常：条目级拒绝（V-10）
# ---------------------------------------------------------------------------


class _Reject(Exception):
    def __init__(self, item_id: str | None, reason: str):
        super().__init__(reason)
        self.item_id = item_id
        self.reason = reason


def _maybe_id(item: Any) -> str | None:
    """从原始输入里取出实体自身的 ID，用于 ``rejected_items``（V-10）。

    KL-1：键列表必须覆盖**所有**实体类型，且把专属键放在通用键之前——
    ``conflict`` 的 payload 同时带 ``conflict_id`` 与 ``claim_id``，若先匹配
    ``claim_id`` 就会把拒绝记录挂到错误的实体上。
    """
    if isinstance(item, Mapping):
        for key in (
            "record_id",
            "ue_id",
            "origin_id",
            "link_id",
            "relation_id",
            "proof_id",
            "conflict_id",
            "claim_id",
        ):
            if item.get(key):
                return str(item[key])
    return None


def _load_json(source: Any) -> Any:
    if isinstance(source, Mapping):
        return source
    path = os.fspath(source)
    if not os.path.isfile(path):
        raise ManualInputError(f"输入文件不存在：{path}")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        raise ManualInputError(f"JSON 解析失败：{path}（{exc}）") from exc


# ---------------------------------------------------------------------------
# 各实体构造
# ---------------------------------------------------------------------------


def _build_topic(data: Mapping[str, Any], rejected: list[RejectedItem]) -> TopicInput:
    topic = data.get("topic")
    if not isinstance(topic, Mapping):
        raise ManualInputError("$.topic 必须是对象")
    title = str(topic.get("title") or "").strip() or None
    raw_url = str(topic.get("source_url") or "").strip() or None
    if not title and not raw_url:
        raise ManualInputError("$.topic 至少需要 title 或 source_url")

    as_of_raw = topic.get("as_of")
    if as_of_raw in (None, ""):
        as_of = datetime.now(TZ_CN).replace(microsecond=0).isoformat()
    else:
        try:
            from .models import normalize_iso_datetime

            as_of = normalize_iso_datetime(str(as_of_raw), "topic.as_of")
        except ModelValidationError as exc:
            raise ManualInputError(f"$.topic.as_of 非法：{exc}") from exc

    canonical = canonicalize_url(raw_url) if raw_url else None
    topic_id = stable_id("tp", "json", (title or "").lower(), canonical or "", as_of)

    return TopicInput(
        topic_id=topic_id,
        mode="json",
        as_of=as_of,
        title=title,
        source_url=canonical,
        topic_description=str(topic.get("topic_description") or "").strip() or None,
        investigation_questions=split_questions(topic.get("investigation_questions")),
        created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
    )


def _build_record(
    item: Any, path: str, warnings: list[str], as_of_dt: Any = None
) -> Record:
    if not isinstance(item, Mapping):
        raise ManualInputError(f"{path} 必须是对象")
    record_id = validate_id(str(_require(item, "record_id", path)), f"{path}.record_id")
    url = str(_require(item, "url", path))
    raw_text = str(item.get("raw_text") or "")
    if not raw_text:
        warnings.append(f"{path} 未提供 raw_text，引用它的证据将被拒绝（V-1 无法校验）")

    published = str(item["published"]) if item.get("published") else None
    if published and as_of_dt is not None:
        # V-7：as_of 必须 ≥ 所有 published
        if parse_iso_datetime(published, f"{path}.published") > as_of_dt:
            raise ManualInputError(
                f"{path}.published={published} 晚于 topic.as_of（V-7）"
            )

    publisher_id = str(item.get("publisher_id") or "").strip() or normalize_publisher_id(url)
    fetch_status = str(item.get("fetch_status") or FetchStatus.MANUAL_PASTE.value)
    if fetch_status not in {s.value for s in FetchStatus}:
        raise ManualInputError(f"{path}.fetch_status 非法：{fetch_status!r}")

    return Record(
        record_id=record_id,
        url=url,
        canonical_url=canonicalize_url(url),
        publisher_id=publisher_id,
        fetch_status=fetch_status,
        title=str(item.get("title") or ""),
        raw_text=raw_text,
        raw_text_sha256=str(item.get("raw_text_sha256") or ""),
        content_type=str(item.get("content_type") or "text/html"),
        published=published,
        fetched_at=(str(item["fetched_at"]) if item.get("fetched_at") else None),
        created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
    )


def _build_ue(
    item: Any, path: str, records_by_id: Mapping[str, Record]
) -> UnderlyingEvidence:
    if not isinstance(item, Mapping):
        raise _Reject(None, f"{path} 必须是对象")
    ue_id = str(item.get("ue_id") or "")
    span = str(item.get("span") or item.get("evidence_text") or "")

    record_ids = [str(r) for r in _as_list(item.get("record_ids"))]
    if item.get("record_id"):
        record_ids.append(str(item["record_id"]))
    record_ids = list(dict.fromkeys(record_ids))

    if not record_ids:
        raise _Reject(ue_id or None, "必须提供 record_id 或 record_ids（V-4）")
    for rid in record_ids:
        if rid not in records_by_id:
            raise _Reject(ue_id or None, f"引用了不存在的 record：{rid}（V-4）")

    # V-1：span 必须是某条 record 原文的子串
    matched: str | None = None
    for rid in record_ids:
        raw = records_by_id[rid].raw_text
        mode = _find_span(span, raw, item.get("span_offset"))
        if mode:
            matched = mode
            break
    if matched is None:
        raise _Reject(
            ue_id or None,
            "span 不是对应原文的严格子串，拒绝该证据（V-1）",
        )

    return UnderlyingEvidence(
        ue_id=validate_id(ue_id, f"{path}.ue_id"),
        evidence_text=span,
        record_ids=tuple(record_ids),
        evidence_sha256=str(item.get("evidence_sha256") or ""),
        independence_status=str(
            item.get("independence_status") or ProofStatus.UNVERIFIED.value
        ),
        document_assertion_type=(
            None
            if item.get("document_assertion_type") is None
            else str(item["document_assertion_type"])
        ),
        created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
    )


def _build_origin(
    item: Any,
    path: str,
    records_by_id: Mapping[str, Record],
    ue_by_id: Mapping[str, UnderlyingEvidence],
) -> ReportingOrigin:
    """构造 ReportingOrigin。``record_ids`` 与 ``underlying_evidence_ids`` 都是多对多边。"""
    if not isinstance(item, Mapping):
        raise _Reject(None, f"{path} 必须是对象")

    origin_id = str(item.get("origin_id") or "")
    record_ids = [str(r) for r in _as_list(item.get("record_ids"))]
    if item.get("record_id"):
        record_ids.append(str(item["record_id"]))
    record_ids = list(dict.fromkeys(record_ids))
    if not record_ids:
        raise _Reject(origin_id or None, "origin 至少需要一条 record_ids")

    for rid in record_ids:
        if rid not in records_by_id:
            raise _Reject(origin_id or None, f"origin 引用了不存在的 record：{rid}（V-4）")

    ue_ids = [str(u) for u in _as_list(item.get("underlying_evidence_ids"))]
    if item.get("ue_id"):
        ue_ids.append(str(item["ue_id"]))
    ue_ids = list(dict.fromkeys(ue_ids))
    for ue_id in ue_ids:
        if ue_id not in ue_by_id:
            raise _Reject(origin_id or None, f"origin 引用了不存在的 ue：{ue_id}（V-4）")

    publisher_id = str(item.get("publisher_id") or "").strip() or records_by_id[
        record_ids[0]
    ].publisher_id

    if not origin_id:
        origin_id = stable_id("org", publisher_id, ",".join(record_ids))

    return ReportingOrigin(
        origin_id=validate_id(origin_id, f"{path}.origin_id"),
        publisher_id=publisher_id,
        record_ids=tuple(record_ids),
        underlying_evidence_ids=tuple(ue_ids),
        independence_status=str(
            item.get("independence_status") or ProofStatus.UNVERIFIED.value
        ),
        created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
    )


def _build_claim(item: Any, path: str) -> Claim:
    if not isinstance(item, Mapping):
        raise ManualInputError(f"{path} 必须是对象")
    claim_id = validate_id(str(_require(item, "claim_id", path)), f"{path}.claim_id")
    claim_text = str(_require(item, "claim_text", path))
    model = str(_require(item, "claim_evidence_model", path))

    raw_elements = _as_list(item.get("elements") or item.get("required_elements"))
    if not raw_elements:
        raise ManualInputError(f"{path} 必须至少有一个 element")

    elements: list[Element] = []
    for eidx, raw in enumerate(raw_elements):
        epath = f"{path}.elements[{eidx}]"
        if not isinstance(raw, Mapping):
            raise ManualInputError(f"{epath} 必须是对象")
        element_id = str(_require(raw, "element_id", epath))
        element_type = str(_require(raw, "element_type", epath))
        value = str(_require(raw, "value", epath))
        provided_material = raw.get("is_material")
        elements.append(
            Element.create(
                element_id=element_id,
                claim_id=claim_id,
                element_type=element_type,
                value=value,
                is_material=None if provided_material is None else bool(provided_material),
                source_span=(
                    None if raw.get("source_span") is None else str(raw["source_span"])
                ),
                claim_origin_span=(
                    None
                    if item.get("claim_origin_span") is None
                    else str(item["claim_origin_span"])
                ),
            )
        )

    return Claim(
        claim_id=claim_id,
        claim_text=claim_text,
        claim_evidence_model=model,
        required_elements=tuple(elements),
        derived_from_claim_id=(
            None
            if item.get("derived_from_claim_id") is None
            else str(item["derived_from_claim_id"])
        ),
        claim_kind=None if item.get("claim_kind") is None else str(item["claim_kind"]),
        created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
    )


def _build_links(
    item: Any,
    path: str,
    graph: TopicGraph,
    records_by_id: Mapping[str, Record],
) -> list[tuple[str, Any]]:
    """把一条输入展开成若干 (子路径, ClaimEvidenceLink | _Reject)。

    支持 ``element_id``（单要素）与 ``element_ids``（多要素）两种写法；
    多要素会展开为多条独立 link —— 每个要素单独核验，不得互相借用。
    """
    if not isinstance(item, Mapping):
        return [(path, _Reject(None, f"{path} 必须是对象"))]

    claim_id = str(item.get("claim_id") or "")
    ue_id = str(item.get("ue_id") or "")
    record_id = str(item.get("record_id") or "")

    element_ids: list[str] = []
    if item.get("element_id"):
        element_ids.append(str(item["element_id"]))
    element_ids.extend(str(e) for e in _as_list(item.get("element_ids") or item.get("supported_element_ids")))
    element_ids = list(dict.fromkeys([e for e in element_ids if e]))

    if not claim_id:
        return [(path, _Reject(None, "link 缺少 claim_id（V-4）"))]
    claim = graph.claims.get(claim_id)
    if claim is None:
        return [(path, _Reject(None, f"link 引用了不存在的 claim：{claim_id}（V-4）"))]
    if not ue_id or ue_id not in graph.underlying_evidences:
        return [(path, _Reject(None, f"link 引用了不存在的 ue：{ue_id!r}（V-4）"))]
    if not element_ids:
        return [(path, _Reject(None, "link 必须至少声明一个 element_id"))]

    span = item.get("supporting_evidence_span")
    span_text = None if span is None else str(span)
    support_type = str(item.get("support_type") or "direct")
    verification_status = str(item.get("verification_status") or ProofStatus.UNVERIFIED.value)

    # record_id 缺省时从 ue 推导
    if not record_id:
        ue = graph.underlying_evidences[ue_id]
        record_id = ue.record_ids[0] if ue.record_ids else ""

    results: list[tuple[str, Any]] = []
    for eidx, element_id in enumerate(element_ids):
        sub_path = f"{path}.element_ids[{eidx}]"
        if claim.element_by_id(element_id) is None:
            results.append(
                (sub_path, _Reject(None, f"要素不属于 claim {claim_id}：{element_id}（V-3）"))
            )
            continue
        if record_id not in records_by_id:
            results.append(
                (sub_path, _Reject(None, f"link 引用了不存在的 record：{record_id!r}（V-4）"))
            )
            continue

        # V-1：span 是人工模式的必需材料，且必须是原文严格子串。
        # 缺失 span 时不得降级成「无 span 的 link」（D-11），也不得让该 link
        # 以任何已核验状态入库——否则「不填 span + 自填 HUMAN_VERIFIED」
        # 就能绕过整条证据链。
        if span_text is None or not span_text.strip():
            results.append(
                (
                    sub_path,
                    _Reject(
                        None,
                        "link 缺少 supporting_evidence_span，人工模式不接受"
                        "无原文锚点的 link（V-1）",
                    ),
                )
            )
            continue
        raw = records_by_id[record_id].raw_text
        if _find_span(span_text, raw, item.get("span_offset")) is None:
            results.append(
                (
                    sub_path,
                    _Reject(
                        None,
                        "supporting_evidence_span 不是对应原文的严格子串，拒绝该 link（V-1）",
                    ),
                )
            )
            continue

        link_id = str(
            item.get("link_id")
            or stable_id("lnk", claim_id, element_id, ue_id, record_id)
        )
        try:
            link = ClaimEvidenceLink(
                link_id=link_id,
                claim_id=claim_id,
                element_id=element_id,
                ue_id=ue_id,
                record_id=record_id,
                support_type=support_type,
                supporting_evidence_span=span_text,
                verification_status=verification_status,
                created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
            )
        except ModelValidationError as exc:
            results.append((sub_path, _Reject(link_id, str(exc))))
            continue
        results.append((sub_path, link))
    return results


def _build_relation(item: Any, path: str, warnings: list[str]) -> Relation:
    if not isinstance(item, Mapping):
        raise _Reject(None, f"{path} 必须是对象")

    relation_class = str(item.get("relation_class") or item.get("class") or "")
    relation_type = str(item.get("relation_type") or item.get("type") or "")
    from_ue = str(item.get("from_ue") or item.get("from") or "")
    to_ue = str(item.get("to_ue") or item.get("to") or "")

    claim_ids = [str(c) for c in _as_list(item.get("claim_ids"))]
    if item.get("claim_id"):
        claim_ids.append(str(item["claim_id"]))
    claim_ids = list(dict.fromkeys(claim_ids))

    element_ids = [str(e) for e in _as_list(item.get("element_ids"))]

    evidence_raw = item.get("evidence")
    if isinstance(evidence_raw, Mapping):
        evidence = EvidenceRef(
            proof_ids=tuple(str(p) for p in _as_list(evidence_raw.get("proof_ids"))),
            material_url=(
                None
                if evidence_raw.get("material_url") is None
                else str(evidence_raw["material_url"])
            ),
            detail=(
                None if evidence_raw.get("detail") is None else str(evidence_raw["detail"])
            ),
        )
    elif evidence_raw is None:
        evidence = EvidenceRef()
    else:
        raise _Reject(None, f"{path}.evidence 必须是对象")

    review = _parse_review(item.get("review"), f"{path}.review")
    status = str(item.get("status") or ProofStatus.UNVERIFIED.value)

    relation_id = str(
        item.get("relation_id")
        or stable_id(
            "rel",
            relation_class,
            relation_type,
            from_ue,
            to_ue,
            ",".join(claim_ids),
            ",".join(element_ids),
        )
    )

    # V-6（冻结设计 §0.3）：关系层同样回退，不拒绝整条关系。
    # G-7：回退必须留痕。否则审计时无法区分「用户本来就没写 HUMAN_VERIFIED」
    # 与「写了但被系统降级」，而 relation 是 MUST_LINK / CONFLICT 判定的核心
    # 输入，降级却不留记录会让判定依据无法复现。
    if status == ProofStatus.HUMAN_VERIFIED.value and (
        review is None or not review.is_complete()
    ):
        missing = "review 缺失" if review is None else (
            "缺少 " + ", ".join(review.missing_fields())
        )
        status = ProofStatus.UNVERIFIED.value
        warnings.append(
            f"{path}: 提交状态 HUMAN_VERIFIED 但审核记录不完整（{missing}），"
            f"已按 V-6 回退为 UNVERIFIED（relation_id={relation_id}，"
            f"关系记录已保留）"
        )

    return Relation(
        relation_id=relation_id,
        relation_class=relation_class,
        relation_type=relation_type,
        from_ue=from_ue,
        to_ue=to_ue,
        claim_ids=tuple(claim_ids),
        element_ids=tuple(element_ids),
        evidence=evidence,
        status=status,
        review=review,
        relation_code=(
            None if item.get("relation_code") is None else str(item["relation_code"])
        ),
        created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
    )


def _build_proof(item: Any, path: str, warnings: list[str]) -> IndependenceProof:
    if not isinstance(item, Mapping):
        raise _Reject(None, f"{path} 必须是对象")
    proof_id = str(item.get("proof_id") or "")
    object_type = str(item.get("object_type") or "")
    subject_id = str(item.get("subject_id") or "")
    status = str(item.get("status") or ProofStatus.UNVERIFIED.value)

    if not object_type:
        raise _Reject(proof_id or None, "缺少 object_type")
    if not subject_id:
        raise _Reject(proof_id or None, "缺少 subject_id")

    review = _parse_review(item.get("review"), f"{path}.review")
    # E-2：先规范化，再用于身份计算与对象构造——ID 与实际存储值必须同源。
    material_url = _normalize_optional_text(item.get("material_url"))
    detail = _normalize_optional_text(item.get("detail"))

    # V-6（冻结设计 §0.3）：HUMAN_VERIFIED 缺审核字段时**回退为 UNVERIFIED**，
    # 不拒绝整份输入、不丢弃对象。
    # P-5：回退必须说明**缺了哪些字段**，与 Relation 层（G-7）保持同一信息完整度，
    # 否则审计时无法判断是「用户没写」还是「系统降级」。
    downgraded = False
    missing_detail = ""
    if status == ProofStatus.HUMAN_VERIFIED.value:
        if review is None or not review.is_complete():
            status = ProofStatus.UNVERIFIED.value
            downgraded = True
            missing_detail = (
                "review 缺失"
                if review is None
                else "缺少 " + ", ".join(review.missing_fields())
            )

    # G-5：身份只由「证明对象 + 证明材料」决定。
    # status / review / created_at 是**状态**而不是身份——把它们放进 ID 会让
    # 同一份证明在状态变化后换 ID（引用漂移）；反过来，只用
    # (object_type, subject_id) 会让不同材料撞成同一个 ID（静默合并）。
    # E-3：两个身份字段都为空时**不允许**自动生成 ID——否则任意两条
    # 「无材料」的证明都会撞成同一个 ID。必须由调用方给出显式 proof_id。
    if not proof_id:
        if not material_url and not detail:
            raise _Reject(
                None,
                f"{path}: material_url 与 detail 均为空，无法生成稳定的证明身份，"
                "必须显式提供 proof_id（或提供 material_url / detail）",
            )
        proof_id = stable_id(
            "pf",
            object_type,
            subject_id,
            material_url or "",
            detail or "",
        )

    proof = IndependenceProof(
        proof_id=validate_id(proof_id, f"{path}.proof_id"),
        object_type=object_type,
        subject_id=subject_id,
        status=status,
        review=review,
        material_url=material_url,
        detail=detail,
        created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
    )
    if downgraded:
        warnings.append(
            f"{path}: 提交状态 HUMAN_VERIFIED 但审核记录不完整（{missing_detail}），"
            f"已按 V-6 回退为 UNVERIFIED（proof_id={proof.proof_id}，证明记录已保留）"
        )
    return proof


def _build_conflict(item: Any, path: str) -> ConflictRecord:
    if not isinstance(item, Mapping):
        raise _Reject(None, f"{path} 必须是对象")
    conflict_id = str(item.get("conflict_id") or "")
    claim_id = str(item.get("claim_id") or "")
    if not claim_id:
        raise _Reject(conflict_id or None, "缺少 claim_id")

    return ConflictRecord(
        conflict_id=conflict_id or stable_id("cf", claim_id, str(item.get("element_ids"))),
        claim_id=claim_id,
        element_ids=tuple(str(e) for e in _as_list(item.get("element_ids"))),
        conflict_scope=str(item.get("conflict_scope") or "ELEMENT"),
        conflict_reason=str(item.get("conflict_reason") or "TRUE_FACTUAL_CONFLICT"),
        conflict_status=str(item.get("conflict_status") or "UNRESOLVED"),
        supporting_evidence_ids=tuple(
            str(x) for x in _as_list(item.get("supporting_evidence_ids"))
        ),
        contradicting_evidence_ids=tuple(
            str(x) for x in _as_list(item.get("contradicting_evidence_ids"))
        ),
        contradicted_elements=tuple(
            str(x) for x in _as_list(item.get("contradicted_elements"))
        ),
        conflict_reason_detail=(
            None
            if item.get("conflict_reason_detail") is None
            else str(item["conflict_reason_detail"])
        ),
        resolution_evidence_ids=tuple(
            str(x) for x in _as_list(item.get("resolution_evidence_ids"))
        ),
        resolution_status=str(item.get("resolution_status") or "PENDING"),
        resolution_review=_parse_review(item.get("resolution_review"), f"{path}.resolution_review"),
        created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
    )
