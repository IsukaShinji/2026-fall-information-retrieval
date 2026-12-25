# D1.1 /ask happy path 报告

- 结论：**PASS**。5/5 answerable 为 `answered`；1 条拒答记为 `degraded/insufficient`；坏 base_url 仍 degraded 且 `/search` 200；日志无 key。
- 验收 query：`dev-001/002/003/005/006`；`dev-004/011/013` 是 C1.2 已知检索 miss，未计入 happy path（dev-004 单独观察为 insufficient）。
- 证据链：top-5 citations 均有 `para_id/sha1/url/title/text`；所有 `[n]` 落在 1..5，`para_id→sha1→URL` 回查通过。
- 拒答观察：`dev-024` 返回 degraded、`answer=null`、`evidence_count=5`，模型行为为 insufficient。
- 坏 base_url：`http://127.0.0.1:9` → degraded、evidence 5；同服务 `/search` 仍 200。URLError 时代理变量状态为全 set，未硬编码代理。
- 耗时（5 条 answerable，mean/max）：retrieval 531.49/687.63 ms；LLM 1789.95/2569.39 ms；parse 0.015/0.019 ms。
- 错误码：空/空白/超长 q=400；未知路径=404；坏 base_url 降级；401/403/404/429 映射已在代码实现。
- 依赖：`~/search3_venv` 仍无 `requests`，`pip show requests` 为空；LLM 使用 stdlib `urllib.request`。
- 日志：无 key、无 `Authorization`/`Bearer`；只记录 status/耗时/错误类型。
- 产物：`~/search3_work/rag/app/server.py`、`d1_test.py`、`d1_contract.md`、`d1_report.md`、`d1_test_result.json`、`run_with_env.sh`；项目归档 `rag/d1/`。
- 重跑：`~/search3_work/rag/app/run_with_env.sh --port 8765`；另开 `set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python ~/search3_work/rag/app/d1_test.py --out ~/search3_work/rag/app/d1_test_result.json`。
- 只做 D1.1；停，不自动进入 D1.2。
