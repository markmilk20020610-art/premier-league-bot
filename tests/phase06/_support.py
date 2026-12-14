"""FIO-PHASE-06 测试支撑（A / B 两线共用）。

沿用本仓库既有约定：每个 phase 目录自带 `_support.py`，且**不放 __init__.py**
—— `discover -s tests` 因此看不到本目录，既有 1919 项基线数字保持不变；
PHASE-06 的新增测试用 `discover -s tests/phase06` 单独跑。

与 PHASE-05 的 `_support.py` 的关系：结构同源（env / 故障注入 / 隔离库），
但**独立成文件**，不 import 上一批的模块——两批测试必须能各自单跑，
不能因为上一批目录被移动/清理而连带失效。

本模块只提供基础设施，**不写业务断言**。断言属于各 test_*.py。
参考实现（`_refimpl.py`）单独放，避免和支撑代码混在一起。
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

_ENV_KEYS = (
    "FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
    "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_SIGNALS_ENABLED",
    "FIO_INTEL_TRACE_ENABLED", "FIO_INTEL_DB_PATH", "FIO_INTEL_MAX_WRITES",
    "FIO_SIGNAL_MAX_PER_ROUND", "FIO_SIGNAL_COOLDOWN_HOURS",
)

BRIDGE_ON = {
    "FIO_INTEL_BRIDGE_ENABLED": "1",
    "FIO_INTEL_CLAIMS_ENABLED": "1",
    "FIO_INTEL_ENTITIES_ENABLED": "1",
    "FIO_INTEL_SIGNALS_ENABLED": "1",
}


@contextlib.contextmanager
def env(**kv):
    """临时设置环境变量，退出时完整还原（含「原本不存在」）。"""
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
    """把 obj.name 换成「第 n 次调用抛错、其余透传」的代理（1 基序号）。

    yield 出 state：{"n": 调用次数, "calls": [...], "raised": [n, ...]}。
    """
    key = "_fio_p6_orig_" + name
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
    """类级注入：影响该类的所有实例（真实入口内部自己 new 对象时用）。"""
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
    """每个用例一个临时 SQLite；绝不碰开发仓 data/ 与任何持久库。"""

    def setUp(self):
        clear_env()
        self.tmp = tempfile.mkdtemp(prefix="fio_p6_")
        self.db_path = os.path.join(self.tmp, "intel.db")
        self.store = S.open_store(self.db_path)

    def tearDown(self):
        try:
            self.store.close()
        except Exception:                          # noqa: BLE001
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def count(self, table):
        return self.store._conn.execute(
            "SELECT COUNT(*) FROM " + table).fetchone()[0]

    def one(self, sql, args=()):
        row = self.store._conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def all(self, sql, args=()):
        return [dict(r) for r in self.store._conn.execute(sql, args).fetchall()]

    # ---- 悬挂引用总账（B 线核心） ----
    def dangling(self):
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

    def dangling_total(self):
        return sum(self.dangling().values())

    # ---- 关系证据的**语义**完整性（P5-07 的检查方式） ----
    def rel_evidence_audit(self):
        """逐条关系核对：evidence_refs 里声明的 evidence_id 是否真实存在、
        是否属于同一个 claim、claim 是否属于该关系所在事件。

        返回列表，每项：
            {relationship_id, subject_id, predicate, object_id,
             verification_status, claims:[{claim_id, declared, found, missing}],
             semantic_empty: bool, ok: bool, problems:[...]}
        """
        import json
        out = []
        rels = self.all("SELECT * FROM relationships")
        ev_by_id = {r["evidence_id"]: r for r in self.all("SELECT * FROM evidence")}
        claim_by_id = {r["claim_id"]: r for r in self.all("SELECT * FROM claims")}
        ent_ids = {r["entity_id"] for r in self.all("SELECT entity_id FROM entities")}
        for rel in rels:
            try:
                refs = json.loads(rel.get("evidence_refs") or "[]")
            except Exception:                      # noqa: BLE001
                refs = []
            claims, problems = [], []
            total_declared = total_found = 0
            for ref in refs:
                if not isinstance(ref, dict):
                    problems.append("REF_NOT_OBJECT")
                    continue
                cid = ref.get("claim_id") or ""
                declared = ref.get("evidence_ids") or []
                total_declared += len(declared)
                missing = [e for e in declared if e not in ev_by_id]
                found = [e for e in declared if e in ev_by_id]
                total_found += len(found)
                if not declared:
                    problems.append(f"NO_EVIDENCE_IDS:{cid}")
                if not cid:
                    problems.append("REF_NO_CLAIM")
                elif cid not in claim_by_id:
                    problems.append(f"CLAIM_MISSING:{cid}")
                else:
                    for e in found:
                        ev = ev_by_id[e]
                        if ev.get("claim_id") != cid:
                            problems.append(f"EVIDENCE_WRONG_CLAIM:{e}")
                    # claim 必须属于某个事件，且事件里应含该关系两端实体
                    ev_id = claim_by_id[cid].get("event_id") or ""
                    if not ev_id:
                        problems.append(f"CLAIM_NO_EVENT:{cid}")
                    elif ev_id not in {r["event_id"] for r in
                                       self.all("SELECT event_id FROM events")}:
                        problems.append(f"CLAIM_EVENT_MISSING:{cid}")
                    else:
                        linked = {r["entity_id"] for r in self.all(
                            "SELECT entity_id FROM event_entities WHERE event_id=?",
                            (ev_id,))}
                        for end in (rel["subject_id"], rel["object_id"]):
                            if end not in linked:
                                problems.append(f"EVENT_ENTITY_MISSING:{end[:12]}")
                if missing:
                    problems.append(f"EVIDENCE_MISSING:{len(missing)}")
            if not refs:
                problems.append("REFS_EMPTY")
            for end in (rel["subject_id"], rel["object_id"]):
                if end not in ent_ids:
                    problems.append(f"ENTITY_MISSING:{end[:12]}")
            out.append({
                "relationship_id": rel["relationship_id"],
                "subject_id": rel["subject_id"],
                "predicate": rel["predicate"],
                "object_id": rel["object_id"],
                "verification_status": rel["verification_status"],
                "claims": claims,
                "declared": total_declared,
                "found": total_found,
                # 结构非空但一条真证据都没有 —— P5-07 指的正是这种
                "semantic_empty": bool(refs) and total_declared == 0,
                "ok": not problems,
                "problems": problems,
            })
        return out


class BridgeCase(TempCase):
    """带桥接的用例：桥接自己的 store 就是断言用的 store（同一连接）。"""

    def setUp(self):
        clear_env()
        self.tmp = tempfile.mkdtemp(prefix="fio_p6b_")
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
FEED_SKY = "https://www.skysports.com/rss/12040"

HEADLINE_BBC = "Chelsea sack Enzo Maresca as head coach"
HEADLINE_SUN = "Chelsea confirm Enzo Maresca sacking"
HEADLINE_SKY = "Chelsea part company with Enzo Maresca"


def item_broadcast():
    return {"link": "https://www.bbc.co.uk/sport/football/1",
            "title": HEADLINE_BBC, "publisher": "BBC Sport",
            "desc": "Chelsea have sacked Enzo Maresca.",
            "published": "2026-11-17T06:00:00+00:00",
            "feed_origin": FEED_BBC}


def item_tabloid():
    return {"link": "https://www.thesun.co.uk/sport/football/2",
            "title": HEADLINE_SUN, "publisher": "The Sun",
            "desc": "Chelsea confirmed the sacking of Enzo Maresca.",
            "published": "2026-11-17T06:10:00+00:00",
            "feed_origin": FEED_SUN}


def item_sky():
    return {"link": "https://www.skysports.com/football/3",
            "title": HEADLINE_SKY, "publisher": "Sky Sports",
            "desc": "Chelsea have parted company with head coach Enzo Maresca.",
            "published": "2026-11-17T06:20:00+00:00",
            "feed_origin": FEED_SKY}


def scan_dict(event, *, extra=None):
    """复刻 bot.py:4807 传给 record_scan 的 9 键字典（当前生产形态）。

    刻意不加 independent_groups：P5-01 未授权，这就是客观现状。
    `extra` 只给「验证下游能接受该字段」的对照用例用，不改变默认行为。
    """
    d = {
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
    if extra:
        d.update(extra)
    return d
