# H33 demo final

- run_at: `2026-11-26T22:10:40+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 8438.224 | answered | 8926.524 | -488.3 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 19626.847 | answered | 11469.012 | 8157.835 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 4473.305 | answered | 5136.584 | -663.279 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 15371.984 | answered | 14248.046 | 1123.938 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1883.604 | refused | 1584.53 | 299.074 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1356.446 | refused | 2134.763 | -778.317 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 2304.96 | refused | 2893.868 | -588.908 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 268.496 | degraded | 2623.588 | -2355.092 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h33/h33_demo.py
```
