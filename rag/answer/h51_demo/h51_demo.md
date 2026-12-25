# H51 demo final

- run_at: `2026-11-28T20:18:45+0800`
- server: `bf2bc36bdebf934569f5a3055ef3dab5590361485c393098b14ef18f3cb5a1b6` / VERSION `h51-20261128`
- index: `55920bb12528950429f9547feb64b71023aa4ac362a4b90d63e380c42f3b3d7e`
- verdict: `PASS`; all_terminal `true`; status_differences `0`
- test-007 first_pub_date: `2021-09-06`
- 8766: `degraded/model_unavailable`

| # | qid | port | status | reason | citations | first_pub_date | took_ms |
|---:|---|---:|---|---|---:|---|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 25053.398 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 16660.029 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 4871.762 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 18478.636 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 2947.061 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1853.778 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1580.244 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 569.147 |

## Reproduction

```bash
bash rag/run.sh --port 8765
RAG_LLM_BASE_URL=http://127.0.0.1:9 bash rag/run.sh --port 8766
~/search3_venv/bin/python -B rag/h13/h13_demo8.py
```
