#!/usr/bin/env python3
"""H5h checks: 25 semantic cases plus judge/empty/startup/eval guards."""

import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
OUT = PROJECT / "rag" / "h5h" / "h5h_unit.json"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    base = load_module("h5f_unit_for_h5h", PROJECT / "rag/h5f/h5f_unit.py")
    base.OUT = OUT
    base.main()
    payload = json.loads(OUT.read_text(encoding="utf-8"))

    server = load_module("rag_server_h5h_unit", SERVER)
    checks = []

    connection = server.open_db()
    try:
        original, used, expression, semantics, hits = server.fast_query(
            connection, "！！！？？？")
    finally:
        connection.close()
    checks.append({"check": "fast_query_empty_plan",
                   "pass": used == [] and expression == "" and semantics == "EMPTY" and hits == 0,
                   "used": used, "expression": expression, "semantics": semantics})

    saved = {name: getattr(server, name) for name in (
        "LLM_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_JUDGE_BASE_URL",
        "LLM_JUDGE_MODEL", "urlopen", "call_llm", "prepare_verification")}
    calls = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"choices":[{"message":{"content":"ok"}}]}'

    def fake_urlopen(request, timeout):
        calls.append({"url": request.full_url, "timeout": timeout})
        return FakeResponse()

    try:
        server.LLM_KEY = "test-key"
        server.LLM_BASE_URL = "https://main.example/v1"
        server.LLM_MODEL = "main-model"
        server.LLM_JUDGE_BASE_URL = "https://judge.example/v1"
        server.LLM_JUDGE_MODEL = "judge-model"
        server.urlopen = fake_urlopen
        content, error = server.call_llm(
            [{"role": "user", "content": "x"}], model="judge-model",
            base_url=server.judge_request_base_url())
        checks.append({
            "check": "call_llm_uses_judge_base",
            "pass": (content == "ok" and error is None and calls and
                     calls[0]["url"] == "https://judge.example/v1/chat/completions" and
                     calls[0]["timeout"] == 30),
            "calls": calls,
        })

        server.LLM_JUDGE_BASE_URL = ""
        same_provider = server.judge_independence_level()
        server.LLM_JUDGE_BASE_URL = "https://judge.example/v1"
        cross_provider = server.judge_independence_level()
        server.LLM_JUDGE_MODEL = ""
        self_judge = server.judge_independence_level()
        checks.append({
            "check": "judge_independence_actual_address",
            "pass": same_provider == "same_provider" and
                    cross_provider == "cross_provider" and self_judge == "self_judge",
            "same_provider": same_provider,
            "cross_provider": cross_provider,
            "self_judge": self_judge,
        })

        judge_calls = []
        original_prepare = server.prepare_verification

        def fake_prepare(_answer, _citations):
            return ([{"claim_id": "c1", "text": "x", "citation_nums": [1]}],
                    [{"pair_id": "p1", "claim_id": "c1", "citation_n": 1,
                      "claim": "x", "evidence": "x"}],
                    [])

        def fake_judge_call(_messages, model=None, base_url=None):
            judge_calls.append({"model": model, "base_url": base_url})
            return '{"items":[{"id":"p1","label":"support"}]}', None

        server.prepare_verification = fake_prepare
        server.call_llm = fake_judge_call
        verdict = server.verify_answer("x[1]", [])
        checks.append({
            "check": "verify_answer_passes_judge_base",
            "pass": (verdict.get("status") == "answered" and judge_calls and
                     judge_calls[0]["base_url"] == server.judge_request_base_url()),
            "calls": judge_calls,
        })
        server.prepare_verification = original_prepare
    finally:
        for name, value in saved.items():
            setattr(server, name, value)

    missing_date = PROJECT / "rag/h5h/no_such_date.sqlite"
    if missing_date.exists():
        missing_date.unlink()
    started = subprocess.run(
        [sys.executable, str(SERVER), "--date", str(missing_date), "--port", "8877"],
        capture_output=True, text=True, timeout=30)
    checks.append({
        "check": "missing_date_exit_4",
        "pass": started.returncode == 4 and str(missing_date) in started.stderr,
        "returncode": started.returncode,
        "stderr": started.stderr.strip(),
    })

    g1 = load_module("g1_eval_for_h5h", PROJECT / "rag/g1/g1_eval.py")
    default_skip, auto = g1.resolve_out_dir(True, None)
    default_normal, normal_auto = g1.resolve_out_dir(False, None)
    explicit, explicit_auto = g1.resolve_out_dir(True, "rag/h5h/out")
    checks.append({
        "check": "g1_skip_e2a_default_isolated",
        "pass": (default_skip == PROJECT / "rag/g1/eval_out_skip_e2a" and auto and
                 default_normal == PROJECT / "rag/g1/eval_out" and not normal_auto and
                 explicit == Path("rag/h5h/out") and not explicit_auto),
        "default_skip": str(default_skip),
        "default_normal": str(default_normal),
        "explicit": str(explicit),
    })

    checks.append({"check": "version", "pass": server.VERSION == "h5h-20261124",
                   "version": server.VERSION})
    payload["h5h_checks"] = checks
    payload["h5h_pass"] = all(item["pass"] for item in checks)
    payload["pass"] = bool(payload.get("pass")) and payload["h5h_pass"]
    payload["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    tmp = OUT.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({"pass": payload["pass"], "semantic": payload["h5h_pass"],
                      "checks": len(checks),
                      "failed": [item["check"] for item in checks if not item["pass"]]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
