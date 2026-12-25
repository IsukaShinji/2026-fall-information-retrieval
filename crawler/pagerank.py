"""PageRank：在 `crawl.sqlite` 的**站内图**上做幂迭代（作业 1 的第二半）。

取数口径（严格按笔记 §17 / §22-7 / §8，别改）：

- **节点** = `url` 表里的全部 URL。pending / failed / skipped 也在内 —— 它们有入边、
  没出边，就是**悬挂节点**，必须按标准处理，否则 PR 总和会塌。
- **边** = `link` 表。`n`（同一页里同一目标出现的次数）**不参与**计算：出度 C(A) 的
  语义是"去重后的出链数"，把 n 当权重是错的。站外链接（`link_ext`）**不参与**。
- **重定向先折叠**：`redirect_to` 链（实测有 http→https→www 两跳）先收缩到**代表节点**，
  入边并入代表节点；代表节点自己不是别名。折叠后重复边去重、自环丢弃。
  别名节点不单独参与迭代，最终结果里 `PR(别名) = PR(代表)` —— 这正是
  §17 说的"A 301→B 时 A 仍是独立节点，但算 PR 前把 A 收缩到 B"，查询侧拿到老 URL
  也应该得到老地址对应页面的分数。
- **公式用 Brin98 原文**：`PR(A) = (1-d) + d · Σ PR(Ti)/C(Ti)`，d = 0.85。
  这个写法下 `Σ PR = 代表节点数`（不是 1），好处是每节点的基准值就是 1.0，谁高于平均一眼可见。
- 悬挂节点的 PR 均分给全部节点（等价于加一组指向所有节点的虚拟边）。

幂迭代用 numpy：每轮就是一次 `bincount`，千万条边约几十毫秒，不需要 scipy 的 CSR。
"""
from __future__ import annotations

import logging
import time

import numpy as np

log = logging.getLogger("crawler")


def _load_edges(conn) -> tuple[np.ndarray, np.ndarray]:
    total = int(conn.execute("SELECT COUNT(*) FROM link").fetchone()[0])
    src = np.fromiter((r[0] for r in conn.execute("SELECT src FROM link")),
                      dtype=np.int64, count=total)
    dst = np.fromiter((r[0] for r in conn.execute("SELECT dst FROM link")),
                      dtype=np.int64, count=total)
    return src, dst


def _redirect_map(conn) -> tuple[dict[int, int], int]:
    """把重定向链收缩成"直接指向最终节点"的映射（跳数很少，直接路径压缩）。"""
    direct = {int(a): int(b) for a, b in
              conn.execute("SELECT id, redirect_to FROM url WHERE redirect_to IS NOT NULL")
              if b is not None}
    folded = 0
    for start in list(direct):
        seen, cur = set(), start
        while cur in direct and cur not in seen:
            seen.add(cur)
            cur = direct[cur]
        if cur != start:
            folded += 1
        direct[start] = cur
    return direct, folded


def build_graph(conn, fold_redirects: bool = True, verbose: bool = True) -> dict:
    """读图并折到"代表节点"，返回用于幂迭代的稠密编号。

    索引方式：内部用数组下标（0..n-1，只含代表节点）；`alias_pos[url_id]` 给出
    每个 URL（含别名）对应的下标，方便把结果写回每一行。
    """
    t0 = time.time()
    n_url = int(conn.execute("SELECT COUNT(*) FROM url").fetchone()[0])
    empty = {"n": 0, "src": np.empty(0, np.int64), "dst": np.empty(0, np.int64),
             "ids": np.empty(0, np.int64), "alias_pos": np.empty(0, np.int64),
             "raw_edges": 0, "edges": 0, "folded": 0, "n_url": 0}
    if not n_url:
        return empty
    max_id = int(conn.execute("SELECT MAX(id) FROM url").fetchone()[0])
    span = max_id + 1
    all_ids = np.fromiter((r[0] for r in conn.execute("SELECT id FROM url")),
                          dtype=np.int64, count=n_url)

    # 1) 别名 → 代表节点
    rep = np.arange(span, dtype=np.int64)
    folded = 0
    if fold_redirects:
        direct, folded = _redirect_map(conn)
        for a, b in direct.items():
            if 0 <= a < span and 0 <= b < span:
                rep[a] = b
    reps = np.unique(rep[all_ids])
    pos = np.full(span, -1, dtype=np.int64)
    pos[reps] = np.arange(reps.size, dtype=np.int64)
    n = int(reps.size)

    # 2) 边：折到代表节点并重新编号，再去重、丢自环
    src, dst = _load_edges(conn)
    raw_edges = int(src.size)
    if raw_edges:
        if fold_redirects:
            src, dst = rep[src], rep[dst]
        src, dst = pos[src], pos[dst]
        keep = src != dst
        src, dst = src[keep], dst[keep]
        key = src * n + dst                     # n ≤ 千万级，int64 不会溢出
        uniq = np.unique(key)
        src, dst = (uniq // n).astype(np.int64), (uniq % n).astype(np.int64)

    if verbose:
        log.info("图装载：%d 个 URL → %d 个代表节点 / %d 条边"
                 "（原始 %d 条，重定向折叠 %d 个别名，去重去自环后 %d 条），耗时 %.1fs",
                 n_url, n, int(src.size), raw_edges, folded, int(src.size),
                 time.time() - t0)
    return {"n": n, "src": src, "dst": dst, "ids": reps,
            "alias_pos": pos[rep[all_ids]], "raw_edges": raw_edges,
            "edges": int(src.size), "folded": folded, "n_url": n_url}


def pagerank(n: int, src: np.ndarray, dst: np.ndarray, damping: float = 0.85,
             tol: float = 1e-8, max_iter: int = 200,
             verbose: bool = False) -> tuple[np.ndarray, int, float]:
    """幂迭代。返回 (pr, 迭代轮数, 最后一步的 L1 变化量)。"""
    r = np.ones(n, dtype=np.float64)
    if n == 0:
        return r, 0, 0.0
    outdeg = np.bincount(src, minlength=n).astype(np.float64)
    dangling = outdeg == 0
    inv = np.zeros(n, dtype=np.float64)
    np.divide(1.0, outdeg, out=inv, where=~dangling)
    delta = float("inf")
    it = 0
    for it in range(1, max_iter + 1):
        dangling_mass = float(r[dangling].sum())
        contrib = r[src] * inv[src]
        mass = np.bincount(dst, weights=contrib, minlength=n)
        new = (1.0 - damping) + damping * (mass + dangling_mass / n)
        delta = float(np.abs(new - r).sum())
        r = new
        if verbose and (it % 10 == 0 or delta < tol * n):
            log.info("  第 %d 轮：L1 变化 %.6g（阈值 %.3g）", it, delta, tol * n)
        if delta < tol * n:
            break
    return r, it, delta


def compute(store, damping: float = 0.85, tol: float = 1e-8, max_iter: int = 200,
            fold_redirects: bool = True, verbose: bool = True) -> dict:
    """读图 → 迭代 → 把每个 URL 的 PR 写回 `pagerank` 表。返回统计字典。"""
    graph = build_graph(store.conn, fold_redirects=fold_redirects, verbose=verbose)
    n = graph["n"]
    if not n:
        raise RuntimeError("库里还没有 URL，先抓点东西再算 PageRank")
    t0 = time.time()
    pr, iters, delta = pagerank(n, graph["src"], graph["dst"], damping=damping,
                               tol=tol, max_iter=max_iter, verbose=verbose)
    cost = time.time() - t0
    outdeg = np.bincount(graph["src"], minlength=n)
    indeg = np.bincount(graph["dst"], minlength=n)

    # 写回：每个 URL 一行；别名与代表同分（§17 的"身份折叠"语义）
    alias_pos = graph["alias_pos"]
    all_ids = np.fromiter((r[0] for r in store.conn.execute("SELECT id FROM url")),
                          dtype=np.int64, count=graph["n_url"])
    rows = [(int(uid), float(pr[p]), int(indeg[p]), int(outdeg[p]))
            for uid, p in zip(all_ids, alias_pos)]
    store.save_pagerank(rows)

    stats = {
        "urls": graph["n_url"], "graph_nodes": n, "edges": graph["edges"],
        "raw_edges": graph["raw_edges"], "folded_aliases": graph["folded"],
        "iterations": iters, "l1_delta": delta, "damping": damping,
        "seconds": round(cost, 2), "sum_pr_reps": float(pr.sum()),
        "sum_pr_rows": float(pr[alias_pos].sum()),
        "max_pr": float(pr.max()), "mean_pr": float(pr.mean()),
        "dangling": int((outdeg == 0).sum()),
        "top1_pct_share": float(np.sort(pr)[::-1][: max(1, n // 100)].sum() / pr.sum()),
    }
    log.info("PageRank 完成：%d 个 URL / %d 个代表节点 / %d 条边 / %d 轮 / %.1fs",
             stats["urls"], n, stats["edges"], iters, cost)
    log.info("  ΣPR = %.1f（应 ≈ 代表节点数 %d）；悬挂节点 %d 个（%.1f%%）；"
             "PR 最高的 1%% 节点拿走 %.1f%%（重尾检查）",
             stats["sum_pr_reps"], n, stats["dangling"],
             100.0 * stats["dangling"] / max(1, n), 100.0 * stats["top1_pct_share"])
    return stats
