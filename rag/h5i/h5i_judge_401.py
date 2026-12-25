#!/usr/bin/env python3
"""Verify a bad judge key degrades cleanly without exposing the key."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
OUT = PROJECT / "rag/h5i/h5i_judge401.json"
LOG = PROJECT / "rag/h5i/h5i_judge401_access.jsonl"
BASE = "http://127.0.0.1:8765"
QUERY = "中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path, timeout=180):
    try:
        with OPENER.open(BASE + path, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def main():
    status, ask = get("/ask?q=" + urllib.parse.quote(QUERY))
    health_status, health = get("/health", timeout=30)
    time.sleep(0.2)
    log_text = LOG.read_text(encoding="utf-8") if LOG.exists() else ""
    verification = ask.get("verification") or {}
    checks = {
        "ask_http_200": status == 200,
        "ask_status_degraded": ask.get("status") == "degraded",
        "verification_unavailable": ask.get("reason") == "verification_unavailable",
        "judge_error_401": verification.get("judge_error") == "http_401",
        "independence_same_key": ask.get("judge_independence") == "same_key",
        "health_after_200": health_status == 200 and
                             health.get("version") == "h5i-20261124",
        "log_has_no_fake_key": "invalid-h5i-key" not in log_text,
        "log_has_no_bearer": "Bearer" not in log_text,
    }
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "query": QUERY,
        "http_status": status,
        "ask_status": ask.get("status"),
        "reason": ask.get("reason"),
        "judge_error": verification.get("judge_error"),
        "judge_independence": ask.get("judge_independence"),
        "citations": len(ask.get("citations") or []),
        "generation_ms": ask.get("generation_ms"),
        "judge_ms": ask.get("judge_ms"),
        "checks": {key: bool(value) for key, value in checks.items()},
        "pass": all(checks.values()),
    }
    tmp = OUT.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({"pass": payload["pass"], "http": status,
                      "status": payload["ask_status"],
                      "reason": payload["reason"],
                      "judge_error": payload["judge_error"],
                      "checks": payload["checks"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
