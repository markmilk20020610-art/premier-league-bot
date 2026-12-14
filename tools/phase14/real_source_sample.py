"""LINE B 真实来源样本采集（原创 / 转载 / 通稿 / 同集团多域名）。

## 为什么要新采样本

PHASE-13 的 55 篇语料里 **0 条转载**：674 个真实跨域配对最高相似度 0.571。
在那种语料上，"REPRINT / WIRE 分支"永远执行不到，能力只能靠构造用例证明。
任务书允许"在不替换原始 55 篇的前提下，新增独立真实样本集，并分别报告
样本来源和获取时间"——本脚本就是那个独立样本集。

## 做法

1. 抓 4 个真实 RSS（BBC / Guardian / Sky / Standard），记录 URL 与抓取时间；
2. 跨域配对，按标题相似度排序，挑最像的若干对；
3. 抓这些文章的正文，算 8-gram 重合——**正文才是转载的判据**；
4. 输出 JSON：每条样本的来源、抓取时间、标题、正文摘要、配对判定。

构造样本一律不进这个文件；真实/构造分开统计由报告负责。
"""

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

FEEDS = [
    ("bbc.co.uk", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("theguardian.com", "https://www.theguardian.com/football/rss"),
    ("skysports.com", "https://www.skysports.com/rss/12040"),
    ("standard.co.uk", "https://www.standard.co.uk/sport/football/rss"),
    ("mirror.co.uk", "https://www.mirror.co.uk/sport/?service=rss"),
]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def parse_feed(domain, url):
    out = []
    try:
        raw = fetch(url)
    except Exception as e:                         # noqa: BLE001
        return out, f"{type(e).__name__}: {e}"
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        return out, f"XML: {e}"
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        desc = (item.findtext("description") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        if not title or not link:
            continue
        out.append({"domain": domain, "title": title,
                    "desc": html.unescape(re.sub(r"<[^>]+>", " ", desc))[:600],
                    "url": link, "published_at": pub, "body": ""})
    return out, ""


def text_of(html_bytes):
    try:
        s = html_bytes.decode("utf-8", "ignore")
    except Exception:                              # noqa: BLE001
        return ""
    s = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?is)<p[^>]*>", "\n", s)
    s = re.sub(r"(?is)<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return "\n".join(x.strip() for x in s.split("\n") if len(x.strip()) > 40)


def shingles(text, n=8):
    words = re.findall(r"[a-z0-9']+", (text or "").lower())
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / len(a | b) if inter else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--pairs", type=int, default=8)
    ap.add_argument("--max-fetch", type=int, default=14)
    args = ap.parse_args()

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    items, feed_log = [], []
    for domain, url in FEEDS:
        got, err = parse_feed(domain, url)
        feed_log.append({"domain": domain, "url": url, "items": len(got),
                         "error": err})
        items.extend(got)
        time.sleep(0.5)

    # 标题相似度：用 evidence 的同一套函数，避免"采集口径"和"生产口径"两套
    import evidence as ev
    def sim(a, b):
        ra = {"title": a["title"], "desc": a.get("desc") or "",
              "desc_tokens": ev._tokens(a.get("desc") or "")}      # noqa: SLF001
        rb = {"title": b["title"], "desc": b.get("desc") or "",
              "desc_tokens": ev._tokens(b.get("desc") or "")}      # noqa: SLF001
        return ev._report_similarity(ra, rb)                        # noqa: SLF001

    pairs = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            if a["domain"] == b["domain"]:
                continue
            s = sim(a, b)
            if s >= 0.35:
                pairs.append({"a": a, "b": b, "title_sim": round(s, 3)})
    pairs.sort(key=lambda p: -p["title_sim"])

    fetched = 0
    checked = []
    for p in pairs[: args.pairs]:
        if fetched >= args.max_fetch:
            break
        for side in ("a", "b"):
            if p[side]["body"]:
                continue
            if fetched >= args.max_fetch:
                break
            try:
                p[side]["body"] = text_of(fetch(p[side]["url"]))
                fetched += 1
            except Exception as e:                 # noqa: BLE001
                p[side]["body_error"] = f"{type(e).__name__}: {e}"
            time.sleep(0.4)
        ha, hb = shingles(p["a"]["body"]), shingles(p["b"]["body"])
        # 真实判定：用生产同一套函数（source_graph.propagation_decision）
        import source_graph as sg
        kind, why = sg.propagation_decision(p["a"], p["b"])
        unit = sg.independence_units([p["a"], p["b"]])
        checked.append({
            "decision": kind,
            "decision_reasons": why,
            "independent_units": unit["count"],
            "units": [{"org": u["org"], "domains": u["domains"],
                       "kinds": u["kinds"]} for u in unit["units"]],
            "body_a": (p["a"]["body"] or "")[:6000],
            "body_b": (p["b"]["body"] or "")[:6000],
            "domain_a": p["a"]["domain"], "title_a": p["a"]["title"],
            "url_a": p["a"]["url"],
            "domain_b": p["b"]["domain"], "title_b": p["b"]["title"],
            "url_b": p["b"]["url"],
            "title_similarity": p["title_sim"],
            "body_8gram_shared": len(ha & hb) if (ha and hb) else None,
            "body_chars": [len(p["a"]["body"]), len(p["b"]["body"])],
            "wire_credit": bool(re.search(
                r"\b(PA|Press Association|Reuters|Associated Press)\b",
                (p["a"]["body"] or "") + (p["b"]["body"] or ""))),
        })

    result = {
        "fetched_at": started,
        "method": "RSS + 正文抓取；跨域标题相似度 >=0.35 的配对全部记录，"
                  "按相似度取前 N 对抓正文算 8-gram 重合",
        "feeds": feed_log,
        "items": len(items),
        "candidate_pairs": len(pairs),
        "bodies_fetched": fetched,
        "checked_pairs": checked,
        "note": "真实样本；与构造用例分开统计。0 条转载时如实记 0，不用构造样本补位。",
    }
    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in result.items() if k != "checked_pairs"},
                     ensure_ascii=False, indent=1))
    for c in checked:
        print(f"  {c['title_similarity']:.3f} {c['domain_a']:16} vs "
              f"{c['domain_b']:16} shared8={c['body_8gram_shared']} "
              f"wire={c['wire_credit']} :: {c['title_a'][:50]}")


if __name__ == "__main__":
    main()
