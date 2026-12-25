# H6 demo final

- run_at: `2026-11-28T21:37:53+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `FAIL`; all_terminal `true`; all_expected `false`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 5786.389 | answered | 8926.524 | -3140.135 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 15017.573 | answered | 11469.012 | 3548.561 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 3041.946 | answered | 5136.584 | -2094.638 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 11605.77 | answered | 14248.046 | -2642.276 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1552.467 | refused | 1584.53 | -32.063 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1098.693 | refused | 2134.763 | -1036.07 |
| 7 | dev-004 | 8765 | answered | None | 5 | 2026-03-18 | 8358.133 | refused | 2893.868 | 5464.265 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 305.575 | degraded | 2623.588 | -2318.013 |

## Status comparison

- `dev-004`: G2 `refused/generator_insufficient` -> H6 `answered/None`; explanation pending.

## Reproduction

```bash
~/search3_venv/bin/python rag/h6/h6_demo_run.py
```
