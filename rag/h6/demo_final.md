# H6 demo final

- run_at: `2026-11-25T18:49:03+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 10506.576 | answered | 8926.524 | 1580.052 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 13532.998 | answered | 11469.012 | 2063.986 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 4193.427 | answered | 5136.584 | -943.157 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 19389.86 | answered | 14248.046 | 5141.814 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | 2018-09-01 | 1947.111 | refused | 1584.53 | 362.581 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1613.806 | refused | 2134.763 | -520.957 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 3784.125 | refused | 2893.868 | 890.257 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 1576.971 | degraded | 2623.588 | -1046.617 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python rag/h6/h6_demo_run.py
```
