"""真实报道批量重放引擎（FIO-PHASE-13 LINE F）。

## 它做什么

读 `replay_dataset.json` 里的一批真实 URL，逐篇只读 GET、抽正文、落一份
可追溯记录到独立 sqlite（默认 `replay.db`），并支持断点续跑。

## 三条不做的事

1. **不改业务判定。** 正文质量用现成的 `body_pipeline.extract_one`（含八类
   质量判据与门禁），时间解析用 `intel_bridge` 的 `parse_time_string` /
   `iso_utc`，重放层不另立一套口径——否则「重放通过」与「生产行为」是两件事。
2. **不把标题当正文。** 取不到正文就是 `BODY_UNAVAILABLE` / `BODY_PARTIAL`，
   照实记，不拿 RSS 摘要凑数。这是本模块最不愿意妥协的一条。
3. **不重复写。** `article_id` 是主键；已有终态记录默认跳过，只有 `--force`
   才重抓。连跑两次不会把同一条报道变成两条统计。

## 为什么时间要存三种

`published_raw` 是源站原样给的字符串（含它自己的时区写法），
`published_iso` 是保留偏移的规范化值，`published_utc` 是跨来源可比的 UTC。
只留最后一种就再也回不去「它原本写的是 GMT 还是 +0800」，
而时区写错正是关系时间轴塌掉的常见原因。

`first_seen_at` 才是「我们什么时候看到这条」，与发布时间严格分开存。
"""

import datetime
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

import body_pipeline                                    # noqa: E402
import evidence as ev                                   # noqa: E402
import intel_bridge as ib                               # noqa: E402

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

BODY_OK = "BODY_OK"
BODY_PARTIAL = "BODY_PARTIAL"
BODY_UNAVAILABLE = "BODY_UNAVAILABLE"
FETCH_FAILED = "FETCH_FAILED"

TERMINAL = (BODY_OK, BODY_PARTIAL)

SCHEMA = """
CREATE TABLE IF NOT EXISTS replay_articles (
    article_id      TEXT PRIMARY KEY,
    category        TEXT NOT NULL DEFAULT '',
    feed            TEXT NOT NULL DEFAULT '',
    url             TEXT NOT NULL,
    canonical_url   TEXT NOT NULL DEFAULT '',
    domain          TEXT NOT NULL DEFAULT '',
    rss_title       TEXT NOT NULL DEFAULT '',
    rss_published   TEXT NOT NULL DEFAULT '',
    http_status     INTEGER NOT NULL DEFAULT 0,
    fetch_ms        INTEGER NOT NULL DEFAULT 0,
    content_length  INTEGER NOT NULL DEFAULT 0,
    body_status     TEXT NOT NULL DEFAULT 'NOT_FETCHED',
    reason_codes    TEXT NOT NULL DEFAULT '[]',
    title           TEXT NOT NULL DEFAULT '',
    published_raw   TEXT NOT NULL DEFAULT '',
    published_iso   TEXT NOT NULL DEFAULT '',
    published_utc   TEXT NOT NULL DEFAULT '',
    first_seen_at   TEXT NOT NULL DEFAULT '',
    body_sha256     TEXT NOT NULL DEFAULT '',
    body_chars      INTEGER NOT NULL DEFAULT 0,
    body_text       TEXT NOT NULL DEFAULT '',
    attempts        INTEGER NOT NULL DEFAULT 0,
    last_error      TEXT NOT NULL DEFAULT '',
    updated_at      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_replay_body ON replay_articles(body_sha256);
"""


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


# ==================== 存储 ====================
class ReplayStore:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    def get(self, article_id):
        r = self.conn.execute(
            "SELECT * FROM replay_articles WHERE article_id=?",
            (article_id,)).fetchone()
        return dict(r) if r else None

    def all(self):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM replay_articles ORDER BY category, article_id")]

    def upsert(self, rec):
        cols = sorted(rec)
        sql = (f"INSERT INTO replay_articles ({','.join(cols)}) "
               f"VALUES ({','.join('?' * len(cols))}) "
               f"ON CONFLICT(article_id) DO UPDATE SET "
               + ",".join(f"{c}=excluded.{c}" for c in cols
                          if c != "article_id"))
        self.conn.execute(sql, tuple(rec[c] for c in cols))
        self.conn.commit()

    def counts(self):
        out = {}
        for r in self.conn.execute(
                "SELECT body_status, COUNT(*) n FROM replay_articles "
                "GROUP BY body_status"):
            out[r["body_status"]] = r["n"]
        return out


# ==================== 抓取 ====================
def http_fetch(url, timeout=15):
    """只读 GET。返回 (http_status, body_bytes, elapsed_ms, error)。"""
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            status = getattr(r, "status", 200) or 200
            return status, body, int((time.perf_counter() - t0) * 1000), ""
    except urllib.error.HTTPError as e:
        return int(getattr(e, "code", 0) or 0), b"", \
            int((time.perf_counter() - t0) * 1000), f"HTTPError: {e.code}"
    except Exception as e:                             # noqa: BLE001
        return 0, b"", int((time.perf_counter() - t0) * 1000), \
            f"{type(e).__name__}: {e}"


def _time_fields(pub_raw):
    """源站时间 → (raw, 保留偏移的 ISO, UTC)。解析不了就都留空。"""
    raw = (pub_raw or "").strip()
    if not raw:
        return "", "", ""
    dt = ib.parse_time_string(raw)
    if dt is None:
        return raw, "", ""
    return raw, ib.iso_with_offset(dt), ib.iso_utc(dt)


def replay_one(store, art, *, fetcher=None, timeout=15, seen_at=None,
               snapshot_dir=""):
    """处理一篇报道并落库。返回该篇的记录 dict。

    `fetcher(url, timeout)` 可注入，测试用假抓取器跑全流程而不打网络。
    """
    fetcher = fetcher or http_fetch
    aid = art.get("article_id") or ""
    url = art.get("url") or ""
    rec = {
        "article_id": aid,
        "category": art.get("category") or "",
        "feed": art.get("feed") or "",
        "url": url,
        "canonical_url": ev.canonical_url(url),
        "domain": ev.extract_domain(url),
        "rss_title": art.get("title") or "",
        "rss_published": art.get("published_raw") or "",
        "http_status": 0,
        "fetch_ms": 0,
        "content_length": 0,
        "body_status": FETCH_FAILED,
        "reason_codes": "[]",
        "title": "",
        "published_raw": "",
        "published_iso": "",
        "published_utc": "",
        "first_seen_at": seen_at or now_iso(),
        "body_sha256": "",
        "body_chars": 0,
        "body_text": "",
        "attempts": 1,
        "last_error": "",
        "updated_at": now_iso(),
    }

    status, body, ms, err = fetcher(url, timeout)
    rec["http_status"] = int(status or 0)
    rec["fetch_ms"] = int(ms or 0)
    rec["content_length"] = len(body or b"")
    if err or not body:
        # 取不到正文不是「质量不合格」，是「没取到」。两者在报告里必须分开，
        # 否则「正文可用率」会把网络失败算成抽取能力不足。
        rec["body_status"] = FETCH_FAILED
        rec["last_error"] = err or "empty body"
        rec["published_raw"], rec["published_iso"], rec["published_utc"] = \
            _time_fields(rec["rss_published"])
        store.upsert(rec)
        return rec

    try:
        got = body_pipeline.extract_one(url, body, rss_title=rec["rss_title"])
    except Exception as e:                             # noqa: BLE001
        rec["body_status"] = FETCH_FAILED
        rec["last_error"] = f"EXTRACT: {type(e).__name__}: {e}"
        store.upsert(rec)
        return rec

    text = got.get("text") or ""
    rec["title"] = got.get("title_used") or got.get("title") or rec["rss_title"]
    rec["reason_codes"] = json.dumps(got.get("reason_codes") or [],
                                     ensure_ascii=False)
    rec["body_chars"] = len(text)
    rec["body_text"] = text
    rec["body_sha256"] = _sha256(text) if text else ""

    # 时间优先用正文页给的，页面没有才回落到 RSS 的 pubDate。
    page_pub = (got.get("published") or "").strip()
    raw, iso, utc = _time_fields(page_pub or rec["rss_published"])
    rec["published_raw"], rec["published_iso"], rec["published_utc"] = raw, iso, utc

    if got.get("status") == body_pipeline.STATUS_SUCCESS and got.get("gate_passed"):
        rec["body_status"] = BODY_OK
    elif len(text) >= 300:
        # 门禁没过但有 300 字以上正文：可用但不达标，单独一档，
        # 不和 BODY_OK 混在一起算「正文可用率」的分子。
        rec["body_status"] = BODY_PARTIAL
    else:
        rec["body_status"] = BODY_UNAVAILABLE

    if snapshot_dir:
        os.makedirs(snapshot_dir, exist_ok=True)
        path = os.path.join(snapshot_dir, f"{aid}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"# {rec['title']}\n# {url}\n# published: {rec['published_raw']}\n"
                    f"# first_seen_at: {rec['first_seen_at']}\n\n{text}")

    store.upsert(rec)
    return rec


def _sha256(s):
    import hashlib
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# ==================== 批跑 ====================
def run(dataset, db_path, *, limit=0, force=False, max_attempts=2,
        sleep=1.0, timeout=15, snapshot_dir="", fetcher=None, log=None):
    """批量重放。断点续跑：已有终态记录默认跳过。"""
    log = log or (lambda *a: None)
    store = ReplayStore(db_path)
    articles = list((dataset or {}).get("articles") or [])
    if limit:
        articles = articles[:int(limit)]
    stats = {"total": len(articles), "ran": 0, "skipped_done": 0,
             "ok": 0, "partial": 0, "unavailable": 0, "failed": 0}
    try:
        for art in articles:
            aid = art.get("article_id") or ""
            prev = store.get(aid)
            if prev and not force and prev.get("body_status") in TERMINAL:
                stats["skipped_done"] += 1
                continue
            # 重试只针对「没拿到字节」这一类：拿到了但正文不合格，重抓一百次
            # 也一样，反复请求只会给对方站点添麻烦。
            attempt, rec = 0, None
            while True:
                attempt += 1
                rec = replay_one(store, art, fetcher=fetcher, timeout=timeout,
                                 snapshot_dir=snapshot_dir)
                rec["attempts"] = (prev or {}).get("attempts", 0) + attempt
                store.upsert(rec)
                if rec["body_status"] != FETCH_FAILED or attempt >= max_attempts:
                    break
                time.sleep(min(2 ** (attempt - 1), 4))
            stats["ran"] += 1
            key = {"BODY_OK": "ok", "BODY_PARTIAL": "partial",
                   "BODY_UNAVAILABLE": "unavailable"}.get(rec["body_status"], "failed")
            stats[key] += 1
            log(f"  {aid:7s} {rec['body_status']:16s} "
                f"http={rec['http_status']:<4d} {rec['body_chars']:>6d}字 "
                f"{rec['domain']}")
            if fetcher is None:
                time.sleep(max(0.0, sleep))
    finally:
        store.close()
    return stats


def main(argv=None):
    import argparse
    here = os.path.dirname(os.path.abspath(__file__))
    p = argparse.ArgumentParser(description="PHASE-13 真实报道重放")
    p.add_argument("--dataset", default=os.path.join(here, "replay_dataset.json"))
    p.add_argument("--db", default=os.path.join(here, "replay.db"))
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--force", action="store_true")
    p.add_argument("--sleep", type=float, default=1.0)
    p.add_argument("--timeout", type=float, default=15)
    p.add_argument("--snapshots", default="")
    a = p.parse_args(argv)

    from tools.phase13 import replay_dataset as rd
    ds = rd.load(a.dataset)
    snap = a.snapshots or os.path.join(os.path.dirname(a.db), "bodies")
    print(f"数据集 {a.dataset} / {len(ds.get('articles') or [])} 篇 → {a.db}")
    stats = run(ds, a.db, limit=a.limit, force=a.force, sleep=a.sleep,
                timeout=a.timeout, snapshot_dir=snap, log=print)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    st = ReplayStore(a.db)
    print("库内状态:", json.dumps(st.counts(), ensure_ascii=False))
    st.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
