# H31 demo final

- run_at: `2026-11-26T21:47:01+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 6794.955 | answered | 8926.524 | -2131.569 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 28517.11 | answered | 11469.012 | 17048.098 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 4755.465 | answered | 5136.584 | -381.119 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 18266.796 | answered | 14248.046 | 4018.75 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1960.826 | refused | 1584.53 | 376.296 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1601.526 | refused | 2134.763 | -533.237 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 2826.543 | refused | 2893.868 | -67.325 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 667.996 | degraded | 2623.588 | -1955.592 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h31/h31_demo.py
```
