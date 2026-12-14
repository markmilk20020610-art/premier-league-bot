# B1-6 第三轮 PDF 组网络实测报告

- 分支：`feat/topic-verifier-v22-t2-acquisition`
- 基线 HEAD：`f8c0ce4461f63190a79de21933c4f9ea72823de1`
- 执行时间：2026-11-11 09:41:15 ~ 09:41:29（GMT+8）／UTC `01:41:15Z ~ 01:41:29Z`
- 驱动脚本：`D:\tmp\b1_6_round3_pdf_probe.py`（415 行，SHA256 `9895920bc6677d838b92116c7d68f060c03d1955b88c149c18b1869a7c398cb8`）
- 授权依据：负责人本轮明确批准；`TV_INCLUDE_NETWORK=1` 与 `--execute` 双重开关同时满足

---

## 1. 执行概况

| 项 | 值 |
|---|---|
| 样本数 | **5**（C-01 / C-03 / C-04 / C-06 / C-07） |
| 总请求数 | **5** |
| 重试次数 | **0** |
| 失败数 | **0** |
| 截断数 | **0** |
| 总耗时 | **14,076 ms**（14.08 s） |
| 退出码 | `0`（无中止） |
| C-02 / C-05 | **未测**（GAP，按裁决保留） |

**逐份耗时**：C-01 3,744 ms｜C-03 5,056 ms｜C-04 1,688 ms｜C-06 2,198 ms｜C-07 1,390 ms。

未触发任何重试——五份均为首次请求即成功，说明无瞬时网络错误。

---

## 2. 执行前检查结果（五项，全部通过）

| # | 检查项 | 预期 | 实际 | 结论 |
|---|---|---|---|---|
| 1 | 分支 | `feat/topic-verifier-v22-t2-acquisition` | 同 | ✅ |
| 1 | HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` | 同 | ✅ |
| 2 | 驱动脚本 SHA256 | `9895920bc6677d838b92116c7d68f060c03d1955b88c149c18b1869a7c398cb8` | **完全相同** | ✅ |
| 3 | 五个 URL 与冻结记录 | 逐字符一致 | **5/5 一致** | ✅ |
| 4 | 输出目录 | 不存在历史结果 | `B1-6_round3_raw` 执行前不存在 | ✅ |
| 5 | dry-run | 通过且零网络 | `EXIT=0`，未调用 `fetch_many` | ✅ |
| 5 | self-test | 通过 | `SELF-TEST 通过`（8 项断言） | ✅ |

URL 一致性为**程序化比对**（从原始文件正则提取后逐字符比较），非目测：

| 编号 | 出处 | 结果 |
|---|---|---|
| C-01 | `B1-6_URL_FREEZE_CANDIDATES.md:132` | 一致 |
| C-03 | `B1-6_URL_FREEZE_CANDIDATES.md:134` | 一致 |
| C-04 | `B1-6_URL_FREEZE_CANDIDATES.md:135` | 一致 |
| C-06 | `B1-6_POST_ROUND2_BLOCKER_RESEARCH.md`（B.1 表） | 一致 |
| C-07 | `B1-6_POST_ROUND2_BLOCKER_RESEARCH.md`（B.1 表） | 一致 |

---

## 3. 五份 PDF 逐项实测结果

### 3.1 汇总表（13 项指标）

| 指标 | C-01 | C-03 | C-04 | C-06 | C-07 |
|---|---|---|---|---|---|
| HTTP 状态码 | **200** | **200** | **200** | **200** | **200** |
| Content-Type | `application/pdf` | `application/pdf` | `application/pdf` | `application/pdf` | `application/pdf` |
| Content-Length | 1,866,772 | 1,747,464 | 229,581 | 277,686 | 83,851 |
| 实际接收字节 | 1,866,772 | 1,747,464 | 229,581 | 277,686 | 83,851 |
| 长度自洽 | ✅ | ✅ | ✅ | ✅ | ✅ |
| PDF magic bytes | ✅ `%PDF-1.7` | ✅ `%PDF-1.1` | ✅ `%PDF-1.7` | ✅ `%PDF-1.7` | ✅ `%PDF-1.6` |
| 是否截断 | **否** | **否** | **否** | **否** | **否** |
| `_detect_format()` | `pdf` | `pdf` | `pdf` | `pdf` | `pdf` |
| `fetch_outcome_status` | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` |
| `record_fetch_status` | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` |
| `is_parser_unavailable` | `True` | `True` | `True` | `True` | `True` |
| 重定向数 | 1（无跳转） | **2（含 S3 跳转）** | 1（无跳转） | 1（无跳转） | 1（无跳转） |
| 耗时 | 3,744 ms | 5,056 ms | 1,688 ms | 2,198 ms | 1,390 ms |
| 重试 | 0 | 0 | 0 | 0 | 0 |
| **判定** | **PASS** | **PASS** | **PASS** | **PASS** | **PASS** |

### 3.2 逐份详情

#### C-01 —— Premier League Youth Development Rules 2026/27

```
请求 URL : https://resources.premierleague.pulselive.com/premierleague/document/2026/08/04/ed027f9c-8d75-4693-adc2-89342cbb09c5/Handbook_2026-27_PL-Youth-Rules_Digital.pdf
最终 URL : 同请求 URL（无重定向）
HTTP     : 200
CT       : application/pdf   (mime=application/pdf, charset='')
长度     : content_length=1,866,772  body_bytes=1,866,772  truncated=False
magic    : True   前 8 字节 = 255044462d312e37  →  "%PDF-1.7"
格式     : pdf
状态     : fetch_outcome=PARSER_UNAVAILABLE  record=PARSER_UNAVAILABLE
错误     : error_kind='pdf_detected'  detail='检测到 PDF；本机无解析器，须人工粘贴'
SHA256   : 173ad1d4ce98c8554a0387299e19d94dedcac8268ffba95811275a2867f404da
耗时     : 3,744 ms   重试：0
判定     : PASS
```

**体积余量**：1,866,772 / 2,097,152 = 89.0%，余 **230,380 B（11.0%）**。本轮未截断，但仍是五份中唯一逼近上限者。

#### C-03 —— Liverpool FC 集团账目（Companies House）

```
请求 URL : https://find-and-update.company-information.service.gov.uk/company/00035668/filing-history/MzUwNzg0MzI1NmFkaXF6a2N4/document?format=pdf&download=0
最终 URL : https://s3.eu-west-2.amazonaws.com/document-api-images-live.ch.gov.uk/docs/JKZPvs_…/application-pdf
           ?X-Amz-Algorithm=AWS4-HMAC-SHA256&…&X-Amz-Expires=60&…&X-Amz-Signature=e010a0f9…
           （完整签名 URL 见原始 JSON；本报告已脱敏，理由见 §7.2）
重定向   : 2 条（原始端点 → S3 预签名 URL），allow_redirects=True 正常跟随
HTTP     : 200
CT       : application/pdf
长度     : content_length=1,747,464  body_bytes=1,747,464  truncated=False
magic    : True   前 8 字节 = 255044462d312e31  →  "%PDF-1.1"
格式     : pdf
状态     : fetch_outcome=PARSER_UNAVAILABLE  record=PARSER_UNAVAILABLE
SHA256   : 0512da803aef88fc431d42259d4b58850d82bb858b802e977d4a8dc019c5ef82
耗时     : 5,056 ms   重试：0
判定     : PASS
```

**关键点**：该 URL **不以 `.pdf` 结尾**（`?format=pdf&download=0` 端点）。判定其为 PDF 完全依赖响应头 `Content-Type` 与响应体 magic bytes——这正是必须分列记录 `mime` 与 `pdf_magic` 的原因。重定向到 S3 后仍正确识别，说明跨域重定向不影响格式判定。

#### C-04 —— DKH Retail Ltd & Ors v City Football Group Ltd（判决书）

```
请求 URL : https://www.judiciary.uk/wp-content/uploads/2025/01/DKH-Retail-and-others-v-City-Football-Group-Ltd-21.11.24.pdf
最终 URL : 同请求 URL（无重定向）
HTTP     : 200
CT       : application/pdf
长度     : content_length=229,581  body_bytes=229,581  truncated=False
magic    : True   前 8 字节 = 255044462d312e37  →  "%PDF-1.7"
格式     : pdf
状态     : fetch_outcome=PARSER_UNAVAILABLE  record=PARSER_UNAVAILABLE
SHA256   : f758d6c44070e59f86793f683e51eee8a0c1298bd48ec25848047b3fd0ea2377
耗时     : 1,688 ms   重试：0
判定     : PASS
```

**风险解除**：C-04 与 B-05 同域（`judiciary.uk`），B-05 两轮均返回 **202**。本轮 C-04 **实测 200**，说明 202 是该域对 `/judgments/` 路径的边缘挑战行为，**不影响 `/wp-content/uploads/` 下的静态 PDF**。此前准备报告列出的「同域 202 风险」经实测**未发生**。

#### C-06 —— Code of Conduct for Gambling Related Agreements in Football

```
请求 URL : https://resources.premierleague.pulselive.com/premierleague/document/2026/02/19/7e5b96f2-050b-4a22-8dc5-bf0811692cad/Code-of-Conduct-for-Gambling-Related-Agreements-in-Football.pdf
最终 URL : 同请求 URL（无重定向）
HTTP     : 200
CT       : application/pdf
长度     : content_length=277,686  body_bytes=277,686  truncated=False
magic    : True   前 8 字节 = 255044462d312e37  →  "%PDF-1.7"
格式     : pdf
状态     : fetch_outcome=PARSER_UNAVAILABLE  record=PARSER_UNAVAILABLE
SHA256   : 04ac15ea69c217dc7bf27781601f278bdf6aef3cd123f34602b713f0621f656e
耗时     : 2,198 ms   重试：0
判定     : PASS
```

**体积核对**：发布方标注 279KB，实测 277,686 B（十进制 277.7 KB / 271 KiB）——**一致**。

#### C-07 —— Premier League Commitment Regarding Discriminatory and Abusive Conduct

```
请求 URL : https://resources.premierleague.com/premierleague/document/2021/08/27/ff0e0706-b63c-4c27-aafe-94faeaa1d759/PL-Commitment-re.-abusive-and-discriminatory-conduct-August-2021-.pdf
最终 URL : 同请求 URL（无重定向）
HTTP     : 200
CT       : application/pdf
长度     : content_length=83,851  body_bytes=83,851  truncated=False
magic    : True   前 8 字节 = 255044462d312e36  →  "%PDF-1.6"
格式     : pdf
状态     : fetch_outcome=PARSER_UNAVAILABLE  record=PARSER_UNAVAILABLE
SHA256   : 709310ed66b56ecb912b12500c0a02ea94ebfaf1adc575153fed378627c091cc
耗时     : 1,390 ms   重试：0
判定     : PASS
```

**体积偏差**：发布方标注 **0.8MB**，实测 **83,851 B ≈ 0.084 MB**，相差约 **9.5 倍**。详见 §7.1。

---

## 4. 通过标准逐条核对（七条，不得降低）

| # | 通过标准 | C-01 | C-03 | C-04 | C-06 | C-07 |
|---|---|---|---|---|---|---|
| 1 | HTTP 200 | ✅ | ✅ | ✅ | ✅ | ✅ |
| 2 | 响应体完整、未截断 | ✅ | ✅ | ✅ | ✅ | ✅ |
| 3 | PDF magic bytes 正确 | ✅ | ✅ | ✅ | ✅ | ✅ |
| 4 | 格式识别为 `pdf` | ✅ | ✅ | ✅ | ✅ | ✅ |
| 5 | 最终状态 `PARSER_UNAVAILABLE` | ✅ | ✅ | ✅ | ✅ | ✅ |
| 6 | 不允许 HTML 冒充 PDF | ✅ 5/5 均为 `application/pdf` + `%PDF-` | | | | |
| 7 | HTTP 成功 ≠ PDF 链路通过 | ✅ 两标志分离，见下 | | | | |

### 4.1 关于第 6 条（HTML 冒充 PDF）

五份的 `content_type` **全部**为 `application/pdf`，且响应体前 5 字节**全部**为 `%PDF-`。两项独立证据同时成立，不存在「HTML 页面伪装成 PDF」的情况。

反证：若某份返回 HTML，`pdf_magic` 会为 `False`，驱动判 `FAIL_NOT_PDF_MAGIC`——该分支已在 `--self-test` 中用合成样本验证有效（`HTTP 200 + HTML → FAIL_NOT_PDF_MAGIC`）。

### 4.2 关于第 7 条（HTTP 成功 ≠ PDF 链路通过）

驱动设两个**互不推导**的布尔：

- `http_ok = (http_status == 200)`
- `pdf_path_ok = (verdict == "PASS")`

`pdf_path_ok` 需同时满足：未截断 ∧ HTTP 200 ∧ 有正文 ∧ magic 正确 ∧ 格式为 pdf ∧ 两层状态均为 `PARSER_UNAVAILABLE`。

**本轮五份 `http_ok=True` 且 `pdf_path_ok=True`，但这是两个独立判定的结果，不是由前者推导后者。** 截断闸门的存在即是证明：`--self-test` 中构造过「`http_ok=True`、`status=PARSER_UNAVAILABLE`、`format=pdf`、`magic=True`，但 `truncated=True`」的样本，判定为 `FAIL_TRUNCATED`——说明 HTTP 与格式都对，仍可能不通过。

---

## 5. E-7R / E-8R 最终判定

### 5.1 判定依据的原始定义（来自项目内文件，非自行拟定）

| 编号 | 原始定义 | 出处 |
|---|---|---|
| **E-7** | 「5 类官方 PDF **全部 `PARSER_UNAVAILABLE`，无正文**」 | `docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` §7.7；`tests/topic_verifier/test_extraction_gate.py:13` |
| **E-8** | 「PDF 失败记录**含 `url` / `content_type` / `content_length` / `sha256` / `detected_format`**」 | 同上 §7.7；`test_extraction_gate.py:14` |

> 说明：`R` 后缀表示「真实网络版」（与 E-6R 同一命名约定）；E-7/E-8 的**判据内容不变**，只是从合成字节改为真实网络响应。

### 5.2 E-7R 判定

| 子条件 | 要求 | 实测 | 结论 |
|---|---|---|---|
| ① 全部 `PARSER_UNAVAILABLE` | 5/5 | **5/5**（`fetch_outcome` 与 `record` 两层均为 `PARSER_UNAVAILABLE`） | ✅ |
| ② 无正文 | 不产生正文 | `extract_article(pdf)` 返回 `text=""`、`paragraphs=()`、`reason="pdf"`；`to_record(raw_text="")` → `record.raw_text=""` | ✅ |

**② 的证据来源（必须说明分层）**：
- **样本级 MEASURED**：五份的 `fetch_outcome_status` 与 `record_fetch_status` 均为 `PARSER_UNAVAILABLE`（本轮实测）；
- **规则级 VERIFIED**：`extract_article()` 对 PDF 一律返回空正文——本轮离线运行现有单元测试 `TestPdfGate` 的 4 个用例**全部 OK**，其中 `test_e7_pdf_is_parser_unavailable_and_has_no_body_text` 直接断言 `result.text == ""` 且 `record.raw_text == ""`；
- **第一轮 MEASURED**：C-01 / C-03 / C-04 的 `extraction` 字段记录为 `{"skipped": "pdf_no_parser", "reason": "pdf"}`（`B1-6_partial_test_raw/b1_6_c.json`），即抽取被跳过、未产生正文。

> 严格表述：本轮驱动未在真实响应上重新调用 `extract_article`（PDF 分支直接跳过抽取），因此「无正文」是**规则级已验证 + 样本级状态一致**，而非对五份真实响应体逐份跑抽取器。这一点如实标注，不夸大为「样本级实测」。

**E-7R 结论：✅ PASS（5/5）**

### 5.3 E-8R 判定

逐份核对五项元数据（断言对象为 `FetchOutcome`，与 `test_e8_pdf_record_keeps_required_metadata` 一致）：

| 编号 | `url` | `content_type` | `content_length` | `sha256` | `detected_format` |
|---|---|---|---|---|---|
| C-01 | ✅ 有 | ✅ `application/pdf` | ✅ 1,866,772 | ✅ `173ad1d4…`（64 位） | ✅ `pdf` |
| C-03 | ✅ 有 | ✅ `application/pdf` | ✅ 1,747,464 | ✅ `0512da80…`（64 位） | ✅ `pdf` |
| C-04 | ✅ 有 | ✅ `application/pdf` | ✅ 229,581 | ✅ `f758d6c4…`（64 位） | ✅ `pdf` |
| C-06 | ✅ 有 | ✅ `application/pdf` | ✅ 277,686 | ✅ `04ac15ea…`（64 位） | ✅ `pdf` |
| C-07 | ✅ 有 | ✅ `application/pdf` | ✅ 83,851 | ✅ `709310ed…`（64 位） | ✅ `pdf` |

**附加一致性**：五份的 `content_length` 与 `body_bytes` **完全相等**（1,866,772 / 1,747,464 / 229,581 / 277,686 / 83,851），证明响应体未被截断，长度记录可信。

**E-8R 结论：✅ PASS（5/5 五项元数据齐备）**

### 5.4 门槛未被降低

| 项 | 要求 | 实际 | 是否降低 |
|---|---|---|---|
| 样本数 | 5 | 5 | 否 |
| 通过数 | 5 | 5 | 否 |
| 通过定义 | 六条件合取 | 六条件全部满足 | 否 |
| 是否用其他样本替换失败项 | 不允许 | 无失败项，无需替换 | — |

驱动内 `acceptance()` 硬编码 `required = 5`、`threshold = 5`，`verdict` 仅在 `len==5 and passed==5` 时为 `PASS`——**不存在放宽路径**。

---

## 6. 与第一轮的对照

| 编号 | 第一轮字节 | 第三轮字节 | 第一轮 SHA256 | 第三轮 SHA256 | 是否一致 |
|---|---|---|---|---|---|
| C-01 | 1,866,772 | 1,866,772 | `173ad1d4…` | `173ad1d4…` | **完全一致** |
| C-03 | 1,747,464 | 1,747,464 | `0512da80…` | `0512da80…` | **完全一致** |
| C-04 | 229,581 | 229,581 | `f758d6c4…` | `f758d6c4…` | **完全一致** |
| C-06 | —（未测） | 277,686 | — | `04ac15ea…` | 首次 |
| C-07 | —（未测） | 83,851 | — | `709310ed…` | 首次 |

**三点结论**：

1. 原有三份的**字节数与 SHA256 与第一轮完全一致**，说明文件在两次测试之间未发生变化，测试结果**可复现**；
2. 这同时证明采集器的行为是**确定性**的（同一输入 → 同一字节数 → 同一哈希）；
3. 第一轮 3/3 已通过，本轮补入 C-06 / C-07 后达到 **5/5**，E-7R/E-8R 从「不足 5 份」转为 **PASS**。

---

## 7. 两处必须如实记录的数据质量观察

### 7.1 C-07 的发布方标注体积与实测相差约 9.5 倍

| 项 | 值 |
|---|---|
| 发布方页面标注 | **0.8 MB** |
| 本轮实测 | **83,851 B** ≈ 0.084 MB（81.9 KiB） |
| 比值 | 约 **9.5 倍** |

**不影响判定**（该样本各项均 PASS），但**印证了「标注体积不得当作实测值」的纪律**——准备报告 §B.4 已明写此规则，本轮实测正好证明该规则必要。

可能原因（**未验证，不作断言**）：发布方页面把该文档与同类文件合并统计；或标注值取自另一版本文件；或页面单位标示有误。**不推测具体原因。**

对照：C-06 标注 279KB、实测 277,686 B（277.7 KB）——**一致**；C-01 标注 1.9MB、实测 1,866,772 B（1.87 MB）——**一致**。故 9.5 倍偏差是 C-07 个例，非系统性错误。

### 7.2 C-03 的重定向链含 AWS 临时安全令牌

C-03 经 2 跳重定向到 S3 预签名 URL，该 URL 的查询串含：

- `X-Amz-Credential`（临时访问密钥 ID）
- `X-Amz-Security-Token`（**临时会话令牌，字符串较长**）
- `X-Amz-Signature`（签名）
- `X-Amz-Expires=60`（**有效期 60 秒，已过期**）

**处置**：

| 项 | 处理 |
|---|---|
| 本报告正文 | **已脱敏**，仅保留主机、路径与签名前缀 `e010a0f9…`，用于追溯 |
| 原始 JSON | **保留完整记录**，未修改（修改会破坏证据完整性并使 SHA256 失效） |
| 风险评估 | 令牌 60 秒有效期，且为单次文档读取的临时凭证，**现已失效**；但仍建议**不要外传该 JSON 的 `redirects` 字段**，或对外分享前先脱敏 |

这是 `allow_redirects=True` 的正常副产物，不是缺陷。记录在案，供后续处理敏感 URL 时参考。

---

## 8. 输出文件与 SHA256

| 文件 | 行数 | 大小 | SHA256 |
|---|---|---|---|
| `output/B1-6_round3_raw/b1_6_round3_c.json` | 201 | 12,335 B | `42bc33228e4c08e557a2069f15bec2b2865432732824d96c8b052bfe9cf8e2f8` |
| `output/B1-6_ROUND3_PDF_NETWORK_TEST_REPORT.md`（本报告） | 见下方核验 | — | 见下方核验 |

**本报告不内嵌自身 SHA256**（写入即改变文件，逻辑上不可能自洽）。本报告指纹以**落盘后外部实测**为准，记录于交付说明与工作日志：

```bash
sha256sum tools/topic_verifier/output/B1-6_ROUND3_PDF_NETWORK_TEST_REPORT.md
```

### 8.1 正文留存合规性核验

| 项 | 结果 |
|---|---|
| JSON 是否含 `body` 字段 | **否** |
| JSON 是否含 `debug_snippet` | **否** |
| 字段数 | 31 |
| 最长字符串 | 1,621 字符（C-03 的预签名 URL，见 §7.2） |

→ **未保存任何原始响应体**，符合「只保存必要测试元数据」的要求。

---

## 9. Git 状态与边界自查

### 9.1 Git 状态

| 项 | 值 |
|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1`（**未变**） |
| `git status` 条目数 | **21**（与执行前完全一致） |
| 新增 commit | **无** |

### 9.2 是否存在源码修改

**无。** 执行后复核哈希，与执行前完全一致：

| 文件 | SHA256 | 状态 |
|---|---|---|
| `acquisition.py` | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a` | 未变 |
| `publisher_registry.py` | `7038e2ce83b16a1905b4032d9c01fe4f54071e9afb739d37048e5125a203e7e9` | 未变 |
| `B1-6_URL_FREEZE_CANDIDATES.md` | `66c0929017b2ba73071eb31a7286f02a27c4fe955f6435f857e29295739718fe` | 未变 |
| `B1-6_partial_test_raw/b1_6_c.json`（第一轮） | `16b1b4393b2cebae774ab7f938623c4b434cd770740faff14b5dd1308e5f2400` | 未变 |

### 9.3 逐条边界自查

| # | 约束 | 结果 |
|---|---|---|
| 1 | 不修改项目源码 | ✅ 哈希复核未变 |
| 2 | 不修改采集器参数与 2 MiB 上限 | ✅ `MAX_RESPONSE_BYTES=2097152` 未变 |
| 3 | 不修改冻结 URL | ✅ 哈希未变；5 份 URL 逐字符一致 |
| 4 | 不提交 Git commit | ✅ HEAD 未变 |
| 5 | 不运行 T3 | ✅ 未开始 |
| 6 | 不访问 `D:\premier-league-bot` | ✅ **全程零访问** |
| 7 | 不执行 E-5 测试 | ✅ 未发起任何登录墙请求 |
| 8 | 不将原始响应体写入报告 | ✅ JSON 无 `body`，报告仅含元数据 |
| 9 | 不测试其他 URL、不扩大样本 | ✅ 仅 5 个冻结 URL，共 5 次请求 |
| 10 | 每 URL 首次一次，仅瞬时错误重试 | ✅ 5 次请求，**0 次重试** |
| 11 | 不使用 `run_tv.py --include-network` | ✅ 全程使用第三轮驱动 + 环境变量 |

---

## 10. 最终结论

| 项 | 结论 |
|---|---|
| **E-7R** | ✅ **PASS**（5/5 全部 `PARSER_UNAVAILABLE`，无正文） |
| **E-8R** | ✅ **PASS**（5/5 五项元数据齐备，长度自洽） |
| 失败样本 | **0** |
| 截断样本 | **0** |
| 重试次数 | **0** |
| 总请求数 | **5** |
| 门槛是否降低 | **否**（5 份 / 5 通过，硬编码，无放宽路径） |

**B1-6 验收项当前状态汇总**（供整体判断参考，本轮仅完成 C 组）：

| 项 | 状态 | 来源 |
|---|---|---|
| E-1 | ✅ PASS（18/20） | 第二轮实测 |
| E-2 | ✅ PASS（4/5） | 第二轮实测 |
| E-5 | ⛔ BLOCKED | 负责人裁决维持原判据 |
| E-6 | ✅ PASS | 第二轮实测 |
| E-6R | ✅ PASS | 第二轮实测 |
| **E-7R** | ✅ **PASS** | **本轮实测** |
| **E-8R** | ✅ **PASS** | **本轮实测** |

**B1-6 整体：除 E-5 外全部 PASS。E-5 因「可靠证据 + `fetch_blocked`」双条件在当前候选池内无法满足，维持 BLOCKED。**

---

## 11. 停止点

第三轮 PDF 网络实测完成。**未修改任何源码，未提交 commit，未访问生产目录，未执行 E-5，未进入 T3。**

**本轮已停止，等待最终验收。**
