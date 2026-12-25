#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import math
import os
import random
import shutil
import sqlite3
import time
from html.parser import HTMLParser
from pathlib import Path
from statistics import mean

import jieba

PROJECT_ROOT = Path(os.environ.get(
    "PROJECT_ROOT",
    "/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论",
))
SNAPSHOT = PROJECT_ROOT / "crawler/data/backup/full_graph_pagerank_20261023_1023.sqlite"
HTML_DIR = PROJECT_ROOT / "crawler/data/html"
HTML_ROOT = Path(os.environ.get("HTML_ROOT", str(HTML_DIR)))
WORK_DIR = Path.home() / "search3_work"
LOG_DIR = WORK_DIR / "logs"
MANIFEST_PATH = WORK_DIR / "pilot_1000.csv"
TIMING_PATH = WORK_DIR / "pilot_1000_timing.jsonl"
RESULT_PATH = WORK_DIR / "pilot_1000_result.json"
SUMMARY_PATH = WORK_DIR / "pilot_1000_summary.md"
RUN_LOG_PATH = LOG_DIR / "pilot_1000_run.log"
SCRIPT_COPY_PATH = LOG_DIR / "run_pilot_1000.py"

SEED = 42
TOTAL_DOCS = 571_812
KB = 1024
STRATA = (
    ("lt50k", 0, 50 * KB, 334),
    ("50-200k", 50 * KB, 200 * KB, 333),
    ("gt200k", 200 * KB, None, 333),
)
GT5_SAMPLE = 20
GT5_BYTES = 5 * 1024 * 1024

SQL = """
SELECT content_sha1,
       COALESCE(MIN(content_bytes), 0) AS bytes,
       MIN(content_type) AS content_type,
       MIN(charset) AS charset
FROM page
WHERE content_sha1 IS NOT NULL AND length(content_sha1) = 40
GROUP BY content_sha1
ORDER BY content_sha1
"""


VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}
SKIP_TAGS = {"script", "style", "noscript", "nav"}


class Node:
    __slots__ = ("tag", "children")

    def __init__(self, tag: str):
        self.tag = tag
        self.children: list = []


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag)
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag))

    def handle_endtag(self, tag):
        for idx in range(len(self.stack) - 1, 0, -1):
            if self.stack[idx].tag == tag:
                del self.stack[idx:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def extract_text(root: Node) -> str:
    parts: list[str] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            text = node.strip()
            if text:
                parts.append(text)
            continue
        if node.tag in SKIP_TAGS:
            continue
        stack.extend(reversed(node.children))
    return " ".join(parts)


def log(message: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}"
    print(line, flush=True)
    with RUN_LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


class Reservoir:
    def __init__(self, k: int, rng: random.Random):
        self.k = k
        self.rng = rng
        self.items: list[tuple] = []
        self.seen = 0

    def add(self, item: tuple) -> None:
        self.seen += 1
        if len(self.items) < self.k:
            self.items.append(item)
        else:
            idx = self.rng.randrange(self.seen)
            if idx < self.k:
                self.items[idx] = item


def stratum_for(size: int) -> str:
    if size < 50 * KB:
        return "lt50k"
    if size <= 200 * KB:
        return "50-200k"
    return "gt200k"


def sample_manifest() -> tuple[list[dict], dict[str, dict], dict[str, int], dict[str, object]]:
    rng = random.Random(SEED)
    reservoirs = {label: Reservoir(k, rng) for label, _, _, k in STRATA}
    extra = Reservoir(GT5_SAMPLE, rng)
    pop_counts = {label: 0 for label, _, _, _ in STRATA}
    gt5_available = 0
    seen = 0
    t0 = time.perf_counter()

    conn = sqlite3.connect(f"file:{SNAPSHOT}?mode=ro", uri=True)
    try:
        cur = conn.execute(SQL)
        for sha1, size, content_type, charset in cur:
            size = int(size or 0)
            item = (sha1, size, content_type, charset)
            label = stratum_for(size)
            pop_counts[label] += 1
            reservoirs[label].add(item)
            if size > GT5_BYTES:
                gt5_available += 1
                extra.add(item)
            seen += 1
            if seen % 100_000 == 0:
                log(f"sample scan rows={seen} unique={seen}")
    finally:
        conn.close()

    manifest: list[dict] = []
    meta: dict[str, dict] = {}
    missing: list[str] = []
    size_mismatch: list[str] = []
    extra_overlap: list[str] = []

    def add_item(item: tuple, shard: str) -> None:
        sha1, db_bytes, content_type, charset = item
        rel = f"crawler/data/html/{sha1[:2]}/{sha1}.html"
        abs_path = PROJECT_ROOT / rel
        try:
            actual = abs_path.stat().st_size
        except OSError:
            actual = db_bytes
            missing.append(sha1)
        if actual != db_bytes:
            size_mismatch.append(sha1)
        manifest.append({
            "sha1": sha1,
            "bytes": actual,
            "shard": shard,
            "path": rel,
        })
        meta[sha1] = {
            "db_bytes": db_bytes,
            "content_type": content_type,
            "charset": charset,
        }

    for label, _, _, _ in STRATA:
        for item in reservoirs[label].items:
            add_item(item, label)

    for item in extra.items:
        sha1 = item[0]
        if sha1 in meta:
            extra_overlap.append(sha1)
        else:
            add_item(item, "gt5mb-extra")

    shard_order = {"lt50k": 0, "50-200k": 1, "gt200k": 2, "gt5mb-extra": 3}
    manifest.sort(key=lambda row: (shard_order[row["shard"]], row["sha1"]))

    with MANIFEST_PATH.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["sha1", "bytes", "shard", "path"])
        writer.writeheader()
        writer.writerows(manifest)

    sample_info = {
        "rows_scanned": seen,
        "manifest_rows": len(manifest),
        "population_counts": pop_counts,
        "population_total": sum(pop_counts.values()),
        "gt5mb_available": gt5_available,
        "gt5mb_sampled": len(extra.items),
        "gt5mb_extra_overlap": len(extra_overlap),
        "manifest_missing": len(missing),
        "manifest_size_mismatch": len(size_mismatch),
        "sample_seconds": round(time.perf_counter() - t0, 3),
        "seed": SEED,
    }
    log(f"manifest written rows={len(manifest)} elapsed={sample_info['sample_seconds']}s")
    anomalies = {
        "manifest_missing": {"count": len(missing), "example_sha1": missing[0] if missing else None},
        "manifest_size_mismatch": {"count": len(size_mismatch), "example_sha1": size_mismatch[0] if size_mismatch else None},
        "gt5mb": {"available": gt5_available, "sampled": len(extra.items), "example_sha1": extra.items[0][0] if extra.items else None},
    }
    return manifest, meta, pop_counts, {"sample": sample_info, "anomalies": anomalies}


def html_path_for(manifest_path: str) -> Path:
    prefix = "crawler/data/html/"
    rel = manifest_path[len(prefix):] if manifest_path.startswith(prefix) else manifest_path
    return HTML_ROOT / rel


def measure_page(row: dict, meta: dict, drop_cache: bool = False) -> dict:
    sha1 = row["sha1"]
    abs_path = html_path_for(row["path"])
    flags: list[str] = []
    errors: list[str] = []
    result = {
        "sha1": sha1,
        "shard": row["shard"],
        "bytes": row["bytes"],
        "path": row["path"],
        "read_s": 0.0,
        "decode_s": 0.0,
        "parse_s": 0.0,
        "extract_s": 0.0,
        "tokenize_cut_s": 0.0,
        "tokenize_search_s": 0.0,
        "total_cut_s": 0.0,
        "total_search_s": 0.0,
        "text_chars": 0,
        "text_bytes": 0,
        "tokens_cut": 0,
        "tokens_search": 0,
        "flags": flags,
    }

    content_type = (meta.get("content_type") or "").strip()
    if content_type and "html" not in content_type.lower():
        flags.append("non_html")

    t0 = time.perf_counter()
    try:
        with abs_path.open("rb") as fh:
            if drop_cache:
                try:
                    os.posix_fadvise(fh.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                except OSError:
                    pass
            raw = fh.read()
            if drop_cache:
                try:
                    os.posix_fadvise(fh.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                except OSError:
                    pass
    except Exception as exc:
        flags.append("read_error")
        errors.append(f"read:{type(exc).__name__}:{exc}")
        raw = None
    result["read_s"] = time.perf_counter() - t0

    if raw is not None and len(raw) > GT5_BYTES:
        flags.append("gt5mb")

    if raw is not None:
        charset = (meta.get("charset") or "utf-8").strip() or "utf-8"
        t0 = time.perf_counter()
        try:
            html_text = raw.decode(charset)
        except LookupError as exc:
            flags.extend(["encoding_error", "encoding_fallback"])
            errors.append(f"decode_lookup:{charset}:{type(exc).__name__}")
            html_text = raw.decode("utf-8", errors="replace")
        except UnicodeDecodeError as exc:
            flags.extend(["encoding_error", "encoding_fallback"])
            errors.append(f"decode:{charset}:{type(exc).__name__}")
            html_text = raw.decode("utf-8", errors="replace")
        result["decode_s"] = time.perf_counter() - t0

        root = None
        t0 = time.perf_counter()
        try:
            parser = TreeBuilder()
            parser.feed(html_text)
            parser.close()
            root = parser.root
        except Exception as exc:
            flags.append("parse_error")
            errors.append(f"parse:{type(exc).__name__}:{exc}")
        result["parse_s"] = time.perf_counter() - t0

        text = ""
        if root is not None:
            t0 = time.perf_counter()
            try:
                text = extract_text(root)
            except Exception as exc:
                flags.append("extract_error")
                errors.append(f"extract:{type(exc).__name__}:{exc}")
            result["extract_s"] = time.perf_counter() - t0

        result["text_chars"] = len(text)
        result["text_bytes"] = len(text.encode("utf-8"))
        if len(text) < 50:
            flags.append("empty_text")

        t0 = time.perf_counter()
        try:
            result["tokens_cut"] = sum(1 for _ in jieba.cut(text))
        except Exception as exc:
            flags.append("tokenize_error")
            errors.append(f"cut:{type(exc).__name__}:{exc}")
        result["tokenize_cut_s"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        try:
            result["tokens_search"] = sum(1 for _ in jieba.cut_for_search(text))
        except Exception as exc:
            flags.append("tokenize_error")
            errors.append(f"search:{type(exc).__name__}:{exc}")
        result["tokenize_search_s"] = time.perf_counter() - t0

    result["total_cut_s"] = (
        result["read_s"] + result["decode_s"] + result["parse_s"]
        + result["extract_s"] + result["tokenize_cut_s"]
    )
    result["total_search_s"] = (
        result["read_s"] + result["decode_s"] + result["parse_s"]
        + result["extract_s"] + result["tokenize_search_s"]
    )
    if errors:
        result["errors"] = errors
    return result


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = (len(ordered) - 1) * p
    lower = math.floor(pos)
    upper = math.ceil(pos)
    if lower == upper:
        return float(ordered[lower])
    return float(ordered[lower] * (upper - pos) + ordered[upper] * (pos - lower))


def stats(values: list[float]) -> dict:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return {"n": 0, "mean": 0.0, "p50": 0.0, "p95": 0.0, "min": 0.0, "max": 0.0}
    return {
        "n": len(clean),
        "mean": mean(clean),
        "p50": percentile(clean, 0.50),
        "p95": percentile(clean, 0.95),
        "min": min(clean),
        "max": max(clean),
    }


def stratified_mean_se(results: list[dict], metric: str, pop_counts: dict[str, int]) -> tuple[float, float]:
    total_pop = sum(pop_counts.values())
    weighted_mean = 0.0
    variance = 0.0
    for label, _, _, _ in STRATA:
        vals = [float(r[metric]) for r in results if r["shard"] == label]
        if not vals:
            continue
        m = mean(vals)
        var = sum((x - m) ** 2 for x in vals) / (len(vals) - 1) if len(vals) > 1 else 0.0
        w = pop_counts[label] / total_pop
        weighted_mean += w * m
        variance += (w * w) * var / len(vals)
    return weighted_mean, math.sqrt(variance)


def fmt_ms(value_s: float) -> str:
    return f"{value_s * 1000:.1f}"


def fmt_gib(value: float) -> str:
    return f"{value / (1024 ** 3):.2f}"


def build_summary(result: dict) -> str:
    sample = result["sample"]
    shard_stats = result["stats"]["by_shard"]
    anomalies = result["anomalies"]
    extra = result["extrapolation"]
    lines = []
    lines.append("# Pilot 1000 基线（无索引）")
    lines.append("")
    lines.append(f"- 清单: `{MANIFEST_PATH}` ({sample['manifest_rows']} 行，seed={sample['seed']})")
    lines.append(f"- 分层: `<50KB`={sample['population_counts']['lt50k']} / `50-200KB`={sample['population_counts']['50-200k']} / `>200KB`={sample['population_counts']['gt200k']}；`>5MB` 可用={sample['gt5mb_available']}，抽样={sample['gt5mb_sampled']}")
    lines.append("- Parser: `bs4 + html.parser`；未装 lxml；jieba 已预热")
    lines.append("")
    lines.append("## 分档 P50 / P95 / 均值（毫秒）")
    lines.append("| shard | n | read | parse | extract | cut | search |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for label in ("lt50k", "50-200k", "gt200k"):
        s = shard_stats[label]
        lines.append(
            f"| {label} | {s['count']} | "
            f"{fmt_ms(s['read_s']['p50'])}/{fmt_ms(s['read_s']['p95'])}/{fmt_ms(s['read_s']['mean'])} | "
            f"{fmt_ms(s['parse_s']['p50'])}/{fmt_ms(s['parse_s']['p95'])}/{fmt_ms(s['parse_s']['mean'])} | "
            f"{fmt_ms(s['extract_s']['p50'])}/{fmt_ms(s['extract_s']['p95'])}/{fmt_ms(s['extract_s']['mean'])} | "
            f"{fmt_ms(s['tokenize_cut_s']['p50'])}/{fmt_ms(s['tokenize_cut_s']['p95'])}/{fmt_ms(s['tokenize_cut_s']['mean'])} | "
            f"{fmt_ms(s['tokenize_search_s']['p50'])}/{fmt_ms(s['tokenize_search_s']['p95'])}/{fmt_ms(s['tokenize_search_s']['mean'])} |"
        )
    lines.append("")
    lines.append("## 异常")
    lines.append(
        f"- non_html={anomalies['non_html']['count']}；empty_text(<50)={anomalies['empty_text']['count']}；"
        f"encoding_error={anomalies['encoding_error']['count']}；parse_error={anomalies['parse_error']['count']}；"
        f"read_error={anomalies['read_error']['count']}；gt5mb={anomalies['gt5mb']['sampled']}"
    )
    lines.append("")
    lines.append("## 外推（571,812 份可映射文档）")
    ex = extra["pipeline_exact"]
    se = extra["pipeline_search"]
    lines.append(f"- 精确分词: {ex['per_doc_ms']:.1f} ms/页 → {ex['total_hours']:.2f} h（95% CI {ex['ci95_hours'][0]:.2f}–{ex['ci95_hours'][1]:.2f} h）")
    lines.append(f"- 搜索分词: {se['per_doc_ms']:.1f} ms/页 → {se['total_hours']:.2f} h（95% CI {se['ci95_hours'][0]:.2f}–{se['ci95_hours'][1]:.2f} h）")
    idx = extra["index_size_estimate"]
    lines.append(
        f"- 索引体积（未测，按正文 UTF-8 的 {idx['multiplier'][0]}–{idx['multiplier'][1]}×）: "
        f"{fmt_gib(idx['index_only_gib'][0])}–{fmt_gib(idx['index_only_gib'][1])} GiB；"
        f"含外部正文另加 {fmt_gib(idx['text_gib'])} GiB"
    )
    lines.append("")
    lines.append("## 假设")
    lines.append("- 分层按 `page.content_bytes`，并用磁盘实际大小写入清单；外推用分层加权均值。")
    lines.append("- 单进程、9p 读盘、含失败页；不含索引写入和 lxml 解析。")
    lines.append("- 索引体积未实测；仅按正文 UTF-8 字节做经验区间，需后续小批 FTS5 实测校准。")
    lines.append("")
    lines.append(f"产物: `{RESULT_PATH}`、`{TIMING_PATH}`、`{MANIFEST_PATH}`")
    return "\n".join(lines) + "\n"


def main() -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if Path(__file__).resolve() != SCRIPT_COPY_PATH.resolve():
        shutil.copy2(__file__, SCRIPT_COPY_PATH)
    RUN_LOG_PATH.write_text("", encoding="utf-8")
    log("pilot start")
    log(f"snapshot={SNAPSHOT}")
    log(f"work_dir={WORK_DIR}")

    jieba.setLogLevel(60)
    t_warm = time.perf_counter()
    list(jieba.cut("预热文本"))
    list(jieba.cut_for_search("预热文本"))
    warmup_s = time.perf_counter() - t_warm
    log(f"jieba warmup={warmup_s:.3f}s")

    manifest, meta, pop_counts, sample_data = sample_manifest()

    results = []
    with TIMING_PATH.open("w", encoding="utf-8") as fh:
        for idx, row in enumerate(manifest, 1):
            result = measure_page(row, meta[row["sha1"]])
            results.append(result)
            fh.write(json.dumps(result, ensure_ascii=False) + "\n")
            fh.flush()
            if idx % 50 == 0 or idx == len(manifest):
                log(f"measured={idx}/{len(manifest)}")

    metrics = (
        "read_s", "decode_s", "parse_s", "extract_s",
        "tokenize_cut_s", "tokenize_search_s", "total_cut_s", "total_search_s",
        "text_chars", "text_bytes", "tokens_cut", "tokens_search", "bytes",
    )
    by_shard = {}
    for label, _, _, _ in STRATA:
        rows = [r for r in results if r["shard"] == label]
        by_shard[label] = {"count": len(rows)}
        for metric in metrics:
            by_shard[label][metric] = stats([r[metric] for r in rows])
    overall = {"count": len(results)}
    for metric in metrics:
        overall[metric] = stats([r[metric] for r in results])

    anomalies = dict(sample_data["anomalies"])
    for key in ("non_html", "empty_text", "encoding_error", "encoding_fallback", "parse_error", "extract_error", "read_error", "tokenize_error"):
        rows = [r for r in results if key in r.get("flags", [])]
        anomalies[key] = {"count": len(rows), "example_sha1": rows[0]["sha1"] if rows else None}

    def extrapolate(metric: str) -> tuple[float, float]:
        return stratified_mean_se(results, metric, pop_counts)

    def pipeline_block(metric: str) -> dict:
        m, se = extrapolate(metric)
        lo = max(0.0, m - 1.96 * se)
        hi = m + 1.96 * se
        return {
            "per_doc_s": m,
            "per_doc_ms": m * 1000,
            "total_seconds": m * TOTAL_DOCS,
            "total_hours": m * TOTAL_DOCS / 3600,
            "ci95_hours": [lo * TOTAL_DOCS / 3600, hi * TOTAL_DOCS / 3600],
            "ci95_seconds": [lo * TOTAL_DOCS, hi * TOTAL_DOCS],
        }

    text_mean, _ = extrapolate("text_bytes")
    token_mean, _ = extrapolate("tokens_cut")
    total_text_bytes = text_mean * TOTAL_DOCS
    total_tokens = token_mean * TOTAL_DOCS
    index_low = 0.6 * total_text_bytes
    index_high = 1.5 * total_text_bytes

    result = {
        "task": "pilot_1000_baseline",
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "command": "~/search3_venv/bin/python ~/search3_work/logs/run_pilot_1000.py",
        "inputs": {
            "snapshot": str(SNAPSHOT),
            "html_dir": str(HTML_DIR),
            "manifest": str(MANIFEST_PATH),
            "timing_jsonl": str(TIMING_PATH),
        },
        "sample": sample_data["sample"],
        "parser": "bs4 + html.parser",
        "lxml_installed": False,
        "jieba_warmup_s": warmup_s,
        "stats": {"by_shard": by_shard, "overall": overall},
        "anomalies": anomalies,
        "extrapolation": {
            "total_docs": TOTAL_DOCS,
            "method": "stratified weighted mean by content_bytes strata; 95% CI = mean ± 1.96*SE; total = per-doc * 571812",
            "pipeline_exact": pipeline_block("total_cut_s"),
            "pipeline_search": pipeline_block("total_search_s"),
            "text": {
                "mean_text_bytes": text_mean,
                "total_text_bytes": total_text_bytes,
                "total_text_gib": total_text_bytes / (1024 ** 3),
            },
            "tokens_cut": {
                "mean_tokens": token_mean,
                "total_tokens": total_tokens,
            },
            "index_size_estimate": {
                "status": "untested",
                "multiplier": [0.6, 1.5],
                "assumption": "FTS5 index-only size as 0.6–1.5x UTF-8 body bytes; external content adds body bytes separately",
                "text_gib": total_text_bytes / (1024 ** 3),
                "index_only_gib": [index_low / (1024 ** 3), index_high / (1024 ** 3)],
                "with_external_content_gib": [
                    (index_low + total_text_bytes) / (1024 ** 3),
                    (index_high + total_text_bytes) / (1024 ** 3),
                ],
                "token_sanity_gib": [2 * total_tokens / (1024 ** 3), 8 * total_tokens / (1024 ** 3)],
            },
        },
    }

    RESULT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    SUMMARY_PATH.write_text(build_summary(result), encoding="utf-8")
    log(f"result written {RESULT_PATH}")
    log(f"summary written {SUMMARY_PATH}")
    log("pilot done")


if __name__ == "__main__":
    main()
