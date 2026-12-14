# BBC 首条人工模式样本 —— 运行时加载验证报告

| 项 | 值 |
|---|---|
| 报告生成时间 | 2026-11-11 13:14:29（本机 +08:00） |
| 开发目录 | `D:\yuewei-intelligence-dev` |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| Python | 3.13.14 |
| 本轮性质 | **人工输入加载验证**（非完整 T3 执行，非 T3 验收） |
| 生产目录 `D:\premier-league-bot` | **全程未访问** |

> **本报告不构成 T3 通过结论。** 成功加载 `ManualBundle` 只证明「这份人工输入能通过 `manual_input.py` 的确定性校验并构建出合法 `TopicGraph`」，不证明 T3 任何一项验收标准通过。

---

## A. 执行边界与裁决落实

### A.1 六项裁决的落实位置

| # | 负责人裁决 | 落实方式 | 证据 |
|---|---|---|---|
| 1 | 首条样本采用单 Claim | v3 中 `claims` 长度 = 1 | `offline_check_v3_result.json` C10、C06 |
| 2 | 仅用于 R-10.3 / R-10.4 证据回溯验证 | 本报告 §G 逐项映射 | §G |
| 3 | 不声称通过 T3 验收④ | 本报告 §H 显式标注「未覆盖」 | §H |
| 4 | 接受 59 字符 Evidence Span | span 原样保留，未扩写 | C03（`span_chars=59`） |
| 5 | v2 作为候选输入，批准一次受限离线运行时加载验证 | 生成 v3 后调用 `load_manual_bundle` **恰好 1 次** | `runtime_load_result.json` |
| 6 | 不修改任何源码、测试、配置、门禁文件 | 4 个源文件前后哈希逐一相同 | `sources_unmodified: true` |

### A.2 Q6 方向记录（本轮不实施）

负责人已确定：**内容事实单元的 `derived_from_claim_id` 指向陈述事实单元的 `claim_id`**。

本轮**不实施**双单元结构、**不增加** `derived_from_claim_id`、**不修改** `models.py` 的存在性校验。运行时证据：`claim.derived_from_claim_id = null`（§E.4），与「未实施」一致。

### A.3 禁止事项自查

| 禁止项 | 实际 | 证据 |
|---|---|---|
| HTTP 请求 | **0 次** | 进程内 socket 守卫 `net_attempt_count = 0`；`heavy_modules_loaded = []` |
| 外部模型调用 | **0 次** | 同上；`sys.modules` 中无 `openai` / `anthropic` |
| Telegram 推送 | **0 次** | 无 `telegram` 模块加载 |
| 自动 Claim 抽取 | 未执行 | `claim_extractor.py` 在仓库中不存在，未被导入 |
| T3 完整测试套件 | 未运行 | 本轮未调用 `pytest` |
| 生产目录访问 | 未访问 | 全部路径限定在 `D:\yuewei-intelligence-dev` |
| 源码 / 测试修改 | 未修改 | 见 A.4 |
| `git add` / `commit` | 未执行 | 工作区条目数仍为 26（`output/` 被 `.gitignore:247` 忽略） |

### A.4 源文件前后哈希（自证未修改）

| 文件 | 调用前 SHA256 | 调用后 SHA256 | 一致 |
|---|---|---|---|
| `tools/topic_verifier/models.py` | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` | 同左 | ✅ |
| `tools/topic_verifier/manual_input.py` | `4b89ffc805d361cbc00093809e1abf95df4fcd5fc9a0456b78f4eee580edefc3` | 同左 | ✅ |
| `tools/topic_verifier/input_handler.py` | `bff0707576eca9fb5cabba044f2e33050372e65017782515cf42ab8859a1d765` | 同左 | ✅ |
| `tools/topic_verifier/cli.py` | `5735f7d27d4053a56324116b57b7ba189c0cf895327ae0220332c00d781c36b0` | 同左 | ✅ |

`models.py` 的哈希 `85280066…` 与本轮之前各轮记录的基线**完全一致**，说明模型层自 B1-5 以来未被改动。

> **说明**：`runtime_load_v3.py` 在**进程内**对 `manual_input._find_span`、`TopicGraph._check_link_span`、`TopicGraph.validate` 做了观测包装（monkeypatch），用于采集「span 是否真的被校验」的运行时证据。这是运行期内存插桩，**不写盘、不改源文件**，由 A.4 的前后哈希自证。

---

## B. 发布日期精度的只读检查与决策

### B.1 检查结果（全部有代码位置）

| 问题 | 结论 | 代码位置 |
|---|---|---|
| `Record.published` 是否可选？ | **可选**，类型为 `str \| None`，默认 `None` | `models.py:600` |
| 缺省时是否报错？ | **不报错**，仅在真值时归一化 | `models.py:620-623`（`if self.published:`） |
| 人工输入缺省该字段会怎样？ | 直接得到 `None` | `manual_input.py:502`（`str(item["published"]) if item.get("published") else None`） |
| 是否支持**日期精度**（只有 `YYYY-MM-DD`）？ | **支持** | `models.py:89-92` `_ISO_PATTERN` 中时间段整体为可选 `(?:[T ]\d{2}:\d{2}...)?` |
| 日期形式的时区如何解释？ | 按 **`+08:00`** 解释（不是 UTC） | `models.py:163-164`（`if parsed.tzinfo is None: parsed.replace(tzinfo=TZ_CN)`） |
| 是否强制要求完整时间？ | **不强制** | 同上两条 |

`_ISO_PATTERN` 原文（`models.py:89-92`）：

```python
_ISO_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}"
    r"(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?)?$"
)
```

### B.2 决策：省略 `published`

按本轮指令第二节的**第一分支**（「如果 published 可选，创建 v3 输入文件时省略 published」）执行：

- `published` **可选** → 命中第一分支 → **v3 省略该字段**；
- 因此**不虚构任何发布时间**，也没有把「只知道日期」写成 `T00:00:00Z`。

**为什么不改用日期精度（第二分支）**：第二分支只在第一分支不成立时才生效。v2 原值 `2026-11-09T00:00:00Z` 的问题正是**凭空补了一个 UTC 零点时刻**——它既不是来源页面提供的信息，也把「日期」错误地表达成了「UTC 当日零点」。省略字段是零虚构的最小改动。

**仍可选的替代方案（本轮未采用，留给负责人裁决）**：代码**确实支持** `"published": "2026-11-09"`，它会被归一化为 `2026-11-09T00:00:00+08:00`（`+08:00` 零点，语义为「当日，未给出时刻」）。若负责人希望保留「日期」这一已知事实，可授权生成 v4 仅改这一行；本轮**不擅自生成**。

### B.3 省略 `published` 的副作用（必须披露）

| 副作用 | 影响 |
|---|---|
| **V-7 不再被触发** | `manual_input.py:503-508` 的 `as_of ≥ published` 检查仅在 `published` 存在时执行。v3 中 **V-7 未被检验**，不得在后续报告中声称「V-7 已通过」 |
| `Record.published = null` | 下游若有按发布时间排序/时效判断的逻辑，本样本不提供该信息 |
| R-10.4 第 3 项（URL 回溯）不受影响 | 该项依赖 `Record.url`，与 `published` 无关 |

---

## C. v3 文件信息与差异

### C.1 三个版本并存，互不覆盖

| 版本 | 字节 | 行数 | SHA256 |
|---|---|---|---|
| v1 `bbc_var_20261109_manual.json` | 2,769 | 85 | `0514ea3a4c336b08b56177a8e7e7a27db28d297e5b0851cd2e36ba16e20faa62` |
| v2 `bbc_var_20261109_manual_v2.json` | 2,793 | 85 | `1a02d19e15d43ff0fc9a5cb7d9d91e72b08b42a46cc6a89c5234402ca7bb723f` |
| **v3 `bbc_var_20261109_manual_v3.json`** | **2,750** | **84** | **`73f06689976fe79eafb18f03d5957e9bf3924c9007b8b1ac95a97d2a136dbb70`** |

v1、v2 的哈希与本轮之前记录**逐字节一致**（核验项 C13），未被覆盖。

### C.2 差异（v2 → v3）恰好一行

```diff
--- bbc_var_20261109_manual_v2.json
+++ bbc_var_20261109_manual_v3.json
@@ -9,7 +9,6 @@
     {
       "record_id": "bbc_var_20261109_01",
       "url": "https://www.bbc.co.uk/sport/football/articles/c6n9r93dnr9do",
-      "published": "2026-11-09T00:00:00Z",
       "fetch_status": "manual_paste",
```

- 删除行号：**12**
- 字节变化：**-43**（`2793 → 2750`）
- 行数变化：**85 → 84**
- 结构等价：`json(v3) == json(v2) 去掉 sources[0].published`，脚本内断言通过（`structural_equal_to_v2_minus_published: true`）

生成方式为**文本级删除一行**（`make_v3.py`），不重新序列化 JSON，因此差异可逐字节审计；写盘使用独占创建模式 `'x'`，不可能覆盖既有文件。

---

## D. 静态核验（离线，不导入项目代码）

执行脚本：`offline_check_v3.py`；结果：`offline_check_v3_result.json`。

**14 项全部 PASS（0 FAIL）**——本轮指令第三节要求的 11 项 + 3 项差异完整性附加检查。

| # | 检查项 | 结果 | 关键实测值 |
|---|---|---|---|
| C01 | JSON 可解析 | PASS | `root=dict`，`schema_version='tv-manual-1'`，2,750 B / 84 行 |
| C02 | 正文 SHA256 正确 | PASS | 计算值 = 声明值 = `9a2fe9ec…cd2c39`，正文 178 字符 |
| C03 | Evidence Span 精确匹配 | PASS | `find=119`，**出现次数 = 1**，span 59 字符，`raw[119:178] == span` |
| C04 | `span_offset` 仍为 `[119,178]` | PASS | 声明 `[119,178]`，实算 `119 + 59 = 178` |
| C05 | 三个 element 字段名均为 `element_type` | PASS | `['ACTOR','ACTION','OUTCOME']`，无残留 `type` 键 |
| C06 | Claim 仍为 `FACT_ABOUT_STATEMENT` | PASS | 1 个 claim |
| C07 | 三条 Link 引用关系正确 | PASS | claim / element / ue / record 全部存在，span 均为原文子串 |
| C08 | 所有 Link 仍为 `UNVERIFIED` | PASS | `['UNVERIFIED','UNVERIFIED','UNVERIFIED']` |
| C09 | V-8 禁止字段为零 | PASS | 4 个禁止字段递归扫描 `hits=none` |
| C10 | 未增加任何 Claim 或 Evidence | PASS | 计数与 ID 集合与 v2 **完全相同** |
| C11 | 记录 v3 文件 SHA256 | PASS | `73f0668…dbb70` |
| C12 | `published` 已按裁决移除 | PASS | `source_keys` 中无 `published` |
| C13 | v1 / v2 未被覆盖 | PASS | 两哈希与本轮之前记录一致 |
| C14 | 全文无残留 `type` 键 | PASS | 键级递归扫描 `residual=none` |

计数（C10 实测）：

```json
{"sources":1,"evidences":1,"claims":1,"elements":3,"links":3,
 "relations":0,"origins":0,"independence_proofs":0,"conflicts":0}
```

---

## E. 运行时加载核验（唯一一次调用）

执行脚本：`runtime_load_v3.py`；结果：`runtime_load_result.json`。

```python
bundle = load_manual_bundle("…/bbc_var_20261109_manual_v3.json")   # 全程仅此 1 次
```

### E.1 指令第五节 10 项记录要求逐条

| # | 要求 | 实测 |
|---|---|---|
| 1 | `load_manual_bundle` 是否成功返回 | **成功**，返回 `ManualBundle` 实例，耗时 **0.058686 s** |
| 2 | 是否存在 `rejected_items` | **否**，`rejected_count = 0`，`has_rejections = false` |
| 3 | 是否存在 `warnings` | **否**，`warning_count = 0` |
| 4 | `graph.stats()` 实际结果 | 见 E.2 |
| 5 | Claim / Evidence / Record / Link 数量 | Record **1** / UE **1** / Claim **1** / Link **3** |
| 6 | 每条 Link 是否成功关联 | **3/3 成功**，见 E.3 |
| 7 | span 是否经过实际模型校验 | **是**，`_check_link_span` 被调用 **6 次**、`_find_span` **4 次**，见 E.5 |
| 8 | 实际异常类型 / 信息 / 代码位置 | **无异常**（未进入异常分支） |
| 9 | 运行时间、输入路径、SHA256 | 0.058686 s；`…\manual_first_sample\bbc_var_20261109_manual_v3.json`；`73f0668…dbb70` |
| 10 | 当前分支与 HEAD | `feat/topic-verifier-v22-t2-acquisition` / `f8c0ce44…` |

### E.2 `graph.stats()` 实测

```json
{"record_count":1,"origin_count":0,"underlying_evidence_count":1,"claim_count":1,
 "element_count":3,"link_count":3,"relation_count":0,"proof_count":0,"conflict_count":0}
```

`element_count = 3` 来自 `models.py:1591` 对 `claim.required_elements` 的累加。

### E.3 三条 Link 的关联结果（逐条）

| link_id | element_id | claim | ue | record | span 在原文 | `find` 索引 | 状态 |
|---|---|---|---|---|---|---|---|
| `LINK-BBC-001` | `EL-BBC-001`(ACTOR) | `CL-BBC-001` | `UE-BBC-001` | `bbc_var_20261109_01` | ✅ | 119 | `UNVERIFIED` |
| `LINK-BBC-002` | `EL-BBC-002`(ACTION) | 同上 | 同上 | 同上 | ✅ | 119 | `UNVERIFIED` |
| `LINK-BBC-003` | `EL-BBC-003`(OUTCOME) | 同上 | 同上 | 同上 | ✅ | 119 | `UNVERIFIED` |

反向查询一致性（`models.py:1486-1500`）：

```json
{"records_for_evidence": ["bbc_var_20261109_01"],
 "claims_for_evidence":  ["CL-BBC-001"],
 "elements_for_evidence":["EL-BBC-001","EL-BBC-002","EL-BBC-003"],
 "links_for_evidence":   ["LINK-BBC-001","LINK-BBC-002","LINK-BBC-003"],
 "links_for_element": {"EL-BBC-001":["LINK-BBC-001"],
                       "EL-BBC-002":["LINK-BBC-002"],
                       "EL-BBC-003":["LINK-BBC-003"]}}
```

三个要素各自一条 link，**没有出现「一条 link 顶三个要素」的借用**。

### E.4 构建出的对象（关键字段）

| 对象 | 字段 | 实测值 |
|---|---|---|
| topic | `topic_id` | `tp_b2692ea9113fd982` |
| topic | `as_of` | `2026-11-11T08:00:00+08:00`（输入 `2026-11-11T00:00:00Z`，UTC→+08:00 正确换算） |
| Record | `url` | `https://www.bbc.co.uk/sport/football/articles/c6n9r93dnr9do`（**保留 `www.`**） |
| Record | `canonical_url` | `https://bbc.co.uk/sport/football/articles/c6n9r93dnr9do`（**去 `www.`**） |
| Record | `publisher_id` | `bbc.co.uk` |
| Record | `fetch_status` | `manual_paste`，`is_countable = true` |
| Record | `published` | **`null`**（按 §B 裁决） |
| Record | `fetched_at` | `null` |
| Record | `title` | `""`（输入未提供） |
| Record | `raw_text_len` / 哈希 | 178 / `9a2fe9ec…cd2c39`，与输入声明一致 |
| UE | `evidence_text` | 与 span 完全相同（59 字符） |
| UE | `evidence_sha256` | `aa158dcd1f5c531ea731ce7813a5dec6a5239dfbeec3dc609044cdb577c65f3b`（`models.py:690-696` 自算） |
| Claim | `claim_evidence_model` | `FACT_ABOUT_STATEMENT` |
| Claim | `derived_from_claim_id` | **`null`**（Q6 未实施） |
| Claim | `claim_kind` | `null` |
| Element ×3 | `is_material` | 全部 `true`（`FORCED_MATERIAL_TYPES`，`models.py:95`） |
| Element ×3 | `source_span` | **全部 `null`** |

### E.5 span 校验的运行时证据（不是推测）

**第一层：`manual_input._find_span`（V-1 / V-2）被调用 4 次，全部返回 `"exact"`**

| # | span_len | raw_len | 传入 offset | 结果 |
|---|---|---|---|---|
| 1（`_build_ue`） | 59 | 178 | `[119,178]` | `exact` |
| 2（`LINK-BBC-001`） | 59 | 178 | `[119,178]` | `exact` |
| 3（`LINK-BBC-002`） | 59 | 178 | `[119,178]` | `exact` |
| 4（`LINK-BBC-003`） | 59 | 178 | `[119,178]` | `exact` |

`_find_span`（`manual_input.py:154-175`）在给出 `offset` 时**要求 `start == idx` 且 `end == idx + len(span)`**，因此这 4 次 `exact` 同时证明**偏移声明与实际位置一致**，而非只证明「能找到」。

**第二层：`TopicGraph._check_link_span`（G-2）被调用 6 次，全部 `OK`**

- 3 次来自 `add_link`（`models.py:1425`，入图前拦截）；
- 3 次来自 `validate()`（`models.py:1562`，全图复核）；
- 每次均携带真实 `record` 上下文：`record_id = bbc_var_20261109_01`、`raw_len = 178`、`span_in_raw = true`。

**第三层：`TopicGraph.validate()` 被调用 1 次，`OK`，耗时 0.045 ms**（`manual_input.py:392`）。

→ 结论：**span 确实经过了模型层校验，且是「严格子串 + 偏移一致」双重校验，不是只做非空检查。** `ClaimEvidenceLink.__post_init__`（`models.py:805-814`）只保证非空，真正的原文匹配发生在 `add_link` / `validate`，本次两者都实际执行了。

### E.6 零网络 / 零模型的经验性证据

| 证据 | 值 |
|---|---|
| socket 守卫拦截到的连接尝试 | **0**（`net_attempts: []`） |
| 已加载的重型模块（`requests`/`httpx`/`urllib3`/`openai`/`anthropic`/`telegram`/`aiohttp`） | **`[]`** |
| 源文件前后哈希 | 4/4 相同 |

守卫在调用前安装，任何 `socket.connect` / `connect_ex` / `create_connection` 都会被记录并抛 `NETWORK_BLOCKED_BY_RUNTIME_VALIDATION_GUARD`。计数为 0 说明**没有发生任何一次连接尝试**。

---

## F. 判定：PASS（仅限本次运行时加载）

按本轮指令第六节逐条对照：

| PASS 条件 | 实测 | 结论 |
|---|---|---|
| 成功返回 `ManualBundle` | `bundle_type = ManualBundle` | ✅ |
| 没有 `rejected_items` | 0 | ✅ |
| 预期 Record / Evidence / Claim / Link 数量正确 | 1 / 1 / 1 / 3 | ✅ |
| Evidence Span 与 Record 原文关联成功 | 3/3 link 的 span 均在 `raw_text` 中，`find=119` | ✅ |
| 所有 Link 关系正确 | 3/3 通过 claim→element→ue→record 全链校验 | ✅ |
| 无意外警告或数据丢失 | `warnings = []`，计数与静态核验一致 | ✅ |

**判定：PASS —— 仅指「本次受限人工输入加载验证通过」。**

明确不属于本次 PASS 的范围：

- 不等于 T3 任何一项验收标准通过；
- 不等于 R-10 可关闭；
- 不等于自动模式可用（`ai_adapter.py` 仍不存在，`DEEPSEEK_API_KEY` 仍 UNSET）；
- 不等于 T2 的 22 条真实抓取 span 已回溯（§G.3）。

---

## G. R-10.3 / R-10.4 是否具备继续验证的条件

### G.1 R-10.3（`T3_START_GATE…md:331-335`）

> **T3 第一条真实 claim 必须执行实际的 span 回溯验证。** 必须发生在首条 `ElementEvidenceLink` 建立时。

**当前状态：机制已就位并已实际执行，但「真实」二字的认定权在负责人。**

| 判据 | 状态 | 依据 |
|---|---|---|
| 存在一条 claim + 一条 ue + 三条 link | ✅ | E.2 |
| link 建立时执行了 span 回溯 | ✅ | E.5（`_check_link_span` 6 次，含 `add_link` 阶段 3 次） |
| 该 claim 的正文来自**真实抓取** | ❌ **NOT VERIFIED** | 正文为人工粘贴（`fetch_status = manual_paste`），本轮**零 HTTP**，无法证明该 URL 确实返回该正文 |

→ **具备继续验证的条件**（结构层已完全打通），但 R-10.3 的「真实」要素需负责人书面认定：人工提供的正文是否可作为「真实 claim」的载体。

### G.2 R-10.4 五项逐条（`T3_START_GATE…md:337-345`）

| # | 要求 | 本样本状态 | 说明 |
|---|---|---|---|
| 1 | span 是**去标签后原始正文**中的**连续子字符串** | **PARTIAL** | 已由模型强校验（`span in raw_text` 且偏移一致）。但本样本 `raw_text` 是 **178 字符的人工片段**，不是「去标签后的完整抓取正文」，因此只证明校验器工作，**未证明抽取器产出的 span 在完整正文中可回溯**（R-10.1 的 22 条仍为 0/22） |
| 2 | span 可关联到正确的原始记录 | **PARTIAL** | 单记录样本，`record_id` 全链一致（E.3）。但「该记录确实是产出该 span 的那一条」依赖人工声明，**无独立来源可核** |
| 3 | 可回溯到**原始 URL** | **NOT VERIFIED** | `Record.url` 完整保留 `https://www.bbc.co.uk/…`，链路字段无缺失；但**未发任何请求**，「该 URL 返回该正文」未被验证。人工模式下 URL↔正文 的绑定是**声明性的** |
| 4 | 正文 / 记录 / claim 三者关联无错位 | **PASS（单样本）** | 单记录、单 claim、三 link 各挂一要素，反向查询一一对应（E.3）。**注意**：单样本只能证明「无错位」，不能证明「能发现错位」 |
| 5 | 不足/失败样本不得伪造成功 | **未被检验** | 本样本无 `extract_partial` / `fetch_blocked` / `PARSER_UNAVAILABLE` 情形 |

**结论**：R-10.4 的第 1、2 项取得「校验器层面」的实证，第 4 项在单样本范围内成立；**第 3 项是人工模式的固有盲区**（无 HTTP 即无法验证 URL↔正文绑定），第 5 项未涉及。

### G.3 必须保持的区分

| 说法 | 是否成立 |
|---|---|
| 「首条人工样本的 span 已通过模型的严格子串 + 偏移校验」 | ✅ 成立（E.5） |
| 「R-10.1 的 22 条真实抓取 span 已回溯」 | ❌ **不成立**，仍为 **0/22** |
| 「R-10.5 七 publisher 抽样已 MATCH」 | ❌ **不成立**，仍为 **1/7 覆盖、0/7 真实正文回溯** |
| 「R-10 可以关闭」 | ❌ **不成立**（关闭需三条件同时满足，`T3_START_GATE…md:383`） |

R-10.5 七字段中，本样本只能提供 4 项：`publisher = bbc.co.uk`、`url`、`record_id = bbc_var_20261109_01`、`raw_text_sha256 = 9a2fe9ec…cd2c39`；`span` 已具备（59 字符），`match_result` 可填 `MATCH`（但**仅限人工正文**，不等同 R-10.5 口径），`failure_reason = —`。**其余 6 个 publisher 仍为空白。**

### G.4 R-10.5 的 `publisher` 字段取值提醒

人工模式的 `publisher_id` 由 `manual_input.py:510` 的 `normalize_publisher_id(url)` 产生（T1 实现），**不查询 T2 的 Publisher Registry**。本样本得到 `bbc.co.uk`，与 `publisher_registry.publisher_id_for()` 的结果恰好相同——但这是**巧合相等**，不能据此声称「人工模式已接入 Registry」。若后续 publisher 的规范 ID 与 host 不一致，两者会分叉。

---

## H. T3 验收覆盖情况（必须显式标注未覆盖项）

T3 六项验收标准原文见 `IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md:782`。

| # | 验收标准 | 本轮状态 | 说明 |
|---|---|---|---|
| ① | 编造 span 100% 丢弃 | **未覆盖（仅单点反证）** | 人工模式的 V-1 会拒绝非子串 span，但这是**单点**，未做 100% 统计；且 `claim_extractor.py` 不存在，无「编造 span」的产出方可供检验 |
| ② | 模糊限定词 100% 降级为 `inference` | **零实现** | 无降级逻辑、无测试 |
| ③ | `ACTION`/`AMOUNT`/`TERM` 必须各有独立要素 | **零实现** | 本样本三个要素**恰好**各自一条 link，属人工构造，非程序强制 |
| ④ | **`FACT_ABOUT_STATEMENT` 100% 拆为两个单元，且两单元无等级赋值边** | **未覆盖（负责人已裁决不声称通过）** | 本样本为**单 Claim**；`derived_from_claim_id = null`；`models.py:1514-1583` 的 `validate()` 不校验该字段；`tests/` 中 `FACT_ABOUT_STATEMENT` 与 `derived_from_claim_id` 均 **0 命中**；`gate.py` 不存在，无「等级赋值边」可校验 |
| ⑤ | 无 key 时 `claims=[]` + `claim_split_degraded=true` | **零实现** | 人工模式不经过该分支；`claim_extractor.py` 不存在 |
| ⑥ | 人工模式 claim 不经模型，直接进入校验 | **部分有证据** | 「不经模型」有实证（`heavy_modules_loaded=[]`、`net_attempts=0`）；「进入校验」只有 `manual_input` 的确定性校验（V-1~V-10 + `graph.validate()`），**定级/闸门校验器（`gate.py`）不存在**，故 ⑥ 不能判通过 |

**特别声明**：本轮**不构成** T3 验收④ 的任何证据，也不构成 ①②③⑤ 的通过证据。

---

## I. 观察项与待负责人裁决事项

### I.1 观察项（不影响本次 PASS，但需登记）

| # | 观察 | 依据 | 影响 |
|---|---|---|---|
| O-1 | `canonical_url` 与 `topic.source_url` 会**去掉 `www.`** | `input_handler.py:86-88` 委托 `evidence.py:200-201`（`if host.startswith("www."): host = host[4:]`） | 后续若用 `canonical_url` 与冻结 URL 清单比对会不一致；`Record.url` 保留原样，回溯应以 `Record.url` 为准 |
| O-2 | 三个 Element 的 `source_span` 全为 `null` | 输入未提供 `source_span` / `claim_origin_span`（`manual_input.py:657-664`） | 要素级原文锚点缺失，锚点只在 link 层；若 T3 后续要求要素级回溯，需补 |
| O-3 | `Record.title` 为空字符串 | 输入 `sources[0]` 未提供 `title` | R-10.5 不要求该字段，无影响；但若做标题指纹去重需补 |
| O-4 | `published` 缺失导致 **V-7 未执行** | `manual_input.py:503` | 后续报告不得声称「V-7 通过」 |
| O-5 | `topic.as_of` 由 `2026-11-11T00:00:00Z` 归一化为 `2026-11-11T08:00:00+08:00` | `models.py:168-170` | 时区换算正确，属预期行为 |

### I.2 待裁决事项

| # | 事项 | 需裁决内容 |
|---|---|---|
| D-1 | v3 是否作为正式首条输入 | 已通过 14 项静态核验 + 一次运行时加载 PASS；请确认是否据此进入 R-10.3/R-10.4 的正式留证 |
| D-2 | R-10.3「真实 claim」的认定口径 | 人工粘贴正文（零 HTTP）能否满足「真实 claim 必须实测」；若不能，需授权一次**真实抓取**（会突破本轮零 HTTP 边界） |
| D-3 | R-10.4 第 3 项（URL↔正文绑定）如何取证 | 人工模式无 HTTP，无法证明该 URL 返回该正文。可选：① 接受人工声明并记为已知限制；② 授权一次真实抓取 |
| D-4 | 是否保留发布日期 | 若希望保留「2026-11-09」这一已知事实，可授权 v4 使用日期精度（`"published": "2026-11-09"`，代码支持）；本轮按第一分支省略 |
| D-5 | R-10.5 其余 6 个 publisher 的真实正文由谁提供 | 本样本仅覆盖 `bbc` 1/7 |
| D-6 | 是否补 `derived_from_claim_id` 存在性校验 | 当前可指向不存在的 claim（`models.py:1514-1583` 不检查），属 T3/T4 代码范围，本轮未改 |

---

## J. 交付文件清单与哈希

| 文件 | 字节 | SHA256 |
|---|---|---|
| `bbc_var_20261109_manual_v3.json` | 2,750 | `73f06689976fe79eafb18f03d5957e9bf3924c9007b8b1ac95a97d2a136dbb70` |
| `make_v3.py` | 3,606 | `4d2e75c999939934219672a677507524c443665eca491d7a934a2b9a2c70b410` |
| `make_v3_result.json` | 930 | `a68be65ee90747539128568127aaac7d32382a73c2f110304ca389275dd7ff9a` |
| `offline_check_v3.py` | 8,962 | `3380d84c9f34a3f64bcca96d261f0c523ff0c8771d9867138b12c95d0f957f40` |
| `offline_check_v3_result.json` | 3,564 | `b07e5740d84c803fa843d40225ea6a9e3b659e5b732ce1d4f17f5f1e641c2057` |
| `runtime_load_v3.py` | 12,674 | `75aef7fbf18ddeb3ef804f84ace494469339c4d072337b746326ab6fd7d90239` |
| `runtime_load_result.json` | 8,969 | `e560699eb9fda12e884eb8c6ff366589a21ce0eb5f1849180753cfba7cfe8629` |
| 本报告 | — | 见交付回执（报告不内嵌自身哈希） |

v1（`0514ea3a…`）与 v2（`1a02d19e…`）**未改动**。

---

## K. 收尾声明

本轮完成：published 精度只读检查 → 生成 v3 → 14 项静态核验（14/14 PASS）→ **一次**受限运行时加载（PASS）→ 本报告。

本轮**未**：执行 T3、调用 `load_manual_bundle` 之外的人工输入入口、发送 HTTP、调用外部模型、推送 Telegram、自动抽取 claim、运行 T3 测试套件、修改源码/测试/配置/门禁文件、`git add`/`commit`、访问生产目录。

**成功加载不等于 T3 通过；本次 PASS 仅覆盖「人工输入运行时加载」这一件事。**

报告结束。等待负责人对 §I.2 的 D-1 ~ D-6 作出裁决。
