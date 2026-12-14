"""领域事件总线 / Signal 自动触发 / 预测快照（FIO-PHASE-02 E 线）。

## 与既有「事件」的关系

项目里已经有两个叫 "event" 的东西，含义完全不同，这里必须说清楚：

    state_store 的 `events`   —— **投递单元**。一条待推送消息的状态机
                                 （DISCOVERED → … → COMMITTED）。
    event_aggregate 的 event  —— **新闻事件**。「同一件事」的多篇报道聚合体。
    本模块的 DomainEvent      —— **领域事件**。「发生了什么值得反应的变化」。

三者不是一套东西，也不该合成一套：投递状态机管的是「发没发出去」，
新闻事件管的是「这是不是同一件事」，领域事件管的是「要不要触发分析」。
本模块是**唯一**的领域事件总线；不新建第二套。

## 幂等：重复触发不得无限生成信号

同一事件连续更新 5 次，只该有一条 `IMPORTANCE_ESCALATED`。
实现方式不是「查一下有没有」，而是给每条信号算一个**业务幂等键**：

    key = signal_type : 主体ID : 事实指纹

事实指纹是「触发这一刻的事实摘要」（证据集合、等级变化、冲突双方）。
事实没变 → 键相同 → `emit_signal` 命中唯一索引返回 `created=False`；
事实变了（新增一条反向证据）→ 键不同 → 允许新信号。
这样既不会重复刷屏，也不会把「真的变了」压掉。
"""

import datetime
import hashlib
import json

# 九种触发源（§E1）。命名与 state_store 的投递状态刻意不用同一套词。
TRIGGERS = (
    "SOURCE_NEW_ITEM",
    "CLAIM_CREATED",
    "EVIDENCE_UPDATED",
    "EVENT_CREATED",
    "EVENT_UPDATED",
    "IMPORTANCE_ESCALATED",
    "CONFLICT_DETECTED",
    "PREDICTION_DUE",
    "OUTCOME_RECORDED",
)

# Signal 类型。与触发源是多对一：一个 EVENT_CREATED 可能产出 NEW_EVENT，
# 也可能同时产出 OFFICIAL_ANNOUNCEMENT（如果那条报道是官方口径）。
SIGNAL_TYPES = (
    "NEW_EVENT",
    "NEW_CLAIM",
    "NEW_EVIDENCE",
    "EVIDENCE_CONTRADICTS",
    "IMPORTANCE_ESCALATED",
    "OFFICIAL_ANNOUNCEMENT",
    "CROSS_EVENT_LINK",
    "PREDICTION_DUE",
    "OUTCOME_RECORDED",
)

IMPORTANCE_ORDER = {"C": 0, "B": 1, "A": 2, "S": 3}

# 需要「证据可追」的两类信号：没有 evidence_refs 就不许写。
# 事件级信号（NEW_EVENT / OFFICIAL_ANNOUNCEMENT 等）不在此列——
# 它们的成立条件是「事件行存在 / 官方口径」，不强求证据链。
EVIDENCE_REQUIRED_TYPES = ("NEW_EVIDENCE", "EVIDENCE_CONTRADICTS")

# BLK-2：Prediction 的产品定义（对象/期限/结果判定/概率校准）尚未决策，
# 所以 `PREDICTION_DUE` / `OUTCOME_RECORDED` 这两类触发在**接入层显式关闭**：
# intel_bridge 不会构造这两个 DomainEvent。这里保留常量供接入层引用，
# 而不是在引擎内部把它们硬关掉——引擎内部关掉会让 PHASE-02 的 32 项
# 信号测试与 e2e 基线变成假绿（那些测试明确要求这两类能发出）。
PREDICTION_TRIGGERS = ("PREDICTION_DUE", "OUTCOME_RECORDED")


def _env_int(name, default):
    """环境变量取整数。缺失/非法一律回落默认值，不抛。"""
    import os
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return default


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _fingerprint(*parts):
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _idem(signal_type, subject, fact):
    return f"{signal_type}:{subject}:{_fingerprint(fact)}"


class DomainEvent:
    """一条领域事件。字段刻意少：只带「谁变了」和「变成什么」。"""

    __slots__ = ("trigger", "subject_id", "payload", "occurred_at")

    def __init__(self, trigger, subject_id, payload=None, occurred_at=None):
        if trigger not in TRIGGERS:
            raise ValueError(f"未登记的触发源 {trigger!r}，允许：{TRIGGERS}")
        self.trigger = trigger
        self.subject_id = subject_id
        self.payload = payload or {}
        self.occurred_at = occurred_at or _now()

    def to_dict(self):
        return {"trigger": self.trigger, "subject_id": self.subject_id,
                "occurred_at": self.occurred_at,
                "payload_keys": sorted(self.payload.keys())}


class SignalEngine:
    """把领域事件翻译成 Signal，写入情报库。"""

    def __init__(self, store):
        self.store = store
        self.handled = []        # [{trigger, subject, signals:[{id,type,created}]}]
        self.errors = []
        # ---- FIO-PHASE-04 B3：触发控制 ----
        # 单轮上限：接入生产之前必须有，否则第一次跑就可能把 signals 表灌满。
        # 默认 50 偏保守：一轮 200 条候选事件时，信号流本来也不该有 200 条。
        self.max_per_round = _env_int("FIO_SIGNAL_MAX_PER_ROUND", 50)
        # 冷却窗口：0 = 关闭。**默认必须为 0**，因为「多久算刷屏」是产品规则
        # （PHASE-04 D-1 待负责人决策）。开发侧只实现机制，不自定业务阈值。
        self.cooldown_hours = _env_int("FIO_SIGNAL_COOLDOWN_HOURS", 0)
        # 冷却只作用于「同一主体反复小幅变化」最容易刷屏的类型。
        # 不把 NEW_EVIDENCE 放进来：证据变化正是要看见的东西，
        # 对它做冷却等于把「真的变了」压掉，和幂等键的设计意图相反。
        self.cooldown_types = ("IMPORTANCE_ESCALATED",)
        self.stats = {"attempted": 0, "created": 0, "deduplicated": 0,
                      "limited": 0, "cooled": 0, "failed": 0,
                      "evidence_rejected": 0}

    # ---- 单条事件 → 若干 Signal ----
    def handle(self, event: DomainEvent):
        produced = []
        try:
            if event.trigger == "EVENT_CREATED":
                produced += self._on_event_created(event)
            elif event.trigger == "EVENT_UPDATED":
                produced += self._on_event_updated(event)
            elif event.trigger == "CLAIM_CREATED":
                produced += self._on_claim_created(event)
            elif event.trigger == "EVIDENCE_UPDATED":
                produced += self._on_evidence_updated(event)
            elif event.trigger == "IMPORTANCE_ESCALATED":
                produced += self._on_importance(event)
            elif event.trigger == "CONFLICT_DETECTED":
                produced += self._on_conflict(event)
            elif event.trigger == "SOURCE_NEW_ITEM":
                produced += self._on_new_item(event)
            elif event.trigger == "PREDICTION_DUE":
                produced += self._on_prediction_due(event)
            elif event.trigger == "OUTCOME_RECORDED":
                produced += self._on_outcome(event)
        except Exception as e:                      # 单条信号失败不得中断总线
            self.stats["failed"] += 1
            self.errors.append({"trigger": event.trigger,
                                "subject": event.subject_id,
                                "error": f"{type(e).__name__}: {e}"})
        # `_new()` 在冷却命中 / 证据不足时会返回 None：直接丢掉，
        # 不能把 None 塞进 handled，否则 summary 会把「没发的」算成「发了」。
        produced = [p for p in produced if p]
        self.handled.append({"trigger": event.trigger,
                             "subject": event.subject_id,
                             "signals": produced})
        return produced

    def emit_all(self, events):
        """逐条处理，受**单轮上限**约束（FIO-PHASE-04 B3）。

        上限判定放在 `handle()` 之前而不是 `_new()` 里：
        放在 _new 里会把「同一条事件的两个信号」拆成「一个发了一个没发」，
        调用方看到的是半条事件，行为不一致且难排查。
        超过上限的 DomainEvent 计 `limited`，不是 `failed`——它没失败，只是没轮到。
        """
        out = []
        for e in events:
            if self.stats["attempted"] >= self.max_per_round:
                self.stats["limited"] += 1
                continue
            out.extend(self.handle(e))
        return out

    # ---- 各触发源的处理 ----
    def _cooled(self, signal_type, subject):
        """冷却窗口内是否已发过同类型、同主体的信号。

        冷却只能挡「同一主体的重复类型」，不能挡「不同的事实」——
        所以它排在幂等键检查**之前**，但只用 `created_at` 判断时间窗，
        不参与事实指纹计算。`FIO_SIGNAL_COOLDOWN_HOURS` 默认 0 = 关闭，
        因为窗口长度是产品规则（D-1 待负责人决策），开发侧不自定阈值。
        """
        if not self.cooldown_hours or not subject:
            return False
        if signal_type not in self.cooldown_types:
            return False
        fn = getattr(self.store, "signals_for_subject", None)
        if fn is None:
            return False
        try:
            rows = fn(subject)
        except Exception:                          # noqa: BLE001 —— 查不到就不冷却
            return False
        cut = (datetime.datetime.now(datetime.timezone.utc)
               - datetime.timedelta(hours=self.cooldown_hours))
        for r in rows:
            if r.get("signal_type") != signal_type:
                continue
            ts = r.get("created_at") or ""
            try:
                t = datetime.datetime.fromisoformat(ts)
            except (TypeError, ValueError):
                continue
            if t.tzinfo is None:
                t = t.replace(tzinfo=datetime.timezone.utc)
            if t >= cut:
                return True
        return False

    def _new(self, signal_type, subject, fact, trigger_reason, *,
             related_events=None, evidence_refs=None, confidence=0.6):
        # 证据型信号必须带证据：否则「证据型信号」这个类别本身就是空话，
        # 事后无法回答「这条冲突信号是基于哪两条证据判出来的」。
        if signal_type in EVIDENCE_REQUIRED_TYPES and not (evidence_refs or []):
            self.stats["evidence_rejected"] += 1
            raise ValueError(f"{signal_type} 必须携带 evidence_refs，否则证据不可追")
        if self._cooled(signal_type, subject):
            self.stats["cooled"] += 1
            return None
        self.stats["attempted"] += 1
        try:
            sid, created = self.store.emit_signal(
                signal_type=signal_type,
                idempotency_key=_idem(signal_type, subject, fact),
                trigger_reason=trigger_reason,
                related_events=related_events or ([subject] if subject else []),
                evidence_refs=evidence_refs or [],
                confidence=confidence)
        except Exception as e:                      # noqa: BLE001
            self.stats["failed"] += 1
            self.errors.append({"trigger": "", "subject": subject,
                                "signal_type": signal_type,
                                "error": f"{type(e).__name__}: {e}",
                                "stage": "EMIT"})
            return None
        if created:
            self.stats["created"] += 1
        else:
            self.stats["deduplicated"] += 1
        return {"signal_id": sid, "signal_type": signal_type, "created": created}

    def _on_event_created(self, e):
        ev = self.store.get_event(e.subject_id)
        if not ev:
            return []
        out = [self._new("NEW_EVENT", e.subject_id,
                         {"title": ev["title"], "first_seen": ev["first_seen_at"],
                          "evidence_state": "URL_ONLY"},
                         # 事件行的 evidence_refs 存的是 URL 列表，不是
                         # evidence_id。硬塞进 signals.evidence_refs 会让
                         # 「按 evidence_id 反查」直接失效 —— 那是伪造引用。
                         # 所以这里显式标注证据状态，而不是装作有证据（P8-NEW-07）。
                         f"新事件入库：{ev['title'][:60]}｜证据状态：URL_ONLY（事件行仅有来源 URL）",
                         confidence=0.8)]
        if ev["evidence_status"] == "OFFICIAL_CONFIRMED":
            out.append(self._new(
                "OFFICIAL_ANNOUNCEMENT", e.subject_id,
                {"status": ev["evidence_status"], "title": ev["title"]},
                "事件首报即官方口径", confidence=0.95))
        return out

    def _on_event_updated(self, e):
        """事件更新：只有在「证据状态变了」或「独立源数变了」时才出信号。"""
        ev = self.store.get_event(e.subject_id)
        if not ev:
            return []
        before = e.payload.get("before") or {}
        # 证据型信号必须能指回证据（B 线草案 2 的延伸）。
        # 事件行本来就存了 evidence_refs（"凭什么这么判"的依据清单），
        # 直接带上即可；没有依据清单就不发「证据更新」——
        # 一条指不出证据的「证据更新」信号，只会让事后核查无从下手。
        refs = [r for r in (ev.get("evidence_refs") or []) if r]
        if not refs:
            return []
        out = []
        if before.get("evidence_status") and before["evidence_status"] != ev["evidence_status"]:
            out.append(self._new(
                "NEW_EVIDENCE", e.subject_id,
                {"from": before["evidence_status"], "to": ev["evidence_status"]},
                f"证据状态变化：{before['evidence_status']} → {ev['evidence_status']}",
                evidence_refs=refs, confidence=0.7))
        if (before.get("independent_groups") is not None
                and before["independent_groups"] != ev["independent_groups"]):
            out.append(self._new(
                "NEW_EVIDENCE", e.subject_id,
                {"groups_from": before["independent_groups"],
                 "groups_to": ev["independent_groups"]},
                f"独立来源数变化：{before['independent_groups']} → "
                f"{ev['independent_groups']}", evidence_refs=refs, confidence=0.7))
        return out

    def _on_claim_created(self, e):
        claim = self.store.get_claim(e.subject_id)
        if not claim:
            return []
        # related_events 里必须装 **event_id**（B 线草案 3）。
        # 旧实现直接落 subject（= claim_id），于是「按事件反查信号」会漏掉
        # 全部 Claim 级信号——字段名叫 related_events，装的却是 claim_id。
        # claims.event_id 在 A3 修正后已是库内真实事件 ID，可以直接用。
        # claim 尚未归属事件时才退回 subject，保持旧行为而不是丢信号。
        ev = claim.get("event_id") or e.subject_id
        # NEW_CLAIM 也带证据引用（P8-NEW-07 的一半）：主张刚建立时往往已经
        # 有同批证据落库了，过去这里一律不带，导致 30 条 NEW_CLAIM 全是
        # evidence_refs=[]，事后只能靠 claim→evidence 反查。
        # 没有证据的不伪造：在触发原因里写明「证据状态：PENDING」，
        # 让「空」和「未核验」在数据结构上可区分。
        refs = []
        try:
            refs = [r["evidence_id"] for r in self.store.evidence_for_claim(e.subject_id)]
        except Exception:                          # noqa: BLE001
            refs = []
        reason = f"新主张：{claim['claim_key']}"
        if not refs:
            reason += "｜证据状态：PENDING（尚无 Evidence 行）"
        return [self._new("NEW_CLAIM", e.subject_id,
                          {"claim_key": claim["claim_key"],
                           "evidence_state": "EVIDENCE_LINKED" if refs else "PENDING"},
                          reason, confidence=0.6,
                          related_events=[ev], evidence_refs=refs)]

    def _related_of_claim(self, claim_id):
        """Claim 级信号的 related_events 应该是**所属事件**，不是 claim_id。

        字段名叫 related_events，装 claim_id 会让「按事件反查信号」漏掉
        全部 Claim 级信号。claims.event_id 在 A3 修正后是库内真实事件 ID；
        claim 尚未归属事件时才退回 claim_id，保持旧行为而不是丢信号。
        """
        try:
            c = self.store.get_claim(claim_id)
        except Exception:                          # noqa: BLE001
            c = None
        if c and (c.get("event_id") or ""):
            return [c["event_id"]]
        return [claim_id]

    def _on_evidence_updated(self, e):
        claim_id = e.subject_id
        rows = self.store.evidence_for_claim(claim_id)
        if not rows:
            return []
        stances = {r["stance"] for r in rows}
        out = []
        related = self._related_of_claim(claim_id)
        # 事实指纹 = 证据集合（id + 立场）。新增一条反向证据 → 指纹变 → 出新信号。
        fact = sorted((r["evidence_id"], r["stance"]) for r in rows)
        out.append(self._new(
            "NEW_EVIDENCE", claim_id, fact,
            f"证据更新：共 {len(rows)} 条（支持 "
            f"{sum(1 for r in rows if r['stance'] == 'SUPPORTS')} / 反驳 "
            f"{sum(1 for r in rows if r['stance'] == 'CONTRADICTS')}）",
            related_events=related,
            evidence_refs=[r["evidence_id"] for r in rows], confidence=0.7))
        if "CONTRADICTS" in stances and "SUPPORTS" in stances:
            conflict_fact = sorted(r["evidence_id"] for r in rows
                                   if r["stance"] in ("SUPPORTS", "CONTRADICTS"))
            out.append(self._new(
                "EVIDENCE_CONTRADICTS", claim_id, conflict_fact,
                "同一主张下同时存在支持与反驳证据",
                related_events=related,
                evidence_refs=conflict_fact, confidence=0.85))
        return out

    def _on_importance(self, e):
        before = e.payload.get("before", "")
        after = e.payload.get("after", "")
        if not before or not after or before == after:
            return []
        if IMPORTANCE_ORDER.get(after, -1) <= IMPORTANCE_ORDER.get(before, -1):
            return []
        return [self._new("IMPORTANCE_ESCALATED", e.subject_id,
                          {"from": before, "to": after},
                          f"重要性升级：{before} → {after}", confidence=0.8)]

    def _on_conflict(self, e):
        rows = self.store.evidence_for_claim(e.subject_id)
        sup = sorted(r["evidence_id"] for r in rows if r["stance"] == "SUPPORTS")
        con = sorted(r["evidence_id"] for r in rows if r["stance"] == "CONTRADICTS")
        if not sup or not con:
            return []
        return [self._new("EVIDENCE_CONTRADICTS", e.subject_id,
                          {"supporting": sup, "contradicting": con},
                          f"冲突：{len(sup)} 条支持 vs {len(con)} 条反驳",
                          related_events=self._related_of_claim(e.subject_id),
                          evidence_refs=sup + con, confidence=0.9)]

    def _on_new_item(self, e):
        """新原始条目本身不产生 Signal —— 它只是「有东西进来了」。

        为什么：每个源每轮几十条，为每条都发信号会把信号流冲成日志流，
        真正需要反应的冲突和升级会被淹没。条目要经过抽取、成主张、
        入事件之后，才有资格谈「信号」。
        """
        return []

    def _on_prediction_due(self, e):
        pred = self.store.get_prediction(e.subject_id)
        if not pred or pred["evaluation_status"] != "OPEN":
            return []
        return [self._new("PREDICTION_DUE", e.subject_id,
                          {"deadline": pred["evaluation_deadline"]},
                          f"预测到期未评估：{pred['question'][:40]}", confidence=0.9)]

    def _on_outcome(self, e):
        # 必须校验预测存在：否则任意 subject 都能发出一条「预测已评估」，
        # 信号流里会出现指向不存在对象的记录，且表面看一切正常。
        pred = self.store.get_prediction(e.subject_id)
        if not pred:
            return []
        return [self._new("OUTCOME_RECORDED", e.subject_id,
                          {"outcome": e.payload.get("outcome", "")},
                          f"预测已评估：{e.payload.get('outcome', '')}",
                          confidence=0.9)]

    # ---- 统计 ----
    def summary(self):
        produced = [s for h in self.handled for s in h["signals"]]
        created = sum(1 for s in produced if s["created"])
        by_type = {}
        for s in produced:
            by_type[s["signal_type"]] = by_type.get(s["signal_type"], 0) + 1
        return {"events_handled": len(self.handled),
                "signals_produced": len(produced),
                "signals_created": created,
                "signals_deduplicated": len(produced) - created,
                "by_type": by_type,
                "errors": self.errors,
                # B3 细分口径：与桥接层 attempted/written/deduped/limited 同形，
                # 但不混入桥接层的 attempted——两者分母不同，混在一起会算错率。
                "control": dict(self.stats),
                "max_per_round": self.max_per_round,
                "cooldown_hours": self.cooldown_hours}


# ==================== 预测 ====================
class PredictionBook:
    """预测快照台账。快照只写一次，结果只追加，绝不覆盖。"""

    def __init__(self, store):
        self.store = store

    def open(self, *, question, forecast, probability, snapshot, assumptions,
             created_at, deadline):
        """建一个预测。同一 (question, created_at) 重复调用返回同一个 ID。"""
        snapshot = dict(snapshot)
        # 快照里必须写明「这一刻看到了什么」。没有它，回测就变成了
        # 「用今天的知识预测昨天」——那是作弊，不是预测。
        snapshot.setdefault("as_of", created_at)
        snapshot.setdefault("immutable", True)
        return self.store.create_prediction(
            question=question, forecast=forecast, probability=probability,
            snapshot=snapshot, assumptions=assumptions,
            created_at=created_at, evaluation_deadline=deadline)

    def due(self, now=None):
        now = now or _now()
        out = []
        for p in self.store.predictions():
            if p["evaluation_status"] != "OPEN":
                continue
            if p["evaluation_deadline"] and p["evaluation_deadline"] <= now:
                out.append(p)
        return out

    def evaluate(self, prediction_id, *, outcome, detail="", evaluator="program",
                 recorded_at=None):
        if outcome not in ("HIT", "MISS", "PARTIAL", "VOID"):
            raise ValueError(f"非法结果 {outcome!r}，允许 HIT/MISS/PARTIAL/VOID")
        oid = self.store.record_outcome(prediction_id, outcome=outcome,
                                        detail=detail, evaluator=evaluator,
                                        recorded_at=recorded_at)
        return {"outcome_id": oid, "prediction_id": prediction_id,
                "outcome": outcome}

    def accuracy(self):
        """准确率必须给分子分母，不能只报百分比。"""
        preds = self.store.predictions()
        evaluated = [p for p in preds if p["evaluation_status"] == "EVALUATED"]
        outs = {o["prediction_id"]: o["outcome"] for o in self.store.outcomes()}
        hits = sum(1 for p in evaluated if outs.get(p["prediction_id"]) == "HIT")
        return {"predictions": len(preds), "evaluated": len(evaluated),
                "hits": hits, "hits_over_evaluated": [hits, len(evaluated)],
                "pending": len(preds) - len(evaluated)}
