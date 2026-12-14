"""T2 · B1-4：输出存储与原始快照测试（含 D-10 降级）。

**为什么测试落在这个文件名**
----------------------------
§6.2 第 8 行把 ``output_store.py`` 的测试指定为 ``test_report.py``、
``test_degradation.py``。其中 ``test_report.py`` 是 §6.2 第 17 行
``report.py``（T6）的测试，本批（B1-4）不建 ``report.py``，因此也不建它
——否则会提前占用 T6 的文件名。故本批测试全部落在 ``test_degradation.py``，
这也是 §7.5 D-10「输出目录不可写」的归属文件。

本文件当前包含：

* B1-4 输出存储的 18 项要求（目录、快照、原子写、路径安全、隔离…）；
* §7.5 **D-10**：输出目录不可写 → 明确报错，不静默丢弃。

D-1–D-9、D-11、D-12 属 T2–T6 其他批次（claim / 抓取 / 报告），本批不实现，
不写空壳用例。

所有写盘测试**只用临时目录**，不碰 ``tools/topic_verifier/output/``。
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.topic_verifier import output_store as os_mod
from tools.topic_verifier.acquisition import FetchOutcome
from tools.topic_verifier.models import FetchStatus, Record, stable_id
from tools.topic_verifier.output_store import (
    DEFAULT_OUTPUT_ROOT,
    OutputStore,
    OutputStoreError,
    OutputWriteError,
    UnsafePathError,
    make_slug,
    normalize_as_of,
)

REPO_ROOT = Path(__file__).resolve().parents[2]

HTML_BODY = (
    "<!doctype html><html><head><title>Report</title></head><body>"
    "<p>Tottenham &amp; Leeds — 报道正文。</p>"
    "<p>Second paragraph with UTF-8: 中文与 emoji ⚽.</p>"
    "</body></html>"
).encode("utf-8")

AS_OF = "2026-11-10"
SLUG = "topic-one"


def _record(
    record_id: str | None = None,
    *,
    status: str = "ok",
    raw_text: str = "body text",
    url: str = "https://www.bbc.com/sport/football/articles/c1",
    publisher_id: str = "bbc.co.uk",
    title: str = "Headline",
) -> Record:
    return Record(
        record_id=record_id or stable_id("rc", url),
        url=url,
        canonical_url=url,
        publisher_id=publisher_id,
        fetch_status=status,
        title=title,
        raw_text=raw_text,
        content_type="text/html",
        published="2026-11-09T21:54:17+00:00",
        fetched_at="2026-11-10T00:00:00+00:00",
    )


def _outcome(
    body: bytes = HTML_BODY,
    *,
    url: str = "https://www.bbc.com/sport/football/articles/c1",
    final_url: str = "",
    mime: str = "text/html",
    detected_format: str = "html",
    status: FetchStatus = FetchStatus.OK,
) -> FetchOutcome:
    return FetchOutcome(
        url=url,
        final_url=final_url,
        status=status,
        http_status=200,
        content_type=f"{mime}; charset=utf-8",
        mime=mime,
        charset="utf-8",
        body=body,
        body_sha256=hashlib.sha256(body).hexdigest(),
        content_length=len(body),
        detected_format=detected_format,
        fetched_at="2026-11-10T00:00:00+00:00",
    )


class _TempStoreCase(unittest.TestCase):
    """所有写盘用例的基类：每个用例一个独立临时目录。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.store = OutputStore(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()


# ---------------------------------------------------------------------------
# 1–2 目录创建
# ---------------------------------------------------------------------------


class TestRunDirectory(_TempStoreCase):
    def test_1_run_dir_created_with_layout(self):
        directory = self.store.ensure_run_dir(AS_OF, SLUG)
        self.assertTrue(directory.is_dir())
        self.assertTrue((directory / "raw").is_dir())
        self.assertTrue((directory / "processed").is_dir())
        self.assertTrue((directory / "meta.json").is_file())
        self.assertEqual(directory, self.root / AS_OF / SLUG)

    def test_2_missing_directories_are_created_recursively(self):
        nested = self.root / "deep" / "deeper" / "deepest"
        store = OutputStore(nested)
        directory = store.ensure_run_dir(AS_OF, SLUG)
        self.assertTrue(directory.is_dir())

    def test_meta_json_content(self):
        self.store.ensure_run_dir(AS_OF, SLUG)
        meta = json.loads((self.root / AS_OF / SLUG / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["as_of"], AS_OF)
        self.assertEqual(meta["slug"], SLUG)
        self.assertEqual(meta["schema_version"], os_mod.SCHEMA_VERSION)
        self.assertEqual(meta["store_version"], os_mod.STORE_VERSION)
        self.assertIn("created_at", meta)

    def test_meta_json_not_overwritten_on_repeat(self):
        self.store.ensure_run_dir(AS_OF, SLUG)
        path = self.root / AS_OF / SLUG / "meta.json"
        first = path.read_text(encoding="utf-8")
        self.store.ensure_run_dir(AS_OF, SLUG)
        self.assertEqual(path.read_text(encoding="utf-8"), first)

    def test_run_dir_does_not_create_anything(self):
        self.store.run_dir(AS_OF, SLUG)
        self.assertFalse((self.root / AS_OF).exists())


# ---------------------------------------------------------------------------
# 3–4 原始快照
# ---------------------------------------------------------------------------


class TestRawSnapshot(_TempStoreCase):
    def test_3_snapshot_written_under_raw(self):
        rid = stable_id("rc", "https://www.bbc.com/a")
        snap = self.store.save_raw(AS_OF, SLUG, record_id=rid, data=HTML_BODY, url="https://www.bbc.com/a")
        self.assertTrue(snap.path.is_file())
        self.assertEqual(snap.path.parent.name, "raw")
        self.assertTrue(snap.path.name.startswith(rid + "__"))
        self.assertTrue(snap.path.name.endswith(".html"))

    def test_4_html_saved_byte_for_byte(self):
        rid = stable_id("rc", "https://www.bbc.com/b")
        snap = self.store.save_raw(AS_OF, SLUG, record_id=rid, data=HTML_BODY)
        on_disk = snap.path.read_bytes()
        self.assertEqual(on_disk, HTML_BODY)
        self.assertEqual(len(on_disk), len(HTML_BODY))
        self.assertEqual(hashlib.sha256(on_disk).hexdigest(), snap.sha256)
        # 内容不得被改写：实体、中文、emoji 原样保留
        self.assertIn("&amp;".encode(), on_disk)
        self.assertIn("报道正文".encode(), on_disk)
        self.assertIn("⚽".encode(), on_disk)

    def test_4_binary_snapshot_is_not_decoded(self):
        rid = stable_id("rc", "https://example.com/x.pdf")
        binary = bytes(range(256)) * 4
        snap = self.store.save_raw(
            AS_OF, SLUG, record_id=rid, data=binary, suffix="pdf", detected_format="pdf"
        )
        self.assertEqual(snap.path.read_bytes(), binary)
        self.assertTrue(snap.path.name.endswith(".pdf"))

    def test_snapshot_metadata_keeps_urls_and_publisher(self):
        rid = stable_id("rc", "https://www.bbc.com/c")
        self.store.save_raw(
            AS_OF,
            SLUG,
            record_id=rid,
            data=HTML_BODY,
            url="https://www.bbc.com/c",
            final_url="https://www.thefa.com/c",
            publisher_id="thefa.com",
            content_type="text/html",
            detected_format="html",
        )
        meta = self.store.load_raw_meta(AS_OF, SLUG, rid)
        self.assertEqual(len(meta), 1)
        self.assertEqual(meta[0]["url"], "https://www.bbc.com/c")
        self.assertEqual(meta[0]["final_url"], "https://www.thefa.com/c")
        self.assertEqual(meta[0]["publisher_id"], "thefa.com")
        self.assertEqual(meta[0]["sha256"], hashlib.sha256(HTML_BODY).hexdigest())
        self.assertEqual(meta[0]["content_length"], len(HTML_BODY))

    def test_str_body_is_rejected(self):
        with self.assertRaises(OutputStoreError):
            self.store.save_raw(AS_OF, SLUG, record_id="rc_x", data="<html>")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 5–7 处理后输出与读取
# ---------------------------------------------------------------------------


class TestProcessedOutput(_TempStoreCase):
    def test_5_processed_saved_separately_from_raw(self):
        record = _record()
        raw = self.store.save_raw(AS_OF, SLUG, record_id=record.record_id, data=HTML_BODY)
        out = self.store.save_processed(AS_OF, SLUG, record)
        self.assertEqual(raw.path.parent.name, "raw")
        self.assertEqual(out.parent.name, "processed")
        self.assertNotEqual(raw.path.parent, out.parent)

    def test_6_raw_and_processed_do_not_overwrite_each_other(self):
        record = _record()
        self.store.save_raw(AS_OF, SLUG, record_id=record.record_id, data=HTML_BODY)
        self.store.save_processed(AS_OF, SLUG, record)
        raws = self.store.list_raw(AS_OF, SLUG)
        outs = self.store.list_processed(AS_OF, SLUG)
        self.assertEqual(len(raws), 1)
        self.assertEqual(len(outs), 1)
        self.assertEqual(raws[0].read_bytes(), HTML_BODY)
        self.assertNotEqual(raws[0], outs[0])

    def test_7_record_roundtrip(self):
        record = _record(raw_text="完整正文 " * 40)
        self.store.save_processed(AS_OF, SLUG, record)
        back = self.store.load_processed(AS_OF, SLUG, record.record_id)
        self.assertEqual(back.record_id, record.record_id)
        self.assertEqual(back.raw_text, record.raw_text)
        self.assertEqual(back.fetch_status, record.fetch_status)
        self.assertEqual(back.publisher_id, record.publisher_id)
        self.assertEqual(back.published, record.published)
        self.assertEqual(back.raw_text_sha256, record.raw_text_sha256)

    def test_processed_json_is_plain_readable_json(self):
        record = _record()
        path = self.store.save_processed(AS_OF, SLUG, record)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIsInstance(data, dict)
        self.assertEqual(data["record_id"], record.record_id)
        self.assertIn("fetch_status", data)
        # 不得是 pickle / repr 之类的非结构化转储
        self.assertNotIn("!!python", path.read_text(encoding="utf-8"))

    def test_save_json_generic_output(self):
        path = self.store.save_json(AS_OF, SLUG, name="report", payload={"gate": "PASS", "n": 3})
        self.assertEqual(path.parent.name, "processed")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["gate"], "PASS")

    def test_load_processed_missing_raises(self):
        with self.assertRaises(FileNotFoundError):
            self.store.load_processed(AS_OF, SLUG, "rc_missing")


# ---------------------------------------------------------------------------
# 8 / 14 / 15 重复写入与覆盖
# ---------------------------------------------------------------------------


class TestAppendOnly(_TempStoreCase):
    def test_8_identical_rewrite_is_idempotent(self):
        record = _record()
        first = self.store.save_processed(AS_OF, SLUG, record)
        second = self.store.save_processed(AS_OF, SLUG, record)
        self.assertEqual(first, second)
        self.assertEqual(len(self.store.list_processed(AS_OF, SLUG)), 1)

    def test_8_identical_raw_rewrite_is_idempotent(self):
        rid = stable_id("rc", "https://www.bbc.com/d")
        a = self.store.save_raw(AS_OF, SLUG, record_id=rid, data=HTML_BODY)
        b = self.store.save_raw(AS_OF, SLUG, record_id=rid, data=HTML_BODY)
        self.assertEqual(a.path, b.path)
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, rid)), 1)

    def test_14_same_record_different_content_is_appended_not_overwritten(self):
        rid = stable_id("rc", "https://www.bbc.com/e")
        first = self.store.save_raw(AS_OF, SLUG, record_id=rid, data=b"<html>v1</html>")
        second = self.store.save_raw(AS_OF, SLUG, record_id=rid, data=b"<html>v2</html>")
        self.assertNotEqual(first.path, second.path)
        self.assertEqual(first.path.read_bytes(), b"<html>v1</html>")
        self.assertEqual(second.path.read_bytes(), b"<html>v2</html>")
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, rid)), 2)

    def test_14_same_record_multiple_versions_make_load_ambiguous(self):
        record = _record()
        self.store.save_processed(AS_OF, SLUG, record)
        changed = Record(
            record_id=record.record_id,
            url=record.url,
            canonical_url=record.canonical_url,
            publisher_id=record.publisher_id,
            fetch_status="extract_partial",
            title=record.title,
            raw_text="",
            content_type="text/html",
        )
        self.store.save_processed(AS_OF, SLUG, changed)
        with self.assertRaises(OutputStoreError):
            self.store.load_processed(AS_OF, SLUG, record.record_id)
        self.assertEqual(len(list(self.store.iter_processed(AS_OF, SLUG))), 2)

    def test_15_different_records_do_not_collide(self):
        a = _record(url="https://www.bbc.com/a")
        b = _record(url="https://www.bbc.com/b")
        self.assertNotEqual(a.record_id, b.record_id)
        self.store.save_processed(AS_OF, SLUG, a)
        self.store.save_processed(AS_OF, SLUG, b)
        self.assertEqual(len(self.store.list_processed(AS_OF, SLUG)), 2)
        self.assertEqual(self.store.load_processed(AS_OF, SLUG, a.record_id).record_id, a.record_id)
        self.assertEqual(self.store.load_processed(AS_OF, SLUG, b.record_id).record_id, b.record_id)


# ---------------------------------------------------------------------------
# 9–10 路径安全
# ---------------------------------------------------------------------------


class TestPathSafety(_TempStoreCase):
    MALICIOUS = [
        "../escape",
        "../../etc/passwd",
        "..",
        "a/b",
        "a\\b",
        "C:\\windows\\system32",
        "\\\\server\\share",
        "~/.ssh",
        "bad\x00name",
        "line\nbreak",
        "",
        "   ",
    ]

    def test_10_traversal_in_slug_is_rejected(self):
        for value in self.MALICIOUS:
            with self.subTest(slug=value):
                with self.assertRaises(UnsafePathError):
                    self.store.run_dir(AS_OF, value)

    def test_10_traversal_in_as_of_is_rejected(self):
        for value in ["../2026-11-10", "2026-11-10/../x", "20261110", "2026-13-01", ""]:
            with self.subTest(as_of=value):
                with self.assertRaises(UnsafePathError):
                    self.store.run_dir(value, SLUG)

    def test_10_traversal_in_record_id_is_rejected(self):
        for value in ["../rc_x", "rc/x", "rc\\x", "", "rc x", "中文id"]:
            with self.subTest(record_id=value):
                with self.assertRaises(UnsafePathError):
                    self.store.save_raw(AS_OF, SLUG, record_id=value, data=b"x")

    def test_9_invalid_name_is_rejected(self):
        for value in ["../report", "a/b", "", "x" * 200]:
            with self.subTest(name=value):
                with self.assertRaises(UnsafePathError):
                    self.store.save_json(AS_OF, SLUG, name=value, payload={})

    def test_9_invalid_suffix_is_rejected(self):
        for value in ["", "../x", "ht/ml", "HTML", "verylongsuffix"]:
            with self.subTest(suffix=value):
                with self.assertRaises(UnsafePathError):
                    self.store.save_raw(AS_OF, SLUG, record_id="rc_x", data=b"x", suffix=value)

    def test_writes_stay_inside_root(self):
        record = _record()
        path = self.store.save_processed(AS_OF, SLUG, record)
        self.assertTrue(str(path.resolve()).startswith(str(self.root.resolve())))
        # 根目录之外不得出现任何文件
        outside = self.root.parent
        self.assertFalse((outside / AS_OF).exists())

    def test_non_string_components_are_rejected(self):
        for value in [None, 123, b"bytes", object()]:
            with self.subTest(value=value):
                with self.assertRaises(UnsafePathError):
                    self.store.run_dir(AS_OF, value)  # type: ignore[arg-type]

    def test_make_slug_is_safe_and_keeps_unicode(self):
        self.assertEqual(make_slug("Test Topic"), "test-topic")
        self.assertEqual(make_slug("英超联赛"), "英超联赛")
        self.assertEqual(make_slug("../../etc/passwd"), "etc-passwd")
        self.assertEqual(make_slug("!!!"), "untitled")
        self.assertEqual(make_slug(""), "untitled")
        self.assertEqual(make_slug("CON"), "x-con")
        self.assertNotIn("/", make_slug("a/b"))
        self.assertNotIn("\\", make_slug("a\\b"))

    def test_normalize_as_of(self):
        self.assertEqual(normalize_as_of("2026-11-10"), "2026-11-10")
        self.assertEqual(normalize_as_of("2026-11-10"), "2026-11-10")
        with self.assertRaises(UnsafePathError):
            normalize_as_of("10/11/2026")


# ---------------------------------------------------------------------------
# 11–13 原子写入与失败回滚
# ---------------------------------------------------------------------------


class TestAtomicWrite(_TempStoreCase):
    def test_11_disk_error_raises_and_creates_no_target(self):
        rid = stable_id("rc", "https://www.bbc.com/f")
        with mock.patch.object(os_mod.os, "replace", side_effect=OSError(28, "No space left")):
            with self.assertRaises(OutputWriteError):
                self.store.save_raw(AS_OF, SLUG, record_id=rid, data=HTML_BODY)
        raw_dir = self.root / AS_OF / SLUG / "raw"
        self.assertEqual([p.name for p in raw_dir.iterdir()], [])

    def test_12_failed_write_leaves_previous_version_intact(self):
        rid = stable_id("rc", "https://www.bbc.com/g")
        good = self.store.save_raw(AS_OF, SLUG, record_id=rid, data=b"<html>old</html>")
        with mock.patch.object(os_mod.os, "replace", side_effect=OSError(5, "I/O error")):
            with self.assertRaises(OutputWriteError):
                self.store.save_raw(AS_OF, SLUG, record_id=rid, data=b"<html>new</html>")
        self.assertTrue(good.path.is_file())
        self.assertEqual(good.path.read_bytes(), b"<html>old</html>")
        # 新内容没有落成正式文件
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, rid)), 1)

    def test_13_temp_file_cleaned_up_after_failure(self):
        rid = stable_id("rc", "https://www.bbc.com/h")
        with mock.patch.object(os_mod.os, "replace", side_effect=OSError(5, "boom")):
            with self.assertRaises(OutputWriteError):
                self.store.save_raw(AS_OF, SLUG, record_id=rid, data=HTML_BODY)
        leftovers = list((self.root / AS_OF / SLUG / "raw").glob(".tmp-*"))
        self.assertEqual(leftovers, [])

    def test_13_cleanup_temp_files_removes_stale_files(self):
        directory = self.store.ensure_run_dir(AS_OF, SLUG) / "raw"
        stale = directory / ".tmp-abc123.html.part"
        stale.write_bytes(b"partial")
        removed = self.store.cleanup_temp_files(AS_OF, SLUG)
        self.assertEqual(removed, 1)
        self.assertFalse(stale.exists())

    def test_13_successful_write_leaves_no_temp_files(self):
        rid = stable_id("rc", "https://www.bbc.com/i")
        self.store.save_raw(AS_OF, SLUG, record_id=rid, data=HTML_BODY)
        self.store.save_processed(AS_OF, SLUG, _record())
        leftovers = list(self.root.rglob(".tmp-*"))
        self.assertEqual(leftovers, [])

    def test_temp_file_is_created_next_to_target(self):
        """临时文件必须与目标同目录，否则 os.replace 可能跨卷而非原子。"""
        seen: list[str] = []
        real_mkstemp = tempfile.mkstemp

        def spy(*args, **kwargs):
            seen.append(str(kwargs.get("dir")))
            return real_mkstemp(*args, **kwargs)

        rid = stable_id("rc", "https://www.bbc.com/j")
        with mock.patch.object(os_mod.tempfile, "mkstemp", side_effect=spy):
            snap = self.store.save_raw(AS_OF, SLUG, record_id=rid, data=HTML_BODY)
        self.assertTrue(seen)
        # 最后一次 mkstemp 是快照本体；首次是 ensure_run_dir 写 meta.json。
        self.assertEqual(Path(seen[-1]).resolve(), snap.path.parent.resolve())


# ---------------------------------------------------------------------------
# 16–17 隔离与空正文
# ---------------------------------------------------------------------------


class TestIsolationAndEmptyBody(_TempStoreCase):
    def test_16_one_bad_record_does_not_lose_the_others(self):
        good_a = _record(url="https://www.bbc.com/a")
        bad = _record(url="https://www.bbc.com/b")
        good_c = _record(url="https://www.bbc.com/c")
        saved, failed = self.store.save_records(
            AS_OF, SLUG, [good_a, bad, good_c]
        )
        self.assertEqual(len(saved), 3)
        self.assertEqual(failed, [])

        # 再跑一次，其中一个 record_id 被人为破坏
        broken = Record(
            record_id=bad.record_id,
            url=bad.url,
            canonical_url=bad.canonical_url,
            publisher_id=bad.publisher_id,
            fetch_status="ok",
            raw_text="x",
        )
        with mock.patch.object(
            OutputStore, "save_processed", side_effect=self._flaky(broken.record_id)
        ):
            saved2, failed2 = self.store.save_records(
                AS_OF, "topic-two", [good_a, broken, good_c]
            )
        self.assertEqual(len(saved2), 2)
        self.assertEqual(len(failed2), 1)
        self.assertEqual(failed2[0][0], broken.record_id)
        self.assertEqual(len(self.store.list_processed(AS_OF, "topic-two")), 2)

    def _flaky(self, bad_id: str):
        real = OutputStore.save_processed
        store = self.store

        def wrapper(as_of, slug, record):
            if getattr(record, "record_id", "") == bad_id:
                raise OutputWriteError("模拟单条写盘失败")
            return real(store, as_of, slug, record)

        return wrapper

    def test_16_all_failures_raise_instead_of_silently_dropping(self):
        record = _record()
        with mock.patch.object(
            OutputStore, "save_processed", side_effect=OutputWriteError("目录不可写")
        ):
            with self.assertRaises(OutputWriteError):
                self.store.save_records(AS_OF, SLUG, [record])

    def test_17_empty_raw_text_is_saved_as_extract_partial(self):
        """空正文不得被伪装成成功抽取：状态原样落盘。"""
        record = _record(status="extract_partial", raw_text="")
        path = self.store.save_processed(AS_OF, SLUG, record)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["fetch_status"], "extract_partial")
        self.assertEqual(data["raw_text"], "")
        self.assertEqual(data["_raw_text_length"], 0)
        back = self.store.load_processed(AS_OF, SLUG, record.record_id)
        self.assertEqual(back.fetch_status, "extract_partial")
        self.assertEqual(back.raw_text, "")
        # 注意：``Record.is_countable`` 是 T1 模型层的状态级标志，
        # ``extract_partial`` 本身就在 COUNTABLE_FETCH_STATUS 里，所以这里为 True。
        # KL-B1-2-b 的「空 raw_text 不算有效证据」是 **T5 计数时的附加约束**，
        # 不是模型标志——存储层不得擅自把状态改成别的值来「表达」它。
        self.assertTrue(back.is_countable)
        self.assertEqual(len(back.raw_text), 0)

    def test_17_empty_raw_text_roundtrip_keeps_hash_consistent(self):
        record = _record(status="extract_partial", raw_text="")
        self.store.save_processed(AS_OF, SLUG, record)
        back = self.store.load_processed(AS_OF, SLUG, record.record_id)
        self.assertEqual(back.raw_text_sha256, record.raw_text_sha256)


# ---------------------------------------------------------------------------
# B1-2 / B1-3 兼容
# ---------------------------------------------------------------------------


class TestUpstreamCompatibility(_TempStoreCase):
    def test_fetch_outcome_is_saved(self):
        outcome = _outcome()
        rid = stable_id("rc", outcome.url)
        snap = self.store.save_fetch_outcome(AS_OF, SLUG, outcome, record_id=rid, publisher_id="bbc.co.uk")
        self.assertEqual(snap.path.read_bytes(), HTML_BODY)
        meta = json.loads(snap.meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta["record_id"], rid)
        self.assertEqual(meta["url"], outcome.url)
        self.assertEqual(meta["publisher_id"], "bbc.co.uk")
        self.assertEqual(meta["content_length"], len(HTML_BODY))
        self.assertEqual(meta["extra"]["http_status"], 200)
        self.assertEqual(meta["extra"]["status"], "ok")
        self.assertEqual(meta["extra"]["body_sha256"], outcome.body_sha256)

    def test_fetch_outcome_pdf_uses_pdf_suffix(self):
        outcome = _outcome(
            body=b"%PDF-1.7\n...",
            mime="application/pdf",
            detected_format="pdf",
            status=FetchStatus.PARSER_UNAVAILABLE,
        )
        snap = self.store.save_fetch_outcome(AS_OF, SLUG, outcome, record_id="rc_pdf")
        self.assertTrue(snap.path.name.endswith(".pdf"))
        self.assertEqual(snap.path.read_bytes(), b"%PDF-1.7\n...")

    def test_fetch_outcome_redirect_keeps_both_urls(self):
        outcome = _outcome(
            url="https://www.bbc.co.uk/x",
            final_url="https://www.thefa.com/x",
        )
        snap = self.store.save_fetch_outcome(
            AS_OF, SLUG, outcome, record_id="rc_redirect", publisher_id="thefa.com"
        )
        meta = json.loads(snap.meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta["url"], "https://www.bbc.co.uk/x")
        self.assertEqual(meta["final_url"], "https://www.thefa.com/x")
        self.assertEqual(meta["publisher_id"], "thefa.com")

    def test_record_and_outcome_share_record_id(self):
        record = _record()
        outcome = _outcome(url=record.url)
        self.store.save_fetch_outcome(AS_OF, SLUG, outcome, record_id=record.record_id)
        self.store.save_processed(AS_OF, SLUG, record)
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, record.record_id)), 1)
        self.assertEqual(len(self.store.list_processed(AS_OF, SLUG, record.record_id)), 1)

    def test_save_processed_rejects_non_record(self):
        with self.assertRaises(OutputStoreError):
            self.store.save_processed(AS_OF, SLUG, {"record_id": "rc_x"})  # type: ignore[arg-type]

    def test_list_runs(self):
        self.store.save_processed(AS_OF, SLUG, _record())
        self.store.save_processed("2026-11-11", "topic-two", _record())
        self.assertEqual(
            self.store.list_runs(), [(AS_OF, SLUG), ("2026-11-11", "topic-two")]
        )


# ---------------------------------------------------------------------------
# §7.5 D-10：输出目录不可写
# ---------------------------------------------------------------------------


class TestD10OutputDirNotWritable(unittest.TestCase):
    def test_d10_unwritable_root_raises_explicit_error(self):
        """根路径被一个同名**文件**占住 → 明确报错，不静默丢弃。"""
        with tempfile.TemporaryDirectory() as tmp:
            blocked = Path(tmp) / "blocked"
            blocked.write_bytes(b"not a directory")
            store = OutputStore(blocked)
            with self.assertRaises(OutputWriteError):
                store.save_processed(AS_OF, SLUG, _record())

    def test_d10_error_message_names_the_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocked = Path(tmp) / "blocked"
            blocked.write_bytes(b"x")
            store = OutputStore(blocked)
            try:
                store.save_raw(AS_OF, SLUG, record_id="rc_x", data=b"y")
            except OutputWriteError as exc:
                self.assertIn("blocked", str(exc))
            else:
                self.fail("未抛出 OutputWriteError")

    def test_d10_no_partial_report_left_behind(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocked = Path(tmp) / "blocked"
            blocked.write_bytes(b"x")
            store = OutputStore(blocked)
            with self.assertRaises(OutputWriteError):
                store.save_json(AS_OF, SLUG, name="report", payload={"gate": "PASS"})
            self.assertEqual(blocked.read_bytes(), b"x")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["blocked"])


# ---------------------------------------------------------------------------
# 18 .gitignore 保护
# ---------------------------------------------------------------------------


class TestGitignoreProtection(unittest.TestCase):
    def _check_ignore(self, path: str) -> bool:
        result = subprocess.run(
            ["git", "check-ignore", "-q", path],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    def test_18_output_dir_is_ignored(self):
        self.assertTrue(self._check_ignore("tools/topic_verifier/output/x.html"))

    def test_18_source_files_are_not_ignored(self):
        for path in [
            "tools/topic_verifier/output_store.py",
            "tools/topic_verifier/acquisition.py",
            "tools/topic_verifier/models.py",
            "tests/topic_verifier/test_degradation.py",
        ]:
            with self.subTest(path=path):
                self.assertFalse(self._check_ignore(path))

    def test_18_default_output_root_matches_gitignore_rule(self):
        expected = (REPO_ROOT / "tools" / "topic_verifier" / "output").resolve()
        self.assertEqual(DEFAULT_OUTPUT_ROOT.resolve(), expected)


# ---------------------------------------------------------------------------
# 模块约束
# ---------------------------------------------------------------------------


class TestModuleConstraints(unittest.TestCase):
    def _imports(self) -> list[str]:
        import inspect

        lines = []
        for line in inspect.getsource(os_mod).splitlines():
            stripped = line.strip()
            if stripped.startswith("import ") or stripped.startswith("from "):
                if "(" in stripped and not stripped.endswith(")"):
                    continue
                lines.append(stripped)
        return lines

    def test_no_forbidden_imports(self):
        allowed = (
            "from __future__",
            "import hashlib",
            "import json",
            "import os",
            "import re",
            "import tempfile",
            "from dataclasses",
            "from datetime",
            "from pathlib",
            "from typing",
            "from .models",
        )
        for line in self._imports():
            with self.subTest(line=line):
                self.assertTrue(line.startswith(allowed), f"非预期导入：{line}")

    def test_does_not_import_acquisition_or_bot(self):
        source = __import__("inspect").getsource(os_mod)
        for forbidden in ("acquisition", "bot", "ai_provider", "evidence"):
            with self.subTest(module=forbidden):
                self.assertNotIn(f"from .{forbidden}", source)
                self.assertNotIn(f"import {forbidden}", source)

    def test_does_not_use_sqlite(self):
        """D-1：本模块只碰文件系统，不得建库（那是 storage.py 的职责）。"""
        source = __import__("inspect").getsource(os_mod)
        self.assertNotIn("sqlite3", source)

    def test_store_is_not_storage(self):
        from tools.topic_verifier import storage

        self.assertIsNot(os_mod.OutputStore, storage.Store)
        self.assertFalse(hasattr(storage, "OutputStore"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
