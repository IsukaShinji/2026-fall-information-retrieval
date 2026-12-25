# H19 demo final

- run_at: `2026-11-25T23:41:30+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 12231.187 | answered | 8926.524 | 3304.663 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 30898.467 | answered | 11469.012 | 19429.455 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 4827.642 | answered | 5136.584 | -308.942 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 24090.567 | answered | 14248.046 | 9842.521 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1636.8 | refused | 1584.53 | 52.27 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1656.363 | refused | 2134.763 | -478.4 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1550.838 | refused | 2893.868 | -1343.03 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 508.09 | degraded | 2623.588 | -2115.498 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h19/h19_demo8.py
```
