# B1-6 第二轮网络实测报告

- 分支：`feat/topic-verifier-v22-t2-acquisition`
- 基线 HEAD：`f8c0ce4461f63190a79de21933c4f9ea72823de1`
- 执行时间：2026-11-11 09:08 ~ 09:09（GMT+8）
- 驱动脚本：`D:\tmp\b1_6_round2_probe.py`（411 行，SHA256 `57ef4057882fe0a3bd9bffbe477cc4ffdcd204759aaff9411495d6f6d516fd07`）
- 授权依据：用户本轮明确授权；`TV_INCLUDE_NETWORK=1` 与 `--execute` 双重开关同时满足

---

## 1. 执行概况

| 批次 | 样本数 | 基础请求 | 重试次数 | 实际请求 | 返回码 | 结果文件 |
|---|---|---|---|---|---|---|
| `a1` | 10 | 10 | 0 | **10** | 0 | `b1_6_round2_a1.json` |
| `a2` | 10 | 10 | 0 | **10** | 0 | `b1_6_round2_a2.json` |
| `b` | 5 | 5 | **1**（B-02） | **6** | 0 | `b1_6_round2_b.json` |
| `js` | 1 | 1 | 0 | **1** | 0 | `b1_6_round2_js.json` |
| `c` | 0 | 0 | 0 | **0** | — | 未纳入，未请求 |
| **合计** | **26** | **26** | **1** | **27** | — | 4 个文件 |

- 实际请求 **27 次**（26 基础 + 1 次重试），远低于理论上限 52。
- 全程串行，无并发；未设代理、未改 UA、未伪装浏览器。
- 单批均 ≤ `MAX_REQUESTS_PER_TOPIC=16`，未触发 `fetch_many` 的 `ValueError`。
- **无任何批次中止或异常退出**，四批均 `EXIT=0`。

---

## 2. 逐项验收结论（先给结论）

| 验收项 | 门槛 | 实测 | 结论 |
|---|---|---|---|
| **E-1** | 20 条新闻，≥16 通过 | **18 / 20** | ✅ **PASS** |
| **E-2** | 5 个官方页面，≥4 通过 | **4 / 5** | ✅ **PASS** |
| **E-5** | 2 个真实登录墙样本 | 0 个有效样本（P-1 为 403 拒绝，P-2 仍 GAP） | ⛔ **BLOCKED** |
| **E-6** | A-JS-01 恰好 `extract_partial` | `record_fetch_status = extract_partial` | ✅ **PASS** |
| **E-6R** | A-JS-01 不为 `ok` | `extract_partial` ≠ `ok` | ✅ **PASS** |
| **E-7R / E-8R** | 5 份 PDF | 本轮未测，候选仅 3 份 | ⛔ **BLOCKED** |

**总判定：本轮可判定项 4 项全部 PASS（E-1、E-2、E-6、E-6R）；2 项维持 BLOCKED（E-5、E-7R/E-8R）。B1-6 整体仍不能判为 PASS**，因两项阻塞项的门槛未满足，且门槛不得下调。

---

## 3. 每个样本的完整记录

### 3.1 主表（传输层 / 入库层 / 质量门槛）

> `outcome` = `fetch_outcome_status`（传输层）；`record` = `record_fetch_status`（入库层）；`gate` = `ExtractionGate.passed`。
> B-02 行显示**重试后**的结果，两次尝试见 §5.3。

**a1 批次**

| 槽位 | 候选 | HTTP | 字节 | 截断 | 字符 | 段 | 提取原因 | outcome | record | gate | Publisher ID |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A-01 | A-01 | 200 | 405,721 | 否 | 2,866 | 17 | `ok` | `ok` | `ok` | ✅ | `bbc.co.uk` |
| A-02 | A-02 | 200 | 481,126 | 否 | 6,590 | 46 | `ok` | `ok` | `ok` | ✅ | `bbc.co.uk` |
| A-03 | A-03 | 200 | 448,447 | 否 | 4,922 | 39 | `ok` | `ok` | `ok` | ✅ | `bbc.co.uk` |
| A-04 | A-04 | 200 | 439,333 | 否 | 5,561 | 40 | `ok` | `ok` | `ok` | ✅ | `bbc.co.uk` |
| A-05 | A-05 | 200 | 477,960 | 否 | 5,054 | 15 | `ok` | `ok` | `ok` | ✅ | `theguardian.com` |
| A-06 | A-06 | 200 | 375,171 | 否 | 9,283 | 11 | `ok` | `ok` | `ok` | ✅ | `theguardian.com` |
| A-07 | A-07 | 200 | 343,787 | 否 | 10,109 | 21 | `ok` | `ok` | `ok` | ✅ | `theguardian.com` |
| A-08 | A-08 | 200 | 288,082 | 否 | 1,554 | 9 | `ok` | `ok` | `ok` | ✅ | `skysports.com` |
| A-09 | A-09 | 200 | 311,014 | 否 | 4,360 | 31 | `ok` | `ok` | `ok` | ✅ | `skysports.com` |
| A-10 | A-10 | 200 | 136,620 | 否 | 1,559 | 9 | `ok` | `ok` | `ok` | ✅ | `espn.com` |

**a2 批次**

| 槽位 | 候选 | HTTP | 字节 | 截断 | 字符 | 段 | 提取原因 | outcome | record | gate | Publisher ID |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A-11 | A-11 | 200 | 132,841 | 否 | 5,183 | 18 | `ok` | `ok` | `ok` | ✅ | `espn.com` |
| A-12 | A-12 | 200 | 302,871 | 否 | 4,536 | 37 | `ok` | `ok` | `ok` | ✅ | `independent.co.uk` |
| A-13 | A-13 | 200 | 303,748 | 否 | 5,766 | 17 | `ok` | `ok` | `ok` | ✅ | `independent.co.uk` |
| A-14 | **N-1** | 200 | 234,561 | 否 | 1,527 | 9 | `ok` | `ok` | `ok` | ✅ | `standard.co.uk` |
| A-15 | **N-2** | 200 | 237,025 | 否 | 1,578 | 13 | `ok` | `ok` | `ok` | ✅ | `standard.co.uk` |
| A-16 | **N-3** | 200 | 492,248 | 否 | 9,927 | 63 | `ok` | `ok` | `ok` | ✅ | `bbc.co.uk` |
| **A-17** | **P-1** | **403** | **0** | 否 | 0 | 0 | `no_body` | **`fetch_blocked`** | **`fetch_blocked`** | ❌ | `nytimes.com` |
| **A-18** | A-18 | 200 | 264,815 | 否 | **50** | **1** | `ok` | `ok` | **`extract_partial`** | ❌ | `thetimes.com` |
| A-19 | A-19 | 200 | 237,478 | 否 | 1,724 | 14 | `ok` | `ok` | `ok` | ✅ | `standard.co.uk` |
| A-20 | A-20 | 200 | 772,007 | 否 | 3,518 | 21 | `ok` | `ok` | `ok` | ✅ | `dailymail.com` |

**b 批次**

| 槽位 | 候选 | HTTP | 字节 | 截断 | 字符 | 段 | 提取原因 | outcome | record | gate | Publisher ID |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B-01 | B-01 | 200 | 100,192 | 否 | 6,283 | 32 | `ok` | `ok` | `ok` | ✅ | `premierleague.com` |
| B-02 | B-02 | 200 | 184,524 | 否 | 5,343 | 15 | `ok` | `ok` | `ok` | ✅ | `thefa.com` |
| B-03 | B-03 | 200 | 230,666 | 否 | 2,921 | 12 | `ok` | `ok` | `ok` | ✅ | `arsenal.com` |
| B-04 | B-04 | 200 | 79,771 | 否 | 5,934 | 20 | `ok` | `ok` | `ok` | ✅ | **`unknown:gov.uk`** |
| **B-05** | B-05 | **202** | **0** | 否 | 0 | 0 | `no_body` | **`fetch_blocked`** | **`fetch_blocked`** | ❌ | `judiciary.uk` |

**js 批次**

| 槽位 | 候选 | HTTP | 字节 | 截断 | 字符 | 段 | 提取原因 | outcome | record | gate | Publisher ID |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **A-JS-01** | A-JS-01 | 200 | **86,752** | 否 | **0** | 0 | **`no_container`** | `ok` | **`extract_partial`** | ❌ | `premierleague.com` |

### 3.2 响应体 SHA256（全值）

| 槽位 | SHA256 |
|---|---|
| A-01 | `8803971ae3fd8617abcb04ecdb5bb612010b003b7235e3ab68a8c91c22f7ddae` |
| A-02 | `fb2b375f7700cff9c65cc6413965392e99561790b6ebaa26c5b11ccd1f0ebbf1` |
| A-03 | `18bbe2b1d6bcd4986abc19607c7a2f322d95826e176653439acd86abe4b4e058` |
| A-04 | `8bde9ccc6dea9db86b45603d694ce0314b476e6e7e3af62028bcb0259e2afb61` |
| A-05 | `2162af39cae94e3936e499bb1caa3085c9ce4fa717b872f46a047c3f2f63a3b7` |
| A-06 | `14459a0b7370a125d133a54db1b6654466607882f14ef38e664813af6933646f` |
| A-07 | `4abd1d13625711e1e153f0ccef05f9fc854d46aab3e7abee1aabfac29f7f26bf` |
| A-08 | `92f5f9c6bf06040daf9bb6766831e3d4839685ad5bd0b8be029950a03caebd74` |
| A-09 | `323b236b5fb1d8f68cef4dc02e8d5105207938da5d7abfeea50b88cdd8f90a09` |
| A-10 | `1542ab82d96bff68f182d5bbb47d248a4435d9bf864c680797db79be92134c2b` |
| A-11 | `968253a798a8043bb7b58bc354aa72c5e085d6717f0913dad0bbdb45c44c55a0` |
| A-12 | `d90d303ad2aba5f74ccfb4b9e1fbf8bd42d683fd3707194e0ed998f49fb63625` |
| A-13 | `cd0b471b21cb068d038d520bf57027da78dc285d4eb95f116c99fc3b53ba2e77` |
| A-14 | `6c914360206e1b62ae4d2b550732278eba0ced49dc4fa83a5494b58b2f93b01e` |
| A-15 | `8bbdf0721ede53d4ae832808f6eef2b05d16f79943d8ef1a9cc200f327eb950e` |
| A-16 | `6656b89a275d10248c75aabc20387e9dc33f3271884a6113fdee19159fff4a4e` |
| A-17 | *（无响应体，HTTP 403）* |
| A-18 | `75109734afcc50ca2e1570dbc106dedc3ebedae1105cf83e42b09a6c004dcc30` |
| A-19 | `d08086b386d5f8b7eed91990ce0dd8bd0005e0c11c1ba76111b8d97d57bc8e73` |
| A-20 | `0c009236eed8bfe244fe50553c297241778aca44e697cb87e36f1a899ec53b0f` |
| B-01 | `332123d69f489f10707f027902ce21e18960e92aba076bb2c9bce283ca0a5cff` |
| B-02 | `47d0644b3bef6d017017c582575f4c65720335f556d16765b5ed50129c1f6fe9`（重试后） |
| B-03 | `d293d36b36ffbe7a35ed4a78954610536e52609b12a1f836a19c12b25cb91d9d` |
| B-04 | `e6c1454585be6acf09eb28fc11c44cde2a65dafd41e69a551b8aed1de4b70d6a` |
| B-05 | *（无响应体，HTTP 202）* |
| A-JS-01 | `46a3fb8120419ab8b1f70ae0b744df4e0e4b40c7c94fc4b0ee8a63e6409fc2d3` |

### 3.3 三点必须说明

1. **A-18 的 `outcome=ok` 而 `record=extract_partial`**，正是双层口径的体现：`fetch()` 在 HTTP 200 且响应体非空时返回 `ok`；`to_record()` 检测到正文仅 50 字符（< `MIN_ARTICLE_CHARS=300`）后降级为 `extract_partial`。**只看传输层会误判为成功**，故验收必须读 `record_fetch_status`。
2. **A-JS-01 同样如此**：200 + 86,752 字节，但抽取器判定 `no_container`（未找到正文容器），正文 0 字符 → 降级为 `extract_partial`。
3. **B-04 的 `unknown:gov.uk` 是 fail-closed 的正确结果**：`.gov.uk` 属裸二级后缀，注册表拒绝归类。其 `ExtractionGate.passed=True`，故计入 E-2 通过；但 Publisher ID 保持 UNKNOWN，不得美化为已知发布者。

---

## 4. E-1 明细（分母固定 20）

| 槽位 | 结果 | gate | 说明 |
|---|---|---|---|
| A-01 ~ A-16 | 通过 16 条 | ✅ | 含替换候选 N-1 / N-2 / N-3 |
| A-17（P-1） | **失败** | ❌ | HTTP 403，`fetch_blocked`，无响应体 |
| A-18 | **失败** | ❌ | HTTP 200 但正文 50 字符 / 1 段，`extract_partial` |
| A-19 | 通过 | ✅ | — |
| A-20 | 通过 | ✅ | — |

**通过数 18 / 分母 20 = 90%，门槛 ≥16 → PASS。**

- A-18 按负责人裁决**保留在分母中**，未替换、未剔除，计为失败样本。
- A-17（P-1）为替换后的登录墙候选，实测失败，同样如实计入分母。
- 剩余容错额度 2 条，实际用掉 2 条，**恰好在门槛之上通过**。
- 出版商分布：`bbc.co.uk` 5、`standard.co.uk` 3、`theguardian.com` 3、`skysports.com` 2、`espn.com` 2、`independent.co.uk` 2、`nytimes.com` 1、`thetimes.com` 1、`dailymail.com` 1 —— 共 **9 家**不同出版商，非单一站点堆叠。

---

## 5. 失败、超时、异常及其证据

### 5.1 A-17（P-1，The Athletic / nytimes.com）—— HTTP 403

```
http_status       = 403
body_bytes        = 0
fetch_outcome_status = fetch_blocked
record_fetch_status  = fetch_blocked
error_kind        = http_403
extraction_reason = no_body
gate_passed       = False
elapsed_ms        = 665
```

**证据边界（必须严守）**：403 表示服务端**拒绝访问**，但**无法区分**「订阅付费墙」与「反爬虫拦截」。因此：

- 该样本**不能**作为「真实登录墙样本」计入 E-5；
- 也不得反过来说「已证实是反爬」——两者均无证据；
- 唯一可确认的事实是：该 URL 在只读 GET 下返回 403，未取得正文。

### 5.2 B-05（judiciary.uk）—— HTTP 202

```
http_status       = 202
body_bytes        = 0
fetch_outcome_status = fetch_blocked
record_fetch_status  = fetch_blocked
error_kind        = http_error
extraction_reason = no_body
```

**已知精度缺陷（第一轮已登记，本轮复现）**：`_status_for_http()` 的分支为 403 / 404 / 5xx / 其余 4xx / 3xx / 兜底，**没有 202 分支**，故 202 落入兜底 `http_error`。判定结果（`fetch_blocked`）正确，但 `error_kind` 不精确。本轮**未修改代码**，按指令仅记录。

### 5.3 B-02（thefa.com）—— 超时后重试成功

| 尝试 | HTTP | 字节 | outcome | record | gate | error_kind | 耗时 |
|---|---|---|---|---|---|---|---|
| 首次 | — | 0 | `timeout` | `timeout` | ❌ | `timeout_read` | 15,523 ms |
| 重试（间隔 2s） | 200 | 184,524 | `ok` | `ok` | ✅ | — | 1,737 ms |

- 首次错误详情：`ReadTimeout: HTTPSConnectionPool(host='www.thefa.com', port=443): Read timed out. (read timeout=15.0)`
- 属**瞬时错误**，符合「仅瞬时错误允许重试 1 次」的规则。
- 重试时重定向链完整记录：`http://…` → `https://…`（原始冻结的 `http://` 入口被保留，未预先改写）。
- 两次结果均完整保留在 JSON 中（`retry` 字段）。

### 5.4 A-JS-01 —— 抽取失败但状态为 `extract_partial`

```
http_status       = 200
body_bytes        = 86,752
extraction_reason = no_container
char_count        = 0
paragraph_count   = 0
fetch_outcome_status = ok
record_fetch_status  = extract_partial
gate_passed       = False
```

**证据分级**：
- 「HTTP 200、86,752 字节、正文 0 字符、`no_container`」= **MEASURED**（本轮实测）；
- 「`record_fetch_status = extract_partial`」= **MEASURED**（本轮实测，不再是第一轮的规则推导）；
- 「正文依赖客户端 JS 渲染」= **NOT VERIFIED**。`no_container` 只证明「静态 HTML 中未找到可识别正文容器」，**不等于**证明正文由 JS 生成——也可能是容器识别规则不匹配该页面结构。此区分必须在后续报告中保持。

### 5.5 其他异常

**无。** 除上述 4 项外，其余 22 个样本均 HTTP 200、未截断、无错误。

---

## 6. 输出文件路径与 SHA256

目录：`D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_round2_raw\`

| 文件 | 行数 | 大小 | SHA256 |
|---|---|---|---|
| `b1_6_round2_a1.json` | 366 | 16,374 B | `01515edaa310e99728e848f7aee62601bfb94f01165883f4893e453ce02c87de` |
| `b1_6_round2_a2.json` | 367 | 16,060 B | `88fb513fcb75d38b10dec9c18da62482ea7d0d1391f178dda2fb3ecbcb622f04` |
| `b1_6_round2_b.json` | 237 | 9,817 B | `1fa487249cfa1262d2106046af13f752915faf2a1e08743b7ebfce5685114ed4` |
| `b1_6_round2_js.json` | 78 | 2,561 B | `ea2396181d788a563bb5cb4e3503bb1ef1b15d4ac393b5b9bfb128374a0da83c` |

**正文留存合规性核验**（逐文件程序化检查）：

| 文件 | 含 `body` 字段 | 最长字符串 | `debug_snippet` 上限 |
|---|---|---|---|
| a1 | 否 | 200 | 200 |
| a2 | 否 | 200 | 200 |
| b | 否 | 200 | 200 |
| js | 否 | 88 | 0 |

→ **未保存任何完整 HTTP 响应正文**，调试摘要严格 ≤200 字符，符合指令要求。

---

## 7. Git 状态（确认代码未被修改）

| 项 | 值 |
|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1`（**未变**） |
| `git status` 条目数 | **21**（与执行前完全一致） |
| 新增/修改的源码 | **无** |
| 未提交 commit | **无**（未执行 commit） |

`git status` 全部 21 条均为**本轮之前既存**的未跟踪/已修改项（`.gitignore` 修改 + 8 个 patch/报告 + 5 个测试 + 4 个源码），本轮**未新增任何仓库内文件**：

- 结果文件位于 `tools/topic_verifier/output/`，该目录被 `.gitignore:247` 忽略；
- 驱动脚本位于仓库外 `D:\tmp\`。

**业务代码、测试、配置、注册表、URL 冻结清单、候选文件：全部未改动。**

关键文件哈希（执行后复核，与执行前一致）：

| 文件 | SHA256 |
|---|---|
| `acquisition.py` | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a` |
| `publisher_registry.py` | `7038e2ce83b16a1905b4032d9c01fe4f54071e9afb739d37048e5125a203e7e9` |
| `output_store.py` | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` |
| `manual_paste.py` | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` |
| `B1-6_URL_FREEZE_CANDIDATES.md` | `66c0929017b2ba73071eb31a7286f02a27c4fe955f6435f857e29295739718fe` |

---

## 8. E-5 与 E-7R/E-8R 为何仍是 BLOCKED

### E-5：真实登录墙样本

| 候选 | 本轮实测 | 能否计入 E-5 |
|---|---|---|
| P-1（The Athletic） | HTTP **403**，无正文 | ❌ 403 无法区分付费墙与反爬，不能充作登录墙证据 |
| P-2 | **GAP**（未找到合格候选） | ❌ 不存在 |

**结论：E-5 = BLOCKED。** 有效样本数 0，门槛要求 2。按裁决，**不得**将 P-1 的 403 补记为登录墙通过，**不得**用 The Sun / Telegraph 的反爬 403 顶替，**不得**下调门槛。此结论本轮无任何改变空间。

### E-7R / E-8R：PDF 样本

- 本轮**未执行 C 组**（按指令）。
- 候选仅 3 份（C-01 / C-03 / C-04），门槛要求 5 份。
- C-02（IFR SCR PDF）、C-05（IFR PDF）仍为 **GAP**。

**结论：E-7R / E-8R = BLOCKED，门槛保持 5 份不变。**

---

## 9. 与第一轮的对照

| 项 | 第一轮 | 第二轮 | 变化 |
|---|---|---|---|
| E-1 | 15/20 FAIL | **18/20 PASS** | 替换 N-1/N-2/N-3 后转 PASS |
| E-2 | 4/5 PASS | **4/5 PASS** | 持平（B-05 仍 202） |
| E-5 | BLOCKED | **BLOCKED** | 无变化（P-1 实测 403，仍非登录墙证据） |
| E-6 | FAIL（误判层级）→ 更正 PASS（DERIVED） | **PASS（MEASURED）** | 由规则推导升级为实测确认 |
| E-6R | 同上 | **PASS（MEASURED）** | 同上 |
| E-7R/E-8R | BLOCKED | **BLOCKED** | 无变化 |

**关键改进**：E-1 从 FAIL 转为 PASS，直接原因是 A-14/A-15/A-16 三个槽位由 Reuters（401）/ The Times（短正文）替换为 Evening Standard ×2 + BBC ×1，三条全部通过。第一轮报告未修改，仅在本报告登记对照。

---

## 10. 本轮边界自查

| 约束 | 是否遵守 |
|---|---|
| 只在 `D:\yuewei-intelligence-dev` 工作 | ✅（脚本在 `D:\tmp`，属工具区，非生产目录） |
| 未访问 `D:\premier-league-bot` | ✅ 全程未触碰 |
| 未修改业务代码/测试/配置/注册表 | ✅ 哈希复核一致 |
| 未修改 URL 冻结清单与候选文件 | ✅ 哈希复核一致 |
| 未执行 C 组 | ✅ 0 次请求 |
| 未降低任何验收门槛 | ✅ 16/20、4/5、2 个登录墙、恰好 `extract_partial`、5 份 PDF 全部原样 |
| 未执行 T3 | ✅ |
| 未提交 Git commit | ✅ |
| 未保存完整响应正文 | ✅ 程序化核验通过 |
| 未对 401/403/202/短正文/抽取失败重试 | ✅ 仅 B-02 的 `timeout_read` 重试 1 次 |

---

## 11. 停止点

四批实测与汇总已全部完成。**未进入 T3，未修改任何代码，未提交 commit。**

等待用户与 ChatGPT 审核。
