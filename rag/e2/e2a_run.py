#!/usr/bin/env python3
"""E2a: one-shot test evaluation with a frozen retrieval/generation/judge config."""

import argparse
import csv
import hashlib
import json
import math
import os
import random
import socket
import statistics
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path


HOME = Path.home()
WORK = HOME / "search3_work"
PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
APP = WORK / "rag" / "app"
E1_DIR = PROJECT / "rag" / "e1"
E1B_METRICS = WORK / "rag" / "e1" / "e1b_metrics.json"
TEST = WORK / "rag" / "eval" / "queries_test.jsonl"
CANDIDATES = WORK / "rag" / "eval" / "candidates_20261120.csv"
LOG_DIR = WORK / "rag" / "logs"
OUT_DIR = WORK / "rag" / "e2"
FREEZE = OUT_DIR / "e2a_freeze.json"
OUT_JSONL = OUT_DIR / "e2a_answers.jsonl"
PARTIAL_JSONL = OUT_DIR / "e2a_answers.partial.jsonl"
OUT_METRICS = OUT_DIR / "e2a_metrics.json"
BASE_URL = "http://127.0.0.1:8765"
ASK_TIMEOUT = 60
EXPECTED_ANSWERABLE = 18
EXPECTED_REFUSAL = 6
Z95 = 1.959963984540054

sys.path.insert(0, str(E1_DIR))
sys.path.insert(0, str(APP))
import e1b_run as B  # noqa: E402
import server as app_server  # noqa: E402


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stat_block(path):
    stat = Path(path).stat()
    return {
        "path": str(path),
        "bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "mtime": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
    }


def port_listening(port=8765):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def log_references_to_test():
    matches = []
    if not LOG_DIR.exists():
        return matches
    for path in sorted(LOG_DIR.rglob("*")):
        if not path.is_file():
            continue
        if path.stat().st_size > 20_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "queries_test" in text:
            matches.append(str(path))
    return matches


def build_freeze():
    server_path = APP / "server.py"
    archive_path = PROJECT / "rag" / "d1" / "server.py"
    return {
        "created_at_utc": utc_now(),
        "config_frozen": True,
        "server": {
            **stat_block(server_path),
            "sha256": sha256_file(server_path),
            "version": app_server.VERSION,
            "archive_path": str(archive_path),
            "archive_sha256": sha256_file(archive_path),
        },
        "scorer": {
            "name": "V2 answer-type",
            "bonus": 0.15,
            "cap_per_document": 2,
            "top_k": 5,
            "pool": "doc top-50 -> paragraph pool -> V2 rerank",
        },
        "models": {
            "generation": app_server.LLM_MODEL,
            "judge": app_server.LLM_JUDGE_MODEL or app_server.LLM_MODEL,
            "judge_independence": app_server.judge_independence_level(),
            "judge_base_fallback": "RAG_LLM_JUDGE_BASE_URL or RAG_LLM_BASE_URL",
        },
        "prompts": {
            "version_note": "D1.3 server prompts; unchanged from D1.2b",
            "generation_sha256": hashlib.sha256(
                app_server.SYSTEM_PROMPT.encode("utf-8")).hexdigest(),
            "judge_sha256": hashlib.sha256(
                app_server.JUDGE_SYSTEM_PROMPT.encode("utf-8")).hexdigest(),
        },
        "indexes": {
            "doc": stat_block(app_server.INDEX),
            "para": stat_block(app_server.PARA_DB),
        },
        "test_file_pre_read": {
            **stat_block(TEST),
            "read_content": False,
            "read_note": "stat only for freeze; content is read once by the E2a run",
        },
        "candidate_file": {
            **stat_block(CANDIDATES),
            "sha256": sha256_file(CANDIDATES),
        },
        "historical_log_references_to_queries_test": log_references_to_test(),
        "port_8765_listening_before_run": port_listening(8765),
        "environment_presence": {
            "RAG_LLM_API_KEY": bool(os.environ.get("RAG_LLM_API_KEY")),
            "RAG_LLM_BASE_URL": bool(os.environ.get("RAG_LLM_BASE_URL")),
            "RAG_LLM_MODEL": bool(os.environ.get("RAG_LLM_MODEL")),
            "RAG_LLM_JUDGE_MODEL": bool(os.environ.get("RAG_LLM_JUDGE_MODEL")),
            "RAG_LLM_JUDGE_BASE_URL": bool(os.environ.get("RAG_LLM_JUDGE_BASE_URL")),
        },
    }


def compare_freeze(expected, current):
    keys = ("server", "scorer", "models", "prompts", "indexes",
            "test_file_pre_read", "candidate_file")
    diffs = {}
    for key in keys:
        if expected.get(key) != current.get(key):
            diffs[key] = {"expected": expected.get(key), "current": current.get(key)}
    return diffs


def write_json_atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def write_jsonl_atomic(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n"
                           for row in rows), encoding="utf-8")
    os.replace(tmp, path)


def load_test_rows():
    if OUT_JSONL.exists():
        raise SystemExit("e2a_answers.jsonl already exists; refusing a second test run")
    raw = TEST.read_bytes()
    read_at = utc_now()
    text = raw.decode("utf-8")
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    answerable = [row for row in rows if row["answerable"]]
    refusals = [row for row in rows if not row["answerable"]]
    if len(rows) != 24 or len(answerable) != EXPECTED_ANSWERABLE \
            or len(refusals) != EXPECTED_REFUSAL:
        raise RuntimeError("test split must contain 18 answerable + 6 refusals")
    for row in rows:
        if row["split"] != "test":
            raise RuntimeError(f"non-test row: {row['qid']}")
    metadata = {
        "test_file": str(TEST),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "read_at_utc": read_at,
        "read_mode": "single read of full JSONL into memory",
        "bytes": len(raw),
    }
    return rows, metadata


def load_candidates():
    with open(CANDIDATES, encoding="utf-8", newline="") as handle:
        return {row["candidate_id"]: row for row in csv.DictReader(handle)}


def ask_once(query, timeout=ASK_TIMEOUT):
    url = BASE_URL + "/ask?" + urllib.parse.urlencode({"q": query})
    status, obj, elapsed, error = B.http_json(url, timeout=timeout)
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
    should_retry = (first.get("http_status") != 200
                    or first.get("response") is None
                    or first_status == "degraded")
    degraded_initial = first if should_retry else None
    if should_retry:
        time.sleep(1.0)
        attempts.append(ask_once(query))
    return attempts, degraded_initial


def proportion(count, n):
    count = int(count)
    n = int(n)
    rate = count / n if n else None
    if n:
        p = count / n
        denom = 1 + Z95 * Z95 / n
        center = (p + Z95 * Z95 / (2 * n)) / denom
        margin = Z95 * math.sqrt(
            p * (1 - p) / n + Z95 * Z95 / (4 * n * n)) / denom
        ci = [max(0.0, center - margin), min(1.0, center + margin)]
    else:
        ci = [None, None]
    return {
        "count": count,
        "n": n,
        "rate": round(rate, 4) if rate is not None else None,
        "wilson95": [round(value, 4) if value is not None else None
                     for value in ci],
    }


def bootstrap_mean_ci(values, rounds=10000, seed=42):
    if not values:
        return None
    rng = random.Random(seed)
    samples = []
    for _ in range(rounds):
        samples.append(statistics.fmean(values[rng.randrange(len(values))]
                                         for _ in values))
    samples.sort()
    low = samples[min(len(samples) - 1, int(0.025 * len(samples)))]
    high = samples[min(len(samples) - 1, int(0.975 * len(samples)))]
    return [round(low, 4), round(high, 4)]


def coverage_summary(rows, judge=False):
    total = sum(len(row["key_points"]) for row in rows)
    unavailable = 0
    covered = 0
    queries_any = 0
    queries_all = 0
    for row in rows:
        if judge:
            if row["final_status"] != "answered":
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
        "points": proportion(covered, denominator),
        "queries_any": proportion(queries_any, len(rows)),
        "queries_all": proportion(queries_all, len(rows)),
        "total_points": total,
        "coverage_unavailable_points": unavailable,
        "coverage_unavailable": proportion(unavailable, total),
    }


def candidate_sha1(query, candidates):
    row = candidates.get(query.get("source_candidate_id"))
    return (row or {}).get("sha1") or None


def gold_in_citations(response, gold_sha1):
    if not gold_sha1:
        return None
    return any(citation.get("sha1") == gold_sha1
               for citation in (response.get("citations") or []))


def classify_failure(row):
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
            if row.get("gold_doc_in_citations") is False:
                return "retrieval_miss", "answered_with_zero_coverage_and_gold_doc_absent"
            return "generation_insufficient", "answered_with_zero_key_point_coverage"
    return None, None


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


def dev_comparison():
    if not E1B_METRICS.exists():
        return None
    dev = json.loads(E1B_METRICS.read_text(encoding="utf-8"))
    coverage = dev.get("coverage") or {}
    return {
        "source": str(E1B_METRICS),
        "answer_rate": proportion(15, 18),
        "over_refusal": proportion(3, 18),
        "refusal_accuracy": proportion(6, 6),
        "under_refusal": proportion(0, 6),
        "support_micro": proportion(51, 51),
        "term_all18": proportion(
            coverage["term"]["all18"]["covered"],
            coverage["term"]["all18"]["denominator"]),
        "term_answered": proportion(
            coverage["term"]["answered"]["covered"],
            coverage["term"]["answered"]["denominator"]),
        "judge_all18": proportion(
            coverage["judge"]["all18"]["covered"],
            coverage["judge"]["all18"]["denominator"]),
        "judge_answered": proportion(
            coverage["judge"]["answered"]["covered"],
            coverage["judge"]["answered"]["denominator"]),
        "claim_density": dev["answer_shape"]["claim_density"],
        "answer_chars": dev["answer_shape"]["answer_chars"],
        "note": "descriptive only; no significance claim",
    }


def build_metrics(rows, read_meta):
    answerable = [row for row in rows if not row["should_refuse"]]
    refusals = [row for row in rows if row["should_refuse"]]
    answered = [row for row in answerable if row["final_status"] == "answered"]
    answered_refusals = [row for row in refusals
                         if row["final_status"] == "answered"]
    refused_answerable = [row for row in answerable
                          if row["final_status"] == "refused"]
    refused_refusals = [row for row in refusals
                        if row["final_status"] == "refused"]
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
    failures = {
        row["qid"]: {
            "status": row["final_status"],
            "failure": row["failure"],
            "detail": row["failure_detail"],
        } for row in rows
    }
    return {
        "test_read": read_meta,
        "freeze_sha256": sha256_file(FREEZE),
        "runner_sha256": sha256_file(Path(__file__)),
        "post_run_files": {
            "server": stat_block(APP / "server.py"),
            "doc_index": stat_block(app_server.INDEX),
            "para_index": stat_block(app_server.PARA_DB),
            "test_file_post_read_stat_only": stat_block(TEST),
        },
        "denominators": {
            "test_answerable": len(answerable),
            "test_refusal": len(refusals),
            "answered": len(answered),
            "refused_total": sum(row["final_status"] == "refused" for row in rows),
            "refused_answerable": len(refused_answerable),
            "refused_refusal": len(refused_refusals),
            "degraded": len(degraded),
        },
        "end_to_end": {
            "answer_rate": proportion(len(answered), len(answerable)),
            "over_refusal": proportion(len(refused_answerable), len(answerable)),
            "refusal_accuracy": proportion(len(refused_refusals), len(refusals)),
            "under_refusal": proportion(len(answered_refusals), len(refusals)),
            "degraded": proportion(len(degraded), len(rows)),
            "degraded_initial": sum(row.get("degraded_initial") is not None
                                    for row in rows),
        },
        "citation": {
            "answered_answers": len(answered),
            "pair_count": sum(answer_pairs),
            "support_count": sum(support_pairs),
            "micro_support_rate": proportion(sum(support_pairs), sum(answer_pairs)),
            "macro_support_rate": {
                "rate": round(statistics.fmean(support_rates), 4)
                if support_rates else None,
                "bootstrap95": bootstrap_mean_ci(support_rates),
                "ci_note": "bootstrap mean CI; macro is not a binomial proportion",
            },
        },
        "answer_shape": {
            "claim_density": round(statistics.fmean(claim_counts), 3)
            if claim_counts else None,
            "claim_density_definition": "mean claims per answered answer",
            "claims_per_100_chars": round(
                100 * sum(claim_counts) / sum(answer_chars), 3)
            if sum(answer_chars) else None,
            "answer_chars": pct_stats(answer_chars),
        },
        "timings_ms": {
            "all": {
                "generation": pct_stats(
                    [(row.get("response") or {}).get("generation_ms")
                     for row in rows]),
                "judge": pct_stats(
                    [(row.get("response") or {}).get("judge_ms") for row in rows]),
                "total": pct_stats(
                    [(row.get("response") or {}).get("took_ms") for row in rows]),
            },
            "answered": {
                "generation": pct_stats(
                    [(row.get("response") or {}).get("generation_ms")
                     for row in answered]),
                "judge": pct_stats(
                    [(row.get("response") or {}).get("judge_ms")
                     for row in answered]),
                "total": pct_stats(
                    [(row.get("response") or {}).get("took_ms")
                     for row in answered]),
            },
        },
        "coverage": {
            "term": {"all18": term_all, "answered": term_answered},
            "judge": {"all18": judge_all, "answered": judge_answered},
            "external_knowledge": {
                "computed": False,
                "reason": "no test paragraph ceiling; no test paragraph run was performed",
            },
        },
        "judge_independence": {
            "model": app_server.LLM_JUDGE_MODEL or app_server.LLM_MODEL,
            "level": app_server.judge_independence_level(),
            "self_judge": app_server.LLM_JUDGE_MODEL == app_server.LLM_MODEL,
            "weighted": "same_provider metrics are reported with reduced weight",
        },
        "failures": failures,
        "failure_counts": {
            label: sum(1 for value in failures.values()
                       if value["failure"] == label)
            for label in ("degraded", "over_refusal", "under_refusal",
                          "retrieval_miss", "ranking", "chunk_boundary",
                          "generation_insufficient", "no_citation",
                          "invalid_citation", "unsupported_claim")
        },
        "diagnostics": {
            "gold_doc_miss_answered": [
                row["qid"] for row in answerable
                if row["final_status"] == "answered"
                and row.get("gold_doc_in_citations") is False
            ],
            "gold_doc_miss_refused": [
                row["qid"] for row in answerable
                if row["final_status"] == "refused"
                and row.get("gold_doc_in_citations") is False
            ],
            "answered_with_zero_term_coverage": [
                row["qid"] for row in answerable
                if row["final_status"] == "answered"
                and sum(point["covered"] for point in row["term_coverage"]) == 0
            ],
        },
        "dev_comparison": dev_comparison(),
        "all_responses_same_provider": all(
            (row.get("response") or {}).get("judge_independence") == "same_provider"
            for row in rows),
        "all_judge_models_match": all(
            (row.get("response") or {}).get("judge_model") ==
            (app_server.LLM_JUDGE_MODEL or app_server.LLM_MODEL)
            for row in rows),
        "command": (
            "set -a; . ~/.config/rag_llm.env; set +a; "
            "~/search3_venv/bin/python "
            f"{PROJECT}/rag/e2/e2a_run.py"),
    }


def load_partial(queries):
    if not PARTIAL_JSONL.exists():
        return []
    rows = [json.loads(line) for line in open(PARTIAL_JSONL, encoding="utf-8")]
    expected = [query["qid"] for query in queries[:len(rows)]]
    if [row["qid"] for row in rows] != expected:
        raise RuntimeError("partial E2a file is not a prefix of test order")
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-only", action="store_true")
    args = parser.parse_args()
    current = build_freeze()
    if args.freeze_only:
        if FREEZE.exists():
            raise SystemExit("e2a_freeze.json already exists; refusing to overwrite")
        write_json_atomic(FREEZE, current)
        print(json.dumps({
            "freeze": str(FREEZE),
            "server_sha256": current["server"]["sha256"],
            "server_version": current["server"]["version"],
            "judge": current["models"]["judge"],
            "judge_independence": current["models"]["judge_independence"],
            "test_stat": current["test_file_pre_read"],
            "historical_log_refs": current[
                "historical_log_references_to_queries_test"],
            "env_presence": current["environment_presence"],
        }, ensure_ascii=False))
        return
    if not FREEZE.exists():
        raise SystemExit("missing e2a_freeze.json; run --freeze-only first")
    expected = json.loads(FREEZE.read_text(encoding="utf-8"))
    diffs = compare_freeze(expected, current)
    if diffs:
        raise SystemExit("frozen config changed: " + json.dumps(
            diffs, ensure_ascii=False)[:1000])

    queries, read_meta = load_test_rows()
    candidates = load_candidates()
    completed = load_partial(queries)
    done_qids = {row["qid"] for row in completed}
    output_rows = list(completed)
    total = len(queries)
    for index, query in enumerate(queries, 1):
        if query["qid"] in done_qids:
            print(f"[{index}/{total}] {query['qid']} already complete; skip",
                  flush=True)
            continue
        attempts, degraded_initial = ask_with_retry(query["query"])
        final = attempts[-1]
        response = final.get("response") or {}
        final_status = response.get("status") or "degraded"
        key_points = query.get("key_points") or []
        term_points = B.term_coverage(response.get("answer"), key_points) \
            if final_status == "answered" else []
        judge = {
            "status": "not_answered",
            "model": app_server.LLM_JUDGE_MODEL or app_server.LLM_MODEL,
            "attempts": [],
            "points": [None] * len(key_points),
        }
        if final_status == "answered":
            judge = B.coverage_call(query["query"], response.get("answer"),
                                    key_points)
        elif final_status == "refused":
            judge["status"] = "no_answer"
        gold_sha1 = candidate_sha1(query, candidates)
        gold_inside = gold_in_citations(response, gold_sha1)
        row = {
            "qid": query["qid"],
            "query": query["query"],
            "category": query["category"],
            "answerable": bool(query["answerable"]),
            "should_refuse": bool(query.get("should_refuse")),
            "refusal_label": query.get("refusal_label"),
            "key_points": key_points,
            "source_candidate_id": query.get("source_candidate_id"),
            "gold_sha1": gold_sha1,
            "gold_doc_in_citations": gold_inside,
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
        row["failure"], row["failure_detail"] = classify_failure(row)
        output_rows.append(row)
        write_jsonl_atomic(PARTIAL_JSONL, output_rows)
        print(f"[{index}/{total}] {row['qid']} {final_status} "
              f"judge_coverage={judge['status']} "
              f"gold_in_citations={gold_inside} failure={row['failure']}",
              flush=True)
    if [row["qid"] for row in output_rows] != [q["qid"] for q in queries]:
        raise RuntimeError("incomplete or out-of-order E2a output")
    metrics = build_metrics(output_rows, read_meta)
    metrics["freeze_file"] = str(FREEZE)
    metrics["freeze_server_sha256"] = expected["server"]["sha256"]
    write_jsonl_atomic(OUT_JSONL, output_rows)
    write_json_atomic(OUT_METRICS, metrics)
    PARTIAL_JSONL.unlink()
    print(json.dumps({
        "end_to_end": metrics["end_to_end"],
        "citation": metrics["citation"],
        "coverage": metrics["coverage"],
        "failure_counts": metrics["failure_counts"],
        "diagnostics": metrics["diagnostics"],
        "test_read": metrics["test_read"],
        "all_responses_same_provider":
            metrics["all_responses_same_provider"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
