#!/usr/bin/env python3
"""H5i checks: H5f semantic suite plus judge-key, empty-query and time edges."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
OUT = PROJECT / "rag" / "h5i" / "h5i_unit.json"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    base = load_module("h5f_unit_for_h5i", PROJECT / "rag/h5f/h5f_unit.py")
    base.OUT = OUT
    base.main()
    payload = json.loads(OUT.read_text(encoding="utf-8"))

    server = load_module("rag_server_h5i_unit", SERVER)
    checks = []

    connection = server.open_db()
    try:
        empty_rows = [server.fast_query(connection, query)[1:4]
                      for query in ("！！！？？？", "___")]
    finally:
        connection.close()
    checks.append({
        "check": "fast_query_empty_plan",
        "pass": all(used == [] and expression == "" and semantics == "EMPTY"
                    for used, expression, semantics in empty_rows),
        "plans": empty_rows,
    })

    intent = server.parse_time_intent("去年报到之前")
    checks.append({
        "check": "last_year_before_is_historical_upper",
        "pass": intent["type"] == "historical_upper" and
                intent["years"] == [2025] and intent["upper"] == 2025 and
                intent["recency"] is False,
        "intent": intent,
    })

    saved = {name: getattr(server, name) for name in (
        "LLM_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_JUDGE_KEY",
        "LLM_JUDGE_BASE_URL", "LLM_JUDGE_MODEL", "urlopen", "call_llm",
        "prepare_verification")}
    calls = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"choices":[{"message":{"content":"ok"}}]}'

    def fake_urlopen(request, timeout):
        calls.append({
            "url": request.full_url,
            "timeout": timeout,
            "auth_ok": request.get_header("Authorization") ==
                       "Bearer unit-judge-key",
        })
        return FakeResponse()

    try:
        server.LLM_KEY = "unit-main-key"
        server.LLM_BASE_URL = "https://main.example/v1"
        server.LLM_MODEL = "main-model"
        server.LLM_JUDGE_KEY = "unit-judge-key"
        server.LLM_JUDGE_BASE_URL = "https://judge.example/v1"
        server.LLM_JUDGE_MODEL = "judge-model"
        server.urlopen = fake_urlopen
        content, error = server.call_llm(
            [{"role": "user", "content": "x"}], model="judge-model",
            base_url=server.judge_request_base_url(),
            api_key=server.judge_request_api_key())
        checks.append({
            "check": "call_llm_uses_judge_key_and_base",
            "pass": (content == "ok" and error is None and len(calls) == 1 and
                     calls[0]["url"] ==
                     "https://judge.example/v1/chat/completions" and
                     calls[0]["auth_ok"] and calls[0]["timeout"] == 30),
            "calls": calls,
        })

        cross_provider = server.judge_independence_level()
        server.LLM_JUDGE_KEY = ""
        missing_key = server.judge_independence_level()
        checks.append({
            "check": "judge_key_fallback",
            "pass": server.judge_request_api_key() == "unit-main-key",
            "judge_key_falls_back_to_main": server.judge_request_api_key() ==
                                            "unit-main-key",
        })
        server.LLM_JUDGE_KEY = "unit-judge-key"
        server.LLM_JUDGE_BASE_URL = ""
        missing_base = server.judge_independence_level()
        server.LLM_JUDGE_BASE_URL = "https://main.example/v1"
        same_provider = server.judge_independence_level()
        server.LLM_JUDGE_MODEL = ""
        self_judge = server.judge_independence_level()
        checks.append({
            "check": "judge_independence_requires_base_and_key",
            "pass": cross_provider == "cross_provider" and
                    missing_key == "same_key" and missing_base == "same_key" and
                    same_provider == "same_provider" and
                    self_judge == "self_judge",
            "cross_provider": cross_provider,
            "missing_key": missing_key,
            "missing_base": missing_base,
            "same_provider": same_provider,
            "self_judge": self_judge,
        })

        judge_calls = []
        original_prepare = server.prepare_verification

        def fake_prepare(_answer, _citations):
            return ([{"claim_id": "c1", "text": "x", "citation_nums": [1]}],
                    [{"pair_id": "p1", "claim_id": "c1", "citation_n": 1,
                      "claim": "x", "evidence": "x"}],
                    [])

        def fake_judge_call(_messages, model=None, base_url=None, api_key=None):
            judge_calls.append({"model": model, "base_url": base_url,
                                "api_key": api_key})
            return '{"items":[{"id":"p1","label":"support"}]}', None

        server.prepare_verification = fake_prepare
        server.call_llm = fake_judge_call
        verdict = server.verify_answer("x[1]", [])
        checks.append({
            "check": "verify_answer_passes_judge_key_and_base",
            "pass": (verdict.get("status") == "answered" and judge_calls and
                     judge_calls[0]["base_url"] ==
                     server.judge_request_base_url() and
                     judge_calls[0]["api_key"] == server.judge_request_api_key()),
            "calls": judge_calls,
        })
        server.prepare_verification = original_prepare
    finally:
        for name, value in saved.items():
            setattr(server, name, value)

    checks.append({
        "check": "version",
        "pass": server.VERSION == "h5i-20261124",
        "version": server.VERSION,
    })

    payload["h5i_checks"] = checks
    payload["h5i_pass"] = all(item["pass"] for item in checks)
    payload["pass"] = bool(payload.get("pass")) and payload["h5i_pass"]
    payload["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    tmp = OUT.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({
        "pass": payload["pass"],
        "semantic": payload.get("required_count", len(payload.get("required", []))),
        "h5i_checks": len(checks),
        "failed": [item["check"] for item in checks if not item["pass"]],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
