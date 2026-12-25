# D0 验收报告（/health + /search）

- 结论：PASS；服务 `127.0.0.1:8765`，重启后复跑仍 PASS。
- /health：200，doc_count=544,615，version=d0.1-20261121。
- 检索：10 条 dev（8 answerable + dev-019/dev-024 拒答）× 3 = 30 次，全部 10 条；rank 1–10 连续；score 降序。
- URL：300/300 条结果均在 manifest（ta_url/canon 并集）。
- 延迟（客户端）：p50 386.95 ms / p95 669.78 ms / max 686.17 ms；服务端 386.02 / 668.92 ms。
- 错误契约：空 q/全空白/513 字/top=0/100/abc → 400；未知路径 → 404；坏索引（独立端口 8766）→ 503。
- 口径：Run A BM25 title=3 body=1 alpha=0；sha1 去重；查询期不算 8-gram；score=-bm25；snippet 前 200 字。
- 日志：`~/search3_work/rag/logs/d0_access.jsonl`，103 行，JSONL 全部可解析。
- 首轮（重启前）：p50 399.27 / p95 709.58，同样 30/30 与全部检查通过。
- 运行副本：`~/search3_work/rag/app/{server.py,d0_test.py,d0_contract.md,d0_report.md,d0_test_result.json}`。
- 归档：项目 `rag/d0/` 同名副本 + `SHA256SUMS`；未用 `/tmp`。
- 重跑：`cd ~/search3_work/rag/app && ~/search3_venv/bin/python server.py --port 8765`；另开终端 `~/search3_venv/bin/python d0_test.py --repeats 3`。
