# B1-6 第二轮网络测试：前置预检报告

| 项 | 值 |
|---|---|
| 项目目录 | `D:\yuewei-intelligence-dev` |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 预检时间 | 2026-11-11 08:50（北京时间） |
| 预检性质 | **纯离线**。未发送任何 HTTP GET；未运行采集器；未运行测试套件 |
| 环境 | Python 3.13.14；`requests` 2.34.2 |
| 工作区 | `git status` **21 条**（1 条既有 `.gitignore` 修改 + 20 条未跟踪） |

---

## §1 结论：第二轮能否直接执行

**可以执行，但需先补一个仓库外的驱动脚本；业务代码无需任何修改。**

| 判断项 | 结论 |
|---|---|
| 业务代码是否需要改 | **不需要**。所需数据全部由现有公开函数提供（`fetch_many` / `extract_article` / `evaluate_extraction` / `to_record`） |
| 测试代码是否需要改 | **不需要** |
| 配置 / registry 是否需要改 | **不需要** |
| 驱动脚本是否需要改 | **需要**（第一轮脚本 `D:\tmp\b1_6_probe.py` 缺 2 个记录字段，见 §4）。该脚本在仓库外，不属业务代码，本轮**只报告不实施** |
| 是否存在阻塞 | **有 1 项非技术阻塞**：E-5 需要 2 条登录墙样本，当前只有 1 条（P-1）且未验证 → **E-5 在第二轮无论如何无法 PASS** |

---

## §2 每组样本数量与执行顺序

| 顺序 | 组 | 条数 | 批次数 | 说明 |
|---|---|---|---|---|
| 1 | A 组 第一批 | 10 | 1 批 | 原 A-01…A-10（全部保留） |
| 2 | A 组 第二批 | 10 | 1 批 | A-11、A-12、A-13、**N-1、N-2、N-3**、**P-1**、**A-18（原 Times）**、A-19、A-20 |
| 3 | B 组 | 5 | 1 批 | B-01…B-05（B-05B 仍为备用，不纳入分母） |
| 4 | A-JS-01 | 1 | 1 批 | 独立记录，不计入 E-1 |
| 5 | C 组（**仅在明确纳入时**） | 3 | 1 批 | C-01、C-03、C-04，仅诊断，不解析正文 |

**A 组 20 条构成**（与候选清单一致）：17 条原样本 + N-1/N-2/N-3 + P-1 + A-18（原 The Times）。
**替换关系**：A-14←N-1、A-15←N-2、A-16←N-3、A-17←P-1；**A-18 不替换**；P-2 仍 GAP。

**单批上限**：A 组按 **10 + 10** 分批（≤ `MAX_REQUESTS_PER_TOPIC=16`），B 组 5 条单批，JS 单条单批，C 组 3 条单批。**常量不修改。**

---

## §3 执行入口与准确命令

### 3.1 入口事实（已核实）

| 入口 | 事实 | 能否直接用 |
|---|---|---|
| `fetch_many(urls, max_requests=16)` | 串行，逐条隔离失败；超 16 条**抛 `ValueError`** | 可用于取传输层结果，但**不产出 Record** |
| `fetch_records(urls, extractor=...)` | 接收 extractor，内部 `to_record()` | 可用，但**丢弃** `http_status`/`content_type`/`body_len`/`sha256`/`redirects` |
| `fetch_articles(urls)` | **官方通路**：fetch → 抽取 → Record（含标题/时间） | 可用，但同样**丢弃**传输层元数据 |
| `run_tv.py --include-network` | **只打印一行提示，不设置 `TV_INCLUDE_NETWORK`**（`tests/topic_verifier/run_tv.py:67-68`） | **不能作为网络开关** |
| 真正的网络开关 | 环境变量 `TV_INCLUDE_NETWORK=1`（测试用例读取） | 用于测试套件，**不用于本轮的样本实测** |

> 因此第二轮的**唯一可行组合**是：`fetch_many`（拿传输层全字段）+ 逐条 `extract_article` / `evaluate_extraction`（拿质量三判据）+ `to_record(raw_text=...)`（拿最终 `fetch_status` 与 `publisher_id`）。三者都是现有公开函数，**无需改业务代码**。

### 3.2 建议命令（驱动脚本需先创建，仓库外）

```bash
cd /d/yuewei-intelligence-dev

# A 组两批（串行，每批 10 条）
TV_INCLUDE_NETWORK=1 python D:\tmp\b1_6_round2_probe.py a1
TV_INCLUDE_NETWORK=1 python D:\tmp\b1_6_round2_probe.py a2

# B 组 5 条
TV_INCLUDE_NETWORK=1 python D:\tmp\b1_6_round2_probe.py b

# A-JS-01 独立样本
TV_INCLUDE_NETWORK=1 python D:\tmp\b1_6_round2_probe.py js

# C 组 3 条（仅在负责人明确纳入时执行）
TV_INCLUDE_NETWORK=1 python D:\tmp\b1_6_round2_probe.py c
```

> `TV_INCLUDE_NETWORK=1` 按指令设置；本轮实测**不走测试套件**，该变量不影响脚本行为，仅作为「已授权网络」的显式标记。

---

## §4 脚本与字段缺陷（共 7 项）

### 4.1 字段覆盖核对

| 需求字段 | 数据来源 | 第一轮是否记录 | 第二轮 |
|---|---|---|---|
| 原始 URL | `FetchOutcome.url` | ✅ | ✅ |
| 最终 URL | `FetchOutcome.final_url` | ✅ | ✅ |
| 重定向链 | `FetchOutcome.redirects` | ✅ | ✅ |
| HTTP 状态码 | `FetchOutcome.http_status` | ✅ | ✅ |
| Content-Type | `FetchOutcome.content_type` | ✅ | ✅ |
| 响应体长度 | `len(outcome.body)` / `content_length` | ✅ | ✅ |
| SHA256 | `FetchOutcome.body_sha256` | ✅ | ✅ |
| 是否截断 | `FetchOutcome.truncated` | ✅ | ✅ |
| 抽取正文字符数 | `ExtractionGate.char_count` | ✅ | ✅ |
| 段落数 | `ExtractionGate.paragraph_count` | ✅ | ✅ |
| `FetchOutcome.status` | `FetchOutcome.status` | ✅ | ✅ |
| **最终 `to_record().fetch_status`** | `Record.fetch_status` | ❌ **未记录** | **需补（D-1）** |
| `record.publisher_id` | `Record.publisher_id` | ❌ 未记录 | **需补（D-2）** |
| 错误类型与原因 | `error_kind` / `error_detail` | ✅ | ✅ |
| 验收项对应结果 | 人工汇总 | ❌ 无自动汇总 | **需补（D-3）** |

### 4.2 缺陷清单

| 编号 | 缺陷 | 影响 | 处置 |
|---|---|---|---|
| **D-1** | 第一轮脚本只记 `FetchOutcome.status`，**未记 `to_record().fetch_status`** | 正是第一轮 E-6 判错层级的直接原因；不补则第二轮会重犯 | 驱动脚本补 `to_record()` 结果（仓库外，未实施） |
| **D-2** | 未记 `record.publisher_id` | 无法在结果中直接核对「身份」与「可靠性」两列 | 同上，`to_record()` 一并产出 |
| **D-3** | 无验收项自动汇总 | E-1/E-2/E-5 需人工数 | 脚本末尾按门槛输出计数块（仅计数，不判定口径） |
| **D-4** | **响应体未落盘**（只存 `body_len`/`sha256`） | 事后**无法样本级重放** `extract_article`（已导致 §5.5 的 DERIVED 结论） | 建议第二轮**可选**保存 body 到 `output/B1-6_round2_raw/bodies/`（20 条约 6–8MB，已被 `.gitignore` 忽略）。**是否保存需负责人决定** |
| **D-5** | HTTP **202** 的 `error_kind` 为泛化的 `http_error` | 结果正确（判 `fetch_blocked`），但原因不精确，报告需靠 `http_status` 补 | **不改业务代码**；报告层按 `http_status` 归类 |
| **D-6** | `fetch_many` **无 extractor 参数** | 不能一步拿到 Record | 手动组合三步（§3.1），**不算缺陷，属 API 形状** |
| **D-7** | `run_tv.py --include-network` 是**空开关** | 误用会以为开了网络实际没开 | 报告中明确禁用该开关 |

---

## §5 是否需要代码修改

| 范围 | 结论 |
|---|---|
| `tools/topic_verifier/acquisition.py` | **不需要修改** |
| `tools/topic_verifier/` 其他模块 | **不需要修改** |
| `tests/topic_verifier/*` | **不需要修改** |
| 配置 / registry | **不需要修改** |
| 驱动脚本（`D:\tmp\b1_6_round2_probe.py`，仓库外） | **需要新建**，相对第一轮脚本增加：① 调 `to_record(raw_text=ext.text)` 并记 `fetch_status`、`publisher_id`；② 末尾输出验收计数块；③ 可选保存 body 与 `body_sha256` 复算校验 |

> 驱动脚本不属于业务代码、测试代码或配置；本轮按指令**只报告不实施**。

---

## §6 网络请求数量预估

| 阶段 | 样本 | 基础请求 | 最坏（每条允许 1 次重试） |
|---|---|---|---|
| A 组 第一批 | 10 | 10 | 20 |
| A 组 第二批 | 10 | 10 | 20 |
| B 组 | 5 | 5 | 10 |
| A-JS-01 | 1 | 1 | 2 |
| **小计（不含 C）** | **26** | **26** | **52** |
| C 组（可选） | 3 | 3 | 6 |
| **总计（含 C）** | **29** | **29** | **58** |

**说明**：重试仅对瞬时错误（`timeout_*` / `request_error` / `connection_refused` / `http_5xx`）开放 1 次，401/403/202 不重试。第一轮实际为 30 次（29 基础 + 1 次重试），可作参照。

---

## §7 验收门槛（全部保留原值，不放宽）

| 项 | 门槛 | 第二轮可达性 | 判定口径 |
|---|---|---|---|
| **E-1** | 20 条中 **≥16** 通过 | **可达**（但 A-18 预期失败 → 其余 19 条中最多再失败 3 条） | 「通过」= `ExtractionGate.passed`（≥500 字符 + ≥3 段 + span ≥80 连续片段），**不看 `fetch_status`** |
| **E-2** | 5 条中 **≥4** 通过 | **可达**（第一轮 4/5） | 同上三判据 |
| **E-5** | **2 条**登录墙判 `fetch_blocked` | **不可达**：仅 P-1 一条候选且未验证；P-2 为 GAP；A-18 不计入；按裁决禁止用 403 反爬顶替 | 状态必须为 `fetch_blocked`，且不得为 200 + 短正文 |
| **E-6** | JS 页**恰好** `extract_partial` | 可达（A-JS-01 现有证据为 DERIVED） | `Record.fetch_status == "extract_partial"` |
| **E-6R** | JS 页**不得为 `ok`** | 可达 | `Record.fetch_status != "ok"` |
| **E-7R / E-8R** | **5 份** PDF 判 `PARSER_UNAVAILABLE` | **不可达**：仅 3 份候选（C-02、C-05 为 GAP），门槛不降 | 状态必须为 `PARSER_UNAVAILABLE` 且无正文 |

**必须提前告知的结论**：即使第二轮全部顺利，**E-5 与 E-7R/E-8R 仍不可能 PASS**。第二轮的现实目标是：**E-1 转 PASS、E-2 维持 PASS、E-6/E-6R 由 DERIVED 升级为实测确认**。

---

## §8 工作区变化与 SHA256

| 项 | 值 |
|---|---|
| `git status` 条数 | **21**（与预检前一致） |
| 受版本控制文件的变更 | 仅 `.gitignore`（**4 行新增，B1-4 既有变更，本轮未触碰**） |
| 本轮新增文件 | `tools/topic_verifier/output/B1-6_SECOND_ROUND_PRECHECK_REPORT.md`（本文件，位于 `.gitignore:247` 忽略目录内） |
| 未修改 | 业务代码、测试代码、配置、registry、第一轮冻结文件、第一轮实测报告、第二轮候选清单 |

### 8.1 关键文件 SHA256（预检时快照）

| 文件 | SHA256 |
|---|---|
| `output/B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md` | `5b5a5ea1ccf2fd73463900f8cffef08f40342643db1764d17903cf42d8d43ca4` |
| `output/B1-6_PARTIAL_NETWORK_TEST_REPORT.md` | `9b99049f4debcd76b7376b716bdfd4dda8b6676d1238d6b366af8600d3c41cef` |
| `output/B1-6_URL_FREEZE_CANDIDATES.md` | `3496786648162660db21b7817eac4a67e01b9d00618b34951b2bde64d3344449` |
| `output/B1-6_URL_FREEZE_AUDIT.md` | `ea8333a4081ffcb8fc19d487b96f177b443b041d5132fe4052ff5d09c4ecaf6f` |
| `output/B1-6_partial_test_raw/b1_6_a1.json` | `040d565bd585617c22c61a0418961696f15254d10574015c0c538d268774cfa8` |
| `output/B1-6_partial_test_raw/b1_6_a2.json` | `6803394b88d4b02709823e1b53c1480ca72168292b79d343407802aba3548f4d` |
| `output/B1-6_partial_test_raw/b1_6_b.json` | `da4971f1d8bf22d69e07508b542ea22e30c895b3acbdff20a5e1523a31d83817` |
| `output/B1-6_partial_test_raw/b1_6_c.json` | `16b1b4393b2cebae774ab7f938623c4b434cd770740faff14b5dd1308e5f2400` |
| `output/B1-6_partial_test_raw/b1_6_js.json` | `75e73d8a28771cdcdf99c13f8cc2e8962beee6bf70998d8444c37c73b8708cfa` |

### 8.2 冻结常量（预检实测，未修改）

```
MAX_REQUESTS_PER_TOPIC = 16
MAX_RESPONSE_BYTES     = 2097152
MIN_ARTICLE_CHARS      = 300      # 状态门槛：ok / extract_partial
GATE_MIN_CHARS         = 500      # 质量门槛
GATE_MIN_PARAGRAPHS    = 3
MIN_PARAGRAPH_CHARS    = 40
SPAN_MIN_CHARS         = 80
FetchStatus 七值         = ok / extract_partial / fetch_blocked / timeout /
                          PARSER_UNAVAILABLE / unsupported_format / manual_paste
```

---

## §9 待负责人确认的 3 项（不代裁）

| # | 事项 | 选项 |
|---|---|---|
| 1 | **C 组是否纳入第二轮** | 甲 纳入（+3 请求，可确认 3 份 PDF 的实际体积与 `PARSER_UNAVAILABLE`，但 E-7R/E-8R 仍 BLOCKED）/ 乙 不纳入 |
| 2 | **是否落盘响应体**（D-4） | 甲 保存（约 6–8MB，可支持事后重放）/ 乙 不保存（维持第一轮做法，接受 DERIVED 级证据） |
| 3 | **E-5 的处置** | 甲 接受第二轮 E-5 必为 BLOCKED / 乙 授权发现第 2 条登录墙样本（需额外检索授权） |

---

## §10 本轮边界声明

1. **零网络请求**：未发送任何 HTTP GET；未运行采集器；未运行测试套件。
2. 未修改业务代码、测试代码、配置、registry、第一轮报告、原始冻结文件、第二轮候选清单。
3. 未访问 `D:\premier-league-bot`；未 commit；未进入 T3。
4. 未放宽任何验收门槛；未把「未验证」写成「已验证」。
