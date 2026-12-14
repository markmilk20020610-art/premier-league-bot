"""统一事件同一性判断（FIO-PHASE-02 G 线）。

## 问题：同一个问题有两套答案

    event_aggregate._cluster   —— 四层复合规则 + 并查集，宽松
                                  （相关度、主角、事件族、时间窗，任一命中即连边）
    evidence.same_event        —— 五维逐一过闸（主体/人物/类型/数字/相关度），严格

两条路径分别服务「聚类」和「证据是否同一件事」，实现独立、阈值独立，
于是同一个问题会有两个答案。FIO-PHASE-01 的 T2 矩阵里 13 个场景、
21 个事件中出现 1 例不一致（Rodri 伤情：cluster 合并 2 条，same_event 判 0 条），
根因就是这个结构。

## 解法：一个判定器，三种模式，判定过程留痕

    STRICT   等价于 `same_event`（证据域用，宁漏不误）
    LOOSE    等价于 `_cluster`（聚类域用，宁合不拆）
    UNIFIED  硬冲突否决 → 否则两票任一为真即同一事件

`UNIFIED` 为什么是「或」而不是「与」：
  · 硬冲突（不同人物/俱乐部/比分/低价值内容）是**否决项**，不做例外；
  · 没有硬冲突时，两层任一说「同一件事」都有实在理由——
    LOOSE 看到的是「同主角 + 同事件族 + 时间窗内」，STRICT 看到的是
    「五个维度全过」。取「或」等于取「更宽的合法并集」，
    其代价（偶尔把两件相近的事并成一件）比取「与」的代价
    （把同一件事拆成两件，导致「多源印证」永远不成立）更容易发现和纠正。

## 不静默改判

两种判决不一致的用例会写进 `data/phase02/event_identity_disagreements.jsonl`，
逐条带两层的理由。默认模式仍是 `STRICT`（既有调用方行为零变化），
`UNIFIED` 只在显式指定时生效——**改口径必须是一次有记录的决策，不是一次顺手重构**。
"""

import json
import pathlib

import event_aggregate as ea
import evidence as ev

MODES = ("STRICT", "LOOSE", "UNIFIED")

REGISTRY = pathlib.Path(__file__).resolve().parent / "data" / "phase02" / \
    "event_identity_disagreements.jsonl"

# ==================== 事件族（同义改写归一） ====================
# 为什么需要它：两层的判据都建立在**词面重叠**上。
# "Chelsea sack head coach" 与 "Chelsea part ways with manager" 共享的实词只有
# "Chelsea"，jaccard 低到 0.08，两层都判「不是同一件事」——这是真漏合，
# 而它恰好是新闻里最常见的写法差异（通讯社和俱乐部的用词从来不一致）。
#
# 解法不是降阈值（降了会把 G-11 那种「同队两笔转会」并进来），
# 而是把「说了同一类事」这件事显式建表：同一族 + 同一主体 + 无硬冲突 + 时间窗内
# 才合并。族不同不合并（G-06 伤病 vs 续约），主体不同不合并（G-08），
# 有硬冲突不合并（G-11 不同球员）。
EVENT_FAMILIES = {
    "SACK": ("sack", "sacks", "sacked", "dismiss", "dismisses", "dismissed",
             "axe", "axes", "axed", "part ways", "parted ways", "parts ways",
             "depart", "departs", "departed", "leave", "leaves", "left",
             "relieved of duties", "show the door", "sacking"),
    "APPOINT": ("appoint", "appoints", "appointed", "appointment", "name", "names",
                "named", "unveil", "unveils", "unveiled", "confirm as head coach",
                "new head coach", "new manager", "take charge", "takes charge"),
    "TRANSFER": ("sign", "signs", "signed", "signing", "agree deal",
                 "agreed deal", "agreement", "complete move", "completes move",
                 "join", "joins", "joined", "transfer", "move to", "moves to",
                 "snap up", "land", "lands", "landed"),
    "CONTRACT": ("contract", "new deal", "extension", "extends", "extended",
                 "renew", "renews", "renewed", "tie down", "tied down"),
    "INJURY": ("injury", "injured", "out for", "sidelined", "rule out", "ruled out",
               "fitness", "hamstring", "knee", "ankle", "acl", "surgery"),
    "MATCH": ("beat", "beats", "win", "wins", "won", "draw", "draws", "drew",
              "defeat", "defeats", "thrash", "thrashes", "held", "score", "scores"),
    "DISCIPLINE": ("ban", "bans", "banned", "suspend", "suspends", "suspended",
                   "fine", "fined", "charge", "charged", "red card", "appeal"),
}

# 同一事件的时间窗。超出 36 小时的同类同主体新闻，更可能是下一轮进展，
# 而不是同一件事的另一种措辞。
SAME_EVENT_WINDOW_HOURS = 36


def event_family(title):
    """把标题映射到事件族。返回族名或空串。

    实现上先走 `event_aggregate` 的**事件类型分类器**，分类器给不出类型时
    才退回关键词表。为什么不能只用关键词：同一件事「suspension」与
    「suspended」词形不同，纯子串匹配会漏掉前者，于是同一个事件在
    G 线的第三票里被判成「族不同」而拒绝合并——而 `_cluster` 那边用
    分类器判出了 DISCIPLINE，两层口径就打架了。族判定必须只有一处权威。

    多族命中时取「最强」的一个：SACK > APPOINT > TRANSFER > CONTRACT >
    INJURY > DISCIPLINE > MATCH。顺序不是随手排的——「sack manager and appoint
    interim」这种标题里两者都在，但事件核心是解雇（任命是附带后果）。
    """
    low = (title or "").lower()
    order = ("SACK", "APPOINT", "TRANSFER", "CONTRACT", "INJURY",
             "DISCIPLINE", "MATCH")
    by_keyword = [fam for fam in order
                  if any(k in low for k in EVENT_FAMILIES[fam])]
    try:
        classified = ea._family(ev.primary_event_type(title or ""))
    except Exception:
        classified = ""
    if classified:
        return classified
    return by_keyword[0] if by_keyword else ""


def _hours_apart(a, b):
    ta, tb = ea._parse_ts(a.get("published")), ea._parse_ts(b.get("published"))
    if not ta or not tb:
        return None
    return abs((ta - tb).total_seconds()) / 3600.0


def _paraphrase_same(prep_a, prep_b, item_a, item_b):
    """第三票：同义改写。实现只有一份，在聚合层（`ea._paraphrase_same`）。

    这里不再自己算事件族。原先本模块用关键词子串判族、聚合层用事件类型
    分类器判族，两边对 `suspension`（不含 `suspend` 子串）给出不同答案，
    于是同一对报道在「分组」与「判决」里结论相反。G1 要求统一口径，
    统一的方向是「谁被 `build_events` 调用就以谁为准」——也就是聚合层。
    """
    return ea._paraphrase_same(prep_a, prep_b)


def _records(items):
    return ev.build_records([
        {"url": it.get("link") or "", "title": it.get("title") or "",
         "publisher": it.get("publisher") or "",
         "desc": it.get("desc") or "",
         "feed_origin": it.get("feed_origin") or it.get("source") or ""}
        for it in items])


def _loose_groups(items):
    """用 `build_events` 一次聚类，返回 {索引: 事件ID}。

    为什么要走公开入口而不是直接调 `_cluster`：`_cluster` 返回的是并查集下标，
    而「这两条到底在不在一个事件里」的最终答案还要经过事件构造。
    用 `build_events` 得到的结果，就是下游真正看到的结果——口径不会二次漂移。
    """
    events, _stats = ea.build_events([dict(it) for it in items])
    where = {}
    for e in events:
        for m in e["members"]:
            for idx, it in enumerate(items):
                if it is m:
                    where[idx] = e["event_id"]
    # 上面按对象身份匹配；若 build_events 内部做了 copy，退回按 (title, link) 匹配
    if len(where) < len(items):
        key_to_idx = {}
        for idx, it in enumerate(items):
            key_to_idx[((it.get("title") or ""), (it.get("link") or ""))] = idx
        for e in events:
            for m in e["members"]:
                k = ((m.get("title") or ""), (m.get("link") or ""))
                if k in key_to_idx:
                    where[key_to_idx[k]] = e["event_id"]
    return where


def _record_at(items, idx, cache):
    """按索引取规范化记录。

    不能一次性 `build_records(items)` 再按下标取：`build_records` 会做
    URL 规范化与去重，返回条数可能少于输入条数，按下标对齐会错位——
    错位的后果是「拿 A 的记录去比 B」，判出来的结果毫无意义却看不出异常。
    所以逐条构造、按索引缓存，条数不一致时降级为「无法规范化」。
    """
    if idx in cache:
        return cache[idx]
    it = items[idx]
    rows = ev.build_records([{
        "url": it.get("link") or "", "title": it.get("title") or "",
        "publisher": it.get("publisher") or "",
        "desc": it.get("desc") or "",
        "feed_origin": it.get("feed_origin") or it.get("source") or "",
    }])
    cache[idx] = rows[0] if rows else None
    return cache[idx]


def judge_pairs(items, mode="STRICT"):
    """对整个候选集做两两判定，返回 (pairs, summary)。

    pairs 每项：{i, j, same, mode, votes:{strict, loose}, hard_conflict, reasons}
    """
    if mode not in MODES:
        raise ValueError(f"未知模式 {mode!r}，允许 {MODES}")
    prepped = [ea._prep(it) for it in items]
    cache = {}
    loose = _loose_groups(items)

    pairs = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            hard, hard_why = ea._hard_conflict(prepped[i], prepped[j])
            rec_i, rec_j = _record_at(items, i, cache), _record_at(items, j, cache)
            if rec_i is None or rec_j is None:
                strict, strict_why = False, "记录无法规范化（缺 URL 与标题）"
            else:
                strict, strict_why = ev.same_event(rec_i, rec_j)
            same_cluster = loose.get(i) is not None and loose.get(i) == loose.get(j)

            para_ok, para_why = False, "未启用（仅 UNIFIED 模式判定）"
            if mode == "STRICT":
                same = strict
            elif mode == "LOOSE":
                same = same_cluster
            else:
                # 同一 URL 永远算同一件事，硬冲突不必再看
                if rec_i and rec_j and rec_i.get("canonical") and \
                        rec_i.get("canonical") == rec_j.get("canonical"):
                    same = True
                    para_ok, para_why = True, "同一 URL"
                elif hard:
                    same = False
                    para_ok, para_why = False, f"硬冲突：{hard_why}"
                else:
                    para_ok, para_why = _paraphrase_same(
                        prepped[i], prepped[j], items[i], items[j])
                    same = bool(strict or same_cluster or para_ok)

            pairs.append({
                "i": i, "j": j,
                "title_i": (items[i].get("title") or "")[:70],
                "title_j": (items[j].get("title") or "")[:70],
                "same": bool(same),
                "votes": {"strict": bool(strict), "loose": bool(same_cluster),
                          "paraphrase": bool(para_ok) if mode == "UNIFIED" else None},
                "hard_conflict": bool(hard),
                "reasons": {"strict": strict_why,
                            "loose": "同一聚类" if same_cluster else "不同聚类",
                            "paraphrase": para_why,
                            "hard": hard_why},
            })

    disagree = [p for p in pairs if p["votes"]["strict"] != p["votes"]["loose"]]
    summary = {
        "mode": mode,
        "items": len(items),
        "pairs": len(pairs),
        "same_pairs": sum(1 for p in pairs if p["same"]),
        "layer_disagreements": len(disagree),
        "strict_only": sum(1 for p in disagree if p["votes"]["strict"]),
        "loose_only": sum(1 for p in disagree if p["votes"]["loose"]),
        "paraphrase_rescued": sum(1 for p in pairs if p["votes"].get("paraphrase")
                                  and not p["votes"]["strict"]
                                  and not p["votes"]["loose"]),
        "hard_conflicts": sum(1 for p in pairs if p["hard_conflict"]),
    }
    return pairs, summary, disagree


def build_groups(items, mode="UNIFIED"):
    """按指定模式把候选分批。返回 [{event_key, member_indexes, titles}]。

    用法与 `event_aggregate.build_events` 的区别：这里只回答「谁和谁一组」，
    不构造事件对象、不判重要性。H 线用它保证「分组口径」与「判决口径」一致，
    再交给 intel_store 落库。
    """
    pairs, summary, _disagree = judge_pairs(items, mode=mode)
    n = len(items)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for p in pairs:
        if p["same"]:
            ra, rb = find(p["i"]), find(p["j"])
            if ra != rb:
                parent[rb] = ra

    buckets = {}
    for i in range(n):
        buckets.setdefault(find(i), []).append(i)
    groups = [{"event_key": f"grp_{root:04d}",
               "member_indexes": idxs,
               "titles": [(items[k].get("title") or "")[:80] for k in idxs]}
              for root, idxs in sorted(buckets.items(), key=lambda kv: kv[1][0])]
    return groups, summary


def record_disagreements(items, path=None, limit=200):
    """把两层判决不一致的用例写进登记表。**只记录，不自动改判。**"""
    _pairs, summary, disagree = judge_pairs(items, mode="UNIFIED")
    target = pathlib.Path(path) if path else REGISTRY
    target.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for p in disagree[:limit]:
        rows.append({
            "title_i": p["title_i"], "title_j": p["title_j"],
            "strict": p["votes"]["strict"], "loose": p["votes"]["loose"],
            "hard_conflict": p["hard_conflict"],
            "strict_reason": p["reasons"]["strict"],
            "hard_reason": p["reasons"]["hard"],
            "resolution": ("HARD_VETO" if p["hard_conflict"]
                           else "UNIFIED_OR_RULE"),
        })
    with open(target, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return {"file": str(target), "count": len(rows), "summary": summary}


# ==================== 边界用例（G2 要求 ≥10 个） ====================
# 每个用例给出「期望是否同一事件」，用于回归。期望值来自人工判断，
# 不是「跑出来什么就是什么」——否则测试只是在复述实现。
BOUNDARY_CASES = [
    {
        "id": "G-01", "kind": "同一事件不同措辞", "expect_same": True,
        "a": {"title": "Chelsea sack head coach after fourth straight defeat",
              "link": "https://bbc.co.uk/a1", "desc": "Chelsea have sacked their head coach.",
              "published": "2026-11-16T06:40:00+00:00"},
        "b": {"title": "Chelsea part ways with manager following poor run",
              "link": "https://skysports.com/a2", "desc": "Chelsea have parted ways with their manager.",
              "published": "2026-11-16T07:10:00+00:00"},
    },
    {
        "id": "G-02", "kind": "不同球员相似标题", "expect_same": False,
        "a": {"title": "Arsenal sign winger Michael Olise from Crystal Palace",
              "link": "https://bbc.co.uk/b1", "desc": "Arsenal have signed Michael Olise.",
              "published": "2026-11-16T05:00:00+00:00"},
        "b": {"title": "Arsenal sign winger Anthony Gordon from Newcastle",
              "link": "https://sky.com/b2", "desc": "Arsenal have signed Anthony Gordon.",
              "published": "2026-11-16T05:20:00+00:00"},
    },
    {
        "id": "G-03", "kind": "同一俱乐部不同事件", "expect_same": False,
        "a": {"title": "Chelsea sack head coach after fourth straight defeat",
              "link": "https://bbc.co.uk/c1", "desc": "Chelsea sacked their coach.",
              "published": "2026-11-16T06:40:00+00:00"},
        "b": {"title": "Chelsea announce new shirt sponsorship deal",
              "link": "https://bbc.co.uk/c2", "desc": "Chelsea have a new sponsor.",
              "published": "2026-11-16T06:50:00+00:00"},
    },
    {
        "id": "G-04", "kind": "同一比赛不同判罚", "expect_same": True,
        "a": {"title": "Arsenal 2-1 Chelsea: late winner settles London derby",
              "link": "https://bbc.co.uk/d1", "desc": "Arsenal beat Chelsea 2-1 at the Emirates.",
              "published": "2026-11-15T21:00:00+00:00"},
        "b": {"title": "Arsenal 2-1 Chelsea: VAR check denies Chelsea equaliser",
              "link": "https://sky.com/d2", "desc": "Arsenal beat Chelsea 2-1 after a VAR review.",
              "published": "2026-11-15T21:30:00+00:00"},
    },
    {
        "id": "G-05", "kind": "同一转会传闻多来源报道", "expect_same": True,
        "a": {"title": "Manchester United agree deal to sign winger Anthony Gordon",
              "link": "https://bbc.co.uk/e1", "desc": "United have agreed a deal for Gordon.",
              "published": "2026-11-16T04:00:00+00:00"},
        "b": {"title": "Man Utd reach agreement for Anthony Gordon transfer",
              "link": "https://mirror.co.uk/e2", "desc": "Man Utd have reached an agreement for Gordon.",
              "published": "2026-11-16T04:30:00+00:00"},
    },
    {
        "id": "G-06", "kind": "不同事件引用同一人物", "expect_same": False,
        "a": {"title": "Rodri out for the season with knee injury",
              "link": "https://bbc.co.uk/f1", "desc": "Rodri will miss the rest of the season.",
              "published": "2026-11-16T03:00:00+00:00"},
        "b": {"title": "Rodri signs new contract with Manchester City",
              "link": "https://sky.com/f2", "desc": "Rodri has signed a new deal.",
              "published": "2026-11-16T03:40:00+00:00"},
    },
    {
        "id": "G-07", "kind": "比分不同=不同比赛", "expect_same": False,
        "a": {"title": "Arsenal beat Chelsea 2-1 at the Emirates",
              "link": "https://bbc.co.uk/g1", "desc": "Arsenal won 2-1.",
              "published": "2026-11-15T21:00:00+00:00"},
        "b": {"title": "Arsenal beat Chelsea 3-0 at the Emirates",
              "link": "https://sky.com/g2", "desc": "Arsenal won 3-0.",
              "published": "2026-11-15T21:10:00+00:00"},
    },
    {
        "id": "G-08", "kind": "同姓不同人", "expect_same": False,
        "a": {"title": "Emiliano Martinez injury blow for Aston Villa",
              "link": "https://bbc.co.uk/h1", "desc": "Aston Villa keeper Emiliano Martinez is injured.",
              "published": "2026-11-16T02:00:00+00:00"},
        "b": {"title": "Lisandro Martinez returns to Manchester United training",
              "link": "https://sky.com/h2", "desc": "Man Utd defender Lisandro Martinez is back.",
              "published": "2026-11-16T02:30:00+00:00"},
    },
    {
        "id": "G-09", "kind": "同一事件时间跨度较大", "expect_same": True,
        "a": {"title": "Tottenham appoint new head coach on three-year deal",
              "link": "https://bbc.co.uk/i1", "desc": "Tottenham have appointed a new head coach.",
              "published": "2026-11-16T01:00:00+00:00"},
        "b": {"title": "Tottenham confirm new head coach appointment",
              "link": "https://reuters.com/i2", "desc": "Tottenham confirmed the appointment.",
              "published": "2026-11-16T05:00:00+00:00"},
    },
    {
        "id": "G-10", "kind": "低价值内容混入新闻", "expect_same": False,
        "a": {"title": "Manchester United memberships on sale now with 20% off",
              "link": "https://manutd.com/j1", "desc": "Buy your membership today.",
              "published": "2026-11-16T00:00:00+00:00"},
        "b": {"title": "Manchester United agree deal to sign winger Anthony Gordon",
              "link": "https://bbc.co.uk/j2", "desc": "United have agreed a deal.",
              "published": "2026-11-16T04:00:00+00:00"},
    },
    {
        "id": "G-11", "kind": "同队两笔转会（高相关度陷阱）", "expect_same": False,
        "a": {"title": "Arsenal sign winger Michael Olise from Crystal Palace",
              "link": "https://bbc.co.uk/k1", "desc": "Arsenal signed Olise.",
              "published": "2026-11-16T05:00:00+00:00"},
        "b": {"title": "Arsenal sign striker Viktor Gyokeres from Sporting",
              "link": "https://bbc.co.uk/k2", "desc": "Arsenal signed Gyokeres.",
              "published": "2026-11-16T05:30:00+00:00"},
    },
    {
        "id": "G-12", "kind": "官方与媒体同事件", "expect_same": True,
        "a": {"title": "Club statement: Enzo Maresca departs Chelsea",
              "link": "https://chelseafc.com/l1", "desc": "Chelsea confirm Enzo Maresca has left.",
              "published": "2026-11-16T06:00:00+00:00"},
        "b": {"title": "Chelsea sack head coach Enzo Maresca after fourth straight defeat",
              "link": "https://bbc.co.uk/l2", "desc": "Chelsea have sacked Enzo Maresca.",
              "published": "2026-11-16T06:15:00+00:00"},
    },
    # G-13 的期望值在实现过程中被修正过一次：原写 False（当成两件事），
    # 实测两层都判 True。想清楚后确认**两层是对的**：
    # 「解雇」与「否认解雇」是针对同一局势的相反主张，属于同一个事件的两条
    # 互相矛盾的 Claim。若在这里判成两件事，冲突检测永远触发不了——
    # 冲突的前提就是「同一件事上有两种说法」。所以期望改为 True，
    # 冲突性由 Claim 层的 SUPPORTS/CONTRADICTS 表达，不由事件同一性表达。
    {
        "id": "G-13", "kind": "否认与报道（同一局势相反主张）", "expect_same": True,
        "a": {"title": "Chelsea sack head coach after fourth straight defeat",
              "link": "https://bbc.co.uk/m1", "desc": "Chelsea have sacked their coach.",
              "published": "2026-11-16T06:40:00+00:00"},
        "b": {"title": "Chelsea deny reports head coach has been sacked",
              "link": "https://sky.com/m2", "desc": "Chelsea denied the reports.",
              "published": "2026-11-16T07:30:00+00:00"},
    },
]


def run_boundary_cases(mode="UNIFIED"):
    """跑边界用例，返回逐条结果与通过率（分子分母都给出）。"""
    rows = []
    for case in BOUNDARY_CASES:
        items = [dict(case["a"]), dict(case["b"])]
        pairs, _summary, _d = judge_pairs(items, mode=mode)
        got = pairs[0]["same"]
        rows.append({
            "id": case["id"], "kind": case["kind"],
            "expect_same": case["expect_same"], "got_same": got,
            "passed": got == case["expect_same"],
            "votes": pairs[0]["votes"], "hard_conflict": pairs[0]["hard_conflict"],
            "reason": pairs[0]["reasons"],
        })
    passed = sum(1 for r in rows if r["passed"])
    return {"mode": mode, "cases": rows, "passed": passed, "total": len(rows),
            "failed_ids": [r["id"] for r in rows if not r["passed"]]}
