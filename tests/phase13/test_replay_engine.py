"""PHASE-13 重放工具链测试。

全部离线：网络用注入的假抓取器替代，数据库用临时目录。
这样做不是为了「让测试好过」，而是因为这些测试要证明的是**引擎自身**的
行为（断点续跑、幂等、重试上限、时间保留、悬挂端点），
真实网络的不确定性会把它们变成随机失败。
真实来源验证另有其事：由 `tests/phase13/test_real_source_live.py` 在没有
网络时主动 skip，并在交付报告里标明「本次未跑」。
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import body_pipeline                                     # noqa: E402
from tools.phase13 import replay_dataset as RD           # noqa: E402
from tools.phase13 import replay_metrics as RM           # noqa: E402
from tools.phase13 import real_source_replay as RR       # noqa: E402
from tools.phase13 import replay_chain as RC             # noqa: E402


def make_html(title, body_paras, published="2026-11-18T09:30:00Z"):
    ps = "".join(f"<p>{p}</p>" for p in body_paras)
    return (f"<html><head><title>{title}</title>"
            f'<meta property="article:published_time" content="{published}">'
            f"</head><body><nav>Menu Home Football</nav><article>"
            f"<h1>{title}</h1>{ps}</article><footer>Copyright</footer>"
            f"</body></html>").encode("utf-8")


PARAS = [
    "Chelsea have appointed Enzo Maresca as their new head coach on a five-year contract.",
    "The 44-year-old arrives from Leicester City after leading them back to the Premier League.",
    "Maresca said he was delighted to join a club with such a strong tradition in English football.",
    "He will meet the squad at Cobham on Monday before his first match in charge this weekend.",
]

TINY_HTML = b"<html><body><p>Short.</p></body></html>"


class FakeFetcher:
    """按 URL 决定返回什么；记录调用次数，供重试与幂等断言。"""

    def __init__(self, table):
        self.table = table
        self.calls = []

    def __call__(self, url, timeout=15):
        self.calls.append(url)
        got = self.table.get(url)
        if callable(got):
            got = got(len(self.calls))
        if got is None:
            return 0, b"", 5, "not found"
        if isinstance(got, Exception):
            return 0, b"", 5, f"{type(got).__name__}: {got}"
        return 200, got, 12, ""


def art(aid, url, cat="APPOINTMENT", published="Wed, 18 Nov 2026 09:30:00 GMT"):
    return {"article_id": aid, "category": cat, "url": url,
            "title": "Chelsea appoint Enzo Maresca as head coach",
            "published_raw": published, "feed": "test"}


class DatasetCase(unittest.TestCase):
    def test_classify_five_categories(self):
        cases = {
            "Chelsea appoint Enzo Maresca as head coach": "APPOINTMENT",
            "Everton sack Sean Dyche after poor run": "DEPARTURE",
            "Arsenal sign Viktor Gyokeres in club record deal": "TRANSFER",
            "FA charge Rodrigo Bentancur over misconduct": "DISCIPLINE",
            "Liverpool announce new stadium sponsorship deal": "COMMERCIAL",
            "Match report: Chelsea 2-1 Arsenal": "",
        }
        for title, want in cases.items():
            self.assertEqual(RD.classify(title), want, title)

    def test_category_priority_discipline_before_departure(self):
        # 「被禁赛」既像处罚又像离任，处罚更具体，必须先判处罚
        self.assertEqual(RD.classify("Boss banned and fined over outburst"),
                         "DISCIPLINE")

    def test_parse_feed_rss(self):
        xml = (b"<rss><channel><item><title>A appoint B as coach</title>"
               b"<link>https://x.test/a</link>"
               b"<pubDate>Wed, 18 Nov 2026 09:30:00 GMT</pubDate></item>"
               b"<item><title>No link here</title></item></channel></rss>")
        items = RD.parse_feed(xml)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://x.test/a")
        self.assertIn("18 Nov 2026", items[0]["published"])

    def test_validate_pass(self):
        arts = []
        for c in RD.CATEGORIES:
            for i in range(6):
                arts.append({"article_id": f"{c[:2].lower()}-{i}",
                             "category": c, "url": f"https://x.test/{c}/{i}"})
        ok, rep = RD.validate({"articles": arts})
        self.assertTrue(ok, rep)
        self.assertEqual(rep["total"], 30)

    def test_validate_short_category(self):
        arts = [{"article_id": f"a-{i}", "category": "APPOINTMENT",
                 "url": f"https://x.test/{i}"} for i in range(30)]
        ok, rep = RD.validate({"articles": arts})
        self.assertFalse(ok)
        self.assertIn("DEPARTURE", rep["short_categories"])

    def test_validate_duplicate_url(self):
        arts = [{"article_id": "a-1", "category": "APPOINTMENT",
                 "url": "https://x.test/same"},
                {"article_id": "a-2", "category": "APPOINTMENT",
                 "url": "https://x.test/same"}]
        ok, rep = RD.validate({"articles": arts}, min_per_category=0, min_total=1)
        self.assertFalse(ok)
        self.assertTrue(any("url 重复" in p for p in rep["problems"]))


class EngineCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p13_")
        self.db = os.path.join(self.tmp, "replay.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_body_ok_and_time_kept_with_offset(self):
        f = FakeFetcher({"https://www.bbc.co.uk/a": make_html("T", PARAS)})
        st = RR.ReplayStore(self.db)
        rec = RR.replay_one(st, art("ap-01", "https://www.bbc.co.uk/a"),
                            fetcher=f, seen_at="2026-11-19T00:00:00Z")
        st.close()
        self.assertIn(rec["body_status"], (RR.BODY_OK, RR.BODY_PARTIAL))
        # 源站给 +00:00 写法，必须原样保留在 iso 里，而不是被抹成 Z
        self.assertTrue(rec["published_iso"].endswith("+00:00"))
        self.assertTrue(rec["published_utc"].endswith("Z"))
        self.assertEqual(rec["first_seen_at"], "2026-11-19T00:00:00Z")
        self.assertNotEqual(rec["first_seen_at"], rec["published_utc"])

    def test_fetch_failed_is_not_body_unavailable(self):
        f = FakeFetcher({"https://www.bbc.co.uk/b": Exception("boom")})
        st = RR.ReplayStore(self.db)
        rec = RR.replay_one(st, art("ap-02", "https://www.bbc.co.uk/b"),
                            fetcher=f)
        st.close()
        self.assertEqual(rec["body_status"], RR.FETCH_FAILED)
        self.assertIn("boom", rec["last_error"])

    def test_tiny_body_is_unavailable(self):
        f = FakeFetcher({"https://www.bbc.co.uk/c": TINY_HTML})
        st = RR.ReplayStore(self.db)
        rec = RR.replay_one(st, art("ap-03", "https://www.bbc.co.uk/c"),
                            fetcher=f)
        st.close()
        self.assertEqual(rec["body_status"], RR.BODY_UNAVAILABLE)

    def test_run_is_idempotent_on_second_pass(self):
        ds = {"articles": [art("ap-01", "https://www.bbc.co.uk/a"),
                           art("ap-02", "https://www.bbc.co.uk/b")]}
        f = FakeFetcher({"https://www.bbc.co.uk/a": make_html("T", PARAS),
                         "https://www.bbc.co.uk/b": make_html("T", PARAS)})
        s1 = RR.run(ds, self.db, fetcher=f, sleep=0)
        self.assertEqual(s1["ran"], 2)
        s2 = RR.run(ds, self.db, fetcher=f, sleep=0)
        self.assertEqual(s2["ran"], 0)
        self.assertEqual(s2["skipped_done"], 2)
        st = RR.ReplayStore(self.db)
        self.assertEqual(len(st.all()), 2)
        st.close()

    def test_force_reruns(self):
        ds = {"articles": [art("ap-01", "https://www.bbc.co.uk/a")]}
        f = FakeFetcher({"https://www.bbc.co.uk/a": make_html("T", PARAS)})
        RR.run(ds, self.db, fetcher=f, sleep=0)
        s2 = RR.run(ds, self.db, fetcher=f, sleep=0, force=True)
        self.assertEqual(s2["ran"], 1)
        st = RR.ReplayStore(self.db)
        self.assertEqual(len(st.all()), 1, "重跑不得产生第二行")
        self.assertEqual(st.all()[0]["attempts"], 2)
        st.close()

    def test_retry_caps_attempts(self):
        ds = {"articles": [art("ap-01", "https://www.bbc.co.uk/x")]}
        f = FakeFetcher({"https://www.bbc.co.uk/x": Exception("down")})
        s = RR.run(ds, self.db, fetcher=f, sleep=0, max_attempts=2)
        self.assertEqual(s["failed"], 1)
        self.assertEqual(len(f.calls), 2, "重试必须有上限，不得无限重试")

    def test_retry_recovers(self):
        ds = {"articles": [art("ap-01", "https://www.bbc.co.uk/y")]}
        html = make_html("T", PARAS)
        f = FakeFetcher({"https://www.bbc.co.uk/y":
                         lambda n: Exception("flaky") if n == 1 else html})
        s = RR.run(ds, self.db, fetcher=f, sleep=0, max_attempts=2)
        self.assertEqual(s["ran"], 1)
        self.assertIn(s["ok"] + s["partial"], (0, 1))
        st = RR.ReplayStore(self.db)
        self.assertIn(st.all()[0]["body_status"], (RR.BODY_OK, RR.BODY_PARTIAL))
        st.close()

    def test_snapshot_written(self):
        ds = {"articles": [art("ap-01", "https://www.bbc.co.uk/a")]}
        f = FakeFetcher({"https://www.bbc.co.uk/a": make_html("T", PARAS)})
        snap = os.path.join(self.tmp, "bodies")
        RR.run(ds, self.db, fetcher=f, sleep=0, snapshot_dir=snap)
        self.assertTrue(os.path.exists(os.path.join(snap, "ap-01.txt")))

    def test_metrics_dup_and_time(self):
        ds = {"articles": [art("ap-01", "https://www.bbc.co.uk/a"),
                           art("ap-02", "https://www.bbc.co.uk/b")]}
        f = FakeFetcher({"https://www.bbc.co.uk/a": make_html("T", PARAS),
                         "https://www.bbc.co.uk/b": make_html("T", PARAS)})
        RR.run(ds, self.db, fetcher=f, sleep=0)
        m = RM.collect(self.db)
        self.assertEqual(m["body"]["total"], 2)
        self.assertEqual(m["dup"]["duplicate_groups"], 1,
                         "两篇同正文必须被识别为重复")
        self.assertAlmostEqual(m["time"]["published_utc_rate"], 1.0)

    def test_entity_eval_against_gold(self):
        ds = {"articles": [art("ap-01", "https://www.bbc.co.uk/a")]}
        f = FakeFetcher({"https://www.bbc.co.uk/a": make_html("T", PARAS)})
        RR.run(ds, self.db, fetcher=f, sleep=0)
        gold = {"ap-01": {"clubs": ["Chelsea"], "persons": []}}
        m = RM.collect(self.db, gold)
        e = m["entity_eval"]
        self.assertEqual(e["gold_articles"], 1)
        self.assertGreaterEqual(e["recall"], 0.5, e)
        self.assertNotIn("Chelsea", [n for n, _ in e["top_misses"]])


class ChainCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p13c_")
        self.db = os.path.join(self.tmp, "replay.db")
        self.chain_db = os.path.join(self.tmp, "chain.db")
        html = make_html("Chelsea appoint Enzo Maresca as head coach", PARAS)
        ds = {"articles": [art("ap-01", "https://www.bbc.co.uk/a")]}
        RR.run(ds, self.db, fetcher=FakeFetcher(
            {"https://www.bbc.co.uk/a": html}), sleep=0)

    def tearDown(self):
        RC._disable_flags()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_chain_produces_claim_evidence_relationship(self):
        st = RC.run(self.db, out_db=self.chain_db, log=lambda *a: None)
        self.assertEqual(st["articles_processed"], 1)
        self.assertGreaterEqual(st["counts"]["claims"], 1)
        self.assertGreaterEqual(st["counts"]["evidence"], 1)
        self.assertGreaterEqual(st["counts"]["relationships"], 1,
                                json.dumps(st, ensure_ascii=False)[:600])

    def test_no_dangling_endpoints(self):
        st = RC.run(self.db, out_db=self.chain_db, log=lambda *a: None)
        self.assertEqual(st["relationships"]["dangling_endpoints"], [])

    def test_evidence_time_is_source_publication(self):
        st = RC.run(self.db, out_db=self.chain_db, log=lambda *a: None)
        et = st["evidence_time"]
        self.assertGreaterEqual(et["source_publication_time"], 1)
        self.assertEqual(et["observed_fallback"], 0,
                         "源站给了发布时间就不该走兜底")

    def test_candidate_isolated_from_formal(self):
        st = RC.run(self.db, out_db=self.chain_db, log=lambda *a: None)
        self.assertFalse(any(n.startswith("CANDIDATE")
                             for n in st["formal_entities"]))
        import intel_store as S
        import entities as E
        store = S.open_store(self.chain_db)
        try:
            names = [r["canonical_name"] for r in store.entities()]
            self.assertFalse(any(n.lower().startswith("candidate_")
                                 for n in names))
        finally:
            store.close()

    def test_flags_restored_after_run(self):
        RC.run(self.db, out_db=self.chain_db, log=lambda *a: None)
        for k in RC.FLAG_KEYS:
            self.assertNotIn(k, os.environ, f"{k} 必须在跑完后清除")


if __name__ == "__main__":
    unittest.main(verbosity=2)
