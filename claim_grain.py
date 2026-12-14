"""Claim 事实粒度（FIO-PHASE-14 LINE A）。

## 这个模块解决的是什么

`claims.claim_key = 主体 + 谓词` 是一个**二元组**。它回答"谁 + 哪类事"，
不回答"哪一件具体的事"。于是：

    mancity#DISCIPLINE
      ├── bbc  2026-10-13  「指控期内签的球员有哪些？」
      └── mirror 2026-11-18  「赞助商施压，英超发出警告」
    两条相隔 5 周、讲两件不同的事，被并成一条 claim，然后被算成"2 个来源"。

这不是聚簇代码的错，是**事实边界**没有单独建模。本模块补上这一层：

    主体相同 (subject_key)  ⊃  主题相同 (predicate)  ⊃  事件相同 (event_id)
                                                      ⊃  事实相同 (fact_id)

只有 `fact_id` 相同的证据，才能构成一条主张的"多来源支持"。
`event_id` 相同的证据可以构成事件的"多来源支持"——那是更粗的一层，
由 `event_support.py` 单独计算，两者不能互相顶替。

## 为什么不动 claim_key

`claim_key` 上有唯一索引 `ux_claims_key`，改它等于改主键语义：历史 claim_id
会全部失效，Evidence / Relationship / Event 的引用会集体悬空。所以本模块
**只在证据层加一个派生维度**（写进 `evidence.payload.fact_id`），
claim_id / evidence_id / 引用关系一律原样保留。

## 判定的可解释性

`same_fact()` 返回 (裁决, 理由列表)。理由是可读的中文句子 + 具体数值，
不是布尔值。任何一条"这两条为什么被拆开"都能被第三方按理由复算。
不确定时返回 `UNDECIDED` —— 拆开而不是合并（宁可分裂，不能造假证据）。
"""

import hashlib
import re

import evidence as ev

# ==================== 事件阶段 ====================
# 同一件事的不同阶段必须是**不同的事实**：
# 「卡里克被解雇」和「卡里克获得再就业机会」是两个事实主张，
# 用同一条 claim 承载会让后写的那篇覆盖前一篇的 claim_text。
STAGE_TERMINATION = "TERMINATION"
STAGE_ARRIVAL = "ARRIVAL"
STAGE_ONGOING = "ONGOING"

_STAGE_WORDS = (
    (STAGE_TERMINATION, (
        "sacked", "sack", "sacks", "sacking", "axed", "axe", "dismissed",
        "dismissal", "resigns", "resigned", "resignation", "departs",
        "departure", "leaves", "left the club", "part company",
        "parts company", "parted company", "split with", "splits with",
        "mutual consent", "relieved of duties", "quits", "exit",
    )),
    (STAGE_ARRIVAL, (
        "appointed", "appoints", "appoint", "unveiled", "named as",
        "joins", "joined", "signs for", "signs", "signing", "returns to",
        "return to", "chance of immediate return", "agrees move",
        "agrees deal", "new head coach", "new manager", "confirm appointment",
        "confirms appointment", "announce appointment",
    )),
    (STAGE_ONGOING, (
        "ban", "banned", "appeal", "charge", "charged", "hearing",
        "investigation", "talks", "bid", "offer", "interest", "warning",
        "verdict", "trial", "case", "injury", "injured", "surgery",
    )),
)

# 阶段冲突只在这两组之间成立：终止 vs 到任。
# 「禁赛」和「上诉」同属 ONGOING，不构成冲突（同一件事的两个动作）。
_CONFLICTING_STAGES = ((STAGE_TERMINATION, STAGE_ARRIVAL),)

# ==================== 时间窗 ====================
# 同一条事实的多篇报道，发布时间不会隔得太远。超过窗口就不是"同一批报道"，
# 而是同一主题下的两次独立事件——这正是 mancity#DISCIPLINE 的形态（相隔 36 天）。
WINDOW_DAYS_DEFAULT = 14
WINDOW_DAYS_BY_PREDICATE = {
    "DEPARTURE": 14,
    "APPOINTMENT": 14,
    "TRANSFER": 14,
    "CONTRACT": 14,
    "INJURY": 7,
    "DISCIPLINE": 14,
    "MATCH": 3,
    "COMMERCIAL": 21,
    "FINANCE": 21,
    "GOVERNANCE": 21,
    "OTHER": 14,
}

# ==================== 内容词 ====================
# 这些词在"同一件事"的两篇稿子里几乎必然出现，因此不能作为区分事实的证据。
_TOPIC_NOISE = {
    "club", "clubs", "united", "city", "fc", "boss", "coach", "manager",
    "star", "player", "players", "team", "side", "squad", "season", "game",
    "games", "match", "news", "report", "reports", "latest", "update",
    "exclusive", "confidential", "says", "said", "will", "would", "could",
    "after", "before", "over", "into", "from", "with", "that", "this",
    "their", "there", "have", "has", "been", "being", "about", "what",
    "when", "who", "why", "how", "now", "new", "one", "two", "three",
    "four", "five", "six", "seven", "eight", "nine", "ten",
    # 代词/助动词：两篇无关稿子里都会出现，不携带事实信息
    "his", "her", "him", "she", "they", "them", "you", "your", "its",
    "was", "were", "are", "did", "does", "had", "not", "but", "all",
    "out", "get", "got", "may", "can", "also", "more", "than", "then",
    # 标题里的通用动作/结构词：几乎任何两条同主体新闻都会共享，不区分事实
    "announce", "announces", "announced", "decision", "major", "latest",
    "confidential", "update", "official", "breaking", "revealed", "report",
    "manchester", "london", "england", "premier",
}

# RSS 摘要里的模板句：`Published: 17:00 EST, 17 November 2026 | Updated: …`
# 这些词在**任何两篇** dailymail 稿子里都完全相同。第一版没有剥离它们，
# 于是「波切蒂诺一月预算」和「波切蒂诺训练法」因为共享
# {published, updated, est, november, man, but} 被并成同一事实——
# 六条"共享内容词"里有五条是页面模板。这类噪声必须在校验前去掉，
# 否则"内容词重合"这个判据会被模板句整体污染。
_BOILERPLATE = re.compile(
    r"(published\s*:.*$)|(updated\s*:.*$)|(read more.*$)|(share\s*$)|"
    r"(comments?\s*$)|(advertisement)|(getty images)|(photograph:)",
    re.I | re.M)

_BOILERPLATE_WORDS = {
    "published", "updated", "est", "gmt", "bst", "pst", "cet", "utc",
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
    "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday", "read", "share", "comments", "advertisement",
    "getty", "images", "photograph", "subscribe", "newsletter", "sign",
}


def _clean(text):
    """剥掉 RSS 摘要里的模板句与栏目构件。"""
    if not text:
        return ""
    return _BOILERPLATE.sub(" ", text)

_NUM_WORD = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "twenty": "20", "thirty": "30",
}


def _club_word_tokens():
    """俱乐部名本身的词（manchester / united / rovers …）。

    它们不是"内容词"：同一个俱乐部的两条不同新闻必然共享它们。
    直接减掉，才能让"标题同句式、事实不同"的两条稿子分开。
    """
    try:
        return {str(t).lower() for t in (ev.CLUB_TOKENS or ())}
    except Exception:                            # noqa: BLE001
        return set()


_SHORT_NOISE = {"up", "on", "of", "in", "at", "to", "is", "it", "as", "by",
                "or", "an", "be", "do", "we", "us", "my", "no", "so", "if",
                "he", "me", "id", "tv", "uk", "us"}


def _tokens(text):
    raw = _clean(text).lower()
    # 两字母词不能一律丢掉：`BC Game` 的 BC 是这条新闻的**唯一专有特征**，
    # 丢掉它之后"Leicester 分手 BC Game"和"Leicester 分手赞助商"就无法
    # 判成同一事实（实测三家独立报道因此被拆成 2 组）。
    toks = re.findall(r"[a-z][a-z'\-]{1,}", raw)
    out = set()
    for t in toks:
        t = t.strip("'-")
        t = re.sub(r"['\u2019]s$", "", t)
        if len(t) < 2 or t in _SHORT_NOISE:
            continue
        if t in ev._STOPWORDS or t in _TOPIC_NOISE:  # noqa: SLF001
            continue
        if t in _BOILERPLATE_WORDS or t in _club_word_tokens():
            continue
        out.add(t)
    # 中文标题：退化为双字滑窗，避免整条新闻因为语言不同而无法比较
    if not out:
        zh = re.sub(r"[^\u4e00-\u9fff]", "", raw)
        out = {zh[i:i + 2] for i in range(max(0, len(zh) - 1))}
    return out


def _subject_tokens(subject_key):
    """主体自身的词。它们出现在每条同主体报道里，不能用来区分事实。"""
    if not subject_key:
        return set()
    body = subject_key
    if body.startswith("p:") or body.startswith("t:"):
        body = body[2:]
    toks = {t for t in re.split(r"[-_\s]+", body.lower()) if len(t) >= 3}
    # 俱乐部键是连写的（`manchestercity`），补一层「按已知队名后缀切分」
    if len(toks) == 1 and len(body) > 8:
        toks.add(body.lower())
    return toks


def _numbers(text):
    """标题里的数量事实（金额、年限、名次、比分）。

    数字是**最硬的事实区分器**：`THREE positions` 与 `FIVE departures`
    是两条不同的事实，哪怕主体和谓词完全一样。
    """
    low = (text or "").lower()
    found = set()
    for m in re.finditer(r"\b(\d+(?:\.\d+)?)\s*(m|million|bn|billion|k|%|year|years|yr|yrs)?\b", low):
        num = m.group(1)
        unit = (m.group(2) or "").rstrip("s")
        if num in ("1", "2") and not unit:
            continue
        found.add(f"{num}{unit}")
    for w, d in _NUM_WORD.items():
        if re.search(rf"\b{w}\b", low):
            found.add(d)
    return found


def stage_of(text):
    """这条标题落在事件的哪个阶段。返回集合（一句话可能同时含两个阶段）。"""
    low = (text or "").lower()
    out = set()
    for name, words in _STAGE_WORDS:
        if any(w in low for w in words):
            out.add(name)
    return out


def signature(title, desc="", *, subject_key="", predicate="", published_at="",
              domain="", wire="", body=""):
    """一条证据的事实签名。纯函数，不读库。

    `core` 是去掉主体词、主题噪声词之后剩下的内容词——它们才是
    "这篇稿子在讲什么"的载体。
    """
    text = f"{title or ''} {_clean(desc)}"
    core = _tokens(text) - _subject_tokens(subject_key)
    return {
        "title": (title or "").strip(),
        "desc": (desc or "")[:400],
        "subject_key": subject_key or "",
        "predicate": predicate or "",
        "published_at": published_at or "",
        "domain": domain or "",
        "wire": wire or "",
        "stage": stage_of(title),
        "numbers": _numbers(title),
        "core": core,
        "body": body or "",
        "tokens": _tokens(title),
    }


def _parse_ts(value):
    """ISO 时间 → epoch 秒。解析不了返回 None（不猜）。"""
    if not value:
        return None
    s = str(value).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?", s)
    if not m:
        m2 = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
        if not m2:
            return None
        y, mo, d = (int(x) for x in m2.groups())
        return _days_from_civil(y, mo, d) * 86400
    y, mo, d, hh, mm = (int(x) for x in m.group(1, 2, 3, 4, 5))
    ss = int(m.group(6) or 0)
    return _days_from_civil(y, mo, d) * 86400 + hh * 3600 + mm * 60 + ss


def _days_from_civil(y, m, d):
    """Howard Hinnant 的 days_from_civil：不依赖系统时区，纯算术。"""
    y -= m <= 2
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _window_days(predicate):
    return WINDOW_DAYS_BY_PREDICATE.get(predicate or "", WINDOW_DAYS_DEFAULT)


def _shingles(text, n=8):
    """正文词序列的 n-gram 指纹（用于"同一篇稿"的独立佐证）。"""
    words = re.findall(r"[a-z0-9']+", (text or "").lower())
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def same_fact(a, b):
    """两条证据是不是**同一个事实主张**。

    返回 (verdict, reasons)：
      SAME       同一事实，可以合并计数
      DIFFERENT  不同事实，必须拆开
      UNDECIDED  证据不足；调用方按"拆开"处理（不得为凑多源而合并）

    判定顺序是刻意的：先排"硬冲突"（数字/阶段/时间），再看"软重合"（内容词）。
    反过来会让内容词的偶然重合掩盖掉硬冲突。
    """
    reasons = []

    # 0. 同一 URL / 同一通稿 → 同一事实，不需要再看文本
    if a.get("canonical") and a.get("canonical") == b.get("canonical"):
        return "SAME", ["同一 URL"]
    wa, wb = a.get("wire") or "", b.get("wire") or ""
    if wa and wb and wa == wb:
        return "SAME", [f"同一通讯社通稿（{wa}），按定义是同一事实"]

    # 1. 数字冲突：最硬的反证
    na, nb = a.get("numbers") or set(), b.get("numbers") or set()
    if na and nb and not (na & nb):
        reasons.append(f"数量事实冲突（{sorted(na)} vs {sorted(nb)}）")
        return "DIFFERENT", reasons

    # 2. 阶段冲突：终止 vs 到任
    sa, sb = a.get("stage") or set(), b.get("stage") or set()
    for x, y in _CONFLICTING_STAGES:
        if (x in sa and y in sb) or (y in sa and x in sb):
            reasons.append(f"事件阶段冲突（{sorted(sa)} vs {sorted(sb)}）")
            return "DIFFERENT", reasons

    # 3. 时间窗
    ta, tb = _parse_ts(a.get("published_at")), _parse_ts(b.get("published_at"))
    window = _window_days(a.get("predicate") or b.get("predicate"))
    if ta is not None and tb is not None:
        gap_days = abs(ta - tb) / 86400.0
        if gap_days > window:
            reasons.append(
                f"发布时间相隔 {gap_days:.1f} 天，超过 {a.get('predicate') or b.get('predicate')}"
                f" 的时间窗 {window} 天——同一批报道不会隔这么久")
            return "DIFFERENT", reasons
    else:
        reasons.append("缺少可解析的发布时间，时间窗未生效")

    # 4. 正文级"同一篇稿"：标题可能被改写，但段落不会
    ha, hb = a.get("shingles") or set(), b.get("shingles") or set()
    if ha and hb:
        inter = len(ha & hb)
        if inter >= 3:
            reasons.append(f"正文 {inter} 个 8-gram 完全重合，判定为同一篇稿")
            return "SAME", reasons

    # 5. 内容词重合
    ca, cb = a.get("core") or set(), b.get("core") or set()
    shared = ca & cb
    if len(shared) >= 2:
        reasons.append(f"共享 {len(shared)} 个内容词：{sorted(shared)[:6]}")
        return "SAME", reasons
    if len(shared) == 1:
        only = next(iter(shared))
        # 单个内容词重合不足以证明同一事实，除非这个词本身是强区分特征
        # （专有名词、机构名、金额）。这里用长度与是否出现在双方标题开头判断。
        if len(only) >= 6 and (a.get("title") or "").lower().find(only) <= 40 \
                and (b.get("title") or "").lower().find(only) <= 40:
            reasons.append(f"仅共享强特征词 {only!r}，判为同一事实（弱证据）")
            return "SAME", reasons
        reasons.append(f"仅共享 1 个通用内容词 {only!r}，不足以判定同一事实")
        return "UNDECIDED", reasons
    reasons.append("无共享内容词，两篇稿子在讲不同的对象/动作")
    return "DIFFERENT", reasons


def _fact_id(sig):
    """事实 ID：由**锚点证据**的签名派生，稳定可复算。

    只取稳定的判别成分（主体、谓词、阶段、数字、内容词的有序前 5 个），
    不含时间与域名——同一事实的多篇报道必须得到同一个 ID，
    而它们的发布时间和域名本来就不同。
    """
    core = sorted(sig.get("core") or [])[:5]
    stage = sorted(sig.get("stage") or [])
    nums = sorted(sig.get("numbers") or [])
    raw = "|".join([sig.get("subject_key") or "", sig.get("predicate") or "",
                    ",".join(stage), ",".join(nums), ",".join(core)])
    return "fct_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def partition(items):
    """把一条 claim 下的证据拆成若干「事实组」。

    入参 items 是 `signature()` 的产出列表，顺序必须**确定**：
    调用方按 (published_at, evidence_id) 排序后再传进来。
    排序决定锚点，锚点决定 fact_id —— 输入集合相同就必然得到相同输出，
    这是幂等性的全部来源。

    返回 [{"fact_id", "anchor", "members": [...], "reasons": [...]}]。
    """
    # 锚点必须由**内容**决定，不能由调用方的入参顺序决定。
    # 排序键 (发布时间, evidence_id)：与写库顺序无关，重复运行结果一致。
    items = sorted(items, key=lambda x: (str(x.get("published_at") or ""),
                                         str(x.get("evidence_id") or "")))
    groups = []
    for it in items:
        placed = False
        for g in groups:
            # 与组内**任一**成员相同即入组：三篇报道里第一篇和第二篇措辞
            # 不同是常态，若只跟锚点比，第三篇会因为没有anchor的用词而掉落。
            verdict, why = "DIFFERENT", []
            for member in g["members"]:
                v, w = same_fact(member, it)
                if v == "SAME":
                    verdict, why = v, w
                    break
            if verdict == "SAME":
                g["members"].append(it)
                g["decisions"].append({"evidence_id": it.get("evidence_id"),
                                       "verdict": verdict, "reasons": why})
                placed = True
                break
        if placed:
            continue
        fid = _fact_id(it)
        # 极小概率：两条互不相同的事实恰好撞到同一个 ID。加后缀而不是覆盖。
        if any(g["fact_id"] == fid for g in groups):
            fid = fid + "-" + str(len(groups))
        groups.append({"fact_id": fid, "anchor": it, "members": [it],
                       "decisions": [{"evidence_id": it.get("evidence_id"),
                                      "verdict": "ANCHOR",
                                      "reasons": ["作为本组锚点"]}]})
    return groups


def fact_summary(groups):
    """事实组的可读摘要（写进报告与 events.payload）。"""
    out = []
    for g in groups:
        a = g["anchor"]
        out.append({
            "fact_id": g["fact_id"],
            "size": len(g["members"]),
            "stage": sorted(a.get("stage") or []),
            "numbers": sorted(a.get("numbers") or []),
            "anchor_title": (a.get("title") or "")[:160],
            "anchor_domain": a.get("domain") or "",
            "anchor_published_at": a.get("published_at") or "",
            "members": [m.get("evidence_id") for m in g["members"]],
        })
    return out
