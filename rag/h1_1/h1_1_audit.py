#!/usr/bin/env python3
"""H1.1: audit the date sidecar without reading HTML or rebuilding it."""
import argparse
import csv
import json
import os
import random
import re
import shutil
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

HOME = Path.home()
WORK = HOME / "search3_work"
SIDECAR = WORK / "date_sidecar_v1/date.sqlite"
MANIFEST = WORK / "manifest_full_544615.csv"
DEFAULT_OUT = WORK / "rag/h1_1"
H06_DIR = WORK / "rag/h0_6"
CUTOFF = "2026-10-23"
AS_OF = "2026-11-22"
EVENT_SOURCES = ["P6:attr=starttime", "P6:attr=activisendtimes", "P6:attr=updatetime1", "P6:attr=time1"]
TARGET_HOSTS = ["cjjc.ruc.edu.cn", "libproxy.ruc.edu.cn"]

sys.path.insert(0, str(H06_DIR))
import h0_6_probe as h06  # noqa: E402
import h0_probe as h0  # noqa: E402


def ro_connect(path):
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.OperationalError as exc:
        if "locked" in str(exc).lower():
            raise SystemExit(f"database is locked: {path}")
        raise


def atomic_json(path, obj):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def atomic_text(path, text):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load_manifest():
    url_by_sha = {}
    date_pages = []
    host_total = Counter()
    host_shas = defaultdict(list)
    rows = 0
    with open(MANIFEST, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            rows += 1
            sha1 = (row.get("sha1") or "").strip()
            if not sha1:
                continue
            url = (row.get("ta_url") or "").strip()
            title = (row.get("title") or "").strip()
            url_by_sha[sha1] = url
            host = urlparse(url).hostname or ""
            if host in TARGET_HOSTS:
                host_total[host] += 1
                host_shas[host].append(sha1)
            url_dates = []
            for match in h06.TITLE_URL_RE.finditer(url):
                item = h06.parse_match(match)
                if item:
                    url_dates.append(item)
            title_dates = []
            for match in h06.TITLE_URL_RE.finditer(title):
                item = h06.parse_match(match)
                if item:
                    title_dates.append(item)
            if not url_dates and not title_dates:
                continue
            url_best = max(url_dates, key=lambda x: h06.upper_key(x["date"])) if url_dates else None
            title_best = max(title_dates, key=lambda x: h06.upper_key(x["date"])) if title_dates else None
            url_years = [int(x) for x in re.findall(r"20\d{2}", url)]
            date_pages.append({
                "sha1": sha1,
                "url": url,
                "title": title,
                "host": host,
                "url_date": url_best["date"] if url_best else None,
                "url_year": max(url_years) if url_years else None,
                "title_date": title_best["date"] if title_best else None,
            })
    return rows, url_by_sha, date_pages, host_total, host_shas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(Path(__file__), out / "h1_1_audit.py")

    c = ro_connect(SIDECAR)
    row_count = c.execute("SELECT count(*) FROM date").fetchone()[0]
    quick = c.execute("PRAGMA quick_check").fetchone()[0]
    sidecar = {}
    for sha1, pub_date, confidence, source in c.execute("SELECT sha1,pub_date,confidence,source FROM date"):
        sidecar[sha1] = (pub_date, confidence, source)

    manifest_rows, url_by_sha, date_pages, host_total, host_shas = load_manifest()

    gt_count = c.execute("SELECT count(*) FROM date WHERE pub_date > ?", (CUTOFF,)).fetchone()[0]
    gt_by_source = dict(c.execute("SELECT source,count(*) FROM date WHERE pub_date > ? GROUP BY source ORDER BY count(*) DESC", (CUTOFF,)).fetchall())
    gt_by_year = dict(c.execute("SELECT substr(pub_date,1,4),count(*) FROM date WHERE pub_date > ? GROUP BY substr(pub_date,1,4) ORDER BY 1", (CUTOFF,)).fetchall())
    window_count = c.execute("SELECT count(*) FROM date WHERE pub_date > ? AND pub_date <= ?", (CUTOFF, AS_OF)).fetchone()[0]
    window_by_source = dict(c.execute("SELECT source,count(*) FROM date WHERE pub_date > ? AND pub_date <= ? GROUP BY source ORDER BY count(*) DESC", (CUTOFF, AS_OF)).fetchall())
    future = []
    for sha1, pub_date, confidence, source in c.execute(
        "SELECT sha1,pub_date,confidence,source FROM date WHERE pub_date > ? ORDER BY pub_date DESC", (AS_OF,)
    ):
        future.append({"sha1": sha1, "url": url_by_sha.get(sha1, ""), "pub_date": pub_date, "source": source, "confidence": confidence})

    comparable = mismatch = url_year_pages = selected_pages = 0
    mismatch_hosts = Counter()
    host_stats = {
        host: {
            "manifest_total": host_total[host],
            "date_pages": 0,
            "selected_nonnull": 0,
            "comparable": 0,
            "mismatch": 0,
            "selected_min": None,
            "selected_max": None,
            "url_year_min": None,
            "url_year_max": None,
            "selected_years": Counter(),
            "url_years": Counter(),
            "all_selected_nonnull": 0,
            "all_selected_min": None,
            "all_selected_max": None,
            "all_comparable": 0,
            "all_mismatch": 0,
            "all_mismatch_rate": None,
            "all_url_years": Counter(),
            "all_url_year_min": None,
            "all_url_year_max": None,
        }
        for host in TARGET_HOSTS
    }
    for page in date_pages:
        sha1 = page["sha1"]
        rec = sidecar.get(sha1)
        selected = rec[0] if rec else None
        if selected:
            selected_pages += 1
        if page["url_year"] is not None:
            url_year_pages += 1
        if selected and page["url_year"] is not None:
            comparable += 1
            if selected[:4] != str(page["url_year"]):
                mismatch += 1
                mismatch_hosts[page["host"]] += 1
        if page["host"] in host_stats:
            h = host_stats[page["host"]]
            h["date_pages"] += 1
            if selected:
                h["selected_nonnull"] += 1
                h["selected_years"][selected[:4]] += 1
                h["selected_min"] = selected if h["selected_min"] is None else min(h["selected_min"], selected)
                h["selected_max"] = selected if h["selected_max"] is None else max(h["selected_max"], selected)
            if page["url_year"] is not None:
                h["url_years"][str(page["url_year"])] += 1
                h["url_year_min"] = page["url_year"] if h["url_year_min"] is None else min(h["url_year_min"], page["url_year"])
                h["url_year_max"] = page["url_year"] if h["url_year_max"] is None else max(h["url_year_max"], page["url_year"])
            if selected and page["url_year"] is not None:
                h["comparable"] += 1
                if selected[:4] != str(page["url_year"]):
                    h["mismatch"] += 1

    for host in TARGET_HOSTS:
        h = host_stats[host]
        all_recs = [sidecar.get(s) for s in host_shas[host]]
        all_dates = [r[0] for r in all_recs if r and r[0]]
        h["all_selected_nonnull"] = len(all_dates)
        h["all_selected_min"] = min(all_dates) if all_dates else None
        h["all_selected_max"] = max(all_dates) if all_dates else None
        all_url_years = Counter()
        all_comparable = 0
        all_mismatch = 0
        for sha1 in host_shas[host]:
            selected = sidecar.get(sha1, (None, None, None))[0]
            url = url_by_sha.get(sha1, "")
            years = [int(x) for x in re.findall(r"20\d{2}", url)]
            if years:
                y = max(years)
                all_url_years[str(y)] += 1
                h["all_url_year_min"] = y if h["all_url_year_min"] is None else min(h["all_url_year_min"], y)
                h["all_url_year_max"] = y if h["all_url_year_max"] is None else max(h["all_url_year_max"], y)
                if selected:
                    all_comparable += 1
                    if selected[:4] != str(y):
                        all_mismatch += 1
        h["all_comparable"] = all_comparable
        h["all_mismatch"] = all_mismatch
        h["all_mismatch_rate"] = (all_mismatch / all_comparable) if all_comparable else None
        h["all_url_years"] = dict(sorted(all_url_years.items()))
        h["selected_years"] = dict(sorted(h["selected_years"].items()))
        h["url_years"] = dict(sorted(h["url_years"].items()))

    event_sources = {}
    for source in EVENT_SOURCES:
        rows = list(c.execute(
            "SELECT sha1,pub_date,confidence,candidates_json FROM date WHERE source=? ORDER BY pub_date,sha1",
            (source,),
        ))
        dates = [r[1] for r in rows if r[1]]
        samples = []
        ctxs = []
        for sha1, pub_date, confidence, candidates_json in rows:
            try:
                cands = json.loads(candidates_json)
            except Exception:
                cands = []
            hit = next((x for x in cands if x.get("source") == source), {})
            ctx = hit.get("context", "")
            if ctx:
                ctxs.append(ctx)
            if len(samples) < 5:
                samples.append({
                    "sha1": sha1,
                    "url": url_by_sha.get(sha1, ""),
                    "pub_date": pub_date,
                    "confidence": confidence,
                    "raw": hit.get("raw"),
                    "context": ctx,
                })
        ctx_keywords = Counter()
        for ctx in ctxs:
            for kw in ("发稿时间", "发布时间", "更新时间", "开始时间", "活动时间", "时间：", "时间:", "截止"):
                if kw in ctx:
                    ctx_keywords[kw] += 1
        event_sources[source] = {
            "count": len(rows),
            "min": min(dates) if dates else None,
            "max": max(dates) if dates else None,
            "after_cutoff": sum(1 for d in dates if d > CUTOFF),
            "context_keyword_counts": dict(ctx_keywords),
            "samples": samples,
        }

    conflict_rows = []
    seen = 0
    rng = random.Random(20261122)
    for sha1, pub_date, confidence, source, candidates_json in c.execute(
        "SELECT sha1,pub_date,confidence,source,candidates_json FROM date WHERE conflict=1 "
        "AND candidates_json LIKE '%\"priority\":\"P1\"%' AND candidates_json LIKE '%\"priority\":\"P2\"%'"
    ):
        try:
            cands = json.loads(candidates_json)
        except Exception:
            continue
        p1 = [x for x in cands if x.get("priority") == "P1"]
        p2 = [x for x in cands if x.get("priority") == "P2"]
        if not p1 or not p2:
            continue
        if not any(not h0.compatible(a["date"], b["date"]) for a in p1 for b in p2):
            continue
        seen += 1
        item = {"sha1": sha1, "pub_date": pub_date, "confidence": confidence, "source": source, "p1": p1, "p2": p2}
        if len(conflict_rows) < 25:
            conflict_rows.append(item)
        else:
            j = rng.randrange(seen)
            if j < 25:
                conflict_rows[j] = item

    csv_path = out / "h1_1_conflict_review.csv"
    tmp_csv = csv_path.with_name(csv_path.name + ".tmp")
    with open(tmp_csv, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["item_id", "sha1", "url", "selected_pub_date", "selected_source", "p1_dates", "p1_sources", "p1_context", "p2_dates", "p2_sources", "p2_context", "context_note"])
        for i, item in enumerate(conflict_rows, 1):
            p1_ctx = [x.get("context", "") for x in item["p1"] if x.get("context")]
            p2_ctx = [x.get("context", "") for x in item["p2"] if x.get("context")]
            writer.writerow([
                f"D-{i:03d}", item["sha1"], url_by_sha.get(item["sha1"], ""), item["pub_date"], item["source"],
                " | ".join(x.get("date", "") for x in item["p1"]),
                " | ".join(x.get("source", "") for x in item["p1"]),
                " | ".join(p1_ctx),
                " | ".join(x.get("date", "") for x in item["p2"]),
                " | ".join(x.get("source", "") for x in item["p2"]),
                " | ".join(p2_ctx),
                "P2 上下文未存入 sidecar；本审计未读 HTML" if not p2_ctx else "",
            ])
    os.replace(tmp_csv, csv_path)

    audit = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sidecar": str(SIDECAR),
        "manifest": str(MANIFEST),
        "rows": row_count,
        "quick_check": quick,
        "cutoff": CUTOFF,
        "as_of": AS_OF,
        "future_window": {
            "A1": {"count": gt_count, "by_source": gt_by_source, "by_year": gt_by_year},
            "A2": {"count": window_count, "by_source": window_by_source},
            "A3": future,
        },
        "host_audit": {
            "date_pages_total": len(date_pages),
            "manifest_rows": manifest_rows,
            "url_year_pages": url_year_pages,
            "selected_pages": selected_pages,
            "comparable": comparable,
            "mismatch": mismatch,
            "mismatch_rate": (mismatch / comparable) if comparable else None,
            "top_mismatch_hosts": dict(mismatch_hosts.most_common(10)),
            "hosts": host_stats,
        },
        "event_sources": event_sources,
        "conflict_review": {
            "eligible_p1_p2_rows": seen,
            "sampled": len(conflict_rows),
            "csv": str(csv_path),
            "context_note": "sidecar 未存 P2 上下文；未读 HTML，因此 P2 context 为空。",
        },
    }
    c.close()
    atomic_json(out / "h1_1_audit.json", audit)
    report = make_report(audit)
    atomic_text(out / "h1_1_report.md", report)
    print(json.dumps({
        "rows": row_count,
        "A1": gt_count,
        "A2": window_count,
        "A3": len(future),
        "date_pages": len(date_pages),
        "comparable": comparable,
        "mismatch": mismatch,
        "mismatch_rate": audit["host_audit"]["mismatch_rate"],
        "cjjc": host_stats["cjjc.ruc.edu.cn"],
        "libproxy": host_stats["libproxy.ruc.edu.cn"],
        "event_counts": {k: v["count"] for k, v in event_sources.items()},
        "conflict_sampled": len(conflict_rows),
    }, ensure_ascii=False))


def make_report(a):
    fw = a["future_window"]
    h = a["host_audit"]
    def pct(k, n):
        return f"{100*k/n:.2f}%" if n else "n/a"
    cj = h["hosts"]["cjjc.ruc.edu.cn"]
    lb = h["hosts"]["libproxy.ruc.edu.cn"]
    ev = a["event_sources"]
    lines = [
        "# H1.1 sidecar 有效性与来源审计",
        f"- 结论：sidecar {a['rows']:,} 行、quick_check={a['quick_check']}；抓取截止 {a['cutoff']}，晚于截止 {fw['A1']['count']:,} 条，其中窗口内 {fw['A2']['count']:,}、晚于基准日 {len(fw['A3']):,}。",
        f"- A1 by source：{json.dumps(fw['A1']['by_source'], ensure_ascii=False, sort_keys=True)}；by year：{json.dumps(fw['A1']['by_year'], ensure_ascii=False, sort_keys=True)}。",
        f"- A2 by source：{json.dumps(fw['A2']['by_source'], ensure_ascii=False, sort_keys=True)}。",
        f"- B：date_pages={h['date_pages_total']:,}；URL 年可比 {h['comparable']:,}；不一致 {h['mismatch']:,}（{pct(h['mismatch'], h['comparable'])}）；URL 无年份 {h['date_pages_total']-h['url_year_pages']:,}。",
        f"- cjjc：manifest {cj['manifest_total']:,}；selected {cj['all_selected_nonnull']:,}，范围 {cj['all_selected_min']}–{cj['all_selected_max']}；全量 URL 年 {json.dumps(cj['all_url_years'], ensure_ascii=False)}，可比 {cj['all_comparable']}，不一致 {cj['all_mismatch']}（{pct(cj['all_mismatch'], cj['all_comparable'])}）。",
        f"- libproxy：manifest {lb['manifest_total']:,}；selected {lb['all_selected_nonnull']:,}，范围 {lb['all_selected_min']}–{lb['all_selected_max']}；全量 URL 年 {json.dumps(lb['all_url_years'], ensure_ascii=False)}，可比 {lb['all_comparable']}，不一致 {lb['all_mismatch']}。",
        f"- C：starttime {ev['P6:attr=starttime']['count']}（事件开始）；activisendtimes {ev['P6:attr=activisendtimes']['count']}（60/60 发稿时间）；updatetime1 {ev['P6:attr=updatetime1']['count']}（更新时间）；time1 {ev['P6:attr=time1']['count']}（泛化“时间”）。",
        f"- C 判定：H2 按预定义排除 starttime/activisendtimes/updatetime1；但 activisendtimes 名称与“发稿时间”语义冲突，展示后需复核；time1 暂不纳入高置信降权。",
        f"- D：P1≠P2 且冲突的合格行 {a['conflict_review']['eligible_p1_p2_rows']:,}；抽样 {a['conflict_review']['sampled']} 条，表 `h1_1_conflict_review.csv`；P2 context 未存，未读 HTML。",
        f"- 文件：`h1_1_audit.json`、`h1_1_conflict_review.csv`、`h1_1_report.md`、`h1_1_audit.py`。",
        f"- 重跑：`~/search3_venv/bin/python ~/search3_work/rag/h1_1/h1_1_audit.py`",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
