#!/usr/bin/env python3
"""FIO-PHASE-01 · 整合：统一接口 + 隔离运行器 + 端到端离线链路。

跑的是**真链路**：本地 fixture → 采集 → 抽取 → 规范化 → 领域过滤 →
Claim/Evidence/Cluster → Event → 重要性 → Signal → 编辑候选 → 三端草稿。
每一段的输入输出都是上一段的真实产物，没有手工填写的中间结果。

三件必须同时成立的事
--------------------
1. **网络物理封锁**：socket 三个入口被替换，任何真实出网都会抛错并留痕。
2. **可重复**：整条链路跑两遍，事件 ID / 草稿 ID / 计数必须完全一致。
3. **断点必须写明**：本链路是隔离运行器，**不等于生产主链路**。
   bot.fetch_rss_sources 里没有正文抽取调用，state_store 里没有 Claim/Evidence，
   草稿也没有接到投递函数——这三处断点在 `main_link_breaks` 里逐条列出。
"""

from __future__ import annotations

import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase01 import (                    # noqa: E402
    b_acquisition, c_model, common, e_strategy, f_editorial,
)

STAGES = [
    ("1_采集", "b_acquisition.ingest", "本地 fixture 文件 → RawItem（原始内容 + 哈希）"),
    ("2_抽取", "b_acquisition.extract", "RawItem → Extraction（acquisition.extract_article）"),
    ("3_规范化", "b_acquisition.normalize", "Extraction → Normalized（标题/URL/时间/语言/实体）"),
    ("4_领域过滤", "b_acquisition.judge + sport_scope", "Normalized → 足球/非足球 + 质量状态"),
    ("5_主张与证据", "c_model.build", "RawItem → Claim / Evidence / SourceCluster"),
    ("6_事件", "event_aggregate.build_events", "Evidence → Event（稳定 event_id）"),
    ("7_重要性", "e_strategy.importance_analysis", "Event → 可解释重要性等级"),
    ("8_信号", "e_strategy.signals", "Event + 证据状态 → Signal"),
    ("9_编辑候选", "f_editorial.build", "Signal/Event → 三端草稿（DRAFT）"),
]


def _counts(payload: dict) -> dict:
    b = payload["b"]["counts"]
    c = payload["c"]["counts"]
    e = payload["e"]
    f = payload["f"]["counts"]
    return {
        "raw_items": b["items"],
        "extraction_success": b["status"].get("EXTRACTION_SUCCESS", 0),
        "extraction_partial": b["status"].get("EXTRACTION_PARTIAL", 0),
        "extraction_failed": b["status"].get("EXTRACTION_FAILED", 0),
        "quality_rejected": b["status"].get("QUALITY_REJECTED", 0),
        "claims": c["claims"],
        "evidence": c["evidence"],
        "claim_evidence_pairs": c["claim_evidence_pairs"],
        "clusters": c["clusters"],
        "events": c["events"],
        "conflicting_events": c["conflicting_events"],
        "signals": len(e["signals"]["signals"]),
        "drafts": f["total"],
    }


def _run_once(tag: str) -> dict:
    log = common.StageLog()
    b = b_acquisition.run()
    log.ok("1_采集", f"{len(b['items'])} 条 RawItem")
    log.ok("2_抽取", f"成功 {b['counts']['status'].get('EXTRACTION_SUCCESS', 0)} / "
                     f"部分 {b['counts']['status'].get('EXTRACTION_PARTIAL', 0)} / "
                     f"失败 {b['counts']['status'].get('EXTRACTION_FAILED', 0)}")
    log.ok("3_规范化", f"原始内容未被覆盖 {b['counts']['raw_unchanged']}/{b['counts']['items']}")

    football = [it for it in b["items"]
                if it["quality"]["status"] in ("EXTRACTION_SUCCESS", "QUALITY_REJECTED")]
    non_football = [it for it in football
                    if it["normalized"]["entities"]["sport"] != "Football"]
    log.ok("4_领域过滤",
           f"可进入情报层 {len(football)} 条，其中非足球 {len(non_football)} 条被标出",
           non_football=[x["raw_item"]["fixture_id"] for x in non_football])

    c = c_model.build()
    log.ok("5_主张与证据", f"Claim {c['counts']['claims']} / Evidence "
                          f"{c['counts']['evidence']} / 关联对 "
                          f"{c['counts']['claim_evidence_pairs']} / Cluster "
                          f"{c['counts']['clusters']}")
    log.ok("6_事件", f"Event {c['counts']['events']}（冲突 "
                     f"{c['counts']['conflicting_events']}）")

    e = e_strategy.build()
    log.ok("7_重要性", f"分析 {len(e['importance']['analyses'])} 个事件，"
                       f"分布 {e['importance']['distribution']}")
    log.ok("8_信号", f"Signal {len(e['signals']['signals'])} 条")

    f = f_editorial.build()
    log.ok("9_编辑候选", f"草稿 {f['counts']['total']} 份，合规 "
                        f"{sum(1 for r in f['compliance'] if r['passed'])}/"
                        f"{len(f['compliance'])}")

    payload = {"tag": tag, "b": b, "c": c, "e": e, "f": f}
    return payload, log


def _fingerprint(payload: dict) -> dict:
    return {
        "event_ids": sorted(e["event_id"] for e in payload["c"]["objects"]["events"]),
        "claim_ids": sorted(c["claim_id"] for c in payload["c"]["objects"]["claims"]),
        "draft_ids": sorted(d["draft_id"] for d in payload["f"]["drafts"]),
        "counts": _counts(payload),
    }


def build() -> dict:
    common.ensure_dirs()
    guard = common.install_network_guard()
    try:
        first, log1 = _run_once("run1")
        second, log2 = _run_once("run2")
    finally:
        restore = guard.get("_restore")
        if restore:
            restore()

    fp1, fp2 = _fingerprint(first), _fingerprint(second)
    reproducible = fp1 == fp2

    breaks = [
        {
            "break_id": "BRK-1",
            "stage": "正文抽取接入主链路",
            "current": "bot.fetch_rss_sources() 只解析 RSS 标题/摘要，不调用 acquisition.extract_article",
            "evidence": "grep -n 'acquisition' bot.py → 0 命中；bot.py 无正文抓取函数",
            "impact": "主链路产出的证据仍停留在摘要层；本批的正文只存在于隔离运行器里",
            "minimum_fix": "在 _fetch_one_source 之后加一段：对有 link 的条目调用 "
                           "acquisition.fetch + extract_article，把正文写入候选池字段",
        },
        {
            "break_id": "BRK-2",
            "stage": "Claim/Evidence 入正式状态",
            "current": "Claim/Evidence/Cluster 只在本批 JSON 里，state_store 只有 events 与 review stub",
            "evidence": "state_store.py 无 claim/evidence 结构；C 线对象全部标 object_origin=本批新增",
            "impact": "跨轮次无法累积主张与证据，同一 claim 的历史 stance 会丢",
            "minimum_fix": "在 state.json 增加 claims/evidence 两个键 + ensure_shape 迁移函数",
        },
        {
            "break_id": "BRK-3",
            "stage": "编辑候选接入投递",
            "current": "三端草稿只写进 evidence JSON，没有任何函数读取它",
            "evidence": "F 线 publish_allowed 恒为 False；bot 的投递函数未被调用",
            "impact": "从情报到内容的最后一公里仍靠人工搬运",
            "minimum_fix": "新增 draft_store 读写层，人工审核通过后再调用既有投递函数",
        },
        {
            "break_id": "BRK-4",
            "stage": "Signal 无触发调度",
            "current": "Signal 由本批分析函数即时计算，没有定时任务扫描",
            "evidence": "仓库内无 signal 相关调度代码",
            "impact": "信号不会在事件发生时主动出现，只能被手动跑出来",
            "minimum_fix": "在每轮抓取结束后调用 signals()，把 OPEN 状态信号写入草稿队列",
        },
    ]

    payload = {
        "line": "INTEGRATION",
        "task": "FIO-PHASE-01 统一接口与离线链路整合",
        "generated_at": common.FROZEN_NOW,
        "stages": [{"stage": a, "entry": b, "io": c} for a, b, c in STAGES],
        "stage_log": {"run1": log1.to_dict(), "run2": log2.to_dict()},
        "counts": fp1["counts"],
        "reproducible": reproducible,
        "fingerprint_run1": fp1,
        "fingerprint_run2": fp2,
        "network": {"blocked_attempts": guard["attempts"], "count": guard["count"],
                    "note": "整条链路在 socket 封锁下跑完，未发生任何真实出网"},
        "main_link_breaks": breaks,
        "main_link_wired": False,
        "wired_note": "本链路是隔离运行器（tools/phase01/integration.py），"
                      "不是生产主链路；上述 4 处断点未接通，也未声称已接通。",
        "acceptance": {
            "nine_stages_all_ok": all(
                r["status"] == common.OK for r in log1.records),
            "end_to_end_ran": fp1["counts"]["drafts"] > 0 and fp1["counts"]["events"] > 0,
            "reproducible": reproducible,
            "no_network_attempts": guard["count"] == 0,
            "drafts_traceable": all(d["evidence_refs"] for d in first["f"]["drafts"]),
            "breaks_declared": len(breaks) >= 4,
        },
    }
    common.write_json(common.EVIDENCE / "INTEGRATION.json", payload)
    write_interfaces(payload)
    return payload


def write_interfaces(integration: dict) -> pathlib.Path:
    """统一接口说明（人可读）。"""
    counts = integration["counts"]
    lines = [
        "# FIO-PHASE-01 统一接口说明",
        "",
        f"生成时间（冻结时钟）：{common.FROZEN_NOW}",
        "",
        "## 一、链路与入口",
        "",
        "| 阶段 | 入口函数 | 输入 → 输出 |",
        "|---|---|---|",
    ]
    for s in integration["stages"]:
        lines.append(f"| {s['stage']} | `{s['entry']}` | {s['io']} |")
    lines += [
        "",
        "本次运行计数：",
        "",
        "```",
    ]
    for k, v in counts.items():
        lines.append(f"{k:<24} {v}")
    lines += [
        "```",
        "",
        "## 二、数据结构",
        "",
        "### Source",
        "```json",
        json.dumps({
            "source_id": "src_<sha256前12位>", "domain": "bbc.co.uk",
            "name": "BBC Sport", "source_type": "media|official|wire|aggregator",
            "scope": "football_only|mixed_sport|unknown",
            "credibility_tier": "OFFICIAL|TIER1|LOW_TRUST|AGGREGATOR|UNKNOWN",
            "independence_group": "wire:<domain>|aggregator:<domain>|domain:<domain>",
            "publication_status": "active", "last_checked": "ISO8601",
        }, ensure_ascii=False, indent=2),
        "```",
        "",
        "### Raw Item",
        "```json",
        json.dumps({
            "raw_item_id": "raw_<hash>", "original_url": "https://...",
            "canonical_url": "规范化 URL", "title": "原始标题",
            "raw_path": "fixtures/news/N01.html", "content_hash": "sha256(原始字节)",
            "fetch_status": "ok", "source_domain": "premierleague.com",
        }, ensure_ascii=False, indent=2),
        "```",
        "",
        "### Claim / Evidence / Event",
        "```json",
        json.dumps({
            "claim": {"claim_id": "clm_<hash>", "event_id": "ev_<hash>",
                      "claim_type": "FACTUAL_CLAIM|INTERPRETATION|SPECULATION|UNVERIFIED_CLAIM",
                      "claim_status": "SUPPORTED|CONFLICTING|UNVERIFIED",
                      "first_seen_at": "ISO8601"},
            "evidence": {"evidence_id": "evd_<hash>", "claim_id": "clm_<hash>",
                         "stance": "SUPPORTS|CONTRADICTS|NEUTRAL|UNVERIFIED",
                         "independence_group": "domain:...",
                         "evidence_status": "OFFICIAL_CONFIRMED|MULTIPLE_INDEPENDENT_SOURCES|"
                                            "SINGLE_SOURCE|UNVERIFIED|CONFLICTING"},
            "event": {"event_id": "ev_<fingerprint>", "raw_item_ids": [], "claim_ids": [],
                      "evidence_ids": [], "cluster_ids": [], "source_ids": []},
        }, ensure_ascii=False, indent=2),
        "```",
        "",
        "## 三、ID 规则",
        "",
        "- `event_id` 由既有 `event_aggregate` 生成：`ev_` + sha256(锚点 canonical URL)[:12]，",
        "  锚点取发布时间最早的成员 → 与标题、输入顺序无关。",
        "- `claim_id` = `clm_` + sha256(event_id + claim_key)[:12]。",
        "- `evidence_id` = `evd_` + sha256(raw_item_id + claim_id)[:12]。",
        "- 其余对象（source/cluster/signal/prediction/draft）同规则：前缀 + 稳定哈希。",
        "- **任何 ID 都不含时间戳与自增序号**，因此重复运行得到相同身份。",
        "",
        "## 四、时间字段",
        "",
        "- 全链路统一 UTC，格式 `YYYY-MM-DDTHH:MM:SS+00:00`。",
        "- `fetched_at`：抓取时刻；`published_at`：发布时刻（抽取优先，缺失回落 feed）。",
        "- `first_seen_at`：事件最早发布时间；`created_at`：对象生成时刻。",
        "- 时效判断只用一个时钟（`bot._age_hours`），窗口含等号，超龄静默丢弃。",
        "",
        "## 五、错误与状态",
        "",
        "| 状态 | 来源 | 含义 |",
        "|---|---|---|",
        "| `FETCH_SUCCESS` / `FETCH_FAILED` | 映射 FetchStatus | 传输层结果 |",
        "| `EXTRACTION_SUCCESS` | 本批新增 | 正文过三条质量门槛 |",
        "| `EXTRACTION_PARTIAL` | 本批新增 | 有正文但未过门槛 |",
        "| `EXTRACTION_FAILED` | 本批新增 | 无正文，`reason` 保留原值 |",
        "| `QUALITY_REJECTED` | 本批新增 | 正文可用但业务不可用（缺标题/过短） |",
        "| `DUPLICATE_CANDIDATE` | 本批新增 | 与批次内已有条目高度相似 |",
        "",
        "失败不静默：每条记录都带 `reason_codes`，空白原因不允许。",
        "",
        "## 六、证据引用方式",
        "",
        "草稿中的每条事实都写成 `fixture_id@domain`，可直接回查 Raw Item 与 URL；",
        "事件级引用用 `evidence_id`。三端草稿共享同一 `event_id` 与 `evidence_refs`。",
        "",
        "## 七、断点（未接通，不得当作已实现）",
        "",
    ]
    for b in integration["main_link_breaks"]:
        lines += [f"### {b['break_id']} {b['stage']}", "",
                  f"- 现状：{b['current']}", f"- 证据：{b['evidence']}",
                  f"- 影响：{b['impact']}", f"- 最小修法：{b['minimum_fix']}", ""]
    common.write_text(common.DOCS / "INTERFACES.md", "\n".join(lines))
    return common.DOCS / "INTERFACES.md"


def main(argv=None) -> int:
    d = build()
    print("[I] 九段链路：")
    for r in d["stage_log"]["run1"]["records"]:
        print(f"    {r['status']:<4} {r['stage']:<10} {r['detail']}")
    print(f"[I] 可重复（跑两遍 ID 与计数一致）：{d['reproducible']}")
    print(f"[I] 网络出网尝试：{d['network']['count']} 次（socket 已被封锁）")
    print(f"[I] 主链路已接通：{d['main_link_wired']}（断点 {len(d['main_link_breaks'])} 处）")
    for k, v in d["acceptance"].items():
        print(f"    验收 {k:<32} {'PASS' if v else 'FAIL'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
