"""由 v3 生成 v4：仅在 sources[0] 增加一行日期精度 published。

裁决依据（本轮指令第一节）：
    只在 sources[0] 中增加 "published": "2026-11-09"
    不得虚构具体时分秒。

做法：文本级插入一行（不重新序列化），差异可逐字节审计。
v1 / v2 / v3 一律不覆盖（目标文件独占创建 'x'）。
"""

from __future__ import annotations

import hashlib
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(BASE, "bbc_var_20261109_manual_v3.json")
DST = os.path.join(BASE, "bbc_var_20261109_manual_v4.json")
OUT = os.path.join(BASE, "make_v4_result.json")

SRC_SHA256 = "73f06689976fe79eafb18f03d5957e9bf3924c9007b8b1ac95a97d2a136dbb70"
ANCHOR_LINE = '      "url": "https://www.bbc.co.uk/sport/football/articles/c6n9r93dnr9do",\n'
INSERT_LINE = '      "published": "2026-11-09",\n'


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def main() -> int:
    result: dict[str, object] = {"src": SRC, "dst": DST}

    if os.path.exists(DST):
        print(f"中止：目标文件已存在，不覆盖：{DST}")
        return 2

    src_bytes = open(SRC, "rb").read()
    src_sha = sha256_bytes(src_bytes)
    result["src_bytes"] = len(src_bytes)
    result["src_sha256"] = src_sha
    if src_sha != SRC_SHA256:
        print(f"中止：v3 哈希不符，期望 {SRC_SHA256}，实际 {src_sha}")
        return 2

    src_text = src_bytes.decode("utf-8")
    src_lines = src_text.splitlines(keepends=True)
    result["src_line_count"] = len(src_lines)

    hits = [i for i, ln in enumerate(src_lines) if ln == ANCHOR_LINE]
    result["anchor_line_hits"] = [i + 1 for i in hits]
    if len(hits) != 1:
        print(f"中止：期望恰好 1 处 url 锚点行，实际 {len(hits)} 处")
        return 2

    # 锚点必须位于 sources[0] 内：插入位置之前必须已出现 "sources": [
    insert_at = hits[0] + 1
    prefix = "".join(src_lines[:insert_at])
    if '"sources": [' not in prefix:
        print("中止：锚点不在 sources 段内")
        return 2
    # 且插入点之后不得已存在 published（v3 已移除）
    if '"published"' in src_text:
        print("中止：v3 中仍存在 published，前置状态不符")
        return 2

    dst_lines = src_lines[:insert_at] + [INSERT_LINE] + src_lines[insert_at:]
    dst_text = "".join(dst_lines)
    dst_bytes = dst_text.encode("utf-8")

    # 落盘前结构等价检查
    src_obj = json.loads(src_text)
    dst_obj = json.loads(dst_text)
    expected = json.loads(src_text)
    expected["sources"][0]["published"] = "2026-11-09"
    if dst_obj != expected:
        print("中止：插入后的结构不等于「v3 + sources[0].published」")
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
            "inserted_after_line_no": insert_at,
            "inserted_line_content": INSERT_LINE.rstrip("\n"),
            "structural_equal_to_v3_plus_published": True,
            "no_time_component_fabricated": True,
            "untouched_expected": {
                "v1": "0514ea3a4c336b08b56177a8e7e7a27db28d297e5b0851cd2e36ba16e20faa62",
                "v2": "1a02d19e15d43ff0fc9a5cb7d9d91e72b08b42a46cc6a89c5234402ca7bb723f",
                "v3": SRC_SHA256,
            },
        }
    )

    with open(OUT, "x", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
