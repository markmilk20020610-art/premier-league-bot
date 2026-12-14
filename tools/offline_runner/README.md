# tools/offline_runner —— 离线结构化运行器

用**本地 RSS 样例 + 固定 AI 返回值**跑通既有业务链路的离线入口。
不联网、不发 Telegram、不读写仓库状态文件、不修改任何既有模块。

```
Source → Fetch → Raw Item → Extraction(现有链路支持范围内)
       → Normalization → Validation → Event → Structured Output
```

---

## 一、它复用了什么

每一阶段都调用仓库里**已存在的函数**，本目录只做编排、隔离与落盘。

| 阶段 | 真实调用 | 说明 |
|---|---|---|
| SOURCE | `feed_registry.entry_for` / `scope_of` / `requires_item_check` | 来源范围由登记表决定，不由文件名决定 |
| FETCH | `bot._parse_feed_items` | HTTP 被本地文件替代，**解析器是生产同一个** |
| DOMAIN_FILTER | `bot._filter_items_by_sport` → `sport_scope.classify_sport` | `football_only` 放行、`mixed_sport` 逐条分类、`unknown` 整源丢弃 |
| DEDUPE | `bot._dedupe_items` + `_normalize_link` / `_normalize_title` | 链接指纹与标题指纹（短标题不参与标题去重） |
| FRESHNESS | `bot._filter_by_freshness` | 默认 8h 窗口；无发布时间一律拒绝（`UNKNOWN_TIME`） |
| CANDIDATES | `bot._prepare_ai_candidates` | 已处理过滤 → 链接去重 → 事件指纹去重 → 排序 → 截断 |
| PROMPT | `bot._build_candidate_blob` | 素材文本与字符预算 |
| AI_CALL | `bot.evaluate_with_gemini` → `_call_model` → `AIRouter._call` → `DeepSeekProvider.generate_content` | 请求体构造、状态码分支、JSON 抽取、`CallResult` 全部走真实代码；只有传输层换成 fixture |
| FINALIZE | `bot._finalize_result`（内含 `evidence.evaluate` / `_sport_check` / `_breaking_freshness_gate` / `evidence.enforce_rating` / `schema.validate_scan`） | 证据等级、领域闸门、时效闸门、评级降级、Schema 校验 |
| EVENT_AGGREGATE | `event_aggregate.build_events` | 事件聚类 + 事件级证据 + 重要性 + 内容类型 |
| STRUCTURED_OUTPUT | 本工具 | 写 `events.jsonl` / `run_summary.json` / `run_manifest.json` |
| DELIVERY / REVIEW_QUEUE / STATE_WRITE / BODY_EXTRACTION | **NOT_EXECUTED** | 见第五节 |

---

## 二、运行

依赖与仓库一致（`requirements.txt` 已锁 `requests==2.34.2`）。若当前解释器没有 `requests`，
请用隔离环境运行，不要把依赖装进仓库：

```bash
python tools/offline_runner/run.py \
  --rss tools/offline_runner/fixtures/rss/01_bbc_football_normal.xml \
  --rss tools/offline_runner/fixtures/rss/03_skysports_news_mixed.xml \
  --ai  tools/offline_runner/fixtures/ai/analyze_news_ok.json \
  --fixed-time 2026-11-16T12:00:00+00:00 \
  --out devout/run-01
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--rss PATH` | 是（可重复） | 本地 RSS fixture。文件名必须含 `feed_registry` 的 `source_id`，如 `01_bbc_football_normal.xml` |
| `--ai PATH` | 是 | 本地 AI 返回值 fixture。**不是** API 响应包，而是模型那一段 JSON 文本 |
| `--fixed-time ISO8601` | **是** | 必须带时区。缺省时运行器直接拒绝执行（退出码 2），不会静默采用系统时间 |
| `--out DIR` | 否 | 输出目录，默认 `devout` |
| `--freshness-hours N` | 否 | 时效窗口，默认 8.0（与生产 `FRESHNESS_HOURS` 一致） |

退出码：`0` 跑完（含「确实没有候选」）｜`2` 参数错误｜`3` 触发离线护栏｜`4` 阶段异常。

### 测试

```bash
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tools/offline_runner/tests -v
```

`PYTHONDONTWRITEBYTECODE=1` 不是可选项：否则本目录会生成 `__pycache__`，
与「开发仓只允许出现授权新增文件」冲突。

---

## 三、输出

### `events.jsonl`（一行一个事件）

| 字段 | 含义 | 来源 |
|---|---|---|
| `event_id` | 事件 ID | `event_aggregate.build_events`（`ev_` + 锚点 URL 指纹） |
| `source_ids` | 涉及的登记来源 | `feed_registry.entry_for(...)["source_id"]` |
| `raw_items` | 原始条目：source_id / link / title / published_at | 解析后的条目对象 |
| `title` | 事件展示标题 | `build_events` |
| `event_type` / `content_type` | 事件类型 / 内容类型 | `evidence.primary_event_type` → `content_type.classify`（经 `build_events`） |
| `importance` / `cred` | 重要性 / 可信度等级 | `importance.assess` / `evidence.evaluate` |
| `event_time` | `first_published_at` / `last_progress_at` | 成员发布时间 |
| `sport_category` / `sport_reason` | 足球领域分类与理由 | `sport_scope.classify_sport` |
| `evidence_status` | 证据状态（`MULTIPLE_INDEPENDENT_SOURCES` / `SINGLE_SOURCE` / `UNVERIFIED` / 官方类） | `evidence.evaluate` |
| `evidence_refs` | 证据引用：url / title / domain / source_class / published | `evidence.build_records` |
| `source_count` | `articles` / `independent_groups` / `domains` | `evidence.independent_sources` |
| `outcome` | `SELECTED`（模型选中）/ `NOT_SELECTED` | 与 `evidence_url` 比对 |
| `reason_code` / `reason` | 未选中或被拒的原因 | 本工具 |
| `delivery_status` | 恒为 `NOT_EXECUTED` | 投递层被禁用 |
| `ai` | 仅选中事件：模型侧结论（评级、证据数量、是否被降级） | `_finalize_result` 输出 |

### `run_summary.json`

`status`（`PASS` / `NO_CANDIDATES` / `NO_NEWS` / `REJECTED`）、`fixed_time`、
`inputs`（每个 fixture 的 source_id / scope / sha256 / 解析条数）、
`stages`（逐阶段状态与计数）、`counts`、`rejections`（逐条：阶段 / 来源 / 链接 / 代码 / 原因）、
`ai_result`、`outputs`、`not_executed`、`guard`。

拒绝代码取自各阶段真实返回值：`OUT_OF_SCOPE_SPORT`（采集层与 FINALIZE 共用同一个码）、
`LINK_DUPLICATE` / `TITLE_DUPLICATE`、`UNKNOWN_TIME` / `STALE`、
`EVIDENCE_NOT_PUSHABLE` / `BLACK_LABEL_EVIDENCE_INSUFFICIENT`（闸门一、二）、
`STALE_BREAKING_NEWS`（12h 突发闸门）、`SCHEMA_INVALID`、
以及本工具归纳的 `NO_VALID_NEWS` / `MODEL_FAILED` / `NO_CANDIDATES`。

### `run_manifest.json`

代码身份与环境：运行器与被 import 模块的**路径 + sha256**、Python 版本、
运行期注入清单、网络护栏违规记录、固定时钟注入点、阶段顺序、未执行阶段。

---

## 四、运行期注入了什么（为什么不算「改代码」）

| 注入 | 位置 | 为什么必须 |
|---|---|---|
| 固定时钟 | `bot._now_utc` / `bot._now_iso` / `bot._age_hours` | 时效过滤读「现在」。不钉死时间，同一份 fixture 换一天跑结果就变，谈不上可复现 |
| AI 传输层 | `ai_provider.DeepSeekProvider(http=FixtureTransport)` | 用仓库自带的注入参数替换「网线」，请求构造与响应解析仍是真实代码 |
| 投递层 | `bot.send_telegram` / `send_telegram_ex` / `send_review_card` | 一律替换为「记录一次尝试后抛异常」，误调也无法出网 |
| 网络护栏 | `socket.socket.connect` / `connect_ex` / `socket.create_connection` | 唯一能同时覆盖 requests、SDK、urllib 的关卡；含 127.0.0.1 一并封禁 |

> 所有注入都会在进程结束时恢复（网络护栏）或在该进程内保持拦截（投递层）。
> 仓库文件一个字节都不改。

---

## 五、明确未执行的阶段

| 阶段 | 原因 |
|---|---|
| `DELIVERY` | 任务禁止真实 Telegram 发送。`delivery_status` 恒为 `NOT_EXECUTED`，**不得当成「已投递」** |
| `REVIEW_QUEUE` | E4 人工审核依赖私有审核群与 `review_store` 落盘，离线运行不触发 |
| `STATE_WRITE` | 禁止读写正式 `state.json` / `focus_state.json`；本轮使用内存空状态 |
| `BODY_EXTRACTION` | `tools/topic_verifier` 声明 `STAGE="T1"`、`NOT_IMPLEMENTED_IN_T1` 含 `html_extraction`；`acquisition.py` 虽实现 `extract_article`，但 `bot.py` 对其零引用，生产链路尚未接线 |

---

## 六、Fixture 矩阵

| 文件 | 绑定来源 | 登记 scope | 覆盖的场景 |
|---|---|---|---|
| `01_bbc_football_normal.xml` | `bbc_football` | `football_only` | 正常足球新闻（4 条，含跨源同事件的原始报道） |
| `02_skysports_news_nonfootball.xml` | `skysports_news` | `mixed_sport` | 全非足球（F1 / 高尔夫 / 飞镖 / 橄榄球）→ 4 条全拒 |
| `03_skysports_news_mixed.xml` | `skysports_news` | `mixed_sport` | 混合：2 条足球保留、2 条非足球剔除 |
| `04_thefa_missing_body.xml` | `thefa` | `football_only` | 空标题 / 无 pubDate / 超短摘要 / CDATA HTML |
| `05_dailymail_football_duplicate.xml` | `dailymail_football` | `football_only` | 标题重复、带 utm 的链接重复、短标题不被误杀 |
| `06_thesun_football.xml` | `thesun_football` | `football_only` | The Sun 观察样例（含 1 条 F1 稿，只观测不下结论） |

AI fixture：

| 文件 | 用途 |
|---|---|
| `ai/analyze_news_ok.json` | 正常选中（证据指向 `01` 的 BBC 报道，应得 E2 多源） |
| `ai/analyze_news_out_of_scope.json` | 把 F1 稿自报为 Football 并选中 → 程序按领域拒绝 |
| `ai/analyze_news_no_news.json` | `has_valid_news=false` → `NO_NEWS` 分支 |

所有 `pubDate` 都锚定在 `2026-11-16T12:00:00+00:00` 之前的 8 小时内。

---

## 七、扩展方式

新增一个场景：

1. 复制一份 fixture，按 `<序号>_<source_id>_<用途>.xml` 命名；
2. `pubDate` 保持相对 `--fixed-time` 不超过 8 小时；
3. 在 `tests/test_offline_runner.py` 里加一个用例，断言该场景的**拒绝代码与计数**，
   而不是只断言「跑通了」。

不要做的事：在 `run.py` 里补一段自写的过滤逻辑。任何过滤都应当指回既有函数，
否则本工具就从「离线入口」退化成了「另一个实现」。
