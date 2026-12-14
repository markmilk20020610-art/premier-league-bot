"""事件主体与角色判定（FIO-PHASE-14 LINE C）。

## PHASE-13 的问题不是"抽不到名字"，是"抽到了错的名字"

49 个事件里 44 个给了主体，其中 5 个给错，而错的方式只有两类：

  ① **主语位被最显眼的人名占据**
     "JJ Gabriel catches Man United by surprise…" 判成 Manchester United
     "Clearlake Capital close on buying out Chelsea co-owners Todd Boehly…"
       判成 Todd Boehly
     "…following Rassie Erasmus six-match ban" 判成 Rassie Erasmus
  ② **主语位根本没人名时直接放弃**
     "Netflix, Fox and the $2bn bid…" / "Half of Premier League clubs…"
     落到 `t:` 兜底键，判 UNKNOWN —— 实体表里明明有 Netflix、有 Premier League

旧实现的选主体规则是"人物优先 + 位置窗口 8"，它答的是"标题里靠前有没有人"，
不是"这句话的动作是谁做的"。本模块改答后者：

    切分标题（冒号前缀 / 破折号副题 / 疑问引导词）
    → 取主句主语短语（第一个动词之前）
    → 判断该短语是不是"能执行动作的东西"：组织 > 人物 > 俱乐部 > 赛事
    → 都不成立就 UNKNOWN（不用"最显眼的人名"凑数）

## 为什么"组织优先于人物"

`Clearlake Capital` 里有 `Capital`（组织后缀），`South Africa Rugby` 里有
`Rugby`（组织词），`Liverpool owner FSG` 是"俱乐部 + 所有者"结构。
先判人物就会把机构当成人，这正是 PHASE-13 的第 5 条错误。
但"人物优先于俱乐部"仍要保留：`JJ Gabriel catches Man United` 的动作
执行者是人，俱乐部是宾语——两条规则的顺序必须按"谁是执行者"来定，
不是按"谁更常见"来定。

## 角色体系

    SUBJECT       事件核心主体（动作执行者）
    PARTICIPANT   参与了事件、但不是核心主体
    MENTIONED     仅被提及
    CLUB          俱乐部实体
    ORGANIZATION  组织/公司/赛事机构
    UNKNOWN       判定不了

`SUBJECT` 是唯一的"主角"标记；`CLUB` / `ORGANIZATION` 是**实体类型**，
不是参与程度——PHASE-13 把两者塞进同一列（`SUBJECT` vs `club`，大小写还不统一），
导致 `WHERE role='subject'` 静默返回 0 行。

## 边界

本模块**不写库、不建实体、不挂载**。未审批候选一律不挂的 P0 红线不变，
挂载由 `intel_bridge` 决定。
"""

import re

import claims as _claims
import evidence as ev

ROLE_SUBJECT = "SUBJECT"
ROLE_PARTICIPANT = "PARTICIPANT"
ROLE_MENTIONED = "MENTIONED"
ROLE_CLUB = "CLUB"
ROLE_ORG = "ORGANIZATION"
ROLE_UNKNOWN = "UNKNOWN"

ALL_ROLES = (ROLE_SUBJECT, ROLE_PARTICIPANT, ROLE_MENTIONED,
             ROLE_CLUB, ROLE_ORG, ROLE_UNKNOWN)

TYPE_PERSON = "PERSON"
TYPE_CLUB = "CLUB"
TYPE_ORG = "ORGANIZATION"
TYPE_UNKNOWN = "UNKNOWN"

# 动词：只收方向明确的高频词。含糊的（set / eye / close）留在表外，
# 它们经常是名词或形容词（"transfer window closes" / "close on buying"）。
_VERBS = {
    "catches", "catch", "confirms", "confirm", "confirmed", "denies", "deny",
    "reveals", "reveal", "admits", "admit", "says", "said", "signs", "sign",
    "signed", "agrees", "agree", "agreed", "joins", "join", "joined",
    "leaves", "leave", "left", "exits", "exit", "steps", "step", "resigns",
    "resign", "quits", "quit", "sacked", "sacks", "sack", "axed", "axes",
    "appointed", "appoints", "appoint", "hires", "hire", "hired", "names",
    "named", "announce", "announces", "announced", "unveils", "unveiled",
    "holds", "hold", "held", "look", "looks", "looking", "search",
    "searching", "face", "faces", "facing", "condemns", "condemn", "slams",
    "blasts", "warns", "warned", "sent", "send", "sends", "pay", "pays",
    "paid", "closes", "closing", "buy", "buys", "buying", "sell", "sells",
    "selling", "spend", "spends", "spending", "return", "returns",
    "ban", "bans", "banned", "appeal", "appeals", "miss", "misses",
    "invite", "invites", "watch", "watches", "land", "lands",
    "complete", "completes", "completed", "suffer", "suffers", "rule",
    "rules", "ruled", "have", "has", "had", "are", "is", "was", "were",
    "will", "get", "gets", "give", "gives", "make", "makes",
}

_LEAD_NOISE = re.compile(
    r"^(why|what|when|where|who|how|which|were|was|is|are|will|would|"
    r"can|could|should|did|does|do|the|a|an)\b[\s,]*", re.I)

_QUANTIFIER = re.compile(r"^(half|most|many|some|all|several|few|none)\s+of\b", re.I)

_ORG_WORDS = {
    "capital", "group", "holdings", "holding", "partners", "investment",
    "investments", "fund", "bank", "energy", "media", "telecom",
    "insurance", "airlines", "airways", "ltd", "plc", "inc", "corp",
    "rugby", "cricket", "association", "federation", "union", "committee",
    "council", "trust", "foundation", "agency", "studios",
}

_KNOWN_COMPANIES = {
    "netflix", "fox", "sky", "amazon", "apple", "google", "disney",
    "spotify", "reuters", "bloomberg", "espn", "dazn", "meta",
    "adidas", "nike", "puma", "castore",
}

_COMPETITIONS = {
    "premier league", "champions league", "europa league", "conference league",
    "fa cup", "carabao cup", "championship", "world cup", "euros",
    "nations championship", "six nations", "la liga", "serie a",
    "bundesliga", "ligue 1", "mls",
}

# 职务词：出现在人名之前。`Swansea City CEO Tom Gorringe on…` 的主体是人。
_ROLE_WORDS = (
    "ceo", "boss", "chief executive", "chairman", "owner", "co-owner",
    "director", "manager", "head coach", "coach", "star", "striker",
    "defender", "keeper", "goalkeeper", "midfielder", "captain", "skipper",
    "president", "footballer", "player",
)

# 从属/伴随标记：人名只出现在这些词之后，说明它不是主句主语。
_SUBORDINATORS = {"following", "after", "amid", "despite", "because",
                  "including", "alongside", "against", "over", "with"}

_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")


def _tokens(text):
    return [(m.group(0), m.start(), m.end()) for m in _WORD.finditer(text or "")]


def _is_cap(tok):
    return bool(tok) and tok[0].isupper()


def _norm(s):
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _clean_surface(s):
    """去掉所有格后缀：`Mauricio Pochettino's` → `Mauricio Pochettino`。"""
    return re.sub(r"['\u2019]s$", "", (s or "").strip())


def _junk(word):
    """这个词能不能当人名的一部分（复用 claim 键的噪声表，口径只有一份）。"""
    k = _norm(word)
    if not k or len(k) < 2:
        return True
    return _claims._is_junk_key_token(k)        # noqa: SLF001


def _club_keys(text):
    try:
        import event_aggregate as ea
        return {str(k) for k in (ea._clubs(text or "") or ())}
    except Exception:                            # noqa: BLE001
        return set()


def _club_surface(text, key):
    """俱乐部键 → **规范名**。

    为什么不直接返回标题里的片段：`Leicester` / `Man United` 是同一家俱乐部
    的两种口语写法，直接拿去挂事件会出现"同一个俱乐部三种写法"。
    规范名取 `club_alias_dict.CLUB_ALIASES` 的键——那是全仓唯一的俱乐部名表，
    不另立一份；键与规范名之间用**产出该键的同一条正则**桥接。
    """
    try:
        import event_aggregate as ea
        import club_alias_dict as cad
    except Exception:                            # noqa: BLE001
        return key
    for pat, k in getattr(ea, "_CLUB_PATTERNS", ()):   # noqa: SLF001
        if k != key:
            continue
        try:
            rx = re.compile(r"^" + pat + r"$", re.I)
        except re.error:
            break
        for canonical in (cad.CLUB_ALIASES or {}):
            if rx.match(canonical or ""):
                return canonical
        # 规范名表里没有完全匹配的，退到"包含匹配"，取最短的那个（最具体）
        cands = [c for c in (cad.CLUB_ALIASES or {})
                 if re.search(r"\b" + pat + r"\b", c or "", re.I)]
        if cands:
            return sorted(cands, key=len)[0]
        m = re.search(r"\b" + pat + r"\b", text or "", re.I)
        if m:
            return " ".join(w.capitalize() if w.islower() else w
                            for w in m.group(0).split())
        break
    return key


# ==================== 标题切分 ====================
def split_title(title):
    t = (title or "").strip()
    m = re.match(r"^(.{2,60}?):\s+(.+)$", t)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    m = re.match(r"^(.{4,80}?)\s+[-–—]\s+(.{10,})$", t)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "", t


def _np_before_verb(text, limit=7):
    """主句主语短语：第一个动词之前的词（最多 7 个 token）。"""
    toks = _tokens(text)
    cut = len(toks)
    for i, (tok, _s, _e) in enumerate(toks):
        if i > 0 and tok.lower() in _VERBS:
            cut = i
            break
    return " ".join(t[0] for t in toks[:min(cut, limit)])


def _person_in(phrase):
    """短语里是否有一个"能当主语的人名"。返回 (name, basis) 或 ("","")。

    三条硬约束（都来自 PHASE-13 的 5 条错判）：
      · 两字母缩写（JJ）是合法名字 —— 旧实现按长度过滤，整组漏掉；
      · 人名前不能是介词/从属词（of / following / with）—— 那是背景或被提及；
      · 人名不能是噪声词（Nations / Championship / Sport News）。
    """
    toks = _tokens(phrase)
    for i, (tok, _s, _e) in enumerate(toks):
        if not _is_cap(tok) or _junk(tok):
            continue
        prev = toks[i - 1][0].lower() if i else ""
        if prev in ("of", "for", "from", "with", "by", "at", "in", "on",
                    "to", "and", "or", "as", "than", "about",
                    "following", "after", "amid", "despite", "because",
                    "including", "alongside", "against"):
            continue
        nxt = toks[i + 1][0] if i + 1 < len(toks) else ""
        if nxt and _is_cap(nxt) and not _junk(nxt):
            pair = f"{tok} {nxt}"
            # `Manchester City` / `West Bromwich Albion` 不是人名
            if _club_keys(pair) or _norm(nxt) in _ORG_WORDS:
                continue
            if _norm(tok) in _ORG_WORDS or _norm(tok) in _KNOWN_COMPANIES:
                continue
            if len(tok) >= 2 and (len(tok) > 2 or tok.isupper()):
                return pair, "PERSON_FULL_NAME"
        # 单名（Rodri / Alisson）：必须紧跟动词
        if len(tok) > 3 and not _junk(tok) and _norm(tok) not in _KNOWN_COMPANIES:
            for j in range(i + 1, min(i + 4, len(toks))):
                if toks[j][0].lower() in _VERBS:
                    return tok, "PERSON_SINGLE_NAME"
    return "", ""


def _classify_phrase(phrase, full_title=""):
    """主语短语 → (surface, type, basis)。**组织先于人物，人物先于俱乐部。**"""
    p = (phrase or "").strip()
    if not p:
        return "", TYPE_UNKNOWN, "EMPTY_PHRASE"
    low = p.lower()
    words = [w for w in _WORD.findall(p)]

    # 0. 短语以职务名词开头（"Goalkeeper involved in…"）→ 主体是无名角色
    #    这里**不**因为后面出现了人名就改判：那句里的 "footballer Jesus de Miguel"
    #    是受害者，不是被告。PHASE-13 第 4 条同类错误就是把被提及的人当主角。
    for rw in _ROLE_WORDS:
        if low.startswith(rw + " "):
            return "", TYPE_UNKNOWN, f"ROLE_NOUN_ONLY:{rw}"

    # 1. 所有者结构：`<俱乐部> owners <组织>` / `owner FSG`
    m = re.search(r"\bowners?\s+([A-Z][\w&.\-]*(?:\s+[A-Z][\w&.\-]*){0,2})", p)
    if m:
        name = m.group(1).strip()
        if len(name) > 2 and not _junk(name.split()[0]):
            return name, TYPE_ORG, "OWNER_PHRASE"

    # 2. 职务词 + 人名：`Swansea City CEO Tom Gorringe on…`
    for rw in _ROLE_WORDS:
        m = re.search(rf"\b{re.escape(rw)}\s+([A-Z][a-z]+(?:\s+[A-Z][a-z'\-]+)?)", p)
        if m:
            name = m.group(1)
            if not _junk(name.split()[0]) and not _club_keys(name):
                return name, TYPE_PERSON, f"ROLE_THEN_NAME:{rw}"

    # 3. 组织后缀：短语内出现即判组织（截到该词为止）
    for i, w in enumerate(words):
        if w.lower() in _ORG_WORDS:
            name = " ".join(words[:i + 1])
            if len(name) > 2:
                return name, TYPE_ORG, f"ORG_SUFFIX:{w.lower()}"

    # 4. 赛事/联盟：必须出现在短语**开头**（或 "Half of <赛事> clubs"）
    for comp in sorted(_COMPETITIONS, key=len, reverse=True):
        if not (low.startswith(comp) or _QUANTIFIER.search(low)):
            continue
        if comp in low:
            surface = " ".join(w.capitalize() if w not in ("of", "the") else w
                               for w in comp.split())
            return surface, TYPE_ORG, f"COMPETITION:{comp}"

    # 5. 已知公司/平台：取短语里**最先出现**的那一个
    #    `Netflix, Fox and the $2bn bid…` 的主体是 Netflix，不是 Fox。
    best = None
    for comp in _KNOWN_COMPANIES:
        m = re.search(rf"\b{re.escape(comp)}\b", low)
        if m and (best is None or m.start() < best[1]):
            best = (comp, m.start())
    if best:
        return best[0].capitalize(), TYPE_ORG, f"KNOWN_COMPANY:{best[0]}"

    # 6. 人物
    name, basis = _person_in(p)
    if name:
        return name, TYPE_PERSON, basis

    # 7. 俱乐部（只用短语判断，不用整条标题 —— 否则任何标题都会被俱乐部吃掉）
    keys = _club_keys(p)
    if keys:
        key = sorted(keys, key=len, reverse=True)[0]
        return _club_surface(p or full_title, key), TYPE_CLUB, f"CLUB_KEY:{key}"

    return "", TYPE_UNKNOWN, "NO_ENTITY_IN_SUBJECT_SLOT"


def _topic_person(title):
    """新闻标题的主题句式：`The curious case of X` / `X: …`。"""
    m = re.search(r"\b(?:case|future|situation|arrival|departure|appointment|signing)"
                  r"\s+of\s+([A-Z][a-z]+(?:\s+[A-Z][a-z'\-]+){1,2})", title or "")
    if m:
        name = m.group(1)
        if not _junk(name.split()[0]):
            return name
    return ""


def _appointed_person(title):
    """任命/解职句式里的"被任命者"——新闻学上的主体是这个人，不是俱乐部。"""
    pats = (
        r"\bappoint(?:s|ed)?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z'\-]+){1,2})\s+as\b",
        r"\bappointment\s+of\s+([A-Z][a-z]+(?:\s+[A-Z][a-z'\-]+){1,2})",
        r"\bnamed\s+([A-Z][a-z]+(?:\s+[A-Z][a-z'\-]+){1,2})\s+as\b",
    )
    for p in pats:
        m = re.search(p, title or "")
        if m:
            name = m.group(1)
            if _norm(name) in _COMPETITIONS or _norm(name) in _KNOWN_COMPANIES:
                continue
            if _club_keys(name):
                continue
            return name
    return ""


def determine(title, body=""):
    """判定一条事件的主角。返回 dict（见模块 docstring）。"""
    t = (title or "").strip()
    prefix, rest = split_title(t)
    surface, etype, basis = "", TYPE_UNKNOWN, ""

    # 1. 冒号前缀**只是一个人名**（`Vitor Matos: Strasbourg announce…`）
    if prefix:
        name, _b = _person_in(prefix)
        only_person = name and len(_WORD.findall(prefix)) <= 3 \
            and not _club_keys(prefix)
        if only_person:
            surface, etype, basis = name, TYPE_PERSON, "PERSON_PREFIX"

    # 2. 任命/解职句式
    if not surface:
        appointee = _appointed_person(rest or t) or _appointed_person(t)
        if appointee:
            surface, etype, basis = appointee, TYPE_PERSON, "APPOINTEE"

    # 3. 主题句式（`The curious case of X`）
    if not surface:
        tp = _topic_person(rest or t)
        if tp:
            surface, etype, basis = tp, TYPE_PERSON, "TOPIC_OF_PHRASE"

    # 4. 主句主语短语
    if not surface:
        seg = _LEAD_NOISE.sub("", rest or t)
        phrase = _np_before_verb(seg)
        surface, etype, basis = _classify_phrase(phrase, t)

    # 5. 退回冒号前缀（栏目名/俱乐部名）
    if not surface and prefix:
        surface, etype, basis = _classify_phrase(prefix, t)
        if surface:
            basis = "PREFIX_FALLBACK:" + basis

    # 6. 全标题兜底
    if not surface:
        surface, etype, basis = _classify_phrase(t, t)

    # ---- 正文校验：主体应在正文里反复出现 ----
    confidence = "MEDIUM"
    if surface and body:
        head = surface.split()[0]
        hits = len(re.findall(rf"\b{re.escape(head)}\b", body, re.I))
        confidence = "HIGH" if hits >= 3 else ("MEDIUM" if hits else "LOW")
    elif basis in ("PERSON_PREFIX", "APPOINTEE", "OWNER_PHRASE",
                   "PERSON_FULL_NAME", "TOPIC_OF_PHRASE"):
        confidence = "HIGH"

    surface = _clean_surface(surface)
    roles = _assign_roles(t, surface, etype)
    return {
        "title": t,
        "prefix": prefix,
        "subject_surface": surface,
        "subject_type": etype,
        "subject_role": ROLE_SUBJECT if surface else ROLE_UNKNOWN,
        "basis": basis,
        "confidence": confidence,
        "roles": roles,
    }


def _assign_roles(title, subject, subject_type):
    """给标题里出现的其他实体分配角色。

    金标只标注了"主角"，其余角色的划分是**规则产出**（不是人工标注），
    因此报告里对 PARTICIPANT / MENTIONED 只能给规则覆盖率，不给准确率。
    """
    out = []
    if not subject:
        return out
    seen = {_norm(subject)}
    out.append({"surface": subject, "type": subject_type,
                "role": ROLE_SUBJECT if subject_type != TYPE_UNKNOWN else ROLE_UNKNOWN,
                "basis": "PRIMARY"})

    try:
        persons = ev.person_names(title) or []
    except Exception:                            # noqa: BLE001
        persons = []
    for p in persons:
        key = _norm(p)
        if not key or key in seen:
            continue
        seen.add(key)
        role = ROLE_MENTIONED
        if re.search(rf"\b{re.escape(p)}\b\s+\w*(?:s|ed)\b", title, re.I):
            role = ROLE_PARTICIPANT
        out.append({"surface": p, "type": TYPE_PERSON, "role": role,
                    "basis": "PERSON_NAME"})

    for key in sorted(_club_keys(title)):
        if key in seen or _norm(key) == _norm(subject):
            continue
        seen.add(key)
        out.append({"surface": _club_surface(title, key), "type": TYPE_CLUB,
                    "role": ROLE_CLUB, "basis": "CLUB_KEY"})

    low = (title or "").lower()
    for comp in sorted(_COMPETITIONS, key=len, reverse=True):
        if comp in low and _norm(comp) not in seen:
            seen.add(_norm(comp))
            out.append({"surface": comp.title(), "type": TYPE_ORG,
                        "role": ROLE_ORG, "basis": "COMPETITION_NAME"})
    return out
