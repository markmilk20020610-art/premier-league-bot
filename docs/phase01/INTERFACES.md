# FIO-PHASE-01 统一接口说明

生成时间（冻结时钟）：2026-11-16T09:28:00+00:00

## 一、链路与入口

| 阶段 | 入口函数 | 输入 → 输出 |
|---|---|---|
| 1_采集 | `b_acquisition.ingest` | 本地 fixture 文件 → RawItem（原始内容 + 哈希） |
| 2_抽取 | `b_acquisition.extract` | RawItem → Extraction（acquisition.extract_article） |
| 3_规范化 | `b_acquisition.normalize` | Extraction → Normalized（标题/URL/时间/语言/实体） |
| 4_领域过滤 | `b_acquisition.judge + sport_scope` | Normalized → 足球/非足球 + 质量状态 |
| 5_主张与证据 | `c_model.build` | RawItem → Claim / Evidence / SourceCluster |
| 6_事件 | `event_aggregate.build_events` | Evidence → Event（稳定 event_id） |
| 7_重要性 | `e_strategy.importance_analysis` | Event → 可解释重要性等级 |
| 8_信号 | `e_strategy.signals` | Event + 证据状态 → Signal |
| 9_编辑候选 | `f_editorial.build` | Signal/Event → 三端草稿（DRAFT） |

本次运行计数：

```
raw_items                34
extraction_success       26
extraction_partial       1
extraction_failed        5
quality_rejected         2
claims                   18
evidence                 24
claim_evidence_pairs     24
clusters                 22
events                   18
conflicting_events       2
signals                  7
drafts                   6
```

## 二、数据结构

### Source
```json
{
  "source_id": "src_<sha256前12位>",
  "domain": "bbc.co.uk",
  "name": "BBC Sport",
  "source_type": "media|official|wire|aggregator",
  "scope": "football_only|mixed_sport|unknown",
  "credibility_tier": "OFFICIAL|TIER1|LOW_TRUST|AGGREGATOR|UNKNOWN",
  "independence_group": "wire:<domain>|aggregator:<domain>|domain:<domain>",
  "publication_status": "active",
  "last_checked": "ISO8601"
}
```

### Raw Item
```json
{
  "raw_item_id": "raw_<hash>",
  "original_url": "https://...",
  "canonical_url": "规范化 URL",
  "title": "原始标题",
  "raw_path": "fixtures/news/N01.html",
  "content_hash": "sha256(原始字节)",
  "fetch_status": "ok",
  "source_domain": "premierleague.com"
}
```

### Claim / Evidence / Event
```json
{
  "claim": {
    "claim_id": "clm_<hash>",
    "event_id": "ev_<hash>",
    "claim_type": "FACTUAL_CLAIM|INTERPRETATION|SPECULATION|UNVERIFIED_CLAIM",
    "claim_status": "SUPPORTED|CONFLICTING|UNVERIFIED",
    "first_seen_at": "ISO8601"
  },
  "evidence": {
    "evidence_id": "evd_<hash>",
    "claim_id": "clm_<hash>",
    "stance": "SUPPORTS|CONTRADICTS|NEUTRAL|UNVERIFIED",
    "independence_group": "domain:...",
    "evidence_status": "OFFICIAL_CONFIRMED|MULTIPLE_INDEPENDENT_SOURCES|SINGLE_SOURCE|UNVERIFIED|CONFLICTING"
  },
  "event": {
    "event_id": "ev_<fingerprint>",
    "raw_item_ids": [],
    "claim_ids": [],
    "evidence_ids": [],
    "cluster_ids": [],
    "source_ids": []
  }
}
```

## 三、ID 规则

- `event_id` 由既有 `event_aggregate` 生成：`ev_` + sha256(锚点 canonical URL)[:12]，
  锚点取发布时间最早的成员 → 与标题、输入顺序无关。
- `claim_id` = `clm_` + sha256(event_id + claim_key)[:12]。
- `evidence_id` = `evd_` + sha256(raw_item_id + claim_id)[:12]。
- 其余对象（source/cluster/signal/prediction/draft）同规则：前缀 + 稳定哈希。
- **任何 ID 都不含时间戳与自增序号**，因此重复运行得到相同身份。

## 四、时间字段

- 全链路统一 UTC，格式 `YYYY-MM-DDTHH:MM:SS+00:00`。
- `fetched_at`：抓取时刻；`published_at`：发布时刻（抽取优先，缺失回落 feed）。
- `first_seen_at`：事件最早发布时间；`created_at`：对象生成时刻。
- 时效判断只用一个时钟（`bot._age_hours`），窗口含等号，超龄静默丢弃。

## 五、错误与状态

| 状态 | 来源 | 含义 |
|---|---|---|
| `FETCH_SUCCESS` / `FETCH_FAILED` | 映射 FetchStatus | 传输层结果 |
| `EXTRACTION_SUCCESS` | 本批新增 | 正文过三条质量门槛 |
| `EXTRACTION_PARTIAL` | 本批新增 | 有正文但未过门槛 |
| `EXTRACTION_FAILED` | 本批新增 | 无正文，`reason` 保留原值 |
| `QUALITY_REJECTED` | 本批新增 | 正文可用但业务不可用（缺标题/过短） |
| `DUPLICATE_CANDIDATE` | 本批新增 | 与批次内已有条目高度相似 |

失败不静默：每条记录都带 `reason_codes`，空白原因不允许。

## 六、证据引用方式

草稿中的每条事实都写成 `fixture_id@domain`，可直接回查 Raw Item 与 URL；
事件级引用用 `evidence_id`。三端草稿共享同一 `event_id` 与 `evidence_refs`。

## 七、断点（未接通，不得当作已实现）

### BRK-1 正文抽取接入主链路

- 现状：bot.fetch_rss_sources() 只解析 RSS 标题/摘要，不调用 acquisition.extract_article
- 证据：grep -n 'acquisition' bot.py → 0 命中；bot.py 无正文抓取函数
- 影响：主链路产出的证据仍停留在摘要层；本批的正文只存在于隔离运行器里
- 最小修法：在 _fetch_one_source 之后加一段：对有 link 的条目调用 acquisition.fetch + extract_article，把正文写入候选池字段

### BRK-2 Claim/Evidence 入正式状态

- 现状：Claim/Evidence/Cluster 只在本批 JSON 里，state_store 只有 events 与 review stub
- 证据：state_store.py 无 claim/evidence 结构；C 线对象全部标 object_origin=本批新增
- 影响：跨轮次无法累积主张与证据，同一 claim 的历史 stance 会丢
- 最小修法：在 state.json 增加 claims/evidence 两个键 + ensure_shape 迁移函数

### BRK-3 编辑候选接入投递

- 现状：三端草稿只写进 evidence JSON，没有任何函数读取它
- 证据：F 线 publish_allowed 恒为 False；bot 的投递函数未被调用
- 影响：从情报到内容的最后一公里仍靠人工搬运
- 最小修法：新增 draft_store 读写层，人工审核通过后再调用既有投递函数

### BRK-4 Signal 无触发调度

- 现状：Signal 由本批分析函数即时计算，没有定时任务扫描
- 证据：仓库内无 signal 相关调度代码
- 影响：信号不会在事件发生时主动出现，只能被手动跑出来
- 最小修法：在每轮抓取结束后调用 signals()，把 OPEN 状态信号写入草稿队列
