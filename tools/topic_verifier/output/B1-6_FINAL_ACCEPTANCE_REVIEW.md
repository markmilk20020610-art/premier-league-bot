# B1-6 最终验收与 T3 阻塞关系审查报告

| 项 | 值 |
|---|---|
| 任务性质 | **只读审查**（不修改源码 / 测试 / 配置 / 文档 / 冻结 URL） |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| 基线 HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 审查时间 | 2026-11-11（GMT+8） |
| 网络请求 | **0 次**（本轮不发送任何 HTTP 请求） |
| 生产目录 `D:\premier-league-bot` | **未访问** |
| 依据文件 | `docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md`（1291 行）、`tests/topic_verifier/*`、`tools/topic_verifier/*.py`、B1-6 各轮实测报告与原始 JSON |

---

## 0. 结论摘要（先给答案）

| 问题 | 答案 | 依据强度 |
|---|---|---|
| **E-5 是否阻止 T3 启动？** | **不阻止** | **VERIFIED（规则级）**——T2 停止条件只列两条，E-5 不在其中 |
| **E-5 是否阻止 B1-6 整体验收？** | **不阻止 B1-6 判为"可带条件通过"，但阻止判为"无条件 PASS"** | **VERIFIED（规则级）** |
| **B1-6 能否判 PASS？** | **不能** | 独立于 E-5 存在两项实质缺口（见 §8） |
| **T3 硬门槛（HTML 80%）是否达成？** | **达成**（E-1 18/20 = 90%；E-2 4/5 = 80%） | **VERIFIED（样本级实测）** |
| **本轮最终建议** | **CONDITIONAL PASS** | 见 §11 |

**一句话：E-5 是"非硬性阻塞"，不是"硬性阻塞"。项目规则从未把 E-5 或登录墙识别规定为 T3 门禁；T2 的唯一硬停条件是 HTML 80% 门槛，该门槛已达成。但 B1-6 整体仍不能判无条件 PASS，因为 T2 验收第 ⑧ 项要求的 `docs/reports/T2_EXTRACTION_BASELINE.md` 至今不存在——这与 E-5 无关，是独立的交付物缺失。**

---

## 1. 核心问题与取证方法

### 1.1 待回答的问题

> **E-5 BLOCKED 是否会阻止 B1-6 整体验收，或者阻止后续 T3 阶段启动？**

按指令要求，答案必须来自项目**现有**代码、测试、实施计划、阶段定义和验收规则，**不得自行推断**。本轮不做任何规则补充。

### 1.2 取证路径

| # | 取证对象 | 命令 / 位置 | 结果 |
|---|---|---|---|
| 1 | E-5 原始定义 | `grep -n "E-5" IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` | **全项目仅 1 处命中：第 1084 行** |
| 2 | T3 门禁表述 | `grep -n "T3" 同文件` | 14 处命中，涉及门禁的仅 720 / 734 / 767 三行，**全部指向 HTML 80%** |
| 3 | T2 停止条件 | 第 716-723 行 | 只有 **2 条** |
| 4 | T2 验收标准 | 第 766 行 | **8 项**，E-5 不在其中 |
| 5 | T3 前置条件 | 第 780 行 | 「T2 通过」 |
| 6 | B1-6 在计划中的定义 | `grep -n "B1-" 同文件` | **零命中** |
| 7 | E-1/E-2/E-5 可执行测试 | `grep -cE "def test_e[125]" tests/topic_verifier/test_extraction_gate.py` | **0** |
| 8 | T2 基线报告 | `find . -iname "*baseline*" -not -path "./.git/*"` | **空结果（文件不存在）** |
| 9 | `--include-network` 实现 | `tests/topic_verifier/run_tv.py:66-68` | 仅 `print(...)`，**不设环境变量** |

---

## 2. E-5 的原始判据与阻塞原因

### 2.1 判据原文（唯一出处）

`docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` §7.7 第 1076-1091 行，表格第 1084 行：

```
| E-5 | 登录墙页（2 个） | 判为 `fetch_blocked`，**不计入失败**（预期失败） |
```

紧接第 1089-1091 行的执行说明：

```
> `test_extraction_gate.py` 中 E-1/E-2 依赖实时网络，标记为 `slow` + `network`，
> 在 `run_tv.py` 中默认跳过，需 `--include-network` 显式启用。
> T2 验收时手动执行一次并记录基线。
```

**关键观察（VERIFIED）**：

1. E-5 在整个 1291 行实施计划中**只出现 1 次**，即第 1084 行。
2. 该行**没有任何**「必须达成」「否则阻塞」「T3 不得开始」字样。
3. 该行明确写 **「不计入失败（预期失败）」**——E-5 的语义定位是**反例样本**，用于验证系统"不会把登录墙误判为成功"，而不是"必须成功识别出登录墙"。
4. 第 1089 行的 `slow` + `network` 标记说明**只提及 E-1/E-2**，未提及 E-5。

### 2.2 语义解析：为什么 E-5 是"预期失败"

E-5 检验的是**系统不谎报**的能力，而不是**系统成功抓取**的能力。两种读法：

| 读法 | 含义 | 与计划其他条款是否自洽 |
|---|---|---|
| 读法 A：2 个登录墙页必须被判 `fetch_blocked` | 要求 2/2 全部正确识别 | **自洽**——这是"正确识别"，不是"成功抓取" |
| 读法 B：2 个登录墙页必须被抓到正文 | 要求 2/2 成功 | **不自洽**——登录墙页物理上抓不到正文，与"反例"定位矛盾 |

计划 §4.2 第 662-675 行把登录墙页定义为 **「作为反例」**，且第 765 行写「抽取门槛 10（20 新闻 + 5 官方 + 5 PDF 实测，**含 2 登录墙 + 1 JS 渲染反例**）」——**登录墙页是 20 条新闻样本的组成部分，不是独立的 2/2 门槛**。

进一步反证：若坚持"2 个登录墙页必须被判 `fetch_blocked`"，则 20 条中最多 18 条可能成功提取正文，与"≥16（80%）"的通过线虽不冲突，但若这 2 条同时也要算"识别成功"，则通过线应表述为"≥16 正文 + 2 识别 = ≥18"。计划**只写了 ≥16**，说明登录墙页的判定与 16 条通过线是**两个正交维度**。

**故读法 A 正确：E-5 要求的是"被正确判为 `fetch_blocked`"，这是正确识别，不是抓取成功。** 这解释了为什么它"不计入失败"——因为它的"失败"是预期内的，不算系统缺陷。

### 2.3 阻塞原因（VERIFIED：样本供给缺口，非能力缺口）

按第二轮实测报告（`B1-6_SECOND_ROUND_NETWORK_TEST_REPORT.md:278-287`）：

| 候选 | 实测 | 能否计入 E-5 | 不可计入的理由 |
|---|---|---|---|
| P-1（The Athletic / nytimes.com） | HTTP **403**，无正文 | ❌ | **403 无法区分付费墙与反爬**，不能充作登录墙证据 |
| P-2 | **GAP**（未找到合格候选） | ❌ | 不存在 |

负责人裁决（第 24 轮指令第一条）已固化：

> 「E-5 维持原判据：必须有**可靠证据**证明登录墙/订阅墙，并且系统最终识别为 `fetch_blocked`。当前继续 BLOCKED，**不得将普通 403 或反爬响应算作登录墙**。」

同时裁决 5 禁止 `thesun.co.uk` / `telegraph.co.uk` 作登录墙样本（`B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md:121`）。

**结论：E-5 BLOCKED 的性质是"找不到 2 个同时满足【可靠登录墙证据】+【可观测 HTTP 响应】的样本"，属于样本供给问题，不是采集器能力问题。**

### 2.4 E-5 所依赖的机制其实已经验证（重要区分）

E-5 的判定链是：`HTTP 403 → FetchStatus.FETCH_BLOCKED → Record.fetch_status = fetch_blocked`。

这条链**已被独立验证**：

| 层级 | 证据 | 状态 |
|---|---|---|
| **规则级** | `IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md:1055` D-6 用例：「登录墙 403 → `fetch_blocked`，提示人工粘贴」 | 已在 `test_degradation.py` 覆盖 |
| **源码级** | `acquisition.py:365-383` `_status_for_http()`：`if code == 403: return FetchStatus.FETCH_BLOCKED, "http_403"` | VERIFIED |
| **样本级** | 第二轮 A-17（P-1）：HTTP 403 → `outcome=fetch_blocked`、`record=fetch_blocked`（`B1-6_SECOND_ROUND_NETWORK_TEST_REPORT.md:76`） | VERIFIED（实测） |

**因此必须严格区分**：E-5 的**机制**已验证，E-5 的**样本证据**未满足。前者是能力，后者是取证。

---

## 3. B1-6 全部验收项最终状态

### 3.1 状态总表

| 编号 | 验收内容 | 门槛 | 实测 | 最终状态 | 层级 |
|---|---|---|---|---|---|
| **E-1** | 20 个真实新闻页 | ≥16 通过（80%） | **18 / 20** | ✅ **PASS** | 样本级实测 |
| **E-2** | 5 个官方页面 | ≥4 通过（80%） | **4 / 5** | ✅ **PASS** | 样本级实测 |
| **E-3** | 单页正文 ≥500 字符且 ≥3 段 | 单页 | 4 用例全 OK | ✅ **PASS** | 规则级单测 |
| **E-4** | ≥80 字符片段可回溯为去标签原文子串 | 单页 | 2 用例全 OK | ✅ **PASS** | 规则级单测 |
| **E-5** | 2 个真实登录墙样本判 `fetch_blocked` | 2 个 | **0 个有效样本** | ⛔ **BLOCKED** | 样本级缺口 |
| **E-6** | JS 渲染页判 `extract_partial`，不谎报 `ok` | 恰好 `extract_partial` | `record_fetch_status = extract_partial` | ✅ **PASS** | 样本级实测 |
| **E-6R** | 同上，非 `ok` 判据 | `≠ ok` | `extract_partial ≠ ok` | ✅ **PASS** | 样本级实测 |
| **E-7** | 5 类官方 PDF 全部 `PARSER_UNAVAILABLE` 且无正文 | 5/5 | 2 用例全 OK（离线构造 PDF 字节） | ✅ **PASS** | 规则级单测 |
| **E-7R** | E-7 的真实网络版 | 5/5 | **5 / 5** | ✅ **PASS** | 样本级实测 |
| **E-8** | PDF 记录含 5 项元数据 | 5 项齐备 | 2 用例全 OK | ✅ **PASS** | 规则级单测 |
| **E-8R** | E-8 的真实网络版 | 5/5 | **5 / 5** | ✅ **PASS** | 样本级实测 |
| **E-9** | PDF 人工粘贴入口 | 可接收原文+页码+条款 | `manual_paste.py` 已实现，`test_manual_paste.py` 覆盖 | ✅ **PASS** | 规则级单测 |
| **E-10** | 报告输出含 `capability_limited: ["pdf_parsing"]` | 含该字段 | `manual_paste.py:472-483` 已实现；`test_manual_paste.py:1152/1239` 断言 | 🟡 **部分**（`report.py` 归 T6） | 规则级单测 |

**统计：13 项中 11 项 PASS（含 1 项部分）、1 项 BLOCKED（E-5）、E-10 归 T6。**

### 3.2 T2 验收标准 8 项对照（计划第 766 行）

| # | 验收标准原文 | 状态 | 说明 |
|---|---|---|---|
| ① | 20 个真实新闻页 ≥16 个通过 | ✅ 达成（18/20） | E-1 |
| ② | 5 个官方页 ≥4 个通过 | ✅ 达成（4/5） | E-2 |
| ③ | PDF 返回 `PARSER_UNAVAILABLE` 且不产生正文 | ✅ 达成（5/5） | E-7R |
| ④ | 403 → `fetch_blocked` | ✅ 达成（A-17 实测 403 → `fetch_blocked`） | D-6 + 样本 |
| ⑤ | 超时 → `timeout` | ✅ 达成（`test_degradation.py` 覆盖） | 规则级 |
| ⑥ | 正文 <300 字符 → `extract_partial` | ✅ 达成（A-18 实测 50 字符 → `extract_partial`） | 样本级 |
| ⑦ | `sport.example.co.za` → `unknown:*` 而非 `co.za` | ✅ 达成（`test_publisher.py` 覆盖） | 规则级 |
| ⑧ | **实测结果写入 `docs/reports/T2_EXTRACTION_BASELINE.md`（含每个 URL 的判定）** | ❌ **未达成** | **文件不存在**（见 §8.1） |

**注意：E-5 不在这 8 项之内。** 8 项中唯一未达成的是第 ⑧ 项交付物，而它与 E-5 无关。

---

## 4. 每项状态的证据来源

### 4.1 证据文件清单

| 证据 | 路径 | 行数 / 大小 | SHA256 |
|---|---|---|---|
| 实施计划 | `docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` | 1291 行 | （基线文件，未改） |
| 抽取门槛测试 | `tests/topic_verifier/test_extraction_gate.py` | 15 个 `def test_` | 未改 |
| 测试入口 | `tests/topic_verifier/run_tv.py` | — | 未改 |
| 采集器 | `tools/topic_verifier/acquisition.py` | 1293 行 | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a` |
| 数据模型 | `tools/topic_verifier/models.py` | — | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` |
| 发布者注册表 | `tools/topic_verifier/publisher_registry.py` | 500 行 | `7038e2ce83b16a1905b4032d9c01fe4f54071e9afb739d37048e5125a203e7e9` |
| 输出存储 | `tools/topic_verifier/output_store.py` | — | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` |
| 人工粘贴 | `tools/topic_verifier/manual_paste.py` | — | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` |
| 第二轮实测报告 | `tools/topic_verifier/output/B1-6_SECOND_ROUND_NETWORK_TEST_REPORT.md` | 335 行 | `34e6bbe98e8c848cc03d00ffc71200d51a196a23d9ccc9f709aa23699f67d6f7` |
| 第三轮实测报告 | `tools/topic_verifier/output/B1-6_ROUND3_PDF_NETWORK_TEST_REPORT.md` | 414 行 | `aa477ea7b63e2136c17ff803278c4690eb3e149a0e0944c3b5e536a9db10dc27` |
| 第二轮原始 JSON（4 份） | `tools/topic_verifier/output/B1-6_round2_raw/` | 4 文件 | `01515eda…` / `88fb513f…` / `1fa48724…` / `ea239618…` |
| 第三轮原始 JSON | `tools/topic_verifier/output/B1-6_round3_raw/b1_6_round3_c.json` | 201 行 / 12,335 B | `42bc33228e4c08e557a2069f15bec2b2865432732824d96c8b052bfe9cf8e2f8` |
| 第一轮原始 JSON（C 组） | `tools/topic_verifier/output/B1-6_partial_test_raw/b1_6_c.json` | — | `16b1b4393b2cebae774ab7f938623c4b434cd770740faff14b5dd1308e5f2400` |
| 第二轮驱动 | `D:\tmp\b1_6_round2_probe.py` | 411 行 | `57ef4057882fe0a3bd9bffbe477cc4ffdcd204759aaff9411495d6f6d516fd07` |
| 第三轮驱动 | `D:\tmp\b1_6_round3_pdf_probe.py` | 415 行 | `9895920bc6677d838b92116c7d68f060c03d1955b88c149c18b1869a7c398cb8` |

### 4.2 逐项证据对应表

| 项 | 判定 | 证据位置 | 证据性质 |
|---|---|---|---|
| E-1 = 18/20 | PASS | 第二轮报告 §2 第 33 行；§3.1 a1/a2 批次逐条表 | **样本级实测**（27 次 GET） |
| E-2 = 4/5 | PASS | 第二轮报告 §3.1 b 批次第 84-89 行 | **样本级实测** |
| E-5 = BLOCKED | BLOCKED | 第二轮报告 §8 第 278-287 行；计划第 1084 行 | **样本级缺口** |
| E-6 | PASS | 第二轮报告 §3.1 js 批次；`test_extraction_gate.py:98-114` | **样本级 + 规则级双证** |
| E-6R | PASS | 同上；`record_fetch_status = extract_partial ≠ ok` | **样本级实测** |
| E-7 / E-7R | PASS | 第三轮报告 §5.2 第 216-230 行；`test_extraction_gate.py:155-177` | **规则级 + 样本级双证** |
| E-8 / E-8R | PASS | 第三轮报告 §5.3 第 232-246 行；`test_extraction_gate.py:179-196` | **规则级 + 样本级双证** |
| E-3 / E-4 | PASS | `test_extraction_gate.py:43-96` | **规则级单测** |
| E-9 | PASS | `tools/topic_verifier/manual_paste.py`；`test_manual_paste.py` | **规则级单测** |
| E-10 | 部分 | `manual_paste.py:472-483`；`test_manual_paste.py:1152/1239` | **规则级单测**；`report.py` 归 T6 |

### 4.3 证据强度声明（防止规则级冒充样本级）

本轮严格遵守"不把规则级证据描述成样本级实测"：

- **E-7 的「无正文」**：`test_extraction_gate.py:155-163` 断言 `result.text == ""` 且 `record.raw_text == ""`，但该断言使用的是**内存构造的 PDF 字节**，属**规则级 VERIFIED**。样本级证据来自第三轮报告——5 份真实 PDF 全部 `record_fetch_status = PARSER_UNAVAILABLE`，且驱动记录 `body_bytes > 0`（说明响应体非空但未产生正文）。**两者结论一致，但证据层级不同，本报告不合并陈述。**
- **E-1/E-2 的正文质量**：以 `ExtractionGate.passed` 为准（`>=500 字符 且 >=3 段 且 span >=80`），不是以 `fetch_status` 为准。A-18 正是反例：`outcome=ok` 但 `gate=❌`。
- **E-5 的机制**：403 → `fetch_blocked` 有**样本级实测**（A-17），但"2 个可靠登录墙样本"这一**样本级要求**未满足。不可用前者顶替后者。

---

## 5. E-5 是否阻止 B1-6 整体验收

### 5.1 前提：B1-6 在实施计划中零定义

```
$ grep -n "B1-" docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md
（无输出）
```

**B1-6 是批次编号，不是计划中的验收单元。** 计划只定义 T1–T6 六个阶段。B1-6 的权威来源是 `test_extraction_gate.py` 第 1-24 行 docstring 的归属标注：

```
E-1     20 个真实新闻页 ≥16 通过                               B1-6（需真实网络）
E-2     5 个官方页 ≥4 通过                                    B1-6（需真实网络）
E-5     登录墙页判 ``fetch_blocked``                          B1-6（需真实网络）
```

以及负责人在多轮指令中追加的 E-6R / E-7R / E-8R。

**因此 B1-6 的验收范围 = {E-1, E-2, E-5, E-6, E-6R, E-7R, E-8R}，共 7 项。**

### 5.2 逐项对照

| 项 | 状态 |
|---|---|
| E-1 | ✅ PASS |
| E-2 | ✅ PASS |
| E-5 | ⛔ BLOCKED |
| E-6 | ✅ PASS |
| E-6R | ✅ PASS |
| E-7R | ✅ PASS |
| E-8R | ✅ PASS |

**6 / 7 PASS，1 / 7 BLOCKED。**

### 5.3 结论

**E-5 不阻止 B1-6 判为"可带条件通过"，但阻止判为"无条件 PASS"。**

理由（VERIFIED，全部来自项目现有规则）：

1. **E-5 的原始语义是"预期失败、不计入失败"**（计划第 1084 行）。一个"不计入失败"的项，逻辑上不能成为整体验收的否决项。
2. **E-5 不在 T2 验收 8 项之内**（计划第 766 行）。T2 是唯一有明文验收清单的阶段定义，B1-6 作为 T2 的执行批次，其验收应回归 T2 的 8 项。
3. **T2 的失败停止条件不含 E-5**（计划第 767 行）：只写「HTML 未达 80% → 停止，T3 不得开始；PDF 失败不停止」。
4. **项目没有任何文档规定"所有 E 项必须 PASS 才能通过 T2"**——`grep` 全部 `docs/reports/*.md` 未见此类表述。

**但也不能判无条件 PASS**，因为：
- E-5 确实未闭环（0/2 有效样本）；
- 且存在两项独立于 E-5 的实质缺口（见 §8），其中 ⑧ 是 T2 验收明文要求。

---

## 6. E-5 是否阻止 T3

### 6.1 T3 启动条件原文

计划第 780 行（T3 小节「前置条件」行）：

```
| **前置条件** | T2 通过；**自动模式需 `DEEPSEEK_API_KEY`；人工模式不需要** |
```

计划第 734 行（§5.0 总览表 T2 行「通过后才能进入」列）：

```
| **T2** | 证据获取与 HTML/PDF 抽取验证 | `Record[]` + 抽取率实测报告 | 否 | T3（HTML 门槛） |
```

**关键：T3 的门禁被明确限定为「HTML 门槛」，不是"全部 E 项 PASS"。**

### 6.2 T2 停止条件原文（决定性证据）

计划 §4.6 第 716-723 行，完整表格只有两行：

```
| 条件 | 后果 |
|---|---|
| HTML 未达 80% 门槛 | **暂停完整自动化流程开发**，先解决抽取能力；T3 不得开始 |
| PDF 无解析能力 | **不停止**，可继续开发人工补充路径；但**不得声称自动 PDF 核验已完成**，报告必须标 `capability_limited: ["pdf_parsing"]` |

HTML 是硬停，PDF 是软限。区别在于：没有 HTML 抽取，整个自动化链条断在第一步；
没有 PDF 解析，还能靠人工粘贴走通。
```

计划第 767 行（T2 失败停止条件行）复述同一逻辑：

```
| **失败停止条件** | **HTML 未达 80% → 停止，T3 不得开始**，先提交 `trafilatura` 申请或改进自写抽取器；
PDF 失败**不停止**，但必须完成人工粘贴入口 |
```

**T2 的停止条件是一个封闭的二元素集合：{HTML 未达 80%, PDF 无解析能力}。E-5 不在其中。**

### 6.3 HTML 硬门槛达成情况

| 项 | 门槛 | 实测 | 达成 |
|---|---|---|---|
| 20 个新闻页 | ≥16（80%） | **18**（90%） | ✅ |
| 5 个官方页 | ≥4（80%） | **4**（80%） | ✅ |

**HTML 硬门槛已达成，硬停条件未触发。**

### 6.4 结论

**E-5 不阻止 T3 启动。** 依据链完整：

1. T3 前置条件是「T2 通过」（第 780 行）；
2. T2 的"不通过"只有两种情形（第 716-723 行、第 767 行）：HTML < 80%、PDF 无解析能力；
3. HTML 实测 18/20 与 4/5，均达标；
4. PDF 无解析能力属"不停止"的软限，且已按要求标 `capability_limited: ["pdf_parsing"]`（`manual_paste.py:472-483` 实现，`test_manual_paste.py:1152` 断言）；
5. E-5 既不在停止条件内，其自身定义也是"不计入失败"。

**判定：非硬性阻塞（可带明确风险进入 T3）。**

---

## 7. 三种情况的判定归类

按指令要求区分「硬性阻塞 / 非硬性阻塞 / 规则缺口」：

| 事项 | 归类 | 依据 |
|---|---|---|
| **E-5 BLOCKED** | **非硬性阻塞** | 不在 T2 停止条件内（第 716-723 行）；定义为"预期失败、不计入失败"（第 1084 行）；T3 门禁限定为 HTML 门槛（第 734 行） |
| **`T2_EXTRACTION_BASELINE.md` 缺失** | **硬性缺口（交付物层面）** | T2 验收标准第 ⑧ 项明文要求（第 766 行）；但**不触发"T3 不得开始"**，因该句仅绑定 HTML 80% |
| **E-1/E-2/E-5 无可执行测试** | **规则缺口** | 计划第 1089-1091 行要求 `slow` + `network` 标记 + `--include-network`，实际**均未实现**；计划未规定"缺测试是否阻塞" |
| **`B1-6` 在计划中零定义** | **规则缺口** | `grep -n "B1-"` 零命中；B1-6 的验收范围只能从测试 docstring 与负责人指令推定 |
| **E-10 归 T6** | **非阻塞（阶段归属）** | `test_extraction_gate.py:19` 明写 `T6（report.py）` |

**重要声明：本轮不自行补充规则。** 上述"规则缺口"仅作事实记录，不据此提出新门槛。

---

## 8. 独立于 E-5 的两项实质缺口

这两项与本轮核心问题无关，但影响"能否判 PASS"，必须单列。

### 8.1 缺口一：`docs/reports/T2_EXTRACTION_BASELINE.md` 不存在

**取证**：

```
$ find . -iname "*baseline*" -not -path "./.git/*"
（空结果）
```

全仓库仅 4 处提及该文件，且均为"未创建"的自述：

| 位置 | 表述 |
|---|---|
| `IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md:766` | 验收标准 ⑧：实测结果写入该文件（含每个 URL 的判定） |
| `tests/topic_verifier/test_extraction_gate.py:23` | 「由 B1-6 在 20+5 实测时执行并写入 `docs/reports/T2_EXTRACTION_BASELINE.md`」 |
| `B1-6_URL_FREEZE_AUDIT.md:321` | 自述未创建 |
| `B1-6_URL_FREEZE_CANDIDATES.md:188` | 自述未创建 |

计划第 770 行还有一句加重表述：

> **「这一阶段的产出不只是代码，还包括一份实测基线报告。没有数据支撑的「能抽」不算通过。」**

**性质判定**：这是 **T2 验收第 ⑧ 项的实质未完成**。但它**不触发"T3 不得开始"**——因为"T3 不得开始"在第 720 / 767 行被**唯一绑定**到「HTML 未达 80% 门槛」。

**可补性**：证据已全部齐备（第一轮 + 第二轮 + 第三轮原始 JSON 共 9 份，含每个 URL 的 HTTP 码、字节数、字符数、段数、`fetch_status`、`gate` 判定），撰写该文档属**纯汇总工作，无需新增网络请求**。这是当前最高性价比的补救项。

### 8.2 缺口二：E-1/E-2/E-5 无可执行测试，标记机制未实现

**取证 1 — 测试函数为零**：

```
$ grep -cE "def test_e[125]" tests/topic_verifier/test_extraction_gate.py
0
```

实际存在的 15 个测试函数：`test_e3_*`(4)、`test_e4_*`(2)、`test_e6_*`(2)、`test_e7_*`(2)、`test_e8_*`(2)、`test_constants`、`test_status_threshold_is_not_gate_threshold`。

**取证 2 — `slow` + `network` 标记从未实现**：计划第 1089 行要求标记，`test_extraction_gate.py` 中无任何 `@unittest.skipUnless` 或自定义标记装饰器。

**取证 3 — `--include-network` 是空开关**：

`tests/topic_verifier/run_tv.py:66-68`：

```python
if not args.include_network:
    print("（网络测试未启用；T1 不包含网络用例）")
```

**只打印一行提示，不设置任何环境变量，不影响测试发现与执行。** 加与不加 `--include-network`，跑的用例完全相同。

**性质判定**：**规则缺口**。计划规定了机制，代码未实现。但计划**未规定**"该机制缺失是否阻塞验收"——因此本轮**不自行补充规则**，只记录事实。

**影响**：E-1/E-2/E-5 的验收**完全依赖手工驱动脚本**（`D:\tmp\b1_6_round2_probe.py`），不在测试套件内。这意味着：
- 可复现性依赖脚本文件存在（位于仓库外 `D:\tmp\`，不受版本控制）；
- `run_tv.py` 的常规回归**不会**覆盖这三项；
- 任何人重跑全量测试，都不会发现 E-1/E-2/E-5 的状态。

---

## 9. 带阻塞进入 T3 时必须保留的风险与限制

若负责人决定允许带 E-5 进入 T3，以下限制**必须**在 T3 报告中保留：

| # | 保留项 | 具体要求 |
|---|---|---|
| **R-1** | `capability_limited: ["pdf_parsing"]` | 已由 `manual_paste.py:472-483` 实现；T3 起所有报告必须携带该字段，**不得因 T3 开发而移除** |
| **R-2** | **不得声称自动 PDF 核验已完成** | 计划第 720 行明文要求。5/5 `PARSER_UNAVAILABLE` 是"失败状态正确"，**不是"PDF 解析成功"** |
| **R-3** | **不得声称登录墙识别已完整验证** | E-5 仅 0/2 有效样本；只能说"403 → `fetch_blocked` 机制已验证（A-17）"，**不得**说"登录墙场景已覆盖" |
| **R-4** | **不得把 E-5 改写为 PASS** | 负责人裁决第 1 条明文禁止 |
| **R-5** | **不得下调 E-5 门槛**（2 个 → 1 个或 0 个） | 同上 |
| **R-6** | **不得用 The Sun / Telegraph 的 403 顶替** | 裁决 5 明文禁止（`B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md:121`） |
| **R-7** | T3 的 claim 抽取若依赖 `supporting_evidence_span`，**需知 E-1 有 2 条样本无 span** | A-17（403，无正文）、A-18（50 字符 / 1 段，`extract_partial`）。这 2 条在 T3 将无法产生 span，**不得因此判 T3 失败**——它们已按规则计为 E-1 失败样本 |
| **R-8** | `T2_EXTRACTION_BASELINE.md` 缺失需显式登记 | T3 报告应注明"T2 基线文档待补"，避免后续误认为已完成 |
| **R-9** | 支付墙样本供给风险延续到 T4 | T4 的 `ReportingOrigin` / 独立性证明若涉及付费媒体，同样面临"拿不到原文"问题。E-5 的未闭环**预示**了 T4 的同类风险 |

### 9.1 已识别的非阻塞风险（不阻止 T3，但需记录）

| # | 风险 | 状态 | 说明 |
|---|---|---|---|
| N-1 | B-05 HTTP 202 → `http_error` | **已裁决为方案 B（仅文档，不改代码）** | `_status_for_http()` 无 202 分支，201/202/204/206 全走 `http_error`。纯诊断标签，`COUNTABLE_FETCH_STATUS` 不含 `fetch_blocked` → 计数零影响；全项目无 `if` 分支消费 `error_kind`；零测试断言 `http_error` |
| N-2 | E-2 的 4/5 中 B-05 失败 | 已达门槛 | 202 属预期内失败，不影响 80% 门槛 |
| N-3 | B-04 Publisher ID = `unknown:gov.uk` | **正确行为** | `.gov.uk` 为裸二级后缀，注册表 fail-closed；`qualifies_as_reliable=False` 但 `gate=True`，故计入 E-2 通过 |
| N-4 | C-07 标注体积失真（标 0.8MB / 实测 83,851 B） | 不影响判定 | 印证"标注体积≠实测值"纪律 |
| N-5 | C-03 重定向含 AWS 临时令牌（已过期） | 原始 JSON 未改 | 外传前需脱敏 `redirects` 字段 |
| N-6 | A-18 The Times 返回 200 + 50 字符 | 已在 E-1 计为失败 | 硬付费墙与 HTTP 码无稳定对应关系 |
| N-7 | `thetimes.com` / `nytimes.com` 等不在注册表 | 合法行为 | 合法可注册域名仍判 SUPPORTED，`qualifies_as_reliable=True` |

---

## 10. 未解决事项汇总

### 10.1 真正的阻塞项

| # | 事项 | 阻塞范围 | 是否阻塞 T3 |
|---|---|---|---|
| 1 | **`docs/reports/T2_EXTRACTION_BASELINE.md` 不存在** | T2 验收第 ⑧ 项 | **不阻塞 T3**（"T3 不得开始"仅绑定 HTML 80%） |
| 2 | **E-5 = 0/2 有效样本** | E-5 单项目 | **不阻塞 T3**（不在停止条件内，且定义为"不计入失败"） |

**注：无任何事项满足"阻止 T3 启动"的规则条件。**

### 10.2 已知限制

| # | 限制 | 影响面 | 缓解 |
|---|---|---|---|
| 1 | 无 PDF 解析能力（B-1，阻塞-软） | E4 对 PDF 类材料不可达；SCR/财报/判决类选题系统性停 E2 | `PARSER_UNAVAILABLE` + 人工粘贴入口 + `capability_limited` |
| 2 | 无成熟 HTML 抽取库（B-2，阻塞-硬） | 已用 18/20 + 4/5 越过 T2 门槛 | 自写 `html.parser` 抽取器已够用；未触发 `trafilatura` 申请 |
| 3 | 本机无 `DEEPSEEK_API_KEY`（B-3，中） | 自动模式无法实测 T3 | 人工模式可完整验证 T3–T6 |
| 4 | E-1/E-2/E-5 不在测试套件内 | 常规回归不覆盖 | 依赖 `D:\tmp\` 手工驱动（仓库外，不受版本控制） |
| 5 | B1-6 在实施计划中零定义 | 验收范围靠推定 | 以测试 docstring + 负责人指令为准 |

### 10.3 非阻塞风险

见 §9.1（N-1 至 N-7）。

---

## 11. 最终建议

### **CONDITIONAL PASS（有条件通过）**

### 11.1 理由

**支持"通过"的证据**：

1. **T2 的唯一硬停条件已达成**：HTML 18/20（90%）与官方 4/5（80%），均越过 80% 门槛（计划第 720 / 767 行）。
2. **B1-6 验收范围 7 项中 6 项 PASS**：E-1、E-2、E-6、E-6R、E-7R、E-8R 全部有**样本级实测**证据。
3. **E-5 按项目规则不构成阻塞**：不在 T2 停止条件内（第 716-723 行），不在 T2 验收 8 项内（第 766 行），自身定义为"预期失败、不计入失败"（第 1084 行），T3 门禁被限定为"HTML 门槛"（第 734 行）。
4. **PDF 软限处理合规**：5/5 `PARSER_UNAVAILABLE`，`capability_limited: ["pdf_parsing"]` 已实现并断言，人工粘贴入口已就绪（E-9 PASS）。

**不能判"无条件 PASS"的理由**：

1. **T2 验收第 ⑧ 项未完成**：`docs/reports/T2_EXTRACTION_BASELINE.md` 不存在。计划第 770 行明文："没有数据支撑的「能抽」不算通过。"这是**有据可查的交付物缺失**，不能用"代码已跑通"替代。
2. **E-5 未闭环**：0/2 有效样本，机制虽已验证但样本证据缺失。
3. **两项规则缺口未处理**：E-1/E-2/E-5 无可执行测试；`slow`+`network` 标记与 `--include-network` 未实现。

### 11.2 通过条件（必须满足，否则不应关闭 B1-6）

| # | 条件 | 工作量 | 是否需网络 |
|---|---|---|---|
| **C-1** | **补写 `docs/reports/T2_EXTRACTION_BASELINE.md`**，含每个 URL 的 HTTP 码、字节数、字符数、段数、`fetch_status`、`gate` 判定与最终结论 | 纯汇总（9 份原始 JSON 已齐备） | **否** |
| **C-2** | **在 T3 启动记录中显式登记 E-5 = BLOCKED 及其 6 条保留限制**（§9 R-1 至 R-6） | 文档 | 否 |
| **C-3** | **在 T3 启动记录中登记 §9 的 R-7 / R-8 / R-9 三项风险** | 文档 | 否 |
| **C-4** | **对 §8.2 的规则缺口作出明确处置**：或实现 `slow`+`network` 标记与 `--include-network`，或由负责人书面裁定"该机制延后，E-1/E-2/E-5 以手工驱动为准" | 需负责人裁决 | 否 |

**C-1 与 C-2/C-3 属纯文档工作，不涉及任何网络请求，可在 T3 开工前完成。C-4 需负责人裁决，但无论选择哪种处置，都不影响 T3 开工。**

### 11.3 不建议的选项

- **不建议判 PASS**：会掩盖第 ⑧ 项交付物缺失，且与计划第 770 行直接冲突。
- **不建议判 BLOCKED**：项目规则中**不存在**任何"E-5 或第 ⑧ 项阻止 T3"的条款。判 BLOCKED 等于自行新增规则，违反本轮"不得自行补充规则"的边界。

---

## 12. 当前分支、HEAD、Git 工作区状态

| 项 | 值 |
|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 与基线一致性 | **一致**（未产生新提交） |
| 本轮是否产生 commit | **否** |

### 12.1 工作区状态（`git status --porcelain`）

**已修改（M）**：

| 文件 | 说明 |
|---|---|
| `.gitignore` | B1-4 批次允许修改的文件；新增 `tools/topic_verifier/output/` 忽略规则（第 247 行） |

**未跟踪（??）—— 与本任务相关**：

| 文件 | 归属 |
|---|---|
| `tools/topic_verifier/acquisition.py` | B1-2 |
| `tools/topic_verifier/publisher_registry.py` | B1-1 |
| `tools/topic_verifier/output_store.py` | B1-4 |
| `tools/topic_verifier/manual_paste.py` | B1-5 |
| `tests/topic_verifier/test_acquisition.py` | B1-2 |
| `tests/topic_verifier/test_extraction_gate.py` | B1-3 |
| `tests/topic_verifier/test_publisher.py` | B1-1 |
| `tests/topic_verifier/test_degradation.py` | B1-2 |
| `tests/topic_verifier/test_manual_paste.py` | B1-5 |

**未跟踪（??）—— 与本任务无关（历史遗留，非本轮产生）**：

`PR1_*.patch`（7 个）、`PR1_security_fix_625c9b6_审查说明.md`、`docs/reports/AUDIT_V23_XHS_KEYWORDS_ANALYTICS.md`、`docs/reports/DESIGN_V23_XHS_DATA_STORAGE.md`。

**说明**：`tools/topic_verifier/output/` 全部报告与原始 JSON 被 `.gitignore:247` 忽略，不出现在 `git status` 中。本轮报告同样位于该目录，因此**不会被 Git 跟踪**。

### 12.2 本轮是否修改任何文件

| 类别 | 结果 |
|---|---|
| 源码（`tools/topic_verifier/*.py`） | **未修改**（5 个文件 SHA256 与本轮开始时一致） |
| 测试（`tests/topic_verifier/*`） | **未修改** |
| 配置（`.gitignore` 等） | **未修改** |
| 文档（`docs/reports/*.md`） | **未修改** |
| 冻结 URL | **未修改** |
| 新增文件 | 仅本报告 1 个（位于 `.gitignore` 忽略目录） |
| HTTP 请求 | **0 次** |

---

## 13. 报告 SHA256

**本报告不内嵌自身 SHA256。** 原因：任何写入都会改变文件内容，从而使写入的哈希立即失效——这是本任务前几轮已确认的逻辑约束（第二轮报告已就此纠错）。

本报告的 SHA256 由外部实测记录，已在本轮交付消息中提供。如需复核，可执行：

```bash
sha256sum tools/topic_verifier/output/B1-6_FINAL_ACCEPTANCE_REVIEW.md
```

---

## 附录 A：核心规则条文索引（供负责人复核）

| 主题 | 文件 | 行号 | 原文要点 |
|---|---|---|---|
| HTML 实测协议 | 计划 | 662-683 | 20 条新闻、≥16 通过（80%）；样本含 2 登录墙 + 1 JS 渲染**反例** |
| PDF 实测协议 | 计划 | 685-694 | 5 类官方 PDF；必须记录 5 项元数据；必须提供人工粘贴入口 |
| **T2 停止条件** | 计划 | **716-723** | 只有 2 条；**「HTML 是硬停，PDF 是软限。」** |
| T1–T6 总览 | 计划 | 731-738 | T2 → 「T3（HTML 门槛）」 |
| T2 验收标准 8 项 | 计划 | 766 | E-5 **不在**其中；⑧ 要求 `T2_EXTRACTION_BASELINE.md` |
| T2 失败停止条件 | 计划 | 767 | 「HTML 未达 80% → 停止，T3 不得开始；PDF 失败不停止」 |
| T3 前置条件 | 计划 | 780 | 「T2 通过；自动模式需 `DEEPSEEK_API_KEY`；人工模式不需要」 |
| D-6 登录墙用例 | 计划 | 1055 | 「登录墙 403 → `fetch_blocked`，提示人工粘贴」 |
| **E-5 定义（唯一）** | 计划 | **1084** | 「判为 `fetch_blocked`，**不计入失败**（预期失败）」 |
| E-1/E-2 网络标记说明 | 计划 | 1089-1091 | 需 `slow` + `network`，`--include-network` 显式启用 |
| B-1 PDF 风险 | 计划 | 1196 | **阻塞（软）** |
| B-2 HTML 抽取库风险 | 计划 | 1197 | **阻塞（硬）** |
| B1-6 归属标注 | `test_extraction_gate.py` | 1-24 | E-1/E-2/E-5 → B1-6（需真实网络）；E-9 → B1-5；E-10 → T6 |
| `--include-network` 实现 | `run_tv.py` | 66-68 | 仅 `print(...)`，不设环境变量 |

---

## 附录 B：本轮取证方法与边界声明

### B.1 已执行的只读操作

| 类型 | 次数 | 说明 |
|---|---|---|
| 文件读取（计划、测试、源码、报告） | 若干 | 全部为只读 |
| `grep` / `find` / `ls` / `sed` | 若干 | 全部为只读检索 |
| `git rev-parse` / `git status` | 2 | 只读 |
| **HTTP 请求** | **0** | **未发送任何网络请求** |
| 测试执行 | **0** | 未运行测试套件 |
| 驱动脚本执行 | **0** | 未运行 `b1_6_round2_probe.py` / `b1_6_round3_pdf_probe.py` |
| 文件写入 | **1** | 仅本报告 |

### B.2 遵守的边界

- ✅ 只读，未修改源码 / 测试 / 配置 / 文档 / 冻结 URL
- ✅ 未发送 HTTP 请求
- ✅ 未执行 T3
- ✅ 未访问 `D:\premier-league-bot`
- ✅ 未提交 Git commit
- ✅ 未重新测试已通过项目（直接引用既有实测报告与原始 JSON）
- ✅ 未改变 E-5 原始判据
- ✅ 未将 BLOCKED 改成 PASS
- ✅ 未把规则级证据描述成样本级实测（见 §4.3）

### B.3 未自行补充的规则

以下事项本轮**只记录事实，未提出新规则**：

1. "所有 E 项必须 PASS 才能通过 B1-6"——项目无此规定，本轮不新增。
2. "`T2_EXTRACTION_BASELINE.md` 缺失阻止 T3"——项目无此规定（第 720 行仅绑定 HTML 80%），本轮不新增。
3. "E-1/E-2/E-5 必须有可执行测试才能验收"——项目无此规定，本轮不新增。
4. "B1-6 的验收范围应包含哪些项"——项目无明文定义，本轮按测试 docstring + 负责人指令推定，并已在 §5.1 标注推定依据。

---

**报告结束。等待负责人验收。**
