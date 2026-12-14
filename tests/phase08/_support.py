"""FIO-PHASE-08 测试支撑（B 线 P8-01 + C 线谓词方向 + D 线链路回归共用）。

沿用本仓库约定：phase 目录自带 `_support.py` 且**不放 __init__.py** ——
`discover -s tests` 看不到本目录，既有 1919 项基线数字不变；
PHASE-08 的新增测试用 `discover -s tests/phase08` 单独跑。

与上游的关系：
    phase06/_support.py  隔离库、环境开关、故障注入、悬挂总账（唯一实现）
    phase07/_support.py  在 phase06 之上加补丁状态探针
    本模块               在 phase07 之上加：P8-01 夹具、证据分级读取、谓词检查

为什么层层加载而不是复制：注入器与悬挂口径一旦出现两份实现，
"通过"这件事本身就不可信了。这里只增不改。
"""

import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# 三个目录都有 _support.py，按路径加载、各给独立模块名，避免 sys.modules 抢名。
P7 = _load(os.path.join(REPO, "tests", "phase07", "_support.py"), "_p7_support")
P6 = P7.P6

env = P7.env
clear_env = P7.clear_env
break_method = P7.break_method
TempCase = P7.TempCase
BridgeCase = P7.BridgeCase
scan_dict = P7.scan_dict
patch_state = P7.patch_state
read_src = P7.read_src
sha256_file = P7.sha256_file

import evidence as EV                                      # noqa: E402
import intel_bridge as IB                                  # noqa: E402
import intel_store as S                                    # noqa: E402


# ==================== P8-01 夹具（与 p8_fixture.py 同源） ====================
FEED_BBC = "https://feeds.bbci.co.uk/sport/football/rss.xml"
FEED_MIRROR = "https://www.mirror.co.uk/sport/football/rss.xml"
FEED_SKY = "https://www.skysports.com/rss/12040"
FEED_SUN = "https://www.thesun.co.uk/sport/football/feed/"

#: 五种真实形态：原发 / 同媒体无关稿 / 别家一字不差转载 / 真异源同题 / 完全无关
POOL = [
    {"link": "https://www.bbc.co.uk/sport/football/p8-a",
     "title": "Chelsea sack Enzo Maresca as head coach",
     "publisher": "BBC Sport",
     "desc": "Chelsea have sacked Enzo Maresca after a poor run.",
     "published": "2026-11-18T06:00:00+00:00", "feed_origin": FEED_BBC},
    {"link": "https://www.bbc.co.uk/sport/football/p8-b",
     "title": "Arsenal go top after late winner at Everton",
     "publisher": "BBC Sport",
     "desc": "Arsenal moved to the top of the table.",
     "published": "2026-11-18T06:05:00+00:00", "feed_origin": FEED_BBC},
    {"link": "https://www.mirror.co.uk/sport/football/p8-c",
     "title": "Chelsea sack Enzo Maresca as head coach",
     "publisher": "Mirror Football",
     "desc": "Chelsea have sacked Enzo Maresca after a poor run.",
     "published": "2026-11-18T06:10:00+00:00", "feed_origin": FEED_MIRROR},
    {"link": "https://www.skysports.com/football/p8-d",
     "title": "Maresca exit: Chelsea start search for a successor",
     "publisher": "Sky Sports",
     "desc": "Chelsea have begun looking for a replacement after Enzo Maresca left the club.",
     "published": "2026-11-18T06:20:00+00:00", "feed_origin": FEED_SKY},
    {"link": "https://www.theguardian.com/football/p8-f",
     "title": "Enzo Maresca departs Chelsea after 18 months",
     "publisher": "The Guardian",
     "desc": "Chelsea confirmed the departure of their head coach on Tuesday.",
     "published": "2026-11-18T06:25:00+00:00", "feed_origin": FEED_MIRROR},
    {"link": "https://www.thesun.co.uk/sport/football/p8-e",
     "title": "Strictly star reveals secret feud with judge",
     "publisher": "The Sun",
     "desc": "A celebrity has spoken out about backstage tension.",
     "published": "2026-11-18T06:30:00+00:00", "feed_origin": FEED_SUN},
]

CLAIM_DOMAIN = "bbc.co.uk"


def event_dict(event_id="ev_p8", title=None, refs=None):
    title = title or POOL[0]["title"]
    return {"event_id": event_id, "title": title, "article_title": title,
            "evidence_status": "MULTIPLE_INDEPENDENT_SOURCES",
            "evidence_url": POOL[0]["link"], "event_fingerprint": "p8fp",
            "event_type": "APPOINTMENT",
            "evidence_refs": refs if refs is not None else
            [{"url": it["link"], "title": it["title"]} for it in POOL],
            "domains": ["bbc.co.uk", "mirror.co.uk", "skysports.com",
                        "theguardian.com", "thesun.co.uk"]}


def claim_dict(domain=CLAIM_DOMAIN):
    return [{"title": POOL[0]["title"], "desc": POOL[0]["desc"],
             "publisher": "BBC Sport", "domain": domain}]


class WriteCase(BridgeCase):
    """把「事件 + 主张 + 一池报道」跑完写库，并给出读回工具。"""

    def write_pool(self, pool=None, claim_domain=CLAIM_DOMAIN, event_id="ev_p8"):
        pool = POOL if pool is None else pool
        ev = event_dict(event_id=event_id, refs=[
            {"url": it["link"], "title": it["title"]} for it in pool])
        self.bridge.record_scan(ev, pool, observed_at="2026-11-18T07:00:00+00:00")
        self.bridge.record_claims(ev["event_id"], claim_dict(claim_domain), pool,
                                  observed_at="2026-11-18T07:00:00+00:00")
        return self.claim_ids()

    def claim_ids(self):
        return [r["claim_id"] for r in self.store._conn.execute(
            "SELECT claim_id FROM claims ORDER BY claim_id").fetchall()]

    def evidence(self, claim_id=None):
        sql = "SELECT * FROM evidence"
        args = ()
        if claim_id:
            sql += " WHERE claim_id=?"
            args = (claim_id,)
        out = []
        for r in self.store._conn.execute(sql + " ORDER BY evidence_id", args).fetchall():
            d = dict(r)
            p = d.get("payload")
            d["payload"] = json.loads(p or "{}") if isinstance(p, str) else (p or {})
            out.append(d)
        return out

    def by_url(self, claim_id=None):
        return {e["payload"].get("url", ""): e for e in self.evidence(claim_id)}

    def stats(self):
        return self.bridge.flush_stats()


# ==================== 谓词检查（C 线只读） ====================
def claim_to_relation():
    import entities as ENT
    return dict(ENT.CLAIM_TO_RELATION)


def relationship_predicates():
    import entities as ENT
    return list(ENT.RELATIONSHIP_PREDICATES)


def predicate_of(text, desc=""):
    import claims as C
    return C.build(text, desc=desc).get("predicate", "")


if __name__ == "__main__":
    unittest.main()
