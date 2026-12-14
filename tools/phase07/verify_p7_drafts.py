"""运行时验证 P7-01 草案：不应用，只把打好的副本加载进来跑真实断言。

为什么要这一步：`py_compile` 只证明「语法对」，不证明「问题被解决」。
PHASE-06 的教训是——验证脚本和交付的 .diff 必须同源，所以这里直接
import make_patch_drafts 的常量，自己再替换一遍，替换串一模一样。
"""

import importlib.util
import json
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools", "phase07"))

import make_patch_drafts as M


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def build_candidate():
    with open(os.path.join(REPO, M.TARGET), encoding="utf-8") as f:
        src = f.read()
    assert src.count(M.P701_OLD) == 1
    patched = src.replace(M.P701_OLD, M.P701_NEW)
    tmp = tempfile.mkdtemp(prefix="fio_p7_verify_")
    path = os.path.join(tmp, "intel_store_p701.py")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(patched)
    return path


def main():
    path = build_candidate()
    T = load_module("intel_store_p701", path)
    d = tempfile.mkdtemp(prefix="fio_p7_db_")
    st = T.open_store(os.path.join(d, "p701.db"))
    ok = True
    try:
        st.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b", confidence=0.7,
            verification_status="UNVERIFIED",
            evidence_refs=[{"claim_id": "c1",
                            "evidence_ids": ["e1", "e1"], "raw_ids": ["r1", "r1"]}])
        refs = json.loads(st._conn.execute(
            "SELECT evidence_refs FROM relationships").fetchone()["evidence_refs"])
        print("首写去重：", refs)
        if refs[0]["evidence_ids"] != ["e1"]:
            ok = False
            print("  FAIL 首写仍保留重复")
        if refs[0]["raw_ids"] != ["r1"]:
            ok = False
            print("  FAIL raw_ids 未去重")

        # 第二次写入仍必须并集
        st.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b", confidence=0.7,
            verification_status="UNVERIFIED",
            evidence_refs=[{"claim_id": "c1", "evidence_ids": ["e2"]}])
        refs = json.loads(st._conn.execute(
            "SELECT evidence_refs FROM relationships").fetchone()["evidence_refs"])
        print("二次合并：", refs)
        if refs[0]["evidence_ids"] != ["e1", "e2"]:
            ok = False
            print("  FAIL 合并路径被破坏")

        # 跨 claim 仍各自独立
        st.upsert_relationship(
            "ent_a", "HEAD_COACH_OF", "ent_b", confidence=0.7,
            verification_status="UNVERIFIED",
            evidence_refs=[{"claim_id": "c2", "evidence_ids": ["e9"]}])
        refs = json.loads(st._conn.execute(
            "SELECT evidence_refs FROM relationships").fetchone()["evidence_refs"])
        print("跨 claim：", refs)
        if [r["claim_id"] for r in refs] != ["c1", "c2"]:
            ok = False
            print("  FAIL 不同 claim 被错误合并")

        # 行数仍是 1
        n = st._conn.execute("SELECT COUNT(*) FROM relationships").fetchone()[0]
        print("关系行数：", n)
        if n != 1:
            ok = False
            print("  FAIL 产生了额外行")
    finally:
        st.close()

    print()
    print("P7-01 草案判定：", "PASS 首写去重且不破坏合并" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
