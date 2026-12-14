# 越位情报局 · 小红书关键词与分析模块 V1 · 第一阶段审计报告

> 审计对象：`D:\yuewei-intelligence-dev` @ `ddadd13`（分支 `feat/v1.0-review-privacy`，已合并进 main `d7e03d0`）
> 生产目录 `D:\premier-league-bot`：**未访问、未修改**
> 审计纪律：**本阶段只读**。未修改任何 `.py`、未改 workflow、未提交、未推送、未部署。
> 数据来源：当前工作区真实文件 + `state.json` 真实内容 + `requirements.txt` 真实依赖

---

## 零、六条硬结论

1. **小红书内容生成只有「早报」一条完整链路。** 突发扫描链路（A/B/C 三稿）虽然也叫「文案」，但它是**单条新闻的三版改写**，不是完整笔记，也没有 `note_title` / `hook` / `tags` 这套笔记结构。两个能力不能混为一谈。

2. **`note_id` 在整个仓库里不存在。** 全仓 grep `note_id` 命中 **0**。笔记发出去之后，程序侧没有任何办法指回「这是哪一篇」。

3. **笔记正文实际上会被丢掉。** 早报全文只活在 `state["morning_delivery"]["pending_text"]` 里，而 `_morning_delivery_record()`（`bot.py:3608`）在**跨天时整份作废重建**。也就是说：今天推出去的笔记，明天就查不到了。突发链路的 `event["pending_text"]` 同理，记录被 `_prune_events(keep=200)` 挤掉后正文一起消失。

4. **关键词字段一个都没有。** 现有只有 `tags`（6–8 个 `#` 话题标签，`bot.py:3138`），没有 `primary_keyword` / `long_tail_keywords` / `related_keywords` / `search_intent` / `keyword_placement` / `keyword_rationale`。而且 prompt 里**没有任何一句**要求模型考虑搜索行为——现在的 `tags` 是「话题」不是「搜索词」。

5. **完全没有分析能力。** 无 `analytics` 模块、无 `data/` 目录、无 `pandas`/`openpyxl`（`requirements.txt` 只有 `google-genai==2.34.0` + `requests==2.34.2`）。也没有任何粉丝数 / 曝光 / 阅读 / 互动字段。

6. **`content_type` 有，但只走到内存里就断了。** `content_type.py` 的 9 类分类可用，早报事件条目也会带 `content_type`（`bot.py:2837-2842`），但它**不写进 `state.json`**，更不进任何笔记记录。要做「不同内容类型横向比较」，必须先把这一项落盘。

---

## 一、现有功能与文件位置清单

### 1.1 小红书内容生成

| 能力 | 位置 | 说明 |
|---|---|---|
| 早报笔记生成（完整笔记） | `bot.py:3081` `build_summary_prompt()` | 唯一产出 `note_title`/`hook`/`body`/`tags` 的提示词 |
| 早报模型调用 | `bot.py:3164` `evaluate_summary()` | 走 `_call_model("generate_summary", …)` |
| 突发文案（A/B/C 三稿） | `bot.py:2553` `evaluate_with_gemini()` | prompt 见 `bot.py:2607-2660`；`draft_a/b/c` 是**单条新闻的三版改写** |
| 小红书文风标准 | `bot.py:3131-3139` | 只作用于早报；≤20 字标题、600–900 字正文、6–8 个标签 |
| 封面体系 | `bot.py:3157-3159` | 只有 `cover_blueprint`（自由文本）+ `banner_overlay_text`（≤8 字） |
| 内容类型分类 | `content_type.py:297` `classify()` | 9 类：`BREAKING_NEWS`/`COMPETITIVE_NEWS`/`CLUB_GOVERNANCE`/`FINANCIAL_NEWS`/`DISCIPLINARY_NEWS`/`TRANSFER_NEWS`/`PROMOTION`/`GOSSIP`/`OTHER` |

### 1.2 Telegram 推送模板

| 能力 | 位置 |
|---|---|
| 早报卡片（含小红书全文） | `bot.py:3171` `_build_summary_card()` |
| 突发卡片 · 常规版 | `bot.py:4363-4375` |
| 突发卡片 · 黑标严肃版 | `bot.py:4350-4358` |
| 分段（4000 字符） | `bot.py:296` `_split_html()` |
| 发送 + 分段记账 | `bot.py:412` `send_telegram_ex()` / `bot.py:375` `_post_telegram_once()` |
| 分段账本 | `state_store.py:845` `record_chunks()` / `:858` `delivery_summary()` |
| 早报投递与断点续传 | `bot.py:3628` `_deliver_morning()` / `:3608` `_morning_delivery_record()` |
| 早报日期锁 | `bot.py:3716` `_lock_morning_sent()` |

### 1.3 AI 提示词与数据结构

| 能力 | 位置 | 输出字段数 |
|---|---|---|
| 早报 prompt | `bot.py:3081-3161` | 12 个顶层字段 |
| 早报 Schema 校验 | `schema.py:119` `validate_summary()` | 白名单式必填检查（`schema.py:138-149`） |
| 突发 prompt | `bot.py:2553-2661` | 16 个顶层字段 |
| 突发 Schema 校验 | `schema.py:63` `validate_scan()` | |
| 统一模型入口 | `bot.py:2670` `_call_model()` → `ai_provider.py` | |
| token 上限 | `ai_provider.py:170-172` | `generate_summary` = **3000**、`analyze_news` = **2200** |

### 1.4 字段现状对照

| 需求字段 | 现状 | 位置 / 备注 |
|---|---|---|
| `note_id` | ❌ 不存在 | 全仓 0 命中 |
| `content_type` | ⚠️ 有，但未落盘 | `content_type.py`；`bot.py:2837` 只带进内存 |
| `primary_keyword` | ❌ 不存在 | |
| `long_tail_keywords` | ❌ 不存在 | |
| `related_keywords` | ❌ 不存在 | |
| `search_intent` | ❌ 不存在 | |
| `keyword_placement` | ❌ 不存在 | |
| `keyword_rationale` | ❌ 不存在 | |
| `hashtags` | ⚠️ 等价物是 `tags` | `bot.py:3138`、`:3151` |
| `title` | ✅ `note_title` | `bot.py:3148` |
| `publish_time` | ⚠️ 只有日期锁 | `last_morning_report_date`（`YYYY-MM-DD`，无时分） |
| 曝光 / 阅读 / 点赞 / 收藏 / 分享 / 涨粉 | ❌ 全部不存在 | |

### 1.5 历史内容与表现数据存储

**结论：没有任何笔记级存储。**

`state.json` 真实顶层字段（实测，176 KB）：

```
schema_version, processed_urls, news_pool, last_morning_report_date,
last_summary_sent_at, events, s_overflow, morning_delivery,
ai_stats, circuit_breakers, last_scan_at
```

- `events`（50 条）存的是**去重与投递状态**，字段为：
  `event_id / event_fingerprint / evidence_url / evidence_refs / article_title / evidence_status / delivery_status / telegram_message_id / attempts / last_error / next_retry_at / chunks / pending_text / title / created_at / updated_at`
  → **不含 `note_title` / `body` / `tags` / 关键词**。
- `morning_delivery` 存当日分段账本，`pending_text` 里确实有完整卡片原文，但 `_morning_delivery_record()`（`bot.py:3614-3625`）**跨天即作废重建**。
- `run_telemetry.log` 只有运行级遥测（`status` / `run_mode` / `pool_size`），无内容级数据。

### 1.6 可扩展的数据分析基础

**没有现成分析模块**，但有三块现成基建可以直接复用：

| 基建 | 位置 | 可复用点 |
|---|---|---|
| 原子写 + 隐私守卫 | `state_store.py:550` `save_state_atomic()` | 写盘前 `public_review_violations()` 硬阻断 |
| 语义合并 | `scripts/merge_state.py` | 多端并发写同一份 JSON 时的冲突裁决 |
| CLI 脚本模式 | `scripts/replay_real_data.py` / `compare_before_after.py` / `confusion_matrix.py` | 「读数据 → 算指标 → 出报告」的既有形态 |
| 判定引擎模式 | `evidence.py` | 纯函数 + 结构化 verdict，无副作用 |

---

## 二、现有数据流图

```
┌──────────────────────── 早报链路（唯一完整笔记）────────────────────────┐
│                                                                          │
│  RSS 抓取 / state 新闻池                                                  │
│      ↓  _pool_for_morning()            bot.py:1136                       │
│  24h 素材池                                                               │
│      ↓  _build_morning_events()        bot.py:2761   ← 逐条证据核验        │
│  已验证事件 [E01..E05]（含 content_type，仅内存）                          │
│      ↓  _build_verified_blob() / _morning_event_blob()                   │
│      │  bot.py:2894 / :3016                                              │
│  prompt 素材清单                                                          │
│      ↓  build_summary_prompt()         bot.py:3081   ← 小红书文风标准      │
│      ↓  evaluate_summary()             bot.py:3164                       │
│      ↓  _call_model("generate_summary")  max_tokens=3000                 │
│  模型 JSON（note_title/hook/body/tags/cover_blueprint/…）                  │
│      ↓  _attach_summary_evidence()     bot.py:3038   ← event_id 换真证据  │
│      ↓  validate_summary()             schema.py:119                     │
│  _build_summary_card()                 bot.py:3171                       │
│      ↓  _deliver_morning()             bot.py:3628                       │
│      ↓  _split_html(4000) → send_telegram_ex()                           │
│  Telegram 群                                                             │
│      ↓                                                                   │
│  state["morning_delivery"]（pending_text 含全文，**跨天作废**）             │
│                                                                          │
└──────────────────────────────────────────────────────────────────────────┘

┌────────────────── 突发链路（单条新闻 A/B/C 三稿）──────────────────┐
│  run_scan_mode()  bot.py:4088                                      │
│    → evaluate_with_gemini()  bot.py:2553   max_tokens=2200         │
│    → _finalize_result()      bot.py:3271   ← 程序侧重算证据          │
│    → validate_scan()         schema.py:63                          │
│    → 卡片组装                bot.py:4350-4375                       │
│    → _deliver_card()         bot.py:4019                           │
│    → state["events"][eid]（**无正文**，仅 chunks 哈希 + pending_text）│
└────────────────────────────────────────────────────────────────────┘

┌──────────────── 当前完全缺失的闭环（本次要补的部分）────────────────┐
│                                                                    │
│  笔记 → note_id 台账 → 人工发布 → 数据采集 → 分析 → 策略反馈          │
│    ↑            ↑              ↑         ↑        ↑         ↑       │
│   ✗            ✗              ✗         ✗        ✗         ✗       │
│                                                                    │
└────────────────────────────────────────────────────────────────────┘
```

---

## 三、需要修改的文件清单

### 3.1 必须修改（关键词模块）

| 文件 | 位置 | 改什么 | 风险 |
|---|---|---|---|
| `bot.py` | `build_summary_prompt()` 3081-3161 | 输出 JSON 加 6 个关键词字段 + 新增【关键词规则】段落（7 条约束） | **中**：输出变长，可能撞 3000 token 上限 |
| `bot.py` | `_build_summary_card()` 3171-3223 | 在「小红书笔记」段后插入【搜索优化】区块 | **中**：卡片变长，可能由 1 段变 2 段 |
| `schema.py` | `validate_summary()` 138-149 | 新字段校验（建议**软校验**，见 §5.3） | **高**：设成硬必填会让早报在模型偶发缺字段时整篇被拒 |

### 3.2 必须新增（台账与分析）

| 文件 | 作用 |
|---|---|
| `note_store.py` | 笔记台账读写（append-only JSONL） |
| `xiaohongshu_analytics.py` | 纯函数分析库（无网络、无第三方依赖） |
| `scripts/xhs_analytics.py` | CLI：读数据 → 出 Markdown + JSON 报告 |
| `tests/test_note_store.py` | 台账单测 |
| `tests/test_xhs_analytics.py` | 指标计算单测（比率分母、缺失值、样本量） |

### 3.3 需要挂载（少量改动）

| 文件 | 位置 | 改什么 |
|---|---|---|
| `bot.py` | `run_morning_mode()` 3977-3984 | 早报送达后写一条 note 记录（`_lock_morning_sent` 之后） |
| `tests/run_all.py` | `MODULES` 列表 | 注册两个新测试模块 |

### 3.4 明确不动

- `state_store.py`：**不改 `SCHEMA_VERSION`**，不动 `_default_state()`
- `scripts/merge_state.py`：不动语义合并逻辑
- `ai_provider.py` / `evidence.py` / `content_type.py`：不动
- `.github/workflows/*`、Secrets、Webhook、cron-job.org、Cloudflare Worker：不动
- 生产目录 `D:\premier-league-bot`：不碰

---

## 四、数据存储建议

### 4.1 核心决策：**不要塞进 `state.json`**

理由（三条，都是硬理由）：

1. **`state.json` 每 5 分钟被 `commit_state.sh` 推回仓库一次**。加新顶层字段会让每次提交都带上笔记数据，仓库体积线性膨胀（当前已 176 KB）。
2. **`merge_state.py` 会对 `state.json` 做语义合并**。它按已知字段设计合并规则（`news_pool` / `focus` / `morning_delivery` / `events`），塞进未知顶层字段后只能靠「本地为准」的兜底，多端并发时会丢数据。
3. **`save_state_atomic()` 落盘前跑 `public_review_violations()`**。笔记正文是公开内容，理论上不违规，但把大量新结构放进同一个被隐私守卫扫描的对象里，是在给守卫增加无谓的误判面。

### 4.2 建议的目录结构

```
notes/
  xhs_notes.jsonl              # 笔记台账，append-only，一行一条
data/
  xhs/
    snapshots/
      2026-11-09.jsonl         # 采集快照，一行一条 note 快照
    account/
      2026-11-09.json          # 账号级指标
reports/
  xhs/
    2026-11-09.md              # 人类可读报告
    2026-11-09.json            # 结构化报告
```

### 4.3 关键设计约束

| 约束 | 做法 |
|---|---|
| **同一条笔记多次采集** | `snapshots/*.jsonl` 一行一条快照，靠 `note_id` + `data_capture_time` 区分；**永不覆盖** |
| **缺失数据不编造** | 字段缺失一律写 `null`，并在报告里单列「缺失项」；`None` 与 `0` 严格区分 |
| **note_id 生成** | `"n" + secrets.token_hex(8)`（沿用 `review_store.new_review_public_id()` 的思路）。**不用标题哈希**——标题常被人工改 |
| **比率必须可追溯** | 内部存 `{"numerator": a, "denominator": b, "source": "..."}`，渲染时才转百分比 |
| **不覆盖历史** | 所有写入都是 append；修正错误靠新增一条 `correction_of` 记录 |

### 4.4 需要你拍板的一点

**这些数据要不要进 Git 仓库？**

- 进仓库：Actions 无状态，不落仓库就丢；但需要新增一条独立的提交路径（现有 `commit_state.sh` 只 `add state.json`）。
- 不进仓库：只能本地跑，`data/` 加进 `.gitignore`，分析全在本地做。

我倾向**进仓库**（量可控：一行 JSONL 约 400 字节，一年 365 篇 ≈ 150 KB），但需要你确认，因为它会改变仓库的提交节奏。

---

## 五、最小改造方案

### 5.1 关键词模块（改 3 处）

**① `build_summary_prompt()` 加字段与规则**

在 `bot.py:3139`（文风标准末尾）之后插入：

```
【关键词规则（搜索优先，不做流量话术）】
1. 关键词必须来自本篇笔记的真实内容，不得为了搜索量硬塞无关词。
2. 优先采用「具体问题 / 具体场景 / 具体搜索需求」，不要用「英超资讯」这类泛词。
3. 核心关键词必须自然出现在 note_title 或正文第一段。
4. 长尾关键词必须自然融入正文，不许罗列堆砌。
5. 话题标签（tags）独立生成，不等于长尾关键词。
6. 严禁声称任何搜索词的搜索量、热度、竞争度——你没有这些数据。
7. 每篇必须按当期选题重新生成，不许套用固定模板。
```

输出 JSON 增加：

```json
"primary_keyword": "核心关键词（1 个，≤10 字）",
"long_tail_keywords": ["长尾关键词", "…3-8 个"],
"related_keywords": ["相关关键词", "…2-5 个"],
"search_intent": "搜索意图（信息型/导航型/交易型 + 一句话说明）",
"keyword_placement": "关键词布局说明（哪个词放标题、哪个词放第几节）",
"keyword_rationale": "选择理由（为什么是这些词，基于本篇内容）"
```

**② `_build_summary_card()` 加区块**

在 `bot.py:3218`（`【话题标签】` 之后、分隔线之前）插入第六阶段要求的【搜索优化】六行。

**③ `schema.py` 加**软**校验**

```python
# 软校验：缺失只告警，不拒稿。理由见 §5.3
for field in ("primary_keyword", "search_intent", "keyword_rationale"):
    if not _nonempty_str(data.get(field), 1):
        print(f"::warning title=Keyword Missing::早报缺少 {field}")
lt = data.get("long_tail_keywords")
if not isinstance(lt, list) or not (3 <= len(lt) <= 8):
    print("::warning title=Keyword Count::长尾关键词数量不在 3-8 之间")
```

### 5.2 笔记台账（新增 1 个文件 + 挂 1 处）

`note_store.py` 最小接口：

```python
def new_note_id() -> str
def append_note(path, record) -> dict      # append-only，不覆盖
def load_notes(path) -> list[dict]
def find_note(notes, note_id) -> dict|None
```

`run_morning_mode()` 在 `_lock_morning_sent()` 成功之后追加一条：

```python
note_store.append_note(NOTES_PATH, {
    "note_id": note_store.new_note_id(),
    "title": result.get("note_title"),
    "content_type": ...,            # 取 top_events 的主类型
    "publish_time": _now_iso(),     # 推送时刻 = 人工可发布时间下界
    "primary_keyword": result.get("primary_keyword"),
    "long_tail_keywords": result.get("long_tail_keywords"),
    "related_keywords": result.get("related_keywords"),
    "hashtags": result.get("tags"),
    "source_event_ids": [e["event_id"] for e in result.get("top_events") or []],
    "telegram_message_ids": summary.get("delivered_message_ids"),
    "schema_version": 1,
})
```

### 5.3 分析模块（新增 2 个文件）

`xiaohongshu_analytics.py` 纯函数：

```python
def load_snapshots(path) -> list[dict]
def latest_per_note(snapshots) -> dict[str, dict]
def rate(numerator, denominator, source) -> dict   # 返回 {value, numerator, denominator, source, defined}
def analyze(snapshots, notes, account=None) -> dict
def render_markdown(report) -> str
def render_json(report) -> str
```

`scripts/xhs_analytics.py` CLI：读 → 算 → 写 `reports/xhs/<date>.md` + `.json`。

### 5.4 三条必须写进代码的公平性规则

| 规则 | 实现 |
|---|---|
| **不同 note_age 不能直接比** | 所有横向比较按 `note_age` 分桶（`<24h` / `24–72h` / `3–7d` / `>7d`），跨桶比较时报告标 `age_mismatch: true` |
| **样本量不足要标可信度** | `n < 5` 时该结论附 `confidence: "insufficient"`，Markdown 里显式写「样本量不足，仅供参考」 |
| **相关性 ≠ 因果** | 报告里凡是「A 导致 B」的表述，统一降级为「A 与 B 同时出现」，并附 `causal_claim: false` |

---

## 六、预计影响范围

### 6.1 改动量估计

| 项 | 文件 | 行数（估） |
|---|---|---|
| 关键词 prompt | `bot.py` | +30 / −0 |
| 关键词卡片 | `bot.py` | +12 / −0 |
| 台账挂载 | `bot.py` | +20 / −0 |
| Schema 软校验 | `schema.py` | +12 / −0 |
| 台账模块 | `note_store.py`（新） | ~140 |
| 分析模块 | `xiaohongshu_analytics.py`（新） | ~420 |
| 分析 CLI | `scripts/xhs_analytics.py`（新） | ~180 |
| 测试 | 2 个新文件 | ~380 |
| 注册 | `tests/run_all.py` | +2 |

合计：**改 3 个现有文件（+76 行），新增 5 个文件（约 1120 行）**。

### 6.2 三个真实风险（按严重度）

**风险 1（高）：`validate_summary` 硬必填会打掉早报。**
模型偶发不返回新字段时，硬校验会让整篇早报 `SUMMARY_SCHEMA_INVALID` → 早上 6 点群里什么都没有。**必须用软校验**（缺失只 `::warning`），或给默认值。这是本轮最容易踩的坑。

**风险 2（中）：token 上限。**
`generate_summary` 上限 3000。现有输出 600–900 字正文 + 5 条事件 + 封面指引已接近上限。再加 6 个字段（估计 +150–250 token）有截断风险 → JSON 解析失败 → 整篇丢弃。
→ **建议**：实施前先实测一次完整输出长度；必要时把 `AI_MAX_TOKENS_SUMMARY` 提到 3500（这是环境变量，改 `scanner.yml` 的 env，需你批准）。

**风险 3（中）：卡片变长导致分段从 1 变 2。**
`_deliver_morning()` 的断点续传依赖 `pending_text` 原文比对（`bot.py:3650-3656`）。卡片结构一变，**当天若有未发完的段落，续传会失效并整条重发**。
→ 影响面：只在「推送中途失败」时出现。建议上线选在没有待续传的时段，或接受一次整条重发。

### 6.3 不受影响的边界

- 新闻采集、证据核验、去重、审核队列：**零改动**
- `state.json` 结构与 `SCHEMA_VERSION`：**不变**
- 生产目录、workflows、Secrets、Webhook、cron-job.org、Cloudflare Worker：**不碰**
- 现有 1119 个测试：预期全绿（新增字段是增量，不改旧行为）

---

## 七、下一阶段建议顺序

1. **先做台账 + 分析（不含关键词）**——因为分析模块不依赖关键词，可以先跑通「采集 → 分析 → 报告」闭环，且**零 prompt 风险**。
2. **再做关键词**——等 ① 稳定后加，风险隔离在 prompt 层。
3. **最后做策略反馈**——需要至少 2–4 周的真实数据才有意义，过早做只是空跑。

这样每一步都能单独验收，出问题也只影响一层。
