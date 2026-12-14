"""PHASE-11 统一运行入口（独立，不接生产 bot.py）。

用法：
  python tools/phase11/run_phase11.py source    # 来源独立性分析
  python tools/phase11/run_phase11.py entity    # 实体候选 + 消歧
  python tools/phase11/run_phase11.py time      # 时间语义校验
  python tools/phase11/run_phase11.py test      # 全部 PHASE-11 独立测试
  python tools/phase11/run_phase11.py all       # 全部
"""
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
DEV = HERE.parent.parent  # D:/yuewei-intelligence-dev


def _py():
    # 用 sys.executable（当前解释器），避免硬编码 Git Bash 风格路径导致 subprocess 找不到
    return sys.executable


def run_source():
    """来源独立性：对 PHASE-11 evidence/bodies 四组报道跑分析。"""
    sys.path.insert(0, str(DEV))
    from tools.phase11 import phase11_source_independence as SI

    bodies = pathlib.Path(r"D:/英超/deliverables/FIO-PHASE-11-EXECUTION-01/evidence/bodies")
    def load(p):
        f = bodies / f"{p}.txt"
        return f.read_text(encoding="utf-8") if f.exists() else ""

    groups = {
        "Mowbray离任": [
            {"url": "https://www.bbc.co.uk/sport/football/articles/c6dx190nkvl4o",
             "title": "Blackburn boss Mowbray steps back over health issues", "source": "BBC"},
            {"url": "https://www.skysports.com/football/news/11095/13613146/tony-mowbray-steps-down-as-blackburn",
             "title": "Mowbray steps down from Blackburn due to health issues", "source": "SkyTransfers"},
            {"url": "https://www.theguardian.com/football/2026/nov/17/blackburn-rovers-tony-mowbray-steps-down-due-to-health-issues",
             "title": "Blackburn Rovers head coach Tony Mowbray steps down due to health issues", "source": "Guardian"},
        ],
        "Rice续约": [
            {"url": "https://www.skysports.com/football/news/11095/13612986/declan-rice-contract-arsenal-midfielder",
             "title": "Rice verbally agrees new Arsenal contract", "source": "SkyTransfers"},
            {"url": "https://www.theguardian.com/football/2026/nov/17/declan-rice-new-arsenal-contract-jurrien-timber",
             "title": "Declan Rice agrees new Arsenal contract", "source": "Guardian"},
        ],
    }
    out = []
    for gid, recs in groups.items():
        reps = [SI.build_report(r) for r in recs]
        v = SI.analyze_group(reps, group_id=gid)
        out.append(SI.asdict(v))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return out


def run_entity():
    """实体候选 + 消歧：对几个真实标题跑完整三步骤。"""
    sys.path.insert(0, str(DEV))
    from tools.phase11 import phase11_entity_candidate as EC
    from tools.phase11 import phase11_entity_resolver as ER

    titles = [
        "Blackburn boss Mowbray steps back over health issues",
        "Chelsea appoint Enzo Maresca as new head coach",
        "Lisandro Martinez injured for Man Utd",
        "the manager, Smith, has been sacked",
    ]
    for t in titles:
        print(f"### {t}")
        for c in EC.discover_candidates(t):
            r = ER.resolve(c.observed_name, t)
            print(f"  {c.canonical_name} -> {r.status} {r.canonical_name or r.reason}")


def run_time():
    """时间语义：审计 PHASE-09 真实回放库两条关系。"""
    sys.path.insert(0, str(DEV))
    import sqlite3
    from tools.phase11 import phase11_time_semantics as TS

    db = r"D:/英超/deliverables/FIO-PHASE-09-EXECUTION-01/evidence/real_get/real_get_replay.db"
    c = sqlite3.connect(db)
    for subj, pred, obj, vf, vt, status in c.execute(
            "select subject_id, predicate, object_id, valid_from, valid_to, verification_status from relationships"):
        a = TS.RelationshipTimeAudit(valid_from=vf, valid_to=vt,
                                     source_published_from=vf, source_published_to=vt)
        r = a.audit()
        print(f"{pred} -> {obj}: valid_from_grade={r['valid_from_grade']} valid_to_grade={r['valid_to_grade']} ok={r['ok']}")
        for i in r["issues"]:
            print(f"   - {i}")


def run_test():
    """运行全部 PHASE-11 独立测试。"""
    r = subprocess.run([_py(), "-m", "unittest", "discover", "-s",
                        "tests/phase11", "-t", "tests/phase11", "-p", "test_*.py"],
                       cwd=str(DEV), capture_output=True, text=True)
    print(r.stdout)
    if r.stderr:
        print(r.stderr)
    return r.returncode


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("source", "all"):
        print("=" * 60, "\n来源独立性分析\n", "=" * 60)
        run_source()
    if cmd in ("entity", "all"):
        print("=" * 60, "\n实体候选 + 消歧\n", "=" * 60)
        run_entity()
    if cmd in ("time", "all"):
        print("=" * 60, "\n时间语义校验\n", "=" * 60)
        run_time()
    if cmd in ("test", "all"):
        print("=" * 60, "\nPHASE-11 独立测试\n", "=" * 60)
        rc = run_test()
        sys.exit(rc)


if __name__ == "__main__":
    main()
