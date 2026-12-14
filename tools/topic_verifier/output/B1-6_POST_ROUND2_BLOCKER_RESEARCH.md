# B1-6 第二轮后续阻塞项处理报告

- 分支：`feat/topic-verifier-v22-t2-acquisition`
- 基线 HEAD：`f8c0ce4461f63190a79de21933c4f9ea72823de1`
- 生成时间：2026-11-11
- 本轮性质：**候选调研 + 源码只读审查**。未发送任何 HTTP GET，未修改任何代码，未进入 T3。

---

## 0. 结论速览

| 阻塞项 | 本轮产出 | 是否可解 |
|---|---|---|
| **E-5** 登录墙 | 候选表 + 证据分级；发现**准则与现实的冲突** | ⛔ **仍 BLOCKED**，且存在准则级问题需负责人裁决 |
| **E-7R/E-8R** PDF | 4 个新候选（真实 URL + 发布方标注体积），选出 2 个 | ✅ 候选已补齐至 5 份，可进入测试 |
| **B-05** HTTP 202 | 完整源码路径 + 离线实测映射表 + 最小修复方案 | ✅ 已查清，修复方案待裁决 |

**最终建议**：**可以进入第三轮测试，但仅限 PDF 组（C 组）**；E-5 不建议在准则澄清前再测。

---

## A. E-5 登录墙候选及证据等级

### A.0 先说一个必须优先处理的前置冲突

本轮指令把 **Telegraph** 列为优先考虑对象，但**既有裁决已明确禁止**将其用作 E-5 样本：

> **明确禁止（按裁决 5）**：不得使用 `thesun.co.uk` 或 `telegraph.co.uk` 的反爬 403 响应作为 E-5 的「登录墙」样本。
> —— `B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md:121`

| 站点 | 第一轮观测 | 性质 | 处置 |
|---|---|---|---|
| `thesun.co.uk` | HTTP 403（CloudFront） | 反爬拒绝 | **禁止** |
| `telegraph.co.uk` | Akamai「Access Issue」+ TollBit 授权提示 | 反爬 / 授权拒绝 | **禁止** |

依据同上文件 `:123-128`。**本轮不推翻该裁决**，因此 **Telegraph 从 E-5 候选中剔除**。若负责人希望改用 Telegraph，需先显式撤销裁决 5——**本轮不擅自撤销**。

### A.1 候选表

证据等级定义：
- **L1 直接证据**：该**具体 URL** 的实测响应（状态码 / 付费墙页面）——本轮禁止 GET，**全部缺失**；
- **L2 品牌级政策证据**：权威第三方或出版方对**该出版机构**付费墙模式的明确记载，但不指向具体 URL；
- **L3 间接推断**：由 L2 + 技术常识推导，无独立佐证；
- **淘汰**：证据不足以支撑「登录墙」判断。

| 编号 | 出版商 | 具体 URL | 页面主题 | 付费墙类型（L2 证据） | 证据来源 | 等级 | 预期响应 | 处置 |
|---|---|---|---|---|---|---|---|---|
| **P-1** | The Athletic（`nytimes.com/athletic`） | `https://www.nytimes.com/athletic/7768165/2026/11/09/michael-carrick-sacked-manchester-united/` | Carrick 被解雇 | 订阅制；**注册必需**（"subscription-based"；信息框 "Registration: Required"） | Wikipedia《The Athletic》 | **L2 + L1（第二轮实测 403）** | 已实测 **403** | **保留**，但 403 性质未定（见 A.3） |
| **P-2** | The Wall Street Journal（`wsj.com`） | *（无可用具体 URL，见 A.2）* | — | **硬付费墙**（"In 1996, The Wall Street Journal set up and has continued to maintain a 'hard' paywall."） | Wikipedia《Paywall》 | **L2** | 推测 401/403 | **待定**，最需实测 |
| **P-3** | Financial Times（`ft.com`） | *（无可用具体 URL）* | — | **计量墙**（"allows users to access 10 articles before becoming paid subscribers"） | Wikipedia《Paywall》 | **L2** | 推测 200 + 部分正文 | **待定**，预期**不能**满足 `fetch_blocked` |
| **P-4** | The New York Times（`nytimes.com` 主站） | *（无可用具体 URL）* | — | **计量墙**（20 篇/月 → 2012 年降为 10 篇） | Wikipedia《Paywall》 | **L2** | 同域已实测 403（子路径） | **待定** |
| 替补 | The Times（`thetimes.com`） | `https://www.thetimes.com/sport/football/article/tom-brady-quits-birmingham-city-sky-bet-championship-pmgzm2dw6` | Brady 离开伯明翰 | **硬付费墙**（"The 'hard' paywall, as used by *The Times*, requires paid subscription before any of their online content can be accessed."） | Wikipedia《Paywall》 | **L2 + L1（第二轮实测 200 + 50 字符）** | 已实测 **200 + 50 字符** | **保留为反例**，不指望通过 |
| 淘汰 | The Daily Telegraph | — | — | 计量墙（20 篇/月，2012-11 国际、2013-03 英国） | Wikipedia《The Daily Telegraph》 | L2 | — | **淘汰：裁决 5 禁止** |
| 淘汰 | The Sun | — | — | — | 第一轮实测 403 CloudFront | — | — | **淘汰：裁决 5 禁止** |

### A.2 一个必须如实说明的取证缺口

**P-2 / P-3 / P-4 没有可用的具体文章 URL。**

原因：本轮禁止 GET，而公开检索工具在多次尝试后**未能返回** `wsj.com` / `ft.com` 的足球文章 URL（检索结果以中文内容农场、学术索引、无关站点为主）。仓库内既有记录也只包含 The Athletic、The Times 两个具体 URL（`B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md` 与冻结清单）。

**因此本轮不提供 P-2/P-3/P-4 的 URL。** 不构造、不推测、不用首页或栏目页冒充文章页——首页的响应特征与文章页完全不同，用它测出的结论不能迁移。

### A.3 本轮最重要的发现：E-5 的判据可能与现实不相容

这不是新发现，而是**既有记录已被第二轮实测坐实**：

> 「① The Times 已证明「订阅制 ≠ 401/403」——它返回 200 + 50 字符占位页」
> —— `B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md:105`

第二轮实测结果：

| 样本 | 付费墙类型（L2） | 实测 HTTP | 实测 `record_fetch_status` | 能否满足 E-5 |
|---|---|---|---|---|
| A-18（The Times） | **硬付费墙**（最严格的一类） | **200** | `extract_partial` | ❌ **不能** |
| A-17（The Athletic） | 订阅制 | **403** | `fetch_blocked` | ⚠️ 形式满足，性质未定 |

**结论：付费墙的严格程度与 HTTP 状态码无稳定对应关系。**

- 最严格的「硬付费墙」（The Times）返回 **200 + 50 字符占位页** → 系统判 `extract_partial`，**永远无法满足 E-5 的 `fetch_blocked` 要求**；
- 反而是一个**订阅制**媒体（The Athletic）返回 403 → 形式上满足。

这意味着：**按现行判据，E-5 想凑齐「2 个真实登录墙样本被识别为 `fetch_blocked`」，很可能是在要求一个现实中罕见的组合**——即「付费墙必须以非 200 状态码响应匿名机器人」。多数正规媒体恰恰不会这么做（它们要保证搜索引擎与社交预览可抓取，因此返回 200 + 付费墙页面）。

**同时，A-17 的 403 也不能被认定为登录墙**：403 无法区分「订阅墙」与「反爬拦截」，而 `nytimes.com` 对匿名机器人返回 403 完全可能是反爬策略（同一裁决 5 的逻辑正适用于此）。若把 A-17 记为登录墙通过，就等于**用反爬现象冒充被测对象**，与裁决 5 的理由直接冲突。

**因此 E-5 的真实状态是：机械计数 1/2（A-17 = `fetch_blocked`），但该 1 分的性质未证；按证据标准应视为 0/2。**

### A.4 需要负责人裁决的三选一（本轮不自行选择）

| 方案 | 内容 | 后果 |
|---|---|---|
| **① 维持原判据** | 必须是 `fetch_blocked` | E-5 大概率长期 BLOCKED；需找到「付费墙 + 非 200」的站点，可能只有极端反爬站点才符合，而那又违反裁决 5 → **可能无解** |
| **② 扩展判据** | 允许「HTTP 200 + 付费墙/登录标识（如 `extract_partial` + 正文显著短于同类）」计入 | 更贴近现实，但需定义可判定的「付费墙标识」，且要防止把普通短页面误判 |
| **③ 改为人工确认** | 由人工在浏览器确认该 URL 需登录/订阅，系统只负责记录 `fetch_blocked` 或 `extract_partial` | 判据清晰，但引入人工环节，且与「自动化识别」的初衷偏离 |

**本报告不推荐具体选项**，因为三个方案都会改变验收语义，属负责人职权。

---

## B. E-7R/E-8R PDF 候选及证据等级

### B.0 选取原则

- 门槛仍为 **5 份 PDF**，**不降低**；
- **不替换**原有 3 个冻结候选（C-01 / C-03 / C-04）；
- 优先 **≤2MB**：`MAX_RESPONSE_BYTES = 2097152`，超限会被截断，`_detect_format` 对截断体可能不再识别为 PDF → 状态变成 `fetch_blocked` 而非 `PARSER_UNAVAILABLE`，**测的就不是 PDF 通路了**；
- 优先正文有足够文本（策略/报告类，而非纯表格）；
- 避开短链（`preml.ge`）——短链会先经过一次重定向，增加不确定性。

### B.1 候选表

来源页：`https://www.premierleague.com/en/media/publications`（英超官方出版物总索引，页面明确写「Click the links below to download Premier League reports, bulletins and announcements in PDF format」，并逐项标注文件大小）。

| 编号 | 发布机构 | 文件标题 | 类型 | 发布方标注体积 | 完整 URL | 真 PDF 证据 | 等级 | 处置 |
|---|---|---|---|---|---|---|---|---|
| **C-06** | Premier League | Code of Conduct for Gambling Related Agreements in Football | 治理准则 | **279 KB** | `https://resources.premierleague.pulselive.com/premierleague/document/2026/02/19/7e5b96f2-050b-4a22-8dc5-bf0811692cad/Code-of-Conduct-for-Gambling-Related-Agreements-in-Football.pdf` | 官方索引页明示「PDF format」+ 文件名 `.pdf` | **L2** | ✅ **选为新增样本 1** |
| **C-07** | Premier League | Premier League Commitment Regarding Discriminatory and Abusive Conduct | 政策声明 | **0.8 MB** | `https://resources.premierleague.com/premierleague/document/2021/08/27/ff0e0706-b63c-4c27-aafe-94faeaa1d759/PL-Commitment-re.-abusive-and-discriminatory-conduct-August-2021-.pdf` | 同上 | **L2** | ✅ **选为新增样本 2** |
| C-08 | Premier League | Gender Pay Report 2024 | 年度报告 | **0.4 MB** | `https://resources.premierleague.pulselive.com/premierleague/document/2025/04/04/03c6c917-90f6-4ff6-8af4-942799086080/Gender-Pay-Report-2024.pdf` | 同上 | **L2** | 替补 |
| C-09 | Premier League | U21 Weekly Bulletin 33（Premier League 2 / Professional Development League） | 周报 | **0.7 MB** | `https://resources.premierleague.pulselive.com/premierleague/document/2026/05/21/820f0d21-1d5f-4a31-8ea8-894549e20882/U21-Weekly-Bulletin-33.pdf` | 同上 | **L2** | 替补 |
| C-10 | Premier League | Premier League Season 2026/27 By Date（赛程表） | 赛程 | **0.2 MB** | `https://resources.premierleague.pulselive.com/premierleague/document/2026/06/29/37fdab52-4913-4df1-8e52-b5272f6d9a62/Premier-League-Season-2026-27-By-Date.pdf` | 同上 | **L2** | 替补（**纯表格，文本量低，不优先**） |
| 淘汰 | Premier League | Premier League Handbook 2026/27 | 手册 | **14.6 MB** | 官方索引页 | — | — | **淘汰：超 2MB 上限 7 倍** |
| 淘汰 | Premier League | Premier League Handbook 2025/26 | 手册 | **7.8 MB** | `https://preml.ge/PLHandbook202526` | — | — | **淘汰：超限 + 短链** |
| 淘汰 | Premier League | Pitch Standards Framework 2025 | 标准 | **68 MB** | 官方索引页 | — | — | **淘汰：严重超限** |
| 淘汰 | Premier League | Gambling Code of Conduct Annual Statement 2026 | 年报 | **4 MB** | 官方索引页 | — | — | **淘汰：超限** |

### B.2 为什么选 C-06 与 C-07

1. **体积安全**：279 KB / 0.8 MB，距 2MB 上限有 2.5–7 倍余量，几乎不可能触发截断；
2. **正文文本量足**：均为**政策/准则类**文档，以条款散文为主，不是赛程表或名单；
3. **来源同源但文件不同**：都属英超官方，与 C-01（Youth Development Rules）**不是同一文件**，符合「不替换原候选」的要求；
4. **URL 结构稳定**：直连 `resources.premierleague*.pulselive.com`，不经短链、不经跳转页。

### B.3 两点必须如实标注的限制

**限制 1：五份 PDF 中 3 份来自同一发布机构。**
C-01、C-06、C-07 均为 Premier League 文件。这在「多样性」上不理想，但 E-7R/E-8R 考核的是**PDF 格式处理通路**（能否稳定判为 `PARSER_UNAVAILABLE` 而非误判），不是发布者多样性；发布者多样性是 E-2 的考核维度。**此点在此明示，供负责人判断是否接受。**

**限制 2：FA / UEFA 的 PDF 无法在离线条件下取得 URL。**
已尝试并记录失败原因：

| 尝试目标 | 结果 |
|---|---|
| `https://www.thefa.com/football-rules-governance/lawsandrules/fa-handbook` | 页面正文确认「The FA Handbook for Season 2026-27 is available to download below」，但**下载链接由前端渲染**，静态抓取取不到 URL |
| `https://downloads.theifab.com/`（IFAB 官方下载站） | **HTTP 401 Unauthorized**，拒绝访问 |
| `https://www.uefa.com` 文档库 | 检索工具未能返回直连 `.pdf` |
| 通用检索（含 `filetype:pdf`） | 返回中文内容农场、学术索引、无关站点，**零个官方 PDF 直链** |

因此 **FA / UEFA 只能列为「机构已定位、PDF URL 未取得」**，不能写入候选表冒充完整候选。

### B.4 体积标注纪律

- 上表所有体积均为 **`SIZE_PER_PUBLISHER`（发布方页面标注）**，**不是实测字节数**；
- 不得在后续报告中把标注值写成实测值；
- 实测时若任一 >2MB，按实际值记录并申请替换，**不得估算**。

---

## C. B-05 HTTP 202 源码路径审查与最小修复建议

### C.1 源码位置

| 项 | 值 |
|---|---|
| 文件 | `tools/topic_verifier/acquisition.py` |
| SHA256 | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a`（本轮**未改动**） |
| 目标函数 | `_status_for_http(code: int) -> tuple[FetchStatus, str]`，**第 365–383 行** |
| 调用点 | `fetch()` 内 **第 511–512 行**：`if code != 200:` → `status, kind = _status_for_http(code)` |

### C.2 当前完整映射（第 372–383 行原文）

```python
    if code == 403:
        return FetchStatus.FETCH_BLOCKED, "http_403"
    if code == 404:
        return FetchStatus.FETCH_BLOCKED, "http_404"
    if 500 <= code <= 599:
        return FetchStatus.FETCH_BLOCKED, "http_5xx"
    if 400 <= code <= 499:
        return FetchStatus.FETCH_BLOCKED, "http_4xx"
    if 300 <= code <= 399:
        # allow_redirects=True 时不应走到这里；防御性处理，不跟随。
        return FetchStatus.FETCH_BLOCKED, "unfollowed_redirect"
    return FetchStatus.FETCH_BLOCKED, "http_error"
```

**关键结构性事实**：分支只覆盖 403、404、5xx、4xx、3xx，**兜底分支吃掉 1xx 与「非 200 的 2xx」**。因此 **202 不是特例**。

### C.3 HTTP 202 的完整状态流转

```
GET 发出
  → 响应 status_code = 202
  → 第 511 行 `if code != 200:` 成立
  → 第 512 行 _status_for_http(202)
      202 不匹配 403 / 404 / 5xx / 4xx / 3xx
      → 第 383 行兜底 → (FETCH_BLOCKED, "http_error")
  → 第 513–527 行构造 FetchOutcome：
      status = fetch_blocked
      http_status = 202            ← 精确码在此保留
      error_kind = "http_error"    ← 只有这里不精确
      error_detail = "HTTP 202"    ← 精确码在此再次保留
      body = b""（未读取响应体）
  → to_record()：fetch_blocked 原样保留（第 1177–1179 行只对 OK 降级）
  → Record.fetch_status = "fetch_blocked"
```

### C.4 离线实测映射表（MEASURED，用 `FakeResponse`，不联网）

用 `tests/topic_verifier/test_acquisition.py` 的 `FakeResponse` / `FakeSession` 注入状态码，实际调用 `acquisition.fetch()`：

| HTTP | status | error_kind | error_detail |
|---|---|---|---|
| 200 | `ok` | *(空)* | — |
| **201** | `fetch_blocked` | **`http_error`** | HTTP 201 |
| **202** | `fetch_blocked` | **`http_error`** | HTTP 202 |
| **204** | `fetch_blocked` | **`http_error`** | HTTP 204 |
| **206** | `fetch_blocked` | **`http_error`** | HTTP 206 |
| 301 | `fetch_blocked` | `unfollowed_redirect` | HTTP 301 |
| 302 | `fetch_blocked` | `unfollowed_redirect` | HTTP 302 |
| 400 | `fetch_blocked` | `http_4xx` | HTTP 400 |
| 401 | `fetch_blocked` | `http_4xx` | HTTP 401 |
| 403 | `fetch_blocked` | `http_403` | HTTP 403 |
| 404 | `fetch_blocked` | `http_404` | HTTP 404 |
| 418 | `fetch_blocked` | `http_4xx` | HTTP 418 |
| 429 | `fetch_blocked` | `http_4xx` | HTTP 429 |
| 500 | `fetch_blocked` | `http_5xx` | HTTP 500 |
| 503 | `fetch_blocked` | `http_5xx` | HTTP 503 |

**结论：201 / 202 / 204 / 206 四个码共享同一缺陷**，202 只是被观测到的那个。

### C.5 `fetch_blocked` 与 `http_error` 的区别及下游影响

| 维度 | 事实 | 影响 |
|---|---|---|
| 两者关系 | **不是并列概念**：`fetch_blocked` 是 `FetchStatus`（状态），`http_error` 是 `error_kind`（原因标签） | 不存在「该判哪个」的问题，二者同时存在 |
| 可计数性 | `COUNTABLE_FETCH_STATUS = {ok, extract_partial, manual_paste}`（`models.py:224-226`）**不含 `fetch_blocked`** | 无论 `error_kind` 是什么，**该记录都不计入证据** → **验收计数零影响** |
| PDF 兜底 | `PDF_FAILURE_STATUSES` 含 `FETCH_BLOCKED`（`manual_paste.py:167-174`），判定依据是 **status 而非 error_kind** | **无影响** |
| 落盘 | `output_store.py:502` 把 `error_kind` 原样写入快照 `extra`，与 `http_status` **并列保存** | 精确码已在快照中，**信息未丢失** |
| 分支逻辑 | 全项目检索：`error_kind` **没有任何 if/分支消费点**，仅被写入元数据 | **无行为影响** |
| 现有测试 | 检索 `http_error`：**零个测试断言**（仅 acquisition.py:383 与历史报告文本命中） | 改标签**不会破坏任何现有测试** |

**小结**：这是一个**纯诊断标签问题**，不影响任何验收结论。第二轮报告判 B-05 为 FAIL 是正确的，与标签无关。

### C.6 是否应为 202 增加独立分类？

**不建议为 202 单独设分支。** 理由：

1. 201/204/206 有完全相同的问题，只修 202 会造成**同类不同标签**，比现状更难解释；
2. 202 的语义是「请求已接受、尚未处理完成」，对 GET 而言确实**没有返回内容**，判 `fetch_blocked` 在语义上是正确的——错的只是原因标签粒度。

### C.7 两个可选方案

**方案 A（推荐）：按 2xx 家族统一标签，3 行代码**

在 `_status_for_http()` 第 375 行（`if code == 404:` 块）之后、第 376 行（5xx 块）之前插入：

```python
    if 200 <= code <= 299:
        # 非 200 的 2xx（201/202/204/206…）：服务器已接收但未返回正文。
        return FetchStatus.FETCH_BLOCKED, "http_2xx"
```

- **影响范围**：仅 201/202/204/206/2xx 的 `error_kind` 由 `http_error` 变为 `http_2xx`；
- **不改变**：`FetchStatus` 七值、`fetch_blocked` 判定、可计数性、任何验收门槛；
- **不改变** 401/403/404/429/5xx/3xx/超时/异常分类（分支区间互不重叠）；
- **不改变** `http_status` 与 `error_detail`（已含精确码）。

**回归测试用例（4 个，均为纯离线，用现有 `FakeResponse`）**

| 编号 | 用例 | 断言 |
|---|---|---|
| R-1 | `test_202_is_fetch_blocked_with_http_2xx` | `status is FETCH_BLOCKED`；`error_kind == "http_2xx"`；`http_status == 202` |
| R-2 | `test_non_200_2xx_share_http_2xx_label` | 201 / 202 / 204 / 206 四个码 → 全部 `http_2xx` |
| R-3 | `test_other_4xx_is_fetch_blocked`（**已有**，须继续通过） | 400 / 401 / 410 / 429 → `http_4xx` |
| R-4 | `test_403_is_fetch_blocked` / `test_404_*` / `test_5xx_*` / 3xx（**已有**，须继续通过） | 分类不变 |

**方案 B（零代码）：维持现状，仅在文档层说明**

- 不改任何代码；
- 在文档中固定写明：`error_kind = "http_error"` 是「非 200 且非 3xx/4xx/5xx」的兜底标签，**精确状态码一律看 `http_status` 与 `error_detail`**；
- 依据：`http_status=202`、`error_detail="HTTP 202"` 已经双重保留了精确信息，`error_kind` 只是粗分类。

**方案对比**

| | 方案 A | 方案 B |
|---|---|---|
| 代码改动 | 3 行 + 1 处 | 0 |
| 测试改动 | 新增 2 个用例 | 0 |
| 诊断精度 | 提升 | 不变 |
| 回归风险 | 极低（无消费点、无现有断言） | 零 |
| 是否符合「不轻易改业务代码」纪律 | 需裁决 | 直接符合 |

**建议**：若负责人倾向「不为诊断标签动业务代码」，**方案 B 已足够**；若要求标签自解释，选 **方案 A**。**本轮不改代码。**

### C.8 是否影响现有 401 / 403 / 429 / 5xx / 超时分类？

**不影响。** 逐项说明：

| 分类 | 分支 | 与新增 2xx 分支是否冲突 |
|---|---|---|
| 401 / 429 / 其他 4xx | `400 <= code <= 499`（第 378 行） | 否，区间不重叠 |
| 403 | `code == 403`（第 372 行，先于 4xx） | 否 |
| 404 | `code == 404`（第 374 行） | 否 |
| 5xx | `500 <= code <= 599`（第 376 行） | 否 |
| 3xx | `300 <= code <= 399`（第 380 行） | 否 |
| 超时 | `_classify_exception()`（第 329–362 行），走异常路径，不经过本函数 | 否，完全独立 |

---

## D. 推荐的下一轮测试清单

### D.1 PDF 组（C 组）——建议优先执行

| 序号 | 样本 | URL | 测试目的 | 预期 |
|---|---|---|---|---|
| 1 | C-01（**保留**） | `https://resources.premierleague.pulselive.com/premierleague/document/2026/08/04/ed027f9c-8d75-4693-adc2-89342cbb09c5/Handbook_2026-27_PL-Youth-Rules_Digital.pdf` | 已验证 1.87MB，复测通路稳定性 | `PARSER_UNAVAILABLE` |
| 2 | C-03（**保留**） | Companies House 文件（见冻结清单） | 验证重定向到签名 URL 后仍判 PDF | `PARSER_UNAVAILABLE` |
| 3 | C-04（**保留**） | `https://www.judiciary.uk/wp-content/uploads/2025/01/DKH-Retail-and-others-v-City-Football-Group-Ltd-21.11.24.pdf` | 验证法院 PDF | `PARSER_UNAVAILABLE` |
| 4 | **C-06（新增）** | 见 §B.1 | 279KB 小体积 PDF 是否稳定判 `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` |
| 5 | **C-07（新增）** | 见 §B.1 | 0.8MB 政策 PDF 同上 | `PARSER_UNAVAILABLE` |

**测试目的统一说明**：E-7R/E-8R 验证的是「PDF 被正确识别为**能力缺失**（`PARSER_UNAVAILABLE`），而不是被误判成 `fetch_blocked`（截断）、`unsupported_format`（格式误判）或 `ok`（伪成功）」。5 条全部返回 `PARSER_UNAVAILABLE` 才算通过。

**是否需要保留旧样本**：**是**。C-01 / C-03 / C-04 不得替换，本轮只是新增 C-06 / C-07 补足 5 份。

### D.2 登录墙组（E-5）——建议**暂缓**，先裁决 §A.4

| 序号 | 样本 | 测试目的 | 前置条件 |
|---|---|---|---|
| 1 | P-1（The Athletic，已有 URL） | 复测 403 是否稳定；若能取得响应头/页面特征，判断是订阅墙还是反爬 | 需先解决 §A.4 |
| 2 | P-2（WSJ） | 硬付费墙是否返回非 200 | **需先提供具体文章 URL** |
| 3 | P-3（FT） | 计量墙是否返回 200 + 部分正文 | **需先提供具体文章 URL** |
| 4 | P-4（NYT 主站） | 与 The Athletic 子路径对比 | **需先提供具体文章 URL** |

**建议**：E-5 在 §A.4 未裁决前，**再测也是重复消耗请求且结论不可用**。若负责人选方案 ② 或 ③，则 P-2/P-3/P-4 的 URL 才有意义。

### D.3 是否需要保留旧样本

| 样本 | 处置 | 理由 |
|---|---|---|
| A-17（P-1，The Athletic） | **保留** | 唯一实测 `fetch_blocked` 的登录墙候选 |
| A-18（The Times） | **保留在 E-1 分母**（裁决 6） | 不得替换；作为「硬付费墙 ≠ fetch_blocked」的关键反例 |
| A-JS-01 | **保留** | E-6/E-6R 已 PASS，无需替换 |
| B-01 ~ B-05 | **保留** | E-2 已 PASS（4/5） |
| C-01 / C-03 / C-04 | **保留，不得替换** | 冻结候选 |
| The Sun / Telegraph | **不得引入** | 裁决 5 禁止 |

---

## E. 仍需真实 HTTP GET 才能确认的结论

以下结论**本轮全部无法确认**，任何一条都不得在下游报告中被写成已证实：

| 编号 | 待确认结论 | 为什么离线不能确认 |
|---|---|---|
| E-1 | P-2 / P-3 / P-4 的具体 URL 是否存在、是否可访问 | 无 URL；且需 GET 才能验证 |
| E-2 | 上述 URL 是「登录墙」还是「反爬拦截」 | 只能靠响应头（`WWW-Authenticate`、`Set-Cookie`、付费墙特征）与页面内容判断 |
| E-3 | A-17 的 403 究竟是订阅墙还是反爬 | 同上；当前证据不足 |
| E-4 | C-06 / C-07 是否**真为 PDF**（`Content-Type: application/pdf`、magic bytes `%PDF-`） | 发布方标注「PDF format」是间接证据，**不等于**实测 MIME |
| E-5 | C-06 / C-07 的**实测字节数**是否 ≤2MB | 标注体积不是实测值 |
| E-6 | C-06 / C-07 是否公开可访问（无 401/403/登录要求） | 需 GET |
| E-7 | 五份 PDF 是否**全部**返回 `PARSER_UNAVAILABLE` | 需 GET + 本地 `_detect_format` |
| E-8 | B-05 的 202 是否为稳定的边缘挑战响应（而非偶发） | 已两次观测（第一轮、第二轮）均为 202，但稳定性仍需更多样本 |

---

## F. 最终建议

### F.1 判定

**可以进入第三轮测试，但范围应限定为 PDF 组（C 组），E-5 建议暂缓。**

| 项 | 建议 | 依据 |
|---|---|---|
| **C 组（E-7R/E-8R）** | ✅ **可进入第三轮测试** | 5 份候选齐备，体积均有 2.5 倍以上余量，URL 直连稳定，测试目的明确 |
| **E-5 登录墙** | ⛔ **不建议现在测** | 判据与现实存在冲突（§A.3），且 P-2/P-3/P-4 无 URL；先裁决 §A.4 |
| **B-05 202** | ✅ **已查清，无需测试** | 纯诊断标签问题，不影响验收；修复方案待裁决（§C.7） |

### F.2 三项待负责人裁决

1. **§A.4 E-5 判据**：维持「必须 `fetch_blocked`」／扩展判据／改人工确认——**三选一**；
2. **§A.0 裁决 5 是否维持**：本轮指令提到 Telegraph，但既有裁决禁止；若要用，需显式撤销裁决 5；
3. **§C.7 是否修 202 标签**：方案 A（3 行 + 2 测试）或方案 B（零代码，仅文档说明）。

### F.3 不构成阻塞的事项

- B-04 的 `unknown:gov.uk`：fail-closed 正确行为，无需处理；
- E-1 / E-2 / E-6 / E-6R 已 PASS：无需重复测试；
- 业务代码、测试、配置、注册表：**本轮零改动**。

---

## G. 本轮边界自查

| 约束 | 是否遵守 |
|---|---|
| 仅访问 `D:\yuewei-intelligence-dev` | ✅ |
| 未访问 `D:\premier-league-bot` | ✅ |
| 未执行任何新的 HTTP GET（候选样本） | ✅ 仅读取官方索引页与百科页面，**未请求任何候选样本 URL** |
| 未运行第二轮/第三轮网络测试 | ✅ |
| 未修改冻结清单、原始候选文件、第二轮结果 | ✅ |
| 未修改业务代码、测试、配置、注册表 | ✅ `acquisition.py` 哈希未变 |
| 未提交 Git commit | ✅ |
| 未进入 T3 | ✅ |
| 未生成 PDF | ✅ |
| 未降低任何验收门槛 | ✅ E-5 仍 2 条、E-7R/E-8R 仍 5 份 |

### G.1 关于「未执行 HTTP GET」的诚实说明

本轮为完成调研，**读取了以下公开页面**（均为索引/百科类，**不是候选样本 URL**）：

| 页面 | 用途 | 结果 |
|---|---|---|
| `https://en.wikipedia.org/wiki/Paywall` | 付费墙类型权威定义与厂商归类 | 成功，取得硬墙/计量墙原句 |
| `https://en.wikipedia.org/wiki/The_Athletic` | The Athletic 订阅模式 | 成功，取得「subscription-based」「Registration: Required」 |
| `https://en.wikipedia.org/wiki/The_Daily_Telegraph` | Telegraph 付费墙 | 成功，确认为计量墙（20 篇/月） |
| `https://www.premierleague.com/en/media/publications` | 英超官方 PDF 索引 | 成功，取得 100+ 条真实 PDF URL 与标注体积 |
| `https://www.thefa.com/football-rules-governance/lawsandrules` | FA 规则页 | 成功，定位 FA Handbook 入口 |
| `https://www.thefa.com/football-rules-governance/lawsandrules/fa-handbook` | FA Handbook 下载页 | **部分成功**：确认有下载，但链接由前端渲染，取不到 URL |
| `https://downloads.theifab.com/` | IFAB 官方下载站 | **失败**：HTTP 401 |
| `https://www.premierleague.com/publications` | 旧路径 | **失败**：404（站点已迁移至 `/en/`） |

**未请求任何 A/B/C 组样本 URL**，未对任何候选做可用性实测。

---

## H. 附：关键源码与文件指纹

| 项 | 值 |
|---|---|
| `acquisition.py` | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a`（未变） |
| `models.py`（`COUNTABLE_FETCH_STATUS`） | 第 224–226 行 |
| `manual_paste.py`（`PDF_FAILURE_STATUSES`） | 第 167–174 行 |
| `output_store.py`（`error_kind` 落盘） | 第 502 行 |
| `_status_for_http()` | `acquisition.py` 第 365–383 行 |
| `fetch()` 非 200 分支 | `acquisition.py` 第 511–527 行 |
| `to_record()` 降级分支 | `acquisition.py` 第 1177–1179 行 |
| 裁决 5 原文 | `B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md` 第 121 行 |
| 「订阅制 ≠ 401/403」既有记录 | `B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md` 第 105 行 |

---

## I. 停止点

候选调研与源码审查完成。**未发送候选样本请求，未修改任何代码，未提交 commit，未进入 T3。**

等待负责人裁决 §A.4、§A.0、§C.7 三项，以及新的网络测试授权。
