"""R-06 preflight 阴性对照：验证 socket 守护确实生效，排除「空验证」。

若守护未生效，本脚本会真实尝试连接 example.invalid:80。
为避免真的产生外部流量，先用 127.0.0.1:9（必然拒绝）作为探针目标。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

EVID = Path(__file__).resolve().parent
GUARD = EVID / "_socket_guard"

PROBE = (
    "import socket\n"
    "try:\n"
    "    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
    "    s.settimeout(1)\n"
    "    s.connect(('127.0.0.1', 9))\n"
    "    print('GUARD_NOT_EFFECTIVE: connect() succeeded or was not blocked')\n"
    "except RuntimeError as e:\n"
    "    print('GUARD_EFFECTIVE:', e)\n"
    "except OSError as e:\n"
    "    print('GUARD_NOT_EFFECTIVE (raw OSError reached network layer):', type(e).__name__, e)\n"
    "finally:\n"
    "    try:\n"
    "        s.close()\n"
    "    except Exception:\n"
    "        pass\n"
)


def main() -> int:
    env = {k: v for k, v in os.environ.items() if k != "TV_INCLUDE_NETWORK"}
    env["PYTHONPATH"] = str(GUARD)

    # 1) 确认 sitecustomize 确实被加载
    check = subprocess.run(
        [sys.executable, "-c", "import sitecustomize, sys; print('sitecustomize loaded from', sitecustomize.__file__)"],
        env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    # 2) 探针
    probe = subprocess.run(
        [sys.executable, "-c", PROBE],
        env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )

    rec = {
        "evidence_key": "10_socket_guard_negative_control",
        "purpose": "验证 socket 守护确实生效，排除「守护未加载导致空验证」",
        "guard_dir": str(GUARD),
        "env_injected": {"PYTHONPATH": str(GUARD)},
        "sitecustomize_check": {
            "returncode": check.returncode,
            "stdout": check.stdout,
            "stderr": check.stderr,
        },
        "probe": {
            "command_note": "inline: socket.socket().connect(('127.0.0.1', 9))",
            "returncode": probe.returncode,
            "stdout": probe.stdout,
            "stderr": probe.stderr,
        },
        "guard_effective": "GUARD_EFFECTIVE" in probe.stdout,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    out = EVID / "10_socket_guard_negative_control.json"
    with open(out, "x", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False, indent=2) + "\n")

    print("sitecustomize:", check.stdout.strip() or check.stderr.strip())
    print("probe:", probe.stdout.strip() or probe.stderr.strip())
    print("guard_effective =", rec["guard_effective"])
    return 0 if rec["guard_effective"] else 4


if __name__ == "__main__":
    raise SystemExit(main())
