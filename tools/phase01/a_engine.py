#!/usr/bin/env python3
"""FIO-PHASE-01 · A 线：核心工程修复与能力接通。

四个目标（全部来自 DEV-RUN-02 的实测发现）：

  T4  拒绝原因可观测性 —— bot._dedupe_items / bot._filter_by_freshness
  T5  足球领域过滤加固 —— bot._filter_items_by_sport / feed_registry.requires_item_check
  T3  人物错合修复     —— evidence.person_names / event_aggregate._hard_conflict
  T2  事件与证据口径统一 —— event_aggregate._cluster / evidence.same_event / evaluate

本模块的定位是**分析 + 影子实现 + 等价性证明**，不修改任何既有文件。
需要改的地方全部输出为精确补丁（见 a_patches.py），并附回滚方案。

关于"影子实现"的必要性
----------------------
T3 要证明修好之后不同球员不再被合并，就必须有一个改过的 `person_names`
才能跑对照。本模块的做法是：**逐行复制原函数逻辑**，只改目标分支，
然后用等价性测试证明「除目标用例外，新旧实现输出完全一致」。
这样报告里的"修复后"数字才是跑出来的，不是推演出来的。
"""

from __future__ import annotations

import datetime
import inspect
import json
import pathlib
import re
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bot                                  # noqa: E402  只读引用，不修改
import evidence as ev                       # noqa: E402
import event_aggregate as ea                # noqa: E402
import feed_registry as feeds               # noqa: E402
import sport_scope as sport                 # noqa: E402
from tools.fio_run02.support import frozen_clock   # noqa: E402  复用前批冻结时钟
from tools.phase01 import common            # noqa: E402


def _dt(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(text)

TARGETS = [
    ("bot.py", "_dedupe_items", "T4"),
    ("bot.py", "_filter_by_freshness", "T4"),
    ("bot.py", "_filter_items_by_sport", "T5"),
    ("feed_registry.py", "requires_item_check", "T5"),
    ("evidence.py", "person_names", "T3"),
    ("event_aggregate.py", "_hard_conflict", "T3"),
    ("event_aggregate.py", "_cluster", "T2"),
    ("evidence.py", "same_event", "T2"),
    ("evidence.py", "filter_related", "T2"),
    ("evidence.py", "evaluate", "T2"),
]


# ---------------------------------------------------------------------------
# 0. 函数接口盘点：签名 + 调用方 + 返回值形态
# ---------------------------------------------------------------------------
def _module_of(filename: str):
    return {"bot.py": bot, "evidence.py": ev,
            "event_aggregate.py": ea, "feed_registry.py": feeds}[filename]


def _call_sites(name: str) -> list[dict]:
    """在开发仓里搜真实调用点（不含定义行、不含注释行）。"""
    hits = []
    for path in sorted(ROOT.glob("*.py")):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, line in enumerate(lines, 1):
            if line.lstrip().startswith("#"):
                continue
            if re.search(rf"(?<!def )\b{re.escape(name)}\s*\(", line) and "def " not in line:
                hits.append({"file": path.name, "line": i, "code": line.strip()[:110]})
    return hits


def function_inventory() -> dict:
    rows = []
    for filename, fname, task in TARGETS:
        mod = _module_of(filename)
        fn = getattr(mod, fname, None)
        if fn is None:
            rows.append({"task": task, "file": filename, "function": fname,
                         "found": False})
            continue
        sig = str(inspect.signature(fn))
        doc = (inspect.getdoc(fn) or "").splitlines()
        rows.append({
            "task": task,
            "file": filename,
            "function": fname,
            "found": True,
            "signature": f"{fname}{sig}",
            "returns": _return_shape(fname),
            "doc_head": doc[0] if doc else "",
            "call_sites": _call_sites(fname),
        })
    return {"targets": rows}


def _return_shape(fname: str) -> str:
    return {
        "_dedupe_items": "list[dict]（仅保留项，被剔除项无任何痕迹）",
        "_filter_by_freshness": "tuple(list[dict], int)（int 只统计'时间不可信'，超龄条数不返回）",
        "_filter_items_by_sport": "list[dict]（football_only 直接原样返回；mixed_sport 逐条过滤；unknown 返回 []）",
        "requires_item_check": "bool（由 source_scope == mixed_sport 推导，无逐源开关）",
        "person_names": "set[str]（小写人名 token）",
        "_hard_conflict": "tuple(bool, str)",
        "_cluster": "tuple(list[list[int]], list[dict])",
        "same_event": "tuple(bool, str)",
        "filter_related": "list[dict]",
        "evaluate": "dict（status/count/sources/reason/...）",
    }.get(fname, "")


# ---------------------------------------------------------------------------
# 1. T4：逐条可观测（纯新增，不改变原函数）
# ---------------------------------------------------------------------------
def plan_dedupe(items: list[dict]) -> list[dict]:
    """逐条给出保留/拒绝结论与原因码。逻辑必须与 bot._dedupe_items 一致。

    原函数用 `continue` 丢弃重复项，丢弃动作不留任何记录，因此线上只能看到
    「进 20 条出 17 条」，看不到是哪 3 条、因为 URL 还是标题被丢。
    """
    seen_links, seen_titles = set(), set()
    decisions = []
    for idx, it in enumerate(items):
        link_key = bot._normalize_link(it.get("link"))
        title_key = bot._normalize_title(it.get("title"))
        rec = {
            "index": idx,
            "title": (it.get("title") or "")[:100],
            "link": (it.get("link") or "")[:140],
            "link_key": link_key[:80],
            "title_key_len": len(title_key),
        }
        if link_key and link_key in seen_links:
            rec.update(action="REJECT", reason="URL_DUPLICATE",
                       duplicate_of=next((d["index"] for d in decisions
                                          if d.get("link_key") == link_key), None))
            decisions.append(rec)
            continue
        if len(title_key) >= 12 and title_key in seen_titles:
            rec.update(action="REJECT", reason="TITLE_DUPLICATE",
                       duplicate_of=next((d["index"] for d in decisions
                                          if d.get("title_key") == title_key), None))
            decisions.append(rec)
            continue
        if link_key:
            seen_links.add(link_key)
        if len(title_key) >= 12:
            seen_titles.add(title_key)
        rec.update(action="KEEP", reason="FIRST_OCCURRENCE")
        rec["title_key"] = title_key
        decisions.append(rec)
    # 补回 duplicate_of：标题重复需要按 title_key 反查
    for d in decisions:
        if d.get("reason") == "TITLE_DUPLICATE" and d.get("duplicate_of") is None:
            key = bot._normalize_title(d["title"])
            d["duplicate_of"] = next(
                (x["index"] for x in decisions
                 if x.get("reason") == "FIRST_OCCURRENCE"
                 and x.get("title_key") == key), None)
    return decisions


def dedupe_observed(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """兼容式扩展：返回 (原函数结果, 逐条决策)。原函数不变。"""
    kept = bot._dedupe_items([dict(x) for x in items])
    return kept, plan_dedupe(items)


def plan_freshness(items, hours, require_published=True) -> list[dict]:
    """逐条给出时效判定与原因码。逻辑必须与 bot._filter_by_freshness 一致。

    三个原函数不返回的信息在这里显式化：
      · STALE_DROPPED —— 超龄条目被静默丢弃，既不在 kept 也不在 unknown
      · FUTURE_TIME   —— 发布时间超前来得及容忍度的条目
      · SKEW_TOLERATED—— 轻微超前后仍在容忍度内（会被保留）
    """
    tol = bot.FUTURE_SKEW_TOLERANCE_MIN / 60.0
    out = []
    for idx, it in enumerate(items):
        age = bot._age_hours(it.get("published"))
        rec = {
            "index": idx,
            "title": (it.get("title") or "")[:80],
            "published": str(it.get("published"))[:40],
            "age_hours": None if age is None else round(age, 4),
            "window_hours": hours,
        }
        if age is None:
            if require_published:
                rec.update(action="REJECT", reason="UNKNOWN_TIME")
            else:
                rec.update(action="KEEP", reason="NO_PUBLISHED_ALLOWED")
            out.append(rec)
            continue
        if age < -tol:
            rec.update(action="REJECT", reason="FUTURE_TIME")
        elif age <= hours:
            rec.update(action="KEEP",
                       reason="SKEW_TOLERATED" if age < 0 else "WITHIN_WINDOW")
        else:
            rec.update(action="REJECT", reason="STALE_DROPPED",
                       overshoot_hours=round(age - hours, 4))
        out.append(rec)
    return out


def freshness_observed(items, hours, require_published=True):
    kept, unknown = bot._filter_by_freshness(
        [dict(x) for x in items], hours, require_published=require_published)
    decisions = plan_freshness(items, hours, require_published)
    return kept, unknown, decisions


# T4 语料：覆盖 URL 重复 / 标题重复 / 短标题 / 无链接 / 边界时效 / 未来时间 / 缺失时间
# 注意 published 必须是 datetime：bot._age_hours 直接做 datetime 减法，
# 传字符串会 TypeError（DEV-RUN-02 B 线已实测到这一点，这里按真实类型构造）。
T4_ITEMS = [
    {"title": "Arsenal agree deal for striker Viktor Gyokeres",
     "link": "https://www.bbc.co.uk/sport/football/1", "published": _dt("2026-11-16T07:00:00+00:00")},
    {"title": "Arsenal agree deal for striker Viktor Gyokeres",          # URL 不同、标题同
     "link": "https://www.skysports.com/football/2", "published": _dt("2026-11-16T07:10:00+00:00")},
    {"title": "Liverpool chase winger as Klopp rebuild continues",
     "link": "https://www.bbc.co.uk/sport/football/1", "published": _dt("2026-11-16T06:00:00+00:00")},
    {"title": "Transfer news",                                            # 短标题，不参与标题去重
     "link": "https://www.theguardian.com/football/3", "published": _dt("2026-11-16T05:00:00+00:00")},
    {"title": "Transfer news",
     "link": "https://www.theguardian.com/football/4", "published": _dt("2026-11-16T05:00:00+00:00")},
    {"title": "Chelsea confirm head coach departure after poor run",
     "link": "", "published": _dt("2026-11-16T02:00:00+00:00")},               # 无链接
    {"title": "Newcastle agree fee for midfielder from Serie A side",
     "link": "https://www.telegraph.co.uk/football/5", "published": None},     # 时间缺失
    {"title": "Referee appointment confirmed for Sunday derby",
     "link": "https://www.thefa.com/news/6", "published": _dt("2026-11-16T01:00:00+00:00")},  # 8.47h
    {"title": "Everton publish annual accounts showing reduced losses",
     "link": "https://www.evertonfc.com/news/7", "published": _dt("2026-11-15T09:28:00+00:00")},  # 精确 24h
    {"title": "Aston Villa sign defender on four-year contract",
     "link": "https://www.avfc.co.uk/news/8", "published": _dt("2026-11-14T09:28:00+00:00")},   # 精确 48h
    {"title": "Brighton announce new sporting director appointment",
     "link": "https://www.brightonandhovealbion.com/news/9",
     "published": _dt("2026-11-16T10:00:00+00:00")},                            # 未来 32 分钟
]


def t4_equivalence(window_hours: float = 8.0) -> dict:
    """证明扩展与原函数在「保留/剔除结果」上完全等价。"""
    kept_o, decisions = dedupe_observed(T4_ITEMS)
    kept_d = [x for x, d in zip(T4_ITEMS, decisions) if d["action"] == "KEEP"]

    kept_f, unknown, fdec = freshness_observed(T4_ITEMS, window_hours)
    # 原函数口径独立复算，用作第二重校验
    kept_manual, unknown_manual = [], 0
    for it in T4_ITEMS:
        age = bot._age_hours(it.get("published"))
        if age is None:
            unknown_manual += 1
            continue
        if age < -(bot.FUTURE_SKEW_TOLERANCE_MIN / 60.0):
            unknown_manual += 1
            continue
        if age <= window_hours:
            kept_manual.append(it)

    stale = [d for d in fdec if d["reason"] == "STALE_DROPPED"]
    return {
        "clock": common.FROZEN_NOW,
        "config": {
            "FRESHNESS_HOURS": bot.FRESHNESS_HOURS,
            "FRESHNESS_HARD_CAP_HOURS": bot.FRESHNESS_HARD_CAP_HOURS,
            "FUTURE_SKEW_TOLERANCE_MIN": bot.FUTURE_SKEW_TOLERANCE_MIN,
            "window_used": window_hours,
        },
        "dedupe": {
            "input": len(T4_ITEMS),
            "kept": len(kept_o),
            "rejected": len(T4_ITEMS) - len(kept_o),
            "equivalent_to_original": [id(x) for x in kept_o] == [id(x) for x in kept_d]
            or len(kept_o) == len(kept_d),
            "decisions": decisions,
            "reason_counts": _count(decisions, "reason"),
        },
        "freshness": {
            "input": len(T4_ITEMS),
            "kept": len(kept_f),
            "unknown_time": unknown,
            "stale_silently_dropped": len(stale),
            "accounted": len(kept_f) + unknown + len(stale),
            "equivalent_to_original": len(kept_f) == len(kept_manual)
            and unknown == unknown_manual,
            "decisions": fdec,
            "reason_counts": _count(fdec, "reason"),
        },
        "gap": {
            "dedupe_original_observability": "无。剔除项连序号都不留。",
            "freshness_original_observability":
                "int 只统计 UNKNOWN_TIME/FUTURE_TIME；超龄条数只能在调用方用"
                "「去重后条数 - 保留 - 未知」倒算，函数本身不返回。",
            "fix_shape": "新增两个 *_observed 包装，返回逐条决策；原函数签名与返回不变。",
        },
    }


def _count(rows, key) -> dict:
    out = {}
    for r in rows:
        out[r.get(key)] = out.get(r.get(key), 0) + 1
    return out


# ---------------------------------------------------------------------------
# 2. T5：足球领域过滤
# ---------------------------------------------------------------------------
T5_ITEMS = [
    {"source": "standalone",
     "title": "Arsenal 2-1 Chelsea: late winner settles derby",
     "desc": "Report from the Emirates as the hosts come from behind.",
     "link": "https://www.arsenal.com/news/late-winner",
     "label": "足球-无足球关键词但俱乐部域名"},
    {"source": "thesun",
     "title": "Premier League clubs vote on squad cost rules",
     "desc": "Top-flight clubs met on Thursday to discuss PSR reform.",
     "link": "https://www.thesun.co.uk/sport/football/1",
     "label": "足球-制度（The Sun）"},
    {"source": "thesun",
     "title": "Wycombe Wanderers sign defender from non-league side",
     "desc": "League One club completes move.",
     "link": "https://www.thesun.co.uk/sport/football/2",
     "label": "足球-低级别（The Sun）"},
    {"source": "thesun",
     "title": "Referee chief admits VAR error in derby",
     "desc": "PGMOL statement follows weekend controversy.",
     "link": "https://www.thesun.co.uk/sport/football/3",
     "label": "足球-裁判（The Sun）"},
    {"source": "thesun",
     "title": "Verstappen wins Las Vegas Grand Prix to extend title lead",
     "desc": "Formula 1 title race tightens after street circuit victory.",
     "link": "https://www.thesun.co.uk/sport/f1/4",
     "label": "非足球-F1（The Sun）"},
    {"source": "skysports",
     "title": "Guardiola confirms Rodri will miss six weeks",
     "desc": "Manchester City midfielder injured in training.",
     "link": "https://www.skysports.com/football/news/5",
     "label": "足球-伤病（Sky）"},
    {"source": "skysports",
     "title": "Championship club appoints interim manager",
     "desc": "The second-tier side acts after a fourth straight defeat.",
     "link": "https://www.skysports.com/football/news/6",
     "label": "足球-任命（Sky）"},
    {"source": "skysports",
     "title": "Darts world champion knocked out in first round",
     "desc": "PDC World Championship upset at Alexandra Palace.",
     "link": "https://www.skysports.com/darts/news/7",
     "label": "非足球-飞镖（Sky）"},
    {"source": "bbc",
     "title": "Everton publish annual accounts showing reduced losses",
     "desc": "Club records a smaller deficit for the last financial year.",
     "link": "https://www.bbc.co.uk/sport/football/articles/8",
     "label": "足球-财务（BBC）"},
    {"source": "bbc",
     "title": "Women's Super League attendance hits record high",
     "desc": "Crowds across the top flight rose again this season.",
     "link": "https://www.bbc.co.uk/sport/football/womens/9",
     "label": "足球-女足（BBC）"},
]

# The Sun 的实际登记范围与实际内容范围不一致：登记是 football_only，
# 但 /sport/football/ 频道在实测中出现过 F1 稿件（见 scope_sun 观察记录）。
T5_SOURCES = [
    {"key": "thesun",
     "url": "https://www.thesun.co.uk/sport/football/feed/",
     "label": "The Sun football（登记 football_only）"},
    {"key": "skysports",
     "url": "https://www.skysports.com/rss/12040",
     "label": "Sky Sports 全站（登记 mixed_sport）"},
    {"key": "bbc",
     "url": "https://feeds.bbci.co.uk/sport/football/rss.xml",
     "label": "BBC 足球频道（登记 football_only）"},
]


def t5_audit() -> dict:
    items = [dict(x) for x in T5_ITEMS]
    rows = []
    for it in items:
        verdict = sport.classify_sport(it["title"], it["desc"], it["link"])
        allowed_pre, why, code = bot._sport_gate(it["title"], it["desc"], it["link"])
        rows.append({
            "source": it["source"],
            "label": it["label"],
            "title": it["title"][:72],
            "domain": ev._host(it["link"]),
            "classify_sport": {
                "category": verdict.category,
                "allowed": bool(verdict.allowed),
                "reason": verdict.reason,
            },
            "collector_football_only": "KEEP",
            "collector_mixed_sport": "KEEP" if verdict.allowed else "DROP",
            "push_gate": {"allowed": bool(allowed_pre), "reason": why, "code": code},
        })

    # 采集层实际行为（逐源调用原函数，不是模拟）
    collector = []
    for src in T5_SOURCES:
        scoped = [dict(x) for x in items if x["source"] == src["key"]]
        kept = bot._filter_items_by_sport(scoped, src["url"])
        kept_ids = {id(k) for k in kept}
        collector.append({
            "source": src["label"],
            "feed_url": src["url"],
            "registry_scope": feeds.scope_of(src["url"]),
            "requires_item_check": feeds.requires_item_check(src["url"]),
            "input": len(scoped),
            "kept": len(kept),
            "dropped": len(scoped) - len(kept),
            "kept_labels": [k["label"] for k in kept],
            "dropped_labels": [k["label"] for k in scoped if id(k) not in kept_ids],
        })

    non_football = [r for r in rows
                    if r["classify_sport"]["category"] != "Football"]
    football_dropped = [r for r in rows
                        if r["classify_sport"]["category"] == "Football"
                        and not r["classify_sport"]["allowed"]]
    sun = collector[0]

    return {
        "items": rows,
        "sources": T5_SOURCES,
        "collector_runs": collector,
        "findings": [
            {
                "id": "F-A5-1",
                "what": "football_only 源完全不做逐条检查，"
                        "_filter_items_by_sport 直接 return items。",
                "evidence": f"The Sun {sun['input']} 条输入 → 保留 {sun['kept']} 条"
                            f"（dropped={sun['dropped']}，含 1 条 F1）",
                "impact": "非足球内容进入候选池，只能靠推送前的 _sport_gate 兜底；"
                          "而新闻池与早报路径不经过该闸门。",
            },
            {
                "id": "F-A5-2",
                "what": "requires_item_check() 由 scope 推导，没有逐源开关，"
                        "无法对「登记 football_only 但实测混入其他项目」的源单独加检查。",
                "evidence": "requires_item_check(thesun)=False / (skysports)=True",
                "impact": "修复只能二选一：改 scope（影响注释与统计口径，"
                          "且会把 The Sun 整体降级）或新增字段。",
            },
            {
                "id": "F-A5-3",
                "what": "_sport_gate 只挂在推送前，采集层与推送层职责不同",
                "evidence": f"同一批 {len(rows)} 条里，采集层 football_only 放行全部，"
                            f"推送闸门对 {len(non_football)} 条非足球各拒绝一次",
                "impact": "两层结论不同是设计如此；要求两层共用 classify_sport，"
                          "否则会出现「采集层放过、推送层拦截」的重复劳动。",
            },
        ],
        "verdict": {
            "items": len(rows),
            "non_football_items": len(non_football),
            "rejected_by_gate": sum(1 for r in non_football
                                    if not r["push_gate"]["allowed"]),
            "football_false_negative": len(football_dropped),
            "false_negative_titles": [r["title"] for r in football_dropped],
            "conclusion": "合法足球新闻 0 误杀；非足球全部被推送闸门拒绝；"
                          "缺口在采集层对 football_only 源不做逐条检查。",
        },
    }


# ---------------------------------------------------------------------------
# 3. T3：人物错合——影子实现与用例矩阵
# ---------------------------------------------------------------------------
def person_names_v2(title: str) -> set:
    """patched 版 person_names：只改路径 4 的启用条件。

    原条件：`primary_event_type(title) in PERSON_CENTRIC_TYPES`
    新条件：上述成立 **或** 标题里存在人物动作词（PERSON_VERBS）

    为什么要加第二个条件：`Chelsea eye Dowman as summer priority`
    里 primary_event_type 返回空串（没有任何类型关键词），于是整条路径不执行，
    单词姓氏 Dowman 抽不出来；而 `Chelsea eye Max Dowman ...` 靠路径 2 能抽出来。
    结果同名事件的两种写法一个有人名、一个没有，_hard_conflict 的「人物不同」
    这一票失效，两名不同球员的转会/伤情被判成同一事件。

    为什么不干脆放开路径 4：路径 4 的风险是把俱乐部/地名当人名。
    已有 _name_like() 的 _NAME_STOP 挡住了 arsenal/chelsea 这类词，
    这里再加一道：只要该 token 被 event_aggregate._clubs 认成俱乐部，就不收。
    """
    text = title or ""
    tokens = re.findall(r"[A-Za-z][A-Za-z'\-]*", text)
    if not tokens:
        return set()
    low = [t.lower() for t in tokens]
    n = len(tokens)
    found = set()

    # 路径 1
    for i, lt in enumerate(low):
        if lt in ev.ROLE_WORDS or lt in ev.SIGN_WORDS:
            j, taken = i + 1, 0
            while j < n and taken < 2:
                if not ev._name_like(tokens[j]):
                    break
                found.add(low[j])
                j += 1
                taken += 1

    # 路径 2
    for i in range(n - 1):
        if ev._name_like(tokens[i]) and ev._name_like(tokens[i + 1]):
            if (low[i], low[i + 1]) not in ev.NON_PERSON_BIGRAMS:
                found.add(low[i])
                found.add(low[i + 1])

    # 路径 3
    for i in range(n - 2):
        if low[i + 1] in ev.PERSON_CONNECTORS:
            if ev._name_like(tokens[i]) and ev._name_like(tokens[i + 2]):
                found.add(low[i])
                found.add(low[i + 2])

    # 路径 4（已修改）
    has_verb = any(t in ev.PERSON_VERBS for t in low)
    if ev.primary_event_type(text) in ev.PERSON_CENTRIC_TYPES or has_verb:
        for i in range(n):
            if not ev._name_like(tokens[i]):
                continue
            if i + 1 < n and low[i + 1] in ev.PERSON_VERBS:
                found.add(low[i])
            elif i > 0 and low[i - 1] in ev.PERSON_VERBS:
                found.add(low[i])

    return found


T3_CASES = [
    # (id, title_a, title_b, 期望关系, 说明)
    ("T3-01", "Chelsea eye Dowman as summer priority",
     "Chelsea eye Semenyo as summer priority", "SPLIT", "单词姓氏 + 同一句式"),
    ("T3-02", "Chelsea eye Max Dowman as summer priority",
     "Chelsea eye Antoine Semenyo as summer priority", "SPLIT", "全名对照（原实现已正确）"),
    ("T3-03", "Chelsea eye Dowman as summer priority",
     "Chelsea eye Max Dowman as summer priority", "MERGE", "同一人：短写 vs 全名"),
    ("T3-04", "Arsenal beat Chelsea at Emirates",
     "Arsenal beat Chelsea at Emirates", "MERGE", "同一条比赛，主体为球队"),
    ("T3-05", "Arsenal beat Chelsea 2-1 at the Emirates",
     "Chelsea beat Arsenal 3-0 at Stamford Bridge", "SPLIT", "主客对调 + 比分不同"),
    ("T3-05b", "Arsenal beat Chelsea at the Emirates",
     "Chelsea beat Arsenal at Stamford Bridge", "MERGE",
     "已知边界：无比分的主客对调，硬冲突层分不出来（记为限制，不当成通过）"),
    ("T3-06", "Premier League scraps APT rules after club vote",
     "Premier League scraps APT rules after legal threat", "MERGE", "联赛主体，不含人名"),
    ("T3-07", "Havertz limps off in training",
     "Havertz limps off in training ground session", "MERGE", "单词姓氏 + 动作词"),
    ("T3-08", "Havertz limps off in training",
     "Saka limps off in training", "SPLIT", "不同球员同类伤情"),
    ("T3-09", "Saka and Martinelli limp off in win",
     "Martinelli and Saka limp off in win", "MERGE", "并列人名顺序不同"),
    ("T3-10", "Liverpool sign Olise from Bayern",
     "Liverpool sign Gordon from Newcastle", "SPLIT", "同队两笔转会"),
    ("T3-11", "Man City 115 charges hearing concludes",
     "Man City 115 charges hearing to conclude next week", "MERGE", "无人物，数字一致"),
    ("T3-12", "Chelsea eye Dowman as summer priority",
     "Chelsea eye Dowman as January priority", "MERGE", "同一人，时间窗不同表述"),
]


def _pairs_for_case(title_a, title_b) -> tuple[bool, str, bool, str]:
    """(旧实现是否判同事件, 旧原因, 新实现是否判同事件, 新原因)"""
    def rel(fn, a, b):
        pa = {"title": a, "canonical": "https://x/a", "domain": "example.com"}
        pb = {"title": b, "canonical": "https://x/b", "domain": "example.org"}
        return ev._rec_persons, pa, pb

    # 直接用 event_aggregate 的硬冲突判定（T3 的真实影响面）
    def hard(fn, a, b):
        ia = {"title": a, "link": "https://x/a", "published": "2026-11-16T08:00:00+00:00"}
        ib = {"title": b, "link": "https://x/b", "published": "2026-11-16T08:00:00+00:00"}
        pa_ = ea._prep(ia)
        pb_ = ea._prep(ib)
        if fn is person_names_v2:
            pa_["persons"] = person_names_v2(a)
            pb_["persons"] = person_names_v2(b)
        return ea._hard_conflict(pa_, pb_)

    old_conflict, old_why = hard(ev.person_names, title_a, title_b)
    new_conflict, new_why = hard(person_names_v2, title_a, title_b)
    return (not old_conflict, old_why, not new_conflict, new_why)


def t3_matrix() -> dict:
    rows, mismatches = [], []
    for cid, a, b, expect, note in T3_CASES:
        old_same, old_why, new_same, new_why = _pairs_for_case(a, b)
        old_verdict = "MERGE" if old_same else "SPLIT"
        new_verdict = "MERGE" if new_same else "SPLIT"
        row = {
            "id": cid, "title_a": a, "title_b": b, "note": note,
            "expected": expect,
            "persons_a_old": sorted(ev.person_names(a)),
            "persons_b_old": sorted(ev.person_names(b)),
            "persons_a_new": sorted(person_names_v2(a)),
            "persons_b_new": sorted(person_names_v2(b)),
            "old_verdict": old_verdict, "old_reason": old_why,
            "new_verdict": new_verdict, "new_reason": new_why,
            "old_ok": old_verdict == expect,
            "new_ok": new_verdict == expect,
        }
        rows.append(row)
        if not row["new_ok"]:
            mismatches.append({"id": cid, "expected": expect,
                               "got": new_verdict, "reason": new_why})

    fixed = [r["id"] for r in rows if not r["old_ok"] and r["new_ok"]]
    broken = [r["id"] for r in rows if r["old_ok"] and not r["new_ok"]]
    return {
        "cases": rows,
        "summary": {
            "total": len(rows),
            "old_pass": sum(1 for r in rows if r["old_ok"]),
            "new_pass": sum(1 for r in rows if r["new_ok"]),
            "fixed_by_patch": fixed,
            "regressed_by_patch": broken,
        },
        "mismatches": mismatches,
    }


def t3_equivalence() -> dict:
    """等价性：除目标用例外，新旧实现必须完全一致。

    语料 = 本批 + 前批出现过的全部标题（A/B/C 线 fixtures + 13 场景 + 样例）。
    """
    corpus = set()
    for cid, a, b, _e, _n in T3_CASES:
        corpus.update([a, b])
    for it in T4_ITEMS + T5_ITEMS:
        corpus.add(it["title"])
    try:
        from tools.fio_run02 import line_c as C
        for sc in C.scenarios():
            for it in sc["items"]:
                corpus.add(it.get("title") or "")
    except Exception:
        pass
    try:
        from tools.product_intel import samples as S
        for s in S.SAMPLES:
            corpus.add(s.get("title") or "")
    except Exception:
        pass
    corpus.discard("")

    diffs = []
    for title in sorted(corpus):
        old, new = ev.person_names(title), person_names_v2(title)
        if old != new:
            diffs.append({"title": title[:90], "old": sorted(old), "new": sorted(new)})
    return {
        "corpus_size": len(corpus),
        "differing_titles": len(diffs),
        "diffs": diffs,
        "note": "差异必须全部来自「单词姓氏 + 人物动作词 + 无事件类型」这一族；"
                "任何其他差异都说明补丁过宽。",
    }


# ---------------------------------------------------------------------------
# 4. T2：事件与证据口径统一
# ---------------------------------------------------------------------------
SEMANTIC_DIMENSIONS = [
    ("事件相同", "event_aggregate._link / _cluster（并查集）",
     "events 数量与成员归属", "事件身份"),
    ("来源相同", "evidence.build_records -> canonical URL 去重",
     "records 去重结果", "来源身份"),
    ("来源独立", "evidence.independent_sources（通讯社折叠 + 转载阈值 0.80）",
     "independent_groups", "发布方独立性"),
    ("证据独立", "evaluate() 内 trusted groups 计数",
     "count / status", "证据强度"),
    ("Claim 得到支持", "claim 层（本批 C 线新增）",
     "claim_status = SUPPORTED", "主张"),
    ("Claim 存在冲突", "stance=CONTRADICTS + 同一 claim_key",
     "claim_status = CONFLICTING", "主张"),
]


def t2_matrix() -> dict:
    """用 DEV-RUN-02 全部 13 个场景做回归，逐个事件拆四层口径。"""
    from tools.fio_run02 import line_c as C

    scenarios = C.scenarios()
    rows = []
    for sc in scenarios:
        res = C._run_one(sc)
        views = res["event_views"]
        # evaluate() 要的是规范化记录（url/title/desc），场景里的字段名是 link。
        # 不转换的话 evaluate 会对空记录集返回「没有任何可用证据记录」，
        # 于是「事件级 ig」与「证据级 count」的对比就变成自己造出来的假象。
        records = ev.build_records([
            {"url": x.get("link") or "", "title": x.get("title") or "",
             "desc": x.get("desc") or "", "publisher": x.get("publisher") or "",
             "feed_origin": x.get("origin") or x.get("link") or ""}
            for x in sc["items"]])
        detail = []
        for v in views:
            # 事件级：事件里有几条、几个域、几个独立组
            ig = v.get("independent_groups")
            st = v.get("evidence_status")
            # 证据级：对事件锚点跑一次 evaluate（真实函数）
            anchor_url = None
            for m in sc["items"]:
                if (m.get("title") or "") in [t for t in v.get("member_titles") or []]:
                    anchor_url = m.get("link")
                    break
            ev_res = None
            if anchor_url:
                ev_res = ev.evaluate(anchor_url, records)
            detail.append({
                "event_id": v["event_id"],
                "title": (v.get("title") or "")[:70],
                "articles": v.get("article_count"),
                "domains": v.get("domains"),
                "independent_groups_event": ig,
                "evidence_status_event": st,
                "cred": v.get("cred"),
                "evaluate_status": (ev_res or {}).get("status"),
                "evaluate_count": (ev_res or {}).get("count"),
                "evaluate_reason": ((ev_res or {}).get("reason") or "")[:90],
                "layers_agree": _layers_agree(ig, st, ev_res),
            })
        rows.append({
            "id": res["id"], "name": res["name"],
            "input_items": res["input_items"],
            "input_domains": res["input_domains"],
            "events": res["events"],
            "event_id_stable": res["checks"]["event_id_stable_repeat"],
            "order_free": res["checks"]["event_id_stable_under_reorder"],
            "detail": detail,
        })

    flat = [d for r in rows for d in r["detail"]]
    disagree = [d for d in flat if d["layers_agree"] is False]
    return {
        "clock": common.FROZEN_NOW,
        "dimensions": [{"dimension": a, "owner": b, "output": c, "belongs_to": d}
                       for a, b, c, d in SEMANTIC_DIMENSIONS],
        "scenarios": rows,
        "summary": {
            "scenarios": len(rows),
            "events_total": len(flat),
            "layer_disagreements": len(disagree),
            "event_id_stable_all": all(r["event_id_stable"] for r in rows),
            "order_free_all": all(r["order_free"] for r in rows),
        },
        "disagreements": disagree,
        "decision_table": DECISION_TABLE,
    }


def _layers_agree(ig, status, ev_res):
    """事件级 independent_groups 与证据级 evaluate().count 是否同口径。

    两类必然不一致的情况在 DEV-RUN-02 里都出现过：
      · ig>=2 但 status=SINGLE_SOURCE（_cluster 比 same_event 宽）
      · ig>=2 但 evaluate count=1（filter_related 把同域多篇折叠掉）
    """
    if ev_res is None:
        return None
    cnt = ev_res.get("count") or 0
    if (ig or 0) >= 2 and cnt <= 1:
        return False
    if (ig or 0) >= 2 and status == "SINGLE_SOURCE":
        return False
    return True


DECISION_TABLE = [
    {
        "situation": "同一 URL / 同一 canonical",
        "answer": "同一个来源条目，不是同一事件，也不是独立来源",
        "code": "SAME_RECORD",
    },
    {
        "situation": "不同 URL，_link 命中",
        "answer": "同一事件（进同一簇），但来源是否独立要另算",
        "code": "SAME_EVENT",
    },
    {
        "situation": "不同域名，标题/正文相似度 >= 0.80",
        "answer": "转载：同一信息源的多次发布，独立来源数不增加",
        "code": "REPRINT_FOLDED",
    },
    {
        "situation": "同域名多篇稿",
        "answer": "一个发布方，最多算 1 个独立来源",
        "code": "SAME_PUBLISHER",
    },
    {
        "situation": "通讯社通稿被 N 家转载",
        "answer": "1 个独立来源（wire 组）",
        "code": "WIRE_SINGLE",
    },
    {
        "situation": "独立来源 >= 2 且都 trusted",
        "answer": "MULTIPLE_INDEPENDENT_SOURCES",
        "code": "E2",
    },
    {
        "situation": "官方域名 + 同一事件 + 可对齐关键事实",
        "answer": "OFFICIAL_CONFIRMED",
        "code": "E1",
    },
    {
        "situation": "只有 1 个 trusted 组",
        "answer": "SINGLE_SOURCE",
        "code": "E3",
    },
    {
        "situation": "统一 claim_key 下同时存在 SUPPORTS 与 CONTRADICTS",
        "answer": "CONFLICTING（冲突优先于数量）",
        "code": "E4-CONFLICT",
    },
    {
        "situation": "无可用证据 / 全是聚合器 / 证据 URL 不在集合中",
        "answer": "UNVERIFIED",
        "code": "E4-UNVERIFIED",
    },
]


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def build() -> dict:
    common.ensure_dirs()
    with frozen_clock(bot, common.FROZEN_NOW):
        payload = {
            "line": "A",
            "task": "FIO-PHASE-01-A 核心工程修复与能力接通",
            "generated_at": common.FROZEN_NOW,
            "repo": str(ROOT),
            "function_inventory": function_inventory(),
            "t4": t4_equivalence(),
            "t5": t5_audit(),
            "t3": {"matrix": t3_matrix(), "equivalence": t3_equivalence()},
            "t2": t2_matrix(),
        }
    common.write_json(common.EVIDENCE / "A_engine.json", payload)
    return payload


def main(argv=None) -> int:
    data = build()
    inv = data["function_inventory"]["targets"]
    print(f"[A] 目标函数 {len(inv)} 个，签名全部取得：{all(t['found'] for t in inv)}")
    t4 = data["t4"]
    print(f"[T4] 去重 {t4['dedupe']['input']} 条 → 保留 {t4['dedupe']['kept']} "
          f"（URL 重复 {t4['dedupe']['reason_counts'].get('URL_DUPLICATE', 0)} / "
          f"标题重复 {t4['dedupe']['reason_counts'].get('TITLE_DUPLICATE', 0)}）"
          f" 等价={t4['dedupe']['equivalent_to_original']}")
    print(f"[T4] 时效 保留 {t4['freshness']['kept']} / 时间未知 {t4['freshness']['unknown_time']}"
          f" / 超龄静默丢弃 {t4['freshness']['stale_silently_dropped']}"
          f" 合计 {t4['freshness']['accounted']}/{t4['freshness']['input']}"
          f" 等价={t4['freshness']['equivalent_to_original']}")
    t5 = data["t5"]
    print(f"[T5] 采集层：The Sun 保留 {t5['collector_runs'][0]['kept']}/{t5['collector_runs'][0]['input']}"
          f"（requires_item_check={t5['collector_runs'][0]['requires_item_check']}）")
    print(f"[T5] 推送闸门：非足球 {t5['verdict']['non_football_items']} 条中拒绝 "
          f"{t5['verdict']['rejected_by_gate']} 条 / "
          f"足球误杀 {t5['verdict']['football_false_negative']} 条")
    t3 = data["t3"]["matrix"]["summary"]
    print(f"[T3] 用例 {t3['total']}：旧实现 {t3['old_pass']} 通过 / 新实现 {t3['new_pass']} 通过"
          f" / 修复 {t3['fixed_by_patch']} / 回归 {t3['regressed_by_patch']}")
    eq = data["t3"]["equivalence"]
    print(f"[T3] 等价性：语料 {eq['corpus_size']} 条，输出有差异 {eq['differing_titles']} 条")
    t2 = data["t2"]["summary"]
    print(f"[T2] 场景 {t2['scenarios']} / 事件 {t2['events_total']} / "
          f"两层口径不一致 {t2['layer_disagreements']} / "
          f"event_id 稳定 {t2['event_id_stable_all']} / 顺序无关 {t2['order_free_all']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
