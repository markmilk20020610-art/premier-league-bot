# 今日项目收尾状态盘点报告

| 项 | 值 |
|---|---|
| 报告编号 | TODAY-CLOSURE-STATUS-2026-11-12 |
| 任务性质 | **READ_ONLY / STATUS_AUDIT**（只读取证，未修改任何既有文件） |
| 盘点对象 | `D:\yuewei-intelligence-dev`（开发目录） |
| 生产目录 `D:\premier-league-bot` | **未访问、未读取、未修改** |
| 盘点时间 | 2026-11-12（GMT+8） |
| 网络请求 | **0 次** |
| 测试执行 | **0 次**（执行会写入 `__pycache__`，违反只读边界；见 §3.4 证据分层说明） |
| Git 写操作 | **0 次**（无 add / commit / push / merge / rebase / reset） |
| T3 | **未启动** |
| 本轮唯一新增文件 | 本报告 |

> **本报告的定位**：这是**项目开发阶段的整体收尾盘点**，不是 T3 启动授权书的附属材料。T3 授权准备事项已在 **§10 单独隔离**，不与开发进度混算。

---

## 〇、口径声明（先立规矩，再报数据）

### 0.1 五态定义

| 状态 | 含义 | 判定依据要求 |
|---|---|---|
| **CLOSED** | 已完成并通过验收 | 必须有验收结论文件 + 可复核证据 |
| **READY** | 具备执行条件，无阻塞 | 前置依赖全部满足，仅缺执行动作 |
| **BLOCKED** | 存在明确阻塞 | 必须指明阻塞项与解除条件 |
| **PENDING_AUTHORIZATION** | 等待负责人授权 | 技术条件可能已满足，但缺授权 |
| **NEEDS_REVIEW** | 需要独立审查 | 产物已交付，审查未完成 |

### 0.2 证据分层（本轮强制区分）

| 层级 | 定义 | 本报告中的标记 |
|---|---|---|
| **实测** | 本轮命令直接输出 | `[实测]` |
| **历史证据** | 既有报告中的结论，本轮未重跑 | `[历史]` |
| **推断** | 由实测事实推出，未直接观测 | `[推断]` |

> 凡标 `[历史]` 者，**不得**当作本轮实测状态。凡标 `[推断]` 者，须给出推理链。

---

## 一、当前分支与 HEAD

### 1.1 基本信息 `[实测]`

| 项 | 值 |
|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD（完整 SHA） | `00629cab73325ec8ba44bb27e6d07d7e51298eab` |
| HEAD 提交信息 | `fix(topic-verifier): enforce evidence record ownership` |
| 父提交 | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 是否 merge commit | 否（单父） |
| 相对 `origin/main` | **ahead 2 / behind 0** |
| 上游跟踪分支 | **未设置**（该分支无 upstream） |
| stash 数量 | 0 |

### 1.2 提交链（本轮 `git log` 实测）

```
00629ca (HEAD -> feat/topic-verifier-v22-t2-acquisition) fix(topic-verifier): enforce evidence record ownership
f8c0ce4 (tag: topic-verifier-t1-accepted-2026-11-09, feat/topic-verifier-v22-t1) chore(topic-verifier): checkpoint accepted T1 baseline
3db1c94 (origin/main, origin/HEAD) Auto-update state.json [skip ci]
```

**两个本地提交的内容 `[实测]`**：

| 提交 | 变更文件数 | 增删 |
|---|---|---|
| `f8c0ce4`（T1 基线冻结） | 23 | +18,065 / −0 |
| `00629ca`（R-N1 证据归属校验） | 6 | +787 / −9 |

`00629ca` 触及的 6 个文件：`tools/topic_verifier/{models,manual_input,cli}.py`、`tests/topic_verifier/{test_models,test_manual_input,test_cli}.py`。

### 1.3 其他分支 `[实测]`

| 分支 | HEAD | 与 `origin/main` 关系 |
|---|---|---|
| `feat/global-football-intelligence-v1` | `e43105a` | — |
| `feat/topic-verifier-v22-t1` | `f8c0ce4` | ahead 1 |
| **`feat/topic-verifier-v22-t2-acquisition`（当前）** | **`00629ca`** | **ahead 2** |
| `feat/v1.0-review-privacy` | `ddadd13` | behind 555 |
| `feat/xhs-v3-minimal-ops` | `9401ee1` | — |

---

## 二、工作区完整状态

### 2.1 分类汇总 `[实测]`

| 类别 | 数量 | 明细 |
|---|---|---|
| **tracked modified** | **1** | `.gitignore`（+4 行，未暂存） |
| **staged** | **0** | — |
| **untracked** | **25 个文件**（`git status` 显示 26 行 = 1 modified + 25 untracked，其中 `.workbuddy-ai/` 以目录形式呈现） | 见 §2.3 |
| **deleted** | **0** | — |

### 2.2 唯一一处已跟踪文件改动 `[实测]`

```diff
diff --git a/.gitignore b/.gitignore
@@ -241,3 +241,7 @@ run_telemetry.log
 # commit_state.sh 拉下来的远端 state 临时副本
 .state-remote.json
+
+# topic_verifier T2 输出目录（B1-4）：运行时产物，不入库。
+# 只忽略该目录本身，不影响 tools/topic_verifier/ 下的源码与测试。
+tools/topic_verifier/output/
```

**影响**：该规则使 `tools/topic_verifier/output/` 下 **44 个条目**（含 REV3 授权书、T2/T3 全部门禁与裁决文档、B1-6 三轮原始 JSON）**全部不入库**。

> 这是本轮盘点发现的**结构性事实**：T2/T3 阶段几乎全部**过程文档**（含尚未签署的授权书）都位于被忽略目录，不在版本控制内。它们只存在于本机工作区。

### 2.3 未跟踪文件全清单（按性质分组）`[实测]`

#### A 组：T2 源码（4 个 / 135,310 B）—— **应入库**

| 文件 | 字节 | SHA256（前 16） |
|---|---|---|
| `tools/topic_verifier/acquisition.py` | 46,479 | `441798c15f37ff1d` |
| `tools/topic_verifier/manual_paste.py` | 44,259 | `22f8eea6dcb67f57` |
| `tools/topic_verifier/output_store.py` | 26,437 | `56287514f010330a` |
| `tools/topic_verifier/publisher_registry.py` | 18,135 | `7038e2ce83b16a19` |

#### B 组：T2 测试（5 个 / 197,920 B）—— **应入库**

| 文件 | 字节 | SHA256（前 16） |
|---|---|---|
| `tests/topic_verifier/test_acquisition.py` | 68,618 | `3cbf678eb793030b` |
| `tests/topic_verifier/test_manual_paste.py` | 64,221 | `a0137c3f7c8d8e0e` |
| `tests/topic_verifier/test_degradation.py` | 31,898 | `cdec4468cb817d06` |
| `tests/topic_verifier/test_publisher.py` | 23,084 | `b44bf0db2e5c3e68` |
| `tests/topic_verifier/test_extraction_gate.py` | 10,099 | `f19b06b1037706b8` |

#### C 组：T2/T3 交付文档（4 个 / 141,277 B）—— **应入库**

| 文件 | 字节 | SHA256（前 16） |
|---|---|---|
| `docs/reports/T2_EXTRACTION_BASELINE.md` | 49,206 | `b5da3459cebb9ad5` |
| `docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md` | 48,232 | `f1f22aafcea13d2f` |
| `docs/reports/T3_STARTUP_RISK_REGISTER.md` | 23,265 | `355f8001236370b8` |
| `docs/reports/B1-6_T2_T3_CLOSURE_EXECUTION_REPORT.md` | 20,574 | `b82a675d55ad4419` |

#### D 组：他线残留（2 个 / 39,863 B）—— **与本阶段无关**

| 文件 | 字节 | 归属 |
|---|---|---|
| `docs/reports/AUDIT_V23_XHS_KEYWORDS_ANALYTICS.md` | 21,871 | 小红书线，基线 `ddadd13` / `feat/v1.0-review-privacy` |
| `docs/reports/DESIGN_V23_XHS_DATA_STORAGE.md` | 17,992 | 同上 |

> 两份文件头部均自述基线为 `ddadd13`，**不属于** topic_verifier 工作流。它们出现在当前分支，属**跨分支遗留**。

#### E 组：临时/补丁文件（9 个 / 1,562,848 B）—— **建议移出仓库**

| 文件 | 字节 |
|---|---|
| `PR1_final_full.patch` | 1,111,858 |
| `PR1_security_fix_625c9b6.patch` | 150,476 |
| `PR1_security_fix_625c9b6_lf.patch` | 150,139 |
| `PR1_P1_failclosed.patch` | 41,792 |
| `PR1_final_review.patch` | 33,314 |
| `PR1_round3_afcd8b6.patch` | 31,651 |
| `PR1_round4_orphan_stub_fix.patch` | 23,241 |
| `PR1_P1_fix.patch` | 12,784 |
| `PR1_security_fix_625c9b6_审查说明.md` | 7,593 |

> 全部为 `bot.py` / `scanner.yml` 相关补丁，与 topic_verifier 无关。占用 **1.56 MB**，占未跟踪体积的 **74.7%**。

#### F 组：工作记忆（1 个 / 13,959 B）

`.workbuddy-ai/memory/2026-11-11.md` —— 会话工作记忆，非项目产物。

**合计**：25 个文件 / **2,091,177 B ≈ 2.09 MB**。

### 2.4 仓库规模 `[实测]`

| 项 | 值 |
|---|---|
| 已跟踪文件数 | 134 |
| `.git` 体积 | 5.0 MB |
| `.gitignore` 行数 | 247 |

---

## 三、已完成任务及其证据

### 3.1 T1　输入与数据模型 —— **CLOSED**

| 项 | 内容 |
|---|---|
| 状态 | **CLOSED** |
| 冻结标记 | 标签 `topic-verifier-t1-accepted-2026-11-09` → `f8c0ce4` `[实测]` |
| 交付物 | `models.py`(1,648 行) / `input_handler.py`(334) / `manual_input.py`(986) / `cli.py`(199) / `storage.py`(1,177) + 4 个测试文件 `[实测]` |
| 验收结论 | **PASS** `[历史]`（`FINAL_AUDIT_T1_TOPIC_VERIFIER.md:23`：263 项测试通过 / 0 失败 / 0 错误 / 0 跳过） |
| 遗留 | F-1 V-6 有 1 处低严重度留痕缺口（P-5），未阻断验收 `[历史]` |

> **注**：`[历史]` 的「263 项」是 T1 时点的用例数；当前全量为 795（见 §3.4）。两者不矛盾——T2 新增了 387 个用例。

### 3.2 T2　证据获取与 HTML/PDF 抽取 —— **代码与实测 CLOSED，文档 NEEDS_REVIEW**

#### 3.2.1 代码实现 —— **CLOSED**

| 项 | 内容 |
|---|---|
| 状态 | **CLOSED**（功能验收通过） |
| 文件 | `acquisition.py` / `publisher_registry.py` / `output_store.py` / `manual_paste.py` `[实测]` |
| 验收结论 | **PASS** `[历史]`（`MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md`：审查结论 PASS） |
| 待办 | **未入库**（Git 层面 untracked）→ 见 §4.1 |

#### 3.2.2 实测基线（T2 硬门槛）—— **CLOSED**

| 验收项 | 判据 | 实测结果 | 状态 |
|---|---|---|---|
| **E-1** 新闻 HTML | 20 条 ≥16 通过（80%） | **18/20 = 90%** `[历史]` | **PASS** |
| **E-2** 官方 HTML | 5 条 ≥4 通过（80%） | **4/5 = 80%（恰好压线）** `[历史]` | **PASS** |
| **E-5** 登录墙样本 | 2 个有效样本 | **0/2** `[历史]` | **BLOCKED** |
| **E-6/E-7/E-8** PDF | `PARSER_UNAVAILABLE` 且不产正文 | 5/5 正确失败 `[历史]` | **PASS** |

**T2 硬停止条件判定**：计划第 716–723 行仅两条——HTML 未达 80% → T3 不得开始；PDF 无解析能力 → 不停止。**E-1/E-2 均达标，硬门槛已过** `[历史]`。

**E-5 的性质**：**非硬性阻塞**。`[历史]`（`B1-6_FINAL_ACCEPTANCE_REVIEW.md:108`：属样本供给问题，非采集器能力问题；机制级 `403 → fetch_blocked` 已验证）。

#### 3.2.3 T2 基线文档 —— **NEEDS_REVIEW**

| 项 | 内容 |
|---|---|
| 状态 | **NEEDS_REVIEW** |
| 文件 | `docs/reports/T2_EXTRACTION_BASELINE.md`（49,206 B / 788 行 / `b5da3459…`）`[实测]` |
| 交付状态 | **已交付** `[实测]`（文件存在，内容完整，覆盖 31 条样本） |
| 审查状态 | **待负责人审查** `[实测]`（文件第 13 行仍写「审查状态｜待负责人审查」） |
| 门禁登记 | R-8 = `DELIVERED — PENDING REVIEW` `[实测]` |

> 该文档曾长期缺失，是 `B1-6_FINAL_ACCEPTANCE_REVIEW.md` 判「不能无条件 PASS」的两项缺口之一 `[历史]`。**该缺口已由本轮之前的工作补齐**，但**审查未完成**。

### 3.3 B1-6 收尾 —— **CLOSED（判定已作出）**

| 项 | 内容 |
|---|---|
| 状态 | **CLOSED** |
| 判定 | **CONDITIONAL PASS** `[实测]`（门禁第 10 行「前置判定｜B1-6 = CONDITIONAL PASS」） |
| 收尾报告 | `B1-6_T2_T3_CLOSURE_EXECUTION_REPORT.md`（20,574 B / 373 行 / `b82a675d…`）`[实测]` |
| 条件 | E-5 保持 BLOCKED、PDF 能力受限显式登记、R-08 脱敏副本 + 文件级 ACL `[实测]` |

### 3.4 测试基线 —— **CLOSED（历史证据充分），本轮未复跑**

| 项 | 值 | 层级 |
|---|---|---|
| 当前用例总数（AST 静态统计） | **795** | `[实测]` |
| 最近一次全量执行 | **795 用例 / 793 通过 / 0 失败 / 0 错误 / 2 跳过**，两次复现（86.11s / 83.48s） | `[历史]` |
| 2 个跳过项 | `test_cli.py:242`、`test_storage.py:247` —— 均因「仓库没有 state.json」 | `[实测]`（源码定位） |

**为什么可以沿用历史结论** `[推断，含实测支撑]`：

1. 已跟踪文件（`models.py` 等 6 个）与 `00629ca` **字节完全一致**（`git diff` 仅 `.gitignore` 一行改动）`[实测]`。
2. 未跟踪的 T2 文件与审查时点**逐字节一致**——`manual_paste.py` = `22f8eea6…`、`test_manual_paste.py` = `a0137c3f…`、`test_degradation.py` = `cdec4468…`，与审查报告记录值**完全相同** `[实测]`。
3. 故 793/795 的结论在**当前代码字节状态**下仍然成立。

> **边界声明**：本轮**未执行**测试（会写 `__pycache__`，违反只读）。若负责人要求「当前时刻的通过数」，需另开一轮授权执行。

### 3.5 已完成任务汇总

| # | 任务 | 状态 | 关键证据 |
|---|---|---|---|
| 1 | T1 输入与数据模型 | **CLOSED** | 标签 `f8c0ce4` + FINAL_AUDIT PASS |
| 2 | T2 采集/抽取代码 | **CLOSED** | 4 模块 + 5 测试文件，独立审查 PASS |
| 3 | T2 实测基线 E-1/E-2 | **CLOSED** | 18/20、4/5，硬门槛达成 |
| 4 | T2 基线文档交付 | **NEEDS_REVIEW** | 文件已交付，审查未完成 |
| 5 | B1-6 收尾判定 | **CLOSED** | CONDITIONAL PASS |
| 6 | R-N1 证据归属校验（`00629ca`） | **CLOSED** | 已提交，+787/−9 |
| 7 | ManualBundle P0/P1/P2 安全补丁 | **CLOSED** | 独立审查 PASS，全量测试 793/795 |

---

## 四、未完成任务及具体原因

### 4.1 Git 入库（最高优先级缺口）

| 项 | 内容 |
|---|---|
| 状态 | **PENDING_AUTHORIZATION** |
| 事实 | **15 个项目产物未入库**：4 源码 + 5 测试 + 4 T2/T3 文档 + 2 他线文档 `[实测]` |
| 影响 | ① 分支无法推送，`ahead 2` 的两提交之外全部工作无版本保障；② 任何误删/重置即永久丢失；③ 他人无法复现 |
| 阻塞原因 | **缺提交授权**。此前所有轮次均明确「不得 git add / commit」 |
| 解除条件 | 负责人书面授权提交范围与提交信息 |

### 4.2 `.gitignore` 改动未提交

| 项 | 内容 |
|---|---|
| 状态 | **PENDING_AUTHORIZATION** |
| 事实 | 1 处 tracked modified，+4 行，未暂存 `[实测]` |
| 风险 | 若他人拉取该分支，`output/` 不被忽略，44 个运行时产物会被误加入索引 |
| 解除条件 | 随 §4.1 一并授权提交 |

### 4.3 T2 基线文档审查

| 项 | 内容 |
|---|---|
| 状态 | **NEEDS_REVIEW** |
| 阻塞 | 需**负责人**审查，非技术阻塞 |
| 影响 | R-8 无法从 `DELIVERED — PENDING REVIEW` 转为关闭；T2 阶段无法宣告「闭环已获批准」 |
| 解除条件 | 负责人出具审查结论 |

### 4.4 E-5 登录墙样本

| 项 | 内容 |
|---|---|
| 状态 | **BLOCKED** |
| 事实 | 0/2 有效样本；候选 P-1（NYT Athletic）403 无法区分付费墙与反爬；P-2 不存在 `[历史]` |
| 性质 | **非硬性阻塞**（不阻止 T3），但阻止 B1-6 判「无条件 PASS」 |
| 硬约束 | 不得改 PASS、不得下调门槛、不得用 The Sun / Telegraph 顶替、不得用 A-17 的 403 补记 `[实测]`（门禁 R-6 / R-7） |
| 解除条件 | 找到 2 个「可靠登录墙证据 + 可观测 HTTP 响应」的样本 |

### 4.5 T2 网络用例未进测试套件（规则缺口）

| 项 | 内容 |
|---|---|
| 状态 | **BLOCKED**（规则缺口，非本轮可解） |
| 事实 | `run_tv.py --include-network` 是空开关，仅打印一行提示，不改变测试发现 `[历史]`；E-1/E-2/E-5 全靠 `D:\tmp\` 下手写驱动脚本 `[历史]` |
| 影响 | 常规回归**不会**发现 E-1/E-2/E-5 的状态变化；可复现性依赖仓库外脚本 |
| 解除条件 | 需负责人裁决是否补此机制（涉及 `drivers/` 目录与 CI，成本高） |

### 4.6 仓库清理

| 项 | 内容 |
|---|---|
| 状态 | **PENDING_AUTHORIZATION** |
| 事实 | 9 个 PR1 临时文件占 1.56 MB（未跟踪体积的 74.7%）`[实测]` |
| 解除条件 | 负责人确认可移出（**不得删除**，应移至仓库外） |

### 4.7 T3 / T4 / T5 / T6

| 阶段 | 状态 | 原因 |
|---|---|---|
| **T3** | **PENDING_AUTHORIZATION** | 授权书未签署；门禁 §3 九项检查全未勾选；详见 §10 |
| **T4** | **BLOCKED** | 依赖 T3 通过 |
| **T5** | **BLOCKED** | 依赖 T4 通过 |
| **T6** | **BLOCKED** | 依赖 T5 通过 |

**代码层实测确认** `[实测]`：T3 及后续模块**全部不存在**——`claim_extractor.py`、`claim_validator.py`、`origin_registry.py`、`relation_builder.py`、`level_assigner.py`、`conflict_resolver.py`、`report_builder.py`、`publish_gate.py`、`ai_adapter.py` 均 `MISSING`；对应测试文件 `test_claims.py` 等亦 `MISSING`。

---

## 五、当前风险和门禁

### 5.1 门禁文件状态 `[实测]`

| 项 | 值 |
|---|---|
| 文件 | `docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md` |
| 大小 / 行数 | 48,232 B / 777 行 |
| SHA256 | `f1f22aafcea13d2f7748c0a698e02b59d991d0865cb88a6bf87cb93ed9a31f02` |
| 第 7 行当前状态 | **`PREPARED — T3 NOT STARTED`** |
| 第 9 行基线 HEAD | `00629cab73325ec8ba44bb27e6d07d7e51298eab` |
| 生效条件 | 负责人后续书面授权 |

### 5.2 启动检查清单 `[实测]`

| 项 | 值 |
|---|---|
| 未勾选项 | **9 项**（`- [ ]`） |
| 已勾选项 | **0 项**（`- [x]`） |

九项全文（第 177–185 行）：

1. 负责人已书面授权启动 T3
2. 已确认 T2 基线报告经审查通过
3. 已决策 T3 走**人工模式**还是**自动模式**
4. 已确认 T3 报告携带 `capability_limited: ["pdf_parsing"]`
5. 已确认不为 A-17 / A-18 生成 `supporting_evidence_span`
6. 已确认 E-5 保持 BLOCKED，不改写为 PASS
7. 已确认「E-1/E-2 通过」表述注明证据来自**手工驱动**
8. 已确认外传材料前检查 C-03 预签名 URL
9. 首条真实 claim 的 supporting span 必须完成实际回溯（R-10）

### 5.3 风险登记 `[实测]`

| 编号 | 主题 | 状态 |
|---|---|---|
| **R-10** | Supporting Span 原文回溯盲区 | **`OPEN` / `HIGH`**（第 316–317 行，明确「不因本文件已登记而关闭」「不得下调」） |
| R-6 | 不得用 The Sun / Telegraph 的 403 代替登录墙样本 | **OPEN** |
| R-7 | A-17 / A-18 不能产生有效 span | **OPEN** |
| R-8 | T2 基线文档交付与审查状态 | **DELIVERED — PENDING REVIEW** |
| R-1 ~ R-5、R-9 | PDF 能力 / E-5 相关限制 | 维持约束 |

R 条目共 **10** 条、N 条目共 **7** 条 `[实测]`。

### 5.4 关键约束（不得违反）

| # | 约束 | 出处 |
|---|---|---|
| 1 | 不得声称自动 PDF 核验已完成 | R-2，计划第 720 行 |
| 2 | 不得声称登录墙识别已完整验证 | R-3 |
| 3 | 不得把 E-5 改写为 PASS | R-4 |
| 4 | 不得把 E-5 门槛从 2 下调 | R-5 |
| 5 | 不得用 The Sun / Telegraph 的 403 顶替 | R-6 |
| 6 | 不得为 A-17 / A-18 生成 span | R-7 |
| 7 | R-10 关闭前，任何「证据链完整」结论缺一环直接证据 | R-10.2 |

### 5.5 环境事实 `[实测]`

| 项 | 值 |
|---|---|
| `tools/topic_verifier/ai_adapter.py` | **不存在** |
| `DEEPSEEK_API_KEY` | **UNSET** |
| Python | 3.13.14 |

> **含义**：T3 **自动模式**在当前环境**不可执行**；只能走**人工模式**。这是 T3 模式决策（清单第 3 项）的客观前提。

---

## 六、可以立即推进的任务（无需 T3 授权）

| # | 任务 | 状态 | 前置 | 说明 |
|---|---|---|---|---|
| 1 | **审查 T2 基线文档** | READY | 无 | 纯阅读，负责人可立即完成；这是 R-8 关闭与 T2 闭环的唯一缺口 |
| 2 | **授权并执行 Git 入库** | READY | 提交授权 | 15 个文件，建议拆 2 个 commit（源码+测试 / 文档） |
| 3 | **提交 `.gitignore` 改动** | READY | 同上 | 与 #2 同一批 |
| 4 | **移出 PR1 临时文件** | READY | 清理授权 | 移至仓库外，**不删除** |
| 5 | **处置 XHS 跨分支文档** | READY | 处置决定 | 移至对应分支或仓库外 |
| 6 | **复跑全量测试确认** | READY | 执行授权 | 会写 `__pycache__`，需授权；预期 793/795 |

> 以上 6 项**全部不依赖 T3 授权书签署**。

---

## 七、必须等待负责人裁决或授权的任务

| # | 任务 | 状态 | 需要什么 |
|---|---|---|---|
| 1 | Git 提交（15 文件 + `.gitignore`） | **PENDING_AUTHORIZATION** | 提交范围与提交信息授权 |
| 2 | 仓库清理（PR1 / XHS） | **PENDING_AUTHORIZATION** | 清理授权（含「移出而非删除」确认） |
| 3 | 全量测试复跑 | **PENDING_AUTHORIZATION** | 执行授权（接受 `__pycache__` 写入） |
| 4 | T2 基线文档审查 | **NEEDS_REVIEW** | 负责人审查结论 |
| 5 | E-5 样本补充 | **BLOCKED** | 需网络实测授权 + 合格样本 |
| 6 | T2 网络用例入套件（规则缺口） | **BLOCKED** | 负责人裁决是否补机制 |
| 7 | **T3 启动** | **PENDING_AUTHORIZATION** | 授权书签署 + 清单 9 项 + 模式决策 |
| 8 | T3 授权书签署 | **PENDING_AUTHORIZATION** | 见 §10 |

---

## 八、推荐的今日执行顺序

> 原则：**先解决「不可逆风险」，再解决「审查缺口」，最后才碰 T3 授权准备。**

| 顺序 | 动作 | 预计产出 | 依赖 |
|---|---|---|---|
| **①** | 负责人审查 `T2_EXTRACTION_BASELINE.md` 并出具结论 | R-8 可转关闭；T2 闭环可宣告 | 无 |
| **②** | 授权 Git 入库 → 执行 2 个 commit | 15 文件 + `.gitignore` 入版本控制 | ①可并行 |
| **③** | 移出 9 个 PR1 临时文件 + 2 个 XHS 文档 | 工作区干净，未跟踪体积从 2.09 MB 降至 ~0.5 MB | ②之后 |
| **④** | 复跑全量测试（授权后） | 795/793 的当前时刻复现证据 | ②之后（代码已定版） |
| **⑤** | 独立复核上述入库结果（哈希 + 反向重建） | 入库无夹带修改的证明 | ③④之后 |
| **⑥** | 转入 T3 授权准备（§10） | 授权书签署 | **与前五项解耦** |

**为什么 ① 排第一**：T2 基线文档是 T2 阶段唯一的「已交付未审查」项，且是门禁清单第 2 项（「已确认 T2 基线报告经审查通过」）的直接前提。它**不需要任何技术动作**，只需阅读判断，是今日性价比最高的推进点。

**为什么 ② 排第二**：15 个文件目前**零版本保障**。这是当前工作区**唯一不可逆风险**——一次误操作即永久丢失 T2 全部代码与 T3 全部裁决文档。

---

## 九、每项任务的验收标准

| # | 任务 | 验收标准 | 判定方式 |
|---|---|---|---|
| 1 | T2 基线审查 | 出具书面结论（通过 / 有条件通过 / 不通过）；若通过，R-8 状态可更新 | 结论文件存在且明确 |
| 2 | Git 入库（源码+测试） | 9 个文件（A+B 组）全部进入索引；`git show --stat` 文件数 = 9；每个文件入库后 SHA256 与入库前**逐字节一致** | `git cat-file` 比对 + `bytes ==` |
| 3 | Git 入库（文档） | 4 个 C 组文档入库；哈希不变 | 同上 |
| 4 | `.gitignore` 提交 | diff 仅 +4 行，无其他改动 | `git show` 逐行核对 |
| 5 | 仓库清理 | 9 个 PR1 + 2 个 XHS 文件从工作区移出；**文件仍存在于仓库外**；`git status` 对应条目消失 | `git status` 前后对比 + 目标路径存在性检查 |
| 6 | 全量测试复跑 | 795 用例 / 0 失败 / 0 错误 / 2 跳过；日志落盘 | 测试汇总行 + 日志文件 |
| 7 | 独立复核 | 反向重建 `bytes ==` 命中入库前哈希 | 逐字节比对 |
| 8 | T3 启动（未来） | 门禁 9 项全勾选 + 授权书签署 + 模式已决策 + R-10.3 首条 span 回溯通过 | 清单 + 签署页 + 回溯报告 |

---

## 十、T3 授权准备事项（独立隔离，不计入开发进度）

> 本节**不属于**开发任务。T3 授权准备的全部工作**不推进** T3 本身的任何代码或实测。

### 10.1 当前状态 `[实测]`

| 项 | 值 |
|---|---|
| 授权书候选稿 | `T3_START_AUTHORIZATION_DRAFT_REV3.md`（27,683 B / 366 行 / `abc30f2a654b0e1b`） |
| 配套交叉核验报告 | `D1_P1_P2_P3_AUTHORIZATION_REV3_PROOFREAD.md`（38,179 B / 575 行 / `63821f4201eabb0e`） |
| 上一轮结论 | `READY_FOR_OWNER_SIGNATURE` `[历史]`（**仅指文本可提交签署**） |
| 实际签署状态 | **未签署** |
| 授权书自述 | 全文**不含** `READY_FOR_OWNER_SIGNATURE` 字样——该结论由校对报告给出，授权书本身不自我宣告 |
| 待签栏位 | 9 个 `☐` 全部空白 `[实测]`（不预置默认采纳） |
| 存储位置 | `tools/topic_verifier/output/` —— **被 `.gitignore` 忽略，不在版本控制内** |

### 10.2 与开发进度的关系

| 关系 | 说明 |
|---|---|
| T3 授权准备 ≠ T3 启动 | 前者是**文档工作**，后者是**代码与实测工作** |
| T3 授权准备 ≠ 项目收尾 | 本报告 §1–§9 的收尾任务**均不依赖**授权书签署 |
| 授权书未签署的**实际影响** | 仅阻塞 T3 启动；**不阻塞** T2 审查、Git 入库、仓库清理、测试复跑 |

### 10.3 待负责人处理（不影响今日收尾）

| # | 项 | 状态 |
|---|---|---|
| 1 | 9 个 `☐` 逐项标注 `ACCEPTED` / `NOT_ACCEPTED` | PENDING |
| 2 | 签字 + 签署日期（均必填） | PENDING |
| 3 | T3 走人工模式还是自动模式 | PENDING（环境事实：无 API Key → 只能人工） |
| 4 | 授权书是否纳入版本控制 | PENDING（当前被 ignore） |
| 5 | 方案 B 相关 Q-3 / Q-7 | 未决（方案 B 未获批） |

### 10.4 后续执行单元（签署后）

| 单元 | 对象 | 规划值（**禁止作验收值**） |
|---|---|---|
| U-0 | D-1 记录修订 | 10,060 B / 169 行 / `1d73aac2…` |
| U-1 | 门禁 §1.3 两处 | 48,306 B / 777 行 / `9e6f709f…` |
| U-2 | Closure §D.5 五处 | 21,161 B / 374 行 / `029941ab…` |
| U-3 | Closure §B.2 八处 + 七行沿革 | 21,635 B / 376 行 / `a04a3c6b…` |

> 四单元**均未执行** `[实测]`：D-1 记录 `6122fe5e…`、门禁 `f1f22aaf…`、Closure `b82a675d…` 与本轮盘点开始时**完全一致**。

---

## 十一、结论

### 11.1 当前开发阶段完成度

| 阶段 | 状态 | 完成度 |
|---|---|---|
| **T1** 输入与数据模型 | **CLOSED** | **100%** |
| **T2** 证据获取与抽取 | 代码 + 实测 **CLOSED**；文档 **NEEDS_REVIEW**；未入库 | **≈90%** |
| **T3** Claim/Element 拆分 | PENDING_AUTHORIZATION | **0%**（仅有授权准备文档） |
| **T4** 来源关系与独立性 | BLOCKED | 0% |
| **T5** 事实要素与定级 | BLOCKED | 0% |
| **T6** 报告与发布闸门 | BLOCKED | 0% |

**两个口径**：

- 按「完全闭合」计：**1 / 6 = 16.7%**
- 按「实质完成（含待审）」计：**2 / 6 ≈ 33.3%**

**当前阶段（T2）的真实卡点只有三个**，且**全部不是技术问题**：
1. 基线文档待**人**审查
2. 15 个产物待**授权**入库
3. E-5 待**样本**（非硬性阻塞）

### 11.2 今天能够完成的具体工作

| # | 工作 | 依赖 |
|---|---|---|
| 1 | 审查 T2 基线文档并出具结论 | 无 |
| 2 | Git 入库 15 文件 + `.gitignore`（2 个 commit） | 提交授权 |
| 3 | 移出 9 个 PR1 + 2 个 XHS 临时/跨线文件 | 清理授权 |
| 4 | 复跑全量测试（预期 795/793） | 执行授权 |
| 5 | 对入库结果做独立反向重建复核 | ②③④ 完成 |

> 以上 5 项**全部与 T3 授权书签署无关**。

### 11.3 仍然不能完成的事项及原因

| # | 事项 | 原因 |
|---|---|---|
| 1 | **启动 T3** | 授权书未签署 + 门禁 9 项未勾选 + 模式未决策 |
| 2 | T4 / T5 / T6 | 依赖 T3 |
| 3 | 关闭 E-5 | 0/2 有效登录墙样本，且禁止降门槛/顶替 |
| 4 | 关闭 R-10 | 需 T3 首条真实 claim 的 span 回溯，而 T3 未启动 |
| 5 | T2 网络用例入套件 | 规则缺口，需负责人裁决 |
| 6 | 关闭 R-8 | 需 §11.2 第 1 项完成 |

### 11.4 下一项最值得立即执行的任务

> ## **审查 `docs/reports/T2_EXTRACTION_BASELINE.md` 并出具书面审查结论。**

**理由（三条，全部来自本轮实测）**：

1. **它是唯一「零成本、零风险、零依赖」的推进点**——纯阅读判断，不需授权、不需网络、不写代码。
2. **它同时解开两个卡点**：R-8 由 `DELIVERED — PENDING REVIEW` 转关闭；门禁清单第 2 项（「已确认 T2 基线报告经审查通过」）具备勾选前提。
3. **它是 T2 阶段唯一的实质缺口**——代码 CLOSED、实测 CLOSED、收尾判定 CLOSED，只剩审查未做。

**次优选择**：若负责人今日无暇审查，则**立即授权 Git 入库**——因为 15 个文件当前零版本保障，是工作区唯一不可逆风险。

---

## 附录：本轮边界自检

| # | 约束 | 实际 | 结论 |
|---|---|---|---|
| 1 | 不修改任何文件 | 仅新增本报告 | ✅ |
| 2 | 不执行 git add / commit / push / merge / rebase / reset | 0 次 | ✅ |
| 3 | 不启动 T3 | 未启动 | ✅ |
| 4 | 不发起网络请求 | 0 次 | ✅ |
| 5 | 不修改历史记录 / 风险登记 / 门禁状态 | 4 份文档哈希全部未变 | ✅ |
| 6 | 不把规划值当实测值 | §10.4 规划值单独隔离并标注禁用 | ✅ |
| 7 | 不把历史报告状态当当前实测 | 全文 `[实测]` / `[历史]` / `[推断]` 三分层 | ✅ |
| 8 | 不访问生产目录 `D:\premier-league-bot` | 未访问 | ✅ |

**盘点前后关键文件哈希一致性** `[实测]`：

| 文件 | 盘点时 SHA256（前 16） | 是否变化 |
|---|---|---|
| `T3_START_GATE_AND_KNOWN_LIMITATIONS.md` | `f1f22aafcea13d2f` | 否 |
| `B1-6_T2_T3_CLOSURE_EXECUTION_REPORT.md` | `b82a675d55ad4419` | 否 |
| `T2_EXTRACTION_BASELINE.md` | `b5da3459cebb9ad5` | 否 |
| `T3_STARTUP_RISK_REGISTER.md` | `355f8001236370b8` | 否 |
| `D1_CONDITIONAL_ACCEPT_RECORD.md` | `6122fe5eefd71105` | 否 |
| `T3_START_AUTHORIZATION_DRAFT_REV3.md` | `abc30f2a654b0e1b` | 否 |
| `D1_P1_P2_P3_AUTHORIZATION_REV3_PROOFREAD.md` | `63821f4201eabb0e` | 否 |

---

**报告结束。**

**READ_ONLY / STATUS_AUDIT / NO_EXECUTION_AUTHORIZED / AWAITING_OWNER_REVIEW**
