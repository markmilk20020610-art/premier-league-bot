#!/usr/bin/env python3
"""E 线：拒绝原因码全枚举。

做法
----
1. **程序化提取**：扫描 ``bot.py`` / ``evidence.py`` / ``event_aggregate.py`` /
   ``schema.py`` / ``sport_scope.py``，把形如 ``"SOME_CODE"`` 的大写字面量
   连同文件与行号一起抓出来。不靠记忆列举。
2. **过滤环境变量名**：``TELEGRAM_BOT_TOKEN`` 这类是配置键而不是原因码，
   按命名特征剔除，并把剔除项单独列出以便复核。
3. **真触发**：对每个能安全触发的码，实际调用业务函数拿到它，记录调用
   表达式与返回值；拿不到的标 ``NOT_TESTED`` 并写依赖。
4. **与 DEV-RUN-01 交叉核对**：读上一批 run_summary.json 的 rejections，
   看运行器记录的标签与业务码是不是同一套东西。

一个必须说清的区别
------------------
DEV-RUN-01 的 run_summary.json 里有 ``OUT_OF_SCOPE_SPORT`` / ``TITLE_DUPLICATE``
/ ``LINK_DUPLICATE`` / ``UNKNOWN_TIME`` 四个"原因码"。经本线核对：

  · ``OUT_OF_SCOPE_SPORT`` 是**业务码**，来自 bot._sport_check 的返回值；
  · ``TITLE_DUPLICATE`` / ``LINK_DUPLICATE`` 是**运行器自己起的记录标签**
    （bot._dedupe_items 只返回去重后的列表与计数，不返回逐条原因码）；
  · ``UNKNOWN_TIME`` 同样是运行器标签（_filter_by_freshness 只返回
    (kept, unknown) 两个计数）。

把运行器标签当成业务码写进报告，就是在编造能力。本线把两者分开列。
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bot  # noqa: E402
import evidence as ev  # noqa: E402

SCAN_FILES = ["bot.py", "evidence.py", "event_aggregate.py", "schema.py", "sport_scope.py"]

# 大写字面量
CODE_RE = re.compile(r'"([A-Z][A-Z0-9_]{5,})"')

# 这些不是原因码，是配置键 / 环境变量名 / 徽标常量（精确匹配，不用子串，
# 否则 "URL_DEDUPED" 会被 "URL" 误伤——它其实是真正的原因码）
CONFIG_EXACT = {
    "GEMINI_API_KEY", "DEEPSEEK_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
    "TELEGRAM_API_BASE", "RUN_MODE", "TELEGRAM_REVIEW_CHAT_ID",
    "REVIEW_OPERATOR_IDS", "REVIEW_CALLBACK_HMAC_SECRET",
    "REVIEW_CALLBACK_TTL_SECONDS", "REVIEW_ID",
}

# 事件类型词表（event_aggregate.TYPE_FAMILY 的键与值）——这是分类结果，不是拒绝原因
EVENT_TYPE_WORDS = {
    "RETIREMENT", "PLAYER_CAREER", "NATIONAL_TEAM", "TRANSFER", "CONTRACT",
    "INJURY", "DISCIPLINE", "MATCH", "APPOINTMENT", "DEATH", "ILLNESS",
    "LEGAL", "MATCH_FIXING", "CLUB_OWNERSHIP", "GOVERNANCE", "SPONSORSHIP",
    "CAREER_END", "INTEGRITY", "COMMERCIAL", "SAFETY_WELFARE", "SAFETY",
    "ACCIDENT", "SEVERE_INJURY",
}

# 来源分类 / 状态机 / 流程标记——都不是"为什么被拒"
VOCAB_WORDS = {
    "OFFICIAL", "TIER1", "LOW_TRUST", "AGGREGATOR", "UNKNOWN",
    "PENDING", "REVIEW", "ARCHIVE", "ENQUEUED", "APPROVED", "DECLINED",
    "EXITED", "AUTO_EXITED", "CLAIMED", "DELIVERED", "DELIVERING",
    "PARTIALLY_DELIVERED", "PENDING_REVIEW", "UNPUSHED", "ATTRIBUTED",
    "UNCERTAIN", "RETRYABLE", "DETERMINISTIC", "FALLBACK_OK", "SKIPPED",
    "FORCE_SUMMARY", "IMPORTANCE_SORT", "TRUSTED_SINGLE_SOURCES",
    "GEMINI_GROUNDED", "GEMINI_NO_GROUNDING", "MISSING", "NEEDS_MANUAL",
}

# 证据状态：是"证据结论"，本线把它们单独归一类（既非拒收码也不是词表）
EVIDENCE_STATUS_WORDS = {
    "OFFICIAL_CONFIRMED", "MULTIPLE_INDEPENDENT_SOURCES", "SINGLE_SOURCE",
    "UNVERIFIED", "CONFLICTING",
}

# 真正的拒收 / 跳过 / 失败原因码
REASON_WORDS = {
    "OUT_OF_SCOPE_SPORT", "EVIDENCE_NOT_PUSHABLE", "BLACK_LABEL_EVIDENCE_INSUFFICIENT",
    "STALE_BREAKING_NEWS", "SCHEMA_INVALID", "SUMMARY_SCHEMA_INVALID",
    "MODEL_OUTPUT_INVALID", "MODEL_FAILED", "MODEL_REJECTED", "NO_VALID_NEWS",
    "NO_NEW_ARTICLE", "SKIPPED_NO_NEW_ARTICLE", "SKIPPED_LOW_VALUE",
    "LOW_VALUE_ARCHIVED", "LOW_INFORMATION", "EVENT_DEDUPED", "URL_DEDUPED",
    "ALREADY_DELIVERED", "ALREADY_FINAL", "FAILED_ALL_SOURCES",
    "STORE_UNAVAILABLE", "STORE_ERROR", "BAD_STATE", "BAD_REF",
    "ABORTED_STATE_WRITE_FAILED", "DELIVERED_BUT_STATE_WRITE_FAILED",
    "DELIVERY_FAILED", "REVIEW_DECLINED", "MORNING_ALREADY_SENT",
    "CLAIMED_BY_OTHER",
}


def classify(name: str, source_line: str) -> str:
    """把一个大写字面量归类。返回 reason / evidence_status / event_type /
    vocab / config / unknown。"""
    if name in CONFIG_EXACT:
        return "config"
    low = source_line.lower()
    if "environ" in low or "getenv" in low:
        return "config"
    if name in REASON_WORDS:
        return "reason"
    if name in EVIDENCE_STATUS_WORDS:
        return "evidence_status"
    if name in EVENT_TYPE_WORDS:
        return "event_type"
    if name in VOCAB_WORDS:
        return "vocab"
    return "unknown"


def _is_config_key(name: str) -> bool:
    return name in CONFIG_EXACT


def extract_codes() -> tuple[list[dict], list[dict], dict]:
    """返回 (原因码类字面量, 被剔除的配置键, 词表分类统计)。"""
    codes, skipped = [], []
    buckets = {}
    for fname in SCAN_FILES:
        path = ROOT / fname
        if not path.is_file():
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in CODE_RE.finditer(line):
                name = m.group(1)
                cat = classify(name, line)
                buckets.setdefault(cat, set()).add(name)
                row = {
                    "code": name,
                    "category": cat,
                    "file": fname,
                    "line": lineno,
                    "source_line": line.strip()[:120],
                }
                if cat == "config":
                    skipped.append(row)
                else:
                    codes.append(row)
    # 去重：同一码多处引用时保留首次出现（通常即定义/返回点）
    seen, uniq = set(), []
    for row in sorted(codes, key=lambda r: (r["file"], r["line"])):
        if row["code"] in seen:
            continue
        seen.add(row["code"])
        uniq.append(row)
    cats = {k: sorted(v) for k, v in sorted(buckets.items())}
    return uniq, skipped, cats


def _single_source_verdict():
    recs = ev.build_records([
        {"url": "https://www.bbc.co.uk/sport/football/x",
         "title": "Arsenal confirm Dowman suspension", "publisher": "BBC"},
    ])
    return ev.evaluate("https://www.bbc.co.uk/sport/football/x", recs)


def _multi_source_verdict():
    recs = ev.build_records([
        {"url": "https://www.bbc.co.uk/sport/football/x",
         "title": "Arsenal confirm Dowman suspension", "publisher": "BBC"},
        {"url": "https://www.skysports.com/football/y",
         "title": "Chelsea confirm Palmer contract", "publisher": "Sky"},
    ])
    return ev.evaluate("https://www.bbc.co.uk/sport/football/x", recs)


def _conflicting_verdict():
    recs = ev.build_records([
        {"url": "https://www.bbc.co.uk/sport/football/x",
         "title": "Arsenal confirm Dowman suspension", "publisher": "BBC"},
        {"url": "https://www.skysports.com/football/y",
         "title": "Arsenal deny Dowman suspension", "publisher": "Sky"},
    ])
    return ev.evaluate("https://www.bbc.co.uk/sport/football/x", recs)


# ---------------------------------------------------------------------------
# 真实触发器：每个都返回 (是否拿到该码, 调用表达式, 实际返回值摘要)
# ---------------------------------------------------------------------------
def trigger_out_of_scope_sport():
    verdict, allowed, why, code = bot._sport_check(
        "Verstappen wins Las Vegas Grand Prix", "",
        "https://www.skysports.com/f1/news/12433/1/verstappen", "", "skysports.com")
    return (code == "OUT_OF_SCOPE_SPORT"), "bot._sport_check(F1标题)", \
        {"allowed": allowed, "code": code, "reason": why[:60]}


def trigger_evidence_not_pushable():
    allowed, why, code = bot._evidence_gates(_conflicting_verdict(), "", "")
    return (code == "EVIDENCE_NOT_PUSHABLE"), "bot._evidence_gates(CONFLICTING)", \
        {"allowed": allowed, "code": code, "reason": why[:60]}


def trigger_black_label():
    allowed, why, code = bot._red_line_gate(_single_source_verdict(), "黑标", "")
    return (code == "BLACK_LABEL_EVIDENCE_INSUFFICIENT"), \
        "bot._red_line_gate(SINGLE_SOURCE, '黑标')", \
        {"allowed": allowed, "code": code, "reason": why[:60]}


def trigger_single_source():
    v = _single_source_verdict()
    return (v["status"] == "SINGLE_SOURCE"), "evidence.evaluate(单源记录)", \
        {"status": v["status"], "count": v["count"]}


def trigger_conflicting():
    v = _conflicting_verdict()
    return (v["status"] == "CONFLICTING"), "evidence.evaluate(确认+否认)", \
        {"status": v["status"], "count": v["count"]}


def trigger_unverified_no_records():
    v = ev.evaluate("https://www.bbc.co.uk/x", [])
    return (v["status"] == "UNVERIFIED"), "evidence.evaluate(空记录集)", \
        {"status": v["status"], "count": v["count"], "reason": v["reason"][:50]}


def trigger_unverified_fabricated_url():
    recs = ev.build_records([
        {"url": "https://www.bbc.co.uk/sport/football/real",
         "title": "Arsenal confirm Dowman suspension", "publisher": "BBC"}])
    v = ev.evaluate("https://www.bbc.co.uk/sport/football/fabricated", recs)
    return (v["status"] == "UNVERIFIED"), "evidence.evaluate(编造 evidence_url)", \
        {"status": v["status"], "reason": v["reason"][:50]}


def trigger_multiple():
    # 必须是「同一事件 + 域名各异 + 措辞不同」才会被判成多个独立来源。
    # 之前用两条互不相关的事件去试，filter_related 会先剔掉第二条，结果仍是单源。
    recs = ev.build_records([
        {"url": "https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6",
         "title": "Arsenal lose appeal against Dowman red card", "publisher": "BBC",
         "desc": "Arsenal have failed in their attempt to overturn the red card "
                 "shown to Ethan Dowman, the independent regulatory commission confirmed."},
        {"url": "https://www.skysports.com/football/news/11095/13300021/dowman-stands",
         "title": "Dowman suspension stands after panel ruling", "publisher": "Sky",
         "desc": "The midfielder's dismissal will stand after the panel upheld the "
                 "original decision, leaving Arsenal without him for the weekend."},
        {"url": "https://www.thesun.co.uk/sport/football/31000999/arsenal-dowman-ban/",
         "title": "Arsenal fury as Dowman ban is upheld", "publisher": "The Sun",
         "desc": "Arsenal are understood to be furious after the panel refused to "
                 "overturn the midfielder's ban."},
    ])
    v = ev.evaluate("https://www.bbc.co.uk/sport/football/articles/c1a2b3c4d5e6", recs)
    return (v["status"] == "MULTIPLE_INDEPENDENT_SOURCES"), \
        "evidence.evaluate(同事件/3域名/措辞不同)", \
        {"status": v["status"], "count": v["count"]}


def trigger_official_confirmed():
    recs = ev.build_records([
        {"url": "https://www.arsenal.com/news/dowman-statement",
         "title": "Arsenal confirm Dowman suspension", "publisher": "Arsenal"},
    ])
    v = ev.evaluate("https://www.arsenal.com/news/dowman-statement", recs)
    return (v["status"] == "OFFICIAL_CONFIRMED"), \
        "evidence.evaluate(arsenal.com 官方域名)", \
        {"status": v["status"], "count": v["count"], "reason": v["reason"][:50]}


TRIGGERS = {
    "OUT_OF_SCOPE_SPORT": trigger_out_of_scope_sport,
    "EVIDENCE_NOT_PUSHABLE": trigger_evidence_not_pushable,
    "BLACK_LABEL_EVIDENCE_INSUFFICIENT": trigger_black_label,
    "SINGLE_SOURCE": trigger_single_source,
    "CONFLICTING": trigger_conflicting,
    "UNVERIFIED": trigger_unverified_no_records,
    "MULTIPLE_INDEPENDENT_SOURCES": trigger_multiple,
    "OFFICIAL_CONFIRMED": trigger_official_confirmed,
}

# 明确不可安全触发 / 依赖外部资源的码，逐条写清依赖
NOT_TESTED = {
    "MODEL_OUTPUT_INVALID": "该码在 bot._call_model 中产生，需要构造 router 返回非 dict 的 "
                            "res。触发它要注入 AI 传输层（RUN-01 已建装置），"
                            "本批 E 线不重复搭建，避免与 RUN-01 证据重复。",
    "MODEL_REJECTED": "出现在 _finalize_result 的审计记录分支，依赖完整 AI 返回体与状态机；"
                      "需 RUN-01 式 AI fixture 才可触发。",
    "NO_VALID_NEWS": "同上，依赖模型返回 has_valid_news=false 的完整链路。",
    "SCHEMA_INVALID": "依赖 schema 校验失败的构造输入；schema.py 未直接字面量暴露该码，"
                      "由 bot 在异常分支拼出，需结合 AI 返回体触发。",
    "URL_DEDUPED": "去重分支的状态标记，需 state 中已存在同一 URL；"
                   "本批不写正式状态文件，故不触发。",
    "EVENT_DEDUPED": "同上，依赖已推送事件指纹。",
    "STALE_BREAKING_NEWS": "突发扫描路径的时效拦截，需完整突发链路与状态。",
    "LOW_VALUE_ARCHIVED": "早报价值归档分支，需完整早报链路。",
    "SKIPPED_LOW_VALUE": "同上。",
    "ALREADY_DELIVERED": "依赖已投递状态；投递被禁止，无法进入该分支。",
    "DELIVERY_FAILED": "依赖真实投递失败；投递被禁止。",
    "STORE_UNAVAILABLE": "依赖 review_store / state_store 不可用；本批不触碰存储层。",
    "STORE_ERROR": "同上。",
}

RUN01_SUMMARY = pathlib.Path(
    "D:/英超/deliverables/FIO-DEV-RUN-01/evidence/run-all/run_summary.json")


def crosscheck_run01() -> dict:
    """把 RUN-01 的 rejections 与业务码对照，明确哪些是运行器标签。"""
    if not RUN01_SUMMARY.is_file():
        return {"available": False, "reason": f"找不到 {RUN01_SUMMARY}"}
    data = json.loads(RUN01_SUMMARY.read_text(encoding="utf-8"))
    codes = {}
    for r in data.get("rejections") or []:
        codes.setdefault(r.get("code"), []).append(r.get("stage"))

    business = {"OUT_OF_SCOPE_SPORT"}
    runner_labels = {"TITLE_DUPLICATE", "LINK_DUPLICATE", "UNKNOWN_TIME"}
    return {
        "available": True,
        "path": str(RUN01_SUMMARY),
        "codes_seen": codes,
        "classification": {
            c: ("business_code" if c in business else
                "runner_label" if c in runner_labels else "unknown")
            for c in codes
        },
        "note": "TITLE_DUPLICATE / LINK_DUPLICATE / UNKNOWN_TIME 不是业务返回值，"
                "是 RUN-01 运行器为记录逐条拒收原因自行起的标签："
                "bot._dedupe_items 只返回列表与计数，bot._filter_by_freshness 只返回 "
                "(kept, unknown)，两者都不返回逐条 code。",
    }


def run() -> dict:
    codes, skipped, cats = extract_codes()

    # 只把「拒收原因码」与「证据状态」当成待测原因码；
    # 事件类型词表、来源分类、状态机标记单独统计，不混入原因码清单。
    candidates = [r for r in codes if r["category"] in ("reason", "evidence_status")]

    tested, not_tested = [], []
    for row in candidates:
        name = row["code"]
        fn = TRIGGERS.get(name)
        if fn:
            try:
                ok, expr, observed = fn()
            except Exception as exc:
                tested.append({**row, "status": "TRIGGER_RAISED",
                               "expression": "", "observed": f"{type(exc).__name__}: {exc}"})
                continue
            tested.append({
                **row,
                "status": "TESTED" if ok else "MISMATCH",
                "expression": expr,
                "observed": observed,
            })
        else:
            not_tested.append({
                **row,
                "status": "NOT_TESTED",
                "dependency": NOT_TESTED.get(
                    name, "本批未安排触发路径；需先确认调用入口再补测。"),
            })

    return {
        "line": "E",
        "title": "拒绝原因码全枚举",
        "scanned_files": SCAN_FILES,
        "vocabulary": cats,
        "vocabulary_sizes": {k: len(v) for k, v in cats.items()},
        "candidate_codes": len(candidates),
        "excluded_config_keys": len(skipped),
        "excluded_list": sorted({s["code"] for s in skipped}),
        "tested": tested,
        "not_tested": not_tested,
        "run01_crosscheck": crosscheck_run01(),
        "counts": {
            "candidate": len(candidates),
            "reason_codes": len(cats.get("reason") or []),
            "evidence_statuses": len(cats.get("evidence_status") or []),
            "tested": sum(1 for r in tested if r["status"] == "TESTED"),
            "mismatch": sum(1 for r in tested if r["status"] != "TESTED"),
            "not_tested": len(not_tested),
        },
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    c = out["counts"]
    vs = out["vocabulary_sizes"]
    print("\n" + "=" * 108)
    print(f"扫描 {out['scanned_files']}")
    print(f"词表分类：reason={vs.get('reason')} evidence_status={vs.get('evidence_status')} "
          f"event_type={vs.get('event_type')} vocab={vs.get('vocab')} "
          f"config={vs.get('config')} unknown={vs.get('unknown', 0)}")
    print(f"待测原因码 {c['candidate']} 个（拒收码 {c['reason_codes']} + 证据状态 {c['evidence_statuses']}）")
    print("-" * 108)
    print(f"{'状态':<12}{'原因码':<38}{'来源':<26}{'触发表达式'}")
    print("-" * 108)
    for r in out["tested"]:
        print(f"{r['status']:<12}{r['code']:<38}{r['file'] + ':' + str(r['line']):<26}{r['expression']}")
    for r in out["not_tested"]:
        print(f"{r['status']:<12}{r['code']:<38}{r['file'] + ':' + str(r['line']):<26}-")
    print("=" * 108)
    print(f"TESTED={c['tested']}  MISMATCH={c['mismatch']}  NOT_TESTED={c['not_tested']}")
    cc = out["run01_crosscheck"]
    if cc.get("available"):
        print(f"RUN-01 交叉核对：{cc['classification']}")
        print(f"  说明：{cc['note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
