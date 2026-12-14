"""生成 bbc_var_20261109_manual_v2.json —— 仅改 3 处 elements[].type → element_type。

设计：**文本级替换**，不重新序列化 JSON。
这样可保证字段顺序、缩进、换行、正文、哈希声明、偏移数组全部逐字节不变，
差异只可能来自这 3 处键名。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "bbc_var_20261109_manual.json"
DST = HERE / "bbc_var_20261109_manual_v2.json"

OLD = '"type":'
NEW = '"element_type":'


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def main() -> int:
    src_bytes = SRC.read_bytes()
    src_text = src_bytes.decode("utf-8")

    old_count = src_text.count(OLD)
    if old_count != 3:
        raise SystemExit(f"中止：期望 3 处 {OLD}，实际 {old_count} 处")
    if NEW in src_text:
        raise SystemExit(f"中止：源文件已含 {NEW}")

    new_text = src_text.replace(OLD, NEW)
    if new_text.count(NEW) != 3:
        raise SystemExit("中止：替换后计数异常")

    # 排他创建，绝不覆盖
    with open(DST, "x", encoding="utf-8", newline="") as fh:
        fh.write(new_text)

    dst_bytes = DST.read_bytes()

    # 结构化等价性：仅键名不同
    a = json.loads(src_text)
    b = json.loads(dst_bytes.decode("utf-8"))

    def strip_type(doc: dict) -> dict:
        """把 type / element_type 归一成同一键，用于证明其余结构完全一致。"""
        out = json.loads(json.dumps(doc, ensure_ascii=False))
        for c in out.get("claims", []):
            for el in c.get("elements", []):
                if "type" in el:
                    el["element_type"] = el.pop("type")
        return out

    structural_equal = strip_type(a) == strip_type(b)

    report = {
        "src": str(SRC),
        "dst": str(DST),
        "src_bytes": len(src_bytes),
        "dst_bytes": len(dst_bytes),
        "src_sha256": sha256_bytes(src_bytes),
        "dst_sha256": sha256_bytes(dst_bytes),
        "replacements": old_count,
        "old_token": OLD,
        "new_token": NEW,
        "structural_equal_after_key_normalization": structural_equal,
        "byte_length_delta": len(dst_bytes) - len(src_bytes),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
