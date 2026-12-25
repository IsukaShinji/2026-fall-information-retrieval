#!/usr/bin/env python3
"""H0.6: audit title/body date usability without changing any index."""
import argparse
import csv
import io
import json
import os
import random
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

HOME = Path.home()
WORK = HOME / "search3_work"
HTML_DIR = WORK / "html"
MANIFEST = WORK / "manifest_full_544615.csv"
H05_DIR = WORK / "rag/h0_5"
H05_ITEMS = H05_DIR / "h0_5_items.jsonl"
DEFAULT_OUT = WORK / "rag/h0_6"
SEED = 20261122

sys.path.insert(0, str(H05_DIR))
import h0_5_probe as h5  # noqa: E402

TITLE_URL_RE = re.compile(r"20\d{2}\s*[-年./]\s*\d{1,2}(?:\s*[-月./]\s*\d{1,2})?")
BODY_CN_DATE_RE = re.compile(r"20\d{2}年\d{1,2}月\d{1,2}日")
CATEGORY_KEYWORDS = {
    "publish": ("发布", "印发", "公告", "通知", "更新", "发表于"),
    "event": ("召开", "举行", "举办", "截止", "报名", "考试", "会议", "活动"),
    "reference": ("根据", "按照", "依据", "参照", "落实"),
}


def parse_match(match):
    raw = match.group(0)
    nums = re.findall(r"\d+", raw)
    if len(nums) < 2:
        return None
    try:
        y, m = int(nums[0]), int(nums[1])
        d = int(nums[2]) if len(nums) >= 3 else None
        if not 1 <= m <= 12:
            return None
        if d is not None:
            datetime(y, m, d)
            value = f"{y:04d}-{m:02d}-{d:02d}"
            precision = "day"
        else:
            value = f"{y:04d}-{m:02d}"
            precision = "month"
        return {"raw": h5.h0.clean_space(raw), "date": value, "precision": precision}
    except ValueError:
        return None


def lower_key(value):
    parts = [int(x) for x in value.split("-")]
    return (parts[0], parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)


def upper_key(value):
    parts = [int(x) for x in value.split("-")]
    return (parts[0], parts[1] if len(parts) > 1 else 12, parts[2] if len(parts) > 2 else 31)


def compatible(a, b):
    n = min(len(a), len(b))
    return a[:n] == b[:n]


def classify_context(prefix):
    hits = []
    for category in ("publish", "event", "reference"):
        for keyword in CATEGORY_KEYWORDS[category]:
            if keyword in prefix:
                hits.append((category, keyword))
    cats = {x[0] for x in hits}
    if "event" in cats:
        chosen = "event"
    elif "reference" in cats:
        chosen = "reference"
    elif "publish" in cats:
        chosen = "publish"
    else:
        chosen = "unknown"
    chosen_keywords = [kw for cat, kw in hits if cat == chosen]
    return chosen, chosen_keywords, sorted(cats)


def scan_manifest():
    pages_with_date = 0
    occurrences = 0
    year_pages = Counter()
    year_occurrences = Counter()
    precision_counts = Counter()
    latest = None
    latest_day = None
    rows = 0
    with open(MANIFEST, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            rows += 1
            title = row.get("title") or ""
            url = row.get("ta_url") or ""
            text = title + "\n" + url
            page_best = None
            page_count = 0
            for match in TITLE_URL_RE.finditer(text):
                item = parse_match(match)
                if not item:
                    continue
                item["where"] = "title" if match.start() < len(title) else "url"
                item["url"] = url
                page_count += 1
                occurrences += 1
                year_occurrences[int(item["date"][:4])] += 1
                precision_counts[item["precision"]] += 1
                if page_best is None or upper_key(item["date"]) > upper_key(page_best["date"]):
                    page_best = item
                if latest is None or upper_key(item["date"]) > upper_key(latest["date"]):
                    latest = dict(item)
                if item["precision"] == "day" and (
                    latest_day is None or upper_key(item["date"]) > upper_key(latest_day["date"])
                ):
                    latest_day = dict(item)
            if page_best:
                pages_with_date += 1
                year_pages[int(page_best["date"][:4])] += 1
            if rows % 100000 == 0:
                print(f"manifest progress: {rows}/544615", flush=True)
    return {
        "rows": rows,
        "pages_with_date": pages_with_date,
        "occurrences": occurrences,
        "year_distribution_pages": {str(k): v for k, v in sorted(year_pages.items())},
        "year_distribution_occurrences": {str(k): v for k, v in sorted(year_occurrences.items())},
        "precision_counts": dict(sorted(precision_counts.items())),
        "latest": latest,
        "latest_day": latest_day,
    }


def load_residual():
    rows = [json.loads(line) for line in open(H05_ITEMS, encoding="utf-8")]
    return [r for r in rows if r["page_class"] == "content_page" and not r.get("new_pub_date")]


def add_candidate(candidates, source, match, text):
    item = parse_match(match)
    if not item:
        return
    before30 = text[max(0, match.start() - 30):match.start()]
    after30 = text[match.end():match.end() + 30]
    before15 = text[max(0, match.start() - 15):match.start()]
    category, keywords, matched_categories = classify_context(before15)
    cid = f"{source}:{len(candidates)}"
    candidates.append({
        "candidate_id": cid,
        "source": source,
        "raw": item["raw"],
        "date": item["date"],
        "precision": item["precision"],
        "context_before": before30,
        "context_after": after30,
        "context": h5.h0.clean_space(before30[-30:] + item["raw"] + after30[:30]),
        "category": category,
        "category_keywords": keywords,
        "matched_categories": matched_categories,
    })


def audit_page(rec):
    sha1 = rec["sha1"]
    path = HTML_DIR / sha1[:2] / f"{sha1}.html"
    candidates = []
    try:
        raw = path.read_bytes()
        doc = h5.h0.decode_html(raw)
        tree = h5.TreeBuilder()
        tree.feed(doc)
        tree.close()
        body = h5.node_text(tree.root)
        title = rec.get("title") or ""
        for match in TITLE_URL_RE.finditer(title):
            add_candidate(candidates, "title", match, title)
        for match in BODY_CN_DATE_RE.finditer(body):
            add_candidate(candidates, "body", match, body)
        read_error = None
    except Exception as exc:
        raise RuntimeError(f"{sha1}: {type(exc).__name__}: {exc}") from exc

    title_cands = [c for c in candidates if c["source"] == "title"]
    publish_cands = [c for c in candidates if c["category"] == "publish"]
    title_slot = min(title_cands, key=lambda c: lower_key(c["date"])) if title_cands else None
    pub_slot = min(publish_cands, key=lambda c: lower_key(c["date"])) if publish_cands else None
    earliest = min(candidates, key=lambda c: lower_key(c["date"])) if candidates else None
    latest = max(candidates, key=lambda c: upper_key(c["date"])) if candidates else None
    slots = {
        "title": title_slot,
        "earliest_publish": pub_slot,
        "earliest_any": earliest,
        "latest_any": latest,
    }
    slot_order = ("earliest_publish", "title", "earliest_any", "latest_any")
    selected_slot = None
    selected = None
    for slot in slot_order:
        if slots.get(slot):
            selected_slot = slot
            selected = slots[slot]
            break

    nonnull = [c for c in slots.values() if c]
    conflict = False
    for i in range(len(nonnull)):
        for j in range(i + 1, len(nonnull)):
            if not compatible(nonnull[i]["date"], nonnull[j]["date"]):
                conflict = True
                break
        if conflict:
            break
    unique_dates = sorted({c["date"] for c in nonnull}, key=lower_key)
    selected_as_publish = bool(selected and selected["category"] == "publish")
    return {
        "sha1": sha1,
        "url": rec["url"],
        "title": rec.get("title", ""),
        "pagerank": rec.get("pagerank"),
        "html_path": str(path),
        "candidate_count": len(candidates),
        "title_candidate_count": len(title_cands),
        "publish_candidate_count": len(publish_cands),
        "candidates": candidates,
        "slots": {k: (v["candidate_id"] if v else None) for k, v in slots.items()},
        "slot_dates": {k: (v["date"] if v else None) for k, v in slots.items()},
        "selected_slot": selected_slot,
        "selected_candidate_id": selected["candidate_id"] if selected else None,
        "selected_date": selected["date"] if selected else None,
        "selected_category": selected["category"] if selected else None,
        "selected_as_publish": selected_as_publish,
        "publish_date_candidate": slots["earliest_publish"]["date"] if slots["earliest_publish"] else None,
        "unique_dates": unique_dates,
        "conflict": conflict,
        "read_error": read_error,
    }


def build_stats(manifest_scan, pages):
    total = len(pages)
    candidate_total = sum(x["candidate_count"] for x in pages)
    title_total = sum(x["title_candidate_count"] for x in pages)
    body_total = candidate_total - title_total
    category_counts = Counter(c["category"] for x in pages for c in x["candidates"])
    pages_with_category = {cat: sum(any(c["category"] == cat for c in x["candidates"]) for x in pages)
                           for cat in ("publish", "event", "reference", "unknown")}
    pages_with_publish = pages_with_category["publish"]
    publish_rate = pages_with_publish / total if total else 0.0
    conflicts = sum(1 for x in pages if x["conflict"])
    selected_slots = Counter(x["selected_slot"] for x in pages if x["selected_slot"])
    selected_categories = Counter(x["selected_category"] for x in pages if x["selected_category"])
    no_candidates = sum(1 for x in pages if not x["candidates"])
    if publish_rate >= 0.40:
        decision = {
            "code": "medium_downweight",
            "text": "publish 类页面覆盖 ≥40%：日期可作 medium 置信降权",
        }
    else:
        decision = {
            "code": "low_downweight",
            "text": "publish 类页面覆盖 <40%：日期只作 low 弱降权",
        }

    rng = random.Random(SEED)
    review = rng.sample(sorted(pages, key=lambda x: x["sha1"]), min(50, len(pages)))
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "seed": SEED,
        "manifest_scan": manifest_scan,
        "residual_pages": total,
        "candidates": {
            "total": candidate_total,
            "title": title_total,
            "body": body_total,
            "pages_with_any": sum(1 for x in pages if x["candidates"]),
            "pages_with_zero": no_candidates,
        },
        "category_counts": dict(sorted(category_counts.items())),
        "pages_with_category": pages_with_category,
        "publish_coverage": {
            "pages": pages_with_publish,
            "denominator": total,
            "rate": publish_rate,
        },
        "conflict_pages": conflicts,
        "conflict_rate": conflicts / total if total else 0.0,
        "selected_slots": dict(sorted(selected_slots.items())),
        "selected_categories": dict(sorted(selected_categories.items())),
        "decision": decision,
        "event_reference_never_publish": True,
        "review50": {
            "pages": len(review),
            "candidate_rows": sum(max(1, x["candidate_count"]) for x in review),
            "pages_with_zero_candidates": sum(1 for x in review if not x["candidates"]),
        },
        "_review_pages": review,
    }


def write_review_csv(stats, out):
    pages = stats.pop("_review_pages")
    buf = io.StringIO()
    fields = [
        "review_rank", "sha1", "url", "title", "candidate_id", "slot", "source",
        "date", "raw", "category", "category_keywords", "context_before",
        "context_after", "rule_selected", "selected_as_publish", "usable_as_publish",
    ]
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for rank, page in enumerate(pages, 1):
        slot_map = {}
        for slot, cid in page["slots"].items():
            if cid:
                slot_map.setdefault(cid, []).append(slot)
        candidates = page["candidates"]
        if not candidates:
            writer.writerow({
                "review_rank": rank, "sha1": page["sha1"], "url": page["url"],
                "title": page["title"], "candidate_id": "", "slot": "",
                "source": "", "date": "", "raw": "", "category": "",
                "category_keywords": "", "context_before": "", "context_after": "",
                "rule_selected": False, "selected_as_publish": page["selected_as_publish"],
                "usable_as_publish": False,
            })
            continue
        for cand in candidates:
            writer.writerow({
                "review_rank": rank,
                "sha1": page["sha1"],
                "url": page["url"],
                "title": page["title"],
                "candidate_id": cand["candidate_id"],
                "slot": "|".join(slot_map.get(cand["candidate_id"], [])),
                "source": cand["source"],
                "date": cand["date"],
                "raw": cand["raw"],
                "category": cand["category"],
                "category_keywords": "|".join(cand["category_keywords"]),
                "context_before": cand["context_before"],
                "context_after": cand["context_after"],
                "rule_selected": cand["candidate_id"] == page["selected_candidate_id"],
                "selected_as_publish": page["selected_as_publish"] and cand["candidate_id"] == page["selected_candidate_id"],
                "usable_as_publish": cand["category"] == "publish",
            })
    h5.h0.atomic_write(out / "h0_6_review50.csv", buf.getvalue())


def pct(n, d):
    return (100.0 * n / d) if d else 0.0


def make_report(stats):
    a = stats["manifest_scan"]
    c = stats["candidates"]
    cc = stats["category_counts"]
    pc = stats["publish_coverage"]
    latest = a["latest"]
    latest_day = a.get("latest_day")
    latest_line = "无"
    if latest:
        latest_line = f"{latest['date']}(月级) | {latest['url']} | {latest['where']}"
    latest_day_line = "无"
    if latest_day:
        latest_day_line = f"{latest_day['date']} | {latest_day['url']} | {latest_day['where']}"
    years = a["year_distribution_pages"]
    year_bits = "；".join(f"{y}={n}" for y, n in list(years.items())[-8:]) or "无"
    lines = [
        "# H0.6 标题/正文日期可用性审查",
        f"- 结论：manifest 日级最新为 {latest_day['date'] if latest_day else '无'}，H0 的 2026-10-12 只是样本值；{stats['decision']['text']}。",
        f"- manifest 扫描：{a['rows']:,} 行；{a['pages_with_date']:,} 页命中（{pct(a['pages_with_date'], a['rows']):.2f}%），共 {a['occurrences']:,} 次；日级最新 {latest_day_line}。",
        f"- 月级最大：{latest_line}；精度分布 {a.get('precision_counts',{})}。",
        f"- manifest 年份尾部：{year_bits}；完整分布见 h0_6_stats.json。",
        f"- 448 残差页候选：pages_with_any={c['pages_with_any']:,}/{stats['residual_pages']:,}；zero={c['pages_with_zero']:,}；候选 {c['total']:,}（title={c['title']:,} / body={c['body']:,}）。",
        f"- 四类候选：publish={cc.get('publish',0):,}；event={cc.get('event',0):,}；reference={cc.get('reference',0):,}；unknown={cc.get('unknown',0):,}。",
        f"- 页面覆盖：publish {pc['pages']:,}/{pc['denominator']:,}（{pct(pc['pages'], pc['denominator']):.2f}%）；event={stats['pages_with_category']['event']:,}；reference={stats['pages_with_category']['reference']:,}。",
        f"- 多日期：conflict {stats['conflict_pages']:,}/{stats['residual_pages']:,}（{pct(stats['conflict_pages'], stats['residual_pages']):.2f}%）；选择槽 {stats['selected_slots']}。",
        f"- 50 页抽检：pages={stats['review50']['pages']}，候选行 {stats['review50']['candidate_rows']:,}，零候选页 {stats['review50']['pages_with_zero_candidates']}；表见 h0_6_review50.csv。",
        "- 规则：event/reference 优先排除出 publish；selected slot 只表示规则选择，不等于人工认定。",
        "- 完整性：未改 doc/para/JSONL；未读 448 页之外 HTML，未重爬。",
        "- 重跑：`~/search3_venv/bin/python ~/search3_work/rag/h0_6/h0_6_probe.py`",
    ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    manifest_scan = scan_manifest()
    residual = load_residual()
    pages = []
    for i, rec in enumerate(residual, 1):
        pages.append(audit_page(rec))
        if i % 100 == 0:
            print(f"page progress: {i}/{len(residual)}", flush=True)
    stats = build_stats(manifest_scan, pages)
    review_pages = stats.pop("_review_pages")
    stats["review50"] = {
        "pages": len(review_pages),
        "candidate_rows": sum(max(1, x["candidate_count"]) for x in review_pages),
        "pages_with_zero_candidates": sum(1 for x in review_pages if not x["candidates"]),
    }
    stats["elapsed_sec"] = round(time.time() - t0, 3)
    jsonl = "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in pages)
    h5.h0.atomic_write(out / "h0_6_candidates.jsonl", jsonl)
    h5.h0.atomic_write(out / "h0_6_stats.json", json.dumps(stats, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    h5.h0.atomic_write(out / "h0_6_report.md", make_report(stats))
    stats["_review_pages"] = review_pages
    write_review_csv(stats, out)
    h5.h0.atomic_write(out / "h0_6_probe.py", Path(__file__).read_text(encoding="utf-8"))

    print("H0.6 COMPLETE")
    print(f"manifest rows={manifest_scan['rows']} pages_with_date={manifest_scan['pages_with_date']} occurrences={manifest_scan['occurrences']}")
    if manifest_scan["latest"]:
        print(f"manifest_latest={manifest_scan['latest']['date']} {manifest_scan['latest']['url']}")
    print(f"residual={len(pages)} candidates={stats['candidates']['total']} title={stats['candidates']['title']} body={stats['candidates']['body']}")
    print(f"category={stats['category_counts']}")
    print(f"publish_pages={stats['publish_coverage']['pages']}/{stats['publish_coverage']['denominator']} rate={pct(stats['publish_coverage']['pages'],stats['publish_coverage']['denominator']):.2f}%")
    print(f"conflict={stats['conflict_pages']} decision={stats['decision']['code']}")
    print(f"review50={stats['review50']['pages']} rows={stats['review50']['candidate_rows']}")
    print(f"elapsed={stats['elapsed_sec']}s out={out}")


if __name__ == "__main__":
    main()
