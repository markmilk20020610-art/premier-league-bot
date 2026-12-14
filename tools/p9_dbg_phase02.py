"""P9 探针：跑 phase02 e2e 并打印 claim 谓词与草稿状态，定位 predicate 改动的影响面。"""
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(r"D:/yuewei-intelligence-dev")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "phase02"))

from tools.phase02 import e2e  # noqa: E402
import intel_store as S  # noqa: E402

d = pathlib.Path(tempfile.mkdtemp(prefix="p9_p02_"))
db = d / "h.db"
report = e2e.run_all(db_path=str(db), out_dir=d, rounds=3)

import sqlite3

con = sqlite3.connect(str(db))
con.row_factory = sqlite3.Row
print("== claims ==")
for c in con.execute("SELECT claim_key, predicate, claim_text FROM claims"):
    print(c["claim_key"], "|", c["predicate"], "|", (c["claim_text"] or "")[:60])
print("== relationships ==")
for r in con.execute("SELECT predicate, verification_status, evidence_refs FROM relationships"):
    print(r["predicate"], r["verification_status"], str(r["evidence_refs"])[:80])
print("== drafts ==")
for dr in con.execute("SELECT platform, review_status, event_id, revision_number FROM drafts"):
    print(dr["platform"], dr["review_status"], dr["event_id"], dr["revision_number"])
con.close()

print("== round drafts ==")
for r in report.get("rounds", []):
    for dd in r.get("drafts", []):
        print(r["round"], dd.get("platform"), dd.get("status"), dd.get("claim_key"), dd.get("reason"))
print("== verdict ==")
v = report.get("verdict", {})
print("passed", v.get("passed"), "of", len(v.get("checks", {})))
for k, val in v.get("checks", {}).items():
    if not val:
        print("FAILED CHECK:", k)
print("dir:", d)
