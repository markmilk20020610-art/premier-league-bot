# CHANGELOG（开发仓 / FIOS 路线图）

本文件记录**开发仓**的可复核变更。开发仓完成不等于生产上线；
生产仓 `D:/premier-league-bot` 未改动，`schema.py` 未改，未执行 DDL/迁移，
未进行真实平台发布。远端推送、远端 Tag、分支保护均不在本轮授权范围内。

## [Unreleased] — 2026-12-14（FIOS-ROADMAP-2026-12-14-R1 阶段 0—2）

### Added
- `tests/run_all_extended.py`：双轨扩展回归入口。复用原 `run_all.py` 的
  `MODULES` / `FAST_SKIP`，新增 PHASE-15—18 分组发现、模块级结果、
  文件级用例清单、机器可读 JSON + 人工可读 Markdown 报告、
  `--previous-json` 连续运行比较。**未改原入口语义**。
- `tests/phase18/test_failure_injection.py`：5 个失败注入补强用例
  （损坏 JSON 拒绝、CLI 损坏输入不写文件、缺表 NOT_APPLICABLE、
  event_registry / correction_log 损坏 payload 不污染相邻记录）。
- `tools/fio_roadmap/replay_all.py`：一键回放编排。按真实 CLI 参数调用
  e2e_replay / signal_lab / registry_report / query_replay，
  记录输入与副本 SHA256、退出状态、只读与真实数据标识；关键失败即停止。
- `tools/ci_stub/sitecustomize.py`：CI 内存桩环境，使无 requests /
  google-genai 的干净环境也能导入被测模块；不写文件、不连网络。
- `.github/workflows/fio-regression.yml`：push / PR / 手动触发的测试工作流；
  原入口 + 扩展入口 + P15—18 覆盖检查 + 密钥扫描 + 报告 artifact；
  `contents: read`，不使用 secrets。
- `README.md` 新增「FIOS 开发仓扩展回归」章节：七层与 FIOS 七子系统模块地图、
  测试入口、回放命令、CI 说明、历史失败与生产只读边界。
- 交付目录 `D:/英超/FIO-ROADMAP-2026-12-14-R1-EXEC-01/` 下的阶段报告与日志。

### Changed
- `tests/phase18` 用例数：`34 → 39`（新增 5 个失败注入用例，未删原有断言）。
- 扩展回归总量：`1420`（BASE 1119 + P15 189 + P16 21 + P17 52 + P18 39）。
  原 `run_all --fast` 仍为 `1119/0F/0E/0S`。

### Verified
- 原入口连续两次：`1119/0F/0E/0S`；
  扩展入口连续两次：`1420/0F/0E/0S`，`diff_from_previous={tests:0, modules:0}`。
- CI 桩环境本地模拟：原入口 `1119/0F/0E/0S`、扩展 `1420/0F/0E/0S`。
- 一键回放：`critical_failure=None`；e2e integrity/idempotent 均 true，
  side_by_side diff=0；registry all_verified=true；
  signal decision=`NEED_MORE_DATA`（49 观测 / 4 点亮）；query readonly=true；
  输入库哈希前后一致，未使用模拟数据。

### 建议 Tag（仅建议，未执行远端操作）
- 名称：`dev-stage-h-20261214`
- 目标 HEAD：`0cd7b30f58e236ece5a5d4202716ecbba7ce89ae`
  （注意：本轮新增文件尚未提交，创建 Tag 前需先在本地提交；本轮授权不含提交与远端写操作。）
- 前置条件：阶段报告已保存、工作树状态明确、测试报告可追溯、
  不包含未经授权的生产文件。
- 创建命令建议（**待授权后由负责人执行**）：
  `git tag -a dev-stage-h-20261214 -m "FIO roadmap stage 0-2 local hardening" <HEAD>`
  随后如需远端可见：`git push origin dev-stage-h-20261214`。

### Not authorized / Not performed
- 远端 GitHub 推送、远端 Tag、分支保护配置。
- 生产仓写入、生产数据库连接、正式 DDL / Schema / DEF-10 主键迁移。
- 隔离功能接入生产链路；真实平台消息发布；伪造凭证、回执或人工标注。
- 把 `NEED_MORE_DATA` 改成可发布/已校准状态。
