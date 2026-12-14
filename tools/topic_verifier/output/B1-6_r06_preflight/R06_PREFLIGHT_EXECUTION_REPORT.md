# R-06 T3 前置自检与 Dry Run —— 执行报告

- **生成时间**：2026-11-11（UTC 03:45 之后）
- **执行目录**：`D:\yuewei-intelligence-dev`
- **权威依据**：`docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md` **§6.6**（577-606 行）
- **本轮性质**：T3 **启动前**的驱动可用性验证，**不是** T3 执行，**不产生** T3 业务证据
- **结论**：**CONDITIONAL PASS**（详见 §H）

> 本报告不内嵌自身 SHA256（自引用悖论）。指纹以外部记录为准。

---

## A. 执行边界

| 项 | 状态 |
|---|---|
| 访问生产目录 `D:\premier-league-bot` | **0 次** |
| HTTP / 真实网络请求 | **0 次**（见 §E.3 经验性证明） |
| 外部模型调用（DeepSeek 等） | **0 次** |
| Telegram 推送 | **0 次** |
| 正式情报数据写入 | **0 次** |
| 源码 / 测试 / 配置 / 冻结 URL 修改 | **0 处** |
| 原始 JSON / 脱敏副本修改 | **0 处** |
| 门禁文档修改 | **0 处** |
| 完整测试套件运行 | **未运行** |
| commit / push / stash / reset / 切分支 | **未执行** |
| 已有文件覆盖 | **0 次**（全部 `open(path,"x")` 排他创建） |

---

## B. R-06 权威要求清单

### B.1 §6.6.1 五项留证义务（原文逐条）

| # | 义务 | 原文要求 | 本轮落实 |
|---|---|---|---|
| 1 | **执行前自检** | T3 执行前**必须**运行脚本的 `--self-test`，确认驱动与业务代码的契约（函数签名）未漂移 | ✅ 两份脚本各执行 1 次，均 rc=0（§D） |
| 2 | **正式执行前试运行** | T3 正式执行前**必须**通过 `--dry-run`（不得跳过直接发请求） | ✅ 两份脚本各执行 1 次，均 rc=0（§E） |
| 3 | **记录脚本指纹** | **必须**记录本次实际执行脚本的 **SHA256**（含路径与字节数），写入当次执行记录 | ✅ 路径 + 字节数 + SHA256 全部落盘（§C、§F） |
| 4 | **原始结果落盘** | **必须**保存原始执行结果（原始 JSON），保证后续可复核、可重算 | ⚠️ **部分**：本轮无业务执行，仅落盘 self-test / dry-run 原始输出；T3 业务原始 JSON 须在 T3 首次执行时产生 |
| 5 | **缺证不得判通过** | **缺少上述任一必要证据，不得将本次 T3 执行认定为完整通过** | ✅ 本轮不判任何 T3 执行通过（本轮无 T3 执行） |

### B.2 §6.6.2 保留的其余有效条件

| 项 | 内容 | 本轮状态 |
|---|---|---|
| 风险① | 脚本位于 `D:\tmp\`，**不受版本控制**，机器清理即丢失 | **仍存在**（未迁入仓库） |
| 风险② | 未纳入 CI | **仍存在** |
| 风险③ | 换机后无法复现 | **仍存在** |
| 风险④ | 脚本与业务代码的契约（函数签名）**无自动校验** | **仍存在**（本轮为**人工触发**校验，非自动门禁） |
| 缓解① | 两个脚本 SHA256 已记录 | ✅ 本轮独立重算，与 §6.3 / T2 基线 §11.3 **完全一致** |
| 缓解② | 两脚本自身具备 `--self-test` 与 `--dry-run` | ✅ 实测可用（§D、§E） |
| 缓解③ | 原始 JSON 已全部落盘（10 个） | 未变更（本轮未触碰） |
| **关闭条件** | **C-4 标记机制实现（R-05 关闭）且驱动迁入仓库受版本控制** | ❌ **两项均未满足** |
| 当前判定 | `ACCEPTED`，**未关闭** | **维持未关闭** |

### B.3 §6.6.3 性质声明

> 6.6.1 是**文档层面的执行义务，不是代码中已实现的自动门禁**。

- 当前**没有任何**自动校验会拦截"未跑 `--self-test` / 未跑 `--dry-run` / 未记录 SHA256"的执行。
- 本轮执行的 self-test / dry-run 是**人工按文档触发**，**不构成**自动化门禁已落地。
- 本轮证据**不能**替代 T3 首次执行时须现场产生的业务证据。

---

## C. 脚本身份

| 项 | 第二轮驱动 | 第三轮 PDF 驱动 |
|---|---|---|
| 完整路径 | `D:\tmp\b1_6_round2_probe.py` | `D:\tmp\b1_6_round3_pdf_probe.py` |
| 字节数 | **19,419 B** | **18,353 B** |
| 行数 | 411 | 415 |
| SHA256 | `57ef4057882fe0a3bd9bffbe477cc4ffdcd204759aaff9411495d6f6d516fd07` | `9895920bc6677d838b92116c7d68f060c03d1955b88c149c18b1869a7c398cb8` |
| 与 §6.3 记录一致性 | ✅ 完全一致 | ✅ 完全一致 |
| 执行前后哈希 | ✅ 未变 | ✅ 未变 |
| 版本控制 | ❌ 仓库外 | ❌ 仓库外 |

### C.1 网络调用点静态定位

| 脚本 | 网络调用 | 所在函数 | 可达条件 |
|---|---|---|---|
| round2 | `acq.fetch_many(...)`（第 188 行） | `run_batch()` | 仅 `main()` 通过 `--execute` **且** `TV_INCLUDE_NETWORK=1` 后 |
| round2 | `acq.fetch(url)`（第 195 行，重试） | `run_batch()` | 同上 |
| round3 | `acq.fetch_many(urls)`（第 198 行） | `run()` | 仅 `main()` 通过 `--execute` **且** `TV_INCLUDE_NETWORK=1` 后 |
| round3 | `acq.fetch(url)`（第 206 行，重试） | `run()` | 同上 |

两份脚本均**未** `import requests`、**未**使用 `urlopen`。

### C.2 控制流（决定 self-test / dry-run 不可能联网）

```
round2 main():
  --self-test  → self_test();  return 0        # 在 fetch 分支之前返回
  --summarize  → summarize();  return 0
  --dry-run 或 非 --execute → dry_run(); return 0   # 默认即 dry-run
  # 以下仅在 --execute 且 TV_INCLUDE_NETWORK=1 时可达

round3 main():
  --self-test  → self_test();  return 0
  --summarize  → summarize();  return 0
  --dry-run 或 非 --execute → dry_run(); return 0
  # 以下仅在 --execute 且 TV_INCLUDE_NETWORK=1 时可达
```

`self_test()` 与 `dry_run()` 均**不包含任何写文件语句**（无 `write_text` / `open(...,"w")`），仅 `print()`。

---

## D. Self Test 完整结果

### D.1 第二轮驱动 `--self-test`

- 命令：`python D:\tmp\b1_6_round2_probe.py --self-test`
- 退出码：**0**；耗时：1,730 ms；stderr：**空**

```
=== SELF-TEST（合成对象，非样本；不联网） ===
字段数=28 缺失=无 多余=无
json 可序列化：通过
E-1: PASS 16/20
E-2: PASS 4/5
E-6: PASS | E-6R: PASS
边界断言：15/20→FAIL、ok→E-6/E-6R FAIL 均通过
重试覆盖与可序列化：通过（E-1 取重试后 20/20）
SELF-TEST 通过。
```

| # | 自检项 | 判据 | 结果 |
|---|---|---|---|
| 1 | 字段完整性 | 28 个必需字段，缺失=0、多余=0 | **PASS** |
| 2 | JSON 可序列化 | 无自引用/循环引用 | **PASS** |
| 3 | E-1 计数 | 16/20 → PASS | **PASS** |
| 4 | E-2 计数 | 4/5 → PASS | **PASS** |
| 5 | E-6 / E-6R | `extract_partial` → 两者 PASS | **PASS** |
| 6 | 边界：15/20 | 必须 FAIL | **PASS** |
| 7 | 边界：`ok` | E-6 与 E-6R 必须 FAIL | **PASS** |
| 8 | 重试覆盖 | retry 覆盖首次，E-1 取重试后 20/20，且可序列化 | **PASS** |

### D.2 第三轮 PDF 驱动 `--self-test`

- 命令：`python D:\tmp\b1_6_round3_pdf_probe.py --self-test`
- 退出码：**0**；耗时：1,787 ms；stderr：**空**

```
=== SELF-TEST（合成对象，非样本；不联网） ===
字段数=31 缺失=无 多余=无
正常 PDF → PASS；json 可序列化：通过
截断的 PDF → FAIL_TRUNCATED（即使 status=PARSER_UNAVAILABLE、detected_format=pdf）：通过
HTTP 200 + HTML → FAIL_NOT_PDF_MAGIC（http_ok 与 pdf_path_ok 已分离）：通过
HTTP 202 + 空体 → FAIL_HTTP：通过
HTTP 403 → FAIL_HTTP（非 PASS）：通过
magic 正确但 format=html → FAIL_FORMAT：通过
验收计数：4/5 → FAIL（passed=4，threshold=5）：通过
验收计数：5/5 → PASS：通过
SELF-TEST 通过。
```

| # | 自检项 | 判据 | 结果 |
|---|---|---|---|
| 1 | 字段完整性 | 31 个必需字段，缺失=0、多余=0 | **PASS** |
| 2 | 正常 PDF | → PASS，可序列化 | **PASS** |
| 3 | 截断 PDF | 必须 `FAIL_TRUNCATED`（即使 format=pdf、status=PARSER_UNAVAILABLE） | **PASS** |
| 4 | HTTP 200 + HTML | 必须 `FAIL_NOT_PDF_MAGIC`；`http_ok` 与 `pdf_path_ok` 分离 | **PASS** |
| 5 | HTTP 202 + 空体 | 必须 `FAIL_HTTP` | **PASS** |
| 6 | HTTP 403 | 必须 `FAIL_HTTP` | **PASS** |
| 7 | magic 正确但 format=html | 必须 `FAIL_FORMAT` | **PASS** |
| 8 | 验收计数 4/5 | 必须 FAIL，门槛不得下调 | **PASS** |
| 9 | 验收计数 5/5 | 必须 PASS | **PASS** |

### D.3 Self Test 判据

- **未生成任何文件**（`D:\tmp` 与仓库 output 目录前后快照差集均为空）。
- **未修改脚本**（执行前后 SHA256 相同）。
- **两项均无失败项**，无需修复，未触碰源码/测试。

---

## E. Dry Run 完整结果

### E.1 第二轮驱动 `--dry-run`

- 命令：`python D:\tmp\b1_6_round2_probe.py --dry-run`
- 退出码：**0**；耗时：1,821 ms；stderr：**空**

输出要点：

| 批次 | 条数 | 单批上限 | 判定 |
|---|---|---|---|
| a1 | 10 | 16 | ✅ 未超限 |
| a2 | 10 | 16 | ✅ 未超限 |
| b | 5 | 16 | ✅ 未超限 |
| js | 1 | 16 | ✅ 未超限 |
| c | — | — | 明确排除，不发送请求 |

- 合计基础请求数 **26**；最坏（每条 1 次重试）**52**。
- 落盘目录 `D:\tmp`（**本次未写入**）。
- 结尾显式输出：`DRY-RUN 结束，未调用 fetch_many。`

**publisher 身份判定（dry-run 输出）与冻结原始记录的逐条比对**：

| 槽位 | dry-run 判定 | 冻结记录 `publisher_id` | 一致 |
|---|---|---|---|
| A-01 ~ A-04 | `bbc.co.uk` SUPPORTED | `bbc.co.uk` | ✅ |
| A-05 ~ A-07 | `theguardian.com` SUPPORTED | `theguardian.com` | ✅ |
| A-08 / A-09 | `skysports.com` SUPPORTED | `skysports.com` | ✅ |
| A-10 / A-11 | `espn.com` SUPPORTED | `espn.com` | ✅ |
| A-12 / A-13 | `independent.co.uk` SUPPORTED | `independent.co.uk` | ✅ |
| A-14 / A-15 / A-19 | `standard.co.uk` SUPPORTED | `standard.co.uk` | ✅ |
| A-16 | `bbc.co.uk` SUPPORTED | `bbc.co.uk` | ✅ |
| A-17 | `nytimes.com` SUPPORTED | `nytimes.com` | ✅ |
| A-18 | `thetimes.com` SUPPORTED | `thetimes.com` | ✅ |
| A-20 | `dailymail.com` SUPPORTED | `dailymail.com` | ✅ |
| B-01 | `premierleague.com` SUPPORTED | `premierleague.com` | ✅ |
| B-02 | `thefa.com` SUPPORTED | `thefa.com` | ✅ |
| B-03 | `arsenal.com` SUPPORTED | `arsenal.com` | ✅ |
| B-04 | `unknown:gov.uk` **UNKNOWN** / `reliable=False` | `unknown:gov.uk` | ✅ |
| B-05 | `judiciary.uk` SUPPORTED | `judiciary.uk` | ✅ |
| A-JS-01 | `premierleague.com` SUPPORTED | `premierleague.com` | ✅ |

- 程序化比对结果：**26 条全部一致，不一致 0 条**。
- **意义**：这是比合成 self-test 更强的契约证据——离线 dry-run 在**真实样本**上复现了冻结记录的 `publisher_id`，说明注册表解析逻辑**未漂移**。
- **附带事实（非缺陷）**：B-04 被判 `UNKNOWN` / `reliable=False`，与 N-7「真正的 fail-closed 只发生在裸二级后缀（`.gov.uk`）」完全吻合；该条 `gate_passed=True`（抽取门槛不读 publisher 可靠性），冻结记录中亦为 `gate=True`，语义自洽。

### E.2 第三轮 PDF 驱动 `--dry-run`

- 命令：`python D:\tmp\b1_6_round3_pdf_probe.py --dry-run`
- 退出码：**0**；耗时：1,588 ms；stderr：**空**

| 项 | 实测输出 |
|---|---|
| `MAX_RESPONSE_BYTES` | `2097152`（2.0 MiB） |
| 单批上限 | 16；本组 5 条 |
| 样本 | C-01、C-03、C-04、C-06、C-07（5 份） |
| 明确不测 | C-02、C-05（GAP，按裁决保留，不寻找替代） |
| 合计基础请求数 | 5；最坏 10 |
| 落盘目录 | `D:\tmp`（**本次未写入**） |
| 结尾输出 | `DRY-RUN 结束，未调用 fetch_many。` |

**样本自检**（`_validate_samples()` 通过）：样本数 = 5；无重复槽位；5 ≤ 16；GAP 编号未混入；C-01 / C-03 / C-04 三份原冻结样本均在列，未被替换。

### E.3 零网络的经验性证明

Dry-run 与 self-test 各额外执行一次 **GUARDED** 变体（同一命令 + `PYTHONPATH` 注入阻断 socket 的 `sitecustomize`）：

| 命令对 | PRIMARY rc | GUARDED rc | stdout 完全相同 | 阻断异常触发 |
|---|---|---|---|---|
| round2 `--self-test` | 0 | 0 | ✅ | **否** |
| round2 `--dry-run` | 0 | 0 | ✅ | **否** |
| round3 `--self-test` | 0 | 0 | ✅ | **否** |
| round3 `--dry-run` | 0 | 0 | ✅ | **否** |

**阴性对照**（排除"守护未加载导致空验证"）：

- `sitecustomize` 确认从守护目录加载：`...\_socket_guard\sitecustomize.py`
- 探针 `socket.socket().connect(('127.0.0.1', 9))` 被拦截，返回 `GUARD_EFFECTIVE: NETWORK_BLOCKED_BY_R06_PREFLIGHT_GUARD`

**推论**：守护确实生效；4 次 GUARDED 执行在守护下输出与 PRIMARY 逐字节相同且未触发任何阻断 → 这 4 条代码路径**未创建任何套接字**。

**边界说明**：此证明覆盖 `--self-test` 与 `--dry-run` 两条路径，**不覆盖** `--execute`（本轮未执行，也不授权执行）。

### E.4 Dry Run 验证项对照

| 用户要求验证项 | 实测覆盖 |
|---|---|
| 输入参数 | ✅ argparse 正常解析；`--dry-run` 与默认行为同义 |
| 输入样本 | ✅ 26 条（第二轮）+ 5 条（第三轮）全部列出并校验 |
| 任务配置 | ✅ 单批上限 16、`MAX_RESPONSE_BYTES` 2 MiB 均正确读出 |
| 处理流程 | ✅ 逐条 publisher 归一化 + 批次上限校验 |
| 输出结构 | ✅ 落盘路径明确（`D:\tmp`），本次未写入 |
| 预期产物 | ✅ 声明为 `b1_6_round2_{batch}.json` / `b1_6_round3_c.json` |
| 停止条件 | ✅ 未达上限、无 GAP 混入、A 组槽位 20、B-05 URL 校验通过 |
| 失败处理 | ✅ 瞬时错误重试 1 次的判定函数已定义（本轮未触发） |

---

## F. 证据文件清单

目录：`D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_r06_preflight\`
（被 `.gitignore:247` 的 `tools/topic_verifier/output/` 忽略，属本地证据，**不构成对外发布位置**）

| # | 文件 | 字节 | SHA256 |
|---|---|---|---|
| 00 | `00_script_identity.json` | 417 | `3bcabb87e197d729feafc7b002ff41a703b07954a7c3072fc369c6b3f9866fb5` |
| 01 | `01_round2_self_test_PRIMARY.json` | 1,537 | `c530744995eb3ac5254a3a2e743249cbbf7440bd8ec2a57fb44c4a93a7f0357c` |
| 02 | `02_round2_self_test_GUARDED.json` | 1,654 | `f744a727621356b378b38a9c24db56722fb369aa0daf78f9d7b6379a88fb8153` |
| 03 | `03_round2_dry_run_PRIMARY.json` | 5,619 | `922fddae1182d018e8b8337ada4193d638c0c9faac7e42249b2216434cb2ecaf` |
| 04 | `04_round2_dry_run_GUARDED.json` | 5,736 | `302dbf8504b99ceb24348790210103ddc6afa22bac73935689f58307dc1d5d8f` |
| 05 | `05_round3_self_test_PRIMARY.json` | 1,827 | `097138214dc47bf300cabfa90f93b1386895789cf327b77241c05cc6ce1dd4df` |
| 06 | `06_round3_self_test_GUARDED.json` | 1,944 | `c86c86bf634f46c2ab90fa06f39440cdd7a2bad0dd1bc7a64f116e510322b769` |
| 07 | `07_round3_dry_run_PRIMARY.json` | 3,438 | `60c74ccac03f6c776233f28264f1492efeedb4dc8c09eff00288f7a0caccc798` |
| 08 | `08_round3_dry_run_GUARDED.json` | 3,555 | `0d61a5719921bc65574c5eed11a955c9c1ec4020c593bce9833b07892129829e` |
| 09 | `09_summary.json` | 2,657 | `c53606f20e90e990f77f233b4f8cecc25d2b6689f91eb3d6a55b64792c377186` |
| 10 | `10_socket_guard_negative_control.json` | 918 | `4ae6092e90de93444e30b3e0002286796beed8d883f049a51e1438050cefdeaf` |
| — | `run_evidence.py`（采集器） | 8,778 | `b2fdf173c2f5a603cd27b37cb009e748e2b289f2a7c414558e60811d3224c045` |
| — | `neg_control.py`（阴性对照） | 2,971 | `400ad137b7e8892a1c4611f869352f5f82f775177802715a6d15aed17ddecfa5` |
| — | `_socket_guard/sitecustomize.py` | 314 | `c26a1bbaa194804e48ac2ecb2e8a4d4c319ceddb21799fcf0bd08da9a0369320` |

全部文件均以 `open(path,"x")` 排他创建；`_socket_guard` 目录以 `mkdir(exist_ok=False)` 创建。**无任何文件被覆盖**。

---

## G. 未满足条件及风险

### G.1 未满足项

| # | 未满足项 | 性质 | 影响 |
|---|---|---|---|
| G-1 | R-06 **关闭条件**未满足：C-4 标记机制未实现（R-05 未关闭），驱动仍在仓库外 | **结构性** | R-06 **不能**标记 `CLOSED`，维持 `ACCEPTED` |
| G-2 | §6.6.1 义务 4「原始结果落盘」仅部分落实：本轮无 T3 业务执行，故无 T3 原始 JSON | **时序性** | 必须在 T3 首次执行时现场补齐 |
| G-3 | self-test / dry-run 为**人工触发**，非自动门禁 | **结构性**（同 §6.6.3） | 未来仍可能被跳过而无人拦截 |
| G-4 | 本轮证据仅覆盖 `--self-test` / `--dry-run` 路径，**未覆盖** `--execute` | **范围限制** | `--execute` 路径的正确性仍依赖 T3 首次执行现场验证 |
| G-5 | 换机不可复现、未纳入 CI | **结构性**（同 §6.6.2 风险②③） | 未缓解 |

### G.2 残余风险

1. **`--execute` 路径零验证**：本轮证明的是"不发请求"，而 `--execute` 分支（`run_batch()` / `run()`）本轮**一次也未执行**。该分支的正确性仅由历史两轮网络实测支撑，不在本轮证据范围内。
2. **驱动仍可被静默替换**：脚本位于 `D:\tmp\`，任何人改写后只要不重算 SHA256，外部无从察觉。本轮记录的是**当前时刻**的指纹，不具备持续保证能力。
3. **契约漂移的检测仍是人工的**：本轮 26/26 publisher 一致是强证据，但它依赖人工发起；若 T3 执行时跳过 self-test，无任何机制阻止。
4. **证据目录自身不受版本控制**：`tools/topic_verifier/output/` 被 git 忽略，证据仅存于本机，清理即丢失。这与 §6.6.2 风险①同源。

---

## H. R-06 最终裁决

### **CONDITIONAL PASS**

**理由（逐项对照 §6.6 原文）**：

| 判据 | 结果 |
|---|---|
| self-test 已执行且通过（义务 1） | ✅ 2/2 |
| dry-run 已执行且通过（义务 2） | ✅ 2/2 |
| 脚本 SHA256 + 路径 + 字节数已记录（义务 3） | ✅ 2/2 |
| 原始结果已落盘（义务 4） | ⚠️ 部分（无 T3 业务 JSON，本轮不存在该对象） |
| 零网络 / 零副作用 | ✅ 经验性证明（§E.3） |
| **关闭条件**（C-4 机制 + 驱动入库） | ❌ **两项均未满足** |

**裁决说明**：

- **不判 PASS**：R-06 的**关闭条件**明确要求「C-4 标记机制实现（R-05 关闭）**且**驱动迁入仓库受版本控制」，本轮两项均未满足，故不满足"全部要求均有真实执行证据"。
- **不判 BLOCKED**：脚本本身可用、参数与文档一致、dry-run 可证明不触发网络，**无阻断性问题**。
- **不得标记 `CLOSED`**：R-06 状态维持 **`ACCEPTED` / MEDIUM / 未关闭**，与 §6.6.2 一致。

**本轮结论的效力边界（必须同时声明）**：

1. Self Test 通过 **≠** Dry Run 通过（本轮两者分别独立执行，恰好均通过）。
2. Dry Run 通过 **≠** T3 已运行（本轮**未**执行 T3）。
3. 脚本可执行 **≠** 自动门禁已落地（§6.6.3）。
4. 本轮证据 **不构成** T3 启动授权。
5. 本轮证据 **不构成** 旧文件 `T3_STARTUP_RISK_REGISTER.md` 的 `SUPERSEDED` 授权。

---

## I. Git 分支、HEAD 与工作区变化

| 项 | 值 |
|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 执行前工作区条目 | **25** |
| 执行后工作区条目 | **25** |
| 分支/HEAD 变更 | **无** |
| 新增 Git 跟踪文件 | **0**（证据目录被 `.gitignore:247` 忽略） |
| 源码/测试/配置/文档改动 | **0** |

---

## 附：本轮执行的完整命令序列

```text
python D:\tmp\b1_6_round2_probe.py --self-test
python D:\tmp\b1_6_round2_probe.py --dry-run
python D:\tmp\b1_6_round3_pdf_probe.py --self-test
python D:\tmp\b1_6_round3_pdf_probe.py --dry-run
# 上述四条各追加一次 GUARDED 变体（PYTHONPATH=_socket_guard），共 8 次子进程
```

- 全部子进程环境均**剔除** `TV_INCLUDE_NETWORK`。
- 全部子进程均**未**传递 `--execute`。
- 全部子进程退出码：**0**。

---

**本轮未执行 T3，未发送 HTTP 请求，未调用外部模型，未写入正式数据，未进行 Telegram 推送，未修改源码、测试、配置或冻结 URL。**
