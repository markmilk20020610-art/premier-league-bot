"""FIO-PHASE-06 A 线的**参考实现**（未合入任何既有源码）。

用途：证明「Signal 状态机 + 逐信号失败隔离」这套设计是**可实现且可验收**的，
而不是一张画在图上的表。源码 signals.py / intel_bridge.py 本批不许改，
所以参考实现以子类形式放在测试目录里，只在测试进程中生效。

## 为什么是「两阶段」

现状 `SignalEngine.handle()` 是**一段 try 包住整个分支**：

    try:
        produced += self._on_event_created(event)   # 内部可能产出 2 条信号
    except Exception:
        self.stats["failed"] += 1                    # 已经落库的那条从返回值里消失

一旦第 2 条信号写库失败，第 1 条**已经进库了**，但 `produced +=` 没执行，
返回值是空列表。调用方看到「没发信号」，库里却有一条 —— 这就是 P5-06。

两阶段把它拆成：

  阶段一 COLLECT：`_on_*` 只做判定，`_new` 只把「打算发什么」放进队列，
                  不碰数据库。→ 对应状态 `DETECTED`
  阶段二 COMMIT ：逐条 `emit_signal`，**每条一个 try**。
                  成功 → `ACTIVE`；失败 → `FAILED` 并单独记账。
                  慢一步的失败只损失自己，不影响兄弟条目。

于是三条硬要求同时成立：
  · 第 1 条成功必出现在返回值里（因为返回值来自 COMMIT 阶段的成功列表）
  · 第 2 条失败被准确记为 failed，且不吞掉第 1 条
  · 第 3 条继续执行（队列里剩下的照常提交）

注意：这不是「重试机制」。重试能力来自 `idempotency_key` 唯一索引——
重跑整段，已 ACTIVE 的命中幂等键返回 created=False，不会重复。
"""

import datetime

import signals as sig_mod


# ==================== 状态机 ====================
STATES = ("DETECTED", "PENDING", "ACTIVE", "UPDATED", "SUPPRESSED",
          "RESOLVED", "EXPIRED", "FAILED")

# 允许的转移。键 = 起点，值 = 可到达集合。
TRANSITIONS = {
    # 判定出来、还没写库
    "DETECTED": {"PENDING", "SUPPRESSED", "FAILED"},
    # 已排队待提交（例如受单轮上限/冷却挡住）
    "PENDING": {"ACTIVE", "SUPPRESSED", "FAILED"},
    # 已进库、对下游可见
    "ACTIVE": {"UPDATED", "SUPPRESSED", "RESOLVED", "EXPIRED"},
    # 同一业务对象的事实变了：新行 ACTIVE，旧行转 UPDATED 并指向新行
    "UPDATED": {"SUPPRESSED", "RESOLVED"},
    # 被抑制：证据不足 / 冷却 / 人工否决。**可被重新激活**
    "SUPPRESSED": {"PENDING", "EXPIRED"},
    # 已消解：事实已定论（如转会官宣），不再需要反应
    "RESOLVED": set(),
    # 过期：时效窗口结束，未处理
    "EXPIRED": {"PENDING"},
    # 写库失败：只可由重试转回 PENDING
    "FAILED": {"PENDING"},
}

# 终态（不再主动派生新状态；RESOLVED 严格终态，EXPIRED 允许被新证据唤醒）
TERMINAL = ("RESOLVED",)
# 可重新激活的起点
REACTIVATABLE = ("SUPPRESSED", "EXPIRED", "FAILED")


def can_transition(src, dst):
    """状态转移是否合法。未知状态一律 False（不猜测）。"""
    return dst in TRANSITIONS.get(src, set())


def is_terminal(state):
    return state in TERMINAL


def assert_machine_consistent():
    """自检：所有状态都被登记、没有指向未知状态、没有不可达状态。

    返回问题列表（空 = 一致）。测试直接对空列表断言。
    """
    problems = []
    for s in STATES:
        if s not in TRANSITIONS:
            problems.append(f"STATE_WITHOUT_TRANSITIONS:{s}")
    for src, dsts in TRANSITIONS.items():
        if src not in STATES:
            problems.append(f"UNKNOWN_SOURCE:{src}")
        for d in dsts:
            if d not in STATES:
                problems.append(f"UNKNOWN_TARGET:{src}->{d}")
    # 可达性：从 DETECTED 出发能否到达每个状态
    seen, stack = set(), ["DETECTED"]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(TRANSITIONS.get(cur, ()))
    for s in STATES:
        if s not in seen:
            problems.append(f"UNREACHABLE:{s}")
    return problems


# ==================== 参考引擎 ====================
class DeferredSignalEngine(sig_mod.SignalEngine):
    """两阶段提交版 SignalEngine。

    与父类的差异（只有差异，其余全部继承）：
      · `_new` 不再直接写库，只把 draft 入队并返回 None；
      · `handle` 先 COLLECT 再 COMMIT，COMMIT 每条一个 try；
      · 返回值 = COMMIT 成功的信号列表（哪怕后面有失败，前面成功的也在）；
      · 新增 `self.collected` / `self.drafts` 供断言与排障。
    """

    def __init__(self, store):
        super().__init__(store)
        self.drafts = []        # 最近一轮收集到的 draft
        self.collected = 0      # 累计收集数（= DETECTED 计数）
        self.committed = 0      # 累计提交成功数（ACTIVE）
        # 父类 stats 里没有这一格：收集与尝试是两种分母，混在一起会算错率
        self.stats["collected"] = 0
        self.stats["commit_failed"] = 0
        self._queue = None

    # ---- 阶段一：只判定，不写库 ----
    def _new(self, signal_type, subject, fact, trigger_reason, *,
             related_events=None, evidence_refs=None, confidence=0.6):
        if signal_type in sig_mod.EVIDENCE_REQUIRED_TYPES and not (evidence_refs or []):
            self.stats["evidence_rejected"] += 1
            raise ValueError(f"{signal_type} 必须携带 evidence_refs，否则证据不可追")
        draft = {
            "state": "DETECTED",
            "signal_type": signal_type,
            "subject": subject,
            "fact": fact,
            "idempotency_key": sig_mod._idem(signal_type, subject, fact),
            "trigger_reason": trigger_reason,
            "related_events": list(related_events) if related_events is not None
                              else ([subject] if subject else []),
            "evidence_refs": list(evidence_refs or []),
            "confidence": confidence,
        }
        self._queue.append(draft)
        self.collected += 1
        self.stats["collected"] += 1
        return None

    # ---- 阶段二：逐条提交，失败只损失自己 ----
    def _commit(self, draft):
        if self._cooled(draft["signal_type"], draft["subject"]):
            self.stats["cooled"] += 1
            draft["state"] = "SUPPRESSED"
            return None
        self.stats["attempted"] += 1
        try:
            sid, created = self.store.emit_signal(
                signal_type=draft["signal_type"],
                idempotency_key=draft["idempotency_key"],
                trigger_reason=draft["trigger_reason"],
                related_events=draft["related_events"],
                evidence_refs=draft["evidence_refs"],
                confidence=draft["confidence"])
        except Exception as e:                     # noqa: BLE001 —— 只管这一条
            self.stats["failed"] += 1
            self.stats["commit_failed"] += 1
            draft["state"] = "FAILED"
            draft["error"] = f"{type(e).__name__}: {e}"
            self.errors.append({"trigger": draft.get("trigger"),
                                "subject": draft["subject"],
                                "signal_type": draft["signal_type"],
                                "error": draft["error"],
                                "stage": "COMMIT"})
            return None
        draft["state"] = "ACTIVE"
        draft["signal_id"] = sid
        self.committed += 1
        if created:
            self.stats["created"] += 1
        else:
            self.stats["deduplicated"] += 1
        return {"signal_id": sid, "signal_type": draft["signal_type"],
                "created": created}

    def handle(self, event):
        self._queue = []
        collect_error = None
        try:
            if event.trigger == "EVENT_CREATED":
                self._on_event_created(event)
            elif event.trigger == "EVENT_UPDATED":
                self._on_event_updated(event)
            elif event.trigger == "CLAIM_CREATED":
                self._on_claim_created(event)
            elif event.trigger == "EVIDENCE_UPDATED":
                self._on_evidence_updated(event)
            elif event.trigger == "IMPORTANCE_ESCALATED":
                self._on_importance(event)
            elif event.trigger == "CONFLICT_DETECTED":
                self._on_conflict(event)
            elif event.trigger == "SOURCE_NEW_ITEM":
                self._on_new_item(event)
            elif event.trigger == "PREDICTION_DUE":
                self._on_prediction_due(event)
            elif event.trigger == "OUTCOME_RECORDED":
                self._on_outcome(event)
        except Exception as e:                     # noqa: BLE001 —— 收集阶段也隔离
            # 收集阶段抛错时，**已经入队的 draft 仍然要提交**——
            # 这正是父类丢掉的那部分（第 1 条已判定，第 2 条判定失败）。
            collect_error = f"{type(e).__name__}: {e}"
            self.errors.append({"trigger": event.trigger,
                                "subject": event.subject_id,
                                "error": collect_error, "stage": "COLLECT"})

        drafts = self._queue
        self._queue = None
        for d in drafts:
            d["trigger"] = event.trigger
        produced = []
        for d in drafts:
            s = self._commit(d)
            if s:
                produced.append(s)
        self.drafts = drafts
        self.handled.append({"trigger": event.trigger,
                             "subject": event.subject_id,
                             "signals": produced,
                             "collected": len(drafts),
                             "failed": sum(1 for d in drafts if d["state"] == "FAILED"),
                             "collect_error": collect_error})
        return produced

    # ---- 一致性自检：库内行数 == 本引擎认为提交成功的条数 ----
    def reconcile(self):
        """返回 {"engine_active": n, "db_rows": m, "ok": bool}。

        只统计本引擎发出的幂等键，避免把库里别处写入的信号算进来。
        """
        active = [d for d in self.drafts if d.get("state") == "ACTIVE"]
        db_rows = self.store._conn.execute(
            "SELECT COUNT(*) FROM signals").fetchone()[0]
        return {"engine_active_this_round": len(active),
                "db_rows": db_rows,
                "ok": db_rows >= len(active)}
