"""实体识别与关系网络（FIO-PHASE-02 D 线）。

## 边界：本模块不做的事

它**不做**「两个名字像不像」的判断。字符串相似度只能用来**提议**
（`propose_alias_candidates`），不能用来合并：`Bernardo Silva` 与
`David Silva` 的相似度高达 0.85，合并的后果是两条不同的伤情/转会互相作证，
把 `SINGLE_SOURCE` 抬成多源印证——这正是任务书 D4 要防的错合。

合并的唯一依据是**登记过的别名表**（`SEED_ALIASES`）与**上下文消歧**
（同一别名对应多个实体时，用俱乐部/赛事等上下文裁决），两者都要留痕。

## 三类必须区分的歧义

    AMBIGUOUS_SAME_SURNAME   同姓不同人      Emiliano Martínez / Lisandro Martínez
    AMBIGUOUS_SAME_NAME      同名不同人      Pedro Neto(Chelsea) / João Pedro(Brighton)
    AMBIGUOUS_TYPE           同名不同类      联赛名 vs 公司名（"Premier League" / "Premier"）

第一类按姓氏解析；第二类按上下文解析；第三类按类型约束解析。
三类都解析不出来时返回 `AMBIGUOUS_UNRESOLVED`，**不猜**——不猜的代价是漏掉
一条关联，猜错的代价是生成一条假关系，后者严重得多。
"""

import hashlib
import re

ENTITY_TYPES = ("PERSON", "CLUB", "LEAGUE", "ORGANIZATION", "AGENT",
                "REFEREE", "VENUE", "COMPETITION", "COMPANY")

# ==================== 种子实体表 ====================
# 为什么内置而不是从外部抓：实体表是**判据**，不是数据。判据必须可复现、
# 可审计、不随网络波动。真实来源的实体扩充走 `propose_alias_candidates`，
# 由人工确认后进表。
SEED_ENTITIES = [
    # ---- CLUB ----
    ("CLUB", "Arsenal", ["Arsenal FC", "the Gunners", "Arsenal Football Club"]),
    ("CLUB", "Chelsea", ["Chelsea FC", "the Blues", "Chelsea Football Club"]),
    ("CLUB", "Manchester United", ["Man Utd", "Man United", "MUFC"]),
    ("CLUB", "Liverpool", ["Liverpool FC", "the Reds", "LFC"]),
    ("CLUB", "Tottenham Hotspur", ["Tottenham", "Spurs", "THFC"]),
    ("CLUB", "Aston Villa", ["Villa", "AVFC"]),
    ("CLUB", "Newcastle United", ["Newcastle", "the Magpies", "NUFC"]),
    ("CLUB", "Brighton", ["Brighton & Hove Albion", "the Seagulls", "BHAFC"]),
    ("CLUB", "Manchester City", ["Man City", "MCFC", "the Citizens"]),
    # ---- PERSON ----
    ("PERSON", "Mikel Arteta", ["Arteta"]),
    ("PERSON", "Enzo Maresca", ["Maresca"]),
    ("PERSON", "Pep Guardiola", ["Guardiola"]),
    ("PERSON", "Emiliano Martínez", ["Emiliano Martinez", "Dibu Martínez"]),
    ("PERSON", "Lisandro Martínez", ["Lisandro Martinez"]),
    ("PERSON", "Bernardo Silva", ["Bernardo"]),
    ("PERSON", "David Silva", []),
    ("PERSON", "Pedro Neto", ["Neto"]),
    ("PERSON", "João Pedro", ["Joao Pedro"]),
    ("PERSON", "Rodri", []),
    ("PERSON", "Alexander Isak", ["Isak"]),
    # ---- REFEREE ----
    ("REFEREE", "Michael Oliver", []),
    ("REFEREE", "Anthony Taylor", []),
    # ---- AGENT ----
    ("AGENT", "Jorge Mendes", []),
    ("AGENT", "Rafaela Pimenta", []),
    # ---- LEAGUE ----
    ("LEAGUE", "Premier League", ["EPL", "the Premier League", "English Premier League"]),
    ("LEAGUE", "Championship", ["EFL Championship", "the Championship"]),
    # ---- COMPETITION ----
    ("COMPETITION", "FA Cup", ["the FA Cup"]),
    ("COMPETITION", "Champions League", ["UEFA Champions League", "UCL"]),
    ("COMPETITION", "EFL Cup", ["Carabao Cup", "League Cup"]),
    # ---- ORGANIZATION ----
    ("ORGANIZATION", "PGMOL", ["Professional Game Match Officials Limited"]),
    ("ORGANIZATION", "UEFA", []),
    ("ORGANIZATION", "FIFA", []),
    ("ORGANIZATION", "The FA", ["Football Association", "FA"]),
    # ---- VENUE ----
    ("VENUE", "Emirates Stadium", ["the Emirates", "Emirates"]),
    ("VENUE", "Stamford Bridge", []),
    ("VENUE", "Old Trafford", []),
    ("VENUE", "Villa Park", []),
    # ---- COMPANY ----
    ("COMPANY", "Adidas", []),
    ("COMPANY", "Nike", []),
    ("COMPANY", "Puma", []),
]

# 别名 → 候选实体（消歧用）。只用于**已知会撞名**的短名，不是通用索引。
AMBIGUOUS_ALIASES = {
    "martinez": [
        {"canonical": "Emiliano Martínez", "type": "PERSON",
         "disambiguator": ["aston villa", "villa", "argentina", "goalkeeper", "keeper"]},
        {"canonical": "Lisandro Martínez", "type": "PERSON",
         "disambiguator": ["man utd", "manchester united", "united", "argentina", "centre-back"]},
    ],
    "silva": [
        {"canonical": "Bernardo Silva", "type": "PERSON",
         "disambiguator": ["man city", "manchester city", "city", "portugal"]},
        {"canonical": "David Silva", "type": "PERSON",
         "disambiguator": ["real sociedad", "retired", "former", "spain"]},
    ],
    "pedro": [
        {"canonical": "Pedro Neto", "type": "PERSON",
         "disambiguator": ["chelsea", "wolves", "portugal", "winger"]},
        {"canonical": "João Pedro", "type": "PERSON",
         "disambiguator": ["brighton", "brazil", "striker", "forward"]},
    ],
}

# 明确**不是**人名的专有名词（球场、赛事、机构、赞助商）。
# 这些词在标题里也是首字母大写，`_name_like` 会把它们当成人名候选。
NOT_PERSON = {
    "emirates", "stamford", "bridge", "old", "trafford", "villa", "park",
    "premier", "league", "champions", "europa", "cup", "fa", "efl", "carabao",
    "uefa", "fifa", "pgmol", "adidas", "nike", "puma", "sky", "bbc", "espn",
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "monday", "tuesday",
    "wednesday", "thursday", "friday", "saturday", "sunday", "transfer",
    "deadline", "boxing", "day", "night", "summer", "winter",
}

# P2：俱乐部通用词。这些词在标题里同样首字母大写，单人名兜底会把它们
# 当成人名候选（"United" / "City" / "Forest" 全中过）。只收**不可能是
# 姓氏**的词：像 "Black"（真有人姓 Black）这种不收，宁可漏一个人名，
# 也不能把 "Blackburn" 里掉出来的碎片当成新球员。
NOT_PERSON |= {
    "united", "city", "town", "rovers", "wanderers", "albion", "athletic",
    "rangers", "county", "hotspur", "spurs", "gunners", "reds", "blues",
    "eagles", "foxes", "magpies", "saints", "hammers", "irons", "blades",
    "baggies", "canaries", "hornets", "clarets", "toffees", "cottagers",
    "seagulls", "lilywhites", "cherries", "bees", "whites", "villa",
}

# P13-03：**页面构件**。真实正文抽出来以后，`person_names` 会把首字母大写的
# 版面元素当成人名：实测 15 篇标注样本里混进 200+ 条 "Published" / "Updated"
# / "This" / "Getty" / "Images"，把人物精确率压到 9%。这些词不是「可能有歧义
# 的姓氏」，而是根本不可能出现在人名里的功能词与图注词，收进来不损失召回。
#
# 只收**确认不是姓氏**的：`read`（有人姓 Read）、`young`、`cole`、`price`
# 这类常见英文姓氏一律不收——宁可留一条误报，也不能把真球员滤掉。
NOT_PERSON |= {
    # 版面时间与状态
    "published", "updated", "last", "updatedat", "posted", "modified",
    "est", "gmt", "utc", "bst", "cet", "am", "pm",
    # 指示代词与功能词（句首大写即被当成名字）
    "this", "that", "these", "those", "there", "here", "then", "than",
    "what", "when", "where", "which", "who", "why", "how",
    # 图注与版权
    "getty", "images", "image", "photograph", "photographs", "photo",
    "graphic", "illustration", "caption", "credit", "copyright",
    # 页面框架
    "advertisement", "subscribe", "newsletter", "signup", "sign", "login",
    "register", "menu", "home", "search", "share", "comments", "cookie",
    "cookies", "privacy", "terms", "download", "click", "read", "more",
    "video", "watch", "live", "latest", "breaking", "exclusive",
    # 栏目与体裁
    "news", "sport", "sports", "football", "soccer", "match", "report",
    "analysis", "opinion", "feature", "interview", "podcast", "preview",
    # 量词与序数（赛果表里常见）
    "first", "second", "third", "fourth", "half", "minute", "minutes",
    "hour", "hours", "week", "weeks", "month", "months", "year", "years",
    # 句首大写的虚词（"Under" / "But" / "Amid" 在正文里天天出现）
    "under", "but", "amid", "after", "before", "between", "during",
    "despite", "while", "with", "from", "into", "over", "onto", "off",
    "out", "back", "again", "still", "just", "only", "also", "even",
    "however", "meanwhile", "both", "each", "every", "another", "other",
}

RELATIONSHIP_PREDICATES = {
    "HEAD_COACH_OF", "PLAYS_FOR", "TRANSFERRED_TO", "CONTRACTED_TO",
    "REPRESENTED_BY", "REFEREED", "EMPLOYS", "OWNS", "MEMBER_OF",
    "DISCIPLINED_BY", "SIGNED_FROM", "OUT_FOR",
}

# Claim predicate → 关系谓词。只映射**有明确主体/客体**的几种；
# 映射不出来的宁可不建关系（§D5：关系必须有证据来源，无源关系是噪声）。
CLAIM_TO_RELATION = {
    "APPOINTMENT": "HEAD_COACH_OF",
    "TRANSFER": "TRANSFERRED_TO",
    "CONTRACT": "CONTRACTED_TO",
    "DISCIPLINE": "DISCIPLINED_BY",
    "INJURY": "OUT_FOR",
    "REFEREEING": "REFEREED",
    "REPRESENT": "REPRESENTED_BY",
}

# 谓词对实体类型的兼容要求。写成表而不是散落的 if：
# **加一个谓词就必须同时声明它连接哪两类实体**，否则关系网络会悄悄
# 长出「主教练—主教练」「裁判—俱乐部」这种语义不通的边。
# 值 = (允许的主体类型元组, 允许的客体类型元组)。
# 主体也写成元组，是因为同一语义的实体可能被标成不同类：
# 经纪人既是 PERSON 也是 AGENT（"Jorge Mendes represents X" 里两种都对），
# 只认 PERSON 会把这条关系判成「无主体」然后静默丢掉。
PREDICATE_TYPES = {
    "HEAD_COACH_OF": (("PERSON",), ("CLUB",)),
    "PLAYS_FOR": (("PERSON",), ("CLUB",)),
    "TRANSFERRED_TO": (("PERSON",), ("CLUB",)),
    "CONTRACTED_TO": (("PERSON",), ("CLUB",)),
    "OUT_FOR": (("PERSON",), ("CLUB",)),
    "REPRESENTED_BY": (("AGENT", "PERSON"), ("PERSON", "ORGANIZATION", "COMPANY")),
    "REFEREED": (("REFEREE",), ("COMPETITION", "LEAGUE")),
    "DISCIPLINED_BY": (("CLUB",), ("ORGANIZATION", "LEAGUE")),
    "MEMBER_OF": (("CLUB",), ("LEAGUE", "COMPETITION")),
    "EMPLOYS": (("CLUB",), ("PERSON",)),
    # 下面两个此前只在 RELATIONSHIP_PREDICATES 里登记、没有类型声明，
    # 于是任何实体对都能被建成这两条边。补上声明后它们才真正受约束。
    "OWNS": (("ORGANIZATION", "COMPANY", "CLUB"), ("CLUB", "VENUE", "COMPANY")),
    "SIGNED_FROM": (("CLUB",), ("CLUB",)),
}

_PUNCT_RE = re.compile(r"[^\w]+", re.UNICODE)


# ==================== P0 候选实体（FIO-PHASE-12） ====================
# 为什么用「类型前缀 + verification_status」而不是新建表：
#   1. 本批不修改 Schema（未取得 Schema 专项授权），新建 `entity_candidates`
#      表属于 Schema 变更；
#   2. 现有 entities 表已有 (entity_type, canonical_name) 唯一索引，
#      借用它就能拿到候选的幂等性，不需要额外约束；
#   3. 物理隔离靠**类型前缀**：所有正式查询都过滤 `CANDIDATE_*`，
#      候选永远进不了 resolve / link_text / 关系端点。
#
# 这条设计的代价必须写清楚：`entities` 表里会同时存在两种语义的行。
# 任何新写的查询只要忘了过滤前缀，就会把候选当成正式实体 —— 因此这里
# 提供 `is_candidate_type()` 与 `formal_only_sql()`，并在 store 的关系写入口
# 再加一道闸门（候选 ID 直接拒写），用两处冗余换一次不漏。
CANDIDATE_PREFIX = "CANDIDATE_"

# 候选五态。`ENTITY_RESOLVED` 是「解析到了既有正式实体」的终态，
# 与 PHASE-11 原型里的命名保持一致，避免两份词汇表。
CANDIDATE_STATES = (
    "CANDIDATE",                 # 刚发现，尚未做别名/消歧判断
    "DISAMBIGUATION_REQUIRED",   # 有多个可能身份，缺上下文
    "READY_FOR_REVIEW",          # 无歧义、可直接人工确认
    "APPROVED",                  # 已确认并创建正式实体
    "REJECTED",                  # 人工驳回
    "MERGED",                    # 并入既有正式实体
)
CANDIDATE_OPEN_STATES = ("CANDIDATE", "DISAMBIGUATION_REQUIRED",
                         "READY_FOR_REVIEW")


def is_candidate_type(entity_type):
    """这个 entity_type 是不是候选（物理隔离的唯一判据）。"""
    return str(entity_type or "").upper().startswith(CANDIDATE_PREFIX)


def formal_type_of(entity_type):
    """候选类型 → 对应的正式类型（`CANDIDATE_PERSON` → `PERSON`）。"""
    t = str(entity_type or "").upper()
    return t[len(CANDIDATE_PREFIX):] if t.startswith(CANDIDATE_PREFIX) else t


def candidate_entity_type(formal_type):
    """正式类型 → 候选类型。非 ENTITY_TYPES 一律拒绝。"""
    ft = str(formal_type or "").upper()
    if ft not in ENTITY_TYPES:
        raise ValueError(f"未登记的实体类型 {formal_type!r}，允许：{ENTITY_TYPES}")
    return CANDIDATE_PREFIX + ft


# 正式实体查询必须带上的过滤条件。写成常量而不是各处手写字符串：
# `_` 在 SQL LIKE 里是通配符，`LIKE 'CANDIDATE_%'` 会连 `CANDIDATEAPERSON`
# 一起匹配；用 substr 比较前缀才没有这个坑。
FORMAL_ONLY_SQL = "substr({col}, 1, 10) <> 'CANDIDATE_'"
CANDIDATE_ONLY_SQL = "substr({col}, 1, 10) = 'CANDIDATE_'"


def candidate_rows_sql(status=None, limit=200):
    """候选查询的完整 SQL（两个查询点共用，避免过滤条件写歪）。"""
    sql = ("SELECT * FROM entities WHERE "
           + CANDIDATE_ONLY_SQL.format(col="entity_type"))
    if status:
        sql += " AND verification_status = ?"
    return sql + " ORDER BY updated_at DESC LIMIT ?"


def normalize(text):
    """归一化：折叠重音、小写、去标点、压缩空格。

    只用于**查表**，不用于相似度。归一化后相等 = 同一个字符串，
    不代表同一个实体——那是别名表的职责。

    重音折叠是必需的：真实 RSS 里同一名球员会写成 `Martínez` 与
    `Martinez` 两种。若只按 `[a-z]` 过滤，前者会变成 `martnez`
    （`í` 被当成标点删掉而不是折叠成 `i`），两条记录永远对不上，
    只能靠人工补别名。用 NFKD 拆出基字母后再删组合符，两种写法归一。
    """
    import unicodedata
    raw = unicodedata.normalize("NFKD", (text or "").lower())
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    # `\w` 是 Unicode 词字符：中文、日文假名、西里尔字母都保留下来。
    # P2 之前这里是 `[^a-z0-9\u4e00-\u9fff]`，假名与西里尔字母被整段删成空串，
    # 于是所有日语别名归一到同一个空键，互相冒充同一家俱乐部。
    return _PUNCT_RE.sub(" ", raw).replace("_", " ").strip()


def _club_module():
    """懒加载俱乐部别名数据文件。

    用 try/except 而不是顶层 import：别名数据是**可选增强**，缺了它
    实体识别应该退化成 PHASE-09 的行为（种子 9 家俱乐部），而不是整个
    模块导入失败、连人物都不认识。
    """
    try:
        import club_alias_dict
        return club_alias_dict
    except Exception:                              # noqa: BLE001
        return None


def _club_alias_pairs():
    """返回 (可直接入索引的别名对, 歧义别名表)。

    歧义别名**不进** `ALIAS_INDEX`：进了就会在 detect 里变成两条并列候选，
    下游 resolve 拿到 AMBIGUOUS_MULTI_TYPE 却没有任何上下文可用。
    它们单独走 `AMBIGUOUS_REGISTRY`，在 detect 阶段就标成「待消歧」。
    """
    mod = _club_module()
    if mod is None:
        return [], {}
    ambiguous = {}
    for alias, cands in (getattr(mod, "CLUB_AMBIGUOUS", {}) or {}).items():
        key = normalize(alias)
        if key:
            ambiguous[key] = cands
    # 缩写冲突键不进普通别名表：它没有消歧词可依赖，唯一正确的处理是
    # 「报出全部候选」，而不是按登记顺序随机命中一家。
    abbr_conflicts = {normalize(k) for k in
                      (getattr(mod, "ABBR_CONFLICTS", {}) or {})}
    pairs = []
    for canonical, alias, kind in mod.all_aliases():
        key = normalize(alias)
        if not key or key in ambiguous or key in abbr_conflicts:
            continue
        pairs.append((canonical, key, kind))
    return pairs, ambiguous


def _ambiguous_registry():
    """统一歧义表：人物（原 AMBIGUOUS_ALIASES）+ 俱乐部（CLUB_AMBIGUOUS）。

    分开维护、合并读取。为什么不干脆把俱乐部塞进 AMBIGUOUS_ALIASES：
    那个常量被 PHASE-02 测试按「恰好 3 个人物别名」断言过，且它的语义是
    「已知会撞名的人」；把俱乐部混进去会让「人物歧义数」这个口径失真。
    """
    reg = {}
    for key, cands in AMBIGUOUS_ALIASES.items():
        reg[key] = {"type": "PERSON", "candidates": cands}
    _pairs, club_amb = _club_alias_pairs()
    for key, cands in club_amb.items():
        reg[key] = {
            "type": "CLUB",
            "candidates": [{"canonical": c.get("canonical"),
                            "type": "CLUB",
                            "disambiguator": list(c.get("disambiguator") or [])}
                           for c in cands if c.get("canonical")],
        }
    return reg


CLUB_ALIAS_PAIRS, CLUB_AMBIGUOUS_KEYS = _club_alias_pairs()
AMBIGUOUS_REGISTRY = _ambiguous_registry()


def _alias_index():
    """alias_key → [(canonical, type)]。歧义别名会拿到多个候选。

    同一 (canonical, type) 只收一次：重音折叠后 `Emiliano Martínez` 与
    它的别名 `Emiliano Martinez` 会归一到同一个 key，若不去重，
    消歧层会看到「两个候选」并判成多义——把一个确定的人判成歧义。
    """
    idx = {}
    for etype, canonical, aliases in SEED_ENTITIES:
        for name in [canonical] + list(aliases):
            key = normalize(name)
            if not key:
                continue
            bucket = idx.setdefault(key, [])
            if (canonical, etype) not in bucket:
                bucket.append((canonical, etype))
    for key, entry in AMBIGUOUS_REGISTRY.items():
        for c in entry["candidates"]:
            bucket = idx.setdefault(key, [])
            if (c["canonical"], c["type"]) not in bucket:
                bucket.append((c["canonical"], c["type"]))
    # P2：俱乐部别名（含历史名/商业名/缩写/多语言/错拼）
    for canonical, key, _kind in CLUB_ALIAS_PAIRS:
        bucket = idx.setdefault(key, [])
        if (canonical, "CLUB") not in bucket:
            bucket.append((canonical, "CLUB"))
    # 缩写冲突：一个键挂多个候选，解析层会返回 AMBIGUOUS_CLUB
    _mod = _club_module()
    for key, canonicals in (getattr(_mod, "ABBR_CONFLICTS", {}) or {}).items():
        nkey = normalize(key)
        for canonical in canonicals:
            bucket = idx.setdefault(nkey, [])
            if (canonical, "CLUB") not in bucket:
                bucket.append((canonical, "CLUB"))
    return idx


ALIAS_INDEX = _alias_index()


_CLUB_CTX_RE = re.compile(
    r"\b([A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+){0,2})\s+(?:FC|F\.C\.)\b")


def _club_context_surfaces(text):
    """从「X FC」这种写法里捞出未登记的俱乐部名。

    为什么需要这一条：别名表只能认出已知俱乐部，而真实报道里第一次出现的
    小俱乐部就是这么写的（"Gillingham FC"）。不收它们，P2 的「未知名称进入
    候选通道」就只剩一句空话。只认显式的 `FC` 后缀，不认孤立大写词 ——
    后者误报率太高（每个句首都是大写）。
    """
    out, seen = [], set()
    for m in _CLUB_CTX_RE.finditer(text or ""):
        name = m.group(1).strip()
        key = normalize(name)
        if not key or key in seen:
            continue
        if ALIAS_INDEX.get(key):          # 已知俱乐部/机构，交给别名表
            continue
        if key in NOT_PERSON:
            continue
        seen.add(key)
        out.append(name)
    return out


def _city_tokens():
    """club_alias_dict 里的城市名集合（失败时返回空集，不阻断 detect）。"""
    try:
        return set(_club_module().CITY_TOKENS or ())
    except Exception:                              # noqa: BLE001
        return set()


_CLUB_FRAGMENTS = ("united", "city", "rovers", "town", "albion",
                   "wanderers", "forest", "palace", "county", "athletic")


def _looks_concatenated(name):
    """单词长度 ≥12 且含有俱乐部片段 → 判定为正文抽取粘连，不是人名。

    这个判据只服务于「单 token」：`Van Dijk`、`Nkunku` 这类正常写法要么带空格，
    要么没有俱乐部片段，不会被误伤。而 `UnitedMauricio` 这种串既不是姓氏、
    也不可能出现在任何来源里，放过它只会污染候选队列。
    """
    low = (name or "").lower()
    if len(low) < 12:
        return False
    return any(frag in low for frag in _CLUB_FRAGMENTS)


def _merge_person_tokens(text, names):
    """把相邻的两个单名片段合并成全名（"ruben" + "amorim" → "Ruben Amorim"）。

    单人名兜底是按词给的，一个新人名会被拆成两个候选，人工审批时看到的是
    "Ruben" 和 "Amorim" 两条互不相干的记录 —— 这比不识别更糟，因为它制造了
    两倍的工作量且都不是可用实体。

    合并条件刻意很窄：两个词都已被判定为人名片段，且合并后的写法不在别名表里
    （在表里的说明本来就认得，不该走兜底）。宁可漏合并，不可错合并。
    """
    if not names:
        return []
    toks = set(names)
    consumed, merged = set(), []
    for m in re.finditer(r"\b([A-Z][a-zA-Z'\-]+)\s+([A-Z][a-zA-Z'\-]+)\b",
                         text or ""):
        a, b = m.group(1).lower(), m.group(2).lower()
        if a not in toks or b not in toks:
            continue
        full = f"{m.group(1)} {m.group(2)}"
        if normalize(full) in ALIAS_INDEX:
            continue
        merged.append(full)
        consumed.update({a, b})
    out = [n for n in names if n not in consumed]
    have = {normalize(n) for n in out}
    for full in merged:
        if normalize(full) not in have:
            out.append(full)
            have.add(normalize(full))
    return out


def detect(text):
    """从文本里检出实体（不落库）。返回 [{name, canonical, type, method, confidence}]。

    检出顺序：先匹配最长的别名（避免 "Manchester United" 被切成 "United"），
    再做单人名兜底。单人名兜底复用 `evidence.person_names`，
    因为那套规则已经被 1919 个测试和若干线上事故打磨过，重写一遍只会引入新 bug。
    """
    low = " " + normalize(text) + " "
    found = []
    taken_spans = []

    # 1) 别名表：长名优先
    keys = sorted(ALIAS_INDEX.keys(), key=len, reverse=True)
    for key in keys:
        if len(key) < 3:
            continue
        pattern = f" {key} "
        pos = low.find(pattern)
        if pos < 0:
            continue
        # 检查是否被更长的命中覆盖
        span = (pos, pos + len(pattern))
        if any(s <= span[0] and span[1] <= e for s, e in taken_spans):
            continue
        taken_spans.append(span)
        if key in AMBIGUOUS_REGISTRY:
            # 歧义别名只报**一次**，带候选列表交给消歧层。
            # 若在这里按候选展开，会得到两条同名不同人的命中，
            # 下游会把同一个人算成两个实体。
            # 类型取候选的共同类型（P2 起俱乐部也走这条路径，不能再写死 PERSON）。
            entry = AMBIGUOUS_REGISTRY[key]
            found.append({
                "name": key,
                "canonical": None,
                "type": entry.get("type") or "PERSON",
                "method": "AMBIGUOUS_ALIAS",
                "confidence": 0.0,
                "candidates": [c["canonical"] for c in entry["candidates"]],
            })
            continue
        for canonical, etype in ALIAS_INDEX[key]:
            if etype not in ENTITY_TYPES:
                continue
            found.append({
                "name": key,
                "canonical": canonical,
                "type": etype,
                "method": "ALIAS_TABLE",
                "confidence": 0.95 if len(key.split()) > 1 else 0.8,
            })

    # 2) 单人名兜底（只补别名表没覆盖到的）
    known = {f["name"] for f in found}
    # 已被更长别名覆盖的单字片段：命中 "michael oliver" 后，
    # "michael" / "oliver" 不应再各报一条。它们不是新实体，只是碎片。
    covered_tokens = set()
    for f in found:
        if f["canonical"]:
            covered_tokens.update(normalize(f["canonical"]).split())
    try:
        import evidence as ev
        names = []
        for name in ev.person_names(text):
            if name in NOT_PERSON or name in known:
                continue
            if ALIAS_INDEX.get(name):
                continue
            if " " not in name and name in covered_tokens:
                continue
            # P13-04：正文抽取会把行内标签粘在一起（"Manchester United" 与
            # "Mauricio Pochettino" 之间没有空格，抽出来是
            # "UnitedMauricio"）。这种串不是人名，也不是任何真实写法，
            # 却会被当成一个 15 字符的"新球员"送进候选队列。
            # 判据只针对**单 token 且足够长**的写法，不碰正常复姓。
            if " " not in name and _looks_concatenated(name):
                continue
            # P13-05：城市名同样会被首字母大写骗过（"Manchester" / "London"
            # 被记成一个人）。城市表来自 club_alias_dict，是既有的权威清单，
            # 不另立一份——两份城市表迟早会不一致。
            if name in _city_tokens():
                continue
            # P13-06：所有格碎片（"city's" / "chelsea's"）不是人名。
            # 抽取器会把 `City’s` 整个当一个 token，撇号是判据。
            if "'" in name or "\u2019" in name:
                continue
            names.append(name)
        # P2：先把碎片合成全名，再入结果
        for name in _merge_person_tokens(text, names):
            found.append({"name": name, "canonical": name.title(),
                          "type": "PERSON", "method": "PERSON_NAMES",
                          "confidence": 0.5})
    except Exception:
        pass

    # 3) 未登记俱乐部（"X FC"）：交给候选通道，不在这里判定身份
    known_surfaces = {f["name"] for f in found}
    for name in _club_context_surfaces(text):
        if normalize(name) in {normalize(k) for k in known_surfaces}:
            continue
        found.append({"name": name, "canonical": name, "type": "CLUB",
                      "method": "CLUB_CONTEXT", "confidence": 0.4})

    return found


# ==================== 消歧 ====================
def disambiguate(alias, context=""):
    """对歧义别名做上下文裁决。返回 (canonical, type, method, confidence)。

    裁决规则：候选的 disambiguator 词表里命中数最多的胜出；
    命中数为 0 或并列则返回 `AMBIGUOUS_UNRESOLVED`，交给调用方决定。
    """
    entry = AMBIGUOUS_REGISTRY.get(normalize(alias))
    if not entry:
        return None
    cands = entry["candidates"]
    ctx = " " + normalize(context) + " "
    # P13-08：上下文里出现候选的**完整名**，是决定性证据，优先于任何绰号。
    # 旧规则只匹配 disambiguator 词表，于是
    # `"United" + "Manchester United training ground at Carrington"`
    # 判不出来——答案已经写在上下文里了。
    #
    # 为什么不给"全名 +2、绰号 +1"那样加权：同一份文本里
    # "Manchester United face Newcastle United" 会让 Newcastle 靠
    # 关键词 `newcastle` 多拿一分而胜出，但两家的全名都在句子里，
    # 正确答案是**判歧义**。全名命中数 >1 时必须返回未决，
    # 否则「两支队都提到」会被系统读成「已消歧」。
    full = [c for c in cands
            if f" {normalize(c['canonical'])} " in ctx]
    if len(full) == 1:
        return {"canonical": full[0]["canonical"], "type": full[0]["type"],
                "method": "AMBIGUOUS_FULLNAME", "confidence": 0.9}
    if len(full) > 1:
        return {"canonical": None, "type": None,
                "method": "AMBIGUOUS_MULTI_FULLNAME",
                "confidence": 0.0,
                "candidates": [c["canonical"] for c in full]}

    scored = []
    for c in cands:
        hits = sum(1 for d in c["disambiguator"] if f" {normalize(d)} " in ctx)
        scored.append((hits, c))
    scored.sort(key=lambda x: -x[0])
    best_hits, best = scored[0]
    if best_hits == 0:
        return {"canonical": None, "type": None,
                "method": "AMBIGUOUS_UNRESOLVED",
                "confidence": 0.0, "candidates": [c["canonical"] for c in cands]}
    if len(scored) > 1 and scored[1][0] == best_hits:
        return {"canonical": None, "type": None,
                "method": "AMBIGUOUS_UNRESOLVED",
                "confidence": 0.0, "candidates": [c["canonical"] for c in cands]}
    return {"canonical": best["canonical"], "type": best["type"],
            "method": "AMBIGUOUS_CONTEXT",
            "confidence": round(min(0.9, 0.6 + 0.15 * best_hits), 2)}


def same_person(name_a, name_b) -> bool:
    """两个名字是否被登记为同一个人。

    只查别名表，不做模糊匹配。"Rodri" 与 "Rodrigo Hernández" 若没登记，
    这里就返回 False——这是正确行为：未登记 = 未知，未知不等于相同。

    歧义别名（`silva` / `martinez` / `pedro`）一律返回 False：
    它们的候选里既有 Bernardo Silva 也有 David Silva，若因为候选表同时
    包含两个名字就判「相同」，等于把两个人合并成一个——正是 T3 事故的
    形态。歧义名字的同一性只能由上下文消歧给出，不能由别名表推出。
    """
    ka, kb = normalize(name_a), normalize(name_b)
    for key in (ka, kb):
        if len(AMBIGUOUS_ALIASES.get(key) or []) > 1:
            return False
    a = ALIAS_INDEX.get(ka) or []
    b = ALIAS_INDEX.get(kb) or []
    for ca in a:
        for cb in b:
            if ca[0] == cb[0] and ca[1] == "PERSON" and cb[1] == "PERSON":
                return True
    return False


# ==================== P2 俱乐部识别 ====================
# 与人物同名的俱乐部。`Everton` 既是英超俱乐部，也是巴西常见人名
# （Everton Ribeiro / Everton Soares 都上过英超报道）。这类冲突**不能靠
# 名字本身裁决**：同一个词在 "Everton beat Fulham" 里是俱乐部，在
# "Everton Ribeiro scored" 里是人。这里只负责把它标出来，让调用方按
# 上下文决定，而不是假装已经解决。
PERSON_CLUB_COLLISIONS = {"everton", "chelsea", "chelsea"}


def is_person_club_collision(name):
    return normalize(name) in PERSON_CLUB_COLLISIONS


def is_city_token(name):
    """这个词是不是纯城市名（用于「城市 vs 俱乐部」冲突）。

    "Liverpool" / "Brighton" 既是城市也是俱乐部，语义由上下文决定；
    "London" 只是城市，永远不该被解析成俱乐部。
    """
    mod = _club_module()
    cities = getattr(mod, "CITY_TOKENS", None) or set()
    return normalize(name) in {normalize(c) for c in cities}


def club_aliases_of(canonical):
    """某俱乐部的全部已登记写法（原始大小写，供测试与报告核对）。"""
    mod = _club_module()
    if mod is None:
        return []
    return sorted({alias for club, alias, _kind in mod.all_aliases()
                   if club == canonical})


def resolve_club(name, context=""):
    """俱乐部名 → canonical。返回 {canonical, method, confidence, candidates}。

    判定顺序（每一步都返回，不继续往下猜）：
      1. 歧义通用词（united/city/town…）→ 上下文消歧；无上下文线索则不解析
      2. 别名表精确命中且唯一 CLUB → 直接给出
      3. 命中多个 CLUB → AMBIGUOUS_CLUB
      4. 只是城市名 → CITY_NOT_CLUB（明确说「这不是俱乐部」，而不是返回空）
      5. 都没有 → FOUND_NONE（交给候选通道）

    第 4 步是关键：把「城市」与「查不到」分开。合并成一个 FOUND_NONE，
    事后就无法区分「该补别名」和「这条本来就该忽略」。
    """
    key = normalize(name)
    if not key:
        return {"canonical": None, "method": "EMPTY", "confidence": 0.0}

    if key in CLUB_AMBIGUOUS_KEYS:
        dis = disambiguate(key, context)
        if dis and dis.get("canonical"):
            return {"canonical": dis["canonical"], "type": "CLUB",
                    "method": dis["method"], "confidence": dis["confidence"]}
        return {"canonical": None, "type": "CLUB",
                "method": "AMBIGUOUS_CLUB_UNRESOLVED", "confidence": 0.0,
                "candidates": [c["canonical"] for c in
                               (AMBIGUOUS_REGISTRY.get(key) or {}).get("candidates", [])]}

    hits = [c for c in (ALIAS_INDEX.get(key) or []) if c[1] == "CLUB"]
    if len(hits) == 1:
        return {"canonical": hits[0][0], "type": "CLUB",
                "method": "CLUB_ALIAS_EXACT", "confidence": 0.95,
                # 与人物同名的俱乐部照样解析，但把冲突标出来：
                # 调用方在 "Everton Ribeiro" 这类上下文里应当据此改走人物通道。
                "person_collision": is_person_club_collision(name)}
    if len(hits) > 1:
        return {"canonical": None, "type": "CLUB", "method": "AMBIGUOUS_CLUB",
                "confidence": 0.0, "candidates": [c[0] for c in hits]}

    if is_city_token(name):
        return {"canonical": None, "type": None, "method": "CITY_NOT_CLUB",
                "confidence": 0.0}
    return {"canonical": None, "type": None, "method": "FOUND_NONE",
            "confidence": 0.0}


# ==================== 落库 ====================
class EntityRegistry:
    """把实体/别名/关系写进 `intel_store`。"""

    def __init__(self, store):
        self.store = store
        # 候选实体（解析不出唯一 ID 的写法）在内存里留痕。
        # 为什么不是 `_alias_map`：那个字段被赋值过但从没被读过，是死字段，
        # 已在本批删除，避免后来人误以为「别名表已在内存里」。
        self.candidates = []
        self.alias_conflicts = []
        # P0：候选台账（持久化）。与上面那个内存 list 并存而不是替换它：
        # `candidates` 是本轮的过程留痕（含被精度过滤挡下的猜测），
        # 台账是「值得人看的候选」。两者口径不同，合并会丢信息。
        self.ledger = CandidateLedger(store)

    # ---- 种子 ----
    def seed(self):
        """写入种子实体。幂等：重复执行不会产生重复行。"""
        n = 0
        for etype, canonical, aliases in SEED_ENTITIES:
            self.store.upsert_entity(
                entity_type=etype, canonical_name=canonical, aliases=aliases,
                verification_status="SEEDED",
                attributes={"source": "SEED_ENTITIES",
                            "alias_count": len(aliases)})
            n += 1
        return n

    # ---- 运行时登记（FIO-PHASE-04 A1）----
    def register(self, entity_type, canonical_name, aliases=None,
                 external_ids=None, source_refs=None,
                 verification_status="UNVERIFIED"):
        """登记一个运行期实体，并保证「登记完就能被 resolve 到」。

        为什么单独开一个方法而不是让调用方直接用 store.upsert_entity：
        只调 upsert_entity 会把别名写进 DB，但旧版 resolve() 只查模块常量
        ALIAS_INDEX —— 于是「登记成功」和「能解析到」是两件事，
        人工扩充别名等于白扩。本方法把三件事绑在一起：
          1. 写实体行（含 external_ids，A1 第 5 条）；
          2. 写别名行；
          3. 额外登记归一化写法（去重音/去标点），否则 `Mbappé` 登记后
             用 `Mbappe` 查不到——归一化键与 DB 里的原始小写键不是同一个东西。
        归一化别名若与既有实体冲突，记进 `alias_conflicts` 后跳过，
        不静默覆盖（别名唯一性就是防错合的闸门）。
        """
        if entity_type not in ENTITY_TYPES:
            raise ValueError(f"未登记的实体类型 {entity_type!r}，允许：{ENTITY_TYPES}")
        canonical_name = (canonical_name or "").strip()
        if not canonical_name:
            raise ValueError("canonical_name 不能为空")

        attrs = {"source": "REGISTER",
                 "source_refs": list(source_refs or [])}
        eid = self.store.upsert_entity(
            entity_type=entity_type, canonical_name=canonical_name,
            aliases=list(aliases or []), external_ids=dict(external_ids or {}),
            attributes=attrs, verification_status=verification_status)

        # 标准名本身也要进别名表：`upsert_entity` 只登记传进去的 aliases，
        # 不登记 canonical_name。不补这一步，`register("Cole Palmer")` 之后
        # `resolve("Cole Palmer")` 仍然返回 FOUND_NONE——「登记成功」与
        # 「能解析到」还是两件事，正是本方法要消灭的那个坑。
        try:
            self.store.link_alias(eid, canonical_name, alias_type="CANONICAL")
        except Exception as e:                     # noqa: BLE001
            self.alias_conflicts.append(
                {"alias": canonical_name, "entity_id": eid,
                 "reason": f"{type(e).__name__}: {e}"})

        # 归一化写法：只在「与原文不同」且数据库里还没有时补登记。
        for alias in list(aliases or []) + [canonical_name]:
            norm = normalize(alias)
            if not norm or norm == alias.strip().lower():
                continue
            try:
                self.store.link_alias(eid, norm, alias_type="NORM", confidence=1.0)
            except Exception as e:                 # noqa: BLE001
                self.alias_conflicts.append(
                    {"alias": norm, "entity_id": eid,
                     "reason": f"{type(e).__name__}: {e}"})
        return eid

    def candidate_report(self):
        """本轮解析不出唯一 ID 的写法（内存留存，进程结束即失）。

        持久化需要 `entity_candidates` 表（BLK-4，Schema v3），本批未授权，
        所以这里只保证「不静默丢弃」，不保证「跨进程可查」。
        """
        return list(self.candidates)

    # ---- 解析 ----
    def _ensure_entity(self, entity_id, canonical, etype):
        """保证实体行存在，否则 `event_entities` / `relationships` 会挂在不存在的 ID 上。

        为什么必须做这一步：`entity_id` 是算出来的（`ent_` + sha256(type+name)），
        而 `event_entities` 与 `relationships` **都没有外键声明**——写一个
        「算得出、库里没有」的 ID 会静默成功。这正是 PHASE-03 A1 的形态
        （evidence 挂在不存在的 raw_id 上，INSERT 成功、查出来是空）。
        同一个坑不能在实体层再踩一次。

        只在行不存在时创建，且不改动已存在的行（已存在的行可能来自 seed，
        带别名与 external_ids，覆写会把这些字段冲掉）。

        创建后**必须**补一条标准名别名。为什么：`upsert_entity(aliases=None)`
        不写 entity_aliases 行，于是这种自动建出来的实体在库里「只有 entities
        一行、没有任何别名」。实测后果是——它的可解析性完全依赖 Python 常量表
        ALIAS_INDEX：常量表一旦精简（或进程重启后走的是 DB 路径），
        这条实体就再也 resolve 不到了，而库里看不出任何原因。
        别名行才是「这个实体在库里能被叫出名字」的凭据，不能只活在常量里。
        冲突（标准名已被别的实体占用）只记账不覆盖——别名唯一性就是防错合的闸门。
        """
        try:
            if self.store.get_entity(entity_id):
                return True
            self.store.upsert_entity(
                entity_type=etype, canonical_name=canonical, aliases=None,
                external_ids=None, attributes={"source": "AUTO_DETECTED"},
                verification_status="AUTO_DETECTED")
            try:
                self.store.link_alias(entity_id, canonical, alias_type="CANONICAL")
            except Exception as e:                 # noqa: BLE001 —— 别名冲突不影响实体行
                self.alias_conflicts.append(
                    {"alias": canonical, "entity_id": entity_id,
                     "reason": f"{type(e).__name__}: {e}"})
            return True
        except Exception:                          # noqa: BLE001
            return False

    def _db_alias_rows(self, key):
        """查 DB 别名表的 (canonical_name, entity_type)。

        alias_key 是 `alias.strip().lower()`（保留重音），而本方法收到的 key
        来自 `normalize()`（折叠重音、去标点）。两种写法都试一遍：
        带重音的运行时实体，其归一化写法由 `register()` 额外以 NORM 别名登记。
        """
        if self.store is None or not key:
            return []
        keys = sorted({key, key.strip().lower()})
        marks = ",".join("?" * len(keys))
        try:
            rows = self.store._conn.execute(
                "SELECT e.canonical_name, e.entity_type FROM entity_aliases a "
                "JOIN entities e ON e.entity_id=a.entity_id "
                f"WHERE a.alias_key IN ({marks})", tuple(keys)).fetchall()
        except Exception:                          # noqa: BLE001 —— 查不到就走常量表
            return []
        return [(r[0], r[1]) for r in rows]

    def _alias_candidates(self, key):
        """DB 优先，miss 再回落模块常量表。

        顺序不能反：常量表是「随代码发布的判据」，DB 表是「运行时扩充的判据」。
        DB 先查，运行期 register() 的实体才解析得到；DB 查不到时回落常量表，
        保证未落库（或库不可读）的调用方行为与 PHASE-02 一致。
        """
        rows = self._db_alias_rows(key)
        if rows:
            return rows
        return list(ALIAS_INDEX.get(key) or [])

    def resolve(self, name, context="", entity_type=None):
        """名字 → entity_id。返回 dict，含 method 与 confidence。

        解析顺序：
          1. 歧义别名 + 上下文
          2. 别名表精确命中（DB 表 → 模块常量表）
          3. 都没有 → FOUND_NONE（**不新建**，除非调用方显式 register）
        """
        key = normalize(name)
        if not key:
            return {"entity_id": None, "method": "EMPTY"}

        if key in AMBIGUOUS_REGISTRY:
            dis = disambiguate(key, context)
            if dis.get("canonical"):
                eid = self._entity_id_of(dis["canonical"], dis["type"])
                return {"entity_id": eid, "canonical": dis["canonical"],
                        "type": dis["type"], "method": dis["method"],
                        "confidence": dis["confidence"]}
            return {"entity_id": None, "method": dis["method"],
                    "confidence": 0.0, "candidates": dis.get("candidates", [])}

        cands = self._alias_candidates(key)
        if entity_type:
            cands = [c for c in cands if c[1] == entity_type]
        if len(cands) == 1:
            canonical, etype = cands[0]
            return {"entity_id": self._entity_id_of(canonical, etype),
                    "canonical": canonical, "type": etype,
                    "method": "ALIAS_EXACT", "confidence": 0.95}
        if len(cands) > 1:
            return {"entity_id": None, "method": "AMBIGUOUS_MULTI_TYPE",
                    "confidence": 0.0,
                    "candidates": [c[0] for c in cands]}
        return {"entity_id": None, "method": "FOUND_NONE", "confidence": 0.0}


    def _entity_id_of(self, canonical, etype):
        import intel_store as S
        return S._id("ent", etype, canonical.strip().lower())

    def alias_count(self, entity_id):
        rows = self.store._conn.execute(
            "SELECT COUNT(*) FROM entity_aliases WHERE entity_id=?",
            (entity_id,)).fetchone()
        return rows[0] if rows else 0

    def fail_loud_on_conflict(self):
        """别名冲突时的行为由 store 决定：抛 StoreConflict，不静默覆盖。

        这里只是把这个契约写明白，防止将来有人「为了跑通」改成覆盖。
        """
        return True

    # ---- 文本 → 实体链接 ----
    def link_text(self, text, *, event_id=None, claim_id=None,
                  persist_candidates=False, source_refs=None):
        """把文本里检出的实体挂到事件/主张上。返回链接结果列表。

        写库一律走 `store.link_event_entity()`：
        以前这里直接 `with self.store.tx()` 执行 INSERT，绕过了 store 方法层，
        后果是①没有幂等返回值，调用方无法区分「新增」与「已存在」；
        ②没有失败记账，桥接层统计看不到这批写入；
        ③与「ID/写入只经 store」的统一原则不一致（A1 事故就是两套写法导致的）。

        `claim_id` 参数**不写库**：库内没有 claim_entities 表（BLK-3，需
        Schema v3，本批未授权）。传了就只做参数兼容，不假装完成了 Claim 级归属
        —— Claim↔Entity 目前只能经 `store.entities_for_claim()` 由 Event 派生。
        """
        out = []
        for hit in detect(text):
            if hit["method"] == "AMBIGUOUS_ALIAS":
                res = self.resolve(hit["name"], context=text)
            else:
                res = self.resolve(hit["canonical"], context=text,
                                   entity_type=hit["type"])
            eid = res.get("entity_id")
            method = res.get("method", "")
            # 只有「已知身份」才建行/挂链：
            #   ALIAS_EXACT        别名表命中（含运行时登记）
            #   AMBIGUOUS_CONTEXT  上下文消歧成功
            # 单人名兜底（PERSON_NAMES，confidence 0.5）**不建实体、不挂链**：
            # 它只是「看起来像人名」，据此创建实体等于把猜测写成事实。
            trusted = method in ("ALIAS_EXACT", "AMBIGUOUS_CONTEXT")
            canonical = res.get("canonical") or hit["canonical"] or ""
            if eid and trusted:
                self._ensure_entity(eid, canonical, hit["type"])
            linked = None
            if eid and event_id and trusted:
                try:
                    linked = bool(self.store.link_event_entity(
                        event_id, eid, role=hit["type"].lower()))
                except Exception:                  # noqa: BLE001 —— 单条失败不中断
                    # 保持 None：区分「写成功但已存在（False）」与「写失败（None）」。
                    # 若在这里填 False，桥接层统计会把失败算成幂等命中。
                    linked = None
            if not eid or not trusted:
                # 解析不出唯一实体 / 只有低置信猜测 → 留候选，不猜、不合并。
                # 记两个来源：`method` 是检出方式（这条为什么被当成候选），
                # `resolve_method` 是解析结论（别名表查到了几个）。
                # 只记一个会把「PERSON_NAMES 猜出来的」和「别名表里没有的」
                # 混成一类，事后无法判断该补别名还是该放弃。
                cand = {
                    "surface": hit["name"],
                    "type": hit["type"],
                    "method": hit["method"],
                    "resolve_method": method or "FOUND_NONE",
                    "candidates": res.get("candidates", []),
                    "text_len": len(text or ""),
                }
                self.candidates.append(cand)
                # P0：落库。只收「名字来自别名表但身份未定」的候选
                # （AMBIGUOUS_ALIAS / ALIAS_TABLE），不落 PERSON_NAMES 猜测。
                # 理由有实测支撑：正文级单人名兜底每篇会产出 84~94 个假人物，
                # 把它们写进台账等于用噪声淹没真正需要人工看的候选。
                # 需要连猜测一起收时由调用方显式打开 `persist_guesses`。
                if persist_candidates and self._candidate_persistable(hit):
                    try:
                        self.ledger.propose(
                            hit["name"], hit["type"],
                            context=text, method=hit["method"],
                            resolve_method=cand["resolve_method"],
                            candidates=cand["candidates"],
                            confidence=res.get("confidence", 0.0),
                            source_refs=source_refs)
                    except Exception as e:         # noqa: BLE001 —— 单条不中断
                        self.alias_conflicts.append(
                            {"alias": hit["name"], "reason":
                             f"CANDIDATE_PERSIST_FAILED: {type(e).__name__}: {e}"})
            out.append({
                "name": hit["name"],
                "canonical": canonical,
                "type": hit["type"],
                "entity_id": eid if trusted else None,
                "method": method,
                "confidence": res.get("confidence", 0.0),
                "linked_to_event": linked,
            })
        return out

    @staticmethod
    def _candidate_persistable(hit):
        """这条候选值不值得落库。

        默认只收「名字确实来自判据表、只是身份没定」的两类（AMBIGUOUS_ALIAS /
        ALIAS_TABLE）。PERSON_NAMES 是**猜测**（"看起来像人名"），实测每篇
        正文会产出 84~94 个，落库等于用噪声淹没真候选。
        需要连猜测一起收时打开 `FIO_INTEL_CANDIDATE_GUESSES=1`。
        """
        import os
        method = hit.get("method") or ""
        if method in ("AMBIGUOUS_ALIAS", "ALIAS_TABLE", "CLUB_CONTEXT"):
            return True
        return os.environ.get("FIO_INTEL_CANDIDATE_GUESSES", "").strip() in (
            "1", "true", "yes", "on")

    # ---- 别名提议（不自动合并）----
    def propose_alias_candidates(self, names, threshold=0.82):
        """给出一批「看起来像同一个实体」的提议，**不写库**。

        用途：人工扩充别名表。实测量级（字符二元组 Jaccard）：

          · `Emiliano Martinez` vs `Emiliano Martínez` = 1.000（重音差异）
          · `Emiliano Martínez` vs `Lisandro Martínez`   = 0.474（同姓不同人）
          · `Pedro Neto` vs `João Pedro`                = 0.364
          · `Bernardo Silva` vs `David Silva`           = 0.235

        阈值 0.82 只够捞出重音/拼写差异这一类，捞不到「同姓不同人」——
        这是刻意的：同姓不同人的相似度天然就在 0.2~0.5 之间，落在
        「看起来像」的区间里，任何基于相似度的自动合并都会把他们并掉
        （T3 事故形态）。所以相似度高只产出提议，且必须人工确认。
        """
        def bigrams(s):
            s = normalize(s).replace(" ", "")
            return {s[i:i + 2] for i in range(len(s) - 1)} or {s}

        out = []
        uniq = sorted(set(n for n in names if n))
        for i in range(len(uniq)):
            for j in range(i + 1, len(uniq)):
                a, b = uniq[i], uniq[j]
                ba, bb = bigrams(a), bigrams(b)
                if not ba or not bb:
                    continue
                score = len(ba & bb) / len(ba | bb)
                if score >= threshold:
                    out.append({
                        "a": a, "b": b, "similarity": round(score, 3),
                        "auto_merged": False,
                        "requires_human_review": True,
                        "note": "相似度只用于提议；合并必须依据别名表或上下文消歧",
                    })
        return sorted(out, key=lambda x: -x["similarity"])


# ==================== P0 候选台账 ====================
class CandidateLedger:
    """候选实体的持久化台账。

    三步骤契约（PHASE-11 确立，PHASE-12 落地）：
        文本识别 → 候选 → 别名匹配/消歧 → 正式实体确认 → 关系端点验证

    候选在任何一步都不会变成关系端点：本类只写 `CANDIDATE_*` 行与
    `verification_status`，正式实体只由 `approve()` 创建；而关系端点由
    `link_text()` 从**正式**别名表取。两条路径之间没有捷径。

    为什么候选不写 `entity_aliases`：别名表是「这个字符串就是那个实体」的
    断言，且带全局唯一约束。把未确认的写法写进去，等于让候选占用正式实体的
    别名位，后续真身登记时反而冲突 —— 隔离必须从别名表开始。
    """

    def __init__(self, store):
        self.store = store

    # ---------- 读 ----------
    def _rows(self, status=None, limit=200):
        return [dict(r) for r in self.store._conn.execute(
            candidate_rows_sql(status, limit),
            (() if not status else (status,)) + (int(limit),)).fetchall()]

    def list_candidates(self, status=None, limit=200):
        return [self._view(r) for r in self._rows(status, limit)]

    def get(self, candidate_id):
        row = self.store.get_entity(candidate_id)
        if not row or not is_candidate_type(row.get("entity_type")):
            return None
        return self._view(row)

    def stats(self):
        out = {s: 0 for s in CANDIDATE_STATES}
        for r in self._rows(limit=100000):
            st = r.get("verification_status") or "CANDIDATE"
            out[st] = out.get(st, 0) + 1
        return out

    @staticmethod
    def _json_of(raw, default):
        if isinstance(raw, (dict, list)):
            return raw
        if isinstance(raw, str) and raw:
            try:
                import json
                got = json.loads(raw)
                return got if isinstance(got, type(default)) else default
            except Exception:                      # noqa: BLE001
                return default
        return default

    def _view(self, row):
        a = self._json_of(row.get("attributes"), {})
        return {
            "candidate_id": row.get("entity_id"),
            "surface": a.get("surface") or row.get("canonical_name") or "",
            "entity_type": row.get("entity_type"),
            "formal_type": formal_type_of(row.get("entity_type")),
            "status": row.get("verification_status"),
            "confidence": a.get("confidence", 0.0),
            "method": a.get("method", ""),
            "resolve_method": a.get("resolve_method", ""),
            "candidates": a.get("candidates", []),
            "source_refs": a.get("source_refs", []),
            "history": a.get("history", []),
            "promoted_entity_id": a.get("promoted_entity_id", ""),
            "updated_at": row.get("updated_at") or "",
        }

    # ---------- 写 ----------
    @staticmethod
    def initial_status(candidates, confidence=0.0):
        """新候选的初始状态。

        判据只看「有没有多个可能身份」，不看「像不像人名」：
        像不像决定要不要立候选（在 `link_text` 里判），有几个身份决定
        下一步是做消歧还是直接送审。两者混在一起会让高分歧义名直接进审核队列。
        """
        cands = [c for c in (candidates or []) if c]
        if len(cands) > 1:
            return "DISAMBIGUATION_REQUIRED"
        if confidence and confidence >= 0.8:
            return "READY_FOR_REVIEW"
        return "CANDIDATE"

    def propose(self, surface, entity_type, *, context="", method="",
                resolve_method="", candidates=None, confidence=0.0,
                source_refs=None, status=None):
        """发现一个候选并持久化。幂等：同一 (类型, 写法) 只留一行。

        已进入终结态（APPROVED / REJECTED / MERGED）的候选**不会**被
        后续同文报道改回 OPEN：人工已经判过的事，不该因为下一篇转载复活。
        但证据来源会继续追加，便于事后追查「它到底在哪些报道里出现过」。
        """
        surface = (surface or "").strip()
        if not surface:
            return None
        ctype = candidate_entity_type(entity_type)
        import intel_store as S
        # 幂等键用 normalize(surface)：`Martínez` 与 `Martinez` 是同一个人
        # 的两种写法，若按原始字符串建 ID，库里会留下两行互不相干的候选，
        # 人工审批时得自己发现「这两条其实是一个」。归一化后同一写法只一行，
        # 原始拼写保留在 attributes.surface 里供显示与审批。
        key = normalize(surface) or surface.lower()
        cid = S._id("ent", ctype, key)

        existing = self.store.get_entity(cid)
        attrs = dict(self._json_of((existing or {}).get("attributes"), {}))
        if existing:
            cur = existing.get("verification_status") or "CANDIDATE"
            if cur not in CANDIDATE_OPEN_STATES:
                if source_refs:
                    self._append_refs(cid, attrs, existing, source_refs)
                return self.get(cid)
            st = cur
            # 只在「状态没升级过」时才允许升级到消歧态：DISAMBIGUATION_REQUIRED
            # 比 CANDIDATE 更具体，反过来降级会丢掉已知的歧义信息。
            if st == "CANDIDATE" and len([c for c in (candidates or []) if c]) > 1:
                st = "DISAMBIGUATION_REQUIRED"
        else:
            st = status or self.initial_status(candidates, confidence)

        refs = list(attrs.get("source_refs") or [])
        for r in (source_refs or []):
            if r and r not in refs:
                refs.append(r)
        history = list(attrs.get("history") or [])
        # DEF-06（history 重复行）曾在本批尝试"相同条目只留一条"，但
        # tests/phase12/test_p0_candidate.py::test_06 明确要求"每次发现都应留痕"
        # （3 次 propose → ≥3 行）。两者冲突，本批选择**不改既有契约**：
        # 保留逐次留痕，把"上限 20 会被 discovery 行挤爆"登记为 P2 待决
        # （PHASE14_NEXT_BACKLOG），等产品确认"发现次数"该不该单独计数后再动。
        history.append({"status": st, "at": _now_iso(), "actor": "discovery",
                        "note": f"{method}/{resolve_method}"})

        merged = {
            "candidate": True,
            # 原始拼写单独存：canonical_name 用的是归一化写法（幂等键），
            # 直接拿它显示会把 `Martínez` 变成 `martinez`。
            "surface": surface,
            "formal_type": formal_type_of(ctype),
            "candidate_status": st,
            "method": method or attrs.get("method", ""),
            "resolve_method": resolve_method or attrs.get("resolve_method", ""),
            "candidates": list(candidates or attrs.get("candidates") or []),
            "confidence": max(float(confidence or 0.0),
                              float(attrs.get("confidence") or 0.0)),
            "context": (context or attrs.get("context") or "")[:400],
            "source_refs": refs[-20:],
            "history": self._trim_history(cid, history),
        }
        self.store.upsert_entity(entity_type=ctype, canonical_name=key,
                                 aliases=None, attributes=merged,
                                 verification_status=st)
        return self.get(cid)

    def _trim_history(self, candidate_id, history):
        """裁剪展示用历史，但**不得成为数据丢失点**（PHASE-15 LINE C）。

        上限 20 是展示层约束。旧实现直接在 `attributes.history` 上
        `history[-20:]` 后覆盖写回，第 21 条产生时第 1 条在写入**之前**
        就被剔除 —— 库里从未存在过 21 条并存的状态，因此不可恢复。
        实测 25 次重复发现丢失 5 条（`tools/phase15/repro_def06.py`）。

        修法：截断前先问 store 有没有 `audit_sink`。
          · 有 sink（PHASE-15 隔离库显式安装）→ 由 sink 把全部条目追加到
            独立表 `candidate_history`，返回最近 20 条；
          · 无 sink（生产库 / 未安装 / phase12 契约测试）→ 与 `history[-20:]`
            逐字节等价，零回归。

        这样"最近 20 条"仍是 API 契约，但"全部历史"不再丢。
        """
        sink = getattr(self.store, "audit_sink", None)
        if sink is None:
            return list(history)[-20:]
        try:
            got = sink(candidate_id, list(history))
        except Exception:                      # noqa: BLE001
            # sink 故障不得让审批/发现本身失败：退化为旧行为，
            # 丢失风险由 `candidate_history.verify` 事后检出。
            return list(history)[-20:]
        return list(got)[-20:] if got is not None else list(history)[-20:]

    def _append_refs(self, cid, attrs, existing, source_refs):
        refs = list(attrs.get("source_refs") or [])
        for r in source_refs:
            if r and r not in refs:
                refs.append(r)
        if len(refs) == len(attrs.get("source_refs") or []):
            return
        attrs["source_refs"] = refs[-20:]
        self.store.upsert_entity(
            entity_type=existing.get("entity_type"),
            canonical_name=existing.get("canonical_name"),
            aliases=None, attributes=attrs,
            verification_status=existing.get("verification_status") or "CANDIDATE")

    def _transition(self, candidate_id, status, actor, note, **extra):
        """状态机迁移。**每一次迁移都留一条完整审计行**。

        PHASE-13 LINE C 要求审批可追责，所以这里记的不只是「变成了什么」，
        还包括：谁（actor）、何时（action_at）、从什么状态来
        （previous_status）、指向哪个正式实体（target_entity_id）、
        凭什么（reason）、以及这条审计自己的 ID（audit_record_id）。
        没有 audit_record_id 的话，「我批过这一条」在库里无法被单独引用，
        事后只能靠人翻 JSON 数组——那不是审计，是日志。
        """
        rec = self.get(candidate_id)
        if not rec:
            raise KeyError(f"候选不存在：{candidate_id}")
        row = self.store.get_entity(candidate_id)
        attrs = dict(self._json_of(row.get("attributes"), {}))
        history = list(attrs.get("history") or [])
        prev = rec.get("status") or ""
        at = _now_iso()
        target = extra.get("promoted_entity_id") or ""
        audit_id = "aud_" + hashlib.sha256(
            f"{candidate_id}|{prev}|{status}|{at}|{actor}".encode("utf-8")
        ).hexdigest()[:12]
        history.append({"status": status, "at": at,
                        "actor": actor or "unknown", "note": note or "",
                        "action": status, "previous_status": prev,
                        "new_status": status, "action_at": at,
                        "reason": note or "", "target_entity_id": target,
                        "audit_record_id": audit_id})
        audit = list(attrs.get("audit") or [])
        audit.append({"audit_record_id": audit_id, "candidate_id": candidate_id,
                      "actor": actor or "unknown", "action": status,
                      "action_at": at, "reason": note or "",
                      "target_entity_id": target,
                      "previous_status": prev, "new_status": status})
        attrs.update({"candidate_status": status,
                      "history": self._trim_history(candidate_id, history),
                      "audit": audit[-50:]})
        attrs.update({k: v for k, v in extra.items() if v})
        self.store.upsert_entity(
            entity_type=row.get("entity_type"),
            canonical_name=row.get("canonical_name"),
            aliases=None, attributes=attrs, verification_status=status)
        return self.get(candidate_id)

    def approve(self, candidate_id, *, actor="", note="", canonical_name=None,
                aliases=None):
        """人工确认：候选 → 正式实体。返回正式 entity_id。

        这是**唯一**能把候选变成正式实体的入口。它要求调用方给出 actor，
        不是为了审计好看，而是为了让「谁批的」在库里留痕 —— 没有 actor 的
        审批等于没有审批，事后无法追责，也无法判断该不该信。
        """
        if not (actor or "").strip():
            raise ValueError("审批必须给出 actor（谁批的），不接受匿名审批")
        reg = EntityRegistry(self.store)
        # FIO-PHASE-14 LINE D：建正式实体与改候选状态必须在**同一个事务**里。
        # 旧实现先 register 再 _transition，第二步抛错就会留下一个孤儿正式实体
        # （候选仍停在 CANDIDATE，下次审批再建一个，审计行也没有）。
        # 现在任一步失败都会整体回滚，库要么"批完了"，要么"完全没批"。
        #
        # 状态必须**在事务内重读**：事务外的 rec 是过期的（TOCTOU），
        # 两个操作员同时审批时会各自通过校验，写出两条审计。
        with self.store.tx():
            rec = self.get(candidate_id)
            if not rec:
                raise KeyError(f"候选不存在：{candidate_id}")
            if rec["status"] in ("APPROVED", "MERGED"):
                return rec["promoted_entity_id"]
            if rec["status"] == "REJECTED":
                raise ValueError(f"候选已被驳回，不能直接确认：{candidate_id}")
            ftype = rec["formal_type"]
            cname = (canonical_name or rec["surface"]).strip()
            eid = reg.register(
                ftype, cname,
                aliases=list(aliases or [rec["surface"]]),
                verification_status="APPROVED",
                source_refs=[r.get("url") or r.get("raw_id") or ""
                             for r in rec["source_refs"] if r])
            self._transition(candidate_id, "APPROVED", actor, note,
                             promoted_entity_id=eid)
        return eid

    def reject(self, candidate_id, *, actor="", reason=""):
        if not (actor or "").strip():
            raise ValueError("驳回必须给出 actor（谁判的）")
        with self.store.tx():
            rec = self.get(candidate_id)          # 事务内重读，防 TOCTOU
            if not rec:
                raise KeyError(f"候选不存在：{candidate_id}")
            if rec["status"] == "APPROVED":
                raise ValueError(f"候选已确认，不能直接驳回：{candidate_id}")
            return self._transition(candidate_id, "REJECTED", actor, reason)

    def merge(self, candidate_id, into_entity_id, *, actor="", note=""):
        """并入既有正式实体（别名补登记，不新建实体）。"""
        if not (actor or "").strip():
            raise ValueError("合并必须给出 actor（谁判的）")
        target = self.store.get_entity(into_entity_id)
        if not target:
            raise ValueError(f"目标实体不存在：{into_entity_id}")
        if is_candidate_type(target.get("entity_type")):
            raise ValueError("不能把候选并入另一个候选；合并目标必须是正式实体")
        # 别名折入与状态迁移同属一次裁决：任一步失败都不能留下"半并"状态。
        # 而 link_alias 没有 unlink 接口，写进去就撤不回——更需要事务兜底。
        with self.store.tx():
            rec = self.get(candidate_id)          # 事务内重读，防 TOCTOU
            if not rec:
                raise KeyError(f"候选不存在：{candidate_id}")
            try:
                self.store.link_alias(into_entity_id, rec["surface"],
                                      alias_type="MERGED", confidence=0.9)
            except Exception as e:                 # noqa: BLE001
                # 别名冲突说明这个写法已属于别的实体 —— 那是另一种裁决，不是合并。
                raise ValueError(f"别名已属于其他实体，不能合并：{e}") from e
            return self._transition(candidate_id, "MERGED", actor, note,
                                    promoted_entity_id=into_entity_id)


# ==================== 关系网络 ====================
def _resolve_endpoints(claim_text, predicate, registry):
    """按谓词的实体类型要求，从文本里挑出 (主体, 客体)。

    为什么要按类型挑，而不是「先到先得」：
    "Michael Oliver appointed to referee FA Cup final" 里既有裁判也有人名，
    如果只按「第一个 PERSON」取，会得到 (Michael Oliver, FA Cup) 然后
    套上 HEAD_COACH_OF —— 一条形式合法、语义荒谬的边。
    按 `PREDICATE_TYPES` 要求挑，取不到就不建边。
    """
    ents = [h for h in registry.link_text(claim_text) if h.get("entity_id")]
    by_type = {}
    for e in ents:
        by_type.setdefault(e["type"], []).append(e)

    want = PREDICATE_TYPES.get(predicate)
    if not want:
        return None, None, "PREDICATE_WITHOUT_TYPE_SPEC"
    subj_types, obj_types = want

    # REFEREE 在 detect 里是独立类型；但种子里裁判也是"人"，
    # 若谓词要 PERSON 而文本里只有 REFEREE，视为不匹配（不猜）。
    subj = None
    for t in subj_types:
        if by_type.get(t):
            subj = by_type[t][0]
            break
    obj = None
    for t in obj_types:
        # 跳过与主体同一个实体：`REPRESENTED_BY` 两边都是 PERSON 时，
        # 不排除主体就会选到自己，得到「Mendes 代表 Mendes」这种自环。
        for cand in by_type.get(t) or []:
            if subj and cand["entity_id"] == subj["entity_id"]:
                continue
            obj = cand
            break
        if obj:
            break
    if not subj:
        return None, None, f"NO_SUBJECT_{'/'.join(subj_types)}"
    if not obj:
        return None, None, f"NO_OBJECT_{'/'.join(obj_types)}"
    return subj, obj, ""


def _payload_of(row):
    """证据行的 payload（P8-01 写入的 tier / independent / independence_key）。

    历史行没有这些字段（P8-01 之前的写法），这里返回空 dict —— 调用方
    要能区分「明确标成 CONTEXT」与「老数据没标」，两者的处置不同。
    """
    p = row.get("payload")
    if isinstance(p, dict):
        return p
    if isinstance(p, str) and p:
        try:
            import json
            got = json.loads(p)
            return got if isinstance(got, dict) else {}
        except Exception:                          # noqa: BLE001
            return {}
    return {}


# 能支撑一条关系的最低证据等级。CONTEXT 是同源上下文，SELF 是主张自己的
# 原发媒体 —— 二者都可以作为旁证存在，但都不能单独把一条关系「证成」。
_REL_EVIDENCE_TIERS = ("CONTENT", "SELF")


def _admit_rel_evidence(ev_rows):
    """关系证据准入：返回 (可用的证据行, 按原因分的拒绝计数)。

    三条规则，都对得上 P8-01 已经落库的分级：
      1. CONTRADICTS 的不能拿去支撑关系（它是在反驳这条主张）；
      2. 明确标成 CONTEXT 的只算上下文，不能升级成关系依据；
      3. 没有 tier 的历史行按「非反驳即接受」处理，保持老数据可推导。
    第 3 条是兼容而不是放宽：P8-01 之前的证据行不可能有分级，
    一律拒掉会让所有历史 claim 突然建不出关系。
    """
    ok, reject = [], {}
    for e in ev_rows or []:
        stance = (e.get("stance") or "").upper()
        if stance == "CONTRADICTS":
            reject["CONTRADICTS"] = reject.get("CONTRADICTS", 0) + 1
            continue
        tier = (_payload_of(e).get("tier") or "").upper()
        if tier and tier not in _REL_EVIDENCE_TIERS:
            reject["CONTEXT_ONLY"] = reject.get("CONTEXT_ONLY", 0) + 1
            continue
        ok.append(e)
    return ok, reject


def _parse_ts(raw):
    """ISO 时间字符串 → 带时区 datetime；解析失败返回 None。"""
    import datetime as _dt
    if not raw:
        return None
    t = str(raw).strip().replace("Z", "+00:00")
    try:
        got = _dt.datetime.fromisoformat(t)
    except ValueError:
        return None
    return got if got.tzinfo else got.replace(tzinfo=_dt.timezone.utc)


def _earliest_observed(ev_rows):
    """一条 Claim 名下最早的可比时间（ISO 字符串）。

    两种写法都在库里出现过：`2024-06-03T14:18:27.641Z` 与
    `2024-06-03T15:00:00+0000`。因此不能直接比字符串 —— 要解析成
    datetime 再比，解析失败的按「不参与比较」处理，不拿坏数据当最早值。

    P1 起优先读 payload 里的 `published_at_utc`：它是跨来源比较用的 UTC 规范值，
    而 observed_at 保留来源时区偏移（同一时刻的东京稿与伦敦稿字符串不同，
    直接比字符串会把先后判反）。老数据没有这两个字段，退回读 observed_at。
    """
    best, best_raw = None, ""
    for e in ev_rows or []:
        payload = _payload_of(e)
        raw = payload.get("published_at_utc") or e.get("observed_at")
        got = _parse_ts(raw)
        if got is None:
            continue
        if best is None or got < best:
            best, best_raw = got, str(e.get("observed_at") or raw)
    return best_raw


def _relation_time(ev_rows):
    """关系起点该用哪个时间，以及凭什么。返回 (ISO 字符串, 依据标签)。

    与 `_earliest_observed` 的差别在于**它会拒绝兜底值**：
    payload 里明确标了 `OBSERVED_FALLBACK` 的行，其 observed_at 是采集时间，
    不能拿来当关系起点 —— 那正是本批要修的错。老数据没有标签，按可用处理
    （否则 PHASE-09 之前的关系会集体消失，那是另一种造假）。

    取不到任何可用时间时返回 ("", "UNKNOWN")：宁可留空，也不用当前时间凑。
    """
    usable, explicit_pub = [], False
    for e in ev_rows or []:
        payload = _payload_of(e)
        basis = str(payload.get("time_basis") or "").upper()
        if basis == "OBSERVED_FALLBACK":
            continue
        raw = payload.get("published_at_utc") or e.get("observed_at")
        got = _parse_ts(raw)
        if got is None:
            continue
        usable.append((got, str(e.get("observed_at") or raw)))
        if payload.get("published_at_iso"):
            explicit_pub = True
    if not usable:
        return "", "UNKNOWN"
    usable.sort(key=lambda x: x[0])
    return usable[0][1], ("SOURCE_PUBLICATION_TIME_ONLY" if explicit_pub
                          else "UNKNOWN")


def _now_iso():
    """当前 UTC 时间（秒级 ISO）。只在调用方没给时间时兜底。"""
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def derive_relationships(store, claims, closed_out=None):
    """从 Claim 推导关系。返回 (关系列表, 跳过原因统计)。

    每条关系都必须带 evidence_refs（claim_id + evidence_ids），
    没有证据的关系写不进去——`upsert_relationship` 会直接拒。

    验证状态取自 Claim 状态，不新造一套：
      SUPPORTED        → REPORTED（多源一致，但仍是报道口径）
      CONFLICTING      → DISPUTED
      UNVERIFIED/REFUTED → UNVERIFIED

    `closed_out`：可选列表。离任类 claim 不走「建边」，走「关闭在任关系」，
    关闭记录塞进这个列表而不是塞进返回值 —— 返回值保持 (out, skipped)
    两元组，历史调用方（含 6 处测试）不用跟着改。
    """
    reg = EntityRegistry(store)
    out, skipped = [], {}
    status_map = {"SUPPORTED": "REPORTED", "CONFLICTING": "DISPUTED",
                  "UNVERIFIED": "UNVERIFIED", "REFUTED": "UNVERIFIED"}

    def skip(reason):
        skipped[reason] = skipped.get(reason, 0) + 1

    for claim in claims:
        raw_pred = (claim.get("predicate") or "").upper()
        text = claim.get("claim_text") or ""
        ev_all = store.evidence_for_claim(claim["claim_id"])
        # 关系的起点/终点取**来源自己写的发布时间**，取不到才退回 claim 的入库时间。
        # 为什么不是 claim.first_seen_at：那是「流水线什么时候看到这条」，
        # 不是「事情什么时候发生」。真实回放里 2024 年的任命与 2026 年的离任
        # 会在同一秒入库，两条关系的有效区间就都变成同一时刻 —— 时间轴直接塌掉，
        # 而 valid_to 看上去还是非空的，比空着更容易骗人。
        # 证据行上的 observed_at 来自源站 published（bridge 写入时带下来的），
        # 是来源自述时间，不是我们自己编的日期（P9-A2 的禁止项针对后者）。
        # P1：把「这个时间是什么」也一并记下来。只写时间不写依据，等于让下一个
        # 读代码的人自己猜 valid_from 是发布时间还是入库时间——这正是缺陷成因。
        at, time_basis = _relation_time(ev_all)
        ev_ok, _rej = _admit_rel_evidence(ev_all)

        # 离任类：不新建边，只把既有的在任关系关掉（P9-A2）。
        # 为什么用 HEAD_COACH_OF 解析端点：离任的主客体与任职完全同一对，
        # 另立一套类型声明只会让同一对实体出现两种解析结果。
        if raw_pred == "DEPARTURE":
            subj, obj, why = _resolve_endpoints(text, "HEAD_COACH_OF", reg)
            if not subj or not obj:
                skip(f"ENDPOINT_UNRESOLVED:{why}")
                continue
            if not ev_ok:
                skip("EVIDENCE_ABSENT")
                continue
            # P1：离任必须有一个明确的时间依据才能关边。
            # 旧实现 `at or _now_iso()` 在没有任何来源时间时拿**当前时间**当
            # valid_to —— 这不是「兜底」，是把关系结束时间伪造在了今天。
            # 宁可跳过并计数，也不能让时间轴上多出一个凭空的日子。
            if not at:
                skip("NO_TIME_BASIS")
                continue
            refs = [{"claim_id": claim["claim_id"],
                     "evidence_ids": [e["evidence_id"] for e in ev_ok],
                     "raw_ids": sorted({e["raw_id"] for e in ev_ok
                                        if e.get("raw_id")}),
                     "time_basis": time_basis}]
            try:
                n = store.close_relationships(subj["entity_id"], "HEAD_COACH_OF",
                                              obj["entity_id"],
                                              at=at,
                                              evidence_refs=refs)
            except Exception as e:             # noqa: BLE001
                skip(f"STORE_REJECT:{type(e).__name__}")
                continue
            if not n:
                # 没有在任关系可关。不是错误，但也确实什么都没发生：
                # 单独计数，免得「离任 3 条」看起来像「关掉了 3 条」。
                skip("NO_OPEN_RELATIONSHIP")
                continue
            if closed_out is not None:
                closed_out.append({"subject": subj["canonical"],
                                   "predicate": "HEAD_COACH_OF",
                                   "object": obj["canonical"],
                                   "valid_to": at, "closed": n})
            continue

        predicate = CLAIM_TO_RELATION.get(raw_pred)
        if not predicate:
            skip("PREDICATE_NOT_MAPPED")
            continue
        subj, obj, why = _resolve_endpoints(text, predicate, reg)
        if not subj or not obj:
            skip(f"ENDPOINT_UNRESOLVED:{why}")
            continue
        # 一条证据都没有的关系不允许写（P5-07 的语义空洞边）。
        # 这里不是在提高门槛：`upsert_relationship` 本来就要求 evidence_refs
        # 非空，但空列表的 dict 能绕过它 —— 现在连「有壳无肉」也拦掉。
        if not ev_ok:
            skip("EVIDENCE_ABSENT")
            continue
        refs = [{"claim_id": claim["claim_id"],
                 "evidence_ids": [e["evidence_id"] for e in ev_ok],
                 "raw_ids": sorted({e["raw_id"] for e in ev_ok if e.get("raw_id")}),
                 "time_basis": time_basis}]
        # 置信度按**独立来源组数**算（P8-NEW-04）。
        # 旧实现数的是 `independence_group`（= 域名），转载到三家不同域名
        # 就算 3 个来源，置信度被转载抬上去。P8-01 已经把真实独立性写进
        # payload，这里直接用，不再自己数一遍域名。
        tiers = [_payload_of(e).get("tier") for e in ev_ok]
        if any(tiers):
            indep = {(_payload_of(e).get("independence_key") or "")
                     for e in ev_ok if _payload_of(e).get("independent")}
            indep.discard("")
            conf = 0.5 + 0.15 * min(len(indep), 3)
        else:
            # 历史行（P8-01 之前写入）没有分级，退回旧口径，避免老数据全变 0.5
            conf = 0.5 + 0.15 * min(len({e.get("independence_group") for e in ev_ok}), 3)
        if claim.get("claim_status") == "CONFLICTING":
            conf = min(conf, 0.4)
        try:
            rid = store.upsert_relationship(
                subj["entity_id"], predicate, obj["entity_id"],
                evidence_refs=refs, confidence=round(conf, 2),
                valid_from=at,
                verification_status=status_map.get(claim.get("claim_status"),
                                                   "UNVERIFIED"))
        except Exception as e:
            skip(f"STORE_REJECT:{type(e).__name__}")
            continue
        out.append({"relationship_id": rid, "subject": subj["canonical"],
                    "predicate": predicate, "object": obj["canonical"],
                    "confidence": round(conf, 2),
                    "valid_from": at,
                    "verification_status": status_map.get(claim.get("claim_status"),
                                                          "UNVERIFIED"),
                    "evidence_refs": refs})
    return out, skipped
