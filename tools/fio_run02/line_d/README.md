# D 线：开发仓文件基线自动化

把「这一批到底改了哪些文件」从**一次性的人工比对**，变成**任何人可一键复跑的工具**。

## 一条可重复执行的命令

```bash
# 1) 生成基线（输出到开发仓之外）
python tools/fio_run02/line_d/make_baseline.py \
    --repo D:/yuewei-intelligence-dev \
    --out  "D:/英超/deliverables/FIO-DEV-RUN-02/evidence/baseline/run02" \
    --label RUN-02

# 2) 校验变化
python tools/fio_run02/line_d/verify_baseline.py \
    --baseline "D:/英超/deliverables/FIO-DEV-RUN-02/evidence/baseline/run02.json" \
    --repo D:/yuewei-intelligence-dev \
    --out  "D:/英超/deliverables/FIO-DEV-RUN-02/evidence/baseline/run02-verify" \
    --allow-added
```

`--out` 不带扩展名，工具会自己补 `.json` / `.txt`（verify 另外写 `-diff.json`）。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | 无差异；或只有 `added` 且带 `--allow-added` |
| 1 | 存在 `added` / `modified` / `deleted` |
| 2 | 用法错误（输出落仓内、基线缺失） |
| 4 | 读取异常 |

## 记录什么

每个文件：`相对路径` + `字节数` + `SHA-256`。

- 默认排除 `.git`、`__pycache__`、`.pytest_cache`、`.mypy_cache`
- 符号链接**不跟随**，单列在 `skipped_symlinks`
- 读不了的文件（权限/占用）记进 `errors`，不中断扫描

## 安全边界

1. **只读**。发现差异只报告，不修改、不恢复、不删除任何被检查文件。
2. **输出必须落在仓外**。若 `--out` 指向开发仓内部，直接退出 2 ——
   否则基线文件自己就会改变被测量的对象。
3. **自检**。`verify_baseline` 连续扫描两次并比对结果，`self_check.stable`
   必须为 `true`，用以证明扫描过程没有改动仓库。

## 关于时间点（重要）

`make_baseline.py` 产出的是**新时间点基线**——它记录的是"执行那一刻"的仓库状态。

它**不能**用来重建 FIO-DEV-RUN-01 之前的原始状态。那一批的原始清单是：

```
D:/英超/deliverables/FIO-DEV-RUN-01/baseline_manifest_before.txt
```

两者格式不同、时间点不同，不可互相替代，也不存在"用今天的基线去倒推昨天"这种用法。
若需要"本批次相对上一批次的变化"，做法是：用本批次的基线 A 与批次结束时的新基线 B 比对，
而不是拿本批次基线去覆盖历史清单。

## 为什么不用 git

本任务禁止执行任何 Git 命令（含 `status` / `diff`）。基线工具因此完全绕开 VCS，
直接对文件系统取指纹。副作用是：它能覆盖未纳入 Git 的文件（例如 `output/` 下的产物），
这一点比 `git status` 更严格，但也意味着 `.gitignore` 对基线不生效——基线会记录
所有可见文件。若某类文件不应被记录，用 `--exclude` 显式排除。
