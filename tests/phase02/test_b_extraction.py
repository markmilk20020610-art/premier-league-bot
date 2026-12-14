"""B 线：正文抽取接入主链路的测试（FIO-PHASE-02 B5）。

## 这份测试要证明什么

任务书 B5 的原话是「必须证明真的调用了抽取器，不得手工填写抽取结果伪造
接入」。所以这里的断言分三层，一层比一层难糊弄：

  1. **调用凭据**：`body_pipeline.CALL_LEDGER` 记录 `extract_article` /
     `evaluate_extraction` 的实际调用次数，断言它等于被测条目数。只改
     配置项、只把 RSS 摘要塞进 `body` 字段，都过不了这一层。
  2. **来源可溯**：抽出来的正文句子必须能在 fixture 的 HTML 字节里原样
     找到，且**不等于** RSS 摘要。手写结果过不了这一层。
  3. **判定可复现**：同输入跑两次，状态、字符数、原因码完全一致。

## fixture 用的是真资产

用 PHASE-01 已冻结的 34 份 fixture（24 新闻 + 10 异常），每份都按 manifest
里的 sha256 校验，避免「测试跑的是被改过的假文件」。
"""

import hashlib
import unittest

import body_pipeline as bp
from _support import all_fixtures, fixtures_of, load_manifest

# 八类质量检查 → 期望命中的 fixture。任务书要求「覆盖 8 类」，
# 这里把「哪一份 fixture 证哪一类」写死，避免日后有人改判据把类别
# 悄悄变成 0 条命中却仍然绿。
EIGHT_CATEGORIES = {
    "UNSUPPORTED_FORMAT_PDF": "X10",
    "NON_ARTICLE_PAGE": "X01",
    "BODY_TOO_SHORT": "X06",
    "DUPLICATE_PARAGRAPHS": "X03",
    "MALFORMED_HTML": "X04",
    "TITLE_POLLUTED": "X05",
    "TITLE_BODY_MISMATCH": "X09",
    "MISSING_TITLE / EMPTY_BODY": "X07",
}


def run_all():
    """跑一遍全部 fixture，返回 {fixture_id: result}。

    每次调用前重置 ledger，避免用例之间的计数串味。
    """
    bp.reset_ledger()
    out = {}
    for fid, group, spec, raw in all_fixtures():
        out[fid] = bp.extract_one(spec["url"], raw,
                                  rss_title=spec.get("title") or "",
                                  mime=spec.get("mime") or "text/html")
    return out


class FixtureIntegrityTest(unittest.TestCase):
    def test_01_fixture数量不少于20份(self):
        items = all_fixtures()
        self.assertGreaterEqual(len(items), 20,
                                f"只有 {len(items)} 份 fixture，不满足 ≥20 的要求")

    def test_02_fixture哈希与manifest一致(self):
        """证「跑的是冻结的真文件」，不是被改过的手工样本。"""
        bad = []
        for fid, group, spec, raw in all_fixtures():
            got = hashlib.sha256(raw).hexdigest()
            if got != spec["sha256"]:
                bad.append(f"{fid}: {got[:12]} != {spec['sha256'][:12]}")
        self.assertEqual(bad, [], f"fixture 被改动: {bad}")

    def test_03_异常fixture的期望值都有对应实现(self):
        """manifest 的 expect 字段是 PHASE-01 定的契约，不能被悄悄丢掉。"""
        m = load_manifest()
        expects = {s["fixture_id"]: s.get("expect", "") for s in m["anomaly"]}
        self.assertEqual(len(expects), 10)
        # X01-X10 的期望值全部非空，说明这批 fixture 是有明确意图的
        self.assertEqual([k for k, v in expects.items() if not v], [])


class RealCallTest(unittest.TestCase):
    """第一层：调用凭据。"""

    def test_04_抽取器被真的调用了(self):
        items = all_fixtures()
        bp.reset_ledger()
        run_all()
        led = bp.ledger_snapshot()
        self.assertEqual(led["items"], len(items))
        self.assertEqual(led["extract_article"], len(items),
                         "extract_article 调用次数与条目数不符")
        self.assertEqual(led["evaluate_extraction"], len(items),
                         "evaluate_extraction 调用次数与条目数不符")

    def test_05_调用路径里列出了实际函数(self):
        res = run_all()
        ok = res["N01"]
        self.assertIn("acquisition.extract_article", ok["call_path"])
        self.assertIn("acquisition.evaluate_extraction", ok["call_path"])
        self.assertIn("title_body_check", ok["call_path"])

    def test_06_正文句子能在HTML字节里找到(self):
        """第二层：来源可溯。抽出的话必须真的来自输入字节。"""
        res = run_all()
        checked = 0
        for fid, group, spec, raw in all_fixtures():
            if group != "news":
                continue
            html = raw.decode("utf-8", "replace")
            paras = res[fid]["paragraphs"]
            self.assertTrue(paras, f"{fid} 没有段落")
            for para in paras[:2]:
                # 抽出来的段落去掉标签后应当能在原始 HTML 里找到同一串字
                probe = para.strip()[:40]
                self.assertIn(probe, html,
                              f"{fid} 的正文「{probe}」不在原始 HTML 里——疑似手工填写")
                checked += 1
        self.assertGreaterEqual(checked, 40, "校验的段落数太少，证明力不足")

    def test_07_正文不是RSS摘要的复制(self):
        """最容易伪造的一种「接入」：把 desc 直接当 body 写进去。

        `attach_bodies` 里 body 与 desc 是两个字段，前者必须来自 HTML。
        这里给每条 item 塞一个 desc，真跑一遍接入层，断言 body.text 与
        desc 不同、且 desc 原文仍留在 `original_feed` 里。
        """
        news = fixtures_of("news")
        self.assertGreaterEqual(len(news), 20)
        byte_of = {f[2]["url"]: f[3] for f in news}
        items = []
        for fid, group, spec, raw in news:
            items.append({
                "title": spec["title"],
                "desc": f"RSS摘要占位-{fid}",       # 与正文必然不同
                "link": spec["url"],
                "published": spec["published_at"],
                "source": spec["domain"],
            })
        items, rep = bp.attach_bodies(
            items, fetcher=lambda u: (byte_of[u], "text/html", "utf-8", 200),
            enabled=True)
        ok = 0
        for it in items:
            body = it["body"]
            if body["status"] != bp.STATUS_SUCCESS:
                continue
            self.assertNotEqual(body["text"], it["desc"],
                                f"{it['link']} 的正文等于 RSS 摘要")
            self.assertNotIn(it["desc"], body["text"],
                             f"{it['link']} 的正文里混进了 RSS 摘要")
            self.assertEqual(it["original_feed"]["desc"], it["desc"],
                             "抽取前的 desc 快照被改写了")
            ok += 1
        self.assertGreaterEqual(ok, 20, "真正比对成功的条目不足 20")

    def test_08_同输入两次结果一致(self):
        """判定可复现：状态/字符数/原因码三样都不能抖。"""
        a = run_all()
        b = run_all()
        for fid in a:
            self.assertEqual(a[fid]["status"], b[fid]["status"], fid)
            self.assertEqual(a[fid]["char_count"], b[fid]["char_count"], fid)
            self.assertEqual(a[fid]["reason_codes"], b[fid]["reason_codes"], fid)


class EightCategoriesTest(unittest.TestCase):
    """第三层：八类质量检查各自有真实命中样本。"""

    @classmethod
    def setUpClass(cls):
        cls.res = run_all()

    def _codes(self):
        out = {}
        for fid, r in self.res.items():
            for code in r["reason_codes"]:
                out.setdefault(code, []).append(fid)
        return out

    def test_09_八类原因码都有命中样本(self):
        codes = self._codes()
        missing = []
        for label, fid in EIGHT_CATEGORIES.items():
            key = label.split(" / ")[0]
            hits = codes.get(key, [])
            if not hits:
                missing.append(f"{key}（期望 {fid} 命中）")
        self.assertEqual(missing, [], f"以下原因码 0 命中: {missing}")

    def test_10_PDF被判不可抽取而不是当成正文(self):
        r = self.res["X10"]
        self.assertEqual(r["status"], bp.STATUS_FAILED)
        self.assertIn("UNSUPPORTED_FORMAT_PDF", r["reason_codes"])
        self.assertEqual(r["char_count"], 0)

    def test_11_导航页被判非文章页(self):
        for fid in ("X01", "X02", "X05"):
            self.assertIn("NON_ARTICLE_PAGE", self.res[fid]["reason_codes"], fid)
            self.assertEqual(self.res[fid]["status"], bp.STATUS_FAILED, fid)

    def test_12_过短正文降级但不丢内容(self):
        r = self.res["X06"]
        self.assertIn("BODY_TOO_SHORT", r["reason_codes"])
        self.assertEqual(r["status"], bp.STATUS_PARTIAL)
        self.assertGreater(r["char_count"], 0, "过短不等于空，内容应当保留")

    def test_13_重复段落被识别并降级(self):
        r = self.res["X03"]
        self.assertIn("DUPLICATE_PARAGRAPHS", r["reason_codes"])
        self.assertEqual(r["status"], bp.STATUS_PARTIAL)
        self.assertGreaterEqual(r["duplicate_paragraph_ratio"], 0.5)

    def test_14_畸形HTML被识别(self):
        r = self.res["X04"]
        self.assertIn("MALFORMED_HTML", r["reason_codes"])
        self.assertEqual(r["status"], bp.STATUS_FAILED)

    def test_15_畸形判据不误伤正常稿(self):
        """X04 那种「标签没闭合但尖括号配平」要抓；正常稿一个都不能抓。"""
        for fid, group, spec, raw in all_fixtures():
            if group != "news":
                continue
            self.assertNotIn("MALFORMED_HTML", self.res[fid]["reason_codes"],
                             f"{fid} 正常稿被误判畸形")

    def test_16_标题污染命中且区分缺失(self):
        self.assertIn("TITLE_POLLUTED", self.res["X05"]["reason_codes"])
        # 标题缺失是数据不全，不是污染：两者不能混成一个码
        self.assertIn("MISSING_TITLE", self.res["X07"]["reason_codes"])
        self.assertNotIn("TITLE_POLLUTED", self.res["X07"]["reason_codes"])

    def test_17_标题正文不匹配被抓到(self):
        r = self.res["X09"]
        self.assertEqual(r["title_body"]["verdict"], "MISMATCH")
        self.assertIn("TITLE_BODY_MISMATCH", r["reason_codes"])
        self.assertEqual(r["status"], bp.STATUS_PARTIAL,
                         "有正文但文不对题，应当是 PARTIAL 而不是 FAILED")

    def test_18_标题正文判据不误杀正常稿(self):
        """PHASE-01 复核过：正常稿的 token recall 可以低到 0.29，
        所以判据必须用「标题实体零命中」，不能只看重叠率。"""
        for fid, group, spec, raw in all_fixtures():
            if group != "news":
                continue
            v = self.res[fid]["title_body"]["verdict"]
            self.assertIn(v, ("MATCH", "NOT_APPLICABLE"),
                          f"{fid} 正常稿被判 {v}")


class NewsRegressionTest(unittest.TestCase):
    """24 份真实新闻稿的抽取值：任何一份退步都要能被看见。"""

    @classmethod
    def setUpClass(cls):
        cls.res = run_all()

    def test_19_新闻稿全部抽取成功(self):
        bad = [fid for fid, group, spec, raw in all_fixtures()
               if group == "news" and self.res[fid]["status"] != bp.STATUS_SUCCESS]
        self.assertEqual(bad, [], f"以下新闻稿抽取未成功: {bad}")

    def test_20_新闻稿字符数都过质量门(self):
        for fid, group, spec, raw in all_fixtures():
            if group != "news":
                continue
            r = self.res[fid]
            self.assertGreaterEqual(r["char_count"], 500, f"{fid} 字符数不足")
            self.assertGreaterEqual(r["paragraph_count"], 3, f"{fid} 段落数不足")
            self.assertTrue(r["gate_passed"], f"{fid} 没过 quality gate")


class AttachBodiesTest(unittest.TestCase):
    """接入层语义：开关、降级、批次上限、失败不崩。"""

    def _items(self, n=3):
        return [{"title": f"t{i}", "desc": f"d{i}",
                 "link": f"https://example.com/{i}", "published": "2026-11-16T06:40:00+00:00",
                 "source": "example.com"} for i in range(n)]

    def test_21_开关关闭时不发任何请求(self):
        calls = []

        def fetcher(url):
            calls.append(url)
            return b"<html></html>", "text/html", "utf-8", 200

        items, rep = bp.attach_bodies(self._items(), fetcher=fetcher, enabled=False)
        self.assertEqual(calls, [], "关闭状态下仍然发起了抓取")
        self.assertFalse(rep["enabled"])
        self.assertEqual(rep["skipped"], 3)
        for it in items:
            self.assertEqual(it["body"]["status"], bp.STATUS_SKIPPED)
            self.assertIn("FEATURE_DISABLED", it["body"]["reason_codes"])

    def test_22_没有注入fetcher就报错而不是偷偷出网(self):
        with self.assertRaises(ValueError):
            bp.attach_bodies(self._items(), fetcher=None, enabled=True)

    def test_23_抓取失败不中断批次且保留原始字段(self):
        good = fixtures_of("news")[0]
        calls = {"n": 0}

        def fetcher(url):
            calls["n"] += 1
            if calls["n"] == 2:
                raise ConnectionError("boom")
            return good[3], "text/html", "utf-8", 200

        items = self._items(3)
        items, rep = bp.attach_bodies(items, fetcher=fetcher, enabled=True)
        self.assertEqual(rep["attempted"], 3, "中间一条失败后批次被中断了")
        self.assertEqual(items[1]["body"]["status"], bp.STATUS_FAILED)
        self.assertEqual(items[1]["body"]["fallback"], "RSS_DESC")
        self.assertEqual(items[1]["body"]["reason_codes"], ["FETCH_ERROR"])
        # 原始 RSS 字段一个都不能丢
        self.assertEqual(items[1]["title"], "t1")
        self.assertEqual(items[1]["desc"], "d1")
        self.assertEqual(items[1]["link"], "https://example.com/1")
        # 其余两条照常成功
        self.assertEqual(items[0]["body"]["status"], bp.STATUS_SUCCESS)
        self.assertEqual(items[2]["body"]["status"], bp.STATUS_SUCCESS)

    def test_24_抽取失败时降级文本来自RSS(self):
        def fetcher(url):
            return b"<html><body><nav>menu</nav></body></html>", "text/html", "utf-8", 200

        items = self._items(1)
        items, rep = bp.attach_bodies(items, fetcher=fetcher, enabled=True)
        b = items[0]["body"]
        self.assertEqual(b["status"], bp.STATUS_FAILED)
        self.assertEqual(b["fallback"], "RSS_DESC")
        self.assertEqual(b["fallback_text"], "d0", "降级文本必须取自 RSS desc")
        self.assertEqual(items[0]["original_feed"]["desc"], "d0",
                         "原文快照应当保留抽取前的 RSS 字段")

    def test_25_批次上限之外的条目标记为跳过而不是静默丢弃(self):
        items = self._items(5)
        items, rep = bp.attach_bodies(items, fetcher=lambda u: (b"<html></html>",),
                                      enabled=True, max_items=2)
        self.assertEqual(rep["attempted"], 2)
        self.assertEqual(rep["skipped"], 3)
        for it in items[2:]:
            self.assertEqual(it["body"]["status"], bp.STATUS_SKIPPED)
            self.assertIn("BATCH_LIMIT", it["body"]["reason_codes"])

    def test_26_状态计数与逐条状态自洽(self):
        """报表的 success/partial/failed 必须等于逐条统计，不能各算各的。"""
        pool = fixtures_of("anomaly")
        idx = {"n": 0}

        def fetcher(url):
            spec = pool[idx["n"] % len(pool)]
            idx["n"] += 1
            return spec[3], spec[2].get("mime") or "text/html", "utf-8", 200

        items = [{"title": f"x{i}", "desc": "d", "link": f"https://e.com/{i}"}
                 for i in range(len(pool))]
        items, rep = bp.attach_bodies(items, fetcher=fetcher, enabled=True)
        manual = {"success": 0, "partial": 0, "failed": 0}
        for it in items:
            st = it["body"]["status"]
            manual[{"EXTRACTION_SUCCESS": "success",
                    "EXTRACTION_PARTIAL": "partial",
                    "EXTRACTION_FAILED": "failed"}[st]] += 1
        for k, v in manual.items():
            self.assertEqual(rep[k], v, f"{k} 计数不自洽")
        self.assertEqual(sum(manual.values()) + rep["skipped"], len(items))


if __name__ == "__main__":
    unittest.main(verbosity=2)
