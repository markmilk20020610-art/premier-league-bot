"""由 v2 生成 v3：仅移除 sources[0].published 一行。

裁决依据（本轮指令第二节）：
    来源页面只提供日期，没有提供具体时间。
    Record.published 为可选字段（models.py:600 `published: str | None = None`；
    __post_init__ 仅在真值时归一化，models.py:620-623；
    _build_record 缺省即 None，manual_input.py:502），
    因此 v3 **省略 published**，不虚构任何发布时间。

本脚本只做「文本级删除一行」，不重新序列化 JSON，以便差异可逐字节审计。
v1 / v2 一律不覆盖（目标文件用独占创建模式 'x'）。
"""

from __future__ import annotations

import hashlib
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(BASE, "bbc_var_20261109_manual_v2.json")
DST = os.path.join(BASE, "bbc_var_20261109_manual_v3.json")
OUT = os.path.join(BASE, "make_v3_result.json")

SRC_SHA256 = "1a02d19e15d43ff0fc9a5cb7d9d91e72b08b42a46cc6a89c5234402ca7bb723f"
TARGET_LINE = '      "published": "2026-11-09T00:00:00Z",\n'


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def main() -> int:
    result: dict[str, object] = {"src": SRC, "dst": DST}

    if os.path.exists(DST):
        print(f"中止：目标文件已存在，不覆盖：{DST}")
        return 2

    with open(SRC, "rb") as fh:
        src_bytes = fh.read()
    src_sha = sha256_bytes(src_bytes)
    result["src_bytes"] = len(src_bytes)
    result["src_sha256"] = src_sha
    if src_sha != SRC_SHA256:
        print(f"中止：v2 哈希不符，期望 {SRC_SHA256}，实际 {src_sha}")
        return 2

    src_text = src_bytes.decode("utf-8")
    src_lines = src_text.splitlines(keepends=True)
    result["src_line_count"] = len(src_lines)

    # 精确命中：目标行必须恰好出现 1 次
    hit_indices = [i for i, ln in enumerate(src_lines) if ln == TARGET_LINE]
    result["target_line_hits"] = [i + 1 for i in hit_indices]
    if len(hit_indices) != 1:
        print(f"中止：期望恰好 1 处 published 行，实际 {len(hit_indices)} 处")
        return 2

    removed_index = hit_indices[0]
    dst_lines = src_lines[:removed_index] + src_lines[removed_index + 1 :]
    dst_text = "".join(dst_lines)
    dst_bytes = dst_text.encode("utf-8")

    # 写盘前先做结构等价检查，失败则不落盘
    src_obj = json.loads(src_text)
    dst_obj = json.loads(dst_text)
    expected = json.loads(src_text)
    del expected["sources"][0]["published"]
    if dst_obj != expected:
        print("中止：删除 published 后的结构不等于 v2 去除该键后的结构")
        return 2

    with open(DST, "xb") as fh:
        fh.write(dst_bytes)

    dst_sha = sha256_bytes(dst_bytes)
    result.update(
        {
            "dst_bytes": len(dst_bytes),
            "dst_sha256": dst_sha,
            "byte_length_delta": len(dst_bytes) - len(src_bytes),
            "dst_line_count": len(dst_lines),
            "removed_line_no": removed_index + 1,
            "removed_line_content": TARGET_LINE.rstrip("\n"),
            "structural_equal_to_v2_minus_published": True,
            "v1_untouched_expected_sha256": "0514ea3a4c336b08b56177a8e7e7a27db28d297e5b0851cd2e36ba16e20faa62",
            "v2_untouched_expected_sha256": SRC_SHA256,
        }
    )

    with open(OUT, "x", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
