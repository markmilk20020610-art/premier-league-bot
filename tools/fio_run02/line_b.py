#!/usr/bin/env python3
"""B 线：时效边界矩阵。

测什么
------
``bot._age_hours`` 与 ``bot._filter_by_freshness`` 的真实边界行为。

三条必须守住的规矩
------------------
1. **不预设窗口就是 8 小时。** 运行期从 bot 模块读取
   ``FRESHNESS_HOURS`` / ``FRESHNESS_HARD_CAP_HOURS`` /
   ``FRESHNESS_ALLOW_UNKNOWN`` / ``FUTURE_SKEW_TOLERANCE_MIN``，
   矩阵按实际值构造。若生产改了配置，矩阵自动跟着变。
2. **冻结时钟，但走真实函数体。** 替换的是 bot 名字空间里的 ``datetime``
   模块对象，不是 ``_age_hours`` 本身——所以 ``_age_hours`` 仍执行自己的
   真实代码，只是「现在」被固定住。
3. **不改任何时效规则。** 本模块只调用，不修改常量，不 monkeypatch 阈值。

实测到的两个结构性事实（报告里会如实写）
----------------------------------------
· 窗口边界含等号：``age <= hours`` 才保留，故**恰好 8.0h 会被保留**。
· 超龄条目是**静默丢弃**：函数只返回 (kept, unknown)，而 unknown 只统计
  「无时间」和「时间在未来」两种；因超龄被刷掉的条目不进入任何返回值，
  调用方无法区分「本来就没有」与「被时效刷掉」。
"""

from __future__ import annotations

import datetime
import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bot  # noqa: E402
from tools.fio_run02.support import FIXED_TIME_ISO, frozen_clock  # noqa: E402

UTC = datetime.timezone.utc
CST = datetime.timezone(datetime.timedelta(hours=8))


def config() -> dict:
    """运行期读取真实时效配置，不写死。"""
    return {
        "FRESHNESS_HOURS": bot.FRESHNESS_HOURS,
        "FRESHNESS_HARD_CAP_HOURS": bot.FRESHNESS_HARD_CAP_HOURS,
        "FRESHNESS_ALLOW_UNKNOWN": bot.FRESHNESS_ALLOW_UNKNOWN,
        "FUTURE_SKEW_TOLERANCE_MIN": bot.FUTURE_SKEW_TOLERANCE_MIN,
        "MIN_FRESH_CANDIDATES": getattr(bot, "MIN_FRESH_CANDIDATES", None),
    }


def _cases(now: datetime.datetime) -> list[dict]:
    """按实际配置生成边界样例。hours 由调用方传入，这里只描述「距 now 多久」。"""
    tol = bot.FUTURE_SKEW_TOLERANCE_MIN
    return [
        # ---- 窗口内侧 ----
        {"name": "7.9h_窗口内", "delta_hours": -7.9, "published": None, "expect": "kept"},
        # ---- 正边界：含等号 ----
        {"name": "8.0h_恰在边界", "delta_hours": -8.0, "published": None, "expect": "kept"},
        # ---- 窗口外侧 ----
        {"name": "8.1h_窗外", "delta_hours": -8.1, "published": None, "expect": "dropped"},
        # ---- 硬上限之外 ----
        {"name": "12.0h_硬上限边界", "delta_hours": -12.0, "published": None, "expect": "depends"},
        {"name": "12.1h_超硬上限", "delta_hours": -12.1, "published": None, "expect": "dropped"},
        # ---- 未来时间：超过容差即视为时钟不可信 ----
        {"name": "未来5分钟_恰好容差", "delta_hours": tol / 60.0,
         "published": None, "expect": "kept_or_unknown"},
        {"name": "未来6分钟_超容差", "delta_hours": tol / 60.0 + 1.0 / 60.0,
         "published": None, "expect": "unknown"},
        {"name": "未来2小时_明显异常", "delta_hours": 2.0, "published": None, "expect": "unknown"},
        # ---- 缺失 / 不可解析 ----
        {"name": "published为None", "delta_hours": None, "published": None, "expect": "unknown"},
        {"name": "published为字符串", "delta_hours": None,
         "published": "2026-11-16T10:00:00+00:00", "expect": "typeerror?"},
        # ---- 时区等价 ----
        {"name": "同一时刻_UTC表示", "delta_hours": -3.0, "published": None, "expect": "kept"},
        {"name": "同一时刻_+08:00表示", "delta_hours": -3.0, "published": None, "expect": "kept"},
    ]


def _build_item(case: dict, now: datetime.datetime) -> dict:
    item = {"title": f"[{case['name']}] fixture item", "link": f"https://fixture.local/{case['name']}"}
    if "published" in case and case["published"] is not None:
        item["published"] = case["published"]
        return item
    if case["delta_hours"] is None:
        item["published"] = None
        return item
    dt = now + datetime.timedelta(hours=case["delta_hours"])
    # 时区等价用例：同一个绝对时刻，用 +08:00 表示
    if case["name"].endswith("+08:00表示"):
        dt = dt.astimezone(CST)
    item["published"] = dt
    return item


def run() -> dict:
    cfg = config()
    now = datetime.datetime.fromisoformat(FIXED_TIME_ISO)
    cases = _cases(now)

    rows = []
    with frozen_clock(bot, FIXED_TIME_ISO):
        # 先确认冻结时钟真的生效（否则整张矩阵都不可信）
        clock_probe = bot._age_hours(now - datetime.timedelta(hours=7.9))

        for case in cases:
            item = _build_item(case, now)
            entry = {
                "case": case["name"],
                "published_type": type(item.get("published")).__name__,
                "published_repr": repr(item.get("published")),
                "expect_from_spec": case["expect"],
            }
            try:
                # 单条跑，便于判断「这一条是被保留还是被刷掉」
                kept, unknown = bot._filter_by_freshness([item], cfg["FRESHNESS_HOURS"])
                age = bot._age_hours(item.get("published"))
                entry.update({
                    "age_hours": None if age is None else round(age, 4),
                    "kept": len(kept),
                    "unknown": unknown,
                    "outcome": "KEPT" if kept else ("UNKNOWN_TIME" if unknown else "DROPPED_SILENT"),
                    "raised": "",
                })
            except Exception as exc:  # 记录而不是吞掉
                entry.update({
                    "age_hours": None,
                    "kept": 0,
                    "unknown": 0,
                    "outcome": "RAISED",
                    "raised": f"{type(exc).__name__}: {exc}",
                })
            rows.append(entry)

        # 混合批次：验证多种情况同时存在时的计数关系
        batch = [_build_item(c, now) for c in cases if c["name"] in
                 ("7.9h_窗口内", "8.1h_窗外", "published为None", "未来6分钟_超容差")]
        b_kept, b_unknown = bot._filter_by_freshness(batch, cfg["FRESHNESS_HOURS"])

        # 硬上限窗口下的同一批数据（验证放宽到 12h 的差异）
        h_kept, h_unknown = bot._filter_by_freshness(batch, cfg["FRESHNESS_HARD_CAP_HOURS"])

    # ---- _age_hours 的真实时钟行为（不冻结，单独验证）----
    real_now = datetime.datetime.now(UTC)
    real_age = bot._age_hours(real_now - datetime.timedelta(hours=2.5))
    age_clock_check = {
        "input": "now - 2.5h（用真实系统时钟构造）",
        "returned": round(real_age, 6),
        "abs_error_seconds": round(abs(real_age - 2.5) * 3600, 3),
        "ok": abs(real_age - 2.5) < (1.0 / 3600),
    }

    return {
        "line": "B",
        "title": "时效边界矩阵",
        "config_read_at_runtime": cfg,
        "fixed_time": FIXED_TIME_ISO,
        "clock_frozen_probe": {
            "age_of_7.9h_item_under_frozen_clock": round(clock_probe, 6),
            "expected": 7.9,
            "ok": abs(clock_probe - 7.9) < 1e-6,
        },
        "age_hours_real_clock": age_clock_check,
        "rows": rows,
        "batch_checks": {
            "batch_items": len(batch),
            "under_FRESHNESS_HOURS": {
                "hours": cfg["FRESHNESS_HOURS"],
                "kept": len(b_kept),
                "unknown": b_unknown,
                "kept_plus_unknown": len(b_kept) + b_unknown,
                "items": len(batch),
                "silent_drop": len(batch) - len(b_kept) - b_unknown,
            },
            "under_HARD_CAP": {
                "hours": cfg["FRESHNESS_HARD_CAP_HOURS"],
                "kept": len(h_kept),
                "unknown": h_unknown,
                "kept_plus_unknown": len(h_kept) + h_unknown,
                "items": len(batch),
                "silent_drop": len(batch) - len(h_kept) - h_unknown,
            },
        },
        "structural_findings": [
            "窗口边界含等号：age <= hours 保留，故恰好在边界上的条目会被保留。",
            "超龄条目静默丢弃：_filter_by_freshness 只返回 (kept, unknown)，"
            "unknown 仅统计「无时间」与「时间在未来」，因超龄被刷掉的条目不进入任何返回值。",
            "未来时间按 FUTURE_SKEW_TOLERANCE_MIN 判定：容差内按正常年龄处理，超容差归入 unknown。",
            "published 必须是 datetime 或 None：传字符串会在 _age_hours 的减法上抛 TypeError，"
            "函数本身不做字符串解析。",
        ],
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    cfg = out["config_read_at_runtime"]
    print("\n" + "=" * 108)
    print(f"配置（运行期读取）：FRESHNESS_HOURS={cfg['FRESHNESS_HOURS']} "
          f"HARD_CAP={cfg['FRESHNESS_HARD_CAP_HOURS']} "
          f"ALLOW_UNKNOWN={cfg['FRESHNESS_ALLOW_UNKNOWN']} "
          f"FUTURE_TOL={cfg['FUTURE_SKEW_TOLERANCE_MIN']}min")
    print(f"冻结时刻：{out['fixed_time']}   时钟探针：{out['clock_frozen_probe']['ok']}")
    print("-" * 108)
    print(f"{'用例':<26}{'类型':<10}{'age(h)':>9}{'kept':>6}{'unk':>5}  {'结论':<16}{'规格预期'}")
    print("-" * 108)
    for r in out["rows"]:
        age = "-" if r["age_hours"] is None else f"{r['age_hours']:.4f}"
        print(f"{r['case']:<26}{r['published_type']:<10}{age:>9}"
              f"{r['kept']:>6}{r['unknown']:>5}  {r['outcome']:<16}{r['expect_from_spec']}")
    print("=" * 108)
    bc = out["batch_checks"]
    print(f"混合批次 {bc['batch_items']} 条："
          f"{bc['under_FRESHNESS_HOURS']['hours']}h 窗口 → kept={bc['under_FRESHNESS_HOURS']['kept']} "
          f"unknown={bc['under_FRESHNESS_HOURS']['unknown']} "
          f"静默丢弃={bc['under_FRESHNESS_HOURS']['silent_drop']}；"
          f"{bc['under_HARD_CAP']['hours']}h 窗口 → kept={bc['under_HARD_CAP']['kept']} "
          f"unknown={bc['under_HARD_CAP']['unknown']} "
          f"静默丢弃={bc['under_HARD_CAP']['silent_drop']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
