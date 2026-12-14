# ManualBundle P0/P1/P2 + R-N1 最终独立只读审查报告

- 审查类型：独立只读审查（Independent Read-only Review）
- 审查对象：当前工作区**未提交**的 ManualBundle 安全补丁（P0 孤立 Claim 识别 / P1 V-8 黑名单 / P2 CLI 部分结果信号 / R-N1 UE↔Record 归属一致性）
- 开发目录：`D:\yuewei-intelligence-dev`
- 分支：`feat/topic-verifier-v22-t2-acquisition`
- HEAD：`f8c0ce4461f63190a79de21933c4f9ea72823de1`
- 审查方式：静态阅读 + **独立运行时探针**（不看测试名称，直接构造业务对象观察真实返回值与异常）
- 审查结论：**PASS**（可向负责人申请 Git 提交授权；**不代表已获得提交授权**）

> **边界声明（先行）**
>
> 1. 本轮未修改任何源码、测试、配置、文档、样本文件。
> 2. 本轮未执行 `git add` / `commit` / `push` / `reset` / `checkout` / `stash`，`staged` 区为空。
> 3. 本轮未执行 T3，未发送任何 HTTP/HTTPS 请求，未调用 DeepSeek 或任何外部模型/API，未发送 Telegram，未写入 SQLite。
> 4. 本轮未访问 `D:\premier-league-bot` 生产目录。
> 5. **PASS 只表示"可以申请提交授权"，不表示"已获得提交授权"，也不表示具备发布能力、不表示 T3 已启动、不表示 R-10 已关闭。**

---

## 1. 审查对象与九文件 SHA256

### 1.1 九文件口径说明

本轮"九文件"= **6 个本轮核心补丁文件** + **3 个必须证明"未被改动"的关联文件**。

后三者本身**不是**补丁目标，把它们纳入是因为：R-N1 的修复是否真正在存储边界生效，取决于 `storage.py` 的 `validate()` 调用点；R-U1 的根因定位依赖 `output_store.py` 的文件名生成规则；人工兜底链路的上下文依赖 `manual_paste.py`。**必须用哈希证明这三个文件在四轮补丁中一次都没有被碰过**，否则"最小修改"的声明无法成立。

### 1.2 九文件哈希（工作区 vs HEAD）

| # | 文件 | 工作区字节 | 工作区 SHA256 | HEAD 字节 | HEAD SHA256 | 状态 |
|---|---|---|---|---|---|---|
| 1 | `tools/topic_verifier/models.py` | 73,815 | `96ec7e5306f64f04881a5706174fe3ab1b761a9a28132da07a9be56fb8752243` | 70,078 | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` | **已修改** |
| 2 | `tools/topic_verifier/manual_input.py` | 41,444 | `dbc821137574ac2efa988edc603e533e71085e4a7ae180c818fafa672cf6e174` | 39,328 | `4b89ffc805d361cbc00093809e1abf95df4fcd5fc9a0456b78f4eee580edefc3` | **已修改** |
| 3 | `tools/topic_verifier/cli.py` | 8,182 | `28b54868aa973bd85ca097238536ccdfe6caf049ba3e2ccc9c32065f7db334c7` | 6,588 | `5735f7d27d4053a56324116b57b7ba189c0cf895327ae0220332c00d781c36b0` | **已修改** |
| 4 | `tests/topic_verifier/test_models.py` | 61,360 | `0d319cffd18076e6879a797574350909c4b2c49a0d31564fae10549db42357b9` | 47,003 | `feb722522c58349ea479699aa781bde917188b8a74507359fecaa70e27b75def` | **已修改** |
| 5 | `tests/topic_verifier/test_manual_input.py` | 57,572 | `654f3f3752d3a821be2bb21400b1f8a4a14bdb1d0f9ec22474e251ae795a8ef9` | 48,073 | `1b031c3c4547980907bda929b78af735858723acf2e5c89a6a19e6e97ca56813` | **已修改** |
| 6 | `tests/topic_verifier/test_cli.py` | 17,654 | `420a3576d16c84486903ea4966f46e18a5471d97f161477fa7cfdd6c1b82a807` | 11,724 | `cc5259d79ea60f369d72f628827e3dccebf121d2712d4a3d4cbf45d7641fdfaf` | **已修改** |
| 7 | `tools/topic_verifier/output_store.py` | 26,437 | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` | —（untracked） | — | **未修改**（R-U1 根因载体） |
| 8 | `tools/topic_verifier/manual_paste.py` | 44,259 | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` | —（untracked） | — | **未修改** |
| 9 | `tools/topic_verifier/storage.py` | 52,185 | `cb728afabf8e32e3f8b4825dffd7e980819d0de0e5f303b5f838ff4e8993ab08` | —（untracked） | — | **未修改** |

> 第 7–9 项为 untracked 文件（T1/B1-x 阶段产物），无 HEAD 版本可比。其"未修改"的判据是：**与前几轮报告中记录的 SHA256 完全一致**（见 §9 交叉核对）。

### 1.3 补充核对文件（非九文件，但影响结论）

| 文件 | 字节 | SHA256 | 说明 |
|---|---|---|---|
| `.gitignore` | 6,061 | `180776c17088e4e0fb9818292a164221252d3e67439904de57bf3577167c393c` | tracked 修改，**B1-4 遗留**，本轮未触碰（HEAD `77965600…`） |
| `tests/topic_verifier/test_manual_paste.py` | 64,221 | `a0137c3f7c8d8e0e0f9eae3646400dd9ff9fb0452c73db75d36ca0ae3154c77e` | untracked，**未修改**（R-U1 所在文件） |
| `tests/topic_verifier/fixtures.py` | 6,714 | `91ae6828c672e14b9c879a08849cfda0ffe1665d2d3551361ee056f8194dabf9` | untracked，**未修改** |
| `bbc_var_20261109_manual_v4.json` | 2,783 | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` | 正向样本，**未修改** |
| `bbc_var_20261109_manual_v4_negative_span.json` | 2,773 | `9e4c91f4c20b1c790f159a815902d30fbd07da8661d3bf3685d29be8a1dd314d` | 负向样本，**未修改** |

---

## 2. 实际 diff 摘要

### 2.1 总体统计（`git diff --stat`）

```
 .gitignore                                |   4 +
 tests/topic_verifier/test_cli.py          | 124 ++++++++++++
 tests/topic_verifier/test_manual_input.py | 218 ++++++++++++++++++++-
 tests/topic_verifier/test_models.py       | 316 ++++++++++++++++++++++++++++++
 tools/topic_verifier/cli.py               |  35 +++-
 tools/topic_verifier/manual_input.py      |  34 +++-
 tools/topic_verifier/models.py            |  69 ++++++-
 7 files changed, 791 insertions(+), 9 deletions(-)
```

其中**与本轮 P0/P1/P2/R-N1 直接相关的是 6 个文件、791 − 4 = 787 行**；`.gitignore` 的 4 行为 B1-4 遗留。

### 2.2 `models.py`（+66 / −3）—— 变更块逐条核对

| diff 块 | 位置 | 内容 | 归属 |
|---|---|---|---|
| `@@ -1405,0 +1406,19 @@` | 新增 `_check_link_ue_record`（19 行） | R-N1 核心校验方法 | R-N1 |
| `@@ -1407 +1426 @@` | `add_link` docstring 首行 | 加入 R-N1 说明 | R-N1 |
| `@@ -1409,2 +1428,2 @@` | `add_link` docstring 校验顺序 | 改为"引用存在性 → UE↔Record 归属 → 严格子串 → 身份冲突" | R-N1 |
| `@@ -1423,0 +1443,2 @@` | `add_link` 内 `:1443-1444` | 注释 + `self._check_link_ue_record(link)` | R-N1 |
| `@@ -1559,0 +1581,3 @@` | `validate()` 内 `:1581-1583` | 注释 + `self._check_link_ue_record(link)` | R-N1 |
| `@@ -1584,0 +1609,36 @@` | 新增 `orphan_claim_ids`（36 行含注释） | P0 属性 + R-N1 第 4 条件 | P0 / R-N1 |
| `@@ -1595,0 +1656,3 @@` | `stats()` 末尾 | `"orphan_claim_count"` | P0 |

**结论：`models.py` 的 7 个变更块全部可归属到 P0 或 R-N1，无夹带修改。**

### 2.3 `manual_input.py`（+33 / −1）—— 变更块核对

唯一实质变更是 `FORBIDDEN_CONCLUSION_FIELDS`（`:89-110`）从 4 项扩到 14 项，以及配套的 docstring 说明（`:85-88`）。**R-N1 轮未修改此文件**——这是本轮重点确认项之一：R-N1 需要的"人工输入路径拒绝"能力，由 `:356-359` 既有的 `except ModelValidationError` 自动承接，**无需新增代码**。

### 2.4 `cli.py`（+32 / −3）

`_result_payload` 新增 `orphan_claim_ids` 形参、`partial` 计算、`rejected_count` / `orphan_claim_ids` / `orphan_claim_count` 三个输出键；模块 docstring 新增 `ok` / `partial` 语义分离说明。`"ok": True` 保持硬编码（`:102`）。

### 2.5 测试文件（+316 / +218 / +124）

`test_models.py` +316 行（P0 8 用例 + R-N1 8 用例 + `test_graph_stats` 断言追加）、`test_manual_input.py` +218 行（P1 黑名单 5 用例改写/新增 + R-N1 6 用例）、`test_cli.py` +124 行（`TestPartialFlag` 6 用例）。**均为新增测试，无删除既有用例**（`test_manual_input.py` 的 `-1` 行是 `test_similar_but_legal_field_not_flagged` 的断言对象改写，已在 P1 报告中说明）。

---

## 3. R-N1 三处闭环审查

### 3.1 三处闭环的代码事实

**第一处：`add_link()` 入图约束（`models.py:1425-1447`）**

```
1431  claim = self.claims.get(link.claim_id)          → 缺失则 ModelValidationError
1434  claim.element_by_id(link.element_id) is None    → 缺失则 ModelValidationError
1438  link.ue_id not in self.underlying_evidences      → 缺失则 ModelValidationError
1440  record = self.records.get(link.record_id)        → 缺失则 ModelValidationError
1444  self._check_link_ue_record(link)                 ← R-N1 新增
1446  self._check_link_span(link, record)
1447  self._register_entity(self.links, link, ...)
```

**审查判定**：
- ✅ **UE 存在性检查确实先于归属检查**（`:1438` < `:1444`），因此 `_check_link_ue_record` 内部直接索引 `self.underlying_evidences[link.ue_id]`（`:1418`）**不会抛 KeyError**。
- ✅ **Record 存在性检查确实先于归属检查**（`:1440` < `:1444`），且 `record` 变量在 `:1446` 被 `_check_link_span` 复用，无重复查询。
- ✅ **归属检查先于 `_register_entity`**（`:1444` < `:1447`）——这是关键：非法 link 在写入 `self.links` **之前**就被拒绝，**不存在"先入图再回滚"的部分入图状态**。运行时探针 `A3_foreign` 的 `graph_unchanged=true` 直接证明这一点。
- ✅ **归属检查先于身份冲突判定**——因为 `_register_entity` 在最后一行。这意味着"同 `link_id` 换错 `record_id`"不会走进幂等分支，而是被归属检查直接拒绝。运行时探针 `A5_idempotent_bypass` 实测：拒绝，且原有合法 link 仍在（`kept_ue="u1"`、`link_count=1`），**未被覆盖**。

**第二处：`validate()` 全图校验（`models.py:1535-1586`）**

```
1572  claim 存在性
1575  要素归属存在性
1577  ue 存在性
1579  record 存在性
1583  self._check_link_ue_record(link)   ← R-N1 新增
1586  self._check_link_span(...)
```

**审查判定**：
- ✅ 顺序正确：`ue`（`:1577`）与 `record`（`:1579`）存在性都在 `:1583` 之前，`_check_link_ue_record` 的裸索引安全。
- ✅ **能发现绕过 `add_link()` 的错误关联**。运行时探针 `A4_bypass` 直接往 `graph.links` 字典塞入伪造 link（`lnk_forged`），`validate()` 抛 `ModelValidationError: link lnk_forged 的 record r1 不属于 ue u2 的 record_ids ['r2']`。
- ✅ 同时 `orphan_claim_ids` 也如实反映（`A4_bypass_orphans=["c1"]`）——两道防线独立生效，不是同一段代码的重复。

**第三处：`orphan_claim_ids` 第 4 条件（`models.py:1633-1643`）**

```
1636  if link.claim_id in self.claims
1637  and link.ue_id in self.underlying_evidences
1638  and link.record_id in self.records
1640  and link.record_id in self.underlying_evidences[link.ue_id].record_ids
```

**审查判定**：
- ✅ **`and` 短路保证索引安全**：`:1641` 的裸索引只在 `:1637` 为真时求值。Python 的 `and` 是短路求值，且集合推导式的条件按书写顺序从左到右求值，因此不可能出现"UE 不存在却索引 UE"的 KeyError。这一点用 A1 场景的变体（link 指向不存在 ue 的伪造注入）验证：`validate()` 报 `引用缺失 ue`，`orphan_claim_ids` 不抛异常。
- ✅ **`orphan_claim_ids` 现在会排除 UE↔Record 错配**：错配 link 不进入 `linked` 集合，其 Claim 被如实判为孤立。
- ✅ **UNVERIFIED 仍只影响核验状态、不影响结构关联**：`A7_unverified` → `status="UNVERIFIED"`、`orphans=[]`。代码层面 `orphan_claim_ids` 全程不读 `verification_status`。
- ✅ **多 Record UE 接受任意成员**：`A6` 用 `record_ids=["r1","r2"]` 的 UE，`record_id=r1` 与 `record_id=r2` 两条 link 均 `accepted=true`、`orphans=[]`。
- ✅ **人工输入显式错误 Record 被拒绝而非静默替换**：`A8_manual_explicit_bad` → `rejected_count=1`、`kind="link"`、`link_count=0`、`claim_kept=true`、`ue_count=2`、`orphans=["c1"]`、`orphan_count=1`。`:1415-1416` 的 docstring 明确写"**不得**把错误的 `record_id` 静默替换成 UE 的其它 record"，代码行为与声明一致——`manual_input.py:754-757` 只在 `record_id` **缺省**时才从 ue 推导，显式提供时原样采用，随后由 `add_link` 拒绝。

### 3.2 异常路径专项检查（本轮重点）

| 检查项 | 方法 | 结果 |
|---|---|---|
| 缺失 UE 是否抛 KeyError | `A1_missing_ue`：link.ue_id = `u_missing` | `ModelValidationError: link 引用了不存在的 ue：u_missing` ✅ 非 KeyError |
| 缺失 Record 是否抛 KeyError | `A2_missing_record`：link.record_id = `r_missing` | `ModelValidationError: link 引用了不存在的 record：r_missing` ✅ 非 KeyError |
| 异常是否被过宽捕获 | 静态阅读 `add_link` 调用点（`manual_input.py:356-359`） | `except ModelValidationError` 精确捕获，`EntityConflictError` / `InputValidationError` 均为其子类，无遗漏、无过宽 ✅ |
| 是否存在部分入图 | `A3_foreign`：`graph.to_dict()` 前后对比 | `graph_unchanged=true`、`link_count=0` ✅ 无部分状态 |
| 幂等是否绕过新约束 | `A5_idempotent_bypass`：同 `link_id` 但错 record | 拒绝；原 link 保留（`kept_ue="u1"`） ✅ |
| `_check_link_ue_record` 是否被误调用 | 全仓检索调用点 | 仅 `:1444` 与 `:1583` 两处，均在前置存在性检查之后 ✅ |

**结论：R-N1 三处闭环成立，无新增异常路径，无部分入图。**

---

## 4. P0 / P1 / P2 回归审查

### 4.1 P0：孤立 Claim 识别

| 审查点 | 实测 | 判定 |
|---|---|---|
| 正常图无孤立 | `base_orphans=[]` | ✅ |
| 空图无孤立 | `stats_vs_property.empty = [[], 0]` | ✅ |
| 无 link 的 Claim 判孤立 | `no_link = [["c1"], 1]` | ✅ |
| 全部 link 时无孤立 | `all_link = [[], 0]` | ✅ |
| `stats()` 与 `orphan_claim_ids` 一致 | 三场景逐一比对 | ✅ 完全一致 |
| UNVERIFIED 不误判孤立 | `A7_unverified.orphans=[]` | ✅ |
| 无效 Link 不计入有效关联 | `dangling_ignored`：`link_count=1` 但 `orphans=["c1"]` | ✅ 图里有 link，但指向缺失实体，仍判孤立 |
| 不改 Claim 文本、不自动生成 Evidence | `no_side_effect.to_dict_identical=true`，`claims=["c1"]`、`elements=["e1","e2"]`、`claim_texts=["曼城被英超指控 115 项财务违规"]` | ✅ 只读派生，零副作用 |
| **R-U2 复检**（绕过 `add_link` 注入错误 `element_id`） | `orphans=[]`，但 `validate()` 抛 `ModelValidationError: link lnk_foreign_el 引用缺失要素 eFOREIGN` | ✅ `validate()` 仍拦截；`orphan_claim_ids` 不校验 `element_id` 是既有设计（R-U2），生产路径不可达（`add_link:1434` 与 `validate():1575` 双重拦截） |

**P0 与 R-N1 的兼容性**：R-N1 给 `orphan_claim_ids` 增加了更严格的有效性定义，P0 的"三场景一致性"与"UNVERIFIED 不误判"全部保持。二者不冲突。

### 4.2 P1：V-8 禁止字段黑名单

| 审查点 | 实测 | 判定 |
|---|---|---|
| `dataclasses.fields(Claim)` 字段总数 | 20 | — |
| 黑名单条目数 | 14 | — |
| 交集（真实 Claim 字段被禁） | 11：`blocking_elements`、`counts`、`element_level_summary`、`independent_support_count_by_element`、`level`、`level_basis`、`level_reasons`、`output_class`、`publish_constraint`、`publishable_subset`、`reduced_claim_text` | ✅ 与 `models.py:1071-1180` 真实字段一一对应 |
| 黑名单中的非 Claim 字段 | 3：`claim_level`、`element_level`、`gate` | ✅ 作为历史别名/发布闸门键保留拒绝 |
| Claim 中未被禁的 9 个字段 | `claim_evidence_model`、`claim_id`、`claim_kind`、`claim_text`、`conflicts`、`created_at`、`derived_from_claim_id`、`required_elements`、`superseded_by` | ✅ 均为合法业务字段，不应禁 |
| 14 字段逐个实测 | `per_field` 全部 `REJECTED` | ✅ **14/14** |
| `conflicts` 可用 | `ok=true`、`count=1` | ✅ 未被误伤（`_build_conflict` 读取） |
| `superseded_by` 可用 | `ok=true`、`rejected=0` | ✅ 未被误伤（跨 5 类合法） |
| `claim_kind` 可用 | `ok=true`、`value="FACTUAL"` | ✅ |
| 嵌套无法绕过递归扫描 | 四位置全 `REJECTED`：`claims[0].elements[0].level`、`links[0].output_class`、`sources[0].counts`、`unknown_wrapper.level` | ✅ 递归扫描覆盖任意深度与任意父节点 |
| **R-U5**（大小写/空格变体） | `'Level'` / `'LEVEL'` / `'level '` / `'Element_Level_Summary'` 四变体均 `accepted=true`，但 `claim_level=null` | ⚠️ **已知遗留，本轮不修改**（详见 §9） |

### 4.3 P2：CLI 部分结果信号

| 场景 | 实测 | 判定 |
|---|---|---|
| normal | `code=0`、`ok=true`、`partial=false`、`rejected_count=0`、`orphan_claim_count=0`、`orphan_claim_ids=[]`、`stats_orphan=0`、`consistent=true` | ✅ 全一致 |
| only_rejected | `code=0`、`ok=true`、`partial=true`、`rejected_count=3`、`orphan_claim_count=1`、`stats_orphan=1` | ✅ `partial` 由 rejected 触发；`orphan` 同时为 1 是因为被拒的 3 条里有 link，导致 Claim 失去关联 |
| only_orphan | `code=0`、`ok=true`、`partial=true`、`rejected_count=0`、`orphan_claim_count=1` | ✅ `partial` 单独由 orphan 触发 |
| non_graph（非图模式） | `code=0`、`ok=true`、`partial=false`、`orphan_claim_count=0`、`rejected_count=0`，四键齐全 | ✅ 非图模式字段存在且取值正确（不是缺键） |
| whole_rejection（整份拒绝） | `code=2`、`payload_none=true`、`stderr_has_v8=true` | ✅ 退出码与 P2 改动前一致，未被 `partial` 逻辑污染 |
| `ok` 与 `partial` 是否混淆 | `ok` 在 `:102` 硬编码 `True`，与 `partial` 计算完全独立 | ✅ 无混用 |
| 是否存在把 `partial=true` 当发布许可的代码路径 | 全仓 `tools/` 检索 `partial` | ✅ **零消费者** |

**`partial` 消费者检索（关键结论）**

全仓 `tools/` 目录下，`partial` 这一标识符出现于下列位置，**没有任何一处读取 CLI 的 `partial` 字段**：

| 位置 | 性质 | 是否消费 CLI 的 `partial` |
|---|---|---|
| `cli.py:100,103` | CLI 字段的**写入方**（生产侧） | 否 |
| `storage.py:432` | SQLite **部分索引**（partial index）元数据判断，见下 | 否（同名异义） |
| `models.py:342` | `SupportType.PARTIAL = "partial"`（证据支持类型） | 否（同名异义） |
| `models.py:212` | `FetchStatus.EXTRACT_PARTIAL = "extract_partial"` | 否（同名异义） |
| `publisher_registry.py:84` | `PUBLIC_SUFFIX_COVERAGE = "partial"`（后缀表覆盖度标注） | 否（同名异义） |
| `acquisition.py` / `manual_paste.py` / `output_store.py` | `extract_partial` 状态字符串 | 否（同名异义） |

其中 `storage.py:432` 是最易被误认的一处：

```
432  if "partial" in set(idx.keys()) and idx["partial"]
```

这是 **SQLite 部分索引（partial index）的元数据判断**，与 CLI 输出字段 `partial` 同名但语义无关。

> **N-1 修正（2026-11-11）**：本节此前表述为"全仓 `tools/` 目录下 `partial` 仅出现在 `storage.py:432`"，该表述**过于绝对**——遗漏了上表其余同名字符串。修正后**结论不变**：CLI 的 `partial` 字段仍**无生产消费者**。

`Store.append_graph`（`storage.py:543-556`）**不读** `partial` / `rejected_items` / `orphan_claim_ids`，只调 `graph.validate()`。

> **必须明确记录**：`partial` 当前**仍无生产消费者**，它只是一个"给下游看的信号"，**不能把它描述为发布闸门**。`partial=true` 不会阻止任何写入、不会阻止任何后续处理。这是 P2 的设计定位（"检测与显式拒绝"，不是"阻断"），也是上一轮判 PARTIAL PASS 的理由，本轮维持该判断不变。

---

## 5. 人工输入负向验证（R-N1 独立构造）

### 5.1 验证方法

按负责人要求，**独立构造一次显式错误 `record_id` 的人工输入**，走真实业务路径 `load_manual_bundle`（不模拟、不 monkeypatch），观察：
1. 错误 Link 是否被拒绝；
2. Claim 是否被保留（不因 link 被拒而删除）；
3. `orphan_claim_ids` 是否为 `["c1"]`、`orphan_count` 是否为 1。

构造：`ue_id="u2"`（其 `record_ids=["r2"]`）+ 显式 `record_id="r1"`（存在但不属于 u2）。

### 5.2 实测结果

```json
{
  "rejected_count": 1,
  "rejected": [{
    "kind": "link",
    "item_id": "lnk_72aa826d20dc45d7",
    "path": "$.links[0].element_ids[0]",
    "reason": "link lnk_72aa826d20dc45d7 的 record r1 不属于 ue u2 的 record_ids ['r2']"
  }],
  "link_count": 0,
  "claim_kept": true,
  "ue_count": 2,
  "orphans": ["c1"],
  "orphan_count": 1
}
```

### 5.3 逐项判定

| 要求 | 结果 | 判定 |
|---|---|---|
| 错误 Link 被拒绝 | `rejected_count=1`、`kind="link"`、`link_count=0` | ✅ |
| Claim 被保留 | `claim_kept=true`、`ue_count=2`（UE 未被连带删除） | ✅ |
| `orphan=1` | `orphans=["c1"]`、`orphan_count=1` | ✅ |
| 拒绝路径粒度 | `path="$.links[0].element_ids[0]"` | 见下 |

**关于路径粒度（如实记录）**：拒绝路径是 `$.links[0].element_ids[0]` 而非 `$.links[0]`，原因是 `_build_links` 按 **element 粒度**展开 link（`sub_path = f"{path}.element_ids[{eidx}]"`），这是 **P0/P1/P2/R-N1 之前就存在的既有行为**，不是本轮引入。该细节已同步到 `test_manual_input.py` 的断言（`rejected.path.startswith("$.links[0]")`）。

**关于异常承接路径（本轮重点确认项）**：

`manual_input.py:356-359`

```
356  try:
357      graph.add_link(link)
358  except ModelValidationError as exc:
359      rejected.append(RejectedItem("link", link.link_id, sub_path, str(exc)))
```

- `ModelValidationError` 定义于 `models.py:98`（`class ModelValidationError(ValueError)`）。
- `EntityConflictError(ModelValidationError)`（`:102`）、`InputValidationError(ModelValidationError)`（`input_handler.py:42`）均为子类，**全部被这一处 `except` 覆盖**。
- `_check_link_ue_record` 只抛 `ModelValidationError`（`:1420`），**不会漏网**。
- **结论：`manual_input.py` 既有异常处理确实正确承接了新的 `ModelValidationError`，R-N1 轮无需修改该文件，这一点已由哈希（§1.2 第 2 项）与运行时行为双重证明。**

### 5.4 正向对照

`A9_manual_owned`：`ue_id="u2"` + `record_id="r2"`（正确归属）→ `rejected_count=0`、`link_count=1`、`orphans=[]`。**证明拒绝不是因为"凡有 record_id 就拒"，而是精准的归属判定。**

---

## 6. 定向与全量测试实测结果

### 6.1 定向测试

| 文件 | 用例数 | 通过 | 失败 | 错误 | 跳过 |
|---|---|---|---|---|---|
| `test_models.py` | 142 | 142 | 0 | 0 | 0 |
| `test_manual_input.py` | 114 | 114 | 0 | 0 | 0 |
| `test_cli.py` | 32 | 32 | 0 | 0 | 0 |
| **合计** | **288** | **288** | **0** | **0** | **0** |

**288 / 288 全部通过。**

### 6.2 全量测试（`python tests/topic_verifier/run_tv.py --quiet`）

**第一次执行**（日志 `D:\tmp\final_review\full_1.log`）：

```
OK (skipped=2)
topic_verifier 测试汇总 | 用例 795 | 通过 793 | 失败 0 | 错误 0 | 跳过 2 | 耗时 86.11s
```

**第二次执行**（日志 `D:\tmp\final_review\full_2.log`）：

```
OK (skipped=2)
topic_verifier 测试汇总 | 用例 795 | 通过 793 | 失败 0 | 错误 0 | 跳过 2 | 耗时 83.48s
```

| 指标 | 第一次 | 第二次 |
|---|---|---|
| 用例总数 | 795 | 795 |
| 通过 | 793 | 793 |
| 失败 | 0 | 0 |
| 错误 | 0 | 0 |
| 跳过 | 2 | 2 |
| 耗时 | 86.11s | 83.48s |
| **R-U1 是否出现** | **未出现** | **未出现** |

> **如实记录**：本轮两次全量测试**均未触发** R-U1（`test_manual_paste.TestLoadPasteBundle.test_reimport_is_idempotent`）。但 R-U1 **客观存在**且上一轮已真实发生并确定性复现（详见 §8）。本轮未修改该测试，也未修改其生产代码。

### 6.3 用例数变化

| 阶段 | 用例数 | 增量 |
|---|---|---|
| P0/P1/P2 之前 | 763 | — |
| P0/P1/P2 之后 | 781 | +18 |
| R-N1 之后（当前） | 795 | +14 |

R-N1 的 +14 = `test_models.py` 8 个（`TestLinkUeRecordOwnership`）+ `test_manual_input.py` 6 个（`TestLinkUeRecordOwnershipInManualInput`）。

---

## 7. BBC 正负向回归

### 7.1 回归结果

**29 / 29 断言全部 PASS**（脚本 `D:\tmp\final_review\bbc_regression.py`，输出 `D:\tmp\final_review\bbc.json`）。

**正向（`bbc_var_20261109_manual_v4.json`）**

| 指标 | 值 |
|---|---|
| `rejected_count` | 0 |
| `stats.record_count` | 1 |
| `stats.underlying_evidence_count` | 1 |
| `stats.claim_count` | 1 |
| `stats.element_count` | 3 |
| `stats.link_count` | 3 |
| `stats.orphan_claim_count` | 0 |
| `orphan_claim_ids` | `[]` |
| `partial` | `false` |

**负向（`bbc_var_20261109_manual_v4_negative_span.json`，错误 Evidence Span）**

| 指标 | 值 |
|---|---|
| `rejected_count` | 4（V1 = 1、V4 = 3） |
| `stats.underlying_evidence_count` | 0 |
| `stats.claim_count` | 1 |
| `stats.link_count` | 0 |
| `stats.orphan_claim_count` | 1 |
| `orphan_claim_ids` | `["CL-BBC-001"]` |
| `partial` | `true` |

### 7.2 样本完整性

| 文件 | 字节 | SHA256 | 状态 |
|---|---|---|---|
| `bbc_var_20261109_manual_v4.json` | 2,783 | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` | **未变** |
| `bbc_var_20261109_manual_v4_negative_span.json` | 2,773 | `9e4c91f4c20b1c790f159a815902d30fbd07da8661d3bf3685d29be8a1dd314d` | **未变** |

**判定**：P0/P1/P2 + R-N1 四项改动**未对 BBC 正负向样本行为产生任何可观测变化**。负向样本仍然产生 4 条拒绝、0 条有效 link、1 个孤立 Claim，`partial=true` —— 与 R-N1 修复前完全一致。

> 说明：负向样本的孤立 Claim 现象（`CL-BBC-001` 有 Claim 无 link）正是 P0 要暴露的信号，本轮实测证明该信号在 R-N1 之后仍然准确。

---

## 8. R-U1 如实状态

### 8.1 问题定义

`tests/topic_verifier/test_manual_paste.py::TestLoadPasteBundle::test_reimport_is_idempotent`（`:1034-1049`）存在**时间敏感 flaky**。

### 8.2 根因链（已确定性复现）

```
manual_input.py:559
    created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat()
        ↓ 只精确到秒；跨秒则两次导入生成的 Record 内容不同
output_store.py:526
    path = directory / PROCESSED_DIRNAME / f"{rid}__{digest[:12]}.json"
        ↓ processed 文件名基于 Record 内容 hash
        ↓ 内容不同 → digest 不同 → 生成两个文件
test_manual_paste.py:1046-1049
    self.assertEqual(len(store.list_processed(...)), 1)
        ↓ 实际返回 2 → AssertionError: 2 != 1
```

确定性复现实验（`D:\tmp\rn1_flaky_probe\probe.py`）：

| 两次导入间隔 | `list_processed` 数量 | 测试结果 |
|---|---|---|
| 0 s | 1 | PASS |
| 1.15 s | 2 | **FAIL** |

### 8.3 本轮实测状态（如实记录，未删改）

| 项目 | 事实 |
|---|---|
| 全量测试实际执行 | 2 次（86.11s / 83.48s） |
| 是否出现该用例失败 | **两次均未出现** |
| 是否与已知时间敏感问题一致 | 不适用（未触发）；触发条件为两次导入跨秒，取决于机器执行速度 |
| 是否修改该测试 | **否**（`test_manual_paste.py` SHA256 未变，见 §1.3） |
| 是否修改其生产代码 | **否**（`manual_paste.py` / `output_store.py` SHA256 未变） |
| 是否把失败删除/隐藏/改写为通过 | **否**（本轮无失败可删；上一轮真实发生的失败已在上一轮报告中如实记录） |

### 8.4 与 R-N1 的因果判定

**R-N1 与 R-U1 无因果关系。** 依据：

1. R-N1 的修改只在 `models.py`（`_check_link_ue_record` + 3 处调用/条件）；
2. R-U1 的根因链完全不经过 `models.py` —— 是 `created_at` 精度 → 内容 hash → 文件名，三个环节都在 `manual_input.py:559` 与 `output_store.py:526`；
3. 这两个文件在 R-N1 轮**哈希未变**（§1.2）；
4. 用 `git stash` 之前的 HEAD 版本 `models.py` 单独跑该测试，同样会在跨秒时失败（上一轮已验证）。

**R-U1 属预先存在的 MAJOR 级测试基础设施缺陷，不是 R-N1 回归，本轮不得修复。**

---

## 9. 其他未解决风险

按"是否阻塞提交"分类。**以下全部为已知遗留，本轮均未修改**（负责人明确禁止）。

### 9.1 不阻塞提交（已有明确处置）

| 编号 | 级别 | 问题 | 本轮状态 |
|---|---|---|---|
| **R-U1** | MAJOR | `test_reimport_is_idempotent` 时间敏感 flaky（见 §8） | 未修复；不在授权修改清单内；不得为通过测试而放宽断言 |
| **R-U5** | MINOR | V-8 精确字符串匹配，`Level` / `LEVEL` / `level ` / `Element_Level_Summary` 等变体被静默接受 | **记录为已知遗留，不得在本轮擅自修改**。已实测：四变体均 `accepted=true`，但 `claim_level=null` —— `_build_claim` 只读 7 个白名单键，**变体键不可注入**，`Claim.level` 仍为 `None`。属契约瑕疵，非安全漏洞 |
| **R-U2** | MINOR | `orphan_claim_ids` 不校验 `element_id` 归属 | 生产路径不可达（`add_link:1434` + `validate():1575` 双重拦截）；`validate()` 实测仍抛 `link lnk_foreign_el 引用缺失要素 eFOREIGN` |
| **R-N2** | MINOR | V-8 变体键名（与 R-U5 同源） | 同上 |
| **R-N3** | MINOR | 未知键无 warning（静默忽略拼写错误） | 未修改；不影响拒绝语义 |
| **R-N5** | MINOR | `git diff --check` 报 830 行 | 实为 `core.autocrlf=true` + CRLF 文件的 `^M` 噪音；**真实 `[ \t]` 行尾空白实测为 0** |
| **R-N6** | MAJOR | `partial` 零生产消费者（见 §4.3） | 设计定位，非缺陷；但**不得描述为发布闸门** |

### 9.2 `git diff --check` 噪音复核（本轮重做）

| 文件 | 行尾符 | 真实 `[ \t]` 行尾空白 | `diff --check` 报警来源 |
|---|---|---|---|
| `models.py` | CRLF | 0 | `^M`（`:66` 附近） |
| `manual_input.py` | CRLF | 0 | `^M`（`:33` 附近） |
| `test_models.py` | CRLF | 0 | `^M`（`:316` 附近） |
| `cli.py` | LF | 0 | 无 |
| `test_manual_input.py` | LF | 0 | 无 |
| `test_cli.py` | LF | 0 | 无 |

**与之前报告完全一致**：CRLF/LF 分布是 HEAD 中既有的状态，本轮**未引入**行尾符混用。

### 9.3 需要下游注意的能力边界

| 边界 | 说明 |
|---|---|
| `partial` 不是闸门 | 见 §4.3。`Store.append_graph` 不读 `partial`，`partial=true` 不阻止任何写入 |
| P0/P1/P2/R-N1 只解决"检测与显式拒绝" | 未解决"阻断"。这是上一轮判 PARTIAL PASS 的理由，本轮维持 |
| 人工模式 ≠ 自动提取 | `ManualBundle.graph` 的人工输入验证**不能**冒充 `claim_extractor.py` 自动提取验收 |
| 本轮不是 T3 | 不代表 T3 已启动、不代表 R-10 已关闭、不代表具备发布能力 |

---

## 10. 网络 / 模型 / Telegram / SQLite / 生产目录访问计数

| 项目 | 计数 | 证据 |
|---|---|---|
| HTTP / HTTPS 请求 | **0** | 验证脚本内置 `socket.socket.connect` 守卫，`env.network_attempts = []` |
| 外部模型 / API 调用（DeepSeek 等） | **0** | `DEEPSEEK_API_KEY` UNSET；无任何 provider 调用 |
| Telegram 推送 | **0** | 未 import 任何推送模块 |
| SQLite 写入 | **0** | 仅静态阅读 `storage.py`；测试使用临时目录/内存库 |
| 访问 `D:\premier-league-bot` | **0** | 全程只在 `D:\yuewei-intelligence-dev` 与 `D:\tmp` 操作 |
| Git 写操作（add/commit/push/reset/checkout/stash） | **0** | `git diff --cached --stat` 无输出；仅执行 `rev-parse` / `diff` / `status` / `show` / `cat-file` 等只读命令 |
| 修改源码/测试/配置/文档/样本 | **0** | 九文件与样本 SHA256 全部与审查前一致 |

**环境**：Python 3.13.14；`DEEPSEEK_API_KEY` UNSET；`TV_INCLUDE_NETWORK` UNSET。

---

## 11. Git 状态与 HEAD

### 11.1 分支与 HEAD

```
分支：feat/topic-verifier-v22-t2-acquisition
HEAD：f8c0ce4461f63190a79de21933c4f9ea72823de1
```

**与预期一致，本轮未变。**

### 11.2 staged 区

```
$ git diff --cached --stat
（无输出）
```

**staged 为空** —— 未执行任何 `git add`。

### 11.3 tracked 修改（7 个）

```
 M .gitignore
 M tests/topic_verifier/test_cli.py
 M tests/topic_verifier/test_manual_input.py
 M tests/topic_verifier/test_models.py
 M tools/topic_verifier/cli.py
 M tools/topic_verifier/manual_input.py
 M tools/topic_verifier/models.py
```

| 分类 | 文件 | 说明 |
|---|---|---|
| **本轮核心补丁（6）** | `models.py`、`manual_input.py`、`cli.py`、`test_models.py`、`test_manual_input.py`、`test_cli.py` | P0 / P1 / P2 / R-N1 |
| **历史遗留（1）** | `.gitignore` | **B1-4 遗留**，diff 仅追加 4 行（注释 + `tools/topic_verifier/output/`），与本轮四项改动无关，本轮未触碰 |

### 11.4 untracked 文件（25 项）

| 分类 | 数量 | 文件 |
|---|---|---|
| **T2 阶段源码/测试（9）** | 9 | `tools/topic_verifier/acquisition.py`、`manual_paste.py`、`output_store.py`、`publisher_registry.py`；`tests/topic_verifier/test_acquisition.py`、`test_degradation.py`、`test_extraction_gate.py`、`test_manual_paste.py`、`test_publisher.py` |
| **T2/T3 文档（6）** | 6 | `docs/reports/T2_EXTRACTION_BASELINE.md`、`T3_START_GATE_AND_KNOWN_LIMITATIONS.md`、`T3_STARTUP_RISK_REGISTER.md`、`B1-6_T2_T3_CLOSURE_EXECUTION_REPORT.md`、`AUDIT_V23_XHS_KEYWORDS_ANALYTICS.md`、`DESIGN_V23_XHS_DATA_STORAGE.md` |
| **历史补丁与说明（9）** | 9 | `PR1_*.patch` × 8、`PR1_security_fix_625c9b6_审查说明.md` |
| **工作记忆（1）** | 1 | `.workbuddy-ai/` |

**本轮审查产物不在仓库内**：全部验证脚本、日志与证据均写入 `D:\tmp\final_review\`（仓库外），未在仓库新增任何文件。唯一的仓库内产物是本报告本身，位于 `tools/topic_verifier/output/`，该目录被 `.gitignore` 忽略。

### 11.5 本轮是否产生额外修改

**否。** 判据：
1. 九文件 SHA256 与审查开始时完全一致（§1.2）；
2. 两个 BBC 样本 SHA256 未变（§7.2）；
3. `git status` 的 tracked 列表仍为 7 个、untracked 仍为 25 项，无新增条目；
4. `staged` 仍为空。

---

## 12. 最终结论

### 12.1 结论

# PASS

**可向负责人申请 Git 提交授权。**

### 12.2 判定依据

用户给定的判定标准：

> - **PASS**：可以申请负责人批准 Git 提交；
> - **CONDITIONAL PASS**：存在未解决条件，不建议提交；
> - **FAIL**：出现功能回归或边界违规，停止。

| 支撑 PASS 的事实 | 证据位置 |
|---|---|
| R-N1 三处闭环形成完整保护，无单点遗漏 | §3.1（`add_link:1444` / `validate():1583` / `orphan_claim_ids:1640-1641`） |
| 无新增异常路径：缺失 UE / 缺失 Record 均抛 `ModelValidationError` 而非 KeyError | §3.2（A1 / A2） |
| 无部分入图状态：归属检查先于 `_register_entity` | §3.2（A3，`graph_unchanged=true`） |
| 幂等分支无法绕过新约束 | §3.2（A5，`kept_ue="u1"`、原 link 未被覆盖） |
| `manual_input.py` 既有异常处理正确承接新异常，无需修改 | §5.3（`except ModelValidationError` 覆盖全部子类，哈希未变） |
| 人工输入显式错误 Record 被拒绝、Claim 保留、`orphan=1` | §5.2（`rejected_count=1` / `claim_kept=true` / `orphans=["c1"]`） |
| P0 语义无回归：`stats()` 与属性一致、UNVERIFIED 不误判、零副作用 | §4.1 |
| P1 无回归：14/14 拒绝、三个合法字段可用、嵌套四位置全拒 | §4.2 |
| P2 无回归：五场景退出码与字段全正确、`ok`/`partial` 未混淆 | §4.3 |
| 定向测试 288/288 通过 | §6.1 |
| 全量测试两次均 795/793 通过、0 失败 0 错误 | §6.2 |
| BBC 正负向回归 29/29 通过，行为零变化 | §7 |
| 边界零违规：0 次网络/模型/Telegram/SQLite/生产目录/Git 写操作 | §10 |
| 九文件与样本哈希未变，无额外修改 | §11.5 |

### 12.3 不构成 CONDITIONAL PASS 的理由

`CONDITIONAL PASS` 的语义是"存在未解决条件，**不建议**提交"。本轮的未解决项（R-U1 / R-U5 / R-U2 / R-N2 / R-N3 / R-N5 / R-N6）**全部为预先存在的已知遗留**，且：

1. **均不由本轮补丁引入** —— R-U1 的根因链不经过 `models.py`；R-U5 / R-N2 是 P1 精确匹配的固有属性（P1 已把可注入面从"真实字段"降到"零"）；R-N6 是 P2 的设计定位；
2. **均不构成功能回归** —— 定向 288/288、全量两次 795/793、BBC 29/29 全部通过；
3. **均已在本报告中如实登记**，并明确"不得描述为已修复"；
4. **负责人的指令明确要求"不得擅自修改"** —— 因此它们不构成"应当修复但未修复"的提交阻塞项。

若把已知遗留算作 `CONDITIONAL PASS` 的条件，则任何一轮都无法达到 PASS，这与判定标准的设计意图不符。

### 12.4 不构成 FAIL 的理由

`FAIL` 的语义是"出现功能回归或边界违规"。本轮：

- 功能回归：**0**（288 + 795×2 + 29 全通过）；
- 边界违规：**0**（§10 全项为 0，§11.5 无额外修改）。

### 12.5 PASS 的边界（必须重复声明）

**PASS 只表示"可以申请 Git 提交授权"，不代表：**

1. 已获得提交授权 —— 提交需负责人单独书面批准；
2. 具备发布能力 —— `partial` 零生产消费者，`Store.append_graph` 不读 `partial` / `orphan_claim_ids`；
3. T3 已启动 —— 本轮未执行 T3；
4. R-10 已关闭 —— R-10 状态不变；
5. R-U1 / R-U5 / R-U2 / R-N2 / R-N3 / R-N6 已解决 —— 全部维持原状态；
6. 自动提取能力可用 —— 人工模式验证不能冒充 `claim_extractor.py` 验收。

---

## 13. 交付清单

| 项目 | 路径 | 说明 |
|---|---|---|
| 本报告 | `tools/topic_verifier/output/MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md` | 唯一仓库内产物；被 `.gitignore` 忽略 |
| 独立验证脚本 | `D:\tmp\final_review\verify.py` | 四域探针（A/B/C/D）+ socket 守卫 |
| 验证结果 | `D:\tmp\final_review\verify.json` | 本轮全部运行时证据 |
| BBC 回归脚本 | `D:\tmp\final_review\bbc_regression.py` | 29 项断言 |
| BBC 回归结果 | `D:\tmp\final_review\bbc.json` | 正向 + 负向 |
| 全量测试日志 | `D:\tmp\final_review\full_1.log`、`full_2.log` | 两次 795/793 |
| R-U1 复现实验 | `D:\tmp\rn1_flaky_probe\probe.py` | 0s→1 / 1.15s→2 |

---

**审查完成。立即停止，等待负责人裁决。**

本轮不构成 Git 提交授权，不构成 T3 启动授权，不构成旧风险登记文件 SUPERSEDED 授权，不构成 R-10 关闭。
