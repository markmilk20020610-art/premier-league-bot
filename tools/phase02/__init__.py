"""FIO-PHASE-02｜核心生产链路接入与多线并行开发。

八条工作线：
  A 持久化        intel_store.py（SQLite 私有情报库）
  B 正文抽取接入   body_pipeline.py + bot.BODY_EXTRACTION_ENABLED
  C 领域过滤可观测  intake_trace.py + bot 三个过滤函数
  D 实体与关系     entities.py
  E 信号与预测     signals.py
  F 编辑队列       editorial_queue.py
  G 事件同一性     event_identity.py
  H 端到端集成     tools/phase02/e2e.py

与 phase01 的关键区别：本批**允许修改既有业务文件**。
因此每个被改的文件都在交付目录 backup/ 留有修改前副本，
并在 MODIFIED_FILES_MANIFEST.txt 里记录 before/after 哈希。
"""

__all__ = ["common", "baseline", "e2e", "run_all"]
