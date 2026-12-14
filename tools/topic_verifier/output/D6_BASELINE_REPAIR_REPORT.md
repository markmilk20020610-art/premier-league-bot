# D-6 修复执行报告：门禁文件基线 HEAD 修正

**状态标记**：`REPAIRED` → `VERIFIED`
**执行日期**：2026-11-11
**裁决依据**：项目负责人 D-6 = `REPAIR_REQUIRED`（2026-11-11 授权）
**编号体系**：N1 §9（`N1_R06_R08_T3_PREFLIGHT_REPORT.md` 第 498 行）
**基线 HEAD**：`00629cab73325ec8ba44bb27e6d07d7e51298eab`

> 本报告仅覆盖 D-6。D-5 见 `D5_SUPERSEDED_REPAIR_REPORT.md`，两项分别独立审查。

---

## 一、授权范围（原文）

> **四、任务 C：D-6**
> 正式授权修正：`docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md`
> 仅限第 9 行及其直接必要的基线说明。
> 必须做到：
> 1. 明确原始基线 `f8c0ce44`。
> 2. 明确实际 HEAD `00629cab`。
> 3. 准确说明 `_check_link_ue_record` 在两个版本中的存在情况。
> 4. **通过 Git 直接验证两个提交的父子关系后，才允许写入相关关系说明。**
> 5. 不得改变 T3 的其他判据。
> 6. 不得修改任何源码、测试或函数实现。
> 明确禁止修改：`T2_EXTRACTION_BASELINE.md:9`（属 T2 历史快照，必须保留）。

---

## 二、执行前基线

| 项 | 值 |
|---|---|
| 目标文件 | `docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md` |
| 大小 / 行数 | 46,697 B / 768 行 |
| **修改前 SHA256** | **`6f271774c8447b7f31a1bd0469cfcc566f2c5919076a6b40e597fade21ea9da7`** |
| pre-image 副本 | `D:\tmp\d5d6\d6_before.md` |
| pre-image 校验 | 46,697 B / 768 行 / `6f271774…` —— **精确一致** ✅ |

---

## 三、前置：Git 父子关系直接验证（授权要求第 4 条）

**在写入任何关系说明之前**，先执行 Git 直接验证。以下为实测输出：

### 3.1 `git rev-parse 00629ca^`

```
$ git rev-parse 00629cab73325ec8ba44bb27e6d07d7e51298eab^
f8c0ce4461f63190a79de21933c4f9ea72823de1
```

### 3.2 `git rev-list --parents -n 1 00629ca`

```
$ git rev-list --parents -n 1 00629cab73325ec8ba44bb27e6d07d7e51298eab
00629cab73325ec8ba44bb27e6d07d7e51298eab f8c0ce4461f63190a79de21933c4f9ea72823de1
```

**字段数 = 2**（含自身）→ **父提交数 = 1** → **非 merge commit**。

### 3.3 `git cat-file -p 00629ca`（原始提交对象）

```
tree aef97c26711198724ea23a4ecf4f7df7ac5b7f71
parent f8c0ce4461f63190a79de21933c4f9ea72823de1
author markmilk20020610-art <markmilk20020610@gmail.com> 1794380384 +0800
committer markmilk20020610-art <markmilk20020610@gmail.com> 1794380384 +0800
```

### 3.4 中间提交数

```
$ git rev-list --count f8c0ce4461f63190a79de21933c4f9ea72823de1..00629cab73325ec8ba44bb27e6d07d7e51298eab
1
```

### 3.5 验证结论

| 结论 | 依据 |
|---|---|
| `00629ca` 的**唯一父提交**是 `f8c0ce44` | 3.2 字段数 = 2；3.3 `parent` 行 |
| 二者为**直接父子**，中间无其他提交 | 3.4 计数 = 1 |
| `00629ca` **不是 merge commit** | 3.2 父提交数 = 1 |
| `f8c0ce44` 是 HEAD 的**祖先** | `git merge-base --is-ancestor` → 是 |

> **只有完成上述验证后**，才在文档中写入父子关系说明。

---

## 四、前置：`_check_link_ue_record` 存在情况实测

| 版本 | 命令 | 结果 |
|---|---|---|
| `f8c0ce44` | `git show f8c0ce44:tools/topic_verifier/models.py \| grep -c '_check_link_ue_record'` | **0 处** |
| `00629ca` | `git show 00629ca:tools/topic_verifier/models.py \| grep -c '_check_link_ue_record'` | **3 处** |
| 当前工作区 | `grep -c '_check_link_ue_record' tools/topic_verifier/models.py` | **3 处** |

**`00629ca` 的改动构成**（`git show --stat`）：

```
tests/topic_verifier/test_cli.py          | 124 ++++++++++++
tests/topic_verifier/test_manual_input.py | 218 ++++++++++++++++++++-
tests/topic_verifier/test_models.py       | 316 ++++++++++++++++++++++++++++++
tools/topic_verifier/cli.py               |  35 +++-
tools/topic_verifier/manual_input.py      |  34 +++-
tools/topic_verifier/models.py            |  69 ++++++-
6 files changed, 787 insertions(+), 9 deletions(-)
```

---

## 五、修改明细

### 5.1 修改 1：第 9 行基线值

**修改前**：

```
| 基线 HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
```

**修改后**：

```
| 基线 HEAD | `00629cab73325ec8ba44bb27e6d07d7e51298eab`（原记录 `f8c0ce44…`；修正依据见下方「基线说明」） |
```

### 5.2 修改 2：直接必要的基线说明（新增 9 行，位于表头之后、`---` 之前）

新增内容（逐字）：

```markdown
> **基线说明（2026-11-11，D-6 修正）**
>
> - **原始基线**：`f8c0ce4461f63190a79de21933c4f9ea72823de1`（`chore(topic-verifier): checkpoint accepted T1 baseline`）。本文件生成时记录此值，当时准确。
> - **当前实际 HEAD**：`00629cab73325ec8ba44bb27e6d07d7e51298eab`（`fix(topic-verifier): enforce evidence record ownership`）。
> - **父子关系（Git 直接验证）**：`git rev-parse 00629ca^` → `f8c0ce4461f63190a79de21933c4f9ea72823de1`；`git rev-list --parents -n 1 00629ca` 仅 1 个父提交（**非 merge commit**）。二者为**直接父子**，中间无其他提交（`git rev-list --count f8c0ce44..00629ca` = 1）。
> - **`_check_link_ue_record` 的存在情况**：该函数在 `f8c0ce44` 的 `models.py` 中 **0 处**；在 `00629ca` 中 **3 处**（R-N1 UE↔Record 归属一致性校验，`00629ca` 新增）。
> - **修正理由**：R-10.4 第 2 项（span 须关联到正确的原始记录）的 PASS 判据明确为「`_check_link_ue_record` 通过」；第 4 项（三者不错位）的 `add_link` / `validate()` 链路亦调用该函数（R-N1 三处闭环）。若按 `f8c0ce44` 执行，第 2 项判据**无法评估**（函数不存在），第 4 项失去自动校验。故基线更新为 `00629ca`，T3 须在该提交（或其后续）上执行。
> - **本次修正范围**：仅更新基线记录并补充本说明。**未改动任何 T3 判据、风险状态、门槛或验证内容。**
```

**为何属「直接必要」**：授权要求 1~3（明确原始基线、实际 HEAD、`_check_link_ue_record` 存在情况）在表格单元格内无法容纳且会破坏表结构，故以紧随其后的引用块承载；该块**紧邻第 9 行**，不介入任何其他章节。

---

## 六、完整 diff（1 hunk / +10 / −1 / 2,121 B）

```diff
--- a/docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md
+++ b/docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md
@@ -6,10 +6,19 @@
 | 文档性质 | **启动准备记录**（不是 T3 执行报告） |
 | 当前状态 | ## **`PREPARED — T3 NOT STARTED`** |
 | 分支 | `feat/topic-verifier-v22-t2-acquisition` |
-| 基线 HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
+| 基线 HEAD | `00629cab73325ec8ba44bb27e6d07d7e51298eab`（原记录 `f8c0ce44…`；修正依据见下方「基线说明」） |
 | 前置判定 | B1-6 = **CONDITIONAL PASS** |
 | 生成日期 | 2026-11-11 |
 | 生效条件 | 负责人后续书面授权 |
+
+> **基线说明（2026-11-11，D-6 修正）**
+>
+> - **原始基线**：`f8c0ce4461f63190a79de21933c4f9ea72823de1`（`chore(topic-verifier): checkpoint accepted T1 baseline`）。本文件生成时记录此值，当时准确。
+> - **当前实际 HEAD**：`00629cab73325ec8ba44bb27e6d07d7e51298eab`（`fix(topic-verifier): enforce evidence record ownership`）。
+> - **父子关系（Git 直接验证）**：`git rev-parse 00629ca^` → `f8c0ce4461f63190a79de21933c4f9ea72823de1`；`git rev-list --parents -n 1 00629ca` 仅 1 个父提交（**非 merge commit**）。二者为**直接父子**，中间无其他提交（`git rev-list --count f8c0ce44..00629ca` = 1）。
+> - **`_check_link_ue_record` 的存在情况**：该函数在 `f8c0ce44` 的 `models.py` 中 **0 处**；在 `00629ca` 中 **3 处**（R-N1 UE↔Record 归属一致性校验，`00629ca` 新增）。
+> - **修正理由**：R-10.4 第 2 项（span 须关联到正确的原始记录）的 PASS 判据明确为「`_check_link_ue_record` 通过」；第 4 项（三者不错位）的 `add_link` / `validate()` 链路亦调用该函数（R-N1 三处闭环）。若按 `f8c0ce44` 执行，第 2 项判据**无法评估**（函数不存在），第 4 项失去自动校验。故基线更新为 `00629ca`，T3 须在该提交（或其后续）上执行。
+> - **本次修正范围**：仅更新基线记录并补充本说明。**未改动任何 T3 判据、风险状态、门槛或验证内容。**
 
 ---
 
```

**统计**：hunks = **1**；`+10 / −1`；diff = **2,121 B**。全部落在文件头部（第 6—15 行区域）。

---

## 七、修改后状态

| 项 | 值 |
|---|---|
| 大小 / 行数 | **48,232 B / 777 行**（+1,535 B / +9 行） |
| **修改后 SHA256** | **`f1f22aafcea13d2f7748c0a698e02b59d991d0865cb88a6bf87cb93ed9a31f02`** |

---

## 八、反向重建验证

**方法**：① 按索引切片删除新增的基线说明块；② 将第 9 行逆向替换回原值；③ 重算全文 SHA256。

| 步骤 | 结果 |
|---|---|
| 定位新增块 | `a = t.find('\n\n> **基线说明（2026-11-11，D-6 修正）**')` → 362；`b = t.find('\n\n---\n\n## 0. 本文件的三条底线声明')` → 1302 |
| 删除段 | 9 行，起 `'\n\n> **基线说明（2026-11-11，D-6 修正）**'` 至 `'…未改动任何 T3 判据、风险状态、门槛或验证内容。**'` |
| 第 9 行逆向替换 | 命中 **1** 次（OK） |
| 重算 SHA256 | 46,697 B / 768 行 / **`6f271774c8447b7f31a1bd0469cfcc566f2c5919076a6b40e597fade21ea9da7`** |
| 比对修改前记录 | **精确命中** ✅ |

---

## 九、授权范围外零改动核验

| 核验项 | 方法 | 结果 |
|---|---|---|
| 仅第 9 行 + 基线说明变化 | 反向重建精确命中 | ✅ |
| **T3 其他判据未变** | 见 §9.1 | ✅ |
| 未修改源码 / 测试 / 函数实现 | `git status -- tools/topic_verifier/*.py tests/` = 0 | ✅ |
| **`T2_EXTRACTION_BASELINE.md:9` 未改** | 哈希 `b5da3459…` / 49,206 B / 788 行 —— 未变 | ✅ |
| 未改 T3 状态 | `T3 NOT STARTED` 仍 4 处；第 7 行仍 `PREPARED` | ✅ |
| 未改 §3 检查清单 | 未打勾项仍 **9** 项 | ✅ |
| 未改任何风险状态 | R-10 仍 `OPEN`/`HIGH`；R-06 仍 `ACCEPTED`；R-08 仍 `CLOSED` | ✅ |

### 9.1 T3 判据未变的逐项确认

| 判据 | 位置 | 状态 |
|---|---|---|
| §3 启动检查清单 9 项 | 第 177—185 行 | ✅ 全部仍为 `- [ ]`（未打勾） |
| R-10 状态 / 严重度 | 第 316—317 行 | ✅ `OPEN` / `HIGH`（不得下调） |
| R-10.4 五项验证内容 | 第 355—361 行 | ✅ 逐字未变 |
| R-10.5 抽样口径 | 第 363 行起 | ✅ 未变 |
| R-10.5.1（D-2 裁决） | 第 372 行起 | ✅ 未变 |
| R-06 状态 | 第 67 行、第 616 行 | ✅ `ACCEPTED` / 未关闭 |
| §8 红线清单 | 第 707 行起 | ✅ 未变 |
| §10 状态总结 | 第 757 行起 | ✅ 未变（含「等待事项 = 负责人书面授权」） |

> 上述位置的行号均因新增 9 行而下移 9 行，**内容本身未变**（反向重建已证明）。

---

## 十、⚠️ 哈希级联：Closure §B.2 已失效（未授权修正）

门禁文件哈希由 `6f271774…` 变为 `f1f22aaf…`，导致 `B1-6_T2_T3_CLOSURE_EXECUTION_REPORT.md` §B.2 的「当前有效值」再次失效：

| 项 | Closure §B.2 记录（第 99—101 行、第 115 行） | 门禁实际值 | 状态 |
|---|---|---|---|
| 行数 | 768 | **777** | ❌ 不一致 |
| 大小 | 46,697 B | **48,232 B** | ❌ 不一致 |
| SHA256 | `6f271774…` | **`f1f22aaf…`** | ❌ 不一致 |

**为何本轮未修正**：D-6 授权明确限定「仅限第 9 行及其直接必要的基线说明」，且禁止「扩大至其他文件」。Closure §B.2 的同步**不在授权内**。

**建议**：与 D-1 的方案 B（若采纳）合并为同一轮，按该文件既有「版本沿革表」机制追加一行，避免反复失效。详见 `D1_D5_D6_DECISION_EXECUTION_REPORT.md` §六。

---

## 十一、状态标记

| 项 | 状态 |
|---|---|
| D-6 裁决 | **`ACCEPTED`** |
| D-6 修复 | **`REPAIRED`** |
| D-6 核验 | **`VERIFIED`** |
| Closure §B.2 同步 | **`NOT_AUTHORIZED`** |

---

**报告结束。**
