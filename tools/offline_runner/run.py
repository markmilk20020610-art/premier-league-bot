#!/usr/bin/env python3
"""FIO-DEV-RUN-01 离线结构化运行器。

目标
----
用**本地 RSS 样例 + 固定 AI 返回值**跑通现有业务链路，并输出机器可读结果：

    Source → Fetch → Raw Item → Extraction(现有链路支持范围内)
           → Normalization → Validation → Event → Structured Output

设计原则（三条，改这个文件前先读）

1. **不重写业务逻辑。** 解析、领域过滤、去重、时效、候选治理、证据核验、
   评级复核、Schema 校验、事件聚合，全部调用仓库里既有的函数；
   本文件只负责「编排 + 隔离 + 落盘」。任何一段过滤逻辑如果自己写，
   就等于伪造业务能力。
2. **不修改既有文件。** 运行器只读既有模块，只向 --out 目录写文件。
   需要绕过外部依赖时，采用**运行期注入**（时钟、AI 传输层、投递层），
   注入点全部登记进 run_manifest.json，不靠改源码。
3. **不静默降级。** 无法安全执行的阶段标记 NOT_EXECUTED 并写明原因，
   绝不以「跳过」冒充「通过」。

用法
----
    python tools/offline_runner/run.py \
        --rss tools/offline_runner/fixtures/rss/01_bbc_football_normal.xml \
        --rss tools/offline_runner/fixtures/rss/03_skysports_news_mixed.xml \
        --ai  tools/offline_runner/fixtures/ai/analyze_news_ok.json \
        --fixed-time 2026-11-16T12:00:00+00:00 \
        --out devout/run-01

退出码
------
    0  链路跑完（含「确实没有候选」这种正常空转）
    2  参数错误（含缺少 --fixed-time）
    3  触发了外部网络/投递隔离护栏（说明有代码试图出网）
    4  某阶段抛异常
"""

import sys

# 必须在任何业务模块被 import 之前设置：禁止生成新的 .pyc，
# 否则「开发仓既有文件零修改」会被 __pycache__ 的新增字节码破坏。
sys.dont_write_bytecode = True

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import socket
import traceback

RUNNER_VERSION = "1.0.0"
TASK_ID = "FIO-DEV-RUN-01"

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_OFFLINE_VIOLATION = 3
EXIT_STAGE_FAILED = 4

DELIVERY_NOT_EXECUTED_REASON = (
    "本任务禁止发送真实 Telegram 消息：投递层已在运行期替换为拦截函数，"
    "send_telegram / send_telegram_ex / send_review_card 一旦被调用即抛异常。"
    "因此 delivery_status 恒为 NOT_EXECUTED。"
)


# =============================================================================
# 1. 离线护栏
# =============================================================================
class OfflineViolation(RuntimeError):
    """代码试图越过离线边界（出网 / 投递）时抛出。"""


class NetworkGuard:
    """把所有出站连接变成异常。

    为什么不逐个 patch requests / urllib：
    它们最终都要走 socket.connect，在 socket 层设卡是唯一一处能同时覆盖
    requests、google-genai、urllib 以及未来新增客户端的做法。
    代价是连 127.0.0.1 也一并封掉——本运行器不需要任何本地端口，这是有意的收紧。
    """

    def __init__(self):
        self.violations = []
        self._originals = {}

    def __enter__(self):
        self._originals = {
            "connect": socket.socket.connect,
            "connect_ex": socket.socket.connect_ex,
            "create_connection": socket.create_connection,
        }
        guard = self

        def _connect(sock, address, *args, **kwargs):
            guard.violations.append({"op": "socket.connect", "address": repr(address)})
            raise OfflineViolation(f"外部网络访问被阻断：{address!r}")

        def _connect_ex(sock, address, *args, **kwargs):
            guard.violations.append({"op": "socket.connect_ex", "address": repr(address)})
            raise OfflineViolation(f"外部网络访问被阻断（connect_ex）：{address!r}")

        def _create_connection(address, *args, **kwargs):
            guard.violations.append({"op": "socket.create_connection", "address": repr(address)})
            raise OfflineViolation(f"外部网络访问被阻断（create_connection）：{address!r}")

        socket.socket.connect = _connect
        socket.socket.connect_ex = _connect_ex
        socket.create_connection = _create_connection
        return self

    def __exit__(self, exc_type, exc, tb):
        socket.socket.connect = self._originals["connect"]
        socket.socket.connect_ex = self._originals["connect_ex"]
        socket.create_connection = self._originals["create_connection"]
        return False


class _FakeResponse:
    """模仿 requests.Response 的最小可用面。"""

    def __init__(self, payload, status_code=200, headers=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)[:400]

    def json(self):
        return self._payload


class FixtureTransport:
    """固定 AI 返回值的传输层：**永不打开 socket**。

    注入点是 ai_provider.DeepSeekProvider(http=...) —— 仓库自带的可注入参数，
    所以请求体构造、状态码分支、JSON 抽取、CallResult 装配全部走真实代码，
    只有「网线」被换成了本地 fixture。
    """

    def __init__(self, model_output, input_tokens=0, output_tokens=0):
        self.model_output = model_output
        self.usage = {"prompt_tokens": input_tokens, "completion_tokens": output_tokens}
        self.calls = []

    def post(self, url, headers=None, timeout=None, **kwargs):
        payload = kwargs.get("json") or {}
        messages = payload.get("messages") or []
        self.calls.append({
            "url": url,
            "model": payload.get("model") or "",
            "message_count": len(messages),
            "prompt_chars": sum(len((m or {}).get("content") or "") for m in messages),
            "transport": "FIXTURE",
        })
        body = {
            "id": "offline-fixture",
            "object": "chat.completion",
            "model": payload.get("model") or "deepseek-chat",
            "choices": [{
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": json.dumps(self.model_output, ensure_ascii=False),
                },
                "finish_reason": "stop",
            }],
            "usage": self.usage,
        }
        return _FakeResponse(body)

    def get(self, url, **kwargs):
        raise OfflineViolation(f"离线运行器不允许 GET：{url}")


def _install_delivery_guard(bot):
    """把投递函数换成「记录一次尝试后抛异常」的桩。

    返回 attempts 列表；只要它非空，就说明有代码路径真的想发消息。
    """
    attempts = []
    guard_names = ("send_telegram", "send_telegram_ex", "send_review_card", "_deliver_card")
    replaced = []

    def _blocked(*args, **kwargs):
        attempts.append({"fn": _blocked.__name__, "args": len(args)})
        raise OfflineViolation("离线运行器禁止发送 Telegram 消息")

    for name in guard_names:
        if hasattr(bot, name):
            setattr(bot, name, _blocked)
            replaced.append(name)
    return attempts, replaced


def _install_fixed_clock(bot, fixed_dt):
    """把 bot 的时间源钉在 --fixed-time 上。

    只替换**时钟本身**（三个读取当前时间的函数），不触碰任何过滤逻辑：
    `_filter_by_freshness` 仍然按自己的阈值判断，只是它读到的「现在」变成了固定值。
    不这么做，同一份 fixture 在不同日期跑出的结果会不同，
    「可复现」就无从谈起。
    """

    def _now_utc():
        return fixed_dt

    def _now_iso():
        return fixed_dt.isoformat()

    def _age_hours(published):
        if published is None:
            return None
        return (fixed_dt - published).total_seconds() / 3600.0

    bot._now_utc = _now_utc
    bot._now_iso = _now_iso
    bot._age_hours = _age_hours
    return ["bot._now_utc", "bot._now_iso", "bot._age_hours"]


# =============================================================================
# 2. 工具函数
# =============================================================================
def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel(path):
    p = pathlib.Path(path).resolve()
    try:
        return str(p.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(p)


def parse_fixed_time(text):
    """解析 --fixed-time，必须是带时区的 ISO 8601。"""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("fixed-time 为空")
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        raise ValueError("fixed-time 必须带时区（例如 2026-11-16T12:00:00+00:00）")
    return dt.astimezone(datetime.timezone.utc)


def resolve_source(fixture_path, feeds):
    """由文件名解析出 feed_registry 里的 source_id。

    命名约定：`<序号>_<source_id>_<用途>.xml`。
    匹配用整词边界，避免 `bbc` 命中 `bbc_football_extra` 之外的歧义。
    """
    stem = pathlib.Path(fixture_path).stem
    tail = re.sub(r"^\d+_", "", stem)
    ordered = sorted(feeds.FEEDS, key=lambda f: len(f["source_id"]), reverse=True)
    for entry in ordered:
        sid = entry["source_id"]
        if re.search(r"(^|_)" + re.escape(sid) + r"(_|$)", tail):
            return entry
    known = ", ".join(f["source_id"] for f in ordered)
    raise ValueError(
        f"无法从文件名 {stem!r} 解析出来源。请在文件名中包含 feed_registry 的 source_id，"
        f"可用值：{known}"
    )


def _ids(items):
    return {id(it) for it in items}


def _jsonable(obj):
    """把业务对象里的 datetime / set 收敛成可 JSON 序列化的形态。

    业务模块返回的 evidence_refs、members 里带的是原始 datetime 对象，
    直接 json.dumps 会抛 TypeError。这里只做类型转换，不改任何字段含义。
    """
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, datetime.datetime):
        dt = obj if obj.tzinfo else obj.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc).isoformat()
    if isinstance(obj, (set, frozenset)):
        return sorted(_jsonable(v) for v in obj)
    return obj


# =============================================================================
# 3. 主流程
# =============================================================================
def execute(config):
    """跑完整链路，返回 report dict（不打印、不 sys.exit，便于测试）。"""
    import bot
    import ai_provider as ai
    import content_type as ctype
    import event_aggregate as evagg
    import evidence as ev
    import feed_registry as feeds
    import importance as imp
    import schema as out_schema
    import sport_scope as sport
    import state_store as store

    fixed_dt = config["fixed_time"]
    out_dir = pathlib.Path(config["out"]).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    stages = []
    rejections = []

    def stage(name, status, functions, **extra):
        rec = {"stage": name, "status": status, "functions": functions}
        rec.update(extra)
        stages.append(rec)
        print(f"[STAGE] {name:<18} {status:<12} " +
              " ".join(f"{k}={v}" for k, v in extra.items() if isinstance(v, (int, str))))
        return rec

    # ---- 预备：隔离 + 注入 ----
    injections = []
    injections += _install_fixed_clock(bot, fixed_dt)
    telegram_attempts, replaced = _install_delivery_guard(bot)
    injections.append("bot." + "/".join(replaced) + " -> delivery_blocked")

    ai_fixture_path = pathlib.Path(config["ai"]).resolve()
    ai_fixture = json.loads(ai_fixture_path.read_text(encoding="utf-8"))
    ai_fixture.pop("_fixture_note", None)

    transport = FixtureTransport(ai_fixture,
                                 input_tokens=int(config.get("fixture_input_tokens") or 0),
                                 output_tokens=int(config.get("fixture_output_tokens") or 0))
    cfg = ai.AIConfig()
    cfg.primary = "deepseek"
    cfg.gemini_enabled = False
    cfg.openai_enabled = False
    providers = ai.build_providers(cfg, http=transport, sleep=lambda _s: None)
    providers["deepseek"].api_key = "offline-fixture-key"
    state = store.ensure_shape({})
    bot.ROUTER = ai.AIRouter(state, config=cfg, providers=providers)
    injections.append("bot.ROUTER.providers.deepseek.http -> FixtureTransport（无 socket）")
    injections.append("bot.ROUTER.state -> 内存空状态（不读写 state.json）")

    # ---- 1 SOURCE ----
    bindings = []
    for path in config["rss"]:
        p = pathlib.Path(path).resolve()
        if not p.is_file():
            raise ValueError(f"RSS fixture 不存在：{path}")
        entry = resolve_source(p, feeds)
        bindings.append({"path": p, "entry": entry})
    stage("SOURCE", "EXECUTED", [
        "feed_registry.entry_for", "feed_registry.scope_of", "feed_registry.requires_item_check",
    ], fixtures=len(bindings), sources=len({b["entry"]["source_id"] for b in bindings}))

    # ---- 2 FETCH（本地 fixture，走真实解析器） ----
    parsed = []
    fetch_detail = []
    parsed_groups = []
    for b in bindings:
        raw = b["path"].read_bytes()
        feed_url = b["entry"]["feed_url"]
        items = bot._parse_feed_items(raw, feed_url)
        parsed.extend(items)
        parsed_groups.append((b, items))
        fetch_detail.append({
            "file": _rel(b["path"]),
            "sha256": sha256_bytes(raw),
            "source_id": b["entry"]["source_id"],
            "feed_url": feed_url,
            "publisher": b["entry"]["publisher"],
            "domain": b["entry"]["domain"],
            "source_scope": b["entry"]["source_scope"],
            "sport_category": b["entry"]["sport_category"],
            "requires_item_check": feeds.requires_item_check(feed_url),
            "verification_status": b["entry"]["verification_status"],
            "items_parsed": len(items),
        })
    stage("FETCH", "EXECUTED", ["bot._parse_feed_items"],
          fixtures=len(bindings), items=len(parsed),
          note="HTTP 由本地 fixture 文件替代；解析走真实 _parse_feed_items")

    # ---- 3 DOMAIN FILTER（真实采集层过滤） ----
    before_domain = len(parsed)
    domain_kept = []
    for b, subset in parsed_groups:
        feed_url = b["entry"]["feed_url"]
        kept = bot._filter_items_by_sport(subset, feed_url)
        kept_ids = _ids(kept)
        for it in subset:
            if id(it) in kept_ids:
                continue
            verdict = sport.classify_sport(it.get("title"), it.get("desc"), it.get("link"))
            rejections.append({
                "stage": "DOMAIN_FILTER",
                "source_id": b["entry"]["source_id"],
                "link": it.get("link") or "",
                "title": it.get("title") or "",
                "code": "OUT_OF_SCOPE_SPORT",
                "reason": sport.reject_reason(verdict),
                "sport_category": verdict.category,
            })
        domain_kept.extend(kept)
    stage("DOMAIN_FILTER", "EXECUTED", ["bot._filter_items_by_sport", "sport_scope.classify_sport"],
          in_items=before_domain, out_items=len(domain_kept),
          dropped=before_domain - len(domain_kept))

    # ---- 4 DEDUPE ----
    before_dedupe = len(domain_kept)
    deduped = bot._dedupe_items(domain_kept)
    kept_ids = _ids(deduped)
    seen_links, seen_titles = set(), set()
    for it in domain_kept:
        link_key = bot._normalize_link(it.get("link"))
        title_key = bot._normalize_title(it.get("title"))
        if id(it) in kept_ids:
            if link_key:
                seen_links.add(link_key)
            if len(title_key) >= 12:
                seen_titles.add(title_key)
            continue
        code = "LINK_DUPLICATE" if link_key and link_key in seen_links else "TITLE_DUPLICATE"
        rejections.append({
            "stage": "DEDUPE",
            "source_id": (feeds.entry_for(it.get("source")) or {}).get("source_id", ""),
            "link": it.get("link") or "",
            "title": it.get("title") or "",
            "code": code,
            "reason": f"与先出现的条目重复（link_key={link_key or '-'}, title_key={title_key[:24]}）",
        })
    stage("DEDUPE", "EXECUTED", ["bot._dedupe_items", "bot._normalize_link", "bot._normalize_title"],
          in_items=before_dedupe, out_items=len(deduped), dropped=before_dedupe - len(deduped))

    # ---- 5 FRESHNESS ----
    before_fresh = len(deduped)
    fresh, unknown_time = bot._filter_by_freshness(
        deduped, config["freshness_hours"], require_published=True)
    fresh_ids = _ids(fresh)
    for it in deduped:
        if id(it) in fresh_ids:
            continue
        age = bot._age_hours(it.get("published"))
        rejections.append({
            "stage": "FRESHNESS",
            "source_id": (feeds.entry_for(it.get("source")) or {}).get("source_id", ""),
            "link": it.get("link") or "",
            "title": it.get("title") or "",
            "code": "UNKNOWN_TIME" if age is None else "STALE",
            "reason": ("发布时间缺失或不可信，突发链路要求必须有可验证的发布时间"
                       if age is None else
                       f"发布于 {age:.1f} 小时前，超过窗口 {config['freshness_hours']}h"),
        })
    stage("FRESHNESS", "EXECUTED", ["bot._filter_by_freshness", "bot._age_hours"],
          in_items=before_fresh, out_items=len(fresh), dropped=before_fresh - len(fresh),
          unknown_time=unknown_time, window_hours=config["freshness_hours"])

    # ---- 6 CANDIDATES ----
    candidates, prep = bot._prepare_ai_candidates(state, fresh)
    stage("CANDIDATES", "EXECUTED", ["bot._prepare_ai_candidates"],
          in_items=len(fresh), out_items=len(candidates),
          dropped_processed=prep["dropped_processed"],
          dropped_dup=prep["dropped_dup"],
          dropped_same_event=prep["dropped_same_event"])

    ai_record = {"attempted": False}
    final_result = None
    finalize_info = {"ok": False, "code": "", "reason": ""}

    if candidates:
        # ---- 7 PROMPT ----
        raw_blob, blob_chars = bot._build_candidate_blob(candidates)
        stage("PROMPT", "EXECUTED", ["bot._build_candidate_blob"],
              candidates=len(candidates), prompt_chars=blob_chars)

        # ---- 8 AI（真实 provider 代码 + fixture 传输层） ----
        model_result, error_msg = bot.evaluate_with_gemini(raw_blob, is_morning=False, state=state)
        ai_record = {
            "attempted": True,
            "ok": model_result is not None,
            "error": error_msg or "",
            "transport": transport.calls,
            "provider": (model_result or {}).get("ai_provider", ""),
            "model": (model_result or {}).get("ai_model", ""),
            "has_valid_news": bool((model_result or {}).get("has_valid_news")),
        }
        stage("AI_CALL", "EXECUTED",
              ["bot.evaluate_with_gemini", "bot._call_model",
               "ai_provider.AIRouter._call", "ai_provider.DeepSeekProvider.generate_content"],
              calls=len(transport.calls), ok=int(model_result is not None))

        if model_result is None:
            finalize_info = {"ok": False, "code": "MODEL_FAILED", "reason": error_msg or ""}
        elif not model_result.get("has_valid_news"):
            finalize_info = {"ok": False, "code": "NO_VALID_NEWS",
                             "reason": f"模型判定本轮无有效新闻 | status={model_result.get('verification_status')}"}
        else:
            # ---- 9 FINALIZE（证据核验 + 领域闸门 + 时效闸门 + 评级复核 + Schema） ----
            program_records = [
                {"url": it.get("link"), "title": it.get("title"),
                 "publisher": it.get("publisher"), "desc": it.get("desc"),
                 "feed_origin": it.get("feed_origin") or it.get("source")}
                for it in candidates
            ]
            published_index = bot._published_index(candidates, [])
            ok, data, reason, code = bot._finalize_result(
                model_result, program_records, published_index=published_index)
            final_result = data
            finalize_info = {"ok": bool(ok), "code": code or "", "reason": reason or ""}
            if not ok:
                rejections.append({
                    "stage": "FINALIZE",
                    "source_id": "",
                    "link": data.get("evidence_url") or "",
                    "title": data.get("event_title") or "",
                    "code": code or "FINALIZE_REJECTED",
                    "reason": reason or "",
                    "evidence_status": data.get("evidence_status") or "",
                })
            stage("FINALIZE", "EXECUTED",
                  ["bot._finalize_result", "evidence.evaluate", "evidence.enforce_rating",
                   "bot._sport_check", "bot._breaking_freshness_gate", "schema.validate_scan"],
                  ok=int(bool(ok)), code=code or "-",
                  evidence_status=data.get("evidence_status") or "-")
    else:
        stage("PROMPT", "NOT_EXECUTED", [], note="候选为 0，无内容可送模型")
        stage("AI_CALL", "NOT_EXECUTED", [], note="候选为 0，按生产逻辑不调用模型（省额度）")
        stage("FINALIZE", "NOT_EXECUTED", [], note="无模型输出，无内容可核验")
        finalize_info = {"ok": False, "code": "NO_CANDIDATES", "reason": "全部候选在采集/去重/时效阶段被过滤"}

    # ---- 10 EVENT AGGREGATE ----
    events, agg_stats = evagg.build_events(candidates, now=fixed_dt)
    selected_url = (final_result or {}).get("evidence_url") or ""
    selected_key = bot._normalize_link(selected_url)

    event_rows = []
    for evt in events:
        members = evt.get("members") or []
        anchor = members[0] if members else {}
        verdict = sport.classify_sport(anchor.get("title"), anchor.get("desc"), anchor.get("link"))
        source_ids = sorted({
            (feeds.entry_for(m.get("source")) or {}).get("source_id", "")
            for m in members
        } - {""})
        is_selected = False
        if selected_key:
            is_selected = any(bot._normalize_link(r.get("url")) == selected_key
                              for r in evt.get("evidence_refs") or [])
        row = {
            "event_id": evt.get("event_id"),
            "source_ids": source_ids,
            "raw_items": [
                {
                    "source_id": (feeds.entry_for(m.get("source")) or {}).get("source_id", ""),
                    "link": m.get("link") or "",
                    "title": m.get("title") or "",
                    "published_at": m.get("published").isoformat() if isinstance(
                        m.get("published"), datetime.datetime) else (m.get("published") or ""),
                }
                for m in members
            ],
            "title": evt.get("title") or "",
            "event_type": evt.get("event_type") or "",
            "content_type": evt.get("content_type") or "",
            "importance": evt.get("importance") or "",
            "cred": evt.get("cred") or "",
            "event_time": {
                "first_published_at": evt.get("first_published_at") or "",
                "last_progress_at": evt.get("last_progress_at") or "",
            },
            "sport_category": verdict.category,
            "sport_reason": verdict.reason,
            "evidence_status": evt.get("evidence_status") or "",
            "evidence_refs": evt.get("evidence_refs") or [],
            "source_count": {
                "articles": evt.get("article_count") or 0,
                "independent_groups": evt.get("independent_groups") or 0,
                "domains": evt.get("domains") or [],
            },
            "outcome": "SELECTED" if is_selected else "NOT_SELECTED",
            "reason_code": "" if is_selected else "NOT_SELECTED_BY_MODEL",
            "reason": "" if is_selected else "本轮模型选择了其他事件；该事件仍保留在结构化结果中",
            "delivery_status": "NOT_EXECUTED",
            "delivery_reason": DELIVERY_NOT_EXECUTED_REASON,
        }
        if is_selected and final_result:
            row["ai"] = {
                "event_title": final_result.get("event_title") or "",
                "var_rating": final_result.get("var_rating") or "",
                "rating_downgraded": final_result.get("rating_downgraded") or "",
                "evidence_status": final_result.get("evidence_status") or "",
                "evidence_sources_count": final_result.get("evidence_sources_count") or 0,
                "evidence_reason": final_result.get("evidence_reason") or "",
                "single_source_note": final_result.get("single_source_note") or None,
            }
        event_rows.append(row)

    stage("EVENT_AGGREGATE", "EXECUTED", ["event_aggregate.build_events"],
          in_items=agg_stats["input"], events=agg_stats["events"],
          merged=agg_stats["merged"], selected=int(bool(finalize_info["ok"])))

    # ---- 11 STRUCTURED OUTPUT ----
    events_path = out_dir / "events.jsonl"
    with open(events_path, "w", encoding="utf-8", newline="\n") as f:
        for row in event_rows:
            f.write(json.dumps(_jsonable(row), ensure_ascii=False, sort_keys=False) + "\n")
    stage("STRUCTURED_OUTPUT", "EXECUTED", [],
          events=len(event_rows), file="events.jsonl")

    # ---- 12+ 未执行阶段（显式登记，不得当成通过） ----
    stage("DELIVERY", "NOT_EXECUTED", [],
          note="真实 Telegram 投递被禁止；delivery_status 恒为 NOT_EXECUTED")
    stage("REVIEW_QUEUE", "NOT_EXECUTED", [],
          note="E4 人工审核链路依赖私有审核群与 review_store 落盘，离线运行不触发")
    stage("STATE_WRITE", "NOT_EXECUTED", [],
          note="不读写仓库 state.json / focus_state.json；本轮使用内存空状态")
    stage("BODY_EXTRACTION", "NOT_EXECUTED",
          ["tools.topic_verifier.acquisition.extract_article"],
          note="acquisition.py 属 T2 模块，包声明 STAGE=T1 且 NOT_IMPLEMENTED_IN_T1 含 "
               "html_extraction；bot.py 对其零引用，生产链路尚未接线")

    status = "PASS"
    if finalize_info["code"] == "NO_CANDIDATES":
        status = "NO_CANDIDATES"
    elif finalize_info["code"] == "NO_VALID_NEWS":
        status = "NO_NEWS"
    elif not finalize_info["ok"]:
        status = "REJECTED"

    summary = {
        "task": TASK_ID,
        "runner_version": RUNNER_VERSION,
        "status": status,
        "fixed_time": fixed_dt.isoformat(),
        "freshness_window_hours": config["freshness_hours"],
        "inputs": {
            "rss": fetch_detail,
            "ai": {
                "file": _rel(ai_fixture_path),
                "sha256": sha256_file(ai_fixture_path),
                "has_valid_news": bool(ai_fixture.get("has_valid_news")),
                "evidence_url": ai_fixture.get("evidence_url") or "",
            },
        },
        "stages": stages,
        "counts": {
            "parsed_items": len(parsed),
            "after_domain_filter": len(domain_kept),
            "after_dedupe": len(deduped),
            "after_freshness": len(fresh),
            "candidates": len(candidates),
            "events": len(event_rows),
            "rejections": len(rejections),
        },
        "rejections": rejections,
        "ai_result": {
            "attempted": ai_record.get("attempted"),
            "ok": ai_record.get("ok"),
            "provider": ai_record.get("provider") or "",
            "model": ai_record.get("model") or "",
            "transport_calls": ai_record.get("transport") or [],
            "finalize": finalize_info,
            "evidence_status": (final_result or {}).get("evidence_status") or "",
            "sport_category": (final_result or {}).get("sport_category") or "",
            "var_rating": (final_result or {}).get("var_rating") or "",
            "evidence_sources_count": (final_result or {}).get("evidence_sources_count") or 0,
        },
        "outputs": {
            "events_jsonl": {
                "path": "events.jsonl",
                "lines": len(event_rows),
                "sha256": sha256_file(events_path),
            },
        },
        "not_executed": [
            {"stage": "DELIVERY", "reason": DELIVERY_NOT_EXECUTED_REASON},
            {"stage": "REVIEW_QUEUE", "reason": "依赖私有 Telegram 审核群，离线禁止"},
            {"stage": "STATE_WRITE", "reason": "禁止修改正式状态文件"},
            {"stage": "BODY_EXTRACTION", "reason": "acquisition.py 未接入 bot.py（T2 模块，STAGE=T1）"},
        ],
        "guard": {
            "telegram_attempts": len(telegram_attempts),
            "delivery_functions_replaced": replaced,
        },
    }
    summary_path = out_dir / "run_summary.json"
    with open(summary_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(_jsonable(summary), f, ensure_ascii=False, indent=2)
        f.write("\n")

    manifest = {
        "task": TASK_ID,
        "runner_version": RUNNER_VERSION,
        "runner_file": _rel(pathlib.Path(__file__).resolve()),
        "runner_sha256": sha256_file(pathlib.Path(__file__).resolve()),
        "python": sys.version.split()[0],
        "declared_no_bytecode": bool(sys.dont_write_bytecode),
        "modules": [
            {"name": name, "path": _rel(pathlib.Path(mod.__file__).resolve()),
             "sha256": sha256_file(pathlib.Path(mod.__file__).resolve())}
            for name, mod in sorted({
                "bot": bot, "ai_provider": ai, "event_aggregate": evagg,
                "evidence": ev, "feed_registry": feeds, "importance": imp,
                "content_type": ctype, "schema": out_schema, "sport_scope": sport,
                "state_store": store,
            }.items())
        ],
        "runtime_injections": injections,
        "network_guard": {"active": True, "violations": []},
        "fixed_clock": {"fixed_time": fixed_dt.isoformat(),
                        "patched": ["bot._now_utc", "bot._now_iso", "bot._age_hours"]},
        "stage_order": [s["stage"] for s in stages],
        "not_executed": summary["not_executed"],
        "outputs": {
            "events.jsonl": summary["outputs"]["events_jsonl"]["sha256"],
            "run_summary.json": sha256_file(summary_path),
        },
    }
    return {
        "status": status,
        "summary": summary,
        "manifest": manifest,
        "out_dir": str(out_dir),
        "telegram_attempts": telegram_attempts,
    }


def write_manifest(result, network_violations=None):
    manifest = result["manifest"]
    manifest["network_guard"] = {
        "active": True,
        "violations": list(network_violations or []),
    }
    path = pathlib.Path(result["out_dir"]) / "run_manifest.json"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(_jsonable(manifest), f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


# =============================================================================
# 4. CLI
# =============================================================================
def build_parser():
    p = argparse.ArgumentParser(
        prog="offline_runner",
        description="FIO-DEV-RUN-01 离线结构化运行器（不联网、不发 Telegram、不改既有文件）",
    )
    p.add_argument("--rss", action="append", default=[], metavar="PATH",
                   help="本地 RSS fixture，可重复；文件名须含 feed_registry 的 source_id")
    p.add_argument("--ai", metavar="PATH", help="本地 AI 返回值 fixture（单个 JSON 对象）")
    p.add_argument("--fixed-time", metavar="ISO8601",
                   help="固定运行时间，必须带时区，例如 2026-11-16T12:00:00+00:00")
    p.add_argument("--out", default="devout", metavar="DIR", help="输出目录（默认 devout）")
    p.add_argument("--freshness-hours", type=float, default=8.0,
                   help="时效窗口小时数（默认取生产值 8h）")
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.fixed_time:
        print("[FATAL] 拒绝执行：必须显式提供 --fixed-time。"
              "离线运行器不得静默采用系统当前时间，否则结果无法复现。", file=sys.stderr)
        return EXIT_USAGE
    try:
        fixed_dt = parse_fixed_time(args.fixed_time)
    except Exception as e:
        print(f"[FATAL] --fixed-time 解析失败：{e}", file=sys.stderr)
        return EXIT_USAGE
    if not args.rss:
        print("[FATAL] 至少需要一个 --rss fixture", file=sys.stderr)
        return EXIT_USAGE
    if not args.ai:
        print("[FATAL] 必须提供 --ai fixture", file=sys.stderr)
        return EXIT_USAGE

    config = {
        "rss": args.rss,
        "ai": args.ai,
        "fixed_time": fixed_dt,
        "out": args.out,
        "freshness_hours": args.freshness_hours,
    }

    print("=" * 74)
    print(f"{TASK_ID} 离线运行器 v{RUNNER_VERSION}")
    print(f"fixed_time = {fixed_dt.isoformat()}")
    print(f"fixtures   = {len(args.rss)} rss / 1 ai")
    print(f"out        = {pathlib.Path(args.out).resolve()}")
    print("=" * 74)

    guard = NetworkGuard()
    with guard:
        try:
            result = execute(config)
        except OfflineViolation as e:
            print(f"[FATAL] 触发离线护栏：{e}", file=sys.stderr)
            return EXIT_OFFLINE_VIOLATION
        except Exception:
            print("[FATAL] 阶段异常：", file=sys.stderr)
            traceback.print_exc()
            return EXIT_STAGE_FAILED

    manifest_path = write_manifest(result, guard.violations)
    # 网络护栏的违规记录要回填：manifest 在退出守卫之后才能拿到最终计数
    if guard.violations:
        print(f"[FATAL] 运行期出现 {len(guard.violations)} 次出网尝试：{guard.violations}",
              file=sys.stderr)
        return EXIT_OFFLINE_VIOLATION

    summary = result["summary"]
    print("-" * 74)
    print(f"status        : {result['status']}")
    print(f"counts        : {summary['counts']}")
    print(f"rejections    : {len(summary['rejections'])} 条（按阶段分布："
          + ", ".join(f"{k}={v}" for k, v in _count_by(summary['rejections'], 'stage').items())
          + "）")
    print(f"ai            : ok={summary['ai_result']['ok']} "
          f"finalize={summary['ai_result']['finalize']['code'] or 'OK'} "
          f"evidence={summary['ai_result']['evidence_status'] or '-'}")
    print(f"telegram 尝试 : {len(result['telegram_attempts'])}")
    print(f"network 违规  : {len(guard.violations)}")
    print(f"outputs       : events.jsonl / run_summary.json / {manifest_path.name}")
    print("=" * 74)
    return EXIT_OK


def _count_by(rows, key):
    out = {}
    for r in rows:
        out[r.get(key) or "-"] = out.get(r.get(key) or "-", 0) + 1
    return out


if __name__ == "__main__":
    sys.exit(main())
