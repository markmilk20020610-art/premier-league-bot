# `topic_verifier` 实施计划（开发启动前审计）

**状态**：只读审计 + 实施计划，**未修改任何代码，未创建分支**。
**唯一设计基准**：`docs/reports/DESIGN_V2_1_2_2_TOPIC_VERIFIER.md`（设计已冻结）。
**本文件不是开发授权**。所有阶段均需单独批准后执行。

---

## 0. 冻结声明与本次审计范围

### 0.1 不重新设计

以下内容按 V2.1.2.2 原样执行，本计划不做任何语义调整：

E0–E4 定义 / `E1_OFFICIAL_DIRECT_ATTRIBUTED` / `E1_ATTRIBUTED_STATEMENT` / `MUST_LINK`·`POSSIBLE_LINK`·`CANNOT_LINK` / 图结构连通分量与冲突冻结 / 四实体多对多 / `relations[]` 为唯一关系结构 / 四态独立性证明 / 双路径核验 / `CONTRADICTS` 保留反面证据 / `SHARES_SOURCE` 非传递 / 要素级计数 / `publishable_subset` / 第三方分析不升级 / 未解决关系不计数。

### 0.2 本次实际执行的检查

| 检查 | 方式 | 是否改变仓库状态 |
|---|---|---|
| 环境与依赖 | `python --version` / `pip list` / `which pdftotext` | 否 |
| `ai_provider` 可用性 | **实际构造 `AIRouter({})` 并打印** | 否（内存态） |
| `evidence.py` 函数语义 | 逐函数阅读源码 | 否 |
| `bot.py` 抓取逻辑 | 阅读源码 | 否 |
| 测试框架 | 阅读 `tests/run_all.py` / `_stubs.py` | 否 |
| Git 状态 | `git branch` / `git log` / `git rev-list --count` | 否（未 fetch） |

---

## 1. `evidence.py` 函数级复用矩阵

判定标准：**纯函数 + 语义与本设计一致**才可安全复用。函数存在不代表适合新的 Claim/Element 模型。

| # | 函数 | 行号 | 判定 | 理由 |
|---|---|---|---|---|
| 1 | `classify_source(domain)` | 164 | ✅ **直接复用** | 纯函数，返回六分类字符串，无状态、无全局副作用 |
| 2 | `extract_domain(url)` | 132 | ⚠️ **包装后复用** | 纯函数，但 `_MULTI_LABEL_SUFFIXES`（:88）仅 7 项，`sport.example.co.za` → `"co.za"`。**其输出不得直接当 `publisher_id`**，必须先过公共后缀校验 |
| 3 | `canonical_url(url)` | 184 | ✅ **直接复用** | 纯函数，去 query/anchor/尾斜杠 |
| 4 | `title_fingerprint(title)` | 206 | ✅ **直接复用** | 纯函数，剥离 ` - 媒体名` |
| 5 | `source_id_for(canonical)` | 124 | ✅ **直接复用** | sha1 派生，稳定、模型不可伪造 |
| 6 | `build_records(raw)` | 744 | ⚠️ **有条件复用** | 纯函数，但三个限制：①**丢弃 `published`**（:793-813 字段表无此字段）②截断 title 200 / desc 400（:806-808）③调用 `sport_scope.classify_sport`，对财务治理类文本可能误判为「非足球」。**只能用于生成 `query_anchor`，不得作为证据载体** |
| 7 | `_key_numbers(title)` | 727 | ❌ **不得复用** | 返回 `f"{数字}{单位首字符}"` 裸集合：`£40m` 与 `€40m` 碰撞、`40 million` 与 `40m` 不匹配、赛季年份 `2026` 会被当金额。必须按 V2.1 做类型化重抽（`AmountSemantics`） |
| 8 | `event_subjects(title)` | 548 | ✅ **复用（窄用途）** | 仅用于 `conflict_candidate_key` 与要素候选生成。依赖 `EVENT_KEYWORDS` 词表，中文召回弱，须接受漏判 |
| 9 | `primary_event_type(title)` | 533 | ⚠️ **复用但须容错** | 可能返回 `None`（claim 文本不是标题时尤其常见）。调用方必须显式处理 `None`，不得让它参与比较 |
| 10 | `shared_key_facts(a, b)` | 885 | ⚠️ **降为辅助** | 只判「共享人物/数字/动作」，**不足以判 E4**（V2.1 已明确 E4 需 `element_coverage` + `official_support_mode` + 底层独立互证）。可用于要素覆盖的启发式提示 |
| 11 | `same_event(a, b)` | 913 | ⚠️ **仅用于「证据是否相关」** | **禁止用于冲突检测**。:945-947 把「关键数字不一致」判为「不同事件」，这正是 V2.1 要修的结构性漏检 |
| 12 | `filter_related(records, anchor)` | 969 | ⚠️ **包装后复用** | 事件级过滤，非要素级。需外层按 `element` 再过滤一次 |
| 13 | `_report_similarity(a, b)` | 1005 | ✅ **直接复用** | 纯函数，阈值 0.80（`REPRINT_THRESHOLD`）。用于 origin 聚类规则 2/5 |
| 14 | `independent_sources(records)` | 1026 | ❌ **不得直接调用** | `trusted` 默认 `True`（:1091-1092：组内只要有一个非 UNKNOWN 域名就置 `True`），与「独立性默认不成立」**方向相反**。复用其**聚类思路**（通讯社合并 + 转载聚类 + 单域名合并），**不复用其 `trusted` 语义** |
| 15 | `official_confirmation_ok(a, b)` | 952 | ⚠️ **仅作 E4 的必要条件之一** | 只判「同事件 + 共享关键事实」，是 E4 七条件里的第 ① 条的子条件，不能单独授予 E4 |
| 16 | `detect_conflict(...)` | 1168 | ⚠️ **并联使用** | 只处理立场冲突（`program` / `claims` / `model` 三路）。数值/日期/口径冲突必须由自建 `conflict_candidate_key` + `AmountSemantics` 承担 |

### 1.1 独立性语义的特别警告

`independent_sources()` 的 `trusted` 字段是全项目**唯一被生产事故打磨过**的独立性判定，但它回答的是「这组里有没有可识别的域名」，不是「两个来源是否独立采集」。

V2.1.2.2 要求的是后者。两者不能混用：

| 概念 | 含义 | 默认值 |
|---|---|---|
| `independent_sources().trusted` | 组内有可识别域名 | **True** |
| V2.1.2.2 `independence_status` | 有材料证明独立采集 | **UNVERIFIED** |

新模块必须自建 `origin_cluster()` 与四态判定，**不得**把 `trusted` 改个名字继续用。这是实现期最容易犯的错，必须写进代码注释。

### 1.2 复用方式汇总

| 方式 | 函数 | 实现位置 |
|---|---|---|
| 直接 `import evidence` 调用 | 1, 3, 4, 5, 8, 13 | 各模块按需 |
| 包装（新函数内调用 + 后处理） | 2, 6, 9, 10, 12, 15, 16 | `source_graph.py` / `element_verifier.py` |
| 独立实现（仅借鉴思路） | 7, 11（仅相关性）, 14 | `evidence_linker.py` / `amount.py` |

`evidence.py` **全程只读，不修改**。

---

## 2. `ai_provider.py` 调用路径验证（实测）

### 2.1 实测结果

```
python -c "import ai_provider; r = ai_provider.AIRouter({}); ..."
```

| 项 | 实测值 | 结论 |
|---|---|---|
| 顶层导入 | 只有 `datetime/json/os/re/time/concurrent.futures` | 无 `google-genai` 也能 `import` ✅ |
| `AIRouter({})` | 构造成功，`state = {}` | 临时状态字典可行 ✅ |
| `provider_order()` | `['deepseek']` | Gemini 未启用，不进入候选 ✅ |
| `deepseek.enabled` | `False`（本机无 `DEEPSEEK_API_KEY`） | **无 key 时必须降级，不得产出核验结果** ⚠️ |
| `max_output_tokens` keys | 4 个（无 `verify_claims`） | 未知 task 走兜底 ✅ |
| 未知 task 兜底 | `1200` | 实测确认 ✅ |

### 2.2 参数透传链（逐行）

| 位置 | 代码 | 作用 |
|---|---|---|
| `:799` | `generate_content(self, prompt, **kw) → self._call("generate_content", prompt, **kw)` | 公开入口 |
| `:843` | `res = getattr(provider, task)(prompt, **kw)` | `task` 与 `max_tokens` 透传 |
| `:373` | `def generate_content(self, prompt, task="generate_content", **kw)` | 接收任意 task |
| `:378` | `kw.get("max_tokens") or max_output_tokens.get(task, 1200)` | 显式 `max_tokens` 优先 |
| `:464` | `if not isinstance(data, dict): PARSE_ERROR` | **必须返回 JSON 对象** |
| `:385` | `"temperature": 0.2` | 硬编码，不可调 |
| `:382` | system prompt 硬编码「只返回 JSON」 | 符合需求 |
| `:763` | `_breaker` 用 `self.state.setdefault(...)` | 传 `{}` 即内存态，不落盘 ✅ |

### 2.3 结论

**`ai_provider.py` 零改动可行**，独立适配器 `TopicVerifierAIAdapter` 足够。

但有三条硬约束必须写进代码：

1. **必须返回 JSON 对象**：提示词要求 `{"claims": [...]}`，不能返回顶层数组（`:464` 会拒）。
2. **必须显式传 `max_tokens`**：不依赖 1200 兜底（太小，会把 12 条 claim 的 JSON 截断）。
3. **无 API key 时不得静默产出报告**：`deepseek.enabled == False` 时 `_call` 返回 `NO_PROVIDER`，适配器必须把它变成 `claim_split_degraded=true` 且**禁止任何 E3/E4 判定**，而不是降级成「只有标题」。

`temperature=0.2` 硬编码导致同一输入两次运行可能不同 → 报告可复现性靠 `as_of` + 证据快照保证，不靠模型确定性。

---

## 3. `bot.py` 抓取逻辑审计（修正此前的估算）

### 3.1 实际依赖链

`_emergency_google_news_fetch()` 不是我此前说的「复制 8 行」，实际依赖：

| 依赖 | 说明 |
|---|---|
| `_SUMMARY_EMERGENCY_QUERIES` | 常量列表 |
| `_parse_feed_items()` | ~45 行，含 RSS/Atom/DC 三种日期节点兼容 |
| `_clean_text()` | 文本清洗 |
| `_filter_items_by_sport()` | 依赖 `sport_scope` + `feeds.MIXED_SPORT` |
| `_dedupe_items()` | 去重 |
| `feeds` 模块 | 常量 |

**估算修正**：约 **50 行 + 4 个依赖**，不是 8 行。而且 `_parse_feed_items` 的 `published` 字段处理方式需要重新确认（V2.1.2.2 的时间模型依赖它）。

### 3.2 结论：不 import `bot.py`，独立实现

理由：

1. `bot.py` 是生产主程序，import 会带入 Telegram / state / 审核链路等副作用。
2. 即使 `from bot import _parse_feed_items` 成功，也把新工具耦合到生产模块的演进上。
3. 我们需要的功能是**子集**：`requests.get` + `ET.fromstring` + `<item>` 解析 + 日期解析。

**独立实现 `acquisition.py`，约 120 行**，覆盖：

- Google News RSS 检索（`news.google.com/rss/search?q=`）
- RSS 2.0 / Atom 条目解析（`title` / `link` / `description` / `pubDate` / `published` / `updated` / `<source url>`）
- `published` 保留为 ISO 8601 字符串，**不截断**
- 用户给定 URL 抓取（含 PDF 魔数检测）
- 全部失败状态显式返回

`bot.py` **全程只读，不修改，不 import**。

---

## 4. 依赖与环境（实测）

| 项 | 实测 | 影响 |
|---|---|---|
| Python | **3.13.14** | 可用 `dataclasses` / `match` / 类型标注 |
| `requests` | **2.34.2 已安装** | 抓取可用 |
| `google-genai` | **本机未安装**（`requirements.txt` 里有 2.34.0） | `ai_provider` 懒加载，不影响 import；Gemini 自动降级 DISABLED |
| `bs4` / `lxml` / `readability` / `trafilatura` | **均未安装** | 无成熟正文抽取 |
| `pdftotext` | **不存在** | 无 PDF 文本提取 |
| stdlib `html.parser` | 可用 | 唯一可用的 HTML 解析能力 |
| stdlib `sqlite3` | 可用 | 备选存储 |

### 4.1 能力缺口（必须诚实标注）

| 能力 | 现状 | 第一版方案 |
|---|---|---|
| HTML 正文抽取 | 无库 | `html.parser.HTMLParser` 自写 ~80 行：跳过 `script/style/nav/footer/aside/header`，收集 `<p>` 与 `<h1-h3>` 文本，按段落长度过滤，拼接为正文 |
| PDF 文本提取 | **无** | 检测 `%PDF-` 魔数 → `fetch_status="unsupported_format"`，**不尝试读取，不假装已核验** |
| 登录墙识别 | 无库 | 启发式：状态码 401/403、正文 <300 字符、命中 `sign in` / `subscribe` / `log in` 特征 → `fetch_blocked` |
| JS 渲染页 | 无 | 正文过短 → `extract_partial`，提示人工粘贴 |
| 动态分页 | 无 | 只取首屏 |

**红线**：任何解析失败都必须落到显式状态，**不得**降级成「用标题凑合」，也不得让报告看起来像已核验。

### 4.2 第一版依赖策略

**零新增依赖**。只用 `requests` + 标准库（`re` / `html.parser` / `json` / `dataclasses` / `datetime` / `hashlib` / `urllib.parse` / `xml.etree`）。

如果后续实测证明正文抽取率过低（< 40%），再单独申请引入 `trafilatura`（纯 Python、无二进制依赖），**不在第一版范围**。

---

## 5. 仓库状态（只读）

| 项 | 值 |
|---|---|
| 当前分支 | `feat/v1.0-review-privacy` |
| HEAD | `ddadd13 fix(security): fail closed on malformed review state` |
| 工作区 | 仅未跟踪文件，无已跟踪改动 |
| `HEAD..origin/main` | **146 个提交** |
| `origin/main..HEAD` | **0**（HEAD 是 origin/main 的祖先） |
| 本地 `origin/main` 引用 | `d7e03d0 Merge pull request #1 ...` |

**注意**：本地 `origin/main` 引用可能已过期（未 fetch）。真实开发前必须先 `git fetch`，再基于**最新** `origin/main` 建分支。**本次不执行 fetch / checkout / 建分支。**

---

## 6. CLI 架构

### 6.1 模块分层（依赖单向，无环）

```
                    cli.py
                       │
        ┌──────────────┼──────────────┐
        ▼              ▼              ▼
  input_handler   report.py       gate.py
        │              ▲              ▲
        ▼              │              │
  acquisition.py       │         levels.py
        │              │              ▲
        ▼              │              │
  claim_extractor.py   │      element_verifier.py
        │              │              ▲
        ▼              │              │
   source_graph.py ────┴────── evidence_linker.py
        │                             │
        └──────────┬──────────────────┘
                   ▼
              models.py  ←  ai_adapter.py
                   │
                   ▼
          evidence.py（只读，直接 import）
          ai_provider.py（只读，通过 adapter）
```

### 6.2 数据流（T1→T6 对应模块）

```
T1  input_handler  → TopicInput
T2  acquisition    → Record[]
T3  claim_extractor→ Claim[] + Element[]      （模型第 1 次调用）
T4  source_graph   → ReportingOrigin[] / UnderlyingEvidence[] / Relation[]
    evidence_linker→ ElementEvidenceLink[]
T5  element_verifier → ElementLevel[] + Conflict[] + Counts
    levels         → claim_level / publishable_subset
T6  gate + report  → JSON + Markdown          （模型第 2 次调用：角度建议）
```

### 6.3 存储选型：JSON 而非 SQLite

| 项 | JSON 文件 | SQLite |
|---|---|---|
| 单选题数据量 | 50–200 KB | 同 |
| 人可读 | ✅ | ❌ |
| 可 git diff | ✅ | ❌ |
| 实现成本 | 低 | 中 |
| 并发 | 不需要 | 不需要 |
| 8GB 内存 / 磁盘有限 | ✅ 更省 | 略多 |

**选 JSON**：按 `output/<as_of>/<topic_slug>/` 分目录，`report.json` + `report.md` + `raw/`（原始抓取内容）。

**追加不覆盖**：同一选题重跑写入新目录，历史保留（对应 V2.1.2.2「历史证据和人工审核记录不可覆盖」）。

---

## 7. 文件清单

### 7.1 新增文件（19 个源码 + 20 个测试）

| 路径 | 职责 | 预估行数 | 阶段 |
|---|---|---|---|
| `tools/topic_verifier/__init__.py` | 包入口，版本号 | 10 | T1 |
| `tools/topic_verifier/models.py` | `Record` / `ReportingOrigin` / `UnderlyingEvidence` / `Relation` / `Claim` / `Element` / `ElementEvidenceLink` / `Conflict` / `Verdict` / `Report` | 400 | T1 |
| `tools/topic_verifier/input_handler.py` | 五种输入模式 + 校验 + `as_of` | 250 | T1 |
| `tools/topic_verifier/ai_adapter.py` | `TopicVerifierAIAdapter` | 150 | T1 |
| `tools/topic_verifier/acquisition.py` | URL 抓取 / Google News RSS / 正文抽取 / 失败状态 | 350 | T2 |
| `tools/topic_verifier/publisher_registry.py` | `PUBLISHER_ALIAS_REGISTRY` + 公共后缀校验 + `normalize_publisher` | 200 | T2 |
| `tools/topic_verifier/claim_extractor.py` | 主张与要素拆分 + 三道闸 + `claim_evidence_model` 反查 | 300 | T3 |
| `tools/topic_verifier/source_graph.py` | origin 聚类 / ML·PL·CL 判定 / 连通分量 / 冲突冻结 / `relations[]` | 500 | T4 |
| `tools/topic_verifier/evidence_linker.py` | `UnderlyingEvidence` 抽取 / 要素级 link 构建 / 根组计算 | 300 | T4 |
| `tools/topic_verifier/independence.py` | 四态 × 四类证明对象状态机 + `R-RA*` / `R-UE*` 规则引擎 | 300 | T4 |
| `tools/topic_verifier/element_verifier.py` | 要素级计数 / 六项专项检查 / `CONTRADICTS` / `HARD_CONFLICT` | 450 | T5 |
| `tools/topic_verifier/levels.py` | E0–E4 决策表 + `min` over material + `publishable_subset` | 250 | T5 |
| `tools/topic_verifier/gate.py` | 三档闸门 + 两个窄例外 + `reduced_claim_text` 校验 | 250 | T6 |
| `tools/topic_verifier/report.py` | JSON + Markdown 渲染 + 待补材料清单 | 350 | T6 |
| `tools/topic_verifier/cli.py` | 参数解析 / 编排 / `--quiet` / 退出码 | 200 | T6 |
| `tools/topic_verifier/amount.py` | `AmountSemantics` 类型化金额抽取与口径比较 | 150 | T5 |

**合计约 4400 行**（含注释与 docstring）。不塞进单文件，按职责拆分，每个文件单一职责。

### 7.2 测试文件

| 路径 | 覆盖 | 用例数 |
|---|---|---|
| `tests/topic_verifier/__init__.py` | — | — |
| `tests/topic_verifier/run_tv.py` | **独立 runner**（不改 `tests/run_all.py`） | — |
| `tests/topic_verifier/fixtures.py` | 共享 fixture（PA 通稿组、I1 组、判决书组等） | — |
| `test_models.py` | ID 稳定性、时间字段、不可覆盖 | 8 |
| `test_input.py` | 五种输入 + 失败不吞报告 | 10 |
| `test_acquisition.py` | 抓取降级、PDF、登录墙、超时 | 14 |
| `test_ai_adapter.py` | 未知 task、非法 JSON、超时、无 key | 10 |
| `test_publisher.py` | PA-1–PA-4、PS-1–PS-6 | 10 |
| `test_claims.py` | 三道闸 + 类型反查 | 12 |
| `test_links.py` | P1–P7 + 边序不变性 | 12 |
| `test_origins.py` | S1–S7、C5、C6 | 9 |
| `test_evidences.py` | I1、I5、U1–U5、N-T3 | 9 |
| `test_relations.py` | 五关系 + D1–D5 + X-5/X-5b | 12 |
| `test_independence.py` | I2/I3/I4/I6 + 四态 × 四对象 | 12 |
| `test_paths.py` | DP-1–DP-4 | 4 |
| `test_elements.py` | X-6–X-10 | 5 |
| `test_conflicts.py` | X-1–X-4 + 冲突保留 + 作用域 | 8 |
| `test_levels.py` | E4-1–E4-6、C1–C4、T-1–T-8、J-1–J-5 | 23 |
| `test_gate.py` | X1–X4、S-STATEMENT-1–3、两例外不叠加 | 7 |
| `test_counters.py` | M1–M9、N1–N17 参数化 | 26 |
| `test_report.py` | 报告完整性、`publishable_subset` 不写回 | 6 |
| `test_determinism.py` | 同输入两次字节级一致 | 3 |

**测试用例合计约 200 个**，覆盖 V2.1.2.2 的 84 项继承 + 11 项新增，并按「继承 / 新增 / 回归 / 降级」四类组织。

### 7.3 既有文件

| 文件 | 状态 |
|---|---|
| `evidence.py` | **只读** |
| `ai_provider.py` | **只读** |
| `bot.py` | **只读**（不 import） |
| `state.json` | **只读，不写入** |
| `requirements.txt` | **不修改**（零新增依赖） |
| `.github/workflows/*` | **不修改** |
| `tests/run_all.py` | **不修改**（用独立 runner `tests/topic_verifier/run_tv.py`） |
| 生产目录 `D:\premier-league-bot` | **不访问** |

**结论：第一版不需要修改任何既有文件。** 这是刻意设计——`run_tv.py` 独立运行，避免动生产测试注册表。

---

## 8. 分阶段实施

### T1　输入与数据模型

| 项 | 内容 |
|---|---|
| **目标** | 五种输入模式跑通；七类数据结构建立；稳定 ID |
| **文件** | `models.py` / `input_handler.py` / `ai_adapter.py` / `__init__.py` + `test_models.py` / `test_input.py` / `test_ai_adapter.py` |
| **前置** | 无 |
| **测试** | 五种输入各 2 例（正常 / 异常）；ID 稳定性；`as_of` 不被当 `event_date`；无 key 时适配器返回 `NO_PROVIDER` 而非抛异常 |
| **通过标准** | 全部输入能产出空 `Report` 骨架；任一输入失败不影响其余；`AIRouter({})` 不写任何文件（断言 `state.json` mtime 不变） |
| **停止条件** | 若 `AIRouter({})` 意外写盘，或输入失败导致进程退出 → 停止，重新评估适配层 |

### T2　证据获取

| 项 | 内容 |
|---|---|
| **目标** | 程序侧检索与获取；所有失败显式化 |
| **文件** | `acquisition.py` / `publisher_registry.py` + `test_acquisition.py` / `test_publisher.py` |
| **前置** | T1 通过 |
| **测试** | 14 项抓取降级 + 10 项 publisher |
| **通过标准** | PDF 返回 `unsupported_format` 且**不产生正文**；403 返回 `fetch_blocked`；超时返回 `timeout`；正文 <300 字符返回 `extract_partial`；`sport.example.co.za` 返回 `unknown:*` 而非 `co.za` |
| **停止条件** | 若 HTML 抽取在真实页面上的成功率 < 40%，暂停 T3，先评估是否引入 `trafilatura`（需单独授权） |

### T3　Claim 与 Element 拆分

| 项 | 内容 |
|---|---|
| **目标** | 模型只提候选，程序决定结构合法性 |
| **文件** | `claim_extractor.py` + `test_claims.py` |
| **前置** | T2 通过；**需要 `DEEPSEEK_API_KEY`** |
| **测试** | 三道闸（origin_span 子串 / 数字溯源 / 类型降级）各 4 例 |
| **通过标准** | 编造 span 100% 丢弃；模糊限定词 100% 降级为 `inference`；`ACTION`/`AMOUNT`/`TERM` 必须各有独立要素（缺失则拒绝该 claim） |
| **停止条件** | 若模型拆分稳定率 < 70%（同一输入 5 次跑，要素集合差异 > 2 项），停止，考虑换提示词策略而非改设计 |

### T4　来源关系与独立性

| 项 | 内容 |
|---|---|
| **目标** | 这是**整个模块的核心**，优先级最高 |
| **文件** | `source_graph.py` / `evidence_linker.py` / `independence.py` + 5 个测试文件 |
| **前置** | T3 通过 |
| **测试** | P1–P7、S1–S7、I1–I6、U1–U5、D1–D5、A/B/C、N-T3 |
| **通过标准** | P5（边序打乱 10 次字节级一致）通过；I1 为 `ue=2 / 根组=1 / independent=1`；I5 为 `ue=1`；`SHARES_SOURCE` 不产生 A–C 关系；冲突分量冻结正确 |
| **停止条件** | **P5 不过即停止**。顺序无关性是整套设计的地基，不过就不能往下做 |

### T5　要素核验与定级

| 项 | 内容 |
|---|---|
| **目标** | 要素级计数、E0–E4、冲突识别 |
| **文件** | `element_verifier.py` / `levels.py` / `amount.py` + `test_elements.py` / `test_conflicts.py` / `test_levels.py` / `test_counters.py` |
| **前置** | T4 通过 |
| **测试** | X-1–X-10、E4-1–E4-6、C1–C4、T-1–T-8、J-1–J-5、M/N 不变量 |
| **通过标准** | 10 条样本按 `level_reasons` 手工复算，等级 **100% 一致**；X-7 断言 `by_element[e2]==1`；`claim_level == min(material)` |
| **停止条件** | 手工复算出现任一条不一致 → 停止，说明定级里还有隐藏判断或模型参与 |

### T6　报告与闸门

| 项 | 内容 |
|---|---|
| **目标** | JSON + Markdown 双输出；三档闸门；拆分发布 |
| **文件** | `gate.py` / `report.py` / `cli.py` + `test_gate.py` / `test_report.py` / `test_determinism.py` |
| **前置** | T5 通过 |
| **测试** | X1–X4、S-STATEMENT-1–3、`publishable_subset` 不写回 |
| **通过标准** | `reduced_claim_text` 不含任何 `blocking_elements` 的 `value`；两个例外不叠加；同输入两次输出字节级一致 |
| **停止条件** | 若 `reduced_claim_text` 出现被剔除要素的内容 → 停止，这是安全红线 |

---

## 9. 测试矩阵（分类）

### 9.1 继承测试（84 项，来自 V2.1.2.2）

| 组 | 数量 | 落在哪个测试文件 |
|---|---|---|
| S1–S7 来源组合 | 7 | `test_origins.py` |
| P1–P7 冲突分量 | 7 | `test_links.py` |
| U1–U5 未解决关系 | 5 | `test_evidences.py` |
| I1–I6 独立性 | 6 | `test_evidences.py` / `test_independence.py` |
| C1–C11 计数器/冲突 | 11 | `test_counters.py` / `test_levels.py` |
| E4-1–E4-6 | 6 | `test_levels.py` |
| T-1–T-8 | 8 | `test_levels.py` |
| J-1–J-5 | 5 | `test_levels.py` |
| X1–X4 例外 | 4 | `test_gate.py` |
| DP-1–DP-4 双路径 | 4 | `test_paths.py` |
| S-STATEMENT-1–3 | 3 | `test_gate.py` |
| PA-1–PA-4 / PS-1–PS-6 | 10 | `test_publisher.py` |
| N-T1–N-T4 | 4 | `test_counters.py` |
| A/B/C、D1–D5 | 8 | `test_relations.py` |
| M1–M9、N1–N17 | 26（参数化） | `test_counters.py` |

### 9.2 新增测试（11 项，来自 V2.1.2.2 §7.2）

X-1 真实正反证据 / X-2 金额口径 / X-3 时间进展 / X-4 要素隔离 / X-5 非传递 / X-5b 干净证据 / X-6 三要素分别计数 / X-7 证据不借用 / X-8 一证据多要素 / X-9 关键要素不足 / X-10 拆分发布。

### 9.3 回归测试（8 项）

| # | 断言 | 目的 |
|---|---|---|
| R-1 | `shared_basis` 不存在 | 防 V2.1.2 概念回潮 |
| R-2 | `evidence_origin_count` 不作为字段输出 | 防 V2.1.1 回潮 |
| R-3 | `independence_verified` 不存在 | 防单布尔回潮 |
| R-4 | `SAME_ROOT` 不合并实体 | 防 I1 回退 |
| R-5 | `ML-4` 不写成 `SAME_ROOT` | 防 I5 回退 |
| R-6 | `SHARES_SOURCE` 不进并查集 | 防传递性回潮 |
| R-7 | `same_event()` 不参与冲突检测 | 防结构性漏检 |
| R-8 | 冲突不减少证据条数 | 防反面证据被剔除 |

### 9.4 失败降级测试（10 项，独立文件 `test_degradation.py`）

| # | 场景 | 必须的结果 |
|---|---|---|
| D-1 | 无 `DEEPSEEK_API_KEY` | `claim_split_degraded=true`，**禁止任何 E3/E4**，`gate=BLOCK` |
| D-2 | 模型返回非法 JSON | 丢弃该次调用，不产生 claim，同上降级 |
| D-3 | 模型返回顶层数组（非对象） | `PARSE_ERROR` → 降级，不崩溃 |
| D-4 | 网络超时（抓取） | `fetch_status=timeout`，记录保留，`counted=false` |
| D-5 | PDF 链接 | `unsupported_format`，**不产生正文，不假装核验** |
| D-6 | 登录墙 403 | `fetch_blocked`，提示人工粘贴 |
| D-7 | 正文 <300 字符 | `extract_partial`，`supporting_evidence_span` 允许为空 |
| D-8 | 全部抓取失败 | 报告仍输出，`gate=BLOCK`，`degraded` 非空 |
| D-9 | 熔断触发（连续 5xx） | 停止调用，`NO_PROVIDER`，降级 |
| D-10 | 输出目录不可写 | 明确报错退出，**不静默丢弃报告** |

**这 10 项是安全底线**：任何一项失败都意味着报告可能看起来「核验过」但实际没有。

---

## 10. PDF / HTML 限制与降级方案

### 10.1 降级状态机

```
抓取 URL
  ├─ HTTP 401/403 → fetch_blocked
  ├─ 超时          → timeout
  ├─ 魔数 %PDF-    → unsupported_format      （不尝试解析）
  ├─ content-type 非 text/html → unsupported_format
  ├─ 正文 <300 字符 → extract_partial
  ├─ 命中登录页特征 → fetch_blocked
  └─ 其余          → ok
```

### 10.2 各状态对下游的影响

| 状态 | `counted` | 能否产生 `supporting_evidence_span` | 对等级的影响 |
|---|---|---|---|
| `ok` | ✅ | ✅ | 正常参与 |
| `extract_partial` | ✅（但 `support_type` 最多 `partial`） | 可能为空 | 该要素降一档 |
| `fetch_blocked` | ❌ | ❌ | 不计入任何计数 |
| `timeout` | ❌ | ❌ | 同上 |
| `unsupported_format` | ❌ | ❌ | 同上 |

### 10.3 对 E4 的实际影响（必须提前说清）

E4 需要官方原始文件（`content_type ∈ {html, pdf}`，`fetch_status=ok`）。当前**无 PDF 能力**，意味着：

- 官方公告页是 HTML → 可处理 ✅
- 官方规则 PDF（英超手册、SCR 规则）→ `unsupported_format` ❌
- 法院判决书 PDF → `unsupported_format` ❌
- 财报 PDF → `unsupported_format` ❌

**结论：第一版实际上只能对 HTML 形式的官方材料达成 E4。** 涉及 PDF 的选题会系统性停在 E2。

这是**能力限制，不是设计缺陷**。必须在报告里显式输出 `capability_limited: ["pdf_parsing"]`，让人知道是没读到，不是没找到。

### 10.4 后续可选路径（不在第一版）

| 方案 | 代价 | 何时考虑 |
|---|---|---|
| 引入 `trafilatura`（纯 Python） | 约 15MB，无二进制 | HTML 抽取率 < 40% 时 |
| 引入 `pypdf`（纯 Python） | 约 3MB | PDF 选题占比 > 30% 时 |
| 外部 `pdftotext` | 需装 Poppler | 不推荐（部署复杂） |
| 人工粘贴 PDF 文本 | 零依赖 | **第一版的推荐替代** |

第一版对 PDF 的官方指引：**提示用户把 PDF 正文粘贴到 `manual_evidence`**。这是唯一不需要新依赖的可行路径。

---

## 11. 资源与运行成本

### 11.1 单题成本

| 项 | 数量 | 说明 |
|---|---|---|
| LLM 调用 | **2 次** | claim 拆分 + 角度建议 |
| 输入 token | 4–7k | 标题+正文（截断 8k 字符 ≈ 2k tokens）+ 证据摘要 |
| 输出 token | 1.5–3k | claims JSON + 角度 |
| HTTP 请求 | **≤ 16 次** | 1 次 `source_url` + ≤12 次 RSS + ≤3 次官方直连 |
| 峰值内存 | < 200 MB | 单页上限 2 MB，串行抓取 |
| 磁盘（单题） | 50–200 KB | JSON + Markdown + 原始内容 |

### 11.2 批量成本（20 题）

| 项 | 数量 |
|---|---|
| LLM 调用 | 40 次 |
| 输入 token | 80–140k |
| 输出 token | 30–60k |
| HTTP 请求 | ≤ 320 次（串行，约 5–8 分钟） |
| 磁盘 | 1–4 MB |

**不编造单价**。按你当前 DeepSeek 账号的实际单价换算即可。量级上，这个模块的成本远低于每天跑一轮早报——因为它不进 cron，只在人工触发时跑。

### 11.3 本机适配（i5-4200M / 8GB / 磁盘有限）

| 措施 | 理由 |
|---|---|
| 串行抓取（不用线程池） | 4 代 i5 双核，并发收益低、内存压力大 |
| 单页上限 2 MB | 防大页面吃内存 |
| 单题超时 180 秒 | 超时即输出已有部分 + `degraded` |
| JSON 不用 SQLite | 数据量小、要人读、可 diff |
| 报告按 `as_of` 分目录 | 便于手动清理，避免无限增长 |
| 不常驻、不起服务 | 纯 CLI，跑完退出 |

### 11.4 存储增长

500 题/年 ≈ 25–100 MB。建议保留策略：超过 6 个月的历史报告可归档为 `.tar.gz` 或删除 `raw/` 子目录（保留 `report.json`）。

---

## 12. 风险与阻塞项

| # | 风险 | 等级 | 影响 | 缓解 |
|---|---|---|---|---|
| **B-1** | 无 PDF 解析能力 | **阻塞** | E4 对 PDF 类官方材料不可达；SCR/财报/判决类选题系统性停 E2 | 人工粘贴 `manual_evidence`；报告标 `capability_limited` |
| **B-2** | 无成熟 HTML 抽取库 | **高** | `supporting_evidence_span` 抽不到 → 要素级 link 建不起来 → `by_element` 全 0 → claim 落 E0 | 自写抽取器 + 人工粘贴兜底；实测抽取率 < 40% 时申请引入 `trafilatura` |
| **B-3** | 本机无 `DEEPSEEK_API_KEY` | **高** | T3 之后无法实测；只能靠 fixture 跑 | 开发前需配置环境变量（**不是改 Secrets，是本机 `.env` 或 shell 变量**） |
| **B-4** | 模型拆分稳定性 | 中 | 同一输入多次跑要素集合不同 → 报告不可复现 | 提示词约束 + 程序校验；实测稳定率 < 70% 则调整策略 |
| **B-5** | 200 个测试用例的开发量 | 中 | T4/T5 工作量大 | 按阶段交付，T4 优先（核心） |
| **B-6** | `temperature=0.2` 不可调 | 低 | 输出非完全确定 | 可复现性靠证据快照，不靠模型 |
| **B-7** | 本地 `origin/main` 引用可能过期 | 低 | 未来建分支可能基于旧提交 | 开发前先 `git fetch`（本次不做） |
| **B-8** | `PUBLISHER_ALIAS_REGISTRY` 需人工维护 | 低 | 漏维护导致 publisher 归并错误 | 未命中一律 `unknown:*`，fail-closed |

**B-1 与 B-2 是根本性的**：它们决定要素级 link 能不能建起来。规则再精细，也要有 `span` 可抽才有东西可算。建议在 T2 结束时做一次**真实页面抽取率实测**（取 20 个真实新闻页 + 5 个官方页），用数据决定是否调整方案。

---

## 13. 第一版最小可运行验收定义（MVP）

第一版不算「完成」，除非以下 8 条全部满足：

| # | 条件 | 验证方式 |
|---|---|---|
| 1 | 独立 CLI 能对 **3 个真实选题**跑出报告（1 个官方 HTML、1 个媒体多源、1 个 PDF 官方） | 手工执行 |
| 2 | 每条 claim 都有 `required_elements` 与 `independent_support_count_by_element` | 检查 JSON |
| 3 | 每个计数都能从 `element_evidence_links` + `relations[]` **手工复算**得到 | 抽 10 条复算，100% 一致 |
| 4 | 每个等级都有 `level_reasons`，且每项含实测值 | 检查 JSON |
| 5 | 正反证据同时存在时，`contradicting_evidence_ids` 非空且证据仍在 `evidence[]` | X-1 |
| 6 | PDF 选题正确落到 `unsupported_format`，**不产生任何核验结论** | 第 3 个真实选题 |
| 7 | 无 API key 时报告 `gate=BLOCK` 且 `degraded` 非空，**不出现任何 E3/E4** | D-1 |
| 8 | 同一输入两次运行，`report.json` 字节级一致（除 `as_of` 与耗时字段） | 跑两次 diff |

**第 3 条是最硬的**：手工复算不出来，说明计数里还有不透明环节，必须回去改。

**明确不在 MVP 范围**：Telegram 推送、cron 调度、Web UI、接入早报链路、批量并发。

---

## 14. 设计内部矛盾记录（只记录，不修改设计）

审计中在 V2.1.2.2 内部发现 6 处未闭合点。按冻结规则，**只记录问题与影响，不自行改变设计**，等设计方裁决。

| # | 位置 | 矛盾 / 缺口 | 影响 | 建议处理 |
|---|---|---|---|---|
| **Q-1** | §1.3 vs §1.4 vs X-1 | `conflict_reason=TRUE_FACTUAL_CONFLICT` 说要素等级 **E0**；`conflict_status=UNRESOLVED` 说封顶 **E1**。同一情形两个值 | 实现时必须二选一，选错会导致等级不一致 | 建议：按 `conflict_reason` 优先（真冲突 E0），`UNRESOLVED` 的 E1 只适用于非真冲突的未决情形 |
| **Q-2** | §4.3 vs §5.3 | `independent_source_count` 已改为 **min over material elements**，但 `reliable_independent_source_count` 未明确要素级还是 claim 级。若前者要素级、后者 claim 级，则 `reliable_independent <= min(independent, reliable)` 可能不成立 | 不变量测试会随机失败 | 建议：两者统一为要素级 + `min` 聚合 |
| **Q-3** | §0.3 | `relations[].element_ids` 空数组表示「全要素」。对 `CONTRADICTS` 而言，「全要素矛盾」几乎总是错的 | 可能把局部矛盾误判为整条主张矛盾 | 建议：`CONTRADICTS` 强制要求 `element_ids` 非空 |
| **Q-4** | §5.2 N12 | `min(element_level)` 需要等级序，但 E0–E4 是字符串，未定义比较函数 | 实现可能按字典序比较（`"E10" < "E2"` 类错误，虽当前无 E10） | 建议：显式定义 `LEVEL_ORDER = {"E0":0, ..., "E4":4}` |
| **Q-5** | §2.8 | `publishable_subset` 为空时 `reduced_claim_text` 的行为未定义 | 边界情况可能输出空字符串或异常 | 建议：空集时 `reduced_claim_text=null` + `gate=BLOCK` |
| **Q-6** | §2.3 vs §6 | 九种 `element_type` 里没有「陈述内容」类型。`FACT_ABOUT_STATEMENT` 的要素该拆成什么（陈述者 / 陈述内容 / 时间 / 场合）未定义 | statement 类 claim 的要素级计数无章可循 | 建议：补 `STATEMENT_CONTENT` 类型，或明确 statement 类不做要素拆分 |

**Q-1、Q-2 会直接影响实现正确性**，建议在 T4 开始前裁决。其余可在 T5/T6 前裁决。

---

## 15. 本次工作边界与检查

### 15.1 已执行（全部只读）

- 阅读 `evidence.py`（16 个函数）
- 阅读 `ai_provider.py` 并**实际构造 `AIRouter({})` 验证**
- 阅读 `bot.py` 的 `_parse_feed_items` / `_emergency_google_news_fetch`
- 阅读 `tests/run_all.py` / `tests/_stubs.py`
- 环境检查：Python 版本、pip list、`which pdftotext`、stdlib 导入自检
- Git 只读状态：`branch` / `log` / `rev-list --count`（**未 fetch**）

### 15.2 未执行

| 项 | 状态 |
|---|---|
| 修改任何 Python 代码 | 未修改 |
| 新建/修改生产文件 | 未执行 |
| 创建开发分支 | 未创建 |
| `fetch` / `checkout` | 未执行 |
| `push` / `merge` / `deploy` | 未执行 |
| 修改 `state.json` | 未修改 |
| 修改 Secrets / Webhook / cron-job.org | 未接触 |
| 接入 Telegram / 早报 / 突发链路 | 未接入 |
| 新增付费 API / 新增依赖 | 未新增 |

### 15.3 本次唯一写入

`docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER.md`（新增，未跟踪）。

---

**实施计划完成。这不是开发授权。等待单独批准后方可进入 T1。**
