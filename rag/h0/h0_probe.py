#!/usr/bin/env python3
"""H0: publication-date metadata feasibility audit (read-only)."""
import argparse
import csv
import html as html_lib
import json
import math
import os
import random
import re
import sqlite3
import sys
import time
from collections import Counter
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

HOME = Path.home()
WORK = HOME / "search3_work"
HTML_DIR = WORK / "html"
MANIFEST = WORK / "manifest_full_544615.csv"
DOC_DB = WORK / "full_index_v2/full_index_544615_simhash.sqlite"
DEFAULT_OUT = WORK / "rag/h0"
SEED = 20261122
N_RANDOM, N_DIRECTED, N_2026 = 2000, 200, 100
P1_KEYS = {
    "article:published_time",
    "og:published_time",
    "pubdate",
    "publishdate",
    "dc.date",
}
P1_ORDER = [
    "article:published_time",
    "og:published_time",
    "pubdate",
    "publishdate",
    "dc.date",
]
P2_MARKERS = ("发布时间", "发布日期", "发表时间", "更新日期")
DATE_D_RE = re.compile(r"(20\d{2})\s*[-年./]\s*(\d{1,2})\s*[-月./]\s*(\d{1,2})\s*日?")
DATE_FLEX_RE = re.compile(
    r"(?<!\d)(20\d{2})\s*[-年./]\s*(\d{1,2})(?:\s*[-月./]\s*(\d{1,2})\s*日?)?(?!\d)"
)
DATE_COMPACT_RE = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)")
URL_D_RE = re.compile(r"/(20\d{2})[-/](\d{1,2})[-/](\d{1,2})(?=/|[?#.]|$)")
URL_C_RE = re.compile(r"/(20\d{2})(\d{2})(\d{2})(?=/|[?#.]|$)")
TITLE_START_RE = re.compile(
    r"^\s*(20\d{2})\s*[-年.]\s*(\d{1,2})(?:\s*[-月./]\s*(\d{1,2})\s*日?)?"
)
TITLE_END_RE = re.compile(r"(20\d{2})\s*[-年.]\s*(\d{1,2})(?:\s*月)?\s*$")


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def clean_space(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\x00", " ")).strip()


def decode_html(raw: bytes) -> str:
    match = re.search(rb"<meta[^>]+charset\s*=\s*[\"']?\s*([A-Za-z0-9._-]+)", raw[:8192], re.I)
    encs = []
    if match:
        enc = match.group(1).decode("ascii", errors="ignore").lower()
        if enc in ("gb2312", "gbk", "gb-2312"):
            enc = "gb18030"
        encs.append(enc)
    encs.extend(["utf-8", "gb18030"])
    seen = set()
    for enc in encs:
        if not enc or enc in seen:
            continue
        seen.add(enc)
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            pass
    return raw.decode("utf-8", errors="replace")


class MetaAndTitleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.metas = []
        self.title_parts = []
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            ad = {k.lower(): (v or "") for k, v in attrs}
            key = ""
            for attr in ("property", "name", "itemprop", "http-equiv"):
                if ad.get(attr, "").strip():
                    key = ad[attr].strip()
                    break
            if key.lower() in P1_KEYS:
                self.metas.append((key, ad.get("content", "")))

    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title and data:
            self.title_parts.append(data)


class BodyTextParser(HTMLParser):
    SKIP = {"script", "style", "noscript", "template"}
    BREAK = {"p", "div", "br", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip_depth += 1
        elif self.skip_depth == 0 and tag in self.BREAK:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        elif self.skip_depth == 0 and tag in self.BREAK:
            self.parts.append(" ")

    def handle_data(self, data):
        if self.skip_depth == 0 and data:
            self.parts.append(data)


def mk_date(match, source: str, priority: str, raw: str, confidence: str):
    try:
        year = int(match.group(1))
        month = int(match.group(2)) if match.lastindex and match.lastindex >= 2 and match.group(2) else None
        day = int(match.group(3)) if match.lastindex and match.lastindex >= 3 and match.group(3) else None
    except (TypeError, ValueError):
        return None
    if month is not None and not 1 <= month <= 12:
        return None
    if day is not None:
        try:
            date(year, month, day)
        except ValueError:
            return None
        value = f"{year:04d}-{month:02d}-{day:02d}"
        precision = "day"
    elif month is not None:
        value = f"{year:04d}-{month:02d}"
        precision = "month"
    else:
        value = f"{year:04d}"
        precision = "year"
    return {
        "priority": priority,
        "source": source,
        "confidence": confidence,
        "raw": clean_space(raw)[:240],
        "date": value,
        "precision": precision,
    }


def parse_flexible_date(value: str, source: str, priority: str, confidence: str):
    value = html_lib.unescape(value or "")
    match = DATE_FLEX_RE.search(value)
    if match:
        return mk_date(match, source, priority, match.group(0), confidence)
    match = DATE_COMPACT_RE.search(value)
    if match:
        return mk_date(match, source, priority, match.group(0), confidence)
    return None


def parse_url_dates(url: str):
    out = []
    for regex in (URL_D_RE, URL_C_RE):
        for match in regex.finditer(url or ""):
            item = mk_date(match, "P3:url", "P3", match.group(0), "low")
            if item:
                out.append(item)
    return out


def parse_title_dates(title: str):
    out = []
    title = clean_space(title)
    for regex, where in ((TITLE_START_RE, "start"), (TITLE_END_RE, "end")):
        match = regex.search(title)
        if not match:
            continue
        item = mk_date(match, f"P4:title_{where}", "P4", match.group(0), "low")
        if item:
            out.append(item)
    return out


def dedupe_candidates(items):
    out = []
    seen = set()
    for item in items:
        key = (item["priority"], item["source"], item["date"], item["raw"])
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def compatible(a: str, b: str) -> bool:
    n = min(len(a), len(b))
    return a[:n] == b[:n]


def extract_page(row, sample_reason: str):
    sha1 = row["sha1"]
    path = HTML_DIR / sha1[:2] / f"{sha1}.html"
    rec = {
        "sample_reason": sample_reason,
        "sha1": sha1,
        "url": row.get("url", ""),
        "manifest_title": row.get("title", ""),
        "content_path": row.get("content_path", ""),
        "html_path": str(path),
    }
    try:
        raw = path.read_bytes()
    except Exception as exc:
        rec.update({"pub_date": None, "pub_date_source": None, "confidence": None,
                    "candidates": [], "conflict": False, "read_error": f"{type(exc).__name__}: {exc}"})
        return rec

    try:
        doc = decode_html(raw)
        mp = MetaAndTitleParser()
        mp.feed(doc)
        mp.close()
        bp = BodyTextParser()
        bp.feed(doc)
        bp.close()
        body = clean_space(html_lib.unescape(" ".join(bp.parts)))
        html_title = clean_space(" ".join(mp.title_parts))
        title = html_title or clean_space(row.get("title", ""))

        candidates = []
        for raw_key, raw_value in mp.metas:
            key = raw_key.strip().lower()
            item = parse_flexible_date(raw_value, f"P1:{key}", "P1", "high")
            if item:
                candidates.append(item)

        for marker_match in re.finditer("|".join(map(re.escape, P2_MARKERS)), body):
            window = body[marker_match.end(): marker_match.end() + 60]
            date_match = DATE_D_RE.search(window)
            if date_match:
                item = mk_date(date_match, f"P2:{marker_match.group(0)}", "P2", date_match.group(0), "high")
                if item:
                    candidates.append(item)

        candidates.extend(parse_url_dates(rec["url"]))
        candidates.extend(parse_title_dates(title))
        candidates = dedupe_candidates(candidates)

        order = {p: i for i, p in enumerate(("P1", "P2", "P3", "P4"))}
        candidates.sort(key=lambda x: order[x["priority"]])
        chosen = candidates[0] if candidates else None
        conflict_pairs = []
        for i in range(len(candidates)):
            for j in range(i + 1, len(candidates)):
                if not compatible(candidates[i]["date"], candidates[j]["date"]):
                    conflict_pairs.append({
                        "a": candidates[i]["source"],
                        "a_date": candidates[i]["date"],
                        "b": candidates[j]["source"],
                        "b_date": candidates[j]["date"],
                    })
        rec.update({
            "html_title": html_title,
            "title_used": title,
            "pub_date": chosen["date"] if chosen else None,
            "pub_date_source": chosen["source"] if chosen else None,
            "confidence": chosen["confidence"] if chosen else None,
            "precision": chosen["precision"] if chosen else None,
            "candidates": candidates,
            "conflict": bool(conflict_pairs),
            "conflict_pairs": conflict_pairs[:20],
            "read_error": None,
        })
        return rec
    except Exception as exc:
        rec.update({"pub_date": None, "pub_date_source": None, "confidence": None,
                    "candidates": [], "conflict": False,
                    "read_error": f"{type(exc).__name__}: {exc}"})
        return rec


def iter_manifest():
    with open(MANIFEST, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            sha1 = (row.get("sha1") or "").strip()
            if sha1:
                yield {
                    "sha1": sha1,
                    "url": (row.get("ta_url") or "").strip(),
                    "title": (row.get("title") or "").strip(),
                    "content_path": (row.get("content_path") or "").strip(),
                }


def reservoir_manifest(count, seed, predicate, exclude):
    rng = random.Random(seed)
    selected = []
    seen = 0
    for idx, row in enumerate(iter_manifest()):
        if row["sha1"] in exclude:
            continue
        if predicate and not predicate(row):
            continue
        seen += 1
        item = (idx, row)
        if len(selected) < count:
            selected.append(item)
        else:
            j = rng.randrange(seen)
            if j < count:
                selected[j] = item
    selected.sort(key=lambda pair: pair[0])
    return [row for _, row in selected]


def reservoir_2026(count, seed, exclude):
    con = sqlite3.connect(f"file:{DOC_DB}?mode=ro", uri=True)
    try:
        cur = con.execute(
            "SELECT d.sha1,d.url,d.title FROM fts JOIN doc d ON d.doc_id=fts.rowid "
            "WHERE fts MATCH ? ORDER BY d.rowid",
            ("2026",),
        )
        rng = random.Random(seed)
        selected = []
        seen = 0
        for sha1, url, title in cur:
            if sha1 in exclude:
                continue
            seen += 1
            item = {"sha1": sha1, "url": url or "", "title": title or "", "content_path": ""}
            if len(selected) < count:
                selected.append(item)
            else:
                j = rng.randrange(seen)
                if j < count:
                    selected[j] = item
        return selected, seen
    finally:
        con.close()


def hit(rec, priority):
    return any(c["priority"] == priority for c in rec.get("candidates", []))


def wilson95(k, n, z=1.96):
    if not n:
        return [0.0, 0.0]
    phat = k / n
    denom = 1.0 + z * z / n
    center = (phat + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((phat * (1.0 - phat) + z * z / (4.0 * n)) / n) / denom
    return [max(0.0, center - half), min(1.0, center + half)]


def build_stats(records, sample_counts, pool_counts):
    total = len(records)
    read_errors = [r for r in records if r.get("read_error")]
    dated = [r for r in records if r.get("pub_date")]
    high = [r for r in dated if r.get("confidence") == "high"]
    low_only = [r for r in dated if r.get("confidence") == "low"]
    no_date = total - len(dated)
    multi = [r for r in records if len(r.get("candidates", [])) >= 2]
    conflicts = [r for r in records if r.get("conflict")]
    by_reason = {}
    for reason in ("random", "directed_year", "contains_2026"):
        subset = [r for r in records if r.get("sample_reason") == reason]
        sub_dated = [r for r in subset if r.get("pub_date")]
        sub_high = [r for r in sub_dated if r.get("confidence") == "high"]
        by_reason[reason] = {
            "n": len(subset),
            "any_date": len(sub_dated),
            "any_date_rate": len(sub_dated) / len(subset) if subset else 0.0,
            "high": len(sub_high),
            "high_rate": len(sub_high) / len(subset) if subset else 0.0,
            "no_date": len(subset) - len(sub_dated),
        }
    priority_hits = {p: sum(1 for r in records if hit(r, p)) for p in ("P1", "P2", "P3", "P4")}
    source_hits = Counter()
    for rec in records:
        for cand in rec.get("candidates", []):
            source_hits[cand["source"]] += 1
    years = Counter(int(r["pub_date"][:4]) for r in dated if r.get("pub_date"))
    high_years = Counter(int(r["pub_date"][:4]) for r in high)

    latest_record = None
    latest_candidate = None
    for rec in records:
        for cand in rec.get("candidates", []):
            if latest_candidate is None or cand["date"] > latest_candidate["date"]:
                latest_candidate = cand
                latest_record = rec
    pre2020 = sum(1 for r in dated if int(r["pub_date"][:4]) < 2020)
    high_rate = len(high) / total if total else 0.0
    random_high_rate = by_reason["random"]["high_rate"]
    borderline = (high_rate >= 0.50 and random_high_rate < 0.50) or abs(high_rate - 0.50) < 0.02

    if high_rate >= 0.50:
        decision = {
            "code": "full_backfill_feasible",
            "text": "high 覆盖率 ≥50%：全量发布时间回填可行",
        }
    elif high_rate >= 0.20:
        decision = {
            "code": "high_subset_only",
            "text": "high 覆盖率 20%–50%：只对 high 子集做时间过滤",
        }
    else:
        decision = {
            "code": "time_filter_infeasible",
            "text": "high 覆盖率 <20%：时间过滤不可行，退到 URL/标题年份 + 前端提示",
        }
    if decision["code"] == "full_backfill_feasible" and borderline:
        decision["text"] = "high 覆盖率 ≥50%：全量发布时间回填名义过门；随机组 <50%，按边界通过处理"

    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "seed": SEED,
        "samples_total": total,
        "sample_counts": sample_counts,
        "pool_counts": pool_counts,
        "processed": total,
        "read_failures": len(read_errors),
        "read_failure_samples": read_errors[:20],
        "coverage": {
            "any_date": len(dated),
            "any_date_rate": len(dated) / total if total else 0.0,
            "high": len(high),
            "high_rate_all": high_rate,
            "high_rate_dated": len(high) / len(dated) if dated else 0.0,
            "high_wilson95": wilson95(len(high), total),
            "low_only": len(low_only),
            "low_only_rate_all": len(low_only) / total if total else 0.0,
            "no_date": no_date,
            "no_date_rate": no_date / total if total else 0.0,
        },
        "by_sample_reason": by_reason,
        "priority_hits": priority_hits,
        "priority_rates": {p: n / total if total else 0.0 for p, n in priority_hits.items()},
        "source_hits": dict(sorted(source_hits.items())),
        "year_distribution": {str(k): v for k, v in sorted(years.items())},
        "high_year_distribution": {str(k): v for k, v in sorted(high_years.items())},
        "conflict": {
            "count": len(conflicts),
            "rate_all": len(conflicts) / total if total else 0.0,
            "multi_source_pages": len(multi),
            "rate_multi_source": len(conflicts) / len(multi) if multi else 0.0,
        },
        "pre_2020": {
            "count": pre2020,
            "rate_dated": pre2020 / len(dated) if dated else 0.0,
        },
        "latest": None if latest_candidate is None else {
            "date": latest_candidate["date"],
            "sha1": latest_record["sha1"],
            "url": latest_record["url"],
            "source": latest_candidate["source"],
            "raw": latest_candidate["raw"],
            "sample_reason": latest_record["sample_reason"],
        },
        "decision": {
            **decision,
            "borderline": borderline,
            "random_only_high_rate": random_high_rate,
        },
    }


def pct(n, d):
    return (100.0 * n / d) if d else 0.0


def make_report(stats):
    c = stats["coverage"]
    pr = stats["priority_hits"]
    by_reason = stats["by_sample_reason"]
    years = stats["year_distribution"]
    year_bits = "；".join(f"{y}={n}" for y, n in list(years.items())[-8:]) or "无"
    latest = stats["latest"]
    latest_line = "无"
    if latest:
        latest_line = f"{latest['date']} | {latest['url']} | {latest['source']}"
    lines = [
        "# H0 发布时间元数据可行性抽样",
        f"- 结论：{stats['decision']['text']}。",
        f"- 样本：{stats['samples_total']:,}（random={stats['sample_counts']['random']:,} / directed_year={stats['sample_counts']['directed_year']:,} / contains_2026={stats['sample_counts']['contains_2026']:,}）；逐页结果 {stats['processed']:,}，读取失败 {stats['read_failures']}。",
        f"- 覆盖率：有日期 {c['any_date']:,}/{stats['samples_total']:,}（{pct(c['any_date'], stats['samples_total']):.2f}%）；high {c['high']:,}（{pct(c['high'], stats['samples_total']):.2f}%，Wilson95 {c['high_wilson95'][0]*100:.2f}%–{c['high_wilson95'][1]*100:.2f}%）；low-only {c['low_only']:,}（{pct(c['low_only'], stats['samples_total']):.2f}%）；no_date {c['no_date']:,}（{pct(c['no_date'], stats['samples_total']):.2f}%）。",
        f"- 分层敏感性：random high {by_reason['random']['high']:,}/{by_reason['random']['n']:,}（{pct(by_reason['random']['high'], by_reason['random']['n']):.2f}%）；directed high {pct(by_reason['directed_year']['high'], by_reason['directed_year']['n']):.2f}%；contains_2026 high {pct(by_reason['contains_2026']['high'], by_reason['contains_2026']['n']):.2f}%。",
        f"- 优先级命中：P1={pr['P1']:,}；P2={pr['P2']:,}；P3={pr['P3']:,}；P4={pr['P4']:,}。",
        f"- 年份尾部：{year_bits}；完整分布见 h0_stats.json。",
        f"- 最新日期：{latest_line}。",
        f"- 2020 前：{stats['pre_2020']['count']:,}/{c['any_date']:,}（{pct(stats['pre_2020']['count'], c['any_date']):.2f}%）。",
        f"- conflict：{stats['conflict']['count']:,}/{stats['samples_total']:,}（{pct(stats['conflict']['count'], stats['samples_total']):.2f}%）；多来源页 {stats['conflict']['multi_source_pages']:,}，冲突率 {pct(stats['conflict']['count'], stats['conflict']['multi_source_pages']):.2f}%。",
        f"- 决策门：{stats['decision']['code']}；borderline={str(stats['decision']['borderline']).lower()}。",
        "- 完整性：未改 doc/para/JSONL，只读取 2,300 个单页 HTML。",
        "- 重跑：`~/search3_venv/bin/python ~/search3_work/rag/h0/h0_probe.py`",
    ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    random_rows = reservoir_manifest(N_RANDOM, SEED, None, set())
    exclude = {r["sha1"] for r in random_rows}
    year_pred = lambda r: bool(re.search(r"20\d{2}", (r["url"] or "") + " " + (r["title"] or "")))
    directed_rows = reservoir_manifest(N_DIRECTED, SEED + 1, year_pred, exclude)
    exclude.update(r["sha1"] for r in directed_rows)
    rows_2026, pool_2026 = reservoir_2026(N_2026, SEED + 2, exclude)

    pools = {
        "random_pool": 544615,
        "directed_pool": sum(1 for r in iter_manifest() if re.search(r"20\d{2}", (r["url"] or "") + " " + (r["title"] or ""))),
        "contains_2026_pool": pool_2026,
    }
    if len(random_rows) != N_RANDOM or len(directed_rows) != N_DIRECTED or len(rows_2026) != N_2026:
        raise SystemExit(
            f"sample shortage: random={len(random_rows)} directed={len(directed_rows)} "
            f"contains_2026={len(rows_2026)}"
        )

    records = []
    for reason, rows in (
        ("random", random_rows),
        ("directed_year", directed_rows),
        ("contains_2026", rows_2026),
    ):
        for i, row in enumerate(rows, 1):
            records.append(extract_page(row, reason))
            if i % 250 == 0:
                print(f"progress {reason}: {i}/{len(rows)}", flush=True)

    stats = build_stats(records, {
        "random": len(random_rows),
        "directed_year": len(directed_rows),
        "contains_2026": len(rows_2026),
    }, pools)
    stats["elapsed_sec"] = round(time.time() - t0, 3)

    jsonl = "".join(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n" for rec in records)
    atomic_write(out / "h0_samples.jsonl", jsonl)
    atomic_write(out / "h0_stats.json", json.dumps(stats, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    atomic_write(out / "h0_report.md", make_report(stats))
    atomic_write(out / "h0_probe.py", Path(__file__).read_text(encoding="utf-8"))

    c = stats["coverage"]
    print("H0 COMPLETE")
    print(f"samples={stats['samples_total']} processed={stats['processed']} read_failures={stats['read_failures']}")
    print(f"any_date={c['any_date']} ({pct(c['any_date'], stats['samples_total']):.2f}%)")
    print(f"high={c['high']} ({pct(c['high'], stats['samples_total']):.2f}%) low_only={c['low_only']} no_date={c['no_date']}")
    print(f"P1={stats['priority_hits']['P1']} P2={stats['priority_hits']['P2']} P3={stats['priority_hits']['P3']} P4={stats['priority_hits']['P4']}")
    if stats["latest"]:
        print(f"latest={stats['latest']['date']} {stats['latest']['url']}")
    print(f"conflict={stats['conflict']['count']} ({pct(stats['conflict']['count'], stats['samples_total']):.2f}%)")
    print(f"decision={stats['decision']['code']}")
    print(f"elapsed={stats['elapsed_sec']}s out={out}")


if __name__ == "__main__":
    main()
