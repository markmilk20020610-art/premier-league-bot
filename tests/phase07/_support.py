"""FIO-PHASE-07 共享支撑。

与 phase05 / phase06 的区别：**本批源码已被修改**（P6-01 / P6-02 实际应用）。
所以这里的支撑多做一件事 —— 把「补丁在不在位」变成可断言的事实，
而不是靠报告里的说法。任何断言补丁行为的用例，先调 patch_state() 自证前提。

复用关系：
    phase06/_support.py  提供隔离库、注入器、悬挂总账、关系证据审计
    本模块                在其之上加：补丁状态探针、文件指纹、三信号场景
"""

import hashlib
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)


def _load_p6():
    """按文件路径加载 phase06 的工具箱，**不能**直接 `import _support`。

    两个目录下都有 _support.py，谁先被 import 就占住 sys.modules 里的
    `_support` 这个名字。phase07 的测试文件会先把本目录插到 sys.path[0]，
    于是 `import _support` 拿到的正是**自己**（半初始化），任务书里
    「共用一套注入器」的意图就变成了循环导入。
    给个独立模块名加载，物理上只有一份实现，名字上互不覆盖。
    """
    path = os.path.join(REPO, "tests", "phase06", "_support.py")
    spec = importlib.util.spec_from_file_location("_p6_support", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_p6_support"] = mod
    spec.loader.exec_module(mod)
    return mod


P6 = _load_p6()

env = P6.env
clear_env = P6.clear_env
break_method = P6.break_method
break_class_method = P6.break_class_method
TempCase = P6.TempCase
BridgeCase = P6.BridgeCase
item_broadcast = P6.item_broadcast
item_tabloid = P6.item_tabloid
item_sky = P6.item_sky
scan_dict = P6.scan_dict

import intel_store as S                                   # noqa: E402
import signals as SIG                                     # noqa: E402


# ==================== 补丁状态探针 ====================
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def repo_sha(name):
    return sha256_file(os.path.join(REPO, name))


# P6-01 应用后的独有标记：errors 记录里的 stage 字段。原文没有这个键。
_P601_MARKERS = ('"stage": "EMIT"', 'except Exception as e:                      # noqa: BLE001')
# P6-02 应用后的独有标记：合并 helper 与它的调用点
_P602_MARKERS = ("def _merge_rel_refs(old, new):", "_json(merged)")


def _read(name):
    with open(os.path.join(REPO, name), encoding="utf-8") as f:
        return f.read()


read_src = _read


def patch_state():
    """返回 {'P6-01': bool, 'P6-02': bool, 'markers': {...}}。

    判据是源码里同时出现全部标记串 —— 只要有一条缺失就算没应用，
    防止「只贴了一半 diff」这种最难查的状态。
    """
    sig_src = _read("signals.py")
    store_src = _read("intel_store.py")
    m1 = {k: (k in sig_src) for k in _P601_MARKERS}
    m2 = {k: (k in store_src) for k in _P602_MARKERS}
    return {"P6-01": all(m1.values()), "P6-02": all(m2.values()),
            "markers": {"P6-01": m1, "P6-02": m2},
            "sig_lines": len(sig_src.splitlines()),
            "store_lines": len(store_src.splitlines())}


class PatchAppliedCase(TempCase):
    """所有断言补丁行为的用例都继承它：先证明补丁真的在位，再谈行为。"""

    def setUp(self):
        super().setUp()
        self.state = patch_state()

    def require(self, patch):
        self.assertTrue(self.state[patch],
                        "%s 未在位，本用例前提不成立：%r"
                        % (patch, self.state["markers"][patch]))


# ==================== 造数 ====================
def seed_claim_with_conflict(store):
    """造一条「同时有支持与反驳证据」的主张 —— 一次 handle 会产出 2 条信号。

    这是引擎单批次产出信号最多的场景（NEW_EVIDENCE + EVIDENCE_CONTRADICTS），
    也是 P5-06 / P6-01 的真实触发点。
    """
    store.upsert_event(event_id="ev_c", title="Chelsea appoint Enzo Maresca",
                       evidence_status="MULTIPLE_INDEPENDENT_SOURCES")
    cid = store.upsert_claim(claim_key="p7#C1",
                             claim_text="Chelsea appoint Enzo Maresca",
                             predicate="APPOINTMENT", event_id="ev_c")
    src = store.upsert_source("bbc.co.uk")
    raw1 = store.upsert_raw_item(src, url="https://bbc.co.uk/p7-1",
                                  content_hash="p7h1", title="t1")
    raw2 = store.upsert_raw_item(src, url="https://bbc.co.uk/p7-2",
                                  content_hash="p7h2", title="t2")
    store.add_evidence(cid, stance=S.SUPPORTS, source_id=src, raw_id=raw1,
                       independence_group="bbc.co.uk")
    store.add_evidence(cid, stance=S.CONTRADICTS, source_id=src, raw_id=raw2,
                       independence_group="bbc.co.uk")
    return cid


def seed_two_claims(store):
    """两条互不相关的主张，用于验证「一个事件失败不影响另一个事件」。"""
    store.upsert_event(event_id="ev_x", title="Event X", evidence_status="REPORTED")
    cid_x = store.upsert_claim(claim_key="p7#X", claim_text="Claim X",
                               predicate="TRANSFER", event_id="ev_x")
    store.upsert_event(event_id="ev_y", title="Event Y", evidence_status="REPORTED")
    cid_y = store.upsert_claim(claim_key="p7#Y", claim_text="Claim Y",
                               predicate="TRANSFER", event_id="ev_y")
    return cid_x, cid_y


def signal_types(store):
    return [r["signal_type"] for r in store._conn.execute(
        "SELECT signal_type FROM signals ORDER BY created_at, rowid").fetchall()]


def rel_refs(store, rid=None):
    import json
    if rid:
        row = store._conn.execute(
            "SELECT evidence_refs FROM relationships WHERE relationship_id=?",
            (rid,)).fetchone()
    else:
        row = store._conn.execute("SELECT evidence_refs FROM relationships").fetchone()
    return json.loads(row["evidence_refs"]) if row else None


if __name__ == "__main__":
    unittest.main()
