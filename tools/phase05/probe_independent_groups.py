"""A 线诊断：independent_groups 断点的逐跳取证（只读，可复跑）。

用法（在开发仓根目录）：
    PYTHONDONTWRITEBYTECODE=1 python tools/phase05/probe_independent_groups.py

它做三件事：
  1. 逐跳定位「组数」这个值在四个文件里的实际行号（源码检索，不靠报告推断）；
  2. 用真实 `event_aggregate.build_events` 算出真相，再用真实 `Bridge.record_scan`
     按 bot.py 现在的 9 键字典写一次 → 打印库里落值；
  3. 打印「库内可反推的组数」（sources.independence_group 去重）作对照。

不写任何持久库：临时目录建库，跑完即删。
"""

import os
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

import event_aggregate as EA
import intel_store as S

ENV = {"FIO_INTEL_BRIDGE_ENABLED": "1", "FIO_INTEL_CLAIMS_ENABLED": "1",
       "FIO_INTEL_ENTITIES_ENABLED": "1", "FIO_INTEL_SIGNALS_ENABLED": "1"}

BBC = {"link": "https://www.bbc.co.uk/sport/football/1",
       "title": "Chelsea sack Enzo Maresca as head coach", "publisher": "BBC Sport",
       "desc": "Chelsea have sacked Enzo Maresca.",
       "published": "2026-11-17T06:00:00+00:00",
       "feed_origin": "https://feeds.bbci.co.uk/sport/football/rss.xml"}
SUN = {"link": "https://www.thesun.co.uk/sport/football/2",
       "title": "Chelsea confirm Enzo Maresca sacking", "publisher": "The Sun",
       "desc": "Chelsea confirmed the sacking of Enzo Maresca.",
       "published": "2026-11-17T06:10:00+00:00",
       "feed_origin": "https://www.thesun.co.uk/sport/football/feed/"}
SKY = {"link": "https://www.skysports.com/football/3",
       "title": "Chelsea part company with Enzo Maresca", "publisher": "Sky Sports",
       "desc": "Chelsea have parted company with head coach Enzo Maresca.",
       "published": "2026-11-17T06:20:00+00:00",
       "feed_origin": "https://www.skysports.com/rss/12040"}


def find(path, needle, label):
    """打印第一个含 needle 的行（含行号）。找不到就明确说找不到。"""
    full = os.path.join(_REPO, path)
    with open(full, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if needle in line:
                print("  %-22s %s:%-5d %s" % (label, path, i, line.strip()[:110]))
                return i
    print("  %-22s %s 未找到 %r" % (label, path, needle))
    return None


def bot_dict(ev):
    """复刻 bot.py:4807 的 9 键字典（无 independent_groups）。"""
    return {
        "event_id": ev.get("event_id"), "title": ev.get("title"),
        "article_title": ev.get("title"),
        "evidence_status": ev.get("evidence_status") or "",
        "evidence_url": (ev.get("evidence_refs") or [{}])[0].get("url", ""),
        "event_fingerprint": ev.get("event_fingerprint") or "",
        "event_type": ev.get("event_type") or "",
        "evidence_refs": ev.get("evidence_refs") or [],
        "domains": ev.get("domains") or [],
    }


def main():
    print("=" * 78)
    print("[1] 值在四个文件里的实际位置（源码检索）")
    print("=" * 78)
    find("event_aggregate.py", "independent_groups=independent",
         "聚合层产出组数")
    find("bot.py", "def _event_domains", "bot 唯一同族补算函数")
    find("bot.py", "_scan_stats = _bridge.record_scan(", "bot 调用桥接")
    find("bot.py", '"domains": _event_domains(event, program_records)', "bot 传的域")
    find("intel_bridge.py", 'independent_groups=int(prod_event.get(', "桥接读取组数")
    find("intel_store.py", "independent_groups=MAX(events.independent_groups", "库存取策略")
    print()

    print("=" * 78)
    print("[2] bot.py 实际传给 record_scan 的键（从源码里抠出来）")
    print("=" * 78)
    with open(os.path.join(_REPO, "bot.py"), encoding="utf-8") as f:
        lines = f.readlines()
    start = next(i for i, l in enumerate(lines) if "_scan_stats = _bridge.record_scan(" in l)
    seg = []
    for l in lines[start:start + 16]:
        seg.append(l.rstrip())
        if l.strip() == "},":
            break
    keys = [s.strip().split(":")[0].strip('"') for s in seg if s.strip().startswith('"')]
    for s in seg:
        print("  " + s)
    print("  → 键数 = %d：%s" % (len(keys), keys))
    print("  → 含 independent_groups ? %s" % ("是" if "independent_groups" in keys else "**否**"))
    print()

    print("=" * 78)
    print("[3] 真实聚合 vs 真实桥接写库")
    print("=" * 78)
    tmp = tempfile.mkdtemp(prefix="fio_p5_probe_")
    try:
        for name, items in (("1 组", [BBC]), ("2 组", [BBC, SUN]), ("3 组", [BBC, SUN, SKY])):
            events, _ = EA.build_events(items)
            ev = events[0]
            print("\n  --- %s ---" % name)
            print("  聚合层 independent_groups = %d ｜ evidence_status = %s ｜ domains = %s"
                  % (ev["independent_groups"], ev["evidence_status"], ev["domains"]))

            for mode, payload in (("bot 现状（9 键）", bot_dict(ev)),):
                os.environ.update(ENV)
                db = os.path.join(tmp, "i_%s.db" % abs(hash(name)))
                os.environ["FIO_INTEL_DB_PATH"] = db
                import intel_bridge as IB
                b = IB.Bridge(db_path=db)
                b.open()
                st = b.record_scan(dict(payload), items,
                                   observed_at="2026-11-17T09:00:00+00:00")
                row = b._store.get_event(st["resolved_event_id"])
                print("  %-16s → 库里 independent_groups = %d"
                      % (mode, row["independent_groups"]))
                b.close()

            os.environ.update(ENV)
            db2 = os.path.join(tmp, "f_%s.db" % abs(hash(name)))
            os.environ["FIO_INTEL_DB_PATH"] = db2
            import intel_bridge as IB
            b = IB.Bridge(db_path=db2)
            b.open()
            fixed = dict(bot_dict(ev), independent_groups=ev["independent_groups"])
            st = b.record_scan(fixed, items, observed_at="2026-11-17T09:00:00+00:00")
            row = b._store.get_event(st["resolved_event_id"])
            distinct = b._store._conn.execute(
                "SELECT COUNT(DISTINCT independence_group) FROM sources").fetchone()[0]
            print("  %-16s → 库里 independent_groups = %d ｜ 库内域名组数 = %d"
                  % ("补上字段后", row["independent_groups"], distinct))
            b.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        for k in list(ENV) + ["FIO_INTEL_DB_PATH"]:
            os.environ.pop(k, None)

    print()
    print("=" * 78)
    print("[4] 结论")
    print("=" * 78)
    print("  组数在聚合层算对了，在 bot.py 的 9 键字典里没有这一项，")
    print("  桥接取不到 → 写 0；库里 ON CONFLICT 用 MAX() 只增不减 → 永久 0。")
    print("  正确的数字其实已经在 model_result['evidence_sources_count'] 里")
    print("  （证据引擎同一个 verdict 的 count），bot.py 只是没往下传。")


if __name__ == "__main__":
    main()
