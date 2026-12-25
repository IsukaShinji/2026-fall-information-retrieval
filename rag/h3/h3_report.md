# H3 报告（2026-11-24）
**结论**：证据链修复完成；未改检索/生成逻辑，未重跑评测，未读 test/HTML。
- g1：README/EVIDENCE 两项重算，13/13 通过；`cd rag/g1 && sha256sum -c SHA256SUMS`。
- h2b_eval：两处 latency 均为 p50 `317.63` / p95 `474.31`，记录 3 条单查询 p95 超 500 ms；`~/search3_venv/bin/python rag/h2b/h2b_summarize.py`。
- 快照声明：H2/H2b 报告已注明 H2 JSON 于 18:49 被覆写且无备份；`rg -n '18:49|无备份' rag/h2/h2_report.md rag/h2b/h2b_report.md`。
- 文档回填：§40 与 §100.15 已补 dev 14/17、MRR 0.5294、case1 rank1–2、p95 474.31、3 条超线、`/search` case2 回退及 `/ask` 未测；`rg -n 'H2/H2b 回填' 项目文档`。
- 全量哈希：25 份清单 `240/240 OK`，`g1/h2/h2b/current` 全过；`find rag -name SHA256SUMS -execdir sha256sum -c {} \;`。
- 红线：`server.py`、scorer、prompt、索引、JSONL 未改；8765 关闭。
