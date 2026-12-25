# D1.2b 报告

- 结论：**PASS**。批量逐引用支持判定与严格拒答已接入 `/ask`；最终完整验收全绿。
- 5/5 answerable（`dev-001/002/003/005/006`）返回 `answered`：12 个 claim、13 个 citation pair 全部 `support`，`citation_support_rate=1.0`。
- **限制**：本轮 5 条全部 `self_judge=true`、仅 2 条拒答；这是 D 功能 smoke test，不是 E 质量结论。E 前须设独立 judge，并跑满 18 dev + 12 拒答。
- `dev-019/024` 均在 judge 前 short-circuit 为 `refused/generator_insufficient`，`answer=null`、evidence=5、`judge_ms=0`。
- 离线伪造 partial → `refused/unsupported_claim`；judge JSON 缺条或 timeout → `degraded/verification_unavailable`。
- 坏 base_url → 200 `degraded/model_unavailable`、answer=null、evidence=5；同服务 `/search` 仍 200。
- 迭代中暴露并修正了三个确定性问题：judge 输入缺标题且 claim 保留 `[n]`；独立 `[n]` 片段被拆成新 claim；`[n]` 位于下一句句首导致上一句误判无引用。
- 另收紧生成 prompt：禁止无引用总结句/过渡句；judge prompt 与标签规则始终未改。真实不支持 claim 仍按 refused 报。
- 最终耗时（5 条 answerable，mean/max）：生成 **1688.717 / 2460.215 ms**；判定 **952.297 / 1254.828 ms**；总耗时 **3973.764 / 5657.848 ms**。
- 日志无 key、`Authorization`、`Bearer`；未读取 `queries_test.jsonl`，未跑 E 板块。
- 产物：`server.py`、`d1_2b_test.py`、`d1_2b_test_result.json`、`d1_contract_v3.md`、`d1_report_v3.md`；D1.2a 服务保留为 `server_d1_2a.py`。
- 重跑：`~/search3_work/rag/app/run_with_env.sh --port 8765`，另开 shell 运行 `set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python ~/search3_work/rag/app/d1_2b_test.py`。
- D1.2b 完成，D 板块功能收口但非质量收口；未进入 E。
