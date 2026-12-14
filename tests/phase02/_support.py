"""测试共用支撑。

两条原则：
1. 每个用例自己建临时库，不共享全局状态——否则「通过」可能只是上一个用例的残留；
2. 跨进程用例必须真的起子进程，不能用「新开一个连接」冒充。
"""

import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import intel_store as S   # noqa: E402

FIXTURE_BASE = ROOT / "tools" / "phase01"
MANIFEST = FIXTURE_BASE / "fixtures" / "manifest.json"


def load_manifest():
    import json
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def fixture_bytes(spec):
    """manifest 里的 path 是相对 `tools/phase01/` 的（不是相对 fixtures/）。"""
    return (FIXTURE_BASE / spec["path"].replace("\\", "/")).read_bytes()


def all_fixtures():
    """返回 [(fixture_id, group, spec, bytes)]，news 在前 anomaly 在后。"""
    m = load_manifest()
    out = []
    for group in ("news", "anomaly"):
        for spec in m.get(group, []):
            out.append((spec["fixture_id"], group, spec, fixture_bytes(spec)))
    return out


def fixtures_of(group):
    m = load_manifest()
    return [(s["fixture_id"], group, s, fixture_bytes(s)) for s in m.get(group, [])]


def temp_db(name="intel.db"):
    d = tempfile.mkdtemp(prefix="fio02-")
    return os.path.join(d, name)


def run_py(code, timeout=120):
    """在干净解释器里跑一段代码，返回 (returncode, stdout+stderr)。"""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
               PYTHONPATH=str(ROOT))
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=timeout)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def seed_event(store, *, event_id="ev_test01", title="Chelsea sack head coach",
               claim_keys=None, status="SINGLE_SOURCE", importance="A",
               groups=1):
    """建一个最小可用事件：source → raw → claim → evidence → event。

    `evidence_refs` 必须写上：数据契约要求「Event 关联多 Claim」的同时
    也要能指回证据，否则「这个事件凭什么这么判」在库里查不到依据。
    """
    src = store.upsert_source("bbc.co.uk", name="BBC Sport",
                              credibility_tier="TIER1")
    claim_ids, evidence_ids = [], []
    for i, ck in enumerate(claim_keys or ["chelsea#APPOINTMENT"]):
        raw = store.upsert_raw_item(
            src, url=f"https://bbc.co.uk/{event_id}/{i}",
            canonical_url=f"bbc.co.uk/{event_id}/{i}", title=title,
            published_at="2026-11-16T06:40:00+00:00",
            content_hash=f"{event_id}-{i}")
        cid = store.upsert_claim(claim_key=ck, claim_text=title,
                                 predicate="APPOINTMENT", subject_key="chelsea")
        eid = store.add_evidence(cid, stance=S.SUPPORTS, source_id=src, raw_id=raw,
                                 independence_group="bbc.co.uk", quote=title)
        claim_ids.append(cid)
        evidence_ids.append(eid)
    store.upsert_event(event_id=event_id, title=title,
                       event_type="APPOINTMENT", importance=importance,
                       evidence_status=status, independent_groups=groups,
                       claim_ids=claim_ids,
                       evidence_refs=[
                           {"claim_id": c, "evidence_ids": [e]}
                           for c, e in zip(claim_ids, evidence_ids)],
                       domains=["bbc.co.uk"],
                       payload={"article_count": 1})
    return {"event_id": event_id, "claim_ids": claim_ids,
            "evidence_ids": evidence_ids, "source_id": src}


class StoreCase(unittest.TestCase):
    """带自动清理的库测试基类。"""

    def setUp(self):
        self.path = temp_db()
        self.store = S.IntelStore(self.path)

    def tearDown(self):
        try:
            self.store.close()
        except Exception:
            pass
        for suffix in ("", "-wal", "-shm"):
            p = pathlib.Path(self.path + suffix)
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass
