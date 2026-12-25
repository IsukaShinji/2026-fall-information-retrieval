#!/usr/bin/env python3
"""H2 API verifier: F0 regression on non-time queries + time-intent behaviour."""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
BASELINE = Path.home() / "search3_work" / "rag" / "app" / "d0_baseline_top10.json"
OUT = PROJECT / "rag" / "h2" / "h2_api_check.json"
BASE = "http://127.0.0.1:8765"
DATE_FIELDS = ("pub_date", "date_source", "date_confidence", "validity")
TIME_CASES = [
    "中国人民大学2023年接收推免生的报名方式是什么？",
    "2013-2014学年秋季学期选课时间是怎么安排的？",
    "中国人民大学最新本科招生简章在哪里查看？",
    "今年商学院EMBA复试报到时间是什么时候？",
    "2020年以前同等学力人员申请硕士学位课程考试有什么要求？",
    "2027年秋季学期校历什么时候发布？",
    "中国人民大学高瓴人工智能学院2022年优秀大学生夏令营申请条件是什么？",
    "2019年校级境外交换学习项目面试地点在哪里？",
    "目前在职女职工特殊疾病互助保障活动怎么办理？",
    "历年统计与大数据研究院硕士复试报到安排有什么变化？",
]


def get_json(path, params, timeout=60):
    query = urllib.parse.urlencode(params)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(BASE + path + "?" + query,
                                     headers={"Accept": "application/json"})
    started = time.perf_counter()
    try:
        with opener.open(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
            return response.status, body, round((time.perf_counter() - started) * 1000, 1)
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8"))
        except Exception:
            body = {}
        return exc.code, body, round((time.perf_counter() - started) * 1000, 1)


def main():
    baseline = json.load(open(BASELINE, encoding="utf-8"))
    checks, cases = [], []
    for qid, item in baseline.items():
        status, body, elapsed = get_json("/search", {"q": item["query"], "top": 10})
        got = [(row["rank"], row["sha1"], row["score"]) for row in body.get("results", [])]
        want = [(row["rank"], row["sha1"], row["score"]) for row in item["results"]]
        fields_ok = all(all(key in row for key in DATE_FIELDS)
                        for row in body.get("results", []))
        scores = [row.get("score") for row in body.get("results", [])]
        monotonic = all(scores[i] >= scores[i + 1]
                        for i in range(len(scores) - 1))
        checks.append({
            "qid": qid,
            "query": item["query"],
            "status": status,
            "took_ms": elapsed,
            "time_intent": body.get("time_intent"),
            "time_changed": body.get("time_changed"),
            "time_reordered": body.get("time_reordered"),
            "date_fields_ok": fields_ok,
            "score_monotonic": monotonic,
            "identical_to_f0": got == want,
            "diff_count": sum(1 for a, b in zip(got, want) if a != b) + abs(len(got) - len(want)),
        })
        print(qid, body.get("time_intent"), body.get("time_changed"),
              "identical", got == want, "diff", checks[-1]["diff_count"], flush=True)

    for query in TIME_CASES:
        status, body, elapsed = get_json("/search", {"q": query, "top": 5})
        rows = body.get("results", [])
        scores = [row.get("score") for row in rows]
        ask_status, ask_body, _ = get_json("/ask", {"q": query})
        cases.append({
            "query": query,
            "search": {
                "status": status, "took_ms": elapsed,
                "time_intent": body.get("time_intent"),
                "time_changed": body.get("time_changed"),
                "time_reordered": body.get("time_reordered"),
                "time_meta": body.get("time_meta"),
                "years": [row.get("pub_date")[:4] if row.get("pub_date") else None
                          for row in rows],
                "validity": [row.get("validity") for row in rows],
                "date_fields_ok": all(all(key in row for key in DATE_FIELDS) for row in rows),
                "score_monotonic": all(scores[i] >= scores[i + 1]
                                       for i in range(len(scores) - 1)),
            },
            "ask": {
                "status": ask_status,
                "error": (ask_body.get("error") or {}).get("code"),
            },
        })
        print("case", body.get("time_intent"), ask_status,
              [row.get("pub_date") for row in rows], flush=True)

    payload = {
        "base_url": BASE,
        "f0_checks": checks,
        "f0_non_time_identical": all(
            row["identical_to_f0"] for row in checks
            if row["time_intent"] in ("none", "historical")),
        "f0_time_changed": [row["qid"] for row in checks if row["time_changed"]],
        "time_cases": cases,
    }
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    tmp.replace(OUT)
    print(json.dumps({"f0_non_time_identical": payload["f0_non_time_identical"],
                      "f0_time_changed": payload["f0_time_changed"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
