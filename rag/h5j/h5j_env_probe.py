#!/usr/bin/env python3
"""Print the judge environment visible to run.sh without printing secrets."""

import json
import os


print(json.dumps({
    "judge_model": os.environ.get("RAG_LLM_JUDGE_MODEL", ""),
    "judge_base": os.environ.get("RAG_LLM_JUDGE_BASE_URL", ""),
    "judge_key_set": bool(os.environ.get("RAG_LLM_JUDGE_API_KEY", "")),
    "main_model_present": bool(os.environ.get("RAG_LLM_MODEL", "")),
}, ensure_ascii=False))
