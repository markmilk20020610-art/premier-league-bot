"""FIO-PHASE-05 测试支撑（A / B 两线共用）。

沿用本仓库既有约定：每个 phase 目录自带 `_support.py`，且**不放 __init__.py**
—— `discover -s tests` 因此看不到本目录，既有 1919 项基线数字保持不变；
新增测试用 `discover -s tests/phase05` 单独跑。

本模块只提供三类东西：
  1. 环境变量进出还原（`env` / `clear_env`）；
  2. 隔离库（每个用例一个临时 SQLite，绝不碰开发仓 data/ 与任何持久库）；
  3. 故障注入（`break_method` / `break_class_method`：第 n 次调用抛错，其余透传）。

**不在本模块里写业务断言。** 断言属于各 test_*.py，便于逐条复核。
"""

import contextlib
import os
import shutil
import sys
import tempfile
import unittest

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

import intel_bridge as IB
import intel_store as S

# 本批会读的全部环境变量：进出测试都要还原，否则一个用例的开关会污染下一个。
_ENV_KEYS = (
    "FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
    "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_SIGNALS_ENABLED",
    "FIO_INTEL_TRACE_ENABLED", "FIO_INTEL_DB_PATH", "FIO_INTEL_MAX_WRITES",
    "FIO_SIGNAL_MAX_PER_ROUND", "FIO_SIGNAL_COOLDOWN_HOURS",
)

# 桥接全部打开的开关组合（不含 TRACE：本批不验证采集留痕）。
BRIDGE_ON = {
    "FIO_INTEL_BRIDGE_ENABLED": "1",
    "FIO_INTEL_CLAIMS_ENABLED": "1",
    "FIO_INTEL_ENTITIES_ENABLED": "1",
    "FIO_INTEL_SIGNALS_ENABLED": "1",
}


@contextlib.contextmanager
def env(**kv):
    """临时设置环境变量，退出时完整还原（包括「原本不存在」的情况）。"""
    saved = {k: os.environ.get(k) for k in _ENV_KEYS}
    try:
        for k, v in kv.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = str(v)
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def clear_env():
    for k in _ENV_KEYS:
        os.environ.pop(k, None)


# ==================== 故障注入 ====================
@contextlib.contextmanager
def break_method(obj, name, fail_on=(2,), exc=None):
    """把 obj.name 换成「第 n 次调用抛错、其余透传」的代理。

    `fail_on` 用 1 基序号（第 1 次、第 2 次……），与报告里的
    「第一条成功 / 第二条失败」直接对应。

    为什么按实例属性打桩而不是改类：`Bridge` 内部的 `_store` 是实例，
    `EntityRegistry` 拿到的也是同一个实例，所以实例级打桩能覆盖
    「桥接 → registry → store」整条调用链，同时不影响别的用例。

    yield 出 state：{"n": 调用次数, "calls": [(位置参数前两个, ...)], "raised": [n,...]}。
    """
    key = "_fio_p5_orig_" + name
    orig = getattr(obj, name)
    state = {"n": 0, "calls": [], "raised": []}

    def wrapper(*a, **k):
        state["n"] += 1
        state["calls"].append(a[:2])
        if state["n"] in fail_on:
            state["raised"].append(state["n"])
            if exc is not None:
                raise exc
            raise RuntimeError(f"injected failure: {name} #{state['n']}")
        return orig(*a, **k)

    setattr(obj, key, orig)
    setattr(obj, name, wrapper)
    try:
        yield state
    finally:
        setattr(obj, name, getattr(obj, key))
        try:
            delattr(obj, key)
        except AttributeError:
            pass


@contextlib.contextmanager
def break_class_method(cls, name, fail_on=(2,), exc=None):
    """类级注入：影响该类的**所有实例**。

    真实入口（bot.run_scan_mode）在内部自己 new 一个 Bridge，测试拿不到那个
    实例，所以「信号部分失败不影响投递」这类用例只能从类上下手。
    """
    orig = getattr(cls, name)
    state = {"n": 0, "calls": [], "raised": []}

    def wrapper(self, *a, **k):
        state["n"] += 1
        state["calls"].append(a[:2])
        if state["n"] in fail_on:
            state["raised"].append(state["n"])
            if exc is not None:
                raise exc
            raise RuntimeError(f"injected failure: {name} #{state['n']}")
        return orig(self, *a, **k)

    setattr(cls, name, wrapper)
    try:
        yield state
    finally:
        setattr(cls, name, orig)


# ==================== 隔离库 ====================
class TempCase(unittest.TestCase):
    """每个用例一个临时目录；只开 store，不开桥接。"""

    def setUp(self):
        clear_env()
        self.tmp = tempfile.mkdtemp(prefix="fio_p5_")
        self.db_path = os.path.join(self.tmp, "intel.db")
        self.store = S.open_store(self.db_path)

    def tearDown(self):
        try:
            self.store.close()
        except Exception:                          # noqa: BLE001
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 常用查询 ----
    def count(self, table):
        return self.store._conn.execute(
            "SELECT COUNT(*) FROM " + table).fetchone()[0]

    def one(self, sql, args=()):
        row = self.store._conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def all(self, sql, args=()):
        return [dict(r) for r in self.store._conn.execute(sql, args).fetchall()]

    def dangling(self):
        """返回各表的悬挂引用计数（event_entities / relationships / evidence）。"""
        q = {
            "event_entities.entity_id": (
                "SELECT COUNT(*) FROM event_entities ee LEFT JOIN entities e "
                "ON e.entity_id=ee.entity_id WHERE e.entity_id IS NULL"),
            "event_entities.event_id": (
                "SELECT COUNT(*) FROM event_entities ee LEFT JOIN events e "
                "ON e.event_id=ee.event_id WHERE e.event_id IS NULL"),
            "relationships.subject_id": (
                "SELECT COUNT(*) FROM relationships r LEFT JOIN entities e "
                "ON e.entity_id=r.subject_id WHERE e.entity_id IS NULL"),
            "relationships.object_id": (
                "SELECT COUNT(*) FROM relationships r LEFT JOIN entities e "
                "ON e.entity_id=r.object_id WHERE e.entity_id IS NULL"),
            "evidence.claim_id": (
                "SELECT COUNT(*) FROM evidence v LEFT JOIN claims c "
                "ON c.claim_id=v.claim_id WHERE c.claim_id IS NULL"),
            "evidence.raw_id": (
                "SELECT COUNT(*) FROM evidence v LEFT JOIN raw_items r "
                "ON r.raw_id=v.raw_id WHERE r.raw_id IS NULL"),
            "claims.event_id": (
                "SELECT COUNT(*) FROM claims c LEFT JOIN events e "
                "ON e.event_id=c.event_id WHERE e.event_id IS NULL"),
            "event_claims.claim_id": (
                "SELECT COUNT(*) FROM event_claims ec LEFT JOIN claims c "
                "ON c.claim_id=ec.claim_id WHERE c.claim_id IS NULL"),
            "event_claims.event_id": (
                "SELECT COUNT(*) FROM event_claims ec LEFT JOIN events e "
                "ON e.event_id=ec.event_id WHERE e.event_id IS NULL"),
        }
        return {k: self.store._conn.execute(v).fetchone()[0] for k, v in q.items()}


class BridgeCase(TempCase):
    """带桥接的用例：桥接自己的 store 就是断言用的 store（同一连接，避免双开）。"""

    def setUp(self):
        clear_env()
        self.tmp = tempfile.mkdtemp(prefix="fio_p5b_")
        self.db_path = os.path.join(self.tmp, "intel.db")
        self._env = env(**dict(BRIDGE_ON, FIO_INTEL_DB_PATH=self.db_path))
        self._env.__enter__()
        self.bridge = IB.Bridge(db_path=self.db_path)
        self.bridge.open()
        self.store = self.bridge._store
        self.assertIsNotNone(self.store, "桥接未打开库")

    def tearDown(self):
        try:
            self.bridge.close()
        except Exception:                          # noqa: BLE001
            pass
        self._env.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def stats(self):
        return self.bridge.flush_stats()


# ==================== Fixture ====================
FEED_BBC = "https://feeds.bbci.co.uk/sport/football/rss.xml"
FEED_SUN = "https://www.thesun.co.uk/sport/football/feed/"
FEED_GUARDIAN = "https://www.theguardian.com/football/rss"
FEED_SKY = "https://www.skysports.com/rss/12040"

# 三条同事件、措辞不同、无否定的报道 → 三个独立来源组。
# 用 dismiss / deny 这类词会被证据引擎判成「反驳」，整簇降为 CONFLICTING，
# 那是正确业务行为，但不适合作为「组数」用例。
HEADLINE_BBC = "Chelsea sack Enzo Maresca as head coach"
HEADLINE_SUN = "Chelsea confirm Enzo Maresca sacking"
HEADLINE_SKY = "Chelsea part company with Enzo Maresca"


def _pub(minutes_ago):
    """相对发布时间（P9-03）。

    原先写死 `2026-11-17T06:00`。真实入口按「当前时间 − published」判 12 小时
    突发上限，日期一过，`test_14` / `test_15` 就必红 —— 那是夹具腐烂，不是代码
    回归（已用修复前实现 A/B 复现，两边同时红）。改成相对时间后用例永远新鲜，
    同时保留原有的相对间隔（0/10/20/60/5 分钟），间隔本身才是被测语义。
    """
    import datetime as _dt
    t = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=minutes_ago)
    return t.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def item_broadcast():
    return {"link": "https://www.bbc.co.uk/sport/football/1",
            "title": HEADLINE_BBC, "publisher": "BBC Sport",
            "desc": "Chelsea have sacked Enzo Maresca.",
            "published": _pub(240),
            "feed_origin": FEED_BBC}


def item_tabloid():
    return {"link": "https://www.thesun.co.uk/sport/football/2",
            "title": HEADLINE_SUN, "publisher": "The Sun",
            "desc": "Chelsea confirmed the sacking of Enzo Maresca.",
            "published": _pub(230),
            "feed_origin": FEED_SUN}


def item_broadcast_two():
    return {"link": "https://www.skysports.com/football/3",
            "title": HEADLINE_SKY, "publisher": "Sky Sports",
            "desc": "Chelsea have parted company with head coach Enzo Maresca.",
            "published": _pub(220),
            "feed_origin": FEED_SKY}


def item_same_source_second_url():
    """同一发布方的第二篇稿（标题不同 → 不是转载，但同域 → 只算 1 组）。"""
    return {"link": "https://www.bbc.co.uk/sport/football/11",
            "title": "Chelsea sack Enzo Maresca: what happens next at Stamford Bridge",
            "publisher": "BBC Sport",
            "desc": "Analysis of the fallout from Chelsea's decision.",
            "published": _pub(180),
            "feed_origin": FEED_BBC}


def item_reprint():
    """同一篇稿被另一家域名原样转载（标题一致 → 转载组，1 组 2 域名）。"""
    return {"link": "https://www.bbc.com/sport/football/1",
            "title": HEADLINE_BBC, "publisher": "BBC Sport",
            "desc": "Chelsea have sacked Enzo Maresca.",
            "published": _pub(235),
            "feed_origin": FEED_BBC}


def prod_event_like_bot(event, items):
    """复刻 bot.py:4807 传给 record_scan 的那个字典（9 个键，无 independent_groups）。

    键与顺序逐条对照 bot.py 4807–4820：
        event_id / title / article_title / evidence_status / evidence_url /
        event_fingerprint / event_type / evidence_refs / domains
    这里刻意**不加** independent_groups —— 它就是当前生产行为。
    A 线要证明的是「这个字典缺一个键」，所以必须保持原样。
    """
    return {
        "event_id": event.get("event_id"),
        "title": event.get("title"),
        "article_title": event.get("title"),
        "evidence_status": event.get("evidence_status") or "",
        "evidence_url": (event.get("evidence_refs") or [{}])[0].get("url", ""),
        "event_fingerprint": event.get("event_fingerprint") or "",
        "event_type": event.get("event_type") or "",
        "evidence_refs": event.get("evidence_refs") or [],
        "domains": event.get("domains") or [],
    }
