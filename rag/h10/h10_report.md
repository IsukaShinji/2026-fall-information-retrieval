# H10 报告（2026-11-25）

**结论**：`/search` 50 条×3 全部 200 且无空结果；`/ask` 20/20 有终态，无 5xx、客户端超时、degraded；产品代码未改。
- `/search`：150/150 HTTP 200；empty=0；P50 `371.671 ms`、P95 `807.600 ms`、max `1316.075 ms`；26/150 单次超过 500 ms。
- `/ask`：answered `9`、refused `11`、degraded `0`；P50 `4703.279 ms`、P95 `17553.438 ms`、max `23535.782 ms`；超过 60 s `0`。
- 稳定性：`/search` 5xx=0，`/ask` 5xx=0；`d0_access.jsonl` 新增 262,554 B，key/Bearer/api_key 命中 `0`；h10 stdout 未单独落盘。
- 未变：`server.py` 双份均为 `b838f920…`，`index.html` 为 `6d8aa1d8…`；未改排序/索引/sidecar，未读 test。
- 哈希：H10 前全仓 `393/393`；新增本目录清单后 `397/397`，本目录 `4/4`。
- 复跑 `/search`：`~/search3_venv/bin/python rag/h10/h10_run.py --mode search`
- 复跑 `/ask`：`~/search3_venv/bin/python rag/h10/h10_run.py --mode ask`
- 启动服务：`bash rag/current/run.sh --port 8765`
- 哈希复验：`find rag -name SHA256SUMS -execdir sha256sum -c SHA256SUMS \;`
