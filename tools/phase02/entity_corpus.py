"""实体与关系专用语料（FIO-PHASE-02 D 线）。

## 为什么单独一份语料

端到端那 34 份 fixture 的标题是刻意脱敏的（"head coach"、"sporting director"），
里面没有任何人名——这是好事（避免测试依赖某个真实球员），但也意味着
「人物—俱乐部」关系一条都推不出来。D 线要求至少 10 条关系、3 组别名、
2 组易混人物、1 组同名不同人，这些都需要**带名字的语料**。

所以这里给一份 12 条的实体语料，走的是和主链路完全相同的代码路径
（claims.build → intel_store → entities.link_text → derive_relationships），
不是手写关系表。区别只在输入文本。

## 语料设计的三条约束

1. 每条都有明确主体与谓词，能推出关系；
2. 声明的实体必须能在种子表里解析出来，否则关系写不进去（这是库层校验，
   不是本文件的断言——写不进去会直接抛错）；
3. 故意包含三组歧义（Martínez / Silva / Pedro），用来验证消歧与「不合并」。
"""

TEXTS = [
    # ---- 主教练与俱乐部 ----
    ("Arsenal head coach Mikel Arteta signs new contract until 2028",
     "bbc.co.uk", "BBC Sport"),
    ("Chelsea appoint Enzo Maresca as head coach on five-year deal",
     "chelseafc.com", "Chelsea FC"),
    ("Manchester City manager Pep Guardiola agrees contract extension",
     "skysports.com", "Sky Sports"),
    # ---- 球员与俱乐部 ----
    ("Alexander Isak completes transfer to Liverpool from Newcastle",
     "bbc.co.uk", "BBC Sport"),
    ("Rodri signs new contract with Manchester City",
     "mancity.com", "Manchester City"),
    # ---- 同姓不同人：必须分别解析，不得合并 ----
    ("Aston Villa goalkeeper Emiliano Martinez out for six weeks with knee injury",
     "avfc.co.uk", "Aston Villa"),
    ("Manchester United defender Lisandro Martinez returns to training",
     "manutd.com", "Manchester United"),
    # ---- 同姓不同人（二）：Silva ----
    ("Bernardo Silva signs contract extension with Manchester City",
     "mancity.com", "Manchester City"),
    # ---- 同名不同人：Pedro ----
    ("Chelsea winger Pedro Neto signs contract extension at Stamford Bridge",
     "chelseafc.com", "Chelsea FC"),
    ("Brighton striker Joao Pedro agrees new contract with the Seagulls",
     "brightonandhovealbion.com", "Brighton"),
    # ---- 裁判与机构 ----
    ("Michael Oliver appointed to referee FA Cup final",
     "thefa.com", "The FA"),
    # ---- 经纪人与球员 ----
    ("Jorge Mendes agrees deal to represent Alexander Isak",
     "thetimes.co.uk", "The Times"),
]


def run(store):
    """跑实体语料：建主张、建证据、链实体、推关系。"""
    import hashlib

    import claims
    import entities as E

    def stable(text, n=12):
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]

    reg = E.EntityRegistry(store)
    if store.counts()["entities"] == 0:
        reg.seed()

    rows = []
    for text, domain, publisher in TEXTS:
        src = store.upsert_source(domain, name=publisher)
        # 用 sha256 而不是内置 hash()：后者按进程随机化，同一句话在两次运行
        # 里会算出不同的 URL 与 content_hash，跨进程幂等就断了（A5 要求
        # 「程序重启后读取」必须稳定）。
        digest = stable(text)
        raw = store.upsert_raw_item(
            src, url=f"https://{domain}/entity-corpus/{digest}",
            canonical_url=f"https://{domain}/entity-corpus/{digest}",
            title=text, published_at="2026-11-16T08:00:00+00:00",
            content_hash=digest, kind="entity_corpus",
            extraction_status="EXTRACTION_SUCCESS",
            payload={"note": "D 线实体语料，非新闻 fixture"})
        built = claims.build(text, "", publisher=publisher, domain=domain)
        cid = store.upsert_claim(claim_key=built["claim_key"],
                                 claim_text=built["claim_text"],
                                 claim_type=built["claim_type"],
                                 predicate=built["predicate"],
                                 subject_key=built["subject_key"])
        store.add_evidence(cid, stance="SUPPORTS", source_id=src, raw_id=raw,
                           independence_group=domain, quote=text)
        links = reg.link_text(text, claim_id=cid)
        rows.append({"text": text, "claim_key": built["claim_key"],
                     "entities": [{"canonical": h["canonical"], "type": h["type"],
                                   "method": h["method"], "id": h["entity_id"]}
                                  for h in links]})

    relations, skipped = E.derive_relationships(store, store.dump()["claims"])
    return {
        "texts": len(TEXTS),
        "entity_mentions": sum(len(r["entities"]) for r in rows),
        "resolved_mentions": sum(1 for r in rows for h in r["entities"]
                                 if h["id"]),
        "relationships": len(relations),
        "relationship_sample": relations,
        "skipped": skipped,
        "rows": rows,
        "alias_proposals": reg.propose_alias_candidates(
            ["Bernardo Silva", "David Silva", "Emiliano Martinez",
             "Lisandro Martinez", "Pedro Neto", "Joao Pedro"]),
    }
