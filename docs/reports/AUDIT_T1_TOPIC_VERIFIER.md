# topic_verifier T1 独立代码审查报告

**审查对象**：`feat/topic-verifier-v22-t1` 分支 T1 阶段交付物（13 个新增文件，1942 行源码 + 1646 行测试）
**审查性质**：独立、只读。未修改任何 Python 源码、未新增测试文件、未 commit、未 push、未进入 T2。
**审查日期**：2026-11-09
**设计基准**：`docs/reports/DESIGN_V2_1_2_2_TOPIC_VERIFIER.md`（冻结设计，唯一有效）
**计划基准**：`docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md`
**授权基准**：T1 正式开发启动授权指令

---

## 0. 审查方法与证据来源

本次审查不采信任何自述性结论，全部结论均由**实际执行**产生。所用手段：

| 手段 | 用途 |
|---|---|
| 临时目录内构造对象 / 篡改 payload | 验证深层不可变性、V-1/V-8 绕过 |
| 直接 SQL 查询 `sqlite_master` | 枚举表、触发器、FOREIGN KEY 定义 |
| 直接 SQL UPDATE/DELETE/INSERT | 验证触发器真实拦截能力与悬空外键 |
| monkeypatch `_insert_entity` 注入故障 | 验证事务整体回滚 |
| `builtins.open` 钩子 + `socket` 封禁 | 验证无网络、无 state.json 触碰 |
| AST 静态分析 | 统计行数构成、断言数量、模块依赖环 |
| `git status --porcelain` / `sha256sum` | 未跟踪文件完整性 |

环境：Windows 10 / Python 3.13.14 / 无第三方新增依赖。

---

## 1. T1 总体质量结论

**总体评价：工程质量良好，但有 3 项必须在进入 T2 前修复的缺陷，其中 1 项是设计偏离，2 项是可被利用的校验缺口。**

### 1.1 做得好的部分（经实测确认）

| 项目 | 结论 | 证据 |
|---|---|---|
| 测试执行 | 138/138 通过，6.30s | `python tests/topic_verifier/run_tv.py` |
| 既有测试未受影响 | `tests/run_all.py` 零改动，MODULES=37，仍收集 1124 用例 | AST 解析 + `loadTestsFromName` 实测 |
| 模块依赖 | **无环** | `models → (无)`；`input_handler → models`；`manual_input → input_handler, models`；`storage → models`；`cli → 全部` |
| frozen 字段赋值 | 全部 `FrozenInstanceError` | 逐类实测 7 类 |
| tuple 字段 | `.append()` 全部 `AttributeError` | `element_ids` / `materials` / `proof_ids` |
| `to_dict()` 隔离 | 修改返回 dict 不影响原对象 | `Record` / `Claim` 实测 |
| V-8 递归 | 5 个嵌套位置全部拦截 | `relations[].evidence.gate` / `claims[].elements[].element_level` / `proofs[].review.claim_level` / `sources[].gate` / `claims[].publishable_subset` |
| V-2 offset 校验 | 生效 | 错误 offset → 拒绝 |
| V-4 引用校验 | 生效 | `relation.from=u404` → 拒绝；`link.ue_id` 不存在 → 拒绝 |
| Q3 空数组语义 | 完全正确 | `scope=CLAIM`、`resolved_element_ids=()`、`affects_element("e1"/"e2")` 均为 `False` |
| Q4 `NOT_VERIFIABLE` | 完全正确 | `min_level([])` / `min_level(["NOT_VERIFIABLE"])` → `NOT_VERIFIABLE`；不参与排序 |
| 事务回滚 | 整体回滚，无残留 | 注入第 9 次写入故障，8 张表计数全部归零 |
| 干净库回读 | `to_dict()` 与原图完全一致 | `load_graph().to_dict() == graph.to_dict()` → `True` |
| 范围边界 | **完全干净** | 封禁 `socket` 后六模式全部 exit=0；仅打开输入文件；无 `state.json`；`requests`/`urllib3`/`http.client`/`ssl`/`ai_provider`/`bot` 均未加载 |
| 生产文件 | 零改动 | `git diff --stat HEAD` 为空；`bot.py`/`evidence.py`/`ai_provider.py`/`requirements.txt`/`tests/run_all.py` mtime 均早于 T1 开发 |
| 意外产物 | 无 | T1 目录下无非 `.py` 文件，无 `__pycache__`，无 `.sqlite3`/`.db`/`.log` |

### 1.2 问题分级汇总

| 编号 | 问题 | 级别 | 影响 |
|---|---|---|---|
| **F-1** | V-6 语义偏离冻结设计，且产生悬空 `proof_ids` | **P1 必须修复** | 有效证据被整体丢弃 |
| **F-2** | V-1 可被「省略 span 字段」绕过，且可同时自证 `HUMAN_VERIFIED` | **P1 必须修复** | 无原文锚定却标记已核验 |
| **F-3** | 3 张边表无任何触发器，且回读不读边表 | **P1 必须修复** | 多对多关系可被静默破坏且不可发现 |
| **F-4** | 无 FOREIGN KEY 定义，`PRAGMA foreign_keys=ON` 空转 | P2 建议修复 | 悬空边可写入 |
| **F-5** | 3 处 `Mapping` / `tuple[dict]` 字段可原地变异 | P2 建议修复 | 可把 `computed_claim_level()` 从 E2 抬到 E4 |
| **F-6** | `superseded_by` 可被直接 SQL 覆盖；`records.superseded_by` 永远 NULL | P2 建议修复 | 版本链可被篡改 |
| **F-7** | V-8 大小写 / 别名变体不拦截（7 种） | P2 建议修复 | 契约失效（不能注入结论） |
| **F-8** | 实施计划与冻结设计 / T1 授权存在文字冲突 | P2 文档修复 | 后续开发依据不一致 |
| D-1 ~ D-6 | 见 §10 | P3 可延后 T2 | — |

---

## 2. L-5 设计一致性审查：V-6 是否偏离冻结设计

### 2.1 V-6 原始设计具体要求

冻结设计 `DESIGN_V2_1_2_2_TOPIC_VERIFIER.md` **三处**一致规定「回退」，不是「拒绝」：

**§0.3 字段表（第 81 行）**
```
| `review` | 审核记录。`status == HUMAN_VERIFIED` 时必填 | 缺字段 → `status` 自动回退 `UNVERIFIED` |
```

**§0.3 补充说明（第 84 行）**
```
`review` 是条件必填：`status ∈ {UNVERIFIED, MODEL_CANDIDATE, DOCUMENTED}` 时可为 `null`；
HUMAN_VERIFIED 时六字段缺一即回退。
```

**§7.3 验收表第 5 条（第 761 行）**
```
| 5 | `relations[]` 六项齐全，`HUMAN_VERIFIED` 时 `review` 必填 | 缺字段回退测试 |
```

**§9 对照表第 2 条（第 819 行）**
```
| 2 | `HUMAN_VERIFIED` 关系 | 无审核记录 | `review` 六字段必填，缺一即回退 | §0.3 |
```

结论：设计要求的是**「保留对象 + 降级为 `UNVERIFIED`」**，明确不是拒绝、不是丢弃。

### 2.2 当前代码实际实现

**模型层 `models.py:717-721`（`IndependenceProof.__post_init__`）**
```python
if self.status == ProofStatus.HUMAN_VERIFIED.value:
    if self.review is None:
        raise ModelValidationError(
            f"status=HUMAN_VERIFIED 必须提供 review 六字段（proof_id={self.proof_id}）"
        )
    self.review.validate(f"proof[{self.proof_id}].review")
```

**模型层 `models.py:799-803`（`Relation.__post_init__`）**
```python
if self.status == ProofStatus.HUMAN_VERIFIED.value:
    if self.review is None:
        raise ModelValidationError(
            f"status=HUMAN_VERIFIED 必须提供 review（relation_id={self.relation_id}）"
        )
    self.review.validate(f"relation[{self.relation_id}].review")
```

**模型层 `models.py:445-448`（`ReviewRecord.validate`）**
```python
def validate(self, field_name: str = "review") -> None:
    missing = self.missing_fields()
    if missing:
        raise ModelValidationError(f"{field_name} 审核记录不完整，缺少：{', '.join(missing)}")
```

**人工输入层 `manual_input.py:803-812`（`_build_proof`）**
```python
if status == ProofStatus.HUMAN_VERIFIED.value:
    if review is None:
        raise _Reject(proof_id or None, "status=HUMAN_VERIFIED 必须提供 review 六字段（V-6）")
    if not review.is_complete():
        raise _Reject(
            proof_id or None,
            f"status=HUMAN_VERIFIED 的 review 不完整，缺少：{', '.join(review.missing_fields())}（V-6）",
        )
```

实现选择的是**「抛错 / 丢弃整条对象」**。`models.py:17` 的模块 docstring 甚至明确写下了这个选择：

```
3. ``HUMAN_VERIFIED`` 必须带完整六字段审核记录，否则直接拒绝，不静默降级。
```

这不是疏漏，而是实现期的主动决策——但该决策与冻结设计相反。

### 2.3 是否存在设计偏离：是，且产生可观测的数据完整性缺陷

**实验 EXP2**：把 `pf1` 的 `review` 置为 `None`（`status` 仍为 `HUMAN_VERIFIED`），其余保持合法。

```
relations = ['rel1']                          ← 关系保留
proofs    = []                                ← 证明被丢弃
rel1.evidence.proof_ids = ('pf1',)            ← 悬空引用
rejected  = 1
    proof | pf1 | $.independence_proofs[0] | status=HUMAN_VERIFIED 必须提供 review 六字段（V-6）
```

**实验 EXP3**：把 `rel1` 的 `status` 改为 `HUMAN_VERIFIED` 但不给 `review`。

```
relations = []                                ← 整条关系被丢弃
proofs    = ['pf1']
rejected  = 1
    relation | rel1 | $.relations[0] | status=HUMAN_VERIFIED 必须提供 review（relation_id=rel1）
```

**实验 EXP4**（review 存在但缺 `materials`/`claim_ids`/`conclusion`）与 **EXP5**（关系同样缺字段）结果同构。

**关键缺陷**：EXP2/EXP4 中，`Relation` 对象仍然持有 `evidence.proof_ids = ('pf1',)`，而 `pf1` 已不在图中。`TopicGraph.validate()` 不校验 `proof_ids` 的指向性，因此**悬空引用不会被任何环节发现**，会原样落盘并在 T2 被下游消费。

### 2.4 偏离是否会丢失有效证据或阻碍后续人工核验：会

1. **丢失材料**：`review` 里的 `reviewer` / `reason` / `materials` 是人工已经付出的核对工作。整条丢弃后，这些内容只在 `rejected_items` 的 `reason` 字符串里剩下一句「缺少 X」，原始材料无法恢复。
2. **阻碍后续核验**：人工补齐审核记录后重新提交，会因 `relation_id` / `proof_id` 由 `stable_id()` 决定而**重建出同一 ID**，但此前的证据上下文已丢失，操作者无法从库里看出「这条曾提交过、只差哪个字段」。
3. **语义误导**：`Relation` 保住了、`proof` 没保住，导致一条 `MUST_LINK` 关系声称有独立性证明，实际没有。这正是设计要用「回退」避免的状态。

### 2.5 规范冲突的完整梳理（必须由用户裁决）

审查中发现同一事项存在**三种不同表述**：

| 来源 | 表述 | 目标状态 |
|---|---|---|
| 冻结设计 §0.3 / §7.3 / §9 | 缺字段 → `status` 自动回退 | `UNVERIFIED` |
| 实施计划 §2.5 V-6（第 466 行） | 缺任一 → **降为 `MODEL_CANDIDATE`** + `manual_validation_warnings[]` | `MODEL_CANDIDATE` |
| T1 授权 §五 测试第 7 项 | 「HUMAN_VERIFIED 缺少审核字段时**拒绝**」 | 拒绝 |
| 当前实现 | 拒绝并丢弃 | 拒绝 |

四者互不一致。本次审查按审查指令「情况 A / 情况 B」的划分给出判断：

> **情况 B**：材料合法，但证据不足——例如：独立性证明尚未提供；来源无法确认；**人工审核尚未完成**；证据关系暂时无法判断。
> 如果冻结设计要求回退为 `UNVERIFIED`，必须保留原始关系和材料，设置 `UNVERIFIED`，不得直接拒绝整个有效证据对象。

「`HUMAN_VERIFIED` 但审核记录不全」**正是审查指令列举的情况 B**：结构合法（`status` 是合法枚举值、`review` 是合法对象或 `null`），只是「人工审核尚未完成」。因此应回退保留，当前实现偏离成立。

补充判断：`MODEL_CANDIDATE` 在**纯人工模式**下语义不成立——本模式没有任何模型参与，不存在「模型候选」状态。设计选择的 `UNVERIFIED` 才是正确目标态。实施计划 §2.5 的措辞本身即为笔误，应在文档层修正。

### 2.6 最小修正方案（不修改代码，仅给出方案）

**推荐方案：在人工输入层做降级，模型层保持严格。**

理由：设计 §0.3 规范的是 `relations[]` **输入格式**，属于输入适配层职责；模型层保持 fail-closed 可防止程序化误用（任何代码不应构造 `HUMAN_VERIFIED` 却无 review）。这样改动面最小，且模型层 3 项测试（`test_relation_human_verified_without_review_rejected` / `test_relation_human_verified_incomplete_review_rejected` / `test_proof_human_verified_without_review_rejected`）无需改动。

| 步骤 | 文件 | 位置 | 改动 |
|---|---|---|---|
| 1 | `manual_input.py` | `_build_proof` 第 803-812 行 | 删除 `raise _Reject(...)` 两处，改为 `status = ProofStatus.UNVERIFIED.value`，并保留 `review`（不完整也保留，作为已提交材料的记录） |
| 2 | `manual_input.py` | `_build_relation` 第 761-762 行（`status` / `review` 赋值之后） | 新增同样的降级判断：`review is None or not review.is_complete()` 且 `status == HUMAN_VERIFIED` → `status = UNVERIFIED` |
| 3 | `models.py` | 第 17 行 docstring | 改为「模型层拒绝；人工输入层按 §0.3 回退 `UNVERIFIED`」 |
| 4 | `tests/topic_verifier/test_manual_input.py` | 第 302 行 `test_human_verified_proof_without_review_rejected` | 改名 `..._falls_back_to_unverified`，断言 `pf1` **在** `graph.proofs` 中且 `status == "UNVERIFIED"` |
| 5 | 同上 | 第 309 行 `test_human_verified_proof_incomplete_review_rejected` | 同上，并断言 `review` 被保留、`rel1.evidence.proof_ids` 不再悬空 |
| 6 | 同上 | 新增 1 项 | 关系层回退：`rel1` 保留、`status == UNVERIFIED`、`rejected_items` 为空 |

**必须同时验证的副作用**：修正后 `rel1.evidence.proof_ids == ('pf1',)` 必须能在 `graph.proofs` 中找到 `pf1`。建议新增断言：

```python
for rel in bundle.graph.relations.values():
    for pid in rel.evidence.proof_ids:
        self.assertIn(pid, bundle.graph.proofs, "proof_ids 不得悬空")
```

**备选方案**：在模型层 `__post_init__` 内直接 `object.__setattr__(self, "status", UNVERIFIED)`。不推荐——它会让 `IndependenceProof(status="HUMAN_VERIFIED", review=None)` 静默返回一个 `UNVERIFIED` 对象，掩盖程序化误用，且需改动 3 项模型层测试。

---

## 3. L-6 代码结构审查：`models.py` 1385 行

### 3.1 行数构成（AST 实测）

| 指标 | 数值 |
|---|---|
| 总行数 | 1385 |
| 空行 | 248（17.9%） |
| 纯注释行 | 48（3.5%） |
| 实际代码行 | 1089（78.6%） |
| 类数量 | 29（13 个枚举 + 15 个 dataclass + 1 个异常） |
| 模块级函数 | 9 |
| 平均每类 | 1385 / 29 ≈ 48 行（含 docstring 与空行） |

类清单：`ModelValidationError`、`FetchStatus`、`ClaimEvidenceModel`、`ElementType`、`ProofStatus`、`ProofObjectType`、`RelationClass`、`RelationType`、`ConflictReason`、`ConflictStatus`、`ConflictScope`、`SupportType`、`OutputClass`、`InputMode`、`_Serializable`、`ReviewRecord`、`EvidenceRef`、`Record`、`ReportingOrigin`、`UnderlyingEvidence`、`Element`、`ClaimEvidenceLink`、`IndependenceProof`、`Relation`、`ConflictRecord`、`ClaimCounts`、`Claim`、`TopicInput`、`TopicGraph`。

### 3.2 逐项审查

**① 数据结构定义与业务逻辑是否混杂**

部分混杂，但程度可接受。

- `Claim`（176 行）含语义方法：`computed_claim_level()`（第 1099 行）、`material_elements`（第 1093 行）、`element_by_id()`（第 1096 行）。这些是**领域模型不变量**，不是流程逻辑，放在 dataclass 上是合理的。
- `Relation`（123 行）含 `scope`（第 812 行）、`resolved_element_ids()`、`required_slot_report()`（第 832 行）。同理。
- 判定：属于「富领域模型」，非「贫血模型 + 服务层」风格。两种风格都成立，当前选择自洽，不构成缺陷。

**② 是否存在重复校验**

基本没有。AST 扫描 `raise` 语句，仅 3 组文本重复：

| 重复次数 | 语句 | 判定 |
|---|---|---|
| ×3 | `ModelValidationError(f'{field_name} 不能为空')` | 来自 `validate_id()`（第 122 行）被 3 处调用，属**同一函数的复用**，非重复代码 |
| ×2 | `f'independence_status 非法：...'` | 分属不同类，字段不同 |
| ×2 | `f'status 非法：...'` | `IndependenceProof` 与 `Relation` 各自校验，语义不同（`ProofStatus` 相同但归属不同） |

无真正重复校验。

**③ 是否存在重复序列化代码**

**没有**。序列化完全集中在 `_Serializable`（第 369 行）：

```python
class _Serializable:
    _TUPLE_FIELDS: ClassVar[tuple[str, ...]] = ()
    _NESTED: ClassVar[dict[str, type]] = {}
    _NESTED_LIST: ClassVar[dict[str, type]] = {}

    def to_dict(self) -> dict[str, Any]:
        return _dump(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Any:
        ...
```

11 个类声明 `_TUPLE_FIELDS`，11 个类声明 `_NESTED`，全部复用基类的 `to_dict`/`from_dict`。这是**良好设计**，不是重复。

**④ 是否存在循环依赖**

**无环**（AST 依赖图实测）：

```
models           → （无内部依赖）
input_handler    → models
manual_input     → input_handler, models
storage          → models
cli              → input_handler, manual_input, models, storage
```

`models` 是纯叶子节点，不 import 任何同包模块。

**⑤ 是否存在跨模块职责不清**

清晰。职责边界：

| 模块 | 行数 | 职责 |
|---|---|---|
| `models.py` | 1385 | 数据结构 + 不变量 + 序列化 |
| `input_handler.py` | 334 | 输入标准化（URL 规范化、publisher 归一、as_of 解析、CSV） |
| `manual_input.py` | 867 | 人工 JSON 解析 + V-1~V-10 校验 + `rejected_items` |
| `storage.py` | 488 | SQLite 持久化 + 触发器 + 版本链 |
| `cli.py` | 199 | 参数解析 + 编排 |

无越界。

**⑥ `TopicGraph` 是否承担过多责任**

235 行、24 方法，是最大类。方法构成：

- 8 个 `add_*`：`add_record` / `add_origin` / `add_underlying_evidence` / `add_claim` / `add_link` / `add_relation` / `add_proof` / `add_conflict`
- 12 个查询：`origins_for_record` / `records_for_origin` / `evidences_for_origin` / `origins_for_evidence` / `records_for_evidence` / `links_for_element` / `links_for_evidence` / `claims_for_evidence` / `elements_for_evidence` / `relations_for_claim` / `element_level_relations_for_claim` / `claim_level_relations_for_claim`
- 4 个工具：`validate`（第 1278 行）/ `stats` / `to_dict`（第 1344 行）/ `from_dict`

这些**全部是「图容器」的自然职责**——12 个查询正是设计要求的「双向查询」（一个 Record 对应多个 Origin、一个 Origin 对应多个 UE、多个 Origin 引用同一个 UE、一个 UE 支持多个 Element）。`add_*` 里含引用完整性检查（如 `add_origin` 校验 `record_ids` 存在），这是容器的不变量守护，不是业务逻辑外溢。

判定：**责任偏重但不越界**。若要拆分，唯一合理切分是「查询方法移到 `graph_query.py`」，但这会引入 `graph_query → models` 的新依赖，并让调用方需要 `graph.query.origins_for_record(...)`，收益不抵成本。

**⑦ 数据模型是否容易独立测试**

是。`tests/topic_verifier/test_models.py` 52 项测试直接构造 dataclass，不依赖 `storage` / `cli`。`fixtures.py` 只依赖 `manual_input`，且提供 `payload_copy()` 深拷贝，测试间零污染。

**⑧ 手工构造对象是否需要大量无关参数**

**不需要**，默认值设计良好（实测）：

| 类 | 字段数 | 必填数 | 必填字段 |
|---|---|---|---|
| `Claim` | 20 | **3** | `claim_id` / `claim_text` / `claim_evidence_model` |
| `ConflictRecord` | 15 | **2** | `conflict_id` / `claim_id` |
| `Relation` | 13 | 5 | `relation_id` / `relation_class` / `relation_type` / `from_ue` / `to_ue` |
| `Record` | 12 | 5 | `record_id` / `url` / `canonical_url` / `publisher_id` / `fetch_status` |
| `IndependenceProof` | 9 | 3 | `proof_id` / `object_type` / `subject_id` |
| `ReviewRecord` | 7 | 3 | `reviewer` / `reviewed_at` / `reason` |
| `Element` | 6 | 4 | `element_id` / `claim_id` / `element_type` / `value` |

**⑨ 是否存在可以明确分离的序列化职责**

已分离。序列化集中在 `_Serializable`，`_dump()`（第 356 行）递归处理 dataclass / Enum / Mapping / 序列。没有可再分的空间。

**⑩ 拆分是否会导致更复杂的依赖关系**

**会**。若把序列化拆到 `serialization.py`：
- `serialization.py` 需要 import 全部 15 个 dataclass 才能 `from_dict` → `serialization → models`
- 而 `models` 的 `_Serializable.to_dict` 是各 dataclass 的方法 → `models → serialization`
- **形成双向依赖**，违反当前「`models` 是叶子节点」的干净结构

若把 `TopicGraph` 拆到 `graph.py`：`graph → models`（单向，可行），但 `storage.load_graph()` 会同时依赖两者，`cli` 亦然；收益仅是文件变小，不改善任何不变量。

### 3.3 结论

> **保持现状，不需要拆分。**

依据：依赖无环、序列化已集中、无重复校验、默认值设计良好、`TopicGraph` 的 24 个方法都是图容器的自然职责。1385 行是 29 个数据结构（15 个 dataclass 平均约 60 行含 docstring）的自然结果，不是「上帝对象」或「职责堆积」。任何拆分都会引入新的跨模块依赖，属于「为整洁而重构」，本次审查不建议。

**唯一可选的微调（不属必须）**：`TopicGraph` 的 12 个查询方法可在 T2 时按需加一层 `__slots__` 或缓存，但当前无性能证据支持，不应提前优化。

---

## 4. dataclass 深层不可变性检查

### 4.1 实测矩阵

| 对象 | 操作 | 结果 |
|---|---|---|
| `Record` | `record.record_id = 'x'` | `FrozenInstanceError` ✓ |
| `Record` | `record.title = 'x'` | `FrozenInstanceError` ✓ |
| `Element` | `element.value = 'x'` | `FrozenInstanceError` ✓ |
| `Claim` | `claim.claim_text = 'x'` | `FrozenInstanceError` ✓ |
| `Claim` | `claim.required_elements.append(...)` | `AttributeError` ✓（tuple） |
| **`Claim`** | **`claim.element_level_summary['e1'] = 'E4'`** | **变异成功 ✗** |
| **`Claim`** | **`claim.independent_support_count_by_element['e1'] = 99`** | **变异成功 ✗** |
| `Relation` | `relation.status = 'x'` | `FrozenInstanceError` ✓ |
| `Relation` | `relation.review = None` | `FrozenInstanceError` ✓ |
| `Relation` | `relation.evidence.detail = 'x'` | `FrozenInstanceError` ✓（`EvidenceRef` 也是 frozen） |
| `Relation` | `relation.evidence.proof_ids.append(...)` | `AttributeError` ✓ |
| `IndependenceProof` | `proof.status = 'x'` | `FrozenInstanceError` ✓ |
| `IndependenceProof` | `proof.review.reviewer = 'x'` | `FrozenInstanceError` ✓ |
| `IndependenceProof` | `proof.review.materials.append(...)` | `AttributeError` ✓ |
| `ReviewRecord` | `review.conclusion = 'x'` | `FrozenInstanceError` ✓ |
| `ReviewRecord` | `review.claim_ids.append(...)` | `AttributeError` ✓ |
| **`ConflictRecord`** | **`conflict.conflict_history[0]['state'] = 'RESOLVED'`** | **变异成功 ✗** |

### 4.2 风险定位（F-5）

**`models.py:947-948`（`Claim`）**
```python
element_level_summary: Mapping[str, str] = field(default_factory=dict)
independent_support_count_by_element: Mapping[str, int] = field(default_factory=dict)
```

`__post_init__`（第 982-988 行）只做了 `dict(...)` 浅拷贝：
```python
object.__setattr__(self, "element_level_summary", dict(self.element_level_summary or {}))
```
`dict()` 生成的是**新的可变 dict**，赋值给 frozen dataclass 字段后，字段本身不可重绑定，但 dict 内容可原地改写。

**`models.py:868`（`ConflictRecord`）**
```python
conflict_history: tuple[dict[str, Any], ...] = ()
```
tuple 外壳不可变（`.append()` 抛 `AttributeError`），但**元素是可变 dict**。

### 4.3 对不变量与定级的实际破坏（实测）

**这是本次审查发现的最高危不可变性缺陷**：

```python
c = Claim(..., element_level_summary={"e1": "E2"})
c.computed_claim_level()          # → 'E2'
c.element_level_summary["e1"] = "E4"
c.computed_claim_level()          # → 'E4'   ← 等级被静默抬高
```

`computed_claim_level()`（第 1099 行）直接读取 `self.element_level_summary`，不做任何再校验。因此：

- 一个 `frozen=True` 的 `Claim`，其**证据等级可以在构造后被任意抬高**，且不触发任何异常
- T5 一旦用 `computed_claim_level()` 定级，这条路径就是**等级膨胀通道**
- 同理 `conflict_history[0]['state']` 可从 `UNRESOLVED` 改为 `RESOLVED`，绕开 E0 的 `hard_conflict ∧ UNRESOLVED` 合取条件（Q1）

### 4.4 对 hash / 历史 / SQLite / 回读的影响

| 关注点 | 结论 |
|---|---|
| **hash** | `Record` / `Element` / `Relation` / `IndependenceProof` / `ReviewRecord` 可 hash；**`Claim` UNHASHABLE**（`TypeError: unhashable type: 'dict'`）。当前代码未把 `Claim` 放入 set 或作 dict key，故未触发故障；但这也意味着 `Claim` 无法用于任何需要 hash 的结构（如去重集合）。 |
| **历史记录** | 已落盘的 payload 是 JSON 文本，变异发生在内存对象上，**不会反向改写库内数据**。因此变异是「内存内的一次性污染」，回读即恢复。 |
| **SQLite 原始数据** | 安全。`_insert_entity` 在写入时 `json.dumps` 快照，变异后的对象若再次 append，会因 `_signature` 不同而**被拒绝覆盖**（`StorageError: 已存在且内容不同`），这是 append-only 的正确表现。 |
| **回读一致性** | 安全。`load_graph()` 从 payload 重建，不受内存变异影响。 |
| **序列化结果影响原对象** | 安全。`to_dict()` 走 `_dump()` 递归新建 dict/list，实测修改返回 dict 不影响原对象（`Record` 与 `Claim` 均验证）。 |

### 4.5 最小修复方案（不修改代码）

**方案 A（推荐，改动最小）**：在 `Claim.__post_init__` 把两个 Mapping 字段包成只读视图。

```python
from types import MappingProxyType
object.__setattr__(self, "element_level_summary",
                   MappingProxyType(dict(self.element_level_summary or {})))
object.__setattr__(self, "independent_support_count_by_element",
                   MappingProxyType(dict(self.independent_support_count_by_element or {})))
```

副作用：`_dump()` 的 `isinstance(value, Mapping)` 分支仍能正常序列化 `MappingProxyType`；`from_dict` 走 `_as_tuple`/直接赋值，不受影响。需回归 `test_graph_roundtrip` 与 `test_claim_...` 系列。

**方案 B（针对 `conflict_history`）**：把 history 元素改成 frozen dataclass（如 `ConflictStateChange`），`tuple[dict]` → `tuple[ConflictStateChange, ...]`。改动面比方案 A 大，涉及 `to_dict`/`from_dict` 与既有 payload 兼容性，建议随 T4（冲突判定）一并做。

**方案 C（最小但较弱）**：在 `computed_claim_level()` 内对 `element_level_summary` 做一次副本 + 等级合法性校验，使变异无法影响定级结果。治标不治本，仅作兜底。

**建议**：T2 前执行方案 A（两处 `MappingProxyType`），方案 B 延后到 T4。

---

## 5. SQLite 事务、外键和版本链审查

### 5.1 表与触发器清单（`sqlite_master` 实测）

15 张表（含 `sqlite_sequence`）：`records`、`origins`、`underlying_evidences`、`claims`、`elements`、`claim_evidence_links`、`relations`、`independence_proofs`、`conflicts`、`topic_inputs`、`review_records`、`record_origin`、`record_evidence`、`origin_evidence`。

**触发器共 22 个**，分布如下：

| 表 | 触发器数 | 触发器名 |
|---|---|---|
| `records` | 2 | `records_no_delete`、`records_no_update` |
| `elements` | 2 | `elements_no_delete`、`elements_no_update` |
| `claim_evidence_links` | 2 | `claim_evidence_links_no_delete`、`claim_evidence_links_no_update` |
| `topic_inputs` | 2 | `topic_inputs_no_delete`、`topic_inputs_no_update` |
| `review_records` | 2 | `review_records_no_delete`、`review_records_no_update` |
| `origins` | 2 | `origins_guard_payload`、`origins_no_delete` |
| `underlying_evidences` | 2 | `underlying_evidences_guard_payload`、`underlying_evidences_no_delete` |
| `claims` | 2 | `claims_guard_payload`、`claims_no_delete` |
| `relations` | 2 | `relations_guard_payload`、`relations_no_delete` |
| `independence_proofs` | 2 | `independence_proofs_guard_payload`、`independence_proofs_no_delete` |
| `conflicts` | 2 | `conflicts_guard_payload`、`conflicts_no_delete` |
| **`record_origin`** | **0** | **无** |
| **`record_evidence`** | **0** | **无** |
| **`origin_evidence`** | **0** | **无** |

### 5.2 逐项结论

**① 所有连接是否都启用了 `PRAGMA foreign_keys=ON`**

是，但**无效**。`storage.py:179` 设置了 `self._conn.execute("PRAGMA foreign_keys = ON")`，实测 `PRAGMA foreign_keys` 返回 `1`。但：

**② 是否存在外键悬空记录**

存在，且可主动写入。`sqlite_master` 中 **`FOREIGN KEY` 定义出现次数 = 0**。SQLite 的外键强制**必须同时具备「pragma 开启」+「表上声明 FOREIGN KEY」**，当前只有前者。实测：

```sql
INSERT INTO record_origin (record_id, origin_id) VALUES ('ghost_r','ghost_o');
-- 通过，行数 = 1
```

结论：`PRAGMA foreign_keys = ON` 是**空转配置**，悬空边可自由写入（F-4）。

**③ UPDATE/DELETE 触发器是否覆盖所有需要保护的表**

**未覆盖 3 张边表**（F-3）。实测：

| SQL | 结果 |
|---|---|
| `UPDATE records SET payload='{}'` | 拦截 ✓ `records 是追加式表，禁止 UPDATE` |
| `UPDATE relations SET payload='{}'` | 拦截 ✓ `relations 的 payload 不可修改` |
| `UPDATE review_records SET payload='{}'` | 拦截 ✓ `review_records 只允许追加` |
| `DELETE FROM records` | 拦截 ✓ |
| `DELETE FROM relations` | 拦截 ✓ |
| **`DELETE FROM record_origin`** | **通过 ✗，剩余行数 = 0** |
| `UPDATE record_origin SET origin_id='ghost'` | 被拦截——但原因是 `UNIQUE constraint failed`，**不是触发器**，属偶然 |

**危害放大点**：`load_graph()`（第 400-436 行）**完全不读边表**，只从实体 payload 重建关系。因此边表被清空后：

```
edge_counts() 初始: {'record_origin': 3, 'record_evidence': 3, 'origin_evidence': 3}
删空 record_origin 后: {'record_origin': 0, 'record_evidence': 3, 'origin_evidence': 3}
load_graph().to_dict() == 原图: True          ← 完全察觉不到
graph.validate(): 通过                        ← 察觉不到
```

即：**边表是可写、可删、不可发现、且回读不使用的冗余结构**。任何 T2 消费者若直接 JOIN 边表（这是它存在的唯一理由），会得到与 `load_graph()` 不一致的答案，且无人能发现。

**④ append-only 机制是否正确**

对 10 张实体表 + `review_records`：**正确**。两种触发器策略划分清晰：

- `_IMMUTABLE_TRIGGERS`（`allow_supersede=False` 的 4 张表：`records` / `elements` / `claim_evidence_links` / `topic_inputs`）→ 拦截全部 UPDATE
- `_SUPERSEDE_TRIGGERS`（`allow_supersede=True` 的 6 张表）→ 仅当 `payload` / `created_at` / 主键变化时拦截

对 3 张边表：**缺失**。

**⑤ `superseded_by` 如何关联新旧记录**

`mark_superseded(table, entity_id, by_id)`（第 366 行）执行：
```sql
UPDATE {table} SET superseded_by = ? WHERE {pk} = ? AND superseded_by IS NULL
```
白名单实测：`records` / `elements` / `claim_evidence_links` / `topic_inputs` 拒绝（`不支持版本链`）；`relations` / `claims` / `origins` 允许。重复标记幂等（静默返回）。`load_graph()` 能正确读回 `superseded_by`。

**⑥ 旧记录不能 UPDATE，是否存在版本链无法完成的问题**

**不存在逻辑冲突**——这正是两种触发器策略的设计目的。`_SUPERSEDE_TRIGGERS` 的 `WHEN` 条件只检查 `payload` / `created_at` / 主键：

```sql
WHEN NEW.payload IS NOT OLD.payload
     OR NEW.created_at IS NOT OLD.created_at
     OR NEW.{pk} IS NOT OLD.{pk}
```

`superseded_by` 不在条件内，因此可以更新。实测 `UPDATE relations SET superseded_by='rel9'` 通过——这是**预期行为**。

**但存在一个漏洞（F-6）**：触发器不阻止**覆盖已存在的 `superseded_by`**。实测：

```
UPDATE relations SET superseded_by='rel9'   → 通过（预期）
UPDATE relations SET superseded_by='rel8'   → 通过 ✗（把 rel9 改写成 rel8）
最终值: rel8
```

`mark_superseded()` 的 Python 侧有 `AND superseded_by IS NULL` 保护，但**直接 SQL 可绕过**。既然 append-only 的保证被宣称由触发器承担，这属于保证不完整。

另一处冗余：`records.superseded_by` 列永远为 `NULL`（`records` 是 `allow_supersede=False`，无法写入该列）。列存在但不可达，属无害冗余，建议 T2 清理或在注释中标注。

**⑦ 事务失败能否完整回滚**

**能**。注入故障（monkeypatch `_insert_entity`，第 9 次写入抛异常）：

```
写入中途抛 Boom
回滚前: 8 张表计数全为 0
回滚后: 8 张表计数全为 0
完全回滚: True
```

`append_graph()` 用 `with self._conn:` 包裹全部写入，14 次插入中前 8 次成功后失败，全部归零，无部分写入残留。

**⑧ 新连接重新读取后，所有关系是否保持一致**

干净库：一致（`to_dict()` 与原图逐字段相等）。
边表被篡改后：**仍「一致」**——因为回读不读边表，所以不一致被掩盖。这是 ③ 的延伸。

**⑨ 原子写入是否仅对单表有效，还是覆盖整个逻辑操作**

覆盖整个逻辑操作。`append_graph()` 是单事务，`append_review()` 也是 `with self._conn:`。`_init_schema()` 用单次 `executescript` 建全部 DDL（注释说明这是为避免逐条 fsync）。设计正确。

**⑩ 测试数据库与正式数据库是否隔离**

隔离良好。`Store.__init__`（第 162-168 行）双重守卫：
```python
if os.path.basename(path).lower() == "state.json":
    raise StorageError("禁止把 topic_verifier 的存储指向 state.json")
if path.endswith(".json"):
    raise StorageError("存储层使用 SQLite，不接受 .json 路径")
```
测试全部用 `tempfile.mkdtemp()`；`test_db_is_under_temp_dir` / `test_state_json_path_refused` / `test_json_path_refused` / `test_repo_state_json_untouched` / `test_store_creates_only_its_own_file` 五项覆盖。实测 T1 目录无任何 `.sqlite3` / `.db` 残留。

### 5.3 修复建议

**F-3（必须）**：为 3 张边表补 `_IMMUTABLE_TRIGGERS`。若边表定位为「可重建的索引」，则应同时：
- 在 `load_graph()` 后加一步「边表与 payload 一致性校验」，或在 `append_graph()` 后禁止任何直接 SQL 使用
- 或在 T2 彻底移除边表（payload 已完整承载多对多关系，边表无独立价值）

**F-4（建议）**：在 `_EDGE_SCHEMA` 中补 `FOREIGN KEY ... REFERENCES ... ON DELETE RESTRICT`，使 `PRAGMA foreign_keys = ON` 真正生效。注意：SQLite 要求外键列上有索引以避免全表扫描，需同步加 `CREATE INDEX`。

**F-6（建议）**：在 `_SUPERSEDE_TRIGGERS` 的 `WHEN` 中增加 `OR (OLD.superseded_by IS NOT NULL AND NEW.superseded_by IS NOT OLD.superseded_by)`，禁止二次改写。

---

## 6. 人工输入安全审查

### 6.1 V-1：`supporting_evidence_span` 严格子串验证

**实现**：`manual_input.py:153-175` `_find_span()`

```python
def _find_span(span: str, raw: str, offset: Sequence[int] | None = None) -> str | None:
    if not span or not raw:
        return None
    idx = raw.find(span)
    if idx < 0:
        return None
    if offset is not None:
        ...
    return "exact"
```

**做对的部分**：

| 测试 | 结果 |
|---|---|
| span 不在原文 → 拒绝 | ✓ `links=2, rejected=1` |
| 空白变体 `"charged  with  115 breaches"` → 拒绝 | ✓ 严格子串，不做归一化 |
| `span_offset` 与子串位置不一致 → 拒绝（V-2） | ✓ `links=2, rejected=1` |
| span 只在 r1 中但 `record_id=r2` → 拒绝（不跨记录借用） | ✓ `links=2, rejected=1` |

**「严格子串、不做空白归一化」是正确的**：T1 授权原文为「`supporting_evidence_span` 必须是对应原文的**严格子串**」。实施计划 §2.5 第 461 行写的「（含标点、**空白归一化后**）」与授权冲突，属**计划文档笔误**，应以授权为准（见 F-8）。T1 实现选择正确。

**致命缺口（F-2）**：`manual_input.py:659` + `683`

```python
span = item.get("supporting_evidence_span")
span_text = None if span is None else str(span)      # 第 659 行
...
if span_text is not None:                            # 第 683 行 ← 只有给了 span 才校验
    raw = records_by_id[record_id].raw_text
    if _find_span(span_text, raw, item.get("span_offset")) is None:
        ...
```

`_find_span` 的 docstring 明确写着「调用方必须拒绝该条目，**不得**降级成『无 span 的 link』」，但调用方（第 683 行）在 `span` 缺失时**直接跳过校验并构造 link**，正是被禁止的降级。

**实测（EXP-V1）**：

```
删除全部 supporting_evidence_span 字段：
  links = 3    rejected = 0
   lnk_0dcdac2e8af6248e: span=None status=UNVERIFIED
   lnk_8d63ee885b4df3f2: span=None status=UNVERIFIED
   lnk_e27cba64c7cc830d: span=None status=UNVERIFIED
```

`span: null` 同样通过（`links=3, rejected=0`）。

**危害升级（同一缺口的第二个出口）**：`verification_status` 由用户直接提供（第 661 行），且**不与 span 存在性绑定**。实测：

```
删除 span + verification_status="HUMAN_VERIFIED"：
  links = 3    rejected = 0
   lnk_0dcdac2e8af6248e: span=None status=HUMAN_VERIFIED
   lnk_8d63ee885b4df3f2: span=None status=HUMAN_VERIFIED
   lnk_e27cba64c7cc830d: span=None status=HUMAN_VERIFIED
```

即：**用户可以提交一条没有任何原文锚定、却自称已人工核验的证据关联**。T5 一旦按 `verification_status` 计数，这就是直接的等级膨胀通道。

**为什么现有测试没抓到**：`test_manual_input.py:104` `test_rejected_link_is_not_downgraded_to_spanless_link` 测试的是「span **存在但错误**时不得降级」，而不是「span **缺失**时是否应拒绝」。前者通过，后者从未被测试。

**最小修复方案**：

1. `manual_input.py:683` 改为：人工模式下 span 缺失即拒绝该 link
   ```python
   if span_text is None:
       results.append((sub_path, _Reject(None, "人工输入必须提供 supporting_evidence_span（V-1）")))
       continue
   ```
2. 或（更稳健，双保险）在 `ClaimEvidenceLink.__post_init__`（`models.py:682`）增加不变量：
   ```python
   if self.supporting_evidence_span is None and self.verification_status != ProofStatus.UNVERIFIED.value:
       raise ModelValidationError("无 supporting_evidence_span 的 link 不得标记为已核验")
   ```
   注意 `D-7`（`extract_partial` 允许空 span）是 T2 抽取路径的场景，届时可通过 `fetch_status` 区分，不冲突。
3. 新增测试 3 项：省略 span → 拒绝；`span=null` → 拒绝；省略 span + `HUMAN_VERIFIED` → 拒绝。

### 6.2 V-8：禁止结论字段

**实现**：`manual_input.py:133-144` `scan_forbidden_fields()`，递归遍历 Mapping / list / tuple。

```python
FORBIDDEN_CONCLUSION_FIELDS: frozenset[str] = frozenset(
    {"claim_level", "element_level", "gate", "publishable_subset"}
)
```

**递归覆盖完整**（实测 5 个嵌套位置全部拦截）：

| 位置 | 结果 |
|---|---|
| `relations[0].evidence.gate` | 拒绝 ✓ |
| `claims[0].elements[0].element_level` | 拒绝 ✓ |
| `claims[0].publishable_subset` | 拒绝 ✓ |
| `proofs[0].review.claim_level` | 拒绝 ✓ |
| `sources[0].gate` | 拒绝 ✓ |

错误信息包含完整 JSON 路径（`$.claims[0].gate`），符合「报告字段名称」要求。

**缺口（F-7）**：大小写与别名变体不拦截。实测 7 种变体全部通过：

| 变体 | 结果 |
|---|---|
| `Claim_Level` | 未拒绝 ✗ |
| `CLAIM_LEVEL` | 未拒绝 ✗ |
| `claimLevel` | 未拒绝 ✗ |
| `claim-level` | 未拒绝 ✗ |
| `level` | 未拒绝 ✗ |
| `Gate` | 未拒绝 ✗ |
| `GATE` | 未拒绝 ✗ |

**实际危害有限**：`_build_claim()`（第 571-621 行）采用**显式白名单**，只读取 `claim_id` / `claim_text` / `claim_evidence_model` / `elements` / `derived_from_claim_id` / `claim_kind` / `claim_origin_span`。`level` / `Claim_Level` 等键**被静默丢弃，不会进入 `Claim` 对象**，实测确认入库后 `claim.level` 为空。

因此 F-7 是**契约失效（静默接受而非报错）**，不是注入漏洞。风险在于：操作者以为设置了结论字段，实际被无声忽略，审计时无法区分「没填」与「填错键名」。

**最小修复方案**：`scan_forbidden_fields` 的键比较改为规范化：

```python
def _norm(key: str) -> str:
    return str(key).strip().lower().replace("-", "_")

FORBIDDEN_NORMALIZED = {_norm(k) for k in FORBIDDEN_CONCLUSION_FIELDS}
# 比较处：if _norm(key) in FORBIDDEN_NORMALIZED:
```

这样可覆盖 `Claim_Level` / `CLAIM_LEVEL` / `claim-level`。`claimLevel`（驼峰）需额外处理，可加 `re.sub(r'(?<!^)(?=[A-Z])', '_', key).lower()`。

### 6.3 其余安全边界

| 检查项 | 结果 |
|---|---|
| 无效引用是否形成悬空关系 | **部分存在**：`proof.subject_id` 悬空（`u404`）可入库且 `graph.validate()` 未发现（D-1）。`relation.from` / `link.ue_id` / `origin.record_ids` 均已正确拒绝（V-4）。 |
| `element_ids` 空数组是否始终代表 Claim 级 | **是**。`scope=CLAIM`、`resolved_element_ids=()`、`affects_element("e1")=False`、`affects_element("e2")=False`。完全符合 Q3「不展开为全要素」。 |
| `HUMAN_VERIFIED` 是否必须具备完整审核记录 | 必须，但处理方式是丢弃而非回退（见 §2 F-1）。 |
| 非法项目被拒绝时是否留下 `rejected_items` | **是**。多错误场景实测完整记录；`test_multiple_rejections_all_reported` 覆盖。 |

---

## 7. T1 范围边界审查

### 7.1 实测方法

在 `builtins.open` 上挂审计钩子记录全部文件访问，同时把 `socket.socket` / `socket.create_connection` / `socket.getaddrinfo` 全部替换为抛异常，然后运行六种输入模式。

### 7.2 结果

| 检查项 | 结果 | 证据 |
|---|---|---|
| 不发送网络请求 | ✓ | 封网后六模式全部 `exit=0`，无一次触发 `Blocked` |
| 不调用 AI Provider | ✓ | `ai_provider` / `google.genai` 均不在 `sys.modules` |
| 不读取 `state.json` | ✓ | 打开文件清单中无 `state.json`；`Store` 另有路径守卫 |
| 不写入生产目录 | ✓ | 仅打开用户指定的输入文件；`test_does_not_write_into_repo_root` / `test_no_output_dir_created_without_db` 覆盖 |
| 不调用现有 `bot.py` | ✓ | `bot` 不在 `sys.modules` |
| 不执行 E0—E4 定级 | ✓ | 输出无 `claim_level` / `element_level`；`not_implemented` 含 `evidence_leveling` |
| 不执行发布闸门 | ✓ | 输出无 `gate` / `publishable_subset`；`not_implemented` 含 `publish_gate` |
| URL 模式不把未抓取网页标为已核验 | ✓ | 输出仅 `topic_id` / `title` / `source_url` / `as_of`，无任何核验标记 |
| 标题模式不把缺外部证据误称已核验 | ✓ | 同上，`stats` 为空 `{}` |

### 7.3 六模式实测

| 模式 | 退出码 | 说明 |
|---|---|---|
| `title` | 0 | — |
| `url` | 0 | `source_url` 被规范化（`www.bbc.com` → `bbc.com`），与 `evidence.canonical_url` 行为一致 |
| `text` | 0 | — |
| `text_file` | 0 | — |
| `csv` | 0 | 需 `title` + `source_url` 两列（至少一列非空）；未知列报错 |
| `json` | 0 | 完整人工输入 |

`not_implemented` 声明（`__init__.py:19-28`）八项，覆盖 `web_acquisition` / `html_extraction` / `pdf_parsing` / `ai_claim_splitting` / `source_graph_resolution` / `independence_engine` / `evidence_leveling` / `publish_gate`——与 T2—T6 边界精确对应。

**结论：范围边界完全干净，无越界。**

### 7.4 一处行为说明（非缺陷）

CSV 模式的列契约较严：`topic_id` 会被判为「未知列」而整批拒绝。这是 fail-closed 的合理选择，但建议在 `parse_csv_topics` 的 docstring 中明确「`topic_id` 由程序生成，不接受用户指定」，避免运营误用。

---

## 8. 138 项测试质量审查

### 8.1 数量与分布

| 文件 | 用例数 |
|---|---|
| `test_models.py` | 52 |
| `test_manual_input.py` | 40 |
| `test_cli.py` | 23 |
| `test_storage.py` | 23 |
| **合计** | **138** |

执行：`Ran 138 tests in 6.296s / OK`。

断言统计（AST 实测）：**231 个断言**，平均 1.67 / 用例。

| 断言数 | 用例数 |
|---|---|
| 0 | 1 |
| 1 | 72 |
| 2 | 46 |
| 3 | 12 |
| 4 | 4 |
| 5 | 3 |

### 8.2 逐项审查

**① 是否只测试成功路径**

否。失败路径覆盖充分：`TestRequiredFields` 9 项、`TestV1Span` 5 项、`TestV8ForbiddenFields` 4 项、`TestRelationValidation` 6 项、`TestDateValidation` 5 项、`TestReferenceValidation` 4 项、`TestReviewRequirement` 3 项。

**② 异常输入是否覆盖**

是。缺字段、非法枚举、非法 ID、错误时间格式、`published > as_of`、类型/类别不匹配、自环、未知引用均有覆盖。

**③ 测试是否真正调用被测函数**

是。`test_cli.py` 的 `CliTestCase` 基类实际调用 `cli.main()`；`test_storage.py` 实际建库并执行 SQL；`test_manual_input.py` 全部走 `load_manual_bundle()`。未发现 mock 掉被测对象的空转测试。

**④ 是否存在仅检查返回值不检查副作用的测试**

少量，但关键处已覆盖副作用。例如 `test_rejected_link_is_not_downgraded_to_spanless_link` 同时断言 `len(graph.links)==2` 与遍历 `graph.links.values()` 确认无残留。

**⑤ SQLite 回滚测试是否验证真实数据库状态**

**是**。`test_failed_batch_rolls_back_entirely` 在失败后逐表 `SELECT COUNT(*)`；`test_reopen_after_failure_still_readable` 用新连接重开验证。本次审查用独立方法（monkeypatch 第 9 次写入）复现，结论一致。

**⑥ 多对多关系是否验证完整往返**

**是**。`test_graph_roundtrip` 比对 `to_dict()`；`test_many_to_many_edges_persisted` 验证 `r2→2 origins`、`o1→2 records`、`o2→2 ue`、`u1→2 records` 四个方向。

**⑦ 每项重要不变量是否有反例测试**

大部分有，但**三处关键不变量缺反例**：

| 不变量 | 反例测试 | 状态 |
|---|---|---|
| V-1：span 必须是原文子串 | `test_link_span_not_in_text_rejected` | ✓ |
| V-1：**span 缺失必须拒绝** | 无 | **缺**（F-2 未被发现的原因） |
| V-8：结论字段拒绝 | `test_each_forbidden_field_rejects_whole_file` 等 4 项 | ✓ |
| V-8：**大小写变体拒绝** | 无 | **缺**（F-7） |
| 空 `element_ids` = Claim 级 | `test_empty_element_ids_is_claim_level` 等 2 项 | ✓ |
| 原子事务 | `test_failed_batch_rolls_back_entirely` | ✓ |
| 不可覆盖 | `test_conflicting_payload_refused` / `test_append_only_trigger_blocks_update` | ✓ |
| CLI 无网络 | `test_no_ai_or_network_imports` / `test_runs_with_socket_disabled` / `test_json_mode_runs_with_socket_disabled` | ✓ |
| 数据回读一致 | `test_graph_roundtrip` / `test_reopen_file_persists` | ✓ |
| **边表不可删** | 无 | **缺**（F-3） |
| **嵌套 dict 不可变异** | 无 | **缺**（F-5） |
| **`proof_ids` 不悬空** | 无 | **缺**（F-1 的副作用） |
| **`proof.subject_id` 指向存在** | 无 | **缺**（D-1） |

**⑧ 是否存在多个测试实质上重复验证同一条件**

存在轻度重复，但可接受：

- `test_link_span_not_in_text_rejected`（第 87 行）与 `test_rejected_link_is_not_downgraded_to_spanless_link`（第 104 行）构造相同的非法 payload，断言角度不同（前者查 `rejected_items`，后者查残留）。可合并但保留也无害。
- `test_human_verified_proof_without_review_rejected`（第 302 行）与 `test_human_verified_proof_incomplete_review_rejected`（第 309 行）分别测「`review` 为 `null`」与「`review` 缺字段」，是两个不同分支，非重复。

### 8.3 唯一的无断言用例

`test_models.py:114`
```python
def test_graph_validate_passes(self):
    self.graph.validate()
```

无 `assert`。但它在语义上仍是有效测试——`validate()` 抛异常则测试失败。属风格问题，建议改为：

```python
self.assertIsNone(self.graph.validate())
```

### 8.4 新增测试建议（不自行添加）

| # | 建议测试 | 覆盖问题 |
|---|---|---|
| 1 | `test_link_without_span_rejected`：删除 `supporting_evidence_span` → 该 link 被拒绝 | F-2 |
| 2 | `test_link_without_span_cannot_be_human_verified`：无 span + `HUMAN_VERIFIED` → 拒绝 | F-2 |
| 3 | `test_claim_level_summary_not_mutable`：`claim.element_level_summary['e1']='E4'` → `TypeError` | F-5 |
| 4 | `test_conflict_history_entry_not_mutable`：`history[0]['state']='RESOLVED'` → `TypeError` | F-5 |
| 5 | `test_edge_tables_reject_delete`：`DELETE FROM record_origin` → `sqlite3.IntegrityError` | F-3 |
| 6 | `test_edge_counts_match_payload`：`edge_counts()` 与 `load_graph()` 关系数一致 | F-3 |
| 7 | `test_proof_ids_never_dangling`：遍历 `relations`，每个 `proof_ids` 都在 `graph.proofs` | F-1 |
| 8 | `test_proof_subject_must_exist`：`subject_id='u404'` → 拒绝 | D-1 |
| 9 | `test_forbidden_field_case_insensitive`：`Claim_Level` / `CLAIM_LEVEL` / `claim-level` → 拒绝 | F-7 |
| 10 | `test_superseded_by_cannot_be_overwritten`：二次 `UPDATE superseded_by` → 拒绝 | F-6 |
| 11 | `test_dangling_edge_insert_rejected`：`INSERT record_origin('ghost_r','ghost_o')` → 拒绝 | F-4 |

---

## 9. 必须修复的问题

### F-1（P1）V-6 语义偏离，且产生悬空 `proof_ids`

- **文件**：`tools/topic_verifier/manual_input.py`（`_build_proof` 第 803-812 行、`_build_relation` 第 761-762 行）、`tools/topic_verifier/models.py`（第 17 行 docstring）
- **类 / 函数**：`_build_proof`、`_build_relation`、`IndependenceProof.__post_init__`、`Relation.__post_init__`
- **测试证据**：`test_human_verified_proof_without_review_rejected`（第 302 行）、`test_human_verified_proof_incomplete_review_rejected`（第 309 行）——两者断言 `assertNotIn("pf1", graph.proofs)`，即**把错误行为固化为期望**
- **实测证据**：EXP2 / EXP3 / EXP4 / EXP5（见 §2.3）
- **修复方案**：见 §2.6

### F-2（P1）V-1 可被「省略 span 字段」绕过

- **文件**：`tools/topic_verifier/manual_input.py` 第 659 行、第 683 行
- **函数**：`_build_links`、`_find_span`
- **测试证据**：`test_rejected_link_is_not_downgraded_to_spanless_link`（第 104 行）只测「span 错误」，未测「span 缺失」
- **实测证据**：省略 span → `links=3, rejected=0`；省略 span + `HUMAN_VERIFIED` → `links=3, rejected=0`，三条 link 全部 `span=None status=HUMAN_VERIFIED`
- **修复方案**：见 §6.1

### F-3（P1）3 张边表无任何触发器，且回读不读边表

- **文件**：`tools/topic_verifier/storage.py`（`_EDGE_SCHEMA` 第 71-88 行、`_init_schema` 第 202-215 行、`load_graph` 第 400 行、`edge_counts` 第 484 行）
- **测试证据**：`test_many_to_many_edges_persisted`（第 166 行）只测写入，未测保护
- **实测证据**：`DELETE FROM record_origin` 通过，剩余 0 行；`edge_counts()` 从 3 变 0，而 `load_graph().to_dict()` 仍与原图相等、`validate()` 通过
- **修复方案**：见 §5.3

---

## 10. 可以延后至 T2 的问题

| 编号 | 问题 | 位置 | 延后理由 |
|---|---|---|---|
| **D-1** | `proof.subject_id` 悬空不被 `TopicGraph.validate()` 发现 | `models.py:1278` `TopicGraph.validate()` | 实测 `subject_id='u404'` 可入库且 `validate()` 通过。属引用完整性补强，与 T4（来源图与独立性判定）同批处理更合适 |
| **D-2** | `TopicGraph` 本身非 frozen | `models.py:1147` | 实测 `g.records.pop("r1")` 成功。`TopicGraph` 是可变容器，这是**设计意图**（`add_*` 需要写入）。若需保护，应通过 `freeze()` 返回不可变快照，属 T2 增强 |
| **D-3** | Q6 `FACT_ABOUT_STATEMENT` 只定义枚举值，无「强制拆两单元」逻辑 | `models.py:220` | 全仓仅 `ClaimEvidenceModel.FACT_ABOUT_STATEMENT` 一处定义，无任何校验、无测试。该规则属 Claim 自动拆分（T3），T1 提供枚举占位是合理范围 |
| **D-4** | V-1 无最小 span 长度 | `manual_input.py:153` | 实测 1 字符 span `"a"` 可通过。设计仅要求「严格子串」，未设长度下限；T2 抽取路径另有「≥80 字符」要求（`D-7` 场景）。建议 T2 统一 |
| **D-5** | `test_graph_validate_passes` 无断言 | `test_models.py:114` | 语义上仍有效（抛错即失败），属风格问题 |
| **D-6** | 存储测试耗时 6.3s，`Store()` 每次建库仍偏慢 | `storage.py:202` `_init_schema` | 已用单次 `executescript` + `synchronous=NORMAL` 优化，剩余开销来自 Windows 磁盘。属测试体验问题，非功能缺陷 |

---

## 11. T1 是否建议正式验收

> **结论：有条件通过。不建议直接验收，建议修复 F-1 / F-2 / F-3 后重新验收。**

### 11.1 支持通过的部分

T1 的核心交付目标**全部达成**：

1. **数据模型完整**：29 个数据结构覆盖 `Record` / `ReportingOrigin` / `UnderlyingEvidence` / `Claim` / `Element` / `ClaimEvidenceLink` / `Relation` / `ReviewRecord` / `ConflictRecord` / `TopicInput` / `TopicGraph`，多对多关系（一个 Record 多 Origin、一个 Origin 多 UE、多 Origin 共享 UE、一个 UE 支持多 Element）经实测可完整往返。
2. **`relations[]` 作为唯一关系结构**：`test_no_shared_basis_in_any_model` / `test_claim_has_no_shared_basis` / `test_relation_has_no_shared_basis` 三项确认 `shared_basis` 未被重新引入。
3. **Q1—Q6 落实**：Q3（空数组 = Claim 级）与 Q4（`NOT_VERIFIABLE`）完全正确；Q5（`publishable_subset=[]` → `reduced_claim_text=None`）有 `test_empty_publishable_subset_requires_none_text` 覆盖。
4. **append-only 与原子性**：10 张实体表 + `review_records` 触发器完整，事务整体回滚经独立复现确认。
5. **范围边界严格**：封网六模式全通，无 AI、无 state.json、无生产目录写入、无定级、无闸门。
6. **不新增依赖**：`requirements.txt` 未改，全部标准库。
7. **既有测试零影响**：`run_all.py` 未改，37 模块 1124 用例收集数不变。
8. **无未跟踪文件污染**：19 个原有未跟踪文件 mtime 全部早于 T1 开发，13 个新增文件无非 `.py` 产物。

### 11.2 不支持直接验收的部分

三项 P1 缺陷都属于「校验/保护层缺口」，不影响 T1 的**数据结构正确性**，但都会在 T2—T5 被放大：

- **F-1** 让「材料合法但审核未完成」这一最常见的人工场景直接丢失证据，且留下悬空引用
- **F-2** 让「无原文锚定却标记已核验」成为可能，直接威胁 T5 的等级可信度
- **F-3** 让多对多关系在库里可被静默破坏且不可发现

三者修复量都很小（F-1 约 15 行、F-2 约 6 行、F-3 约 10 行 DDL），不影响架构。

### 11.3 验收条件

| 条件 | 要求 |
|---|---|
| 1 | F-1 修复：`HUMAN_VERIFIED` 缺审核字段时保留对象并回退 `UNVERIFIED`，`proof_ids` 不悬空；相应改写 `test_manual_input.py` 第 302、309 行 |
| 2 | F-2 修复：人工模式下 span 缺失即拒绝；无 span 的 link 不得 `HUMAN_VERIFIED`；新增 3 项反例测试 |
| 3 | F-3 修复：3 张边表补触发器；或明确移除边表并改由 payload 承担；新增 2 项保护测试 |
| 4 | 138 项测试全部通过，新增测试计入后仍全通过 |
| 5 | `tests/run_all.py` 保持零改动，收集数仍为 1124 |
| 6 | `git diff --stat HEAD` 为空，生产文件 mtime 不变 |

F-4 ~ F-8 可作为 T2 的前置任务，不阻断 T1 验收。

---

## 12. 是否建议进入 T2

> **结论：暂不进入 T2。建议先完成 F-1 / F-2 / F-3 修复并复验，再单独授权 T2。**

### 12.1 理由

**理由一：T2 会直接消费 T1 的三个缺口。**

- T2（新闻抓取与 HTML/PDF 解析）产出 `Record.raw_text` 与 `supporting_evidence_span`。F-2 未修复时，抽取失败或抽取为空的情况会**静默产生无 span 的 link**，而这些 link 在 T5 会计入证据。T2 的硬门槛（20 新闻 ≥16、5 官方 ≥4）正是在数这些 link——门槛会被虚高的 link 数掩盖。
- T2 会把多对多关系写入边表。F-3 未修复时，任何一次异常写入或人工 SQL 都会造成「边表与 payload 分歧」，而 T2 的抽取覆盖率统计若读边表，将得到错误的分母。

**理由二：F-1 的修复会改动测试基线。**

F-1 修复需改写 2 项测试并新增 1 项。若先进入 T2 再回头改，T2 的测试会建立在错误的 V-6 语义上，届时改动面扩大。

**理由三：F-1 涉及规范冲突，需要用户裁决后再固化。**

冻结设计说「回退 `UNVERIFIED`」，实施计划说「降为 `MODEL_CANDIDATE`」，T1 授权说「拒绝」。三者必须由用户明确定调（本报告建议以冻结设计为准，理由见 §2.5）。在裁决前进入 T2，会把未定语义扩散到新代码。

### 12.2 建议的推进顺序

1. **用户裁决 V-6 语义**（`UNVERIFIED` / `MODEL_CANDIDATE` / 拒绝）——建议 `UNVERIFIED`
2. **修正文档**（F-8）：`IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` §2.5 V-1 去掉「空白归一化后」、V-6 改为与裁决一致
3. **修复 F-1 / F-2 / F-3**，同步改写/新增测试
4. **复验**：138 + 新增测试全通过，`run_all.py` 仍 1124，生产文件零改动
5. **单独授权 T2**

### 12.3 关于 L-6 的补充说明

本次审查确认 `models.py` 1385 行**不需要拆分**（§3.3）。因此 T2 不应以「先重构 models」为前置条件——那会引入不必要的风险。T2 只需在 `models.py` 上做**增量扩展**（如 T2 需要的 `fetch_status` 细化、`extract_partial` 相关字段已在 `FetchStatus` 中预留）。

---

## 附录 A：T1 新增文件清单与 SHA256

| # | 文件 | 行数 | SHA256 |
|---|---|---|---|
| 1 | `tools/topic_verifier/__init__.py` | 30 | `475f56b5a48a1e3c8ab77419b295090aa5bb520c052f2876e8747e7faff463d5` |
| 2 | `tools/topic_verifier/cli.py` | 199 | `5735f7d27d4053a56324116b57b7ba189c0cf895327ae0220332c00d781c36b0` |
| 3 | `tools/topic_verifier/input_handler.py` | 334 | `bff0707576eca9fb5cabba044f2e33050372e65017782515cf42ab8859a1d765` |
| 4 | `tools/topic_verifier/manual_input.py` | 867 | `3e88e21b8365898eeb37c4173d4c9d0fd474765fe735c4bdfe9a5993b8be837a` |
| 5 | `tools/topic_verifier/models.py` | 1385 | `52578af6e441d59c6e931caed59ed38dcac92dcb5b3c1d5d54739888cd55f6ea` |
| 6 | `tools/topic_verifier/storage.py` | 488 | `6bafb73d612119dc79e3915fb54a5959eb68a4afa510dbb7e6a2417985241376` |
| 7 | `tests/topic_verifier/__init__.py` | 5 | `0bc19660d4c67fe5820652544526228fa1944ea88cfda6fd5b93e8652e75a099` |
| 8 | `tests/topic_verifier/fixtures.py` | 202 | `91ae6828c672e14b9c879a08849cfda0ffe1665d2d3551361ee056f8194dabf9` |
| 9 | `tests/topic_verifier/run_tv.py` | 100 | `ba229ebb3b53076784094d3d61d72d84129e15ce6670377569566b719734f4cc` |
| 10 | `tests/topic_verifier/test_cli.py` | 261 | `056a8a550c232a9a7eb9790464d72b75f5ed7cb8095af873d746865a70bad32c` |
| 11 | `tests/topic_verifier/test_manual_input.py` | 346 | `37478b07309f178972c233b2b9efe8f5385f68f5f69638d767cceecefca1550f` |
| 12 | `tests/topic_verifier/test_models.py` | 480 | `27407a9042c79c27975d667d19ca0c5572e5432c8ceb6f1fe4cdc98c1b6583bf` |
| 13 | `tests/topic_verifier/test_storage.py` | 251 | `dca49826309359251ab1e5fdb23b636d2eaa9796ecfc2d6bb1ce0c44308512e7` |

源码 3303 行 + 测试 1645 行 = 4948 行。

## 附录 B：19 个原有未跟踪文件（未被触碰）

mtime 全部早于 T1 开发（T1 分支创建于 2026-11-09 14:47）：

```
2026-11-06 15:30:38  PR1_security_fix_625c9b6.patch
2026-11-06 15:30:51  PR1_security_fix_625c9b6_lf.patch
2026-11-06 15:49:53  PR1_round3_afcd8b6.patch
2026-11-06 19:46:13  PR1_round4_orphan_stub_fix.patch
2026-11-06 20:34:52  PR1_final_review.patch
2026-11-07 09:35:20  PR1_final_full.patch
2026-11-07 10:24:16  PR1_P1_fix.patch
2026-11-07 11:04:13  PR1_P1_failclosed.patch
（+ PR1_security_fix_625c9b6_审查说明.md）
2026-11-09 11:32:02  docs/reports/AUDIT_V23_XHS_KEYWORDS_ANALYTICS.md
2026-11-09 11:41:00  docs/reports/DESIGN_V23_XHS_DATA_STORAGE.md
2026-11-09 12:55:05  docs/reports/DESIGN_V2_TOPIC_VERIFIER.md
2026-11-09 13:08:02  docs/reports/DESIGN_V2_1_TOPIC_VERIFIER.md
2026-11-09 13:16:21  docs/reports/DESIGN_V2_1_1_TOPIC_VERIFIER.md
2026-11-09 13:20:54  docs/reports/DESIGN_V2_1_2_TOPIC_VERIFIER.md
2026-11-09 13:28:22  docs/reports/DESIGN_V2_1_2_1_TOPIC_VERIFIER.md
2026-11-09 13:33:55  docs/reports/DESIGN_V2_1_2_2_TOPIC_VERIFIER.md
2026-11-09 13:40:10  docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER.md
2026-11-09 13:50:25  docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md
```

`git status --porcelain` 共 21 条：19 个原有未跟踪文件 + `tools/` + `tests/` 两个 T1 新增目录。

## 附录 C：审查期间对仓库的写操作说明

本次审查**未修改任何被跟踪文件**，未删除/移动任何未跟踪文件。

唯一写入：本报告 `docs/reports/AUDIT_T1_TOPIC_VERIFIER.md`（审查指令指定的输出物）。

所有实验脚本均写入 `mktemp -d` 临时目录，执行后随进程结束，不落在仓库内。实测 T1 目录下无非 `.py` 文件、无 `__pycache__`、无 `.sqlite3`/`.db`/`.log` 残留。

## 附录 D：最终 Git 状态

```
分支：feat/topic-verifier-v22-t1
HEAD：3db1c94 Auto-update state.json [skip ci]
git diff --stat HEAD：空（无已跟踪文件改动）
git status --porcelain：21 条，全部为未跟踪文件
```

---

**审查结束。等待审核决定。**
