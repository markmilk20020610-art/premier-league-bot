"""FIO-PHASE-04 C 线：真实入口驱动端到端测试的桩与记录器。

## 为什么桩要写成这样

任务书明确禁止「测试代码绕过核心入口直接手工写入全部目标表，再宣称端到端通过」。
所以这里的做法是：**真实调用 `bot.run_scan_mode`**，只把四类不可在测试里做的
外部依赖换成桩，其余全部走真实业务函数：

    采集入口      bot.fetch_rss_sources      → 桩（喂 fixture，但内部仍调用
                                               真实的 _filter_items_by_sport /
                                               _filter_by_freshness / IntakeTrace）
    领域过滤      真实函数（桩内部调用）
    正文抽取      body_pipeline               → 真实（默认关闭，SKIP）
    事件聚合      bot._finalize_result 等     → 真实
    AI 判定       bot.evaluate_with_gemini    → 桩（唯一必须桩的：要联网）
    桥接写入      intel_bridge                → 真实
    Entity/Signal 真实
    投递          bot._deliver_card           → 记录器（不发真实消息）
    state 落盘    bot.save_state              → 桩（不写真实 state.json）

并且把 `bot.requests` 换成一个「碰一下就抛」的代理：任何真实网络调用
（Telegram / RSS / Gemini）都会立刻炸穿测试，而不是悄悄发出去。
"""

import contextlib
import os
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

import bot
import intake_trace
import state_store as store

FEED_BBC = "https://feeds.bbci.co.uk/sport/football/rss.xml"
FEED_SUN = "https://www.thesun.co.uk/sport/football/feed/"
# 两个 feed 都必须是 feed_registry 里登记过的：真实入口会以
# `_filter_items_by_sport(items, feed_url)` 做「未登记源整源丢弃」的门禁，
# 用没登记的 URL 会让整轮在第一步就被丢掉，端到端根本走不到桥接。
FEED_STATUS = {FEED_BBC: 200, FEED_SUN: 200}


def items():
    """两条同事件、互相印证的报道（不同域名 → 两个独立来源组）。

    标题刻意选成「同一主体 + 同一谓词 + 无否定」：
    `Chelsea sack Enzo Maresca as head coach` 与
    `Chelsea confirm Enzo Maresca sacking` 归一后是同一条主张，
    证据层会判 MULTIPLE_INDEPENDENT_SOURCES（两个独立域）。
    用 `dismiss` 那类词会触发否定判定，整轮被判来源冲突而不可推送——
    那是正确的业务行为，但不适合做「投递主流程」的用例。
    """
    return [
        {"link": "https://www.bbc.co.uk/sport/football/1",
         "title": "Chelsea sack Enzo Maresca as head coach",
         "publisher": "BBC Sport",
         "desc": "Chelsea have sacked Enzo Maresca.",
         "published": "2026-11-17T06:00:00+00:00",
         "feed_origin": FEED_BBC},
        {"link": "https://www.thesun.co.uk/sport/football/2",
         "title": "Chelsea confirm Enzo Maresca sacking",
         "publisher": "The Sun",
         "desc": "Chelsea confirmed the sacking of Enzo Maresca.",
         "published": "2026-11-17T06:10:00+00:00",
         "feed_origin": FEED_SUN},
    ]


def _items_by_feed():
    out = {FEED_BBC: [], FEED_SUN: []}
    for it in items():
        out.setdefault(it["feed_origin"], []).append(it)
    return out


def model_result():
    """一份能通过真实 Schema 校验的模型输出。

    字段长度必须够：draft_a/b/c ≥8 字、cover_blueprint ≥2 字，
    否则 `_finalize_result` 的 schema 闸门会判 SCHEMA_INVALID 直接跳过，
    端到端就永远走不到投递与桥接。
    """
    return {
        "has_valid_news": True,
        "event_title": "切尔西解雇主帅马雷斯卡",
        "sport": "football",
        "sport_category": "football",
        "evidence_url": "https://www.bbc.com/sport/football/1",
        "evidence_status": "SINGLE_SOURCE",
        "fact_summary": "切尔西解雇了主教练马雷斯卡。",
        "draft_a": "切尔西俱乐部今日正式宣布解除主教练马雷斯卡的职务，这一决定在球队近期战绩低迷之后作出。",
        "draft_b": "马雷斯卡不再担任切尔西主帅，俱乐部已确认这一变动，接任者尚未公布。",
        "draft_c": "斯坦福桥方面确认换帅，马雷斯卡离任，球队将由临时教练组带队。",
        "var_rating": "⚡【闪电突袭·跟队独家】",
        "cover_blueprint": "深蓝主视觉，中央为斯坦福桥球场剪影",
        "image_prompt": "a football stadium at night, blue tones",
        "banner_overlay_text": "切尔西换帅",
        "var_reason": "跟队记者独家确认",
        "event_type": "APPOINTMENT",
        "source_claims": [],
        "evidence_conflict": False,
        "grounding_records": [
            {"url": "https://www.bbc.com/sport/football/1",
             "title": "Chelsea sack Enzo Maresca as head coach",
             "publisher": "BBC Sport"},
        ],
    }


class Recorder:
    """记录投递与遥测，供断言「发了什么 / 没发什么」。"""

    def __init__(self):
        self.delivered = []
        self.telemetry = []
        self.cards = []
        self.deliver_calls = 0
        self.deliver_ok = True

    def fetch(self, trace=None, body_fetcher=None):
        """采集入口桩：内部仍调用**真实**过滤函数与真实 IntakeTrace。

        真实 `fetch_rss_sources` 是「逐 feed 抓 + 逐 feed 过领域门禁」，
        这里照同样形状循环：每个 feed 单独过一次 `_filter_items_by_sport`。
        这样领域过滤、未登记源门禁、时效过滤走的全是生产代码，
        只有「从网络拿 RSS」这一步被 fixture 替换。
        """
        t = intake_trace.IntakeTrace()
        bot._LAST_INTAKE_TRACE = t
        kept = []
        for feed_url, its in _items_by_feed().items():
            kept.extend(bot._filter_items_by_sport(list(its), feed_url, trace=t))
        kept, _unknown = bot._filter_by_freshness(
            kept, 96, require_published=False, trace=t)
        return kept, dict(FEED_STATUS)

    def evaluate(self, blob, is_morning=False, state=None):
        return dict(model_result()), ""

    def deliver(self, state, event, card):
        self.deliver_calls += 1
        self.cards.append(card)
        if not self.deliver_ok:
            return False, [], "stubbed delivery failure"
        # 真实 _deliver_card 内部会把状态推到 DELIVERED 并写 message_ids；
        # 桩必须做同样的事，否则 run_scan_mode 之后的 COMMITTED 迁移非法。
        store.transition(event, store.DELIVERED)
        event["message_ids"] = ["mid_e2e"]
        self.delivered.append({"event_id": event.get("event_id"),
                               "card_chars": len(card),
                               "article_title": event.get("article_title")})
        return True, ["mid_e2e"], ""


class _NetBomb:
    """任何属性访问都抛 —— 用于证明「本测试没有发出任何真实网络请求」。"""

    def __getattr__(self, name):
        raise RuntimeError(f"测试期间发生了真实网络调用：requests.{name}")


@contextlib.contextmanager
def patched_entry(rec=None, *, drop_telemetry=True):
    """替换四类外部依赖并保证退出时完整还原。"""
    rec = rec or Recorder()
    saved = {
        "fetch_rss_sources": bot.fetch_rss_sources,
        "evaluate_with_gemini": bot.evaluate_with_gemini,
        "save_state": bot.save_state,
        "log_telemetry": bot.log_telemetry,
        "_deliver_card": bot._deliver_card,
        "IMPORTANCE_SORT": bot.IMPORTANCE_SORT,
        "requests": bot.requests,
        "_LAST_INTAKE_TRACE": bot._LAST_INTAKE_TRACE,
    }
    try:
        bot.fetch_rss_sources = rec.fetch
        bot.evaluate_with_gemini = rec.evaluate
        bot.save_state = lambda state: None
        if drop_telemetry:
            bot.log_telemetry = lambda *a, **k: rec.telemetry.append(a[0] if a else k)
        bot._deliver_card = rec.deliver
        bot.IMPORTANCE_SORT = False
        bot.requests = _NetBomb()
        bot._LAST_INTAKE_TRACE = None
        yield rec
    finally:
        for k, v in saved.items():
            setattr(bot, k, v)


def run_scan(state=None):
    return bot.run_scan_mode(state if state is not None else store.ensure_shape({}),
                             "2026-11-17T09:00:00+00:00")
