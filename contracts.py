"""PHASE-15 跨模块契约层（LINE D）。

## 为什么需要这一层

PHASE-14 结束时，同一批数据在不同模块里有**四套不同的口径**，而且都不算错：

    claim_key     实体键#谓词，`manchestercity#OTHER`      （去重身份）
    subject_key   历史遗留短键，同一实体有 `manutd` / `manchester united` 两种
    fact_id       派生维度，只存在于 evidence.payload，无独立对象
    entity_id     正式实体是 `ent_<type>_<hash>`，候选也是同一个前缀

这四套各自可用，一旦跨模块 join 就出问题：`fact_id` 在 Claim 层算一次、
在 Event 层又算一次，两次结果可能不同而无人察觉；时间字段有的带 Z、
有的带 +00:00、有的是空字符串，排序时空字符串排在最前。

本模块**不碰任何既有表结构**，只提供：

  1. 统一 ID 规范与生成/校验（`new_id` / `parse_id` / `validate_id`）；
  2. 规范键与历史键映射入口（`key_of` / `legacy_keys`）；
  3. 统一时间字段定义（`to_utc` / `now_iso`，强制 `Z` 后缀，禁止空串）；
  4. 统一来源独立性指标定义（`IndependenceMetrics`，五个指标各给口径）；
  5. 模块间输入输出契约（`CONTRACTS` 声明 + `validate_payload` 强校验）；
  6. 契约版本标识（`CONTRACT_VERSION`）；
  7. 一致性自检（`self_check`）。

## 一条硬规则：空值三态

数据库里 `NULL`、`''`、`'UNKNOWN'` 混用，会让「没采到」和「采到了但没值」
无法区分。本层强制三态：

    MISSING          字段未采集 —— 允许，但必须显式标记
    NOT_APPLICABLE   该类型对象天然没有这个字段（如 Fact 没有 URL）
    UNKNOWN          采集到了，但内容未知（如域名未登记发布方）

契约里任何字段的取值不得用 `''` 表示「没有」，必须用上述三态之一。
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

CONTRACT_VERSION = "p15.1"

# ============================================================================
# 1. 统一 ID 规范
# ============================================================================

# 前缀 → (含义, body 构造方式)。body 一律是 12 位小写十六进制，
# 由确定性输入哈希得到，因此同输入必得同 ID（幂等的前提）。
ID_PREFIXES: dict[str, str] = {
    "src": "来源（sources.domain 的稳定标识）",
    "raw": "原始条目",
    "ent": "实体（正式实体与候选共用，靠 entity_type 区分）",
    "clm": "主张（claim）",
    "evd": "证据（evidence）",
    "evt": "事件（event）",
    "rel": "关系（relationship）",
    "sig": "信号（signal）",
    "fct": "事实（fact）—— PHASE-15 新增核心对象",
    "flk": "事实-证据链接（fact↔evidence）",
    "fcl": "事实-主张链接（fact↔claim）",
    "fel": "事实-事件链接（fact↔event）",
    "eel": "事件-证据链接（event↔evidence）—— PHASE-15 新增直连",
    "aud": "审计记录（追加式，只增不改）",
    "fhi": "事实历史事件（拆分/合并/纠错）",
    "key": "规范键（canonical key）",
}

_ID_RE = re.compile(r"^(?P<p>[a-z]{2,4})_(?P<b>[0-9a-f]{6,32})$")
_CANONICAL_BODY = 12


def new_id(prefix: str, *parts: Any) -> str:
    """确定性 ID：同前缀 + 同输入 → 同 ID。

    确定性是幂等的**唯一**可靠来源。用 uuid4 或自增主键，重复导入必然
    产生重复对象，只能靠事后去重补救；确定性 ID 让"重复导入"变成
    "同一条记录再写一次"，upsert 天然幂等。

    新 ID 一律 12 位 hex；**读取**侧宽容（见 `id_format`）。
    """
    if prefix not in ID_PREFIXES:
        raise ValueError(f"未登记的 ID 前缀：{prefix!r}")
    raw = "|".join("" if p is None else str(p) for p in parts)
    return f"{prefix}_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:_CANONICAL_BODY]


def parse_id(value: str) -> tuple[str, str]:
    m = _ID_RE.match(value or "")
    if not m:
        raise ValueError(f"ID 不符合契约 `{{prefix}}_{{hex}}`：{value!r}")
    p = m.group("p")
    if p not in ID_PREFIXES:
        raise ValueError(f"ID 前缀未登记：{p!r}")
    return p, m.group("b")


def id_format(value: str) -> str:
    """`CANONICAL`（12 位）/ `LEGACY`（历史格式）/ `INVALID`。

    存在的理由：真实库里 `events.event_id` 49/49 都是 11 位，因为回放工具
    `tools/phase13/replay_chain.py` 直接拼 `f"evt_{aid}"`，绕过了
    `intel_store._id()` 的 12 位截断。若校验器只认 12 位，整条事件线会被
    判"ID 非法"而无法接入 —— 那是把格式偏差升级成数据不可用。
    所以**读取宽容、写入严格**，并把存量偏差统计出来。
    """
    try:
        _, body = parse_id(value)
    except (ValueError, TypeError):
        return "INVALID"
    return "CANONICAL" if len(body) == _CANONICAL_BODY else "LEGACY"


def validate_id(value: str, prefix: str | None = None, *,
                strict: bool = False) -> str:
    p, body = parse_id(value)
    if prefix and p != prefix:
        raise ValueError(f"ID 前缀不符：期望 {prefix!r}，实际 {p!r}（{value}）")
    if strict and len(body) != _CANONICAL_BODY:
        raise ValueError(f"新写入的 ID 必须是 {_CANONICAL_BODY} 位 hex：{value!r}")
    return value


def is_id(value: Any, prefix: str | None = None, *, strict: bool = False) -> bool:
    try:
        validate_id(str(value or ""), prefix, strict=strict)
        return True
    except (ValueError, TypeError):
        return False


# ============================================================================
# 2. 规范键与历史键映射
# ============================================================================

# 历史键的三种形态，必须都认得，否则旧数据 join 不上：
#   `manutd`              俱乐部短键（PHASE-01~04 遗留）
#   `manchester city`     未规范的小写全名（历史 claim_key 里真实存在）
#   `p:mauricio-pochettino` 人物键，冒号前缀
_LEGACY_PERSON = re.compile(r"^p:[a-z0-9][a-z0-9\-']*$")
_LEGACY_CLUB = re.compile(r"^[a-z0-9][a-z0-9 &.'\-]*$")


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().lower()


def key_of(name: str) -> str:
    """显示名 → 规范键。只做折叠与空白归一，**不做**人工别名映射。

    别名映射（`Man Utd` → `Manchester United`）属于实体层职责，放在
    `entity_key.py`；本函数只保证同一字符串的不同书写形式得到同一键。
    """
    return _fold(name)


def key_kind(key: str) -> str:
    """规范键的形态分类，用于决定该走哪条映射路径。"""
    k = str(key or "")
    if _LEGACY_PERSON.match(k):
        return "PERSON_KEY"
    if k.startswith("p:"):
        return "PERSON_KEY_MALFORMED"
    if "#" in k:
        return "CLAIM_KEY"
    if _LEGACY_CLUB.match(k):
        return "SURFACE_KEY"
    return "OTHER"


def legacy_keys(key: str) -> list[str]:
    """给一个历史键，列出所有可能指向同一实体的等价写法。

    只做**保守**的等价推导（去 `p:` 前缀、连字符换空格），不做模糊匹配 ——
    模糊匹配会把 `man city` 和 `man utd` 归到一起。
    """
    k = str(key or "").strip()
    out = [k]
    if k.startswith("p:"):
        body = k[2:]
        out.append(body)
        out.append(body.replace("-", " "))
    elif "#" in k:
        pass
    else:
        out.append(k.replace(" ", "-"))
    seen, uniq = set(), []
    for x in out:
        if x and x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq


# ============================================================================
# 3. 统一时间字段
# ============================================================================

_TIME_KEYS = ("published_at", "created_at", "updated_at", "action_at",
              "observed_at", "first_seen_at", "last_seen_at", "valid_from",
              "valid_to", "linked_at", "revoked_at")


def now_iso() -> str:
    """统一"现在"：UTC + 秒精度 + `Z` 后缀。

    不用 `datetime.now()`（本地时区）—— 一旦机器时区变了，库里时间线
    就错位；也不用 `datetime.utcnow()`（Python 3.12 起废弃，且 naive）。
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_utc(value: Any, *, default: str | None = None) -> str | None:
    """任意时间写法 → 契约时间串。

    接受：datetime / `2026-11-19T10:00:00Z` / `...+00:00` / `... `（无时区）/
          `2026-11-19` / `2026-11-19 10:00:00`。
    无时区的输入按 **UTC** 解释，不按本地时区 —— RSS 里裸时间基本都是 UTC。
    无法解析返回 `default`，**绝不**返回 `''`。
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value).strip()
        s = s.replace("/", "-")
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                        "%d %b %Y %H:%M:%S", "%a, %d %b %Y %H:%M:%S"):
                try:
                    dt = datetime.strptime(s, fmt)
                    break
                except ValueError:
                    dt = None
            if dt is None:
                return default
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value: Any) -> datetime | None:
    s = to_utc(value)
    if not s:
        return None
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def hours_between(a: Any, b: Any) -> float | None:
    da, db = parse_utc(a), parse_utc(b)
    if not da or not db:
        return None
    return abs((db - da).total_seconds()) / 3600.0


def shift(value: Any, hours: float) -> str | None:
    d = parse_utc(value)
    if not d:
        return None
    return (d + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


# ============================================================================
# 4. 空值三态
# ============================================================================

MISSING = "MISSING"
NOT_APPLICABLE = "NOT_APPLICABLE"
UNKNOWN = "UNKNOWN"
_SENTINELS = (MISSING, NOT_APPLICABLE, UNKNOWN)


def is_sentinel(value: Any) -> bool:
    return isinstance(value, str) and value in _SENTINELS


def empty_of(value: Any) -> str:
    """判断"这个空是什么空"。用于校验器给出可读错误。"""
    if value is None:
        return MISSING
    if isinstance(value, str) and value == "":
        return UNKNOWN
    return "PRESENT"


# ============================================================================
# 5. 来源独立性指标（五个指标，口径各不同）
# ============================================================================

@dataclass(frozen=True)
class IndependenceMetrics:
    """独立性指标的统一容器。**五个数各自独立，禁止相加**。

    为什么不能相加：一个 Event 有 3 个 Fact，每个 Fact 各由 bbc 报道，
    相加得 3 —— 但 Event 实际上只有 1 个独立来源。相加就是把"同一家
    媒体说了三件事"谎报成"三家媒体证实了一件事"，这是本层存在的理由。

    三个口径由宽到严（`raw >= folded >= event`）：

    evidence_count
        该 Event 直连的 Evidence 行数。不去重、不折叠 —— 纯物理行数，
        用于判断"证据有没有丢"。
    fact_count
        该 Event 关联的 Fact 去重数。
    raw_domains
        出现过的域名去重数。**最宽**，且会虚高：bbc.co.uk 与 bbc.com、
        mirror 与 express 都会各算一个。只作诊断，不作多源判据。
    folded_publishers
        转载折叠后的发布方数：同一篇稿（正文 8-gram 重合）折成 1，
        同集团多域名折成 1 org，未登记身份的域名按域名保留。
    event_publishers
        确认身份的独立发布方数（只计已登记 org）。**最严**，多源判定
        只看这个数。
    single_fact_publishers
        单个 Fact 内最大的独立发布方数。`event_publishers` 就是它的
        max —— 单列出来是为了让"哪个事实最结实"可被单独追问。
    union_publishers
        所有 Fact 发布方的并集大小，**仅供诊断**。它大于
        `event_publishers` 时说明"不同事实由不同来源支撑"，此时若按它
        报数就是虚增。
    """

    event_id: str = ""
    evidence_count: int = 0
    fact_count: int = 0
    single_fact_publishers: int = 0
    event_publishers: int = 0
    folded_publishers: int = 0
    union_publishers: int = 0
    raw_domains: int = 0
    fact_conflict: bool = False
    basis: str = ""

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def is_multi_source(self) -> bool:
        """多源判定只看 `event_publishers`，不看 union、不看域名数。"""
        return self.event_publishers >= 2

    def inflation(self) -> int:
        """虚增量：并集比真实多源多算了几个。>0 即为"相加会虚增"。"""
        return max(0, self.union_publishers - self.event_publishers)

    def domain_inflation(self) -> int:
        """域名口径的虚增量：按域名数报会多报几个。"""
        return max(0, self.raw_domains - self.event_publishers)


METRIC_DEFINITIONS = {
    "evidence_count":
        "Event 直连 Evidence 行数（物理行数，不去重）",
    "fact_count":
        "Event 关联 Fact 去重数（按 fact_id）",
    "single_fact_publishers":
        "单个 Fact 内最大独立发布方数；独立性单位=发布方 org，非域名",
    "event_publishers":
        "Event 独立发布方数 = max(single_fact_publishers)，禁止跨 Fact 相加",
    "folded_publishers":
        "转载折叠后发布方数（同篇稿折叠、同集团合并、未登记域名按域名保留）",
    "union_publishers":
        "全部 Fact 发布方并集，仅诊断用；大于 event_publishers 表示存在跨事实来源不一致",
    "raw_domains":
        "出现过的域名去重数，仅诊断用；与 event_publishers 的差即域名口径虚高",
}


# ============================================================================
# 6. 模块间输入输出契约
# ============================================================================

# 每项：(必填字段集合, 允许为空的字段集合, 时间字段, ID 字段→前缀)
CONTRACTS: dict[str, dict] = {
    "fact.create": {
        "required": {"fact_key", "subject_key", "predicate", "fact_text", "basis"},
        "nullable": {"published_at", "stage", "event_id", "first_claim_id"},
        "time": {"published_at", "created_at"},
        "ids": {"first_claim_id": "clm"},
    },
    "fact.link_evidence": {
        "required": {"fact_id", "evidence_id", "stance"},
        "nullable": {"quote", "linked_by"},
        "time": {"linked_at"},
        "ids": {"fact_id": "fct", "evidence_id": "evd"},
    },
    "fact.link_claim": {
        "required": {"fact_id", "claim_id"},
        "nullable": {"relation"},
        "time": {"linked_at"},
        "ids": {"fact_id": "fct", "claim_id": "clm"},
    },
    "fact.split": {
        "required": {"parent_fact_id", "child_fact_ids", "reason", "actor"},
        "nullable": {"note"},
        "time": {"action_at"},
        "ids": {"parent_fact_id": "fct"},
    },
    "fact.merge": {
        "required": {"target_fact_id", "source_fact_ids", "reason", "actor"},
        "nullable": {"note"},
        "time": {"action_at"},
        "ids": {"target_fact_id": "fct"},
    },
    "event.link_evidence": {
        "required": {"event_id", "evidence_id", "basis"},
        "nullable": {"fact_id", "status", "linked_by"},
        "time": {"linked_at"},
        "ids": {"event_id": "evt", "evidence_id": "evd", "fact_id": "fct"},
    },
    "event.revoke_evidence": {
        "required": {"link_id", "reason", "actor"},
        "nullable": {"note"},
        "time": {"revoked_at"},
        "ids": {"link_id": "eel"},
    },
    "candidate.audit_append": {
        "required": {"candidate_id", "action", "actor", "action_at"},
        "nullable": {"previous_status", "new_status", "reason",
                     "target_entity_id"},
        "time": {"action_at"},
        "ids": {"candidate_id": "ent"},
    },
    "support.metrics": {
        "required": {"event_id", "evidence_count", "fact_count",
                     "event_publishers"},
        "nullable": {"basis"},
        "time": set(),
        "ids": {"event_id": "evt"},
    },
}


class ContractError(ValueError):
    """契约违反。调用方应当**拒绝写入**，而不是修修补补后塞进库。"""


def validate_payload(kind: str, payload: Mapping[str, Any]) -> dict:
    """按 `CONTRACTS[kind]` 校验并归一化。

    校验三件事：
      1. 必填字段存在且非空（空字符串视为违反 —— 空值必须用三态标记）；
      2. ID 字段前缀正确；
      3. 时间字段符合 `Z` 后缀契约。

    返回**归一化后**的新 dict（时间被规范、`None` 被替换为 `MISSING`），
    原 dict 不改。调用方应使用返回值写库。
    """
    spec = CONTRACTS.get(kind)
    if not spec:
        raise ContractError(f"未声明的契约：{kind!r}")
    out = dict(payload)

    for f in spec["required"]:
        if f not in out:
            raise ContractError(f"{kind}: 缺必填字段 {f!r}")
        v = out[f]
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ContractError(f"{kind}: 必填字段 {f!r} 为空（空值须用三态标记）")

    for f in spec["ids"]:
        v = out.get(f)
        if v in (None, ""):
            continue
        try:
            validate_id(str(v), spec["ids"][f])
        except ValueError as e:
            # 统一成 ContractError：调用方只该捕获一种异常。若让
            # ValueError 漏出去，上层写库时会把"契约违反"当成普通参数
            # 错误捕获，然后继续写库 —— 那就等于校验没做。
            raise ContractError(f"{kind}: 字段 {f!r} 的 ID 非法 —— {e}") from e

    for f in spec["time"]:
        if f in out and out[f] not in (None, ""):
            got = to_utc(out[f])
            if not got:
                raise ContractError(f"{kind}: 时间字段 {f!r} 无法归一：{out[f]!r}")
            out[f] = got

    for f in spec["nullable"]:
        if f in out and out[f] is None:
            out[f] = MISSING
    for f in spec["required"]:
        if f not in spec["nullable"]:
            continue
    return out


def declare_output(module: str, kind: str) -> dict:
    """模块声明自己输出哪类对象。用于 `self_check` 检查孤儿声明。"""
    if kind not in CONTRACTS:
        raise ContractError(f"{module} 声明了未登记的契约 {kind!r}")
    return {"module": module, "kind": kind, "version": CONTRACT_VERSION}


# ============================================================================
# 7. 一致性自检
# ============================================================================

def self_check() -> list[str]:
    """契约层自身的完整性检查。返回问题清单，空表示通过。"""
    problems: list[str] = []

    for kind, spec in CONTRACTS.items():
        req, nul = spec["required"], spec["nullable"]
        bad = req & nul
        if bad:
            problems.append(f"{kind}: 字段同时出现在 required 与 nullable：{sorted(bad)}")
        for f in spec["ids"].values():
            if f not in ID_PREFIXES:
                problems.append(f"{kind}: 引用未登记前缀 {f!r}")
        for f in spec["time"]:
            if f not in _TIME_KEYS:
                problems.append(f"{kind}: 时间字段 {f!r} 不在统一时间字段表内")

    for k in ("fct", "eel", "fhi"):
        if k not in ID_PREFIXES:
            problems.append(f"缺 P15 核心前缀 {k!r}")

    if not to_utc("2026-11-19T10:00:00+08:00") == "2026-11-19T02:00:00Z":
        problems.append("to_utc 时区换算错误")
    if to_utc("") is not None:
        problems.append("to_utc('') 必须返回 None，不能返回空串")
    if key_of("  Manchester   United ") != "manchester united":
        problems.append("key_of 空白归一错误")
    if key_kind("p:michael-carrick") != "PERSON_KEY":
        problems.append("key_kind 人物键识别错误")
    if isinstance(IndependenceMetrics(), IndependenceMetrics) is False:
        problems.append("IndependenceMetrics 构造失败")
    if id_format("evt_a03c5d4870e") != "LEGACY":
        problems.append("id_format 未把 11 位历史事件 ID 判为 LEGACY")
    if id_format(new_id("evt", "x")) != "CANONICAL":
        problems.append("new_id 产出不是 CANONICAL")
    try:
        validate_id("evt_a03c5d4870e", "evt", strict=True)
        problems.append("strict 校验应拒绝 11 位历史 ID")
    except ValueError:
        pass

    return problems


def contract_header() -> dict:
    """写进每个新建数据库 `meta` 表的契约指纹，供跨版本比对。"""
    body = "|".join(sorted(CONTRACTS)) + "|" + "|".join(sorted(ID_PREFIXES))
    return {
        "contract_version": CONTRACT_VERSION,
        "contract_digest": hashlib.sha256(body.encode("utf-8")).hexdigest()[:16],
        "id_prefixes": len(ID_PREFIXES),
        "contracts": len(CONTRACTS),
    }
