"""Event 级来源支持指标存储（PHASE-15 LINE B / 要求 8、9、10）。

## 五个指标，五种口径，禁止相加

    evidence_count        直连证据行数（物理行数）
    fact_count            关联事实去重数
    single_fact_publishers 单个事实内最大独立发布方数
    event_publishers      = max(single_fact_publishers)   ← 多源判定只看这个
    folded_publishers     转载折叠后发布方数（同篇稿折 1、同集团并 1）
    union_publishers      跨事实并集，仅诊断
    raw_domains           域名去重数，仅诊断

真实库里这六个数经常互不相等，差额就是各类虚高：

    union > event      不同事实由不同来源支撑（A 社报 A 事、B 社报 B 事）
    raw  > event       域名数虚高（同集团多域名、未登记域名各算一个）

## 为什么必须落表而不是每次现算

现算的话，`source_graph` 的登记表一改，历史事件的来源数就跟着变，
而没有任何记录说明"上次报的是 3，为什么这次是 2"。落表后每次计算都留
`computed_at` 与 `basis`，指标变化可归因到登记表版本或证据变化。
"""

from __future__ import annotations

import json

import contracts as C
import event_evidence as EE

DDL = """
CREATE TABLE IF NOT EXISTS event_support (
    event_id               TEXT PRIMARY KEY,
    evidence_count         INTEGER NOT NULL DEFAULT 0,
    fact_count             INTEGER NOT NULL DEFAULT 0,
    single_fact_publishers INTEGER NOT NULL DEFAULT 0,
    event_publishers       INTEGER NOT NULL DEFAULT 0,
    folded_publishers      INTEGER NOT NULL DEFAULT 0,
    union_publishers       INTEGER NOT NULL DEFAULT 0,
    raw_domains            INTEGER NOT NULL DEFAULT 0,
    fact_conflict          INTEGER NOT NULL DEFAULT 0,
    is_multi_source        INTEGER NOT NULL DEFAULT 0,
    basis                  TEXT NOT NULL DEFAULT '',
    computed_at            TEXT NOT NULL,
    contract_version       TEXT NOT NULL DEFAULT '',
    derivation             TEXT NOT NULL DEFAULT 'DIRECT'
);
CREATE INDEX IF NOT EXISTS ix_esupport_multi
    ON event_support(is_multi_source, event_publishers);

CREATE TABLE IF NOT EXISTS event_support_detail (
    event_id  TEXT NOT NULL,
    fact_id   TEXT NOT NULL,
    publisher TEXT NOT NULL,
    domains   TEXT NOT NULL DEFAULT '',
    is_unknown INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (event_id, fact_id, publisher)
);
CREATE INDEX IF NOT EXISTS ix_esd_event ON event_support_detail(event_id);
"""


def ensure_schema(fs):
    owned = not fs.conn.in_transaction
    for stmt in [s.strip() for s in DDL.split(";") if s.strip()]:
        fs.conn.execute(stmt)
    if owned:
        fs.conn.commit()


def _payload(row) -> dict:
    p = row.get("payload")
    if isinstance(p, dict):
        return p
    if not p:
        return {}
    try:
        got = json.loads(p)
        return got if isinstance(got, dict) else {}
    except (TypeError, ValueError):
        return {}


def _record(fs, ev_row: dict, fact_id: str = "") -> dict:
    raw = fs.intel.get_raw_item(ev_row.get("raw_id") or "") or {}
    pay = _payload(ev_row)
    return {
        "evidence_id": ev_row.get("evidence_id"),
        "claim_id": ev_row.get("claim_id"),
        "fact_id": fact_id,
        "domain": ev_row.get("independence_group") or "",
        "title": raw.get("title") or "",
        "desc": ev_row.get("quote") or "",
        # 正文优先取 evidence.payload 里缓存的那份：事件层不重新抓网页，
        # 但要能用正文 8-gram 判"同一篇稿"，否则转载只能靠标题阈值猜。
        "body": pay.get("body") or "",
        "published_at": raw.get("published_at") or "",
        "url": raw.get("url") or pay.get("url") or "",
        "stance": ev_row.get("stance") or "",
        "independent": bool(pay.get("independent")),
        "tier": pay.get("tier") or "",
    }


def _facts_of_evidence(fs, evidence_id: str) -> list[str]:
    """一条证据属于哪些 Fact。可属多个（模型允许一证多事）。"""
    rows = fs.conn.execute(
        "SELECT fact_id FROM fact_evidence WHERE evidence_id=?", (evidence_id,)
    ).fetchall()
    return [r["fact_id"] for r in rows]


def compute(fs, event_id: str) -> C.IndependenceMetrics:
    """算一个事件的支持指标。纯读，不写库。

    证据来源优先级：
      1. `event_evidence` 直连（P15 真源）
      2. 若直连为空，退回 `event → claim → evidence` 链路（兼容未迁移事件），
         并在返回的 `basis` 里注明降级，避免"看起来算了其实没数据"。
    """
    import source_graph as sg

    links = EE.evidence_for_event(fs, event_id)
    derivation = "DIRECT"
    if not links:
        derivation = "FROM_CLAIM"
        links = _links_from_claims(fs, event_id)

    if not links:
        return C.IndependenceMetrics(
            event_id=event_id, basis="既无直连证据也无 claim 链路证据",
            fact_count=0)

    # 证据 → 所属 Fact 分组。直连行上带 fact_id 时以其为准，否则反查。
    by_fact: dict[str, list[dict]] = {}
    unassigned: list[dict] = []
    for lk in links:
        ev_row = fs.conn.execute("SELECT * FROM evidence WHERE evidence_id=?",
                                 (lk["evidence_id"],)).fetchone()
        if not ev_row:
            continue
        ev = dict(ev_row)
        fids = [lk["fact_id"]] if lk.get("fact_id") else _facts_of_evidence(
            fs, lk["evidence_id"])
        if not fids:
            unassigned.append(_record(fs, ev))
            continue
        for fid in fids:
            by_fact.setdefault(fid, []).append(_record(fs, ev, fid))

    facts_detail, union_orgs = [], set()
    best_orgs: set[str] = set()
    best_folded: set[str] = set()
    raw_domains: set[str] = set()
    basis: list[str] = []

    def _one_group(recs: list[dict]) -> tuple[set[str], set[str], set[str]]:
        unit = sg.independence_units(recs)
        orgs = {u["org"] for u in unit["units"] if u["org"]}
        unknown = set()
        for u in unit.get("unknown") or []:
            for d in u.get("domains") or []:
                if d:
                    unknown.add(sg._base_domain(d))
        doms = {r["domain"] for r in recs if r["domain"]}
        return orgs, (orgs | unknown), doms

    for fid, recs in sorted(by_fact.items()):
        orgs, folded, doms = _one_group(recs)
        union_orgs |= orgs
        raw_domains |= doms
        facts_detail.append({"fact_id": fid, "size": len(recs),
                             "orgs": sorted(orgs), "folded": sorted(folded),
                             "domains": sorted(doms)})
        if len(orgs) > len(best_orgs):
            best_orgs, best_folded = set(orgs), set(folded)
        elif len(orgs) == len(best_orgs) and len(folded) > len(best_folded):
            best_folded = set(folded)

    # 无法归属到任何 Fact 的证据：单列一组，不能悄悄丢掉 ——
    # 丢了就等于"这条证据不存在"，而它明明挂在这个事件上。
    if unassigned:
        orgs, folded, doms = _one_group(unassigned)
        union_orgs |= orgs
        raw_domains |= doms
        facts_detail.append({"fact_id": "", "size": len(unassigned),
                             "orgs": sorted(orgs), "folded": sorted(folded),
                             "domains": sorted(doms),
                             "note": "未归属 Fact 的证据"})
        if len(orgs) > len(best_orgs):
            best_orgs, best_folded = set(orgs), set(folded)
        basis.append(f"{len(unassigned)} 条证据未归属任何 Fact，单独成组")

    if len(best_orgs) >= 2:
        basis.append(f"单个事实最多由 {len(best_orgs)} 个独立发布方支持："
                     f"{sorted(best_orgs)}")
    if len(union_orgs) > len(best_orgs):
        basis.append(f"跨事实并集 {len(union_orgs)} 个发布方，大于单事实最大 "
                     f"{len(best_orgs)} —— 不计入多源，属不同事实由不同来源支撑")
    if len(raw_domains) > len(union_orgs):
        basis.append(f"域名数 {len(raw_domains)} 高于发布方数 {len(union_orgs)}"
                     f"（同集团多域名或身份未登记）")
    if derivation == "FROM_CLAIM":
        basis.append("直连表为空，已降级使用 claim 链路推导")

    # `fact_conflict` 必须真的是"冲突"，不能拿"含多个事实"冒充。
    # 一个事件里有 3 个事实，绝大多数情况是正常的粒度区分（签约/体检/官宣），
    # 不是互斥冲突。旧写法 `len(by_fact) > 1` 会把 7 个多事实事件全标成冲突，
    # 而 fact_conflicts 表里实际只有 2 对 —— 字段名与语义不符，等于让下游
    # 按"冲突数"读出一个"事实数"，是最难发现的那类错。
    conflicts = 0
    if by_fact:
        fids = tuple(by_fact.keys())
        q = ",".join("?" * len(fids))
        conflicts = fs.conn.execute(
            f"SELECT COUNT(*) FROM fact_conflicts "
            f"WHERE fact_a IN ({q}) OR fact_b IN ({q})",
            fids + fids).fetchone()[0]
        if conflicts:
            basis.append(f"涉及 {conflicts} 对互斥事实（事实并存，未互相覆盖）")

    return _finish(
        event_id, links, by_fact, facts_detail, best_orgs, best_folded,
        union_orgs, raw_domains, conflicts, basis, derivation)


def _finish(event_id, links, by_fact, facts_detail, best_orgs, best_folded,
            union_orgs, raw_domains, conflicts, basis,
            derivation) -> C.IndependenceMetrics:
    """组装指标对象。`folded_publishers` 不会小于 `event_publishers`：
    未登记身份的域名按域名保留，只增不减。"""
    folded = len(best_folded) if best_folded else len(best_orgs)
    return C.IndependenceMetrics(
        event_id=event_id, evidence_count=len(links), fact_count=len(by_fact),
        single_fact_publishers=len(best_orgs),
        event_publishers=len(best_orgs),
        folded_publishers=max(folded, len(best_orgs)),
        union_publishers=len(union_orgs), raw_domains=len(raw_domains),
        fact_conflict=conflicts,
        basis="; ".join([f"[{derivation}]"] + [b for b in basis if b]),
    )


def _links_from_claims(fs, event_id: str) -> list[dict]:
    """兼容路径：从 event_claims 推导证据，形态与直连行一致（补齐 fact_id）。"""
    out = []
    rows = fs.conn.execute(
        "SELECT evidence_id FROM evidence WHERE claim_id IN "
        "(SELECT claim_id FROM event_claims WHERE event_id=?)",
        (event_id,)).fetchall()
    for r in rows:
        fids = _facts_of_evidence(fs, r["evidence_id"])
        if fids:
            for fid in fids:
                out.append({"evidence_id": r["evidence_id"], "fact_id": fid,
                            "status": EE.ST_ACTIVE, "basis": EE.B_FROM_CLAIM,
                            "link_id": ""})
        else:
            out.append({"evidence_id": r["evidence_id"], "fact_id": "",
                        "status": EE.ST_ACTIVE, "basis": EE.B_FROM_CLAIM,
                        "link_id": ""})
    return out


def write(fs, event_id: str, *, metrics: C.IndependenceMetrics | None = None) -> dict:
    """算并落表。幂等：同输入两次写结果一致，只刷新 `computed_at`。"""
    m = metrics or compute(fs, event_id)
    detail = _detail_rows(fs, event_id)
    at = C.now_iso()
    derivation = "DIRECT" if EE.evidence_for_event(fs, event_id) else "FROM_CLAIM"
    fs.conn.execute(
        "INSERT INTO event_support (event_id,evidence_count,fact_count,"
        "single_fact_publishers,event_publishers,folded_publishers,"
        "union_publishers,raw_domains,fact_conflict,is_multi_source,basis,"
        "computed_at,contract_version,derivation) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(event_id) DO UPDATE SET "
        "evidence_count=excluded.evidence_count, fact_count=excluded.fact_count,"
        "single_fact_publishers=excluded.single_fact_publishers,"
        "event_publishers=excluded.event_publishers,"
        "folded_publishers=excluded.folded_publishers,"
        "union_publishers=excluded.union_publishers,"
        "raw_domains=excluded.raw_domains, fact_conflict=excluded.fact_conflict,"
        "is_multi_source=excluded.is_multi_source, basis=excluded.basis,"
        "computed_at=excluded.computed_at, derivation=excluded.derivation",
        (m.event_id, m.evidence_count, m.fact_count, m.single_fact_publishers,
         m.event_publishers, m.folded_publishers, m.union_publishers,
         m.raw_domains, int(m.fact_conflict), int(m.is_multi_source), m.basis,
         at, C.CONTRACT_VERSION, derivation))
    fs.conn.execute("DELETE FROM event_support_detail WHERE event_id=?",
                    (event_id,))
    for d in detail:
        fs.conn.execute(
            "INSERT OR IGNORE INTO event_support_detail (event_id,fact_id,"
            "publisher,domains,is_unknown) VALUES (?,?,?,?,?)",
            (event_id, d["fact_id"], d["publisher"], d["domains"],
             int(d["is_unknown"])))
    fs._touch()
    return m.as_dict()


def _detail_rows(fs, event_id: str) -> list[dict]:
    """逐 (fact, publisher) 落一行，供事后复算与人工核对。"""
    import source_graph as sg
    out = []
    links = EE.evidence_for_event(fs, event_id) or _links_from_claims(fs, event_id)
    seen_ids = {l["evidence_id"] for l in links}
    for eid in sorted(seen_ids):
        ev_row = fs.conn.execute("SELECT * FROM evidence WHERE evidence_id=?",
                                 (eid,)).fetchone()
        if not ev_row:
            continue
        ev = dict(ev_row)
        fids = _facts_of_evidence(fs, eid) or [""]
        rec = _record(fs, ev)
        unit = sg.independence_units([rec])
        for u in unit["units"]:
            if not u["org"]:
                continue
            for fid in fids:
                out.append({"fact_id": fid, "publisher": u["org"],
                            "domains": ",".join(sorted(u.get("domains") or [])),
                            "is_unknown": 0})
        for u in unit.get("unknown") or []:
            for d in u.get("domains") or []:
                for fid in fids:
                    out.append({"fact_id": fid, "publisher": f"DOMAIN:{d}",
                                "domains": d, "is_unknown": 1})
    return out


def read(fs, event_id: str) -> dict | None:
    r = fs.conn.execute("SELECT * FROM event_support WHERE event_id=?",
                        (event_id,)).fetchone()
    return dict(r) if r else None


def read_all(fs) -> list[dict]:
    return [dict(r) for r in fs.conn.execute(
        "SELECT * FROM event_support ORDER BY event_publishers DESC, event_id"
    ).fetchall()]


def summary(fs) -> dict:
    """全库汇总。**分别列出各口径**，不给"总数" —— 相加即虚增。"""
    rows = read_all(fs)
    dist = {}
    for r in rows:
        k = r["event_publishers"]
        dist[k] = dist.get(k, 0) + 1
    return {
        "events": len(rows),
        "multi_source_strict": sum(1 for r in rows if r["event_publishers"] >= 2),
        "multi_source_folded": sum(1 for r in rows if r["folded_publishers"] >= 2),
        "sum_event_publishers": sum(r["event_publishers"] for r in rows),
        "sum_union_publishers": sum(r["union_publishers"] for r in rows),
        "events_with_union_inflation":
            sum(1 for r in rows if r["union_publishers"] > r["event_publishers"]),
        "events_with_domain_inflation":
            sum(1 for r in rows if r["raw_domains"] > r["event_publishers"]),
        "distribution_by_publishers": dict(sorted(dist.items())),
        "fact_conflict_events": sum(1 for r in rows if r["fact_conflict"]),
    }


def compare_with_p14(fs) -> dict:
    """与 PHASE-14 写进 `events.independent_groups` 的旧口径逐事件比对。

    差异**不一定是错**：P14 的口径是"claim 链路 + 单事实最大集"，P15 增加了
    直连证据与更严的折叠。比对的价值是让差异可枚举，而不是让两套数并存
    却无人知道谁对。
    """
    p14 = {r["event_id"]: r["independent_groups"] for r in fs.conn.execute(
        "SELECT event_id, independent_groups FROM events").fetchall()}
    rows, diffs = [], []
    for r in read_all(fs):
        old = p14.get(r["event_id"])
        if old is None:
            continue
        rows.append({"event_id": r["event_id"], "p14": old,
                     "p15": r["event_publishers"]})
        if old != r["event_publishers"]:
            diffs.append({"event_id": r["event_id"], "p14": old,
                          "p15": r["event_publishers"],
                          "folded": r["folded_publishers"],
                          "union": r["union_publishers"]})
    return {"compared": len(rows), "same": len(rows) - len(diffs),
            "diff": len(diffs), "detail": diffs}
