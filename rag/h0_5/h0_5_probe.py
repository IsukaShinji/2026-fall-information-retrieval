#!/usr/bin/env python3
"""H0.5: classify no_date pages and probe P5-P8 date rules (read-only)."""
import argparse
import json
import math
import os
import random
import re
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

HOME = Path.home()
WORK = HOME / "search3_work"
ROOT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
HTML_DIR = WORK / "html"
DOC_DB = WORK / "full_index_v2/full_index_544615_simhash.sqlite"
H0_DIR = WORK / "rag/h0"
H0_ITEMS = H0_DIR / "h0_samples.jsonl"
H0_STATS = H0_DIR / "h0_stats.json"
DEFAULT_OUT = WORK / "rag/h0_5"
SEED = 20261122

sys.path.insert(0, str(H0_DIR))
import h0_probe as h0  # noqa: E402

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
             "meta", "param", "source", "track", "wbr"}
SKIP_TAGS = {"script", "style", "noscript", "template"}
BLOCK_TAGS = {"p", "div", "li", "td", "th", "tr", "table", "br", "h1", "h2",
              "h3", "h4", "h5", "h6", "section", "article"}
NAV_TITLE_WORDS = ("栏目", "导航", "列表", "首页", "新闻中心", "通知公告",
                   "搜索结果", "学院新闻", "新闻动态", "图片新闻")
P6_ITEMPROPS = {"datepublished", "datemodified"}
P8_DATE_RE = re.compile(r"(20\d{2})年(\d{1,2})月(\d{1,2})日")
P7_RE = re.compile(
    r"\b(publishTime|pubDate|createTime)\b\s*[:=]\s*"
    r"(?:\"([^\"]{6,40})\"|'([^']{6,40})'|(\d{10,13}))",
    re.I,
)
CN_TZ = timezone(timedelta(hours=8))


class Node:
    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag, attrs=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag.lower(), {k.lower(): (v or "") for k, v in attrs})
        self.stack[-1].children.append(node)
        if tag.lower() not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag.lower(), {k.lower(): (v or "") for k, v in attrs}))

    def handle_endtag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def iter_nodes(node):
    for child in node.children:
        if isinstance(child, str):
            continue
        yield child
        yield from iter_nodes(child)


def node_text(node):
    parts = []

    def walk(current):
        if isinstance(current, str):
            parts.append(current)
            return
        if current.tag in SKIP_TAGS:
            return
        if current.tag in BLOCK_TAGS:
            parts.append(" ")
        for child in current.children:
            walk(child)
        if current.tag in BLOCK_TAGS:
            parts.append(" ")

    walk(node)
    return h0.clean_space(" ".join(parts))


def date_item(y, m, d, source, priority="P8", confidence="high", raw="", context=""):
    try:
        y, m, d = int(y), int(m), int(d)
        value = datetime(y, m, d).date().isoformat()
    except ValueError:
        return None
    return {
        "priority": priority,
        "source": source,
        "confidence": confidence,
        "raw": h0.clean_space(raw)[:240],
        "date": value,
        "precision": "day",
        "context": h0.clean_space(context)[:240],
    }


def parse_timestamp(raw):
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) not in (10, 13):
        return None
    seconds = int(digits) / (1000.0 if len(digits) == 13 else 1.0)
    try:
        return datetime.fromtimestamp(seconds, tz=CN_TZ).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def p7_items(doc):
    out = []
    for match in P7_RE.finditer(doc):
        var = match.group(1)
        raw = next((g for g in match.groups()[1:] if g), "")
        item = h0.parse_flexible_date(raw, f"P7:{var}", "P7", "high")
        if item is None:
            stamp = parse_timestamp(raw)
            if stamp:
                item = {
                    "priority": "P7", "source": f"P7:{var}", "confidence": "high",
                    "raw": raw, "date": stamp, "precision": "day", "context": "js_variable",
                }
        if item:
            item["context"] = "js_variable"
            out.append(item)
    return out


def p5_items(root):
    out = []
    for node in iter_nodes(root):
        if node.tag != "time":
            continue
        raw = node.attrs.get("datetime") or node.attrs.get("content") or node_text(node)
        item = h0.parse_flexible_date(raw, "P5:time", "P5", "high")
        if item:
            item["context"] = h0.clean_space(node_text(node))[:240]
            out.append(item)
    return out


def p6_items(root):
    out = []
    for node in iter_nodes(root):
        itemprop = (node.attrs.get("itemprop") or "").strip().lower()
        blob = f"{node.attrs.get('class', '')} {node.attrs.get('id', '')}".strip()
        tokens = [t for t in re.split(r"[^a-z0-9]+", blob.lower()) if t]
        attr_hit = next((t for t in tokens if ("date" in t or "time" in t or "pub" in t)
                         and t not in {"public", "input", "output", "important"}), "")
        source = ""
        if itemprop in P6_ITEMPROPS:
            source = f"P6:itemprop={itemprop}"
        elif attr_hit:
            source = f"P6:attr={attr_hit}"
        if not source:
            continue
        raw = node.attrs.get("content") or node.attrs.get("datetime") or node_text(node)
        item = h0.parse_flexible_date(raw, source, "P6", "high")
        if item:
            item["context"] = h0.clean_space(node_text(node))[:240]
            out.append(item)
    return out


def p8_items(body, title, first_para):
    out = []
    if not body:
        return out
    anchors = []
    if title:
        title_pos = body.find(title[:80])
        if title_pos >= 0:
            anchors.extend([title_pos, title_pos + len(title[:80])])
    if first_para:
        para_pos = body.find(first_para[:80])
        if para_pos >= 0:
            anchors.extend([para_pos, para_pos + len(first_para[:80])])
    if not anchors:
        anchors = [0]
    for match in P8_DATE_RE.finditer(body):
        pos = match.start()
        distance = min(abs(pos - anchor) for anchor in anchors)
        if distance >= 200:
            continue
        context = body[max(0, pos - 80): min(len(body), match.end() + 80)]
        item = date_item(match.group(1), match.group(2), match.group(3),
                         "P8:body_near_title", "P8", "medium", match.group(0), context)
        if item:
            item["context_distance"] = distance
            out.append(item)
    return out


def dedupe(items):
    out = []
    seen = set()
    for item in items:
        key = (item["priority"], item["source"], item["date"], item["raw"])
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def classify_page(body_len, link_count, link_density, paragraph_count, readable_len, url, title):
    title_low = (title or "").lower()
    nav_title = any(word in title_low for word in NAV_TITLE_WORDS)
    nav_url = bool(re.search(r"/(?:index|list|column|nav|category|node)(?:\d+)?(?:\.|/|$)", url or "", re.I))
    list_like = (link_count >= 20 and (link_density >= 0.40 or paragraph_count <= 1))
    nav_like = (nav_title or nav_url) and link_count >= 15 and body_len < 1500
    if body_len < 300 and readable_len < 60 and link_count < 10:
        return "shell", "short_no_readable_text"
    if body_len < 300:
        return "list_page", "body_lt_300"
    if list_like:
        return "list_page", "many_links"
    if nav_like:
        return "list_page", "nav_signal"
    if body_len >= 500:
        return "content_page", "body_ge_500"
    return "other", "body_300_499"


def audit_record(rec):
    sha1 = rec["sha1"]
    path = HTML_DIR / sha1[:2] / f"{sha1}.html"
    item = {
        "sha1": sha1,
        "url": rec.get("url", ""),
        "title": rec.get("title_used") or rec.get("manifest_title", ""),
        "sample_reason": rec.get("sample_reason"),
        "html_path": str(path),
    }
    try:
        raw_bytes = path.read_bytes()
        doc = h0.decode_html(raw_bytes)
        tree = TreeBuilder()
        tree.feed(doc)
        tree.close()
        body = node_text(tree.root)
        title = item["title"]
        nodes = list(iter_nodes(tree.root))
        links = [n for n in nodes if n.tag == "a"]
        link_text_len = sum(len(node_text(n)) for n in links)
        link_density = link_text_len / max(1, len(body))
        paras = [node_text(n) for n in nodes if n.tag == "p"]
        paras = [p for p in paras if len(p) >= 20]
        readable_len = sum(len(p) for p in paras)
        first_para = paras[0] if paras else body[:200]
        page_class, class_reason = classify_page(
            len(body), len(links), link_density, len(paras), readable_len, item["url"], title
        )
        item.update({
            "body_len": len(body),
            "link_count": len(links),
            "link_density": round(link_density, 6),
            "paragraph_count": len(paras),
            "readable_len": readable_len,
            "page_class": page_class,
            "class_reason": class_reason,
            "first_para": first_para[:240],
            "first_para_len": len(first_para),
            "first_para_source": "p" if paras else "body_prefix",
            "readable_first_para": bool(len(first_para) >= 20 and re.search(r"[A-Za-z0-9\u4e00-\u9fff]", first_para)),
            "read_error": None,
            "new_candidates": [],
            "new_pub_date": None,
            "new_high_pub_date": None,
            "new_source": None,
            "new_confidence": None,
        })
        if page_class != "content_page":
            return item
        new_items = []
        new_items.extend(p5_items(tree.root))
        new_items.extend(p6_items(tree.root))
        new_items.extend(p7_items(doc))
        new_items.extend(p8_items(body, title, first_para))
        new_items = dedupe(new_items)
        order = {"P5": 0, "P6": 1, "P7": 2, "P8": 3}
        new_items.sort(key=lambda x: order[x["priority"]])
        item["new_candidates"] = new_items
        high_items = [x for x in new_items if x["confidence"] == "high"]
        item["new_high_pub_date"] = high_items[0]["date"] if high_items else None
        if new_items:
            chosen = new_items[0]
            item.update({
                "new_pub_date": chosen["date"],
                "new_source": chosen["source"],
                "new_confidence": chosen["confidence"],
            })
        return item
    except Exception as exc:
        item.update({
            "body_len": 0,
            "link_count": 0,
            "link_density": 0.0,
            "paragraph_count": 0,
            "readable_len": 0,
            "page_class": "other",
            "class_reason": "read_error",
            "first_para": "",
            "first_para_len": 0,
            "first_para_source": "none",
            "readable_first_para": False,
            "read_error": f"{type(exc).__name__}: {exc}",
            "new_candidates": [],
            "new_pub_date": None,
            "new_high_pub_date": None,
            "new_source": None,
            "new_confidence": None,
        })
        return item


def load_h0():
    rows = [json.loads(line) for line in open(H0_ITEMS, encoding="utf-8")]
    no_date = [r for r in rows if not r.get("pub_date")]
    stats = json.loads(H0_STATS.read_text(encoding="utf-8"))
    return rows, no_date, stats


def load_pagerank(sha1s):
    out = {}
    con = sqlite3.connect(f"file:{DOC_DB}?mode=ro", uri=True)
    try:
        values = list(sha1s)
        for i in range(0, len(values), 400):
            chunk = values[i:i + 400]
            marks = ",".join("?" for _ in chunk)
            cur = con.execute(f"SELECT sha1,pagerank,body_len FROM doc WHERE sha1 IN ({marks})", chunk)
            for sha1, pagerank, body_len in cur:
                out[sha1] = {"pagerank": float(pagerank or 0.0), "doc_body_len": int(body_len or 0)}
    finally:
        con.close()
    return out


def pr_thresholds():
    con = sqlite3.connect(f"file:{DOC_DB}?mode=ro", uri=True)
    try:
        n = con.execute("SELECT count(*) FROM doc").fetchone()[0]
        i10 = max(0, int(n * 0.10) - 1)
        i50 = max(0, int(n * 0.50) - 1)
        p10 = con.execute("SELECT pagerank FROM doc ORDER BY pagerank DESC,sha1 LIMIT 1 OFFSET ?", (i10,)).fetchone()[0]
        p50 = con.execute("SELECT pagerank FROM doc ORDER BY pagerank DESC,sha1 LIMIT 1 OFFSET ?", (i50,)).fetchone()[0]
        return {"n": n, "top10_rank_cutoff": i10 + 1, "top10_threshold": float(p10),
                "mid_rank_cutoff": i50 + 1, "mid_threshold": float(p50)}
    finally:
        con.close()


def tier_of(pagerank, thresholds):
    if pagerank >= thresholds["top10_threshold"]:
        return "top_10pct"
    if pagerank >= thresholds["mid_threshold"]:
        return "pct_10_50"
    return "pct_50_100"


def collect_mtime_evidence():
    paths = []
    log_dir = ROOT / "crawler/data/logs"
    if log_dir.exists():
        paths.extend(log_dir.glob("*.log"))
    paths.extend([WORK / "manifest_full_544615.csv", DOC_DB])
    evidence = []
    for path in paths:
        if path.exists():
            ts = path.stat().st_mtime
            evidence.append({
                "path": str(path),
                "mtime": datetime.fromtimestamp(ts, tz=CN_TZ).isoformat(),
                "mtime_date": datetime.fromtimestamp(ts, tz=CN_TZ).date().isoformat(),
                "mtime_epoch": ts,
            })
    evidence.sort(key=lambda x: x["mtime_epoch"])
    log_rows = [e for e in evidence if str(e["path"]).endswith(".log")]
    log_max = max(log_rows, key=lambda x: x["mtime_epoch"]) if log_rows else None
    proxy_max = max(evidence, key=lambda x: x["mtime_epoch"]) if evidence else None
    return {"all": evidence, "crawler_log_max": log_max, "proxy_max": proxy_max}


def build_stats(items, thresholds, h0_stats, mtime_evidence):
    total = len(items)
    class_counts = Counter(x["page_class"] for x in items)
    content = [x for x in items if x["page_class"] == "content_page"]
    recovered = [x for x in content if x.get("new_high_pub_date")]
    expanded = [x for x in content if x.get("new_pub_date")]
    residual_content = [x for x in content if not x.get("new_pub_date")]
    priority_hits = {p: sum(any(c["priority"] == p for c in x["new_candidates"]) for x in content)
                     for p in ("P5", "P6", "P7", "P8")}
    priority_candidates = Counter(c["priority"] for x in content for c in x["new_candidates"])

    tiers = {}
    for tier in ("top_10pct", "pct_10_50", "pct_50_100"):
        subset = [x for x in items if x["pr_tier"] == tier]
        tcontent = [x for x in subset if x["page_class"] == "content_page"]
        trec = [x for x in tcontent if x.get("new_high_pub_date")]
        texp = [x for x in tcontent if x.get("new_pub_date")]
        tiers[tier] = {
            "n": len(subset),
            "content_pages": len(tcontent),
            "content_share": len(tcontent) / len(subset) if subset else 0.0,
            "recovered_content": len(trec),
            "expanded_content": len(texp),
            "content_high_rate": len(trec) / len(tcontent) if tcontent else 0.0,
            "content_expanded_rate": len(texp) / len(tcontent) if tcontent else 0.0,
            "all_high_rate": len(trec) / len(subset) if subset else 0.0,
        }

    content_rate = len(recovered) / len(content) if content else 0.0
    if content_rate >= 0.70:
        decision = {"code": "full_backfill", "text": "内容页 high 覆盖率 ≥70%：H1 可做全量回填"}
    elif content_rate >= 0.50:
        decision = {"code": "high_plus_high_pr", "text": "内容页 high 覆盖率 50%–70%：只回填 high + 高 PR 子集"}
    else:
        decision = {"code": "time_downweight_only", "text": "内容页 high 覆盖率 <50%：时间只作降权，不作硬过滤"}

    latest_pub = h0_stats.get("latest")
    proxy_max = mtime_evidence.get("proxy_max")
    latest_pub_date = latest_pub["date"] if latest_pub else None
    crawl_date = proxy_max["mtime_date"] if proxy_max else None
    upper_bound = min(latest_pub_date, crawl_date) if latest_pub_date and crawl_date else None

    content_records = sorted(content, key=lambda x: x["sha1"])
    rng = random.Random(SEED)
    shell_sample = rng.sample(content_records, min(20, len(content_records)))
    shell_rows = []
    for rec in shell_sample:
        readable = bool(rec["readable_first_para"] and rec["body_len"] >= 500)
        shell_rows.append({
            "sha1": rec["sha1"],
            "url": rec["url"],
            "body_len": rec["body_len"],
            "first_para_len": rec["first_para_len"],
            "first_para": rec["first_para"][:200],
            "readable": readable,
            "shell_suspect": not readable,
        })
    shell_suspects = sum(1 for x in shell_rows if x["shell_suspect"])

    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "seed": SEED,
        "no_date_total": total,
        "classification": dict(sorted(class_counts.items())),
        "content_page": {
            "count": len(content),
            "share": len(content) / total if total else 0.0,
            "recovered_high": len(recovered),
            "high_rate": content_rate,
            "recovered_any": len(expanded),
            "any_rate": len(expanded) / len(content) if content else 0.0,
            "residual_no_new_date": len(residual_content),
        },
        "all_pages": {
            "recovered_high": len(recovered),
            "high_rate": len(recovered) / total if total else 0.0,
            "recovered_any": len(expanded),
            "any_rate": len(expanded) / total if total else 0.0,
        },
        "priority_hits": priority_hits,
        "priority_candidates": dict(sorted(priority_candidates.items())),
        "by_pr_tier": tiers,
        "pr_thresholds": thresholds,
        "time_bound": {
            "latest_publication": latest_pub,
            "crawler_mtime_evidence": mtime_evidence,
            "last_crawl_proxy_date": crawl_date,
            "upper_bound_candidate": upper_bound,
        },
        "shell_check": {
            "sample_n": len(shell_rows),
            "readable": sum(1 for x in shell_rows if x["readable"]),
            "shell_suspects": shell_suspects,
            "recommend_recrawl": shell_suspects > 0,
            "rows": shell_rows,
        },
        "decision": decision,
    }


def pct(n, d):
    return (100.0 * n / d) if d else 0.0


def make_report(stats):
    c = stats["content_page"]
    cls = stats["classification"]
    pr = stats["by_pr_tier"]
    t = stats["time_bound"]
    sh = stats["shell_check"]
    latest = t["latest_publication"]
    proxy = t["crawler_mtime_evidence"].get("proxy_max")
    logmax = t["crawler_mtime_evidence"].get("crawler_log_max")
    lines = [
        "# H0.5 no_date 拆分与发布时间扩抽",
        f"- 结论：{stats['decision']['text']}。",
        f"- 分类：total {stats['no_date_total']:,}；list_page {cls.get('list_page',0):,}；content_page {cls.get('content_page',0):,}；shell {cls.get('shell',0):,}；other {cls.get('other',0):,}。",
        f"- 内容页：high {c['recovered_high']:,}/{c['count']:,}（{pct(c['recovered_high'], c['count']):.2f}%）；含 P8 medium 的 expanded {c['recovered_any']:,}/{c['count']:,}（{pct(c['recovered_any'], c['count']):.2f}%）；残差 {c['residual_no_new_date']:,}。",
        f"- P5–P8 命中：P5={stats['priority_hits']['P5']:,}；P6={stats['priority_hits']['P6']:,}；P7={stats['priority_hits']['P7']:,}；P8={stats['priority_hits']['P8']:,}（按页面计；P8 置信 medium）。",
        f"- 性质判断：P5–P7 找回 {c['recovered_high']:,} 个=规则漏抽；{c['residual_no_new_date']:,} 个内容页扩抽后仍无日期，倾向于页面无显式发布时间；其余 {stats['no_date_total']-c['count']:,} 个为列表/壳/other。",
        f"- PR top10：n={pr['top_10pct']['n']:,}；内容页 {pr['top_10pct']['content_pages']:,}（{pct(pr['top_10pct']['content_pages'], pr['top_10pct']['n']):.2f}%）；内容页 high {pr['top_10pct']['recovered_content']:,}/{pr['top_10pct']['content_pages']:,}（{pct(pr['top_10pct']['recovered_content'], pr['top_10pct']['content_pages']):.2f}%）。",
        f"- PR 10–50%：n={pr['pct_10_50']['n']:,}；内容页 {pr['pct_10_50']['content_pages']:,}（{pct(pr['pct_10_50']['content_pages'], pr['pct_10_50']['n']):.2f}%）；内容页 high {pr['pct_10_50']['recovered_content']:,}/{pr['pct_10_50']['content_pages']:,}（{pct(pr['pct_10_50']['recovered_content'], pr['pct_10_50']['content_pages']):.2f}%）。",
        f"- PR 50–100%：n={pr['pct_50_100']['n']:,}；内容页 {pr['pct_50_100']['content_pages']:,}（{pct(pr['pct_50_100']['content_pages'], pr['pct_50_100']['n']):.2f}%）；内容页 high {pr['pct_50_100']['recovered_content']:,}/{pr['pct_50_100']['content_pages']:,}（{pct(pr['pct_50_100']['recovered_content'], pr['pct_50_100']['content_pages']):.2f}%）。",
        f"- 最新发布：{latest['date'] if latest else '无'}；最后抓取代理：{proxy['mtime_date'] if proxy else '无'}（{proxy['path'] if proxy else '无'}；日志最大 {logmax['mtime'] if logmax else '无'}）。",
        f"- 语料时间上界候选：{t['upper_bound_candidate'] or '无'} = min(最新发布, 最后抓取代理)。",
        f"- 壳页抽查：{sh['readable']}/{sh['sample_n']} 首段可读；shell_suspect={sh['shell_suspects']}；建议重爬={str(sh['recommend_recrawl']).lower()}。",
        "- 完整性：未改 doc/para/JSONL；只读取 1,106 个 no_date 单页 HTML。",
        "- 重跑：`~/search3_venv/bin/python ~/search3_work/rag/h0_5/h0_5_probe.py`",
    ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    _, no_date, h0_stats = load_h0()
    thresholds = pr_thresholds()
    pr_map = load_pagerank({r["sha1"] for r in no_date})
    items = []
    for i, rec in enumerate(no_date, 1):
        item = audit_record(rec)
        meta = pr_map.get(item["sha1"], {"pagerank": 0.0, "doc_body_len": 0})
        item["pagerank"] = meta["pagerank"]
        item["doc_body_len"] = meta["doc_body_len"]
        item["pr_tier"] = tier_of(meta["pagerank"], thresholds)
        items.append(item)
        if i % 200 == 0:
            print(f"progress: {i}/{len(no_date)}", flush=True)

    mtime_evidence = collect_mtime_evidence()
    stats = build_stats(items, thresholds, h0_stats, mtime_evidence)
    stats["elapsed_sec"] = round(time.time() - t0, 3)

    jsonl = "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in items)
    h0.atomic_write(out / "h0_5_items.jsonl", jsonl)
    h0.atomic_write(out / "h0_5_stats.json", json.dumps(stats, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    h0.atomic_write(out / "h0_5_report.md", make_report(stats))
    h0.atomic_write(out / "h0_5_probe.py", Path(__file__).read_text(encoding="utf-8"))

    c = stats["content_page"]
    print("H0.5 COMPLETE")
    print(f"no_date={stats['no_date_total']} classification={stats['classification']}")
    print(f"content={c['count']} recovered_high={c['recovered_high']} rate={pct(c['recovered_high'], c['count']):.2f}% expanded={c['recovered_any']} any_rate={pct(c['recovered_any'], c['count']):.2f}% residual={c['residual_no_new_date']}")
    print(f"P5={stats['priority_hits']['P5']} P6={stats['priority_hits']['P6']} P7={stats['priority_hits']['P7']} P8={stats['priority_hits']['P8']}")
    print(f"decision={stats['decision']['code']}")
    print(f"upper_bound={stats['time_bound']['upper_bound_candidate']}")
    print(f"shell_check={stats['shell_check']['readable']}/{stats['shell_check']['sample_n']} suspect={stats['shell_check']['shell_suspects']} recrawl={stats['shell_check']['recommend_recrawl']}")
    print(f"elapsed={stats['elapsed_sec']}s out={out}")


if __name__ == "__main__":
    main()
