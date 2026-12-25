#!/usr/bin/env python3
"""H5j checks: H5f 25 semantic cases plus relative-year masking and run.sh overrides."""

import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
PROBE = PROJECT / "rag" / "h5j" / "h5j_env_probe.py"
OUT = PROJECT / "rag" / "h5j" / "h5j_unit.json"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    base = load_module("h5f_unit_for_h5j", PROJECT / "rag/h5f/h5f_unit.py")
    base.OUT = OUT
    base.main()
    payload = json.loads(OUT.read_text(encoding="utf-8"))

    server = load_module("rag_server_h5j_unit", SERVER)
    checks = []

    cross = server.parse_time_intent("去年发布的2020年以前规定")
    plain = server.parse_time_intent("去年报到之前")
    checks.append({
        "check": "relative_upper_does_not_cross_year",
        "pass": cross["type"] == "historical_upper" and
                cross["upper"] == 2020 and cross["years"] == [2020] and
                2025 not in cross["years"] and
                plain["type"] == "historical_upper" and
                plain["upper"] == 2025 and plain["years"] == [2025],
        "cross_year": cross,
        "plain_relative": plain,
    })

    env = os.environ.copy()
    env.update({
        "RAG_SERVER": str(PROBE),
        "RAG_LLM_JUDGE_MODEL": "h5j-override-model",
        "RAG_LLM_JUDGE_BASE_URL": "https://judge.h5j.example/v1",
        "RAG_LLM_JUDGE_API_KEY": "h5j-fake-key",
    })
    proc = subprocess.run(
        ["bash", "rag/current/run.sh"],
        cwd=PROJECT, env=env, text=True, capture_output=True, timeout=30)
    probe = None
    if proc.returncode == 0:
        for line in reversed(proc.stdout.splitlines()):
            try:
                probe = json.loads(line)
                break
            except json.JSONDecodeError:
                continue
    checks.append({
        "check": "run_sh_judge_override",
        "pass": proc.returncode == 0 and probe is not None and
                probe.get("judge_model") == "h5j-override-model" and
                probe.get("judge_base") == "https://judge.h5j.example/v1" and
                probe.get("judge_key_set") is True and
                probe.get("main_model_present") is True,
        "returncode": proc.returncode,
        "probe": probe,
        "stderr": proc.stderr.strip()[-500:],
    })

    payload["h5j_checks"] = checks
    payload["h5j_pass"] = all(item["pass"] for item in checks)
    payload["required_count"] = len(payload.get("required", [])) + len(checks)
    payload["pass"] = bool(payload.get("pass")) and payload["h5j_pass"]
    payload["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    tmp = OUT.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({
        "pass": payload["pass"],
        "required": payload["required_count"],
        "h5j_checks": len(checks),
        "failed": [item["check"] for item in checks if not item["pass"]],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
