# BBC 首条人工模式测试样本 —— 准备与离线核验报告

| 项 | 值 |
|---|---|
| 报告类型 | 测试材料准备 + 离线静态核验（**不是** T3 执行报告） |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| 基线 HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 生成时间 | 2026-11-11 12:5x（GMT+8） |
| 结论 | ⛔ **存在 1 项字段级阻断（BLOCKER）**，该 JSON **当前不可被 `load_manual_bundle` 接受** |

> **本报告不代表 T3 已执行或已通过。** 本轮未调用 `load_manual_bundle`，未运行 T3，未发 HTTP，未调用模型。

---

## 1. 文件与指纹

| # | 文件 | 大小 | SHA256 |
|---|---|---|---|
| 1 | `tools/topic_verifier/output/manual_first_sample/bbc_var_20261109_manual.json` | 2,769 B | `0514ea3a4c336b08b56177a8e7e7a27db28d297e5b0851cd2e36ba16e20faa62` |
| 2 | `.../offline_check.py`（核验脚本） | 8,737 B | `96ab9593fc38bc39a165f9b22ea297214909efaa279ab8762501d69388849de0` |
| 3 | `.../offline_check_result.json`（核验结果留档） | 4,803 B | `a1b366126ee5dd0b822e8f94f063a337bcdece33c2d2f8fa485362026a2fb11c` |

输入 JSON 内容与指令给定数据**逐字一致**，未做任何改写。

---

## 2. 正文哈希

| 项 | 值 |
|---|---|
| `raw_text` 字符数 | **178** |
| UTF-8 编码 SHA256（实算） | `9a2fe9ec7f8f977ad1e8cac387bafaadaa14da8f0a21135cc61c3ec768cd2c39` |
| JSON 声明值 | `9a2fe9ec7f8f977ad1e8cac387bafaadaa14da8f0a21135cc61c3ec768cd2c39` |
| 一致性 | ✅ **完全一致** |

---

## 3. Evidence Span 与偏移

| 项 | 值 |
|---|---|
| span 原文 | `reported just two VAR errors after eight rounds of matches.` |
| span 长度 | **59** 字符 |
| `raw_text.find(span)` | **119** |
| `119 + len(span)` | **178**（= 正文末尾） |
| JSON 声明 `span_offset` | `[119, 178]` |
| 偏移一致性 | ✅ **完全一致** |
| 出现次数 | **1**（唯一，无歧义） |
| 严格连续子串 | ✅ 是 |

---

## 4. JSON 解析结果

| 项 | 结果 |
|---|---|
| UTF-8 解码 | ✅ 成功 |
| `json.loads` | ✅ 成功（2,769 B） |
| `schema_version` | `"tv-manual-1"` ✅ |
| 顶层字段 | `topic` / `sources` / `evidences` / `claims` / `links` ✅ |
| V-8 结论字段扫描 | ✅ 无命中（未出现 `claim_level` / `element_level` / `gate` / `publishable_subset`） |
| ID 总数 / 唯一性 | 9 个，**全部唯一** |
| ID 格式 | ✅ 全部符合 `^[A-Za-z][A-Za-z0-9_.:-]{0,63}$` |

---

## 5. 逐项离线核验结果（23 PASS / 2 FAIL）

| # | 核验项 | 结果 | 详情 |
|---|---|---|---|
| 1 | JSON 可解析 | PASS | 2,769 B |
| 2 | `schema_version` | PASS | `tv-manual-1` |
| 3 | 顶层字段齐备 | PASS | 5 项齐备 |
| 4 | V-8 结论字段扫描 | PASS | 无命中 |
| 5 | `raw_text` SHA256 | PASS | 与声明一致 |
| 6 | span 是严格连续子串 | PASS | `find = 119` |
| 7 | span 唯一出现 | PASS | 1 次 |
| 8 | span 偏移与声明一致 | PASS | `[119, 178]` |
| 9 | span 长度 | PASS（记录） | 59 字符（见 §6.4 观察） |
| 10 | ID 格式合法 | PASS | 0 个非法 |
| 11 | ID 全局唯一 | PASS | 0 个重复 |
| 12 | `fetch_status` 合法 | PASS | `manual_paste` ∈ `FetchStatus` |
| 13 | **`elements[].element_type` 字段名** | ❌ **FAIL** | 3 个元素均使用 `type`，缺 `element_type` |
| 14 | `element_type` 取值 EL-BBC-001 | PASS | `ACTOR` 合法 |
| 15 | `element_type` 取值 EL-BBC-002 | PASS | `ACTION` 合法 |
| 16 | `element_type` 取值 EL-BBC-003 | PASS | `OUTCOME` 合法 |
| 17 | `claim_evidence_model` 合法 | PASS | `FACT_ABOUT_STATEMENT` |
| 18 | Link 引用与取值 | PASS | 3 条均指向有效 claim/ue/element；span 一致；`support_type=direct`；`verification_status=UNVERIFIED` |
| 19 | `verification_status` 未被升级 | PASS | 全部 `UNVERIFIED`，无 `HUMAN_VERIFIED` |
| 20 | `evidence.record_id` 存在 | PASS | `bbc_var_20261109_01` |
| 21 | `record.url` 与 `topic.source_url` 同源 | PASS | 两者完全相同 |
| 22 | 时间格式 + V-7 | PASS | `2026-11-09T00:00:00Z` ≤ `2026-11-11T00:00:00Z`；`Z` 后缀被 `_ISO_PATTERN` 接受 |
| 23 | **Q6 双单元结构（语义）** | ❌ **FAIL** | 仅 1 个 claim，无内容事实单元 |

---

## 6. 兼容性问题

### 6.1 【BLOCKER】`elements[].type` 不是代码认识的字段名

| 项 | 内容 |
|---|---|
| **现象** | 三个 element 均写为 `"type": "ACTOR"` / `"ACTION"` / `"OUTCOME"` |
| **代码要求** | `manual_input.py:647`：`element_type = str(_require(raw, "element_type", epath))` |
| **`_require` 行为** | `manual_input.py:178-181`：`if key not in data or ...: raise ManualInputError(f"{path}.{key} 为必填字段，不能为空")` |
| **后果** | 加载时抛出 `ManualInputError: $.claims[0].elements[0].element_type 为必填字段，不能为空` |
| **失败范围** | **整份文件被拒**。`ManualInputError`（`manual_input.py:81`，父类 `InputValidationError`）**不是** `ModelValidationError`，因此**不会被** `:314-315` 的 `except ModelValidationError` 捕获，会直接向上抛出并中止整个 `load_manual_bundle` |
| **注意** | `relations` 的 `relation_type` 允许 `type` 作为回退（`:798`），但 **elements 没有该回退** |
| **建议处理** | 将三个元素的键名 `type` 改为 `element_type`（值不变）。**本轮未修改，等待负责人确认** |

### 6.2 【语义】`FACT_ABOUT_STATEMENT` 缺少双单元拆分

| 项 | 内容 |
|---|---|
| **设计依据** | 计划 §1.7.1（第 317-330 行）：`FACT_ABOUT_STATEMENT` 须强制拆为「陈述事实单元（`FACT_ABOUT_STATEMENT`）」+「内容事实单元（`FACT_ABOUT_WORLD`）」，二者通过 `derived_from_claim_id` 关联，**无等级传递边** |
| **本样本现状** | 仅 1 个 claim，`claim_evidence_model = FACT_ABOUT_STATEMENT`，无内容事实单元、无 `derived_from_claim_id` |
| **代码是否会拒绝** | **不会**。`manual_input` 不校验 Q6（拆分逻辑属 `claim_extractor.py`，该文件不存在） |
| **风险** | 若该样本被用作 T3 首条 claim，将**不满足 T3 验收标准 ④** 的语义前提 |
| **建议处理** | 二选一，由负责人决定：① 补充第 2 个 `FACT_ABOUT_WORLD` claim 并用 `derived_from_claim_id` 关联；② 将 `claim_evidence_model` 改为 `FACT_ABOUT_WORLD`（则不再是陈述类 claim，claim_text 也须相应调整）。**两者都会改变数据含义，本轮未执行** |

### 6.3 【观察】元素类型与 Q6 陈述事实单元的建议映射不完全一致

| 项 | 内容 |
|---|---|
| **设计依据** | 计划 §1.7.2（第 335-339 行）：陈述事实单元建议 `ACTOR`（陈述者）/ `ACTION`（作出陈述的行为）/ `DATE`（时间）/ `SCOPE`（场合） |
| **本样本** | `ACTOR` / `ACTION` / **`OUTCOME`**；缺 `DATE` 与 `SCOPE` |
| **代码是否会拒绝** | **不会**。九种 `element_type` 均合法，`OUTCOME` 属强制 `is_material=True` 类型 |
| **建议处理** | 若定位为「陈述事实单元」，建议把 `EL-BBC-003` 改为 `DATE`/`SCOPE`，或另立内容事实单元承载 `OUTCOME`。属语义优化，**非阻断** |

### 6.4 【观察】span 长度 59 < `SPAN_MIN_CHARS` 80

| 项 | 内容 |
|---|---|
| **事实** | span 59 字符；`SPAN_MIN_CHARS = 80`（`acquisition.py:119`） |
| **是否适用人工模式** | **不适用**。该常量仅在 `acquisition.py:1129`（`ExtractionGate`）使用；`manual_input.py` **未引用**任何长度门槛常量 |
| **结论** | 人工模式**接受**该 span，不构成阻断 |
| **提示** | 若希望首条 claim 的 span 与 T2 抽取门槛口径一致（≥80 字符），需扩展 span 范围 |

### 6.5 其余字段兼容性

| 检查 | 结论 |
|---|---|
| `sources[].canonical_url` | 无需提供，`_build_record` 自动 `canonicalize_url(url)` |
| `sources[].publisher_id` | 未提供，将由 `normalize_publisher_id(url)` 派生（预计 `bbc.co.uk`） |
| `sources[].title` / `content_type` / `fetched_at` | 未提供，均有默认值，不阻断 |
| `evidences[].span_offset` 为 list | `_find_span` 以 `int(offset[0])` 读取，**list 可用** |
| `links[].record_id` 缺失 | 由 `ue.record_ids[0]` 推导（`_build_links:723-726`），**不阻断** |
| `links[].link_id` 显式提供 | 合法，优先于 `stable_id` 生成 |
| `claims[].claim_origin_span` 缺失 | 不影响，三个要素均为强制 `is_material=True` 类型 |

---

## 7. 边界声明

| 项 | 状态 |
|---|---|
| 执行 T3 | ❌ 未执行 |
| 调用 `load_manual_bundle` | ❌ **未调用**（§6.1 的失败点为**静态代码阅读推定**，非运行时实测） |
| HTTP 请求 / 访问新闻网站 | ❌ 0 次 |
| 调用 DeepSeek 或外部模型 | ❌ 0 次 |
| Telegram 推送 | ❌ 0 次 |
| 修改既有源码 / 测试 / 配置 / 计划 / 门禁文件 | ❌ 0 处 |
| Git commit / add | ❌ 未执行 |
| 访问生产目录 | ❌ 未访问 |
| 新增文件 | 仅 3 个，全部位于 `tools/topic_verifier/output/manual_first_sample/` |
| 改写测试数据 | ❌ 未改写（JSON 与指令给定内容逐字一致） |

---

## 8. 结论

**输入材料在数据层面完全自洽**：正文哈希精确匹配、span 为唯一严格子串、偏移精确到字符、ID 合法唯一、V-8 无命中、Link 引用完整、`verification_status` 未被升级。

**但存在 1 项字段级阻断**：`elements[].type` 应写作 `element_type`。**在该字段修正前，此 JSON 无法通过 `load_manual_bundle`**，整份文件会被 `ManualInputError` 拒绝。

按指令要求，**本轮未修改源码，未改变测试数据含义，未伪造 PASS**。上述问题、代码位置与建议处理方式已记录，**后续操作已停止**，等待负责人裁决。

---

**报告结束。状态：材料已准备，离线核验完成，存在 1 项 BLOCKER 待裁决。**
