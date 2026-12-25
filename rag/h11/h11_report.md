# H11 报告（2026-11-25）

**结论**：预热已接入且可关闭，启动 `5.779 s`；热态 P95 `423.802 ms`；冷态 P95 `944.775 ms` 未过 `500 ms`，按实际值报告，未调排序。
- 预热：3 条固定 query 跑 `/search` 与 `/ask` 检索路径，并扫描 `fts_idx/fts_docsize`；日志 `WARMUP ok elapsed_ms=5075.475`；`warmup_search_query` 与 `handle_search` 是两份实现，改 `/search` 时需同步。
- 冷态：P50 `492.264 ms` / P95 `944.775 ms` / max `1090.807 ms`；3/10 超 500（dev-002 `1090.807`、dev-005 `766.291`、dev-011 `745.447`）。
- 热态：P50 `343.390 ms` / P95 `423.802 ms` / max `452.832 ms`；0/10 超 500。
- 开关：`RAG_WARMUP=0` 启动 `605.067 ms`，日志仅 `WARMUP skipped`，不执行预热。
- 原因：冷态剩余耗时集中在不同 query 的 FTS OR 计划构建；3 条固定预热无法覆盖任意新 query 的计划，未改排序/评分/时间语义。
- 回归：dev doc17 `14/17`、MRR `0.5343`；时间专项 `10/10`；F0 `4/4`（001/006/008/024）。
- H10：`h10_8765.log` 缺失因 stdout 未重定向；`d0_access.jsonl` 完整且 key/Bearer 命中 `0`。
- 哈希：H11 前全仓 `397/397`；归档后 `405/405`；`current/SHA256SUMS` `5/5`，`h11/SHA256SUMS` `8/8`；双份 server `896c976a…`。
- 复跑压测：`~/search3_venv/bin/python rag/h11/h11_bench.py`
- 复跑回归：`~/search3_venv/bin/python rag/h11/h11_regress.py`
- 启动服务：`bash rag/current/run.sh --port 8765`
- 哈希复验：`find rag -name SHA256SUMS -execdir sha256sum -c SHA256SUMS \;`
