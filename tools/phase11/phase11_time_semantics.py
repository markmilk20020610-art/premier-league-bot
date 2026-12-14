"""PHASE-11 LINE C：关系时间语义标准化与校验（独立模块）。

目标：纠正 PHASE-09 把「源站发布时间」用于「关系有效时间」的语义错配。

统一字段定义（契约）：
  source_published_at : 来源发布时间（raw_items.published_at）
  event_occurred_at   : 事件实际发生时间（现有 Schema 缺失）
  recorded_at         : 系统记录时间（raw_items.first_seen_at）
  observed_at         : 唯一语义 = 系统观测/记录时间（不因调用方而变）
  valid_from          : 关系实际生效时间
  valid_to            : 关系实际终止时间

时间证据等级：
  VERIFIED_EVENT_TIME / SOURCE_PUBLICATION_TIME_ONLY /
  APPROXIMATE_EVENT_TIME / UNKNOWN

规则（本批强制）：
  - 不得用 source_published_at 自动填充 valid_from/valid_to
  - 不得用 first_seen_at 冒充事件发生时间
  - 无法确认实际时间时保留 UNKNOWN
  - 保留原始时区 + 标准化 UTC 值
  - 不因时区归一改变原始时间含义
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional


@dataclass
class TimeValue:
    raw: str = ""                 # 原始字符串（保留）
    normalized_utc: str = ""      # 标准化 UTC（ISO 8601 Z 结尾）
    has_timezone: bool = False    # 是否含时区信息
    is_valid: bool = False        # 是否可解析
    parse_error: str = ""         # 解析错误


@dataclass
class TimeCheckResult:
    field_name: str = ""
    raw: str = ""
    normalized_utc: str = ""
    evidence_grade: str = "UNKNOWN"   # VERIFIED_EVENT_TIME / SOURCE_PUBLICATION_TIME_ONLY / APPROXIMATE_EVENT_TIME / UNKNOWN
    issues: list = field(default_factory=list)


# 支持的时区格式正则
_RE_Z = re.compile(r"Z$", re.I)
_RE_OFFSET_COLON = re.compile(r"[+-]\d{2}:\d{2}$")
_RE_OFFSET_NOCOLON = re.compile(r"[+-]\d{4}$")
_RE_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_time(raw: str) -> TimeValue:
    """解析时间字符串，返回 TimeValue（含原始、UTC 归一、时区信息）。"""
    tv = TimeValue(raw=(raw or "").strip())
    s = tv.raw
    if not s:
        tv.parse_error = "空值"
        return tv

    # 判断时区
    if _RE_Z.search(s):
        tv.has_timezone = True
        s2 = s[:-1] + "+00:00"
    elif _RE_OFFSET_COLON.search(s):
        tv.has_timezone = True
        s2 = s
    elif _RE_OFFSET_NOCOLON.search(s):
        # +0000 → +00:00
        tv.has_timezone = True
        s2 = s[:-5] + s[-5:-2] + ":" + s[-2:]
    elif _RE_DATE_ONLY.match(s):
        tv.has_timezone = False
        s2 = s
    else:
        # 无时区的时间串，尝试按 naive 解析
        tv.has_timezone = False
        s2 = s

    try:
        dt = datetime.fromisoformat(s2)
        if dt.tzinfo is None:
            # 无时区：不伪造时区，只标记。归一值保留原始（不擅自假设 UTC）
            tv.normalized_utc = dt.isoformat()
            tv.is_valid = True
            tv.parse_error = "无时区（未假设 UTC）"
        else:
            dt_utc = dt.astimezone(timezone.utc)
            tv.normalized_utc = dt_utc.isoformat().replace("+00:00", "Z")
            tv.is_valid = True
    except ValueError as e:
        tv.parse_error = f"非法时间: {e}"
    return tv


def normalize(raw: str) -> str:
    """返回标准化 UTC 字符串（Z 结尾）；无时区则返回原始；非法返回空。"""
    tv = parse_time(raw)
    return tv.normalized_utc if tv.is_valid else ""


def grade_time(source_published_at: str = "", event_occurred_at: str = "",
               valid_field: str = "") -> str:
    """判断 valid_from/valid_to 的时间证据等级。

    返回：VERIFIED_EVENT_TIME / SOURCE_PUBLICATION_TIME_ONLY /
          APPROXIMATE_EVENT_TIME / UNKNOWN
    """
    if event_occurred_at:
        return "VERIFIED_EVENT_TIME"
    if valid_field and source_published_at and valid_field == source_published_at:
        # valid 值直接等于源站发布时间 → 报道时间冒充事件时间
        return "SOURCE_PUBLICATION_TIME_ONLY"
    if source_published_at:
        return "APPROXIMATE_EVENT_TIME"
    return "UNKNOWN"


@dataclass
class RelationshipTimeAudit:
    """对一条关系的 valid_from/valid_to 做语义校验。"""
    valid_from: str = ""
    valid_to: str = ""
    source_published_from: str = ""   # 任命报道发布时间
    source_published_to: str = ""     # 离任报道发布时间
    event_occurred_from: str = ""     # 事件实际时间（通常未知）
    event_occurred_to: str = ""

    def audit(self) -> dict:
        issues = []
        vf = parse_time(self.valid_from)
        vt = parse_time(self.valid_to)

        # 1. valid_from 是否错误引用报道时间
        if self.valid_from and self.source_published_from and self.valid_from == self.source_published_from:
            issues.append("valid_from 直接等于任命报道发布时间（报道时间冒充事件时间）")

        # 2. valid_to 是否错误引用报道时间
        if self.valid_to and self.source_published_to and self.valid_to == self.source_published_to:
            issues.append("valid_to 直接等于离任报道发布时间（报道时间冒充事件时间）")

        # 3. valid_to 早于 valid_from
        if vf.is_valid and vt.is_valid and vf.has_timezone and vt.has_timezone:
            if vt.normalized_utc and vf.normalized_utc and vt.normalized_utc < vf.normalized_utc:
                issues.append("valid_to 早于 valid_from（时间倒置）")

        # 4. 缺时区
        if vf.raw and not vf.has_timezone:
            issues.append("valid_from 缺少时区")
        if vt.raw and not vt.has_timezone:
            issues.append("valid_to 缺少时区")

        # 5. 时区格式不统一（Z vs +0000）
        if vf.raw and vt.raw and vf.has_timezone and vt.has_timezone:
            vf_z = bool(_RE_Z.search(vf.raw))
            vt_z = bool(_RE_Z.search(vt.raw))
            if vf_z != vt_z:
                issues.append("时区格式不统一（Z 与 +0000 混用）")

        # 6. 事件时间未知
        if not self.event_occurred_from and self.valid_from:
            issues.append("任命事件实际时间未知（event_occurred_at 缺失），valid_from 依据不足")
        if not self.event_occurred_to and self.valid_to:
            issues.append("离任事件实际时间未知（event_occurred_at 缺失），valid_to 依据不足")

        grade_from = grade_time(self.source_published_from, self.event_occurred_from, self.valid_from)
        grade_to = grade_time(self.source_published_to, self.event_occurred_to, self.valid_to)

        return {
            "valid_from": self.valid_from,
            "valid_to": self.valid_to,
            "valid_from_grade": grade_from,
            "valid_to_grade": grade_to,
            "valid_from_utc": normalize(self.valid_from),
            "valid_to_utc": normalize(self.valid_to),
            "issues": issues,
            "ok": len(issues) == 0,
        }


if __name__ == "__main__":
    # 自检：PHASE-09 的真实样本（报道时间冒充事件时间）
    print("=== PHASE-09 样本审计 ===")
    audit = RelationshipTimeAudit(
        valid_from="2024-06-03T14:18:27.641Z",
        valid_to="2026-01-01T12:20:03.028Z",
        source_published_from="2024-06-03T14:18:27.641Z",  # = valid_from（报道时间）
        source_published_to="2026-01-01T12:20:03.028Z",    # = valid_to（报道时间）
        # event_occurred_from/to 留空 = 未知
    )
    import json
    print(json.dumps(audit.audit(), ensure_ascii=False, indent=1))

    print("\n=== 时间解析自检 ===")
    for s in ["2024-06-03T14:18:27.641Z", "2024-06-03T15:00:00+0000",
              "2024-06-03T15:00:00+00:00", "2024-06-03", "", "not-a-time"]:
        tv = parse_time(s)
        print(f"  {s!r:30s} => valid={tv.is_valid} tz={tv.has_timezone} utc={tv.normalized_utc!r} err={tv.parse_error}")
