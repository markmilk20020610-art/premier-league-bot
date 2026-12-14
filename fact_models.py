"""Fact 对象模型（PHASE-15 LINE A）。

## 为什么 Fact 必须成为独立对象

PHASE-14 把事实粒度做成了 `evidence.payload.fact_id` —— 一个派生标注。
它能回答"这条证据属于哪件事"，但回答不了下面任何一条：

    这件事最早是谁报的？        → 没有 first_seen，只能扫 evidence
    这件事被哪些 claim 表达过？  → payload 挂在单条 evidence 上，跨 claim 看不见
    这件事后来被纠正/拆开过吗？  → 没有版本，覆盖即丢失
    这个 fact_id 还有效吗？      → 重算一次可能得到不同 ID，无人知晓

所以本模块把 Fact 提升为一等对象：有稳定主键、有版本、有状态、有历史、
有到 Claim / Evidence / Event 的多对多关系。`fact_id` 一旦发出**永不改变**，
事实内涵变化通过「新 Fact + 历史映射」表达，而不是原地改写。

## Fact 与 Claim 的区别（这条必须记住）

    Claim 是**报道者说的一句话**，归属于来源，带立场。
    Fact  是**被多来源共同指向的一件事**，归属于事实本身，不带立场。

一个 Fact 可以由多个 Claim 表达（`fact_claims` 多对多），一个 Claim 也可能
部分表达多个 Fact（拆分场景）。Claim ID 和 Evidence ID 一律沿用既有值，
本模块不生成、不改写它们。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

import contracts as C

# ---------------------------------------------------------------------------
# 状态机
# ---------------------------------------------------------------------------

ACTIVE = "ACTIVE"              # 有效，可被引用
SUPERSEDED = "SUPERSEDED"      # 被更完整的同一事实取代（保留，可解析）
SPLIT = "SPLIT"                # 已拆分为多个子事实（本身仍可解析到子集）
MERGED = "MERGED"              # 已被合并进目标事实（本身仍可解析）
RETRACTED = "RETRACTED"        # 被证伪/撤回（保留，不再计入来源数）

FACT_STATUSES = (ACTIVE, SUPERSEDED, SPLIT, MERGED, RETRACTED)
LIVE_STATUSES = (ACTIVE, SUPERSEDED)   # 计入"当前事实"的状态

# 状态迁移白名单。RETRACTED 是终态，不允许复活 —— 被证伪的事不该因为
# 下一篇转载又变成真的；要复活只能新建 Fact。
FACT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    ACTIVE: (SUPERSEDED, SPLIT, MERGED, RETRACTED),
    SUPERSEDED: (ACTIVE, SPLIT, MERGED, RETRACTED),
    SPLIT: (MERGED, RETRACTED),
    MERGED: (RETRACTED,),
    RETRACTED: (),
}

# ---------------------------------------------------------------------------
# 关系类型
# ---------------------------------------------------------------------------

R_EXPRESSES = "EXPRESSES"      # claim 完整表达了该事实
R_PARTIAL = "PARTIAL"          # claim 只表达了该事实的一部分
R_CONTEXT = "CONTEXT"          # claim 提供背景，不主张该事实
CLAIM_RELATIONS = (R_EXPRESSES, R_PARTIAL, R_CONTEXT)

S_SUPPORTS = "SUPPORTS"
S_CONTRADICTS = "CONTRADICTS"
S_MENTIONS = "MENTIONS"
EVIDENCE_STANCES = (S_SUPPORTS, S_CONTRADICTS, S_MENTIONS)

# ---------------------------------------------------------------------------
# 历史动作
# ---------------------------------------------------------------------------

A_CREATE = "CREATE"
A_LINK_CLAIM = "LINK_CLAIM"
A_LINK_EVIDENCE = "LINK_EVIDENCE"
A_SPLIT = "SPLIT"
A_MERGE = "MERGE"
A_CORRECT = "CORRECT"
A_SUPERSEDE = "SUPERSEDE"
A_RETRACT = "RETRACT"
A_REVIVE = "REVIVE"
A_CONFLICT = "CONFLICT_DETECTED"
FACT_ACTIONS = (A_CREATE, A_LINK_CLAIM, A_LINK_EVIDENCE, A_SPLIT, A_MERGE,
                A_CORRECT, A_SUPERSEDE, A_RETRACT, A_REVIVE, A_CONFLICT)


class FactError(ValueError):
    """Fact 层拒绝操作。宁可报错，也不要静默改写历史。"""


# ---------------------------------------------------------------------------
# 数据对象
# ---------------------------------------------------------------------------

@dataclass
class Fact:
    fact_id: str
    fact_key: str
    subject_key: str
    predicate: str
    fact_text: str
    canon_text: str = ""
    published_at: str | None = None
    stage: str = ""
    status: str = ACTIVE
    basis: str = ""
    first_claim_id: str = ""
    revision: int = 1
    created_at: str = ""
    updated_at: str = ""
    payload: dict = field(default_factory=dict)

    def __post_init__(self):
        C.validate_id(self.fact_id, "fct")
        if self.status not in FACT_STATUSES:
            raise FactError(f"未知 Fact 状态：{self.status!r}")
        self.published_at = C.to_utc(self.published_at)
        if not self.canon_text:
            self.canon_text = canon(self.fact_text)

    def to_row(self) -> dict:
        d = asdict(self)
        d["payload"] = dict(self.payload or {})
        return d

    @classmethod
    def from_row(cls, row: dict) -> "Fact":
        p = row.get("payload")
        if not isinstance(p, dict):
            import json
            try:
                p = json.loads(p or "{}")
            except (ValueError, TypeError):
                p = {}
        return cls(
            fact_id=row["fact_id"], fact_key=row["fact_key"],
            subject_key=row["subject_key"], predicate=row["predicate"],
            fact_text=row["fact_text"], canon_text=row.get("canon_text") or "",
            published_at=row.get("published_at"), stage=row.get("stage") or "",
            status=row.get("status") or ACTIVE, basis=row.get("basis") or "",
            first_claim_id=row.get("first_claim_id") or "",
            revision=int(row.get("revision") or 1),
            created_at=row.get("created_at") or "",
            updated_at=row.get("updated_at") or "", payload=p,
        )

    @property
    def is_live(self) -> bool:
        return self.status in LIVE_STATUSES


@dataclass
class FactClaimLink:
    fact_id: str
    claim_id: str
    relation: str = R_EXPRESSES
    linked_at: str = ""
    linked_by: str = ""

    def __post_init__(self):
        C.validate_id(self.fact_id, "fct")
        C.validate_id(self.claim_id, "clm")
        if self.relation not in CLAIM_RELATIONS:
            raise FactError(f"未知 claim 关系：{self.relation!r}")


@dataclass
class FactEvidenceLink:
    fact_id: str
    evidence_id: str
    stance: str = S_SUPPORTS
    quote: str = ""
    linked_at: str = ""
    linked_by: str = ""

    def __post_init__(self):
        C.validate_id(self.fact_id, "fct")
        C.validate_id(self.evidence_id, "evd")
        if self.stance not in EVIDENCE_STANCES:
            raise FactError(f"未知证据立场：{self.stance!r}")


@dataclass
class FactHistoryEvent:
    history_id: str
    fact_id: str
    action: str
    action_at: str
    actor: str = ""
    reason: str = ""
    note: str = ""
    payload: dict = field(default_factory=dict)
    prev_hash: str = ""
    record_hash: str = ""

    def __post_init__(self):
        C.validate_id(self.history_id, "fhi")
        C.validate_id(self.fact_id, "fct")
        if self.action not in FACT_ACTIONS:
            raise FactError(f"未知历史动作：{self.action!r}")
        self.action_at = C.to_utc(self.action_at) or C.now_iso()

    def core(self) -> dict:
        """参与哈希的字段。`record_hash` 本身不参与，`prev_hash` 参与。"""
        return {
            "history_id": self.history_id, "fact_id": self.fact_id,
            "action": self.action, "action_at": self.action_at,
            "actor": self.actor, "reason": self.reason, "note": self.note,
            "payload": self.payload, "prev_hash": self.prev_hash,
        }


@dataclass
class FactConflict:
    """两条事实互不相容。**不合并、不覆盖**，只登记。"""
    conflict_id: str
    fact_a: str
    fact_b: str
    kind: str          # NUMBER / STAGE / TIME_WINDOW / TEXT
    detail: str = ""
    detected_at: str = ""

    def __post_init__(self):
        C.validate_id(self.fact_a, "fct")
        C.validate_id(self.fact_b, "fct")


# ---------------------------------------------------------------------------
# 纯函数：规范化与键构造
# ---------------------------------------------------------------------------

def canon(text: str) -> str:
    """事实文本归一：小写、去标点、压缩空白。

    只做**形式**归一，不做同义词替换 —— 把 `sign` 归一成 `signing` 会让
    不同意思的文本撞在一起，那是在制造假合并。
    """
    import re
    t = str(text or "").lower()
    t = re.sub(r"[^\w\s'-]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def grain_hash(core_tokens, stage: str = "", numbers=()) -> str:
    """事实粒度指纹：依赖内容词、阶段、数量，**不依赖时间、不依赖来源**。

    不依赖时间是硬要求：同一件事被两家媒体在相隔 6 小时报出来，
    时间不同但事实相同。把时间放进指纹会让它们变成两个 Fact。

    数量必须进指纹：`签下 3000 万` 与 `签下 4000 万` 内容词完全相同，
    若指纹不含数字，两条会命中同一 `fact_key` 走快路径合并 ——
    冲突检测根本轮不到执行，两条互相矛盾的报价会被悄悄合成一条。
    """
    import hashlib
    toks = sorted({str(t) for t in (core_tokens or [])})
    nums = sorted({str(n) for n in (numbers or [])})
    body = "|".join(toks) + "#" + str(stage or "") + "#" + "|".join(nums)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]


def make_key(subject_key: str, predicate: str, core_tokens,
             stage: str = "", numbers=()) -> str:
    """可读且确定的事实键。`subject#predicate@<grain>`。

    可读是为了排障时能一眼看出两条 Fact 为什么不同；`grain` 保证同一内容
    得到同一键。两者结合让 `ux_facts_key` 唯一索引能真正承担幂等职责。
    """
    return (f"{C.key_of(subject_key)}#{str(predicate or '').upper()}"
            f"@{grain_hash(core_tokens, stage, numbers)}")


def make_fact_id(fact_key: str) -> str:
    return C.new_id("fct", fact_key)


def signature_dict(sig: dict) -> dict:
    """把 `claim_grain.signature` 的输出转成可 JSON 序列化的干净 dict。

    原始 signature 里 `core` / `tokens` / **`stage`** 都是 set，直接存 JSON
    会抛 `TypeError: Object of type set is not JSON serializable`。
    实测这条错误让 31/49 条证据在回放时整个丢弃（assign 抛错、上层只记日志）。

    `stage` 用 `|` 连接成稳定字符串：既保持与集合相同的判别力（两个不同的
    阶段集合得到两个不同的串），又能直接存进 TEXT 和参与指纹计算。
    """
    raw_stage = sig.get("stage")
    if isinstance(raw_stage, (set, frozenset, list, tuple)):
        stages = sorted(str(x) for x in raw_stage if x)
    else:
        stages = [str(raw_stage)] if raw_stage else []
    return {
        "title": sig.get("title") or "",
        "stage": "|".join(stages),
        "stages": stages,
        "numbers": sorted({str(x) for x in (sig.get("numbers") or [])}),
        "core": sorted({str(x) for x in (sig.get("core") or [])}),
        "domain": sig.get("domain") or "",
        "wire": sig.get("wire") or "",
        "published_at": C.to_utc(sig.get("published_at")) or None,
    }
