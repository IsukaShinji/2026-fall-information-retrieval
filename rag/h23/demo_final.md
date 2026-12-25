# H23 demo final

- run_at: `2026-11-26T19:14:21+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 7684.897 | answered | 8926.524 | -1241.627 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 19446.808 | answered | 11469.012 | 7977.796 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 4912.967 | answered | 5136.584 | -223.617 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 21030.673 | answered | 14248.046 | 6782.627 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1661.389 | refused | 1584.53 | 76.859 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1567.512 | refused | 2134.763 | -567.251 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1488.921 | refused | 2893.868 | -1404.947 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 319.689 | degraded | 2623.588 | -2303.899 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h23/h23_demo.py
```
