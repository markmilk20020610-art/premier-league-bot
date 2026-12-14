"""FIO-PHASE-05：真实入口驱动（bot.run_scan_mode）的唯一桩层。

## 边界（与 PHASE-04 C 线同一套，此处独立实现以便本批自足）

真实调用的：
    bot.run_scan_mode / _filter_items_by_sport / _filter_by_freshness /
    intake_trace / _finalize_result / 证据引擎 / event_aggregate /
    intel_bridge（含 Entity / Relationship / Signal）/ state_store

被替换的（4 类，都是「测试里无法真做」的外部依赖）：
    1. bot.fetch_rss_sources   → 喂 fixture（内部仍走真实领域门禁与时效门禁）
    2. bot.evaluate_with_gemini → 固定模型输出（要联网，且答案必须稳定）
    3. bot._deliver_card        → 记录器（绝不发真实 Telegram）
    4. bot.save_state / log_telemetry → 空操作（不写真实 state.json）

另外把 `bot.requests` 换成碰一下就抛的代理：任何真实网络调用都会立刻炸穿，
而不是悄悄发出去。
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
FEED_SKY = "https://www.skysports.com/rss/12040"
# 必须是 feed_registry 里登记过的 URL：真实入口会对未登记源整源丢弃。
FEED_STATUS = {FEED_BBC: 200, FEED_SUN: 200, FEED_SKY: 200}


def model_result():
    """一份能通过真实 Schema 闸门的模型输出。

    draft_a/b/c ≥8 字、cover_blueprint ≥2 字，否则 `_finalize_result` 判
    SCHEMA_INVALID 直接跳过，端到端走不到投递与桥接。
    """
    return {
        "has_valid_news": True,
        "event_title": "切尔西解雇主帅马雷斯卡",
        "sport": "football",
        "sport_category": "football",
        "evidence_url": "https://www.bbc.co.uk/sport/football/1",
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
            {"url": "https://www.bbc.co.uk/sport/football/1",
             "title": "Chelsea sack Enzo Maresca as head coach",
             "publisher": "BBC Sport"},
        ],
    }


class Recorder:
    def __init__(self, items):
        self.items = list(items)
        self.delivered = []
        self.cards = []
        self.deliver_calls = 0
        self.deliver_ok = True
        self.stdout_note = ""

    def fetch(self, trace=None, body_fetcher=None):
        """采集入口桩：逐 feed 过真实领域门禁，再过真实时效门禁。"""
        t = intake_trace.IntakeTrace()
        bot._LAST_INTAKE_TRACE = t
        by_feed = {}
        for it in self.items:
            by_feed.setdefault(it.get("feed_origin") or FEED_BBC, []).append(it)
        kept = []
        for feed_url, its in by_feed.items():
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
        # 真实 _deliver_card 会把状态推到 DELIVERED；桩必须照做，
        # 否则随后的 COMMITTED 迁移非法（StateError 会穿出 run_scan_mode）。
        store.transition(event, store.DELIVERED)
        event["message_ids"] = ["mid_p5"]
        self.delivered.append({"event_id": event.get("event_id"),
                               "card_chars": len(card)})
        return True, ["mid_p5"], ""


class _NetBomb:
    """任何属性访问都抛：用于证明本测试没有发出真实网络请求。"""

    def __getattr__(self, name):
        raise RuntimeError(f"测试期间发生了真实网络调用：requests.{name}")


@contextlib.contextmanager
def patched_entry(items, rec=None):
    rec = rec or Recorder(items)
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
        bot.log_telemetry = lambda *a, **k: None
        bot._deliver_card = rec.deliver
        bot.IMPORTANCE_SORT = False
        bot.requests = _NetBomb()
        bot._LAST_INTAKE_TRACE = None
        yield rec
    finally:
        for k, v in saved.items():
            setattr(bot, k, v)


def run_scan(state=None):
    return bot.run_scan_mode(
        state if state is not None else store.ensure_shape({}),
        "2026-11-17T09:00:00+00:00")
