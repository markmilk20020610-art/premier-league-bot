# B1-6 第三轮 PDF 组测试准备报告

- 分支：`feat/topic-verifier-v22-t2-acquisition`
- 基线 HEAD：`f8c0ce4461f63190a79de21933c4f9ea72823de1`
- 生成时间：2026-11-11
- 本轮性质：**无网络测试准备**。未执行任何 HTTP GET，未修改任何仓库文件，未提交 commit，未进入 T3。

---

## 0. 准备结论

| 检查项 | 结论 |
|---|---|
| 五份 URL 是否齐备 | ✅ 齐备，全部逐字提取自原始文件 |
| URL 与冻结记录一致性 | ✅ **5/5 完全一致** |
| 现有第二轮驱动能否测 C 组 | ❌ **不能**（结构性排除），已新建第三轮专用驱动 |
| 响应体上限是否仍为 2 MiB | ✅ `2097152` = 2.0 MiB |
| 9 项记录字段是否可分别采集 | ✅ 31 字段，全部可采集 |
| HTTP 成功是否与 PDF 识别成功分离 | ✅ `http_ok` 与 `pdf_path_ok` 两个独立标志 |
| 截断是否会被误判为通过 | ⚠️ **原生代码会误判**，驱动已加独立否决闸门 |
| 验收是否要求五份全部 `PARSER_UNAVAILABLE` | ✅ 门槛 5/5，不得下调 |

**状态：`READY_FOR_EXECUTION`，等待新的 HTTP GET 授权。**

---

## 1. 五份样本的完整 URL

| 编号 | 发布方 | 文件标题 | 标注体积 | 完整 URL |
|---|---|---|---|---|
| **C-01** | Premier League | Premier League Youth Development Rules 2026/27 | 1.9MB | `https://resources.premierleague.pulselive.com/premierleague/document/2026/08/04/ed027f9c-8d75-4693-adc2-89342cbb09c5/Handbook_2026-27_PL-Youth-Rules_Digital.pdf` |
| **C-03** | Companies House | THE LIVERPOOL FOOTBALL CLUB AND ATHLETIC GROUNDS LIMITED — accounts to 31 May 2025 | `SIZE_UNVERIFIED` | `https://find-and-update.company-information.service.gov.uk/company/00035668/filing-history/MzUwNzg0MzI1NmFkaXF6a2N4/document?format=pdf&download=0` |
| **C-04** | Judiciary of England and Wales | DKH Retail Ltd & Ors v City Football Group Ltd（2024-11-21） | `SIZE_UNVERIFIED` | `https://www.judiciary.uk/wp-content/uploads/2025/01/DKH-Retail-and-others-v-City-Football-Group-Ltd-21.11.24.pdf` |
| **C-06** | Premier League | Code of Conduct for Gambling Related Agreements in Football | 279KB | `https://resources.premierleague.pulselive.com/premierleague/document/2026/02/19/7e5b96f2-050b-4a22-8dc5-bf0811692cad/Code-of-Conduct-for-Gambling-Related-Agreements-in-Football.pdf` |
| **C-07** | Premier League | Premier League Commitment Regarding Discriminatory and Abusive Conduct | 0.8MB | `https://resources.premierleague.com/premierleague/document/2021/08/27/ff0e0706-b63c-4c27-aafe-94faeaa1d759/PL-Commitment-re.-abusive-and-discriminatory-conduct-August-2021-.pdf` |

**不测**：
- **C-02**：GAP（按裁决保留，不寻找替代）
- **C-05**：GAP（按裁决保留，不寻找替代）

> 体积标注纪律：上表「标注体积」均为**发布方页面标注值**（`SIZE_PER_PUBLISHER`），**不是实测字节数**。实测值见 §4。

---

## 2. URL 与冻结清单的一致性检查

### 2.1 检查方法（程序化，非目测）

用 Python 从原始文件按行正则提取 URL，再与驱动脚本中硬编码的 URL 逐字符比对：

```python
# 从 B1-6_URL_FREEZE_CANDIDATES.md 提取 C-01 / C-03 / C-04
# 从 B1-6_POST_ROUND2_BLOCKER_RESEARCH.md 提取 C-06 / C-07
re.findall(r'https?://[^\s`|)]+', line)
```

### 2.2 逐条比对结果

| 编号 | 原始出处（文件:行） | 提取到的 URL 与驱动内 URL 是否逐字符相同 |
|---|---|---|
| C-01 | `B1-6_URL_FREEZE_CANDIDATES.md:132` | ✅ **完全一致** |
| C-03 | `B1-6_URL_FREEZE_CANDIDATES.md:134` | ✅ **完全一致** |
| C-04 | `B1-6_URL_FREEZE_CANDIDATES.md:135` | ✅ **完全一致** |
| C-06 | `B1-6_POST_ROUND2_BLOCKER_RESEARCH.md`（B.1 表） | ✅ **完全一致** |
| C-07 | `B1-6_POST_ROUND2_BLOCKER_RESEARCH.md`（B.1 表） | ✅ **完全一致** |

**5/5 一致，无改写、无规范化、无协议替换。**

### 2.3 三点必须说明的细节

1. **C-03 不是 `.pdf` 结尾**，而是 Companies House 的文档下载端点：
   `.../document?format=pdf&download=0`。判定其是否为 PDF **只能靠响应头 `Content-Type` 与响应体 magic bytes**，不能靠 URL 后缀。这正是驱动要单独记录 `mime` 与 `pdf_magic` 的原因。
2. **C-07 文件名含异常字符**：`PL-Commitment-re.-abusive-and-discriminatory-conduct-August-2021-.pdf`，`re.` 后紧跟 `.`，末尾为 `-`。**未做任何"纠正"**，原样保留——改动会导致 404。
3. **C-01 与 C-06 同主机不同路径**（`resources.premierleague.pulselive.com`），C-07 使用另一主机（`resources.premierleague.com`，无 `pulselive` 段）。三者是三个不同文件，不构成重复。

### 2.4 未替换原有三份

驱动 `_validate_samples()` 中硬编码断言：

```python
for must in ("C-01", "C-03", "C-04"):
    if must not in slots:
        raise SystemExit(f"缺少冻结样本 {must}，不得替换")
```

缺失任一即**拒绝启动**，从机制上防止替换。

---

## 3. 当前测试驱动的执行方式

### 3.1 第二轮驱动无法测 C 组（结构性排除，非配置问题）

`D:\tmp\b1_6_round2_probe.py` 存在三重硬性阻断：

| 阻断点 | 具体表现 |
|---|---|
| 批次白名单 | `BATCHES = {"a1","a2","b","js"}`，**无 `c`** |
| 显式排除 | `EXCLUDED = {"c": "本轮不纳入，不发送请求"}` |
| 参数解析 | `parser.add_argument("batch", choices=sorted(BATCHES))` → 传 `c` 直接 `invalid choice` 退出 |

因此**不能靠加参数复用**，必须新建专用驱动。

### 3.2 第三轮专用驱动

| 项 | 值 |
|---|---|
| 路径 | `D:\tmp\b1_6_round3_pdf_probe.py`（**仓库外**） |
| 行数 | 415 |
| SHA256 | `9895920bc6677d838b92116c7d68f060c03d1955b88c149c18b1869a7c398cb8` |
| 依赖 | 仅标准库 + `tools.topic_verifier.acquisition` |

### 3.3 四种运行模式

```bash
# 1) 预演（默认，不联网）
python b1_6_round3_pdf_probe.py --dry-run

# 2) 离线自检（字段 + 判定闸门 + 截断否决）
python b1_6_round3_pdf_probe.py --self-test

# 3) 正式执行（需授权；双重开关）
TV_INCLUDE_NETWORK=1 python b1_6_round3_pdf_probe.py --execute \
  --out-dir "D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_round3_raw"

# 4) 汇总已落盘结果
python b1_6_round3_pdf_probe.py --summarize \
  --out-dir "D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_round3_raw"
```

### 3.4 双重授权机制（与第二轮一致）

| 场景 | 返回码 | 是否触网 |
|---|---|---|
| 无参数 / `--dry-run` | 0 | **否** |
| `--self-test` | 0 | **否** |
| `--execute` 但无 `TV_INCLUDE_NETWORK=1` | **2** | **否** |
| `--execute` + 环境变量 | 0 | 是（本授权范围内） |

`--include-network` **不是**网络开关（该参数在 `run_tv.py` 中只打印提示，不设环境变量），驱动只认环境变量 `TV_INCLUDE_NETWORK=1`。

---

## 4. 每个样本的预期状态及异常处理

### 4.1 第一轮实测参考值（已有数据，非本轮产生）

第一轮 C 组 3 条已实测通过，可作为本轮预期基准：

| 编号 | 第一轮 HTTP | 第一轮实测字节 | 截断 | 第一轮 status | 第一轮 SHA256 |
|---|---|---|---|---|---|
| C-01 | 200 | **1,866,772** | 否 | `PARSER_UNAVAILABLE` | `173ad1d4ce98c8554a0387299e19d94dedcac8268ffba95811275a2867f404da` |
| C-03 | 200 | **1,747,464** | 否 | `PARSER_UNAVAILABLE` | `0512da803aef88fc431d42259d4b58850d82bb858b802e977d4a8dc019c5ef82` |
| C-04 | 200 | **229,581** | 否 | `PARSER_UNAVAILABLE` | `f758d6c44070e59f86793f683e51eee8a0c1298bd48ec25848047b3fd0ea2377` |

来源：`output/B1-6_partial_test_raw/b1_6_c.json`。

### 4.2 预期状态与主要风险

| 编号 | 预期 HTTP | 预期 `fetch_outcome_status` | 预期 `record_fetch_status` | 预期 verdict | 主要异常风险 | 异常时的处置 |
|---|---|---|---|---|---|---|
| **C-01** | 200 | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | PASS | ⚠️ **体积余量仅 12.3%**（1,866,772 / 2,097,152，余 230,380 B）。若发布方更新文件导致 >2MB → 截断 → `FAIL_TRUNCATED` | 记录实测字节与 SHA256；若截断则判 FAIL 并申请换更小文件，**不得放宽上限** |
| **C-03** | 200（含重定向到签名 URL） | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | PASS | ① 端点可能返回 **HTML 落地页** → `FAIL_NOT_PDF_MAGIC`；② 可能要求会话 → 403；③ 重定向链可能较长 | 按实际记录；若返回 HTML 则说明该端点不是直链，需申请替换 |
| **C-04** | 200 | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | PASS | ⚠️ **与 B-05 同域**：`judiciary.uk` 对匿名客户端曾返回 **202**（B-05 两轮均如此）。C-04 虽在第一轮实测 200，但存在返回 202/403 的可能 | 若 202/403 → `FAIL_HTTP`，记录并申请替换；**不得当作 PDF 通路失败以外的结论** |
| **C-06** | 200 | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | PASS | 首次实测：MIME、magic、体积**全部未证** | 按实际记录；若体积 >2MB 或非 PDF → FAIL 并申请替换 |
| **C-07** | 200 | `PARSER_UNAVAILABLE` | `PARSER_UNAVAILABLE` | PASS | 同上；另需注意文件名含 `re.` 与末尾 `-`，**不得改动 URL** | 同上 |

### 4.3 C-01 的体积余量必须单独强调

```
MAX_RESPONSE_BYTES = 2,097,152
C-01 第一轮实测     = 1,866,772
余量                =   230,380  (12.34%)
```

C-01 是五份中**唯一逼近上限**的样本。若本轮实测超过 2,097,152 B，`_read_body()` 会截断并把 `truncated` 置 `True`，此时：

- `_detect_format()` **仍会判为 `pdf`**（因为前 1024 字节仍是 `%PDF-`）；
- `fetch()` **仍会返回 `PARSER_UNAVAILABLE`**；
- 即：**原生代码会把截断文件当成正常 PDF 通路"通过"**。

这正是驱动必须加独立闸门的原因（见 §5）。

### 4.4 异常处理的统一原则

| 情况 | 处置 |
|---|---|
| 瞬时错误（`timeout_*` / `request_error` / `connection_refused` / `http_5xx`） | 重试 1 次，间隔 2 秒；保留首次与重试两份结果 |
| 401 / 403 / 404 / 202 | **不重试**，直接记失败 |
| 截断 | **不重试**，判 `FAIL_TRUNCATED` |
| 返回 HTML / 非 PDF | **不重试**，判 `FAIL_NOT_PDF_MAGIC` 或 `FAIL_FORMAT` |
| 任一批次异常中断 | **立即停止该批后续操作并报告，不自行改代码修复，不扩大测试范围** |

---

## 5. 关键技术风险：截断会被原生代码误判为通过

### 5.1 风险来源（源码事实）

`acquisition.py:288-293`：

```python
def _detect_format(body: bytes, mime: str) -> str:
    if body[:1024].startswith(_PDF_MAGIC) or mime == "application/pdf":
        return "pdf"
    ...
```

`_PDF_MAGIC = b"%PDF-"`（第 135 行）。

**只看前 1024 字节是否以 `%PDF-` 开头，或 MIME 是否为 `application/pdf`。截断不影响这两个条件。**

### 5.2 离线实证

| 输入 | `_detect_format()` 结果 |
|---|---|
| `b"%PDF-1.7\n" + b"x"*2097143`，mime=`application/pdf` | **`pdf`** |
| 同上，mime=`text/html` | **`pdf`** |
| `body[:5] == b"%PDF-"` | **True** |

→ 截断的 PDF 依然被判 `pdf` → `fetch()` 走 `if detected == "pdf"` 分支 → 返回 `PARSER_UNAVAILABLE`。**若不额外拦截，截断样本会"通过"验收。**

### 5.3 驱动的处置：`truncated` 作为独立否决闸门

`classify()` 的判定顺序（截断优先级最高）：

```python
if rec["truncated"]:            return "FAIL_TRUNCATED"   # ← 先否决，不看状态
if rec["http_status"] != 200:   return "FAIL_HTTP"
if rec["body_bytes"] <= 0:      return "FAIL_EMPTY_BODY"
if not rec["pdf_magic"]:        return "FAIL_NOT_PDF_MAGIC"
if rec["detected_format"] != "pdf": return "FAIL_FORMAT"
if rec["fetch_outcome_status"] != "PARSER_UNAVAILABLE": return "FAIL_STATUS"
if rec["record_fetch_status"] != "PARSER_UNAVAILABLE":  return "FAIL_RECORD"
return "PASS"
```

### 5.4 闸门有效性验证（离线，合成对象）

构造一条「状态 `PARSER_UNAVAILABLE`、`detected_format=pdf`、`pdf_magic=True`、但 `truncated=True`」的样本：

```
C-04   http=200 bytes=2097152  trunc=True  magic=True  fmt=pdf
       status=PARSER_UNAVAILABLE  rec=PARSER_UNAVAILABLE  -> FAIL_TRUNCATED
验收: FAIL 4 / 5 | truncated_samples = ['C-04']
```

→ **截断样本未被计入通过**，验收正确降为 4/5 FAIL。闸门有效。

---

## 6. 九项记录字段的可采集性核对

| # | 要求记录的字段 | 驱动字段名 | 采集方式 | 可采集 |
|---|---|---|---|---|
| 1 | HTTP 状态码 | `http_status` | `FetchOutcome.http_status` | ✅ |
| 2 | Content-Type | `content_type` / `mime` / `charset` | `FetchOutcome.content_type` / `.mime` / `.charset` | ✅（三者分列） |
| 3 | 实际响应字节数 | `body_bytes` / `content_length` | `len(outcome.body)` / `.content_length` | ✅（两者并列，可交叉校验） |
| 4 | PDF magic bytes（`%PDF-`） | `pdf_magic` / `first_bytes_hex` | `body[:5] == b"%PDF-"` / `body[:8].hex()` | ✅（布尔 + 前 8 字节十六进制） |
| 5 | 是否发生截断 | `truncated` | `FetchOutcome.truncated` | ✅ |
| 6 | `_detect_format()` 结果 | `detected_format` | `FetchOutcome.detected_format` | ✅ |
| 7 | 最终 `FetchStatus` | `fetch_outcome_status` | `outcome.status.value` | ✅ |
| 8 | 最终 `record_fetch_status` | `record_fetch_status` | `to_record(...).fetch_status` | ✅ |
| 9 | 是否为 `PARSER_UNAVAILABLE` | `is_parser_unavailable` | `outcome.status is FetchStatus.PARSER_UNAVAILABLE` | ✅（布尔，便于汇总） |

**附加字段**：`final_url`、`redirects`、`sha256`、`error_kind`、`error_detail`、`elapsed_ms`、`fetched_at`、`http_ok`、`pdf_path_ok`、`verdict`、`expected_size_label`、`source`、`publisher`、`doc_title`、`retried`。

**合计 31 个字段**，`--self-test` 断言「缺失=无、多余=无」。

---

## 7. HTTP 成功与 PDF 识别成功必须分离

驱动设两个**互不推导**的布尔标志：

| 标志 | 定义 | 用途 |
|---|---|---|
| `http_ok` | `http_status == 200` | 只说明传输层拿到响应 |
| `pdf_path_ok` | `classify(rec) == "PASS"` | 只说明 PDF 通路完整通过 |

**`http_ok=True` 不蕴含 `pdf_path_ok=True`**，反之亦然。离线验证：

```
HTTP 200 + HTML 内容 → http_ok=True, pdf_path_ok=False, verdict=FAIL_NOT_PDF_MAGIC
```

→ 已证明「HTTP 成功 ≠ PDF 识别成功」。

---

## 8. 请求次数上限与重试规则

| 项 | 值 |
|---|---|
| 样本数 | **5** |
| 基础请求数 | **5** |
| 理论最坏（每条 1 次重试） | **10** |
| 单批上限 | `MAX_REQUESTS_PER_TOPIC = 16`（5 ≤ 16，不触发 `ValueError`） |
| 串行/并发 | **串行**（`fetch_many` 内部 for 循环，无线程池） |
| 连接超时 | `DEFAULT_CONNECT_TIMEOUT = 5.0 s` |
| 读取超时 | `DEFAULT_READ_TIMEOUT = 15.0 s` |
| 响应体上限 | `MAX_RESPONSE_BYTES = 2097152` = **2.0 MiB** |
| 单次最坏耗时估算 | 5 + 15 = 20 s；5 条 ≈ 100 s；含重试 ≈ 200 s |

**重试规则（严格）**：

| 情形 | 是否重试 |
|---|---|
| `timeout_connect` / `timeout_read` / `timeout` | ✅ 1 次，间隔 2 s |
| `request_error` / `connection_refused` / `http_5xx` | ✅ 1 次，间隔 2 s |
| **401 / 403 / 404 / 202** | ❌ 不重试 |
| **截断** | ❌ 不重试 |
| **返回 HTML / 非 PDF** | ❌ 不重试 |

---

## 9. 测试前 Git 分支、HEAD、工作区状态

| 项 | 值 |
|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| `git status` 条目数 | **21**（与第二轮结束时完全一致） |
| 本轮仓库内新增文件 | **无** |
| 本轮仓库内修改文件 | **无** |
| 未提交 commit | **无** |
| 仓库外新增 | `D:\tmp\b1_6_round3_pdf_probe.py` |

`git status` 21 条全部为**本轮之前既存**项（`.gitignore` 修改 + 8 个 patch/报告 + 5 个测试 + 4 个源码 + 3 个既有 output 报告）。

---

## 10. 保护边界自查

| # | 约束 | 自查结果 | 依据 |
|---|---|---|---|
| 1 | 只访问开发目录 `D:\yuewei-intelligence-dev` | ✅ | 全部读写路径均在该目录或 `D:\tmp`（工具区） |
| 2 | 未访问/修改生产目录 `D:\premier-league-bot` | ✅ | 全程零访问 |
| 3 | 未修改业务代码 | ✅ | `acquisition.py` = `441798c1…`（未变） |
| 4 | 未修改测试代码 | ✅ | 未触碰 `tests/` |
| 5 | 未修改配置 | ✅ | 未触碰 |
| 6 | 未修改注册表 | ✅ | `publisher_registry.py` = `7038e2ce…`（未变） |
| 7 | 未修改冻结候选文件 | ✅ | `B1-6_URL_FREEZE_CANDIDATES.md` = `66c09290…`（未变） |
| 8 | 未修改第二轮原始结果 | ✅ | `B1-6_round2_raw/*.json` 未触碰 |
| 9 | 未提交 Git commit | ✅ | `HEAD` 未变 |
| 10 | 未进入 T3 | ✅ | 未开始 |
| 11 | **未执行任何 HTTP GET** | ✅ | 猴子补丁证明：`fetch/fetch_many/fetch_records/fetch_articles` 全部替换为抛异常后，`--dry-run` 返回 0 且**零调用** |
| 12 | 未生成 PDF | ✅ | 无任何 PDF 输出 |
| 13 | 未降低验收门槛 | ✅ | 门槛硬编码 `required = 5`、`threshold = 5` |
| 14 | 未替换原有三份样本 | ✅ | `_validate_samples()` 硬断言 C-01/C-03/C-04 必须存在 |

### 10.1 未执行 HTTP GET 的强证明

```
把 fetch / fetch_many / fetch_records / fetch_articles 全部替换为抛异常函数
→ python b1_6_round3_pdf_probe.py --dry-run
→ rc = 0 | network calls = []
→ GUARD_OK
```

→ dry-run 路径**结构上不可能**发起请求。

---

## 11. 离线验证结果汇总

| 验证项 | 结果 |
|---|---|
| `py_compile` | ✅ `PY_COMPILE_OK` |
| 字段完整性 | ✅ 31 字段，缺失=无，多余=无 |
| JSON 可序列化 | ✅（无循环引用） |
| 正常 PDF → PASS | ✅ |
| **截断的 PDF → FAIL_TRUNCATED** | ✅（即使 `status=PARSER_UNAVAILABLE`、`format=pdf`、`magic=True`） |
| HTTP 200 + HTML → FAIL_NOT_PDF_MAGIC | ✅ |
| HTTP 202 → FAIL_HTTP | ✅ |
| HTTP 403 → FAIL_HTTP | ✅ |
| magic 正确但 format=html → FAIL_FORMAT | ✅ |
| 验收计数 4/5 → FAIL | ✅（`passed=4`，`threshold=5`） |
| 验收计数 5/5 → PASS | ✅ |
| dry-run 零网络 | ✅（猴子补丁） |
| 授权闸门（无 env → rc=2，不触网） | ✅ |
| 全链路落盘（合成响应） | ✅ `rc=0`，5 条，31 字段/条 |

---

## 12. SHA256 清单

| 对象 | SHA256 |
|---|---|
| **第三轮驱动** `D:\tmp\b1_6_round3_pdf_probe.py` | `9895920bc6677d838b92116c7d68f060c03d1955b88c149c18b1869a7c398cb8` |
| `tools/topic_verifier/acquisition.py` | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a` |
| `tools/topic_verifier/models.py` | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` |
| `tools/topic_verifier/publisher_registry.py` | `7038e2ce83b16a1905b4032d9c01fe4f54071e9afb739d37048e5125a203e7e9` |
| `tools/topic_verifier/output_store.py` | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` |
| `tools/topic_verifier/manual_paste.py` | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` |
| `output/B1-6_URL_FREEZE_CANDIDATES.md` | `66c0929017b2ba73071eb31a7286f02a27c4fe955f6435f857e29295739718fe` |
| `output/B1-6_POST_ROUND2_BLOCKER_RESEARCH.md` | `b213747a30ba31727066854dff7611b82ca33042b46db3064495bda0e8b414e7` |
| `output/B1-6_partial_test_raw/b1_6_c.json`（第一轮 C 组） | `16b1b4393b2cebae774ab7f938623c4b434cd770740faff14b5dd1308e5f2400` |
| **本报告** `output/B1-6_ROUND3_PDF_PREPARATION.md` | 见 §13（落盘后计算） |

---

## 13. 本报告指纹

**本报告不内嵌自身 SHA256。** 原因：任何写入都会改变文件内容，从而使写入的哈希立即失效——内嵌自身哈希在逻辑上不可能自洽。

本报告的 SHA256 与行数以**落盘后外部实测**为准，记录于：
1. 本轮交付说明（对话回复）；
2. `D:\英超\.workbuddy-ai\memory\2026-11-11.md` 工作日志。

核验方式：

```bash
sha256sum tools/topic_verifier/output/B1-6_ROUND3_PDF_PREPARATION.md
wc -l tools/topic_verifier/output/B1-6_ROUND3_PDF_PREPARATION.md
```

---

## 14. 停止点

准备完成。**未发送任何 HTTP 请求，未修改任何仓库文件，未提交 commit，未进入 T3。**

**等待负责人新的 HTTP GET 授权。** 授权后建议执行：

```bash
cd /d/tmp
TV_INCLUDE_NETWORK=1 python b1_6_round3_pdf_probe.py --execute \
  --out-dir "D:\yuewei-intelligence-dev\tools\topic_verifier\output\B1-6_round3_raw"
```

预计请求 **5 次**（最坏 10 次），预计耗时 100–200 秒。
