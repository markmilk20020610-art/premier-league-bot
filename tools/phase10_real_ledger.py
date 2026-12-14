"""PHASE-10 LINE D：30+ 真实报道逐篇 GET 留档。

从 RSS 台账里筛出含人物+俱乐部（即潜在关系事件）的报道，
逐篇只读 GET 正文页，记录状态码/字节/SHA-256/发布时间，
并跑当前实体解析，生成 REAL_SOURCE_LEDGER.csv。
"""
import hashlib
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, r"D:/yuewei-intelligence-dev")
import entities as E  # noqa: E402

HERE = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-10-EXECUTION-01")
LEDGER_RAW = HERE / "evidence/real_sources/real_source_ledger_raw.json"
PAGES = HERE / "evidence/pages"
PAGES.mkdir(parents=True, exist_ok=True)

UA = "fio-phase10/1.0 (read-only research)"


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 fio-phase10"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return resp.status, resp.read(3 * 1024 * 1024)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception as e:  # noqa: BLE001
        return None, b""


def person_and_club(title):
    det = E.detect(title or "")
    p = [d for d in det if d["type"] in ("PERSON", "REFEREE", "AGENT")]
    c = [d for d in det if d["type"] == "CLUB"]
    return p, c


def main():
    recs = json.loads(LEDGER_RAW.read_text(encoding="utf-8"))
    # 筛选：标题含人名或俱乐部（潜在关系事件）
    rel_keywords = re.compile(
        r"appoint|sack|leave|left|depart|sign|contract|transfer|join|deal|"
        r"resign|steps down|head coach|manager|boss|coach|captain|injury|"
        r"ban|suspend|retire|dies|quit|sold|buy", re.I)
    candidates = []
    for r in recs:
        if not r.get("url"):
            continue
        p, c = person_and_club(r["title"])
        if (p or c) and rel_keywords.search(r["title"]):
            candidates.append((r, p, c))

    print(f"候选报道 {len(candidates)} 篇，取前 35 篇做正文 GET")

    ledger = []
    for i, (r, p, c) in enumerate(candidates[:35]):
        url = r["url"]
        status, body = fetch(url)
        sha = hashlib.sha256(body).hexdigest() if body else ""
        # 留档页面字节
        if body:
            (PAGES / f"art_{i+1:02d}.html").write_bytes(body)
        # 正文抽取（粗略：去 script/style 后取文本）
        text = ""
        if body:
            t = body.decode("utf-8", "replace")
            t = re.sub(r"<script.*?</script>", "", t, flags=re.S)
            t = re.sub(r"<style.*?</style>", "", t, flags=re.S)
            text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()
        rec = {
            "idx": i + 1,
            "source": r["feed"],
            "url": url,
            "title": r["title"],
            "published": r["published"],
            "fetched_at": now_iso(),
            "http_status": status,
            "bytes": len(body),
            "sha256": sha[:16],
            "body_extracted": bool(len(text) > 500),
            "has_person": bool(p),
            "has_club": bool(c),
            "detect_persons": ", ".join(sorted({(x.get("canonical") or x["name"]) for x in p})),
            "detect_clubs": ", ".join(sorted({x["name"] for x in c})),
            "person_resolved_to_seed": bool(any(
                x.get("canonical") and x["canonical"].lower() in {
                    n.lower() for t, n, a in E.SEED_ENTITIES if t == "PERSON"
                } for x in p)),
        }
        ledger.append(rec)
        print(f"[{i+1:02d}] {status} {len(body):7d}B sha={sha[:12]} "
              f"person={len(p)} club={len(c)} | {r['title'][:55]}")

    # 写 CSV
    import csv
    out = HERE / "REAL_SOURCE_LEDGER.csv"
    cols = ["idx", "source", "url", "title", "published", "fetched_at",
            "http_status", "bytes", "sha256", "body_extracted", "has_person",
            "has_club", "detect_persons", "detect_clubs", "person_resolved_to_seed"]
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in ledger:
            w.writerow(r)

    # 统计
    ok = sum(1 for r in ledger if r["http_status"] == 200)
    has_p = sum(1 for r in ledger if r["has_person"])
    has_c = sum(1 for r in ledger if r["has_club"])
    resolved = sum(1 for r in ledger if r["person_resolved_to_seed"])
    print(f"\n=== 统计 ===")
    print(f"总数 {len(ledger)}, HTTP 200 {ok}, 正文抽取 {sum(1 for r in ledger if r['body_extracted'])}")
    print(f"含人物 {has_p}, 含俱乐部 {has_c}, 人物归一种子 {resolved}")
    print(f"LEDGER -> {out}")


if __name__ == "__main__":
    main()
