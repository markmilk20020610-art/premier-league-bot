"""FIO-PRODUCT-INTEL-01 · 情报生产链路五线。

    samples          12 条本地样例（覆盖 7 类场景）
    line_a_events    事件候选生产（复用 build_events / evidence / sport_scope）
    line_b_sources   来源登记导出 + 字段缺口 + 最小增量设计
    line_c_claims    Claim / Evidence / SourceCluster 四态关联
    line_d_topics    82 项选题池索引、规则校验与编号调用
    line_e_drafts    三端草稿（事实/推断/未知三分 + 合规检查）
    run_all          五线统一执行，产物写入交付目录

约束：禁用真实 AI、真实采集、真实发布；既有文件只读。
"""

__all__ = [
    "samples", "line_a_events", "line_b_sources",
    "line_c_claims", "line_d_topics", "line_e_drafts",
]
