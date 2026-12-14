"""C 线：领域过滤、去重、时效的「拒绝原因可观测」测试（FIO-PHASE-02 C5）。

## 这份测试防的是什么

C 线要解决的不是「过滤准不准」，而是「被过滤掉的东西有没有留下原因」。
在改动之前，三种消失方式在日志上完全一样：

  · 判成非足球 → `continue`，无记录；
  · 标题去重命中 → `continue`，无记录；
  · 超过时效窗口 → 既不进 kept 也不进 unknown，无记录。

三者都表现为「候选池少了几条」。于是「本批 11 条进 8 条出」永远只能靠猜，
而「F1 稿混进来又被悄悄丢掉」与「F1 稿被正确拒绝」看起来一模一样。

## 五个类别必须能分开

  · `BUSINESS_ACCEPT`   业务接受（该留）
  · `BUSINESS_REJECT`   业务拒绝（按规则不该留，是**正确行为**）
  · `OBSERVED_ONLY`     只是标注（留了，但记一笔供审计）
  · `TECHNICAL`         技术异常（抓取/解析失败，不是业务判断）
  · `NOT_RUN`           未执行（功能关着，不是「通过」）

把 `NOT_RUN` 或 `OBSERVED_ONLY` 混进「通过」统计，是最常见的指标虚高方式。
"""

import datetime
import unittest

import bot
import feed_registry as feeds
import intake_trace as it
import sport_scope as sport

SUN_URL = "https://www.thesun.co.uk/sport/football/feed/"
SKY_URL = "https://www.skysports.com/rss/12040"
BBC_URL = "https://feeds.bbci.co.uk/sport/football/rss.xml"


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def item(title, link, desc="", published=None):
    return {"title": title, "link": link, "desc": desc,
            "published": published if published is not None
            else (now_utc() - datetime.timedelta(hours=1)).isoformat()}


# ---- The Sun 回归集：2 条足球 + 1 条 F1 ----
# 这是 FIO-DEV-RUN-02 观测到的实际形态：足球频道 feed 里混进了一篇 F1 稿。
# 三条都用 The Sun 的真实频道路径，标题保持真实写法。
SUN_ITEMS = [
    item("Arsenal eye January move for Sporting striker as Arteta plots refresh",
         "https://www.thesun.co.uk/sport/football/1234/arsenal-transfer-news/"),
    item("Chelsea sack head coach after dismal run of Premier League results",
         "https://www.thesun.co.uk/sport/football/5678/chelsea-sack-manager/"),
    item("Max Verstappen hit with grid penalty after Mexico City Grand Prix collision",
         "https://www.thesun.co.uk/sport/f1/9012/verstappen-grid-penalty/"),
]


class SunRegressionTest(unittest.TestCase):
    """F1 必须在**领域过滤阶段**被明确拒绝，不能拖到后面变成 NOT_SELECTED。"""

    def setUp(self):
        self.trace = it.IntakeTrace(now="2026-11-16T18:40:00+00:00")
        self.kept = bot._filter_items_by_sport(
            [dict(x) for x in SUN_ITEMS], SUN_URL, trace=self.trace)

    def test_01_两条足球被保留(self):
        self.assertEqual(len(self.kept), 2)
        titles = " ".join(k["title"] for k in self.kept)
        self.assertIn("Arsenal", titles)
        self.assertIn("Chelsea", titles)

    def test_02_F1在领域过滤阶段被拒绝(self):
        rows = [r for r in self.trace.by_stage("SPORT_FILTER")
                if "Verstappen" in r["title"]]
        self.assertEqual(len(rows), 1, "F1 条目在领域过滤阶段没有留下记录")
        r = rows[0]
        self.assertEqual(r["decision"], "REJECT")
        self.assertEqual(r["reason_code"], "NON_FOOTBALL_REJECTED")
        self.assertEqual(r["category"], it.BUSINESS_REJECT)
        self.assertIn(r["details"]["category"], ("Formula 1", "OtherSport"))

    def test_03_F1没有变成NOT_SELECTED或未执行(self):
        """最坏的情况是「没记原因」：那样它看起来像没跑过，而不是被拒绝。"""
        all_rows = [r for r in self.trace.rows if "Verstappen" in r["title"]]
        self.assertTrue(all_rows, "F1 条目一条记录都没有")
        for r in all_rows:
            self.assertNotEqual(r["category"], it.NOT_RUN)
            self.assertNotEqual(r["reason_code"], "NOT_SELECTED")
            self.assertEqual(r["stage"], "SPORT_FILTER")

    def test_04_三条候选一条不少地进了漏斗(self):
        f = self.trace.funnel()
        self.assertEqual(f["candidates"], 3)
        self.assertEqual(f["survived"], 2)
        self.assertEqual(len(f["dropped"]), 1)
        self.assertTrue(f["conservation_ok"])

    def test_05_留痕字段齐全(self):
        need = ("item_id", "title", "url", "stage", "decision",
                "reason_code", "category", "observed_at", "details")
        for r in self.trace.rows:
            for k in need:
                self.assertIn(k, r)
                self.assertIsNotNone(r[k], f"{k} 为 None")
        self.assertEqual(self.trace.rows[0]["observed_at"], "2026-11-16T18:40:00+00:00")


class RegistryTest(unittest.TestCase):
    def test_06_太阳报要求逐条检查(self):
        self.assertTrue(feeds.requires_item_check(SUN_URL))

    def test_07_纯足球源不逐条分类(self):
        self.assertFalse(feeds.requires_item_check(BBC_URL))

    def test_08_综合体育源要求逐条检查(self):
        self.assertTrue(feeds.requires_item_check(SKY_URL))

    def test_09_登记表自检通过(self):
        self.assertEqual(feeds.validate_registry(), [])

    def test_10_未登记源整源丢弃且留痕(self):
        tr = it.IntakeTrace()
        kept = bot._filter_items_by_sport(
            [dict(SUN_ITEMS[0])], "https://not-registered.example.com/rss",
            trace=tr)
        self.assertEqual(kept, [])
        self.assertEqual(tr.rows[0]["reason_code"], "UNREGISTERED_FEED")
        self.assertEqual(tr.rows[0]["category"], it.BUSINESS_REJECT)


class FootballOnlyDirectionTest(unittest.TestCase):
    """单向规则：只有**明确**判出别的项目才拒绝，UNKNOWN 放行。

    反向规则（「必须是足球才留」）在 C1 实测里把 MIXED_SPORT 源的 9 条
    误杀 2 条，那 2 条是合法足球稿——只是标题里没有足球关键词。
    """

    def test_11_未检出的条目放行但标注(self):
        tr = it.IntakeTrace()
        x = item("Club statement expected later today",
                 "https://www.thesun.co.uk/sport/999/statement/")
        kept = bot._filter_items_by_sport([x], SUN_URL, trace=tr)
        self.assertEqual(len(kept), 1, "没有足球关键词不等于不是足球")
        self.assertEqual(tr.rows[0]["decision"], "KEEP")
        self.assertEqual(tr.rows[0]["reason_code"], "SPORT_UNKNOWN_IN_FOOTBALL_FEED")
        self.assertEqual(tr.rows[0]["category"], it.OBSERVED_ONLY)

    def test_11b_带足球频道路径时按路径判定(self):
        """URL 落在 /sport/football/ 下时，路径优先于文本得分——
        否则「标题没关键词」会把整条频道的内容都判成 UNKNOWN。"""
        tr = it.IntakeTrace()
        x = item("Club statement expected later today",
                 "https://www.thesun.co.uk/sport/football/999/statement/")
        bot._filter_items_by_sport([x], SUN_URL, trace=tr)
        self.assertEqual(tr.rows[0]["reason_code"], "FOOTBALL_ITEM_PASS")
        self.assertEqual(tr.rows[0]["category"], it.BUSINESS_ACCEPT)

    def test_12_综合体育源按普通规则逐条判(self):
        tr = it.IntakeTrace()
        items = [item("Chelsea sack head coach after poor run",
                      "https://www.skysports.com/football/news/1/x"),
                 item("Verstappen takes pole for Mexico City Grand Prix",
                      "https://www.skysports.com/f1/news/2/y")]
        kept = bot._filter_items_by_sport(items, SKY_URL, trace=tr)
        self.assertEqual(len(kept), 1)
        self.assertIn("Chelsea", kept[0]["title"])
        codes = [r["reason_code"] for r in tr.rows]
        self.assertIn("MIXED_SPORT_ITEM_FOOTBALL", codes)
        self.assertIn("MIXED_SPORT_ITEM_OTHER", codes)

    def test_13_登记为纯足球源时不逐条分类(self):
        tr = it.IntakeTrace()
        items = [item("Arsenal agree deal for forward",
                      "https://feeds.bbci.co.uk/sport/football/x")]
        kept = bot._filter_items_by_sport(items, BBC_URL, trace=tr)
        self.assertEqual(len(kept), 1)
        self.assertEqual(tr.rows[0]["reason_code"], "FOOTBALL_ONLY_SCOPE_TRUSTED")
        self.assertEqual(tr.rows[0]["category"], it.OBSERVED_ONLY)


class DedupeTraceTest(unittest.TestCase):
    def test_14_同域重复标题被拒并留痕(self):
        tr = it.IntakeTrace()
        a = item("Chelsea sack head coach after poor run",
                 "https://www.thesun.co.uk/sport/football/1/a/")
        b = item("Chelsea sack head coach after poor run",
                 "https://www.thesun.co.uk/sport/football/2/b/")
        out = bot._dedupe_items([a, b], trace=tr)
        self.assertEqual(len(out), 1)
        codes = [r["reason_code"] for r in tr.by_stage("DEDUPE")]
        self.assertIn("TITLE_DUPLICATE", codes)
        self.assertEqual(tr.by_stage("DEDUPE")[-1]["category"], it.BUSINESS_REJECT)

    def test_15_跨源同题保留而不是静默丢弃(self):
        """这是 C 线修的真实缺陷：原实现全局按标题去重，BBC 与 Reuters
        跑同一句通稿标题时后到的被丢弃，而那正是第二个独立来源。"""
        tr = it.IntakeTrace()
        a = item("Arsenal agree deal in principle for Sporting forward",
                 "https://www.bbc.co.uk/sport/football/articles/x")
        b = item("Arsenal agree deal in principle for Sporting forward",
                 "https://www.reuters.com/sports/soccer/y")
        out = bot._dedupe_items([a, b], trace=tr)
        self.assertEqual(len(out), 2, "跨源同题被当成重复丢掉了")
        codes = [r["reason_code"] for r in tr.by_stage("DEDUPE")]
        self.assertIn("CROSS_SOURCE_SAME_TITLE", codes)
        obs = [r for r in tr.rows if r["reason_code"] == "CROSS_SOURCE_SAME_TITLE"][0]
        self.assertEqual(obs["category"], it.OBSERVED_ONLY)

    def test_16_同一URL全局去重(self):
        """同一条链接出现在两个源里，无论标题改成什么都是同一篇文章。"""
        tr = it.IntakeTrace()
        a = item("Arsenal agree deal for forward", "https://www.bbc.co.uk/x#top")
        b = item("Arsenal close in on signing", "https://www.bbc.co.uk/x")
        out = bot._dedupe_items([a, b], trace=tr)
        self.assertEqual(len(out), 1)
        self.assertEqual(tr.by_stage("DEDUPE")[-1]["reason_code"], "URL_DUPLICATE")

    def test_17_短标题不参与标题去重(self):
        """「Live blog」这种标题去重会误杀，长度不足时只看 URL。"""
        tr = it.IntakeTrace()
        a = item("Live blog", "https://www.bbc.co.uk/1")
        b = item("Live blog", "https://www.bbc.co.uk/2")
        out = bot._dedupe_items([a, b], trace=tr)
        self.assertEqual(len(out), 2)


class FreshnessTraceTest(unittest.TestCase):
    def _run(self, hours, require_published=True):
        tr = it.IntakeTrace()
        items = [
            item("Fresh story", "https://e.com/1",
                 published=(now_utc() - datetime.timedelta(hours=2)).isoformat()),
            item("Stale story", "https://e.com/2",
                 published=(now_utc() - datetime.timedelta(hours=30)).isoformat()),
            item("No date story", "https://e.com/3", published=""),
            item("Future story", "https://e.com/4",
                 published=(now_utc() + datetime.timedelta(hours=5)).isoformat()),
        ]
        kept, unknown = bot._filter_by_freshness(
            items, hours, require_published=require_published, trace=tr)
        return tr, kept, unknown

    def test_18_超龄条目以前静默现在留痕(self):
        tr, kept, _ = self._run(8)
        self.assertEqual(len(kept), 1)
        codes = {r["reason_code"] for r in tr.by_stage("FRESHNESS")}
        self.assertIn("STALE_DROPPED", codes, "超龄丢弃仍然没有留痕")
        row = [r for r in tr.rows if r["reason_code"] == "STALE_DROPPED"][0]
        self.assertEqual(row["category"], it.BUSINESS_REJECT)
        self.assertGreater(row["details"]["age_hours"], 8)

    def test_19_无时间戳不被当成突发(self):
        tr, kept, unknown = self._run(8)
        self.assertEqual(unknown, 2)
        codes = {r["reason_code"] for r in tr.by_stage("FRESHNESS")}
        self.assertIn("UNKNOWN_TIME", codes)
        self.assertIn("FUTURE_TIME", codes)
        self.assertNotIn("No date story", [k["title"] for k in kept])

    def test_20_窗口内条目记录实际时长(self):
        tr, _, _ = self._run(8)
        row = [r for r in tr.rows if r["reason_code"] == "WITHIN_WINDOW"][0]
        self.assertLess(row["details"]["age_hours"], 8)
        self.assertEqual(row["details"]["hours_window"], 8)
        self.assertEqual(row["category"], it.BUSINESS_ACCEPT)

    def test_21_允许无时间时记为观察而不是拒绝(self):
        tr, kept, unknown = self._run(8, require_published=False)
        self.assertIn("No date story", [k["title"] for k in kept])
        row = [r for r in tr.rows if r["reason_code"] == "SKEW_TOLERATED"]
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0]["category"], it.BUSINESS_ACCEPT)


class TraceContractTest(unittest.TestCase):
    def test_22_未登记原因码直接报错(self):
        """统计口径不能静默漂移：新原因码必须先登记类别。"""
        tr = it.IntakeTrace()
        with self.assertRaises(ValueError):
            tr.record(item("t", "https://e.com/x"), "DEDUPE", "REJECT",
                      "SOME_NEW_CODE_NOBODY_REGISTERED")

    def test_23_未登记阶段直接报错(self):
        tr = it.IntakeTrace()
        with self.assertRaises(ValueError):
            tr.record(item("t", "https://e.com/x"), "RANDOM_STAGE", "KEEP",
                      "UNIQUE")

    def test_24_五个类别互斥且都可达(self):
        tr = it.IntakeTrace()
        tr.record(item("a", "https://e.com/a"), "DEDUPE", "KEEP", "UNIQUE")
        tr.record(item("b", "https://e.com/b"), "FRESHNESS", "REJECT",
                  "STALE_DROPPED")
        tr.record(item("c", "https://e.com/c"), "DEDUPE", "KEEP",
                  "CROSS_SOURCE_SAME_TITLE")
        tr.record(item("d", "https://e.com/d"), "BODY_EXTRACTION", "REJECT",
                  "BODY_FAILED")
        tr.record(item("e", "https://e.com/e"), "BODY_EXTRACTION", "SKIP",
                  "BODY_DISABLED")
        got = {r["category"] for r in tr.rows}
        self.assertEqual(got, set(it.CATEGORIES))

    def test_25_未执行不计入通过(self):
        """BODY_DISABLED 是「功能没开」，把它算成「抽取成功」会让
        「正文接入率」这个指标变成假的。"""
        tr = it.IntakeTrace()
        tr.record(item("a", "https://e.com/a"), "BODY_EXTRACTION", "SKIP",
                  "BODY_DISABLED")
        c = tr.stage_counts()["BODY_EXTRACTION"]
        self.assertEqual(c["not_run"], 1)
        self.assertEqual(c["accept"], 0)

    def test_26_同一stage重复记录取最后一条(self):
        """宽窗口重跑会把 FRESHNESS 记两次，漏斗不能因此多算一条。"""
        tr = it.IntakeTrace()
        x = item("a", "https://e.com/a")
        tr.record(x, "FRESHNESS", "KEEP", "WITHIN_WINDOW")
        tr.record(x, "FRESHNESS", "REJECT", "STALE_DROPPED")
        f = tr.funnel()
        self.assertEqual(f["candidates"], 1)
        self.assertEqual(f["survived"], 0)
        self.assertTrue(f["conservation_ok"])

    def test_27_item_id以URL为准且跨阶段一致(self):
        a = item("标题甲", "https://e.com/same")
        b = item("标题乙", "https://E.COM/SAME")
        self.assertEqual(it.item_id(a), it.item_id(b))

    def test_28_导出的字典可序列化(self):
        import json
        tr = it.IntakeTrace()
        tr.record(item("a", "https://e.com/a"), "DEDUPE", "KEEP", "UNIQUE")
        json.dumps(tr.to_dict(), ensure_ascii=False)


class SportVerdictTest(unittest.TestCase):
    """领域判定本身的边界：分类要能分开，不能靠「不是足球就是别的」。"""

    def test_29_足球与F1分得开(self):
        f = sport.classify_sport("Arsenal agree deal for forward",
                                 url="https://www.bbc.co.uk/sport/football/x",
                                 domain="bbc.co.uk")
        r = sport.classify_sport(
            "Verstappen takes pole for Mexico City Grand Prix",
            url="https://www.skysports.com/f1/news/y", domain="skysports.com")
        self.assertEqual(f.category, sport.FOOTBALL)
        self.assertTrue(f.allowed)
        self.assertFalse(r.allowed)

    def test_30_路径说是足球但内容说是F1时判冲突并拒绝(self):
        v = sport.classify_sport(
            "Max Verstappen hit with grid penalty after Mexico City Grand Prix",
            url="https://www.thesun.co.uk/sport/football/9012/verstappen/",
            domain="thesun.co.uk")
        self.assertEqual(v.category, sport.CONFLICT)
        self.assertFalse(v.allowed, "冲突必须以拒绝收场，不能默认放行")

    def test_31_非足球永远不进ALLOWED(self):
        self.assertEqual(sport.ALLOWED_CATEGORIES, frozenset({sport.FOOTBALL}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
