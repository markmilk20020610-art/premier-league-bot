"""主张（Claim）构造（FIO-PHASE-02 A 线配套）。

## 什么是 Claim

一条 Claim = 「某个主体 + 某个谓词 + 某个说法」。它是证据的最小承载单元：

    Claim: chelsea#APPOINTMENT = "切尔西解雇了主教练"
    ├── Evidence 1（bbc，SUPPORTS）
    ├── Evidence 2（reuters，SUPPORTS，与 1 同稿折叠后仍算 1 个独立源）
    └── Evidence 3（sky，CONTRADICTS，"俱乐部否认"）

## 为什么 claim_key 要由「主体 + 谓词」组成

如果按标题哈希建 Key，同一件事的两种措辞会成为两个 Claim，冲突永远配不上对；
如果只按主体建 Key，"切尔西解雇主帅" 和 "切尔西签下赞助商" 会被并成一条，
一条证据同时算作两件事的证据。

## 立场判定为什么不能看「情感」

新闻没有情感极性："deny reports X" 对 X 是反面，对 "俱乐部回应了" 是正面。
所以立场只按**谓词级否定**判定：同一 claim_key、谓词相同、一方带否定词
（deny / reject / dismiss / not ...），才判 CONTRADICTS。
"""

import re

import evidence as ev
import event_aggregate as ea

# 事件类型 → 谓词。只映射语义明确的；映射不出来的走关键词兜底。
TYPE_TO_PREDICATE = {
    "TRANSFER": "TRANSFER",
    "CONTRACT": "CONTRACT",
    "APPOINTMENT": "APPOINTMENT",
    "DISCIPLINE": "DISCIPLINE",
    "INJURY": "INJURY",
    "MATCH": "MATCH",
    "CLUB_OWNERSHIP": "OWNERSHIP",
}

# 关键词兜底：类型分类器给不出结论时用。顺序即优先级。
PREDICATE_KEYWORDS = (
    ("OFFICIATING", ("var", "referee", "officiating", "penalty should")),
    ("COMMERCIAL", ("sponsor", "partnership", "retail", "merchandis", "kit deal")),
    ("FINANCE", ("loss", "profit", "revenue", "valuation", "psr", "refinanc",
                 "squad cost", "financial")),
    ("GOVERNANCE", ("statement", "ticketing", "policy", "rules", "regulation",
                    "governance", "charges")),
)

# 谓词关键词的**强优先级**：这些词出现时，事件类型分类器的结论必须让位。
#
# 为什么需要它：`signs new contract` 会被 `primary_event_type` 判成 TRANSFER
# （"signs" 是转会词表里的词），于是「Rodri 与曼城续约」被建成
# 「Rodri 转会曼城」——一条语义错误但形式合法的关系。relation 一旦错了，
# 下游所有基于关系的推理全错，而且从数据结构上看不出问题。
STRONG_PREDICATE_KEYWORDS = (
    ("REPRESENT", ("to represent", "represents", "agent of", "hire agent",
                   "signs with agency")),
    ("REFEREEING", ("to referee", "referee appointment", "appointed to referee",
                    "match official")),
    ("CONTRACT", ("new contract", "contract extension", "signs new deal",
                  "new deal", "extends contract", "contract talks",
                  "signs a new", "agrees new contract")),
    ("INJURY", ("out for", "injury", "injured", "sidelined", "returns to training",
                "ruled out", "hamstring", "knee problem", "ankle problem",
                "acl", "surgery")),
    # DEPARTURE 放在元组末尾，位置不影响效果：`predicate_of` 对它是**单独
    # 先判**的（而且只看标题），不走这个循环的顺序。
    #
    # 为什么必须要它：事件类型分类器把「解雇」也归到 APPOINTMENT（聚类上没错，
    # 是同一件事的两个阶段），但**谓词方向**不能跟着继承 —— 否则
    # `CLAIM_TO_RELATION` 一查就把「离任」写成「现任主帅」，一条解雇新闻会
    # 生成一条同期生效的任职关系，形式上完全合法，看不出问题。
    ("DEPARTURE", ("steps down", "stepped down", "step down as",
                   "part company", "parts company", "parted company",
                   "sacked", "sack ", "sacks ", "sacking", "sackings",
                   "axed", "axe ", "dismissed", "dismiss ", "dismissal",
                   "resigns", "resigned", "resign ", "resignation",
                   "mutual consent", "relieved of duties", "leaves club",
                   "leaves the club", "leaves ", "quits", "quit ",
                   "departure", "departs", "left the club")),
)

_STOP_FOR_KEY = {
    "the", "a", "an", "of", "for", "in", "on", "at", "to", "and", "with",
    "after", "before", "new", "club", "clubs", "says", "say", "report", "reports",
}

# ==================== P13-13：主体键的噪声词表 ====================
#
# 为什么单独一张表而不是复用 `entities.NOT_PERSON`：
# 那个表控制的是**实体检出**（误收 → 凭空造出实体，代价是污染实体表）；
# 这张表控制的是**键的稳定性**（误收 → 同一件事分裂成两条 claim）。
# 两者代价不同，可接受的词也不同：比如 `fox` 是真实姓氏（不进这张表），
# 但 `netflix` 作为人名一定是错的（进这张表）。
#
# 触发路径（实测）：`_person_key()` 的「相邻两个大写词」兜底会把
# "How Mauricio Pochettino's…" 读成 `how-mauricio`，
# 把 "Swansea City CEO Tom Gorringe…" 读成 `ceo-tom`，
# 把 "Netflix, Fox and the $2bn bid…" 读成 `netflix-fox`。
# 于是同一件事的不同报道拿不到同一个 claim_key，聚簇永远凑不齐成员。
_KEY_NOISE = {
    # 页面/栏目构件（句首大写即被当成名字）
    "how", "why", "what", "when", "where", "who", "this", "that", "these",
    "those", "there", "here", "then", "than", "confidential", "exclusive",
    "revealed", "inside", "analysis", "opinion", "interview", "feature",
    "preview", "report", "reports", "watch", "live", "sport", "sports",
    "news", "latest", "breaking", "video", "podcast", "column", "verdict",
    "ratings", "player", "talking", "points", "things", "comment", "recap",
    # 职务/角色（不是名字，名字在它后面）
    "ceo", "boss", "chief", "chairman", "owner", "director", "manager",
    "coach", "head", "star", "ace", "striker", "defender", "keeper",
    "goalkeeper", "midfielder", "forward", "winger", "captain", "skipper",
    "referee", "agent", "signing", "target", "deal",
    # 赛事/组织词（会被当成复姓的两个词）
    "nations", "championship", "league", "cup", "trophy", "final", "semi",
    "derby", "euros", "olympics", "premier", "association", "federation",
    # 平台/品牌（作为人名必错）
    "netflix", "sky", "espn", "amazon", "apple", "google", "disney",
    "spotify", "youtube", "tiktok", "meta", "twitter", "instagram",
    # 更新/评论类栏目标题（"Major update on…" / "Latest on…"）
    "major", "minor", "update", "updates", "latest", "exclusive", "revealed",
    # 否定/限定词（"You're Not Nineteenth Forever"）
    "not", "no", "nor", "yes", "still", "just", "only", "also", "even",
    "both", "each", "every", "another", "other", "more", "most", "less",
    "least", "best", "worst", "top", "next", "last",
    # 地点/设施后缀（"Wall Street" / "St James' Park" 不是人名）
    "street", "road", "lane", "avenue", "park", "stadium", "ground",
    "arena", "centre", "center", "square", "bridge", "hill", "campus",
    # 方向词（"West Bromwich" 是队名）
    "west", "east", "north", "south", "upper", "lower", "great", "little",
    # 机构后缀（"Turkish Airlines" / "Clearlake Capital" 是公司）
    "airlines", "airways", "capital", "partners", "group", "holdings",
    "holding", "investment", "investments", "fund", "bank", "energy",
    "media", "telecom", "insurance", "sponsor", "sponsorship", "ltd", "plc",
    # 动词（标题里的动作词，永远不是姓）
    "sacked", "sack", "sacks", "axed", "axe", "axes", "dismissed",
    "resigns", "resigned", "quits", "quit", "signs", "sign", "signed",
    "scores", "scored", "wins", "won", "joins", "joined", "leaves", "left",
    "appointed", "appoints", "named", "confirms", "confirmed", "denies",
    "denied", "reveals", "revealed", "admits", "admitted", "says", "said",
    "slams", "slammed", "blasts", "hits", "fires", "fired", "warns",
    "warned", "eyes", "eyeing", "targets", "rules", "ruled", "faces",
    "forever", "never", "reveal", "explains", "explained", "insists",
}


# 数词/序数：`Nineteenth` 这类拼写数字在标题里到处都是，全表列举不现实。
_NUMBER_WORDS = re.compile(
    r"^(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|"
    r"thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|"
    r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
    r"eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|"
    r"seventeenth|eighteenth|nineteenth|twentieth|thirtieth|fortieth|fiftieth)$")


# 俱乐部后缀词：`X + city/united/...` 是队名，不是「名 + 姓」
_CLUB_SUFFIX = {
    "city", "united", "rovers", "town", "albion", "forest", "palace",
    "county", "athletic", "wanderers", "athletic", "fc", "afc",
}

# 国家/地区名：它们是队伍，不是人。`Nations Championship: Scotland name squad`
# 曾被建成 `p:scotland`——一个以国家为「球员」的主张键。
_COUNTRIES = {
    "england", "scotland", "wales", "ireland", "france", "spain", "italy",
    "germany", "brazil", "argentina", "portugal", "netherlands", "belgium",
    "croatia", "denmark", "sweden", "norway", "finland", "iceland", "japan",
    "korea", "china", "usa", "america", "europe", "africa", "asia",
    "australia", "morocco", "egypt", "senegal", "nigeria", "ghana",
    "switzerland", "austria", "poland", "turkey", "greece", "serbia",
    "ukraine", "russia", "mexico", "canada", "uruguay", "colombia", "chile",
    "peru", "ecuador", "qatar", "saudi", "emirates", "scandinavia",
}

_PLACE_CACHE = None

# 可信的俱乐部解析方式：别名表命中 / 上下文消歧。PERSON_NAMES 这类猜测不算。
_CLUB_TRUSTED = {"ALIAS_EXACT", "ALIAS_TABLE", "AMBIGUOUS_CONTEXT",
                 "AMBIGUOUS_FULLNAME"}


def _club_keys(title):
    """标题里的俱乐部主体键。

    两路取并集之外的顺序是有讲究的：先走 `event_aggregate._clubs`
    （既有口径，键形如 `manchesterunited`，历史库里的键都按它建），
    取不到再退到 `entities.detect`（别名表口径，能认出英冠球队与全名）。
    反过来会让所有既有 claim_key 换形，等于给历史数据判死刑。
    """
    keys = {str(k) for k in (ea._clubs(title or "") or ())}
    if keys:
        return sorted(keys)
    try:
        import entities as _ent
        for h in _ent.detect(title or ""):
            if (h.get("type") == "CLUB"
                    and h.get("method") in _CLUB_TRUSTED
                    and h.get("canonical")):
                keys.add(_norm(h["canonical"]))
    except Exception:                              # noqa: BLE001
        pass
    return sorted(keys)

# 人物是事件核心的谓词：只有这些谓词下「人物优先」才成立。
# DEPARTURE 必须在内：解雇/离任的主体就是那个人，不是俱乐部。
_PERSON_CENTRIC_PREDICATES = {
    "TRANSFER", "CONTRACT", "APPOINTMENT", "DEPARTURE", "DISCIPLINE",
    "INJURY", "REPRESENT", "REFEREEING", "OFFICIATING",
}


def _place_tokens():
    """城市 + 国家名集合（城市表复用俱乐部词典，不另立一份）。"""
    global _PLACE_CACHE
    if _PLACE_CACHE is None:
        toks = set(_COUNTRIES)
        try:
            import club_alias_dict as cad
            toks |= {str(t).lower() for t in (cad.CITY_TOKENS or ())}
        except Exception:                          # noqa: BLE001
            pass
        _PLACE_CACHE = toks
    return _PLACE_CACHE



def _name_token_key(tok):
    """把一个标题 token 变成可用于键的片段。

    所有格（`Pochettino's`）要归到 `pochettino`，否则同一名球员在
    「所有格标题」和「普通标题」下拿到两个键；而 `you're` 这类**非所有格**
    缩略词无法还原，返回空串让调用方跳过。
    """
    low = (tok or "").lower()
    if "'" in low or "\u2019" in low:
        low = re.sub(r"['\u2019]s?$", "", low)
        if "'" in low or "\u2019" in low:
            return ""
    return re.sub(r"[^a-z]", "", low)


def _is_junk_key_token(k):
    """这个片段能否作为「人名键」的一半。"""
    if not k or len(k) < 2:
        return True
    if k in _STOP_FOR_KEY or k in _KEY_NOISE or k in _CLUB_SUFFIX:
        return True
    if k in _place_tokens():
        return True
    if _NUMBER_WORDS.match(k):
        return True
    # 页面构件词（P13-03 维护的那张表）：published / getty / under / but …
    return k in getattr(ev, "NOT_PERSON", ())



def _norm(text):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (text or "").lower())


def predicate_of(title, desc=""):
    """谓词。强关键词 > 事件类型分类器 > 弱关键词。

    必须先看强关键词：`signs new contract` 会被事件分类器判成 TRANSFER，
    于是「续约」变成「转会」。谓词错一次，下游的关系、信号、草稿全错，
    而且形式上都合法，看不出来。
    """
    low = f"{title or ''} {desc or ''}".lower()
    # 方向词只看**标题**：摘要里常出现「他接替了被解雇的前任」这类背景句，
    # 把摘要一起扫会把一条任命新闻判成离任。标题是编辑写的动作陈述，
    # 摘要才是叙事。其余强关键词仍按标题+摘要扫（原有行为不动）。
    head = (title or "").lower()
    for name, keys in STRONG_PREDICATE_KEYWORDS:
        if name != "DEPARTURE":
            continue
        if any(k in head for k in keys):
            return name
    for name, keys in STRONG_PREDICATE_KEYWORDS:
        if name == "DEPARTURE":
            continue
        if any(k in low for k in keys):
            return name
    etype = ev.primary_event_type(title or "")
    if etype in TYPE_TO_PREDICATE:
        return TYPE_TO_PREDICATE[etype]
    for name, keys in PREDICATE_KEYWORDS:
        if any(k in low for k in keys):
            return name
    return "OTHER"


def _person_key(title, max_pos=None):
    """人名键：优先「相邻两个大写词」组成的全名，退回最长的单个人名词。

    为什么不用「最长的那个人名词」：`Alexander Isak` 会得到 `alexander`，
    而 `Alexander Isak` 与 `Isak` 两种写法就落到两个 key 上——
    更糟的是 `Alexander Arnold` 也会撞到 `alexander`。
    用全名（first-last）能把「不同球员同样有 Alexander」区分开。

    P13-13：全名候选必须**两个词都不是噪声词**。旧实现只挡俱乐部二元组
    （NON_PERSON_BIGRAMS），于是页面构件、职务词、平台名全都进了键：
    `how-mauricio` / `ceo-tom` / `netflix-fox`。实测 31 条人物键里 8 条被污染。

    `max_pos` 限制「只认标题前 N 个 token 里出现的人名」。它服务于
    「这段话的主角是谁」：`Newcastle Confidential: … stadium … Amar Dedic`
    里 Dedic 是顺带提到的球员，不是主体；而
    `Man United's appointment of Mauricio Pochettino` 里人名就在主语位。
    """
    tokens = re.findall(r"[A-Za-z][A-Za-z'\-]*", title or "")
    limit = len(tokens) if max_pos is None else min(len(tokens), int(max_pos) + 1)
    for i in range(min(len(tokens) - 1, limit)):
        a, b = tokens[i], tokens[i + 1]
        if not (ev._name_like(a) and ev._name_like(b)):
            continue
        ka, kb = _name_token_key(a), _name_token_key(b)
        if _is_junk_key_token(ka) or _is_junk_key_token(kb):
            continue
        if (ka, kb) in ev.NON_PERSON_BIGRAMS:
            continue
        return f"{ka}-{kb}"
    if max_pos is not None:
        return ""
    # 兜底：单个人名词。这里也要过噪声表，否则 `person_names` 里
    # 残留的 `his` / `this` 会变成 `p:his`。
    persons = [p for p in ev.person_names(title or "") if len(p) >= 4]
    persons = [p for p in persons
               if " " not in p.strip()
               and not _is_junk_key_token(_name_token_key(p))]
    persons.sort(key=len, reverse=True)
    return _name_token_key(persons[0]) if persons else ""


def subject_key(title, desc=""):
    """主体键。**人物优先**，其次俱乐部，其次事件主体，最后标题前两词。

    为什么人物优先：只按「俱乐部 + 谓词」建键会把
    「Bernardo Silva 与曼城续约」和「Rodri 与曼城续约」并成同一条主张
    （都是 manchestercity#CONTRACT），后写的那条覆盖前一条，
    其中一个球员的关系就此消失——而且库里看不出任何异常。
    这正是任务书 D4/G2 点名要防的「不同球员相似标题」错合。

    P13-13b：但「人物优先」只对**人物是事件核心**的谓词成立。
    `Newcastle Confidential: Major update on new £1.3bn stadium`
    的谓词是 OTHER（场馆/商业），主体是纽卡斯尔，不是文章里顺带提到的
    某个人名；旧实现一律人物优先，于是这条被建成 `p:amar-dedic`。
    现在：非人物核心谓词且标题里有俱乐部 → 用俱乐部做主体。

    代价（已登记为已知限制）：同一件事若一篇写名字、一篇写「head coach」，
    会落在两个 key 上，需要实体消解后再合并。宁可暂时分裂，
    也不能把两个球员并成一个——前者能靠人工合并修复，后者会生成假证据。

    最后那层兜底（`t:` 前缀）让「同一标题的重复稿」落到同一个 claim 上，
    它不是实体识别，只在完全认不出主体时启用。
    """
    clubs = _club_keys(title)
    # 主语位（前 9 个 token）里有人名 → 这是人物报道，人名优先。
    # 为什么用位置而不是谓词：谓词分类器会失手（一条球衣赞助被
    # "agree … deal" 判成 TRANSFER，一条场馆新闻被判成 OTHER），
    # 而「谁出现在标题开头」在新闻标题里是更稳的信号。
    # 为什么是 9 而不是 4：`Man United's appointment of Mauricio Pochettino`
    # 的人名在第 5 个 token，卡在 4 会把两个不同主帅并成 manutd#APPOINTMENT。
    if clubs and not _person_key(title, max_pos=8):
        return clubs[0]
    person = _person_key(title)
    if person:
        return "p:" + person
    if clubs:
        return clubs[0]
    subs = sorted(ev.event_subjects(title or ""))
    if subs:
        return subs[0]
    tokens = [t for t in re.findall(r"[a-z0-9]+", (title or "").lower())
              if t not in _STOP_FOR_KEY and len(t) > 2]
    if len(tokens) >= 2:
        return "t:" + "-".join(tokens[:2])
    return "t:" + (_norm(title)[:24] or "unknown")


def claim_key(title, desc=""):
    return f"{subject_key(title, desc)}#{predicate_of(title, desc)}"


def claim_type(title, desc=""):
    """主张性质：FACTUAL / REPORTED / SPECULATIVE。

    这是**说法本身的性质**，与「可信度」和「重要性」都不同：
    一条 SPECULATIVE 的主张也可以是重要的，一条 FACTUAL 的主张也可以是
    单一来源的。三者混用会让「重要性」偷偷变成「可信度」。
    """
    low = f"{title or ''} {desc or ''}".lower()
    if any(k in low for k in ("set to", "close in", "in principle", "eyeing",
                              "could", "may", "linked", "monitoring", "weighing",
                              "expected to", "target")):
        return "SPECULATIVE"
    if any(k in low for k in ("deny", "denies", "reportedly", "according to",
                              "reports", "claim", "suggest")):
        return "REPORTED"
    return "FACTUAL"


def is_negated(title):
    """谓词是否被否定。只看标题：摘要是转述，否定词常挂在别人的话上。"""
    return bool(ev._NEGATION_RE.search(title or ""))


def stance_for(title, existing_titles):
    """新主张相对已有主张的立场。

    返回 SUPPORTS / CONTRADICTS / NEUTRAL。
      · 有任一已有说法与自己否定性不同 → CONTRADICTS
      · 否定性相同 → SUPPORTS
      · 没有已有说法 → SUPPORTS（首条即自我支持，后续由 A 线 add_evidence 计数）
    """
    if not existing_titles:
        return "SUPPORTS"
    mine = is_negated(title)
    for other in existing_titles:
        if is_negated(other) != mine:
            return "CONTRADICTS"
    return "SUPPORTS"


def build(title, desc="", *, publisher="", domain=""):
    return {
        "claim_key": claim_key(title, desc),
        "claim_text": (title or "").strip(),
        "claim_type": claim_type(title, desc),
        "predicate": predicate_of(title, desc),
        "subject_key": subject_key(title, desc),
        "negated": is_negated(title),
        "publisher": publisher,
        "domain": domain,
    }
