"""FIO-DEV-RUN-02 五线验证包。

五条独立工作线 + 一个 The Sun 专项观察：

    line_a    正文抽取离线验证
    line_b    时效边界矩阵
    line_c    跨源同事件聚合压力测试
    line_d    文件基线自动化（子目录，含独立 CLI）
    line_e    拒绝原因码全枚举
    scope_sun The Sun 领域过滤专项观察

共用支撑在 support.py（冻结时钟 / FetchOutcome 构造器 / 路径准备）。
既有文件一律只读；本包只新增文件。
"""

__all__ = ["support", "line_a", "line_b", "line_c", "line_e", "scope_sun"]
