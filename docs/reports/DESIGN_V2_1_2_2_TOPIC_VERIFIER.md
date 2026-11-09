# `topic_verifier` 设计文档 V2.1.2.2

**状态**：设计收口稿，等待审核。**未修改任何代码，未创建分支，未执行任何 Git 分支操作。**
**唯一基准**：`DESIGN_V2_1_2_1_TOPIC_VERIFIER.md`（723 行，本次**不修改该文件**）。
**定位**：收口。继承全部跨版本修正，完成三项最终修订（A 冲突保留 / B 要素级计数 / C SHARES_SOURCE 非传递）。

---

## 0. 变更记录与继承确认

### 0.1 版本变更记录

| 版本 | 关键变更 | 状态 |
|---|---|---|
| V2 | 五态证据模型 → E0–E4 初版 | 已取代 |
| V2.1 | E0–E4 恢复原定定义；PA 通稿三转 E1 | 已取代 |
| V2.1.1 | 两层独立性；四态证明；删除 `origin <= publisher` | 已取代 |
| V2.1.2 | 三类来源关系；多对多；四类证明对象；双路径 | 已取代 |
| V2.1.2.1 | 冲突分量；删除默认合并；五种依赖关系；公共后缀 fail-closed | **基线，保留不改** |
| **V2.1.2.2** | **冲突保留反面证据；要素级计数；SHARES_SOURCE 非传递** | **本稿** |

### 0.2 已核实的跨版本修正（不得回退）

| # | 项 | 已确认结论 | 本稿处理 |
|---|---|---|---|
| 1 | **I1** 两家媒体分别采访同一人，讨论同一底层事实主张 | `ue=2`、根组=1、`independent=1`、**不得 E3** | 保留，§2.3 强化为要素级 |
| 2 | **I5** 同一份可核验文件被不同媒体转载 | 走 `ML-4`、合并为 1 个 ue、`ue=1`、**不得改为 SAME_ROOT** | 保留，§4.2 写入对照表 |
| 3 | **`shared_basis`** | 已删除，由 `relations[]` 完全取代 | 本稿**不重新引入**，且补齐 `relations[]` 缺失字段（§0.3） |

**同一份材料**与**同一个人提供的两份不同材料**是两种关系，必须在实现层分开处理。这条区分写进 §4.2 的对照表与验收标准第 4 条。

### 0.3 `relations[]` 六项表达能力核对（发现一处缺口）

你要求 `relations[]` 能表达六项内容。逐项核对 V2.1.2.1 的 schema：

| # | 要求 | V2.1.2.1 现状 | 结论 |
|---|---|---|---|
| 1 | 关系类型 | `relation_type`（五值枚举） | ✅ |
| 2 | 关系方向 | `from_ue` / `to_ue`（`DERIVED_FROM` 有向） | ✅ |
| 3 | `claim_id` 作用域 | `claim_ids[]` 必填 | ✅ |
| 4 | 证明材料 | `evidence.proof_ids` / `material_url` / `detail` | ✅ |
| 5 | 证明状态 | `status`（四态） | ✅ |
| 6 | **审核记录** | **缺失** | ❌ **本稿补齐** |

缺口说明：`status` 能标 `HUMAN_VERIFIED`，但没有字段记录**谁审的、何时审的、依据什么材料、结论是什么**。这违反 V2.1.1 §2.4 已经确立的「不能只记录一个 true」原则。

**补齐后的 schema：**

```json
{
  "relation_id": "rel_1",
  "from_ue": "ue_1",
  "to_ue": "ue_2",
  "relation_type": "SAME_ROOT | DERIVED_FROM | SHARES_SOURCE | INDEPENDENT_OF | CONTRADICTS",
  "claim_ids": ["c1"],
  "element_ids": [],
  "evidence": {
    "proof_ids": ["pf_10"],
    "material_url": "https://...",
    "detail": "两份采访记录均只引述球员本人的同一段陈述"
  },
  "status": "UNVERIFIED | MODEL_CANDIDATE | DOCUMENTED | HUMAN_VERIFIED",
  "review": {
    "reviewer": "运营负责人",
    "reviewed_at": "2026-11-09T13:31:30+08:00",
    "reason": "核对两份采访记录，确认均只引述球员本人陈述",
    "materials": ["https://...", "https://..."],
    "conclusion": "same_root_confirmed",
    "conclusion_detail": "两段引语指纹一致，且均无第三方核实"
  },
  "created_at": "2026-11-09T13:20:00+08:00",
  "superseded_by": null
}
```

三个新增字段：

| 字段 | 作用 | 约束 |
|---|---|---|
| `element_ids` | 要素作用域。空数组 = 作用于该 claim 的全部要素 | 非空时必须 ⊆ 该 claim 的 `required_elements` |
| `review` | 审核记录。`status == HUMAN_VERIFIED` 时**必填** | 缺字段 → `status` 自动回退 `UNVERIFIED` |
| `created_at` / `superseded_by` | 关系版本链。冲突被新证据解除时不删旧记录 | `superseded_by` 指向新 `relation_id` |

**`review` 是条件必填**：`status ∈ {UNVERIFIED, MODEL_CANDIDATE, DOCUMENTED}` 时可为 `null`；`HUMAN_VERIFIED` 时六字段缺一即回退。

### 0.4 本稿不动 V2.1.2.1

按要求，**不修改 `DESIGN_V2_1_2_1_TOPIC_VERIFIER.md` 的任何内容**（含标题与横幅）。它作为变更基准原样保留，差异全部记录在本稿 §9。

---

## 一、最终修订 A：CONTRADICTS 保留反面证据

### 1.1 V2.1.2.1 的处理有缺陷

V2.1.2.1 §3.4 第 1 步是「剔除矛盾」：

```
cand -= { ue : ∃ DOCUMENTED CONTRADICTS 关系连到 cand 内另一 ue }
```

问题有三个：

1. **反面证据被排除在报告之外**。它确实存在、确实指向某条主张，但读者看不到。
2. **矛盾无作用域**。一条证据与某要素冲突，整条证据都被踢出，连带它支持的**其他要素**也失去证据。
3. **无法表达「已解决」**。剔除是一次性的，没有解除机制，也没有历史。

### 1.2 修正：不删除，只标记作用域

**九条规则：**

| # | 规则 | 实现约束 |
|---|---|---|
| 1 | 原始证据永不因矛盾关系而删除 | `evidence[]` 与 `underlying_evidence` 全量保留，`counted` 字段单独表达 |
| 2 | 正面证据与反面证据都必须保留 | `supporting_evidence_span` 与 `contradicting_evidence_span` 并列 |
| 3 | 必须逐条 claim、逐个要素识别矛盾 | `conflict_scope` 默认 `ELEMENT`，禁止默认 `CLAIM` |
| 4 | 区分事实矛盾 / 金额口径差异 / 时间变化 | `conflict_reason` 六值枚举（§1.3） |
| 5 | 真正的未解决矛盾标 `CONFLICT_UNRESOLVED` | 见 §1.4 |
| 6 | 程序可证的同一要素硬冲突标 `HARD_CONFLICT` | 必须同时命中要素 + 字段 + 值不同 |
| 7 | 未解决硬冲突不得作为已确认事实发布 | 该要素 `element_level = E0` |
| 8 | 矛盾只影响相关要素，不扩散 | `conflict_scope == ELEMENT` 时其他要素计数与等级不变 |
| 9 | 解除冲突必须有新证据或人工审核记录 | `resolution_evidence_ids` 非空，且历史冲突进 `conflict_history[]` 追加保存 |

### 1.3 `conflict_reason` 六值枚举

| 值 | 含义 | 是否事实冲突 | 要素等级影响 |
|---|---|---|---|
| `TRUE_FACTUAL_CONFLICT` | 同一要素、同一字段、值不同，且口径可比 | **是** | E0（硬冲突） |
| `AMOUNT_SCOPE_MISMATCH` | 金额口径不同（固定费 vs 含浮动总额） | **否** | 封顶 E2，不判冲突 |
| `CURRENCY_MISMATCH` | 货币单位不同，无汇率依据 | **否** | 封顶 E2 |
| `TEMPORAL_PROGRESSION` | 不同时间点的报道反映事件进展（如报价 → 签约） | **否** | 不封顶 |
| `ATTRIBUTION_DIFFERENCE` | 说法不同但归因到不同人（各自都对） | **否** | 不封顶 |
| `VERSION_DIFFERENCE` | 同一文件的不同版本/修订 | **否** | 以最新版为准，保留历史 |

**判定顺序**（先判「不是冲突」，避免把口径差异当矛盾）：

```
1. 货币不同          → CURRENCY_MISMATCH
2. 金额口径不同       → AMOUNT_SCOPE_MISMATCH
3. 归因人物不同       → ATTRIBUTION_DIFFERENCE
4. 时间差 > 阈值且存在进展证据 → TEMPORAL_PROGRESSION
5. 同口径同字段值不同 → TRUE_FACTUAL_CONFLICT
6. 其余              → 进 NEEDS_HUMAN_REVIEW
```

第 4 条复用 V2.1 的 `time_gap_days` 软属性（`time_bucket` 不进 key，任何时间差都进比较）。

### 1.4 四种解决状态

| 状态 | 含义 | 要素等级影响 | 是否阻断发布 |
|---|---|---|---|
| `UNRESOLVED` | 冲突已识别，未解决 | 封顶 **E1** | **是**（不得作为已确认事实） |
| `RESOLVED` | 有新证据或人工审核解除 | 不封顶（按解除后证据重算） | 否 |
| `NOT_A_TRUE_CONFLICT` | 经判定不属于事实冲突（§1.3 第 1–4 条） | 按封顶规则（多数不封顶） | 否 |
| `NEEDS_HUMAN_REVIEW` | 无法自动判定 | 封顶 **E1** | **是** |

**`HARD_CONFLICT` 与 `CONFLICT_UNRESOLVED` 的关系**：

- `HARD_CONFLICT` 是**判定结果**（程序可证的真冲突）
- `CONFLICT_UNRESOLVED` 是**状态**（冲突尚未解除）

一个 `HARD_CONFLICT` 在未解除时，状态就是 `CONFLICT_UNRESOLVED`。解除后状态变 `RESOLVED`，但 `HARD_CONFLICT` 的历史记录保留在 `conflict_history[]` 里。

### 1.5 报告字段

```json
{
  "conflict_id": "cf_1",
  "claim_id": "c1",
  "element_ids": ["e2"],

  "conflict_scope": "ELEMENT | CLAIM | TOPIC",
  "conflict_reason": "TRUE_FACTUAL_CONFLICT",
  "conflict_status": "UNRESOLVED | RESOLVED | NOT_A_TRUE_CONFLICT | NEEDS_HUMAN_REVIEW",

  "supporting_evidence_ids": ["ue_1"],
  "contradicting_evidence_ids": ["ue_2"],
  "contradicted_elements": ["e2"],

  "conflict_reason_detail": "e2（转会费）在 ue_1 为 £40m 固定，在 ue_2 为 £50m 含浮动；经判定口径不可比，标记为 AMOUNT_SCOPE_MISMATCH 而非真冲突",

  "resolution_evidence_ids": [],
  "resolution_status": "PENDING | RESOLVED_BY_EVIDENCE | RESOLVED_BY_HUMAN",
  "resolution_review": null,

  "conflict_history": [
    {"at": "2026-11-09T13:20:00+08:00", "status": "UNRESOLVED", "note": "初次识别"}
  ]
}
```

七个字段对应你的要求：`contradicting_evidence_ids` / `contradicted_elements` / `conflict_scope` / `conflict_status` / `conflict_reason` / `resolution_evidence_ids` / `resolution_status`。另加 `supporting_evidence_ids`（正面证据也必须有 id，否则「双方都保留」无法验证）与 `conflict_history`（追加保存）。

### 1.6 作用域不外溢的机制

```
若 conflict_scope == ELEMENT:
    只有 conflict.element_ids 中的要素受影响
    其他要素的 element_level / independent_support_count_by_element 完全不变
若 conflict_scope == CLAIM:
    该 claim 全部要素封顶（仅当冲突涉及「主张整体成立与否」时使用）
```

**默认必须是 `ELEMENT`。** `CLAIM` 只在一种情况下使用：冲突直接指向「这条主张是否成立」本身（如「已签约」vs「未签约」），无法归属到单一要素。

### 1.7 测试（对应你列的新增 1–4）

| # | 场景 | 预期 |
|---|---|---|
| **X-1** | 同一要素 e2 出现真实正反证据（£40m vs £50m，同口径） | `conflict_reason=TRUE_FACTUAL_CONFLICT`、`conflict_status=UNRESOLVED`、`e2.level=E0`；`contradicting_evidence_ids` 非空且**证据仍在 `evidence[]` 中**；`e1`/`e3` 等级不变 |
| **X-2** | £40m 固定费用 vs £50m 含浮动总额 | `conflict_reason=AMOUNT_SCOPE_MISMATCH`、`conflict_status=NOT_A_TRUE_CONFLICT`；`e2` 封顶 E2 但**不判** `HARD_CONFLICT` |
| **X-3** | 6 月报道「报价 4000 万」、7 月报道「签约 5000 万」 | `conflict_reason=TEMPORAL_PROGRESSION`、`NOT_A_TRUE_CONFLICT`；`e2` 不封顶（以最新为准）；`conflict_history` 记录两条时间点 |
| **X-4** | e2 冲突，e3 独立且无冲突 | `conflict_scope=ELEMENT`；`e3.level` 与 `e3.independent_support_count_by_element` **完全不变**；`e3` 可进入 `publishable_subset` |

**X-1 的关键断言**：`assert len(evidence) 不变`——冲突不得减少证据条数。

---

## 二、最终修订 B：事实要素级证据计数

### 2.1 问题

「球员以 4000 万英镑转会，并签订五年合同」被当作**一条**主张时，一篇报道只要支持「转会完成」，整条主张就拿到同样的证据计数。于是「转会费 4000 万」这个从未被独立核实的细节，借用了「转会完成」的来源数量。

这是 V2.1.2.1 最实质的漏洞：**证据计数停留在 claim 级，但读者读到的是要素级的信息**。

### 2.2 要素拆分

复合主张必须拆成要素：

```json
{
  "claim_id": "c1",
  "claim_text": "球员以 4000 万英镑转会，并签订五年合同",
  "claim_evidence_model": "FACT_ABOUT_WORLD",

  "required_elements": [
    {"element_id": "e1", "element_type": "ACTION", "value": "转会完成",
     "is_material": true, "source_span": "已完成转会"},
    {"element_id": "e2", "element_type": "AMOUNT", "value": "4000万英镑",
     "is_material": true, "source_span": "4000万英镑"},
    {"element_id": "e3", "element_type": "TERM", "value": "五年",
     "is_material": true, "source_span": "五年合同"}
  ]
}
```

### 2.3 `element_type` 九值

| 类型 | 含义 | 默认 `is_material` |
|---|---|---|
| `ACTOR` | 主体（谁） | **是** |
| `ACTION` | 动作（做了什么） | **是** |
| `OUTCOME` | 结果（导致什么） | **是** |
| `AMOUNT` | 金额 | 出现在 `claim_origin.span` 中则为是 |
| `TERM` | 期限 / 年限 | 同上 |
| `DATE` | 日期 | 同上 |
| `COUNT` | 数量（如 115 项指控） | 同上 |
| `AUTHORITY` | 权威主体（如独立委员会） | 同上 |
| `SCOPE` | 适用范围（如适用赛季） | 否（可由人工提升） |

**`is_material` 的程序判定**：`element_type ∈ {ACTOR, ACTION, OUTCOME}` → 强制 `true`；其余类型 → 该 `value` 是否出现在 `claim_origin.span` 中。模型不得把 `ACTION` 标成非必要要素。

### 2.4 要素级证据关联

```json
"element_evidence_links": [
  {"element_id": "e1", "ue_id": "ue_1", "record_id": "rec_a",
   "support_type": "direct", "supporting_evidence_span": "completed his move",
   "verification_status": "DOCUMENTED"},
  {"element_id": "e2", "ue_id": "ue_1", "record_id": "rec_a",
   "support_type": "partial", "supporting_evidence_span": "in a deal worth £40m",
   "verification_status": "MODEL_CANDIDATE"},
  {"element_id": "e3", "ue_id": "ue_2", "record_id": "rec_b",
   "support_type": "direct", "supporting_evidence_span": "five-year contract",
   "verification_status": "DOCUMENTED"}
]
```

**关键**：同一 `ue` 可以出现在多条 link 里（支持多个要素），但**每条 link 独立核验**。`ue_1` 对 `e1` 是 `direct`、对 `e2` 是 `partial` —— 不能因为 `ue_1` 支持了 `e1`，就默认它也支持 `e2`。

### 2.5 要素级独立来源计数

```
independent_support_count_by_element[element_id] =
  | { g ∈ root_groups(claim, element) :
        g.countable
        ∧ ∃ ue ∈ g with ue.independence_status ∈ {DOCUMENTED, HUMAN_VERIFIED}
        ∧ ∃ link(claim, element, ue) with support_type ∈ {direct, partial}
        ∧ best_quality(g) 达可靠门槛
        ∧ g 内无未解决 POSSIBLE_LINK / SHARED_SOURCE_REVIEW / CONFLICT_UNRESOLVED } |
```

**根组按要素重算**：`root_groups(claim, element)` 只用「支持该要素」的 ue 集合构建。这意味着：

- `SAME_ROOT(ue_1, ue_2)` 在 e1 上生效（两者都支持 e1 → 并组 → 计 1）
- 在 e3 上不生效（只有 `ue_1` 支持 e3 → 无需并组 → 计 1）

同一对 ue 的同一关系，在不同要素上有不同后果。这是「根组必须按 claim 和 element 判断」的落地。

### 2.6 计数不得互相借用（六条硬规则）

| # | 规则 | 违反后果 |
|---|---|---|
| 1 | 一篇报道支持签约事实 ≠ 支持转会费 | `e2` 计数不得含只支持 `e1` 的 ue |
| 2 | 一份材料可支持多个要素，但每个要素单独验证 | 每个 link 独立 `support_type` 与 `verification_status` |
| 3 | 不同要素的来源数量不得互相借用 | `by_element` 每个键独立计算，禁止取 claim 级值回填 |
| 4 | 同一 PA 通稿的多个转载不形成多个独立来源 | 走 `ML-1` 合并 origin，再由根组去重 |
| 5 | 根组与依赖关系按 claim + element 判断 | `root_groups(claim, element)`，不是 `root_groups(claim)` |
| 6 | 统计由程序计算，模型只能提出候选 | 计数函数签名不接受任何 `model_*` 字段 |

### 2.7 复合主张等级：取最低，不取平均

```
material = { e : e.is_material }
claim_level = min(element_level[e] for e in material)

blocking_elements = [ e for e in material if element_level[e] < 门槛 ]
```

**八条要求逐条落地：**

| # | 你的要求 | 实现 |
|---|---|---|
| 7 | 复合主张不能取平均等级 | `min`，不是 `mean`。显式断言 `claim_level != average(element_level)` |
| 8 | 关键必要要素的最低等级决定能否按确定性事实发布 | `blocking_elements` 非空 → 不得标 `CONFIRMED_FACT` |
| 9 | 可独立拆分的事实允许单独进入内容生产 | `publishable_subset[]`（§2.8） |

### 2.8 `publishable_subset`：能写什么，不能写什么

```json
{
  "publishable_subset": ["e1", "e3"],
  "blocking_elements": ["e2"],
  "publish_constraint": "可写「球员已完成转会并签订五年合同」，不得写「转会费 4000 万英镑」",
  "reduced_claim_text": "球员已完成转会，双方签订五年合同"
}
```

**这是本修订对内容生产最直接的产出**：verifier 不再只给一个 BLOCK，而是明确划出「哪些部分可以写、哪些不能写」。

`reduced_claim_text` 由程序按 `publishable_subset` 裁剪生成，不由模型自由改写——否则模型会把被剔除的要素偷偷写回去。

### 2.9 要素级 E3 / E4

| 等级 | 要素级条件 |
|---|---|
| **E3** | 该要素 `independent_support_count_by_element >= 2`，且每个来源可靠 + 底层独立，且该要素无未决冲突 |
| **E4** | 该要素**单独**满足 V2.1.2 的七条件（官方原始文件覆盖**该要素的 value**、`direct`、互证来源底层独立、非纯转述…） |

**"每个被表述为多源确认的关键要素"** 的判定：`publishable_subset` 中、且文案会提及的要素。若某要素不进入文案，不需要满足 E3。

**"每个被表述为官方一手确认的关键要素"** 的判定：`element_level == E4` 的要素，其 E4 资格必须独立取得。一份官方文件覆盖 `e1` 不等于覆盖 `e2`——`e2` 必须有自己的一份覆盖证据。

### 2.10 测试（对应新增 6–10）

| # | 场景 | 预期 |
|---|---|---|
| **X-6** | 同一 claim 三个要素分别获 3 / 2 / 1 个独立来源 | `by_element = {e1:3, e2:2, e3:1}`；`claim_level = min = E1 对应值`；`blocking_elements=[e3]` |
| **X-7** | e1 有 3 个独立来源，e2 只有 1 个，且 e2 的唯来源不来自 e1 的三个 | `e2.independent_support_count_by_element = 1`；**断言 `!= 3`** |
| **X-8** | 同一 ue 同时支持 e1 与 e2 | 两条 link；`e1` 与 `e2` 各自计数均含该 ue；但 `support_type` 分别判定（可一 direct 一 partial） |
| **X-9** | 复合主张中 e2（关键要素）只有 1 个来源 | `claim_level` 被 `e2` 拉低；**不得**标 `CONFIRMED_FACT`；`gate != ALLOW` |
| **X-10** | e1 达 E4，e2 仅 E1 | `publishable_subset=["e1"]`；`e1` 可单独通过闸门发布；`e2` BLOCK；`reduced_claim_text` 不含金额 |

**X-7 是关键**：它测的正是「证据借用」这个漏洞。断言必须写 `e2 的计数 == 1`，不能只断言 `claim_level` 低。

---

## 三、最终修订 C：`SHARES_SOURCE` 非传递

### 3.1 V2.1.2.1 的实现有传递性

V2.1.2.1 §3.4 第 5 步：

```
for g in groups:
    if ∃ DOCUMENTED SHARES_SOURCE 边，其一端在 g 内:
        g.countable = False
```

`groups` 是 `SAME_ROOT` 并查集的结果，而 `SHARES_SOURCE` 的判定「其一端在 g 内」隐含了「整组一起排除」——这带来两个问题：

1. **传递性泄漏**：A–B 共享、B–C 共享，B 在某个根组里，整组被排除，等于 A 与 C 一起被排除，暗示它们同源。
2. **与「不进入并查集」自相矛盾**：既然不进并查集，就不该按组处理。

### 3.2 修正：纯逐对排除

```
for ue in cand:
    if ∃ DOCUMENTED SHARES_SOURCE 边 (ue, other)，other ∈ cand:
        ue.mark("SHARED_SOURCE_REVIEW")     # 逐对标记，不传播
```

三条硬规则：

| # | 规则 |
|---|---|
| 1 | `SHARES_SOURCE` **不进入并查集**，不参与任何分组 |
| 2 | **不转换为 `SAME_ROOT`**（两者语义不同：前者是部分共享，后者是同一根） |
| 3 | **不传递**：A–B 共享、B–C 共享，**不得推导 A–C 同源** |

### 3.3 标记后的处理

| 项 | 处理 |
|---|---|
| 状态 | `SHARED_SOURCE_REVIEW` |
| 是否计入独立来源 | **否**（暂不计入） |
| 原始证据 | **必须保留**（`counted=false`，`evidence[]` 不动） |
| 解除条件 | 补 `INDEPENDENT_OF`（DOCUMENTED）或人工审核 |
| 是否影响同组其他 ue | **否**（逐对标记，不外溢） |

### 3.4 与 `POSSIBLE_LINK` 的区别

| 项 | `POSSIBLE_LINK`（未解决） | `SHARES_SOURCE`（已证实部分共享） |
|---|---|---|
| 证据强度 | 无材料，只有相似度 | 有材料，已证实共享 |
| 关系性质 | 不确定 | 确定（但只是部分） |
| 处理 | 不合并 + 不计数 | 不合并 + 不计数 |
| 输出标记 | `UNRESOLVED_RELATION` | `SHARED_SOURCE_REVIEW` |
| 解除方式 | `ML-*` 或 `CL-*` 或 `INDEPENDENT_OF` | `INDEPENDENT_OF` 或人工 |

两者结果都是「不计数」，但**原因不同**，必须分开标记，否则人工复核时看不出该补什么材料。

### 3.5 测试（对应新增 5）

| # | 场景 | 预期 |
|---|---|---|
| **X-5** | A–B `SHARES_SOURCE`、B–C `SHARES_SOURCE`，无 A–C 关系 | 三者各自 `SHARED_SOURCE_REVIEW`；**断言不存在 A–C 关系记录**；`independent_support_count_by_element = 0`（若只有这三条）；**断言不产生 `SAME_ROOT(A,C)`** |
| **X-5b** | 同 X-5，另有一条干净的 D | D 可计数 → `by_element = 1`；A/B/C 仍为 `SHARED_SOURCE_REVIEW` |

**X-5 的核心断言**：`assert not exists_relation(A, C)` —— 非传递性必须能被测出来。

---

## 四、数据结构更新汇总

### 4.1 变更一览

| 结构 | 变更 | 类型 |
|---|---|---|
| `relations[]` | 新增 `element_ids` / `review` / `created_at` / `superseded_by` | 补齐 |
| `Claim.required_elements[]` | 新增 `element_type` / `is_material` / `source_span` | 扩展 |
| `element_evidence_links[]` | 从 `ClaimEvidenceLink` 细化到要素级 | 扩展 |
| `conflicts[]` | 新增七字段 + `conflict_history[]` | 新增 |
| `publishable_subset` / `blocking_elements` / `reduced_claim_text` | 新增 | 新增 |
| `independent_support_count_by_element` | 新增 | 新增 |
| `shared_basis` | **仍为删除状态**，不重新引入 | 保持 |

### 4.2 I1 / I5 对照表（实现必须分开写）

| 场景 | 关系 | 处理 | `ue` 数 | 根组 | `independent` |
|---|---|---|---|---|---|
| 两家媒体引用**同一份文件** | `ML-4`（`MUST_LINK`） | 合并实体 | **1** | 1 | 1 |
| 两家媒体**各自采访同一人** | `SAME_ROOT` | 不合并，并根组 | **2** | 1 | 1 |

**禁止**：把 `SAME_ROOT` 实现成合并实体。理由：会丢失「材料确实有两份」这一事实，且让 `underlying_evidence_count` 失真（V2.1.2.1 §5.3 已确立）。

**禁止**：把 `ML-4` 实现成 `SAME_ROOT`。理由：同一份文件是**实体同一**，不是**根相同**；后者会保留两个 ue，违反 I5 的 `ue=1`。

### 4.3 完整 claim 结构（最终）

```json
{
  "claim_id": "c1",
  "claim_text": "球员以 4000 万英镑转会，并签订五年合同",
  "claim_kind": "reported_fact",
  "claim_evidence_model": "FACT_ABOUT_WORLD",
  "output_class": "CONFIRMED_FACT | ATTRIBUTED_REPORT | REASONABLE_INFERENCE | SUBJECTIVE_EVALUATION | UNCONFIRMED",

  "required_elements": [ ... ],

  "element_evidence_links": [ ... ],
  "independent_support_count_by_element": {"e1": 3, "e2": 1, "e3": 2},
  "element_level_summary": {"e1": "E4", "e2": "E1", "e3": "E3"},

  "level": "E1",
  "level_basis": "min(material elements) = min(E4, E1, E3) = E1",

  "blocking_elements": ["e2"],
  "publishable_subset": ["e1", "e3"],
  "reduced_claim_text": "球员已完成转会，双方签订五年合同",
  "publish_constraint": "不得写「转会费 4000 万英镑」",

  "conflicts": [ ... ],

  "counts": {
    "raw_record_count": 5,
    "publisher_count": 4,
    "reporting_origin_count": 3,
    "underlying_evidence_count": 4,
    "reliable_source_count": 3,
    "independent_source_count": 1
  },

  "level_reasons": [ ... ]
}
```

**`level` 与 `counts.independent_source_count` 的关系**：`counts.independent_source_count` 改为 **`min` over material elements**（与 `level` 同源），不再取 claim 级聚合值。

这是对 V2.1.2.1 的一处语义收紧。**所有继承测试不受影响**，因为它们全部是单要素 claim（`material` 只有一个，`min` 退化为原值）。

---

## 五、计数规则与不变量

### 5.1 计数层级（四层，自上而下）

```
Layer 3  element       independent_support_count_by_element[e]     ← 计数发生在这里
Layer 2  claim         independent_source_count = min over material elements
Layer 1  topic         min_claim_level / max_claim_level / blocking_claims
Layer 0  record        raw_record_count（不参与定级）
```

**计数只发生在 Layer 3。** Layer 2 与 Layer 1 都是聚合，不做新计数。

### 5.2 不变量（V2.1.2.1 的 M1–M9、N1–N9 全部保留，新增 N10–N14）

| # | 断言 | 说明 |
|---|---|---|
| **N10** | `independent_support_count_by_element[e] <= |root_groups(claim, e)|` | 要素级计数上界 |
| **N11** | `|root_groups(claim, e)| <= |{ue : link(claim, e, ue)}|` | 根组是对该要素 ue 集合的划分 |
| **N12** | `claim_level == min(element_level[e] for e in material)` | **定义式**，不是取平均 |
| **N13** | `∀ e ∈ material: element_level[e] >= claim_level` | min 的直接推论 |
| **N14** | `blocking_elements ⊆ {e : e.is_material}` ∧ `publishable_subset ∩ blocking_elements == ∅` | 集合关系 |
| **N15** | `Σ_e |element_evidence_links[e]| == |ClaimEvidenceLink|` | 定义式 |
| **N16** | `∀ conflict: conflict.element_ids ⊆ claim.required_elements` | 冲突作用域合法 |
| **N17** | `len(evidence) 不因 conflict 减少` | 反面证据保留 |

### 5.3 全局断言（最终版）

```python
# 继承 V2.1.2.1 的 M1–M9、N1–N9
assert publisher_count <= raw_record_count
assert independent_source_count(claim) <= underlying_evidence_count
assert reliable_independent_source_count(claim) <= min(
    independent_source_count(claim), reliable_source_count(claim))

# 新增 N10–N17
for e in claim.required_elements:
    assert by_element[e.element_id] <= len(root_groups(claim, e.element_id))
    assert len(root_groups(claim, e.element_id)) <= len(links_for(claim, e.element_id))

assert claim.level == min(claim.element_level_summary[e] for e in material(claim))
assert all(claim.element_level_summary[e] >= claim.level for e in material(claim))
assert set(claim.blocking_elements) <= set(e for e in material(claim))
assert not (set(claim.publishable_subset) & set(claim.blocking_elements))
assert sum(len(claim.element_evidence_links[e]) for e in elements) == total_cel
for cf in claim.conflicts:
    assert set(cf.element_ids) <= set(e.element_id for e in claim.required_elements)
assert len(evidence_after_conflict) == len(evidence_before_conflict)

# 显式否定（防回潮）
assert not hasattr(claim, "shared_basis")
assert not any("evidence_origin_count" in r for r in reports)
assert not has_relation(ue_a, ue_c) when only A-B and B-C share source
```

---

## 六、E3 / E4 与发布闸门（要素级）

### 6.1 E3

```
对每个要素 e：
  E3(e)  iff  by_element[e] >= 2
              ∧ 每个来源 reliable + 底层独立
              ∧ e 无 CONFLICT_UNRESOLVED / NEEDS_HUMAN_REVIEW
              ∧ e 无 SHARED_SOURCE_REVIEW 未解除
```

**要求**：文案中表述为「多源确认」的每个要素，都必须各自满足 E3。

### 6.2 E4

```
对每个要素 e：
  E4(e)  iff  V2.1.2 的七条件在「要素粒度」上全部满足：
              ① 官方原始文件覆盖 e.value（不是只覆盖 claim 的某一部分）
              ② official_support_mode == CONTENT_SUPPORT（针对 e）
              ③ e 被官方文本覆盖（required_all 在要素级）
              ④ 至少一个互证来源，其 ue_id ≠ 官方文件的 ue_id
              ⑤ 该互证来源两个独立性维度均 DOC/HV
              ⑥ support_type == direct（针对 e）
              ⑦ 互证非纯转述官方
```

**一份官方文件覆盖 `e1` 不等于覆盖 `e2`。** `e2` 必须有自己的一份覆盖证据。

### 6.3 闸门

| 情形 | 闸门 |
|---|---|
| 全部 material 要素达标 | 按 `claim_level` 走常规闸门 |
| 部分要素达标 | **`ALLOW_WITH_REWRITE`**，只能写 `publishable_subset` 的内容 |
| 关键要素 `E0` 或 `CONFLICT_UNRESOLVED` | **`BLOCK`**（该要素） |
| `blocking_elements` 非空但 `publishable_subset` 也非空 | **可拆分发布**：`publishable_subset` 单独过闸 |

**拆分的边界**：拆分后的文案不得通过暗示保留被剔除要素的信息。程序校验：`reduced_claim_text` 不得含 `blocking_elements` 的 `value`。

### 6.4 两个窄例外仍然有效

`E1_OFFICIAL_DIRECT_ATTRIBUTED`、`E1_ATTRIBUTED_STATEMENT` 不变，且：

- 只作用于**具体要素**（不是整条 claim）
- 不改变 `element_level` 显示
- 不提高 `min_claim_level`
- 不叠加

---

## 七、测试矩阵

### 7.1 完整继承（不重算）

| 组 | 数量 | 备注 |
|---|---|---|
| I1 / I5 | 2 | 本稿 §0.2 已确认结论，**预期值不变** |
| S1–S7 | 7 | S2（PA 三转 E1）重点回归 |
| P1–P7 | 7 | P5（边序不变性）重点回归 |
| U1–U5 | 5 | U5（部分不可计数时其他仍可计数）重点回归 |
| C1–C11 | 11 | — |
| E4-1–E4-6 | 6 | — |
| T-1–T-8 | 8 | — |
| J-1–J-5 | 5 | — |
| X1–X4 | 4 | 与本次 X-1–X-10 编号不同组，注意区分 |
| DP-1–DP-4 | 4 | — |
| S-STATEMENT-1–3 | 3 | — |
| PA-1–PA-4 / PS-1–PS-6 | 10 | — |
| N-T1–N-T4 | 4 | — |
| A / B / C / D1–D5 | 8 | — |

**共 84 项继承测试，全部保留。** 其中 I1 的预期值以 V2.1.2.1 修正后版本为准（2 ue / 1 根组 / independent=1）。

### 7.2 新增 10 项（含完整输入 / 关联 / 计数 / 等级 / 闸门）

#### X-1 同一要素真实正反证据

| 项 | 内容 |
|---|---|
| 输入 | claim c1 含 e2（`AMOUNT` = 4000万）；`ue_1` 支持 e2 为 £40m，`ue_2` 支持 e2 为 £50m；两者均 `DOCUMENTED`，同币种同口径 |
| 预期关联 | `conflicts[0].supporting_evidence_ids=["ue_1"]`、`contradicting_evidence_ids=["ue_2"]`、`contradicted_elements=["e2"]`、`conflict_scope="ELEMENT"` |
| 预期计数 | `by_element[e2]` 不计入冲突双方 → 0 |
| 预期等级 | `element_level[e2] = E0`；`e1`/`e3` 不变 |
| 预期闸门 | `e2` BLOCK；若 `publishable_subset` 非空则可拆分发布 |
| 关键断言 | `len(evidence)` 与冲突前相同 |

#### X-2 金额口径差异

| 项 | 内容 |
|---|---|
| 输入 | `ue_1`「£40m 固定费用」，`ue_2`「£50m 含浮动总额」 |
| 预期关联 | `conflict_reason="AMOUNT_SCOPE_MISMATCH"`、`conflict_status="NOT_A_TRUE_CONFLICT"` |
| 预期计数 | 双方均可计入（不判冲突），但 `e2` 因口径不可比封顶 E2 |
| 预期等级 | `element_level[e2] = E2` |
| 预期闸门 | `e2` 走 `ALLOW_WITH_REWRITE`（必须标注口径） |
| 关键断言 | 不产生 `HARD_CONFLICT` |

#### X-3 时间进展非矛盾

| 项 | 内容 |
|---|---|
| 输入 | 6/1 报道「报价 4000 万」；7/15 报道「签约 5000 万含浮动」 |
| 预期关联 | `conflict_reason="TEMPORAL_PROGRESSION"`、`NOT_A_TRUE_CONFLICT`、`time_gap_days=44` |
| 预期计数 | 以最新报道为准；旧报道计入 `conflict_history` |
| 预期等级 | `e2` 不封顶 |
| 预期闸门 | 正常闸门 |
| 关键断言 | `conflict_history` 长度 ≥2 |

#### X-4 要素隔离

| 项 | 内容 |
|---|---|
| 输入 | e2 冲突，e3 由独立来源支持且无冲突 |
| 预期关联 | `conflict_scope="ELEMENT"` |
| 预期计数 | `by_element[e3]` 与冲突前**完全相同** |
| 预期等级 | `e3` 不变 |
| 预期闸门 | `e3 ∈ publishable_subset` |
| 关键断言 | 冲突不得降低 `e3` 的任何计数 |

#### X-5 `SHARES_SOURCE` 非传递

| 项 | 内容 |
|---|---|
| 输入 | `SHARES_SOURCE(A,B)`、`SHARES_SOURCE(B,C)`，无 A–C 关系 |
| 预期关联 | **不存在 A–C 关系**；三者均 `SHARED_SOURCE_REVIEW` |
| 预期计数 | 若只有这三条 → `by_element = 0` |
| 预期等级 | 对应要素 ≤E1 |
| 预期闸门 | BLOCK |
| 关键断言 | `assert not exists_relation(A, C)`；不产生 `SAME_ROOT(A,C)` |

#### X-5b 干净证据仍可计数

| 项 | 内容 |
|---|---|
| 输入 | 同 X-5，另加 `D`（独立，无任何共享关系） |
| 预期计数 | `by_element = 1`（只有 D） |
| 预期等级 | 对应要素按 D 的证据等级 |
| 关键断言 | A/B/C 的排除不连带 D |

#### X-6 三要素分别计数

| 项 | 内容 |
|---|---|
| 输入 | e1 有 3 个独立来源、e2 有 2 个、e3 有 1 个 |
| 预期计数 | `by_element = {e1:3, e2:2, e3:1}` |
| 预期等级 | `claim_level` 取 min → 对应 E1 档 |
| 预期闸门 | `blocking_elements=["e3"]`；`publishable_subset=["e1","e2"]` |
| 关键断言 | `claim_level != mean` |

#### X-7 证据不得借用

| 项 | 内容 |
|---|---|
| 输入 | e1 有 3 个来源（均**不**支持 e2）；e2 只有 1 个来源 |
| 预期计数 | `by_element[e2] = 1` |
| 预期等级 | e2 ≤E1 |
| 预期闸门 | e2 BLOCK |
| 关键断言 | `assert by_element[e2] == 1`（不是 3） |

#### X-8 一证据多要素

| 项 | 内容 |
|---|---|
| 输入 | `ue_1` 同时支持 e1（`direct`）与 e2（`partial`） |
| 预期关联 | 两条 link，`support_type` 分别为 `direct` / `partial` |
| 预期计数 | `e1` 与 `e2` 各自计数均含 `ue_1` |
| 预期等级 | e1 可因 `direct` 达标；e2 因 `partial` 降一档 |
| 关键断言 | 两条 link 的 `verification_status` 独立 |

#### X-9 关键要素不足不得整体升级

| 项 | 内容 |
|---|---|
| 输入 | 复合主张，e2 为 `is_material=true` 但仅 1 个来源 |
| 预期计数 | `by_element[e2]=1` |
| 预期等级 | `claim_level` 被 e2 拉低 |
| 预期闸门 | `gate != ALLOW`；`output_class != CONFIRMED_FACT` |
| 关键断言 | 不得因 e1 达 E4 而整体升级 |

#### X-10 独立要素拆分发布

| 项 | 内容 |
|---|---|
| 输入 | e1 达 E4，e2 仅 E1 |
| 预期关联 | `publishable_subset=["e1"]`、`blocking_elements=["e2"]` |
| 预期等级 | `claim_level = E1` |
| 预期闸门 | `e1` 单独过闸（ALLOW）；`e2` BLOCK |
| 关键断言 | `reduced_claim_text` 不含 `e2.value`（4000万） |

### 7.3 验收标准（最终）

| # | 标准 | 验证 |
|---|---|---|
| 1 | 84 项继承测试全绿（I1 用修正后预期） | 自动化 |
| 2 | X-1–X-10（含 X-5b）全绿 | 自动化 |
| 3 | `claim_level == min(material)`，不等于平均 | X-6 + 断言 |
| 4 | `SAME_ROOT` 不合并实体、`ML-4` 不写 `SAME_ROOT` | I1 / I5 对照 |
| 5 | `relations[]` 六项齐全，`HUMAN_VERIFIED` 时 `review` 必填 | 缺字段回退测试 |
| 6 | 冲突不减少证据条数 | X-1 + N17 |
| 7 | 冲突不外溢到其他要素 | X-4 |
| 8 | `SHARES_SOURCE` 不产生跨对关系 | X-5 |
| 9 | 要素计数不互相借用 | X-7 |
| 10 | `publishable_subset` 与 `blocking_elements` 无交集 | N14 |
| 11 | 输出不含 `shared_basis` / `evidence_origin_count` | grep |
| 12 | N10–N17 全部 fixture 通过 | 参数化 |
| 13 | 三个核心文件 `git diff --stat` 为空 | CI |

---

## 八、跨版本一致性检查结果

### 8.1 已核实继承项

| # | 检查项 | 结果 |
|---|---|---|
| 1 | I1 预期为 2 ue / 1 根组 / independent=1 | ✅ 本稿 §0.2、§4.2 一致 |
| 2 | I5 预期为 1 ue（`ML-4`） | ✅ 未改为 `SAME_ROOT` |
| 3 | `shared_basis` 已删除 | ✅ 本稿未重新引入 |
| 4 | `relations[]` 为唯一关系结构 | ✅ 并补齐 `element_ids` / `review` / 版本链 |
| 5 | `CONTRADICTS` 保留反面证据 | ✅ 本稿 §1 新增 |
| 6 | 要素级证据计数 | ✅ 本稿 §2 新增 |
| 7 | 冲突分量图结构决定（P5） | ✅ 继承，未改 |
| 8 | underlying 层不默认合并（U1–U5） | ✅ 继承，未改 |
| 9 | 公共后缀 fail-closed（PS-1–PS-6） | ✅ 继承，未改 |
| 10 | 四态 × 四类证明对象 | ✅ 继承，未改 |
| 11 | 双路径 A / B | ✅ 继承，未改 |
| 12 | 两个窄例外不叠加 | ✅ 继承，未改 |

### 8.2 旧概念泄漏检查（本稿）

| 概念 | 应出现次数 | 说明 |
|---|---|---|
| `shared_basis` | 0 | 除「已删除」说明外不得出现 |
| `evidence_origin_count` | 0（除断言） | 已被 `reporting_origin_count` 取代 |
| `independence_verified` | 0 | V2.1.1 已删 |
| `R-ORIGIN-*` | 0 | 已改 `ML-*` |
| `默认合并` | 仅历史说明 | underlying 层已禁 |

### 8.3 一处需你注意的语义收紧

`counts.independent_source_count` 从「claim 级聚合」改为「`min` over material elements」。

- 对单要素 claim：`min` 退化为原值，**84 项继承测试全部不受影响**
- 对多要素 claim：数值会比 V2.1.2.1 的口径**更低**（更保守）
- 理由：复合主张的可信度由最弱的关键要素决定，claim 级聚合会掩盖这一点

如果你的预期是「claim 级仍保留一个聚合值用于报表」，可以另加 `independent_source_count_aggregate`（取各要素之和或最大），但它**不得参与定级**。本稿默认不加。

---

## 九、与 V2.1.2.1 的差异清单

| # | 项 | V2.1.2.1 | V2.1.2.2 | 依据 |
|---|---|---|---|---|
| 1 | `relations[]` 字段数 | 6（缺审核记录） | **10**（+`element_ids` / `review` / `created_at` / `superseded_by`） | §0.3 |
| 2 | `HUMAN_VERIFIED` 关系 | 无审核记录 | `review` 六字段必填，缺一即回退 | §0.3 |
| 3 | 关系版本 | 无 | `superseded_by` 链，不删旧记录 | §0.3 |
| 4 | 冲突中的证据 | **剔除**（`cand -=`） | **保留**，只标 `counted=false` | §1.2 |
| 5 | 冲突作用域 | 隐含 claim 级 | **显式 `ELEMENT` 默认** | §1.2 / §1.6 |
| 6 | 冲突原因 | 单一（CONTRADICTS） | **六值枚举**（真冲突/口径/货币/时间/归因/版本） | §1.3 |
| 7 | 冲突状态 | 无 | **四态** UNRESOLVED / RESOLVED / NOT_A_TRUE_CONFLICT / NEEDS_HUMAN_REVIEW | §1.4 |
| 8 | 冲突历史 | 无 | `conflict_history[]` 追加保存 | §1.5 |
| 9 | 冲突解除 | 无机制 | `resolution_evidence_ids` + 人工审核记录 | §1.5 |
| 10 | 证据计数粒度 | **claim 级** | **element 级** | §2 |
| 11 | 复合主张等级 | claim 级单一等级 | **`min` over material elements** | §2.7 |
| 12 | 要素类型 | 无 | **九值 `element_type`** + `is_material` 程序判定 | §2.3 |
| 13 | 拆分发布 | 无 | **`publishable_subset` / `blocking_elements` / `reduced_claim_text`** | §2.8 |
| 14 | 根组计算 | `root_groups(claim)` | **`root_groups(claim, element)`** | §2.5 |
| 15 | `SHARES_SOURCE` | 按组排除（隐含传递） | **逐对排除，不传递** | §3 |
| 16 | 排除原因标记 | 单一 | 区分 `UNRESOLVED_RELATION` / `SHARED_SOURCE_REVIEW` / `CONFLICT_UNRESOLVED` | §3.4 |
| 17 | `counts.independent_source_count` | claim 级聚合 | **`min` over material elements** | §4.3 |
| 18 | 不变量 | N1–N9 | **+N10–N17** | §5.2 |
| 19 | 测试 | 84 项 | **+11 项（X-1–X-10、X-5b）** | §7.2 |
| 20 | V2.1.2.1 文件 | — | **原样保留，未修改** | §0.4 |

---

## 十、尚未解决的能力限制

| # | 限制 | 影响 | 缓解 | 状态 |
|---|---|---|---|---|
| **C-1** | 无 PDF 解析库（`requirements.txt` 仅 `requests` + `google-genai`） | Path B 的 `R-UE1` 无法验证；官方规则文件/判决书读不了 → E4 难达成 | 只支持 HTML + 纯文本；PDF 标 `fetch_status=partial` | **未解决** |
| **C-2** | 无 HTML 正文抽取库 | `supporting_evidence_span` 抽不到 → 要素级 link 建不起来 → 计数普遍为 0 | 优先 `manual_evidence`；正文 <300 字符标 `extract_failed` | **未解决** |
| **C-3** | 要素拆分依赖模型 | 拆得过粗 → 退回 claim 级漏洞；拆得过细 → 噪声 | 程序校验：`ACTION`/`AMOUNT`/`TERM` 必须各有独立要素 | 部分缓解 |
| **C-4** | `element_type` 与 `is_material` 由模型提议 | 把 `AMOUNT` 标成非必要 → 绕过 `min` 约束 | 程序规则强制 `ACTOR/ACTION/OUTCOME` 为 material；`AMOUNT` 等在 `claim_origin.span` 中出现即强制 material | 部分缓解 |
| **C-5** | `TEMPORAL_PROGRESSION` 的判定阈值 | 时间差大但实际是矛盾，会被误判为进展 | 需「进展证据」（如后续报道明确提到前次报价），否则进 `NEEDS_HUMAN_REVIEW` | 部分缓解 |
| **C-6** | 要素级计数使计算量上升 | 多要素 claim 的 root_groups 需按要素重算 | 复用 ue 关系图，只改投影集合 | 可接受 |
| **C-7** | `reduced_claim_text` 由程序裁剪 | 裁剪后语句可能不通顺 | 输出为「约束说明」而非成稿；成稿仍由内容生产环节写 | 设计取舍 |
| **C-8** | 四态 + 要素级 + 冲突四态，人工负担进一步上升 | 达成率下降 | 输出「待补材料清单」按要素分组 | **需产品决策** |
| **C-9** | 84 项继承测试 + 11 项新增，回归成本高 | 每次改动需全跑 | 按模块分组，CI 分层执行 | 可接受 |

**C-1 与 C-2 是根本性的**：它们决定要素级 link 能不能建起来。如果抽不到 `supporting_evidence_span`，`element_evidence_links` 为空，`by_element` 全为 0，整条 claim 落到 E0。这不是规则问题，是能力问题。

---

## 十一、文件清单（**本次不修改**）

### 11.1 相对 V2.1.2.1 新增

| 路径 | 职责 |
|---|---|
| `tools/topic_verifier/elements.py` | **要素拆分校验 + `element_type` / `is_material` 程序判定 + 要素级 link 构建** |
| `tools/topic_verifier/conflicts.py` | **冲突识别 + 六值 `conflict_reason` + 四态 `conflict_status` + `conflict_history` + 解除机制** |
| `tests/test_tv_elements.py` | **X-6 / X-7 / X-8 / X-9 / X-10 + 要素拆分校验** |
| `tests/test_tv_conflicts.py` | **X-1 / X-2 / X-3 / X-4 + 冲突保留 + 作用域隔离** |

### 11.2 职责调整

| 路径 | 调整 |
|---|---|
| `tools/topic_verifier/models.py` | 新增 `Element` / `ElementEvidenceLink` / `Conflict` 结构 |
| `tools/topic_verifier/relations.py` | 新增 `element_ids` / `review` / 版本链；`SHARES_SOURCE` 改逐对 |
| `tools/topic_verifier/counters.py` | 计数下沉到要素级；新增 N10–N17 |
| `tools/topic_verifier/levels.py` | `min` over material elements；`publishable_subset` 裁剪 |
| `tools/topic_verifier/gate.py` | 要素级闸门 + 拆分发布 |
| `tools/topic_verifier/report.py` | 输出 `by_element` / `blocking_elements` / `reduced_claim_text` / 待补材料清单 |
| `tests/test_tv_relations.py` | 新增 X-5 / X-5b（非传递） |
| `tests/test_tv_counters.py` | 新增 N10–N17 |

### 11.3 不新增依赖

仍只用 `requests` + 标准库。`C-1` / `C-2` 的能力缺口**不在本次解决**。

---

## 十二、本次工作边界与检查

### 12.1 允许的操作（已执行）

- 阅读 `DESIGN_V2_1_2_1_TOPIC_VERIFIER.md`
- 新建本文档
- 只读核对 `relations[]` schema 的六项表达能力

### 12.2 禁止的操作（未执行）

| 项 | 状态 |
|---|---|
| 修改任何 Python 代码 | 未修改 |
| 修改 `bot.py` / `evidence.py` / `ai_provider.py` | 未修改 |
| 修改 `state.json` | 未修改 |
| **修改 `DESIGN_V2_1_2_1_TOPIC_VERIFIER.md`** | **未修改**（按要求原样保留） |
| 创建开发分支 | 未创建 |
| `fetch` / `checkout` | 未执行 |
| 修改生产目录 | 未访问 |
| 修改 Secrets / Webhook / cron-job.org | 未接触 |
| `push` / `merge` / `deploy` | 未执行 |
| 新增付费 API | 未新增 |
| 接入 Telegram / 生产工作流 | 未接入 |

### 12.3 本次唯一写入

`docs/reports/DESIGN_V2_1_2_2_TOPIC_VERIFIER.md`（新增，未跟踪）。

---

**设计收口完成。不提出 V2.1.2.3，不进入开发。等待审核。**
