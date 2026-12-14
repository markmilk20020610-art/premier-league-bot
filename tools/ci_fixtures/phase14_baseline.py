"""PHASE-14 隔离基线库的 CI 等价夹具生成器（确定性、无真实正文）。

## 为什么需要它

`tests/phase15/test_e2e_scenarios.py::T2_RealReplay` 的 5 项测试读一个硬编码的
本地 PHASE-14 库（含 2026-11-19 抓取的真实新闻正文，第三方版权内容，
且是 WAL 活库、字节哈希不稳定）。该库不在版本控制内，Linux CI 上因路径不存在
而 `unittest.skip`，于是远端扩展回归出现 5 个 SKIP。

本脚本在 CI 里**从零重建**一个结构等价的隔离库：
  - 表结构直接来自 `intel_store.DDL`（与真实链路同一份 schema，不另写一套）；
  - 43 claim / 49 evidence / 49 event / 49 raw_item / 6 source 的规模与断言一致；
  - 保留 4 类真实形态：一claim多fact（S01）、数字冲突（S05）、
    一证多事件（S06）、一事件多fact（S07）；
  - 所有正文/标题为合成占位文本，不含任何真实报道正文、用户数据或凭据；
  - 所有时间戳固定，输出库可重复生成（同一脚本 → 同一逻辑内容）。

## 不做什么

不连生产库、不读真实凭据、不改测试断言、不改 SKIP 条件语义、
不复制未知来源的本地数据库、不把 NEED_MORE_DATA 改成 READY。
本夹具只让**原有 5 项测试在 CI 上真实执行**，它不是真实 P14 数据的替身声明：
引用数字时必须注明远端跑的是结构等价 CI 夹具，真实语料回放仍在本地交付物上完成。

用法：
    python tools/ci_fixtures/phase14_baseline.py --out <path.db> [--manifest <json>]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import intel_store as IS  # noqa: E402

# 固定时间戳：保证同一输入生成逻辑内容完全一致
AT = "2026-11-19T00:00:00+00:00"
N_CLAIMS, N_EVIDENCE, N_EVENTS = 43, 49, 49
# 使用真实注册表中的域名（只借用身份映射，不引入任何真实报道文本）
DOMAINS = ("bbc.co.uk", "theguardian.com", "skysports.com",
           "standard.co.uk", "mirror.co.uk", "dailymail.com")
ORG = {"bbc.co.uk": "bbc", "theguardian.com": "gmg", "skysports.com": "sky-uk",
       "standard.co.uk": "esi-media", "mirror.co.uk": "reach",
       "dailymail.com": "dmg"}
TIER = {"bbc.co.uk": "TIER1", "theguardian.com": "TIER1",
        "skysports.com": "TIER1", "standard.co.uk": "TIER1",
        "mirror.co.uk": "LOW_TRUST", "dailymail.com": "LOW_TRUST"}


def _fid(prefix: str, i: int) -> str:
    return f"{prefix}_{i:012x}"


def _remove_db(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        try:
            Path(str(path) + suffix).unlink()
        except FileNotFoundError:
            pass


def build(path: Path) -> dict:
    """生成结构等价基线库，返回可验证的清单。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _remove_db(path)

    # 用真实链路的 schema 建库；不写 schema.py、不动生产仓
    store = IS.open_store(str(path), create=True)
    conn = store._conn
    try:
        # ---- 6 个来源（发布方身份映射来自已提交的 source_graph 注册表）----
        source_ids = []
        for i, dom in enumerate(DOMAINS, 1):
            sid = _fid("src", i)
            source_ids.append(sid)
            payload = {"publisher": dom, "org": ORG[dom],
                       "identity_status": "VERIFIED",
                       "identity_basis": "AUTHORED_PUBLIC_MASTHEAD",
                       "registry_version": "p14-src-1"}
            conn.execute(
                "INSERT INTO sources (source_id,domain,name,credibility_tier,"
                "independence_group,registered,payload,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (sid, dom, dom, TIER[dom], ORG[dom], 1,
                 json.dumps(payload, sort_keys=True), AT, AT))

        # ---- 证据分配：43 claims / 49 evidence ----
        # C1 三条数字冲突证据 → S01 一claim多fact + S05 数字冲突
        # C2 两条同题证据   → 同一事实的多来源折叠
        # C3/C4/C5 各两条同题证据；其余一条
        ev_of_claim: dict[int, list[int]] = {i: [] for i in range(1, N_CLAIMS + 1)}
        ev = 1
        ev_of_claim[1] = [1, 2, 3]
        ev = 4
        ev_of_claim[2] = [ev, ev + 1]
        ev += 2
        for ci in (3, 4, 5):
            ev_of_claim[ci] = [ev, ev + 1]
            ev += 2
        for ci in range(6, N_CLAIMS + 1):
            ev_of_claim[ci] = [ev]
            ev += 1
        assert ev - 1 == N_EVIDENCE, (ev, N_EVIDENCE)

        # ---- 49 raw_items / 43 claims / 49 evidence ----
        for ci in range(1, N_CLAIMS + 1):
            cid = _fid("clm", ci)
            subject = f"p:fx-subject-{ci:02d}"
            predicate = ("DEPARTURE" if ci == 1 else
                         "APPOINTMENT" if ci == 2 else "OTHER")
            base_title = (
                f"FIXTURE Alpha manager departs after {10 * ci} matches"
                if ci == 1 else
                "FIXTURE Beta appointed as manager" if ci == 2 else
                f"FIXTURE item {ci} synthetic headline")
            claim_text = f"Synthetic claim {ci} for CI structural fixture"
            conn.execute(
                "INSERT INTO claims (claim_id,claim_key,claim_type,claim_text,"
                "predicate,event_id,subject_key,claim_status,first_seen_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (cid, f"fx#{ci:04d}#{predicate}", "UNVERIFIED_CLAIM", claim_text,
                 predicate, "", subject, "UNVERIFIED", AT, AT))

            for j, ei in enumerate(ev_of_claim[ci]):
                eid = _fid("evd", ei)
                rid = _fid("raw", ei)
                dom = DOMAINS[(ei - 1) % len(DOMAINS)]
                sid = _fid("src", DOMAINS.index(dom) + 1)
                # C1 三条数字不同 → cg.signature.numbers 不同 → DIFFERENT/NUMBER
                if ci == 1:
                    title = f"FIXTURE Alpha manager departs after {10 * ei} matches"
                else:
                    title = base_title  # 同 claim 内多条同题 → SAME_FACT
                conn.execute(
                    "INSERT INTO raw_items (raw_id,source_id,url,canonical_url,"
                    "title,published_at,content_hash,kind,extraction_status,"
                    "raw_path,payload,first_seen_at,updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (rid, sid, f"https://{dom}/ci-fixture/{ei}",
                     f"https://{dom}/ci-fixture/{ei}", title, AT,
                     f"fxhash{ei:04d}", "news", "OK", "", "{}", AT, AT))
                # P14 派生标注：每条证据一个唯一 fact_id，回放后一一对应，
                # 既触发 verify_against_p14 的真实检查，又不会造成一证多事。
                payload = {"fact_id": _fid("fct", ei),
                           "fixture": "synthetic-ci-1"}
                conn.execute(
                    "INSERT INTO evidence (evidence_id,claim_id,raw_id,source_id,"
                    "stance,independence_group,quote,observed_at,payload) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (eid, cid, rid, sid, "SUPPORTS", dom, "", AT,
                     json.dumps(payload, sort_keys=True)))

        # ---- 49 events ----
        # E1 挂 C1+C2 → 一事件多 fact（S07）
        # E2 再挂 C1 → C1 的证据进入两个事件（S06）
        for ei in range(1, N_EVENTS + 1):
            eid = _fid("evt", ei)
            if ei == 1:
                claim_ids = [_fid("clm", 1), _fid("clm", 2)]
            elif ei == 2:
                claim_ids = [_fid("clm", 1)]
            else:
                claim_ids = [_fid("clm", 3 + ((ei - 3) % (N_CLAIMS - 2)))]
            conn.execute(
                "INSERT INTO events (event_id,title,event_type,importance,"
                "evidence_status,independent_groups,evidence_refs,domains,"
                "first_seen_at,updated_at,payload) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (eid, f"FIXTURE event {ei}", "OTHER", "", "SINGLE_SOURCE", 0,
                 "[]", "[]", AT, AT,
                 json.dumps({"fixture": "synthetic-ci-1",
                             "support_version": "p14-evt-support-1"},
                            sort_keys=True)))
            for cid in claim_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO event_claims (event_id,claim_id) "
                    "VALUES (?,?)", (eid, cid))
        conn.commit()

        counts = {}
        for table in ("sources", "raw_items", "claims", "evidence", "events",
                      "event_claims", "clusters", "entities"):
            counts[table] = conn.execute(
                f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    finally:
        store.close()

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"path": str(path), "size": path.stat().st_size,
            "sha256": digest, "counts": counts,
            "generator": "tools/ci_fixtures/phase14_baseline.py",
            "fixture_version": "synthetic-ci-1",
            "timestamp": AT, "domains": list(DOMAINS),
            "claims": N_CLAIMS, "evidence": N_EVIDENCE, "events": N_EVENTS}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, help="目标隔离库路径")
    ap.add_argument("--manifest", default="", help="可选：输出 JSON 清单")
    a = ap.parse_args(argv)
    got = build(Path(a.out))
    if a.manifest:
        p = Path(a.manifest)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(got, ensure_ascii=False, indent=1) + "\n",
                     encoding="utf-8")
    print(json.dumps(got, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
