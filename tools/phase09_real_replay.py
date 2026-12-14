"""PHASE-09 D2：真实来源只读 GET 回放（不是 fixture）。

只做三件事：
  1. 用 NetworkPolicy(ALLOW_READONLY) 对**公网页面**发有限次 GET，落字节 + sha256；
  2. 从页面本身抽标题 / 摘要 / 发布时间（不手写文案，避免「人工指定」）；
  3. 按真实链路（intel_bridge.record_scan → record_claims）写隔离库，
     再让 entities.derive_relationships 自己推导关系。

输出：JSON 证据台账 + 人读摘要。库与 fixture 链路完全分开（不同 DB 文件）。
"""
import datetime
import hashlib
import html as html_mod
import json
import os
import pathlib
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import intel_bridge as IB          # noqa: E402
import intel_store as S            # noqa: E402
from tools.phase02 import common as C  # noqa: E402

# 真实页面（2026-11-18 只读抓取时确实存在）。顺序即业务顺序：
#   先任命 → 再离任 → 再新任命，时间线必须按发生顺序写，生命周期才闭合得起来。
TARGETS = [
    {
        "key": "E1_chelsea_appoint",
        "label": "切尔西任命马雷斯卡（2024-06-03）",
        "urls": [
            "https://www.bbc.com/sport/football/articles/c3ggzz1441xo",
            "https://www.skysports.com/football/news/11668/13143982/"
            "enzo-maresca-italian-leaves-leicester-to-replace-mauricio-pochettino-as-chelsea-head-coach",
        ],
    },
    {
        "key": "E2_chelsea_departure",
        "label": "马雷斯卡离开切尔西（2026-01-01）",
        "urls": [
            "https://www.bbc.com/sport/football/articles/c8exj6w3y41o",
            "https://www.skysports.com/football/news/11095/13489078/"
            "enzo-maresca-chelsea-head-coach-leaves-premier-league-club",
        ],
    },
    {
        "key": "E3_city_appoint",
        "label": "曼城任命马雷斯卡（2026-06-29）",
        "urls": [
            "https://www.bbc.com/sport/football/articles/ckg8jkxzgjyo",
            "https://www.skysports.com/football/news/11679/13548297/"
            "enzo-maresca-to-manchester-city-italians-connections-with-club-make-this-deal-"
            "sensible-but-can-pep-guardiolas-replacement-bring-success",
        ],
    },
]

PUBLISHER_OF = {
    "bbc.com": "BBC Sport",
    "bbc.co.uk": "BBC Sport",
    "skysports.com": "Sky Sports",
    "www.skysports.com": "Sky Sports",
}


def _domain(url):
    m = re.match(r"https?://([^/]+)", url)
    host = (m.group(1) if m else "").lower()
    return host[4:] if host.startswith("www.") else host


def _text_of(raw_html):
    t = re.sub(r"<script.*?</script>", " ", raw_html, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = html_mod.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t).strip()


def _meta(raw_html, *names):
    for name in names:
        m = re.search(
            r'<meta[^>]+(?:property|name)=["\']%s["\'][^>]+content=["\']([^"\']+)' % re.escape(name),
            raw_html, re.I)
        if m:
            return html_mod.unescape(m.group(1)).strip()
        m = re.search(
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']%s["\']' % re.escape(name),
            raw_html, re.I)
        if m:
            return html_mod.unescape(m.group(1)).strip()
    return ""


def extract(url, body_bytes):
    """从真实字节里抽字段。抽不到就留空，绝不补写。"""
    raw = body_bytes.decode("utf-8", "replace")
    title = _meta(raw, "og:title", "twitter:title")
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
        title = html_mod.unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else ""
    title = re.sub(r"\s*[-|]\s*BBC Sport\s*$", "", title).strip()
    desc = _meta(raw, "og:description", "description")
    published = _meta(raw, "article:published_time", "article:published", "datePublished")
    if not published:
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', raw)
        published = m.group(1) if m else ""
    text = _text_of(raw)
    if not desc:
        desc = text[:280]
    return {"title": title, "desc": desc[:400], "published": published,
            "text_chars": len(text)}


def fetch(url, policy, out_dir, idx):
    import time
    import urllib.error
    import urllib.request

    def _once(u):
        req = urllib.request.Request(
            u, headers={"User-Agent": "fio-phase09/1.0 (read-only replay)"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read(3 * 1024 * 1024)

    rec = {"url": url, "attempted_at": C.now_iso()}
    last_err = ""
    for attempt in (1, 2):
        try:
            status, ctype, body = _once(url)
            rec.update({"http_status": status, "content_type": ctype})
            break
        except urllib.error.HTTPError as e:
            last_err = "HTTPError %s" % e.code
            rec["http_status"] = e.code
        except Exception as e:                    # noqa: BLE001
            last_err = "%s: %s" % (type(e).__name__, e)
            rec["http_status"] = None
        if attempt == 1:
            # 只重试一次：单次超时/被限流不等于源站不可用。重试本身要留痕，
            # 不能让人以为一次就成功。
            rec["retried"] = True
            policy.record(url, rec.get("http_status"), "retry:" + last_err)
            time.sleep(2.0)
    else:
        rec["error"] = last_err
        policy.record(url, rec.get("http_status"), last_err)
        return rec, None

    rec["bytes"] = len(body)
    rec["sha256"] = hashlib.sha256(body).hexdigest()
    name = "%02d_%s.html" % (idx, _domain(url).replace(".", "_"))
    path = out_dir / name
    path.write_bytes(body)
    rec["saved_as"] = str(path)
    policy.record(url, rec["http_status"], "ok")
    rec.update(extract(url, body))
    rec["domain"] = _domain(url)
    rec["publisher"] = PUBLISHER_OF.get(rec["domain"], rec["domain"])
    return rec, body


def main():
    out_dir = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else
                           r"D:/英超/deliverables/FIO-PHASE-09-EXECUTION-01/evidence/real_get")
    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = out_dir / "real_get_replay.db"
    if db_path.exists():
        db_path.unlink()

    total_urls = sum(len(t["urls"]) for t in TARGETS)
    policy = C.NetworkPolicy(mode="ALLOW_READONLY", max_calls=total_urls + 2)
    ledger = {"mode": "READ_ONLY_GET_REPLAY", "started_at": C.now_iso(),
              "policy": None, "events": [], "notes": []}

    with policy:
        idx = 0
        for tgt in TARGETS:
            records = []
            for url in tgt["urls"]:
                idx += 1
                rec, body = fetch(url, policy, out_dir, idx)
                records.append(rec)
            ok = [r for r in records if r.get("http_status") == 200 and r.get("title")]
            ledger["events"].append({
                "key": tgt["key"], "label": tgt["label"],
                "records": records,
                "usable": len(ok),
                "observed_at": (ok[0].get("published") if ok else "") or "",
            })

    ledger["policy"] = policy.report()

    # ---- 走真实写入链路 ----
    os.environ["FIO_INTEL_DB_PATH"] = str(db_path)
    os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1"
    os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "1"
    os.environ["FIO_INTEL_ENTITIES_ENABLED"] = "1"
    os.environ["FIO_INTEL_SIGNALS_ENABLED"] = "1"

    write_log = []
    for ev in ledger["events"]:
        usable = [r for r in ev["records"] if r.get("http_status") == 200 and r.get("title")]
        if not usable:
            write_log.append({"key": ev["key"], "skipped": "NO_USABLE_RECORD"})
            continue
        # 生产口径：claim 取 records[0] 的标题与发布方，其余记录逐条挂证据。
        # 顺序固定为 BBC 在前（同域= SELF），Sky 在后（异域 → CONTENT）。
        bbc_first = sorted(usable, key=lambda r: 0 if "bbc" in r["domain"] else 1)
        items = [{"url": r["url"], "link": r["url"], "title": r["title"],
                  "desc": r.get("desc") or "", "publisher": r["publisher"],
                  "domain": r["domain"], "published": r.get("published") or ""}
                 for r in bbc_first]
        head = bbc_first[0]
        prod_event = {
            "event_id": "real_" + ev["key"],
            "title": head["title"],
            "article_title": head["title"],
            "evidence_status": "SINGLE_SOURCE",
            "evidence_url": head["url"],
            "event_fingerprint": "fp_" + ev["key"],
            "event_type": "",
            "evidence_refs": [{"url": r["url"]} for r in bbc_first],
            "domains": sorted({r["domain"] for r in bbc_first}),
            "_origin": "REAL_GET_REPLAY",
        }
        observed_at = ev.get("observed_at") or ""
        if not observed_at:
            write_log.append({"key": ev["key"], "skipped": "NO_PUBLISHED_TIME"})
            continue
        b = IB.Bridge()
        b.open()
        st = b.record_scan(prod_event, items, observed_at=observed_at)
        st2 = b.record_claims(st.get("resolved_event_id") or prod_event["event_id"],
                              [{"title": head["title"], "publisher": head["publisher"],
                                "domain": head["domain"]}],
                              items, observed_at=observed_at)
        b.close()
        write_log.append({"key": ev["key"], "observed_at": observed_at,
                          "event_id": st.get("resolved_event_id"),
                          "claims_written": st2.get("written"),
                          "relationships_written": st2.get("relationships_written"),
                          "evidence_written": st2.get("evidence_written"),
                          "errors": (st2.get("errors") or [])[:6]})

    ledger["writes"] = write_log

    # ---- 读回：关系 + 证据 tier + 溯源 ----
    con = S.open_store(str(db_path))
    rows = []
    for r in con._conn.execute(
            "SELECT relationship_id, subject_id, predicate, object_id, valid_from,"
            " valid_to, verification_status, confidence, evidence_refs FROM relationships"):
        subj = con.get_entity(r["subject_id"]) or {}
        obj = con.get_entity(r["object_id"]) or {}
        rows.append({
            "relationship_id": r["relationship_id"],
            "subject": subj.get("canonical_name"), "predicate": r["predicate"],
            "object": obj.get("canonical_name"),
            "valid_from": r["valid_from"], "valid_to": r["valid_to"],
            "verification_status": r["verification_status"],
            "confidence": r["confidence"],
            "evidence_refs": r["evidence_refs"],
        })
    ledger["relationships"] = rows

    ev_rows = []
    for e in con._conn.execute(
            "SELECT evidence_id, claim_id, raw_id, stance, independence_group, payload"
            " FROM evidence"):
        p = e["payload"]
        p = json.loads(p) if isinstance(p, str) and p else (p or {})
        ev_rows.append({"evidence_id": e["evidence_id"], "claim_id": e["claim_id"],
                        "raw_id": e["raw_id"], "stance": e["stance"],
                        "tier": p.get("tier"), "independent": p.get("independent"),
                        "basis": p.get("basis"), "independence_key": p.get("independence_key")})
    ledger["evidence"] = ev_rows

    claims = [dict(c) for c in con._conn.execute(
        "SELECT claim_id, claim_key, predicate, claim_text, claim_status FROM claims")]
    ledger["claims"] = claims
    raws = [dict(c) for c in con._conn.execute(
        "SELECT raw_id, url, title, published_at, source_id FROM raw_items")]
    ledger["raw_items"] = raws
    ledger["counts"] = con.counts()
    con.close()

    (out_dir / "real_get_ledger.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")

    print("== 只读 GET ==")
    for ev in ledger["events"]:
        print(" --", ev["key"], ev["label"], "| usable", ev["usable"], "| at", ev["observed_at"])
        for r in ev["records"]:
            print("    %-6s %-9s %s" % (r.get("http_status"), r.get("bytes"), r["url"][:96]))
            print("           title:", (r.get("title") or "")[:92])
    print("\n== 写入 ==")
    for w in write_log:
        print("  ", w)
    print("\n== 关系 ==")
    for r in rows:
        print("   %s %s -> %s | from=%s to=%s | %s conf=%s" % (
            r["predicate"], r["subject"], r["object"], r["valid_from"],
            r["valid_to"] or "(open)", r["verification_status"], r["confidence"]))
        print("      refs:", str(r["evidence_refs"])[:160])
    print("\n== 证据 ==")
    for e in ev_rows:
        print("   %s tier=%-8s basis=%-20s indep=%s group=%s raw=%s" % (
            e["evidence_id"], e["tier"], e["basis"], e["independent"],
            e["independence_key"], e["raw_id"]))
    print("\n== claims ==")
    for c in claims:
        print("   %-22s [%s] %s" % (c["claim_key"], c["predicate"], (c["claim_text"] or "")[:70]))
    print("\ncounts:", ledger["counts"])
    print("ledger:", out_dir / "real_get_ledger.json")


if __name__ == "__main__":
    main()
