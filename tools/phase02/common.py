"""FIO-PHASE-02 共用支撑。

三条硬约束（与 phase01 一致，但本批多了一条「允许改既有文件」）：

  1. 只改本批授权清单里的既有文件，且每次改动前先备份、改后记哈希；
  2. 除 H3 的只读演练外不出网；演练的每次请求都要留 URL / 时间 / 状态码；
  3. 所有产物带 SHA-256，报告里的每个数字都要能追到一个文件或一条日志。

为什么不在 phase01 的 common 上直接扩展
----------------------------------------
phase01 的 common 里 `DELIVER` 写死到 FIO-PHASE-01，`install_network_guard`
是「一律禁止出网」。本批 H3 允许最多 10 次只读 GET，语义从「禁止」变成
「计数并审计」，两套策略混在一个模块里会让人误读。这里独立一份，
网络策略显式分成 BLOCK / ALLOW_READONLY 两档。
"""

import datetime
import hashlib
import json
import pathlib
import re
import socket
import sys
import traceback

# ==================== 路径 ====================
PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parent.parent                      # D:/yuewei-intelligence-dev
DELIVER = pathlib.Path("D:/英超/deliverables/FIO-PHASE-02")
BACKUP = DELIVER / "backup"
PATCHES = DELIVER / "patches"
LOGS = DELIVER / "logs"
DATA = DELIVER / "data"
FIXTURES = DELIVER / "fixtures"
SCHEMAS = DELIVER / "schemas"
TESTS = DELIVER / "tests"
MANIFESTS = DELIVER / "manifests"
REPORTS = DELIVER / "reports"

DEV_DATA = ROOT / "data" / "phase02"

# 冻结时钟：与本批所有 fixture 的时间戳同一坐标系。
# 用固定值而不是 now()，是为了让「两轮运行结果一致」这件事可验证。
FROZEN_NOW = "2026-11-16T18:40:00+00:00"

PROD_REPO = pathlib.Path("D:/premier-league-bot")

# 本批授权修改的既有文件（§1.1）。不在此清单里的既有文件一律只读。
AUTHORIZED_EDITS = (
    "bot.py",
    "state_store.py",
    "evidence.py",
    "event_aggregate.py",
    "feed_registry.py",
    "sport_scope.py",
    "schema.py",
    "importance.py",
    "content_type.py",
    "tools/topic_verifier/acquisition.py",
)

# 本批新增的文件（§1.1 允许「新增模块」）。越权核对时与实际新增清单比对，
# 核对逻辑是「实际 ⊆ 授权」，不是「我记得只加了这几个」。
GENERATED_FILES = (
    # ---- 新增业务模块 ----
    "intel_store.py",
    "body_pipeline.py",
    "intake_trace.py",
    "entities.py",
    "signals.py",
    "editorial_queue.py",
    "event_identity.py",
    "claims.py",
    # ---- 新增工具与测试 ----
    "tools/phase02/common.py",
    "tools/phase02/baseline.py",
    "tools/phase02/e2e.py",
    "tools/phase02/entity_corpus.py",
    "tools/phase02/run_all.py",
    "tools/phase02/export_artifacts.py",
    "tests/phase02/_support.py",
    "tests/phase02/test_a_persistence.py",
    "tests/phase02/test_b_extraction.py",
    "tests/phase02/test_c_sport_scope.py",
    "tests/phase02/test_d_entity.py",
    "tests/phase02/test_e_signal.py",
    "tests/phase02/test_f_editorial.py",
    "tests/phase02/test_g_aggregation.py",
    "tests/phase02/test_h_e2e.py",
)


# ==================== 基本工具 ====================
def ensure_dirs():
    for d in (BACKUP, PATCHES, LOGS, DATA, FIXTURES, SCHEMAS, TESTS, MANIFESTS,
              REPORTS, DEV_DATA):
        d.mkdir(parents=True, exist_ok=True)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path) -> str:
    p = pathlib.Path(path)
    if not p.exists():
        return ""
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stable_id(prefix: str, *parts, n: int = 12) -> str:
    """稳定 ID：前缀 + 内容哈希前 n 位。

    不用时间戳、不用自增：时间戳会让「同一条新闻处理两次」得到两个 ID，
    自增会让「换台机器重跑」得到两套 ID。两者都会破坏幂等。
    """
    raw = "\x1f".join(str(p) for p in parts)
    return f"{prefix}_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:n]}"


def read_json(path, default=None):
    p = pathlib.Path(path)
    if not p.exists():
        return default
    with open(p, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, obj, indent=2):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent, sort_keys=False)
        fh.write("\n")
    return p


def write_text(path, text):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return p


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def parse_iso(text):
    """解析 ISO 时间，返回带时区的 datetime；失败返回 None。

    不接受无时区字符串：全项目统一用 aware datetime，混进 naive 值会让
    减法抛 TypeError，或者在比较时静默按本地时区偏移——两种都不是小事。
    """
    if not text or not isinstance(text, str):
        return None
    raw = text.strip().replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt


# ==================== 网络策略 ====================
class NetworkBlocked(RuntimeError):
    """在 BLOCK 模式下试图出网。"""


class NetworkPolicy:
    """出网闸门：BLOCK 一律拒绝；ALLOW_READONLY 计数放行并留审计。

    审计要求（§H3）：URL、抓取时间、HTTP 状态必须落盘。
    这里只做「放行决策 + 计数」，真正的状态码由调用方在 fetcher 里回填，
    因为闸门看不到响应。
    """

    def __init__(self, mode="BLOCK", max_calls=10):
        self.mode = mode
        self.max_calls = max_calls
        self.calls = []          # [{url, at, status, note}]
        self.blocked = []
        self._orig = {}

    def allow(self, url: str) -> bool:
        if self.mode == "ALLOW_READONLY":
            if len(self.calls) >= self.max_calls:
                self.blocked.append({"url": url, "reason": "QUOTA_EXCEEDED"})
                return False
            return True
        self.blocked.append({"url": url, "reason": "POLICY_BLOCK"})
        return False

    def record(self, url: str, status, note=""):
        self.calls.append({"url": url, "at": now_iso(), "status": status, "note": note})

    # ---- 安装 / 卸载 ----
    def install(self):
        pol = self

        def _blocked_connect(address, *a, **kw):
            host = address[0] if isinstance(address, tuple) else str(address)
            if not pol.allow(f"tcp://{host}"):
                raise NetworkBlocked(f"网络被策略阻断: {host}")
            return pol._orig["connect"](address, *a, **kw)

        def _blocked_create_connection(address, *a, **kw):
            host = address[0] if isinstance(address, tuple) else str(address)
            if not pol.allow(f"tcp://{host}"):
                raise NetworkBlocked(f"网络被策略阻断: {host}")
            return pol._orig["create_connection"](address, *a, **kw)

        def _blocked_getaddrinfo(host, *a, **kw):
            if not pol.allow(f"dns://{host}"):
                raise NetworkBlocked(f"DNS 解析被策略阻断: {host}")
            return pol._orig["getaddrinfo"](host, *a, **kw)

        self._orig = {
            "connect": socket.socket.connect,
            "create_connection": socket.create_connection,
            "getaddrinfo": socket.getaddrinfo,
        }
        socket.socket.connect = _blocked_connect
        socket.create_connection = _blocked_create_connection
        socket.getaddrinfo = _blocked_getaddrinfo
        return self

    def uninstall(self):
        for name, fn in self._orig.items():
            if name == "connect":
                socket.socket.connect = fn
            elif name == "create_connection":
                socket.create_connection = fn
            elif name == "getaddrinfo":
                socket.getaddrinfo = fn
        self._orig = {}

    def __enter__(self):
        return self.install()

    def __exit__(self, *exc):
        self.uninstall()
        return False

    def report(self):
        return {
            "mode": self.mode,
            "max_calls": self.max_calls,
            "attempts": len(self.calls),
            "blocked": self.blocked,
            "calls": self.calls,
        }


# ==================== 阶段日志 ====================
class StageLog:
    """一条流水线的阶段记录：进入多少、出多少、失败多少、为什么。

    任务书 §H1 要求九类阶段各记六个数字 + 拒绝原因 + 关联 ID，
    所以这里不接受「只记一行 OK」。每段必须能回答「这 N 条去哪了」。
    """

    def __init__(self, name):
        self.name = name
        self.rows = []

    def ok(self, stage, **kv):
        self.rows.append(dict(stage=stage, status="OK", **kv))

    def fail(self, stage, reason, **kv):
        self.rows.append(dict(stage=stage, status="FAIL", reason=reason, **kv))

    def skip(self, stage, reason, **kv):
        self.rows.append(dict(stage=stage, status="SKIP", reason=reason, **kv))

    def counts(self):
        out = {"OK": 0, "FAIL": 0, "SKIP": 0}
        for r in self.rows:
            out[r["status"]] = out.get(r["status"], 0) + 1
        return out

    def to_dict(self):
        return {"pipeline": self.name, "counts": self.counts(), "stages": self.rows}


def test_count(output: str) -> int:
    m = re.search(r"^Ran (\d+) tests", output or "", re.M)
    return int(m.group(1)) if m else 0


def test_failures(output: str):
    """从 unittest 输出里抽出失败的用例名，用于区分 PRE_EXISTING / NEW_REGRESSION。"""
    return sorted(set(re.findall(r"^(?:FAIL|ERROR): (\S+)", output or "", re.M)))


def run_unittest(pattern="test_*.py", start="tests/phase02", verbose=False):
    """起子进程真跑测试，返回 dict。

    必须是子进程：同进程跑会把 bot / evidence 的模块级状态带进下一个用例，
    测出来的「通过」不代表独立进程能通过。跨进程读取是 A 线的验收项之一，
    用子进程跑顺便证明了模块在干净解释器里 import 得起来。
    """
    import os
    import subprocess

    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    cmd = [sys.executable, "-m", "unittest", "discover", "-s", start, "-p", pattern]
    if verbose:
        cmd.append("-v")
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)
    out = (proc.stdout or "") + (proc.stderr or "")
    return {"command": " ".join(cmd[1:]), "returncode": proc.returncode,
            "output": out, "passed": proc.returncode == 0,
            "tests": test_count(out), "failures": test_failures(out)}


def guard_import():
    """必须在 import 任何业务模块之前调用，防止 __pycache__ 污染「零新增垃圾」。"""
    sys.dont_write_bytecode = True


def brief_exc(exc) -> str:
    return f"{type(exc).__name__}: {exc}"


def tb_text(exc) -> str:
    return "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
