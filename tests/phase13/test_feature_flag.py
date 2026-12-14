"""功能开关隔离测试（FIO-PHASE-13 LINE K）。

要证明的只有四件事：

1. **关着什么都不写。** 总开关关时，桥接不进库，不是「少写一点」。
2. **开着但不批候选，候选不落库。** 三级开关是串联的，子开关不能单开。
3. **开着候选，正式实体清单不被污染。** 候选只在 CANDIDATE_ 命名空间里。
4. **关掉以后回到原状。** 同一进程里先开后关，业务路径照常跑、库里不留残渣。

这些都在独立临时库 + 进程内环境变量里做，跑完即销毁；
不读不写任何持久化配置，也不碰 `data/intel.db`。
"""

import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import entities                                          # noqa: E402
import intel_bridge as ib                                # noqa: E402
import intel_store                                       # noqa: E402

TITLE = "Gillingham appoint John Smith as head coach"
BODY = ("Gillingham have appointed John Smith as their new head coach. "
        "The 51-year-old joins from Tranmere Rovers on a two-year deal.")


class FlagCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p13f_")
        self.db = os.path.join(self.tmp, "intel.db")
        self._saved = {k: os.environ.get(k) for k in
                       ("FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
                        "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_SIGNALS_ENABLED",
                        "FIO_INTEL_CANDIDATES_ENABLED", "FIO_INTEL_DB_PATH",
                        "FIO_INTEL_CANDIDATE_GUESSES")}

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _flags(self, *, bridge=True, claims=True, entities_on=True,
               candidates=True):
        os.environ["FIO_INTEL_BRIDGE_ENABLED"] = "1" if bridge else "0"
        os.environ["FIO_INTEL_CLAIMS_ENABLED"] = "1" if claims else "0"
        os.environ["FIO_INTEL_ENTITIES_ENABLED"] = "1" if entities_on else "0"
        os.environ["FIO_INTEL_SIGNALS_ENABLED"] = "0"
        os.environ["FIO_INTEL_CANDIDATES_ENABLED"] = "1" if candidates else "0"
        os.environ["FIO_INTEL_DB_PATH"] = self.db
        # 单人名是**猜测**（PERSON_NAMES），默认不进候选台账，否则每篇正文
        # 的几十个"看起来像人名"会把队列淹掉。测试要验证「开/关候选开关」
        # 的行为，所以把猜测也打开，让候选这条路真的有数据可走。
        os.environ["FIO_INTEL_CANDIDATE_GUESSES"] = "1" if candidates else "0"

    def _run(self):
        event = {"event_id": "evt_f1", "title": TITLE, "event_type": "APPOINTMENT",
                 "evidence_status": "SINGLE_SOURCE",
                 "evidence_url": "https://www.bbc.co.uk/x",
                 "event_fingerprint": "fp_f1", "domains": ["bbc.co.uk"]}
        items = [{"title": TITLE, "link": "https://www.bbc.co.uk/x",
                  "published": "Wed, 18 Nov 2026 09:30:00 GMT",
                  "publisher": "bbc.co.uk"}]
        claims = [{"title": TITLE, "desc": BODY, "publisher": "bbc.co.uk"}]
        records = [{"url": "https://www.bbc.co.uk/x", "title": TITLE,
                    "desc": BODY, "published": "Wed, 18 Nov 2026 09:30:00 GMT"}]
        # 必须用 Bridge 实例而不是模块级快捷函数：模块级只有 record_scan /
        # record_trace，没有 record_claims，用错了会得到 AttributeError 而不是
        # 「没写入」——那种错误看起来像测试写错，实际会掩盖开关是否生效。
        b = ib.Bridge(db_path=self.db, round_key="flagtest")
        b.open()
        try:
            st = b.record_scan(event, items, observed_at="2026-11-19T00:00:00Z")
            eid = st.get("resolved_event_id") or ""
            st2 = b.record_claims(eid, claims, records,
                                  observed_at="2026-11-19T00:00:00Z")
        finally:
            b.close()
        return st, st2

    def _counts(self):
        if not os.path.exists(self.db):
            return {}
        store = intel_store.open_store(self.db)
        try:
            return store.counts()
        finally:
            store.close()

    # ---------- 1. 关 ----------
    def test_bridge_off_writes_nothing(self):
        self._flags(bridge=False)
        st, _ = self._run()
        self.assertFalse(st.get("enabled"))
        c = self._counts()
        self.assertEqual(c.get("claims", 0), 0)
        self.assertEqual(c.get("entities", 0), 0)

    def test_claims_off_writes_event_but_no_claim(self):
        self._flags(claims=False)
        _st, _st2 = self._run()
        # 不看 `written`：record_scan 已经写了事件与条目，同一个 stats 字典
        # 里的 written 会累加到 2，断言它等于 0 是在测记账口径而不是开关。
        # 这里直接查库：CLAIMS 关掉时不许出现 claim 行。
        c = self._counts()
        self.assertEqual(c.get("claims", 0), 0)
        self.assertEqual(c.get("events", 0), 1, "事件层不受 claims 开关影响")

    def test_entities_off_writes_no_entity(self):
        self._flags(entities_on=False, candidates=True)
        self._run()
        c = self._counts()
        self.assertEqual(c.get("entities", 0), 0)
        self.assertEqual(c.get("claims", 0), 1)

    # ---------- 2. 候选子开关 ----------
    def test_candidates_off_writes_no_candidate_row(self):
        self._flags(candidates=False)
        self._run()
        store = intel_store.open_store(self.db)
        try:
            rows = store._conn.execute(
                "SELECT COUNT(*) FROM entities "
                "WHERE substr(entity_type,1,10)='CANDIDATE_'").fetchone()[0]
        finally:
            store.close()
        self.assertEqual(rows, 0)

    def test_candidates_on_persists_candidate_but_keeps_formal_clean(self):
        self._flags(candidates=True)
        self._run()
        store = intel_store.open_store(self.db)
        try:
            cands = store._conn.execute(
                "SELECT canonical_name FROM entities "
                "WHERE substr(entity_type,1,10)='CANDIDATE_'").fetchall()
            formal = [r["canonical_name"] for r in store.entities()]
        finally:
            store.close()
        # 「John Smith」不在种子里，正确行为是进候选而不是被当成正式实体
        self.assertTrue(any("john" in (r[0] or "") for r in cands),
                        [r[0] for r in cands])
        self.assertFalse(any("john" in n.lower() for n in formal), formal)

    # ---------- 3. 开→关 ----------
    def test_off_after_on_leaves_business_path_working(self):
        self._flags(candidates=True)
        self._run()
        before = self._counts()
        self.assertGreaterEqual(before.get("claims", 0), 1)

        self._flags(bridge=False)
        self._run()                                    # 关掉后再跑一轮
        after = self._counts()
        self.assertEqual(after, before,
                         "关闭后不得再写入任何行；已有行也不得被改动")
        # 关闭态下业务模块照常可用（不依赖桥接）。
        # 先 seed 再断言：这一轮从未写过实体，空清单是正常的，
        # 断言「非空」之前必须自己把种子放进去，否则测的是「桥接有没有建实体」。
        store = intel_store.open_store(self.db)
        try:
            entities.EntityRegistry(store).seed()
            self.assertTrue(store.entities())
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
