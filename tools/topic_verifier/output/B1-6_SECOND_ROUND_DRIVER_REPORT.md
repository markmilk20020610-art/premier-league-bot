# B1-6 第二轮网络测试驱动脚本报告

- 分支：`feat/topic-verifier-v22-t2-acquisition`
- 基线 HEAD：`f8c0ce4461f63190a79de21933c4f9ea72823de1`
- 生成时间：2026-11-11
- 本轮性质：**脚本准备 + 离线验证**。未发送任何 HTTP 请求，未运行采集器，未运行测试套件。

---

## 1. 脚本路径与指纹

| 项 | 值 |
|---|---|
| 路径 | `D:\tmp\b1_6_round2_probe.py`（**仓库外**，不进入版本库） |
| 行数 | 411 |
| SHA256 | `57ef4057882fe0a3bd9bffbe477cc4ffdcd204759aaff9411495d6f6d516fd07` |
| Python | 3.13.12（解释器实际版本） |
| 依赖 | 仅标准库 + 项目内 `tools.topic_verifier.acquisition`、`publisher_registry` |

> 上一轮预检报告记录的脚本 SHA256 为 `3f9fb3a8…`。该值为**初稿**指纹；本轮离线验证过程中发现并修复了一处致命缺陷（见 §4），并新增 `--out-dir`，故最终指纹为 `57ef4057…`。以本节为准。

---

## 2. 实际函数签名核对结果

**核对方式**：`inspect.signature()` 直接读取运行时对象，不依赖记忆或文档。

| 函数 | 运行时签名 | 脚本调用方式 | 结论 |
|---|---|---|---|
| `fetch_many` | `(urls, *, session=None, connect_timeout=5.0, read_timeout=15.0, max_bytes=2097152, allow_redirects=True, max_requests=16) -> list[FetchOutcome]` | `acq.fetch_many([url...])` | ✅ 一致。**确认无 `extractor` 参数**，故抽取必须另行调用 |
| `fetch` | `(url, *, session=None, connect_timeout=5.0, read_timeout=15.0, max_bytes=2097152, allow_redirects=True) -> FetchOutcome` | `acq.fetch(url)`（仅重试用） | ✅ 一致 |
| `extract_article` | `(outcome: FetchOutcome) -> ArticleExtraction` | `acq.extract_article(out)` | ✅ 一致 |
| `evaluate_extraction` | `(outcome: FetchOutcome, *, extraction: ArticleExtraction \| None = None) -> ExtractionGate` | `acq.evaluate_extraction(out, extraction=ext)` | ✅ 一致 |
| `to_record` | `(outcome, *, record_id=None, raw_text='', title='', published=None, created_at='', fetched_at=None) -> Record` | 全部以关键字传参 | ✅ 一致 |
| `normalize_publisher` | `(value: str \| None) -> PublisherIdentity` | `normalize_publisher(url)` | ✅ 一致（可直接传 URL） |

**`FetchOutcome` 实际字段（17 个，脚本全部按名访问，无猜测）**：
`url`、`final_url`、`status`、`http_status`、`content_type`、`mime`、`charset`、`body`、`body_sha256`、`content_length`、`truncated`、`redirects`、`elapsed_ms`、`detected_format`、`error_kind`、`error_detail`、`fetched_at`。

**常量核对**：`MAX_REQUESTS_PER_TOPIC=16`、`MAX_RESPONSE_BYTES=2097152`、`MIN_ARTICLE_CHARS=300` —— 与预检报告一致。

---

## 3. 双层状态口径（脚本的核心设计约束）

脚本**同时**记录两层状态，避免重演第一轮「判错层级」的问题：

| 字段 | 来源 | 语义 |
|---|---|---|
| `fetch_outcome_status` | `FetchOutcome.status.value` | **传输层**状态，由 `fetch()` 产生 |
| `record_fetch_status` | `to_record(...).fetch_status` | **入库**状态；`ok` + 正文 < 300 字符会被降级为 `extract_partial` |

验收判定（E-1 / E-2 / E-6）**一律使用 `record_fetch_status` 与 `ExtractionGate.passed`**，不使用传输层状态。

---

## 4. 离线验证结果

### 4.1 Python 语法编译

```
python -m py_compile b1_6_round2_probe.py   →   PY_COMPILE_OK
```

### 4.2 自检模式 `--self-test`（不联网）

```
字段数=28 缺失=无 多余=无
json 可序列化：通过
E-1: PASS 16/20
E-2: PASS 4/5
E-6: PASS | E-6R: PASS
边界断言：15/20→FAIL、ok→E-6/E-6R FAIL 均通过
重试覆盖与可序列化：通过（E-1 取重试后 20/20）
SELF-TEST 通过。
```

覆盖点：28 个必需字段齐备且无冗余；记录可 `json.dumps`；`16/20` 判 PASS、`15/20` 判 FAIL；`ok` 使 E-6 与 E-6R 同时 FAIL；重试结果覆盖首次结果。

### 4.3 dry-run 不触网的**强证明**（猴子补丁）

把 `fetch`、`fetch_many`、`fetch_records`、`fetch_articles` 全部替换为抛异常函数，再执行 `main(['--dry-run'])`：

```
rc = 0 | network calls = []
GUARD_OK: dry-run 未触发任何 fetch/fetch_many/fetch_records/fetch_articles
```

→ 证明 dry-run 路径**结构上不可能**发起请求，而非"仅靠约定"。

### 4.4 授权闸门验证

| 场景 | 返回码 | 是否触网 |
|---|---|---|
| `--execute a1`（无 `TV_INCLUDE_NETWORK=1`） | `2` | 否（`fetch_many` 未被调用） |
| `--execute`（有 env、无批次） | `2` | 否 |
| `--execute c` | `2`（argparse 拒绝：`invalid choice: 'c'`） | 否 |

→ **C 组在语法层被拒绝**，不可能因误操作而被请求。

### 4.5 全链路集成验证（合成 `FetchOutcome`，非真实样本）

用合成响应替换 `fetch_many`，把 `--out-dir` 指向临时目录，跑完整 `--execute a1` 流程：

```
gate3 rc = 0 | 实际传给 fetch_many 的 URL 数 = [10]
落盘 count = 10 | 每条字段数 = 28
A-01: outcome=ok  record=extract_partial  http=200  chars=0  gate=False  pub=bbc.co.uk
E-1 = INCOMPLETE 0/10
REGRESSION_OK
```

三点确认：
1. 写盘、字段、验收计数全链路可用；
2. 合成样本呈现 `outcome=ok` → `record=extract_partial`，**双层口径在驱动中正确落地**；
3. 只跑单批时 E-1 返回 `INCOMPLETE` 而非 `FAIL`（分母不足 20 时不误判），符合"分母固定 20"的裁决。

### 4.6 本轮发现并修复的缺陷

| 编号 | 缺陷 | 后果 | 处置 |
|---|---|---|---|
| **G-1** | `rec["effective"] = rec` 造成字典**自引用** | 写盘时 `json.dumps` 抛 `ValueError: Circular reference detected`，**一旦正式执行，每批都会在最后一步崩溃、结果全丢** | 已修复：删除 `effective` 字段，改为 `acceptance()` 内按 `r.get("retry")` 动态取"生效结果"；并在 `--self-test` 中固化"重试路径可序列化"回归断言 |

> 该缺陷若未在离线阶段发现，将在正式执行时暴露，代价是 26 次请求全部白做。这是本轮离线验证的主要价值。

---

## 5. 五个批次的样本清单及数量

**a1（10 条）**

| 槽位 | 候选 | 发布者判定 | URL |
|---|---|---|---|
| A-01 | A-01 | `bbc.co.uk` / SUPPORTED | `https://www.bbc.com/sport/football/articles/c98rzr51rlvpo` |
| A-02 | A-02 | `bbc.co.uk` / SUPPORTED | `https://www.bbc.com/sport/football/articles/c6n9r93dnr9do` |
| A-03 | A-03 | `bbc.co.uk` / SUPPORTED | `https://www.bbc.com/sport/football/articles/c91463n3mlzlo` |
| A-04 | A-04 | `bbc.co.uk` / SUPPORTED | `https://www.bbc.com/sport/football/articles/c39wz9llg255o` |
| A-05 | A-05 | `theguardian.com` / SUPPORTED | `https://www.theguardian.com/football/2026/nov/08/brighton-brentford-premier-league-match-report` |
| A-06 | A-06 | `theguardian.com` / SUPPORTED | `https://www.theguardian.com/football/2026/nov/09/premier-league-10-talking-points-weekend-action` |
| A-07 | A-07 | `theguardian.com` / SUPPORTED | `https://www.theguardian.com/football/2026/oct/30/manchester-city-financial-charges-guilty-marc-guehi-premier-league` |
| A-08 | A-08 | `skysports.com` / SUPPORTED | `https://www.skysports.com/football/news/13610387/tom-brady-leaves-birmingham-nfl-legend-and-minority-owner-makes-shock-departure-after-three-years` |
| A-09 | A-09 | `skysports.com` / SUPPORTED | `https://www.skysports.com/football/news/13610315/michael-carrick-future-man-utd-will-not-rush-decision-over-head-coachs-tenure-despite-dropping-into-relegation-zone` |
| A-10 | A-10 | `espn.com` / SUPPORTED | `https://www.espn.com/soccer/story/_/id/50435016/chelsea-staff-fantasy-premier-league-leaks` |

**a2（10 条）**

| 槽位 | 候选 | 发布者判定 | URL |
|---|---|---|---|
| A-11 | A-11 | `espn.com` / SUPPORTED | `https://www.espn.com/soccer/story/_/id/50430907/manchester-united-transfers-carrick-premier-league-ratcliffe` |
| A-12 | A-12 | `independent.co.uk` / SUPPORTED | `https://www.independent.co.uk/sport/football/manchester-united-michael-carrick-ratcliffe-glazers-b3081820.html` |
| A-13 | A-13 | `independent.co.uk` / SUPPORTED | `https://www.independent.co.uk/sport/football/man-united-aston-villa-premier-league-result-report-b3081320.html` |
| A-14 | **N-1** | `standard.co.uk` / SUPPORTED | `https://www.standard.co.uk/sport/football/why-conte-will-not-man-utd-manager-pochettino-b1304385.html` |
| A-15 | **N-2** | `standard.co.uk` / SUPPORTED | `https://www.standard.co.uk/sport/football/arsenal-fc-injury-ceedach-oneill-b1304262.html` |
| A-16 | **N-3** | `bbc.co.uk` / SUPPORTED | `https://www.bbc.com/sport/football/articles/c8wy9yzyzxnko` |
| A-17 | **P-1** | `nytimes.com` / SUPPORTED | `https://www.nytimes.com/athletic/7768165/2026/11/09/michael-carrick-sacked-manchester-united/` |
| A-18 | A-18 | `thetimes.com` / SUPPORTED | `https://www.thetimes.com/sport/football/article/tom-brady-quits-birmingham-city-sky-bet-championship-pmgzm2dw6` |
| A-19 | A-19 | `standard.co.uk` / SUPPORTED | `https://www.standard.co.uk/sport/football/brentford-fc-thiago-red-card-verdict-appeal-b1304371.html` |
| A-20 | A-20 | `dailymail.com` / SUPPORTED | `https://www.dailymail.com/sport/football/article-16279641/Michael-Carrick-sack-Man-United-Mauricio-Pochettino.html` |

**b（5 条）**

| 槽位 | 候选 | 发布者判定 | URL |
|---|---|---|---|
| B-01 | B-01 | `premierleague.com` / SUPPORTED | `https://www.premierleague.com/en/news/4674118/premier-league-sets-football-principles-for-202627-season` |
| B-02 | B-02 | `thefa.com` / SUPPORTED | `http://www.thefa.com/news/2026/nov/05/the-fa-and-wsl-football-announce-landmark-acl-research-project-20260511` |
| B-03 | B-03 | `arsenal.com` / SUPPORTED | `https://www.arsenal.com/news/the-numbers-behind-our-joint-best-start-in-140-years-adCnY5m121Av` |
| B-04 | B-04 | `unknown:gov.uk` / **UNKNOWN** | `https://www.gov.uk/government/news/five-non-executive-directors-appointed-to-the-independent-football-regulator` |
| B-05 | B-05 | `judiciary.uk` / SUPPORTED | `https://www.judiciary.uk/judgments/national-crime-agency-v-the-football-association-premier-league-limited/` |

**js（1 条）**

| 槽位 | 候选 | 发布者判定 | URL |
|---|---|---|---|
| A-JS-01 | A-JS-01 | `premierleague.com` / SUPPORTED | `https://www.premierleague.com/en/match/2645292/manchester-united-vs-aston-villa/overview` |

**c（0 条）** —— 本轮不纳入，不发送请求。`EXCLUDED` 显式记录；argparse 亦不接受 `c` 作为批次名。

### 5.1 清单层面的三点必须说明

1. **B-02 保留 `http://` 原始入口**，未改写为 HTTPS。重定向由采集器自然跟随并记录，符合第一轮既定规则。
2. **B-04 的 `unknown:gov.uk` / UNKNOWN / `reliable=False` 是 fail-closed 的正确结果**，不是缺陷：`.gov.uk` 属裸二级后缀，注册表按规则拒绝归类。E-2 的通过与否以 `ExtractionGate.passed` 为准，不以 `publisher_id` 为准，故 B-04 不影响 E-2 计数口径；但若 B-04 通过，其 `publisher_id` 仍为 UNKNOWN，需在最终报告中如实标注。
3. **`SUPPORTED` ≠ 已登记**：`standard.co.uk`、`nytimes.com`、`dailymail.com`、`theguardian.com`、`espn.com`、`independent.co.uk`、`arsenal.com`、`judiciary.uk`、`thetimes.com` 均**不在** 7 条注册表内，但因属合法可注册域名而判 SUPPORTED 且 `qualifies_as_reliable=True`。A-17 的 `nytimes.com` 即属此类。

---

## 6. 预估请求数

| 批次 | 样本数 | 基础请求 | 最坏（每条 1 次重试） |
|---|---|---|---|
| a1 | 10 | 10 | 20 |
| a2 | 10 | 10 | 20 |
| b | 5 | 5 | 10 |
| js | 1 | 1 | 2 |
| c | 0 | 0 | 0 |
| **合计** | **26** | **26** | **52** |

- 全部串行，无并发；单批 ≤ 16（`MAX_REQUESTS_PER_TOPIC`），脚本在调用前自检，超限直接拒绝。
- 重试仅限瞬时错误（`timeout_connect` / `timeout_read` / `timeout` / `request_error` / `connection_refused` / `http_5xx`），且仅 1 次，间隔 2 秒。**401 / 403 / 202 / 短正文 / 抽取失败一律不重试**。
- 因此 52 是理论上界；按第一轮经验（仅 B-02 触发 1 次重试），实际预计 **26～28 次**。

---

## 7. 工作区变化

| 项 | 说明 |
|---|---|
| 仓库内新增 | 仅本报告 `tools/topic_verifier/output/B1-6_SECOND_ROUND_DRIVER_REPORT.md` |
| 仓库内修改 | **无**。未触碰任何源码、测试、配置、冻结文件 |
| 仓库外新增 | `D:\tmp\b1_6_round2_probe.py` |
| 结果文件 | **无**。`D:\tmp\b1_6_round2_*.json` 不存在（集成测试全部写入临时目录并已删除） |
| `git status` | 与上一轮完全一致（均为既有未提交文件）；`HEAD` 仍为 `f8c0ce4461f63190a79de21933c4f9ea72823de1` |

**关键文件哈希（本轮实测）**：

| 文件 | SHA256 |
|---|---|
| `acquisition.py` | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a`（未变） |
| `publisher_registry.py` | `7038e2ce83b16a1905b4032d9c01fe4f54071e9afb739d37048e5125a203e7e9`（未变） |
| `output_store.py` | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908`（未变） |
| `manual_paste.py` | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe`（未变） |
| `B1-6_SECOND_ROUND_REPLACEMENT_CANDIDATES.md` | `5b5a5ea1ccf2fd73463900f8cffef08f40342643db1764d17903cf42d8d43ca4`（未变） |
| `B1-6_PARTIAL_NETWORK_TEST_REPORT.md` | `9b99049f4debcd76b7376b716bdfd4dda8b6676d1238d6b366af8600d3c41cef`（未变） |
| `B1-6_URL_FREEZE_CANDIDATES.md` | `66c0929017b2ba73071eb31a7286f02a27c4fe955f6435f857e29295739718fe`（未变） |
| `B1-6_URL_FREEZE_AUDIT.md` | `df60103f8c5a36615a20643a22eeb6cdcd333ae31930974b675ee401061ab188`（未变） |
| 第一轮 5 个原始 JSON | 全部与预检报告记录一致（未变） |

### 7.1 需报告的既有文件缺陷（非本轮引入）

`B1-6_SECOND_ROUND_PRECHECK_REPORT.md` §9 的哈希快照中有 **2 条记录值有误**：

| 文件 | 预检报告记录 | 实际值 |
|---|---|---|
| `B1-6_URL_FREEZE_CANDIDATES.md` | `34967866…` | `66c09290…` |
| `B1-6_URL_FREEZE_AUDIT.md` | `ea8333a4…` | `df60103f…` |

判定依据：两文件 mtime 为 08:14 / 08:16，**早于**预检报告的 08:51，且本轮未触碰这两个文件（哈希与上一轮交接值一致）。故属**预检报告抄录时点或取值有误**，非文件被改动。本轮按"不擅自修改已交付报告"的原则**未改动该文件**，仅在此登记，供后续统一更正。

---

## 8. 是否已经具备正式执行条件

### 结论：**具备执行条件（READY_FOR_EXECUTION），但尚未获得网络授权。**

| 判定项 | 状态 | 说明 |
|---|---|---|
| 语法可编译 | ✅ | `py_compile` 通过 |
| 字段完整性 | ✅ | 28 字段齐备，无冗余 |
| 计数逻辑正确 | ✅ | 16/20→PASS、15/20→FAIL、`ok`→E-6 FAIL 均有断言 |
| dry-run 零网络 | ✅ | 猴子补丁强证明 |
| 授权闸门有效 | ✅ | 缺 env / 缺批次 / 批次为 c 均 rc=2 且不触网 |
| 落盘链路可用 | ✅ | 合成集成测试 rc=0，28 字段，双层状态正确 |
| 单批不超上限 | ✅ | 10 / 10 / 5 / 1，均 ≤ 16 |
| C 组不纳入 | ✅ | 结构性拒绝 |
| 业务代码零改动 | ✅ | 无需修改，全部复用现有函数 |

**执行命令（获得授权后）**：

```bash
cd /d/tmp
TV_INCLUDE_NETWORK=1 python b1_6_round2_probe.py --execute a1 --out-dir "D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_round2_raw"
TV_INCLUDE_NETWORK=1 python b1_6_round2_probe.py --execute a2 --out-dir "D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_round2_raw"
TV_INCLUDE_NETWORK=1 python b1_6_round2_probe.py --execute b  --out-dir "D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_round2_raw"
TV_INCLUDE_NETWORK=1 python b1_6_round2_probe.py --execute js --out-dir "D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_round2_raw"
python b1_6_round2_probe.py --summarize --out-dir "D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_round2_raw"
```

**必须提前告知负责人的预期**（与第一轮结果和已裁决事项一致）：

1. **E-1 目标 ≥16/20，达成存在实质风险**。A-18（The Times，第一轮 200 + 50 字符）按裁决保留并计入分母，属已确认的失败样本；A-17（The Athletic，订阅制）为 `CANDIDATE_PENDING_RUNTIME_VERIFICATION`，若失败则分母内再少 1 条。即 20 条中已有 1～2 条大概率不通过，剩余 18 条中最多容错 2 条。
2. **E-5 不可能 PASS**。仅 1 条登录墙候选（P-1），P-2 为 GAP，且禁止以 403 反爬样本顶替。本轮 E-5 固定 `BLOCKED`。
3. **E-7R / E-8R 不可能 PASS**。C 组本轮不测；门槛仍为 5 份 PDF，当前仅 3 份候选。固定 `BLOCKED`。
4. **E-6 / E-6R 依赖 A-JS-01 单样本**。第一轮已按更正判 PASS（`record_fetch_status=extract_partial`），但"正文依赖客户端 JS"仍为 `NOT VERIFIED`。本轮为复测，若结果翻转需如实记录，不得回溯修改第一轮报告。
5. 因此**即使本轮全部顺利，本轮也不可能让 B1-6 整体 PASS**，只能产出 E-1 / E-2 / E-6 / E-6R 的实测结论，其余三项维持 `BLOCKED`。

---

## 9. 本轮停止点

- 未发送任何 HTTP 请求。
- 未运行 `fetch_many` / `fetch` / `extract_article` / `evaluate_extraction`（除合成对象）。
- 未运行测试套件。
- 未修改任何业务代码、测试、配置或既有报告。

**等待网络测试授权。**
