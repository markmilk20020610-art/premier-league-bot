"""FIO-PHASE-06 C 线｜真实来源只读探测（FIO-P6-C-READONLY-REPLAY-01 / C2）。

做四件事，每件都走**真实**函数，不自写解析：
  1. 从 feed_registry 读真实来源清单（不凭记忆编 URL）；
  2. 对选定来源执行一次 HTTP GET（只读，无 POST）；
  3. 用 bot._parse_feed_items 解析真实响应体；
  4. 用 bot._filter_items_by_sport 做真实领域过滤。

严格不做：POST / 写生产库 / 调 AI / 发 Telegram / 改注册表 / 起定时任务。

用法：
    python tools/phase06/probe_readonly_sources.py [--timeout 20]
输出：stdout 的人类可读表 + 末尾一段 JSON（供报告引用）。
"""

import argparse
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import bot
import feed_registry as FR

UA = "FIO-Phase06-ReadOnlyProbe/1.0 (+dev, no-write)"

# 选定来源：官方 / 顶级权威 / 综合体育 / 小报 / 降级源各取代表。
WANTED = ("thefa", "premierleague", "bbc_football", "skysports_news",
          "dailymail_football", "thesun_football")

# Guardian：**不在** feed_registry 里。只为回答「它是否适合作为新增来源」而探测，
# 不代表它已被采纳——注册表本批不允许改。
CANDIDATE_GUARDIAN = "https://www.theguardian.com/football/rss"


def http_get(url, timeout):
    """一次只读 GET。返回 dict（无论成败都有记录，不抛）。"""
    rec = {"url": url, "requested_at": datetime.datetime.now(
        datetime.timezone.utc).isoformat(), "method": "GET"}
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            rec.update({"status": r.status,
                        "content_type": r.headers.get("Content-Type", ""),
                        "bytes": len(body),
                        "final_url": r.geturl()})
            rec["elapsed_ms"] = int((time.time() - t0) * 1000)
            rec["_body"] = body
    except urllib.error.HTTPError as e:
        rec.update({"status": e.code, "error": "HTTPError",
                    "content_type": e.headers.get("Content-Type", "") if e.headers else "",
                    "bytes": 0, "elapsed_ms": int((time.time() - t0) * 1000)})
    except Exception as e:                          # noqa: BLE001
        rec.update({"status": None, "error": "%s: %s" % (type(e).__name__, e),
                    "bytes": 0, "elapsed_ms": int((time.time() - t0) * 1000)})
    return rec


def duplicates(items):
    """同一批条目内的重复：按 link 与 title 两个口径分别数。"""
    links = [i.get("link") for i in items if i.get("link")]
    titles = [(i.get("title") or "").strip().lower() for i in items]
    return {"dup_links": len(links) - len(set(links)),
            "dup_titles": len(titles) - len(set(titles))}


def probe_registered(spec, timeout):
    rec = http_get(spec["feed_url"], timeout)
    body = rec.pop("_body", None)
    rec.update({"feed_id": spec["source_id"], "name": spec["publisher"],
                "domain": spec["domain"], "in_registry": True,
                "scope": spec["source_scope"], "item_check": spec.get("item_check"),
                "enabled": spec["enabled"],
                "registry_status": spec["verification_status"],
                "registry_verified_at": spec.get("verified_at", "")})
    if body is None:
        rec["parse"] = {"ok": False, "reason": "NO_BODY"}
        return rec
    try:
        items = bot._parse_feed_items(body, spec["feed_url"])
        rec["parse"] = {"ok": True, "items": len(items)}
    except Exception as e:                          # noqa: BLE001
        rec["parse"] = {"ok": False, "reason": "%s: %s" % (type(e).__name__, e)}
        return rec
    rec["duplicates"] = duplicates(items)
    # 真实领域过滤（综合体育源必须逐条分类）
    try:
        kept = bot._filter_items_by_sport(items, spec["feed_url"],
                                          scope=spec["source_scope"],
                                          label=spec["source_id"],
                                          item_check=spec.get("item_check"))
        rec["sport_filter"] = {"in": len(items), "kept": len(kept)}
    except Exception as e:                          # noqa: BLE001
        rec["sport_filter"] = {"error": "%s: %s" % (type(e).__name__, e)}
    rec["sample"] = [{"title": i.get("title", "")[:80],
                      "publisher": i.get("publisher", ""),
                      "published": str(i.get("published", ""))} for i in items[:3]]
    return rec


def probe_fallback(spec, timeout):
    """注册表声称这些源走降级可用 —— 实测降级 URL 今天还给不给条目。"""
    fb = bot.FEED_FALLBACKS.get(spec["feed_url"])
    if not fb:
        return {"url": None, "note": "注册表无降级 URL"}
    rec = http_get(fb, timeout)
    body = rec.pop("_body", None)
    rec["fallback_url"] = fb
    if body is None:
        rec["parse"] = {"ok": False, "reason": "NO_BODY"}
        return rec
    try:
        items = bot._parse_feed_items(body, spec["feed_url"], feed_origin=fb)
        rec["parse"] = {"ok": True, "items": len(items)}
        rec["duplicates"] = duplicates(items)
        rec["sample"] = [{"title": i.get("title", "")[:70]} for i in items[:2]]
    except Exception as e:                          # noqa: BLE001
        rec["parse"] = {"ok": False, "reason": "%s: %s" % (type(e).__name__, e)}
    return rec


def probe_candidate(url, timeout):
    rec = http_get(url, timeout)
    body = rec.pop("_body", None)
    rec.update({"feed_id": "guardian_candidate", "name": "The Guardian",
                "in_registry": False, "note": "不在 feed_registry，仅探测可行性"})
    if body is None:
        rec["parse"] = {"ok": False, "reason": "NO_BODY"}
        return rec
    try:
        items = bot._parse_feed_items(body, url)
        rec["parse"] = {"ok": True, "items": len(items)}
        rec["duplicates"] = duplicates(items)
        rec["sample"] = [{"title": i.get("title", "")[:80]} for i in items[:3]]
    except Exception as e:                          # noqa: BLE001
        rec["parse"] = {"ok": False, "reason": "%s: %s" % (type(e).__name__, e)}
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=int, default=20)
    args = ap.parse_args()

    by_id = {f["source_id"]: f for f in FR.FEEDS}
    rows = []
    for fid in WANTED:
        if fid not in by_id:
            rows.append({"feed_id": fid, "error": "NOT_IN_REGISTRY"})
            continue
        r = probe_registered(by_id[fid], args.timeout)
        if r.get("status") != 200 or (r.get("parse") or {}).get("items", 0) == 0:
            r["fallback"] = probe_fallback(by_id[fid], args.timeout)
        rows.append(r)
    rows.append(probe_candidate(CANDIDATE_GUARDIAN, args.timeout))

    print("FIO-PHASE-06 C2｜真实来源只读 GET 探测")
    print("=" * 116)
    print("探测时刻：%s" % datetime.datetime.now(datetime.timezone.utc).isoformat())
    print("方法：HTTP GET（无 POST）｜UA=%s" % UA)
    print("注册表来源总数：%d ｜ 本次探测：%d 个注册来源 + 1 个候选来源"
          % (len(FR.FEEDS), len(WANTED)))
    print("RSS_FEEDS（实际采集用，enabled+可用校验）：%d" % len(FR.RSS_FEEDS))
    print()
    print("%-20s %-6s %-34s %8s %7s %-26s %6s %6s %6s"
          % ("feed_id", "状态", "content-type", "字节", "ms", "解析", "条数", "过滤后", "重复"))
    print("-" * 116)
    for r in rows:
        if r.get("error"):
            print("%-20s %s" % (r["feed_id"], r["error"]))
            continue
        p = r.get("parse") or {}
        sf = r.get("sport_filter") or {}
        d = r.get("duplicates") or {}
        print("%-20s %-6s %-34s %8d %7d %-26s %6s %6s %6s"
              % (r["feed_id"], str(r.get("status")),
                 (r.get("content_type") or "-")[:34],
                 r.get("bytes", 0), r.get("elapsed_ms", 0),
                 ("OK" if p.get("ok") else "FAIL:" + str(p.get("reason"))[:18]),
                 p.get("items", "-"), sf.get("kept", "-"),
                 "%s/%s" % (d.get("dup_links", "-"), d.get("dup_titles", "-"))))
    print("-" * 116)
    ok = [r for r in rows if r.get("status") == 200]
    print()
    print("降级源实测（注册表标 DEGRADED_FALLBACK 的源）")
    print("-" * 116)
    for r in rows:
        fb = r.get("fallback")
        if not fb:
            continue
        p = fb.get("parse") or {}
        print("  %-18s fallback=%-6s %-34s 条数=%s  %s"
              % (r["feed_id"], str(fb.get("status")),
                 (fb.get("content_type") or "-")[:34],
                 p.get("items", "-"), (fb.get("fallback_url") or "")[:60]))
    print()
    print("HTTP 200：%d / %d ｜ 解析成功：%d ｜ 有条目：%d"
          % (len(ok), len(rows),
             sum(1 for r in rows if (r.get("parse") or {}).get("ok")),
             sum(1 for r in rows if (r.get("parse") or {}).get("items", 0))))
    print()
    print("---- JSON ----")
    print(json.dumps([{k: v for k, v in r.items() if k != "_body"} for r in rows],
                     ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
