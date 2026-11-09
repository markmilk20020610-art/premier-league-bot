# `topic_verifier` 设计文档 V2.1

> ⚠️ **本稿已被 `DESIGN_V2_1_1_TOPIC_VERIFIER.md` 取代。**
> 保留仅作变更追溯。三处关键修正：
> ① 单布尔 `independence_verified` 已拆成 `reporting_origin_independence` / `underlying_evidence_independence` 两维度 + 四态证明；
> ② 数学不变量 `evidence_origin_count <= publisher_count` **不成立，已删除**（一家媒体可有多个独立证据起点）；
> ③ `independent_source_count` 改为按 `underlying_origin_id` 去重，不是按 `origin_id`。

**状态**：已取代（superseded）。未修改任何代码。
**基准**：V2 设计 + 用户 V2.1 修订指令六条。
**取代**：`DESIGN_V2_TOPIC_VERIFIER.md`（V2 中「PA 通稿多转载 = E2」的判定作废）。

---

## 0. V2.1 修订摘要

V2 通过技术方向审核，但有五处必须修正。其中第 1 条是**定义级错误**，其余是收紧。

| # | 问题 | V2 | V2.1 | 性质 |
|---|---|---|---|---|
| 1 | 转载组合定级 | BBC+Sky+Mirror 转同一 PA 稿 = **E2** | **E1** | 定义级错误，必须改 |
| 2 | 计数维度 | 3 个计数器（raw / independent / reliable） | **5 个计数器**，新增 `publisher_count` 与 `evidence_origin_count` | 概念缺失 |
| 3 | `source_quality` 语义 | 含糊（「不参与定级」但表述不清） | 明确两件事：**不作加分项** + **作可靠来源资格筛选** | 概念澄清 |
| 4 | E4 互证审查 | 只查「互证来源 ≠ 官方域名」 | 审查**证据起点**，转述官方公告不算互证 | 收紧 |
| 5 | 冲突时间约束 | `time_bucket` 进 key，硬排除 | 移出 key，改为**软属性** `time_gap_days` | 修复过严 |
| 6 | 金额比较 | 未处理口径 | 货币 / 固定 / 浮动 / 总额 / 租借 / 分期，口径不同 → `COMPARISON_SCOPE_MISMATCH` | 新增 |

D-1 决策已确认：采用方案 A，严格限定六条件，新增 `gate_exception = E1_OFFICIAL_DIRECT_ATTRIBUTED`。

---

## 一、五个来源计数器（V2.1 核心）

### 1.1 为什么必须区分「发布方」与「证据起点」

V2 的错误根源：把「发布方数量」当成「证据数量」。

BBC、Sky、Mirror 是 3 个发布方，但它们转述同一篇 PA 通稿时，只提供 **1 份事实材料**。发布方增加不带来新事实，因此不能升级证据等级。

V2.1 引入 `evidence_origin_count`：**证据起点数**，即「独立的事实采集行为」的次数。

### 1.2 五个字段定义

| 字段 | 定义 | 计算方式 |
|---|---|---|
| `raw_record_count` | 原始记录条数 | 抓取到的记录数，按 `canonical_url()` 去重（同 URL 算 1） |
| `publisher_count` | 不同发布方数量 | 按 `domain` 去重（`build_records()` 的 `domain` 字段，已处理 Google News publisher 归属） |
| `evidence_origin_count` | **证据起点数** | 按 §1.3 的 origin 聚类规则归并后的簇数 |
| `independent_source_count` | 经独立性验证的来源数 | origin 簇中 `independence_verified = true` 的数量 |
| `reliable_source_count` | 达到可靠资格的来源数 | origin 簇中通过 §3.2 资格筛选的数量 |

**三者关系恒成立**（可作为断言写进测试）：

```
evidence_origin_count <= publisher_count <= raw_record_count
independent_source_count <= evidence_origin_count
reliable_source_count    <= evidence_origin_count
```

### 1.3 origin 聚类规则（证据起点识别）

按顺序尝试，命中即合并。**这是 V2.1 最需要精确实现的部分。**

| 序 | 规则 | 判据 | 合并结果 |
|---|---|---|---|
| 1 | **同一原始文件** | `canonical_url()` 相同（同一份 PDF / 公告页 / 法院文书） | 1 个 origin |
| 2 | **同一通讯社通稿** | `_wire_service()` 命中同一服务商 **且** `_report_similarity() >= 0.80` | 1 个 origin |
| 3 | **同一原始采访/发布会** | 引语指纹相同（连续 ≥8 词的引号内片段完全一致）+ 被引对象相同 | 1 个 origin |
| 4 | **显式转述** | 文本含 `according to / as reported by / 援引 / 转述 / 据…报道` 且被引来源可识别 | 归入**被引来源**的 origin |
| 5 | **高相似度** | `_report_similarity() >= REPRINT_THRESHOLD`（0.80） | 1 个 origin |
| 6 | 以上都不命中 | — | **各自成簇，但 `independence_verified = false`** |

规则 6 是 V2.1 的语义转向：**默认不独立，需要正面证据才能认定独立。**

### 1.4 举证责任倒置

V2 沿用 `independent_sources()` 的默认 `trusted=True`（有域名就算可信）。V2.1 改为：

```
independence_verified = false   # 默认
```

只有满足以下**任一正面证据**才置 `true`：

| 正面证据 | 判据 |
|---|---|
| `OWN_INTERVIEW` | 自有采访标记：`told X` / `in an interview with` / 独家署名 / 记者署名 + 直接引语 |
| `OWN_DATA` | 自有数据：自建数据库、自购数据、自有统计（非转引） |
| `PRIMARY_DOCUMENT` | 直接持有并引用了原始文件（非二手转述） |
| `DIFFERENT_SOURCE_PERSON` | 明确的不同信息源人物（不同记者、不同俱乐部官员、不同经纪人） |

无法给出正面证据 → `independence_verified = false` → 即使有 2 个 origin，最高也只能 **E2**。

这与用户规则 4 完全一致：「两个不同来源但独立性尚未确认 → E2」。

### 1.5 三个典型组合的计数结果

| 组合 | raw | publisher | origin | independent | reliable | 级别 |
|---|---|---|---|---|---|---|
| 一条 Sky 报道 | 1 | 1 | 1 | 0 | 1 | **E1** |
| BBC + Sky + Mirror 转同一 PA 稿 | 3 | 3 | **1** | 0 | 1 | **E1** |
| 两个来源起点不同，独立性无法确认 | 2 | 2 | 2 | **0** | 2 | **E2** |
| BBC + The Athletic 各自独立采访 | 2 | 2 | 2 | **2** | 2 | **E3** |
| 官方原始文件 + BBC 独立调查 | 2 | 2 | 2 | 2 | 2 | **E4** |
| 官方公告 + BBC 仅转述公告 | 2 | 2 | **1** | 0 | 1 | **E1**（不得 E4） |

第三行是关键：`publisher_count = 2` 但 `independent = 0` → E2。这正是「两个不同来源但独立性尚未确认」。

第六行是关键：BBC 转述官方公告，按规则 4（显式转述）并入官方 origin → `origin = 1` → E1。**转述不产生新起点。**

---

## 二、E0–E4 定义与定级决策表

### 2.1 定义（原定，未改动）

| 级别 | 定义 | V2.1 程序判据 |
|---|---|---|
| **E0** | 没有可靠证据，或存在无法解决的硬冲突 | `evidence_origin_count == 0`，或 `HARD_CONFLICT`，或全部来源 `UNKNOWN`，或主张无法定位 |
| **E1** | 单一来源，尚未独立确认，仅作为调查线索 | `evidence_origin_count == 1` |
| **E2** | 两个或以上来源，但来源独立性或关键细节仍不足，可以谨慎表达 | `evidence_origin_count >= 2` 且（`independent_source_count == 1` 或 `detail_gaps` 非空 或 `POTENTIAL_CONFLICT`） |
| **E3** | 多个独立可靠来源支持核心事实 | `independent_source_count >= 2` 且 `reliable_source_count >= 2` 且 `detail_gaps` 为空 且无未决冲突 |
| **E4** | 官方原始文件、原始记录与独立来源相互印证 | 见 §4 六个必要条件，全部满足 |

### 2.2 决策表（首命中即停）

```
1. claim_kind ∈ {inference, evaluation}                → NOT_VERIFIABLE（不参与闸门）
2. origin_span_not_found 或 evidence_origin_count == 0  → E0  reason=no_evidence
3. HARD_CONFLICT 或 SELF_CONTRADICTION                  → E0  reason=conflicting
4. E4 六条件全部满足                                     → E4
5. independent_source_count >= 2
   且 reliable_source_count >= 2
   且 detail_gaps 为空
   且无 POTENTIAL_CONFLICT                              → E3
6. evidence_origin_count >= 2                           → E2
7. evidence_origin_count == 1                           → E1
8. 其余                                                  → E1（保守兜底）
9. 最终 = min(上述, 所有专项检查 cap_level)
```

第 9 步保留 V2 的「只降不升」。

### 2.3 为什么 E3 要同时要求 `independent >= 2` 和 `reliable >= 2`

两个条件不同：
- `independent_source_count` 回答「有几个真正独立的采集行为」
- `reliable_source_count` 回答「其中几个够格当证据」

2 个独立但都是八卦站 → independent=2, reliable=0 → 不满足 E3，落到 E2。这是对的：独立不等于可靠。

---

## 三、`source_quality` 的两个用途（必须严格区分）

用户明确要求区分「加分项」与「资格筛选」。V2.1 落成两条硬规则。

### 3.1 不作加分项

```
source_quality 不参与 evidence_level 计算。
```

- 单一 `TIER1` 来源不因「TIER1」而升到 E2。
- 单一 `OFFICIAL_PRIMARY` 不因「官方」而升到 E3。
- 等级只由 §2.2 决策表的五个计数器与检查结果决定。

**可测断言**：把同一组证据的 `source_quality` 从 `TIER1` 改成 `LOW_TRUST`，`evidence_level` 不得变化（只有 `reliable_source_count` 会变，进而可能影响 E3 是否成立——这是资格筛选的正常后果，不是加分）。

### 3.2 作可靠来源资格筛选

```
只有 source_quality ∈ {OFFICIAL_PRIMARY, LEAGUE_CLUB_REGULATOR_STATEMENT, TIER1, WIRE}
的来源，才计入 reliable_source_count。
```

这是**门**，不是**分**：它决定「这个 origin 算不算数」，不决定「加多少等级」。

`LOW_TRUST` / `UNKNOWN` / `AGGREGATOR` / `THIRD_PARTY_ANALYSIS` 的来源：
- 仍进入 `evidence_origin_count`（它们确实是独立的采集行为）
- 不计入 `reliable_source_count`
- 因此单独存在时最多 E2

### 3.3 输出结构

```json
"source_quality": {
  "best": "TIER1",
  "best_publisher": "bbc.co.uk",
  "official_primary_present": false,
  "per_origin": [
    {"origin_id": "o1", "best": "TIER1", "qualifies_as_reliable": true},
    {"origin_id": "o2", "best": "LOW_TRUST", "qualifies_as_reliable": false}
  ],
  "note": "仅用于可靠来源资格筛选，不参与等级加分"
}
```

`note` 是固定文案，防止下游误读。

---

## 四、E4 的独立证据审查（V2.1 收紧）

### 4.1 六个必要条件（全部满足）

```
1. 存在官方原始文件或原始记录
   source_quality.best ∈ {OFFICIAL_PRIMARY, LEAGUE_CLUB_REGULATOR_STATEMENT}
   且 content_type ∈ {html, pdf}，fetch_status == ok

2. 官方材料直接支持主张的全部实质要素
   official_support_mode == CONTENT_SUPPORT

3. 要素完整覆盖
   element_coverage.required_all == true

4. 至少一个真正独立的互证来源
   corroboration_origin_independent_of_official == true

5. support_type == direct

6. 官方来源与互证来源不是不同发布渠道的同一份材料
   official_origin_id != corroboration_origin_id
```

### 4.2 第 4 条的判定：审查证据起点，不是比域名

V2 只查「互证来源域名 ≠ 官方域名」，这不够。BBC 转述俱乐部公告，域名不同，但证据起点相同。

`corroboration_origin_independent_of_official` 判定：

| 检查 | 判定 | 结果 |
|---|---|---|
| 互证来源的 origin 簇是否与官方文件同簇（§1.3 规则 1/4/5） | 同簇 | `false` |
| 互证来源文本是否含显式转述标记（`according to the club statement` / `the club said` / `援引俱乐部公告`） | 含 | `false` |
| 互证来源的 `evidence_basis` 是否仅含 `OFFICIAL_RESTATEMENT` | 仅含 | `false` |
| 互证来源是否含 §1.4 的正面独立证据（`OWN_INTERVIEW` / `OWN_DATA` / `PRIMARY_DOCUMENT` / `DIFFERENT_SOURCE_PERSON`） | 含 | `true` |
| 以上都判不出 | — | `false`（保守） |

**第 5 行是举证责任倒置的体现**：判不出独立就当不独立。

### 4.3 不满足第 4 条的后果

若 `corroboration_origin_independent_of_official == false`：

- 互证来源并入官方 origin → `evidence_origin_count = 1`
- 等级降为 **E1**（不是 E2、不是 E3）
- 记 `official_restatement_only = true`
- `open_questions` 增加「需要找到不依赖官方公告的独立证据」

这与 §1.5 第六行一致，也是用户「官方公告 + BBC 仅转述公告 → 不得 E4」的直接落地。

### 4.4 补充断言

| 场景 | `origin` | `corroboration_independent` | 级别 |
|---|---|---|---|
| 官方 PDF + BBC 独立调查（自有采访） | 2 | true | **E4** |
| 官方 PDF + BBC 转述公告 | 1 | false | **E1** |
| 官方 PDF + BBC 转述 + Sky 转述 | 1 | false | **E1** |
| 官方 PDF + 无任何其他来源 | 1 | — | **E1**（触发 §5 例外） |
| 官方 PDF 要素覆盖不全 + BBC 独立 | 2 | true | **E2**（`official_partial_support`） |

---

## 五、闸门与 D-1 例外（已确认方案 A）

### 5.1 基础闸门

| 级别 | 普通选题 | 敏感选题（指控/处罚/违法/重大财务违规） |
|---|---|---|
| E0 | BLOCK | BLOCK |
| E1 | BLOCK（默认） | BLOCK |
| E2 | ALLOW_WITH_REWRITE | **BLOCK** |
| E3 | ALLOW | ALLOW_WITH_REWRITE（必须含官方文件，否则 BLOCK） |
| E4 | ALLOW | ALLOW |

### 5.2 例外：`E1_OFFICIAL_DIRECT_ATTRIBUTED`

**等级定义不变，E1 仍显示 E1，不得偷偷升级。**

六个条件**全部满足**才触发：

| # | 条件 | 程序判据 |
|---|---|---|
| 1 | 仅限官方直接发布、明确陈述的**普通事实公告** | `announcement_type == "ordinary_fact_announcement"`（签约 / 续约 / 任命 / 伤情 / 赛程 / 票务）；排除 `position_statement` / `regulatory_decision` / `financial_disclosure` |
| 2 | 必须改写为明确归属官方机构的表达 | 强制 `render_as = ATTRIBUTED_TO_OFFICIAL`，模板：「据{官方机构}官方公告，……」 |
| 3 | 不得延伸公告未明确支持的细节 | `forbidden_extensions` 非空时强制校验（见 5.3） |
| 4 | 不适用高风险主题 | `sensitive_topic == false` 且 `claim_kind == reported_fact` |
| 5 | **按单条 claim 生效** | `scope == "single_claim_only"`；禁止连带放行其他 claim |
| 6 | 每次触发记录完整审计信息 | 必填 `exception_id` / `hit_conditions` / `rewrite_requirement` / `original_evidence` |

### 5.3 例外记录结构

```json
{
  "gate_exception": "E1_OFFICIAL_DIRECT_ATTRIBUTED",
  "exception_id": "exc_20261109T1252_c1_7f3a",
  "claim_id": "c1",
  "level_unchanged": "E1",
  "hit_conditions": {
    "evidence_origin_count": 1,
    "source_quality_best": "OFFICIAL_PRIMARY",
    "claim_kind": "reported_fact",
    "official_support_mode": "CONTENT_SUPPORT",
    "announcement_type": "ordinary_fact_announcement",
    "sensitive_topic": false,
    "element_coverage_required_all": true
  },
  "render_as": "ATTRIBUTED_TO_OFFICIAL",
  "rewrite_requirement": "必须改写为「据{官方机构}官方公告，……」的明确归属表达，不得省略归属",
  "forbidden_extensions": [
    "注册完成（未在公告中陈述）",
    "转会费金额（公告未披露）",
    "合同年限（公告未披露）",
    "浮动费用（公告未披露）",
    "体检结果（公告未陈述）"
  ],
  "original_evidence": {
    "source_id": "src_a1b2",
    "url": "https://www.arsenal.com/news/...",
    "published_at": "2026-11-08",
    "excerpt": "We are delighted to announce that X has signed a long-term contract.",
    "supporting_span": "has signed a long-term contract"
  },
  "scope": "single_claim_only",
  "applies_to_other_claims": false
}
```

`forbidden_extensions` 的生成逻辑：取该 claim 的 `elements` 中**未被官方文本覆盖**的要素（`element_coverage.missing`），转成人类可读的禁止项。这样禁止清单是**由证据算出来的**，不是手写模板。

`applies_to_other_claims` 恒为 `false`，字面常量。

### 5.4 例外不得滥用的三条护栏

1. **一次选题最多 2 次触发**，超过 → 该选题整体降级为 BLOCK，记 `exception_overuse`。理由：连续 3 条都靠例外放行，说明这个选题本身证据不足。
2. **例外触发率纳入复盘指标**。若某类选题长期 100% 依赖例外，说明抓取能力有缺口（拿不到独立来源），不是选题的问题。
3. **例外不改变 `min_claim_level`**。选题级 `min_claim_level` 仍按原始等级计算，闸门决定与等级显示分离。

---

## 六、输入模型与原文/证据分离（沿用 V2，不变）

### 6.1 输入结构

```json
{
  "topic_title": "...",
  "source_url": "https://...",
  "topic_description": "可选",
  "investigation_questions": ["..."],
  "manual_evidence": [
    {"text": "...", "url": "...", "publisher": "...", "published_at": "...", "declared_kind": "official"}
  ],
  "event_date": "2026-06-01",
  "event_date_unknown": false,
  "as_of": "2026-11-09T12:52:55+08:00"
}
```

`declared_kind` 必须过 `classify_source()`；域名与声明不符时以域名为准，记 `user_label_conflict`。

### 6.2 两个 span 严格分离

```json
{
  "claim_origin": {
    "kind": "user_input | news_title | pasted_text | url_body",
    "span": "...",
    "note": "待核验材料，不计入证据"
  },
  "evidence": [
    {
      "source_id": "src_a1b2",
      "url": "https://...",
      "publisher": "...",
      "published_at": "2026-05-14",
      "fetched_at": "2026-11-09T12:53:10+08:00",
      "fetch_status": "ok | blocked | timeout | not_fetched",
      "content_type": "html | pdf | text",
      "excerpt": "...",
      "supporting_span": "...",
      "support_type": "direct | partial | related | contradicts",
      "evidence_basis": ["OWN_INTERVIEW | OWN_DATA | PRIMARY_DOCUMENT | OFFICIAL_RESTATEMENT | SECONDHAND"],
      "supports_elements": ["e1", "e2"],
      "origin_id": "o1",
      "counted": true
    }
  ]
}
```

**四条硬规则（不变）：**

1. `claim_origin` 永不计入证据。
2. 只有 `fetch_status == "ok"` 且 `support_type ∈ {direct, partial}` 才计入计数。
3. `fetch_status != "ok"` 的来源保留但 `counted = false`。
4. `supporting_span` 必须是 `excerpt` 的子串，否则该证据作废（`span_not_in_excerpt`）。

`evidence_basis` 是 V2.1 新增字段，直接服务于 §1.4 的举证责任倒置——它是「这个来源自己做了什么采集」的声明，没有它就无法判定独立性。

---

## 七、主张拆分与三道闸（沿用 V2）

claim 结构、三道闸（origin_span 子串校验 / 数字溯源 / 类型降级）、12 条上限、`investigation_questions` 优先排序——均沿用 V2，无改动。

唯一补充：`elements[]` 的 `required` 标记在 V2.1 里作用更重（E4 第 3 条 + 例外第 3 条的 `forbidden_extensions` 都依赖它）。生成规则：`required = true` 当且仅当该要素属于 `actor` / `action` / `outcome` 三类；`count` / `date` 类按是否出现在 `claim_origin.span` 中判定。

---

## 八、时间模型（沿用 V2）

六字段：`event_date` / `published_at` / `effective_from` / `effective_until` / `season_scope` / `as_of`。

`as_of` 仅代表核验时刻，**不得代替 `event_date`**；缺失 → `event_date_unknown = true` + `TIMING_UNRESOLVED` + 封顶 E2。

规则适用检查需五类证据齐备（官方原文 / 生效时间 / 适用对象 / 适用赛季 / 过渡条款），缺一即 `TIMING_UNRESOLVED`。正则只作抽取辅助，判定依据必须是可复核的原文片段。

---

## 九、冲突检测（V2.1 修改两处）

### 9.1 `time_bucket` 移出 key，改为软属性

V2 把 `time_bucket` 放进 `conflict_candidate_key`，导致相差两天的两篇报道进不了同一候选组。这是过严的硬排除。

V2.1：

```
conflict_candidate_key = (
    frozenset(subjects),      # event_subjects()
    event_type,               # primary_event_type()
    frozenset(persons)        # person_names()，仅 PERSON_CENTRIC_TYPES
)
# 不含数字（V2 已定），也不含时间（V2.1 修改）
```

组内两两计算 `time_gap_days = |published_at_a - published_at_b|`：

| `time_gap_days` | 处理 |
|---|---|
| ≤ 7 | 正常比较 |
| 8–30 | 正常比较，记 `TEMPORAL_DISTANCE` |
| > 30 | **仍比较**，记 `LONG_GAP_REVIEW`，冲突结论需人工确认 |

**任何情况下都不因时间差排除候选。** 时间差只影响「是否需要人工复核」，不影响「是否进入比较」。

### 9.2 金额语义比较（新增）

`AmountSemantics` 结构：

```json
{
  "raw": "£40m plus £10m in add-ons",
  "currency": "GBP",
  "fixed_fee": 40000000,
  "variable_fee": 10000000,
  "total_package": 50000000,
  "loan_fee": null,
  "payment_structure": "installments | lump_sum | unknown",
  "scope": "FIXED_ONLY | TOTAL_PACKAGE | LOAN_FEE | UNKNOWN"
}
```

比较规则（逐层短路）：

| 序 | 条件 | 判定 | 是否事实冲突 |
|---|---|---|---|
| 1 | `currency` 不同 | `CURRENCY_MISMATCH` | **否**（需汇率才能比） |
| 2 | `scope` 不同（`FIXED_ONLY` vs `TOTAL_PACKAGE`） | `COMPARISON_SCOPE_MISMATCH` | **否**（口径不同） |
| 3 | `payment_structure` 不同且一方未知 | `PAYMENT_STRUCTURE_UNCLEAR` | **否**（信息不足） |
| 4 | 同币种 + 同 scope + 同 structure + 数值不同 | `NUMERIC_CONFLICT` | **是** |
| 5 | 同币种 + 同 scope + 同 structure + 数值相同 | 无冲突 | — |

**关键设计**：比较是**逐字段独立**的，不是逐记录对。金额一致不阻断其他字段比较——`fee` 相同但 `contract_years` 不同，仍须报 `CONTRACT` 冲突。

### 9.3 其他争议字段

| 字段 | 抽取 | 冲突类型 |
|---|---|---|
| `fee` | §9.2 语义结构 | `NUMERIC` / `SCOPE_MISMATCH` |
| `contract_years` | 数字 + `year(s)` / `年` | `NUMERIC` |
| `sanction` | 扣分 / 罚款 / 禁赛场次 | `NUMERIC` |
| `event_date` | 日期表达式 | `DATE` |
| `outcome_verb` | signed / agreed / bid / rejected / medical | `VERB` |
| `attribution` | 谁说的 | `ATTRIBUTION` |

**不得用 `_key_numbers()`**（`evidence.py:727`）：它返回 `f"{数字}{单位首字符}"` 的裸集合，`£40m` 与 `€40m` 碰撞，`40 million` 与 `40m` 不匹配，`2026` 赛季年份会被误当金额。必须类型化抽取。

### 9.4 冲突分级与职责边界

| 情形 | 判定 | 等级影响 |
|---|---|---|
| 同 key + 同字段 + 值不同（可比口径） | `HARD_NUMERIC_CONFLICT` | **E0** |
| 同 key + 口径不同 | `COMPARISON_SCOPE_MISMATCH` | 封顶 E2（不计冲突） |
| 同 key + 相反立场动词 | `detect_conflict()` 的 `program` 路径 | E0 |
| 同源自相矛盾 | `detect_conflict()` 的 `claims` 路径 | E0 |
| 时间差 > 30 天的冲突 | `LONG_GAP_REVIEW` | 封顶 E2 + 人工确认 |

```
same_event()              → 只用于「证据是否相关」，不用于冲突检测
filter_related()          → 只用于缩小证据池，不用于判定矛盾
origin_cluster()          → 只用于计数与 E4 互证审查，不用于冲突检测
conflict_candidate_key()  → 只用于冲突候选分组（不含数字、不含时间）
detect_conflict()         → 只用于立场冲突，与 conflict_candidate_key 并联
```

---

## 十、推断与评价的下游契约（沿用 V2）

五分类 `output_class`：`CONFIRMED_FACT` / `ATTRIBUTED_REPORT` / `REASONABLE_INFERENCE` / `SUBJECTIVE_EVALUATION` / `UNCONFIRMED`。

映射：
- `level ∈ {E3, E4}` 且 `support_type == direct` → `CONFIRMED_FACT`
- `level ∈ {E1, E2}` 且有证据 → `ATTRIBUTED_REPORT`
- `claim_kind == inference` → `REASONABLE_INFERENCE`
- `claim_kind == evaluation` → `SUBJECTIVE_EVALUATION`
- `level == E0` → `UNCONFIRMED`

后三类**不得**被内容生产系统改写成确定事实。每条 claim 带 `render_as`，生产系统只按该字段渲染。

例外触发的 claim 额外带 `render_as = ATTRIBUTED_TO_OFFICIAL`，优先于 `ATTRIBUTED_REPORT`。

`recommended_angles` 必须引用已存在的 claim_id，并声明 `uses_output_classes`；引用不存在的 claim_id → 丢弃该角度。

---

## 十一、第三方分析与 `analysis_convergence`（沿用 V2）

`THIRD_PARTY_ANALYSIS` **不进入任何计数器**：
- 不计入 `evidence_origin_count`
- 不计入 `independent_source_count`
- 不计入 `reliable_source_count`
- 引用第三方分析的 claim 封顶 **E1**

`analysis_convergence` 独立记录，`affects_evidence_level` 为**恒为 `false` 的字面常量**。

V2.1 补充：`analysis_convergence.shared_dependency` 为必填。若两位分析师引用同一份财报 → `shared_dependency` 非空 → `agreement` 可标 `convergent`，但**不产生任何等级影响**。

---

## 十二、AI 适配层（零改动，沿用 V2）

`TopicVerifierAIAdapter` 复用 `AIRouter` 公开接口，`ai_provider.py` **零改动**。

调用链证据（逐行可查）：

| 位置 | 代码 | 作用 |
|---|---|---|
| `ai_provider.py:799` | `generate_content(self, prompt, **kw) → self._call(...)` | 公开入口，`**kw` 透传 |
| `ai_provider.py:843` | `res = getattr(provider, task)(prompt, **kw)` | `task` 与 `max_tokens` 透传 |
| `ai_provider.py:373` | `def generate_content(self, prompt, task="generate_content", **kw)` | 接收任意 task |
| `ai_provider.py:378` | `kw.get("max_tokens") or max_output_tokens.get(task, 1200)` | 未知 task 有 1200 兜底 |
| `ai_provider.py:700` | `self.state = state if isinstance(state, dict) else {}` | 传 `{}` 即隔离 |
| `ai_provider.py:464` | `if not isinstance(data, dict): PARSE_ERROR` | 必须返回 JSON **对象** |

两个 task：`verify_claims`（1800 tokens）、`suggest_angles`（900 tokens）。`--quiet` 抑制 `_record()` 的 stdout 输出（:734）。

不可信输入用 `bot.py:2532-2549` 的围栏常量，**复制不 import**。

---

## 十三、架构与数据流

```
T0 输入层（人工入口，不读 state.json / news_pool / processed_urls）
        │
        ▼
T1 主张拆分  ★模型 1（verify_claims）→ claims[] + elements[]
   闸1 origin_span 子串 → 闸2 数字溯源 → 闸3 类型降级
        │
        ▼
T2 证据获取  纯程序
   ① source_url 抓取  ② Google News RSS 检索  ③ manual_evidence
   ④ build_records() → query_anchor（仅匹配，非证据）
   ⑤ 抽 evidence_basis / excerpt / supporting_span
        │
        ▼
T3 证据起点聚类  纯程序  ← V2.1 新增核心
   origin_cluster()：同文件/同通稿/同引语/显式转述/高相似度 → 合并
   independence_verified 判定（举证责任倒置）
   → 五个计数器
        │
        ▼
T4 主张级核验  纯程序
   official_support_mode 三态 → element_coverage()
   → corroboration_origin_independent_of_official（E4 第 4 条）
        │
        ▼
T5 专项检查 + 冲突  纯程序
   六项检查 + conflict_candidate_key（无数字无时间）
   + AmountSemantics 比较 + detect_conflict() 并联
        │
        ▼
T6 定级  纯程序
   E0–E4 + source_quality + output_class + gate_exception
        │
        ▼
T7 报告与闸门  程序渲染  ★模型 2（suggest_angles）只写角度
```

---

## 十四、输出结构

```json
{
  "schema_version": "topic_verifier/2.1",
  "topic_title": "...",
  "as_of": "2026-11-09T12:52:55+08:00",
  "event_date": null,
  "event_date_unknown": true,

  "claims": [
    {
      "claim_id": "c1",
      "claim_text": "...",
      "claim_kind": "reported_fact",
      "claim_type": "fact",
      "output_class": "ATTRIBUTED_TO_OFFICIAL",
      "level": "E1",

      "counts": {
        "raw_record_count": 3,
        "publisher_count": 3,
        "evidence_origin_count": 1,
        "independent_source_count": 0,
        "reliable_source_count": 1
      },

      "origins": [
        {
          "origin_id": "o1",
          "kind": "OFFICIAL_DOCUMENT",
          "publisher": "arsenal.com",
          "member_source_ids": ["src_a1b2", "src_c3d4", "src_e5f6"],
          "independence_verified": false,
          "independence_evidence": [],
          "merge_reason": "规则4：显式转述（BBC/Sky 均标注援引俱乐部公告）"
        }
      ],

      "source_quality": {
        "best": "OFFICIAL_PRIMARY",
        "qualifies_as_reliable": true,
        "note": "仅用于可靠来源资格筛选，不参与等级加分"
      },

      "claim_origin": {"kind": "user_input", "span": "...", "note": "待核验材料"},
      "evidence": [ ... ],

      "official_support_mode": "CONTENT_SUPPORT",
      "element_coverage": {"required_all": true, "missing": []},
      "corroboration_origin_independent_of_official": false,
      "official_restatement_only": true,

      "special_checks": [
        {"check": "season_timing", "status": "TIMING_UNRESOLVED", "cap_level": "E2", "detail": "..."}
      ],
      "conflicts": [
        {"kind": "COMPARISON_SCOPE_MISMATCH", "field": "fee",
         "values": ["£40m 固定", "£50m 含浮动"], "time_gap_days": 2}
      ],

      "level_reasons": [
        {"check": "raw_record_count", "value": 3},
        {"check": "publisher_count", "value": 3},
        {"check": "origin_cluster", "value": {"before": 3, "after": 1},
         "detail": "3 条记录合并为 1 个证据起点：均为俱乐部公告的转述"},
        {"check": "independent_source_count", "value": 0,
         "detail": "未找到正面独立证据（无自有采访/自有数据/独立文件）"},
        {"check": "corroboration_origin_independent_of_official", "value": false,
         "detail": "BBC 与 Sky 均标注援引俱乐部公告，不构成独立互证"}
      ],

      "gate_exception": "E1_OFFICIAL_DIRECT_ATTRIBUTED",
      "exception_detail": { ... },

      "confirmed": ["俱乐部发布了该签约公告"],
      "unconfirmed": ["注册是否完成", "转会费", "合同年限"],
      "open_questions": ["需要不依赖俱乐部公告的独立证据"]
    }
  ],

  "min_claim_level": "E1",
  "max_claim_level": "E1",
  "blocking_claims": [],
  "sensitive_topic": false,
  "gate": "ALLOW_WITH_REWRITE",
  "gate_reason": "E1 命中例外 E1_OFFICIAL_DIRECT_ATTRIBUTED：必须改写为「据俱乐部官方公告，……」",

  "exception_audit": [
    {"exception_id": "exc_20261109T1252_c1_7f3a", "claim_id": "c1",
     "gate_exception": "E1_OFFICIAL_DIRECT_ATTRIBUTED", "count_in_topic": 1}
  ],

  "analysis_convergence": {"applicable": false, "affects_evidence_level": false},
  "recommended_angles": [ ... ],
  "degraded": [],
  "acquisition_log": {"fetched": 8, "blocked": 1, "failed": 0, "llm_calls": 2}
}
```

---

## 十五、V2 → V2.1 差异清单

| # | 项 | V2 | V2.1 | 依据 |
|---|---|---|---|---|
| 1 | PA 通稿多转载 | **E2** | **E1** | 用户一-3；同一通稿不增加独立事实 |
| 2 | 计数维度 | 3 个 | **5 个**（+`publisher_count` +`evidence_origin_count`） | 用户一 |
| 3 | 证据起点概念 | 无 | 新增 `origin_cluster()` 六条规则 + `origin_id` | 用户一-1/2 |
| 4 | 独立性默认值 | 沿用 `independent_sources()` 的 `trusted=True` | **默认 `false`，举证责任倒置** | 用户一-4 |
| 5 | `source_quality` | 「不参与定级」（表述含糊） | 明确：**不作加分项** + **作资格筛选**（§3） | 用户一末段 |
| 6 | E4 互证 | 查域名 ≠ 官方域名 | 查**证据起点** + `evidence_basis` + 显式转述标记 | 用户二 |
| 7 | 转述官方公告 | 可算互证 | **不算互证**，并入官方 origin，降为 E1 | 用户二 |
| 8 | D-1 例外 | 三方案待选 | **确认方案 A** + 六条件 + `exception_id` 审计 | 用户三 |
| 9 | 例外字段 | 无 | 新增 `gate_exception = E1_OFFICIAL_DIRECT_ATTRIBUTED` | 用户三 |
| 10 | 例外禁止项 | 无 | `forbidden_extensions`（由 `element_coverage.missing` 生成） | 用户三-3 |
| 11 | 例外滥用护栏 | 无 | 单选题最多 2 次 + 触发率复盘 + 不改 `min_claim_level` | 本稿补充 |
| 12 | 冲突时间约束 | `time_bucket` 进 key，硬排除 | 移出 key，改 `time_gap_days` 软属性，**任何时间差都进比较** | 用户四-1 |
| 13 | 金额比较 | 未处理口径 | `AmountSemantics` 五层短路 + `COMPARISON_SCOPE_MISMATCH` | 用户四-2 |
| 14 | 字段比较粒度 | 未明确 | 明确**逐字段独立**，金额一致不阻断其他字段 | 用户四-4 |
| 15 | 测试 | T-1~T-8 | +来源组合 7 行 + 冲突 4 项 + 例外 4 项 | 用户四/五 |
| 16 | 开发分支 | 未提及 | 明确：未来必须基于最新 `origin/main` 新建分支 | 用户六 |

---

## 十六、复用清单与边界

### 16.1 可复用（直接调用）

| 函数 | 位置 | 用途 | **边界** |
|---|---|---|---|
| `classify_source()` | `evidence.py:164` | 来源分级 → `source_quality` | 不得据此升级等级（只作资格筛选） |
| `canonical_url()` | :184 | 去重 + origin 规则 1 | — |
| `source_id_for()` | :124 | 稳定 ID | — |
| `build_records()` | :744 | 条目规范化 | 产出只当 `query_anchor` |
| `event_subjects()` | :548 | 主体 → `conflict_candidate_key` | — |
| `primary_event_type()` | :533 | 事件类型 | claim 文本可能返回 `None` |
| `person_names()` | :657 | 人物 | 仅 `PERSON_CENTRIC_TYPES` |
| `_report_similarity()` | :1005 | origin 规则 2/5 的相似度 | 阈值 0.80 不改 |
| `_wire_service()` | :996 | origin 规则 2 的通稿识别 | — |
| `shared_key_facts()` | :885 | 事实对齐（辅助） | **不再是 E4 条件** |
| `same_event()` | :913 | 相关性 | **不得用于冲突检测** |
| `filter_related()` | :969 | 缩证据池 | 事件级，需 claim 级包装 |
| `independent_sources()` | :1026 | 参考实现 | **不直接采用**：其 `trusted` 默认 true，与 §1.4 冲突；V2.1 另实现 `origin_cluster()`，但复用其转载聚类与通讯社合并逻辑 |
| `detect_conflict()` | :1168 | 立场冲突 | 与 `conflict_candidate_key` 并联 |
| `_wrap_untrusted()` | `bot.py:2545` | 注入防御 | 复制，不 import |

### 16.2 关于 `independent_sources()` 的重要说明

V2 说「原样调用」。V2.1 必须修正：它的 `trusted` 默认 `True`（`evidence.py:1091-1092`：只要组里有非 UNKNOWN 域名就 `trusted = True`），这与「举证责任倒置」相反。

处理方式：**复用其转载聚类与通讯社合并逻辑，但不复用其 `trusted` 语义**。`origin_cluster()` 在它输出的分组基础上，额外做：

1. 把 `trusted` 重命名为 `has_known_publisher`（语义诚实）
2. 新增 `independence_verified`，默认 `false`，只由 §1.4 的正面证据置 `true`
3. 新增规则 3（同引语）与规则 4（显式转述）

这是 V2.1 与 V2 在复用策略上唯一的分歧点，必须显式记录。

### 16.3 不复用

`evaluate()` / `OFFICIAL_CONFIRMED` 五态 / `max_allowed_rating_key()` / `enforce_rating()` / `black_label_gate()` / `_call_model()` / 模型 grounding —— 理由同 V2。

### 16.4 三个实现约束（不变）

1. `build_records()` 丢弃 `published`（:793-813）→ 需自建 `{canonical → published_at}` 旁路索引。
2. `build_records()` 截断 title 200 / desc 400（:806-808）→ span 与 excerpt 存旁路结构。
3. `_handle_response()` 要求 JSON 对象（:464）→ 提示词返回 `{"claims": [...]}`。

---

## 十七、测试矩阵

### 17.1 来源组合（用户指定 7 行，必须全绿）

| # | 场景 | raw | publisher | origin | independent | reliable | **预期等级** | 预期闸门 |
|---|---|---|---|---|---|---|---|---|
| S1 | 一条 Sky 报道 | 1 | 1 | 1 | 0 | 1 | **E1** | BLOCK |
| S2 | BBC + Sky + Mirror 转同一篇 PA 通稿 | 3 | 3 | **1** | 0 | 1 | **E1** | BLOCK |
| S3 | 两个来源起点不同，独立性无法确认 | 2 | 2 | 2 | **0** | 2 | **E2** | ALLOW_WITH_REWRITE |
| S4 | BBC + The Athletic 各自独立采访 | 2 | 2 | 2 | **2** | 2 | **E3** | ALLOW |
| S5 | 官方原始文件 + BBC 独立调查（证据基础不同） | 2 | 2 | 2 | 2 | 2 | **E4** | ALLOW |
| S6 | 官方公告 + BBC 仅转述公告 | 2 | 2 | **1** | 0 | 1 | **不得 E4**（实际 E1） | 例外或 BLOCK |
| S7 | 单一俱乐部官方签约公告 | 1 | 1 | 1 | 0 | 1 | **E1** | **ALLOW_WITH_REWRITE**（例外） |

S2 与 S6 是本次修订的回归锚点。断言必须显式写：

```
S2: assert origin == 1 and level == "E1"
S6: assert level != "E4" and corroboration_origin_independent_of_official is False
```

### 17.2 冲突检测新增 4 项（用户指定）

| # | 场景 | 断言 |
|---|---|---|
| C1 | 同一笔转会，两来源发布相差 2 天，金额不同 | 进同一 `conflict_candidate_key` 组；`time_gap_days == 2`；`conflicts` 非空 |
| C2 | £40m 固定费用 vs £50m 含浮动总额 | `kind == "COMPARISON_SCOPE_MISMATCH"`；**不判** `NUMERIC_CONFLICT`；等级封顶 E2 |
| C3 | £40m vs €40m | `kind == "CURRENCY_MISMATCH"`；**不判**事实冲突；需 `requires_fx_rate` |
| C4 | 金额相同但合同年限不同 | `fee` 无冲突；`contract_years` 报 `NUMERIC` 冲突；**不得因金额一致跳过整组** |

C1 额外断言：把时间差改成 20 天、60 天，仍须进候选组（只增加 `TEMPORAL_DISTANCE` / `LONG_GAP_REVIEW` 标记）。

### 17.3 E4 收紧 5 项

| # | 场景 | origin | corroboration_independent | 预期 |
|---|---|---|---|---|
| E4-1 | 官方 PDF + BBC 独立调查 | 2 | true | **E4** |
| E4-2 | 官方 PDF + BBC 转述公告 | 1 | false | **E1** |
| E4-3 | 官方 PDF + BBC 转述 + Sky 转述 | 1 | false | **E1** |
| E4-4 | 官方 PDF 要素覆盖不全 + BBC 独立 | 2 | true | **E2** + `official_partial_support` |
| E4-5 | 官方 PDF + 无其他来源 | 1 | — | **E1** + 例外（若 `ordinary_fact_announcement`） |

E4-4 是「required_all」的回归锚点：人为删掉一个 `required` 要素，等级必须从 E4 掉到 E2。

### 17.4 闸门例外 4 项

| # | 场景 | 断言 |
|---|---|---|
| X1 | 普通签约公告 | `gate_exception == "E1_OFFICIAL_DIRECT_ATTRIBUTED"`；`level` 仍为 `E1`；`render_as == "ATTRIBUTED_TO_OFFICIAL"` |
| X2 | 处罚决定公告 | 例外**不触发**（`announcement_type == regulatory_decision`）；`gate == BLOCK` |
| X3 | 同一选题 3 条 claim 都想触发例外 | 第 3 条被拒，`exception_overuse`，整选题 `gate == BLOCK` |
| X4 | 例外触发后 `forbidden_extensions` | 非空，且内容来自 `element_coverage.missing`；断言「转会费」在禁止项中 |

X1 额外断言：`level` 字段**不得**因例外而变成 E2/E3/E4，必须仍为 `E1`。

### 17.5 沿用 V2 的 T-1 至 T-8

| # | 场景 | 预期 |
|---|---|---|
| T-1 | 用户粘贴虚假信息，无外部证据 | **E0**，`counts.raw == 0` |
| T-2 | 官方声明只证明表达立场 | `POSITION_ONLY`，`stance_only=true`，**≤E2** |
| T-3 | 事件日期缺失 | `event_date_unknown=true`，`TIMING_UNRESOLVED`，封顶 E2；断言 `event_date != as_of` |
| T-4 | 两条转会消息金额不同 | 见 C1/C2/C3 |
| T-5 | 两位分析师引用同一份财报 | 不计入任何计数器；`analysis_convergence.affects_evidence_level == false`；原始数字封顶 **E1** |
| T-6 | 只有一条 Tier 1 来源 | **E1**，断言 `level != "E2"` |
| T-7 | 两家独立可靠媒体，无官方记录 | **E3**，断言 `level != "E4"` |
| T-8 | 官方原始文件与独立来源互证 | **E4**（六条件全满足） |

### 17.6 沿用 V2 的 J-1 至 J-5

J-1 曼城 115 项 → `PUBLICATION_ONLY` + `required_all=false` + **E1/E2** + BLOCK
J-2 SCR 新规 → 主张分离 + `TIMING_UNRESOLVED` + BLOCK/改写
J-3 单一 Tier1 裁判争议 → **E1**，改写只能讨论报道本身
J-4 官方声明 vs 媒体细节 → 多主张分别定级 + `NUMBER_NO_BASIS`
J-5 回归 6 条（同站两篇 / PA 三转 / 聚合器 / 全 UNKNOWN / 无事件类型 / 编造 span）

### 17.7 全局不变量断言（新增）

```python
assert origin <= publisher <= raw
assert independent <= origin
assert reliable <= origin
assert analysis_convergence["affects_evidence_level"] is False
assert gate_exception_applies_to_other_claims is False
assert event_date is None or event_date != as_of
assert counts["raw_record_count"] == len([e for e in evidence if e["counted"]])
```

### 17.8 验收标准

| # | 标准 | 验证 |
|---|---|---|
| 1 | S1–S7 全绿 | 自动化 |
| 2 | C1–C4 全绿 | 自动化 |
| 3 | E4-1–E4-5 全绿 | 自动化 |
| 4 | X1–X4 全绿 | 自动化 |
| 5 | T-1–T-8、J-1–J-5 全绿 | 自动化 |
| 6 | `level_reasons` ≥4 项，每项含实测值 | 抽样 10 条 |
| 7 | 按 `level_reasons` 手工复算，等级 100% 一致 | 10 条，不允许一条不一致 |
| 8 | 五个计数器关系恒成立 | 全局断言 |
| 9 | 例外不改变 `level` 字段 | X1 |
| 10 | 模型 `model_suggested_level` 不影响输出 | 注入伪造值 |
| 11 | `git diff --stat` 对 `bot.py`/`evidence.py`/`ai_provider.py` 为空 | CI |

---

## 十八、尚未解决的风险

| # | 风险 | 影响 | 缓解 | 状态 |
|---|---|---|---|---|
| **R-1** | 规则 3（同引语识别）依赖连续 ≥8 词引号片段完全一致 | 翻译稿、改写引语会漏合并 → `origin` 虚高 → 等级虚高 | 补充规则 4（显式转述标记）兜底；引语阈值可调 | 部分缓解 |
| **R-2** | 仓库无 PDF 解析库（`requirements.txt` 仅 `requests` + `google-genai`） | 官方规则文件多为 PDF → `TIMING_UNRESOLVED`，SCR 类选题卡 E2 | 只支持 HTML + 纯文本；PDF 标 `fetch_status=partial` 提示人工粘贴 | **未解决** |
| **R-3** | 无 HTML 正文抽取库 | `supporting_span` 可能抽不到 | 优先 `manual_evidence`；正文 <300 字符标 `extract_failed` | **未解决** |
| **R-4** | `evidence_basis` 由模型标注 | 模型可能虚构 `OWN_INTERVIEW` → 独立性虚高 | 要求给出可复核的标记片段（引语 + 记者署名），抽不到则降为 `SECONDHAND` | 部分缓解 |
| **R-5** | `_key_numbers()` 单位碰撞 | 数值冲突误报 | 自建类型化抽取，不复用 | 设计已规避 |
| **R-6** | DeepSeek 无检索，召回依赖 Google News RSS | 中文源覆盖差，官方域名少见于 RSS | 官方域名直连抓取 + `manual_evidence` | 部分缓解 |
| **R-7** | `temperature` 硬编码 0.2（`ai_provider.py:385`） | 报告不能完全复现 | 输出带 `as_of` + 证据快照 | 接受 |
| **R-8** | `sport_scope.classify_sport()` 可能误判财务治理文本 | `sport_category` 异常 | 不用于判定，只记录 | 设计已规避 |
| **R-9** | 金额语义抽取依赖文本表述（`plus add-ons` / `含浮动`） | 中文表述多样，`scope` 可能判成 `UNKNOWN` | `UNKNOWN` 时不判冲突，标 `SCOPE_UNKNOWN` | 部分缓解 |
| **R-10** | 例外护栏「单选题最多 2 次」是经验值 | 可能误伤合法选题 | 纳入复盘指标，首月观察后调整 | 观察项 |
| **R-11** | `origin_cluster()` 与 `independent_sources()` 逻辑分叉 | 将来两边修复不同步 | 在 `independent_sources()` 旁加注释指向 V2.1；不修改其行为 | 接受 |

---

## 十九、文件修改计划（**本次不实际修改**）

### 19.1 新增文件

| 路径 | 职责 | 阶段 |
|---|---|---|
| `tools/topic_verifier/__init__.py` | 包入口 | T1 |
| `tools/topic_verifier/models.py` | dataclass：Claim / Evidence / Origin / AmountSemantics / Verdict / Report | T1 |
| `tools/topic_verifier/input.py` | 四种输入模式 + `manual_evidence` 校验 | T1 |
| `tools/topic_verifier/ai_adapter.py` | `TopicVerifierAIAdapter` | T1 |
| `tools/topic_verifier/claims.py` | 主张拆分 + 三道闸 + `elements[]` | T2 |
| `tools/topic_verifier/acquire.py` | 抓取 + `evidence_basis` / `excerpt` / `supporting_span` 抽取 | T2 |
| `tools/topic_verifier/origins.py` | **`origin_cluster()` 六规则 + `independence_verified` 判定** | T3 |
| `tools/topic_verifier/verify.py` | `official_support_mode` + `element_coverage` + E4 六条件 | T3 |
| `tools/topic_verifier/conflict.py` | `conflict_candidate_key` + `AmountSemantics` 比较 | T4 |
| `tools/topic_verifier/levels.py` | E0–E4 决策表 + 五计数器 + `output_class` | T4 |
| `tools/topic_verifier/gate.py` | 闸门 + `E1_OFFICIAL_DIRECT_ATTRIBUTED` 例外 + 护栏 | T5 |
| `tools/topic_verifier/report.py` | 报告渲染 | T5 |
| `tools/topic_verifier/cli.py` | 命令行入口 | T5 |
| `tests/test_tv_input.py` | T1 | T1 |
| `tests/test_tv_claims.py` | 三道闸 | T2 |
| `tests/test_tv_acquire.py` | 降级路径 | T2 |
| `tests/test_tv_origins.py` | **S1–S7 全表** | T3 |
| `tests/test_tv_verify.py` | E4-1–E4-5、T-2、T-7、T-8 | T3 |
| `tests/test_tv_conflict.py` | **C1–C4**、T-4 | T4 |
| `tests/test_tv_levels.py` | T-3、T-6、全局不变量 | T4 |
| `tests/test_tv_gate.py` | **X1–X4**、闸门五档 | T5 |
| `tests/test_tv_report.py` | 角度引用约束 | T5 |

### 19.2 修改的既有文件

**无。**

`bot.py` / `evidence.py` / `ai_provider.py` / `state.json` / `requirements.txt` / `.github/workflows/*` 全部零改动。

### 19.3 新增依赖

**无。** 只用 `requests` + 标准库 `re` / `html.parser` / `json` / `dataclasses` / `datetime`。

代价：PDF 与复杂 HTML 抽取受限（R-2 / R-3）。这是刻意取舍——不加依赖 = 不改生产环境。

---

## 二十、实施阶段与分支策略

| 阶段 | 内容 | 验收 |
|---|---|---|
| **T1** | 骨架、输入层、AI 适配层 | 四种输入跑通；`AIRouter({})` 不写 `state.json`（断言 mtime 不变）；`--quiet` 生效 |
| **T2** | 主张拆分 + 三道闸 + 抓取 | 编造 span 100% 丢弃；模糊限定词 100% 降级；抓取失败全走降级 |
| **T3** | **证据起点聚类** + 主张级核验 | S1–S7 全绿；E4-1–E4-5 全绿；五计数器不变量成立 |
| **T4** | 专项检查 + 冲突 + 定级 | C1–C4 全绿；T-3/T-6 通过；10 条样本手工复算 100% 一致 |
| **T5** | 报告 + 闸门 + 例外 + 角度 | X1–X4 全绿；闸门五档准确；角度引用不存在的 claim_id 100% 丢弃 |

### 分支策略（用户六明确要求）

**当前分支 `feat/v1.0-review-privacy` 落后 `origin/main` 146 个提交，不得在其上开发。**

未来获得开发授权后，第一步必须是：

```
git fetch origin
git checkout -b feat/topic-verifier-v21 origin/main
```

基于**最新 `origin/main`** 新建分支，不从当前过期分支续做。理由：当前分支缺少 main 上 146 个提交的修复，在其上开发会重现已修复的缺陷，且合并冲突面不可控。

---

## 二十一、本次工作边界确认

| 禁止项 | 状态 |
|---|---|
| 修改 `bot.py` | 未修改 |
| 修改 `evidence.py` | 未修改 |
| 修改 `ai_provider.py` | 未修改 |
| 修改生产目录 `D:\premier-league-bot` | 未访问 |
| `push` / `merge` / `deploy` | 未执行 |
| 修改 Secrets / Webhook / cron-job.org | 未接触 |
| 新增付费 API | 未新增 |
| 接入 Telegram 与生产链路 | 未接入 |

**本次唯一写入**：本设计文档 `docs/reports/DESIGN_V2_1_TOPIC_VERIFIER.md`（新增，未跟踪）。

---

**等待设计审核。审核通过前不开始任何开发，不创建开发分支。**
