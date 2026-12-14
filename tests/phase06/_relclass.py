"""FIO-PHASE-06 B 线的**关系分级参考实现**（纯函数，未合入源码）。

为什么要在测试目录里写它：B2 要求提出 VERIFIED / CANDIDATE / REJECTED 三层，
但又明确「不得自行决定最终产品契约」。所以这里只给一套**可执行的判定规则**，
用来证明「分级是可判定的、且不存在把无证据关系升级为事实的路径」，
真正的取舍留给负责人（见 OWNER-DECISION-PACK D-2）。

规则刻意保守：**没有一条路径能让 evidence_found=0 的关系变成 VERIFIED**。
"""

LEVELS = ("REJECTED_RELATIONSHIP", "CANDIDATE_RELATIONSHIP", "VERIFIED_RELATIONSHIP")

# 允许保存到库里的层级（REJECTED 不该进库，或是进库后带否证标记）
STORABLE = ("CANDIDATE_RELATIONSHIP", "VERIFIED_RELATIONSHIP")

# 现有 verification_status 取值（库内既有词汇，不新造）
EXISTING_STATUS = ("REPORTED", "DISPUTED", "UNVERIFIED")


def classify(*, evidence_declared, evidence_found, independent_groups,
             claim_status, has_support, has_contradict):
    """判定一条关系属于哪一层。

    参数全部来自库内可查的事实，不接受「调用方说有证据」这种说法：
      evidence_declared   evidence_refs 里**声明**的 evidence_id 个数
      evidence_found      其中**真实存在**的个数（关键：声明 ≠ 存在）
      independent_groups  这些证据覆盖的独立来源组数
      claim_status        SUPPORTED / CONFLICTING / UNVERIFIED / REFUTED
      has_support / has_contradict  证据里是否存在支持 / 反驳立场
    """
    if evidence_found <= 0:
        # 一条真证据都没有：无论 claim 怎么说，都不可能是事实。
        # REFUTED 的情况连候选都不该留 —— 已被否证的线索留在库里只会污染关系图。
        if claim_status == "REFUTED":
            return "REJECTED_RELATIONSHIP"
        return "CANDIDATE_RELATIONSHIP"
    if claim_status == "REFUTED":
        return "REJECTED_RELATIONSHIP"
    if has_contradict:
        # 有反驳证据：事实未定，只能挂候选（即使同时有支持证据）
        return "CANDIDATE_RELATIONSHIP"
    if claim_status != "SUPPORTED":
        return "CANDIDATE_RELATIONSHIP"
    if independent_groups < 2:
        # 单一来源即使立场是 SUPPORTS，也只是「一家之说」
        return "CANDIDATE_RELATIONSHIP"
    return "VERIFIED_RELATIONSHIP"


def to_verification_status(level, claim_status):
    """层级 → 库内既有 verification_status，避免新造枚举值。

    VERIFIED 仍映射到 REPORTED 而不是「VERIFIED」：库内没有这个取值，
    新造一个会让所有按 verification_status 过滤的查询失灵。
    """
    if level == "REJECTED_RELATIONSHIP":
        return "UNVERIFIED"
    if level == "VERIFIED_RELATIONSHIP":
        return "REPORTED"
    return "DISPUTED" if claim_status == "CONFLICTING" else "UNVERIFIED"


def is_fact(level):
    """是否可作为事实对外陈述。只有 VERIFIED 可以。"""
    return level == "VERIFIED_RELATIONSHIP"


def audit_rows(rows):
    """对 `_support.rel_evidence_audit()` 的输出做分级汇总。

    返回 {"levels": {level: n}, "unclassified": n, "details": [...]}。
    """
    levels = {lv: 0 for lv in LEVELS}
    details = []
    for r in rows:
        claim_status = r.get("claim_status") or "UNVERIFIED"
        lv = classify(evidence_declared=r.get("declared", 0),
                      evidence_found=r.get("found", 0),
                      independent_groups=r.get("groups", 0),
                      claim_status=claim_status,
                      has_support=r.get("has_support", False),
                      has_contradict=r.get("has_contradict", False))
        levels[lv] += 1
        details.append({"relationship_id": r.get("relationship_id"),
                        "level": lv, "claim_status": claim_status,
                        "declared": r.get("declared", 0),
                        "found": r.get("found", 0)})
    return {"levels": levels, "details": details}
