"""FIO-PHASE-06 D 线的**概率校准参考实现**（纯函数，未合入源码）。

只回答一个问题：给一批「当时给的数」和「后来发生的事」，怎么算它准不准。
刻意与现有 `PredictionBook.accuracy()` 并存而不是替换它——

  accuracy() 只回答「命中率」，是 0/1 计数；
  本模块回答「概率说得准不准」，是标量误差。

两者不可互相替代：永远猜 0.9 且全中的模型命中率 100%，但 Brier 分数
说明它「过度自信」。只报命中率等于把校准问题藏起来。

**不把人工填写的概率说成模型能力**：本模块的输入里没有 model_version 时，
`calibration_report` 会显式标记 `source="MANUAL_OR_UNKNOWN"`。
"""

BINARY_OUTCOMES = ("HIT", "MISS")
VOID_OUTCOMES = ("VOID",)      # 作废：不进校准，也不能当 0
PARTIAL = "PARTIAL"            # 部分命中：必须显式给 credit，默认不猜


def _clip(p):
    return max(0.0, min(1.0, float(p)))


def brier_binary(probability, hit):
    """二元 Brier： (p - o)^2，o ∈ {0,1}。越小越好，0 = 完美。"""
    o = 1.0 if hit else 0.0
    return (_clip(probability) - o) ** 2


def brier_set(pairs):
    """pairs = [(probability, hit), ...]。空集返回 None —— 不是 0。

    为什么必须返回 None：0 是「完美预测」的含义。用 0 表示「没有样本」，
    会让「一个预测都没评估」看起来比「评估了一万个全对」还漂亮。
    """
    pairs = list(pairs)
    if not pairs:
        return None
    return sum(brier_binary(p, h) for p, h in pairs) / len(pairs)


def to_binary(outcome, partial_credit=0.5):
    """把库内 outcome 映射成校准用的 0/1。

    VOID 返回 None（剔除），PARTIAL 用 credit 折算 —— 折算率是产品口径，
    调用方必须显式传，模块不自作主张给默认之外的解释。
    """
    if outcome in VOID_OUTCOMES:
        return None
    if outcome == "HIT":
        return 1.0
    if outcome == "MISS":
        return 0.0
    if outcome == PARTIAL:
        return float(partial_credit)
    raise ValueError(f"未知 outcome {outcome!r}")


def reliability_bins(pairs, n=5):
    """可靠性分箱：每箱给 (预测均值, 实际频率, 样本数)。

    返回 [{"lo","hi","n","mean_p","empirical"}]，没有样本的箱 empirical=None。
    箱边界左闭右开，最后一箱右闭，保证 p=1.0 有归属。
    """
    if n < 1:
        raise ValueError("n 必须 >= 1")
    edges = [i / n for i in range(n + 1)]
    out = []
    for i in range(n):
        lo, hi = edges[i], edges[i + 1]
        box = [(p, h) for p, h in pairs
               if (lo <= _clip(p) < hi) or (i == n - 1 and _clip(p) == hi)]
        mean_p = sum(_clip(p) for p, _ in box) / len(box) if box else None
        empiric = sum(1.0 if h else 0.0 for _, h in box) / len(box) if box else None
        out.append({"lo": lo, "hi": hi, "n": len(box),
                    "mean_p": mean_p, "empirical": empiric})
    return out


def ece(pairs, n=5):
    """期望校准误差：按样本数加权的 |预测均值 - 实际频率|。空集返回 None。"""
    pairs = list(pairs)
    if not pairs:
        return None
    total = len(pairs)
    acc = 0.0
    for b in reliability_bins(pairs, n):
        if b["n"] and b["mean_p"] is not None:
            acc += (b["n"] / total) * abs(b["mean_p"] - b["empirical"])
    return acc


def calibration_report(rows, *, partial_credit=0.5, bins=5, model_version=""):
    """rows = [{"probability": float, "outcome": str, "prediction_id": ...}]

    返回结构化报告，含：
      n_total / n_used / n_void     —— 分母怎么写清楚的
      brier / ece / bins            —— 指标本体
      source                        —— MANUAL_OR_UNKNOWN 或 具体 model_version
    分母永远是三个数，不给单一百分比，避免「剔除作废样本后准确率变好看」。
    """
    rows = list(rows)
    used, void = [], 0
    for r in rows:
        o = to_binary(r.get("outcome"), partial_credit=partial_credit)
        if o is None:
            void += 1
            continue
        used.append((float(r.get("probability") or 0.0), o))
    brier = (sum((_clip(p) - o) ** 2 for p, o in used) / len(used)
             if used else None)
    hit_pairs = [(p, o >= 0.5) for p, o in used]
    return {
        "n_total": len(rows),
        "n_used": len(used),
        "n_void": void,
        "brier": brier,
        "ece": ece(hit_pairs, bins) if hit_pairs else None,
        "bins": reliability_bins(hit_pairs, bins) if hit_pairs else [],
        "source": model_version or "MANUAL_OR_UNKNOWN",
    }
