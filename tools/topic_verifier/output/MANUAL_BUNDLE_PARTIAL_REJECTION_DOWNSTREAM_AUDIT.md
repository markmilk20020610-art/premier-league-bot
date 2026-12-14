# ManualBundle 部分拒绝后的下游消费安全审查（只读）

## 1. 开发目录、分支、HEAD

| 项 | 值 |
|---|---|
| 开发目录 | `D:\yuewei-intelligence-dev` |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD（审查前） | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| HEAD（审查后） | `f8c0ce4461f63190a79de21933c4f9ea72823de1`（一致） |
| 预期 HEAD 是否匹配 | **是** |
| 工作区条目数 | 26 → 26（未变） |
| 审查时间 | 2026-11-11 13:27–13:33（本机 +08:00） |

---

## 2. 审查范围与限制

### 2.1 本轮要回答的问题

`load_manual_bundle` 返回 `has_rejections=true` 且保留孤立 Claim 时，**下游是否存在把无证据 Claim 当成有效情报继续处理的路径**。

### 2.2 方法

静态代码阅读 + 全仓符号搜索 + 调用链追踪。**未运行任何业务代码**（不重新加载 BBC v4，不重跑负向测试）。

### 2.3 限制（必须先声明）

| 限制 | 说明 |
|---|---|
| 只看当前分支 | 计划中的 T4/T5/T6 模块不存在，**不能**据此推断未来行为 |
| 无动态验证 | 结论全部来自源码与符号引用，**没有**运行时探针证明「某条路径实际被执行」 |
| 不覆盖测试断言之外的语义 | 测试断言只说明「当前被固定下来的行为」，不等于设计正确 |
| 「下游」定义为仓内可见的调用者 | 仓库外若有程序直接读 SQLite / stdout JSON，本审查**无法**覆盖 |
| 不评估 V-1 本身是否正确 | 上一轮负向测试已证 V-1 生效；本轮只问拒绝**之后**是否仍 fail-closed |

---

## 3. `has_rejections` 的定义与传播

### 3.1 定义（两处，语义不同）

**`ManualBundle.has_rejections`** — `manual_input.py:113-115`

```python
@property
def has_rejections(self) -> bool:
    return bool(self.rejected_items)
```

即：**只要存在任意一条 rejected item 就为真**，不区分拒绝类型（evidence / link / claim / record / relation / proof / conflict / origin）、不区分严重度、不区分「是否还有可用证据」。

**`PasteBundle.has_rejections`** — `manual_paste.py:518-520`

```python
@property
def has_rejections(self) -> bool:
    return bool(self.all_rejected())
```

其中 `all_rejected()`（`:511-516`）= 粘贴层 `rejected_items` + `self.bundle.rejected_items`（若 bundle 存在）。

### 3.2 全仓引用情况（关键发现）

`grep -rn "has_rejections"` 全仓 **仅 3 处**：

| 位置 | 性质 |
|---|---|
| `tools/topic_verifier/manual_input.py:114` | **定义** |
| `tools/topic_verifier/manual_paste.py:519` | **定义** |
| `tests/topic_verifier/test_manual_input.py:101` | **测试断言**（`self.assertTrue(bundle.has_rejections)`） |

→ **生产代码中 0 个调用方检查该标志。** 两个 `has_rejections` 属性在运行期都是**死代码**（`PasteBundle.has_rejections` 连测试都没用）。

### 3.3 `rejected_items` 的传播（与 `has_rejections` 相反，是「可见但不管控」）

| 环节 | 位置 | 行为 |
|---|---|---|
| 定义 | `manual_input.py:109` | `rejected_items: list[RejectedItem]` |
| 汇总输出 | `manual_input.py:117-126` `summary()` | 输出 `rejected_count` 与 `rejected_items`（**不输出 `has_rejections`**） |
| 合并 | `manual_paste.py:511-516` `all_rejected()` | 粘贴层 + 校验层合并 |
| 汇总输出 | `manual_paste.py:528-531` | 输出 `rejected_count` 与 `rejected_items` |
| CLI 输出 | `cli.py:116` | `rejected=[r.to_dict() for r in bundle.rejected_items]` |
| CLI payload 默认 | `cli.py:85` | `"rejected_items": rejected or []` |

**结论**：`rejected_items` **会被完整保留并输出**（可审计），但**没有任何代码据此改变控制流**——不阻断、不降级、不标记。

---

## 4. 孤立 Claim 的实际下游调用链

### 4.1 `load_manual_bundle` 的生产调用方（仅 2 处）

| 调用方 | 位置 | 拿到什么 |
|---|---|---|
| CLI | `cli.py:98` `bundle = load_manual_bundle(args.input)` | `bundle.topic` / `bundle.graph` / `bundle.rejected_items` / `bundle.warnings` |
| 人工粘贴 | `manual_paste.py:985` `bundle = load_manual_bundle(data)` | 存入 `PasteBundle.bundle`；后续只用 `bundle.graph.records`、`bundle.rejected_items`、`bundle.warnings` |

其余引用全部在 `tests/`（`fixtures.py:12`、`test_storage.py:15`、`test_manual_input.py`、`test_cli.py`）。

### 4.2 三条「只取内部对象、不看拒绝标志」的路径

| # | 位置 | 代码 | 后果 |
|---|---|---|---|
| 1 | `cli.py:111` | `store.append_graph(bundle.graph)` | 整张图（含孤立 claim 与 3 个 element）**写入 SQLite** |
| 2 | `cli.py:115` | `stats=bundle.graph.stats()` | payload 只报 `claim_count=1`，**不含「其中 0 条有证据」** |
| 3 | `manual_paste.py:994-999` | `accepted = [bundle.graph.records[...]]` → `store.save_records(...)` | 只落 Record，claim 留在内存 `PasteBundle.bundle` 里 |

### 4.3 CLI 的返回语义（问题核心）

`cli.py:68-89` `_result_payload()` **硬编码** `"ok": True`（`:78`），且 `run()` 在 JSON 模式下**无条件**走到 `return _result_payload(...)`（`:112-119`）。

因此：**即使 `rejected_items` 有 4 条、`ue=0`、`link=0`，CLI 仍返回 `ok: true` 且退出码 `0`**。

`cli.py:161-166` 的异常分支只覆盖 `InputValidationError` / `ManualInputError` / `ModelValidationError` / `StorageError` / `OSError`——**条目级拒绝不抛这些异常**，所以永远不会进入失败分支。

### 4.4 这不是实现缺陷，而是被测试固定的设计

`tests/topic_verifier/test_cli.py:269-278`：

```python
def test_json_mode_rejects_links_without_span(self):
    code, out, _ = _run(["--mode", "json", "--input", self._case_without_span()])
    self.assertEqual(code, EXIT_OK, "整份输入仍应生成结果，只是 link 被拒绝")
    data = json.loads(out)
    self.assertEqual(data["stats"]["link_count"], 0, "无 span 的 link 不得入库")
    self.assertEqual(len(data["rejected_items"]), 3)
```

→ 「部分拒绝仍返回成功」是 **V-10 条目级语义的既定意图**（`manual_input.py:22` V-10 定义、`:287-288`/`:324-327` 只 append 不 raise）。本审查**不把它当作 bug**，但必须指出：**项目目前没有任何一层把它转成「结果不可直接消费」的信号。**

### 4.5 存储层的行为（`storage.py`）

`Store.append_graph`（`:543-631`）：

1. `:550-552` 先调 `graph.validate()`，失败抛 `StorageError`，事务不开启 —— **这是唯一的图级闸门**；
2. `:581-590` 写 `claims` 与 `elements`，**不检查该 claim 是否有任何 link**；
3. `:591-596` 写 `claim_evidence_links`（本例为空）。

而 `TopicGraph.validate()`（`models.py:1514-1583`）**不包含「claim 必须有 link」的检查**（详见 §6.B）。

→ **孤立 claim 与它的 3 个 element 会被完整写入 `claims` / `elements` 表，且不带任何「无证据」标记。**

`Store.load_graph`（`storage.py:921`）确实能读回，但**全仓只有测试调用它**（`tests/topic_verifier/test_storage.py`），无生产消费者。

### 4.6 `output_store.py` 与 Claim 无关

`grep -i "claim" tools/topic_verifier/output_store.py` → **0 命中**。该模块只处理 `Record` 与原始快照。

### 4.7 Telegram 无路径

`bot.py`（仓库根，唯一 Telegram 推送实现）中 `grep -c "topic_verifier"` = **0**。它不 import、不读取 `tools/topic_verifier` 的任何产物（`grep "topic_verifier/output\|tv.sqlite"` 全仓仅命中 `cli.py:12` 的一行文档示例）。

→ **孤立 Claim 当前无法到达 Telegram。**

---

## 5. 八个处理环节的实现状态

| # | 环节 | 状态 | 依据 |
|---|---|---|---|
| 1 | Claim 可被独立读取 | **已实现** | `models.py:1384-1385` `add_claim` 注册；`models.py:1496-1500` `claims_for_evidence` / `elements_for_evidence`；`models.py:1605` `to_dict()` 序列化 claims |
| 2 | Claim 拆分 / 结构化处理 | **NOT IMPLEMENTED** | `claim_extractor.py` **不存在**（T3 计划文件，见计划第 779 行）；`tests/topic_verifier/test_claims.py` **不存在** |
| 3 | 证据等级 / 可信度判断 | **NOT IMPLEMENTED** | `levels.py` **不存在**（计划第 865 行，T5）；`Claim.level` 字段存在但**无生产者**（§6.C） |
| 4 | 主题验证 / 事实核验 | **NOT IMPLEMENTED** | 仓内无任何模块消费 claim 做核验 |
| 5 | 多源融合 | **NOT IMPLEMENTED** | `source_graph.py` / `evidence_linker.py` / `independence.py` **均不存在**（计划第 793 行，T4） |
| 6 | 概率预测 | **NOT IMPLEMENTED** | 全仓 `grep -i probability`（排除 tests/output）= **0 命中** |
| 7 | 编辑决策 | **NOT IMPLEMENTED** | 无对应模块；计划中属 T6 之后的阶段 |
| 8 | Telegram 推送 | **模块存在，但与本链路无关** | `bot.py` 有完整推送实现（`:279-500`），但 `grep -c topic_verifier bot.py` = **0** |

**必须区分**：第 2/3/4/5/7 项的「不存在」是指**当前分支没有该模块**，不是「有接口未接线」。计划文档（`IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` 第 738、818-826、865-866 行）描述了 T5 `levels.py`、T6 `gate.py` / `report.py`，但**这些文件在本分支不存在**，因此**不能把计划中的闸门说成已经运行的代码**。

---

## 6. 三类安全条件的源码证据

### A. Bundle 级拒绝标志

| 检查项 | 结果 | 证据 |
|---|---|---|
| 下游是否执行 `if bundle.has_rejections:` | **否，0 处** | §3.2 全仓仅 3 处引用，无生产调用 |
| CLI 是否因拒绝改变退出码 | **否** | `cli.py:78` `"ok": True` 硬编码；`:112-119` 无条件返回；`:161-166` 只捕获异常 |
| `append_graph` 是否感知拒绝 | **否** | `cli.py:111` 只传 `bundle.graph`，`ManualBundle` 本身不外传 |
| `PasteBundle` 是否感知拒绝 | **否** | `manual_paste.py:1007-1015` 返回对象带 `rejected_items`，但 `has_rejections` 无人读 |

**判定：A 条件不成立。**

### B. Claim 证据完整性

| 拟检查的约束 | 是否存在 | 证据 |
|---|---|---|
| Claim 必须至少关联一个有效 Evidence | **不存在** | `TopicGraph.validate()`（`models.py:1514-1583`）逐表检查 records/origins/ue/links/relations/conflicts 的引用完整性，**但没有「每个 claim 至少一条 link」的循环** |
| Claim 必须至少存在一个有效 Evidence Link | **不存在** | 同上；`add_claim`（`:1384-1385`）只做 `_register_entity`，不检查 link |
| Evidence Link 必须引用真实存在的 UE | **存在** | `add_link:1419-1420`；`validate():1556-1557` |
| Claim 不能仅凭 `claim_text` 被当成已验证事实 | **无运行时约束** | `Claim.__post_init__`（`:1106-1130`）只强制：`claim_text` 非空、`claim_evidence_model` 合法、**至少 1 个 element**（`:1127-1130`）、element ID 唯一且归属一致。**完全不涉及证据** |

**关键对比**：模型**强制要素存在**（`Claim 必须至少有一个要素`），却**不强制证据存在**。这正是负向测试留下的「1 claim + 3 element + 0 ue + 0 link」状态能通过 `validate()` 的原因。

**判定：B 条件不成立（要素级有约束，证据级无约束）。**

### C. 状态降级与隔离

| 拟区分的状态 | 类型层是否存在 | 运行期是否有生产者 |
|---|---|---|
| 已验证 Claim | 无独立字段 | **无** |
| 待验证 Claim | 无独立字段 | **无** |
| 无证据 Claim | 无独立字段 | **无** |
| 部分拒绝 Bundle 中残留的 Claim | 无标记 | **无** |

具体证据：

1. `OutputClass` 枚举（`models.py:345-351`）包含 `UNCONFIRMED`，语义上可用于「未确认」；但 `grep -rn "output_class" tools/` 仅 3 处，全部在 `models.py`（`:1081` 声明、`:1149`/`:1152` 校验），**无任何赋值点**。
2. `Claim.level` / `Claim.output_class` / `Claim.publishable_subset` / `Claim.blocking_elements` 字段存在（`:1081-1089`），但 `_build_claim`（`manual_input.py:668-680`）构造 `Claim(...)` 时**只传** `claim_id` / `claim_text` / `claim_evidence_model` / `required_elements` / `derived_from_claim_id` / `claim_kind` / `created_at`——**从不传** level 相关字段。
3. **V-8 黑名单与模型字段名不匹配**（新发现）：
   - `FORBIDDEN_CONCLUSION_FIELDS = {claim_level, element_level, gate, publishable_subset}`（`manual_input.py:76-78`）
   - 模型实际字段是 `level`（`:1082`）与 `element_level_summary`（`:1084`）
   - 因此输入里写 `"level": "E0"` 或 `"element_level_summary": {"e1":"E0"}` **不会被 V-8 拦截**；
   - 目前之所以无害，是因为 `_build_claim` **不读取**这两个键（静默忽略），而不是因为 V-8 拒绝了它们。
   - **风险方向**：一旦未来 `_build_claim` 增加 `level=item.get("level")`，V-8 将无法阻止人工输入直接注入等级。

**判定：C 条件不成立（类型层有壳，运行期无状态、无标记）。**

---

## 7. 调用链矩阵

| 环节 | 文件与行号 | 输入对象 | 是否检查 `has_rejections` | 是否检查有效证据 | 是否可能继续处理孤立 Claim |
|---|---|---|---|---|---|
| CLI JSON 入口 | `cli.py:95-98` | 输入路径 | **否** | **否** | **是**（无条件继续） |
| CLI 结果组装 | `cli.py:68-89`、`:112-119` | `bundle` | **否** | **否** | **是**（`ok:true` 硬编码） |
| CLI 落库 | `cli.py:108-111` | `bundle.graph` | **否** | **否** | **是**（写入 claims/elements） |
| CLI 退出码 | `cli.py:152-181` | payload | **否** | **否** | **是**（返回 0） |
| 图一致性校验 | `models.py:1514-1583` | `TopicGraph` | **否** | **否** | **是**（无 claim↔link 覆盖检查） |
| SQLite 写入 | `storage.py:543-631` | `TopicGraph` | **否** | **否** | **是**（`:581-590`） |
| SQLite 读回 | `storage.py:921` | db 路径 | — | — | **否**（无生产调用方） |
| 人工粘贴入口 | `manual_paste.py:881-1015` | payload + materials | **否**（`has_rejections` 未读） | **否** | **是**（`PasteBundle.bundle` 保留） |
| 粘贴结果汇总 | `manual_paste.py:522-534` | `PasteBundle` | **否** | **否** | **是**（只报 `rejected_count`） |
| 记录落盘 | `manual_paste.py:994-999` | `graph.records` | **否** | — | **否**（只处理 Record） |
| Claim 拆分 | — | — | **NOT IMPLEMENTED** | — | — |
| 等级 / 可信度 | — | — | **NOT IMPLEMENTED** | — | — |
| 多源融合 | — | — | **NOT IMPLEMENTED** | — | — |
| 概率预测 | — | — | **NOT IMPLEMENTED** | — | — |
| 编辑决策 | — | — | **NOT IMPLEMENTED** | — | — |
| 发布闸门 | — | — | **NOT IMPLEMENTED**（`gate.py` 不存在） | — | — |
| 报告生成 | — | — | **NOT IMPLEMENTED**（`report.py` 不存在） | — | — |
| Telegram 推送 | `bot.py:279-500` | 生产流水线自有数据 | **否** | **否** | **否**（`bot.py` 不 import `topic_verifier`，无数据通路） |

---

## 8. 风险等级与裁决依据

### 8.1 总判：**HIGH**

### 8.2 逐项裁决

| # | 发现 | 等级 | 裁决依据 |
|---|---|---|---|
| **H-1** | CLI 在部分拒绝时仍返回 `ok:true` + 退出码 0，`_result_payload` 硬编码成功 | **HIGH** | 存在**明确的下游处理路径**（stdout / `--out` 文件 / `--db`），但「最终发布」尚未实现 → 符合 HIGH 定义。**不判 CRITICAL**：没有任何已实现环节把 claim 标记为已验证或推送到发布通道 |
| **H-2** | `--db` 时孤立 claim 与其 element 被写入 SQLite，且不带「无证据」标记 | **HIGH** | 路径明确（`cli.py:111` → `storage.py:581-590`）；`validate()` 不拦；读回后与正常 claim 无法区分。**不判 CRITICAL**：`load_graph` 无生产消费者 |
| **M-1** | `ManualBundle.has_rejections` / `PasteBundle.has_rejections` 在生产代码零调用 | **MEDIUM** | 接口提供了防护钩子但**无人使用**；属「调用约定未明确防护」→ MEDIUM |
| **M-2** | 无 claim 级证据完整性约束（只强制 element，不强制 link） | **MEDIUM** | 设计上把该约束留给 T5/T6，但**当前分支无任何一层兜底**；不判 HIGH 是因为尚无消费路径把它当已验证事实 |
| **M-3** | 无 claim 状态隔离；`OutputClass.UNCONFIRMED` 与 `Claim.level` 无生产者；V-8 黑名单键名与模型字段名不匹配 | **MEDIUM** | 「无法区分已验证 / 待验证 / 无证据」是结构性缺口；V-8 名称不匹配目前靠「构造器不读」侥幸安全 |
| **L-1** | V-1 / V-10 本身 fail-closed（错误 span 被拒、不入图、不生成 link） | **LOW** | 上一轮负向测试有运行时证据 |
| **L-2** | `Store.append_graph` 在写库前执行 `graph.validate()`，失败整体回滚 | **LOW** | `storage.py:546-552`、`:628-629` —— 明确的图级 fail-closed 闸门（**但不含证据完整性**） |

### 8.3 为什么不是 CRITICAL

判 CRITICAL 需要「孤立 Claim 可以进入**发布**或被当成**已验证事实**」的明确路径。逐条排除：

| 可能路径 | 是否存在 | 证据 |
|---|---|---|
| 进入 Telegram | **否** | `bot.py` 零引用 `topic_verifier` |
| 进入发布闸门 | **否** | `gate.py` 不存在 |
| 被标记为已验证 | **否** | `output_class` / `level` 无生产者；`verification_status` 只存在于 link 层，本例 link 为 0 |
| 进入报告 | **否** | `report.py` 不存在 |
| 被下游读回使用 | **否** | `load_graph` 仅测试调用 |

因此：**「路径存在但终点未实现」= HIGH，不是 CRITICAL。**

### 8.4 为什么不是 MEDIUM

MEDIUM 的定义是「目前未发现实际消费路径」。但 H-1/H-2 的消费路径是**已实现并已接线**的（`cli.py:111` 就是真实调用），不是设想。所以整体不能降到 MEDIUM。

---

## 9. 是否需要增加下游拒绝门禁

**需要，但不是现在立刻改代码。** 理由分三层：

| 层 | 现状 | 结论 |
|---|---|---|
| 契约层 | `V-10` 明确是「条目级拒绝，其余继续」（`manual_input.py:22`），测试也把「部分拒绝仍 exit 0」固定下来（`test_cli.py:271`） | **契约本身没错**，错的是**没有任何一处把「部分拒绝」转换成对下游可见的风险信号** |
| 传输层 | `rejected_items` 已完整输出 | **可观测性已有**，缺的是**判定语义** |
| 消费层 | 全部消费方（cli / manual_paste / storage）都只取内部对象 | **真正的缺口**：三个消费方都没有「先判拒绝、再决定是否当正常结果」的分支 |

**建议的最小门禁落点（按侵入性从低到高）**：

1. **只读派生态**（零破坏）：在 `ManualBundle` 增加 `evidence_complete_claim_ids` / `orphan_claim_ids` 只读属性，或在 `graph.stats()` 增加 `orphan_claim_count`。不改任何现有行为，只让缺口**可被看见**。
2. **CLI payload 语义修正**（会动测试）：`ok` 改为 `not bundle.has_rejections`，或新增 `partial: true` 字段；同步更新 `test_cli.py:271` 的断言。
3. **存储层可选严格模式**（会动 API）：`append_graph(graph, *, require_claim_evidence=False)`，为 True 时对孤立 claim 抛 `StorageError`。
4. **图级严格校验**（影响面最大）：`TopicGraph.validate(require_claim_evidence=True)`。

第 1 项**不破坏任何现有测试**，建议优先；第 2~4 项需要负责人裁决契约变更。

---

## 10. 推荐的最小修复方向（本轮不实施）

| 优先级 | 建议 | 落点 | 风险 | 是否破坏现有测试 |
|---|---|---|---|---|
| P0 | 增加 `orphan_claim_ids` 只读属性 + 在 `stats()` 输出 `orphan_claim_count` | `models.py:1585-1596`、`manual_input.py:117-126` | 极低（纯增字段） | **否**（现有断言不校验 `stats()` 的键集合——**需复核**，见下） |
| P1 | V-8 黑名单补齐 `level` / `element_level_summary` / `output_class` | `manual_input.py:76-78` | 低 | **可能破坏**：若有测试用这些键作合法输入，会被新拦截 |
| P2 | CLI payload 增加 `partial: bool`（不改 `ok`） | `cli.py:68-89`、`:112-119` | 低 | **否**（新增键） |
| P3 | `append_graph` 增加 `require_claim_evidence` 开关（默认 False） | `storage.py:543-552` | 中 | 否（默认关闭） |
| P4 | `TopicGraph.validate()` 增加可选 `require_claim_evidence` | `models.py:1514` | 中高 | 否（默认关闭），但需检查所有调用点 |

**P0 的「是否破坏测试」需要先核实**：`tests/` 中若有对 `stats()` 做**全等比较**的断言，新增键会失败。本轮**未执行测试**，故标记为「需核实」，不得写成「不破坏」。

**明确不建议**：直接删除孤立 claim。理由：`manual_paste.py:893-896` 的设计意图是「原文材料不可再生，不能因校验失败就抹掉」；同理，claim 被保留是为了让负责人看到「人工声明了但没证据」，删除会丢失这一信号。正确方向是**标记**，不是**删除**。

---

## 11. 源码、测试、配置文件前后哈希对照

审查前记录于 13:27，审查后复核于 13:33。**全部一致。**

| 文件 | 字节 | SHA256（前 = 后） |
|---|---|---|
| `tools/topic_verifier/__init__.py` | 901 | `475f56b5a48a1e3c8ab77419b295090aa5bb520c052f2876e8747e7faff463d5` |
| `tools/topic_verifier/acquisition.py` | 46,479 | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a` |
| `tools/topic_verifier/cli.py` | 6,588 | `5735f7d27d4053a56324116b57b7ba189c0cf895327ae0220332c00d781c36b0` |
| `tools/topic_verifier/input_handler.py` | 12,056 | `bff0707576eca9fb5cabba044f2e33050372e65017782515cf42ab8859a1d765` |
| `tools/topic_verifier/manual_input.py` | 39,328 | `4b89ffc805d361cbc00093809e1abf95df4fcd5fc9a0456b78f4eee580edefc3` |
| `tools/topic_verifier/manual_paste.py` | 44,259 | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` |
| `tools/topic_verifier/models.py` | 70,078 | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` |
| `tools/topic_verifier/output_store.py` | 26,437 | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` |
| `tools/topic_verifier/publisher_registry.py` | 18,135 | `7038e2ce83b16a1905b4032d9c01fe4f54071e9afb739d37048e5125a203e7e9` |
| `tools/topic_verifier/storage.py` | 52,185 | `cb728afabf8e32e3f8b4825dffd7e980819d0de0e5f303b5f838ff4e8993ab08` |
| `tests/topic_verifier/__init__.py` | 167 | `0bc19660d4c67fe5820652544526228fa1944ea88cfda6fd5b93e8652e75a099` |
| `tests/topic_verifier/fixtures.py` | 6,714 | `91ae6828c672e14b9c879a08849cfda0ffe1665d2d3551361ee056f8194dabf9` |
| `tests/topic_verifier/run_tv.py` | 3,070 | `ba229ebb3b53076784094d3d61d72d84129e15ce6670377569566b719734f4cc` |
| `tests/topic_verifier/test_acquisition.py` | 68,618 | `3cbf678eb793030b2553c9a77e3a287eb26bba062e64f11358b72627a8fe4744` |
| `tests/topic_verifier/test_cli.py` | 11,724 | `cc5259d79ea60f369d72f628827e3dccebf121d2712d4a3d4cbf45d7641fdfaf` |
| `tests/topic_verifier/test_degradation.py` | 31,898 | `cdec4468cb817d0645d1f3a66918cf7650b8413383c1f32cd6979500c49795e5` |
| `tests/topic_verifier/test_extraction_gate.py` | 10,099 | `f19b06b1037706b8ccacd32c78a6c33412058f4a5538a3358d027d9b774bbe00` |
| `tests/topic_verifier/test_manual_input.py` | 48,073 | `1b031c3c4547980907bda929b78af735858723acf2e5c89a6a19e6e97ca56813` |
| `tests/topic_verifier/test_manual_paste.py` | 64,221 | `a0137c3f7c8d8e0e0f9eae3646400dd9ff9fb0452c73db75d36ca0ae3154c77e` |
| `tests/topic_verifier/test_models.py` | 47,003 | `feb722522c58349ea479699aa781bde917188b8a74507359fecaa70e27b75def` |
| `tests/topic_verifier/test_publisher.py` | 23,084 | `b44bf0db2e5c3e687615dcc4d1ee16649f8139ae56e5b4ec49dfe722d04e779f` |
| `tests/topic_verifier/test_storage.py` | 73,036 | `4b865a643560796688edf070a8be7d4151541cf80ab5caaa7e07ca95963b499d` |
| `bot.py` | 234,310 | `0278c7467d36eea11b14b3f043480f63209aad987899af5efd2f93b5f8def5ed` |
| `evidence.py` | 72,450 | `f0943a04997ce79591ef5cc9b83c7395ccfb14b0d344e5c4565c840f8356bef7` |
| `ai_provider.py` | 39,406 | `da65a5e0455f2bca58014ca74e7c37ca961ff57816a7f6aee3dadae6320d0ee4` |
| `.gitignore` | 6,061 | `180776c17088e4e0fb9818292a164221252d3e67439904de57bf3577167c393c` |

---

## 12. Git 状态与 HEAD 前后对照

| 项 | 审查前 | 审查后 |
|---|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition` | 同左 |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` | 同左 |
| 工作区条目数 | **26** | **26** |
| `git add` / `commit` / `push` | 未执行 | 未执行 |
| 本报告位置 | `tools/topic_verifier/output/MANUAL_BUNDLE_PARTIAL_REJECTION_DOWNSTREAM_AUDIT.md`（被 `.gitignore:247` 忽略） | 同左 |

---

## 13. 网络、模型、Telegram 调用情况

| 项 | 实际 |
|---|---|
| HTTP / 网络请求 | **0 次**（本轮未运行任何采集或加载代码） |
| 外部模型 / API（DeepSeek 等） | **0 次** |
| Telegram 推送 | **0 次** |
| T3 完整流程 | 未执行 |
| 业务代码执行 | **0 次**（纯静态阅读 + `grep` / `sed` 只读查看） |
| 生产目录 `D:\premier-league-bot` | **未访问** |

---

## 14. 报告自身

| 项 | 值 |
|---|---|
| 路径 | `D:\yuewei-intelligence-dev\tools\topic_verifier\output\MANUAL_BUNDLE_PARTIAL_REJECTION_DOWNSTREAM_AUDIT.md` |
| 字节数 / 行数 / SHA256 | 见交付回执（避免报告自引用矛盾） |

---

## 15. 收尾

本轮完成：符号搜索 → 调用链追踪 → 三类安全条件核查 → 八环节状态确认 → 调用链矩阵 → 风险裁决 → 本报告。

**总判：HIGH。** 核心结论一句话：

> V-1/V-10 的**拒绝本身**是 fail-closed 的（错误 span 不入图、不生成 link），但**拒绝之后**没有任何一层把「部分拒绝」转换成对下游的阻断信号——`has_rejections` 是死代码，CLI 仍报 `ok:true`，孤立 claim 仍会随 `--db` 落库，且与正常 claim 无法区分。当前之所以还不是 CRITICAL，唯一原因是**发布/定级/报告三个终点模块在本分支都不存在**。

本轮**未**修改源码、测试、配置、样本或门禁文件；**未**新增测试；**未**修复任何问题；**未**启动 T3；**未**执行 `git add`/`commit`/`push`。

报告结束。等待负责人审查后再决定是否进入下游门禁验证。
