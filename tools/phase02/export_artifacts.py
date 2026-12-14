"""FIO-PHASE-02 交付件导出：patches / tests / fixtures / schemas 四个子目录。

为什么要单独一个脚本
--------------------
run_all.py 跑一轮要五分钟（含既有 1919 项回归），而「把改动导成可审阅的
补丁」「把测试冻结一份」「把 fixture 固化一份」「把 DDL 导出来」这四件事
只依赖仓库当前状态，不依赖测试结果。放进 run_all 会让每次重跑都白白多花
时间，也会让「报告数字」和「补丁内容」耦合在一起——补丁该是改动的忠实
快照，不该随某次测试的通过率变化。

导出原则
--------
1. **不改仓库**：本脚本只读 ROOT，只写 DELIVER。跑完 ROOT 的 SHA-256 清单
   应与跑前一致。
2. **不用 Git**：任务书 §1 禁止任何 git 命令，diff 用 difflib 现算。
   因此补丁的 before 侧只能来自 backup/ 里的逐字节副本——这也是备份必须
   在改动前做的原因。
3. **每个产物带哈希**：四个子目录各有一份 INDEX/MANIFEST，列 sha256，
   便于第三方核对「我看到的补丁就是当时跑的代码」。
"""

import argparse
import difflib
import json
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile

C = None  # 延迟导入，见 _boot()


def _boot():
    """先关字节码再 import 业务模块，防止生成 __pycache__ 破坏「零新增垃圾」。"""
    global C
    if C is not None:
        return C
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))
    from tools.phase02 import common as _c
    C = _c
    C.ensure_dirs()
    return C


def _rel(p):
    return str(pathlib.Path(p)).replace("\\", "/")


def _lines(path):
    """按行读，保留行尾，encoding 用 utf-8 + replace。

    replace 而不是 strict：补丁要能覆盖「文件里有历史遗留的非 UTF-8 字节」
    这种情况，否则一条坏字节会让整份 diff 导不出来。丢掉的字节在补丁里
    表现为替换字符，回看时能发现，比 silently 截断安全。
    """
    p = pathlib.Path(path)
    if not p.exists():
        return []
    return p.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)


# ==================== 1. patches ====================
def _baseline_hashes():
    """基线清单转 {path: sha256}。基线是「动手前」的唯一凭据。"""
    C = _boot()
    base = C.read_json(C.MANIFESTS / "baseline_inventory.json", default={}) or {}
    return {r["path"]: r["sha256"] for r in (base.get("files") or [])
            if "path" in r}


def export_patches(scope=None):
    """把本批改动导成 unified diff。

    四类文件必须分开处理，混在一起会导出「假补丁」：

      MODIFIED        既有业务文件，backup/ 里有改动前副本 → 真 diff
      NEW             基线清单里没有 → /dev/null 起步的新文件补丁
      SCAFFOLD_CHANGED 基线扫描前就存在、但当时没留副本（common.py 这类
                      先写工具再扫基线的文件）→ 只导当前全文快照，文件名
                      用 SNAPSHOT_ 前缀，明确「这不是补丁」
      UNCHANGED       基线里有且哈希一致 → 只登记，不导内容

    早期版本把 SCAFFOLD 当 NEW 处理，会生成 `--- /dev/null` 的假新增补丁，
    把「本批新建」的数字虚增 2 个。这种错不会让测试变红，但会让影响面
    统计失真，比报错更麻烦。
    """
    C = _boot()
    base = _baseline_hashes()

    modified, new, scaffold, unchanged = [], [], [], []
    for name in C.AUTHORIZED_EDITS:
        bk = C.BACKUP / pathlib.Path(name).name
        cur = C.ROOT / name
        if not cur.exists():
            continue
        if bk.exists():
            if C.sha256_file(bk) != C.sha256_file(cur):
                modified.append(name)
            continue
        # 无备份：要么本批没动它，要么是基线前就存在的工具文件
        if name in base:
            (unchanged if base[name] == C.sha256_file(cur)
             else scaffold).append(name)

    for p in C.GENERATED_FILES:
        if not (C.ROOT / p).exists():
            continue
        if p in base:
            (unchanged if base[p] == C.sha256_file(C.ROOT / p)
             else scaffold).append(p)
        else:
            new.append(p)

    index = ["# 补丁索引（FIO-PHASE-02）",
             "# 生成方式: difflib.unified_diff，n=3；未使用任何 git 命令",
             "# 字段: 类型 | 文件 | before字节 | after字节 | +行 | -行 | 产物",
             "#",
             "# MODIFIED  既有业务文件，before 来自 backup/ 逐字节副本",
             "# NEW       基线清单里没有的文件，完整新增",
             "# SCAFFOLD  基线扫描前已存在但当时未留副本，只能导全文快照，",
             "#           不能当补丁用（无 before 侧，无法反向应用）",
             "# UNCHANGED 基线里有且哈希一致，登记但不导内容",
             ""]
    all_parts = []

    for name in modified:
        before = _lines(C.BACKUP / pathlib.Path(name).name)
        after = _lines(C.ROOT / name)
        diff = list(difflib.unified_diff(
            before, after,
            fromfile=f"a/{_rel(name)}", tofile=f"b/{_rel(name)}", n=3))
        txt = "".join(diff)
        safe = name.replace("/", "__")
        C.write_text(C.PATCHES / f"MOD_{safe}.diff", txt)
        all_parts.append(txt)
        plus = sum(1 for x in diff if x.startswith("+") and not x.startswith("+++"))
        minus = sum(1 for x in diff if x.startswith("-") and not x.startswith("---"))
        bs = (C.BACKUP / pathlib.Path(name).name).stat().st_size
        as_ = (C.ROOT / name).stat().st_size
        index.append(f"MODIFIED | {name} | {bs} | {as_} | +{plus} | -{minus} "
                     f"| MOD_{safe}.diff")

    for name in new:
        after = _lines(C.ROOT / name)
        diff = list(difflib.unified_diff(
            [], after, fromfile="/dev/null", tofile=f"b/{_rel(name)}", n=3))
        txt = "".join(diff)
        safe = name.replace("/", "__")
        C.write_text(C.PATCHES / f"NEW_{safe}.diff", txt)
        all_parts.append(txt)
        as_ = (C.ROOT / name).stat().st_size
        index.append(f"NEW      | {name} | 0 | {as_} | +{len(diff)} | -0 "
                     f"| NEW_{safe}.diff")

    for name in scaffold:
        safe = name.replace("/", "__")
        C.write_text(C.PATCHES / f"SNAPSHOT_{safe}.txt",
                     (C.ROOT / name).read_text(encoding="utf-8", errors="replace"))
        as_ = (C.ROOT / name).stat().st_size
        index.append(f"SCAFFOLD | {name} | 基线时已存在 | {as_} | - | - "
                     f"| SNAPSHOT_{safe}.txt")

    for name in unchanged:
        index.append(f"UNCHANGED | {name} | 基线时已存在 | 未变 | - | - | -")

    C.write_text(C.PATCHES / "ALL.patch", "".join(all_parts))

    # 反向应用自证：把补丁反过来打到「当前内容」上，应还原成 backup。
    # 这是对「补丁是不是真的」最直接的回答——比在报告里写「已生成补丁」有力。
    # 行尾会被 patch 归一化成 LF（仓库原件是 CRLF），所以按文本内容比对，
    # 不按字节比对；字节级还原请用 backup/ 覆盖，回滚说明里也是这么写的。
    verify = _verify_patches(modified)
    index += ["", "# 反向应用自证（把 MOD_* 反打到当前文件，应与 backup/ 内容一致）",
              "# 行尾说明: 仓库原件为 CRLF，补丁为 LF，patch 会把行尾归一化为 LF；",
              "#           因此按文本内容比对，不按字节比对。"]
    index += verify or ["  未执行（环境无 patch 命令）"]

    C.write_text(C.PATCHES / "INDEX.txt", "\n".join(index) + "\n")

    # 补丁自身也要能被核对：列出每个 diff 的 sha256
    rows = ["# 补丁文件校验", "# 字段: sha256 | 字节 | 文件", ""]
    for f in sorted(C.PATCHES.glob("*.diff")) + [C.PATCHES / "ALL.patch"]:
        if f.exists():
            rows.append(f"{C.sha256_file(f)} | {f.stat().st_size} | {f.name}")
    C.write_text(C.PATCHES / "SHA256.txt", "\n".join(rows) + "\n")

    return {"modified": modified, "added": new, "scaffold": scaffold,
            "unchanged": unchanged,
            "files": len(list(C.PATCHES.glob("*.diff")))}


def _verify_patches(modified):
    """用系统 patch 反向应用，逐份核对能否还原 backup。返回报告行。"""
    C = _boot()
    if not shutil.which("patch"):
        return []
    out = []
    with tempfile.TemporaryDirectory() as td:
        for name in modified:
            work = pathlib.Path(td) / pathlib.Path(name).name
            shutil.copy2(C.ROOT / name, work)
            diff = C.PATCHES / f"MOD_{name.replace('/', '__')}.diff"
            try:
                proc = subprocess.run(
                    ["patch", "-R", "-p1", "--quiet"],
                    stdin=open(diff, "rb"), cwd=td,
                    capture_output=True, text=True, timeout=60)
            except (OSError, subprocess.SubprocessError) as e:
                out.append(f"  {name}: 无法执行 patch（{type(e).__name__}）")
                continue
            got = work.read_text(encoding="utf-8", errors="replace")
            want = (C.BACKUP / pathlib.Path(name).name).read_text(
                encoding="utf-8", errors="replace")
            ok = (proc.returncode == 0 and got == want)
            out.append(f"  {name}: {'OK' if ok else 'MISMATCH'}"
                       f"（patch rc={proc.returncode}, 内容{'一致' if got == want else '不一致'}）")
    return out


# ==================== 2. tests ====================
def export_tests():
    """冻结本批 234 项测试的源码副本。

    为什么冻结而不是只写路径：路径会指向一个「还会被继续改」的工作区。
    冻结副本 + sha256 才能回答「当时通过的就是这份代码吗」。副本里不写
    任何路径替换，保持可逐字节比对。
    """
    C = _boot()
    src = C.ROOT / "tests" / "phase02"
    dst = C.TESTS if hasattr(C, "TESTS") else (C.DELIVER / "tests")
    dst.mkdir(parents=True, exist_ok=True)

    def count_tests(path):
        n = 0
        for ln in _lines(path):
            s = ln.strip()
            if s.startswith("def test_") and "(" in s:
                n += 1
        return n

    rows = ["# 测试冻结清单（FIO-PHASE-02）",
            "# 运行命令: PYTHONDONTWRITEBYTECODE=1 python -m unittest "
            "discover -s tests/phase02 -p \"test_*.py\"",
            "# 注意: 不加 -t .；tests/phase02 无 __init__.py，不会被 tests/ 的 "
            "discover 收录，因此既有 1919 项总数不受影响。",
            "# 字段: 文件 | 用例数 | 字节 | sha256",
            ""]
    total = 0
    files = sorted(src.glob("*.py"))
    for f in files:
        shutil.copy2(f, dst / f.name)
        n = count_tests(f)
        if f.name.startswith("test_"):
            total += n
        rows.append(f"{f.name} | {n} | {f.stat().st_size} | {C.sha256_file(f)}")

    rows += ["", f"# 合计用例数: {total}",
             "# 其中 _support.py 只提供 fixture/建库/冻结时钟等支撑，不计用例。"]
    C.write_text(dst / "MANIFEST.txt", "\n".join(rows) + "\n")
    return {"files": len(files), "tests": total}


# ==================== 3. fixtures ====================
def export_fixtures():
    """固化本批使用的 34 份离线 fixture。

    这 34 份**不是真实新闻**，是按场景构造的样本（24 份新闻稿 + 10 份异常
    样本）。任务书 §10 明确禁止把离线 fixture 当真实新闻，所以这里把来源
    性质写在索引第一行，避免下游误读。
    """
    C = _boot()
    base = C.ROOT / "tools" / "phase01"
    dst = C.FIXTURES
    dst.mkdir(parents=True, exist_ok=True)
    # manifest 里的 path 是相对 tools/phase01 的（"fixtures\\news\\N01.html"），
    # 与 tests/phase02/_support.py 的 FIXTURE_BASE 一致，不能多加一层 fixtures。
    man_path = base / "fixtures" / "manifest.json"
    man = json.loads(man_path.read_text(encoding="utf-8"))

    rows = ["# Fixture 索引（FIO-PHASE-02）",
            "# 性质: 离线构造样本，非真实新闻；真实只读演练见 reports/H3_LIVE_DRILL.txt",
            "# 来源: tools/phase01/fixtures/manifest.json（本批复用，未新增 fixture 文件）",
            "# 字段: 组 | 文件 | 字节 | sha256 | 场景说明",
            ""]
    n = 0
    for group in ("news", "anomaly"):
        spec_list = man.get(group) or []
        for spec in spec_list:
            rel = (spec.get("path") or "").replace("\\", "/")
            p = base / rel
            if not p.exists():
                # manifest 里记了但文件不在：如实记 MISSING，不静默跳过
                rows.append(f"{group} | {rel} | MISSING | - | 文件缺失")
                continue
            out = dst / group / p.name
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, out)
            note = spec.get("note") or spec.get("desc") or spec.get("scenario") or ""
            rows.append(f"{group} | {p.name} | {p.stat().st_size} | "
                        f"{C.sha256_file(p)} | {note}")
            n += 1
    shutil.copy2(man_path, dst / "manifest.json")
    rows += ["", f"# 合计: {n} 份（news 24 / anomaly 10），另附 manifest.json 原件"]
    C.write_text(dst / "INDEX.txt", "\n".join(rows) + "\n")
    return {"files": n}


# ==================== 4. schemas ====================
def export_schemas():
    """导出情报库的 DDL 与字段表。

    DDL 不从源码里抠字符串，而是**真建一个空库再导 sqlite_master**：
    源码里的 DDL 常量与实际建出来的表可能因为 `_add_missing_columns()`
    这类补列逻辑而不一致，权威答案只在库里。建在临时目录，用完即删，
    不留任何 .db 到交付物里（数据文件另有 data/ 目录）。
    """
    C = _boot()
    sys.path.insert(0, str(C.ROOT))
    import intel_store

    dst = C.SCHEMAS
    dst.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        db = pathlib.Path(td) / "probe.db"
        store = intel_store.open_store(str(db))
        store.close()
        # 建完就关，再用独立只读连接读元数据：不碰 IntelStore 的私有属性，
        # 也不让导出逻辑依赖某个内部字段名。
        conn = sqlite3.connect(str(db))
        try:
            rows = conn.execute(
                "SELECT type, name, sql FROM sqlite_master "
                "WHERE sql IS NOT NULL ORDER BY CASE type WHEN 'table' THEN 0 "
                "WHEN 'index' THEN 1 ELSE 2 END, name").fetchall()
            ddl = ["-- FIO-PHASE-02 情报库 DDL",
                   f"-- SCHEMA_VERSION = {intel_store.SCHEMA_VERSION}",
                   "-- 导出方式: 空库建表后读 sqlite_master，非从源码抄写",
                   f"-- 表数: {sum(1 for r in rows if r[0] == 'table')}",
                   ""]
            tables = []
            for typ, name, sql in rows:
                if name.startswith("sqlite_"):
                    continue
                ddl.append(f"-- [{typ}] {name}")
                ddl.append(f"{sql.strip()};")
                ddl.append("")
                if typ == "table":
                    tables.append(name)
            C.write_text(dst / f"schema_v{intel_store.SCHEMA_VERSION}.sql",
                         "\n".join(ddl) + "\n")

            # 字段表：每张表每个字段的类型 / 非空 / 默认值 / 主键
            detail = ["# 情报库字段表（FIO-PHASE-02）",
                      f"# SCHEMA_VERSION = {intel_store.SCHEMA_VERSION}",
                      "# 字段: 表 | 序 | 字段名 | 类型 | NOT NULL | 默认值 | 主键",
                      ""]
            for t in tables:
                info = conn.execute(f"PRAGMA table_info({t})").fetchall()
                for cid, cname, ctype, notnull, dflt, pk in info:
                    detail.append(f"{t} | {cid} | {cname} | {ctype} | "
                                  f"{'YES' if notnull else 'no'} | "
                                  f"{dflt if dflt is not None else '-'} | "
                                  f"{'PK' if pk else '-'}")
                detail.append("")
            C.write_text(dst / "TABLES.txt", "\n".join(detail) + "\n")
        finally:
            conn.close()

    notes = [
        "情报库 Schema 说明（FIO-PHASE-02）",
        "=" * 44,
        "",
        f"SCHEMA_VERSION = {intel_store.SCHEMA_VERSION}",
        "（intel_store.py 为本批新增模块，初版 version=1；补 events 两列后升到 2。",
        "  PHASE-01 没有这个库，所以不存在需要兼容的 v1 生产库——但测试里",
        "  构造过 v1 库来验证 ALTER 路径，见 tests/phase02/test_a_persistence.py）",
        "",
        "一、版本升级内容（1 → 2）",
        "  events 表新增两列：",
        "    evidence_refs TEXT  事件级证据引用列表（JSON 数组）",
        "    domains       TEXT  事件涉及域名列表（JSON 数组），用于区分",
        "                        「事件独立源数」与「转载数」两套口径",
        "  为什么必须显式 ALTER：CREATE TABLE IF NOT EXISTS 对已存在的表",
        "  不会补列。老库（version=1）直接跑新代码，SELECT 会因缺列报错。",
        "  因此 _add_missing_columns() 在打开时比对 PRAGMA table_info，" ,
        "  缺哪列补哪列，且不重建表——重建会丢数据。",
        "",
        "二、连接级设置（每次 open 都设，不依赖库文件记忆）",
        "  journal_mode = WAL      读写并发 + 崩溃可恢复",
        "  busy_timeout = 5000     多进程并发写时等待而非立即抛 locked",
        "  foreign_keys = ON       SQLite 默认关，外键约束形同虚设",
        "",
        "三、幂等约定",
        "  所有主键 = 前缀_sha256(自然键)[:12]，不含时间戳、不含自增；",
        "  写入用 ON CONFLICT DO UPDATE，first_seen_at 不被覆盖。",
        "  推论：同一条新闻处理两次得到同一 ID，两次写入得到一行；",
        "  换台机器重跑，ID 也不变。",
        "",
        "四、JSON 列",
        "  写：intel_store._json()；读：_loads() / _decode_signal() /",
        "  _decode_prediction() / _decode_event() / _decode_draft()。",
        "  读取接口已自动解码，调用方不得再 json.loads() 一次——",
        "  那会把 str 再解成 str 的子串匹配，静默出错。",
        "",
        "五、表清单（按建表顺序）",
    ]
    for t in tables:
        notes.append(f"  {t}")
    notes += ["", "六、导出物",
              f"  schema_v{intel_store.SCHEMA_VERSION}.sql  可执行 DDL（含索引）",
              "  TABLES.txt                    字段级明细",
              "  SCHEMA_NOTES.txt              本文件"]

    C.write_text(dst / "SCHEMA_NOTES.txt", "\n".join(notes) + "\n")
    C.write_text(dst / "SHA256.txt",
                 "\n".join(["# 字段: sha256 | 字节 | 文件", ""] +
                           [f"{C.sha256_file(f)} | {f.stat().st_size} | {f.name}"
                            for f in sorted(dst.glob("*")) if f.name != "SHA256.txt"])
                 + "\n")
    return {"tables": len(tables), "version": intel_store.SCHEMA_VERSION}


# ==================== 5. manifests 补充 ====================
def export_completion_inventory(scope=None):
    """完成态全仓清单 + 改动摘要。

    baseline_inventory.json 是**动手前**的清单。只有它一份的话，
    无法回答「本批完成后仓库长什么样」。这里补一份完成态，
    两份相减就是本批的实际影响面。
    """
    C = _boot()
    from tools.phase02 import baseline
    inv = baseline.inventory()
    C.write_json(C.MANIFESTS / "completion_inventory.json", inv)

    base = C.read_json(C.MANIFESTS / "baseline_inventory.json", default={}) or {}
    b = {r["path"]: r["sha256"] for r in (base.get("files") or [])}
    a = {r["path"]: r["sha256"] for r in inv["files"]}
    mod = sorted(p for p in a if p in b and b[p] != a[p])
    new = sorted(p for p in a if p not in b)
    gone = sorted(p for p in b if p not in a)

    summary = ["FIO-PHASE-02 改动摘要（DIFF SUMMARY）", "=" * 44, "",
               f"基线文件数: {len(b)}", f"完成态文件数: {len(a)}",
               f"修改: {len(mod)}    新增: {len(new)}    删除: {len(gone)}", "",
               "一、修改的既有业务文件（逐条一句话说明）", ""]
    WHY = {
        "bot.py": [
            "_domain_of(): 新增，从 URL 取域名，去重与领域判断都要用",
            "_dedupe_items(): 标题去重收窄到同域——跨域同名标题是不同来源的"
            "独立报道，按标题去重会把独立来源算成转载",
            "_filter_by_freshness(): 丢弃时记 STALE_DROPPED 原因码，不再静默丢",
            "_filter_items_by_sport(): football_only 改成单向规则"
            "（只拒非足球，绝不用非足球项去否掉足球项）",
            "_age_hours(): 接受 ISO 字符串与 None；改鸭子类型判断 datetime，"
            "因为冻结时钟替换了模块对象，isinstance 会失效",
        ],
        "evidence.py": [
            "person_names(): 放宽人名识别，覆盖「姓+职位」与全大写记法",
            "_DISCIPLINE_CONTEXT: 新增否决词表，『Dowman dismissal』这类"
            "纪律处罚不再被误判为换帅",
            "evaluate(..., related_records=None): 聚类后不再用标题相似度"
            "二次判同一性，避免与 _cluster 结论打架",
        ],
        "event_aggregate.py": [
            "PARAPHRASE_WINDOW_HOURS=36: 同义改写的有效时间窗",
            "_paraphrase_same(): 同义判定唯一实现（event_identity 改为调用它，"
            "此前两份实现结论不一致）",
            "_link() 第 6 步: 接入同义改写，补齐『措辞不同但同一事件』的合并",
        ],
        "feed_registry.py": [
            "item_check 形参 + requires_item_check(): 声明某源是否做逐条检查，"
            "让主链路能区分『不需要』与『没执行』",
        ],
        # 基线扫描前就已存在的工具文件（先写工具才可能扫基线），无改动前副本，
        # 只能导全文快照。列在这里是为了让「5 个改动」与 patches 的
        # MODIFIED(4)+SCAFFOLD(1) 对得上，而不是各说各话。
        "tools/phase02/common.py": [
            "新增 TESTS 交付目录常量与 export_artifacts.py 登记项；"
            "GENERATED_FILES 增补后越权核对才认得新文件",
        ],
    }
    for p in mod:
        summary.append(f"  {p}  (sha256 {b.get(p,'')[:8]} → {a.get(p,'')[:8]})")
        for line in WHY.get(p, ["（见 patches/ 对应 diff）"]):
            summary.append(f"      - {line}")
    summary += ["", "二、新增文件（按用途分组）", ""]
    GROUPS = [
        ("业务模块", ("intel_store.py", "body_pipeline.py", "intake_trace.py",
                  "entities.py", "signals.py", "editorial_queue.py",
                  "event_identity.py", "claims.py")),
        ("工具", ("tools/phase02/",)),
        ("测试", ("tests/phase02/",)),
    ]
    for title, keys in GROUPS:
        summary.append(f"  [{title}]")
        for p in new:
            if any(p == k or p.startswith(k) for k in keys):
                summary.append(f"    {p}  ({a[p][:8]}, {(C.ROOT/p).stat().st_size} B)")
        summary.append("")
    if gone:
        summary += ["三、删除的文件", ""] + [f"  {p}" for p in gone] + [""]
    summary += ["四、未改动的部分",
                "  D:/premier-league-bot（生产仓）全程只读：未写入、未部署、",
                "  未改配置、未发 Telegram、未执行迁移。",
                "  其余资产目录（D:/英超、D:/越位情报局 等）只写本批交付目录。",
                "",
                "五、核对方式",
                "  baseline_inventory.json 与 completion_inventory.json 逐文件",
                "  比 sha256，差集即本批影响面；再与 SCOPE_CHECK.json 的",
                "  unauthorized 互证（应为 0）。"]
    C.write_text(C.MANIFESTS / "DIFF_SUMMARY.txt", "\n".join(summary) + "\n")
    return {"modified": len(mod), "added": len(new), "deleted": len(gone)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="",
                    help="只跑某一项: patches|tests|fixtures|schemas|manifests")
    args = ap.parse_args(argv)
    C = _boot()
    only = args.only

    print("[1/5] patches")
    r1 = export_patches() if only in ("", "patches") else {"skipped": True}
    print(f"  MODIFIED={len(r1.get('modified') or [])} "
          f"NEW={len(r1.get('added') or [])} "
          f"SCAFFOLD={len(r1.get('scaffold') or [])} "
          f"UNCHANGED={len(r1.get('unchanged') or [])}")

    print("[2/5] tests")
    r2 = export_tests() if only in ("", "tests") else {"skipped": True}
    print(f"  files={r2.get('files', 'skipped')} tests={r2.get('tests', '-')}")

    print("[3/5] fixtures")
    r3 = export_fixtures() if only in ("", "fixtures") else {"skipped": True}
    print(f"  files={r3.get('files', 'skipped')}")

    print("[4/5] schemas")
    r4 = export_schemas() if only in ("", "schemas") else {"skipped": True}
    print(f"  tables={r4.get('tables', 'skipped')} version={r4.get('version', '-')}")

    print("[5/5] manifests 补充")
    r5 = export_completion_inventory() if only in ("", "manifests") else {"skipped": True}
    print(f"  modified={r5.get('modified', 'skipped')} "
          f"added={r5.get('added', '-')} deleted={r5.get('deleted', '-')}")
    print("")
    print(f"交付目录: {C.DELIVER}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
