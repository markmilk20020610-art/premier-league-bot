# ManualBundle 部分拒绝安全补丁（P0/P1/P2）实施报告

- 报告日期：2026-11-11
- 开发目录：`D:\yuewei-intelligence-dev`
- 分支：`feat/topic-verifier-v22-t2-acquisition`
- HEAD：`f8c0ce4461f63190a79de21933c4f9ea72823de1`（未变，未 commit）
- 本轮性质：限定范围安全补丁 + 离线测试，**不是 T3 执行，不构成 T3 启动授权**
- 生产目录 `D:\premier-league-bot`：**0 次访问**

---

## 1. 实施范围

### 1.1 本批实际修改的 6 个文件

| # | 文件 | 类型 | 归属 |
|---|---|---|---|
| 1 | `tools/topic_verifier/models.py` | 源码 | P0 |
| 2 | `tools/topic_verifier/manual_input.py` | 源码 | P1 |
| 3 | `tools/topic_verifier/cli.py` | 源码 | P2 |
| 4 | `tests/topic_verifier/test_models.py` | 测试 | P0 |
| 5 | `tests/topic_verifier/test_manual_input.py` | 测试 | P1 |
| 6 | `tests/topic_verifier/test_cli.py` | 测试 | P2 |

### 1.2 明确未修改的文件（哈希前后一致）

| 文件 | SHA256（前后相同） |
|---|---|
| `tools/topic_verifier/storage.py` | `cb728afabf8e32e3f8b4825dffd7e980819d0de0e5f303b5f838ff4e8993ab08` |
| `tools/topic_verifier/manual_paste.py` | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` |
| `tools/topic_verifier/output_store.py` | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` |
| `tests/topic_verifier/fixtures.py` | `91ae6828c672e14b9c879a08849cfda0ffe1665d2d3551361ee056f8194dabf9` |

`gate.py` / `report.py` **不存在**，本轮无修改可能。

### 1.3 明确未做的事（与指令一致）

- 未强制每 Claim 必有 Evidence；未启用 `require_claim_evidence` 默认门禁
- 未删除任何孤立 Claim、未删除任何 elements、未补造 Evidence 或 Link
- 未改变任何 Claim 文本、未改变 `Claim` 正常构造的默认值
- 未新增自动 Claim 拆分 / 等级计算 / 事实核验 / 多源融合 / 概率预测 / Telegram 门禁
- 未修改 `gate.py` / `report.py`（不存在）
- 未处理 R-10 其他事项，未启动 T3
- 未覆盖 BBC v1/v2/v3/v4 任一文件（v4 哈希前后一致）
- 未修改 R-10 / R-06 / R-08 / R-10.5 等门禁或风险文档
- **0 次 HTTP / 0 次外部模型 / 0 次 API / 0 次 Telegram**
- 未执行 `git add` / `commit` / `push` / 分支切换

---

## 2. 修改前基线

### 2.1 测试基线（本轮修改前实测）

```
python tests/topic_verifier/run_tv.py --quiet
用例 763 | 通过 761 | 失败 0 | 错误 0 | 跳过 2 | 耗时 85.88s
结果 OK
```

### 2.2 源文件基线

| 文件 | 字节数 | SHA256 |
|---|---|---|
| `models.py` | 70,078 | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` |
| `manual_input.py` | 39,328 | `4b89ffc805d361cbc00093809e1abf95df4fcd5fc9a0456b78f4eee580edefc3` |
| `cli.py` | 6,588 | `5735f7d27d4053a56324116b57b7ba189c0cf895327ae0220332c00d781c36b0` |
| `test_models.py` | 47,003 | `feb722522c58349ea479699aa781bde917188b8a74507359fecaa70e27b75def` |
| `test_manual_input.py` | 48,073 | `1b031c3c4547980907bda929b78af735858723acf2e5c89a6a19e6e97ca56813` |
| `test_cli.py` | 11,724 | `cc5259d79ea60f369d72f628827e3dccebf121d2712d4a3d4cbf45d7641fdfaf` |

### 2.3 修改前已确认的四个缺陷

1. **无孤立 Claim 识别**：`TopicGraph` 没有任何「Claim 是否有有效证据」的查询入口；`stats()` 也不输出该信号。
2. **V-8 黑名单键名与真实字段不匹配**：`FORBIDDEN_CONCLUSION_FIELDS` 写的是 `claim_level` / `element_level`，但 `Claim` 真实字段是 `level`（`models.py:1082`）与 `element_level_summary`（`:1084`）。因此 `{"level": "E0"}` 既不被 V-8 拦截、也不被 `_build_claim` 读取，安全性只靠「构造器恰好不读该键」这一隐式行为。
3. **CLI 无缺口信号**：`cli.py` 输出只有 `ok`（硬编码 `True`）与 `rejected_items`，下游无法区分「完整结果」与「部分拒绝 + 孤立 Claim」。
4. **`has_rejections` 是死代码**：生产代码 0 个调用方，不能作为兜底闸门。

---

## 3. P0 实施情况：`orphan_claim_ids` 与 `orphan_claim_count`

### 3.1 落地位置

- 属性：`TopicGraph.orphan_claim_ids`，`models.py:1585-1613`
- 计数：`TopicGraph.stats()["orphan_claim_count"]`，`models.py:1626-1628`

选择在 **图（`TopicGraph`）层**实现，理由：`ManualBundle` 与 `PasteBundle` 都持有 `graph`，图层实现可被两者自动共享，无需在两处重复；`PasteBundle.summary()` 已经调用 `bundle.graph.stats()`，因此 `orphan_claim_count` 自动出现在 paste 输出里。

### 3.2 实现代码

```python
# -- 孤立 Claim 识别（P0 安全加固）----------------------------------

@property
def orphan_claim_ids(self) -> list[str]:
    """没有任何**有效** ``ClaimEvidenceLink`` 关联的 Claim ID（升序）。"""
    linked = {
        link.claim_id
        for link in self.links.values()
        if link.claim_id in self.claims
        and link.ue_id in self.underlying_evidences
        and link.record_id in self.records
    }
    return sorted(cid for cid in self.claims if cid not in linked)

def stats(self) -> dict[str, int]:
    return {
        "record_count": len(self.records),
        ...
        "conflict_count": len(self.conflicts),
        # P0：无任何有效 Evidence Link 的 Claim 数量（只读派生值）。
        # 追加在末尾，不改变既有键的顺序与语义；旧调用方按 key 取值不受影响。
        "orphan_claim_count": len(self.orphan_claim_ids),
    }
```

### 3.3 需求对照

| 要求 | 落实方式 | 证据 |
|---|---|---|
| 只读属性 | `@property`，不写任何字段 | 代码；`test_read_only_and_idempotent` |
| 不删除孤立 Claim | 只做集合差，从不 `del` | 代码；同上测试断言实体集合前后相等 |
| 不删除 elements | 完全不触碰 `required_elements` | 同上测试比较 element 数量 |
| 不补造 Evidence 或 Link | 无任何 `add_*` 调用 | 代码 |
| 不改变 Claim 文本 | 只读 `claim_id` 键 | 代码 |
| 有效 Link 依据当前图真实关联 | 三重存在性检查（claim / ue / record 都在图里） | `test_dangling_link_does_not_count_as_valid` |
| 不读输入 JSON 声明数量 | 只遍历 `self.links` | 代码；同上测试（`link_count=1` 但仍判孤立） |
| 重复调用无副作用 | 纯函数式集合推导 | `test_read_only_and_idempotent` |
| `verification_status` 不参与 | 未引用该字段 | `test_unverified_link_still_counts_as_linked` |

### 3.4 三类必测场景

| 场景 | 测试 | 结果 |
|---|---|---|
| 正常（无孤立） | `test_normal_graph_has_no_orphan` | PASS |
| 孤立 | `test_claim_without_any_link_is_orphan` | PASS |
| 空图 | `test_empty_graph_has_no_orphan` | PASS |

补充场景：混合（`test_mixed_graph_reports_only_orphans`）、升序（`test_orphan_ids_are_sorted`）、幂等（`test_read_only_and_idempotent`）、`UNVERIFIED` 仍算关联（`test_unverified_link_still_counts_as_linked`）、悬空 link 不算有效（`test_dangling_link_does_not_count_as_valid`）。

### 3.5 BBC 负向样本预期值核对

指令预期：`claim_count=1, orphan_claim_count=1, ue_count=0, link_count=0`

实测（`D:\tmp\manual_bundle_patch_regression\regression_result.json`）：

```json
{
  "record_count": 1,
  "origin_count": 0,
  "underlying_evidence_count": 0,
  "claim_count": 1,
  "element_count": 3,
  "link_count": 0,
  "relation_count": 0,
  "proof_count": 0,
  "conflict_count": 0,
  "orphan_claim_count": 1
}
```

四项预期**全部吻合**。

---

## 4. P1 实施情况：V-8 黑名单与真实模型字段对齐

### 4.1 缺陷根因

| 层 | 修改前 | 问题 |
|---|---|---|
| 黑名单 | `{"claim_level", "element_level", "gate", "publishable_subset"}` | 前两个键名在 `models.py` 中**不存在** |
| `Claim` 真实字段 | `level` / `element_level_summary` | 与黑名单完全不重叠 |
| `_build_claim` | 只传 7 个参数，从不传等级字段 | 「恰好不读」而非「明确拒绝」 |

结论：修改前的安全性是**偶然的**——一旦有人给 `_build_claim` 增加 `level=item.get("level")`，V-8 不会拦截，等级就会被人工输入直接注入。

### 4.2 修改后的黑名单（14 项）

```python
FORBIDDEN_CONCLUSION_FIELDS: frozenset[str] = frozenset(
    {
        # -- 等级：由系统按证据强度计算，人工不得声明 -------------------
        "level", "level_basis", "level_reasons", "element_level_summary",
        # -- 核验计数：由系统遍历证据链计算 -----------------------------
        "independent_support_count_by_element", "counts",
        # -- 发布控制：决定「能不能发、发哪一部分」---------------------
        "publishable_subset", "publish_constraint", "blocking_elements",
        "output_class", "reduced_claim_text", "gate",
        # -- 历史别名：模型中不存在，保留拒绝以防用旧名绕过 ------------
        "claim_level", "element_level",
    }
)
```

### 4.3 字段映射表（`Claim` 全部 20 个字段 + 2 个历史别名 + 1 个非 Claim 字段）

| # | 字段 | 真实定义位置 | 语义 | 分类 | V-8 |
|---|---|---|---|---|---|
| 1 | `claim_id` | `models.py:1075` | 主张 ID | 人工业务 | 允许 |
| 2 | `claim_text` | `:1076` | 主张文本 | 人工业务 | 允许 |
| 3 | `claim_evidence_model` | `:1077` | 证据模型 | 人工业务 | 允许 |
| 4 | `required_elements` | `:1078` | 要素列表 | 人工业务 | 允许 |
| 5 | `derived_from_claim_id` | `:1079` | 派生来源 | 人工业务 | 允许 |
| 6 | `claim_kind` | `:1080` | 主张种类 | 人工业务 | 允许 |
| 7 | `output_class` | `:1081` | 输出分类，决定可发布性 | **发布控制** | **禁止** |
| 8 | `level` | `:1082` | 主张等级 | **系统计算** | **禁止** |
| 9 | `level_basis` | `:1083` | 等级依据 | **系统计算** | **禁止** |
| 10 | `element_level_summary` | `:1084` | 要素等级汇总 | **系统计算** | **禁止** |
| 11 | `independent_support_count_by_element` | `:1085` | 每要素独立支持数 | **系统计算** | **禁止** |
| 12 | `blocking_elements` | `:1086` | 阻断发布的要素 | **发布控制** | **禁止** |
| 13 | `publishable_subset` | `:1087` | 可发布子集 | **发布控制** | **禁止** |
| 14 | `reduced_claim_text` | `:1088` | 降级后的可发布文本 | **发布控制** | **禁止** |
| 15 | `publish_constraint` | `:1089` | 发布约束 | **发布控制** | **禁止** |
| 16 | `conflicts` | `:1090` | 冲突记录 | 人工业务（`_build_conflict` 读取） | 允许 |
| 17 | `counts` | `:1091` | 计数汇总 | **系统计算** | **禁止** |
| 18 | `level_reasons` | `:1092` | 等级理由 | **系统计算** | **禁止** |
| 19 | `created_at` | `:1093` | 创建时间 | 人工业务 | 允许 |
| 20 | `superseded_by` | `:1094` | 版本替代 | 版本管理（跨 5 类合法） | 允许 |
| 21 | `claim_level` | 不存在 | 旧键名（`level` 的别名） | 防绕过 | **禁止** |
| 22 | `element_level` | 不存在 | 旧键名（`element_level_summary` 的别名） | 防绕过 | **禁止** |
| 23 | `gate` | 非 `Claim` 字段 | 发布闸门结论 | **发布控制** | **禁止** |

### 4.4 为什么排除 `conflicts` 与 `superseded_by`

- **`conflicts` 必须排除**：`manual_input.py` 的 `_build_conflict` 通过 `.get("conflicts")` 读取它，是**合法业务输入**。若加入黑名单，任何带冲突记录的人工输入都会被整份拒绝——这是误伤。
- **`superseded_by` 必须排除**：该字段在 `ReportingOrigin` / `UnderlyingEvidence` / `IndependenceProof` / `Relation` / `Claim` **5 个类**中都存在，属版本生命周期管理，不属于「系统计算 / 核验 / 发布控制」三类，且 `scan_forbidden_fields` 是**全 JSON 递归**扫描，加入后会跨模型误伤。

### 4.5 拒绝行为

`load_manual_bundle`（`manual_input.py:274-281`）在解析任何业务数据**之前**先扫描；命中即抛 `ManualInputError`，**整份文件被拒绝**，不会静默忽略，也不会部分接受：

```
人工输入不得包含结论字段（V-8），出现位置：
  $.claims[0].level
人工只能提供材料，等级与闸门由程序计算。
```

### 4.6 特别验证：`"level": "E0"` 必须触发明确拒绝

测试 `test_claim_level_field_rejected_explicitly`（`test_manual_input.py`）：

```python
payload["claims"][0]["level"] = "E0"
with self.assertRaises(ManualInputError) as ctx:
    load_manual_bundle(payload)
message = str(ctx.exception)
self.assertIn("level", message)
self.assertIn("V-8", message)
self.assertIn("$.claims[0].level", message)
```

结果：**PASS**。修改前该输入会被静默接受（`level` 被丢弃），修改后明确拒绝。

### 4.7 每个被禁字段的独立负向测试

- `test_each_forbidden_field_rejects_whole_file`（原有，遍历集合，自动适配新增 10 项）
- `test_each_forbidden_field_rejected_individually`（新增，逐字段断言命中路径精确为 `$.claims[0].{field}`）
- `test_forbidden_set_covers_real_model_fields`（新增，用 `dataclasses.fields(Claim)` 交叉验证：11 个系统字段**必须**在黑名单，9 个业务字段**必须不在**）

结果：14 个字段 × 2 条测试 = **28 条断言全部 PASS**。

### 4.8 v4 正常输入仍能加载

见 §9，`rejected=0 / warnings=0`，未因黑名单扩表产生误伤。

---

## 5. `orphan_claim_ids` 定义与计算逻辑

### 5.1 定义

**孤立 Claim** = 当前图中存在、但**没有任何有效 `ClaimEvidenceLink`** 的 `Claim`。

**有效** 的判定条件（三者必须同时成立，且都在**当前图**内可解析）：

1. `link.claim_id ∈ self.claims`
2. `link.ue_id ∈ self.underlying_evidences`
3. `link.record_id ∈ self.records`

### 5.2 关键设计取舍

| 取舍 | 决定 | 理由 |
|---|---|---|
| 是否看 `verification_status` | **不看** | 孤立与否是**结构**问题，不是核验状态问题。全部 `UNVERIFIED` 的 link 仍算「存在关联」，否则会把「未核验」误报成「无证据」 |
| 是否读输入 JSON 声明的 link 数 | **不读** | 输入声明可被伪造；只信图内真实关联 |
| 悬空 link（ue 不存在）算不算 | **不算** | 无法回溯到原文的关联不构成证据链 |
| 是否删除孤立 Claim | **不删** | 删除会丢失「人工声明了但没证据」这一信号，且违反本轮边界 |
| 是否提供「已核验」含义 | **不提供** | 该属性不得被用来把孤立 Claim 标记成已核验事实 |

### 5.3 复杂度

`O(|links| + |claims| log |claims|)`。`stats()` 调用它一次，因此 `stats()` 从 `O(1)` 变为 `O(|links| + |claims| log |claims|)`。当前规模（单图 ≤ 数百实体）可忽略；BBC v4 实测 `stats()` 耗时未产生可观测开销。

---

## 6. `stats()` 兼容性检查

### 6.1 结论：新增键安全，无全等比较

全仓检索 `stats()` 的 4 处断言点，**全部为逐键取值，不存在 `assertEqual(stats, {...})` 形式的全等比较**：

| 位置 | 断言形式 | 新键影响 |
|---|---|---|
| `test_models.py::test_graph_stats` | `stats["record_count"]` 等逐键 | 无；已补 2 条新键断言 |
| `test_models.py`（空图用例） | `stats()["record_count"] == 0` | 无 |
| `test_manual_paste.py::test_end_to_end_graph` | 逐键 | 无 |
| `test_manual_input.py`（基准图计数） | 逐键 | 无 |

### 6.2 键序与语义

- `orphan_claim_count` **追加在字典末尾**，既有 9 个键的**顺序与含义完全不变**。
- 旧调用方按 key 取值，不受影响；`json.dumps` 输出的键序仅在末尾多一项。
- 未修改任何既有键的返回值。

### 6.3 全等测试的处理

指令要求「若存在 `stats()` 全等测试，更新以明确新字段契约但不得删除原测试」。**实际不存在全等测试**，因此：
- **未删除**任何原有测试；
- 在 `test_graph_stats` 中**追加**两条断言明确新契约（`orphan_claim_count == 0` 且 `orphan_claim_ids == []`），原有 5 条断言原样保留。

---

## 7. CLI 新字段语义

### 7.1 输出字段

`cli.py:_result_payload` 新增 4 个字段：

| 字段 | 类型 | 计算方式 |
|---|---|---|
| `partial` | bool | `bool(rejected_items) or bool(orphan_claim_ids)` |
| `orphan_claim_ids` | list[str] | `bundle.graph.orphan_claim_ids` |
| `orphan_claim_count` | int | `len(orphan_claim_ids)`，与 `stats["orphan_claim_count"]` 自洽 |
| `rejected_count` | int | `len(rejected_items)` |

### 7.2 `ok` 与 `partial` 的语义分离（保留 `ok`）

代码注释与模块 docstring 已明确写死：

```python
"""``ok`` 与 ``partial`` 是两个**不同**的维度，不得互相替代：

* ``ok`` = **流程是否成功完成**。只要 ``run()`` 没有抛异常就为 ``true``，
  即使有条目被拒绝（V-10 条目级拒绝）也仍是 ``true``。
* ``partial`` = **结果是否含被拒绝条目或孤立 Claim**。任一成立即为 ``true``。

``partial=true`` **不代表可以发布**，只表示这份输出不完整、下游必须显式处理
缺口。
"""
```

`ok` 仍硬编码为 `True`（`cli.py:102`），**未改成 `ok:false`**。

### 7.3 退出码保留

| 情形 | 退出码 | 是否变化 |
|---|---|---|
| 正常完整 | `EXIT_OK = 0` | 不变 |
| 部分拒绝 / 孤立 Claim（`partial=true`） | `EXIT_OK = 0` | **不变**（保留既有语义） |
| 整份拒绝（V-8 / schema / 模型异常） | `EXIT_VALIDATION = 2` | 不变 |
| 用法错误 | `EXIT_USAGE = 3` | 不变 |

`partial` **不参与**退出码决策——这是刻意的：条目级拒绝属于「成功完成但结果不完整」，与「流程失败」必须分开。

### 7.4 非 JSON 模式

`title` / `url` / `text` / `csv` 模式没有图，`orphan_claim_ids` 恒为 `[]`、`rejected_count` 恒为 `0`、`partial` 恒为 `False`。字段仍然存在，保证下游可以统一按 schema 解析，不必做模式分支。

---

## 8. 新增测试及结果

### 8.1 新增用例：18 个（763 → 781，净增 18，无删除）

**`test_models.py` +8**（`TestOrphanClaimDetection`）：

| 用例 | 验证点 |
|---|---|
| `test_normal_graph_has_no_orphan` | 正常图无孤立 |
| `test_empty_graph_has_no_orphan` | 空图不抛异常，返回空 |
| `test_claim_without_any_link_is_orphan` | 无 link 的 Claim 被识别 |
| `test_mixed_graph_reports_only_orphans` | 只报无 link 的那个 |
| `test_orphan_ids_are_sorted` | 多孤立时升序 |
| `test_read_only_and_idempotent` | 三次调用结果一致，实体集合不变 |
| `test_unverified_link_still_counts_as_linked` | `UNVERIFIED` 仍算关联 |
| `test_dangling_link_does_not_count_as_valid` | `link_count=1` 但 ue 缺失 → 仍判孤立 |

**`test_manual_input.py` +4**：

| 用例 | 验证点 |
|---|---|
| `test_element_level_summary_now_rejected` | P1 新契约：真实字段被拦截 |
| `test_claim_level_field_rejected_explicitly` | `"level":"E0"` 明确拒绝 |
| `test_each_forbidden_field_rejected_individually` | 14 字段逐一断言命中路径 |
| `test_forbidden_set_covers_real_model_fields` | 与 `dataclasses.fields(Claim)` 交叉校验 |

改写 1 个：`test_similar_but_legal_field_not_flagged`。原断言 `{"element_level_summary": {}} → []` 已被 P1 直接推翻，改为验证 8 个真正合法字段（含 `conflicts` / `superseded_by`）不被误报。**测试意图保留**（防误伤），断言对象更新（符合指令「更新以明确新字段契约，不得删除原测试」）。

**`test_cli.py` +6**（`TestPartialFlag`）：

| 用例 | 场景 |
|---|---|
| `test_full_normal_payload_is_not_partial` | ① 完整正常 |
| `test_rejected_items_set_partial` | ② 有 rejected |
| `test_orphan_claim_without_rejections_sets_partial` | ③ 无 rejected 但孤立 Claim |
| `test_rejected_and_orphan_together` | ④ 两者兼有 |
| `test_non_graph_mode_is_not_partial` | 非图模式 `partial=false` |
| `test_whole_file_rejection_keeps_exit_code_2` | 整份拒绝仍为退出码 2、不写成功载荷 |

### 8.2 测试结果

| 范围 | 用例 | 通过 | 失败 | 错误 | 跳过 |
|---|---|---|---|---|---|
| `test_models.py` | 134 | 134 | 0 | 0 | 0 |
| `test_manual_input.py` | 108 | 108 | 0 | 0 | 0 |
| `test_cli.py` | 32 | 32 | 0 | 0 | 0 |
| **全量 `run_tv.py`** | **781** | **779** | **0** | **0** | **2** |

全量耗时 83.19s，结果 `OK (skipped=2)`。基线 763 → 现在 781，**无失败、无错误、无新增跳过**。

---

## 9. v4 正向回归（BBC 技术基准样本）

### 9.1 样本身份

| 项 | 值 |
|---|---|
| 路径 | `tools/topic_verifier/output/manual_first_sample/bbc_var_20261109_manual_v4.json` |
| 字节数 | 2,783 |
| SHA256 | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` |
| 加载前后是否一致 | **一致**（未被修改） |

### 9.2 运行时结果（一次加载）

| 项 | 实测值 |
|---|---|
| 成功返回 `ManualBundle` | 是 |
| `rejected_count` | **0** |
| `warnings` | `[]` |
| `stats` | record 1 / origin 0 / ue 1 / claim 1 / element 3 / link 3 / relation 0 / proof 0 / conflict 0 / **orphan 0** |
| `orphan_claim_ids` | `[]` |
| `Record.published` | `2026-11-09T00:00:00+08:00`（日期精度归一化，与 v4 报告一致） |
| `graph.validate()` | 通过 |
| 耗时 | 0.046741 s |

### 9.3 四项回归判据

| 判据 | 结果 |
|---|---|
| 正常加载 | PASS |
| 无意外 rejected（P1 黑名单扩表未误伤） | PASS（0 条） |
| Evidence / Link 校验不退化 | PASS（ue=1、link=3，与修改前一致） |
| `orphan_claim_count` 按实际关联计算 | PASS（3 条 link 全部有效 → 0） |

---

## 10. 负向回归（BBC v4 错误 Evidence Span）

### 10.1 样本身份

| 项 | 值 |
|---|---|
| 路径 | `D:\tmp\bbc_v4_negative_span\bbc_var_20261109_manual_v4_negative_span.json` |
| 字节数 | 2,773 |
| SHA256 | `9e4c91f4c20b1c790f159a815902d30fbd07da8661d3bf3685d29be8a1dd314d` |
| 与 v4 的差异 | 仅 `$.evidences[0].span`（59 字符真子串 → 49 字符非子串） |
| 加载前后是否一致 | **一致**（未被修改） |

### 10.2 运行时结果（一次加载）

| 项 | 实测值 |
|---|---|
| 是否抛异常 | **否**（V-10 条目级拒绝） |
| `has_rejections` | `True` |
| `rejected_count` | **4** |
| `rejected_items` 明细 | 1 条 `evidence`（V-1）+ 3 条 `link`（V-4） |
| `warnings` | `[]` |
| `stats` | record 1 / **ue 0** / claim 1 / element 3 / **link 0** / **orphan 1** |
| `orphan_claim_ids` | `["CL-BBC-001"]` |
| 耗时 | 0.000779 s |

拒绝明细：

```
evidence  UE-BBC-001  $.evidences[0]  span 不是对应原文的严格子串，拒绝该证据（V-1）
link      None        $.links[0]      link 引用了不存在的 ue：'UE-BBC-001'（V-4）
link      None        $.links[1]      link 引用了不存在的 ue：'UE-BBC-001'（V-4）
link      None        $.links[2]      link 引用了不存在的 ue：'UE-BBC-001'（V-4）
```

### 10.3 回归判据

| 判据 | 结果 |
|---|---|
| V-1 拒绝错误证据 | PASS（1 条） |
| V-4 拒绝相关 link | PASS（3 条） |
| Claim 保留（不被删除） | PASS（`claim_count=1`） |
| `orphan_claim_count=1` | PASS |
| CLI 标 `partial=true` | PASS |

### 10.4 CLI 对照

| 输入 | 退出码 | `ok` | `partial` | `rejected_count` | `orphan_claim_count` | `stats.link_count` |
|---|---|---|---|---|---|---|
| v4 正向 | **0** | **true** | **false** | 0 | 0 | 3 |
| 负向 span | **0** | **true** | **true** | 4 | 1 | 0 |

两行的 `ok` 与退出码**完全相同**（保留既有语义），差异**只**体现在 `partial` 与缺口字段上。这正是 P2 要达到的效果。

---

## 11. 修改文件及 SHA256

### 11.1 源码（3 个）

| 文件 | 修改前 B / SHA256 | 修改后 B / SHA256 | 变更 |
|---|---|---|---|
| `tools/topic_verifier/models.py` | 70,078 / `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` | 71,941 / `2cbe7ce112bc8214611c733417e47d264c48035aa08087e2c7254fa397c53c40` | +33 / -0 |
| `tools/topic_verifier/manual_input.py` | 39,328 / `4b89ffc805d361cbc00093809e1abf95df4fcd5fc9a0456b78f4eee580edefc3` | 41,444 / `dbc821137574ac2efa988edc603e533e71085e4a7ae180c818fafa672cf6e174` | +33 / -1 |
| `tools/topic_verifier/cli.py` | 6,588 / `5735f7d27d4053a56324116b57b7ba189c0cf895327ae0220332c00d781c36b0` | 8,182 / `28b54868aa973bd85ca097238536ccdfe6caf049ba3e2ccc9c32065f7db334c7` | +32 / -3 |

### 11.2 测试（3 个）

| 文件 | 修改前 B / SHA256 | 修改后 B / SHA256 | 变更 |
|---|---|---|---|
| `tests/topic_verifier/test_models.py` | 47,003 / `feb722522c58349ea479699aa781bde917188b8a74507359fecaa70e27b75def` | 53,659 / `15c34eba5378aebbdf1e8c7d5787c337d66ba07aa32a4b0d6a1031f01a46d850` | +150 / -0 |
| `tests/topic_verifier/test_manual_input.py` | 48,073 / `1b031c3c4547980907bda929b78af735858723acf2e5c89a6a19e6e97ca56813` | 52,713 / `2ad9deac485595d0017d7b62058555924fdb7d5174bb03fcbfea985ddb4c0eab` | +103 / -2 |
| `tests/topic_verifier/test_cli.py` | 11,724 / `cc5259d79ea60f369d72f628827e3dccebf121d2712d4a3d4cbf45d7641fdfaf` | 17,654 / `420a3576d16c84486903ea4966f46e18a5471d97f161477fa7cfdd6c1b82a807` | +124 / -0 |

### 11.3 未修改（复核用）

| 文件 | SHA256 |
|---|---|
| `tools/topic_verifier/storage.py` | `cb728afabf8e32e3f8b4825dffd7e980819d0de0e5f303b5f838ff4e8993ab08` |
| `tools/topic_verifier/manual_paste.py` | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` |
| `tools/topic_verifier/output_store.py` | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` |
| `tests/topic_verifier/fixtures.py` | `91ae6828c672e14b9c879a08849cfda0ffe1665d2d3551361ee056f8194dabf9` |
| BBC v4 样本 | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` |
| BBC 负向副本 | `9e4c91f4c20b1c790f159a815902d30fbd07da8661d3bf3685d29be8a1dd314d` |

---

## 12. Git diff 摘要

```
 tools/topic_verifier/cli.py          |  32 +++++---      (32 插入, 3 删除)
 tools/topic_verifier/manual_input.py |  33 +++++-         (33 插入, 1 删除)
 tools/topic_verifier/models.py       |  33 +++++          (33 插入, 0 删除)
 tests/topic_verifier/test_cli.py     | 124 +++++++++++++++ (124 插入, 0 删除)
 tests/topic_verifier/test_manual_input.py | 103 ++++++++-  (103 插入, 2 删除)
 tests/topic_verifier/test_models.py  | 150 +++++++++++++++ (150 插入, 0 删除)
 6 files changed, 475 insertions(+), 6 deletions(-)
```

Git 状态（本轮相关项）：

```
 M tests/topic_verifier/test_cli.py
 M tests/topic_verifier/test_manual_input.py
 M tests/topic_verifier/test_models.py
 M tools/topic_verifier/cli.py
 M tools/topic_verifier/manual_input.py
 M tools/topic_verifier/models.py
```

- 分支未变：`feat/topic-verifier-v22-t2-acquisition`
- HEAD 未变：`f8c0ce4461f63190a79de21933c4f9ea72823de1`
- **未执行 `git add` / `commit` / `push`**
- `git diff` 提示 `LF will be replaced by CRLF`，属仓库既有 `core.autocrlf` 行为，**本轮未修改行尾**（哈希对照证明仅目标行变化）

---

## 13. 网络 / 模型 / Telegram 调用情况

| 项 | 实际 |
|---|---|
| HTTP / HTTPS 请求 | **0 次** |
| socket 连接尝试 | **0 次**（守卫拦截计数 `network_attempts = []`） |
| 外部模型调用（DeepSeek / 其他） | **0 次** |
| 外部 API 调用 | **0 次** |
| Telegram 推送 | **0 次** |
| 生产目录访问 | **0 次** |
| 写入 SQLite | **0 次**（CLI 未传 `--db`） |
| 重型网络/模型模块加载 | **0 个**（`requests`/`urllib3`/`httpx`/`aiohttp`/`openai`/`telegram`/`bs4`/`lxml` 均未出现在 `sys.modules`） |

环境快照：

```json
{
  "DEEPSEEK_API_KEY_set": false,
  "TV_INCLUDE_NETWORK": null,
  "python": "3.13.14"
}
```

回归脚本在 `main()` 之前即安装 socket 守卫（`socket.socket.connect` / `create_connection` / `connect_ex` 全部替换为抛错版本并计数），因此「0 次」是可核验的运行时事实，不是静态声明。

回归证据：`D:\tmp\manual_bundle_patch_regression\regression.py`、`regression_result.json`（27 项检查 **27 PASS**）、`regression_stderr.txt`（空）。

---

## 14. 未完成事项及遗留风险

### 14.1 本轮刻意未做（按指令）

| 项 | 状态 | 说明 |
|---|---|---|
| 强制每 Claim 必有 Evidence | 未做 | 会改变 V-10 语义 |
| `require_claim_evidence` 默认门禁 | 未做 | 同上 |
| 删除孤立 Claim | 未做 | 会丢失信号 |
| 自动 Claim 拆分 | 未做 | `claim_extractor.py` 不存在 |
| 等级计算 / 事实核验 / 多源融合 / 概率预测 | 未做 | 对应模块全部不存在 |
| `gate.py` / `report.py` 修改 | 不适用 | 文件不存在 |
| T3 执行 / R-10 关闭 | 未做 | 不构成启动授权 |

### 14.2 遗留风险（按严重程度）

**RISK-1（MEDIUM）— `partial` 仍是「被动信号」，不是闸门**

`partial=true` 只写进 CLI 输出，**没有任何代码据此阻断下游**。`Store.append_graph`（`storage.py:543-631`）仍然只收 `graph`，不读 `partial`、不读 `rejected_items`、不读 `orphan_claim_ids`。若下游只做 `append_graph(bundle.graph)`，孤立 Claim 会照常入库。

缓解：本轮新增的 `orphan_claim_ids` 让「检测」成为可能，但「阻断」属于 T5/T6 的发布闸门职责，不在本轮范围。**不得把本轮补丁解读为「部分拒绝已被拦截」。**

**RISK-2（MEDIUM）— `has_rejections` 仍是死代码**

本轮未给 `has_rejections` 增加调用方。它的语义现在与 `partial` 部分重叠但不完全等价（`has_rejections` 只看 rejected，不看孤立 Claim）。若未来有人误以为 `has_rejections=false` 就代表「结果完整」，会在「无拒绝但全孤立」的场景下判断错误。

建议（未实施）：T3 之后统一为单一缺口信号，或让 `has_rejections` 明确标注「仅表示条目级拒绝，不含孤立 Claim」。

**RISK-3（LOW）— `stats()` 复杂度上升**

`stats()` 现在每次调用都重算 `orphan_claim_ids`（`O(|links| + |claims| log |claims|)`）。当前规模无影响；若未来单图上万实体且高频轮询 `stats()`，应改为缓存或增量维护。

**RISK-4（LOW）— 黑名单仍是「键名匹配」，不理解上下文**

`scan_forbidden_fields` 是**全 JSON 递归键名扫描**，不区分位置。这意味着：
- 任何人在 `sources[]` / `relations[]` 里写一个叫 `level` 的**自定义元数据**字段，也会被整份拒绝。
- 当前 schema 中不存在这种合法用法（已逐一核对 `manual_input.py` / `manual_paste.py` 的 `.get()` 键集合），所以是安全的；但这是一个**未来扩展时的约束**，不是永久保证。

**RISK-5（LOW）— 孤立判定不覆盖 `derived_from_claim_id` 断链**

`orphan_claim_ids` 只看 Evidence Link，不看派生关系。一个 `derived_from_claim_id` 指向不存在 Claim 的 Claim，不会因此被判孤立（`Claim.__post_init__` 只用 `validate_id` 校验格式，不校验存在性）。Q6 双单元结构落地时需要单独处理。

**RISK-6（LOW）— 负向验证覆盖仍有限**

本轮负向回归复用上一轮的单一伪造方式（1 条 evidence span 非子串）。以下仍未测：近似伪造（改一两个字符）、偏移错配、link 层 span 伪造、空/纯空白 span、多 record 场景、自动抽取路径。**不得声称「伪造 span 已被全面拒绝」。**

### 14.3 对 T3 的影响

本轮补丁**不改变 T3 启动资格**：
- 未新增 `claim_extractor.py`，T3 验收②③④⑤ 仍为 NOT IMPLEMENTED
- 未关闭 R-10，未满足 R-10.8 三条件
- 未执行首条真实 claim 的完整验证
- `partial` 不是发布闸门，不构成「已核验」证据

本轮的价值是：把上一轮审查发现的 **HIGH 级「静默忽略」缺陷降级为「显式拒绝」**，并让「部分拒绝 + 孤立 Claim」从**不可见**变为**可检测**。

---

## 15. 最终结论

### **PARTIAL PASS**

**判定依据：**

| 项 | 结论 |
|---|---|
| P0 `orphan_claim_ids` + `orphan_claim_count` | **PASS** — 图层只读属性，9 条测试覆盖正常/孤立/空图/混合/升序/幂等/UNVERIFIED/悬空 link |
| P1 V-8 字段对齐 | **PASS** — 14 字段黑名单，与 `Claim` 真实字段交叉校验；`"level":"E0"` 明确拒绝；`conflicts`/`superseded_by` 正确排除 |
| P2 CLI 4 字段 + `partial` | **PASS** — `ok` 语义与退出码全部保留；6 条 CLI 测试覆盖 4 类场景 + 非图模式 + 整份拒绝 |
| 全量测试 | **PASS** — 781 用例 / 779 通过 / 0 失败 / 0 错误 / 2 跳过 |
| v4 正向回归 | **PASS** — 0 rejected、0 warnings、ue=1/link=3 未退化、orphan=0 |
| 负向 span 回归 | **PASS** — 4 条拒绝（1 V-1 + 3 V-4）、Claim 保留、orphan=1、CLI `partial=true` |
| 边界遵守 | **PASS** — 0 网络 / 0 模型 / 0 Telegram / 0 生产目录 / 0 Git 写操作 |

**为什么不是 PASS（完整通过）：**

本轮**只**解决了「检测与显式拒绝」，没有解决「阻断」。`partial=true` 与 `orphan_claim_ids` 目前是**只读信号**，没有任何代码据此改变控制流；`Store.append_graph` 仍然会接受含孤立 Claim 的图。按上一轮审查的分级逻辑，缺陷从「静默忽略（HIGH）」降为「可检测但未阻断（MEDIUM）」，**尚未达到 CLOSED**。真正关闭需要 T5/T6 的发布闸门实现，不属于本轮授权范围。

**为什么不是 FAIL：**

P0/P1/P2 三项的实施要求逐条满足，全部测试通过，无失败、无跳过增加、无边界突破，v4 正向与负向回归均符合预期。

### 明确声明

- 本轮**不是** T3 执行，**不构成** T3 启动授权
- 本轮**未关闭** R-10，**未关闭** R-06 / R-08
- 本轮**未**将任何文件标记为 SUPERSEDED
- 本轮**未**执行 `git add` / `commit` / `push`
- `orphan_claim_count` **不代表**任何「已核验」含义，**不得**被用来把孤立 Claim 当成已核验事实
- `partial=true` **不代表**可发布
- 一次负向样本通过**不能**推广为「所有伪造 span 都会被拒绝」

---

## 附录 A：本轮产物清单

| 文件 | 位置 | 说明 |
|---|---|---|
| 本报告 | `tools/topic_verifier/output/MANUAL_BUNDLE_PARTIAL_REJECTION_SAFETY_PATCH_REPORT.md` | 交付物（`.gitignore` 已忽略该目录） |
| 回归脚本 | `D:\tmp\manual_bundle_patch_regression\regression.py` | 仓库外，含 socket 守卫 |
| 回归结果 | `D:\tmp\manual_bundle_patch_regression\regression_result.json` | 27 项检查全部 PASS |
| 回归 stderr | `D:\tmp\manual_bundle_patch_regression\regression_stderr.txt` | 空文件 |

## 附录 B：关键代码位置索引

| 内容 | 位置 |
|---|---|
| `orphan_claim_ids` 属性 | `tools/topic_verifier/models.py:1585-1613` |
| `stats()["orphan_claim_count"]` | `tools/topic_verifier/models.py:1626-1628` |
| `FORBIDDEN_CONCLUSION_FIELDS` | `tools/topic_verifier/manual_input.py:75-109` |
| V-8 拒绝点 | `tools/topic_verifier/manual_input.py:274-281` |
| `_result_payload` 新字段 | `tools/topic_verifier/cli.py:79-120` |
| `partial` 计算 | `tools/topic_verifier/cli.py:100` |
| JSON 模式传 orphan | `tools/topic_verifier/cli.py:147` |
| 模块 docstring 语义说明 | `tools/topic_verifier/cli.py:17-29` |
