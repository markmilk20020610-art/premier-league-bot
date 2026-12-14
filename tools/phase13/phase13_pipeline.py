"""PHASE-13 一键流水线：重放 → 指标 → 候选审批 → 指标。

## 为什么合成一个入口

三条命令分开跑时，中间态（库被审批改过）与「重放结果」会混在一起，
报告里的「before/after」就说不清哪个是哪个。这里固定顺序：

    1. 全量重放      → chain13.db（未被审批污染的快照）
    2. 采集指标      → metrics_before.json
    3. 候选审批 E2E  → 在同一库上 approve / reject / merge
    4. 再采指标      → metrics_after.json（审批效果）

第 3 步会改库，所以第 2 步必须先跑；这是顺序依赖，不是风格问题。

用法:
    python tools/phase13/phase13_pipeline.py --replay <replay.db> --outdir <dir>
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)


def run(replay_db, outdir, log=print):
    from tools.phase13 import replay_chain as rc
    from tools.phase13 import phase13_metrics as pm
    from tools.phase13 import candidate_approval_e2e as e2e

    os.makedirs(outdir, exist_ok=True)
    db = os.path.join(outdir, "chain13.db")
    if os.path.exists(db):
        os.remove(db)                     # 每次从白库开始，避免残留干扰对照
    res = {}

    log("[1/4] 重放 55 篇 → chain13.db")
    st = rc.run(replay_db, out_db=db, log=lambda *a: None)
    res["replay"] = {k: v for k, v in st.items() if k != "per_article"}
    with open(os.path.join(outdir, "chain13.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump(res["replay"], f, ensure_ascii=False, indent=1)

    log("[2/4] 采集审批前指标")
    res["metrics_before"] = pm.collect(db)
    with open(os.path.join(outdir, "metrics_before.json"), "w",
              encoding="utf-8", newline="\n") as f:
        json.dump(res["metrics_before"], f, ensure_ascii=False, indent=1)

    log("[3/4] 候选审批 E2E（approve / reject / merge）")
    res["candidate_e2e"] = e2e.run(
        db, os.path.join(outdir, "candidate_audit.json"))

    log("[4/4] 采集审批后指标")
    res["metrics_after"] = pm.collect(db)
    with open(os.path.join(outdir, "metrics_after.json"), "w",
              encoding="utf-8", newline="\n") as f:
        json.dump(res["metrics_after"], f, ensure_ascii=False, indent=1)

    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", required=True)
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    r = run(a.replay, a.outdir)
    print(json.dumps({"before": r["metrics_before"]["counts"],
                      "after": r["metrics_after"]["counts"],
                      "clusters": r["metrics_before"]["clusters"],
                      "subjects": r["metrics_before"]["subjects"],
                      "claims": r["metrics_before"]["claims"],
                      "e2e_ops": len(r["candidate_e2e"]["operations"])},
                     ensure_ascii=False, indent=1))
