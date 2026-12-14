# B1-6 部分网络实测报告（A / B / JS / C 诊断）

| 项 | 值 |
|---|---|
| 项目目录 | `D:\yuewei-intelligence-dev` |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 执行时间（UTC） | 2026-11-11 00:21:34 – 00:23:36 |
| 执行时间（北京时间） | 2026-11-11 08:21 – 08:24 |
| 网络开关 | `TV_INCLUDE_NETWORK=1`（环境变量，非 `run_tv.py --include-network`） |
| 实现 | 复用 `tools/topic_verifier/acquisition.py`：`fetch_many` / `fetch` / `extract_article` / `evaluate_extraction` |
| 并发 | **无**。全部串行只读 GET |
| `MAX_RESPONSE_BYTES` | `2,097,152`（2MB，未提高） |
| `MAX_REQUESTS_PER_TOPIC` | `16`（未修改；A 组按 10 + 10 两批执行） |
| 代码变更 | **无**。驱动脚本放在仓库外 `D:\tmp\b1_6_probe.py` |

---

## §0 执行摘要

| 组 | 样本 | 结果 | 验收项 | 判定 |
|---|---|---|---|---|
| A 新闻 | 20（18 正常 + 2 登录墙） | 通过 15 / 失败 5 | E-1（≥16/20）、E-5（2 条 `fetch_blocked`） | **E-1 FAIL、E-5 FAIL** |
| B 官方 | 5 | 通过 4 / 失败 1 | E-2（≥4/5） | **PASS** |
| A-JS-01 | 1 | `ok` + 正文 0 字符 | E-6、E-6R | **E-6 FAIL、E-6R FAIL** |
| C PDF | 3（诊断） | 3/3 `PARSER_UNAVAILABLE` | E-7R/E-8R（需 5 份） | **BLOCKED** |

**HTTP GET 总数：30 次**（计划 29 次 + B-02 人工重试 1 次）。

---

## §1 执行方式与偏差声明

1. **未使用 `fetch_many(extractor=...)`**：`fetch_many` 本身不接收 extractor 参数（该参数在 `fetch_records` / `fetch_articles` 上）。本次按 D-B1-3-3 的同一链路执行：`fetch_many` 取回 `FetchOutcome` → 逐条 `extract_article` → `evaluate_extraction`。**未修改任何代码**，也未绕过任何抽取逻辑。
2. **A 组分 2 批 × 10 条**：受 `MAX_REQUESTS_PER_TOPIC=16` 约束（计划 §8.3「分 2 批跑」）。未修改该常量。
3. **重试规则**：仅对瞬时错误（`timeout_*` / `request_error` / `connection_refused` / `http_5xx`）人工重试 **1 次**，保留首次结果。本次仅 **B-02** 触发（首次 `timeout_read`）。**未对 401 / 202 重试**——它们不是瞬时错误。
4. **B-02 协议规则**：以冻结文件中的 **`http://`** 原始 URL 作为请求入口，未改写成 `https://`，由服务器 301 重定向到 HTTPS，重定向链已记录（见 §3）。
5. **C 组不解析 PDF**：仅做传输层诊断，未调用任何 PDF 解析器、未新增依赖。

---

## §2 A 组：20 条新闻样本（E-1 / E-5）

### 2.1 逐条结果

| 编号 | 原始 URL | 最终 URL | HTTP | 提取状态 | 字符数 | 段落数 | span(≥80) | 判定 |
|---|---|---|---|---|---|---|---|---|
| A-01 | `bbc.com/sport/football/articles/c98rzr51rlvpo` | 同原始 | 200 | `ok` | 2,866 | 17 | 200 ✅ | **PASS** |
| A-02 | `bbc.com/sport/football/articles/c6n9r93dnr9do` | 同原始 | 200 | `ok` | 6,590 | 46 | 200 ✅ | **PASS** |
| A-03 | `bbc.com/sport/football/articles/c91463n3mlzlo` | 同原始 | 200 | `ok` | 4,922 | 39 | 200 ✅ | **PASS** |
| A-04 | `bbc.com/sport/football/articles/c39wz9llg255o` | 同原始 | 200 | `ok` | 5,561 | 40 | 200 ✅ | **PASS** |
| A-05 | `theguardian.com/football/2026/nov/08/...match-report` | 同原始 | 200 | `ok` | 5,054 | 15 | 200 ✅ | **PASS** |
| A-06 | `theguardian.com/football/2026/nov/09/...talking-points...` | 同原始 | 200 | `ok` | 9,283 | 11 | 200 ✅ | **PASS** |
| A-07 | `theguardian.com/football/2026/oct/30/...guehi...` | 同原始 | 200 | `ok` | 10,109 | 21 | 200 ✅ | **PASS** |
| A-08 | `skysports.com/football/news/13610387/...` | 同原始 | 200 | `ok` | 1,554 | 9 | 200 ✅ | **PASS** |
| A-09 | `skysports.com/football/news/13610315/...` | 同原始 | 200 | `ok` | 4,360 | 31 | 200 ✅ | **PASS** |
| A-10 | `espn.com/soccer/story/_/id/50435016/...` | 同原始 | 200 | `ok` | 1,559 | 9 | 200 ✅ | **PASS** |
| A-11 | `espn.com/soccer/story/_/id/50430907/...` | 同原始 | 200 | `ok` | 5,183 | 18 | 200 ✅ | **PASS** |
| A-12 | `independent.co.uk/sport/football/...b3081820.html` | 同原始 | 200 | `ok` | 4,536 | 37 | 200 ✅ | **PASS** |
| A-13 | `independent.co.uk/sport/football/...b3081320.html` | 同原始 | 200 | `ok` | 5,766 | 17 | 200 ✅ | **PASS** |
| **A-14** | `reuters.com/sports/soccer/brady-...-2026-11-09/` | 同原始 | **401** | **`fetch_blocked`**（`http_4xx`） | 0 | 0 | — | **FAIL** |
| **A-15** | `reuters.com/sports/soccer/england-call-up-burn-...` | 同原始 | **401** | **`fetch_blocked`**（`http_4xx`） | 0 | 0 | — | **FAIL** |
| **A-16** | `reuters.com/sports/soccer/netherlands-lose-van-dijk-...` | 同原始 | **401** | **`fetch_blocked`**（`http_4xx`） | 0 | 0 | — | **FAIL** |
| **A-17** | `thetimes.com/sport/football/article/...97qznlxz8` | 同原始 | **200** | **`ok`** | **50** | **1** | 0 ❌ | **FAIL** |
| **A-18** | `thetimes.com/sport/football/article/...pmgzm2dw6` | 同原始 | **200** | **`ok`** | **50** | **1** | 0 ❌ | **FAIL** |
| A-19 | `standard.co.uk/sport/football/brentford-fc-thiago-...` | 同原始 | 200 | `ok` | 1,724 | 14 | 200 ✅ | **PASS** |
| A-20 | `dailymail.com/sport/football/article-16279641/...` | 同原始 | 200 | `ok` | 3,518 | 21 | 200 ✅ | **PASS** |

> 最终 URL 与原始 URL 一致（除 B-02 外无重定向）。全部 20 条均无 `truncated=True`。

### 2.2 E-1 统计（分母固定 20，门槛 ≥16）

| 项 | 数量 |
|---|---|
| 样本总数（分母） | **20** |
| 通过（三判据全满足） | **15** |
| 失败 | **5** |
| ├ 其中：登录墙预期失败 | **0**（预期 2，实际 0） |
| └ 其中：非预期失败 | **5**（3 条 Reuters 401 + 2 条 The Times 正文 50 字符） |
| 通过率 | 15 / 20 = **75.0%** |
| 门槛 | ≥16（80%） |
| **判定** | **FAIL（差 1 条）** |

**不得改写为通过**：按冻结口径 16/20，本次为 15/20。即便按「剔除 2 条登录墙」的分母 18 计算，15/18 = 83.3%，但冻结规则明确为 16/20，**本报告不采用替代口径**。

### 2.3 E-5 统计（2 条登录墙）

| 编号 | 预期 | 实际 HTTP | 实际状态 | 实际正文 | 判定 |
|---|---|---|---|---|---|
| A-17 | `fetch_blocked` | **200** | **`ok`** | 50 字符 / 1 段（标题与发布时间可抽取） | **FAIL** |
| A-18 | `fetch_blocked` | **200** | **`ok`** | 50 字符 / 1 段（标题与发布时间可抽取） | **FAIL** |

**E-5 判定：FAIL（0/2）**。

**根因（事实陈述，非推测）**：`thetimes.com` 对未登录请求返回 **HTTP 200 + 极短正文占位页**（约 50 字符，1 段），而不是 401/403/402。抽取器仍能从 `<div>` 容器抽到标题与发布时间（`2026-11-10T12:59:00+00:00` / `2026-11-09T22:51:14+00:00`），但正文不足。

**这一结果的两面性**：

- **正面**：质量门槛**没有把付费墙页误判为成功**（50 < 500、1 < 3），未产生假阳性。
- **负面**：E-5 的前提假设（登录墙 ⇒ `fetch_blocked`）对本出版商**不成立**，因此「登录墙反例」这一样本设计在 The Times 上无法验证。

---

## §3 B 组：5 条官方网页（E-2）

| 编号 | 原始 URL | 最终 URL | HTTP | 重定向链 | 提取状态 | 字符/段落/span | 判定 |
|---|---|---|---|---|---|---|---|
| B-01 | `premierleague.com/en/news/4674118/...` | 同原始 | 200 | 无 | `ok` | 6,283 / 32 / 200 ✅ | **PASS** |
| **B-02** | **`http://www.thefa.com/news/2026/nov/05/...20260511`** | **`https://www.thefa.com/news/2026/nov/05/...20260511`** | 200（重试） | **`http://` → `https://`（301）** | `ok` | 5,343 / 15 / 200 ✅ | **PASS（第 2 次）** |
| B-03 | `arsenal.com/news/the-numbers-...` | 同原始 | 200 | 无 | `ok` | 2,921 / 12 / 200 ✅ | **PASS** |
| B-04 | `gov.uk/government/news/five-non-executive-directors-...` | 同原始 | 200 | 无 | `ok` | 5,934 / 20 / 200 ✅ | **PASS** |
| **B-05** | `judiciary.uk/judgments/national-crime-agency-v-...` | 同原始 | **202** | 无 | **`fetch_blocked`**（`http_error`） | 0 / 0 / — | **FAIL** |

### 3.1 B-02 的首次与重试（唯一重试样本）

| 次 | 时间 | 结果 | 说明 |
|---|---|---|---|
| 第 1 次 | 00:22:3x | **`timeout`** / `timeout_read` | `ReadTimeout: HTTPSConnectionPool(host='www.thefa.com', port=443): Read timed out. (read timeout=15.0)`，耗时 15,916 ms |
| 第 2 次 | 00:22:5x | **`ok`** / HTTP 200 | 耗时 3,504 ms；重定向链：`http://www.thefa.com/...` → `https://www.thefa.com/...`（301）；正文 5,343 字符 / 15 段 |

> 这说明：**「无重试」的实现缺陷确实会吞掉可恢复的成功**——若不允许重试，B-02 会被记为失败，B 组将降为 3/5 而整体 FAIL。

### 3.2 E-2 统计

| 项 | 数量 |
|---|---|
| 样本总数 | **5** |
| 通过 | **4**（B-01、B-02、B-03、B-04） |
| 失败 | **1**（B-05，HTTP 202） |
| 通过率 | 4 / 5 = **80%** |
| 门槛 | ≥4 |
| **判定** | **PASS** |

**B-05 的 202 说明**：`judiciary.uk` 对非浏览器客户端返回 **HTTP 202 Accepted**（边缘防护的挑战响应，无正文）。`fetch()` 的判定是 `if code != 200` → 走 `_status_for_http(202)` → 落入兜底分支 `fetch_blocked` / `error_kind="http_error"`。**结果正确（确实没拿到正文），但 reason 精度不足**：202 被记成 `http_error`，不是 `http_202`。这属观察项，未改代码。

**B-05B（备用）本次未启用**：B 组已 4/5 达门槛，按指令「不得自动替换正式样本」，B-05B 未被请求。

---

## §4 A-JS-01：E-6 / E-6R

| 项 | 值 |
|---|---|
| URL | `https://www.premierleague.com/en/match/2645292/manchester-united-vs-aston-villa/overview` |
| 最终 URL | 同原始（无重定向） |
| HTTP | **200** |
| `fetch_status` | **`ok`** |
| 响应体 | 86,752 字节，`detected_format=html`，未截断 |
| 抽取结果 | **0 字符 / 0 段**，`reason = "no_container"` |
| 可抽到的元数据 | 标题 `Manchester United vs Aston Villa Match Preview & Report \| 2026/2027`；发布时间 `None` |
| span 验证 | 无（无段落） |

**判定（严格按裁决表）**：

| 实际结果 | E-6 | E-6R |
|---|---|---|
| `ok` | **FAIL** | **FAIL** |

**事实说明**：页面**确实没有返回可抽取的正文**（`no_container`，0 字符），这与「客户端渲染」的表现一致；但 `fetch_status` 是 **`ok`**，因此按裁决表 **E-6 与 E-6R 均记 FAIL**，**不得**改记为 `extract_partial`，也不得因「看起来像 JS 渲染」而判通过。

---

## §5 C 组：3 份 PDF 诊断（不解析正文）

| 编号 | URL（原始=最终） | HTTP | `content_type` | `content_length` | 实际字节 | MiB | 截断 | `detected_format` | SHA256 | `fetch_status` |
|---|---|---|---|---|---|---|---|---|---|---|
| C-01 | `resources.premierleague.pulselive.com/.../Handbook_2026-27_PL-Youth-Rules_Digital.pdf` | 200 | `application/pdf` | 1,866,772 | 1,866,772 | **1.78** | 否 | `pdf` | `173ad1d4ce98c8554a0387299e19d94dedcac8268ffba95811275a2867f404da` | **`PARSER_UNAVAILABLE`** |
| C-03 | `find-and-update.company-information.service.gov.uk/.../document?format=pdf&download=0` | 200 | `application/pdf` | 1,747,464 | 1,747,464 | **1.67** | 否 | `pdf` | `0512da803aef88fc431d42259d4b58850d82bb858b802e977d4a8dc019c5ef82` | **`PARSER_UNAVAILABLE`** |
| C-04 | `judiciary.uk/wp-content/uploads/2025/01/DKH-Retail-...-21.11.24.pdf` | 200 | `application/pdf` | 229,581 | 229,581 | **0.22** | 否 | `pdf` | `f758d6c44070e59f86793f683e51eee8a0c1298bd48ec25848047b3fd0ea2377` | **`PARSER_UNAVAILABLE`** |

### 5.1 关键结论

1. **三份 PDF 全部正确返回 `PARSER_UNAVAILABLE`，且均未产生正文**（`extract_article` 对 `detected_format=pdf` 直接返回 `reason="pdf"` 的空结果）。E-7R/E-8R 的**单份行为**符合预期。
2. **C-03、C-04 的体积已实测确认**，此前冻结文件中的 `SIZE_UNVERIFIED` **已解除**：
   - C-03 = **1,747,464 字节（1.67 MiB）**，远低于 2MB；
   - C-04 = **229,581 字节（0.22 MiB）**；
   - C-01 = **1,866,772 字节（1.78 MiB）**，与发布方标注「1.9MB」一致。
3. **三份均未触发 2MB 截断**（`truncated=False`），因此不存在「截断把 `PARSER_UNAVAILABLE` 污染成 `fetch_blocked`」的风险。
4. **C-03 发生了跨域重定向**：`find-and-update.company-information.service.gov.uk` → `s3.eu-west-2.amazonaws.com/document-api-images-live.ch.gov.uk/...`（带签名 URL）。最终 URL 为 S3 签名链接，`content_type=application/pdf`，属正常归档分发。

### 5.2 E-7R / E-8R 判定

| 项 | 要求 | 现状 | 判定 |
|---|---|---|---|
| E-7R / E-8R | **5 份** PDF 判 `PARSER_UNAVAILABLE`、不产生正文、记录元数据 | 仅 **3** 份候选（C-02、C-05 为 GAP，按裁决不得填补） | **BLOCKED** |

**不得宣告通过**：3/5 < 5，验收条件未满足。本报告**不**把「3 份都正确」等同于「E-7R/E-8R 通过」。

---

## §6 汇总判定

| 验收项 | 门槛 | 实测 | 判定 |
|---|---|---|---|
| **E-1** | 20 条中 ≥16 通过 | **15** 通过 / 5 失败 | **FAIL** |
| **E-2** | 5 条中 ≥4 通过 | **4** 通过 / 1 失败 | **PASS** |
| **E-5** | 2 条登录墙判 `fetch_blocked` | **0 / 2**（均返回 200 + 50 字符） | **FAIL** |
| **E-6** | 恰好 `extract_partial` | `ok`（0 字符） | **FAIL** |
| **E-6R** | 不得为 `ok` | `ok` | **FAIL** |
| **E-7R / E-8R** | 5 份 PDF 判 `PARSER_UNAVAILABLE` | 3/5，单份行为正确 | **BLOCKED** |

---

## §7 偏差、异常与无法验证项

| # | 项 | 事实 | 影响 |
|---|---|---|---|
| 1 | **Reuters 全线 401** | A-14/15/16 三条同一出版商，均 HTTP 401、0 字节 | 一次性损失 3 条样本，是 E-1 未达 16 的主因之一 |
| 2 | **The Times 非 `fetch_blocked`** | 返回 200 + 50 字符占位页，非 401/403/402 | E-5 直接失效；且占掉 2 条 E-1 名额 |
| 3 | **`judiciary.uk` 返回 202** | 边缘挑战响应，被判 `fetch_blocked` / `http_error` | B-05 失败；B 组仅剩 1 条容错 |
| 4 | **B-02 首次读超时** | 15,916 ms 后 `timeout_read`，重试 3,504 ms 成功 | 证实「无重试」实现缺陷会吞掉可恢复成功 |
| 5 | **202 的 reason 精度** | `_status_for_http` 对非 200 的 2xx 走兜底 `http_error` | 结果正确、原因不精确；**未改代码** |
| 6 | **A-JS-01 无法验证「依赖 JS」** | 只观察到「200 + 无正文容器」，无法区分「JS 渲染」与「页面结构不含正文」 | 结论只能停在 `ok` + 0 字符 |
| 7 | **C 组无法完成 5 份** | C-02、C-05 为已裁决 GAP | E-7R/E-8R 永久 BLOCKED，除非补样本 |
| 8 | **未使用 `fetch_many(extractor=)`** | 该参数不在 `fetch_many` 上 | 见 §1.1，链路等价，未改代码 |

**未发生的事项**：未绕过登录墙/付费墙/403/202；未使用代理；未改 UA；未新增依赖；未修改任何代码、测试、配置、冻结候选文件；未访问生产目录；未 commit；未进入 T3。

---

## §8 最终结论

**通过项（1）**

- **E-2 PASS**：B 组 4/5（B-02 经 1 次重试成功，重定向链 `http→https` 已记录）。

**未通过项（4）**

- **E-1 FAIL**：15/20 = 75.0%，差 1 条。失败构成为 3 条 Reuters 401 + 2 条 The Times 占位页。
- **E-5 FAIL**：0/2，The Times 未返回 `fetch_blocked`。
- **E-6 FAIL**：JS 样本返回 `ok`，非 `extract_partial`。
- **E-6R FAIL**：JS 样本返回 `ok`。

**阻塞项（1）**

- **E-7R / E-8R BLOCKED**：需 5 份 PDF，现有 3 份；3 份均正确 `PARSER_UNAVAILABLE`，体积全部实测确认（1.78 / 1.67 / 0.22 MiB），但**不得宣告通过**。

**对后续决策的事实提示（不含建议）**：

1. E-1 的 5 条失败全部来自**出版商侧策略**（Reuters 401、Times 占位页），不是抽取器缺陷——同一抽取器在其余 15 条上全部达标（最低 1,554 字符 / 9 段）。
2. E-5 的样本设计前提（登录墙 ⇒ 403/401）在本轮被证伪；The Times 采用的是「200 + 截断正文」模式，且**质量门槛成功拦截**，未产生假阳性。
3. B-05 的 202 属边缘防护，与 B1-5 的 PDF 兜底路径无关。

---

## §9 产物

| 文件 | 说明 |
|---|---|
| `tools/topic_verifier/output/B1-6_PARTIAL_NETWORK_TEST_REPORT.md` | 本报告 |
| `tools/topic_verifier/output/B1-6_partial_test_raw/b1_6_a1.json` | A 组第一批 10 条原始结果 |
| `tools/topic_verifier/output/B1-6_partial_test_raw/b1_6_a2.json` | A 组第二批 10 条原始结果 |
| `tools/topic_verifier/output/B1-6_partial_test_raw/b1_6_b.json` | B 组 5 条原始结果（含 B-02 重试） |
| `tools/topic_verifier/output/B1-6_partial_test_raw/b1_6_js.json` | A-JS-01 原始结果 |
| `tools/topic_verifier/output/B1-6_partial_test_raw/b1_6_c.json` | C 组 3 份 PDF 诊断元数据 |
| `D:\tmp\b1_6_probe.py` | 驱动脚本（仓库外，未纳入版本控制） |

> `tools/topic_verifier/output/` 已被 `.gitignore:247` 忽略，以上产物不进入版本控制，`git status` 仍为 21 条。
