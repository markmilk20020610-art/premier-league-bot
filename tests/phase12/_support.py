"""FIO-PHASE-12 测试支撑。

沿用本仓库 phase 目录约定：**不放 `__init__.py`**，因此 `unittest discover
-s tests` 不会把本目录算进既有基线（1124 项），本批测试需显式指定目录：

    python -m unittest discover -s tests/phase12 -v

这样做的原因不是偷懒：并入总基线会让「本批新增 N 项、既有零回归」这句话
失去可核对的分子分母 —— 基线数字一变，历史批次的报告就全部对不上了。
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import entities          # noqa: E402
import intel_store       # noqa: E402
import intel_bridge      # noqa: E402


class StoreCase(unittest.TestCase):
    """每个用例一个独立临时库，跑完删干净。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p12_")
        self.db_path = os.path.join(self.tmp, "intel.db")
        self.store = intel_store.open_store(self.db_path)
        self.reg = entities.EntityRegistry(self.store)
        self.reg.seed()

    def tearDown(self):
        try:
            self.store.close()
        except Exception:                          # noqa: BLE001
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 便捷读取 ----
    def candidate_rows(self, status=None):
        return self.reg.ledger.list_candidates(status=status)

    def formal_names(self):
        return sorted(r["canonical_name"] for r in self.store.entities())

    def all_entity_types(self):
        rows = self.store._conn.execute(
            "SELECT entity_type FROM entities").fetchall()
        return sorted(r[0] for r in rows)

    def candidates_only(self):
        rows = self.store._conn.execute(
            "SELECT * FROM entities WHERE substr(entity_type,1,10)='CANDIDATE_'"
        ).fetchall()
        return [dict(r) for r in rows]


def claim_row(claim_id="clm_x", text="", predicate="APPOINTMENT", status="SUPPORTED"):
    return {"claim_id": claim_id, "claim_text": text, "predicate": predicate,
            "claim_status": status, "first_seen_at": "2026-11-19T00:00:00Z",
            "updated_at": "2026-11-19T00:00:00Z"}


def load_json(raw, default=None):
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except Exception:                              # noqa: BLE001
        return default if default is not None else {}
