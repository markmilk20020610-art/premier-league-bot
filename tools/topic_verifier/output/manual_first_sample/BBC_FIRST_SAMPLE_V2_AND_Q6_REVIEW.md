# BBC 首条样本 v2 修正与 Q6 结构只读审查报告

| 项 | 值 |
|---|---|
| 报告类型 | 字段修正 + 只读审查（**不是** T3 执行报告） |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| 基线 HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 生成时间 | 2026-11-11 13:0x（GMT+8） |
| 结论 | 修正版离线核验 **25/25 PASS**；Q6 双单元在人工模式下**结构可构造但无任何语义校验** |

> 本轮**未调用** `load_manual_bundle`，**未执行** T3。所有结论均为**静态核验 / 代码阅读**，不是运行时通过。

---

## A. 修正版文件信息与 SHA256

| 项 | 原始版 | 修正版 |
|---|---|---|
| 路径 | `tools/topic_verifier/output/manual_first_sample/bbc_var_20261109_manual.json` | `tools/topic_verifier/output/manual_first_sample/bbc_var_20261109_manual_v2.json` |
| 大小 | 2,769 B | **2,793 B** |
| SHA256 | `0514ea3a4c336b08b56177a8e7e7a27db28d297e5b0851cd2e36ba16e20faa62` | **`1a02d19e15d43ff0fc9a5cb7d9d91e72b08b42a46cc6a89c5234402ca7bb723f`** |
| 行数 | 85 | 85 |
| 状态 | **保留，未覆盖、未删除** | 新建（`open(...,"x")` 排他创建） |

**配套产物**：

| 文件 | 大小 | SHA256 |
|---|---|---|
| `make_v2.py`（生成脚本） | 2,419 B | `6e4cab5e62a932c6ca18888c450648562ddfc521f39d3eb671e20477b902babe` |
| `offline_check_v2.py`（核验脚本） | 8,506 B | `d6346e43efed61ed652fcdaa77e618d3197ab9a26822c63668334ecf852c7fad` |
| `offline_check_v2_result.json`（核验结果） | 4,538 B | `ef1221ef514b10fc84ef6f94f10932ed0a63f779a4945f11dd1a5432692248f6` |

---

## B. 原始版与修正版差异

**生成方式**：文本级替换（`'"type":'` → `'"element_type":'`），**不重新序列化 JSON**，因此字段顺序、缩进、换行、正文、哈希声明、偏移数组全部逐字节保持。

**`diff` 输出（完整，无省略）**：

```
34c34
<           "type": "ACTOR",
---
>           "element_type": "ACTOR",
40c40
<           "type": "ACTION",
---
>           "element_type": "ACTION",
46c46
<           "type": "OUTCOME",
---
>           "element_type": "OUTCOME",
```

| 证明项 | 结果 |
|---|---|
| 变化行数 | **3 行**（第 34、40、46 行） |
| 变化性质 | **仅键名** `type` → `element_type` |
| 值是否变化 | ❌ 未变（`ACTOR` / `ACTION` / `OUTCOME` 原样保留） |
| 字节增量 | **+24 B**（`element_type` 比 `type` 长 8 字符 × 3 处 = 24） |
| 结构化等价（归一化键名后） | ✅ `True`（`make_v2.py` 断言通过） |
| 其余字段 / 正文 / span / 偏移 / 哈希声明 | ✅ 全部未动 |

---

## C. 修正版离线核验结果（25 项，全 PASS）

| # | 核验项 | 结果 | 详情 |
|---|---|---|---|
| 1 | 行数一致 | PASS | 85 行 |
| 2 | 仅 3 行发生变化 | PASS | L34 / L40 / L46 |
| 3 | 变化仅为键名 | PASS | 三处均为 `type` → `element_type` |
| 4 | JSON 可解析 | PASS | 2,793 B |
| 5 | 三个元素均为 `element_type` | PASS | `EL-BBC-001=ACTOR`；`EL-BBC-002=ACTION`；`EL-BBC-003=OUTCOME` |
| 6 | elements 内无旧 `type` | PASS | 无 |
| 7 | 全文无残留 `"type":` 键 | PASS | 0 处 |
| 8 | 枚举值保持 ACTOR/ACTION/OUTCOME | PASS | `['ACTOR','ACTION','OUTCOME']` |
| 9 | 枚举值合法 | PASS | 全部 ∈ 9 种 `ElementType` |
| 10 | 正文 SHA256 未变 | PASS | `9a2fe9ec…cd2c39` |
| 11 | 正文哈希声明未变 | PASS | 同上 |
| 12 | 正文逐字节与 v1 相同 | PASS | 178 字符 |
| 13 | span 原文未变 | PASS | `reported just two VAR errors after eight rounds of matches.` |
| 14 | span 偏移未变 | PASS | `[119, 178]` |
| 15 | 偏移与实际一致 | PASS | 实算 `[119, 178]` |
| 16 | span 唯一出现 | PASS | 1 次 |
| 17 | V-8 结论字段扫描 | PASS | 无命中 |
| 18 | ID 格式合法 | PASS | 9 个 |
| 19 | ID 唯一 | PASS | 9/9 |
| 20 | Link 关联与取值 | PASS | 3 条全部有效 |
| 21 | `verification_status` 仍为 `UNVERIFIED` | PASS | 3 条全部 |
| 22 | `claim_evidence_model` 未变 | PASS | `FACT_ABOUT_STATEMENT` |
| 23 | 无新增 Claim | PASS | 1 个 |
| 24 | 无 `derived_from_claim_id` | PASS | 未出现 |
| 25 | 时间格式与 V-7 | PASS | `2026-11-09T00:00:00Z` ≤ `2026-11-11T00:00:00Z` |

**总计：PASS = 25，FAIL = 0。**

---

## D. Q6 代码与计划对照

### D.1 计划规范（唯一出处）

| 位置 | 原文要点 |
|---|---|
| 计划 §1.7.1（第 317-330 行） | `FACT_ABOUT_STATEMENT` **强制拆为两个独立单元**：<br>· 陈述事实单元：`claim_evidence_model = FACT_ABOUT_STATEMENT`，内容为「某人是否确实作出某项陈述（陈述者 / 作出陈述的行为 / 时间 / 场合）」，可用 `E1_ATTRIBUTED_STATEMENT`，**等级永不传递给内容单元**<br>· 内容事实单元：`claim_evidence_model = FACT_ABOUT_WORLD`，内容为「陈述内容所描述的客观事实是否成立」，**必须独立核验、独立计数、独立定级、独立闸门**<br>· 两者通过 `derived_from_claim_id` 关联，**无等级传递边** |
| 计划 §1.7.2（第 335-339 行） | 陈述事实单元建议要素：`ACTOR`（陈述者）/ `ACTION`（作出陈述的行为）/ `DATE`（时间）/ `SCOPE`（场合）；**不新增** `STATEMENT_CONTENT` 类型 |
| 计划 §1.7.3（第 341-350 行） | 禁止引语自动升级：内容单元**必须有独立** `element_evidence_links`，否则落 E0/E1；`E1_ATTRIBUTED_STATEMENT` 只允许出现在陈述事实单元，`gate.py` 强制校验 |
| 计划 §7.4 Q6-a/b/c（第 1029-1031 行） | Q6-a：100% 拆为两个单元，`derived_from_claim_id` **双向可查**；Q6-b：陈述单元 E1 → 内容单元仍 E0；Q6-c：`E1_ATTRIBUTED_STATEMENT` 出现在内容单元 → 拒绝 |
| T3 验收标准 ④（第 782 行） | 「`FACT_ABOUT_STATEMENT` 100% 拆为两个单元，且两单元无等级赋值边」 |

### D.2 代码实现现状（逐项核实）

| 检查点 | 实际代码 | 结论 |
|---|---|---|
| `derived_from_claim_id` 字段声明 | `models.py:1079` `derived_from_claim_id: str \| None = None` | ✅ **模型支持该字段** |
| 该字段的校验 | `models.py:1142-1147`：**仅** `validate_id(...)` 格式校验 | ⚠️ **只校验格式，不校验被引用 claim 是否存在** |
| 人工输入能否传入 | `manual_input.py:673-676`：直接透传 `item.get("derived_from_claim_id")` | ✅ 可传入 |
| 图级校验是否检查该引用 | `models.py:1514-1583` `validate()`：检查 link/relation/conflict 的引用完整性，**但完全未检查 claim 的 `derived_from_claim_id`** | ❌ **无存在性校验** |
| `add_claim` 是否校验 | `models.py:1384-1385`：仅 `_register_entity` 注册 | ❌ 无额外校验 |
| 等级不传递校验 | **不存在**（`gate.py` 不存在；全仓无「无等级赋值边」判断） | ❌ **零实现** |
| `E1_ATTRIBUTED_STATEMENT` 强制校验 | **不存在**（`gate.py` 不存在） | ❌ **零实现** |
| 拆分逻辑（自动展开为两单元） | `claim_extractor.py` **不存在** | ❌ **零实现** |
| 测试覆盖 | `grep -rn "derived_from_claim_id" tests/` → **0 命中**；`grep -rn "FACT_ABOUT_STATEMENT" tests/` → **0 命中**；`test_claims.py` **不存在** | ❌ **零测试** |

> **关键事实**：`derived_from_claim_id` 是一个**只有字段壳、没有语义**的属性。它可以指向一个根本不存在的 claim ID 而不会被任何一层拒绝。

### D.3 八个问题的回答

| # | 问题 | 回答 | 依据 |
|---|---|---|---|
| 1 | 双单元分别需要哪些必填字段？ | **两单元必填字段完全相同**：`claim_id` / `claim_text` / `claim_evidence_model` / 至少 1 个 element（`models.py:1127-1130`）。<br>**计划额外要求**（代码不强制）：陈述单元建议含 `ACTOR`/`ACTION`/`DATE`/`SCOPE`；内容单元须有独立 `element_evidence_links`。 | `models.py:1106-1140`；计划 §1.7.1/§1.7.2 |
| 2 | 两个 Claim 的 ID 和关系字段如何设置？ | 两 `claim_id` 各自唯一（`_register_entity` 冲突即拒）。`derived_from_claim_id` 由**其中一个**指向另一个。<br>⚠️ **计划未规定方向**：§1.7.1 只说「通过 `derived_from_claim_id` 关联」；§7.4 Q6-a 说「双向可查」，但模型只有单向字段，反向只能靠扫描。**方向属规范缺口。** | `models.py:1079,1142-1147`；计划 328、1029 |
| 3 | 内容事实单元是否必须有独立 Evidence？ | **计划要求「必须有」**（否则落 E0/E1）；**代码不校验**（`gate.py` 不存在）。 | 计划 §1.7.3；`ls tools/topic_verifier/` 无 `gate.py` |
| 4 | 是否允许两个 Claim 引用同一 Evidence Span？ | **结构上允许**。`ClaimEvidenceLink.ue_id` 无「每 claim 独占」约束；`add_link` 只校验 ue 存在（`models.py:1419`）。两个 claim 可共用同一 `ue_id`，但 **element 必须各属其 claim**（`models.py:1135-1139`）。 | `models.py:1406-1425`、`1135-1139` |
| 5 | `derived_from_claim_id` 是模型支持还是仅计划文档？ | **模型支持字段本身**（`models.py:1079` + 格式校验 `:1142`），**但无任何语义校验、无任何测试**。属「字段已存在、语义未实现」。 | 见 D.2 |
| 6 | 人工模式能否直接构造双单元？ | **能构造，但不能校验**。手写两个 claim + `derived_from_claim_id` 可通过 `load_manual_bundle`（静态推定），因为没有任何一层检查它。**不经过 `claim_extractor.py` 也能"看起来"是双单元，但没有任何机制保证 Q6 不变量。** | `manual_input.py:673-676`；`models.py:1142-1147` |
| 7 | 若人工模式不支持，具体缺少什么代码能力？ | ① `claim_extractor.py`（自动拆分）；② `gate.py`（等级不传递 / `E1_ATTRIBUTED_STATEMENT` 位置校验）；③ `derived_from_claim_id` **存在性校验**（当前可指向不存在的 claim）；④ **关联方向规范**；⑤ `test_claims.py`（零测试）。 | 见 D.2 |
| 8 | 首条 R-10.3/R-10.4 span 回溯测试能否独立进行？ | **能，且必须与 ④ 分开声明**。R-10.3/R-10.4 检验的是「span 是否为 `record.raw_text` 严格子串 + 引用不错位」，由 `_find_span`（`manual_input.py:154`）与 `_check_link_span`（`models.py:1388`）执行，**与 Q6 双单元无关**。**不得**因该测试通过而声称 T3 验收 ④ 通过。 | `manual_input.py:550,741`；`models.py:1388,1562` |

---

## E. 当前人工模式支持范围

| 能力 | 支持 | 依据 |
|---|---|---|
| Record 构造（含 `raw_text` / `raw_text_sha256` 自算与防篡改） | ✅ | `manual_input.py:491-530`；`models.py:604-618` |
| Evidence 构造 + span 严格子串校验 | ✅ | `manual_input.py:531-562` |
| Claim / Element 构造 | ✅ | `manual_input.py:630-680`；`models.py:710-769` |
| Link 构造 + 二次 span 校验 | ✅ | `manual_input.py:683-790`；`models.py:1388-1404` |
| 全图一致性校验（含正文哈希重算） | ✅ | `models.py:1514-1583`，由 `manual_input.py:392` 自动调用 |
| V-8 结论字段拦截 | ✅ | `manual_input.py:76,243-249` |
| **Q6 双单元结构校验** | ❌ | 无拆分、无方向规范、无存在性校验、无等级传递校验、零测试 |
| 自动 claim 抽取 | ❌ | `claim_extractor.py` 不存在 |
| 等级计算 / 闸门 | ❌ | `gate.py` 不存在 |

---

## F. 对首条 R-10.3/R-10.4 测试的影响

**结论：无影响，可独立进行。**

| R-10.4 项 | 是否依赖 Q6 双单元 | 执行机制 |
|---|---|---|
| 1. span 是原文连续子串 | ❌ 不依赖 | `_find_span`（`manual_input.py:154-176`）+ `_check_link_span`（`models.py:1388-1404`） |
| 2. span 关联正确 record | ❌ 不依赖 | `link.record_id` + `_check_link_span` |
| 3. 可回溯到原始 URL | ❌ 不依赖 | `record.url` / `canonical_url` |
| 4. 正文/记录/claim 无错位 | ❌ 不依赖 | `add_link` 引用校验 + `validate()` G-4 |
| 5. 失败样本不得伪造 | ❌ 不依赖 | span 不存在即被拒（两道闸） |

**因此**：v2 样本可用于验证 R-10.3/R-10.4（前提是获得 T3 执行授权），但**必须显式声明「本次未验证 T3 验收 ④」**，因为：
- 该样本只有 1 个 claim，无内容事实单元；
- 即使补成双单元，也**没有代码校验**该结构是否合法。

---

## G. 尚需负责人裁决的事项

| # | 事项 | 现状 | 需裁决内容 |
|---|---|---|---|
| G-1 | Q6 双单元是否纳入首条样本 | 样本仅 1 个 claim | ① 保持单 claim，明确「本样本不覆盖 ④」；② 或另立样本专门测 ④ |
| G-2 | `derived_from_claim_id` 关联方向 | 计划未规定，模型仅单向字段 | 明确「内容单元 → 陈述单元」还是反向 |
| G-3 | 是否补 `derived_from_claim_id` 存在性校验 | 当前可指向不存在的 claim | 属 T3/T4 代码范围，本轮不动 |
| G-4 | 是否接受 59 字符 span（< `SPAN_MIN_CHARS` 80） | 人工模式不强制 | 保持 59，或扩展 span 范围 |
| G-5 | 元素类型 `OUTCOME` vs 计划建议的 `DATE`/`SCOPE` | 代码合法，语义偏离 | 是否调整（会改数据含义） |
| G-6 | v2 是否作为正式首条输入 | 已通过 25 项离线核验 | 授权后用其执行 R-10.3/R-10.4 |

---

## H. 边界声明

| 项 | 状态 |
|---|---|
| 调用 `load_manual_bundle` | ❌ **未调用** |
| 执行 T3 | ❌ 未执行 |
| HTTP / 网络 | ❌ 0 次 |
| 外部模型 / Telegram | ❌ 0 次 |
| 修改既有源码 / 测试 / 配置 / 门禁 / 计划 | ❌ 0 处 |
| 修改原始 JSON | ❌ 未改（v1 原样保留） |
| 新增 Claim / `derived_from_claim_id` / 改 `claim_evidence_model` | ❌ 均未做 |
| Git commit / add | ❌ 未执行 |
| 访问生产目录 | ❌ 未访问 |
| 新增文件 | 4 个，全部位于 `tools/topic_verifier/output/manual_first_sample/` |

---

**报告结束。修正版 25/25 离线核验通过；Q6 在人工模式下「可构造、无校验」。等待负责人对 §G 六项作出裁决。**
