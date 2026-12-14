"""P0 候选人工审批入口（FIO-PHASE-12 LINE A）。

任务书 A3 的要求是「人工审批接口必须有明确的调用入口，不能只提供无人调用的
裸函数」。这个文件就是那个入口：**每条裁决都必须带 --actor**，没有匿名审批。

用法（在开发仓根目录执行）：

    python tools/phase12/p12_candidate_review.py --db data/intel.db list
    python tools/phase12/p12_candidate_review.py --db data/intel.db list --status DISAMBIGUATION_REQUIRED
    python tools/phase12/p12_candidate_review.py --db data/intel.db show clm_xxx
    python tools/phase12/p12_candidate_review.py --db data/intel.db approve cand_xxx --actor owner --note "官网确认"
    python tools/phase12/p12_candidate_review.py --db data/intel.db reject cand_xxx --actor owner --reason "不是人名"
    python tools/phase12/p12_candidate_review.py --db data/intel.db merge cand_xxx --into ent_yyy --actor owner
    python tools/phase12/p12_candidate_review.py --db data/intel.db stats

默认库路径由环境变量 `FIO_INTEL_DB` 决定，也可用 `--db` 覆盖。
只读写 `entities` 表中 `CANDIDATE_*` 行与 approve 产生的正式实体行，
不改 Schema、不碰生产仓。
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import entities          # noqa: E402
import intel_store       # noqa: E402

DEFAULT_DB = os.environ.get("FIO_INTEL_DB") or os.path.join(
    REPO, "data", "intel.db")


def _open(path):
    if not os.path.exists(path):
        raise SystemExit(f"库文件不存在：{path}\n（候选台账必须建在真实的 "
                         f"intel.db 上，这里不会替你创建一个空库）")
    return intel_store.open_store(path)


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_list(store, args):
    ledger = entities.CandidateLedger(store)
    rows = ledger.list_candidates(status=args.status, limit=args.limit)
    if not rows:
        print("（无候选）")
        return 0
    print(f"{'candidate_id':<20} {'status':<26} {'type':<8} {'surface'}")
    print("-" * 88)
    for r in rows:
        print(f"{r['candidate_id']:<20} {r['status']:<26} "
              f"{r['formal_type']:<8} {r['surface']}")
    print(f"\n共 {len(rows)} 条")
    return 0


def cmd_show(store, args):
    rec = entities.CandidateLedger(store).get(args.candidate_id)
    if not rec:
        raise SystemExit(f"候选不存在：{args.candidate_id}")
    _print(rec)
    return 0


def cmd_approve(store, args):
    eid = entities.CandidateLedger(store).approve(
        args.candidate_id, actor=args.actor, note=args.note or "",
        canonical_name=args.name)
    print(f"已确认 → 正式实体 {eid}")
    _print(entities.CandidateLedger(store).get(args.candidate_id))
    return 0


def cmd_reject(store, args):
    rec = entities.CandidateLedger(store).reject(
        args.candidate_id, actor=args.actor, reason=args.reason or "")
    print("已驳回")
    _print(rec)
    return 0


def cmd_merge(store, args):
    rec = entities.CandidateLedger(store).merge(
        args.candidate_id, args.into, actor=args.actor, note=args.note or "")
    print(f"已并入 {args.into}")
    _print(rec)
    return 0


def cmd_stats(store, args):
    _print(entities.CandidateLedger(store).stats())
    return 0


def build_parser():
    p = argparse.ArgumentParser(
        description="P0 候选实体人工审批入口（每条裁决必须给出 --actor）")
    p.add_argument("--db", default=DEFAULT_DB, help=f"intel.db 路径（默认 {DEFAULT_DB}）")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("list", help="列出候选")
    s.add_argument("--status", default=None,
                   choices=list(entities.CANDIDATE_STATES))
    s.add_argument("--limit", type=int, default=200)
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("show", help="查看单个候选")
    s.add_argument("candidate_id")
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("approve", help="确认为正式实体")
    s.add_argument("candidate_id")
    s.add_argument("--actor", required=True, help="谁批的（必填）")
    s.add_argument("--note", default="")
    s.add_argument("--name", default=None, help="可选：指定正式实体名")
    s.set_defaults(func=cmd_approve)

    s = sub.add_parser("reject", help="驳回")
    s.add_argument("candidate_id")
    s.add_argument("--actor", required=True)
    s.add_argument("--reason", default="")
    s.set_defaults(func=cmd_reject)

    s = sub.add_parser("merge", help="并入既有正式实体")
    s.add_argument("candidate_id")
    s.add_argument("--into", required=True, help="目标正式实体 ID")
    s.add_argument("--actor", required=True)
    s.add_argument("--note", default="")
    s.set_defaults(func=cmd_merge)

    s = sub.add_parser("stats", help="各状态计数")
    s.set_defaults(func=cmd_stats)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    store = _open(args.db)
    try:
        return args.func(store, args)
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
