# B1-6 第二轮样本修复：替换候选清单（裁决落实版）

| 项 | 值 |
|---|---|
| 项目目录 | `D:\yuewei-intelligence-dev` |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 初版 | 2026-11-11 08:28–08:5x（纯检索，零网络请求） |
| 本版 | 2026-11-11 08:39（落实项目负责人第二轮裁决） |
| 本轮性质 | **仅文档更新**。未发任何网络请求；未运行采集器；未运行测试；未改代码 / 配置 / registry / 冻结文件 / 第一轮报告 |
| 身份核对方式 | 本地调用 `publisher_registry.normalize_publisher()`（纯函数，不联网） |

---

## §0 裁决落地对照（10 项，全部已执行）

| # | 裁决 | 落地位置 | 结果 |
|---|---|---|---|
| 1 | N-1、N-2、N-3 分别作为 A-14、A-15、A-16 的替换候选 | §2.1 映射表 | ✅ 已固定映射 |
| 2 | 记录替换后新闻样本只有两家出版商（Evening Standard、BBC），标注来源集中度风险 | §2.2、§7.1 | ✅ 已标注为**已确认风险** |
| 3 | P-1 保留为登录墙候选，状态改 `CANDIDATE_PENDING_RUNTIME_VERIFICATION` | §3.1 | ✅ 状态已改 |
| 4 | P-2 保持 GAP | §3.2 | ✅ 保持 GAP，不填数 |
| 5 | 明确禁止用 The Sun / Telegraph 的反爬 403 样本替代登录墙 | §3.3 | ✅ 已写为**禁止项** |
| 6 | 保留原 A-JS-01，不采用 JS-1 / JS-2 / JS-3 替换 | §4 | ✅ JS-1/2/3 记为「不采用」 |
| 7 | 更正 E-6/E-6R：A-JS-01 应判 PASS；但客户端 JS 依赖仍未证实 | §5 | ✅ 已更正，并保留「JS 依赖未证实」声明 |
| 8 | 第一轮实测报告不修改，只在本文件记录更正依据与行号 | §5.2 | ✅ 引用 `acquisition.py:573-579 / 1165 / 1178-1179` |
| 9 | E-5、E-7R/E-8R 继续标记 BLOCKED | §8.2 | ✅ BLOCKED |
| 10 | E-2 保留 4/5 PASS | §8.2 | ✅ PASS 保留 |

### §0.1 最终冻结前追加裁决（本轮）

| # | 裁决 | 落地位置 | 结果 |
|---|---|---|---|
| 11 | **A-18 保留原 The Times 样本**，不替换 | §3.2、§8.1 | ✅ 已改为保留，不再列 (a)/(b) 二选一 |
| 12 | **E-1 分母维持 20** | §3.2、§8.2 | ✅ 分母固定 20 |
| 13 | A-18 第一轮 50 字符 / 1 段，**不能算正文成功** | §3.2、§8.2 | ✅ 计为 E-1 **预期失败** |
| 14 | A-18 **不计为 E-5 的通过样本** | §3.2、§8.2 | ✅ 已写明；E-5 继续 BLOCKED |
| 15 | P-1 替换 A-17，仍待实测 | §3.1、§8.1 | ✅ 保持 `CANDIDATE_PENDING_RUNTIME_VERIFICATION` |
| 16 | P-2 继续 GAP | §3.2 | ✅ 保持 GAP |

> 由此确定 A 组构成为 **20 条 = 17 条原样本 + N-1/N-2/N-3 + P-1 + A-18（原 The Times）**，替换 3 条 Reuters、1 条 The Times（A-17），**A-18 不替换**。

---

## §1 第一轮失败样本与失败原因（事实复述，不改判）

| 编号 | 出版商 | 第一轮实测 | 失败原因 | 是否属抽取器缺陷 |
|---|---|---|---|---|
| A-14 | Reuters | HTTP **401**，0 字节，`fetch_blocked` | 出版商对非浏览器客户端拒绝授权 | 否 |
| A-15 | Reuters | HTTP **401**，0 字节，`fetch_blocked` | 同上 | 否 |
| A-16 | Reuters | HTTP **401**，0 字节，`fetch_blocked` | 同上 | 否 |
| A-17 | The Times | HTTP **200**，正文 **50 字符 / 1 段** | 付费墙采用「200 + 截断正文」，非 401/403 | 否（质量门槛已拦截） |
| A-18 | The Times | HTTP **200**，正文 **50 字符 / 1 段** | 同上 | 否 |
| A-JS-01 | premierleague.com | HTTP 200，正文 **0 字符**，`no_container` | 页面无可抽取正文容器 | 否（见 §5 更正） |

**结论不变**：5 条 A 组失败全部来自**出版商侧访问策略**，不是抽取器缺陷；同一抽取器在其余 15 条上最低 1,554 字符 / 9 段。

---

## §2 正常新闻替换候选（3 条，映射已固定）

### 2.1 替换映射

| 原编号（失败） | 新编号 | 出版商 | 标题 | 时间 | URL | 状态 |
|---|---|---|---|---|---|---|
| **A-14**（Reuters 401） | **N-1** | Evening Standard | Why Conte will NOT become Man Utd manager as new favourite emerges | 索引页未标注日期 | `https://www.standard.co.uk/sport/football/why-conte-will-not-man-utd-manager-pochettino-b1304385.html` | 替换候选 |
| **A-15**（Reuters 401） | **N-2** | Evening Standard | Arsenal hit with new injury blow as manager confirms squad withdrawal | 索引页未标注日期 | `https://www.standard.co.uk/sport/football/arsenal-fc-injury-ceedach-oneill-b1304262.html` | 替换候选 |
| **A-16**（Reuters 401） | **N-3** | BBC | The Monaco summit that will decide the future of Carrick and Man Utd | 相对时间：6 小时前（索引页，采集于 2026-11-11 08:2x） | `https://www.bbc.com/sport/football/articles/c8wy9yzyzxnko` | 替换候选 |
| — | N-4（备用，未启用） | BBC | Carrick's Man Utd future to be decided as Berrada and Wilcox retain support | 相对时间：12 小时前 | `https://www.bbc.com/sport/football/articles/cmy0r041ed0po` | BACKUP |

> 标题与相对时间逐字取自索引页；无日期者写「未标注」，**未换算、未推测**。三条均**未实测**，冻结后由第二轮实测判定。

### 2.2 出版商构成与来源集中度风险（**已确认风险**）

替换后，A 组三条替换样本的出版商只有**两家**：

| 出版商 | 替换样本数 |
|---|---|
| Evening Standard | 2（N-1、N-2） |
| BBC | 1（N-3） |

**集中度风险（必须随清单一起阅读）**：

1. **未达「优先三个不同出版商」**。原因是本轮禁止任何网络 GET，无法从 Guardian / Sky Sports / ESPN / Independent 的栏目页发现新的文章级 URL；搜索引擎对本题材只返回首页、聚合站与二手转载。三条候选全部来自**前几轮已记录的索引页数据**，无新抓取、无编造。
2. **Reuters 全部退出**（通讯社原始稿来源归零）。
3. 若按此清单冻结，A 组 20 条中 **BBC 5 条 + Evening Standard 4 条 = 9 条（45%）**，其余为 Guardian 3、Sky Sports 2、ESPN 2、Independent 2、Daily Mail 1、The Times 1（A-18 槽位，见 §3.2）。
4. **对 T4 的直接影响**：同一出版商的多条稿件在「独立支持计数」中**不构成相互独立的来源**。BBC + ES 占 45% 会削弱跨来源独立性，T4 阶段须按 `publisher_id` 去重后再计数，**不得**把 BBC 的 5 条当作 5 个独立来源。

---

## §3 登录墙替换候选（1 条 + 1 个 GAP）

### 3.1 P-1：`CANDIDATE_PENDING_RUNTIME_VERIFICATION`

| 项 | 内容 |
|---|---|
| 替换对象 | A-17（The Times，200 + 50 字符） |
| 出版商 | The Athletic（NYT 旗下） |
| 标题 | Manchester United expected to sack Michael Carrick as head coach |
| 时间 | 2026-11-09 |
| URL | `https://www.nytimes.com/athletic/7768165/2026/11/09/michael-carrick-sacked-manchester-united/` |
| **状态** | **`CANDIDATE_PENDING_RUNTIME_VERIFICATION`** |
| 登录限制的公开依据 | The Athletic 为订阅制产品，内容页面对非订阅用户设限；本站第一阶段已因「全站订阅制」把该条移出正常样本 |
| 预期状态 | `fetch_blocked`（**推断，未实测**） |
| 不确定性 | ① The Times 已证明「订阅制 ≠ 401/403」——它返回 200 + 50 字符占位页，The Athletic 可能同样；② 若返回 200 + 短正文，则该条以 `extract_partial` 占掉一个 E-1 名额，且 E-5 再次失败；③ 本轮零请求，以上全部为政策推断 |

### 3.2 P-2：**保持 GAP**

| 项 | 内容 |
|---|---|
| 替换对象 | A-18（The Times，200 + 50 字符） |
| 候选 | **无** |
| 状态 | **GAP（按裁决保留）** |
| 原因 | 无合格登录墙候选 URL；本轮禁 GET，无法发现新的付费墙文章级 URL |
| 裁决（本轮） | **A-18 保留原 The Times 样本**，不替换。A 组维持 **20 条**，**E-1 分母固定为 20** |
| A-18 的定位 | 第一轮实测 **50 字符 / 1 段**，`gate_passed=false` → **不能算正文成功**；在 E-1 中计为**预期失败** |
| 与 E-5 的关系 | **A-18 不计为 E-5 的通过样本**（其状态为 HTTP 200 + 短正文，**不是** `fetch_blocked`）。E-5 继续 **BLOCKED** |

### 3.3 禁止项：不得用 The Sun / Telegraph 的 403 替代登录墙

**明确禁止（按裁决 5）**：不得使用 `thesun.co.uk` 或 `telegraph.co.uk` 的反爬 403 响应作为 E-5 的「登录墙」样本。

| 站点 | 第一轮观测（栏目页） | 性质 | 处置 |
|---|---|---|---|
| `thesun.co.uk` | HTTP **403（CloudFront）** | **反爬拒绝**，与「未登录」无关 | **禁止**用作登录墙反例 |
| `telegraph.co.uk` | **Akamai「Access Issue」+ TollBit 授权提示** | **反爬 / 授权拒绝** | **禁止**用作登录墙反例 |

**理由**：E-5 验证的是「登录墙能被正确识别为 `fetch_blocked`」，不是「反爬能被拦下」。用 403 反爬顶替，等于用另一种现象冒充被测对象，会使 E-5 的结论失去意义——这与第一阶段已确立的判断标准（「403 是反爬拒绝，不是登录墙」）一致。

---

## §4 JS 样本：保留 A-JS-01，不采用 JS-1/JS-2/JS-3

### 4.1 处置

| 项 | 决定 |
|---|---|
| A-JS-01 | **保留**（`https://www.premierleague.com/en/match/2645292/manchester-united-vs-aston-villa/overview`） |
| JS-1（Sky live-blog） | **不采用** |
| JS-2（livegoals） | **不采用** |
| JS-3（flashscore） | **不采用** |

### 4.2 不采用的理由（记录，便于追溯）

| 编号 | URL | 不采用原因 |
|---|---|---|
| JS-1 | `https://www.skysports.com/football/live-blog/13025492/man-utd-transfer-news-rumours-and-gossip-live-updates-and-latest-on-deals-signings-loans-and-contracts` | 同站常规文章页在第一轮均能抽出正文（A-08 1,554 字符、A-09 4,360 字符），live-blog 首屏很可能仍含足量导语 → 返回 `ok`，**反而使 E-6 失败**。替换的失败概率高于保留 |
| JS-2 | `https://www.livegoals.com/football/england/premier-league-47` | 比分聚合站，若为 SPA 壳则整页 0 字符（与 A-JS-01 同结果）；且非新闻/文章页，样本类别偏离 |
| JS-3 | `https://www.flashscore.com/football/taiwan/premier-league/` | 题材为台湾联赛，与英超/英格兰足球无关；且可能返回 403 挑战 → 变成 `fetch_blocked` 而非 `extract_partial` |

> 三条候选的 URL 与身份核对结果**保留在本文件**，以便后续如改判可直接复用，不必重新检索。

---

## §5 E-6 / E-6R 更正（第一轮判在错误的层级）

### 5.1 更正结论

| 样本 | 第一轮报告记载 | 设计语义下的正确值 | E-6 | E-6R |
|---|---|---|---|---|
| A-JS-01 | `ok`（传输层），判 **FAIL** | **`extract_partial`**（`to_record()` 降级） | **PASS（DERIVED）** | **PASS（DERIVED）** |

### 5.2 更正依据（代码行号，可直接复核）

| 依据 | 位置 | 内容 |
|---|---|---|
| `fetch()` 的空正文分支 | `tools/topic_verifier/acquisition.py:573-579` | `if not body:` → `FetchStatus.EXTRACT_PARTIAL`（`error_kind="empty_body"`）。A-JS-01 响应体 86,752 字节**非空**，故不走此分支，返回 `ok` |
| `to_record()` 的降级规则 | `tools/topic_verifier/acquisition.py:1178-1179` | `if status is FetchStatus.OK and len(raw_text.strip()) < MIN_ARTICLE_CHARS: status = FetchStatus.EXTRACT_PARTIAL` |
| 同一函数的 docstring | `tools/topic_verifier/acquisition.py:1165` | 「因此**不存在「`ok` 但没有正文」的记录**。B1-3 接入抽取器后，只要正文达标就会自然回到 `ok`」 |
| 阈值常量 | `tools/topic_verifier/acquisition.py:107` | `MIN_ARTICLE_CHARS = 300`（状态门槛，只决定 `ok` / `extract_partial`） |

**本地验证（不联网、不调 `extract_article`、不运行测试）**：以构造的 `FetchOutcome`（`status=OK`、`raw_text=""`）调用 `to_record()`，得到 `record.fetch_status = extract_partial`。

**第一轮为何判错**：第一轮用的是 `fetch_many` 返回的 `FetchOutcome.status`，该对象**不经过** `to_record()` 的降级，因此显示 `ok`。判定层级用错，不是数据错。

### 5.3 必须同时保留的限制（不得省略）

- **客户端 JS 依赖仍未证实。** 本次更正只说明「该页按设计会被记为 `extract_partial`」，**不等于**证明「该页正文必须执行 JavaScript 才能获得」。
- 可引用的公开证据仍只有**站点级**一条：`premierleague.com/en/news` 索引页出现 `plapp://match/2645294` 客户端深链，说明比赛中心由前端路由承载。
- 页面**存在性、渲染方式、正文可得性**三者中，只有「HTTP 200 + 响应体 86,752 字节 + 抽取 0 字符」是实测事实；**渲染归因仍是推断**。

### 5.4 第一轮报告处理

按裁决 8：**第一轮实测报告 `B1-6_PARTIAL_NETWORK_TEST_REPORT.md` 不修改**。本文件 §5 即为更正记录与依据，后续若需引用，以本文件为准，并注明「第一轮报告原文未改」。

### 5.5 离线重放审计（2026-11-11 08:44，零网络请求）

**证据来源**：`tools/topic_verifier/output/B1-6_partial_test_raw/b1_6_js.json`（第一轮原样保存）。

**记录值（真实样本，非构造）**

| 项 | 值 |
|---|---|
| `http_status` | **200** |
| `body_len` / `content_length` | **86,752** 字节 |
| `sha256` | `46a3fb8120419ab8b1f70ae0b744df4e0e4b40c7c94fc4b0ee8a63e6409fc2d3` |
| `content_type` / `mime` / `charset` | `text/html;charset=utf-8` / `text/html` / `utf-8` |
| `detected_format` / `truncated` | `html` / `False` |
| `status`（传输层） | `ok` |
| `extract_article` 输出 | **0 字符 / 0 段**，`reason = "no_container"`，`container_tag = ""` |
| `MIN_ARTICLE_CHARS` | **300**（`acquisition.py:107`） |

**重放可行性判定：样本级重放不可行。**

- 保存的 JSON **不含 `body` 字段**（键清单：`body_len`、`sha256`、`content_type`、`mime`、`charset`、`truncated`、`detected_format`、`extraction` 等，**无原始字节**）。
- 因此**无法**用真实字节重建 `FetchOutcome.body`，也就**无法**再跑一次 `extract_article()` 复核那 0 字符。
- **不伪造**：本报告**不声称**「已用原始字节重放并通过」。

**规则级验证（已执行，明确标注非样本级重放）**

`to_record()` 的降级分支只读取两个输入：`outcome.status` 与 `len(raw_text.strip())`（`acquisition.py:1178-1179`）。实测三次调用（`body` 与 `raw_text` 为受控变量）：

| 输入 | `record.fetch_status` |
|---|---|
| `status=OK` + `raw_text=""`（body=b""） | **`extract_partial`** |
| `status=OK` + `raw_text=""`（body=1000 字节占位） | **`extract_partial`** |
| `status=OK` + `raw_text=300 字`（对照） | `ok` |

**结论**：该分支**与 body 内容无关**；决定因素只有「传输状态」与「正文长度」。真实样本的这两项都有记录：`status = ok`、正文 **0** 字符 → **必然**得到 `extract_partial`。body 未落盘**不影响**这一结论。

**证据等级（必须原样引用）**

| 项 | 等级 | 含义 |
|---|---|---|
| A-JS-01 的 `record.fetch_status = extract_partial` | **DERIVED（规则级推导）** | 由真实记录的 `status=ok` + 正文 0 字符，经 `to_record()` 规则推导得出；**未经样本级重放** |
| A-JS-01 的「正文 0 字符」 | **MEASURED（第一轮实测）** | 由第一轮 `extract_article()` 对真实 86,752 字节响应体产出，已落盘 |
| 「该页正文依赖客户端 JS」 | **NOT VERIFIED** | 无页面级证据；只有站点级间接线索（`plapp://match/...` 深链） |

> 因此 E-6 / E-6R 的 PASS 应表述为 **「PASS（DERIVED，非重放）」**，**不得**写成「REPLAYED PASS」或「已用原始响应验证」。

---

## §6 出版商身份核对结果（本地函数，无网络）

| 编号 | 原始域名 | 页面所属出版商 | `publisher_id` | `registry_status` | 在注册表内 | `qualifies_as_reliable` | 判定依据 |
|---|---|---|---|---|---|---|---|
| N-1 | `www.standard.co.uk` | Evening Standard | `standard.co.uk` | SUPPORTED | ❌ 未登记 | True | 可注册域名，未命中任何 UNKNOWN 原因 |
| N-2 | `www.standard.co.uk` | Evening Standard | `standard.co.uk` | SUPPORTED | ❌ 未登记 | True | 同上 |
| N-3 | `www.bbc.com` | BBC | `bbc.co.uk` | SUPPORTED | ✅ 已登记（`bbc.com` 为别名） | True | 命中注册表别名映射 |
| N-4 | `www.bbc.com` | BBC | `bbc.co.uk` | SUPPORTED | ✅ 已登记 | True | 同上 |
| P-1 | `www.nytimes.com` | The Athletic / NYT | `nytimes.com` | SUPPORTED | ❌ 未登记 | True | 可注册域名 |
| A-JS-01 | `www.premierleague.com` | Premier League | `premierleague.com` | SUPPORTED | ✅ 已登记 | True | 命中注册表 |
| （参考）JS-1 | `www.skysports.com` | Sky Sports | `skysports.com` | SUPPORTED | ✅ 已登记 | True | 命中注册表（本轮不采用） |
| （参考）JS-2 | `www.livegoals.com` | Livegoals | `livegoals.com` | SUPPORTED | ❌ 未登记 | True | 本轮不采用 |
| （参考）JS-3 | `www.flashscore.com` | Flashscore | `flashscore.com` | SUPPORTED | ❌ 未登记 | True | 本轮不采用 |

**必须记录的性质**：**「SUPPORTED」不等于「已登记」**。`standard.co.uk` / `nytimes.com` / `livegoals.com` / `flashscore.com` 均**不在注册表**中，但因是合法可注册域名，仍判 `SUPPORTED` 且 `qualifies_as_reliable=True`。基线报告若写成「已登记发布者」即为错误表述。**注册表未修改。**

---

## §7 候选质量与风险

### 7.1 风险矩阵

| 编号 | 质量评估 | 主要风险 | 等级 |
|---|---|---|---|
| N-1 | ES 常规新闻稿，题材贴合（主帅/俱乐部治理） | 正文长度未实测；ES 部分稿件偏短，可能 <500 字符 | 中 |
| N-2 | ES 新闻稿（伤病/国家队征召） | 同上；「短讯型」概率较高 | 中高 |
| N-3 | BBC 分析长文 | 风险最低；但抬升 BBC 占比至 5/20 | 低 |
| P-1 | 订阅制，最可能触发拒绝 | **可能重演 The Times 的 200 + 短正文** | **高** |
| P-2 | **GAP** | 无 URL；A-18 槽位无合格替换 | **阻塞** |
| A-JS-01 | 已有实测：200 + 0 字符 → `extract_partial` | JS 依赖未证实；页面结构可能变动 | 中 |

### 7.2 来源集中度（承接 §2.2）

- 三条替换样本仅覆盖 2 家出版商，**未达「优先 3 家」**。
- BBC + Evening Standard 合计 9/20（45%），**跨来源独立性下降**，T4 必须按 `publisher_id` 去重计数。

---

## §8 第二轮建议冻结清单与验收项状态

### 8.1 建议冻结清单

| 原编号 | 新编号 | URL | 冻结建议 |
|---|---|---|---|
| A-14 | N-1 | `https://www.standard.co.uk/sport/football/why-conte-will-not-man-utd-manager-pochettino-b1304385.html` | 建议冻结 |
| A-15 | N-2 | `https://www.standard.co.uk/sport/football/arsenal-fc-injury-ceedach-oneill-b1304262.html` | 建议冻结（风险中高） |
| A-16 | N-3 | `https://www.bbc.com/sport/football/articles/c8wy9yzyzxnko` | 建议冻结 |
| A-17 | P-1 | `https://www.nytimes.com/athletic/7768165/2026/11/09/michael-carrick-sacked-manchester-united/` | 建议冻结（`CANDIDATE_PENDING_RUNTIME_VERIFICATION`） |
| A-18 | **保留原样本**（P-2 仍 GAP） | `https://www.thetimes.com/sport/football/article/tom-brady-quits-birmingham-city-sky-bet-championship-pmgzm2dw6` | **保留，不替换**；计为 E-1 预期失败，**不计入 E-5 通过样本** |
| A-JS-01 | 保留 | `https://www.premierleague.com/en/match/2645292/manchester-united-vs-aston-villa/overview` | 保留，不替换 |

### 8.2 验收项状态（第二轮开始前的基线）

| 验收项 | 状态 | 说明 |
|---|---|---|
| **E-1**（20 条 ≥16） | **PENDING_RE_TEST** | **分母固定 20**（A-18 保留原 The Times 样本）。第一轮 15/20 FAIL；三条 Reuters 已换候选但 N-1/N-2/N-3 均未实测，**不能预先判通过**。A-18 已知 50 字符 / 1 段，**计为预期失败**，故第二轮可判定上限为 19 条，仍须 ≥16 |
| **E-2**（5 条 ≥4） | **PASS（保留）** | 第一轮 4/5 = 80%，B-01/B-02/B-03/B-04 通过，B-05（HTTP 202）失败 |
| **E-5**（2 条登录墙） | **BLOCKED** | 仅 1 条候选（P-1）且未实测；P-2 为 GAP；**A-18 不计为通过样本**；按裁决 5 禁止用 403 反爬顶替 |
| **E-6**（恰好 `extract_partial`） | **PASS（DERIVED，非重放）** | 依 `to_record()` 降级规则，A-JS-01 = `extract_partial`；**样本级重放不可行**（JSON 无 body，见 §5.5）；**JS 依赖未证实** |
| **E-6R**（非 `ok`） | **PASS（DERIVED，非重放）** | 同上 |
| **E-7R / E-8R**（5 份 PDF） | **BLOCKED** | 仅 3 份候选（C-01/C-03/C-04），C-02、C-05 为已裁决 GAP；门槛不降 |

---

## §9 本轮边界声明

1. **零网络请求**：未对任何 URL 发 HTTP GET；未运行采集器；未运行 `fetch_many` / `extract_article` / `evaluate_extraction`；未运行任何测试。
2. **本地仅执行纯函数**：`normalize_publisher()`（身份核对）、`to_record()`（验证 §5.2 降级规则，输入为构造对象、无网络、无抽取调用）。
3. **未修改**：业务代码、测试代码、配置、publisher registry、原始冻结文件（`B1-6_URL_FREEZE_CANDIDATES.md` / `B1-6_URL_FREEZE_AUDIT.md`）、第一轮实测报告（`B1-6_PARTIAL_NETWORK_TEST_REPORT.md`）。
4. **未访问** `D:\premier-league-bot`；未 commit；未进入 T3。
5. **未虚构**任何 URL、标题、日期、体积或网页特征；未把「未实测」写成「已验证」；缺口如实标 GAP。
