# N-1 修正与 R-06 / R-08 / T3 前置评估 — 执行报告

**任务**：N-1 修正与 R-06 / R-08 裁决材料准备
**性质**：**文档修正 + 裁决材料准备，不构成风险关闭，不构成 T3 启动**
**执行时间**：2026-11-11 15:30 — 15:37 +0800
**基线**：`feat/topic-verifier-v22-t2-acquisition` @ `00629cab73325ec8ba44bb27e6d07d7e51298eab`

---

## 1. 执行摘要

| 任务 | 结果 | 产物 |
|---|---|---|
| **A. N-1 文档措辞修正** | ✅ 完成 | `MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md`（1 处，单 hunk） |
| **B. R-08 裁决材料** | ✅ 完成 | `R08_OWNER_DECISION_BRIEF.md`（15,712 B / 296 行） |
| **C. R-06 裁决材料** | ✅ 完成 | `R06_OWNER_DECISION_BRIEF.md`（22,500 B / 350 行） |
| **D. T3 前置评估** | ✅ 完成 | `T3_PREFLIGHT_DECISION_BRIEF.md`（20,709 B / 374 行） |
| **E. 最终核验** | ✅ 14 项全通过 | 见 §6 |

### 核心结论

1. **N-1 已修正**：全仓仅 **1 处**绝对化表述（`MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md:219`），已改为带证据的位置清单；**「CLI `partial` 零生产消费者」结论不变**。
2. **R-08 建议确认关闭**（两个关闭条件均经本轮独立实测证实：`Get-Acl` 3 条显式 ACE + 凭证扫描 0 残留）。
3. **R-06 建议路径 A（允许带风险继续）**，附加 5 项强制留证义务 + 规模化触发条件（3 次 / 换机 / 第二执行者）。
4. **T3 判定 `READY_FOR_PREFLIGHT_APPROVAL`** —— 技术前置已具备，**但缺负责人书面授权，不可启动**。
5. **R-06 / R-08 / R-10 状态全部未变**；T3 未启动。

### 最终结论

# `PASS_WITH_NOTES`

---

## 2. N-1 修改前后对比

### 2.1 搜索与定位过程

| 搜索模式 | 命中位置 | 是否需修正 |
|---|---|---|
| `仅.*storage\.py:432` / `只出现在.*storage\.py:432` / `唯一.*storage\.py:432` | `MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md:219` | ✅ **需修正** |
| 同上 | `BASELINE_00629CA_FREEZE_AUDIT.md` × 3 处 | ❌ **不需修正** —— 该 3 处是冻结报告**描述"该表述过于绝对"本身**，内容正确 |
| `全仓.*partial` | `MANUAL_BUNDLE_P0_P1_P2_INDEPENDENT_REVIEW.md:291` | ❌ **不需修正** —— 该处已正确列举 `cli.py` / `test_cli.py` / `test_delivery_v12.py` / `models.py:342` / `extract_partial` 等全部同名字符串，表述准确 |
| `storage\.py:432`（全仓 md） | 仅 1 处（同上） | — |

**结论：全仓确实存在问题的绝对化表述仅 1 处。** 其余 3 处为"正确描述该问题"的元陈述，1 处为已准确的对照清单，均不应改动。

### 2.2 修改前

文件：`tools/topic_verifier/output/MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md`

| 项目 | 值 |
|---|---|
| 字节数 | 37,470 |
| 行数 | 640 |
| SHA256 | `4cfbaafdd32e57781d90ee0a3765a1e360b90f3aaf95b318c9c5a168d1de3adc` |

原文（第 219 行起）：

```
全仓 `tools/` 目录下 `partial` 仅出现在 `storage.py:432`：

```
432  if "partial" in set(idx.keys()) and idx["partial"]
```

这是 **SQLite 部分索引（partial index）的元数据判断**，与 CLI 输出字段 `partial` 同名但语义无关。除此之外**没有任何代码读取 CLI 的 `partial` 字段**。
```

**问题**：`tools/` 下 `partial` 实际出现于 5 个文件（见 §2.4 实测），"仅出现在 `storage.py:432`"为**事实错误**。

### 2.3 修改后

| 项目 | 值 |
|---|---|
| 字节数 | **38,499**（+1,029） |
| 行数 | **653**（+13） |
| SHA256 | `4a4a02f33ae09214eae2ade01da30d168f83f58fa2bd3d9e7f0960e540af9bee` |

### 2.4 精确 diff（单 hunk）

```diff
--- a/tools/topic_verifier/output/MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md
+++ b/tools/topic_verifier/output/MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md
@@ -216,13 +216,26 @@

 **`partial` 消费者检索（关键结论）**

-全仓 `tools/` 目录下 `partial` 仅出现在 `storage.py:432`：
+全仓 `tools/` 目录下，`partial` 这一标识符出现于下列位置，**没有任何一处读取 CLI 的 `partial` 字段**：
+
+| 位置 | 性质 | 是否消费 CLI 的 `partial` |
+|---|---|---|
+| `cli.py:100,103` | CLI 字段的**写入方**（生产侧） | 否 |
+| `storage.py:432` | SQLite **部分索引**（partial index）元数据判断，见下 | 否（同名异义） |
+| `models.py:342` | `SupportType.PARTIAL = "partial"`（证据支持类型） | 否（同名异义） |
+| `models.py:212` | `FetchStatus.EXTRACT_PARTIAL = "extract_partial"` | 否（同名异义） |
+| `publisher_registry.py:84` | `PUBLIC_SUFFIX_COVERAGE = "partial"`（后缀表覆盖度标注） | 否（同名异义） |
+| `acquisition.py` / `manual_paste.py` / `output_store.py` | `extract_partial` 状态字符串 | 否（同名异义） |
+
+其中 `storage.py:432` 是最易被误认的一处：

 ```
 432  if "partial" in set(idx.keys()) and idx["partial"]
 ```

-这是 **SQLite 部分索引（partial index）的元数据判断**，与 CLI 输出字段 `partial` 同名但语义无关。除此之外**没有任何代码读取 CLI 的 `partial` 字段**。
+这是 **SQLite 部分索引（partial index）的元数据判断**，与 CLI 输出字段 `partial` 同名但语义无关。
+
+> **N-1 修正（2026-11-11）**：本节此前表述为"全仓 `tools/` 目录下 `partial` 仅出现在 `storage.py:432`"，该表述**过于绝对**——遗漏了上表其余同名字符串。修正后**结论不变**：CLI 的 `partial` 字段仍**无生产消费者**。

 `Store.append_graph`（`storage.py:543-556`）**不读** `partial` / `rejected_items` / `orphan_claim_ids`，只调 `graph.validate()`。
```

**改动统计**：1 个 hunk / +14 行 / −3 行 / 净 +13 行。

### 2.5 修改范围的独立核验（无夹带证明）

| 核验方法 | 结果 |
|---|---|
| 反向重建：把新块替换回旧块，重算全文 SHA256 | **`4cfbaafd…`** —— 与修改前记录**逐字符一致** |
| 重建后字节数 / 行数 | 37,470 B / 640 行 —— 与修改前记录**完全一致** |
| diff hunk 数量 | **1 个** |
| 改动行范围 | 仅第 216–228 行区域（`partial` 消费者检索段落） |
| 是否触及 R-N6 结论 | ❌ 未触及（§9.1 表格、§12.5 边界声明均未改动） |
| 是否触及「零生产消费者」结论 | ❌ 未改变（原文保留，新增表格作为证据支撑） |

> **"反向重建哈希命中"是本节最强证据**：它证明修改前文件 = 当前文件仅替换该一段，不存在任何其他位置的改动。

### 2.6 修正后的事实依据（本轮实测）

| 位置 | 实测内容 | 是否消费 CLI `partial` |
|---|---|---|
| `cli.py:100,103` | `partial = bool(rejected_list) or bool(orphan_list)` / `"partial": partial` | 否（**写入方**） |
| `storage.py:418,432` | `if "partial" in set(idx.keys()) and idx["partial"]`（SQLite 部分索引） | 否（同名异义） |
| `models.py:342` | `class SupportType(str, Enum): PARTIAL = "partial"` | 否（同名异义） |
| `models.py:212` | `class FetchStatus(str, Enum): EXTRACT_PARTIAL = "extract_partial"` | 否（同名异义） |
| `publisher_registry.py:84` | `PUBLIC_SUFFIX_COVERAGE: Final[str] = "partial"`（后缀表覆盖度） | 否（同名异义） |
| `acquisition.py`（9 处）/ `manual_paste.py:165,1035` / `output_store.py:514` | `extract_partial` 状态字符串 | 否（同名异义） |

**结论：CLI `partial` 字段仍无任何生产消费者。** R-N6 结论与严重度不变。

---

## 3. R-08 负责人裁决材料摘要

完整材料：`tools/topic_verifier/output/R08_OWNER_DECISION_BRIEF.md`（15,712 B / 296 行 / `0401b5732815fe39616ec5ce23dc7050a60b7fa56be39ba6d63c00fe95aa4ffa`）

### 3.1 为什么标记为「待负责人确认」

**不是技术条件未满足，而是授权边界。** 新门禁文件 §0 第 2 条：「规则没有禁止」≠「负责人已经批准」；N-5.6 与 Closure §B.6.4 均写明「关闭生效须负责人书面确认，本文件不代替负责人裁决」。

状态字符串含义：`CLOSED` = 技术侧判定条件已具备；`PENDING OWNER CONFIRMATION` = 治理侧未确认，**不具关闭效力**。

### 3.2 已满足的关闭条件（本轮独立实测）

| 条件 | 证据 |
|---|---|
| ① 两处脱敏副本落盘 | 副本① 9,897 B / `3c858dc0…`；副本② 4,642 B / `f58d79e8…`，与 N-5.5 记录一致 |
| ② 原始版本访问受控 | `Get-Acl` 实测：`AreAccessRulesProtected=True`，3 条显式 ACE（SYSTEM / Administrators / 当前用户，均 FullControl），**无** Everyone / Users / Authenticated Users |

**凭证扫描（含阳性对照）**：

| 文件 | `ASIA` ID | 明文 `Signature=` | 明文 `Credential=` | 明文 `Token=` | `REDACTED` |
|---|---|---|---|---|---|
| 副本 ① | 0 | 0 | 0 | 0 | 6 |
| 副本 ② | 0 | 0 | 0 | 0 | 6 |
| 原始 ①（对照） | **2** | **2** | **2** | **2** | 0 |
| 原始 ②（对照） | **2** | **2** | **2** | **2** | 0 |

> 阳性对照证明扫描有效：原始文件各含 2 组凭证，副本全部清除。

### 3.3 未满足项

**硬性关闭条件：无未满足项。** 但有 3 项**证据边界**（非条件缺口）：

| # | 未实测项 | 影响 |
|---|---|---|
| 1 | 非管理员用户被拒绝（静态 DACL 推断，未创建测试账户） | 低 |
| 2 | 父目录 `FILE_DELETE_CHILD` 语义（可能被删，不泄露内容） | 低-中（可用性） |
| 3 | 外部备份 / 云同步不可自证 | 中 |

### 3.4 文档矛盾

**1 处，属"新旧并存"非实质冲突**：旧 `T3_STARTUP_RISK_REGISTER.md` 仍记 `OPEN`，新文件记 `CLOSED — PENDING`。新文件 §1.3 已声明"两份同时有效，差异以本文件为准；旧文件待另行授权后标 SUPERSEDED"。

### 3.5 建议

**推荐选项 D（确认关闭 + 附加条件）**：两个关闭条件均已由独立实测证实；残留风险均不影响机密性且已如实登记；拒绝关闭的边际收益低于长期 PENDING 的治理成本。

**若批准关闭，需修改 4 处文档**（新门禁文件 3 处 + Closure 1 处）；**不建议**单独修改旧文件的 R-08 行（应等整体 SUPERSEDED 授权）。

---

## 4. R-06 负责人裁决材料摘要

完整材料：`tools/topic_verifier/output/R06_OWNER_DECISION_BRIEF.md`（22,500 B / 350 行 / `378e14ba1db96f347318caccde100a95d0273d2e5b2a4e14093d3a1b3842bdda`）

### 4.1 风险事实（本轮独立复核，与原文一致）

| 脚本 | 大小 | 行数 | SHA256 | 双闸 |
|---|---|---|---|---|
| `D:\tmp\b1_6_round2_probe.py` | 19,419 B | 411 | `57ef4057882fe0a3bd9bffbe477cc4ffdcd204759aaff9411495d6f6d516fd07` | ✅ `--self-test` + `--dry-run` |
| `D:\tmp\b1_6_round3_pdf_probe.py` | 18,353 B | 415 | `9895920bc6677d838b92116c7d68f060c03d1955b88c149c18b1869a7c398cb8` | ✅ `--self-test` + `--dry-run` |

- 是否入库：`git ls-files | grep -c 'b1_6_round'` = **0**
- CI 覆盖：`grep topic_verifier\|b1_6\|probe .github/workflows/*.yml` = **0 命中**

### 4.2 深层原因：R-05 标记机制从未实现（四项事实本轮全部复核成立）

| R-05 事实 | 复核 |
|---|---|
| `def test_e[125]` 计数 | **0** |
| `slow` / `network` 标记 | **0 命中** |
| `--include-network` 是空开关 | `run_tv.py:68-69` 只 `print(...)`，不设环境变量、不影响发现与执行 |

**推论**：R-06 不是孤立脚本管理问题，而是 **R-05 + R-06 构成的完整缺口** —— 实测能力既未进测试套件，也未进版本控制。

### 4.3 `ACCEPTED` 的准确含义

`ACCEPTED` = 负责人已知悉并**明确接受该风险在本阶段存在**，**不是"已解决"、不是"已忽略"、不是"低风险"**。关闭条件（R-05 实现 + 驱动入库）**均未达成**，故不得标 `CLOSED`。

### 4.4 对 T3 的实际影响

| 路径 | 需要驱动脚本 | 结论 |
|---|---|---|
| **人工模式** | **不需要** | ✅ **不受 R-06 影响** |
| 自动模式 | 若需新增网络实测则需要 | ⚠️ 间接影响（且自动模式本身因密钥未配置 + `ai_adapter.py` 缺失而不可用） |

**无硬阻塞**。但影响会随执行次数累积：3 次以内可控；超过 3 次或换机/第二执行者时风险跃升。

### 4.5 建议

# 建议：**路径 A**（允许带风险继续），附加 3 项条件

**技术依据**：

1. T3 首条硬性动作走人工模式，**不发网络请求、不需要驱动脚本**；
2. 五项义务**已真实执行过一次并留证**：`B1-6_r06_preflight/` 12 个证据文件，两脚本 × {self-test, dry-run} × {PRIMARY, GUARDED} 全部 `returncode=0`、`script_unchanged=true`、`files_created=[]`；
3. 脚本自带双闸且已有阴性对照证明有效；
4. 路径 B 的 W-1~W-8 属 **T1 欠账**，与 T3 人工模式首条验证无因果关系；且 W-5 迁移会改变 SHA256、破坏历史证据指纹链；
5. 路径 B 需改动 `run_tv.py` 的 `discover()` 逻辑，影响现有 795 个用例的发现与执行，有回归风险。

**附加条件**：

| # | 条件 |
|---|---|
| A-1 | §6.1 的 P-1~P-6 全部强制，其中 **P-5（阴性对照）为本轮新增要求** |
| A-2 | **规模化触发条件写入门禁**：新增网络实测达 **3 次**，或出现第二执行者/第二台机器 → **必须**转路径 B |
| A-3 | R-05 / R-06 作为**独立技术债任务单独立项**，在 T3 首条验证完成后、T3 规模化之前偿还 |

---

## 5. T3 前置评估结果

完整材料：`tools/topic_verifier/output/T3_PREFLIGHT_DECISION_BRIEF.md`（20,709 B / 374 行 / `90bc90bd81e3b33d167014c96f3e50afd5a5ec1069c194a535f3e818ce576a5e`）

### 5.1 第一条硬性验证动作

**R-10.3：首条真实 claim 必须执行实际的 span 回溯验证**，发生在首条 `ElementEvidenceLink` 建立时。

代码落点（本轮核对）：

| 环节 | 位置 | 行为 |
|---|---|---|
| span 锚点约束 | `models.py:1388-1404` | `span` 非空且 `span in record.raw_text`；**不做归一化** |
| 入图强制校验 | `models.py:1444-1446` | 归属 → span → 注册，非法不入图 |
| 全图重复校验 | `models.py:1583-1586` | 绕过 `add_link` 也在此检出 |
| **关联一致性（`00629ca` 新增）** | `models.py:1406-1423` | `record_id ∈ ue.record_ids` |
| 人工模式异常承接 | `manual_input.py:356-359` | → `RejectedItem`，不静默接受 |

**执行形态**：人工模式 / 输入 JSON / `load_manual_bundle` / **网络 0 次、外部模型 0 次**。

### 5.2 PASS 标准（R-10.4 五项 + 整体 7 条）

| # | R-10.4 要求 | 判据 |
|---|---|---|
| 1 | span 是原文连续子串 | `span in record.raw_text` 且 `find() >= 0` |
| 2 | 关联到正确 Record | `record_id ∈ ue.record_ids` |
| 3 | 可回溯到原始 URL | `url` / `canonical_url` 非空且与声明入口一致 |
| 4 | 三者不错位 | `add_link` + `validate()` 全通过 |
| 5 | 不得伪造成功 | `extract_partial` / `fetch_blocked` / `PARSER_UNAVAILABLE` 必须自然失败 |

整体 PASS 另需：`rejected_count==0`、`validate()` 通过、`orphan_claim_ids==[]`、七字段表完整、哈希落盘、**明确声明仅覆盖 1 publisher**。

### 5.3 FAIL 停止条件（R-10.6，7 条）

`span not in raw_text` / `record_id` 不属 UE / URL 为空或不一致 / 四者关联错位 / 用标题摘要填补正文 / `raw_text_sha256` 不符 / `validate()` 抛错 → **立即停止，保留现场，报告负责人，不得改写为"已知限制"继续**。

### 5.4 失败后的隔离要求

| 层 | 要求 |
|---|---|
| 输入层 | 失败样本原地保留，不删不改不覆盖 |
| 代码层 | **不修改任何源码/测试** |
| 数据层 | 不写正式数据库，验证期间不用 `--db` |
| 文档层 | R-10 保持 `OPEN`，不改风险状态 |
| 存放 | 失败样本放仓库外 `D:\tmp\t3_fail_<ts>\`，**不纳入版本控制** |

### 5.5 R-10.8 对关闭的限制（关键）

关闭条件三项**同时**满足方可关闭：① 首条 span 回溯通过；② **7 publisher 抽样全部 MATCH**；③ 负责人书面确认。

| 条件 | 首条验证能否满足 |
|---|---|
| ① | ✅ 可以 |
| ② | ❌ **不能**（仅 1 个 publisher） |
| ③ | ❌ 不能（治理动作） |

> **即使首条 PASS，R-10 仍必须保持 `OPEN` / HIGH。首条验证只满足 3 个条件中的 1 个。**

### 5.6 R-06 / R-08 对 T3 启动的影响

| 条目 | 是否硬阻塞 | 说明 |
|---|---|---|
| R-06 | ❌ 否 | 首条动作走人工模式，不需要驱动脚本 |
| R-08 | ❌ 否 | 数据安全条目，与功能验证无技术耦合；引用 C-03 须用脱敏副本 |
| **负责人书面授权** | ✅ **是**（唯一硬阻塞） | 门禁清单第 11 项 |

### 5.7 ⚠️ 必须提请裁决的前置问题：BBC span 59 < 80

| 项 | 值 |
|---|---|
| `SPAN_MIN_CHARS` | **80**（`acquisition.py:119`） |
| BBC v4 span 长度 | **59**（`reported just two VAR errors after eight rounds of matches.`） |
| 是否满足代码强制 | ✅ 满足（`_check_link_span` 不检查 80 字符门槛） |
| 80 门槛适用对象 | `ExtractionGate` 的 `meets_span`（**自动抽取路径**） |
| 后果 | 可用于验证**回溯机制**，**不得**用于主张 E-1 的 ≥80 字符门槛已满足 |

### 5.8 前置评估结论

# `READY_FOR_PREFLIGHT_APPROVAL`

技术前置已具备，可申请启动授权；**尚不可启动**（缺负责人书面授权）。

---

## 6. Git 和工作区完整性检查

### 6.1 14 项核验清单

| # | 检查项 | 要求 | 实测 | 判定 |
|---|---|---|---|---|
| 1 | HEAD | `00629cab73325ec8ba44bb27e6d07d7e51298eab` | 同 | ✅ |
| 2 | 分支 | `feat/topic-verifier-v22-t2-acquisition` | 同 | ✅ |
| 3 | staged | 0 | `git diff --cached --name-only \| wc -l` = 0 | ✅ |
| 4 | `.gitignore` | 未变化 | 6,061 B / `180776c17088e4e0fb9818292a164221252d3e67439904de57bf3577167c393c`（与冻结基线一致） | ✅ |
| 5 | 原有 25 项 untracked | 均在位 | `grep -c '^??'` = **25** | ✅ |
| 6 | 源码修改 | 0 | `git status -- tools/` 无 `M` 条目 | ✅ |
| 7 | 测试修改 | 0 | `git status -- tests/` 无 `M` 条目 | ✅ |
| 8 | N-1 修改范围 | 符合授权 | 仅 1 文件 1 hunk，反向重建哈希命中 | ✅ |
| 9 | R-06 状态 | 未变化 | `ACCEPTED`，**未关闭**（门禁文件第 67 行） | ✅ |
| 10 | R-08 状态 | 未变化 | `CLOSED — PENDING OWNER CONFIRMATION`（第 69、427、464 行） | ✅ |
| 11 | R-10 状态 | 未变化 | `OPEN` / **HIGH**（第 307、381 行） | ✅ |
| 12 | T3 状态 | 未启动 | `PREPARED — T3 NOT STARTED`（第 7、155 行） | ✅ |
| 13 | 网络请求 | 0 | 仅本地文件读取 + `Get-Acl`（本地 ACL 查询，非网络） | ✅ |
| 14 | Git 写操作 | 0 | 未执行 add / commit / push / fetch / pull / merge / rebase / reset / checkout / switch / amend | ✅ |

### 6.2 本轮实际改动的文件（时间戳 + 内容双重确认）

```
15:31  38,499  tools/topic_verifier/output/MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md   ← 修改（N-1）
15:33  15,712  tools/topic_verifier/output/R08_OWNER_DECISION_BRIEF.md                 ← 新建
15:34  22,500  tools/topic_verifier/output/R06_OWNER_DECISION_BRIEF.md                 ← 新建
15:35  20,709  tools/topic_verifier/output/T3_PREFLIGHT_DECISION_BRIEF.md              ← 新建
15:37  本报告                                                           ← 新建
```

`find . -newermt '2026-11-11 15:31:00'` 输出**恰好**上述 4 个既有产物 + 本报告，**无其他文件被触碰**。

### 6.3 文件路径、大小、SHA256 汇总

| 文件 | 字节 | 行数 | SHA256 | 状态 |
|---|---|---|---|---|
| `tools/topic_verifier/output/MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md` | 38,499 | 653 | `4a4a02f33ae09214eae2ade01da30d168f83f58fa2bd3d9e7f0960e540af9bee` | 修改（前 37,470 / `4cfbaafd…`） |
| `tools/topic_verifier/output/R08_OWNER_DECISION_BRIEF.md` | 15,712 | 296 | `0401b5732815fe39616ec5ce23dc7050a60b7fa56be39ba6d63c00fe95aa4ffa` | 新建 |
| `tools/topic_verifier/output/R06_OWNER_DECISION_BRIEF.md` | 22,500 | 350 | `378e14ba1db96f347318caccde100a95d0273d2e5b2a4e14093d3a1b3842bdda` | 新建 |
| `tools/topic_verifier/output/T3_PREFLIGHT_DECISION_BRIEF.md` | 20,709 | 374 | `90bc90bd81e3b33d167014c96f3e50afd5a5ec1069c194a535f3e818ce576a5e` | 新建 |
| `tools/topic_verifier/output/N1_R06_R08_T3_PREFLIGHT_REPORT.md` | 见交付回执 | — | 见交付回执 | 新建（本报告） |

> 全部位于 `tools/topic_verifier/output/`，该目录被 `.gitignore` 忽略，**不产生新的 untracked 条目，不影响工作区状态**。

### 6.4 门禁文件未被修改（哈希确认）

| 文件 | 字节 | SHA256 | 与冻结基线 |
|---|---|---|---|
| `docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md` | 43,483 | `28ec5cc397243f25a773a5b0fea3acf7c7a90ad6dcb7bd9f0798b2d1c9567c99` | ✅ 未变 |
| `docs/reports/T3_STARTUP_RISK_REGISTER.md` | 23,171 | `af67a6e2120fb32801b6ec6f106410ecce653d0057558fb550d2bf06569616fc` | ✅ 未变 |
| `docs/reports/T2_EXTRACTION_BASELINE.md` | 49,206 | `b5da3459cebb9ad55715735dbba64d78ba6ea17a917f77fc4aa26e4421e1ea02` | ✅ 未变 |
| `docs/reports/B1-6_T2_T3_CLOSURE_EXECUTION_REPORT.md` | 20,195 | `07b4e5bbc1645290db7831f6f3fc9e0c5aac0f65b74327134a2ef12956c1ecf9` | ✅ 未变 |

---

## 7. 本轮实际操作清单

### 7.1 已执行的操作（全部）

| # | 操作 | 类型 |
|---|---|---|
| 1 | `grep` 搜索绝对化表述（全仓 md） | 只读 |
| 2 | `sed` / `Read` 读取文档上下文 | 只读 |
| 3 | 计算修改前 SHA256 | 只读 |
| 4 | **`Edit` 修改 `MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md` 1 处** | **写（唯一授权修改）** |
| 5 | 计算修改后 SHA256 + 反向重建验证 | 只读 |
| 6 | `difflib` 生成 unified diff | 只读 |
| 7 | `grep` 核验 `partial` 全部出现位置 | 只读 |
| 8 | 读取 `models.py` / `storage.py` / `publisher_registry.py` / `run_tv.py` 相关行 | 只读 |
| 9 | 计算 2 原始 + 2 脱敏副本 SHA256 | 只读 |
| 10 | **`Get-Acl` 查询 2 个原始 JSON 的 ACL** | 只读（本地 ACL 查询） |
| 11 | 正则扫描凭证残留（含阳性对照） | 只读 |
| 12 | 计算 2 个驱动脚本 SHA256 / 行数 / 开关 | 只读 |
| 13 | `git ls-files` / `grep .github/workflows` 核验入库与 CI | 只读 |
| 14 | 读取 `B1-6_r06_preflight/09_summary.json` | 只读 |
| 15 | `git status` / `rev-parse` / `diff` / `show` 等只读 Git 命令 | 只读 |
| 16 | 新建 3 份裁决材料 + 1 份执行报告 | 写（授权范围内新建） |

### 7.2 未执行的操作（逐项为 0）

| 项目 | 计数 |
|---|---|
| 网络请求（HTTP/HTTPS） | **0** |
| 外部模型 / API 调用 | **0** |
| Telegram 操作 | **0** |
| SQLite 写入 | **0** |
| 访问 `D:\premier-league-bot` | **0** |
| Git add | **0** |
| Git commit | **0** |
| Git push | **0** |
| fetch / pull | **0** |
| merge / rebase / reset | **0** |
| checkout / switch / amend | **0** |
| 修改 Python 源码 | **0** |
| 修改测试代码 | **0** |
| 修改 `.gitignore` | **0** |
| 删除文件 | **0** |
| 移动 / 重命名文件 | **0** |
| 清理 untracked | **0** |
| 修改 R-06 / R-08 / R-10 状态 | **0** |
| 启动 T3 | **0** |
| 执行 T3 测试 | **0** |

### 7.3 写操作总览

| 类型 | 数量 | 明细 |
|---|---|---|
| 修改既有文件 | **1** | `MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md`（N-1，1 hunk） |
| 新建文件 | **4** | 3 份裁决材料 + 本报告 |
| 合计写操作 | **5** | 全部在 `tools/topic_verifier/output/`（gitignored） |

---

## 8. 尚未解决的风险和门禁

### 8.1 风险状态（本轮未改变任何一项）

| 条目 | 状态 | 严重度 | 本轮是否处置 |
|---|---|---|---|
| **R-10** span 回溯盲区 | `OPEN` | **HIGH** | ❌ 仅准备评估材料，未关闭 |
| **R-09** `ai_adapter.py` 缺失 | `OPEN` | HIGH | ❌ 未涉及 |
| **R-06** 手工驱动技术债 | `ACCEPTED` | MEDIUM | ❌ 仅准备裁决材料 |
| **R-08** 预签名 URL | `CLOSED — PENDING OWNER CONFIRMATION` | MEDIUM | ❌ 仅准备裁决材料 |
| **R-05** 标记机制未实现 | `ACCEPTED` | MEDIUM | ❌ 未涉及 |
| **R-U1** 时间敏感 flaky | 未关闭 | MAJOR（测试基础设施） | ❌ 未涉及 |
| **R-U2** `element_id` 归属不查 | 未关闭 | MINOR | ❌ 未涉及 |
| **R-U5 / R-N2** V-8 变体键名 | 未关闭 | MINOR | ❌ 未涉及 |
| **R-N3** 未知键无 warning | 未关闭 | MINOR | ❌ 未涉及 |
| **R-N6** `partial` 零生产消费者 | 未关闭 | MAJOR | ⚠️ 仅修正文档措辞，**结论与严重度不变** |
| **E-5** 登录墙样本 | BLOCKED（0/2） | — | ❌ 未涉及 |
| **T3** | `PREPARED — T3 NOT STARTED` | — | ❌ 未启动 |

### 8.2 本轮发现的新问题（NOTES）

| # | 问题 | 性质 | 是否需立即处理 |
|---|---|---|---|
| **NEW-1** | 新门禁文件表头记录 `基线 HEAD = f8c0ce4461f63190a79de21933c4f9ea72823de1`，而当前 HEAD 已推进至 `00629ca…`。该值在生成时准确，现属**文档陈旧** | 文档陈旧 | ❌ 否。**本轮未获授权修改门禁文件**，仅登记 |
| **NEW-2** | BBC v4 样本 span 长度 **59 < 80**（`SPAN_MIN_CHARS`）。虽满足代码强制，但**不能用于主张 E-1 门槛通过** | 语义边界 | ⚠️ 需负责人在 T3 授权时明确其定位 |
| **NEW-3** | 旧 `T3_STARTUP_RISK_REGISTER.md` 仍未标 `SUPERSEDED`，与新门禁文件并存 | 治理待决 | ❌ 否。需负责人单独授权 |

### 8.3 明确未解决的边界

| 边界 | 说明 |
|---|---|
| `partial` 不是发布闸门 | `Store.append_graph` 不读 `partial` / `rejected_items` / `orphan_claim_ids` |
| 人工模式 ≠ 自动提取验收 | `ManualBundle.graph` 不能冒充 `claim_extractor.py` 自动提取 |
| 首条验证 ≠ R-10 关闭 | R-10.8 三项条件仅满足 1 项 |
| 单条负向验证 ≠ E-4 已验证 | 负向只证明拒绝有效，不证明正向可回溯 |

---

## 9. 需要负责人作出的明确决策

| # | 决策事项 | 选项 | 建议 | 影响 |
|---|---|---|---|---|
| **D-1** | **是否授权启动 T3** | 授权 / 暂不授权 | 待 D-2 ~ D-4 明确后再授权 | 唯一硬阻塞 |
| **D-2** | **BBC 59 字符 span 的定位** | ① 仅用于机制验证，不得主张 E-1 门槛 ② 另备 ≥80 字符样本 | **①** | 防止后续误读 |
| **D-3** | **R-06 处置** | 路径 A（带风险继续）/ 路径 B（先关闭） | **路径 A** + 附加条件 A-1~A-3 | 影响 T3 后续网络实测留证要求 |
| **D-4** | **R-08 是否确认关闭** | 确认关闭 / 维持 PENDING / 要求补实测 | **确认关闭（选项 D）** | 若关闭需改 4 处文档 |
| **D-5** | **旧风险登记文件是否标 `SUPERSEDED`** | 是 / 否 / 延后 | 延后至 T3 首条验证后 | 影响文档权威关系 |
| **D-6** | **门禁文件 `基线 HEAD` 是否更新为 `00629ca`** | 是 / 否 | **是**（需单独授权修改门禁文件） | 影响基线可追溯性 |

> 以上 6 项**均未由执行方自行决定**。本轮仅提供材料与建议。

---

## 10. 下一步建议

### 10.1 建议的决策顺序

```
D-2（span 定位）→ D-4（R-08）→ D-3（R-06）→ D-1（T3 授权）
                                          ↓
                                    D-6（HEAD 更新）
                                          ↓
                                  T3 首条 span 回溯验证
```

**理由**：D-2 是语义前提（避免后续误读）；D-4/D-3 是风险评估前提（决定 T3 的留证要求）；D-1 是最终授权；D-6 应在授权同时完成，使门禁文件与实际基线一致。

### 10.2 各决策的具体建议

| # | 建议 | 依据 |
|---|---|---|
| D-1 | **在 D-2~D-4 明确后再授权** | 避免带着未定语义启动 |
| D-2 | **采纳①**：BBC 样本仅用于 R-10.3/R-10.4 机制验证 | 59 < 80，不能支撑 E-1 门槛结论 |
| D-3 | **路径 A** + A-1（P-5 阴性对照强制）+ A-2（3 次/换机/第二执行者触发转 B）+ A-3（R-05/R-06 独立立项） | 见 §4.5 五项技术依据 |
| D-4 | **确认关闭（选项 D）**，并在关闭记录中保留 3 项残留风险声明 | 见 §3.5 |
| D-5 | 延后至 T3 首条验证后 | 避免过早改变权威关系 |
| D-6 | **是**，需单独授权修改门禁文件表头 | 使基线可追溯 |

### 10.3 T3 启动后的第一件事

**R-10.3：首条真实 claim 的 span 回溯验证。**

执行要点（详见 `T3_PREFLIGHT_DECISION_BRIEF.md` §1–§5）：

1. 输入：BBC v4 JSON（SHA256 `ef56db43…`）
2. 调用：`load_manual_bundle()`，**不发网络请求**
3. 必须验证：`span in raw_text`、`record_id ∈ ue.record_ids`、URL 可回溯、四者不错位、不得伪造
4. 记录七字段表（`publisher` / `url` / `record_id` / `raw_text_sha256` / `span` / `match_result` / `failure_reason`）
5. 失败即停止（R-10.6），保留现场，报告负责人

### 10.4 明确不建议

| # | 不建议 | 理由 |
|---|---|---|
| 1 | 把本轮文档工作表述为"风险已关闭" | R-06 / R-08 / R-10 状态全部未变 |
| 2 | 把本轮表述为"T3 已启动" | T3 状态仍 `NOT STARTED` |
| 3 | 把首条 span 回溯 PASS 表述为"R-10 已关闭" | R-10.8 三项条件仅满足 1 项 |
| 4 | 把 BBC 单条负向验证扩大解释为 E-4 已在真实正文验证 | 负向 ≠ 正向 |
| 5 | 为关闭 R-08 而创建临时用户账户做实测 | 改变主机账户状态，超出必要范围 |
| 6 | 把 R-05/R-06 的偿还在本轮一并处理 | 属 T1 欠账，需单独授权且涉及测试基础设施改动 |

---

## 11. 最终结论

# `PASS_WITH_NOTES`

### 11.1 判定依据

| 维度 | 结果 |
|---|---|
| 任务 A（N-1 修正） | ✅ 完成。1 处修正，单 hunk，反向重建哈希命中，无夹带 |
| 任务 B（R-08 材料） | ✅ 完成。6 个必答问题全部回答，条件逐项实测 |
| 任务 C（R-06 材料） | ✅ 完成。8 项内容齐全，路径 A/B 对比，给出技术依据明确的建议 |
| 任务 D（T3 评估） | ✅ 完成。7 项要求齐全，未执行 T3 |
| 14 项完整性核验 | ✅ 全部通过 |
| 源码 / 测试 / `.gitignore` 修改 | **0** |
| Git 写操作 | **0** |
| 风险状态变更 | **0** |
| T3 启动 | **0** |

### 11.2 为何是 PASS_WITH_NOTES 而非 PASS

存在 **3 项需负责人确认的非阻断事项**：

| # | 事项 |
|---|---|
| NEW-1 | 门禁文件记录的 `基线 HEAD` 已陈旧（`f8c0ce44` vs `00629ca`），本轮无授权修改 |
| NEW-2 | BBC span 59 < 80，需明确其"仅用于机制验证"的定位 |
| NEW-3 | 旧风险登记文件未标 `SUPERSEDED`，新旧并存 |

这三项**均不影响本轮交付物的正确性**，但都需要负责人知晓并决策，故不判 `PASS`。

### 11.3 为何不是 FAIL / NEEDS_REVIEW

- **FAIL**：无功能回归、无边界违规（14 项核验全通过，写操作仅 5 次且全部在 gitignored 目录）
- **NEEDS_REVIEW**：无证据不足或无法对应的项目。所有哈希、路径、状态均已实测确认

---

## 12. 交付物清单

| 文件 | 字节 | 行数 | SHA256 |
|---|---|---|---|
| `tools/topic_verifier/output/N1_R06_R08_T3_PREFLIGHT_REPORT.md` | 见回执 | — | 见回执 |
| `tools/topic_verifier/output/R08_OWNER_DECISION_BRIEF.md` | 15,712 | 296 | `0401b5732815fe39616ec5ce23dc7050a60b7fa56be39ba6d63c00fe95aa4ffa` |
| `tools/topic_verifier/output/R06_OWNER_DECISION_BRIEF.md` | 22,500 | 350 | `378e14ba1db96f347318caccde100a95d0273d2e5b2a4e14093d3a1b3842bdda` |
| `tools/topic_verifier/output/T3_PREFLIGHT_DECISION_BRIEF.md` | 20,709 | 374 | `90bc90bd81e3b33d167014c96f3e50afd5a5ec1069c194a535f3e818ce576a5e` |
| `tools/topic_verifier/output/MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md`（修改后） | 38,499 | 653 | `4a4a02f33ae09214eae2ade01da30d168f83f58fa2bd3d9e7f0960e540af9bee` |
| 同上（修改前） | 37,470 | 640 | `4cfbaafdd32e57781d90ee0a3765a1e360b90f3aaf95b318c9c5a168d1de3adc` |

---

**执行完成。立即停止，等待负责人审阅报告并给出新的书面授权。**

本轮不构成 T3 启动授权，不构成风险关闭，不构成源码修改授权，不构成 Git 提交授权。
