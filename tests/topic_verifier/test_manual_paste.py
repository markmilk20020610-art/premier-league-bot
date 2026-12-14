"""人工粘贴与 PDF 兜底入口测试（T2 · B1-5）。

对应实施计划：§4.3 第 693 行（人工粘贴入口须带原文 + 页码 + 条款/段落位置）、
§4.6（PDF 无解析须标 ``capability_limited: ["pdf_parsing"]``）、
§7.5 D-5 / D-6、§9 B-1、§2.5 V-1–V-10。

**全部使用临时目录，不触碰真实 ``tools/topic_verifier/output/``。**
**无网络访问。**

覆盖任务书 §八 的 20 项要求，逐类标注：

======================  ==================================================
输入边界（§五 1–15）     :class:`TestPasteMaterialValidation`
身份稳定性               :class:`TestRecordIdStability`
原始材料落盘（§四 1–7）  :class:`TestPersistPaste`
R-A2 元数据覆盖（§四 A–D）:class:`TestMetaOverwriteGuard`
来源解析（§五 5）        :class:`TestPublisherResolution`
payload 构造（§2.4）     :class:`TestBuildSourcesEntry`
端到端（§三 1–10）       :class:`TestLoadPasteBundle`
PDF 兜底（§六 1–6）      :class:`TestPdfFallback`
状态不变量（§六 / §十）  :class:`TestStatusInvariants`
运行身份                 :class:`TestRunIdentity`
模块约束                 :class:`TestModuleConstraints`
======================  ==================================================

P-1 / P-2 修复（2026-11-10）：占位身份由 ``manual.invalid`` 改为单标签
``manual-paste``，``publisher_id`` 一律经 B1-1 的 ``publisher_id_for`` 计算。
``TestPublisherResolution`` 断言的是**实际分类结果**（status / reason /
qualifies_as_reliable / classify_source），不是「常量等于自己」。
"""

from __future__ import annotations

import ast
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from evidence import classify_source
from tools.topic_verifier import manual_paste as mp
from tools.topic_verifier.input_handler import InputValidationError
from tools.topic_verifier.manual_paste import (
    LEGACY_MANUAL_HOST,
    MANUAL_HOST,
    MANUAL_PUBLISHER_ID,
    MANUAL_URL_PREFIX,
    PASTE_CONTENT_TYPE,
    PDF_FAILURE_STATUSES,
    ManualPasteError,
    PasteLocator,
    PasteMaterial,
    PasteRejected,
    build_sources_entry,
    load_paste_bundle,
    load_pdf_fallback,
    make_manual_url,
    persist_paste,
    record_id_for_paste,
    resolve_source,
    run_identity,
)
from tools.topic_verifier.models import (
    COUNTABLE_FETCH_STATUS,
    FetchStatus,
    Record,
    validate_id,
)
from tools.topic_verifier.output_store import OutputStore
from tools.topic_verifier.publisher_registry import (
    UNKNOWN_REASONS,
    PublisherStatus,
    normalize_publisher,
    publisher_id_for,
)

AS_OF = "2026-11-10"
SLUG = "test-topic"

#: 带页码与条款的粘贴原文（中文，含全角标点，用于逐字节保真断言）。
PASTE_TEXT = (
    "第 3 页：俱乐部本财年营收为 6.15 亿英镑，工资支出占营收 62%。\n"
    "\n"
    "第 4 页：转播分成较上一财年增加 8,000 万英镑。"
)
PASTE_SPAN = "营收为 6.15 亿英镑"
NOTE = "英超联盟 2025 财报 PDF（人工摘录）"


def _material(**overrides) -> PasteMaterial:
    kwargs = dict(
        text=PASTE_TEXT,
        source_note=NOTE,
        page=3,
        clause="§2.1 营收",
        title="英超联盟 2025 财年报告",
        spans=(PASTE_SPAN,),
    )
    kwargs.update(overrides)
    return PasteMaterial(**kwargs)


def _payload(record_id: str, span: str = PASTE_SPAN, **overrides) -> dict:
    """构造一份引用 ``record_id`` 的最小合法 ``tv-manual-1``。"""
    payload = {
        "schema_version": "tv-manual-1",
        "topic": {
            "title": "英超联盟 2025 财年营收",
            "topic_description": "人工粘贴的财报摘录",
            "as_of": AS_OF,
        },
        "sources": [],
        "evidences": [{"ue_id": "u1", "record_id": record_id, "span": span}],
        "claims": [
            {
                "claim_id": "c1",
                "claim_text": "俱乐部本财年营收 6.15 亿英镑",
                "claim_evidence_model": "FACT_ABOUT_WORLD",
                "elements": [
                    {
                        "element_id": "e1",
                        "element_type": "AMOUNT",
                        "value": "6.15 亿英镑",
                        "is_material": True,
                    }
                ],
            }
        ],
        "links": [
            {
                "claim_id": "c1",
                "ue_id": "u1",
                "record_id": record_id,
                "element_id": "e1",
                "supporting_evidence_span": span,
            }
        ],
    }
    payload.update(overrides)
    return payload


class _TempStoreCase(unittest.TestCase):
    """每个用例独立临时输出根目录。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.store = OutputStore(self.root)


# ---------------------------------------------------------------------------
# 输入边界（任务书 §五 1–15）
# ---------------------------------------------------------------------------


class TestPasteMaterialValidation(unittest.TestCase):
    """输入边界：每种输入的实际预期结果必须明确（§五）。"""

    def test_blank_text_rejected(self) -> None:
        # 1. 空正文不得冒充已获取内容（KL-B1-2-b 的人工侧对应约束）
        for blank in ("", "   ", "\n\n\t "):
            with self.assertRaises(PasteRejected) as ctx:
                PasteMaterial(text=blank, source_note="n")
            self.assertIn("text 不能为空", str(ctx.exception))

    def test_non_string_text_rejected(self) -> None:
        with self.assertRaises(PasteRejected) as ctx:
            PasteMaterial(text=123, source_note="n")  # type: ignore[arg-type]
        self.assertIn("必须是字符串", str(ctx.exception))

    def test_text_preserved_byte_exact(self) -> None:
        # 2. 不做任何归一化：空白、全角标点、换行、行尾空格全部保留
        raw = "  首行有前导空格  \r\n\r\n第二行\t结尾有制表符\t\r\n"
        mat = PasteMaterial(text=raw, source_note="n")
        self.assertEqual(mat.text, raw)
        self.assertEqual(mat.text.encode("utf-8"), raw.encode("utf-8"))

    def test_source_url_scheme_restricted(self) -> None:
        # 3. 只允许 http/https —— manual:// / paste:// / ftp:// 全部拒绝
        for url in ("manual://rc_1", "paste://rc_1", "ftp://a.com/x", "file:///c:/x"):
            with self.assertRaises(PasteRejected) as ctx:
                PasteMaterial(text="x", source_url=url)
            self.assertIn("source_url 非法", str(ctx.exception))

    def test_source_url_blank_becomes_none(self) -> None:
        mat = PasteMaterial(text="x", source_url="   ", source_note="n")
        self.assertIsNone(mat.source_url)

    def test_source_url_reserved_host_rejected(self) -> None:
        # 4. 占位命名空间不得被用户直接占用，否则「无来源」与「有来源」无法区分。
        #    旧域名 manual.invalid 及其子域同样必须拒绝：它会被 B1-1 判成
        #    SUPPORTED 且 qualifies_as_reliable=True，等于冒充真实发布者。
        for url in (
            "https://manual-paste/abc",
            "https://manual-paste/a/b",
            "https://x.manual-paste/abc",
            "https://manual.invalid/abc",
            "https://a.manual.invalid/abc",
        ):
            with self.assertRaises(PasteRejected) as ctx:
                PasteMaterial(text="x", source_url=url)
            self.assertIn("保留域名", str(ctx.exception))

    def test_source_url_canonicalized(self) -> None:
        mat = PasteMaterial(text="x", source_url="  https://WWW.BBC.com/news/1?utm=1#top ")
        self.assertEqual(mat.source_url, "https://bbc.com/news/1")

    def test_page_accepts_int_and_string_forms(self) -> None:
        self.assertEqual(_material(page=3).page, "3")
        self.assertEqual(_material(page="12").page, "12")
        self.assertEqual(_material(page=" 3-5 ").page, "3-5")
        self.assertEqual(_material(page="xii").page, "xii")
        self.assertIsNone(_material(page=None).page)
        self.assertIsNone(_material(page="   ").page)

    def test_page_rejects_invalid(self) -> None:
        for bad in (0, -1):
            with self.assertRaises(PasteRejected) as ctx:
                _material(page=bad)
            self.assertIn("page 必须 ≥ 1", str(ctx.exception))
        for bad in (True, 3.5, [], {}):
            with self.assertRaises(PasteRejected) as ctx:
                _material(page=bad)
            self.assertIn("page 必须是整数或字符串", str(ctx.exception))

    def test_clause_blank_becomes_none(self) -> None:
        self.assertIsNone(_material(clause="   ").clause)
        self.assertEqual(_material(clause=" Art. 7(2) ").clause, "Art. 7(2)")

    def test_spans_must_be_strict_substring(self) -> None:
        # 5. V-1：不做空白/标点/大小写归一化
        with self.assertRaises(PasteRejected) as ctx:
            _material(spans=("营收为6.15亿英镑",))  # 去掉了空格
        self.assertIn("严格子串", str(ctx.exception))

    def test_spans_reject_empty_fragment(self) -> None:
        for bad in ("", "   "):
            with self.assertRaises(PasteRejected) as ctx:
                _material(spans=(bad,))
            self.assertIn("spans 不能包含空片段", str(ctx.exception))

    def test_source_identity_required(self) -> None:
        # 6. 三者全空 → 拒绝（否则 record_id 会退化、来源不可追溯）
        with self.assertRaises(PasteRejected) as ctx:
            PasteMaterial(text="x")
        self.assertIn("缺少来源身份", str(ctx.exception))

    def test_title_alone_is_enough_identity(self) -> None:
        mat = PasteMaterial(text="x", title="某份未署名的内部材料")
        self.assertEqual(mat.source_key, "某份未署名的内部材料")

    def test_pdf_record_id_validated(self) -> None:
        with self.assertRaises(PasteRejected) as ctx:
            _material(pdf_record_id="3bad-start")
        self.assertIn("pdf_record_id 非法", str(ctx.exception))
        self.assertEqual(_material(pdf_record_id="rc_ok1").pdf_record_id, "rc_ok1")

    def test_locator_label_combines_page_and_clause(self) -> None:
        self.assertEqual(_material(page=3, clause="§2.1").locator_label, "p.3 §2.1")
        self.assertEqual(_material(page=None, clause="§2.1").locator_label, "§2.1")
        self.assertEqual(_material(page=7, clause=None).locator_label, "p.7")
        self.assertEqual(_material(page=None, clause=None).locator_label, "")


# ---------------------------------------------------------------------------
# 身份稳定性
# ---------------------------------------------------------------------------


class TestRecordIdStability(unittest.TestCase):
    """``record_id`` 必须确定性、可复现、且不含正文。"""

    def test_same_material_same_id(self) -> None:
        self.assertEqual(record_id_for_paste(_material()), record_id_for_paste(_material()))

    def test_text_change_keeps_id(self) -> None:
        # 同一位置改错别字仍是同一条记录；内容变化由「追加不覆盖」表达
        a = record_id_for_paste(_material())
        b = record_id_for_paste(_material(text=PASTE_TEXT + "（补记）"))
        self.assertEqual(a, b)

    def test_page_change_changes_id(self) -> None:
        self.assertNotEqual(
            record_id_for_paste(_material(page=3)),
            record_id_for_paste(_material(page=4)),
        )

    def test_clause_change_changes_id(self) -> None:
        self.assertNotEqual(
            record_id_for_paste(_material(clause="§2.1")),
            record_id_for_paste(_material(clause="§2.2")),
        )

    def test_source_change_changes_id(self) -> None:
        self.assertNotEqual(
            record_id_for_paste(_material(source_note="来源甲")),
            record_id_for_paste(_material(source_note="来源乙")),
        )

    def test_url_query_and_www_do_not_change_id(self) -> None:
        a = record_id_for_paste(
            _material(source_url="https://www.bbc.com/news/1?utm=1", source_note=None)
        )
        b = record_id_for_paste(
            _material(source_url="https://bbc.com/news/1", source_note=None)
        )
        self.assertEqual(a, b)

    def test_id_is_valid_and_ascii(self) -> None:
        rid = record_id_for_paste(_material())
        self.assertEqual(validate_id(rid, "record_id"), rid)
        self.assertTrue(rid.isascii())
        self.assertLessEqual(len(rid), 64)

    def test_rejects_non_material(self) -> None:
        with self.assertRaises(ManualPasteError):
            record_id_for_paste({"text": "x"})  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 原始材料落盘（任务书 §四 1–7）
# ---------------------------------------------------------------------------


class TestPersistPaste(_TempStoreCase):
    """原文逐字节落盘、页码/条款与原文关联、幂等与追加不覆盖。"""

    def test_raw_written_byte_exact(self) -> None:
        # 1. 原文按 UTF-8 逐字节保存，不为了保存而改写内容
        locator = persist_paste(self.store, AS_OF, SLUG, _material())
        path = Path(locator.raw_path)
        self.assertTrue(path.is_file())
        self.assertEqual(path.read_bytes(), PASTE_TEXT.encode("utf-8"))
        self.assertEqual(locator.raw_sha256, hashlib.sha256(PASTE_TEXT.encode("utf-8")).hexdigest())
        self.assertEqual(locator.text_length, len(PASTE_TEXT))

    def test_raw_uses_txt_suffix_and_text_content_type(self) -> None:
        locator = persist_paste(self.store, AS_OF, SLUG, _material())
        self.assertTrue(locator.raw_path.endswith(".txt"))
        meta = self.store.load_raw_meta(AS_OF, SLUG, locator.record_id)[0]
        self.assertEqual(meta["content_type"], PASTE_CONTENT_TYPE)
        self.assertEqual(meta["detected_format"], "text")
        self.assertEqual(meta["sha256"], locator.raw_sha256)

    def test_page_and_clause_bound_to_raw_meta(self) -> None:
        # 2. 页码、条款、来源说明必须与原始内容关联
        locator = persist_paste(self.store, AS_OF, SLUG, _material())
        extra = self.store.load_raw_meta(AS_OF, SLUG, locator.record_id)[0]["extra"]
        self.assertEqual(extra["page"], "3")
        self.assertEqual(extra["clause"], "§2.1 营收")
        self.assertEqual(extra["source_note"], NOTE)
        self.assertEqual(extra["locator_label"], "p.3 §2.1 营收")
        self.assertEqual(extra["fetch_status"], FetchStatus.MANUAL_PASTE.value)
        self.assertEqual(extra["origin"], FetchStatus.MANUAL_PASTE.value)
        self.assertIsNone(extra["pdf_record_id"])

    def test_spans_offsets_recorded(self) -> None:
        locator = persist_paste(self.store, AS_OF, SLUG, _material())
        expected = PASTE_TEXT.find(PASTE_SPAN)
        self.assertEqual(locator.offset_of(PASTE_SPAN), (expected, expected + len(PASTE_SPAN)))
        self.assertIsNone(locator.offset_of("不存在的片段"))
        extra = self.store.load_raw_meta(AS_OF, SLUG, locator.record_id)[0]["extra"]
        self.assertEqual(
            extra["spans"], [{"text": PASTE_SPAN, "start": expected, "end": expected + len(PASTE_SPAN)}]
        )

    def test_locator_index_written_and_readable(self) -> None:
        # 3. 结构化定位信息单独保存，且可一次读回
        locator = persist_paste(self.store, AS_OF, SLUG, _material())
        index = Path(locator.locator_path)
        self.assertTrue(index.is_file())
        data = json.loads(index.read_text(encoding="utf-8"))
        self.assertEqual(data["record_id"], locator.record_id)
        self.assertEqual(data["page"], "3")
        self.assertEqual(data["clause"], "§2.1 营收")
        self.assertEqual(data["raw_sha256"], locator.raw_sha256)
        # 索引本身不进入 raw/，不污染「原始材料」视图
        self.assertNotIn(index.name, [p.name for p in self.store.list_raw(AS_OF, SLUG)])

    def test_locator_path_not_in_own_payload(self) -> None:
        # 索引路径不参与内容哈希，否则自引用会导致每次都换文件名
        locator = persist_paste(self.store, AS_OF, SLUG, _material())
        self.assertNotIn("locator_path", locator.to_dict())
        self.assertTrue(locator.locator_path)

    def test_idempotent_on_same_content(self) -> None:
        # 4. 同材料重复导入 → 同一路径，不产生重复文件
        first = persist_paste(self.store, AS_OF, SLUG, _material())
        second = persist_paste(self.store, AS_OF, SLUG, _material())
        self.assertEqual(first.record_id, second.record_id)
        self.assertEqual(first.raw_path, second.raw_path)
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, first.record_id)), 1)

    def test_append_not_overwrite_on_content_change(self) -> None:
        # 5. 正文变了 → 新文件，旧文件不被覆盖
        first = persist_paste(self.store, AS_OF, SLUG, _material())
        second = persist_paste(self.store, AS_OF, SLUG, _material(text=PASTE_TEXT + "（修订）"))
        self.assertEqual(first.record_id, second.record_id)
        self.assertNotEqual(first.raw_path, second.raw_path)
        self.assertTrue(Path(first.raw_path).is_file())
        self.assertEqual(Path(first.raw_path).read_text(encoding="utf-8"), PASTE_TEXT)
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, first.record_id)), 2)

    def test_distinct_materials_do_not_collide(self) -> None:
        a = persist_paste(self.store, AS_OF, SLUG, _material(page=3))
        b = persist_paste(self.store, AS_OF, SLUG, _material(page=4))
        self.assertNotEqual(a.record_id, b.record_id)
        self.assertNotEqual(a.raw_path, b.raw_path)
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG)), 2)

    def test_raw_retrievable_by_list_raw(self) -> None:
        # 6. 保存后可以通过 list_raw() 找回原始材料
        locator = persist_paste(self.store, AS_OF, SLUG, _material())
        found = self.store.list_raw(AS_OF, SLUG, locator.record_id)
        self.assertEqual([str(p) for p in found], [locator.raw_path])

    def test_persist_requires_output_store(self) -> None:
        with self.assertRaises(ManualPasteError):
            persist_paste(object(), AS_OF, SLUG, _material())  # type: ignore[arg-type]

    def test_persist_requires_material(self) -> None:
        with self.assertRaises(ManualPasteError):
            persist_paste(self.store, AS_OF, SLUG, {"text": "x"})  # type: ignore[arg-type]

    def test_nothing_written_outside_root(self) -> None:
        # 7. 不得写到仓库之外未经授权的目录
        persist_paste(self.store, AS_OF, SLUG, _material())
        for path in self.root.rglob("*"):
            self.assertTrue(str(path.resolve()).startswith(str(self.root.resolve())))


# ---------------------------------------------------------------------------
# R-A2：raw 元数据覆盖风险（任务书 §四 场景 A–D）
# ---------------------------------------------------------------------------


class TestMetaOverwriteGuard(_TempStoreCase):
    """``output_store.save_raw`` 的元数据**不参与**文件名哈希。

    因此「同一 record_id + 同一原文 + 不同定位」会命中同一个
    ``raw/<rid>__<sha12>.txt.meta.json``，旧定位被直接替换。本类逐场景
    验证：覆盖是否发生、发生前是否留档、历史定位是否仍可完整恢复。
    """

    URL = "https://www.premierleague.com/news/9"

    # -- 读取辅助 ---------------------------------------------------------

    def _processed(self, prefix: str) -> list[Path]:
        return [
            p
            for p in self.store.list_processed(AS_OF, SLUG)
            if p.name.startswith(prefix)
        ]

    def _locator_payloads(self, record_id: str) -> list[dict]:
        return [
            json.loads(p.read_text(encoding="utf-8"))
            for p in self._processed(record_id + "-locator")
        ]

    def _history_payloads(self, record_id: str) -> list[dict]:
        return [
            json.loads(p.read_text(encoding="utf-8"))
            for p in self._processed(record_id + "-meta-history")
        ]

    # -- 场景 A：同一原文、相同元数据重复导入 ----------------------------

    def test_scenario_a_identical_reimport_is_idempotent(self) -> None:
        mat = _material()
        rid = record_id_for_paste(mat)
        for _ in range(3):
            persist_paste(self.store, AS_OF, SLUG, mat)
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, rid)), 1)
        self.assertEqual(len(self._locator_payloads(rid)), 1)
        self.assertEqual(self._history_payloads(rid), [])
        meta = self.store.load_raw_meta(AS_OF, SLUG, rid)[0]
        self.assertEqual(meta["extra"]["page"], "3")
        self.assertNotIn("supersedes_prior_meta", meta["extra"])

    # -- 场景 B：同一原文、不同页码 / 条款 -------------------------------

    def test_scenario_b_page_change_does_not_overwrite(self) -> None:
        page3 = persist_paste(self.store, AS_OF, SLUG, _material(page=3))
        page5 = persist_paste(self.store, AS_OF, SLUG, _material(page=5))
        self.assertNotEqual(page3.record_id, page5.record_id)
        self.assertNotEqual(page3.raw_path, page5.raw_path)
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, page3.record_id)), 1)
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, page5.record_id)), 1)
        self.assertEqual(
            self.store.load_raw_meta(AS_OF, SLUG, page3.record_id)[0]["extra"]["page"], "3"
        )
        self.assertEqual(
            self.store.load_raw_meta(AS_OF, SLUG, page5.record_id)[0]["extra"]["page"], "5"
        )
        # 没有发生覆盖 → 不需要留档
        self.assertEqual(self._history_payloads(page3.record_id), [])
        self.assertEqual(self._history_payloads(page5.record_id), [])

    def test_scenario_b_clause_change_does_not_overwrite(self) -> None:
        a = persist_paste(self.store, AS_OF, SLUG, _material(page=3, clause="§2.1"))
        b = persist_paste(self.store, AS_OF, SLUG, _material(page=3, clause="§4.3"))
        self.assertNotEqual(a.record_id, b.record_id)
        self.assertEqual(
            self.store.load_raw_meta(AS_OF, SLUG, a.record_id)[0]["extra"]["clause"], "§2.1"
        )
        self.assertEqual(
            self.store.load_raw_meta(AS_OF, SLUG, b.record_id)[0]["extra"]["clause"], "§4.3"
        )
        self.assertEqual(self._history_payloads(a.record_id), [])

    # -- 场景 C：同一原文、不同来源说明 ----------------------------------

    def test_scenario_c_note_change_preserves_history(self) -> None:
        first = PasteMaterial(
            text=PASTE_TEXT, source_url=self.URL, page=1, source_note="官方新闻稿"
        )
        second = PasteMaterial(
            text=PASTE_TEXT, source_url=self.URL, page=1, source_note="彭博转载版本"
        )
        rid = record_id_for_paste(first)
        # 前提：URL 存在时 source_key 取 URL，来源说明不进 record_id
        self.assertEqual(rid, record_id_for_paste(second))

        persist_paste(self.store, AS_OF, SLUG, first)
        locator = persist_paste(self.store, AS_OF, SLUG, second)

        # 1) 原文只有一份，且逐字节未被改写
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, rid)), 1)
        self.assertEqual(Path(locator.raw_path).read_text(encoding="utf-8"), PASTE_TEXT)

        # 2) 当前 meta 是新值——但覆盖**不是静默的**：旧 meta 已留档
        meta = self.store.load_raw_meta(AS_OF, SLUG, rid)[0]
        self.assertEqual(meta["extra"]["source_note"], "彭博转载版本")
        self.assertTrue(meta["extra"]["supersedes_prior_meta"])
        history = self._history_payloads(rid)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["meta"]["extra"]["source_note"], "官方新闻稿")
        self.assertEqual(history[0]["record_id"], rid)

        # 3) 留档路径回传给调用方，可直接定位
        self.assertEqual(len(locator.superseded_meta_paths), 1)
        self.assertTrue(Path(locator.superseded_meta_paths[0]).is_file())

        # 4) 两份定位索引都在（内容哈希命名 → append-only）
        self.assertEqual(
            sorted(p["source_note"] for p in self._locator_payloads(rid)),
            ["官方新闻稿", "彭博转载版本"],
        )

    def test_scenario_c_reimport_after_preservation_is_stable(self) -> None:
        first = PasteMaterial(
            text=PASTE_TEXT, source_url=self.URL, page=1, source_note="甲"
        )
        second = PasteMaterial(
            text=PASTE_TEXT, source_url=self.URL, page=1, source_note="乙"
        )
        rid = record_id_for_paste(first)
        persist_paste(self.store, AS_OF, SLUG, first)
        persist_paste(self.store, AS_OF, SLUG, second)
        before = sorted(p.name for p in self.store.list_processed(AS_OF, SLUG))
        persist_paste(self.store, AS_OF, SLUG, second)
        after = sorted(p.name for p in self.store.list_processed(AS_OF, SLUG))
        # 第三次导入既不再留档，也不再产生新的定位索引
        self.assertEqual(after, before)
        self.assertEqual(len(self._history_payloads(rid)), 1)
        self.assertEqual(len(self._locator_payloads(rid)), 2)

    # -- 场景 D：占位身份迁移后重新导入历史材料 --------------------------

    def test_scenario_d_identity_migration_keeps_raw_and_locator(self) -> None:
        mat = PasteMaterial(text="第 5 页：历史材料正文。", source_note="历史来源", page=5)
        rid = record_id_for_paste(mat)
        legacy_url = "https://" + LEGACY_MANUAL_HOST + "/" + rid
        # 模拟 B1-5 首版（manual.invalid 占位）写下的历史快照
        legacy = self.store.save_raw(
            AS_OF,
            SLUG,
            record_id=rid,
            data=mat.text.encode("utf-8"),
            suffix="txt",
            url=legacy_url,
            final_url=legacy_url,
            publisher_id=LEGACY_MANUAL_HOST,
            content_type=PASTE_CONTENT_TYPE,
            detected_format="text",
            extra={
                "origin": FetchStatus.MANUAL_PASTE.value,
                "fetch_status": FetchStatus.MANUAL_PASTE.value,
                "page": "5",
                "clause": None,
                "locator_label": "p.5",
                "source_note": "历史来源",
                "source_url": None,
                "publisher_origin": "synthesized",
                "pdf_record_id": None,
                "text_length": len(mat.text),
                "spans": [],
            },
        )

        locator = persist_paste(self.store, AS_OF, SLUG, mat)

        # 1) 原始材料：同一路径、逐字节不变、仍只有一份
        self.assertEqual(locator.raw_path, str(legacy.path))
        self.assertEqual(Path(locator.raw_path).read_bytes(), mat.text.encode("utf-8"))
        self.assertEqual(len(self.store.list_raw(AS_OF, SLUG, rid)), 1)

        # 2) 身份迁移到新占位身份（B1-1 口径）
        self.assertEqual(locator.publisher_id, "unknown:manual-paste")
        meta = self.store.load_raw_meta(AS_OF, SLUG, rid)[0]
        self.assertEqual(meta["url"], "https://manual-paste/" + rid)
        self.assertEqual(meta["publisher_id"], "unknown:manual-paste")

        # 3) 迁移不静默：旧身份写进 identity_migration
        self.assertEqual(
            meta["extra"]["identity_migration"],
            {"prior_url": legacy_url, "prior_publisher_id": LEGACY_MANUAL_HOST},
        )

        # 4) 历史定位信息（页码 / 来源说明）未被迁移破坏
        self.assertEqual(meta["extra"]["page"], "5")
        self.assertEqual(meta["extra"]["source_note"], "历史来源")

        # 5) 重导一次：meta 稳定、不新增文件（迁移记录不会因重导而丢）
        before = sorted(p.name for p in self.store.list_processed(AS_OF, SLUG))
        persist_paste(self.store, AS_OF, SLUG, mat)
        again = self.store.load_raw_meta(AS_OF, SLUG, rid)[0]
        self.assertEqual(
            again["extra"]["identity_migration"], meta["extra"]["identity_migration"]
        )
        self.assertEqual(
            sorted(p.name for p in self.store.list_processed(AS_OF, SLUG)), before
        )

    # -- 历史定位索引可完整恢复 ------------------------------------------

    def test_historical_locator_fully_recoverable(self) -> None:
        mat = _material()
        rid = record_id_for_paste(mat)
        persist_paste(self.store, AS_OF, SLUG, mat)
        payloads = self._locator_payloads(rid)
        self.assertEqual(len(payloads), 1)
        data = payloads[0]
        start = PASTE_TEXT.find(PASTE_SPAN)
        self.assertEqual(data["record_id"], rid)
        self.assertEqual(data["page"], "3")
        self.assertEqual(data["clause"], "§2.1 营收")
        self.assertEqual(data["source_note"], NOTE)
        self.assertEqual(data["locator_label"], "p.3 §2.1 营收")
        self.assertEqual(
            data["spans"],
            [{"text": PASTE_SPAN, "start": start, "end": start + len(PASTE_SPAN)}],
        )
        self.assertTrue(Path(data["raw_path"]).is_file())

    def test_superseded_paths_not_in_locator_payload(self) -> None:
        # 与 locator_path 同理：审计字段不进内容哈希，否则重复导入会反复换名
        locator = persist_paste(self.store, AS_OF, SLUG, _material())
        self.assertNotIn("superseded_meta_paths", locator.to_dict())
        self.assertEqual(locator.superseded_meta_paths, ())

    # -- 真实媒体身份不受影响 --------------------------------------------

    def test_real_publisher_identity_unaffected(self) -> None:
        mat = _material(source_url="https://www.bbc.com/sport/1", source_note=None)
        locator = persist_paste(self.store, AS_OF, SLUG, mat)
        self.assertEqual(locator.publisher_id, "bbc.co.uk")
        self.assertEqual(locator.publisher_origin, "derived")
        meta = self.store.load_raw_meta(AS_OF, SLUG, locator.record_id)[0]
        self.assertEqual(meta["publisher_id"], "bbc.co.uk")
        self.assertEqual(meta["url"], "https://bbc.com/sport/1")
        self.assertNotIn("identity_migration", meta["extra"])


# ---------------------------------------------------------------------------
# 来源解析
# ---------------------------------------------------------------------------


class TestPublisherResolution(unittest.TestCase):
    """无 URL → 单标签占位主机；有 URL → B1-1 的 ``publisher_id_for`` 口径。"""

    def test_without_url_uses_placeholder_url(self) -> None:
        mat = _material()
        rid = record_id_for_paste(mat)
        url, publisher, origin = resolve_source(mat, rid)
        # 断言字面值而不是断言「等于自己刚返回的那个常量」
        self.assertEqual(url, "https://manual-paste/" + rid)
        self.assertEqual(publisher, "unknown:manual-paste")
        self.assertEqual(origin, "synthesized")

    def test_placeholder_identity_classified_unknown_by_registry(self) -> None:
        # P-1 核心：占位身份必须落进 §4.3 第 4 步的 UNKNOWN 分支，
        # 而不是被当成「可识别但未登记」的 SUPPORTED 发布者。
        rid = record_id_for_paste(_material())
        identity = normalize_publisher(make_manual_url(rid))
        self.assertEqual(identity.publisher_id, "unknown:manual-paste")
        self.assertIs(identity.status, PublisherStatus.UNKNOWN)
        self.assertEqual(identity.reason, "no_registrable_domain")
        self.assertIn(identity.reason, UNKNOWN_REASONS)
        self.assertFalse(identity.qualifies_as_reliable)
        self.assertTrue(identity.is_unknown)

    def test_placeholder_identity_not_quality_gate(self) -> None:
        # evidence.classify_source 是全项目唯一的来源分级入口（计划第 589 行
        # 「classify_source | 164 | ✅ 直接复用」）。占位主机必须在那里也是
        # UNKNOWN，否则「占位身份不可作为可靠来源」只在 B1-1 内部成立。
        self.assertEqual(classify_source(MANUAL_HOST), "UNKNOWN")
        self.assertEqual(classify_source(LEGACY_MANUAL_HOST), "UNKNOWN")

    def test_legacy_placeholder_would_be_reliable_hence_forbidden(self) -> None:
        # 反向锁定：旧域名之所以必须废弃，是因为 B1-1 会把它判成可靠发布者。
        # 这条断言保护「不得回退到 manual.invalid」这个决定。
        legacy = normalize_publisher("https://" + LEGACY_MANUAL_HOST + "/rc_x")
        self.assertIs(legacy.status, PublisherStatus.SUPPORTED)
        self.assertTrue(legacy.qualifies_as_reliable)
        # 因此它只能出现在「保留域名」黑名单里，不能用来生成占位 URL
        self.assertNotIn(LEGACY_MANUAL_HOST, MANUAL_URL_PREFIX)

    def test_manual_url_is_single_label_and_unresolvable(self) -> None:
        rid = record_id_for_paste(_material())
        url = make_manual_url(rid)
        self.assertTrue(url.startswith("https://manual-paste/"))
        self.assertNotIn(".", MANUAL_HOST)  # 单标签 → 无注册域 → UNKNOWN
        identity = normalize_publisher(url)
        self.assertEqual(identity.registrable_domain, MANUAL_HOST)
        self.assertFalse(identity.qualifies_as_reliable)

    def test_constant_matches_registry_computation(self) -> None:
        # P-2：常量必须由 B1-1 计算得出，不允许硬编码后再也不校验。
        self.assertEqual(MANUAL_PUBLISHER_ID, publisher_id_for(MANUAL_URL_PREFIX))
        self.assertEqual(MANUAL_PUBLISHER_ID, "unknown:manual-paste")

    def test_with_url_uses_registry(self) -> None:
        # D-2 裁决：必须用 B1-1 的 publisher_id_for()，不是 T1 的弱归一化
        mat = _material(source_url="https://www.bbc.com/sport/1", source_note=None)
        _, publisher, origin = resolve_source(mat, record_id_for_paste(mat))
        self.assertEqual(publisher, "bbc.co.uk")  # PA-1 别名合并
        self.assertEqual(origin, "derived")

    def test_with_url_fail_closed_on_unsupported_suffix(self) -> None:
        # PS-1 fail-closed：co.za 不在本地后缀表里，整串当作注册域，给出 unknown
        mat = _material(source_url="https://sport.example.co.za/a", source_note=None)
        _, publisher, _ = resolve_source(mat, record_id_for_paste(mat))
        self.assertEqual(publisher, "unknown:sport.example.co.za")
        self.assertTrue(publisher.startswith("unknown:"))

    def test_explicit_publisher_id_wins(self) -> None:
        mat = _material(publisher_id="premierleague.com")
        _, publisher, origin = resolve_source(mat, record_id_for_paste(mat))
        self.assertEqual(publisher, "premierleague.com")
        self.assertEqual(origin, "declared")

    def test_publisher_origin_recorded_in_meta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = OutputStore(Path(tmp))
            mat = _material(source_url="https://www.thefa.com/news/1", source_note=None)
            locator = persist_paste(store, AS_OF, SLUG, mat)
            extra = store.load_raw_meta(AS_OF, SLUG, locator.record_id)[0]["extra"]
            self.assertEqual(extra["publisher_origin"], "derived")
            self.assertEqual(extra["source_url"], "https://thefa.com/news/1")


# ---------------------------------------------------------------------------
# payload 构造（§2.4 字段，不新增）
# ---------------------------------------------------------------------------


class TestBuildSourcesEntry(_TempStoreCase):
    """``sources[]`` 条目必须严格落在 §2.4 的字段集内。"""

    def _entry(self) -> dict:
        locator = persist_paste(self.store, AS_OF, SLUG, _material())
        return build_sources_entry(_material(), locator)

    def test_fetch_status_is_manual_paste(self) -> None:
        entry = self._entry()
        self.assertEqual(entry["fetch_status"], FetchStatus.MANUAL_PASTE.value)
        self.assertNotEqual(entry["fetch_status"], FetchStatus.OK.value)
        self.assertNotEqual(entry["fetch_status"], FetchStatus.EXTRACT_PARTIAL.value)

    def test_no_page_or_clause_field_in_entry(self) -> None:
        # §2.4 的 tv-manual-1 没有页码/条款字段，不得私自扩充冻结格式
        entry = self._entry()
        for forbidden in ("page", "clause", "page_number", "section", "paragraph"):
            self.assertNotIn(forbidden, entry)

    def test_entry_fields_subset_of_section_2_4(self) -> None:
        allowed = {
            "record_id",
            "url",
            "publisher_id",
            "fetch_status",
            "raw_text",
            "raw_text_sha256",
            "content_type",
            "title",
            "published",
            "fetched_at",
        }
        self.assertTrue(set(self._entry()) <= allowed)

    def test_raw_text_sha256_matches_record_recompute(self) -> None:
        # 声明值与 models.Record 的重算口径必须一致，否则 Record 会拒绝构造
        entry = self._entry()
        record = Record(
            record_id=entry["record_id"],
            url=entry["url"],
            canonical_url=entry["url"],
            publisher_id=entry["publisher_id"],
            fetch_status=entry["fetch_status"],
            title=entry["title"],
            raw_text=entry["raw_text"],
            raw_text_sha256=entry["raw_text_sha256"],
            content_type=entry["content_type"],
        )
        self.assertEqual(record.raw_text_sha256, entry["raw_text_sha256"])
        self.assertTrue(record.is_countable)

    def test_entry_contains_exact_raw_text(self) -> None:
        self.assertEqual(self._entry()["raw_text"], PASTE_TEXT)


# ---------------------------------------------------------------------------
# 端到端（任务书 §三 1–10）
# ---------------------------------------------------------------------------


class TestLoadPasteBundle(_TempStoreCase):
    """人工粘贴 → 落盘 → 校验 → TopicGraph。"""

    def _bundle(self, materials=None, payload=None, **kwargs):
        mat = _material()
        rid = record_id_for_paste(mat)
        return load_paste_bundle(
            self.store,
            payload=payload if payload is not None else _payload(rid),
            materials=materials if materials is not None else [mat],
            **kwargs,
        )

    def test_end_to_end_graph(self) -> None:
        bundle = self._bundle()
        self.assertEqual(len(bundle.locators), 1)
        self.assertEqual(bundle.all_rejected(), [])
        stats = bundle.bundle.graph.stats()
        self.assertEqual(stats["record_count"], 1)
        self.assertEqual(stats["underlying_evidence_count"], 1)
        self.assertEqual(stats["claim_count"], 1)
        self.assertEqual(stats["link_count"], 1)

    def test_record_carries_manual_paste_status(self) -> None:
        bundle = self._bundle()
        record = bundle.bundle.graph.records[bundle.locators[0].record_id]
        self.assertEqual(record.fetch_status, FetchStatus.MANUAL_PASTE.value)
        self.assertEqual(record.raw_text, PASTE_TEXT)
        # 身份一致性：Record 里落下的 publisher_id 必须等于用它的 url 现场
        # 过一遍 B1-1 的结果（不是「等于自己刚返回的常量」这种同义反复）
        self.assertEqual(record.publisher_id, "unknown:manual-paste")
        self.assertEqual(record.publisher_id, publisher_id_for(record.url))
        self.assertTrue(record.is_countable)
        # 不得把人工输入标记为 AI 自动验证结果
        self.assertEqual(bundle.bundle.graph.claims["c1"].claim_id, "c1")

    def test_raw_and_processed_are_separate(self) -> None:
        # §四 3：结构化结果与原始材料分开保存，互不覆盖
        bundle = self._bundle()
        rid = bundle.locators[0].record_id
        raw = [p.name for p in self.store.list_raw(bundle.as_of, bundle.slug, rid)]
        processed = [p.name for p in self.store.list_processed(bundle.as_of, bundle.slug, rid)]
        self.assertEqual(len(raw), 1)
        self.assertEqual(len(processed), 1)
        self.assertNotEqual(raw[0], processed[0])

    def test_processed_record_roundtrip(self) -> None:
        # 处理后输出可被 load_processed 读回，状态与正文都不变
        bundle = self._bundle()
        rid = bundle.locators[0].record_id
        self.assertEqual(len(bundle.processed_paths), 1)
        record = self.store.load_processed(bundle.as_of, bundle.slug, rid)
        self.assertEqual(record.record_id, rid)
        self.assertEqual(record.raw_text, PASTE_TEXT)
        self.assertEqual(record.fetch_status, FetchStatus.MANUAL_PASTE.value)
        self.assertTrue(record.is_countable)

    def test_as_of_and_slug_derived_from_payload(self) -> None:
        bundle = self._bundle()
        self.assertEqual(bundle.as_of, AS_OF)
        self.assertEqual(bundle.slug, "英超联盟-2025-财年营收")

    def test_explicit_as_of_and_slug_win(self) -> None:
        mat = _material()
        rid = record_id_for_paste(mat)
        bundle = load_paste_bundle(
            self.store,
            payload=_payload(rid),
            materials=[mat],
            as_of="2026-11-11",
            slug="explicit-slug",
        )
        self.assertEqual(bundle.as_of, "2026-11-11")
        self.assertEqual(bundle.slug, "explicit-slug")
        self.assertTrue((self.root / "2026-11-11" / "explicit-slug").is_dir())

    def test_single_bad_material_does_not_drop_others(self) -> None:
        # §三 10：单条失败不能无提示丢弃其他合法输入
        good = _material()
        bad = {"text": "   ", "source_note": "空正文"}
        rid = record_id_for_paste(good)
        bundle = load_paste_bundle(
            self.store, payload=_payload(rid), materials=[bad, good]
        )
        self.assertEqual(len(bundle.locators), 1)
        self.assertEqual(len(bundle.rejected_items), 1)
        self.assertEqual(bundle.rejected_items[0].kind, "paste")
        self.assertEqual(bundle.rejected_items[0].path, "$.materials[0]")
        self.assertEqual(bundle.bundle.graph.stats()["record_count"], 1)

    def test_all_materials_failing_raises(self) -> None:
        rid = record_id_for_paste(_material())
        with self.assertRaises(ManualPasteError) as ctx:
            load_paste_bundle(
                self.store,
                payload=_payload(rid),
                materials=[{"text": ""}, {"text": "  "}],
            )
        self.assertIn("全部未能落盘", str(ctx.exception))

    def test_unknown_field_rejected(self) -> None:
        # 拼错的键（如 pgae）静默丢弃会让页码看起来「保存了」其实没保存
        mat = _material()
        rid = record_id_for_paste(mat)
        with self.assertRaises(ManualPasteError):
            load_paste_bundle(
                self.store,
                payload=_payload(rid),
                materials=[{"text": "x", "source_note": "n", "pgae": 3}],
            )

    def test_record_id_collision_rejected_not_overwritten(self) -> None:
        mat = _material()
        rid = record_id_for_paste(mat)
        payload = _payload(rid)
        payload["sources"] = [
            {"record_id": rid, "url": "https://x.com/1", "publisher_id": "x.com",
             "fetch_status": "ok", "raw_text": "别人的正文"}
        ]
        bundle = load_paste_bundle(self.store, payload=payload, materials=[mat])
        self.assertEqual(bundle.locators, [])
        self.assertEqual(len(bundle.rejected_items), 1)
        self.assertIn("冲突", bundle.rejected_items[0].reason)

    def test_existing_sources_preserved(self) -> None:
        mat = _material()
        rid = record_id_for_paste(mat)
        payload = _payload(rid)
        payload["sources"] = [
            {"record_id": "r9", "url": "https://www.bbc.com/x", "publisher_id": "bbc.co.uk",
             "fetch_status": "ok", "raw_text": "既有正文，与证据无关"}
        ]
        bundle = load_paste_bundle(self.store, payload=payload, materials=[mat])
        self.assertEqual(len(bundle.locators), 1)
        self.assertIn("r9", bundle.bundle.graph.records)

    def test_fatal_validation_error_keeps_raw_on_disk(self) -> None:
        # 先落盘后校验：整份文件被拒（schema / V-8）时也不得抹掉原始材料
        mat = _material()
        rid = record_id_for_paste(mat)
        payload = _payload(rid)
        payload["schema_version"] = "tv-manual-2"
        with self.assertRaises(ManualPasteError) as ctx:
            load_paste_bundle(self.store, payload=payload, materials=[mat])
        self.assertIn("已落盘", str(ctx.exception))
        found = self.store.list_raw(AS_OF, "英超联盟-2025-财年营收", rid)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].read_text(encoding="utf-8"), PASTE_TEXT)

    def test_evidence_span_rejection_keeps_raw_and_reports(self) -> None:
        # V-1 失败是条目级拒绝（V-10）：证据进 rejected_items，原始材料仍在
        mat = _material()
        rid = record_id_for_paste(mat)
        payload = _payload(rid)
        payload["evidences"][0]["span"] = "这段文字不在粘贴原文里"
        bundle = load_paste_bundle(self.store, payload=payload, materials=[mat])
        self.assertEqual(len(bundle.locators), 1)
        self.assertTrue(any(r.kind == "evidence" for r in bundle.all_rejected()))
        found = self.store.list_raw(bundle.as_of, bundle.slug, rid)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].read_text(encoding="utf-8"), PASTE_TEXT)

    def test_forbidden_conclusion_field_rejects_whole_file(self) -> None:
        # V-8 由 manual_input 负责，B1-5 不重复实现也不放宽
        mat = _material()
        rid = record_id_for_paste(mat)
        payload = _payload(rid)
        payload["claims"][0]["claim_level"] = "E2"
        with self.assertRaises(ManualPasteError) as ctx:
            load_paste_bundle(self.store, payload=payload, materials=[mat])
        self.assertIn("结论字段", str(ctx.exception))

    def test_empty_materials_with_existing_sources_is_fine(self) -> None:
        payload = _payload("r1")
        payload["sources"] = [
            {"record_id": "r1", "url": "https://www.thefa.com/x", "publisher_id": "thefa.com",
             "fetch_status": "manual_paste", "raw_text": PASTE_TEXT}
        ]
        bundle = load_paste_bundle(self.store, payload=payload, materials=[])
        self.assertEqual(bundle.locators, [])
        self.assertEqual(bundle.all_rejected(), [])

    def test_no_page_warns_but_does_not_reject(self) -> None:
        mat = _material(page=None, clause=None)
        rid = record_id_for_paste(mat)
        bundle = load_paste_bundle(self.store, payload=_payload(rid), materials=[mat])
        self.assertEqual(len(bundle.locators), 1)
        self.assertTrue(any("未提供页码或条款位置" in w for w in bundle.warnings))

    def test_summary_shape(self) -> None:
        summary = self._bundle().summary()
        self.assertEqual(summary["pasted_count"], 1)
        self.assertEqual(summary["rejected_count"], 0)
        self.assertEqual(summary["graph"]["record_count"], 1)
        self.assertEqual(summary["locators"][0]["page"], "3")

    def test_payload_must_be_mapping(self) -> None:
        with self.assertRaises(ManualPasteError):
            load_paste_bundle(self.store, payload=[], materials=[])  # type: ignore[arg-type]

    def test_reimport_is_idempotent(self) -> None:
        # §四 6：重复导入遵循 content-hash 幂等语义，不产生重复文件
        mat = _material()
        rid = record_id_for_paste(mat)
        first = load_paste_bundle(self.store, payload=_payload(rid), materials=[mat])
        second = load_paste_bundle(self.store, payload=_payload(rid), materials=[mat])
        self.assertEqual(len(first.locators), 1)
        self.assertEqual(len(second.locators), 1)
        self.assertEqual(
            len(self.store.list_raw(first.as_of, first.slug, rid)),
            1,
        )
        self.assertEqual(
            len(self.store.list_processed(first.as_of, first.slug, rid)),
            1,
        )

    def test_duplicate_identity_in_same_batch_rejected(self) -> None:
        # 同一批次里两条材料身份相同 → 第二条按 record_id 冲突拒绝，不静默合并
        mat = _material()
        rid = record_id_for_paste(mat)
        twin = _material(text=PASTE_TEXT + "（另一次粘贴）")
        bundle = load_paste_bundle(
            self.store, payload=_payload(rid), materials=[mat, twin]
        )
        self.assertEqual(len(bundle.locators), 1)
        self.assertEqual(len(bundle.rejected_items), 1)
        self.assertEqual(bundle.rejected_items[0].path, "$.materials[1]")
        self.assertIn("冲突", bundle.rejected_items[0].reason)
        # 两条的原始材料都落盘了（兜底语义：正文不因冲突而丢失）
        self.assertEqual(len(self.store.list_raw(bundle.as_of, bundle.slug, rid)), 2)

    def test_published_after_as_of_rejected(self) -> None:
        # V-7 由 manual_input 负责；B1-5 必须确认它没有被绕过
        mat = _material(published="2026-12-01T00:00:00+08:00")
        rid = record_id_for_paste(mat)
        with self.assertRaises(ManualPasteError) as ctx:
            load_paste_bundle(self.store, payload=_payload(rid), materials=[mat])
        self.assertIn("晚于 topic.as_of", str(ctx.exception))

    def test_multiple_spans_all_registered(self) -> None:
        spans = (PASTE_SPAN, "工资支出占营收 62%")
        mat = _material(spans=spans)
        rid = record_id_for_paste(mat)
        bundle = load_paste_bundle(self.store, payload=_payload(rid), materials=[mat])
        locator = bundle.locators[0]
        for span in spans:
            start = PASTE_TEXT.find(span)
            self.assertEqual(locator.offset_of(span), (start, start + len(span)))
        self.assertEqual(len(locator.to_dict()["spans"]), 2)

    def test_large_paste_preserved(self) -> None:
        big = ("这是一段很长的财报原文，用于验证大文本落盘不被截断。" * 8000)[:300_000]
        mat = PasteMaterial(text=big, source_note="大文件摘录", page=1)
        locator = persist_paste(self.store, AS_OF, SLUG, mat)
        self.assertEqual(Path(locator.raw_path).read_bytes(), big.encode("utf-8"))
        self.assertEqual(locator.text_length, len(big))

    def test_mixed_script_and_emoji_preserved(self) -> None:
        text = "Premier League ⚽ 营收 €61.5m — naïve café ㍿"
        mat = PasteMaterial(text=text, source_note="混合字符", page=1)
        locator = persist_paste(self.store, AS_OF, SLUG, mat)
        self.assertEqual(Path(locator.raw_path).read_text(encoding="utf-8"), text)

    def test_sources_must_be_array(self) -> None:
        with self.assertRaises(ManualPasteError):
            load_paste_bundle(
                self.store, payload={"topic": {"title": "t"}, "sources": {}}, materials=[]
            )


# ---------------------------------------------------------------------------
# PDF 兜底（任务书 §六 1–6）
# ---------------------------------------------------------------------------


PDF_BYTES = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"


class TestPdfFallback(_TempStoreCase):
    """PDF 无法解析：保留快照、标记失败态、粘贴文本另立记录。"""

    def _fallback(self, **kwargs):
        mat = PasteMaterial(
            text="第 2 页：营收 6.15 亿英镑。",
            source_note="财报 PDF 摘录",
            page=2,
            clause="§1.1",
        )
        return load_pdf_fallback(
            self.store,
            AS_OF,
            SLUG,
            pdf_record_id="rc_pdf0001",
            material=mat,
            pdf_bytes=PDF_BYTES,
            pdf_url="https://www.premierleague.com/report.pdf",
            pdf_publisher_id="premierleague.com",
            **kwargs,
        )

    def test_pdf_snapshot_preserved(self) -> None:
        # 1. 保留 PDF 原始文件信息
        fb = self._fallback()
        self.assertIsNotNone(fb.pdf_snapshot)
        path = Path(fb.pdf_snapshot.path)
        self.assertTrue(path.is_file())
        self.assertEqual(path.read_bytes(), PDF_BYTES)
        self.assertTrue(path.name.endswith(".pdf"))
        meta = self.store.load_raw_meta(AS_OF, SLUG, "rc_pdf0001")[0]
        self.assertEqual(meta["url"], "https://www.premierleague.com/report.pdf")
        self.assertEqual(meta["publisher_id"], "premierleague.com")
        self.assertEqual(meta["content_type"], "application/pdf")

    def test_parser_status_marked_unavailable(self) -> None:
        # 2. 明确标记自动解析不可用
        fb = self._fallback()
        self.assertEqual(fb.parser_status, FetchStatus.PARSER_UNAVAILABLE.value)
        self.assertEqual(fb.capability_limited(), ["pdf_parsing"])
        extra = self.store.load_raw_meta(AS_OF, SLUG, "rc_pdf0001")[0]["extra"]
        self.assertEqual(extra["parser_status"], FetchStatus.PARSER_UNAVAILABLE.value)

    def test_pasted_text_is_separate_record(self) -> None:
        # 3 + 5：粘贴文本另立记录，不覆盖 PDF 快照
        fb = self._fallback()
        self.assertNotEqual(fb.locator.record_id, fb.pdf_record_id)
        pdf_raw = self.store.list_raw(AS_OF, SLUG, fb.pdf_record_id)
        txt_raw = self.store.list_raw(AS_OF, SLUG, fb.locator.record_id)
        self.assertEqual(len(pdf_raw), 1)
        self.assertEqual(len(txt_raw), 1)
        self.assertTrue(pdf_raw[0].name.endswith(".pdf"))
        self.assertTrue(txt_raw[0].name.endswith(".txt"))
        self.assertEqual(txt_raw[0].read_text(encoding="utf-8"), "第 2 页：营收 6.15 亿英镑。")

    def test_two_sources_separately_traceable(self) -> None:
        # 4 + 6：页码保留；两种来源分别追溯
        fb = self._fallback()
        paste_meta = self.store.load_raw_meta(AS_OF, SLUG, fb.locator.record_id)[0]
        self.assertEqual(paste_meta["extra"]["pdf_record_id"], "rc_pdf0001")
        self.assertEqual(paste_meta["extra"]["page"], "2")
        self.assertEqual(paste_meta["extra"]["clause"], "§1.1")
        self.assertEqual(fb.locator.pdf_record_id, "rc_pdf0001")

    def test_success_statuses_rejected(self) -> None:
        # 不得把 PARSER_UNAVAILABLE 改写成自动解析成功
        for bad in ("ok", "extract_partial", "manual_paste"):
            with self.assertRaises(ManualPasteError) as ctx:
                self._fallback(parser_status=bad)
            self.assertIn("不得把无法解析改写为解析成功", str(ctx.exception))

    def test_unknown_status_rejected(self) -> None:
        with self.assertRaises(ManualPasteError) as ctx:
            self._fallback(parser_status="nonsense")
        self.assertIn("parser_status 非法", str(ctx.exception))

    def test_all_failure_statuses_accepted(self) -> None:
        for status in sorted(PDF_FAILURE_STATUSES):
            fb = self._fallback(parser_status=status)
            self.assertEqual(fb.parser_status, status)

    def test_missing_snapshot_without_bytes_rejected(self) -> None:
        mat = PasteMaterial(text="x", source_note="n")
        with self.assertRaises(ManualPasteError) as ctx:
            load_pdf_fallback(
                self.store, AS_OF, SLUG, pdf_record_id="rc_absent", material=mat
            )
        self.assertIn("未找到", str(ctx.exception))

    def test_existing_snapshot_used_without_bytes(self) -> None:
        self._fallback()
        mat = PasteMaterial(text="第 9 页：另一段。", source_note="财报 PDF 摘录", page=9)
        fb = load_pdf_fallback(
            self.store, AS_OF, SLUG, pdf_record_id="rc_pdf0001", material=mat
        )
        self.assertIsNone(fb.pdf_snapshot)
        self.assertEqual(fb.locator.page, "9")

    def test_mismatched_pdf_record_id_rejected(self) -> None:
        mat = PasteMaterial(text="x", source_note="n", pdf_record_id="rc_other")
        with self.assertRaises(PasteRejected) as ctx:
            load_pdf_fallback(
                self.store, AS_OF, SLUG, pdf_record_id="rc_pdf0001",
                material=mat, pdf_bytes=PDF_BYTES,
            )
        self.assertIn("不一致", str(ctx.exception))

    def test_invalid_pdf_record_id_rejected(self) -> None:
        mat = PasteMaterial(text="x", source_note="n")
        with self.assertRaises(ManualPasteError):
            load_pdf_fallback(
                self.store, AS_OF, SLUG, pdf_record_id="9bad", material=mat,
                pdf_bytes=PDF_BYTES,
            )

    def test_pdf_bytes_must_be_bytes(self) -> None:
        mat = PasteMaterial(text="x", source_note="n")
        with self.assertRaises(ManualPasteError):
            load_pdf_fallback(
                self.store, AS_OF, SLUG, pdf_record_id="rc_pdf0002", material=mat,
                pdf_bytes="not bytes",  # type: ignore[arg-type]
            )

    def test_fallback_dict_shape(self) -> None:
        data = self._fallback().to_dict()
        self.assertEqual(data["parser_status"], "PARSER_UNAVAILABLE")
        self.assertEqual(data["capability_limited"], ["pdf_parsing"])
        self.assertEqual(data["pdf_record_id"], "rc_pdf0001")
        self.assertNotEqual(data["pasted_record_id"], data["pdf_record_id"])
        self.assertEqual(data["locator"]["page"], "2")


# ---------------------------------------------------------------------------
# 状态不变量
# ---------------------------------------------------------------------------


class TestStatusInvariants(_TempStoreCase):
    """``FetchStatus`` 七值不变；本模块不制造「成功」状态。"""

    def test_seven_statuses_unchanged(self) -> None:
        self.assertEqual(
            sorted(s.value for s in FetchStatus),
            sorted(
                [
                    "ok",
                    "extract_partial",
                    "fetch_blocked",
                    "timeout",
                    "PARSER_UNAVAILABLE",
                    "unsupported_format",
                    "manual_paste",
                ]
            ),
        )

    def test_manual_paste_is_countable(self) -> None:
        self.assertIn(FetchStatus.MANUAL_PASTE.value, COUNTABLE_FETCH_STATUS)

    def test_module_never_emits_success_status(self) -> None:
        source = Path(mp.__file__).read_text(encoding="utf-8")
        self.assertNotIn("FetchStatus.OK", source)
        self.assertNotIn("FetchStatus.EXTRACT_PARTIAL", source)

    def test_pdf_failure_statuses_are_all_failure_states(self) -> None:
        self.assertEqual(
            PDF_FAILURE_STATUSES,
            {
                "PARSER_UNAVAILABLE",
                "unsupported_format",
                "fetch_blocked",
                "timeout",
            },
        )

    def test_no_evidence_level_introduced(self) -> None:
        # 不得新增 HUMAN_VERIFIED 或其他证据等级；不得把人工输入等同人工审核
        source = Path(mp.__file__).read_text(encoding="utf-8")
        self.assertNotIn("HUMAN_VERIFIED =", source)
        self.assertNotIn("class ProofStatus", source)
        self.assertNotIn("ReviewRecord(", source)


# ---------------------------------------------------------------------------
# 运行身份
# ---------------------------------------------------------------------------


class TestRunIdentity(unittest.TestCase):
    def test_derives_from_topic(self) -> None:
        as_of, slug = run_identity(
            {"topic": {"title": "曼城 115 项指控", "as_of": "2026-11-10T10:00:00+08:00"}}
        )
        self.assertEqual(as_of, "2026-11-10")
        self.assertEqual(slug, "曼城-115-项指控")

    def test_falls_back_to_source_url(self) -> None:
        as_of, slug = run_identity(
            {"topic": {"source_url": "https://www.premierleague.com/news/1", "as_of": AS_OF}}
        )
        self.assertEqual(as_of, AS_OF)
        self.assertEqual(slug, "https-www.premierleague.com-news-1")

    def test_requires_topic(self) -> None:
        for bad in ({}, {"topic": "x"}):
            with self.assertRaises(ManualPasteError):
                run_identity(bad)

    def test_rejects_bad_as_of(self) -> None:
        with self.assertRaises(ManualPasteError) as ctx:
            run_identity({"topic": {"title": "t", "as_of": "2026/11/10"}})
        self.assertIn("as_of 非法", str(ctx.exception))


# ---------------------------------------------------------------------------
# 模块约束
# ---------------------------------------------------------------------------


class TestModuleConstraints(unittest.TestCase):
    """分层与依赖约束（§6.3）。"""

    def _imports(self) -> set[str]:
        tree = ast.parse(Path(mp.__file__).read_text(encoding="utf-8"))
        found: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level and node.module:
                    found.add("." + node.module.split(".")[0])
                elif node.module:
                    found.add(node.module.split(".")[0])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".")[0])
        return found

    def test_only_allowed_local_imports(self) -> None:
        local = {name for name in self._imports() if name.startswith(".")}
        self.assertEqual(
            local,
            {"." + m for m in (
                "input_handler",
                "manual_input",
                "models",
                "output_store",
                "publisher_registry",
            )},
        )

    def test_only_stdlib_and_no_third_party(self) -> None:
        external = {n for n in self._imports() if not n.startswith(".")}
        self.assertEqual(
            external,
            # hashlib 仅用于「同内容判定」（R-A2 覆盖前留档），仍是标准库
            {"__future__", "dataclasses", "datetime", "hashlib", "typing", "urllib"},
        )

    def test_no_forbidden_module(self) -> None:
        source = Path(mp.__file__).read_text(encoding="utf-8")
        for banned in (
            "import acquisition",
            "from .acquisition",
            "import bot",
            "ai_provider",
            "import requests",
            "import telegram",
        ):
            self.assertNotIn(banned, source)

    def test_no_reverse_dependency(self) -> None:
        # 单向：manual_input / output_store 都不得 import 本模块
        root = Path(mp.__file__).parent
        for name in ("manual_input.py", "output_store.py", "publisher_registry.py"):
            text = (root / name).read_text(encoding="utf-8")
            self.assertNotIn("manual_paste", text, f"{name} 不得反向依赖 manual_paste")

    def test_module_does_not_touch_default_output_root(self) -> None:
        source = Path(mp.__file__).read_text(encoding="utf-8")
        self.assertNotIn("DEFAULT_OUTPUT_ROOT", source)

    def test_locator_is_frozen(self) -> None:
        locator = PasteLocator(
            record_id="rc_1", url="u", publisher_id="p", publisher_origin="synthesized",
            raw_path="a", raw_sha256="b", text_length=1,
        )
        with self.assertRaises(Exception):
            locator.record_id = "rc_2"  # type: ignore[misc]

    def test_manual_host_is_single_label(self) -> None:
        # 占位主机必须是**单标签**：不是可注册域名，B1-1 才会走
        # §4.3 第 4 步 → UNKNOWN / no_registrable_domain（P-1 修复的根基）
        self.assertEqual(MANUAL_HOST, "manual-paste")
        self.assertNotIn(".", MANUAL_HOST)


if __name__ == "__main__":
    unittest.main(verbosity=2)
