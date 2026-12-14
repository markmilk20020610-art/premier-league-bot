"""T2 · B1-1：发布者注册与规范化测试。

覆盖两套依据：

* ``DESIGN_V2_1_2_1`` §4.6 的 **PA-1–PA-4 / PS-1–PS-6**（10 项，V2.1.2.2
  第 787 行确认「继承，未改」）；
* ``IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL`` §5 T2 验收标准 ⑦
  （``sport.example.co.za`` → ``unknown:*`` 而非 ``co.za``）。

全部离线、无网络、无第三方依赖。
"""

from __future__ import annotations

import dataclasses
import inspect
import unittest

from tools.topic_verifier import publisher_registry as pr


class TestPublisherAliasEquivalence(unittest.TestCase):
    """PA-1–PA-4：同一发布者的不同写法必须归并，不同发布者不得误并。"""

    def test_pa1_www_prefix_does_not_change_publisher_id(self):
        """PA-1：``www.bbc.co.uk`` 与 ``bbc.co.uk`` 是同一 publisher_id。"""
        with_www = pr.normalize_publisher("https://www.bbc.co.uk/news/1")
        without = pr.normalize_publisher("https://bbc.co.uk/news/1")
        self.assertEqual(with_www.publisher_id, without.publisher_id)
        self.assertEqual(with_www.publisher_id, "bbc.co.uk")
        self.assertIs(with_www.status, pr.PublisherStatus.SUPPORTED)

    def test_pa1_bare_host_without_scheme_also_normalizes(self):
        """PA-1 补充：无 scheme 的裸主机名同样可识别（设计用例即此形态）。"""
        self.assertEqual(pr.normalize_publisher("www.bbc.co.uk").publisher_id, "bbc.co.uk")
        self.assertEqual(pr.normalize_publisher("bbc.co.uk").publisher_id, "bbc.co.uk")

    def test_pa2_subdomain_collapses_to_registrable_domain(self):
        """PA-2：``sport.skysports.com`` 与 ``skysports.com`` 同一 publisher_id。"""
        deep = pr.normalize_publisher("https://sport.skysports.com/article")
        shallow = pr.normalize_publisher("https://skysports.com/article")
        self.assertEqual(deep.publisher_id, "skysports.com")
        self.assertEqual(deep.publisher_id, shallow.publisher_id)

    def test_pa3_cross_domain_aliases_share_one_publisher_id(self):
        """PA-3：``bbc.co.uk`` 与 ``bbc.com`` 经注册表归并为同一 ID。

        设计原文写 ``publisher_id = pub_bbc``；本实现按 §4.3 第 8 步
        「``publisher_id = reg``」的域名口径统一，取规范域名 ``bbc.co.uk``。
        差异已在 B1-1 报告登记，此处断言的是「同一 ID」这一核心语义。
        """
        uk = pr.normalize_publisher("https://bbc.co.uk/news")
        com = pr.normalize_publisher("https://bbc.com/news")
        self.assertEqual(uk.publisher_id, com.publisher_id)
        self.assertEqual(uk.publisher_id, "bbc.co.uk")
        self.assertIsNot(uk.status, pr.PublisherStatus.UNKNOWN)

    def test_pa3_verified_aliases_contains_both_domains(self):
        """PA-3：``verified_aliases`` 必须同时含两个已核实域名。"""
        identity = pr.normalize_publisher("https://bbc.com/intl")
        self.assertEqual(set(identity.verified_aliases), {"bbc.co.uk", "bbc.com"})
        self.assertEqual(identity.matched_alias, "bbc.com")
        self.assertEqual(identity.display_name, "BBC")

    def test_pa4_same_parent_company_keeps_distinct_publisher_ids(self):
        """PA-4：同母公司旗下两家独立媒体，ID 必须不同、parent 必须相同。"""
        times = pr.normalize_publisher("https://thetimes.co.uk/a")
        sun = pr.normalize_publisher("https://thesun.co.uk/a")
        self.assertNotEqual(times.publisher_id, sun.publisher_id)
        self.assertEqual(times.parent_company_id, "news_uk")
        self.assertEqual(times.parent_company_id, sun.parent_company_id)


class TestSkyGroupIdentity(unittest.TestCase):
    """KL-B1-2-e：``sky.com`` 的显示名修正，且不得把 Sky News 与 Sky Sports 合并。

    裁决：``sky.com`` 的 ``display_name`` 由 ``Sky News`` 改为 ``Sky``——
    ``sky.com`` 是 Sky 集团主站，Sky News 只是其下的新闻品牌。
    ``publisher_id`` / ``domains`` / ``parent_company_id`` 均不得改变。
    """

    def test_sky_com_display_name_is_sky(self):
        identity = pr.normalize_publisher("https://sky.com/news")
        self.assertEqual(identity.display_name, "Sky")
        self.assertNotEqual(identity.display_name, "Sky News")

    def test_sky_com_publisher_id_unchanged(self):
        self.assertEqual(pr.normalize_publisher("https://sky.com/").publisher_id, "sky.com")

    def test_sky_com_domains_unchanged(self):
        entry = pr.lookup_publisher("sky.com")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.domains, ("sky.com",))
        self.assertEqual(pr.normalize_publisher("https://sky.com/x").verified_aliases, ("sky.com",))

    def test_sky_com_parent_unchanged(self):
        entry = pr.lookup_publisher("sky.com")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.parent_company_id, "sky_group")

    def test_sky_sports_display_name_unchanged(self):
        entry = pr.lookup_publisher("skysports.com")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.display_name, "Sky Sports")
        self.assertEqual(entry.publisher_id, "skysports.com")

    def test_sky_news_and_sky_sports_are_distinct_publishers(self):
        """同母公司 ≠ 同发布者：两家必须是两个不同的 publisher_id。"""
        news = pr.normalize_publisher("https://news.sky.com/story")
        sports = pr.normalize_publisher("https://www.skysports.com/football")
        self.assertEqual(news.publisher_id, "sky.com")
        self.assertEqual(sports.publisher_id, "skysports.com")
        self.assertNotEqual(news.publisher_id, sports.publisher_id)

    def test_sky_brands_share_parent_but_not_identity(self):
        news = pr.normalize_publisher("https://news.sky.com/story")
        sports = pr.normalize_publisher("https://skysports.com/football")
        self.assertEqual(news.parent_company_id, "sky_group")
        self.assertEqual(news.parent_company_id, sports.parent_company_id)
        self.assertNotEqual(news.publisher_id, sports.publisher_id)

    def test_news_sky_com_resolves_to_sky_com(self):
        """子域归并到可注册域名，属域名规则，与 display_name 无关。"""
        identity = pr.normalize_publisher("https://news.sky.com/story")
        self.assertEqual(identity.publisher_id, "sky.com")
        self.assertEqual(identity.registrable_domain, "sky.com")
        self.assertEqual(identity.matched_alias, "sky.com")

    def test_registry_shape_unchanged(self):
        """修正不得增删条目或域名。

        实测：**7 条登记 / 8 个域名**（BBC 一条占两个域名，其余各一）。
        注：B1-1 与 B1-2 报告正文曾误写为「9 个域名」，此处以代码为准锁定。
        """
        self.assertEqual(len(pr.registry_entries()), 7)
        self.assertEqual(len(pr.PUBLISHER_ALIAS_REGISTRY), 8)
        self.assertEqual(
            set(pr.PUBLISHER_ALIAS_REGISTRY),
            {
                "bbc.co.uk",
                "bbc.com",
                "thetimes.co.uk",
                "thesun.co.uk",
                "skysports.com",
                "sky.com",
                "premierleague.com",
                "thefa.com",
            },
        )


class TestPublicSuffixFailClosed(unittest.TestCase):
    """PS-1–PS-6：公共后缀必须 fail-closed，绝不能变成 publisher_id。"""

    def _assert_unknown_with_host(self, url: str, host: str) -> pr.PublisherIdentity:
        identity = pr.normalize_publisher(url)
        self.assertIs(identity.status, pr.PublisherStatus.UNKNOWN)
        self.assertEqual(identity.publisher_id, f"{pr.UNKNOWN_PUBLISHER_PREFIX}{host}")
        return identity

    def test_ps1_co_za(self):
        """PS-1：``sport.example.co.za`` → ``unknown:*``，断言 ``!= "co.za"``。"""
        identity = self._assert_unknown_with_host(
            "https://sport.example.co.za/story", "sport.example.co.za"
        )
        self.assertNotEqual(identity.publisher_id, "co.za")
        self.assertEqual(identity.reason, "bare_public_suffix")

    def test_ps2_com_mx(self):
        """PS-2：``news.example.com.mx`` → ``unknown:*``，断言 ``!= "com.mx"``。"""
        identity = self._assert_unknown_with_host(
            "https://news.example.com.mx/story", "news.example.com.mx"
        )
        self.assertNotEqual(identity.publisher_id, "com.mx")
        self.assertEqual(identity.reason, "bare_public_suffix")

    def test_ps3_co_in(self):
        """PS-3：``x.example.co.in`` → ``unknown:*``，断言 ``!= "co.in"``。"""
        identity = self._assert_unknown_with_host(
            "https://x.example.co.in/story", "x.example.co.in"
        )
        self.assertNotEqual(identity.publisher_id, "co.in")

    def test_ps4_com_sg(self):
        """PS-4：``y.example.com.sg`` → ``unknown:*``，断言 ``!= "com.sg"``。"""
        identity = self._assert_unknown_with_host(
            "https://y.example.com.sg/story", "y.example.com.sg"
        )
        self.assertNotEqual(identity.publisher_id, "com.sg")

    def test_ps5_two_co_za_sites_do_not_merge(self):
        """PS-5：两个不同 ``.co.za`` 站点必须是两个不同 ID（不触发 ML-6 合并）。"""
        a = pr.normalize_publisher("https://sport.example.co.za/a")
        b = pr.normalize_publisher("https://news.other.co.za/b")
        self.assertNotEqual(a.publisher_id, b.publisher_id)
        self.assertEqual(a.publisher_id, "unknown:sport.example.co.za")
        self.assertEqual(b.publisher_id, "unknown:news.other.co.za")

    def test_ps6_metadata_declares_partial_coverage(self):
        """PS-6：报告元数据必须显式声明 ``partial`` 覆盖度与后缀表版本。"""
        meta = pr.public_suffix_metadata()
        self.assertEqual(meta["coverage"], "partial")
        self.assertEqual(meta["source"], "local_static_list")
        self.assertEqual(meta["version"], "2026-11-09")
        self.assertEqual(meta["unsupported_behavior"], "FAIL_CLOSED")
        self.assertIn("co.za", meta["supported_suffixes"])
        self.assertEqual(len(meta["supported_suffixes"]), 14)

    def test_unlisted_second_level_suffix_is_caught_by_pattern(self):
        """§4.3 第 6 步：后缀表外的 ``co.th`` 也要被启发式拦住。"""
        identity = pr.normalize_publisher("https://a.example.co.th/x")
        self.assertEqual(identity.reason, "bare_second_level_suffix")
        self.assertEqual(identity.publisher_id, "unknown:a.example.co.th")
        self.assertNotEqual(identity.publisher_id, "co.th")

    def test_publisher_id_never_equals_bare_public_suffix(self):
        """设计 §7.6 验收标准 9：publisher_id 从不等于裸公共后缀。"""
        for suffix in sorted(pr.SUPPORTED_SUFFIXES):
            with self.subTest(suffix=suffix):
                identity = pr.normalize_publisher(f"https://a.example.{suffix}/x")
                self.assertNotEqual(identity.publisher_id, suffix)


class TestHostExtraction(unittest.TestCase):
    """主机名抽取的边界形态。"""

    def test_port_is_stripped(self):
        self.assertEqual(
            pr.normalize_publisher("https://www.bbc.co.uk:443/x").publisher_id, "bbc.co.uk"
        )

    def test_userinfo_is_stripped(self):
        self.assertEqual(
            pr.normalize_publisher("https://user:pw@bbc.co.uk/x").publisher_id, "bbc.co.uk"
        )

    def test_uppercase_is_lowered(self):
        self.assertEqual(
            pr.normalize_publisher("HTTPS://WWW.BBC.CO.UK/X").publisher_id, "bbc.co.uk"
        )

    def test_trailing_dot_is_stripped(self):
        self.assertEqual(
            pr.normalize_publisher("https://bbc.co.uk./x").publisher_id, "bbc.co.uk"
        )

    def test_protocol_relative_input(self):
        self.assertEqual(pr.normalize_publisher("//www.bbc.co.uk/x").publisher_id, "bbc.co.uk")

    def test_unregistered_publisher_uses_registrable_domain(self):
        """未登记的普通站点：直接取可注册域名（§4.3 第 8 步）。"""
        identity = pr.normalize_publisher("https://www.theguardian.com/football/1")
        self.assertEqual(identity.publisher_id, "theguardian.com")
        self.assertIs(identity.status, pr.PublisherStatus.SUPPORTED)
        self.assertEqual(identity.verified_aliases, ())


class TestInvalidInput(unittest.TestCase):
    """空值、非法值、异常类型：必须确定性拒绝，不得抛异常。"""

    def test_none(self):
        identity = pr.normalize_publisher(None)
        self.assertEqual(identity.reason, "empty_input")
        self.assertEqual(identity.publisher_id, "unknown:<empty>")

    def test_empty_string(self):
        self.assertEqual(pr.normalize_publisher("").reason, "empty_input")

    def test_whitespace_only(self):
        self.assertEqual(pr.normalize_publisher("   \t\n ").reason, "empty_input")

    def test_integer(self):
        identity = pr.normalize_publisher(123)  # type: ignore[arg-type]
        self.assertEqual(identity.reason, "invalid_type")
        self.assertIs(identity.status, pr.PublisherStatus.UNKNOWN)

    def test_bytes(self):
        identity = pr.normalize_publisher(b"https://bbc.co.uk")  # type: ignore[arg-type]
        self.assertEqual(identity.reason, "invalid_type")

    def test_list(self):
        identity = pr.normalize_publisher(["https://bbc.co.uk"])  # type: ignore[arg-type]
        self.assertEqual(identity.reason, "invalid_type")

    def test_string_with_spaces_is_invalid_host(self):
        identity = pr.normalize_publisher("not a url")
        self.assertEqual(identity.reason, "invalid_host")
        self.assertTrue(identity.publisher_id.startswith(pr.UNKNOWN_PUBLISHER_PREFIX))

    def test_url_without_host(self):
        identity = pr.normalize_publisher("https:///only/path")
        self.assertEqual(identity.reason, "empty_host")
        self.assertEqual(identity.publisher_id, "unknown:<no-host>")

    def test_single_label_host_has_no_registrable_domain(self):
        identity = pr.normalize_publisher("http://localhost:8000/x")
        self.assertEqual(identity.reason, "no_registrable_domain")
        self.assertEqual(identity.publisher_id, "unknown:localhost")


class TestUnknownSemantics(unittest.TestCase):
    """§4.4：UNKNOWN 必须逐 host 独立，且不可被当作可靠来源。"""

    def test_unknown_prefix_carries_original_host(self):
        identity = pr.normalize_publisher("https://a.example.co.za/x")
        self.assertTrue(identity.publisher_id.startswith(pr.UNKNOWN_PUBLISHER_PREFIX))
        self.assertIn(identity.host, identity.publisher_id)

    def test_distinct_unknown_hosts_have_distinct_ids(self):
        ids = {
            pr.publisher_id_for(f"https://{host}/x")
            for host in (
                "a.example.co.za",
                "b.example.co.za",
                "c.example.co.za",
            )
        }
        self.assertEqual(len(ids), 3)

    def test_unknown_is_not_reliable(self):
        identity = pr.normalize_publisher("https://sport.example.co.za/x")
        self.assertFalse(identity.qualifies_as_reliable)
        self.assertTrue(identity.is_unknown)

    def test_supported_is_reliable_flag(self):
        identity = pr.normalize_publisher("https://bbc.co.uk/x")
        self.assertTrue(identity.qualifies_as_reliable)
        self.assertFalse(identity.is_unknown)

    def test_unknown_reason_is_always_a_known_code(self):
        for value in (None, "", "https:///p", "not a url", "http://localhost/x",
                      "https://a.example.co.za/x", "https://a.example.co.th/x", 42):
            with self.subTest(value=value):
                identity = pr.normalize_publisher(value)  # type: ignore[arg-type]
                self.assertIn(identity.reason, pr.UNKNOWN_REASONS)

    def test_unknown_never_returns_registry_publisher_id(self):
        """未知输入不得被静默映射到任何已登记的发布者。"""
        registered = {entry.publisher_id for entry in pr.registry_entries()}
        for value in ("https://a.example.co.za/x", "https://a.example.co.th/x", "localhost"):
            with self.subTest(value=value):
                self.assertNotIn(pr.publisher_id_for(value), registered)


class TestDeterminism(unittest.TestCase):
    """纯函数：同一输入恒等结果，与调用顺序无关，无全局可变状态。"""

    _URLS = (
        "https://www.bbc.co.uk/a",
        "https://sport.example.co.za/b",
        "https://skysports.com/c",
        "https://thetimes.co.uk/d",
        "https://a.example.co.th/e",
    )

    def test_repeated_calls_are_identical(self):
        for url in self._URLS:
            with self.subTest(url=url):
                first = pr.normalize_publisher(url)
                for _ in range(20):
                    self.assertEqual(pr.normalize_publisher(url), first)

    def test_order_independence(self):
        forward = {u: pr.normalize_publisher(u) for u in self._URLS}
        backward = {u: pr.normalize_publisher(u) for u in reversed(self._URLS)}
        self.assertEqual(forward, backward)

    def test_result_is_frozen(self):
        identity = pr.normalize_publisher("https://bbc.co.uk/x")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            identity.publisher_id = "tampered"  # type: ignore[misc]

    def test_registry_is_read_only(self):
        with self.assertRaises(TypeError):
            pr.PUBLISHER_ALIAS_REGISTRY["evil.example"] = None  # type: ignore[index]

    def test_as_tuple_matches_design_signature(self):
        """§4.3 的三元组签名 ``(publisher_id, status, reason)``。"""
        self.assertEqual(
            pr.normalize_publisher("https://bbc.co.uk/x").as_tuple(),
            ("bbc.co.uk", "SUPPORTED", ""),
        )
        self.assertEqual(
            pr.normalize_publisher("https://sport.example.co.za/x").as_tuple(),
            ("unknown:sport.example.co.za", "UNKNOWN", "bare_public_suffix"),
        )

    def test_publisher_id_for_matches_normalize(self):
        for url in self._URLS:
            with self.subTest(url=url):
                self.assertEqual(
                    pr.publisher_id_for(url), pr.normalize_publisher(url).publisher_id
                )


class TestRegistryIntegrity(unittest.TestCase):
    """注册表自身的完整性：不得把公共后缀登记为发布者。"""

    def test_no_alias_is_a_public_suffix(self):
        for domain in pr.PUBLISHER_ALIAS_REGISTRY:
            with self.subTest(domain=domain):
                self.assertNotIn(domain, pr.SUPPORTED_SUFFIXES)
                self.assertIsNone(pr.BARE_SL_SUFFIX_PATTERN.match(domain))

    def test_every_alias_maps_to_a_non_empty_publisher(self):
        for domain, entry in pr.PUBLISHER_ALIAS_REGISTRY.items():
            with self.subTest(domain=domain):
                self.assertTrue(entry.publisher_id)
                self.assertTrue(entry.display_name)

    def test_publisher_id_is_one_of_its_own_domains(self):
        """域名口径：登记 ID 必须落在自己的域名集合内，避免出现无主 ID。"""
        for entry in pr.registry_entries():
            with self.subTest(publisher=entry.publisher_id):
                self.assertIn(entry.publisher_id, entry.domains)

    def test_no_two_entries_share_a_publisher_id(self):
        ids = [entry.publisher_id for entry in pr.registry_entries()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_lookup_is_case_insensitive_and_safe(self):
        self.assertIsNotNone(pr.lookup_publisher("BBC.CO.UK"))
        self.assertIsNone(pr.lookup_publisher("never-registered.example"))
        self.assertIsNone(pr.lookup_publisher(None))  # type: ignore[arg-type]

    def test_iter_aliases_covers_all_domains(self):
        pairs = dict(pr.iter_aliases())
        self.assertEqual(set(pairs), set(pr.PUBLISHER_ALIAS_REGISTRY))


class TestModuleConstraints(unittest.TestCase):
    """§6.3 L0 约束：仅标准库，无网络、无 AI、无第三方依赖。"""

    _FORBIDDEN = (
        "import requests",
        "import socket",
        "import http.client",
        "urllib.request",
        "import bs4",
        "import lxml",
        "import trafilatura",
        "import openai",
        "import telebot",
    )

    def test_source_has_no_forbidden_imports(self):
        source = inspect.getsource(pr)
        for token in self._FORBIDDEN:
            with self.subTest(token=token):
                self.assertNotIn(token, source)

    def test_module_imports_only_stdlib(self):
        source = inspect.getsource(pr)
        allowed_prefixes = (
            "from __future__",
            "import re",
            "from dataclasses",
            "from enum",
            "from types",
            "from typing",
            "from urllib.parse",
        )
        for line in source.splitlines():
            stripped = line.strip()
            if stripped.startswith(("import ", "from ")):
                with self.subTest(line=stripped):
                    self.assertTrue(
                        stripped.startswith(allowed_prefixes),
                        f"出现非预期导入：{stripped}",
                    )


class TestEvidenceEquivalence(unittest.TestCase):
    """防分叉守卫：本模块的域名抽取必须与 ``evidence.extract_domain`` 语义一致。

    §6.3 把 ``publisher_registry`` 列在 L0（仅标准库），因此不能直接 import
    ``evidence``；代价是后缀表被复制了一份。这组测试把两份实现锁在一起：
    任一侧改动都会立刻暴露，而不是等到 T4 才表现为静默归并错误。

    ``evidence`` 依赖仓库根目录的 ``sport_scope``，导入失败时跳过而非失败
    ——这是「只读守卫」，不构成对本模块可用性的依赖。
    """

    @staticmethod
    def _evidence():
        try:
            import evidence  # noqa: PLC0415 — 故意延迟导入，避免 L0 约束被破坏
        except Exception as exc:  # pragma: no cover - 环境缺依赖时跳过
            raise unittest.SkipTest(f"evidence 不可导入：{exc}") from exc
        return evidence

    def test_multi_label_suffixes_match_evidence(self):
        evidence = self._evidence()
        self.assertEqual(tuple(evidence._MULTI_LABEL_SUFFIXES), pr.MULTI_LABEL_SUFFIXES)

    def test_registrable_domain_matches_evidence_extract_domain(self):
        evidence = self._evidence()
        urls = (
            "https://www.bbc.co.uk/x",
            "https://sport.skysports.com/x",
            "https://sport.example.co.za/x",
            "https://news.example.com.mx/x",
            "https://x.example.co.in/x",
            "https://y.example.com.sg/x",
            "https://news.google.com/x",
            "https://premierleague.com/x",
        )
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(
                    pr._registrable_domain(pr._extract_host(url)),
                    evidence.extract_domain(url),
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
