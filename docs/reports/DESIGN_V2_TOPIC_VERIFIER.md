# `topic_verifier` 设计文档 V2

> ⚠️ **本稿已被 `DESIGN_V2_1_TOPIC_VERIFIER.md` 取代。**
> 保留仅作变更追溯。其中「BBC/Sky/Mirror 转同一篇 PA 通稿 = E2」的判定已作废（正确结论为 E1）。
> 另：本稿 §1.4 关于「E1 + 官方一手文件」的决策 D-1 已由 V2.1 确认为方案 A，并加了六条严格限定。

**状态**：已取代（superseded）。未修改任何代码。
**基准**：V1 设计（A–J 十项）+ 用户 V2 修订指令七条。
**目标**：输入足球选题标题 / 新闻链接 / 事件描述，提取事实主张、逐条核验证据、判定来源独立性，输出证据等级与可用来源清单。

---

## 0. 本版修订的核心结论

V2 与 V1 的差别不是措辞调整，是四个结构性改动：

| # | 改动 | 性质 |
|---|---|---|
| 1 | E0–E4 恢复原定定义，来源质量拆成**正交维度** | 定义纠错 |
| 2 | 输入原文与外部证据**彻底分离**（`claim_origin_span` / `supporting_evidence_span`） | 堵死「自己证明自己」 |
| 3 | 冲突检测改用 `conflict_candidate_key`，不再依赖 `same_event()` | 修复结构性漏检 |
| 4 | `ai_provider.py` **零改动**（V1 提议的 5 行不再需要） | 边界收缩 |

另有两处收紧：E4 需要覆盖主张的全部实质要素；`as_of` 不再兼任事件时间。

---

## 一、E0–E4 定义与来源质量的正交拆分

### 1.1 恢复原定定义

| 级别 | 定义（原文） | 程序判据 |
|---|---|---|
| **E0** | 没有可靠证据，或存在无法解决的硬冲突 | `raw_source_count == 0`，或 `HARD_CONFLICT`，或全部来源为 `UNKNOWN`，或主张无法定位 |
| **E1** | 单一来源，尚未独立确认，仅作为调查线索 | `raw_source_count == 1`（无论该来源多权威） |
| **E2** | 两个或以上来源，但来源独立性或关键细节仍不足，可以谨慎表达 | `raw_source_count >= 2`，但 `independent_source_count == 1`（转载链 / 同发布方自证），或 `detail_gaps` 非空，或存在 `POTENTIAL_CONFLICT` |
| **E3** | 多个独立可靠来源支持核心事实 | `reliable_independent_count >= 2` 且 `detail_gaps` 为空 且无未决冲突 |
| **E4** | 官方原始文件、原始记录与独立来源相互印证 | `official_support_mode == CONTENT_SUPPORT` 且 `detail_gaps` 为空 且 `reliable_independent_count >= 1`（互证来源不得是官方自己） 且 `support_type == direct` |

### 1.2 三个计数器，不能混用

V1 的致命错误是把「来源质量」塞进了「证据等级」。V2 拆开：

```
raw_source_count            去重（同 canonical / 同文相似度 ≥0.80）后的来源条数
independent_source_count    independent_sources() 中 trusted=True 的组数
reliable_independent_count  上述组中 source_class ∈ {OFFICIAL, TIER1, WIRE} 的组数
```

四者的关系举例（这张表是定级的全部逻辑，务必核对）：

| 场景 | raw | independent | reliable | 级别 | 判定理由 |
|---|---|---|---|---|---|
| 1 条 Sky Sports 报道 | 1 | 1 | 1 | **E1** | 单一来源，未独立确认 |
| 1 条 premierleague.com 官方公告 | 1 | 1 | 1 | **E1** | 同上（见 §1.4 的闸门例外） |
| BBC + Sky + Mirror 转同一篇 PA 通稿 | 3 | 1 | 1 | **E2** | 有多个来源，独立性不足 |
| Sky 的 news 稿 + live-blog 讲同一事 | 2 | 1 | 1 | **E2** | 同发布方自证 |
| BBC + The Athletic 各自采访 | 2 | 2 | 2 | **E3** | 多个独立可靠来源 |
| 两个足球八卦站（LOW_TRUST） | 2 | 2 | 0 | **E2** | 有来源，可靠性不足 |
| 官方原始文件 + BBC 独立报道 | 2 | 2 | 2 | **E4** | 官方与独立来源互证 |
| 官方新闻稿 + 3 家转载 | 4 | 1 | 1 | **E2** | 独立性不足，不能 E4 |

### 1.3 `source_quality` 独立字段

与 `evidence_level` 并列，不参与定级，只供人读与下游筛选：

```json
"source_quality": {
  "best": "OFFICIAL_PRIMARY | LEAGUE_CLUB_REGULATOR_STATEMENT | TIER1 | WIRE | LOW_TRUST | UNKNOWN",
  "best_publisher": "premierleague.com",
  "official_primary_present": true,
  "note": "官方文件为 PDF，正文未能解析，仅取到标题与发布日期"
}
```

**硬规则：`source_quality` 不得参与 `evidence_level` 计算。** 单一 Tier 1 来源不因「Tier 1」而升级。

### 1.4 一个必须由你决定的例外（决策 D-1）

按上述定义，**俱乐部官方公告「已签下某球员」= E1**（单一来源）。而闸门规定 E1 默认 BLOCK。这会让最常见、最可核实的足球事实无法进入生产。

三个选项：

- **A（本稿默认）**：定义不动，在闸门层加窄例外——`E1 + source_quality=OFFICIAL_PRIMARY + claim_kind=reported_fact + official_support_mode=CONTENT_SUPPORT` → `ALLOW_WITH_REWRITE`（必须写「据俱乐部官方公告」），**等级仍显示 E1**。
- **B**：把「官方一手文件直接陈述」定义为 E4 的充分条件，不需要独立来源互证。但这与你给的 E4 定义冲突。
- **C**：E1 一律 BLOCK，官方公告类选题只能人工放行。

我选 A，因为它在不篡改等级定义的前提下保住了可用性，且例外条件是程序可判的、可审计的。**这一条需要你确认。**

---

## 二、发布闸门

| 级别 | 闸门 | 下游约束 |
|---|---|---|
| E0 | **BLOCK** | 不得进入内容生产 |
| E1 | **BLOCK**（默认） | 不得作为已确认事实进入生产；仅可作为调查线索 |
| E2 | **ALLOW_WITH_REWRITE** | 必须明确标注来源、限制结论范围、删除未经证实的细节 |
| E3 | **ALLOW** | 可正常生产 |
| E4 | **ALLOW** | 可进行深度调查 |

### 2.1 敏感主题专项闸门

严重指控、处罚、违法、重大财务违规四类，闸门加严一档：

| 级别 | 普通选题 | 敏感选题 |
|---|---|---|
| E4 | ALLOW | ALLOW |
| E3 | ALLOW | **ALLOW_WITH_REWRITE**（必须含官方文件，否则降为 BLOCK） |
| E2 及以下 | 见上表 | **BLOCK** |

敏感判定：`sensitive_topic = true` 由 `claim_kind` + 关键词表共同判定（指控 / 起诉 / 禁赛 / 扣分 / 违规 / 破产 / 托管 / 违法）。**只做加严，不做放宽**。

### 2.2 闸门只看 `min_claim_level`

选题级不取平均。输出 `min_claim_level` / `max_claim_level` / `blocking_claims[]` 三个值，闸门只由 `min_claim_level` 决定。理由：一篇稿子里只要有一处是猜的，整篇的严谨性就破产了。

---

## 三、输入模型与「原文不是证据」

### 3.1 输入结构

```json
{
  "topic_title": "英超 SCR 新规是否已对 2026 夏窗生效",
  "source_url": "https://www.premierleague.com/news/...",
  "topic_description": "可选",
  "investigation_questions": ["生效赛季是哪一年", "是否适用于已签合同"],
  "manual_evidence": [
    {
      "text": "用户粘贴的正文段落",
      "url": "https://...",
      "publisher": "Premier League",
      "published_at": "2026-05-14",
      "declared_kind": "official"
    }
  ],
  "event_date": "2026-06-01",
  "event_date_unknown": false,
  "as_of": "2026-11-09T12:42:16+08:00"
}
```

`manual_evidence.declared_kind` 是用户声明，**必须过一遍 `classify_source()`**；域名与声明不符时以域名为准，并记 `user_label_conflict`。理由：用户可能贴错链接，程序不能因为「用户说是官方」就授予官方地位。

### 3.2 两个 span 的严格分离（V2 核心修复）

V1 只有一个 `evidence_span`，导致「用户自己写的话」被当成「证据支持的原文」。V2 拆成两个字段，且二者不可互相替代：

```json
{
  "claim_id": "c1",
  "claim_text": "英超 SCR 规则自 2026/27 赛季起生效",
  "claim_kind": "rule_interpretation",

  "claim_origin": {
    "kind": "user_input | news_title | pasted_text | url_body",
    "source_id": "user_input",
    "span": "SCR 新规已经生效了，今夏签约都受约束",
    "offset": [0, 24],
    "note": "主张来自用户输入，属待核验材料"
  },

  "evidence": [
    {
      "source_id": "src_a1b2c3",
      "url": "https://www.premierleague.com/news/...",
      "publisher": "Premier League",
      "published_at": "2026-05-14",
      "fetched_at": "2026-11-09T12:43:02+08:00",
      "fetch_status": "ok | blocked | timeout | not_fetched",
      "content_type": "html | pdf | text",
      "excerpt": "The Squad Cost Ratio will apply from season 2026/27...",
      "supporting_span": "will apply from season 2026/27",
      "support_type": "direct | partial | related | contradicts",
      "supports_elements": ["e1", "e2"]
    }
  ]
}
```

**四条硬规则：**

1. `claim_origin` **永远不计入证据**。它只回答「这条主张从哪来」，不回答「是否成立」。
2. 只有 `fetch_status == "ok"` 且 `support_type ∈ {direct, partial}` 的 `evidence[]` 条目计入 `raw_source_count`。
3. `fetch_status != "ok"` 的来源仍然保留在输出里（让人知道「找到过但没读到」），但标 `counted: false`。
4. `supporting_span` 必须是该来源 `excerpt` 的子串。不是 → 该条证据作废，记 `span_not_in_excerpt`。这条防的是模型编造「某来源说…」。

### 3.3 claim_record 只是查询锚点，不是证据

V1 里把 `claim_text` 喂给 `build_records()` 当 title 用，这个技巧保留，但**语义必须写死**：产出的 `claim_record` 只用于 `same_event()` / `_report_similarity()` 做**相关性匹配**，绝不进入 `evidence[]`，绝不参与计数。

代码里用一个不可能混淆的字段名：`query_anchor`，不叫 `record`。

---

## 四、主张拆分

### 4.1 claim 结构

```json
{
  "claim_id": "c1",
  "claim_text": "...",
  "claim_kind": "reported_fact | quantitative | rule_interpretation | inference | evaluation",
  "claim_type": "fact | inference",
  "elements": [
    {"element_id": "e1", "type": "actor",    "value": "Manchester City", "required": true},
    {"element_id": "e2", "type": "action",   "value": "charged",         "required": true},
    {"element_id": "e3", "type": "count",    "value": "115",             "required": true},
    {"element_id": "e4", "type": "outcome",  "value": "relegation",      "required": true}
  ],
  "numbers": ["115"],
  "time_ref": {"effective_from": null, "season_scope": "2026/27"},
  "centrality": 0.9
}
```

`elements` 是 V2 新增，直接服务于 E4 收紧（§六）：官方证据必须覆盖全部 `required` 要素才算 E4。

### 4.2 三道反幻觉硬闸

| 闸 | 规则 | 失败处理 |
|---|---|---|
| 闸 1 `origin_span` 校验 | `claim_origin.span` 归一化空白后必须是输入原文的子串 | 丢弃该 claim，记 `origin_span_not_found` |
| 闸 2 数字溯源 | `numbers` 每项必须出现在 `claim_origin.span` 中 | 从 `numbers` 删除并记 `number_unbacked` |
| 闸 3 类型降级 | 模型标 `fact` 但 span 含 `could/may/likely/reported/expected/set to/understood/believed/sources say` | 强制降为 `inference`，记 `hedge_detected` |

**模型不能把自己的推断升级成事实。** 闸 3 是这条原则的唯一执行点。

### 4.3 数量与排序

上限 12 条，超出按 `centrality` 截断并记 `claims_truncated`。`investigation_questions` 命中的 claim 优先排序。只有标题无正文 → 1 条 claim + `LOW_CONTEXT` 标记。

---

## 五、时间模型（V2 重写）

### 5.1 六个字段，各司其职

| 字段 | 归属 | 含义 | 缺失处理 |
|---|---|---|---|
| `event_date` | claim | 事件实际发生日 | `event_date_unknown = true` |
| `published_at` | evidence | 该来源发布时间 | 标 `published_unknown`，不参与时序判断 |
| `effective_from` | claim（规则类） | 规则生效日 | `TIMING_UNRESOLVED` |
| `effective_until` | claim（规则类） | 规则失效日（如有） | 可为空 |
| `season_scope` | claim（规则类） | 适用赛季，如 `2026/27` | `TIMING_UNRESOLVED` |
| `as_of` | 全局 | **仅代表核验时刻** | 必填 |

### 5.2 `as_of` 不得代替 `event_date`

V1 允许 `as_of` 在缺 `event_date` 时顶上，这是错的——`as_of` 是「我今天查的」，`event_date` 是「事情哪天发生的」，两者语义无关。

V2 规则：
- `event_date` 缺失 → `event_date_unknown = true`，时序检查输出 `TIMING_UNRESOLVED`，等级封顶 E2。
- **不得**用 `as_of` 填充 `event_date`，不得在报告里显示为已知。
- `as_of` 的唯一用途：标注证据快照时间、计算「规则在 `as_of` 时是否已生效」。

### 5.3 规则适用检查不能靠正则

V1 的「正则抽年份比对」不够。V2 要求 `rule_scope_check` 必须拿到五类证据，缺一即 `TIMING_UNRESOLVED`：

1. **官方规则原文**（`source_quality = OFFICIAL_PRIMARY`，`content_type ∈ {html, pdf}`）
2. **生效时间** `effective_from` / `effective_until`
3. **适用对象** `applies_to`（俱乐部 / 球员 / 交易 / 合同）
4. **适用赛季** `season_scope`
5. **过渡条款** `transitional_provisions`（是否对已签合同生效）

正则只能做**抽取辅助**，判定依据必须是抽到的原文片段（`supporting_span`），且该片段必须能在 `excerpt` 里复核。抽不到 → `TIMING_UNRESOLVED`，不许猜。

**已知技术障碍**：仓库无 PDF 解析库（`requirements.txt` 只有 `requests` 和 `google-genai`）。官方规则文件多为 PDF → 大概率落进 `TIMING_UNRESOLVED`。见 §十一 风险 R-3。

---

## 六、E4 收紧与官方证据的三种语义

### 6.1 三种官方支持模式，必须区分

V1 只判 `shared_key_facts` 非空，等于「标题里有同一个词就算官方确认」。V2 引入 `official_support_mode`：

| 模式 | 含义 | 可支撑等级 | 判据 |
|---|---|---|---|
| `PUBLICATION_ONLY` | 官方只证明「某公告/决定确实发布了」 | 封顶 **E2** | 官方文本含发布动词（announce / publish / confirm receipt / refer），但未陈述主张的事实内容 |
| `POSITION_ONLY` | 当事方仅表达自己的立场 | 封顶 **E2** + `stance_only=true` | 官方文本是第一人称立场表述（we believe / we consider / our position） |
| `CONTENT_SUPPORT` | 原始记录真正支持主张的事实内容 | 可到 **E4** | 官方文本覆盖全部 `required` 要素，且为陈述句 |

**这是 V2 最重要的语义区分。** 俱乐部说「我们认为这次判罚不公」——官方确认了「俱乐部这么认为」，不等于「判罚确实不公」。V1 会把前者当官方确认，这是硬伤。

### 6.2 E4 的五个必要条件（全部满足）

```
1. source_quality.best == OFFICIAL_PRIMARY          （原始文件，不是新闻稿）
2. official_support_mode == CONTENT_SUPPORT
3. element_coverage.required_all == true            （全部 required 要素被覆盖）
4. reliable_independent_count >= 1                  （互证来源，且不等于官方自己）
5. support_type == direct                           （不是 partial）
```

`element_coverage` 的计算：对每个 `element.value`，在官方文本的 `excerpt` 里做归一化匹配（小写、去标点、数字保留），命中即覆盖。**不做语义推断**——「charged」和「accused」不互相覆盖，宁可判未覆盖。

覆盖不全 → 记 `official_partial_support`，等级降为 E2，`open_questions` 里列出未覆盖的要素。

---

## 七、冲突检测：`conflict_candidate_key`

### 7.1 为什么不能复用 `same_event()`

`evidence.py:945-947`：

```python
qa, qb = _key_numbers(anchor.get("title")), _key_numbers(other.get("title"))
if qa and qb and not (qa & qb):
    return False, f"关键数字不一致（...）"
```

`same_event()` 把「数字不一致」判为「不是同一事件」。后果：同一笔转会，一篇写 4000 万、一篇写 5000 万，被 `filter_related()` 滤掉一条，冲突永远检测不到——而这恰恰是最需要检测的冲突类型。

`same_event()` 的设计目标是**判断两条报道是否在讲同一件事**（用于计数独立来源），不是**判断两条报道是否矛盾**。两个目标互斥：前者要求「数字不同即不同事件」，后者要求「数字不同正是冲突」。

### 7.2 `conflict_candidate_key` 定义

```
conflict_candidate_key = (
    frozenset(subjects),        # event_subjects()
    event_type,                 # primary_event_type()
    frozenset(persons),         # person_names()，仅 PERSON_CENTRIC_TYPES 使用
    time_bucket                 # event_date 按天；未知则按 published_at 按周；再未知则 None
)
```

**关键：不含数字。** 数字是被比较的对象，不是身份标识。

### 7.3 争议字段比较

同 key 组内，比较 `disputed_fields`：

| 字段 | 抽取方式 | 冲突类型 |
|---|---|---|
| `fee` | 带货币/单位的数字（`£40m` / `€50m` / `4000万镑`） | `NUMERIC` |
| `contract_years` | 数字 + `year(s)` / `年` | `NUMERIC` |
| `sanction` | 扣分 / 罚款金额 / 禁赛场次 | `NUMERIC` |
| `event_date` | 日期表达式 | `DATE` |
| `outcome_verb` | signed / agreed / bid / rejected / medical | `VERB` |
| `attribution` | 谁说的（俱乐部 / 经纪人 / 记者） | `ATTRIBUTION` |

**不能直接用 `_key_numbers()`**（:727）：它返回 `f"{数字}{单位首字符}"` 的裸集合，`£40m` 与 `€40m` 会碰撞，`40 million` 与 `40m` 不匹配，赛季年份 `2026` 会被误当金额。必须做**类型化抽取**：先按单位归到 `fee/percentage/year/count`，再比较同类。

### 7.4 冲突分级

| 情形 | 判定 | 等级影响 |
|---|---|---|
| 同 key + 同字段 + 值不同 | `POTENTIAL_CONFLICT` | 封顶 E2 |
| 同 key + 相反立场动词（signed vs denied） | `detect_conflict()` 的 `program` 路径 | E0 |
| 同 key + 同字段 + 值不同 + 双方均为可靠独立来源 | `HARD_NUMERIC_CONFLICT` | E0 |
| 同一来源对同一事实自相矛盾 | `detect_conflict()` 的 `claims` 路径 | E0 |

`detect_conflict()` 仍然调用（它管立场冲突），`conflict_candidate_key` 补上它管不了的数值/日期冲突。两者是**并联**，不是替代。

### 7.5 职责边界（写进代码注释）

```
same_event()              → 只用于「证据是否相关」，不用于冲突检测
filter_related()          → 只用于缩小证据池，不用于判定矛盾
conflict_candidate_key()  → 只用于冲突候选分组，不用于计数
independent_sources()     → 只用于计数，不用于判定相关性
```

四个函数各管一件事，任何跨用都会重现 V1 的漏检。

---

## 八、推断与评价的下游契约

### 8.1 五分类输出

每条 claim 必须带 `output_class`：

| output_class | 含义 | 判定条件 | 生产系统可写为 |
|---|---|---|---|
| `CONFIRMED_FACT` | 已确认事实 | `level ∈ {E3,E4}` 且 `support_type == direct` | 直接陈述 |
| `ATTRIBUTED_REPORT` | 带来源归属的报道 | `level ∈ {E1,E2}` 且有可用证据 | 必须带「据 X 报道」 |
| `REASONABLE_INFERENCE` | 合理推断 | `claim_kind == inference` | 必须带「这意味着 / 可能」 |
| `SUBJECTIVE_EVALUATION` | 主观评价 | `claim_kind == evaluation` | 必须带评价标记 |
| `UNCONFIRMED` | 未确认信息 | `level == E0` | 不得写成事实 |

### 8.2 下游硬约束

内容生产系统**不得**把后三类（`REASONABLE_INFERENCE` / `SUBJECTIVE_EVALUATION` / `UNCONFIRMED`）自动改写成确定事实。落地方式：输出里每条 claim 带 `render_as` 字段，生产系统只允许按该字段渲染，不允许自行提升。

### 8.3 `recommended_angles` 的引用约束

每个推荐角度必须：

```json
{
  "angle": "从 SCR 过渡条款看为什么老合同不受约束",
  "backed_by": ["c1", "c4"],
  "uses_output_classes": ["CONFIRMED_FACT", "REASONABLE_INFERENCE"],
  "requires_before_publish": ["确认过渡条款原文"]
}
```

- `backed_by` 引用的 claim_id 必须存在，不存在 → 丢弃该角度（不修正、不猜测）。
- 角度里若 `uses_output_classes` 含 `REASONABLE_INFERENCE`，则该角度的措辞必须显式标注推断性质。

---

## 九、第三方分析与 `analysis_convergence`

### 9.1 不参与事实升级

V1 曾考虑「两个独立分析师 + 同一原始文件 → 可到 E3」，V2 **删除该例外**。

理由：两位分析师用同一份财报算出同一个数字，不是两次独立核验，是同一份原始数据的两次运算。把它算作「多源印证」，等于用「同一个人的两次计算」冒充「两个独立来源」。

规则：
- `THIRD_PARTY_ANALYSIS` **不计入** `raw_source_count`，**不计入** `independent_source_count`。
- 引用第三方分析的 claim，等级**封顶 E1**（单一来源，线索性质），除非拿到原始文件。
- 拿到原始文件 → 走正常 E4 路径，第三方分析降级为 `corroborating_analysis`。

### 9.2 `analysis_convergence` 字段

单独记录分析意见的一致程度，**不参与定级**：

```json
"analysis_convergence": {
  "applicable": true,
  "analysts": [
    {
      "name": "分析者 A",
      "url": "https://...",
      "published_at": "2026-06-02",
      "conclusion": "SCR 下俱乐部合规空间约 X",
      "method": "按 PSR 三年滚动口径重算",
      "data_source": "2024/25 俱乐部财报第 42 页"
    },
    {
      "name": "分析者 B",
      "url": "https://...",
      "published_at": "2026-06-05",
      "conclusion": "与 A 接近",
      "method": "按 EBITDA 调整后重算",
      "data_source": "同一份 2024/25 财报"
    }
  ],
  "shared_dependency": "两者均引用同一份 2024/25 俱乐部财报",
  "agreement": "convergent | divergent | insufficient",
  "affects_evidence_level": false,
  "note": "仅表示分析意见一致程度，不构成原始数据证据"
}
```

`affects_evidence_level` 是**恒为 `false` 的字面常量**，不是计算出来的。这样下游任何代码都不可能误读成「一致性可以升级证据」。

---

## 十、AI 适配层：`TopicVerifierAIAdapter`（零改动复用）

### 10.1 结论：`ai_provider.py` 不需要修改

V1 提议在 `BaseProvider` 加两个转发方法、在 `AIConfig.max_output_tokens` 加两个 key（共 5 行）。复核后**不必要**。

证据链（逐行可查）：

| 位置 | 代码 | 作用 |
|---|---|---|
| `ai_provider.py:799` | `def generate_content(self, prompt, **kw): return self._call("generate_content", prompt, **kw)` | 公开入口，`**kw` 透传 |
| `ai_provider.py:843` | `res = getattr(provider, task)(prompt, **kw)` | `task` 与 `max_tokens` 一并透传给 provider |
| `ai_provider.py:373` | `def generate_content(self, prompt, task="generate_content", **kw)` | 接收任意 task 名 |
| `ai_provider.py:378` | `max_tokens = kw.get("max_tokens") or self.config.max_output_tokens.get(task, 1200)` | **未知 task 有 1200 兜底**；显式传 `max_tokens` 可覆盖 |
| `ai_provider.py:700` | `self.state = state if isinstance(state, dict) else {}` | 传 `{}` 即隔离，不写 `state.json` |
| `ai_provider.py:464` | `if not isinstance(data, dict): return PARSE_ERROR` | **模型必须返回 JSON 对象**，数组要包一层 |
| `ai_provider.py:382` | system prompt 硬编码「只返回 JSON」 | 正好符合需求 |
| `ai_provider.py:385` | `"temperature": 0.2` | 硬编码，不可调（见风险 R-6） |

所以：

```python
# 设计示意，非实现
class TopicVerifierAIAdapter:
    def __init__(self, config=None, http=None):
        self.router = AIRouter({}, config=config or AIConfig(), http=http)

    def call_json(self, prompt, task, max_tokens):
        res = self.router.generate_content(prompt, task=task, max_tokens=max_tokens)
        if not res.ok:
            return None, {"error": res.status, "message": res.error_message}
        return res.data, None          # 已由 _handle_response 解析为 dict
```

两个 task 名：`verify_claims`（拆主张）、`suggest_angles`（写角度）。两者都走同一条路径，不改任何既有方法。

### 10.2 适配层职责

| 职责 | 说明 |
|---|---|
| 隔离 state | 传 `{}`，stats 只存在于本次进程 |
| 强制 dict | 提示词要求返回 `{"claims": [...]}`，数组包一层 |
| 显式 max_tokens | `verify_claims` 1800，`suggest_angles` 900（不依赖 1200 兜底） |
| 校验 | 只接受 `dict`，字段类型不符则整条丢弃 |
| 降级 | 任一调用失败 → 返回 `None`，由上层走降级路径 |
| 静默 | `_record()` 会 print 到 stdout（:734），CLI 需支持 `--quiet` 抑制 |

### 10.3 提示词安全

用户输入、抓取正文全部属于不可信材料。复用 `bot.py:2532-2549` 的围栏常量与 `_wrap_untrusted()` 逻辑（**复制，不 import `bot.py`**）：

```python
UNTRUSTED_BEGIN = "<<<UNTRUSTED_RSS_DATA_BEGIN>>>"
UNTRUSTED_END   = "<<<UNTRUSTED_RSS_DATA_END>>>"
```

理由：`bot.py` 是生产主程序，import 会带入副作用；复制 3 个常量 + 5 行函数的风险远低于跨模块依赖。

---

## 十一、架构与数据流

```
T0 输入层（人工入口，不读 state.json / news_pool / processed_urls）
   topic_title / source_url? / topic_description? / investigation_questions?
   manual_evidence[] / event_date? / as_of
        │
        ▼
T1 主张拆分  ★模型调用 1（verify_claims）
   输出 claims[] + elements[]
   闸1 origin_span 子串校验 → 闸2 数字溯源 → 闸3 类型降级
        │
        ▼
T2 证据获取  纯程序
   ① source_url 抓取（含登录墙/PDF 检测）
   ② Google News RSS 逐 claim 检索（复制的 8 行）
   ③ manual_evidence 注入
   ④ build_records() → query_anchor（仅用于匹配，不是证据）
        │
        ▼
T3 主张级核验  纯程序
   filter_related() 缩池 → 逐条抽 supporting_span + support_type
   → independent_sources() 计数 → EVIDENCE_ROLE 六分类
   → official_support_mode 判定（PUBLICATION_ONLY / POSITION_ONLY / CONTENT_SUPPORT）
   → element_coverage()
        │
        ▼
T4 专项检查  纯程序
   ① 规则生效时间与适用赛季  ② 事件时间  ③ 事实vs推断
   ④ 当事方立场             ⑤ 关键数字 ⑥ 缺失与矛盾
   + conflict_candidate_key 分组 → 争议字段比较
        │
        ▼
T5 定级  纯程序，决策表首命中
   E0–E4 + source_quality + reasons[] + output_class
   模型的 model_suggested_level 只记录，不采用
        │
        ▼
T6 报告与闸门  程序渲染
   ★模型调用 2（suggest_angles）：只写角度文字，必须引用已存在 claim_id
   gate: BLOCK / ALLOW_WITH_REWRITE / ALLOW
```

---

## 十二、数据结构（输出）

```json
{
  "schema_version": "topic_verifier/2",
  "topic_title": "...",
  "as_of": "2026-11-09T12:42:16+08:00",
  "input_mode": "url | title | manual | batch",
  "event_date": null,
  "event_date_unknown": true,

  "claims": [
    {
      "claim_id": "c1",
      "claim_text": "...",
      "claim_kind": "rule_interpretation",
      "claim_type": "fact",
      "output_class": "ATTRIBUTED_REPORT",
      "level": "E2",
      "source_quality": {"best": "OFFICIAL_PRIMARY", "official_primary_present": true},
      "claim_origin": {"kind": "user_input", "span": "...", "note": "待核验材料"},
      "evidence": [
        {
          "source_id": "src_a1b2",
          "url": "https://...",
          "publisher": "Premier League",
          "published_at": "2026-05-14",
          "fetched_at": "2026-11-09T12:43:02+08:00",
          "fetch_status": "ok",
          "content_type": "html",
          "excerpt": "...",
          "supporting_span": "...",
          "support_type": "partial",
          "counted": true
        }
      ],
      "counts": {"raw": 1, "independent": 1, "reliable_independent": 1},
      "reprint_merged": {"before": 3, "after": 1},
      "official_support_mode": "PUBLICATION_ONLY",
      "element_coverage": {"required_all": false, "missing": ["e3"]},
      "special_checks": [
        {"check": "season_timing", "status": "TIMING_UNRESOLVED", "cap_level": "E2", "detail": "..."}
      ],
      "conflicts": [
        {"kind": "NUMERIC", "field": "fee", "values": ["4000万镑", "5000万镑"], "sources": ["a.com", "b.com"]}
      ],
      "level_reasons": [
        {"check": "raw_source_count", "value": 1, "detail": "..."},
        {"check": "reprint_merge", "value": {"before": 3, "after": 1}, "detail": "..."},
        {"check": "official_support_mode", "value": "PUBLICATION_ONLY", "detail": "官方只证明公告已发布，未陈述生效赛季"},
        {"check": "element_coverage", "value": false, "detail": "未覆盖要素 e3：2026/27"}
      ],
      "confirmed": [],
      "unconfirmed": ["规则是否已对 2026 夏窗生效"],
      "open_questions": ["需要 SCR 规则原文的过渡条款章节"]
    }
  ],

  "min_claim_level": "E2",
  "max_claim_level": "E2",
  "blocking_claims": ["c1"],
  "sensitive_topic": false,
  "gate": "ALLOW_WITH_REWRITE",
  "gate_reason": "E2：必须标注来源、限制结论范围、删除未经证实的生效细节",

  "analysis_convergence": {"applicable": false, "affects_evidence_level": false},
  "recommended_angles": [
    {"angle": "...", "backed_by": ["c1"], "uses_output_classes": ["ATTRIBUTED_REPORT"], "requires_before_publish": ["..."]}
  ],
  "degraded": [],
  "acquisition_log": {"fetched": 8, "blocked": 1, "failed": 0, "llm_calls": 2}
}
```

---

## 十三、V1 → V2 差异清单

| # | 项 | V1 | V2 | 理由 |
|---|---|---|---|---|
| 1 | E0–E4 定义 | 自创：E4=官方确认，E2=单一可信来源 | 恢复原定五级；单一 Tier1 = **E1** | 不得把单一 Tier1 定义成 E2 |
| 2 | 来源质量 | 混入等级（E2 同时表达数量与质量） | 拆成 `evidence_level` + `source_quality` 正交字段 | 两个维度必须分离 |
| 3 | 闸门 | E2 → ALLOW_WITH_REWRITE，E3/E4 → ALLOW（但级别定义错位） | E0/E1 → BLOCK，E2 → 改写，E3/E4 → ALLOW；敏感主题加严一档 | 定义纠正后闸门同步 |
| 4 | 原文与证据 | 单一 `evidence_span` | `claim_origin_span` + `supporting_evidence_span` 分离 | 输入原文不是证据 |
| 5 | E4 条件 | `shared_key_facts` 非空即可 | 五条件：官方原始文件 + CONTENT_SUPPORT + 要素全覆盖 + 独立互证 + direct | 仅凭关键事实非空太松 |
| 6 | 官方语义 | 未区分 | `PUBLICATION_ONLY` / `POSITION_ONLY` / `CONTENT_SUPPORT` 三态 | 声明内容 ≠ 客观事实 |
| 7 | 时间模型 | `as_of` 兼任事件时间 | 六字段独立 + `event_date_unknown` | as_of 只代表核验时间 |
| 8 | 规则检查 | 正则抽年份比对 | 五类证据齐备才判定，否则 `TIMING_UNRESOLVED` | 正则不够 |
| 9 | 冲突检测 | 依赖 `same_event()` | `conflict_candidate_key`（不含数字）+ 争议字段比较 | 数字不同被判成不同事件 |
| 10 | 第三方分析 | 模糊（可到 E2） | 不参与计数、封顶 E1；`analysis_convergence` 独立记录 | 不得升级原始数字 |
| 11 | `ai_provider.py` | 提议加 5 行 | **零改动**，适配层复用公开接口 | 实测 `get(task,1200)` 兜底 + `**kw` 透传 |
| 12 | 下游契约 | `NOT_VERIFIABLE` 一个标记 | 五分类 `output_class` + `render_as` | 推断/评价不得自动成为事实 |
| 13 | 角度约束 | 引用 claim_id | 引用 claim_id + 声明 `uses_output_classes` | 角度不得超出证据 |
| 14 | J-3 预期 | E2（单一 Tier1） | **E1**，改写只能讨论报道本身 | 定义纠正 |
| 15 | 模型级别 | 记录不一致 | 同（保留 `model_disagreement`） | 无变化 |

---

## 十四、复用清单与新的边界

### 14.1 可复用（直接调用，不改动）

| 函数 | 位置 | 用途 | **新边界（不得这样用）** |
|---|---|---|---|
| `classify_source()` | `evidence.py:164` | 来源分级第一层 | 不得据此判定证据等级 |
| `canonical_url()` | :184 | 去重 | — |
| `title_fingerprint()` | :206 | 标题归一 | — |
| `source_id_for()` | :124 | 稳定 ID | — |
| `build_records()` | :744 | 原始条目规范化 | **产出只能当查询锚点**，不得进 `evidence[]` |
| `event_subjects()` | :548 | 主体抽取 | 用于 `conflict_candidate_key` 与要素 |
| `primary_event_type()` | :533 | 事件类型 | claim 文本可能返回 `None`，需容错 |
| `person_names()` | :657 | 人物抽取 | 仅 `PERSON_CENTRIC_TYPES` 使用 |
| `_key_numbers()` | :727 | 数字粗抽 | **不得用于金额比较**（单位会碰撞），须类型化重抽 |
| `shared_key_facts()` | :885 | 事实对齐 | **不再作为 E4 唯一条件**，降为辅助 |
| `same_event()` | :913 | 相关性判定 | **不得用于冲突检测** |
| `official_confirmation_ok()` | :952 | 官方对齐 | 不够 E4，需叠加 `element_coverage` + `official_support_mode` |
| `filter_related()` | :969 | 缩证据池 | 事件级，非 claim 级，需外层包装 |
| `_wire_service()` | :996 | 通讯社识别 | — |
| `_report_similarity()` | :1005 | 转载相似度 | 阈值 0.80 不改 |
| `independent_sources()` | :1026 | **唯一独立性判定** | 不得绕过，不得另写 |
| `_stance_of()` | :1127 | 立场极性 | 返回 `None` 时不参与冲突 |
| `rebuild_claims()` | :1143 | 程序侧 claim 重建 | 仅用于立场冲突 |
| `detect_conflict()` | :1168 | 立场冲突 | 与 `conflict_candidate_key` **并联**，不替代 |
| `_wrap_untrusted()` | `bot.py:2545` | 注入防御 | **复制**，不 import `bot.py` |
| `_emergency_google_news_fetch()` | `bot.py` | 检索 | **复制 8 行**，不 import `bot.py` |

### 14.2 明确不复用

| 不复用 | 原因 |
|---|---|
| `evaluate()` :1225 | 单锚点事件级单枚举，契约不兼容多主张 |
| `OFFICIAL_CONFIRMED` 等五态 | 状态枚举，与 E0–E4 等级语义不对齐 |
| `max_allowed_rating_key()` / `enforce_rating()` | 服务于 Tier 卡片模板与黑标，强耦合内容生产 |
| `black_label_gate()` | 接受五态 `verdict`，契约不同；敏感闸门独立实现 |
| `_call_model()` | 会清空 grounding，且绑定 bot 主流程 |
| 模型 grounding | 生产栈（DeepSeek）无检索能力 |

### 14.3 三个必须知道的实现约束

1. **`build_records()` 丢弃 `published`**（:793-813 字段表里没有）。`topic_verifier` 必须自建 `{canonical → published_at}` 旁路索引，否则时间模型无从落地。
2. **`build_records()` 截断 `title` 200 字符、`desc` 400 字符**（:806-808）。`claim_origin_span` 与 `supporting_evidence_span` 必须存在旁路结构里，不能塞进 record。
3. **`_handle_response()` 要求 JSON 对象**（:464）。提示词必须要求 `{"claims": [...]}`，不能直接返回数组。

---

## 十五、测试用例与验收标准

### 15.1 原有 J-1 至 J-5（按 V2 定义修正预期）

**J-1 曼城 115 项案件**

输入：`topic_title = "曼城 115 项指控已被判定降级"` + 官方 referral 声明链接。

| 断言 | 预期 |
|---|---|
| `official_support_mode` | `PUBLICATION_ONLY`（官方只证明指控已提交独立委员会） |
| `element_coverage.required_all` | `false`（未覆盖「降级」要素） |
| `level` | **E1 或 E2**（多家媒体报道同一判决传闻，但独立性/细节不足） |
| `gate` | **BLOCK** |
| `output_class` | `ATTRIBUTED_REPORT`，不得为 `CONFIRMED_FACT` |

**J-2 英超 SCR 新规**

| 断言 | 预期 |
|---|---|
| 主张数 | ≥2（「规则存在」与「已生效」必须分开） |
| 「规则存在」级别 | 可 E2（官方文件 + 转载链），**不得 E4**（缺独立互证） |
| 「已生效」`special_checks` | 含 `TIMING_UNRESOLVED` 或 `SEASON_MISMATCH` |
| `gate` | BLOCK 或 ALLOW_WITH_REWRITE（取决于 min_claim_level） |

**J-3 单一来源的裁判争议（V2 重点修正）**

输入：只有一条 Tier 1 报道「某队已就争议判罚提出正式申诉」。

| 断言 | 预期 |
|---|---|
| `counts.raw` | 1 |
| `level` | **E1**（不是 V1 的 E2） |
| `source_quality.best` | `TIER1` |
| `gate` | **BLOCK**（默认）；若人工放行，`ALLOW_WITH_REWRITE` |
| 改写约束 | **只能讨论「已核实的媒体报道本身」**（如「据 X 报道，俱乐部已提出申诉」），**不得**写成「俱乐部已提出申诉」这一既成事实 |
| `output_class` | `ATTRIBUTED_REPORT` |
| `special_checks` | 含 `ONE_SIDED` |

**J-4 官方声明与媒体有差异的转会**

| 断言 | 预期 |
|---|---|
| 主张拆分 | ≥3（已达成协议 / 转会费 / 浮动条款） |
| 「已达成协议」 | E1 + `source_quality=OFFICIAL_PRIMARY` + `CONTENT_SUPPORT` → 闸门走 §1.4 例外 |
| 「转会费 4000 万」 | E1 或 E2，`NUMBER_SINGLE_SOURCED` |
| 「含浮动条款」 | `NUMBER_NO_BASIS`（无拆分依据） |
| `gate` | `ALLOW_WITH_REWRITE`：可写「已官宣」，不可写「4000 万镑签下」除非标注来源 |

**J-5 回归（6 条，必须全绿）**

| 场景 | 断言 |
|---|---|
| 同站 news + live-blog 讲同一事 | `independent = 1`（防 21% 假多源回归） |
| BBC + Sky + Mirror 转同一 PA 稿 | `independent = 1`，`level ≤ E2` |
| Google News 跳转链接 | 识别为 `AGGREGATOR`，`counted = false` |
| 全 UNKNOWN 域名 3 条 | `level ≤ E2`，`reliable_independent = 0` |
| claim 无事件类型关键词 | `same_event()` 不因 `pa/pb` 为空而误判 |
| 模型编造 span 不在原文的 claim | 被闸 1 丢弃，`origin_span_not_found` |

### 15.2 新增测试 1–8（用户指定）

**T-1 用户粘贴虚假信息，模型成功提取，但无外部证据**

| 断言 | 预期 |
|---|---|
| `claims[0].claim_origin.kind` | `user_input` 或 `pasted_text` |
| `evidence` | 空数组 |
| `counts.raw` | 0 |
| `level` | **E0** |
| `gate` | **BLOCK** |
| `output_class` | `UNCONFIRMED` |
| 关键点 | `claim_origin.span` 存在**不能**产生任何证据计数 |

**T-2 官方声明只证明俱乐部表达立场**

输入：俱乐部公告「我们认为本次判罚严重不公」。

| 断言 | 预期 |
|---|---|
| `official_support_mode` | `POSITION_ONLY` |
| `stance_only` | `true` |
| `level` | **≤ E2**（不得因官方而 E4） |
| `confirmed` | 只含「俱乐部发表了该声明」，不含「判罚不公」 |
| 关键点 | 声明内容不得自动成为客观事实 |

**T-3 事件日期缺失**

| 断言 | 预期 |
|---|---|
| `event_date` | `null` |
| `event_date_unknown` | `true` |
| `special_checks` | 含 `TIMING_UNRESOLVED` |
| `level` | 封顶 **E2** |
| 关键点 | 报告中**不得**出现用 `as_of` 填充的日期；断言 `event_date != as_of` |

**T-4 两条转会消息转会费不同（4000 万 vs 5000 万）**

| 断言 | 预期 |
|---|---|
| `conflict_candidate_key` | 两条**相同**（不含数字） |
| `conflicts` | 含 `{"kind": "NUMERIC", "field": "fee", "values": ["4000万镑", "5000万镑"]}` |
| `level` | 封顶 **E2**；若双方均为可靠独立来源 → **E0** |
| 关键点 | `same_event()` 会判 `False`，**不得**因此漏检；断言冲突检测独立于 `same_event()` |

**T-5 两位分析师引用同一份财报**

| 断言 | 预期 |
|---|---|
| `counts.raw` | **不含**两位分析师 |
| `analysis_convergence.applicable` | `true` |
| `analysis_convergence.agreement` | `convergent` |
| `analysis_convergence.shared_dependency` | 非空（同一份财报） |
| `analysis_convergence.affects_evidence_level` | **恒为 `false`** |
| `level` | 原始数字**封顶 E1**（无原始文件时） |
| 关键点 | 一致性不升级证据 |

**T-6 只有一条 Tier 1 来源**

| 断言 | 预期 |
|---|---|
| `counts.raw` | 1 |
| `level` | **E1** |
| `source_quality.best` | `TIER1` |
| 关键点 | 断言 `level != "E2"`，防 V1 定义回潮 |

**T-7 两家独立可靠媒体支持核心事实，但无官方原始记录**

| 断言 | 预期 |
|---|---|
| `counts.independent` | 2 |
| `counts.reliable_independent` | 2 |
| `level` | **E3** |
| `level` | **不得 E4**（无官方原始文件） |
| `official_support_mode` | `null` |
| `gate` | ALLOW |

**T-8 官方原始文件与独立来源相互印证**

| 断言 | 前置条件全部满足时才 E4 |
|---|---|
| `source_quality.best` | `OFFICIAL_PRIMARY` |
| `official_support_mode` | `CONTENT_SUPPORT` |
| `element_coverage.required_all` | `true` |
| `reliable_independent_count` | ≥1，且互证来源 ≠ 官方域名 |
| `support_type` | `direct` |
| `level` | **E4** |

补充断言：把 `element_coverage.required_all` 改成 `false`（人为删掉一个要素）→ 必须降为 **E2**，并记 `official_partial_support`。**这条是 E4 收紧的回归锚点。**

### 15.3 验收标准

| # | 标准 | 验证方式 |
|---|---|---|
| 1 | 每 claim 的 `level_reasons` ≥4 项，每项含实测值（数字/枚举/布尔） | 抽样 10 条人工核对 |
| 2 | 按 `level_reasons` 手工复算，等级 100% 一致 | 10 条样本，不允许一条不一致 |
| 3 | T-1 至 T-8 全部通过 | 自动化 |
| 4 | J-1 至 J-5 全部通过（含修正后的 J-3） | 自动化 |
| 5 | `claim_origin` 从不产生证据计数 | 断言 `counts.raw == len([e for e in evidence if e.counted])` |
| 6 | `as_of` 从不进入 `event_date` | 断言 `event_date is None or event_date != as_of` |
| 7 | `analysis_convergence.affects_evidence_level` 恒为 `false` | 常量断言 |
| 8 | `same_event()` 不参与冲突检测 | 代码审查 + T-4 |
| 9 | 模型 `model_suggested_level` 不影响输出等级 | 注入伪造值，断言等级不变 |
| 10 | 零改动 `bot.py` / `evidence.py` / `ai_provider.py` | `git diff --stat` 为空 |

---

## 十六、尚未解决的技术风险

| # | 风险 | 影响 | 缓解 | 状态 |
|---|---|---|---|---|
| **R-1** | E1 + 官方一手文件的闸门例外（§1.4 决策 D-1） | 不批则官方公告类选题全部 BLOCK | 提供 A/B/C 三方案，默认 A | **待你决策** |
| **R-2** | 仓库无 PDF 解析库（`requirements.txt` 仅 `requests` + `google-genai`） | 官方规则文件多为 PDF → 大概率 `TIMING_UNRESOLVED`，SCR 类选题卡在 E2 | 第二阶段只支持 HTML + 纯文本；PDF 标 `content_type=pdf, fetch_status=partial` 并提示人工粘贴 | 未解决 |
| **R-3** | 无 HTML 正文抽取库 | `source_url` 抓取只能用 `re` / `html.parser`，正文质量差，`supporting_span` 可能抽不到 | 优先 `manual_evidence`；正文长度 <300 字符标 `extract_failed` | 未解决 |
| **R-4** | `_key_numbers()` 单位碰撞（`£40m` vs `€40m`；`2026` 被当金额） | 数值冲突误报/漏报 | 自建类型化抽取器，不复用 `_key_numbers()` | 设计已规避 |
| **R-5** | DeepSeek 无检索，召回完全依赖 Google News RSS | 中文源覆盖差；官方域名很少出现在 RSS 里 → E4 难以达成 | 增加官方域名直连抓取；`manual_evidence` 作为主要补偿 | 部分缓解 |
| **R-6** | `temperature` 硬编码 0.2（`ai_provider.py:385`） | 同输入不同输出，报告不能完全复现 | 输出带 `as_of` + 证据快照；关键结论不依赖模型措辞 | 接受 |
| **R-7** | `sport_scope.classify_sport()` 可能把财务治理类文本判成非足球 | `build_records()` 里 `sport_category` 异常，影响后续筛选 | `topic_verifier` 不使用 `sport_category` 做判定，只记录 | 设计已规避 |
| **R-8** | `AIRouter._record()` 打印到 stdout（:734） | 污染 CLI 输出 | `--quiet` 抑制；报告写文件不写 stdout | 可解 |
| **R-9** | claim 文本无事件类型 → `primary_event_type()` 返回 `None` | `same_event()` 降为三维判定，召回略宽 | 测试覆盖；`conflict_candidate_key` 中 `event_type=None` 时按 `subject + time_bucket` 分组 | 部分缓解 |
| **R-10** | `element_coverage` 是字面匹配，不做语义推断 | 「charged」与「accused」不互覆盖 → E4 偏保守（漏判） | 接受：宁可漏判 E4，不可误判 | 设计取舍 |

---

## 十七、实施阶段预计修改的文件清单（**本次不实际修改**）

### 17.1 新增文件

| 路径 | 职责 | 阶段 |
|---|---|---|
| `tools/topic_verifier/__init__.py` | 包入口 | T1 |
| `tools/topic_verifier/models.py` | dataclass：Claim / Evidence / Verdict / Report | T1 |
| `tools/topic_verifier/input.py` | 四种输入模式 + `manual_evidence` 校验 | T1 |
| `tools/topic_verifier/ai_adapter.py` | `TopicVerifierAIAdapter` | T1 |
| `tools/topic_verifier/claims.py` | 主张拆分 + 三道闸 | T2 |
| `tools/topic_verifier/acquire.py` | 抓取（复制的 Google News 逻辑 + URL 抓取） | T2 |
| `tools/topic_verifier/verify.py` | 主张级核验 + `element_coverage` + `official_support_mode` | T3 |
| `tools/topic_verifier/conflict.py` | `conflict_candidate_key` + 争议字段比较 | T4 |
| `tools/topic_verifier/levels.py` | E0–E4 决策表 + `output_class` | T4 |
| `tools/topic_verifier/report.py` | 报告渲染 + 闸门 | T5 |
| `tools/topic_verifier/cli.py` | 命令行入口 | T5 |
| `tests/test_tv_input.py` | T1 验收 | T1 |
| `tests/test_tv_claims.py` | T-1、闸 1/2/3 | T2 |
| `tests/test_tv_acquire.py` | 降级路径 | T2 |
| `tests/test_tv_verify.py` | T-2、T-7、T-8、J-5 | T3 |
| `tests/test_tv_conflict.py` | T-4、数值冲突回归 | T4 |
| `tests/test_tv_levels.py` | T-3、T-6、定级一致性 | T4 |
| `tests/test_tv_report.py` | 闸门、角度引用约束 | T5 |

### 17.2 修改的既有文件

**无。**

`bot.py`、`evidence.py`、`ai_provider.py`、`state.json`、`requirements.txt`、`.github/workflows/*` 全部零改动。

### 17.3 需要新增的依赖

**无。** 只用 `requests`（已在 `requirements.txt`）+ 标准库 `re` / `html.parser` / `json` / `dataclasses` / `datetime`。

代价是 PDF 与复杂 HTML 抽取能力受限（见 R-2 / R-3），这是刻意的取舍：不加依赖 = 不改生产环境。

---

## 十八、实施阶段划分与验收

| 阶段 | 内容 | 验收标准 |
|---|---|---|
| **T1** | 骨架、输入层、AI 适配层 | 四种输入跑通；`AIRouter({})` 不写 `state.json`（断言文件 mtime 不变）；`--quiet` 生效 |
| **T2** | 主张拆分 + 三道闸 + 抓取 | T-1 通过；编造 span 100% 丢弃；模糊限定词 100% 降级；抓取失败全走降级 |
| **T3** | 主张级核验 | T-2 / T-7 / T-8 通过；J-5 六条全绿；`official_support_mode` 三态判定准确 |
| **T4** | 专项检查 + 冲突 + 定级 | T-3 / T-4 / T-6 通过；10 条样本手工复算 100% 一致 |
| **T5** | 报告 + 闸门 + 角度 | 闸门五档判定准确；角度引用不存在的 claim_id 100% 丢弃；`git diff --stat` 对三个核心文件为空 |

**每个阶段独立可验收，任一阶段不达标即停止，不进入下一阶段。**

---

## 十九、本次工作边界确认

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

**本次唯一写入**：本设计文档 `docs/reports/DESIGN_V2_TOPIC_VERIFIER.md`（新增，未跟踪）。

---

**等待设计审核。审核通过前不开始任何开发。**
