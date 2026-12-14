"""FIO-PHASE-07 B 线｜候选谓词映射草案（**不应用**）。

背景（真实数据实测）：`steps down as` / `parts company with` 被显式写进
`evidence._APPOINTMENT_PHRASES`，于是「离任」与「就任」共用事件类型
APPOINTMENT；而 `CLAIM_TO_RELATION` 只有 `APPOINTMENT -> HEAD_COACH_OF`
一条，方向单一。结果是离任新闻会写出一条「现任主帅」关系 —— 形式合法、
语义颠倒，而且从数据结构上看不出来。

本脚本产出两份 diff 草案，各自独立可评审：

  P7-02a_claims_left_role.diff    claims.py：加 LEFT_ROLE 强关键词
  P7-02b_entities_left_role.diff  entities.py：登记关系谓词 + 映射 + 端点类型

设计取舍（写清楚，免得评审时以为是漏项）：
  · 只加 LEFT_ROLE，**不动** APPOINTMENT —— 后者仍覆盖「就任」，两者靠
    强关键词分流（强关键词优先于事件类型分类器，见 claims.predicate_of）。
  · 不强求 valid_to 语义。离任时间该写进 relations.valid_to，但那是 Schema
    语义决定，属负责人决策（决策包 D-6），草案里不越界。
  · 不新增 APPOINTED 谓词：现有 APPOINTMENT 已能表达「就任」，
    再加一个同义词会让枚举与映射双份漂移。
"""

import difflib
import os
import py_compile
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = r"D:\英超\deliverables\FIO-PHASE-07-EXECUTION-01\patches"

# ---------------- claims.py：强关键词分流 ----------------
CLAIMS_OLD = '''STRONG_PREDICATE_KEYWORDS = (
    ("REPRESENT", ("to represent", "represents", "agent of", "hire agent",'''
CLAIMS_NEW = '''STRONG_PREDICATE_KEYWORDS = (
    # FIO-PHASE-07 B 线（P7-02a，**未应用**）：离任必须与就任分开。
    # `steps down as` 目前被列进 evidence._APPOINTMENT_PHRASES，于是离任
    # 与就任共用 APPOINTMENT 类型；而 CLAIM_TO_RELATION 只有
    # APPOINTMENT -> HEAD_COACH_OF 一条边，方向单一 —— 离任新闻会写出
    # 一条「现任主帅」关系。放第一位是因为它必须先于 CONTRACT/INJURY
    # 命中：`steps down after knee surgery` 讲的是离任，不是伤病。
    ("LEFT_ROLE", ("steps down", "steps aside", "stood down",
                   "parts company with", "parted company with")),
    ("REPRESENT", ("to represent", "represents", "agent of", "hire agent",'''

# ---------------- entities.py：三处登记 ----------------
PRED_OLD = '''RELATIONSHIP_PREDICATES = {
    "HEAD_COACH_OF", "PLAYS_FOR", "TRANSFERRED_TO", "CONTRACTED_TO",
    "REPRESENTED_BY", "REFEREED", "EMPLOYS", "OWNS", "MEMBER_OF",
    "DISCIPLINED_BY", "SIGNED_FROM", "OUT_FOR",
}'''
PRED_NEW = '''RELATIONSHIP_PREDICATES = {
    "HEAD_COACH_OF", "PLAYS_FOR", "TRANSFERRED_TO", "CONTRACTED_TO",
    "REPRESENTED_BY", "REFEREED", "EMPLOYS", "OWNS", "MEMBER_OF",
    "DISCIPLINED_BY", "SIGNED_FROM", "OUT_FOR",
    # FIO-PHASE-07 B 线（P7-02b，**未应用**）：离任是独立谓词。
    # 与 HEAD_COACH_OF 方向相反（人 → 俱乐部，语义为「已不再担任」），
    # 混成一条会让「他现在是主帅」和「他已经走了」在库里长得一模一样。
    "LEFT_ROLE",
}'''

MAP_OLD = '''CLAIM_TO_RELATION = {
    "APPOINTMENT": "HEAD_COACH_OF",'''
MAP_NEW = '''CLAIM_TO_RELATION = {
    # FIO-PHASE-07 B 线（P7-02b，**未应用**）：离任单列。
    "LEFT_ROLE": "LEFT_ROLE",
    "APPOINTMENT": "HEAD_COACH_OF",'''

ENDPOINT_OLD = '''    "HEAD_COACH_OF": (("PERSON",), ("CLUB",)),'''
ENDPOINT_NEW = '''    "HEAD_COACH_OF": (("PERSON",), ("CLUB",)),
    "LEFT_ROLE": (("PERSON",), ("CLUB",)),'''


def build(fname, pairs):
    with open(os.path.join(REPO, fname), encoding="utf-8") as f:
        src = f.read()
    out = src
    for old, new in pairs:
        n = out.count(old)
        assert n == 1, "%s 中锚点出现 %d 次（应唯一）：%r" % (fname, n, old[:40])
        out = out.replace(old, new)
    tmp = tempfile.mkdtemp(prefix="fio_p7_pred_")
    cand = os.path.join(tmp, fname)
    with open(cand, "w", encoding="utf-8", newline="\n") as f:
        f.write(out)
    py_compile.compile(cand, doraise=True)
    return src, out


def emit(name, fname, pairs):
    src, out = build(fname, pairs)
    d = "".join(difflib.unified_diff(
        src.splitlines(True), out.splitlines(True),
        fromfile="a/" + fname, tofile="b/" + fname, n=4))
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(d)
    print("%-34s %-14s %4d -> %4d 行 ｜ 编译 OK ｜ %d B"
          % (name, fname, len(src.splitlines()), len(out.splitlines()),
             os.path.getsize(path)))


def main():
    os.makedirs(OUT, exist_ok=True)
    emit("P7-02a_claims_left_role.diff", "claims.py",
         [(CLAIMS_OLD, CLAIMS_NEW)])
    emit("P7-02b_entities_left_role.diff", "entities.py",
         [(PRED_OLD, PRED_NEW), (MAP_OLD, MAP_NEW), (ENDPOINT_OLD, ENDPOINT_NEW)])
    print()
    print("两份草案均未应用；应用需负责人授权"
          "（关系方向验证属本轮 E 线新增议题 E-6，见 LINE_E_PRODUCT_ARCHITECTURE.txt）")


if __name__ == "__main__":
    main()
