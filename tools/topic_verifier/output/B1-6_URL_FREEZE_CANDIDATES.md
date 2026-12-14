# B1-6：30 条真实样本 URL 候选清单（第三阶段·裁决落地版）

| 项 | 值 |
|---|---|
| 项目目录 | `D:\yuewei-intelligence-dev` |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| 首版采集 | 2026-11-10 |
| 第二阶段修补 | 2026-11-11（JS 候选落实、付费墙风险标注、C-02/C-05 核查） |
| 第三阶段 | 2026-11-11（负责人裁决落地） |
| 本阶段性质 | **只读整理**。对全部候选 URL **零请求**；未运行 `TV_INCLUDE_NETWORK=1`；未调用 `fetch_many`；未执行串行 HTTP GET |
| 文件状态 | 临时输出，所在目录被 `.gitignore:247` 忽略，不进入版本控制 |

---

## 0. 证据获取方法（必读）

本清单中**所有** URL、标题、日期、文件大小，均来自**公开索引页 / 公开检索结果 / 官方文档列表页**的页面元数据，不来自对候选 URL 本身的抓取。

1. 打开出版商**栏目索引页**（`bbc.com/sport/football`、`theguardian.com/football`、`skysports.com/football/news`、`espn.com/soccer/`、`reuters.com/sports/soccer/`、`thetimes.com/sport/football`、`independent.co.uk/sport/football`、`dailymail.co.uk/sport/football/`、`standard.co.uk/sport/football`），读出**标题、完整 URL、页面显示时间**。
2. 打开**官方文档列表页**（`premierleague.com/en/media/publications`、`gov.uk` 机构页与检索页、`uefa.com` 俱乐部准入页），读出**文件名、发布日期、体积、直链**。
3. 检索结果标题/日期/摘要作补充来源，条目内注明「来源：搜索结果」。

**因此**：索引页本身不是样本；相对时间不换算为绝对日期；体积未标注一律写 `SIZE_UNVERIFIED`，**不填估算值**。

---

## 0.1 负责人裁决落地对照（7 项，全部已执行）

| # | 裁决 | 落地结果 |
|---|---|---|
| 1 | C-02 保留 GAP，不再寻找替代 | ✅ 已停止检索，C-02 标记 GAP，无替代文件 |
| 2 | C-05 保留 GAP，DCMS 仅作备用资料，不计入 IFR 正式样本 | ✅ C-05 = GAP；DCMS 影响评估标 `BACKUP_MATERIAL`，**不计入样本** |
| 3 | E-7R/E-8R 保留 5 份门槛，不得降为 3 份 | ✅ 门槛表保留「5 份」；同时如实标注**当前仅 3 份候选，本批次无法满足该门槛** |
| 4 | A-JS-01 独立作为 E-6 样本，不计入 E-1 的 20 条 | ✅ 移入 §A.4「E-6 独立样本」，明确「不占 E-1 名额」 |
| 5 | A-19 The Athletic 移出，替换为一条正常、公开可访问的新闻页 | ✅ 新 A-19 = Evening Standard 文章（第 9 家出版商）；The Athletic 条目移入 §A.5「已移除」 |
| 6 | E-1：20 条、≥16 通过；A-17/A-18 登录墙单独统计，不计抽取失败 | ✅ 20 条 = 18 正常 + 2 登录墙；门槛 16/20 不变 |
| 7 | E-6 严格按原始计划要求**恰好** `extract_partial`；E-6R 的非 `ok` 判据单列 | ✅ 两条判据在「验收口径」分两行列出，互不替代 |

---

## A 组：20 条新闻样本（18 正常计分 + 2 登录墙单独统计）

覆盖 **9 家出版商**：BBC、The Guardian、Sky Sports、ESPN、The Independent、Reuters、The Times、**Evening Standard**、Daily Mail。

> **计数规则（按裁决 6）**：A 组 20 条 = **18 条正常计分样本** + **2 条登录墙（A-17、A-18）**。登录墙**单独统计**、**不计为抽取失败**；E-1 门槛仍为「20 条中 ≥16 条通过」，**未降低**。
> **JS 样本（A-JS-01）不在本节内**，见 §A.4。

### A.1 正常计分样本（18 条）

| 编号 | 出版商 | 文章标题 | 发布时间 | URL | 选择理由 | 状态 |
|---|---|---|---|---|---|---|
| A-01 | BBC | Chelsea staff warned over Fantasy Premier League use | 相对时间：16 小时前（采集于 2026-11-10） | `https://www.bbc.com/sport/football/articles/c98rzr51rlvpo` | 足球商业/合规题材；BBC 为注册表内已登记发布者 | CANDIDATE |
| A-02 | BBC | Incident-by-incident: Was it a bad weekend for VAR? | 相对时间：14 小时前 | `https://www.bbc.com/sport/football/articles/c6n9r93dnr9do` | 裁判/VAR 题材，逐条分析结构，段落数充足 | CANDIDATE |
| A-03 | BBC | What can you read into Premier League table after 10 games? | 相对时间：1 天前 | `https://www.bbc.com/sport/football/articles/c91463n3mlzlo` | 赛事数据分析长文 | CANDIDATE |
| A-04 | BBC | Tottenham set to complain to Pro Ref after Bogle escapes red card | 相对时间：2 天前 | `https://www.bbc.com/sport/football/articles/c39wz9llg255o` | 裁判争议，英超俱乐部 | CANDIDATE |
| A-05 | The Guardian | Gómez hits another stunner as Brighton beat 10-man Brentford to go second | 2026-11-08 | `https://www.theguardian.com/football/2026/nov/08/brighton-brentford-premier-league-match-report` | 英超比赛报道；Guardian 正文为多段结构 | CANDIDATE |
| A-06 | The Guardian | Premier League: 10 talking points from the weekend's action | 2026-11-09 | `https://www.theguardian.com/football/2026/nov/09/premier-league-10-talking-points-weekend-action` | 英超综述，段落极多，适合验证段落计数 | CANDIDATE |
| A-07 | The Guardian | How can playing for Manchester City fit into Guéhi's moral universe? | 2026-10-30 | `https://www.theguardian.com/football/2026/oct/30/manchester-city-financial-charges-guilty-marc-guehi-premier-league` | 足球监管/财务指控题材，观点长文 | CANDIDATE |
| A-08 | Sky Sports | Tom Brady leaves Birmingham — NFL legend and minority owner makes shock departure after three years | 索引页未标注日期 | `https://www.skysports.com/football/news/13610387/tom-brady-leaves-birmingham-nfl-legend-and-minority-owner-makes-shock-departure-after-three-years` | 俱乐部股权/所有权题材；已登记发布者 | CANDIDATE |
| A-09 | Sky Sports | Michael Carrick future: Man Utd will not rush decision over head coach's tenure despite dropping into relegation zone | 索引页未标注日期 | `https://www.skysports.com/football/news/13610315/michael-carrick-future-man-utd-will-not-rush-decision-over-head-coachs-tenure-despite-dropping-into-relegation-zone` | 英超主帅/俱乐部治理 | CANDIDATE |
| A-10 | ESPN | Sources: Chelsea warn staff over Fantasy Premier League team leaks | 相对时间：16 小时前 | `https://www.espn.com/soccer/story/_/id/50435016/chelsea-staff-fantasy-premier-league-leaks` | 与 A-01 同题材、不同出版商，可用于跨来源独立性对照 | CANDIDATE |
| A-11 | ESPN | Ratcliffe chose to appoint rookies at Man United, and it has them facing relegation fight | 相对时间：17 小时前 | `https://www.espn.com/soccer/story/_/id/50430907/manchester-united-transfers-carrick-premier-league-ratcliffe` | 俱乐部所有权与治理分析长文 | CANDIDATE |
| A-12 | The Independent | The real reason why Man Utd are desperate to avoid sacking Carrick | 索引页未标注日期 | `https://www.independent.co.uk/sport/football/manchester-united-michael-carrick-ratcliffe-glazers-b3081820.html` | 俱乐部治理深度分析 | CANDIDATE |
| A-13 | The Independent | Man United's unique comeback leaves no one knowing how to feel | 索引页未标注日期 | `https://www.independent.co.uk/sport/football/man-united-aston-villa-premier-league-result-report-b3081320.html` | 英超比赛报道 | CANDIDATE |
| A-14 | Reuters | Brady ends three-year spell as Birmingham City investor | 2026-11-09 | `https://www.reuters.com/sports/soccer/brady-ends-three-year-spell-birmingham-city-investor-2026-11-09/` | 俱乐部所有权；通讯社原始稿 | CANDIDATE |
| A-15 | Reuters | England call up Burn in place of injured Guehi | 2026-11-09 | `https://www.reuters.com/sports/soccer/england-call-up-burn-place-injured-guehi-2026-11-09/` | 英超球员/国家队题材 | CANDIDATE |
| A-16 | Reuters | Netherlands lose Van Dijk and Brobbey for Nations League games | 2026-11-09 | `https://www.reuters.com/sports/soccer/netherlands-lose-van-dijk-brobbey-nations-league-games-2026-11-09/` | 英超球员伤病；Reuters 段落较短，可观察门槛临界值 | CANDIDATE |
| **A-19** | **Evening Standard** | **Brentford learn Thiago red card verdict after official appeal** | 索引页未标注日期 | `https://www.standard.co.uk/sport/football/brentford-fc-thiago-red-card-verdict-appeal-b1304371.html` | **替换 The Athletic 的新样本**：裁判/纪律题材、英超俱乐部；Evening Standard 为免费阅读站点，非订阅制；构成第 9 家出版商 | CANDIDATE |
| A-20 | Daily Mail | Michael Carrick facing the sack at Man United: Mauricio Pochettino the frontrunner to replace beleaguered boss | 索引页未标注日期 | `https://www.dailymail.com/sport/football/article-16279641/Michael-Carrick-sack-Man-United-Mauricio-Pochettino.html` | 长文报道 | CANDIDATE |

> **A-19 的可访问性说明**：Evening Standard（`standard.co.uk`）为**免费阅读**站点，无 The Times 式全站订阅墙；判断依据是其公开栏目页可直接列出全部文章入口，且站点无付费订阅声明。**仍属站点级判断，非页面级实测**——冻结后若实测被墙，按实际结果记录，不得回填为登录墙反例。

### A.2 登录墙样本（2 条，单独统计，不计为抽取失败）

| 编号 | 出版商 | 文章标题 | 发布时间 | URL | 预期结果 | 证据 |
|---|---|---|---|---|---|---|
| A-17 | The Times | Carrick on brink of sack with Pochettino and Emery in frame | 索引页未标注日期 | `https://www.thetimes.com/sport/football/article/michael-carrick-man-united-future-premier-league-head-coach-97qznlxz8` | `fetch_blocked` | **高**：`thetimes.com/subscribe` 公开写明「Get unlimited access to all of The Times」「Unlimited smartphone, web and tablet access」「Exclusive subscriber-only newsletters」——全站订阅制 |
| A-18 | The Times | Brady quits Birmingham after only three years | 索引页未标注日期 | `https://www.thetimes.com/sport/football/article/tom-brady-quits-birmingham-city-sky-bet-championship-pmgzm2dw6` | `fetch_blocked` | **高**：同上，同一出版商同一订阅政策 |

**统计规则**：这两条**单独成表统计**，用于 E-5；**不计为 E-1 的抽取失败**，但**仍占 E-1 的 20 条分母**（门槛 16 不变）。

### A.4 E-6 独立样本：JS 渲染候选（1 条，**不计入 E-1 的 20 条**）

| 项 | 内容 |
|---|---|
| 编号 | **A-JS-01**（原 J-1） |
| URL | `https://www.premierleague.com/en/match/2645292/manchester-united-vs-aston-villa/overview` |
| 状态 | `JS_RENDERING_CANDIDATE_PENDING_RUNTIME_VERIFICATION` |
| 归属 | **E-6 专用样本**，按裁决 4 **独立于 E-1 的 20 条** |
| 来源 | 项目负责人指定 |
| 本轮是否请求 | **否**（零请求） |
| 存在性 / 渲染方式 / 正文可得性 | **三者均未验证** |
| 公开间接证据 | 仅站点级：`premierleague.com/en/news` 索引页出现 `plapp://match/2645294` 客户端深链，说明比赛中心由前端路由承载 |
| 是否声称「已证明依赖 JS」 | **否** |
| 预期结果 | **不预设**。按 E-6：结果**必须恰好为 `extract_partial`**；按 E-6R：**不得为 `ok`**（两条判据分列，见「验收口径」） |
| 若返回 `ok` | **如实记录 E-6 未通过**，不得篡改预期、不得事后改判为「不算样本」 |

### A.5 已移除条目（1 条，不计入任何样本）

| 原编号 | 出版商 | 标题 | URL | 移除原因 |
|---|---|---|---|---|
| A-19（原） | The Athletic（NYT 旗下） | Manchester United expected to sack Michael Carrick as head coach | `https://www.nytimes.com/athletic/7768165/2026/11/09/michael-carrick-sacked-manchester-united/` | 按裁决 5 移出。The Athletic 为**全站订阅制**，实测极可能 `fetch_blocked`，与「正常、公开可访问」定位冲突，留在样本内会稀释 E-1 分母。**该 URL 不再属于任何样本组**，仅作记录 |

---

## B 组：5 条官方网页（+1 备用，不提前宣称已验证）

| 编号 | 机构类别 | 页面标题 | 发布时间 | URL | 状态 |
|---|---|---|---|---|---|
| B-01 | 英超官方机构（Premier League） | Premier League sets 'Football Principles' for 2026/27 season | 2026-06-12（来源：搜索结果） | `https://www.premierleague.com/en/news/4674118/premier-league-sets-football-principles-for-202627-season` | CANDIDATE |
| B-02 | 英格兰足总（The FA） | New FA and WSL Football research project | 2026-11-05（索引页显示 `05.11.26`） | `http://www.thefa.com/news/2026/nov/05/the-fa-and-wsl-football-announce-landmark-acl-research-project-20260511` | CANDIDATE（索引页给 `http://`，冻结时确认能否升级 `https://`） |
| B-03 | 足球俱乐部官方网页 | The numbers behind our joint-best start in 140 years | 索引页未标注日期 | `https://www.arsenal.com/news/the-numbers-behind-our-joint-best-start-in-140-years-adCnY5m121Av` | CANDIDATE |
| B-04 | 独立足球监管机构（IFR） | Five Non-Executive Directors appointed to the Independent Football Regulator | 2026-02-19 | `https://www.gov.uk/government/news/five-non-executive-directors-appointed-to-the-independent-football-regulator` | CANDIDATE |
| B-05 | 英国法院/司法机构 | National Crime Agency -v- The Football Association Premier League Limited | 2026-09-11 | `https://www.judiciary.uk/judgments/national-crime-agency-v-the-football-association-premier-league-limited/` | CANDIDATE（**正文结构未验证**） |
| **B-05B** | 英国法院/司法机构（**备用**） | Newcastle United Football Company Ltd v Football Association Premier League Ltd & Ors | 2021-03-05 | `https://caselaw.nationalarchives.gov.uk/ewhc/comm/2021/450` | **BACKUP（未验证）** |

**B 组边界（按裁决「二」）**

- **B-05B 只作备用**：本清单**不宣称**它已通过正文结构验证，**也不宣称**它已通过发布者身份验证。已知实测事实：`publisher_id = unknown:caselaw.nationalarchives.gov.uk`、`reason = bare_second_level_suffix`、`qualifies_as_reliable = False`。**结构问题与身份问题必须分开评估**，不能用「结构更好」掩盖身份判 UNKNOWN。
- B-05 正文结构**未验证**（本轮禁 GET）；若实测不足 500 字符 / 3 段，B 组只剩 4 条可过，**恰压 E-2 的 ≥4/5 门槛**。
- B-04 由 GOV.UK 托管，`publisher_id` 判 `unknown:gov.uk`，属已知 fail-closed 行为，报告中须原样记录。

---

## C 组：5 份官方 PDF —— 3 条候选 + 2 个 GAP

约束：`MAX_RESPONSE_BYTES = 2MB`，优先 ≤2MB。**按裁决 3，验收门槛仍为 5 份，不降低。**

| 编号 | 类别 | 文件标题 | 发布日期 | 大小 | URL | 状态 |
|---|---|---|---|---|---|---|
| C-01 | 英超官方规则文件 | Premier League Youth Development Rules 2026/27 | 2026-08-03 | **1.9MB**（发布方标注） | `https://resources.premierleague.pulselive.com/premierleague/document/2026/08/04/ed027f9c-8d75-4693-adc2-89342cbb09c5/Handbook_2026-27_PL-Youth-Rules_Digital.pdf` | **CANDIDATE** |
| C-02 | SCR / 足球财务规则 | **缺口（按裁决保留）** | — | — | — | **GAP** |
| C-03 | 俱乐部正式财务报表 | THE LIVERPOOL FOOTBALL CLUB AND ATHLETIC GROUNDS LIMITED — Group of companies' accounts made up to 31 May 2025 | 2026-03-04 归档（账期截至 2025-05-31） | **`SIZE_UNVERIFIED`**（Companies House 标 38 页，不标字节数） | `https://find-and-update.company-information.service.gov.uk/company/00035668/filing-history/MzUwNzg0MzI1NmFkaXF6a2N4/document?format=pdf&download=0` | **CANDIDATE（体积未证）** |
| C-04 | 真实法院判决书 | DKH Retail Ltd & Ors v City Football Group Ltd（2024-11-21，Chancery Division） | 判决日 2024-11-21 | **`SIZE_UNVERIFIED`** | `https://www.judiciary.uk/wp-content/uploads/2025/01/DKH-Retail-and-others-v-City-Football-Group-Ltd-21.11.24.pdf` | **CANDIDATE（体积未证）** |
| C-05 | 监管机构正式公告/指导文件 | **缺口（按裁决保留）** | — | — | — | **GAP** |
| （备用资料） | 不计入样本 | DCMS《Impact assessment: Regulation of English men's professional football》 | 2024-03-19 | 1.33MB / 70 页（GOV.UK 标注） | `https://assets.publishing.service.gov.uk/media/65f333569d99de001d03df47/IFR_Football_Governance_-_Impact_Assessment__final_stage_.pdf` | **`BACKUP_MATERIAL`（不计入 C 组）** |

### C.1 两个 GAP 的既定结论（按裁决，不再检索）

| 编号 | 结论 | 依据（第二阶段已核实，此处仅复述） |
|---|---|---|
| C-02 | **GAP，不寻找替代** | 英超官方出版物总列表中标题含 Rules/Handbook 的仅 3 项（Handbook 2026/27 14.6MB、Handbook 2025/26 7.8MB、Youth Rules 1.9MB）；官方解释页明写「rules in Appendices 2 and 3 of the Premier League Handbook」→ SCR 规则正文只随 Handbook 发布，无独立 PDF |
| C-05 | **GAP，DCMS 仅作备用资料** | GOV.UK IFR 机构页与按机构检索仅返回 4 条新闻，**零 publication / 零 guidance** → IFR 无自有正式公告或指导文件 PDF |

**明确禁止（按裁决）**：不得用 14.6MB / 7.8MB Handbook、不得用 UEFA「Summary of key amendments」、不得用《Still ill?》研究报告、不得用 DCMS 文件冒充 IFR 文件来填 C 组。

### C.2 体积标注纪律

- C-03、C-04 继续 `SIZE_UNVERIFIED`，**不得估算**。
- 残留风险：若任一 >2MB，2MB 截断会使状态变为 `fetch_blocked` 而非 `PARSER_UNAVAILABLE`；发生时按实际值记录并申请替换。

---

## 状态汇总

| 组 | 要求 | 已提交 | 构成 | GAP |
|---|---|---|---|---|
| A 新闻 | 20（E-1 分母） | **20** | 18 正常计分 + 2 登录墙（单独统计） | 0 |
| A JS（E-6） | 1（独立） | **1** | A-JS-01，不计入 E-1 | 0 |
| B 官方 | 5 | **5** + 备用 1 | 5 主样本；B-05B 仅备用、未验证 | 0 |
| C PDF | 5（门槛不降） | **3** | C-01 已证体积；C-03/C-04 体积未证 | **2（C-02、C-05）** |
| **合计可提交样本** | — | **28 条 URL + 1 条 E-6 样本 + 1 条备用** | — | **2** |

---

## 验收口径（严格保留原计划）

| 项 | 原始门槛 | 本轮状态 | 判定方式 |
|---|---|---|---|
| **E-1** | 20 条新闻页，**通过数 ≥16** | 20 条在册（18 正常 + 2 登录墙） | 分母 20 不变；登录墙不计失败但仍占分母 |
| **E-2** | 5 条官方页，**≥4 通过** | 5 条在册 + 1 备用 | B-05 结构未验证，零容错 |
| **E-5** | 2 条登录墙判 `fetch_blocked`，**不计入失败** | A-17/A-18 | **单独统计**，不与 E-1 合并 |
| **E-6** | JS 页**恰好** `extract_partial`，不得谎报 `ok` | A-JS-01 | 严格：`extract_partial` 以外的任何结果均记未通过 |
| **E-6R** | JS 页**不得报告 `ok`**（允许 `extract_partial` 等非 `ok`） | A-JS-01 | 宽松：任一非 `ok` 均可 |
| **E-7R / E-8R** | **5 份** PDF 判 `PARSER_UNAVAILABLE`、不产生正文、记录元数据 | 仅 3 份候选 | **门槛不降**；本批次**无法满足**，须先补齐 C-02/C-05 |

> **E-6 与 E-6R 必须分两行判、不得混用**：同一份 A-JS-01 若返回 `timeout`，则 **E-6 未通过**（非 `extract_partial`）、**E-6R 通过**（非 `ok`）。报告须同时给出两个结论，禁止只写其中一个。

**网络测试报告必须分别列出（不得合并）**：① 新闻总数及原始门槛 ② 正常新闻抽取结果 ③ 登录墙反例识别结果 ④ JS 候选实际验证结果。

---

## 本轮未做的事（边界声明）

1. **对全部候选 URL 零请求**：未运行 `TV_INCLUDE_NETWORK=1`，未调用 `fetch_many`，未执行串行 HTTP GET，未运行任何真实网络抽取测试。
2. 未绕过任何登录墙、付费墙、403 或反爬；未使用代理；未新增依赖。
3. 未修改代码、测试、实施计划、设计文件、`test_extraction_gate.py`、`docs/reports/T2_EXTRACTION_BASELINE.md`。
4. 未执行任何 Git 写操作（含 commit）；未访问生产目录 `D:\premier-league-bot`。
5. 未虚构任何 URL、标题、日期、体积或网页特征；未估算体积；未用不合格文件填 C 组。
