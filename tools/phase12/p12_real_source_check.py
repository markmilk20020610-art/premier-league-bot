"""真实来源只读验证（FIO-PHASE-12 LINE B/D 验收第 4 层）。

只做三件事：GET 一个公开 RSS、解析它的 pubDate、把真实标题与真实发布时间
送进临时库跑一遍写入链路，然后对比「源站写的时间」与「证据行记的时间」。

**只读 GET**：不发任何写请求、不带认证、不去抓取正文页。
产物是文字报告，不是数据导入 —— 真实条目不会因此进入任何长期库。

用法：
    python tools/phase12/p12_real_source_check.py
    python tools/phase12/p12_real_source_check.py --feed <rss url> --limit 5
"""

import argparse
import json
import os
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import entities          # noqa: E402
import intel_bridge as B  # noqa: E402
import intel_store       # noqa: E402

DEFAULT_FEED = "https://feeds.bbci.co.uk/sport/football/rss.xml"
UA = "Mozilla/5.0 (compatible; FIO-PHASE-12 read-only verifier)"


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/rss+xml,"
                                                         "application/xml,text/xml"})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310
        return r.read().decode("utf-8", "replace"), r.status


def parse_items(xml, limit=5):
    """极简 RSS 解析：只取 title / link / pubDate，不引入第三方依赖。"""
    import re
    items = []
    for block in re.findall(r"<item\b.*?</item>", xml, re.S):
        def pick(tag):
            m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", block, re.S)
            if not m:
                return ""
            txt = m.group(1)
            txt = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", txt, flags=re.S)
            return re.sub(r"<[^>]+>", "", txt).strip()
        items.append({"title": pick("title"), "link": pick("link"),
                      "published": pick("pubDate")})
        if len(items) >= limit:
            break
    return items


def run_chain(item, tmpdir):
    """把一条真实条目送进临时库，返回证据行与关系行的关键字段。"""
    db = os.path.join(tmpdir, "real.db")
    os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
    os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "1"
    os.environ["FIO_INTEL_ENTITIES_ENABLED"] = "1"
    bridge = B.Bridge(db_path=db, round_key="2026-11-19T00:00:00Z")
    bridge.open()
    store = bridge._store
    try:
        entities.EntityRegistry(store).seed()
        prod = {"event_id": "ev_real", "title": item["title"],
                "article_title": item["title"], "event_fingerprint": "fp_real",
                "event_type": "OTHER", "evidence_status": "SINGLE_SOURCE",
                "evidence_url": item["link"],
                "evidence_refs": [{"url": item["link"], "title": item["title"]}],
                "domains": []}
        bridge.record_scan(prod, [item], observed_at="2026-11-19T00:00:00Z")
        bridge.record_claims(
            "ev_real",
            [{"claim_key": "real#1", "claim_text": item["title"],
              "claim_type": "UNVERIFIED_CLAIM", "predicate": ""}],
            [item], observed_at="2026-11-19T00:00:00Z")
        ev = store._conn.execute(
            "SELECT observed_at, payload FROM evidence").fetchall()
        rows = [{"observed_at": r["observed_at"],
                 "payload": json.loads(r["payload"] or "{}")} for r in ev]
        entities_n = store._conn.execute(
            "SELECT COUNT(*) FROM entities").fetchone()[0]
        return rows, entities_n
    finally:
        bridge.close()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--feed", default=DEFAULT_FEED)
    ap.add_argument("--limit", type=int, default=5)
    args = ap.parse_args(argv)

    print("=" * 78)
    print("FIO-PHASE-12 真实来源只读验证")
    print("=" * 78)
    print(f"feed: {args.feed}")

    try:
        xml, status = fetch(args.feed)
    except Exception as e:                         # noqa: BLE001
        print(f"GET 失败：{type(e).__name__}: {e}")
        print("结论：BLOCKED（网络不可达，未能完成第 4 层验收）")
        return 2

    print(f"HTTP {status} | {len(xml)} 字节")
    items = parse_items(xml, args.limit)
    print(f"解析到 {len(items)} 条\n")
    if not items:
        print("结论：FAIL（feed 里没有 item，可能格式变化）")
        return 1

    ok = 0
    for i, it in enumerate(items, 1):
        dt = B.parse_time_string(it["published"])
        flag = "OK " if dt else "MISS"
        if dt:
            ok += 1
        print(f"[{i}] {flag} pubDate={it['published']!r}")
        print(f"      title={it['title'][:70]}")
        if dt:
            print(f"      → {B.iso_with_offset(dt)}  (UTC {B.iso_utc(dt)})")

    print("\n--- 用第一条真实条目跑一遍写入链路 ---")
    tmpdir = tempfile.mkdtemp(prefix="p12real_")
    rows, ent_n = run_chain(dict(items[0]), tmpdir)
    if not rows:
        print("未写出证据行（该条与本主张无关联依据），链路未产生可比对数据")
    for r in rows:
        p = r["payload"]
        print(f"证据 observed_at = {r['observed_at']}")
        print(f"  published_at   = {p.get('published_at')!r}")
        print(f"  time_basis     = {p.get('time_basis')}")
        print(f"  recorded_at    = {p.get('recorded_at')}")
        print(f"  event_occurred = {p.get('event_occurred_at')!r} "
              f"({p.get('event_time_basis')})")
        same = (p.get("time_basis") == B.TIME_BASIS_PUBLISHED
                and r["observed_at"] == p.get("published_at_iso"))
        print(f"  → 落库时间{'等于' if same else '不等于'}源站发布时间")
    print(f"临时库实体数：{ent_n}（含种子）")
    print(f"\n解析成功 {ok}/{len(items)}")
    print("结论：" + ("PASS" if ok == len(items) else "PARTIAL"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
