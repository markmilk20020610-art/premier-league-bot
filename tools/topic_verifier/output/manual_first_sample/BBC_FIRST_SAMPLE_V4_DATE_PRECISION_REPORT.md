# BBC 首条样本 v4 —— 日期精度补充报告

| 项 | 值 |
|---|---|
| 报告生成时间 | 2026-11-11 13:19（本机 +08:00） |
| 开发目录 | `D:\yuewei-intelligence-dev` |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| Python | 3.13.14 |
| 本轮性质 | **日期精度补充样本 + 一次离线人工模式加载验证** |
| 生产目录 `D:\premier-league-bot` | **全程未访问** |

> **v3 是已成功加载的技术基准样本；v4 是日期精度补充样本。**
> 两者均**不代表** URL↔正文绑定已经完成原站级验证。
> 本轮**不声称** T3 全部通过，**不关闭** R-10。

---

## A. 执行边界

| 项 | 实际 |
|---|---|
| 新建文件 | v4 及其核验脚本/结果（全部位于 `manual_first_sample/`） |
| v1 / v2 / v3 | **全部保留，未覆盖**（哈希见 §B.1） |
| 源码 / 测试 / 配置 / 门禁文件 | **未修改**（4 个源文件前后哈希一致，§E.5） |
| HTTP 请求 | **0 次**（进程内 socket 守卫拦截计数 = 0） |
| 外部模型调用 | **0 次**（无 `openai` / `anthropic` 加载） |
| Telegram 推送 | **0 次** |
| T3 完整测试 | 未运行 |
| `git add` / `commit` | 未执行（工作区条目数仍 26） |
| 生产目录 | 未访问 |

---

## B. v4 生成与差异

### B.1 四个版本并存（v1 / v2 / v3 全部未变）

| 版本 | 字节 | 行数 | SHA256 |
|---|---|---|---|
| v1 `bbc_var_20261109_manual.json` | 2,769 | 85 | `0514ea3a4c336b08b56177a8e7e7a27db28d297e5b0851cd2e36ba16e20faa62` |
| v2 `bbc_var_20261109_manual_v2.json` | 2,793 | 85 | `1a02d19e15d43ff0fc9a5cb7d9d91e72b08b42a46cc6a89c5234402ca7bb723f` |
| v3 `bbc_var_20261109_manual_v3.json`（技术基准） | 2,750 | 84 | `73f06689976fe79eafb18f03d5957e9bf3924c9007b8b1ac95a97d2a136dbb70` |
| **v4 `bbc_var_20261109_manual_v4.json`（日期精度补充）** | **2,783** | **85** | **`ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92`** |

### B.2 差异（v3 → v4）恰好新增一行

```diff
--- bbc_var_20261109_manual_v3.json
+++ bbc_var_20261109_manual_v4.json
@@ -9,6 +9,7 @@
     {
       "record_id": "bbc_var_20261109_01",
       "url": "https://www.bbc.co.uk/sport/football/articles/c6n9r93dnr9do",
+      "published": "2026-11-09",
       "fetch_status": "manual_paste",
       "raw_text": "The Key Match Incidents (KMI) Panel, …",
```

- 插入位置：**第 11 行之后**（`sources[0].url` 之后）
- 字节变化：**+33**（`2750 → 2783`）
- 行数变化：**84 → 85**
- **无时分秒**：值严格为 `2026-11-09`，脚本断言 `no_time_component_fabricated: true`
- 结构等价：`json(v4) == json(v3) + sources[0].published`，脚本内断言通过

生成方式为**文本级插入一行**（`make_v4.py`），不重新序列化 JSON，写盘使用独占创建 `'x'`，不可能覆盖既有文件。

---

## C. 静态核验（12 项：9 项要求 + 3 项附加）

执行：`offline_check_v4.py` → `offline_check_v4_result.json`。**12/12 PASS，0 FAIL。**

| # | 要求 | 结果 | 实测 |
|---|---|---|---|
| S1 | v4 JSON 可解析 | PASS | `root=dict`、`schema_version='tv-manual-1'`、2,783 B / 85 行 |
| S2 | 除 `published` 外 v3 与 v4 结构一致 | PASS | `v4 去掉 published == v3` 为 **True**；`sources[0]` 新增键仅 `['published']` |
| S3 | `raw_text` SHA256 不变 | PASS | `9a2fe9ec…cd2c39`，178 字符，**正文逐字节与 v3 相同** |
| S4 | span 及偏移不变 | PASS | span 59 字符、`find=119`、`occurrences=1`、`span_offset=[119,178]`、`evidences[0]` 与 v3 **完全相同** |
| S5 | 三条 Link 不变 | PASS | `links=3`，与 v3 **逐字段相同**，全部 `UNVERIFIED` |
| S6 | V-8 零命中 | PASS | 4 个禁止字段递归扫描 `hits=none` |
| S7 | `published` 被代码正常解析为日期精度 | PASS | `_ISO_PATTERN` 匹配 **True**；`parse_iso_datetime('2026-11-09')` → `2026-11-09T00:00:00+08:00`，`tzinfo=UTC+08:00` |
| S8 | 记录实际归一化结果 | PASS | `normalize_iso_datetime('2026-11-09')` = **`2026-11-09T00:00:00+08:00`** |
| S9 | 记录 v4 文件 SHA256 | PASS | `ef56db43…5d02cd92` |
| S10（附加） | v1 / v2 / v3 未被覆盖 | PASS | 三哈希与既有记录一致 |
| S11（附加） | 全文无残留 `type` 键 | PASS | 键级扫描 `residual=none` |
| S12（附加） | 实体计数与 v3 一致 | PASS | `sources 1 / evidences 1 / claims 1 / elements 3 / links 3` |

---

## D. `published` 的解析与归一化语义

### D.1 解析链路

| 阶段 | 值 |
|---|---|
| 输入原文 | `"2026-11-09"`（**仅日期，无时分秒**） |
| `_ISO_PATTERN`（`models.py:89-92`） | **匹配**（时间段 `(?:[T ]\d{2}:\d{2}…)?` 整体可选） |
| `parse_iso_datetime`（`models.py:145-165`） | `2026-11-09T00:00:00+08:00`，`tzinfo=UTC+08:00` |
| 无时区时的约定（`models.py:163-164`） | `parsed.replace(tzinfo=TZ_CN)` → 按 **`+08:00`** 解释 |
| `normalize_iso_datetime`（`models.py:168-170`） | `2026-11-09T00:00:00+08:00` |
| `Record.published` 实际存值 | **`2026-11-09T00:00:00+08:00`** |

### D.2 必须说清的一点：v4 **不是** v2 时间戳的恢复

| 版本 | 输入 | 归一化结果 | 语义 |
|---|---|---|---|
| v2 | `2026-11-09T00:00:00Z` | `2026-11-09T08:00:00+08:00` | **UTC** 零点（= 北京时间 08:00）——凭空补出的时刻 |
| **v4** | `2026-11-09` | **`2026-11-09T00:00:00+08:00`** | **北京时间**零点，代表「当日，未给出时刻」的代码约定 |

两者相差 **8 小时**。v4 采用的不是 v2 的时间戳，而是「日期 + 代码既定约定时区」。这一区别不影响 V-7（两边都用同一约定解析），但**不得**把 v4 描述成「恢复了 v2 的发布时间」。

---

## E. 运行时加载（唯一一次调用）

执行：`runtime_load_v4.py` → `runtime_load_result_v4.json`。

```python
bundle = load_manual_bundle("…/bbc_var_20261109_manual_v4.json")   # 全程仅此 1 次
```

### E.1 结果

| 项 | 实测 |
|---|---|
| 是否成功返回 `ManualBundle` | **是**（`bundle_type=ManualBundle`，`schema_version='tv-manual-1'`） |
| `rejected_items` | **空**（`rejected_count = 0`） |
| `warnings` | **空**（`warning_count = 0`） |
| 耗时 | **0.048849 s** |
| `graph.stats()` | `record 1 / origin 0 / ue 1 / claim 1 / element 3 / link 3 / relation 0 / proof 0 / conflict 0` |
| `Record.published` 实际值 | **`2026-11-09T00:00:00+08:00`**（输入原文 `2026-11-09`） |
| `topic.as_of` | `2026-11-11T08:00:00+08:00` |
| 三条 link | 全部关联成功，`span_in_record_raw_text = true`、`find = 119`，均 `UNVERIFIED` |
| 目标文件 | `…\manual_first_sample\bbc_var_20261109_manual_v4.json` / `ef56db43…5d02cd92` |
| 分支 / HEAD | `feat/topic-verifier-v22-t2-acquisition` / `f8c0ce44…` |

### E.2 V-7 是否实际执行 —— **实际执行了**

**证据（运行时观测，非静态推断）**：对 `manual_input.parse_iso_datetime` 做进程内观测包装，捕获到 **2 次**调用：

| 序 | `field_name` | 输入 | 输出 |
|---|---|---|---|
| 1 | `as_of` | `2026-11-11T08:00:00+08:00` | `2026-11-11T08:00:00+08:00` |
| 2 | **`$.sources[0].published`** | **`2026-11-09`** | **`2026-11-09T00:00:00+08:00`** |

**为什么这能证明 V-7 执行**：`manual_input.py:505` 是**唯一**以 `…published` 作为 `field_name` 的 `parse_iso_datetime` 调用点，且该行只存在于 `if published and as_of_dt is not None:`（`manual_input.py:503-508`）分支内。记录到这次调用 ⇒ 该分支被进入。

**比较结果**：

```
2026-11-09T00:00:00+08:00  >  2026-11-11T08:00:00+08:00   ->   False
```

→ 未触发 `ManualInputError`，记录被接受。

**V-7 判定：`EXECUTED — PASS（比较通过，未抛错）`。**

> 与 v3 的差别必须记录：v3 **省略** `published`，`if published` 为假，V-7 **从未执行**（v3 报告中已标注不得声称 V-7 通过）。v4 恢复了该字段，V-7 因此**首次被实际执行并通过**。这是 v4 相对 v3 唯一的能力增量。

### E.3 span 校验链（与 v3 一致，未退化）

| 观测点 | 次数 | 结果 |
|---|---|---|
| `manual_input._find_span`（V-1 / V-2） | **4** | 全部 `exact`，每次均带 `offset=[119,178]`（`start==idx` 且 `end==idx+len` 同时成立） |
| `TopicGraph._check_link_span`（G-2） | **6** | 全部 `OK`（`add_link` 3 + `validate()` 3），均携带真实 record 上下文 |
| `TopicGraph.validate()` | **1** | `OK`，0.03 ms |

### E.4 零网络 / 零模型

| 证据 | 值 |
|---|---|
| socket 守卫拦截的连接尝试 | **0** |
| 重型模块加载（`requests`/`httpx`/`urllib3`/`openai`/`anthropic`/`telegram`/`aiohttp`） | **`[]`** |

### E.5 源文件未修改

| 文件 | 调用前 = 调用后 |
|---|---|
| `tools/topic_verifier/models.py` | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` |
| `tools/topic_verifier/manual_input.py` | `4b89ffc805d361cbc00093809e1abf95df4fcd5fc9a0456b78f4eee580edefc3` |
| `tools/topic_verifier/input_handler.py` | `bff0707576eca9fb5cabba044f2e33050372e65017782515cf42ab8859a1d765` |
| `tools/topic_verifier/cli.py` | `5735f7d27d4053a56324116b57b7ba189c0cf895327ae0220332c00d781c36b0` |

`models.py` 仍为 `85280066…`，与各轮基线一致。

---

## F. 判定

| 维度 | 判定 |
|---|---|
| v4 静态核验 | **PASS（12/12）** |
| v4 运行时加载 | **PASS**（成功返回、0 拒绝、0 警告、计数符合预期、3/3 link 关联、span 双校验通过） |
| V-7 执行情况 | **EXECUTED — PASS**（比较 `False`，未抛错） |
| 日期精度支持 | **已验证**（代码接受 `YYYY-MM-DD`，按 `+08:00` 归一化） |

**本轮不构成**：T3 任何验收标准通过、R-10 关闭、URL↔正文绑定已验证、自动模式可用。

---

## G. 仍未覆盖 / 未改变的事项

| 项 | 状态 |
|---|---|
| URL↔正文绑定（原站级验证） | **NOT VERIFIED** —— 零 HTTP，正文为人工粘贴，`Record.url` 与正文的对应关系仍是**声明性**的。v3 与 v4 **都不**改变这一点 |
| R-10.1 的 22 条真实抓取 span | 仍 **0/22** |
| R-10.5 七 publisher 抽样 | 仍 **1/7 覆盖**（仅 `bbc.co.uk`） |
| R-10 总状态 | **`OPEN` / HIGH**（关闭需三条件同时满足） |
| T3 验收 ④（`FACT_ABOUT_STATEMENT` 双单元） | **未覆盖**（v4 仍是单 Claim，`derived_from_claim_id = null`） |
| T3 验收 ②③⑤ | 零实现 |
| T3 验收 ① | 仅单点反证 |
| T3 验收 ⑥ | 仅「不经模型」有实证（`gate.py` 不存在） |
| `fetched_at` | 仍为 `null`（人工模式不抓取） |
| `Element.source_span` | 仍全部 `null`（输入未提供，锚点只在 link 层） |

---

## H. 交付文件与哈希

| 文件 | 字节 | SHA256 |
|---|---|---|
| `bbc_var_20261109_manual_v4.json` | 2,783 | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` |
| `make_v4.py` | 3,876 | `ed08af3ed5fa2d2d2874243910eaa87b240a2b5cc0416f4a206a22a972a49470` |
| `make_v4_result.json` | 1,026 | `1b510bde8819c33fe8f67c3659ee04994bca7e17b7db01de1fe8e184889551c0` |
| `offline_check_v4.py` | 7,610 | `0dc7e52891a9986e4b12e81a50527542677763969a4d35db901ee44cbb9ca357` |
| `offline_check_v4_result.json` | 3,152 | `aa9c374e068a21b1d664682edf82ca61602f79a85b5817eef647567c8c031c64` |
| `runtime_load_v4.py` | 11,115 | `8dcc474cada00a16fc1741d1828d9f49d50fc8d94c31d980faaff0b38ac5da35` |
| `runtime_load_result_v4.json` | 6,982 | `850bb724420a38bfdeac71f8ee32c5a844cfc859efe40980b91b977e2738aeeb` |
| 本报告 | 11,866 | `b13aedc9f964c126814a55dcd6a2ba338b3637c77200bb016836eefa8511fb04`（生成时值；本表填写后报告自身哈希会随之变化，故以交付回执为准） |

对照基准（未改动）：v1 `0514ea3a…0faa62`、v2 `1a02d19e…7bb723f`、v3 `73f06689…36dbb70`。

---

## I. 收尾声明

本轮完成：v4 生成（仅 +1 行日期精度）→ 12 项静态核验（12/12 PASS）→ **一次**运行时加载（PASS，**V-7 首次实际执行并通过**）→ 本报告。

本轮**未**：执行 T3、发送 HTTP、调用外部模型、推送 Telegram、自动抽取 claim、运行 T3 测试套件、修改源码/测试/配置/门禁文件、`git add`/`commit`、访问生产目录。

报告结束。等待负责人进一步授权。
