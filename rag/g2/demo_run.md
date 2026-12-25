# G2 演示实测（8 条）

结论：PASS；8/8 状态符合预期，MISMATCH=0；test-007 页面 badge 5/5。

| # | qid | 端口 | 预期 | 实际 | HTTP | reason | citations | took_ms | badge |
|---|---|---:|---|---|---:|---|---:|---:|---|
| 1 | dev-001 | 8765 | answered | answered | 200 | - | 5 | 8926.524 | n/a |
| 2 | dev-018 | 8765 | answered | answered | 200 | - | 5 | 11469.012 | n/a |
| 3 | test-007 | 8765 | answered | answered | 200 | - | 5 | 5136.584 | 5/5 |
| 4 | test-010 | 8765 | answered | answered | 200 | - | 5 | 14248.046 | n/a |
| 5 | dev-019 | 8765 | refused | refused | 200 | generator_insufficient | 5 | 1584.53 | n/a |
| 6 | dev-024 | 8765 | refused | refused | 200 | generator_insufficient | 5 | 2134.763 | n/a |
| 7 | dev-004 | 8765 | refused | refused | 200 | generator_insufficient | 5 | 2893.868 | n/a |
| 8 | dev-001 | 8766 | degraded | degraded | 200 | model_unavailable | 5 | 2623.588 | n/a |

说明：dev-004 的 refused 是已知 C1 排序失败导致的 over-refusal，按预期计通过；第 8 条在 8766 用 `RAG_LLM_BASE_URL=http://127.0.0.1:9` 触发 degraded，`/search` 不受影响。

badge 证据：`rag/g2/evidence/g2_badge_check.json` + `rag/g2/evidence/g2_test007_live.png`（2021→5 年、2014→12 年）。

重跑：`bash rag/run.sh --port 8765`（8766 加 `RAG_LLM_BASE_URL=http://127.0.0.1:9`），然后 `~/search3_venv/bin/python rag/g2/g2_demo_run.py`。
