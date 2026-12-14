#!/usr/bin/env python3
"""PRODUCT-INTEL-01 · B 线：来源情报体系。

任务要求：建立来源登记数据的机器可读导出；字段**优先复用现有结构**；
如果现有代码没有可信度或独立性字段，**不得假装已经实现**。

核对结果（写进产物，不靠记忆）
------------------------------
feed_registry.FEEDS 每条实际只有这些键：
    source_id / feed_url / publisher / domain / sport_category /
    source_scope / enabled / verification_status / verified_at /
    verification_evidence / note

→ 没有「可信度」字段，没有「独立性分组」字段，也没有显式「采集方式」字段。
   但**知识本身是存在的**：evidence.py 里已有
   OFFICIAL_DOMAINS / TIER1_DOMAINS / LOW_TRUST_DOMAINS / WIRE_DOMAINS 四张域名表，
   以及 classify_source() 这个分级函数。

所以本线的"最小增量"不是发明一套评分体系，而是
**把 evidence.py 已有的域名分级投影到来源登记表**，让两处不再各说各话。
"""

from __future__ import annotations

import json
import pathlib
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import evidence as ev  # noqa: E402
import feed_registry as feeds  # noqa: E402
from tools.product_intel import samples  # noqa: E402

# 任务书列的八个目标字段 → 现状
FIELD_AUDIT = [
    ("source_id", "有", "feed_registry.FEEDS[].source_id"),
    ("名称", "有", "feed_registry.FEEDS[].publisher"),
    ("域名", "有", "feed_registry.FEEDS[].domain"),
    ("来源类型", "无", "登记表无「媒体类型」字段；sport_category 是体育领域，不是媒体类型"),
    ("领域范围", "有", "feed_registry.FEEDS[].source_scope（football_only/mixed_sport/unknown）"
                       " + sport_category"),
    ("可信度", "部分", "登记表没有；但 evidence.classify_source() 可按域名给出 "
                       "OFFICIAL/TIER1/LOW_TRUST/AGGREGATOR/UNKNOWN"),
    ("独立性分组", "部分", "登记表没有；但 evidence.WIRE_DOMAINS + "
                          "_wire_service() 已能把通讯社归为同一原始来源"),
    ("采集方式", "隐含", "全部为 RSS；体现在 feed_url 与 feed_registry.RSS_FEEDS，"
                        "但无显式字段"),
    ("状态", "有", "feed_registry.FEEDS[].enabled + verification_status + verified_at"),
]


def _independence_group(domain: str) -> str:
    """推导独立性分组：通讯社归到同一个 wire 组，其余按域名各自成组。

    这不是新造规则——它直接读 evidence._wire_service 背后的 WIRE_DOMAINS，
    与 independent_sources() 的分组口径一致。
    """
    base = ev.registrable_domain(domain) if hasattr(ev, "registrable_domain") else domain
    for w in ev.WIRE_DOMAINS:
        if base == w or base.endswith("." + w):
            return f"wire:{w}"
    return f"domain:{base}"


def export_registry() -> list[dict]:
    rows = []
    for f in feeds.FEEDS:
        dom = f.get("domain") or ""
        rows.append({
            "source_id": f.get("source_id"),
            "publisher": f.get("publisher"),
            "domain": dom,
            "feed_url": f.get("feed_url"),
            "source_scope": f.get("source_scope"),
            "sport_category": f.get("sport_category"),
            "enabled": f.get("enabled"),
            "verification_status": f.get("verification_status"),
            "verified_at": f.get("verified_at"),
            "note": f.get("note") or "",
            # 以下两项来自本次增量：由 evidence 既有域名表投影得到
            "credibility_tier": ev.classify_source(dom),
            "independence_group": _independence_group(dom),
            "credibility_source": "evidence.classify_source()",
            "independence_source": "evidence.WIRE_DOMAINS（经 _independence_group 推导）",
        })
    return rows


def validate_with_samples(rows: list[dict]) -> dict:
    """用本地 12 条样例验证这套导出是否"能用"，而不是只导出不用。"""
    by_domain = {r["domain"]: r for r in rows}
    used = []
    for s in samples.SAMPLES:
        dom = ev._host(s["link"])
        reg = by_domain.get(dom)
        used.append({
            "fixture_id": s["fixture_id"],
            "domain": dom,
            "registered": reg is not None,
            "credibility_tier": (reg or {}).get("credibility_tier") or ev.classify_source(dom),
            "independence_group": (reg or {}).get("independence_group")
                                  or _independence_group(dom),
        })

    # 分组是否有意义：通讯社转载应落进同一组
    groups = {}
    for u in used:
        groups.setdefault(u["independence_group"], []).append(u["fixture_id"])

    # 独立性验证：拿 three independent domains + wire reprints 对照
    wire_domains = ["reuters.com", "mirror.co.uk", "express.co.uk"]
    wire_groups = {_independence_group(d): ev.classify_source(d) for d in wire_domains}
    wire_collapsed = len({g for g in wire_groups if g.startswith("wire:")}) == 1

    return {
        "sample_domains": used,
        "groups": groups,
        "distinct_groups": len(groups),
        "tier_distribution": _dist(used, "credibility_tier"),
        "wire_check": {
            "domains": wire_domains,
            "groups": wire_groups,
            "all_wire_shares_one_group": wire_collapsed,
        },
        "unregistered_domains": sorted({u["domain"] for u in used if not u["registered"]}),
    }


def _dist(rows, key):
    out = {}
    for r in rows:
        out[r[key]] = out.get(r[key], 0) + 1
    return out


def incremental_design() -> dict:
    return {
        "principle": "不新建评分体系。把 evidence.py 已有的域名分级投影到来源登记表。",
        "fields_to_add": [
            {
                "field": "credibility_tier",
                "type": "str（枚举 OFFICIAL/TIER1/LOW_TRUST/AGGREGATOR/UNKNOWN）",
                "required": False,
                "derivation": "evidence.classify_source(domain)",
                "note": "缺省由域名推导；允许人工覆盖（例如经确认的记者个体号）",
            },
            {
                "field": "independence_group",
                "type": "str（wire:<agency> 或 domain:<registrable-domain>）",
                "required": False,
                "derivation": "WIRE_DOMAINS 命中→wire 组；否则按可注册域名成组",
                "note": "与 evidence.independent_sources() 口径一致，避免两处规则漂移",
            },
            {
                "field": "collection_method",
                "type": "str（缺省 rss）",
                "required": False,
                "derivation": "现有源全部为 RSS，显式化以便将来区分 api/manual",
                "note": "非必须，但对「采集方式」字段的显式化有价值",
            },
        ],
        "migration_cost": "三字段均有缺省推导，存量 19 条无需手填即可生效",
        "risk": "低：只增加只读字段，不改采集行为；但若要作为闸门依据，"
                "需先与 evidence 的分级对齐测试",
        "not_doing": [
            "不引入 0-100 的可信度打分：现有体系是分级不是打分，"
            "新增打分会导致两套口径并存",
            "不给来源增加「权重」参与排序：importance 已有自己的输入，"
            "叠加来源权重会改变既有排序结果",
        ],
    }


def run() -> dict:
    rows = export_registry()
    val = validate_with_samples(rows)
    scopes = _dist(rows, "source_scope")
    verified = _dist(rows, "verification_status")

    return {
        "line": "B",
        "title": "来源情报体系",
        "registry_source": "feed_registry.FEEDS",
        "registry_count": len(rows),
        "field_audit": [{"field": f, "status": s, "evidence": e} for f, s, e in FIELD_AUDIT],
        "sources": rows,
        "distributions": {
            "source_scope": scopes,
            "verification_status": verified,
            "credibility_tier": _dist(rows, "credibility_tier"),
        },
        "validation": val,
        "incremental_design": incremental_design(),
    }


def main(argv=None) -> int:
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print("\n" + "=" * 100)
    print(f"来源登记 {out['registry_count']} 条 | scope={out['distributions']['source_scope']}")
    print(f"可信度分布（按 evidence 投影）：{out['distributions']['credibility_tier']}")
    print("-" * 100)
    print(f"{'source_id':<22}{'publisher':<20}{'domain':<24}{'tier':<12}{'independence_group'}")
    print("-" * 100)
    for r in out["sources"]:
        print(f"{r['source_id']:<22}{(r['publisher'] or '')[:19]:<20}{r['domain']:<24}"
              f"{r['credibility_tier']:<12}{r['independence_group']}")
    print("=" * 100)
    v = out["validation"]
    print(f"样例域名落库：{sum(1 for u in v['sample_domains'] if u['registered'])}"
          f"/{len(v['sample_domains'])} 已登记")
    print(f"未登记域名：{v['unregistered_domains']}")
    print(f"通讯社同组校验：{v['wire_check']['all_wire_shares_one_group']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
