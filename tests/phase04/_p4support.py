"""FIO-PHASE-04 测试支撑（A/B/C 三线共用）。

为什么不放在 tests/ 根上：本仓库的约定是每个 phase 目录自带 `_support.py`
（见 tests/phase02/_support.py），且各 phase 目录**不放 __init__.py** ——
`discover -s tests` 因此看不到它们，既有 1919 项总数才能保持稳定。
新增 tests/phase04 沿用同一约定：能被 `discover -s tests/phase04` 收集，
不会被 `discover -s tests` 收集。
"""

import contextlib
import os
import shutil
import sys
import tempfile
import unittest

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

import intel_store as S

# 本批会读的环境变量全集：进出测试都要还原，否则一个测试的开关会污染下一个。
_ENV_KEYS = (
    "FIO_INTEL_BRIDGE_ENABLED", "FIO_INTEL_CLAIMS_ENABLED",
    "FIO_INTEL_ENTITIES_ENABLED", "FIO_INTEL_SIGNALS_ENABLED",
    "FIO_INTEL_TRACE_ENABLED", "FIO_INTEL_DB_PATH", "FIO_INTEL_MAX_WRITES",
    "FIO_SIGNAL_MAX_PER_ROUND", "FIO_SIGNAL_COOLDOWN_HOURS",
)


@contextlib.contextmanager
def env(**kv):
    """临时设置环境变量，退出时完整还原（包括「原本不存在」的情况）。"""
    saved = {k: os.environ.get(k) for k in _ENV_KEYS}
    try:
        for k, v in kv.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = str(v)
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def clear_env():
    for k in _ENV_KEYS:
        os.environ.pop(k, None)


class StoreCase(unittest.TestCase):
    """每个测试一个临时库。绝不碰开发仓 data/ 与任何持久库。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fio_p4_")
        self.db_path = os.path.join(self.tmp, "intel.db")
        self.store = S.open_store(self.db_path)
        clear_env()

    def tearDown(self):
        try:
            self.store.close()
        except Exception:                          # noqa: BLE001
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 常用断言 ----
    def rows(self, table):
        return self.store._conn.execute(
            "SELECT COUNT(*) FROM " + table).fetchone()[0]

    def ids(self, table, col):
        return [r[0] for r in self.store._conn.execute(
            "SELECT " + col + " FROM " + table).fetchall()]


# 一轮最小可用的生产输入：两条同事件、互相印证的报道 + 一个事件字典。
def fixture_items():
    return [
        {"link": "https://www.bbc.com/sport/football/1",
         "title": "Chelsea sack Enzo Maresca as head coach",
         "publisher": "BBC Sport",
         "desc": "Chelsea have sacked Enzo Maresca.",
         "published": "2026-11-17T06:00:00+00:00"},
        {"link": "https://www.skysports.com/football/2",
         "title": "Chelsea confirm Enzo Maresca sacking",
         "publisher": "Sky Sports",
         "desc": "Chelsea confirmed the sacking of Enzo Maresca.",
         "published": "2026-11-17T06:10:00+00:00"},
    ]


def fixture_event(event_id="prod_evt_001", fingerprint="fp_sack_maresca",
                  status="MULTIPLE_INDEPENDENT_SOURCES"):
    return {
        "event_id": event_id,
        "title": "Chelsea sack Enzo Maresca as head coach",
        "article_title": "Chelsea sack Enzo Maresca as head coach",
        "evidence_status": status,
        "evidence_url": "https://www.bbc.com/sport/football/1",
        "event_fingerprint": fingerprint,
        "event_type": "APPOINTMENT",
        "evidence_refs": [{"url": "https://www.bbc.com/sport/football/1"}],
        "domains": ["bbc.com", "skysports.com"],
    }


def fixture_claim():
    return {"title": "Chelsea sack Enzo Maresca as head coach",
            "publisher": "BBC Sport", "domain": "bbc.com"}


BRIDGE_ON = dict(FIO_INTEL_BRIDGE_ENABLED="1", FIO_INTEL_CLAIMS_ENABLED="1",
                 FIO_INTEL_ENTITIES_ENABLED="1", FIO_INTEL_SIGNALS_ENABLED="1")
