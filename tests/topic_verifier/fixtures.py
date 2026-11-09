"""topic_verifier 测试共享 fixture。

所有 fixture 都是**纯数据**，不访问网络、不写磁盘。
``manual_payload()`` 每次返回深拷贝，测试可以自由修改而不互相污染。
"""

from __future__ import annotations

import copy
from typing import Any

from tools.topic_verifier.manual_input import ManualBundle, load_manual_bundle
from tools.topic_verifier.models import TopicGraph

R1_TEXT = (
    "Manchester City have been charged with 115 breaches of Premier League "
    "financial rules, the league said on Monday. The club denies wrongdoing "
    "and said it will contest the charges."
)

R2_TEXT = (
    "City face 115 charges over their financial dealings, according to a "
    "statement from the Premier League. The club said it will fight the case."
)

U1_SPAN = "charged with 115 breaches of Premier League financial rules"
U2_SPAN = "City face 115 charges over their financial dealings"

AS_OF = "2026-11-09"
PUBLISHED = "2026-11-08T10:00:00Z"


def valid_review() -> dict[str, Any]:
    """六字段齐全的审核记录。"""
    return {
        "reviewer": "运营负责人",
        "reviewed_at": "2026-11-09T10:00:00+08:00",
        "reason": "核对两家媒体的原文，确认引用的是同一份联赛公告",
        "materials": ["https://www.premierleague.com/news/1"],
        "claim_ids": ["c1"],
        "conclusion": "same_root_confirmed",
        "conclusion_detail": "两段引文均指向同一份官方公告",
    }


def manual_payload() -> dict[str, Any]:
    """一份完整合法的人工结构化输入。

    覆盖全部多对多形态：

    * ``r2`` → 两个 origin（``o1`` / ``o2``）
    * ``o1`` → 两条 record、一份 ue
    * ``o2`` → 一份 record、两份 ue
    * ``u1`` → 两条 record、两个 origin、两个 element
    """
    return {
        "schema_version": "tv-manual-1",
        "topic": {
            "title": "曼城 115 项指控",
            "source_url": "https://www.premierleague.com/news/1",
            "topic_description": "英超对曼城提出 115 项财务违规指控",
            "investigation_questions": "指控是否已被独立确认|俱乐部是否回应",
            "as_of": AS_OF,
        },
        "sources": [
            {
                "record_id": "r1",
                "url": "https://www.premierleague.com/news/1",
                "publisher_id": "premierleague.com",
                "fetch_status": "manual_paste",
                "title": "City charged",
                "raw_text": R1_TEXT,
                "published": PUBLISHED,
            },
            {
                "record_id": "r2",
                "url": "https://www.bbc.co.uk/sport/football/1",
                "publisher_id": "bbc.co.uk",
                "fetch_status": "manual_paste",
                "title": "City face 115 charges",
                "raw_text": R2_TEXT,
                "published": PUBLISHED,
            },
        ],
        "evidences": [
            {
                "ue_id": "u1",
                "record_ids": ["r1", "r2"],
                "span": U1_SPAN,
            },
            {
                "ue_id": "u2",
                "record_id": "r2",
                "span": U2_SPAN,
            },
        ],
        "origins": [
            {
                "origin_id": "o1",
                "publisher_id": "premierleague.com",
                "record_ids": ["r1", "r2"],
                "underlying_evidence_ids": ["u1"],
            },
            {
                "origin_id": "o2",
                "publisher_id": "bbc.co.uk",
                "record_ids": ["r2"],
                "underlying_evidence_ids": ["u1", "u2"],
            },
        ],
        "claims": [
            {
                "claim_id": "c1",
                "claim_text": "曼城被英超指控 115 项财务违规",
                "claim_evidence_model": "FACT_ABOUT_WORLD",
                "elements": [
                    {
                        "element_id": "e1",
                        "element_type": "ACTION",
                        "value": "被指控财务违规",
                    },
                    {
                        "element_id": "e2",
                        "element_type": "COUNT",
                        "value": "115 项",
                        "is_material": True,
                    },
                ],
            }
        ],
        "links": [
            {
                "claim_id": "c1",
                "ue_id": "u1",
                "record_id": "r1",
                "element_id": "e1",
                "supporting_evidence_span": "charged with 115 breaches",
            },
            {
                "claim_id": "c1",
                "ue_id": "u1",
                "record_id": "r1",
                "element_id": "e2",
                "supporting_evidence_span": "115 breaches",
            },
            {
                "claim_id": "c1",
                "ue_id": "u2",
                "record_id": "r2",
                "element_id": "e1",
                "supporting_evidence_span": "City face 115 charges",
            },
        ],
        "relations": [
            {
                "relation_id": "rel1",
                "relation_class": "MUST_LINK",
                "relation_type": "SAME_ROOT",
                "relation_code": "ML-4",
                "from": "u1",
                "to": "u2",
                "claim_ids": ["c1"],
                "element_ids": ["e1"],
                "evidence": {
                    "proof_ids": ["pf1"],
                    "material_url": "https://www.premierleague.com/news/1",
                    "detail": "两份报道引用同一份联赛公告",
                },
                "status": "DOCUMENTED",
            }
        ],
        "independence_proofs": [
            {
                "proof_id": "pf1",
                "object_type": "REPORTING_ACQUISITION",
                "subject_id": "u1",
                "status": "HUMAN_VERIFIED",
                "review": valid_review(),
                "material_url": "https://www.premierleague.com/news/1",
            }
        ],
    }


def payload_copy() -> dict[str, Any]:
    return copy.deepcopy(manual_payload())


def load_bundle(payload: dict[str, Any] | None = None) -> ManualBundle:
    return load_manual_bundle(payload if payload is not None else manual_payload())


def build_graph() -> TopicGraph:
    return load_bundle().graph


def claim_level_relation() -> dict[str, Any]:
    """``element_ids`` 为空的关系（Q3：Claim 级关系）。"""
    rel = copy.deepcopy(manual_payload()["relations"][0])
    rel["relation_id"] = "rel_claim_level"
    rel["element_ids"] = []
    return rel
