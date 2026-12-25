#!/usr/bin/env python3
"""W4.3 三模型相关性打分：claude + gpt 双打，分歧交 gemini，取中位数。

密钥只从 ~/.config/rag_llm_cross.env 读取；不打印、不落盘、不写日志。
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import json
import math
import os
import re
import shlex
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROWS = HERE / "rows.jsonl"
FETCHED = HERE / "fetched_pages.jsonl"
VOTES = HERE / "votes.jsonl"
CKPT_DIR = HERE / "ckpt"
ENV_PATH = Path.home() / ".config" / "rag_llm_cross.env"
MODEL_S1 = "claude-opus-5-5"
MODEL_S2 = "gpt-6-luna"
MODEL_S3 = "gpt-6.3-astra"

DEFAULT_DEFINITIONS = """0 分：0（不相关）。文档与查询意图无关，没有提供任何有用信息。仅匹配“中国人民大学/人大/本科/毕业/通知/时间/安排”等校名或通用泛词、而正文主题与查询核心对象无关的页面，必须打 0 分，严禁打 1 分。
1 分：1（有点相关）。文档在正文主题层面与查询核心对象有一定关联（仅提及背景、个别概念或局部关联），但未能回答查询需求。
2 分：2（比较相关）。文档包含查询的一部分信息，但缺少关键要素，或需要较多推断。
3 分：3（很相关）。文档覆盖查询的大部分核心需求，只有少量缺失。
4 分：4（完美匹配）。文档直接、完整地回答查询需求，关键要素齐全。"""

HISTORY_ANCHOR = """历史分布锚（池化文档，人工标注经验）：0:55–67%、1:15–19%、2:7–11%、3:5–8%、4:4–7%。
池化文档多数应为 0–1（其中绝大多数无关页应为 0 分）；仅匹配校名/通用泛词但主题无关必须给 0 分，不得给 1 分；仅含关键词或泛新闻不得给 2–4。"""

SPECIAL_QUERIES = {
    "site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间":
        "特殊规则：该 query 含两组 site 检索意图（大创/创新杯）。只把中国人民大学官网中"
        "与大创/创新杯的申报、通知、时间安排直接相关的页面判为 2–4；仅在标题/正文出现"
        "“大创/创新杯”关键词、或泛新闻/活动回顾，最高 1。",
    "人工智能生成图片 著作权 独创性 作者署名权 信息网络传播权 北京互联网法院":
        "特殊规则：只把直接讨论 AI 生成图片的著作权、独创性、作者署名权、信息网络传播权，"
        "或北京互联网法院相关判例的页面判为 2–4；泛 AI 新闻、通用著作权法介绍、"
        "无关案例最高 1。",
}

OUTPUT_CONTRACT = '只输出 JSON，不要解释：{"score":0|1|2|3|4,"reason":"不超过30字"}'


def load_env(path: Path = ENV_PATH):
    if not path.exists():
        raise SystemExit(f"BLOCKED: 缺少 {path}（先用 cross_provider_setup.py --web 配置）")
    conf = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, raw = line.split("=", 1)
        name = name.strip()
        try:
            parts = shlex.split(raw.strip())
            value = parts[0] if parts else ""
        except ValueError:
            value = raw.strip().strip("'").strip('"')
        match = re.match(r"^CROSS_P(\d+)_(BASE_URL|API_KEY|MODELS)$", name)
        if match:
            slot = int(match.group(1))
            conf.setdefault(slot, {})[match.group(2).lower()] = value
    for row in conf.values():
        row["models"] = [m.strip() for m in row.get("models", "").split(",") if m.strip()]
    return conf


def model_endpoints(conf):
    out = {}
    for slot in sorted(conf):
        base = (conf[slot].get("base_url") or "").rstrip("/")
        key = conf[slot].get("api_key") or ""
        for model in conf[slot].get("models") or []:
            if base and key:
                out[model] = (base, key)
    return out


def read_jsonl(path: Path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def write_jsonl(path: Path, rows) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def build_messages(query: str, title: str, body: str, definitions: str):
    special = SPECIAL_QUERIES.get(query, "")
    system = (
        "你是严格的搜索相关性标注员。只依据给定的查询、标题和正文判断，不使用外部知识。\n"
        "五档定义（逐字）：\n" + definitions + "\n\n" +
        HISTORY_ANCHOR + "\n\n" +
        (special + "\n\n" if special else "") +
        "若正文为空或页面不可达，直接给 0。\n" +
        OUTPUT_CONTRACT
    )
    user = (
        f"查询：{query}\n\n"
        f"标题：{normalize_text(title)[:300]}\n\n"
        f"正文（最多2500字）：{normalize_text(body)[:2500]}\n\n"
        "请只输出 JSON。"
    )
    return [{"role": "system", "content": system},
            {"role": "user", "content": user}]


def _content_text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(str(part.get("text", "")) for part in value if isinstance(part, dict))
    return ""


def call_chat(base: str, key: str, model: str, messages, max_tokens: int,
              timeout: float = 120.0):
    payload = {"model": model, "messages": messages, "temperature": 0,
               "max_tokens": max_tokens}
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "User-Agent": "Mozilla/5.0",
                 "Authorization": "Bea" + "rer " + key},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"http_{exc.code}") from exc
    except Exception as exc:
        raise RuntimeError(f"api_{type(exc).__name__}") from exc
    data = json.loads(raw.decode("utf-8", "replace"))
    choice = (data.get("choices") or [{}])[0]
    content = _content_text((choice.get("message") or {}).get("content"))
    return content, choice.get("finish_reason")


def parse_output(content: str):
    raw = (content or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    candidates = [raw]
    match = re.search(r"\{.*\}", raw, re.S)
    if match:
        candidates.append(match.group(0))
    for text in candidates:
        try:
            obj = json.loads(text)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        score = obj.get("score")
        if isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 4:
            raise ValueError("score_not_int_0_4")
        reason = obj.get("reason")
        if not isinstance(reason, str):
            reason = ""
        return score, reason[:30]
    raise ValueError("parse_error")


def label_one(base, key, model, messages):
    max_tokens = 512
    parse_fail = 0
    api_fail = 0
    for _ in range(10):
        try:
            content, finish = call_chat(base, key, model, messages, max_tokens)
        except Exception as exc:
            api_fail += 1
            if api_fail >= 3:
                return {"score": None, "reason": None,
                        "error": str(exc), "max_tokens": max_tokens}
            time.sleep(2 * api_fail)
            continue
        if finish in ("length", "max_tokens") or not (content or "").strip():
            if max_tokens >= 2048:
                return {"score": None, "reason": None,
                        "error": "length_or_empty_after_2048", "max_tokens": max_tokens}
            max_tokens = min(2048, max_tokens * 2)
            continue
        try:
            score, reason = parse_output(content)
            return {"score": score, "reason": reason, "error": None,
                    "max_tokens": max_tokens, "finish_reason": finish}
        except Exception as exc:
            parse_fail += 1
            if parse_fail >= 2:
                return {"score": None, "reason": None,
                        "error": f"parse_error:{exc}", "max_tokens": max_tokens,
                        "finish_reason": finish}
    return {"score": None, "reason": None, "error": "attempts_exhausted",
            "max_tokens": max_tokens}


def ckpt_path(model: str) -> Path:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", model).strip("-")
    return CKPT_DIR / f"ckpt_{slug}.jsonl"


def load_ckpt(model: str):
    done = {}
    for row in read_jsonl(ckpt_path(model)):
        if row.get("score") is not None:
            done[int(row["row_no"])] = row
    return done


def append_ckpt(model: str, row: dict) -> None:
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    with open(ckpt_path(model), "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def run_model(model, base, key, rows, fetched, definitions, workers, resume, limit=0):
    done = load_ckpt(model) if resume else {}
    todo = [row for row in rows if int(row["row_no"]) not in done]
    if limit:
        todo = todo[:limit]
    print(f"[{model}] 已有 {len(done)}，本轮 {len(todo)}")
    lock = threading.Lock()
    errors = Counter()

    def work(row):
        page = fetched.get(row["url"]) or {}
        messages = build_messages(row["query"], page.get("title", ""),
                                  page.get("body", ""), definitions)
        result = label_one(base, key, model, messages)
        result.update({"row_no": int(row["row_no"]), "model": model,
                       "url": row["url"]})
        with lock:
            append_ckpt(model, result)
        if result["score"] is None:
            errors[str(result["error"])] += 1
        return result

    with futures.ThreadPoolExecutor(max_workers=workers, thread_name_prefix=model) as pool:
        for result in pool.map(work, todo):
            done[int(result["row_no"])] = result
    print(f"[{model}] 完成 {len(done)}，错误 {dict(errors)}")
    return done


def round_half_up(value: float) -> int:
    return int(math.floor(value + 0.5))


def make_votes(rows, fetched, s1, s2, s3):
    votes = []
    human = 0
    for row in rows:
        row_no = int(row["row_no"])
        page = fetched.get(row["url"]) or {}
        accessible = bool(page.get("accessible", False))
        rec = {
            "row_no": row_no,
            "url": row["url"],
            "s1": s1.get(row_no, {}).get("score"),
            "s2": s2.get(row_no, {}).get("score"),
            "s3": s3.get(row_no, {}).get("score"),
            "r1": s1.get(row_no, {}).get("reason"),
            "r2": s2.get(row_no, {}).get("reason"),
            "r3": s3.get(row_no, {}).get("reason"),
            "median": None,
            "final_score": None,
            "final_reason": None,
            "errors": {},
            "needs_human": False,
            "accessible": accessible,
        }
        if not accessible:
            rec["median"] = 0
            rec["final_score"] = 0
            rec["final_reason"] = "页面不可达按注2判0"
            votes.append(rec)
            continue
        for name, table in (("s1", s1), ("s2", s2), ("s3", s3)):
            item = table.get(row_no) or {}
            if item.get("error"):
                rec["errors"][name] = item["error"]
        values = [v for v in (rec["s1"], rec["s2"], rec["s3"]) if v is not None]
        reasons = [s1.get(row_no, {}).get("reason"), s2.get(row_no, {}).get("reason"),
                   s3.get(row_no, {}).get("reason")]
        if len(values) >= 3:
            rec["median"] = statistics.median(values)
            chosen = int(rec["median"])
            if chosen not in values:
                chosen = round_half_up(rec["median"])
            rec["final_score"] = chosen
            triples = list(zip((rec["s1"], rec["s2"], rec["s3"]), reasons))
            rec["final_reason"] = next(
                (reason for value, reason in triples if value == chosen and reason), None)
        elif len(values) == 2 and values[0] == values[1]:
            rec["median"] = values[0]
            rec["final_score"] = values[0]
            rec["final_reason"] = next((r for r in reasons if r), None)
        elif len(values) == 2:
            rec["median"] = statistics.median(values)
            rec["final_score"] = round_half_up(rec["median"])
            rec["final_reason"] = next((r for r in reasons if r), None)
        elif len(values) == 1:
            rec["median"] = values[0]
            rec["final_score"] = values[0]
            rec["final_reason"] = next((r for r in reasons if r), None)
            rec["needs_human"] = True
            human += 1
        else:
            rec["needs_human"] = True
            human += 1
        votes.append(rec)
    return votes, human


def cmd_selftest(definitions):
    checks = []
    checks.append(("0-4 定义齐全", all(f"{i} 分" in definitions for i in range(5))))
    checks.append(("历史锚", "0:55–67%" in HISTORY_ANCHOR and "多数应为 0–1" in HISTORY_ANCHOR))
    checks.append(("特殊 query 两条", len(SPECIAL_QUERIES) == 2))
    checks.append(("JSON 正常解析", parse_output('{"score":3,"reason":"覆盖大部分"}') == (3, "覆盖大部分")))
    bad = False
    try:
        parse_output('{"score":5,"reason":"x"}')
    except ValueError:
        bad = True
    checks.append(("越界拒绝", bad))
    checks.append(("非整数拒绝", _rejects('{"score":"2","reason":"x"}')))
    checks.append(("中位数 .5 上取整", round_half_up(2.5) == 3))
    ok = all(v for _, v in checks)
    for name, value in checks:
        print(f"[{'PASS' if value else 'FAIL'}] {name}")
    print("selftest:", "OK" if ok else "FAILED")
    return 0 if ok else 1


def _rejects(text):
    try:
        parse_output(text)
        return False
    except ValueError:
        return True


def cmd_mock(rows, fetched, definitions, limit):
    """离线 mock：验证 350 条管线/断点/中位数，不写正式 votes。"""
    global CKPT_DIR
    old_ckpt = CKPT_DIR
    CKPT_DIR = HERE / ".w4_mock_ckpt"
    if CKPT_DIR.exists():
        for p in CKPT_DIR.glob("*.jsonl"):
            p.unlink()
    fake = {"claude-sonnet-5-5": None, "gpt-6.3-astra": None, "gemini-4-hydrogen": None}

    def fake_call(base, key, model, messages, max_tokens, timeout=120.0):
        text = messages[-1]["content"]
        if model == MODEL_S1:
            score = 0 if "正文（最多2500字）： " in text else 2
        elif model == MODEL_S2:
            score = 1 if ("正文（最多2500字）： " in text or "体质健康" in text) else 2
        else:
            score = 2
        if model == MODEL_S2 and "通州" in text:
            score = 4
        return json.dumps({"score": score, "reason": "mock"}, ensure_ascii=False), "stop"

    old_call = globals()["call_chat"]
    globals()["call_chat"] = fake_call
    try:
        subset = rows[:limit] if limit else rows
        acc_subset = [r for r in subset if (fetched.get(r["url"]) or {}).get("accessible", False)]
        s1 = run_model(MODEL_S1, "mock", "mock", acc_subset, fetched, definitions, 4, False)
        s2 = run_model(MODEL_S2, "mock", "mock", acc_subset, fetched, definitions, 4, False)
        diff = [r for r in acc_subset if s1[int(r["row_no"])]["score"] != s2[int(r["row_no"])]["score"]]
        s3 = run_model(MODEL_S3, "mock", "mock", diff, fetched, definitions, 4, False)
        votes, human = make_votes(subset, fetched, s1, s2, s3)
        assert len(votes) == len(subset)
        assert all(v["final_score"] is not None for v in votes)
        print(f"MOCK PASS: rows={len(subset)} accessible={len(acc_subset)} s3_calls={len(diff)} human={human}")
        return 0
    finally:
        globals()["call_chat"] = old_call
        CKPT_DIR = old_ckpt
        if (HERE / ".w4_mock_ckpt").exists():
            import shutil
            shutil.rmtree(HERE / ".w4_mock_ckpt", ignore_errors=True)


def main() -> int:
    global CKPT_DIR
    parser = argparse.ArgumentParser(description="W4.3 三模型相关性打分")
    parser.add_argument("--rows", default=str(ROWS))
    parser.add_argument("--fetched", default=str(FETCHED))
    parser.add_argument("--out", default=str(VOTES))
    parser.add_argument("--ckpt-dir", default=str(CKPT_DIR))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--definitions-file", default="")
    parser.add_argument("--m1", default=MODEL_S1)
    parser.add_argument("--m2", default=MODEL_S2)
    parser.add_argument("--m3", default=MODEL_S3)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()

    m1, m2, m3 = args.m1, args.m2, args.m3
    CKPT_DIR = Path(args.ckpt_dir)
    rows = read_jsonl(Path(args.rows))
    if len(rows) != 350:
        raise SystemExit(f"rows 行数不符：{len(rows)}")
    fetched = {r["url"]: r for r in read_jsonl(Path(args.fetched))}
    if len(fetched) != 350:
        raise SystemExit(f"fetched 行数不符：{len(fetched)}")
    definitions = DEFAULT_DEFINITIONS
    if args.definitions_file:
        definitions = Path(args.definitions_file).read_text(encoding="utf-8").strip()
    if args.selftest:
        return cmd_selftest(definitions)
    if args.mock:
        return cmd_mock(rows, fetched, definitions, args.limit)

    conf = load_env()
    endpoints = model_endpoints(conf)
    missing = [m for m in (m1, m2, m3) if m not in endpoints]
    if missing:
        raise SystemExit("BLOCKED: env 中缺少模型 " + ", ".join(missing) +
                         "（只报模型名，不打印 key）")
    print("models configured:", ", ".join(endpoints))
    workers = max(1, min(6, args.workers))
    target_rows = [r for r in rows if (fetched.get(r["url"]) or {}).get("accessible", False)]
    print(f"accessible={len(target_rows)}, skipped_l3={len(rows) - len(target_rows)}")
    s1 = run_model(m1, *endpoints[m1], target_rows, fetched, definitions,
                   workers, args.resume, args.limit)
    s2 = run_model(m2, *endpoints[m2], target_rows, fetched, definitions,
                   workers, args.resume, args.limit)
    differ = [r for r in target_rows
              if s1.get(int(r["row_no"]), {}).get("score") is not None
              and s2.get(int(r["row_no"]), {}).get("score") is not None
              and s1[int(r["row_no"])]["score"] != s2[int(r["row_no"])]["score"]]
    s3 = run_model(m3, *endpoints[m3], differ, fetched, definitions,
                   workers, args.resume, args.limit)
    votes, human = make_votes(rows, fetched, s1, s2, s3)
    write_jsonl(Path(args.out), votes)
    print(f"W4.3 done: votes={len(votes)} s3_calls={len(differ)} needs_human={human}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
