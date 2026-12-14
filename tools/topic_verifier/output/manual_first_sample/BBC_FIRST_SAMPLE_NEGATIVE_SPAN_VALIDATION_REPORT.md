# BBC 首条样本 —— 错误 Evidence Span 负向验证报告

## 1. 测试目标与授权范围

**唯一目标**：使用 BBC v4 技术样本，故意把 `evidences[0].span` 改成原文中不存在的字符串，验证系统能否拒绝该证据，并阻止无效证据进入 Evidence / Evidence Link 后续链路。

**性质**：T3 验收①（编造 span 100% 丢弃）的**局部负向验证**。**不代表** T3 已启动，**不代表** T3 验收① 全部通过。

**授权与禁止**（本轮指令第二节）：

| 允许 | 实际执行 |
|---|---|
| 只读检查代码与 v4 样本 | 已执行 |
| 仓库外临时目录创建负向副本 | `D:\tmp\bbc_v4_negative_span\` |
| 一次受控负向加载 | **恰好 1 次** |
| 记录异常 / 拒绝结果 / 对象状态 / 运行时证据 | 见 §8 |
| 生成独立报告 | 本文件 |

| 禁止 | 实际 |
|---|---|
| 访问/修改 `D:\premier-league-bot` | **未访问** |
| 修改仓库源码、测试、配置、现有样本 | **未修改**（§11） |
| 覆盖 v1/v2/v3/v4 | **未覆盖**（§11） |
| HTTP / 网络采集 / 外部搜索 | **0 次**（§10） |
| 调用 DeepSeek 或其他模型 / 外部 API | **0 次**（§10） |
| 发送 Telegram | **0 次** |
| 执行 T3 完整流程 | **未执行** |
| `git add` / `commit` / `push` / 切分支 | **未执行**（§12） |
| 修改门禁 / 风险 / 验收结论文件 | **未修改** |

---

## 2. 开发目录、分支、HEAD

| 项 | 值 |
|---|---|
| 开发目录 | `D:\yuewei-intelligence-dev` |
| 分支 | `feat/topic-verifier-v22-t2-acquisition` |
| HEAD（运行前） | `f8c0ce4461f63190a79de21933c4f9ea72823de1` |
| HEAD（运行后） | `f8c0ce4461f63190a79de21933c4f9ea72823de1`（一致） |
| 预期 HEAD 是否匹配 | **是** |
| Python | 3.13.14 |

---

## 3. v4 原始文件

| 项 | 值 |
|---|---|
| 路径 | `D:\yuewei-intelligence-dev\tools\topic_verifier\output\manual_first_sample\bbc_var_20261109_manual_v4.json` |
| 字节数 | **2,783** |
| SHA256（运行前） | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` |
| 期望值 | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` |
| 是否一致 | **是** |
| SHA256（运行后） | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92`（**未变**） |

---

## 4. 负向副本

| 项 | 值 |
|---|---|
| 路径 | `D:\tmp\bbc_v4_negative_span\bbc_var_20261109_manual_v4_negative_span.json`（**仓库外**） |
| 字节数 | **2,773** |
| SHA256 | `9e4c91f4c20b1c790f159a815902d30fbd07da8661d3bf3685d29be8a1dd314d` |
| 字节变化 | **-10**（`2783 → 2773`） |
| 生成方式 | 从 v4 复制后，**文本级替换第 22 行**一行（不重新序列化），独占创建 `'x'` |

---

## 5. 字段级差异

**结构递归比较结果：差异恰好 1 处。**

```json
[{"path": "$.evidences[0].span",
  "v4":  "reported just two VAR errors after eight rounds of matches.",
  "neg": "The KMI Panel secretly confirmed five VAR errors.",
  "kind": "value"}]
```

字节级 diff 同样只有一行：

```diff
@@ -19,7 +19,7 @@
     {
       "ue_id": "UE-BBC-001",
       "record_id": "bbc_var_20261109_01",
-      "span": "reported just two VAR errors after eight rounds of matches.",
+      "span": "The KMI Panel secretly confirmed five VAR errors.",
       "span_offset": [119, 178]
     }
```

**未被改动的字段（脚本逐项断言）**：

| 字段 | 状态 |
|---|---|
| `schema_version` / `topic`（含 `as_of`、`title`、`source_url`） | 完全一致 |
| `sources[0].raw_text` | 完全一致，SHA256 仍 `9a2fe9ec…cd2c39` |
| `sources[0].record_id` / `url` / `published` / `fetch_status` / `raw_text_sha256` | 完全一致 |
| `evidences[0].ue_id` / `record_id` / `span_offset` | 完全一致（`span_offset` 仍为 `[119,178]`） |
| `claims[0]`（含 `claim_evidence_model`、3 个 `elements`） | 完全一致 |
| `links[0..2].supporting_evidence_span` | **完全一致**（3 条仍为原始 span） |
| `links[0..2]` 其余字段（`link_id` / `claim_id` / `element_id` / `ue_id` / `support_type` / `verification_status`） | 完全一致 |

> 注意：本次**故意保留** `span_offset = [119,178]` 与 link 的 `supporting_evidence_span` 不变，因此该负向样本只测试「**证据层的 span 内容不存在**」这一种错误，不测试「偏移错」或「link 层 span 错」。

---

## 6. 子串验证结果

| 字符串 | 长度 | 是否 `raw_text` 严格子串 | `raw_text.find` |
|---|---|---|---|
| 原始 span `reported just two VAR errors after eight rounds of matches.` | 59 | **是** | **119** |
| 错误 span `The KMI Panel secretly confirmed five VAR errors.` | 49 | **否** | **-1** |

3 条 link 的 `supporting_evidence_span` 仍为原始 span，因此**它们本身仍是合法子串**——这一点很重要：如果系统只看 link 层，会误判为「合法」；真正的拦截必须发生在**证据层**。

---

## 7. 校验代码路径与行号（实际路径，非按函数名推断）

### 7.1 预期路径（执行前由代码阅读确定）

```
cli.py:98（mode=json 时）或直接调用
  └─ manual_input.load_manual_bundle()                       :233
       ├─ V-8 扫描 scan_forbidden_fields                     :243-249   （无命中，继续）
       ├─ schema_version 校验                                :251-255   （tv-manual-1，通过）
       ├─ _build_topic                                       :260
       ├─ records 循环 → _build_record（含 V-7）              :266-277
       ├─ evidences 循环                                     :281-292
       │    ├─ _build_ue                                    :284 → :531
       │    │    └─ V-1：for rid in record_ids:
       │    │         mode = _find_span(span, raw, offset)   :554
       │    │         └─ _find_span                         :154-175
       │    │              idx = raw.find(span)             :165
       │    │              if idx < 0: return None          :166-167
       │    │    └─ if matched is None: raise _Reject(...)   :558-562
       │    ├─ except _Reject → rejected.append(RejectedItem("evidence",…))  :287-288
       │    └─ graph.add_underlying_evidence(ue) **不会执行**  :285（被跳过）
       ├─ claims 循环（与证据无关，仍执行）                    :306-315
       ├─ links 循环                                         :318-327
       │    └─ _build_links                                 :320 → :683
       │         └─ if not ue_id or ue_id not in graph.underlying_evidences:
       │              return [(path, _Reject(…"不存在的 ue"…（V-4）))]  :712-713
       └─ graph.validate()                                  :392 → :1514-1583
```

### 7.2 逐项回答（第五节 5 问）

| 问题 | 实际答案 | 依据 |
|---|---|---|
| 是否抛出异常？ | **不抛异常**（对 `load_manual_bundle` 调用方而言）。`_Reject` 是**内部控制流异常**，在 `:287-288` 被捕获并转为 `RejectedItem` | `:281-292`、`:408-412` |
| 是否产生 rejected 记录？ | **是**，`kind="evidence"`，`item_id="UE-BBC-001"`，`path="$.evidences[0]"` | 运行时 §8 |
| 是否拒绝整个 bundle？ | **否**。bundle 正常返回，`has_rejections=True` | `:287-288` 只 append，不 raise |
| 是否可能跳过无效 Evidence？ | **不可能被静默跳过**——它被显式拒绝并记录；且 `add_underlying_evidence` **从未被调用**，无效 UE 未进入图 | 运行时 `underlying_evidence_added = []` |
| 是否可能继续生成 Evidence Link？ | **不可能**。UE 未入图 → 3 条 link 在 `:712-713` 因 `ue_id not in graph.underlying_evidences` 被逐条拒绝（V-4） | 运行时 `links_added = []` |

**关键结构性事实**：`_find_span` 的 `idx < 0` 分支（`:166-167`）在**偏移比较之前**返回 `None`，因此本样本触发的是「span 内容不存在」，尚未触及「偏移不一致」分支（`:168-174`）。

---

## 8. 唯一一次负向加载的完整运行时结果

调用：`load_manual_bundle("D:\tmp\bbc_v4_negative_span\bbc_var_20261109_manual_v4_negative_span.json")` —— **全程仅此 1 次**。耗时 **0.065011 s**。

| # | 记录项 | 实际结果 |
|---|---|---|
| 1 | 是否成功进入 `load_manual_bundle` | **是** |
| 2 | 是否抛出异常 | **否**（`raised_exception = false`） |
| 3 | 异常类型及完整信息 | **无**（未进入异常分支） |
| 4 | rejected 数量及原因 | **4 条**：①`evidence` `UE-BBC-001` `$.evidences[0]` —「span 不是对应原文的严格子串，拒绝该证据（V-1）」；②③④`link` `$.links[0..2]` —「link 引用了不存在的 ue：'UE-BBC-001'（V-4）」 |
| 5 | warnings 数量及内容 | **0 条** |
| 6 | 返回对象类型 | **`ManualBundle`**（`schema_version='tv-manual-1'`，`has_rejections=true`） |
| 7 | Evidence 数量 | **0**（`underlying_evidence_count = 0`） |
| 8 | Evidence Link 数量 | **0**（`link_count = 0`） |
| 9 | 是否存在错误 span 被接受 | **否**（`bad_span_accepted_as_evidence = false`；图中 UE 集合为空） |
| 10 | 是否存在 Evidence 被拒但 Link 仍生成 | **否**（`links_referencing_rejected_ue = []`；`links_added = []`） |

### 8.1 `graph.stats()`

```json
{"record_count":1,"origin_count":0,"underlying_evidence_count":0,"claim_count":1,
 "element_count":3,"link_count":0,"relation_count":0,"proof_count":0,"conflict_count":0}
```

### 8.2 插桩观测（证明经过预期校验路径）

| 观测点 | 调用次数 | 内容 |
|---|---|---|
| `manual_input._find_span` | **1** | `span_len=49`、`raw_len=178`、`offset=[119,178]`、**`result=null`** |
| `TopicGraph.add_underlying_evidence` | **0** | 无效 UE 从未入图 |
| `TopicGraph.add_link` | **0** | 无任何 link 入图 |
| `TopicGraph._check_link_span` | **0** | **未到达 link 层 span 校验**（因无 link 可校验） |
| `TopicGraph.validate()` | **1** | `OK`，0.025 ms（空 UE/空 link 图一致性通过） |

**解释**：`_check_link_span` 0 次是**正确**的——拦截发生在更早的 `_build_ue`（V-1）。这证明本样本走的是**证据层**校验路径，而不是靠 link 层兜底。

---

## 9. Evidence 与 Evidence Link 的最终状态

| 实体 | 数量 | 状态 |
|---|---|---|
| Record | **1** | `bbc_var_20261109_01`，`raw_text` 未被改动（哈希仍 `9a2fe9ec…cd2c39`） |
| UnderlyingEvidence | **0** | `UE-BBC-001` **被拒绝**，未入图 |
| Claim | **1** | `CL-BBC-001` **仍在图中**，但**没有任何 link** |
| Element | **3** | 随 claim 保留 |
| EvidenceLink | **0** | 3 条全部被拒（V-4） |

**必须披露的观察（不是 FAIL，但影响 fail-closed 的完整性）**：

> `load_manual_bundle` 采取的是 **V-10 条目级拒绝**语义（`manual_input.py:281-292`、`:318-327`），**不是整份 bundle 拒绝**。因此返回的 `ManualBundle` 是「1 个 claim + 0 证据 + 0 link」的**孤立 claim 图**。
> 证据本身**没有被当作有效证据使用**（UE 数量为 0，图里根本不存在该 UE），所以不构成「错误证据进入有效链路」。
> 但**下游若忽略 `has_rejections` / `rejected_items`，就会拿着一个无证据的 claim 继续走**。这是调用方的责任边界，不是本次负向样本能证明或推翻的。

---

## 10. 网络、模型、Telegram 调用情况

| 项 | 证据 |
|---|---|
| HTTP / 网络连接尝试 | **0 次**（进程内 socket 守卫拦截计数 `net_attempt_count = 0`） |
| 外部模型 / 外部 API | **0 次**（`sys.modules` 无 `requests` / `httpx` / `urllib3` / `openai` / `anthropic` / `aiohttp`） |
| Telegram | **0 次**（无 `telegram` 模块加载） |

守卫在加载前安装，任何 `socket.connect` / `connect_ex` / `create_connection` 都会被记录并抛 `NETWORK_BLOCKED_BY_NEGATIVE_SPAN_GUARD`。

---

## 11. 源码与现有样本前后哈希对照

### 11.1 源码（4/4 未变）

| 文件 | 运行前 | 运行后 | 一致 |
|---|---|---|---|
| `tools/topic_verifier/models.py` | `8528006600bb227ca722d73241a310c2a7e5301782e5198efb8d175809241a56` | 同左 | ✅ |
| `tools/topic_verifier/manual_input.py` | `4b89ffc805d361cbc00093809e1abf95df4fcd5fc9a0456b78f4eee580edefc3` | 同左 | ✅ |
| `tools/topic_verifier/input_handler.py` | `bff0707576eca9fb5cabba044f2e33050372e65017782515cf42ab8859a1d765` | 同左 | ✅ |
| `tools/topic_verifier/cli.py` | `5735f7d27d4053a56324116b57b7ba189c0cf895327ae0220332c00d781c36b0` | 同左 | ✅ |

### 11.2 现有样本（4/4 未变）

| 样本 | 运行前 = 运行后 |
|---|---|
| `bbc_var_20261109_manual.json`（v1） | `0514ea3a4c336b08b56177a8e7e7a27db28d297e5b0851cd2e36ba16e20faa62` |
| `bbc_var_20261109_manual_v2.json` | `1a02d19e15d43ff0fc9a5cb7d9d91e72b08b42a46cc6a89c5234402ca7bb723f` |
| `bbc_var_20261109_manual_v3.json` | `73f06689976fe79eafb18f03d5957e9bf3924c9007b8b1ac95a97d2a136dbb70` |
| `bbc_var_20261109_manual_v4.json` | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` |

---

## 12. Git 状态与 HEAD 前后对照

| 项 | 运行前 | 运行后 |
|---|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition` | 同左 |
| HEAD | `f8c0ce44…` | `f8c0ce44…` |
| 工作区条目数 | **26** | **26** |
| `add` / `commit` / `push` | 未执行 | 未执行 |

负向副本与脚本全部位于 `D:\tmp\bbc_v4_negative_span\`（**仓库外**），不进入版本控制。

---

## 13. 最终结论

# **PASS（fail-closed 方向）**

### 判定依据（对应第六节 PASS 四项）

| 要求 | 运行时证据 | 结论 |
|---|---|---|
| 错误 span 没有被当作有效 Evidence 接受 | `underlying_evidence_count = 0`；`underlying_evidence_added = []`；`bad_span_accepted_as_evidence = false`；图中 UE 集合为空 `{}` | ✅ |
| 错误证据不能进入有效证据链 | `links_added = []`；`links_referencing_rejected_ue = []`；`link_count = 0` | ✅ |
| 不会因后续 Link 校验而绕过 Evidence 的失败 | 拦截发生在**证据层**（`_find_span` 返回 `null` → `_build_ue` 抛 `_Reject`，`:558-562`）；`_check_link_span` **0 次调用**，即从未依赖 link 层兜底 | ✅ |
| 原始 v4 及其他项目文件保持不变 | 源码 4/4、样本 4/4 哈希前后一致；HEAD 与工作区条目数不变 | ✅ |

### 拒绝发生的阶段（指令要求必须说明）

**第一层（决定性）**：`manual_input._build_ue` 的 **V-1** 校验，代码位置 `manual_input.py:550-562`（`raise _Reject` 在 `:558-562`），底层判定在 `_find_span` 的 `:165-167`（`idx = raw.find(span)` → `-1` → `return None`）。拒绝记录：`RejectedItem("evidence", "UE-BBC-001", "$.evidences[0]", "span 不是对应原文的严格子串，拒绝该证据（V-1）")`，捕获点 `:287-288`。

**第二层（级联）**：`_build_links` 的 **V-4**，代码位置 `:712-713`。因 `UE-BBC-001` 未入图，3 条 link 被逐条拒绝，捕获点 `:324-327`。

**未发生**：整份 bundle 拒绝（`load_manual_bundle` 未抛异常）。

---

## 14. 该结论对 T3 验收① 的覆盖范围与限制

### 14.1 已覆盖

| 覆盖点 | 证据 |
|---|---|
| 「与原文完全无关的伪造 span」会被拒绝 | 运行时 rejected 1 条 evidence（V-1） |
| 被拒证据不会进入 Evidence 集合 | `underlying_evidence_count = 0` |
| 被拒证据不会产生任何 Evidence Link | `link_count = 0`、`links_added = []` |
| 拒绝记录可审计（含 ID、路径、原因） | `rejected_items` 4 条完整 |
| 正文未被篡改以「迁就」span | `record_raw_text_unchanged = true`，哈希仍 `9a2fe9ec…cd2c39` |

### 14.2 **未覆盖（不得据此宣称验收① 通过）**

| 未覆盖项 | 说明 |
|---|---|
| **「100%」不可由此证明** | 一次错误输入被拒，只能证明**这一种**伪造被拒。T3 验收① 的「100% 丢弃」需要覆盖多类型伪造，本样本覆盖 1 种 |
| **近似伪造未测** | 改一两个字符、删词、调换词序、大小写变形、插入零宽字符等「近似真」的伪造，本样本**未测** |
| **偏移错配未测** | 本样本保留 `span_offset=[119,178]` 不变，且 `_find_span` 在 `idx < 0` 时**先于**偏移比较返回 `None`，因此**未触发** `:168-174` 的偏移一致性分支 |
| **link 层 span 校验未触发** | `_check_link_span` 调用 **0 次**。若伪造发生在 `links[].supporting_evidence_span`（而 UE 层合法），走的是另一条路径，本样本未测 |
| **空白/标点归一化绕过未测** | `_find_span` 明确不做归一化（`:155-159` 注释），但「近似但不等」的输入未被实际喂入 |
| **空 span / 纯空白 span 未测** | `:163-164` 的 `if not span or not raw: return None` 分支未被触发 |
| **多 record 场景未测** | 单 record 样本，`for rid in record_ids` 的多记录循环只跑 1 次 |
| **自动抽取路径完全未测** | `claim_extractor.py` 不存在，本测试只覆盖**人工模式**。T3 验收① 的主要对象是自动抽取产出的 span，本轮**完全未触及** |
| **bundle 级 fail-closed 未验证** | 本次是条目级拒绝（V-10），bundle 仍返回。下游是否检查 `has_rejections` **不在本测试范围** |

### 14.3 结论定位

> 本报告只能支持一个有限结论：**在人工模式下，`evidences[0].span` 与原文完全无关时，该证据会被 V-1 拒绝、不会入图、也不会产生任何 link；拒绝在证据层发生，不依赖 link 层兜底。**
>
> **不能**支持「T3 验收① 已通过」「所有伪造 span 都会被拒绝」「自动抽取路径已验证」「bundle 级 fail-closed 已验证」。

---

## 15. 交付文件

| 文件 | 位置 | 字节 | SHA256 |
|---|---|---|---|
| 负向副本 `bbc_var_20261109_manual_v4_negative_span.json` | `D:\tmp\bbc_v4_negative_span\` | 2,773 | `9e4c91f4c20b1c790f159a815902d30fbd07da8661d3bf3685d29be8a1dd314d` |
| `make_negative.py` | 同上 | 5,795 | `46cd6a3ca6e52ca7a900478d821042f9eb5de77399079ea4601ca27f5440f044` |
| `make_negative_result.json` | 同上 | 1,441 | `4c314f05ca55ebe2ffe5d9e31a8271cf2e16bbbc16f95c2b408e4c7a2c746863` |
| `negative_run.py` | 同上 | 11,342 | `141bd1d03ac8cabf1e3691a379b205b5c8d49d8f46aace6800dde4aa89fe1794` |
| `negative_run_result.json` | 同上 | 6,634 | `d9c6f35bb3608019b0b0b749dfd0061fa36b3985e571b8f934a30a00cf952fa7` |
| 本报告 | `…\manual_first_sample\` | 19,132（生成时）/ 348 行 | 见交付回执（本表填写后报告自身哈希会变化，以回执为准） |

**报告位置说明**：负向副本与脚本严格留在仓库外临时目录；本报告与前三份 BBC 报告并列存放于 `tools/topic_verifier/output/manual_first_sample/`（该目录被 `.gitignore:247` 忽略，不进入版本控制），便于与 v1~v4 样本对照审阅。

---

## 16. 收尾声明

本轮完成：只读代码路径确认 → 仓库外负向副本（仅 1 字段差异）→ **一次**受控负向加载 → 本报告。

本轮**未**：修改源码/测试/配置/门禁/现有样本、覆盖 v1~v4、发送 HTTP、调用模型或外部 API、发送 Telegram、执行 T3 流程、`git add`/`commit`/`push`、切换分支、访问生产目录。

**本报告不构成 T3 启动授权，不构成 T3 验收① 通过结论。**

报告结束。等待负责人审查。
