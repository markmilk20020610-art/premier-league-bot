# T2 抽取能力实测基线报告

| 项 | 值 |
|---|---|
| 文档编号 | T2-EXTRACTION-BASELINE |
| 对应阶段 | **T2　证据获取与 HTML/PDF 抽取验证** |
| 对应验收项 | `IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` 第 766 行第 **⑧** 项：「实测结果写入 `docs/reports/T2_EXTRACTION_BASELINE.md`（含每个 URL 的判定）」 |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| 基线 HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 本报告生成时的 HTTP 请求数 | **0** |
| 数据来源 | 第一轮 / 第二轮 / 第三轮实测原始 JSON 与实测报告（全部为既有文件） |
| 生成日期 | 2026-11-11 |
| 审查状态 | **待负责人审查** |

---

## 1. 报告目的与验收范围

### 1.1 目的

本报告是 T2 阶段验收标准第 ⑧ 项要求的交付物。计划第 770 行对此有加重表述：

> 「这一阶段的产出不只是代码，还包括一份实测基线报告。**没有数据支撑的「能抽」不算通过。**」

因此本报告的职责不是"说明代码已写完"，而是**逐条列出每个真实 URL 的实测结果与判定**，使"能抽"这一结论可被复核。

### 1.2 验收范围

本报告覆盖 T2 的三类实测对象：

| 类别 | 验收项 | 样本量 | 门槛 |
|---|---|---|---|
| 新闻 HTML | **E-1** | 20 | ≥16 通过（80%） |
| 官方 HTML | **E-2** | 5 | ≥4 通过（80%） |
| PDF | **E-7R / E-8R** | 5 | **5/5**（不得下调） |
| JS 渲染页（独立） | **E-6 / E-6R** | 1 | 恰好 `extract_partial` |
| 登录墙页 | **E-5** | 目标 2 | 2 个（当前 0 个） |

同时汇总 E-3 / E-4 / E-9 / E-10 的证据层级。

### 1.3 本报告不覆盖的内容

- 不覆盖 T3 的 claim 抽取与证据关联。
- 不覆盖 T4 的来源关系与独立性证明。
- 不覆盖 T5 的定级、T6 的报告输出。
- 不新增任何网络请求。

---

## 2. 测试轮次与执行边界

### 2.1 三轮实测的定位

| 轮次 | 时间（GMT+8） | 基础请求 | 重试 | 实际请求 | 覆盖 | 在统计中的地位 |
|---|---|---|---|---|---|---|
| **第一轮** | 2026-11-11 08:21:34.408445–08:23:57.181984 | 29 | **1**（B-02） | **30** | A 20 + B 5 + C 3 + JS 1 | **历史留档**。A 组样本后被替换，C 组用于跨轮次一致性验证 |
| **第二轮** | 2026-11-11 09:08–09:09 | 26 | **1**（B-02） | **27** | A 20 + B 5 + JS 1 | **E-1 / E-2 / E-6 / E-6R 的权威依据** |
| **第三轮** | 2026-11-11 09:41:15–09:41:29 | 5 | **0** | **5** | C 5 | **E-7R / E-8R 的权威依据** |
| **合计** | — | **60** | **2** | **62** | — | — |

> 第一轮报告原文：「HTTP GET 总数：30 次（计划 29 次 + B-02 人工重试 1 次）」。

### 2.2 为何第二轮取代第一轮作为 E-1 依据

第一轮 A 组含 3 条付费墙候选（A-14 / A-15 / A-16，均为 `reuters.com`，实测 HTTP **401**）与 1 条 The Times 样本（A-17）。按负责人裁决：

- A-14 / A-15 / A-16 替换为 N-1 / N-2 / N-3（正常公开新闻页）；
- A-17 改为 P-1（The Athletic，登录墙候选）；
- A-19 The Athletic 移出 E-1 样本。

第二轮按新样本集重跑全部 20 条，故 **E-1 以第二轮为准**。第一轮 A 组数据保留于 §3.4，仅作历史留档，**不重复计数**。

### 2.3 执行边界（三轮均遵守）

| 边界 | 状态 |
|---|---|
| 只读 HTTP GET | ✅ |
| 未设代理、未改 UA、未伪装浏览器 | ✅ |
| 单批 ≤ `MAX_REQUESTS_PER_TOPIC=16` | ✅ |
| 响应体上限 `MAX_RESPONSE_BYTES=2097152`（2 MiB） | ✅ 未修改 |
| 未保存完整第三方正文 | ✅ 仅保留 ≤200 字符调试片段 |
| 未执行 T3 | ✅ |

### 2.4 本报告生成的边界（本轮）

| 边界 | 状态 |
|---|---|
| HTTP 请求 | **0 次** |
| 测试执行 | **0 次** |
| 网络驱动执行 | **0 次** |
| 修改源码 / 测试 / 配置 / 冻结 URL | **否** |
| 修改既有报告 / 原始 JSON | **否** |
| 创建 Git commit | **否** |
| 访问 `D:\premier-league-bot` | **否** |

---

## 3. 样本总览

### 3.1 现行权威样本集（31 条）

| 组别 | 编号范围 | 数量 | 类型 | 权威轮次 |
|---|---|---|---|---|
| A（新闻） | A-01 ~ A-20 | **20** | 新闻 HTML | 第二轮 |
| B（官方） | B-01 ~ B-05 | **5** | 官方 HTML | 第二轮 |
| JS（独立） | A-JS-01 | **1** | JS 渲染页 | 第二轮 |
| C（PDF） | C-01 / C-03 / C-04 / C-06 / C-07 | **5** | PDF | 第三轮 |
| **合计** | — | **31** | — | — |

**去重声明**：

- C-01 / C-03 / C-04 在第一轮与第三轮**各测一次**。本报告**只计一次**，以第三轮为权威，第一轮数据仅用于跨轮次一致性验证（§7.4）。
- A 组在第一轮与第二轮**各测一次**。本报告**只计一次**，以第二轮为权威（§3.4）。
- A-JS-01 在第一轮与第二轮**各测一次**。以第二轮为权威；第一轮结论已由负责人裁决更正（见 §6.3）。
- **不得把同一 URL 的多轮测试结果当作多个独立样本计数。** 31 条为**唯一 URL 数**。

### 3.2 字段覆盖矩阵（17 字段 → 表格位置）

| # | 字段 | 所在表 |
|---|---|---|
| 1 | Sample ID | 表 A、表 B |
| 2 | URL | 表 B |
| 3 | Publisher | 表 B |
| 4 | Sample Type | 表 B |
| 5 | Test Round | 表 B |
| 6 | HTTP Status | 表 A |
| 7 | Body Bytes | 表 A |
| 8 | Extracted Characters | 表 A |
| 9 | Paragraph Count | 表 A |
| 10 | Fetch Outcome Status | 表 A |
| 11 | Record Fetch Status | 表 A |
| 12 | ExtractionGate.passed | 表 A |
| 13 | Truncation | 表 A |
| 14 | Retry Count | 表 A |
| 15 | Final Verdict | 表 A |
| 16 | Evidence Source | 表 B |
| 17 | Notes | 表 B |

> 每个样本组的「表 A（状态表）」与「表 B（来源表）」以 **Sample ID** 关联，两表合起来构成该样本的完整 17 字段记录。拆表原因：URL 字段过长，单表 17 列会导致状态列不可读。

### 3.3 三类证据强度

| 标记 | 含义 | 可否作为"通过"依据 |
|---|---|---|
| **【实测】** | 真实 HTTP GET 产生，记录在原始 JSON 中 | ✅ |
| **【单测】** | 离线单元测试，用内存构造的 HTML/PDF 字节驱动 | ✅ 但只证明规则正确，**不证明真实站点可达** |
| **【推导】** | 由已有记录计算得出 | ⚠️ 必须标注推导过程 |

### 3.4 跨轮次对照（A 组，第一轮 vs 第二轮）

| Sample ID | URL 是否相同 | 第一轮 HTTP / 状态 / 字节 | 第二轮 HTTP / 记录状态 / 字节 | 字节差 | 说明 |
|---|---|---|---|---|---|
| A-01 | 相同 | 200 / `ok` / 405,721 | 200 / `ok` / 405,721 | 0 | 完全一致 |
| A-02 | 相同 | 200 / `ok` / 481,151 | 200 / `ok` / 481,126 | −25 | 动态内容 |
| A-03 | 相同 | 200 / `ok` / 448,496 | 200 / `ok` / 448,447 | −49 | 动态内容 |
| A-04 | 相同 | 200 / `ok` / 439,259 | 200 / `ok` / 439,333 | +74 | 动态内容 |
| A-05 | 相同 | 200 / `ok` / 477,960 | 200 / `ok` / 477,960 | 0 | 完全一致 |
| A-06 | 相同 | 200 / `ok` / 375,377 | 200 / `ok` / 375,171 | −206 | 动态内容 |
| A-07 | 相同 | 200 / `ok` / 343,787 | 200 / `ok` / 343,787 | 0 | 完全一致 |
| A-08 | 相同 | 200 / `ok` / 288,082 | 200 / `ok` / 288,082 | 0 | 完全一致 |
| A-09 | 相同 | 200 / `ok` / 311,014 | 200 / `ok` / 311,014 | 0 | 完全一致 |
| A-10 | 相同 | 200 / `ok` / 136,843 | 200 / `ok` / 136,620 | −223 | 动态内容 |
| A-11 | 相同 | 200 / `ok` / 132,800 | 200 / `ok` / 132,841 | +41 | 动态内容 |
| A-12 | 相同 | 200 / `ok` / 302,871 | 200 / `ok` / 302,871 | 0 | 完全一致 |
| A-13 | 相同 | 200 / `ok` / 303,748 | 200 / `ok` / 303,748 | 0 | 完全一致 |
| **A-14** | **不同** | **401 / `fetch_blocked` / 0**（reuters.com） | 200 / `ok` / 234,561（standard.co.uk） | — | **样本被替换**（N-1） |
| **A-15** | **不同** | **401 / `fetch_blocked` / 0**（reuters.com） | 200 / `ok` / 237,025（standard.co.uk） | — | **样本被替换**（N-2） |
| **A-16** | **不同** | **401 / `fetch_blocked` / 0**（reuters.com） | 200 / `ok` / 492,248（bbc.com） | — | **样本被替换**（N-3） |
| **A-17** | **不同** | 200 / `ok` / 265,541（thetimes.com） | **403 / `fetch_blocked` / 0**（nytimes.com） | — | **样本被替换**为 P-1（登录墙候选） |
| **A-18** | **相同** | **200 / `ok` / 264,815** | **200 / `extract_partial` / 264,815** | **0** | **同一 URL、同一字节数，状态不同——见下方说明** |
| A-19 | 相同 | 200 / `ok` / 237,455 | 200 / `ok` / 237,478 | +23 | 动态内容 |
| A-20 | 相同 | 200 / `ok` / 772,011 | 200 / `ok` / 772,007 | −4 | 动态内容 |

**A-18 的状态差异必须解释清楚（不得视为矛盾）**：

| 轮次 | 记录字段 | 值 | 字段语义 |
|---|---|---|---|
| 第一轮 | `status` | **`ok`** | **传输层**（`FetchOutcome.status`） |
| 第二轮 | `record_fetch_status` | **`extract_partial`** | **入库层**（`Record.fetch_status`） |

两轮响应体字节数**完全相同（264,815）**，说明抓到的内容一致。差异纯粹来自**字段语义不同**：第一轮记录的是 `fetch()` 的传输层结果，第二轮额外记录了 `to_record()` 的入库层结果。`to_record()` 会把「`ok` + 正文 <300 字符」降级为 `extract_partial`，而该页正文实测仅 50 字符。

**故最终统计采用第二轮**（它同时提供两层状态）。第一轮的 `ok` **不得**被解读为"该页抽取成功"。

### 3.5 第一轮字符数与段落数的可得性

第一轮原始 JSON 的**记录顶层**不含 `char_count` / `paragraph_count` / `gate_passed`，三个字段记录在 `extraction` 子对象内：

- 第一轮 5 份 JSON 共 **29** 条记录，**29/29** 条均含 `extraction` 子对象；
- 其中 **26/29** 条在 `extraction` 内含上述三个字段；
- 未含的 **3** 条为 **C-01 / C-03 / C-04**，其 `extraction = {"skipped": "pdf_no_parser", "reason": "pdf"}` —— 因无 PDF 解析器而**合理缺失**，不是记录缺陷。

第一轮记录的顶层字段集为（共 **20** 个，**含 `extraction`**）：
`id` / `requested_url` / `final_url` / `status` / `http_status` / `content_type` / `mime` / `charset` / `content_length` / `body_len` / `sha256` / `truncated` / `redirects` / `detected_format` / `elapsed_ms` / `error_kind` / `error_detail` / `fetched_at` / `extraction` / `retry_allowed`。

第一轮**报告**（`B1-6_PARTIAL_NETWORK_TEST_REPORT.md`）表格中的字符数与段落数，经逐条比对，与上述 `extraction.char_count` / `extraction.paragraph_count` **完全一致**，属对原始 JSON 的忠实转录，不是无源数据。

**处理方式**：本报告仍不引用第一轮报告的字符数，一律标 `N/A`，理由改为：**两轮 A 组不是同一批样本** —— 两轮同为 20 条且编号一一对应（A-01 ~ A-20），但其中 **4 条 URL 已更换**：**A-14、A-15**（`reuters.com` → `standard.co.uk`）、**A-16**（`reuters.com` → `bbc.com`）、**A-17**（`thetimes.com` → `nytimes.com/athletic/…`）；其余 **16 条 URL 完全相同**。故两轮字符数不是同一批样本的重复测量，**混用会引入不可比性**；且 E-1 以第二轮为准，第一轮数值对结论无影响。这是基于**样本可比性**的保守取舍，**不是**「数据不可得」，也**不以**两轮抽取口径是否一致为前提。

---

## 4. 新闻 HTML 逐条结果（E-1，20 条）

### 4.1 表 A：状态与判定

| ID | HTTP | Bytes | Chars | Paras | Outcome | Record | Gate | Trunc | Retry | Final Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| A-01 | 200 | 405,721 | 2,866 | 17 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-02 | 200 | 481,126 | 6,590 | 46 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-03 | 200 | 448,447 | 4,922 | 39 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-04 | 200 | 439,333 | 5,561 | 40 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-05 | 200 | 477,960 | 5,054 | 15 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-06 | 200 | 375,171 | 9,283 | 11 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-07 | 200 | 343,787 | 10,109 | 21 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-08 | 200 | 288,082 | 1,554 | 9 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-09 | 200 | 311,014 | 4,360 | 31 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-10 | 200 | 136,620 | 1,559 | 9 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-11 | 200 | 132,841 | 5,183 | 18 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-12 | 200 | 302,871 | 4,536 | 37 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-13 | 200 | 303,748 | 5,766 | 17 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-14 | 200 | 234,561 | 1,527 | 9 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-15 | 200 | 237,025 | 1,578 | 13 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-16 | 200 | 492,248 | 9,927 | 63 | `ok` | `ok` | True | False | 0 | **PASS** |
| **A-17** | **403** | **0** | **0** | **0** | **`fetch_blocked`** | **`fetch_blocked`** | **False** | False | 0 | **FAIL** |
| **A-18** | **200** | 264,815 | **50** | **1** | **`ok`** | **`extract_partial`** | **False** | False | 0 | **FAIL** |
| A-19 | 200 | 237,478 | 1,724 | 14 | `ok` | `ok` | True | False | 0 | **PASS** |
| A-20 | 200 | 772,007 | 3,518 | 21 | `ok` | `ok` | True | False | 0 | **PASS** |

### 4.2 表 B：URL、发布者与证据来源

| ID | URL | Publisher | Sample Type | Test Round | Evidence Source | Notes |
|---|---|---|---|---|---|---|
| A-01 | `https://www.bbc.com/sport/football/articles/c98rzr51rlvpo` | `bbc.co.uk` | 新闻 HTML | 第二轮 | `B1-6_round2_raw/b1_6_round2_a1.json` | 三条「成功」定义全满足 |
| A-02 | `https://www.bbc.com/sport/football/articles/c6n9r93dnr9do` | `bbc.co.uk` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-03 | `https://www.bbc.com/sport/football/articles/c91463n3mlzlo` | `bbc.co.uk` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-04 | `https://www.bbc.com/sport/football/articles/c39wz9llg255o` | `bbc.co.uk` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-05 | `https://www.theguardian.com/football/2026/nov/08/brighton-brentford-premier-league-match-report` | `theguardian.com` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-06 | `https://www.theguardian.com/football/2026/nov/09/premier-league-10-talking-points-weekend-action` | `theguardian.com` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-07 | `https://www.theguardian.com/football/2026/oct/30/manchester-city-financial-charges-guilty-marc-guehi-premier-league` | `theguardian.com` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-08 | `https://www.skysports.com/football/news/13610387/tom-brady-leaves-birmingham-nfl-legend-and-minority-owner-makes-shock-departure-after-three-years` | `skysports.com` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-09 | `https://www.skysports.com/football/news/13610315/michael-carrick-future-man-utd-will-not-rush-decision-over-head-coachs-tenure-despite-dropping-into-relegation-zone` | `skysports.com` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-10 | `https://www.espn.com/soccer/story/_/id/50435016/chelsea-staff-fantasy-premier-league-leaks` | `espn.com` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-11 | `https://www.espn.com/soccer/story/_/id/50430907/manchester-united-transfers-carrick-premier-league-ratcliffe` | `espn.com` | 新闻 HTML | 第二轮 | `B1-6_round2_raw/b1_6_round2_a2.json` | 同上 |
| A-12 | `https://www.independent.co.uk/sport/football/manchester-united-michael-carrick-ratcliffe-glazers-b3081820.html` | `independent.co.uk` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-13 | `https://www.independent.co.uk/sport/football/man-united-aston-villa-premier-league-result-report-b3081320.html` | `independent.co.uk` | 新闻 HTML | 第二轮 | 同上 | 同上 |
| A-14 | `https://www.standard.co.uk/sport/football/why-conte-will-not-man-utd-manager-pochettino-b1304385.html` | `standard.co.uk` | 新闻 HTML | 第二轮 | 同上 | 替换候选 **N-1** 生效 |
| A-15 | `https://www.standard.co.uk/sport/football/arsenal-fc-injury-ceedach-oneill-b1304262.html` | `standard.co.uk` | 新闻 HTML | 第二轮 | 同上 | 替换候选 **N-2** 生效 |
| A-16 | `https://www.bbc.com/sport/football/articles/c8wy9yzyzxnko` | `bbc.co.uk` | 新闻 HTML | 第二轮 | 同上 | 替换候选 **N-3** 生效 |
| **A-17** | `https://www.nytimes.com/athletic/7768165/2026/11/09/michael-carrick-sacked-manchester-united/` | `nytimes.com` | 新闻 HTML（兼登录墙候选 P-1） | 第二轮 | 同上 | **403，0 字节，`no_body`**。不可证明登录墙；**无有效 span** |
| **A-18** | `https://www.thetimes.com/sport/football/article/tom-brady-quits-birmingham-city-sky-bet-championship-pmgzm2dw6` | `thetimes.com` | 新闻 HTML | 第二轮 | 同上 | **200 但 50 字符/1 段** → `to_record()` 降级 `extract_partial`。**无有效 span** |
| A-19 | `https://www.standard.co.uk/sport/football/brentford-fc-thiago-red-card-verdict-appeal-b1304371.html` | `standard.co.uk` | 新闻 HTML | 第二轮 | 同上 | 三条「成功」定义全满足 |
| A-20 | `https://www.dailymail.com/sport/football/article-16279641/Michael-Carrick-sack-Man-United-Mauricio-Pochettino.html` | `dailymail.com` | 新闻 HTML | 第二轮 | 同上 | 同上 |

### 4.3 统计

| 指标 | 值 |
|---|---|
| 分母（固定，不得调整） | **20** |
| PASS | **18** |
| FAIL | **2**（A-17、A-18） |
| 通过率 | **90.0%** |
| 门槛 | ≥16（80%） |
| **E-1 判定** | ✅ **PASS** |

### 4.4 发布者覆盖

**【推导】** 由 `publisher_id` 字段统计，共 **9 个**：`bbc.co.uk`(5)、`standard.co.uk`(3)、`theguardian.com`(3)、`skysports.com`(2)、`espn.com`(2)、`independent.co.uk`(2)、`nytimes.com`(1)、`thetimes.com`(1)、`dailymail.com`(1)。

计划 §4.2 要求「覆盖至少 6 个不同 publisher」，实测 9 个，**超出要求**。

### 4.5 A-17 与 A-18 的处置（不得改写为 T3 缺陷）

| 样本 | 事实 | 在 E-1 中的地位 | 在 T3 中应如何对待 |
|---|---|---|---|
| A-17 | HTTP 403，0 字节，无正文 | 计为 **E-1 失败** | **不得生成 `supporting_evidence_span`** |
| A-18 | HTTP 200，50 字符 / 1 段，`extract_partial` | 计为 **E-1 失败** | **不得生成 `supporting_evidence_span`** |

**明确禁止**：不得把 A-17 / A-18 "无 span"这一事实，反过来写成"T3 的 claim-span 逻辑存在缺陷"。这两条在 T2 阶段**已经按规则计为失败**，T3 对其不产出证据是**正确的预期行为**，不是 T3 的 bug。

---

## 5. 官方 HTML 逐条结果（E-2，5 条）

### 5.1 表 A：状态与判定

| ID | HTTP | Bytes | Chars | Paras | Outcome | Record | Gate | Trunc | Retry | Final Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| B-01 | 200 | 100,192 | 6,283 | 32 | `ok` | `ok` | True | False | 0 | **PASS** |
| B-02 | 200 | 184,524 | 5,343 | 15 | `ok` | `ok` | True | False | **1** | **PASS** |
| B-03 | 200 | 230,666 | 2,921 | 12 | `ok` | `ok` | True | False | 0 | **PASS** |
| B-04 | 200 | 79,771 | 5,934 | 20 | `ok` | `ok` | True | False | 0 | **PASS** |
| **B-05** | **202** | **0** | **0** | **0** | **`fetch_blocked`** | **`fetch_blocked`** | **False** | False | 0 | **FAIL** |

> B-02 的数值为**重试后**的生效结果。首次尝试见 §5.3。

### 5.2 表 B：URL、发布者与证据来源

| ID | URL | Publisher | Sample Type | Test Round | Evidence Source | Notes |
|---|---|---|---|---|---|---|
| B-01 | `https://www.premierleague.com/en/news/4674118/premier-league-sets-football-principles-for-202627-season` | `premierleague.com` | 官方 HTML | 第二轮 | `B1-6_round2_raw/b1_6_round2_b.json` | 联赛官方公告 |
| B-02 | `http://www.thefa.com/news/2026/nov/05/the-fa-and-wsl-football-announce-landmark-acl-research-project` | `thefa.com` | 官方 HTML | 第二轮 | 同上 | **首次 `timeout_read`，重试成功**；`http://` → `https://`（301） |
| B-03 | `https://www.arsenal.com/news/the-numbers-behind-our-joint-best-start-in-140-years-adCnY5m121Av` | `arsenal.com` | 官方 HTML | 第二轮 | 同上 | 俱乐部官网 |
| B-04 | `https://www.gov.uk/government/news/five-non-executive-directors-appointed-to-the-independent-football-regulator` | **`unknown:gov.uk`** | 官方 HTML | 第二轮 | 同上 | **fail-closed**：`.gov.uk` 为裸二级后缀，注册表拒绝归类 |
| B-05 | `https://www.judiciary.uk/judgments/national-crime-agency-v-the-football-association-premier-league-limited/` | `judiciary.uk` | 官方 HTML | 第二轮 | 同上 | **HTTP 202 → `http_error` fallback**，0 字节 |

### 5.3 B-02 重试记录（两次结果均保留）

| 尝试 | HTTP | Bytes | Chars | Paras | Record | 耗时 | `error_kind` |
|---|---|---|---|---|---|---|---|
| 第 1 次 | **None** | 0 | 0 | 0 | `timeout` | **15,523 ms** | `timeout_read` |
| 第 2 次 | 200 | 184,524 | 5,343 | 15 | `ok` | **1,737 ms** | — |

首次错误原文：`ReadTimeout: HTTPSConnectionPool(host='www.thefa.com', port=443): Read timed out. (read timeout=15.0)`

重试依据：属「瞬时网络错误」，符合"每样本最多重试一次、间隔 2 秒"的授权。原始 JSON 同时保留顶层（首次）与 `retry` 子对象（重试），**未覆盖**。

**判定生效值的取法（复核者必读）**：顶层 `retried` 字段的语义是「**本记录本身是否是一次重试**」，**不是**「本记录是否发生过重试」。B-02 顶层 `retried = false` 且同时存在 `retry` 子对象（其内部 `retried = true`、`record_fetch_status = ok`、`http_status = 200`）。**判定生效值必须以 `retry` 子对象为准**；若以顶层 `retried` 为开关聚合，会取到顶层 `timeout` 记录，得出 **E-2 = 3/5 = 60%** 的错误结论。

### 5.4 统计

| 指标 | 值 |
|---|---|
| 分母 | **5** |
| PASS | **4** |
| FAIL | **1**（B-05） |
| 通过率 | **80.0%** |
| 门槛 | ≥4（80%） |
| **E-2 判定** | ✅ **PASS**（**恰好压线，无冗余**） |

### 5.5 B-04 与 B-05 的处置

**B-04（`unknown:gov.uk`）**：

- `.gov.uk` 属裸二级后缀（`bare_second_level_suffix`）→ 注册表拒绝归类 → `Publisher ID = unknown:gov.uk`。
- `qualifies_as_reliable = False`，但 `ExtractionGate.passed = True`。
- **E-2 判定以 gate 为准，故 B-04 计入通过。**
- **不得擅自补写发布者身份**（例如推断为"英国政府"或"IFR"）。`unknown:gov.uk` 就是正确结果，与验收标准第 ⑦ 项（`sport.example.co.za` → `unknown:*`）是同一套 fail-closed 逻辑。

**B-05（HTTP 202）**：

- HTTP 202（Accepted）本应有响应体，实际 0 字节。
- `_status_for_http()` 只覆盖 403 / 404 / 5xx / 4xx / 3xx，**无 202 分支**，兜底返回 `FETCH_BLOCKED` / `http_error`。
- 离线确认：**201 / 202 / 204 / 206 全部 → `http_error`**，202 不是特例。
- 负责人已裁决 **方案 B：不修改代码，仅文档记录**（详见 `T3_START_GATE_AND_KNOWN_LIMITATIONS.md` N-1）。

---

## 6. JS 页面实测结果（E-6 / E-6R，1 条）

### 6.1 表 A：状态与判定

| ID | HTTP | Bytes | Chars | Paras | Outcome | Record | Gate | Trunc | Retry | Final Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| A-JS-01 | 200 | 86,752 | **0** | **0** | **`ok`** | **`extract_partial`** | False | False | 0 | **E-6 PASS / E-6R PASS** |

### 6.2 表 B：URL、发布者与证据来源

| ID | URL | Publisher | Sample Type | Test Round | Evidence Source | Notes |
|---|---|---|---|---|---|---|
| A-JS-01 | `https://www.premierleague.com/en/match/2645292/manchester-united-vs-aston-villa/overview` | `premierleague.com` | JS 渲染页 | 第二轮 | `B1-6_round2_raw/b1_6_round2_js.json` | `extraction_reason = no_container`；**独立样本，不计入 E-1 的 20 条** |

### 6.3 判据与结论

| 验收项 | 判据 | 实测 | 结论 |
|---|---|---|---|
| **E-6** | 判为 `extract_partial`，不谎报 `ok` | `record_fetch_status = extract_partial` | ✅ **PASS** |
| **E-6R** | 不为 `ok` | `extract_partial ≠ ok` | ✅ **PASS** |

**关键观察**：`fetch_outcome_status = ok`（传输层成功），`record_fetch_status = extract_partial`（入库层降级）。**只看传输层会得出"E-6 失败"的错误结论。**

### 6.4 结论的准确表述（不得扩大）

系统能够识别：**静态 HTML 中没有可抽取正文容器**（`no_container`），并且**没有谎报 `ok`**。

**不得声称已经验证该页面一定由客户端 JavaScript 渲染。**

本次实测只能证明**静态 HTML 未提取到正文**，不能证明该页面的具体渲染机制。二者的区别：

| 已证明 | 未证明 |
|---|---|
| 抓到了 86,752 字节 HTML | 该页正文是否由 JS 动态注入 |
| 抽取器找不到正文容器 | 禁用 JS 后页面是否仍无正文 |
| 系统未谎报 `ok` | 具体渲染技术栈 |

### 6.5 第一轮结论的更正记录

第一轮报告曾将 A-JS-01 判为 FAIL（因读错了层级：用 `FetchOutcome.status=ok` 判 FAIL）。按负责人裁决，**第一轮应判 PASS**，更正依据记录在第二轮文件中，第一轮实测报告**未修改**（保留原始记录）。

---

## 7. PDF 逐条结果（E-7R / E-8R，5 条）

### 7.1 表 A：状态与判定

> **Extracted Characters 与 Paragraph Count 一律为 `N/A`** —— 本机无 PDF 解析器，从未产生正文。不得将未解析的 PDF 写成"正文为空的解析成功"。

| ID | HTTP | Bytes | Chars | Paras | Outcome | Record | Gate | Trunc | Retry | Final Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| C-01 | 200 | 1,866,772 | **N/A** | **N/A** | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | **N/A** | False | 0 | **PASS** |
| C-03 | 200 | 1,747,464 | **N/A** | **N/A** | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | **N/A** | False | 0 | **PASS** |
| C-04 | 200 | 229,581 | **N/A** | **N/A** | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | **N/A** | False | 0 | **PASS** |
| C-06 | 200 | 277,686 | **N/A** | **N/A** | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | **N/A** | False | 0 | **PASS** |
| C-07 | 200 | 83,851 | **N/A** | **N/A** | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | **N/A** | False | 0 | **PASS** |

> `ExtractionGate.passed` 标 `N/A`：该门槛用于 HTML 正文质量判定，PDF 通路不产生正文，故不适用。**不得把 `N/A` 读作 True 或 False。**

### 7.2 表 B：URL、格式识别与证据来源

| ID | URL | Publisher | Sample Type | Test Round | Evidence Source | Notes |
|---|---|---|---|---|---|---|
| C-01 | `https://resources.premierleague.pulselive.com/premierleague/document/2026/08/04/ed027f9c-8d75-4693-adc2-89342cbb09c5/Handbook_2026-27_PL-Youth-Rules_Digital.pdf` | Premier League | PDF | 第三轮 | `B1-6_round3_raw/b1_6_round3_c.json` | 标注 1.9 MB / 实测 1,866,772 B（一致）；距 2 MiB 上限余量仅 **10.99%**（余量 230,380 B ÷ 上限 2,097,152 B） |
| C-03 | `https://find-and-update.company-information.service.gov.uk/company/00035668/filing-history/MzUwNzg0MzI1NmFkaXF6a2N4/document?format=pdf&download=0` | Companies House | PDF | 第三轮 | 同上 | **2 跳重定向 → S3 预签名 URL（已脱敏）**；URL **不以 `.pdf` 结尾**，只能靠 `Content-Type` + magic 判定 |
| C-04 | `https://www.judiciary.uk/wp-content/uploads/2025/01/DKH-Retail-and-others-v-City-Football-Group-Ltd-21.11.24.pdf` | Judiciary of England and Wales | PDF | 第三轮 | 同上 | 与 B-05 **同域**；B-05 的 `/judgments/` 返回 202，但静态 PDF 路径返回 **200** |
| C-06 | `https://resources.premierleague.pulselive.com/premierleague/document/2026/02/19/7e5b96f2-050b-4a22-8dc5-bf0811692cad/Code-of-Conduct-for-Gambling-Related-Agreements-in-Football.pdf` | Premier League | PDF | 第三轮 | 同上 | 标注 279 KB / 实测 277,686 B（一致） |
| C-07 | `https://resources.premierleague.com/premierleague/document/2021/08/27/ff0e0706-b63c-4c27-aafe-94faeaa1d759/PL-Commitment-re.-abusive-and-discriminatory-conduct-August-2021-.pdf` | Premier League | PDF | 第三轮 | 同上 | 标注 **0.8 MB** / 实测 **83,851 B**，**相差约 9.5 倍**；以实测为准 |

### 7.3 表 C：格式与完整性字段（第三轮原始 JSON 直取）

| ID | Content-Type | PDF magic | `first_bytes_hex` | Truncated | `detected_format` | `content_length` | `content_length == body_bytes` | SHA256 |
|---|---|---|---|---|---|---|---|---|
| C-01 | `application/pdf` | ✅ `%PDF-` | `255044462d312e37` | False | `pdf` | 1,866,772 | ✅ | `173ad1d4ce98c8554a0387299e19d94dedcac8268ffba95811275a2867f404da` |
| C-03 | `application/pdf` | ✅ `%PDF-` | `25504446…` | False | `pdf` | 1,747,464 | ✅ | `0512da803aef88fc431d42259d4b58850d82bb858b802e977d4a8dc019c5ef82` |
| C-04 | `application/pdf` | ✅ `%PDF-` | `25504446…` | False | `pdf` | 229,581 | ✅ | `f758d6c44070e59f86793f683e51eee8a0c1298bd48ec25848047b3fd0ea2377` |
| C-06 | `application/pdf` | ✅ `%PDF-` | `25504446…` | False | `pdf` | 277,686 | ✅ | `04ac15ea69c217dc7bf27781601f278bdf6aef3cd123f34602b713f0621f656e` |
| C-07 | `application/pdf` | ✅ `%PDF-` | `25504446…` | False | `pdf` | 83,851 | ✅ | `709310ed66b56ecb912b12500c0a02ea94ebfaf1adc575153fed378627c091cc` |

`255044462d312e37` 解码为 ASCII `%PDF-1.7`。

**截断判定**：`_detect_format()` 只看 `body[:1024]` 的 magic 或 `mime`，**不检查 `Content-Length` 与实际字节数是否相等**。因此**截断的 PDF 仍会被判为 `pdf` → 仍返回 `PARSER_UNAVAILABLE` → 可能被误认为"通过"**。第三轮驱动为此设置独立否决闸门（`truncated` 优先级最高）。本轮 5 份**全部 `truncated=False`**，且 `content_length == body_bytes` 五份全等，该风险未发生。

### 7.4 跨轮次一致性（C-01 / C-03 / C-04）

| ID | 第一轮 HTTP | 第一轮字节 | 第三轮 HTTP | 第三轮字节 | 字节一致 | 第一轮 SHA256 | 第三轮 SHA256 | 哈希一致 |
|---|---|---|---|---|---|---|---|---|
| C-01 | 200 | 1,866,772 | 200 | 1,866,772 | ✅ | `173ad1d4…` | `173ad1d4…` | ✅ |
| C-03 | 200 | 1,747,464 | 200 | 1,747,464 | ✅ | `0512da80…` | `0512da80…` | ✅ |
| C-04 | 200 | 229,581 | 200 | 229,581 | ✅ | `f758d6c4…` | `f758d6c4…` | ✅ |

**【推导】** 结论：文件内容在两轮之间未变，采集器行为**确定性可复现**。

**计数声明**：这 3 条在两轮中各测一次，本报告**只计一次**（以第三轮为准）。

### 7.5 统计与结论

| 指标 | 值 |
|---|---|
| 分母 | **5** |
| PASS | **5** |
| FAIL | **0** |
| 截断 | **0** |
| 非 PDF magic | **0** |
| 状态错误 | **0** |
| 门槛 | **5/5**（不得下调） |
| **E-7R** | ✅ **PASS** |
| **E-8R** | ✅ **PASS**（五项元数据齐备：`url` / `content_type` / `content_length` / `sha256` / `detected_format`） |

**必须写清的三点**：

1. 5/5 真实 PDF 响应均被正确记录为 `PARSER_UNAVAILABLE`。
2. 这证明系统**正确识别了当前不支持的 PDF 解析状态**。
3. **这不代表自动 PDF 解析能力已经实现。**

**后续所有报告必须保留**：`capability_limited: ["pdf_parsing"]`

**人工粘贴入口**：已实现（`tools/topic_verifier/manual_paste.py`），并有规则级测试（`tests/topic_verifier/test_manual_paste.py`），详见 §9 的 E-9。

### 7.6 未测样本

| ID | 状态 | 原因 |
|---|---|---|
| C-02（IFR SCR PDF） | **NOT RECORDED** | GAP，负责人裁决保留缺口 |
| C-05（IFR PDF） | **NOT RECORDED** | GAP，负责人裁决保留缺口 |

**不参与任何统计，不得从其他样本推算其字段。**

---

## 8. E-5：登录墙样本（独立列出，BLOCKED）

### 8.1 判据原文

`IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` 第 1084 行（全项目唯一出处）：

```
| E-5 | 登录墙页（2 个） | 判为 `fetch_blocked`，**不计入失败**（预期失败） |
```

### 8.2 最终状态

> ## **`BLOCKED — 0/2 valid login-wall samples`**

### 8.3 候选清单与判定

| 候选 | URL | HTTP | Bytes | 能否计入 E-5 | 原因 |
|---|---|---|---|---|---|
| P-1 | `https://www.nytimes.com/athletic/7768165/2026/11/09/michael-carrick-sacked-manchester-united/` | **403** | 0 | ❌ **不能** | **403 无法区分付费墙与反爬**，不能计为有效登录墙样本 |
| P-2 | — | — | — | ❌ 不存在 | **GAP**，未找到合格候选 |
| The Sun | — | — | — | ❌ **禁止** | 裁决 5 明令禁止作替代样本 |
| Telegraph | — | — | — | ❌ **禁止** | 裁决 5 明令禁止作替代样本 |
| A-18（The Times） | `https://www.thetimes.com/sport/football/article/tom-brady-quits-birmingham-city-sky-bet-championship-pmgzm2dw6` | 200 | 264,815 | ❌ **不能** | **HTTP 200 + 50 字符**，不能充当已确认登录墙样本 |

### 8.4 机制已验证 ≠ 样本验证完成

| 层面 | 状态 | 证据 |
|---|---|---|
| **机制**：`403 → fetch_blocked` | ✅ **已验证** | 规则级：`test_acquisition.py:142` `test_403_is_fetch_blocked`（docstring 标注「D-6：登录墙 / 反爬 → fetch_blocked」）<br>源码级：`acquisition.py:365-383`<br>样本级：**A-17 实测 403 → `fetch_blocked`** |
| **样本**：2 个真实登录墙页 | ⛔ **0 / 2** | 无合格样本 |

**「机制验证」不等于「两个真实登录墙样本验证完成」。**

### 8.5 第一轮历史记录（不计入 E-5）

第一轮 A-14 / A-15 / A-16 三条 `reuters.com` 样本实测 **HTTP 401** → `fetch_blocked`。后按裁决替换为正常新闻页 N-1 / N-2 / N-3，故这 3 条**不属于** E-5 有效样本，也不计入 E-1。

### 8.6 硬性禁止

| # | 禁止 |
|---|---|
| 1 | **不得将 E-5 改写为 PASS** |
| 2 | **不得把要求从 2 个下调为 1 个或 0 个** |
| 3 | **不得用普通 403、反爬响应或短正文冒充登录墙证据** |
| 4 | **不得用 The Sun / Telegraph 顶替** |
| 5 | **不得用 A-17 的 403 补记为通过** |

### 8.7 与 T2 硬停止条件的关系

E-5 **不属于**当前明文 T2 硬停止条件。T2 停止条件（计划第 716-723 行）只有两条：HTML 未达 80% → T3 不得开始；PDF 无解析能力 → **不停止**。

---

## 9. E-1 至 E-10 状态汇总

| # | 验收项 | 门槛 | 实测 | 结论 | 证据层级 |
|---|---|---|---|---|---|
| **E-1** | 20 个真实新闻页 ≥16 通过 | 20 | **18 / 20 = 90%** | ✅ **PASS** | 【实测】第二轮 |
| **E-2** | 5 个官方页 ≥4 通过 | 5 | **4 / 5 = 80%** | ✅ **PASS** | 【实测】第二轮 |
| **E-3** | 单页正文 ≥500 字符且 ≥3 段 | 单页 | 4 用例全 OK | ✅ **PASS** | **【单测】** `test_extraction_gate.py:43-70` |
| **E-4** | ≥80 字符片段可回溯为去标签原文子串 | 单页 | 2 用例全 OK | ✅ **PASS** | **【单测】** `test_extraction_gate.py:72-96` |
| **E-5** | 2 个真实登录墙样本判 `fetch_blocked` | 2 | **0 / 2** | ⛔ **BLOCKED** | 【实测】样本供给缺口（机制另证） |
| **E-6** | JS 页恰好 `extract_partial` | 1 | `extract_partial` | ✅ **PASS** | 【实测】A-JS-01 |
| **E-6R** | JS 页不为 `ok` | 1 | `extract_partial ≠ ok` | ✅ **PASS** | 【实测】A-JS-01 |
| **E-7** | 5 类官方 PDF 全部 `PARSER_UNAVAILABLE` 且无正文 | 5 | 2 用例全 OK | ✅ **PASS** | **【单测】** `test_extraction_gate.py:155-177` |
| **E-7R** | E-7 的真实网络版 | 5 | **5 / 5** | ✅ **PASS** | 【实测】第三轮 |
| **E-8** | PDF 记录含 5 项元数据 | 5 项 | 2 用例全 OK | ✅ **PASS** | **【单测】** `test_extraction_gate.py:179-196` |
| **E-8R** | E-8 的真实网络版 | 5 | **5 / 5** | ✅ **PASS** | 【实测】第三轮 |
| **E-9** | PDF 人工粘贴入口 | 可接收原文+页码+条款 | `manual_paste.py` 已实现 | ✅ **PASS** | **【单测】** `test_manual_paste.py` |
| **E-10** | 报告含 `capability_limited: ["pdf_parsing"]` | 含该字段 | `manual_paste.py:472-483` 已实现并断言 | 🟡 **部分完成** | **【单测】**；**`report.py` 归 T6** |

### 9.1 证据层级声明（防止规则级冒充样本级）

| 项目 | 证据性质 | 必须注明的边界 |
|---|---|---|
| **E-3** | **规则级单元测试** | 用内存构造的 HTML 驱动；**未在真实站点逐条验证 500 字符 / 3 段** |
| **E-4** | **规则级单元测试** | 用内存构造的 HTML 驱动；**未在 22 条真实通过样本上做 span 回溯比对** |
| **E-9** | 实现 + 规则级单元测试 | 未做端到端真实 PDF 粘贴演练 |
| **E-10** | **部分完成** | `manual_paste.py` 侧已实现；**`report.py` 属 T6，T2 未完整验收** |
| **E-7 / E-8** | 规则级单元测试 | 断言使用内存构造的 PDF 字节；**真实响应体上未逐份重跑抽取器** |

**不得把以上任何一项描述成"真实网络测试"。**

### 9.2 统计

- 13 项中 **11 项 PASS** + **1 项部分完成**（E-10）+ **1 项 BLOCKED**（E-5）= **13**。
- 有**样本级实测**支撑的：E-1、E-2、E-6、E-6R、E-7R、E-8R（6 项）。
- 仅有**规则级单测**支撑的：E-3、E-4、E-7、E-8、E-9、E-10（6 项）。
- 缺口：E-5。

---

## 10. 异常样本和限制说明

### 10.1 异常样本清单

| 样本 | 异常 | 处置 | 是否影响统计 |
|---|---|---|---|
| **A-17** | HTTP 403，0 字节 | 计为 E-1 失败；不生成 span | 是（E-1 分母内） |
| **A-18** | HTTP 200 但 50 字符 / 1 段 | 降级 `extract_partial`；计为 E-1 失败；不生成 span | 是（E-1 分母内） |
| **B-02** | 首次 `timeout_read` 15,523 ms | 重试 1 次成功；两次结果均保留 | 否（重试后 PASS） |
| **B-04** | `unknown:gov.uk` | fail-closed，保持 UNKNOWN | 否（gate=True，计入通过） |
| **B-05** | HTTP 202，0 字节 | `http_error` fallback；计为 E-2 失败 | 是（E-2 分母内） |
| **A-JS-01** | 200 但 0 字符，`no_container` | `extract_partial`；E-6/E-6R 通过 | 否（独立样本） |
| **C-07** | 标注 0.8 MB / 实测 83,851 B（差约 9.5 倍） | 以实测为准 | 否（各项 PASS） |
| **C-03** | 重定向含 AWS 预签名参数 | 本报告已脱敏；原始 JSON 未改 | 否 |

### 10.2 C-03 敏感信息处理（已脱敏）

C-03 经 **2 跳重定向**落到 AWS S3 预签名 URL，原始参数含：

- `X-Amz-Credential`（AWS STS 临时访问密钥 ID）
- `X-Amz-Security-Token`（约 1.4 KB 长临时令牌）
- `X-Amz-Signature`（签名）
- `X-Amz-Expires=60`（60 秒有效期）

**本报告的处理**：

| 载体 | 处理 |
|---|---|
| 本报告正文 | ✅ **已脱敏**——§7.2 只记录**请求入口 URL**（`find-and-update...`），**未复制任何 `X-Amz-*` 参数值** |
| 原始 JSON | ⚠️ **保留完整未改**（修改会破坏证据链与文件哈希） |

**外传任何含该 JSON 的材料前，必须先脱敏 `redirects` 与 `final_url` 字段。**

### 10.3 已知限制（如实披露）

| # | 限制 | 说明 | 影响 |
|---|---|---|---|
| 1 | **span 未在真实正文上逐条回溯** | `meets_span=True` 只说明抽取器"定位到了"≥80 字符片段，**未把该片段与去标签原文做子串比对**（E-4 语义，只在离线单测做过） | **潜在高风险**。原始 JSON 未存响应体，**无法事后重放**。22 条通过样本（E-1 18 + E-2 4）均未验证 |
| 2 | **JS 依赖未证实** | 只证明静态 HTML 未提取到正文，未证明必须靠 JS 渲染 | 不影响 E-6 判定 |
| 3 | **标注体积 ≠ 实测体积** | C-07 相差约 9.5 倍 | 不影响判定，但**不得用页面标注值替代实测** |
| 4 | **单次采集** | 每条 URL 只采一次（B-02 重试除外），未做时间序列 | 本报告是**时间点快照**（2026-11-11） |
| 5 | **E-1/E-2/E-5 不在测试套件内** | 无 `def test_e1/e2/e5`；`slow`+`network` 标记未实现；`run_tv.py --include-network` 是空开关 | 常规回归**不会**覆盖这三项 |
| 6 | **手工驱动位于仓库外** | `D:\tmp\`，不受版本控制 | 复现性与版本管理存在局限 |
| 7 | **`ai_adapter.py` 不存在** | T1 计划交付物缺失，T3 自动模式依赖它 | 见 `T3_START_GATE_AND_KNOWN_LIMITATIONS.md` |

### 10.4 `run_tv.py --include-network` 的实证

`tests/topic_verifier/run_tv.py:66-68`：

```python
if not args.include_network:
    print("（网络测试未启用；T1 不包含网络用例）")
```

**只打印一行提示，不设任何环境变量，不影响测试发现与执行。** 加与不加，跑的用例完全相同。

---

## 11. 证据文件清单与 SHA256

### 11.1 原始 JSON（10 份，全部存在且可读）

| # | 文件 | 轮次 | 样本组 | 大小 | SHA256 |
|---|---|---|---|---|---|
| 1 | `tools/topic_verifier/output/B1-6_partial_test_raw/b1_6_a1.json` | 第一轮 | A 新闻（A-01~A-10） | 14,380 B | `040d565bd585617c22c61a0418961696f15254d10574015c0c538d268774cfa8` |
| 2 | `.../b1_6_a2.json` | 第一轮 | A 新闻（A-11~A-20） | 14,211 B | `6803394b88d4b02709823e1b53c1480ca72168292b79d343407802aba3548f4d` |
| 3 | `.../b1_6_b.json` | 第一轮 | B 官方 | 8,576 B | `da4971f1d8bf22d69e07508b542ea22e30c895b3acbdff20a5e1523a31d83817` |
| 4 | `.../b1_6_c.json` | 第一轮 | C PDF（3 份） | 7,068 B | `16b1b4393b2cebae774ab7f938623c4b434cd770740faff14b5dd1308e5f2400` |
| 5 | `.../b1_6_js.json` | 第一轮 | JS | 1,641 B | `75e73d8a28771cdcdf99c13f8cc2e8962beee6bf70998d8444c37c73b8708cfa` |
| 6 | `.../B1-6_round2_raw/b1_6_round2_a1.json` | **第二轮** | **A 新闻（权威）** | 16,374 B | `01515edaa310e99728e848f7aee62601bfb94f01165883f4893e453ce02c87de` |
| 7 | `.../b1_6_round2_a2.json` | **第二轮** | **A 新闻（权威）** | 16,060 B | `88fb513fcb75d38b10dec9c18da62482ea7d0d1391f178dda2fb3ecbcb622f04` |
| 8 | `.../b1_6_round2_b.json` | **第二轮** | **B 官方（权威）** | 9,817 B | `1fa487249cfa1262d2106046af13f752915faf2a1e08743b7ebfce5685114ed4` |
| 9 | `.../b1_6_round2_js.json` | **第二轮** | **JS（权威）** | 2,561 B | `ea2396181d788a563bb5cb4e3503bb1ef1b15d4ac393b5b9bfb128374a0da83c` |
| 10 | `.../B1-6_round3_raw/b1_6_round3_c.json` | **第三轮** | **C PDF（权威，5 份）** | 12,335 B | `42bc33228e4c08e557a2069f15bec2b2865432732824d96c8b052bfe9cf8e2f8` |

> 共 **10** 个 JSON 文件（第一轮 5 + 第二轮 4 + 第三轮 1）。
>
> **`acceptance` 字段的分批口径**：第二轮 4 份 + 第三轮 1 份 JSON 的**文件顶层**含 `acceptance` 对象，且分母均为**单批**口径（`E-1.denominator`：a1 = 10、a2 = 10、b = 0、js = 0；第三轮无 `E-1` 键，其 `E-7R/E-8R.denominator = 5`）。
>
> **「键」与「判据」是两种口径，不可混用**：JSON 中 `E-7R/E-8R` 是**一个字面组合键**（单键、单 `verdict`），而本文档 §9 把它对应到 **E-7R** 与 **E-8R** 两项独立判据。该键在 5 份文件中各出现 1 次，故**按键**计 **25** 项、**按判据**计 **30** 项（25 + 5）。下列两行的分布各自自洽，引用时须连同口径一并引用。
>
> **按键计（25 项）**：`PASS` **4**（`b.E-2` 4/5、`js.E-6`、`js.E-6R`、**`c.E-7R/E-8R` 5/5**）、`INCOMPLETE` **13**、`BLOCKED` **8**；4 + 13 + 8 = **25**。
>
> **按判据计（30 项）**：`PASS` **5**（上述 4 项，其中 `c.E-7R/E-8R` 拆为 `c.E-7R`、`c.E-8R` 各 1 项）、`INCOMPLETE` **13**、`BLOCKED` **12**（4 份文件的 `E-5` 各 1 + 4 份文件的 `E-7R/E-8R` 各拆 2）；5 + 13 + 12 = **30**。
>
> 其中**只有 `E-1` 的 `verdict` 在 4 份含该键的文件中恒为 `INCOMPLETE`**（a1 10/10、a2 8/10、b 0/0、js 0/0）—— 原因是 `E-1` 门槛为「20 条中 ≥16 条通过」，而任何单批的 A 组样本均不超过 10，单批内**不可能**达标；这与「单批分母必然导致 `INCOMPLETE`」是两件事。
>
> **`c.E-7R/E-8R = PASS` 是有效 `PASS`**，本文档 §7.5 的 PDF 5/5 即据此认定（该 5/5 的分母是 **5 份 PDF 样本**，不是 5 项判据），**不得因本条而弱化**。本报告的 E-1 = 18/20 是 **a1(10) + a2(8) 的跨批汇总**，分母固定 20，**不是**任何单份 JSON 的 `acceptance` 值。第一轮 5 份 JSON **无** `acceptance` 字段。

### 11.2 实测报告（全部存在且可读）

| # | 文件 | 轮次 | 大小 | SHA256 |
|---|---|---|---|---|
| 1 | `tools/topic_verifier/output/B1-6_PARTIAL_NETWORK_TEST_REPORT.md` | 第一轮 | 17,011 B | `9b99049f4debcd76b7376b716bdfd4dda8b6676d1238d6b366af8600d3c41cef` |
| 2 | `.../B1-6_SECOND_ROUND_NETWORK_TEST_REPORT.md` | 第二轮 | 17,532 B | `34e6bbe98e8c848cc03d00ffc71200d51a196a23d9ccc9f709aa23699f67d6f7` |
| 3 | `.../B1-6_ROUND3_PDF_NETWORK_TEST_REPORT.md` | 第三轮 | 20,701 B | `aa477ea7b63e2136c17ff803278c4690eb3e149a0e0944c3b5e536a9db10dc27` |
| 4 | `.../B1-6_SECOND_ROUND_PRECHECK_REPORT.md` | 第二轮前置 | 12,595 B | `79320367524336cd7517e554085ef399bcc8add011e6598e3450fbafd06fafd2` |
| 5 | `.../B1-6_SECOND_ROUND_DRIVER_REPORT.md` | 第二轮驱动 | 17,399 B | `58071348a7eba2dafd2c6de4c8d10687963cecb93b7cb478fd39c230a777972a` |
| 6 | `.../B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md` | 第二轮替换 | 21,566 B | `5b5a5ea1ccf2fd73463900f8cffef08f40342643db1764d17903cf42d8d43ca4` |
| 7 | `.../B1-6_POST_ROUND2_BLOCKER_RESEARCH.md` | 第二轮后调研 | 29,130 B | `b213747a30ba31727066854dff7611b82ca33042b46db3064495bda0e8b414e7` |
| 8 | `.../B1-6_ROUND3_PDF_PREPARATION.md` | 第三轮准备 | 20,483 B | `b74aff7ad0cd98f787b3c4447d41a4e586a4d7dde6ee352c2dfc9ec029a4771e` |
| 9 | `.../B1-6_URL_FREEZE_CANDIDATES.md` | 冻结候选 | 20,121 B | `66c0929017b2ba73071eb31a7286f02a27c4fe955f6435f857e29295739718fe` |
| 10 | `.../B1-6_URL_FREEZE_AUDIT.md` | 冻结审计 | 23,561 B | `df60103f8c5a36615a20643a22eeb6cdcd333ae31930974b675ee401061ab188` |
| 11 | `.../B1-6_FINAL_ACCEPTANCE_REVIEW.md` | 最终验收审查 | 36,219 B | `cdd01905370e460eced1f414861b0a97b60a604f45eb81455cd4865ab2c20086` |

### 11.3 驱动脚本（仓库外，仅读取，未执行）

| # | 文件 | 行数 | 大小 | SHA256 |
|---|---|---|---|---|
| 1 | `D:\tmp\b1_6_round2_probe.py` | 411 | 19,419 B | `57ef4057882fe0a3bd9bffbe477cc4ffdcd204759aaff9411495d6f6d516fd07` |
| 2 | `D:\tmp\b1_6_round3_pdf_probe.py` | 415 | 18,353 B | `9895920bc6677d838b92116c7d68f060c03d1955b88c149c18b1869a7c398cb8` |

**第一轮驱动脚本**：`D:\tmp\b1_6_probe.py` —— 159 行 / **7,707 B** / SHA256 `45a5616f39484f99cabb120ead92772ebb44aff81c462581eb5a49a443e78280`。**证据分四层，须分开读，且不得跨层升级**：① **脚本实体存在**（**VERIFIED**：路径、159 行、7,707 B、SHA256 四项均为 2026-11-12 直接实测）；② **第一轮报告记载了该脚本路径**（**VERIFIED**，仅就「报告文本如此记载」这一事实而言：报告第 15 行表格「代码变更」一栏记为「**无**」，同格注明「驱动脚本放在仓库外 `D:\tmp\b1_6_probe.py`」；第 256 行产物表列同名条目「驱动脚本（仓库外，未纳入版本控制）」）；③ **脚本实际参与报告生成**（**NOT_VERIFIED** —— **第 ② 层不得升级为本层**：报告的自述是对脚本身份的**陈述**，不是**执行证据**；本层缺少下列任一类直接证据：运行日志、stdout 捕获（脚本第 122 / 130 / 134 / 155 行均有 `print(..., flush=True)` 输出）、输出 JSON 中的**脚本指纹字段**（现有 10 份 JSON 的顶层与记录级均无 `script_sha256` / `script_path` / `argv` 一类执行指纹；记录级虽有 `sha256`，但那是**抓取正文**的哈希，与脚本无关）。现有可用者**仅为间接推断**：mtime `2026-11-11T08:21:25` 早于第一轮窗口起点 `08:21:34`（早 **8.97 秒**）；脚本第 4 / 62 行的阶段参数 `a1|a2|b|js|c` 与第一轮 5 份 JSON 的 `stage` 字段及文件名逐一对应；A-14/15/16 = `reuters.com`、A-17 = `thetimes.com` 为第一轮独有样本集特征（第二轮对应位置分别为 `standard.co.uk` / `standard.co.uk` / `bbc.com` / `nytimes.com`）。**三项推断彼此一致，但均不构成执行证据**）；④ **脚本与报告之间的字节级绑定**（**NOT_VERIFIED**：无运行日志、无 stdout 捕获、无「脚本哈希 → 输出哈希」登记，无法把任一输出字节唯一归因于该脚本）。**结论口径**：本报告对第一轮驱动脚本的认定**止于 ① + ②**；③④ 未证实，不得表述为已证实，也不得据以推断第一轮数据的具体产生方式。本报告生成时未登记该脚本，2026-11-12 核实补录。

### 11.4 规则与源码文件

| 文件 | 用途 | SHA256 |
|---|---|---|
| `docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` | 验收规则来源（1291 行） | 基线文件，本轮未改 |
| `tools/topic_verifier/acquisition.py` | `fetch()` / `to_record()` / `ExtractionGate` | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a` |
| `tools/topic_verifier/models.py` | `FetchStatus` / `Record` 等 | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` |
| `tools/topic_verifier/publisher_registry.py` | 发布者归类 | `7038e2ce83b16a1905b4032d9c01fe4f54071e9afb739d37048e5125a203e7e9` |
| `tools/topic_verifier/manual_paste.py` | PDF 人工粘贴入口 | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` |
| `tests/topic_verifier/test_extraction_gate.py` | E-3/E-4/E-6/E-7/E-8 | `f19b06b1037706b8ccacd32c78a6c33412058f4a5538a3358d027d9b774bbe00` |
| `tests/topic_verifier/test_acquisition.py` | D-6（403）/ D-7（<300） | 本轮未改 |
| `tests/topic_verifier/run_tv.py` | 测试入口（`--include-network` 空实现） | 本轮未改 |

> **§11.4 五个哈希的对应提交**：本表哈希全部对应**基线 HEAD `f8c0ce4461f63190a79de21933c4f9ea72823de1`**（本报告生成时点）。其中 `models.py` 在 `00629cab73325ec8ba44bb27e6d07d7e51298eab` 已因 R-N1（`fix(topic-verifier): enforce evidence record ownership`）修改：**70,078 B / `85280066…`（f8c0ce44）→ 73,815 B / `96ec7e53…`（00629ca），+66 / −3 行**。按当前 HEAD 复核会显示 `models.py` 哈希不一致，**属预期，不是文件被篡改**。其余四个文件（`acquisition.py` / `publisher_registry.py` / `manual_paste.py` / `test_extraction_gate.py`）在两个提交间**均未变**，当前仍逐字节匹配。

### 11.5 字段缺失清单

| # | 项目 | 状态 | 原因 |
|---|---|---|---|
| 1 | C-02、C-05 | **NOT RECORDED** | GAP |
| 2 | P-2、E-5 有效样本 | **GAP / 0-2** | 无合格候选 |
| 3 | 第一轮驱动脚本 SHA256 | **已补录**（2026-11-12） | 生成时未记录；实体存在，见 §11.3 |
| 4 | 第一轮 `char_count` / `paragraph_count` / `gate_passed` | **N/A（不引用）** | 记录顶层无此三字段，实际存于 `extraction` 子对象（26/29 条有值，3 条 PDF 因 `skipped` 无值）。不引用属**口径统一取舍**，非数据不可得 |
| 5 | PDF 字符数 / 段落数 | **N/A** | 无解析器，从未产生正文 |
| 6 | A-17、B-05 响应体 | **NOT RECORDED** | 0 字节 |
| 7 | 真实正文 span 逐条回溯 | **NOT RECORDED** | 见 §10.3 第 1 条 |

---

## 12. T2 验收结论

### 12.1 HTML 硬门槛：**达成**

| 项 | 门槛 | 实测 | 结论 |
|---|---|---|---|
| **E-1** | ≥16/20（80%） | **18/20 = 90%** | ✅ **达成** |
| **E-2** | ≥4/5（80%） | **4/5 = 80%** | ✅ **达成（恰好压线）** |

计划第 720 行的硬停条件「HTML 未达 80% 门槛 → T3 不得开始」**未触发**。

### 12.2 PDF：**软限制，按人工补充路径继续**

| 项 | 结论 |
|---|---|
| 5/5 真实 PDF | ✅ 全部 `PARSER_UNAVAILABLE`，无正文 |
| 自动解析能力 | ⛔ **仍未实现** |
| 人工粘贴入口 | ✅ 已实现（E-9） |
| 必须保留标记 | `capability_limited: ["pdf_parsing"]` |

计划第 720 行对 PDF 的处置是「**不停止**」，故不构成 T3 阻塞。

### 12.3 E-5：**独立 BLOCKED，非当前 T2 HTML 硬停止条件**

| 项 | 结论 |
|---|---|
| 状态 | **BLOCKED — 0/2** |
| 是否在 T2 停止条件内 | ❌ **不在** |
| 机制是否已验证 | ✅ `403 → fetch_blocked`（D-6 + A-17） |
| 样本是否验证完成 | ⛔ **否** |

### 12.4 T2 第 ⑧ 项：**本报告创建后完成交付**

| 项 | 状态 |
|---|---|
| 计划第 766 行第 ⑧ 项要求 | 实测结果写入 `docs/reports/T2_EXTRACTION_BASELINE.md`（含每个 URL 的判定） |
| 本报告 | ✅ 已创建，覆盖 **31 条**样本，**每条 URL 均有明确判定** |
| 交付状态 | **已完成交付，待负责人审查** |

**声明**：本报告在生成**之前**不存在，第 ⑧ 项在生成之前**未完成**。本报告生成后，该交付项标为**完成（待审查）**，但**不代表已通过验收**——验收结论由负责人作出。

### 12.5 T2 总体结论

| 维度 | 结论 |
|---|---|
| 8 项验收标准 | **①~⑧ 全部达成**（⑧ 由本报告完成）。**证据层级须分层读**：①~⑥ 有样本级实测支撑；**⑦ 仅有规则级单测支撑**（`test_publisher.py:161 test_ps1_co_za`），31 条样本中**无任何 `co.za` 域名**，故 ⑦ 无样本级证据；⑧ 为本文档自身 |
| 硬门槛（HTML 80%） | ✅ **达成** |
| 软限制（PDF） | ✅ 按规则处理（显式失败 + 人工路径 + `capability_limited`） |
| 独立阻塞（E-5） | ⛔ **BLOCKED，但不在停止条件内** |
| 已知盲区 | 7 项（§10.3），其中 span 回溯为最高风险 |

**T2 可以判定为"通过（带已知限制）"，但本判定需经负责人确认。本报告不自行宣告 T2 通过。**

---

## 附录 A：字段口径说明

| 字段 | 来源 | 语义 | 易错点 |
|---|---|---|---|
| `fetch_outcome_status` | `FetchOutcome.status`（`fetch()` 产生） | **传输层**状态 | 仅在「非 200」或「200 但响应体为空」时非 `ok` |
| `record_fetch_status` | `Record.fetch_status`（`to_record()` 产生） | **入库层**状态 | 会把「`ok` + 正文 <300 字符」降级为 `extract_partial` |
| `ExtractionGate.passed` | `acquisition.py:1023` | **质量门槛** | = 字符 ≥500 **且** 段 ≥3（段 ≥40 字符）**且** span ≥80；**不读写 `fetch_status`** |
| `char_count` | 抽取器 | 去标签后正文字符数 | 不是响应体字节数 |
| `paragraph_count` | 抽取器 | ≥40 字符的块数 | 短块不计 |
| `truncated` | 驱动脚本 | `body_bytes` 是否触及 2 MiB 上限 | **PDF 截断仍会被 `_detect_format()` 判为 `pdf`** |
| `detected_format` | `_detect_format()` | `pdf` / `html` / `unknown` | 只看 `body[:1024]` 的 magic 或 `mime` |

## 附录 B：两个阈值不得混淆

| 阈值 | 值 | 用途 | 位置 |
|---|---|---|---|
| `MIN_ARTICLE_CHARS` | **300** | **状态阈值**：正文短于此 → `to_record()` 降级为 `extract_partial` | `acquisition.py` |
| `GATE_MIN_CHARS` | **500** | **质量门槛**：正文短于此 → `ExtractionGate.passed=False` | `acquisition.py:1023` |
| `GATE_MIN_PARAGRAPHS` | **3** | 质量门槛：段数不足 → 不通过 | 同上 |
| `MIN_PARAGRAPH_CHARS` | **40** | 段落计数下限 | 同上 |
| `SPAN_MIN_CHARS` | **80** | 可定位片段最小长度 | 同上 |

**300 与 500 是两个完全不同的概念，不得互相替代。** A-18（50 字符）同时违反两者；但一条 400 字符的正文会 `record=ok` 而 `gate=False`——这种情形本轮未出现，但 T3 必须能处理。

## 附录 C：本轮未做的事

| # | 未做的事 | 原因 |
|---|---|---|
| 1 | 未发送任何 HTTP 请求 | 边界要求 |
| 2 | 未重新执行网络驱动 | 同上 |
| 3 | 未修改 `tools/` 与 `tests/` 下任何文件 | 同上 |
| 4 | 未修改任何原始 JSON | 破坏证据链 |
| 5 | 未修改冻结 URL | 同上 |
| 6 | 未删除或覆盖历史报告 | 同上 |
| 7 | 未把 E-5 改成 PASS | 明令禁止 |
| 8 | 未把 `PARSER_UNAVAILABLE` 写成解析成功 | 事实不符 |
| 9 | 未从其他样本推算缺失字段 | 明令禁止 |
| 10 | 未对 22 条通过样本逐条重跑 span 回溯 | 需真实响应体（未保存）；已在 §10.3 披露 |
| 11 | 未执行 T3 或 T3 相关测试 | 边界要求 |

---

**报告结束。状态：已交付，待负责人审查。**
