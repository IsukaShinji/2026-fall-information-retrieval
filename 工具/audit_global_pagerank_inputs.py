#!/usr/bin/env python3
"""只读核对“全局 PageRank”所需输入，列出缺出链的旧页面。

背景：旧全量 SQLite 于 2026-10-21 损坏后，链接表随之丢失。现有可复用输入只有：
  - `pages_index.csv`：旧页面 URL -> 本地 HTML sha1（468,851 条）；
  - 当前补抓库：367,675 个 done 页面及其 `link` 边；
  - `pages.csv`：旧成功页 URL 全集（711,025 条）。

本脚本不联网、不改库、不解析 HTML，只做集合核对，回答三个问题：
  1. 旧成功页里有多少还能找到 URL -> HTML 映射；
  2. 还缺多少页的出链（必须补抓/补映射，不能直接算全局 PageRank）；
  3. 旧重定向别名里还有多少缺 redirect 目标（不折叠会拆散 PR）。

默认写出两个内部输入文件（不是人工核验清单，故放在 `crawler/data/`）：
  - `link_graph_missing_sources_20261022.tsv`
  - `link_graph_missing_aliases_20261022.tsv`
以及审计快照：
  - `global_pagerank_input_audit_20261022.json`

用法：
    python3 工具/audit_global_pagerank_inputs.py
    python3 工具/audit_global_pagerank_inputs.py --dry-run
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crawler import urlnorm  # noqa: E402

DATA = ROOT / "crawler/data"
PAGES = DATA / "pages.csv"
PAGES_ALIASES = DATA / "pages_with_aliases.csv"
PAGES_INDEX = DATA / "pages_index.csv"
PAGERANK_FULL = DATA / "pagerank_full.csv"
DB = DATA / "crawl.sqlite"
HTML = DATA / "html"

OUT_MISSING = DATA / "link_graph_missing_sources_20261022.tsv"
OUT_MISSING_ALIASES = DATA / "link_graph_missing_aliases_20261022.tsv"
OUT_AUDIT = DATA / "global_pagerank_input_audit_20261022.json"


def loose_key(url: str) -> str | None:
    """用于跨旧/新库比对：忽略 http/https、www.、默认端口和尾斜杠差异。

    这不是写回数据库的 canon，只用于判断“同一页是否已经有一份 HTML 映射”。
    """
    norm = urlnorm.normalize(url)
    if not norm:
        return None
    parts = urlsplit(norm)
    host = (parts.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    path = parts.path or "/"
    query = parts.query
    return f"{host}{path}" + (f"?{query}" if query else "")


def read_pages() -> tuple[dict[str, tuple[str, str]], int, int]:
    by_key: dict[str, tuple[str, str]] = {}
    exact = 0
    dup = 0
    with open(PAGES, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            url = row["url"]
            exact += 1
            key = loose_key(url)
            if not key:
                continue
            if key in by_key:
                dup += 1
            else:
                by_key[key] = (url, row.get("title", ""))
    return by_key, exact, dup


def read_index() -> tuple[dict[str, str], int]:
    by_key: dict[str, str] = {}
    exact = 0
    with open(PAGES_INDEX, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            exact += 1
            key = loose_key(row["url"])
            if key:
                by_key.setdefault(key, row["content_sha1"])
    return by_key, exact


def read_current_db() -> tuple[dict[str, str], dict[str, int], dict[str, str], dict[str, int]]:
    uri = f"file:{DB}?mode=ro&immutable=1"
    conn = sqlite3.connect(uri, uri=True, timeout=30.0)
    try:
        done: dict[str, str] = {}
        for canon, path in conn.execute(
                "SELECT u.canon, p.content_path FROM page p JOIN url u ON u.id=p.url_id"):
            key = loose_key(canon)
            if key:
                done.setdefault(key, path)

        redirects: dict[str, str] = {}
        for src, dst in conn.execute(
                "SELECT u.canon, t.canon FROM url u JOIN url t ON t.id=u.redirect_to"
                " WHERE u.redirect_to IS NOT NULL"):
            key = loose_key(src)
            if key:
                redirects[key] = dst

        stats = {
            "url_rows": conn.execute("SELECT COUNT(*) FROM url").fetchone()[0],
            "done_rows": conn.execute("SELECT COUNT(*) FROM page").fetchone()[0],
            "link_rows": conn.execute("SELECT COUNT(*) FROM link").fetchone()[0],
            "link_sources": conn.execute("SELECT COUNT(DISTINCT src) FROM link").fetchone()[0],
            "redirect_rows": conn.execute("SELECT COUNT(*) FROM url WHERE redirect_to IS NOT NULL").fetchone()[0],
        }
        states = dict(conn.execute("SELECT state, COUNT(*) FROM url GROUP BY state ORDER BY state"))
        return done, stats, redirects, states
    finally:
        conn.close()


def read_aliases(success_keys: set[str]) -> tuple[dict[str, tuple[str, str]], int]:
    aliases: dict[str, tuple[str, str]] = {}
    exact = 0
    with open(PAGES_ALIASES, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            exact += 1
            key = loose_key(row["url"])
            if key and key not in success_keys:
                aliases.setdefault(key, (row["url"], row.get("title", "")))
    return aliases, exact


def read_old_metrics(missing_urls: set[str], missing_alias_urls: set[str]) -> dict:
    """从旧 pagerank_full.csv 读取缺失页/别名在旧图中的 PR 与度数。"""
    out = {
        "total_pr": 0.0, "total_in": 0, "total_out": 0,
        "missing_pr": 0.0, "missing_in": 0, "missing_out": 0,
        "missing_out_zero": 0, "missing_in_zero": 0,
        "alias_pr": 0.0, "alias_in": 0, "alias_out": 0,
        "metrics": {}, "alias_metrics": {},
    }
    if not PAGERANK_FULL.exists():
        return out
    with open(PAGERANK_FULL, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            url = row["url"]
            pr = float(row["pagerank"])
            indeg = int(row["in_degree"])
            outdeg = int(row["out_degree"])
            out["total_pr"] += pr
            out["total_in"] += indeg
            out["total_out"] += outdeg
            if url in missing_urls:
                item = (pr, indeg, outdeg)
                out["metrics"][url] = item
                out["missing_pr"] += pr
                out["missing_in"] += indeg
                out["missing_out"] += outdeg
                out["missing_out_zero"] += outdeg == 0
                out["missing_in_zero"] += indeg == 0
            if url in missing_alias_urls:
                item = (pr, indeg, outdeg)
                out["alias_metrics"][url] = item
                out["alias_pr"] += pr
                out["alias_in"] += indeg
                out["alias_out"] += outdeg
    return out


def write_tsv(path: Path, rows: list[tuple[str, str]], header: tuple[str, str]) -> str:
    import hashlib

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(header)
        w.writerows(rows)
    return hashlib.sha1(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只打印，不写清单/JSON")
    args = ap.parse_args()

    t0 = time.time()
    old, old_exact, old_dup_loose = read_pages()
    print(f"pages.csv：{old_exact:,} 行；宽松身份 {len(old):,}；宽松重复 {old_dup_loose:,}")

    index, index_exact = read_index()
    print(f"pages_index.csv：{index_exact:,} 行；可用宽松映射 {len(index):,}")

    done, db_stats, redirects, states = read_current_db()
    print(f"当前库：{db_stats['url_rows']:,} URL / {db_stats['done_rows']:,} done；"
          f"link {db_stats['link_rows']:,} 条，来源页 {db_stats['link_sources']:,}")

    old_keys = set(old)
    done_keys = set(done)
    index_keys = set(index)
    available = index_keys | done_keys
    missing_keys = old_keys - available
    new_done_keys = done_keys - old_keys

    aliases, aliases_exact = read_aliases(old_keys)
    missing_alias_keys = set(aliases) - set(redirects)

    html_files = sum(1 for _ in HTML.glob("*/*.html"))

    missing_urls = {old[k][0] for k in missing_keys}
    missing_alias_urls = {aliases[k][0] for k in missing_alias_keys}
    old_metrics = read_old_metrics(missing_urls, missing_alias_urls)

    def source_row(url: str, title: str) -> tuple[str, str, str, str, str]:
        pr, indeg, outdeg = old_metrics["metrics"].get(url, (0.0, 0, 0))
        return (url, title, f"{pr:.6f}", str(indeg), str(outdeg))

    def alias_row(url: str, title: str) -> tuple[str, str, str, str, str]:
        pr, indeg, outdeg = old_metrics["alias_metrics"].get(url, (0.0, 0, 0))
        return (url, title, f"{pr:.6f}", str(indeg), str(outdeg))

    # 按旧出度、旧 PR 降序：补抓时优先恢复真正会把权重传出去的页面。
    missing_rows = sorted(
        (source_row(*old[k]) for k in missing_keys),
        key=lambda row: (-int(row[4]), -float(row[2]), row[0]),
    )
    alias_rows = sorted(
        (alias_row(*aliases[k]) for k in missing_alias_keys),
        key=lambda row: (-int(row[4]), -float(row[2]), row[0]),
    )

    audit = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S%z"),
        "inputs": {
            "pages": str(PAGES.relative_to(ROOT)),
            "pages_aliases": str(PAGES_ALIASES.relative_to(ROOT)),
            "pages_index": str(PAGES_INDEX.relative_to(ROOT)),
            "crawl_db": str(DB.relative_to(ROOT)),
            "html_dir": str(HTML.relative_to(ROOT)),
        },
        "old_success": {"exact": old_exact, "loose": len(old), "loose_duplicates": old_dup_loose},
        "old_index": {"exact": index_exact, "loose": len(index)},
        "current_db": {**db_stats, "states": states},
        "html_files": html_files,
        "coverage": {
            "old_success_covered": len(old_keys & available),
            "old_success_missing": len(missing_keys),
            "old_success_coverage_pct": round(100.0 * len(old_keys & available) / len(old_keys), 2),
            "old_covered_by_index": len(old_keys & index_keys),
            "old_covered_by_current_db": len(old_keys & done_keys),
            "new_done_loose": len(new_done_keys),
        },
        "aliases": {
            "pages_with_aliases_exact": aliases_exact,
            "old_alias_loose": len(aliases),
            "current_redirect_loose": len(redirects),
            "old_alias_covered": len(set(aliases) & set(redirects)),
            "old_alias_missing": len(missing_alias_keys),
        },
        "old_graph_impact": {
            "missing_old_pr_pct": round(100.0 * old_metrics["missing_pr"] / old_metrics["total_pr"], 3)
            if old_metrics["total_pr"] else None,
            "missing_old_out_degree_pct": round(100.0 * old_metrics["missing_out"] / old_metrics["total_out"], 3)
            if old_metrics["total_out"] else None,
            "missing_old_in_degree_pct": round(100.0 * old_metrics["missing_in"] / old_metrics["total_in"], 3)
            if old_metrics["total_in"] else None,
            "missing_sources_with_out_degree": len(missing_keys) - old_metrics["missing_out_zero"],
            "missing_sources_zero_out_degree": old_metrics["missing_out_zero"],
            "missing_sources_zero_in_degree": old_metrics["missing_in_zero"],
            "missing_alias_pr_pct": round(100.0 * old_metrics["alias_pr"] / old_metrics["total_pr"], 3)
            if old_metrics["total_pr"] else None,
            "network_refetch_estimate": len(missing_keys) - old_metrics["missing_out_zero"] + len(missing_alias_keys),
        },
        "outputs": {},
        "note": "缺出链的页面不能直接算全局 PageRank；补齐这些 URL 的出链即可，无需重爬全部成功页。",
    }

    if not args.dry_run:
        sha_sources = write_tsv(
            OUT_MISSING, missing_rows, ("url", "title", "old_pagerank", "in_degree", "out_degree"))
        sha_aliases = write_tsv(
            OUT_MISSING_ALIASES, alias_rows, ("url", "title", "old_pagerank", "in_degree", "out_degree"))
        audit["outputs"] = {
            str(OUT_MISSING.relative_to(ROOT)): {
                "rows": len(missing_rows), "sha1": sha_sources,
            },
            str(OUT_MISSING_ALIASES.relative_to(ROOT)): {
                "rows": len(alias_rows), "sha1": sha_aliases,
            },
        }
        OUT_AUDIT.write_text(
            json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已写：{OUT_MISSING.relative_to(ROOT)}（{len(missing_rows):,} 行）")
        print(f"已写：{OUT_MISSING_ALIASES.relative_to(ROOT)}（{len(alias_rows):,} 行）")
        print(f"已写：{OUT_AUDIT.relative_to(ROOT)}")

    c = audit["coverage"]
    print(f"旧成功页覆盖：{c['old_success_covered']:,}/{len(old_keys):,} = "
          f"{c['old_success_coverage_pct']:.2f}%；缺出链 {c['old_success_missing']:,}")
    print(f"旧别名：{audit['aliases']['old_alias_loose']:,}；缺 redirect 目标 "
          f"{audit['aliases']['old_alias_missing']:,}")
    imp = audit["old_graph_impact"]
    if imp["missing_old_pr_pct"] is not None:
        print(f"旧图影响：PR 质量 {imp['missing_old_pr_pct']:.2f}% / "
              f"出边 {imp['missing_old_out_degree_pct']:.2f}% / "
              f"入边 {imp['missing_old_in_degree_pct']:.2f}%")
        print(f"需联网补出链/别名：{imp['network_refetch_estimate']:,}；"
              f"旧出度为 0 可跳过：{imp['missing_sources_zero_out_degree']:,}")
    print(f"本地 HTML 文件：{html_files:,}")
    print(f"完成，用时 {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
