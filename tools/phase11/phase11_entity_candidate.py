"""PHASE-11 LINE B：实体候选发现原型（独立模块，不写正式实体库）。

契约：候选实体（Candidate Entity）是与「正式实体（正式 Entity）」分离的
中间态。本模块只做「文本识别 → 候选」，不做消歧、不做归一、不建关系。

三步骤契约（本批强制）：
  文本识别 → 候选实体 → 别名匹配/消歧 → 正式实体确认 → 关系端点验证

候选实体字段（契约，13 项）：
  candidate_id / canonical_name / observed_name / entity_type / aliases /
  candidate_sources / evidence_refs / first_seen_at / last_seen_at /
  resolution_status / confidence / ambiguity_reason / resolved_entity_id

resolution_status 状态机：
  CANDIDATE → NEEDS_DISAMBIGUATION → ENTITY_RESOLVED | REJECTED | MERGED
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from typing import Iterable, Optional


# ---- 职务词 / 角色词（用于「职务 + 姓氏」识别）----
ROLE_WORDS = {
    "manager", "boss", "head", "coach", "captain", "striker", "winger",
    "keeper", "goalkeeper", "defender", "midfielder", "forward", "chairman",
    "owner", "director", "chief", "executive", "head-coach", "head_coach",
    "assistant", "interim", "caretaker", "player", "referee",
    # 任命/解雇/签约动作词（"Newcastle appoint Howe" 里的 appoint）
    "appoint", "appoints", "appointed", "hire", "hires", "sack", "sacks",
    "sacked", "sign", "signs", "signed", "name", "names", "named",
}
# 常见英文名/姓停用（避免把普通名词当人名）
NOT_PERSON_WORDS = {
    "the", "a", "an", "and", "or", "but", "for", "with", "from", "into",
    "over", "after", "before", "new", "old", "first", "last", "next",
    "week", "year", "season", "club", "team", "side", "squad", "game",
    "match", "cup", "league", "title", "deal", "move", "talk", "news",
    "sport", "football", "transfer", "window", "deadline", "day", "time",
    "how", "what", "why", "who", "when", "where", "says", "said", "report",
    "reports", "reported", "sign", "signs", "signed", "leave", "leaves",
    "left", "join", "joins", "joined", "back", "out", "in", "on", "off",
}

# 俱乐部/球队名（避免「俱乐部名 + 人名」被误判为「全名」）。
# 这里只放「作为主语出现在人名前」的高频俱乐部名，不追求完整（完整
# 俱乐部识别是 LINE B 的另一半，见 resolver 的 club 归一）。
CLUB_NAMES = {
    "blackburn", "swansea", "chelsea", "arsenal", "liverpool", "newcastle",
    "brighton", "everton", "west", "ham", "tottenham", "manchester",
    "leeds", "leicester", "southampton", "wolves", "burnley", "sheffield",
    "birmingham", "norwich", "watford", "brentford", "fulham", "bristol",
    "cardiff", "sunderland", "stoke", "middlesbrough", "crystal", "palace",
    "reading", "derby", "hull", "qpr", "ipswich", "portsmouth", "coventry",
    "strasbourg", "celtic", "rangers", "ajax", "psv", "feyenoord", "real",
    "madrid", "barcelona", "atletico", "bayern", "dortmund", "psg", "juventus",
    "milan", "inter", "roma", "napoli", "lazio", "benfica", "porto",
    "sporting", "galatasaray", "besiktas", "fenerbahce",
}


def _title_tokens(text: str) -> list:
    """抽取标题中的单词序列（保留原样大小写）。

    用于「职务 + 姓氏」识别：职务词在标题里是小写（boss/manager/coach），
    人名是大写开头。返回原始单词列表，调用方按大小写分别处理。
    """
    return re.findall(r"[A-Za-z][A-Za-z'\-]*", text or "")


def _is_capitalized(word: str) -> bool:
    """是否大写开头（人名/专有名词候选）。"""
    return bool(word) and word[0].isupper()


@dataclass
class Candidate:
    candidate_id: str
    canonical_name: str
    observed_name: str
    entity_type: str = "PERSON"
    aliases: list = field(default_factory=list)
    candidate_sources: list = field(default_factory=list)   # [{url,title,snippet}]
    evidence_refs: list = field(default_factory=list)
    first_seen_at: str = ""
    last_seen_at: str = ""
    resolution_status: str = "CANDIDATE"
    confidence: float = 0.0
    ambiguity_reason: str = ""
    resolved_entity_id: str = ""


def _candidate_id(observed_name: str, entity_type: str) -> str:
    h = hashlib.sha1(f"{entity_type}:{observed_name.lower()}".encode("utf-8")).hexdigest()[:12]
    return f"cand_{h}"


def discover_candidates(title: str, body: str = "", *, entity_type: str = "PERSON") -> list:
    """从标题（可含正文）中发现候选人物。

    规则（噪声控制，本批强制）：
      - 只从标题抽大写词序列（正文级不做单名词启发式，避免 PHASE-10 的
        「84-94 个假人物」爆炸）。
      - 相邻两个大写词 = 全名候选；「职务词 + 大写词」= 姓氏候选。
      - 过滤 NOT_PERSON_WORDS 与纯停用词。
    """
    candidates: dict = {}
    title = title or ""

    # 1) 全名候选：相邻两个「大写开头」词（且都不是停用词/职务词/俱乐部名）
    toks = _title_tokens(title)
    for i in range(len(toks) - 1):
        a, b = toks[i], toks[i + 1]
        la, lb = a.lower(), b.lower()
        if not (_is_capitalized(a) and _is_capitalized(b)):
            continue
        if la in NOT_PERSON_WORDS or lb in NOT_PERSON_WORDS:
            continue
        if la in ROLE_WORDS or lb in ROLE_WORDS:
            continue
        if la in CLUB_NAMES or lb in CLUB_NAMES:
            continue
        full = f"{a} {b}"
        if full.lower() not in candidates:
            cid = _candidate_id(full, entity_type)
            candidates[full.lower()] = Candidate(
                candidate_id=cid, canonical_name=full, observed_name=full,
                entity_type=entity_type, aliases=[], confidence=0.6,
                ambiguity_reason="全名候选，待别名匹配确认")
        else:
            candidates[full.lower()].confidence = max(
                candidates[full.lower()].confidence, 0.6)

    # 2) 职务 + 姓氏候选：小写职务词后紧跟一个大写开头词（含逗号分隔
    #    "the manager, Smith" 的变体）
    for i in range(len(toks) - 1):
        if toks[i].lower() in ROLE_WORDS:
            surname = toks[i + 1]
            if not _is_capitalized(surname):
                continue
            if surname.lower() in NOT_PERSON_WORDS:
                continue
            if surname.lower() in CLUB_NAMES:
                continue
            key = surname.lower()
            if key not in candidates:
                cid = _candidate_id(surname, entity_type)
                candidates[key] = Candidate(
                    candidate_id=cid, canonical_name=surname, observed_name=surname,
                    entity_type=entity_type, aliases=[],
                    ambiguity_reason="职务+姓氏候选，需消歧（可能同姓多人）",
                    confidence=0.4, resolution_status="NEEDS_DISAMBIGUATION")
            else:
                candidates[key].confidence = max(candidates[key].confidence, 0.7)

    # 3) 从正文补充（仅当正文提供了「全名」形态：两个连续大写词）
    if body:
        body_toks = _title_tokens(body)
        for i in range(len(body_toks) - 1):
            a, b = body_toks[i], body_toks[i + 1]
            if not (_is_capitalized(a) and _is_capitalized(b)):
                continue
            la, lb = a.lower(), b.lower()
            if la in NOT_PERSON_WORDS or lb in NOT_PERSON_WORDS:
                continue
            if la in CLUB_NAMES or lb in CLUB_NAMES:
                continue
            full = f"{a} {b}".lower()
            if full in candidates:
                continue  # 标题已有，正文不重复
            # 正文全名候选：置信度低于标题（正文噪声风险高）
            cid = _candidate_id(f"{a} {b}", entity_type)
            candidates[full] = Candidate(
                candidate_id=cid, canonical_name=f"{a} {b}",
                observed_name=f"{a} {b}", entity_type=entity_type,
                confidence=0.35, ambiguity_reason="正文全名候选，待别名确认")

    return list(candidates.values())


def attach_source(cand: Candidate, url: str, title: str, snippet: str = "") -> None:
    """为候选附加来源证据（原文 URL + 标题 + 片段）。"""
    cand.candidate_sources.append({"url": url, "title": title, "snippet": snippet[:200]})


def to_dict(cand: Candidate) -> dict:
    return asdict(cand)


if __name__ == "__main__":
    # 自检
    samples = [
        "Blackburn boss Mowbray steps back over health issues",
        "Swansea boss Matos on brink of Strasbourg move",
        "Chelsea appoint Enzo Maresca as new head coach",
        "the manager, Smith, has been sacked",
        "Newcastle appoint Howe as head coach",
    ]
    for s in samples:
        print(f"### {s}")
        for c in discover_candidates(s):
            print(f"   {c.canonical_name} [{c.entity_type}] status={c.resolution_status} conf={c.confidence}")
