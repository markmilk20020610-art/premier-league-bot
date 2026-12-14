"""生成 PHASE-07 的补丁草案（全部**不应用**，只产出 .diff + 编译验证）。

与 PHASE-06 的教训对齐：交付的 .diff 必须与验证脚本用**同一组替换常量**生成，
否则「验证过的」和「交付的」是两份东西。本脚本把常量定义在这里，
verify_p7_drafts.py 直接 import 本模块的常量去跑运行时验证。

本批产出：
    P7-01  intel_store.py  关系证据**首写分支**也去重（P6-02 的收尾缺口）
    P5-02 / P5-03          不重造，只把 PHASE-05 原件拷入并复核 dry-run
                           （重造会产生两份可能漂移的 diff，那才是风险）
"""

import difflib
import os
import py_compile
import shutil
import subprocess
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = r"D:\英超\deliverables\FIO-PHASE-07-EXECUTION-01\patches"
P5_PATCHES = r"D:\英超\deliverables\FIO-PHASE-05-EXECUTION-01\patches"

# ---------- P7-01：首写也走合并 ----------
# 现状（P6-02 之后）：
#     merged = list(evidence_refs or [])
#     try: 已有行 → merged = _merge_rel_refs(旧, 新)
#     没有已有行 → merged 保持原样，**同批次重复不去重**
# 修法：把首写也塞进合并函数，与「已有行」路径共用同一套规则。
P701_OLD = """        merged = list(evidence_refs or [])
        try:
            existing = self._conn.execute(
                "SELECT evidence_refs FROM relationships WHERE relationship_id=?",
                (rid,)).fetchone()
            if existing and existing["evidence_refs"]:
                merged = _merge_rel_refs(_loads(existing["evidence_refs"], []),
                                         evidence_refs or [])
        except Exception:                          # noqa: BLE001
            merged = list(evidence_refs or [])"""

P701_NEW = """        # FIO-PHASE-07 C 线（P7-01）：首写分支也要去重。
        # P6-02 只让「已有行」走合并，于是 upsert 一次传
        # ["evd_1","evd_1"] 会原样存两条 —— 指向同一 ID，但
        # 「几条证据支持」的计数虚高一倍。从空集开始合并即可，
        # 与后续路径共用同一套规则，不再有两条代码路径。
        merged = _merge_rel_refs([], evidence_refs or [])
        try:
            existing = self._conn.execute(
                "SELECT evidence_refs FROM relationships WHERE relationship_id=?",
                (rid,)).fetchone()
            if existing and existing["evidence_refs"]:
                merged = _merge_rel_refs(_loads(existing["evidence_refs"], []),
                                         evidence_refs or [])
        except Exception:                          # noqa: BLE001
            pass"""

TARGET = "intel_store.py"
OUT_NAME = "P7-01_rel_refs_first_write_dedup.diff"

# PHASE-05 遗留件：只复核，不重造
LEGACY = [("P5-02_entities.diff", "entities.py"),
          ("P5-03_intel_bridge.diff", "intel_bridge.py"),
          ("P5-01_bot.diff", "bot.py")]


def build_p701():
    with open(os.path.join(REPO, TARGET), encoding="utf-8") as f:
        src = f.read()
    n = src.count(P701_OLD)
    assert n == 1, "P7-01 锚点在 %s 中出现 %d 次，不唯一" % (TARGET, n)
    patched = src.replace(P701_OLD, P701_NEW)
    d = "".join(difflib.unified_diff(
        src.splitlines(True), patched.splitlines(True),
        fromfile="a/" + TARGET, tofile="b/" + TARGET, n=4))
    path = os.path.join(OUT, OUT_NAME)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(d)

    tmp = tempfile.mkdtemp(prefix="fio_p7_patch_")
    candidate = os.path.join(tmp, TARGET)
    with open(candidate, "w", encoding="utf-8", newline="\n") as f:
        f.write(patched)
    py_compile.compile(candidate, doraise=True)
    print("P7-01  %-16s %4d -> %4d 行 ｜ 编译 OK ｜ %s（%d B）"
          % (TARGET, len(src.splitlines()), len(patched.splitlines()),
             OUT_NAME, os.path.getsize(path)))
    return candidate


def recheck_legacy():
    print()
    print("PHASE-05 遗留补丁：拷入本批 patches/ 并复核 dry-run")
    for diff, target in LEGACY:
        src_p = os.path.join(P5_PATCHES, diff)
        dst_p = os.path.join(OUT, diff)
        if os.path.exists(src_p):
            shutil.copy2(src_p, dst_p)
        r = subprocess.run(["patch", "-p1", "--dry-run", "-i", src_p],
                           cwd=REPO, capture_output=True, text=True)
        print("  %-30s dry-run rc=%d  %s" % (diff, r.returncode,
                                             r.stdout.strip().replace("\n", " | ")))


def main():
    os.makedirs(OUT, exist_ok=True)
    build_p701()
    recheck_legacy()


if __name__ == "__main__":
    main()
