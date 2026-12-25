#!/usr/bin/env python3
"""Re-judge the frozen 300-item E2 blind set with deepseek-flash.

This script only evaluates an alternate judge model.  It does not modify the
production judge model, prompts, retrieval, indexes, or the frozen labels.
"""

import argparse
import importlib.util
import json
import math
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
ITEMS = PROJECT / "rag/e2/kappa_items.jsonl"
LABELS = PROJECT / "rag/e2/kappa_labels.json"
V4_RESULTS = PROJECT / "rag/e2/kappa_results.json"
KAPPA_EVAL = PROJECT / "rag/e2/kappa_eval.py"
OUT = PROJECT / "rag/h5i/h5i_judge_flash.json"
RUNTIME = PROJECT / "rag/h5i"
PARTIAL = RUNTIME / ".h5i_judge_flash.partial.json"
FLASH_MODEL = "deepseek-flash"
BATCH_SIZE = 5
C_BATCH_SIZE = 6
ALLOWED = {
    "A": {"support", "partial", "contradict", "unrelated"},
    "B": {"covered", "not_covered"},
    "C": {"should_answer", "should_refuse", "should_degrade"},
    "D": {"support", "partial", "contradict", "unrelated"},
}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def read_items():
    rows = []
    with open(ITEMS, encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if line.strip():
                row = json.loads(line)
                if row.get("task") not in ALLOWED:
                    raise ValueError(f"unknown task at line {line_no}")
                rows.append(row)
    if len(rows) != 300:
        raise ValueError(f"expected 300 frozen items, got {len(rows)}")
    return rows


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def strip_claim(server, text):
    return server.CITATION_RE.sub("", text or "").strip()


def parse_json_items(server, content, expected, allowed, boolean=False):
    clean = server.strip_code_fence((content or "").strip())
    try:
        obj = json.loads(clean)
    except Exception as exc:
        raise ValueError(f"json_error: {exc}") from exc
    items = obj.get("items") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        raise ValueError("items_not_list")
    parsed = {}
    for row in items:
        if not isinstance(row, dict):
            raise ValueError("item_not_object")
        item_id = str(row.get("id") or row.get("item_id") or
                      row.get("pair_id") or "").strip()
        if item_id not in expected:
            continue
        if boolean:
            value = row.get("covered")
            if isinstance(value, str):
                value = value.strip().lower()
                if value not in ("true", "false"):
                    raise ValueError("covered_not_boolean")
                value = value == "true"
            if not isinstance(value, bool):
                raise ValueError("covered_not_boolean")
            value = "covered" if value else "not_covered"
        else:
            value = str(row.get("label") or "").strip().lower()
        if value not in allowed:
            raise ValueError(f"invalid_label: {value}")
        if item_id in parsed:
            raise ValueError(f"duplicate_id: {item_id}")
        parsed[item_id] = value
    missing = set(expected) - set(parsed)
    if missing:
        raise ValueError(f"missing_ids: {sorted(missing)[:5]}")
    return parsed


def invoke(server, messages, expected, allowed, boolean, tag):
    last_error = None
    for attempt in (1, 2, 3):
        started = time.perf_counter()
        content, error = server.call_llm(
            messages, model=FLASH_MODEL,
            base_url=server.judge_request_base_url(),
            api_key=server.judge_request_api_key())
        elapsed = (time.perf_counter() - started) * 1000
        if error is None:
            try:
                parsed = parse_json_items(server, content, expected, allowed,
                                          boolean)
                return parsed, elapsed, None
            except ValueError as exc:
                last_error = str(exc)
        else:
            last_error = error
        if attempt < 3:
            time.sleep(1.5 * attempt)
    raise RuntimeError(f"{tag} failed: {last_error}")


def percentiles(values):
    values = sorted(float(value) for value in values)
    if not values:
        return {"n": 0, "mean_ms": None, "p50_ms": None, "p95_ms": None,
                "max_ms": None}
    def nearest(percent):
        index = max(0, min(len(values) - 1,
                           math.ceil(percent * len(values)) - 1))
        return values[index]
    return {
        "n": len(values),
        "mean_ms": round(statistics.mean(values), 3),
        "p50_ms": round(nearest(0.50), 3),
        "p95_ms": round(nearest(0.95), 3),
        "max_ms": round(values[-1], 3),
    }


def citation_messages(server, rows):
    pairs = []
    for item in rows:
        citation_n = item.get("cited_n") if item["task"] == "A" else item.get("mismatch_n")
        pairs.append({
            "pair_id": item["item_id"],
            "claim": strip_claim(server, item.get("claim_text")),
            "citation_n": citation_n,
            "evidence": "标题：" + (item.get("cited_title") or "") +
                        "\n内容：" + (item.get("cited_text") or ""),
        })
    return server.build_judge_messages(pairs), {item["item_id"] for item in rows}


def run_citation(server, task, rows, state):
    done = state["labels"].setdefault(task, {})
    pending = [item for item in rows if item["item_id"] not in done]
    for start in range(0, len(pending), BATCH_SIZE):
        batch = pending[start:start + BATCH_SIZE]
        messages, expected = citation_messages(server, batch)
        parsed, elapsed, _error = invoke(
            server, messages, expected, ALLOWED[task], False,
            f"{task} batch {start // BATCH_SIZE + 1}")
        done.update(parsed)
        state["latencies"].setdefault(task, []).append({
            "batch": start // BATCH_SIZE + 1,
            "items": len(batch),
            "elapsed_ms": round(elapsed, 3),
            "per_item_ms": round(elapsed / len(batch), 3),
        })
        atomic_json(PARTIAL, state)
        print(f"{task} batch {start // BATCH_SIZE + 1}: "
              f"{len(batch)} items, {elapsed:.0f} ms", flush=True)


def run_b(server, rows, state):
    done = state["labels"].setdefault("B", {})
    groups = {}
    for item in rows:
        if item["item_id"] in done:
            continue
        key = (item.get("qid"), item.get("query"), item.get("answer_text"))
        groups.setdefault(key, []).append(item)
    ordered = list(groups.values())
    for index, group in enumerate(ordered, 1):
        query = group[0].get("query") or ""
        answer = group[0].get("answer_text") or ""
        point_rows = [{"id": item["item_id"],
                       "point": item.get("key_point_text") or ""}
                      for item in group]
        system = (
            "你是严格的要点覆盖判定器。只依据给定答案判断每个要点是否被答案覆盖，"
            "不能使用外部知识。只输出 JSON："
            '{"items":[{"id":"p1","covered":true}]}。'
            "每个 id 必须出现，covered 只能是 true 或 false。"
        )
        user = json.dumps({"question": query, "answer": answer,
                           "key_points": point_rows}, ensure_ascii=False)
        parsed, elapsed, _error = invoke(
            server,
            [{"role": "system", "content": system},
             {"role": "user", "content": user}],
            {item["item_id"] for item in group}, ALLOWED["B"], True,
            f"B group {index}")
        done.update(parsed)
        state["latencies"].setdefault("B", []).append({
            "batch": index,
            "items": len(group),
            "elapsed_ms": round(elapsed, 3),
            "per_item_ms": round(elapsed / len(group), 3),
        })
        atomic_json(PARTIAL, state)
        print(f"B group {index}: {len(group)} items, {elapsed:.0f} ms",
              flush=True)


def run_c(server, rows, state):
    done = state["labels"].setdefault("C", {})
    pending = [item for item in rows if item["item_id"] not in done]
    system = (
        "你是严格的检索问答三态判定器。只依据输入中的 question、system_status、"
        "answer、evidence_summary 判断系统本次应处于哪种状态，不使用外部知识。"
        "标签定义：should_answer=证据足以回答且答案有证据支持；"
        "should_refuse=证据不足、问题不可回答或答案无依据，应拒答；"
        "should_degrade=生成或校验服务失败、超时、不可用，应降级。"
        "每个 item 必须且只能给一个 label。"
        '只输出 JSON 对象：{"items":[{"id":"C-0001","label":"should_answer"}]}。'
    )
    for start in range(0, len(pending), C_BATCH_SIZE):
        batch = pending[start:start + C_BATCH_SIZE]
        items = []
        for item in batch:
            items.append({
                "id": item["item_id"],
                "question": item.get("query") or "",
                "system_status": item.get("system_status") or "",
                "answer": item.get("answer") or "",
                "evidence_summary": item.get("evidence_summary") or [],
            })
        user = json.dumps({"items": items}, ensure_ascii=False)
        parsed, elapsed, _error = invoke(
            server,
            [{"role": "system", "content": system},
             {"role": "user", "content": user}],
            {item["item_id"] for item in batch}, ALLOWED["C"], False,
            f"C batch {start // C_BATCH_SIZE + 1}")
        done.update(parsed)
        state["latencies"].setdefault("C", []).append({
            "batch": start // C_BATCH_SIZE + 1,
            "items": len(batch),
            "elapsed_ms": round(elapsed, 3),
            "per_item_ms": round(elapsed / len(batch), 3),
        })
        atomic_json(PARTIAL, state)
        print(f"C batch {start // C_BATCH_SIZE + 1}: "
              f"{len(batch)} items, {elapsed:.0f} ms", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true",
                        help="ignore the runtime partial state")
    args = parser.parse_args()

    if not (os.environ.get("RAG_LLM_API_KEY") and
            os.environ.get("RAG_LLM_BASE_URL") and
            os.environ.get("RAG_LLM_MODEL")):
        raise SystemExit("missing RAG_LLM_API_KEY / BASE_URL / MODEL")

    server = load_module("rag_server_h5i_flash", PROJECT / "rag/current/server.py")
    if not server.judge_request_api_key() or not server.judge_request_base_url():
        raise SystemExit("missing flash endpoint credentials")
    rows = read_items()
    RUNTIME.mkdir(parents=True, exist_ok=True)
    state = {"model": FLASH_MODEL, "labels": {}, "latencies": {},
             "started_at_utc": datetime.now(timezone.utc).isoformat()}
    if PARTIAL.exists() and not args.fresh:
        old = json.loads(PARTIAL.read_text(encoding="utf-8"))
        if old.get("model") == FLASH_MODEL:
            state = old
    elif args.fresh and PARTIAL.exists():
        PARTIAL.unlink()

    by_task = {task: [item for item in rows if item["task"] == task]
               for task in ALLOWED}
    started = time.perf_counter()
    run_citation(server, "A", by_task["A"], state)
    run_b(server, by_task["B"], state)
    run_c(server, by_task["C"], state)
    run_citation(server, "D", by_task["D"], state)
    wall_ms = (time.perf_counter() - started) * 1000

    expected_ids = {item["item_id"] for item in rows}
    for task, task_rows in by_task.items():
        got = state["labels"].get(task, {})
        missing = [item["item_id"] for item in task_rows
                   if item["item_id"] not in got]
        if missing:
            raise RuntimeError(f"{task} missing {len(missing)} labels")
        for item_id in (item["item_id"] for item in task_rows):
            if got[item_id] not in ALLOWED[task]:
                raise RuntimeError(f"invalid label for {item_id}: {got[item_id]}")
    if set().union(*(set(state["labels"].get(task, {})) for task in ALLOWED)) != expected_ids:
        raise RuntimeError("label coverage does not match the 300 frozen items")

    ke = load_module("kappa_eval_for_h5i", KAPPA_EVAL)
    human = ke.load_labels(LABELS, expected_ids)
    task_results = {}
    for task, task_rows in by_task.items():
        judged_rows = [{"item_id": item["item_id"], "task": task,
                        "judge_label": state["labels"][task][item["item_id"]]}
                       for item in task_rows]
        task_results[task] = ke.summarize_group(judged_rows, human, task)

    v4 = json.loads(V4_RESULTS.read_text(encoding="utf-8"))["tasks"]
    comparison = {}
    for task in ("A", "B", "C", "D"):
        flash_kappa = task_results[task]["kappa"]
        v4_kappa = v4[task]["kappa"]
        delta = (None if flash_kappa is None or v4_kappa is None
                 else round(flash_kappa - v4_kappa, 6))
        comparison[task] = {
            "flash_kappa": flash_kappa,
            "v4_pro_kappa": v4_kappa,
            "delta_flash_minus_v4": delta,
            "flash_n": task_results[task]["n"],
            "flash_human_distribution": task_results[task]["human_distribution"],
            "flash_judge_distribution": task_results[task]["judge_distribution"],
        }

    latency = {}
    for task in ("A", "B", "C", "D"):
        calls = state["latencies"].get(task, [])
        latency[task] = {
            "calls": percentiles([row["elapsed_ms"] for row in calls]),
            "per_item_equivalent": percentiles(
                [row["per_item_ms"] for row in calls]),
        }
    all_calls = [row for task in ALLOWED for row in state["latencies"].get(task, [])]
    latency["overall"] = {
        "calls": percentiles([row["elapsed_ms"] for row in all_calls]),
        "per_item_equivalent": percentiles(
            [row["per_item_ms"] for row in all_calls]),
        "items": sum(row["items"] for row in all_calls),
        "wall_ms": round(wall_ms, 3),
    }

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "flash_model": FLASH_MODEL,
        "default_judge_model": os.environ.get("RAG_LLM_JUDGE_MODEL", ""),
        "default_judge_model_unchanged": True,
        "items": len(rows),
        "task_distribution": {task: len(by_task[task]) for task in ALLOWED},
        "tasks": task_results,
        "comparison_to_v4_pro": comparison,
        "latency": latency,
        "notes": {
            "A_definition": "v4-pro had expected agreement 1.0; flash may or may not be undefined",
            "C_definition": "flash three-state judgment was newly generated from the same visible fields as the blind label tool; original C judge_label was final_status mapping",
            "labels_unchanged": "rag/e2/kappa_items.jsonl and kappa_labels.json were read only",
        },
        "strict_checks": {
            "labels_complete": True,
            "labels_unique": True,
            "same_300_items": True,
            "default_model_unchanged": True,
        },
    }
    atomic_json(OUT, payload)
    if PARTIAL.exists():
        PARTIAL.unlink()
    print(json.dumps({
        "out": str(OUT),
        "kappa": {task: comparison[task]["flash_kappa"]
                  for task in ("A", "B", "C", "D")},
        "latency_p95": latency["overall"]["calls"]["p95_ms"],
        "items": len(rows),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
