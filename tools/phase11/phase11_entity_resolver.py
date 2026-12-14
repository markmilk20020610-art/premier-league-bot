"""PHASE-11 LINE B：实体消歧与归一原型（独立模块，不写正式实体库）。

职责：把「候选实体」通过别名匹配 + 上下文消歧，判定能否归一到
「正式实体」，或标记为需消歧/拒绝。这是三步骤契约的第二步。

三步骤：文本识别 → 候选 → 别名匹配/消歧 → 正式实体确认 → 关系端点验证

本模块只做「候选 → 归一/消歧判定」，产出：
  - ENTITY_RESOLVED：能唯一归一到正式实体
  - NEEDS_DISAMBIGUATION：存在多个候选，需上下文/人工
  - REJECTED：明确不是实体（噪声）
  - CANDIDATE：保留待后续确认

不写正式实体库，只输出「归一到哪个正式实体 ID」的判定结果。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Iterable, Optional

# 正式实体别名表（与 entities.SEED_ENTITIES 对齐的只读副本，用于消歧）
# 结构：canonical_name -> {aliases, type, disambiguators}
SEED_ENTITIES = {
    "Mikel Arteta": {"aliases": ["arteta"], "type": "PERSON",
                     "disambiguators": ["arsenal"]},
    "Enzo Maresca": {"aliases": ["maresca"], "type": "PERSON",
                     "disambiguators": ["chelsea", "leicester", "man city", "manchester city"]},
    "Pep Guardiola": {"aliases": ["guardiola"], "type": "PERSON",
                      "disambiguators": ["man city", "manchester city", "barcelona", "bayern"]},
    "Emiliano Martínez": {"aliases": ["emiliano martinez", "dibu martinez"], "type": "PERSON",
                          "disambiguators": ["aston villa", "villa", "argentina", "goalkeeper"]},
    "Lisandro Martínez": {"aliases": ["lisandro martinez"], "type": "PERSON",
                          "disambiguators": ["man utd", "manchester united", "united", "centre-back"]},
    "Bernardo Silva": {"aliases": ["bernardo"], "type": "PERSON",
                       "disambiguators": ["man city", "manchester city", "portugal"]},
    "David Silva": {"aliases": [], "type": "PERSON",
                    "disambiguators": ["real sociedad", "retired", "former", "spain"]},
    "Pedro Neto": {"aliases": ["neto"], "type": "PERSON",
                   "disambiguators": ["chelsea", "wolves", "portugal", "winger"]},
    "João Pedro": {"aliases": ["joao pedro"], "type": "PERSON",
                   "disambiguators": ["brighton", "brazil", "striker"]},
    "Rodri": {"aliases": [], "type": "PERSON",
              "disambiguators": ["man city", "manchester city", "spain", "ballon"]},
    "Alexander Isak": {"aliases": ["isak"], "type": "PERSON",
                       "disambiguators": ["newcastle", "sweden", "striker"]},
    "Tony Mowbray": {"aliases": ["mowbray"], "type": "PERSON",
                     "disambiguators": ["blackburn"]},
    "Declan Rice": {"aliases": ["rice"], "type": "PERSON",
                    "disambiguators": ["arsenal", "west ham", "england"]},
    "Thomas Frank": {"aliases": ["frank"], "type": "PERSON",
                     "disambiguators": ["brentford", "crystal palace"]},
    "Mauricio Pochettino": {"aliases": ["pochettino", "poch"], "type": "PERSON",
                            "disambiguators": ["man utd", "manchester united", "chelsea", "spurs"]},
}

# 明确不是人名的词（复用候选模块的噪声表语义，独立副本）
NOT_PERSON = {
    "how", "what", "why", "when", "where", "who", "real", "madrid", "new",
    "old", "first", "last", "the", "a", "an",
}


@dataclass
class Resolution:
    observed_name: str
    resolved_entity_id: str = ""       # 空 = 未归一到正式实体
    canonical_name: str = ""
    entity_type: str = "PERSON"
    status: str = "CANDIDATE"          # ENTITY_RESOLVED / NEEDS_DISAMBIGUATION / REJECTED / CANDIDATE
    matched_via: str = ""              # ALIAS_EXACT / ALIAS_FUZZY / FULL_NAME
    candidates: list = field(default_factory=list)   # 消歧候选的 canonical 列表
    confidence: float = 0.0
    reason: str = ""


def _norm(s: str) -> str:
    """小写 + 去重音（Martínez → martinez）。"""
    import unicodedata
    s = (s or "").strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFKD", s)
                if not unicodedata.combining(c))
    return s


def resolve(observed_name: str, context: str = "", *, entity_type: str = "PERSON") -> Resolution:
    """把一个 observed_name 归一到正式实体，或标记需消歧/拒绝。

    context: 报道标题或上下文文本，用于消歧（disambiguator 词命中数）。
    """
    name = _norm(observed_name)
    if not name:
        return Resolution(observed_name=observed_name, status="REJECTED",
                          reason="空名称")

    # 噪声词拒绝
    if name in NOT_PERSON:
        return Resolution(observed_name=observed_name, status="REJECTED",
                          reason="命中噪声词表，不是人名")

    ctx = " " + _norm(context) + " "

    # 1) 精确别名匹配（含全名）
    matches = []
    for canonical, meta in SEED_ENTITIES.items():
        if meta["type"] != entity_type and entity_type == "PERSON" and meta["type"] != "PERSON":
            continue
        # 精确匹配 canonical 或 alias
        if name == _norm(canonical) or name in {_norm(a) for a in meta["aliases"]}:
            matches.append((canonical, meta, "ALIAS_EXACT"))
        # 姓氏匹配（name 是 canonical 的最后一个词）
        elif name == _norm(canonical).split()[-1] and len(name) >= 4:
            matches.append((canonical, meta, "SURNAME"))

    if not matches:
        # 无种子匹配 → 保留为 CANDIDATE（新人物），不建正式关系
        return Resolution(observed_name=observed_name, status="CANDIDATE",
                          reason="未命中种子别名，保留为候选（新人物）", confidence=0.2)

    if len(matches) == 1:
        canonical, meta, via = matches[0]
        return Resolution(
            observed_name=observed_name, canonical_name=canonical,
            entity_type=meta["type"], status="ENTITY_RESOLVED",
            matched_via=via, confidence=0.9 if via == "ALIAS_EXACT" else 0.7,
            reason="唯一匹配，已归一到正式实体")

    # 多个候选 → 上下文消歧
    scored = []
    for canonical, meta, via in matches:
        hits = sum(1 for d in meta["disambiguators"] if f" {_norm(d)} " in ctx)
        scored.append((hits, canonical, meta))
    scored.sort(key=lambda x: -x[0])
    best_hits, best_canonical, best_meta = scored[0]

    if best_hits == 0 or (len(scored) > 1 and scored[1][0] == best_hits):
        # 无上下文证据或并列 → 需消歧，不自动归一
        return Resolution(
            observed_name=observed_name, status="NEEDS_DISAMBIGUATION",
            candidates=[c for _, c, _ in scored],
            reason="多个候选且上下文无法唯一裁决，需人工/更强上下文",
            confidence=0.0)
    # 唯一胜出
    return Resolution(
        observed_name=observed_name, canonical_name=best_canonical,
        entity_type=best_meta["type"], status="ENTITY_RESOLVED",
        matched_via="CONTEXT", candidates=[c for _, c, _ in scored],
        confidence=round(min(0.9, 0.6 + 0.15 * best_hits), 2),
        reason=f"上下文命中 {best_hits} 个消歧词，归一到 {best_canonical}")


def resolve_candidates(candidates: Iterable, context: str = "") -> list:
    """对一批候选做归一判定。返回 Resolution 列表。"""
    out = []
    for c in candidates:
        r = resolve(c.observed_name, context, entity_type=c.entity_type)
        out.append(asdict(r))
    return out


if __name__ == "__main__":
    # 自检
    tests = [
        ("Maresca", "Enzo Maresca leaves Chelsea"),
        ("Arteta", "Mikel Arteta signs new Arsenal contract"),
        ("Martinez", "Lisandro Martinez injured for Man Utd"),
        ("Martinez", "Emiliano Martinez saves penalty for Aston Villa"),
        ("Mowbray", "Blackburn boss Mowbray steps back"),
        ("Smith", "the manager, Smith, has been sacked"),
        ("Howe", "Newcastle appoint Howe as head coach"),
        ("Guardiola", "Pochettino says Guardiola should take USA job"),
    ]
    for name, ctx in tests:
        r = resolve(name, ctx)
        print(f"{name!r:12s} | ctx={ctx[:40]:40s} => {r.status:20s} {r.canonical_name or r.reason}")
