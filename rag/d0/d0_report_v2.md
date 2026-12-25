# D0.1 snippet 改造报告

- 结论：snippet 已改为 `para` 首段（p95 0.31 ms）；但总 p95 701.76 ms > 500 ms，D0.1 **未过**。
- 改动：仅 snippet 路径（`para.sqlite` 首段 + LRU 5,000 + 每请求短连接 + 无段落回退 title）；评分/排序/JSON/契约未改。
- before → after（30 次、客户端）：p50 386.95 → 406.97 ms；p95 669.78 → 701.76 ms（重启后 747.63）。
- 三段分解（p50/p95）：FTS 439.97/704.50（build_query 255.40/514.15 + search 180.91/203.11）；snippet 0.03/0.31；JSON 0.06/0.10 ms。
- 一致性：10/10 query 的 URL/rank/score 与 D0 基线完全一致；snippet 100/100 非空。
- 功能门禁：30/30 返 10 条；URL 300/300 在 manifest；400/404/503 全过；重启后可用。
- 结论：瓶颈是查询构造（build_query 的多次 FTS count）与 FTS 排序，不是 snippet；按 §14 未改评分、未加大索引，停在 D0.1。
- 产物：`~/search3_work/rag/app/`（server.py、d0_1_test_result*.json、d0_1_compare.json、d0_baseline_top10.json）；旧 D0 报告保留。
- 重跑：`cd ~/search3_work/rag/app && ~/search3_venv/bin/python server.py --port 8765`；另开终端 `~/search3_venv/bin/python d0_test.py --repeats 3 --out d0_1_test_result.json`。
