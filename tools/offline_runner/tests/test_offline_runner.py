#!/usr/bin/env python3
"""FIO-DEV-RUN-01 运行器测试。

运行方式（必须设置 PYTHONDONTWRITEBYTECODE，避免在仓库里生成新 .pyc）：

    PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tools/offline_runner/tests -v

覆盖矩阵（对应任务书 §八 的十一项要求）：

    01 运行器入口 + 固定时间必填        → test_01_fixed_time_is_mandatory
    02 正常足球新闻处理                → test_02_normal_football
    03 非足球内容过滤                  → test_03_non_football_all_rejected
    04 混合体育内容处理                → test_04_mixed_sport
    05 缺失内容处理                    → test_05_missing_body
    06 重复条目处理                    → test_06_duplicates
    07 固定时间可复现                  → test_07_reproducible / test_08_fixed_time_drives_freshness
    08 输出格式                        → test_09_output_schema
    09 外部网络访问阻断                → test_10_network_guard_blocks_sockets
    10 Telegram 发送阻断               → test_11_telegram_guard
    11 既有文件未修改                  → test_12_existing_files_unchanged
    附 The Sun 观察                    → test_13_the_sun_observation
"""

import contextlib
import hashlib
import io
import json
import pathlib
import socket
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
PKG = HERE.parent                      # tools/offline_runner
REPO = PKG.parents[1]                  # 仓库根
FIXTURES = PKG / "fixtures"
RSS = FIXTURES / "rss"
AI = FIXTURES / "ai"

if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools.offline_runner import run as runner  # noqa: E402

FIXED_TIME = "2026-11-16T12:00:00+00:00"

# 开发开始前的既有文件聚合指纹（排除 .git / __pycache__ / 本任务新增目录）。
# 计算方式：对每个既有文件取 "相对路径:sha256"，按路径排序后用换行连接，再取 sha256。
# 只要任何一个既有文件被改动或删除，这个值就会变。
BASELINE_DIGEST = "1d5869b213b76c087ee184977a3aae88aa752695d2bd7fb2fd00f1d6710bd2b1"
BASELINE_FILE_COUNT = 264


def _fixture(name):
    return str(RSS / name)


def _ai(name):
    return str(AI / name)


def run_case(rss, ai, out_dir, fixed_time=FIXED_TIME, extra=None):
    """进程内调用运行器入口，返回 (exit_code, summary|None, stdout, stderr)。"""
    argv = []
    for item in rss:
        argv += ["--rss", item]
    argv += ["--ai", ai, "--out", str(out_dir)]
    if fixed_time is not None:
        argv += ["--fixed-time", fixed_time]
    if extra:
        argv += list(extra)

    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = runner.main(argv)

    summary_path = pathlib.Path(out_dir) / "run_summary.json"
    summary = None
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    return code, summary, out.getvalue(), err.getvalue()


def read_events(out_dir):
    path = pathlib.Path(out_dir) / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class OfflineRunnerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="fio_dev_run01_")
        self.tmp = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    # ---------- 01 入口与固定时间 ----------
    def test_01_fixed_time_is_mandatory(self):
        out = self.tmp / "no_fixed_time"
        code, summary, stdout, stderr = run_case(
            [_fixture("01_bbc_football_normal.xml")],
            _ai("analyze_news_ok.json"),
            out,
            fixed_time=None,
        )
        self.assertEqual(code, runner.EXIT_USAGE)
        self.assertIn("--fixed-time", stderr)
        self.assertFalse((out / "events.jsonl").exists(), "拒绝执行时不得产生任何输出文件")
        self.assertIsNone(summary)

    def test_01b_bad_fixed_time_rejected(self):
        out = self.tmp / "bad_time"
        code, _summary, _o, stderr = run_case(
            [_fixture("01_bbc_football_normal.xml")], _ai("analyze_news_ok.json"), out,
            fixed_time="2026-11-16T12:00:00",  # 无时区
        )
        self.assertEqual(code, runner.EXIT_USAGE)
        self.assertIn("时区", stderr)

    # ---------- 02 正常足球 ----------
    def test_02_normal_football(self):
        out = self.tmp / "normal"
        code, summary, _o, _e = run_case(
            [_fixture("01_bbc_football_normal.xml"), _fixture("03_skysports_news_mixed.xml")],
            _ai("analyze_news_ok.json"), out,
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(summary["status"], "PASS")
        self.assertEqual(summary["counts"]["parsed_items"], 8)
        self.assertEqual(summary["counts"]["after_domain_filter"], 6)
        self.assertEqual(summary["counts"]["candidates"], 6)
        self.assertEqual(summary["ai_result"]["finalize"]["code"], "")
        self.assertEqual(summary["ai_result"]["evidence_status"], "MULTIPLE_INDEPENDENT_SOURCES")
        self.assertGreaterEqual(summary["ai_result"]["evidence_sources_count"], 2)

        events = read_events(out)
        selected = [e for e in events if e["outcome"] == "SELECTED"]
        self.assertEqual(len(selected), 1)
        ev = selected[0]
        self.assertEqual(ev["sport_category"], "Football")
        self.assertIn("bbc_football", ev["source_ids"])
        self.assertIn("skysports_news", ev["source_ids"])
        self.assertEqual(ev["delivery_status"], "NOT_EXECUTED")
        self.assertTrue(ev["event_id"].startswith("ev_"))

    # ---------- 03 非足球 ----------
    def test_03_non_football_all_rejected(self):
        out = self.tmp / "nonfootball"
        code, summary, _o, _e = run_case(
            [_fixture("02_skysports_news_nonfootball.xml")], _ai("analyze_news_ok.json"), out,
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(summary["status"], "NO_CANDIDATES")
        self.assertEqual(summary["counts"]["after_domain_filter"], 0)
        self.assertEqual(summary["counts"]["candidates"], 0)
        self.assertEqual(len(summary["rejections"]), 4)
        self.assertTrue(all(r["stage"] == "DOMAIN_FILTER" for r in summary["rejections"]))
        self.assertTrue(all(r["code"] == "OUT_OF_SCOPE_SPORT" for r in summary["rejections"]))
        cats = {r["sport_category"] for r in summary["rejections"]}
        self.assertIn("Formula 1", cats)
        # 候选为 0 时不得调用模型
        self.assertFalse(summary["ai_result"]["attempted"])
        self.assertEqual(read_events(out), [])

    # ---------- 04 混合体育 ----------
    def test_04_mixed_sport(self):
        out = self.tmp / "mixed"
        code, summary, _o, _e = run_case(
            [_fixture("03_skysports_news_mixed.xml")], _ai("analyze_news_no_news.json"), out,
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(summary["counts"]["parsed_items"], 4)
        self.assertEqual(summary["counts"]["after_domain_filter"], 2)
        rejected = [r for r in summary["rejections"] if r["stage"] == "DOMAIN_FILTER"]
        self.assertEqual(len(rejected), 2)
        self.assertEqual({r["sport_category"] for r in rejected}, {"Formula 1", "Boxing"})
        # 两条足球留下，且来源仍是 mixed_sport 登记
        rss_row = summary["inputs"]["rss"][0]
        self.assertEqual(rss_row["source_scope"], "mixed_sport")
        self.assertTrue(rss_row["requires_item_check"])

    def test_04b_model_reporting_football_cannot_override_program(self):
        """模型把 F1 稿自报为 Football 并选为证据 → 程序仍按领域拒绝。"""
        out = self.tmp / "out_of_scope"
        code, summary, _o, _e = run_case(
            [_fixture("03_skysports_news_mixed.xml")], _ai("analyze_news_out_of_scope.json"), out,
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(summary["status"], "REJECTED")
        self.assertEqual(summary["ai_result"]["finalize"]["code"], "OUT_OF_SCOPE_SPORT")
        fin = [r for r in summary["rejections"] if r["stage"] == "FINALIZE"]
        self.assertEqual(len(fin), 1)
        # 模型自报了 sport=Football，但最终没有被采纳为 Football
        self.assertNotEqual(summary["ai_result"]["sport_category"], "Football")

    # ---------- 05 缺失内容 ----------
    def test_05_missing_body(self):
        out = self.tmp / "missing"
        code, summary, _o, _e = run_case(
            [_fixture("04_thefa_missing_body.xml")], _ai("analyze_news_no_news.json"), out,
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(summary["counts"]["parsed_items"], 4)
        # 无 pubDate 的那条必须在时效阶段被拒，理由是「时间未知」
        freshness = [r for r in summary["rejections"] if r["stage"] == "FRESHNESS"]
        self.assertEqual(len(freshness), 1)
        self.assertEqual(freshness[0]["code"], "UNKNOWN_TIME")
        self.assertEqual(summary["counts"]["candidates"], 3)
        # 缺标题的条目由解析器回退为「无标题」，不得抛异常
        titles = [e["title"] for e in read_events(out)]
        self.assertIn("无标题", titles)
        # 只有短摘要的条目照样能进事件
        self.assertIn("FA Cup third round draw confirmed", titles)
        self.assertEqual(summary["status"], "NO_NEWS")

    # ---------- 06 重复 ----------
    def test_06_duplicates(self):
        out = self.tmp / "dup"
        code, summary, _o, _e = run_case(
            [_fixture("01_bbc_football_normal.xml"), _fixture("05_dailymail_football_duplicate.xml")],
            _ai("analyze_news_ok.json"), out,
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(summary["counts"]["parsed_items"], 7)
        self.assertEqual(summary["counts"]["after_dedupe"], 5)
        dup_rejects = [r for r in summary["rejections"] if r["stage"] == "DEDUPE"]
        self.assertEqual(len(dup_rejects), 2)
        self.assertEqual({r["code"] for r in dup_rejects}, {"TITLE_DUPLICATE", "LINK_DUPLICATE"})
        # 短标题 "Transfer news" 不得被标题去重误杀
        titles = [e["title"] for e in read_events(out)]
        self.assertIn("Transfer news", titles)

    # ---------- 07 可复现 ----------
    def test_07_reproducible(self):
        rss = [_fixture("01_bbc_football_normal.xml"),
               _fixture("04_thefa_missing_body.xml"),
               _fixture("06_thesun_football.xml")]
        out1, out2 = self.tmp / "r1", self.tmp / "r2"
        c1, s1, _o1, _e1 = run_case(rss, _ai("analyze_news_ok.json"), out1)
        c2, s2, _o2, _e2 = run_case(rss, _ai("analyze_news_ok.json"), out2)
        self.assertEqual((c1, c2), (runner.EXIT_OK, runner.EXIT_OK))
        self.assertEqual((out1 / "events.jsonl").read_bytes(),
                         (out2 / "events.jsonl").read_bytes())
        self.assertEqual(s1, s2)
        # 事件 ID 必须逐条相同，不能因为「跑了两遍」而变化
        self.assertEqual([e["event_id"] for e in read_events(out1)],
                         [e["event_id"] for e in read_events(out2)])

    def test_08_fixed_time_drives_freshness(self):
        """固定时间必须是**生效的**参数，不是摆设。"""
        rss = [_fixture("01_bbc_football_normal.xml")]
        c1, s1, _o, _e = run_case(rss, _ai("analyze_news_ok.json"), self.tmp / "t12")
        c2, s2, _o2, _e2 = run_case(rss, _ai("analyze_news_ok.json"), self.tmp / "t18",
                                    fixed_time="2026-11-16T18:00:00+00:00")
        self.assertEqual(c1, runner.EXIT_OK)
        self.assertEqual(c2, runner.EXIT_OK)
        self.assertEqual(s1["fixed_time"], "2026-11-16T12:00:00+00:00")
        self.assertEqual(s2["fixed_time"], "2026-11-16T18:00:00+00:00")
        # 18:00 时最早那条已超出 8h 窗口 → 候选必然减少
        self.assertGreater(s1["counts"]["candidates"], s2["counts"]["candidates"])
        stale = [r for r in s2["rejections"] if r["code"] == "STALE"]
        self.assertGreaterEqual(len(stale), 1)

    # ---------- 08 输出格式 ----------
    def test_09_output_schema(self):
        out = self.tmp / "schema"
        _c, summary, _o, _e = run_case(
            [_fixture("01_bbc_football_normal.xml"), _fixture("03_skysports_news_mixed.xml")],
            _ai("analyze_news_ok.json"), out,
        )
        required = {
            "event_id", "source_ids", "raw_items", "title", "event_time",
            "sport_category", "evidence_status", "evidence_refs", "source_count",
            "outcome", "reason_code", "delivery_status",
        }
        events = read_events(out)
        self.assertTrue(events)
        for row in events:
            self.assertTrue(required.issubset(row.keys()), f"缺字段：{required - set(row)}")
            self.assertIsInstance(row["event_id"], str)
            self.assertIsInstance(row["source_ids"], list)
            self.assertIsInstance(row["raw_items"], list)
            self.assertIn("first_published_at", row["event_time"])
            self.assertEqual(row["delivery_status"], "NOT_EXECUTED")
            self.assertIn(row["outcome"], ("SELECTED", "NOT_SELECTED"))
            for ref in row["evidence_refs"]:
                self.assertTrue(ref["url"].startswith("http"))

        for key in ("task", "status", "fixed_time", "inputs", "stages", "counts",
                    "rejections", "ai_result", "outputs", "not_executed"):
            self.assertIn(key, summary)
        self.assertEqual(summary["outputs"]["events_jsonl"]["lines"], len(events))

        manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["modules"])
        self.assertEqual(manifest["network_guard"]["violations"], [])
        self.assertIn("bot", [m["name"] for m in manifest["modules"]])
        self.assertTrue(manifest["declared_no_bytecode"])
        not_exec = {d["stage"] for d in manifest["not_executed"]}
        self.assertEqual(not_exec, {"DELIVERY", "REVIEW_QUEUE", "STATE_WRITE", "BODY_EXTRACTION"})

    # ---------- 09 网络阻断 ----------
    def test_10_network_guard_blocks_sockets(self):
        original = socket.create_connection
        with runner.NetworkGuard() as guard:
            with self.assertRaises(runner.OfflineViolation):
                socket.create_connection(("example.com", 80), timeout=1)
            with self.assertRaises(runner.OfflineViolation):
                s = socket.socket()
                try:
                    s.connect(("1.1.1.1", 443))
                finally:
                    s.close()
        self.assertEqual(len(guard.violations), 2)
        # 退出后必须恢复，否则会影响同进程里的其他测试
        self.assertIs(socket.create_connection, original)

    def test_10b_runs_leave_zero_network_violations(self):
        out = self.tmp / "netzero"
        _c, summary, _o, _e = run_case(
            [_fixture("01_bbc_football_normal.xml")], _ai("analyze_news_ok.json"), out,
        )
        manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["network_guard"]["violations"], [])
        # AI 只调用了一次，且走的是 FIXTURE 传输层
        self.assertEqual(len(summary["ai_result"]["transport_calls"]), 1)
        self.assertEqual(summary["ai_result"]["transport_calls"][0]["transport"], "FIXTURE")

    # ---------- 10 Telegram 阻断 ----------
    def test_11_telegram_guard(self):
        out = self.tmp / "tg"
        _c, summary, _o, _e = run_case(
            [_fixture("01_bbc_football_normal.xml")], _ai("analyze_news_ok.json"), out,
        )
        self.assertEqual(summary["guard"]["telegram_attempts"], 0)
        self.assertIn("send_telegram_ex", summary["guard"]["delivery_functions_replaced"])
        # 桩已经装好：即使有人误调，也必须立刻抛异常而不是出网
        import bot
        with self.assertRaises(runner.OfflineViolation):
            bot.send_telegram_ex("should never be sent")

    # ---------- 11 既有文件未修改 ----------
    def test_12_existing_files_unchanged(self):
        rows = []
        for p in sorted(REPO.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(REPO).as_posix()
            if rel.startswith(".git/"):
                continue
            if rel.startswith("tools/offline_runner/"):
                continue
            if "__pycache__" in rel:
                continue
            rows.append(f"{rel}:{hashlib.sha256(p.read_bytes()).hexdigest()}")
        self.assertEqual(len(rows), BASELINE_FILE_COUNT,
                         "既有文件数量发生变化（新增或删除）")
        digest = hashlib.sha256("\n".join(rows).encode()).hexdigest()
        self.assertEqual(digest, BASELINE_DIGEST,
                         "既有文件内容发生变化——本任务不允许修改任何既有文件")

    # ---------- 附：The Sun 观察 ----------
    def test_13_the_sun_observation(self):
        """§九：只观察，不判定「污染事故」。"""
        out = self.tmp / "sun"
        _c, summary, _o, _e = run_case(
            [_fixture("06_thesun_football.xml")], _ai("analyze_news_no_news.json"), out,
        )

        # ① 来源登记类型
        row = summary["inputs"]["rss"][0]
        self.assertEqual(row["source_id"], "thesun_football")
        self.assertEqual(row["source_scope"], "football_only")
        self.assertFalse(row["requires_item_check"])

        # ② 采集阶段是否逐条过滤：没有。3 条全部进入下一步
        self.assertEqual(row["items_parsed"], 3)
        self.assertEqual(summary["counts"]["after_domain_filter"], 3,
                         "football_only 的源在采集层不做逐条分类，F1 稿不会被拦")

        # ③ 后续领域检查是否执行：事件层面被独立判为 Formula 1
        events = read_events(out)
        f1 = [e for e in events if "Verstappen" in e["title"]]
        self.assertEqual(len(f1), 1)
        self.assertEqual(f1[0]["sport_category"], "Formula 1")
        self.assertEqual(f1[0]["source_ids"], ["thesun_football"])

        # ④ 最终事件是否进入输出：进入了结构化结果，但未被选中投递
        self.assertEqual(f1[0]["outcome"], "NOT_SELECTED")
        self.assertEqual(f1[0]["delivery_status"], "NOT_EXECUTED")

        # 补：若模型真的选中它，最终闸门会拦——见 test_04b
        self.assertTrue(any(e["sport_category"] == "Football" for e in events))


if __name__ == "__main__":
    unittest.main(verbosity=2)
