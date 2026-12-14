"""D 线：文件基线自动化。

两个独立 CLI，都只读、都强制输出到开发仓之外：

    make_baseline.py    生成新时间点基线（相对路径 + 字节数 + SHA-256）
    verify_baseline.py  与基线比对，区分 added / modified / deleted

详见 README.md。
"""

__all__ = ["make_baseline", "verify_baseline"]
