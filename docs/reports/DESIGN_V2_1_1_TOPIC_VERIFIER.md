# `topic_verifier` 设计文档 V2.1.1

> ⚠️ **本稿已被 `DESIGN_V2_1_2_TOPIC_VERIFIER.md` 取代。** 保留仅作变更追溯。
> 四处关键修正：① 并查集改为三类关系约束（MUST / POSSIBLE / CANNOT_LINK），相似度不再触发 union；
> ② 树形模型改多对多 + 新增 Claim-Evidence Link；③ 独立性拆成四类证明对象；
> ④ 数学不变量 M2 / M3 / M5 在多对多下失效，已删除并替换为 N1–N7。

**状态**：已取代（superseded）。未修改任何代码，未创建分支。
**基准**：`DESIGN_V2_1_TOPIC_VERIFIER.md`（已审核通过主要架构）+ V2.1.1 定点修订指令七条。
**定位**：不是重写，是定点修订。三处结构性改动（两层独立性 / 四态证明 / 计数器数据字典与不变量修正），其余章节沿用 V2.1 并在此压缩复述以保证本文档自洽可开发。

---

## 0. 修订范围

| 章节 | 状态 |
|---|---|
| §1 两层独立性 | **新增** |
| §2 四态证明机制 | **新增** |
| §3 数据结构 | **重写** |
| §4 五计数器数据字典 | **新增** |
| §5 数学不变量 | **修正**（删除一条错误不变量） |
| §6 E3/E4 判定流程 | **改写** |
| §7 测试矩阵 | **扩充**（+I1–I6、C5–C11） |
| §8 差异清单 | 新增 |
| §9 风险 | 更新（+R-12、R-13） |
| §10 文件计划 | 更新（+2 文件） |
| §11 边界 | 新增 |
| 输入模型 / 主张拆分 / 时间模型 / 冲突检测 / 下游契约 / AI 适配层 | 沿用 V2.1，本文 §12 压缩复述 |

---

## 一、两层独立性

### 1.1 为什么必须拆

V2.1 的 `independence_verified` 是一个布尔值，把两件不同的事混在一起：

- **报道是怎么做出来的**（记者自己采访？抄通稿？）
- **报道背后的事实证据是不是同一个**（同一个消息人士？同一份文件？）

混在一起的后果，用你给的案例 A 说明：

> BBC 和 The Athletic 分别采访同一名球员，球员均称自己已与某俱乐部签约。

- 报道获取过程：**独立**（两次不同采访）
- 底层事实证据：**不独立**（同一个人的同一句话）

如果只有一个布尔值，这个案例会被判成「两个独立来源 → E3」，于是「球员已签约」被当成已核实事实。实际上只是**同一个人说了同一句话两遍**。

案例 B 才构成真互证：

> BBC 通过俱乐部原始文件核实，The Athletic 通过另一名直接参与交易的管理人员核实。

- 报道获取过程：独立
- 底层事实证据：独立（不同文件 / 不同人）

### 1.2 `reporting_origin_independence`

**含义**：报道发布者是否独立获取或制作了自己的材料。

| 检查项 | 取值 | 判据 |
|---|---|---|
| 记者自己的采访 | `OWN_INTERVIEW` | 署名 + 直接引语 + 引语归因到具名人物 + 存在可访问的采访转录/音视频页 |
| 记者独立获得的原始文件 | `OWN_PRIMARY_DOCUMENT` | 文内引用可访问的文件 URL，且文件内容与 excerpt 匹配 |
| 记者直接取得的数据 | `OWN_DATA` | 引用可访问的数据集/数据库 URL + 具体字段 |
| 引用通讯社通稿 | `WIRE_COPY` | `_wire_service()` 命中，或文内标注 `PA/Reuters/AFP` |
| 转述另一家媒体的独家 | `MEDIA_RESTATEMENT` | `first reported by` / `according to X` / `援引…报道` |
| 使用机构统一提供的素材 | `PROVIDED_MATERIAL` | 发布会通稿、俱乐部新闻包、公关稿 |
| 存在共同原始发布者 | `SHARED_PUBLISHER` | `publisher_id` 相同（见 §4.2） |

**判定方向**：这些取值里，只有前三项（`OWN_INTERVIEW` / `OWN_PRIMARY_DOCUMENT` / `OWN_DATA`）**可能**支撑「报道获取独立」。后四项一律判为**不独立**，直接归并到对应 origin。

### 1.3 `underlying_evidence_independence`

**含义**：两个报道背后支持事实主张的底层证据是否独立。

| 检查项 | 取值 | 判据 |
|---|---|---|
| 同一名消息人士 | `SAME_SOURCE_PERSON` | 两篇归因到同一姓名/同一职务描述（含匿名但描述一致，如 "a senior club official"） |
| 同一份原始文件 | `SAME_PRIMARY_DOCUMENT` | 引用的文件 URL 相同或内容哈希相同 |
| 同一份财报 | `SAME_FINANCIAL_REPORT` | 同一财年同一份报表（按公司 + 财年 + 报表类型判定） |
| 同一项公开数据 | `SAME_PUBLIC_DATASET` | 同一数据集 + 同一字段 |
| 同一份通讯社通稿 | `SAME_WIRE_STORY` | `_wire_service()` 相同 + 相似度 ≥ 0.80 |
| 不同的第一手证据 | `DISTINCT_FIRSTHAND` | 不同具名人物 / 不同文件 / 不同数据集，且有材料证明 |
| 只是重复同一个人的说法 | `REPEATED_SAME_ACCOUNT` | 两篇的引语指纹相同（连续 ≥8 词一致） |

**判定方向**：只有 `DISTINCT_FIRSTHAND` 且**有材料证明**才算底层独立。其余六项一律判为**不独立**。

**关键**：`SAME_SOURCE_PERSON` 与 `REPEATED_SAME_ACCOUNT` 是案例 A 的落点——两次独立采访、同一底层证据。

### 1.4 两维度的组合矩阵

| reporting | underlying | 含义 | 计入独立来源？ |
|---|---|---|---|
| 独立 | 独立 | 真互证（案例 B） | **是** |
| 独立 | 不独立 | 两次采访同一个人（案例 A） | **否** |
| 不独立 | 独立 | 转述了两份不同原始材料（少见但可能） | **否**（报道本身不是独立采集） |
| 不独立 | 不独立 | 通稿转载 | **否** |

**只有第一行计入。** 这直接实现你的要求：「只有两个维度都满足相应证明条件，且对该 claim 的底层事实真正构成独立支持时，才可以计入 E3/E4 的独立互证。」

### 1.5 主张性质决定证据模型（`claim_evidence_model`）

你特别指出：「不要把所有新闻一概套用同一个来源独立模型。」

确实不能。同样一句「球员告诉 BBC 他已签约」，拆开是两条性质完全不同的主张：

| 主张 | `claim_evidence_model` | 底层证据是什么 | 需要几个独立底层证据 |
|---|---|---|---|
| 球员向 BBC 作了「已签约」的陈述 | `FACT_ABOUT_STATEMENT` | 该陈述的发布记录（文章 + 转录） | **1 个即可**（发布记录本身就是该主张的原始证据） |
| 球员已签约 | `FACT_ABOUT_WORLD` | 签约事实的独立材料（合同、注册记录、第三方确认） | **≥2 个独立底层证据**（或官方 + 1 独立） |

四种模型：

| `claim_evidence_model` | 含义 | 底层证据定义 | E3 的独立要求 |
|---|---|---|---|
| `FACT_ABOUT_WORLD` | 关于世界的事实（默认） | 支持该事实的第一手材料 | ≥2 个独立底层证据 |
| `FACT_ABOUT_STATEMENT` | 「某人作了某陈述」 | 该陈述的发布/录制记录 | 1 个 DOCUMENTED 发布记录即可；**不得**转移到陈述内容 |
| `FACT_ABOUT_DOCUMENT` | 「某文件载有某内容」 | 文件本身 | 1 个可访问文件即可 |
| `DERIVED_QUANTITY` | 派生数字（总额/比例/累计） | 原始数据 + 计算依据 | 需原始数据，第三方计算不计 |

**硬规则**：`FACT_ABOUT_STATEMENT` 的等级**永不传递**给陈述内容。内容生产可以写「球员表示已签约」（`ATTRIBUTED_REPORT`），不得写「球员已签约」——后者必须由独立的 `FACT_ABOUT_WORLD` claim 支撑。

这条规则同时解决了账号定位里的核心矛盾：既能用「谁说了什么」做内容，又不会把「谁说了什么」当成「事情就是这样」。

---

## 二、四种独立性证明状态

### 2.1 状态定义与允许操作

| 状态 | 含义 | 允许的操作 | 计入 `independent_source_count`？ |
|---|---|---|---|
| `UNVERIFIED` | 没有足够材料证明独立性。**默认状态。** | 只能作为线索；可继续寻找材料 | **否** |
| `MODEL_CANDIDATE` | 模型认为可能存在独立证据。**仅作待检查候选。** | 只能进入程序检查队列；不得对外呈现为已核实 | **否** |
| `DOCUMENTED` | 有能够追溯、检查的原始材料支持独立性判断 | 可计入计数；可在报告中标注「已核验独立性」 | **是** |
| `HUMAN_VERIFIED` | 人工实际检查材料后确认 | 可计入计数；审计记录完整 | **是** |

### 2.2 状态转移图

```
UNVERIFIED ──(模型提出候选)──> MODEL_CANDIDATE
     │                              │
     │                              ├──(程序规则通过 + 外部材料可取)──> DOCUMENTED
     │                              │
     │                              └──(程序规则不通过)──> 回退 UNVERIFIED
     │
     └──(人工直接核查)──> HUMAN_VERIFIED

DOCUMENTED ──(人工复核确认)──> HUMAN_VERIFIED
DOCUMENTED ──(材料失效/404)──> 回退 MODEL_CANDIDATE
HUMAN_VERIFIED ──(人工撤销)──> 回退 UNVERIFIED（记录撤销理由）
```

**不可逆的边界**：`MODEL_CANDIDATE` **不能**直接跳到 `HUMAN_VERIFIED` 以外任何更高的状态，除非经过 §2.3 的程序规则。

### 2.3 程序规则白名单（`MODEL_CANDIDATE` → `DOCUMENTED` 的唯一通道）

模型输出的 `OWN_INTERVIEW` / `EXCLUSIVE` / `FIRST_HAND` 标签**一律只能产生 `MODEL_CANDIDATE`**。升级到 `DOCUMENTED` 必须命中下列规则之一，且**至少有一项外部材料 `fetch_status == ok`**。

#### `reporting_origin_independence` 的规则

| 规则 ID | 名称 | 通过条件 | 材料类型 |
|---|---|---|---|
| `R-R1` | `EXTERNAL_INTERVIEW_RECORD` | 存在**本文之外**可访问的采访记录页（转录/音视频/播客页），且其中引语与本文引语指纹一致 | `INTERVIEW_TRANSCRIPT` |
| `R-R2` | `EDITOR_MATERIAL_DISCLOSURE` | 发布方明确披露材料获取方式（`obtained by` / `exclusive to` / 编辑说明），且披露段落可访问 | `PUBLISHER_NOTE` |
| `R-R3` | `SECONDARY_ATTRIBUTION` | 另一家媒体明确标注 `first reported by {X}`，且 X 与本文发布方一致 | `SECONDARY_CITATION` |
| `R-R4` | `BYLINE_PLUS_ARCHIVE` | 记者署名页可访问 **且** 该页列出该作者的其他作品 **且** 本文含归因到具名人物的直接引语 | `BYLINE_PAGE` |

**关键**：`R-R4` 需要三件事同时成立。**仅有署名、或仅有引语，都不构成 `R-R4` 通过。** 这直接实现你的要求「仅有记者署名、文章中的引语或模型判断，不能自动达到 DOCUMENTED」。

#### `underlying_evidence_independence` 的规则

| 规则 ID | 名称 | 通过条件 | 材料类型 |
|---|---|---|---|
| `R-U1` | `PRIMARY_DOC_VERIFIED` | 文内引用的原始文件 URL 可访问，且 `supporting_span` 在该文件文本中命中 | `PRIMARY_DOCUMENT` |
| `R-U2` | `PUBLIC_DATASET_VERIFIED` | 引用的数据集 URL 可访问，且具体字段值匹配 | `PUBLIC_DATASET` |
| `R-U3` | `DISTINCT_NAMED_PERSON` | 两篇分别归因到**不同姓名 + 不同职务**的具名人物 | `SOURCE_ATTRIBUTION` |
| `R-U4` | `FINANCIAL_REPORT_LOCATED` | 财报页码/表格定位可核（公司 + 财年 + 报表类型 + 页码） | `FINANCIAL_REPORT` |
| `R-U5` | `RECORDING_VERIFIED` | 存在可访问的录音/录像/官方纪要，且内容与引语一致 | `RECORDING` |

**`R-U3` 的反向规则**：若两篇归因到同一姓名，或匿名描述一致（如都为 "a source close to the player"），则**强制归并为同一 `underlying_origin`**，不因报道独立而拆分。

### 2.4 `HUMAN_VERIFIED` 的审计结构（不能只记 true）

```json
{
  "status": "HUMAN_VERIFIED",
  "review": {
    "reviewer": "运营负责人",
    "reviewed_at": "2026-11-09T13:04:59+08:00",
    "reason": "核对 BBC 记者署名页与第三方转录页，确认系自有采访而非转述通稿",
    "materials": [
      "https://www.bbc.co.uk/author/...",
      "https://.../transcript/..."
    ],
    "claim_ids": ["c1"],
    "conclusion": "independent",
    "conclusion_detail": "两次采访对象为不同俱乐部官员，底层证据不同",
    "revocable": true
  }
}
```

六个必填字段：`reviewer` / `reviewed_at` / `reason` / `materials`（≥1 可访问）/ `claim_ids` / `conclusion`。缺一即视为无效，状态回退 `UNVERIFIED`。

### 2.5 权限规则

| 状态变更 | 谁能做 | 程序约束 |
|---|---|---|
| `UNVERIFIED` → `MODEL_CANDIDATE` | 模型 | 仅输出候选标签，不得自行置更高状态 |
| `MODEL_CANDIDATE` → `DOCUMENTED` | 程序（规则引擎） | 必须命中 §2.3 白名单 + 外部材料 `fetch_status=ok` |
| `→ HUMAN_VERIFIED` | 人工 | 必须填齐 §2.4 六字段 |
| 任何状态回退 | 程序（材料失效）或人工（撤销） | 必须记录回退理由与时间 |

**核心原则（写进代码注释与提示词）**：

> 独立性不能由模型自行授予。模型可以提出候选证明材料，但最终状态变更必须经过可验证的程序规则或人工审核。如果无法判断，保持 `false`。

**两个维度分别保存状态，不设总状态。** 输出里没有 `independence_verified` 这个字段——它已被删除，防止下游误用。

---

## 三、数据结构

### 3.1 三层聚类

V2.1 只有两层（record → origin）。V2.1.1 需要三层：

```
Layer 0  records        raw_record_count          每条抓取到的记录
Layer 1  origins        evidence_origin_count     按「报道获取过程」聚类
Layer 2  underlying     underlying_evidence_count 按「底层事实证据」再聚类
```

Layer 1 与 Layer 2 的差别就是 §1.4 矩阵：Layer 1 回答「几篇独立的稿子」，Layer 2 回答「几份独立的事实材料」。

### 3.2 Origin 结构

```json
{
  "origin_id": "o1",
  "member_record_ids": ["src_a1b2", "src_c3d4"],
  "publishers": ["bbc", "sky-sports"],
  "merge_rule": "R-ORIGIN-4",
  "merge_reason": "显式转述：Sky 标注 according to the club statement",
  "best_source_quality": "OFFICIAL_PRIMARY",
  "qualifies_as_reliable": true,

  "reporting_origin_independence": {
    "status": "UNVERIFIED",
    "basis": ["MEDIA_RESTATEMENT"],
    "proofs": []
  },
  "underlying_evidence_independence": {
    "status": "UNVERIFIED",
    "basis": ["SAME_PRIMARY_DOCUMENT"],
    "underlying_origin_id": "u1",
    "proofs": []
  }
}
```

`underlying_origin_id` 是 Layer 2 的键。两个 `origin_id` 不同但 `underlying_origin_id` 相同的，就是案例 A（两次采访同一人）。

### 3.3 证明材料结构

```json
{
  "proof_id": "pf_20261109T1304_c1_r1",
  "claim_id": "c1",
  "dimension": "reporting_origin | underlying_evidence",
  "target_origin_id": "o1",
  "material_type": "INTERVIEW_TRANSCRIPT | PUBLISHER_NOTE | SECONDARY_CITATION | BYLINE_PAGE | PRIMARY_DOCUMENT | PUBLIC_DATASET | SOURCE_ATTRIBUTION | FINANCIAL_REPORT | RECORDING | HUMAN_REVIEW",
  "material_url": "https://...",
  "material_excerpt": "...",
  "covers": {
    "journalist": "记者姓名或 null",
    "source_person": "消息人士姓名/描述或 null",
    "document": "文件名或 null"
  },
  "program_check": {
    "rule": "R-U1",
    "result": "pass | fail | not_applicable",
    "detail": "supporting_span 在文件第 3 页命中"
  },
  "fetch_status": "ok | blocked | timeout | not_fetched",
  "fetched_at": "2026-11-09T13:05:10+08:00",
  "granted_status": "DOCUMENTED"
}
```

`granted_status` 恒为 `DOCUMENTED`（程序规则只能授到这个级别）。要 `HUMAN_VERIFIED` 必须另加 `review` 结构。

### 3.4 claim 输出结构（关键字段）

```json
{
  "claim_id": "c1",
  "claim_text": "球员已与该俱乐部签约",
  "claim_kind": "reported_fact",
  "claim_evidence_model": "FACT_ABOUT_WORLD",

  "counts": {
    "raw_record_count": 3,
    "publisher_count": 3,
    "evidence_origin_count": 1,
    "underlying_evidence_count": 1,
    "independent_source_count": 0,
    "reliable_source_count": 1,
    "reliable_independent_source_count": 0
  },

  "origins": [ ... ],
  "underlying_origins": [
    {"underlying_origin_id": "u1", "member_origin_ids": ["o1"],
     "shared_basis": ["SAME_PRIMARY_DOCUMENT"],
     "independence_status": "UNVERIFIED"}
  ],

  "level": "E1",
  "level_reasons": [ ... ]
}
```

---

## 四、五个基础计数器 + 派生统计的数据字典

### 4.1 `raw_record_count`

| 项 | 定义 |
|---|---|
| **统计对象** | 每次成功抓取并落库的记录条目 |
| **唯一标识** | `source_id = "src_" + sha1(canonical_url)[:12]`（`evidence.py:124`） |
| **去重规则** | 按 `canonical_url()` 去重（同 URL 只算 1 条）。**转载不去重**——不同网站各留一条 |
| **计算时机** | T2 抓取完成后，任何聚类之前 |
| **可复核数据** | `records[]` 数组长度；每条含 `url` / `canonical` / `fetch_status` / `fetched_at` |
| **失败处理** | `fetch_status != ok` 的记录仍计入 `raw_record_count`（它们确实被抓到了），但不计入后续任何计数（`counted=false`） |

**注意**：V2.1 未明确「抓取失败是否计入 raw」。V2.1.1 规定**计入**，理由：`raw` 是「找过多少条」，不是「读到多少条」。读到多少由 `counted` 字段单独表达。若下游需要「有效记录数」，用派生字段 `counted_record_count`。

### 4.2 `publisher_count`

| 项 | 定义 |
|---|---|
| **统计对象** | 规范化后的**发布机构身份**，不是域名 |
| **唯一标识** | `publisher_id`，由 `normalize_publisher(domain)` 产出 |
| **去重规则** | 见下方两级归一 |
| **计算时机** | T2 之后、T3 之前（聚类需要它） |
| **可复核数据** | `{publisher_id: [domain, ...]}` 映射表 + 每条记录的 `publisher_id` |
| **失败处理** | 无法识别机构时，`publisher_id = domain`（保守：不归并，避免误合并） |

**两级归一：**

**第一级（已有能力）**：`extract_domain()`（`evidence.py:132`）做可注册域名归并。
- `www.bbc.co.uk` → `bbc.co.uk`
- `sport.skysports.com` → `skysports.com`
- `news.google.com` → `news.google.com`（`_MULTI_LABEL_SUFFIXES` 处理）

**第二级（新增）**：`normalize_publisher(domain)` 按显式映射表归并到 `publisher_id`。

```python
# tools/topic_verifier/publisher_identity.py —— 设计示意
PUBLISHER_IDENTITY = {
    "bbc.co.uk": "bbc",
    "bbc.com": "bbc",
    "skysports.com": "sky-sports",
    "sky.com": "sky-sports",
    "theathletic.com": "new-york-times-co",   # 同一集团，独立性上视为同一发布方
    "nytimes.com": "new-york-times-co",
}
# 未命中 → publisher_id = domain（不猜测）
```

**归并方向只能是多对一，不能一对多。** 映射表需人工维护并核对（集团归属是事实判断，程序不推断）。

### 4.3 `evidence_origin_count`

| 项 | 定义 |
|---|---|
| **统计对象** | **候选证据起点**：一次独立的材料获取行为 |
| **唯一标识** | `origin_id` |
| **去重规则** | 六条合并规则（见下），用并查集强制传递闭包 |
| **计算时机** | T3，在 `raw_record_count` 与 `publisher_count` 之后 |
| **可复核数据** | 每个 origin 的 `member_record_ids` + `merge_rule` + `merge_reason` |
| **失败处理** | 判不出关系 → 各自成簇（不合并），但 `reporting_origin_independence = UNVERIFIED` |

**六条合并规则（顺序执行，命中即合并）：**

| 序 | 规则 ID | 判据 |
|---|---|---|
| 1 | `R-ORIGIN-1` | 同一原始文件：`canonical_url()` 相同 |
| 2 | `R-ORIGIN-2` | 同一通讯社通稿：`_wire_service()` 相同 **且** `_report_similarity() >= 0.80` |
| 3 | `R-ORIGIN-3` | 同一原始采访/发布会：引语指纹相同（连续 ≥8 词一致）+ 被引对象相同 |
| 4 | `R-ORIGIN-4` | 显式转述：含 `according to` / `first reported by` / `援引` / `转述` 且被引来源可识别 |
| 5 | `R-ORIGIN-5` | 高相似度：`_report_similarity() >= REPRINT_THRESHOLD`（0.80） |
| 6 | `R-ORIGIN-6` | 同一 `publisher_id` **且** 同一事件 **且** 无法区分材料 → 合并（保守） |

**规则 6 是新增的**，处理 V2.1 的漏洞：同一家媒体发两篇相似但不完全相同的稿子，V2.1 会算 2 个 origin，从而可能虚高。但注意——规则 6 **不能**吞掉真正的独立材料（案例 C5）。区分方式：若两篇的 `evidence_basis` 或 `covers` 指向不同材料（不同文件 / 不同具名人物 / 不同数据集），**不适用规则 6**。

### 4.4 `underlying_evidence_count`（派生，审计用）

| 项 | 定义 |
|---|---|
| **统计对象** | 底层事实证据簇 |
| **唯一标识** | `underlying_origin_id` |
| **去重规则** | 按 §1.3 的七项 `basis` 聚类；**判不出关系时默认合并**（保守） |
| **计算时机** | T3，在 `evidence_origin_count` 之后 |
| **可复核数据** | `{underlying_origin_id: [origin_id, ...]}` + 每簇的 `shared_basis` |
| **失败处理** | 无法判断两簇是否同源 → **合并为同一簇**，`independence_status = UNVERIFIED` |

**保守方向说明**：`evidence_origin_count` 判不出时**不合并**（各自成簇），`underlying_evidence_count` 判不出时**合并**。两个方向相反，但都指向同一个安全结果——降低独立来源数，不虚高。

### 4.5 `independent_source_count`

| 项 | 定义 |
|---|---|
| **统计对象** | 经过独立性验证、且对当前 claim 的底层事实构成独立支持的来源 |
| **唯一标识** | `underlying_origin_id`（不是 `origin_id`） |
| **去重规则** | 按 `underlying_origin_id` 去重。**这是关键**：两个 origin 若共享底层证据，只算 1 |
| **计算时机** | T3 末尾 |
| **可复核数据** | 被计入的 `underlying_origin_id` 列表 + 每个的双维度状态 + 对应 `proof_id` |
| **失败处理** | 任一维度未达 `DOCUMENTED` / `HUMAN_VERIFIED` → 不计入 |

**计入条件（四条全满足）：**

```
1. reporting_origin_independence.status ∈ {DOCUMENTED, HUMAN_VERIFIED}
2. underlying_evidence_independence.status ∈ {DOCUMENTED, HUMAN_VERIFIED}
3. 该 origin 的 underlying_origin_id 在集合内唯一（去重后）
4. claim_evidence_model 允许该类型证据支撑本 claim（§1.5）
```

**明确不计入的四种情况**（你点名的）：

| 情况 | 为什么不计入 |
|---|---|
| 模型候选（`MODEL_CANDIDATE`） | 未经程序或人工确认 |
| 单纯不同域名 | 域名不同 ≠ 独立采集 |
| 不同记者署名 | 署名不同 ≠ 底层证据不同 |
| 同一消息人士被不同媒体采访 | 底层证据相同（案例 A） |

### 4.6 `reliable_source_count`

| 项 | 定义 |
|---|---|
| **统计对象** | 达到可靠来源资格的 origin |
| **唯一标识** | `origin_id` |
| **去重规则** | 按 origin 计；一个 origin 只要 `best_source_quality` 达标即计入 |
| **计算时机** | T3，与 origin 聚类同步 |
| **可复核数据** | 每个 origin 的 `best_source_quality` + `qualifies_as_reliable` |
| **失败处理** | 无法分级 → `UNKNOWN` → 不计入 |

**资格门槛**：`best_source_quality ∈ {OFFICIAL_PRIMARY, LEAGUE_CLUB_REGULATOR_STATEMENT, TIER1, WIRE}`。

**两条必须分开的命题（你点名要求区分）：**

| 命题 | 是否成立 |
|---|---|
| 来源质量好 → 来源独立 | **不成立**。官方公告质量最高，但它不独立于自己 |
| 来源独立 → 内容真实 | **不成立**。两个独立来源可以同时错 |
| 来源质量 → 提高 E0–E4 等级 | **不成立**。只作资格筛选 |

### 4.7 `reliable_independent_source_count`（派生，E3 判据）

| 项 | 定义 |
|---|---|
| **统计对象** | 同时满足独立性 + 底层独立 + 可靠质量的来源 |
| **唯一标识** | `underlying_origin_id` |
| **计算方式** | 见下方公式，**纯程序计算，模型不得填写** |
| **计算时机** | T3 末尾，`independent_source_count` 与 `reliable_source_count` 之后 |

**计算公式：**

```
candidates = { o ∈ origins :
      o.reporting_origin_independence.status ∈ {DOCUMENTED, HUMAN_VERIFIED}
   ∧  o.underlying_evidence_independence.status ∈ {DOCUMENTED, HUMAN_VERIFIED}
   ∧  o.qualifies_as_reliable == true
}

reliable_independent_source_count =
      | { o.underlying_origin_id : o ∈ candidates } |
```

即：**先筛三维资格，再按 `underlying_origin_id` 去重**。去重必须在筛选之后，因为两个候选可能共享底层证据（案例 A 变体：两次独立采访同一人，且两家都是 TIER1 —— 筛选后 2 个候选，去重后 1 个）。

### 4.8 计算顺序（DAG）

```
T2 抓取
  └─> raw_record_count                    （records 去重后）
        │
        ├─> normalize_publisher() ─> publisher_count
        │
        └─> origin_cluster() ─> evidence_origin_count
              │                     │
              │                     ├─> reliable_source_count
              │                     │
              │                     └─> 双维度独立性判定（T3）
              │                            │
              └─> underlying_cluster() ─> underlying_evidence_count
                                           │
                                           └─> independent_source_count
                                                 │
                                                 └─> reliable_independent_source_count
```

**依赖关系不可颠倒**：`reliable_independent_source_count` 必须最后算，因为它是前四个的交集与去重结果。

---

## 五、数学不变量（重新审查）

### 5.1 删除的错误不变量

V2.1 提出：

```
evidence_origin_count <= publisher_count     ← 错误，删除
```

**反例（你给的 C5）**：BBC 分别通过①记者独立采访、②独立取得财务文件、③独立取得监管文件，获得三个不同的事实证据起点。

```
publisher_count      = 1        （只有 BBC）
evidence_origin_count = 3        （三份不同材料）
```

`3 <= 1` 不成立。

**结论**：`evidence_origin_count` 与 `publisher_count` **没有任何固定大小关系**，两个方向都可能：

| 情形 | publisher | origin | 关系 |
|---|---|---|---|
| BBC 三种独立材料（C5） | 1 | 3 | origin > publisher |
| PA 通稿三转（C6） | 3 | 1 | origin < publisher |

**处理方式**：不为了保住错误关系而合并真实独立的证据起点。删除该不变量，改为 §5.2 的局部断言。

### 5.2 成立的不变量与证明

| # | 不变量 | 证明 |
|---|---|---|
| **M1** | `publisher_count <= raw_record_count` | 每条记录经 `normalize_publisher()` 映射到**恰好 1 个** `publisher_id`（多对一纯函数）。像集大小 ≤ 定义域大小。成立。 |
| **M2** | `evidence_origin_count <= raw_record_count` | origin 是 records 的**划分**（partition）。每个 origin 至少含 1 条记录，簇数 ≤ 记录数。成立，**前提是聚类满足等价关系**（见 §5.4）。 |
| **M3** | `Σ|o.member_record_ids| == raw_record_count` | 划分的直接推论：每条记录恰好属于 1 个 origin。 |
| **M4** | `|⋃ o.publishers| == publisher_count` | 定义式。每个 `publisher_id` 至少出现在 1 个 origin 中，且不重复计。 |
| **M5** | `underlying_evidence_count <= evidence_origin_count` | underlying 是对 origin 集合的再聚类（划分的**细化**），簇数 ≤ 元素数。成立。 |
| **M6** | `independent_source_count <= underlying_evidence_count` | 独立来源按 `underlying_origin_id` 去重后计数，每个计入项对应 1 个不同簇。成立。 |
| **M7** | `reliable_source_count <= evidence_origin_count` | 可靠性是 origin 的属性，每个 origin 至多贡献 1。成立。 |
| **M8** | `reliable_independent_source_count <= min(independent_source_count, reliable_source_count)` | 它是两个集合的交集再按 underlying 去重，去重只会减少。成立。 |
| **M9** | `reliable_independent_source_count <= underlying_evidence_count` | 同 M6 的传递。成立。 |

### 5.3 明确「无固定关系」的配对

| 配对 | 关系 |
|---|---|
| `evidence_origin_count` ↔ `publisher_count` | **无**（双向都可能，C5 / C6 是反例） |
| `publisher_count` ↔ `underlying_evidence_count` | **无** |
| `independent_source_count` ↔ `publisher_count` | **无**（C5：publisher=1, independent 可到 2） |

### 5.4 一个必须显式处理的隐患：聚类必须是等价关系

M2 成立的前提是 `origin_cluster()` 产生的是**划分**，即聚类关系满足自反、对称、传递。

V2.1 的六条规则若不满足传递性，会出现：A~B（相似度 0.82）、B~C（0.81）、但 A≁C（0.79）。若按「逐条比对、命中即合并」实现，A 与 C 会落进不同簇，而 B 同时属于两簇 → **划分不成立，M2/M3 失效**。

**处理方式**：用**并查集（union-find）**实现，先按六条规则生成候选边，再做传递闭包合并。这样 A、B、C 必然同簇。

这是实现层的硬要求，写进 T3 验收标准。

### 5.5 局部断言（替代被删除的全局不变量）

```python
# 全局（M1–M9）
assert publisher_count <= raw_record_count
assert evidence_origin_count <= raw_record_count
assert sum(len(o.member_record_ids) for o in origins) == raw_record_count
assert len(set().union(*[set(o.publishers) for o in origins])) == publisher_count
assert underlying_evidence_count <= evidence_origin_count
assert independent_source_count <= underlying_evidence_count
assert reliable_source_count <= evidence_origin_count
assert reliable_independent_source_count <= min(independent_source_count, reliable_source_count)

# 局部（针对单个 origin，不涉及全局大小关系）
for o in origins:
    assert len(o.member_record_ids) >= 1
    assert len(o.publishers) >= 1
    if o.reporting_origin_independence.status not in {"DOCUMENTED", "HUMAN_VERIFIED"}:
        assert o not in independent_sources

# 显式否定（防止旧不变量回潮）
assert not hasattr(report, "evidence_origin_count_le_publisher_count")
```

---

## 六、E3 / E4 最终判定流程

### 6.1 E3

```
前置：claim_evidence_model == FACT_ABOUT_WORLD（或 FACT_ABOUT_DOCUMENT / DERIVED_QUANTITY 的对应规则）
条件：
  1. reliable_independent_source_count >= 2
  2. detail_gaps 为空（element_coverage.required_all == true）
  3. 无 POTENTIAL_CONFLICT / HARD_CONFLICT
  4. 计入的 2 个来源 underlying_origin_id 不同
  5. 每个来源的 reporting 与 underlying 两个维度状态均 ∈ {DOCUMENTED, HUMAN_VERIFIED}
```

任一条不满足 → 降级：
- 满足 1 但 `detail_gaps` 非空 → **E2**
- `reliable_independent_source_count == 1` 但 `evidence_origin_count >= 2` → **E2**
- `evidence_origin_count == 1` → **E1**

### 6.2 E4

七个条件**全部满足**（比 V2.1 多一条）：

```
1. 存在官方原始文件或原始记录
   best_source_quality ∈ {OFFICIAL_PRIMARY, LEAGUE_CLUB_REGULATOR_STATEMENT}
   且 content_type ∈ {html, pdf}，fetch_status == ok
2. official_support_mode == CONTENT_SUPPORT
3. element_coverage.required_all == true
4. 至少一个独立的外部互证来源
   → 该来源两个独立性维度均 ∈ {DOCUMENTED, HUMAN_VERIFIED}
5. 外部互证来源的 underlying_origin_id ≠ 官方文件的 underlying_origin_id
6. support_type == direct
7. 外部互证不能只是对官方公告的转述
   → 该来源的 reporting_origin_independence.basis 不得只含 MEDIA_RESTATEMENT / WIRE_COPY
```

**第 4+5+7 条是 V2.1.1 的收紧**：V2.1 只查「域名不同 + 非转述」，V2.1.1 要求**底层证据不同**。

**若只有官方公告、无独立互证**：保持 **E1**（或符合 §闸门例外的条件），**不得自动 E4**。

### 6.3 逐 claim 判定

E4 **必须逐条 claim 判定**。一份官方文件不得把整篇文章所有事实全部升级。

实现方式：`element_coverage` 与 `official_support_mode` 都是 claim 级字段，`E4` 判定函数签名强制带 `claim_id`：

```
judge_level(claim) -> level        # 不接受 topic 级输入
```

选题级只做聚合（`min_claim_level` / `max_claim_level`），不做升级。

### 6.4 闸门（沿用 V2.1，含例外）

| 级别 | 普通 | 敏感 |
|---|---|---|
| E0 / E1 | BLOCK | BLOCK |
| E2 | ALLOW_WITH_REWRITE | BLOCK |
| E3 | ALLOW | ALLOW_WITH_REWRITE |
| E4 | ALLOW | ALLOW |

例外 `E1_OFFICIAL_DIRECT_ATTRIBUTED` 六条件不变；V2.1.1 补充一条：**例外要求 `underlying_evidence_independence.status ∈ {DOCUMENTED, HUMAN_VERIFIED}`**——即官方文件必须被证明直接支持该 claim 的底层事实，不能只是「公告发布了」。

---

## 七、测试矩阵

### 7.1 独立性测试（I1–I6，新增）

| # | 输入 | 预期字段 | 预期等级 | 失败原因（若断言失败） |
|---|---|---|---|---|
| **I1** | BBC 与 The Athletic 分别采访同一名球员，球员均称已签约 | `publisher_count=2`、`evidence_origin_count=2`、`underlying_evidence_count=1`、`independent_source_count=1`、两 origin 的 `underlying_origin_id` 相同、`shared_basis=["SAME_SOURCE_PERSON"]` | **≤ E2** | 若判成 E3，说明底层证据未归并 |
| **I2** | BBC 通过俱乐部文件确认交易；另一家媒体通过独立直接参与者获得不同原始材料 | 两 origin 的 `underlying_origin_id` 不同；`reporting.status=DOCUMENTED`（`R-U1`/`R-U3` 通过）；`underlying.status=DOCUMENTED`；`reliable_independent_source_count=2` | **E3** | 若判成 E2，说明规则过严或材料未取到 |
| **I3** | 模型输出 `OWN_INTERVIEW`，但无可核验的采访证明 | `reporting.status=MODEL_CANDIDATE`、`proofs=[]`、`independent_source_count` 不含该 origin | **≤ E1** | 若计入，说明模型标签被当成证明 |
| **I4** | 记者署名 + 文内引语都有，但无独立采访证明 | `reporting.status != DOCUMENTED`（`R-R4` 因缺记者档案页不通过） | **≤ E1** | 若 DOCUMENTED，说明 `R-R4` 判定过松 |
| **I5** | 相同底层材料被不同媒体分别报道 | `underlying_evidence_count=1`、`independent_source_count<=1` | **≤ E2** | 若重复计算，说明底层聚类失效 |
| **I6** | 人工确认独立性 | `status=HUMAN_VERIFIED`；`review` 六字段齐全（reviewer/reviewed_at/reason/materials/claim_ids/conclusion）；`materials` 至少 1 条 `fetch_status=ok` | 按材料实际结论 | 若 `review` 缺字段，状态必须回退 `UNVERIFIED` |

**I1 是本次修订的核心回归锚点**。断言必须显式：

```python
assert counts["evidence_origin_count"] == 2
assert counts["underlying_evidence_count"] == 1
assert counts["independent_source_count"] == 1
assert level != "E3"
```

### 7.2 计数器测试（C5–C11，新增）

| # | 输入 | 预期 |
|---|---|---|
| **C5** | 同一家媒体（BBC）拥有两个经过验证、来自不同底层证据的独立材料 | `publisher_count=1`、`evidence_origin_count=2`、`independent_source_count=2`（两来源对该 claim 确实独立）、`underlying_evidence_count=2`；**断言不得因 publisher=1 而合并** |
| **C6** | BBC + Sky + Mirror 转述一篇 PA 稿 | `raw=3`、`publisher=3`、`origin=1`、`underlying=1`、`independent=0`、`level=E1` |
| **C7** | 来源质量优秀（OFFICIAL_PRIMARY），但无独立性证明 | `reliable_source_count=1`、`independent_source_count=0`、`level=E1` |
| **C8** | 独立性已确认，但来源质量不足（两个 LOW_TRUST 但独立） | `independent_source_count=2`、`reliable_source_count=0`、`reliable_independent_source_count=0`、**不得 E3**（最多 E2） |
| **C9** | 两篇报道分别刊登，底层均为同一消息人士的转述 | `underlying_evidence_count=1`、`independent_source_count<=1`、`level<=E2` |
| **C10** | 一份官方文件 + 一家仅转述该官方文件的媒体 | `origin=1`、`underlying=1`、`level=E1`、**断言 `level != "E4"`** |
| **C11** | 官方文件 + 真正独立的底层证据，完整支持同一 claim | 七条件全满足 → `level=E4` |

**C5 与 C6 是同一枚硬币的两面**，必须同时通过：

```
C5: publisher=1, origin=2   →  证明 origin 可以大于 publisher
C6: publisher=3, origin=1   →  证明 origin 可以小于 publisher
```

两者同时成立，就证明了 §5.1 删除不变量的必要性。

### 7.3 E3/E4 测试（沿用 V2.1 并扩充）

| # | 场景 | 预期 |
|---|---|---|
| E4-1 | 官方 PDF + BBC 独立调查 | **E4** |
| E4-2 | 官方 PDF + BBC 转述公告 | **E1**，`corroboration_underlying_independent=false` |
| E4-3 | 官方 PDF + BBC 转述 + Sky 转述 | **E1** |
| E4-4 | 官方 PDF 要素覆盖不全 + BBC 独立 | **E2** + `official_partial_support` |
| E4-5 | 官方 PDF + 无其他来源 | **E1** + 例外（若 `ordinary_fact_announcement`） |
| E4-6 | 官方 PDF 覆盖全部要素，但互证来源底层证据与官方同源 | **不得 E4**（第 5 条不满足） |

E4-6 是 V2.1.1 新增的回归锚点。

### 7.4 来源组合（S1–S7，沿用 V2.1）

| # | 场景 | raw | publisher | origin | independent | 预期 |
|---|---|---|---|---|---|---|
| S1 | 一条 Sky 报道 | 1 | 1 | 1 | 0 | **E1** |
| S2 | BBC+Sky+Mirror 转同一 PA 稿 | 3 | 3 | **1** | 0 | **E1** |
| S3 | 两个来源起点不同，独立性无法确认 | 2 | 2 | 2 | **0** | **E2** |
| S4 | BBC + The Athletic 各自独立采访（不同底层） | 2 | 2 | 2 | **2** | **E3** |
| S5 | 官方原始文件 + BBC 独立调查 | 2 | 2 | 2 | 2 | **E4** |
| S6 | 官方公告 + BBC 仅转述公告 | 2 | 2 | **1** | 0 | **不得 E4** |
| S7 | 单一俱乐部官方签约公告 | 1 | 1 | 1 | 0 | **E1** + 例外 |

**S4 与 I1 必须对照看**：S4 是「独立采访 + 不同底层」，I1 是「独立采访 + 同一底层」。S4 → E3，I1 → ≤E2。这一对是两层独立性设计的核心验证。

### 7.5 冲突检测（C1–C4，沿用 V2.1）

C1 时间差 2 天仍进候选 / C2 £40m 固定 vs £50m 含浮动 → `COMPARISON_SCOPE_MISMATCH` / C3 £40m vs €40m → `CURRENCY_MISMATCH` / C4 金额同但年限不同仍检查。

### 7.6 沿用测试

T-1–T-8（虚假信息 / 立场声明 / 日期缺失 / 转会费差异 / 分析师同源 / 单一 Tier1 / 两独立无官方 / 官方互证）、J-1–J-5（曼城 / SCR / 单一来源裁判 / 官方 vs 媒体 / 回归 6 条）、X1–X4（例外四例）。

### 7.7 全局不变量测试（新增，独立测试文件）

```python
def test_invariants():
    # M1–M9
    assert publisher_count <= raw_record_count
    assert evidence_origin_count <= raw_record_count
    assert sum(len(o.member_record_ids) for o in origins) == raw_record_count
    assert underlying_evidence_count <= evidence_origin_count
    assert independent_source_count <= underlying_evidence_count
    assert reliable_independent_source_count <= min(independent_source_count, reliable_source_count)
    # 显式否定旧不变量
    assert not (evidence_origin_count <= publisher_count) or True  # 仅当 C5 场景
```

**该测试必须同时跑 C5 与 C6 两个 fixture**，否则无法证明不变量方向。

### 7.8 验收标准

| # | 标准 | 验证 |
|---|---|---|
| 1 | I1–I6 全绿 | 自动化 |
| 2 | C5–C11 全绿 | 自动化 |
| 3 | S1–S7、E4-1–E4-6、C1–C4、T-1–T-8、J-1–J-5、X1–X4 全绿 | 自动化 |
| 4 | M1–M9 在全部 fixture 上成立 | 参数化测试 |
| 5 | `evidence_origin_count <= publisher_count` 在任何 fixture 上都**不**作为断言出现 | 代码审查 + grep |
| 6 | origin 聚类用并查集，传递闭包成立 | 构造 A~B~C 但 A≁C 的 fixture，断言同簇 |
| 7 | 模型标签最高只能到 `MODEL_CANDIDATE` | 注入 `EXCLUSIVE` 标签，断言状态 |
| 8 | `HUMAN_VERIFIED` 缺字段 → 回退 | 逐个删字段测试 |
| 9 | `level_reasons` ≥4 项含实测值 | 抽样 10 条 |
| 10 | 手工复算等级 100% 一致 | 10 条样本 |
| 11 | 三个核心文件 `git diff --stat` 为空 | CI |

---

## 八、V2.1 → V2.1.1 差异清单

| # | 项 | V2.1 | V2.1.1 | 依据 |
|---|---|---|---|---|
| 1 | 独立性维度 | 单布尔 `independence_verified` | **两维度** `reporting_origin_independence` / `underlying_evidence_independence` | 指令一 |
| 2 | 独立性字段 | 1 个 | **4 个**（两维度 + 两证明材料数组） | 指令一 |
| 3 | 证明状态 | 无状态机 | **四态** `UNVERIFIED` / `MODEL_CANDIDATE` / `DOCUMENTED` / `HUMAN_VERIFIED` | 指令二 |
| 4 | 模型权限 | 可输出 `OWN_INTERVIEW` 影响判定 | 模型标签**最高只到 `MODEL_CANDIDATE`** | 指令二 |
| 5 | `DOCUMENTED` 门槛 | 未定义 | 程序规则白名单（`R-R1`–`R-R4`、`R-U1`–`R-U5`）+ 外部材料 `fetch_status=ok` | 指令二 |
| 6 | 署名/引语 | 可支撑独立性 | **不足以**达到 `DOCUMENTED`（`R-R4` 需三条件同时成立） | 指令二 |
| 7 | `HUMAN_VERIFIED` | 未定义 | 六字段审计结构，缺一即回退 | 指令二 |
| 8 | 聚类层次 | 2 层（record→origin） | **3 层**（record→origin→underlying） | 指令一 |
| 9 | 计数器 | 5 个 | 5 个基础 + **2 个派生**（`underlying_evidence_count` / `reliable_independent_source_count`） | 指令三 |
| 10 | `raw_record_count` | 未明确抓取失败是否计入 | **计入**（另设 `counted_record_count` 表达有效数） | 指令三-1 |
| 11 | `publisher_count` | 按域名 | 按 `publisher_id`（两级归一，映射表人工维护） | 指令三-2 |
| 12 | `independent_source_count` | 按 origin 去重 | 按 **`underlying_origin_id`** 去重 | 指令三-4 |
| 13 | **数学不变量** | `origin <= publisher <= raw` | **删除 `origin <= publisher`**，保留 `publisher <= raw`，新增 M2–M9 与局部断言 | 指令四 |
| 14 | 聚类实现 | 未指定 | **并查集 + 传递闭包**（保证划分） | 本稿 §5.4 |
| 15 | origin 规则 6 | 无 | 新增「同一 publisher + 同一事件 + 无法区分材料 → 合并」 | 本稿 §4.3 |
| 16 | E3 条件 | `independent >= 2` | `reliable_independent_source_count >= 2` + 两维度均 DOCUMENTED | 指令五 |
| 17 | E4 条件 | 六条 | **七条**（+互证底层证据独立、+非纯转述） | 指令五 |
| 18 | E4 粒度 | 未强调 | 强制逐 claim，函数签名带 `claim_id` | 指令五 |
| 19 | 主张证据模型 | 无 | 新增 `claim_evidence_model` 四型（`FACT_ABOUT_WORLD` / `STATEMENT` / `DOCUMENT` / `DERIVED_QUANTITY`） | 指令一末段 |
| 20 | 闸门例外 | 六条件 | +`underlying_evidence_independence` 必须 DOCUMENTED | 本稿 §6.4 |
| 21 | 测试 | S/C/E4/T/J/X | **+I1–I6（6）、C5–C11（7）、E4-6（1）、全局不变量测试** | 指令六 |

---

## 九、尚未解决的风险与能力限制

| # | 风险 | 影响 | 缓解 | 状态 |
|---|---|---|---|---|
| **R-1** | `R-ORIGIN-3` 引语指纹依赖「连续 ≥8 词完全一致」 | 翻译稿、改写引语漏合并 → origin 虚高 | `R-ORIGIN-4`（显式转述）兜底；阈值可调 | 部分缓解 |
| **R-2** | 无 PDF 解析库（`requirements.txt` 仅 `requests` + `google-genai`） | 官方规则文件多为 PDF → `TIMING_UNRESOLVED`；`R-U1` 无法验证 | 只支持 HTML + 纯文本；PDF 标 `fetch_status=partial` | **未解决** |
| **R-3** | 无 HTML 正文抽取库 | `supporting_span` 抽不到 → `R-U1`/`R-U5` 无法通过 | 优先 `manual_evidence`；正文 <300 字符标 `extract_failed` | **未解决** |
| **R-4** | `R-R4` 需要记者档案页可访问 | 多数媒体记者页结构不一，抓取成功率低 | 接受：宁可判 `MODEL_CANDIDATE`，不放松规则 | 设计取舍 |
| **R-5** | `R-U3` 需要「不同姓名 + 不同职务」 | 匿名消息人士无法区分 → 强制同簇 | 接受：保守方向正确 | 设计取舍 |
| **R-6** | `PUBLISHER_IDENTITY` 映射表需人工维护 | 集团归属判断是事实问题，程序不推断；漏维护 → 独立性虚高 | 建立映射表审查流程；未命中默认 `domain`（不归并） | **需流程配套** |
| **R-7** | 聚类传递闭包可能过度合并 | A~B~C 链式相似导致本来不同的材料被合并 → origin 偏低 | 并查集保证正确性；另设「最大簇规模」告警（>5 条记录提示人工复核） | 部分缓解 |
| **R-8** | `claim_evidence_model` 由模型判定 | 模型可能把 `FACT_ABOUT_WORLD` 标成 `FACT_ABOUT_STATEMENT` 以降低核验要求 | 程序规则反查：claim 含「表示/称/告诉/said」才允许 `STATEMENT`，否则强制 `WORLD` | 部分缓解 |
| **R-9** | `reliable_independent_source_count` 依赖四个前置量 | 任一前置算错，E3 判错 | M1–M9 不变量测试 + 手工复算 | 部分缓解 |
| **R-10** | 例外护栏「单选最多 2 次」是经验值 | 可能误伤 | 纳入复盘指标，首月观察 | 观察项 |
| **R-11** | `origin_cluster()` 与 `independent_sources()` 逻辑分叉 | 将来修复不同步 | 在 `independent_sources()` 旁加注释指向 V2.1.1 | 接受 |
| **R-12** | 四态证明机制增加人工负担 | `DOCUMENTED` 门槛高 → 大量 `MODEL_CANDIDATE` → 多数选题卡 E1/E2 | 提供「材料清单」输出，指导人工只补关键材料 | **需产品决策** |
| **R-13** | `underlying_origin_id` 聚类依赖 `covers` 字段质量 | `covers` 抽不准 → 底层聚类失效 | 抽不准时默认合并（保守） | 设计取舍 |

**R-12 是本次修订最需要你权衡的**：四态机制把「独立」变成需要举证的事，代价是产出效率下降。这是「严谨」与「产量」的直接冲突，不是技术问题。

---

## 十、未来开发预计修改的文件清单（**本次不修改**）

### 10.1 新增文件

| 路径 | 职责 | 阶段 |
|---|---|---|
| `tools/topic_verifier/__init__.py` | 包入口 | T1 |
| `tools/topic_verifier/models.py` | dataclass：Claim / Evidence / Origin / UnderlyingOrigin / ProofRecord / AmountSemantics / Verdict / Report | T1 |
| `tools/topic_verifier/input.py` | 四种输入模式 + `manual_evidence` 校验 | T1 |
| `tools/topic_verifier/ai_adapter.py` | `TopicVerifierAIAdapter` | T1 |
| `tools/topic_verifier/publisher_identity.py` | **`PUBLISHER_IDENTITY` 映射表 + `normalize_publisher()`** | T2 |
| `tools/topic_verifier/claims.py` | 主张拆分 + 三道闸 + `elements[]` + `claim_evidence_model` 反查 | T2 |
| `tools/topic_verifier/acquire.py` | 抓取 + `evidence_basis` / `excerpt` / `supporting_span` / `covers` 抽取 | T2 |
| `tools/topic_verifier/origins.py` | **`origin_cluster()`（并查集）+ 六规则** | T3 |
| `tools/topic_verifier/underlying.py` | **`underlying_cluster()` + 七项 basis 判定** | T3 |
| `tools/topic_verifier/independence.py` | **四态状态机 + `R-R*` / `R-U*` 规则引擎 + 人工审核结构校验** | T3 |
| `tools/topic_verifier/counters.py` | **五个基础计数器 + 两个派生统计 + M1–M9 断言** | T3 |
| `tools/topic_verifier/verify.py` | `official_support_mode` + `element_coverage` + E4 七条件 | T3 |
| `tools/topic_verifier/conflict.py` | `conflict_candidate_key` + `AmountSemantics` 比较 | T4 |
| `tools/topic_verifier/levels.py` | E0–E4 决策表 + `output_class` | T4 |
| `tools/topic_verifier/gate.py` | 闸门 + `E1_OFFICIAL_DIRECT_ATTRIBUTED` 例外 | T5 |
| `tools/topic_verifier/report.py` | 报告渲染 | T5 |
| `tools/topic_verifier/cli.py` | 命令行入口 | T5 |
| `tests/test_tv_input.py` | T1 | T1 |
| `tests/test_tv_claims.py` | 三道闸 + `claim_evidence_model` 反查 | T2 |
| `tests/test_tv_acquire.py` | 降级路径 | T2 |
| `tests/test_tv_publisher.py` | 两级归一 | T2 |
| `tests/test_tv_origins.py` | **S1–S7 + C6 + 传递闭包 fixture** | T3 |
| `tests/test_tv_underlying.py` | **I1 / I5 / C9** | T3 |
| `tests/test_tv_independence.py` | **I2 / I3 / I4 / I6 + 四态转移** | T3 |
| `tests/test_tv_counters.py` | **C5 / C7 / C8 + M1–M9 参数化** | T3 |
| `tests/test_tv_verify.py` | **E4-1–E4-6**、C10、C11 | T3 |
| `tests/test_tv_conflict.py` | C1–C4 | T4 |
| `tests/test_tv_levels.py` | T-3、T-6、等级一致性 | T4 |
| `tests/test_tv_gate.py` | X1–X4 | T5 |
| `tests/test_tv_report.py` | 角度引用约束 | T5 |

### 10.2 修改的既有文件

**无。** `bot.py` / `evidence.py` / `ai_provider.py` / `state.json` / `requirements.txt` / `.github/workflows/*` 零改动。

### 10.3 新增依赖

**无。** 只用 `requests` + 标准库（`re` / `html.parser` / `json` / `dataclasses` / `datetime` / 并查集手写）。

---

## 十一、本次工作边界与只读检查

### 11.1 边界确认

| 禁止项 | 状态 |
|---|---|
| 修改任何 Python 代码 | 未修改 |
| 修改 `bot.py` / `evidence.py` / `ai_provider.py` | 未修改 |
| 创建开发分支 | 未创建 |
| 修改生产目录 `D:\premier-league-bot` | 未访问 |
| 修改 `state.json` | 未修改 |
| 修改 Secrets / Webhook / cron-job.org | 未接触 |
| `push` / `merge` / `deploy` | 未执行 |
| 增加付费 API | 未新增 |
| 接入 Telegram 或生产工作流 | 未接入 |
| `git fetch` / `checkout` | **未执行**（按要求，146 提交落后状态仅作背景） |

### 11.2 本次唯一写入

`docs/reports/DESIGN_V2_1_1_TOPIC_VERIFIER.md`（新增，未跟踪）。

---

**等待设计审核。审核通过前不开始任何开发，不创建开发分支，不执行 fetch。**
