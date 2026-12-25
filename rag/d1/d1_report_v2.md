# D1.2a 状态机报告

- 结论：**PASS**。`answered | refused | degraded` 三态已分开，D1.1 的“insufficient 记成 degraded”已修正。
- 5/5 answerable（`dev-001/002/003/005/006`）返回 `answered`：answer 非空、reason=null、citations=5、`[n]` 全在 1..5、`para_id→sha1→URL` 回查通过。
- 2/2 应拒答（`dev-019/024`）返回 `refused/generator_insufficient`：`answer=null`，均保留 5 条 evidence。
- 坏 base_url `http://127.0.0.1:9`：`/ask` 返回 200 `degraded/model_unavailable`、保留 5 条 evidence；同服务 `/search` 仍 200。
- 离线状态机 6/6：`[1]`→answered；`[6]`→refused/invalid_citation；无编号→refused/no_citation；insufficient/空答案→refused/generator_insufficient；坏 JSON→degraded/parse_error。
- HTTP 上游错误现在统一为 200 `degraded`，reason=`http_<实际状态码>`；5xx 最多重试 1 次。配置缺失仍 503，检索失败仍 503。
- 日志无 key、无 `Authorization`、无 `Bearer`；未读取或输出密钥值。
- 未改检索、评分、证据选择、doc/para 索引或原始数据；未读取 `queries_test.jsonl`。
- 保留 C1.2 已知检索 miss：`dev-004/011/013` 不计入本轮 5 条 happy path。
- 产物：`server.py`、`d1_2a_test.py`、`d1_2a_test_result.json`、`d1_contract_v2.md`、`d1_report_v2.md`；旧 D1.1 服务保留为 `server_d1_1.py`。
- 重跑：先执行 `~/search3_work/rag/app/run_with_env.sh --port 8765`，另开 shell 执行 `set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python ~/search3_work/rag/app/d1_2a_test.py`。
- 只做 D1.2a；停，不进入 D1.2b。
