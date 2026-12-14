"""一键回放编排（FIO-ROADMAP 阶段 2A）。

先检查现有 CLI 的真实参数，再按依赖顺序调用：
  env/input → 输入哈希 → 既有 Registry 校验 → E2E 回放 → Signal 观测
  → Registry 重建 → Query 回放 → 一致性校验 → 统一报告

只读边界：所有源库由下游工具以 mode=ro 打开；本工具只写 --workdir 内的副本、
报告和临时库；不连生产库、不发平台消息、不做远端写操作。
关键步骤失败即停止后续依赖步骤，并保留已完成步骤的证据。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import event_registry as ER  # noqa: E402

DEFAULT_CHAIN14 = Path(r"D:/英超/deliverables/FIO-PHASE-14-EXECUTION-01/db/chain14.db")
DEFAULT_TOPICS = Path(
    r"D:/英超/deliverables/FIO-PHASE-15-ARCH-EXECUTION-01/registries/topic_registry.json")
DEFAULT_EXISTING_REGISTRY = Path(
    r"D:/英超/deliverables/FIO-PHASE-15-ARCH-EXECUTION-01/db/phase17_registry.db")
DEFAULT_STUB = Path(
    r"D:/英超/deliverables/FIO-PHASE-15-ARCH-EXECUTION-01/logs")
SPLIT_AT = "2026-11-19T12:37:03Z"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(name: str, cmd: list[str], env: dict, workdir: Path,
         steps: list[dict]) -> dict:
    started = datetime.now(timezone.utc).isoformat()
    try:
        proc = subprocess.run(cmd, cwd=ROOT, env=env, text=True,
                              capture_output=True, timeout=1800)
        step = {
            "name": name,
            "command": " ".join(str(c) for c in cmd),
            "exit_code": proc.returncode,
            "started_at": started,
            "stdout_tail": proc.stdout[-6000:],
            "stderr_tail": proc.stderr[-6000:],
        }
    except subprocess.TimeoutExpired as exc:
        step = {"name": name, "command": " ".join(str(c) for c in cmd),
                "exit_code": -1, "started_at": started,
                "stdout_tail": str(exc.stdout or "")[-6000:],
                "stderr_tail": str(exc.stderr or "")[-2000:] + " TIMEOUT"}
    steps.append(step)
    (workdir / f"step_{len(steps):02d}_{name}.log").write_text(
        step["stdout_tail"] + "\n--- STDERR ---\n" + step["stderr_tail"] + "\n",
        encoding="utf-8")
    return step


def _registry_precheck(db: Path) -> dict:
    if not db.is_file():
        return {"ok": False, "reason": "registry db missing", "path": str(db)}
    try:
        conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        got = ER.EventRegistry(conn).verify()
        conn.close()
        return {"ok": bool(got.get("ok")), "verify": got, "path": str(db)}
    except Exception as exc:
        return {"ok": False, "reason": str(exc), "path": str(db)}


def _report_flags(path: Path, keys: tuple[str, ...]) -> dict:
    if not path.is_file():
        return {"exists": False, "flags": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return {"exists": True, "error": str(exc), "flags": {}}
    return {"exists": True,
            "flags": {k: data.get(k) for k in keys},
            "top_keys": sorted(data)[:24]}


def run(workdir: Path, chain14: Path, topics: Path,
        existing_registry: Path, stub_path: Path) -> dict:
    workdir.mkdir(parents=True, exist_ok=True)
    inputs = {"chain14": chain14, "topics": topics,
              "existing_registry": existing_registry}
    missing = [k for k, v in inputs.items() if not v.is_file()]
    before = {k: sha256(v) for k, v in inputs.items() if v.is_file()}
    steps: list[dict] = []
    replay_db = workdir / "phase15_replay.db"
    registry_db = workdir / "phase17_registry.db"
    lab_db = workdir / "signal_lab.db"
    for p in (lab_db,):
        if p.exists():
            p.unlink()
    paths = {
        "e2e_report": workdir / "e2e_report.json",
        "signal_report": workdir / "signal_lab_report.json",
        "registry_report": workdir / "phase17_registry_report.json",
        "query_report": workdir / "query_replay_report.json",
    }
    env = dict(os.environ)
    pp = [str(ROOT)]
    if stub_path.is_dir():
        pp.append(str(stub_path))
    if env.get("PYTHONPATH"):
        pp.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pp)

    out = {
        "schema": "fio-replay-orchestration-1",
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "workdir": str(workdir),
        "python": sys.version.split()[0],
        "source_readonly": True,
        "synthetic_data": False,
        "inputs": {k: str(v) for k, v in inputs.items()},
        "sha256_before": before,
        "missing_inputs": missing,
        "steps": steps,
        "critical_failure": None,
    }
    if missing:
        out["critical_failure"] = f"missing inputs: {missing}"
        return out

    # 3) 既有 Registry 校验（在生成新副本之前）
    steps.append({"name": "registry_precheck",
                  "command": "event_registry.verify(mode=ro)",
                  "exit_code": 0,
                  "result": _registry_precheck(existing_registry)})
    if not steps[-1]["result"]["ok"]:
        out["critical_failure"] = "existing registry verify failed"
        return out

    # 4) E2E 回放（入参以实际 CLI 为准）
    step = _run("e2e_replay", [
        sys.executable, "tools/phase15/e2e_replay.py",
        "--src", str(chain14), "--dst", str(replay_db),
        "--out", str(paths["e2e_report"])], env, workdir, steps)
    flags = _report_flags(paths["e2e_report"], ("integrity", "idempotent"))
    if step["exit_code"] != 0 or not flags["exists"]:
        out["critical_failure"] = "e2e_replay failed"
        return out
    e2e = json.loads(paths["e2e_report"].read_text(encoding="utf-8"))
    if not (e2e.get("integrity", {}).get("ok") and
            e2e.get("idempotent", {}).get("same")):
        out["critical_failure"] = "e2e integrity/idempotency check failed"
        return out

    # 5) Signal 观测
    step = _run("signal_lab", [
        sys.executable, "tools/phase16/signal_lab_report.py",
        "--source", str(replay_db), "--lab", str(lab_db),
        "--report", str(paths["signal_report"]), "--split-at", SPLIT_AT],
        env, workdir, steps)
    if step["exit_code"] != 0 or not paths["signal_report"].is_file():
        out["critical_failure"] = "signal_lab failed"
        return out

    # 5b) Registry 重建（依赖新回放库）
    step = _run("registry_report", [
        sys.executable, "tools/phase17/fio_registry_report.py",
        "--source", str(replay_db), "--db", str(registry_db),
        "--report", str(paths["registry_report"])], env, workdir, steps)
    if step["exit_code"] != 0 or not paths["registry_report"].is_file():
        out["critical_failure"] = "registry_report failed"
        return out

    # 6) Query 回放
    step = _run("query_replay", [
        sys.executable, "tools/phase18/query_replay.py",
        "--event-db", str(replay_db), "--registry-db", str(registry_db),
        "--topics", str(topics), "--report", str(paths["query_report"])],
        env, workdir, steps)
    if step["exit_code"] != 0 or not paths["query_report"].is_file():
        out["critical_failure"] = "query_replay failed"
        return out
    qr = json.loads(paths["query_report"].read_text(encoding="utf-8"))
    if not qr.get("readonly_confirmed"):
        out["critical_failure"] = "query replay source hashes changed"
        return out

    # 7) 一致性校验
    after = {k: sha256(v) for k, v in inputs.items() if v.is_file()}
    out["sha256_after"] = after
    out["inputs_unchanged"] = before == after
    out["replica_sha256"] = {p.name: sha256(p) for p in
                             (replay_db, registry_db, lab_db) if p.is_file()}
    out["reports"] = {
        "e2e": _report_flags(paths["e2e_report"], ("integrity", "idempotent")),
        "signal": _report_flags(paths["signal_report"],
                                ("decision", "drift", "source_sha256")),
        "registry": _report_flags(paths["registry_report"], ("all_verified",)),
        "query": _report_flags(paths["query_report"], ("readonly_confirmed",)),
    }
    reg_data = json.loads(paths["registry_report"].read_text(encoding="utf-8"))
    sig_data = json.loads(paths["signal_report"].read_text(encoding="utf-8"))
    out["verification"] = {
        "e2e_integrity": e2e["integrity"]["ok"],
        "e2e_idempotent": e2e["idempotent"]["same"],
        "side_by_side_diff": e2e["side_by_side"]["diff"],
        "registry_all_verified": bool(reg_data.get("all_verified")),
        "signal_decision": sig_data.get("decision", {}).get("status")
                           if isinstance(sig_data.get("decision"), dict)
                           else sig_data.get("decision"),
        "query_readonly_confirmed": qr["readonly_confirmed"],
    }
    if not out["inputs_unchanged"]:
        out["critical_failure"] = "source hashes changed during replay"
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--chain14", default=str(DEFAULT_CHAIN14))
    ap.add_argument("--topics", default=str(DEFAULT_TOPICS))
    ap.add_argument("--existing-registry", default=str(DEFAULT_EXISTING_REGISTRY))
    ap.add_argument("--stub-path", default=str(DEFAULT_STUB))
    ap.add_argument("--report-json", default="")
    ap.add_argument("--report-md", default="")
    a = ap.parse_args(argv)
    out = run(Path(a.workdir), Path(a.chain14), Path(a.topics),
              Path(a.existing_registry), Path(a.stub_path))
    wd = Path(a.workdir)
    rj = Path(a.report_json) if a.report_json else wd / "replay_all_report.json"
    rm = Path(a.report_md) if a.report_md else wd / "replay_all_report.md"
    rj.parent.mkdir(parents=True, exist_ok=True)
    rj.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str) + "\n",
                  encoding="utf-8")
    lines = ["# 一键回放统一报告", "",
             f"- 执行时间: {out['executed_at']}",
             f"- 工作目录: {out['workdir']}",
             f"- 源库只读: {out['source_readonly']}",
             f"- 使用模拟数据: {out['synthetic_data']}",
             f"- 关键失败: {out['critical_failure']}", "",
             "## 步骤", ""]
    for s in out["steps"]:
        lines.append(f"- {s['name']}: exit={s.get('exit_code')}")
    lines.extend(["", "## 校验", ""])
    for k, v in out.get("verification", {}).items():
        lines.append(f"- {k}: {v}")
    lines.append(f"- 输入哈希未变: {out.get('inputs_unchanged')}")
    rm.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("critical_failure:", out["critical_failure"])
    print("steps:", len(out["steps"]),
          "| verification:", out.get("verification"))
    return 0 if out["critical_failure"] is None else 1


if __name__ == "__main__":
    sys.exit(main())
