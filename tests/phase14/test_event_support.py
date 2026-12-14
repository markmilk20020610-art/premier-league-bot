"""FIO-PHASE-14 LINE E 任务二：多源支持向事件层传递（修 DEF-08）。

三条红线：
  · 事件层独立来源数 ≠ 各事实来源数相加（防"人为增加来源"）
  · 官方来源命中优先于来源计数
  · 只升级不降级（不覆盖生产侧给出的 OFFICIAL_CONFIRMED）
"""

import os
import shutil
import tempfile
import unittest

import event_support as esup
import intel_store as S


class EventSupportTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="fio_p14_evsup_")
        self.path = os.path.join(self.dir, "t.db")
        self.store = S.open_store(self.path)

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---------- 构造 ----------
    def _add(self, claim_key, title, domain, at, *, subject="manutd",
             predicate="OTHER", body_desc=""):
        sid = self.store.upsert_source(domain)
        raw = self.store.upsert_raw_item(
            sid, url=f"https://{domain}/{abs(hash(title))}", title=title,
            published_at=at, content_hash=str(abs(hash(title + at))))
        cid = self.store.upsert_claim(claim_key=claim_key, claim_text=title,
                                      predicate=predicate, subject_key=subject)
        self.store.add_evidence(cid, stance="SUPPORTS", source_id=sid, raw_id=raw,
                                independence_group=domain, quote=body_desc)
        return cid, raw

    def _event(self, eid="evt_test", title="Test event"):
        self.store.upsert_event(event_id=eid, title=title)
        return eid

    # ---------- 1. 同一事实两家独立 → 多源 ----------
    def test_two_orgs_same_fact_is_multi_source(self):
        eid = self._event()
        cid, _ = self._add("manutd#OTHER",
                           "Manchester United confirm new training ground plan",
                           "bbc.co.uk", "2026-11-18T10:00:00Z")
        self._add("manutd#OTHER",
                  "Manchester United confirm training ground plan",
                  "theguardian.com", "2026-11-18T10:30:00Z")
        self.store.link_event_claims(eid, [cid])
        got = esup.write(self.store, eid)
        self.assertEqual(got["org_count"], 2)
        row = self.store.get_event(eid)
        self.assertEqual(row["independent_groups"], 2)
        self.assertEqual(row["evidence_status"],
                         esup.EVIDENCE_MULTI)

    # ---------- 2. 两件不同事实各一家 → 不是多源（禁止相加） ----------
    def test_two_facts_one_org_each_is_not_multi_source(self):
        eid = self._event()
        cid, _ = self._add("mancity#DISCIPLINE",
                           "Manchester City charges: were players signed in the "
                           "charges period?", "bbc.co.uk",
                           "2026-10-13T10:13:00Z", subject="mancity")
        self._add("mancity#DISCIPLINE",
                  "Premier League sent clear justice warning over Man City appeal "
                  "after sponsor threat", "mirror.co.uk",
                  "2026-11-18T16:56:00Z", subject="mancity")
        self.store.link_event_claims(eid, [cid])
        got = esup.compute(self.store, eid)
        self.assertEqual(got["org_count"], 1,
                         "两个不同事实的 1 家不能加成 2 家")
        self.assertTrue(got["fact_conflict"])
        self.assertEqual(got["status"], esup.EVIDENCE_SINGLE)

    # ---------- 3. 同集团两个域名只算 1 家 ----------
    def test_same_org_domains_count_once(self):
        eid = self._event()
        cid, _ = self._add("manutd#OTHER", "United announce stadium plan",
                           "skysports.com", "2026-11-18T10:00:00Z")
        self._add("manutd#OTHER", "United confirm stadium plan details",
                  "sky.com", "2026-11-18T10:20:00Z")
        self.store.link_event_claims(eid, [cid])
        got = esup.compute(self.store, eid)
        self.assertEqual(got["org_count"], 1)

    # ---------- 4. 官方来源优先 ----------
    def test_official_source_sets_official_status(self):
        eid = self._event()
        cid, _ = self._add("premierleague#OTHER",
                           "Premier League confirm rule change",
                           "premierleague.com", "2026-11-18T10:00:00Z",
                           subject="premierleague")
        self.store.link_event_claims(eid, [cid])
        got = esup.write(self.store, eid)
        self.assertEqual(got["written_status"], esup.EVIDENCE_OFFICIAL)

    # ---------- 5. 只升级不降级 ----------
    def test_do_not_downgrade_official(self):
        eid = self._event()
        cid, _ = self._add("manutd#OTHER", "United statement",
                           "bbc.co.uk", "2026-11-18T10:00:00Z")
        self.store.link_event_claims(eid, [cid])
        self.store.set_event_support(eid,
                                     evidence_status=esup.EVIDENCE_OFFICIAL)
        esup.write(self.store, eid)
        self.assertEqual(self.store.get_event(eid)["evidence_status"],
                         esup.EVIDENCE_OFFICIAL)

    # ---------- 6. DEF-08 回归：字段不再恒空 ----------
    def test_def_08_no_longer_all_single_source(self):
        eid = self._event()
        cid, _ = self._add("leicester#COMMERCIAL",
                           "Leicester City split with sponsor after complaints",
                           "bbc.co.uk", "2026-11-18T19:10:00Z",
                           subject="leicester")
        self._add("leicester#COMMERCIAL",
                  "Leicester part ways with BC Game after sponsor row",
                  "theguardian.com", "2026-11-18T19:01:00Z",
                  subject="leicester")
        self.store.link_event_claims(eid, [cid])
        esup.write(self.store, eid)
        row = self.store.get_event(eid)
        self.assertEqual(row["independent_groups"], 2,
                         "DEF-08：事件层独立性字段必须有值")
        p = row["payload"]
        # get_event() 已把 payload 解成 dict；兼容仍返回字符串的实现
        if not isinstance(p, dict):
            import json
            p = json.loads(p)
        self.assertEqual(p["support_orgs"], ["bbc", "gmg"])
        self.assertEqual(p["support_source"], "DERIVED")
        # 独立性字段与诊断字段必须能区分（相加 vs 单事实最大集）
        self.assertEqual(p["support_org_count"], 2)
        self.assertFalse(p["support_fact_conflict"])

    # ---------- 7. 幂等 ----------
    def test_write_is_idempotent(self):
        # 两条标题必须指向**同一事实**（共享 >=2 个内容词），否则 fixture 本身
        # 造出来的是两件事，测的就不是"重复写入是否稳定"了。
        eid = self._event()
        cid, _ = self._add("manutd#OTHER", "United announce stadium plan",
                           "bbc.co.uk", "2026-11-18T10:00:00Z")
        self._add("manutd#OTHER", "United confirm stadium plan details",
                  "theguardian.com", "2026-11-18T10:30:00Z")
        self.store.link_event_claims(eid, [cid])
        a = esup.write(self.store, eid)
        b = esup.write(self.store, eid)
        self.assertEqual(a["org_count"], b["org_count"])
        self.assertEqual(a["orgs"], b["orgs"])
        self.assertEqual([f["fact_id"] for f in a["facts"]],
                         [f["fact_id"] for f in b["facts"]],
                         "同一输入两次计算的事实分组必须一致")
        row = self.store.get_event(eid)
        self.assertEqual(row["independent_groups"], 2)

    # ---------- 8. UNDECIDED 不得被当成同一事实来放大来源 ----------
    def test_undecided_grain_does_not_inflate(self):
        # 两条标题只共享 1 个通用词（plan），claim_grain 判 UNDECIDED →
        # 必须按两件事处理，不能因为"标题像"就凑成 2 家独立来源。
        eid = self._event()
        cid, _ = self._add("manutd#OTHER", "United announce plan A",
                           "bbc.co.uk", "2026-11-18T10:00:00Z")
        self._add("manutd#OTHER", "New plan for Old Trafford rail link",
                  "theguardian.com", "2026-11-18T10:30:00Z")
        self.store.link_event_claims(eid, [cid])
        got = esup.compute(self.store, eid)
        self.assertEqual(got["org_count"], 1, "UNDECIDED 不能算成多源")
        self.assertEqual(got["status"], esup.EVIDENCE_SINGLE)
        self.assertTrue(got["fact_conflict"])
        # 诊断字段仍记录相加结果，用于暴露过并
        self.assertEqual(got["orgs_union"], ["bbc", "gmg"])
        self.assertGreater(got["orgs_union_count"], got["org_count"])

    # ---------- 9. 只升级：生产侧给过的更大集合不被改小 ----------
    def test_only_upgrade_keeps_larger_production_groups(self):
        eid = self._event()
        cid, _ = self._add("manutd#OTHER", "United announce stadium plan",
                           "bbc.co.uk", "2026-11-18T10:00:00Z")
        self.store.link_event_claims(eid, [cid])
        self.store.set_event_support(eid, independent_groups=3)
        esup.write(self.store, eid)
        self.assertEqual(self.store.get_event(eid)["independent_groups"], 3,
                         "已有更大独立组数时不得被本地计算改小")

    # ---------- 10. 无 claim / 无 evidence 不炸，也不虚报多源 ----------
    def test_empty_event_is_single_source(self):
        eid = self._event()
        got = esup.write(self.store, eid)
        self.assertEqual(got["org_count"], 0)
        self.assertEqual(got["status"], esup.EVIDENCE_SINGLE)
        self.assertEqual(self.store.get_event(eid)["independent_groups"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
