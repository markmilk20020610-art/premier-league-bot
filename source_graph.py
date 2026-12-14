"""来源身份、Publisher 归属与传播链（FIO-PHASE-14 LINE B）。

## 这个模块要纠正的一件事

「3 个域名报道了同一件事」不等于「3 家独立媒体证实了这件事」。三个反例，
都是真实存在的形态：

  ① 同一份通稿被 bbc / mirror / standard 采用  → 1 个来源（Reuters）
  ② 同一篇稿被转载                              → 1 个来源（原发）
  ③ 同一集团的两个域名（sky.com / skysports.com）→ 1 个发布方

所以「独立来源数」的正确口径是 **发布方（org）去重后的数量**，
而不是域名数量，也不是"通过相似度阈值后剩下的组数"。

## 为什么要有身份核验状态

`standard.co.uk` 在 PHASE-13 里落成 `UNKNOWN_SOURCE`，因为它不在任何白名单里；
`sky.com` 同理（白名单里只有 `skysports.com`）。这不是"白名单不全"，
而是**从来没有一个地方记录"这个域名属于谁、凭什么这么判断"**。

本模块把这件事显式化：每个域名一条登记，必须给出
  · publisher（发布方名称）
  · org（集团/所有权主体，独立性按它去重）
  · verification_status（VERIFIED / UNVERIFIED）
  · verification_basis（凭什么认定）
  · verified_at（什么时候认定的）
  · registry_version（规则版本，便于回溯）

`VERIFIED` 才允许计入独立来源；`UNVERIFIED` 的域名保留，但**不计入**，
并在结果里带上原因与待核验状态 —— 而不是像以前那样静默降级成 `unknown`。

## 独立性判定的两条硬约束（任务书 LINE B-5/B-6）

  · 不允许仅凭域名数量计算独立来源数  → 走 org 去重 + 传播链折叠
  · 不允许仅凭文本相似度决定转载关系  → 转载必须同时满足"标题/正文高度相似"
    与"正文 n-gram 重合"或"短时间内 + 有通稿署名"两个以上信号
"""

import re

import evidence as ev

REGISTRY_VERSION = "p14-src-1"

# 核验状态
VERIFIED = "VERIFIED"
UNVERIFIED = "UNVERIFIED"

# 判定角色
ROLE_PUBLISHER = "PUBLISHER"
ROLE_WIRE = "WIRE"
ROLE_AGGREGATOR = "AGGREGATOR"
ROLE_OFFICIAL = "OFFICIAL"

# ==================== 发布方登记表 ====================
#
# 每条都必须能回答"凭什么"。`basis=AUTHORED_PUBLIC_MASTHEAD` 表示
# 依据是该媒体的公开版权页/集团归属（本批由人工登记，未经外部接口核验）；
# `basis=ENGINE_CLASSIFIED` 表示只沿用 evidence.classify_source 的既有分档，
# 没有额外做归属核验，因此**不授予 org 级独立性**。
PUBLISHERS = {
    # --- 英国公共广播 / 卫报系 ---
    "bbc.co.uk": dict(publisher="BBC", org="bbc", role=ROLE_PUBLISHER,
                      tier="TIER1", ownership="Public broadcaster (UK)",
                      status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),
    "theguardian.com": dict(publisher="The Guardian", org="gmg", role=ROLE_PUBLISHER,
                            tier="TIER1", ownership="Guardian Media Group",
                            status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),
    "observer.co.uk": dict(publisher="The Observer", org="gmg", role=ROLE_PUBLISHER,
                           tier="TIER1", ownership="Guardian Media Group",
                           status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),

    # --- Sky：两个域名同一集团。这是"域名数 ≠ 来源数"的真实样本 ---
    "skysports.com": dict(publisher="Sky Sports", org="sky-uk", role=ROLE_PUBLISHER,
                          tier="TIER1", ownership="Sky UK Ltd (Comcast)",
                          status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),
    "sky.com": dict(publisher="Sky News", org="sky-uk", role=ROLE_PUBLISHER,
                    tier="TIER1", ownership="Sky UK Ltd (Comcast)",
                    status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),

    # --- DMG Media ---
    "dailymail.com": dict(publisher="Daily Mail", org="dmg", role=ROLE_PUBLISHER,
                          tier="LOW_TRUST", ownership="DMG Media",
                          status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),
    "dailymail.co.uk": dict(publisher="Daily Mail", org="dmg", role=ROLE_PUBLISHER,
                            tier="LOW_TRUST", ownership="DMG Media",
                            status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),

    # --- Reach plc：mirror / express / star 同属一家 ---
    "mirror.co.uk": dict(publisher="Daily Mirror", org="reach", role=ROLE_PUBLISHER,
                         tier="LOW_TRUST", ownership="Reach plc",
                         status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),
    "express.co.uk": dict(publisher="Daily Express", org="reach", role=ROLE_PUBLISHER,
                          tier="LOW_TRUST", ownership="Reach plc",
                          status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),

    # --- Evening Standard：PHASE-13 里被判 UNKNOWN 的那一家 ---
    # 结论：它是正规伦敦日报（Evening Standard Ltd），不是"来源不明"。
    # 之前落 UNKNOWN 纯粹因为不在白名单里；补齐登记后它应计入独立来源，
    # 但**只在它确实是原发**时计入（转载照样折叠）。
    "standard.co.uk": dict(publisher="Evening Standard", org="esi-media",
                           role=ROLE_PUBLISHER, tier="TIER1",
                           ownership="Evening Standard Ltd",
                           status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),

    # --- 通讯社：通稿被采用多少次都只算 1 个来源 ---
    "reuters.com": dict(publisher="Reuters", org="reuters", role=ROLE_WIRE,
                        tier="TIER1", ownership="Thomson Reuters",
                        status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),
    "apnews.com": dict(publisher="Associated Press", org="ap", role=ROLE_WIRE,
                       tier="TIER1", ownership="AP",
                       status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),
    "pa.media": dict(publisher="PA Media", org="pa", role=ROLE_WIRE,
                     tier="TIER1", ownership="PA Media Group",
                     status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),

    # --- 官方 ---
    "premierleague.com": dict(publisher="Premier League", org="premier-league",
                              role=ROLE_OFFICIAL, tier="TIER1",
                              ownership="Premier League",
                              status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),
    "uefa.com": dict(publisher="UEFA", org="uefa", role=ROLE_OFFICIAL,
                     tier="TIER1", ownership="UEFA",
                     status=VERIFIED, basis="AUTHORED_PUBLIC_MASTHEAD"),

    # --- 聚合器：不是来源，只是线索入口 ---
    "news.google.com": dict(publisher="Google News", org="google-news",
                            role=ROLE_AGGREGATOR, tier="AGGREGATOR",
                            ownership="Google", status=VERIFIED,
                            basis="AUTHORED_PUBLIC_MASTHEAD"),
    "newsnow.co.uk": dict(publisher="NewsNow", org="newsnow",
                          role=ROLE_AGGREGATOR, tier="AGGREGATOR",
                          ownership="NewsNow", status=VERIFIED,
                          basis="AUTHORED_PUBLIC_MASTHEAD"),
}

# 通稿署名（正文/标题里出现即视为通稿）
_WIRE_CREDIT = re.compile(
    r"(?<![a-z])(reuters|press association|pa media|pa sport|"
    r"agence france-presse|afp|dpa|associated press)(?![a-z])", re.I)


def _base_domain(domain):
    """`www.dailymail.co.uk` → `dailymail.co.uk`；保留二级后缀形态。"""
    d = (domain or "").strip().lower()
    if not d:
        return ""
    d = d.split("/")[0]
    if d.startswith("www."):
        d = d[4:]
    return d


def publisher_of(domain):
    """查登记表。未登记返回 None（由调用方决定如何降级）。"""
    d = _base_domain(domain)
    if not d:
        return None
    if d in PUBLISHERS:
        return dict(PUBLISHERS[d], domain=d, registry_version=REGISTRY_VERSION)
    # 顶级域名归并：`sport.skysports.com` → `skysports.com`
    parts = d.split(".")
    for i in range(1, len(parts) - 1):
        cand = ".".join(parts[i:])
        if cand in PUBLISHERS:
            return dict(PUBLISHERS[cand], domain=d, registry_version=REGISTRY_VERSION)
    return None


def identity(domain):
    """来源身份。永远返回一个完整结构，不返回 None。

    未登记不等于"来源不明"，只等于"**我们没核验过**"。这两种语义必须分开：
    前者是事实判断，后者是本系统的能力边界。混用会让 UNKNOWN 变成垃圾桶。
    """
    pub = publisher_of(domain)
    d = _base_domain(domain)
    if pub:
        return {
            "domain": d,
            "known": True,
            "publisher": pub["publisher"],
            "org": pub["org"],
            "role": pub["role"],
            "tier": pub["tier"],
            "ownership": pub["ownership"],
            "verification_status": pub["status"],
            "verification_basis": pub["basis"],
            "registry_version": REGISTRY_VERSION,
            "usable_as_independent": (pub["status"] == VERIFIED
                                      and pub["role"] == ROLE_PUBLISHER),
            "reason": "",
        }
    cls = ev.classify_source(d) if d else "UNKNOWN"
    return {
        "domain": d,
        "known": False,
        "publisher": "",
        "org": "",
        "role": "UNKNOWN",
        "tier": cls if cls != "UNKNOWN" else "UNKNOWN",
        "ownership": "",
        "verification_status": UNVERIFIED,
        "verification_basis": "NOT_IN_REGISTRY",
        "registry_version": REGISTRY_VERSION,
        "usable_as_independent": False,
        # 保留"为什么没算"的原因，不静默变成 unknown
        "reason": ("域名未登记在发布方登记表中，无法确认 Publisher 归属；"
                   "不计入独立来源，待人工核验"),
    }


def _shingles(text, n=8):
    words = re.findall(r"[a-z0-9']+", (text or "").lower())
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def _wire_credit(record):
    """通稿署名：标题或正文里出现通讯社名。"""
    text = f"{record.get('title') or ''} {record.get('body') or ''}"
    m = _WIRE_CREDIT.search(text)
    return m.group(1).lower() if m else ""


def _similarity(a, b):
    """复用证据层既有相似度（标题为主、正文为辅、正文互斥可否决）。"""
    ra = {"title": a.get("title") or "", "desc": a.get("desc") or "",
          "desc_tokens": ev._tokens(a.get("desc") or "")}      # noqa: SLF001
    rb = {"title": b.get("title") or "", "desc": b.get("desc") or "",
          "desc_tokens": ev._tokens(b.get("desc") or "")}      # noqa: SLF001
    return ev._report_similarity(ra, rb)                       # noqa: SLF001


def propagation_decision(a, b):
    """两条报道之间的传播关系。返回 (kind, reasons)。

    kind ∈ ORIGINAL（互不隶属的两篇原创）/ REPRINT（转载）/ WIRE（同通稿）/
           SAME_PUBLISHER（同一发布方）

    ## 为什么不能只看相似度

    相似度 ≥0.80 只能说明"文本像"。文本像有三种成因：转载、通稿、洗稿；
    还有一种是**同一件事被两家各自写了一遍**（标题撞车、正文不同，PHASE-13
    黄金集 G7 就是这个形态，旧公式给 1.000，把两个来源压成一个）。

    所以这里要求**两个以上独立信号**才判转载：
      · 标题/正文综合相似度 ≥ 0.80
      · 且（正文 8-gram 重合 ≥3 段）**或**（发布时间差 ≤6 小时 且 有通稿署名）
    """
    ia, ib = identity(a.get("domain")), identity(b.get("domain"))
    reasons = []

    # 同一发布方（同 org）：无论是多栏目还是多域名，都只算 1 个来源
    if ia["org"] and ia["org"] == ib["org"]:
        return "SAME_PUBLISHER", [
            f"同一发布方 org={ia['org']}（{ia['domain']} / {ib['domain']}）"]

    wa, wb = _wire_credit(a), _wire_credit(b)
    if wa and wa == wb:
        return "WIRE", [f"同一通稿署名 {wa!r}"]

    sim = _similarity(a, b)
    ha, hb = _shingles(a.get("body") or ""), _shingles(b.get("body") or "")
    shared = len(ha & hb)
    reasons.append(f"综合相似度 {sim:.3f}")
    if ha and hb:
        reasons.append(f"正文 8-gram 重合 {shared} 段")

    # ---- 正文逐字重合：最高优先级的转载证据，且与标题无关 ----
    # 改标题洗稿是常见操作（"Leicester end BC Game deal" vs
    # "Leicester City split with sponsor"），标题相似度可能远低于阈值，
    # 但段落一字不差这件事本身已经是决定性证据。
    if shared >= 3:
        reasons.append("正文大段逐字重合，判为转载（与标题是否改写无关）")
        return "REPRINT", reasons

    # ---- 双方都有正文、却一段都不重合：这是比标题更硬的反证 ----
    # 标题撞车而正文各写各的，恰恰是"两家各自报道同一件事"的典型形态
    # （同一场比赛、同一份声明，标题必然接近）。
    # PHASE-15 fixture 实测：三条标题 "Spark 0/1/2" 相似度 0.97、正文互不
    # 重合、同一时刻发布，被判成 3 条 REPRINT 折成 1 个来源 —— 那是拿
    # 标题去否定正文，方向反了。
    if ha and hb and shared == 0:
        reasons.append("双方都有正文但无任何 8-gram 重合 —— 正文优先于标题，"
                       "判为各自原创")
        return "ORIGINAL", reasons

    ta, tb = _ts(a.get("published_at")), _ts(b.get("published_at"))

    if sim < ev.REPRINT_THRESHOLD:
        reasons.append(f"相似度低于转载阈值 {ev.REPRINT_THRESHOLD}，判为各自原创")
        return "ORIGINAL", reasons

    # 时间差 + 通稿署名：第二个信号
    if wa or wb:
        reasons.append(f"带通稿署名（{wa or wb}），判为通稿转载")
        return "WIRE", reasons

    # 没有正文可比时，**不能**仅凭标题相似度判转载。
    # 两个记者就同一件事写出相似标题是常态（"Leicester split with sponsor"），
    # 把它判成转载等于凭空消灭一个来源 —— 这是 PHASE-13 G7 反例的同类风险。
    # 此时只登记"疑似转载"，不折叠，等正文可用再判。
    if not ha or not hb:
        if sim >= 0.95 and ta is not None and tb is not None and abs(ta - tb) <= 6 * 3600:
            reasons.append("标题近乎一致且 6 小时内先后发布，但缺正文比对；"
                           "登记为疑似转载（SUSPECTED_REPRINT），不折叠计数")
            return "SUSPECTED_REPRINT", reasons
        reasons.append("缺正文比对，无法确认转载；保留为两条独立报道")
        return "ORIGINAL", reasons

    if ta is not None and tb is not None and abs(ta - tb) <= 6 * 3600:
        reasons.append("相似度高且 6 小时内先后发布，判为转载")
        return "REPRINT", reasons

    reasons.append("相似度高但缺少第二个信号（正文重合/通稿署名/时间邻近），"
                   "不足以判转载——保留为两条独立报道")
    return "ORIGINAL", reasons


def _ts(value):
    if not value:
        return None
    s = str(value)
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?", s)
    if not m:
        return None
    import calendar
    y, mo, d, hh, mm = (int(x) for x in m.group(1, 2, 3, 4, 5))
    ss = int(m.group(6) or 0)
    try:
        return calendar.timegm((y, mo, d, hh, mm, ss, 0, 0, 0))
    except (ValueError, OverflowError):
        return None


def independence_units(records):
    """把一批报道折成「独立来源单元」。

    records: [{"domain","title","desc","body","published_at","url"}]

    返回 {"units": [...], "excluded": [...], "unknown": [...], "count": n}

    规则顺序：
      1. 聚合器剔除（它不是来源）
      2. 传播链折叠（同 org / 同通稿 / 转载）
      3. 每条链取最早的一条作 origin
      4. 计数只数 origin 的 org，且该 org 必须 VERIFIED
    """
    items = [r for r in records
             if identity(r.get("domain"))["role"] != ROLE_AGGREGATOR]
    # 传播链的 origin 必须是**最早发布**的那条，否则"谁转谁"会取决于入参顺序。
    items.sort(key=lambda r: (_ts(r.get("published_at")) or 9e18,
                              str(r.get("domain") or "")))
    excluded_agg = [r for r in records
                    if identity(r.get("domain"))["role"] == ROLE_AGGREGATOR]

    chains = []          # [{"origin": r, "members": [r], "kinds": set(), "reasons": []}]
    for r in items:
        placed = False
        for ch in chains:
            kind, why = propagation_decision(ch["origin"], r)
            if kind in ("REPRINT", "WIRE", "SAME_PUBLISHER"):
                ch["members"].append(r)
                ch["kinds"].add(kind)
                ch["reasons"].append({"with": r.get("domain"), "kind": kind,
                                      "reasons": why})
                placed = True
                break
            if kind == "SUSPECTED_REPRINT":
                # 记下疑点，但不折叠：不确定时不得强行归类。
                ch["reasons"].append({"with": r.get("domain"),
                                      "kind": kind, "reasons": why})
        if not placed:
            chains.append({"origin": r, "members": [r], "kinds": set(),
                           "reasons": []})

    units, unknown = [], []
    for ch in chains:
        o = ch["origin"]
        ident = identity(o.get("domain"))
        unit = {
            "org": ident["org"],
            "publisher": ident["publisher"],
            "origin_domain": ident["domain"],
            "domains": sorted({identity(m.get("domain"))["domain"]
                               for m in ch["members"]}),
            "member_count": len(ch["members"]),
            "kinds": sorted(ch["kinds"]),
            "traced_to_wire": "WIRE" in ch["kinds"],
            "independent": bool(ident["usable_as_independent"]),
            "reasons": ch["reasons"][:6],
        }
        if unit["independent"]:
            units.append(unit)
        else:
            unit["excluded_reason"] = ident["reason"] or "发布方未通过身份核验"
            unknown.append(unit)

    return {
        "count": len(units),
        "units": units,
        "unknown": unknown,
        "excluded_aggregators": sorted({identity(r.get("domain"))["domain"]
                                        for r in excluded_agg}),
        "chains": len(chains),
        "registry_version": REGISTRY_VERSION,
    }


def tier_of(domain):
    """给 sources.credibility_tier 用的权威度（修复 DEF-03：算了但没存）。"""
    ident = identity(domain)
    return ident["tier"] or "UNKNOWN"
