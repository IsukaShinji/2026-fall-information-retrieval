#!/usr/bin/env python3
"""H1.2: reselect publication dates from date_sidecar_v1 candidates_json.

Read-only on date_sidecar_v1; never reads HTML; writes date_sidecar_v2.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

HOME = Path.home()
WORK = HOME / "search3_work"
SIDECAR_V1 = WORK / "date_sidecar_v1/date.sqlite"
MANIFEST = WORK / "manifest_full_544615.csv"
DEFAULT_OUT = WORK / "date_sidecar_v2"
H06_DIR = WORK / "rag/h0_6"
CUTOFF = "2026-10-23"
AS_OF = "2026-11-22"
EXTRACTOR_VERSION = "h1_2"

JOURNAL_HOST_TOKENS = ("jjll", "xuebao", "faxuejia", "qsyj", "cjjc", "jxyyj")
PRIORITY_RANK = {"P1": 0, "P2": 1, "P6": 2, "P7": 3, "P5": 4, "P8": 5, "P4": 6, "P3": 7}
EXCLUDE_SOURCES = {"P6:attr=starttime"}
MEDIUM_SOURCES = {
    "P6:attr=updatetime1",
    "P6:attr=dates",
    "P6:attr=ydate",
    "P6:attr=timebox",
    "P6:attr=msodate",
    "P6:attr=publicationcontent",
    "P6:attr=pubs",
}
LONGTAIL_REVIEW = {
    "P6:attr=pubtime": {"count": 4, "decision": "keep_high", "evidence": "新闻页显式时间 2026.10.21 / 2018-12-19 11:13"},
    "P6:attr=publishdate": {"count": 2, "decision": "keep_high", "evidence": "2021/04/26 栏目页显式发布日期"},
    "P6:attr=newstime": {"count": 4, "decision": "keep_high", "evidence": "news 站 2026年06月02日 等显式新闻时间"},
    "P6:attr=conttime": {"count": 1, "decision": "keep_high", "evidence": "上下文为“发表日期：2017-06-07”"},
    "P6:attr=paperdate": {"count": 1, "decision": "keep_high", "evidence": "校报“2024年7月4日第7版”版面日期"},
    "P6:attr=dates": {"count": 2, "decision": "downgrade_medium", "evidence": "仅裸日期，无发布/事件语义"},
    "P6:attr=ydate": {"count": 1, "decision": "downgrade_medium", "evidence": "“16 2020.09”疑似期号+月份，精度仅月"},
    "P6:attr=timebox": {"count": 1, "decision": "downgrade_medium", "evidence": "长正文中的时间块，无法定性"},
    "P6:attr=msodate": {"count": 4, "decision": "downgrade_medium", "evidence": "Word 生成的 msodate，可能是文档创建/保存日"},
    "P6:attr=publicationcontent": {"count": 2, "decision": "downgrade_medium", "evidence": "论文列表中的年份，非页面发布时间"},
    "P6:attr=pubs": {"count": 5, "decision": "downgrade_medium", "evidence": "个人主页论文引用年份，非页面发布时间"},
    "P6:attr=starttime": {"count": 5, "decision": "exclude", "evidence": "活动开始时间 09:30/14:30"},
}

sys.path.insert(0, str(H06_DIR))
import h0_6_probe as h06  # noqa: E402


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path, obj):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def atomic_text(path, text):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def ro_connect(path):
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.OperationalError as exc:
        if "locked" in str(exc).lower():
            raise SystemExit(f"database is locked: {path}")
        raise


def compatible(a, b):
    n = min(len(a), len(b))
    return a[:n] == b[:n]


def host_class(url):
    if not url:
        return "other"
    if re.search(r"/Y(?:20\d{2})/", url):
        return "journal"
    host = urlparse(url).hostname or ""
    if any(token in host for token in JOURNAL_HOST_TOKENS):
        return "journal"
    return "news"


def issue_year(url):
    found = re.search(r"/Y((?:19|20)\d{2})/", url or "")
    return found.group(1) if found else None


def dirty_url_year(url):
    years = [int(x) for x in re.findall(r"20\d{2}", url or "")]
    return max(years) if years else None


def clean_url_year(url):
    url = url or ""
    years = []
    for match in re.finditer(r"/Y((?:19|20)\d{2})/", url):
        years.append(int(match.group(1)))
    path = urlparse(url).path
    for segment in path.split("/"):
        if re.fullmatch(r"(?:19|20)\d{2}", segment):
            years.append(int(segment))
    for match in re.finditer(r"/((?:19|20)\d{2})[-_/](\d{1,2})[-_/](\d{1,2})", path):
        years.append(int(match.group(1)))
    for match in re.finditer(r"/((?:19|20)\d{6})(?:/|$)", path):
        years.append(int(match.group(1)[:4]))
    years = [year for year in years if 1995 <= year <= 2026]
    return max(years) if years else None


def selected_conf(candidate):
    conf = candidate.get("confidence")
    if candidate.get("source") in MEDIUM_SOURCES and conf in ("high", "medium"):
        return "medium"
    return conf


def earliest(cands):
    return min(cands, key=lambda c: (c.get("date", ""), PRIORITY_RANK.get(c.get("priority"), 99), c.get("source", "")))


def result(pub_date, confidence, source, rule):
    return {"pub_date": pub_date, "confidence": confidence, "source": source, "rule": rule}


def select(cands, url_year, hclass):
    """Return selection dict; pub_date may be None when no trustworthy date exists."""
    usable = [c for c in cands if c.get("date") and c.get("source") not in EXCLUDE_SOURCES]
    if not usable:
        return result(None, None, None, "no_candidate")

    p1 = [c for c in usable if c.get("priority") == "P1"]
    p2 = [c for c in usable if c.get("priority") == "P2"]

    if hclass == "journal" and url_year:
        if p1:
            hits = [c for c in p1 if c["date"][:4] == url_year]
            if hits:
                chosen = earliest(hits)
                return result(chosen["date"], selected_conf(chosen), chosen["source"], "p1_url_consensus")
            base = earliest(p1)
            if len(base["date"]) >= 7:
                constructed = url_year + base["date"][4:]
                return result(constructed, "medium", base["source"], "p1_url_year_corrected")
            alt = [c for c in usable if c.get("priority") != "P2" and c["date"][:4] == url_year]
            if alt:
                chosen = earliest(alt)
                return result(chosen["date"], "medium", chosen["source"], "p1_url_year_alt")
            return result(base["date"], "medium", base["source"], "p1_url_mismatch_suspect")

        p2_hits = [c for c in p2 if abs(int(c["date"][:4]) - int(url_year)) <= 1]
        if p2_hits:
            chosen = earliest(p2_hits)
            return result(chosen["date"], "medium", chosen["source"], "p2_journal_url_year")
        alt = [c for c in usable if c.get("priority") != "P2" and c["date"][:4] == url_year]
        if alt:
            chosen = earliest(alt)
            return result(chosen["date"], "medium", chosen["source"], "journal_url_year_alt")
        if p2:
            # R3 guard: a journal P2 whose year contradicts the issue year is a migration date.
            return result(None, None, None, "r3_p2_conflict_none")
        non_p2 = [c for c in usable if c.get("priority") != "P2"]
        if non_p2:
            chosen = min(non_p2, key=lambda c: (PRIORITY_RANK.get(c.get("priority"), 99), c.get("date", "")))
            return result(chosen["date"], selected_conf(chosen), chosen["source"], "journal_nonp2_fallback")
        return result(None, None, None, "journal_no_candidate")

    if hclass == "journal":
        if p1:
            chosen = earliest(p1)
            return result(chosen["date"], selected_conf(chosen), chosen["source"], "journal_p1_no_url_year")
        if p2:
            chosen = earliest(p2)
            return result(chosen["date"], "medium", chosen["source"], "p2_journal_fallback")

    chosen = min(
        usable,
        key=lambda c: (PRIORITY_RANK.get(c.get("priority"), 99), c.get("date", ""), c.get("source", "")),
    )
    return result(chosen["date"], selected_conf(chosen), chosen["source"], "priority")


def load_manifest():
    url_by_sha = {}
    title_by_sha = {}
    date_pages = []
    manifest_rows = 0
    with open(MANIFEST, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            manifest_rows += 1
            sha1 = (row.get("sha1") or "").strip()
            if not sha1:
                continue
            url = (row.get("ta_url") or "").strip()
            title = (row.get("title") or "").strip()
            url_by_sha[sha1] = url
            title_by_sha[sha1] = title
            url_dates = [x for x in (h06.parse_match(m) for m in h06.TITLE_URL_RE.finditer(url)) if x]
            title_dates = [x for x in (h06.parse_match(m) for m in h06.TITLE_URL_RE.finditer(title)) if x]
            if not url_dates and not title_dates:
                continue
            date_pages.append({
                "sha1": sha1,
                "url": url,
                "host": urlparse(url).hostname or "",
                "dirty_year": dirty_url_year(url),
                "clean_year": clean_url_year(url),
            })
    return manifest_rows, url_by_sha, title_by_sha, date_pages


def rate(k, n):
    return (k / n) if n else None


def wilson95(k, n):
    if not n:
        return None
    z = 1.959963984540054
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return [round(max(0.0, centre - half), 6), round(min(1.0, centre + half), 6)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--batch-size", type=int, default=10000)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    db_path = out / "date.sqlite"
    if db_path.exists() and not args.dry_run:
        raise SystemExit(f"refusing to overwrite existing {db_path}")

    v1_hash = sha256_file(SIDECAR_V1)
    manifest_rows, url_by_sha, title_by_sha, date_pages = load_manifest()

    source = ro_connect(SIDECAR_V1)

    conn = None
    if not args.dry_run:
        conn = sqlite3.connect(Path(str(db_path) + ".tmp"))
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=-65536")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute(
            "CREATE TABLE date("
            "sha1 TEXT PRIMARY KEY, pub_date TEXT, confidence TEXT, source TEXT, conflict INT, "
            "validity TEXT, host_class TEXT, rule TEXT, candidates_json TEXT, extractor_version TEXT)"
        )
        conn.commit()

    started = time.time()
    stats = {
        "rows": 0,
        "candidate_high": 0,
        "selected_conf": Counter(),
        "host_class": Counter(),
        "host_dated": Counter(),
        "rule": Counter(),
        "selected_source": Counter(),
        "validity": Counter(),
        "years": Counter(),
        "dated": 0,
        "pre_2020": 0,
        "conflict": 0,
        "r3_blocked": 0,
        "p1_mismatch": 0,
        "journal_samples": [],
        "p1_mismatch_samples": [],
        "r3_blocked_samples": [],
        "full_b": {
            "v1": {"url_year_pages": 0, "comparable": 0, "mismatch": 0, "mismatch_hosts": Counter()},
            "v2": {"url_year_pages": 0, "comparable": 0, "mismatch": 0, "mismatch_hosts": Counter()},
        },
        "future_by_host": Counter(),
    }
    selected = {}
    buffer = []
    processed = 0

    query = "SELECT sha1,pub_date,confidence,source,conflict,candidates_json FROM date"
    cursor = source.execute(query)
    for sha1, v1_date, v1_conf, v1_source, v1_conflict, candidates_json in cursor:
        if args.limit and processed >= args.limit:
            break
        processed += 1
        url = url_by_sha.get(sha1, "")
        hclass = host_class(url)
        url_year = issue_year(url)
        clean_year = clean_url_year(url)
        try:
            cands = json.loads(candidates_json) if candidates_json else []
        except Exception:
            cands = []

        conflict = False
        for i in range(len(cands)):
            a = cands[i].get("date")
            if not a:
                continue
            for j in range(i + 1, len(cands)):
                b = cands[j].get("date")
                if b and not compatible(a, b):
                    conflict = True
                    break
            if conflict:
                break

        choice = select(cands, url_year, hclass)
        pub_date = choice["pub_date"]
        validity = "none" if not pub_date else ("valid" if pub_date <= CUTOFF else "suspect_future")

        if clean_year is not None:
            host_name = urlparse(url).hostname or ""
            for key, value in (("v1", v1_date), ("v2", pub_date)):
                bucket = stats["full_b"][key]
                bucket["url_year_pages"] += 1
                if value:
                    bucket["comparable"] += 1
                    if value[:4] != str(clean_year):
                        bucket["mismatch"] += 1
                        bucket["mismatch_hosts"][host_name] += 1
        if pub_date and pub_date > CUTOFF:
            stats["future_by_host"][hclass] += 1

        stats["rows"] += 1
        stats["host_class"][hclass] += 1
        stats["rule"][choice["rule"]] += 1
        stats["selected_conf"][choice["confidence"] or "none"] += 1
        stats["validity"][validity] += 1
        stats["conflict"] += int(conflict)
        if choice["source"]:
            stats["selected_source"][choice["source"]] += 1
        if any(c.get("confidence") == "high" for c in cands):
            stats["candidate_high"] += 1
        if pub_date:
            stats["dated"] += 1
            stats["years"][pub_date[:4]] += 1
            stats["host_dated"][hclass] += 1
            if pub_date[:4].isdigit() and int(pub_date[:4]) < 2020:
                stats["pre_2020"] += 1
        if choice["rule"] == "r3_p2_conflict_none":
            stats["r3_blocked"] += 1
            if len(stats["r3_blocked_samples"]) < 10:
                stats["r3_blocked_samples"].append({
                    "sha1": sha1,
                    "url": url,
                    "issue_year": url_year,
                    "p2_dates": [c.get("date") for c in cands if c.get("priority") == "P2"],
                })
        if choice["rule"] == "p1_url_mismatch_suspect":
            stats["p1_mismatch"] += 1
            if len(stats["p1_mismatch_samples"]) < 20:
                stats["p1_mismatch_samples"].append({
                    "sha1": sha1,
                    "url": url,
                    "issue_year": url_year,
                    "p1_dates": [c.get("date") for c in cands if c.get("priority") == "P1"],
                    "selected": pub_date,
                })
        if (
            hclass == "journal"
            and choice["rule"] == "p1_url_consensus"
            and len(stats["journal_samples"]) < 15
        ):
            p1_dates = [c.get("date") for c in cands if c.get("priority") == "P1"]
            stats["journal_samples"].append({
                "sha1": sha1,
                "url": url,
                "issue_year": url_year,
                "p1_dates": p1_dates,
                "selected": pub_date,
                "confidence": choice["confidence"],
            })

        selected[sha1] = {
            "pub_date": pub_date,
            "confidence": choice["confidence"],
            "source": choice["source"],
            "validity": validity,
            "host_class": hclass,
            "rule": choice["rule"],
        }

        if not args.dry_run:
            buffer.append((
                sha1, pub_date, choice["confidence"], choice["source"], 1 if conflict else 0,
                validity, hclass, choice["rule"], candidates_json, EXTRACTOR_VERSION,
            ))
            if len(buffer) >= args.batch_size:
                conn.executemany(
                    "INSERT INTO date(sha1,pub_date,confidence,source,conflict,validity,host_class,rule,candidates_json,extractor_version) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?)",
                    buffer,
                )
                conn.commit()
                buffer.clear()
        if processed % 50000 == 0:
            elapsed = time.time() - started
            print(f"progress processed={processed:,} docs/s={processed/elapsed:.1f}", flush=True)

    source.close()

    if args.dry_run:
        print(json.dumps({
            "rows": stats["rows"],
            "rule": dict(stats["rule"]),
            "selected_conf": dict(stats["selected_conf"]),
            "dated": stats["dated"],
            "pre_2020": stats["pre_2020"],
            "r3_blocked": stats["r3_blocked"],
        }, ensure_ascii=False, indent=2))
        return

    if buffer:
        conn.executemany(
            "INSERT INTO date(sha1,pub_date,confidence,source,conflict,validity,host_class,rule,candidates_json,extractor_version) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            buffer,
        )
        conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("PRAGMA journal_mode=DELETE")
    quick_check = conn.execute("PRAGMA quick_check").fetchone()[0]
    row_count = conn.execute("SELECT count(*) FROM date").fetchone()[0]
    conn.close()
    if row_count != stats["rows"]:
        raise SystemExit(f"row count mismatch: db={row_count} processed={stats['rows']}")
    if quick_check != "ok":
        raise SystemExit(f"quick_check failed: {quick_check}")
    os.replace(Path(str(db_path) + ".tmp"), db_path)

    v1_hash_after = sha256_file(SIDECAR_V1)

    # B: same 10,187-page denominator as H1.1, plus a URL-year extractor that ignores hex IDs.
    b = {
        "date_pages": len(date_pages),
        "dirty": {"url_year_pages": 0, "comparable": 0, "mismatch": 0, "mismatch_hosts": Counter()},
        "clean": {"url_year_pages": 0, "comparable": 0, "mismatch": 0, "mismatch_hosts": Counter()},
    }
    for page in date_pages:
        rec = selected.get(page["sha1"])
        pub = rec["pub_date"] if rec else None
        for key in ("dirty", "clean"):
            year = page["dirty_year"] if key == "dirty" else page["clean_year"]
            if year is None:
                continue
            b[key]["url_year_pages"] += 1
            if pub:
                b[key]["comparable"] += 1
                if pub[:4] != str(year):
                    b[key]["mismatch"] += 1
                    b[key]["mismatch_hosts"][page["host"]] += 1

    host_shas = {}
    for sha1, url in url_by_sha.items():
        host = urlparse(url).hostname
        host_shas.setdefault(host, []).append(sha1)

    def host_stats(hostname):
        shas = host_shas.get(hostname, [])
        dates = [selected[s]["pub_date"] for s in shas if s in selected and selected[s]["pub_date"]]
        url_years = Counter()
        comparable = 0
        mismatch = 0
        for s in shas:
            rec = selected.get(s)
            year = clean_url_year(url_by_sha.get(s, ""))
            if year is None:
                continue
            url_years[str(year)] += 1
            if rec and rec["pub_date"]:
                comparable += 1
                if rec["pub_date"][:4] != str(year):
                    mismatch += 1
        return {
            "manifest_total": len(shas),
            "selected_nonnull": len(dates),
            "selected_min": min(dates) if dates else None,
            "selected_max": max(dates) if dates else None,
            "clean_comparable": comparable,
            "clean_mismatch": mismatch,
            "clean_mismatch_rate": rate(mismatch, comparable),
            "clean_url_years": dict(sorted(url_years.items())),
        }

    cjjc = host_stats("cjjc.ruc.edu.cn")
    libproxy = host_stats("libproxy.ruc.edu.cn")

    # v1's 8 cjjc P1:dc.date 2027 rows, traced by sha.
    v1_cjjc_2027 = []
    v1 = ro_connect(SIDECAR_V1)
    for sha1, pub_date, confidence, src in v1.execute(
        "SELECT sha1,pub_date,confidence,source FROM date WHERE pub_date > ?", (AS_OF,)
    ):
        if "cjjc.ruc.edu.cn" in url_by_sha.get(sha1, ""):
            rec = selected.get(sha1, {})
            v1_cjjc_2027.append({
                "sha1": sha1,
                "url": url_by_sha.get(sha1, ""),
                "v1_pub_date": pub_date,
                "v1_source": src,
                "v2_pub_date": rec.get("pub_date"),
                "v2_rule": rec.get("rule"),
                "v2_validity": rec.get("validity"),
            })
    v1.close()

    future_rows = [
        {"sha1": s, "url": url_by_sha.get(s, ""), "pub_date": r["pub_date"], "rule": r["rule"], "validity": r["validity"]}
        for s, r in selected.items()
        if r["pub_date"] and r["pub_date"] > CUTOFF
    ]

    elapsed = time.time() - started
    db_bytes = db_path.stat().st_size
    stats_out = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sidecar_v1": str(SIDECAR_V1),
        "sidecar_v1_sha256_before": v1_hash,
        "sidecar_v1_sha256_after": v1_hash_after,
        "sidecar_v1_unchanged": v1_hash == v1_hash_after,
        "manifest": str(MANIFEST),
        "manifest_rows": manifest_rows,
        "rows": row_count,
        "quick_check": quick_check,
        "cutoff": CUTOFF,
        "as_of": AS_OF,
        "extractor_version": EXTRACTOR_VERSION,
        "candidate_high": stats["candidate_high"],
        "candidate_high_rate": rate(stats["candidate_high"], row_count),
        "candidate_high_wilson95": wilson95(stats["candidate_high"], row_count),
        "selected_conf": dict(stats["selected_conf"]),
        "selected_high_rate": rate(stats["selected_conf"]["high"], row_count),
        "host_class": dict(stats["host_class"]),
        "host_dated": dict(stats["host_dated"]),
        "rule_counts": dict(stats["rule"]),
        "selected_source_counts": dict(stats["selected_source"]),
        "dated": stats["dated"],
        "no_date": row_count - stats["dated"],
        "pre_2020": stats["pre_2020"],
        "pre_2020_rate_dated": rate(stats["pre_2020"], stats["dated"]),
        "year_distribution": dict(sorted(stats["years"].items())),
        "validity": dict(stats["validity"]),
        "conflict": stats["conflict"],
        "conflict_rate": rate(stats["conflict"], row_count),
        "r3_p2_conflict_blocked": stats["r3_blocked"],
        "r3_p2_conflict_samples": stats["r3_blocked_samples"],
        "p1_url_mismatch": stats["p1_mismatch"],
        "p1_url_mismatch_samples": stats["p1_mismatch_samples"],
        "journal_samples": stats["journal_samples"],
        "b_date_pages": b,
        "b_full_corpus": {
            "v1": {
                "url_year_pages": stats["full_b"]["v1"]["url_year_pages"],
                "comparable": stats["full_b"]["v1"]["comparable"],
                "mismatch": stats["full_b"]["v1"]["mismatch"],
                "mismatch_rate": rate(stats["full_b"]["v1"]["mismatch"], stats["full_b"]["v1"]["comparable"]),
                "top_mismatch_hosts": dict(stats["full_b"]["v1"]["mismatch_hosts"].most_common(10)),
            },
            "v2": {
                "url_year_pages": stats["full_b"]["v2"]["url_year_pages"],
                "comparable": stats["full_b"]["v2"]["comparable"],
                "mismatch": stats["full_b"]["v2"]["mismatch"],
                "mismatch_rate": rate(stats["full_b"]["v2"]["mismatch"], stats["full_b"]["v2"]["comparable"]),
                "top_mismatch_hosts": dict(stats["full_b"]["v2"]["mismatch_hosts"].most_common(10)),
            },
        },
        "future_by_host": dict(stats["future_by_host"]),
        "cjjc": cjjc,
        "cjjc_v1_2027_rows": v1_cjjc_2027,
        "libproxy": libproxy,
        "future_after_cutoff": {"count": len(future_rows), "rows": future_rows[:30]},
        "longtail_review": LONGTAIL_REVIEW,
        "page_class_note": "v1 未逐行保存 page_class；v2 不伪造该列。H2 的 content_page 谓词应在检索候选（top-50/查询）上按需分类，不重扫全量 HTML。",
        "elapsed_sec": elapsed,
        "docs_per_s": rate(row_count, elapsed),
        "db_bytes": db_bytes,
        "db_sha256": sha256_file(db_path),
    }
    atomic_json(out / "h1_2_stats.json", stats_out)
    atomic_text(out / "h1_2_report.md", make_report(stats_out))
    shutil.copy2(Path(__file__), out / "h1_2_build.py")
    print(json.dumps({
        "rows": row_count,
        "quick_check": quick_check,
        "candidate_high_rate": stats_out["candidate_high_rate"],
        "selected_high_rate": stats_out["selected_high_rate"],
        "dated": stats_out["dated"],
        "pre_2020_rate_dated": stats_out["pre_2020_rate_dated"],
        "rules": stats_out["rule_counts"],
        "b_dirty": rate(b["dirty"]["mismatch"], b["dirty"]["comparable"]),
        "b_clean": rate(b["clean"]["mismatch"], b["clean"]["comparable"]),
        "cjjc_clean_mismatch": cjjc["clean_mismatch_rate"],
        "elapsed_sec": round(elapsed, 1),
    }, ensure_ascii=False))


def pct(k, n):
    return f"{100 * k / n:.2f}%" if n else "n/a"


def make_report(s):
    b = s["b_date_pages"]
    rules = s["rule_counts"]
    return "\n".join([
        "# H1.2 发布时间重选（date_sidecar_v2）",
        f"- 结论：{s['rows']:,} 行；quick_check={s['quick_check']}；v1 未改={s['sidecar_v1_unchanged']}；候选级 high {s['candidate_high']:,}/{s['rows']:,}（{pct(s['candidate_high'], s['rows'])}）；选中 high {pct(s['selected_conf'].get('high', 0), s['rows'])}。",
        f"- 日期：已选 {s['dated']:,}；none {s['no_date']:,}；2020 前 {s['pre_2020']:,}/{s['dated']:,}（{pct(s['pre_2020'], s['dated'])}）；validity valid {s['validity'].get('valid', 0):,} / suspect_future {s['validity'].get('suspect_future', 0):,} / none {s['validity'].get('none', 0):,}。",
        f"- 规则：p1_url_consensus {rules.get('p1_url_consensus', 0):,}；p1_url_year_corrected {rules.get('p1_url_year_corrected', 0):,}；p1_url_mismatch_suspect {rules.get('p1_url_mismatch_suspect', 0):,}；p2_journal_url_year {rules.get('p2_journal_url_year', 0):,}；journal_url_year_alt {rules.get('journal_url_year_alt', 0):,}；r3_p2_conflict_none {rules.get('r3_p2_conflict_none', 0):,}；p2_journal_fallback {rules.get('p2_journal_fallback', 0):,}；priority {rules.get('priority', 0):,}。",
        f"- B（H1.1 同分母 {b['date_pages']:,} 页）：脏 URL 年口径 {b['dirty']['mismatch']:,}/{b['dirty']['comparable']:,}（{pct(b['dirty']['mismatch'], b['dirty']['comparable'])}，v1 22.83%）；净口径 {b['clean']['mismatch']:,}/{b['clean']['comparable']:,}（{pct(b['clean']['mismatch'], b['clean']['comparable'])}，v1 同为 1.63%）。22.83% 是 40 位 sha/文件名里的 20xx 假年份，不是选中日期错。",
        f"- B 全库净口径：v1 {s['b_full_corpus']['v1']['mismatch']:,}/{s['b_full_corpus']['v1']['comparable']:,}（{pct(s['b_full_corpus']['v1']['mismatch'], s['b_full_corpus']['v1']['comparable'])}）→ v2 {s['b_full_corpus']['v2']['mismatch']:,}/{s['b_full_corpus']['v2']['comparable']:,}（{pct(s['b_full_corpus']['v2']['mismatch'], s['b_full_corpus']['v2']['comparable'])}）；改善来自 journal 迁移日拦截。",
        f"- cjjc：manifest {s['cjjc']['manifest_total']:,}；选中 {s['cjjc']['selected_nonnull']:,}，范围 {s['cjjc']['selected_min']}–{s['cjjc']['selected_max']}；净口径不一致 {s['cjjc']['clean_mismatch']}/{s['cjjc']['clean_comparable']}（{pct(s['cjjc']['clean_mismatch'], s['cjjc']['clean_comparable'])}）；v1 的 8 条 2027 已按 URL 年重选，见 stats。",
        f"- libproxy：manifest {s['libproxy']['manifest_total']:,}；选中 {s['libproxy']['selected_nonnull']:,}；净口径不一致 {s['libproxy']['clean_mismatch']}/{s['libproxy']['clean_comparable']}。",
        f"- 冲突：{s['conflict']:,}/{s['rows']:,}（{pct(s['conflict'], s['rows'])}，与 v1 同候选集口径）；晚于抓取截止 {s['future_after_cutoff']['count']:,} 条保留 suspect_future。",
        f"- 长尾 P6：32 页逐条看 candidates_json 上下文；pubtime/publishdate/newstime/conttime/paperdate 保持 high，dates/ydate/timebox/msodate/publicationcontent/pubs 降 medium，starttime 排除。",
        f"- R3 守卫：journal 无 P1 且 P2 年与卷期年冲突时不用 P2（否则把 1995 年文章标成 2012 迁移日），拦下 {s['r3_p2_conflict_blocked']:,} 条。",
        f"- page_class：v1 未逐行存，v2 不伪造；H2 的 content_page 谓词应在检索候选上按需分类。",
        f"- 运行：{s['elapsed_sec']:.1f}s；{s['docs_per_s']:.1f} docs/s；DB {s['db_bytes']:,} B；sha256 {s['db_sha256'][:16]}…。",
        f"- 文件：`h1_2_stats.json`、`h1_2_report.md`、`h1_2_build.py`、`date.sqlite`。",
        f"- 重跑：`~/search3_venv/bin/python ~/search3_work/date_sidecar_v2/h1_2_build.py`",
    ]) + "\n"


if __name__ == "__main__":
    main()
