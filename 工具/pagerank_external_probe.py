#!/usr/bin/env python3
"""量化"排除站外链接"对 PageRank 的影响（只读，不写库）。

    python3 工具/pagerank_external_probe.py

做三件事：
  1. 统计站外链接规模：站外链接出现次数 / 站内边数、有多少页"只指向站外"（站内零出边）
  2. 估算"流向站外的 PR 质量比例"（按每页的 站外出度/(站内出度+站外出度) 加权）
  3. 两种处理下各算一遍 PR 并比较排名：
       A 现状：站外边直接丢弃 → 这些页变成悬挂节点 → 质量按标准做法均分给所有节点
       B 替代：站外边接到"黑洞"（不回流）→ 这部分质量直接消失，最后整体重新归一化
     输出 Spearman 秩相关、Top-K 重合度、最大相对偏差。
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crawler import pagerank as PR  # noqa: E402

DB = ROOT / "crawler" / "data" / "crawl.sqlite"
DAMPING = 0.85
TOL = 1e-8
MAX_ITER = 200


def iterate(n, src, dst, inv, redist_mask, vanish_mask):
    """redist_mask 的质量均分给所有节点；vanish_mask 的质量直接丢出系统。"""
    r = np.ones(n, dtype=np.float64)
    for it in range(1, MAX_ITER + 1):
        keep_mass = float(r[redist_mask].sum())
        contrib = r[src] * inv[src]
        mass = np.bincount(dst, weights=contrib, minlength=n)
        new = (1.0 - DAMPING) + DAMPING * (mass + keep_mass / n)
        delta = float(np.abs(new - r).sum())
        r = new
        if delta < TOL * n:
            break
    return r, it


def main() -> int:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    g = PR.build_graph(conn, verbose=True)
    n, src, dst, alias_pos = g["n"], g["src"], g["dst"], g["alias_pos"]

    # url_id -> 代表节点 -> 稠密下标（不能用 build_graph 返回的 alias_pos：
    # 那个数组是按 url 表的行序，不是按 id 下标）
    span = int(conn.execute("SELECT MAX(id) FROM url").fetchone()[0]) + 1
    rep = np.arange(span, dtype=np.int64)
    for a, b in conn.execute("SELECT id, redirect_to FROM url WHERE redirect_to IS NOT NULL"):
        if b is not None and 0 <= a < span and 0 <= b < span:
            rep[a] = b
    pos_of_rep = np.full(span, -1, dtype=np.int64)
    pos_of_rep[g["ids"]] = np.arange(n, dtype=np.int64)

    ext = np.zeros(n, dtype=np.int64)
    rows = 0
    for s, tot in conn.execute("SELECT src, SUM(n) FROM link_ext GROUP BY src"):
        p = pos_of_rep[rep[s]] if 0 <= s < span else -1
        if p >= 0:
            ext[p] += int(tot or 0)
            rows += int(tot or 0)
    out_int = np.bincount(src, minlength=n).astype(np.int64)
    out_all = out_int + ext
    has_ext = ext > 0
    only_ext = (out_int == 0) & has_ext
    dangling_all = out_int == 0

    print(f"\n[1] 规模：站内边 {src.size} 条 / 站外链接出现 {rows} 次"
          f"（站外/站内 = {100.0*rows/src.size:.1f}%）")
    print(f"    有站外链接的页面 {int(has_ext.sum())}（{100.0*has_ext.mean():.1f}%）；"
          f"其中站内零出边、只因站外才悬挂的 {int(only_ext.sum())} 页")
    print(f"    悬挂节点（站内零出边）合计 {int(dangling_all.sum())}"
          f"（{100.0*dangling_all.mean():.1f}%），其中 {int(only_ext.sum())} 页是站外造成的")

    outdeg = out_int.astype(np.float64)
    inv = np.zeros(n, dtype=np.float64)
    np.divide(1.0, outdeg, out=inv, where=out_int > 0)

    prA, itA = iterate(n, src, dst, inv, dangling_all, np.zeros(n, bool))
    prB, itB = iterate(n, src, dst, inv, dangling_all & ~only_ext, only_ext)
    prB = prB * (n / prB.sum())          # B 有质量外泄，整体重新归一化后再比排名
    print(f"\n[2] 迭代：A {itA} 轮 / B {itB} 轮；ΣPR  A={prA.sum():.0f}  B(归一化前)={prB.sum()/ (n/prB.sum()):.0f}")

    leak = float((prA * (ext / np.maximum(out_all, 1))).sum())
    print(f"    估计流向站外的 PR 质量：{100.0*leak/prA.sum():.2f}%（按每页站外占比加权）")

    ra = np.argsort(np.argsort(prA))
    rb = np.argsort(np.argsort(prB))
    print(f"\n[3] 排名一致性：Spearman = {np.corrcoef(ra, rb)[0,1]:.6f}")
    for k in (10, 100, 1000, 10000):
        inter = len(set(np.argsort(-prA)[:k]) & set(np.argsort(-prB)[:k]))
        print(f"    Top-{k:<6d} 重合 {inter}/{k}（{100.0*inter/k:.1f}%）")
    rel = np.abs(prA - prB) / np.maximum(prA, 1e-12)
    print(f"    单点 PR 相对偏差：中位 {100*np.median(rel):.3f}%，"
          f"p99 {100*np.percentile(rel,99):.1f}%，最大 {100*rel.max():.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
