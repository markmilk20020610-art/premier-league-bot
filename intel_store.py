"""私有情报库（FIO-PHASE-02 A 线）：Source / RawItem / Claim / Evidence /
Cluster / Entity / Relationship / Event / Signal / Prediction / Outcome / Draft
的统一持久化层。

## 为什么另起一个库，而不是写进 state.json

`review_store.py` 已经确立过同一条边界，本模块只是把它延伸到情报对象上：

    state.json       —— 公开，被 git 跟踪，每轮提交。只放投递状态机与 opaque 句柄。
    私有 SQLite      —— 新闻原文、证据引文、草稿正文、审核意见。

把 Claim 正文写进 state.json 不只是「不合适」，而是**直接公开发布未经核实的
独家内容**，同时也过不了 `state_store.save_state_atomic` 的隐私守卫。
所以 A 线不复用 state.json 的键，而是复用它的**写入纪律**：原子提交、回读校验、
失败抛异常。

## 三条设计约束

1. **ID 稳定**：`<prefix>_<sha256(自然键)[:12]>`。不用时间戳（重跑会变），
   不用自增（换机器会变）。同一条新闻处理两次，得到同一个 raw_id。
2. **幂等**：所有写入走 `INSERT ... ON CONFLICT DO UPDATE`，冲突键是业务自然键
   （raw = source+content_hash，evidence = claim+raw，signal = idempotency_key）。
   重复执行不产生重复行，也不覆盖 `first_seen_at`。
3. **不丢历史**：Evidence 永不删除；草稿每次修改追加 `draft_revisions` 一行；
   预测只追加 Outcome，不覆盖快照。

## 为什么 evidence 不设「删除」

冲突的价值在于「两种说法同时存在」。一旦允许删除不利证据，`CONFLICTING`
状态就可以被「删到只剩支持方」洗成 `SUPPORTED`，而外部看不出任何异常。
表上没有 DELETE 接口，是刻意的。
"""

import contextlib
import datetime
import json
import os
import pathlib
import sqlite3

SCHEMA_VERSION = 2

# 证据状态：与「事件重要性」「来源可信度」严格正交（§A3）。
SUPPORTS = "SUPPORTS"
CONTRADICTS = "CONTRADICTS"
NEUTRAL = "NEUTRAL"
UNVERIFIED = "UNVERIFIED"
STANCES = (SUPPORTS, CONTRADICTS, NEUTRAL, UNVERIFIED)

# Claim 级汇总状态（由证据行推导，不手工写）
CLAIM_UNVERIFIED = "UNVERIFIED"
CLAIM_SUPPORTED = "SUPPORTED"
CLAIM_REFUTED = "REFUTED"
CLAIM_CONFLICTING = "CONFLICTING"

# 草稿生命周期（§F1）。命名先与 `review_store` 的 pending/decided 区分开：
# 那边是「投递审核」，这边是「内容审核」，两套状态机不能共用一个词表。
DRAFT_STATES = ("DRAFT", "PENDING_REVIEW", "APPROVED", "REJECTED",
                "REVISION_REQUIRED", "PUBLISHED", "WITHDRAWN")
_DRAFT_TRANSITIONS = {
    "DRAFT": {"PENDING_REVIEW", "WITHDRAWN"},
    "PENDING_REVIEW": {"APPROVED", "REJECTED", "REVISION_REQUIRED", "WITHDRAWN"},
    "REVISION_REQUIRED": {"PENDING_REVIEW", "WITHDRAWN"},
    "APPROVED": {"PUBLISHED", "WITHDRAWN", "REVISION_REQUIRED"},
    "REJECTED": {"WITHDRAWN"},
    "PUBLISHED": {"WITHDRAWN"},
    "WITHDRAWN": set(),
}


class StoreError(RuntimeError):
    """库层错误。调用方必须显式处理，不允许静默退回「空库」。"""


class StoreConflict(StoreError):
    """状态迁移非法 / 自然键冲突。"""


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _json(obj):
    return json.dumps(obj if obj is not None else {}, ensure_ascii=False,
                      sort_keys=True)


def _loads(value, default):
    """把库里存的 JSON 文本还原成对象。

    这些列（`related_events` / `evidence_refs` / `snapshot` / `payload`）
    在 DDL 里是 TEXT，但**语义上是列表或字典**。若原样返回字符串，
    调用方 `x in row["evidence_refs"]` 会变成子串匹配——永远为真，
    测试与校验全部形同虚设。写入侧 `_json` 已经统一序列化，读取侧就在
    这里统一还原，一处收口。
    """
    if value is None or value == "":
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        got = json.loads(value)
    except (TypeError, ValueError):
        return default
    return got


def _dedupe_rel_refs(refs):
    """同批次去重（P7-01）。

    为什么单独一个函数：`_merge_rel_refs` 只认 dict（{claim_id, evidence_ids,
    raw_ids}），而关系的 evidence_refs 在历史调用里有两种形态 —— 结构化 dict
    与裸字符串（evidence_id 列表）。首插分支过去直接 `list(evidence_refs)`，
    于是 `upsert_relationship(refs=[e1, e1])` 会把 e1 存两遍；等第二次写入才
    走合并逻辑，看起来「跨批次已去重」，实际同一批里一直是重复的。

    这里按形态分流：全 dict → 交给并集合并；否则按值去重且保持原顺序。
    """
    items = [r for r in (refs or []) if r]
    if not items:
        return []
    if all(isinstance(r, dict) for r in items):
        return _merge_rel_refs([], items)
    seen, out = set(), []
    for r in items:
        key = r if isinstance(r, str) else repr(r)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def _merge_rel_refs(old, new):
    """合并两组关系证据引用：同 claim 取并集，不同 claim 保留。

    P13-07：除 `evidence_ids` / `raw_ids` 之外，ref 上的**说明性字段**
    （目前是 `time_basis`）必须原样带过去。旧实现把每个 ref 重建为
    `{claim_id, evidence_ids, raw_ids}` 三键，于是 `derive_relationships`
    写进来的 `time_basis` 在落库那一刻被静默丢掉——关系行上
    `valid_from` 有值、时间依据却是 `UNKNOWN`，事后无法回答
    「这个起点是源站发布时间还是采集时间」。这不是格式问题：
    P1 修复的全部价值就是让人能分清这两者，丢了标签等于白修。

    冲突处理：同一 claim 的两条 ref 时间依据不一致时，非 `UNKNOWN` 优先。
    """
    order, bucket = [], {}
    for group in (old or [], new or []):
        for ref in group:
            if not isinstance(ref, dict):
                continue
            cid = ref.get("claim_id") or ""
            if cid not in bucket:
                bucket[cid] = {"claim_id": cid, "evidence_ids": [], "raw_ids": []}
                order.append(cid)
            for key in ("evidence_ids", "raw_ids"):
                for v in (ref.get(key) or []):
                    if v not in bucket[cid][key]:
                        bucket[cid][key].append(v)
            for key, val in ref.items():
                if key in ("claim_id", "evidence_ids", "raw_ids") or not val:
                    continue
                prev = bucket[cid].get(key)
                if prev is None or (str(prev).upper() == "UNKNOWN"
                                    and str(val).upper() != "UNKNOWN"):
                    bucket[cid][key] = val
    return [bucket[c] for c in order]


def _decode_signal(row):
    row["related_events"] = _loads(row.get("related_events"), [])
    row["evidence_refs"] = _loads(row.get("evidence_refs"), [])
    return row


def _decode_prediction(row):
    row["snapshot"] = _loads(row.get("snapshot"), {})
    row["assumptions"] = _loads(row.get("assumptions"), [])
    return row


def _decode_event(row):
    for key in ("evidence_refs", "domains", "members"):
        row[key] = _loads(row.get(key), [])
    row["payload"] = _loads(row.get("payload"), {})
    return row


def _decode_draft(row):
    for key in ("evidence_refs", "claim_refs"):
        row[key] = _loads(row.get(key), [])
    return row


def _id(prefix, *parts):
    import hashlib
    raw = "\x1f".join("" if p is None else str(p) for p in parts)
    return f"{prefix}_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"


# 候选实体的类型前缀（FIO-PHASE-12 P0）。
# 写在这里而不是从 entities 导入：store 是底层，不能反向依赖业务模块
# （entities 已经 import intel_store，反向导入会成环）。两处字面量必须
# 一致，由 `RELEASE_NOTES` 之外的测试 `test_candidate_isolation` 守着。
CANDIDATE_PREFIX = "CANDIDATE_"

# 正式实体查询的过滤条件。用 substr 而不是 LIKE：`_` 在 LIKE 里是通配符，
# `LIKE 'CANDIDATE_%'` 会把 `CANDIDATEAPERSON` 也算命中，那种漏法很难发现。
_FORMAL_ONLY = "substr({col}, 1, 10) <> 'CANDIDATE_'"


def is_candidate_type(entity_type):
    return str(entity_type or "").upper().startswith(CANDIDATE_PREFIX)


DDL = """
CREATE TABLE IF NOT EXISTS sources (
    source_id           TEXT PRIMARY KEY,
    domain              TEXT NOT NULL,
    name                TEXT NOT NULL DEFAULT '',
    credibility_tier    TEXT NOT NULL DEFAULT 'UNKNOWN',
    independence_group  TEXT NOT NULL DEFAULT '',
    registered          INTEGER NOT NULL DEFAULT 0,
    payload             TEXT NOT NULL DEFAULT '{}',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_sources_domain ON sources(domain);

CREATE TABLE IF NOT EXISTS raw_items (
    raw_id            TEXT PRIMARY KEY,
    source_id         TEXT NOT NULL,
    url               TEXT NOT NULL DEFAULT '',
    canonical_url     TEXT NOT NULL DEFAULT '',
    title             TEXT NOT NULL DEFAULT '',
    published_at      TEXT NOT NULL DEFAULT '',
    content_hash      TEXT NOT NULL DEFAULT '',
    kind              TEXT NOT NULL DEFAULT 'news',
    extraction_status TEXT NOT NULL DEFAULT '',
    raw_path          TEXT NOT NULL DEFAULT '',
    payload           TEXT NOT NULL DEFAULT '{}',
    first_seen_at     TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_raw_source_hash
    ON raw_items(source_id, content_hash) WHERE content_hash <> '';
CREATE INDEX IF NOT EXISTS ix_raw_canonical ON raw_items(canonical_url);

CREATE TABLE IF NOT EXISTS claims (
    claim_id       TEXT PRIMARY KEY,
    claim_key      TEXT NOT NULL,
    claim_type     TEXT NOT NULL DEFAULT 'UNVERIFIED_CLAIM',
    claim_text     TEXT NOT NULL,
    predicate      TEXT NOT NULL DEFAULT '',
    event_id       TEXT NOT NULL DEFAULT '',
    subject_key    TEXT NOT NULL DEFAULT '',
    claim_status   TEXT NOT NULL DEFAULT 'UNVERIFIED',
    first_seen_at  TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_claims_key ON claims(claim_key);

CREATE TABLE IF NOT EXISTS evidence (
    evidence_id        TEXT PRIMARY KEY,
    claim_id           TEXT NOT NULL,
    raw_id             TEXT NOT NULL DEFAULT '',
    source_id          TEXT NOT NULL DEFAULT '',
    stance             TEXT NOT NULL,
    independence_group TEXT NOT NULL DEFAULT '',
    quote              TEXT NOT NULL DEFAULT '',
    observed_at        TEXT NOT NULL,
    payload            TEXT NOT NULL DEFAULT '{}'
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_evidence_claim_raw ON evidence(claim_id, raw_id);
CREATE INDEX IF NOT EXISTS ix_evidence_claim ON evidence(claim_id);

CREATE TABLE IF NOT EXISTS clusters (
    cluster_id      TEXT PRIMARY KEY,
    claim_id        TEXT NOT NULL,
    independence_group TEXT NOT NULL DEFAULT '',
    cluster_type    TEXT NOT NULL DEFAULT '',
    member_count    INTEGER NOT NULL DEFAULT 0,
    domains         TEXT NOT NULL DEFAULT '[]',
    trusted         INTEGER NOT NULL DEFAULT 0,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entities (
    entity_id        TEXT PRIMARY KEY,
    entity_type      TEXT NOT NULL,
    canonical_name   TEXT NOT NULL,
    aliases          TEXT NOT NULL DEFAULT '[]',
    external_ids     TEXT NOT NULL DEFAULT '{}',
    attributes       TEXT NOT NULL DEFAULT '{}',
    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_entities_type_name
    ON entities(entity_type, canonical_name);

CREATE TABLE IF NOT EXISTS entity_aliases (
    alias_key   TEXT PRIMARY KEY,
    entity_id   TEXT NOT NULL,
    alias       TEXT NOT NULL,
    alias_type  TEXT NOT NULL DEFAULT 'ALIAS',
    confidence  REAL NOT NULL DEFAULT 1.0,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS relationships (
    relationship_id  TEXT PRIMARY KEY,
    subject_id       TEXT NOT NULL,
    predicate        TEXT NOT NULL,
    object_id        TEXT NOT NULL,
    confidence       REAL NOT NULL DEFAULT 0.0,
    valid_from       TEXT NOT NULL DEFAULT '',
    valid_to         TEXT NOT NULL DEFAULT '',
    verification_status TEXT NOT NULL DEFAULT 'REPORTED',
    evidence_refs    TEXT NOT NULL DEFAULT '[]',
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_rel_triple
    ON relationships(subject_id, predicate, object_id, valid_from);

CREATE TABLE IF NOT EXISTS events (
    event_id           TEXT PRIMARY KEY,
    title              TEXT NOT NULL DEFAULT '',
    event_type         TEXT NOT NULL DEFAULT '',
    importance         TEXT NOT NULL DEFAULT '',
    evidence_status    TEXT NOT NULL DEFAULT '',
    independent_groups INTEGER NOT NULL DEFAULT 0,
    evidence_refs      TEXT NOT NULL DEFAULT '[]',
    domains            TEXT NOT NULL DEFAULT '[]',
    first_seen_at      TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    payload            TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS event_claims (
    event_id  TEXT NOT NULL,
    claim_id  TEXT NOT NULL,
    PRIMARY KEY (event_id, claim_id)
);

CREATE TABLE IF NOT EXISTS event_entities (
    event_id   TEXT NOT NULL,
    entity_id  TEXT NOT NULL,
    role       TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (event_id, entity_id, role)
);

CREATE TABLE IF NOT EXISTS conflicts (
    conflict_id        TEXT PRIMARY KEY,
    claim_id           TEXT NOT NULL,
    status             TEXT NOT NULL,
    supporting         TEXT NOT NULL DEFAULT '[]',
    contradicting      TEXT NOT NULL DEFAULT '[]',
    independence_groups TEXT NOT NULL DEFAULT '[]',
    first_detected_at  TEXT NOT NULL,
    last_updated_at    TEXT NOT NULL,
    resolution         TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_conflicts_claim ON conflicts(claim_id);

CREATE TABLE IF NOT EXISTS signals (
    signal_id        TEXT PRIMARY KEY,
    signal_type      TEXT NOT NULL,
    idempotency_key  TEXT NOT NULL,
    trigger_reason   TEXT NOT NULL DEFAULT '',
    related_events   TEXT NOT NULL DEFAULT '[]',
    evidence_refs    TEXT NOT NULL DEFAULT '[]',
    confidence       REAL NOT NULL DEFAULT 0.0,
    status           TEXT NOT NULL DEFAULT 'OPEN',
    created_at       TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_signals_idem ON signals(idempotency_key);

CREATE TABLE IF NOT EXISTS predictions (
    prediction_id       TEXT PRIMARY KEY,
    question            TEXT NOT NULL,
    forecast            TEXT NOT NULL DEFAULT '',
    probability         REAL NOT NULL DEFAULT 0.0,
    snapshot            TEXT NOT NULL DEFAULT '{}',
    snapshot_sha256     TEXT NOT NULL DEFAULT '',
    assumptions         TEXT NOT NULL DEFAULT '[]',
    created_at          TEXT NOT NULL,
    evaluation_deadline TEXT NOT NULL DEFAULT '',
    evaluation_status   TEXT NOT NULL DEFAULT 'OPEN'
);

CREATE TABLE IF NOT EXISTS outcomes (
    outcome_id     TEXT PRIMARY KEY,
    prediction_id  TEXT NOT NULL,
    outcome        TEXT NOT NULL,
    detail         TEXT NOT NULL DEFAULT '',
    recorded_at    TEXT NOT NULL,
    evaluator      TEXT NOT NULL DEFAULT 'program'
);

CREATE TABLE IF NOT EXISTS drafts (
    draft_id         TEXT PRIMARY KEY,
    event_id         TEXT NOT NULL DEFAULT '',
    platform         TEXT NOT NULL,
    title            TEXT NOT NULL DEFAULT '',
    content          TEXT NOT NULL DEFAULT '',
    evidence_refs    TEXT NOT NULL DEFAULT '[]',
    claim_refs       TEXT NOT NULL DEFAULT '[]',
    uncertainty_notes TEXT NOT NULL DEFAULT '',
    review_status    TEXT NOT NULL DEFAULT 'DRAFT',
    revision_number  INTEGER NOT NULL DEFAULT 1,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_drafts_event ON drafts(event_id);
CREATE INDEX IF NOT EXISTS ix_drafts_status ON drafts(review_status);

CREATE TABLE IF NOT EXISTS draft_revisions (
    draft_id        TEXT NOT NULL,
    revision_number INTEGER NOT NULL,
    title           TEXT NOT NULL DEFAULT '',
    content         TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    note            TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (draft_id, revision_number)
);

CREATE TABLE IF NOT EXISTS review_actions (
    action_id   TEXT PRIMARY KEY,
    draft_id    TEXT NOT NULL,
    action      TEXT NOT NULL,
    operator    TEXT NOT NULL DEFAULT '',
    note        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stage_runs (
    run_id      TEXT PRIMARY KEY,
    stage       TEXT NOT NULL,
    round_no    INTEGER NOT NULL DEFAULT 0,
    inputs      INTEGER NOT NULL DEFAULT 0,
    outputs     INTEGER NOT NULL DEFAULT 0,
    succeeded   INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0,
    skipped     INTEGER NOT NULL DEFAULT 0,
    rejected    TEXT NOT NULL DEFAULT '{}',
    linked_ids  TEXT NOT NULL DEFAULT '{}',
    created_at  TEXT NOT NULL
);
"""


class IntelStore:
    """SQLite 私有情报库。

    连接设置的三处非默认值都有原因：
      · `journal_mode=WAL`  —— 读写并发时读不阻塞写，跨进程读测试才能成立；
      · `busy_timeout=5000` —— 两进程同时写入时等 5 秒而不是立刻抛
                               `database is locked`；
      · `foreign_keys=ON`   —— 防「证据挂在一个不存在的 claim 上」这种
                               逻辑上无法发现、但会让统计全部失真的错误。
    """

    def __init__(self, path="intel.db", *, create=True):
        self.path = str(path)
        directory = os.path.dirname(os.path.abspath(self.path))
        if directory:
            pathlib.Path(directory).mkdir(parents=True, exist_ok=True)
        exists = os.path.exists(self.path) and os.path.getsize(self.path) > 0
        if not exists and not create:
            raise StoreError(f"情报库不存在: {self.path}")
        try:
            self._conn = sqlite3.connect(self.path, timeout=5.0,
                                         check_same_thread=False)
        except sqlite3.DatabaseError as e:
            raise StoreError(f"打开情报库失败: {type(e).__name__}: {e}") from e
        self._conn.row_factory = sqlite3.Row
        # PRAGMA 也要包在异常处理里：文件不是 SQLite 时 sqlite3.connect 本身
        # 会成功（懒加载），第一条 PRAGMA 才炸，错误会落在这一行上。
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute("PRAGMA foreign_keys=ON")
        except sqlite3.DatabaseError as e:
            try:
                self._conn.close()
            finally:
                pass
            raise StoreError(
                f"情报库文件损坏或不是 SQLite: {self.path} "
                f"（{type(e).__name__}: {e}）。"
                f"拒绝自动重建——自动重建会把「读不出来」伪装成「本来就是空的」。"
            ) from e
        self._closed = False
        self._migrate()

    # ==================== 生命周期 ====================
    def close(self):
        if not self._closed:
            try:
                self._conn.commit()
            finally:
                self._conn.close()
                self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    @contextlib.contextmanager
    def tx(self):
        """事务。**可嵌套**：内层用 SAVEPOINT，只有最外层才真正落盘/回滚。

        ## 为什么必须改成可嵌套（FIO-PHASE-14 LINE D）

        旧实现是 `yield; commit()` / `except: rollback()`。嵌套调用时，
        内层 `_transition()` 的 upsert_entity 会在内层 `tx()` 退出时**立刻提交**，
        外层再抛错也回滚不掉——于是审批失败会留下：

          · 正式实体已创建（孤儿），候选仍停在 CANDIDATE
          · 别名已折入目标实体，且没有 unlink 接口
          · 审计行未写入，事后无痕

        改成 SAVEPOINT 后，`with store.tx():` 包住"建实体 + 改状态"两件事，
        任何一步抛错都会把整组写入退回，与"审批要么全成要么全不成"的语义一致。

        SQLite 的语义正好合用：最外层 SAVEPOINT 若没有显式事务，会自己开一个；
        RELEASE 最外层 savepoint 即提交。因此不需要动 `isolation_level`，
        也不会和 `sqlite3` 的隐式事务打架（已用真实库验证，见
        tests/phase14/test_approval_transaction.py）。
        """
        depth = getattr(self, "_tx_depth", 0)
        sp = f"fio_sp_{depth}"
        # 最外层取**写锁**（BEGIN IMMEDIATE）：审批是"读状态→判断→写状态"，
        # 若只开 deferred 事务，两个进程会同时读到 CANDIDATE，各自写一条审计，
        # 得到"一个实体两条审计"——PHASE-14 的并发用例实测复现了这个窗口。
        # IMMEDIATE 让第二个审批者阻塞到第一个提交，重读时就能看到 APPROVED
        # 并走幂等分支。
        if depth == 0 and not self._conn.in_transaction:
            self._conn.execute("BEGIN IMMEDIATE")
        self._conn.execute(f"SAVEPOINT {sp}")
        self._tx_depth = depth + 1
        try:
            yield self._conn
        except Exception:
            try:
                self._conn.execute(f"ROLLBACK TO {sp}")
                self._conn.execute(f"RELEASE {sp}")
                if depth == 0:
                    self._conn.rollback()   # 结束最外层的 BEGIN IMMEDIATE
            finally:
                self._tx_depth = depth
            raise
        else:
            self._conn.execute(f"RELEASE {sp}")
            self._tx_depth = depth
            if depth == 0:
                # 显式 BEGIN 开的事务不会因为 RELEASE savepoint 自动结束，
                # 必须 commit 一次，否则连接一直持有写锁（第二个进程开库即锁死）。
                self._conn.commit()

    # ==================== 迁移与自检 ====================
    def _migrate(self):
        try:
            cur = self._conn.execute("PRAGMA user_version")
            version = int(cur.fetchone()[0])
        except sqlite3.DatabaseError as e:
            raise StoreError(
                f"情报库文件损坏或不是 SQLite: {self.path} "
                f"（{type(e).__name__}: {e}）。"
                f"拒绝自动重建——自动重建会把「读不出来」伪装成「本来就是空的」。"
            ) from e

        if version > SCHEMA_VERSION:
            raise StoreError(
                f"情报库版本 {version} 高于本代码支持的 {SCHEMA_VERSION}，"
                f"请升级代码而不是降级数据")

        # 旧库（user_version=0）可能已有表，也可能完全空。DDL 全部 IF NOT EXISTS，
        # 所以「空库建表」与「旧库补表」走同一条路径，天然兼容。
        #
        # 这里**不能**包在 self.tx() 里：`executescript()` 会先隐式 COMMIT，
        # 把外层 savepoint 一起释放掉（PHASE-14 改可嵌套事务时踩到）。
        # 迁移是只跑一次的 DDL，单独提交即可。
        conn = self._conn
        conn.executescript(DDL)
        self._add_missing_columns(conn)
        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        conn.commit()

    # 版本 2 新增的列。`CREATE TABLE IF NOT EXISTS` 对**已存在的表**不会补列，
    # 所以老库必须显式 ALTER，否则「加字段」只在新建库上生效——那种差异
    # 只会在生产老库上炸，本地测试永远复现不了。
    _ADDED_COLUMNS = {
        "events": (("evidence_refs", "TEXT NOT NULL DEFAULT '[]'"),
                   ("domains", "TEXT NOT NULL DEFAULT '[]'")),
    }

    def _add_missing_columns(self, conn):
        for table, cols in self._ADDED_COLUMNS.items():
            have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            if not have:
                continue                    # 表刚由 DDL 建好，列已齐
            for name, decl in cols:
                if name not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")

    def integrity(self):
        rows = [r[0] for r in self._conn.execute("PRAGMA integrity_check")]
        return {"ok": rows == ["ok"], "report": rows}

    def tables(self):
        rows = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        return [r[0] for r in rows]

    # ==================== Source ====================
    def upsert_source(self, domain, name="", credibility_tier="UNKNOWN",
                      independence_group="", registered=False, payload=None):
        sid = _id("src", domain)
        now = _now()
        ig = independence_group or domain
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO sources (source_id, domain, name, credibility_tier,
                       independence_group, registered, payload, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(source_id) DO UPDATE SET
                       name=excluded.name,
                       credibility_tier=excluded.credibility_tier,
                       independence_group=excluded.independence_group,
                       registered=excluded.registered,
                       payload=excluded.payload,
                       updated_at=excluded.updated_at""",
                (sid, domain, name, credibility_tier, ig, int(bool(registered)),
                 _json(payload), now, now))
        return sid

    def get_source(self, source_id):
        row = self._conn.execute("SELECT * FROM sources WHERE source_id=?",
                                 (source_id,)).fetchone()
        return dict(row) if row else None

    # ==================== RawItem ====================
    def upsert_raw_item(self, source_id, *, url="", canonical_url="", title="",
                        published_at="", content_hash="", kind="news",
                        extraction_status="", raw_path="", payload=None,
                        raw_id=None):
        """同来源 + 同内容哈希 = 同一条 RawItem，重复写入只更新元数据。

        为什么键里带 source_id：两个媒体转载同一篇通稿，正文哈希相同，
        但它们**是两条不同的原始记录**（不同 URL、不同发布方）。
        只按 content_hash 去重会把「多家转载」折叠成「一家」，独立性直接失真。
        """
        rid = raw_id or _id("raw", source_id, content_hash or canonical_url or title)
        now = _now()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO raw_items (raw_id, source_id, url, canonical_url, title,
                       published_at, content_hash, kind, extraction_status, raw_path,
                       payload, first_seen_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(raw_id) DO UPDATE SET
                       url=excluded.url,
                       canonical_url=excluded.canonical_url,
                       published_at=CASE WHEN excluded.published_at<>''
                                    THEN excluded.published_at
                                    ELSE raw_items.published_at END,
                       kind=excluded.kind,
                       extraction_status=CASE WHEN excluded.extraction_status<>''
                                         THEN excluded.extraction_status
                                         ELSE raw_items.extraction_status END,
                       raw_path=CASE WHEN excluded.raw_path<>''
                                THEN excluded.raw_path ELSE raw_items.raw_path END,
                       payload=excluded.payload,
                       updated_at=excluded.updated_at""",
                (rid, source_id, url, canonical_url, title, published_at,
                 content_hash, kind, extraction_status, raw_path, _json(payload),
                 now, now))
        return rid

    def get_raw_item(self, raw_id):
        row = self._conn.execute("SELECT * FROM raw_items WHERE raw_id=?",
                                 (raw_id,)).fetchone()
        return dict(row) if row else None

    def find_raw_by_canonical(self, canonical_url):
        rows = self._conn.execute(
            "SELECT * FROM raw_items WHERE canonical_url=?",
            (canonical_url,)).fetchall()
        return [dict(r) for r in rows]

    # ==================== Claim ====================
    def upsert_claim(self, *, claim_key, claim_text, claim_type="UNVERIFIED_CLAIM",
                     predicate="", event_id="", subject_key="",
                     claim_status=CLAIM_UNVERIFIED):
        cid = _id("clm", claim_key)
        now = _now()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO claims (claim_id, claim_key, claim_type, claim_text,
                       predicate, event_id, subject_key, claim_status,
                       first_seen_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(claim_id) DO UPDATE SET
                       claim_text=excluded.claim_text,
                       claim_type=excluded.claim_type,
                       predicate=excluded.predicate,
                       event_id=CASE WHEN excluded.event_id<>''
                                THEN excluded.event_id ELSE claims.event_id END,
                       subject_key=excluded.subject_key,
                       updated_at=excluded.updated_at""",
                (cid, claim_key, claim_type, claim_text, predicate, event_id,
                 subject_key, claim_status, now, now))
        return cid

    def get_claim(self, claim_id):
        row = self._conn.execute("SELECT * FROM claims WHERE claim_id=?",
                                 (claim_id,)).fetchone()
        return dict(row) if row else None

    def get_claim_by_key(self, claim_key):
        row = self._conn.execute("SELECT * FROM claims WHERE claim_key=?",
                                 (claim_key,)).fetchone()
        return dict(row) if row else None

    # ==================== Evidence ====================
    def add_evidence(self, claim_id, *, stance, source_id="", raw_id="",
                     independence_group="", quote="", payload=None,
                     observed_at=None):
        """写一条证据。同一 (claim, raw) 只存一行——但**立场会被更新**。

        重复处理同一条新闻时，立场理论上不变；若变了（例如抽取器升级后
        从 NEUTRAL 判成 CONTRADICTS），以最新判定为准，因为旧判定是错的。
        这不违反「不覆盖历史」：历史指的是**不同的原始记录**，不是同一条
        记录的重复计算。
        """
        if stance not in STANCES:
            raise StoreConflict(f"非法证据立场 {stance!r}，只接受 {STANCES}")
        eid = _id("evd", claim_id, raw_id or quote[:60])
        now = observed_at or _now()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO evidence (evidence_id, claim_id, raw_id, source_id,
                       stance, independence_group, quote, observed_at, payload)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(evidence_id) DO UPDATE SET
                       stance=excluded.stance,
                       source_id=excluded.source_id,
                       independence_group=excluded.independence_group,
                       quote=excluded.quote,
                       payload=excluded.payload""",
                (eid, claim_id, raw_id, source_id, stance, independence_group,
                 quote[:1000], now, _json(payload)))
        self.refresh_claim_status(claim_id)
        return eid

    def evidence_for_claim(self, claim_id):
        rows = self._conn.execute(
            "SELECT * FROM evidence WHERE claim_id=? ORDER BY observed_at, evidence_id",
            (claim_id,)).fetchall()
        return [dict(r) for r in rows]

    def evidence_counts(self, claim_id):
        rows = self._conn.execute(
            "SELECT stance, COUNT(*) c, COUNT(DISTINCT independence_group) g "
            "FROM evidence WHERE claim_id=? GROUP BY stance", (claim_id,)).fetchall()
        return {r["stance"]: {"count": r["c"], "groups": r["g"]} for r in rows}

    # ==================== Claim 状态与冲突 ====================
    def refresh_claim_status(self, claim_id):
        """由证据行推导 claim 状态，并维护 conflicts 表。

        规则（不用多数投票，§A4）：
          · 有 SUPPORTS 也有 CONTRADICTS  → CONFLICTING
          · 只有 SUPPORTS                 → SUPPORTED
          · 只有 CONTRADICTS              → REFUTED
          · 都没有（只有 NEUTRAL/UNVERIFIED）→ UNVERIFIED

        「不投票」是刻意的：3 家转载 + 1 家否认并不代表事实成立，
        转载折叠后可能就是 1:1。冲突只能靠**独立源**和**官方口径**解决，
        计数投票会把「同一稿的多次发布」误当成「多方共识」。
        """
        rows = self._conn.execute(
            "SELECT evidence_id, stance, independence_group, source_id, observed_at "
            "FROM evidence WHERE claim_id=?", (claim_id,)).fetchall()
        sup = [dict(r) for r in rows if r["stance"] == SUPPORTS]
        con = [dict(r) for r in rows if r["stance"] == CONTRADICTS]
        if sup and con:
            status = CLAIM_CONFLICTING
        elif sup:
            status = CLAIM_SUPPORTED
        elif con:
            status = CLAIM_REFUTED
        else:
            status = CLAIM_UNVERIFIED

        now = _now()
        with self.tx() as conn:
            conn.execute("UPDATE claims SET claim_status=?, updated_at=? WHERE claim_id=?",
                         (status, now, claim_id))
            if sup and con:
                cid = _id("cfl", claim_id)
                existing = conn.execute(
                    "SELECT first_detected_at FROM conflicts WHERE conflict_id=?",
                    (cid,)).fetchone()
                first = existing["first_detected_at"] if existing else now
                groups = sorted({e["independence_group"] for e in sup + con
                                 if e["independence_group"]})
                conn.execute(
                    """INSERT INTO conflicts (conflict_id, claim_id, status, supporting,
                           contradicting, independence_groups, first_detected_at,
                           last_updated_at, resolution)
                       VALUES (?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(conflict_id) DO UPDATE SET
                           status=CASE
                               WHEN conflicts.status='RESOLVED'
                                AND conflicts.supporting=excluded.supporting
                                AND conflicts.contradicting=excluded.contradicting
                               THEN 'RESOLVED' ELSE 'OPEN' END,
                           supporting=excluded.supporting,
                           contradicting=excluded.contradicting,
                           independence_groups=excluded.independence_groups,
                           last_updated_at=excluded.last_updated_at""",
                    (cid, claim_id, "OPEN",
                     _json([e["evidence_id"] for e in sup]),
                     _json([e["evidence_id"] for e in con]),
                     _json(groups), first, now, ""))
            else:
                conn.execute(
                    "DELETE FROM conflicts WHERE claim_id=? AND status='OPEN'",
                    (claim_id,))
        return status

    def open_conflicts(self):
        rows = self._conn.execute(
            "SELECT * FROM conflicts WHERE status='OPEN' ORDER BY first_detected_at"
        ).fetchall()
        return [dict(r) for r in rows]

    def resolve_conflict(self, conflict_id, *, resolution, operator):
        """人工裁决关闭冲突——**不改证据**，只写裁决记录。

        冲突表里有 OPEN / RESOLVED 两态。之所以需要这个接口：
        `refresh_claim_status` 只会在「同一 raw 的立场被重新判定」时让
        一方消失，而现实里的冲突是靠官方二次口径或人判断结束的，那时
        双方证据都应该继续留着。若没有独立裁决入口，处理冲突的唯一办法
        就是篡改证据立场，等于把「记录事实」变成「编造事实」。
        """
        if not operator or not str(operator).strip():
            raise StoreConflict("裁决冲突必须记录 operator，不能匿名关闭")
        if not resolution or not str(resolution).strip():
            raise StoreConflict("裁决冲突必须写 resolution，说明凭据或理由")
        with self.tx() as conn:
            row = conn.execute("SELECT status FROM conflicts WHERE conflict_id=?",
                               (conflict_id,)).fetchone()
            if row is None:
                raise StoreConflict(f"冲突不存在: {conflict_id}")
            if row["status"] != "OPEN":
                raise StoreConflict(f"冲突 {conflict_id} 已是 {row['status']}，不重复裁决")
            conn.execute(
                "UPDATE conflicts SET status='RESOLVED', resolution=?, "
                "last_updated_at=? WHERE conflict_id=?",
                (f"{resolution.strip()} ｜ by {str(operator).strip()}",
                 _now(), conflict_id))
        return conflict_id

    def conflicts_for_claim(self, claim_id):
        rows = self._conn.execute(
            "SELECT * FROM conflicts WHERE claim_id=? ORDER BY first_detected_at",
            (claim_id,)).fetchall()
        return [dict(r) for r in rows]

    # ==================== Cluster ====================
    def upsert_cluster(self, claim_id, *, independence_group, cluster_type,
                       member_count=0, domains=None, trusted=False):
        cid = _id("scl", claim_id, independence_group)
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO clusters (cluster_id, claim_id, independence_group,
                       cluster_type, member_count, domains, trusted, updated_at)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(cluster_id) DO UPDATE SET
                       cluster_type=excluded.cluster_type,
                       member_count=excluded.member_count,
                       domains=excluded.domains,
                       trusted=excluded.trusted,
                       updated_at=excluded.updated_at""",
                (cid, claim_id, independence_group, cluster_type, member_count,
                 _json(sorted(domains or [])), int(bool(trusted)), _now()))
        return cid

    def clusters_for_claim(self, claim_id):
        rows = self._conn.execute(
            "SELECT * FROM clusters WHERE claim_id=? ORDER BY independence_group",
            (claim_id,)).fetchall()
        return [dict(r) for r in rows]

    # ==================== Entity ====================
    def upsert_entity(self, *, entity_type, canonical_name, aliases=None,
                      external_ids=None, attributes=None,
                      verification_status="UNVERIFIED"):
        eid = _id("ent", entity_type, canonical_name.strip().lower())
        now = _now()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO entities (entity_id, entity_type, canonical_name, aliases,
                       external_ids, attributes, verification_status, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(entity_id) DO UPDATE SET
                       aliases=excluded.aliases,
                       external_ids=excluded.external_ids,
                       attributes=excluded.attributes,
                       verification_status=excluded.verification_status,
                       updated_at=excluded.updated_at""",
                (eid, entity_type, canonical_name, _json(sorted(aliases or [])),
                 _json(external_ids), _json(attributes), verification_status, now, now))
            for alias in (aliases or []):
                self._link_alias(conn, eid, alias, "ALIAS", 1.0)
        return eid

    def _link_alias(self, conn, entity_id, alias, alias_type, confidence):
        """别名登记。同一别名只能指向一个实体——这条唯一约束是防错合的闸门。

        如果两个实体抢同一个别名（阿森纳的「Arsenal」和某球员的绰号），
        说明别名表出错了，应当报错让人看，而不是让后写的覆盖先写的。
        """
        key = alias.strip().lower()
        if not key:
            return
        row = conn.execute("SELECT entity_id FROM entity_aliases WHERE alias_key=?",
                           (key,)).fetchone()
        if row and row["entity_id"] != entity_id:
            raise StoreConflict(
                f"别名冲突：{alias!r} 已属于 {row['entity_id']}，不能再登记给 {entity_id}")
        conn.execute(
            """INSERT INTO entity_aliases (alias_key, entity_id, alias, alias_type,
                   confidence, created_at)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(alias_key) DO UPDATE SET
                   alias_type=excluded.alias_type, confidence=excluded.confidence""",
            (key, entity_id, alias, alias_type, confidence, _now()))

    def link_alias(self, entity_id, alias, *, alias_type="ALIAS", confidence=1.0):
        """单独登记一条别名（FIO-PHASE-04 A1）。

        为什么需要：`upsert_entity(aliases=[...])` 每次都会把 entities.aliases
        整列覆盖成「这一次传进来的别名集合」，所以「事后补一条别名」不能用它
        ——那会把之前的别名清空。本方法是纯增量的别名写入。

        语义与 `_link_alias` 完全一致：同一别名已属于别的实体时抛 StoreConflict，
        不静默覆盖（别名唯一性就是防错合的闸门）。返回 alias_key。
        """
        key = (alias or "").strip().lower()
        if not key or not entity_id:
            return None
        with self.tx() as conn:
            self._link_alias(conn, entity_id, alias, alias_type, confidence)
        return key

    def resolve_alias(self, text):
        row = self._conn.execute(
            "SELECT entity_id FROM entity_aliases WHERE alias_key=?",
            ((text or "").strip().lower(),)).fetchone()
        return row["entity_id"] if row else None

    def get_entity(self, entity_id):
        row = self._conn.execute("SELECT * FROM entities WHERE entity_id=?",
                                 (entity_id,)).fetchone()
        return dict(row) if row else None

    def entities(self, entity_type=None, include_candidates=False):
        """列出实体。默认**不含**候选（P0 隔离）。

        隔离必须落在读接口上而不只是写接口：只要有一个默认读接口会把
        `CANDIDATE_*` 行混进「实体清单」，下游就会开始把它们当成正式实体
        用（计数、报表、端点解析都可能）。需要看候选时显式传 True。
        """
        where, args = [], []
        if entity_type:
            where.append("entity_type = ?")
            args.append(entity_type)
        if not include_candidates:
            where.append(_FORMAL_ONLY.format(col="entity_type"))
        sql = "SELECT * FROM entities"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY entity_type, canonical_name"
        rows = self._conn.execute(sql, tuple(args)).fetchall()
        return [dict(r) for r in rows]

    def _entity_type_of(self, entity_id):
        """查实体类型；行不存在时返回 ""（不抛）。

        返回空串而不是抛错，是为了把「不存在」与「是候选」分开处理：
        历史数据里存在过「算得出、库里没有」的 ID（PHASE-03 A1 的形态），
        对那种行只能放行并记账，不能因为查不到就拒绝写入 —— 那会让老库
        突然写不进任何关系。
        """
        if not entity_id:
            return ""
        row = self._conn.execute(
            "SELECT entity_type FROM entities WHERE entity_id=?",
            (entity_id,)).fetchone()
        return (row["entity_type"] or "") if row else ""

    # 角色词表（PHASE-14 LINE C / DEF-07）：
    # PHASE-13 里 event_entities.role 同时存在 `SUBJECT`（大写，参与程度）
    # 与 `club` / `league` / `venue`（小写，实体类型），任何 `WHERE role='subject'`
    # 都会静默返回 0 行。这里在**唯一写入口**做归一：
    #   · 参与程度只有 SUBJECT / PARTICIPANT / MENTIONED
    #   · 实体类型归到 CLUB / ORGANIZATION
    _ROLE_MAP = {
        "subject": "SUBJECT",
        "participant": "PARTICIPANT",
        "mentioned": "MENTIONED",
        "club": "CLUB",
        "organization": "ORGANIZATION",
        "organisation": "ORGANIZATION",
        "competition": "ORGANIZATION",
        "league": "ORGANIZATION",
        "venue": "ORGANIZATION",
        "person": "MENTIONED",
        "referee": "MENTIONED",
        "manager": "MENTIONED",
        "coach": "MENTIONED",
        "agent": "MENTIONED",
    }

    def link_event_entity(self, event_id, entity_id, role=""):
        """把已有 Entity 挂到已有 Event 上（FIO-PHASE-04 A 线）。

        为什么不复用 `upsert_event(entity_links=...)`：那条路径的 ON CONFLICT 里
        `payload=excluded.payload` 是无条件覆盖，为了补一条实体链接而二次调用
        upsert_event，会把事件 payload（含 `fingerprint`）冲成 `{}`，指纹去重
        随即失效——与 `link_event_claims` 要解决的完全是同一个坑。

        幂等：INSERT OR IGNORE。返回新增行数（0 = 已存在或参数为空）。
        纯增量 API：不新增表、不改列、不动 `PRAGMA user_version`。
        """
        if not event_id or not entity_id:
            return 0
        # P0 闸门：候选不得挂到事件上。未确认的身份一旦进了 event_entities，
        # 下游 entities_for_claim() 就会把它当成「这条主张的主体」，
        # 而那条路径是**派生**的，没有二次审核机会。
        if is_candidate_type(self._entity_type_of(entity_id)):
            raise StoreConflict(
                f"候选实体不能挂到事件上：{entity_id}（需先审批为正式实体）")
        raw_role = (role or "").strip()
        norm_role = self._ROLE_MAP.get(raw_role.lower(), raw_role.upper())
        with self.tx() as conn:
            if norm_role == "SUBJECT":
                # 同一实体在一个事件里只能有一个角色。先挂成 MENTIONED、
                # 后来判成主角的，必须把旧行去掉，否则同一个人在一个事件里
                # 既是主角又是被提及，统计两份都算。
                conn.execute(
                    "DELETE FROM event_entities WHERE event_id=? AND entity_id=? "
                    "AND role<>'SUBJECT'", (event_id, entity_id))
            cur = conn.execute(
                "INSERT OR IGNORE INTO event_entities (event_id, entity_id, role) "
                "VALUES (?,?,?)", (event_id, entity_id, norm_role))
            return 1 if (cur.rowcount or 0) > 0 else 0

    def annotate_event(self, event_id, **attrs):
        """把「判定结论」写进 events.payload（JSON 补丁），不动列、不动别的键。

        为什么不加列：本批禁止 Schema 变更。事件主体是一个**判定**而不是一个
        外键——未确认的主体不能建 entities 行（那等于候选绕过审批），所以它
        只能挂在 payload 上。用「读-改-写」而不是整体覆盖，因为
        `upsert_event` 的 ON CONFLICT 是无条件 `payload=excluded.payload`，
        整体重写会把 fingerprint 冲掉，事件去重随即失效（PHASE-04 踩过这个坑）。

        返回是否真的改了（幂等：值相同返回 False，不写库）。
        """
        if not event_id or not attrs:
            return False
        with self.tx() as conn:
            row = conn.execute("SELECT payload FROM events WHERE event_id=?",
                               (event_id,)).fetchone()
            if not row:
                return False
            try:
                payload = json.loads(row[0] or "{}")
            except Exception:                      # noqa: BLE001
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            changed = False
            for k, v in attrs.items():
                if v is None:
                    continue
                if payload.get(k) != v:
                    payload[k] = v
                    changed = True
            if not changed:
                return False
            conn.execute(
                "UPDATE events SET payload=?, updated_at=? WHERE event_id=?",
                (json.dumps(payload, ensure_ascii=False), _now(), event_id))
            return True

    def set_event_support(self, event_id, *, independent_groups=None,
                          evidence_status=None, payload=None):
        """写回事件的多源支持（列 + payload 补丁），只动这几个键。

        FIO-PHASE-14 LINE E：`events.independent_groups` 以前只在 `upsert_event`
        里从生产侧入参取，生产不传就恒 0。这个方法让"从 claim/evidence 派生
        出来的独立性"第一次能落到事件行上，同时把依据（哪些 org、哪些事实组）
        一并写进 payload，便于事后复算。

        为什么不复用 `upsert_event`：它的 ON CONFLICT 是
        `payload=excluded.payload` 无条件覆盖，会把 fingerprint 冲掉，
        事件去重随即失效（PHASE-04 踩过的坑，见 annotate_event 注释）。
        """
        if not event_id:
            return False
        with self.tx() as conn:
            row = conn.execute("SELECT payload FROM events WHERE event_id=?",
                               (event_id,)).fetchone()
            if not row:
                return False
            try:
                cur = json.loads(row[0] or "{}")
            except Exception:                      # noqa: BLE001
                cur = {}
            if not isinstance(cur, dict):
                cur = {}
            for k, v in (payload or {}).items():
                if v is not None:
                    cur[k] = v
            sets, args = [], []
            if independent_groups is not None:
                sets.append("independent_groups=?")
                args.append(int(independent_groups))
            if evidence_status is not None:
                sets.append("evidence_status=?")
                args.append(evidence_status)
            sets.append("payload=?")
            args.append(json.dumps(cur, ensure_ascii=False))
            sets.append("updated_at=?")
            args.append(_now())
            args.append(event_id)
            conn.execute(f"UPDATE events SET {', '.join(sets)} WHERE event_id=?",
                         tuple(args))
            return True

    def annotate_evidence(self, evidence_id, **attrs):
        """把派生结论写进 evidence.payload（JSON 补丁），不动别的键。

        FIO-PHASE-14 LINE A：事实粒度（`fact_id`）是**同一主张下多条证据
        相互比较**才得出的结论，写证据时拿不到。所以它作为后置标注存在
        payload 里——不改主键、不改 claim_id、不动 evidence 的引用关系。
        幂等：值相同不写库。
        """
        if not evidence_id or not attrs:
            return False
        with self.tx() as conn:
            row = conn.execute("SELECT payload FROM evidence WHERE evidence_id=?",
                               (evidence_id,)).fetchone()
            if not row:
                return False
            try:
                payload = json.loads(row[0] or "{}")
            except Exception:                      # noqa: BLE001
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            changed = False
            for k, v in attrs.items():
                if v is None:
                    continue
                if payload.get(k) != v:
                    payload[k] = v
                    changed = True
            if not changed:
                return False
            conn.execute("UPDATE evidence SET payload=? WHERE evidence_id=?",
                         (json.dumps(payload, ensure_ascii=False), evidence_id))
            return True

    def entities_for_event(self, event_id):
        """事件关联的实体（含 role）。按类型+名称排序，便于逐条核对。"""
        rows = self._conn.execute(
            "SELECT e.*, ee.role AS role FROM event_entities ee "
            "JOIN entities e ON e.entity_id=ee.entity_id "
            "WHERE ee.event_id=? AND substr(e.entity_type, 1, 10) <> 'CANDIDATE_' "
            "ORDER BY e.entity_type, e.canonical_name",
            (event_id,)).fetchall()
        return [dict(r) for r in rows]

    def entities_for_claim(self, claim_id):
        """Claim → Entity 的**派生**关联（claim.event_id → event_entities → entities）。

        必须看清这是派生，不是直接归属：库内没有 `claim_entities` 表
        （BLK-3，需 Schema v3，本批未授权）。所以本方法能回答的是
        「这条主张所属事件上挂了哪些实体」，不是「这条主张的主语是哪个实体」。
        后者在 claim_entities 落地前无法回答，任何声称已完成的说法都不成立。

        派生不额外写表：`event_claims` 与 `event_entities` 两张既有表 join 即可。
        """
        if not claim_id:
            return []
        row = self._conn.execute(
            "SELECT event_id FROM claims WHERE claim_id=?", (claim_id,)).fetchone()
        if not row or not row["event_id"]:
            return []
        return self.entities_for_event(row["event_id"])

    def aliases_for_entity(self, entity_id):
        rows = self._conn.execute(
            "SELECT alias, alias_type, confidence FROM entity_aliases "
            "WHERE entity_id=? ORDER BY alias", (entity_id,)).fetchall()
        return [dict(r) for r in rows]

    # ==================== Relationship ====================
    def upsert_relationship(self, subject_id, predicate, object_id, *,
                            evidence_refs=None, confidence=0.0, valid_from="",
                            valid_to="", verification_status="REPORTED"):
        """关系必须有证据引用（§D5）。没有 evidence_refs 的关系直接写不进去。

        这条校验放在库里而不是调用方：调用方会变，库不会。
        """
        if not evidence_refs:
            raise StoreConflict(
                f"关系 {predicate}({subject_id}->{object_id}) 没有证据引用，拒绝写入")
        # P0 闸门：关系的两端必须是**正式**实体。
        # 这是候选隔离的最后一道物理防线：即便上游某天误把候选 ID 传到端点，
        # 这里也会拒写，而不是让「猜测」变成关系图上的一个节点。
        for end, eid in (("subject", subject_id), ("object", object_id)):
            if is_candidate_type(self._entity_type_of(eid)):
                raise StoreConflict(
                    f"候选实体不能作为关系{end}：{eid}"
                    f"（{predicate} 需两端均为已确认的正式实体）")
        rid = _id("rel", subject_id, predicate, object_id, valid_from)
        now = _now()
        # 先做同批次去重，再与库里的旧值取并集。两步都不能省：
        # 少了第一步，首插会把重复引用原样落库（P7-01）；
        # 少了第二步，跨批次会丢掉历史证据（P6-02 已修，别退回去）。
        merged = _dedupe_rel_refs(evidence_refs or [])
        try:
            existing = self._conn.execute(
                "SELECT evidence_refs FROM relationships WHERE relationship_id=?",
                (rid,)).fetchone()
            if existing and existing["evidence_refs"]:
                merged = _merge_rel_refs(_loads(existing["evidence_refs"], []),
                                         merged)
        except Exception:                          # noqa: BLE001
            pass
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO relationships (relationship_id, subject_id, predicate,
                       object_id, confidence, valid_from, valid_to,
                       verification_status, evidence_refs, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(relationship_id) DO UPDATE SET
                       confidence=excluded.confidence,
                       valid_to=excluded.valid_to,
                       verification_status=excluded.verification_status,
                       evidence_refs=excluded.evidence_refs,
                       updated_at=excluded.updated_at""",
                (rid, subject_id, predicate, object_id, float(confidence),
                 valid_from, valid_to, verification_status, _json(merged),
                 now, now))
        return rid

    def close_relationships(self, subject_id, predicate, object_id, *, at,
                            evidence_refs=None):
        """把某条在任关系置为「已终止」：写 `valid_to`，**不删行**。

        为什么是 UPDATE 而不是 DELETE：一段任职结束是事实，不是错误。
        删掉旧行会让「他 2024–2026 在 A 队」这段历史消失，之后所有回溯
        （为什么当时判成这样、某条预测当时基于什么）都失去依据。

        为什么要把离任证据并进旧行：关闭动作本身也需要有据可查。只写
        `valid_to` 而不记录「凭什么关」，事后无法区分「真离任」和「写错了」。

        `at` 由调用方给（取 claim 的观测时间），这里不自己造时间：
        关系库没有事件发生时间，只有系统观测时间，两者不能用同一个字段冒充。
        """
        now = _now()
        rows = self._conn.execute(
            """SELECT relationship_id, evidence_refs FROM relationships
               WHERE subject_id=? AND predicate=? AND object_id=? AND valid_to=''""",
            (subject_id, predicate, object_id)).fetchall()
        if not rows:
            return 0
        closed = 0
        with self.tx() as conn:
            for row in rows:
                merged = _merge_rel_refs(_loads(row["evidence_refs"], []),
                                         _dedupe_rel_refs(evidence_refs or []))
                conn.execute(
                    """UPDATE relationships SET valid_to=?, evidence_refs=?,
                           updated_at=? WHERE relationship_id=?""",
                    (at, _json(merged), now, row["relationship_id"]))
                closed += 1
        return closed

    def relationships(self, subject_id=None):
        if subject_id:
            rows = self._conn.execute(
                "SELECT * FROM relationships WHERE subject_id=? OR object_id=? "
                "ORDER BY relationship_id", (subject_id, subject_id)).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM relationships ORDER BY relationship_id").fetchall()
        return [dict(r) for r in rows]

    # ==================== Event ====================
    def upsert_event(self, *, event_id, title="", event_type="", importance="",
                     evidence_status="", independent_groups=0, payload=None,
                     claim_ids=None, entity_links=None, evidence_refs=None,
                     domains=None):
        """写事件。`evidence_refs` 存的是「凭什么这么判」的依据清单。

        为什么事件要自己带 evidence_refs，而不是只靠 event_claims 绕到证据：
        一个事件下面可能有多个 Claim，而「这个事件有几个独立来源」问的是
        事件层面的证据集合。只沿 claim 走，会把「同一篇稿支持了两个 claim」
        算成两条证据，事件独立源数就被抬高了。
        """
        now = _now()
        refs = _json(evidence_refs or [])
        doms = _json(sorted(domains or []))
        # P0 闸门（P13-02）：`entity_links` 这条路原来直写 event_entities，
        # **绕过**了 `link_event_entity` 里的候选检查。目前仓内没有调用方传
        # 它，所以是「潜伏的旁路」而不是「正在泄漏」——但潜伏的旁路迟早会被
        # 下一个调用方踩到（它看起来就像个正常的入参）。闸门放在事务之前：
        # 校验不通过就整笔不写，不留半个事件。
        for link in (entity_links or []):
            eid = (link or {}).get("entity_id") or ""
            if is_candidate_type(self._entity_type_of(eid)):
                raise StoreConflict(
                    f"候选实体不能挂到事件上：{eid}"
                    f"（event_id={event_id}，需先审批为正式实体）")
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO events (event_id, title, event_type, importance,
                       evidence_status, independent_groups, evidence_refs, domains,
                       first_seen_at, updated_at, payload)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(event_id) DO UPDATE SET
                       title=CASE WHEN excluded.title<>'' THEN excluded.title
                             ELSE events.title END,
                       event_type=CASE WHEN excluded.event_type<>'' THEN excluded.event_type
                                  ELSE events.event_type END,
                       importance=CASE WHEN excluded.importance<>'' THEN excluded.importance
                                  ELSE events.importance END,
                       evidence_status=CASE WHEN excluded.evidence_status<>''
                                       THEN excluded.evidence_status
                                       ELSE events.evidence_status END,
                       independent_groups=MAX(events.independent_groups,
                                              excluded.independent_groups),
                       evidence_refs=CASE WHEN excluded.evidence_refs<>'[]'
                                     THEN excluded.evidence_refs
                                     ELSE events.evidence_refs END,
                       domains=CASE WHEN excluded.domains<>'[]' THEN excluded.domains
                               ELSE events.domains END,
                       payload=excluded.payload,
                       updated_at=excluded.updated_at""",
                (event_id, title, event_type, importance, evidence_status,
                 int(independent_groups or 0), refs, doms, now, now, _json(payload)))
            for cid in (claim_ids or []):
                conn.execute(
                    "INSERT OR IGNORE INTO event_claims (event_id, claim_id) VALUES (?,?)",
                    (event_id, cid))
            for link in (entity_links or []):
                conn.execute(
                    "INSERT OR IGNORE INTO event_entities (event_id, entity_id, role) "
                    "VALUES (?,?,?)", (event_id, link["entity_id"], link.get("role", "")))
        return event_id

    def get_event(self, event_id):
        row = self._conn.execute("SELECT * FROM events WHERE event_id=?",
                                 (event_id,)).fetchone()
        return _decode_event(dict(row)) if row else None

    def find_event_by_fingerprint(self, fingerprint):
        """按事件指纹查是否已有同指纹事件，返回其 event_id（或 None）。

        FIO-PHASE-03 T-P0-05 专用只读查询：桥接层写事件前先查一次，
        「同一件事」复用生产 event_id，避免幽灵事件。指纹存在 payload
        JSON 的 ``fingerprint`` 键里，用 json_extract 取（SQLite ≥3.9 可用）。
        查不到返回 None；本方法只读、不改表、不迁移。
        """
        if not fingerprint:
            return None
        row = self._conn.execute(
            "SELECT event_id FROM events "
            "WHERE json_extract(payload, '$.fingerprint')=? LIMIT 1",
            (fingerprint,)).fetchone()
        return row["event_id"] if row else None

    def events(self):
        rows = self._conn.execute(
            "SELECT * FROM events ORDER BY first_seen_at, event_id").fetchall()
        return [_decode_event(dict(r)) for r in rows]

    def event_claims(self, event_id):
        rows = self._conn.execute(
            "SELECT claim_id FROM event_claims WHERE event_id=? ORDER BY claim_id",
            (event_id,)).fetchall()
        return [r[0] for r in rows]

    def link_event_claims(self, event_id, claim_ids):
        """把已有的 Claim 挂到已有的 Event 上（FIO-PHASE-03-CORRECTION-01 A3）。

        为什么需要单独一个方法，而不是复调 upsert_event(claim_ids=...)：
        `upsert_event` 的 ON CONFLICT 里 `payload=excluded.payload` 是无条件覆盖，
        二次调用会把事件 payload（含 `fingerprint`）冲成 `{}`，指纹去重随即失效
        ——这是「为了补关联表而悄悄毁掉去重键」的典型事故。本方法只动
        `event_claims` 关联表，不碰 events 任何列。

        幂等：INSERT OR IGNORE，重复挂同一条不报错、不新增行。
        纯增量 API，不新增表、不改列、不动 `PRAGMA user_version`。
        """
        ids = [c for c in (claim_ids or []) if c]
        if not event_id or not ids:
            return 0
        inserted = 0
        with self.tx() as conn:
            for cid in ids:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO event_claims (event_id, claim_id) "
                    "VALUES (?,?)", (event_id, cid))
                inserted += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        return inserted

    def claims_for_event(self, event_id):
        rows = self._conn.execute(
            "SELECT c.* FROM claims c JOIN event_claims ec ON ec.claim_id=c.claim_id "
            "WHERE ec.event_id=? ORDER BY c.claim_id", (event_id,)).fetchall()
        return [dict(r) for r in rows]

    # ==================== Signal ====================
    def emit_signal(self, *, signal_type, idempotency_key, trigger_reason="",
                    related_events=None, evidence_refs=None, confidence=0.0,
                    status="OPEN"):
        """写 Signal，返回 (signal_id, created)。

        `created=False` 表示这条信号以前就发过（幂等键命中）。
        幂等键由调用方给，因为「什么算同一件事」只有业务层知道：
        同一个事件连续更新 5 次，只该有一条 IMPORTANCE_ESCALATED。
        """
        sid = _id("sig", idempotency_key)
        with self.tx() as conn:
            existing = conn.execute(
                "SELECT signal_id FROM signals WHERE idempotency_key=?",
                (idempotency_key,)).fetchone()
            if existing:
                return existing["signal_id"], False
            conn.execute(
                """INSERT INTO signals (signal_id, signal_type, idempotency_key,
                       trigger_reason, related_events, evidence_refs, confidence,
                       status, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (sid, signal_type, idempotency_key, trigger_reason,
                 _json(related_events or []), _json(evidence_refs or []),
                 float(confidence), status, _now()))
        return sid, True

    def signals(self, signal_type=None):
        if signal_type:
            rows = self._conn.execute(
                "SELECT * FROM signals WHERE signal_type=? ORDER BY created_at",
                (signal_type,)).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM signals ORDER BY created_at, signal_id").fetchall()
        return [_decode_signal(dict(r)) for r in rows]

    def signals_for_event(self, event_id):
        """某个事件上挂着的信号（按 related_events JSON 数组精确匹配）。

        用 json_each 而不是 LIKE：event_id 里含 `_`，而 `_` 在 LIKE 里是
        单字符通配符，`evt_a_b` 会误匹配 `evt_axb`——按事件查信号这种查询
        一旦误匹配，就会出现「这个事件有信号」的假象，比查不到更糟。
        """
        if not event_id:
            return []
        rows = self._conn.execute(
            "SELECT * FROM signals s WHERE EXISTS ("
            "  SELECT 1 FROM json_each(s.related_events) WHERE value=?) "
            "ORDER BY created_at, signal_id", (event_id,)).fetchall()
        return [_decode_signal(dict(r)) for r in rows]

    def signals_for_subject(self, subject_id):
        """按幂等键的 subject 段反查（格式固定为 `SIGNAL_TYPE:subject:fact`）。

        为什么不用独立列：signals 表没有 subject_id / claim_id 列，而本批
        不允许改表结构。幂等键的第一段是 signal_type、第二段是 subject、
        第三段是事实指纹，是当前唯一能稳定反查 claim 级信号的通道。
        用 instr 而不是 LIKE，理由同 signals_for_event（`_` 是通配符）。
        """
        if not subject_id:
            return []
        rows = self._conn.execute(
            "SELECT * FROM signals WHERE instr(idempotency_key, ':'||?||':') > 0 "
            "ORDER BY created_at, signal_id", (subject_id,)).fetchall()
        return [_decode_signal(dict(r)) for r in rows]

    # ==================== Prediction / Outcome ====================
    def create_prediction(self, *, question, forecast, probability, snapshot,
                          assumptions=None, created_at, evaluation_deadline=""):
        """建预测快照。快照一旦写入不可改（表上没有 UPDATE 快照的接口）。

        幂等键是 (question, created_at)：同一次预测重复调用返回同一个 ID。
        但**同一 ID 下换了快照内容必须报错**，不能像原来那样
        `DO NOTHING` 了事——那样调用方拿到的是新内容的 sha256，库里存的
        却是旧内容，回测时「当时看到了什么」就永久错了，而且看不出来。
        """
        import hashlib
        pid = _id("prd", question, created_at)
        digest = hashlib.sha256(
            json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
        with self.tx() as conn:
            existing = conn.execute(
                "SELECT snapshot_sha256 FROM predictions WHERE prediction_id=?",
                (pid,)).fetchone()
            if existing:
                if existing["snapshot_sha256"] != digest:
                    raise StoreConflict(
                        f"预测 {pid} 的快照已存在且内容不同，拒绝覆盖——"
                        f"快照是回测的唯一依据，改了就成了「用今天预测昨天」")
                return {"prediction_id": pid, "snapshot_sha256": digest,
                        "created": False}
            conn.execute(
                """INSERT INTO predictions (prediction_id, question, forecast,
                       probability, snapshot, snapshot_sha256, assumptions, created_at,
                       evaluation_deadline, evaluation_status)
                   VALUES (?,?,?,?,?,?,?,?,?,'OPEN')""",
                (pid, question, forecast, float(probability), _json(snapshot),
                 digest, _json(assumptions or []), created_at, evaluation_deadline))
        return {"prediction_id": pid, "snapshot_sha256": digest, "created": True}

    def get_prediction(self, prediction_id):
        row = self._conn.execute(
            "SELECT * FROM predictions WHERE prediction_id=?",
            (prediction_id,)).fetchone()
        return _decode_prediction(dict(row)) if row else None

    def predictions(self):
        rows = self._conn.execute(
            "SELECT * FROM predictions ORDER BY created_at, prediction_id").fetchall()
        return [_decode_prediction(dict(r)) for r in rows]

    def record_outcome(self, prediction_id, *, outcome, detail="",
                       recorded_at=None, evaluator="program"):
        """追加 Outcome 并关闭预测。已有 Outcome 时抛错——不覆盖历史结论。"""
        row = self._conn.execute(
            "SELECT evaluation_status FROM predictions WHERE prediction_id=?",
            (prediction_id,)).fetchone()
        if not row:
            raise StoreConflict(f"预测不存在: {prediction_id}")
        if row["evaluation_status"] != "OPEN":
            raise StoreConflict(
                f"预测 {prediction_id} 已评估（{row['evaluation_status']}），"
                f"Outcome 只追加不覆盖")
        oid = _id("out", prediction_id, outcome)
        now = recorded_at or _now()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO outcomes (outcome_id, prediction_id, outcome, detail,
                       recorded_at, evaluator) VALUES (?,?,?,?,?,?)""",
                (oid, prediction_id, outcome, detail, now, evaluator))
            conn.execute(
                "UPDATE predictions SET evaluation_status='EVALUATED' "
                "WHERE prediction_id=?", (prediction_id,))
        return oid

    def outcomes(self, prediction_id=None):
        if prediction_id:
            rows = self._conn.execute(
                "SELECT * FROM outcomes WHERE prediction_id=? ORDER BY recorded_at",
                (prediction_id,)).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM outcomes ORDER BY recorded_at").fetchall()
        return [dict(r) for r in rows]

    # ==================== Draft / 编辑队列 ====================
    def create_draft(self, *, event_id, platform, title, content,
                     evidence_refs=None, claim_refs=None, uncertainty_notes="",
                     draft_id=None):
        did = draft_id or _id("drf", event_id, platform, title)
        now = _now()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO drafts (draft_id, event_id, platform, title, content,
                       evidence_refs, claim_refs, uncertainty_notes, review_status,
                       revision_number, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,'DRAFT',1,?,?)
                   ON CONFLICT(draft_id) DO UPDATE SET
                       title=excluded.title, content=excluded.content,
                       evidence_refs=excluded.evidence_refs,
                       claim_refs=excluded.claim_refs,
                       uncertainty_notes=excluded.uncertainty_notes,
                       updated_at=excluded.updated_at""",
                (did, event_id, platform, title, content, _json(evidence_refs or []),
                 _json(claim_refs or []), uncertainty_notes, now, now))
            conn.execute(
                """INSERT OR IGNORE INTO draft_revisions (draft_id, revision_number,
                       title, content, created_at, note) VALUES (?,1,?,?,?,?)""",
                (did, title, content, now, "initial"))
        return did

    def get_draft(self, draft_id):
        row = self._conn.execute("SELECT * FROM drafts WHERE draft_id=?",
                                 (draft_id,)).fetchone()
        return _decode_draft(dict(row)) if row else None

    def drafts(self, status=None, platform=None):
        sql, args = "SELECT * FROM drafts WHERE 1=1", []
        if status:
            sql += " AND review_status=?"
            args.append(status)
        if platform:
            sql += " AND platform=?"
            args.append(platform)
        rows = self._conn.execute(sql + " ORDER BY created_at, draft_id", args).fetchall()
        return [_decode_draft(dict(r)) for r in rows]

    def review_actions(self, draft_id=None):
        """审批动作流水。谁在什么时候把稿子推到了哪个状态，只追加不修改。"""
        if draft_id:
            rows = self._conn.execute(
                "SELECT * FROM review_actions WHERE draft_id=? ORDER BY created_at, "
                "action_id", (draft_id,)).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM review_actions ORDER BY created_at, "
                "action_id").fetchall()
        return [dict(r) for r in rows]

    def transition_draft(self, draft_id, new_status, *, operator="", note=""):
        """草稿状态迁移。非法迁移抛 StoreConflict，不静默吞掉。"""
        if new_status not in DRAFT_STATES:
            raise StoreConflict(f"未知草稿状态 {new_status!r}")
        row = self._conn.execute(
            "SELECT review_status FROM drafts WHERE draft_id=?", (draft_id,)).fetchone()
        if not row:
            raise StoreConflict(f"草稿不存在: {draft_id}")
        current = row["review_status"]
        if new_status != current and new_status not in _DRAFT_TRANSITIONS.get(current, set()):
            raise StoreConflict(f"非法草稿迁移: {current} -> {new_status}")
        now = _now()
        with self.tx() as conn:
            conn.execute("UPDATE drafts SET review_status=?, updated_at=? WHERE draft_id=?",
                         (new_status, now, draft_id))
            conn.execute(
                """INSERT INTO review_actions (action_id, draft_id, action, operator,
                       note, created_at) VALUES (?,?,?,?,?,?)""",
                (_id("act", draft_id, new_status, now), draft_id, new_status,
                 operator, note, now))
        return new_status

    def revise_draft(self, draft_id, *, title=None, content=None, note=""):
        """改稿：写新 revision，不覆盖旧 revision 行。"""
        row = self._conn.execute(
            "SELECT revision_number, review_status FROM drafts WHERE draft_id=?",
            (draft_id,)).fetchone()
        if not row:
            raise StoreConflict(f"草稿不存在: {draft_id}")
        if row["review_status"] in ("PUBLISHED", "WITHDRAWN"):
            raise StoreConflict(f"{row['review_status']} 的草稿不允许再改稿")
        nxt = int(row["revision_number"]) + 1
        now = _now()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO draft_revisions (draft_id, revision_number, title, content,
                       created_at, note)
                   SELECT ?, ?, COALESCE(?, title), COALESCE(?, content), ?, ?
                   FROM drafts WHERE draft_id=?""",
                (draft_id, nxt, title, content, now, note, draft_id))
            conn.execute(
                """UPDATE drafts SET
                       title=COALESCE(?, title), content=COALESCE(?, content),
                       revision_number=?, review_status='PENDING_REVIEW', updated_at=?
                   WHERE draft_id=?""",
                (title, content, nxt, now, draft_id))
        return nxt

    def draft_revisions(self, draft_id):
        rows = self._conn.execute(
            "SELECT * FROM draft_revisions WHERE draft_id=? ORDER BY revision_number",
            (draft_id,)).fetchall()
        return [dict(r) for r in rows]

    # ==================== 阶段运行记录 ====================
    def record_stage(self, *, stage, round_no=0, inputs=0, outputs=0, succeeded=0,
                     failed=0, skipped=0, rejected=None, linked_ids=None,
                     run_id=None):
        rid = run_id or _id("run", stage, round_no, _now())
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO stage_runs (run_id, stage, round_no, inputs, outputs,
                       succeeded, failed, skipped, rejected, linked_ids, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(run_id) DO UPDATE SET
                       inputs=excluded.inputs, outputs=excluded.outputs,
                       succeeded=excluded.succeeded, failed=excluded.failed,
                       skipped=excluded.skipped, rejected=excluded.rejected,
                       linked_ids=excluded.linked_ids""",
                (rid, stage, int(round_no), int(inputs), int(outputs), int(succeeded),
                 int(failed), int(skipped), _json(rejected or {}),
                 _json(linked_ids or {}), _now()))
        return rid

    # ==================== 统计 ====================
    def counts(self):
        out = {}
        for table in ("sources", "raw_items", "claims", "evidence", "clusters",
                      "entities", "entity_aliases", "relationships", "events",
                      "event_claims", "event_entities", "conflicts", "signals",
                      "predictions", "outcomes", "drafts", "draft_revisions",
                      "review_actions", "stage_runs"):
            out[table] = self._conn.execute(
                f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        return out

    def dump(self):
        """整库导出为 dict，用于报告样例与跨进程比对。"""
        out = {}
        for table in self.tables():
            rows = self._conn.execute(f"SELECT * FROM {table}").fetchall()
            out[table] = [dict(r) for r in rows]
        return out


def open_store(path="intel.db", create=True):
    return IntelStore(path, create=create)
