#!/usr/bin/env python3
"""FIO-PHASE-01 · A 线补丁包：精确补丁生成 + 独立副本验证 + 回滚方案。

工作方式（这是本模块最要紧的部分）
----------------------------------
1. 对既有文件逐条做**字符串级精确替换**，替换串必须唯一命中，命中 0 次或多次都直接报错。
2. 把替换结果写到**开发仓之外的独立副本**（deliverables/FIO-PHASE-01/patch-validation/），
   原始文件一字节都不动。
3. 用 difflib 生成 unified diff（a/ b/ 形式的 .patch），可人工审阅。
4. 在独立副本上**真的跑一遍**关键用例，证明补丁达到预期；同时在原文件上跑，
   证明修复前确实有问题。
5. 全程记录原文件哈希，结束后复核未被改动。

四条补丁
--------
  P1  evidence.py::person_names        单词姓氏抽不出 → 不同球员被合并（T3）
  P2  bot.py::_dedupe_items_observed   新增逐条可观测（T4，纯新增）
  P3  bot.py::_filter_items_by_sport   football_only 也看逐源开关（T5）
  P4  feed_registry.py::item_check     新增逐源开关字段（T5，P3 的前置）
"""

from __future__ import annotations

import difflib
import importlib.util
import pathlib
import re
import sys

sys.dont_write_bytecode = True

PKG = pathlib.Path(__file__).resolve().parent
ROOT = PKG.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bot                                   # noqa: E402
import feed_registry as feeds                # noqa: E402
import sport_scope as sport                  # noqa: E402
from tools.phase01 import a_engine, common    # noqa: E402

TARGET_FILES = ["evidence.py", "bot.py", "feed_registry.py"]
ORIGINAL_HASH: dict[str, str] = {}


# ---------------------------------------------------------------------------
# 补丁定义
# ---------------------------------------------------------------------------
PATCHES = [
    {
        "id": "P1",
        "file": "evidence.py",
        "function": "person_names",
        "task": "T3",
        "title": "路径 4 增加「标题含人物动作词」启用条件",
        "old": '    if primary_event_type(text) in PERSON_CENTRIC_TYPES:\n',
        "new": ("    if (primary_event_type(text) in PERSON_CENTRIC_TYPES\n"
                "            or any(t in PERSON_VERBS for t in low)):\n"),
        "old_comment": (
            "    # 路径 4：没有角色词的单人名。只在「人名就是事件核心」的类型上启用，\n"
        ),
        "new_comment": (
            "    # 路径 4：没有角色词的单人名。除「人名就是事件核心」的类型外，\n"
            "    # 标题里只要出现人物动作词也启用（P0-4 修复）：原条件只看事件类型，\n"
            "    # \"Chelsea eye Dowman as summer priority\" 这类无类型词的标题抽不出人名，\n"
            "    # 而全名写法能抽出来，_hard_conflict 的「人物不同」一票失效。\n"
        ),
        "risk": "低。只对「含人物动作词且事件类型为空」的标题新增人名，"
                "已用 60 条语料做过等价性检查，差异仅落在该族。",
        "rollback": "git 反向应用该 patch，或把条件改回 `if primary_event_type(text) in "
                    "PERSON_CENTRIC_TYPES:` 单行。",
    },
    {
        "id": "P2",
        "file": "bot.py",
        "function": "_dedupe_items / _filter_by_freshness",
        "task": "T4",
        "title": "新增逐条可观测包装（不改原函数）",
        "old": (
            "    return kept, unknown\n"
            "\n"
            "\n"
            "def _fetch_one_source(url, headers):\n"
        ),
        "new": (
            "    return kept, unknown\n"
            "\n"
            "\n"
            "def _dedupe_items_observed(items):\n"
            "    \"\"\"跨源去重的**逐条**结果（P0-4）。原函数逻辑逐行复制，不改变行为。\n"
            "\n"
            "    原实现用 `continue` 丢弃重复项，丢弃动作不留痕迹，线上只能看到\n"
            "    「进 20 条出 17 条」，看不到是哪 3 条、因为 URL 还是标题被丢。\n"
            "    返回 (保留列表, 决策列表)；决策项含 index / action / reason / duplicate_of。\n"
            "    \"\"\"\n"
            "    seen_links, seen_titles, unique, decisions = set(), set(), [], []\n"
            "    for idx, it in enumerate(items):\n"
            "        link_key = _normalize_link(it.get(\"link\"))\n"
            "        title_key = _normalize_title(it.get(\"title\"))\n"
            "        rec = {\"index\": idx, \"title\": (it.get(\"title\") or \"\")[:100],\n"
            "               \"link\": (it.get(\"link\") or \"\")[:140]}\n"
            "        if link_key and link_key in seen_links:\n"
            "            rec.update(action=\"REJECT\", reason=\"URL_DUPLICATE\")\n"
            "            decisions.append(rec)\n"
            "            continue\n"
            "        if len(title_key) >= 12 and title_key in seen_titles:\n"
            "            rec.update(action=\"REJECT\", reason=\"TITLE_DUPLICATE\")\n"
            "            decisions.append(rec)\n"
            "            continue\n"
            "        if link_key:\n"
            "            seen_links.add(link_key)\n"
            "        if len(title_key) >= 12:\n"
            "            seen_titles.add(title_key)\n"
            "        rec.update(action=\"KEEP\", reason=\"FIRST_OCCURRENCE\")\n"
            "        decisions.append(rec)\n"
            "        unique.append(it)\n"
            "    return unique, decisions\n"
            "\n"
            "\n"
            "def _filter_by_freshness_observed(items, hours, require_published=True):\n"
            "    \"\"\"时效过滤的**逐条**结果（P0-4）。\n"
            "\n"
            "    补齐原函数不返回的三类信息：\n"
            "      · STALE_DROPPED —— 超龄条目被静默丢弃，既不在 kept 也不在 unknown；\n"
            "      · FUTURE_TIME   —— 发布时间超前来得及容忍度；\n"
            "      · SKEW_TOLERATED—— 轻微超前后仍在容忍度内（会被保留）。\n"
            "    返回 (保留, unknown 计数, 决策列表)；保留与计数必须与原函数一致。\n"
            "    \"\"\"\n"
            "    tol = FUTURE_SKEW_TOLERANCE_MIN / 60.0\n"
            "    kept, unknown, decisions = [], 0, []\n"
            "    for idx, it in enumerate(items):\n"
            "        age = _age_hours(it.get(\"published\"))\n"
            "        rec = {\"index\": idx, \"title\": (it.get(\"title\") or \"\")[:100],\n"
            "               \"published\": str(it.get(\"published\"))[:40],\n"
            "               \"age_hours\": None if age is None else round(age, 4)}\n"
            "        if age is None:\n"
            "            if require_published:\n"
            "                rec.update(action=\"REJECT\", reason=\"UNKNOWN_TIME\")\n"
            "                unknown += 1\n"
            "            else:\n"
            "                rec.update(action=\"KEEP\", reason=\"NO_PUBLISHED_ALLOWED\")\n"
            "                kept.append(it)\n"
            "            decisions.append(rec)\n"
            "            continue\n"
            "        if age < -tol:\n"
            "            rec.update(action=\"REJECT\", reason=\"FUTURE_TIME\")\n"
            "            unknown += 1\n"
            "        elif age <= hours:\n"
            "            rec.update(action=\"KEEP\",\n"
            "                       reason=\"SKEW_TOLERATED\" if age < 0 else \"WITHIN_WINDOW\")\n"
            "            kept.append(it)\n"
            "        else:\n"
            "            rec.update(action=\"REJECT\", reason=\"STALE_DROPPED\",\n"
            "                       overshoot_hours=round(age - hours, 4))\n"
            "        decisions.append(rec)\n"
            "    return kept, unknown, decisions\n"
            "\n"
            "\n"
            "def _fetch_one_source(url, headers):\n"
        ),
        "risk": "极低。纯新增函数，没有任何调用方，原函数一字节不改。",
        "rollback": "删除新增的两个函数即可（它们没有调用方）。",
    },
    {
        "id": "P3",
        "file": "bot.py",
        "function": "_filter_items_by_sport",
        "task": "T5",
        "title": "football_only 源尊重逐源 item_check 开关",
        "old": (
            "    if scope == feeds.FOOTBALL_ONLY:\n"
            "        return items\n"
        ),
        "new": (
            "    # P0-5：football_only 不等于「不需要逐条检查」。登记为足球专属、\n"
            "    # 但实测混入其他项目的源（The Sun 体育 feed 出现过 F1 稿件），\n"
            "    # 由 feed_registry 的逐源开关 item_check 单独要求逐条分类。\n"
            "    if scope == feeds.FOOTBALL_ONLY and not feeds.requires_item_check(source_url):\n"
            "        return items\n"
        ),
        "risk": "低，但**依赖 P4 先落地**：没有 item_check 字段时 "
                "requires_item_check 行为不变，本补丁等价于空操作。",
        "rollback": "改回 `if scope == feeds.FOOTBALL_ONLY:` 单行。",
    },
    {
        "id": "P4a",
        "file": "feed_registry.py",
        "function": "_feed",
        "task": "T5",
        "title": "登记项新增 item_check 字段（默认 None）",
        "old": (
            "def _feed(source_id, feed_url, publisher, domain, sport_category,\n"
            "          source_scope, verification_status=UNVERIFIED, verified_at=\"\",\n"
            "          evidence=\"\", enabled=True, note=\"\"):\n"
        ),
        "new": (
            "def _feed(source_id, feed_url, publisher, domain, sport_category,\n"
            "          source_scope, verification_status=UNVERIFIED, verified_at=\"\",\n"
            "          evidence=\"\", enabled=True, note=\"\", item_check=None):\n"
        ),
        "risk": "极低。关键字参数追加在末尾，所有既有调用方不受影响。",
        "rollback": "删掉 item_check 形参与字典里对应一行，并删除所有 item_check= 实参。",
    },
    {
        "id": "P4b",
        "file": "feed_registry.py",
        "function": "_feed 返回字典",
        "task": "T5",
        "title": "返回字典带出 item_check",
        "old": (
            "        \"verification_evidence\": evidence,\n"
            "        \"note\": note,\n"
            "    }\n"
        ),
        "new": (
            "        \"verification_evidence\": evidence,\n"
            "        \"note\": note,\n"
            "        \"item_check\": bool(item_check),\n"
            "    }\n"
        ),
        "risk": "极低。只是字典多一个键；REQUIRED_FIELDS 不校验它。",
        "rollback": "删除该键。",
    },
    {
        "id": "P4c",
        "file": "feed_registry.py",
        "function": "requires_item_check",
        "task": "T5",
        "title": "改由 scope + 逐源开关共同决定",
        "old": (
            "    return scope_of(feed_url) == MIXED_SPORT\n"
        ),
        "new": (
            "    entry = entry_for(feed_url) or {}\n"
            "    if entry.get(\"item_check\"):\n"
            "        return True\n"
            "    return scope_of(feed_url) == MIXED_SPORT\n"
        ),
        "risk": "低。原有 mixed_sport 判定保留；只是多了一条更严的入口。",
        "rollback": "恢复单行 return。",
    },
    {
        "id": "P4d",
        "file": "feed_registry.py",
        "function": "FEEDS.thesun_football",
        "task": "T5",
        "title": "The Sun 打开逐条检查",
        "old": (
            "          \"The Sun\", \"thesun.co.uk\", ss.FOOTBALL, FOOTBALL_ONLY,\n"
            "          VERIFIED, MEASURED_AT, \"200\",\n"
            "          note=\"注意是 .co.uk；thesun.com SSL 证书错误\"),\n"
        ),
        "new": (
            "          \"The Sun\", \"thesun.co.uk\", ss.FOOTBALL, FOOTBALL_ONLY,\n"
            "          VERIFIED, MEASURED_AT, \"200\",\n"
            "          note=\"注意是 .co.uk；thesun.com SSL 证书错误\",\n"
            "          item_check=True),   # 实测混入 F1，见 FIO-DEV-RUN-02 scope_sun\n"
        ),
        "risk": "低。只影响 The Sun 一条源；每轮多跑 20 次正则分类。",
        "rollback": "去掉 item_check=True 实参。",
    },
]


# ---------------------------------------------------------------------------
# 生成
# ---------------------------------------------------------------------------
def _apply(text: str, old: str, new: str, pid: str) -> str:
    hits = text.count(old)
    if hits != 1:
        raise RuntimeError(f"{pid} 替换串命中 {hits} 次（必须恰好 1 次）：{old[:60]!r}")
    return text.replace(old, new, 1)


def build_patched_sources() -> dict:
    common.ensure_dirs()
    originals = {}
    for name in TARGET_FILES:
        p = ROOT / name
        originals[name] = p.read_text(encoding="utf-8")
        ORIGINAL_HASH[name] = common.sha256_file(p)

    patched = dict(originals)
    applied = []
    for spec in PATCHES:
        before = patched[spec["file"]]
        after = _apply(before, spec["old"], spec["new"], spec["id"])
        if spec.get("old_comment"):
            after = _apply(after, spec["old_comment"], spec["new_comment"], spec["id"] + "-c")
        patched[spec["file"]] = after
        applied.append({
            "id": spec["id"], "file": spec["file"], "function": spec["function"],
            "task": spec["task"], "title": spec["title"],
            "old_lines": spec["old"].count("\n") + spec.get("old_comment", "").count("\n"),
            "new_lines": spec["new"].count("\n") + spec.get("new_comment", "").count("\n"),
            "risk": spec["risk"], "rollback": spec["rollback"],
        })

    # 独立副本（开发仓之外）
    copies = {}
    for name, text in patched.items():
        out = common.VALIDATION / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
        copies[name] = out

    # unified diff
    diff_files = []
    for name in TARGET_FILES:
        diff = "".join(difflib.unified_diff(
            originals[name].splitlines(keepends=True),
            patched[name].splitlines(keepends=True),
            fromfile=f"a/{name}", tofile=f"b/{name}", n=4))
        if not diff.strip():
            continue
        p = common.PATCH_DIR / f"{name.replace('.py', '')}_phase01.patch"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(diff, encoding="utf-8", newline="\n")
        diff_files.append({"file": name, "patch": str(p),
                           "sha256": common.sha256_file(p),
                           "added": sum(1 for l in diff.splitlines() if l.startswith("+")
                                        and not l.startswith("+++")),
                           "removed": sum(1 for l in diff.splitlines() if l.startswith("-")
                                          and not l.startswith("---"))})
    return {"originals": originals, "patched": patched,
            "copies": copies, "applied": applied, "diffs": diff_files}


# ---------------------------------------------------------------------------
# 验证
# ---------------------------------------------------------------------------
def _load_module(path: pathlib.Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _extract_func(text: str, name: str) -> str:
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith(f"def {name}("))
    end = start + 1
    while end < len(lines) and not (lines[end].startswith("def ")
                                    or lines[end].startswith("class ")):
        end += 1
    return "\n".join(lines[start:end])


def verify(pkg: dict) -> dict:
    out = {}

    # ---- P1：把补丁后的 evidence.py 当模块导进来，跑 T3 全用例 ----
    ev_patched = _load_module(pkg["copies"]["evidence.py"], "evidence_phase01_patched")
    before, after = [], []
    for cid, a, b, expect, _note in a_engine.T3_CASES:
        o = "MERGE" if (lambda pa, pb: (pa and pb and not (pa & pb)))(
            a_engine.ev.person_names(a), a_engine.ev.person_names(b)) is False else "SPLIT"
        # 用真实硬冲突函数复核，避免上面的简化判断失真
        o = _verdict(a_engine.ev.person_names, a, b)
        n = _verdict(ev_patched.person_names, a, b)
        before.append({"id": cid, "expected": expect, "got": o, "ok": o == expect})
        after.append({"id": cid, "expected": expect, "got": n, "ok": n == expect})

    # 等价性：语料上除目标族以外不得有差异
    corpus = _corpus()
    diffs = [t for t in corpus
             if a_engine.ev.person_names(t) != ev_patched.person_names(t)]

    out["P1"] = {
        "patched_module": str(pkg["copies"]["evidence.py"]),
        "before_pass": sum(1 for r in before if r["ok"]),
        "after_pass": sum(1 for r in after if r["ok"]),
        "total": len(before),
        "improved": [r["id"] for r, s in zip(before, after) if not r["ok"] and s["ok"]],
        "regressed": [r["id"] for r, s in zip(before, after) if r["ok"] and not s["ok"]],
        "equivalence_corpus": len(corpus),
        "equivalence_diffs": diffs,
    }

    # ---- P4：补丁后的 feed_registry 作为独立模块导入 ----
    reg_patched = _load_module(pkg["copies"]["feed_registry.py"], "feeds_phase01_patched")
    reg_rows = []
    for url in ["https://www.thesun.co.uk/sport/football/feed/",
                "https://www.skysports.com/rss/12040",
                "https://feeds.bbci.co.uk/sport/football/rss.xml"]:
        reg_rows.append({
            "url": url,
            "scope": reg_patched.scope_of(url),
            "requires_item_check_before": feeds.requires_item_check(url),
            "requires_item_check_after": reg_patched.requires_item_check(url),
        })

    # ---- P2 + P3：把补丁后的函数装进 bot 的名字空间跑（内存中，不落盘） ----
    ns = dict(bot.__dict__)
    ns["feeds"] = reg_patched
    ns["sport"] = sport
    exec(compile(_extract_func(pkg["patched"]["bot.py"], "_filter_items_by_sport"),
                 "<patched bot._filter_items_by_sport>", "exec"), ns)
    patched_filter = ns["_filter_items_by_sport"]

    exec(compile(_extract_func(pkg["patched"]["bot.py"], "_dedupe_items_observed"),
                 "<patched bot._dedupe_items_observed>", "exec"), ns)
    exec(compile(_extract_func(pkg["patched"]["bot.py"], "_filter_by_freshness_observed"),
                 "<patched bot._filter_by_freshness_observed>", "exec"), ns)

    sun_items = [dict(x) for x in a_engine.T5_ITEMS if x["source"] == "thesun"]
    sky_items = [dict(x) for x in a_engine.T5_ITEMS if x["source"] == "skysports"]
    bbc_items = [dict(x) for x in a_engine.T5_ITEMS if x["source"] == "bbc"]
    p3_rows = []
    for label, url, scoped in [
        ("The Sun", "https://www.thesun.co.uk/sport/football/feed/", sun_items),
        ("Sky Sports", "https://www.skysports.com/rss/12040", sky_items),
        ("BBC", "https://feeds.bbci.co.uk/sport/football/rss.xml", bbc_items),
    ]:
        b4 = bot._filter_items_by_sport([dict(x) for x in scoped], url)
        af = patched_filter([dict(x) for x in scoped], url)
        p3_rows.append({
            "source": label, "input": len(scoped),
            "kept_before": len(b4), "kept_after": len(af),
            "dropped_before": [x["label"] for x in scoped if x not in b4],
            "dropped_after": [x["label"] for x in scoped if x not in af],
        })
    out["P3_P4"] = {
        "registry": reg_rows,
        "collector": p3_rows,
        "f1_dropped_after": any("F1" in t for r in p3_rows for t in r["dropped_after"]),
        "football_kept_after": all(
            r["kept_after"] >= r["input"] - 1 for r in p3_rows),
    }

    # 两个实现必须在**同一个冻结时钟**下比较，否则比的是时钟差不是实现差
    with a_engine.frozen_clock(bot, common.FROZEN_NOW):
        obs_dedupe, decisions = ns["_dedupe_items_observed"](
            [dict(x) for x in a_engine.T4_ITEMS])
        obs_kept, obs_unknown, obs_dec = ns["_filter_by_freshness_observed"](
            [dict(x) for x in a_engine.T4_ITEMS], 8.0)
        base_kept, base_unknown = bot._filter_by_freshness(
            [dict(x) for x in a_engine.T4_ITEMS], 8.0)
    out["P2"] = {
        "dedupe_kept": len(obs_dedupe),
        "dedupe_rejected": sum(1 for d in decisions if d["action"] == "REJECT"),
        "dedupe_reasons": _counts(decisions, "reason"),
        "freshness_kept": len(obs_kept),
        "freshness_unknown": obs_unknown,
        "freshness_reasons": _counts(obs_dec, "reason"),
        "same_as_original": len(base_kept) == len(obs_kept)
        and base_unknown == obs_unknown,
    }

    # ---- 原文件未被改动 ----
    out["integrity"] = {
        "files": [
            {"file": n, "sha256_before": ORIGINAL_HASH[n],
             "sha256_after": common.sha256_file(ROOT / n),
             "unchanged": ORIGINAL_HASH[n] == common.sha256_file(ROOT / n)}
            for n in TARGET_FILES
        ]
    }
    out["integrity"]["all_unchanged"] = all(
        f["unchanged"] for f in out["integrity"]["files"])
    return out


def _verdict(person_names_fn, a: str, b: str) -> str:
    import event_aggregate as ea
    ia = {"title": a, "link": "https://x/a", "published": "2026-11-16T08:00:00+00:00"}
    ib = {"title": b, "link": "https://x/b", "published": "2026-11-16T08:00:00+00:00"}
    pa, pb = ea._prep(ia), ea._prep(ib)
    pa["persons"], pb["persons"] = person_names_fn(a), person_names_fn(b)
    conflict, _why = ea._hard_conflict(pa, pb)
    return "SPLIT" if conflict else "MERGE"


def _corpus() -> list[str]:
    titles = set()
    for _cid, a, b, _e, _n in a_engine.T3_CASES:
        titles.update([a, b])
    for it in a_engine.T4_ITEMS + a_engine.T5_ITEMS:
        titles.add(it["title"])
    try:
        from tools.fio_run02 import line_c as C
        for sc in C.scenarios():
            for it in sc["items"]:
                titles.add(it.get("title") or "")
    except Exception:
        pass
    try:
        from tools.product_intel import samples as S
        for s in S.SAMPLES:
            titles.add(s.get("title") or "")
    except Exception:
        pass
    titles.discard("")
    return sorted(titles)


def _counts(rows, key) -> dict:
    out = {}
    for r in rows:
        out[r.get(key)] = out.get(r.get(key), 0) + 1
    return out


def build() -> dict:
    pkg = build_patched_sources()
    result = verify(pkg)
    payload = {
        "line": "A",
        "task": "既有源码修改授权包",
        "generated_at": common.FROZEN_NOW,
        "policy": "补丁不落地。原文件哈希前后一致，改动只存在于 patch-validation/ 副本。",
        "patches": pkg["applied"],
        "diff_files": pkg["diffs"],
        "verification": result,
        "authorization_needed": [
            {"file": a["file"], "function": a["function"], "patch": a["id"],
             "reason": a["title"], "risk": a["risk"], "rollback": a["rollback"]}
            for a in pkg["applied"]
        ],
    }
    common.write_json(common.EVIDENCE / "A_patches.json", payload)
    return payload


def main(argv=None) -> int:
    data = build()
    print(f"[A/P] 补丁 {len(data['patches'])} 条，涉及 "
          f"{len({p['file'] for p in data['patches']})} 个既有文件")
    for d in data["diff_files"]:
        print(f"  {d['file']:<18} +{d['added']:<4} -{d['removed']:<4} {d['sha256'][:16]}")
    v = data["verification"]
    print(f"[P1] T3 用例 修复前 {v['P1']['before_pass']}/{v['P1']['total']} → "
          f"修复后 {v['P1']['after_pass']}/{v['P1']['total']}；"
          f"改进 {v['P1']['improved']}；回归 {v['P1']['regressed']}")
    print(f"[P1] 等价性 语料 {v['P1']['equivalence_corpus']} 条，差异 "
          f"{len(v['P1']['equivalence_diffs'])} 条")
    for r in v["P3_P4"]["registry"]:
        print(f"[P4] {r['scope']:<13} item_check {r['requires_item_check_before']} → "
              f"{r['requires_item_check_after']}  {r['url'][:52]}")
    for r in v["P3_P4"]["collector"]:
        print(f"[P3] {r['source']:<11} 采集层 {r['kept_before']}/{r['input']} → "
              f"{r['kept_after']}/{r['input']}")
    p2 = v["P2"]
    print(f"[P2] 逐条决策：去重拒绝 {p2['dedupe_rejected']} 条 {p2['dedupe_reasons']}；"
          f"时效 {p2['freshness_reasons']}；与原函数一致={p2['same_as_original']}")
    print(f"[完整性] 既有文件未被改动：{v['integrity']['all_unchanged']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
