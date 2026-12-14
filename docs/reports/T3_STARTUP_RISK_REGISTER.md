# T3 启动风险登记文件

| 项 | 值 |
|---|---|
| 文档编号 | T3-STARTUP-RISK-REGISTER |
| 用途 | 在 T3 开工前，把 B1-6 / T2 阶段遗留的阻塞项、已知限制、技术债**逐条书面固化**，防止在 T3/T4 开发中被遗忘、美化或悄悄抹平 |
| 前置判定 | B1-6 = **CONDITIONAL PASS**（`B1-6_FINAL_ACCEPTANCE_REVIEW.md`） |
| 基线 HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| 生效时点 | **T3 首个提交前** |
| 登记日期 | 2026-11-11 |
| 状态 | **SUPERSEDED**（已被 `T3_START_GATE_AND_KNOWN_LIMITATIONS.md` 取代，仅作历史对照；**不得作为 T3 依据**） |

---

## 1. 登记说明

### 1.1 本文档的地位

- 本文件是 **T3 的开工前置条件之一**，不是可选附件。
- 任何人启动 T3，必须先读本文件；T3 的每份阶段报告必须**显式引用**本文件编号（R-01 … R-xx）。
- 本文件**不新增任何规则**。所有条目均来自：① 实施计划既有条文；② 负责人已作出的裁决；③ 本轮只读审查中**已实证**的事实。

### 1.2 编号与状态定义

| 状态 | 含义 |
|---|---|
| **OPEN** | 未闭环，T3 期间持续有效 |
| **ACCEPTED** | 已知且**明确接受**，不修代码，仅记录（技术债） |
| **CARRIED** | 延续至后续阶段（T4/T5）处理 |
| **CLOSED** | 已闭环（本文件初始版本无 CLOSED 项） |

### 1.3 严重度定义

| 级别 | 含义 |
|---|---|
| **BLOCKING** | 阻止当前阶段推进 |
| **HIGH** | 不阻止推进，但会导致结论不可信 |
| **MEDIUM** | 影响可复现性或维护性 |
| **LOW** | 记录即可 |

---

## 2. 风险与限制登记表（总览）

| 编号 | 条目 | 状态 | 严重度 | 是否阻止 T3 | 来源 |
|---|---|---|---|---|---|
| **R-01** | E-5 = BLOCKED，0/2 有效样本 | **OPEN** | HIGH | ❌ 不阻止 | 负责人决定（本轮） |
| **R-02** | PDF parsing = `capability_limited` | **OPEN** | HIGH | ❌ 不阻止 | 计划 §4.6 第 720 行；裁决 |
| **R-03** | A-17 / A-18 无正常正文证据，禁止伪造 span | **OPEN** | HIGH | ❌ 不阻止 | 第二轮实测 + 负责人决定（本轮） |
| **R-04** | T2 交付物闭环状态 | **CLOSED**（本文件生成后） | — | ❌ 不阻止 | 负责人决定（本轮） |
| **R-05** | E-1/E-2/E-5 网络测试标记与 `--include-network` 未实现 | **ACCEPTED** | MEDIUM | ❌ 不阻止 | 本轮只读审查实证 |
| **R-06** | 手工驱动方案作为技术债 | **ACCEPTED** | MEDIUM | ❌ 不阻止 | 负责人决定（本轮） |
| **R-07** | T4 付费媒体原文不可获取 + 独立来源证明 | **CARRIED** | HIGH | ❌ 不阻止（T4 前须处理） | 负责人决定（本轮） |
| **R-08** | C-03 原始 JSON 含预签名 URL | **OPEN** | MEDIUM | ❌ 不阻止 | 第三轮实测 |
| **R-09** | `ai_adapter.py` 不存在（T1 计划交付物缺失） | **OPEN** | **HIGH** | ⚠️ **影响自动模式，见 §3.9** | **本轮只读审查新增发现** |
| **R-10** | span 未在真实正文上逐条回溯验证 | **OPEN** | HIGH | ❌ 不阻止（T3 首条 claim 即须验证） | 本轮只读审查新增发现 |
| **R-11** | B-05 HTTP 202 → `http_error`（纯诊断标签） | **ACCEPTED** | LOW | ❌ 不阻止 | 负责人裁决（方案 B） |

**结论：R-01 至 R-08 为负责人本轮明确要求登记的 8 项；R-09 / R-10 / R-11 为本轮只读审查新增发现，一并登记以备查。**

---

## 3. 逐条详述

### R-01　E-5 = BLOCKED（0/2 有效样本）

| 项 | 内容 |
|---|---|
| **状态** | **OPEN** |
| **严重度** | HIGH |
| **事实** | E-5 要求 2 个真实登录墙样本被判 `fetch_blocked`。实测有效样本 **0 / 2**。P-1（The Athletic / nytimes.com）实测 HTTP **403**，无法区分付费墙与反爬；P-2 仍 **GAP**。 |
| **判据原文** | 计划第 1084 行：「E-5｜登录墙页（2 个）｜判为 `fetch_blocked`，**不计入失败**（预期失败）」 |
| **是否阻止 T3** | **否。** T2 停止条件（计划第 716-723 行）只列两条：HTML 未达 80% → T3 不得开始；PDF 无解析能力 → 不停止。E-5 不在其中。 |
| **保留限制** | **不得宣称"登录墙识别已完整验证"。** 可以说的是：「403 → `fetch_blocked` 机制已验证（规则级 D-6 + 源码 `acquisition.py:365-383` + 样本级 A-17 实测）」。 |
| **禁止动作** | ① 不得把 E-5 改写为 PASS；② 不得下调 2 个样本的门槛；③ 不得用 The Sun / Telegraph 的反爬 403 顶替（裁决 5）；④ 不得用 P-1 的 403 补记为通过。 |
| **不再做的事** | 按负责人决定：**不再寻找替代 URL，不修改原判据**。E-5 以 BLOCKED 状态进入 T3。 |
| **后续处置** | 若未来出现同时满足【可靠登录墙证据】+【可观测 HTTP 响应】的样本，可重新开启 E-5。在此之前保持 OPEN。 |

### R-02　PDF parsing = `capability_limited`

| 项 | 内容 |
|---|---|
| **状态** | **OPEN** |
| **严重度** | HIGH |
| **事实** | 本机**无任何 PDF 解析器**（无 `pdftotext`、无 `pypdf`/`pdfminer.six`）。E-7R 实测 5/5 `PARSER_UNAVAILABLE`，表示**失败状态被正确识别**，**不表示解析成功**。 |
| **依据** | 计划 §4.6 第 720 行：「PDF 无解析能力 → **不停止**，可继续开发人工补充路径；但**不得声称自动 PDF 核验已完成**，报告必须标 `capability_limited: ["pdf_parsing"]`」 |
| **是否阻止 T3** | **否。** 属"软限"。原文：「HTML 是硬停，PDF 是软限。」 |
| **继续使用** | **人工粘贴入口**（E-9 PASS）。`manual_paste.py` 可接收：原文文本 + 页码 + 条款/段落位置，并进入 manual 模式。 |
| **保留限制** | **不得宣称"自动 PDF 核验已完成"。** 所有报告必须携带 `capability_limited: ["pdf_parsing"]`，**T3 开发不得移除该字段**。 |
| **实现位置** | `tools/topic_verifier/manual_paste.py:472-483`（`capability_limited()` 方法）；断言见 `test_manual_paste.py:1152`、`:1239`。 |
| **T3 注意** | 涉及 PDF 类官方材料的 claim（SCR / 财报 / 判决书 / 监管公告），其证据只能来自人工粘贴，`ProofStatus` 最高只能到 `HUMAN_VERIFIED`，**不得自动授予 `DOCUMENTED`**。 |

### R-03　A-17 / A-18 不具备正常正文证据

| 项 | 内容 |
|---|---|
| **状态** | **OPEN** |
| **严重度** | HIGH |
| **事实 A-17** | URL：`https://www.nytimes.com/athletic/7768165/2026/11/09/michael-carrick-sacked-manchester-united/`；HTTP **403**；字节 **0**；字符 **0**；段 **0**；`record_fetch_status = fetch_blocked`。 |
| **事实 A-18** | URL：`https://www.thetimes.com/sport/football/article/tom-brady-quits-birmingham-city-sky-bet-championship-pmgzm2dw6`；HTTP **200**；字节 264,815；字符 **50**；段 **1**；`record_fetch_status = extract_partial`；`ExtractionGate.passed = False`。 |
| **核心风险** | 这两条**没有任何可用于引用的正文**。若 T3 为其生成 `Claim` 并挂 `ElementEvidenceLink`，`supporting_evidence_span` 将无从取值——**任何取值都是伪造**。 |
| **禁止动作** | **不得伪造 `supporting_evidence_span`。** 不得用标题、摘要、`debug_snippet`、其他样本的片段、或"合理推测"的句子充当 span。 |
| **强制机制** | `ClaimEvidenceLink` 的构造约束（`models.py:773+`）已规定「span 是 link 唯一的原文锚点，任何状态下都不允许缺失」。T3 必须让这两条**自然失败**：要么不生成 link，要么在 `rejected_items[]` 中记录拒绝原因。 |
| **正确行为** | 这两条在 T3 应表现为：无 claim / 无 link，或 link 被拒。**这不是 bug，是正确行为。** T3 报告不得因"这两条没产出证据"而判 T3 失败。 |
| **在 E-1 中的地位** | A-17 / A-18 已按裁决**保留在 E-1 分母中**，计为 2 条失败。E-1 = 18/20 已包含该事实，不得剔除后重算。 |

### R-04　T2 交付物闭环状态

| 项 | 内容 |
|---|---|
| **状态** | **CLOSED**（本文件与 `T2_EXTRACTION_BASELINE.md` 生成后闭环） |
| **此前的缺口** | `docs/reports/T2_EXTRACTION_BASELINE.md` **不存在**，导致 T2 验收标准第 ⑧ 项（计划第 766 行）未达成。 |
| **闭环依据** | 本轮已创建 `docs/reports/T2_EXTRACTION_BASELINE.md`，内容覆盖 A 组 20 条 / B 组 5 条 / C 组 5 条 / JS 1 条，共 31 条样本，每条 URL 均有明确判定。 |
| **仍存在的限定** | 该基线报告中有 **10 项 `NOT RECORDED` / `N/A`**（见基线报告 §7.2），其中第 10 项（span 未逐条回溯）属**实质盲区**，已单列为 **R-10**。 |
| **结论** | **T2 交付物已全部闭环**（8 项验收标准全部达成）。但"闭环"不等于"无盲区"——盲区见 R-10。 |
| **禁止动作** | 不得因本项 CLOSED 就声称"T2 完全无缺陷"。 |

### R-05　E-1/E-2/E-5 自动网络测试标记与 `--include-network` 未实现

| 项 | 内容 |
|---|---|
| **状态** | **ACCEPTED** |
| **严重度** | MEDIUM |
| **事实 1** | 计划第 1089-1091 行要求：`test_extraction_gate.py` 中 E-1/E-2 标记 `slow` + `network`，在 `run_tv.py` 中默认跳过，需 `--include-network` 显式启用。 |
| **事实 2** | 实际 `grep -cE "def test_e[125]" tests/topic_verifier/test_extraction_gate.py` = **0**。E-1 / E-2 / E-5 **没有任何可执行测试**。 |
| **事实 3** | `slow` + `network` 标记**从未实现**（无 `@unittest.skipUnless`、无自定义标记装饰器）。 |
| **事实 4** | `tests/topic_verifier/run_tv.py:66-68` 的 `--include-network` 是**空开关**：<br>`if not args.include_network: print("（网络测试未启用；T1 不包含网络用例）")`<br>**只打印一行提示，不设任何环境变量，不影响测试发现与执行。** 加与不加，跑的用例完全相同。 |
| **后果** | E-1 / E-2 / E-5 的验收**完全在测试套件之外**。任何人重跑全量测试，都不会发现这三项的状态。 |
| **处置** | 本轮**不修代码**（边界要求）。按负责人决定，作为已知缺口记录。 |
| **保留限制** | T3 起，任何声称"E-1/E-2 通过"的表述，必须注明**证据来自手工驱动**，不得暗示"测试套件覆盖"。 |

### R-06　手工驱动方案作为明确技术债

| 项 | 内容 |
|---|---|
| **状态** | **ACCEPTED** |
| **严重度** | MEDIUM |
| **事实** | B1-6 的全部实测依赖两个**仓库外**脚本：<br>· `D:\tmp\b1_6_round2_probe.py`（411 行，SHA256 `57ef4057…`）<br>· `D:\tmp\b1_6_round3_pdf_probe.py`（415 行，SHA256 `9895920b…`） |
| **风险** | ① 位于 `D:\tmp\`，**不受版本控制**，机器清理即丢失；② 未纳入 CI；③ 换机后无法复现；④ 脚本与业务代码的契约（函数签名）无自动校验。 |
| **决定** | **本阶段暂时接受手工驱动方案**，作为**明确记录的技术债**，**不修改代码**。 |
| **缓解（已做）** | ① 两个脚本的 SHA256 已记录在基线报告 §1.2；② 每个脚本含 `--self-test` 与 `--dry-run`；③ 原始 JSON 全部落盘保留（9 份）。 |
| **T3 起的义务** | 若 T3 需要新增实测，**必须**：① 沿用 `--self-test` + `--dry-run` 双闸；② 记录脚本 SHA256；③ 原始结果落盘。 |
| **关闭条件** | 只有在 R-05 的标记机制实现、且驱动迁入仓库受版本控制后，本项才能关闭。 |

### R-07　T4 付费媒体原文不可获取 + 独立来源证明

| 项 | 内容 |
|---|---|
| **状态** | **CARRIED**（延续至 T4） |
| **严重度** | HIGH |
| **背景** | T4 的核心是 `ReportingOrigin[]` / `UnderlyingEvidence[]` / 独立性证明。这要求能够判断"A 媒体与 B 媒体是否共享同一原始来源"。 |
| **风险 1：原文不可获取** | 付费墙媒体（The Times / The Athletic / WSJ / FT 等）的正文抓不到。A-18 实测：The Times 返回 200 但正文仅 **50 字符**。这意味着：**无法从付费媒体正文中定位 `supporting_evidence_span`**，从而无法建立要素级 link。 |
| **风险 2：独立来源证明** | 若两家媒体都引述同一个"消息人士"，但两家正文都拿不到，则无法通过正文比对判断 `SHARES_SOURCE`。此时**只能标 `POSSIBLE_LINK` 或 `CANNOT_LINK`**，不得默认合并。 |
| **风险 3：E-5 未闭环的预示** | E-5 的 0/2 已经预示了 T4 的同类问题：**付费媒体是系统性盲区**，不是个别样本问题。 |
| **T4 前必须回答的问题** | ① 付费媒体的 claim 是否允许进入报告？② 若允许，其等级上限是什么（`E0`？`E1`？）？③ `independent_support_count_by_element` 在缺少原文时如何计算？④ 是否强制走人工粘贴路径？ |
| **本轮不做** | 本轮**不回答上述问题**（属 T4 设计范畴），仅登记风险。 |
| **保留限制** | T3 阶段若涉及付费媒体 claim，必须在报告中标注"该来源正文不可获取"。 |

### R-08　C-03 原始 JSON 含预签名 URL

| 项 | 内容 |
|---|---|
| **状态** | **OPEN** |
| **严重度** | MEDIUM |
| **事实** | C-03 的抓取经 **2 跳重定向**，最终落到 AWS S3 预签名 URL，含：<br>· `X-Amz-Credential=ASIA…`（AWS STS 临时访问密钥 ID）<br>· `X-Amz-Security-Token=IQoJb3JpZ2luX2VjEH8a…`（**约 1.4 KB 的长临时令牌**）<br>· `X-Amz-Signature=…`（签名）<br>· `X-Amz-Expires=60`（60 秒有效期） |
| **受影响文件** | ① `tools/topic_verifier/output/B1-6_round3_raw/b1_6_round3_c.json`（`final_url` 与 `redirects` 字段）<br>② `tools/topic_verifier/output/B1-6_partial_test_raw/b1_6_c.json`（同上） |
| **风险** | ① 暴露 Companies House 的 S3 桶路径与 AWS 账号片段；② 单行 1,621 字符，破坏文档可读性；③ 若被误当作"可复用链接"，实际已过期（`Expires=60`），会造成误导。 |
| **当前处理** | 原始 JSON **保留完整未改**——修改会破坏证据链与文件哈希。基线报告正文**已脱敏**。 |
| **强制要求** | **外传前必须脱敏 `redirects` 与 `final_url` 字段。** 脱敏对象包括：本仓库外的一切副本、截图、邮件、IM 消息、第三方系统导入。 |
| **建议脱敏方式** | 将 `X-Amz-Credential` / `X-Amz-Security-Token` / `X-Amz-Signature` 的值替换为 `REDACTED`，保留参数名以说明重定向结构。 |
| **关闭条件** | 两处脱敏版本落盘，且原始版本访问受控。 |

### R-09　`ai_adapter.py` 不存在（T1 计划交付物缺失）

> **本条为本轮只读审查新增发现，非负责人指定条目。**

| 项 | 内容 |
|---|---|
| **状态** | **OPEN** |
| **严重度** | **HIGH** |
| **事实** | 计划 T1 小节（第 749 行）要求新增 `tools/topic_verifier/ai_adapter.py`；第 855 行定义其职责：「`TopicVerifierAIAdapter`：task 透传、显式 `max_tokens`、JSON 对象校验、`NO_PROVIDER` 降级」，预估 150 行，归属 T1，配套 `test_ai_adapter.py`（10 例）。 |
| **实测** | · `ls tools/topic_verifier/` → **无 `ai_adapter.py`**<br>· `grep -rln "TopicVerifierAIAdapter" --include=*.py .` → **零命中**<br>· `ls tests/topic_verifier/test_ai_adapter.py` → **不存在**<br>· `ai_provider.py` 存在于仓库根目录，但无适配层 |
| **影响** | 计划 T3 小节（第 785 行）明写：「只通过 `TopicVerifierAIAdapter` 调用 `ai_provider`」。**该依赖当前不存在。** 这直接影响 T3 的**自动模式**路径。 |
| **不影响的** | 人工模式（manual）不需要 AI 适配层，可独立推进。计划第 780 行：「自动模式需 `DEEPSEEK_API_KEY`；人工模式不需要」。 |
| **T3 必须处理** | ① 若走自动模式 → **必须先补 `ai_adapter.py`**（属 T1 欠账，不是 T3 新功能）；② 若走人工模式 → 可先推进，但需明确记录"自动模式因适配层缺失而不可用"。 |
| **本轮不做** | 不创建该文件（边界要求：不修改 `tools/`）。仅登记。 |
| **建议** | T3 开工第一步即确认：是"补 T1 欠账"还是"仅走人工模式"。**不得假设该模块存在。** |

### R-10　span 未在真实正文上逐条回溯验证

> **本条为本轮只读审查新增发现，非负责人指定条目。**

| 项 | 内容 |
|---|---|
| **状态** | **OPEN** |
| **严重度** | HIGH |
| **事实** | `ExtractionGate.passed` 中的 `meets_span` 为 True，说明抽取器在真实正文里**定位到了** ≥80 字符片段。但**未把该片段与去标签原文做子串比对验证**——那是 E-4 的语义，只在**离线单测**（内存构造 HTML）中验证过。 |
| **为什么重要** | `supporting_evidence_span` 的设计要求是"能在去标签后的原始文本中作为子串找到"。若抽取器返回的 span 实际不可回溯，则 T3 建立的每条 link 都可能是**伪锚点**，整个证据链的可信度崩塌。 |
| **影响范围** | 18 条 E-1 通过样本 + 4 条 E-2 通过样本，共 **22 条**未做真实正文 span 回溯验证。 |
| **无法事后补做的原因** | 原始 JSON **未保存响应体**（合规要求：不保存完整第三方正文），故无法离线重放。 |
| **T3 必须做** | **T3 建立第一条 `ElementEvidenceLink` 时，立即验证该 span 是否为 `Record.raw_text` 的子串。** 若发现不可回溯，**立即停止 T3 并向负责人报告**——这可能意味着 T2 的 18/20 需要重算。 |
| **建议的验证方式** | 对 `Record.raw_text` 执行 `span in raw_text` 断言；抽样覆盖不同 publisher（bbc / guardian / skysports / espn / independent / standard / dailymail）以排除单站点 bug。 |
| **保留限制** | 在本项验证完成前，**不得声称"22 条通过样本的 span 全部可回溯"**。 |

### R-11　B-05 HTTP 202 → `http_error`（纯诊断标签）

| 项 | 内容 |
|---|---|
| **状态** | **ACCEPTED** |
| **严重度** | LOW |
| **事实** | `_status_for_http()` 无 202 分支，201 / 202 / 204 / 206 全部落入兜底 `http_error`。B-05（judiciary.uk `/judgments/`）实测 202 → `fetch_blocked` / `http_error`。 |
| **影响评估** | **零业务影响**：① `error_kind` 全项目无任何 `if` 分支消费；② `COUNTABLE_FETCH_STATUS` 不含 `fetch_blocked`，计数零影响；③ `PDF_FAILURE_STATUSES` 按 `status` 判；④ 唯一落盘位置 `output_store.py:502`（元数据）；⑤ 零测试断言 `http_error`。 |
| **裁决** | **方案 B：不修改 `_status_for_http()`，仅保留技术说明。** |
| **保留限制** | 不得因 202 被映射为 `http_error` 而认为"202 是错误"。202 是合法 HTTP 状态，此处只是分类粒度不足。 |
| **同域风险已排除** | `judiciary.uk` 的 `/wp-content/uploads/` 静态 PDF（C-04）返回 **200**，说明 202 是该域特定路径的边缘行为。 |

---

## 4. 不可宣称事项清单（红线）

以下表述在 T3 及之后的任何报告中**一律禁止**。发现即视为报告缺陷。

| # | 禁止表述 | 正确表述 |
|---|---|---|
| 1 | "登录墙识别已完整验证" | "403 → `fetch_blocked` 机制已验证；E-5 样本证据 0/2，BLOCKED" |
| 2 | "E-5 实质通过，只缺样本" | "E-5 = BLOCKED" |
| 3 | "自动 PDF 核验已完成" | "PDF 返回 `PARSER_UNAVAILABLE`，能力受限，走人工粘贴" |
| 4 | "PDF 解析成功 / 已支持 PDF" | "PDF 失败状态已正确显式化，解析能力为零" |
| 5 | "20 条新闻全部成功" | "18/20 通过（90%），A-17 与 A-18 失败" |
| 6 | "HTTP 200 即抽取成功" | "以 `ExtractionGate.passed` 为准；A-18 与 A-JS-01 是 200 但失败的反例" |
| 7 | "测试套件覆盖 E-1/E-2" | "E-1/E-2 由手工驱动实测，不在测试套件内" |
| 8 | "`--include-network` 可启用网络测试" | "该开关当前为空实现，只打印提示" |
| 9 | "A-17/A-18 可提供证据片段" | "两者无可用正文，不得生成 span" |
| 10 | "22 条通过样本的 span 已验证可回溯" | "span 回溯仅在离线单测验证；真实正文逐条回溯未做（R-10）" |
| 11 | "T2 已完全无缺陷" | "T2 交付物已闭环，但存在 R-10 等盲区" |
| 12 | "202 是错误状态码" | "202 是合法状态，仅分类粒度不足（R-11）" |

---

## 5. 与 T3 启动的关系

### 5.1 是否阻止 T3

| 条目 | 阻止 T3？ | 说明 |
|---|---|---|
| R-01（E-5） | ❌ | 不在 T2 停止条件内 |
| R-02（PDF） | ❌ | 软限，明确"不停止" |
| R-03（A-17/A-18） | ❌ | 正确失败，非阻塞 |
| R-04（T2 交付物） | ✅ **已闭环** | 本文件与基线报告生成后 |
| R-05 / R-06（测试机制/技术债） | ❌ | 已知接受 |
| R-07（T4 风险） | ❌ | 延续至 T4 |
| R-08（预签名 URL） | ❌ | 外传前脱敏即可 |
| **R-09（`ai_adapter.py` 缺失）** | ⚠️ **影响自动模式** | **走人工模式可启动；走自动模式须先补该模块** |
| R-10（span 回溯） | ❌ | T3 首条 link 即验证 |
| R-11（202） | ❌ | 纯诊断 |

**结论：无任何条目构成"T3 不得开始"的规则级阻塞。唯一需在开工时决策的是 R-09（自动模式 vs 人工模式）。**

### 5.2 T3 开工检查清单

T3 首个提交前，必须逐项打勾：

- [ ] 已阅读本文件全部 11 条
- [ ] 已确认 T2 基线报告存在且内容完整（`docs/reports/T2_EXTRACTION_BASELINE.md`）
- [ ] 已决策：**自动模式**（需先补 `ai_adapter.py`，见 R-09）还是**人工模式**（可直接推进）
- [ ] 已确认 T3 报告将携带 `capability_limited: ["pdf_parsing"]`（R-02）
- [ ] 已确认不会为 A-17 / A-18 生成 span（R-03）
- [ ] 已确认首条 `ElementEvidenceLink` 建立时验证 span 可回溯（R-10）
- [ ] 已确认所有"E-1/E-2 通过"表述注明证据来自手工驱动（R-05/R-06）
- [ ] 已确认外传任何材料前检查是否含 C-03 预签名 URL（R-08）

### 5.3 复审触发条件

出现以下任一情形，本文件必须复审并更新：

1. E-5 找到合格样本（R-01 可重开）
2. PDF 解析器被引入（R-02 状态变更，需重新评估 `capability_limited`）
3. `slow`/`network` 标记实现（R-05 可关闭）
4. 驱动迁入仓库（R-06 可关闭）
5. `ai_adapter.py` 创建完成（R-09 可关闭）
6. span 回溯验证发现不可回溯样本（R-10 升级，可能触发 T2 重算）
7. T4 开工前（R-07 必须给出处置方案）

---

## 附录：本文件与既有文档的关系

| 文档 | 关系 |
|---|---|
| `docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` | 上游规则来源。本文件不新增规则，只登记执行中的偏差与限制 |
| `docs/reports/T2_EXTRACTION_BASELINE.md` | 数据来源。R-01/R-03/R-08/R-10 的事实均出自该文件的实测数据 |
| `tools/topic_verifier/output/B1-6_FINAL_ACCEPTANCE_REVIEW.md` | 判定来源。B1-6 = CONDITIONAL PASS，本文件是"条件"的书面化 |
| `tools/topic_verifier/output/B1-6_SECOND_ROUND_NETWORK_TEST_REPORT.md` | E-1/E-2/E-5/E-6 的原始实测记录 |
| `tools/topic_verifier/output/B1-6_ROUND3_PDF_NETWORK_TEST_REPORT.md` | E-7R/E-8R 的原始实测记录 |

---

**文件结束。状态：SUPERSEDED。仅作历史对照，不再作为 T3 依据。**
