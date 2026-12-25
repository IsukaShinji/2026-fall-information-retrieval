# H30 demo final

- run_at: `2026-11-26T21:34:49+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 10527.383 | answered | 8926.524 | 1600.859 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 18650.106 | answered | 11469.012 | 7181.094 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 6332.461 | answered | 5136.584 | 1195.877 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 20631.391 | answered | 14248.046 | 6383.345 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 2125.054 | refused | 1584.53 | 540.524 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1809.415 | refused | 2134.763 | -325.348 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1789.343 | refused | 2893.868 | -1104.525 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 247.746 | degraded | 2623.588 | -2375.842 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h30/h30_demo.py
```
