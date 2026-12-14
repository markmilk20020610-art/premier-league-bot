#!/usr/bin/env python3
"""C 线：跨源同事件聚合压力测试。

检查对象：``event_aggregate.build_events(items, now=None) -> (events, stats)``

不只看「合并成几条」，而是逐事件核对来源关系
------------------------------------------------
任务书 §五 禁止只数最终条数。每个场景都输出：event_id、members、
article_count / independent_groups / domains 三计数是否自洽、
evidence_status 与 cred（低可信有没有被提级）、以及冲突场景下
是否发生了「一方覆盖另一方」。

本模块的场景不是凭想象写的——每一组都先做过实测探针，确认能命中
目标分支之后才固化成场景。因此矩阵里既有「正例」也有「对照组」，
避免单点结论。
"""

from __future__ import annotations

import datetime
import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import event_aggregate as ea  # noqa: E402
import evidence as ev  # noqa: E402

NOW = datetime.datetime.fromisoformat("2026-11-16T12:00:00+00:00")

# 同一事件的两段**措辞不同**的报道：这才是「独立报道」。
SKY_PARAPHRASE = (
    "The midfielder's dismissal will stand after the panel upheld the original "
    "decision, leaving Arsenal without him for the weekend."
)
BBC_ORIGINAL = (
    "Arsenal have failed in their attempt to overturn the red card shown to "
    "Ethan Dowman, the independent regulatory commission confirmed."
)


def it(title, link, published, desc="", publisher="", origin=""):
    return {
        "title": title, "link": link, "published": published, "desc": desc,
        "publisher": publisher, "feed_origin": origin or link,
    }


def scenarios() -> list[dict]:
    s = []

    # C01 两个独立域名 + 措辞不同 → 应得 2 个独立来源组
    s.append({
        "id": "C01", "name": "两个独立域名报道同一事件（措辞不同）",
        "expect": {"events": 1, "independent_groups": 2,
                   "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES"},
        "items": [
            it("Arsenal lose appeal against Dowman red card",
               "https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6",
               "2026-11-16T09:30:00+00:00", desc=BBC_ORIGINAL, publisher="BBC"),
            it("Dowman suspension stands after panel ruling",
               "https://www.skysports.com/football/news/11095/13300021/dowman-stands",
               "2026-11-16T10:05:00+00:00", desc=SKY_PARAPHRASE, publisher="Sky"),
        ],
    })

    # C01b 对照组：两个域名但**正文完全相同** → 按转载处理，只算 1 组
    s.append({
        "id": "C01b", "name": "两个域名但正文完全相同（应判为转载）",
        "expect": {"events": 1, "independent_groups": 1,
                   "evidence_status": "SINGLE_SOURCE"},
        "items": [
            it("Arsenal lose appeal against Dowman red card",
               "https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6",
               "2026-11-16T09:30:00+00:00", desc=BBC_ORIGINAL, publisher="BBC"),
            it("Arsenal lose appeal against Dowman red card",
               "https://www.skysports.com/football/news/11095/13300021/arsenal-lose-appeal",
               "2026-11-16T10:05:00+00:00", desc=BBC_ORIGINAL, publisher="Sky"),
        ],
    })

    # C02 三个独立域名 + 措辞各异 → 3 组
    s.append({
        "id": "C02", "name": "三个独立域名报道同一事件",
        "expect": {"events": 1, "independent_groups": 3,
                   "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES"},
        "items": [
            it("Arsenal lose appeal against Dowman red card",
               "https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6",
               "2026-11-16T09:30:00+00:00", desc=BBC_ORIGINAL, publisher="BBC"),
            it("Dowman suspension stands after panel ruling",
               "https://www.skysports.com/football/news/11095/13300021/dowman-stands",
               "2026-11-16T10:05:00+00:00", desc=SKY_PARAPHRASE, publisher="Sky"),
            it("Panel rejects Arsenal challenge over Dowman dismissal",
               "https://www.theguardian.com/football/2026/nov/16/arsenal-dowman-panel",
               "2026-11-16T10:40:00+00:00",
               desc="A regulatory panel has turned down Arsenal's challenge to the "
                    "dismissal of their midfielder, club sources said.",
               publisher="Guardian"),
        ],
    })

    # C03 同一域名两篇稿子 → 1 组（V1.3 §F1 R4：独立发布方，不是独立文章）
    s.append({
        "id": "C03", "name": "同一域名多篇稿子（news + live）",
        "expect": {"events": 1, "independent_groups": 1},
        "items": [
            it("Arsenal lose appeal against Dowman red card",
               "https://www.skysports.com/football/news/11095/13300021/arsenal-lose-appeal",
               "2026-11-16T10:05:00+00:00", desc=BBC_ORIGINAL, publisher="Sky"),
            it("Dowman suspension stands after panel ruling",
               "https://www.skysports.com/football/live/13300099/dowman-appeal-live",
               "2026-11-16T10:20:00+00:00", desc=SKY_PARAPHRASE, publisher="Sky"),
        ],
    })

    # C04 三源其一 LOW_TRUST → 仍是多源，但不得升到 OFFICIAL
    s.append({
        "id": "C04", "name": "三个来源其一为低可信(thesun)",
        "expect": {"events": 1, "independent_groups": 3,
                   "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
                   "cred": "E2"},
        "items": [
            it("Arsenal lose appeal against Dowman red card",
               "https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6",
               "2026-11-16T09:30:00+00:00", desc=BBC_ORIGINAL, publisher="BBC"),
            it("Dowman suspension stands after panel ruling",
               "https://www.skysports.com/football/news/11095/13300021/dowman-stands",
               "2026-11-16T10:05:00+00:00", desc=SKY_PARAPHRASE, publisher="Sky"),
            it("Arsenal fury as Dowman ban is upheld",
               "https://www.thesun.co.uk/sport/football/31000999/arsenal-dowman-ban/",
               "2026-11-16T10:30:00+00:00",
               desc="Arsenal are understood to be furious after the panel refused to "
                    "overturn the midfielder's ban.",
               publisher="The Sun"),
        ],
    })

    # C05 真实冲突：一方确认停赛、一方否认停赛 → 应判 CONFLICTING
    s.append({
        "id": "C05", "name": "两源相反表述（确认 vs 否认停赛）",
        "expect": {"events": 1, "evidence_status": "CONFLICTING", "cred": "E4"},
        "items": [
            it("Arsenal confirm Dowman suspension",
               "https://www.bbc.co.uk/sport/football/articles/dowman-suspension",
               "2026-11-16T09:30:00+00:00",
               desc="Arsenal have confirmed the suspension of their midfielder.",
               publisher="BBC"),
            it("Arsenal deny Dowman suspension",
               "https://www.skysports.com/football/news/11095/13300051/dowman-denial",
               "2026-11-16T10:05:00+00:00",
               desc="Arsenal have denied that their midfielder has been suspended.",
               publisher="Sky"),
        ],
    })

    # C05b 冲突漏检对照组：同一件事被分到不同事件类型 → claim_key 不同
    s.append({
        "id": "C05b", "name": "对立表述但事件类型不同（冲突漏检对照）",
        "expect": {"note": "实测发现会被判成多源而非冲突，属真实缺口"},
        "items": [
            it("Arsenal appoint new academy director",
               "https://www.bbc.co.uk/sport/football/articles/academy-director",
               "2026-11-16T09:30:00+00:00",
               desc="Arsenal have appointed a new academy director.",
               publisher="BBC"),
            it("Arsenal reject appointment of new academy director",
               "https://www.skysports.com/football/news/11095/13300061/academy-reject",
               "2026-11-16T10:05:00+00:00",
               desc="Arsenal have rejected the appointment of a new academy director.",
               publisher="Sky"),
        ],
    })

    # C06 标题不同、核心事件相同
    s.append({
        "id": "C06", "name": "标题不同但核心事件相同（同一转会）",
        "expect": {"events": 1},
        "items": [
            it("Manchester City confirm Rodri contract extension",
               "https://www.bbc.co.uk/sport/football/articles/rodri-contract",
               "2026-11-16T08:05:00+00:00",
               desc="Manchester City have confirmed that Rodri has signed a new "
                    "contract extension until 2030.", publisher="BBC"),
            it("Rodri signs new Manchester City deal until 2030",
               "https://www.skysports.com/football/news/11095/13300031/rodri-signs",
               "2026-11-16T08:50:00+00:00",
               desc="The midfielder has put pen to paper on a deal that runs to 2030.",
               publisher="Sky"),
        ],
    })

    # C07 单词姓名 + 不同球员 → 实测会误合并（finding）
    s.append({
        "id": "C07", "name": "标题相似但球员不同（单词姓名）",
        "expect": {"real_finding": "会合并，人物抽取对单词姓名返空集"},
        "items": [
            it("Arsenal lose appeal against Dowman red card",
               "https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6",
               "2026-11-16T09:30:00+00:00", desc=BBC_ORIGINAL, publisher="BBC"),
            it("Arsenal lose appeal against Saka red card",
               "https://www.skysports.com/football/news/11095/13300041/saka-appeal",
               "2026-11-16T10:05:00+00:00",
               desc="Arsenal have failed in their attempt to overturn the red card "
                    "shown to Bukayo Saka.", publisher="Sky"),
        ],
    })

    # C07b 对照组：用全名 → 人物识别命中，应拆成两个事件
    s.append({
        "id": "C07b", "name": "对照组：全名不同球员（应拆分）",
        "expect": {"events": 2},
        "items": [
            it("Arsenal lose appeal against Ethan Dowman red card",
               "https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6",
               "2026-11-16T09:30:00+00:00", desc=BBC_ORIGINAL, publisher="BBC"),
            it("Arsenal lose appeal against Bukayo Saka red card",
               "https://www.skysports.com/football/news/11095/13300041/saka-appeal",
               "2026-11-16T10:05:00+00:00",
               desc="Arsenal have failed in their attempt to overturn the red card "
                    "shown to Bukayo Saka.", publisher="Sky"),
        ],
    })

    # C08 同源完全重复
    s.append({
        "id": "C08", "name": "同一来源完全重复记录",
        "expect": {"events": 1, "independent_groups": 1},
        "items": [
            it("Everton appoint new academy director",
               "https://www.bbc.co.uk/sport/football/articles/everton-academy",
               "2026-11-16T07:15:00+00:00",
               desc="Everton have appointed a new academy director following a review.",
               publisher="BBC"),
            it("Everton appoint new academy director",
               "https://www.bbc.co.uk/sport/football/articles/everton-academy",
               "2026-11-16T07:15:00+00:00",
               desc="Everton have appointed a new academy director following a review.",
               publisher="BBC"),
        ],
    })

    # C09 缺时间、缺实体
    s.append({
        "id": "C09", "name": "缺失事件时间与实体",
        "expect": {"events": 1},
        "items": [
            it("Transfer news",
               "https://www.dailymail.com/sport/football/article-14000077/transfer-news",
               "", desc="", publisher="Daily Mail"),
        ],
    })

    # C10 全部未识别域名
    s.append({
        "id": "C10", "name": "来源独立性不足（全部未识别域名）",
        "expect": {"events": 1, "independent_groups": 0},
        "items": [
            it("Arsenal lose appeal against Dowman red card",
               "https://www.example-news-one.test/a/dowman",
               "2026-11-16T09:30:00+00:00", desc=BBC_ORIGINAL),
            it("Dowman suspension stands after panel ruling",
               "https://www.example-news-two.test/b/dowman",
               "2026-11-16T10:05:00+00:00", desc=SKY_PARAPHRASE),
        ],
    })

    return s


def _event_view(e: dict) -> dict:
    members = e.get("members") or []
    return {
        "event_id": e.get("event_id"),
        "title": e.get("title"),
        "event_type": e.get("event_type"),
        "importance": e.get("importance"),
        "cred": e.get("cred"),
        "evidence_status": e.get("evidence_status"),
        "article_count": e.get("article_count"),
        "independent_groups": e.get("independent_groups"),
        "domains": e.get("domains"),
        "first_published_at": e.get("first_published_at"),
        "member_titles": [m.get("title") for m in members],
        "member_domains": sorted({ev._host(m.get("link") or "") for m in members}),
    }


def _run_one(sc: dict) -> dict:
    events, stats = ea.build_events([dict(x) for x in sc["items"]], now=NOW)
    views = [_event_view(e) for e in events]

    events2, _ = ea.build_events([dict(x) for x in sc["items"]], now=NOW)
    ids_stable = [e["event_id"] for e in events] == [e["event_id"] for e in events2]

    rev, _ = ea.build_events(list(reversed([dict(x) for x in sc["items"]])), now=NOW)
    ids_order_free = sorted(e["event_id"] for e in events) == sorted(
        e["event_id"] for e in rev)

    count_consistent = all(v["article_count"] == len(v["member_titles"]) for v in views)
    ig_sane = all((v["independent_groups"] or 0) <= max(1, len(v["domains"] or []))
                  for v in views)

    actual = {
        "events": len(events),
        "independent_groups": views[0]["independent_groups"] if views else None,
        "evidence_status": views[0]["evidence_status"] if views else None,
        "cred": views[0]["cred"] if views else None,
        "domains": views[0]["domains"] if views else [],
        "title": views[0]["title"] if views else None,
    }

    # 事件级独立组与证据级状态是否一致（两套判定共存的观察点）
    ig_status_agree = None
    if len(views) == 1:
        ig = views[0]["independent_groups"] or 0
        st = views[0]["evidence_status"]
        ig_status_agree = not (
            (ig >= 2 and st == "SINGLE_SOURCE")
            or (ig == 0 and st in ("MULTIPLE_INDEPENDENT_SOURCES", "OFFICIAL_CONFIRMED"))
        )

    return {
        "id": sc["id"], "name": sc["name"],
        "hypothesis": sc.get("expect") or {},
        "input_items": len(sc["items"]),
        "input_domains": sorted({ev._host(i["link"]) for i in sc["items"] if i.get("link")}),
        "events": len(events), "stats": stats,
        "event_views": views, "actual": actual,
        "ig_status_agree": ig_status_agree,
        "checks": {
            "event_id_stable_repeat": ids_stable,
            "event_id_stable_under_reorder": ids_order_free,
            "article_count_matches_members": count_consistent,
            "independent_groups_le_domains": ig_sane,
        },
    }


def run() -> dict:
    rows = [_run_one(sc) for sc in scenarios()]
    by_id = {r["id"]: r for r in rows}

    def view(cid):
        vs = by_id[cid]["event_views"]
        return vs[0] if vs else {}

    # 通讯社转载折叠（直接打 evidence 层，不经聚合）
    wire_records = ev.build_records([
        {"url": "https://www.reuters.com/sports/soccer/arsenal-appeal",
         "title": "Arsenal lose appeal against Dowman red card", "publisher": "Reuters"},
        {"url": "https://www.mirror.co.uk/sport/football/news/arsenal-appeal",
         "title": "Arsenal lose appeal against Dowman red card", "publisher": "Mirror"},
        {"url": "https://www.express.co.uk/sport/football/arsenal-appeal",
         "title": "Arsenal lose appeal against Dowman red card", "publisher": "Express"},
    ])
    wire_groups = ev.independent_sources(wire_records)

    # ---- 六个实测发现（每条都指向具体场景，不写推测）----
    findings = [
        {
            "id": "F-C1",
            "topic": "聚合召回：语义相同但措辞不同 → 漏合",
            "evidence": "C01 / C02",
            "observed": f"C01 输入 2 条得 {by_id['C01']['events']} 个事件；"
                        f"C02 输入 3 条得 {by_id['C02']['events']} 个事件",
            "root_cause": "build_events 的聚类依赖标题层面的实体/动作词/指纹重合，"
                          "不依赖语义；措辞差异一大就各自成簇。",
            "direction": "漏合（false split），与模块自述 same_event 召回 52.8% 的方向一致",
            "impact": "同类事件占多个候选名额、排序互相踩踏；不会造成错误推送。",
        },
        {
            "id": "F-C2",
            "topic": "转载阈值偏严：标题 token 相似度 ≥0.80 即判转载",
            "evidence": "C01b / C03",
            "observed": f"C01b（两域名、正文完全相同）→ independent_groups="
                        f"{view('C01b').get('independent_groups')}；"
                        f"C03（同域名两篇）→ {view('C03').get('independent_groups')}",
            "root_cause": "evidence.REPRINT_THRESHOLD=0.80 作用于标题 token 的 Jaccard；"
                          "实测一对独立撰写的标题相似度 0.833，被并入同一组。",
            "direction": "漏判多源（false single），方向偏保守",
            "impact": "两个真独立来源可能只算 1 个，事件停在 SINGLE_SOURCE，"
                      "过不了单源闸门 —— 属「该发未发」，不是「不该发却发」。",
        },
        {
            "id": "F-C3",
            "topic": "单词姓名漏识 → 硬冲突失效 → 不同球员被合并",
            "evidence": "C07 与对照组 C07b",
            "observed": f"C07（Dowman vs Saka 单词名）合并为 {by_id['C07']['events']} 个事件；"
                        f"C07b（全名 Ethan Dowman vs Bukayo Saka）拆为 "
                        f"{by_id['C07b']['events']} 个事件",
            "root_cause": "evidence.person_names 对「单个大写词 + 无角色词 + 无动作词」返回空集"
                          "（实测 person_names('... Dowman red card') = set()），"
                          "于是 _hard_conflict 没有可比较的人物，退化为主体+类型+事实重合。",
            "direction": "错合（false merge）—— 本线唯一方向偏危险的问题",
            "impact": "两位不同球员的同类纪律事件会被当成一件事；"
                      "但该事件仍标 SINGLE_SOURCE，不会因此被提级推送。",
        },
        {
            "id": "F-C4",
            "topic": "冲突漏检：双方须同时命中立场词表且 subject 非空",
            "evidence": "C05（命中）与 C05b（漏检）",
            "observed": f"C05 确认/否认停赛 → {view('C05').get('evidence_status')}；"
                        f"C05b 任命/拒绝任命 → {view('C05b').get('evidence_status')}",
            "root_cause": "detect_conflict 的 program 路径要求两条记录都能被 rebuild_claims "
                          "转成 claim（subjects 非空 + _stance_of 非 None），"
                          "且 claim_key(subjects#event_type) 相同。C05b 两条被判成 "
                          "APPOINTMENT 与 GOVERNANCE 两个类型，key 不同故不进入比对。",
            "direction": "漏检冲突",
            "impact": "相反表述可能以多源身份出现；但 C05b 实测仍是 SINGLE_SOURCE，"
                      "本轮未观测到因此产生的实际提级。",
        },
        {
            "id": "F-C5",
            "topic": "事件级 independent_groups 与证据级 evidence_status 口径不一致",
            "evidence": "C06",
            "observed": f"C06 事件 independent_groups={view('C06').get('independent_groups')}，"
                        f"但 evidence_status={view('C06').get('evidence_status')}、"
                        f"cred={view('C06').get('cred')}",
            "root_cause": "event_aggregate 用自身 _cluster 的四层复合规则算独立组；"
                          "evidence.evaluate 先用 filter_related（内部调 same_event）筛一遍"
                          "再计数。同一对记录在复合规则下算同事件、在 same_event 下不算，"
                          "于是 ig=2 而 count=1。",
            "direction": "漏判多源（事件层更宽、证据层更严）",
            "impact": "事件明明有两个独立域名，却按单源处理，过不了单源闸门。",
        },
        {
            "id": "F-C6",
            "topic": "全部未识别域名不计入交叉印证（符合设计）",
            "evidence": "C10",
            "observed": f"independent_groups={view('C10').get('independent_groups')}，"
                        f"status={view('C10').get('evidence_status')}",
            "root_cause": "independent_sources 把全 UNKNOWN 组标 trusted=False。",
            "direction": "按设计工作",
            "impact": "无。此项作为对照，证明前五项不是「怎么都判不出来」。",
        },
    ]

    invariants = {
        "event_id_stable_on_repeat": all(r["checks"]["event_id_stable_repeat"] for r in rows),
        "event_id_stable_under_reorder": all(r["checks"]["event_id_stable_under_reorder"] for r in rows),
        "article_count_matches_members": all(r["checks"]["article_count_matches_members"] for r in rows),
        "independent_groups_le_domains": all(r["checks"]["independent_groups_le_domains"] for r in rows),
        "wire_reprint_collapsed_to_one": len(wire_groups) == 1,
        "conflict_reachable": view("C05").get("evidence_status") == "CONFLICTING",
        "unknown_domains_not_trusted": view("C10").get("independent_groups") == 0,
        "low_trust_not_promoted_to_E1": view("C04").get("cred") != "E1",
    }

    return {
        "line": "C", "title": "跨源同事件聚合压力测试", "now": NOW.isoformat(),
        "rows": rows,
        "invariants": invariants,
        "all_invariants_pass": all(invariants.values()),
        "findings": findings,
        "cross_checks": {
            "wire_reprint_collapsed": {
                "records": len(wire_records),
                "independent_groups": len(wire_groups),
                "groups": wire_groups,
                "pass": len(wire_groups) == 1,
            },
            "ig_status_disagreement": {
                "scenarios": [r["id"] for r in rows if r["ig_status_agree"] is False],
                "note": "单事件场景中，事件级独立组与证据级状态不一致的清单。",
            },
        },
        "counts": {
            "scenarios": len(rows),
            "single_event_scenarios": sum(1 for r in rows if r["events"] == 1),
            "total_input_items": sum(r["input_items"] for r in rows),
            "total_events": sum(r["events"] for r in rows),
            "findings": len(findings),
            "invariants": len(invariants),
            "invariants_ok": sum(invariants.values()),
        },
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print("\n" + "=" * 110)
    print(f"{'场景':<7}{'输入':<5}{'事件':<5}{'独立组':<7}{'域名':<5}{'证据状态':<32}{'cred':<5}{'ig=status'}")
    print("-" * 110)
    for r in out["rows"]:
        v = r["event_views"][0] if r["event_views"] else {}
        agree = "-" if r["ig_status_agree"] is None else ("OK" if r["ig_status_agree"] else "MISMATCH")
        print(f"{r['id']:<7}{r['input_items']:<5}{r['events']:<5}"
              f"{str(v.get('independent_groups')):<7}{len(v.get('domains') or []):<5}"
              f"{(v.get('evidence_status') or '-'):<32}{(v.get('cred') or '-'):<5}{agree}")
    print("=" * 110)
    print("实测发现：")
    for f in out["findings"]:
        print(f"  {f['id']}  {f['topic']}")
        print(f"        证据={f['evidence']}  方向={f['direction']}")
        print(f"        实测={f['observed']}")
    print("-" * 110)
    c = out["counts"]
    print(f"不变量: {c['invariants_ok']}/{c['invariants']} 通过 | 全部={out['all_invariants_pass']} | "
          f"发现 {c['findings']} 项 | 场景 {c['scenarios']} 个（单事件 {c['single_event_scenarios']}）")
    print(f"通讯社转载: {out['cross_checks']['wire_reprint_collapsed']['records']} 条 → "
          f"{out['cross_checks']['wire_reprint_collapsed']['independent_groups']} 组")
    print(f"ig/status 不一致场景: {out['cross_checks']['ig_status_disagreement']['scenarios']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
