# D0 接口契约

- 基址：`http://127.0.0.1:<port>`（默认 8765，仅本机）。
- `GET /health` → `200 {status, doc_count, index_path, version}`。
- `GET /search?q=...&top=10` → `200 {query, top, took_ms, results:[{rank,url,title,sha1,pagerank,score,snippet}]}`。
- 参数：`q` 去空白后 1–512 字符；空/全空白/超长 → 400。`top` 缺省 10，整数 1–50；非整数、<1、>50 → 400。
- 未知路径 → 404；索引不可读/检索失败 → 503。
- 错误体：`{"error":{"code","message"}}`；code 为 `bad_request` / `not_found` / `index_unavailable` / `search_failed`。
- 检索口径：Run A 基线 BM25，`title=3, body=1, alpha=0`；结果按 `sha1` 去重；查询期不做 8-gram；`score=-bm25`，越高越好。
- `snippet`：`para.sqlite` 中该 sha1 的首段前 200 字符；进程内 LRU 5,000；无段落回退 `title`。
- 日志：`~/search3_work/rag/logs/d0_access.jsonl`（JSONL，每请求一行）。
- 版本：`d0.1-20261121`。
