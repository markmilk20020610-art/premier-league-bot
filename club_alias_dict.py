"""俱乐部别名数据（FIO-PHASE-12 P2）。

## 为什么单独成文件，而不是继续往 `SEED_ENTITIES` 里加

`SEED_ENTITIES` 是**判据**：短小、稳定、可复现，改动要走评审。俱乐部别名是
**数据**：会随赛季升降级、冠名、更名持续变化。两者放一起，结果是每次
补一个别名都要动判据文件，评审噪音掩盖了真正的判据变化。

## 数据边界（必须写清楚，否则会被当成百科全书写）

只收**英超及常出现在英超报道里**的俱乐部，以及它们在新闻标题里真实出现过的
写法。不收：低级别联赛全量、青年队、女足队、已解散球队。理由很简单 ——
别名表越大，误匹配面越大，而收益只体现在永远不会出现的报道上。

## 六类写法

    official    正式名称（与实体 canonical_name 一致）
    short       常用简称（"Spurs" / "Villa"）
    historical  历史名称（"Newton Heath" / "Wanderers"）
    commercial  商业冠名（"Emirates Stadium" 是球场，不收；收的是队名冠名）
    abbr        缩写（"MUFC" / "BHAFC"）
    intl        多语言写法（"曼城" / "マンチェスター・シティ"）
    misspell    常见错拼（"Tottenham Hotspurs" / "Manchester United FC"）

## 关于 `commercial` 的说明（避免误用）

英超俱乐部没有真正意义上的「商业队名」，但报道里确实会用**冠名球场**
指代俱乐部（"Vitality Stadium" = 伯恩茅斯，"King Power" = 莱斯特）。
这类写法收进 `commercial`，并在解析时与 `VENUE` 实体区分：只有在别名
全局唯一、且不与已有 `VENUE` 别名冲突时才登记，否则宁可不收 ——
把球场当成俱乐部，比少认一个名字糟糕得多。

## 两条硬规则
1. **每个别名必须指向唯一目标**。做不到唯一时，不许进 `CLUB_ALIASES`，
   要进 `CLUB_AMBIGUOUS` 并给出消歧词 —— 只凭字符串相似度合并是 T3 事故形态。
2. **通用词一律进歧义表**。"united" / "city" / "rovers" 在标题里满天飞，
   直接映射到某一家等于每篇提到 "the city" 的稿子都挂上曼城。
"""

# canonical -> 六类别名
CLUB_ALIASES = {
    "Arsenal": {
        "short": ["the Gunners", "Gunners"],
        "historical": ["Woolwich Arsenal"],
        "commercial": [],
        "abbr": ["AFC", "Arsenal FC"],
        "intl": ["阿森纳", "アーセナル"],
        "misspell": ["Arsnal", "Arsena"],
    },
    "Aston Villa": {
        "short": ["Villa", "the Villans"],
        "historical": ["Aston Villa FC"],
        "commercial": [],
        "abbr": ["AVFC"],
        "intl": ["阿斯顿维拉", "アストン・ヴィラ"],
        "misspell": ["Aston Villla"],
    },
    "Bournemouth": {
        "short": ["the Cherries"],
        "historical": ["AFC Bournemouth", "Bournemouth & Boscombe Athletic"],
        "commercial": ["Vitality Stadium"],
        "abbr": ["AFCB"],
        "intl": ["伯恩茅斯"],
        "misspell": ["Bournmouth", "Bournemonth"],
    },
    "Brentford": {
        "short": ["the Bees"],
        "historical": [],
        "commercial": ["Gtech Community Stadium"],
        "abbr": [],
        "intl": ["布伦特福德"],
        "misspell": ["Brentfort", "Brenford"],
    },
    "Brighton": {
        "short": ["Brighton & Hove Albion", "the Seagulls", "Albion"],
        "historical": [],
        "commercial": [],
        "abbr": ["BHAFC", "BHA"],
        "intl": ["布莱顿"],
        "misspell": ["Brightton", "Brighten"],
    },
    "Chelsea": {
        "short": ["the Blues"],
        "historical": [],
        "commercial": [],
        "abbr": ["CFC", "Chelsea FC"],
        "intl": ["切尔西", "チェルシー"],
        "misspell": ["Chelse", "Chelsa"],
    },
    "Crystal Palace": {
        "short": ["Palace", "the Eagles"],
        "historical": [],
        "commercial": [],
        "abbr": ["CPFC"],
        "intl": ["水晶宫"],
        "misspell": ["Crystal Palce"],
    },
    "Everton": {
        "short": ["the Toffees"],
        "historical": ["Everton FC"],
        "commercial": [],
        "abbr": ["EFC"],
        "intl": ["埃弗顿"],
        "misspell": ["Everten", "Eveton"],
    },
    "Fulham": {
        "short": ["the Cottagers"],
        "historical": ["Fulham FC"],
        "commercial": [],
        "abbr": ["FFC"],
        "intl": ["富勒姆"],
        "misspell": ["Fullham"],
    },
    "Ipswich Town": {
        "short": ["Ipswich", "the Tractor Boys"],
        "historical": ["Ipswich Town FC"],
        "commercial": [],
        "abbr": ["ITFC"],
        "intl": ["伊普斯维奇"],
        "misspell": ["Ipswitch"],
    },
    "Leicester City": {
        "short": ["Leicester", "the Foxes"],
        "historical": ["Leicester Fosse"],
        "commercial": ["King Power"],
        "abbr": ["LCFC"],
        "intl": ["莱斯特城"],
        "misspell": ["Leichester", "Leicster"],
    },
    "Liverpool": {
        "short": ["the Reds"],
        "historical": [],
        "commercial": [],
        "abbr": ["LFC", "Liverpool FC"],
        "intl": ["利物浦", "リヴァプール"],
        "misspell": ["Liverpol", "Liverpoool"],
    },
    "Manchester City": {
        "short": ["Man City", "the Citizens"],
        "historical": [],
        "commercial": ["Etihad Campus"],
        "abbr": ["MCFC", "Man. City"],
        "intl": ["曼城", "マンチェスター・シティ"],
        "misspell": ["Manchester Cty", "Manchster City"],
    },
    "Manchester United": {
        "short": ["Man Utd", "Man United", "the Red Devils"],
        "historical": ["Newton Heath"],
        "commercial": [],
        "abbr": ["MUFC", "Man. Utd"],
        "intl": ["曼联", "マンチェスター・ユナイテッド"],
        "misspell": ["Manchester Untied", "Manchster United"],
    },
    "Newcastle United": {
        "short": ["Newcastle", "the Magpies", "the Toon"],
        "historical": ["Newcastle United FC"],
        "commercial": [],
        "abbr": ["NUFC"],
        "intl": ["纽卡斯尔", "纽卡斯尔联"],
        "misspell": ["Newcasle", "Newcastle Utd"],
    },
    "Nottingham Forest": {
        "short": ["Forest", "the Tricky Trees"],
        "historical": ["Notts Forest"],
        "commercial": [],
        "abbr": ["NFFC"],
        "intl": ["诺丁汉森林"],
        "misspell": ["Nothingham Forest", "Nottingham Forrest"],
    },
    "Southampton": {
        "short": ["the Saints"],
        "historical": ["Southampton FC"],
        "commercial": [],
        "abbr": ["SFC"],
        "intl": ["南安普顿"],
        "misspell": ["Southhampton", "Southamton"],
    },
    "Tottenham Hotspur": {
        "short": ["Tottenham", "Spurs", "the Lilywhites"],
        "historical": [],
        "commercial": ["Tottenham Hotspur Stadium"],
        "abbr": ["THFC"],
        "intl": ["托特纳姆热刺", "热刺"],
        "misspell": ["Tottenham Hotspurs", "Totenham"],
    },
    "West Ham United": {
        "short": ["West Ham", "the Hammers", "the Irons"],
        "historical": ["Thames Ironworks"],
        "commercial": [],
        "abbr": ["WHUFC", "WHU"],
        "intl": ["西汉姆联", "西汉姆"],
        "misspell": ["Westham", "West Ham Utd"],
    },
    "Wolves": {
        "short": ["Wolverhampton Wanderers", "Wolverhampton"],
        "historical": [],
        "commercial": [],
        "abbr": ["WWFC"],
        "intl": ["狼队"],
        "misspell": ["Wolverhamton", "Wolverhampton Wanderers FC"],
    },
    # ---- 近两季在英超出现过、报道里高频的 ----
    "Burnley": {
        "short": ["the Clarets"],
        "historical": ["Burnley FC"],
        "commercial": [],
        "abbr": [],
        "intl": ["伯恩利"],
        "misspell": ["Burnly"],
    },
    "Leeds United": {
        "short": ["Leeds", "the Whites"],
        "historical": ["Leeds City"],
        "commercial": [],
        "abbr": ["LUFC"],
        "intl": ["利兹联"],
        "misspell": ["Leeds Utd"],
    },
    "Luton Town": {
        "short": ["Luton", "the Hatters"],
        "historical": [],
        "commercial": [],
        "abbr": ["LTFC"],
        "intl": ["卢顿"],
        "misspell": ["Lutton Town"],
    },
    "Sheffield United": {
        "short": ["Sheffield Utd", "the Blades"],
        "historical": [],
        "commercial": [],
        "abbr": ["SUFC"],
        "intl": ["谢菲尔德联"],
        "misspell": ["Shefield United"],
    },
    "Sunderland": {
        "short": ["the Black Cats"],
        "historical": [],
        "commercial": [],
        "abbr": ["SAFC"],
        "intl": ["桑德兰"],
        "misspell": ["Sunderlan"],
    },
    "West Bromwich Albion": {
        "short": ["West Brom", "the Baggies"],
        "historical": [],
        "commercial": [],
        "abbr": ["WBA"],
        "intl": ["西布朗"],
        "misspell": ["West Bromwich Albion FC", "Westbrom"],
    },
    "Norwich City": {
        "short": ["Norwich", "the Canaries"],
        "historical": [],
        "commercial": [],
        "abbr": ["NCFC"],
        "intl": ["诺维奇"],
        "misspell": ["Norwhich"],
    },
    "Watford": {
        "short": ["the Hornets"],
        "historical": [],
        "commercial": [],
        "abbr": ["WFCC"],
        "intl": ["沃特福德"],
        "misspell": ["Watfort"],
    },
    # ---- 英冠/低级别但英超报道常提及 ----
    # 收它们不是为了覆盖英冠，而是因为 `rovers` 这个通用词必须有两个候选
    # 才谈得上「消歧」。只登记一个候选，等于把歧义词偷偷变成确定映射。
    "Blackburn Rovers": {
        "short": ["Blackburn", "Rovers"],
        "historical": [],
        "commercial": [],
        "abbr": ["BRFC"],
        "intl": ["布莱克本"],
        "misspell": ["Blackburn Rovers FC"],
    },
    "Tranmere Rovers": {
        "short": ["Tranmere"],
        "historical": [],
        "commercial": [],
        "abbr": ["TRFC"],
        "intl": [],
        "misspell": [],
    },
}


# 通用词：不能直接映射到某一家，必须靠上下文消歧。
# 每条 = 候选俱乐部 + 消歧词（出现在上下文里就为这一家加分）。
CLUB_AMBIGUOUS = {
    "united": [
        {"canonical": "Manchester United",
         "disambiguator": ["old trafford", "man utd", "man united", "mufc",
                           "red devils", "ten hag", "amorim"]},
        {"canonical": "Newcastle United",
         "disambiguator": ["st james", "newcastle", "magpies", "toon", "howe"]},
        {"canonical": "Leeds United",
         "disambiguator": ["elland road", "leeds", "whites"]},
        {"canonical": "Sheffield United",
         "disambiguator": ["bramall lane", "sheffield", "blades"]},
        {"canonical": "West Ham United",
         "disambiguator": ["london stadium", "west ham", "hammers"]},
    ],
    "city": [
        {"canonical": "Manchester City",
         "disambiguator": ["etihad", "man city", "mcfc", "guardiola", "citizens"]},
        {"canonical": "Leicester City",
         "disambiguator": ["king power", "leicester", "foxes"]},
        {"canonical": "Norwich City",
         "disambiguator": ["carrow road", "norwich", "canaries"]},
    ],
    "albion": [
        {"canonical": "Brighton",
         "disambiguator": ["brighton", "amex", "seagulls", "hove"]},
        {"canonical": "West Bromwich Albion",
         "disambiguator": ["west brom", "the hawthorns", "baggies"]},
    ],
    "rovers": [
        {"canonical": "Blackburn Rovers",
         "disambiguator": ["blackburn", "ewood park"]},
        {"canonical": "Tranmere Rovers",
         "disambiguator": ["tranmere", "prenton park"]},
    ],
    "town": [
        {"canonical": "Ipswich Town",
         "disambiguator": ["ipswich", "portman road", "tractor boys"]},
        {"canonical": "Luton Town",
         "disambiguator": ["luton", "kenilworth road", "hatters"]},
    ],
    "forest": [
        {"canonical": "Nottingham Forest",
         "disambiguator": ["nottingham", "city ground", "tricky trees"]},
    ],
    "palace": [
        {"canonical": "Crystal Palace",
         "disambiguator": ["selhurst", "crystal palace", "eagles"]},
    ],
    "wanderers": [
        {"canonical": "Wolves",
         "disambiguator": ["wolverhampton", "molineux", "wolves"]},
    ],
}


# 缩写冲突：同一个缩写合法地指向多家俱乐部，**不能**任选一家。
# 这类键既不能进普通别名表（会让解析随机命中），也不能进 CLUB_AMBIGUOUS
# （那需要消歧词，而缩写冲突往往连上下文都没有）。单独一张表：解析时
# 返回 AMBIGUOUS_CLUB 并列出全部候选，由调用方按版块/联赛过滤。
ABBR_CONFLICTS = {
    "bfc": ["Brentford", "Burnley"],   # Brentford FC 与 Burnley FC 的缩写都是 BFC
}


# 城市名：与俱乐部同名但不是俱乐部。用于「城市 vs 俱乐部」冲突判断。
# 命中这里且上下文没有俱乐部线索时，不解析成俱乐部。
CITY_TOKENS = {
    "london", "manchester", "liverpool", "birmingham", "leeds", "sheffield",
    "newcastle", "nottingham", "leicester", "southampton", "brighton",
    "bournemouth", "brentford", "ipswich", "luton", "burnley", "norwich",
    "watford", "sunderland", "wolverhampton",
}


def all_aliases():
    """展开成 [(canonical, alias, kind)]，供建索引与测试核对。

    顺序固定（official → short → historical → commercial → abbr → intl →
    misspell），保证同一份数据两次建索引得到同一结果 —— 索引顺序会影响
    `detect()` 的「长名优先」排序结果稳定性。
    """
    out = []
    for canonical, groups in CLUB_ALIASES.items():
        out.append((canonical, canonical, "official"))
        for kind in ("short", "historical", "commercial", "abbr", "intl",
                     "misspell"):
            for alias in groups.get(kind) or []:
                out.append((canonical, alias, kind))
    return out


def ambiguous_index():
    """{归一化别名: [(canonical, [消歧词])]}"""
    out = {}
    for alias, cands in CLUB_AMBIGUOUS.items():
        out[alias] = [(c["canonical"], list(c.get("disambiguator") or []))
                      for c in cands]
    return out


def club_count():
    return len(CLUB_ALIASES)


def alias_count():
    return len(all_aliases())
