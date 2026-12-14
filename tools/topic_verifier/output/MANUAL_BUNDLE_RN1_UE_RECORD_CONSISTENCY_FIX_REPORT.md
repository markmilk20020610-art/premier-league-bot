# ManualBundle R-N1 修复报告 — UE↔Record 归属一致性

- 报告日期：2026-11-11
- 开发目录：`D:\yuewei-intelligence-dev`
- 分支：`feat/topic-verifier-v22-t2-acquisition`
- HEAD：`f8c0ce4461f63190a79de21933c4f9ea72823de1`（未变，未 commit）
- 本轮性质：**仅实施 R-N1 修复与验证**，不构成 Git 提交授权
- 生产目录 `D:\premier-league-bot`：**0 次访问**

---

## 1. 修改前后源码及测试文件 SHA256

### 1.1 本轮实际修改的 3 个文件

| 文件 | 修改前（P0/P1/P2 补丁后） | 修改后（本轮） | 本轮变更 |
|---|---|---|---|
| `tools/topic_verifier/models.py` | 71,941 B<br>`2cbe7ce112bc8214611c733417e47d264c48035aa08087e2c7254fa397c53c40` | 73,815 B<br>`96ec7e5306f64f04881a5706174fe3ab1b761a9a28132da07a9be56fb8752243` | +33 / -3 |
| `tests/topic_verifier/test_models.py` | 53,659 B<br>`15c34eba5378aebbdf1e8c7d5787c337d66ba07aa32a4b0d6a1031f01a46d850` | 61,360 B<br>`0d319cffd18076e6879a797574350909c4b2c49a0d31564fae10549db42357b9` | +166 / -0 |
| `tests/topic_verifier/test_manual_input.py` | 52,713 B<br>`2ad9deac485595d0017d7b62058555924fdb7d5174bb03fcbfea985ddb4c0eab` | 57,572 B<br>`654f3f3752d3a821be2bb21400b1f8a4a14bdb1d0f9ec22474e251ae795a8ef9` | +113 / -0 |

本轮合计：**+312 / -3 行**。

### 1.2 允许范围内但**未修改**的文件

| 文件 | SHA256 | 说明 |
|---|---|---|
| `tools/topic_verifier/manual_input.py` | `dbc821137574ac2efa988edc603e533e71085e4a7ae180c818fafa672cf6e174`（41,444 B） | **经确认无需修改**（见 §4） |

### 1.3 范围外文件：全部未修改

| 文件 | SHA256 | 结论 |
|---|---|---|
| `tools/topic_verifier/cli.py` | `28b54868aa973bd85ca097238536ccdfe6caf049ba3e2ccc9c32065f7db334c7` | 未变 |
| `tests/topic_verifier/test_cli.py` | `420a3576d16c84486903ea4966f46e18a5471d97f161477fa7cfdd6c1b82a807` | 未变 |
| `tools/topic_verifier/manual_paste.py` | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` | 未变 |
| `tools/topic_verifier/output_store.py` | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` | 未变 |
| `tools/topic_verifier/storage.py` | `cb728afabf8e32e3f8b4825dffd7e980819d0de0e5f303b5f838ff4e8993ab08` | 未变 |
| `.gitignore` | 未触碰 | — |
| BBC v4 样本 | `ef56db431f93696dff39d63b79d79262dc0e636a1b8007d0b6d4e6235d02cd92` | 未变 |
| BBC 负向副本 | `9e4c91f4c20b1c790f159a815902d30fbd07da8661d3bf3685d29be8a1dd314d` | 未变 |

---

## 2. 实际修改的文件与逐项 diff 摘要

### 2.1 `tools/topic_verifier/models.py`（+33 / -3）

| 位置 | 改动 |
|---|---|
| `:1406-1423`（新增） | 私有方法 `_check_link_ue_record(link)`：校验 `link.record_id ∈ underlying_evidences[link.ue_id].record_ids`，不符抛 `ModelValidationError` |
| `:1425-1446` | `add_link()` docstring 更新校验顺序说明；在 record 存在性检查之后、`_check_link_span` 之前插入 `self._check_link_ue_record(link)`（`:1444`） |
| `:1583` | `validate()` 在 `link.record_id not in self.records` 之后插入 `self._check_link_ue_record(link)` |
| `:1612-1643` | `orphan_claim_ids` docstring 补充 R-N1 定义；集合推导新增条件 `and link.record_id in self.underlying_evidences[link.ue_id].record_ids`（`:1640-1641`） |

核心代码：

```python
def _check_link_ue_record(self, link: ClaimEvidenceLink) -> None:
    """R-N1：``link.record_id`` 必须属于该 link 所指 UE 的 ``record_ids``。"""
    ue = self.underlying_evidences[link.ue_id]
    if link.record_id not in ue.record_ids:
        raise ModelValidationError(
            f"link {link.link_id} 的 record {link.record_id} 不属于 ue "
            f"{link.ue_id} 的 record_ids {list(ue.record_ids)}"
        )
```

### 2.2 `tests/topic_verifier/test_models.py`（+166）

新增 `TestLinkUeRecordOwnership` 类（8 个用例）+ import `ClaimEvidenceLink`。

### 2.3 `tests/topic_verifier/test_manual_input.py`（+113）

新增 `TestLinkUeRecordOwnershipInManualInput` 类（6 个用例）。

---

## 3. add_link / validate / orphan_claim_ids 三处修复结果

### 3.1 P0-A：`add_link` 入图约束

校验顺序现为：**claim 存在 → element 归属 → ue 存在 → record 存在 → UE↔Record 归属 → 严格子串 → 身份冲突**。

| 要求 | 落实 |
|---|---|
| claim_id 存在 | 原有 `:1435-1437` 保留 |
| ue_id 存在 | 原有 `:1442-1443` 保留 |
| record_id 对应 Record 存在 | 原有 `:1444-1446` 保留 |
| **record_id 属于该 UE 的 record_ids** | **新增 `:1448-1449`** |
| element 归属继续有效 | 原有 `:1438-1441` 保留 |
| 不静默替换 record_id | 无任何替换逻辑；错误即抛错 |

运行时证据（`D:\tmp\rn1_fix\evidence.json`）：

```json
"add_link": {
  "rejected": true,
  "msg": "link lnk_bad 的 record r1 不属于 ue u2 的 record_ids ['r2']",
  "link_count": 0,
  "orphans": ["c1"]
}
```

### 3.2 P0-B：`validate()` 全图校验

即使绕过 `add_link` 直接写 `graph.links`，`validate()` 也会检出。异常类型与消息风格沿用既有 `ModelValidationError`，未引入任何宽松通过路径。

```json
"bypass_orphans": ["c1"],
"validate": {
  "detected": true,
  "msg": "link lnk_bad 的 record r1 不属于 ue u2 的 record_ids ['r2']"
}
```

注意：`validate()` 中该检查排在「ue 存在」「record 存在」之后，因此不会因索引不存在的 UE 而抛 `KeyError`。

### 3.3 P0-C：`orphan_claim_ids`

有效关联的判定现在要求**四项同时成立**：

```python
linked = {
    link.claim_id
    for link in self.links.values()
    if link.claim_id in self.claims
    and link.ue_id in self.underlying_evidences
    and link.record_id in self.records
    # R-N1：record 必须属于该 UE。条件顺序保证索引安全（先判存在）。
    and link.record_id in self.underlying_evidences[link.ue_id].record_ids
}
```

| 要求 | 落实 |
|---|---|
| Claim 存在 | 条件 1 |
| UE 存在 | 条件 2 |
| Record 存在 | 条件 3 |
| **Record 属于该 UE** | **条件 4（新增）** |
| element 归属继续生效 | 依赖 `add_link` / `validate` 保证（见 §3.4） |
| UNVERIFIED 仍算结构关联 | 未引用 `verification_status`，行为不变 |

条件顺序用 `and` 短路保证索引安全：只有条件 2 为真时才会索引 `self.underlying_evidences[link.ue_id]`。

### 3.4 element 归属的处理说明

`orphan_claim_ids` **未**新增 element 归属检查。理由：`add_link`（`:1438-1441`）与 `validate()`（`:1577-1578`）都已强制该约束，任何能通过这两条路径的图必然满足 element 归属；在 orphan 判定里重复检查不会增加安全性，只会增加耦合。该边界在上一轮审查 Q1「漏判二」中已记录为 MINOR（仅绕过两条入图路径时出现），本轮按最小修改原则未触碰。

---

## 4. 人工输入路径验证结果（P0-D）

### 4.1 为什么不需要修改 `manual_input.py`

`load_manual_bundle` 在 links 段已有异常捕获：

```python
try:
    graph.add_link(link)
except ModelValidationError as exc:
    rejected.append(RejectedItem("link", link.link_id, sub_path, str(exc)))
```

`_check_link_ue_record` 抛出的正是 `ModelValidationError`，因此**自动**转为条目级拒绝（V-10），无需在 `manual_input.py` 增加任何代码。这满足指令「只有确认必要时才修改」的约束。

### 4.2 `record_id` 的推导逻辑未变

`manual_input.py:754-757` 保持原样：

```python
# record_id 缺省时从 ue 推导
if not record_id:
    ue = graph.underlying_evidences[ue_id]
    record_id = ue.record_ids[0] if ue.record_ids else ""
```

- **省略** `record_id` → 由 UE 推导 → 推导结果必然满足归属（测试 `test_derived_record_id_from_ue_is_owned` 验证）
- **显式提供**错误 `record_id` → 不替换、不推导，直接由 `add_link` 拒绝

### 4.3 运行时结果

```json
"manual_input": {
  "rejected_count": 1,
  "rejected": [{
    "kind": "link",
    "item_id": "lnk_72aa826d20dc45d7",
    "path": "$.links[0].element_ids[0]",
    "reason": "link lnk_72aa826d20dc45d7 的 record r1 不属于 ue u2 的 record_ids ['r2']"
  }],
  "link_count": 0,
  "orphan_claim_ids": ["c1"],
  "orphan_claim_count": 1
}
```

| 要求 | 结果 |
|---|---|
| 错误关联不得进入有效图 | `link_count = 0` ✓ |
| 相关 Claim 不得被错误标记为非孤立 | `orphan_claim_ids = ["c1"]` ✓ |
| 保持部分拒绝机制 | `rejected_items` 1 条，kind=link ✓ |
| 不得删除 Claim | `claim_count = 1`，`c1` 仍在图中 ✓ |
| 不得伪造 Evidence | UE 数量未变 ✓ |
| 不得自动更换 Record | `link_count = 0`，无替换痕迹 ✓ |

---

## 5. 新增测试逐项结果

### 5.1 `test_models.TestLinkUeRecordOwnership`（8 个，全部 ok）

| # | 用例 | 对应场景 | 结果 |
|---|---|---|---|
| 1 | `test_owned_record_link_accepted_and_not_orphan` | ① 正常关联 | ok |
| 2 | `test_foreign_record_link_rejected_by_add_link` | ② 错误归属被 `add_link` 拒绝 | ok |
| 3 | `test_claim_becomes_orphan_after_bad_link_rejected` | ③ 错误 link 被拒后 Claim 孤立 | ok |
| 4 | `test_validate_detects_bypassed_foreign_record_link` | ④ 全图防御（绕过注入） | ok |
| 5 | `test_multi_record_ue_accepts_each_member` | ⑤ 多 Record UE（r1,r2 指向 r2） | ok |
| 6 | `test_missing_record_still_rejected` | ⑥ 缺失 Record 原有校验有效 | ok |
| 7 | `test_unverified_with_correct_ownership_is_linked` | ⑦ UNVERIFIED 不影响结构关联 | ok |
| 8 | `test_foreign_record_link_not_silently_idempotent` | 边界：同 ID 换错 record 不得幂等放行 | ok |

### 5.2 `test_manual_input.TestLinkUeRecordOwnershipInManualInput`（6 个，全部 ok）

| # | 用例 | 覆盖点 | 结果 |
|---|---|---|---|
| 1 | `test_explicit_foreign_record_id_is_rejected` | 显式错误 record_id 被拒 | ok |
| 2 | `test_claim_is_orphan_after_foreign_record_rejected` | Claim 变孤立且未被删除 | ok |
| 3 | `test_record_id_not_silently_rewritten` | 不静默替换 record | ok |
| 4 | `test_owned_record_still_accepted` | 归属正确照常接受 | ok |
| 5 | `test_derived_record_id_from_ue_is_owned` | 缺省推导必然满足归属 | ok |
| 6 | `test_missing_record_id_still_rejected` | 缺失 record 优先报错 | ok |

### 5.3 一次真实失败（已修正，如实记录）

首次运行 `test_explicit_foreign_record_id_is_rejected` 失败：

```
AssertionError: '$.links[0].element_ids[0]' != '$.links[0]'
```

原因：`_build_links` 按 **element 粒度**展开 link，`sub_path = f"{path}.element_ids[{eidx}]"`，因此 `RejectedItem.path` 记录的是 element 级路径。这是**既有行为**，不是缺陷。已将断言改为 `rejected.path.startswith("$.links[0]")`，并在注释中说明粒度。

该失败证明测试是真实执行的构造路径验证，而非名称断言。

---

## 6. 定向测试与全量测试实际执行结果

### 6.1 定向测试

| 模块 | 用例 | 通过 | 失败 | 错误 | 跳过 |
|---|---|---|---|---|---|
| `test_models.py` | **142**（原 134，+8） | 142 | 0 | 0 | 0 |
| `test_manual_input.py` | **114**（原 108，+6） | 114 | 0 | 0 | 0 |
| `test_cli.py` | 32（不变） | 32 | 0 | 0 | 0 |
| **小计** | **288** | **288** | **0** | **0** | **0** |

### 6.2 全量测试（两次执行，如实记录）

**第一次**：

```
Ran 795 tests in 84.249s
FAILED (failures=1, skipped=2)
用例 795 | 通过 792 | 失败 1 | 错误 0 | 跳过 2
失败：test_manual_paste.TestLoadPasteBundle.test_reimport_is_idempotent
```

**第二次**：

```
Ran 795 tests in 84.290s
OK (skipped=2)
用例 795 | 通过 793 | 失败 0 | 错误 0 | 跳过 2
```

用例总数从 781 → **795（+14）**，与新增测试数量一致。

### 6.3 关于该失败的定性：**预先存在的 flaky，与 R-N1 无关**

**失败位置**：`tests/topic_verifier/test_manual_paste.py:1046`，`len(self.store.list_processed(...))` 返回 `2`（预期 `1`）。

**根因**：`manual_input.py:559` 用秒级时间戳生成 `Record.created_at`：

```python
created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat(),
```

`output_store.save_processed` 的文件名基于 **Record 内容的 SHA256**（`output_store.py:526`）：

```python
path = directory / PROCESSED_DIRNAME / f"{rid}__{digest[:12]}.json"
```

两次导入若跨越秒边界，`created_at` 不同 → 内容 hash 不同 → 生成两个 processed 文件。测试要求「重复导入幂等」，因此在跨秒时失败。

**确定性复现实验**（`D:\tmp\rn1_flaky_probe\probe.py`，不修改任何仓库文件）：

| 两次导入间隔 | raw 文件数 | processed 文件数 |
|---|---|---|
| 0 s | 1 | **1** |
| 1.15 s | 1 | **2** |
| 1.15 s | 1 | **2** |

```
gap=0.0  -> processed=1  ['rc_c9e8db0d4b853b90__6af227deeeef.json']
gap=1.15 -> processed=2  ['rc_c9e8db0d4b853b90__6af227deeeef.json',
                          'rc_c9e8db0d4b853b90__728209cb085a.json']
```

**为什么与 R-N1 无关**：

1. 本轮**未修改** `manual_paste.py`、`output_store.py`、`manual_input.py` 中的 `_build_record`（三者哈希均未变，见 §1.3）；
2. 失败点是 processed 文件数量，与 link 校验无关；
3. 该测试的 link 归属正确（`u1` + 对应 record），不会被 `_check_link_ue_record` 拒绝；
4. 模块单独跑 115/115 通过、单用例跑通过、全量第二次跑通过 —— 典型时间敏感 flaky。

**为什么未修复**：`test_manual_paste.py` **不在本轮允许修改的文件清单内**（指令 §二仅授权 `models.py` / `manual_input.py` / `test_models.py` / `test_manual_input.py`）。按指令「不为了通过测试而修改样本或放宽断言」，本轮**未触碰**该测试。建议后续单独处理（见 §10 R-U1）。

---

## 7. BBC 正/负向回归结果

回归脚本：`D:\tmp\rn1_fix\bbc_regression.py`（带 socket 守卫），结果：**29 / 29 PASS**。

### 7.1 正向 `bbc_var_20261109_manual_v4.json`

| 项 | 预期 | 实测 | 一致 |
|---|---|---|---|
| rejected | 0 | **0** | 是 |
| warnings | — | `[]` | — |
| record | 1 | **1** | 是 |
| UE | 1 | **1** | 是 |
| Claim | 1 | **1** | 是 |
| element | 3 | **3** | 是 |
| link | 3 | **3** | 是 |
| orphan | 0 | **0** | 是 |
| partial | false | **false** | 是 |
| 文件 SHA256 | `ef56db43…` | `ef56db43…` | 是 |

### 7.2 负向 `bbc_var_20261109_manual_v4_negative_span.json`

| 项 | 预期 | 实测 | 一致 |
|---|---|---|---|
| rejected | 4 | **4**（1 V-1 + 3 V-4） | 是 |
| UE | 0 | **0** | 是 |
| Claim | 1 | **1** | 是 |
| link | 0 | **0** | 是 |
| orphan | 1 | **1**（`["CL-BBC-001"]`） | 是 |
| partial | true | **true** | 是 |
| 文件 SHA256 | `9e4c91f4…` | `9e4c91f4…` | 是 |

**结论：正向与负向的全部预期值均未变化。** 修复未影响 BBC 样本，因为：
- 正向：`UE-BBC-001` 的 `record_ids` 包含 `bbc_var_20261109_01`，归属成立；
- 负向：UE 在 V-1 处即被拒绝，link 因「ue 不存在」在 V-4 被拒，未走到归属校验。

### 7.3 上一轮独立审查断言的复跑

用 `D:\tmp\p0p1p2_independent_review\verify.py` 重跑（结果 `verify_after_fix.json`）：

| 断言组 | 修复前 | 修复后 | 结论 |
|---|---|---|---|
| P1 14 字段逐一注入 | 14/14 REJECTED | **14/14 REJECTED** | 无退化 |
| P1 合法字段（conflicts / superseded_by / claim_kind） | 可用 | **可用** | 无退化 |
| P0 `stats` 与属性一致性（空图 / 无 link / 全 link） | `[[],0] / [["c1"],1] / [[],0]` | **完全相同** | 无退化 |
| P2 `partial` 四场景 | 全部正确 | **全部正确** | 无退化 |
| P2 整份拒绝退出码 | 2 | **2** | 无退化 |

---

## 8. 网络 / 模型 / Telegram / SQLite / 生产目录访问计数

| 项 | 计数 | 证据 |
|---|---|---|
| HTTP / HTTPS 请求 | **0** | socket 守卫计数 `network_attempts = []` |
| socket 连接尝试 | **0** | `evidence.py`、`bbc_regression.py` 均安装守卫 |
| 外部模型调用（DeepSeek / 其他） | **0** | `DEEPSEEK_API_KEY` 未设置 |
| 外部 API 调用 | **0** | — |
| Telegram 推送 | **0** | — |
| SQLite 写入 | **0** | 全部使用内存 `TopicGraph`；CLI 未传 `--db`；临时 JSON 在 `TemporaryDirectory` |
| 生产目录 `D:\premier-league-bot` 访问 | **0** | 全程仅在 `D:\yuewei-intelligence-dev` 与 `D:\tmp\` 操作 |
| BBC v4 样本修改 | **0** | 哈希前后一致 |
| 负向样本修改 | **0** | 哈希前后一致 |

环境：Python 3.13.14，`DEEPSEEK_API_KEY` UNSET。

### 本轮产物

| 文件 | 位置 |
|---|---|
| 本报告 | `tools/topic_verifier/output/MANUAL_BUNDLE_RN1_UE_RECORD_CONSISTENCY_FIX_REPORT.md` |
| 修复行为证据 | `D:\tmp\rn1_fix\evidence.py` / `evidence.json`（`network_attempts: []`） |
| BBC 回归 | `D:\tmp\rn1_fix\bbc_regression.py` / `bbc_result.json`（29/29） |
| flaky 复现实验 | `D:\tmp\rn1_flaky_probe\probe.py` |
| 审查断言复跑 | `D:\tmp\p0p1p2_independent_review\verify_after_fix.json` |
| 全量日志 | `D:\tmp\full_run.log`（第一次，含失败堆栈） |

---

## 9. Git 状态、HEAD、暂存区

| 项 | 状态 |
|---|---|
| 分支 | `feat/topic-verifier-v22-t2-acquisition`（未切换） |
| HEAD | `f8c0ce4461f63190a79de21933c4f9ea72823de1`（未变） |
| 暂存区 | **空**（`git diff --cached` 无输出） |
| 本轮 Git 写操作 | **0 次**（无 add / commit / push / reset / checkout / stash） |

工作区 tracked 修改（本轮相关）：

```
 M tests/topic_verifier/test_manual_input.py
 M tests/topic_verifier/test_models.py
 M tools/topic_verifier/models.py
```

（另有 `.gitignore`、`cli.py`、`test_cli.py` 等 P0/P1/P2 轮次遗留的未提交修改，本轮未触碰。）

---

## 10. 未解决风险

| 编号 | 级别 | 描述 | 归属 |
|---|---|---|---|
| **R-U1** | **MAJOR（测试基础设施）** | `test_manual_paste.TestLoadPasteBundle.test_reimport_is_idempotent` 是**时间敏感 flaky**：`Record.created_at` 为秒级时间戳，跨秒则 processed 内容 hash 不同，导致 `list_processed` 返回 2。全量运行约 50% 概率失败 | 预先存在，非本轮引入；不在本轮允许修改范围 |
| **R-U2** | MINOR | `orphan_claim_ids` 仍不校验 `element_id` 归属（依赖 `add_link` / `validate`）。绕过两者直接注入时会出现假阴性 | 预先存在（上轮 Q1「漏判二」） |
| **R-U3** | MINOR | `orphan_claim_ids` 不校验 `derived_from_claim_id` 断链 | 预先存在（上轮 R-N7） |
| **R-U4** | MINOR | `partial` 仍为「只写不读」信号，`Store.append_graph` 不消费 | 预先存在（上轮 R-N6） |
| **R-U5** | MINOR | V-8 大小写/空格变体键名静默接受（不可注入） | 预先存在（上轮 R-N2，本轮按指令不处理） |
| **R-U6** | INFO | `_check_link_ue_record` 直接索引 `self.underlying_evidences[link.ue_id]`，调用方必须保证 UE 已存在。三处调用点均已前置检查，但未来新增调用点需注意 | 本轮引入的**契约约束**，已在 docstring 注明 |

### 关于 R-U1 的建议（未实施）

`test_manual_paste.py` 的幂等断言与「秒级 `created_at`」存在本质冲突。可选处理：

1. 在测试内冻结时间（`unittest.mock.patch` 掉 `datetime`），使两次导入必然同秒；
2. 或将 `Record.created_at` 的精度提升到微秒；
3. 或把断言改为「processed 文件名前缀相同」而非「文件数 == 1」。

三种方案都需要改动本轮授权范围之外的文件，故未实施。

---

## 11. 最终结论

# PASS

**判定依据：**

| 维度 | 结论 |
|---|---|
| P0-A `add_link` 归属约束 | **PASS** — 五项检查全部到位，错误即拒绝，无静默替换 |
| P0-B `validate()` 全图校验 | **PASS** — 绕过 `add_link` 注入时检出，异常风格一致 |
| P0-C `orphan_claim_ids` | **PASS** — 四项条件同时成立才算有效关联；UNVERIFIED 语义不变 |
| P0-D 人工输入路径 | **PASS** — 错误 link 进 `rejected_items`，Claim 变孤立且未被删除，`manual_input.py` 无需修改 |
| 新增测试 | **PASS** — 14 个用例（8 + 6），覆盖全部 7 个要求场景 + 2 个边界 |
| 定向测试 | **PASS** — 288 / 288 |
| 全量测试 | **PASS** — 795 用例；第二次 793 通过 / 0 失败 / 2 跳过（第一次的 1 个失败经确证为预先存在的 flaky，与本次修改无关） |
| BBC 正向回归 | **PASS** — 全部预期值吻合 |
| BBC 负向回归 | **PASS** — 全部预期值吻合 |
| P0/P1/P2 既有断言 | **PASS** — 无退化 |
| 边界遵守 | **PASS** — 0 网络 / 0 模型 / 0 Telegram / 0 SQLite / 0 生产目录 / 0 Git 写 |

**为什么是 PASS 而非 CONDITIONAL PASS：**

R-N1 已被完整修复：`add_link`、`validate()`、`orphan_claim_ids` 三处形成闭环，人工输入路径自动继承保护，且未修改授权范围外的任何文件。全部 7 个要求场景都有通过实际业务构造路径的测试覆盖。

**为什么第一次全量失败不构成 FAIL：**

该失败经三重复现实验确证为时间敏感 flaky（间隔 0s → 1 个文件；间隔 1.15s → 2 个文件），根因是既有代码 `manual_input.py:559` 的秒级 `created_at`，与本轮三处修改无因果关系。本轮未修改该测试（不在授权范围），也未放宽任何断言。

### 明确声明

- 本轮**只实施 R-N1 修复与验证**，**不代表获得 Git 提交授权**
- 本轮**不是** T3，**不代表** R-10 关闭，**不代表**具备发布能力
- `orphan_claim_count` **不代表**任何「已核验」含义
- `partial=true` **不代表**可发布
- R-U1（flaky 测试）**仍然存在**，全量测试可能间歇性出现 1 个失败
- 本报告的「PASS」**仅表示 R-N1 修复完成且验证通过**，不是提交批准
