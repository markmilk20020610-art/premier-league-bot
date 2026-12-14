"""FIO-PHASE-01：Football Intelligence OS 六线并行建设包。

六条工作线各有独立模块，互不覆盖：

    a_engine        A 线 核心工程修复与能力接通（T4 / T5 / T3 / T2）
    b_acquisition   B 线 采集与正文生产链路
    c_model         C 线 情报数据模型与证据网络
    d_topics        D 线 82 项选题池与编号调用
    e_strategy      E 线 战略分析与信号研究
    f_editorial     F 线 编辑生产与三端内容
    integration     整合 统一接口 + 离线运行器 + 端到端链路
    run_all         总控入口

约束（全包一致）：
  · 不修改任何既有业务文件；需要修改的一律以精确补丁形式提交，不落地。
  · 不访问网络、不调用真实模型、不发 Telegram、不写生产目录。
  · 所有新增文件均登记 SHA-256。
"""

import sys

sys.dont_write_bytecode = True

__all__ = [
    "common",
    "a_engine",
    "b_acquisition",
    "c_model",
    "d_topics",
    "e_strategy",
    "f_editorial",
    "integration",
]
