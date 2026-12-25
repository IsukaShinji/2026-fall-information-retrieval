#!/usr/bin/env python3
"""H5i HTTP checks: version, underscore-only 400, normal search fields."""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
OUT = PROJECT / "rag/h5i/h5i_api.json"
BASE = "http://127.0.0.1:8765"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path, timeout=30):
    try:
        with OPENER.open(BASE + path, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def main():
    health_status, health = get("/health")
    empty = urllib.parse.urlencode({"q": "___"})
    search_status, search = get("/search?" + empty + "&top=10")
    ask_status, ask = get("/ask?" + empty)
    normal_status, normal = get(
        "/search?q=" + urllib.parse.quote("中国人民大学") + "&top=3")
    date_keys = ("pub_date", "date_source", "date_confidence", "validity")
    checks = {
        "health": {
            "status": health_status,
            "version": health.get("version"),
            "pass": health_status == 200 and
                    health.get("version") == "h5i-20261124",
        },
        "underscore_search": {
            "status": search_status,
            "message": (search.get("error") or {}).get("message"),
            "pass": search_status == 400 and
                    (search.get("error") or {}).get("message") == "查询无有效词项",
        },
        "underscore_ask": {
            "status": ask_status,
            "message": (ask.get("error") or {}).get("message"),
            "pass": ask_status == 400 and
                    (ask.get("error") or {}).get("message") == "查询无有效词项",
        },
        "normal_search": {
            "status": normal_status,
            "results": len(normal.get("results") or []),
            "date_fields": all(all(key in item for key in date_keys)
                               for item in (normal.get("results") or [])),
            "pass": normal_status == 200 and
                    len(normal.get("results") or []) > 0 and
                    all(all(key in item for key in date_keys)
                        for item in (normal.get("results") or [])),
        },
    }
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
        "pass": all(item["pass"] for item in checks.values()),
    }
    tmp = OUT.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({"pass": payload["pass"], "checks": checks},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
