"""PHASE-10 LINE D：真实来源只读扩样探针。

只读 GET 多个公开足球 RSS/网页，抽取标题/摘要/发布时间，落盘为
JSON 台账 + 逐页字节留档。不写生产库、不建关系、不人工指定结果。
"""
import hashlib
import html as _html
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve().parent
OUT_DIR = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-10-EXECUTION-01/evidence/real_sources")
PAGES_DIR = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-10-EXECUTION-01/evidence/pages")
OUT_DIR.mkdir(parents=True, exist_ok=True)
PAGES_DIR.mkdir(parents=True, exist_ok=True)

FEEDS = [
    ("BBC", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("SkySports", "https://www.skysports.com/rss/12040"),
    ("SkyTransfers", "https://www.skysports.com/rss/11095"),
    ("Guardian", "https://www.theguardian.com/football/rss"),
]

UA = "fio-phase10/1.0 (read-only research)"


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = resp.read(3 * 1024 * 1024)
            return resp.status, body, resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, b"", ""
    except Exception as e:  # noqa: BLE001
        return None, b"", f"{type(e).__name__}: {e}"


def strip_tags(s):
    return _html.unescape(re.sub(r"<[^>]+>", " ", s or ""))


def parse_rss(body):
    text = body.decode("utf-8", "replace")
    items = re.findall(r"<item>(.*?)</item>", text, re.S)
    out = []
    for it in items:
        def grp(pat):
            m = re.search(pat, it, re.S)
            return _html.unescape(m.group(1).strip()) if m else ""
        title = grp(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>")
        desc = grp(r"<description>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</description>")
        link = grp(r"<link>(.*?)</link>")
        pub = grp(r"<pubDate>(.*?)</pubDate>") or grp(r"<dc:date>(.*?)</dc:date>")
        if title:
            out.append({"title": title, "desc": strip_tags(desc),
                        "link": link, "published": pub})
    return out


def main():
    records = []
    for name, url in FEEDS:
        status, body, ctype = fetch(url)
        if status != 200:
            records.append({"feed": name, "url": url, "http_status": status,
                            "bytes": 0, "error": ctype})
            print(f"[FEED] {name} status={status}")
            continue
        items = parse_rss(body)
        print(f"[FEED] {name} 200, {len(items)} items")
        for it in items:
            rec = {
                "feed": name,
                "url": it["link"],
                "title": it["title"],
                "desc": it["desc"][:400],
                "published": it["published"],
                "fetched_at": now_iso(),
                "http_status": 200,
                "bytes": 0,
                "sha256": "",
            }
            records.append(rec)

    # 保存台账
    ledger_path = OUT_DIR / "real_source_ledger_raw.json"
    ledger_path.write_text(json.dumps(records, ensure_ascii=False, indent=1),
                           encoding="utf-8")
    print(f"\n[TOTAL] {len(records)} records -> {ledger_path}")

    # 输出摘要供人工/下游分析
    print("\n=== 标题采样 ===")
    for r in records[:60]:
        print(f"  [{r['feed']:12s}] {r['title'][:80]}")


if __name__ == "__main__":
    main()
