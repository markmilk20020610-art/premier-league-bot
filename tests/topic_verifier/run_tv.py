"""topic_verifier 独立测试 Runner。

用法::

    python tests/topic_verifier/run_tv.py              # 全部（无网络）
    python tests/topic_verifier/run_tv.py --fast       # 快速层
    python tests/topic_verifier/run_tv.py --include-network  # T2 起才有效

设计要点：

* **不修改** ``tests/run_all.py``，独立注册、独立退出码。
* 逐条打印每个用例的结果（``verbosity=2``）。
* 任一用例失败即返回非零退出码。
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DEFAULT_PATTERN = "test_*.py"
PACKAGE = "tests.topic_verifier"


def discover(pattern: str = DEFAULT_PATTERN) -> unittest.TestSuite:
    loader = unittest.TestLoader()
    return loader.discover(
        start_dir=os.path.join(ROOT, "tests", "topic_verifier"),
        pattern=pattern,
        top_level_dir=ROOT,
    )


def flatten(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="topic_verifier 独立测试 Runner")
    parser.add_argument("--fast", action="store_true", help="只跑快速层（当前 T1 全部属快速层）")
    parser.add_argument(
        "--include-network",
        action="store_true",
        help="启用网络测试（T1 无网络测试；T2 起生效）",
    )
    parser.add_argument("--pattern", default=DEFAULT_PATTERN, help="测试文件匹配模式")
    parser.add_argument("--quiet", action="store_true", help="降低输出详细度")
    args = parser.parse_args(argv)

    suite = discover(args.pattern)
    cases = list(flatten(suite))
    if not cases:
        print("未发现任何测试用例", file=sys.stderr)
        return 1

    if not args.include_network:
        print("（网络测试未启用；T1 不包含网络用例）")

    started = time.time()
    runner = unittest.TextTestRunner(
        verbosity=1 if args.quiet else 2, stream=sys.stdout
    )
    result = runner.run(suite)
    elapsed = time.time() - started

    total = result.testsRun
    failed = len(result.failures)
    errored = len(result.errors)
    skipped = len(result.skipped)

    print("\n" + "=" * 66)
    print(
        f"topic_verifier 测试汇总 | 用例 {total} | 通过 {total - failed - errored - skipped} "
        f"| 失败 {failed} | 错误 {errored} | 跳过 {skipped} | 耗时 {elapsed:.2f}s"
    )
    if result.failures:
        print("失败用例：")
        for case, _ in result.failures:
            print(f"  - {case}")
    if result.errors:
        print("错误用例：")
        for case, _ in result.errors:
            print(f"  - {case}")
    print("=" * 66)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
