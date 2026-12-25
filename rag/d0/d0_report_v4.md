# D0.3 fast_query 报告

- 结论：**PASS**。30/30 全绿；p95 331.01 ms < 500 ms；10/10 dev 的 URL/rank/score 与 D0 完全一致；重启后 p50 265.83 / p95 328.16 ms。
- before → after（30 次、客户端）：D0.2 p50 736.09 → 270.49 ms；p95 1521.81 → 331.01 ms；D0.1 参考 p50 406.97 / p95 701.76 ms。
- 服务端分解（30 次，p50/p95）：查询构造 89.36/157.40 ms；FTS 排序 166.72/194.77 ms；snippet 0.035/0.041 ms；JSON 0.061/0.069 ms。
- 实现：AND 用 `LIMIT 10` 探针；OR 用 `LIMIT 200001` 子查询计数，保留 200k 高频词剔除；触顶 term df 用 FTS5 vocab 取精确值，避免并列改变剔除顺序；加进程内 df 缓存（非结果缓存）。
- 一致性：10/10 query 的表达式/词集与 `Q.build_query` 一致；URL/rank/score 10/10 与 D0 一致；snippet 100/100 非空。
- 功能：30/30 返 10 条；URL 300/300 在 manifest；400/404/503 全过；重启可用；doc_count=544,615。
- 产物：`~/search3_work/rag/app/`；项目归档 `rag/d0/` 含 `server.py`、报告、测试 JSON、比对 JSON；旧报告与旧 server 保留。
- 重跑：`cd ~/search3_work/rag/app && ~/search3_venv/bin/python server.py --port 8765`；另开 `~/search3_venv/bin/python d0_test.py --repeats 3 --out /tmp/d0_3_test_result.json`。
- 只做 D0.3；D0.3 过门，停，不自动进入 D1。
