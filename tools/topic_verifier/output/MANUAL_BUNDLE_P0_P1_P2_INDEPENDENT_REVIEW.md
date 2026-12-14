# ManualBundle P0/P1/P2 安全补丁 — 独立只读审查报告

- 审查日期：2026-11-11
- 审查性质：**Independent Read-only Review**（不开发、不修复、不提交、不启动 T3）
- 开发目录：`D:\yuewei-intelligence-dev`
- 生产目录 `D:\premier-league-bot`：**0 次访问**
- 审查对象：6 个文件（3 源码 + 3 测试）

---

## 1. 实际检查的分支与 HEAD

| 项 | 实测值 | 是否与预期一致 |
|---|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition` | 一致 |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` | 一致 |
| 暂存区 | **空**（`git diff --cached --stat` 无输出） | 无暂存内容 |
| 本轮 Git 写操作 | **0 次**（无 add / commit / push / reset / checkout / stash） | — |

`git status --short` 共 7 个 tracked 修改 + 一批 untracked（历史产物）。其中 **`.gitignore` 不属于本轮六文件**，其 diff 内容为：

```
+# topic_verifier T2 输出目录（B1-4）：运行时产物，不入库。
+# 只忽略该目录本身，不影响 tools/topic_verifier/ 下的源码与测试。
+tools/topic_verifier/output/
```

该变更是 **B1-4 轮遗留**（注释自述 B1-4），与 P0/P1/P2 **无关**，本轮未触碰。

---

## 2. 六个文件的前后 SHA256

哈希用 `git show HEAD:<path>` 取基线、直接读工作区取现值，独立计算。

| # | 文件 | HEAD 字节 | HEAD SHA256 | 当前字节 | 当前 SHA256 |
|---|---|---|---|---|---|
| 1 | `tools/topic_verifier/models.py` | 70,078 | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` | 71,941 | `2cbe7ce112bc8214611c733417e47d264c48035aa08087e2c7254fa397c53c40` |
| 2 | `tools/topic_verifier/manual_input.py` | 39,328 | `4b89ffc805d361cbc00093809e1abf95df4fcd5fc9a0456b78f4eee580edefc3` | 41,444 | `dbc821137574ac2efa988edc603e533e71085e4a7ae180c818fafa672cf6e174` |
| 3 | `tools/topic_verifier/cli.py` | 6,588 | `5735f7d27d4053a56324116b57b7ba189c0cf895327ae0220332c00d781c36b0` | 8,182 | `28b54868aa973bd85ca097238536ccdfe6caf049ba3e2ccc9c32065f7db334c7` |
| 4 | `tests/topic_verifier/test_models.py` | 47,003 | `feb722522c58349ea479699aa781bde917188b8a74507359fecaa70e27b75def` | 53,659 | `15c34eba5378aebbdf1e8c7d5787c337d66ba07aa32a4b0d6a1031f01a46d850` |
| 5 | `tests/topic_verifier/test_manual_input.py` | 48,073 | `1b031c3c4547980907bda929b78af735858723acf2e5c89a6a19e6e97ca56813` | 52,713 | `2ad9deac485595d0017d7b62058555924fdb7d5174bb03fcbfea985ddb4c0eab` |
| 6 | `tests/topic_verifier/test_cli.py` | 11,724 | `cc5259d79ea60f369d72f628827e3dccebf121d2712d4a3d4cbf45d7641fdfaf` | 17,654 | `420a3576d16c84486903ea4966f46e18a5471d97f161477fa7cfdd6c1b82a807` |

**与实施报告 §11 的六组哈希逐字节一致** —— 说明从实施完成到本次审查之间，六个文件未被再改动。

### 2.1 未修改文件复核

| 文件 | 当前 SHA256 | 结论 |
|---|---|---|
| `tools/topic_verifier/storage.py` | `cb728afabf8e32e3f8b4825dffd7e980819d0de0e5f303b5f838ff4e8993ab08` | 未修改 |
| `tools/topic_verifier/manual_paste.py` | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` | 未修改 |
| BBC v4 样本 | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` | 未修改 |
| BBC 负向副本 | `9e4c91f4c20b1c790f159a815902d30fbd07da8661d3bf3685d29be8a1dd314d` | 未修改 |

---

## 3. Git diff 摘要

### 3.1 数量

| 文件 | 新增 | 删除 |
|---|---|---|
| `tools/topic_verifier/models.py` | 33 | 0 |
| `tools/topic_verifier/manual_input.py` | 33 | 1 |
| `tools/topic_verifier/cli.py` | 32 | 3 |
| `tests/topic_verifier/test_models.py` | 150 | 0 |
| `tests/topic_verifier/test_manual_input.py` | 103 | 2 |
| `tests/topic_verifier/test_cli.py` | 124 | 0 |
| **合计（六文件）** | **475** | **6** |

### 3.2 改动内容归属（逐文件核对，确认无无关修改）

| 文件 | diff 内容 | 是否与本轮相关 |
|---|---|---|
| `models.py` | 仅 `orphan_claim_ids` 属性（`:1585-1613`）+ `stats()` 末尾 1 个键（`:1626-1628`） | 是（P0） |
| `manual_input.py` | 仅 `FORBIDDEN_CONCLUSION_FIELDS` 从 4 项扩到 14 项 + 注释（`:75-109`） | 是（P1） |
| `cli.py` | 仅 docstring 语义段 + `_result_payload` 4 字段 + 调用点传参 | 是（P2） |
| `test_models.py` | 仅 `test_graph_stats` 追加 2 断言 + 新增 `TestOrphanClaimDetection`（8 用例） | 是（P0） |
| `test_manual_input.py` | 仅 4 个新用例 + 改写 1 个 + 2 行 import | 是（P1） |
| `test_cli.py` | 仅新增 `TestPartialFlag`（6 用例） | 是（P2） |

**未发现任何与 P0/P1/P2 无关的修改。**

### 3.3 `git diff --check` 报警：MINOR，非真实行尾空白

`git diff --check` 报告 **200+ 处 trailing whitespace**，覆盖三个 CRLF 文件的**几乎所有新增行**（包括 `+    TopicGraph,` 这种不含空格的行）。独立复核结论：

| 文件 | HEAD 行尾 | 当前行尾 | 真实 `[ \t]` 行尾空白 |
|---|---|---|---|
| `models.py` | CRLF(1648) | CRLF(1681) | **0** |
| `manual_input.py` | CRLF(986) | CRLF(1018) | **0** |
| `cli.py` | LF(199) | LF(228) | **0** |
| `test_models.py` | CRLF(1178) | CRLF(1328) | **0** |
| `test_manual_input.py` | LF(1154) | LF(1255) | **0** |
| `test_cli.py` | LF(298) | LF(422) | **0** |

- 根因：仓库 `core.autocrlf=true` 且无 `.gitattributes`；三个文件在 **HEAD 中本来就是 CRLF**，`git diff` 输出携带 `^M`（已用 `cat -A` 验证），`--check` 把 CR 当作行尾空白。
- **不是本轮引入**：本轮编辑保持了各文件原有行尾（CRLF 文件新增行仍 CRLF，LF 文件新增行仍 LF），未制造混用。
- 提交时 `core.autocrlf=true` 会把 CRLF 归一化为 LF 入库，**CR 不会进入仓库**。
- 实际影响：提交前 `git diff --check` 会有噪音，`git add` 可能出现 `safecrlf` 警告。属 MINOR。

---

## 4. 测试实际执行结果（本次实测，未复用上轮数据）

### 4.1 定向测试

| 模块 | 用例 | 通过 | 失败 | 错误 | 跳过 | 耗时 |
|---|---|---|---|---|---|---|
| `test_models.py` | 134 | 134 | 0 | 0 | 0 | 0.14s |
| `test_manual_input.py` | 108 | 108 | 0 | 0 | 0 | 1.29s |
| `test_cli.py` | 32 | 32 | 0 | 0 | 0 | 1.56s |
| **小计** | **274** | **274** | **0** | **0** | **0** | — |

### 4.2 全量测试

```
python tests/topic_verifier/run_tv.py --quiet
用例 781 | 通过 779 | 失败 0 | 错误 0 | 跳过 2 | 耗时 84.43s
OK (skipped=2)
```

本次实测 781 用例、84.43s；上轮报告为 781 用例、83.19s。**用例数一致，耗时差异属正常波动**。无失败、无错误、无新增跳过。

测试期间无网络、无模型、无 Telegram、无数据库写入（`run_tv.py` 不触达这些路径，且 `--include-network` 未启用）。

---

## 5. BBC 正/负向回归（本次独立重测）

回归脚本为新写（`D:\tmp\p0p1p2_independent_review\bbc_regression.py`），带 socket 守卫，**未复用上一轮结果**。

### 5.1 正向：`bbc_var_20261109_manual_v4.json`

| 项 | 实测 | 预期 | 一致 |
|---|---|---|---|
| 字节 / SHA256 | 2,783 / `ef56db43…5d02cd92` | 同 | 是 |
| 返回 `ManualBundle` | 是 | 是 | 是 |
| `rejected_count` | **0** | 0 | 是 |
| `warnings` | `[]` | `[]` | 是 |
| record / ue / claim / element / link | 1 / 1 / 1 / 3 / 3 | 同 | 是 |
| `orphan_claim_count` | **0** | 0 | 是 |
| `partial` | **false** | false | 是 |
| `validate()` | 通过 | — | 是 |
| `Record.published` | `2026-11-09T00:00:00+08:00` | 日期精度 | 是 |
| 耗时 | 0.048289 s | — | — |

### 5.2 负向：`bbc_var_20261109_manual_v4_negative_span.json`

| 项 | 实测 | 预期 | 一致 |
|---|---|---|---|
| 字节 / SHA256 | 2,773 / `9e4c91f4…a1dd314d` | 同 | 是 |
| `rejected_count` | **4** | 4 | 是 |
| 拒绝构成 | 1 × `evidence`（V-1）+ 3 × `link`（V-4） | 同 | 是 |
| `ue` | **0** | 0 | 是 |
| `claim` | **1** | 1 | 是 |
| `element` | 3 | — | — |
| `link` | **0** | 0 | 是 |
| `orphan_claim_count` | **1** | 1 | 是 |
| `orphan_claim_ids` | `["CL-BBC-001"]` | 同 | 是 |
| `partial` | **true** | true | 是 |
| Claim 是否被删除 | 否 | 不删除 | 是 |
| Evidence 是否进入有效图 | 否 | 否 | 是 |
| Link 是否进入有效图 | 否 | 否 | 是 |
| CLI 退出码 | **0** | 保留 | 是 |
| CLI `ok` | **true** | 保留 | 是 |
| 耗时 | 0.00071 s | — | — |

拒绝明细：

```
evidence  UE-BBC-001  $.evidences[0]  span 不是对应原文的严格子串，拒绝该证据（V-1）
link      None        $.links[0]      link 引用了不存在的 ue：'UE-BBC-001'（V-4）
link      None        $.links[1]      link 引用了不存在的 ue：'UE-BBC-001'（V-4）
link      None        $.links[2]      link 引用了不存在的 ue：'UE-BBC-001'（V-4）
```

回归断言 **29 / 29 全部 PASS**。

---

## 6. 审查方法说明（为何不是「看测试名」）

为满足「重点检查黑名单与 `dataclasses.fields(Claim)` 的实际一致性，不要只依据测试名称」，本轮用独立脚本 `D:\tmp\p0p1p2_independent_review\verify.py` 做了以下**运行时实测**：

1. 用 `dataclasses.fields(Claim)` 取真实字段集，与 `FORBIDDEN_CONCLUSION_FIELDS` 求交/差；
2. 对 14 个字段**逐一**构造 payload 并实际 `load_manual_bundle`；
3. 对 `conflicts` / `superseded_by` / `claim_kind` **实际构造合法输入**并验证生效；
4. 用 6 种变体键名（`Level` / `LEVEL` / `Element_Level_Summary` / `CLAIM_LEVEL` / `level ` / ` level`）实测；
5. 在 3 个不同嵌套位置注入 `level` / `output_class`；
6. 构造「同时含 V-8 字段与坏 record」的输入，判断拒绝顺序；
7. 直接操作 `graph.links` 绕过 `add_link`，探测 `orphan_claim_ids` 的假阴性；
8. 用 `to_dict()` 前后快照比对，验证无副作用。

---

## 7. 八个特别问题逐项回答

### Q1. `orphan_claim_ids` 是否存在漏判或误判？

**存在漏判（假阴性），无假阳性。**

| 场景 | 判定 | 是否合理 |
|---|---|---|
| Claim 无任何 link | 孤立 | 正确 |
| link 的 ue 不存在 | 孤立 | 正确 |
| link 的 record 不存在 | 孤立 | 正确 |
| link 的 claim 不存在 | 不进入 `linked` 集合（该 link 被忽略） | 正确 |
| 全部 link 为 `UNVERIFIED` | **非孤立** | 正确（结构问题，非核验状态问题） |
| 空图 | 无孤立 | 正确 |

**漏判一（MAJOR）**：`link.ue_id = u2`、`u2.record_ids = ["r2"]`，但 `link.record_id = "r1"`。实测结果：

```
rejected = 0
link_count = 1
orphan_claim_ids = []          ← 判为「有证据」
orphan_claim_count = 0
validate() -> PASSED
link.record_id in ue.record_ids ? False
```

根因：`orphan_claim_ids` 只检查三者**存在性**，不检查 `link.record_id ∈ ue.record_ids`。而 `manual_input.py:754-757` **仅在 `record_id` 缺省时才从 ue 推导**：

```python
# record_id 缺省时从 ue 推导
if not record_id:
    ue = graph.underlying_evidences[ue_id]
    record_id = ue.record_ids[0] if ue.record_ids else ""
```

人工输入**显式提供** `record_id` 时直接采用，不做归属校验。`validate()`（`:1550-1562`）同样只查存在性，不查 ue↔record 一致性。因此**人工输入路径可实际构造该状态**，且 `orphan_claim_count == 0` 会给出「有证据」的错误信号。

**漏判二（MINOR）**：`link.element_id` 不属于该 claim 时，`orphan_claim_ids` 仍判非孤立。但 `add_link`（`:1415-1418`）与 `validate()`（`:1554-1555`）都会拦住，因此**仅当绕过两条入图路径直接操作 `graph.links` 时**才出现（测试 `test_dangling_link_does_not_count_as_valid` 正是这种写法）。生产路径不可达。

**无假阳性**：不存在「有 link 却被判孤立」的情形。

### Q2. V-8 是否存在可实际利用的字段绕过？

**不存在可实际利用的「注入」绕过；存在「静默忽略变体键名」的契约缺口（MINOR）。**

| 探测 | 实测结果 | 可利用性 |
|---|---|---|
| 14 个禁用字段逐一注入 | **全部 REJECTED** | 不可 |
| 嵌套在 `claims[0].elements[0]` | REJECTED | 不可 |
| 嵌套在 `links[0]` | REJECTED | 不可 |
| 嵌套在 `sources[0]` | REJECTED | 不可 |
| 藏在未知顶层键内（`{"totally_unknown_top":{"level":"E0"}}`） | **REJECTED**（递归扫描位置无关） | 不可 |
| `Level` / `LEVEL` / `Element_Level_Summary` / `CLAIM_LEVEL` | **ACCEPTED**，`Claim.level` 仍为 `None` | **不可注入**（读取侧同为精确匹配） |
| `"level "` / `" level"`（带空格） | **ACCEPTED**，`Claim.level` 仍为 `None` | **不可注入** |

关键判断：变体键名被接受，但 `_build_claim` 只读 7 个白名单键（`claim_id` / `claim_text` / `claim_evidence_model` / `required_elements` / `derived_from_claim_id` / `claim_kind` / `created_at`），**不会读取任何变体名**。因此结果是「静默丢弃」，不是「注入成功」。

风险在于：这是**隐式**安全，不是**显式**拒绝。若未来有人把 `_build_claim` 改成大小写不敏感读取，V-8 立即失效。建议（未实施）：黑名单匹配前统一 `key.strip().lower()`，或在 `scan_forbidden_fields` 对未知键产生 warning。

### Q3. `partial` 是否存在错误计算场景？

**直接计算逻辑正确，但会继承 Q1 的漏判。**

`cli.py:100`：

```python
partial = bool(rejected_list) or bool(orphan_list)
```

| 场景 | 实测 `partial` | 是否正确 |
|---|---|---|
| 完整正常（0 rejected / 0 orphan） | `false` | 正确 |
| 3 条 link 被拒（rejected=3, orphan=1） | `true` | 正确 |
| 无 rejected 但 Claim 孤立（rejected=0, orphan=1） | `true` | 正确 |
| 非图模式（无 graph） | `false` | 正确 |
| 整份拒绝（V-8） | 不产生 payload，退出码 2 | 正确 |

三字段一致性实测：

| 场景 | `orphan_claim_count` | `len(orphan_claim_ids)` | `stats["orphan_claim_count"]` | 一致 |
|---|---|---|---|---|
| 正常 | 0 | 0 | 0 | 是 |
| 仅 rejected | 1 | 1 | 1 | 是 |
| 仅孤立 | 1 | 1 | 1 | 是 |

**继承性缺陷**：Q1 漏判一发生时，`orphan_list` 为空 → `partial` 可能为 `false`，尽管该 link 的 ue↔record 错配。这是 `partial` 唯一的漏报来源。

**边界讨论**：`partial` 只看 `rejected` 与 `orphan`。如果只有 `origin` / `relation` / `proof` 被拒绝（不进 `orphan` 概念），`rejected_list` 非空 → `partial=true`，符合「任何拒绝都是缺口」。

### Q4. `partial=true` 是否仍可能被当前代码中的其他消费者忽略？

**是。当前 0 个消费者，`partial` 完全是「只写不读」的输出信号。**

全仓检索 `partial` 的读取点：

| 位置 | 性质 | 是否消费 CLI 的 `partial` |
|---|---|---|
| `cli.py:100,103` | 写入 | — |
| `test_cli.py::TestPartialFlag` | 测试断言 | 是（仅测试） |
| `tests/test_delivery_v12.py:446` | `store.delivery_summary()` 的 `partial` | **否**（Telegram 分块投递，不同域） |
| `tests/test_morning_delivery.py:128` | 同上 | **否** |
| `models.py:342` `SupportType.PARTIAL` | 枚举值 | **否**（同名不同域） |
| `acquisition.py` / `manual_paste.py` / `output_store.py` 的 `extract_partial` | 抓取状态 | **否** |

**关键结论**：`Store.append_graph`（`storage.py:543-631`）只接收 `graph`，不读 `partial`、不读 `rejected_items`、不读 `orphan_claim_ids`。CLI 的 `partial` 只出现在 stdout / `--out` 文件里，**没有任何代码据此改变控制流**。

因此：`partial=true` **完全可以被下游忽略**。它不是发布闸门，也不是存储闸门。这一点在实施报告 §14.2 RISK-1 中已如实披露，本次审查确认该披露准确。

### Q5. `stats()` 新增字段是否有兼容性问题？

**无兼容性问题。**

| 检查项 | 结果 |
|---|---|
| 是否存在 `assertEqual(stats, {...})` 全等比较 | **不存在**（独立 grep 验证，0 命中） |
| 既有 9 个键的顺序/语义 | 未变；`orphan_claim_count` 追加在**末尾** |
| `stats()` 调用方 | 3 处生产（`cli.py:143`、`manual_input.py:153`、`manual_paste.py:533`）+ 2 处历史脚本 |
| 调用方取值方式 | 全部按 key 取值或整体序列化，不做全等比较 |
| `PasteBundle.summary()["graph"]` | 自动多出 `orphan_claim_count`，既有键不变；`test_manual_paste.py` 逐键断言仍通过 |
| 存储层 | `append_graph` 不写 `stats`，无影响 |

实测键序：

```
['record_count', 'origin_count', 'underlying_evidence_count', 'claim_count',
 'element_count', 'link_count', 'relation_count', 'proof_count',
 'conflict_count', 'orphan_claim_count']
```

**性能**：`stats()` 从 `O(1)` 变为 `O(|links| + |claims| log |claims|)`（每次调用重算）。当前规模无影响；高频轮询场景需注意（见 R-N4）。

### Q6. 是否存在测试通过但实际运行路径没有覆盖的情况？

**存在 2 处，其中 1 处为实质缺口。**

**缺口一（MAJOR，实质）**：**没有任何测试覆盖「ue↔record 错配」**。这正是 Q1 漏判一的场景，可通过人工输入构造、能通过 `validate()`、会让 `orphan_claim_count` 失真。测试套件 781 用例全绿，但该路径完全未测。

**缺口二（MINOR，覆盖了一条不可达路径）**：`test_dangling_link_does_not_count_as_valid` 用 `graph.links[id] = link` 直接注入，绕过 `add_link`。该状态在生产中不可达（`add_link:1415-1418` 会拦住）。测试作为「防御性断言」有价值，但它验证的不是真实运行路径。

**缺口三（MINOR）**：`test_read_only_and_idempotent` 用 `to_dict()` 之外的字段级比较，但未覆盖「调用 `orphan_claim_ids` 期间并发修改图」的场景（单线程模型下不适用）。

**已覆盖且有效的关键路径**：V-8 全 14 字段、嵌套位置、大小写变体（虽未断言，但本次审查补测）、`partial` 四种组合、非图模式、整份拒绝、`stats` 一致性、UNVERIFIED 语义、空图。

### Q7. 当前六文件 diff 是否存在与本轮任务无关的修改？

**不存在。**

逐文件核对（§3.2）确认：所有新增/删除行都能对应到 P0（`orphan_claim_ids` + `stats` 键）、P1（黑名单扩表）、P2（4 字段 + docstring）及其对应测试。

唯一在六文件之外的 tracked 变更是 `.gitignore`，属 B1-4 遗留，本轮未触碰。

### Q8. 是否可以安全提交这六个文件？

**暂不建议立即提交，建议先由负责人裁决 Q1 漏判一的语义归属。**

不建议立即提交的理由（非功能性阻断）：

1. **Q1 漏判一未被测试覆盖**：`orphan_claim_count` 是本次补丁的**核心安全信号**，而它在 ue↔record 错配场景下会给出错误结论。提交前至少应补一条测试固化当前语义（或修复）。
2. **该缺陷的归属需要裁决**：「有效关联」是否应包含 `link.record_id ∈ ue.record_ids`？这属于**模型语义定义**，不是补丁实现细节。若负责人认定「不需要」，则当前实现正确，只需补测试记录该边界；若认定「需要」，则需在 `validate()` 与 `orphan_claim_ids` 同时补校验——那是另一轮改动。
3. 其余发现（变体键名、未知键无告警、行尾符、`partial` 无消费者）均为 MINOR，不阻断提交。

**若负责人裁决「当前语义即为预期」**，则六个文件可以提交，条件是：补一条 ue↔record 错配的测试（明确固化「仍算有效关联」），并在 `orphan_claim_ids` docstring 中写明该边界。

---

## 8. 新发现风险

| 编号 | 级别 | 描述 | 是否本轮引入 |
|---|---|---|---|
| **R-N1** | **MAJOR** | `orphan_claim_ids` 不校验 `link.record_id ∈ ue.record_ids`。人工输入显式给 `record_id` 时可构造「证据 A 配原文 B」的 link，仍判非孤立，`validate()` 也放行。使 `orphan_claim_count == 0` 失真 | **否**（`validate()` 修改前即如此，P0 继承） |
| **R-N2** | MINOR | V-8 为精确字符串匹配，`Level` / `LEVEL` / `level ` 等变体被**静默接受**（不可注入，因读取侧同样精确）。违反「不得静默忽略」的严格解读 | 是（P1 未处理变体） |
| **R-N3** | MINOR | `load_manual_bundle` 对**任何未知键**均静默忽略、无 warning。实测 `claims[0].foo_unknown` / `claims[0].conflicts` / `claims[0].superseded_by` 全部 `rejected=0, warnings=0`。这是排除 `conflicts` 的代价：`Claim.conflicts`（系统字段）与顶层 `conflicts`（合法业务）同名不同层，黑名单无法区分 | 否（通用行为预先存在） |
| **R-N4** | MINOR | `stats()` 每次调用重算 `orphan_claim_ids`，复杂度上升 | 是（P0） |
| **R-N5** | MINOR | `git diff --check` 报 200+ 处 trailing whitespace，实为 CRLF + `core.autocrlf=true` 的表现，真实行尾空白为 0 | 否（仓库既有行尾策略） |
| **R-N6** | MINOR | `partial` 与 `orphan_claim_ids` 均为「只写不读」信号，`Store.append_graph` 不消费，孤立 Claim 仍可入库 | 是（设计如此，已披露） |
| **R-N7** | INFO | `orphan_claim_ids` 不校验 `derived_from_claim_id` 断链（`Claim.__post_init__` 只校验 ID 格式） | 否 |

### 与实施报告已披露风险的关系

实施报告 §14.2 列出 RISK-1 ~ RISK-6。本次审查：

- **RISK-1（`partial` 是被动信号）**：确认成立，与 R-N6 对应。
- **RISK-2（`has_rejections` 死代码）**：未复测，但 `partial` 与 `has_rejections` 语义重叠的问题依然存在。
- **RISK-3（`stats()` 复杂度）**：确认成立，与 R-N4 对应。
- **RISK-4（黑名单是键名匹配，不理解上下文）**：确认成立，并新增具体证据（R-N2 变体、R-N3 未知键）。
- **RISK-5（不覆盖 `derived_from_claim_id` 断链）**：确认成立，与 R-N7 对应。
- **RISK-6（负向验证覆盖有限）**：确认成立。

**实施报告未披露 R-N1**。这是本次独立审查的净新增发现。

---

## 9. 是否建议提交

### **不建议立即提交。建议先做一次语义裁决 + 补一条测试。**

具体建议（不构成本轮实施）：

1. **请负责人裁决**：`link.record_id` 是否必须属于 `link.ue_id` 对应的 `ue.record_ids`？
   - 若「必须」→ 需在 `validate()` 与 `orphan_claim_ids` 补校验（另一轮改动，超出本次补丁范围）。
   - 若「不必」→ 当前实现正确，但应补一条测试把该边界写成显式契约，并在 docstring 注明。
2. 补一条 `ue↔record` 错配的测试（无论裁决结果如何，都应有测试固化）。
3. 可选（MINOR）：为 `scan_forbidden_fields` 增加未知键 warning，或对键名做 `strip().lower()` 归一化。
4. 可选（MINOR）：处理 CRLF/LF 混用（加 `.gitattributes` 或统一行尾），以消除 `git diff --check` 噪音。

### 若必须二选一

| 裁决 | 是否可提交 |
|---|---|
| 负责人认定「ue↔record 一致性不是有效关联的组成部分」 | **可以提交**（补测试后） |
| 负责人认定「必须校验」 | **不可提交**（需先修复） |
| 负责人未裁决 | **暂不提交** |

---

## 10. 本轮访问计数

| 项 | 计数 | 说明 |
|---|---|---|
| 网络请求（HTTP/HTTPS） | **0** | socket 守卫拦截计数 `[]` |
| socket 连接尝试 | **0** | `verify.py` 与 `bbc_regression.py` 均安装守卫 |
| 外部模型调用（DeepSeek / 其他） | **0** | `DEEPSEEK_API_KEY` 未设置 |
| 外部 API 调用 | **0** | — |
| Telegram 推送 | **0** | — |
| SQLite 写入 | **0** | 全部使用内存 `TopicGraph`；CLI 未传 `--db`；临时 JSON 写在 `TemporaryDirectory` |
| 生产目录 `D:\premier-league-bot` 访问 | **0** | 全程仅在 `D:\yuewei-intelligence-dev` 与 `D:\tmp\` 操作 |
| 仓库文件修改 | **0** | 六文件哈希与实施报告完全一致；仅新增本报告 |
| Git 写操作 | **0** | 无 add / commit / push / reset / checkout / stash |
| BBC 样本修改 | **0** | v4 与负向副本哈希前后一致 |

环境：Python 3.13.14，`DEEPSEEK_API_KEY` UNSET。

### 本轮产物

| 文件 | 位置 | 说明 |
|---|---|---|
| 本报告 | `tools/topic_verifier/output/MANUAL_BUNDLE_P0_P1_P2_INDEPENDENT_REVIEW.md` | 交付物（output 目录已被 `.gitignore` 忽略） |
| 验证脚本 | `D:\tmp\p0p1p2_independent_review\verify.py` | 仓库外，含 socket 守卫 |
| 验证结果 | `D:\tmp\p0p1p2_independent_review\verify_result.json` | P0/P1/P2 运行时证据 |
| 回归脚本 | `D:\tmp\p0p1p2_independent_review\bbc_regression.py` | 仓库外，含 socket 守卫 |
| 回归结果 | `D:\tmp\p0p1p2_independent_review\bbc_result.json` | 29/29 PASS |
| stderr | `verify_stderr.txt` / `bbc_stderr.txt` | 均为空 |

---

## 11. 最终结论

# CONDITIONAL PASS

**判定依据：**

| 维度 | 结论 |
|---|---|
| P0 实现与设计一致性 | **PASS** — 只读属性、三重存在性、UNVERIFIED 不误判、无副作用、`stats` 与属性一致 |
| P1 实现与设计一致性 | **PASS** — 14 字段与 `dataclasses.fields(Claim)` 精确对齐（11 真实字段 + 3 别名/外部字段）；14 字段逐一实测拒绝；`conflicts`/`superseded_by` 实测可用 |
| P2 实现与设计一致性 | **PASS** — `partial` 四场景正确；三字段一致；`ok` 与退出码保留；非图模式字段统一 |
| 测试 | **PASS** — 定向 274/274；全量 781 用例 / 779 通过 / 0 失败 / 0 错误 / 2 跳过 |
| BBC 正向回归 | **PASS** — 全部预期值吻合 |
| BBC 负向回归 | **PASS** — 4 条拒绝、Claim 保留、orphan=1、`partial=true` |
| 边界遵守 | **PASS** — 0 网络 / 0 模型 / 0 Telegram / 0 DB / 0 生产目录 / 0 Git 写 |
| **语义完整性** | **CONDITIONAL** — 发现 R-N1（MAJOR）：ue↔record 错配仍判为有效关联，可被人工输入构造，无测试覆盖 |

**为什么不是 PASS：**

`orphan_claim_count` 是本次补丁的**核心安全信号**。R-N1 证明该信号在「证据与原文错配」场景下会给出「有证据」的结论，而该场景**可通过人工输入构造**且**完全未被测试覆盖**。这不构成功能失败，但意味着补丁声称的「识别无有效证据的 Claim」在语义上尚不完整。

**为什么不是 FAIL：**

R-N1 **不是本轮引入**——`validate()` 在修改前就不校验 ue↔record 一致性，`orphan_claim_ids` 只是如实继承了该宽松定义，并**精确实现了它自己 docstring 所述的定义**（三重存在性）。P0/P1/P2 三项的实现要求逐条满足，测试与回归全部通过，无功能缺陷、无边界突破。

**阻断原因（若负责人认为需阻断）：**

唯一阻断点是 R-N1 的语义归属未裁决。裁决为「不需要校验」则补测试后可提交；裁决为「需要校验」则需另起一轮修复。

### 明确声明

- 本轮**不是** T3，**不代表** R-10 关闭，**不代表**具备发布能力
- 本轮**未获得** Git 提交授权，**未执行**任何 Git 写操作
- `orphan_claim_count` **不代表**任何「已核验」含义
- `partial=true` **不代表**可发布，且**当前无任何代码消费该信号**
- 一次负向样本通过**不能**推广为「所有伪造 span 都会被拒绝」
- 本报告的「CONDITIONAL PASS」**不是**提交批准
