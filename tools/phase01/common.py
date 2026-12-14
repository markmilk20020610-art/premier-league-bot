#!/usr/bin/env python3
"""FIO-PHASE-01 共用支撑：路径、哈希、稳定 ID、冻结时钟、网络封锁、阶段记录。

本模块只做基础设施，不承载任何业务判断。六条线共用同一份口径，
避免各线自己造一套 ID 规则和时间规则。
"""

from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import socket
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]                      # D:/yuewei-intelligence-dev
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEV_REPO = ROOT
DELIVER = pathlib.Path("D:/英超/deliverables/FIO-PHASE-01")
EVIDENCE = DELIVER / "evidence"
DATA = PKG.parents[1] / "data" / "phase01"
SCHEMAS = PKG.parents[1] / "schemas" / "phase01"
DOCS = PKG.parents[1] / "docs" / "phase01"
PATCH_DIR = PKG / "patches"
VALIDATION = DELIVER / "patch-validation"

WORKBENCH = pathlib.Path("D:/越位情报局")
TOPIC_XLSX = WORKBENCH / "01_课题池" / "课题池_首批82项.xlsx"
STANDARD_V12 = WORKBENCH / "00_编辑规范" / "越位情报局_编辑生产标准_V1.2_可执行版.md"

# 固定"现在"：所有本批产物使用同一时间基准，保证可重复运行。
# 2026-11-16 17:28 CST == 2026-11-16T09:28:00Z
FROZEN_NOW = "2026-11-16T09:28:00+00:00"
FROZEN_NOW_DT = datetime.datetime(2026, 11, 16, 9, 28, 0, tzinfo=datetime.timezone.utc)


def ensure_dirs() -> None:
    for p in (EVIDENCE, EVIDENCE / "lines", DATA, SCHEMAS, DOCS, PATCH_DIR, VALIDATION):
        p.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# 哈希与稳定 ID
# ---------------------------------------------------------------------------
def sha256_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def stable_id(prefix: str, *parts, n: int = 12) -> str:
    """确定性 ID：同一组输入永远得到同一个 ID。

    不带时间、不带随机数、不带自增序号——重复运行必须得到相同的身份，
    否则事件去重、证据引用、草稿追溯都会在第二次运行时失效。
    """
    raw = "\x1f".join(str(p or "") for p in parts)
    return f"{prefix}_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:n]}"


# ---------------------------------------------------------------------------
# 读写
# ---------------------------------------------------------------------------
def write_json(path, obj) -> pathlib.Path:
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
                 encoding="utf-8", newline="\n")
    return p


def write_text(path, text: str) -> pathlib.Path:
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if text.endswith("\n") else text + "\n",
                 encoding="utf-8", newline="\n")
    return p


def read_json(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 时间
# ---------------------------------------------------------------------------
def parse_iso(value):
    """宽松解析 ISO 时间；不可解析返回 None（不抛异常）。"""
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)


def iso(dt: datetime.datetime) -> str:
    return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def hours_between(newer_iso: str, older_iso: str, default=None):
    a, b = parse_iso(newer_iso), parse_iso(older_iso)
    if a is None or b is None:
        return default
    return (a - b).total_seconds() / 3600.0


# ---------------------------------------------------------------------------
# 网络封锁：任何真实出网尝试都会记录并抛错
# ---------------------------------------------------------------------------
class NetworkBlocked(RuntimeError):
    pass


_NET_LOG: list[dict] = []
_NET_INSTALLED = False


def install_network_guard() -> dict:
    """堵死 socket 三个入口。返回可查询的违规记录容器。

    这是"物理隔离"而不是"约定不访问"：即便某个模块内部真的发起了请求，
    也拿不到数据，而且会被记进证据文件。
    """
    global _NET_INSTALLED
    if _NET_INSTALLED:
        return net_report()
    _NET_INSTALLED = True

    def _block(where, target):
        _NET_LOG.append({"where": where, "target": str(target)})
        raise NetworkBlocked(f"FIO-PHASE-01 禁止真实出网：{where} -> {target}")

    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_create = socket.create_connection
    real_getaddrinfo = socket.getaddrinfo

    def connect(self, address, *a, **kw):
        _block("socket.connect", address)

    def connect_ex(self, address, *a, **kw):
        _block("socket.connect_ex", address)

    def create_connection(address, *a, **kw):
        _block("socket.create_connection", address)

    def getaddrinfo(host, *a, **kw):
        _block("socket.getaddrinfo", host)

    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.create_connection = create_connection
    socket.getaddrinfo = getaddrinfo

    def restore():
        socket.socket.connect = real_connect
        socket.socket.connect_ex = real_connect_ex
        socket.create_connection = real_create
        socket.getaddrinfo = real_getaddrinfo

    guard = net_report()
    guard["_restore"] = restore
    return guard


def net_report() -> dict:
    return {"attempts": list(_NET_LOG), "count": len(_NET_LOG), "installed": _NET_INSTALLED}


# ---------------------------------------------------------------------------
# 阶段记录：每条链路的成功 / 失败 / 跳过都必须留痕，不允许静默消失
# ---------------------------------------------------------------------------
OK = "OK"
FAIL = "FAIL"
SKIP = "SKIP"


def stage(name: str, status: str, detail: str = "", **extra) -> dict:
    rec = {"stage": name, "status": status, "detail": detail}
    rec.update(extra)
    return rec


class StageLog:
    """按顺序累积阶段记录，并统计各状态数量。"""

    def __init__(self):
        self.records: list[dict] = []

    def add(self, name, status, detail="", **extra):
        rec = stage(name, status, detail, **extra)
        self.records.append(rec)
        return rec

    def ok(self, name, detail="", **extra):
        return self.add(name, OK, detail, **extra)

    def fail(self, name, detail="", **extra):
        return self.add(name, FAIL, detail, **extra)

    def skip(self, name, detail="", **extra):
        return self.add(name, SKIP, detail, **extra)

    @property
    def counts(self) -> dict:
        out = {OK: 0, FAIL: 0, SKIP: 0}
        for r in self.records:
            out[r["status"]] = out.get(r["status"], 0) + 1
        return out

    @property
    def blocked(self) -> bool:
        return any(r["status"] == FAIL for r in self.records)

    def to_dict(self) -> dict:
        return {"counts": self.counts, "records": self.records}
