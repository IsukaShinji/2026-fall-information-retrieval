#!/usr/bin/env python3
"""跨厂商多模型裁判 κ 复验。

只读 rag/e2/kappa_items.jsonl 与 kappa_labels.json，复用 rag/e2/kappa_eval.py
的κ算法与 rag/current/server.py 的 JUDGE_SYSTEM_PROMPT 口径；密钥只从
~/.config/rag_llm_cross.env 读取，不打印、不落盘、不写进产物。

用法：
  python kappa_cross_models.py --probe
  python kappa_cross_models.py --run --models gemini-3-pro,claude-sonnet-4 --workers 4
  python kappa_cross_models.py --run --resume
  python kappa_cross_models.py --selftest
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures as futures
import hashlib
import json
import os
import re
import shlex
import shutil
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
ANSWER = ROOT / "rag" / "answer"
ITEMS = ROOT / "rag" / "e2" / "kappa_items.jsonl"
LABELS = ROOT / "rag" / "e2" / "kappa_labels.json"
KAPPA_EVAL = ROOT / "rag" / "e2" / "kappa_eval.py"
SERVER_PY = ROOT / "rag" / "current" / "server.py"
ENV_PATH = Path.home() / ".config" / "rag_llm_cross.env"
CKPT_DIR = Path.home() / "search3_work" / "rag" / "cross_judge_ckpt"
OUT_JSON = ANSWER / "kappa_cross_models.json"
OUT_MD = ANSWER / "kappa_cross_models_report.md"

TASKS = ("A", "B", "C", "D")
EXPECTED_TASKS = {"A": 100, "B": 102, "C": 48, "D": 50}
DEEPSEEK_BASELINE = {"A": None, "B": 0.634202, "C": 0.641791, "D": 0.516908,
                     "A_plus_D": 0.953808, "D_false_positive": 9}
VENDOR_PATTERNS = (
    ("gemini", r"gemini"),
    ("claude", r"claude|anthropic"),
    ("qwen", r"qwen|tongyi|dashscope"),
    ("hunyuan", r"hunyuan|混元"),
    ("glm", r"glm|chatglm|zhipu"),
    ("kimi", r"kimi|moonshot"),
    ("doubao", r"doubao|seed-|volc"),
    ("openai", r"gpt|o[34]-|openai"),
    ("deepseek", r"deepseek"),
)

TASK_SYSTEM = {
    "A": "citation_support",
    "B": "key_point_coverage",
    "C": "three_state",
    "D": "mismatch_citation",
}


# ---------------------------------------------------------------- 基础
def load_module(name: str, path: Path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def vendor_of(model: str) -> str:
    low = (model or "").lower()
    for name, pattern in VENDOR_PATTERNS:
        if re.search(pattern, low):
            return name
    return "unknown"


def slugify(model: str) -> str:
    slug = re.sub(r"[^a-z0-9._-]+", "-", (model or "").lower()).strip("-")
    return slug or "model"


def load_env(path: Path = ENV_PATH) -> dict:
    """只解析 CROSS_Pn_*；键值以单引号包裹。"""
    if not path.exists():
        raise SystemExit(f"缺少配置文件：{path}（先运行 cross_provider_setup.py）")
    conf: dict[str, dict] = {}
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
        if not match:
            continue
        slot = int(match.group(1))
        conf.setdefault(slot, {})[match.group(2).lower()] = value
    for slot, row in list(conf.items()):
        row["models"] = [m.strip() for m in row.get("models", "").split(",")
                         if m.strip()]
    return conf


def judge_prompt() -> str:
    """从冻结 server.py 里取 JUDGE_SYSTEM_PROMPT，避免复制漂移。"""
    try:
        tree = ast.parse(SERVER_PY.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                    getattr(t, "id", None) == "JUDGE_SYSTEM_PROMPT"
                    for t in node.targets):
                return ast.literal_eval(node.value)
    except Exception:
        pass
    return ("你是严格的引用支持判定器。只依据给定 evidence 判断 claim，不使用外部知识。"
            "标签定义：support=证据直接支持 claim 的核心事实；partial=证据只支持 claim 的一部分；"
            "contradict=证据与 claim 矛盾；unrelated=证据没有回答该 claim 或不足以判断。"
            "每个 item 必须且只能给一个 label。")


def build_messages(item: dict, base_prompt: str) -> tuple[str, str]:
    task = item["task"]
    if task in ("A", "D"):
        # 与 server.build_judge_messages 同口径：单条也走 {"items":[...]} 信封，
        # 因为 JUDGE_SYSTEM_PROMPT 明确要求该输出结构。
        system = base_prompt
        payload = {"items": [{
            "id": item["item_id"],
            "claim": item.get("claim_text", ""),
            "citation": str(item.get("cited_n") or item.get("mismatch_n") or ""),
            "evidence": (item.get("cited_text") or "")[:1500],
        }]}
        user = ("逐条判断下列 claim 是否由对应 evidence 支持；不要使用外部知识。\n"
                "待判定：\n" + json.dumps(payload, ensure_ascii=False))
    elif task == "B":
        system = ("你是要点覆盖判定器。只依据给定答案判断该要点是否被覆盖，不使用外部知识。"
                  "covered=答案包含该要点或等价表述；not_covered=未包含或只包含无关内容。"
                  '只输出 JSON：{"items":[{"id":"...","label":"covered|not_covered"}]}')
        user = (
            f"id：{item['item_id']}\n\n"
            f"问题：{item.get('query','')}\n\n"
            f"要点：{item.get('key_point_text','')}\n\n"
            f"答案：{(item.get('answer_text') or '')[:1500]}\n\n"
            '只输出 JSON：{"items":[{"id":"' + item['item_id'] + '","label":"covered|not_covered"}]}'
        )
    else:
        # C 只给 query + 证据，不喂 system_status / should_refuse，避免把人工三态
        # 标签通过系统状态泄漏给裁判。三态定义与 e2b1_build 的映射一致。
        system = ("你是三态判定器。只依据问题与所给证据，判断系统本应处于哪种状态，"
                  "不使用外部知识。should_answer=证据足以回答；"
                  "should_refuse=证据不足或问题超出语料，本应拒答；"
                  "should_degrade=生成或校验失败，本应降级到检索结果。"
                  '只输出 JSON：{"label":"should_answer|should_refuse|should_degrade"}')
        user = (
            f"id：{item['item_id']}\n\n"
            f"问题：{item.get('query','')}\n\n"
            f"证据摘要：{(item.get('evidence_summary') or '')[:1200]}\n\n"
            '只输出 JSON：{"label":"should_answer|should_refuse|should_degrade"}'
        )
    return system, user


def extract_json(text: str):
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        match = re.search(r"\{.*\}", raw, re.S)
        if match:
            return json.loads(match.group(0))
        raise ValueError("no json")


def parse_label(raw: str, item_id: str) -> str:
    """兼容两种输出：{"items":[{"id","label"}]} 与 {"label":...}。"""
    obj = extract_json(raw)
    if isinstance(obj, dict) and isinstance(obj.get("items"), list):
        rows = [r for r in obj["items"] if isinstance(r, dict)]
        for row in rows:
            if str(row.get("id")) == str(item_id) and row.get("label"):
                return row["label"]
        raise ValueError("items 中没有匹配 id 的 label")
    if isinstance(obj, dict) and obj.get("label"):
        return obj["label"]
    raise ValueError("no label")


def chat(base: str, key: str, model: str, system: str, user: str,
         timeout: float = 30.0) -> str:
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 1024,  # 256 仍可能被推理型模型用尽在思考上，造成非随机截断
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
    }
    req = Request(
        f"{base.rstrip('/')}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"},
        method="POST")
    with urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", "replace")
    data = json.loads(body)
    return (data["choices"][0]["message"].get("content") or "")


# ---------------------------------------------------------------- 探活
def probe_model(base: str, key: str, model: str) -> dict:
    started = time.time()
    out = {"model": model, "vendor": vendor_of(model), "ok": False,
           "json_ok": False, "ms": None, "error": None}
    try:
        content = chat(base, key, model,
                       "只输出 JSON，不要解释。",
                       '只输出 {"ok":true}', timeout=4.5)
        out["ms"] = int((time.time() - started) * 1000)
        parsed = extract_json(content)
        out["json_ok"] = isinstance(parsed, dict)
        out["ok"] = out["json_ok"]
        if not out["ok"]:
            out["error"] = "非 JSON 对象"
        elif parsed.get("ok") is not True:
            out["error"] = "JSON 可解析但 ok!=true"
    except HTTPError as exc:
        out["ms"] = int((time.time() - started) * 1000)
        out["error"] = f"HTTP {exc.code}"
    except Exception as exc:
        out["ms"] = int((time.time() - started) * 1000)
        out["error"] = type(exc).__name__
    return out


def cmd_probe(conf: dict, only: list[str] | None) -> int:
    rows = []
    for slot in sorted(conf):
        base, key = conf[slot].get("base_url"), conf[slot].get("api_key")
        models = conf[slot].get("models") or []
        if only:
            models = [m for m in models if m in only]
        for model in models:
            row = probe_model(base, key, model)
            row["slot"] = slot
            rows.append(row)
            print(f"P{slot} {model:<42} {row['vendor']:<9} "
                  f"{'OK' if row['ok'] else 'FAIL':<4} {row['ms']} ms "
                  f"{row['error'] or ''}")
    usable = [r for r in rows if r["ok"] and r["vendor"] != "deepseek"]
    print(f"\n可用非 DeepSeek 模型：{len(usable)} / {len(rows)}")
    if not usable:
        return 2
    print("建议 --models：" + ",".join(r["model"] for r in usable[:3]))
    return 0


# ---------------------------------------------------------------- 批量
def ckpt_path(model: str) -> Path:
    return CKPT_DIR / f"{slugify(model)}.jsonl"


def load_ckpt(model: str) -> dict:
    path = ckpt_path(model)
    done = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            if row.get("label"):
                done[row["item_id"]] = row
    return done


def append_ckpt(model: str, row: dict) -> None:
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    with open(ckpt_path(model), "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def judge_items(items, labels, base, key, model, workers, resume, allowed, limit=None):
    done = load_ckpt(model) if resume else {}
    todo = [it for it in items if it["item_id"] not in done]
    if limit:
        todo = todo[:limit]
    print(f"[{model}] 已完成 {len(done)}，本轮 {len(todo)}")
    base_prompt = judge_prompt()

    def work(item):
        system, user = build_messages(item, base_prompt)
        last = None
        kind = None
        for _attempt in (1, 2):
            started = time.perf_counter()
            try:
                raw = chat(base, key, model, system, user)
            except Exception as exc:
                last = f"chat:{type(exc).__name__}: {exc}"
                kind = "error"
                continue
            try:
                label = parse_label(raw, item["item_id"])
                if label not in allowed[item["task"]]:
                    raise ValueError(f"非法标签 {label!r}")
                return {"item_id": item["item_id"], "task": item["task"],
                        "label": label, "ms": int((time.perf_counter() - started) * 1000),
                        "error": None, "error_kind": None}
            except Exception as exc:
                last = f"parse:{type(exc).__name__}: {exc}"
                kind = "parse_error"
        return {"item_id": item["item_id"], "task": item["task"],
                "label": None, "ms": None, "error": last, "error_kind": kind}

    run_counts = Counter()
    with futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(work, todo):
            append_ckpt(model, row)
            done[row["item_id"]] = row
            if row["label"] is None:
                run_counts[row["error_kind"] or "error"] += 1
    counts = {
        "n": len(done),
        "labeled": sum(1 for row in done.values() if row.get("label")),
        "parse_error": run_counts.get("parse_error", 0),
        "error": run_counts.get("error", 0),
    }
    print(f"[{model}] 完成 {len(done)}/{len(items)}，"
          f"本轮 parse_error={counts['parse_error']} error={counts['error']}")
    return done, counts


# ---------------------------------------------------------------- 统计
def _rate_block(count: int, total: int) -> dict:
    return {
        "count": count,
        "n": total,
        "rate": round(count / total, 6) if total else None,
    }


def stat_block(rows, labels, ke):
    out = {"tasks": {}, "balanced": None,
           "d_false_positive": None, "d_false_positive_detail": None}
    for task in TASKS:
        subset = [r for r in rows if r["task"] == task]
        if subset:
            out["tasks"][task] = ke.summarize_group(subset, labels, task)
    out["balanced"] = ke.balanced_citation(rows, labels)
    d_rows = [r for r in rows if r["task"] == "D"]
    fp = sum(1 for r in d_rows if r["judge_label"] in ("support", "partial"))
    out["d_false_positive"] = _rate_block(fp, len(d_rows))
    neg_rows = [r for r in d_rows
                if labels[r["item_id"]]["label"] in ("unrelated", "contradict")]
    neg_fp = sum(1 for r in neg_rows if r["judge_label"] in ("support", "partial"))
    unrel_rows = [r for r in d_rows
                  if labels[r["item_id"]]["label"] == "unrelated"]
    unrel_fp = sum(1 for r in unrel_rows
                   if r["judge_label"] in ("support", "partial"))
    nonsup_rows = [r for r in d_rows
                   if labels[r["item_id"]]["label"] != "support"]
    sup_fp = sum(1 for r in nonsup_rows if r["judge_label"] == "support")
    out["d_false_positive_detail"] = {
        "raw_sp": _rate_block(fp, len(d_rows)),
        "true_fp_human_neg": _rate_block(neg_fp, len(neg_rows)),
        "true_fp_human_unrelated": _rate_block(unrel_fp, len(unrel_rows)),
        "online_release_support_only": _rate_block(sup_fp, len(nonsup_rows)),
    }
    return out


def with_labels(items, label_map):
    rows = []
    for item in items:
        row = dict(item)
        row["judge_label"] = label_map.get(item["item_id"])
        rows.append(row)
    return [r for r in rows if r["judge_label"]]


def majority_map(per_model: dict[str, dict], items) -> tuple[dict, list[str]]:
    out, ties = {}, []
    for item in items:
        votes = [m[item["item_id"]] for m in per_model.values()
                 if item["item_id"] in m]
        if not votes:
            continue
        counter = Counter(votes)
        top = counter.most_common()
        if len(top) > 1 and top[0][1] == top[1][1]:
            ties.append(item["item_id"])
            continue
        out[item["item_id"]] = top[0][0]
    return out, ties


def inter_model(per_model: dict[str, dict], items: list[dict], ke) -> dict:
    """按同构任务空间分算模型间 κ，避免跨任务 9×9 混算人为压低 pe。"""
    names = list(per_model)
    matrix = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            pair_block = {"tasks": {}}
            for task in TASKS:
                ids = [it["item_id"] for it in items
                       if it["task"] == task
                       and it["item_id"] in per_model[a]
                       and it["item_id"] in per_model[b]]
                if ids:
                    res = ke.cohen_kappa([per_model[a][k] for k in ids],
                                         [per_model[b][k] for k in ids])
                    pair_block["tasks"][task] = {"n": len(ids), **res}
            ad_ids = [it["item_id"] for it in items
                      if it["task"] in ("A", "D")
                      and it["item_id"] in per_model[a]
                      and it["item_id"] in per_model[b]]
            if ad_ids:
                res_ad = ke.cohen_kappa([per_model[a][k] for k in ad_ids],
                                        [per_model[b][k] for k in ad_ids])
                pair_block["A_plus_D_4class"] = {"n": len(ad_ids), **res_ad}
                res_bin = ke.cohen_kappa(
                    [ke.binary_support(per_model[a][k]) for k in ad_ids],
                    [ke.binary_support(per_model[b][k]) for k in ad_ids])
                pair_block["A_plus_D_binary"] = {"n": len(ad_ids), **res_bin}
            matrix[f"{a} | {b}"] = pair_block
    return matrix


def write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def cmd_run(args, conf, ke, items, labels) -> int:
    wanted = [m.strip() for m in (args.models or "").split(",") if m.strip()]
    plan = []
    for slot in sorted(conf):
        base, key = conf[slot]["base_url"], conf[slot]["api_key"]
        for model in conf[slot]["models"]:
            if wanted and model not in wanted:
                continue
            plan.append((base, key, model))
    if not plan:
        print("没有匹配的模型；先 --probe 或检查 --models")
        return 2
    if not any(vendor_of(model) != "deepseek" for _base, _key, model in plan):
        print("没有非 DeepSeek 模型；跨厂商复验至少需要 1 个非 DeepSeek 模型。")
        return 2
    args.workers = max(1, min(6, int(args.workers or 4)))
    if len(plan) > 4:
        print(f"警告：计划 {len(plan)} 个模型，建议 2–3 个；仍继续。")

    per_model: dict[str, dict] = {}
    timings: dict[str, float] = {}
    run_counts: dict[str, dict] = {}
    for base, key, model in plan:
        started = time.time()
        done, counts = judge_items(items, labels, base, key, model,
                                   args.workers, args.resume, ke.ALLOWED, args.limit)
        timings[model] = round(time.time() - started, 1)
        run_counts[model] = counts
        per_model[model] = {k: v["label"] for k, v in done.items() if v["label"]}

    base_rows = with_labels(
        items, {it["item_id"]: it["judge_label"] for it in items})
    base_stat = stat_block(base_rows, labels, ke)

    report = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "n_items": len(items),
            "task_counts": dict(sorted(Counter(it["task"] for it in items).items())),
            "models": [model for _base, _key, model in plan],
            "hosts": {model: urlparse(base).netloc for base, _key, model in plan},
            "env": "~/.config/rag_llm_cross.env",
            "env_vars": sorted({f"CROSS_P{n}_{k.upper()}"
                                for n in conf for k in ("base_url", "models")}),
            "workers": args.workers,
            "resume": args.resume,
            "limit": args.limit,
            "elapsed_seconds": timings,
            "parse_error": {m: c["parse_error"] for m, c in run_counts.items()},
            "error": {m: c["error"] for m, c in run_counts.items()},
            "labeled": {m: c["labeled"] for m, c in run_counts.items()},
            "keys_recorded": False,
        },
        "baseline_deepseek": {
            "tasks": {t: DEEPSEEK_BASELINE[t] for t in TASKS},
            "a_plus_d": DEEPSEEK_BASELINE["A_plus_D"],
            "d_false_positive": base_stat["d_false_positive"]["count"],
            "d_false_positive_rate": base_stat["d_false_positive"]["rate"],
            "d_false_positive_detail": base_stat["d_false_positive_detail"],
        },
        "models": {},
    }
    for model, label_map in per_model.items():
        rows = with_labels(items, label_map)
        per_task_cov = {}
        for t in TASKS:
            got = sum(1 for it in items
                      if it["task"] == t and it["item_id"] in label_map)
            exp = EXPECTED_TASKS[t]
            per_task_cov[t] = {
                "labeled": got,
                "expected": exp,
                "missing": exp - got,
                "coverage": round(got / exp, 6),
            }
        report["models"][model] = {
            "vendor": vendor_of(model),
            "n_labeled": len(rows),
            "coverage": round(len(label_map) / len(items), 6),
            "per_task_coverage": per_task_cov,
            "parse_error": run_counts[model]["parse_error"],
            "error": run_counts[model]["error"],
            **stat_block(rows, labels, ke),
        }

    if len(per_model) >= 2:
        report["inter_model_kappa"] = inter_model(per_model, items, ke)
    if len(per_model) >= 3:
        maj, ties = majority_map(per_model, items)
        maj_rows = with_labels(items, maj)
        report["majority_vote"] = {
            "n_models": len(per_model),
            "n_items_used": len(maj_rows),
            "n_ties": len(ties),
            "tie_item_ids": ties,
            "coverage": round(len(maj_rows) / len(items), 6),
            **stat_block(maj_rows, labels, ke),
        }

    write_text(OUT_JSON, json.dumps(report, ensure_ascii=False, indent=2))
    write_text(OUT_MD, render_report(report, per_model))
    print(f"写出 {OUT_JSON} 与 {OUT_MD}")
    return 0


def fmt_k(value) -> str:
    return "—" if value is None else f"{value:.3f}"


def fmt_frac(block: dict | None) -> str:
    if not block or not block.get("n"):
        return "—"
    return f"{block['count']}/{block['n']} ({block['rate']*100:.1f}%)"


def render_report(report: dict, per_model: dict) -> str:
    lines = ["# 跨厂商裁判 κ 复验（300 对，人工盲标为参照）"]
    lines.append("| 裁判 | 厂商 | 覆盖 | B κ | C κ（异口径） | D κ | A+D 二值 κ | D 真假阳性(unrel+contra) | D 原始(s+p) / 线上放行(s) | A 原始一致率 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---|---|---:|")
    base = report["baseline_deepseek"]
    bd = base["d_false_positive_detail"]
    lines.append(
        f"| DeepSeek v4-pro（基线） | deepseek | 100.0% | "
        f"{fmt_k(base['tasks']['B'])} | {fmt_k(base['tasks']['C'])} | "
        f"{fmt_k(base['tasks']['D'])} | {fmt_k(base['a_plus_d'])} | "
        f"{fmt_frac(bd['true_fp_human_neg'])} | "
        f"{bd['raw_sp']['count']}/{bd['raw_sp']['n']} / "
        f"{fmt_frac(bd['online_release_support_only'])} | 1.000 |")
    for model, block in report["models"].items():
        tasks = block["tasks"]
        dd = block["d_false_positive_detail"]
        a_po = tasks.get("A", {}).get("observed_agreement")
        lines.append(
            f"| {model} | {block['vendor']} | {block['coverage']*100:.1f}% | "
            f"{fmt_k(tasks.get('B',{}).get('kappa'))} | "
            f"{fmt_k(tasks.get('C',{}).get('kappa'))} | "
            f"{fmt_k(tasks.get('D',{}).get('kappa'))} | "
            f"{fmt_k(block['balanced']['kappa'])} | "
            f"{fmt_frac(dd['true_fp_human_neg'])} | "
            f"{dd['raw_sp']['count']}/{dd['raw_sp']['n']} / "
            f"{fmt_frac(dd['online_release_support_only'])} | {fmt_k(a_po)} |")
    if "majority_vote" in report:
        maj = report["majority_vote"]
        tasks = maj["tasks"]
        dd = maj["d_false_positive_detail"]
        a_po = tasks.get("A", {}).get("observed_agreement")
        lines.append(
            f"| 多数投票（{maj['n_models']} 模型） | — | {maj['coverage']*100:.1f}% | "
            f"{fmt_k(tasks.get('B',{}).get('kappa'))} | "
            f"{fmt_k(tasks.get('C',{}).get('kappa'))} | "
            f"{fmt_k(tasks.get('D',{}).get('kappa'))} | "
            f"{fmt_k(maj['balanced']['kappa'])} | "
            f"{fmt_frac(dd['true_fp_human_neg'])} | "
            f"{dd['raw_sp']['count']}/{dd['raw_sp']['n']} / "
            f"{fmt_frac(dd['online_release_support_only'])} | {fmt_k(a_po)} |")
        lines.append(f"投票并列未计入：{maj['n_ties']} 条（tie 单列）；"
                     f"计入 {maj['n_items_used']}/300。")
    else:
        lines.append("多数投票未跑：可用模型少于 3 个。")

    a_po_list = []
    for m, blk in report["models"].items():
        if blk.get("tasks", {}).get("A"):
            a_po_list.append(f"{m} {blk['tasks']['A']['observed_agreement']:.3f}")
    if "majority_vote" in report and report["majority_vote"].get("tasks", {}).get("A"):
        a_po_list.append(
            f"多数投票 {report['majority_vote']['tasks']['A']['observed_agreement']:.3f}")
    if a_po_list:
        lines.append("A 组人工 100/100 判 support（中位 1.25 秒/条、无方差），κ 退化仅报原始一致率："
                     + "、".join(a_po_list) + "；外厂拒绝约 17%–29% 提示同源 DeepSeek 裁判偏宽松。")

    if report.get("inter_model_kappa"):
        lines.append("分任务模型间 κ（同标签空间单算，废弃跨任务混算）：")
        for pair, blk in report["inter_model_kappa"].items():
            ts = blk.get("tasks", {})
            ad_bin = blk.get("A_plus_D_binary") or {}
            parts = [f"{t}={fmt_k(ts.get(t, {}).get('kappa'))}" for t in TASKS]
            parts.append(f"A+D二值={fmt_k(ad_bin.get('kappa'))}")
            lines.append(f"- {pair}：" + " / ".join(parts))

    partial_models = [
        (m, blk["per_task_coverage"])
        for m, blk in report["models"].items()
        if blk["coverage"] < 1.0
    ]
    if partial_models:
        mnar_parts = []
        for m, ptc in partial_models:
            miss = ", ".join(f"{t}:{ptc[t]['missing']}/{ptc[t]['expected']}"
                             for t in TASKS if ptc[t]["missing"] > 0)
            mnar_parts.append(f"{m} 缺[{miss}]")
        lines.append("非全覆盖模型分任务缺口（MNAR 检查）：" + "；".join(mnar_parts))

    meta = report.get("meta", {})
    pe = meta.get("parse_error") or {}
    er = meta.get("error") or {}
    if pe or er:
        lines.append("本轮解析/失败计数：" + "；".join(
            f"{m}: parse_error={pe.get(m, 0)}, error={er.get(m, 0)}"
            for m in meta.get("models", [])))
    lines.append("口径：C 组基线为端到端系统最终状态、外厂为截断摘要独立 prompt，不可硬比；"
                 "D 组人工真负例 47 条（unrelated 43 + contradict 4），"
                 "线上 partial 按拒答处理。只作横向复核，不替换 E2b 主口径。")
    lines.append("复跑：`~/search3_venv/bin/python -B rag/answer/kappa_cross_models.py --run --resume`")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 自测
def cmd_selftest(ke, items, labels) -> int:
    checks = []
    rows = with_labels(items, {it["item_id"]: it["judge_label"] for it in items})
    base = stat_block(rows, labels, ke)
    checks.append(("B κ 与归档一致", base["tasks"]["B"]["kappa"] == 0.634202))
    checks.append(("C κ 与归档一致", base["tasks"]["C"]["kappa"] == 0.641791))
    checks.append(("D κ 与归档一致", base["tasks"]["D"]["kappa"] == 0.516908))
    checks.append(("A+D 二值 κ 一致", base["balanced"]["kappa"] == 0.953808))
    checks.append(("D 原始(s+p) 9/50", base["d_false_positive"]["count"] == 9))
    dd = base["d_false_positive_detail"]
    checks.append(("D 真假阳性(unrel+contra) 6/47",
                   dd["true_fp_human_neg"]["count"] == 6 and dd["true_fp_human_neg"]["n"] == 47))
    checks.append(("D 线上仅 support 放行 3/49",
                   dd["online_release_support_only"]["count"] == 3
                   and dd["online_release_support_only"]["n"] == 49))

    same = {"m1": {it["item_id"]: it["judge_label"] for it in items},
            "m2": {it["item_id"]: it["judge_label"] for it in items}}
    pair = inter_model(same, items, ke)
    checks.append(("同标签分任务模型间 κ=1", all(
        all((trow["kappa"] == 1.0 or (trow["kappa"] is None and trow["observed_agreement"] == 1.0))
            for trow in pblk["tasks"].values())
        and pblk["A_plus_D_binary"]["kappa"] == 1.0
        for pblk in pair.values())))
    maj, ties = majority_map(same, items)
    maj_rows = with_labels(items, maj)
    checks.append(("同标签多数投票 = 基线",
                   len(ties) == 0 and stat_block(maj_rows, labels, ke)["tasks"]["B"]["kappa"]
                   == 0.634202))
    checks.append(("prompt 从 server.py 取到",
                   "引用支持判定器" in judge_prompt()))

    ok = all(flag for _, flag in checks)
    for name, flag in checks:
        print(f"[{'PASS' if flag else 'FAIL'}] {name}")
    print("selftest:", "OK" if ok else "FAILED")
    return 0 if ok else 1


def validate_task_counts(items) -> None:
    counts = dict(sorted(Counter(it["task"] for it in items).items()))
    if counts != EXPECTED_TASKS:
        raise SystemExit(f"任务分布不符：实际 {counts}，应为 {EXPECTED_TASKS}")


def cmd_mock(ke, items, labels) -> int:
    global OUT_JSON, OUT_MD, CKPT_DIR, chat
    old = (OUT_JSON, OUT_MD, CKPT_DIR, chat)
    base_dir = ANSWER / ".kappa_mock"
    if base_dir.exists():
        shutil.rmtree(base_dir)
    base_dir.mkdir(parents=True)
    OUT_JSON = base_dir / "kappa_cross_models.json"
    OUT_MD = base_dir / "kappa_cross_models_report.md"
    CKPT_DIR = base_dir / "ckpt"
    secret = "mock-key-not-real"
    models = {"mock-deepseek": "deepseek", "mock-gemini": "gemini",
              "mock-claude": "claude"}

    def fake_chat(_base, _key, model, _system, user, timeout=30.0):
        match = re.search(r'"id"\s*:\s*"([^"]+)"', user)
        if not match:
            match = re.search(r"id：([A-D]-\d{4})", user)
        item_id = match.group(1) if match else "A-0000"
        if model == "mock-gemini" and item_id in {"B-0001", "C-0001"}:
            return "not json"
        if model == "mock-claude" and item_id == "D-0001":
            raise RuntimeError("mock network down")
        task = item_id[0]
        allowed = sorted(ke.ALLOWED[task])
        digest = hashlib.sha256((model + item_id).encode()).digest()
        label = allowed[digest[0] % len(allowed)]
        if task in {"A", "B", "D"}:
            return json.dumps({"items": [{"id": item_id, "label": label}]},
                              ensure_ascii=False)
        return json.dumps({"label": label}, ensure_ascii=False)

    chat = fake_chat
    conf = {
        1: {"base_url": "http://mock.invalid/v1", "api_key": secret,
            "models": ["mock-deepseek", "mock-gemini"]},
        2: {"base_url": "http://mock.invalid/v1", "api_key": secret,
            "models": ["mock-claude"]},
    }
    args = argparse.Namespace(models="", workers=4, resume=False, limit=0)
    try:
        rc = cmd_run(args, conf, ke, items, labels)
        assert rc == 0
        report = json.loads(OUT_JSON.read_text(encoding="utf-8"))
        assert set(report["models"]) == set(models)
        assert report["meta"]["task_counts"] == EXPECTED_TASKS
        assert report["meta"]["parse_error"]["mock-gemini"] == 2
        assert report["meta"]["error"]["mock-claude"] == 1
        assert report["meta"]["labeled"]["mock-gemini"] == 298
        assert report["meta"]["labeled"]["mock-claude"] == 299
        assert "inter_model_kappa" in report
        assert "majority_vote" in report
        maj = report["majority_vote"]
        assert maj["n_models"] == 3
        assert len(maj["tie_item_ids"]) == maj["n_ties"]
        assert secret not in OUT_JSON.read_text(encoding="utf-8")
        assert secret not in OUT_MD.read_text(encoding="utf-8")
        report_lines = OUT_MD.read_text(encoding="utf-8").strip().splitlines()
        assert len(report_lines) <= 35, len(report_lines)
        print(f"MOCK-RUN PASS: 300×3; parse_error={report['meta']['parse_error']}; "
              f"error={report['meta']['error']}; ties={maj['n_ties']}; "
              f"report_lines={len(report_lines)}")
        return 0
    finally:
        OUT_JSON, OUT_MD, CKPT_DIR, chat = old
        shutil.rmtree(base_dir, ignore_errors=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="跨厂商裁判 κ 复验（只读样本，不改基线）")
    parser.add_argument("--probe", action="store_true", help="只探活")
    parser.add_argument("--run", action="store_true", help="正式跑批")
    parser.add_argument("--selftest", action="store_true", help="离线自测")
    parser.add_argument("--mock", action="store_true", help="离线 mock 跑批（不联网）")
    parser.add_argument("--models", default="", help="逗号分隔的模型名")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="调试用，只跑前 N 条")
    parser.add_argument("--env", default=str(ENV_PATH))
    args = parser.parse_args(argv)

    ke = load_module("kappa_eval_ref", KAPPA_EVAL)
    items = ke.read_jsonl(ITEMS)
    ids = ke.validate_items(items)
    validate_task_counts(items)
    labels = ke.load_labels(LABELS, ids)

    if args.selftest:
        return cmd_selftest(ke, items, labels)
    if args.mock:
        return cmd_mock(ke, items, labels)
    conf = load_env(Path(args.env).expanduser())
    if args.probe:
        return cmd_probe(conf, [m for m in args.models.split(",") if m])
    if args.run:
        return cmd_run(args, conf, ke, items, labels)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
