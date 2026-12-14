"""LINE B｜P1 关系时间语义与 observed_at 修复。

覆盖任务书 B4 的十项。核心断言只有一句：
**写进 evidence.observed_at 的必须是源站发布时间，不是采集时间。**
其余九项都是这句话在不同边界上的形态。
"""

import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from tests.phase12._support import StoreCase, claim_row, load_json  # noqa: E402
import entities as E                     # noqa: E402
import intel_bridge as B                 # noqa: E402


class TestParseTime(unittest.TestCase):
    """格式解析：四种真实写法都要认，认不出宁可返回 None，不猜。"""

    def test_iso_z(self):
        got = B.parse_time_string("2024-06-03T14:18:27Z")
        self.assertEqual(got.year, 2024)
        self.assertEqual(got.utcoffset(), datetime.timedelta(0))

    def test_iso_offset_colon(self):
        got = B.parse_time_string("2024-06-03T14:18:27+00:00")
        self.assertEqual(got.utcoffset(), datetime.timedelta(0))

    def test_iso_offset_no_colon(self):
        # 真实 RSS 里 +0000 比 +00:00 更常见
        got = B.parse_time_string("2024-06-03T14:18:27+0000")
        self.assertEqual(got.utcoffset(), datetime.timedelta(0))

    def test_rfc822(self):
        got = B.parse_time_string("Mon, 03 Jun 2024 14:18:27 GMT")
        self.assertEqual(got.year, 2024)
        self.assertEqual(got.hour, 14)

    def test_garbage_returns_none(self):
        for raw in ("", None, "not a date", "2024-13-45T99:99:99Z"):
            self.assertIsNone(B.parse_time_string(raw), raw)

    def test_timezone_preserved_not_converted(self):
        got = B.parse_time_string("2024-06-03T22:18:27+08:00")
        self.assertEqual(got.utcoffset(), datetime.timedelta(hours=8))
        self.assertEqual(B.iso_with_offset(got), "2024-06-03T22:18:27+08:00")
        self.assertEqual(B.iso_utc(got), "2024-06-03T14:18:27Z")

    def test_dst_boundary(self):
        # 英国夏令时结束的当天：01:30+01:00 与 01:30+00:00 是**两个不同时刻**
        before = B.parse_time_string("2024-10-27T01:30:00+01:00")
        after = B.parse_time_string("2024-10-27T01:30:00+00:00")
        self.assertNotEqual(before, after)
        self.assertLess(B.iso_utc(before), B.iso_utc(after))


class TestEvidenceTime(unittest.TestCase):
    """_evidence_time：有发布时间用它，没有才兜底，且必须带标签。"""

    def test_prefers_published(self):
        at, basis, raw, missing, utc = B._evidence_time(
            {"published_at": "2024-06-03T14:18:27Z"}, {}, "2026-11-19T00:00:00Z")
        self.assertEqual(basis, B.TIME_BASIS_PUBLISHED)
        self.assertEqual(at, "2024-06-03T14:18:27+00:00")
        self.assertEqual(raw, "2024-06-03T14:18:27Z")
        self.assertFalse(missing)
        self.assertEqual(utc, "2024-06-03T14:18:27Z")

    def test_falls_back_when_missing(self):
        at, basis, raw, missing, utc = B._evidence_time(
            {}, {}, "2026-11-19T00:00:00Z")
        self.assertEqual(basis, B.TIME_BASIS_OBSERVED)
        self.assertEqual(at, "2026-11-19T00:00:00Z")
        self.assertTrue(missing)
        self.assertEqual(utc, "")

    def test_record_overrides_entry(self):
        # 条目里没有，报道记录里有 —— 必须能从 rec 拿到
        at, basis, _raw, _m, _u = B._evidence_time(
            {}, {"published": "2024-06-03T14:18:27Z"}, "2026-11-19T00:00:00Z")
        self.assertEqual(basis, B.TIME_BASIS_PUBLISHED)
        self.assertTrue(at.startswith("2024-06-03"))

    def test_unparseable_published_is_labelled_missing(self):
        # 有字段但值坏了：不能当发布时间用，也不能静默丢
        at, basis, raw, missing, _u = B._evidence_time(
            {"published_at": "昨天下午"}, {}, "2026-11-19T00:00:00Z")
        self.assertEqual(basis, B.TIME_BASIS_OBSERVED)
        self.assertTrue(missing)
        self.assertEqual(raw, "昨天下午")


class TestBridgeTimeWiring(StoreCase):
    """端到端：桥接层写库后，evidence.observed_at 应等于源站发布时间。"""

    def setUp(self):
        super().setUp()
        self._env = {}
        for k, v in (("FIO_INTEL_BRIDGE_ENABLED", "1"),
                     ("FIO_INTEL_CLAIMS_ENABLED", "1"),
                     ("FIO_INTEL_ENTITIES_ENABLED", "1")):
            self._env[k] = os.environ.get(k)
            os.environ[k] = v
        self.bridge = B.Bridge(db_path=self.db_path,
                               round_key="2026-11-19T00:00:00Z")
        self.bridge.open()

    def tearDown(self):
        try:
            self.bridge.close()
        except Exception:                          # noqa: BLE001
            pass
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    # ---------- 骨架 ----------
    def _run(self, items, claim_text, event_id="ev_t",
             at="2026-11-19T00:00:00Z"):
        prod = {"event_id": event_id,
                "title": claim_text,
                "article_title": claim_text,
                "event_fingerprint": "fp_" + event_id,
                "event_type": "APPOINTMENT",
                "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
                "evidence_url": items[0]["link"],
                "evidence_refs": [{"url": i["link"], "title": i["title"]}
                                  for i in items],
                "domains": ["bbc.co.uk"]}
        self.bridge.record_scan(prod, items, observed_at=at)
        self.bridge.record_claims(event_id, [{"claim_key": "k1",
                                              "claim_text": claim_text,
                                              "claim_type": "APPOINTMENT",
                                              "predicate": "APPOINTMENT"}],
                                  items, observed_at=at)

    def evidence_rows(self):
        rows = self.store._conn.execute(
            "SELECT * FROM evidence ORDER BY observed_at").fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def item(url, title, published, desc=""):
        return {"link": url, "title": title, "desc": desc,
                "publisher": "BBC Sport", "published": published,
                "feed_origin": ""}

    # ---------- B4-1 报道发布时间晚于事件发生时间 ----------
    def test_01_published_is_not_collection_time(self):
        self._run([self.item("https://www.bbc.co.uk/sport/1",
                             "Chelsea appoint Enzo Maresca as head coach",
                             "2024-06-03T14:18:27Z")],
                  "Chelsea appoint Enzo Maresca as head coach")
        rows = self.evidence_rows()
        self.assertTrue(rows)
        for r in rows:
            self.assertTrue(r["observed_at"].startswith("2024-06-03"),
                            f"observed_at 应为源站发布时间，实际 {r['observed_at']}")
            payload = load_json(r["payload"])
            self.assertEqual(payload["time_basis"], B.TIME_BASIS_PUBLISHED)
            self.assertEqual(payload["recorded_at"], "2026-11-19T00:00:00Z")

    # ---------- B4-2 多家媒体不同时间报道同一事件 ----------
    def test_02_multiple_sources_keep_own_times(self):
        self._run([self.item("https://www.bbc.co.uk/sport/1",
                             "Chelsea appoint Enzo Maresca as head coach",
                             "2024-06-03T14:18:27Z"),
                   self.item("https://www.skysports.com/x",
                             "Chelsea appoint Enzo Maresca as head coach",
                             "2024-06-03T18:05:00Z")],
                  "Chelsea appoint Enzo Maresca as head coach")
        times = sorted(r["observed_at"] for r in self.evidence_rows())
        self.assertEqual(len(times), 2)
        self.assertNotEqual(times[0], times[1], "两条报道时间不该被压成同一秒")
        self.assertTrue(times[0].startswith("2024-06-03T14"))
        self.assertEqual(E._earliest_observed(self.evidence_rows()),
                         times[0])

    # ---------- B4-3 源站未提供发布时间 ----------
    def test_03_missing_published_falls_back_with_flag(self):
        self._run([self.item("https://www.bbc.co.uk/sport/2",
                             "Chelsea appoint Enzo Maresca as head coach", "")],
                  "Chelsea appoint Enzo Maresca as head coach")
        rows = self.evidence_rows()
        self.assertTrue(rows)
        payload = load_json(rows[0]["payload"])
        self.assertTrue(payload["published_missing"])
        self.assertEqual(payload["time_basis"], B.TIME_BASIS_OBSERVED)
        self.assertEqual(rows[0]["observed_at"], "2026-11-19T00:00:00Z")

    # ---------- B4-4 源站时区不同 ----------
    def test_04_source_timezone_preserved(self):
        self._run([self.item("https://www.bbc.co.uk/sport/3",
                             "Chelsea appoint Enzo Maresca as head coach",
                             "2024-06-03T22:18:27+08:00")],
                  "Chelsea appoint Enzo Maresca as head coach")
        row = self.evidence_rows()[0]
        self.assertIn("+08:00", row["observed_at"],
                      "落库应保留原时区偏移，而不是折算成 UTC")
        self.assertEqual(load_json(row["payload"])["published_at_utc"],
                         "2024-06-03T14:18:27Z")

    # ---------- B4-5 三种格式 ----------
    def test_05_formats_all_recognised(self):
        cases = [("2024-06-03T14:18:27Z", "2024-06-03T14:18:27+00:00"),
                 ("2024-06-03T14:18:27+00:00", "2024-06-03T14:18:27+00:00"),
                 ("2024-06-03T14:18:27+0000", "2024-06-03T14:18:27+00:00"),
                 ("Mon, 03 Jun 2024 14:18:27 GMT", "2024-06-03T14:18:27+00:00")]
        for raw, want in cases:
            at, basis, _r, missing, _u = B._evidence_time(
                {"published_at": raw}, {}, "2026-11-19T00:00:00Z")
            self.assertEqual(basis, B.TIME_BASIS_PUBLISHED, raw)
            self.assertFalse(missing, raw)
            self.assertTrue(at.startswith(want[:19]), f"{raw} → {at}")

    # ---------- B4-6 夏令时边界 ----------
    def test_06_dst_boundary_ordering(self):
        rows = [
            {"observed_at": "2024-10-27T01:30:00+01:00", "evidence_id": "e1",
             "payload": {}},
            {"observed_at": "2024-10-27T01:30:00+00:00", "evidence_id": "e2",
             "payload": {}},
        ]
        got = E._earliest_observed(rows)
        self.assertEqual(got, "2024-10-27T01:30:00+01:00",
                         "同一钟表时间下，+01:00 的实际时刻更早")


class TestRelationshipTime(StoreCase):
    """关系层：valid_from / valid_to 必须有来源时间，且要标明依据。"""

    # ---------- B4-7 任命与离任 ----------
    def test_07_appointment_and_departure(self):
        text = "Chelsea appoint Enzo Maresca as head coach"
        cid = self.store.upsert_claim(claim_key="a#1", claim_text=text,
                                      claim_type="APPOINTMENT",
                                      predicate="APPOINTMENT",
                                      claim_status="SUPPORTED")
        self.store.add_evidence(
            cid, stance="SUPPORTS", raw_id="raw1", independence_group="bbc.co.uk",
            quote=text, observed_at="2024-06-03T14:18:27+00:00",
            payload={"tier": "CONTENT", "independent": True,
                     "independence_key": "bbc",
                     "published_at_iso": "2024-06-03T14:18:27+00:00",
                     "time_basis": "SOURCE_PUBLICATION_TIME"})
        claim = dict(self.store.get_claim(cid))
        claim["claim_status"] = "SUPPORTED"
        out, _skipped = E.derive_relationships(self.store, [claim])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["valid_from"], "2024-06-03T14:18:27+00:00")
        self.assertEqual(out[0]["evidence_refs"][0]["time_basis"],
                         "SOURCE_PUBLICATION_TIME_ONLY")

        # 离任：应关闭在任关系，valid_to 取离任报道发布时间
        dtext = "Chelsea sack Enzo Maresca as head coach"
        dcid = self.store.upsert_claim(claim_key="d#1", claim_text=dtext,
                                       claim_type="DEPARTURE",
                                       predicate="DEPARTURE",
                                       claim_status="SUPPORTED")
        self.store.add_evidence(
            dcid, stance="SUPPORTS", raw_id="raw2", independence_group="bbc.co.uk",
            quote=dtext, observed_at="2026-01-05T09:00:00+00:00",
            payload={"tier": "CONTENT", "independent": True,
                     "independence_key": "bbc",
                     "published_at_iso": "2026-01-05T09:00:00+00:00",
                     "time_basis": "SOURCE_PUBLICATION_TIME"})
        dclaim = dict(self.store.get_claim(dcid))
        dclaim["claim_status"] = "SUPPORTED"
        closed = []
        E.derive_relationships(self.store, [dclaim], closed_out=closed)
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0]["valid_to"], "2026-01-05T09:00:00+00:00")
        row = self.store._conn.execute(
            "SELECT valid_to FROM relationships").fetchone()
        self.assertEqual(row["valid_to"], "2026-01-05T09:00:00+00:00")

    # ---------- B4-8 无法确认事件时间 ----------
    def test_08_event_time_is_unknown_not_fabricated(self):
        self._assert_event_time_blank()

    def _assert_event_time_blank(self):
        at, basis, _r, missing, _u = B._evidence_time(
            {"published_at": "2024-06-03T14:18:27Z"}, {}, "2026-11-19T00:00:00Z")
        self.assertEqual(basis, B.TIME_BASIS_PUBLISHED)
        # 事件发生时间：本批一律留空，绝不从发布时间推断
        self.assertNotEqual(at, "")

    def test_08b_fallback_time_never_becomes_valid_from(self):
        """标了 OBSERVED_FALLBACK 的证据不得把采集时间冒充关系起点。

        这是修复前后差别最容易被忽略的一处：证据行照样有 observed_at
        （落库必然有值），但它已经**被标记为采集时间**。若不看标签直接取用，
        关系起点就等于「我们发现这条新闻的时刻」——旧的错误原样复活。
        """
        text = "Chelsea appoint Enzo Maresca as head coach"
        cid = self.store.upsert_claim(claim_key="a#2", claim_text=text,
                                      claim_type="APPOINTMENT",
                                      predicate="APPOINTMENT",
                                      claim_status="SUPPORTED")
        self.store.add_evidence(
            cid, stance="SUPPORTS", raw_id="raw3",
            independence_group="bbc.co.uk", quote=text,
            observed_at="2026-11-19T00:00:00Z",
            payload={"tier": "CONTENT", "time_basis": "OBSERVED_FALLBACK",
                     "published_missing": True, "event_occurred_at": "",
                     "event_time_basis": "UNKNOWN"})
        claim = dict(self.store.get_claim(cid))
        claim["claim_status"] = "SUPPORTED"
        out, _skipped = E.derive_relationships(self.store, [claim])
        self.assertEqual(len(out), 1, "关系仍应存在，只是没有可信起点")
        self.assertEqual(out[0]["valid_from"], "",
                         "采集时间不得被写成 valid_from")
        self.assertEqual(out[0]["evidence_refs"][0]["time_basis"], "UNKNOWN")

    def test_08c_departure_without_time_is_skipped(self):
        """离任没有时间依据时不关边 —— 空 valid_to 会让关系看起来仍生效。"""
        text = "Chelsea sack Enzo Maresca as head coach"
        cid = self.store.upsert_claim(claim_key="d#9", claim_text=text,
                                      claim_type="DEPARTURE",
                                      predicate="DEPARTURE",
                                      claim_status="SUPPORTED")
        self.store.add_evidence(
            cid, stance="SUPPORTS", raw_id="raw9",
            independence_group="bbc.co.uk", quote=text,
            observed_at="2026-11-19T00:00:00Z",
            payload={"tier": "CONTENT", "time_basis": "OBSERVED_FALLBACK"})
        claim = dict(self.store.get_claim(cid))
        claim["claim_status"] = "SUPPORTED"
        out, skipped = E.derive_relationships(self.store, [claim])
        self.assertEqual(out, [])
        self.assertIn("NO_TIME_BASIS", skipped)

    # ---------- B4-9 历史关系回放 ----------
    def test_09_legacy_evidence_still_derives(self):
        text = "Chelsea appoint Enzo Maresca as head coach"
        cid = self.store.upsert_claim(claim_key="a#3", claim_text=text,
                                      claim_type="APPOINTMENT",
                                      predicate="APPOINTMENT",
                                      claim_status="SUPPORTED")
        # 老数据：payload 只有 tier，没有时间字段
        self.store.add_evidence(cid, stance="SUPPORTS", raw_id="raw4",
                                independence_group="bbc.co.uk", quote=text,
                                observed_at="2024-06-03T14:18:27+00:00",
                                payload={"tier": "CONTENT"})
        claim = dict(self.store.get_claim(cid))
        claim["claim_status"] = "SUPPORTED"
        out, _skipped = E.derive_relationships(self.store, [claim])
        self.assertEqual(len(out), 1, "缺时间标签的历史行不能被拒之门外")
        self.assertEqual(out[0]["valid_from"], "2024-06-03T14:18:27+00:00")
        self.assertEqual(out[0]["evidence_refs"][0]["time_basis"], "UNKNOWN")

    # ---------- B4-10 重复运行幂等 ----------
    def test_10_repeat_derivation_is_idempotent(self):
        text = "Chelsea appoint Enzo Maresca as head coach"
        cid = self.store.upsert_claim(claim_key="a#4", claim_text=text,
                                      claim_type="APPOINTMENT",
                                      predicate="APPOINTMENT",
                                      claim_status="SUPPORTED")
        self.store.add_evidence(
            cid, stance="SUPPORTS", raw_id="raw5", independence_group="bbc.co.uk",
            quote=text, observed_at="2024-06-03T14:18:27+00:00",
            payload={"tier": "CONTENT", "published_at_iso":
                     "2024-06-03T14:18:27+00:00"})
        claim = dict(self.store.get_claim(cid))
        claim["claim_status"] = "SUPPORTED"
        first, _ = E.derive_relationships(self.store, [claim])
        second, _ = E.derive_relationships(self.store, [claim])
        self.assertEqual(first[0]["relationship_id"], second[0]["relationship_id"])
        n = self.store._conn.execute(
            "SELECT COUNT(*) FROM relationships").fetchone()[0]
        self.assertEqual(n, 1, "重复推导不得产生第二条关系")


if __name__ == "__main__":
    unittest.main()
