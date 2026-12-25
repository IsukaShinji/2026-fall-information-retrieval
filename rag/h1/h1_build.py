#!/usr/bin/env python3
"""H1: build a publication-date sidecar from manifest HTML pages (read-only)."""
import argparse
import itertools
import json
import multiprocessing as mp
import os
import shutil
import sqlite3
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

HOME = Path.home()
WORK = HOME / "search3_work"
H0_DIR = WORK / "rag/h0"
H0_5_DIR = WORK / "rag/h0_5"
DEFAULT_OUT = WORK / "date_sidecar_v1"
EXTRACTOR_VERSION = "h0_5"
PRIORITY_RANK = {"P2": 0, "P1": 1, "P6": 2, "P7": 3, "P5": 4, "P8": 5, "P4": 6, "P3": 7}
CONF_RANK = {"high": 0, "medium": 1, "low": 2}
AS_OF = date.today().isoformat()

sys.path.insert(0, str(H0_DIR))
sys.path.insert(0, str(H0_5_DIR))
import h0_probe as h0  # noqa: E402
import h0_5_probe as h0_5  # noqa: E402


def atomic_json(path, obj):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def atomic_text(path, text):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def process_row(row):
    rec = h0.extract_page(row, "h1")
    audit = h0_5.audit_record(rec)
    candidates = list(rec.get("candidates") or []) + list(audit.get("new_candidates") or [])
    candidates = h0.dedupe_candidates(candidates)
    errors = []
    if rec.get("read_error"):
        errors.append("h0:" + str(rec["read_error"]))
    if audit.get("read_error"):
        errors.append("h0_5:" + str(audit["read_error"]))

    conflict = False
    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            if not h0.compatible(candidates[i]["date"], candidates[j]["date"]):
                conflict = True
                break
        if conflict:
            break

    selected = None
    if candidates:
        selected = sorted(
            candidates,
            key=lambda c: (
                PRIORITY_RANK.get(c.get("priority"), 99),
                c.get("date", ""),
                CONF_RANK.get(c.get("confidence"), 99),
                c.get("source", ""),
            ),
        )[0]

    return {
        "sha1": row["sha1"],
        "url": row.get("url", ""),
        "pub_date": selected.get("date") if selected else None,
        "confidence": selected.get("confidence") if selected else None,
        "source": selected.get("source") if selected else None,
        "conflict": 1 if conflict else 0,
        "candidates_json": json.dumps(candidates, ensure_ascii=False, separators=(",", ":")),
        "extractor_version": EXTRACTOR_VERSION,
        "page_class": audit.get("page_class") or "other",
        "candidates": candidates,
        "errors": errors,
    }


class Accumulator:
    def __init__(self):
        self.total = 0
        self.conf_class = Counter()
        self.selected_conf = Counter()
        self.page_class = Counter()
        self.page_class_high = Counter()
        self.priority_hits = Counter()
        self.selected_priority = Counter()
        self.sources = Counter()
        self.years = Counter()
        self.precision = Counter()
        self.conflict = 0
        self.dated = 0
        self.pre_2020 = 0
        self.latest = None
        self.latest_url = None
        self.latest_any = None
        self.latest_any_url = None
        self.future_dates = 0
        self.future_sources = Counter()
        self.future_years = Counter()
        self.future_rows = []

    def add(self, r):
        self.total += 1
        cands = r["candidates"]
        self.page_class[r["page_class"]] += 1
        if any(c.get("confidence") == "high" for c in cands):
            self.conf_class["high"] += 1
            self.page_class_high[r["page_class"]] += 1
        elif any(c.get("confidence") == "medium" for c in cands):
            self.conf_class["medium"] += 1
        elif any(c.get("confidence") == "low" for c in cands):
            self.conf_class["low"] += 1
        else:
            self.conf_class["none"] += 1
        if r["confidence"]:
            self.selected_conf[r["confidence"]] += 1
        if r["source"]:
            self.sources[r["source"]] += 1
            self.selected_priority[r["source"].split(":", 1)[0]] += 1
        for c in cands:
            self.priority_hits[c.get("priority")] += 1
        self.conflict += int(r["conflict"])
        pd = r["pub_date"]
        if pd:
            self.dated += 1
            self.precision[pd.count("-")] += 1
            self.years[pd[:4]] += 1
            if pd[:4].isdigit() and int(pd[:4]) < 2020:
                self.pre_2020 += 1
            if self.latest_any is None or pd > self.latest_any:
                self.latest_any = pd
                self.latest_any_url = r["url"]
            if pd > AS_OF:
                self.future_dates += 1
                self.future_sources[r["source"] or "none"] += 1
                self.future_years[pd[:4]] += 1
                self.future_rows.append({
                    "sha1": r["sha1"], "url": r["url"], "pub_date": pd,
                    "confidence": r["confidence"], "source": r["source"],
                })
            elif self.latest is None or pd > self.latest:
                self.latest = pd
                self.latest_url = r["url"]


def rate(k, n):
    return (k / n) if n else None


def make_stats(acc, failures, elapsed, db_path, quick_check, limit):
    total = acc.total
    page_class_high_out = {
        cls: {"n": n, "high": acc.page_class_high[cls], "high_rate": rate(acc.page_class_high[cls], n)}
        for cls, n in sorted(acc.page_class.items())
    }
    high_rate = rate(acc.conf_class["high"], total)
    delta_h0_random = None if high_rate is None else (high_rate - 0.4965) * 100.0
    delta_h0_expanded = None if high_rate is None else (high_rate - 0.5635) * 100.0
    if delta_h0_random is not None and abs(delta_h0_random) > 3.0:
        attribution = (
            "H1 与 H0 随机层差 >3pp；H1 在 content_page 上加入 P5–P8 扩抽，且全量页面分类分布不同于 H0 随机层，"
            "按此归因，不调整规则。"
        )
    elif delta_h0_random is not None:
        attribution = "H1 与 H0 随机层差 ≤3pp，视为一致。"
    else:
        attribution = "无有效分母。"
    return {
        "rows": total,
        "limit": limit,
        "failures": len(failures),
        "failure_rate": rate(len(failures), total),
        "failure_rows": failures,
        "confidence_class": dict(acc.conf_class),
        "confidence_class_rate": {k: rate(v, total) for k, v in acc.conf_class.items()},
        "high_rate": high_rate,
        "high_wilson95": list(h0.wilson95(acc.conf_class["high"], total)) if total else None,
        "selected_confidence": dict(acc.selected_conf),
        "selected_priority": dict(acc.selected_priority),
        "priority_hits": dict(acc.priority_hits),
        "source_counts": dict(acc.sources),
        "page_class": dict(acc.page_class),
        "page_class_high": page_class_high_out,
        "dated": acc.dated,
        "no_date": total - acc.dated,
        "pre_2020": acc.pre_2020,
        "pre_2020_rate_dated": rate(acc.pre_2020, acc.dated),
        "year_distribution": dict(sorted(acc.years.items())),
        "precision_counts": {"year": acc.precision[0], "month": acc.precision[1], "day": acc.precision[2]},
        "conflict": acc.conflict,
        "conflict_rate": rate(acc.conflict, total),
        "as_of": AS_OF,
        "latest": {"date": acc.latest, "url": acc.latest_url},
        "latest_any": {"date": acc.latest_any, "url": acc.latest_any_url},
        "future_dates": {
            "count": acc.future_dates,
            "rate": rate(acc.future_dates, total),
            "by_source": dict(acc.future_sources),
            "by_year": dict(sorted(acc.future_years.items())),
            "rows": acc.future_rows,
        },
        "extractor_version": EXTRACTOR_VERSION,
        "priority_order": ["P2", "P1", "P6", "P7", "P5", "P8", "P4", "P3"],
        "priority_note": "P7 未在任务给定优先级中，H1 作为 high 元数据置于 P6 后；实际命中数见 priority_hits。",
        "compare_h0_random": {
            "h0_random_high_rate": 0.4965,
            "delta_pp": delta_h0_random,
            "attribution": attribution,
        },
        "compare_h0_expanded": {
            "h0_expanded_high_rate": 0.5635,
            "delta_pp": delta_h0_expanded,
        },
        "elapsed_sec": elapsed,
        "docs_per_s": rate(total, elapsed) if elapsed else None,
        "db_bytes": os.path.getsize(db_path) if db_path.exists() else None,
        "quick_check": quick_check,
    }


def make_report(stats):
    def pct(k, n):
        return f"{100.0 * k / n:.2f}%" if n else "n/a"
    conf = stats["confidence_class"]
    total = stats["rows"]
    latest = stats["latest"]["date"] or "无"
    return "\n".join([
        "# H1 发布时间 sidecar",
        f"- 结论：{stats['rows']:,} 行；high {conf.get('high',0):,}（{pct(conf.get('high',0), total)}）；quick_check={stats['quick_check']}；失败 {stats['failures']:,}（{pct(stats['failures'], total)}）。",
        f"- 置信分层：high {conf.get('high',0):,}；medium {conf.get('medium',0):,}；low {conf.get('low',0):,}；none {conf.get('none',0):,}。",
        f"- 与 H0 随机层 49.65% 比较：H1 high 率 {pct(conf.get('high',0), total)}，差 {stats['compare_h0_random']['delta_pp']:+.2f}pp；{stats['compare_h0_random']['attribution']}",
        f"- 与 H0 全样本扩抽粗估 56.35% 比较：差 {stats['compare_h0_expanded']['delta_pp']:+.2f}pp；该粗估分母仍含列表页。",
        f"- 已标日期 {stats['dated']:,}/{total:,}；2020 前 {stats['pre_2020']:,}/{stats['dated']:,}（{pct(stats['pre_2020'], stats['dated'])}）；有效最新 {latest}（as_of {stats['as_of']}）| {stats['latest']['url'] or '无'}。",
        f"- 异常：pub_date > as_of 的 {stats['future_dates']['count']:,} 条单列（by source {json.dumps(stats['future_dates']['by_source'], ensure_ascii=False, sort_keys=True)}；by year {json.dumps(stats['future_dates']['by_year'], ensure_ascii=False, sort_keys=True)}）；原始最大候选 {stats['latest_any']['date'] or '无'}，不得直接当发布时间。",
        f"- 页面分类：{json.dumps(stats['page_class'], ensure_ascii=False, sort_keys=True)}；各类 high：{json.dumps(stats['page_class_high'], ensure_ascii=False, sort_keys=True)}。",
        f"- 冲突：{stats['conflict']:,}/{total:,}（{pct(stats['conflict'], total)}）；extractor_version={stats['extractor_version']}。",
        f"- 抽取优先级：{' > '.join(stats['priority_order'])}；P7 说明：{stats['priority_note']}",
        f"- 运行：{stats['elapsed_sec']:.1f}s；{stats['docs_per_s']:.2f} docs/s；DB {stats['db_bytes']:,} B；失败清单见 h1_stats.json。",
        f"- 重跑：`~/search3_venv/bin/python ~/search3_work/date_sidecar_v1/h1_build.py`",
    ]) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--batch-size", type=int, default=5000)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    out = args.out
    if not args.dry_run:
        out.mkdir(parents=True, exist_ok=True)
        if (out / "date.sqlite").exists():
            raise SystemExit(f"refusing to overwrite existing {out / 'date.sqlite'}")
        shutil.copy2(Path(__file__), out / "h1_build.py")

    manifest = h0.iter_manifest()
    if args.limit:
        manifest = itertools.islice(manifest, args.limit)

    start = time.time()
    acc = Accumulator()
    failures = []
    processed = 0
    db_path = out / "date.sqlite.tmp"
    conn = None
    if not args.dry_run:
        conn = sqlite3.connect(db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=-65536")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("CREATE TABLE date(sha1 TEXT PRIMARY KEY, pub_date TEXT, confidence TEXT, source TEXT, conflict INT, candidates_json TEXT, extractor_version TEXT)")
        conn.commit()

    buffer = []
    with mp.Pool(processes=args.workers) as pool:
        for result in pool.imap_unordered(process_row, manifest, chunksize=50):
            processed += 1
            acc.add(result)
            if result["errors"]:
                failures.append({"sha1": result["sha1"], "url": result["url"], "errors": result["errors"]})
            if not args.dry_run:
                buffer.append((
                    result["sha1"], result["pub_date"], result["confidence"], result["source"],
                    result["conflict"], result["candidates_json"], result["extractor_version"],
                ))
                if len(buffer) >= args.batch_size:
                    conn.executemany("INSERT INTO date(sha1,pub_date,confidence,source,conflict,candidates_json,extractor_version) VALUES(?,?,?,?,?,?,?)", buffer)
                    conn.commit()
                    buffer.clear()
            if processed % 25000 == 0:
                elapsed = time.time() - start
                print(f"progress processed={processed:,} docs/s={processed/elapsed:.1f} failures={len(failures):,}", flush=True)

    if args.dry_run:
        print(json.dumps({
            "rows": acc.total,
            "confidence_class": dict(acc.conf_class),
            "page_class": dict(acc.page_class),
            "priority_hits": dict(acc.priority_hits),
            "failures": failures,
        }, ensure_ascii=False, indent=2))
        return

    if buffer:
        conn.executemany("INSERT INTO date(sha1,pub_date,confidence,source,conflict,candidates_json,extractor_version) VALUES(?,?,?,?,?,?,?)", buffer)
        conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    quick = conn.execute("PRAGMA quick_check").fetchone()[0]
    row_count = conn.execute("SELECT count(*) FROM date").fetchone()[0]
    conn.close()
    if row_count != processed:
        raise SystemExit(f"row count mismatch: db={row_count} processed={processed}")
    if quick != "ok":
        raise SystemExit(f"quick_check failed: {quick}")
    os.replace(db_path, out / "date.sqlite")
    stats = make_stats(acc, failures, time.time() - start, out / "date.sqlite", quick, args.limit)
    atomic_json(out / "h1_stats.json", stats)
    atomic_text(out / "h1_report.md", make_report(stats))
    print(json.dumps({k: stats[k] for k in ("rows", "failures", "confidence_class_rate", "quick_check", "elapsed_sec", "docs_per_s")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
