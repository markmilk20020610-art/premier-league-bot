#!/usr/bin/env python3
"""PRODUCT-INTEL-01 · A 线本地样例集。

10 条样例，全部是**本地 fixture**，不是真实采集。每条都带 fixture_id，
报告与产物里引用的是这个 id，可追溯到本文件的具体条目。

覆盖任务书 §三 A 线要求的七类：
    官方重大公告 / 转会与合同 / 俱乐部商业与权力 / 纪律与裁判
    伤病与比赛 / 多来源重复报道 / 来源冲突
"""

from __future__ import annotations

from datetime import datetime, timezone

FIXED_NOW = "2026-11-16T12:00:00+00:00"
NOW = datetime.fromisoformat(FIXED_NOW)


def _it(title, link, published, desc="", publisher="", fixture_id=""):
    return {"title": title, "link": link, "published": published, "desc": desc,
            "publisher": publisher, "fixture_id": fixture_id}


SAMPLES = [
    # 1 官方重大公告（官网域名 → 可期望 OFFICIAL_CONFIRMED）
    _it("Premier League confirm winter break dates for 2026-27",
        "https://www.premierleague.com/news/4411229", "2026-11-16T07:00:00+00:00",
        "The Premier League has confirmed the dates of the mid-season winter break "
        "for the 2026-27 season, with all clubs observing a two-week pause in January.",
        "Premier League", "S01"),

    # 2 转会（两家一线媒体，措辞不同）
    _it("Manchester City confirm Rodri contract extension",
        "https://www.bbc.co.uk/sport/football/articles/rodri-contract",
        "2026-11-16T08:05:00+00:00",
        "Manchester City have confirmed that Rodri has signed a new contract "
        "extension that runs until the summer of 2030.", "BBC", "S02"),
    _it("Rodri signs new Manchester City deal until 2030",
        "https://www.skysports.com/football/news/11095/13300031/rodri-signs",
        "2026-11-16T08:50:00+00:00",
        "The midfielder has put pen to paper on a long-term deal at the Etihad.",
        "Sky Sports", "S03"),

    # 3 俱乐部商业与权力（所有权 / 治理）
    _it("Everton ownership review concludes with new board appointed",
        "https://www.theguardian.com/football/2026/nov/16/everton-ownership-review",
        "2026-11-16T09:10:00+00:00",
        "An ownership review at Everton has concluded with a new board appointed, "
        "the club's majority shareholder said in a statement on Monday.",
        "The Guardian", "S04"),

    # 4 纪律与裁判（低可信源 + 一线源）
    _it("Arsenal lose appeal against Dowman red card",
        "https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6",
        "2026-11-16T09:30:00+00:00",
        "Arsenal have failed in their attempt to overturn the red card shown to "
        "Ethan Dowman, the independent regulatory commission confirmed.", "BBC", "S05"),
    _it("Arsenal fury as Dowman ban is upheld",
        "https://www.thesun.co.uk/sport/football/31000999/arsenal-dowman-ban/",
        "2026-11-16T10:30:00+00:00",
        "Arsenal are understood to be furious after the panel refused to overturn "
        "the midfielder's ban, sources said.", "The Sun", "S06"),

    # 5 伤病（单源，含严重性词）
    _it("Chelsea confirm Palmer out for six weeks with hamstring injury",
        "https://www.chelseafc.com/en/news/article/palmer-injury-update",
        "2026-11-16T10:00:00+00:00",
        "Chelsea have confirmed that Cole Palmer will be out for around six weeks "
        "after suffering a hamstring injury in training.", "Chelsea FC", "S07"),

    # 6 多来源重复报道（同一事件、第三条为转载措辞相同）
    _it("Liverpool team news: two returns for Anfield trip",
        "https://www.bbc.co.uk/sport/football/articles/liverpool-team-news",
        "2026-11-16T11:00:00+00:00",
        "Liverpool welcome back two senior players for the weekend fixture at "
        "Anfield, the manager confirmed at his pre-match briefing.", "BBC", "S08"),
    _it("Liverpool team news: two returns for Anfield trip",
        "https://www.liverpoolecho.co.uk/sport/football/liverpool-team-news",
        "2026-11-16T11:10:00+00:00",
        "Liverpool welcome back two senior players for the weekend fixture at "
        "Anfield, the manager confirmed at his pre-match briefing.",
        "Liverpool Echo", "S09"),

    # 7 来源冲突（同一主体同一类型，肯定 vs 否定）
    #    注：这一对是经实测确认能触发 CONFLICTING 的措辞。之前用
    #    "deny reports of ... overhaul" vs "confirm ... overhaul" 试过，
    #    但两条未被判为同事件，冲突检测不到（见 RUN-02 F-C4）。
    _it("Newcastle deny reports of training ground overhaul",
        "https://www.skysports.com/football/news/11095/13300071/newcastle-deny",
        "2026-11-16T11:20:00+00:00",
        "Newcastle United have denied reports that the club is planning an overhaul "
        "of its training ground facilities.", "Sky Sports", "S10"),
    _it("Chelsea sack head coach after run of defeats",
        "https://www.bbc.co.uk/sport/football/articles/chelsea-sack",
        "2026-11-16T11:40:00+00:00",
        "Chelsea have sacked their head coach following a run of poor results, "
        "the club confirmed on Monday afternoon.", "BBC", "S11"),
    _it("Chelsea deny sacking head coach",
        "https://www.skysports.com/football/news/11095/13300081/chelsea-deny",
        "2026-11-16T11:45:00+00:00",
        "Chelsea have denied reports that their head coach has been sacked, "
        "describing the claims as without foundation.", "Sky Sports", "S12"),
]

# 覆盖矩阵：证明七类都有人管，不是随口说"覆盖了"
COVERAGE = {
    "官方重大公告": ["S01"],
    "转会与合同": ["S02", "S03"],
    "俱乐部商业与权力": ["S04"],
    "纪律与裁判": ["S05", "S06"],
    "伤病与比赛": ["S07", "S08"],
    "多来源重复报道": ["S08", "S09"],
    "来源冲突": ["S11", "S12"],
}


def by_fixture(fid: str) -> dict:
    for s in SAMPLES:
        if s["fixture_id"] == fid:
            return s
    raise KeyError(f"未知 fixture_id: {fid}")


def fixture_ids() -> list[str]:
    return [s["fixture_id"] for s in SAMPLES]
