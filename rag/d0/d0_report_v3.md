# D0.2 fast_query 报告

- 结论：D0.2 **未过验收**：功能全过，但 p95 1521.8 ms > 500 ms；10 条 dev 仅 1 条 URL/rank/score 与 D0 完全一致。
- 改动：`server.py` 新增 `fast_query`（AND `SELECT 1 ... LIMIT 10` 探针；不足 OR 全词），只读连接加 `cache_size=-65536`、`mmap_size=1073741824`、`temp_store=MEMORY`；未改 `Q.build_query/search/with_final`、score、JSON、索引。
- before → after（30 次、客户端）：p50 406.97 → 736.09 ms；p95 701.76 → 1521.81 ms；重启后 p50 737.21 / p95 1468.94 ms。
- 服务端分解（30 次，p50/p95）：查询构造 3.28/5.17 ms；FTS 排序 730.72/1461.82 ms；snippet 0.03/0.04 ms；JSON 0.06/0.07 ms。
- 功能门禁：30/30 返 10 条；URL 300/300 在 manifest；rank 1–10 连续；400/404/503 全过；重启可用；doc_count=544,615。
- 一致性：仅 dev-024 一致；dev-001..008、019 共 9/10 排序变化。
- 根因：旧 `build_query` 在 10 条 dev 上均走 OR 并剔除高频词（如 dev-002 去掉“年/的/和/时间/是/的”）；新 `fast_query` 保留全词，参与 BM25 的词集扩大，既变慢又改变排序。
- 处置：按 §15 停止，不回退评分、不重建索引、不加结果缓存；D0.2 不进入 D1。
- 产物：`server.py`、`d0_report_v3.md`、`d0_2_test_result.json`、`d0_2_test_result_restart.json`、`d0_2_compare.json`；旧 `d0_report*.md`、`d0_1_compare.json`、`server_d0_1.py` 保留。
- 重跑：`cd ~/search3_work/rag/app && ~/search3_venv/bin/python server.py --port 8765`；另开 `~/search3_venv/bin/python d0_test.py --repeats 3 --out /tmp/d0_2_test_result.json`。
