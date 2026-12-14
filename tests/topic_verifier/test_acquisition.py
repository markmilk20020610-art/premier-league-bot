"""T2 · B1-2：HTTP 抓取层测试。

全部用例默认**离线**——通过注入假会话（``FakeSession``）驱动，
不触网、不依赖 ``requests`` 的运行时行为。真实网络用例集中在
:class:`TestRealNetwork`，默认跳过，需 ``TV_INCLUDE_NETWORK=1`` 显式开启。

依据：

* ``IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL`` §4.3 / §4.4（PDF 与格式区分）、
  §5 T2 验收标准 ③④⑤、§7.5 D-4–D-7、§9 资源预算；
* ``DESIGN_V2_1_2_2`` 的 ``FetchStatus`` 七值与 ``Record`` 结构。
"""

from __future__ import annotations

import hashlib
import inspect
import os
import re
import unittest
from unittest import mock

from tools.topic_verifier import acquisition as ac
from tools.topic_verifier import input_handler
from tools.topic_verifier.models import FetchStatus, Record

NETWORK_ENABLED = os.environ.get("TV_INCLUDE_NETWORK") == "1"

HTML_LONG = b"<html><head><title>t</title></head><body>" + b"<p>" + b"x" * 900 + b"</p></body></html>"


class FakeResponse:
    """``requests.Response`` 的最小结构替身。"""

    def __init__(
        self,
        status_code: int = 200,
        headers: dict | None = None,
        body: bytes = b"",
        url: str = "https://example.com/x",
        history: tuple = (),
        chunks: list[bytes] | None = None,
    ):
        self.status_code = status_code
        self.headers = headers if headers is not None else {}
        self._body = body
        self.url = url
        self.history = list(history)
        self._chunks = chunks
        self.closed = False

    @property
    def content(self) -> bytes:
        return self._body

    def iter_content(self, chunk_size: int = 65536):
        if self._chunks is None:
            for i in range(0, len(self._body), chunk_size):
                yield self._body[i : i + chunk_size]
            return
        yield from self._chunks

    def close(self) -> None:
        self.closed = True


class FakeSession:
    """记录调用参数的假会话。"""

    def __init__(self, response: FakeResponse | None = None, exc: BaseException | None = None):
        self.response = response
        self.exc = exc
        self.calls: list[dict] = []

    def get(self, url: str, **kwargs):
        self.calls.append({"url": url, **kwargs})
        if self.exc is not None:
            raise self.exc
        assert self.response is not None
        return self.response


def _ok_html(url: str = "https://www.bbc.co.uk/sport/1", body: bytes = HTML_LONG) -> FakeResponse:
    return FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, body, url)


class TestHttpSuccess(unittest.TestCase):
    """1 / 2：正常 HTTP 成功与官方页成功。"""

    def test_200_html_is_transport_ok(self):
        outcome = ac.fetch("https://www.bbc.co.uk/sport/1", session=FakeSession(_ok_html()))
        self.assertIs(outcome.status, FetchStatus.OK)
        self.assertEqual(outcome.http_status, 200)
        self.assertEqual(outcome.mime, "text/html")
        self.assertEqual(outcome.charset, "utf-8")
        self.assertEqual(outcome.detected_format, "html")
        self.assertEqual(outcome.error_kind, "")

    def test_body_and_sha256_recorded(self):
        response = _ok_html()
        outcome = ac.fetch("https://www.bbc.co.uk/sport/1", session=FakeSession(response))
        self.assertEqual(outcome.body, HTML_LONG)
        self.assertEqual(outcome.body_sha256, hashlib.sha256(HTML_LONG).hexdigest())
        self.assertEqual(outcome.content_length, len(HTML_LONG))
        self.assertFalse(outcome.truncated)

    def test_official_page_success(self):
        """官方页与新闻页走同一路径，不因域名不同而特殊处理。"""
        response = FakeResponse(
            200, {"content-type": "text/html;charset=UTF-8"}, HTML_LONG, "https://www.premierleague.com/news"
        )
        outcome = ac.fetch("https://www.premierleague.com/news", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.OK)
        record = ac.to_record(outcome, raw_text="y" * 600)
        self.assertEqual(record.publisher_id, "premierleague.com")
        self.assertEqual(record.fetch_status, FetchStatus.OK.value)

    def test_response_is_closed(self):
        response = _ok_html()
        ac.fetch("https://www.bbc.co.uk/sport/1", session=FakeSession(response))
        self.assertTrue(response.closed)

    def test_timeouts_are_passed_separately(self):
        """§8 第 3 项：连接超时与读取超时必须分开设置。"""
        session = FakeSession(_ok_html())
        ac.fetch("https://www.bbc.co.uk/x", session=session, connect_timeout=3.0, read_timeout=9.0)
        self.assertEqual(session.calls[0]["timeout"], (3.0, 9.0))

    def test_elapsed_ms_is_measured(self):
        outcome = ac.fetch("https://www.bbc.co.uk/x", session=FakeSession(_ok_html()))
        self.assertGreaterEqual(outcome.elapsed_ms, 0)
        self.assertLess(outcome.elapsed_ms, 60_000)


class TestHttpStatusMapping(unittest.TestCase):
    """3 / 4 / 5：403、404、5xx 及其他状态码。"""

    def _fetch(self, code: int) -> ac.FetchOutcome:
        response = FakeResponse(code, {"content-type": "text/html"}, b"denied", "https://a.example/x")
        return ac.fetch("https://a.example/x", session=FakeSession(response))

    def test_403_is_fetch_blocked(self):
        """D-6：登录墙 / 反爬 → fetch_blocked。"""
        outcome = self._fetch(403)
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "http_403")

    def test_404_is_fetch_blocked(self):
        outcome = self._fetch(404)
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "http_404")

    def test_5xx_is_fetch_blocked(self):
        for code in (500, 502, 503, 504):
            with self.subTest(code=code):
                outcome = self._fetch(code)
                self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
                self.assertEqual(outcome.error_kind, "http_5xx")

    def test_other_4xx_is_fetch_blocked(self):
        for code in (400, 401, 410, 429):
            with self.subTest(code=code):
                outcome = self._fetch(code)
                self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
                self.assertEqual(outcome.error_kind, "http_4xx")

    def test_error_response_keeps_url_and_http_status(self):
        outcome = self._fetch(403)
        self.assertEqual(outcome.url, "https://a.example/x")
        self.assertEqual(outcome.http_status, 403)
        self.assertEqual(outcome.body, b"")


class TestNetworkErrors(unittest.TestCase):
    """6 / 7 / 8：超时、DNS、连接拒绝。"""

    def _fetch(self, exc: BaseException) -> ac.FetchOutcome:
        return ac.fetch("https://a.example/x", session=FakeSession(exc=exc))

    def test_connect_timeout(self):
        import requests

        outcome = self._fetch(requests.exceptions.ConnectTimeout("connect timeout"))
        self.assertIs(outcome.status, FetchStatus.TIMEOUT)
        self.assertEqual(outcome.error_kind, "timeout_connect")

    def test_read_timeout(self):
        import requests

        outcome = self._fetch(requests.exceptions.ReadTimeout("read timeout"))
        self.assertIs(outcome.status, FetchStatus.TIMEOUT)
        self.assertEqual(outcome.error_kind, "timeout_read")

    def test_dns_error(self):
        import requests

        outcome = self._fetch(
            requests.exceptions.ConnectionError("Failed to resolve: Name or service not known")
        )
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "dns_error")

    def test_connection_refused(self):
        import requests

        outcome = self._fetch(requests.exceptions.ConnectionError("[Errno 111] Connection refused"))
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "connection_refused")

    def test_tls_error(self):
        import requests

        outcome = self._fetch(requests.exceptions.SSLError("certificate verify failed"))
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "tls_error")

    def test_too_many_redirects(self):
        import requests

        outcome = self._fetch(requests.exceptions.TooManyRedirects("Exceeded 5 redirects"))
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "too_many_redirects")

    def test_error_detail_is_preserved(self):
        import requests

        outcome = self._fetch(requests.exceptions.ConnectionError("boom"))
        self.assertIn("ConnectionError", outcome.error_detail)


class TestRedirects(unittest.TestCase):
    """9 / 10：重定向与跨域重定向。"""

    def test_redirect_chain_is_recorded(self):
        hop = FakeResponse(301, {}, b"", "https://www.bbc.co.uk/x")
        final = FakeResponse(200, {"content-type": "text/html"}, HTML_LONG, "https://bbc.co.uk/x", (hop,))
        outcome = ac.fetch("https://www.bbc.co.uk/x", session=FakeSession(final))
        self.assertIs(outcome.status, FetchStatus.OK)
        self.assertEqual(outcome.redirects, ("https://www.bbc.co.uk/x", "https://bbc.co.uk/x"))
        self.assertEqual(outcome.final_url, "https://bbc.co.uk/x")

    def test_same_publisher_alias_after_redirect(self):
        """bbc.com 重定向到 bbc.co.uk：仍归并到同一 publisher_id（PA-3）。"""
        hop = FakeResponse(301, {}, b"", "https://www.bbc.com/news")
        final = FakeResponse(200, {"content-type": "text/html"}, HTML_LONG, "https://www.bbc.co.uk/news", (hop,))
        outcome = ac.fetch("https://www.bbc.com/news", session=FakeSession(final))
        record = ac.to_record(outcome, raw_text="z" * 600)
        self.assertEqual(record.publisher_id, "bbc.co.uk")

    def test_cross_domain_redirect_uses_final_publisher(self):
        """10：重定向到别的域名时，publisher_id 取最终页面的发布者。"""
        hop = FakeResponse(301, {}, b"", "https://a.example/x")
        final = FakeResponse(
            200, {"content-type": "text/html"}, HTML_LONG, "https://sport.example.co.za/y", (hop,)
        )
        outcome = ac.fetch("https://a.example/x", session=FakeSession(final))
        record = ac.to_record(outcome, raw_text="z" * 600)
        self.assertEqual(record.publisher_id, "unknown:sport.example.co.za")
        self.assertEqual(record.url, "https://a.example/x")
        self.assertEqual(record.canonical_url, "https://sport.example.co.za/y")

    def test_redirect_flag_is_passed_to_session(self):
        session = FakeSession(_ok_html())
        ac.fetch("https://www.bbc.co.uk/x", session=session, allow_redirects=False)
        self.assertIs(session.calls[0]["allow_redirects"], False)


class TestContentFormats(unittest.TestCase):
    """12 / 11：PDF、非白名单格式、空响应、缺 content-type。"""

    def test_pdf_by_magic(self):
        """D-5：PDF 必须 PARSER_UNAVAILABLE，且不产生正文。"""
        response = FakeResponse(200, {"content-type": "application/pdf"}, b"%PDF-1.7\n...", "https://a.example/x.pdf")
        outcome = ac.fetch("https://a.example/x.pdf", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.PARSER_UNAVAILABLE)
        self.assertEqual(outcome.detected_format, "pdf")
        record = ac.to_record(outcome)
        self.assertEqual(record.raw_text, "")
        self.assertFalse(record.is_countable)

    def test_pdf_magic_wins_over_html_content_type(self):
        """§4.3：以魔数为准，content-type 只作辅助。"""
        response = FakeResponse(200, {"content-type": "text/html"}, b"%PDF-1.4 fake", "https://a.example/x")
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.PARSER_UNAVAILABLE)

    def test_pdf_by_content_type_without_magic(self):
        response = FakeResponse(200, {"content-type": "application/pdf"}, b"", "https://a.example/x")
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.PARSER_UNAVAILABLE)

    def test_pdf_failure_records_audit_fields(self):
        """§4.3：PDF 失败必须留下 url / content_type / content_length / sha256 / detected_format。"""
        body = b"%PDF-1.7\n" + b"A" * 100
        response = FakeResponse(200, {"content-type": "application/pdf"}, body, "https://a.example/x.pdf")
        outcome = ac.fetch("https://a.example/x.pdf", session=FakeSession(response))
        self.assertEqual(outcome.url, "https://a.example/x.pdf")
        self.assertEqual(outcome.content_type, "application/pdf")
        self.assertEqual(outcome.content_length, len(body))
        self.assertEqual(outcome.body_sha256, hashlib.sha256(body).hexdigest())
        self.assertEqual(outcome.detected_format, "pdf")

    def test_image_is_unsupported_format(self):
        response = FakeResponse(200, {"content-type": "image/png"}, b"\x89PNG\r\n\x1a\n", "https://a.example/x.png")
        outcome = ac.fetch("https://a.example/x.png", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.UNSUPPORTED_FORMAT)
        self.assertEqual(outcome.error_kind, "unsupported_content_type")

    def test_video_is_unsupported_format(self):
        response = FakeResponse(200, {"content-type": "video/mp4"}, b"\x00\x00\x00\x18ftyp", "https://a.example/x.mp4")
        outcome = ac.fetch("https://a.example/x.mp4", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.UNSUPPORTED_FORMAT)

    def test_empty_body_is_extract_partial(self):
        """11：HTTP 200 但响应体为空。"""
        response = FakeResponse(200, {"content-type": "text/html"}, b"", "https://a.example/x")
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.EXTRACT_PARTIAL)
        self.assertEqual(outcome.error_kind, "empty_body")

    def test_missing_content_type_is_sniffed(self):
        """服务器未给 content-type 时按字节嗅探 HTML。"""
        response = FakeResponse(200, {}, HTML_LONG, "https://a.example/x")
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.OK)
        self.assertEqual(outcome.detected_format, "html")

    def test_plain_text_is_accepted(self):
        response = FakeResponse(200, {"content-type": "text/plain"}, b"a" * 800, "https://a.example/x.txt")
        outcome = ac.fetch("https://a.example/x.txt", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.OK)

    def test_unknown_binary_is_unsupported(self):
        response = FakeResponse(200, {"content-type": "application/zip"}, b"PK\x03\x04", "https://a.example/x.zip")
        outcome = ac.fetch("https://a.example/x.zip", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.UNSUPPORTED_FORMAT)

    def test_bad_encoding_does_not_crash(self):
        """13：响应字节编码异常——解码用 replace，不抛异常。"""
        body = b"<html><body>\xff\xfe\x00bad bytes</body></html>"
        response = FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, body, "https://a.example/x")
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.OK)
        self.assertIn("\ufffd", outcome.decoded_text)  # 替换字符，未崩溃

    def test_unknown_charset_falls_back(self):
        response = FakeResponse(
            200, {"content-type": "text/html; charset=x-unknown-charset"}, HTML_LONG, "https://a.example/x"
        )
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response))
        self.assertIn("x", outcome.decoded_text)


class TestSizeLimit(unittest.TestCase):
    """响应大小上限（§9：单页 ≤2 MB）。"""

    def test_oversize_body_is_truncated(self):
        response = FakeResponse(200, {"content-type": "text/html"}, b"a" * 5000, "https://a.example/x")
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response), max_bytes=1000)
        self.assertEqual(outcome.content_length, 1000)
        self.assertTrue(outcome.truncated)

    def test_streaming_path_truncates(self):
        chunks = [b"a" * 400, b"b" * 400, b"c" * 400]
        response = FakeResponse(200, {"content-type": "text/html"}, b"", "https://a.example/x", chunks=chunks)
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response), max_bytes=500)
        self.assertEqual(outcome.content_length, 500)
        self.assertTrue(outcome.truncated)

    def test_streaming_path_keeps_full_body_under_limit(self):
        chunks = [b"a" * 100, b"b" * 100]
        response = FakeResponse(200, {"content-type": "text/html"}, b"", "https://a.example/x", chunks=chunks)
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response), max_bytes=10_000)
        self.assertEqual(outcome.content_length, 200)
        self.assertFalse(outcome.truncated)

    def test_default_limit_is_two_megabytes(self):
        self.assertEqual(ac.MAX_RESPONSE_BYTES, 2 * 1024 * 1024)


class TestBatchIsolation(unittest.TestCase):
    """14：单个 URL 失败不影响其他 URL。"""

    def test_one_failure_does_not_stop_batch(self):
        class SequenceSession:
            def __init__(self):
                self.index = 0

            def get(self, url, **kwargs):
                self.index += 1
                if self.index == 2:
                    import requests

                    raise requests.exceptions.ConnectionError("[Errno 111] Connection refused")
                return FakeResponse(200, {"content-type": "text/html"}, HTML_LONG, url)

        urls = ["https://a.example/1", "https://b.example/2", "https://c.example/3"]
        outcomes = ac.fetch_many(urls, session=SequenceSession())
        self.assertEqual(len(outcomes), 3)
        self.assertIs(outcomes[0].status, FetchStatus.OK)
        self.assertIs(outcomes[1].status, FetchStatus.FETCH_BLOCKED)
        self.assertIs(outcomes[2].status, FetchStatus.OK)

    def test_invalid_url_does_not_abort_batch(self):
        outcomes = ac.fetch_many(
            ["ftp://bad/x", "https://a.example/1"], session=FakeSession(_ok_html("https://a.example/1"))
        )
        self.assertEqual(len(outcomes), 2)
        self.assertEqual(outcomes[0].error_kind, "invalid_url")
        self.assertIs(outcomes[1].status, FetchStatus.OK)

    def test_unexpected_exception_is_contained(self):
        class ExplodingSession:
            def get(self, url, **kwargs):
                raise RuntimeError("unexpected")

        outcomes = ac.fetch_many(["https://a.example/1"], session=ExplodingSession())
        self.assertEqual(len(outcomes), 1)
        self.assertIs(outcomes[0].status, FetchStatus.FETCH_BLOCKED)

    def test_request_budget_is_enforced(self):
        """§9 单题 ≤16 次请求：超限显式拒绝，不静默截断。"""
        with self.assertRaises(ValueError):
            ac.fetch_many(["https://a.example/x"] * 17, session=FakeSession(_ok_html()))

    def test_serial_not_threaded(self):
        """§9 要求串行；断言实现里没有线程池。"""
        source = inspect.getsource(ac)
        self.assertNotIn("ThreadPool", source)
        self.assertNotIn("concurrent.futures", source)


class TestRecordMapping(unittest.TestCase):
    """10 / 11 / 17：映射到 Record、publisher_id、失败记录完整性。"""

    def _make_outcome(self, url: str = "https://www.bbc.co.uk/sport/1") -> ac.FetchOutcome:
        return ac.fetch(url, session=FakeSession(_ok_html(url)))

    def test_ok_requires_sufficient_text(self):
        record = ac.to_record(self._make_outcome(), raw_text="x" * 600)
        self.assertEqual(record.fetch_status, FetchStatus.OK.value)
        self.assertTrue(record.is_countable)

    def test_short_text_downgrades_to_extract_partial(self):
        """D-7：正文 <300 字符 → extract_partial。"""
        record = ac.to_record(self._make_outcome(), raw_text="short")
        self.assertEqual(record.fetch_status, FetchStatus.EXTRACT_PARTIAL.value)

    def test_no_extractor_never_claims_ok(self):
        """B1-2 未接抽取器：不得谎报 ok。"""
        record = ac.to_record(self._make_outcome())
        self.assertEqual(record.fetch_status, FetchStatus.EXTRACT_PARTIAL.value)
        self.assertEqual(record.raw_text, "")

    def test_publisher_id_comes_from_registry(self):
        record = ac.to_record(self._make_outcome("https://www.bbc.co.uk/sport/1"))
        self.assertEqual(record.publisher_id, "bbc.co.uk")

    def test_unknown_publisher_keeps_raw_host(self):
        """16：未知 Publisher 保留 unknown:<rawhost>。"""
        outcome = ac.fetch(
            "https://sport.example.co.za/x",
            session=FakeSession(_ok_html("https://sport.example.co.za/x")),
        )
        record = ac.to_record(outcome, raw_text="x" * 600)
        self.assertEqual(record.publisher_id, "unknown:sport.example.co.za")

    def test_alias_maps_to_same_publisher(self):
        """15：同一 Publisher 的别名映射到同一 publisher_id。"""
        a = ac.fetch("https://www.bbc.com/news", session=FakeSession(_ok_html("https://www.bbc.com/news")))
        b = ac.fetch("https://www.bbc.co.uk/news", session=FakeSession(_ok_html("https://www.bbc.co.uk/news")))
        self.assertEqual(ac.to_record(a).publisher_id, ac.to_record(b).publisher_id)

    def test_failed_record_is_complete(self):
        """17：失败 Record 必须是合法 Record，而不是被丢弃。"""
        outcome = ac.fetch("https://a.example/x", session=FakeSession(FakeResponse(403, {}, b"", "https://a.example/x")))
        record = ac.to_record(outcome)
        self.assertIsInstance(record, Record)
        self.assertEqual(record.fetch_status, FetchStatus.FETCH_BLOCKED.value)
        self.assertEqual(record.raw_text, "")
        self.assertEqual(record.url, "https://a.example/x")
        self.assertTrue(record.canonical_url)
        self.assertTrue(record.publisher_id)
        self.assertFalse(record.is_countable)

    def test_record_id_is_stable_per_url(self):
        first = ac.to_record(self._make_outcome())
        second = ac.to_record(self._make_outcome())
        self.assertEqual(first.record_id, second.record_id)
        self.assertTrue(first.record_id.startswith("rc_"))

    def test_record_id_differs_across_urls(self):
        a = ac.to_record(self._make_outcome("https://www.bbc.co.uk/a"))
        b = ac.to_record(self._make_outcome("https://www.bbc.co.uk/b"))
        self.assertNotEqual(a.record_id, b.record_id)

    def test_explicit_record_id_is_respected(self):
        record = ac.to_record(self._make_outcome(), record_id="r_custom")
        self.assertEqual(record.record_id, "r_custom")

    def test_canonical_url_strips_query_and_fragment(self):
        outcome = ac.fetch(
            "https://www.bbc.co.uk/x?utm=1#top",
            session=FakeSession(_ok_html("https://www.bbc.co.uk/x?utm=1#top")),
        )
        record = ac.to_record(outcome)
        self.assertEqual(record.canonical_url, "https://bbc.co.uk/x")

    def test_title_and_published_are_passed_through(self):
        record = ac.to_record(
            self._make_outcome(), raw_text="x" * 600, title="T", published="2026-11-09T10:00:00Z"
        )
        self.assertEqual(record.title, "T")
        self.assertTrue(record.published)

    def test_fetch_records_with_injected_extractor(self):
        """B1-3 的接入点：extractor 返回长正文 → ok。"""
        records = ac.fetch_records(
            ["https://www.bbc.co.uk/sport/1"],
            session=FakeSession(_ok_html()),
            extractor=lambda outcome: "正文" * 200,
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].fetch_status, FetchStatus.OK.value)
        self.assertEqual(records[0].publisher_id, "bbc.co.uk")

    def test_fetch_records_extractor_exception_is_contained(self):
        def boom(outcome):
            raise RuntimeError("extractor failed")

        records = ac.fetch_records(["https://www.bbc.co.uk/sport/1"], session=FakeSession(_ok_html()), extractor=boom)
        self.assertEqual(records[0].fetch_status, FetchStatus.EXTRACT_PARTIAL.value)

    def test_fetch_records_skips_extractor_on_failure(self):
        called = []
        ac.fetch_records(
            ["https://a.example/x"],
            session=FakeSession(FakeResponse(403, {}, b"", "https://a.example/x")),
            extractor=lambda outcome: called.append(outcome) or "text",
        )
        self.assertEqual(called, [])


class TestCanonicalizeUrl(unittest.TestCase):
    """URL 规范化与 T1 的行为等价（防止同一文章产生两种 canonical 形态）。"""

    URLS = (
        "https://www.bbc.co.uk/sport/1",
        "https://www.bbc.co.uk/sport/1/",
        "https://BBC.CO.UK/sport/1",
        "https://bbc.co.uk/a?b=1#c",
        "http://example.com",
        "https://example.com/path//",
        "https://sport.example.co.za/x",
    )

    def test_matches_input_handler(self):
        for url in self.URLS:
            with self.subTest(url=url):
                self.assertEqual(ac.canonicalize_url(url), input_handler.canonicalize_url(url))

    def test_matches_evidence_canonical_url(self):
        try:
            import evidence
        except Exception as exc:  # pragma: no cover
            raise unittest.SkipTest(f"evidence 不可导入：{exc}") from exc
        for url in self.URLS:
            with self.subTest(url=url):
                self.assertEqual(ac.canonicalize_url(url), evidence.canonical_url(url))

    def test_empty_input_returns_empty(self):
        self.assertEqual(ac.canonicalize_url(""), "")
        self.assertEqual(ac.canonicalize_url("   "), "")


class TestInputRobustness(unittest.TestCase):
    """异常输入：不抛异常，一律给出可解释的失败结果。"""

    def test_none(self):
        outcome = ac.fetch(None, session=FakeSession(_ok_html()))
        self.assertEqual(outcome.error_kind, "invalid_url")

    def test_empty_string(self):
        outcome = ac.fetch("", session=FakeSession(_ok_html()))
        self.assertEqual(outcome.error_kind, "invalid_url")

    def test_non_string(self):
        outcome = ac.fetch(123, session=FakeSession(_ok_html()))
        self.assertEqual(outcome.error_kind, "invalid_url")

    def test_bad_scheme(self):
        for url in ("ftp://a.example/x", "file:///etc/passwd", "javascript:alert(1)"):
            with self.subTest(url=url):
                outcome = ac.fetch(url, session=FakeSession(_ok_html()))
                self.assertEqual(outcome.error_kind, "invalid_url")

    def test_missing_host(self):
        outcome = ac.fetch("https:///only/path", session=FakeSession(_ok_html()))
        self.assertEqual(outcome.error_kind, "invalid_url")

    def test_invalid_url_never_touches_network(self):
        session = FakeSession(_ok_html())
        ac.fetch("ftp://a.example/x", session=session)
        self.assertEqual(session.calls, [])


class TestModuleConstraints(unittest.TestCase):
    """架构约束：不 import bot.py / evidence.py，不新增 FetchStatus 取值。"""

    @staticmethod
    def _imports() -> list[str]:
        lines = []
        for raw in inspect.getsource(ac).splitlines():
            stripped = raw.strip()
            if stripped.startswith(("import ", "from ")):
                lines.append(stripped)
        return lines

    def test_does_not_import_bot(self):
        self.assertFalse(any(line.split()[1].startswith("bot") for line in self._imports() if line.startswith("import ")))
        self.assertNotIn("import bot", inspect.getsource(ac))

    def test_does_not_import_evidence(self):
        for line in self._imports():
            with self.subTest(line=line):
                self.assertNotIn("evidence", line)

    def test_only_allowed_imports(self):
        allowed = (
            "from __future__",
            "import hashlib",
            "import time",
            "from dataclasses",
            "from datetime",
            "from typing",
            "from urllib.parse",
            "from .models",
            "from .publisher_registry",
            "import requests",  # 懒加载，仅 _default_session 内
            # B1-3 正文抽取：标准库 html.parser 是 §3.4 唯一可用的 HTML 解析能力
            "from html.parser",
            "import re",
        )
        for line in self._imports():
            with self.subTest(line=line):
                self.assertTrue(line.startswith(allowed), f"非预期导入：{line}")

    def test_extraction_uses_stdlib_only(self):
        """B1-3：抽取层不得引入第三方解析库（§4.5 第一轮不新增依赖）。"""
        source = inspect.getsource(ac)
        for forbidden in ("bs4", "lxml", "trafilatura", "readability", "html5lib"):
            with self.subTest(lib=forbidden):
                self.assertNotIn(f"import {forbidden}", source)
                self.assertNotIn(f"from {forbidden}", source)

    def test_fetch_status_values_unchanged(self):
        """18：FetchStatus 七值不得增删改。"""
        self.assertEqual(
            {status.value for status in FetchStatus},
            {
                "ok",
                "extract_partial",
                "fetch_blocked",
                "timeout",
                "PARSER_UNAVAILABLE",
                "unsupported_format",
                "manual_paste",
            },
        )

    def test_every_status_is_reachable(self):
        """本模块能产出的状态，必须是 FetchStatus 的合法值。"""
        produced = {
            FetchStatus.OK,
            FetchStatus.EXTRACT_PARTIAL,
            FetchStatus.FETCH_BLOCKED,
            FetchStatus.TIMEOUT,
            FetchStatus.PARSER_UNAVAILABLE,
            FetchStatus.UNSUPPORTED_FORMAT,
        }
        for status in produced:
            with self.subTest(status=status):
                self.assertIn(status.value, {s.value for s in FetchStatus})
        # manual_paste 由 B1-5 人工入口产生，本模块不得伪造
        self.assertNotIn("FetchStatus.MANUAL_PASTE", inspect.getsource(ac))


class TestRedirectPublisherIdentity(unittest.TestCase):
    """重定向后的发布者身份核查（A–F）。

    重点不是「重定向能不能跟」，而是**身份归属是否正确**：

    * ``Record.url`` 必须保留原始请求 URL（可引用、可追溯）；
    * ``Record.canonical_url`` 与 ``publisher_id`` 取**最终落地 URL**；
    * 重定向链完整记录在 ``FetchOutcome.redirects``；
    * 跨域到未知发布者时不得沿用原发布者身份。

    全部使用 Mock 响应，不通过真实网站制造重定向。
    """

    @staticmethod
    def _hop(url: str, code: int = 301) -> FakeResponse:
        return FakeResponse(code, {}, b"", url)

    def _fetch_redirect(self, original: str, hops: list[str], final: str, body: bytes = HTML_LONG):
        history = tuple(self._hop(url) for url in hops)
        response = FakeResponse(200, {"content-type": "text/html"}, body, final, history)
        return ac.fetch(original, session=FakeSession(response))

    # ---- A. 同域名路径重定向 -------------------------------------------

    def test_a_same_domain_path_redirect(self):
        outcome = self._fetch_redirect(
            "https://bbc.co.uk/old-path", ["https://bbc.co.uk/old-path"], "https://bbc.co.uk/new-path"
        )
        self.assertIs(outcome.status, FetchStatus.OK)
        self.assertEqual(outcome.url, "https://bbc.co.uk/old-path")
        self.assertEqual(outcome.final_url, "https://bbc.co.uk/new-path")
        self.assertEqual(
            outcome.redirects, ("https://bbc.co.uk/old-path", "https://bbc.co.uk/new-path")
        )
        record = ac.to_record(outcome, raw_text="x" * 600)
        self.assertEqual(record.url, "https://bbc.co.uk/old-path")
        self.assertEqual(record.canonical_url, "https://bbc.co.uk/new-path")
        self.assertEqual(record.publisher_id, "bbc.co.uk")

    # ---- B. 同一发布者的已核实别名重定向 --------------------------------

    def test_b_verified_alias_redirect_keeps_identity(self):
        """bbc.com → bbc.co.uk：注册表已核实为同一发布者（PA-3）。"""
        outcome = self._fetch_redirect(
            "https://www.bbc.com/news", ["https://www.bbc.com/news"], "https://www.bbc.co.uk/news"
        )
        record = ac.to_record(outcome, raw_text="x" * 600)
        self.assertEqual(record.publisher_id, "bbc.co.uk")
        # 与直接抓取任一域名得到的身份一致
        direct = ac.fetch("https://www.bbc.com/news", session=FakeSession(_ok_html("https://www.bbc.com/news")))
        self.assertEqual(record.publisher_id, ac.to_record(direct).publisher_id)

    # ---- C. 不同注册域名重定向 -----------------------------------------

    def test_c_cross_registrable_domain_redirect(self):
        outcome = self._fetch_redirect(
            "https://a.example/x", ["https://a.example/x"], "https://sport.example.co.za/y"
        )
        record = ac.to_record(outcome, raw_text="x" * 600)
        self.assertEqual(record.url, "https://a.example/x")
        self.assertEqual(record.canonical_url, "https://sport.example.co.za/y")
        self.assertEqual(record.publisher_id, "unknown:sport.example.co.za")

    def test_c_cross_domain_does_not_keep_original_publisher(self):
        """跨域后不得沿用原发布者身份。"""
        outcome = self._fetch_redirect(
            "https://bbc.co.uk/x", ["https://bbc.co.uk/x"], "https://premierleague.com/news"
        )
        record = ac.to_record(outcome, raw_text="x" * 600)
        self.assertEqual(record.publisher_id, "premierleague.com")
        self.assertNotEqual(record.publisher_id, "bbc.co.uk")

    # ---- D. 跳转到未知发布者 -------------------------------------------

    def test_d_redirect_to_unknown_publisher(self):
        outcome = self._fetch_redirect(
            "https://bbc.co.uk/x", ["https://bbc.co.uk/x"], "https://news.example.com.mx/story"
        )
        record = ac.to_record(outcome, raw_text="x" * 600)
        self.assertEqual(record.publisher_id, "unknown:news.example.com.mx")
        self.assertNotEqual(record.publisher_id, "bbc.co.uk")

    def test_d_unknown_publisher_ids_stay_distinct_after_redirect(self):
        """两个不同的未知落地域名必须得到两个不同 ID（§4.4 不合并）。"""
        a = ac.to_record(
            self._fetch_redirect("https://x.example/1", ["https://x.example/1"], "https://a.example.co.za/1"),
            raw_text="x" * 600,
        )
        b = ac.to_record(
            self._fetch_redirect("https://x.example/2", ["https://x.example/2"], "https://b.example.co.za/2"),
            raw_text="x" * 600,
        )
        self.assertNotEqual(a.publisher_id, b.publisher_id)

    # ---- E. 重定向失败 -------------------------------------------------

    def test_e_too_many_redirects_is_fetch_blocked(self):
        import requests

        exc = requests.exceptions.TooManyRedirects("Exceeded 5 redirects.")
        outcome = ac.fetch("https://bbc.co.uk/loop", session=FakeSession(exc=exc))
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "too_many_redirects")
        self.assertEqual(outcome.url, "https://bbc.co.uk/loop")
        self.assertEqual(outcome.final_url, "")

    def test_e_failed_redirect_still_produces_valid_record(self):
        import requests

        exc = requests.exceptions.TooManyRedirects("Exceeded 5 redirects.")
        outcome = ac.fetch("https://bbc.co.uk/loop", session=FakeSession(exc=exc))
        record = ac.to_record(outcome)
        self.assertIsInstance(record, Record)
        self.assertEqual(record.fetch_status, FetchStatus.FETCH_BLOCKED.value)
        self.assertEqual(record.url, "https://bbc.co.uk/loop")
        # 失败时退化为原始 URL 的发布者，而不是空
        self.assertEqual(record.publisher_id, "bbc.co.uk")
        self.assertFalse(record.is_countable)

    def test_e_unfollowed_redirect_when_disabled(self):
        """关闭跟随时，3xx 不落地 → 不得当成成功。"""
        response = FakeResponse(302, {"location": "https://bbc.co.uk/new"}, b"", "https://bbc.co.uk/old")
        outcome = ac.fetch("https://bbc.co.uk/old", session=FakeSession(response), allow_redirects=False)
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "unfollowed_redirect")
        self.assertEqual(outcome.http_status, 302)

    # ---- F. 重定向循环 -------------------------------------------------

    def test_f_redirect_loop_is_bounded(self):
        """循环由 requests 的 max_redirects 截断；本模块只负责把它记成失败。"""
        import requests

        exc = requests.exceptions.TooManyRedirects(
            "Exceeded 5 redirects: https://a.example/1 -> https://a.example/2 -> https://a.example/1"
        )
        outcome = ac.fetch("https://a.example/1", session=FakeSession(exc=exc))
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "too_many_redirects")

    def test_f_max_redirects_constant_is_five(self):
        self.assertEqual(ac.MAX_REDIRECTS, 5)

    def test_f_loop_in_history_does_not_change_identity(self):
        """历史链里出现重复 URL 时，身份仍只取最终落地域名。"""
        outcome = self._fetch_redirect(
            "https://a.example/1",
            ["https://a.example/1", "https://a.example/2", "https://a.example/1"],
            "https://bbc.co.uk/final",
        )
        record = ac.to_record(outcome, raw_text="x" * 600)
        self.assertEqual(record.publisher_id, "bbc.co.uk")
        self.assertEqual(len(outcome.redirects), 4)

    # ---- 边界：最终 URL 缺失 -------------------------------------------

    def test_missing_final_url_falls_back_to_original(self):
        """响应未给 url 时，退化到原始 URL，不产生空 publisher。"""
        response = FakeResponse(200, {"content-type": "text/html"}, HTML_LONG, "")
        outcome = ac.fetch("https://bbc.co.uk/x", session=FakeSession(response))
        self.assertEqual(outcome.final_url, "https://bbc.co.uk/x")
        record = ac.to_record(outcome, raw_text="x" * 600)
        self.assertEqual(record.publisher_id, "bbc.co.uk")

    def test_redirected_error_response_keeps_final_url(self):
        """重定向后落到 403：记录最终 URL 与链，但状态是失败。"""
        history = (self._hop("https://a.example/x"),)
        response = FakeResponse(403, {}, b"", "https://b.example/paywall", history)
        outcome = ac.fetch("https://a.example/x", session=FakeSession(response))
        self.assertIs(outcome.status, FetchStatus.FETCH_BLOCKED)
        self.assertEqual(outcome.error_kind, "http_403")
        self.assertEqual(outcome.final_url, "https://b.example/paywall")
        self.assertEqual(outcome.redirects, ("https://a.example/x", "https://b.example/paywall"))


# ---------------------------------------------------------------------------
# B1-3 正文抽取
# ---------------------------------------------------------------------------


def _para(n: int, seed: str = "Match report") -> str:
    """生成长度**恰好**为 ``n`` 的段落。

    含空格与标点，避免被「纯链接堆叠」规则误杀（该规则只对 <200 且
    空格 ≤2 的文本生效）。
    """
    unit = seed + " "
    text = (unit * (n // len(unit) + 2))[:n]
    if text.endswith(" "):
        text = text[:-1] + "."
    return text


def _page(
    paragraphs,
    *,
    title: str = "Page title",
    container: str = "article",
    inner: str = "",
) -> str:
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return (
        "<!doctype html><html><head><title>%s</title></head><body>"
        "<%s>%s%s</%s></body></html>" % (title, container, inner, body, container)
    )


def _html_outcome(
    html: str = "",
    *,
    url: str = "https://www.bbc.com/sport/football/articles/c1",
    final_url: str = "",
    mime: str = "text/html",
    charset: str = "utf-8",
    status: FetchStatus = FetchStatus.OK,
    detected_format: str = "html",
    body: bytes | None = None,
) -> ac.FetchOutcome:
    raw = body if body is not None else html.encode("utf-8")
    return ac.FetchOutcome(
        url=url,
        final_url=final_url,
        status=status,
        http_status=200,
        content_type=f"{mime}; charset={charset}",
        mime=mime,
        charset=charset,
        body=raw,
        content_length=len(raw),
        detected_format=detected_format,
        fetched_at="2026-11-10T00:00:00+00:00",
    )


class TestExtractionBasics(unittest.TestCase):
    """1–3：正常新闻正文、官方页面、不同 HTML 结构。"""

    def test_normal_news_article_is_extracted(self):
        paras = [_para(200, "Tottenham"), _para(180, "Bogle"), _para(160, "Referee")]
        outcome = _html_outcome(_page(paras))
        result = ac.extract_article(outcome)
        self.assertEqual(result.paragraph_count, 3)
        self.assertEqual(result.char_count, 540)
        self.assertEqual(result.text, "\n\n".join(paras))
        self.assertIn("Tottenham", result.text)
        self.assertEqual(result.reason, "")

    def test_official_page_article_is_extracted(self):
        paras = [_para(220, "The FA"), _para(210, "Competition"), _para(190, "Clubs")]
        outcome = _html_outcome(
            _page(paras, container="main", title="Emirates FA Cup"),
            url="https://www.thefa.com/news/2026/aug/03/cup",
        )
        result = ac.extract_article(outcome)
        self.assertEqual(result.paragraph_count, 3)
        self.assertIn("The FA", result.text)
        self.assertEqual(result.container_tag, "main")

    def test_different_html_structures_all_extract(self):
        paras = [_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")]
        body = "".join(f"<p>{p}</p>" for p in paras)
        variants = {
            "article": f"<article>{body}</article>",
            "main": f"<main>{body}</main>",
            "nested-div": f"<div><div><div>{body}</div></div></div>",
            "section": f"<section><div>{body}</div></section>",
        }
        for name, fragment in variants.items():
            with self.subTest(structure=name):
                html = f"<!doctype html><html><body>{fragment}</body></html>"
                result = ac.extract_article(_html_outcome(html))
                self.assertEqual(result.paragraph_count, 3, name)
                self.assertEqual(result.char_count, 600, name)

    def test_container_prefers_article_inside_wrapping_div(self):
        """外层 div 含大量导航链接时，仍应选中内层 <article>。"""
        nav = "".join(f"<p><a href='/s{i}'>Section {i} link text here</a></p>" for i in range(30))
        article = "".join(f"<p>{_para(200, 'Body')}</p>" for _ in range(3))
        html = f"<!doctype html><html><body><div>{nav}<article>{article}</article></div></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.container_tag, "article")
        self.assertEqual(result.paragraph_count, 3)

    def test_extract_text_returns_body_not_html(self):
        paras = [_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")]
        text = ac.extract_text(_html_outcome(_page(paras)))
        self.assertNotIn("<p>", text)
        self.assertNotIn("<article>", text)
        self.assertIn("Alpha", text)


class TestExtractionFiltering(unittest.TestCase):
    """4–8：导航栏、广告、推荐、页脚、登录提示过滤。"""

    def test_navigation_inside_container_is_filtered(self):
        nav = "<nav>" + "".join(f"<p><a href='/{i}'>Nav item number {i}</a></p>" for i in range(20)) + "</nav>"
        body = "".join(f"<p>{_para(200, 'Body')}</p>" for _ in range(3))
        html = f"<!doctype html><html><body><article>{nav}{body}</article></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.paragraph_count, 3)
        self.assertNotIn("Nav item number", result.text)

    def test_advertisement_paragraphs_are_filtered(self):
        body = "".join(f"<p>{_para(200, 'Body')}</p>" for _ in range(3))
        ads = "<p>Advertisement</p><p>Advert: buy now with our special offer today</p>"
        html = f"<!doctype html><html><body><article>{ads}{body}</article></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertNotIn("Advertisement", result.text)
        self.assertNotIn("Advert:", result.text)

    def test_related_articles_are_filtered(self):
        body = "".join(f"<p>{_para(200, 'Body')}</p>" for _ in range(3))
        rel = "<p>Read more: the full story of the transfer window</p>"
        html = f"<!doctype html><html><body><article>{body}{rel}</article></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertNotIn("Read more", result.text)

    def test_footer_is_filtered(self):
        body = "".join(f"<p>{_para(200, 'Body')}</p>" for _ in range(3))
        foot = "<footer><p>Copyright 2026 Example Media. All rights reserved.</p></footer>"
        html = f"<!doctype html><html><body><article>{body}</article>{foot}</body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertNotIn("All rights reserved", result.text)

    def test_login_prompt_is_filtered(self):
        body = "".join(f"<p>{_para(200, 'Body')}</p>" for _ in range(3))
        login = (
            "<p>Log in to your account to continue reading this article and get "
            "unlimited access to all of our journalism.</p>"
        )
        html = f"<!doctype html><html><body><article>{login}{body}</article></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertNotIn("Log in", result.text)
        self.assertEqual(result.paragraph_count, 3)

    def test_long_real_paragraph_containing_signup_word_is_kept(self):
        """长正文里出现 'sign up' 不得被误杀（长度豁免）。"""
        long_text = _para(400, "Body") + " sign up for the newsletter"
        paras = [long_text, _para(200, "Beta"), _para(200, "Gamma")]
        result = ac.extract_article(_html_outcome(_page(paras)))
        self.assertEqual(result.paragraph_count, 3)
        self.assertIn("sign up for the newsletter", result.text)

    def test_link_soup_paragraph_is_filtered(self):
        soup = "<p><a href='/a'>One</a><a href='/b'>Two</a><a href='/c'>Three</a></p>"
        body = "".join(f"<p>{_para(200, 'Body')}</p>" for _ in range(3))
        html = f"<!doctype html><html><body><article>{soup}{body}</article></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertNotIn("OneTwo", result.text)


class TestExtractionEncoding(unittest.TestCase):
    """9–11：HTML 实体、UTF-8、未知字符集回退。"""

    def test_html_entities_are_decoded(self):
        paras = [
            "Tottenham &amp; Leeds said the referee&#39;s decision was wrong &mdash; here is why it matters.",
            _para(200, "Beta"),
            _para(200, "Gamma"),
        ]
        result = ac.extract_article(_html_outcome(_page(paras)))
        self.assertIn("Tottenham & Leeds", result.text)
        self.assertIn("referee's decision", result.text)
        self.assertIn("—", result.text)
        self.assertNotIn("&amp;", result.text)

    def test_nbsp_is_normalized_to_space(self):
        paras = ["Alpha&nbsp;Beta " + _para(190, "Body"), _para(200, "Beta"), _para(200, "Gamma")]
        result = ac.extract_article(_html_outcome(_page(paras)))
        self.assertIn("Alpha Beta", result.text)
        self.assertNotIn("\u00a0", result.text)

    def test_utf8_chinese_text(self):
        paras = ["英超联赛官方宣布本轮比赛改期举行，" + "详细说明。" * 10,
                 "俱乐部方面表示理解并接受这一决定，" + "后续安排另行通知。" * 8,
                 "球迷组织则要求公开更多细节，" + "以便安排出行计划。" * 9]
        html = f"<!doctype html><html><body><article>{''.join(f'<p>{p}</p>' for p in paras)}</article></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.paragraph_count, 3)
        self.assertIn("英超联赛官方宣布", result.text)

    def test_unknown_charset_falls_back_to_utf8(self):
        html = _page([_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")])
        outcome = _html_outcome(
            charset="x-unknown-charset",
            body=html.encode("utf-8"),
        )
        result = ac.extract_article(outcome)
        self.assertEqual(result.paragraph_count, 3)
        self.assertIn("Alpha", result.text)


class TestExtractionDegenerate(unittest.TestCase):
    """12–15：空 HTML、不完整 HTML、非 HTML、PDF。"""

    def test_empty_body_yields_empty_result(self):
        result = ac.extract_article(_html_outcome(body=b""))
        self.assertEqual(result.reason, "empty_body")
        self.assertEqual(result.text, "")
        self.assertTrue(result.is_empty)

    def test_whitespace_only_html_yields_empty_result(self):
        result = ac.extract_article(_html_outcome("   \n\t  "))
        self.assertEqual(result.reason, "empty_body")
        self.assertEqual(result.text, "")

    def test_incomplete_html_is_tolerated(self):
        html = (
            "<html><body><article>"
            f"<p>{_para(200, 'Alpha')}"
            f"<p>{_para(200, 'Beta')}"
            f"<p>{_para(200, 'Gamma')}"
        )
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.paragraph_count, 3)
        self.assertIn("Alpha", result.text)

    def test_stray_end_tags_do_not_break_extraction(self):
        html = "</div></span></p><article>" + "".join(
            f"<p>{_para(200, 'Body')}</p>" for _ in range(3)
        ) + "</article></div></div>"
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.paragraph_count, 3)

    def test_non_html_mime_is_not_extracted(self):
        outcome = _html_outcome(
            '{"title": "json"}',
            mime="application/json",
            status=FetchStatus.UNSUPPORTED_FORMAT,
            detected_format="json",
        )
        result = ac.extract_article(outcome)
        self.assertEqual(result.reason, "non_html")
        self.assertEqual(result.text, "")

    def test_pdf_is_not_extracted(self):
        outcome = _html_outcome(
            body=b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n",
            mime="application/pdf",
            status=FetchStatus.PARSER_UNAVAILABLE,
            detected_format="pdf",
        )
        result = ac.extract_article(outcome)
        self.assertEqual(result.reason, "pdf")
        self.assertEqual(result.text, "")
        self.assertEqual(result.paragraphs, ())

    def test_html_without_paragraphs_yields_no_container(self):
        html = "<html><body><div><span>no paragraphs at all here</span></div></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.reason, "no_container")
        self.assertEqual(result.text, "")

    def test_js_rendered_page_does_not_fake_success(self):
        """只有脚本外壳、没有服务端正文的页面必须诚实返回空。"""
        html = (
            "<!doctype html><html><head><title>Latest News</title></head><body>"
            "<div id='app'></div><script>window.__DATA__={}</script></body></html>"
        )
        outcome = _html_outcome(html, url="https://www.premierleague.com/en/news")
        result = ac.extract_article(outcome)
        self.assertEqual(result.text, "")
        record = ac.to_record(outcome, raw_text=result.text, title=result.title)
        self.assertEqual(record.fetch_status, "extract_partial")
        self.assertNotEqual(record.fetch_status, "ok")


class TestExtractionMetadata(unittest.TestCase):
    """16–17：标题与发布时间提取。"""

    def test_title_from_h1(self):
        html = (
            "<html><head><title>Fallback title</title></head><body><article>"
            "<h1>Real headline about the match</h1>"
            f"<p>{_para(200, 'Body')}</p><p>{_para(200, 'Beta')}</p><p>{_para(200, 'Gamma')}</p>"
            "</article></body></html>"
        )
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.title, "Real headline about the match")

    def test_title_falls_back_to_document_title_without_site_suffix(self):
        html = (
            "<html><head><title>Match report: Leeds 1-0 Spurs - BBC Sport</title></head><body>"
            f"<article><p>{_para(200, 'Body')}</p><p>{_para(200, 'Beta')}</p><p>{_para(200, 'Gamma')}</p></article>"
            "</body></html>"
        )
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.title, "Match report: Leeds 1-0 Spurs")

    def test_published_from_meta(self):
        html = (
            "<html><head><meta property='article:published_time' content='2026-11-09T21:54:17Z'>"
            "</head><body><article>"
            f"<p>{_para(200, 'Body')}</p><p>{_para(200, 'Beta')}</p><p>{_para(200, 'Gamma')}</p>"
            "</article></body></html>"
        )
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.published, "2026-11-09T21:54:17+00:00")

    def test_published_from_time_element(self):
        html = (
            "<html><body><article><time datetime='2026-11-07T16:35:26Z'>7 Nov 2026</time>"
            f"<p>{_para(200, 'Body')}</p><p>{_para(200, 'Beta')}</p><p>{_para(200, 'Gamma')}</p>"
            "</article></body></html>"
        )
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.published, "2026-11-07T16:35:26+00:00")

    def test_published_from_json_ld(self):
        html = (
            '<html><body><script type="application/ld+json">'
            '{"@type":"NewsArticle","datePublished":"2026-10-13T10:13:34Z"}</script>'
            "<article>"
            f"<p>{_para(200, 'Body')}</p><p>{_para(200, 'Beta')}</p><p>{_para(200, 'Gamma')}</p>"
            "</article></body></html>"
        )
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.published, "2026-10-13T10:13:34+00:00")

    def test_published_is_none_when_absent(self):
        result = ac.extract_article(
            _html_outcome(_page([_para(200, "Body"), _para(200, "Beta"), _para(200, "Gamma")]))
        )
        self.assertIsNone(result.published)

    def test_unparseable_published_is_kept_raw(self):
        html = (
            "<html><body><article><time datetime='not-a-date'>x</time>"
            f"<p>{_para(200, 'Body')}</p><p>{_para(200, 'Beta')}</p><p>{_para(200, 'Gamma')}</p>"
            "</article></body></html>"
        )
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.published, "not-a-date")


class TestDualThreshold(unittest.TestCase):
    """18–23：300 状态门槛与 500 质量门槛严格分离。"""

    def _record(self, n: int):
        outcome = _html_outcome("<html></html>")
        return ac.to_record(outcome, raw_text=_para(n))

    def test_299_chars_is_extract_partial(self):
        self.assertEqual(self._record(299).fetch_status, "extract_partial")

    def test_300_chars_is_ok(self):
        self.assertEqual(self._record(300).fetch_status, "ok")

    def test_400_chars_is_ok_but_fails_gate(self):
        """400 字符：状态 ok，但质量门槛不通过——两个判断必须独立。"""
        outcome = _html_outcome("<html></html>")
        record = ac.to_record(outcome, raw_text=_para(400))
        self.assertEqual(record.fetch_status, "ok")

        html = _page([_para(400)])
        gate = ac.evaluate_extraction(_html_outcome(html))
        self.assertEqual(gate.char_count, 400)
        self.assertTrue(gate.meets_chars is False)
        self.assertFalse(gate.passed)

    def test_499_chars_fails_gate(self):
        html = _page([_para(499, "Body")])
        gate = ac.evaluate_extraction(_html_outcome(html))
        self.assertEqual(gate.char_count, 499)
        self.assertFalse(gate.meets_chars)
        self.assertFalse(gate.passed)

    def test_500_chars_single_paragraph_fails_paragraph_rule(self):
        html = _page([_para(500, "Body")])
        gate = ac.evaluate_extraction(_html_outcome(html))
        self.assertEqual(gate.char_count, 500)
        self.assertEqual(gate.paragraph_count, 1)
        self.assertTrue(gate.meets_chars)
        self.assertFalse(gate.meets_paragraphs)
        self.assertFalse(gate.passed)

    def test_500_chars_three_paragraphs_passes(self):
        paras = [_para(167, "Alpha"), _para(167, "Beta"), _para(166, "Gamma")]
        gate = ac.evaluate_extraction(_html_outcome(_page(paras)))
        self.assertEqual(gate.char_count, 500)
        self.assertEqual(gate.paragraph_count, 3)
        self.assertTrue(gate.passed)

    def test_over_500_chars_but_two_paragraphs_fails(self):
        paras = [_para(300, "Alpha"), _para(300, "Beta")]
        gate = ac.evaluate_extraction(_html_outcome(_page(paras)))
        self.assertEqual(gate.char_count, 600)
        self.assertEqual(gate.paragraph_count, 2)
        self.assertTrue(gate.meets_chars)
        self.assertFalse(gate.meets_paragraphs)
        self.assertFalse(gate.passed)

    def test_navigation_and_ads_only_yields_empty(self):
        nav = "".join(f"<p><a href='/{i}'>Navigation link number {i} text</a></p>" for i in range(20))
        ads = "<p>Advertisement</p><p>Subscribe to our newsletter today</p>"
        html = f"<!doctype html><html><body><article>{nav}{ads}</article></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.text, "")
        gate = ac.evaluate_extraction(_html_outcome(html))
        self.assertFalse(gate.passed)
        self.assertEqual(gate.char_count, 0)

    def test_login_prompts_only_yields_empty(self):
        login = (
            "<p>Log in to your account to continue reading this article and get unlimited access.</p>"
            "<p>Sign in to continue reading the rest of this premium article today.</p>"
        )
        html = f"<!doctype html><html><body><article>{login}</article></body></html>"
        result = ac.extract_article(_html_outcome(html))
        self.assertEqual(result.text, "")
        self.assertFalse(ac.evaluate_extraction(_html_outcome(html)).passed)

    def test_empty_body_fails_gate(self):
        gate = ac.evaluate_extraction(_html_outcome(body=b""))
        self.assertFalse(gate.passed)
        self.assertEqual(gate.char_count, 0)
        self.assertEqual(gate.paragraph_count, 0)
        self.assertEqual(gate.span, "")

    def test_gate_exposes_three_independent_flags(self):
        paras = [_para(167, "Alpha"), _para(167, "Beta"), _para(166, "Gamma")]
        gate = ac.evaluate_extraction(_html_outcome(_page(paras)))
        self.assertIsInstance(gate.meets_chars, bool)
        self.assertIsInstance(gate.meets_paragraphs, bool)
        self.assertIsInstance(gate.meets_span, bool)
        self.assertTrue(gate.span)
        self.assertGreaterEqual(len(gate.span), ac.SPAN_MIN_CHARS)

    def test_span_is_substring_of_detagged_text(self):
        """§4.2 第 3 条：≥80 字符片段必须能在去标签原文中找到。"""
        paras = [_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")]
        html = _page(paras)
        outcome = _html_outcome(html)
        gate = ac.evaluate_extraction(outcome)
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()
        self.assertIn(gate.span, plain)

    def test_status_threshold_and_gate_threshold_constants_differ(self):
        self.assertEqual(ac.MIN_ARTICLE_CHARS, 300)
        self.assertEqual(ac.GATE_MIN_CHARS, 500)
        self.assertEqual(ac.GATE_MIN_PARAGRAPHS, 3)
        self.assertNotEqual(ac.MIN_ARTICLE_CHARS, ac.GATE_MIN_CHARS)


class TestFetchArticlesIntegration(unittest.TestCase):
    """24：最终 Record 保留原始 URL、Publisher ID、状态与元数据。"""

    def _session(self, mapping):
        class RoutingSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append(url)
                item = mapping[url]
                if isinstance(item, BaseException):
                    raise item
                return item

        return RoutingSession()

    def test_records_preserve_url_publisher_and_status(self):
        good = _page([_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")])
        urls = [
            "https://www.bbc.com/sport/football/articles/c1",
            "https://www.thefa.com/news/2026/aug/03/cup",
        ]
        session = self._session(
            {
                urls[0]: FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, good.encode(), urls[0]),
                urls[1]: FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, good.encode(), urls[1]),
            }
        )
        records = ac.fetch_articles(urls, session=session)
        self.assertEqual(len(records), 2)
        self.assertEqual([r.url for r in records], urls)
        # PA-1：bbc.com 是 bbc.co.uk 的已核实别名，规范 ID 一律为 bbc.co.uk
        self.assertEqual(records[0].publisher_id, "bbc.co.uk")
        self.assertEqual(records[1].publisher_id, "thefa.com")
        self.assertEqual(records[0].fetch_status, "ok")
        self.assertIn("Alpha", records[0].raw_text)
        self.assertEqual(records[0].content_type, "text/html; charset=utf-8")

    def test_redirect_uses_final_url_for_publisher_but_keeps_original_url(self):
        good = _page([_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")])
        original = "https://www.bbc.co.uk/sport/football/articles/c1"
        final = "https://www.thefa.com/news/2026/aug/03/cup"
        response = FakeResponse(
            200,
            {"content-type": "text/html; charset=utf-8"},
            good.encode(),
            final,
            history=(type("H", (), {"url": original})(),),
        )
        records = ac.fetch_articles([original], session=self._session({original: response}))
        self.assertEqual(records[0].url, original)
        self.assertEqual(records[0].publisher_id, "thefa.com")
        # canonical_url 由 canonicalize_url 规整（去 www.、去尾斜杠等）
        self.assertEqual(records[0].canonical_url, ac.canonicalize_url(final))

    def test_unknown_publisher_uses_unknown_prefix(self):
        good = _page([_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")])
        url = "https://sport.example.co.za/a"
        response = FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, good.encode(), url)
        records = ac.fetch_articles([url], session=self._session({url: response}))
        self.assertEqual(records[0].publisher_id, "unknown:sport.example.co.za")

    def test_single_page_failure_does_not_abort_batch(self):
        good = _page([_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")])
        ok_url = "https://www.bbc.com/sport/football/articles/c1"
        bad_url = "https://www.bbc.com/sport/football/articles/c2"
        session = self._session(
            {
                ok_url: FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, good.encode(), ok_url),
                bad_url: FakeResponse(500, {"content-type": "text/html"}, b"error", bad_url),
            }
        )
        records = ac.fetch_articles([ok_url, bad_url], session=session)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].fetch_status, "ok")
        self.assertEqual(records[1].fetch_status, "fetch_blocked")

    def test_extraction_exception_isolated_per_page(self):
        """单页抽取抛异常只影响该条，其余照常产出。"""
        good = _page([_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")])
        ok_url = "https://www.bbc.com/sport/football/articles/c1"
        boom_url = "https://www.bbc.com/sport/football/articles/c2"
        session = self._session(
            {
                ok_url: FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, good.encode(), ok_url),
                boom_url: FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, good.encode(), boom_url),
            }
        )
        real = ac.extract_article

        def flaky(outcome):
            if outcome.url == boom_url:
                raise RuntimeError("抽取器内部错误")
            return real(outcome)

        with mock.patch.object(ac, "extract_article", side_effect=flaky):
            records = ac.fetch_articles([ok_url, boom_url], session=session)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].fetch_status, "ok")
        self.assertEqual(records[1].fetch_status, "extract_partial")
        self.assertEqual(records[1].raw_text, "")

    def test_pdf_keeps_parser_unavailable_status(self):
        url = "https://www.thefa.com/~/media/rules.pdf"
        response = FakeResponse(200, {"content-type": "application/pdf"}, b"%PDF-1.7\n...", url)
        records = ac.fetch_articles([url], session=self._session({url: response}))
        self.assertEqual(records[0].fetch_status, "PARSER_UNAVAILABLE")
        self.assertEqual(records[0].raw_text, "")

    def test_title_and_published_flow_into_record(self):
        html = (
            "<html><head><meta property='article:published_time' content='2026-11-09T21:54:17Z'>"
            "</head><body><article><h1>Headline here</h1>"
            f"<p>{_para(200, 'Alpha')}</p><p>{_para(200, 'Beta')}</p><p>{_para(200, 'Gamma')}</p>"
            "</article></body></html>"
        )
        url = "https://www.bbc.com/sport/football/articles/c1"
        session = self._session(
            {url: FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, html.encode(), url)}
        )
        records = ac.fetch_articles([url], session=session)
        self.assertEqual(records[0].title, "Headline here")
        # T1 的 Record 会把时间统一规整到 TZ_CN（+08:00），抽取层不改这个行为
        self.assertEqual(records[0].published, "2026-11-10T05:54:17+08:00")

    def test_fetch_articles_does_not_require_title_map(self):
        """D-B1-3-3：调用方不得被要求预先准备 titles 字典。"""
        good = _page([_para(200, "Alpha"), _para(200, "Beta"), _para(200, "Gamma")])
        url = "https://www.bbc.com/sport/football/articles/c1"
        session = self._session(
            {url: FakeResponse(200, {"content-type": "text/html; charset=utf-8"}, good.encode(), url)}
        )
        records = ac.fetch_articles([url], session=session)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].title, "Page title")


@unittest.skipUnless(NETWORK_ENABLED, "网络测试未启用（设置 TV_INCLUDE_NETWORK=1 开启）")
class TestRealNetwork(unittest.TestCase):
    """真实网络实测。默认跳过；由项目负责人显式开启。

    仅 2 个请求，遵守 §6「不得重复请求无关页面」。
    """

    def test_real_news_page(self):
        outcome = ac.fetch("https://www.bbc.co.uk/sport/football")
        self.assertIs(outcome.status, FetchStatus.OK)
        self.assertEqual(outcome.http_status, 200)
        self.assertGreater(outcome.content_length, 0)
        record = ac.to_record(outcome, raw_text="x" * 600)
        self.assertEqual(record.publisher_id, "bbc.co.uk")

    def test_real_pdf_is_parser_unavailable(self):
        outcome = ac.fetch(
            "https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf"
        )
        self.assertIs(outcome.status, FetchStatus.PARSER_UNAVAILABLE)
        self.assertEqual(outcome.detected_format, "pdf")


if __name__ == "__main__":
    unittest.main(verbosity=2)
