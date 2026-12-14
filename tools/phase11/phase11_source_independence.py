"""PHASE-11 LINE A：来源独立性分析工具（独立原型，不接生产主链路）。

对一组同题报道，逐篇检查并判定其来源关系类型：
  SAME_PUBLISHER / SYNDICATED / SHARED_PRESS_RELEASE / INDEPENDENT_REPORTING / UNKNOWN

判定规则（不依赖单一阈值，多信号综合）：
  1. URL 标准化去重（同 URL = SAME_PUBLISHER）。
  2. 通讯社署名/域名 = SYNDICATED（通稿转载）。
  3. 标题/正文相似度 ≥ 阈值 = SHARED_PRESS_RELEASE（疑似同稿/通稿）。
  4. 域名不同且相似度低 = INDEPENDENT_REPORTING。
  5. 信息不足 = UNKNOWN。

本工具只读分析，不写任何业务库。
"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
from dataclasses import dataclass, field, asdict
from typing import Iterable, Optional

# 通讯社域名与署名标记（与 evidence.py 的 WIRE 口径对齐的独立副本，
# 避免本工具 import 业务模块产生副作用）。
WIRE_DOMAINS = {"reuters.com", "afp.com", "apnews.com", "ap.org", "pa.media",
                "pressassociation.com", "dpa.com", "efe.com", "ansa.it"}
WIRE_MARKERS = re.compile(
    r"\b(Reuters|AFP|AP\b|Associated Press|PA Media|Press Association|DPA|EFE)\b",
    re.I)

# 相似度阈值（对齐 evidence.REPRINT_THRESHOLD 口径，但本工具不把阈值当唯一标准）
REPRINT_THRESHOLD = 0.80
DESC_REPRINT_THRESHOLD = 0.85
RELATED_THRESHOLD = 0.40


def normalize_url(url: str) -> str:
    """URL 标准化：去 query/锚点/末尾斜杠，host 小写并去 www。"""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        p = urllib.parse.urlsplit(raw)
        host = _strip_www((p.hostname or "").lower())
        path = p.path.rstrip("/")
        return f"{host}{path}"
    except Exception:  # noqa: BLE001
        return raw


def _strip_www(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def domain_of(url: str) -> str:
    try:
        return _strip_www((urllib.parse.urlsplit(url).hostname or "").lower())
    except Exception:  # noqa: BLE001
        return ""


def _tokens(text: str) -> set:
    if not text:
        return set()
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2}


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def title_similarity(a: str, b: str) -> float:
    return _jaccard(_tokens(a), _tokens(b))


def desc_similarity(a: str, b: str) -> float:
    return _jaccard(_tokens(a), _tokens(b))


def wire_service(record: dict) -> str:
    d = domain_of(record.get("url") or "")
    if d in WIRE_DOMAINS:
        return d
    m = WIRE_MARKERS.search(record.get("title") or "")
    return m.group(1).lower() if m else ""


@dataclass
class Report:
    """单篇报道的分析记录。"""
    url: str
    title: str
    publisher: str = ""
    desc: str = ""
    source: str = ""
    norm_url: str = ""
    domain: str = ""
    wire: str = ""


@dataclass
class Verdict:
    """一组报道的来源关系判定。"""
    group_id: str
    members: list = field(default_factory=list)
    relation: str = "UNKNOWN"          # 组内关系类型
    independent_domains: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    evidence: list = field(default_factory=list)


def _classify_pair(a: Report, b: Report) -> str:
    """判定两篇报道的关系类型（返回最具体的类型）。"""
    # 同 URL 或同域名同路径 = 同一发布方的同一篇
    if a.norm_url and a.norm_url == b.norm_url:
        return "SAME_PUBLISHER"
    if a.domain and a.domain == b.domain:
        return "SAME_PUBLISHER"
    # 通讯社
    if a.wire or b.wire:
        return "SYNDICATED"
    # 相似度
    ts = title_similarity(a.title, b.title)
    ds = desc_similarity(a.desc, b.desc)
    if ts >= REPRINT_THRESHOLD:
        return "SHARED_PRESS_RELEASE"
    if len(_tokens(a.desc)) >= 8 and len(_tokens(b.desc)) >= 8 and ds >= DESC_REPRINT_THRESHOLD:
        return "SHARED_PRESS_RELEASE"
    # 域名不同且未达转载阈值 → 独立报道。
    # 注意：不能用「标题相似度必须很低」来判独立——不同媒体对同一事件的
    # 不同措辞，标题相似度天然落在 0.3~0.8 之间，这正是「独立报道」的常态。
    # 只要（1）域名不同（2）不是通讯社（3）相似度未达转载阈值，就是独立。
    if a.domain and b.domain:
        return "INDEPENDENT_REPORTING"
    return "UNKNOWN"


def analyze_group(reports: Iterable[Report], group_id: str = "") -> Verdict:
    """对一组同题报道做来源关系分析，输出判定与证据。"""
    reps = list(reports)
    v = Verdict(group_id=group_id, members=[r.url for r in reps])
    if len(reps) < 2:
        v.relation = "UNKNOWN"
        v.reasons.append("单篇报道，无法判定组内关系")
        return v

    # 逐对判定，收集独立域名
    domains = set()
    for i in range(len(reps)):
        domains.add(reps[i].domain)
        for j in range(i + 1, len(reps)):
            rel = _classify_pair(reps[i], reps[j])
            v.evidence.append({
                "pair": (reps[i].domain, reps[j].domain),
                "relation": rel,
                "title_sim": round(title_similarity(reps[i].title, reps[j].title), 3),
                "desc_sim": round(desc_similarity(reps[i].desc, reps[j].desc), 3),
            })

    # 汇总组内关系：取"最独立"的判定作为组的最终关系
    rels = [e["relation"] for e in v.evidence]
    # 优先级：INDEPENDENT > SAME_PUBLISHER/SYNDICATED/SHARED > UNKNOWN
    # 但若存在 SAME_PUBLISHER 且也存在 INDEPENDENT，说明组内既有同源又有异源
    if any(r == "INDEPENDENT_REPORTING" for r in rels) and any(
            r in ("SAME_PUBLISHER", "SYNDICATED", "SHARED_PRESS_RELEASE") for r in rels):
        v.relation = "MIXED"
    elif all(r == "SAME_PUBLISHER" for r in rels):
        v.relation = "SAME_PUBLISHER"
    elif any(r == "INDEPENDENT_REPORTING" for r in rels):
        v.relation = "INDEPENDENT_REPORTING"
    elif any(r == "SYNDICATED" for r in rels):
        v.relation = "SYNDICATED"
    elif any(r == "SHARED_PRESS_RELEASE" for r in rels):
        v.relation = "SHARED_PRESS_RELEASE"
    else:
        v.relation = "UNKNOWN"

    # 独立域名 = 去除通讯社域名后的不同域名
    v.independent_domains = sorted(
        d for d in domains if d and d not in WIRE_DOMAINS)

    if v.relation == "INDEPENDENT_REPORTING":
        v.reasons.append(f"{len(v.independent_domains)} 个不同发布方、相似度低于转载阈值 → 独立报道")
    elif v.relation == "SAME_PUBLISHER":
        v.reasons.append("同发布方（同域名/同 URL）→ 非独立来源")
    elif v.relation == "SYNDICATED":
        v.reasons.append("通讯社通稿/署名 → 转载")
    elif v.relation == "SHARED_PRESS_RELEASE":
        v.reasons.append("标题或正文高度相似（疑似同稿/通稿）→ 非独立来源")
    elif v.relation == "MIXED":
        v.reasons.append("组内同时存在同源与异源报道，需拆分后再判定")
    else:
        v.reasons.append("信息不足，无法判定")

    return v


def build_report(record: dict) -> Report:
    url = record.get("url") or ""
    return Report(
        url=url,
        title=record.get("title") or "",
        publisher=record.get("publisher") or record.get("source") or "",
        desc=record.get("desc") or "",
        source=record.get("source") or record.get("feed") or "",
        norm_url=normalize_url(url),
        domain=domain_of(url),
        wire=wire_service(record),
    )


def run_analysis(groups: dict) -> list:
    """groups: {group_id: [record, ...]}。返回 Verdict 列表（asdict）。"""
    out = []
    for gid, recs in groups.items():
        reps = [build_report(r) for r in recs]
        v = analyze_group(reps, group_id=gid)
        out.append(asdict(v))
    return out


def body_similarity(body_a: str, body_b: str) -> float:
    """正文相似度（Jaccard，去脚本/样式后的纯文本）。"""
    return _jaccard(_tokens(body_a), _tokens(body_b))


if __name__ == "__main__":
    # 自检：跑四组 PHASE-10 真实同题报道（含正文相似度验证）
    import pathlib
    bodies = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-11-EXECUTION-01/evidence/bodies")
    def load_body(prefix):
        p = bodies / f"{prefix}.txt"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    groups = {
        "Mowbray离任": [
            {"url": "https://www.bbc.co.uk/sport/football/articles/c6dx190nkvl4o",
             "title": "Blackburn boss Mowbray steps back over health issues",
             "source": "BBC", "_body": load_body("Mowbray_BBC")},
            {"url": "https://www.skysports.com/football/news/11095/13613146/tony-mowbray-steps-down-as-blackburn",
             "title": "Mowbray steps down from Blackburn due to health issues",
             "source": "SkyTransfers", "_body": load_body("Mowbray_Sky")},
            {"url": "https://www.theguardian.com/football/2026/nov/17/blackburn-rovers-tony-mowbray-steps-down-due-to-health-issues",
             "title": "Blackburn Rovers head coach Tony Mowbray steps down due to health issues",
             "source": "Guardian", "_body": load_body("Mowbray_Guardian")},
        ],
        "Rice续约": [
            {"url": "https://www.skysports.com/football/news/11095/13612986/declan-rice-contract-arsenal-midfielder",
             "title": "Rice verbally agrees new Arsenal contract", "source": "SkyTransfers",
             "_body": load_body("Rice_Sky")},
            {"url": "https://www.theguardian.com/football/2026/nov/17/declan-rice-new-arsenal-contract-jurrien-timber",
             "title": "Declan Rice agrees new Arsenal contract making him club's joint highest-paid",
             "source": "Guardian", "_body": load_body("Rice_Guardian")},
        ],
        "Pochettino": [
            {"url": "https://www.skysports.com/football/news/12040/13613427/man-utd-boss-mauricio-pochettino-to",
             "title": "Papers: Poch to appoint Man Utd's first-ever female coach", "source": "SkySports",
             "_body": load_body("Poch_Sky")},
            {"url": "https://www.theguardian.com/football/2026/nov/16/mauricio-pochettino-pep-guardiola-usmnt-manchester-united",
             "title": "Pochettino: I'd tell Guardiola to 'take it' if he's offered US coaching job",
             "source": "Guardian", "_body": load_body("Poch_Guardian")},
        ],
    }

    # 附带正文相似度（正文在 _body 字段，需在 analyze 前提取）
    results = []
    for gid, recs in groups.items():
        reps = [build_report(r) for r in recs]
        v = analyze_group(reps, group_id=gid)
        # 追加正文相似度证据
        body_ev = []
        for i in range(len(reps)):
            for j in range(i + 1, len(reps)):
                ba = recs[i].get("_body", "")
                bb = recs[j].get("_body", "")
                if ba and bb:
                    body_ev.append({
                        "pair": (reps[i].domain, reps[j].domain),
                        "body_jaccard": round(body_similarity(ba, bb), 3),
                    })
        d = asdict(v)
        d["body_evidence"] = body_ev
        results.append(d)

    print(json.dumps(results, ensure_ascii=False, indent=1))
