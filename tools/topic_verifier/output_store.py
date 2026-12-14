"""输出存储与原始材料快照（T2 · B1-4）。

职责
----
把「一次核验产出了什么」落到磁盘上，并保留可回溯的原始材料：

* 规范化输出目录 ``<root>/<as_of>/<slug>/``；
* 原始抓取材料**逐字节**快照（``raw/``）；
* 处理后的结果（``processed/``，JSON）；
* 所有写入走**原子替换**，中途失败不留半截正式文件。

**与 T1 的 ``storage.py`` 是两回事**（D-1 裁决，2026-11-09）：
``storage.py`` 是 SQLite 追加式实体存储（``Store``、版本链、追加式守卫）；
本模块只碰文件系统，不建库、不建表、不碰 SQLite。两者并存、互不覆盖。

目录布局
--------
::

    <root>/                          # 默认 tools/topic_verifier/output/
        <as_of>/                     # YYYY-MM-DD
            <slug>/                  # 主题短名，已净化
                meta.json            # 运行级元数据（只写一次）
                raw/
                    <record_id>__<sha12>.<ext>          # 原始字节，逐字节保真
                    <record_id>__<sha12>.<ext>.meta.json # 该快照的来源元数据
                processed/
                    <record_id>__<sha12>.json           # 处理后的 Record
                    <name>__<sha12>.json                # 其他结构化输出

文件名里的 ``<sha12>`` 是**内容哈希前 12 位**，这带来三个性质：

1. 同一内容重复保存 → 路径相同 → **幂等**，不产生重复文件；
2. 同一记录内容变了 → 哈希变 → 新文件，**旧文件不被覆盖**（追加不覆盖）；
3. 不同记录 → ``record_id`` 不同 → **不会互相覆盖**。

原子写入
--------
临时文件用 ``tempfile.mkstemp`` 建在**目标文件所在目录**（同一文件系统），
写完 ``flush`` + ``fsync`` 后 ``os.replace`` 换名。因此：

* 换名是原子操作，读者永远看不到半截文件；
* 失败时 ``unlink`` 临时文件，正式文件保持原样（或根本不存在）。

依据
----
``IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL`` §6.1（新增理由）、§6.2 第 8 行
（``output/<as_of>/<slug>/`` 目录、原子写、追加不覆盖、``raw/`` 快照）、
§6.3（L1 层，允许依赖 L0）、§7.5 D-10（输出目录不可写须明确报错，
不得静默丢弃）。

硬约束
------
* 不 import ``acquisition.py``（那是 L2）。``FetchOutcome`` 通过**属性鸭子类型**
  消费，避免分层倒置。
* 不 import ``bot.py`` / ``ai_provider.py``，不写 ``state.json``。
* 路径片段一律先校验再拼接，防路径穿越。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

from .models import Record, stable_id

__all__ = [
    "DEFAULT_OUTPUT_ROOT",
    "META_FILENAME",
    "PROCESSED_DIRNAME",
    "RAW_DIRNAME",
    "SCHEMA_VERSION",
    "STORE_VERSION",
    "OutputStore",
    "OutputStoreError",
    "OutputWriteError",
    "RawSnapshot",
    "UnsafePathError",
    "make_slug",
    "normalize_as_of",
    "record_id_for_url",
]


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

#: 目录布局与文件命名。
RAW_DIRNAME = "raw"
PROCESSED_DIRNAME = "processed"
META_FILENAME = "meta.json"

#: 写入格式版本。改动序列化结构时递增，便于日后识别旧快照。
SCHEMA_VERSION = "1"
STORE_VERSION = "topic-verifier-output/1"

#: 临时文件前缀/后缀。前缀以 ``.`` 开头，便于人工识别与清理。
TMP_PREFIX = ".tmp-"
TMP_SUFFIX = ".part"

#: slug 最大长度。过长会撞 Windows 路径上限。
MAX_SLUG_CHARS = 60

#: 默认输出根目录（§5 T2「``output_store.py`` 只写 ``tools/topic_verifier/output/``」）。
DEFAULT_OUTPUT_ROOT = Path(__file__).resolve().parent / "output"

_AS_OF_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_SAFE_SUFFIX_RE = re.compile(r"^[a-z0-9]{1,8}$")
#: 只保留「字母/数字/下划线/连字符/点」，其余（含空白与标点）折成 ``-``。
#: ``\w`` 在 Python 3 的 str 上是 Unicode 感知的，因此中文/日文/俄文都保留——
#: 路径安全靠「分隔符与穿越校验」，不靠把非 ASCII 抹平。
_SLUG_SPLIT_RE = re.compile(r"[^\w\-.]+", re.UNICODE)

#: Windows 保留设备名。作为目录名会失败或行为诡异，必须避开。
_WINDOWS_RESERVED = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)

#: 原始快照的扩展名推断表。
_EXT_BY_FORMAT = {
    "html": ".html",
    "pdf": ".pdf",
    "json": ".json",
    "text": ".txt",
}


# ---------------------------------------------------------------------------
# 异常
# ---------------------------------------------------------------------------


class OutputStoreError(RuntimeError):
    """输出存储的基础异常。D-10：必须明确报错，不得静默丢弃。"""


class UnsafePathError(OutputStoreError):
    """路径片段未通过校验（空、``..``、分隔符、绝对路径、非法字符）。"""


class OutputWriteError(OutputStoreError):
    """写盘失败（权限、磁盘满、目录不可写等）。"""


# ---------------------------------------------------------------------------
# 路径片段校验与规范化
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _check_component(value: Any, field_name: str) -> str:
    """校验单个路径片段。

    拒绝：非字符串、空、``.``/``..``、含路径分隔符或 NUL、绝对路径、
    带盘符、含控制字符、超过 80 字符。这是防路径穿越的第一道闸。
    """
    if not isinstance(value, str):
        raise UnsafePathError(f"{field_name} 必须是字符串，得到 {type(value).__name__}")
    text = value.strip()
    if not text:
        raise UnsafePathError(f"{field_name} 不能为空")
    if text in (".", ".."):
        raise UnsafePathError(f"{field_name} 不能是 {text!r}")
    if "/" in text or "\\" in text:
        raise UnsafePathError(f"{field_name} 不得包含路径分隔符：{value!r}")
    if "\x00" in text:
        raise UnsafePathError(f"{field_name} 不得包含 NUL：{value!r}")
    if any(ord(ch) < 32 for ch in text):
        raise UnsafePathError(f"{field_name} 不得包含控制字符：{value!r}")
    # Windows 盘符与 UNC 前缀
    if len(text) >= 2 and text[1] == ":":
        raise UnsafePathError(f"{field_name} 不得是盘符路径：{value!r}")
    if text.startswith("~"):
        raise UnsafePathError(f"{field_name} 不得以 ~ 开头：{value!r}")
    if len(text) > 80:
        raise UnsafePathError(f"{field_name} 过长（{len(text)} > 80）：{value[:40]!r}…")
    return text


def _check_id(value: Any, field_name: str) -> str:
    """校验 ``record_id`` / ``name`` 这类**标识符**片段。

    比 :func:`_check_component` 更严：只允许 ASCII 字母数字开头，其后
    仅 ``[A-Za-z0-9._-]``，最长 80。中文 slug 走 ``_check_component``，
    标识符不走——ID 由 :func:`~tools.topic_verifier.models.stable_id` 生成，
    本来就该是 ASCII。
    """
    text = _check_component(value, field_name)
    if not _SAFE_ID_RE.match(text):
        raise UnsafePathError(
            f"{field_name} 只允许 ASCII 字母数字开头，其后限 [A-Za-z0-9._-]，"
            f"最长 80：{value!r}"
        )
    return text


def normalize_as_of(value: Any) -> str:
    """把 ``as_of`` 规整为 ``YYYY-MM-DD``。

    接受 ``date`` / ``datetime`` / 已是该格式的字符串；其余一律拒绝。
    不接受任意字符串——``as_of`` 会直接成为目录名。
    """
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = _check_component(value, "as_of")
    if not _AS_OF_RE.match(text):
        raise UnsafePathError(f"as_of 必须是 YYYY-MM-DD：{value!r}")
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise UnsafePathError(f"as_of 不是合法日期：{value!r}（{exc}）") from exc
    return text


def make_slug(value: Any) -> str:
    """把任意标题/主题名净化成安全的目录名。

    规则：去首尾空白 → 转小写 → 非「字母数字下划线连字符点」折成 ``-``
    → 折叠连续 ``-`` → 去首尾 ``-.`` → 截断 :data:`MAX_SLUG_CHARS`
    → 空则 ``untitled`` → 撞 Windows 保留名则加前缀。

    **保留 Unicode 字母**：中文/日文标题会原样保留，不会全部退化成
    ``untitled``（否则不同主题会挤进同一个目录）。
    """
    text = "" if value is None else str(value)
    slug = _SLUG_SPLIT_RE.sub("-", text.strip().lower())
    slug = re.sub(r"-{2,}", "-", slug).strip("-.")
    if not slug or slug in (".", ".."):
        return "untitled"
    slug = slug[:MAX_SLUG_CHARS].rstrip("-. ")
    if not slug:
        return "untitled"
    if slug.split(".")[0] in _WINDOWS_RESERVED:
        slug = f"x-{slug}"
    return slug


def _check_suffix(suffix: str) -> str:
    text = _check_component(suffix, "suffix").lstrip(".")
    if not _SAFE_SUFFIX_RE.match(text):
        raise UnsafePathError(f"suffix 只允许小写字母数字（1-8 位）：{suffix!r}")
    return "." + text


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


# ---------------------------------------------------------------------------
# 原子写入
# ---------------------------------------------------------------------------


def _atomic_write_bytes(target: Path, data: bytes) -> Path:
    """把 ``data`` 原子写入 ``target``。

    临时文件建在 ``target.parent``（同一文件系统），``fsync`` 后
    ``os.replace``。任何失败都清理临时文件并把异常包装为
    :class:`OutputWriteError`。
    """
    parent = target.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OutputWriteError(f"无法创建目录 {parent}：{exc}") from exc

    tmp_path: str | None = None
    try:
        fd, tmp_path = tempfile.mkstemp(
            dir=str(parent), prefix=TMP_PREFIX, suffix=target.suffix + TMP_SUFFIX
        )
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
        return target
    except OSError as exc:
        raise OutputWriteError(f"写入失败 {target}：{exc}") from exc
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _atomic_write_json(target: Path, payload: Any) -> Path:
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return _atomic_write_bytes(target, text.encode("utf-8"))


# ---------------------------------------------------------------------------
# 结果类型
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RawSnapshot:
    """一份已落盘的原始材料快照。"""

    record_id: str
    path: Path
    meta_path: Path
    sha256: str
    size: int
    url: str = ""
    final_url: str = ""
    publisher_id: str = ""
    content_type: str = ""
    detected_format: str = ""

    @property
    def content_length(self) -> int:
        return self.size


# ---------------------------------------------------------------------------
# 主类
# ---------------------------------------------------------------------------


class OutputStore:
    """输出目录、原子写入与原始快照的唯一入口。

    一个实例对应一个输出根目录。方法都是**无状态**的：同样的参数得到
    同样的路径，不依赖实例内部累积状态（便于并发与重跑）。
    """

    def __init__(self, root: str | Path | None = None) -> None:
        base = DEFAULT_OUTPUT_ROOT if root is None else Path(root)
        self._root = Path(base).expanduser().absolute()

    # -- 基本属性 ---------------------------------------------------------

    @property
    def root(self) -> Path:
        return self._root

    def run_dir(self, as_of: Any, slug: Any) -> Path:
        """``<root>/<as_of>/<slug>``，只计算路径，不创建。"""
        return self._root / normalize_as_of(as_of) / self._safe_slug(slug)

    @staticmethod
    def _safe_slug(slug: Any) -> str:
        # 已经是合法目录名就原样保留（避免把 "untitled" 之类再折一次），
        # 否则净化。两种情况都必须通过 _check_component。
        text = _check_component(slug, "slug")
        if text == make_slug(text):
            return text
        return make_slug(text)

    def ensure_run_dir(self, as_of: Any, slug: Any) -> Path:
        """创建运行目录并写入 ``meta.json``（已存在则不覆盖）。"""
        directory = self.run_dir(as_of, slug)
        try:
            (directory / RAW_DIRNAME).mkdir(parents=True, exist_ok=True)
            (directory / PROCESSED_DIRNAME).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise OutputWriteError(f"无法创建运行目录 {directory}：{exc}") from exc
        meta_path = directory / META_FILENAME
        if not meta_path.exists():
            _atomic_write_json(
                meta_path,
                {
                    "schema_version": SCHEMA_VERSION,
                    "store_version": STORE_VERSION,
                    "as_of": normalize_as_of(as_of),
                    "slug": self._safe_slug(slug),
                    "created_at": _now_iso(),
                },
            )
        return directory

    # -- 原始材料快照 -----------------------------------------------------

    def save_raw(
        self,
        as_of: Any,
        slug: Any,
        *,
        record_id: Any,
        data: bytes,
        suffix: str = "html",
        url: str = "",
        final_url: str = "",
        publisher_id: str = "",
        content_type: str = "",
        detected_format: str = "",
        extra: Mapping[str, Any] | None = None,
    ) -> RawSnapshot:
        """保存一份原始材料快照，**逐字节**保真（不做任何改写）。

        同一 ``record_id`` + 同一内容 → 同一路径（幂等）；
        内容变了 → 新路径，旧文件保留。
        """
        if not isinstance(data, (bytes, bytearray)):
            raise OutputStoreError(
                f"原始材料必须是 bytes，得到 {type(data).__name__}"
                "（不得为了保存而把 HTML 改写成 str）"
            )
        payload = bytes(data)
        rid = _check_id(record_id, "record_id")
        ext = _check_suffix(suffix)
        digest = _sha256_bytes(payload)
        directory = self.ensure_run_dir(as_of, slug)
        raw_dir = directory / RAW_DIRNAME
        path = raw_dir / f"{rid}__{digest[:12]}{ext}"
        _atomic_write_bytes(path, payload)

        meta_path = raw_dir / f"{rid}__{digest[:12]}{ext}.meta.json"
        meta = {
            "schema_version": SCHEMA_VERSION,
            "record_id": rid,
            "url": url,
            "final_url": final_url,
            "publisher_id": publisher_id,
            "content_type": content_type,
            "detected_format": detected_format,
            "sha256": digest,
            "content_length": len(payload),
            "stored_at": _now_iso(),
        }
        if extra:
            meta["extra"] = dict(extra)
        _atomic_write_json(meta_path, meta)
        return RawSnapshot(
            record_id=rid,
            path=path,
            meta_path=meta_path,
            sha256=digest,
            size=len(payload),
            url=url,
            final_url=final_url,
            publisher_id=publisher_id,
            content_type=content_type,
            detected_format=detected_format,
        )

    def save_fetch_outcome(
        self,
        as_of: Any,
        slug: Any,
        outcome: Any,
        *,
        record_id: Any,
        publisher_id: str = "",
    ) -> RawSnapshot:
        """保存一个 B1-2 ``FetchOutcome`` 的原始响应体。

        ``outcome`` 通过**属性鸭子类型**消费，不 import ``acquisition.py``
        （那是 L2，本模块是 L1）。``record_id`` 必填——它是文件名与记录
        身份的绑定锚点，不允许本模块自行猜测。

        ``FetchOutcome`` 本身不带 ``publisher_id``（那是 ``Record`` 的字段），
        需要保持关联时由调用方传入 ``record.publisher_id``。
        """
        body = getattr(outcome, "body", b"") or b""
        detected = str(getattr(outcome, "detected_format", "") or "")
        mime = str(getattr(outcome, "mime", "") or "")
        suffix = _EXT_BY_FORMAT.get(detected)
        if suffix is None:
            suffix = ".pdf" if mime == "application/pdf" else ".html"
        return self.save_raw(
            as_of,
            slug,
            record_id=record_id,
            data=body,
            suffix=suffix.lstrip("."),
            url=str(getattr(outcome, "url", "") or ""),
            final_url=str(getattr(outcome, "final_url", "") or ""),
            publisher_id=publisher_id,
            content_type=str(getattr(outcome, "content_type", "") or ""),
            detected_format=detected,
            extra={
                "http_status": getattr(outcome, "http_status", None),
                "charset": getattr(outcome, "charset", ""),
                "truncated": bool(getattr(outcome, "truncated", False)),
                "elapsed_ms": getattr(outcome, "elapsed_ms", 0),
                "status": getattr(getattr(outcome, "status", None), "value", ""),
                "error_kind": getattr(outcome, "error_kind", ""),
                "fetched_at": getattr(outcome, "fetched_at", ""),
                "body_sha256": getattr(outcome, "body_sha256", ""),
            },
        )

    # -- 处理后的输出 -----------------------------------------------------

    def save_processed(self, as_of: Any, slug: Any, record: Record) -> Path:
        """保存一条 T1 ``Record``（正文 + 元数据），与原始快照分开存放。

        **空正文不会被伪装成成功**：``fetch_status`` 原样落盘，
        ``extract_partial`` 就是 ``extract_partial``，不做任何升级。
        """
        if not isinstance(record, Record):
            raise OutputStoreError(
                f"save_processed 需要 models.Record，得到 {type(record).__name__}"
            )
        rid = _check_id(record.record_id, "record_id")
        payload = record.to_dict()
        payload.setdefault("_raw_text_length", len(record.raw_text or ""))
        text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        digest = _sha256_text(text)
        directory = self.ensure_run_dir(as_of, slug)
        path = directory / PROCESSED_DIRNAME / f"{rid}__{digest[:12]}.json"
        _atomic_write_bytes(path, text.encode("utf-8"))
        return path

    def save_json(
        self,
        as_of: Any,
        slug: Any,
        *,
        name: Any,
        payload: Any,
        kind: str = PROCESSED_DIRNAME,
    ) -> Path:
        """保存任意结构化输出（如 ``report``）。``name`` 也走路径校验。"""
        safe_name = _check_id(name, "name")
        if kind not in (PROCESSED_DIRNAME, RAW_DIRNAME):
            raise UnsafePathError(f"kind 只允许 {PROCESSED_DIRNAME}/{RAW_DIRNAME}：{kind!r}")
        text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        digest = _sha256_text(text)
        directory = self.ensure_run_dir(as_of, slug)
        path = directory / kind / f"{safe_name}__{digest[:12]}.json"
        _atomic_write_bytes(path, text.encode("utf-8"))
        return path

    def save_records(
        self, as_of: Any, slug: Any, records: Any
    ) -> tuple[list[Path], list[tuple[str, str]]]:
        """批量保存 ``Record``，**单条失败不影响其余**。

        返回 ``(已保存路径, [(record_id, 错误信息), ...])``。

        失败策略（对应需求 E 与 D-10）：

        * 部分失败 → 照常返回，调用方**必须**检查第二个返回值；
        * **全部失败** → 说明是目录级问题（不可写、磁盘满），抛
          :class:`OutputWriteError`，**绝不静默丢弃**。
        """
        saved: list[Path] = []
        failed: list[tuple[str, str]] = []
        items = list(records)
        for record in items:
            try:
                saved.append(self.save_processed(as_of, slug, record))
            except (OutputStoreError, OSError) as exc:
                failed.append((str(getattr(record, "record_id", "") or ""), str(exc)))
        if items and not saved and failed:
            raise OutputWriteError(
                f"{len(failed)} 条记录全部写入失败，输出目录不可用：{failed[0][1]}"
            )
        return saved, failed

    # -- 读取 -------------------------------------------------------------

    def list_raw(self, as_of: Any, slug: Any, record_id: Any | None = None) -> list[Path]:
        """列出原始快照（按路径排序，确定性）。``record_id`` 为空则列全部。"""
        directory = self.run_dir(as_of, slug) / RAW_DIRNAME
        if not directory.is_dir():
            return []
        paths = [
            p
            for p in sorted(directory.iterdir())
            if p.is_file() and not p.name.startswith(TMP_PREFIX) and not p.name.endswith(".meta.json")
        ]
        if record_id is None:
            return paths
        prefix = _check_id(record_id, "record_id") + "__"
        return [p for p in paths if p.name.startswith(prefix)]

    def load_raw_meta(self, as_of: Any, slug: Any, record_id: Any) -> list[dict[str, Any]]:
        """读取某记录全部原始快照的元数据（按路径排序）。"""
        out: list[dict[str, Any]] = []
        for path in self.list_raw(as_of, slug, record_id):
            meta_path = path.with_name(path.name + ".meta.json")
            if meta_path.is_file():
                out.append(json.loads(meta_path.read_text(encoding="utf-8")))
        return out

    def list_processed(self, as_of: Any, slug: Any, record_id: Any | None = None) -> list[Path]:
        directory = self.run_dir(as_of, slug) / PROCESSED_DIRNAME
        if not directory.is_dir():
            return []
        paths = [
            p for p in sorted(directory.iterdir())
            if p.is_file() and not p.name.startswith(TMP_PREFIX)
        ]
        if record_id is None:
            return paths
        prefix = _check_id(record_id, "record_id") + "__"
        return [p for p in paths if p.name.startswith(prefix)]

    def load_processed(self, as_of: Any, slug: Any, record_id: Any) -> Record:
        """读回一条 ``Record``。

        必须**恰好一条**匹配；0 条抛 ``FileNotFoundError``，多条抛
        :class:`OutputStoreError`（提示改用 :meth:`iter_processed`）。
        不做「猜最新」——文件名的哈希段是内容哈希，与时间无关。
        """
        paths = self.list_processed(as_of, slug, record_id)
        if not paths:
            raise FileNotFoundError(
                f"未找到 record_id={record_id!r} 的处理结果（{self.run_dir(as_of, slug)}）"
            )
        if len(paths) > 1:
            raise OutputStoreError(
                f"record_id={record_id!r} 有 {len(paths)} 份处理结果，"
                "请改用 iter_processed() 明确选择"
            )
        data = json.loads(paths[0].read_text(encoding="utf-8"))
        data.pop("_raw_text_length", None)
        return Record.from_dict(data)

    def iter_processed(self, as_of: Any, slug: Any) -> Iterator[tuple[Path, Record]]:
        for path in self.list_processed(as_of, slug):
            data = json.loads(path.read_text(encoding="utf-8"))
            data.pop("_raw_text_length", None)
            yield path, Record.from_dict(data)

    def list_runs(self) -> list[tuple[str, str]]:
        """列出全部 ``(as_of, slug)``，按字典序。"""
        runs: list[tuple[str, str]] = []
        if not self._root.is_dir():
            return runs
        for day in sorted(self._root.iterdir()):
            if not day.is_dir() or not _AS_OF_RE.match(day.name):
                continue
            for topic in sorted(day.iterdir()):
                if topic.is_dir():
                    runs.append((day.name, topic.name))
        return runs

    # -- 维护 -------------------------------------------------------------

    def cleanup_temp_files(self, as_of: Any | None = None, slug: Any | None = None) -> int:
        """删除遗留的临时文件，返回删除数量。

        正常流程不会留下临时文件（``finally`` 已清理）；本方法是给
        「进程被强杀」这种情况的兜底。
        """
        if as_of is not None and slug is not None:
            base = self.run_dir(as_of, slug)
        elif as_of is not None:
            base = self._root / normalize_as_of(as_of)
        else:
            base = self._root
        if not base.is_dir():
            return 0
        removed = 0
        for path in base.rglob(f"{TMP_PREFIX}*{TMP_SUFFIX}"):
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
        return removed


def record_id_for_url(url: str) -> str:
    """按 T1 的 ID 规则从 URL 派生 ``record_id``。

    仅作便利函数。**调用方手上有 ``Record`` 时应直接传 ``record.record_id``**，
    不要用本函数重新派生——规范化口径不同会得到不同 ID。
    """
    return stable_id("rc", url)
