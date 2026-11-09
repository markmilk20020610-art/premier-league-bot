# `topic_verifier` 设计文档 V2.1.2

> ⚠️ **本稿已被 `DESIGN_V2_1_2_1_TOPIC_VERIFIER.md` 取代。** 保留仅作变更追溯。四处勘误：
> ① 冲突判定改为 MUST_LINK **连通分量级**（消除边序依赖，禁止选择性合并）；
> ② **删除** underlying 层 `POSSIBLE_LINK` 默认合并，改为「未解决关系不得计数」；
> ③ 新增五种底层证据依赖关系（SAME_ROOT / DERIVED_FROM / SHARES_SOURCE / INDEPENDENT_OF / CONTRADICTS）；
> ④ `extract_domain()` 增加前置校验，公共后缀一律返回 UNKNOWN（`co.za` / `com.mx` / `co.in` / `com.sg`）。

**状态**：已取代（superseded）。未修改任何代码，未创建分支，未执行任何 Git 分支操作。
**基准**：`DESIGN_V2_1_1_TOPIC_VERIFIER.md`（架构已认可）+ V2.1.2 定点修订指令九条。
**定位**：定点修订五项，不重新设计已解决的问题。

---

## 0. 修订范围与不变项

### 0.1 本次只改五项

| # | 问题 | 改动性质 |
|---|---|---|
| 1 | 并查集误合并 | 来源关系三分（MUST / POSSIBLE / CANNOT），union 前置约束 |
| 2 | 一对多树形模型 | 改为**多对多**，新增 Claim-Evidence Link 关联表 |
| 3 | 独立性证明范围含糊 | 拆成**四类证明对象** × 四态矩阵 |
| 4 | 一手与二手混用同一逻辑 | 拆成**双路径** A（二手报道）/ B（一手材料） |
| 5 | `FACT_ABOUT_STATEMENT` 无闸门 | 新增窄例外 `E1_ATTRIBUTED_STATEMENT` |

连带必须处理：**数学不变量重证**（多对多下 M2 / M3 / M5 失效）、`publisher_alias_registry` 数据字典。

### 0.2 明确不变项（不得改动）

| 项 | 状态 |
|---|---|
| E0–E4 定义 | 不变 |
| 五个基础计数器的目标 | 不变（`evidence_origin_count` 更名，见 §3.1） |
| 官方公告窄例外 `E1_OFFICIAL_DIRECT_ATTRIBUTED` | 不变，且不得与本次新例外叠加 |
| 第三方分析不参与事实等级升级 | 不变 |
| 禁止付费 API | 不变 |
| 独立性默认不成立 | 不变 |
| `time_bucket` 不进冲突 key、金额口径比较 | 不变（V2.1） |
| 四态证明状态名称 | 不变，但**证明对象拆分**（§4） |

---

## 一、三类来源关系与并查集约束

### 1.1 问题

V2.1.1 用并查集 + 传递闭包解决「分组不完整」，但引入了新错误：**相似度不是同源证据**。

若 A~B 相似 0.82、B~C 相似 0.81、A~C 相似 0.79，并查集会强制 A、B、C 同簇。但「A 像 B、B 像 C」不推出「A 与 C 同源」。V2.1.1 用「最大簇规模告警」缓解，这只是告警，不是约束。

### 1.2 三类关系定义

| 类型 | 含义 | 判定依据（必须有材料） | 对聚类的作用 |
|---|---|---|---|
| **`MUST_LINK`** | 有明确材料证明两条记录属于**同一来源起点** | 见 §1.3 六条 | **可以 union** |
| **`POSSIBLE_LINK`** | 只有间接迹象，无充分证据证明同源 | 相似度、标题接近、内容重叠 | **不得 union**，只记录候选 |
| **`CANNOT_LINK`** | 有明确证据证明两个来源起点**不同** | 见 §1.4 四条 | **禁止合并**，作为约束 |

### 1.3 `MUST_LINK` 的六条判定（替代 V2.1.1 的六条合并规则）

| 序 | 规则 ID | 判据 | 所需材料 |
|---|---|---|---|
| 1 | `ML-1` | 两篇明确引用同一篇通讯社通稿（`_wire_service()` 相同 + 文内标注同一通稿） | 通稿署名片段 |
| 2 | `ML-2` | 聚合站转载同一篇原始报道（原文 URL 或 `canonical` 可对应） | 原文链接 |
| 3 | `ML-3` | 相同原始公告的不同网页版本（同一 `canonical_url`，或公告编号相同） | 公告编号/URL |
| 4 | `ML-4` | 可验证的同一份原始文件副本（内容哈希相同，或文件编号相同） | 文件哈希/编号 |
| 5 | `ML-5` | 明确标注 `first reported by {X}`，且 X 与被引文章发布方一致 | 引用段落 |
| 6 | `ML-6` | 同一 `publisher_id` + 同一事件 + **材料完全相同**（同一批引语、同一组数字、同一文件） | 材料比对结果 |

**`ML-6` 的收紧**：V2.1.1 的 `R-ORIGIN-6` 只要求「同一 publisher + 同一事件 + 无法区分材料」，条件太松。V2.1.2 改为必须**能证明材料完全相同**（引语指纹全等或数字集合全等）。判不出「完全相同」→ 降为 `POSSIBLE_LINK`。

### 1.4 `CANNOT_LINK` 的四条判定

| 序 | 规则 ID | 判据 |
|---|---|---|
| 1 | `CL-1` | 两个不同具名记者各自获得不同的原始文件（文件编号/哈希不同） |
| 2 | `CL-2` | 有材料证明来自不同具名消息人士（姓名 + 职务均不同） |
| 3 | `CL-3` | 引用不同的原始数据集或不同的直接观察记录 |
| 4 | `CL-4` | 一方明确标注 `independently obtained`，另一方明确标注 `from {另一方}` |

### 1.5 并查集实现约束（五条硬规则）

```
规则 1  只有 MUST_LINK 边可以执行 union。
规则 2  POSSIBLE_LINK 边一律不 union，只写入 possible_links[]。
规则 3  每次 union(a, b) 前，检查 set(a) × set(b) 的全部笛卡尔积，
        若存在任一 CANNOT_LINK 对 → 拒绝合并。
规则 4  拒绝时记录 CONFLICTING_LINK_CONSTRAINT，两个集合标记 NEEDS_HUMAN_REVIEW，
        且两者都不得计入 independent_source_count。
规则 5  合并结束后执行簇内一致性检查：任一簇内部存在 CANNOT_LINK 对
        → 整簇标 INCONSISTENT，簇内全部 origin 的独立性回退 UNVERIFIED。
```

**设计示意（非实现）：**

```python
# tools/topic_verifier/links.py —— 设计示意
def cluster(records, links):
    uf = UnionFind([r.record_id for r in records])
    cannot = {(l.a, l.b) for l in links if l.kind == "CANNOT_LINK"}
    rejected = []

    for edge in sorted([l for l in links if l.kind == "MUST_LINK"], key=sort_key):
        ra, rb = uf.find(edge.a), uf.find(edge.b)
        if ra == rb:
            continue
        if any(pair_conflicts(ra, rb, cannot)):        # 规则 3
            rejected.append({...})                      # 规则 4
            continue
        uf.union(ra, rb)

    clusters = uf.groups()
    for c in clusters:                                  # 规则 5
        if has_internal_conflict(c, cannot):
            c.mark("INCONSISTENT")
    return clusters, rejected
```

**`sort_key` 必须确定性**（按 `(规则优先级, 边 ID)`），否则同一输入两次运行可能得到不同聚类，报告不可复现。

### 1.6 一个必须补的跨层规则

`POSSIBLE_LINK` 不合并 origin，会留下「相似但未证实同源」的多条 origin。如果它们各自拿到独立性证明，就会被算成多个独立来源——这是新的漏洞。

**跨层规则**：`POSSIBLE_LINK` 关系的两条 origin，在 `underlying` 层**默认合并为同一底层证据**，除非有 `CL-*` 材料证明底层不同。

即：**origin 层允许不合并（存疑），underlying 层必须保守合并（宁可少算）**。两层方向相反，共同指向「不虚高」。

### 1.7 测试（P1–P4）

| # | 输入 | 预期 | 失败原因 |
|---|---|---|---|
| **P1** | A–B 为 `MUST_LINK`，B–C 仅 `POSSIBLE_LINK` | A、B 同簇；C 独立成簇；`possible_links` 含 B–C；`reporting_origin_count = 2` | 若 C 并入，说明 `POSSIBLE_LINK` 参与了 union |
| **P2** | A–B、B–C 为 `MUST_LINK`，A–C 为 `CANNOT_LINK` | 不无条件合并；记 `CONFLICTING_LINK_CONSTRAINT`；两集合 `NEEDS_HUMAN_REVIEW`；两者均不计入 `independent_source_count` | 若静默合并，说明规则 3 缺失 |
| **P3** | A、B、C 三边均 `MUST_LINK` | 正常合并为一簇；`merge_log` 含 2 条 union 记录 | 若未合并，说明 union 逻辑漏边 |
| **P4** | 仅相似度 0.82 / 0.81 / 0.79 的链式关系 | **不得**认定为同一证据起点；三者各自成簇；全部 `POSSIBLE_LINK` | 若传递闭包合并，说明仍用相似度做 union |

**P4 是本次修订的核心回归锚点。** 断言必须显式：

```python
assert counts["reporting_origin_count"] == 3
assert all(l.kind == "POSSIBLE_LINK" for l in report.possible_links)
assert counts["independent_source_count"] == 0
```

---

## 二、多对多数据模型

### 2.1 为什么必须改

V2.1.1 的 `record → origin → underlying` 是树形（一对一/一对多）。真实新闻不满足：

- 一篇报道可能同时引用 PA 通稿 + 自有采访 + 自有文件分析 → **1 Record → 3 Reporting Origin**
- 同一份财报被 5 家媒体引用 → **1 Underlying Evidence ← 5 Reporting Origin**
- 一份判决书支持 4 条不同 claim → **1 Underlying Evidence → 4 Claim**

树形模型无法表达这些，强行套用必然错误合并或重复计数。

### 2.2 四个实体

#### ① Record

一条实际获取的新闻、官方公告、PDF、网页或原始数据记录。

| 字段 | 类型 | 说明 |
|---|---|---|
| `record_id` | str | `"rec_" + sha1(canonical_url)[:12]`，程序生成 |
| `url` / `canonical` | str | 原始与规范化 URL |
| `publisher_id` | str | 规范化发布机构（§7），**恰好 1 个** |
| `published_at` | str\|null | 发布时间 |
| `fetch_status` | enum | `ok` / `blocked` / `timeout` / `not_fetched` |
| `content_type` | enum | `html` / `pdf` / `text` |
| `verification_path` | enum | `A_SECONDARY_NEWS` / `B_PRIMARY_MATERIAL` |
| `excerpt` | str | 正文/摘要片段（≤400 字符，`build_records()` 上限） |

#### ② Reporting Origin

报道获取或材料制作的来源起点。

| 字段 | 类型 | 说明 |
|---|---|---|
| `reporting_origin_id` | str | `"ro_" + 序号` |
| `origin_type` | enum | `WIRE_STORY` / `OWN_INTERVIEW` / `OWN_INVESTIGATION` / `PROVIDED_MATERIAL` / `PRIMARY_MATERIAL` |
| `publisher_id` | str | 归属机构 |
| `origin_evidence` | list | 支撑该 origin 判定的材料（`proof_id` 列表） |
| `verification_status` | enum | 四态（§4） |
| `link_log` | list | 该 origin 由哪些 `MUST_LINK` 边合并而来 |

**`publisher_id` 与 `reporting_origin_id` 必须是不同概念**：同一 `publisher_id` 可以有多个 origin（BBC 的三种独立材料，C5）；一个 origin 也可以跨多个 `publisher_id`（PA 通稿被三家转载）。

#### ③ Underlying Evidence

实际支持事实主张的底层证据。

| 字段 | 类型 | 说明 |
|---|---|---|
| `underlying_evidence_id` | str | `"ue_" + 序号` |
| `evidence_type` | enum | `NAMED_SOURCE` / `PRIMARY_DOCUMENT` / `FINANCIAL_REPORT` / `REGULATORY_FILING` / `DIRECT_OBSERVATION` / `DATASET` / `RECORDING` |
| `evidence_identity` | str | 身份键：人名 / 文件编号 / 数据集 ID / 录音 ID |
| `origin_reference` | list | 引用该证据的 `reporting_origin_id` 列表 |
| `authenticity_status` | enum | `UNVERIFIED` / `MODEL_CANDIDATE` / `DOCUMENTED` / `HUMAN_VERIFIED` |
| `independence_status` | enum | 同上四态 |
| `document_assertion_type` | enum\|null | Path B 专用，见 §5.3 |

#### ④ Claim-Evidence Link（新增关联表）

建立「具体主张 × 底层证据 × 具体记录」的三元关系。

| 字段 | 类型 | 说明 |
|---|---|---|
| `link_id` | str | `"cel_" + 序号` |
| `claim_id` | str | 主张 |
| `underlying_evidence_id` | str | 底层证据 |
| `record_id` | str | 哪条记录呈现了该证据 |
| `support_type` | enum | `direct` / `partial` / `related` / `contradicts` |
| `supporting_evidence_span` | str | 该记录中支持该主张的原文片段 |
| `supported_elements` | list | 支持了哪些 `element_id` |
| `contradicted_elements` | list | 与哪些 `element_id` 冲突 |
| `verification_status` | enum | 四态 |

**这张表存在的理由**（你点名要求）：不能因为一篇报道支持某条主张，就把该报道中所有内容自动视为同等支持。`supported_elements` 是逐要素的，不是整篇的。

### 2.3 关系图

```
                 ┌──────────────┐
                 │   Record     │  (record_id, publisher_id 恰好 1)
                 └──────┬───────┘
                        │ M:N  （一篇报道可含多个来源起点）
                        │       （一个起点可被多篇报道共享）
                 ┌──────▼────────────┐
                 │ Reporting Origin  │  (reporting_origin_id, publisher_id)
                 └──────┬────────────┘
                        │ M:N  （一个起点可引多份底层证据）
                        │       （一份证据可被多个起点引用）
                 ┌──────▼─────────────────┐
                 │ Underlying Evidence    │  (underlying_evidence_id, evidence_identity)
                 └──────┬─────────────────┘
                        │ M:N  （一份证据可支持多条 claim）
                        │       （一条 claim 可由多份证据支持）
                 ┌──────▼─────────────────┐
                 │ Claim-Evidence Link    │  (claim_id, ue_id, record_id, elements)
                 └────────────────────────┘
```

### 2.4 三个必须显式支持的场景

| 场景 | 关系 | 若不支持会怎样 |
|---|---|---|
| 一篇报道引用四份底层证据 | 1 Record → 1 Origin → 4 UE | 被迫拆成 4 个 origin，虚高 origin 数 |
| 两篇报道引用同一份财报 | 2 Origin → 1 UE | 重复计算底层证据，虚高独立来源 |
| 一份判决书支持 4 条 claim | 1 UE → 4 CEL | 只能整体定级，无法逐 claim 判定 |

---

## 三、计数器重定义与不变量重证

### 3.1 `evidence_origin_count` 的处理

**决定：删除该字段，更名为 `reporting_origin_count`。**

理由：本项目处于设计阶段，无任何代码实现，不存在兼容负担。保留一个「一个字段两种口径」的兼容层，正是你禁止的情形。

迁移映射（若将来需要读旧报告）：

| 旧字段 | 新字段 | 口径 |
|---|---|---|
| `evidence_origin_count` | `reporting_origin_count` | Reporting Origin 实体数（M:N 关系中 R 的基数） |
| — | `underlying_evidence_count` | Underlying Evidence 实体数（U 的基数） |

### 3.2 六个计数器（含派生）

| 计数器 | 统计对象 | 唯一键 | 计算方式 | 是否派生 |
|---|---|---|---|---|
| `raw_record_count` | 抓取到的记录 | `record_id` | `len(records)` | 基础 |
| `publisher_count` | 规范化发布机构 | `publisher_id` | `len({r.publisher_id})` | 基础 |
| `reporting_origin_count` | 报道来源起点 | `reporting_origin_id` | `len(origins)` | 基础 |
| `underlying_evidence_count` | 底层证据 | `underlying_evidence_id` | `len(evidences)` | 基础 |
| `reliable_source_count` | 达可靠资格的底层证据 | `underlying_evidence_id` | 见 §3.3 | 基础（重定义） |
| `independent_source_count` | 对该 claim 构成独立支持的底层证据 | `underlying_evidence_id` | 见 §3.4 | 派生 |
| `reliable_independent_source_count` | 同时满足可靠 + 独立 | `underlying_evidence_id` | 见 §3.5 | 派生 |

**全部由关联数据计算，模型不得填写。** 计数函数的输入签名只接受数据表：

```
count_independent(claim_id, links: list[ClaimEvidenceLink],
                  evidences: dict[ue_id, UnderlyingEvidence]) -> int
# 不接受任何来自模型的字段（model_suggested_*, independence_verified, ...）
```

### 3.3 `reliable_source_count`（重定义）

V2.1.1 定义在 origin 上。多对多下改为定义在**底层证据**上：

```
reliable_source_count(claim) =
    | { ue_id : ∃ link ∈ links(claim, ue_id)
               with link.support_type ∈ {direct, partial}
               and best_quality(ue_id) ∈ {OFFICIAL_PRIMARY, LEAGUE_CLUB_REGULATOR_STATEMENT, TIER1, WIRE} } |
```

其中 `best_quality(ue_id)` = 引用该证据的所有 origin 中最好的 `source_quality`。

理由：同一份财报被 TIER1 和 LOW_TRUST 同时引用，证据本身的可靠性由最好那次呈现决定，但**不能因为被 TIER1 引过就变成两条证据**。

### 3.4 `independent_source_count`（派生）

```
independent_source_count(claim) =
    | { ue_id : ∃ link ∈ links(claim, ue_id)
               with link.support_type ∈ {direct, partial}
               and ue.independence_status ∈ {DOCUMENTED, HUMAN_VERIFIED}
               and 该 ue 的支撑路径通过 §5 的对应核验（A 或 B）
               and 该 ue 未与其他 ue 因 POSSIBLE_LINK 默认合并 } |
```

**按 `underlying_evidence_id` 去重**——不是按文章数、不是按发布方数、不是按记者数。这直接实现你的要求。

### 3.5 `reliable_independent_source_count`（派生）

```
candidates = { ue_id : ue.independence_status ∈ {DOCUMENTED, HUMAN_VERIFIED}
                      ∧ best_quality(ue_id) 达可靠门槛
                      ∧ ∃ link(claim, ue_id) with support_type ∈ {direct, partial} }

reliable_independent_source_count = |candidates|
```

因为 `independent_source_count` 已按 `ue_id` 去重，这里直接取交集即可，无需二次去重。

### 3.6 数学不变量重证

多对多下，V2.1.1 的 M1–M9 有**三条失效**。逐条审查：

| 原 | 断言 | M:N 下是否成立 | 结论 |
|---|---|---|---|
| M1 | `publisher_count <= raw_record_count` | 每条 record 恰属 1 个 publisher（纯函数），像集 ≤ 定义域 | **保留** |
| M2 | `reporting_origin_count <= raw_record_count` | **1 条 record 可关联多个 origin**（PA 通稿 + 自有采访 + 自有文件 = 1 记录 3 起点） | **删除** |
| M3 | `Σ|o.records| == raw_record_count` | 一条 record 被多个 origin 计入，求和会大于记录数 | **删除** |
| M4 | `|⋃ publishers| == publisher_count` | publisher 是 record 属性，与 origin 无关 | **保留**（改为基于 records） |
| M5 | `underlying_evidence_count <= reporting_origin_count` | **1 个 origin 可关联多份底层证据** | **删除** |
| M6 | `independent_source_count <= underlying_evidence_count` | 按 `ue_id` 去重后计数 | **保留** |
| M7 | `reliable_source_count <= reporting_origin_count` | 已重定义到 `ue_id` 上 | **改写为** `reliable <= underlying` |
| M8 | `reliable_independent <= min(independent, reliable)` | 交集 | **保留** |
| M9 | `reliable_independent <= underlying` | 传递 | **保留** |

### 3.7 新增的成立不变量（M:N 下真正可证的）

| # | 断言 | 证明 |
|---|---|---|
| **N1** | `reporting_origin_count <= |RecordOriginLink|` | 每个 origin 至少关联 1 条 record，故 origin 数 ≤ 关联边数 |
| **N2** | `underlying_evidence_count <= |OriginEvidenceLink|` | 每份证据至少被 1 个 origin 引用 |
| **N3** | `Σ_claim |CEL(claim)| == |ClaimEvidenceLink|` | 定义式：每条关联恰好属于 1 个 claim |
| **N4** | `∀claim: independent_source_count(claim) <= |{ue : ∃link(claim,ue)}|` | 局部：独立来源是 claim 的证据子集 |
| **N5** | `∀record: |{publisher_id}| == 1` | `publisher_id` 是单值字段 |
| **N6** | `∀origin: |link_log| >= 1` | 单条记录自成一个 origin 时 `link_log` 为空，用 `origin_type` 自证；故断言改为 `|link_log| >= 0 且 origin_type 非空` |
| **N7** | `∀ue: |origin_reference| >= 1` | 无人引用的证据不得进入集合 |

**N6 说明**：origin 可以由单条 record 直接构成（无合并边），此时 `link_log` 为空是正常的。断言必须允许这种情况，不能为了满足「≥1」而编造一条自环边。

### 3.8 全局断言（替换 V2.1.1 的版本）

```python
# 保留
assert publisher_count <= raw_record_count
assert len(set(r.publisher_id for r in records)) == publisher_count
assert independent_source_count(claim) <= underlying_evidence_count
assert reliable_source_count(claim) <= underlying_evidence_count
assert reliable_independent_source_count(claim) <= min(
    independent_source_count(claim), reliable_source_count(claim))
assert reliable_independent_source_count(claim) <= underlying_evidence_count

# 新增（M:N 专用）
assert reporting_origin_count <= record_origin_link_count
assert underlying_evidence_count <= origin_evidence_link_count
assert sum(len(cel[claim]) for claim in claims) == claim_evidence_link_count
for ue in evidences:
    assert len(ue.origin_reference) >= 1

# 显式否定（防回潮）
assert not (reporting_origin_count <= raw_record_count) or is_single_origin_per_record(records)
assert not (underlying_evidence_count <= reporting_origin_count) or is_single_ue_per_origin(origins)
```

**最后两行是防回潮断言**：只有当数据恰好是退化情形（每条记录单 origin、每个 origin 单证据）时才允许旧关系成立，否则必须不成立。这样任何人重新引入 M2/M5 都会立刻被测试打红。

### 3.9 不变量测试（新增）

| # | 场景 | 断言 |
|---|---|---|
| **N-T1** | 1 条 record 关联 3 个 origin（PA + 自有采访 + 自有文件） | `raw_record_count=1`、`reporting_origin_count=3`；断言 `origin > raw`（证明 M2 失效） |
| **N-T2** | 1 个 origin 关联 4 份底层证据 | `reporting_origin_count=1`、`underlying_evidence_count=4`；断言 `ue > origin`（证明 M5 失效） |
| **N-T3** | 5 个 origin 引用同一份财报 | `reporting_origin_count=5`、`underlying_evidence_count=1`、`independent_source_count=1` |
| **N-T4** | 1 份判决书支持 4 条 claim | `underlying_evidence_count=1`；`Σ|CEL|=4`；四条 claim 各自独立定级 |

---

## 四、独立性证明的四类对象与四态

### 4.1 问题

V2.1.1 把「独立性」当成一个整体来证明。但 `AUTHOR_IDENTITY_DOCUMENTED`（署名页可访问）与 `REPORTING_ACQUISITION_DOCUMENTED`（记者真的自己采访了）是两件事，前者不蕴含后者。

### 4.2 四类证明对象

| 证明对象 | 只证明什么 | **不证明什么** | 判定材料 |
|---|---|---|---|
| `AUTHOR_IDENTITY` | 作者身份及其公开作品记录 | 作者实际进行了本篇采访 | 记者署名页 + 该页列出的其他作品 |
| `QUOTE_ATTRIBUTION` | 文章存在归属于某人的引语/声明 | 该记者独立取得这段引语；引语内容真实 | 引语原文可访问 + 归属明确 |
| `REPORTING_ACQUISITION` | 报道者独立获取、制作或取得了相关材料 | 底层事实证据独立 | 外部采访记录 / 编辑披露 / 二手署名引用 |
| `UNDERLYING_EVIDENCE` | 底层证据的实际来源、身份及与当前 claim 的关联 | 证据内容所涉事实全部为真 | 原始文件 / 数据集 / 录音 / 具名消息人士 |

### 4.3 三条不得自动传递的关系（硬规则）

```
REPORTING_ACQUISITION_DOCUMENTED  ⇏  UNDERLYING_EVIDENCE_DOCUMENTED
AUTHOR_IDENTITY_DOCUMENTED        ⇏  REPORTING_ACQUISITION_DOCUMENTED
QUOTE_ATTRIBUTION_DOCUMENTED      ⇏  UNDERLYING_EVIDENCE_DOCUMENTED
```

这三条不是建议，是**状态机的禁止边**。实现方式：四类对象各自独立存储状态，不设派生关系；任何一类达到 `DOCUMENTED` 时，其余三类**不得自动变更**。

### 4.4 四态 × 四对象矩阵

| 状态 | `AUTHOR_IDENTITY` | `QUOTE_ATTRIBUTION` | `REPORTING_ACQUISITION` | `UNDERLYING_EVIDENCE` |
|---|---|---|---|---|
| `UNVERIFIED` | 无署名或无法核对 | 无引语 | 无材料 | 无材料 |
| `MODEL_CANDIDATE` | 模型识别到署名 | 模型识别到引语 | 模型称 `OWN_INTERVIEW`/`EXCLUSIVE`/`FIRST_HAND` | 模型称 `DISTINCT_FIRSTHAND` |
| `DOCUMENTED` | 署名页可访问 + 列出该作者其他作品 | 引语原文可访问 + 归属明确到具名人物 | 命中 `R-RA*` 规则 + 外部材料 `fetch_status=ok` | 命中 `R-UE*` 规则 + 材料可访问且内容匹配 |
| `HUMAN_VERIFIED` | 人工核对 | 人工核对 | 人工核对（六字段审计） | 人工核对（六字段审计） |

### 4.5 程序规则白名单

#### `REPORTING_ACQUISITION` 的规则

| 规则 ID | 名称 | 通过条件 |
|---|---|---|
| `R-RA1` | `EXTERNAL_INTERVIEW_RECORD` | 存在**本文之外**可访问的采访记录页（转录/音视频/播客），引语指纹一致 |
| `R-RA2` | `EDITOR_MATERIAL_DISCLOSURE` | 发布方明确披露材料获取方式（`obtained by` / `exclusive to` / 编辑说明），披露段落可访问 |
| `R-RA3` | `SECONDARY_ATTRIBUTION` | 另一家媒体明确标注 `first reported by {X}`，X 与本文发布方一致 |
| `R-RA4` | `INDEPENDENT_DATASET_ACCESS` | 文内引用可访问的数据集 URL，且该数据非公开发布的通用数据 |

**明确不构成 `R-RA*` 的组合**：`AUTHOR_IDENTITY_DOCUMENTED + QUOTE_ATTRIBUTION_DOCUMENTED`。这正是你指出的「三项条件只能证明作者身份或引语归属，不能单独证明独立采访」。V2.1.1 的 `R-R4` 三条件组合在 V2.1.2 中被**降级**：它最多把 `AUTHOR_IDENTITY` 推到 `DOCUMENTED`，`REPORTING_ACQUISITION` 仍停在 `MODEL_CANDIDATE`。

#### `UNDERLYING_EVIDENCE` 的规则

| 规则 ID | 名称 | 通过条件 |
|---|---|---|
| `R-UE1` | `PRIMARY_DOC_VERIFIED` | 文件 URL 可访问，`supporting_evidence_span` 在文件文本中命中，且为原始版本（非摘要/截图） |
| `R-UE2` | `PUBLIC_DATASET_VERIFIED` | 数据集 URL 可访问，具体字段值匹配 |
| `R-UE3` | `DISTINCT_NAMED_PERSON` | 具名人物 + 职务，且与其他证据的姓名/职务均不同 |
| `R-UE4` | `FINANCIAL_REPORT_LOCATED` | 公司 + 财年 + 报表类型 + 页码可核 |
| `R-UE5` | `RECORDING_VERIFIED` | 录音/录像/官方纪要可访问，内容与引语一致 |

### 4.6 权限规则（不变，强化表述）

| 状态变更 | 谁能做 | 约束 |
|---|---|---|
| `→ MODEL_CANDIDATE` | 模型 | 只能到此，不能更高 |
| `→ DOCUMENTED` | 程序规则引擎 | 必须命中白名单 + 材料 `fetch_status=ok` |
| `→ HUMAN_VERIFIED` | 人工 | 六字段审计齐全（`reviewer`/`reviewed_at`/`reason`/`materials`/`claim_ids`/`conclusion`） |
| 回退 | 程序（材料失效）或人工 | 必须记录理由与时间 |

**模型输出 `OWN_INTERVIEW` / `EXCLUSIVE` / `FIRST_HAND` 最高只能产生 `MODEL_CANDIDATE`。** 这条在 V2.1.1 已定，V2.1.2 不变。

---

## 五、双路径核验

### 5.1 为什么必须分开

对一条二手新闻报道要求「记者独立采访」是合理的。但对一份法院判决书要求「记者独立采访」毫无意义——它根本没有记者。

V2.1.1 对所有来源套同一套 `reporting_origin_independence` 判定，导致一手材料被系统性低估（永远拿不到 `REPORTING_ACQUISITION_DOCUMENTED`），进而无法计入 E3/E4。这是设计缺陷。

### 5.2 路径 A：二手新闻报道

适用：媒体报道、通讯社稿件、采访文章、媒体调查。`verification_path = A_SECONDARY_NEWS`。

**四项检查（全部需要）：**

| # | 检查 | 通过条件 |
|---|---|---|
| A1 | 报道获取过程是否独立 | `REPORTING_ACQUISITION.status ∈ {DOCUMENTED, HUMAN_VERIFIED}` |
| A2 | 底层事实证据是否独立 | `UNDERLYING_EVIDENCE.status ∈ {DOCUMENTED, HUMAN_VERIFIED}` 且 `ue_id` 与其他来源不同 |
| A3 | 两者是否真实支持当前 claim | 存在 `CEL` 且 `support_type ∈ {direct, partial}`，`supported_elements` 非空 |
| A4 | 是否存在转载或共同来源关系 | 无 `MUST_LINK` 连到其他已被计入的来源；无未决 `CONFLICTING_LINK_CONSTRAINT` |

### 5.3 路径 B：一手原始材料

适用：官方原始公告、法院判决书、监管决定、原始财报、原始数据文件、原始录音录像、其他可确认来源的第一手记录。`verification_path = B_PRIMARY_MATERIAL`。

**不必**证明记者采访过程独立。**必须**检查六项：

| # | 检查 | 通过条件 | 字段 |
|---|---|---|---|
| B1 | 来源身份 | 发布机构可识别且属官方/权威 | `publisher_id` 非 UNKNOWN |
| B2 | 文件真实性 | 可访问、格式完整、官方域名或可验证签发 | `authenticity_status ≥ DOCUMENTED` |
| B3 | 是否为原始版本 | 非摘要、非截图、非二次转述 | `is_original_version = true` |
| B4 | 形成时间 | `formed_at` 已知，且与 `event_date` 关系可判 | `formed_at != null` |
| B5 | 支持哪条 claim | 存在 `CEL`，`supported_elements` 非空 | `supported_elements` |
| B6 | 是否存在中间环节 | `intermediate_layers` 为空或已说明 | `intermediate_layers` |

**`intermediate_layers` 取值**：`SUMMARY` / `EXCERPT_ONLY` / `SCREENSHOT` / `SECONDHAND_CITATION` / `TRANSLATION` / `NONE`。非 `NONE` 时，`authenticity_status` 封顶 `MODEL_CANDIDATE`。

### 5.4 `document_assertion_type`：原始文件也不能自动证明全部内容

你明确指出：「原始文件的存在也不能自动证明文件涉及的全部事实内容都真实。」

Path B 增加 `document_assertion_type`，决定该文件**能证明什么**：

| 类型 | 文件证明什么 | **不证明什么** | 可支撑的最高等级 |
|---|---|---|---|
| `OFFICIAL_ANNOUNCEMENT` | 机构发布了该公告 | 公告内容为真（可能只是立场） | E4（限公告陈述的事实） |
| `COURT_JUDGMENT` | 法院如此判决 | 指控本身为真 | E4（限判决主文） |
| `REGULATORY_ORDER` | 监管机构作出该决定 | 被处罚行为已终局认定 | E4（限决定内容） |
| `FINANCIAL_STATEMENT` | 公司披露该数字 | 数字无造假 | E4（限报表科目） |
| `CONTRACT` | 合同载有该条款 | 合同已履行 | E4（限条款文本） |
| `PRESS_RELEASE` | 当事方作出该表述 | 表述内容为客观事实 | **E2**（等同 `POSITION_ONLY`） |

**关键**：`COURT_JUDGMENT` 证明「法院这样判」，不证明「被告确实做了被指控的事」。这与 V2.1 的 `PUBLICATION_ONLY` / `POSITION_ONLY` / `CONTENT_SUPPORT` 三态一致，V2.1.2 把它扩展到一手材料类型上。

### 5.5 两条路径的等级计算

```
若 verification_path == B_PRIMARY_MATERIAL:
    该来源可作为「官方原始文件」参与 E4 的第 1 条
    其独立性判定用 authenticity_status + is_original_version，不用 REPORTING_ACQUISITION
    但 document_assertion_type 决定它能支撑的最高等级（§5.4）

若 verification_path == A_SECONDARY_NEWS:
    必须 A1–A4 全过才能计入 independent_source_count
```

**E3/E4 不得机械要求所有来源都具备相同的采访属性。** 实现方式：`judge_independence(source)` 按 `verification_path` 分派，两条路径各自返回 `bool`，不共享判定逻辑。

---

## 六、`FACT_ABOUT_STATEMENT` 的发布闸门

### 6.1 与既有例外的关系

现在有两个窄例外，**不得叠加**：

| 例外 | 适用 claim 类型 | 触发条件 |
|---|---|---|
| `E1_OFFICIAL_DIRECT_ATTRIBUTED` | `FACT_ABOUT_WORLD` + 官方直接公告 | V2.1 六条件 |
| `E1_ATTRIBUTED_STATEMENT` | `FACT_ABOUT_STATEMENT` | 本节六条件 |

同一 claim 只能命中一个例外。同时满足时，取**更严格**的那个（`E1_OFFICIAL_DIRECT_ATTRIBUTED`，因为它要求官方原始文件）。

### 6.2 `E1_ATTRIBUTED_STATEMENT` 的六个条件（全部满足）

| # | 条件 | 程序判据 |
|---|---|---|
| 1 | claim 类型为 `FACT_ABOUT_STATEMENT` | `claim_evidence_model == "FACT_ABOUT_STATEMENT"` |
| 2 | 存在实际可访问、可引用的可靠新闻材料 | `fetch_status == ok` 且 `best_quality ∈ {TIER1, WIRE, OFFICIAL_PRIMARY, LEAGUE_CLUB_REGULATOR_STATEMENT}` |
| 3 | 新闻材料明确记录了相关人物的引语或声明 | `QUOTE_ATTRIBUTION.status ∈ {DOCUMENTED, HUMAN_VERIFIED}` |
| 4 | 文案准确保留原始发布方和引语归属 | 输出 `render_as = ATTRIBUTED_STATEMENT`，模板强制含发布方名称 |
| 5 | 不将引语内容升级成客观事实 | 程序校验：输出文本不得含 `已签约` / `已完成` / `已确认` 等断言式表述（见 §6.4） |
| 6 | 不涉及严重指控、违法、处罚、重大财务违规 | `sensitive_topic == false` |

### 6.3 允许与禁止的表达

| 类型 | 表达 | 说明 |
|---|---|---|
| **允许** | 「据 BBC 报道，球员表示自己已经与俱乐部达成协议。」 | 归属到 BBC + 归属到球员 |
| **允许（更严格）** | 「BBC 在报道中刊载了球员关于达成协议的表述。」 | 只陈述「刊载了表述」 |
| **禁止** | 「球员已经与俱乐部达成协议。」 | 把陈述内容升级为事实 |
| **禁止** | 「俱乐部已经正式完成签约。」 | 进一步升级为第三方事实 |

### 6.4 禁止改写的程序校验

`render_as = ATTRIBUTED_STATEMENT` 时，输出文本必须满足：

```
1. 含发布方名称（来自 best_source.publisher canonical_name）
2. 含归属动词（报道/刊载/表示/称/援引）
3. 不含「断言式完成态」词组白名单：
   已签约 / 已加盟 / 已完成 / 已确认 / 已官宣 / 正式签约 / 正式加盟
4. 若含上述词组，必须同时含归属从句（据…/…报道）
```

第 3、4 条冲突时以第 3 条为准（更严格）。校验失败 → 拒绝输出该文案，`gate = BLOCK`，记 `statement_upgrade_rejected`。

### 6.5 例外的作用范围（三条限制）

1. 只作用于对应 claim。`applies_to_other_claims = false`，字面常量。
2. **不得提高 `min_claim_level`**。等级仍显示 E1，选题级 `min_claim_level` 仍按 E1 计算。
3. 不能放行同一选题中的其他未经核验 claim。

### 6.6 测试

| # | 场景 | 预期 | 失败原因 |
|---|---|---|---|
| **S-STATEMENT-1** | 只有一篇可靠媒体报道记录球员引语 | `claim_evidence_model=FACT_ABOUT_STATEMENT`、`level=E1`、`gate_exception=E1_ATTRIBUTED_STATEMENT`、`render_as=ATTRIBUTED_STATEMENT`；输出含「据 {媒体} 报道」；**断言不含「已签约」** | 若输出断言引语内容为真，说明条件 5 失效 |
| **S-STATEMENT-2** | 模型把球员引语改写成客观签约事实 | 程序拒绝输出，`statement_upgrade_rejected`；或标记 `FACT_ABOUT_WORLD` 未核验 → `gate=BLOCK` | 若放行，说明 §6.4 校验缺失 |
| **S-STATEMENT-3** | 引语涉及严重违法指控 | `sensitive_topic=true` → 条件 6 不满足 → 例外不触发，进入严格专项闸门 → `gate=BLOCK` | 若触发例外，说明条件 6 失效 |

**S-STATEMENT-2 是关键**：它测的不是模型会不会犯错，而是程序能不能拦住。

---

## 七、`publisher_alias_registry`

### 7.1 现有能力与边界

`extract_domain()`（`evidence.py:132`）已做两级归并：

- `www.bbc.co.uk` → `bbc.co.uk`（去 `www`）
- `sport.skysports.com` → `skysports.com`（取可注册域名）
- `news.google.com` → `news.google.com`（`_MULTI_LABEL_SUFFIXES` 命中 `co.uk` 等）

**但有两个边界必须处理：**

**边界 1**：`_MULTI_LABEL_SUFFIXES` 只有 7 个（`co.uk` / `org.uk` / `ac.uk` / `com.au` / `co.jp` / `com.br` / `co.nz`）。不含 `co.za` / `com.mx` / `co.in` / `com.sg` 等。

后果：`sport.example.co.za` → `parts[-2:]` = `"co.za"` 不在表中 → 返回 `"co.za"`。**所有 `.co.za` 站点被压成同一个 publisher_id。**

这不是理论风险——它会导致 `publisher_id` 相等，进而触发 `ML-6`（同 publisher + 同事件 + 材料相同）或 `CL-*` 的误判，把不同媒体的 origin 错误合并。

**处理**：`publisher_alias_registry` 必须先做**公共后缀校验**。若 `extract_domain()` 的结果落在公共后缀集合内（或只有后缀没有主体），标 `UNKNOWN`，**不参与任何归并**。

**边界 2**：`extract_domain()` 只处理域名，不处理机构身份。`theathletic.com` 与 `nytimes.com` 是两个注册域名，但属同一集团。

### 7.2 数据字典

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `publisher_id` | str | 是 | 稳定 ID，`"pub_" + slug`，如 `pub_bbc` |
| `canonical_name` | str | 是 | 规范机构名，如 `BBC` |
| `publisher_domain` | str | 是 | 主域名，如 `bbc.co.uk` |
| `verified_aliases` | list[str] | 是 | 已核实的其他域名，如 `["bbc.com"]` |
| `parent_company_id` | str\|null | 否 | 母公司 ID，如 `"co_nytimes"`；**与 publisher_id 分开保存** |
| `verification_status` | enum | 是 | `UNVERIFIED` / `VERIFIED` / `DISPUTED` |
| `evidence_url` | str | 是 | 支撑该映射的可访问材料（机构页面 / 版权页 / 工商登记） |
| `last_checked_at` | str | 是 | 最近核对时间 |

### 7.3 六条规则

| # | 规则 | 实现约束 |
|---|---|---|
| 1 | 同一机构的已核实多个域名可归并到一个 `publisher_id` | 必须 `verification_status == VERIFIED` 且 `evidence_url` 可访问 |
| 2 | 不同子域属同一注册域名时用现有 `extract_domain()` | 不重复造轮子 |
| 3 | **同一母公司旗下不同媒体不得仅凭母公司关系自动合并** | `parent_company_id` 相同 ≠ `publisher_id` 相同 |
| 4 | 母公司关系与出版机构关系**分别保存** | 两个字段，不互相推导 |
| 5 | 未能确认身份的域名保持 `UNKNOWN` | 不得猜测合并；`publisher_id = "UNKNOWN"` |
| 6 | `publisher_id` 与 `reporting_origin_id` 必须是不同概念 | 同 publisher 可多 origin；同 origin 可跨 publisher |

**规则 3 的理由**：同一集团下的两家媒体可能有独立编辑部、独立信源，在独立性判定上应视为不同发布方。把它们合并会**低估**来源独立性（过度保守，但不致命）；反过来，把不同机构合并才是危险方向。所以规则 3 是「不自动合并」，需要人工显式声明才合并。

### 7.4 测试

| # | 输入 | 预期 |
|---|---|---|
| **PA-1** | `www.bbc.co.uk` vs `bbc.co.uk` | 同一 `publisher_id`（`extract_domain()` 已处理） |
| **PA-2** | `sport.skysports.com` vs `skysports.com` | 同一 `publisher_id` |
| **PA-3** | 同一机构两个经核实的不同域名（如 `bbc.co.uk` + `bbc.com`） | alias registry 归并到 `pub_bbc`；`verified_aliases` 含 `bbc.com` |
| **PA-4** | 同一母公司旗下两家独立媒体 | **不得**因 `parent_company_id` 相同而合并；两个不同 `publisher_id`；`parent_company_id` 相同 |
| **PA-5** | 无法确认的域名（如 `sport.example.co.za`，后缀不在 `_MULTI_LABEL_SUFFIXES`） | `publisher_id = UNKNOWN`；**不得**与任何其他域名合并；`publisher_count` 按 UNKNOWN 计 1（不展开） |

**PA-5 是本次新发现的回归锚点**，直接对应 §7.1 边界 1。

---

## 八、E3 / E4 最终判定流程

### 8.1 E3

```
输入：claim_id, links(claim), evidences, origins, records

1. 候选 = { ue : ∃link(claim, ue) with support_type ∈ {direct, partial}
                ∧ supported_elements 非空 }
2. 过滤独立性：
     for ue in 候选:
       若 ue 的支撑记录 verification_path == A_SECONDARY_NEWS:
           需 REPORTING_ACQUISITION ∈ {DOC, HV} ∧ UNDERLYING_EVIDENCE ∈ {DOC, HV}
       若 verification_path == B_PRIMARY_MATERIAL:
           需 authenticity_status ∈ {DOC, HV} ∧ is_original_version ∧ intermediate_layers == NONE
3. 过滤可靠性：best_quality(ue) 达门槛
4. 过滤合并冲突：ue 未因 POSSIBLE_LINK 被默认合并；无未决 CONFLICTING_LINK_CONSTRAINT
5. 若 |结果| >= 2 且 detail_gaps 为空 且无 POTENTIAL_CONFLICT → E3
```

### 8.2 E4

```
1. 存在 Path B 记录，document_assertion_type ∈ {OFFICIAL_ANNOUNCEMENT, COURT_JUDGMENT,
   REGULATORY_ORDER, FINANCIAL_STATEMENT, CONTRACT}（PRESS_RELEASE 除外，封顶 E2）
2. official_support_mode == CONTENT_SUPPORT
3. element_coverage.required_all == true
4. 至少一个外部互证：其 ue_id ≠ 官方文件的 ue_id
5. 该互证来源两层独立性均 ∈ {DOC, HV}（Path A 走 A1–A4；Path B 走 B1–B6）
6. support_type == direct
7. 互证来源的 reporting_origin_type 不得为 MEDIA_RESTATEMENT（纯转述官方不算互证）
```

### 8.3 逐 claim 强制

```
judge_level(claim_id) -> level      # 不接受 topic 级输入
```

选题级只聚合 `min_claim_level` / `max_claim_level` / `blocking_claims`，不做升级。一份官方文件不得把整篇文章所有事实升级。

### 8.4 闸门汇总

| 级别 | 普通 | 敏感 |
|---|---|---|
| E0 / E1 | BLOCK | BLOCK |
| E2 | ALLOW_WITH_REWRITE | BLOCK |
| E3 | ALLOW | ALLOW_WITH_REWRITE |
| E4 | ALLOW | ALLOW |

两个窄例外：`E1_OFFICIAL_DIRECT_ATTRIBUTED`（`FACT_ABOUT_WORLD`）、`E1_ATTRIBUTED_STATEMENT`（`FACT_ABOUT_STATEMENT`）。**不得叠加，不改变等级显示，不提高 `min_claim_level`。**

---

## 九、完整测试矩阵

### 9.1 新增聚类测试（P1–P4）

见 §1.7。

### 9.2 新增多对多测试（N-T1–N-T4）

见 §3.9。

### 9.3 新增独立性测试

| # | 输入 | 预期字段 | 预期等级 | 失败原因 |
|---|---|---|---|---|
| **I1** | BBC 与 The Athletic 分别采访同一球员 | 2 origin、1 ue、`independent=1`、`shared_basis=["SAME_SOURCE_PERSON"]` | **≤E2** | 底层未归并 |
| **I2** | BBC 经俱乐部文件；另一家经独立参与者获得不同材料 | 2 ue、两层均 `DOCUMENTED`、`reliable_independent=2` | **E3** | 规则过严或材料未取到 |
| **I3** | 模型输出 `OWN_INTERVIEW` 但无材料 | `REPORTING_ACQUISITION=MODEL_CANDIDATE`、`proofs=[]` | **≤E1** | 模型标签被当证明 |
| **I4** | 署名 + 引语齐全，无独立采访证明 | `AUTHOR_IDENTITY=DOCUMENTED`、`QUOTE_ATTRIBUTION=DOCUMENTED`、**`REPORTING_ACQUISITION=MODEL_CANDIDATE`** | **≤E1** | 三条件被当独立采访证明 |
| **I5** | 相同底层材料被不同媒体分别报道 | `underlying_evidence_count=1`、`independent<=1` | **≤E2** | 重复计算 |
| **I6** | 人工确认独立性 | `HUMAN_VERIFIED` + `review` 六字段齐全 | 按材料结论 | 缺字段未回退 |

### 9.4 新增双路径测试

| # | 输入 | 预期 |
|---|---|---|
| **DP-1** | 两份直接取得的官方原始文件 | 均 `B_PRIMARY_MATERIAL`；**不要求** `REPORTING_ACQUISITION`；`authenticity_status=DOCUMENTED`；可计入独立 |
| **DP-2** | 一份判决书 + 一篇媒体报道其内容 | 判决书 Path B 可计入；媒体若仅转述判决 → `MEDIA_RESTATEMENT` → 不计入独立 |
| **DP-3** | `PRESS_RELEASE` 类型文件 | `document_assertion_type=PRESS_RELEASE` → 封顶 **E2** |
| **DP-4** | 判决书主张「被告确实做了被指控的事」 | `COURT_JUDGMENT` 只证明「法院如此判」；该主张缺独立证据 → **≤E2** |

**DP-4 是 §5.4 的核心回归锚点。**

### 9.5 新增 Statement 闸门测试（S-STATEMENT-1–3）

见 §6.6。

### 9.6 新增 Publisher Alias 测试（PA-1–PA-5）

见 §7.4。

### 9.7 沿用测试（不重复展开）

| 组 | 数量 | 位置 |
|---|---|---|
| S1–S7 来源组合 | 7 | V2.1.1 §7.4 |
| C1–C4 冲突 | 4 | V2.1.1 §7.5 |
| C5–C11 计数器 | 7 | V2.1.1 §7.2（C5/C6 需按 M:N 重算，见下） |
| E4-1–E4-6 | 6 | V2.1.1 §7.3 |
| T-1–T-8 | 8 | V2.1.1 §17.5 |
| J-1–J-5 | 5 | V2.1.1 §17.6 |
| X1–X4 例外 | 4 | V2.1.1 §17.4 |

**C5 / C6 需按 M:N 重算**：

| # | 场景 | V2.1.1 口径 | V2.1.2 口径 |
|---|---|---|---|
| C5 | BBC 三种独立材料 | publisher=1, origin=3 | publisher=1, **reporting_origin=3, underlying=3**（若三种材料不同） |
| C6 | PA 通稿三转 | publisher=3, origin=1 | publisher=3, **reporting_origin=1, underlying=1** |

C6 的多对多表述：3 条 record → 均连到 1 个 `WIRE_STORY` origin → 该 origin 连到 1 份 `NAMED_SOURCE` 或 `PROVIDED_MATERIAL` 底层证据。

### 9.8 验收标准

| # | 标准 | 验证 |
|---|---|---|
| 1 | P1–P4 全绿 | 自动化 |
| 2 | N-T1–N-T4 全绿（含 M2/M5 失效断言） | 自动化 |
| 3 | I1–I6、DP-1–DP-4、S-STATEMENT-1–3、PA-1–PA-5 全绿 | 自动化 |
| 4 | S1–S7、C1–C11、E4-1–E4-6、T-1–T-8、J-1–J-5、X1–X4 全绿 | 自动化 |
| 5 | 全局断言（§3.8）全部 fixture 通过 | 参数化 |
| 6 | `reporting_origin_count <= raw_record_count` 不作为断言出现（除退化情形） | grep + 代码审查 |
| 7 | 四类证明对象状态互不自动传递 | 逐对注入测试（3 对禁止边） |
| 8 | `POSSIBLE_LINK` 不参与 union | P1/P4 |
| 9 | `CANNOT_LINK` 阻止 union | P2 |
| 10 | 模型标签最高到 `MODEL_CANDIDATE` | I3 |
| 11 | `HUMAN_VERIFIED` 缺字段回退 | I6 |
| 12 | 每条 claim 可独立复算等级 | 抽样 10 条，手工复算 100% 一致 |
| 13 | 三个核心文件 `git diff --stat` 为空 | CI |

---

## 十、V2.1.1 → V2.1.2 差异清单

| # | 项 | V2.1.1 | V2.1.2 | 依据 |
|---|---|---|---|---|
| 1 | 来源关系 | 单一「合并边」+ 并查集 | **三类** MUST / POSSIBLE / CANNOT | 指令二 |
| 2 | union 条件 | 相似度 ≥0.80 即可 | **仅 `MUST_LINK`** 可 union | 指令二-4 |
| 3 | 相似度传递 | 并查集传递闭包 | **禁止**；`POSSIBLE_LINK` 不 union | 指令二-4 / P4 |
| 4 | CANNOT_LINK | 无 | union 前笛卡尔积检查，冲突则拒绝 + `CONFLICTING_LINK_CONSTRAINT` | 指令二-4 |
| 5 | 簇一致性 | 无检查 | 合并后簇内检查，`INCONSISTENT` 则全簇回退 `UNVERIFIED` | 指令二-4 |
| 6 | 数据模型 | 树形 record→origin→underlying | **多对多** + `ClaimEvidenceLink` 表 | 指令三 |
| 7 | `evidence_origin_count` | 保留 | **删除**，更名 `reporting_origin_count` | 指令三-5 |
| 8 | `reliable_source_count` | 定义在 origin | **重定义在 `ue_id`** | 本稿 §3.3 |
| 9 | 不变量 M2/M3/M5 | 成立 | **失效，删除** | 指令三-6 |
| 10 | 新增不变量 | 无 | N1–N7（M:N 专用） | 本稿 §3.7 |
| 11 | 独立性证明 | 单一 `independence` 对象 | **四类证明对象**（AUTHOR / QUOTE / ACQUISITION / UNDERLYING） | 指令四 |
| 12 | `R-R4` 三条件 | 可推 `REPORTING_ACQUISITION=DOCUMENTED` | **降级**：只推 `AUTHOR_IDENTITY`，不推 `REPORTING_ACQUISITION` | 指令四-3 |
| 13 | 核验路径 | 单一 | **双路径** A（二手）/ B（一手） | 指令五 |
| 14 | 一手材料 | 需记者采访独立性（不可能满足） | 只需 B1–B6 六项 | 指令五 |
| 15 | 文件断言范围 | 未区分 | `document_assertion_type` 六型 + 各自最高等级 | 指令五末段 |
| 16 | Statement 闸门 | 无 | **`E1_ATTRIBUTED_STATEMENT`** 六条件 + 表达模板 + 程序校验 | 指令六 |
| 17 | 两例外关系 | 单例外 | 双例外，**不得叠加**，取更严格者 | 本稿 §6.1 |
| 18 | publisher 归一 | 简单映射表 | **`publisher_alias_registry`** 八字段 + 六规则 + 公共后缀校验 | 指令七 |
| 19 | 公共后缀风险 | 未识别 | 显式识别 `_MULTI_LABEL_SUFFIXES` 仅 7 项，未命中标 `UNKNOWN` | 本稿 §7.1 |
| 20 | 跨层保守规则 | 无 | `POSSIBLE_LINK` 在 underlying 层**默认合并** | 本稿 §1.6 |
| 21 | 测试 | S/I/C/E4/X/T/J | **+P1–P4、N-T1–N-T4、DP-1–DP-4、S-STATEMENT-1–3、PA-1–PA-5** | 指令八 |

---

## 十一、尚未解决的风险与能力限制

| # | 风险 | 影响 | 缓解 | 状态 |
|---|---|---|---|---|
| **R-1** | `MUST_LINK` 判定需要材料，抓取能力弱时多数关系落 `POSSIBLE_LINK` | origin 数偏高，但独立性计数不受影响（跨层保守合并） | 接受：宁可高估 origin，不可高估独立 | 设计取舍 |
| **R-2** | 无 PDF 解析库（`requirements.txt` 仅 `requests` + `google-genai`） | Path B 的官方 PDF 无法验证 `R-UE1`；`TIMING_UNRESOLVED` | 只支持 HTML + 纯文本；PDF 标 `partial` | **未解决** |
| **R-3** | 无 HTML 正文抽取库 | `supporting_evidence_span` 抽不到 → `R-UE1`/`R-UE5` 失效 | 优先 `manual_evidence` | **未解决** |
| **R-4** | `_MULTI_LABEL_SUFFIXES` 仅 7 项 | `co.za` / `com.mx` / `co.in` 等站点被压成同一 `publisher_id` → 误触发 `ML-6` | alias registry 前置公共后缀校验，未命中标 `UNKNOWN`（PA-5） | 部分缓解 |
| **R-5** | `CANNOT_LINK` 拒绝合并后，两集合都不可计入独立来源 | 真实独立的来源可能被误拒 → 低估 | 输出 `NEEDS_HUMAN_REVIEW` 清单，人工可覆盖 | 设计取舍 |
| **R-6** | 簇一致性检查发现冲突时无法可靠拆分 | 整簇回退 `UNIFIED`，该簇全部白找 | 记录完整 `link_log` 供人工重建 | 部分缓解 |
| **R-7** | `ClaimEvidenceLink` 的 `supported_elements` 由模型抽取 | 抽错 → 要素覆盖判断错 | 要素必须能在 `supporting_evidence_span` 中字面命中，否则该要素不计 | 部分缓解 |
| **R-8** | `document_assertion_type` 由模型判定 | 把 `PRESS_RELEASE` 判成 `OFFICIAL_ANNOUNCEMENT` → 等级虚高 | 程序按发布方域名 + 文件标题关键词反查；冲突时取更严格 | 部分缓解 |
| **R-9** | Statement 闸门的「断言式完成态」词组是白名单 | 中文表述多样，可能漏拦 | 白名单可扩展；漏拦由人工复核兜底 | 观察项 |
| **R-10** | `publisher_alias_registry` 需人工维护 | 漏维护 → 独立性虚高或虚低 | 建立审查流程；未确认一律 `UNKNOWN` | **需流程配套** |
| **R-11** | 多对多模型使实现复杂度上升约一档 | 开发工作量增加 | 分层实现（先 Record/Origin/UE，再 CEL） | 接受 |
| **R-12** | 四态 + 四类证明对象的人工负担 | `DOCUMENTED` 达成率低 → 多数选题停 E1/E2 | 输出「待补材料清单」指导人工 | **需产品决策** |
| **R-13** | `POSSIBLE_LINK` 跨层默认合并可能过度保守 | 真实独立的来源被当成同源 → 低估 | 提供 `CL-*` 材料即可解除 | 设计取舍 |

---

## 十二、未来开发预计修改的文件清单（**本次不修改**）

### 12.1 新增文件

| 路径 | 职责 | 阶段 |
|---|---|---|
| `tools/topic_verifier/__init__.py` | 包入口 | T1 |
| `tools/topic_verifier/models.py` | **Record / ReportingOrigin / UnderlyingEvidence / ClaimEvidenceLink / ProofRecord / AmountSemantics / Verdict / Report** | T1 |
| `tools/topic_verifier/input.py` | 四种输入模式 + `manual_evidence` 校验 | T1 |
| `tools/topic_verifier/ai_adapter.py` | `TopicVerifierAIAdapter` | T1 |
| `tools/topic_verifier/publisher_registry.py` | **`publisher_alias_registry` + 公共后缀校验 + `normalize_publisher()`** | T2 |
| `tools/topic_verifier/claims.py` | 主张拆分 + 三道闸 + `elements[]` + `claim_evidence_model` 反查 | T2 |
| `tools/topic_verifier/acquire.py` | 抓取 + `excerpt` / `covers` / `verification_path` 判定 | T2 |
| `tools/topic_verifier/links.py` | **三类关系判定 `ML-*` / `CL-*` + 约束并查集** | T3 |
| `tools/topic_verifier/evidences.py` | **UnderlyingEvidence 抽取与聚类 + 跨层保守合并** | T3 |
| `tools/topic_verifier/independence.py` | **四类证明对象 × 四态状态机 + `R-RA*` / `R-UE*` 规则引擎** | T3 |
| `tools/topic_verifier/paths.py` | **双路径分派：Path A 四项 / Path B 六项 + `document_assertion_type`** | T3 |
| `tools/topic_verifier/counters.py` | 六个计数器 + 派生 + N1–N7 断言 | T3 |
| `tools/topic_verifier/verify.py` | `official_support_mode` + `element_coverage` + E4 七条件 | T3 |
| `tools/topic_verifier/conflict.py` | `conflict_candidate_key` + `AmountSemantics` | T4 |
| `tools/topic_verifier/levels.py` | E0–E4 决策表 + `output_class` | T4 |
| `tools/topic_verifier/gate.py` | 闸门 + **两个窄例外（不叠加）** + statement 表达校验 | T5 |
| `tools/topic_verifier/report.py` | 报告渲染 + 待补材料清单 | T5 |
| `tools/topic_verifier/cli.py` | 命令行入口 | T5 |
| `tests/test_tv_input.py` | T1 | T1 |
| `tests/test_tv_claims.py` | 三道闸 + claim 类型反查 | T2 |
| `tests/test_tv_publisher.py` | **PA-1–PA-5** | T2 |
| `tests/test_tv_links.py` | **P1–P4 + 约束并查集 + 确定性** | T3 |
| `tests/test_tv_evidences.py` | **I1 / I5 / N-T3 + 跨层合并** | T3 |
| `tests/test_tv_independence.py` | **I2 / I3 / I4 / I6 + 三条禁止边** | T3 |
| `tests/test_tv_paths.py` | **DP-1–DP-4** | T3 |
| `tests/test_tv_counters.py` | **C5 / C6 / C7 / C8 + N-T1–N-T4 + M1–M9 参数化** | T3 |
| `tests/test_tv_verify.py` | **E4-1–E4-6**、C10、C11 | T3 |
| `tests/test_tv_conflict.py` | C1–C4 | T4 |
| `tests/test_tv_levels.py` | T-3、T-6、等级一致性 | T4 |
| `tests/test_tv_gate.py` | **X1–X4 + S-STATEMENT-1–3 + 两例外不叠加** | T5 |
| `tests/test_tv_report.py` | 角度引用约束 | T5 |

### 12.2 修改的既有文件

**无。** `bot.py` / `evidence.py` / `ai_provider.py` / `state.json` / `requirements.txt` / `.github/workflows/*` 零改动。

### 12.3 新增依赖

**无。** 只用 `requests` + 标准库。

---

## 十三、本次工作边界与检查

### 13.1 允许的操作（已执行）

- 阅读 `DESIGN_V2_1_1_TOPIC_VERIFIER.md`
- 只读检查 `evidence.py` 的 `extract_domain()`（:132）、`_MULTI_LABEL_SUFFIXES`（:88）、`classify_source()`、`independent_sources()`、`_report_similarity()`
- 新建本文档

### 13.2 禁止的操作（未执行）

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
| 接入 Telegram / 生产工作流 | 未接入 |

### 13.3 本次唯一写入

`docs/reports/DESIGN_V2_1_2_TOPIC_VERIFIER.md`（新增，未跟踪）。

---

**等待设计审核。审核通过前不进入开发，不创建分支。**
