# H11.2 报告（2026-11-25）

**结论**：预热词表改为静态文件，`server.py` 不再引用 `queries_dev`/`h2_time_cases`/`h7_3_cases`；冷态 P95 `705.806 ms` 未过门（按约定只记录），热态 `421.275 ms` 通过，回归全绿。
- 静态词表：`rag/current/warmup_terms.txt`，`164` 行去重（`5f03a9f5…`）；词表预热 `164` 词、`155` df、`1051.298 ms`，文件缺失/为空时跳过并打日志。
- 冷态：P50 `470.961` / P95 `705.806` / max `743.368 ms`，3/10 超 500（dev-002 `743.368`、dev-011 `659.896`、dev-005 `653.466`）。
- 热态：P50 `335.756` / P95 `421.275` / max `444.225 ms`，0/10 超 500；冷热 10 条与 3 条预热 query 无交集。
- 启动：含预热 `6.487 s`（<10 s）；`RAG_WARMUP=0` 启动 `597.703 ms`，日志含 `WARMUP skipped RAG_WARMUP=0`；日志 key 命中 0。
- 回归：dev doc17 `14/17`、MRR `0.5343`；时间专项 `10/10` 与 H5e 一致；F0 `4/4`（001/006/008/024）。
- 验收 grep：`rg -n "queries_dev|h2_time_cases|h7_3_cases" rag/current/server.py` 无输出。
- 已知边界：冷态 P95 与 H11.1 `844.307 ms` 同量级但未过 500 ms 门；热态 `421.275 ms` 与 H11.1 `409.830 ms` 相近。演示前先 warm 一轮。
- 复跑压测：`~/search3_venv/bin/python rag/h11_2/h11_2_bench.py`
- 复跑回归：`~/search3_venv/bin/python rag/h11_2/h11_2_regress.py`
- 启动服务：`bash rag/current/run.sh --port 8765`
- 哈希复验：`find rag -name SHA256SUMS -execdir sha256sum -c SHA256SUMS \;`
- 未改排序/评分/时间语义/prompt/judge/索引/sidecar；未读 `queries_test.jsonl`；全仓哈希 `422/422`（有效条目，注释行 1）。
