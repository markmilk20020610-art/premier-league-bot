# 越位情报局

英超情报自动采集 → 证据核验 → Telegram 推送。跑在 GitHub Actions 上，零服务器成本。

## 架构

```
RSS 矩阵（19 源，失败自动降级 Google News）
  → 来源登记表（sport_category / source_scope，未登记不采集）
  → 领域过滤（综合体育源逐条分类，非足球丢弃）
  → 候选治理（URL 规范化 / 去重 / 过滤已处理 / 事件指纹）
  → AI 分析（DeepSeek 唯一启用，Gemini 接口保留但关闭）
  → 证据核验（程序算：独立来源、转载合并、冲突识别）
  → 领域硬校验（非 Football 一律拒绝，早报同样生效）
  → Schema 校验
  → Telegram 推送 → 投递状态机 → state.json 回写
```

模块划分：

| 文件 | 职责 |
|---|---|
| `bot.py` | 主流程：抓取、候选治理、卡片渲染、推送、早报 |
| `ai_provider.py` | 模型调用统一入口：Provider、熔断、预算、调用统计 |
| `evidence.py` | 证据核验：五种证据状态、独立来源计算、评级复核 |
| `feed_registry.py` | 来源登记表：每个 feed 的 sport_category / source_scope / enabled |
| `sport_scope.py` | 足球领域边界：URL 路径 + 赛事名 + 人名三级取证，输出 sport_category |
| `schema.py` | 模型输出严格校验 |
| `state_store.py` | 原子持久化 + 投递状态机 + 崩溃恢复 |
| `redact.py` | 凭证脱敏：日志 / 注解 / state 里的 Token 一律打码 |
| `diagnose.py` | 只读诊断脚本 |
| `scripts/commit_state.sh` | 只提交 state.json 的 Git 回写脚本（语义合并，不整份覆盖） |
| `scripts/merge_state.py` | state.json 语义合并：按投递进度取优、URL 取并集、日期锁取更晚 |
| `scripts/watchdog.py` | 心跳看门狗：扫描/早报静默停摆时让 Actions 自己报红 |
| `scripts/check_no_cache.sh` | 仓库卫生守卫：禁止提交 `__pycache__` / `*.pyc` |
| `scripts/smoke_run.py` | 本地端到端冒烟（不消耗任何额度） |

## 部署

1. 仓库 Secrets 配置：`DEEPSEEK_API_KEY`、`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`。
   `GEMINI_API_KEY` 可留空（Gemini 默认关闭）。
2. 调度：
   - 突发扫描由 cron-job.org 每 10 分钟调用 `workflow_dispatch`（不传 mode 即走 scan）；
   - 每日早报走 GitHub 自带 `cron: '0 22 * * *'`（= 北京时间 06:00，中国无夏令时，全年固定 UTC+8）；
     ⚠️ **cron 只是兜底**：本仓库的 GitHub schedule 实测漂移 3~5 小时（长期落在 09:22 / 11:22 / 10:00）。
     真正保证 06:00 送达的是 scan job 里的 `scripts/ensure_morning_running.py`：
     每 5 分钟检查一次「今天 06:00 的早报发了没」，未发则在 06:00~06:20 内补一次
     `mode=morning` 的 dispatch（最多 5 次，不是无限重试）。
   - 心跳看门狗 `cron: '0 23 * * *'`（= 北京 07:00）：扫描停超 30 分钟、或 07:00 后当天早报仍未发，Job 直接报红。
     （07:00 是 `watchdog.py` 里 `MORNING_DEADLINE_HOUR_CN` 的判定起点，早于此触发只会误报。）
   - ⚠️ 早报时间契约：`cron` 与 `bot.py` 的 `MORNING_TARGET_HOUR_CN` 必须同时改，
     `tests/test_maintenance_v12.py` 会解析 workflow 并断言二者对应，改一半就测试失败。
3. 手动触发：Actions → Run workflow
   - `mode=scan` 跑一轮扫描
   - `mode=morning` 跑早报，可勾 `force` 绕过「今日已发」锁
   - `mode=diagnose` 只读诊断
   - `mode=watchdog` 手动跑一次心跳检查

## 模型策略

默认 `AI_PRIMARY_PROVIDER=deepseek`，`AI_GEMINI_ENABLED=false`。
关闭状态下不会构造 Gemini client，也不会产生任何 Gemini 请求。

主要环境变量见 `AI_PROVIDER_REPORT.md` 第七节。常用几个：
| 变量 | 默认 | 说明 |
|---|---|---|
| `AI_MAX_ARTICLES_PER_RUN` | 25 | **单轮**送模型的文章上限（技术安全限制，不是每日额度） |
| `AI_MAX_INPUT_CHARS` | 20000 | 单次请求的 prompt 字符上限 |
| `AI_QUOTA_COOLDOWN_MIN` | 120 | 服务商配额耗尽后的熔断时长 |
| `TRUSTED_SINGLE_SOURCES` | 空 | 可信单一来源白名单（逗号分隔域名）。空 = 单一来源一律不推送 |

> **V1.3 起没有「每日 Token / 每日调用次数 / 每日费用」上限。**
> 原来的 `AI_MAX_CALLS_PER_DAY`（60）和 `AI_MAX_TOKENS_PER_DAY`（150000）已彻底删除。
> 理由：它们只是记账数字，却会把整个 Job 判成失败——生产上表现为「跑满一轮就锁死到次日零点」。
> Token 与调用次数只用于监控（`AIRouter.usage_snapshot()`），不参与任何停止判断。
> 真正会停下来的只有：服务商返回余额不足 / 鉴权失败 / 限流 / 5xx、熔断器冷却窗口、
> 以及单轮候选数量上限。

## 证据状态

| 状态 | 含义 | 自动推送 |
|---|---|---|
| `OFFICIAL_CONFIRMED` | 官方渠道确认**同一件具体事件** | 是 |
| `MULTIPLE_INDEPENDENT_SOURCES` | 2 个以上**可识别域名的**独立来源 | 是 |
| `SINGLE_SOURCE` | 单一来源 | **默认否**，仅白名单域名可推，且必须标注「未经独立交叉验证」 |
| `UNVERIFIED` | 无证据 / 证据对不上 / 官方指向别的事件 | 否 |
| `CONFLICTING` | 来源说法冲突 | 否 |

证据由程序计算，模型自报的 `evidence_status`、`evidence_sources_count` 一律被覆盖。

补充规则（V1.1 第一批）：

- 官方确认要求主体 / 事件类型 / 关键数字 / 标题相关度四项同时对上；
  官方域名报道了**另一件事**时，该记录被剔除并降级为 `UNVERIFIED`。
- 无法识别身份的域名（UNKNOWN）**不计入**交叉印证，再多也最多算 1 个来源。
- 同一篇通稿被多家转载、同一家通讯社的多条稿，只算 1 个来源。
- 黑标 / 死亡 / 重伤 / 重病 / 违法 / 重大事故必须有官方确认或多源印证才发；
  模型自己写 `var_rating=黑标` 不能绕过这条。

## 足球领域边界

**Sports ≠ Football。** 综合体育媒体（Sky Sports / BBC / ESPN）发的 F1 稿子
仍然是 F1 稿子，不能因为「来源权威」就进足球推送流程。

领域判定由 `sport_scope.py` 在程序侧完成，三级取证：

1. **URL 路径**（`/f1/`、`/sport/football/`）或**足球专属域名**（`arsenal.com`）
2. **赛事 / 组织 / 技术术语**（`Grand Prix`、`Premier League`、`PGA`）—— 权重 2
3. **运动员 / 俱乐部名**（`Verstappen`、`Arsenal`）—— 权重 1

同一项目得分 ≥ 2 算检出。足球与其他项目**同时检出 → 判冲突并拒绝**，
不能凭标题里出现俱乐部名放行。什么都没检出 → `Unknown`，同样拒绝。

三道防线：

| 层 | 位置 | 行为 |
|---|---|---|
| 来源级 | `feed_registry.py` | 每个 feed 登记 `sport_category` / `source_scope`；未登记不采集；`mixed_sport` 必须逐条分类 |
| 采集级 | `bot._filter_items_by_sport()` | 综合体育源的非足球条目在入池前丢弃 |
| 推送级 | `bot._sport_gate()` | 突发与早报都校验，非 Football 一律拒绝（`OUT_OF_SCOPE_SPORT`） |

模型可以在输出里申报 `sport`，但那只作线索：**程序判定优先，申报成 Football 不改变结果**。

评级独立性：`source_class`（媒体权威度）、`evidence_status`（事实证据）、
`sport_category`（领域）三个维度分开存储。媒体知名度只影响评级**上限**，
不直接授予等级——只有一家一线权威媒体时最高 Tier 2，拿不到 Tier 1。

## 测试

```bash
python tests/run_all.py          # 全部（含真实 git 仓库测试，约 50s）
python tests/run_all.py --fast   # 跳过 git 测试，约 2s
python scripts/smoke_run.py      # 本地端到端冒烟
python scripts/smoke_run.py --quota   # 模拟配额耗尽
```

## 故障排查

先跑 `diagnose`，它会把三层问题一次说清：

1. **抓取层**：每个源的 HTTP 状态、是否走了降级；
2. **去重层**：候选里多少条已被处理、新闻池过去 24/48/72h 各有多少条；
3. **AI 层**：当日调用次数、错误次数、token、是否处于熔断。

常见日志：

| 日志 | 含义 |
|---|---|
| `[SKIP] NO_NEW_ARTICLE` | 没有新文章，未调用 AI（正常） |
| `[SKIP] MODEL_FAILED` | 模型全部失败，本轮暂停，候选已保留 |
| `[SKIP] EVIDENCE_NOT_PUSHABLE` | 证据不足，拒绝推送 |
| `[SKIP] MORNING_ALREADY_SENT` | 今日早报已发，需 `force` 补发 |
| `::warning title=AI Quota Exhausted::` | 配额耗尽，已熔断 |
| `::error title=State Commit Failed::` | state.json 没推回仓库，去重与新闻池会失效 |

## 状态文件

`state.json` 由 Actions 自动提交回仓库，包含：

- `processed_urls`：已推送 URL（去重）
- `news_pool`：24~72 小时新闻池（早报原料）
- `events`：投递状态机（DISCOVERED → VERIFIED → PENDING_DELIVERY → DELIVERED → COMMITTED）
- `ai_stats`：当日调用次数、错误次数、token
- `circuit_breakers`：熔断状态

**不要手工编辑**，格式损坏会导致去重记录全部失效（程序会直接拒绝启动）。

## 文档索引

| 文档 | 内容 |
|---|---|
| `AI_PROVIDER_REPORT.md` | 模型层设计、环境变量、熔断与预算 |
| `docs/REPO_HEALTH.md` | 仓库体积与 state.json 膨胀的实测数据、警戒线、升级路径 |
| `docs/reports/` | 各轮整改的执行报告（V1.2 第一~六批、V1.3 审计），保留「为什么这么改」的决策记录 |

## 发布流程（重要）

**不要用 GitHub 网页的「Add files via upload」**——它绕过 `.gitignore`，
2026-10-31 的 `__pycache__/bot.cpython-313.pyc` 就是这样被提交进去的。

正确做法：

```bash
cd D:/premier-league-bot          # 唯一有 .git 的工作副本
bash scripts/publish.sh -m "fix: 说清改了什么" bot.py tests/xxx.py
```

`publish.sh` 会强制做完三件事才允许提交：索引里没有 `__pycache__` / `*.pyc`、
快速测试全绿、只暂存你点名的文件（它**从不** `git add -A`）。
加 `--dry-run` 可先预览。

推送后 `verify` job 会自动跑一遍（`check_no_cache` + 快速测试 + 源码完整性），
结果见 Actions 页面。

## FIOS 开发仓扩展回归（隔离能力，不等于生产上线）

### 模块地图

七层生产工作流（现有生产链路）：

| 层 | 主要模块 | 状态 |
|---|---|---|
| L1 公开来源 | `feed_registry.py` / `source_graph.py` | 生产可用 |
| L2 采集调度 | `bot.py` / `state_store.py` | 生产可用 |
| L3 提取标准化 | `body_pipeline.py` / `entity_key.py` / `sport_scope.py` | 生产可用 |
| L4 验证与证据 | `claims.py` / `evidence.py`；开发仓 `fact_store.py` / `event_support_store.py` / `fact_history.py` | 生产为基础判定，P15 链路仅在隔离库 |
| L5 情报分析 | `event_aggregate.py` / `signals.py`；`signal_lab.py` | 隔离库，`NEED_MORE_DATA`，未接生产 |
| L6 编辑决策 | `editorial_queue.py` / `review_store.py` | 三端文案渲染，`PUBLISH_IMPLEMENTED=False` |
| L7 推送反馈 | `bot.py` Telegram 路径 | 仅 Telegram；无平台回执 |

FIOS 七大子系统（独立规划 / 隔离实现）：

| 子系统 | 开发仓对应 | 状态 |
|---|---|---|
| 1 公开情报采集 | `feed_registry.py` / `source_graph.py` | 有基础，未独立部署 |
| 2 AI 信息理解 | `claim_grain.py` / `entity_resolve.py` / `event_subject.py` | 有基础，未独立部署 |
| 3 证据核验 | `fact_store.py` / `event_evidence.py` / `event_support_store.py` | 隔离库完整 |
| 4 关系图谱 | `entities` / `relationships` 相关模块 | 部分：有效时间与证据绑定待补 |
| 5 多源信号融合 | `signal_lab.py` | 49 观测 / 4 点亮 / `NEED_MORE_DATA` |
| 6 概率预测 | `predictions` / `outcomes` / 评估协议 | 无样本外与校准，**不生成概率** |
| 7 决策预警 | 阈值与触发规格 | 未实测，未自动推送 |

### 测试入口

```bash
# 原入口（固定 36 模块，若要跳过真实 git 测试加 --fast）
python tests/run_all.py --fast

# 扩展入口（原模块 + PHASE-15—18，双轨，不改原入口语义）
python tests/run_all_extended.py --fast \
  --report-json fio-extended.json --report-md fio-extended.md \
  --previous-json <上一轮报告.json>
```

本地若无 `requests` / `google-genai`，把 `tools/ci_stub` 放到 `PYTHONPATH`
即可使用与 CI 相同的内存桩：

```bash
PYTHONPATH=tools/ci_stub:. python tests/run_all_extended.py --fast
```

当前基线（HEAD `0cd7b30`）：原入口 `1119/0F/0E/0S`；扩展入口 `1420/0F/0E/0S`，
其中 PHASE-15/16/17/18 = `189 / 21 / 52 / 39`（phase18 含 5 个失败注入补强）。
`phase01` 的 `148 = 3F + 1E` 是独立历史基线，未修、未删、未从分母移除。

### 一键回放

```bash
python tools/fio_roadmap/replay_all.py --workdir <隔离目录>
```

按依赖顺序执行：既有 Registry 只读校验 → E2E 回放 → Signal 观测 →
Registry 重建 → Query 回放 → 一致性校验；关键失败即停止，
记录源库/副本 SHA256、退出状态、只读与真实数据标识。
**回放成功不等于平台发布成功。**

### CI

`.github/workflows/fio-regression.yml` 在 push / PR / 手动触发时运行：
原入口 + 扩展回归、PHASE-15—18 覆盖检查、密钥扫描、报告 artifact。
权限为 `contents: read`；不使用仓库 secrets；不连生产库；不发布内容。

### 边界

- 开发仓完成 ≠ 生产上线：`D:/premier-league-bot` 严格只读，
  `schema.py` 未改，DEF-10 主键迁移需专项授权，未执行 DDL。
- 没有真实平台凭证或送达回执；`PUBLISH_IMPLEMENTED=False`；
  发送尝试不等于送达。
- `NEED_MORE_DATA` 不得写成可发布/已校准；无样本外结果不生成概率。
- 历史失败记录见 `PHASE15_DEFECT_REPAIR_LOG.txt` 与本仓库各阶段报告。
