"""PHASE-07 B 线｜人工谓词标注（**不是**系统输出，也不是 ground truth）。

任务书 B4 要求「系统自身输出不能作为人工正确标签」。所以这份标注是
逐条读**原始标题**后手写的判断，与 `claims.predicate_of()` 的输出完全独立；
工具会把两者并排放，差异才是要分析的东西。

标注口径（写死，便于他人复核同一份表）：
    NO_RELATION  该报道不陈述任何「两个实体之间的稳定关系」，例如人物特写、
                 评论、赛事战报、广告、投票、赛程问答
    LEFT_ROLE    离任 / 卸任 / 辞职（注意：这不是「就任」）
    APPOINTED    就任 / 任命 / 上任
    HOLDS_ROLE   报道以「现任某职」为前提展开（任命已发生，非本次新闻）
    TRANSFER     既成转会（一方已签下 / 已离队去某队）
    RENEWED      续约
    CALLED_UP    入选国家队
    SANCTIONED   被处罚 / 被禁赛

对灰区的处理（宁可保守）：
  · 「Tottenham 曾拒绝签下 James Trafford」——转会**没有发生**，
    不产生关系，标 NO_RELATION。系统标 TRANSFER 是过度认定。
  · 「Pochettino 将为 USA 签球员」——传闻 + 未来时，标 TRANSFER 但注明证据等级弱；
    它仍是「候选」，不是既成事实。
  · 「Palace latest: Frank 首次以主帅身份发言」——任命已发生但不在本篇，
    标 HOLDS_ROLE。

键 = 标题归一化后前 26 字符（不受谓词变化影响，重跑能对上）。
"""

LABELS = {
    # ---- 无关系：特写 / 评论 / 战报 / 广告 / 问答 ----
    "whyalwayshimtheriseandfall": ("NO_RELATION", "人物特写，无实体关系"),
    "willinfantinofeelhesalread": ("NO_RELATION", "FIFA 治理与选举，非俱乐部/球员关系"),
    "whynothaveagothehalfwaylin": ("NO_RELATION", "赛事现象讨论"),
    "ronaldomaradonabaggiowhath": ("NO_RELATION", "历史阵容盘点"),
    "almostimpossibleforscotlan": ("NO_RELATION", "出线形势评论"),
    "pochettinosayshewouldtellg": ("NO_RELATION", "假设性表态，无既成关系"),
    "arescotlandstilltooreliant": ("NO_RELATION", "战术评论"),
    "chelsealatestestevaoscores": ("NO_RELATION", "比赛战报；球员归属不是本篇主张"),
    "votetheresanewbondbutwhois": ("NO_RELATION", "投票互动"),
    "ididntwanttolookbackonmyca": ("NO_RELATION", "生涯特写"),
    "newcastlevsarsenalbet10get": ("NO_RELATION", "博彩广告"),
    "glamorouspremierleaguepres": ("NO_RELATION", "社会新闻"),
    "petershiltonpaysemotionalt": ("NO_RELATION", "悼念"),
    "whocanenglandfaceinnations": ("NO_RELATION", "赛程问答"),
    "chelseakitsreducedinblackf": ("NO_RELATION", "电商促销"),
    "differentialoptionsforgame": ("NO_RELATION", "FPL 选人建议"),
    "waynerooneyrevealshowtwoda": ("NO_RELATION", "个人生活报道"),
    "chelseasmalogustonamedbigg": ("NO_RELATION", "评论评选"),
    "premierleaguetvpresenterre": ("NO_RELATION", "社会新闻"),
    "florianwirtzscorestwiceinc": ("NO_RELATION", "国家队比赛战报"),
    "thomastuchelisnowembracing": ("NO_RELATION", "战术评论"),
    "theboyishlegoobsessedsonof": ("NO_RELATION", "人物特写"),
    "tottenhamturneddownchancet": ("NO_RELATION",
                                  "转会**未发生**；拒绝签下不构成关系（系统标 TRANSFER 是过度认定）"),

    # ---- 离任 ----
    "blackburnbossmowbraystepsd": ("LEFT_ROLE", "steps down = 离任"),
    "mowbraystepsdownfromblackb": ("LEFT_ROLE", "steps down = 离任"),
    "tonymowbray62stepsdownfrom": ("LEFT_ROLE", "steps down = 离任"),
    "tonymowbraystepsdownasblac": ("LEFT_ROLE", "steps down = 离任"),

    # ---- 就任 / 任职中 ----
    "palacelatestfrankspeaksfor": ("HOLDS_ROLE", "以「现任主帅」为前提，任命不在本篇"),
    "manunitedsfirstwomanonthei": ("APPOINTED", "进入教练组的任命"),
    "manunitedhireprivatejettog": ("APPOINTED", "接任前的行程，任命已定"),

    # ---- 转会 / 续约 / 国家队 ----
    "efllatestmatossettoleavesw": ("TRANSFER", "离队去 Strasbourg"),
    "bodylanguageexpertsaysther": ("TRANSFER", "传闻性签约，证据等级弱"),
    "declanriceagreesnewfiveyea": ("RENEWED", "五年新约 = 续约"),
    "londoncitysgoodwingetsfirs": ("CALLED_UP", "首次入选国家队"),

    # ---- 处罚 ----
    "owonodidnotdeserve12matchb": ("SANCTIONED", "12 场禁赛 = 处罚"),
}


def sig(title):
    """与生成标注时使用的签名算法保持一致。"""
    import re
    return re.sub(r"\W+", "", (title or "").lower())[:26]


def label_of(title):
    return LABELS.get(sig(title))
