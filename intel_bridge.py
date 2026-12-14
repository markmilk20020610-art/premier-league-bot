"""正式情报库桥接层（FIO-PHASE-03 T-P0-02 / T-P0-05 / T-P0-01 / T-P0-04，
FIO-PHASE-03-CORRECTION-01 A/B 线）。

把生产每轮的真实来源 / 条目 / 事件 / Claim / Evidence / Trace 写进
`intel_store` 的私有 SQLite 库，形成可查询、可对账的正式账本。

## 与 state.json 的关系

    state.json   —— 公开、被 git 跟踪、每轮提交。只放投递状态机与 opaque 句柄，
                    是**唯一真相**（source of truth）。
    intel_store  —— 私有 SQLite。只做只读镜像 + 分析对象持久化。

桥接层只写不读、只镜像不裁决：它**绝不**反过头来改变 state.json 的判定、
去重结论、审核路由或投递行为。任何写库失败都只记结构化错误，绝不向上抛
异常打断采集与投递主流程。

## 四条硬约束

1. **默认关闭**。开关是环境变量，读不到 / 格式错 / 解析失败，一律视为关。
   绝不允许「非空字符串即 True」——那会把 `"0"`、`"false"`、`"no"` 误开。
   子开关（claims / trace）**不得绕过总开关**：类内再做一次总开关校验，
   使「直接构造 Bridge」也绕不过去。
2. **只写不读**（对判定而言）。读只在两处发生：① 事件指纹对齐；② 已存在
   RawItem 的查找（用于让 Evidence 挂到真实 ID 上）。两处读的结果都只影响
   「库内写哪一行 / 复用哪个 ID」，不会回流进 state 或投递。
3. **失败不抛**。open 失败 → 整轮跳过写入并记 warning；单条写失败 → 跳过
   该条累计进 errors，继续下一条。
4. **不迁移、不建重复表**。直接复用 `intel_store` 的 v2 Schema；本层不执行
   任何 DDL / ALTER / 版本升级。发现结构不满足时由上层提出最小变更方案。

## FIO-PHASE-03-CORRECTION-01 修正的三件事

### A. ID 必须真实对齐（原来不对齐）

原实现里 Evidence 的 `raw_id` 是 `_stable_id("raw", domain, hash)` 现算的，
`source_id` 直接塞了域名；而 raw_items 表里的主键是
`_id("raw", source_id, content_hash or canonical_url or title)`，sources 表里
是 `_id("src", domain)`。于是 evidence 挂在一对**库里不存在的** ID 上：
外键没开、行数对得上、查询全 miss——这是最难发现的一类错。

现在改为单向数据流，ID 全部由 store 生成、由桥接层原样传递：

    Source(source_id) → RawItem(raw_id, source_id) → Evidence(raw_id, source_id)
                                                       → Claim(claim_id, event_id)
                                                          → Event(event_id)

`_item_index` / `_hash_index` 缓存本轮真实 ID；跨轮/跨进程则按 canonical_url
回查库内已有行。**查不到就不写证据**（记 `EVIDENCE_NO_RAW`），绝不现编 ID。

### B. Claim 不把标题当既成事实

`claims.build(title)` 只是「主张构造器」，它不知道这条主张有没有被抽取过。
直接把文章标题当 FACTUAL 写进去，等于把「记者这么写」变成「事情是这样」。
现在用 claim_type 明确区分抽取状态：

    CLAIM_CANDIDATE    仅由标题得到，尚未抽取 → 只是候选
    UNVERIFIED_CLAIM   调用方给了明确主张文本，但未验证
    FACTUAL / REPORTED / SPECULATIVE   已抽取并标注说法性质（claims.py 口径）

`claim_status` 仍由证据推导（UNVERIFIED / SUPPORTED / REFUTED / CONFLICTING），
两个字段各管一件事，不互相冒充。

### C. 批次与 Trace 轮次

`batch_id` 原来只有 `observed_at + pid`：同一进程内每轮都相同，于是
「这行是哪一轮写的」永远查不出来。现在批次键 = 轮次时间 + PID + 进程启动
纳秒 + 序号，同轮重试稳定、异轮必不同。

Trace 的 `run_id` 原来是 `(item_id, stage, 序号)`，两轮遇到同一条目同一阶段
就撞同一个主键，UPSERT 把上一轮的历史**覆盖**掉（且 `created_at` 不更新，
看起来像只有一轮）。现在 `run_id` 里带轮次键：异轮独立成行，同轮重试幂等。
`record_stage()` 没有 `observed_at` 参数，业务观测时间写进 `linked_ids`
的 `observed_at`，`created_at` 保持「数据库写入时间」的含义——两者不再混称。

## 配置

    FIO_INTEL_BRIDGE_ENABLED   默认 "0"；"1"/"true"/"yes"/"on" 才开
    FIO_INTEL_CLAIMS_ENABLED   默认关；Claim/Evidence 子开关
    FIO_INTEL_TRACE_ENABLED    默认关；IntakeTrace 子开关
    FIO_INTEL_DB_PATH          默认 data/phase03/prod_intel.db
    FIO_INTEL_MAX_WRITES       单轮写入上限，默认 200（保守）
"""

import datetime
import hashlib
import json
import os
import re
import time

# ==================== 开关解析 ====================
# 只认白名单里的「真」值；其余（空、0、false、no、off、垃圾串）一律 False。
_TRUE_VALUES = ("1", "true", "yes", "on")


def _env_flag(name, default=False):
    raw = os.environ.get(name, "")
    if raw is None:
        return default
    return raw.strip().lower() in _TRUE_VALUES


def _env_int(name, default):
    try:
        return int(os.environ.get(name, "").strip() or default)
    except (TypeError, ValueError):
        return default


def bridge_enabled():
    """桥接总开关。子功能（trace/claims）各自还有独立开关，但都以它为前置。"""
    return _env_flag("FIO_INTEL_BRIDGE_ENABLED")


def claims_enabled():
    return bridge_enabled() and _env_flag("FIO_INTEL_CLAIMS_ENABLED")


def trace_enabled():
    return bridge_enabled() and _env_flag("FIO_INTEL_TRACE_ENABLED")


def entities_enabled():
    """Entity / Relationship 子开关（FIO-PHASE-04 A 线）。

    与 claims/trace 同形：必须先过总开关，子开关不能单独打开——
    否则「总开关关着、库里却在写实体」这种状态会让人误判桥接已停用。
    """
    return bridge_enabled() and _env_flag("FIO_INTEL_ENTITIES_ENABLED")


def signals_enabled():
    """Signal 子开关（FIO-PHASE-04 B 线）。同样以总开关为前置。"""
    return bridge_enabled() and _env_flag("FIO_INTEL_SIGNALS_ENABLED")



def default_db_path():
    return os.environ.get("FIO_INTEL_DB_PATH", "").strip() or "data/phase03/prod_intel.db"


def max_writes_per_round():
    return _env_int("FIO_INTEL_MAX_WRITES", 200)


# ==================== 批次标识 ====================
# 进程级常量：同一进程的多次 Bridge 共享，不同进程必然不同。
_PROC_START_NS = time.time_ns()
_SEQ = [0]


def _next_seq():
    _SEQ[0] += 1
    return _SEQ[0]


def new_batch_id(observed_at="", seq=None):
    """一轮写入的批次标识。

    · 传了 observed_at（bot.py 每轮都传）：同轮重试得到**同一个** batch ——
      重试不该被当成新一轮，否则「同一批写了两遍」无法识别。
    · 没传 observed_at：退回进程内自增序号，保证两次调用不重号（原来只按
      pid 算，同进程恒等，等于没有批次概念）。

    无论哪条路径，进程启动纳秒都在键里，跨进程不会撞。
    """
    if seq is None:
        seq = 0 if observed_at else _next_seq()
    raw = f"{observed_at}\x1f{os.getpid()}\x1f{_PROC_START_NS}\x1f{seq}"
    return "bat_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


# ==================== 统计容器（T-P2-03 写入监控） ====================
# 错误种类 → 独立计数器。要求「attempted / written / deduped / limited / skipped
# 五件事分开记」，所以不能只有一个 failed。
_KIND_COUNTER = {
    "OPEN_FAILED": "open_failed",
    "DUPLICATE_RISK": "duplicate_risk",
    "CLAIM_BUILD_FAILED": "claim_build_failed",
    "EVIDENCE_WRITE": "evidence_write_failed",
    "TRACE_WRITE": "trace_write_failed",
    "EVENT_WRITE": "event_write_failed",
    "ITEM_WRITE": "item_write_failed",
    "SOURCE_WRITE": "source_write_failed",
    "EVENT_CLAIM_LINK": "event_claim_link_failed",
}

_MAX_ERRORS = 200
# 单类错误的保留上限（P8-NEW-05）。总量是 200，单类先限 40：
# 这样即使某一类彻底爆发，另外几类的原因也不会被挤成空白。
_MAX_ERRORS_PER_KIND = 40

# Claim 抽取状态的默认值：调用方没给出明确主张文本时，只能记成候选。
# 取值口径（与 claims.py / intel_store.claims 列兼容，不新增状态机）：
#   CLAIM_CANDIDATE     仅标题，尚未抽取
#   UNVERIFIED_CLAIM    有明确主张文本但未验证（intel_store 列的默认值）
#   FACTUAL / REPORTED / SPECULATIVE   claims.claim_type() 的说法性质口径
CLAIM_TYPE_DEFAULT = "UNVERIFIED_CLAIM"


def _empty_stats():
    return {
        "enabled": False,
        "db_path": "",
        "batch_id": "",
        # ---- 五个互斥口径 ----
        "candidates": 0,      # 本轮候选数（分母）
        "attempted": 0,       # 实际尝试写入数（含失败）
        "written": 0,         # 成功**新增**数（与 deduped 互斥）
        "failed": 0,          # 尝试了但抛错
        "skipped": 0,         # 未尝试（开关关 / 降级 / 无依据）
        "deduped": 0,         # 幂等命中（行已存在，本次未新增）
        "limited": 0,         # 超过单轮上限被限流
        # ---- 细分计数器（T-P2-03 要求） ----
        "open_failed": 0,
        "duplicate_risk": 0,
        "claim_build_failed": 0,
        "evidence_write_failed": 0,
        "trace_write_failed": 0,
        "event_write_failed": 0,
        "item_write_failed": 0,
        "source_write_failed": 0,
        "event_claim_link_failed": 0,
        "claim_skipped": 0,
        "evidence_skipped": 0,
        "orphan_claims": 0,
        # ---- FIO-PHASE-08 P8-01：证据语义分级（与上面的 written 不是一套口径）----
        # written 是「写库成功次数」，含幂等命中与同域噪声；下面这组是**语义口径**：
        # 一条证据到底是「文本真的谈到这条主张」，还是「只是同一家媒体发的」。
        # 两者混在一起就会出现「296 条证据，实际只有 30 条能支撑主张」。
        "evidence_tier_content": 0,     # 文本层面与主张有关联（可作独立佐证候选）
        "evidence_tier_self": 0,        # 主张自己的原发媒体（是来源，不是旁证）
        "evidence_tier_context": 0,     # 仅同发布方、文本无关（只作上下文）
        "evidence_independent": 0,      # 通过独立性规则、可计为独立佐证的条数
        "evidence_independent_sources": 0,   # 上述条目折算的独立来源组数
        "evidence_context_only": 0,     # 同域噪声条数（= tier_context）
        # ---- FIO-PHASE-12 P1：时间语义（证据行到底记的是哪个时间）----
        # 修复前这两项恒为 0：所有证据的 observed_at 都写采集轮次时间，
        # 于是「用了源站发布时间」这件事根本无法从统计上看出来。
        "evidence_time_published": 0,   # 用源站发布时间落库的条数
        "evidence_time_fallback": 0,    # 源站无发布时间、退回采集时间的条数
        # ---- 关联结果（A3：Claim 用哪个 event_id） ----
        "resolved_event_id": "",
        "event_created": False,
        # ---- FIO-PHASE-04 A 线：实体与关系（独立命名空间，不进 attempted） ----
        # 为什么不混进 attempted：attempted 的口径是「桥接层写库尝试数」，
        # 已有测试断言 attempted == written + deduped + failed。实体/信号是
        # 另一层写入，混进去必须同时改三处口径，容易算错成功率。
        # 因此单开命名空间，并在报告里分别给率。
        "entities_attempted": 0,
        "entities_linked": 0,
        "entities_deduped": 0,
        "entities_unresolved": 0,
        # P0：本轮「解析不出唯一身份」的候选数（落库与不落库都计入）。
        # 与 entities_unresolved 不是一个口径：后者按 link 结果计，
        # 同一个候选在标题和正文里各出现一次会被计两次；这里按候选占位数计。
        "candidates_proposed": 0,
        "entity_link_failed": 0,
        "relationships_attempted": 0,
        "relationships_written": 0,
        "relationships_skipped": 0,
        "relationships_failed": 0,
        # ---- FIO-PHASE-04 B 线：Signal（同上，独立命名空间） ----
        "signals_attempted": 0,
        "signals_created": 0,
        "signals_deduped": 0,
        "signals_limited": 0,
        "signals_cooled": 0,
        "signals_failed": 0,
        "signals_disabled": 0,

        # ---- 时间 ----
        "started_at": "",
        "finished_at": "",
        "duration_ms": 0,
        "errors": [],
    }


def _key_norm(text):
    """主体键口径的归一化：小写 + 去掉所有非字母数字。

    不能直接用 `entities.normalize`：那个函数**只做小写、保留空格**
    （`"west bromwich albion"`），而 claim 主体键是去空格的
    （`westbromwichalbion`）。两套归一化混用，后果是「多词俱乐部一律
    对不上键」—— 而且是静默的：解析失败只表现为主体状态记成 UNKNOWN，
    不会报错。所以凡是拿「键」去和「实体名」比，都必须走这里。
    """
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _payload_dict(row):
    """把行里的 `payload` 列解析成 dict（PHASE-13 LINE B 新增）。

    ## 为什么需要这个函数，而不是就地 `json.loads`

    行可能来自两个层次：SQLite 原始行（payload 是 TEXT）与 store 层已解析
    过的行（payload 已经是 dict）。就地写 `json.loads(r.get("payload") or "{}")`
    只覆盖第一种，第二种会抛 TypeError。

    更糟的是**用 `except Exception` 兜底**：PHASE-13 第一版就是这么写的，
    而 `intel_bridge.py` 当时根本没有 `import json` —— `json.loads` 抛的是
    NameError，被兜底吞掉，于是每条证据都被当成「没有 payload」，聚簇退回
    按域名分组，「三家转载一家通稿」被算成三个独立来源。日志里没有任何异常，
    只有一个看起来合理的 `SINGLE_REPORT`。静默降级比崩溃难查得多。

    因此这里只捕获「解析类」异常，NameError / AttributeError 之类照抛：
    真出问题时要让测试红，而不是让口径悄悄变宽。
    """
    payload = row.get("payload") if isinstance(row, dict) else None
    if isinstance(payload, dict):
        return payload
    if not payload:
        return {}
    try:
        got = json.loads(payload)
    except (TypeError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


class Bridge:
    """一次采集运行周期内的桥接会话。

    用法：由 bot.run_scan_mode 在 `if bridge_enabled():` 分支内惰性创建，
    每轮一次 open → 若干次写 → flush_stats → close。关闭开关时本类根本不被
    import。

    ``round_key`` 是本轮的稳定标识（bot.py 传本轮时间戳）。同一个 round_key
    构造出的多个 Bridge 共享 batch_id；不传则每次构造视为独立批次。
    """

    def __init__(self, db_path=None, max_writes=None, round_key=None):
        self.db_path = db_path or default_db_path()
        self.max_writes = max_writes if max_writes is not None else max_writes_per_round()
        self.round_key = round_key or ""
        self.stats = _empty_stats()
        self.stats["enabled"] = bridge_enabled()
        self.stats["db_path"] = self.db_path
        # P8-01：本桥接进程内见过的独立来源组（跨 claim 去重后才是「组数」）
        self._indep_groups = set()
        # P8-NEW-05：每类错误自己的配额用量。放在实例上而不是 stats 里，
        # 免得给外部统计字典添加内部字段（下游有按键遍历的断言）。
        self._err_per_kind = {}
        self._master_on = bridge_enabled()
        self._store = None
        self._open_error = None
        self._t0 = time.perf_counter()
        self._bid = ""
        self.stats["batch_id"] = self._batch_id
        self.stats["started_at"] = self._now_iso()
        # 本轮真实 ID 索引：url / content_hash → {source_id, raw_id}
        self._item_index = {}
        self._hash_index = {}
        # 生产 event_id → 库内最终 event_id（A3 关联对齐）
        self._event_id_map = {}
        # event_id → 写入前的库内快照（仅用于给 EVENT_UPDATED 提供 before 上下文）。
        # 只在信号开关打开时才采集：关闭时不额外读库，行为与 PHASE-03 一致。
        self._before_events = {}

    # ---------------- 生命周期 ----------------
    def open(self):
        """打开库。失败不抛，记 open_error 并让后续所有写都走 skip。"""
        if self._store is not None:
            return self._store
        try:
            import intel_store
            self._store = intel_store.open_store(self.db_path, create=True)
        except Exception as e:                     # noqa: BLE001 —— 失败必须吞掉
            self._open_error = f"{type(e).__name__}: {e}"
            self._store = None
            self.stats["open_failed"] += 1
            self._record_error("OPEN_FAILED", self._open_error)
        return self._store

    def close(self):
        if self._store is not None:
            try:
                self._store.close()
            except Exception:                      # noqa: BLE001
                pass
            finally:
                self._store = None

    @property
    def healthy(self):
        return self._store is not None

    def flush_stats(self):
        """返回整轮统计快照（T-P2-03）。

        只读快照，不落库：统计本身是「运行的观测结果」，写进业务表会让
        「一行 = 一条业务事实」的约束失效。由调用方打印成结构化日志。
        """
        st = self.stats
        if not st.get("finished_at"):
            st["finished_at"] = self._now_iso()
        st["duration_ms"] = int((time.perf_counter() - self._t0) * 1000)
        snap = dict(st)
        snap["errors"] = list(st["errors"])
        return snap

    # ---------------- 写入预算 ----------------
    def _budget_left(self):
        return max(0, self.max_writes - self.stats["attempted"])

    def _record_error(self, kind, detail="", item=None):
        """记结构化错误 + 命中细分计数器。不改变 written/skipped 口径。

        每类错误有**独立**配额（P8-NEW-05）。旧实现所有类型共用 `_MAX_ERRORS`
        这个总容量，实测 ENTITY_CANDIDATE 一口气占满 200 条，于是关系跳过的
        真实原因（PREDICATE_NOT_MAPPED / ENDPOINT_UNRESOLVED）一条都没留下，
        30 条 claim 里有 28 条事后查不到为什么没建出关系。

        现在：每类最多留 `_MAX_ERRORS_PER_KIND` 条，超出部分只计入
        `errors_suppressed`，总数仍受 `_MAX_ERRORS` 约束（防止内存无界）。
        计数（`_KIND_COUNTER`）永远走全量，不因截断而少记。
        """
        bucket = _KIND_COUNTER.get(kind)
        if bucket:
            self.stats[bucket] = self.stats.get(bucket, 0) + 1
        used = self._err_per_kind.get(kind, 0)
        if used >= _MAX_ERRORS_PER_KIND or len(self.stats["errors"]) >= _MAX_ERRORS:
            self.stats["errors_suppressed"] = self.stats.get("errors_suppressed", 0) + 1
            return
        self._err_per_kind[kind] = used + 1
        self.stats["errors"].append({"kind": kind, "detail": detail, "item": item})

    def _record_skip(self, kind, detail="", item=None):
        """未尝试写入（开关关 / 降级 / 无依据）→ skipped，不是 failed。"""
        self.stats["skipped"] += 1
        self._record_error(kind, detail, item)

    def _record_fail(self, kind, detail="", item=None):
        """尝试了但抛错 → failed。"""
        self.stats["failed"] += 1
        self._record_error(kind, detail, item)

    def _guard(self):
        """总开关 / 库可用性前置校验。返回 True 表示可以继续写。"""
        if not self._master_on:
            self._record_skip("BRIDGE_DISABLED", "FIO_INTEL_BRIDGE_ENABLED 未开")
            return False
        return True

    # ==================== 1. Source / RawItem / Event（T-P0-02） ====================
    def record_scan(self, prod_event, items, observed_at=""):
        """写一轮的事件 + 条目 + 来源元数据。只写不读。

        prod_event: 生产侧事件字典（含 event_id / title / evidence_status /
                    evidence_url / event_type 等）。items: 本轮原始条目列表。

        返回 stats 字典，其中：
          · ``resolved_event_id`` —— 本轮事件在库内的**最终** event_id
            （指纹命中时是复用值，不等于生产 ID）。调用方写 Claim 必须用它。
          · ``event_created``     —— 是否新建（False = 指纹命中复用）。
        """
        st = self.stats
        st["candidates"] += len(items or [])
        if not self._guard():
            return st
        if not self.healthy:
            self._record_skip("OPEN_FAILED", self._open_error or "store 未打开")
            return st

        try:
            resolved, created = self._write_scan(prod_event, items, observed_at)
            st["resolved_event_id"] = resolved or ""
            st["event_created"] = bool(created)
        except Exception as e:                     # noqa: BLE001
            # 兜底：任何未预料的异常都不能穿出去
            self._record_skip("BRIDGE_INTERNAL", f"{type(e).__name__}: {e}")
        return st

    def _write_scan(self, prod_event, items, observed_at=""):
        st = self.stats
        store = self._store
        prod_event = prod_event or {}
        now = observed_at or self._now_iso()

        event_id = prod_event.get("event_id") or ""
        title = prod_event.get("title") or prod_event.get("article_title") or ""
        evidence_status = prod_event.get("evidence_status") or ""
        evidence_url = prod_event.get("evidence_url") or ""
        fingerprint = prod_event.get("event_fingerprint") or ""
        event_type = prod_event.get("event_type") or ""

        # T-P0-05 对齐：能对上指纹就复用，否则以生产 event_id 新建。
        resolved_id, created = self._resolve_event_id(
            event_id=event_id, title=title, url=evidence_url, fingerprint=fingerprint)

        if not resolved_id:
            # 连事件 ID 都定不下来 → 整轮不写，避免写出无主 event
            self._record_skip("EVENT_ID_UNRESOLVED", "无法确定事件 ID", event_id)
            return "", False

        # 生产 ID → 库内 ID 的映射必须在本轮一直有效，供 record_claims 使用。
        if event_id:
            self._event_id_map[event_id] = resolved_id
        self._event_id_map.setdefault(resolved_id, resolved_id)

        if self._budget_left() <= 0:
            st["limited"] += 1
            return resolved_id, False

        st["attempted"] += 1
        # 信号需要「变成什么」，也就是要有 before。只在信号开关打开时读一次，
        # 关闭时不多读一行库（PHASE-03 的「只写不读」在默认态保持不变）。
        if signals_enabled():
            try:
                prev = store.get_event(resolved_id)
                if prev:
                    self._before_events[resolved_id] = {
                        "evidence_status": prev.get("evidence_status") or "",
                        "independent_groups": prev.get("independent_groups") or 0,
                    }
            except Exception:                      # noqa: BLE001 —— 读不到就不带 before
                pass
        try:
            store.upsert_event(
                event_id=resolved_id,
                title=title,
                event_type=event_type,
                evidence_status=evidence_status,
                independent_groups=int(prod_event.get("independent_groups") or 0),
                evidence_refs=prod_event.get("evidence_refs") or [],
                domains=[d for d in (prod_event.get("domains") or []) if d],
                payload={
                    "prod_event_id": event_id or resolved_id,
                    "fingerprint": fingerprint,
                    "origin": prod_event.get("_origin", "SCAN"),
                    "batch_id": self._batch_id,
                    "observed_at": now,
                    "resolved_by": "FINGERPRINT" if not created else "PROD_ID",
                },
            )
            if not created:
                st["deduped"] += 1
            else:
                st["written"] += 1
        except Exception as e:                     # noqa: BLE001
            self._record_fail("EVENT_WRITE", f"{type(e).__name__}: {e}", event_id)

        # 条目：每条一个 raw_items 行；来源一个 sources 行。
        todo = list(items or [])
        for i, it in enumerate(todo):
            if self._budget_left() <= 0:
                st["limited"] += len(todo) - i      # 只计尚未尝试的剩余条目
                break
            self._write_item(it, prod_event)

        # FIO-PHASE-04 A 线：实体链接（写 event_entities）。
        # 必须在事件行存在之后——event_entities 没有外键，写早了就是悬挂关联。
        self._write_entities(resolved_id, todo, title)
        return resolved_id, created

    def _write_item(self, it, prod_event=None):
        """写一条原始条目。返回 (source_id, raw_id)；失败返回 (None, None)。

        ID 一律取 store 的返回值：桥接层不自己生成 raw_id，因为「桥接层算一套、
        store 算另一套」正是证据挂空的历史原因。
        """
        st = self.stats
        store = self._store
        url = it.get("link") or it.get("url") or ""
        pub = it.get("published") or it.get("pubDate") or ""
        publisher = it.get("publisher") or it.get("source") or it.get("feed_origin") or ""
        domain = _domain_of(url) or _norm_domain(publisher) or "unknown"
        content_hash = it.get("content_hash") or _content_hash(it)

        st["attempted"] += 1
        source_id = ""
        try:
            # DEF-03（PHASE-13 POSTCHECK）：credibility_tier 以前一律落 UNKNOWN，
            # 因为这里没传。现在按发布方登记表给权威度（算了就要存）。
            try:
                import source_graph as _sg
                _tier = _sg.tier_of(domain)
                _ident = _sg.identity(domain)
            except Exception:                      # noqa: BLE001
                _tier, _ident = "UNKNOWN", {}
            source_id = store.upsert_source(
                domain, name=publisher, credibility_tier=_tier,
                payload={"origin": (prod_event or {}).get("_origin", "SCAN"),
                         "batch_id": self._batch_id,
                         "publisher": _ident.get("publisher", ""),
                         "org": _ident.get("org", ""),
                         "identity_status": _ident.get("verification_status", ""),
                         "identity_basis": _ident.get("verification_basis", ""),
                         "registry_version": _ident.get("registry_version", "")})
        except Exception as e:                     # noqa: BLE001
            self._record_fail("SOURCE_WRITE", f"{type(e).__name__}: {e}", url[:80])
            return None, None

        try:
            existed = self._raw_exists(source_id, content_hash, url)
            raw_id = store.upsert_raw_item(
                source_id, url=url, canonical_url=_canonical_url(url),
                title=it.get("title") or "",
                published_at=pub, content_hash=content_hash,
                kind=it.get("kind", "news"),
                extraction_status=it.get("extraction_status", ""),
                payload={"batch_id": self._batch_id, "origin": "SCAN",
                         "feed_origin": it.get("feed_origin", "")},
            )
            # 幂等命中与新增互斥记账：written 只算真新增，于是
            # attempted = written + deduped + failed 恒成立，
            # 「把 attempted 记成 written」的口径错误不可能出现。
            if existed:
                st["deduped"] += 1
            else:
                st["written"] += 1
        except Exception as e:                     # noqa: BLE001
            self._record_fail("ITEM_WRITE", f"{type(e).__name__}: {e}", url[:80])
            return source_id, None

        entry = {"source_id": source_id, "raw_id": raw_id, "url": url,
                 "canonical_url": _canonical_url(url), "content_hash": content_hash,
                 "domain": domain, "publisher": publisher,
                 # P1：把源站发布时间随索引一起带下去。证据行的时间要靠它，
                 # 而 `_lookup_item` 只返回索引里的 entry —— 这里不带，
                 # 后面就只能拿采集时间顶上，等于修复失效。
                 "published_at": pub}
        self._index_item(entry)
        return source_id, raw_id

    # ---------------- 真实 ID 索引 ----------------
    def _index_item(self, entry):
        self._item_index[_item_key(entry.get("url"), entry.get("content_hash"))] = entry
        if entry.get("canonical_url"):
            self._item_index.setdefault(
                _item_key(entry["canonical_url"], entry.get("content_hash")), entry)
        ch = entry.get("content_hash") or ""
        if ch:
            # 同内容不同媒体 → 不同 raw_id。按哈希索引只用于「同源判定」，
            # 命中后仍按 source_id 复核，绝不跨媒体折叠。
            self._hash_index.setdefault(ch, []).append(entry)

    def _raw_exists(self, source_id, content_hash, url):
        """判断「这条原始记录是否已经在库里」。

        只用于去重计数（written vs deduped），不参与任何业务判定。
        口径与 raw_items 的唯一索引一致：(source_id, content_hash)。
        """
        if not content_hash:
            return False
        try:
            rows = self._store.find_raw_by_canonical(_canonical_url(url)) if url else []
        except Exception:                          # noqa: BLE001
            return False
        for r in rows or []:
            if r.get("source_id") == source_id and r.get("content_hash") == content_hash:
                return True
        return False

    def _lookup_item(self, rec):
        """按 URL / content_hash 找回真实的 (source_id, raw_id)。

        顺序：本轮索引 → 库内 canonical_url 回查 → 现场补写一条 RawItem。
        补写而不是现编 ID，是 A1 的核心：Evidence 只能挂在真实存在的行上。
        """
        url = rec.get("url") or rec.get("link") or ""
        ch = rec.get("content_hash") or _content_hash(rec)
        key = _item_key(url, ch)
        if key in self._item_index:
            return self._item_index[key]

        canon = _canonical_url(url)
        if canon:
            hit = self._item_index.get(_item_key(canon, ch))
            if hit:
                return hit
            try:
                rows = self._store.find_raw_by_canonical(canon)
            except Exception:                      # noqa: BLE001
                rows = []
            for r in rows or []:
                if ch and r.get("content_hash") and r.get("content_hash") != ch:
                    continue
                entry = {"source_id": r.get("source_id", ""), "raw_id": r.get("raw_id", ""),
                         "url": r.get("url") or url, "canonical_url": canon,
                         "content_hash": r.get("content_hash") or ch,
                         "domain": _domain_of(url),
                         "published_at": r.get("published_at") or "",
                         "publisher": rec.get("publisher") or rec.get("source") or ""}
                self._index_item(entry)
                return entry

        # 库内没有 → 现在补写（这条记录确实存在，只是本轮先写了 Claim）
        sid, rid = self._write_item(rec)
        if rid:
            return self._item_index.get(_item_key(url, ch)) or {
                "source_id": sid, "raw_id": rid, "url": url, "canonical_url": canon,
                "content_hash": ch, "domain": _domain_of(url)}
        return None

    # ==================== 2. 事件 ID 对齐（T-P0-05） ====================
    def _resolve_event_id(self, *, event_id, title, url, fingerprint):
        """确定库里该用哪个 event_id，以及是否新建。

        保守复用规则（PHASE-03 准备报告 R3）：只有「指纹一致」才允许复用，
        且只复用生产侧已有的 event_id；否则一律新建。宁可重复，不可错并。

        返回 (resolved_id, created)。
        """
        # 无生产 ID 时（理论上 record_scan 前一定有），退化为指纹或标题生成。
        if not event_id:
            if not (fingerprint or title or url):
                return "", True
            return _stable_id("evt", fingerprint or title or url), True

        # 有指纹 → 查库里是否已有同指纹事件；有则复用其 ID。
        if fingerprint and self.healthy:
            try:
                existing = self._store.find_event_by_fingerprint(fingerprint)
                if existing:
                    return existing, False
            except Exception:                      # noqa: BLE001
                # 查重失败 → 退回「按生产 ID 新建」，并标记 DUPLICATE_RISK。
                self._record_error(
                    "DUPLICATE_RISK", "指纹查重失败，按生产 ID 新建", event_id)
        return event_id, True

    # ==================== 3. Claim / Evidence（T-P0-01） ====================
    def record_claims(self, event_id, claims, records, observed_at=""):
        """写一个事件的 Claim 与逐条 Evidence。只写不改判。

        event_id: 生产 event_id **或** 库内 resolved id。若传的是生产 ID，
                  本层会用 record_scan 建立映射换成最终 ID（A3）。
        claims:   [{title|claim_text, desc?, publisher?, domain?, claim_type?}]
                  或 claims.build() 的产物。
        records:  原始报道列表，用于逐条挂 evidence。
        """
        st = self.stats
        if not self._guard():
            return st
        if not self.healthy:
            self._record_skip("OPEN_FAILED", self._open_error or "store 未打开")
            return st
        if not _env_flag("FIO_INTEL_CLAIMS_ENABLED"):
            self._record_skip("CLAIMS_DISABLED", "FIO_INTEL_CLAIMS_ENABLED 未开")
            return st

        # A3：生产 ID → 最终 ID。映射不存在时原样使用（便于单测直接调用），
        # 但会记一条 EVENT_UNMAPPED 供对账时追查。
        final_id = self._event_id_map.get(event_id or "", event_id or "")
        if final_id and final_id != event_id:
            st["resolved_event_id"] = final_id
        if final_id and not self._event_exists(final_id):
            st["orphan_claims"] += 1
            self._record_error(
                "EVENT_UNMAPPED",
                "库内无此事件行，Claim 只能按 event_id 悬挂（对账会报出）",
                final_id)

        try:
            self._write_claims(final_id, claims, records, observed_at)
        except Exception as e:                     # noqa: BLE001
            self._record_skip("CLAIMS_INTERNAL", f"{type(e).__name__}: {e}")
        return st

    def _event_exists(self, event_id):
        try:
            return bool(self._store.get_event(event_id))
        except Exception:                          # noqa: BLE001
            return False

    def _write_claims(self, event_id, claims, records, observed_at=""):
        st = self.stats
        store = self._store
        now = observed_at or self._now_iso()
        claim_ids = []

        for c in claims or []:
            if self._budget_left() <= 0:
                st["limited"] += 1
                break
            built, explicit = self._build_claim(c)
            if built is None:
                st["claim_skipped"] += 1
                self._record_skip("CLAIM_TEXT_MISSING",
                                  "没有可靠主张文本，不伪造正式 Claim",
                                  str(c)[:80])
                continue
            claim_key = built.get("claim_key") or ""
            if not claim_key:
                st["claim_skipped"] += 1
                self._record_skip("CLAIM_KEY_MISSING", "claim_key 为空", str(c)[:80])
                continue

            st["attempted"] += 1
            try:
                cid = store.upsert_claim(
                    claim_key=claim_key,
                    claim_text=built.get("claim_text") or "",
                    claim_type=built.get("write_type") or CLAIM_TYPE_DEFAULT,
                    predicate=built.get("predicate", ""),
                    event_id=event_id,
                    subject_key=built.get("subject_key", ""),
                )
                st["written"] += 1
                claim_ids.append(cid)
            except Exception as e:                 # noqa: BLE001
                self._record_fail("CLAIM_BUILD_FAILED",
                                  f"{type(e).__name__}: {e}", claim_key[:80])
                continue

            self._write_evidence(cid, built, records, now)

        # Claim ↔ Event 关联表：只有事件行真实存在时才建链，避免制造悬挂关联。
        # 一次关联调用算一次写入尝试：真正插入了行记 written，全被幂等忽略记 deduped
        # ——否则 attempted 会凭空多出一次，written+deduped+failed 对不上。
        if claim_ids and event_id and self._event_exists(event_id):
            st["attempted"] += 1
            try:
                inserted = self._store.link_event_claims(event_id, claim_ids) or 0
                if inserted:
                    st["written"] += 1
                else:
                    st["deduped"] += 1
            except Exception as e:                 # noqa: BLE001
                self._record_fail("EVENT_CLAIM_LINK",
                                  f"{type(e).__name__}: {e}", event_id)

        # FIO-PHASE-04 A 线：从 Claim 推导有向关系（关系必须有证据引用）。
        self._write_relationships(claim_ids)
        # PHASE-13 LINE B：把「同一篇稿被几家转」写成 clusters 行。
        # 输入是**刚写进去的 evidence 行**，不是内存里的 records——
        # 这样聚簇结论与库里的证据永远对得上，不会出现「cluster 说有 3 家、
        # evidence 只有 2 条」这种对不上账的情况。
        self._write_clusters(claim_ids)
        # PHASE-14 LINE A：事实粒度。必须**在**聚簇之后：先按"同一篇稿"分组，
        # 再按"同一件事"分组，两个维度分开记，谁也不覆盖谁。
        self._write_fact_groups(claim_ids)
        # PHASE-13 LINE D：判事件主体（主角 / 参与者 / 仅被提及）。
        self._declare_event_subject(event_id, claim_ids)
        # PHASE-14 LINE E：把 claim 层的独立性折算到事件层（DEF-08）。
        # 必须最后做：它要读刚写完的 evidence.payload.fact_id 与 clusters。
        self._write_event_support(event_id)
        # FIO-PHASE-04 B 线：基于**刚写入的真实行**触发 Signal。
        self._write_signals(event_id, claim_ids)
        return claim_ids

    def _build_claim(self, c):
        """把各种入参归一成 claims.build() 的结构，并标注抽取状态。

        返回 (built, explicit)。built 为 None 表示「没有可靠主张文本」。
        explicit=True 表示调用方给了明确主张文本（而非仅标题）。
        """
        import claims as claims_mod
        if isinstance(c, dict) and c.get("claim_key"):
            built = dict(c)
            built.setdefault("claim_text", "")
            built.setdefault("claim_type", claims_mod.claim_type(
                built.get("claim_text", "")))
            built["write_type"] = c.get("claim_type") or built["claim_type"]
            return built, True

        if isinstance(c, str):
            text, desc, publisher, domain = c, "", "", ""
            explicit = False
        elif isinstance(c, dict):
            explicit = bool((c.get("claim_text") or "").strip())
            text = (c.get("claim_text") or c.get("text") or c.get("title") or "").strip()
            desc = c.get("desc") or ""
            publisher = c.get("publisher", "")
            domain = c.get("domain", "")
        else:
            return None, False

        if not text:
            return None, False

        built = claims_mod.build(text, desc=desc, publisher=publisher, domain=domain)
        # A2：只有调用方明确给出「这是抽取出来的主张」时才按说法性质分类；
        # 否则一律 CLAIM_CANDIDATE —— 标题不是既成事实。
        if explicit:
            built["write_type"] = built.get("claim_type") or "UNVERIFIED_CLAIM"
        else:
            built["write_type"] = "CLAIM_CANDIDATE"
        return built, explicit

    def _write_evidence(self, claim_id, built, records, now):
        """逐条挂证据。FIO-PHASE-08 P8-01 起分两遍：先判依据，再按独立性落库。

        为什么必须两遍：独立来源是**集合属性**，不是单条属性。
        一条报道是不是独立佐证，取决于它和同批其他报道的关系
        （同一篇通稿被转载 → 只算 1 组）。逐条写的时候拿不到这个信息，
        所以旧实现只能拿域名当组名 —— 于是转载被算成多个来源、
        同媒体噪声被算成证据。这里先收齐本批「有依据」的条目，
        再一次性送进 `evidence.independent_sources` 的同一套规则里。

        准入条件没有放宽也没有收紧：`_evidence_basis` 仍是唯一的门槛函数。
        本补丁只改「写进去之后算作什么」，不改「能不能写进去」。
        """
        st = self.stats
        store = self._store

        # ---- 第一遍：判定依据（不写库、不占写入预算）----
        judged = []
        for rec in records or []:
            url = rec.get("url") or rec.get("link") or ""
            if not url:
                continue
            verdict = _evidence_basis(built, rec)
            if verdict is None:
                # 与这条主张无关的报道，不挂证据（A2：不把整篇报道无条件关联）
                st["evidence_skipped"] += 1
                self._record_skip("EVIDENCE_NO_BASIS",
                                  "报道与本主张无关联依据", url[:80])
                continue
            entry = self._lookup_item(rec)
            if not entry or not entry.get("raw_id"):
                st["evidence_skipped"] += 1
                self._record_skip("EVIDENCE_NO_RAW",
                                  "找不到对应 RawItem，不现编 raw_id", url[:80])
                continue
            judged.append((rec, verdict[0], verdict[1], entry))

        if not judged:
            return

        # ---- 独立性分组：只在「有依据」的集合内算 ----
        indep = _independence_map([rec for rec, _b, _s, _e in judged])
        claim_dom = _norm_domain(built.get("domain") or "")

        # ---- 第二遍：写库 ----
        for rec, basis, stance, entry in judged:
            if self._budget_left() <= 0:
                st["limited"] += 1
                return
            url = rec.get("url") or rec.get("link") or ""
            same_publisher = bool(claim_dom) and claim_dom == _domain_of(url)
            tier = _evidence_tier(basis, same_publisher)
            key, trusted, group_doms = indep.get(
                _evidence_canonical(url), ("", False, frozenset()))
            # 只有 CONTENT（异发布方 + 文本有关联）且落在可信来源组里，才算独立佐证。
            # SELF 是主张自己的原发媒体，CONTEXT 只是同一家媒体的另一篇稿子：
            # 两者都必须落库（不能靠删除掩盖问题），但都不许冒充独立来源。
            # 第三个条件最容易被忽略：**转载簇里含原发媒体时不算独立** ——
            # Mirror 一字不差转载 BBC，两条在同一组里，这组是「原发」，不是旁证。
            independent = bool(tier == TIER_CONTENT and trusted
                               and not (claim_dom and claim_dom in group_doms))

            # ---- P1：这条证据到底记哪个时间 ----
            # 旧实现一律写 `now`（采集轮次时间），于是「媒体什么时候发」被
            # 「我们什么时候看到」替代。这里改为优先源站发布时间。
            at, time_basis, pub_raw, pub_missing, pub_utc = _evidence_time(
                entry, rec, now)
            if time_basis == TIME_BASIS_PUBLISHED:
                st["evidence_time_published"] += 1
            else:
                st["evidence_time_fallback"] += 1

            st["attempted"] += 1
            try:
                store.add_evidence(
                    claim_id,
                    stance=stance,
                    source_id=entry["source_id"],
                    raw_id=entry["raw_id"],
                    # independence_group 保持「域名」不变：editorial_queue / entities
                    # 的置信度、conflicts 的 independence_groups 都在读这个字段，
                    # 换语义等于静默改掉三处下游口径。真正的组名另存在 payload 里
                    # （independence_key），由 claim_independence() 统一折算。
                    independence_group=entry.get("domain") or "unknown",
                    quote=(rec.get("desc") or rec.get("title") or "")[:200],
                    payload={"batch_id": self._batch_id,
                             "url": url[:300],
                             "basis": basis,
                             "tier": tier,
                             "is_origin_source": tier == TIER_SELF,
                             "independent": independent,
                             "independence_key": key,
                             "claim_key": built.get("claim_key", ""),
                             # ---- 时间语义（P1）----
                             # observed_at 与行内值保持一致（都是源站发布时间），
                             # 采集时间单列为 recorded_at，两者不再混称。
                             "observed_at": at,
                             "recorded_at": now,
                             "published_at": pub_raw,
                             "published_at_iso": at if time_basis == TIME_BASIS_PUBLISHED else "",
                             "published_at_utc": pub_utc,
                             "time_basis": time_basis,
                             "published_missing": pub_missing,
                             # 事件发生时间：本批不推断，明确留空。
                             "event_occurred_at": "",
                             "event_time_basis": EVENT_TIME_UNKNOWN},
                    observed_at=at,
                )
                st["written"] += 1
            except Exception as e:                 # noqa: BLE001
                self._record_fail("EVIDENCE_WRITE", f"{type(e).__name__}: {e}",
                                  url[:80])
                continue

            if tier == TIER_CONTENT:
                st["evidence_tier_content"] += 1
            elif tier == TIER_SELF:
                st["evidence_tier_self"] += 1
            else:
                st["evidence_tier_context"] += 1
                st["evidence_context_only"] += 1
            if independent:
                st["evidence_independent"] += 1
                if key:
                    self._indep_groups.add(key)
            st["evidence_independent_sources"] = len(self._indep_groups)

    # ==================== 3c. Source Cluster（PHASE-13 LINE B） ====================
    def _write_clusters(self, claim_ids):
        """把一条主张下的证据聚成「同一篇稿」的组，写 clusters 行。

        ## 为什么以前 clusters 是 0 行

        `upsert_cluster` 写好了，但桥接层**从来没调用过**——只有
        `tools/phase02/e2e.py` 调它。于是真实重放里 clusters 表永远空，
        事件的 `evidence_status` 永远是 SINGLE_SOURCE，独立性判定
        （tier==CONTENT && trusted && 主张域名 ∉ 组内域名）一次都没执行。
        表结构存在不等于能力存在，这一条是 PHASE-12 报告里点名的坑。

        ## 组是怎么划的

        不在这里发明规则：分组键来自写 evidence 时算好的 `independence_key`
        （由 `evidence.independent_sources` 那套规则产出——通讯社通稿、
        转载相似度 ≥ 阈值、聚合器排除、同发布方合并）。本方法只做两件事：
          1. 把同一 key 的证据归并成一行 cluster；
          2. 按**证据形态**给 cluster_type，而不是按域名个数拍脑袋。
        域名个数只用于区分「单一发布方的多篇稿」与「多发布方的转载簇」。

        ## cluster_type 的取值

          WIRE_REPOST      同一通讯社通稿被多家采用（key 以 wire: 开头）
          REPRINT          多域名 + 相似度过阈值（同一篇稿的转载链）
          SAME_PUBLISHER   单域名多篇（同一家媒体的两篇稿，只算 1 个来源）
          SINGLE_REPORT    单域名单篇
          UNKNOWN_SOURCE   域名无法归类（不可用于交叉印证）
        """
        st = self.stats
        if not claim_ids:
            return
        for cid in claim_ids:
            if self._budget_left() <= 0:
                st["limited"] += 1
                return
            try:
                rows = self._store.evidence_for_claim(cid) or []
            except Exception as e:                 # noqa: BLE001
                self._record_skip("CLUSTER_READ_FAILED",
                                  f"{type(e).__name__}: {e}", cid[:40])
                continue
            if not rows:
                continue
            groups = {}
            for r in rows:
                payload = _payload_dict(r)
                key = (payload.get("independence_key")
                       or f"story:{r.get('independence_group') or 'unknown'}")
                g = groups.setdefault(key, {"domains": set(), "members": [],
                                            "trusted": False, "tier": ""})
                dom = r.get("independence_group") or ""
                if dom:
                    g["domains"].add(dom)
                g["members"].append(r.get("evidence_id") or "")
                if payload.get("independent"):
                    g["trusted"] = True
                g["tier"] = g["tier"] or (payload.get("tier") or "")
            for key, g in groups.items():
                if key.startswith("wire:"):
                    ctype = "WIRE_REPOST"
                elif key == "unknown" or not g["domains"]:
                    ctype = "UNKNOWN_SOURCE"
                elif len(g["domains"]) >= 2:
                    ctype = "REPRINT"
                elif len(g["members"]) > 1:
                    ctype = "SAME_PUBLISHER"
                else:
                    ctype = "SINGLE_REPORT"
                # trusted 说的是「这个组的域名能不能用来交叉印证」，
                # 不是「这条主张已经有独立佐证」。两者不能混：
                # 单篇报道的域名当然可信（trusted=1），但它不是独立佐证
                # （independent=0）。旧写法拿 evidence.payload.independent
                # 当 trusted，结果所有单篇组都变成 trusted=0，
                # 下游按 trusted 过滤时会把正常来源全丢掉。
                #
                # 但通稿组必须排除：`wire:reuters` 是「同一份稿子被 3 家采用」，
                # 3 个域名再正规，也只是 1 个来源，拿它做交叉印证等于自证。
                trusted = (bool(g["domains"])
                           and ctype not in ("UNKNOWN_SOURCE", "WIRE_REPOST"))
                if trusted:
                    try:
                        import evidence as _ev
                        trusted = any(_ev.classify_source(d) != "UNKNOWN"
                                      for d in g["domains"])
                    except Exception:              # noqa: BLE001
                        pass
                try:
                    st["attempted"] += 1
                    self._store.upsert_cluster(
                        cid, independence_group=key, cluster_type=ctype,
                        member_count=len(g["members"]),
                        domains=sorted(g["domains"]), trusted=trusted)
                    st["clusters_written"] = st.get("clusters_written", 0) + 1
                    st["written"] += 1
                    if ctype in ("WIRE_REPOST", "REPRINT", "SAME_PUBLISHER"):
                        st["clusters_folded"] = st.get("clusters_folded", 0) + 1
                except Exception as e:             # noqa: BLE001
                    st["clusters_failed"] = st.get("clusters_failed", 0) + 1
                    self._record_fail("CLUSTER_WRITE", f"{type(e).__name__}: {e}",
                                      key[:60])

    # ==================== 3c-2. 事实粒度（PHASE-14 LINE A） ====================
    def _write_fact_groups(self, claim_ids):
        """把一条 claim 下的证据拆成「同一件事实」的组，并把结论标注到证据行上。

        ## 为什么必须后置

        `claim_key = 主体#谓词` 只能保证"同一个人的同一类事"，不能保证"同一件事"。
        实测三条过并（见 PHASE14_CLAIM_GRAIN_REPAIR_REPORT）：

            mancity#DISCIPLINE      10-13 指控期签约 vs 11-18 赞助商施压（隔 5 周）
            p:michael-carrick#DEPARTURE  再就业 vs 看演出
            p:mauricio-pochettino#DEPARTURE 一月预算 / 训练法 / 五人离队

        事实分组要比较多条证据，所以只能在证据落库之后做；做完写回
        `evidence.payload` 的四个派生键，claim_id / evidence_id 一律不动。

        实现落在 `fact_groups`，本方法只做统计汇总——这样"历史库补算"
        （`tools/phase14/derived_backfill.py`）走的是同一份代码，不会出现
        「线上算一套、补算算另一套」。
        """
        if not claim_ids:
            return
        try:
            import fact_groups
        except Exception as e:                     # noqa: BLE001
            self._record_skip("FACT_GRAIN_IMPORT_FAILED", f"{type(e).__name__}: {e}")
            return
        out = fact_groups.write(self._store, claim_ids, self.stats)
        for item in out:
            if item.get("error"):
                self._record_fail("FACT_ANNOTATE", item["error"],
                                  (item.get("evidence_id") or item.get("claim_id") or "")[:40])

    # ==================== 3c-3. 事件多源支持（PHASE-14 LINE E） ====================
    def _write_event_support(self, event_id):
        """把 claim 层的独立来源折算到事件层，修 DEF-08。

        以前 `events.independent_groups` 恒 0、`evidence_status` 恒 SINGLE_SOURCE，
        因为这两个值只从生产侧入参取，而聚簇结果从来没人回读。
        现在从 evidence → fact → org 算一遍并写回，同时把依据写进 payload
        （`support_orgs` / `support_facts` / `support_basis`），可离线复算。

        只升级不降级：生产侧给了 OFFICIAL_CONFIRMED 就保留——它的官方口径
        本模块看不见，不能因为"我没算出来"就把它降成单源。
        """
        if not event_id:
            return
        st = self.stats
        try:
            import event_support as esup
            got = esup.write(self._store, event_id)
            st["event_support_computed"] = st.get("event_support_computed", 0) + 1
            if got.get("org_count", 0) >= 2:
                st["events_multi_source"] = st.get("events_multi_source", 0) + 1
        except Exception as e:                     # noqa: BLE001
            self._record_fail("EVENT_SUPPORT", f"{type(e).__name__}: {e}",
                              event_id[:40])

    # ==================== 3d. 事件主体（PHASE-13 LINE D） ====================
    def _declare_event_subject(self, event_id, claim_ids):
        """判定这条事件的主角，并把判定依据写下来。

        ## 为什么不直接「挂上去」

        主角如果是**未确认的实体**，挂到 event_entities 等于让候选绕过审批
        （P0 红线）。所以这里分三种结论：
          FORMAL     已确认实体 → 挂 role=SUBJECT，同时写 payload
          CANDIDATE  有明确写法但身份未确认 → **不挂**，只登记判定
          UNKNOWN    连写法都定不下来 → 只登记 UNKNOWN

        这样「24.5% 的事件没有主体」不再是空白，而是一条可审计的判定：
        系统知道主角是谁（或不知道），也知道自己为什么不知道。

        ## 主体怎么定

        取 claim 的 `subject_key`：`p:` 前缀是人物，其余是俱乐部/兜底键。
        它来自 `claims.subject_key()`——标题主语位优先、噪声词过滤。
        这里不另写一套判定，避免「两处规则各说各话」。
        """
        if not claim_ids or not self.healthy:
            return
        try:
            row = self._store.get_event(event_id)
        except Exception:                          # noqa: BLE001
            row = None
        if not row:
            return
        title = row.get("title") or ""

        # ---- PHASE-14 LINE C：先走正文/标题级判定，再退回 claim 主体键 ----
        # 为什么不是"改 claim 的 subject_key"：claim 键是**去重身份**，
        # 改它等于改 claim_id，历史 Evidence / Event / Relationship 全部悬空。
        # 事件主体是**这个事件的判定**，两者可以分开，也必须分开。
        try:
            import event_subject as esub
            det = esub.determine(title)
        except Exception as e:                     # noqa: BLE001
            det = {}
            self._record_error("EVENT_SUBJECT_DETERMINE",
                               f"{type(e).__name__}: {e}", title[:60])
        if det.get("subject_surface"):
            surface = det["subject_surface"]
            eid, status = self._resolve_named_surface(surface)
            if status == "FORMAL" and eid:
                try:
                    self._store.link_event_entity(event_id, eid, role="SUBJECT")
                except Exception as e:             # noqa: BLE001
                    self._record_error("SUBJECT_LINK_FAILED",
                                       f"{type(e).__name__}: {e}", surface[:60])
                    status = "CANDIDATE"
                    eid = ""
            # 其余角色只登记到 payload：未确认的写法不能进 event_entities
            # （候选绕过审批的 P0 红线）。已是正式实体的俱乐部/组织才挂链。
            role_map = []
            for item in det.get("roles") or []:
                role_map.append({"surface": item.get("surface"),
                                 "type": item.get("type"),
                                 "role": item.get("role")})
                if item.get("role") in ("CLUB", "ORGANIZATION")                         and item.get("surface") != surface:
                    oid, ost = self._resolve_named_surface(item["surface"])
                    if ost == "FORMAL" and oid:
                        try:
                            self._store.link_event_entity(
                                event_id, oid, role=item["role"])
                        except Exception:          # noqa: BLE001
                            pass
            self._store.annotate_event(
                event_id,
                subject_surface=surface,
                subject_status=status,
                subject_entity_id=eid or "",
                subject_role=("SUBJECT" if status == "FORMAL" else ""),
                subject_basis=f"EVENT_SUBJECT:{det.get('basis') or ''}"[:120],
                subject_detector="event_subject.py/p14",
                subject_confidence=det.get("confidence") or "",
                role_map=role_map[:12],
            )
            st1 = self.stats
            st1["subjects_declared"] = st1.get("subjects_declared", 0) + 1
            if status == "FORMAL":
                st1["subjects_formal"] = st1.get("subjects_formal", 0) + 1
            elif status == "CANDIDATE":
                st1["subjects_candidate"] = st1.get("subjects_candidate", 0) + 1
            else:
                st1["subjects_unknown"] = st1.get("subjects_unknown", 0) + 1
            return

        best = None
        for cid in claim_ids:
            try:
                claim = self._store.get_claim(cid)
            except Exception:                      # noqa: BLE001
                claim = None
            if not claim:
                continue
            sk = (claim.get("subject_key") or "").strip()
            if not sk:
                continue
            # 人物键比兜底键可信；同一事件里优先用 p: 前缀的那条
            rank = 2 if sk.startswith("p:") else (1 if sk.startswith("t:") else 0)
            if best is None or rank > best[0]:
                best = (rank, sk, claim.get("claim_id") or "")
        if not best:
            self._store.annotate_event(
                event_id, subject_status="UNKNOWN", subject_role="",
                subject_basis="NO_CLAIM_SUBJECT")
            return

        rank, sk, _cid = best
        if sk.startswith("t:"):
            # 兜底键**默认**不算主体，但「兜底键恰好是一个真实体名」的情况
            # 不能一律判死：`t:premier-league`、`t:champions-league` 指的是
            # 赛事本身，标题就是在讲这个赛事（规则解释类稿件）。
            # 这里只在别名表**精确命中**时升级为 FORMAL —— 不做模糊匹配，
            # 因为兜底键的语义是「我不确定」，宁可判 UNKNOWN 也不能瞎挂。
            surface, entity_id, status = self._resolve_fallback_key(sk, title)
            if status == "FORMAL" and entity_id:
                try:
                    self._store.link_event_entity(event_id, entity_id,
                                                  role="SUBJECT")
                except Exception as e:             # noqa: BLE001
                    self._record_error("SUBJECT_LINK_FAILED",
                                       f"{type(e).__name__}: {e}", sk[:60])
                    status = "UNKNOWN"
                    entity_id = ""
            self._store.annotate_event(
                event_id,
                subject_surface=surface if status == "FORMAL" else "",
                subject_status=status,
                subject_entity_id=entity_id or "",
                subject_role="SUBJECT" if status == "FORMAL" else "",
                subject_basis=(f"FALLBACK_KEY_ENTITY:{sk[:40]}"
                               if status == "FORMAL"
                               else f"FALLBACK_KEY:{sk[:40]}"),
            )
            st0 = self.stats
            st0["subjects_declared"] = st0.get("subjects_declared", 0) + 1
            if status == "FORMAL":
                st0["subjects_formal"] = st0.get("subjects_formal", 0) + 1
            else:
                st0["subjects_unknown"] = st0.get("subjects_unknown", 0) + 1
            return

        surface, entity_id, status = self._resolve_subject_surface(sk, title)
        if status == "FORMAL" and entity_id:
            try:
                self._store.link_event_entity(event_id, entity_id, role="SUBJECT")
            except Exception as e:                 # noqa: BLE001
                self._record_error("SUBJECT_LINK_FAILED",
                                   f"{type(e).__name__}: {e}", sk[:60])
                status = "CANDIDATE"
        self._store.annotate_event(
            event_id,
            subject_surface=surface,
            subject_status=status,
            subject_entity_id=entity_id or "",
            subject_role="SUBJECT",
            subject_basis=f"CLAIM_SUBJECT_KEY:{sk[:60]}",
            subject_key_rank=rank,
        )
        st = self.stats
        st["subjects_declared"] = st.get("subjects_declared", 0) + 1
        if status == "FORMAL":
            st["subjects_formal"] = st.get("subjects_formal", 0) + 1
        elif status == "CANDIDATE":
            st["subjects_candidate"] = st.get("subjects_candidate", 0) + 1
        else:
            st["subjects_unknown"] = st.get("subjects_unknown", 0) + 1

    def _resolve_named_surface(self, surface):
        """可读写法 → (entity_id, FORMAL/CANDIDATE/UNKNOWN)。

        与 `_resolve_subject_surface` 的区别：入参已经是"人写的名字"，
        不再需要从 club 短键反查。判定口径保持一致：候选只登记、不挂载。

        实现在 `entity_resolve`：离线评测要算"正式 Entity 挂载率"，
        必须能脱离采集流程调用同一份口径，不能两份逻辑各说各话。
        """
        import entity_resolve
        return entity_resolve.resolve_named_surface(self._store, surface)

    def _resolve_fallback_key(self, subject_key, title):
        """兜底键 `t:<slug>` 只在别名表精确命中时才算主体。

        `t:` 的语义是「抽取器拿不到确定的写法」，所以默认 UNKNOWN 是对的。
        但 `t:premier-league` / `t:champions-league` 这类键本身就是赛事名，
        别名表里也确有其名 —— 这时判 UNKNOWN 是**过度保守**，会让
        「规则解释类」稿件的赛事主体永远补不上。

        只认 `ALIAS_EXACT`（或置信度 ≥0.9 且给了 canonical）：
        `t:sport-news` / `t:transfer-window` / `t:netflix-fox` 这些
        页面构件键在别名表里查不到，仍然落回 UNKNOWN。
        """
        try:
            import entities as ent_mod
        except Exception:                          # noqa: BLE001
            return "", "", "UNKNOWN"
        surface = ""
        try:
            for hit in ent_mod.detect(title or ""):
                if (hit.get("canonical")
                        and _key_norm(hit["canonical"]) == subject_key[2:]):
                    surface = hit["canonical"]
                    break
        except Exception:                          # noqa: BLE001
            pass
        readable = surface or subject_key[2:].replace("-", " ")
        try:
            res = ent_mod.EntityRegistry(self._store).resolve(readable) or {}
        except Exception:                          # noqa: BLE001
            return "", "", "UNKNOWN"
        eid = res.get("entity_id") or ""
        method = res.get("method") or ""
        conf = float(res.get("confidence") or 0.0)
        if not eid or not (method == "ALIAS_EXACT" or conf >= 0.9):
            return "", "", "UNKNOWN"
        try:
            if self._store._entity_type_of(eid).startswith("CANDIDATE_"):
                return "", "", "UNKNOWN"
        except Exception:                          # noqa: BLE001
            pass
        return (res.get("canonical") or readable), eid, "FORMAL"

    def _resolve_subject_surface(self, subject_key, title):
        """把 subject_key 还原成「可读写法 + 实体」，并给出确认状态。"""
        try:
            import entities as ent_mod
        except Exception as e:                     # noqa: BLE001
            return "", "", "UNKNOWN"
        surface = ""
        club_eid = ""
        if subject_key.startswith("p:"):
            surface = subject_key[2:].replace("-", " ").title()
        else:
            # 俱乐部键回解两条路，顺序不能反：
            #   1. 键本身就是「规范名去符号」形（detect 路径产出，如
            #      `westbromwichalbion`）→ 用 normalize(canonical) 对齐即可；
            #   2. 键是 `event_aggregate._CLUB_PATTERNS` 里的短键（`mancity`
            #      / `manutd` / `palace`）→ **必须用产出这个键的同一条正则**
            #      去匹配实体名与别名。字符串相等在这里永远对不上
            #      （"manchestercity" ≠ "mancity"），第一版就是只做了相等，
            #      于是曼城/曼联这类短键一律解析失败，主体状态被记成
            #      UNKNOWN、写法被记成生键 `mancity`。
            try:
                for hit in ent_mod.detect(title or ""):
                    if (hit.get("canonical")
                            and _key_norm(hit["canonical"]) == subject_key):
                        surface = hit["canonical"]
                        break
            except Exception:                      # noqa: BLE001
                pass
            if not surface:
                club_eid = self._club_key_entity(subject_key)
                if club_eid:
                    try:
                        surface = self._store.get_entity(club_eid)["canonical_name"]
                    except Exception:              # noqa: BLE001
                        surface = ""
            if not surface:
                surface = subject_key
        try:
            reg = ent_mod.EntityRegistry(self._store)
            res = reg.resolve(surface) or {}
        except Exception:                          # noqa: BLE001
            res = {}
        eid = res.get("entity_id") or club_eid or ""
        if eid:
            try:
                etype = self._store._entity_type_of(eid)
            except Exception:                      # noqa: BLE001
                etype = ""
            if etype.startswith("CANDIDATE_"):
                return surface, eid, "CANDIDATE"
            if etype:
                return surface, eid, "FORMAL"
        # 解析不到正式实体：如果这个写法已经在候选台账里，状态记 CANDIDATE
        try:
            ledger = ent_mod.CandidateLedger(self._store)
            want = ent_mod.normalize(surface)
            tokens = {t for t in want.split() if len(t) >= 4} if " " in want else set()
            for cand in ledger.list_candidates(limit=500):
                got = ent_mod.normalize(cand.get("surface") or "")
                # 完全同名，或候选是这段写法的一部分（"mauricio" ⊂
                # "mauriciopochettino"）。后者只用于判定状态，不用于挂载，
                # 所以放宽到「子串」不会把错的人挂到事件上。
                if got and (got == want or got in want or
                            (tokens and got in tokens)):
                    return surface, cand.get("candidate_id") or "", "CANDIDATE"
        except Exception:                          # noqa: BLE001
            pass
        return surface, "", "UNKNOWN"

    def _club_key_entity(self, key):
        """把 `event_aggregate` 的俱乐部短键（`mancity` / `manutd`）反查成实体。

        ## 为什么要反查，而不是拼字符串

        这些键是 `_CLUB_PATTERNS` 里的人写死的短名，和实体规范名之间没有
        可推导的关系（`mancity` ↔ `Manchester City` 靠的是那条正则，
        不是任何 normalize 规则）。所以这里**复用产生键的同一条正则**去
        匹配实体的规范名与别名——词典只有一份，改别名表就等于改这里，
        不会出现「别名表认人、反查不认」的两套口径。

        结果按 store 实例缓存：一条事件一次调用，55 篇重放就是 55 次全表
        扫描，没必要。
        """
        cache = getattr(self, "_club_key_cache", None)
        if cache is None:
            cache = self._club_key_cache = {}
        if key in cache:
            return cache[key]
        cache[key] = ""                            # 先占位，防异常时反复重算
        try:
            import event_aggregate as ea
            import entities as ent_mod
        except Exception:                          # noqa: BLE001
            return ""
        rx = None
        for pat, k in getattr(ea, "_CLUB_PATTERNS", ()):  # noqa: SLF001
            if k == key:
                try:
                    rx = re.compile(r"\b" + pat + r"\b", re.I)
                except Exception:                  # noqa: BLE001
                    rx = None
                break
        try:
            clubs = self._store.entities("CLUB") or []
        except Exception:                          # noqa: BLE001
            return ""
        for e in clubs:
            names = [e.get("canonical_name") or ""]
            try:
                names += [str(x) for x in (json.loads(e.get("aliases") or "[]"))]
            except (TypeError, ValueError):
                pass
            if rx is not None:
                if any(rx.search(n or "") for n in names):
                    cache[key] = e["entity_id"]
                    return cache[key]
            else:
                if any(_key_norm(n or "") == key for n in names):
                    cache[key] = e["entity_id"]
                    return cache[key]
        return ""

    # ==================== 3b. Entity / Relationship（FIO-PHASE-04 A 线） ====================
    def _write_entities(self, event_id, items, title=""):
        """把本轮事件与报道里检出的实体挂到 event_entities 上。

        三条边界（都来自 PHASE-04 A 线要求）：
          1. 只在 `FIO_INTEL_ENTITIES_ENABLED` 打开时执行，且该开关以总开关为前置；
          2. 解析不出唯一实体时**不挂、不猜、不合并**，只计 `entities_unresolved`
             并把写法留在 registry.candidate_report() 里（跨进程持久化需 BLK-4）；
          3. 单条失败只记账不抛，不影响事件、Claim 与投递。
        """
        st = self.stats
        if not entities_enabled():
            return
        try:
            import entities as ent_mod
        except Exception as e:                     # noqa: BLE001
            self._record_skip("ENTITIES_IMPORT_FAILED", f"{type(e).__name__}: {e}")
            return
        try:
            reg = ent_mod.EntityRegistry(self._store)
            # P0：候选是否落库。**默认关**，与本仓其他 intel 子能力同形
            # （FIO_INTEL_* 一律显式开启）：候选行会进 entities 表，
            # 默认写等于让所有既有库在一夜之间多出一批半成品实体。
            # 开启方式：FIO_INTEL_CANDIDATES_ENABLED=1。
            persist_cands = str(
                os.environ.get("FIO_INTEL_CANDIDATES_ENABLED", "0")
            ).strip().lower() in ("1", "true", "yes", "on")
            pairs = [(title, "")]
            for it in (items or []):
                pairs.append((it.get("title") or "",
                              it.get("link") or it.get("url") or ""))
            seen = set()
            for text, url in pairs:
                if not text:
                    continue
                if self._budget_left() <= 0:
                    st["limited"] += 1
                    break
                try:
                    links = reg.link_text(
                        text, event_id=event_id,
                        persist_candidates=persist_cands,
                        source_refs=[{"event_id": event_id, "url": url,
                                      "surface_batch": self._batch_id}])
                except Exception as e:             # noqa: BLE001
                    st["entity_link_failed"] += 1
                    self._record_error("ENTITY_LINK_FAILED",
                                       f"{type(e).__name__}: {e}", text[:80])
                    continue
                for ln in links:
                    if not ln.get("entity_id"):
                        st["entities_unresolved"] += 1
                        continue
                    key = (ln["entity_id"], (ln.get("type") or "").lower())
                    if key in seen:
                        continue
                    seen.add(key)
                    st["entities_attempted"] += 1
                    flag = ln.get("linked_to_event")
                    if flag is True:
                        st["entities_linked"] += 1
                    elif flag is False:
                        st["entities_deduped"] += 1
                    else:
                        # None = 写库抛错。不能算幂等命中，否则失败会被记成成功。
                        st["entity_link_failed"] += 1
            # 候选实体：本批只保证「不静默丢弃」，不保证跨进程可查（BLK-4）。
            # 走 `_record_error` 而不是直接 append：它现在有单类配额，
            # 这类候选曾经把 200 条总容量吃满，把关系跳过的原因全挤掉了。
            st["candidates_proposed"] += len(reg.candidates)
            for cand in reg.candidate_report()[:50]:
                self._record_error(
                    "ENTITY_CANDIDATE",
                    f"{cand.get('method')} 未解析：{cand.get('surface')}",
                    ",".join(cand.get("candidates") or [])[:80])
        except Exception as e:                     # noqa: BLE001 —— 整段兜底
            st["entity_link_failed"] += 1
            self._record_error("ENTITIES_INTERNAL", f"{type(e).__name__}: {e}")

    def _write_relationships(self, claim_ids):
        """从 Claim 推导有向实体关系（主体/客体/谓词/证据引用）。

        关系必须有 evidence_refs —— 这条校验在 `upsert_relationship` 里，
        调用方绕不过去（`StoreConflict`）。所以「无证据的关系」进不了库。
        推导不出来的（谓词未映射 / 端点解析不到）计入 relationships_skipped，
        不伪造关系、不猜端点。
        """
        st = self.stats
        if not entities_enabled() or not claim_ids:
            return
        try:
            import entities as ent_mod
        except Exception as e:                     # noqa: BLE001
            self._record_skip("ENTITIES_IMPORT_FAILED", f"{type(e).__name__}: {e}")
            return
        try:
            rows = []
            for cid in claim_ids:
                try:
                    row = self._store.get_claim(cid)
                except Exception:                  # noqa: BLE001
                    row = None
                if row:
                    rows.append(row)
            if not rows:
                return
            st["relationships_attempted"] += len(rows)
            out, skipped = ent_mod.derive_relationships(self._store, rows)
            st["relationships_written"] += len(out)
            st["relationships_skipped"] += sum(int(v) for v in skipped.values())
            for reason, n in skipped.items():
                # 走 `_record_error` 而不是直接 append：这类跳过原因正是
                # P8-NEW-05 里被 ENTITY_CANDIDATE 挤掉的那批，现在每类有独立配额。
                self._record_error("RELATIONSHIP_SKIPPED", f"{reason} x{n}")
        except Exception as e:                     # noqa: BLE001
            st["relationships_failed"] += 1
            self._record_error("RELATIONSHIP_INTERNAL", f"{type(e).__name__}: {e}")

    def _write_signals(self, event_id, claim_ids):
        """基于**刚写入的真实库行**触发 Signal（FIO-PHASE-04 B 线）。

        输入对象全部是库内行，不是 fixture 硬编码：
          EVENT_CREATED / EVENT_UPDATED ← events 行（before 来自写入前快照）
          CLAIM_CREATED                 ← claims 行
          EVIDENCE_UPDATED              ← evidence 行
        **显式不构造** PREDICTION_DUE / OUTCOME_RECORDED：Prediction 的产品定义
        未决策（BLK-2），接进来就是假装可用。这两类在接入层关闭，
        引擎内部行为不动（动它会让 PHASE-02 的预测信号测试变成假绿）。
        """
        st = self.stats
        if not signals_enabled():
            return
        try:
            import signals as sig_mod
        except Exception as e:                     # noqa: BLE001
            self._record_skip("SIGNALS_IMPORT_FAILED", f"{type(e).__name__}: {e}")
            return
        try:
            engine = sig_mod.SignalEngine(self._store)
            domain_events = []
            before = self._before_events.get(event_id)
            if before:
                domain_events.append(sig_mod.DomainEvent(
                    "EVENT_UPDATED", event_id, {"before": before}))
            else:
                domain_events.append(sig_mod.DomainEvent("EVENT_CREATED", event_id))
            for cid in claim_ids or []:
                domain_events.append(sig_mod.DomainEvent("CLAIM_CREATED", cid))
            for cid in claim_ids or []:
                try:
                    has_ev = bool(self._store.evidence_for_claim(cid))
                except Exception:                  # noqa: BLE001
                    has_ev = False
                if has_ev:
                    domain_events.append(sig_mod.DomainEvent("EVIDENCE_UPDATED", cid))
            # 显式关闭：绝不在这里构造 PREDICTION_DUE / OUTCOME_RECORDED。
            allowed = [e for e in domain_events
                       if e.trigger not in sig_mod.PREDICTION_TRIGGERS]
            st["signals_disabled"] += len(domain_events) - len(allowed)

            engine.emit_all(allowed)
            ctl = engine.stats
            st["signals_attempted"] += ctl.get("attempted", 0)
            st["signals_created"] += ctl.get("created", 0)
            st["signals_deduped"] += ctl.get("deduplicated", 0)
            st["signals_limited"] += ctl.get("limited", 0)
            st["signals_cooled"] += ctl.get("cooled", 0)
            st["signals_failed"] += ctl.get("failed", 0)
            for err in engine.errors[:_MAX_ERRORS]:
                if len(st["errors"]) < _MAX_ERRORS:
                    st["errors"].append({"kind": "SIGNAL_FAILED",
                                         "detail": err.get("error", ""),
                                         "item": err.get("subject", "")})
        except Exception as e:                     # noqa: BLE001
            st["signals_failed"] += 1
            self._record_error("SIGNALS_INTERNAL", f"{type(e).__name__}: {e}")

    # ==================== 4. IntakeTrace 落库（T-P0-04） ====================
    def record_stage_runs(self, trace_rows, run_id="", observed_at=""):
        """把采集 trace 落进 stage_runs 表，支持按 reason_code 事后查询。

        trace_rows: intake_trace.IntakeTrace.rows 的结构化字典列表。
        每条 trace 单独写一行 stage_runs，rejected 字段承载逐条原因，
        linked_ids 承载 item_id / url / source / 业务观测时间。
        """
        st = self.stats
        if not self._guard():
            return st
        if not self.healthy:
            self._record_skip("OPEN_FAILED", self._open_error or "store 未打开")
            return st
        if not _env_flag("FIO_INTEL_TRACE_ENABLED"):
            self._record_skip("TRACE_DISABLED", "FIO_INTEL_TRACE_ENABLED 未开")
            return st

        try:
            self._write_trace(trace_rows, run_id, observed_at)
        except Exception as e:                     # noqa: BLE001
            self._record_skip("TRACE_INTERNAL", f"{type(e).__name__}: {e}")
        return st

    def _write_trace(self, trace_rows, run_id, observed_at=""):
        st = self.stats
        store = self._store
        now = observed_at or self._now_iso()
        # 轮次键优先级：显式 run_id > 本轮观测时间 > Bridge 的 round_key > 批次号。
        # 观测时间排在 round_key 之前，是因为「这一行 trace 属于哪一轮」由采集时刻
        # 决定；若调用方给的 observed_at 与 Bridge 构造时的 round_key 不同，
        # 以 observed_at 为准（否则两轮会被写进同一个主键）。
        round_token = run_id or observed_at or self.round_key or self._batch_id

        for i, r in enumerate(trace_rows or []):
            if self._budget_left() <= 0:
                st["limited"] += 1
                break
            # B1：run_id 必须带轮次 —— 否则「同一条目同一阶段」在第二轮撞同一个
            # 主键，UPSERT 会静默覆盖上一轮的历史（且 created_at 不变）。
            # 同一轮内的多条 trace 仍各自独立（item_id + stage + 序号）。
            row_run_id = _stable_id(
                "run", round_token, r.get("item_id", ""), r.get("stage", ""), str(i))
            st["attempted"] += 1
            try:
                store.record_stage(
                    stage=r.get("stage", ""),
                    round_no=0,
                    inputs=1,
                    outputs=1,
                    succeeded=1 if r.get("category") in ("BUSINESS_ACCEPT", "OBSERVED_ONLY") else 0,
                    failed=0,
                    skipped=0,
                    rejected={
                        "item_id": r.get("item_id", ""),
                        "decision": r.get("decision", ""),
                        "reason_code": r.get("reason_code", ""),
                        "category": r.get("category", ""),
                    },
                    linked_ids={
                        "title": (r.get("title") or "")[:90],
                        "url": r.get("url") or "",
                        # 业务观测时间（相对于 created_at = 数据库写入时间）
                        "observed_at": r.get("observed_at") or now,
                        "batch_id": self._batch_id,
                        "round_key": round_token,
                    },
                    run_id=row_run_id,
                )
                st["written"] += 1
            except Exception as e:                 # noqa: BLE001
                self._record_fail("TRACE_WRITE", f"{type(e).__name__}: {e}",
                                  r.get("item_id", ""))

    @property
    def _batch_id(self):
        if not self._bid:
            self._bid = new_batch_id(self.round_key)
        return self._bid

    @staticmethod
    def _now_iso():
        import datetime
        return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ==================== 工具函数 ====================
def _stable_id(prefix, *parts):
    raw = "\x1f".join("" if p is None else str(p) for p in parts)
    return f"{prefix}_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"


def _domain_of(url):
    from urllib.parse import urlparse
    try:
        return _norm_domain(urlparse(url).netloc or "")
    except Exception:                              # noqa: BLE001
        return ""


def _norm_domain(host):
    host = (host or "").strip().lower()
    for prefix in ("www.", "m.", "amp."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    return host


def _canonical_url(url):
    """规范化 URL：去掉协议、跟踪参数与尾部斜杠。

    只用于「同一条原始记录」的回查（判断是否已存在），不用于跨媒体折叠——
    域名在键里，所以不同媒体的同一篇通稿仍然是两行。
    """
    from urllib.parse import urlparse, parse_qsl, urlencode
    url = (url or "").strip()
    if not url:
        return ""
    try:
        p = urlparse(url)
    except Exception:                              # noqa: BLE001
        return url.lower()
    drop = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
            "ref", "ref_src", "cmpid", "ocid", "at_medium", "at_campaign", "fbclid"}
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if k.lower() not in drop]
    path = p.path.rstrip("/")
    host = _norm_domain(p.netloc)
    return f"{host}{path}" + (f"?{urlencode(sorted(query))}" if query else "")


def _content_hash(item):
    """条目内容哈希：优先正文，退回摘要/标题，保证同源同内容幂等。"""
    text = (item.get("desc") or item.get("content") or item.get("title") or "").strip()
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _item_key(url, content_hash):
    u = (url or "").strip().lower()
    return u if u else "h:" + (content_hash or "")


def _norm(text):
    import re
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (text or "").lower())


def _is_negated(text):
    """复用 claims 的否定判定（谓词级否定，不做情感分析）。"""
    try:
        import claims as claims_mod
        return bool(claims_mod.is_negated(text or ""))
    except Exception:                              # noqa: BLE001
        return False


def _subject_present(subject_key, norm_text):
    """主体键是否出现在这条报道里。用于判断证据与主张的关联依据。"""
    if not subject_key or not norm_text:
        return False
    if subject_key.startswith("p:"):
        parts = [p for p in subject_key[2:].split("-") if p]
        return bool(parts) and all(p in norm_text for p in parts[-2:])
    if subject_key.startswith("t:"):
        first = subject_key[2:].split("-")[0]
        return bool(first) and first in norm_text
    return _norm(subject_key) in norm_text


# ==================== FIO-PHASE-12 P1：时间语义契约 ====================
# 四个时间不是一回事，混用会让时间轴静默塌陷：
#   source_published_at  源站自己写的发布时间（这篇报道什么时候发出来）
#   observed_at          本系统什么时候采集 / 观察到这条内容
#   event_occurred_at    事情实际发生的时间（绝大多数报道根本不写）
#   valid_from/valid_to  关系的有效区间，本应由**事件时间**界定
#
# 修复前的实际行为：evidence.observed_at 一律写成采集轮次时间。
# 于是「我们什么时候看到」冒充了「媒体什么时候发布」，再被
# entities._earliest_observed 当成关系起点 —— 真实回放里 2024 年的任命
# 与 2026 年的离任在同一秒入库，两条关系的有效区间都塌成同一时刻。
# 更糟的是它看上去「有值」：比 NULL 更容易骗过验收。
TIME_BASIS_PUBLISHED = "SOURCE_PUBLICATION_TIME"
TIME_BASIS_OBSERVED = "OBSERVED_FALLBACK"
TIME_BASIS_UNKNOWN = "UNKNOWN"

# 关系时间的证据等级（P1 契约的一部分，供 entities / 报告共用）
EVENT_TIME_VERIFIED = "VERIFIED_EVENT_TIME"
EVENT_TIME_PUBLICATION_ONLY = "SOURCE_PUBLICATION_TIME_ONLY"
EVENT_TIME_APPROX = "APPROXIMATE_EVENT_TIME"
EVENT_TIME_UNKNOWN = "UNKNOWN"


def parse_time_string(raw):
    """把来源给的时间字符串解析成带时区 datetime；解析不出返回 None。

    真实 RSS 里同时存在两种写法，只认一种就会把一半来源判成「没有发布时间」：
      RFC822   `Mon, 03 Jun 2024 14:18:27 GMT`
      ISO8601  `2024-06-03T14:18:27Z` / `+0000` / `+00:00`
    判成缺失的后果不是「留空」，而是退回采集时间——那不是修好了，
    只是把同一个错误换了个位置，且更难发现。
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None

    # 1) RFC822 / RFC2822。email 模块能处理 GMT/EST 这类时区缩写。
    #    注意它会把纯数字串也「解析成功」，所以只接受带月份的写法。
    if re.search(r"[A-Za-z]{3}", s):
        try:
            from email.utils import parsedate_to_datetime
            got = parsedate_to_datetime(s)
            if got is not None:
                return got if got.tzinfo else got.replace(tzinfo=datetime.timezone.utc)
        except (TypeError, ValueError, IndexError, OverflowError):
            pass

    # 2) ISO8601：Z → +00:00；`+0000` / `-0500` 补冒号后交给 fromisoformat
    t = s.replace("Z", "+00:00").replace("z", "+00:00")
    m = re.match(r"^(.*[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)([+-]\d{2})(\d{2})$", t)
    if m:
        t = f"{m.group(1)}{m.group(2)}:{m.group(3)}"
    try:
        got = datetime.datetime.fromisoformat(t)
        return got if got.tzinfo else got.replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        pass

    # 3) 常见的无时区写法。按 UTC 解释并在标签上体现（不假装知道真实时区）。
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(s, fmt).replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            continue
    return None


def iso_with_offset(dt):
    """保留来源时区偏移的 ISO 表示（不折算成 UTC）。

    为什么不统一折 UTC：折了就把「源站说的是东京时间还是伦敦时间」这个
    信息永久丢掉，而夏令时边界的两条报道正是靠它才能区分先后。
    """
    return dt.isoformat() if dt is not None else ""


def iso_utc(dt):
    """折算到 UTC 的 ISO 表示。仅用于跨来源比较/排序，不用于落库。"""
    if dt is None:
        return ""
    return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _evidence_time(entry, rec, recorded_at):
    """决定一条证据行写什么时间。返回 5 元组。

    返回：(写库值, 语义标签, 原始字符串, 是否缺发布时间, UTC 规范值)

    规则：
      · 有源站发布时间 → 用它，保留原时区偏移，标签 SOURCE_PUBLICATION_TIME；
      · 没有 → 退回采集时间，但**必须**打上 OBSERVED_FALLBACK 并置
        published_missing=True。兜底不可怕，冒充才可怕。
    `event_occurred_at` 在这里恒为 UNKNOWN：报道正文里没有结构化的事件日期，
    从「今天发的稿」推断「事情今天发生」就是伪造，第二时间轴留待专项。
    """
    pub_raw = ""
    for src in (entry or {}, rec or {}):
        for key in ("published_at", "published", "pubDate", "published_raw"):
            val = (src or {}).get(key)
            if val:
                pub_raw = str(val).strip()
                break
        if pub_raw:
            break

    dt = parse_time_string(pub_raw)
    if dt is not None:
        return (iso_with_offset(dt), TIME_BASIS_PUBLISHED, pub_raw, False, iso_utc(dt))

    fallback = recorded_at or ""
    return (fallback,
            TIME_BASIS_OBSERVED if fallback else TIME_BASIS_UNKNOWN,
            pub_raw, True, "")


def _evidence_basis(built, rec):
    """这条报道能不能给这条主张作证？返回 (basis, stance) 或 None。

    判定顺序（由强到弱，只取第一条命中的）：
      ORIGIN_TEXT  报道文本包含主张全文 —— 最强关联
      SUBJECT_MATCH 报道提到同一主体（同极性 → NEUTRAL，异极性 → CONTRADICTS）
      SAME_DOMAIN  与本主张同源媒体

    为什么 CONTRADICTS 要「同主体 + 极性相反」两个条件：新闻里的否定词
    （deny / reject / not）常挂在别人的话上，只凭否定词判反驳会凭空造出
    冲突证据。宁可记 NEUTRAL，也不能伪造 SUPPORTS / CONTRADICTS。

    极性的**读取范围**必须与 `claims.is_negated` 完全相同（都只读标题）：
    两侧读不同长度的文本，会让同一句话一边算否定、一边算肯定。
    """
    url = rec.get("url") or rec.get("link") or ""
    dom = _domain_of(url)
    title = rec.get("title") or ""
    text = f"{title} {rec.get('desc') or ''}"
    norm_text = _norm(text)
    claim_text = built.get("claim_text") or ""
    norm_claim = _norm(claim_text)
    # 极性只看**标题**，与 `claims.build` 的口径一致（P8-NEW-06）。
    # 过去这里读 title+desc，而 claims.build 读 title：只要摘要里出现一个
    # "not" / "no" / "dismissed"，同一条原发稿就被判成「极性相反」，
    # 于是「报道自己反驳自己」，30 条 claim 里有 3 条被错标 REFUTED。
    # 两条规则必须同源，否则同一句话在两侧得到相反结论 —— 这不是阈值问题。
    neg_rec = _is_negated(title)
    neg_claim = bool(built.get("negated"))
    opposite = neg_rec != neg_claim

    if norm_claim and len(norm_claim) >= 8 and norm_claim in norm_text:
        return ("ORIGIN_TEXT", "CONTRADICTS" if opposite else "SUPPORTS")

    subject = built.get("subject_key") or ""
    if _subject_present(subject, norm_text):
        return ("SUBJECT_OPPOSITE_POLARITY" if opposite else "SUBJECT_MATCH",
                "CONTRADICTS" if opposite else "NEUTRAL")

    claim_dom = _norm_domain(built.get("domain") or "")
    if claim_dom and dom and claim_dom == dom:
        return ("SAME_DOMAIN", "NEUTRAL")
    return None


# ==================== FIO-PHASE-08 P8-01：证据分级与独立性 ====================
# 三个等级，语义上互斥且穷尽：
#   SELF     主张自己的原发媒体写的那篇 —— 它是**来源**，不是旁证。
#            把它算成「1 个独立来源」等于让主张自证。
#   CONTENT  另一家媒体的文本确实谈到这条主张 —— 唯一可以进入独立性计算的等级。
#   CONTEXT  只是同一家媒体的另一篇稿子，文本与本主张无关 —— 保留为上下文，
#            永远不计入独立来源数。
TIER_SELF = "SELF"
TIER_CONTENT = "CONTENT"
TIER_CONTEXT = "CONTEXT"

#: 可以进入独立性计算、且与主张同发布方时降级为 SELF 的依据类型。
_TEXT_BASES = ("ORIGIN_TEXT", "SUBJECT_MATCH", "SUBJECT_OPPOSITE_POLARITY")


def _evidence_tier(basis, same_publisher):
    """依据类型 + 是否同发布方 → 证据等级。纯函数，便于逐格验证。

    顺序不可调换：SAME_DOMAIN 的定义就是「文本没对上、只有域名对上」，
    所以它一定是 CONTEXT，与 same_publisher 无关（实际上它必然同域）。
    """
    if basis == "SAME_DOMAIN":
        return TIER_CONTEXT
    if basis in _TEXT_BASES and same_publisher:
        return TIER_SELF
    return TIER_CONTENT


def _evidence_canonical(url):
    """与 evidence.build_records 用同一套 URL 规范化，保证分组键能对上。"""
    try:
        import evidence as ev_mod
        return ev_mod.canonical_url(url or "")
    except Exception:                              # noqa: BLE001
        return ""


def _independence_map(records):
    """把一批报道聚成独立来源组，返回 {canonical_url: (组名, 是否可信)}。

    **规则不在这里发明**：通讯社折叠、转载相似度、聚合器排除、
    「同一发布方多篇稿只算 1 组」全部来自 `evidence.independent_sources`。
    本函数只是把那套规则的**逐条归属**取出来 —— 那个函数的返回值只有
    组摘要（key/domains/trusted），没有「哪条记录属于哪组」，
    而写 evidence 行时恰恰需要这个归属。

    为避免两套规则漂移，测试里有一条对拍：给定同一批记录，
    本函数产出的**组数**与 trusted 分布必须与 `independent_sources()` 逐个相等；
    组名不同是刻意的 —— 权威规则用 `story:<完整URL>`，写进库里给编辑看的
    组名换成 `story:<域名>` 更好读，但**分组本身必须一致**。

    已知继承的局限（不是本补丁引入的）：权威规则的「同一发布方合并」只合并
    **单域名组**，所以「BBC+Mirror 转载簇」不会吸收第三篇同属 BBC 的稿子。
    这会让组数偏多（更保守的方向：把 1 个来源算成 2 个的可能性，
    低于把 2 个来源算成 1 个的风险），改动它属于改权威规则，本批不动。
    """
    try:
        import evidence as ev_mod
    except Exception:                              # noqa: BLE001
        return {}

    raw = []
    for rec in records or []:
        url = rec.get("url") or rec.get("link") or ""
        if not url:
            continue
        raw.append({"url": url,
                    "title": rec.get("title") or "",
                    "publisher": rec.get("publisher") or "",
                    "desc": rec.get("desc") or "",
                    "feed_origin": rec.get("feed_origin") or rec.get("source") or ""})
    try:
        built = ev_mod.build_records(raw)
    except Exception:                              # noqa: BLE001
        return {}

    buckets, unknown = [], None
    for r in built:
        if r.get("source_class") == "AGGREGATOR":
            # 聚合器不是来源，只是入口：不给它分组，也就不可能被算作独立佐证。
            continue
        try:
            wire = ev_mod._wire_service(r)
        except Exception:                          # noqa: BLE001
            wire = ""
        target = None
        if wire:
            for b in buckets:
                if b["key"] == f"wire:{wire}":
                    target = b
                    break
        if target is None:
            for b in buckets:
                try:
                    if ev_mod._report_similarity(b["sample"], r) >= ev_mod.REPRINT_THRESHOLD:
                        target = b
                        break
                except Exception:                  # noqa: BLE001
                    continue
        if target is None and r.get("source_class") == "UNKNOWN":
            if unknown is None:
                unknown = {"key": "unknown", "domains": set(), "sample": r,
                           "trusted": False, "members": []}
                buckets.append(unknown)
            target = unknown
        if target is None:
            key = (f"wire:{wire}" if wire
                   else f"story:{r.get('canonical') or r.get('domain')}")
            target = {"key": key, "domains": set(), "sample": r,
                      "trusted": True, "members": []}
            buckets.append(target)
        target["domains"].add(r.get("domain") or "")
        if r.get("canonical"):
            target["members"].append(r["canonical"])

    # 同一发布方的多篇稿子合并（与 independent_sources 的 R4 完全一致）
    merged, by_domain = [], {}
    for b in buckets:
        doms = {d for d in b["domains"] if d}
        if len(doms) == 1:
            dom = next(iter(doms))
            if dom in by_domain:
                tgt = by_domain[dom]
                tgt["domains"] |= b["domains"]
                tgt["trusted"] = tgt["trusted"] or b["trusted"]
                tgt["members"] += b["members"]
                continue
            by_domain[dom] = b
        merged.append(b)

    out = {}
    for b in merged:
        doms = sorted(d for d in b["domains"] if d)
        if b["key"] == "unknown" or not doms:
            label = "unknown"
        elif b["key"].startswith("wire:"):
            label = b["key"]
        else:
            label = "story:" + "+".join(doms)
        trusted = b["trusted"]
        if b["key"] != "unknown":
            for d in doms:
                try:
                    if ev_mod.classify_source(d) != "UNKNOWN":
                        trusted = True
                        break
                except Exception:                  # noqa: BLE001
                    continue
        for c in b["members"]:
            out[c] = (label, bool(trusted), frozenset(doms))
    return out


def claim_independence(store, claim_id):
    """读侧：一条主张的证据按语义分级后的四个数。

    返回 {total, self, content, context, independent, independent_sources,
          context_domains}。口径与 `_write_evidence` 写入时一致：
      · independent_sources 只数 CONTENT 且 independent=True 的组，跨组去重；
      · context 是「同发布方、文本无关」的条数，不进独立来源数；
      · self 是主张原发媒体的条数，同样不进独立来源数。

    为什么单独提供读侧函数：历史行（P8-01 之前写的）没有 tier 字段，
    只能从 payload.basis + independence_group 反推，且无法区分 SELF 与 CONTENT
    （旧行没记 claim 的域名），这类行一律按「不可证明为独立」处理并计入
    ``legacy``，不猜。
    """
    import json as _json
    rows = store.evidence_for_claim(claim_id) if hasattr(store, "evidence_for_claim") else []
    total = len(rows)
    tiers = {TIER_SELF: 0, TIER_CONTENT: 0, TIER_CONTEXT: 0}
    legacy = 0
    keys, context_doms = set(), set()
    independent = 0
    for row in rows:
        payload = row.get("payload")
        if isinstance(payload, str):
            try:
                payload = _json.loads(payload or "{}")
            except Exception:                      # noqa: BLE001
                payload = {}
        payload = payload or {}
        tier = payload.get("tier")
        if tier not in tiers:
            # 旧行：只能按 basis 粗分；SAME_DOMAIN 一定是 CONTEXT，其余无法证伪
            legacy += 1
            tier = TIER_CONTEXT if payload.get("basis") == "SAME_DOMAIN" else TIER_CONTENT
        tiers[tier] += 1
        if tier == TIER_CONTEXT:
            context_doms.add(row.get("independence_group") or "unknown")
        if tier == TIER_CONTENT and payload.get("independent") is True:
            independent += 1
            key = payload.get("independence_key") or ""
            if key:
                keys.add(key)
    return {"total": total,
            "self": tiers[TIER_SELF],
            "content": tiers[TIER_CONTENT],
            "context": tiers[TIER_CONTEXT],
            "independent": independent,
            "independent_sources": len(keys),
            "context_domains": sorted(context_doms),
            "legacy": legacy}


# ==================== 便捷入口 ====================
def record_scan(prod_event, items, observed_at=""):
    """模块级快捷入口：一轮写入事件+条目。失败不抛，返回 stats。"""
    b = Bridge(round_key=observed_at)
    b.open()
    try:
        return b.record_scan(prod_event, items, observed_at)
    finally:
        b.close()


def record_trace(trace_rows, run_id="", observed_at=""):
    """模块级快捷入口：一轮写入 trace。失败不抛，返回 stats。"""
    b = Bridge(round_key=observed_at)
    b.open()
    try:
        return b.record_stage_runs(trace_rows, run_id, observed_at)
    finally:
        b.close()
