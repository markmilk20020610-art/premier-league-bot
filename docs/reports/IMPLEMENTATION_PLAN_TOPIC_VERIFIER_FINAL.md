# `topic_verifier` 实施计划（最终版）

**状态**：实施计划修订完成，**未修改任何代码、未安装依赖、未创建分支、未提交**。
**唯一设计基准**：`docs/reports/DESIGN_V2_1_2_2_TOPIC_VERIFIER.md`（设计已冻结，本文件不改动其任何语义）。
**前序文档**：`docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER.md` 已被本文件取代。
**本文件不是开发授权**。T1–T6 每一阶段均需单独批准。

---

## 0. 文档关系与冻结声明

### 0.1 文档谱系

| 文件 | 角色 | 状态 |
|---|---|---|
| `DESIGN_V2_1_2_2_TOPIC_VERIFIER.md` | **唯一设计基准** | 冻结，不修改 |
| `DESIGN_V2_1_2_1_TOPIC_VERIFIER.md` 及更早版本 | 历史版本 | 只读，保留 |
| `IMPLEMENTATION_PLAN_TOPIC_VERIFIER.md` | 实施计划 V1 | **被本文件取代** |
| `IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` | 实施计划最终版 | 本文件 |

### 0.2 冻结范围（不重新设计）

以下内容按 V2.1.2.2 原样执行，本文件不做任何语义调整：

E0–E4 定义 / `E1_OFFICIAL_DIRECT_ATTRIBUTED` / `E1_ATTRIBUTED_STATEMENT` / `MUST_LINK`·`POSSIBLE_LINK`·`CANNOT_LINK` / 图结构连通分量与冲突冻结 / 四实体多对多 / `relations[]` 为唯一关系结构 / 四态独立性证明 / 四类证明对象 / 双路径核验 / `CONTRADICTS` 保留反面证据 / `SHARES_SOURCE` 非传递 / 要素级计数 / `publishable_subset` / 第三方分析不升级 / 未解决关系不计数。

### 0.3 本次修订的唯一内容

1. 落实 Q1–Q6 六项裁决（§1）。
2. 增加人工结构化运行模式（§2）。
3. 将 HTML/PDF 抽取设为 T2 硬门槛（§4）。
4. 重排 T1–T6 并补齐每阶段七要素（§5）。
5. 重新核查文件清单与测试矩阵（§6、§7）。
6. 重新核对资源估算，区分实测与估算（§8）。
7. 补齐授权前检查清单（§11）。

**不新增设计版本，不提出 V2.1.2.3。**

---

## 1. Q1–Q6 裁决落实

### 1.1 落实总表

| 裁决 | 原问题 | 落实位置 | 落实方式 |
|---|---|---|---|
| **Q1** | `TRUE_FACTUAL_CONFLICT` 说 E0、`UNRESOLVED` 说 E1，同一情形两值 | `element_verifier.py` / `levels.py` | 拆成「性质」与「状态」两个正交维度，E0 只在二者同时成立时触发 |
| **Q2** | `reliable_independent_source_count` 统计范围未定 | `models.py` / `element_verifier.py` / `levels.py` | 全部改为要素级字段，Claim 级只做 `min` 聚合，禁止跨级混用 |
| **Q3** | `element_ids` 空数组被解释为「覆盖全要素」 | `models.py` / `source_graph.py` / `levels.py` | 空数组 = Claim 级关系，不进入要素级计数与定级 |
| **Q4** | `min(element_level)` 未定义等级序 | `models.py` | 显式 `LEVEL_ORDER`，`NOT_VERIFIABLE` 不参与比较 |
| **Q5** | `publishable_subset` 为空时行为未定义 | `levels.py` / `gate.py` | 空集 → `BLOCK` + `reduced_claim_text=null`，禁止回退原文 |
| **Q6** | `FACT_ABOUT_STATEMENT` 要素如何拆未定义 | `claim_extractor.py` | 强制拆为两个独立单元，等级永不传递 |

---

### Q1　事实冲突与证据等级

#### 1.2.1 四个概念的正交定义

这四个词此前被混用，导致同一情形给出两个等级。裁决后它们分属**两个正交维度**：

| 概念 | 维度 | 取值 | 判定者 | 含义 |
|---|---|---|---|---|
| `TRUE_FACTUAL_CONFLICT` | **性质** | 是 / 否 | 程序规则 | 两段证据在同一事实要素上陈述了互斥的内容，且不是口径差异或时间演进 |
| `CONFLICT_UNRESOLVED` | **状态** | 未解决 / 已解决 | 程序规则 | 上述矛盾是否已被新证据消解 |
| `HARD_CONFLICT` | **判定结果** | 是 / 否 | 程序规则 | 同一事实要素 + 同一时间范围 + 同一适用范围 + 实质互斥，四条件全部满足 |
| `UNRESOLVED_RELATION` | **独立性维度** | 有 / 无 | 独立性规则引擎 | 来源之间的独立性无法确认（`POSSIBLE_LINK` 未决、证明状态 `UNVERIFIED`） |

关键点：**`TRUE_FACTUAL_CONFLICT` 是性质，`CONFLICT_UNRESOLVED` 是状态，两者不是同一个东西的两种说法。** 前者的反面是「不是真冲突」，后者的反面是「已解决」。

#### 1.2.2 数据结构

```python
@dataclass(frozen=True)
class ConflictRecord:
    conflict_id: str
    conflict_reason: str        # TRUE_FACTUAL_CONFLICT | AMOUNT_SEMANTICS_DIFF
                                # | TIME_PROGRESSION | SCOPE_DIFF | NONE
    conflict_status: str        # CONFLICT_UNRESOLVED | RESOLVED
    hard_conflict: bool         # 四条件全部满足
    scope_element_ids: list[str]  # 受影响的要素，显式列出，禁止空数组
    supporting_record_ids: list[str]
    contradicting_record_ids: list[str]
    resolved_by_record_ids: list[str]   # status=RESOLVED 时必填
    created_at: str
    conflict_history: list[dict]   # 追加保存；不参与 superseded_by 版本链
```

#### 1.2.3 定级规则（逐条对应裁决）

| # | 裁决原文 | 实现 |
|---|---|---|
| 1 | 确认存在真实、未解决的关键事实冲突：相关要素 E0，BLOCK | `hard_conflict == True` **且** `conflict_status == CONFLICT_UNRESOLVED` → 该 `scope_element_ids` 内要素 `level = E0`，`gate_contribution = BLOCK` |
| 2 | 冲突通过新证据解决：保留历史记录，重新计算等级 | `conflict_status == RESOLVED` → 旧状态进 `conflict_history[]` **追加保存**，**不删除**；`conflicts[]` **不参与** `superseded_by` 版本链；用解决后的证据集重算，等级不预设 |
| 3 | 来源关系不确定：不得计入独立来源，但不能因此自动判定事实不存在 | `UNRESOLVED_RELATION` 只作用于 `independent_support_count_by_element`（不计入），**不产生 E0**；该要素按实际可计证据定级（通常落 E1） |
| 4 | 金额口径差异、时间变化不自动认定为事实冲突 | `conflict_reason ∈ {AMOUNT_SEMANTICS_DIFF, TIME_PROGRESSION}` → `hard_conflict = False`，不触发 E0；记录为 `noted_difference` |
| 5 | 冲突只影响相关事实要素，不无故影响其他要素 | 定级作用域严格等于 `scope_element_ids`；其余要素独立计算，`claim_level` 按 `min(material)` 自然受影响 |

> **P-3b 口径（2026-11-09 负责人裁决）**：`ConflictRecord` **不**设 `superseded_by`
> 字段，也**不**进入版本链。冲突的生命周期只由 `conflict_status`（当前状态）与
> `conflict_history[]`（追加历史）表达，与冻结设计 V2.1.2.2 §1.5 一致。
> `superseded_by` 仅用于 `relations[]` / `origins[]` / `underlying_evidences[]` /
> `claims[]` / `independence_proofs[]` 这类实体的版本链（设计 §0.3「关系版本链」）。

> **最终复核缺陷修复（2026-11-09 负责人裁决，属 T1 收尾）**：以下四项不改变冻结
> 设计 V2.1.2.2 的任何条款，只是把已声明的约束补全到实现层。
>
> | 编号 | 缺口 | 修复口径 |
> |---|---|---|
> | 环 | `superseded_by` 链可成环（A→B→A），写入期与回读期都不报错 | 写入前从目标出发沿链前进，能到达旧记录即拒绝（覆盖直接环与多节点环）；`verify_version_chain()` 增加环检测，`load_graph()` 因此拒绝加载带环历史库 |
> | KL-1 | `rejected_items[].item_id` 对 origin 为 `None`、对 conflict 错挂成 `claim_id` | `_maybe_id()` 补 `origin_id` / `conflict_id`，并把专属键排在通用键之前 |
> | KL-2 | `repair_version_metadata()` 对「列与 payload 都有值且不同」静默跳过 | 列入 `problems` 并列出实体 ID，不选值、不改数据、整体回滚 |
> | KL-5 | `allow_supersede=False` 的表在写入期没有 sb 守卫，越界只能等回读发现 | 为这五张表补 INSERT 侧 `{table}_sb_insert_guard`；UPDATE 侧仍由整表 `no_update` 拦住 |
>
> **KL-3 登记为已知限制**：`Store.last_warnings` 只在当前 `Store` 对象生命周期内
> 有效，不是持久化审计日志；调用方必须在导入结束后、下一次写入前读取。本轮不新增
> 审计表，不扩展数据库架构。

#### 1.2.4 判定流程

```
对每个 Element：
  ├─ 收集该要素上的全部证据
  ├─ 抽取 conflict_reason（TRUE_FACTUAL_CONFLICT / AMOUNT_SEMANTICS_DIFF
  │                      / TIME_PROGRESSION / SCOPE_DIFF / NONE）
  ├─ 若 reason != TRUE_FACTUAL_CONFLICT → hard_conflict = False
  ├─ 若 reason == TRUE_FACTUAL_CONFLICT：
  │     检查四条件（同要素 / 同时间 / 同适用范围 / 实质互斥）
  │     ├─ 全部满足 → hard_conflict = True
  │     └─ 任一不满足 → hard_conflict = False（记录不满足的条件）
  ├─ 若 hard_conflict：
  │     ├─ 存在消解证据 → status = RESOLVED → 重算
  │     └─ 无消解证据   → status = CONFLICT_UNRESOLVED → level = E0
  └─ 若 not hard_conflict → 正常定级路径
```

**`UNRESOLVED_RELATION` 不进入这条流程**，它在 `independence.py` 处理，只影响独立来源计数。

#### 1.2.5 与旧 Q-1 记录的关系

旧记录写「`conflict_reason=TRUE_FACTUAL_CONFLICT` 说 E0，`conflict_status=UNRESOLVED` 说 E1」。裁决后确认：**两者都不是充分条件**。E0 需要 `hard_conflict ∧ CONFLICT_UNRESOLVED`。旧文档中「`UNRESOLVED` 封顶 E1」的表述被解释为：在 `hard_conflict == False` 但存在未消解差异时，要素不因该差异升到 E2 以上，落 E1——**这不是 E0 的对立面，而是另一条分支**。

---

### Q2　可靠独立来源数量

#### 1.3.1 统一为要素级

四个计数**全部**是要素级字段，无一例外：

| 字段 | 统计对象 | 定义 |
|---|---|---|
| `source_count_by_element[e]` | 该要素上 `counted=true` 的证据条目数 | 不去重 |
| `reliable_source_count_by_element[e]` | 其中 publisher 质量达标且 `fetch_status=ok` 的条数 | 不去重 |
| `independent_support_count_by_element[e]` | 其中 underlying 根组去重后的数量 | 按 `root_groups(claim, element)` |
| `reliable_independent_source_count_by_element[e]` | 其中**既可靠又独立**的根组数 | 质量与独立性的交集 |

Claim 级只做聚合，不做累加：

```python
min_reliable_independent_source_count = min(
    reliable_independent_source_count_by_element[e]
    for e in claim.elements if e.is_material
)
```

**禁止**把各要素的计数相加当作 claim 级计数。

#### 1.3.2 M8 重写为要素级同范围形式

原 M8 在 Claim 级比较，范围不一致。裁决后改为：

```
M8-a  reliable_independent_source_count_by_element[e]
        <= independent_support_count_by_element[e]

M8-b  reliable_independent_source_count_by_element[e]
        <= reliable_source_count_by_element[e]
```

两条均**逐要素**断言，对 `claim.elements` 全量成立，不设例外。

#### 1.3.3 禁止混用

| 禁止项 | 后果 |
|---|---|
| 把 `min_reliable_independent_source_count` 与某个要素的 `independent_support_count_by_element` 比较 | 量纲不同，断言恒真或恒假 |
| 用 Claim 级计数参与 E2/E3/E4 判定 | 违反要素级定级原则 |
| 在 `level_reasons` 里写 Claim 级计数作为要素级依据 | 复算无法通过 |

代码层强制：`levels.py` 中所有定级函数签名只接受 `ElementCounts`，不接受 Claim 级聚合值。Claim 级值只用于报告展示与 `claim_level` 计算。

---

### Q3　`element_ids` 空数组语义

#### 1.4.1 唯一合法语义

`relations[].element_ids == []` 表示 **Claim 级关系**：

- 关系在 Claim 粒度上成立；
- **不进入**任何要素级计数；
- **不触发**任何要素级定级变化；
- 只在报告的关系清单中列出，供人工阅读。

**明确否定**：空数组**不**表示「覆盖全部事实要素」，**不**表示「要素未知时默认全选」。

#### 1.4.2 要覆盖要素必须显式列出

```json
{"type": "CONTRADICTS", "from": "u1", "to": "u2", "element_ids": ["e1", "e3"]}
```

只有 `e1`、`e3` 受影响，`e2` 不受影响。

#### 1.4.3 双端约束

| 来源 | 规则 |
|---|---|
| 程序自动生成（`source_graph.py` / `evidence_linker.py`） | `CONTRADICTS` **必须**给出非空 `element_ids`；无法归因到具体要素时**拒绝生成该关系**，记 `relation_rejected[]`，不得以空数组代替 |
| 人工输入（manual 模式） | 允许空数组，语义为 Claim 级，不参与定级；记 `claim_level_relations[]` 供人工复核 |

这样既遵守裁决（空数组不等于全要素），又不丢失安全属性（自动路径不会因空数组而漏判）。

#### 1.4.4 对定级的影响

| 情形 | 要素级影响 | Claim 级影响 |
|---|---|---|
| `CONTRADICTS` + 非空 `element_ids` | 指定要素进入 Q1 判定流程 | 通过 `min(material)` 自然传导 |
| `CONTRADICTS` + 空 `element_ids` | **无** | 无（仅记录） |
| `MUST_LINK` / `CANNOT_LINK` + 空 | 无（聚类是 Claim 级操作） | 影响 origin/ue 聚类 |

---

### Q4　`LEVEL_ORDER`

#### 1.5.1 定义

```python
LEVEL_ORDER: dict[str, int] = {"E0": 0, "E1": 1, "E2": 2, "E3": 3, "E4": 4}
```

定义在 `models.py`，全项目唯一来源，**禁止**任何模块自行定义等级比较逻辑。

#### 1.5.2 `NOT_VERIFIABLE` 不参加数值比较

`NOT_VERIFIABLE` **不在** `LEVEL_ORDER` 中。它是「无法定级」，不是「等级为零」。

```python
def min_level(levels: Iterable[str]) -> str:
    graded = [lv for lv in levels if lv in LEVEL_ORDER]
    if not graded:
        return "NOT_VERIFIABLE"
    return min(graded, key=lambda lv: LEVEL_ORDER[lv])
```

#### 1.5.3 三条禁止

| 禁止 | 说明 |
|---|---|
| 禁止 `NOT_VERIFIABLE → E0` | 无法定级 ≠ 无证据。转成 E0 会误报「证据不足」，而实际是「无法判定」 |
| 禁止 `NOT_VERIFIABLE → 其他等级` | 任何隐式转换都违反语义 |
| 禁止字典序比较 | `min(["E0","E4"])` 在字符串比较下虽然碰巧正确，但 `"E10"` 类扩展会出错；必须走 `LEVEL_ORDER` |

#### 1.5.4 Claim 级计算

```python
material_levels = [element.level for element in claim.elements if element.is_material]
claim_level = min_level(material_levels)   # 全部 NOT_VERIFIABLE 时返回 NOT_VERIFIABLE
```

`claim_level == NOT_VERIFIABLE` 时 `gate = BLOCK`，但不标 `E0`。

---

### Q5　`publishable_subset` 为空

#### 1.6.1 三字段联动

```python
if not publishable_subset:
    publishable_subset = []
    gate = "BLOCK"
    reduced_claim_text = None
```

三件事同时发生，**不可拆分**。

#### 1.6.2 禁止回退原文

| 禁止 | 理由 |
|---|---|
| `reduced_claim_text = claim.claim_text` | 原文包含全部要素，包括被阻断的，等于绕过闸门 |
| `reduced_claim_text = ""` | 空字符串会被下游误读为「可发布但内容为空」 |
| 用 `claim_text` 截断拼接冒充 `reduced_claim_text` | 截断不保证移除阻断要素，且引入非确定性 |

`reduced_claim_text` 只能由程序按 `publishable_subset` 内的要素**裁剪生成**，且必须通过 §7 的 `test_gate.py` 校验（不含任何 `blocking_elements` 的 `value`）。

#### 1.6.3 报告呈现

```json
{
  "claim_id": "c1",
  "claim_level": "E0",
  "publishable_subset": [],
  "blocking_elements": ["e1", "e2"],
  "reduced_claim_text": null,
  "gate": "BLOCK",
  "gate_reasons": ["no_publishable_element"]
}
```

下游消费者必须显式处理 `null`，**不得**把它当缺失字段去回填。

---

### Q6　`FACT_ABOUT_STATEMENT`

#### 1.7.1 强制拆为两个独立单元

一条 `FACT_ABOUT_STATEMENT` claim 在拆分阶段被程序强制展开为两个 claim 单元：

| 单元 | `claim_evidence_model` | 内容 | 等级规则 |
|---|---|---|---|
| **陈述事实单元** | `FACT_ABOUT_STATEMENT` | 某人是否确实作出某项陈述（陈述者 / 作出陈述的行为 / 时间 / 场合） | 允许在符合条件时使用 `E1_ATTRIBUTED_STATEMENT` 归因表达；等级**永不**传递给内容单元 |
| **内容事实单元** | `FACT_ABOUT_WORLD` | 陈述内容所描述的客观事实是否成立 | **必须独立核验**，独立计数、独立定级、独立闸门 |

两者通过 `derived_from_claim_id` 关联，但**无等级传递边**。

#### 1.7.2 要素拆分（不新增 `element_type`）

裁决要求拆分，但九种 `element_type` 已冻结。实现层用现有类型承载：

| 陈述事实单元的要素 | `element_type` | 说明 |
|---|---|---|
| 陈述者 | `ACTOR` | 个人或机构 |
| 作出陈述的行为 | `ACTION` | value 为「发表声明」类动作 |
| 时间 | `DATE` | 发布时间 |
| 场合 | `SCOPE` | 采访 / 发布会 / 官方公告 |

内容事实单元按普通 `FACT_ABOUT_WORLD` 拆分，不做特殊处理。

**不新增 `STATEMENT_CONTENT` 类型**——那会改动冻结的数据模型；用 `ACTION.value` 承载陈述内容文本，内容事实另立 claim 核验，语义等价且不动设计。

#### 1.7.3 禁止引语自动升级

| 禁止 | 检测方式 |
|---|---|
| 陈述事实单元的等级直接赋给内容事实单元 | 断言两单元 `level` 独立计算，无赋值边 |
| 以「官方说了 X」推出「X 为真」 | 内容单元必须有独立 `element_evidence_links`，否则落 E0/E1 |
| 把 `E1_ATTRIBUTED_STATEMENT` 用于内容单元 | 该例外只允许出现在陈述事实单元，`gate.py` 强制校验 |

#### 1.7.4 对成本的影响

陈述类 claim 会翻倍（1 → 2 个单元）。单题 claim 数上升约 30–60%（**估算**，取决于选题中引语占比），token 成本同比例上升。已在 §8 计入。

---

## 2. 运行模式：自动模式与人工结构化模式

### 2.1 为什么需要两种模式

V1 计划把「无 API key」写成硬阻塞（B-3），导致没有 key 就无法验证 T3 之后的任何逻辑。这既不必要也不合理：**定级逻辑是确定性的，不需要模型**。模型只负责「把自然语言拆成结构化 claim」这一件事。

拆开之后：

- 有 key → 自动模式，端到端；
- 无 key 或不想用模型 → 人工结构化模式，用户提供结构化输入，程序做确定性核验。

**两种模式共用 T4/T5/T6 的全部代码路径**，只是 T3 的输入来源不同。

### 2.2 模式定义

| 项 | 自动模式 | 人工结构化模式 |
|---|---|---|
| CLI | `--mode auto` | `--mode manual --input case.json` |
| Claim 来源 | 模型拆分 | 用户提供 |
| Element 来源 | 模型拆分 + 程序校验 | 用户提供 + 程序校验 |
| 证据来源 | 程序抓取 | 用户粘贴 + 可选程序抓取 |
| `supporting_evidence_span` | 程序从正文抽取 | 用户提供，程序校验为原文子串 |
| Claim-Evidence Link | 程序构建 | 用户提供，程序校验 |
| 来源关系 | 程序判定 | 用户提供 + 程序判定补充 |
| 独立性证明 | 程序规则 + 人工审核 | 用户提供六字段审核记录 |
| 定级 | **程序** | **程序**（同一套） |
| 可否达 E3/E4 | 可以（需 key + 材料达标） | **可以**（不需要 key，材料达标即可） |
| LLM 调用 | 1–2 次 | 0 次（角度建议可留空） |
| HTTP 请求 | ≤16 次 | 0–16 次（取决于是否给 URL） |

### 2.3 自动模式的降级语义

没有可用 API Key 或 Provider 失败时：

| 要求 | 实现 |
|---|---|
| 不执行自动 Claim 拆分 | `claim_extractor` 直接返回空集，不调用模型 |
| 不使用虚构或空缺数据替代 | 不得生成占位 claim、不得用标题冒充 claim |
| 输出明确降级状态 | `claim_split_degraded = true`，`degraded[]` 写明 `no_provider` / `parse_error` / `timeout` |
| 不允许未经验证的模型结果进入定级 | 模型输出必须过三道闸；未过闸的一律丢弃，不进入 `claims[]` |

自动模式无 key 时的结果：`claims = []` → `gate = BLOCK` → 报告仍输出，提示改用人工结构化模式。**不出现任何 E3/E4。**

### 2.4 人工结构化输入格式

```json
{
  "schema_version": "tv-manual-1",
  "topic": {
    "title": "英超 SCR 新规对某俱乐部的影响",
    "source_url": "https://...",
    "as_of": "2026-11-09"
  },
  "sources": [
    {
      "record_id": "r1",
      "url": "https://www.premierleague.com/news/...",
      "publisher_id": "premierleague.com",
      "fetch_status": "manual_paste",
      "raw_text": "……原文全文……",
      "raw_text_sha256": "…",
      "published": "2026-11-08T10:00:00Z"
    }
  ],
  "claims": [
    {
      "claim_id": "c1",
      "claim_text": "英超将 SCR 上限设为……",
      "claim_evidence_model": "FACT_ABOUT_WORLD",
      "elements": [
        {"element_id": "e1", "element_type": "ACTION", "value": "设定上限", "is_material": true},
        {"element_id": "e2", "element_type": "AMOUNT", "value": "1.2 亿英镑", "is_material": true}
      ]
    }
  ],
  "evidences": [
    {
      "ue_id": "u1",
      "record_id": "r1",
      "span": "原文中被引用的连续片段",
      "span_offset": [1024, 1088]
    }
  ],
  "links": [
    {
      "claim_id": "c1",
      "ue_id": "u1",
      "record_id": "r1",
      "supported_element_ids": ["e2"],
      "support_type": "direct"
    }
  ],
  "relations": [
    {
      "type": "MUST_LINK",
      "relation_code": "ML-1",
      "from": "o1",
      "to": "o2",
      "element_ids": [],
      "review": null
    }
  ],
  "independence_proofs": [
    {
      "object_type": "REPORTING_ACQUISITION",
      "subject_id": "o1",
      "status": "HUMAN_VERIFIED",
      "reviewer": "…",
      "reviewed_at": "2026-11-09T10:00:00+08:00",
      "reason": "…",
      "materials": ["https://..."],
      "claim_ids": ["c1"],
      "conclusion": "该报道为独立采访，未采用通稿"
    }
  ]
}
```

### 2.5 人工输入校验规则（V-1 至 V-10，全部 fail-closed）

| # | 规则 | 失败处理 |
|---|---|---|
| **V-1** | `span` 必须是 `raw_text` 中的**严格子串**（逐字符连续匹配；**不做**空白、标点或大小写归一化） | 缺失或不匹配 → 拒绝该 link，记 `rejected_items[]`，**不得降级为无 span 的 link**；该约束在人工层、模型层、图校验层、存储层四处同时强制（见 §2.5.1） |
| **V-2** | 若给 `span_offset`，必须与子串实际位置一致 | 拒绝该 link |
| **V-3** | `supported_element_ids` 必须全部存在于该 claim 的 `elements` | 拒绝该 link |
| **V-4** | `ue.record_id`、`link.ue_id`、`link.claim_id` 必须存在 | 拒绝该条目 |
| **V-5** | `publisher_id` 必须过 `normalize_publisher()`，未命中 → `unknown:{host}` | 不拒绝，降级标注 |
| **V-6** | `HUMAN_VERIFIED` 必须六字段齐全（`reviewer` / `reviewed_at` / `reason` / `materials` / `claim_ids` / `conclusion`） | 缺任一 → **回退为 `UNVERIFIED`**（冻结设计 §0.3），保留 Proof / Relation 与已提交材料，记 `warnings[]`（含原提交状态、回退结果与 `proof_id` / `relation_id`）；不拒绝整份输入 |
| **V-7** | `as_of` 必须 ≥ 所有 `published` | 拒绝未来日期的证据 |
| **V-8** | **禁止输入 `claim_level` / `element_level` / `gate` / `publishable_subset`** | 出现即拒绝整个文件并报错退出 |
| **V-9** | `relations[].element_ids` 中的 ID 必须存在 | 拒绝该关系 |
| **V-10** | 任一校验失败 → 该条目不进入计算，报告继续生成但 `gate = BLOCK` | 不静默丢弃，全部写入 `rejected_items[]` |

**V-8 是核心约束**：人工模式只能提供**材料**，不能提供**结论**。等级永远由程序按 V2.1.2.2 决策表计算。这是「人工结构化模式不降低核验标准」的保证。

### 2.5.1 V-1 的全路径强制点

`supporting_evidence_span` 是 link 唯一的原文锚点。只在人工输入层校验不够——任何其它写入路径都能绕过，因此四个入口同时强制：

| 层 | 入口 | 强制内容 |
|---|---|---|
| 人工层 | `manual_input._build_links` | `_find_span()` 严格子串 + `span_offset` 一致性；缺失/不匹配即 `_Reject` |
| 模型层 | `ClaimEvidenceLink.__post_init__` | span 必须是**非空、非纯空白**字符串；任何状态都不允许缺失（本层没有 `Record` 上下文，**不假装**完成原文匹配） |
| 图校验层 | `TopicGraph.add_link` / `TopicGraph.validate` | 取到 `Record` 后逐字符判定 `span in raw_text`；`add_link` 拒绝即不入字典；`validate` 对**每一个** link 执行，不允许用空值短路 |
| 存储层 | `Store.append_graph` / `Store.load_graph` | 写入前先 `graph.validate()`（失败则不开启事务、零部分写入）；回读后无条件 `graph.validate()`，`verify_edges=False` 只能跳过边表核对，不能跳过图模型校验 |

`TopicGraph.from_dict` 在反序列化后同样立即 `validate()`，避免「构造成功、使用时报错」的中间态。

### 2.5.2 Proof 身份规则

`proof_id` 只由**身份字段**生成，状态字段不参与：

```
stable_id("pf", object_type, subject_id, material_url or "", detail or "")
```

- **参与**：`object_type` / `subject_id` / `material_url` / `detail`（足以区分证明材料）
- **不参与**：`status` / `review` / `created_at`（状态变化不得改变身份）
- 显式提供的 `proof_id` 一律保留
- `TopicGraph.add_proof`：同 ID 同内容幂等；同 ID 不同内容抛 `ModelValidationError`，**绝不静默覆盖**

持久化边界：冻结设计未定义「已入库 Proof 的状态变更流程」，因此存储层保持追加式——同一 `proof_id` 的新状态写入会被 `_insert_entity` 以「已存在且内容不同」拒绝。状态升级需在入库前完成，入库后只能追加 `review_records` 审计记录。

### 2.5.3 Proof 身份与版本链的最终实现口径（E-1 ~ E-4）

以下四条为 T1 最终裁决的落地口径，实现与测试都以本节为准。

**E-1 重复导入幂等性（内存层与 SQLite 层同规则）**

- `models._VOLATILE_PROOF_FIELDS = frozenset({"created_at"})`，与 `storage._VOLATILE_FIELDS` 对齐；**只**忽略 `created_at`。
- `_proof_content_key(proof)` 按字段名排序生成 `tuple[tuple[str, Any], ...]`，是稳定且与声明顺序无关的内容表示。
- `TopicGraph.add_proof`：同 ID 且内容键相同 → 幂等返回，**保留先到者的 `created_at`，不替换原记录**；内容键不同 → `ModelValidationError`。
- 因此 `status` / `review` / `material_url` / `detail` / `superseded_by` 任一不同都必须拒绝，不得因忽略 `created_at` 而放过。
- `Store.append_graph` 走 `_insert_entity` 的 signature 比较，两层判定一致：重复导入返回 `inserted=0` 且首条 `created_at` 不变。

**E-2 `material_url` / `detail` 规范化**

- `manual_input._normalize_optional_text()`：`None` → `None`；字符串首尾 `strip()`；`strip()` 后为空 → `None`；内部内容原样保留。
- **不做** URL 大小写、协议、路径、query 归一化，也不压缩内部空白。
- 规范化必须先于自动 ID 计算、对象构造、保存与比较——ID 与最终存储值同源，否则会出现「ID 指向规范化前的值、对象存规范化后的值」的分裂。

**E-3 身份字段缺失时强制显式 ID**

- `material_url` 与 `detail` 规范化后**同时为空**且未提供 `proof_id` → `_Reject`，记入 `rejected_items[]`，错误信息须点明「必须显式提供 `proof_id`（或提供 `material_url` / `detail`）」。
- 至少一个字段有效 → 允许按 §2.5.2 公式自动生成。
- 不得用随机数、当前时间、数组下标或提交顺序替代身份字段。
- 显式 `proof_id` 仍须通过 `validate_id`。

**E-4 `superseded_by` 不得悬空，版本更新须事务化**

- `Store.mark_superseded`：`old_id` 与 `by_id` 必须都已存在于同一实体表，且不得相同；否则 `StorageError`，**不写入**任何列。
- `Store.append_and_supersede(table, new_id, payload, old_id)`：同一事务内 `_require_row(old)` → `_insert_entity(new)` → `_mark_superseded_inner`，任一步失败整体回滚，不产生「新版已写但旧版未标记」或「旧版已标记但新版不存在」的中间态。
- `_align_primary_key`：`payload` 内的主键必须与 `new_id` 一致；缺失则补写，冲突则拒绝——否则行主键与 payload 身份分离，`load_graph` 重建时会出现「字典键 ≠ 对象 ID」的静默错乱。
- 重复标记同一目标幂等；改写成不同目标拒绝。仅 `_ENTITY_TABLES` 中 `allow_supersede=True` 的表可参与版本链。

**不变的生命周期边界**：`proof_id` 不随 `status` 改变；已持久化 Proof 不得通过同 ID 覆盖更新状态；`review_records` 只追加、不被自动解释为 `HUMAN_VERIFIED`；本次**未**新增任何 Proof 状态升级机制。

### 2.6 人工模式能否达到 E3/E4

**能。** 前提是材料本身满足条件，且程序计算通过：

| 等级 | 人工模式下需要什么 |
|---|---|
| E1 | 1 个来源 + 可核验 span |
| E2 | ≥2 来源，但独立性或细节不足（含 `UNRESOLVED_RELATION` 情形） |
| E3 | ≥2 个 `underlying_evidence_independence = DOCUMENTED` 或 `HUMAN_VERIFIED` 的根组，要素覆盖达标 |
| E4 | 官方原始材料（`fetch_status=ok` 或 `manual_paste` + 内容哈希）+ 独立来源互证 + `element_coverage` 达标 |

**没有 API Key 不得自动禁止人工结构化核验达到 E3/E4。** 代码层强制：`levels.py` 的定级函数**不读取**任何 provider 状态字段。`no_provider` 只影响 `claim_extractor`，不影响 `levels`。

### 2.7 非必要功能可留空

模型角度建议（第 2 次 LLM 调用）在人工模式下：

- 默认跳过；
- 若用户提供 `angle_suggestions`，原样写入报告并标 `source: user`；
- 留空不影响任何定级、计数、闸门。

### 2.8 `ai_provider.py` 零改动

两种模式均**不修改** `ai_provider.py`。自动模式通过 `TopicVerifierAIAdapter` 调用（见 §3.2），人工模式完全不调用。

---

## 3. 仓库只读审计结论（继承 V1，仅列结论与修正）

### 3.1 `evidence.py` 复用矩阵（16 函数）

| # | 函数 | 行号 | 判定 | 关键理由 |
|---|---|---|---|---|
| 1 | `classify_source` | 164 | ✅ 直接复用 | 纯函数，六分类字符串 |
| 2 | `extract_domain` | 132 | ⚠️ 包装后复用 | `_MULTI_LABEL_SUFFIXES` 仅 7 项，`sport.example.co.za` → `"co.za"`；须过公共后缀校验 |
| 3 | `canonical_url` | 184 | ✅ 直接复用 | 去 query/anchor/尾斜杠 |
| 4 | `title_fingerprint` | 206 | ✅ 直接复用 | 剥离 ` - 媒体名` |
| 5 | `source_id_for` | 124 | ✅ 直接复用 | sha1 派生，模型不可伪造 |
| 6 | `build_records` | 744 | ⚠️ 有条件复用 | 丢弃 `published`、截断 title 200 / desc 400、可能误判财务文本为「非足球」；**只作 `query_anchor`** |
| 7 | `_key_numbers` | 727 | ❌ 不得复用 | `£40m`/`€40m` 碰撞，`40 million`/`40m` 不匹配，赛季年份被当金额 |
| 8 | `event_subjects` | 548 | ✅ 窄用途 | 仅 `conflict_candidate_key` 与要素候选；中文召回弱 |
| 9 | `primary_event_type` | 533 | ⚠️ 须容错 | 可能返回 `None`，不得参与比较 |
| 10 | `shared_key_facts` | 885 | ⚠️ 降为辅助 | 不足以判 E4 |
| 11 | `same_event` | 913 | ⚠️ 仅判相关性 | **禁止用于冲突检测**（:945-947 把数字不同判为不同事件） |
| 12 | `filter_related` | 969 | ⚠️ 包装后复用 | 事件级，需外层按要素再过滤 |
| 13 | `_report_similarity` | 1005 | ✅ 直接复用 | 阈值 0.80，用于 origin 聚类 |
| 14 | `independent_sources` | 1026 | ❌ 不得直接调用 | `trusted` 默认 `True`（:1091-1092），与「独立性默认不成立」方向相反 |
| 15 | `official_confirmation_ok` | 952 | ⚠️ 仅 E4 必要条件之一 | 不能单独授予 E4 |
| 16 | `detect_conflict` | 1168 | ⚠️ 并联使用 | 只处理立场冲突，数值/日期/口径需自建 |

**汇总**：直接复用 6 个，包装后复用 7 个，独立实现 3 个。`evidence.py` **全程只读**。

**语义警告**：`independent_sources().trusted`（默认 `True`）与 V2.1.2.2 的 `independence_status`（默认 `UNVERIFIED`）是两回事，不得改名复用。这条必须写进 `source_graph.py` 顶部注释。

### 3.2 `ai_provider.py`（实测）

| 项 | 实测值 | 结论 |
|---|---|---|
| 顶层导入 | 仅 `datetime/json/os/re/time/concurrent.futures` | 无 `google-genai` 也能 import ✅ |
| `AIRouter({})` | 构造成功，`state = {}` | 内存态可行 ✅ |
| `provider_order()` | `['deepseek']` | Gemini 未启用 ✅ |
| `deepseek.enabled` | `False`（本机无 key） | 必须降级 ⚠️ |
| 未知 task 兜底 | `1200` | 实测确认 ✅ |

参数链：`:799` 公开入口 → `:843` `getattr(provider, task)` → `:373` 接收任意 task → `:378` 显式 `max_tokens` 优先 → `:464` 非 dict 即 `PARSE_ERROR`。

**三条硬约束**：
1. 必须返回 JSON **对象**（顶层数组会被 `:464` 拒绝）。
2. 必须显式传 `max_tokens`（1200 兜底会截断 12 条 claim 的 JSON）。
3. 无 key 时 `NO_PROVIDER` → `claim_split_degraded=true`，**禁止任何 E3/E4**。

`temperature=0.2` 硬编码（`:385`）→ 可复现性靠 `as_of` + 证据快照，不靠模型确定性。

### 3.3 `bot.py`（只读，不 import）

`_emergency_google_news_fetch()` 实际依赖 `_SUMMARY_EMERGENCY_QUERIES` / `_parse_feed_items`（~45 行）/ `_clean_text` / `_filter_items_by_sport` / `_dedupe_items` / `feeds` 模块，约 **50 行 + 4 个依赖**。

结论：**独立实现 `acquisition.py`**，不 import `bot.py`（避免带入 Telegram / state / 审核链路副作用）。

### 3.4 环境（实测）

| 项 | 实测 | 影响 |
|---|---|---|
| Python | **3.13.14** | 可用 `dataclasses` / `match` / 新类型标注 |
| `requests` | **2.34.2 已安装** | 抓取可用 |
| `google-genai` | 本机未安装 | 懒加载，不影响 import |
| `bs4` / `lxml` / `readability` / `trafilatura` | **均未安装** | 无成熟正文抽取 |
| `pdftotext` | **不存在** | 无 PDF 文本提取 |
| stdlib `html.parser` | 可用 | 唯一可用 HTML 解析能力 |
| stdlib `sqlite3` | 可用 | 备选存储（本版不用） |

### 3.5 仓库状态（只读，未 fetch）

| 项 | 值 |
|---|---|
| 当前分支 | `feat/v1.0-review-privacy` |
| HEAD | `ddadd13 fix(security): fail closed on malformed review state` |
| `HEAD..origin/main` | **146 个提交** |
| `origin/main..HEAD` | **0**（HEAD 是祖先） |
| 本地 `origin/main` 引用 | `d7e03d0`（可能已过期） |

---

## 4. HTML / PDF 抽取：T2 硬门槛

### 4.1 为什么是硬门槛

`supporting_evidence_span` 是整个设计的输入。抽不到 span → 要素级 link 建不起来 → `by_element` 全 0 → claim 落 E0。**规则再精细，没有原文可引就是空的。**

V1 计划把这条写成「风险 B-2」，力度不够。本版升级为 **T2 验收门槛**：不达标就停。

### 4.2 HTML 抽取实测协议

| 项 | 要求 |
|---|---|
| 样本量 | **20 个真实新闻网页** |
| 样本构成 | 英超/足球媒体报道为主，覆盖至少 6 个不同 publisher；含 2 个已知登录墙页、1 个 JS 渲染页作为反例 |
| 通过线 | **≥16 个成功提取可核验正文**（80%） |
| 官方样本 | **5 个官方网页**（premierleague.com / 英足总 / 俱乐部官网 / 监管机构 / 法院公告页） |
| 官方通过线 | **≥4 个成功提取可核验正文**（80%） |

**「成功」的定义（三条全满足）**：

1. HTTP 200 且 `content-type` 含 `text/html`；
2. 抽出的正文 ≥ **500 字符**，且至少含 **3 个自然段**（≥40 字符的块）；
3. 能从中定位至少 **1 段 ≥80 字符的连续原文片段**，且该片段在**去标签后的原始文本**中可作为子串找到（即 `supporting_evidence_span` 可生成且可回溯）。

**只拿到 HTML 不算成功。** 这条是本节的核心：验收的是「可核验」，不是「可下载」。

### 4.3 PDF 实测协议

| 项 | 要求 |
|---|---|
| 样本 | 5 类官方 PDF：联赛手册/规则、SCR 类财务规则、俱乐部财报、法院判决书、监管公告 |
| 现状预期 | **全部无法解析**（无 `pdftotext`、无 PDF 库） |
| 失败标记 | `fetch_status = "PARSER_UNAVAILABLE"` |
| 必须记录 | `url` / `content_type` / `content_length` / `sha256` / `detected_format` |
| 必须提供 | 人工粘贴入口：原文文本 + 页码 + 条款/段落位置 |
| 禁止 | 不授予未验证的 E3/E4；不把解析失败伪装成「没有证据」 |

### 4.4 状态命名调整

V1 用 `unsupported_format` 统一表示格式问题。本版拆分：

| 状态 | 含义 | 触发 |
|---|---|---|
| `PARSER_UNAVAILABLE` | 格式可识别（PDF 等），但本机无解析器 | PDF 魔数 / 非 HTML 可识别文档 |
| `unsupported_format` | 格式本身不支持（图片、视频、二进制） | `content-type` 不在白名单 |

区分理由：前者是**能力缺失**（可通过装依赖或人工粘贴解决），后者是**格式不适配**（无法解决）。报告里两者对用户的提示不同。

### 4.5 依赖申请流程

| 情形 | 动作 |
|---|---|
| 第一轮 | **不新增任何依赖**。只用 `requests` + 标准库 |
| HTML 未达 80% 门槛 | 提交 `trafilatura` 引入申请（纯 Python，约 15MB，无二进制依赖），附实测数据 |
| PDF 成为必要阻塞 | 提交轻量解析工具比较（`pypdf` / `pdfminer.six` / 外部 `pdftotext`）及依赖申请 |
| 任何情形 | **未经单独批准，不得安装** |

### 4.6 T2 停止条件

| 条件 | 后果 |
|---|---|
| HTML 未达 80% 门槛 | **暂停完整自动化流程开发**，先解决抽取能力；T3 不得开始 |
| PDF 无解析能力 | **不停止**，可继续开发人工补充路径；但**不得声称自动 PDF 核验已完成**，报告必须标 `capability_limited: ["pdf_parsing"]` |

HTML 是硬停，PDF 是软限。区别在于：没有 HTML 抽取，整个自动化链条断在第一步；没有 PDF 解析，还能靠人工粘贴走通。

---

## 5. T1–T6 实施顺序与阶段任务

### 5.0 总览

| 阶段 | 名称 | 核心产出 | 是否依赖 API Key | 通过后才能进入 |
|---|---|---|---|---|
| **T1** | 输入与数据模型 | `Report` 骨架 + 稳定 ID + 两种输入入口 | 否 | T2 |
| **T2** | 证据获取与 HTML/PDF 抽取验证 | `Record[]` + 抽取率实测报告 | 否 | T3（HTML 门槛） |
| **T3** | Claim/Element 拆分与证据关联 | `Claim[]` + `Element[]` + `ElementEvidenceLink[]` | 自动模式需要 | T4 |
| **T4** | 来源关系、独立性证明、多对多证据关系 | `ReportingOrigin[]` + `UnderlyingEvidence[]` + `Relation[]` | 否 | T5（P5 门槛） |
| **T5** | 事实要素核验、冲突处理、E0–E4 定级 | `ElementLevel[]` + `ConflictRecord[]` + 计数 | 否 | T6（复算门槛） |
| **T6** | 报告、`publishable_subset`、发布闸门 | `report.json` + `report.md` + `gate` | 否 | MVP |

**注意**：T4/T5/T6 均**不依赖 API Key**。这是 §2 人工模式带来的直接收益——没有 key 也能把核心逻辑开发和验证完。

---

### T1　输入与数据模型

| 项 | 内容 |
|---|---|
| **目标** | 两种输入模式跑通；九类数据结构建立；ID 稳定；`LEVEL_ORDER` 与 `NOT_VERIFIABLE` 语义固化 |
| **预计修改文件** | 新增 `tools/topic_verifier/__init__.py`、`models.py`、`input_handler.py`、`manual_input.py`、`ai_adapter.py`；测试 `test_models.py`、`test_input.py`、`test_manual_input.py`、`test_modes.py` |
| **前置条件** | 无。不需要 API Key，不需要网络 |
| **测试用例** | 自动输入 5 种（标题 / URL / 描述 / 调查问题 / 组合）各 2 例 = 10；人工输入 V-1–V-10 共 14；模式判定 8；模型层 10 |
| **验收标准** | ① 所有输入能产出空 `Report` 骨架；② 任一输入失败不影响其余；③ `AIRouter({})` 不写任何文件（断言 `state.json` mtime 不变）；④ `LEVEL_ORDER` 是唯一等级比较入口（grep 无第二处）；⑤ `NOT_VERIFIABLE` 不在 `LEVEL_ORDER` 中；⑥ 人工输入含 `claim_level`/`gate` 字段时拒绝整个文件（V-8） |
| **失败停止条件** | 若 `AIRouter({})` 意外写盘 → 停止，重新评估适配层；若 `models.py` 出现循环依赖 → 停止，先重构分层 |
| **对现有生产系统影响** | **零**。全部新文件，不 import `bot.py`，不读写 `state.json`，不改 `requirements.txt` |

---

### T2　证据获取与 HTML/PDF 抽取验证

| 项 | 内容 |
|---|---|
| **目标** | 程序侧检索与获取跑通；**HTML 抽取率达到 80% 门槛**；PDF 失败状态显式化；提供人工粘贴入口 |
| **预计修改文件** | 新增 `acquisition.py`、`publisher_registry.py`、`output_store.py`；测试 `test_acquisition.py`、`test_extraction_gate.py`、`test_publisher.py`、`test_degradation.py` |
| **前置条件** | T1 通过；需网络访问（只读 GET） |
| **测试用例** | 抓取降级 14；publisher 10；抽取门槛 10（20 新闻 + 5 官方 + 5 PDF 实测，含 2 登录墙 + 1 JS 渲染反例）；降级 12 |
| **验收标准** | ① **20 个真实新闻页 ≥16 个通过三条「成功」定义**；② **5 个官方页 ≥4 个通过**；③ PDF 返回 `PARSER_UNAVAILABLE` 且**不产生正文**；④ 403 → `fetch_blocked`；⑤ 超时 → `timeout`；⑥ 正文 <300 字符 → `extract_partial`；⑦ `sport.example.co.za` → `unknown:*` 而非 `co.za`；⑧ 实测结果写入 `docs/reports/T2_EXTRACTION_BASELINE.md`（含每个 URL 的判定） |
| **失败停止条件** | **HTML 未达 80% → 停止，T3 不得开始**，先提交 `trafilatura` 申请或改进自写抽取器；PDF 失败**不停止**，但必须完成人工粘贴入口 |
| **对现有生产系统影响** | **零**。只读 HTTP GET；不写 `state.json`；`output_store.py` 只写 `tools/topic_verifier/output/`；不修改 `requirements.txt` |

**这一阶段的产出不只是代码，还包括一份实测基线报告。** 没有数据支撑的「能抽」不算通过。

---

### T3　Claim/Element 拆分与证据关联

| 项 | 内容 |
|---|---|
| **目标** | 模型只提候选，程序决定结构合法性；`FACT_ABOUT_STATEMENT` 双单元拆分落地；人工模式跳过模型直连校验 |
| **预计修改文件** | 新增 `claim_extractor.py`；测试 `test_claims.py`（扩） |
| **前置条件** | T2 通过；**自动模式需 `DEEPSEEK_API_KEY`；人工模式不需要** |
| **测试用例** | 三道闸各 4 例（`origin_span` 子串 / 数字溯源 / 类型降级）= 12；Q6 双单元拆分 3；人工模式 claim 校验 2 |
| **验收标准** | ① 编造 span 100% 丢弃；② 模糊限定词 100% 降级为 `inference`；③ `ACTION`/`AMOUNT`/`TERM` 必须各有独立要素，缺失则拒绝该 claim；④ `FACT_ABOUT_STATEMENT` 100% 拆为两个单元，且两单元无等级赋值边；⑤ 无 key 时 `claims=[]` + `claim_split_degraded=true`，不产生占位 claim；⑥ 人工模式 claim 不经模型，直接进入校验 |
| **失败停止条件** | 自动模式拆分稳定率 <70%（同输入 5 次跑，要素集合差异 >2 项）→ **暂停自动拆分**，调整提示词策略；**人工路径不受影响，可继续 T4** |
| **对现有生产系统影响** | **零**。只通过 `TopicVerifierAIAdapter` 调用 `ai_provider`，`state={}` 内存态，不落盘；不改 `ai_provider.py` |

---

### T4　来源关系、独立性证明、多对多证据关系

| 项 | 内容 |
|---|---|
| **目标** | **整个模块的核心**。图结构连通分量、三类关系、四态证明、多对多、根组计算 |
| **预计修改文件** | 新增 `source_graph.py`、`evidence_linker.py`、`independence.py`、`amount.py`；测试 `test_links.py`、`test_origins.py`、`test_evidences.py`、`test_relations.py`、`test_independence.py`、`test_paths.py` |
| **前置条件** | T3 通过（自动或人工任一路径） |
| **测试用例** | P1–P7（7）；S1–S7（7）；I1–I6（6）；U1–U5（5）；A/B/C + D1–D5（8）；DP-1–DP-4（4）；N-T3；边序不变性 |
| **验收标准** | ① **P5：边序打乱 10 次，输出字节级一致**；② I1 为 `ue=2 / 根组=1 / independent=1`；③ I5 为 `ue=1`；④ `SHARES_SOURCE` 不产生 A–C 关系；⑤ 冲突分量内有 `CANNOT_LINK` 时整分量冻结（`auto_merged=false`）；⑥ `POSSIBLE_LINK` 不在 underlying 层默认合并；⑦ `CONTRADICTS` 自动生成时 `element_ids` 非空，否则拒绝（Q3） |
| **失败停止条件** | **P5 不过即停止**。顺序无关性是整套设计的地基，不过就不能往下做来源计数 |
| **对现有生产系统影响** | **零**。纯内存计算 + 只读调用 `evidence.py` 的 6 个纯函数 |

**这一阶段是全项目优先级最高的部分。** 它错了，后面所有等级都不可信。

---

### T5　事实要素核验、冲突处理、E0–E4 定级

| 项 | 内容 |
|---|---|
| **目标** | 要素级四计数、Q1 冲突四概念、`min(material)`、`publishable_subset`、六项专项检查 |
| **预计修改文件** | 新增 `element_verifier.py`、`levels.py`；测试 `test_elements.py`、`test_conflicts.py`、`test_levels.py`、`test_counters.py` |
| **前置条件** | T4 通过 |
| **测试用例** | X-1–X-10（10）；E4-1–E4-6（6）；C1–C11（11）；T-1–T-8（8）；J-1–J-5（5）；M1–M9 + N1–N17（26）；Q1 四概念（4）；Q2 要素级不变量（3）；Q4 等级序（2）；Q5 空集（2） |
| **验收标准** | ① **10 条样本按 `level_reasons` 手工复算，等级 100% 一致**；② X-7 断言 `by_element[e2]==1`；③ `claim_level == min_level(material)`，全 `NOT_VERIFIABLE` 时返回 `NOT_VERIFIABLE` 而非 E0；④ M8-a / M8-b 逐要素成立；⑤ `hard_conflict ∧ CONFLICT_UNRESOLVED` 才给 E0；⑥ `AMOUNT_SEMANTICS_DIFF` / `TIME_PROGRESSION` 不触发 E0；⑦ 冲突只作用于 `scope_element_ids`；⑧ `publishable_subset=[]` → `reduced_claim_text=null` |
| **失败停止条件** | **手工复算出现任一条不一致 → 停止，不得进入 T6**。说明定级里还有隐藏判断或模型参与 |
| **对现有生产系统影响** | **零**。纯计算模块，无 I/O |

---

### T6　报告、`publishable_subset`、发布闸门

| 项 | 内容 |
|---|---|
| **目标** | JSON + Markdown 双输出；三档闸门；两个窄例外不叠加；降级状态与能力限制显式输出 |
| **预计修改文件** | 新增 `gate.py`、`report.py`、`cli.py`；测试 `test_gate.py`、`test_report.py`、`test_determinism.py` |
| **前置条件** | T5 通过（复算 100% 一致） |
| **测试用例** | X1–X4（4）；S-STATEMENT-1–3（3）；Q3 Claim 级关系不参与定级（2）；Q5 空集三字段联动（2）；报告完整性 6；确定性 3 |
| **验收标准** | ① `reduced_claim_text` 不含任何 `blocking_elements` 的 `value`；② 两个窄例外不叠加，取更严格者；③ 同输入两次输出字节级一致（除 `as_of` 与耗时）；④ `publishable_subset=[]` 时三字段同时联动（Q5）；⑤ `capability_limited` 与 `degraded` 必须显式出现在报告中；⑥ `rejected_items[]` 必须输出，不得静默丢弃 |
| **失败停止条件** | 若 `reduced_claim_text` 出现被剔除要素的内容 → **停止，这是安全红线** |
| **对现有生产系统影响** | **零**。只写 `tools/topic_verifier/output/`，不接 Telegram / cron / 早报链路 |

---

## 6. 最终文件计划

### 6.1 重新核查的结论

V1 计划表格列了 16 个源码文件，但标题写「19 个源码」，数字不一致。本次逐项核查后确定 **18 个源码文件**，变化如下：

| 变化 | 文件 | 理由 |
|---|---|---|
| **新增** | `manual_input.py` | §2 人工结构化模式的解析与 V-1–V-10 校验，逻辑量约 280 行，塞进 `input_handler.py` 会让单文件职责混杂 |
| **新增** | `output_store.py` | 追加式历史目录、原子写、`raw/` 快照。放 `report.py` 会让「渲染」与「持久化」耦合，且 `as_of` 分目录逻辑被 T2 也需要 |
| **删除** | 无 | — |
| **明确不建** | `degradation.py` | 降级状态是枚举（`models.py`）+ 设置点（`acquisition.py`）+ 渲染（`report.py`），独立成文件只会造成三处重复 |
| **明确不建** | `conflict.py` | Q1 的冲突判定与要素计数共用同一份证据集，拆开会产生重复遍历和状态同步问题 |
| **明确不建** | `rss.py` | RSS 解析约 40 行，属 `acquisition.py` 内部职责 |

### 6.2 源码文件清单（18 个）

| # | 路径 | 职责 | 预估行数 | 阶段 | 对应测试 |
|---|---|---|---|---|---|
| 1 | `tools/topic_verifier/__init__.py` | 包入口、版本号、`__all__` | 10 | T1 | — |
| 2 | `models.py` | 九类 dataclass、枚举、`LEVEL_ORDER`、`min_level()`、不变量校验 | 420 | T1 | `test_models.py` |
| 3 | `input_handler.py` | 自动模式输入（标题/URL/描述/调查问题）+ `as_of` 解析 + 失败状态 | 220 | T1 | `test_input.py` |
| 4 | `manual_input.py` | 人工模式 JSON 解析 + V-1–V-10 校验 + `rejected_items[]` | 280 | T1 | `test_manual_input.py` |
| 5 | `ai_adapter.py` | `TopicVerifierAIAdapter`：task 透传、显式 `max_tokens`、JSON 对象校验、`NO_PROVIDER` 降级 | 150 | T1 | `test_ai_adapter.py` |
| 6 | `acquisition.py` | HTTP 抓取、Google News RSS、正文抽取（`html.parser`）、状态机、PDF 检测 | 380 | T2 | `test_acquisition.py`、`test_extraction_gate.py` |
| 7 | `publisher_registry.py` | `PUBLISHER_ALIAS_REGISTRY`、公共后缀校验、`normalize_publisher()` | 200 | T2 | `test_publisher.py` |
| 8 | `output_store.py` | `output/<as_of>/<slug>/` 目录、原子写、追加不覆盖、`raw/` 快照 | 90 | T2 | `test_report.py`、`test_degradation.py` |
| 9 | `claim_extractor.py` | 模型候选 + 三道闸 + Q6 双单元拆分 + `claim_evidence_model` 反查 | 320 | T3 | `test_claims.py` |
| 10 | `source_graph.py` | origin 聚类、ML/PL/CL 判定、连通分量、冲突分量冻结、`relations[]` | 480 | T4 | `test_links.py`、`test_origins.py` |
| 11 | `evidence_linker.py` | `UnderlyingEvidence` 抽取、要素级 link、根组计算、`CONTRADICTS` 生成 | 300 | T4 | `test_evidences.py`、`test_relations.py` |
| 12 | `independence.py` | 四态 × 四类证明对象状态机、`R-RA*` / `R-UE*` 规则引擎 | 300 | T4 | `test_independence.py`、`test_paths.py` |
| 13 | `amount.py` | `AmountSemantics` 类型化金额抽取与口径比较 | 150 | T4 | `test_conflicts.py` |
| 14 | `element_verifier.py` | 要素级四计数、六项专项检查、Q1 冲突四概念、`HARD_CONFLICT` 判定 | 480 | T5 | `test_elements.py`、`test_conflicts.py`、`test_counters.py` |
| 15 | `levels.py` | E0–E4 决策表、`min_level` over material、`publishable_subset` | 260 | T5 | `test_levels.py` |
| 16 | `gate.py` | 三档闸门、两个窄例外、`reduced_claim_text` 裁剪与校验 | 240 | T6 | `test_gate.py` |
| 17 | `report.py` | JSON + Markdown 渲染、`degraded` / `capability_limited` / `rejected_items` 输出 | 320 | T6 | `test_report.py`、`test_determinism.py` |
| 18 | `cli.py` | `--mode auto\|manual`、参数解析、编排、`--quiet`、退出码 | 200 | T6 | `test_modes.py` |

**合计约 4800 行**（含 docstring 与注释）。

> **文件归属说明（D-1 裁决，2026-11-09）**：T1 已交付 `tools/topic_verifier/storage.py`，其职责是 SQLite 追加式实体存储（`Store`、版本链、追加式守卫），**与上表第 8 行不同**。T2 的输出持久化（`output/` 目录、原子写、`raw/` 快照）独立为 `output_store.py`，两者并存、互不覆盖。T1 的 `storage.py` 文件名与职责不变。

### 6.3 模块调用关系

依赖单向，无环：

```
                               cli.py
                                     │
        ┌────────────┬───────────────┼────────────┬───────────────┐
        ▼            ▼               ▼            ▼               ▼
  input_handler  manual_input  output_store   report.py        gate.py
        │            │               ▲            ▲               ▲
        ▼            │               │            │               │
  acquisition.py     │               │        levels.py           │
        │            │               │            ▲               │
        ▼            │               │            │               │
  claim_extractor ◄──┘               │      element_verifier.py   │
        │                            │            ▲               │
        ▼                            │            │               │
   source_graph.py ──────────────────┴── evidence_linker.py ──────┘
        │                                        │
        │                                        ▼
        │                                independence.py
        │                                        │
        └───────────────┬────────────────────────┘
                        ▼
                    models.py  ◄── ai_adapter.py
                        │                │
                        ▼                ▼
              evidence.py（只读）  ai_provider.py（只读）
                        │
                        ▼
              amount.py / publisher_registry.py（纯工具，被上层调用）
```

**分层规则**：

| 层 | 文件 | 允许依赖 |
|---|---|---|
| L0 基础 | `models.py`、`amount.py`、`publisher_registry.py` | 仅标准库 |
| L1 适配 | `ai_adapter.py`、`output_store.py` | L0 + `ai_provider.py`（只读） |
| L2 输入 | `input_handler.py`、`manual_input.py` | L0 |
| L3 获取 | `acquisition.py` | L0 + `requests` + 标准库 |
| L4 结构 | `claim_extractor.py`、`source_graph.py`、`evidence_linker.py`、`independence.py` | L0–L3 + `evidence.py`（只读） |
| L5 定级 | `element_verifier.py`、`levels.py` | L0–L4 |
| L6 输出 | `gate.py`、`report.py`、`cli.py` | L0–L5 |

禁止反向依赖。`test_models.py` 中有一条断言：`models.py` 的 `import` 行不含任何 `topic_verifier.*` 模块。

### 6.4 与现有仓库文件的依赖关系

| 现有文件 | 依赖方式 | 是否修改 | 说明 |
|---|---|---|---|
| `evidence.py` | `import evidence`，调用 6 个纯函数 | **否** | 全程只读 |
| `ai_provider.py` | 经 `ai_adapter.py` 调用 | **否** | `state={}` 内存态，不落盘 |
| `bot.py` | **不 import** | **否** | 独立实现 `acquisition.py` |
| `state.json` | **不读写** | **否** | 有测试断言 mtime 不变 |
| `requirements.txt` | **不修改** | **否** | 零新增依赖 |
| `tests/run_all.py` | **不修改** | **否** | 用独立 runner |
| `.github/workflows/*` | **不修改** | **否** | 不接 CI |
| 生产目录 `D:\premier-league-bot` | **不访问** | — | 全程在 `D:\yuewei-intelligence-dev` |

**结论：第一版不修改任何既有文件。** 这是刻意设计，不是巧合。

### 6.5 测试文件清单（26 个）

| # | 路径 | 职责 | 用例数 | 阶段 |
|---|---|---|---|---|
| 1 | `tests/topic_verifier/__init__.py` | 包标记 | — | T1 |
| 2 | `tests/topic_verifier/run_tv.py` | **独立 runner**（不改 `tests/run_all.py`） | — | T1 |
| 3 | `tests/topic_verifier/fixtures.py` | 共享 fixture（PA 通稿组、I1 组、判决书组、statement 组） | — | T1 |
| 4 | `test_models.py` | ID 稳定性、时间字段、`LEVEL_ORDER`、`NOT_VERIFIABLE`、不可覆盖、分层断言 | 10 | T1 |
| 5 | `test_input.py` | 五种自动输入 + 失败不吞报告 | 10 | T1 |
| 6 | `test_manual_input.py` | V-1–V-10 逐条 | 14 | T1 |
| 7 | `test_modes.py` | 两模式判定、无 key 行为、模式切换不改变定级 | 8 | T1/T6 |
| 8 | `test_ai_adapter.py` | 未知 task、非法 JSON、顶层数组、超时、无 key | 10 | T1 |
| 9 | `test_acquisition.py` | 抓取降级、PDF、登录墙、超时、超大页 | 14 | T2 |
| 10 | `test_extraction_gate.py` | 20 新闻 + 5 官方 + 5 PDF 实测门槛 | 10 | T2 |
| 11 | `test_publisher.py` | PA-1–PA-4、PS-1–PS-6 | 10 | T2 |
| 12 | `test_claims.py` | 三道闸 + 类型反查 + Q6 双单元 | 14 | T3 |
| 13 | `test_links.py` | P1–P7 + 边序不变性 | 12 | T4 |
| 14 | `test_origins.py` | S1–S7、C5、C6 | 9 | T4 |
| 15 | `test_evidences.py` | I1、I5、U1–U5、N-T3 | 9 | T4 |
| 16 | `test_relations.py` | 五关系 + D1–D5 + X-5/X-5b | 12 | T4 |
| 17 | `test_independence.py` | I2/I3/I4/I6 + 四态 × 四对象 | 12 | T4 |
| 18 | `test_paths.py` | DP-1–DP-4 双路径 | 4 | T4 |
| 19 | `test_elements.py` | X-6–X-10 | 6 | T5 |
| 20 | `test_conflicts.py` | Q1 四概念 + X-1–X-4 + 冲突保留 + 作用域 | 10 | T5 |
| 21 | `test_levels.py` | E4-1–E4-6、C1–C4、T-1–T-8、J-1–J-5、Q4、Q5 | 26 | T5 |
| 22 | `test_counters.py` | M1–M9、N1–N17 参数化 + Q2 要素级不变量 | 28 | T5 |
| 23 | `test_gate.py` | X1–X4、S-STATEMENT-1–3、两例外不叠加、Q3、Q5 | 9 | T6 |
| 24 | `test_report.py` | 报告完整性、`publishable_subset` 不写回、`rejected_items` | 6 | T6 |
| 25 | `test_determinism.py` | 同输入两次字节级一致 | 3 | T6 |
| 26 | `test_degradation.py` | D-1–D-12 降级全场景 | 12 | T2–T6 |

**合计 258 个测试函数**（其中 `test_counters.py` 的 M/N 参数化会展开为更多断言，总计约 290 条断言）。

**分布说明**：T4/T5 承载 137 个（53%），因为核心逻辑在这两层。T1/T2 的 66 个主要是输入与降级，属于防线而非难点。

---

## 7. 测试矩阵

### 7.1 按来源分类（覆盖条目 179 项）

| 类别 | 条目数 | 来源 | 落点 |
|---|---|---|---|
| **继承** | **114** | V2.1.2.2 已有测试 | 见 7.2 |
| **新增** | **11** | V2.1.2.2 §7.2 | X-1–X-10、X-5b |
| **Q 裁决锚点** | **16** | 本次 §1 | Q1:4 / Q2:3 / Q3:2 / Q4:2 / Q5:2 / Q6:3 |
| **回归** | **8** | V1 计划 | R-1–R-8 |
| **降级** | **12** | V1 计划 + 本次扩充 | D-1–D-12 |
| **模式** | **8** | 本次 §2 | M-1–M-8 |
| **抽取门槛** | **10** | 本次 §4 | E-1–E-10 |
| **合计** | **179** | | 映射到 258 个测试函数（一条覆盖条目在多个文件中被不同角度断言） |

### 7.2 继承测试（114 项）

| 组 | 数量 | 测试文件 |
|---|---|---|
| S1–S7 来源组合 | 7 | `test_origins.py` |
| P1–P7 冲突分量 | 7 | `test_links.py` |
| U1–U5 未解决关系 | 5 | `test_evidences.py` |
| I1–I6 独立性 | 6 | `test_evidences.py` / `test_independence.py` |
| C1–C11 计数器/冲突 | 11 | `test_counters.py` / `test_levels.py` |
| E4-1–E4-6 | 6 | `test_levels.py` |
| T-1–T-8 | 8 | `test_levels.py` |
| J-1–J-5 | 5 | `test_levels.py` |
| X1–X4 例外 | 4 | `test_gate.py` |
| DP-1–DP-4 双路径 | 4 | `test_paths.py` |
| S-STATEMENT-1–3 | 3 | `test_gate.py` |
| PA-1–PA-4 / PS-1–PS-6 | 10 | `test_publisher.py` |
| N-T1–N-T4 | 4 | `test_counters.py` |
| A/B/C、D1–D5 | 8 | `test_relations.py` |
| M1–M9、N1–N17 | 26 | `test_counters.py` |
| **小计** | **114** | |

> **勘误**：V1 计划此处写「84 项」，与表格逐项相加不符。本次重新清点为 **114 项**（88 个显式编号 + 26 个 M/N 参数化用例）。

### 7.3 Q 裁决锚点测试（16 项）

| 裁决 | 用例 | 断言 |
|---|---|---|
| **Q1** | Q1-a | `hard_conflict=True ∧ UNRESOLVED` → 要素 E0 + BLOCK |
| | Q1-b | `hard_conflict=True ∧ RESOLVED` → 重算，旧状态进 `conflict_history[]` 且原记录未被删除（`conflicts[]` 不参与 `superseded_by` 版本链，P-3b） |
| | Q1-c | `AMOUNT_SEMANTICS_DIFF` → `hard_conflict=False`，不产生 E0 |
| | Q1-d | 冲突只作用于 `scope_element_ids`，同 claim 其他要素等级不变 |
| **Q2** | Q2-a | `reliable_independent_by_element[e] <= independent_support_by_element[e]` 逐要素成立 |
| | Q2-b | `reliable_independent_by_element[e] <= reliable_source_by_element[e]` 逐要素成立 |
| | Q2-c | `levels.py` 定级函数签名不接受 Claim 级聚合值（类型断言 + 运行时拒绝） |
| **Q3** | Q3-a | 空 `element_ids` 的 `CONTRADICTS` 不改变任何要素等级 |
| | Q3-b | 自动生成路径下空 `element_ids` 被拒绝并记 `relation_rejected[]` |
| **Q4** | Q4-a | `min_level(["E0","NOT_VERIFIABLE"]) == "E0"`，`min_level(["NOT_VERIFIABLE"]) == "NOT_VERIFIABLE"` |
| | Q4-b | `LEVEL_ORDER` 是唯一等级比较入口（源码 grep 无第二处 `E0.*E4` 比较） |
| **Q5** | Q5-a | `publishable_subset=[]` → 三字段同时联动（`[]` / `BLOCK` / `null`） |
| | Q5-b | `reduced_claim_text is not claim.claim_text`（禁止回退原文） |
| **Q6** | Q6-a | `FACT_ABOUT_STATEMENT` 100% 拆为两个单元，`derived_from_claim_id` 双向可查 |
| | Q6-b | 陈述事实单元 E1 → 内容事实单元仍为 E0（无等级传递） |
| | Q6-c | `E1_ATTRIBUTED_STATEMENT` 出现在内容单元 → 拒绝 |

### 7.4 回归测试（8 项）

| # | 断言 | 目的 |
|---|---|---|
| R-1 | `shared_basis` 不存在 | 防 V2.1.2 概念回潮 |
| R-2 | `evidence_origin_count` 不作为字段输出 | 防 V2.1.1 回潮 |
| R-3 | `independence_verified` 不存在 | 防单布尔回潮 |
| R-4 | `SAME_ROOT` 不合并实体 | 防 I1 回退 |
| R-5 | `ML-4` 不写成 `SAME_ROOT` | 防 I5 回退 |
| R-6 | `SHARES_SOURCE` 不进并查集 | 防传递性回潮 |
| R-7 | `same_event()` 不参与冲突检测 | 防结构性漏检 |
| R-8 | 冲突不减少证据条数 | 防反面证据被剔除 |

### 7.5 降级测试（12 项，`test_degradation.py`）

| # | 场景 | 必须的结果 |
|---|---|---|
| D-1 | 自动模式无 `DEEPSEEK_API_KEY` | `claim_split_degraded=true`，`claims=[]`，**禁止任何 E3/E4**，`gate=BLOCK`，提示改用 manual |
| D-2 | 模型返回非法 JSON | 丢弃该次调用，不产生 claim，同上降级 |
| D-3 | 模型返回顶层数组 | `PARSE_ERROR` → 降级，不崩溃 |
| D-4 | 抓取超时 | `fetch_status=timeout`，记录保留，`counted=false` |
| D-5 | PDF 链接 | `PARSER_UNAVAILABLE`，**不产生正文**，提供人工粘贴入口 |
| D-6 | 登录墙 403 | `fetch_blocked`，提示人工粘贴 |
| D-7 | 正文 <300 字符 | `extract_partial`，`supporting_evidence_span` 允许为空 |
| D-8 | 全部抓取失败 | 报告仍输出，`gate=BLOCK`，`degraded` 非空 |
| D-9 | 熔断触发（连续 5xx） | 停止调用，`NO_PROVIDER`，降级 |
| D-10 | 输出目录不可写 | 明确报错退出，**不静默丢弃报告** |
| D-11 | 人工输入 V-1 失败（span 非子串） | 拒绝该 link，记 `rejected_items[]`，`gate=BLOCK`，**不回退为无 span 的 link** |
| D-12 | 人工输入 V-8 失败（含 `claim_level`） | 拒绝整个文件，非零退出码，不生成报告 |

### 7.6 模式测试（8 项，`test_modes.py`）

| # | 场景 | 断言 |
|---|---|---|
| M-1 | 同一组材料分别走 auto / manual | `claim_level`、`element_level`、四计数**完全一致** |
| M-2 | manual 模式无 key | 可产出 E3（材料达标时），无任何降级标记 |
| M-3 | manual 模式无 key | 可产出 E4（官方 HTML + 独立来源互证时） |
| M-4 | auto 模式无 key | `claims=[]`，不产出任何等级 |
| M-5 | manual 模式 `angle_suggestions` 留空 | 报告完整，`gate` 不受影响 |
| M-6 | manual 模式提供 `angle_suggestions` | 标 `source: user`，不参与定级 |
| M-7 | `levels.py` 不读取 provider 状态 | 源码断言：无 `enabled` / `provider` / `NO_PROVIDER` 引用 |
| M-8 | 模式切换不改变 T4/T5/T6 代码路径 | 覆盖率断言：两模式均触达 `source_graph` / `levels` / `gate` |

### 7.7 抽取门槛测试（10 项，`test_extraction_gate.py`）

| # | 场景 | 断言 |
|---|---|---|
| E-1 | 20 个新闻页批量 | 通过数 ≥16 |
| E-2 | 5 个官方页批量 | 通过数 ≥4 |
| E-3 | 单个成功页 | 正文 ≥500 字符 且 ≥3 段 |
| E-4 | 单个成功页 | 可定位 ≥80 字符连续片段，且为去标签原文子串 |
| E-5 | 登录墙页（2 个） | 判为 `fetch_blocked`，**不计入失败**（预期失败） |
| E-6 | JS 渲染页（1 个） | 判为 `extract_partial`，不谎报 `ok` |
| E-7 | 5 类官方 PDF | 全部 `PARSER_UNAVAILABLE`，无正文 |
| E-8 | PDF 失败记录 | 含 `url` / `content_type` / `content_length` / `sha256` / `detected_format` |
| E-9 | PDF 人工粘贴入口 | 可接收原文 + 页码 + 条款位置，并进入 manual 模式 |
| E-10 | 报告输出 | `capability_limited` 含 `pdf_parsing`，`degraded` 非空 |

> `test_extraction_gate.py` 中 E-1/E-2 依赖实时网络，标记为 `slow` + `network`，在 `run_tv.py` 中默认跳过，需 `--include-network` 显式启用。T2 验收时手动执行一次并记录基线。

### 7.8 测试执行策略

| 层 | 命令 | 耗时（估算） | 何时跑 |
|---|---|---|---|
| 快速层 | `python tests/topic_verifier/run_tv.py --fast` | <10 秒 | 每次改动 |
| 完整层（无网络） | `python tests/topic_verifier/run_tv.py` | 30–60 秒 | 每阶段验收 |
| 网络层 | `python tests/topic_verifier/run_tv.py --include-network` | 2–4 分钟 | T2 验收、发布前 |

`run_tv.py` **不修改** `tests/run_all.py`，独立注册、独立退出码。

---

## 8. 资源与成本估算

### 8.1 实测项（已在本机验证，不是估算）

| 项 | 实测值 | 验证方式 |
|---|---|---|
| Python 版本 | **3.13.14** | `python --version` |
| `requests` | **2.34.2 已安装** | `pip list` |
| `google-genai` | **未安装** | `pip list` / `import` 自检 |
| `bs4`/`lxml`/`readability`/`trafilatura` | **均未安装** | `pip list` |
| `pdftotext` | **不存在** | `which pdftotext` |
| `AIRouter({})` 构造 | **成功**，`state={}` | 实际执行 |
| `provider_order` | `['deepseek']` | 实际执行 |
| `deepseek.enabled` | **False**（无 key） | 实际执行 |
| 未知 task `max_tokens` 兜底 | **1200** | 实际执行 |
| 现有测试总数 | **1124 个 `def test_`** | `grep -c` |
| `HEAD..origin/main` | **146** | `git rev-list --count` |

### 8.2 估算项（**未实测，标注为估算**）

#### 单题成本（自动模式）

| 项 | 估算值 | 依据 |
|---|---|---|
| LLM 调用 | **2 次** | claim 拆分 1 次 + 角度建议 1 次 |
| 输入 token | 4–7k | 标题 + 正文（截断 8k 字符 ≈ 2k tokens）+ 证据摘要 |
| 输出 token | 1.5–3k | claims JSON + 角度 |
| HTTP 请求 | **≤16 次** | 1 次 `source_url` + ≤12 次 RSS + ≤3 次官方直连 |
| 峰值内存 | **<200 MB** | 单页上限 2 MB，串行抓取 |
| 磁盘（单题） | 50–200 KB | JSON + Markdown + `raw/` |
| 耗时 | 60–150 秒 | 串行抓取 + 2 次 LLM |

**Q6 影响**：陈述类 claim 拆为两单元，claim 数上升 30–60%（**估算**），输出 token 同比例上升，可能触及 `max_tokens` 上限。已在 `ai_adapter.py` 中设 `max_tokens=3000`（claim 拆分）/ `1200`（角度）。

#### 单题成本（人工结构化模式）

| 项 | 估算值 |
|---|---|
| LLM 调用 | **0 次**（角度建议可留空） |
| 输入 token | 0 |
| HTTP 请求 | **0 次**（全部粘贴）/ ≤16 次（给了 URL 且允许抓取） |
| 峰值内存 | <100 MB |
| 磁盘 | 50–200 KB |
| 耗时 | 3–10 秒（纯计算） |

#### 批量成本（20 题，自动模式）

| 项 | 估算值 |
|---|---|
| LLM 调用 | 40 次 |
| 输入 token | 80–140k |
| 输出 token | 30–60k |
| HTTP 请求 | ≤320 次（串行，约 5–8 分钟） |
| 磁盘 | 1–4 MB |

**不编造单价。** 按当前 DeepSeek 账号实际单价换算。量级上远低于每日早报——本模块不进 cron，只在人工触发时跑。

#### 重试开销（估算）

| 项 | 估算 |
|---|---|
| LLM 重试 | 每次调用最多 2 次重试 → 最坏 6 次/题（正常 2 次） |
| HTTP 重试 | 每 URL 最多 1 次重试 → 最坏 32 次/题（正常 16 次） |
| 最坏耗时 | 正常 150 秒 → 最坏约 300 秒（仍受 180 秒单题超时保护，超时即输出部分结果） |

#### 存储增长（估算）

| 场景 | 占用 |
|---|---|
| 500 题/年 | 25–100 MB |
| `raw/` 占比 | 约 70% |
| 保留策略 | 超 6 个月归档为 `.tar.gz` 或删 `raw/` 保留 `report.json` |

### 8.3 本机适配（Windows 10 / i5-4200M / 8GB / 磁盘有限）

| 措施 | 理由 |
|---|---|
| 串行抓取（不用线程池） | 4 代 i5 双核，并发收益低、内存压力大 |
| 单页上限 2 MB | 防大页面吃内存 |
| 单题超时 180 秒 | 超时即输出已有部分 + `degraded` |
| JSON 不用 SQLite | 数据量小、要人读、可 diff |
| 报告按 `as_of` 分目录 | 便于手动清理 |
| 不常驻、不起服务 | 纯 CLI，跑完退出 |
| 抽取实测分两批跑 | 20 页一次跑完可能 3–5 分钟，分 2 批降低内存峰值 |

---

## 9. 风险与阻塞项

| # | 风险 | 等级 | 影响 | 缓解 |
|---|---|---|---|---|
| **B-1** | 无 PDF 解析能力 | **阻塞（软）** | E4 对 PDF 类官方材料不可达；SCR/财报/判决类选题系统性停 E2 | `PARSER_UNAVAILABLE` + 人工粘贴入口 + manual 模式；报告标 `capability_limited: ["pdf_parsing"]` |
| **B-2** | 无成熟 HTML 抽取库 | **阻塞（硬）** | `supporting_evidence_span` 抽不到 → 要素级 link 建不起来 → `by_element` 全 0 → claim 落 E0 | 自写 `html.parser` 抽取器；**T2 80% 门槛**；未达标即停并申请 `trafilatura` |
| **B-3** | 本机无 `DEEPSEEK_API_KEY` | **中**（已降级） | 自动模式无法实测 T3 | 人工结构化模式可完整验证 T3–T6；key 只在自动模式需要 |
| **B-4** | 模型拆分稳定性 | 中 | 同输入多次跑要素集合不同 → 报告不可复现 | 提示词约束 + 三道闸；稳定率 <70% 暂停自动拆分 |
| **B-5** | 258 个测试函数的开发量 | 中 | T4/T5 工作量大 | 按阶段交付，T4 优先（核心）；`--fast` 层保证日常迭代速度 |
| **B-6** | `temperature=0.2` 不可调 | 低 | 输出非完全确定 | 可复现性靠 `as_of` + 证据快照 |
| **B-7** | 本地 `origin/main` 引用可能过期 | 低 | 建分支可能基于旧提交（落后 146） | 开发前先 `git fetch`（本次不做） |
| **B-8** | `PUBLISHER_ALIAS_REGISTRY` 需人工维护 | 低 | 漏维护导致 publisher 归并错误 | 未命中一律 `unknown:*`，fail-closed |
| **B-9** | 人工模式校验可能被绕过 | 中 | 用户手工填入看似合理但无原文支撑的 span | V-1 强制子串校验 + V-8 禁止输入结论 + `rejected_items[]` 全量输出 |
| **B-10** | Q2 引入新字段 `reliable_source_count_by_element` | 低 | 需在 `models.py` 新增字段并保证与既有 N 系列不冲突 | T5 前完成字段定义与 M8-a/M8-b 断言 |
| **B-11** | Q6 双单元拆分使 claim 数上升 | 低 | token 成本上升，可能截断 | `max_tokens=3000`；超限时降级为 `claim_split_truncated` |
| **B-12** | 抽取实测样本可能过时 | 低 | 页面改版导致门槛测试失效 | 基线报告记录 `sha256` 与抓取时间；每季度重跑一次 |

**B-1 与 B-2 是根本性的**：它们决定要素级 link 能不能建起来。B-2 已升级为 T2 硬门槛，B-1 用人工路径兜底。

---

## 10. 最小可运行版本验收定义（MVP）

第一版不算「完成」，除非以下 **10 条全部满足**：

| # | 条件 | 验证方式 |
|---|---|---|
| 1 | 独立 CLI 能对 **3 个真实选题**跑出报告（1 个官方 HTML、1 个媒体多源、1 个 PDF 官方） | 手工执行 |
| 2 | 每条 claim 都有 `required_elements` 与 `independent_support_count_by_element` | 检查 JSON |
| 3 | 每个计数都能从 `element_evidence_links` + `relations[]` **手工复算**得到 | 抽 10 条复算，100% 一致 |
| 4 | 每个等级都有 `level_reasons`，且每项含实测值 | 检查 JSON |
| 5 | 正反证据同时存在时，`contradicting_evidence_ids` 非空且证据仍在 `evidence[]` | X-1 |
| 6 | PDF 选题正确落到 `PARSER_UNAVAILABLE`，**不产生任何核验结论**，且可通过人工粘贴走通 | 第 3 个真实选题 + manual 模式 |
| 7 | 自动模式无 key 时 `gate=BLOCK`、`degraded` 非空、**不出现任何 E3/E4** | D-1 |
| 8 | **人工结构化模式在无 key 情况下，能对 1 个材料齐备的选题产出 E3** | M-2 |
| 9 | 同一输入两次运行，`report.json` 字节级一致（除 `as_of` 与耗时字段） | 跑两次 diff |
| 10 | HTML 抽取基线达标（20 新闻 ≥16、5 官方 ≥4），基线报告已归档 | E-1 / E-2 |

**第 3 条最硬**：手工复算不出来，说明计数里还有不透明环节，必须回去改。
**第 8 条是本次新增**：证明「没有 API Key 也能完成确定性核验」，而不是被 provider 绑死。

**明确不在 MVP 范围**：Telegram 推送、cron 调度、Web UI、接入早报链路、批量并发、自动 PDF 解析。

---

## 11. 开发授权前检查清单

| # | 检查项 | 状态 | 说明 |
|---|---|---|---|
| 1 | 设计冻结确认（V2.1.2.2 为唯一基准） | ✅ 已完成 | 本文件 §0 |
| 2 | Q1–Q6 裁决已落实到计划 | ✅ 已完成 | 本文件 §1，含 16 个锚点测试 |
| 3 | 实施计划最终版已生成 | ✅ 已完成 | 本文件 |
| 4 | 人工结构化模式方案已定义 | ✅ 已完成 | 本文件 §2 |
| 5 | HTML/PDF 抽取门槛已量化 | ✅ 已完成 | 本文件 §4（20→16、5→4） |
| 6 | T1–T6 七要素已补齐 | ✅ 已完成 | 本文件 §5 |
| 7 | 现有文件零修改方案确认 | ✅ 已完成 | 本文件 §6.4 |
| 8 | 独立 runner 方案确认 | ✅ 已完成 | `tests/topic_verifier/run_tv.py` |
| 9 | 生产目录隔离确认 | ✅ 已完成 | 全程 `D:\yuewei-intelligence-dev`，不访问 `D:\premier-league-bot` |
| 10 | `DEEPSEEK_API_KEY` 本机配置 | ⬜ 待办 | **仅自动模式需要**；人工模式不需要，不阻塞 T1/T2/T4/T5/T6 |
| 11 | `git fetch` + 基于最新 `origin/main` 建分支 | ⬜ 待办 | 当前落后 146 个提交；**本次禁止执行** |
| 12 | T2 抽取实测样本集确定（20 新闻 + 5 官方 + 5 PDF） | ⬜ 待办 | 需列出具体 URL 清单，T2 开始前确认 |
| 13 | 输出目录位置确认 | ⬜ 待办 | 建议 `tools/topic_verifier/output/`（gitignore），或仓库外独立目录 |
| 14 | 依赖申请流程确认 | ⬜ 待办 | `trafilatura` / PDF 工具，均需单独批准 |
| 15 | 用户单独开发授权 | ⬜ 待办 | **未获得前不得进入 T1** |

---

## 12. 本次工作边界与状态检查

### 12.1 已执行（全部只读或纯文档写入）

- 阅读 `IMPLEMENTATION_PLAN_TOPIC_VERIFIER.md`（643 行）
- 依据 Q1–Q6 裁决重写实施计划
- 重新核查文件数量（16 → 18）与测试数量（84 → 114）
- 新增人工结构化模式设计（§2）
- 新增 HTML/PDF 硬门槛协议（§4）

### 12.2 未执行

| 项 | 状态 |
|---|---|
| 修改任何 Python 代码 | **未修改** |
| 修改 `bot.py` / `evidence.py` / `ai_provider.py` | **未修改** |
| 修改 `state.json` | **未修改** |
| 安装任何依赖 | **未安装** |
| `fetch` / `checkout` | **未执行** |
| 创建开发分支 | **未创建** |
| `push` / `merge` / `deploy` | **未执行** |
| 访问生产目录 `D:\premier-league-bot` | **未访问** |
| 修改 Secrets / Webhook / cron-job.org | **未接触** |
| 接入 Telegram / 早报 / 突发链路 | **未接入** |
| 修改 `requirements.txt` / `tests/run_all.py` | **未修改** |

### 12.3 本次唯一写入

`docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md`（新增，未跟踪）。

---

**实施计划最终版完成。这不是开发授权。等待单独批准后方可进入 T1。**
