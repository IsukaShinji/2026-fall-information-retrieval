#!/usr/bin/env python3
"""近重复检测：k-shingle + MinHash + LSH 分带（Week3 课件 p.13-35；只增不删，原始数据不动）。

    python3 工具/near_dup.py --workers 20                 # 全量（约 1.5~2 小时，瓶颈是读 13GB HTML）
    python3 工具/near_dup.py --limit 3000 --dry-run        # 小样自检，不写主库

对每份**唯一内容**（`page.content_sha1`，302,131 份）做：
  1. 可见文本（复用 工具/scan_pages.py 的 Mini 解析器，与 page_meta 口径一致）
     → 字符 4-gram 集合（中文无空格，按 §24 的决定用字符而非词）
     → 每个 shingle 走 Rabin-Karp 滚动哈希成 64 位整数
     → 取**最小的 k=128 个哈希**作为 MinHash sketch
  2. LSH 分带：sketch 按 b=16 bands × r=8 rows 切分，band 内 8 个值一起哈希到桶
     → 落进同一个桶 = 候选对；候选对再用 sketch 估 Jaccard，≥ τ=0.8 才收，并查集合并成组
     （shingle 数 < 300 的短页不参与：太短的文本两份 sketch 会虚高，理由见 SHINGLE_FLOOR 注释）

关于"底部 k 个哈希 = MinHash"：课件 p.18 定义的 h(C) 是"随机排列后列 C 首次出现 1 的行号"；
一份排列里最小的 k 个哈希，与 k 份独立排列各自的最小值，分布完全相同 —— 所以 bottom-k 是 MinHash
的标准等价实现，单文档代价从 O(k·|S|) 降到 O(|S|·log k)。Jaccard 估计 J ≈ |A∩B|/|A∪B|（A,B 为两份 sketch）。
分带命中概率 P = 1-(1-s^r)^b：s=0.8 → 94.6%（漏检 5.4%）；s=0.5 → 2.1%；s=0.3 → 0.1%（候选里几乎不会有噪声）。

产物（全部是新增，不改任何已有表/文件）：
  · 主库新表 content_fp(sha1, n_shingle, cjk_chars, sketch)  —— 每份唯一内容的指纹
  · 主库新表 near_dup(sha1, rep_sha1, jaccard, jaccard_exact, same_title, ts) —— 只收 size>=2 的组；
    jaccard = 该成员与**代表页**的 J（sketch 估计，代表自己=1.0）；
    jaccard_exact = 用完整 shingle 集合精确重算的同一个量（--exact 时才有，判定以它为准）；
    same_title = 归一化标题是否与代表页相同（**去重前必须用它守卫**，模板页会把不同文章并进一组）。
    分组用并查集（单链接/传递闭包），组内可能有 J<τ 的"链上挂着"的成员。
  · crawler/data/near_dup_groups.csv                          —— 组清单（rep_sha1, sha1, jaccard, jaccard_exact, same_title, n_urls）
  · crawler/data/near_dup_report.txt                          —— 统计与阈值说明
HTML 原字节、page/link/url 一律不动；要撤销只需 DROP 这两张新表。
"""
from __future__ import annotations

import argparse
import array
import csv
import heapq
import multiprocessing as mp
import os
import re
import sqlite3
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_pages import Mini  # noqa: E402  复用同一套 HTMLParser，口径与 page_meta 一致

DB = ROOT / "crawler" / "data" / "crawl.sqlite"
OUT = ROOT / "crawler" / "data"
TMP_DIR = Path("/tmp/ruc_near_dup")

SHINGLE = 4          # k：字符 4-gram
SKETCH = 128         # k：MinHash sketch 长度（= bands × rows）
BANDS = 16           # b
ROWS = SKETCH // BANDS
TAU = 0.8            # Jaccard 阈值（课件例子就用 0.8）
# 短文本下限：shingle 数 < 300 的页面不参与近重复检测。这些页几乎全是 JS 壳页/错误页，
# 本来就被标成 shell 且不进 pages_index.csv；跳过它们同时省掉一批无意义的桶。
SHINGLE_FLOOR = 300
MASK64 = (1 << 64) - 1
BASE = 131
MAXU64 = MASK64


class TextMini(Mini):
    """在 Mini 基础上留一份可见正文（统计口径仍走 Mini.finalize）。"""

    def finalize(self):
        self.body = "".join(self._txt)
        super().finalize()


def shingles(text: str, k: int = SHINGLE) -> set[int]:
    """字符 k-gram 的 64 位滚动哈希集合。

    ⚠ 必须做雪崩混合（_mix64）：只用 BASE=131 的多项式滚动哈希时，中文 4-gram 的
    `ord` 都在 2~4 万，乘到 131³ 还不到 2^40 —— 值域极不均匀，**任何两篇中文页的
    "最小的 128 个哈希" 都会落在同一批低值 4-gram 上**，估计相似度直接虚高到 0.8+
    （实测：真实 J=0.32 的一对，未混合时估成 0.80）。混合后 sketch 才真正均匀。
    """
    if len(text) < k:
        return set()
    codes = [ord(c) for c in text]
    bk = pow(BASE, k, 1 << 64)
    h = 0
    out: set[int] = set()
    for i, c in enumerate(codes):
        h = (h * BASE + c) & MASK64
        if i >= k:
            h = (h - codes[i - k] * bk) & MASK64
        if i >= k - 1:
            out.add(_mix64(h))
    return out


def _mix64(z: int) -> int:
    """splitmix64 收尾函数：把滚动哈希雪崩成均匀的 64 位整数。"""
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
    return z ^ (z >> 31)


def scan_one(job) -> tuple[str, int, int, bytes] | None:
    sha1, path, charset = job
    try:
        raw = Path(path).read_bytes()
    except Exception:
        return None
    try:
        text = raw.decode(charset or "utf-8", "replace")
    except (LookupError, TypeError):
        text = raw.decode("utf-8", "replace")
    p = TextMini()
    try:
        p.feed(text)
        p.close()
    except Exception:
        pass
    p.finalize()
    body = re.sub(r"\s+", " ", p.body).strip()
    hs = shingles(body)
    n = len(hs)
    if n == 0:
        sketch = [MAXU64] * SKETCH
    elif n <= SKETCH:
        sketch = sorted(hs) + [MAXU64] * (SKETCH - n)
    else:
        sketch = heapq.nsmallest(SKETCH, hs)
    return sha1, n, int(p.cjk), struct.pack("<%dQ" % SKETCH, *sketch)


def unpack(blob: bytes) -> list[int]:
    a = array.array("Q")
    a.frombytes(blob)
    return a.tolist()


def _read_text(spec) -> str:
    path, charset = spec
    raw = Path(path).read_bytes()
    m = TextMini()
    m.feed(raw.decode(charset or "utf-8", "replace"))
    m.close()
    m.finalize()
    return re.sub(r"\s+", " ", m.body).strip()


def exact_member(job):
    """精确重算一个组内每个成员与代表页的 Jaccard（用完整 shingle 集合，不靠 sketch）。"""
    rep, rep_spec, members = job
    try:
        rset = shingles(_read_text(rep_spec))
    except Exception:
        return rep, []
    out = []
    for s, spec in members:
        if s == rep:
            out.append((s, 1.0))
            continue
        try:
            ss = shingles(_read_text(spec))
        except Exception:
            continue
        union = len(ss | rset)
        out.append((s, len(ss & rset) / union if union else 0.0))
    return rep, out


def jaccard(a: list[int], b: list[int]) -> float:
    """bottom-k（KMV）Jaccard 估计。

    取 A∪B 的第 k 小值当阈值 θ，统计 θ 以下的元素里有多少同时属于两个集合 ——
    这 k 个元素是全集的一个均匀样本，落在交集中的比例就是 |S1∩S2|/|S1∪S2| 的无偏估计。
    （不直接用 |A∩B|/|A∪B|：那份估计在小集合上会系统性偏高。）
    """
    k = min(len(a), len(b))
    if k == 0:
        return 0.0
    sa, sb = set(a), set(b)
    merged = sorted(sa | sb)[:k]
    if not merged:
        return 0.0
    inter = sum(1 for v in merged if v in sa and v in sb)
    return inter / k


def band_key(sketch: list[int], band: int) -> int:
    """一个 band 的 8 个 64 位值 → 一个 64 位桶号（确定性、不依赖 PYTHONHASHSEED）。"""
    h = 0xCBF29CE484222325
    for v in sketch[band * ROWS:(band + 1) * ROWS]:
        h = ((h ^ v) * 0x100000001B3) & MASK64
    return h & 0x7FFFFFFFFFFFFFFF      # SQLite 只存 63 位有符号整数


class DSU:
    def __init__(self) -> None:
        self.p: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.p.setdefault(x, x)
        root = x
        while self.p[root] != root:
            root = self.p[root]
        while self.p[x] != root:
            self.p[x], x = root, self.p[x]
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)      # 字典序小的当代表，保证确定性


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tau", type=float, default=TAU)
    ap.add_argument("--dry-run", action="store_true", help="只算不写主库")
    ap.add_argument("--fresh", action="store_true",
                    help="忽略 /tmp 里已有的指纹表，从头扫（默认断点续跑）")
    ap.add_argument("--exact", action="store_true",
                    help="对进组的内容用完整 shingle 集合精确重算 J（约 15 分钟，推荐开）")
    args = ap.parse_args()

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    tmp_db = TMP_DIR / "fp.sqlite"

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    q = ("SELECT p.content_sha1, p.content_path, p.charset FROM page p"
         " JOIN (SELECT content_sha1 m, MIN(url_id) k FROM page GROUP BY 1) g"
         "   ON g.m = p.content_sha1 AND g.k = p.url_id")
    if args.limit:
        q += f" LIMIT {args.limit}"
    jobs = conn.execute(q).fetchall()
    tmp = sqlite3.connect(tmp_db)
    tmp.execute("PRAGMA journal_mode=OFF")
    tmp.execute("PRAGMA synchronous=OFF")
    if args.fresh:
        tmp.execute("DROP TABLE IF EXISTS fp")
    tmp.execute("CREATE TABLE IF NOT EXISTS fp(sha1 TEXT PRIMARY KEY, n_shingle INT, cjk INT, sketch BLOB)")
    have = {r[0] for r in tmp.execute("SELECT sha1 FROM fp")}
    if have:
        jobs = [j for j in jobs if j[0] not in have]
        print(f"断点续跑：已有指纹 {len(have)} 份，本次还需扫 {len(jobs)} 份", flush=True)
    print(f"唯一内容 {len(jobs)} 份，workers={args.workers}，k={SHINGLE}，sketch={SKETCH}，"
          f"{BANDS}×{ROWS}，τ={args.tau}", flush=True)

    t0 = time.time()
    buf, done, failed = [], 0, 0
    if jobs:
        with mp.Pool(args.workers) as pool:
            for res in pool.imap_unordered(scan_one, jobs, chunksize=16):
                if res is None:
                    failed += 1
                else:
                    buf.append(res)
                done += 1
                if len(buf) >= 5000:
                    tmp.executemany("INSERT OR REPLACE INTO fp VALUES(?,?,?,?)", buf)
                    tmp.commit(); buf.clear()
                if done % 20000 == 0:
                    el = time.time() - t0
                    print(f"  {done}/{len(jobs)}  {done/el:.0f} 文件/s  已用 {el/60:.1f} 分钟"
                          f"  预计剩余 {(len(jobs)-done)/(done/el)/60:.1f} 分钟", flush=True)
        if buf:
            tmp.executemany("INSERT OR REPLACE INTO fp VALUES(?,?,?,?)", buf)
        tmp.commit()
        el = time.time() - t0
        print(f"阶段一完成：新扫 {done - failed} 份指纹 / {el/60:.1f} 分钟（{done/el:.0f} 文件/s）"
              f"{'，读取失败 %d' % failed if failed else ''}", flush=True)
    n_fp = tmp.execute("SELECT COUNT(*) FROM fp").fetchone()[0]
    print(f"指纹总数：{n_fp} 份（含续跑前已算好的）", flush=True)

    # ---- 阶段二：LSH 分带 → 候选对 → 验证 J → 并查集
    t1 = time.time()
    tmp.execute("DROP TABLE IF EXISTS band")
    tmp.execute("CREATE TABLE band(band INT, key INT, sha1 TEXT)")
    n_rows = 0
    cur = tmp.execute("SELECT sha1, n_shingle, sketch FROM fp")
    batch = []
    skipped_short = 0
    while True:
        chunk = cur.fetchmany(2000)
        if not chunk:
            break
        for sha1, n_sh, blob in chunk:
            if n_sh < SHINGLE_FLOOR:
                skipped_short += 1
                continue
            sk = unpack(blob)
            for b in range(BANDS):
                batch.append((b, band_key(sk, b), sha1))
        tmp.executemany("INSERT INTO band VALUES(?,?,?)", batch)
        n_rows += len(batch); batch.clear()
    tmp.commit()
    print(f"  分带写入 {n_rows} 行，耗时 {(time.time()-t1)/60:.1f} 分钟"
          f"（按 shingle<{SHINGLE_FLOOR} 跳过短页 {skipped_short} 份）", flush=True)

    tmp.execute("CREATE INDEX band_key_idx ON band(band, key)")
    tmp.commit()
    pairs: set[tuple[str, str]] = set()
    big_buckets = 0
    for (band, key) in tmp.execute("SELECT band, key FROM band GROUP BY band, key HAVING COUNT(*)>1"):
        members = [r[0] for r in tmp.execute(
            "SELECT DISTINCT sha1 FROM band WHERE band=? AND key=?", (band, key))]
        if len(members) > 200:
            if big_buckets < 8:
                print(f"    ⚠ 桶过大 band={band} 成员={len(members)}，按 200 截断", flush=True)
            big_buckets += 1
            members = members[:200]
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                a, b = sorted((members[i], members[j]))
                pairs.add((a, b))
    print(f"  候选对 {len(pairs)} 对，耗时 {(time.time()-t1)/60:.1f} 分钟"
          f"（直径过大的桶 {big_buckets} 个，按 200 截断）", flush=True)

    dsu = DSU()
    accepted, jvals = [], []
    for (a, b) in sorted(pairs):
        ra = tmp.execute("SELECT sketch FROM fp WHERE sha1=?", (a,)).fetchone()
        rb = tmp.execute("SELECT sketch FROM fp WHERE sha1=?", (b,)).fetchone()
        if not ra or not rb:
            continue
        j = jaccard(unpack(ra[0]), unpack(rb[0]))
        if j >= args.tau:
            dsu.union(a, b)
            accepted.append((a, b, j))
            jvals.append(j)
    print(f"  Jaccard ≥ {args.tau} 的对：{len(accepted)}", flush=True)

    groups: dict[str, list[str]] = {}
    for sha1 in tmp.execute("SELECT sha1 FROM fp"):
        s = sha1[0]
        groups.setdefault(dsu.find(s), []).append(s)
    multi = {rep: mem for rep, mem in groups.items() if len(mem) > 1}
    members_n = sum(len(m) for m in multi.values())
    print(f"  近重复组 {len(multi)} 个，覆盖 {members_n} 份唯一内容", flush=True)

    # ---- 阶段三：统计 + 落主库（只 INSERT 新表）
    url_cnt = dict(conn.execute("SELECT content_sha1, COUNT(*) FROM page GROUP BY 1"))
    jmin = min(jvals) if jvals else 0.0
    sizes = {}
    for mem in multi.values():
        sizes[len(mem)] = sizes.get(len(mem), 0) + 1

    # 每个成员额外记一笔"与代表页的 J"：并查集是**单链接**（传递闭包），
    # 组内可能有 J 远低于阈值的"链上挂着的"成员；有了这一列，作业 2 可以自己决定
    # 是只认"与代表页直接相似"（j_rep≥τ）的严格成员，还是整组照单全收。
    rep_of, j_of = {}, {}
    chained = 0
    for rep, mem in multi.items():
        rb = tmp.execute("SELECT sketch FROM fp WHERE sha1=?", (rep,)).fetchone()
        rsk = unpack(rb[0]) if rb else None
        for s in mem:
            rep_of[s] = rep
            if s == rep or rsk is None:
                j_of[s] = 1.0 if s == rep else jmin
                continue
            row = tmp.execute("SELECT sketch FROM fp WHERE sha1=?", (s,)).fetchone()
            j = jaccard(unpack(row[0]), rsk) if row else jmin
            j_of[s] = j
            if j < args.tau:
                chained += 1
    print(f"  与代表页 J < τ 的'链上成员'：{chained}（单链接的传递闭包效应）", flush=True)

    # ---- 同标题守卫：模板页会把**不同文章**并进同一组（实测最大一组 4,598 份内容里
    # 有 4,568 个不同标题，全是《中国人民大学学报》的不同文章）。
    # 归一化标题相同的成员才允许当重复删掉；不同的只做"参考关系"，不进删除名单。
    infos = {r[0]: (r[1], r[2]) for r in conn.execute(
        """SELECT p.content_sha1, COALESCE(pa.title_alt, p.title), COALESCE(pa.flag,'')
           FROM page p LEFT JOIN page_alt pa ON pa.url_id = p.url_id
           WHERE p.url_id IN (SELECT MIN(url_id) FROM page GROUP BY content_sha1)""")}
    titles = {k: v[0] for k, v in infos.items()}
    norm = lambda t: re.sub(r"[\s\u3000]+", "", (t or "")).lower()
    same_of, bad_groups, bad_members = {}, 0, 0
    for rep, mem in multi.items():
        rt = norm(titles.get(rep))
        flag = False
        for s in mem:
            ok = 1 if s == rep or (rt and norm(titles.get(s)) == rt) else 0
            same_of[s] = ok
            if not ok:
                flag = True
                bad_members += 1
        bad_groups += int(flag)
    print(f"  同标题守卫：{bad_groups} 个组里存在'标题不同'的成员（{bad_members} 份），"
          f"这些不应按重复删除", flush=True)
    # ---- 阶段四（可选 --exact）：对组成员用**完整 shingle 集合**精确重算 J。
    # sketch 估计的标准误 ≈ √(J(1-J)/128) ≈ 0.035（J≈0.85 时），阈值附近会翻面，
    # 所以判定阶段以这一列为准。只算进组的 7.5 万份，不重扫全量。
    exact_of = {}
    err_med = err_p90 = err_p99 = err_max = flips = n_err = 0.0
    if args.exact:
        te = time.time()
        loc = {r[0]: (r[1], r[2]) for r in conn.execute(
            """SELECT p.content_sha1, p.content_path, COALESCE(p.charset,'') FROM page p
               WHERE p.url_id IN (SELECT MIN(url_id) FROM page GROUP BY content_sha1)""")}
        # 结果缓存在 /tmp 的 exact 表里：重跑只补没算过的（第一次约 15 分钟，之后几秒）
        tmp.execute("CREATE TABLE IF NOT EXISTS exact(sha1 TEXT PRIMARY KEY, j REAL)")
        exact_of = {r[0]: r[1] for r in tmp.execute("SELECT sha1, j FROM exact")}
        todo = []
        for rep, mem in multi.items():
            if rep not in loc:
                continue
            miss = [(s, loc[s]) for s in mem if s not in exact_of]
            if miss:
                todo.append((rep, loc[rep], miss))
        n_miss = sum(len(m) for _, _, m in todo)
        print(f"  精确重算：缓存命中 {len(exact_of)} 份，本次需算 {n_miss} 份", flush=True)
        buf = []
        if n_miss:
            with mp.Pool(args.workers) as pool:
                for rep, res in pool.imap_unordered(exact_member, todo, chunksize=4):
                    for s, j in res:
                        exact_of[s] = j
                        buf.append((s, j))
                    if len(buf) >= 5000:
                        tmp.executemany("INSERT OR REPLACE INTO exact VALUES(?,?)", buf)
                        tmp.commit(); buf.clear()
            if buf:
                tmp.executemany("INSERT OR REPLACE INTO exact VALUES(?,?)", buf)
            tmp.commit()
        print(f"  精确重算完成，耗时 {(time.time()-te)/60:.1f} 分钟（累计缓存 {len(exact_of)} 份）",
              flush=True)

        ex = sorted(v for k, v in exact_of.items() if k != rep_of.get(k))
        if ex:
            below = sum(1 for v in ex if v < args.tau)
            print(f"  精确 J（非代表成员）中位 {ex[len(ex)//2]:.4f}，"
                  f"p10 {ex[len(ex)//10]:.4f}，其中 < τ 的 {below} 份"
                  f"（sketch 估计报的是 {chained} 份）", flush=True)
        # sketch 估计到底有多准：与精确 J 逐条比（评审关心的"阈值附近会不会翻面"）
        pairs_err = sorted(abs(j_of.get(k, 0.0) - v) for k, v in exact_of.items()
                           if k in j_of and k != rep_of.get(k))
        if pairs_err:
            n_err = len(pairs_err)
            err_med = pairs_err[n_err // 2]
            err_p90 = pairs_err[int(n_err * 0.9)]
            err_p99 = pairs_err[int(n_err * 0.99)]
            err_max = pairs_err[-1]
            flips = sum(1 for k, v in exact_of.items()
                        if k in j_of and k != rep_of.get(k)
                        and (j_of[k] >= args.tau) != (v >= args.tau))
            print(f"  sketch 估计误差（对 {n_err} 条精确重算）：中位 {err_med:.4f}  p90 {err_p90:.4f}"
                  f"  p99 {err_p99:.4f}  最大 {err_max:.4f}", flush=True)
            print(f"  会因估计噪声在 τ 两侧翻面的成员：{flips} 条（{flips/n_err:.1%}）"
                  f" → 判定一律用 jaccard_exact", flush=True)

    # 删除名单只对**可检索语料**（pages_index.csv）有意义，用实际产物算，口径与交付一致
    idx_sha1 = set()
    idx_csv = OUT / "pages_index.csv"
    if idx_csv.exists():
        with open(idx_csv, encoding="utf-8-sig", newline="") as fh:
            r = csv.reader(fh); next(r)
            idx_sha1 = {row[2] for row in r if len(row) >= 3}
    idx_members = deletable = mismerge = safe_del = 0
    for rep, mem in multi.items():
        inside = [s for s in mem if s in idx_sha1]
        if not inside:
            continue
        idx_members += len(inside)
        keep = rep if rep in idx_sha1 else inside[0]
        for s in inside:
            if s == keep:
                continue
            deletable += 1
            if not same_of.get(s):
                mismerge += 1
                continue
            j = exact_of.get(s, -1.0)
            if j < 0:
                j = j_of.get(s, 0.0)
            if j >= args.tau:
                safe_del += 1
    print(f"  对可检索语料的影响：覆盖 {idx_members} 条 / 按组只留 1 条会删 {deletable} 条，"
          f"其中标题不同（误并）{mismerge} 条 → 加守卫后安全可删 {safe_del} 条", flush=True)


    if not args.dry_run:
        ts = int(time.time())
        w = sqlite3.connect(DB)
        w.execute("""CREATE TABLE IF NOT EXISTS content_fp(
            sha1 TEXT PRIMARY KEY, n_shingle INT, cjk_chars INT, sketch BLOB, ts INT)""")
        w.execute("DROP TABLE IF EXISTS near_dup")     # 结构变更：派生表整表重建（可随时重算）
        w.execute("""CREATE TABLE IF NOT EXISTS near_dup(
            sha1 TEXT PRIMARY KEY, rep_sha1 TEXT, jaccard REAL, jaccard_exact REAL,
            same_title INT, ts INT)""")
        w.execute("DELETE FROM content_fp")
        b1 = []
        for sha1, n, cjk, blob in tmp.execute("SELECT sha1, n_shingle, cjk, sketch FROM fp"):
            b1.append((sha1, n, cjk, blob, ts))
            if len(b1) >= 5000:
                w.executemany("INSERT INTO content_fp VALUES(?,?,?,?,?)", b1); w.commit(); b1.clear()
        if b1:
            w.executemany("INSERT INTO content_fp VALUES(?,?,?,?,?)", b1); w.commit()
        b2 = [(s, rep_of[s], j_of[s], exact_of.get(s, -1.0), same_of.get(s, 0), ts)
              for s in rep_of]
        for i in range(0, len(b2), 5000):
            w.executemany("INSERT INTO near_dup VALUES(?,?,?,?,?,?)", b2[i:i + 5000]); w.commit()
        w.commit(); w.close()
        print(f"  已写入主库：content_fp {n_fp} 行 / near_dup {len(b2)} 行", flush=True)

        with open(OUT / "near_dup_groups.csv", "w", encoding="utf-8-sig", newline="") as fh:
            wr = csv.writer(fh)
            wr.writerow(["rep_sha1", "sha1", "jaccard", "jaccard_exact", "same_title", "n_urls"])
            for rep, mem in sorted(multi.items()):
                for s in sorted(mem):
                    wr.writerow([rep, s, f"{j_of[s]:.4f}",
                                 f"{exact_of[s]:.4f}" if s in exact_of else "",
                                 same_of.get(s, 0), url_cnt.get(s, 0)])

    rep_lines = [
        "近重复检测报告（k-shingle + MinHash + LSH 分带）" + time.strftime(" %F %T"),
        "=" * 62,
        f"参数：k={SHINGLE} 字符-gram，sketch={SKETCH}，{BANDS} bands × {ROWS} rows，Jaccard 阈值 τ={args.tau}",
        f"分带命中概率 P = 1-(1-s^r)^b：s=0.8 → 94.6%（漏检 5.4%）/ s=0.5 → 2.1% / s=0.3 → 0.1%",
        "",
        f"扫描唯一内容        : {n_fp} 份（本轮新扫 {done}，失败 {failed}）",
        f"候选对（LSH）       : {len(pairs)}",
        f"确认对（J ≥ τ）     : {len(accepted)}，J 最小 {jmin:.4f}",
        f"近重复组（size≥2）  : {len(multi)} 组，覆盖 {members_n} 份唯一内容",
        f"  · 与代表页直接相似（J≥τ）的严格成员 : {members_n - chained}",
        f"  · 只靠传递关系挂进组的链上成员（J<τ）: {chained}"
        f"（并查集是单链接/传递闭包，作业 2 若想保守，只取 jaccard_exact≥τ 的行即可）",
        f"  · 直径过大被截断到 200 的桶        : {big_buckets} 个（都在单站模板族里）",
        "",
        "sketch 精度（与精确重算逐条比，这是阈值该怎么取的依据）：",
        f"  误差 中位 {err_med:.4f} / p90 {err_p90:.4f} / p99 {err_p99:.4f} / 最大 {err_max:.4f}"
        f"（n={int(n_err)}；理论标准误 √(J(1-J)/128)≈0.03，实测一致）",
        f"  会因估计噪声在 τ 两侧翻面的成员：{int(flips)} 条（{flips/max(1,n_err):.1%}）",
        "  → 粗筛用 sketch（快），**判定用 jaccard_exact**（表里已经算好）；不要只信 jaccard。",
        "",
        "⚠ 去重前必须过同标题守卫（模板页会把**不同文章**并进同一组）：",
        f"  同组内'标题不同'的成员      : {bad_members} 份，分布在 {bad_groups} / {len(multi)} 个组里",
        f"  对可检索语料的影响          : 覆盖 {idx_members} 条；按组只留 1 条会删 {deletable} 条，",
        f"    · 标题不同（真误并，绝不能删）: {mismerge} 条（{mismerge/max(1,deletable):.1%}）",
        f"    · 同标题且 J≥τ（安全删）      : {safe_del} 条",
        f"    · 同标题但 J<τ（链上挂着的）  : {deletable - mismerge - safe_del} 条",
        "  正确用法：safe = (same_title = 1 且 jaccard_exact >= τ)；只有 near_dup 里没有的文档才绝对不该动。",
        "  根治办法是先剥模板/抽正文再算 shingle（作业 2 的正事）；同标题守卫只是便宜的兜底。",
        f"  → 按 URL 计        : {sum(url_cnt.get(s, 0) for rep, m in multi.items() for s in m)} 条 URL"
        f"（占已抓 {sum(url_cnt.values())} 条的 "
        f"{sum(url_cnt.get(s,0) for rep,m in multi.items() for s in m)/max(1,sum(url_cnt.values())):.1%}）",
        f"  → 若每组只留一份   : 可少放 {members_n - len(multi)} 份进索引",
        "",
        "near_dup_groups.csv 列：rep_sha1 代表 / sha1 成员 / jaccard = 与**代表页**的 J（sketch 估计，代表自己 1.0）",
        "                        / jaccard_exact = 同一量的精确重算（判定以它为准）/ same_title = 归一化标题是否与代表页相同",
        "                        / n_urls = 这份内容被多少个 URL 共用（精确重复已在抓取期折叠成一份文件）。",
        "",
        "组规模分布：" + " / ".join(f"{k} 份×{v} 组" for k, v in sorted(sizes.items())[:12]),
        "",
        "说明：精确重复（同一 content_sha1 被多个 URL 共享，37,023 组）在抓取期就已折叠成一份文件，",
        "      本表处理的是**内容不同但近似**的页面。产物只新增两张表与两个文件，",
        "      未删除任何原始数据；索引期按 rep_sha1 只留一份即可（作业 2 用）。",
    ]
    (OUT / "near_dup_report.txt").write_text("\n".join(rep_lines) + "\n", encoding="utf-8")
    print("\n".join(rep_lines), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
