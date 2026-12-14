"""重放度量（FIO-PHASE-13 LINE F）。

## 度量的是四件事，不是一件事

1. **取到了什么** —— 正文可用率，按 BODY_OK / PARTIAL / UNAVAILABLE / FAILED
   四档分列。四档混算一个「成功率」会掩盖「网络失败被当成抽取能力不足」。
2. **时间是什么** —— 发布时间完整率、时区偏移分布。缺时间的报道占比是
   P1 修复有效性的直接证据：如果一半报道没有发布时间，那么关系起点就有一半
   只能留空，这时「valid_from 覆盖率高」反而说明有人在伪造时间。
3. **重复有多少** —— 按正文哈希分组。转载、同一事件的多次更新都会在这里显形。
4. **识别准不准** —— 只在人工标注的黄金集上算准确率/召回率，并同时输出
   误报（FP）与漏检（FN）的具体名称。没有黄金集的样本不参与准确率，
   一律如实标「未评估」，不拿「关键词命中」冒充准确率。
"""

import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

import entities as E                                    # noqa: E402


def load_rows(db_path):
    from tools.phase13.real_source_replay import ReplayStore
    st = ReplayStore(db_path)
    try:
        return st.all()
    finally:
        st.close()


# ==================== 1. 正文 ====================
def body_stats(rows):
    per = defaultdict(lambda: Counter())
    overall = Counter()
    for r in rows:
        st = r.get("body_status") or "NOT_FETCHED"
        overall[st] += 1
        per[r.get("category") or "-"][st] += 1
    total = sum(overall.values()) or 1
    usable = overall.get("BODY_OK", 0) + overall.get("BODY_PARTIAL", 0)
    return {
        "total": sum(overall.values()),
        "overall": dict(overall),
        "per_category": {k: dict(v) for k, v in sorted(per.items())},
        "body_usable": usable,
        "body_usable_rate": round(usable / total, 4),
        "body_ok_rate": round(overall.get("BODY_OK", 0) / total, 4),
        "fetch_failed": overall.get("FETCH_FAILED", 0),
    }


# ==================== 2. 时间 ====================
def _offset_of(iso):
    """从 `2026-11-18T23:40:00+00:00` 取偏移串；取不到返回 ""。"""
    s = iso or ""
    for sign in ("+", "-"):
        i = s.rfind(sign)
        if i > 10:
            return s[i:]
    return ""


def time_stats(rows):
    total = len(rows) or 1
    with_utc = [r for r in rows if (r.get("published_utc") or "").strip()]
    raw_only = [r for r in rows
                if not (r.get("published_utc") or "").strip()
                and (r.get("published_raw") or "").strip()]
    no_time = [r for r in rows if not (r.get("published_raw") or "").strip()
               and not (r.get("rss_published") or "").strip()]
    offsets = Counter(_offset_of(r.get("published_iso")) for r in with_utc)
    # 首次发现时间必须独立于发布时间存在：两者相等说明有人在用采集时间冒充发布
    same = sum(1 for r in with_utc
               if (r.get("first_seen_at") or "")[:16]
               == (r.get("published_utc") or "")[:16])
    return {
        "total": len(rows),
        "published_utc_present": len(with_utc),
        "published_utc_rate": round(len(with_utc) / total, 4),
        "published_raw_unparsed": len(raw_only),
        "no_published_at_all": len(no_time),
        "offset_distribution": dict(offsets),
        "first_seen_equals_published": same,
        "first_seen_equals_published_rate": round(same / (len(with_utc) or 1), 4),
    }


# ==================== 3. 重复 ====================
def dup_stats(rows, min_chars=300):
    """重复检测只统计**可用正文**。

    把 66 字的「本页暂不可用」也算进重复，会让重复率反映站点反爬而不是
    稿件转载，结论正好反过来。
    """
    groups = defaultdict(list)
    for r in rows:
        if int(r.get("body_chars") or 0) < min_chars:
            continue
        h = (r.get("body_sha256") or "").strip()
        if h:
            groups[h].append(r.get("article_id"))
    dups = {h: ids for h, ids in groups.items() if len(ids) > 1}
    with_body = sum(len(v) for v in groups.values())
    return {
        "articles_with_body": with_body,
        "distinct_bodies": len(groups),
        "duplicate_groups": len(dups),
        "duplicate_articles": sum(len(v) - 1 for v in dups.values()),
        "duplicate_rate": round(
            sum(len(v) - 1 for v in dups.values()) / (with_body or 1), 4),
        "groups": dups,
    }


# ==================== 4. 实体 ====================
def _hits_of(text):
    """对一段正文跑 detect()，返回 (clubs, persons) 的 canonical 集合。"""
    clubs, persons = set(), set()
    for h in E.detect(text or "")[:80]:
        c = h.get("canonical")
        if not c:
            continue
        if h.get("type") == "CLUB":
            clubs.add(c)
        elif h.get("type") == "PERSON":
            persons.add(c)
    return clubs, persons


def _surname(name):
    """人物比对用姓（最后一个词）而不是全名。

    理由：`Mauricio Pochettino` 与 `Pochettino` 指的是同一个人，
    但抽取器在不同上下文里给出的写法长度不同。按全名逐字比对，会把
    「找到了但没写全」判成漏检 + 误报各一条，于是指标同时变差而事实没变。
    俱乐部不能用这个规则（`United` 会撞到多家），所以两类分开处理。
    """
    parts = [p for p in str(name or "").replace("-", " ").split() if p]
    return parts[-1].lower() if parts else ""


_FUNCTION_WORDS = {
    "the", "and", "but", "for", "with", "from", "into", "over", "under",
    "after", "before", "about", "against", "this", "that", "these", "those",
    "his", "her", "their", "its", "was", "were", "has", "have", "had",
    "not", "now", "then", "than", "who", "what", "when", "where", "why",
}


def junk_reason(surface, known_clubs):
    """这个预测是不是「明显不是实体」，并说明理由。

    为什么要单独判：黄金集只标了每篇的主要实体，正文里真实提到但没标注的
    俱乐部会被算成误报。于是「精确率 10%」这句话里混着两种完全不同的东西：
    真的错了（页面构件、粘连串），和标不全（真实但未标注的俱乐部）。
    把它们分开报，才知道该修检测器还是该补标注。
    """
    s = str(surface or "").strip()
    low = s.lower()
    if not s:
        return "empty"
    if low in known_clubs:
        return ""                                  # 词典里的俱乐部 → 真实提法
    if "'" in s or "\u2019" in s:
        return "possessive"
    toks = low.replace("-", " ").split()
    if any(t in _FUNCTION_WORDS for t in toks):
        return "function_word"
    if " " not in s and len(s) >= 12:
        return "concatenated"
    return ""


def entity_eval(rows, gold):
    """在黄金集上算俱乐部/人物的准确率与召回率。

    gold 形如：
        {"a1b2": {"clubs": ["Chelsea"], "persons": ["Cole Palmer"],
                  "out_of_scope": ["Strasbourg"]}}

    `out_of_scope` 是**已知不在词典里**的俱乐部（非英格兰、低级别、外国联赛）。
    把它们计入漏检，等于用「词典只收了 30 家」这个既知限制去惩罚检测器，
    指标会变成在衡量词典大小而不是识别能力。所以单列，并计入 `out_of_scope_fn`。
    """
    known_clubs = set()
    try:
        known_clubs = {str(r["canonical_name"]).lower()
                       for r in (rows and [])} or set()
    except Exception:                              # noqa: BLE001
        known_clubs = set()
    try:
        import club_alias_dict as CD
        known_clubs |= {c.lower() for c, _a, _k in CD.all_aliases()}
    except Exception:                              # noqa: BLE001
        pass
    tp = fp = fn = junk = 0
    junk_kinds = Counter()
    oos_missed = 0
    per_article = []
    fp_names, fn_names = Counter(), Counter()
    for r in rows:
        aid = r.get("article_id")
        if aid not in gold:
            continue
        g = gold[aid]
        text = r.get("body_text") or r.get("rss_title") or ""
        got_clubs, got_persons = _hits_of(text)
        want_clubs = set(g.get("clubs") or [])
        want_persons = set(g.get("persons") or [])
        oos = set(g.get("out_of_scope") or [])
        if not want_clubs and not want_persons:
            continue
        ok_c = got_clubs & want_clubs
        bad_c = got_clubs - want_clubs - oos
        miss_c = want_clubs - got_clubs
        got_p = {_surname(x) for x in got_persons}
        want_p = {_surname(x) for x in want_persons}
        ok_p = got_p & want_p
        bad_p = got_p - want_p
        miss_p = want_p - got_p
        tp += len(ok_c) + len(ok_p)
        fp += len(bad_c) + len(bad_p)
        fn += len(miss_c) + len(miss_p)
        oos_missed += len(oos - got_clubs)
        for name in list(bad_c) + sorted(bad_p):
            why = junk_reason(name, known_clubs)
            if why:
                junk += 1
                junk_kinds[why] += 1
        fp_names.update(sorted(bad_c) + sorted(bad_p))
        fn_names.update(sorted(miss_c) + sorted(miss_p))
        per_article.append({
            "article_id": aid, "category": r.get("category"),
            "clubs_hit": sorted(ok_c), "clubs_fp": sorted(bad_c),
            "clubs_miss": sorted(miss_c),
            "persons_hit": sorted(ok_p), "persons_fp": sorted(bad_p),
            "persons_miss": sorted(miss_p),
            "out_of_scope_missed": sorted(oos - got_clubs),
        })
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {
        "gold_articles": len(gold),
        "evaluated_articles": len(per_article),
        "tp": tp, "fp": fp, "fn": fn,
        "junk_fp": junk,
        "junk_kinds": dict(junk_kinds),
        "unlabeled_mentions": max(0, fp - junk),
        "precision_strict": round(tp / (tp + junk), 4) if (tp + junk) else 0.0,
        "out_of_scope_fn": oos_missed,
        "precision": round(prec, 4), "recall": round(rec, 4),
        "f1": round(f1, 4),
        "top_false_positives": fp_names.most_common(12),
        "top_misses": fn_names.most_common(12),
        "per_article": per_article,
    }


def person_candidate_rate(rows):
    """人物候选发现率：正文里检出至少一个人物写法的文章占比。

    注意这是**写法级**发现，不是「正确识别为准确实体」。后者要黄金集。
    """
    n = 0
    per = []
    for r in rows:
        text = r.get("body_text") or ""
        if not text:
            continue
        hits = [h for h in E.detect(text)[:80]
                if h.get("type") == "PERSON"]
        if hits:
            n += 1
        per.append({"article_id": r.get("article_id"),
                    "person_surfaces": sorted({h["name"] for h in hits})[:12],
                    "resolved": sorted({h["canonical"] for h in hits
                                        if h.get("canonical")})[:12]})
    denom = sum(1 for r in rows if (r.get("body_text") or "")) or 1
    return {"articles_with_body": denom, "articles_with_person_hit": n,
            "rate": round(n / denom, 4), "per_article": per}


# ==================== 汇总 ====================
def collect(db_path, gold=None, extra=None):
    rows = load_rows(db_path)
    out = {
        "db": db_path,
        "body": body_stats(rows),
        "time": time_stats(rows),
        "dup": dup_stats(rows),
        "person_candidate": person_candidate_rate(rows),
        "entity_eval": entity_eval(rows, gold or {}),
        "generated_at": _now(),
    }
    if extra:
        out.update(extra)
    return out


def _now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def main(argv=None):
    import argparse
    here = os.path.dirname(os.path.abspath(__file__))
    p = argparse.ArgumentParser(description="PHASE-13 重放度量")
    p.add_argument("--db", default=os.path.join(here, "replay.db"))
    p.add_argument("--gold", default="")
    p.add_argument("--out", default="")
    a = p.parse_args(argv)
    gold = {}
    if a.gold and os.path.exists(a.gold):
        with open(a.gold, encoding="utf-8") as f:
            gold = json.load(f).get("articles", {})
    m = collect(a.db, gold)
    text = json.dumps(m, ensure_ascii=False, indent=2)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
