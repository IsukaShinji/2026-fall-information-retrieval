#!/usr/bin/env python3
"""Probe the configured OpenAI-compatible endpoint for an independent judge model.

The API key is read from the environment and never written to the result or
printed. Run this script after sourcing ~/.config/rag_llm.env.
"""

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


OUT_DIR = Path.home() / "search3_work" / "rag" / "e1"
OUT = OUT_DIR / "e1_0_models.json"
VARS = ("RAG_LLM_API_KEY", "RAG_LLM_BASE_URL", "RAG_LLM_MODEL",
        "RAG_LLM_JUDGE_MODEL")


def env_flags():
    return {name: bool(os.environ.get(name)) for name in VARS}


def redact(text, secret):
    text = text or ""
    if secret:
        text = text.replace(secret, "<redacted>")
    return text[:2000]


def infer_judge(models, current):
    candidates = [m for m in models if m and m != current]
    if not candidates:
        return None, "no model ID differs from RAG_LLM_MODEL"

    def score(model):
        low = model.lower()
        reasoning = ("reasoner", "reasoning", "thinking", "think", "-r1",
                     "o1", "o3", "qwq")
        embeddings = ("embedding", "whisper", "tts", "image", "audio",
                      "vision", "-vl")
        return (sum(token in low for token in reasoning),
                -sum(token in low for token in embeddings))

    ranked = sorted(candidates, key=lambda m: (score(m), m), reverse=True)
    chosen = ranked[0]
    reason = ("prefers a reasoning-oriented model; verify provider "
              "independence before treating it as a cross-provider judge")
    return chosen, reason


def main():
    flags = env_flags()
    key = os.environ.get("RAG_LLM_API_KEY", "")
    base = os.environ.get("RAG_LLM_BASE_URL", "").rstrip("/")
    current = os.environ.get("RAG_LLM_MODEL", "")
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "env_presence": flags,
        "base_url": base or None,
        "current_model": current or None,
        "http_status": None,
        "models": [],
        "distinct_candidates": [],
        "suggested_judge_model": None,
        "suggestion_reason": None,
        "single_model": None,
        "judge_ready": False,
        "probe_status": None,
        "error": None,
    }
    if not key or not base or not current:
        result["probe_status"] = "missing_env"
        result["error"] = "API key, base URL, or generation model is missing"
    else:
        url = base + "/models"
        request = urllib.request.Request(
            url,
            headers={"Authorization": "Bearer " + key,
                     "Accept": "application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status = response.status
                body = response.read().decode("utf-8", "replace")
            result["http_status"] = status
            payload = json.loads(body)
            rows = payload.get("data") or []
            models = []
            for row in rows:
                if isinstance(row, dict) and row.get("id"):
                    model_id = str(row["id"])
                    if model_id not in models:
                        models.append(model_id)
            result["models"] = models
            result["distinct_candidates"] = [m for m in models if m != current]
            result["single_model"] = len(models) < 2
            judge, reason = infer_judge(models, current)
            result["suggested_judge_model"] = judge
            result["suggestion_reason"] = reason
            result["judge_ready"] = bool(judge)
            result["probe_status"] = "ok" if judge else "single_model"
        except urllib.error.HTTPError as exc:
            result["http_status"] = exc.code
            result["probe_status"] = "blocked_http"
            result["single_model"] = exc.code in (401, 404)
            result["error"] = redact(exc.read().decode("utf-8", "replace"), key)
        except urllib.error.URLError as exc:
            result["probe_status"] = "network_error"
            result["error"] = redact(str(exc.reason), key)
        except (ValueError, json.JSONDecodeError) as exc:
            result["probe_status"] = "parse_error"
            result["error"] = redact(str(exc), key)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    os.replace(tmp, OUT)
    print(json.dumps({
        "probe_status": result["probe_status"],
        "http_status": result["http_status"],
        "current_model": result["current_model"],
        "models": result["models"],
        "suggested_judge_model": result["suggested_judge_model"],
        "judge_ready": result["judge_ready"],
        "single_model": result["single_model"],
        "env_presence": result["env_presence"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
