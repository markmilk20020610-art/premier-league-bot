# 越位情报局 · 小红书数据模块 V1 · 第二阶段实施设计（修订版）

> 阶段性质：**只读设计**。本文件不含任何真实笔记数据、账号数据、快照或分析结论。
> 基线：`D:\yuewei-intelligence-dev` @ `ddadd13`
> 未创建任何仓库、未修改任何代码、未执行 push / merge / deploy、未接触 Secrets。

---

## 零、三条前置事实（先于设计，必须知道）

**事实 1：当前仓库是 public。** GitHub API 实测 `visibility=public`、`private=false`、`size=4635 KB`。因此真实台账、账号数据、快照、分析报告**一律不得进入本仓库**。

**事实 2：`state.json` 里已经有笔记全文，且每轮提交公开。**
实测 `state.json` 的 `morning_delivery.pending_text` 长度 **2629 字符**，`'小红书笔记' in pending_text == True`。
→ 含义：**笔记正文本身已经是公开的**。私有仓库保护的不是正文，而是「表现数据 + 分析结论 + 策略判断」——也就是真正有竞争价值的部分。
→ 推论：如果连正文也不想公开，那是另一个问题（要改 state 结构，属于生产改动），不在本阶段范围。本设计不解决它，但要让你知道它存在。

**事实 3：账号为 GitHub Free（`plan=None`），6 个公开仓库，0 个私有仓库。**
免费额度口径（[GitHub 官方计费文档](https://docs.github.com/en/billing/managing-billing-for-github-actions/about-billing-for-github-actions)）：私有仓库 **2,000 Actions 分钟/月**，公开仓库不限量。本设计**不使用任何 Actions**，消耗为 0。

---

## 一、A. 修订后的目录结构

### 1.1 公开仓库 `premier-league-bot`（只放代码与合成样本）

```
xiaohongshu/
  __init__.py
  schema.py              # 字段定义、枚举、校验器（纯逻辑）
  store.py               # JSONL 读写，路径由调用方注入，不内置真实路径
  ingest.py              # 手动 / CSV / 截图抄录 三种录入
  analytics.py           # 指标计算（纯函数，无 IO）
  report.py              # Markdown + JSON 渲染
  guard.py               # 提交前自检：公开仓库内不得出现真实数据
schemas/
  xhs_note.v1.json
  xhs_snapshot.v1.json
  xhs_account.v1.json
templates/
  notes_template.csv           # 空表头模板
  snapshots_template.csv
scripts/
  xhs_ingest.py                # CLI：录入
  xhs_analyze.py               # CLI：分析 + 出报告
  xhs_check_public_safe.py     # 提交前扫描：仓库里有没有真实数据
tests/
  test_xhs_schema.py
  test_xhs_analytics.py
  test_xhs_ingest.py
  test_xhs_guard.py
  fixtures/
    synthetic_notes.jsonl      # 合成数据，首行标注 _synthetic: true
    synthetic_snapshots.jsonl
docs/reports/
  DESIGN_V23_XHS_DATA_STORAGE.md   # 本文件
```

**`.gitignore` 追加（公开仓库）：**

```
# 小红书真实数据一律不进公开仓库
data/
reports/xhs/
inbox/
*.xhs-real.*
```

### 1.2 私有仓库 `premier-league-bot-data`（尚未创建）

```
data/
  notes/
    2026-11.jsonl          # 按月分片，append-only
  snapshots/
    2026-11.jsonl
  account/
    2026-11.jsonl
reports/
  2026-11-09.md
  2026-11-09.json
meta/
  ingest_log.jsonl         # 每次导入的审计日志
  schema_version.txt
inbox/
  raw/                     # 原始 CSV；截图本身 .gitignore（体积 + 隐私）
README.md
.gitignore                 # inbox/raw/*.png|jpg
```

**私有仓库不设任何 workflow** → 不消耗 Actions 分钟，也没有任何自动化写入路径。

---

## 二、B. 数据字段定义

### 2.1 note 记录（台账，一条笔记一行）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `internal_note_id` | string | 是 | `n` + 16 位 hex。**内部主键，任何场景不得当作平台 ID 展示或引用** |
| `platform_note_id` | string \| null | 否 | 小红书平台笔记 ID。未发布必须为 `null` |
| `note_url` | string \| null | 否 | 笔记链接。未发布必须为 `null` |
| `publication_status` | enum | 是 | `DRAFT` / `SCHEDULED` / `PUBLISHED` / `DELETED` / `UNKNOWN` |
| `published_at` | ISO8601 \| null | 条件 | `PUBLISHED` 时必填；其余状态必须为 `null` |
| `created_at` | ISO8601 | 是 | 台账创建时刻 |
| `updated_at` | ISO8601 | 是 | 最近修改时刻 |
| `title` | string | 是 | 笔记标题 |
| `content_type` | enum | 是 | 复用 `content_type.py` 的 9 类 |
| `primary_keyword` | string \| null | 否 | `null` = 未生成，**不是空字符串** |
| `long_tail_keywords` | list[str] \| null | 否 | 3–8 个；`null` 表示未生成，`[]` 表示生成了但为空（视为异常） |
| `related_keywords` | list[str] \| null | 否 | |
| `search_intent` | string \| null | 否 | |
| `keyword_placement` | string \| null | 否 | |
| `keyword_rationale` | string \| null | 否 | |
| `hashtags` | list[str] \| null | 否 | 话题标签，与长尾关键词**分开存** |
| `source_event_ids` | list[str] | 否 | 关联的足球事件 ID |
| `schema_version` | int | 是 | 当前 `1` |

**校验规则（硬性）：**
- `publication_status == PUBLISHED` 且 `published_at is None` → **拒绝写入**
- `publication_status != PUBLISHED` 且 `published_at is not None` → **拒绝写入**
- `internal_note_id` 重复 → 拒绝
- `long_tail_keywords` 存在时长度必须 3–8

### 2.2 snapshot 记录（每次采集一行，永不覆盖）

| 字段 | 类型 | 说明 |
|---|---|---|
| `snapshot_id` | string | `s` + 16 hex |
| `internal_note_id` | string | 外键，必须已存在于 notes |
| `data_capture_time` | ISO8601 | 采集时刻 |
| `note_age_hours` | float | 计算值 = `data_capture_time − published_at`，必须 ≥ 0 |
| `impressions` | int \| null | 曝光量 |
| `views` | int \| null | 阅读量 |
| `likes` | int \| null | |
| `comments` | int \| null | |
| `saves` | int \| null | |
| `shares` | int \| null | |
| `follows` | int \| null | 本笔记带来的涨粉 |
| `profile_visits` | int \| null | 主页访问 |
| `traffic_sources` | object \| null | `{"推荐": n, "搜索": n, ...}`，平台提供时才填 |
| `actual_search_terms` | list \| null | 平台提供时才填 |
| `source` | enum | `MANUAL` / `CSV` / `SCREENSHOT` / `PLATFORM_EXPORT` |
| `raw_ref` | string \| null | 原始文件名（**不含内容**） |

**关键设计：比率不落库。** `cover_ctr`、`like_rate` 等一律在分析时算。理由：落库会产生两份真相，且分母口径一变全部失效。

### 2.3 account 记录

`capture_time`、`followers`、`follower_delta`、`impressions`、`profile_visits`、`source`

### 2.4 四条不可违反的数据纪律

1. **`null` ≠ `0`。** 缺失必须是 `null`；报告必须单列「缺失项」。任何把缺失写成 0 的实现视为缺陷。
2. **未发布不计入已发布统计。** 所有「已发布」口径 = `publication_status == PUBLISHED`。`DRAFT` / `SCHEDULED` 一律排除，且报告里单独列出草稿数量。
3. **`internal_note_id` 不得冒充平台 ID。** 报告中若展示编号，必须显式写「内部编号」。
4. **append-only。** 已写入的 JSONL 行永不修改；纠错靠新增 `correction_of` 记录。

---

## 三、C. 数据存储方案对比

### 3.1 五种方案

| 方案 | 免费额度 | 写入方式 | 备份/恢复 | 判定 |
|---|---|---|---|---|
| **① 私有仓库 + JSONL 提交** | 私有仓库不限量；Actions 2,000 分钟/月（本方案不用） | 本地 `git push`（PAT/SSH） | 每次 commit 即快照；`clone` = 全量备份；`git revert` 可回滚 | **推荐** |
| ② 私有仓库 + Release 附件 | 附件不占 git 历史 | 需调 API 上传 | 可下载但不可 diff | 备选 |
| ③ Git LFS | 1 GB 存储 + 1 GB/月流量 | 同 git | 同 git，但迁移麻烦 | 不必要（纯文本很小） |
| ④ 本地 + 手动备份 | 零成本 | 直接写文件 | 靠人工，易漏 | **作为第二备份，不作主存储** |
| ⑤ 外部免费数据库 | 各家不同 | SDK + 密钥 | 依赖第三方 | 违反「不增加外部服务」约束 |

### 3.2 体积测算（决定方案可行性）

| 项 | 单条大小 | 频率 | 年增量 |
|---|---|---|---|
| note 记录 | ≈ 500 B | 365 条/年 | 180 KB |
| snapshot 记录 | ≈ 400 B | 每篇 4 次（D1/D3/D7/D30） | 580 KB |
| account 记录 | ≈ 200 B | 每日 1 条 | 73 KB |
| 报告 md + json | ≈ 28 KB | 每周 1 份 | 1.5 MB |
| **合计** | | | **≈ 2.3 MB/年** |

10 年 ≈ 23 MB。远低于任何限制，**Git LFS 无必要**。

### 3.3 GitHub Actions 权限评估

| 问题 | 结论 |
|---|---|
| 私有仓库能否跑 Actions | 能，免费 2,000 分钟/月 |
| 本方案是否需要 Actions | **不需要**。私有仓库不设 workflow，消耗 0 |
| 若将来要跑定时分析 | 每天 1 次 ≈ 1 分钟 → 30 分钟/月，额度充足 |
| 跨仓库写入需要什么 | fine-grained PAT（仅 `contents:write`，仅该仓库）。**本方案不需要**，因为台账在本地生成 |
| `GITHUB_TOKEN` 能否跨仓库 | **不能**。它只对当前仓库有效，这是本方案刻意规避 PAT 的原因 |

### 3.4 为什么不用 Actions 写数据（重要设计决策）

生产仓库的 workflow 若要写私有数据仓库，必须注入跨仓库 PAT → 那就是「新增 Secret」。而本轮约束明确要求**不接触 Secrets**。因此：

> **数据写入完全在本地完成，生产链路零改动、零新增密钥。**

这同时消除了「生产任务因数据仓库故障而变红」这个新的失败点。

---

## 四、D. 数据写入与读取流程

### 4.1 写入（全部在本地执行）

```
① 采集
   手动填 CSV  ─┐
   创作中心截图抄录 ─┼→ inbox/raw/*.csv
   平台导出 CSV ─┘
        ↓
② 校验  xhs_ingest.py --type snapshot --file inbox/raw/x.csv --source CSV
   · 字段类型 / 枚举 / 日期格式
   · note_age_hours ≥ 0
   · internal_note_id 必须已存在
        ↓
③ 幂等  key = (internal_note_id, data_capture_time, source)
   已存在 → 跳过，计入 skipped
        ↓
④ 追加  data/snapshots/2026-11.jsonl  (append, flush, fsync)
        ↓
⑤ 留痕  meta/ingest_log.jsonl
   {ts, type, file, source, added, skipped, errors[]}
        ↓
⑥ 提交  git add -A && git commit -m "data: snapshots 2026-11-09" && git push
   （人工确认后才执行；永不 force）
```

### 4.2 读取（全部在本地执行）

```
xhs_analyze.py --from 2026-11-01 --to 2026-11-30 --out reports/
        ↓
读 notes + snapshots（按月分片，只读所需区间）
        ↓
过滤 publication_status == PUBLISHED（草稿单独计数，不进统计）
        ↓
按 internal_note_id 分组
        ↓
每篇取快照：默认「最新」；跨笔记比较时按 note_age 分桶
        ↓
计算指标（分子、分母、来源三者一起保留）
        ↓
渲染 reports/YYYY-MM-DD.md + .json
```

### 4.3 三种合规数据输入方式（对应决策 6）

| 方式 | 适用 | 局限 |
|---|---|---|
| 手动录入 CSV | 最稳，字段可控 | 慢 |
| 截图抄录（人眼看图填表） | 平台只给图时 | 易抄错，需二次核对 |
| 平台导出 CSV（若后台提供） | 最省力 | **是否提供需你在后台确认，不假设存在** |

**明确不做的**：不自动登录、不绕过验证、不爬取网页、不假设创作中心 API 已开放。

---

## 五、E. 失败恢复方案

| 失败场景 | 检测方式 | 恢复动作 |
|---|---|---|
| JSONL 末行写坏（进程被杀） | 读取时 `json.loads` 失败 | `xhs_ingest.py --repair`：备份原文件为 `.corrupt-<ts>`，截断到最后一条可解析行 |
| 重复导入 | 幂等键 | 自动跳过，日志记 `skipped` |
| `git push` 失败 | 退出码非 0 | 本地 commit 保留，重试；**永不 force push** |
| 私有仓库误删/损坏 | 定期核对 | 本地 `git clone --mirror` + 每周 `git bundle` 到第二目录 |
| 写错数据 | 分析结果异常 | append-only 结构上不可能覆盖；新增 `correction_of` 记录，原记录保留 |
| 平台改版导致指标突变 | 同指标跨期突变 | snapshot 存 `source` + `raw_ref`，可定位是哪一批导入出的问题 |
| 私有仓库被误设为 public | 每日检查 | 见 §7.3 的可见性守卫 |

**三条铁律：**
1. 永不 `git push --force`
2. 永不重写已提交的 JSONL
3. 每次导入前打本地 tag `backup-<ts>`（可选，便于回滚）

---

## 六、F. 3000 token 输出测试方案（不改生产配置）

前提：`AI_MAX_TOKENS_SUMMARY` 保持 **3000**，不动 `scanner.yml` 的 env。

### 测试 1：零成本预算估算（先做）

- 实现 `--dry-run`：只构造 prompt，调 `ai_provider.estimate_tokens()`，**不调用模型**
- 输出：输入 token、剩余输出预算、现有字段预估占用、新增 6 字段预估占用
- 成本：0
- 验收：能对任意一天的素材给出预算报告；预估方法可复算

### 测试 2：零成本截断路径验证（必做）

- 取已有输出（真实或构造），截断到 50% / 80% / 95%
- 验证链路：`_call_model` → `PARSE_ERROR` → `_skip("MODEL_FAILED")`
- **关键断言：截断的 JSON 绝不进入 `validate_summary`，更不进入推送**
- 成本：0
- 验收：三种截断长度都返回失败，且**不产生任何 Telegram 调用**

### 测试 3：真实调用实测（需批准，消耗额度）

- 取 N=20 组历史素材回放，每组跑一次 `generate_summary`
- 记录：`finish_reason`、输出 token、JSON 可解析性、新字段齐全度
- 统计 P50 / P95 / 最大值
- **判定阈值：P95 > 2850 → 判定有截断风险**
- 成本估算：20 次 × 约 3000 输出 token ≈ 6 万输出 token

### 测试 4：极端构造（可选）

- 手工构造「素材最多 + 5 条事件 + 长正文」的极端 prompt，跑 3 次
- 看是否截断、截断点在哪

### 阶段门槛

| 门槛 | 要求 |
|---|---|
| 允许改 prompt 之前 | 测试 1 + 测试 2 全绿 |
| 允许上线之前 | 测试 3 的 P95 ≤ 2850 |
| 若超标 | 优先压缩 `cover_blueprint` / `image_prompt`，**不提额** |

---

## 七、G. 分阶段开发任务与验收标准

### Phase 2.1 字段与存储层（纯新增，零生产风险）

**交付**：`schemas/*.json`、`xiaohongshu/schema.py`、`store.py`、`guard.py`、对应测试

**验收**：
- 合成数据写入 → 读出，往返逐字段一致
- 非法记录被拒且报「行号 + 字段名」：缺 `internal_note_id`、`publication_status` 非法、`PUBLISHED` 但 `published_at` 为空
- `null` 不被写成 `0`（专项断言）
- `python tests/run_all.py --fast` 全绿

### Phase 2.2 采集入口

**交付**：`ingest.py`、`scripts/xhs_ingest.py`、两份 CSV 模板

**验收**：
- 同一 CSV 导入两次 → 第二次 `added=0, skipped=n`
- 缺列 → 报错定位到行号 + 列名
- 空单元格 → 存 `null`
- `meta/ingest_log.jsonl` 每次都有完整记录
- 末行损坏 → `--repair` 能修复且原文件有备份

### Phase 2.3 分析与报告

**交付**：`analytics.py`、`report.py`、`scripts/xhs_analyze.py`

**验收**：
- 固定 fixture 跑两次 → md/json **逐字节一致**（可复现）
- 每个比率都带 `numerator` / `denominator` / `source`
- `n < 5` → 该结论标 `confidence: "insufficient"`
- `DRAFT` 笔记不出现在任何「已发布」统计中（专项断言）
- 跨 `note_age` 桶比较 → 标 `age_mismatch: true`
- 缺失字段在报告「缺失项」章节逐条列出

### Phase 2.4 关键词模块（需批准，改 `bot.py` prompt）

**前置**：F 的测试 1 + 测试 2 通过

**交付**：prompt 6 字段 + 【关键词规则】7 条、卡片【搜索优化】区块、`schema.py` 软校验

**验收**：
- 新字段缺失只 `::warning`，**不拒稿**
- 旧 1119 个测试全绿
- 测试 3 的 P95 ≤ 2850
- 卡片分段数变化有记录（1 段 → 2 段需说明）

### Phase 2.5 台账自动化（可选，需批准）

**交付**：从 `state.json` 或 Telegram 导出自动建 note 记录

**验收**：
- 重复运行不重复建
- 解析失败降级为人工录入，不静默丢数据

---

## 八、H. 需要用户批准的具体权限与操作

| # | 事项 | 为什么需要 | 风险/代价 |
|---|---|---|---|
| 1 | 创建私有仓库 `premier-league-bot-data` | 数据落点 | 需你手动创建，或授权我调用 API 创建 |
| 2 | 生成 fine-grained PAT（`contents:write`，仅该仓库，建议 90 天） | 本地 push | 令牌只存本地，**不进仓库、不进 Actions** |
| 3 | 允许修改 `bot.py` 的 prompt（Phase 2.4） | 关键词模块 | 影响生产早报 |
| 4 | 允许 20 次真实模型调用（Phase 2.4 前置） | 长度验证 | 消耗约 6 万输出 token |
| 5 | 确认本地数据目录位置 | 私有仓库 clone 在哪 | 建议 `D:\xhs-data`，**不要放在 `D:\英超` 或 `D:\premier-league-bot` 下** |
| 6 | 允许公开仓库提交合成 fixture | 测试需要样本 | 必须首行标 `_synthetic: true` |
| 7 | 允许把本设计文档提交到公开仓库 | 本次产物 | 文档不含任何真实数据 |

**明确不需要的**：GitHub Secrets、Webhook、cron-job.org、Cloudflare Worker、`scanner.yml` 的 env 变更、生产目录任何改动。

---

## 九、与第一阶段方案的差异摘要

| 项 | 第一阶段 | 本修订版 | 原因 |
|---|---|---|---|
| 存储位置 | 建议进当前仓库 | 私有仓库 | 决策 1：仓库是 public |
| 编号命名 | `note_id` | `internal_note_id` + `platform_note_id` | 决策 3：不冒充平台 ID |
| 发布状态 | 未涉及 | 5 态 + `published_at` | 决策 4：草稿不计入统计 |
| token | 建议提到 3500 | 维持 3000 + 测试方案 | 决策 5 |
| 数据输入 | 主要靠 CSV | 手动 / CSV / 截图三条 | 决策 6：不假设官方 API |
| 写入路径 | 生产链路挂载 | **完全本地，生产零改动** | 决策 8：不接触 Secrets |
| 快照 | append | append + 幂等键 + repair | 决策 7 |
