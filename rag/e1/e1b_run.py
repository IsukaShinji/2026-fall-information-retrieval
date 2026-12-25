#!/usr/bin/env python3
"""E1b: run all dev answerable/refusal questions and compute answer-level metrics."""

import argparse
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

import jieba


HOME = Path.home()
WORK = HOME / "search3_work"
APP = WORK / "rag" / "app"
DEV = WORK / "rag" / "eval" / "queries_dev.jsonl"
E1A = WORK / "rag" / "e1" / "e1a_para_level.json"
OUT_JSONL = WORK / "rag" / "e1" / "e1b_answers.jsonl"
OUT_METRICS = WORK / "rag" / "e1" / "e1b_metrics.json"
BASE_URL = "http://127.0.0.1:8765"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

sys.path.insert(0, str(APP))
import server as app_server  # noqa: E402

STOPWORDS = app_server.CLAIM_STOP
JUDGE_BASE_URL = (os.environ.get("RAG_LLM_JUDGE_BASE_URL") or
                  os.environ.get("RAG_LLM_BASE_URL", "")).strip()
JUDGE_MODEL = os.environ.get("RAG_LLM_JUDGE_MODEL", "").strip()
API_KEY = os.environ.get("RAG_LLM_API_KEY", "").strip()
WORD_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")
CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def load_rows():
    rows = [json.loads(line) for line in open(DEV, encoding="utf-8")]
    answerable = [row for row in rows if row["answerable"]]
    refusals = [row for row in rows if not row["answerable"]]
    if len(answerable) != 18 or len(refusals) != 6 or len(rows) != 24:
        raise RuntimeError("dev split must contain 18 answerable + 6 refusals")
    for row in rows:
        if row["split"] != "dev":
            raise RuntimeError(f"non-dev row: {row['qid']}")
    return rows


def http_json(url, payload=None, timeout=180, extra_headers=None):
    data = None
    headers = {"Accept": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if data else "GET")
    started = time.perf_counter()
    try:
        with OPENER.open(request, timeout=timeout) as response:
            body = response.read()
            status = response.status
    except urllib.error.HTTPError as exc:
        body = exc.read()
        status = exc.code
    except Exception as exc:
        return None, None, (time.perf_counter() - started) * 1000, str(exc)
    elapsed = (time.perf_counter() - started) * 1000
    try:
        obj = json.loads(body.decode("utf-8"))
    except Exception as exc:
        return status, None, elapsed, f"invalid_json: {exc}"
    return status, obj, elapsed, None


def ask_once(query, timeout=180):
    url = BASE_URL + "/ask?" + urllib.parse.urlencode({"q": query})
    status, obj, elapsed, error = http_json(url, timeout=timeout)
    return {
        "http_status": status,
        "response": obj,
        "client_ms": round(elapsed, 3),
        "client_error": error,
    }


def ask_with_retry(query):
    attempts = [ask_once(query)]
    first = attempts[0]
    first_status = (first.get("response") or {}).get("status")
    should_retry = first.get("http_status") != 200 or first_status == "degraded"
    degraded_initial = None
    if should_retry:
        degraded_initial = first
        time.sleep(1.0)
        attempts.append(ask_once(query))
    return attempts, degraded_initial


def strip_code_fence(text):
    text = (text or "").strip()
    if text.startswith("```"):
        text = CODE_FENCE_RE.sub("", text).strip()
    return text


def coverage_call(query, answer, key_points):
    if not (API_KEY and JUDGE_BASE_URL and JUDGE_MODEL):
        return {
            "status": "coverage_unavailable",
            "error": "missing judge environment",
            "attempts": 0,
            "points": [None] * len(key_points),
        }
    point_rows = [{"id": f"p{i + 1}", "point": point}
                  for i, point in enumerate(key_points)]
    system = (
        "你是严格的要点覆盖判定器。只依据给定答案判断每个要点是否被答案覆盖，"
        "不能使用外部知识。只输出 JSON："
        '{"items":[{"id":"p1","covered":true}]}。'
        ' 每个 id 必须出现，covered 只能是 true 或 false。'
    )
    user = json.dumps({
        "question": query,
        "answer": answer,
        "key_points": point_rows,
    }, ensure_ascii=False)
    url = JUDGE_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": JUDGE_MODEL,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    tried = []
    for attempt in (1, 2):
        status, obj, elapsed, error = http_json(
            url, payload=payload, timeout=60,
            extra_headers={"Authorization": "Bearer " + API_KEY})
        content = None
        if isinstance(obj, dict):
            try:
                content = obj["choices"][0]["message"]["content"]
            except Exception:
                content = None
        parsed = None
        parse_error = None
        if not content:
            parse_error = error or "empty_output"
        else:
            clean = strip_code_fence(content)
            try:
                decoded = json.loads(clean)
                items = decoded.get("items") if isinstance(decoded, dict) else decoded
                if not isinstance(items, list):
                    raise ValueError("items is not a list")
                by_id = {}
                for item in items:
                    if not isinstance(item, dict):
                        raise ValueError("item is not an object")
                    point_id = str(item.get("id") or item.get("point_id") or "")
                    covered = item.get("covered")
                    if isinstance(covered, str):
                        covered = covered.strip().lower()
                        if covered not in ("true", "false"):
                            raise ValueError("covered is not boolean")
                        covered = covered == "true"
                    if not isinstance(covered, bool):
                        raise ValueError("covered is not boolean")
                    by_id[point_id] = covered
                required = [row["id"] for row in point_rows]
                if set(by_id) != set(required):
                    raise ValueError("coverage point ids mismatch")
                parsed = [by_id[point_id] for point_id in required]
            except Exception as exc:
                parse_error = f"parse_error: {exc}"
        tried.append({
            "attempt": attempt,
            "http_status": status,
            "client_ms": round(elapsed, 3),
            "error": error,
            "parse_error": parse_error,
        })
        if parsed is not None:
            return {
                "status": "ok",
                "model": JUDGE_MODEL,
                "attempts": tried,
                "points": parsed,
                "raw_response": content,
            }
        if attempt == 1:
            time.sleep(1.0)
    return {
        "status": "coverage_unavailable",
        "model": JUDGE_MODEL,
        "attempts": tried,
        "points": [None] * len(key_points),
    }


def keywords_for(point):
    found = []
    for token in jieba.cut(point or ""):
        token = token.strip()
        if len(token) < 2 or token in STOPWORDS or not WORD_RE.search(token):
            continue
        if token not in found:
            found.append(token)
        if len(found) >= 3:
            break
    return found


def term_coverage(answer, key_points):
    answer_lower = (answer or "").lower()
    points = []
    for point in key_points:
        keywords = keywords_for(point)
        hits = []
        for keyword in keywords:
            needle = keyword.lower()
            positions = []
            start = 0
            while needle:
                index = answer_lower.find(needle, start)
                if index < 0:
                    break
                positions.append(index)
                start = index + 1
            hits.append({"keyword": keyword, "positions": positions})
        covered = bool(answer) and sum(bool(hit["positions"]) for hit in hits) >= 2
        points.append({
            "keywords": keywords,
            "hits": hits,
            "covered": covered,
        })
    return points


def pct_stats(values):
    values = [value for value in values if value is not None]
    if not values:
        return {"mean": None, "p50": None, "max": None, "n": 0}
    return {
        "mean": round(statistics.fmean(values), 3),
        "p50": round(statistics.median(values), 3),
        "max": round(max(values), 3),
        "n": len(values),
    }


def coverage_summary(rows, judge=False):
    total = sum(len(row["key_points"]) for row in rows)
    unavailable = 0
    covered = 0
    queries_any = 0
    queries_all = 0
    for row in rows:
        if judge:
            if row["final_status"] != "answered":
                # A refusal is an end-to-end miss, not a judge failure: it
                # stays in the all-18 denominator as uncovered.
                flags = []
                row_covered = 0
            else:
                flags = row["judge_coverage"]["points"]
                unavailable += sum(flag is None for flag in flags)
                flags = [flag for flag in flags if flag is not None]
                row_covered = sum(bool(flag) for flag in flags)
        else:
            flags = [point["covered"] for point in row["term_coverage"]]
            row_covered = sum(bool(flag) for flag in flags)
        covered += row_covered
        queries_any += int(row_covered > 0)
        queries_all += int(row_covered == len(row["key_points"]))
    denominator = total - unavailable if judge else total
    return {
        "covered": covered,
        "denominator": denominator,
        "total_points": total,
        "coverage_unavailable_points": unavailable,
        "rate": round(covered / denominator, 4) if denominator else None,
        "queries_any": queries_any,
        "queries_all": queries_all,
        "n_queries": len(rows),
    }


def failure_for(row, e1a_by_qid):
    status = row["final_status"]
    if status == "degraded":
        return "degraded", (row.get("response") or {}).get("reason")
    if row["should_refuse"]:
        if status == "answered":
            return "under_refusal", "answered_on_refusal"
        return None, None
    if status == "refused":
        return "over_refusal", (row.get("response") or {}).get("reason")
    if status == "answered":
        if sum(point["covered"] for point in row["term_coverage"]) == 0:
            e1a_row = e1a_by_qid.get(row["qid"], {})
            if e1a_row.get("hit_any"):
                return "generation_insufficient", \
                    "answered_with_zero_key_point_coverage"
            return e1a_row.get("failure") or "ranking", \
                "answered_with_zero_key_point_coverage"
    return None, None


def external_candidates(rows, e1a_by_qid):
    candidates = []
    for row in rows:
        diagnostics = e1a_by_qid.get(row["qid"], {}).get("point_diagnostics") or []
        for index, term_point in enumerate(row["term_coverage"]):
            judge_point = row["judge_coverage"]["points"][index]
            ceiling_covered = bool(diagnostics[index]["covered_by_top5"]) \
                if index < len(diagnostics) else False
            beyond = (term_point["covered"] or judge_point is True) and not ceiling_covered
            if beyond:
                candidates.append({
                    "qid": row["qid"],
                    "point_index": index + 1,
                    "keywords": term_point["keywords"],
                    "term_covered": term_point["covered"],
                    "judge_covered": judge_point,
                    "e1a_top5_covered": ceiling_covered,
                })
    return candidates


def build_metrics(rows, e1a):
    answerable = [row for row in rows if not row["should_refuse"]]
    refusals = [row for row in rows if row["should_refuse"]]
    answered = [row for row in answerable if row["final_status"] == "answered"]
    degraded = [row for row in rows if row["final_status"] == "degraded"]
    answer_pairs = []
    support_pairs = []
    support_rates = []
    claim_counts = []
    answer_chars = []
    for row in answered:
        verification = (row.get("response") or {}).get("verification") or {}
        pairs = int(verification.get("citation_count") or 0)
        support = int(verification.get("support_count") or 0)
        answer_pairs.append(pairs)
        support_pairs.append(support)
        support_rates.append(support / pairs if pairs else 0.0)
        claim_counts.append(len(verification.get("claims") or []))
        answer_chars.append(len((row.get("response") or {}).get("answer") or ""))
    term_all = coverage_summary(answerable, judge=False)
    term_answered = coverage_summary(answered, judge=False)
    judge_all = coverage_summary(answerable, judge=True)
    judge_answered = coverage_summary(answered, judge=True)
    e1a_by_qid = {row["qid"]: row for row in e1a["per_query"]}
    ceiling = e1a["denominators"]["all18"]["point_recall_at_5"]
    ceiling_rate = ceiling["hits"] / ceiling["total"] if ceiling["total"] else None
    term_rate = term_all["rate"]
    judge_rate = judge_all["rate"]
    exceeds = any(rate is not None and ceiling_rate is not None and rate > ceiling_rate
                  for rate in (term_rate, judge_rate))
    failures = {}
    for row in rows:
        failures[row["qid"]] = {
            "status": row["final_status"],
            "failure": row["failure"],
            "detail": row["failure_detail"],
        }
    return {
        "denominators": {
            "dev_answerable": len(answerable),
            "dev_refusal": len(refusals),
            "answered": len(answered),
            "refused": sum(row["final_status"] == "refused" for row in rows),
            "degraded": len(degraded),
        },
        "end_to_end": {
            "answer_rate": round(len(answered) / len(answerable), 4),
            "over_refusal": sum(row["final_status"] == "refused" for row in answerable),
            "over_refusal_rate": round(sum(row["final_status"] == "refused" for row in answerable) / len(answerable), 4),
            "refusal_accuracy": sum(row["final_status"] == "refused" for row in refusals),
            "refusal_accuracy_rate": round(sum(row["final_status"] == "refused" for row in refusals) / len(refusals), 4),
            "under_refusal": sum(row["final_status"] == "answered" for row in refusals),
            "under_refusal_rate": round(sum(row["final_status"] == "answered" for row in refusals) / len(refusals), 4),
            "degraded": len(degraded),
            "degraded_initial": sum(row.get("degraded_initial") is not None for row in rows),
        },
        "citation": {
            "answered_answers": len(answered),
            "pair_count": sum(answer_pairs),
            "support_count": sum(support_pairs),
            "micro_support_rate": round(sum(support_pairs) / sum(answer_pairs), 4) if sum(answer_pairs) else None,
            "macro_support_rate": round(statistics.fmean(support_rates), 4) if support_rates else None,
        },
        "answer_shape": {
            "claim_density": round(statistics.fmean(claim_counts), 3) if claim_counts else None,
            "claim_density_definition": "mean claims per answered answer",
            "claims_per_100_chars": round(100 * sum(claim_counts) / sum(answer_chars), 3) if sum(answer_chars) else None,
            "answer_chars": pct_stats(answer_chars),
        },
        "timings_ms": {
            "all": {
                "generation": pct_stats([(row.get("response") or {}).get("generation_ms") for row in rows]),
                "judge": pct_stats([(row.get("response") or {}).get("judge_ms") for row in rows]),
                "total": pct_stats([(row.get("response") or {}).get("took_ms") for row in rows]),
            },
            "answered": {
                "generation": pct_stats([(row.get("response") or {}).get("generation_ms") for row in answered]),
                "judge": pct_stats([(row.get("response") or {}).get("judge_ms") for row in answered]),
                "total": pct_stats([(row.get("response") or {}).get("took_ms") for row in answered]),
            },
        },
        "coverage": {
            "term": {"all18": term_all, "answered": term_answered},
            "judge": {"all18": judge_all, "answered": judge_answered},
            "e1a_paragraph_ceiling": {
                "hits": ceiling["hits"],
                "total": ceiling["total"],
                "rate": round(ceiling_rate, 4) if ceiling_rate is not None else None,
            },
            "exceeds_paragraph_ceiling": exceeds,
            "external_knowledge_triggered": exceeds,
            "external_knowledge_flag": "external_knowledge" if exceeds else None,
            "external_knowledge_rule": (
                "only flag if the E1b term or judge all-18 coverage exceeds "
                "the E1a paragraph ceiling; per-point beyond-gold diagnostics "
                "are not by themselves external knowledge"),
            "beyond_e1a_gold_top5_candidates": external_candidates(answerable, e1a_by_qid),
        },
        "judge_independence": {
            "model": JUDGE_MODEL,
            "level": app_server.judge_independence_level(),
            "self_judge": False,
            "weighted": "same_provider: report but downweight; main conclusion awaits E2 human kappa or cross-provider review",
        },
        "failures": failures,
        "failure_counts": dict(Counter(
            value["failure"] for value in failures.values() if value["failure"])),
        "diagnostics": {
            "gold_doc_miss_answered": [
                row["qid"] for row in answerable
                if row["final_status"] == "answered"
                and e1a_by_qid.get(row["qid"], {}).get("doc_rank") is None
            ],
            "gold_doc_miss_refused": [
                row["qid"] for row in answerable
                if row["final_status"] == "refused"
                and e1a_by_qid.get(row["qid"], {}).get("doc_rank") is None
            ],
            "answered_with_zero_term_coverage": [
                row["qid"] for row in answerable
                if row["final_status"] == "answered"
                and sum(point["covered"] for point in row["term_coverage"]) == 0
            ],
        },
    }


def finalize(output_rows, e1a):
    if len(output_rows) != 24:
        raise RuntimeError(f"expected 24 output rows, got {len(output_rows)}")
    metrics = build_metrics(output_rows, e1a)
    metrics["expected_judge_independence"] = "same_provider"
    metrics["all_responses_same_provider"] = all(
        (row.get("response") or {}).get("judge_independence") == "same_provider"
        for row in output_rows)
    metrics["all_judge_models_match"] = all(
        (row.get("response") or {}).get("judge_model") == JUDGE_MODEL
        for row in output_rows)
    metrics["command"] = (
        "set -a; . ~/.config/rag_llm.env; set +a; "
        "~/search3_venv/bin/python "
        "/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag/e1/e1b_run.py")
    metrics["doc_db"] = {
        "path": str(app_server.INDEX),
        "bytes": app_server.INDEX.stat().st_size,
        "mtime_ns": app_server.INDEX.stat().st_mtime_ns,
    }
    metrics["para_db"] = {
        "path": str(app_server.PARA_DB),
        "bytes": app_server.PARA_DB.stat().st_size,
        "mtime_ns": app_server.PARA_DB.stat().st_mtime_ns,
    }
    metrics["test_split_read"] = False
    OUT_JSONL.parent.mkdir(parents=True, exist_ok=True)
    tmp_jsonl = OUT_JSONL.with_suffix(".jsonl.tmp")
    tmp_jsonl.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n"
                                 for row in output_rows), encoding="utf-8")
    os.replace(tmp_jsonl, OUT_JSONL)
    tmp_metrics = OUT_METRICS.with_suffix(".json.tmp")
    tmp_metrics.write_text(json.dumps(metrics, ensure_ascii=False, indent=2),
                           encoding="utf-8")
    os.replace(tmp_metrics, OUT_METRICS)
    return metrics


def print_summary(metrics):
    print(json.dumps({
        "end_to_end": metrics["end_to_end"],
        "citation": metrics["citation"],
        "coverage": metrics["coverage"],
        "failure_counts": metrics["failure_counts"],
        "judge_independence": metrics["judge_independence"],
        "all_responses_same_provider": metrics["all_responses_same_provider"],
    }, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--recompute-from-jsonl", action="store_true",
                        help="recompute classifications/metrics without new API calls")
    args = parser.parse_args()
    queries = load_rows()
    e1a = json.loads(E1A.read_text(encoding="utf-8"))
    e1a_by_qid = {row["qid"]: row for row in e1a["per_query"]}
    if args.recompute_from_jsonl:
        output_rows = [json.loads(line) for line in open(OUT_JSONL, encoding="utf-8")]
        expected_qids = [query["qid"] for query in queries]
        actual_qids = [row["qid"] for row in output_rows]
        if actual_qids != expected_qids:
            raise RuntimeError("saved JSONL qids do not match dev order")
        for row in output_rows:
            row["failure"], row["failure_detail"] = failure_for(row, e1a_by_qid)
        metrics = finalize(output_rows, e1a)
        print_summary(metrics)
        return

    rows = queries
    output_rows = []
    for index, query in enumerate(rows, 1):
        attempts, degraded_initial = ask_with_retry(query["query"])
        final = attempts[-1]
        response = final.get("response") or {}
        final_status = response.get("status") or "degraded"
        key_points = query.get("key_points") or []
        term_points = term_coverage(response.get("answer"), key_points) \
            if final_status == "answered" else []
        judge = {
            "status": "not_answered",
            "model": JUDGE_MODEL,
            "attempts": [],
            "points": [None] * len(key_points),
        }
        if final_status == "answered":
            judge = coverage_call(query["query"], response.get("answer"), key_points)
        elif final_status == "refused":
            judge["status"] = "no_answer"
        row = {
            "qid": query["qid"],
            "query": query["query"],
            "category": query["category"],
            "answerable": bool(query["answerable"]),
            "should_refuse": bool(query.get("should_refuse")),
            "refusal_label": query.get("refusal_label"),
            "key_points": key_points,
            "attempts": [{
                "http_status": attempt.get("http_status"),
                "status": (attempt.get("response") or {}).get("status"),
                "reason": (attempt.get("response") or {}).get("reason"),
                "client_ms": attempt.get("client_ms"),
                "client_error": attempt.get("client_error"),
            } for attempt in attempts],
            "degraded_initial": None if degraded_initial is None else {
                "http_status": degraded_initial.get("http_status"),
                "response": degraded_initial.get("response"),
            },
            "final_status": final_status,
            "response": response,
            "term_coverage": term_points,
            "judge_coverage": judge,
        }
        row["failure"], row["failure_detail"] = failure_for(row, e1a_by_qid)
        output_rows.append(row)
        print(f"[{index}/{len(rows)}] {row['qid']} {final_status} "
              f"judge_coverage={judge['status']} failure={row['failure']}",
              flush=True)
    metrics = finalize(output_rows, e1a)
    print_summary(metrics)


if __name__ == "__main__":
    main()
