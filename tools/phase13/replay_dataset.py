"""真实报道重放数据集（FIO-PHASE-13 LINE F）。

## 它解决什么

PHASE-10/11 的样本是临时脚本抓的，抓完就散在临时目录里，换台机器就复现不了。
本模块把「哪些报道、属于哪一类、原始发布时间是什么」固化成一份 JSON，
后续 replay / metrics / chain 三个环节全部从这份数据集出发，同一次结论
永远能追回到同一批 URL。

## 为什么类别要靠标题关键词而非人工挑

人工挑 30 篇本身没错，但「怎么算任命、怎么算处罚」如果没有可读规则，
下一批人就会用另一套标准，两次指标不可比。这里的规则是显式的关键词表，
命中即归类，命中多类按 `CATEGORY_ORDER` 的固定优先级取（处罚 > 离任 >
任命 > 转会 > 商业），保证同一标题每次归类一致。

规则只用于**归类**，不用于判定报道是否真实——真实性由 URL 与正文取回证明。

## 数据集不是真相

数据集只声明「这篇文章存在、属于这一类」。它不声明「文章说了什么」，
也不声明「这篇能取到正文」。取不到正文的条目在 replay 阶段标
`BODY_UNAVAILABLE`，仍然留在数据集里作缺口证据，**不删、不补标题样本**。
"""

import json
import os
import re
import time
import urllib.request

CATEGORIES = (
    "APPOINTMENT",      # 人物任命
    "DEPARTURE",        # 人物离任 / 解雇
    "TRANSFER",         # 球员转会
    "DISCIPLINE",       # 纪律处罚 / 申诉
    "COMMERCIAL",       # 商业、所有权、经营
)

# 命中多类时的归属优先级。顺序不是随手排的：一篇「主帅被禁赛」既像处罚
# 又像离任，处罚更具体（有裁决主体），先判处罚能避免它被算进离任统计。
CATEGORY_ORDER = ("DISCIPLINE", "DEPARTURE", "APPOINTMENT", "TRANSFER",
                  "COMMERCIAL")

CATEGORY_KEYWORDS = {
    "APPOINTMENT": ("appoint", "appointed", "names ", "named ", "new head coach",
                    "takes charge", "take charge", "unveil", "confirmed as",
                    "hired", "hire ", "interim boss", "caretaker"),
    "DEPARTURE": ("sack", "sacked", "dismiss", "dismissed", "axe", "axed",
                  "part company", "parts company", "resign", "resigned",
                  "leave", "leaves", "departure", "exit", "exit ", "quit",
                  "mutual consent", "relieved of"),
    "TRANSFER": ("sign", "signs", "signed", "signing", "transfer", "loan",
                 "move to", "moves to", "joins", "join ", "bid", "deal for",
                 "swap", "recall", "free agent"),
    "DISCIPLINE": ("ban", "banned", "fine", "fined", "charge", "charged",
                   "appeal", "suspension", "suspended", "red card",
                   "misconduct", "hearing", "sanction", "abuse", "racist"),
    "COMMERCIAL": ("ownership", "takeover", "owner", "sponsor", "sponsorship",
                   "stadium", "revenue", "investment", "investor", "sale of",
                   "ticket", "tv deal", "broadcast", "commercial", "kit deal",
                   "accounts", "profit", "debt"),
}

FEEDS = (
    ("bbc", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("bbc-champ", "https://feeds.bbci.co.uk/sport/football/championship/rss.xml"),
    ("sky", "https://www.skysports.com/rss/12040"),
    ("sky-fb", "https://www.skysports.com/rss/11095"),
    ("guardian", "https://www.theguardian.com/football/rss"),
    ("guardian-pl", "https://www.theguardian.com/football/premierleague/rss"),
    ("standard", "https://www.standard.co.uk/sport/football/rss"),
    ("mirror", "https://www.mirror.co.uk/sport/football/?service=rss"),
    ("guardian-biz", "https://www.theguardian.com/football/business/rss"),
    ("dailymail", "https://www.dailymail.co.uk/sport/football/articles.rss"),
)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

DEFAULT_MIN_PER_CATEGORY = 6
DEFAULT_MIN_TOTAL = 30


# ==================== 归类 ====================
def classify(title):
    """按标题关键词归类；命中多类按 CATEGORY_ORDER 取，未命中返回 ""。"""
    low = (title or "").lower()
    hits = [c for c in CATEGORY_ORDER
            if any(k in low for k in CATEGORY_KEYWORDS[c])]
    return hits[0] if hits else ""


# ==================== RSS ====================
_RE_ITEM = re.compile(r"<item\b[^>]*>(.*?)</item>", re.S | re.I)
_RE_ENTRY = re.compile(r"<entry\b[^>]*>(.*?)</entry>", re.S | re.I)


def _tag(block, name):
    m = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", block, re.S | re.I)
    if not m:
        return ""
    val = m.group(1)
    val = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", val, flags=re.S)
    val = re.sub(r"<[^>]+>", "", val)
    return (val.replace("&amp;", "&").replace("&quot;", '"')
            .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">")
            .strip())


def parse_feed(xml_bytes):
    """解析 RSS/Atom，返回 [{title, url, published, publisher}]。失败返回 []。"""
    try:
        text = xml_bytes.decode("utf-8", errors="replace")
    except Exception:                              # noqa: BLE001
        return []
    items = []
    for block in _RE_ITEM.findall(text):
        title = _tag(block, "title")
        url = _tag(block, "link")
        published = _tag(block, "pubDate") or _tag(block, "published")
        if title and url:
            items.append({"title": title, "url": url,
                          "published": published, "publisher": ""})
    if not items:
        for block in _RE_ENTRY.findall(text):
            title = _tag(block, "title")
            m = re.search(r'<link[^>]*href="([^"]+)"', block, re.I)
            url = m.group(1) if m else ""
            published = _tag(block, "published") or _tag(block, "updated")
            if title and url:
                items.append({"title": title, "url": url,
                              "published": published, "publisher": ""})
    return items


def fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def build_from_feeds(feeds=FEEDS, per_category=DEFAULT_MIN_PER_CATEGORY + 2,
                     timeout=15, sleep=0.8, log=print):
    """从公开 RSS 收集候选条目，按类别取前 N 条。

    只读 GET，遵守请求间隔；不绕过任何访问限制。取不到就是取不到，
    由调用方决定「条数不够」这个事实该怎么记录。
    """
    picked = {c: [] for c in CATEGORIES}
    seen_urls = set()
    for name, url in feeds:
        try:
            items = parse_feed(fetch(url, timeout=timeout))
        except Exception as e:                     # noqa: BLE001
            log(f"  [feed-fail] {name}: {type(e).__name__}: {e}")
            continue
        log(f"  [feed-ok]   {name}: {len(items)} 条")
        for it in items:
            cat = classify(it["title"])
            if not cat or len(picked[cat]) >= per_category:
                continue
            if it["url"] in seen_urls:
                continue
            seen_urls.add(it["url"])
            picked[cat].append({
                "title": it["title"],
                "url": it["url"],
                "published_raw": it["published"],
                "category": cat,
                "feed": name,
            })
        time.sleep(sleep)

    articles = []
    for cat in CATEGORIES:
        arts = picked[cat]
        # 每类内部按标题去重：同一事件不同措辞的重复稿会拉低后续的
        # 「重复率」统计口径，让重复看起来是系统问题而不是选题问题。
        uniq, seen_titles = [], set()
        for a in arts:
            key = re.sub(r"[^a-z0-9]+", "", a["title"].lower())[:60]
            if key in seen_titles:
                continue
            seen_titles.add(key)
            uniq.append(a)
        for a in uniq:
            # ID 由 URL 决定，不由「第几个」决定。
            # 用序号当 ID 时，重建数据集会把 de-05 变成另一篇报道，
            # 而重放库里还留着旧 de-05 的正文 —— 两份数据被同一个键粘在一起，
            # 之后的「断点续跑」会拿错正文冒充断点，错误无声无息。
            a["article_id"] = article_id_of(a["url"])
            a["auto_category"] = cat
            a["category"] = cat
            articles.append(a)
    return {"articles": articles, "built_at": _now(), "feeds": [f[1] for f in feeds]}


def article_id_of(url):
    import hashlib
    return "a" + hashlib.sha256(
        (url or "").encode("utf-8")).hexdigest()[:10]


def apply_curation(dataset, curation):
    """人工归类校对。curation: {article_id: {"category": ..., "note": ...}}
    或 {"category": "", "drop": true, "note": ...}。

    为什么需要这一层：标题关键词归类只保证**可复现**，不保证**正确**。
    实测里「names」「axed」「exit」会把高尔夫、赛程预告、赛果报道拉进五个类别，
    于是「每类 8 篇」看起来达标，实际样本是错的。关键词负责初筛，
    人负责定类，两者都留在数据里（`auto_category` 与 `category` 并存），
    这样「改了哪些、为什么改」可以逐条核对。
    """
    cur = curation or {}
    kept, dropped = [], []
    for a in (dataset or {}).get("articles") or []:
        rule = cur.get(a.get("article_id")) or {}
        a = dict(a)
        a["auto_category"] = a.get("auto_category") or a.get("category")
        if rule.get("drop"):
            a["drop_reason"] = rule.get("note") or "人工判定不属于五类事件"
            dropped.append(a)
            continue
        if rule.get("category"):
            a["category"] = rule["category"]
            a["category_source"] = "MANUAL"
            a["category_note"] = rule.get("note") or ""
        else:
            a["category_source"] = a.get("category_source") or "AUTO"
        kept.append(a)
    out = dict(dataset or {})
    out["articles"] = kept
    out["dropped"] = dropped
    out["curated_at"] = _now()
    return out


def _now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


# ==================== 校验 ====================
def validate(dataset, min_per_category=DEFAULT_MIN_PER_CATEGORY,
             min_total=DEFAULT_MIN_TOTAL):
    """校验数据集覆盖面。返回 (ok, report dict)。

    校验的是**覆盖面**，不是「正文可取」——后者要等 replay 跑完才知道，
    在此之前任何「样本已达 30 篇正文」的说法都不成立。
    """
    arts = (dataset or {}).get("articles") or []
    per = {c: 0 for c in CATEGORIES}
    ids, urls, problems = set(), set(), []
    for a in arts:
        cat = a.get("category")
        if cat not in CATEGORIES:
            problems.append(f"未知类别 {cat!r}: {a.get('url')}")
            continue
        per[cat] += 1
        if not a.get("article_id"):
            problems.append(f"缺 article_id: {a.get('url')}")
        elif a["article_id"] in ids:
            problems.append(f"article_id 重复: {a['article_id']}")
        else:
            ids.add(a["article_id"])
        u = a.get("url") or ""
        if not u:
            problems.append(f"缺 url: {a.get('article_id')}")
        elif u in urls:
            problems.append(f"url 重复: {u}")
        else:
            urls.add(u)
    short = {c: n for c, n in per.items() if n < min_per_category}
    ok = (len(arts) >= min_total and not short and not problems)
    return ok, {
        "total": len(arts), "per_category": per, "short_categories": short,
        "problems": problems, "min_per_category": min_per_category,
        "min_total": min_total,
    }


# ==================== 读写 ====================
def save(dataset, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, indent=2, sort_keys=True)
    return path


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="PHASE-13 真实报道数据集")
    p.add_argument("--out", default="replay_dataset.json")
    p.add_argument("--per-category", type=int, default=8)
    p.add_argument("--check", default=None, help="只校验既有数据集")
    a = p.parse_args(argv)
    if a.check:
        ok, rep = validate(load(a.check))
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        print("RESULT:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    print("收集 RSS ...")
    ds = build_from_feeds(per_category=a.per_category)
    save(ds, a.out)
    ok, rep = validate(ds)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    print("RESULT:", "PASS" if ok else "FAIL", "| 写入", a.out)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
