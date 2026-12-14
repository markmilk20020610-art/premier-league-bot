#!/usr/bin/env python3
"""FIO-PHASE-01 · B 线 fixture 生成器：26 份本地新闻页面。

生成两类样本：

  news/      16 条「业务新闻」，覆盖任务书要求的 8 个类别（官方公告 / 转会 / 商业 /
             财务治理 / 裁判纪律 / 伤病 / 比赛结果 / 非足球），每类 2 条。
  anomaly/   10 条「异常页面」，覆盖正文抽取必须处理的 10 种情况。

为什么要用生成器而不是手写 26 个文件
------------------------------------
手写会带来两个问题：长段落靠手抄必然出现不一致；改一处措辞要改 26 个文件。
生成器把「页面骨架」和「新闻内容」分开，内容表改动后重跑即可，
而落盘产物仍是**真实 HTML 文件**，抽取链路读的是文件，不是内存字符串。

确定性：不读时钟、不用随机数，重复运行得到逐字节相同的文件。
"""

from __future__ import annotations

import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
if str(PKG.parents[1]) not in sys.path:
    sys.path.insert(0, str(PKG.parents[1]))

from tools.phase01 import common  # noqa: E402

FIX_ROOT = PKG / "fixtures" / "news"
ANOM_ROOT = PKG / "fixtures" / "anomaly"

PUB = "2026-11-16T06:40:00+00:00"       # 相对冻结时钟 2.8 小时前
PUB_OLD = "2026-11-15T18:10:00+00:00"   # 15.3 小时前（超出 8h 窗口）


def article_html(title: str, paragraphs: list[str], *, published=PUB,
                 author: str = "", kicker: str = "") -> str:
    """标准新闻页：<article> 容器 + 长段落 + published meta。"""
    body = "\n".join(f"      <p>{p}</p>" for p in paragraphs)
    byline = f'\n      <p class="byline">By {author}</p>' if author else ""
    meta_pub = (f'\n  <meta property="article:published_time" content="{published}">'
                if published else "")
    head = f"      <p class=\"kicker\">{kicker}</p>\n" if kicker else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{title}</title>{meta_pub}
</head>
<body>
  <header class="site-header"><nav><a href="/">Home</a> | <a href="/football">Football</a></nav></header>
  <main>
    <article class="article-body">
{head}      <h1>{title}</h1>{byline}
{body}
    </article>
  </main>
  <footer><p>Copyright example media group. All rights reserved.</p></footer>
</body>
</html>
"""


LONG = {
    "pl_statement": [
        "The Premier League has confirmed that its board approved the revised squad cost "
        "rules at a meeting of clubs on Thursday, following a vote that required a simple "
        "majority of the twenty member clubs to pass.",
        "Under the approved framework, spending on squad costs will be capped as a "
        "proportion of revenue, with allowances for clubs competing in European competition "
        "and a separate transitional arrangement for promoted sides.",
        "The league said the changes take effect from the start of next season, and that "
        "clubs will receive detailed guidance before the January transfer window opens.",
        "A spokesperson added that the board will publish the full rule text after the "
        "next shareholders meeting, and that any breach will be assessed by an independent "
        "commission rather than by the board itself.",
    ],
    "transfer_bbc": [
        "Arsenal have agreed a deal in principle to sign the Sporting Lisbon forward, with "
        "the two clubs finalising the structure of payments over the weekend, according to "
        "people with knowledge of the negotiations.",
        "The fee is understood to be worth an initial sum plus add-ons linked to appearances "
        "and team performance, and the player is expected to travel for a medical early "
        "next week if personal terms are completed.",
        "Sporting had resisted selling in the summer window, but the club's position changed "
        "after the player made clear he wanted the move and after a sell-on clause held by "
        "his former club was renegotiated.",
        "Arsenal declined to comment. The deal would be the club's second attacking signing "
        "of the year and would take their spending on forwards above the figure approved in "
        "the summer budget.",
    ],
    "commercial": [
        "The club has announced a multi-year shirt sponsorship agreement with a global "
        "logistics group, in a deal that people familiar with the terms described as the "
        "largest commercial contract in its history.",
        "The agreement covers front-of-shirt branding from next season and includes "
        "performance bonuses tied to qualification for European competition, as well as "
        "a separate component for the women's team.",
        "Executives said the partnership would also fund a community programme in the city, "
        "with a fixed annual contribution ring-fenced for grassroots facilities over the "
        "life of the contract.",
        "Commercial income has become the central battleground under the league's financial "
        "rules, because it determines how much a club can spend on squad costs relative to "
        "its revenue.",
    ],
    "finance": [
        "The club reported a reduced pre-tax loss for the last financial year, according to "
        "accounts filed at Companies House, with revenue rising on the back of matchday and "
        "broadcast income.",
        "The accounts show that player trading produced a net profit for the period, which "
        "offset a rise in wage costs, and that the club remains compliant with the league's "
        "profitability and sustainability rules.",
        "Auditors noted a material uncertainty related to the refinancing of a loan facility "
        "due next year, although the club said terms had already been agreed in principle "
        "with its lenders.",
        "The filing also discloses payments to agents and intermediaries, which rose compared "
        "with the previous year largely because of two contract renewals completed in the "
        "summer window.",
    ],
    "referee": [
        "The referees' body has admitted that the video assistant referee should have "
        "intervened to award a penalty during Saturday's match, in a statement issued after "
        "reviewing the incident with the match officials.",
        "The statement said the on-field decision was a clear and obvious error, and that "
        "the VAR team failed to identify the point of contact because the available camera "
        "angle was obscured by a defender.",
        "It added that the officials involved will not be appointed to a match in the next "
        "round of fixtures, which is standard practice after an acknowledged error rather "
        "than a disciplinary measure.",
        "The club concerned said it had written to the league asking for an explanation of "
        "the review process, and the league's independent key match incidents panel will "
        "assess the decision at its next meeting.",
    ],
    "injury": [
        "The midfielder will be out for around six weeks after suffering a hamstring injury "
        "in training, the club has confirmed, in a setback that removes him from the next "
        "five league fixtures.",
        "Scans on Monday morning revealed damage to the tendon rather than the muscle belly, "
        "which the medical staff regard as a more predictable injury to manage but one that "
        "requires a longer initial rehabilitation period.",
        "The manager said the squad has cover in that position but acknowledged that the "
        "player's role in build-up play is difficult to replace, and that the team may "
        "adjust its shape for the next two matches.",
        "The club will reassess the injury after four weeks. The player has previously "
        "returned ahead of schedule from a similar problem, but the medical department has "
        "said it will not take risks with a tendon issue.",
    ],
    "match": [
        "Arsenal came from behind to beat Chelsea 2-1 at the Emirates on Sunday, with the "
        "winning goal arriving in the eighty-eighth minute after a sustained period of "
        "pressure from the home side.",
        "Chelsea had taken the lead through a counter-attack in the first half, but Arsenal "
        "equalised shortly after the interval when a low cross was turned in at the far post "
        "following a short corner routine.",
        "The decisive moment came when a substitute winger cut inside from the right and "
        "curled a shot beyond the goalkeeper, and the visitors were unable to create a clear "
        "chance in the remaining minutes.",
        "The result leaves Arsenal within two points of the top of the table, while Chelsea "
        "remain outside the European places with a difficult run of fixtures to come before "
        "the winter break.",
    ],
    "f1": [
        "Max Verstappen won the Las Vegas Grand Prix on Saturday night to extend his "
        "championship lead, managing a late safety car restart better than his closest "
        "rival on a circuit where overtaking proved difficult.",
        "The race was shaped by tyre degradation on the long straights, and the winning "
        "strategy involved an earlier second stop than the team had originally planned, "
        "which left the car with fresher rubber for the final stint.",
        "The result means the title fight moves to the next round with a reduced margin, "
        "although the leading team said it would not change its approach and would continue "
        "to prioritise race pace over qualifying position.",
        "Formula 1 returns in two weeks, and the championship permutations will be assessed "
        "by the teams once the final round of the season is confirmed by the governing body.",
    ],
    "darts": [
        "The defending champion was knocked out of the PDC World Championship in the first "
        "round at Alexandra Palace, losing a deciding set after missing two darts at double "
        "top in the final leg.",
        "The match had been level throughout, with both players averaging above ninety-five, "
        "and the turning point came when the favourite broke throw in the fourth set only to "
        "lose the next three legs.",
        "Afterwards the player said the preparation had been fine and that the defeat came "
        "down to a couple of poor visits rather than any injury or equipment problem.",
        "The tournament continues with the second round starting on Monday, and the draw has "
        "opened up considerably with the top seed now removed from the bottom half.",
    ],
}


def _news_specs() -> list[dict]:
    return [
        # ---- 1 官方公告 ----
        {"id": "N01", "category": "official", "domain": "premierleague.com",
         "url": "https://www.premierleague.com/news/squad-cost-rules-approved",
         "title": "Premier League clubs approve revised squad cost rules",
         "paras": LONG["pl_statement"], "author": "Premier League",
         "publisher": "Premier League"},
        {"id": "N02", "category": "official", "domain": "arsenal.com",
         "url": "https://www.arsenal.com/news/club-statement-ticketing",
         "title": "Club statement: ticketing changes for the new season",
         "paras": [
             "The club can confirm changes to the ticketing system that will take effect "
             "from the next home fixture, following consultation with supporter groups over "
             "the past three months.",
             "Under the new arrangements, members will be able to transfer tickets to other "
             "members through an official platform, and the club will introduce a cap on "
             "the number of away tickets that can be purchased in a single transaction.",
             "The club said the changes were designed to reduce the number of empty seats "
             "and to make it harder for tickets to be resold above face value on secondary "
             "sites, which remains a breach of the terms of sale.",
             "Supporters' groups welcomed the transfer platform but said they would monitor "
             "whether the pricing structure for category A fixtures changes during the "
             "season, and asked for a further meeting in the new year.",
         ], "author": "Arsenal Media", "publisher": "Arsenal"},
        # ---- 2 转会与合同 ----
        {"id": "N03", "category": "transfer", "domain": "bbc.co.uk",
         "url": "https://www.bbc.co.uk/sport/football/articles/arsenal-agree-forward-deal",
         "title": "Arsenal agree deal in principle for Sporting forward",
         "paras": LONG["transfer_bbc"], "author": "BBC Sport", "publisher": "BBC Sport"},
        {"id": "N04", "category": "transfer", "domain": "skysports.com",
         "url": "https://www.skysports.com/football/news/liverpool-contract-talks",
         "title": "Liverpool open contract talks with midfielder",
         "paras": [
             "Liverpool have opened talks over a new contract with their midfielder, with "
             "his current deal due to expire at the end of next season and interest from "
             "two clubs in Italy understood to be genuine.",
             "The player's representatives met club officials last week, and although no "
             "figures have been agreed, the structure of an extension has been discussed, "
             "including a revised bonus schedule tied to appearances.",
             "The club is keen to avoid a repeat of a previous situation in which a key "
             "player entered the final year of his contract and was sold below valuation, "
             "and has therefore prioritised talks before the January window.",
             "No agreement is expected this month. The manager said publicly that he wants "
             "the player to stay and that he is not involved in the financial discussions.",
         ], "author": "Sky Sports News", "publisher": "Sky Sports"},
        # ---- 3 俱乐部商业 ----
        {"id": "N05", "category": "commercial", "domain": "thetimes.co.uk",
         "url": "https://www.thetimes.co.uk/sport/football/club-shirt-sponsor-deal",
         "title": "Club signs record shirt sponsorship with logistics group",
         "paras": LONG["commercial"], "author": "Times Sport", "publisher": "The Times"},
        {"id": "N06", "category": "commercial", "domain": "sportspromedia.com",
         "url": "https://www.sportspromedia.com/news/club-retail-partnership",
         "title": "Club expands retail partnership into three new markets",
         "paras": [
             "The club has expanded its retail partnership into three additional markets, "
             "adding local distribution agreements in North America and Southeast Asia as "
             "part of a multi-year extension.",
             "The partnership covers official merchandise, physical stores and e-commerce "
             "fulfilment, with the club retaining control over pricing and product design "
             "while the partner handles logistics and local marketing.",
             "Executives said international retail revenue had grown faster than matchday "
             "income over the past two years, and that the club intends to open a permanent "
             "store in one of the new markets within twelve months.",
             "The extension does not affect the club's existing kit manufacturer agreement, "
             "which runs for a further four seasons and covers all teams including the "
             "women's side.",
         ], "author": "SportsPro", "publisher": "SportsPro Media"},
        # ---- 4 财务与治理 ----
        {"id": "N07", "category": "finance", "domain": "theguardian.com",
         "url": "https://www.theguardian.com/football/club-accounts-reduced-loss",
         "title": "Club reports reduced loss but warns over loan refinancing",
         "paras": LONG["finance"], "author": "Guardian sport", "publisher": "The Guardian"},
        {"id": "N08", "category": "finance", "domain": "ft.com",
         "url": "https://www.ft.com/content/psr-club-valuation-owner-loan",
         "title": "Owner loan conversion raises valuation questions under PSR",
         "paras": [
             "A decision by the club's owner to convert a shareholder loan into equity has "
             "raised questions about how such transactions are treated under the league's "
             "financial rules, with rival clubs asking for clarification.",
             "Converting debt to equity reduces interest costs and improves the balance "
             "sheet, but the league's rules also examine whether commercial deals between "
             "related parties are valued at fair market rates.",
             "Two clubs have written to the league asking whether the conversion was "
             "reviewed by an independent valuer, and whether the interest rate on the "
             "original loan was comparable to a commercial facility.",
             "The league declined to comment on a specific club. Its handbook states that "
             "related-party transactions are assessed case by case, and that clubs must "
             "provide supporting valuations on request.",
         ], "author": "Financial Times", "publisher": "FT"},
        # ---- 5 裁判与纪律 ----
        {"id": "N09", "category": "referee", "domain": "bbc.co.uk",
         "url": "https://www.bbc.co.uk/sport/football/articles/var-penalty-admission",
         "title": "Referees' body admits VAR should have awarded penalty",
         "paras": LONG["referee"], "author": "BBC Sport", "publisher": "BBC Sport"},
        {"id": "N10", "category": "referee", "domain": "thefa.com",
         "url": "https://www.thefa.com/news/disciplinary-panel-outcome",
         "title": "Disciplinary panel outcome: misconduct charge upheld",
         "paras": [
             "An independent disciplinary panel has upheld a charge of misconduct against a "
             "club for failing to control its players during a match last month, and has "
             "imposed a financial penalty.",
             "The panel found that players surrounded the match official after a penalty "
             "was awarded, and that the club's conduct fell below the standard required "
             "under the rules even though no individual charge was brought.",
             "In reaching its decision the panel considered footage from four camera angles "
             "and a written submission from the club, which argued that the reaction was "
             "brief and did not involve physical contact.",
             "The club has seven days to appeal. The written reasons will be published in "
             "full once that period has expired, in line with the panel's standard practice.",
         ], "author": "The FA", "publisher": "The FA"},
        # ---- 6 伤病与比赛 ----
        {"id": "N11", "category": "injury", "domain": "skysports.com",
         "url": "https://www.skysports.com/football/news/midfielder-out-six-weeks",
         "title": "Midfielder out for six weeks with hamstring injury",
         "paras": LONG["injury"], "author": "Sky Sports News", "publisher": "Sky Sports"},
        {"id": "N12", "category": "injury", "domain": "liverpoolecho.co.uk",
         "url": "https://www.liverpoolecho.co.uk/sport/football/injury-update-training",
         "title": "Defender returns to training after ankle problem",
         "paras": [
             "The defender returned to full training this week after an ankle problem that "
             "kept him out of the last three matches, giving the manager an additional "
             "option for the weekend.",
             "He completed the full session on Tuesday without discomfort, and the medical "
             "staff will assess his reaction before deciding whether he can be included in "
             "the squad.",
             "The manager said he would not rush the player back and that a place on the "
             "bench was the most likely outcome, with a start possible in the following "
             "fixture if there is no setback.",
             "The club has had four defenders unavailable at various points this season, "
             "which has forced the manager to use a midfielder in a back three in two "
             "recent matches.",
         ], "author": "Liverpool Echo", "publisher": "Liverpool Echo"},
        # ---- 7 比赛结果 ----
        {"id": "N13", "category": "match", "domain": "bbc.co.uk",
         "url": "https://www.bbc.co.uk/sport/football/articles/arsenal-chelsea-report",
         "title": "Arsenal 2-1 Chelsea: late winner settles London derby",
         "paras": LONG["match"], "author": "BBC Sport", "publisher": "BBC Sport"},
        {"id": "N14", "category": "match", "domain": "theguardian.com",
         "url": "https://www.theguardian.com/football/match-report/newcastle-everton",
         "title": "Newcastle 0-0 Everton: visitors hold on for a point",
         "paras": [
             "Newcastle were held to a goalless draw by Everton at St James' Park, in a match "
             "the home side dominated in possession but could not convert into a clear "
             "chance until the final ten minutes.",
             "Everton defended deep and in numbers, and their goalkeeper made two saves of "
             "note in the second half, the second from a header that appeared destined for "
             "the bottom corner.",
             "The visitors had a penalty appeal turned down late on when a cross struck a "
             "defender's arm, but the VAR review concluded that the arm was in a natural "
             "position given the distance from the ball.",
             "The point leaves Newcastle three points off the European places and Everton a "
             "point above the relegation zone, with both clubs facing midweek fixtures.",
         ], "author": "Guardian sport", "publisher": "The Guardian"},
        # ---- 8 非足球 ----
        {"id": "N15", "category": "non_football", "domain": "skysports.com",
         "url": "https://www.skysports.com/f1/news/verstappen-las-vegas-win",
         "title": "Verstappen wins Las Vegas Grand Prix to extend title lead",
         "paras": LONG["f1"], "author": "Sky Sports F1", "publisher": "Sky Sports"},
        {"id": "N16", "category": "non_football", "domain": "skysports.com",
         "url": "https://www.skysports.com/darts/news/champion-knocked-out",
         "title": "Darts world champion knocked out in first round",
         "paras": LONG["darts"], "author": "Sky Sports Darts", "publisher": "Sky Sports"},
        # ---- 9 疑似重复发布（正文与 N03 相同，标题与 URL 不同）----
        {"id": "N17", "category": "transfer_reprint", "domain": "mirror.co.uk",
         "url": "https://www.mirror.co.uk/sport/football/arsenal-sporting-forward-deal-2",
         "title": "Arsenal close in on Sporting forward after fee agreement",
         "paras": LONG["transfer_bbc"], "author": "Mirror Sport", "publisher": "Mirror"},
        # ---- 10 冲突对 + 通讯社通稿（C 线证据冲突与转载折叠用）----
        {"id": "N18", "category": "governance", "domain": "bbc.co.uk",
         "url": "https://www.bbc.co.uk/sport/football/articles/chelsea-sack-coach",
         "title": "Chelsea sack head coach after fourth straight defeat",
         "paras": [
             "Chelsea have sacked their head coach after a fourth consecutive defeat, the "
             "club announced on Monday morning, ending a tenure that lasted less than a "
             "year.",
             "The decision was taken at a board meeting on Sunday evening, according to two "
             "people briefed on the discussions, and the club's under-21 coach will take "
             "charge of first-team training until a permanent appointment is made.",
             "The club said in a short statement that it thanked the coach for his work and "
             "wished him well, without giving a reason for the dismissal or a timescale for "
             "the search.",
             "Chelsea are ninth in the table after eleven matches, twelve points behind the "
             "leaders, and have conceded more goals than any other side in the top half.",
         ], "author": "BBC Sport", "publisher": "BBC Sport"},
        {"id": "N19", "category": "governance", "domain": "skysports.com",
         "url": "https://www.skysports.com/football/news/chelsea-deny-sacking",
         "title": "Chelsea deny reports head coach has been sacked",
         "paras": [
             "Chelsea have denied reports that their head coach has been sacked, describing "
             "the claim as inaccurate and saying no decision has been taken after the "
             "fourth straight defeat.",
             "A club spokesperson said the coach remained in charge and was taking training "
             "on Monday, and that speculation about an imminent dismissal was unfounded.",
             "The denial followed reports on Sunday night that a board meeting had decided "
             "to end the coach's tenure, which the club has now publicly rejected.",
             "Chelsea are ninth in the table after eleven matches and face a league fixture "
             "on Saturday, when the coach is expected to be in the dugout.",
         ], "author": "Sky Sports News", "publisher": "Sky Sports"},
        {"id": "N20", "category": "governance", "domain": "reuters.com",
         "url": "https://www.reuters.com/sports/soccer/chelsea-sack-head-coach",
         "title": "Chelsea sack head coach after fourth straight defeat",
         "paras": [
             "Chelsea have sacked their head coach after a fourth consecutive defeat, the "
             "club announced on Monday, ending a tenure that lasted less than a year.",
             "The decision was taken at a board meeting on Sunday evening, according to two "
             "people briefed on the discussions, and the club's under-21 coach will take "
             "charge of first-team training until a permanent appointment is made.",
             "The club said in a short statement that it thanked the coach for his work and "
             "wished him well, without giving a reason for the dismissal.",
             "Chelsea are ninth in the table after eleven matches, twelve points behind the "
             "leaders.",
         ], "author": "Reuters", "publisher": "Reuters"},
        # ---- 11 第二组冲突（俱乐部与媒体对立）----
        {"id": "N21", "category": "governance", "domain": "theguardian.com",
         "url": "https://www.theguardian.com/football/aston-villa-sporting-director-sacked",
         "title": "Aston Villa sack sporting director after transfer review",
         "paras": [
             "Aston Villa have sacked their sporting director following an internal review "
             "of the summer transfer window, according to two people with knowledge of the "
             "decision.",
             "The review, commissioned by the board in September, examined the club's "
             "recruitment process and concluded that the structure needed to change before "
             "the January window opens.",
             "The club has not commented publicly. The sporting director had been in the "
             "role for two years and oversaw three permanent signings in the summer.",
             "Aston Villa are seventh in the table and have spent more on wages than in "
             "either of the previous two seasons, according to the most recent accounts.",
         ], "author": "Guardian sport", "publisher": "The Guardian"},
        {"id": "N22", "category": "governance", "domain": "avfc.co.uk",
         "url": "https://www.avfc.co.uk/news/club-statement-sporting-director",
         "title": "Aston Villa deny reports sporting director has been sacked",
         "paras": [
             "Aston Villa have denied reports that their sporting director has been sacked, "
             "describing the claim as categorically untrue and confirming that he remains "
             "in post.",
             "A club statement said the sporting director had the full support of the board "
             "and was continuing to lead recruitment planning for the January window.",
             "The denial followed a report on Sunday that an internal review had recommended "
             "a change of structure, which the club says mischaracterised a routine process "
             "review.",
             "Aston Villa are seventh in the table and face two away fixtures before the "
             "international break.",
         ], "author": "Aston Villa", "publisher": "Aston Villa"},
        # ---- 12 第三组：媒体对媒体的任命冲突 ----
        {"id": "N23", "category": "governance", "domain": "bbc.co.uk",
         "url": "https://www.bbc.co.uk/sport/football/articles/tottenham-appoint-coach",
         "title": "Tottenham appoint head coach on three-year deal",
         "paras": [
             "Tottenham have appointed a new head coach on a three-year contract, the club "
             "confirmed on Monday, ending a search that began six weeks ago after the "
             "previous coach left by mutual agreement.",
             "The new coach joins from a Bundesliga club where he finished third last "
             "season, and will be joined by two assistants from his previous staff.",
             "The club said the appointment followed a review of its football operations, "
             "and that the new coach would have final say on recruitment within the agreed "
             "budget.",
             "Tottenham are fifth in the table and play their next fixture on Saturday, when "
             "the new coach is expected to take charge for the first time.",
         ], "author": "BBC Sport", "publisher": "BBC Sport"},
        {"id": "N24", "category": "governance", "domain": "skysports.com",
         "url": "https://www.skysports.com/football/news/tottenham-deny-appointment",
         "title": "Tottenham deny appointing head coach",
         "paras": [
             "Tottenham have denied appointing a head coach, saying reports that a three-year "
             "deal had been agreed are premature and that no contract has been signed.",
             "A club spokesperson said talks were ongoing with more than one candidate and "
             "that suggestions an announcement was imminent were inaccurate.",
             "The denial came after reports on Monday morning that the club had agreed terms "
             "with a coach from the Bundesliga, which the club has now rejected.",
             "Tottenham are fifth in the table and have been without a permanent head coach "
             "since the previous incumbent left six weeks ago.",
         ], "author": "Sky Sports News", "publisher": "Sky Sports"},
    ]


# ---------------------------------------------------------------------------
# 异常页面（10 种）
# ---------------------------------------------------------------------------
def _anomaly_specs() -> list[dict]:
    specs = []

    specs.append({
        "id": "X01", "kind": "empty_body", "domain": "example.com",
        "url": "https://www.example.com/news/empty-body",
        "title": "Club statement expected later today",
        "html": """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Club statement expected later today</title>
<meta property="article:published_time" content="2026-11-16T06:40:00+00:00">
</head><body>
<nav><a href="/">Home</a></nav>
<article class="article-body"><h1>Club statement expected later today</h1></article>
<footer>Copyright example</footer></body></html>
""",
        "expect": "no_container",
    })

    specs.append({
        "id": "X02", "kind": "nav_ads_only", "domain": "example.com",
        "url": "https://www.example.com/news/nav-ads",
        "title": "Transfer news live",
        "html": """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Transfer news live</title></head><body>
<div class="nav"><a href="/">Home</a><a href="/a">Football</a><a href="/b">Transfers</a></div>
<div class="promo"><a href="/promo1">Bet now with our partner</a></div>
<div class="promo"><a href="/promo2">Subscribe for 1 pound</a></div>
<div class="ad"><a href="/ad">Shop the new kit</a></div>
</body></html>
""",
        "expect": "no_container",
    })

    specs.append({
        "id": "X03", "kind": "duplicate_paragraphs", "domain": "example.com",
        "url": "https://www.example.com/news/duplicate-paragraphs",
        "title": "Manager defends selection after defeat",
        "html": """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Manager defends selection after defeat</title>
<meta property="article:published_time" content="2026-11-16T06:40:00+00:00">
</head><body><article class="article-body">
<h1>Manager defends selection after defeat</h1>
<p>The manager defended his team selection after the defeat, saying the players who came in had earned the opportunity in training and that the result was not a consequence of rotation.</p>
<p>The manager defended his team selection after the defeat, saying the players who came in had earned the opportunity in training and that the result was not a consequence of rotation.</p>
<p>The manager defended his team selection after the defeat, saying the players who came in had earned the opportunity in training and that the result was not a consequence of rotation.</p>
<p>He added that the club would review the performance before the next fixture and that no decision had been taken on changes to the starting eleven.</p>
</article></body></html>
""",
        "expect": "duplicate_kept",
    })

    specs.append({
        "id": "X04", "kind": "malformed_html", "domain": "example.com",
        "url": "https://www.example.com/news/malformed",
        "title": "Unclosed tags everywhere",
        "html": """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Unclosed tags everywhere
</head><body>
<div class=article-body>
<h1>Unclosed tags everywhere
<p>The first paragraph is never closed and the parser has to recover from that.
<p>The second paragraph follows the same pattern and also lacks a closing tag.
<p>A third paragraph exists only so the page is long enough to look like an article rather than a fragment.
</body></html>
""",
        "expect": "recovered_or_no_container",
    })

    specs.append({
        "id": "X05", "kind": "non_article", "domain": "example.com",
        "url": "https://www.example.com/fixtures",
        "title": "Fixtures and results",
        "html": """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Fixtures and results</title></head><body>
<table><tr><th>Date</th><th>Home</th><th>Away</th><th>Score</th></tr>
<tr><td>16 Nov</td><td>Arsenal</td><td>Chelsea</td><td>2-1</td></tr>
<tr><td>16 Nov</td><td>Everton</td><td>Fulham</td><td>1-1</td></tr>
<tr><td>17 Nov</td><td>Leeds</td><td>Wolves</td><td>-</td></tr>
</table></body></html>
""",
        "expect": "short_or_no_container",
    })

    specs.append({
        "id": "X06", "kind": "too_short", "domain": "example.com",
        "url": "https://www.example.com/news/too-short",
        "title": "Kick-off delayed by fifteen minutes",
        "html": """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Kick-off delayed by fifteen minutes</title>
<meta property="article:published_time" content="2026-11-16T06:40:00+00:00">
</head><body><article class="article-body">
<h1>Kick-off delayed by fifteen minutes</h1>
<p>Kick-off was delayed by fifteen minutes after a structural inspection of the away end, the club said.</p>
<p>Supporters were allowed in shortly before the revised start time and no injuries were reported.</p>
<p>The match finished 1-0 to the home side.</p>
</article></body></html>
""",
        "expect": "gate_fail_chars",
    })

    specs.append({
        "id": "X07", "kind": "missing_title", "domain": "example.com",
        "url": "https://www.example.com/news/missing-title",
        "title": "",
        "html": """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta property="article:published_time" content="2026-11-16T06:40:00+00:00">
</head><body><article class="article-body">
<p>The page has a full article body but the title element is absent, so any consumer that relies on the document title gets an empty string and must decide whether to fall back to the first heading.</p>
<p>This matters for deduplication, because title fingerprints are the primary key for cross-source duplicate detection, and an empty title quietly disables that check for the record.</p>
<p>The body itself is well formed with three paragraphs, which is enough for the paragraph gate but the missing title still has to be reported as a failure rather than silently accepted.</p>
</article></body></html>
""",
        "expect": "missing_title",
    })

    specs.append({
        "id": "X08", "kind": "missing_time", "domain": "example.com",
        "url": "https://www.example.com/news/missing-time",
        "title": "Referee appointments confirmed for the weekend",
        "html": """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Referee appointments confirmed for the weekend</title>
</head><body><article class="article-body">
<h1>Referee appointments confirmed for the weekend</h1>
<p>The appointments for the weekend fixtures have been confirmed, with two officials returning after a week without a match following a review of their most recent performance.</p>
<p>The list includes one first-time appointment at a Premier League ground, which the body said reflected consistent performances in the Championship over the first half of the season.</p>
<p>Appointments are made by the referees' committee on the basis of recent assessments and are published five days before each round of fixtures, though the publication date can move for televised matches.</p>
</article></body></html>
""",
        "expect": "missing_published",
    })

    specs.append({
        "id": "X09", "kind": "title_body_mismatch", "domain": "example.com",
        "url": "https://www.example.com/news/mismatch",
        "title": "Arsenal agree deal for Sporting forward",
        "html": """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Arsenal agree deal for Sporting forward</title>
<meta property="article:published_time" content="2026-11-16T06:40:00+00:00">
</head><body><article class="article-body">
<h1>Arsenal agree deal for Sporting forward</h1>
<p>Chelsea have completed the signing of a defender from a Ligue 1 club, the club announced on Monday, in a deal worth an undisclosed fee and a five-year contract.</p>
<p>The defender passed a medical over the weekend and will wear the number six shirt, and the manager said he expected the player to compete for a starting place immediately given the current injury situation.</p>
<p>Chelsea had been looking for a left-sided defender since the summer, when two proposed deals collapsed late in the window, and the club moved quickly once the Ligue 1 side indicated it would sell in January.</p>
</article></body></html>
""",
        "expect": "mismatch_flagged",
    })

    specs.append({
        "id": "X10", "kind": "pdf", "domain": "example.com",
        "url": "https://www.example.com/docs/statement.pdf",
        "title": "Club statement (PDF)",
        "html": "%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n",
        "mime": "application/pdf",
        "expect": "pdf_not_extractable",
    })
    return specs


def build() -> dict:
    common.ensure_dirs()
    FIX_ROOT.mkdir(parents=True, exist_ok=True)
    ANOM_ROOT.mkdir(parents=True, exist_ok=True)

    manifest = {"generated_at": common.FROZEN_NOW, "news": [], "anomaly": []}

    for spec in _news_specs():
        html = article_html(spec["title"], spec["paras"], published=PUB,
                            author=spec.get("author", ""))
        path = FIX_ROOT / f"{spec['id']}.html"
        path.write_text(html, encoding="utf-8", newline="\n")
        manifest["news"].append({
            "fixture_id": spec["id"],
            "category": spec["category"],
            "publisher": spec["publisher"],
            "domain": spec["domain"],
            "url": spec["url"],
            "title": spec["title"],
            "published_at": PUB,
            "author_in_html": spec.get("author", ""),
            "path": str(path.relative_to(PKG)),
            "sha256": common.sha256_file(path),
            "bytes": path.stat().st_size,
        })

    for spec in _anomaly_specs():
        path = ANOM_ROOT / f"{spec['id']}.html"
        path.write_text(spec["html"], encoding="utf-8", newline="\n")
        manifest["anomaly"].append({
            "fixture_id": spec["id"],
            "kind": spec["kind"],
            "domain": spec["domain"],
            "url": spec["url"],
            "title": spec["title"],
            "mime": spec.get("mime", "text/html"),
            "path": str(path.relative_to(PKG)),
            "sha256": common.sha256_file(path),
            "bytes": path.stat().st_size,
            "expect": spec["expect"],
        })

    common.write_json(PKG / "fixtures" / "manifest.json", manifest)
    return manifest


def main(argv=None) -> int:
    m = build()
    print(f"[B/fixtures] news {len(m['news'])} / anomaly {len(m['anomaly'])}")
    cats = {}
    for n in m["news"]:
        cats[n["category"]] = cats.get(n["category"], 0) + 1
    print("[B/fixtures] 类别覆盖：" + " ".join(f"{k}={v}" for k, v in sorted(cats.items())))
    print(f"[B/fixtures] 总计 {sum(n['bytes'] for n in m['news'] + m['anomaly'])} 字节")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
