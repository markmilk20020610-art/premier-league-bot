"""FIO-PHASE-08 P8-01｜独立来源口径对账（旧口径 vs 新规则 vs 新代码）。

三个数字必须分清，否则「修好了」这句话没有意义：

  ① distinct_domains_old
     旧系统实际口径 —— `COUNT(DISTINCT independence_group)`。字段里存的是域名，
     所以「转载」和「同一家媒体的两篇稿」都被当成不同来源。这是**已报告的旧值**。

  ② recommend_new_rule_on_old_rows
     把 P8-01 的规则套在**同一批旧数据**上算出来的组数。
     它与 ① 的差 = 规则本身的效果（转载折叠 + 同发布方折叠 + 排除自证）。

  ③ claim_independence_on_new_rows
     新代码在新数据上自行给出的结果（读 payload 里的 tier / independent）。
     ② 与 ③ 必须相等 —— 不等说明「代码没按规则执行」，是本工具最重要的检查。

用法：
    python tools/phase08/independence_report.py <before.db> <after.db>
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for _p in (REPO, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import evidence as EV                                      # noqa: E402
import intel_bridge as IB                                  # noqa: E402
import intel_store as S                                    # noqa: E402


def _domains_old(store, cid):
    return store._conn.execute(
        "SELECT COUNT(DISTINCT independence_group) FROM evidence WHERE claim_id=?",
        (cid,)).fetchone()[0]


def _rows(store, cid):
    return [dict(r) for r in store._conn.execute(
        "SELECT * FROM evidence WHERE claim_id=? ORDER BY evidence_id", (cid,)).fetchall()]


def _new_rule_on_rows(store, cid, rows):
    """用 P8-01 的规则重算这批旧行；不依赖 payload 里的新字段。

    标题必须从 raw_items 取回来：转载判定（相似度 ≥ 0.80）靠的就是标题词，
    只拿 URL 去算会让每条记录各自成组，算出来的组数虚高。
    """
    raw = {r["raw_id"]: dict(r) for r in store._conn.execute(
        "SELECT raw_id, title, url FROM raw_items").fetchall()}
    recs = []
    for r in rows:
        p = r.get("payload")
        if isinstance(p, str):
            try:
                p = json.loads(p or "{}")
            except Exception:                              # noqa: BLE001
                p = {}
        p = p or {}
        url = p.get("url") or (raw.get(r.get("raw_id")) or {}).get("url") or ""
        if not url:
            continue
        recs.append({"url": url,
                     "title": (raw.get(r.get("raw_id")) or {}).get("title") or "",
                     "desc": "", "publisher": "", "feed_origin": ""})
    if not recs:
        return 0
    # 原发域名：优先取 basis=ORIGIN_TEXT 那几行的域名（主张就是从那篇抽出来的），
    # 没有才退回「本 claim 出现最多的域名」。旧行没有 claim 域名，只能这样反推。
    origin_doms = {}
    for r in rows:
        p = r.get("payload")
        if isinstance(p, str):
            try:
                p = json.loads(p or "{}")
            except Exception:                              # noqa: BLE001
                p = {}
        if (p or {}).get("basis") == "ORIGIN_TEXT":
            d = r.get("independence_group") or ""
            if d:
                origin_doms[d] = origin_doms.get(d, 0) + 1
    if not origin_doms:
        for r in rows:
            d = r.get("independence_group") or ""
            if d:
                origin_doms[d] = origin_doms.get(d, 0) + 1
    claim_dom = max(origin_doms, key=origin_doms.get) if origin_doms else ""
    m = IB._independence_map(recs)
    groups = {}
    for url, (label, trusted, gdoms) in m.items():
        if claim_dom and claim_dom in gdoms:
            continue
        if not trusted:
            continue
        groups.setdefault(label, 0)
        groups[label] += 1
    return len(groups)


def report(tag, db, has_new_api):
    print("\n" + "=" * 92)
    print("%s   %s" % (tag, db))
    print("=" * 92)
    if not os.path.isfile(db):
        print("库不存在，跳过")
        return {}
    store = S.open_store(db)
    try:
        total = store._conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
        claims = [r["claim_id"] for r in store._conn.execute(
            "SELECT claim_id FROM claims ORDER BY claim_id").fetchall()]
        print("evidence 行数 %d ｜ claims %d" % (total, len(claims)))
        print("%-22s %7s %9s %9s %9s %9s" %
              ("claim_id", "证据数", "旧域数组", "新规则", "新代码", "差"))
        sums = {"rows": 0, "old": 0, "rule": 0, "new": 0}
        mism = []
        for cid in claims:
            rows = _rows(store, cid)
            old = _domains_old(store, cid)
            rule = _new_rule_on_rows(store, cid, rows)
            if has_new_api:
                new = IB.claim_independence(store, cid)["independent_sources"]
            else:
                new = -1
            sums["rows"] += len(rows)
            sums["old"] += old
            sums["rule"] += rule
            if new >= 0:
                sums["new"] += new
            if has_new_api and new != rule:
                mism.append((cid, rule, new))
            print("%-22s %7d %9d %9d %9s %9s"
                  % (cid, len(rows), old, rule,
                     new if new >= 0 else "-",
                     (new - rule) if has_new_api else "-"))
        if mism:
            print("!! 规则与代码不一致：%s" % mism[:5])
        else:
            print("规则与代码一致：全部 claim 的 ②==③")
        print("合计：证据 %d 条 ｜ 旧口径组数 %d ｜ 新规则组数 %d ｜ 新代码组数 %s"
              % (sums["rows"], sums["old"], sums["rule"],
                 sums["new"] if has_new_api else "-"))
        return sums
    finally:
        store.close()


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    before = report("① 修复前（旧代码 + 旧口径）", argv[1], has_new_api=False)
    after = report("② 修复后（新代码 + 新口径）", argv[2], has_new_api=True)
    if before and after:
        print("\n" + "-" * 92)
        print("口径变化：旧口径 %d 组 → 新口径 %d 组（同一批 %d 条证据，降幅 %.1f%%）"
              % (before["old"], after["new"], after["rows"],
                 100.0 * (before["old"] - after["new"]) / (before["old"] or 1)))
        if after["rule"] == after["new"]:
            print("规则一致：把同一套规则套在旧数据上得到 %d 组，与新代码逐 claim 结果完全相同。"
                  % after["rule"])
            print("也就是说，差异全部来自**口径**，不是来自代码少算或多算。")
        else:
            print("注意：规则复算 %d 组、新代码 %d 组，两者不等，需逐条排查。"
                  % (after["rule"], after["new"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
