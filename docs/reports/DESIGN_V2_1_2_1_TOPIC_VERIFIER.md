# `topic_verifier` 设计文档 V2.1.2.1

**状态**：设计稿，等待审核。**未修改任何代码，未创建分支，未执行任何 Git 分支操作。**
**基准**：`DESIGN_V2_1_2_TOPIC_VERIFIER.md`（主体架构保留）+ V2.1.2 最终勘误指令四项。
**定位**：定点勘误，**不增加新功能模块**，不改动已认可的架构。

---

## 0. 修订范围与继承清单

### 0.1 本次只改四项

| # | 问题 | 改动实质 |
|---|---|---|
| 1 | MUST/CANNOT 冲突处理依赖边序 | 改为**连通分量**判定，与遍历顺序无关 |
| 2 | underlying 层 `POSSIBLE_LINK` 默认合并 | **删除该安全网**，两层统一三分类；未解决关系改为「不得计数」 |
| 3 | 缺少底层证据之间的依赖关系 | 新增五种关系 `SAME_ROOT` / `DERIVED_FROM` / `SHARES_SOURCE` / `INDEPENDENT_OF` / `CONTRADICTS` |
| 4 | 公共后缀处理不安全 | `extract_domain()` 使用边界显式化；fail-closed；声明后缀数据来源与版本 |

### 0.2 继承不变（V2.1.2 全部保留）

| 项 | 状态 |
|---|---|
| E0–E4 定义与判据 | 不变 |
| 多对多模型（Record / ReportingOrigin / UnderlyingEvidence / ClaimEvidenceLink） | 不变 |
| 一手材料双路径 A / B、`document_assertion_type` | 不变 |
| 四类独立性证明对象 × 四态 | 不变 |
| `FACT_ABOUT_STATEMENT` 闸门 `E1_ATTRIBUTED_STATEMENT` | 不变 |
| 官方公告窄例外 `E1_OFFICIAL_DIRECT_ATTRIBUTED` | 不变 |
| 两个例外不得叠加 | 不变 |
| 第三方分析不参与事实等级升级 | 不变 |
| 独立性默认不成立 | 不变 |
| 禁止付费 API、零新增依赖 | 不变 |
| `MUST_LINK` 六条（`ML-1`~`ML-6`）、`CANNOT_LINK` 四条（`CL-1`~`CL-4`）判定 | 不变，仅改变**冲突处理方式** |
| 数学不变量 M1/M4/M6/M8/M9 保留、M2/M3/M5 已删除、N1–N7 | 不变（新增 N8、N9，见 §5） |

---

## 一、冲突分量处理（与边序无关）

### 1.1 V2.1.2 的缺陷

V2.1.2 规则 3/4 是「每次 union 前检查笛卡尔积，冲突则拒绝该次 union」。这会产生**顺序依赖**：

```
输入：MUST_LINK(A,B), MUST_LINK(B,C), CANNOT_LINK(A,C)

按边序 [A-B, B-C] 处理：
  union(A,B) → {A,B}；检查 {A,B}×{C} 无冲突 → union → {A,B,C}
  结果：三者合一

按边序 [B-C, A-B] 处理：
  union(B,C) → {B,C}；检查 {A}×{B,C} 含 CANNOT_LINK(A,C) → 拒绝
  结果：{B,C} 合一，A 独立
```

同一份输入，两种结果。这违反了「报告可复现」的基本要求，也意味着**合并结果由边的遍历顺序决定**，而不是由证据决定。

### 1.2 修正：两阶段算法

```
阶段 1（建图，不合并）
  用全部 MUST_LINK 边构建无向图 G。
  POSSIBLE_LINK 与 CANNOT_LINK 不进 G，另存为边集。

阶段 2（求连通分量）
  对 G 求连通分量（并查集或 BFS，结果与边序无关）。
  连通分量由图的拓扑结构唯一确定 —— 这是顺序无关性的来源。

阶段 3（分量级冲突判定）
  对每个分量 K：
    若 ∃ CANNOT_LINK 边 (u,v) 满足 u ∈ K 且 v ∈ K：
        K 标记 CONFLICTING_COMPONENT
        K 内**全部成员**冻结：不合并、不建 origin、不计数
        全部标记 NEEDS_HUMAN_REVIEW
    否则：
        K 正常合并为 1 个 reporting origin
```

**关键**：判定单位从「单条边」提升到「整个连通分量」。只要分量内部存在任何一对 `CANNOT_LINK`，整个分量都不合并——不挑边、不保留「看起来更可信」的那条。

### 1.3 冻结分量的处理

冻结不等于丢弃。冻结分量的成员：

| 处理 | 规则 |
|---|---|
| 是否合并为 origin | **否**。每个成员各自成为 1 个 origin（`reporting_origin_count` 按成员数计） |
| 是否计入 `independent_source_count` | **否**。全部 `NEEDS_HUMAN_REVIEW`，独立性状态强制 `UNVERIFIED` |
| 是否保留原始记录 | **是**。全部 `record` 原样保留 |
| 是否保留关系边 | **是**。`must_link_edges[]` 与 `cannot_link_edges[]` 全部保留 |
| 是否保留证明材料 | **是**。每条边的 `proof_id` 与材料 URL 保留 |
| 是否保留冲突原因 | **是**。写入 `conflict_reason` |

### 1.4 冻结分量的输出结构

```json
{
  "component_id": "cc_1",
  "status": "CONFLICTING_COMPONENT",
  "member_record_ids": ["rec_a", "rec_b", "rec_c"],
  "member_origin_ids": ["ro_1", "ro_2", "ro_3"],
  "must_link_edges": [
    {"edge_id": "e1", "a": "rec_a", "b": "rec_b", "rule": "ML-1",
     "proof_ids": ["pf_1"], "material_url": "https://..."},
    {"edge_id": "e2", "a": "rec_b", "b": "rec_c", "rule": "ML-5",
     "proof_ids": ["pf_2"], "material_url": "https://..."}
  ],
  "cannot_link_edges": [
    {"edge_id": "e3", "a": "rec_a", "b": "rec_c", "rule": "CL-2",
     "proof_ids": ["pf_3"], "material_url": "https://...",
     "reason": "两篇分别归因到不同具名消息人士（姓名与职务均不同）"}
  ],
  "conflict_reason": "MUST_LINK 连通分量 {rec_a, rec_b, rec_c} 内部存在 CANNOT_LINK(rec_a, rec_c)",
  "resolution": "NEEDS_HUMAN_REVIEW",
  "auto_merged": false,
  "counted_as_independent": false
}
```

`auto_merged` 与 `counted_as_independent` 都是恒为 `false` 的字面常量，防止下游误读。

### 1.5 确定性保证（三条）

| 保证 | 实现 |
|---|---|
| 分量划分与边序无关 | 连通分量由无向图拓扑唯一确定 |
| 输出顺序稳定 | `component_id` 按 `min(member_record_id)` 字典序编号；边列表按 `edge_id` 排序 |
| 报告可复现 | 同一输入集合（任意顺序）→ 字节级相同输出 |

**这是可以测的**：把输入边列表随机打乱 N 次，断言输出 JSON 完全一致。

### 1.6 测试

| # | 输入 | 预期 | 失败原因 |
|---|---|---|---|
| **P2**（修订） | `MUST_LINK(A,B)`、`MUST_LINK(B,C)`、`CANNOT_LINK(A,C)` | 分量 `{A,B,C}` 冻结；`reporting_origin_count=3`；三者 `NEEDS_HUMAN_REVIEW`；`independent_source_count=0`；`cannot_link_edges` 保留；`conflict_reason` 非空 | 若返回 `{A,B}` 合一 + `C` 独立，说明仍在用边序算法 |
| **P5**（新增） | 同 P2，输入边列表打乱 10 次 | 10 次输出**字节级一致**；分量成员集合、冻结状态、`origin` 数全部相同 | 若任一次结果不同，说明存在顺序依赖 |
| **P6**（新增） | `MUST_LINK(A,B)`、`CANNOT_LINK(B,C)`，C 与其他无 MUST_LINK | 分量 `{A,B}` 内部无冲突 → 正常合并为 1 origin；C 独立成 origin；`reporting_origin_count=2` | 若把 C 也算进冻结分量，说明分量划分错误（跨分量的 CANNOT_LINK 不应触发冻结） |
| **P7**（新增） | 两个独立分量各自无冲突，但分量之间存在 `CANNOT_LINK` | 两个分量各自正常合并；`reporting_origin_count=2`；不触发任何冻结 | 若误冻结，说明把跨分量约束当成内部冲突 |

**P6 与 P7 是本次新增的边界**：`CANNOT_LINK` 只在**分量内部**触发冻结。跨分量的 `CANNOT_LINK` 本身已经被「不同分量」满足了，不需要额外动作。若把它也当成冲突，会把大量正常关系误冻结。

---

## 二、两层统一的三类关系（删除跨层默认合并）

### 2.1 V2.1.2 的错误

V2.1.2 §1.6 规定：`POSSIBLE_LINK` 在 origin 层不合并，但在 **underlying 层默认合并**，作为「防止相似稿件被算成独立来源」的安全网。

这条被否决，理由正确：**默认合并等于编造一个未经证明的「同源」结论**。两个证据可能真的独立，只是我们暂时判不出来；把它合并是在无证据的情况下断言它们相同。

而且它与 V2.1.2 自己的原则矛盾——「判不出关系时默认合并」在 underlying 层，但「判不出关系时各自成簇」在 origin 层，同一份不确定性给了两个相反的答案。

### 2.2 修正：两层同构

| 关系 | Reporting Origin 层 | Underlying Evidence 层 |
|---|---|---|
| `MUST_LINK` | 有明确证明才合并 | 有明确证明才合并 |
| `POSSIBLE_LINK` | 只记录候选，**不合并** | 只记录候选，**不合并** |
| `CANNOT_LINK` | 明确禁止合并（分量级冻结） | 明确禁止合并（分量级冻结） |

两层使用**同一套算法**（§1.2 的两阶段 + 分量级冲突判定），不设特例。

### 2.3 未解决关系的处理：不合并，也不计数

删除「默认合并」后，需要新的安全网。新规则不是合并，而是**拒绝计数**：

```
若两个底层证据之间存在未解决的 POSSIBLE_LINK 关系，
则两者都不得计入 independent_source_count。
```

输出字段：

```json
{
  "underlying_evidence_id": "ue_1",
  "unresolved_relations": [
    {"other": "ue_2", "relation": "POSSIBLE_LINK",
     "similarity": 0.82, "reason": "引语高度相似但无法证明同一采访"}
  ],
  "counted_as_independent": false,
  "exclusion_reason": "UNRESOLVED_RELATION"
}
```

### 2.4 三种情形的对比（这是本次修订的核心）

| 情形 | V2.1.2 处理 | V2.1.2.1 处理 | 差别 |
|---|---|---|---|
| A、B 相似 0.82，判不出是否同源 | **合并为 1 个 ue** → 计 1 | **不合并**（2 个 ue）→ **两者都不计数** → 计 0 | 新规则更严格：不宣称同源，也不宣称独立 |
| A、B 有 `ML-*` 材料证明同源 | 合并 → 计 1 | 合并 → 计 1 | 相同 |
| A、B 有 `CL-*` 材料证明不同源 | 不合并 → 计 2 | 不合并 → 计 2 | 相同 |

**新规则更严格**：中间那一行从「计 1」变成「计 0」。这不是过度保守——它的意思是「我们既不能证明它们相同，也不能证明它们不同，所以两者都不能作为独立证据」。这是唯一诚实的处理。

### 2.5 解除条件

未解决关系可以被**正面证据**解除，只有两条路：

| 解除方式 | 条件 |
|---|---|
| 补 `MUST_LINK` 材料 | 命中 `ML-1`~`ML-6` 任一 → 合并为 1 个 ue |
| 补 `CANNOT_LINK` 材料 | 命中 `CL-1`~`CL-4` 任一 → 保持 2 个 ue，均可计数 |
| 补 `INDEPENDENT_OF` 材料（§3） | 见 §3.5，可解除未解决关系 |

没有材料就只能停在「不计数」。这是设计意图，不是缺陷。

### 2.6 测试

| # | 输入 | 预期 |
|---|---|---|
| **U1** | 两个 ue 相似度 0.82，无 `ML-*` / `CL-*` 材料 | 2 个 ue；两者均 `UNRESOLVED_RELATION`；`independent_source_count=0`；`level=E1` |
| **U2** | 同 U1，但补一条 `ML-1` 材料 | 合并为 1 个 ue；`underlying_evidence_count=1` |
| **U3** | 同 U1，但补一条 `CL-2` 材料 | 2 个 ue；两者均可计数（若独立性证明齐全）；`independent_source_count=2` |
| **U4** | 3 个 ue 链式 `POSSIBLE_LINK`（A~B, B~C, A≁C） | 3 个 ue；全部 `UNRESOLVED_RELATION`；`independent_source_count=0` |
| **U5** | 5 个 ue，其中 2 个有未解决关系，另 3 个干净 | 3 个可计数 → `independent_source_count=3`；若其余条件满足则 E3（证明规则可优雅降级） |

**U5 是关键**：规则不能把整批证据一票否决，只能排除有问题的那些。

---

## 三、底层证据依赖关系

### 3.1 问题

V2.1.2 有一个隐含假设：`underlying_evidence_id` 不同就意味着独立。这是错的。

两份采访记录是两个不同的 `ue`，但如果它们记录的都是**同一个球员对同一件事的同一句话**，它们不是两份独立证据——是一份证据被记录了两次。

### 3.2 五种关系

| 关系 | 含义 | 方向 | 对独立计数的影响 |
|---|---|---|---|
| `SAME_ROOT` | 同一根本来源 | 无向 | **不独立**：归为同一根组，整组计 1 |
| `DERIVED_FROM` | A 派生自 B（引用、转述、基于 B 计算） | 有向 A→B | **A 不独立**：A 不计，B 保留 |
| `SHARES_SOURCE` | 共享部分来源（如都引用同一财报的同一章节，但各有其他材料） | 无向 | **双方均不计**（部分依赖 = 不能当独立） |
| `INDEPENDENT_OF` | 有材料证明彼此独立 | 无向 | **可计入**，且可解除未解决关系 |
| `CONTRADICTS` | 相互矛盾 | 无向 | **不计入独立**，且触发冲突检查 |

### 3.3 关系表结构

```json
{
  "relation_id": "rel_1",
  "from_ue": "ue_1",
  "to_ue": "ue_2",
  "relation_type": "SAME_ROOT | DERIVED_FROM | SHARES_SOURCE | INDEPENDENT_OF | CONTRADICTS",
  "claim_ids": ["c1"],
  "evidence": {
    "proof_ids": ["pf_10"],
    "material_url": "https://...",
    "detail": "两份采访记录均只引述球员本人的同一段陈述"
  },
  "status": "UNVERIFIED | MODEL_CANDIDATE | DOCUMENTED | HUMAN_VERIFIED"
}
```

**`claim_ids` 必填**：独立性必须按具体 claim 判断。同两个 `ue` 对 claim c1 是 `SAME_ROOT`，对 claim c2 可能是 `INDEPENDENT_OF`。关系是 claim 级的，不是 ue 级的。

**字段取代说明**：V2.1.2 §3.4 的 `underlying_origins[].shared_basis` 字段**删除**，由本节的 `relations[]` 表取代。理由：`shared_basis` 只能表达「这簇共享什么」，无法表达方向（`DERIVED_FROM` 有向）、无法表达 claim 作用域、无法承载四态证明材料。实现时不得两套并存。

**`status` 用四态**：与独立性证明同一套机制。只有 `DOCUMENTED` / `HUMAN_VERIFIED` 的关系才参与计数；`MODEL_CANDIDATE` 视为未解决。

### 3.4 按 claim 计数独立底层证据

```
count_independent(claim_id):

  cand = { ue : ∃ link(claim_id, ue), support_type ∈ {direct, partial} }

  # 1. 剔除矛盾
  cand -= { ue : ∃ DOCUMENTED CONTRADICTS 关系连到 cand 内另一 ue }
  （同时触发 conflict 检查）

  # 2. 剔除未解决关系（§2.3）
  unresolved = { ue : ∃ POSSIBLE_LINK 关系连到 cand 内另一 ue,
                      且无 DOCUMENTED 的 MUST_LINK / CANNOT_LINK / INDEPENDENT_OF 覆盖 }
  cand -= unresolved

  # 3. 派生折叠（DERIVED_FROM 有向）
  for (a → b) in DOCUMENTED DERIVED_FROM within cand:
      cand.discard(a)          # a 是派生物，不单独计数

  # 4. 根组合并（SAME_ROOT 无向）
  groups = union_find(cand, DOCUMENTED SAME_ROOT edges)

  # 5. 部分共享剔除（SHARES_SOURCE 无向）
  for g in groups:
      if ∃ DOCUMENTED SHARES_SOURCE 边，其一端在 g 内:
          g.countable = False

  # 6. 计数
  return |{ g ∈ groups :
             g.countable
             ∧ ∃ ue ∈ g with ue.independence_status ∈ {DOCUMENTED, HUMAN_VERIFIED}
             ∧ best_quality(g) 达可靠门槛 }|
```

### 3.5 `INDEPENDENT_OF` 的覆盖能力

`INDEPENDENT_OF` 是唯一的**正面**关系，它做两件事：

1. **解除未解决关系**：A 与 B 有 `POSSIBLE_LINK`（未解决），但另有一条 `DOCUMENTED` 的 `INDEPENDENT_OF(A,B)` → 未解决状态被覆盖，两者均可计数。
2. **不解除根组**：A 与 B 有 `DOCUMENTED SAME_ROOT`，同时有 `DOCUMENTED INDEPENDENT_OF` → **矛盾**，按 `CONFLICTING_RELATION` 处理，两者均不计数并进人工复核。

第 2 条很重要：正面证据不能覆盖更具体的负面证据。`SAME_ROOT` 说明它们有共同的根，`INDEPENDENT_OF` 说明它们独立——两者不能同时为真，只能进人工。

### 3.6 测试 A / B / C（用户指定）

#### 测试 A：两篇媒体分别采访同一名球员

**输入**：
- `ue_1` = BBC 采访记录（`evidence_type=RECORDING`，`evidence_identity=interview_bbc_001`）
- `ue_2` = The Athletic 采访记录（`evidence_identity=interview_ath_002`）
- claim `c1` = 「球员已与该俱乐部签约」（`FACT_ABOUT_WORLD`）
- 关系：`SAME_ROOT(ue_1, ue_2)`，`status=DOCUMENTED`，detail「两份记录均只引述球员本人对签约事实的陈述」

**预期**：
- `underlying_evidence_count = 2`（两份材料确实存在）
- 根组 = 1 → `independent_source_count(c1) = 1`
- `level(c1) ≤ E2`
- **断言**：`independent_source_count != 2`

**失败原因**：若计为 2，说明按 `ue_id` 不同就判独立，未检查 `SAME_ROOT`。

**对照**：若同一批材料，claim 换成 `c2` = 「球员向 BBC 作了该陈述」（`FACT_ABOUT_STATEMENT`），则 `ue_1` 本身就是 c2 的原始证据，`independent_source_count(c2) = 1` 且可支撑 E1/E2——**等级互不影响**，这正是 `claim_evidence_model` 的隔离作用。

#### 测试 B：两家媒体取得不同原始文件，但来自同一未核实数据源

**输入**：
- `ue_1` = 文件 A（`evidence_type=PRIMARY_DOCUMENT`，`evidence_identity=doc_aaa`）
- `ue_2` = 文件 B（`evidence_identity=doc_bbb`）
- 关系：`SAME_ROOT(ue_1, ue_2)`，detail「两份文件均源自同一未独立核实的数据提供方 X」

**预期**：
- `underlying_evidence_count = 2`
- 根组 = 1 → `independent_source_count = 1`
- **不得 E3**
- **断言**：`level != "E3"`

**失败原因**：若按「两份不同文件 = 两个独立来源」升级，说明只看文件数量不看来源基础。

#### 测试 C：两份底层证据有明确不同的来源基础

**输入**：
- `ue_1`、`ue_2`，各自 `independence_status=DOCUMENTED`
- 关系：`INDEPENDENT_OF(ue_1, ue_2)`，`status=DOCUMENTED`，附材料

**预期**：
- `independent_source_count = 2`
- 其余条件满足（`detail_gaps` 空、无冲突、`best_quality` 达门槛）→ **E3**
- **断言**：`level == "E3"`

**失败原因**：若仍判 E2，说明 `INDEPENDENT_OF` 未被识别为正面证据。

### 3.7 补充测试

| # | 输入 | 预期 |
|---|---|---|
| **D1** | `DERIVED_FROM(ue_2 → ue_1)` DOCUMENTED，两者均支持 c1 | `ue_2` 被折叠；`independent_source_count=1`（只有 ue_1） |
| **D2** | `SHARES_SOURCE(ue_1, ue_2)` DOCUMENTED | 两者均不计；`independent_source_count=0` |
| **D3** | `CONTRADICTS(ue_1, ue_2)` DOCUMENTED | 两者均不计；触发 `HARD_CONFLICT`；`level=E0` |
| **D4** | `SAME_ROOT` 与 `INDEPENDENT_OF` 同时 DOCUMENTED（矛盾） | `CONFLICTING_RELATION`；两者均不计数；进人工复核；不自动选一个 |
| **D5** | 同一对 ue，对 c1 是 `SAME_ROOT`，对 c2 是 `INDEPENDENT_OF` | 两 claim 分别计数：`c1` 计 1、`c2` 计 2；互不影响 |

**D5 是「独立性必须按具体 Claim 判断」的回归锚点。**

---

## 四、公共后缀与 `publisher_id` 安全处理

### 4.1 `extract_domain()` 的实际边界（只读核实）

`evidence.py:132` 的实现：

```python
parts = host.split(".")
if len(parts) <= 2:
    return host
if ".".join(parts[-2:]) in _MULTI_LABEL_SUFFIXES:
    return ".".join(parts[-3:])
return ".".join(parts[-2:])
```

`_MULTI_LABEL_SUFFIXES`（`evidence.py:88`）**只有 7 项**：

```python
("co.uk", "org.uk", "ac.uk", "com.au", "co.jp", "com.br", "co.nz")
```

**已核实的行为**：

| 输入 | 输出 | 是否正确 |
|---|---|---|
| `www.bbc.co.uk` | `bbc.co.uk` | ✅ |
| `sport.skysports.com` | `skysports.com` | ✅ |
| `news.google.com` | `news.google.com` | ✅（`parts[-2:]`=`google.com`，取三段的退化结果仍正确） |
| `sport.example.co.za` | **`co.za`** | ❌ 把公共后缀当成域名 |
| `news.example.com.mx` | **`com.mx`** | ❌ |
| `x.example.co.in` | **`co.in`** | ❌ |
| `y.example.com.sg` | **`com.sg`** | ❌ |

### 4.2 危害路径

`co.za` 成为 `publisher_id` 后：

1. 所有 `.co.za` 站点共享同一 `publisher_id`
2. `ML-6`（同 `publisher_id` + 同事件 + 材料完全相同）会被误触发
3. 不同媒体的 origin 被错误合并 → `reporting_origin_count` 偏低
4. 更糟：`CL-*` 判定中的「不同发布方」条件也会失效

这是**静默错误**——报告看起来正常，但底层合并错了。

### 4.3 修正：`normalize_publisher()` 的前置校验

```
normalize_publisher(url) -> (publisher_id, status, reason)

1. host = _host(url)                      # 原始主机名
2. reg  = extract_domain(url)             # 可注册域名（现有能力）
3. 若 reg 为空                             → UNKNOWN, reason="empty_host"
4. 若 reg 只有一个标签（如 "localhost"）     → UNKNOWN, reason="no_registrable_domain"
5. 若 reg ∈ PUBLIC_SUFFIX_SET             → UNKNOWN, reason="bare_public_suffix"
6. 若 reg 匹配 BARE_SL_SUFFIX_PATTERN     → UNKNOWN, reason="bare_second_level_suffix"
7. 若 reg ∈ ALIAS_REGISTRY                → 用 registry 的 publisher_id
8. 否则                                    → publisher_id = reg, status=SUPPORTED
```

**`BARE_SL_SUFFIX_PATTERN`**（应对不完整后缀表的核心启发式）：

```
^(co|com|org|net|gov|edu|ac|or|ne|go|gob|mil|int|info|biz)\.[a-z]{2}$
```

命中即判定「`extract_domain()` 只取到了二级公共后缀，真实注册域名未知」→ UNKNOWN。

这一条不需要完整 PSL 就能拦住 `co.za` / `com.mx` / `co.in` / `com.sg` / `com.tr` / `co.kr` / `com.hk` / `co.th` 等绝大多数常见情形。

### 4.4 `UNKNOWN` 的表示：不合并

V2.1.2 的 PA-5 写「`publisher_count` 按 UNKNOWN 计 1（不展开）」。**本次修正**：这会让所有无法识别的站点共享同一身份，反而制造了错误的「同发布方」关系。

新规则：

```
publisher_id = "unknown:" + host        # 每个 host 独立
qualifies_as_reliable = false
never_merged_with_anything = true
```

这样：

- `publisher_count` 按不同 host 计（准确反映「有多少个未知发布方」）
- `ML-6` 不会跨 unknown 触发（ID 不同）
- 审计时能看出具体是哪个域名没识别出来

### 4.5 后缀数据来源与版本（必须声明）

```python
PUBLIC_SUFFIX_SOURCE   = "local_static_list"     # 不使用第三方 PSL 库
PUBLIC_SUFFIX_VERSION  = "2026-11-09"
PUBLIC_SUFFIX_COVERAGE = "partial"               # 明确标注不完整
SUPPORTED_SUFFIXES = {
    "co.uk", "org.uk", "ac.uk", "com.au", "co.jp", "com.br", "co.nz",
    # 本次显式补充（仍不完整）
    "co.za", "com.mx", "co.in", "com.sg", "com.hk", "co.kr", "com.tr",
}
UNSUPPORTED_BEHAVIOR = "FAIL_CLOSED"             # 未知后缀一律 UNKNOWN，禁止猜测
```

**三条硬规则：**

1. **不引入第三方 PSL 库**（遵守零新增依赖）。因此后缀表必然不完整。
2. **不完整必须显式化**：`PUBLIC_SUFFIX_COVERAGE = "partial"` 写入报告元数据。
3. **失败关闭**：任何无法确定的情形返回 `UNKNOWN`，**禁止用启发式猜测归并**。

### 4.6 测试

| # | 输入 | 预期 | 失败原因 |
|---|---|---|---|
| **PA-1** | `www.bbc.co.uk` vs `bbc.co.uk` | 同一 `publisher_id = bbc.co.uk` | — |
| **PA-2** | `sport.skysports.com` vs `skysports.com` | 同一 `publisher_id = skysports.com` | — |
| **PA-3** | `bbc.co.uk` + `bbc.com`（alias registry 已核实） | 同一 `publisher_id = pub_bbc`；`verified_aliases` 含两者 | 若未归并，说明 registry 未生效 |
| **PA-4** | 同一母公司旗下两家独立媒体 | 两个不同 `publisher_id`；`parent_company_id` 相同 | 若合并，违反规则 3 |
| **PS-1** | `sport.example.co.za` | `publisher_id = "unknown:sport.example.co.za"`；**断言 `!= "co.za"`** | 若返回 `co.za`，说明 §4.3 第 5/6 步缺失 |
| **PS-2** | `news.example.com.mx` | `unknown:news.example.com.mx`；**断言 `!= "com.mx"`** | 同上 |
| **PS-3** | `x.example.co.in` | `unknown:x.example.co.in`；**断言 `!= "co.in"`** | 同上 |
| **PS-4** | `y.example.com.sg` | `unknown:y.example.com.sg`；**断言 `!= "com.sg"`** | 同上 |
| **PS-5** | 两个不同 `.co.za` 站点 | 两个**不同**的 `unknown:*` ID；`publisher_count=2`；**断言不触发 `ML-6`** | 若共享 ID，说明 UNKNOWN 被合并 |
| **PS-6** | `PUBLIC_SUFFIX_COVERAGE` 写入报告 | 报告元数据含 `"partial"` 与 `SUPPORTED_SUFFIXES` 版本 | 若缺失，说明覆盖度未显式化 |

---

## 五、计数器与不变量的连带更新

### 5.1 `independent_source_count` 公式（V2.1.2.1 版）

```
independent_source_count(claim) =
  | { g ∈ root_groups(claim) :
        g.countable
        ∧ ∃ ue ∈ g with ue.independence_status ∈ {DOCUMENTED, HUMAN_VERIFIED}
        ∧ 该 ue 的支撑路径通过 §5 双路径核验（A 或 B）
        ∧ best_quality(g) 达可靠门槛
        ∧ g 内无未解决 POSSIBLE_LINK 对外关系 } |
```

新增了两个过滤条件：**根组**（§3）与**未解决关系**（§2）。

### 5.2 不变量更新

V2.1.2 的 M1–M9 与 N1–N7 全部保留，新增两条：

| # | 断言 | 证明 |
|---|---|---|
| **N8** | `independent_source_count(claim) <= |root_groups(claim)|` | 独立来源按根组计数，组数上界 |
| **N9** | `|root_groups(claim)| <= underlying_evidence_count(claim)` | 根组是对 ue 的划分（细化） |

**注意 N8 与 N9 的关系**：`SAME_ROOT` 合并会让根组数小于 ue 数，所以 `independent <= 根组 <= ue`。这与 M6 一致，但路径不同——M6 只按 `ue_id` 去重，N8/N9 追加了根组维度。

**M6 是否仍然成立**：成立（`independent <= ue`），因为 `根组 <= ue` 且 `independent <= 根组`。M6 变成 N8/N9 的推论，但保留为独立断言无害。

### 5.3 受影响需重算的既有测试

| 原测试 | V2.1.2 预期 | V2.1.2.1 预期 | 原因 |
|---|---|---|---|
| **P2** | 拒绝该次 union，两集合 `NEEDS_HUMAN_REVIEW` | **整个分量冻结**，`origin=3`，全部不计数 | §1.2 |
| **I1** | 2 origin、**1 ue**、`independent=1`、`shared_basis=["SAME_SOURCE_PERSON"]` | 2 origin、**2 ue**、**1 根组**、`independent=1`、关系 `SAME_ROOT(DOCUMENTED)` | §2.2 删除默认合并：两次独立采访是**两份材料**，不得合并为 1 个 ue；独立性靠根组归并表达，不靠合并实体 |
| **I5** | `underlying=1`，`independent<=1` | **不变** | 同一份材料属 `ML-4`（同文件），走 `MUST_LINK` 合并为 1 ue —— 与 `SAME_ROOT` 是两条不同路径 |
| **N-T3** | 5 origin 引同一财报 → `ue=1`、`independent=1` | **不变** | 同上，`ML-4` 合并 |
| **C6**（PA 三转） | `origin=1`、`independent=0` | **不变** | 同通稿 → `ML-1` 合并 |
| **U1–U5** | 不存在 | 新增 | §2.6 |
| **A/B/C、D1–D5** | 不存在 | 新增 | §3.6 / §3.7 |

**I1 与 I5 的区分必须写进实现注释**，这是本次最容易搞混的一处：

| 场景 | 关系 | 处理 | `ue` 数 | 根组 |
|---|---|---|---|---|
| 两家媒体引用**同一份文件** | `ML-4` | 合并实体 | **1** | 1 |
| 两家媒体**各自采访同一人** | `SAME_ROOT` | 不合并，并根组 | **2** | 1 |

两者都导致 `independent=1`，但中间量不同。若把 `SAME_ROOT` 实现成合并，会丢掉「材料确实有两份」这个事实，也会让 `underlying_evidence_count` 失真。

---

## 六、完整差异清单

| # | 项 | V2.1.2 | V2.1.2.1 | 依据 |
|---|---|---|---|---|
| 1 | 冲突判定单位 | 单条 union 边 | **MUST_LINK 连通分量** | 勘误 1 |
| 2 | 顺序依赖 | 存在（边序决定结果） | **消除**（拓扑唯一确定） | 勘误 1 |
| 3 | 冲突分量处理 | 拒绝该次 union | **整分量冻结**，成员各自成 origin | 勘误 1 |
| 4 | 选择性合并 | 隐式允许（先到先得） | **明确禁止** | 勘误 1 |
| 5 | 冻结分量保留 | 部分 | **全部**：记录 / 边 / 材料 / 冲突原因 | 勘误 1 |
| 6 | 跨分量 `CANNOT_LINK` | 未明确 | **不触发冻结**（P6/P7） | 本稿 §1.6 |
| 7 | underlying 层 `POSSIBLE_LINK` | **默认合并** | **不合并** | 勘误 2 |
| 8 | 两层算法 | 不一致（origin 各自成簇 / underlying 默认合并） | **同构**（同一套两阶段算法） | 勘误 2 |
| 9 | 未解决关系处理 | 合并（编造同源） | **不合并 + 不计数** | 勘误 2 |
| 10 | 未解决关系输出 | 无 | `unresolved_relations[]` + `exclusion_reason` | 勘误 2 |
| 11 | 底层证据依赖关系 | 无 | **五种**：SAME_ROOT / DERIVED_FROM / SHARES_SOURCE / INDEPENDENT_OF / CONTRADICTS | 勘误 3 |
| 12 | 独立性判定粒度 | 隐含按 ue | **显式按 claim**（`relation.claim_ids` 必填） | 勘误 3 |
| 13 | 「不同 ue = 独立」 | 隐含假设 | **明确否定** | 勘误 3 |
| 14 | 根组计数 | 无 | `independent <= 根组 <= ue`（N8/N9） | 勘误 3 |
| 15 | `INDEPENDENT_OF` 能力 | 无 | 解除未解决关系；**不能**覆盖 `SAME_ROOT`（D4） | 本稿 §3.5 |
| 16 | `extract_domain()` 边界 | 已识别风险，未给方案 | **前置五步校验 + 二级后缀启发式** | 勘误 4 |
| 17 | 公共后缀识别 | 依赖 `_MULTI_LABEL_SUFFIXES`（7 项） | 增加 `BARE_SL_SUFFIX_PATTERN` 兜底 | 勘误 4 |
| 18 | 无法识别时 | 部分场景返回公共后缀 | **一律 UNKNOWN** | 勘误 4 |
| 19 | `UNKNOWN` 表示 | 合并为单个 UNKNOWN | **`unknown:{host}`，各自独立** | 勘误 4 |
| 20 | 后缀数据来源 | 未声明 | `PUBLIC_SUFFIX_SOURCE` / `VERSION` / `COVERAGE=partial` | 勘误 4 |
| 21 | 失败模式 | 隐式 | **`FAIL_CLOSED` 显式声明** | 勘误 4 |
| 22 | 测试 | P1–P4、U 无、A/B/C 无、PS 无 | **+P5/P6/P7、U1–U5、A/B/C、D1–D5、PS-1–PS-6** | 勘误验收 |

---

## 七、新增测试矩阵汇总

### 7.1 冲突分量（4 项）

| # | 场景 | 关键断言 |
|---|---|---|
| P2 | MUST(A,B) + MUST(B,C) + CANNOT(A,C) | 分量冻结；`origin=3`；`independent=0`；`auto_merged=false` |
| P5 | 同 P2，边序打乱 10 次 | 10 次输出**字节级一致** |
| P6 | MUST(A,B) + CANNOT(B,C)，C 孤立 | `{A,B}` 正常合并；`origin=2`；不冻结 |
| P7 | 两个无内部分量 + 分量间 CANNOT | 各自合并；`origin=2`；不冻结 |

### 7.2 未解决关系（5 项）

| # | 场景 | 关键断言 |
|---|---|---|
| U1 | 相似 0.82，无材料 | 2 ue；均 `UNRESOLVED_RELATION`；`independent=0`；`level=E1` |
| U2 | 同 U1 + `ML-1` 材料 | 合并；`ue=1` |
| U3 | 同 U1 + `CL-2` 材料 | 2 ue；均可计数 |
| U4 | 3 ue 链式 POSSIBLE | 3 ue；全部排除；`independent=0` |
| U5 | 5 ue，2 个有问题、3 个干净 | `independent=3`；可 E3 |

### 7.3 依赖关系（8 项）

| # | 场景 | 关键断言 |
|---|---|---|
| A | 两篇采访同一球员 | `ue=2`、根组=1、`independent=1`、`level<=E2`；断言 `!=2` |
| B | 两份文件同一未核实数据源 | `ue=2`、`independent=1`；断言 `level != E3` |
| C | 两份证据明确不同来源 | `independent=2`；`level=E3` |
| D1 | `DERIVED_FROM` | 派生方折叠；`independent=1` |
| D2 | `SHARES_SOURCE` | 双方不计；`independent=0` |
| D3 | `CONTRADICTS` | 双方不计；`HARD_CONFLICT`；`level=E0` |
| D4 | `SAME_ROOT` + `INDEPENDENT_OF` 并存 | `CONFLICTING_RELATION`；均不计数；不自动择一 |
| D5 | 同一对 ue 对不同 claim 关系不同 | `c1` 计 1、`c2` 计 2；互不影响 |

### 7.4 公共后缀（6 项）

| # | 场景 | 关键断言 |
|---|---|---|
| PS-1 | `.co.za` | `!= "co.za"`；`unknown:sport.example.co.za` |
| PS-2 | `.com.mx` | `!= "com.mx"` |
| PS-3 | `.co.in` | `!= "co.in"` |
| PS-4 | `.com.sg` | `!= "com.sg"` |
| PS-5 | 两个 `.co.za` 站点 | 两个不同 ID；`publisher_count=2`；不触发 `ML-6` |
| PS-6 | 报告元数据 | 含 `PUBLIC_SUFFIX_COVERAGE="partial"` + 版本 |

### 7.5 沿用测试

V2.1.2 的 S1–S7、C1–C11、E4-1–E4-6、T-1–T-8、J-1–J-5、X1–X4、I1–I6、DP-1–DP-4、S-STATEMENT-1–3、PA-1–PA-4、N-T1–N-T4 **全部保留**。

其中 **P2** 与 **I1** 按 §5.3 重算预期值（P2 改冲突处理方式，I1 改 `ue` 计数）。其余测试预期值不变。

**重算判据**：凡是 V2.1.2 里把「同源」表达为**合并实体**（`ue` 数减少）的用例，若其同源依据是「同一消息人士 / 同一根本陈述」而非「同一份可核验文件」，都必须改为「不合并 + 并根组」。目前只命中 I1 一条。

### 7.6 验收标准

| # | 标准 | 验证 |
|---|---|---|
| 1 | P2、P5–P7 全绿，P5 的 10 次输出字节级一致 | 自动化 |
| 2 | U1–U5 全绿 | 自动化 |
| 3 | A / B / C 全绿 | 自动化 |
| 4 | D1–D5 全绿，D5 证明 claim 级隔离 | 自动化 |
| 5 | PS-1–PS-6 全绿 | 自动化 |
| 6 | 全部沿用测试通过（P2 按新预期） | 自动化 |
| 7 | 输出不含 `evidence_origin_count` 字段 | grep |
| 8 | 输出不含「默认合并」逻辑（underlying 层） | 代码审查 |
| 9 | `publisher_id` 从不等于裸公共后缀 | 断言 + PS-1–PS-4 |
| 10 | N8 / N9 在全部 fixture 上成立 | 参数化 |
| 11 | 三个核心文件 `git diff --stat` 为空 | CI |

---

## 八、尚未解决的风险

| # | 风险 | 影响 | 缓解 | 状态 |
|---|---|---|---|---|
| **R-1** | `BARE_SL_SUFFIX_PATTERN` 是启发式，非完整 PSL | 形如 `xx.yy` 的真实注册域名（如 `example.io`）不会被误判（模式要求第一段是特定词），但 `co.zz` 这类罕见后缀可能漏拦 | 显式 `SUPPORTED_SUFFIXES` 兜底；未命中一律 UNKNOWN | 部分缓解 |
| **R-2** | 无 PDF / HTML 解析库 | Path B 的 `R-UE1` / `R-UE5` 失效 | 未变 | **未解决** |
| **R-3** | 未解决关系一律不计数，可能过度保守 | 大量选题停在 E1/E2 | U5 证明可优雅降级（干净证据仍能计数） | 设计取舍 |
| **R-4** | `SAME_ROOT` / `DERIVED_FROM` 的判定依赖模型抽取 + 材料 | 判错方向两个都有：漏判 → 虚高；误判 → 虚低 | 四态机制要求 `DOCUMENTED` 才生效 | 部分缓解 |
| **R-5** | 冻结分量可能包含真实有效的来源 | 该分量全部白找 | 输出完整材料供人工复核后重建 | 设计取舍 |
| **R-6** | 分量级冻结比 V2.1.2 更严格，`origin` 数上升 | `reporting_origin_count` 偏高 | 该计数不参与定级，只影响审计与 `ML-6` | 可接受 |
| **R-7** | `relation.claim_ids` 需逐 claim 维护 | 关系表膨胀；漏填导致跨 claim 污染 | 关系默认只作用于声明时的 claim；无 `claim_ids` 的关系视为无效 | 部分缓解 |
| **R-8** | `PUBLIC_SUFFIX_COVERAGE=partial` 是自我声明 | 使用者可能忽略 | 写入报告元数据 + CLI 启动时打印 | 可接受 |
| **R-9** | `UNKNOWN` 用 `unknown:{host}` 会使 `publisher_count` 偏高 | 计数失真 | 该计数不参与定级 | 可接受 |

---

## 九、文件清单增量（相对 V2.1.2，**本次不修改**）

### 9.1 新增

| 路径 | 职责 |
|---|---|
| `tools/topic_verifier/relations.py` | **五种底层证据依赖关系 + 按 claim 计数算法** |
| `tests/test_tv_relations.py` | **A / B / C / D1–D5** |
| `tests/test_tv_determinism.py` | **P5：边序置换不变性** |

### 9.2 职责调整（V2.1.2 已有文件）

| 路径 | 调整 |
|---|---|
| `tools/topic_verifier/links.py` | 改为**两阶段 + 连通分量**；删除逐边 union 逻辑；新增 `frozen_components[]` |
| `tools/topic_verifier/evidences.py` | **删除 underlying 层默认合并**；改为未解决关系标记 |
| `tools/topic_verifier/publisher_registry.py` | 新增前置五步校验、`BARE_SL_SUFFIX_PATTERN`、`PUBLIC_SUFFIX_*` 常量、`unknown:{host}` |
| `tools/topic_verifier/counters.py` | `independent_source_count` 改用根组计数；新增 N8/N9 |
| `tests/test_tv_links.py` | 新增 P6 / P7；P2 预期更新 |
| `tests/test_tv_evidences.py` | 新增 U1–U5；删除默认合并相关用例 |
| `tests/test_tv_publisher.py` | 新增 PS-1–PS-6 |
| `tests/test_tv_counters.py` | 新增 N8 / N9 |

### 9.3 不新增依赖

仍只用 `requests` + 标准库。**不引入第三方 PSL 库**，代价是后缀表不完整，已用 `FAIL_CLOSED` 兜住。

---

## 十、本次工作边界与检查

### 10.1 允许的操作（已执行）

- 阅读 `DESIGN_V2_1_2_TOPIC_VERIFIER.md`
- 只读核实 `evidence.py:132` `extract_domain()` 与 `evidence.py:88` `_MULTI_LABEL_SUFFIXES`
- 新建本文档

### 10.2 禁止的操作（未执行）

| 项 | 状态 |
|---|---|
| 修改任何 Python 代码 | 未修改 |
| 修改 `bot.py` / `evidence.py` / `ai_provider.py` | 未修改 |
| 修改 `state.json` | 未修改 |
| 创建开发分支 | 未创建 |
| `fetch` / `checkout` | 未执行 |
| 修改生产目录 | 未访问 |
| 修改 Secrets / Webhook / cron-job.org | 未接触 |
| `push` / `merge` / `deploy` | 未执行 |
| 增加付费 API | 未新增 |
| 增加新功能模块 | 未增加（仅新增 `relations.py` 承载勘误 3 的依赖关系，属既有独立性判定的组成部分） |

### 10.3 本次唯一写入

`docs/reports/DESIGN_V2_1_2_1_TOPIC_VERIFIER.md`（新增，未跟踪）。

---

**等待设计审核。审核通过前不进入开发，不创建分支。**
