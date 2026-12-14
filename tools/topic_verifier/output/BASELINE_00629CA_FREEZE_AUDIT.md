# 基线冻结审查报告｜00629CA

**项目**：越位情报局｜Football Intelligence OS
**任务**：00629ca 基线冻结与交接核验（READ-ONLY）
**报告类型**：独立只读审查，非开发轮次

---

## 1. 审查时间

| 项目 | 值 |
|---|---|
| 审查开始 | 2026-11-11 15:24:02 +0800 |
| 审查结束 | 2026-11-11 15:25:41 +0800 |
| 时区 | GMT+8（Asia/Shanghai） |
| 执行环境 | Python 3.13.14；`DEEPSEEK_API_KEY` UNSET；`TV_INCLUDE_NETWORK` UNSET |

---

## 2. 仓库路径及分支

```
$ pwd
/d/yuewei-intelligence-dev

$ git rev-parse --show-toplevel
D:/yuewei-intelligence-dev
```

| 项目 | 值 | 要求 | 判定 |
|---|---|---|---|
| 工作目录 | `D:\yuewei-intelligence-dev` | `D:\yuewei-intelligence-dev` | ✅ |
| Git 仓库根 | `D:/yuewei-intelligence-dev` | 同上（目录即仓库根，非子模块） | ✅ |
| 当前分支 | `feat/topic-verifier-v22-t2-acquisition` | `feat/topic-verifier-v22-t2-acquisition` | ✅ |
| 生产目录访问 | 未访问 | 禁止访问 | ✅ |

---

## 3. 完整 HEAD 与父提交 hash

```
$ git rev-parse HEAD
00629cab73325ec8ba44bb27e6d07d7e51298eab

$ git rev-parse HEAD^
f8c0ce4461f63190a79de21933c4f9ea72823de1
```

| 项目 | 实际值 | 要求值 | 判定 |
|---|---|---|---|
| **HEAD（完整 40 位）** | `00629cab73325ec8ba44bb27e6d07d7e51298eab` | `00629cab73325ec8ba44bb27e6d07d7e51298eab` | ✅ **严格相等** |
| **父提交（完整 40 位）** | `f8c0ce4461f63190a79de21933c4f9ea72823de1` | `f8c0ce4461f63190a79de21933c4f9ea72823de1` | ✅ **严格相等** |
| 提交对象类型 | `commit` | `commit` | ✅ |
| 提交信息（subject） | `fix(topic-verifier): enforce evidence record ownership` | 同 | ✅ 逐字符一致 |
| AuthorDate | `Wed Nov 11 14:59:44 2026 +0800` | 与提交报告一致 | ✅ |
| CommitDate | `Wed Nov 11 14:59:44 2026 +0800` | 与提交报告一致 | ✅ |
| 作者/提交者 | `markmilk20020610-art <markmilk20020610@gmail.com>` | — | 记录 |

> **说明**：本项按要求核对完整 40 位 hash，未使用短 hash 判断。

### 3.1 线性续接与 merge commit 检查

```
$ git rev-list --parents -n 1 HEAD
00629cab73325ec8ba44bb27e6d07d7e51298eab f8c0ce4461f63190a79de21933c4f9ea72823de1
```

**只有 1 个父提交** → `00629ca` 是普通提交（非 merge commit），且**直接续接**在原基线 `f8c0ce44` 之上。

```
$ git log --oneline -3
00629ca fix(topic-verifier): enforce evidence record ownership
f8c0ce4 chore(topic-verifier): checkpoint accepted T1 baseline
3db1c94 Auto-update state.json [skip ci]
```

`f8c0ce4..HEAD` 区间内**只有 `00629ca` 一个提交**，无额外提交插入、无 merge。

> **关于 `git log --merges` 的输出**：仓库历史中确实存在 merge commit（`d7e03d0`、`83972cc`、`a9d7701` 等），但全部位于 `f8c0ce4` 之前的远端同步历史中，**不属于 `f8c0ce4..HEAD` 区间**，与本轮基线无关。

### 3.2 reflog 检查

```
00629ca HEAD@{0}: commit: fix(topic-verifier): enforce evidence record ownership
f8c0ce4 HEAD@{1}: checkout: moving from feat/topic-verifier-v22-t1 to feat/topic-verifier-v22-t2-acquisition
f8c0ce4 HEAD@{2}: commit: chore(topic-verifier): checkpoint accepted T1 baseline
3db1c94 HEAD@{3}: checkout: moving from feat/v1.0-review-privacy to feat/topic-verifier-v22-t1
ddadd13 HEAD@{4}: commit: fix(security): fail closed on malformed review state
66a68fb HEAD@{5}: commit: fix: fail-closed review auto-exit and state merge privacy guard
b2c005a HEAD@{6}: commit: fix: prevent declined review stub from being redelivered
ee9ed0e HEAD@{7}: commit: fix(review): 审核退出复用 stub 公开键 + 崩溃恢复回归 + 修复夹具时间炸弹
afcd8b6 HEAD@{8}: commit: fix(review): 修复自动退出审核调用链（生产路径三层断裂）
73e4ffb HEAD@{9}: reset: moving to HEAD
```

| 检查点 | 判定 |
|---|---|
| `HEAD@{0}` 是否为本轮提交 | ✅ `commit: fix(topic-verifier): enforce evidence record ownership` |
| `HEAD@{0}` 之后是否有额外操作 | ✅ 无（`HEAD@{0}` 即最新） |
| `HEAD@{1}` 是否为建分支时的 checkout | ✅ 是 |
| 是否存在 push / fetch / pull 记录 | ✅ **无** |
| 是否存在 merge / rebase 记录 | ✅ **无** |
| 是否存在 reset 记录 | ⚠️ `HEAD@{9}` 有 `reset: moving to HEAD`，但目标为 `73e4ffb`，属**本轮之前的历史操作**，与本基线无关 |
| 是否存在 amend 记录 | ✅ 无（reflog 无 `commit (amend)` 条目） |

**结论：reflog 无与本轮提交不符的额外操作记录。**

---

## 4. 六个提交文件 SHA256 对照表

### 4.1 提交文件清单

```
$ git show --format= --name-status HEAD
M	tests/topic_verifier/test_cli.py
M	tests/topic_verifier/test_manual_input.py
M	tests/topic_verifier/test_models.py
M	tools/topic_verifier/cli.py
M	tools/topic_verifier/manual_input.py
M	tools/topic_verifier/models.py
```

**6 个文件，全部为 `M`（修改），无新增、无删除。**

### 4.2 提交统计

```
$ git show --format= --shortstat HEAD
 6 files changed, 787 insertions(+), 9 deletions(-)
```

与要求值 **完全一致**。

逐文件 numstat：

| 文件 | + | − |
|---|---|---|
| `tests/topic_verifier/test_cli.py` | 124 | 0 |
| `tests/topic_verifier/test_manual_input.py` | 216 | 2 |
| `tests/topic_verifier/test_models.py` | 316 | 0 |
| `tools/topic_verifier/cli.py` | 32 | 3 |
| `tools/topic_verifier/manual_input.py` | 33 | 1 |
| `tools/topic_verifier/models.py` | 66 | 3 |
| **合计** | **787** | **9** |

交叉验算：124+216+316+32+33+66 = **787** ✅；0+2+0+3+1+3 = **9** ✅

### 4.3 SHA256 对照（从 HEAD 提取，非工作区）

| # | 文件 | 提交内字节 | 提交内 SHA256 | 报告记录值 | 判定 |
|---|---|---|---|---|---|
| 1 | `tools/topic_verifier/models.py` | 73,815 | `96ec7e5306f64f04881a5706174fe3ab1b761a9a28132da07a9be56fb8752243` | `96ec7e53…` | ✅ **OK** |
| 2 | `tools/topic_verifier/manual_input.py` | 41,444 | `dbc821137574ac2efa988edc603e533e71085e4a7ae180c818fafa672cf6e174` | `dbc82113…` | ✅ **OK** |
| 3 | `tools/topic_verifier/cli.py` | 8,182 | `28b54868aa973bd85ca097238536ccdfe6caf049ba3e2ccc9c32065f7db334c7` | `28b54868…` | ✅ **OK** |
| 4 | `tests/topic_verifier/test_models.py` | 61,360 | `0d319cffd18076e6879a797574350909c4b2c49a0d31564fae10549db42357b9` | `0d319cff…` | ✅ **OK** |
| 5 | `tests/topic_verifier/test_manual_input.py` | 57,572 | `654f3f3752d3a821be2bb21400b1f8a4a14bdb1d0f9ec22474e251ae795a8ef9` | `654f3f37…` | ✅ **OK** |
| 6 | `tests/topic_verifier/test_cli.py` | 17,654 | `420a3576d16c84486903ea4966f46e18a5471d97f161477fa7cfdd6c1b82a807` | `420a3576…` | ✅ **OK** |

**最终判定：`COMMITTED_CONTENT_MATCHES_REVIEWED`**

六文件**全部一致**，无任何哈希不匹配，基线冻结条件成立。

> 提取方式：`git show HEAD:<path>` 直接读取提交对象内的 blob 内容，**不读工作区**，因此该结论不受工作区状态影响。

---

## 5. `.gitignore` 状态

### 5.1 当前 diff

```
$ git diff -- .gitignore
diff --git a/.gitignore b/.gitignore
index 19a1f61..e074685 100644
--- a/.gitignore
+++ b/.gitignore
@@ -241,3 +241,7 @@ run_telemetry.log

 # commit_state.sh 拉下来的远端 state 临时副本
 .state-remote.json
+
+# topic_verifier T2 输出目录（B1-4）：运行时产物，不入库。
+# 只忽略该目录本身，不影响 tools/topic_verifier/ 下的源码与测试。
+tools/topic_verifier/output/
```

```
$ git diff --numstat -- .gitignore
4	0	.gitignore
```

### 5.2 四项确认

| # | 要求 | 证据 | 判定 |
|---|---|---|---|
| 1 | 仍只有原有 B1-4 遗留的 4 行追加 | `numstat` = `4 / 0`；diff 内容为 2 行注释 + 1 行忽略规则 + 1 行空行 | ✅ |
| 2 | 没有进入本次 commit | `git show --format= --name-status HEAD` 六条记录中无 `.gitignore` | ✅ |
| 3 | 没有被暂存 | `git diff --cached --name-only` 输出 0 行；`git status --short` 中为 ` M`（第一列空） | ✅ |
| 4 | 没有被其他操作覆盖 | 当前 SHA256 = `180776c17088e4e0fb9818292a164221252d3e67439904de57bf3577167c393c`（6,061 B），与最终审查报告记录的 `180776c1…` **完全一致** | ✅ |

**结论：`.gitignore` 状态完全符合预期，未被提交、未被暂存、未被覆盖。**

---

## 6. 25 项 untracked 清单及完整性结论

### 6.1 全量清单（含类型、大小、SHA256）

| # | 类型 | 字节 | SHA256 | 相对路径 |
|---|---|---|---|---|
| 1 | DIR | 4,834 | （目录，含 1 个文件） | `.workbuddy-ai/` |
| 2 | patch | 41,792 | `e07c0a5ce2280077573cb5c510f81af2d9faa3e5aa1964b1864cba975013c65e` | `PR1_P1_failclosed.patch` |
| 3 | patch | 12,784 | `c7e9c7aa09d2b5ac518b1a2f5bb19db252715a57784494469c1b9e28b12a9e4e` | `PR1_P1_fix.patch` |
| 4 | patch | 1,111,858 | `1fc01d34b145e26abfe1af0199a31786df5e48680573ba9e917d5d7b939cc930` | `PR1_final_full.patch` |
| 5 | patch | 33,314 | `b8a90f2060df659587b481a1290ec1d263980fc25301cd1467080f917b507f79` | `PR1_final_review.patch` |
| 6 | patch | 31,651 | `96050ecb445bd1d78b9927d2ee957fe515d1c1bd8f3ea5edc7ae2f90a0552d7b` | `PR1_round3_afcd8b6.patch` |
| 7 | patch | 23,241 | `a22a96964d1281053ae78e050add1255db416a5af1d5ad6663fc7281a20b397c` | `PR1_round4_orphan_stub_fix.patch` |
| 8 | patch | 150,476 | `c5caba2d5ecfcd5d40b83868152073e05593c8635af38b92fc47b67b877d9921` | `PR1_security_fix_625c9b6.patch` |
| 9 | patch | 150,139 | `a8e3bc2e08b692801ecaec7347a014381eb2a8bc41e422862624198eead74a66` | `PR1_security_fix_625c9b6_lf.patch` |
| 10 | md | 7,593 | `f39c4a4ee385e51076af2444e343271bea7e8fbe24e2787afda1b626d66c711f` | `PR1_security_fix_625c9b6_审查说明.md` |
| 11 | md | 21,871 | `a51387f1750c0a5440c85eb8d3a2dbb3465c0f321bf87d3d280148b9536b8906` | `docs/reports/AUDIT_V23_XHS_KEYWORDS_ANALYTICS.md` |
| 12 | md | 20,195 | `07b4e5bbc1645290db7831f6f3fc9e0c5aac0f65b74327134a2ef12956c1ecf9` | `docs/reports/B1-6_T2_T3_CLOSURE_EXECUTION_REPORT.md` |
| 13 | md | 17,992 | `114e837ec89806d2b4742da7748c1b4715917ae16367e9614fca162b66ed2f21` | `docs/reports/DESIGN_V23_XHS_DATA_STORAGE.md` |
| 14 | md | 49,206 | `b5da3459cebb9ad55715735dbba64d78ba6ea17a917f77fc4aa26e4421e1ea02` | `docs/reports/T2_EXTRACTION_BASELINE.md` |
| 15 | md | 23,171 | `af67a6e2120fb32801b6ec6f106410ecce653d0057558fb550d2bf06569616fc` | `docs/reports/T3_STARTUP_RISK_REGISTER.md` |
| 16 | md | 43,483 | `28ec5cc397243f25a773a5b0fea3acf7c7a90ad6dcb7bd9f0798b2d1c9567c99` | `docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md` |
| 17 | py | 68,618 | `3cbf678eb793030b2553c9a77e3a287eb26bba062e64f11358b72627a8fe4744` | `tests/topic_verifier/test_acquisition.py` |
| 18 | py | 31,898 | `cdec4468cb817d0645d1f3a66918cf7650b8413383c1f32cd6979500c49795e5` | `tests/topic_verifier/test_degradation.py` |
| 19 | py | 10,099 | `f19b06b1037706b8ccacd32c78a6c33412058f4a5538a3358d027d9b774bbe00` | `tests/topic_verifier/test_extraction_gate.py` |
| 20 | py | 64,221 | `a0137c3f7c8d8e0e0f9eae3646400dd9ff9fb0452c73db75d36ca0ae3154c77e` | `tests/topic_verifier/test_manual_paste.py` |
| 21 | py | 23,084 | `b44bf0db2e5c3e687615dcc4d1ee16649f8139ae56e5b4ec49dfe722d04e779f` | `tests/topic_verifier/test_publisher.py` |
| 22 | py | 46,479 | `441798c15f37ff1d312d130b983d07b2e5a189915c697618b18aa3239924bb8a` | `tools/topic_verifier/acquisition.py` |
| 23 | py | 44,259 | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` | `tools/topic_verifier/manual_paste.py` |
| 24 | py | 26,437 | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` | `tools/topic_verifier/output_store.py` |
| 25 | py | 18,135 | `7038e2ce83b16a1905b4032d9c01fe4f54071e9afb739d37048e5125a203e7e9` | `tools/topic_verifier/publisher_registry.py` |

### 6.2 与原始 25 项清单比对

| 检查 | 结果 |
|---|---|
| 实际 untracked 数量 | **25** |
| 提交报告 §6.1 记载数量 | **25** |
| 缺失（实际有、报告无） | **无** |
| 多余（报告有、实际无） | **无** |
| 清单一致性 | ✅ **完全一致** |

> 比对时已忽略 Git 对非 ASCII 文件名的引号转义（`"PR1_security_fix_625c9b6_审查说明.md"` → `PR1_security_fix_625c9b6_审查说明.md`），规范化后 25/25 逐项匹配。

### 6.3 分类计数核对

| 类别 | 预期 | 实际 | 判定 |
|---|---|---|---|
| T2 新增源码 | 4 | 4（`acquisition.py` / `manual_paste.py` / `output_store.py` / `publisher_registry.py`） | ✅ |
| 测试文件 | 5 | 5（`test_acquisition` / `test_degradation` / `test_extraction_gate` / `test_manual_paste` / `test_publisher`） | ✅ |
| 文档 | 6 | 6（`docs/reports/` 下 6 份） | ✅ |
| 历史补丁 | 8 | 8（`PR1_*.patch`） | ✅ |
| 审查说明 | 1 | 1（`PR1_security_fix_625c9b6_审查说明.md`） | ✅ |
| 工作记忆目录 | 1 | 1（`.workbuddy-ai/`，内含 `memory/2026-11-11.md`，4,834 B） | ✅ |
| **合计** | **25** | **25** | ✅ |

### 6.4 关联文件完整性（九文件口径）

| 文件 | 当前 SHA256 | 最终审查报告记录 | 判定 |
|---|---|---|---|
| `tools/topic_verifier/output_store.py` | `56287514f010330af1dd003c3b1cc0c8d449469eb9ba99de26cfb4ad4b93c908` | `56287514…` | ✅ 未变 |
| `tools/topic_verifier/manual_paste.py` | `22f8eea6dcb67f5785732022014060b020fb3e698fab6df4a042bdf12cf59dbe` | `22f8eea6…` | ✅ 未变 |
| `tools/topic_verifier/storage.py` | `cb728afabf8e32e3f8b4825dffd7e980819d0de0e5f303b5f838ff4e8993ab08` | `cb728afa…` | ✅ 与 HEAD 版本逐字节相同（`SAME`） |
| `tests/topic_verifier/test_manual_paste.py` | `a0137c3f7c8d8e0e0f9eae3646400dd9ff9fb0452c73db75d36ca0ae3154c77e` | `a0137c3f…` | ✅ 未变 |

### 6.5 完整性结论

**25 项 untracked 全部存在，路径、数量、大小、SHA256 均可与原报告对应，无丢失、无覆盖、无 NEEDS_REVIEW 项。**

按要求，未因任何文件"看起来是临时文件"而删除或移动。历史补丁（含 1.1 MB 的 `PR1_final_full.patch`）全部原样保留。

---

## 7. staged 状态

```
$ git diff --cached --name-only | wc -l
0
```

| 项目 | 结果 | 判定 |
|---|---|---|
| staged 文件数 | **0** | ✅ |
| 是否有意外新增暂存内容 | **无** | ✅ |
| `git diff --cached --stat` | 无输出 | ✅ |

**暂存区为空，与提交后状态一致，提交之后未发生任何暂存操作。**

---

## 8. 风险与门禁状态表

### 8.1 逐项状态

| 风险/门禁 | 预期状态 | 实际状态（来源） | 判定 |
|---|---|---|---|
| **T3** | 未启动 | `PREPARED — T3 NOT STARTED`（`T3_START_GATE_AND_KNOWN_LIMITATIONS.md:7,155,715,729`） | ✅ 未启动 |
| **R-10** | 未关闭 | `OPEN` / **HIGH**；R-10.8 明确"保留 OPEN 状态及其 HIGH 严重度，不得标记为 CLOSED"（`:371-382`）；§10 状态表"Supporting span 原文回溯 ⛔ 未验证（22 条，R-10 = OPEN / HIGH）" | ✅ 未关闭 |
| **R-06** | 状态不变 | `ACCEPTED`，**未关闭**（`:67`、`:579`）；关闭条件为"R-05 标记机制实现 且 驱动迁入仓库"（`:597`） | ✅ 不变 |
| **R-08** | 状态不变 | `CLOSED — PENDING OWNER CONFIRMATION`（`:69`、`:514`）；"关闭生效须负责人书面确认" | ✅ 不变 |
| **R-U1** | 未关闭 | 时间敏感 flaky，见 §8.2 | ✅ 未关闭 |
| **R-U2** | 未关闭 | `element_id` 归属不查，见 §8.3 | ✅ 未关闭 |
| **R-U5 / R-N2** | 未关闭 | V-8 变体键名，见 §8.4 | ✅ 未关闭 |
| **R-N3** | 未关闭 | 未知键无 warning，见 §8.5 | ✅ 未关闭 |
| **R-N6** | 未关闭 | `partial` 零生产消费者，见 §8.6 | ✅ 未关闭 |
| **partial 发布闸门** | 不成立 | 见 §8.7 | ✅ 不成立 |

### 8.2 R-U1：时间敏感 flaky（独立复核）

| 根因环节 | 代码位置 | 当前状态 |
|---|---|---|
| `created_at` 只精确到秒 | `manual_input.py:559` `created_at=datetime.now(TZ_CN).replace(microsecond=0).isoformat()` | ✅ 仍存在（`:499`、`:519`、`:559` 共 3 处同精度） |
| processed 文件名基于内容 hash | `output_store.py:526` `path = directory / PROCESSED_DIRNAME / f"{rid}__{digest[:12]}.json"` | ✅ 仍存在 |
| 断言 processed 数量为 1 | `test_manual_paste.py:1046-1049` | ✅ 未修改（文件 SHA256 未变） |

**状态：未关闭。** 本次 evidence record ownership 修复**未触及**该链路（`manual_paste.py` / `output_store.py` 哈希未变，`_build_record` 未改）。

### 8.3 R-U2：`element_id` 归属不查（独立复核）

`models.py:1633-1643` 的 `orphan_claim_ids` 条件集合为：

```
link.claim_id in self.claims
and link.ue_id in self.underlying_evidences
and link.record_id in self.records
and link.record_id in self.underlying_evidences[link.ue_id].record_ids
```

**只校验 claim / ue / record 与 UE↔Record 归属，不校验 `element_id` 是否属于该 claim。**

**状态：未关闭。** 生产路径不可达（`add_link:1434` 与 `validate():1575` 双重拦截），属既有设计。

### 8.4 R-U5 / R-N2：V-8 变体键名（独立复核）

`FORBIDDEN_CONCLUSION_FIELDS`（`manual_input.py:89-110`）为**精确字符串匹配**的 `frozenset`。`Level` / `LEVEL` / `level ` / `Element_Level_Summary` 等变体不被命中。

**状态：未关闭。** 已实测：四变体虽被接受，但 `Claim.level` 仍为 `None`（`_build_claim` 只读 7 个白名单键），**变体键不可注入**，属契约瑕疵而非安全漏洞。

### 8.5 R-N3：未知键无 warning

`load_manual_bundle` 对未识别的 JSON 键**不产生 warning**，拼写错误会被静默忽略。

**状态：未关闭。** 不影响拒绝语义（合法字段仍被正确解析，禁止字段仍被 V-8 拒绝）。

### 8.6 R-N6：`partial` 零生产消费者（独立复核，含一处表述精确化）

全仓 `tools/` 检索 `partial`，得到三类，**均不是 CLI `partial` 字段的消费者**：

| 出现位置 | 语义 | 是否消费者 |
|---|---|---|
| `cli.py:17,21,23,27,92,93,100,103` | CLI `partial` 字段的定义与计算（生产者） | 否（生产侧） |
| `storage.py:418,432` | SQLite **部分索引**（`partial=1`）的元数据判断 | 否（同名异义） |
| `models.py:212,342` | `FetchStatus.EXTRACT_PARTIAL`、`ProofStatus.PARTIAL` 枚举值 | 否（同名异义） |
| `acquisition.py`（9 处）、`manual_paste.py:165,1035`、`output_store.py:514` | `extract_partial` 状态字符串 | 否（同名异义） |
| `publisher_registry.py:84` | `PUBLIC_SUFFIX_COVERAGE = "partial"`（后缀表覆盖度标注） | 否（同名异义） |

**状态：未关闭。`partial` 仍无任何生产消费者。**

> **表述精确化（非阻断）**：此前报告称"全仓 `tools/` 仅 `storage.py:432` 出现 `partial`"，该表述**过于绝对**——实际还有 `models.py` 的枚举值、`acquisition.py` 的 `extract_partial` 字符串、`publisher_registry.py:84` 的覆盖度常量。**但所有这些都与 CLI `partial` 字段无关，结论"零消费者"不变。** 本项仅需在后续文档中修正措辞。

### 8.7 `Store.append_graph` 不读取 `partial`（独立复核）

`storage.py:543-560`：

```
def append_graph(self, graph: TopicGraph) -> dict[str, int]:
    try:
        graph.validate()
    except ModelValidationError as exc:
        raise StorageError(f"图校验失败，未写入任何数据：{exc}") from exc
    inserted = {table: 0 for table in _ENTITY_TABLES}
    self.last_warnings = []
    try:
        with self._conn:
            for rec in graph.records.values():
                ...
```

**只调用 `graph.validate()`，不读 `partial` / `rejected_items` / `orphan_claim_ids`。**

**结论：`partial=true` 不会阻止任何写入。`partial` 不构成发布闸门，也不构成存储闸门。**

### 8.8 是否存在错误的风险关闭声明

检索 `tools/topic_verifier/output/*.md` 与 `docs/reports/*.md` 中 `R-U1/R-U2/R-U5/R-N3/R-N6` 与 `CLOSED` 的共现：

```
（无匹配）
```

**未发现任何把上述风险标记为已关闭的声明。**

同时确认：所有相关文档一致表述"`partial` 不是发布闸门"（`MANUAL_BUNDLE_FINAL_INDEPENDENT_REVIEW.md:229,460`、`MANUAL_BUNDLE_COMMIT_REPORT.md:569`、`MANUAL_BUNDLE_P0_P1_P2_INDEPENDENT_REVIEW.md:304`、`MANUAL_BUNDLE_PARTIAL_REJECTION_SAFETY_PATCH_REPORT.md:657,681`）。

### 8.9 门禁文件冻结基线

| 文件 | 字节 | SHA256 |
|---|---|---|
| `docs/reports/T3_START_GATE_AND_KNOWN_LIMITATIONS.md` | 43,483 | `28ec5cc397243f25a773a5b0fea3acf7c7a90ad6dcb7bd9f0798b2d1c9567c99` |
| `docs/reports/T3_STARTUP_RISK_REGISTER.md` | 23,171 | `af67a6e2120fb32801b6ec6f106410ecce653d0057558fb550d2bf06569616fc` |
| `docs/reports/T2_EXTRACTION_BASELINE.md` | 49,206 | `b5da3459cebb9ad55715735dbba64d78ba6ea17a917f77fc4aa26e4421e1ea02` |
| `docs/reports/B1-6_T2_T3_CLOSURE_EXECUTION_REPORT.md` | 20,195 | `07b4e5bbc1645290db7831f6f3fc9e0c5aac0f65b74327134a2ef12956c1ecf9` |

以上哈希作为后续轮次的冻结比对基线。**本轮未修改任何门禁文件。**

### 8.10 关键边界：本次修复不得扩大解释

> **本次 evidence record ownership 修复（`00629ca`）只解决"UE↔Record 归属一致性"，不解决以下任何一项：**
>
> - R-U1（时间敏感 flaky）—— 未解决
> - R-U2（`element_id` 归属不查）—— 未解决
> - R-U5 / R-N2（V-8 变体键名）—— 未解决
> - R-N3（未知键无 warning）—— 未解决
> - R-N6（`partial` 零生产消费者）—— 未解决
> - R-10（span 回溯盲区）—— 未解决
> - R-06（手工驱动技术债）—— 未关闭
> - R-08（预签名 URL）—— 关闭未生效（待负责人书面确认）
> - `partial` 不构成发布闸门 —— 未改变
>
> 上述任何一项都**不得**因本次提交而被描述为"已修复"或"已关闭"。

---

## 9. 历史提交报告完整性

### 9.1 文件身份

| 项目 | 记录值 | 实测值 | 判定 |
|---|---|---|---|
| 路径 | `tools/topic_verifier/output/MANUAL_BUNDLE_COMMIT_REPORT.md` | 存在 | ✅ |
| 字节数 | 23,212 | **23,212** | ✅ 一致 |
| SHA256 | `4b7da9dc…` | `4b7da9dc2870ef32d0ed6b60c15fd270f00f7bb4f56c1e7f1ec21d2df5ae19c2` | ✅ 一致 |
| 行数 | 576 | 576 | ✅ |

### 9.2 9 项必需内容核验

| # | 要求内容 | 报告章节 | 判定 |
|---|---|---|---|
| 1 | 提交前分支与 HEAD | `## 1. 提交前分支与 HEAD`（第 22 行） | ✅ |
| 2 | 暂存文件清单 | `## 2. 暂存文件清单`（第 146 行） | ✅ |
| 3 | 提交前暂存区 diff 核验 | `## 3. 提交前暂存区 diff 核验`（第 177 行） | ✅ |
| 4 | commit hash 和提交时间 | `## 4. commit hash 与提交时间`（第 249 行） | ✅ |
| 5 | 提交文件清单 | `## 5. 提交文件清单`（第 297 行） | ✅ |
| 6 | 提交后工作区状态 | `## 6. 提交后工作区状态`（第 353 行） | ✅ |
| 7 | `.gitignore` 是否保持未提交 | `## 7. .gitignore 是否保持未提交`（第 410 行） | ✅ |
| 8 | 网络/模型/Telegram/SQLite/生产目录访问计数 | `## 8. 网络 / 模型 / Telegram / SQLite / 生产目录访问计数`（第 461 行） | ✅ |
| 9 | 是否发生 push（必须为 0） | `## 9. 是否发生 push`（第 480 行） | ✅ |

**9 项全部存在**，另有 `## 10. 提交结果汇总`、`## 11. 交付清单`、`## 12. 后续状态说明` 三节补充内容。

### 9.3 报告内提交 hash 与实际 HEAD 一致性

| 报告内出现位置 | 值 |
|---|---|
| 第 7 行（提交后 HEAD） | `00629cab73325ec8ba44bb27e6d07d7e51298eab` |
| 第 253 行（`git log -1 --format=fuller` 输出） | `00629cab73325ec8ba44bb27e6d07d7e51298eab` |
| 第 264 行（完整 commit hash 表格） | `00629cab73325ec8ba44bb27e6d07d7e51298eab` |
| 第 535 行（提交结果汇总表） | `00629cab73325ec8ba44bb27e6d07d7e51298eab` |
| **实际 HEAD** | `00629cab73325ec8ba44bb27e6d07d7e51298eab` |

**四处记载全部与实际 HEAD 完全一致。**

### 9.4 报告本身的差异项

**无差异。** 文件存在、大小一致、哈希一致、9 项内容齐全、提交 hash 一致。

---

## 10. 本轮操作边界计数

| 项目 | 要求 | 实际 | 说明 |
|---|---|---|---|
| 网络请求 | 0 | **0** | 仅本地 git 只读命令与 Python 哈希计算 |
| 外部模型调用 | 0 | **0** | 未调用任何 provider |
| Telegram | 0 | **0** | 未 import 推送模块 |
| SQLite 写入 | 0 | **0** | 未打开任何数据库 |
| 生产目录访问 | 0 | **0** | 全程仅在 `D:\yuewei-intelligence-dev` |
| **Git add** | 0 | **0** | 未执行 |
| **Git commit** | 0 | **0** | 未执行 |
| **Git push** | 0 | **0** | 未执行 |
| **Git fetch / pull** | 0 | **0** | 未执行 |
| **merge / rebase / reset** | 0 | **0** | 未执行 |
| **amend** | 0 | **0** | 未执行 |
| **checkout / switch** | 0 | **0** | 未执行 |
| **文件修改** | 0 | **0** | 未修改任何已有文件 |
| **文件删除** | 0 | **0** | 未删除任何文件 |
| **文件移动 / 重命名** | 0 | **0** | 未移动、未重命名 |
| **untracked 清理** | 0 | **0** | 未清理任何 untracked 文件 |
| **`.gitignore` 修改** | 0 | **0** | 未修改（哈希未变） |
| **T3 启动** | 0 | **0** | 未启动 |
| **新增文件** | 1（仅本报告） | **1** | 仅新建 `BASELINE_00629CA_FREEZE_AUDIT.md` |

**执行的 Git 命令全部为只读**：`rev-parse`、`status`、`log`、`show`、`diff`、`cat-file`、`rev-list`、`reflog`。

---

## 11. 最终审查结论

# PASS_WITH_NOTES

**核心基线完全通过；存在 3 项需负责人确认的非阻断事项。**

### 11.1 判定依据

| 核验维度 | 结果 | 判定 |
|---|---|---|
| 分支正确性 | `feat/topic-verifier-v22-t2-acquisition` | ✅ PASS |
| HEAD 严格相等（40 位） | `00629cab73325ec8ba44bb27e6d07d7e51298eab` | ✅ PASS |
| 父提交正确（40 位） | `f8c0ce4461f63190a79de21933c4f9ea72823de1` | ✅ PASS |
| 提交信息一致 | 逐字符一致 | ✅ PASS |
| 提交时间一致 | `Wed Nov 11 14:59:44 2026 +0800` | ✅ PASS |
| 线性续接、无额外 merge | 单父提交，区间内仅 1 个 commit | ✅ PASS |
| reflog 无异常操作 | 无 push/fetch/merge/rebase/amend | ✅ PASS |
| 六文件 SHA256 一致 | `COMMITTED_CONTENT_MATCHES_REVIEWED` | ✅ PASS |
| 提交统计一致 | 6 files / +787 / −9 | ✅ PASS |
| `.gitignore` 状态 | 仅 B1-4 遗留 4 行，未提交、未暂存、未覆盖 | ✅ PASS |
| 25 项 untracked 完整 | 路径/数量/大小/哈希全部对应，无 NEEDS_REVIEW | ✅ PASS |
| staged 状态 | 0 | ✅ PASS |
| 风险与门禁状态 | 10 项全部符合预期，无误关闭声明 | ✅ PASS |
| 历史提交报告完整性 | 23,212 B / `4b7da9dc…` / 9 项齐全 / hash 一致 | ✅ PASS |

**14 个核验维度全部通过，无 FAIL 项，无 NEEDS_REVIEW 项。**

### 11.2 三项非阻断事项（NOTES）

| 编号 | 事项 | 性质 | 为何不阻断 |
|---|---|---|---|
| **N-1** | 此前报告"全仓 `tools/` 仅 `storage.py:432` 出现 `partial`"的表述**过于绝对** —— 实际还有 `models.py:212,342` 枚举值、`acquisition.py` 的 `extract_partial` 字符串、`publisher_registry.py:84` 的 `PUBLIC_SUFFIX_COVERAGE = "partial"`。**但均与 CLI `partial` 字段无关，"零消费者"结论不变。** | 文档措辞精度 | 不影响任何代码行为与风险状态；仅需后续文档修正措辞 |
| **N-2** | **R-08 处于 `CLOSED — PENDING OWNER CONFIRMATION`**，关闭**尚未生效**，须负责人书面确认 | 门禁状态 | 状态与预期"不变"一致，未被本轮改变；不构成基线缺陷 |
| **N-3** | **R-06 为 `ACCEPTED` 且未关闭**，属 T3 的**结构性欠账**（手工驱动脚本位于 `D:\tmp\`、不受版本控制） | 结构性技术债 | 已在门禁文件 §6.6 完整承接并声明性质；非 T3 硬停止条件，但需负责人知晓 |

### 11.3 为何不判 PASS

`PASS` 的定义是"全部要求核验通过"。虽然 14 个核验维度全部通过，但 N-2（R-08 关闭待负责人书面确认）在语义上确实属于"需要负责人确认"的事项，N-1 是需修正的文档表述。按"不得将需要确认的事项自动判为 PASS"的一贯原则，取 **PASS_WITH_NOTES**。

### 11.4 为何不判 FAIL

`FAIL` 的定义是"核心基线或提交完整性不成立"。本轮：

- 提交完整性：**完全成立**（`COMMITTED_CONTENT_MATCHES_REVIEWED`，6/6 哈希一致，+787/−9 精确匹配）
- 核心基线：**完全成立**（HEAD / 父提交 / 分支 / 提交信息 / 时间 / 线性续接 全部严格相等）
- 工作区完整性：**完全成立**（25/25 untracked 在位，`.gitignore` 未变，staged=0）
- 无任何文件丢失、无任何意外写操作

---

## 12. 下一阶段建议

### 12.1 基线冻结状态

**`00629ca` 可作为 T3 前置评估的基线。** 提交内容与已通过独立审查的版本逐字节一致，工作区遗留状态可完整解释，无未授权的写操作痕迹。

### 12.2 是否具备进入 T3 前置评估的条件

**具备。** 但需明确区分"进入前置评估"与"启动 T3"：

| 事项 | 状态 |
|---|---|
| 进入 T3 **前置评估** | ✅ 具备条件 |
| 启动 T3 | ❌ **不具备**（需负责人书面授权，且 R-10 为 `OPEN`/HIGH） |

### 12.3 建议的下一步（按优先级）

1. **【建议优先】修正 N-1 的文档表述** —— 把"全仓仅 `storage.py:432`"改为"全仓无 CLI `partial` 字段的消费者；同名异义出现于 `storage.py`（部分索引）、`models.py`（枚举）、`acquisition.py`（`extract_partial`）、`publisher_registry.py`（覆盖度常量）"。**仅改文档，不改代码。**

2. **【需负责人书面确认】R-08 关闭生效** —— 门禁文件已记 `CLOSED — PENDING OWNER CONFIRMATION`，需负责人书面确认后方可标记为 `CLOSED`。

3. **【需负责人知晓】R-06 结构性欠账** —— 建议在 T3 前置评估中明确：R-06 是"允许带风险继续"的结构性欠账，还是需先关闭的硬条件。**不得由执行方自行判定。**

4. **【T3 首条路径】人工模式 + R-10.3/R-10.4 实测** —— 首条真实 claim 的 supporting span 原文回溯是 T3 的**第一条硬性动作**（R-10.3），失败即停止（R-10.6）。建议继续沿用已准备的 BBC v4 样本路径，但**不得将单条负向验证扩大解释为 R-10 已关闭**。

5. **【不建议本轮处理】R-U1 flaky** —— 需单独授权。修复方向：mock 时间 / 提升 `created_at` 精度 / 改断言（三者择一，须负责人裁决，**不得为通过测试而放宽断言**）。

### 12.4 明确不建议的事项

| 事项 | 理由 |
|---|---|
| 把本次提交解释为 R-U1/R-U2/R-U5/R-N3/R-N6 已修复 | 事实不成立，见 §8.10 |
| 把 `partial` 描述为发布闸门 | `append_graph` 不读它，见 §8.7 |
| 把 R-10 标记为 CLOSED | R-10.8 明确禁止 |
| 自行关闭 R-06 或 R-08 | 需负责人书面确认 |
| 清理 25 项 untracked 中的"临时文件" | 全部为历史证据与产物，未获授权 |

---

## 13. 报告身份

| 项目 | 值 |
|---|---|
| 报告路径 | `tools/topic_verifier/output/BASELINE_00629CA_FREEZE_AUDIT.md` |
| 生成时间 | 2026-11-11 15:25 +0800 |
| 审查对象基线 | `00629cab73325ec8ba44bb27e6d07d7e51298eab` |
| 审查性质 | 独立只读审查 |
| 结论 | **PASS_WITH_NOTES** |

> 本报告位于 `tools/topic_verifier/output/`，该目录被 `.gitignore` 忽略，**不影响工作区状态，不产生新的 untracked 条目**。

---

**审查完成。立即停止，等待负责人下一步授权。**

本轮不构成 T3 启动授权，不构成源码修改授权，不构成风险关闭授权，不构成 Git 提交授权。
