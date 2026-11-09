# Topic Verifier T1 最终只读验收审计报告

| 项 | 内容 |
|---|---|
| 审计对象 | 分支 `feat/topic-verifier-v22-t1`，HEAD `3db1c94f50d11f28ba85d07f8d08c4ad3119b9e4` |
| 工作目录 | `D:\yuewei-intelligence-dev` |
| 审计时间 | 2026-11-09 18:06 – 18:20（GMT+8） |
| 审计性质 | 只读验收。未修改任何源码、测试、配置；未 commit / push / merge / deploy |
| 判定标记 | **PASS** = 有实际运行证据；**FAIL** = 存在可复现缺陷；**NOT VERIFIED** = 当前条件无法验证 |

---

## 〇、结论摘要

| 验收组 | 结论 |
|---|---|
| F-1 V-6 回退 | **PASS**（1 处低severity 留痕缺口，见 P-5） |
| F-2 严格子串 | **PASS** |
| F-3 边表完整性 | **PASS** |
| F-5 深层不可变 | **PASS** |
| G-1 ~ G-9 | **PASS**（9/9） |
| E-1 ~ E-4 | **PASS**（4/4，无旁路） |
| 263 项测试 | **PASS**（263 通过 / 0 失败 / 0 错误 / 0 跳过） |
| 新发现问题 | **6 项**（P-1 ~ P-6），其中 P-1、P-3 建议在正式验收前修复 |

**总体建议：不建议立即无条件正式验收。** 理由见第十节。

---

## 一、环境与 Git 状态

```
$ pwd
/d/yuewei-intelligence-dev

$ git rev-parse --abbrev-ref HEAD
feat/topic-verifier-v22-t1

$ git rev-parse HEAD
3db1c94f50d11f28ba85d07f8d08c4ad3119b9e4

$ git status --porcelain | wc -l
22

$ git diff --stat          # 空
$ git diff --cached --stat # 空
```

`git status --porcelain` 完整清单（22 条，全部为 `??` 未跟踪）：

```
?? PR1_P1_failclosed.patch
?? PR1_P1_fix.patch
?? PR1_final_full.patch
?? PR1_final_review.patch
?? PR1_round3_afcd8b6.patch
?? PR1_round4_orphan_stub_fix.patch
?? PR1_security_fix_625c9b6.patch
?? PR1_security_fix_625c9b6_lf.patch
?? "PR1_security_fix_625c9b6_审查说明.md"
?? docs/reports/AUDIT_T1_TOPIC_VERIFIER.md
?? docs/reports/AUDIT_V23_XHS_KEYWORDS_ANALYTICS.md
?? docs/reports/DESIGN_V23_XHS_DATA_STORAGE.md
?? docs/reports/DESIGN_V2_1_1_TOPIC_VERIFIER.md
?? docs/reports/DESIGN_V2_1_2_1_TOPIC_VERIFIER.md
?? docs/reports/DESIGN_V2_1_2_2_TOPIC_VERIFIER.md
?? docs/reports/DESIGN_V2_1_2_TOPIC_VERIFIER.md
?? docs/reports/DESIGN_V2_1_TOPIC_VERIFIER.md
?? docs/reports/DESIGN_V2_TOPIC_VERIFIER.md
?? docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER.md
?? docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md
?? tests/topic_verifier/
?? tools/
```

**结论：PASS。** 未跟踪条目数为 22，与上一轮一致；`git diff` 与 `git diff --cached` 均为空，说明 T1 全部产物仍为未跟踪新文件，没有任何已跟踪文件被改动。

> 注：本报告自身写入后，未跟踪条目变为 23 条（新增本文件）。上表的 22 条是**写入报告之前**的实测状态。

---

## 二、文件 SHA256（实际计算，非按文件名推断）

### 2.1 本轮 7 个修改文件

| 文件 | SHA256 | 与上一轮报告 |
|---|---|---|
| `tools/topic_verifier/models.py` | `d17117489176a175a2ddd6bc0a984cf613d8ecdf9119f4ee9605187415f6bcc2` | 一致 |
| `tools/topic_verifier/manual_input.py` | `6e1a143db0b3c17ced4cdf233d3ffc4d0b3d1bcd2881d23fa6c59876b5c561ed` | 一致 |
| `tools/topic_verifier/storage.py` | `6d865320566a3f247b79b20715add5ce5872a3db2d1fa4579b47cd1ad339bdfe` | 一致 |
| `tests/topic_verifier/test_models.py` | `db00d5d8ae3c667a04105f05ab3f77bdba373a756ce2bc4944023b2a806c2eb9` | 一致 |
| `tests/topic_verifier/test_manual_input.py` | `8c34b4a6d7331b15eb1a2fd92830272a3943655cb74d51c74c0dc498c9fbefdf` | 一致 |
| `tests/topic_verifier/test_storage.py` | `d089712927585c376ceb82cc6c56a5944dc8b413e16cb6270a5bd9efa4eb8436` | 一致 |
| `docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md` | `2e936816c4e377c6e2894d74c6bc0eac4cfb33075637db14f252130929ef4ad7` | 一致 |

### 2.2 禁止修改文件

| 文件 | SHA256 | 结论 |
|---|---|---|
| `bot.py` | `0278c7467d36eea11b14b3f043480f63209aad987899af5efd2f93b5f8def5ed` | 未变 |
| `evidence.py` | `f0943a04997ce79591ef5cc9b83c7395ccfb14b0d344e5c4565c840f8356bef7` | 未变 |
| `ai_provider.py` | `da65a5e0455f2bca58014ca74e7c37ca961ff57816a7f6aee3dadae6320d0ee4` | 未变 |
| `state.json` | `0310d9017b030090d70e08ee70ac6d8696bfec6d74707a48afb76c1472019bea` | 未变 |
| `requirements.txt` | `d3066144feaa475088050c566946bd7ffbb63d96b0d06a9fcd86dc35d6658edf` | 未变 |
| `tests/run_all.py` | `85c51919e52b15fd13aa19a0844e6e4472663c779a5d844dcfa167c3b5efe21b` | 未变 |
| `docs/reports/DESIGN_V2_1_2_2_TOPIC_VERIFIER.md` | `f995d6bb2dc27994673d955b2bd6174ec5f8ca0171106aa193f397595ffd5c90` | 未变（冻结设计） |

**结论：PASS。** 14 个文件哈希与上一轮交付报告完全一致；7 个禁止文件哈希全部未变。

### 2.3 测试与源码同源性

运行时读取的模块路径与磁盘哈希：

```
tools.topic_verifier.models      d17117489176a175  D:\yuewei-intelligence-dev\tools\topic_verifier\models.py
tools.topic_verifier.manual_input 6e1a143db0b3c17c  D:\yuewei-intelligence-dev\tools\topic_verifier\manual_input.py
tools.topic_verifier.storage     6d865320566a3f24  D:\yuewei-intelligence-dev\tools\topic_verifier\storage.py
```

运行时哈希与磁盘 SHA256 前缀逐一相同，且以下符号在运行时真实存在：

```
models._proof_content_key            : True
models._VOLATILE_PROOF_FIELDS        : frozenset({'created_at'})
models._freeze_history_value         : True
manual_input._normalize_optional_text: True
storage.Store._align_primary_key     : True
storage.Store.append_and_supersede   : True
storage.Store.verify_edge_integrity  : True
storage._VOLATILE_FIELDS             : frozenset({'created_at'})
```

**结论：PASS。** 263 项测试运行的是当前实际源码，不是过期字节码。

---

## 三、F-1 / F-2 / F-3 / F-5 逐项验收

### F-1 V-6 回退 —— PASS（含 1 处留痕缺口，P-5）

| 检查项 | 结果 | 证据 |
|---|---|---|
| 缺审核字段回退 `UNVERIFIED` | PASS | 提交 `HUMAN_VERIFIED` 无 review → 落库状态 `UNVERIFIED` |
| 不完整 review 同样回退 | PASS | 仅给 `reviewer`/`reviewed_at` → 仍回退 |
| 保留 Proof 记录 | PASS | `len(graph.proofs) == 1`，未被丢弃 |
| 产生明确 warning | PASS | `$.independence_proofs[0]: status=HUMAN_VERIFIED 但审核记录不完整，已按 V-6 回退为 UNVERIFIED（proof_id=…）` |
| warning 含 proof_id | PASS | 上句含 `pf_…` |
| warning 列出**缺失字段** | **FAIL（低）** | Proof 层 warning 未列出缺失字段；Relation 层有（见 P-5） |
| 完整 review 保持 `HUMAN_VERIFIED` | PASS | 六字段齐全 → 状态不变，无回退 warning |
| 模型层 `HUMAN_VERIFIED` 无 review 直接拒绝 | PASS | `ModelValidationError: status=HUMAN_VERIFIED 必须提供 review 六字段（proof_id=pfx）` |
| Relation 层回退且保留 | PASS | `rel_x` 保留，状态 `UNVERIFIED` |
| Relation warning 含 relation_id / 原状态 / 回退结果 | PASS | `…已按 V-6 回退为 UNVERIFIED（relation_id=rel_x，关系记录已保留）` |
| 下游是否用 `review is not None` 判已审核 | PASS | 全仓 4 处判定：`manual_input:825/877` 用 `is_complete()`；`models:933` 用 `review is not None and is_complete()`；`storage:344/354` 仅用于决定是否追加审计记录，不产生核验效果 |

### F-2 严格子串 —— PASS

| 检查项 | 结果 | 证据 |
|---|---|---|
| `ClaimEvidenceLink.__post_init__` 拒绝 `None` | PASS | `span 必须是字符串，得到 NoneType` |
| 拒绝空串 / 纯空白 / 制表符换行 | PASS | 均抛 `缺少 supporting_evidence_span，不允许无原文锚点的 link` |
| `add_link` 拒绝首部加两空格 | PASS | `不是 record r1 原文的严格子串` |
| `add_link` 拒绝逗号改句号 | PASS | 同上 |
| `add_link` 拒绝大小写不同 | PASS | 同上（未做大小写归一化） |
| `add_link` 拒绝完全伪造文本 | PASS | 同上 |
| 拒绝后不入字典 | PASS | `link_id not in graph.links` |
| `validate` 拦截绕过 `add_link` 直接塞字典的伪造 span | PASS | `link forged 的 supporting_evidence_span 不是 record r1 原文的严格子串` |
| `from_dict` 反序列化后立即校验 | PASS | 篡改 payload 中的 span → 抛错 |
| `append_graph` 校验失败零写入（含边表） | PASS | `{'records': 0, 'claim_evidence_links': 0, 'record_origin': 0}` |
| `load_graph` 拒绝被篡改 payload 的 span | PASS | 删触发器后改写 payload → `StorageError: 回读的图未通过模型校验…` |
| `HUMAN_VERIFIED` 不能绕过 span 校验 | PASS | 无 span + `HUMAN_VERIFIED` → 模型层直接拒绝；伪造 span + `HUMAN_VERIFIED` → 该 link 被 `rejected_items` 剔除，其余 2 条保留 |
| `span_offset` 与真实位置不一致 | PASS | 故意给 `[0,5]` → `rejected_items` 记「不是严格子串」；给正确 `[26,51]` → 0 拒绝 |
| `verify_edges=False` 不跳过图校验 | PASS | 该参数只跳过边表核对，`graph.validate()` 无条件执行 |

### F-3 边表完整性 —— PASS

| 检查项 | 结果 | 证据 |
|---|---|---|
| 三张边表共 6 条触发器 | PASS | `record_origin` / `record_evidence` / `origin_evidence` 各有 `_no_update` + `_no_delete` |
| 边表 `DELETE` 被拦截 | PASS | `record_origin 是追加式边表，禁止 DELETE` |
| 边表 `UPDATE` 被拦截 | PASS | `record_origin 是追加式边表，禁止 UPDATE` |
| 边记录被删 → `load_graph` 发现 | PASS | `边表与实体不一致：record_origin 缺少边记录：[('r1','o1'), …]` |
| 冗余边记录 → `load_graph` 发现 | PASS | 插入 `('r1','o2')` → `record_origin 存在冗余边记录：[('r1','o2')]` |
| 实体与边表引用一致 | PASS | `verify_edge_integrity` 双向比对（missing ∪ extra） |
| `verify_edges=False` 语义 | PASS | 只跳过边表核对，图模型校验仍执行 |

### F-5 深层不可变 —— PASS

| 检查项 | 结果 |
|---|---|
| `Claim.element_level_summary` 外部写入被拒 | PASS（`TypeError: 'mappingproxy' object does not support item assignment`） |
| `Claim.independent_support_count_by_element` 外部写入被拒 | PASS |
| `computed_claim_level()` 未被外部抬高 | PASS（构造后仍为 `E2`） |
| 修改构造前源 `dict` 不影响模型 | PASS（源改 `E4`，模型仍 `E1`） |
| `to_dict()` 返回值修改不回流 | PASS |
| `ConflictRecord.conflict_history` 外层 / 第二层 / 第三层只读 | PASS（三层均 `TypeError`） |
| 内层 `list` 已转 `tuple` 且不能 `append` | PASS |
| 修改原始嵌套对象不影响模型 | PASS |
| 序列化往返一致且往返后仍不可变 | PASS |

---

## 四、G-1 至 G-9 逐项验收

| 编号 | 条目 | 结果 | 关键证据 |
|---|---|---|---|
| G-1 | `conflict_history` 深层不可变 | **PASS** | 三层 Mapping 写入均 `TypeError`；内层 list 转 tuple；修改原始嵌套对象后 `triggers_e0` 仍为 `True`，未被从 `UNRESOLVED` 改成 `RESOLVED` |
| G-2 | 严格子串成为全路径不变量（模型层） | **PASS** | `ClaimEvidenceLink.__post_init__` 拒绝 None/空/空白；`add_link` 入图前校验；`validate` 对每个 link 强制，不允许空值短路 |
| G-3 | 严格子串全路径（存储与反序列化） | **PASS** | `from_dict` 后立即 `validate()`；`append_graph` 写前校验且零部分写入；`load_graph` 无条件校验，`verify_edges=False` 不可绕过 |
| G-4 | Proof 重复保护 + 字典键一致性 | **PASS** | 同 ID 同内容幂等；同 ID 不同 status/material_url/detail 分别拒绝；原记录未被覆盖；`proofs[wrong_key]` 被 `validate` 拦截 |
| G-5 | Proof 身份公式 | **PASS** | 仅 `status` 不同 → 同一 ID（`pf_b52eea69823d50d3`）；`material_url` 不同 → 不同 ID（`pf_d7ccef5cf0f5c3e8`） |
| G-6 | Proof 身份与重复保护（人工输入层） | **PASS** | 同一材料多次导入 ID 完全一致（`{'pf_ea292c55195ff569'}`），非随机数/时间戳/数组下标 |
| G-7 | Relation 的 V-6 回退留痕 | **PASS** | 回退 `UNVERIFIED`、关系保留、warning 含 `relation_id` + 原状态 + 回退结果；无 `review is not None` 误判 |
| G-8 | `independent_support_count_by_element` 拒绝 bool | **PASS** | `True` / `False` 均抛 `ModelValidationError`（`必须是非负整数（不接受 bool）`） |
| G-9 | `element_level_summary` 非法值统一抛 `ModelValidationError` | **PASS** | `dict` / `list` / `int` / `None` 四种非法值全部抛 `ModelValidationError`，无 `TypeError` 泄漏 |

**结论：G-1 至 G-9 全部 PASS（9/9），无回归。**

---

## 五、E-1 至 E-4 逐项验收

### E-1 Proof 幂等 —— PASS

| 检查项 | 结果 | 证据 |
|---|---|---|
| `_proof_content_key()` 只排除 `created_at` | PASS | `models._VOLATILE_PROOF_FIELDS == frozenset({'created_at'})` |
| `status`/`review`/`material_url`/`detail`/`superseded_by` 仍参与比较 | PASS | 五字段任一不同均抛 `ModelValidationError` |
| 内存层与 SQLite 层易变字段定义一致 | PASS | `models._VOLATILE_PROOF_FIELDS == storage._VOLATILE_FIELDS`，均为 `{'created_at'}` |
| 重复导入保留首次 `created_at` | PASS | 内存 `2026-11-09T18:11:34` 保持；SQLite `inserted=0` 且时间戳不变 |
| 是否存在「内存冲突 / SQLite 接受」 | **不存在（针对 Proof）** | 两层同规则 |

### E-2 身份字段规范化 —— PASS

| 检查项 | 结果 | 证据 |
|---|---|---|
| `None` / `""` / `"   "` / `"\t\n "` 统一为 `None` | PASS | 四种写法 ID 全部为 `pf_78cc3e94d10e9a07`，存储值全部 `None` |
| 规范化值同时用于 ID 计算与对象保存 | PASS | ID 与 `material_url` 同源 |
| 内部空白保留 | PASS | `"  内 部  空 白  "` → `'内 部  空 白'` |
| 未增加 URL 大小写 / 路径 / query 归一化 | PASS | `HTTPS://E.COM/A?x=1` 原样保存 |

### E-3 身份字段缺失 —— PASS

| 检查项 | 结果 | 证据 |
|---|---|---|
| 两字段全空且无显式 `proof_id` → 拒绝 | PASS | `proofs=0`，`rejected_items` 1 条 |
| 错误信息说明需要 `proof_id` | PASS | `…无法生成稳定的证明身份，必须显式提供 proof_id（或提供 material_url / detail）` |
| 显式合法 `proof_id` → 允许 | PASS | `pf_manual` 入库 |
| 仅一个身份字段有效 → 允许自动生成 | PASS | `detail="有说明"` → 1 条 Proof |
| 单条拒绝不中断整份 bundle | PASS | 混合输入 `proofs=1 rejected=1` |
| 无随机数/时间戳/下标/顺序参与身份 | PASS | 同材料三次导入 ID 完全一致 |

### E-4 版本链 —— PASS

| 检查项 | 结果 | 证据 |
|---|---|---|
| `by_id` 不存在 → 拒绝 | PASS | `新版本 pf_ghost 不存在于 independence_proofs，拒绝写入悬空 superseded_by` |
| 不留悬空 `superseded_by` | PASS | 拒绝后 `superseded_by is None` |
| `old_id` 不存在 → 拒绝 | PASS | `StorageError` |
| 自指 → 拒绝 | PASS | `版本链不得指向自身` |
| 不支持版本链的表 → 拒绝 | PASS | `records 不支持版本链` |
| 同一目标重复标记幂等 | PASS | 第二次调用无异常 |
| 改指向另一目标 → 拒绝 | PASS | `StorageError` |
| `append_and_supersede` 同事务写新版本 + 标记旧版本 | PASS | 新版本入库、旧版本 `superseded_by=pf_v2`、旧版本未被删除 |
| 失败整体回滚 | PASS | 旧版本缺失 → 行数 `2→2`，`pf_rb` 未写入 |
| payload 主键必须与列主键一致 | PASS | `payload 中的 proof_id='pf_other' 与目标 ID 'pf_pk' 不一致，拒绝写入` |
| `append_graph` / `append_and_supersede` / `_insert_entity` 无主键旁路 | PASS（附注） | `append_graph` 由 `validate()` 的 G-4 键一致性检查前置拦截，实测零写入；`append_and_supersede` 由 `_align_primary_key` 强制。私有 `_insert_entity` 本身不校验，但写入后的 `load_graph` 会以 `proofs[pf_key] 的 proof_id=pf_other 与字典键不一致` 报错，不构成静默损坏 |
| `mark_superseded` 不留不存在引用（Python API） | PASS | 见上 |

**结论：E-1 至 E-4 全部 PASS（4/4），未发现通过公开 API 的旁路。**

---

## 六、关键调用路径与函数位置

### 6.1 人工输入 → 图

```
load_manual_bundle              manual_input.py:232
├─ _build_record                manual_input.py:468   created_at = now()
├─ _build_ue                    manual_input.py:508   _find_span → V-1 严格子串
├─ _build_origin                manual_input.py:558
├─ _build_claim                 manual_input.py:607
├─ _build_links                 manual_input.py:660   span 缺失/伪造就 _Reject
├─ _build_relation              manual_input.py:770   G-7 回退 + warning
├─ _build_proof                 manual_input.py:855   E-2 规范化 → E-3 身份强制
└─ graph.validate()             manual_input.py:384
```

### 6.2 模型层校验链

```
ClaimEvidenceLink.__post_init__      models.py:760    span 必须非空字符串
TopicGraph.add_link                  models.py:1329   取到 Record 后 _check_link_span
TopicGraph._check_link_span          models.py:1311   span in record.raw_text
TopicGraph.add_proof                 models.py:1362   _proof_content_key 幂等
TopicGraph.validate                  models.py:1437   G-4 键一致性 + 每个 link 强制子串
TopicGraph.from_dict                 models.py:1536   构造后立即 validate()
```

### 6.3 存储层

```
Store.append_graph                   storage.py:275   先 validate() 再开事务
Store._insert_entity                 storage.py:240   _signature 比较（忽略 created_at）
Store.mark_superseded                storage.py:456   _check_supersede_targets + 事务
Store.append_and_supersede           storage.py:468   _align_primary_key + 三步骤同事务
Store.load_graph                     storage.py:552   validate() 无条件 + verify_edge_integrity
Store.verify_edge_integrity          storage.py:568   missing ∪ extra 双向比对
Store._append_review_inner           storage.py:369   不检查 is_complete()
```

### 6.4 不可变机制

```
_frozen_mapping                      models.py:369    MappingProxyType(dict(...)) 单层
_freeze_history_value                models.py:391    递归冻结 + 拒绝不可冻结类型
_VOLATILE_PROOF_FIELDS               models.py:430    frozenset({'created_at'})
_proof_content_key                   models.py:433    按字段名排序的稳定元组
_VOLATILE_FIELDS                     storage.py:173   frozenset({'created_at'})
```

---

## 七、263 项测试实际输出

执行命令：

```
cd /d/yuewei-intelligence-dev && python -m tests.topic_verifier.run_tv
```

完整输出共 325 行，全部用例均为 `... ok`，无 `FAIL` / `ERROR` / `skipped`。首尾与汇总如下：

```
（网络测试未启用；T1 不包含网络用例）
test_bad_url_scheme (tests.topic_verifier.test_cli.TestErrorMessages.test_bad_url_scheme) ... ok
test_csv_bad_header (tests.topic_verifier.test_cli.TestErrorMessages.test_csv_bad_header) ... ok
test_forbidden_field_reports_name (…test_forbidden_field_reports_name) ... ok
…
test_self_reference_rejected (…TestSupersedeIntegrity.test_self_reference_rejected) ... ok
test_unknown_table_rejected (…TestSupersedeIntegrity.test_unknown_table_rejected) ... ok
test_fallback_graph_roundtrip (…TestV6FallbackPersistence.test_fallback_graph_roundtrip) ... ok

----------------------------------------------------------------------
Ran 263 tests in 19.385s

OK

==================================================================
topic_verifier 测试汇总 | 用例 263 | 通过 263 | 失败 0 | 错误 0 | 跳过 0 | 耗时 19.39s
==================================================================
```

分文件用例数：

| 文件 | 用例数 |
|---|---|
| `tests/topic_verifier/test_models.py` | 106 |
| `tests/topic_verifier/test_manual_input.py` | 84 |
| `tests/topic_verifier/test_storage.py` | 47 |
| `tests/topic_verifier/test_cli.py` | 26 |
| **合计** | **263** |

**结论：PASS。** 263 / 263 通过，失败 0、错误 0、跳过 0；进程退出码 0。

**未运行全项目 1124 项测试**，因为本轮确认 `git diff` 为空、7 个禁止文件哈希未变，不存在影响既有业务文件的改动。

> 说明：测试通过只证明**已被测试覆盖的边界**成立。第八节列出的 P-1 / P-3 均为 263 项测试**未覆盖**的场景，已用独立探针实测复现。

---

## 八、发现的问题与最小复现证据

### P-1（中高）6 类实体同 ID 不同内容被**静默覆盖**，可改变独立性判定

**位置**：`models.py:1291 add_origin`、`:1299 add_underlying_evidence`、`:1307 add_claim`、`:1329 add_link`、`:1346 add_relation`、`:1386 add_conflict`

**问题**：这 6 个方法直接执行 `self.<table>[id] = entity`，**没有任何冲突检测**。只有 `add_record`（全字段相等）与 `add_proof`（内容键）做了检测。

**最小复现（内存层）**：

```
relations：同 relation_id 不同 relation_class 是否静默覆盖
  首次写入 relation_class = MUST_LINK
  第二次 add_relation 未抛错
  最终保留 relation_class = CANNOT_LINK | relation_type = INDEPENDENT_OF
  → 静默覆盖: True

links：同 link_id 不同 ue_id 是否静默覆盖
  第二次 add_link 未抛错
  最终 ue_id = u2 → 静默覆盖: True

conflicts：同 conflict_id 不同状态是否静默覆盖
  首次 status = UNRESOLVED | triggers_e0 = True
  第二次 add_conflict 未抛错
  最终 status = RESOLVED | triggers_e0 = False → 静默覆盖: True
```

**最小复现（JSON 输入面，真实攻击面）**：

```
输入两条，relation_id 相同：
  第一条 MUST_LINK / SAME_ROOT
  第二条 POSSIBLE_LINK / SHARES_SOURCE
结果：relations 数量 = 1 | 保留 = POSSIBLE_LINK / SHARES_SOURCE
rejected_items = []
warnings = []
→ 无任何提示的静默覆盖: True
```

**影响**：`relations` 是 MUST_LINK / CONFLICT 判定的核心输入。一条重复 `relation_id` 就能把 `MUST_LINK/SAME_ROOT`（同源，必须合并）静默改成 `POSSIBLE_LINK/SHARES_SOURCE`，且不产生 `rejected_items`、不产生 `warning`、`validate()` 也查不出（只剩一条记录）。`conflicts` 同理可把 `UNRESOLVED` 静默改成 `RESOLVED`，使 `triggers_e0` 由 `True` 变 `False`。

**与存储层的不一致**：同场景在 SQLite 层被拒绝——

```
SQLite 第二次 append_graph 抛错: 写入失败，已整体回滚：relations 中 relX 已存在且内容不同，拒绝覆盖
库中保留 relation_class = MUST_LINK
→ 内存静默覆盖 / SQLite 拒绝，两层不一致
```

**判定：FAIL（针对「同 ID 不同内容不得静默覆盖」这一贯穿性约束）。** 该约束在 G-4 中只对 Proof 明确要求，未覆盖其余 6 类实体，因此不计入 G-4 失败，但属于本次审计要求排查的「未报告的引用完整性问题」。

---

### P-2（中）`add_record` 把 `created_at` 纳入相等比较，与 SQLite 层判定不一致

**位置**：`models.py:1281 add_record`（`if existing != record`）；对照 `storage.py:176 _signature`（排除 `created_at`）

**问题**：`manual_input` 为每个实体写入 `created_at = datetime.now(...)`（秒级）。两次独立导入跨秒时，`created_at` 不同 → 内存层判定「内容不同」拒绝；而 SQLite 层 `_signature` 忽略 `created_at` → 接受。

**最小复现**：

```
两次导入 record_id 相同
两次导入 created_at 不同  2026-11-09T18:12:21+08:00 / 2026-11-09T18:12:22+08:00
内存 add_record  → ModelValidationError: record_id 冲突且内容不同，拒绝覆盖：r1
SQLite append_graph → 接受同内容重复导入（inserted=0）
```

**影响**：与 E-1 完全同类的问题，但 E-1 的裁决只覆盖 `add_proof`。当前表现是「内存拒绝 / SQLite 接受」——比 P-1 温和（是过严而非过松），但仍是跨层不一致：合并两份独立导入时会在 `add_record` 处失败，而同样的数据单独入库却成功。

**判定：FAIL（跨层一致性）。**

---

### P-3（中）版本链存在后 `append_graph(load_graph())` 不再幂等

**位置**：`storage.py:498 _load_table`（用列覆盖 payload 的 `superseded_by`）、`:176 _signature`（`superseded_by` 参与签名）、`models.py:1521 TopicGraph.to_dict`

**问题**：`mark_superseded` 只改列、不改 payload，因此库中 payload 的 `superseded_by` 仍是 `None`；`_load_table` 回读时用列值覆盖，图对象拿到 `superseded_by='pf_v2'`；`to_dict()` 把它写回字典 → `_signature` 与库中 payload（`None`）不同 → 再次 `append_graph` 被判定为「内容不同」而拒绝。

**最小复现**：

```
1) superseded_by：列与 payload 双写
  插入后 payload.superseded_by = None
  插入后 列 superseded_by      = None
  标记后 payload.superseded_by = None   ← payload 未同步
  标记后 列 superseded_by      = pf_v2
  _load_table 用列覆盖 payload → 回读值 = pf_v2

2) 回读后重写：append_graph(load_graph()) 是否幂等
  回读图中 proof.superseded_by = pf_v2
  重写失败 → StorageError: independence_proofs 中 pf_ca3fc9c973fbbb98 已存在且内容不同，拒绝覆盖

3) 对照：未发生版本链的实体能否幂等重写
  未标记版本时重写成功，inserted = {}
```

**影响**：只要库里存在任何一条被标记过版本的记录，整张图就**无法再幂等重放**（例如「导入 → 标记版本 → 再导入同一批材料」会直接失败）。这是数据持久化层的实际可用性缺陷，且与 E-1「重复导入幂等」的目标直接冲突。

**判定：FAIL（重复导入幂等，版本链场景）。**

---

### P-4（低中）直接 SQL 可写入悬空 `superseded_by`，`load_graph` 不校验

**位置**：`storage.py:132 _SUPERSEDE_TRIGGERS`（guard 只检查 `payload` / `created_at` / 主键）；`models.py:1437 validate`（不校验 `superseded_by` 目标存在性）

**最小复现**：

```
guard 触发器：independence_proofs_guard_payload（只拦 payload/created_at/主键）
直接 SQL 写入 superseded_by='pf_ghost' 成功 → 悬空引用
回读 superseded_by = pf_ghost
→ load_graph 不报错
```

**影响**：E-4 在 Python API 层已完全闭环；但数据库层没有等价守卫，绕过 API 直接 SQL 仍可制造悬空引用，且 `load_graph` 不会发现。与早期 F-6 同类问题仍存在。

**判定：FAIL（DB 层无守卫）。** 属于「API 已修、存储层未加固」的残留边界。

---

### P-5（低）Proof 层回退 warning 未列出缺失字段

**位置**：`manual_input.py:912-916`（Proof）对照 `manual_input.py:827-835`（Relation）

**实测差异**：

```
Proof   : $.independence_proofs[0]: status=HUMAN_VERIFIED 但审核记录不完整，已按 V-6 回退为 UNVERIFIED（proof_id=pf_…）
Relation: $.relations[0]: 提交状态 HUMAN_VERIFIED 但审核记录不完整（review 缺失），已按 V-6 回退为 UNVERIFIED（relation_id=rel_x，关系记录已保留）
```

Proof 层缺少「（review 缺失 / 缺少 reason, materials, …）」这一段，审计时无法直接从 warning 得知缺了哪几个字段。

**判定：FAIL（审计留痕完整性，低）。**

---

### P-6（低）不完整 review 被写入 `review_records`，而公开 `append_review` 拒绝

**位置**：`storage.py:369 _append_review_inner`（不检查 `is_complete()`）对照 `storage.py:387 append_review`（检查并拒绝）

**最小复现**：

```
不完整 review 被写入 review_records  → 1 行
该 review 确实不完整 → 缺失 ('reason', 'materials', 'claim_ids', 'conclusion')
review_records 内容: {'reviewer': '甲', 'reviewed_at': '2026-11-09T10:00:00+08:00',
                     'reason': '', 'materials': [], 'claim_ids': [], 'conclusion': '',
                     'conclusion_detail': None}
公开 append_review 拒绝不完整 review → StorageError: 审核记录不完整，缺少：reason, materials, claim_ids, conclusion
对应 Proof 状态仍为 UNVERIFIED
```

**影响**：`append_graph` 走内部路径，会把 V-6 回退后残留的不完整审核记录写入 `review_records`；同一份记录走公开 `append_review` 却被拒绝。`load_reviews()` 不过滤完整性，下游若以「`review_records` 有行」判定「已人工审核」会被误导。当前 Proof 状态仍是 `UNVERIFIED`，因此不构成核验效果，属于语义不对称与下游误用风险。

**判定：FAIL（语义一致性，低）。**

---

### 问题汇总

| 编号 | 严重度 | 一句话 | 是否影响已持久化数据 |
|---|---|---|---|
| P-1 | 中高 | 6 类实体同 ID 静默覆盖，可翻转 MUST_LINK / triggers_e0 | 否（SQLite 会拒绝），但入库前已失真 |
| P-2 | 中 | `add_record` 把 `created_at` 计入相等比较，跨层不一致 | 否（过严） |
| P-3 | 中 | 版本链存在后 `append_graph(load_graph())` 失败 | 是（无法幂等重放） |
| P-4 | 低中 | 直接 SQL 可写悬空 `superseded_by`，回读不校验 | 是（需绕过 API） |
| P-5 | 低 | Proof 回退 warning 缺缺失字段列表 | 否 |
| P-6 | 低 | 不完整 review 进 `review_records`，公开 API 却拒绝 | 是（审计表语义） |

---

## 九、未解决的设计边界

以下为**冻结设计未定义**、本轮未擅自扩展的边界，非缺陷：

1. **已入库 Proof 的状态升级流程未定义。** 存储层保持追加式，同 ID 不同 `status` 的写入被拒绝；`review_records` 只作为追加式审计记录，不被自动解释为 `HUMAN_VERIFIED`。状态升级必须在入库前完成。
2. **`span_offset` 不入库。** `ClaimEvidenceLink` 无该字段，offset 一致性只在人工输入层（`manual_input._find_span`）校验一次，持久化后不可复核。若后续需要事后验证 offset，需在模型中增加字段。
3. **`superseded_by` 采用「列 + payload」双写。** 列是权威值，payload 中的同名字段不被同步（见 P-3）。这是 P-3 的根因，属于存储结构层面的设计取舍。
4. **`_insert_entity` 是私有方法，不校验主键一致性。** 所有公开路径（`append_graph` / `append_topic` / `append_and_supersede`）均受保护，且 `load_graph` 能发现越界写入，因此不构成静默损坏，但私有层缺少防御。
5. **T1 不做定级、不做闸门、不访问网络、不调用模型。** `models.py` 只提供 `computed_claim_level()` 等纯计算函数；`levels.py` 等模块不在 T1 范围。

---

## 十、是否建议正式验收 T1

### 建议：**不建议立即无条件正式验收**；建议先修复 P-1 与 P-3，再复验。

**支持验收的事实**（本轮全部有运行证据）：

- 四条硬约束全部成立：追加式存储、原始证据不可覆盖、审核历史只追加、不读写 `state.json`。
- F-1 / F-2 / F-3 / F-5 全部闭环，且 F-2 的严格子串在 6 个入口（模型构造、`add_link`、`validate`、`from_dict`、`append_graph`、`load_graph`）均无旁路。
- G-1 ~ G-9 全部 PASS，无回归。
- E-1 ~ E-4 全部 PASS，公开 API 层未发现旁路；`append_and_supersede` 的主键对齐是有效加固。
- 263 项测试全通过，且运行时源码哈希与磁盘一致，测试对象可信。
- 7 个禁止文件哈希全部未变，无越权修改。

**阻碍无条件验收的事实**：

- **P-1**：`relations` / `conflicts` 等 6 类实体存在静默覆盖。一条重复 `relation_id` 就能把 `MUST_LINK/SAME_ROOT` 改成 `POSSIBLE_LINK/SHARES_SOURCE`，或把 `UNRESOLVED` 改成 `RESOLVED`（`triggers_e0` 由 `True` 变 `False`），且 `rejected_items` 与 `warnings` 均为空、`validate()` 无法发现。这直接触及 T1 的核心产物——独立性关系。
- **P-3**：只要存在任何一条版本链记录，`append_graph(load_graph())` 就必然失败，与 E-1 的「重复导入幂等」目标冲突，影响实际数据运营。

**建议的最小修复范围**（供负责人裁决，本轮不执行）：

| 问题 | 建议改法 | 影响面 |
|---|---|---|
| P-1 | 给 `add_origin` / `add_underlying_evidence` / `add_claim` / `add_link` / `add_relation` / `add_conflict` 加与 `add_proof` 一致的冲突检测（同 ID 不同内容 → `ModelValidationError`） | `models.py` 6 个方法，约 40 行；需补 12+ 项测试 |
| P-3 | `_signature` 排除 `superseded_by`，或 `_load_table` 不把列值注入 payload、改由图对象单独承载 | `storage.py` 1~2 处；需补往返幂等测试 |
| P-2 | `add_record` 改用与 `_signature` 同口径的内容键（排除 `created_at`） | `models.py` 1 个方法；与 P-1 同批处理 |
| P-4 | `validate()` 增加 `superseded_by` 目标存在性检查；或加 DB 触发器子查询守卫 | `models.py` / `storage.py` |
| P-5 | Proof 回退 warning 补 `missing_fields()` | `manual_input.py` 1 行 |
| P-6 | `_append_review_inner` 增加 `is_complete()` 判定，或明确文档化为「审计快照」并让 `load_reviews` 支持过滤 | `storage.py` |

**结论**：T1 的**设计意图与主要实现均已达成**，缺陷集中在「图容器的内存合并语义」与「版本链的往返一致性」两个未覆盖角落。建议按上表修复 P-1 / P-2 / P-3 后做一次定向复验（预计新增 20~25 项测试），P-4 / P-5 / P-6 可作为已知边界登记或与上述同批处理。

---

## 附录：审计方法与产物清理

**审计方式**：静态通读三个核心模块全文（`models.py` 1570 行 / `manual_input.py` 955 行 / `storage.py` 651 行）+ 独立探针运行实测。所有判定均标注了运行证据，未把静态阅读写成运行实测。

**探针脚本**（均位于 `D:\tmp`，未进入仓库，审计结束后已清理）：

| 脚本 | 覆盖 |
|---|---|
| `t1_acceptance_probe.py` | F-1 / F-2 / F-3 / F-5 / G-1~G-9 / E-1~E-4 / 疑点 A、B、C，共 116 项断言 |
| `t1_overwrite_probe.py` | 静默覆盖定向复核（relations / links / conflicts / JSON 输入面 / SQLite 对照） |
| `t1_persist_probe.py` | `superseded_by` 双写、回读重写幂等性、直接 SQL 悬空 |
| `t1_bypass_probe.py` | 主键旁路、`span_offset` 一致性 |

**探针汇总**：116 项断言中 110 PASS / 6 FAIL；6 项 FAIL 对应 P-1（4 项）、P-2（1 项）、P-5（1 项），均为真实缺陷而非探针误报（误报已逐个排除并修正探针写法）。

**测试输出留存**：`D:\tmp\t1_audit_test_output.txt`（325 行完整输出），核心汇总已抄录于第七节。

**仓库状态**：审计前后 `git status --porcelain` 均为 22 条未跟踪条目（本报告写入后为 23 条）；`git diff` 与 `git diff --cached` 始终为空；未执行 commit / push / merge / deploy / reset / clean / stash / checkout；未触碰 `D:\premier-league-bot`、`state.json`、Secrets、Webhook、cron-job.org；未安装依赖、未调用 AI API、未连接 Telegram。

**审计结束。已停止，等待项目负责人审核。**
