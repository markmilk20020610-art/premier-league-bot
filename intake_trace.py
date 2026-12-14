"""采集链路逐条可观测性（FIO-PHASE-02 C 线 / T4 + T5）。

## 原来的问题（FIO-PHASE-01 已证据化）

    _dedupe_items          → 命中重复就 `continue`，被丢的那条不留任何痕迹
    _filter_by_freshness   → 超龄直接丢弃，既不进 kept 也不进 unknown
    _filter_items_by_sport → football_only 整批 `return items`，不逐条看

于是 11 条候选经过这两道门只剩 8 条，另外 3 条**静默消失**。
日志里只有「剔除 N 条」，N 对不上任何具体条目，无法判断是「重复」
「超龄」还是「程序 bug 吞了」。

## 本模块的解法

不改判定逻辑，只把判定过程记下来：每条候选在每个 stage 留一条记录，
字段固定为 `item_id / decision / reason_code / stage / observed_at / details`。
判定结果仍然是原函数的返回值，所以**行为零变化**——这是能安全接入的前提。

## 四类信息必须分开（§C3）

    BUSINESS_ACCEPT    业务判它通过（进候选池）
    BUSINESS_REJECT    业务判它不通过（去重/超龄/非足球）
    OBSERVED_ONLY      运行器观察标签，不代表业务结论
    TECHNICAL          HTTP 失败、解析异常等
    NOT_RUN            该阶段没执行（功能开关关闭 / 批次上限）

混在一起的后果：把 `FEATURE_DISABLED` 算成「拒绝」，候选池数量就对不上；
把 `HTTP_404` 算成「非足球」，领域过滤的准确率就永远是错的。
"""

import datetime
import hashlib

BUSINESS_ACCEPT = "BUSINESS_ACCEPT"
BUSINESS_REJECT = "BUSINESS_REJECT"
OBSERVED_ONLY = "OBSERVED_ONLY"
TECHNICAL = "TECHNICAL"
NOT_RUN = "NOT_RUN"
CATEGORIES = (BUSINESS_ACCEPT, BUSINESS_REJECT, OBSERVED_ONLY, TECHNICAL, NOT_RUN)

# 原因码 → 类别。新增原因码必须在这里登记，否则 `record` 直接抛错：
# 未登记的原因码会让统计口径在不知不觉中变化。
REASON_CATEGORY = {
    # ---- 去重 ----
    "FIRST_OCCURRENCE": BUSINESS_ACCEPT,
    "URL_DUPLICATE": BUSINESS_REJECT,
    "TITLE_DUPLICATE": BUSINESS_REJECT,
    "CROSS_SOURCE_SAME_TITLE": OBSERVED_ONLY,
    "UNIQUE": BUSINESS_ACCEPT,
    # ---- 时效 ----
    "WITHIN_WINDOW": BUSINESS_ACCEPT,
    "SKEW_TOLERATED": BUSINESS_ACCEPT,
    "STALE_DROPPED": BUSINESS_REJECT,
    "UNKNOWN_TIME": BUSINESS_REJECT,
    "FUTURE_TIME": BUSINESS_REJECT,
    # ---- 领域过滤 ----
    "FOOTBALL_ONLY_SCOPE_TRUSTED": OBSERVED_ONLY,
    "FOOTBALL_ITEM_PASS": BUSINESS_ACCEPT,
    "NON_FOOTBALL_REJECTED": BUSINESS_REJECT,
    "MIXED_SPORT_ITEM_FOOTBALL": BUSINESS_ACCEPT,
    "MIXED_SPORT_ITEM_OTHER": BUSINESS_REJECT,
    "UNREGISTERED_FEED": BUSINESS_REJECT,
    "SPORT_UNKNOWN_IN_FOOTBALL_FEED": OBSERVED_ONLY,
    # ---- 正文抽取 ----
    "BODY_EXTRACTED": BUSINESS_ACCEPT,
    "BODY_PARTIAL": OBSERVED_ONLY,
    "BODY_FAILED": TECHNICAL,
    "BODY_DISABLED": NOT_RUN,
    # ---- 技术 ----
    "FETCH_ERROR": TECHNICAL,
    "PARSE_ERROR": TECHNICAL,
    "GATE_REJECTED": BUSINESS_REJECT,
    "GATE_PASSED": BUSINESS_ACCEPT,
}

STAGES = ("SPORT_FILTER", "DEDUPE", "FRESHNESS", "BODY_EXTRACTION", "PUSH_GATE")


def item_id(item) -> str:
    """条目 ID：优先 URL，其次标题。同一条新闻在四个 stage 里 ID 必须一致，
    否则「这条从哪一步消失的」就追不出来。"""
    key = (item.get("link") or "").strip().lower() or (item.get("title") or "").strip()
    return "itm_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


class IntakeTrace:
    """一次采集运行的逐条记录集合。"""

    def __init__(self, now=None):
        self.rows = []
        self.now = now or datetime.datetime.now(
            datetime.timezone.utc).isoformat()

    def record(self, item, stage, decision, reason_code, details=None,
               category=None):
        if stage not in STAGES:
            raise ValueError(f"未登记的阶段 {stage!r}，允许：{STAGES}")
        cat = category or REASON_CATEGORY.get(reason_code)
        if cat is None:
            raise ValueError(
                f"未登记的原因码 {reason_code!r}。新增原因码必须先登记类别，"
                f"否则统计口径会静默变化")
        row = {
            "item_id": item_id(item),
            "title": (item.get("title") or "")[:90],
            "url": item.get("link") or "",
            "stage": stage,
            "decision": decision,
            "reason_code": reason_code,
            "category": cat,
            "observed_at": self.now,
            "details": details or {},
        }
        self.rows.append(row)
        return row

    # ---- 查询 ----
    def for_item(self, iid):
        return [r for r in self.rows if r["item_id"] == iid]

    def by_stage(self, stage):
        return [r for r in self.rows if r["stage"] == stage]

    def stage_counts(self):
        out = {}
        for r in self.rows:
            s = out.setdefault(r["stage"], {"in": 0, "accept": 0, "reject": 0,
                                            "observed": 0, "technical": 0,
                                            "not_run": 0})
            s["in"] += 1
            key = {BUSINESS_ACCEPT: "accept", BUSINESS_REJECT: "reject",
                   OBSERVED_ONLY: "observed", TECHNICAL: "technical",
                   NOT_RUN: "not_run"}[r["category"]]
            s[key] += 1
        return out

    def funnel(self):
        """漏斗：每条候选在每个 stage 的最终去向。

        这是「候选池数量」类指标的分子分母来源。没有它，「11 条进 8 条出」
        永远只能靠猜。
        """
        items = {}
        for r in self.rows:
            items.setdefault(r["item_id"], {"title": r["title"], "url": r["url"],
                                            "stages": {}})
            # 同一 stage 取最后一条（宽窗口重跑会把 FRESHNESS 记两次）
            items[r["item_id"]]["stages"][r["stage"]] = {
                "decision": r["decision"], "reason_code": r["reason_code"],
                "category": r["category"]}
        survived = 0
        dropped = []
        for iid, info in items.items():
            reasons = [s["reason_code"] for s in info["stages"].values()
                       if s["category"] in (BUSINESS_REJECT, TECHNICAL)]
            if reasons:
                dropped.append({"item_id": iid, "title": info["title"],
                                "dropped_at": [k for k, v in info["stages"].items()
                                               if v["category"] in (BUSINESS_REJECT,
                                                                    TECHNICAL)],
                                "reason_codes": reasons})
            else:
                survived += 1
        return {"candidates": len(items), "survived": survived,
                "dropped": dropped, "conservation_ok": survived + len(dropped) == len(items)}

    def to_dict(self):
        return {"observed_at": self.now,
                "row_count": len(self.rows),
                "stage_counts": self.stage_counts(),
                "funnel": self.funnel(),
                "rows": self.rows}
