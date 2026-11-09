"""topic_verifier —— 足球选题事实核验工具。

T1 阶段只包含输入层、数据模型、人工结构化校验与存储。

设计基准：``docs/reports/DESIGN_V2_1_2_2_TOPIC_VERIFIER.md``
实施基准：``docs/reports/IMPLEMENTATION_PLAN_TOPIC_VERIFIER_FINAL.md``

**T1 不访问网络、不调用模型、不做 E0–E4 定级、不做发布闸门。**
"""

from __future__ import annotations

__version__ = "0.1.0-t1"

#: 当前实现的阶段。T2–T6 尚未授权。
STAGE = "T1"

#: T1 明确不提供的能力，供报告显式标注（防止把未实现当成已实现）。
NOT_IMPLEMENTED_IN_T1: tuple[str, ...] = (
    "web_acquisition",
    "html_extraction",
    "pdf_parsing",
    "ai_claim_splitting",
    "source_graph_resolution",
    "independence_engine",
    "evidence_leveling",
    "publish_gate",
)

__all__ = ["__version__", "STAGE", "NOT_IMPLEMENTED_IN_T1"]
