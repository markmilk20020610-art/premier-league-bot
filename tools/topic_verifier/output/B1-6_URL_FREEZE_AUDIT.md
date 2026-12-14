# B1-6：30 条样本清单核验审计（第二阶段修补后）

| 项 | 值 |
|---|---|
| 审计对象 | `tools/topic_verifier/output/B1-6_URL_FREEZE_CANDIDATES.md`（第二阶段版） |
| 分支 / HEAD | `feat/topic-verifier-v22-t2-acquisition` / `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 首版审计 | 2026-11-10 |
| 第二阶段复审 | 2026-11-11 |
| **第三阶段（裁决落地）** | **2026-11-11** |
| 审计性质 | 只读核验。**本轮对全部候选 URL 零请求**；`publisher_id` 结论全部由本地函数计算，不涉及网络 |
| 权威依据 | `docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` §5 T2 验收、§7.7 E-1–E-10；`tests/topic_verifier/test_extraction_gate.py` |

---

## §1　数量核对

| 组 | 任务书要求 | 合格 URL | 差额 | 结论 |
|---|---|---|---|---|
| A 组 新闻（E-1 分母） | 20（含 2 登录墙） | **20** | 0 | **达标**：18 正常计分 + 2 登录墙（单独统计） |
| A 组 JS（E-6 独立样本） | 1 | **1** | 0 | 达标：按裁决独立，不计入 E-1 |
| B 组 官方 | 5 | **5**（+1 备用 B-05B） | 0 | 数量达标；B-05 结构未验证，B-05B 未验证 |
| C 组 PDF | 5（门槛不降） | **3** | **−2** | **不达标**（C-02、C-05 为 GAP） |
| **合计可提交样本** | — | **28 条 URL + 1 条 E-6 样本 + 1 条备用** | **−2** | **C 组缺口未补** |

按状态分布：

| 状态 | 条数 | 条目 |
|---|---|---|
| `CANDIDATE`（含体积未证） | 26 | A-01…A-16、A-19、A-20（共 18）、B-01…B-05（5）、C-01、C-03、C-04（3） |
| 预期失败反例（正常，非缺陷） | 2 | A-17、A-18（登录墙，单独统计） |
| `JS_RENDERING_CANDIDATE_PENDING_RUNTIME_VERIFICATION` | 1 | A-JS-01（E-6 独立样本） |
| `BACKUP` | 2 | B-05B、DCMS 影响评估（C-05 备用资料） |
| `GAP` | 2 | C-02、C-05 |
| **已移除** | 1 | 原 A-19（The Athletic），按裁决 5 移出，不计入任何样本组 |

> 与首版的差别：首版缺口是「A 组 JS + C-02」；本轮 JS 已落实，但 **C-05 经核查也确认为缺口**（IFR 无自有 PDF），故缺口数仍为 2，位置从 A/C 变为 C/C。

---

## §2　出版商核对

### 2.1 数量

- 要求：A 组至少 **6 家**，建议 **8 家以上**。
- 实际：**9 家** —— BBC、The Guardian、Sky Sports、ESPN、The Independent、Reuters、The Times、**Evening Standard**、Daily Mail。**达标**。
  - 第三阶段按裁决 5 把 The Athletic 移出后，出版商数由 9 短暂降为 8；替换为 Evening Standard 后**恢复为 9 家**，仍满足「≥6、建议 ≥8」。
- A 组 20 条 URL **互不相同**（逐条比对 path，无重复文章；A-01 与 A-10 为同题材**不同出版商**的不同稿件，不算重复）。**达标**。

### 2.2 与 B1-1 发布者注册表的实际匹配（本地计算，无网络）

| 编号 | 主机 | `publisher_id` | `status` | `reason` | `qualifies_as_reliable` |
|---|---|---|---|---|---|
| A-01 | `www.bbc.com` | `bbc.co.uk` | SUPPORTED | — | True |
| A-05 | `www.theguardian.com` | `theguardian.com` | SUPPORTED | — | True |
| A-08 | `www.skysports.com` | `skysports.com` | SUPPORTED | — | True |
| A-10 | `www.espn.com` | `espn.com` | SUPPORTED | — | True |
| A-12 | `www.independent.co.uk` | `independent.co.uk` | SUPPORTED | — | True |
| A-14 | `www.reuters.com` | `reuters.com` | SUPPORTED | — | True |
| **A-17** | **`www.thetimes.com`** | **`thetimes.com`** | SUPPORTED | — | True |
| **A-19** | **`www.standard.co.uk`** | **`standard.co.uk`** | SUPPORTED | — | True |
| A-20 | `www.dailymail.com` | `dailymail.com` | SUPPORTED | — | True |
| **A-JS-01** | `www.premierleague.com` | `premierleague.com` | SUPPORTED | — | True |
| B-01 | `www.premierleague.com` | `premierleague.com` | SUPPORTED | — | True |
| B-02 | `www.thefa.com` | `thefa.com` | SUPPORTED | — | True |
| B-03 | `www.arsenal.com` | `arsenal.com` | SUPPORTED | — | True |
| **B-04** | **`www.gov.uk`** | **`unknown:gov.uk`** | **UNKNOWN** | `bare_second_level_suffix` | **False** |
| B-05 | `www.judiciary.uk` | `judiciary.uk` | SUPPORTED | — | True |
| **B-05B** | **`caselaw.nationalarchives.gov.uk`** | **`unknown:caselaw.nationalarchives.gov.uk`** | **UNKNOWN** | `bare_second_level_suffix` | **False** |
| **C-01** | **`resources.premierleague.pulselive.com`** | **`pulselive.com`** | SUPPORTED | — | True |
| **C-03** | `find-and-update.company-information.service.gov.uk` | `unknown:find-and-update.company-information.service.gov.uk` | UNKNOWN | `bare_second_level_suffix` | False |
| C-04 | `www.judiciary.uk` | `judiciary.uk` | SUPPORTED | — | True |
| **C-05 备用** | **`assets.publishing.service.gov.uk`** | **`unknown:assets.publishing.service.gov.uk`** | **UNKNOWN** | `bare_second_level_suffix` | **False** |

### 2.3 四项必须让负责人知悉的实测差异（只报告，不修复）

1. **The Times 登记域名已过时**：注册表为 `thetimes.co.uk`，样本实际在 `thetimes.com`；实测返回 `thetimes.com`（SUPPORTED）。同一出版商会产出两个 `publisher_id`。补登记属 B1-1 变更，本轮不做。
2. **英超官方 PDF 托管在 `pulselive.com`**：C-01 的 `publisher_id = "pulselive.com"`，**不是** `premierleague.com`。
3. **`.gov.uk` / `.service.gov.uk` 系列被判 `bare_second_level_suffix`**：B-04、C-03、C-05 备用三条 `qualifies_as_reliable=False`。符合 fail-closed 设计，但结果是**英国政府官方文件被标为「不可靠发布者」**，基线报告必须原样记录，不得写成「识别成功」。
4. **新增：`caselaw.nationalarchives.gov.uk` 同样被判 UNKNOWN**（B-05B）。即「用 Find Case Law 全文判决页」能解决**正文结构**问题，但**解决不了发布者身份**问题——这两件事必须分开评估，不能因为结构更好就当成身份也合规。

---

## §3　B 组类别核对与 B-05 结构风险

| 要求类别 | 编号 | 覆盖 | 备注 |
|---|---|---|---|
| 英超官方机构 | B-01 | ✅ | `premierleague.com/en/news/...` 官方新闻页 |
| 英格兰足总（FA） | B-02 | ✅ | 索引页给的是 `http://`，冻结时确认 `https://` |
| 足球俱乐部官方网页 | B-03 | ✅ | Arsenal 官网新闻页 |
| 独立足球监管机构（IFR） | B-04 | ✅（有保留） | IFR 无自有域名，用 GOV.UK 上 IFR 新闻稿 |
| 英国法院/司法机构 | B-05 | ✅（有保留） | **正文结构未验证**；备用 B-05B |

### 3.1 B-05 的结构风险（本轮明确）

- **无法验证**：本轮禁止对候选 URL 发请求，因此**无法统计** B-05 的字符数、段落数、每段长度。任何「B-05 够长」的说法都只能是猜测，本审计不写。
- **风险量级**：E-2 要求 5 条官方页 ≥4 通过。若 B-05 不达标，B 组只剩 4 条可过，**恰好压线、零容错**。
- **备用方案 B-05B**：`https://caselaw.nationalarchives.gov.uk/ewhc/comm/2021/450`（Newcastle United Football Company Ltd v FAPL & Ors，[2021] EWHC 450 (Comm)，2021-03-05，High Court (Commercial Court)）。
  - **为什么更可能达标**：Find Case Law 以 **HTML 全文**发布判决（连续编号段落），不是判决摘要页；结构上必然多段且远超 500 字符。
  - **证据等级**：这是**平台发布模型推断**，**不是页面级实测**。冻结后实测确认。
  - **不混淆来源**：B-05B 是**法院判决页**，不是媒体报道，也不是仲裁裁决；与 C-04（DKH v City Football Group，PDF）为**不同案件**，不构成重复。

---

## §4　C 组类别与体积核对

`MAX_RESPONSE_BYTES = 2MB`。

| 编号 | 要求类别 | 实际文件 | 体积 | ≤2MB | 类别贴合 | 结论 |
|---|---|---|---|---|---|---|
| C-01 | 英超规则/官方规则文件 | Premier League Youth Development Rules 2026/27 | **1.9MB**（发布方标注） | ✅ | 高 | **合格** |
| C-02 | SCR / 足球财务规则 | 无 | — | — | — | **GAP**（§4.1） |
| C-03 | 俱乐部正式财务报表 | Liverpool FC 集团财报（账期至 2025-05-31，38 页） | `SIZE_UNVERIFIED` | 未知 | 高 | 合格但体积未证 |
| C-04 | 真实法院判决书 | DKH Retail & Ors v City Football Group（2024-11-21，Chancery Division） | `SIZE_UNVERIFIED` | 未知 | 高 | 合格但体积未证 |
| C-05 | 监管机构正式公告/指导文件 | **无（IFR 无自有 PDF）** | — | — | — | **GAP**（§4.2） |

### 4.1 C-02：本轮补齐的硬证据

1. **官方出版物总列表核查**（`premierleague.com/en/media/publications`）：标题含 Rules / Handbook 的仅 3 项 —— Handbook 2026/27（**14.6MB**，2026-10-21）、Handbook 2025/26（**7.8MB**，2025-07-24）、Youth Development Rules 2026/27（**1.9MB**，2026-08-03）。**不存在**标题含 Financial / Finance / Squad Cost / SCR / PSR / Profitability / Regulations 的出版物。
2. **官方解释页自证**（`premierleague.com/en/news/4467022/new-premier-league-financial-system-explained`）：「The full set of rules can be found in **Appendices 2 and 3 of the Premier League Handbook**.」→ SCR/SSR 规则正文**只随 Handbook 发布**，无独立文件。
3. **UEFA 路线也不通**：CFSR 全文仅 `documents.uefa.com` 在线查看器；`editorial.uefa.com` 直链 PDF 只有「Summary of key amendments」（**修订摘要，非规则正文**）与 `.zip` 通函；且 UEFA 非英超发布者。
4. 因此 **C-02 = GAP**。**裁决已下：保留 GAP，不再寻找替代**；四个替代选项（14.6MB / 7.8MB / 修订摘要 / 承认缺口）全部关闭，本批次不填此位。

**为什么不能凑数**：若用 14.6MB 或 7.8MB 文件，2MB 截断会让响应失败方式从 `PARSER_UNAVAILABLE` 变成 `fetch_blocked`，**直接污染 E-7R/E-8R 的判定**——这不是"形式问题"，是把要验证的能力换成另一种失败。

### 4.2 C-05：IFR 无自有 PDF（本轮结论）

| 核查路径 | 结果 |
|---|---|
| GOV.UK IFR 机构页 Documents 区 | 仅 **News and communications** 一类，2 条新闻 |
| GOV.UK 按机构检索（`search/all?organisations[]=independent-football-regulator`） | 6 项：机构页、About us、**4 条新闻**（含 ODSE 提案新闻稿） |
| publication / guidance / consultation 文档 | **0 项** |
| 结论 | **IFR 目前无「正式公告/指导文件」PDF → 第 5 类缺口** |

处置（含第三阶段裁决）：**C-05 = GAP**，类别定义**不改**；原 DCMS 影响评估（1.33MB / 70 页）标为 **`BACKUP_MATERIAL` 备用资料**，**不计入 C 组样本**，并明确标注「**DCMS 政府文件，非 IFR 自身发布**」。不采用《Still ill?》等研究报告顶替（即使 1.2MB 合规）。

### 4.3 「不得同一份 PDF 重复计入多个类别」核对

- C-01 / C-03 / C-04 三份互不相同。✅
- B-05（NCA v FAPL 判决页）与 C-04（DKH v CFG 判决 PDF）**不同案件**。✅
- B-05B（Newcastle v FAPL）与 C-04 亦为不同案件。✅
- 若负责人把 B-05 换成 DKH 判决页，则与 C-04 同案不同格式，需另行裁决（本清单未这样做）。

### 4.4 「不得把仲裁裁决冒充法院判决」核对

- C-04 为英格兰高等法院 Chancery Division 判决（2024-11-21），**非仲裁裁决**。✅
- B-05B 为高等法院 Commercial Court 判决（[2021] EWHC 450 (Comm)），**非仲裁裁决**。✅
- 未使用任何英超纪律委员会/仲裁庭裁决充当法院判决。✅

---

## §5　登录墙与 JS 样本证据核对

### 5.1 登录墙（2 条）：证据充分

| 编号 | 出版商 | 证据 | 强度 |
|---|---|---|---|
| A-17 | The Times | `thetimes.com/subscribe` 公开写明「Get unlimited access to all of The Times」「Unlimited smartphone, web and tablet access」「Exclusive subscriber-only newsletters」——全站订阅制 | **高**（出版商自身订阅政策） |
| A-18 | The Times | 同上 | **高** |

结论：**2 条登录墙反例成立**，可支撑 E-5 的 `fetch_blocked` 预期。**保留不替换**。

**边界**：首版记录到 The Sun / Telegraph 索引页被 403 / Akamai 拒绝，**这两家不得作为登录墙反例**——403 是反爬拒绝，不是订阅墙。本清单未使用。✅

### 5.2 A-19：已按裁决移出并替换（第三阶段）

| 项 | 结果 |
|---|---|
| 原 A-19（The Athletic） | **移出 E-1 样本**，移入「已移除」表，**不计入任何样本组**。理由：全站订阅制，实测极可能 `fetch_blocked`，留在 20 条内会稀释分母 |
| 新 A-19（Evening Standard） | `https://www.standard.co.uk/sport/football/brentford-fc-thiago-red-card-verdict-appeal-b1304371.html`，标题「Brentford learn Thiago red card verdict after official appeal」 |
| 新 A-19 可访问性 | Evening Standard 为**免费阅读**站点，无全站订阅墙；依据是其公开栏目页直接列出全部文章入口、站点无付费订阅声明。**站点级判断，非页面级实测** |
| 新 A-19 身份实测 | `publisher_id = standard.co.uk`、`SUPPORTED`、`qualifies_as_reliable = True`（本地函数计算） |
| 若实测被墙 | 按实际结果记录为失败，**不得回填成 E-5 的登录墙反例**（E-5 名额固定为 A-17/A-18） |

> 替换后 A 组仍为 20 条（18 正常 + 2 登录墙），出版商数回到 9 家，E-1 分母不变。

### 5.3 JS 渲染（1 条）：独立 E-6 样本

| 项 | 内容 |
|---|---|
| 编号 / URL | **A-JS-01** / `https://www.premierleague.com/en/match/2645292/manchester-united-vs-aston-villa/overview` |
| 状态 | `JS_RENDERING_CANDIDATE_PENDING_RUNTIME_VERIFICATION` |
| **归属** | **E-6 专用样本，独立于 E-1 的 20 条**（按裁决 4），不占 E-1 名额 |
| 来源 | **项目负责人指定**（首版 J-1） |
| 本轮是否请求 | **否**（零请求） |
| 存在性 | **未验证** |
| 渲染方式 | **未验证** |
| 公开间接证据 | 仅站点级：`premierleague.com/en/news` 索引页出现 `plapp://match/2645294` 客户端深链，说明比赛中心由前端路由承载 |
| 是否声称「已证明依赖 JS」 | **否** |
| 预期结果 | **不预设**。按 E-6 必须**恰好** `extract_partial`；按 E-6R 必须**非 `ok`**。两条判据分别判定、分别记录（见 §6.3） |

**为什么不给它写「预期 `extract_partial`」**：那等于预先写死结论。任务书要求「实际结果决定」，本清单遵守。

### 5.4 已排除的候选（避免重复劳动）

- **The Sun / The Telegraph**：索引页被站点拒绝（403 / Akamai+TollBit），按禁止绕过条款排除。
- **聚合站/镜像站/二手转载**：`football-bbc.com`、`eplreport.com`、`xgstat.com`、`www1.skysports.com`、`baijiahao.baidu.com`、`weibo.com`、`mp.weixin.qq.com`、`bbs.hupu.com`、`k.sina.com.cn`。
- **列表页/首页**：`premierleague.com/`、`skysports.com/football/news`、`skysports.com/premier-league-table`、`bleacherreport.com/epl`。
- **非英超题材**：Reuters 的 MLS / 法甲 / 意甲条目。
- **本轮新增排除**：UEFA「Summary of key amendments」PDF（非规则正文）、GOV.UK《Still ill?》研究报告（非规则文件）、IFR 新闻稿改当「指导文件」（类别不符）。

---

## §6　验收口径：负责人已裁决（第三阶段落地）

### 6.1 原文依据

`IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` §7.7（1078–1084 行）：

```
| E-1 | 20 个新闻页批量 | 通过数 ≥16 |
| E-5 | 登录墙页（2 个） | 判为 `fetch_blocked`，**不计入失败**（预期失败） |
```

§5 T2 验收（763 行）：`① 20 个真实新闻页 ≥16 个通过三条「成功」定义`；§5 目标（760 行）：`HTML 抽取率达到 80% 门槛`。

### 6.2 三种互不相同的算法（原文未指定）

| 口径 | 分母 | 门槛 | 实际要求 | 与「80%」自洽性 |
|---|---|---|---|---|
| 甲 | 20 | ≥16 通过 | 2 条登录墙不占失败名额，但仍占分母 → 18 条中最多失败 2 条，即 **16/18 = 88.9%** | 自洽（16/20=80%），但**实际严于 80%** |
| 乙 | 18 | ≥16 通过 | 登录墙从分母剔除 → 16/18 = 88.9% | 数值同甲，但报告写「16/20」与「16/18」结论不同 |
| 丙 | 18 | ≥15 通过 | 18×0.8=14.4 → 15 | 自洽，但把门槛从 16 降到 15，**违反「不得擅自改门槛」** |

### 6.3 两种统计呈现模板（供选择，不代裁）

**模板 A（最贴原文，建议用于正文）**

```
样本总数                20
其中预期失败（登录墙）      2   → fetch_blocked，不计入失败
可判定样本              18
通过                    16
未通过                   2
判定：16 / 20 = 80.0%（达 E-1 ≥16）  且  2/2 登录墙均 fetch_blocked（达 E-5）
```

**模板 B（单指标「HTML 抽取率」）**

```
有效样本                18   （剔除 2 条预期失败反例）
通过                    16
抽取率                  16 / 18 = 88.9%（达 80% 门槛）
```

### 6.3 E-6 与 E-6R 的判定（裁决 7：两条判据分列，不得混用）

| 判据 | 要求 | `extract_partial` | `timeout` / `fetch_blocked` | `ok` |
|---|---|---|---|---|
| **E-6**（原始计划 §7.7） | 结果**恰好**为 `extract_partial` | ✅ 通过 | ❌ 未通过 | ❌ 未通过（且属谎报） |
| **E-6R**（任务书） | 结果**不得为 `ok`** | ✅ 通过 | ✅ 通过 | ❌ 未通过 |

> 同一份 A-JS-01 若返回 `timeout`，则 **E-6 未通过、E-6R 通过**。报告必须同时给出两个结论，**禁止只写其中一个**，也禁止用 E-6R 的宽松结论替代 E-6 的严格结论。

### 6.4 裁决落地对照（原「待裁决 7 项」全部关闭）

| # | 原疑点 | 裁决 | 落地 |
|---|---|---|---|
| 1 | C-02 处置 | 保留 GAP，不再寻找替代 | ✅ 无替代文件；14.6MB/7.8MB/修订摘要/研究报告一律不得使用 |
| 2 | C-05 处置 | 保留 GAP；DCMS 仅作备用资料 | ✅ DCMS 标 `BACKUP_MATERIAL`，**不计入 IFR 正式样本** |
| 3 | E-7R/E-8R 份数 | 保留 5 份，不得降为 3 份 | ✅ 门槛表保留 5 份；**如实标注本批次无法满足** |
| 4 | A-JS-01 计分 | 独立为 E-6 样本，不计入 E-1 | ✅ 已移出 E-1，E-1 分母固定 20 |
| 5 | A-19 归类 | 移出，替换为一条正常可访问样本 | ✅ 新 A-19 = Evening Standard；原条目入「已移除」 |
| 6 | E-1 计分口径 | 20 条、≥16 通过；登录墙单独统计、不计失败 | ✅ 采用 §6.3 之前的「模板 A」：分母 20，16/20=80% |
| 7 | E-6 严格度 | 恰好 `extract_partial`；E-6R 非 `ok` 单列 | ✅ 见 §6.3 双判据表 |

---

## §7　其他执行口径疑点

| # | 疑点 | 事实 | 影响 |
|---|---|---|---|
| 1 | `fetch_many` 单次上限 | `MAX_REQUESTS_PER_TOPIC = 16`，E-1 需 20 页，超限抛 `ValueError` | 必须**分批 2×10**（计划 §8.3 有「分 2 批跑」依据）；不得改常量 |
| 2 | 2MB 上限 vs 大 PDF | Handbook 14.6MB / 7.8MB 必被截断 | 会把 `PARSER_UNAVAILABLE` 污染成 `fetch_blocked` |
| 3 | `pulselive.com` 主机 | C-01 的 `publisher_id` 为 `pulselive.com` | 基线报告「官方 PDF 发布者」字段与直觉不符 |
| 4 | `thetimes.com` 未登记 | 注册表只有 `thetimes.co.uk` | The Times 两条样本 `publisher_id` 与登记值不一致 |
| 5 | `.gov.uk` 系列判 UNKNOWN | `bare_second_level_suffix` | B-04 / B-05B / C-03 / C-05 备用四条 `qualifies_as_reliable=False` |
| 6 | 无重试 | `acquisition.fetch()` 单次请求 | 与计划 §8.2「每 URL 最多 1 次重试」不符；瞬时失败会被直接记失败 |
| 7 | C-03 / C-04 体积未知 | 两个平台均不标体积 | 若 >2MB 会变成 `fetch_blocked`，需替换 |

---

## §8　缺失与不合格样本说明

### 8.1 缺失（2 项，均为 C 组）

| 项 | 缺口 | 原因（本轮已核实） | 可否补齐 |
|---|---|---|---|
| C-02 | SCR / 足球财务规则 PDF | 英超官方无独立 SCR 文件，规则正文只在 Handbook 附录 2/3；Handbook 14.6MB / 7.8MB 均超 2MB；UEFA 全文非 PDF、直链只有修订摘要 | **裁决：保留 GAP，不再寻找替代** |
| C-05 | 监管机构（IFR）正式公告/指导 PDF | IFR 在 GOV.UK 上零 publication / 零 guidance，仅有 4 条新闻 | **裁决：保留 GAP；DCMS 仅作备用资料，不计入 IFR 正式样本** |

### 8.2 需降级或带风险使用的条目

| 编号 | 问题 | 处理 |
|---|---|---|
| A-19（原 The Athletic） | 全站订阅制，可能 `fetch_blocked` | **已按裁决移出并替换**为 Evening Standard 免费文章；原 URL 不计入任何样本组 |
| A-JS-01 | 存在性/渲染方式/正文可得性全未验证 | 标 `PENDING_RUNTIME_VERIFICATION`，结果由实测决定 |
| B-05 | 正文可能不足 3 段（治安法院判决页） | 保留 + 备用 B-05B |
| B-05B | 结构预期强，但 `publisher_id` 判 UNKNOWN | 结构问题与身份问题**分开**评估 |
| C-03 / C-04 | 体积未证 | `SIZE_UNVERIFIED`，不填估算值 |
| C-05 备用 | DCMS 政府文件，非 IFR 发布 | 明确标注，不冒充 |

---

## §9　第一阶段偏差更正（自我披露）

第一阶段审计 §9 曾声明「未对任何候选 URL 发起请求」。该声明**不准确，本轮更正**：

- 第一阶段在检索 B-05 的 PDF 直链时，曾对 **B-05 的判决页 URL**（`judiciary.uk/judgments/national-crime-agency-v-the-football-association-premier-league-limited/`）发起过 **1 次**页面抓取。
- 该次抓取的目的仅为定位 PDF 直链，**未用于正文结构评估**，也未记录段落/字符数；本审计**不据此声称任何 B-05 结构结论**。
- 除该条外，第一阶段其余网络访问对象均为**索引页 / 文档列表页 / 订阅说明页**，非候选 URL。
- **本阶段（第二阶段）对 30 条候选 URL 零请求**，包括 A-JS-01、B-05、B-05B、C-01…C-05。

之所以主动披露：本轮结论中「B-05 结构未验证」「JS 候选未验证」都依赖这条边界，若边界记录不实，结论的可信度也不成立。

---

## §10　边界声明

1. 本阶段对 30 条候选 URL **零请求**；未运行 `TV_INCLUDE_NETWORK=1`；未调用 `fetch_many`；未执行串行 HTTP GET。
2. 未绕过登录墙、付费墙、403 或反爬；未重试被拒站点；未使用代理；未新增依赖。
3. 未修改 `acquisition.py`、`run_tv.py`、`requirements`、实施计划、设计文件、`test_extraction_gate.py`；未创建 `docs/reports/T2_EXTRACTION_BASELINE.md`。
4. 未执行 Git 写操作；未访问生产目录 `D:\premier-league-bot`。
5. 所有 `publisher_id` 结论来自本地函数调用（`normalize_publisher` / `publisher_id_for`），已注明为**实测**而非静态阅读推断。

---

## §11　裁决状态与剩余待授权事项

### 11.1 原「待裁决 7 项」：**全部关闭**

见 §6.4 落地对照表。无遗留裁决事项。

### 11.2 剩余待项目负责人授权 / 决策的 3 项（非裁决遗留，属执行前置）

| # | 事项 | 说明 |
|---|---|---|
| 1 | **部分测试授权** | A 组 20 条 + B 组 5 条已具备冻结条件，可先授权 E-1/E-2/E-5/E-6 的串行只读实测；C 组因 2 个 GAP 无法按 5 份执行 |
| 2 | **C 组后续路径** | 三个方向：① 待 IFR 发布正式文件后补 C-05；② 由负责人另行指定 SCR 规则来源；③ C 组整体暂缓，仅执行 A/B 组 |
| 3 | **B-02 协议升级** | 索引页给的是 `http://`，冻结时是否允许按 `https://` 请求，需明确（不改 URL 语义，仅协议升级） |

> 本阶段**不**对上述 3 项自行处置；不进入任何网络实测。
